"""UI-146 Rest (Punkte 5-8): Klicktest-Befunde Befehlszeile/Paletten.

5. '1 thru 5 80' (ohne @) und '1 thru' (ohne Ende) wurden still angenommen.
6. 'all @ full' setzte Werte, markierte die Geraete aber nicht.
7. Doppelte Palettennamen ohne Hinweis, kein Umbenennen im Kontextmenue.
8. Kosmetik: lange Palettennamen ohne „…", lange Fehlermeldung drueckte das
   Eingabefeld zusammen, Kacheln unter einem grossen Leerraum.
Punkt 9 (Programmer nach Neustart aktiv) ist bewusst unveraendert.
"""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import (                                    # noqa: E402
    QApplication, QInputDialog, QMenu, QVBoxLayout, QWidget,
)

from src.core.cmdline.parser import ErrorCommand, execute, parse   # noqa: E402

from _qt_lifecycle import destroy_all_top_level_widgets           # noqa: E402


def _app():
    return QApplication.instance() or QApplication([])


class _Fx:
    def __init__(self, fid):
        self.fid = fid


class _State:
    """Minimal-State mit Auswahl-Vertrag (ohne Kopf-Bibliothek)."""

    def __init__(self, fids):
        self._fx = [_Fx(f) for f in fids]
        self.sel = []
        self.cells = None
        self.writes = []

    def get_patched_fixtures(self):
        return list(self._fx)

    def set_selected_fids(self, fids):
        self.sel = list(fids)

    def get_selected_fids(self):
        return list(self.sel)

    def set_selected_cells(self, cells):
        self.cells = list(cells)

    def set_programmer_value(self, fid, attr, val, head=None):
        self.writes.append((fid, attr, val, head))


class Punkt5Meldungen(unittest.TestCase):
    def test_thru_mit_wert_ohne_at_meldet(self):
        st = _State(range(1, 15))
        res = execute("1 thru 5 80", st)
        self.assertFalse(res.ok)
        self.assertIn("'@'", res.message)
        self.assertIn("1 thru 5 @ 80", res.message)
        self.assertEqual(st.sel, [], "nichts still gewaehlt")
        self.assertEqual(st.writes, [])

    def test_thru_ohne_ende_meldet(self):
        st = _State(range(1, 15))
        res = execute("1 thru", st)
        self.assertFalse(res.ok)
        self.assertIn("thru", res.message)
        self.assertIn("ohne Ende", res.message)
        self.assertEqual(st.sel, [])

    def test_unverstandener_rest_meldet(self):
        res = execute("1 thru 5 blabla", _State(range(1, 6)))
        self.assertFalse(res.ok)
        self.assertIn("blabla", res.message)

    def test_zahl_nach_kopf_oder_abzug_meldet(self):
        """Pruefer-Nachbesserung: nach einem Kopf ('1:2 3') oder einem Abzug
        ('1 thru 10 - 5 60') wurde die naechste Zahl still mitgewaehlt."""
        for text in ("1:2 3", "1 2:1", "1:1 1:2", "1 thru 10 - 5 60",
                     "1 thru 10 minus 5 6", "1 thru 5 -"):
            with self.subTest(text=text):
                st = _State(range(1, 61))
                res = execute(text, st)
                self.assertFalse(res.ok, text)
                self.assertEqual(st.sel, [], text)
                self.assertIsNone(st.cells, text)
                self.assertEqual(st.writes, [], text)

    def test_bestand_bleibt(self):
        for text in ("1 thru 5", "1 + 3", "1 thru 5 - 3", "1 thru 5 @ 80",
                     "1 thru 5 r 200", "all", "1 plus 2", "1 - 2 - 3",
                     "1 thru 5 - 2 + 4", "1:1 + 1:2", "1:1 + 2",
                     "1 thru 5 - 3 @ 50"):
            with self.subTest(text=text):
                self.assertNotIsInstance(parse(text), ErrorCommand, text)
                self.assertTrue(execute(text, _State(range(1, 6))).ok, text)


class Punkt6AuswahlSichtbar(unittest.TestCase):
    def test_all_at_full_waehlt_alle(self):
        st = _State(range(1, 15))
        res = execute("all @ full", st)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(len(st.writes), 14)
        self.assertEqual(st.sel, list(range(1, 15)))

    def test_thru_at_waehlt_die_genannten(self):
        st = _State(range(1, 10))
        self.assertTrue(execute("1 thru 5 @ 80", st).ok)
        self.assertEqual(st.sel, [1, 2, 3, 4, 5])

    def test_ohne_getippte_auswahl_bleibt_sie(self):
        st = _State(range(1, 10))
        st.sel = [3]
        self.assertTrue(execute("@ 50", st).ok)
        self.assertEqual(st.sel, [3])

    def test_fehlschlag_aendert_auswahl_nicht(self):
        st = _State([1, 2])
        st.sel = [2]
        self.assertFalse(execute("7 @ 50", st).ok)
        self.assertEqual(st.sel, [2])


