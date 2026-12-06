"""VJ-1d: Compositor des Bildschirms (``src/core/vj/bild``) und Textmaske
(``src/ui/vj/text_maske``).

Geprueft: vier Bereiche zeigen Verschiedenes, Dimmer 0 ist schwarz, Farbe
aendert nie den Dimmerwert, Master 128 halbiert, Strobe hat dunkle Phasen,
BLACKOUT ist auch OHNE Ausgabe-Thread (Rohpuffer ohne GM/Blackout) schwarz,
nach dem Blackout kommt derselbe Inhalt mit fortlaufender Phase zurueck, die
Laufschrift wandert, die Textmaske entsteht nur im GUI-Thread.

Gegenprobe (ohne Fix rot): nimmt ``VjAusgabe.ist_schwarz`` den direkten Weg
ueber ``_blackout_wirksam()`` heraus, bleibt das Bild im Rohpuffer-Rueckfall
bunt (``test_blackout_ohne_ausgabe_thread_schwarz`` faellt).
"""
from __future__ import annotations

import os
import threading
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np                                                   # noqa: E402

from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.core.vj import katalog as K                                 # noqa: E402
from src.core.vj.bild import Compositor, TextMasken                  # noqa: E402
from src.core.vj.kanaele import (BereichWerte, Plan, attr_layout,    # noqa: E402
                                 bereich_schluessel, bereiche, werte_aus_frame)

B, H = 160, 90


def _plan(z=2, s=2, texte=()):
    chans = [SimpleNamespace(**c) for c in BP.kanaele(z, s)]
    lay, lo, _ = attr_layout(1, chans)
    t = tuple(texte) + ("",) * (BP.TEXT_PLAETZE - len(texte))
    return Plan(fid=7, universum=32, zeilen=z, spalten=s, layout=lay, lo=lo,
                breite=B, hoehe=H, texte=t)


def _id(s):
    return K.dmx_bereich(K.nach_schluessel(s).id)[0]


def _w(inhalt="vollfarbe", dimmer=255, master=255, rgb=(255, 255, 255),
       strobe=0, text=0, textart=0, tempo=128):
    return BereichWerte(master=master, dimmer=dimmer, r=rgb[0], g=rgb[1], b=rgb[2],
                        strobe=strobe, inhalt=_id(inhalt) if isinstance(inhalt, str)
                        else inhalt, text=text, textart=textart, tempo=tempo)


