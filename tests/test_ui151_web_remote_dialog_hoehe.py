"""UI-151: Web-Remote-Dialog passt auf den Bildschirm.

Befund (Finger-Probe, 2880 x 1920 bei 200 %): mit aufgeklapptem „Erweitert“
und QR-Code war der Dialog hoeher als der Bildschirm; „Feste Fernbedienung“
war erst nach Hochschieben des Fensters erreichbar.

Die verfuegbare Bildschirmflaeche wird hier gemockt (klein), der Dialog
wirklich gebaut und bedient. Der Server wird nie gestartet (``steuerung`` ist
ein Stub), die Einstellungen liegen in einem Wegwerf-Ordner.
"""
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LIGHTOS_PREFS_DIR"] = tempfile.mkdtemp(prefix="lightos_prefs_ui151_")

from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtWidgets import (QApplication, QCheckBox, QPushButton, QWidget,  # noqa: E402
                               QScrollArea, QToolButton)

from src.ui import ziehen_scrollen as zs  # noqa: E402
from src.ui.widgets import dialog_groesse as DG  # noqa: E402
from src.ui.widgets import web_remote_dialog as wrd  # noqa: E402
from src.web import handy_verbindung as hv  # noqa: E402
from src.web import remote_settings  # noqa: E402
import src.web.app as web_app  # noqa: E402

_app = QApplication.instance() or QApplication([])

IP = "192.0.2.10"
WLAN = hv.Schnittstelle("WLAN", (IP,))
NAMEN = ("lan_remote_enabled", "vc_remote_enabled", "laser_vom_handy",
         "feste_seite_enabled", "roh_dmx_enabled")


class _Steuerung:
    def __init__(self):
        self.laeuft_ = True
        self.bind = "0.0.0.0"
        self.meldungen = []

    def laeuft(self):
        return self.laeuft_

    def starten(self):
        self.laeuft_ = True

    def neu_starten(self):
        pass

    def melde(self, text):
        self.meldungen.append(text)


def _warte(bedingung, runden=200):
    for _ in range(runden):
        if bedingung():
            return True
        _app.processEvents()
    return bedingung()


