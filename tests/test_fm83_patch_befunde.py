"""FM-83 — Klicktest-Befunde Patch und Bibliothek.

1. Grosse Matrix (20x40 RGB, 5 Teile, 2400 Kanaele): „Profil aktualisieren“
   und „Profil bearbeiten“ froren die App ein. Kern-Ursache (cProfile,
   offscreen): je Kanal eine eigene Datenbank-Abfrage — beim Ueberschreiben
   lud die Cascade jedem Kanal seine Bereiche einzeln nach und das Neuanlegen
   flushte je Kanal; der Editor lud die Bereiche je Kanal nach, legte je Zeile
   50 Attribut-Eintraege einzeln an und merkte sich die Weiss-Segmente
   quadratisch. Gemessen offscreen: Aktualisieren 3,4 s -> 1,0 s, Editor-Aufbau
   6,7 s -> 2,2 s (im Klicktest-Fenster-Server um ein Vielfaches langsamer).
   Die Tests zaehlen die Abfragen (ohne Fix rot) und messen mit grosszuegiger
   Grenze.
2. Konflikt-Dialog „Alle verschieben“ verschiebt je Paar das spaetere Geraet;
   Vorschlaege je Zeile verschieden; die Auswahl springt nicht auf Zeile 1.
3. Geraet bearbeiten: „510“ wird nicht mehr zu „51“.
4. LED-Matrix-Assistent: Meldungsbereich fester Hoehe — die Felder springen nicht.
5. Banner „1 Problem“ statt „1 Issues“; Geraeteliste breiter.
"""
from __future__ import annotations

import os
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                       # noqa: E402
from PySide6.QtCore import Qt                                       # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402
from sqlalchemy import event, func, select                          # noqa: E402
from sqlalchemy.orm import Session                                  # noqa: E402

from _fixture_quelle import frische_library                         # noqa: E402
from _qt_lifecycle import destroy_all_top_level_widgets             # noqa: E402

from src.core import led_matrix as LM                               # noqa: E402


@pytest.fixture(autouse=True)
def _keine_fenster_uebrig():
    yield
    destroy_all_top_level_widgets(QApplication.instance())


def _app():
    return QApplication.instance() or QApplication([])


class _Abfragen:
    """Zaehlt SQL-Anweisungen an einer Engine (``n``) und davon die Lese-
    Abfragen (``lesen``). Ein INSERT je Kanal bleibt (SQLite liefert die
    neuen IDs nur zeilenweise) und ist billig; teuer war das Nachladen je
    Kanal und der flush je Kanal."""

    def __init__(self, eng):
        self.eng, self.n, self.lesen = eng, 0, 0

    def _zaehlen(self, _conn, _cur, sql, *_a, **_k):
        self.n += 1
        if sql.lstrip().upper().startswith("SELECT"):
            self.lesen += 1

    def __enter__(self):
        event.listen(self.eng, "before_cursor_execute", self._zaehlen)
        return self

    def __exit__(self, *_):
        event.remove(self.eng, "before_cursor_execute", self._zaehlen)
        return False


class _Show(unittest.TestCase):

    def setUp(self):
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        from src.core.undo import get_undo_stack
        _app()
        self.eng = frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        get_undo_stack().clear()
        self.addCleanup(get_undo_stack().clear)
        self.state = get_state()


