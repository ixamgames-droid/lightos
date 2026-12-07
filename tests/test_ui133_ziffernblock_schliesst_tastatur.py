"""UI-133 Punkt 1b: Textfeld -> Zahlenfeld schliesst die Windows-Tastatur.

Finger-Probe 07.12. (Windows ARM, Touch): nach einem Tipp ins Textfeld war die
Windows-Bildschirmtastatur offen; der Tipp danach in ein Zahlenfeld oeffnete
den app-eigenen Ziffernblock, die Windows-Tastatur blieb aber offen und
verdeckte ihn halb. Jetzt wird sie vor dem Ziffernblock geschlossen -
``ITipInvocation::Toggle`` nur, wenn sie offen ist (Toggle schaltet um).

Offscreen; alle Windows-Aufrufe sind Attrappen, ``sys.platform`` gemockt."""
from __future__ import annotations

import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication, QLineEdit, QSpinBox, QDoubleSpinBox

from src.ui import touch_keyboard as tk
from src.ui import bildschirm_tastatur as bt

_app = QApplication.instance() or QApplication([])


class _Fenster:
    """Ein gezeigtes Zahl- und ein Textfeld."""

    def __init__(self):
        from PySide6.QtWidgets import QWidget, QVBoxLayout
        self.w = QWidget()
        lay = QVBoxLayout(self.w)
        self.zahl = QSpinBox()
        self.komma = QDoubleSpinBox()
        self.text = QLineEdit()
        for x in (self.zahl, self.komma, self.text):
            lay.addWidget(x)
        self.w.show()
        _app.processEvents()

    def zu(self):
        self.w.close()
        self.w.deleteLater()
        _app.processEvents()


class VerbergenLogikTest(unittest.TestCase):
    def test_offen_wird_umgeschaltet(self):
        um = mock.Mock(return_value=True)
        self.assertTrue(tk._tastatur_verbergen(lambda: True, um))
        um.assert_called_once_with()

    def test_zu_bleibt_zu(self):
        # Toggle auf eine geschlossene Tastatur wuerde sie OEFFNEN.
        um = mock.Mock(return_value=True)
        self.assertFalse(tk._tastatur_verbergen(lambda: False, um))
        um.assert_not_called()

    def test_fehler_bricht_nichts_ab(self):
        def kaputt():
            raise OSError("kein COM")
        self.assertFalse(tk._tastatur_verbergen(lambda: True, kaputt))
        self.assertFalse(tk._tastatur_verbergen(kaputt, mock.Mock()))


class ZiffernblockSchliesstTastaturTest(unittest.TestCase):
    def setUp(self):
        self.f = _Fenster()
        self.um = mock.Mock(return_value=True)
        self.oeffnen = mock.Mock()
        self.patches = [
            mock.patch.object(tk.sys, "platform", "win32"),
            mock.patch.object(tk, "_tip_umschalten", self.um),
            mock.patch.object(bt, "oeffnen", self.oeffnen),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.f.zu()

    def _tipp(self, feld, offen: bool):
        with mock.patch.object(tk, "_tip_sichtbar", return_value=offen):
            tk._oeffnen_wenn_gueltig(feld)

    def test_zahlenfeld_schliesst_offene_tastatur_vor_dem_block(self):
        reihenfolge = []
        self.um.side_effect = lambda: reihenfolge.append("toggle") or True
        self.oeffnen.side_effect = lambda f: reihenfolge.append("block")
        self._tipp(self.f.zahl.lineEdit(), offen=True)
        self.assertEqual(reihenfolge, ["toggle", "block"])

    def test_kommazahl_ebenso(self):
        self._tipp(self.f.komma.lineEdit(), offen=True)
        self.um.assert_called_once()

    def test_zahlenfeld_ohne_offene_tastatur_kein_toggle(self):
        self._tipp(self.f.zahl.lineEdit(), offen=False)
        self.um.assert_not_called()
        self.oeffnen.assert_called_once()

    def test_textfeld_schliesst_nichts(self):
        # Unter Windows ist ein Textfeld kein Ziel des App-Blocks.
        self.assertFalse(tk._windows_tastatur_weg_fuer_ziffernblock(self.f.text))
        self.um.assert_not_called()

    def test_gesperrtes_zahlenfeld_schliesst_nichts(self):
        self.f.zahl.setReadOnly(True)
        self._tipp(self.f.zahl.lineEdit(), offen=True)
        self.um.assert_not_called()


class RahmenVorrangTest(unittest.TestCase):
    """Probe 07.12.: unter Windows 11 (deutsch) zeigte kein Fenster die offene
    Tastatur - nur ``IFrameworkInputPane::Location``. Die geht vor."""

    def test_rahmen_offen_schlaegt_fenster(self):
        u = mock.Mock()
        self.assertTrue(tk._tip_sichtbar(user32=u, dwmapi=mock.Mock(), rahmen=lambda: True))
        u.FindWindowW.assert_not_called()

    def test_rahmen_zu_schlaegt_fenster(self):
        u = mock.Mock()
        self.assertFalse(tk._tip_sichtbar(user32=u, dwmapi=mock.Mock(), rahmen=lambda: False))
        u.FindWindowW.assert_not_called()

    def test_ohne_rahmen_die_fenster(self):
        u = mock.Mock()
        u.FindWindowW.return_value = 0
        self.assertFalse(tk._tip_sichtbar(user32=u, dwmapi=mock.Mock(), rahmen=lambda: None))
        self.assertTrue(u.FindWindowW.called)

    def test_rahmen_fehler_faellt_auf_fenster(self):
        def kaputt():
            raise OSError("kein COM")
        u = mock.Mock()
        u.FindWindowW.return_value = 0
        self.assertFalse(tk._tip_sichtbar(user32=u, dwmapi=mock.Mock(), rahmen=kaputt))
        self.assertTrue(u.FindWindowW.called)

    def test_rahmen_ohne_schnittstelle_none(self):
        ole = mock.Mock()
        ole.CLSIDFromString.return_value = 1         # Fehler
        self.assertIsNone(tk._tip_rahmen_sichtbar(ole32=ole))
        ole.CoCreateInstance.assert_not_called()

    def test_rahmen_ohne_dienst_none(self):
        ole = mock.Mock()
        ole.CLSIDFromString.return_value = 0
        ole.IIDFromString.return_value = 0
        ole.CoInitializeEx.return_value = 0
        ole.CoCreateInstance.return_value = 0x80040154   # REGDB_E_CLASSNOTREG
        self.assertIsNone(tk._tip_rahmen_sichtbar(ole32=ole))
        ole.CoUninitialize.assert_called_once()


class NichtWindowsTest(unittest.TestCase):
    def test_linux_ruft_kein_windows(self):
        f = _Fenster()
        try:
            um = mock.Mock()
            with mock.patch.object(tk.sys, "platform", "linux"), \
                    mock.patch.object(tk, "_tip_umschalten", um), \
                    mock.patch.object(tk, "_tip_sichtbar", return_value=True), \
                    mock.patch.object(bt, "oeffnen"):
                tk._oeffnen_wenn_gueltig(f.zahl.lineEdit())
            um.assert_not_called()
        finally:
            f.zu()


if __name__ == "__main__":
    unittest.main()
