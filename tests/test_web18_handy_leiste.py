"""WEB-18: Handy-Leiste — Werkzeugknoepfe im Bearbeiten-Modus sichtbar.

Klicktest 23.11.2026: bei 1600x900 lagen „Automatisch füllen / Entfernen /
Alles leeren“ unter dem Raster in der Rollflaeche und waren nur als Rand zu
sehen. Jetzt sitzen sie fest unter der Rollflaeche, brechen um und sind im
Touch-Modus 44 px hoch.
"""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LIGHTOS_PREFS_DIR"] = tempfile.mkdtemp(prefix="lightos_prefs_web18_")

from PySide6.QtCore import QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.ui import touch_keyboard
from src.ui.virtualconsole.vc_canvas import VCCanvas
from src.ui.virtualconsole.vc_handy_leiste import HandyKonsolenLeiste

_app = QApplication.instance() or QApplication([])


def _warte(bedingung, ms=2000):
    """Auf eine Bedingung warten statt fester Wartezeit."""
    rest = ms
    while not bedingung() and rest > 0:
        QTest.qWait(10)
        rest -= 10
    return bedingung()


class HandyLeisteKnoepfeTest(unittest.TestCase):

    def _leiste(self, hoehe=560):
        canvas = VCCanvas()
        leiste = HandyKonsolenLeiste(canvas)
        leiste.resize(320, hoehe)
        leiste.show()
        leiste.set_edit_mode(True)
        _warte(lambda: leiste.isVisible(), 2000)
        _app.processEvents()
        self.addCleanup(canvas.deleteLater)
        self.addCleanup(leiste.deleteLater)
        self.addCleanup(leiste.close)
        return leiste

    def _knoepfe(self, leiste):
        return (leiste._btn_fuellen, leiste._btn_entfernen, leiste._btn_leeren,
                leiste._btn_aussehen, leiste._btn_gruppe)

    def _ganz_sichtbar(self, leiste, knopf):
        oben_links = knopf.mapTo(leiste, knopf.rect().topLeft())
        r = QRect(oben_links, knopf.size())
        return (leiste.rect().contains(r)
                and knopf.visibleRegion().boundingRect().size() == knopf.size())

    def test_knoepfe_ohne_rollen_ganz_sichtbar(self):
        leiste = self._leiste()
        for knopf in self._knoepfe(leiste):
            _warte(lambda: self._ganz_sichtbar(leiste, knopf), 2000)
            self.assertTrue(self._ganz_sichtbar(leiste, knopf), knopf.text())
        # nicht uebereinander (Umbruch statt Stauchen) und Text nicht gequetscht
        rects = [QRect(k.mapTo(leiste, k.rect().topLeft()), k.size())
                 for k in self._knoepfe(leiste)]
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                self.assertFalse(a.intersects(b))
        for k in self._knoepfe(leiste):
            self.assertGreaterEqual(k.width(), k.sizeHint().width())

    def test_touch_modus_44_px(self):
        alt = touch_keyboard.is_touch_mode()
        touch_keyboard.setze_touch_modus(True)
        self.addCleanup(touch_keyboard.setze_touch_modus, alt)
        leiste = self._leiste(hoehe=620)
        for knopf in self._knoepfe(leiste):
            _warte(lambda: knopf.height() >= 44, 2000)
            self.assertGreaterEqual(knopf.height(), 44, knopf.text())
            self.assertTrue(self._ganz_sichtbar(leiste, knopf), knopf.text())

    def test_maus_hoehe_unveraendert(self):
        leiste = self._leiste()
        for knopf in self._knoepfe(leiste):
            self.assertEqual(knopf.height(), 36)


if __name__ == "__main__":
    unittest.main()