# ── 1. grosse Matrix ─────────────────────────────────────────────────────
class GrosseMatrixTest(_Show):

    def setUp(self):
        super().setUp()
        from src.core.database import fixture_db as fdb
        self.a = LM.MatrixAngaben(modell="Gross", breite_px=20, hoehe_px=40)
        self.pid = fdb.create_user_profile(LM.profil_payload(self.a),
                                           engine=self.eng)

    def _zahlen(self):
        from src.core.database.models import (ChannelRange, FixtureChannel,
                                              FixtureMode)
        with Session(self.eng) as s:
            return tuple(int(s.execute(select(func.count()).select_from(m))
                             .scalar_one())
                         for m in (FixtureMode, FixtureChannel, ChannelRange))

    def test_aktualisieren_ohne_abfrage_je_kanal(self):
        from src.core.database import fixture_db as fdb
        vorher = self._zahlen()
        neu = LM.MatrixAngaben(modell="Gross", breite_px=20, hoehe_px=40,
                               verdrahtung="schlange")
        payload = LM.profil_payload(neu)
        t0 = time.perf_counter()
        with _Abfragen(self.eng) as q:
            fdb.update_user_profile(self.pid, payload, engine=self.eng)
        dauer = time.perf_counter() - t0
        # Vorher rund 2400 Lese-Abfragen (je Kanal die Bereiche nachladen).
        self.assertLess(q.lesen, 50, f"{q.lesen} Lese-Abfragen fuer 2400 Kanaele")
        self.assertLess(q.n, 2500)
        self.assertLess(dauer, 10.0, f"Aktualisieren dauerte {dauer:.1f} s")
        # Nichts verwaist, nichts doppelt: gleich viele Modi/Kanaele/Bereiche.
        self.assertEqual(self._zahlen(), vorher)

    def test_ueberschreiben_raeumt_bereiche_mit_ab(self):
        """Alte Kanaele samt Bereichen weg (keine Waisen), neue mit Bereichen."""
        from src.core.database import fixture_db as fdb
        from src.core.database.models import (ChannelRange, FixtureChannel,
                                              FixtureMode)
        payload = {"manufacturer": "Eigenbau", "name": "Gross",
                   "modes": [{"name": "Neu", "channels": [
                       {"name": "Dimmer", "attribute": "intensity",
                        "ranges": [{"range_from": 0, "range_to": 9, "name": "aus"},
                                   {"range_from": 10, "range_to": 255, "name": "an"}]}]}]}
        fdb.update_user_profile(self.pid, payload, engine=self.eng)
        with Session(self.eng) as s:
            modi = s.execute(select(FixtureMode).where(
                FixtureMode.fixture_id == self.pid)).scalars().all()
            self.assertEqual([m.name for m in modi], ["Neu"])
            self.assertEqual([r.name for r in modi[0].channels[0].ranges],
                             ["aus", "an"])
            waisen_k = s.execute(select(func.count()).select_from(FixtureChannel)
                                 .where(~FixtureChannel.mode_id.in_(
                                     select(FixtureMode.id)))).scalar_one()
            waisen_r = s.execute(select(func.count()).select_from(ChannelRange)
                                 .where(~ChannelRange.channel_id.in_(
                                     select(FixtureChannel.id)))).scalar_one()
        self.assertEqual((waisen_k, waisen_r), (0, 0))

    def test_editor_laedt_ohne_abfrage_je_kanal(self):
        from src.ui.widgets.fixture_editor import FixtureEditorDialog
        t0 = time.perf_counter()
        with _Abfragen(self.eng) as q:
            dlg = FixtureEditorDialog(None, fixture_id=self.pid)
        dauer = time.perf_counter() - t0
        self.addCleanup(dlg.deleteLater)
        self.assertLess(q.n, 100, f"{q.n} Abfragen beim Editor-Aufbau")
        self.assertLess(dauer, 20.0, f"Editor-Aufbau dauerte {dauer:.1f} s")
        tabs = [dlg._tabs.widget(i) for i in range(dlg._tabs.count())]
        self.assertEqual(sum(len(t.channels) for t in tabs), 2400)
        tab = tabs[0]
        # Punkt 1 im Fenster-Server: keine Zellen-Kombis mehr (gezeichnete
        # Auswahlzellen, tests/test_fm83_matrix_editor_tempo.py) — jede Zeile
        # zeigt trotzdem ihr eigenes Attribut und laesst sich umstellen.
        self.assertIsNone(tab._tbl.cellWidget(0, 2))
        self.assertEqual((tab.zelle_text(0, 2), tab.zelle_text(1, 2)),
                         (tab.channels[0]["attribute"], tab.channels[1]["attribute"]))
        tab.zelle_waehlen(1, 2, "intensity")
        self.assertEqual(tab.channels[1]["attribute"], "intensity")
        self.assertEqual(tab.zelle_text(0, 2), tab.channels[0]["attribute"])

    def test_segment_merken_ist_linear(self):
        from src.core import dimmer_segmente as DS
        kanaele = [{"attribute": "color_r"} for _ in range(3000)]
        kanaele[5] = {"attribute": "color_w"}
        kanaele[6] = {"attribute": "intensity", "segment": 0}
        aufrufe = []
        echt = DS._attr

        def zaehlen(ch):
            aufrufe.append(1)
            return echt(ch)
        with mock.patch.object(DS, "_attr", zaehlen):
            z = DS.SegmentZiele()
            z.merken(kanaele)
        self.assertLess(len(aufrufe), 10 * len(kanaele),
                        "Weiss-Liste je Kanal neu gebildet (quadratisch)")
        z.nachziehen(kanaele)
        self.assertEqual(kanaele[6]["segment"], 0)

    def test_sanduhr_beim_aktualisieren(self):
        from src.ui.widgets import led_matrix_assistent as A
        gesehen = []
        echt = __import__("src.core.database.fixture_db",
                          fromlist=["x"]).update_user_profile

        def spion(*a, **k):
            c = QApplication.overrideCursor()
            gesehen.append(None if c is None else c.shape())
            return echt(*a, **k)
        dlg = A.LedMatrixAssistent(None, profil_id=self.pid, state=self.state)
        self.addCleanup(dlg.deleteLater)
        dlg.chk_patchen.setChecked(False)
        with mock.patch.object(A, "_ueberschreiben_fragen", return_value=True), \
                mock.patch("src.core.database.fixture_db.update_user_profile",
                           spion):
            self.assertTrue(dlg.speichern())
        self.assertEqual(gesehen, [Qt.CursorShape.WaitCursor])
        self.assertIsNone(QApplication.overrideCursor())