class WebRemoteDialogHoeheTest(unittest.TestCase):

    def setUp(self):
        for name in NAMEN:
            remote_settings.save_settings({name: False})
        self.addCleanup(lambda: [remote_settings.save_settings({n: False})
                                 for n in NAMEN])
        self.st = _Steuerung()
        self.flaeche = QRect(0, 0, 1440, 420)
        for ziel, name, wert in (
                (web_app, "is_running", lambda: self.st.laeuft_),
                (web_app, "bind_host", lambda: self.st.bind),
                (web_app, "erlaubte_hosts", lambda: None),
                (web_app, "get_lan_ip", lambda: IP),
                (hv, "lese_schnittstellen", lambda: [WLAN]),
                (hv, "standard_adresse", lambda: IP),
                (DG, "verfuegbare_flaeche", lambda _w=None: QRect(self.flaeche))):
            fleck = mock.patch.object(ziel, name, wert)
            fleck.start()
            self.addCleanup(fleck.stop)

    def _dialog(self):
        dlg = wrd.WebRemoteDialog(None, steuerung=self.st,
                                  laser_bestaetigen=lambda _p: False)
        self.addCleanup(dlg.deleteLater)
        self.addCleanup(dlg.close)
        return dlg

    def _alles_auf(self, dlg):
        """Handy-Konsole + LAN (QR-Code), „Erweitert“ auf, feste Seite an —
        der hoechste Zustand des Dialogs."""
        dlg.show()
        _app.processEvents()
        dlg.findChild(QCheckBox, "web_remote_lan").setChecked(True)
        dlg.findChild(QCheckBox, "web_remote_handy_konsole").setChecked(True)
        dlg.findChild(QToolButton, "web_remote_erweitert").setChecked(True)
        dlg.findChild(QCheckBox, "web_remote_feste_seite").setChecked(True)
        self.assertTrue(_warte(lambda: dlg.qr_feld.hat_code()), "kein QR-Code")
        for _ in range(5):
            _app.processEvents()

    def _grenze(self, dlg):
        return DG.groesste_fenstergroesse(dlg)

    def test_dialog_ist_nie_hoeher_als_der_bildschirm(self):
        dlg = self._dialog()
        self._alles_auf(dlg)
        grenze = self._grenze(dlg)
        rb = dlg.findChild(QScrollArea, "web_remote_rollbereich")
        self.assertIsNotNone(rb, "Inhalt liegt in keinem Rollbereich")
        self.assertLessEqual(dlg.height(), grenze.height(),
                             "Dialog hoeher als die verfuegbare Bildschirmflaeche")
        self.assertLessEqual(dlg.width(), grenze.width())
        self.assertGreater(rb.verticalScrollBar().maximum(), 0,
                           "Inhalt muesste hier rollen")

    def test_alle_schalter_erreichbar(self):
        dlg = self._dialog()
        self._alles_auf(dlg)
        rb = dlg.findChild(QScrollArea, "web_remote_rollbereich")
        hoehe = self._grenze(dlg).height()
        for name in ("web_remote_handy_verbinden", "web_remote_handy_konsole",
                     "web_remote_lan", "web_remote_laser_vom_handy",
                     "web_remote_erweitert", "web_remote_feste_seite",
                     "web_remote_roh_dmx", "web_remote_feste_link_kopieren"):
            w = dlg.findChild(QWidget, name)
            self.assertIsNotNone(w, name)
            rb.ensureWidgetVisible(w, 0, 0)
            _app.processEvents()
            oben = w.mapTo(dlg, QPoint(0, 0)).y()
            unten = w.mapTo(dlg, QPoint(0, w.height())).y()
            sicht = rb.viewport().mapTo(dlg, QPoint(0, 0)).y()
            sicht_unten = sicht + rb.viewport().height()
            self.assertGreaterEqual(oben, sicht, name)
            self.assertLessEqual(unten, sicht_unten, name)
            self.assertLessEqual(unten, hoehe, name)
        # Schliessen und Schluessel erneuern liegen ausserhalb des Rollbereichs
        for name in ("web_remote_schliessen", "web_remote_schluessel_erneuern"):
            k = dlg.findChild(QPushButton, name)
            self.assertFalse(rb.isAncestorOf(k), name)
            self.assertLessEqual(k.mapTo(dlg, QPoint(0, k.height())).y(),
                                 dlg.height(), name)

    def test_aufklappen_zeigt_den_bereich_sofort(self):
        dlg = self._dialog()
        dlg.show()
        _app.processEvents()
        dlg.findChild(QCheckBox, "web_remote_lan").setChecked(True)
        dlg.findChild(QCheckBox, "web_remote_handy_konsole").setChecked(True)
        _warte(lambda: dlg.qr_feld.hat_code())
        dlg.findChild(QToolButton, "web_remote_erweitert").setChecked(True)
        _app.processEvents()
        rb = dlg.findChild(QScrollArea, "web_remote_rollbereich")
        fest = dlg.findChild(QCheckBox, "web_remote_feste_seite")
        oben = fest.mapTo(rb.viewport(), QPoint(0, 0)).y()
        self.assertGreaterEqual(oben, 0)
        self.assertLessEqual(oben + fest.height(), rb.viewport().height(),
                             "„Feste Fernbedienung“ nach dem Aufklappen nicht sichtbar")

    def test_genug_platz_kein_rollen_und_dialog_waechst_mit(self):
        self.flaeche = QRect(0, 0, 1920, 2400)
        dlg = self._dialog()
        dlg.show()
        _app.processEvents()
        vorher = dlg.height()
        self._alles_auf(dlg)
        rb = dlg.findChild(QScrollArea, "web_remote_rollbereich")
        self.assertTrue(_warte(lambda: rb.verticalScrollBar().maximum() == 0))
        self.assertGreater(dlg.height(), vorher + 200, "Dialog folgt dem Inhalt")
        # Zuklappen: der Dialog wird wieder kleiner
        mit = dlg.height()
        dlg.findChild(QToolButton, "web_remote_erweitert").setChecked(False)
        self.assertTrue(_warte(lambda: dlg.height() < mit))

    def test_finger_wischen_rollt_den_inhalt(self):
        f = zs.einrichten(_app)
        alt_aktiv = f.aktiv
        f.aktiv = True
        self.addCleanup(setattr, f, "aktiv", alt_aktiv)
        self.addCleanup(f._abbrechen)
        self.addCleanup(f.schwung_stoppen)
        dlg = self._dialog()
        self._alles_auf(dlg)
        rb = dlg.findChild(QScrollArea, "web_remote_rollbereich")
        bar = rb.verticalScrollBar()
        bar.setValue(0)
        _app.processEvents()
        from PySide6.QtTest import QTest
        dev = QTest.createTouchDevice()
        status = dlg.findChild(type(dlg.lbl_status), "web_remote_status")
        v = status
        start = QPoint(20, 5)
        QTest.touchEvent(v, dev).press(0, start, v).commit()
        for dy in range(-10, -160, -15):
            QTest.touchEvent(v, dev).move(0, start + QPoint(0, dy), v).commit()
        QTest.touchEvent(v, dev).release(0, start + QPoint(0, -160), v).commit()
        f.schwung_stoppen()
        self.assertTrue(_warte(lambda: bar.value() > 0), "Wischen rollt nicht")


if __name__ == "__main__":
    unittest.main()