class _PaletteBasis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def setUp(self):
        from src.core.engine.palette import PaletteManager, PaletteType
        from src.ui.views.palette_view import PalettePage
        self.mgr = PaletteManager()
        self.mgr._palettes.clear()
        self.ptype = PaletteType.COLOR
        self.host = QWidget()
        lay = QVBoxLayout(self.host)
        self.page = PalettePage(self.ptype, self.mgr)
        lay.addWidget(self.page)
        self.host.resize(700, 400)
        self.host.show()
        self.addCleanup(destroy_all_top_level_widgets)

    def _aufzeichnen(self, name):
        with mock.patch.object(QInputDialog, "getText",
                               return_value=(name, True)), \
                mock.patch.object(self.page, "_target_fids", return_value=None), \
                mock.patch.object(self.page, "_nur_weiss", return_value=False), \
                mock.patch("src.core.engine.palette.Palette.record_from_programmer"):
            self.page._record_new()

    def _namen(self):
        return sorted(p.name for p in self.mgr.get_by_type(self.ptype))


class Punkt7Paletten(_PaletteBasis):
    def test_doppelter_name_bekommt_zusatz_und_hinweis(self):
        self._aufzeichnen("Rot Buehne")
        self.assertEqual(self.page._hinweis.text(), "")
        self._aufzeichnen("Rot Buehne")
        self.assertEqual(self._namen(), ["Rot Buehne", "Rot Buehne (2)"])
        self.assertIn("Rot Buehne (2)", self.page._hinweis.text())
        self._aufzeichnen("rot buehne")
        self.assertIn("rot buehne (3)", self._namen())

    def test_kontextmenue_hat_umbenennen(self):
        self._aufzeichnen("Blau")
        pal = self.mgr.get_by_type(self.ptype)[0]
        gesehen = []

        class _Menu(QMenu):
            def exec(self, *_a, **_k):                     # noqa: A003
                gesehen.extend(a.text() for a in self.actions())
                return None

        with mock.patch("PySide6.QtWidgets.QMenu", _Menu):
            from src.ui.views.palette_view import PaletteButton
            btn = self.page.findChildren(PaletteButton)[0]
            self.page._context(pal, btn)
        self.assertIn("Umbenennen…", gesehen)
        # Sicherheit/Bestand: die alten Punkte bleiben.
        for t in ("Anwenden", "Überschreiben (Programmer)", "Löschen"):
            self.assertIn(t, gesehen)

    def test_umbenennen(self):
        self._aufzeichnen("Blau")
        self._aufzeichnen("Gruen")
        blau = next(p for p in self.mgr.get_by_type(self.ptype) if p.name == "Blau")
        with mock.patch.object(QInputDialog, "getText",
                               return_value=("Tiefblau", True)):
            self.page._rename(blau)
        self.assertEqual(self._namen(), ["Gruen", "Tiefblau"])
        from src.ui.views.palette_view import PaletteButton
        tips = [b.toolTip() for b in self.page.findChildren(PaletteButton)]
        self.assertIn("Tiefblau", tips)
        # Umbenennen auf einen vergebenen Namen -> Zusatz statt Doppel.
        with mock.patch.object(QInputDialog, "getText",
                               return_value=("Gruen", True)):
            self.page._rename(blau)
        self.assertEqual(self._namen(), ["Gruen", "Gruen (2)"])
        # Abbrechen aendert nichts.
        with mock.patch.object(QInputDialog, "getText",
                               return_value=("Egal", False)):
            self.page._rename(blau)
        self.assertEqual(blau.name, "Gruen (2)")

    def test_alte_show_mit_doppelten_namen_laedt(self):
        """Abwaertskompatibel: eine Alt-Show mit zwei gleichnamigen Paletten
        laedt unveraendert (kein Umbenennen beim Laden)."""
        from src.core.engine.palette import Palette
        alt = {"palettes": [
            Palette(name="Rot", type=self.ptype, values={"color_r": 255}).to_dict(),
            Palette(name="Rot", type=self.ptype, values={"color_r": 200}).to_dict(),
        ]}
        self.mgr.from_dict(alt)
        self.assertEqual(self._namen(), ["Rot", "Rot"])


class Punkt8Kosmetik(_PaletteBasis):
    def test_langer_name_endet_mit_auslassung(self):
        lang = "Grundstimmung beim Einlass mit warmem Licht"
        self._aufzeichnen(lang)
        from src.ui.views.palette_view import PaletteButton
        btn = self.page.findChildren(PaletteButton)[0]
        self.assertTrue(btn.text().endswith("…"), btn.text())
        self.assertTrue(lang.startswith(btn.text()[:-1]))
        self.assertEqual(btn.toolTip(), lang)

    def test_kacheln_oben(self):
        from PySide6.QtCore import Qt
        al = self.page._grid.alignment()
        self.assertTrue(al & Qt.AlignmentFlag.AlignTop)

    def test_lange_meldung_drueckt_eingabe_nicht(self):
        from src.ui.widgets.command_line import CommandLine
        host = QWidget()
        lay = QVBoxLayout(host)
        cmd = CommandLine()
        lay.addWidget(cmd)
        host.resize(1100, 60)
        host.show()
        QApplication.processEvents()
        cmd._set_status(True, "ok")
        QApplication.processEvents()
        breite_vorher = cmd._edit.width()
        lang = "Unbekannter Befehl: 'blabla 99'. " + "Tipp: '1 thru 5 @ 80' " * 8
        cmd._set_status(False, lang)
        host.resize(1100, 61)
        QApplication.processEvents()
        host.resize(1100, 60)
        QApplication.processEvents()
        self.assertGreaterEqual(cmd._edit.width(), breite_vorher - 2)
        self.assertEqual(cmd._status.text(), lang)
        self.assertTrue(cmd._status.elidierter_text().endswith("…"))
        self.assertEqual(cmd._status.toolTip(), lang)


if __name__ == "__main__":
    unittest.main()
