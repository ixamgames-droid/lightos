"""FM-83 Punkt 1 im Fenster-Server — Fixture-Editor einer grossen Matrix.

Befund (Xephyr, echtes Hauptfenster mit Theme, Wegwerf-Daten, 02.12.2026):
„Profil bearbeiten“ einer 20x40-RGB-Matrix (5 Teile, 2400 Kanaele) brauchte
nach dem Datenbank-Fix (#1344) noch 12-15 s bis zum ersten Bild. cProfile:
fast alles in den 2400 ``QComboBox``-Zellen-Widgets der Attribut-Spalte
(``setModel``, ``setCellWidget``, Polieren unter dem App-Stylesheet, rund
500 000 Ereignisse durch die Python-Filter der Anwendung).

Jetzt: Attribut und Weiß-Segment sind gezeichnete Auswahlzellen
(``src/ui/widgets/auswahl_zellen.py``) — EIN Delegate je Tabelle, eine
echte Kombi erst beim Bedienen. Im Fenster-Server danach 0,6-1,0 s.

Die Tests messen keine Zeiten (Rechnerlast), sondern pruefen, dass die
Tabelle keine Zellen-Widgets mehr anlegt, und die Bedienung ueber echte
(simulierte) Maus-, Tastatur- und Touch-Ereignisse.
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                       # noqa: E402
from PySide6.QtCore import QPoint, Qt                               # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QWidget      # noqa: E402

from _fixture_quelle import frische_library                         # noqa: E402
from _qt_lifecycle import destroy_all_top_level_widgets             # noqa: E402

from src.core import led_matrix as LM                               # noqa: E402

_app = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _keine_fenster_uebrig():
    yield
    destroy_all_top_level_widgets(QApplication.instance())


def _pumpen(n: int = 6) -> None:
    for _ in range(n):
        _app.processEvents()


_KANAELE = [("Dimmer 1", "intensity"), ("Weiss 1", "color_w"),
            ("Dimmer 2", "intensity"), ("Weiss 2", "color_w"),
            ("Rot", "color_r"), ("Gruen", "color_g"), ("Blau", "color_b")]


class _Editor(unittest.TestCase):

    def setUp(self):
        from src.ui.widgets import fixture_editor as E
        self.E = E
        self.eng = frische_library(self)

    def _dialog(self, kanaele=_KANAELE, *, zeigen=True):
        dlg = self.E.FixtureEditorDialog()
        self.addCleanup(dlg.deleteLater)
        tab = dlg._tabs.widget(0)
        tab.load_mode_data("Default", [{"name": n, "attribute": a}
                                       for n, a in kanaele])
        if zeigen:
            dlg.resize(900, 700)
            dlg.show()
            QTest.qWaitForWindowExposed(dlg)
            _pumpen()
        return dlg, tab

    @staticmethod
    def _mitte(tab, row, col) -> QPoint:
        tbl = tab._tbl
        idx = tbl.model().index(row, col)
        tbl.scrollTo(idx)
        _pumpen(2)
        return tbl.visualRect(idx).center()

    def _klick(self, tab, row, col):
        QTest.mouseClick(tab._tbl.viewport(), Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier,
                         self._mitte(tab, row, col))
        _pumpen()

    @staticmethod
    def _editor(tab, row, col):
        return tab._tbl.indexWidget(tab._tbl.model().index(row, col))

    def _waehlen_im_popup(self, kombi, text):
        liste = kombi.view()
        self.assertTrue(liste.isVisible(), "Liste ist nicht aufgeklappt")
        i = kombi.findText(text)
        self.assertGreaterEqual(i, 0, text)
        r = liste.visualRect(liste.model().index(i, 0))
        QTest.mouseClick(liste.viewport(), Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, r.center())
        _pumpen()


# ── 1. grosse Matrix: keine Zellen-Widgets ──────────────────────────────
class GrosseMatrixTest(_Editor):

    def test_keine_zellen_kombis_bei_2400_kanaelen(self):
        from src.core.database import fixture_db as fdb
        pid = fdb.create_user_profile(LM.profil_payload(LM.MatrixAngaben(
            modell="Gross", breite_px=20, hoehe_px=40)), engine=self.eng)
        dlg = self.E.FixtureEditorDialog(None, fixture_id=pid)
        self.addCleanup(dlg.deleteLater)
        tabs = [dlg._tabs.widget(i) for i in range(dlg._tabs.count())]
        self.assertEqual(sum(len(t.channels) for t in tabs), 2400)
        # Vorher je Kanal eine Kombi (2400) — jetzt nur die Kopf-Kombis und
        # je Tabelle eine unsichtbare Stilvorlage.
        kombis = dlg.findChildren(QComboBox)
        self.assertLess(len(kombis), 20, f"{len(kombis)} Kombis im Dialog")
        for t in tabs:
            tbl = t._tbl
            self.assertEqual(
                [tbl.cellWidget(r, c) for r in range(tbl.rowCount())
                 for c in range(tbl.columnCount()) if tbl.cellWidget(r, c)],
                [], "Zellen-Widget in der Kanaltabelle")
            self.assertLess(len(tbl.viewport().findChildren(QWidget)), 5)
        # Jede Zeile zeigt trotzdem ihr Attribut.
        t = tabs[2]
        self.assertEqual([t.zelle_text(r, self.E.ATTR_COL) for r in range(3)],
                         [c["attribute"] for c in t.channels[:3]])

    def test_neu_bauen_legt_auch_keine_an(self):
        _dlg, tab = self._dialog(zeigen=False)
        for _ in range(3):
            tab._add_channel()
        tab._set_attr(0, "color_w")              # Segmentzellen neu
        self.assertEqual(tab._tbl.viewport().findChildren(QComboBox), [])


# ── 2. Bedienung: Maus ───────────────────────────────────────────────────
class MausTest(_Editor):

    def test_klick_klappt_auf_und_waehlt(self):
        dlg, tab = self._dialog()
        geaendert = []
        tab.kanaele_geaendert.connect(lambda: geaendert.append(1))
        tab._tbl.selectRow(5)
        self._klick(tab, 4, self.E.ATTR_COL)
        kombi = self._editor(tab, 4, self.E.ATTR_COL)
        self.assertIsNotNone(kombi, "Klick oeffnet keine Auswahl")
        self.assertTrue(kombi.view().isVisible(), "Liste nicht aufgeklappt")
        self.assertEqual(kombi.currentText(), "color_r")
        # Wie das fruehere Zellen-Widget: der Klick laesst die Auswahl stehen
        # (- Kanal / Hoch / Runter wirken weiter auf die gewaehlte Zeile).
        self.assertEqual({i.row() for i in tab._tbl.selectedIndexes()}, {5})
        self._waehlen_im_popup(kombi, "strobe")
        self.assertEqual(tab.channels[4]["attribute"], "strobe")
        self.assertEqual(tab.zelle_text(4, self.E.ATTR_COL), "strobe")
        self.assertTrue(geaendert, "kanaele_geaendert fehlt (3D-Vorschau)")
        self.assertIsNone(self._editor(tab, 4, self.E.ATTR_COL),
                          "Editor bleibt nach der Wahl offen")
        self.assertEqual(tab._tbl.state(), tab._tbl.State.NoState)
        # Speichern liest den neuen Wert
        self.assertEqual(tab.get_data()[1][4]["attribute"], "strobe")

    def test_segment_nur_an_dimmern(self):
        _dlg, tab = self._dialog()
        col = self.E.SEGMENT_COL
        self._klick(tab, 1, col)                  # Weiss: graue Zelle
        self.assertIsNone(self._editor(tab, 1, col))
        self._klick(tab, 2, col)                  # Dimmer 2
        kombi = self._editor(tab, 2, col)
        self.assertIsNotNone(kombi)
        self.assertEqual([kombi.itemText(i) for i in range(kombi.count())],
                         ["—", "1", "2"])
        self.assertIn("Weiß-Segment", kombi.toolTip())
        self._waehlen_im_popup(kombi, "2")
        self.assertEqual(tab.channels[2]["segment"], 1)
        self.assertEqual(tab.zelle_text(2, col), "2")

    def test_attributwechsel_baut_segmentzellen_nach(self):
        _dlg, tab = self._dialog()
        col = self.E.SEGMENT_COL
        self._klick(tab, 4, self.E.ATTR_COL)      # Rot -> Dimmer
        self._waehlen_im_popup(self._editor(tab, 4, self.E.ATTR_COL), "intensity")
        self.assertEqual(tab.auswahl_eintraege(4, col), ["—", "1", "2"])
        self._klick(tab, 4, col)
        self.assertIsNotNone(self._editor(tab, 4, col))

    def test_daneben_klicken_schliesst_ohne_aenderung(self):
        _dlg, tab = self._dialog()
        self._klick(tab, 0, self.E.ATTR_COL)
        kombi = self._editor(tab, 0, self.E.ATTR_COL)
        kombi.view().window().close()             # Liste zu, nichts gewaehlt
        _pumpen()
        self.assertIsNone(self._editor(tab, 0, self.E.ATTR_COL))
        self.assertEqual(tab.channels[0]["attribute"], "intensity")

    def test_unbekanntes_attribut_bleibt_sichtbar(self):
        """Die alte Kombi zeigte ein Attribut ausserhalb der Liste still als
        „intensity“; die gezeichnete Zelle zeigt den echten Wert."""
        _dlg, tab = self._dialog([("Fein", "dimmer_fine"), ("R", "color_r")])
        self.assertEqual(tab.zelle_text(0, self.E.ATTR_COL), "dimmer_fine")
        self._klick(tab, 0, self.E.ATTR_COL)
        kombi = self._editor(tab, 0, self.E.ATTR_COL)
        self.assertEqual(kombi.currentText(), "dimmer_fine")
        kombi.view().window().close()
        _pumpen()
        self.assertEqual(tab.channels[0]["attribute"], "dimmer_fine")


# ── 3. Bedienung: Tastatur und Touch ─────────────────────────────────────
class TastaturTouchTest(_Editor):

    def test_leertaste_klappt_auf_esc_bricht_ab(self):
        _dlg, tab = self._dialog()
        tbl = tab._tbl
        tbl.setFocus()
        tbl.setCurrentCell(0, self.E.ATTR_COL)
        QTest.keyClick(tbl, Qt.Key.Key_Space)
        _pumpen()
        kombi = self._editor(tab, 0, self.E.ATTR_COL)
        self.assertIsNotNone(kombi)
        self.assertTrue(kombi.view().isVisible())
        QTest.keyClick(kombi.view(), Qt.Key.Key_Escape)
        _pumpen()
        self.assertIsNone(self._editor(tab, 0, self.E.ATTR_COL))
        self.assertEqual(tab.channels[0]["attribute"], "intensity")

    def test_f2_pfeil_return_waehlt(self):
        _dlg, tab = self._dialog()
        tbl = tab._tbl
        tbl.setFocus()
        tbl.setCurrentCell(4, self.E.ATTR_COL)     # color_r
        QTest.keyClick(tbl, Qt.Key.Key_F2)
        _pumpen()
        kombi = self._editor(tab, 4, self.E.ATTR_COL)
        QTest.keyClick(kombi.view(), Qt.Key.Key_Down)
        QTest.keyClick(kombi.view(), Qt.Key.Key_Return)
        _pumpen()
        self.assertEqual(tab.channels[4]["attribute"], "color_g")
        self.assertIsNone(self._editor(tab, 4, self.E.ATTR_COL))
        self.assertTrue(tbl.hasFocus(), "Fokus kehrt nicht zur Tabelle zurueck")

    def test_finger_tippen_klappt_auf(self):
        _dlg, tab = self._dialog()
        geraet = QTest.createTouchDevice()
        pos = self._mitte(tab, 4, self.E.ATTR_COL)
        vp = tab._tbl.viewport()
        QTest.touchEvent(vp, geraet).press(0, pos, vp).commit()
        QTest.touchEvent(vp, geraet).release(0, pos, vp).commit()
        _pumpen(10)
        kombi = self._editor(tab, 4, self.E.ATTR_COL)
        self.assertIsNotNone(kombi, "Tippen oeffnet keine Auswahl")
        self.assertTrue(kombi.view().isVisible())


# ── 4. Ansehen-Modus, Randfaelle ─────────────────────────────────────────
class RandfaelleTest(_Editor):

    def test_ansehen_klappt_nicht_auf(self):
        dlg, tab = self._dialog()
        tab.nur_ansehen()
        _pumpen()
        self._klick(tab, 0, self.E.ATTR_COL)
        self._klick(tab, 0, self.E.SEGMENT_COL)
        self.assertIsNone(self._editor(tab, 0, self.E.ATTR_COL))
        self.assertIsNone(self._editor(tab, 0, self.E.SEGMENT_COL))
        self.assertFalse(tab._auswahl.bedienbar(
            tab._tbl.model().index(0, self.E.ATTR_COL)))
        self.assertFalse(dlg.grab().isNull())     # Zeichnen gesperrt: kein Fehler

    def test_ein_kanal_und_leerer_modus(self):
        dlg, tab = self._dialog([("Nur", "intensity")])
        self.assertEqual(tab.zelle_text(0, self.E.ATTR_COL), "intensity")
        # Dimmer ohne Weiss-Kanal: nur „keine Zuordnung“ waehlbar
        self.assertEqual(tab.auswahl_eintraege(0, self.E.SEGMENT_COL), ["—"])
        tab.load_mode_data("Leer", [])
        _pumpen()
        self.assertEqual(tab._tbl.rowCount(), 0)
        self.assertIsNone(tab.auswahl_eintraege(0, self.E.ATTR_COL))
        tab.zelle_waehlen(0, self.E.ATTR_COL, "strobe")   # nichts passiert
        self.assertFalse(dlg.grab().isNull())

    def test_groessenaenderung_bei_offener_liste(self):
        dlg, tab = self._dialog()
        tab._tbl.selectRow(3)
        self._klick(tab, 4, self.E.ATTR_COL)
        kombi = self._editor(tab, 4, self.E.ATTR_COL)
        self.assertIsNotNone(kombi)
        dlg.resize(dlg.width() + 150, dlg.height() + 80)
        _pumpen()
        self._waehlen_im_popup(kombi, "shutter")
        self.assertEqual(tab.channels[4]["attribute"], "shutter")
        self.assertEqual({i.row() for i in tab._tbl.selectedIndexes()}, {3})
        dlg.resize(500, 420)
        _pumpen()
        self.assertFalse(dlg.grab().isNull())

    def test_zeile_loeschen_waehrend_nichts_offen(self):
        """Auswahl -> Zeile loeschen -> Zellen zeigen die nachgerueckten
        Werte (kein veraltetes Zellen-Widget)."""
        _dlg, tab = self._dialog()
        tab._tbl.selectRow(0)
        tab._del_channel()
        self.assertEqual([tab.zelle_text(r, self.E.ATTR_COL) for r in range(3)],
                         ["color_w", "intensity", "color_w"])


if __name__ == "__main__":
    unittest.main()