# ── 2. Konflikt-Dialog ───────────────────────────────────────────────────
class KonfliktTest(_Show):
    """Wie im Klicktest: Bar #1 (18 Kan.) auf 1, dann zwei 7-Kanal-Geraete
    #15/#16 ab Adresse 5 hinzugefuegt."""

    def setUp(self):
        super().setUp()
        from src.core.database.models import FixtureProfile, PatchedFixture
        with Session(self.eng) as s:
            pid = int(s.execute(select(FixtureProfile.id)).scalars().first())
        for fid, adr, n in ((1, 1, 18), (15, 5, 7), (16, 12, 7)):
            self.state.add_fixture(PatchedFixture(
                fid=fid, label=f"G{fid}", fixture_profile_id=pid,
                mode_name="x", universe=1, address=adr, channel_count=n),
                undoable=False)

    def _dlg(self):
        from src.ui.widgets.address_conflict_dialog import AddressConflictDialog
        d = AddressConflictDialog(self.state)
        self.addCleanup(d.deleteLater)
        return d

    def _adressen(self):
        return {f.fid: f.address for f in self.state.get_patched_fixtures()}

    def test_alle_verschieben_laesst_das_alte_geraet_stehen(self):
        d = self._dlg()
        d._alle_verschieben()
        adr = self._adressen()
        self.assertEqual(adr[1], 1, "das alte, korrekt sitzende Geraet bleibt")
        from src.ui.widgets.address_conflict_dialog import find_conflict_pairs
        self.assertEqual(find_conflict_pairs(self.state.get_patched_fixtures()), [])
        self.assertNotEqual(adr[15], adr[16])

    def test_nach_einzelnem_verschieben_weicht_das_neue(self):
        """Klicktest-Weg: erst #15 einzeln, dann „Alle“ — #1 blieb nicht."""
        d = self._dlg()
        self.assertTrue(d.verschiebe_fid(15))
        d._alle_verschieben()
        self.assertEqual(self._adressen()[1], 1)

    def test_vorschlaege_je_zeile_verschieden(self):
        z = {r["fid"]: r for r in self._dlg().rows()}
        self.assertFalse(z[1]["weicht"])
        self.assertTrue(z[15]["weicht"] and z[16]["weicht"])
        self.assertNotEqual(z[15]["vorschlag"], z[16]["vorschlag"])
        self.assertIn("bleibt", self._dlg().vorschlag_text(z[1]))
        # Durchgerechnet = was „Alle“ dann wirklich tut.
        d = self._dlg()
        d._alle_verschieben()
        adr = self._adressen()
        self.assertEqual((adr[15], adr[16]), (z[15]["vorschlag"], z[16]["vorschlag"]))

    def test_auswahl_bleibt_beim_geraet(self):
        d = self._dlg()
        zeile = next(r for r in range(d._table.rowCount())
                     if d._table.item(r, 0).data(Qt.ItemDataRole.UserRole) == 16)
        d._table.selectRow(zeile)
        d.refresh()
        self.assertEqual(d._gewaehltes_fid(), 16)
        d._verschieben()                       # 16 ist danach konfliktfrei
        self.assertNotEqual(d._table.currentRow(), 0,
                            "Auswahl sprang auf Zeile 1 (das Altgeraet)")


