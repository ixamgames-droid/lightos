"""VJ-20: Schrift auf Bildschirmen drehen (``src/core/vj/drehung.py``).

Geprueft:

* Winkel je Bewegungskurve bei festen Beat-Positionen: gleichmaessig, im
  Takt, rueckwaerts, Bounce (Start auf dem Beat, Ueberschwingen, Einrasten),
  Pendeln (Umkehr auf dem Beat), Schritt, frei (U/min auf der Uhr).
* Bild: gedreht != ungedreht; Z 180° = Punktspiegelung um die Mitte; X 90°
  = (fast) leer; gedrehter Text wird nie abgeschnitten (Rand bleibt frei).
* Abwaertskompatibilitaet: alte Textart-Werte (0 … 31) rendern byte-gleich
  zum Stand vor VJ-20 (Pruefsumme mit synthetischer Maske, ohne Qt-Schrift);
  Kanalbelegung alter Profile unveraendert; ein vor VJ-20 angelegtes Profil
  bekommt nur die neuen Stufen angehaengt; Alt-Show laedt und rendert gleich.
* Tempo ueber ``vj_tempo`` und Rundreise der Drehung als dict (Grundlage fuer
  die kommende Text-Ebene im Editor).

Gegenprobe (ohne Fix rot): ``drehung.passung`` liefert immer 1.0 ->
``test_nie_abgeschnitten`` faellt; Drehen-Weg vor den alten Arten statt
dahinter -> ``test_alte_textarten_byte_gleich`` faellt.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np                                                   # noqa: E402

from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.core.vj import drehung as D                                 # noqa: E402
from src.core.vj import katalog as K                                 # noqa: E402
from src.core.vj.bild import (Compositor, TextMasken, text_alpha,    # noqa: E402
                              textart)
from src.core.vj.kanaele import BereichWerte, Plan, attr_layout      # noqa: E402

#: Pruefsumme der alten Textarten, erzeugt mit dem Stand VOR VJ-20
#: (origin/main a6ca125c) und demselben Ablauf wie ``_alt_bilder``.
ALT_SHA = "83965839d6c01bb2665b643bc21d6500db5e7f3e79ec35ab0cd767d23965f5f2"


def _maske():
    """Synthetische, unsymmetrische Maske (keine Qt-Schrift: plattformfest)."""
    m = np.zeros((96, 300), np.uint8)
    for i in range(0, 300, 23):
        m[10:86, i:i + 12] = 200 + (i % 50)
    m[40:56, :] = 255
    return m


def _plan(texte=("HALLO",), b=320, h=180, z=2, s=2):
    chans = [SimpleNamespace(**c) for c in BP.kanaele(z, s)]
    lay, lo, _ = attr_layout(1, chans)
    t = tuple(texte) + ("",) * (BP.TEXT_PLAETZE - len(texte))
    return Plan(fid=7, universum=32, zeilen=z, spalten=s, layout=lay, lo=lo,
                breite=b, hoehe=h, texte=t, textfarbe=(255, 200, 100))


def _art(schluessel: str) -> int:
    return [s for s, _n in BP.TEXTARTEN].index(schluessel) * K.STUFE


VF = K.dmx_bereich(K.nach_schluessel("vollfarbe").id)[0]


class WinkelTest(unittest.TestCase):

    def test_gleich_im_takt(self):
        d = D.Drehung("z", "gleich", 4.0)
        for beat, soll in ((0, 0), (1, 90), (2, 180), (4, 360), (6, 540)):
            self.assertAlmostEqual(D.grundwinkel(d, beat), soll)
        self.assertEqual(D.winkel(d, 1.0), (0.0, 0.0, 90.0))

    def test_je_beat_und_rueckwaerts(self):
        self.assertAlmostEqual(D.grundwinkel(D.Drehung("z", "gleich", 1.0), 1.5), 540)
        self.assertAlmostEqual(D.grundwinkel(D.Drehung("z", "gleich", 8.0), 2.0), 90)
        r = D.Drehung("y", "gleich", 4.0, richtung=-1)
        self.assertAlmostEqual(D.grundwinkel(r, 1.0), -90)
        self.assertEqual(D.winkel(r, 1.0), (0.0, -90.0, 0.0))

    def test_bounce_rastet_auf_dem_beat(self):
        d = D.Drehung("z", "bounce", 1.0, anteil=0.25)
        for n in range(4):                           # genau auf dem Beat
            self.assertAlmostEqual(D.grundwinkel(d, n), 90 * n, places=6)
        self.assertAlmostEqual(D.grundwinkel(d, 0.999999), 90, places=3)
        spitze = max(D.grundwinkel(d, i / 100) for i in range(100))
        self.assertGreater(spitze, 95, "Ueberschwingen fehlt")
        self.assertLess(spitze, 120)
        self.assertEqual(D.feder(0.0), 0.0)
        self.assertAlmostEqual(D.feder(1.0), 1.0, places=12)
        # Zwei Beats je Schritt: halbe Schrittweite in derselben Zeit.
        d2 = D.Drehung("x", "bounce", 2.0, anteil=0.5)
        self.assertAlmostEqual(D.grundwinkel(d2, 4.0), 360, places=6)

    def test_pendel_umkehr_auf_dem_beat(self):
        d = D.Drehung("z", "pendel", 1.0, amplitude=30.0)
        self.assertAlmostEqual(D.grundwinkel(d, 0.0), 30)
        self.assertAlmostEqual(D.grundwinkel(d, 0.5), 0, places=9)
        self.assertAlmostEqual(D.grundwinkel(d, 1.0), -30)
        self.assertAlmostEqual(D.grundwinkel(d, 2.0), 30)
        # X+Y: Kreis-Wackeln (Y um 90° versetzt).
        xy = D.Drehung("xy", "pendel", 2.0, amplitude=25.0)
        wx, wy, wz = D.winkel(xy, 1.0)
        self.assertAlmostEqual(wx, 0, places=9)
        self.assertAlmostEqual(wy, 25)
        self.assertEqual(wz, 0.0)

    def test_schritt_ruckartig(self):
        d = D.Drehung("y", "schritt", 1.0, anteil=0.5)
        self.assertEqual(D.grundwinkel(d, 0.0), 0)
        self.assertEqual(D.grundwinkel(d, 0.99), 0)
        self.assertEqual(D.grundwinkel(d, 1.0), 180)
        self.assertEqual(D.grundwinkel(d, 2.5), 360)

    def test_frei_in_upm(self):
        d = D.Drehung("z", "frei", upm=20.0)
        self.assertAlmostEqual(D.grundwinkel(d, beat=99.0, uhr=3.0), 360)
        self.assertAlmostEqual(D.grundwinkel(d, beat=0.0, uhr=0.75), 90)

    def test_kombiniert(self):
        self.assertEqual(D.winkel(D.Drehung("xy", "gleich", 8.0), 2.0),
                         (90.0, 45.0, 0.0))
        self.assertEqual(D.winkel(D.Drehung("xyz", "gleich", 4.0), 1.0),
                         (90.0, 45.0, 22.5))

    def test_voreinstellungen_passen_zu_textarten(self):
        schluessel = [s for s, _n in BP.TEXTARTEN]
        self.assertEqual(schluessel[:4], ["mitte", "lauf", "puls", "blinken"])
        self.assertEqual(set(schluessel[4:]), set(D.VOREINSTELLUNGEN))
        self.assertLessEqual(len(schluessel) * K.STUFE, 256)
        for s, d in D.VOREINSTELLUNGEN.items():
            self.assertEqual(d, d.normalisiert(), s)
            self.assertEqual(textart(_art(s)), s)
            self.assertEqual(textart(_art(s) + 7), s)

    def test_dict_rundreise_robust(self):
        """Grundlage der Text-Ebene im Editor: als dict speichern/laden."""
        for d in D.VOREINSTELLUNGEN.values():
            self.assertEqual(D.aus_dict(d.als_dict()), d)
        self.assertIsNone(D.aus_dict({}))
        self.assertIsNone(D.aus_dict(None))
        k = D.aus_dict({"achsen": "w", "modus": "?", "beats": "x", "upm": 1e9,
                        "richtung": "-1", "neu_in_v99": 1})
        self.assertEqual((k.achsen, k.modus, k.beats, k.upm, k.richtung),
                         ("z", "gleich", 4.0, 600.0, -1))


class BildTest(unittest.TestCase):

    B, H = 320, 180

    def _a(self, d, beat=0.0, uhr=0.0, maske=None):
        from src.core.vj.bild import text_gedreht
        return text_gedreht(_maske() if maske is None else maske,
                            self.B, self.H, d, beat, uhr)

    def test_gedreht_ungleich_ungedreht(self):
        null = self._a(D.Drehung("z", "gleich", 4.0), 0.0)
        for d in (D.Drehung("z"), D.Drehung("x"), D.Drehung("y"), D.Drehung("xy")):
            a = self._a(d, 0.5)
            self.assertIsNotNone(a, d)
            self.assertFalse(np.array_equal(a, null), d)

    def test_z_180_ist_punktspiegelung(self):
        # Symmetrischer Bereich ohne Rundung: gerade Groessen, Text mittig.
        d = D.Drehung("z", "gleich", 4.0)
        null, halb = self._a(d, 0.0), self._a(d, 2.0)
        self.assertTrue(null.any())
        gespiegelt = null[::-1, ::-1]
        # Naechster Nachbar: hoechstens ein Pixel Versatz am Rand der Glyphen.
        gleich = (halb == gespiegelt).mean()
        self.assertGreater(gleich, 0.995)
        self.assertGreater(np.corrcoef(halb.ravel().astype(float),
                                       gespiegelt.ravel().astype(float))[0, 1], 0.97)

    def test_x_90_fast_leer(self):
        voll = self._a(D.Drehung("x"), 0.0)
        a = self._a(D.Drehung("x"), 1.0)                # 90°
        n = 0 if a is None else int((a > 0).sum())
        self.assertLess(n, 0.02 * int((voll > 0).sum()))
        self.assertTrue(voll.any())

    def test_x_perspektive_trapez(self):
        m = np.full((20, 100), 255, np.uint8)
        a = D.abbilden(m, 400, 300, 200, 40, "x", 45.0, 0.0, 0.0)
        zeilen = np.flatnonzero(a.any(axis=1))
        oben = int((a[zeilen[0]] > 0).sum())
        unten = int((a[zeilen[-1]] > 0).sum())
        self.assertNotEqual(oben, unten)                 # Perspektive
        self.assertLess(len(zeilen), 40)                 # gekippt = flacher

    def test_nie_abgeschnitten(self):
        """In jeder Stellung bleibt ein Rand frei (nichts am Bereichsrand)."""
        lang = np.full((96, 900), 255, np.uint8)       # langer Text
        for s, d in D.VOREINSTELLUNGEN.items():
            for i in range(24):
                a = self._a(d, i * 0.37, i * 0.21, maske=lang)
                if a is None:
                    continue
                rand = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
                self.assertFalse(rand.any(), (s, i))

    def test_groesse_pumpt_nicht(self):
        """Z: Flaeche des Textes je Stellung fast gleich (feste Groesse)."""
        d = D.Drehung("z")
        n = [int((self._a(d, i * 0.25) > 0).sum()) for i in range(16)]
        self.assertLess(max(n) / min(n), 1.25)

    def test_alte_arten_unberuehrt_lauf_bleibt(self):
        m = _maske()
        self.assertIsNone(text_alpha(m, 320, 180, "blinken", 0.6))
        a = text_alpha(m, 320, 180, "dreh_z", 0.6)
        self.assertIsNotNone(a)


def _alt_bilder(c: Compositor) -> str:
    """Ablauf der Pruefsumme ``ALT_SHA`` (nicht aendern)."""
    h = hashlib.sha256()
    for i in range(40):
        beat = i * 0.37
        w = [BereichWerte(master=255, dimmer=200, r=255, g=128, b=64, inhalt=VF,
                          text=8, textart=art * 8 + (i % 8), tempo=128 + (k * 20))
             for k, art in enumerate((0, 1, 2, 3))]
        h.update(c.bild(w, beat, zeit=i / 30).tobytes())
    return h.hexdigest()


class CompositorTest(unittest.TestCase):

    def _comp(self, plan=None):
        tm = TextMasken()
        tm.liefern(("HALLO", ""), _maske())
        return Compositor(plan or _plan(), tm)

    def test_alte_textarten_byte_gleich(self):
        self.assertEqual(_alt_bilder(self._comp()), ALT_SHA)

    def test_drehen_im_compositor_folgt_beat_und_tempo(self):
        c = self._comp(_plan(z=1, s=1))
        w = BereichWerte(master=255, dimmer=255, inhalt=VF, r=0, g=0, b=0,
                         text=8, textart=_art("dreh_z"), tempo=128)
        a0 = c.bild([w], 0.0)
        a1 = c.bild([w], 1.0)                           # 90°
        self.assertFalse(np.array_equal(a0, a1))
        # Doppeltes Tempo (vj_tempo 192): nach 1 Beat 180° statt 90°.
        c2 = self._comp(_plan(z=1, s=1))
        w2 = BereichWerte(**{**w.__dict__, "tempo": 192})
        c2.bild([w2], 0.0)
        b1 = c2.bild([w2], 1.0)
        c3 = self._comp(_plan(z=1, s=1))
        c3.bild([w], 0.0)
        ref = c3.bild([w], 2.0)
        self.assertTrue(np.array_equal(b1, ref))

    def test_frei_laeuft_auf_der_uhr(self):
        c = self._comp(_plan(z=1, s=1))
        w = BereichWerte(master=255, dimmer=255, inhalt=VF, r=0, g=0, b=0,
                         text=8, textart=_art("dreh_z_frei"), tempo=128)
        a = c.bild([w], 0.0, zeit=0.0)
        b = c.bild([w], 0.0, zeit=0.5)                  # Beat steht, Uhr laeuft
        self.assertFalse(np.array_equal(a, b))

    def test_schwarz_dimmer_master_unveraendert(self):
        c = self._comp(_plan(z=1, s=1))
        w = BereichWerte(master=255, dimmer=255, inhalt=VF, text=8,
                         textart=_art("dreh_xy"))
        self.assertFalse(c.bild([w], 0.3, schwarz=True).any())
        w0 = BereichWerte(**{**w.__dict__, "dimmer": 0})
        self.assertFalse(c.bild([w0], 0.4).any())
        voll = self._comp(_plan(z=1, s=1)).bild([w], 0.5).astype(int)
        wh = BereichWerte(**{**w.__dict__, "master": 128})
        halb = self._comp(_plan(z=1, s=1)).bild([wh], 0.5).astype(int)
        self.assertTrue((halb <= voll).all())
        self.assertLessEqual(int(np.abs(halb * 2 - voll).max()), 3)


class ProfilTest(unittest.TestCase):

    #: Kanalbelegung vor VJ-20 (Attribute in Reihenfolge), Modus 2x2.
    ALT_2x2 = (["intensity"] + ["color_r", "color_g", "color_b", "intensity",
                                "strobe", "vj_inhalt", "vj_text", "vj_textart",
                                "vj_tempo"] * 4)

    def test_kanalbelegung_unveraendert(self):
        self.assertEqual([c["attribute"] for c in BP.kanaele(2, 2)], self.ALT_2x2)
        for (z, s), n in {(1, 1): 10, (2, 2): 37, (4, 4): 145}.items():
            self.assertEqual(BP.kanalzahl(z, s), n)
            self.assertEqual(BP.kanalzahl(z, s, True), n + 2 * z * s)
        ch = next(c for c in BP.kanaele(1, 1) if c["attribute"] == "vj_textart")
        alt = [(0, 7, "Fest in der Mitte"), (8, 15, "Laufschrift"),
               (16, 23, "Pulsierend im Takt"), (24, 31, "Blinken im Takt")]
        self.assertEqual([(r["range_from"], r["range_to"], r["name"])
                          for r in ch["ranges"][:4]], alt)
        self.assertEqual(ch["ranges"][4]["range_from"], 32)
        self.assertEqual(ch["default_value"], 0)

    def test_altes_profil_bekommt_nur_die_stufen(self):
        from unittest import mock
        from sqlalchemy.orm import Session
        from _fixture_quelle import frische_library
        from src.core.database import fixture_db as fdb
        from src.core.database.models import FixtureProfile
        eng = frische_library(self)
        with mock.patch.object(BP, "TEXTARTEN", BP.TEXTARTEN[:4]):
            pid = fdb.create_user_profile(BP.profil_payload(), engine=eng)

        def stand():
            with Session(eng) as s:
                p = s.get(FixtureProfile, pid)
                return {m.name: [(c.channel_number, c.attribute, c.name,
                                  sorted((r.range_from, r.range_to, r.name)
                                         for r in c.ranges))
                                 for c in m.channels] for m in p.modes}
        vorher = stand()
        self.assertEqual(BP.profil_sicherstellen(eng), pid)
        nachher = stand()
        soll = len(BP.TEXTARTEN)
        for modus, kan in nachher.items():
            self.assertEqual([k[:3] for k in kan], [k[:3] for k in vorher[modus]], modus)
            for (nr, attr, _n, ranges), alt in zip(kan, vorher[modus]):
                if attr == "vj_textart":
                    self.assertEqual(len(ranges), soll)
                    self.assertEqual(ranges[:4], alt[3])
                else:
                    self.assertEqual(ranges, alt[3], (modus, nr))
        # Idempotent; eigene Aenderung bleibt unberuehrt.
        self.assertEqual(BP._textarten_nachziehen(pid, eng), 0)


class AltShowTest(unittest.TestCase):

    def setUp(self):
        from _fixture_quelle import frische_library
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

    def _frame(self, fx):
        self.state._render_frame(0.02)
        return self.state.universes[fx.universe].get_all()

    def test_alt_show_laedt_und_rendert_gleich(self):
        from src.core.app_state import channel_occurrence_keys, get_channels_for_patched
        from src.core.engine.scene import Scene
        from src.core.show.show_file import load_show, reset_show, save_show
        from src.core.vj.kanaele import plan_fuer
        fid = BP.bildschirm_patchen(self.state, 2, 2, engine=self.eng)
        fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        nr = {k: ch.channel_number for ch, k in
              channel_occurrence_keys(get_channels_for_patched(fx))}
        sc = Scene("Alt")
        for k, art in enumerate((0, 1, 2, 3)):   # Textarten vor VJ-20
            sfx = f"#{k}" if k else ""
            sc.set_value(fid, nr[f"vj_textart{sfx}"], art * 8 + 3)
            sc.set_value(fid, nr[f"vj_text{sfx}"], 8)
            sc.set_value(fid, nr[f"vj_inhalt{sfx}"], VF)
            sc.set_value(fid, nr[f"intensity#{k + 1}"], 200)
        sc.set_value(fid, nr["intensity"], 255)
        fm = self.state.function_manager
        fm.add(sc)
        with tempfile.TemporaryDirectory(prefix="lightos_vj20_") as tmp:
            pfad = os.path.join(tmp, "alt.lshow")
            save_show(pfad)
            reset_show()
            ok, msg = load_show(pfad)
            self.assertTrue(ok, msg)
        fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        self.assertEqual(fx.channel_count, 37)
        sc2 = next(f for f in self.state.function_manager.all() if f.name == "Alt")
        self.addCleanup(lambda: self.state.function_manager.remove(sc2.id))
        self.state.function_manager.start(sc2.id)
        frame = self._frame(fx)
        plan = plan_fuer(fx)
        plan = Plan(**{**plan.__dict__, "texte": ("HALLO",) + plan.texte[1:]})
        tm = TextMasken()
        tm.liefern(("HALLO", ""), _maske())
        bilder = [Compositor(plan, tm).bild_aus_frame(frame, b) for b in (0.0, 0.6, 1.3)]
        self.assertTrue(any(b.any() for b in bilder))
        # Dieselben Werte direkt (alter Weg): gleiche Bytes.
        from src.core.vj.kanaele import bereiche, werte_aus_frame
        werte = bereiche(werte_aus_frame(frame, plan.layout, plan.lo), plan.anzahl)
        self.assertEqual([w.textart for w in werte], [3, 11, 19, 27])
        ref = Compositor(plan, tm)
        for b, bild in zip((0.0, 0.6, 1.3), bilder):
            self.assertTrue(np.array_equal(ref.bild(werte, b), bild))


class LeistungTest(unittest.TestCase):

    def test_drehen_billig(self):
        """Grober Deckel (laute Rechner): 1 Bereich 960x540 unter 25 ms."""
        import time
        m = _maske()
        from src.core.vj.bild import text_gedreht
        d = D.VOREINSTELLUNGEN["dreh_z"]
        t = time.perf_counter()
        for i in range(10):
            text_gedreht(m, 960, 540, d, i * 0.3)
        self.assertLess((time.perf_counter() - t) / 10, 0.025)


class FreezeTest(unittest.TestCase):
    """Nachbesserung nach Pruefung: Im Freeze ruft der Renderer den
    Compositor nicht. „frei“ drehende Schrift darf danach nicht um die
    verpasste Zeit (bis 1 s = 120° bei 20 U/min) springen."""

    def test_frei_haelt_im_freeze(self):
        from tests.test_vj1_renderer import _hell, _Om, _Takt, _Uhr, _Universum
        from tests.test_vj1_renderer import _plan as _rplan
        from src.core.vj.ausgabe import VjAusgabe
        from src.core.vj.kanaele import bereich_schluessel
        om, uni, uhr, takt = _Om(), _Universum(), _Uhr(), _Takt()
        a = VjAusgabe(om=om, universen={32: uni}, takt=takt, uhr=uhr)
        self.addCleanup(a.beenden)
        plan = _rplan(z=1, s=1)
        a.aktualisieren([], plaene={1: plan})
        _hell(uni, plan)
        idx = dict(plan.layout)
        uni.puffer[plan.lo + idx[bereich_schluessel("vj_textart", 0)]] = \
            _art("dreh_z_frei")
        uni.puffer[plan.lo + idx[bereich_schluessel("vj_tempo", 0)]] = 128
        r = a.renderer(1)
        r.bild_rechnen()
        uhr.t += 0.1
        r.bild_rechnen()
        z = r._compositor._bereiche[0]
        vorher = z.uhr
        self.assertAlmostEqual(vorher, 0.1, places=6)
        takt.modus = "freeze"
        for _ in range(5):
            uhr.t += 0.5
            r.bild_rechnen()
        takt.modus = "bus"
        r.bild_rechnen()                          # erstes Bild danach: kein Sprung
        self.assertAlmostEqual(z.uhr, vorher, places=6)
        uhr.t += 0.1
        r.bild_rechnen()
        self.assertAlmostEqual(z.uhr, vorher + 0.1, places=6)


if __name__ == "__main__":
    unittest.main()