def _quadranten(img):
    return [img[:H // 2, :B // 2], img[:H // 2, B // 2:],
            img[H // 2:, :B // 2], img[H // 2:, B // 2:]]


class CompositorTest(unittest.TestCase):

    def test_vier_bereiche_verschieden(self):
        c = Compositor(_plan())
        img = c.bild([_w("tunnel"), _w("ringe"), _w("verlauf"),
                      _w("vollfarbe", rgb=(0, 255, 0))], 1.3)
        q = _quadranten(img)
        for i in range(4):
            self.assertTrue(q[i].any(), f"Bereich {i} dunkel")
            for j in range(i + 1, 4):
                self.assertFalse(np.array_equal(q[i], q[j]), (i, j))
        self.assertTrue((q[3][..., 0] == 0).all() and (q[3][..., 1] == 255).all())

    def test_dimmer_0_schwarz(self):
        c = Compositor(_plan())
        img = c.bild([_w(dimmer=0), _w(), _w(master=255), _w()], 0.0)
        q = _quadranten(img)
        self.assertFalse(q[0].any())
        self.assertTrue(q[1].any())

    def test_master_128_halbiert(self):
        voll = Compositor(_plan(1, 1)).bild([_w()], 0.0)
        halb = Compositor(_plan(1, 1)).bild([_w(master=128)], 0.0)
        self.assertEqual(int(voll.max()), 255)
        self.assertAlmostEqual(int(halb.max()), 128, delta=2)

    def test_farbe_faerbt_nur_ein(self):
        """Farbe ist ein Multiplikator: Rot 0 nimmt nur Rot heraus, die
        Helligkeit (Dimmer) bleibt fuer die anderen Kanaele voll."""
        img = Compositor(_plan(1, 1)).bild([_w(rgb=(0, 255, 255))], 0.0)
        self.assertEqual((int(img[..., 0].max()), int(img[..., 1].min())), (0, 255))

    def test_strobe_dunkle_phasen(self):
        c = Compositor(_plan(1, 1), fps=30)
        hell = [bool(c.bild([_w(strobe=255)], n / 30.0, bildnummer=n).any())
                for n in range(30)]
        self.assertTrue(any(hell) and not all(hell), hell)
        offen = [bool(c.bild([_w(strobe=5)], n / 30.0, bildnummer=n).any())
                 for n in range(10)]
        self.assertTrue(all(offen))

    def test_inhalt_0_bei_hellem_bereich_ist_schwarz(self):
        img = Compositor(_plan(1, 1)).bild([_w(inhalt=0)], 0.0)
        self.assertFalse(img.any())

    def test_nach_blackout_gleicher_inhalt_fortlaufende_phase(self):
        """BLACKOUT nullt ALLE Kanaele (auch vj_inhalt, vj_tempo). Danach kommt
        derselbe Inhalt zurueck, die Phase lief durch — nichts startet neu."""
        c = Compositor(_plan(1, 1))
        tunnel = K.nach_schluessel("tunnel").id
        c.bild([_w("tunnel", tempo=192)], 1.0)
        erzeuger = c._bereiche[0].erzeuger
        c.bild([_w("tunnel", tempo=192)], 2.0)
        _id0, ph_vor = c.zustand(0)
        aus = BereichWerte(master=0, dimmer=0, r=0, g=0, b=0, strobe=0,
                           inhalt=0, text=0, textart=0, tempo=0)
        for beat in (2.5, 3.0):
            self.assertFalse(c.bild([aus], beat).any())
        iid, ph_dunkel = c.zustand(0)
        self.assertEqual(iid, tunnel, "Inhalt im Dunkeln gehalten")
        self.assertAlmostEqual(ph_dunkel - ph_vor, 1.0 * 2.0, places=6,
                               msg="Phase lief mit dem gemerkten Tempo (2x) weiter")
        img = c.bild([_w("tunnel", tempo=192)], 3.5)
        self.assertTrue(img.any())
        self.assertIs(c._bereiche[0].erzeuger, erzeuger, "kein Neustart des Inhalts")
        self.assertAlmostEqual(c.zustand(0)[1], ph_dunkel + 1.0, places=6)

    def test_vorwahl_im_dunkeln_wird_uebernommen(self):
        c = Compositor(_plan(1, 1))
        c.bild([_w("tunnel")], 0.0)
        c.bild([_w("ringe", dimmer=0)], 0.5)
        self.assertEqual(c.zustand(0)[0], K.nach_schluessel("ringe").id)

    def test_schwarz_flag_haelt_zustand(self):
        c = Compositor(_plan(1, 1))
        c.bild([_w("tunnel")], 0.0)
        self.assertFalse(c.bild([_w("ringe")], 1.0, schwarz=True).any())
        self.assertEqual(c.zustand(0)[0], K.nach_schluessel("ringe").id)

    def test_gm_im_rohpuffer(self):
        img = Compositor(_plan(1, 1)).bild([_w()], 0.0, gm=0.0)
        self.assertFalse(img.any())

    def test_bereiche_aus_frame(self):
        p = _plan()
        frame = bytearray(512)
        idx = dict(p.layout)
        frame[p.lo + idx["intensity"]] = 200
        frame[p.lo + idx[bereich_schluessel("intensity", 2)]] = 99
        frame[p.lo + idx[bereich_schluessel("vj_inhalt", 1)]] = 24
        b = bereiche(werte_aus_frame(bytes(frame), p.layout, p.lo), 4)
        self.assertEqual((b[2].master, b[2].dimmer, b[1].inhalt, b[0].inhalt),
                         (200, 99, 24, 0))


class TextTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_maske_nur_im_gui_thread(self):
        from src.ui.vj.text_maske import maske_bauen
        m = maske_bauen("Robin")
        self.assertEqual(m.dtype, np.uint8)
        self.assertTrue(m.any())
        fehler = []

        def fremd():
            try:
                maske_bauen("Robin")
            except RuntimeError as e:
                fehler.append(e)
        t = threading.Thread(target=fremd)
        t.start()
        t.join(5)
        self.assertEqual(len(fehler), 1)

    def test_versorger_liefert_und_show_wechsel_verwirft(self):
        from src.ui.vj.text_maske import MaskenVersorger
        tm = TextMasken()
        self.assertIsNone(tm.holen("Robin"))
        v = MaskenVersorger(tm)
        self.assertEqual(v.versorgen(), 1)
        self.assertIsNotNone(tm.holen("Robin"))
        tm.holen("Alt")
        wuensche = tm.wuensche()
        tm.leeren()                                   # Show-Wechsel dazwischen
        self.assertFalse(tm.liefern(wuensche[0][0], np.ones((2, 2)), wuensche[0][1]))
        self.assertEqual(len(tm), 0)

    def _schwerpunkt_x(self, img):
        ys, xs = np.nonzero(img[..., 0] > 128)
        return float(xs.mean()) if len(xs) else None

    def test_laufschrift_wandert(self):
        from src.ui.vj.text_maske import MaskenVersorger
        tm = TextMasken()
        c = Compositor(_plan(1, 1, texte=("Happy Birthday",)), tm)
        lauf = 8 * BP_TEXTART("lauf")
        w = [_w(rgb=(0, 0, 0), text=8, textart=lauf)]      # Hintergrund schwarz
        self.assertFalse(c.bild(w, 0.0).any(), "Maske fehlt noch -> kein Text")
        MaskenVersorger(tm).versorgen()
        xs = [self._schwerpunkt_x(c.bild(w, beat)) for beat in (2.0, 3.0, 4.0)]
        self.assertTrue(all(x is not None for x in xs), xs)
        self.assertGreater(xs[0], xs[1])
        self.assertGreater(xs[1], xs[2])

    def test_text_mitte_steht(self):
        from src.ui.vj.text_maske import MaskenVersorger
        tm = TextMasken()
        c = Compositor(_plan(1, 1, texte=("Robin",)), tm)
        w = [_w(rgb=(0, 0, 0), text=8, textart=0)]
        c.bild(w, 0.0)
        MaskenVersorger(tm).versorgen()
        a = self._schwerpunkt_x(c.bild(w, 1.0))
        b = self._schwerpunkt_x(c.bild(w, 2.0))
        self.assertAlmostEqual(a, b, delta=0.5)
        self.assertAlmostEqual(a, B / 2, delta=B * 0.1)


def BP_TEXTART(schluessel):
    return [s for s, _n in BP.TEXTARTEN].index(schluessel)


class BlackoutOhneAusgabeThreadTest(unittest.TestCase):
    """Echter AppState, kein Ausgabe-Thread: der Renderer liest den Rohpuffer
    (ohne GM/Blackout) — dunkel wird es nur ueber den direkten Weg."""

    def setUp(self):
        from _fixture_quelle import frische_library
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        self.eng = frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        self.state = get_state()
        self.addCleanup(self.state.clear_programmer)
        self.addCleanup(self.state.vj_beenden)

    def _patchen(self):
        fid = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng)
        self.fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        return fid

    def test_blackout_ohne_ausgabe_thread_schwarz(self):
        fid = self._patchen()
        om = self.state.output_manager
        prog = self.state.programmer.setdefault(fid, {})
        prog.update({"intensity": 255, "intensity#1": 255,
                     "vj_inhalt": _id("vollfarbe")})
        self.state._render_frame(0.02)
        om._display_frame.pop(self.fx.universe, None)       # kein gesendeter Frame
        self.assertIsNone(om.get_display_frame(self.fx.universe))
        ausgabe = self.state.vj_ausgabe
        self.assertIsNotNone(ausgabe)
        r = ausgabe.renderer(fid)
        self.assertTrue(r.bild_rechnen().pixel.any(), "Vorbedingung: hell")
        om.set_blackout(True)
        self.addCleanup(om.set_blackout, False)
        om._display_frame.pop(self.fx.universe, None)
        bild = r.bild_rechnen()
        self.assertFalse(bild.pixel.any(), "Blackout ohne Ausgabe-Thread")
        self.assertFalse(ausgabe.anzeige_bild(fid).pixel.any())
        om.set_blackout(False)
        self.assertTrue(r.bild_rechnen().pixel.any(), "kehrt zurueck")

    def test_farbe_aendert_den_dimmer_nie(self):
        from src.core.app_state import channel_occurrence_keys, get_channels_for_patched
        self._patchen()
        adr = {k: self.fx.address + ch.channel_number - 1 for ch, k in
               channel_occurrence_keys(get_channels_for_patched(self.fx))}
        self.state.set_programmer_value(self.fx.fid, "intensity#1", 200)
        for wert in (0, 255, 0):
            for a in ("color_r", "color_g", "color_b"):
                self.state.set_programmer_value(self.fx.fid, a, wert)
            self.state._render_frame(0.02)
            frame = self.state.universes[self.fx.universe].get_all()
            self.assertEqual(frame[adr["intensity#1"] - 1], 200, wert)
            self.assertEqual(frame[adr["intensity"] - 1], 0, "Master bleibt 0")


if __name__ == "__main__":
    unittest.main()