# ── 3. Geraet bearbeiten: Adresse ────────────────────────────────────────
class AdresseTest(_Show):

    def _dialog(self):
        from src.core.database.models import PatchedFixture
        from src.ui.views.patch_view import PatchFixtureEditDialog
        fx = PatchedFixture(fid=6, label="Par", fixture_profile_id=999999,
                            mode_name="7ch", universe=1, address=1,
                            channel_count=7, fixture_type="par")
        d = PatchFixtureEditDialog(self.state, fx)
        self.addCleanup(d.deleteLater)
        return d

    def test_510_wird_nicht_zu_51(self):
        d = self._dialog()
        sp = d._spin_address
        sp.lineEdit().selectAll()
        QTest.keyClicks(sp.lineEdit(), "510")
        # Ohne Fokus klemmt das Feld sichtbar, mit Fokus meldet es — in
        # beiden Faellen nie die verstuemmelte 51.
        self.assertIn(sp.value(), (510, 506))
        self.assertIn("höchstens 506", d._lbl_warn.text())
        sp.klemmen()
        self.assertEqual(sp.value(), 506)

    def test_tippen_mit_fokus_meldet_und_klemmt_beim_verlassen(self):
        d = self._dialog()
        sp = d._spin_address
        with mock.patch.object(type(sp), "hasFocus", return_value=True):
            sp.setValue(999)
            self.assertEqual(sp.value(), 999)
            self.assertIn("höchstens 506", d._lbl_warn.text())
        sp.editingFinished.emit()
        self.assertEqual(sp.value(), 506)
        self.assertIn("begrenzt", d._lbl_warn.text())

    def test_pfeil_geht_nicht_ueber_die_grenze(self):
        d = self._dialog()
        sp = d._spin_address
        sp.setValue(506)
        sp.stepBy(3)
        self.assertEqual(sp.value(), 506)

    def test_ziffernblock_zeigt_echte_grenze(self):
        """Touch: der Ziffernblock nennt „Bereich 1 … 506“ und „Max“ setzt
        506 — nicht die Tipp-Grenze 999 (Pruefung FM-83)."""
        from src.ui.bildschirm_tastatur import Ziffernblock
        d = self._dialog()
        sp = d._spin_address
        zb = Ziffernblock(sp)
        self.addCleanup(zb.deleteLater)
        self.assertIn("… 506", zb.bereich.text())
        zb.setze(sp.maximum())
        zb.uebernehmen()
        self.assertEqual(sp.value(), 506)

    def test_speichern_klemmt(self):
        d = self._dialog()
        sp = d._spin_address
        with mock.patch.object(type(sp), "hasFocus", return_value=True):
            sp.setValue(510)
        d._on_accept()
        self.assertEqual(d.result_updates["address"], 506)


# ── 4. Assistent: Felder springen nicht ──────────────────────────────────
class AssistentTest(_Show):

    def test_felder_bleiben_an_ihrem_platz(self):
        from src.ui.widgets.led_matrix_assistent import LedMatrixAssistent
        d = LedMatrixAssistent(None, state=self.state)
        self.addCleanup(d.deleteLater)
        d.show()
        QApplication.processEvents()

        def lage():
            QApplication.processEvents()
            return d.cb_verdrahtung.mapTo(d, d.cb_verdrahtung.rect().topLeft()).y()
        y0 = lage()
        hoehe = d.meldungsbereich.height()
        d.sp_breite.setValue(200)              # lange Fehlermeldung
        self.assertTrue(d.lbl_fehler.text())
        y1 = lage()
        d.sp_breite.setValue(20)               # wieder Info
        y2 = lage()
        self.assertEqual((y0, y1, y2), (y0, y0, y0))
        self.assertEqual(d.meldungsbereich.height(), hoehe)


# ── 5. Kleinigkeiten ─────────────────────────────────────────────────────
class KleinigkeitenTest(unittest.TestCase):

    def test_banner_deutsch_und_richtige_zahl(self):
        from src.core.sync import ValidationIssue, banner_zusammenfassung
        eins = banner_zusammenfassung([ValidationIssue("warn", "x", "y")])
        zwei = banner_zusammenfassung([ValidationIssue("warn", "x", "y"),
                                       ValidationIssue("error", "x", "y")])
        self.assertIn("1 Problem ", eins[0])
        self.assertIn("2 Probleme", zwei[0])
        self.assertNotIn("Issues", eins[0] + zwei[0])


if __name__ == "__main__":
    unittest.main()
