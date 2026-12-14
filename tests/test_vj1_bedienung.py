"""VJ-1e: Bedienung der Bildschirme — Weiss-Grenze, Bildschirm-Dialog,
Mischpruefung im normalen Patch-Dialog, Kontextmenue im Patch, Alt-Shows.

* „Alles Weiss“ zieht den Master eines Bildschirms nur bis zur Weiss-Grenze
  (Standard 100 %); die Bereichs-Dimmer gehen voll (die Grenze wirkt EINMAL).
* Angaben ohne ``weiss_grenze`` (Show aus Teil 2) laden mit 100 %.
* Der Bildschirm-Dialog speichert Monitor, Weiss-Grenze und Texte ueber
  ``update_fixture`` (Undo), zeigt den Bedienschirm nicht als Ziel und
  patcht neue Bildschirme; im Touch-Modus >= 44 px.
* Der normale Patch-Dialog verbietet Lampe ins Bildschirm-Universum (und
  umgekehrt), auch beim Hinzufuegen.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent                  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow              # noqa: E402

from _fixture_quelle import frische_library                          # noqa: E402
from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.ui.vj.bildschirm_wahl import SchirmInfo                     # noqa: E402

_APP = QApplication.instance() or QApplication([])


class WeissAttrsTest(unittest.TestCase):

    def test_grenze_wirkt_nur_auf_den_master(self):
        a = BP.weiss_attrs(50)
        self.assertEqual(a["intensity"], 128)
        for k in range(1, 17):
            self.assertEqual(a[f"intensity#{k}"], 255)
        self.assertEqual(BP.weiss_attrs()["intensity"], 255)
        self.assertEqual(BP.weiss_attrs(0)["intensity"], 0)
        self.assertEqual(BP.weiss_attrs("kaputt")["intensity"], 255)

    def test_alt_angaben_ohne_grenze_sind_100(self):
        alt = '{"version": 1, "monitor": "HDMI-1", "texte": ["Robin"]}'
        a = BP.angaben_aus_json(alt)
        self.assertEqual((a.weiss_grenze, a.monitor), (100, "HDMI-1"))
        self.assertEqual(BP.angaben_aus_json('{"weiss_grenze": 250}').weiss_grenze, 100)
        self.assertEqual(BP.angaben_aus_json('{"weiss_grenze": -5}').weiss_grenze, 0)
        self.assertEqual(BP.angaben_aus_json(
            BP.BildschirmAngaben(weiss_grenze=35).als_json()).weiss_grenze, 35)


class _Basis(unittest.TestCase):

    def setUp(self):
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        from src.core.undo import get_undo_stack
        self.eng = frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        get_undo_stack().clear()
        self.addCleanup(get_undo_stack().clear)
        self.state = get_state()
        self.addCleanup(self.state.clear_programmer)
        self.addCleanup(self.state.vj_beenden)

    def _patchen(self, z=2, s=2, **kw):
        fid = BP.bildschirm_patchen(self.state, z, s, engine=self.eng, **kw)
        return fid

    def _fx(self, fid):
        return next(f for f in self.state.get_patched_fixtures() if f.fid == fid)

    def _lampe(self, fid=50, universum=5):
        from src.core.database.models import PatchedFixture
        self.state.add_fixture(PatchedFixture(
            fid=fid, label="PAR", fixture_profile_id=0, mode_name="x",
            universe=universum, address=1, channel_count=4, fixture_type="par"),
            undoable=False)
        return self._fx(fid)

    def _wert(self, fx, schluessel):
        from src.core.app_state import channel_occurrence_keys, get_channels_for_patched
        self.state._render_frame(0.02)
        frame = self.state.universes[fx.universe].get_all()
        for ch, k in channel_occurrence_keys(get_channels_for_patched(fx)):
            if k == schluessel:
                return frame[fx.address + ch.channel_number - 2]
        raise AssertionError(schluessel)


class WeissGrenzeTest(_Basis):

    def test_alles_weiss_bis_zur_grenze(self):
        fid = self._patchen(angaben=BP.BildschirmAngaben(weiss_grenze=40))
        fx = self._fx(fid)
        self.addCleanup(self.state.set_all_white, False)
        self.state.set_all_white(True)
        self.assertEqual(self._wert(fx, "intensity"), 102)
        for k in range(1, 5):
            self.assertEqual(self._wert(fx, f"intensity#{k}"), 255)

    def test_angaben_ueber_update_fixture_mit_undo(self):
        from src.core.undo import get_undo_stack
        fid = self._patchen()
        neu = BP.BildschirmAngaben(monitor="HDMI-2", weiss_grenze=20).als_json()
        self.assertTrue(self.state.update_fixture(fid, bildschirm_angaben=neu))
        self.assertEqual(BP.angaben_aus_json(self._fx(fid).bildschirm_angaben)
                         .weiss_grenze, 20)
        get_undo_stack().undo()
        self.assertEqual(BP.angaben_aus_json(self._fx(fid).bildschirm_angaben)
                         .weiss_grenze, 100)

    def test_alt_show_ohne_grenze_laedt_mit_100(self):
        from src.core.database.models import PatchedFixture
        from src.core.show.show_file import load_show, save_show
        fid = self._patchen()
        # Angaben im Format von Teil 2 (ohne weiss_grenze) direkt in die DB
        alt = '{"version": 1, "monitor": "HDMI-1", "texte": ["Robin"]}'
        from sqlalchemy import update
        with self.state._session() as s:
            s.execute(update(PatchedFixture).where(PatchedFixture.fid == fid)
                      .values(bildschirm_angaben=alt))
            s.commit()
        self.state._reload_patch_cache()
        tmp = tempfile.mkdtemp(prefix="lightos_vj1e_")
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        pfad = os.path.join(tmp, "alt.lshow")
        save_show(pfad)
        load_show(pfad)
        fx = self._fx(fid)
        a = BP.angaben_aus_json(fx.bildschirm_angaben)
        self.assertEqual((a.monitor, a.weiss_grenze, a.texte[0]), ("HDMI-1", 100, "Robin"))
        self.assertEqual(BP.weiss_attrs_fuer(fx)["intensity"], 255)


class PatchDialogMischungTest(_Basis):

    def test_lampe_nicht_ins_bildschirm_universum(self):
        from src.ui.views.patch_view import PatchFixtureEditDialog
        self._patchen(universum=6)
        lampe = self._lampe(universum=5)
        dlg = PatchFixtureEditDialog(self.state, lampe)
        self.addCleanup(dlg.deleteLater)
        dlg._spin_universe.setValue(6)
        dlg._validate()
        self.assertIn("Bildschirm-Universum", dlg._lbl_warn.text())
        with mock.patch("src.ui.views.patch_view.QMessageBox.warning") as warn:
            dlg._on_accept()
        self.assertTrue(warn.called)
        self.assertIsNone(dlg.result_updates, "harte Sperre, kein Speichern")
        dlg._spin_universe.setValue(5)
        dlg._validate()
        self.assertNotIn("Bildschirm", dlg._lbl_warn.text())

    def test_bildschirm_nicht_ins_lampen_universum(self):
        from src.ui.views.patch_view import PatchFixtureEditDialog
        self._lampe(universum=5)
        fid = self._patchen(universum=6)
        dlg = PatchFixtureEditDialog(self.state, self._fx(fid))
        self.addCleanup(dlg.deleteLater)
        dlg._spin_universe.setValue(5)
        dlg._validate()
        self.assertIn("eigenes Universum", dlg._lbl_warn.text())

    def test_hinzufuegen_prueft_mischung(self):
        import src.ui.views.patch_view as PV
        from src.core.database.models import PatchedFixture
        self._patchen(universum=6)
        with mock.patch.object(PV, "get_state", lambda: self.state):
            pv = PV.PatchView()
        self.addCleanup(pv.deleteLater)
        lampe = PatchedFixture(fid=77, label="PAR", fixture_profile_id=0,
                               mode_name="x", universe=6, address=200,
                               channel_count=4, fixture_type="par")
        self.assertIn("Bildschirm-Universum", pv._mischung_neuer([lampe]))
        lampe.universe = 7
        self.assertEqual(pv._mischung_neuer([lampe]), "")


class _Fenster(QMainWindow):
    """Hauptfenster-Attrappe: nur die VJ-Einstiege."""

    def __init__(self, steuerung):
        super().__init__()
        self._st = steuerung
        self.geoeffnet = []

    def vj_steuerung(self):
        return self._st

    def vj_bildschirme_oeffnen(self, fid=None):
        self.geoeffnet.append(fid)


class KontextmenueTest(_Basis):

    def test_eintraege_nur_beim_bildschirm(self):
        import src.ui.views.patch_view as PV
        fid = self._patchen()
        self._lampe(universum=5)
        steu = SimpleNamespace(ist_an=lambda f: False, umgeschaltet=[])
        steu.umschalten = lambda f: steu.umgeschaltet.append(f)
        fenster = _Fenster(steu)
        self.addCleanup(fenster.deleteLater)
        with mock.patch.object(PV, "get_state", lambda: self.state):
            pv = PV.PatchView()
        fenster.setCentralWidget(pv)
        zeile = {pv._fid_at_row(r): r for r in range(pv._table.rowCount())}
        e = dict(pv._kontextmenue_eintraege(zeile[fid]))
        self.assertIn("Bildschirm-Ausgabe an", e)
        e["Bildschirm-Ausgabe an"]()
        e["Bildschirm einstellen…"]()
        self.assertEqual((steu.umgeschaltet, fenster.geoeffnet), ([fid], [fid]))
        texte = [t for t, _ in pv._kontextmenue_eintraege(zeile[50])]
        self.assertFalse(any("Bildschirm" in t for t in texte))


class DialogTest(_Basis):

    def setUp(self):
        super().setUp()
        from src.ui.vj.bildschirm_fenster import BildschirmSteuerung
        qs = _APP.primaryScreen()
        liste = [SchirmInfo("eDP-1", primaer=True), SchirmInfo("HDMI-1"),
                 SchirmInfo("HDMI-2")]
        self.steu = BildschirmSteuerung(self.state,
                                        schirme_quelle=lambda: [(i, qs) for i in liste])
        self.addCleanup(lambda: QCoreApplication.sendPostedEvents(
            None, QEvent.Type.DeferredDelete))
        self.addCleanup(self.steu.schliessen)

    def _dialog(self):
        from src.ui.vj.bildschirm_dialog import BildschirmDialog
        dlg = BildschirmDialog(self.state, self.steu)
        self.addCleanup(dlg.deleteLater)
        return dlg

    def test_monitor_grenze_und_neuer_bildschirm(self):
        fid = self._patchen()
        dlg = self._dialog()
        z = dlg.zeile(fid)
        combo = z["combo"]
        daten = [combo.itemData(i) for i in range(combo.count())]
        # VJ-17: am Ende steht die Ausgabeart „Web-Bildschirm“ (kein Monitor).
        from src.ui.vj.bildschirm_dialog import WEB_WAHL
        self.assertEqual(daten, ["", "HDMI-1", "HDMI-2", WEB_WAHL],
                         "Bedienschirm nie Ziel")
        combo.setCurrentIndex(combo.findData("HDMI-2"))
        self.assertEqual(self.steu.monitor_von(fid), "HDMI-2")
        z["grenze"].setValue(30)
        z["grenze"].editingFinished.emit()
        self.assertEqual(BP.angaben_aus_json(self._fx(fid).bildschirm_angaben)
                         .weiss_grenze, 30)
        echt = BP.profil_sicherstellen
        with mock.patch("src.core.vj.bildschirm_profil.profil_sicherstellen",
                        lambda engine=None: echt(self.eng)):
            neu = dlg._neu()
        self.assertIsNotNone(neu)
        self.assertEqual(self.steu.monitor_von(neu), "HDMI-1", "freier Monitor")
        self.assertIsNotNone(dlg.zeile(neu))

    def test_fehlender_monitor_bleibt_waehlbar(self):
        fid = self._patchen(angaben=BP.BildschirmAngaben(monitor="DP-9"))
        z = self._dialog().zeile(fid)
        self.assertEqual(z["combo"].currentData(), "DP-9")
        self.assertIn("fehlt", z["combo"].currentText())

    def test_an_aus_schaltet_das_fenster(self):
        fid = self._patchen(angaben=BP.BildschirmAngaben(monitor="HDMI-1"))
        z = self._dialog().zeile(fid)
        z["an"].setChecked(True)
        self.assertTrue(self.steu.ist_an(fid))
        z["an"].setChecked(False)
        self.assertFalse(self.steu.ist_an(fid))

    def test_touch_44px(self):
        from src.ui.touch_keyboard import is_touch_mode, setze_touch_modus
        alt = is_touch_mode()
        setze_touch_modus(True)
        self.addCleanup(setze_touch_modus, alt)
        fid = self._patchen()
        dlg = self._dialog()
        for w in dlg.zeile(fid).values():
            if not hasattr(w, "text") or w.__class__.__name__ != "QLabel":
                self.assertGreaterEqual(w.minimumHeight(), 44, type(w).__name__)
        self.assertGreaterEqual(dlg._btn_neu.minimumHeight(), 44)


if __name__ == "__main__":
    unittest.main()
