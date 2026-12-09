"""VJ-9: Beat-Zeitleiste mit Uebergaengen und Lied-Raster im VJ-Editor.

Geprueft (Erledigt-Kriterium aus Backlog VJ-9 und Auftrag):

* **Einrasten** auf das gewaehlte Raster (1/16 … 1 Takt), mit Lied auf die
  Taktmarken des Lieds.
* **Ziehen, Laenge, Teilen, Loeschen, Duplizieren** mit Undo/Redo — jede
  Aktion (und jede Zieh-Geste) ist EIN Schritt, ↶ stellt bitgleich her.
* **Rundreise** Show-Datei mit Uebergaengen, Versatz und Lied-Bezug; ein
  alter Clip ohne die neuen Schluessel laedt und rechnet bitgleich.
* **Uebergaenge rechnen:** Blende in der Mitte = Mischung, Wischen —
  Grenze wandert, Weiss-Blitz — Spitze auf der Grenze; Master 0 und
  „Bildschirm schwarz“ halten auch den Blitz dunkel.
* **Lied-Raster** aus einer im Test erzeugten ``BpmTimeline``, ✂ Auf
  Abschnitte; ohne Analyse 4/4; liedgebundener Clip wird als solcher
  angezeigt (Zeitleiste, Clip-Bank-Kachel).
* **Inspektor bearbeitet den gewaehlten Block**, Abspielkopf folgt der
  Vorschau, **Finger-Ziehen** per ``QTest.touchEvent`` (auch in einer
  Scroll-Flaeche mit ``ziehen_scrollen``), Griff am Finger 44 px,
  ``@abbau_still``, Abbau ohne Warnungen.
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from _fixture_quelle import frische_library                           # noqa: E402

from src.core.vj import ebenen                                        # noqa: E402
from src.core.vj import zeitleiste as Z                               # noqa: E402
from src.core.vj.clip import Block, ClipDaten, Ebene, einfacher_clip  # noqa: E402
from src.core.vj.editor import Arbeitskopie                           # noqa: E402

ROT = [[255, 0, 0]]
GRUEN = [[0, 255, 0]]


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _zwei_bloecke() -> ClipDaten:
    """Eine Ebene: rot 0..8, gruen 8..16 (Vollfarbe)."""
    return ClipDaten(laenge_beats=16.0, ebenen=[Ebene(id=1, bloecke=[
        Block(id=1, start_beat=0.0, laenge_beats=8.0, erzeuger="vollfarbe",
              param={"farben": ROT}),
        Block(id=2, start_beat=8.0, laenge_beats=8.0, erzeuger="vollfarbe",
              param={"farben": GRUEN})])])


def _px(daten, beat, x=16, y=9, b=32, h=18):
    bild = ebenen.clip_bild(daten, b, h, beat, cache=ebenen.ErzeugerCache())
    return tuple(int(v) for v in bild[y, x])


def _timeline(versatz_ms=1000, n=80, abschnitte=((10, "Strophe"), (18, "Drop"))):
    """Lied: 120 BPM, Beats alle 500 ms ab ``versatz_ms``; die Eins liegt auf
    Beat 2, 6, 10 … (Auftakt); Abschnitte an den Beats ``abschnitte``."""
    from src.core.audio.offline_timeline import BpmSegment, BpmTimeline
    beats = [versatz_ms + 500 * i for i in range(n)]
    return BpmTimeline(segments=[BpmSegment(0, 120.0, 0.9)], beats_ms=beats,
                       downbeats_ms=beats[2::4], duration_ms=beats[-1] + 500,
                       sections=[[beats[0], "Intro", 0.2]]
                       + [[beats[b], name, 0.8] for b, name in abschnitte])


class _Uhr:
    def __init__(self):
        self.beat = 0.0

    def __call__(self):
        return self.beat


# ── Raster und Einrasten ───────────────────────────────────────────────────

class RasterTest(unittest.TestCase):

    def test_einrasten_je_raster(self):
        erwartet = {"1/16": 5.25, "1/8": 5.5, "1/4": 5.0, "1/2": 6.0, "takt": 4.0}
        for k, soll in erwartet.items():
            r = Z.raster_beats(k, 4)
            self.assertEqual(Z.einrasten(5.3, r), soll, k)
        self.assertEqual(Z.raster_beats("takt", 3), 3.0, "Takt folgt der Taktart")
        self.assertEqual(Z.einrasten(5.3, 0.0), 5.25, "nie feiner als 1/16")

    def test_takt_raster_mit_lied_rastet_auf_lied_takte(self):
        lr = Z.lied_raster(Z.lied_aus_timeline("Lied", _timeline()), 32.0)
        self.assertEqual(lr.takte[:4], [2.0, 6.0, 10.0, 14.0])
        self.assertEqual(Z.einrasten(5.1, 4.0, lr.takte), 6.0)
        self.assertEqual(Z.einrasten(3.9, 4.0, lr.takte), 2.0)


# ── Block-Operationen mit Undo/Redo ────────────────────────────────────────

class BlockTest(unittest.TestCase):

    def _arbeit(self):
        return Arbeitskopie(_zwei_bloecke(), "Test")

    def _undo_redo_bitgleich(self, a, vorher):
        nachher = a.daten.als_dict()
        self.assertNotEqual(nachher, vorher)
        self.assertTrue(a.rueckgaengig())
        self.assertEqual(a.daten.als_dict(), vorher, "↶ bitgleich")
        self.assertFalse(a.kann_rueckgaengig(), "genau ein Schritt")
        self.assertTrue(a.wiederholen())
        self.assertEqual(a.daten.als_dict(), nachher, "↷ bitgleich")

    def test_verschieben(self):
        a = self._arbeit()
        vorher = a.daten.als_dict()
        self.assertFalse(a.block_verschieben(0, 1, 10.0), "bleibt im Clip (16 − 8)")
        self.assertEqual(a.daten.ebenen[0].bloecke[1].start_beat, 8.0)
        self.assertFalse(a.kann_rueckgaengig())
        self.assertTrue(a.block_verschieben(0, 0, 2.1))
        self.assertEqual(a.daten.ebenen[0].bloecke[0].start_beat, 2.0, "1/16-Raster")
        self._undo_redo_bitgleich(a, vorher)

    def test_laenge(self):
        a = self._arbeit()
        vorher = a.daten.als_dict()
        self.assertTrue(a.block_laenge(0, 1, 2.0))
        self.assertEqual(a.daten.ebenen[0].bloecke[1].laenge_beats, 2.0)
        self._undo_redo_bitgleich(a, vorher)
        a.block_laenge(0, 1, 0.0)
        self.assertEqual(a.daten.ebenen[0].bloecke[1].laenge_beats, 0.25, "mind. 1/16")
        a.block_laenge(0, 1, 99.0)
        self.assertEqual(a.daten.ebenen[0].bloecke[1].laenge_beats, 8.0, "bis Clip-Ende")

    def test_teilen(self):
        a = self._arbeit()
        vorher = a.daten.als_dict()
        self.assertIsNone(a.block_teilen(0, 0, 9.0), "Kopf ausserhalb: nichts")
        self.assertIsNone(a.block_teilen(0, 0, 0.0))
        self.assertFalse(a.kann_rueckgaengig())
        k = a.block_teilen(0, 0, 3.0)
        self.assertEqual(k, 1)
        bl = a.daten.ebenen[0].bloecke
        self.assertEqual([(b.start_beat, b.laenge_beats) for b in bl],
                         [(0.0, 3.0), (3.0, 5.0), (8.0, 8.0)])
        self.assertEqual(len({b.id for b in bl}), 3, "neue Block-ID")
        self.assertEqual(bl[1].versatz, 3.0)
        self._undo_redo_bitgleich(a, vorher)

    def test_teilen_ohne_sprung_im_bild(self):
        c = einfacher_clip("tunnel", laenge_beats=16.0)
        a = Arbeitskopie(c, "T")
        vorher = [_px(a.daten, b, 5, 3) for b in (5.0, 6.5, 9.25)]
        a.block_teilen(0, 0, 6.0)
        self.assertEqual([_px(a.daten, b, 5, 3) for b in (5.0, 6.5, 9.25)], vorher)

    def test_loeschen_und_duplizieren(self):
        a = self._arbeit()
        vorher = a.daten.als_dict()
        self.assertTrue(a.block_loeschen(0, 1))
        self.assertEqual(len(a.daten.ebenen[0].bloecke), 1)
        self._undo_redo_bitgleich(a, vorher)
        a = self._arbeit()
        self.assertIsNone(a.block_duplizieren(0, 1), "passt nicht hinter das Ende")
        a.block_laenge(0, 0, 4.0)
        a._undo.clear()
        vorher = a.daten.als_dict()
        k = a.block_duplizieren(0, 0)
        b = a.daten.ebenen[0].bloecke[k]
        self.assertEqual((b.start_beat, b.laenge_beats, b.param), (4.0, 4.0, {"farben": ROT}))
        self._undo_redo_bitgleich(a, vorher)

    def test_zieh_geste_ist_ein_schritt(self):
        a = self._arbeit()
        vorher = a.daten.als_dict()
        a.geste_beginnen()
        for s in (0.5, 1.0, 1.5, 2.0):
            a.block_verschieben(0, 0, s)
        self.assertTrue(a.geste_beenden())
        self.assertEqual(len(a._undo), 1)
        a.rueckgaengig()
        self.assertEqual(a.daten.als_dict(), vorher)
        a.geste_beginnen()
        self.assertFalse(a.geste_beenden(), "Geste ohne Aenderung: kein Schritt")
        self.assertFalse(a.kann_rueckgaengig())

    def test_laenge_setzen_laesst_geschnittene_spuren(self):
        a = self._arbeit()
        a.laenge_setzen(32.0)
        self.assertEqual([b.laenge_beats for b in a.daten.ebenen[0].bloecke], [8.0, 8.0])


# ── Uebergaenge ────────────────────────────────────────────────────────────

class UebergangTest(unittest.TestCase):

    def _mit(self, art, dauer=2.0):
        d = _zwei_bloecke()
        a = Arbeitskopie(d, "U")
        self.assertTrue(a.uebergang_setzen(0, 8.0, art, dauer))
        return a.daten

    def test_ohne_uebergang_harter_schnitt(self):
        d = _zwei_bloecke()
        self.assertEqual(_px(d, 7.75), (255, 0, 0))
        self.assertEqual(_px(d, 8.0), (0, 255, 0))

    def test_blende_mitte_ist_mischung(self):
        d = self._mit("blende")
        self.assertEqual(_px(d, 6.9), (255, 0, 0), "vor dem Fenster")
        r, g, b = _px(d, 8.0)
        self.assertTrue(120 <= r <= 135 and 120 <= g <= 135 and b == 0, (r, g, b))
        r1, g1, _ = _px(d, 7.5)
        self.assertGreater(r1, g1, "erst mehr alt")
        r2, g2, _ = _px(d, 8.5)
        self.assertGreater(g2, r2, "dann mehr neu")
        self.assertEqual(_px(d, 9.0), (0, 255, 0), "nach dem Fenster")

    def test_wischen_grenze_wandert(self):
        for art, links_neu in (("wischen_rechts", True), ("wischen_links", False)):
            d = self._mit(art)
            # Viertel des Fensters: ein Viertel der Breite zeigt schon „neu“.
            bild = ebenen.clip_bild(d, 32, 18, 7.5, cache=ebenen.ErzeugerCache())
            neu = [tuple(bild[9, x]) == (0, 255, 0) for x in range(32)]
            self.assertEqual(sum(neu), 8, art)
            self.assertEqual(neu[0], links_neu, art)
            bild = ebenen.clip_bild(d, 32, 18, 8.0, cache=ebenen.ErzeugerCache())
            self.assertEqual(sum(tuple(bild[9, x]) == (0, 255, 0) for x in range(32)), 16)

    def test_weiss_blitz_spitze_auf_der_grenze(self):
        d = self._mit("weiss_blitz", 1.0)
        self.assertEqual(_px(d, 8.0), (255, 255, 255), "Spitze")
        r, g, b = _px(d, 7.75)
        self.assertEqual(r, 255)
        self.assertTrue(100 < g < 160 and g == b, (r, g, b))
        self.assertEqual(_px(d, 7.25), (255, 0, 0), "vor dem Fenster")
        self.assertEqual(_px(d, 8.5), (0, 255, 0), "danach")

    def test_weiss_blitz_respektiert_master_und_schwarz(self):
        from types import MappingProxyType
        from types import SimpleNamespace as NS

        from src.core.vj import bildschirm_profil as BP
        from src.core.vj import clipbank
        from src.core.vj import katalog as K
        from src.core.vj.bild import Compositor
        from src.core.vj.kanaele import BereichWerte, Plan, attr_layout
        from src.core.vj.takt import FANG_RASTER
        bank = clipbank.BankStand(MappingProxyType({7: self._mit("weiss_blitz", 1.0)}))
        kan = [NS(**c) for c in BP.kanaele(1, 1, True)]
        layout, lo, _hi = attr_layout(1, kan)
        plan = Plan(fid=1, universum=32, zeilen=1, spalten=1, layout=layout, lo=lo,
                    breite=64, hoehe=36, fang_beats=FANG_RASTER["aus"],
                    ueberblend_beats=0.0)
        voll = K.dmx_bereich(K.nach_schluessel("vollfarbe").id)[0]

        def px(beat, master=255, **kw):
            comp = Compositor(plan)
            w = BereichWerte(master=master, dimmer=255, r=255, g=255, b=255,
                             inhalt=voll, clip=7, overlay=0)
            comp.bild([w], 0.0, bank=bank, **kw)
            return tuple(int(v) for v in comp.bild([w], beat, bank=bank, **kw)[18, 32])
        self.assertEqual(px(8.0), (255, 255, 255), "Blitz kommt an")
        self.assertEqual(px(8.0, master=0), (0, 0, 0), "Master 0 haelt dunkel")
        self.assertEqual(px(8.0, schwarz=True), (0, 0, 0), "Bildschirm schwarz")
        r, g, b = px(8.0, master=128)
        self.assertTrue(r == g == b and 120 <= r <= 135, (r, g, b))

    def test_uebergang_ersetzen_entfernen_undo(self):
        a = Arbeitskopie(_zwei_bloecke(), "U")
        vorher = a.daten.als_dict()
        a.uebergang_setzen(0, 8.0, "blende", 2.0)
        self.assertFalse(a.uebergang_setzen(0, 8.0, "blende", 2.0), "gleich: nichts")
        a.uebergang_setzen(0, 8.0, "wischen_links", 1.0)
        self.assertEqual(len(a.daten.ebenen[0].uebergaenge), 1)
        self.assertFalse(a.uebergang_setzen(0, 8.0, "unbekannt"))
        self.assertTrue(a.uebergang_entfernen(0, 8.0))
        self.assertEqual(a.daten.ebenen[0].uebergaenge, [])
        for _ in range(3):
            a.rueckgaengig()
        self.assertEqual(a.daten.als_dict(), vorher)

    def test_verwaister_uebergang_wirkt_nicht(self):
        """Pruefung: Block geloescht/verlaengert -> keine Grenze mehr am
        Uebergang; ein Weiss-Blitz darf nicht mitten im Block blitzen."""
        a = Arbeitskopie(_zwei_bloecke(), "V")
        a.uebergang_setzen(0, 8.0, "weiss_blitz", 2.0)
        self.assertEqual(_px(a.daten, 8.0), (255, 255, 255))
        a.block_loeschen(0, 1)
        self.assertEqual(_px(a.daten, 7.5)[0], 255, "Grenze am Blockende: wirkt")
        a.block_laenge(0, 0, 16.0)
        self.assertFalse(a.daten.ebenen[0].hat_grenze(8.0))
        for beat in (7.0, 7.5, 8.0, 8.5):
            self.assertEqual(_px(a.daten, beat), (255, 0, 0), beat)
        a.rueckgaengig()
        a.rueckgaengig()
        self.assertEqual(_px(a.daten, 8.0), (255, 255, 255), "nach ↶ wieder da")

    def test_undo_ketten_bitgleich(self):
        """Pruefung: zufaellige Ketten aus Ziehen/Laenge/Teilen/Duplizieren/
        Loeschen/Uebergaengen/Gesten — ↶ bis zum Anfang stellt jeden
        Zwischenstand bitgleich her, ↷ bis zum Ende ebenso."""
        import json
        import random

        def stand(a):
            return json.dumps(a.daten.als_dict(), sort_keys=True)
        for saat in range(12):
            rnd = random.Random(saat)
            a = Arbeitskopie(_zwei_bloecke(), "K")
            staende = [stand(a)]
            for _ in range(20):
                bl = a.daten.ebenen[0].bloecke
                if not bl:
                    break
                k = rnd.randrange(len(bl))
                op = rnd.choice("vltdxug")
                if op == "v":
                    a.block_verschieben(0, k, rnd.uniform(-4, 20))
                elif op == "l":
                    a.block_laenge(0, k, rnd.uniform(-2, 20))
                elif op == "t":
                    a.block_teilen(0, k, rnd.uniform(0, 16))
                elif op == "d":
                    a.block_duplizieren(0, k)
                elif op == "x":
                    a.block_loeschen(0, k)
                elif op == "u":
                    a.uebergang_setzen(0, rnd.choice([4.0, 8.0, 12.0]), "blende", 2.0)
                else:
                    a.geste_beginnen()
                    for _ in range(4):
                        a.block_verschieben(0, k, rnd.uniform(0, 16))
                    a.geste_beenden()
                if stand(a) != staende[-1]:
                    staende.append(stand(a))
            for s in reversed(staende[:-1]):
                self.assertTrue(a.rueckgaengig())
                self.assertEqual(stand(a), s, saat)
            self.assertFalse(a.kann_rueckgaengig())
            for s in staende[1:]:
                self.assertTrue(a.wiederholen())
                self.assertEqual(stand(a), s, saat)


# ── Rundreise und Alt-Clips ────────────────────────────────────────────────

class RundreiseTest(unittest.TestCase):

    def test_show_rundreise_mit_uebergaengen_und_lied(self):
        from src.core.engine.function_manager import FunctionManager
        from src.core.engine.vj_clip import VjClip
        a = Arbeitskopie(_zwei_bloecke(), "Rund")
        a.uebergang_setzen(0, 8.0, "weiss_blitz", 1.0)
        a.block_teilen(0, 0, 4.0)
        a.lied_setzen(Z.lied_aus_timeline("Lied", _timeline()))
        c = VjClip("Rund", daten=a.daten.kopie())
        d = c.to_dict()
        import json
        d = json.loads(json.dumps(d))           # wie in der Show-Datei
        fm = FunctionManager()
        fm.from_dict({"functions": [d]})
        f = fm.get(c.id)
        self.assertEqual(f.daten.als_dict(), a.daten.als_dict())
        self.assertTrue(f.daten.liedgebunden)
        self.assertEqual(f.daten.ebenen[0].uebergaenge[0].art, "weiss_blitz")
        self.assertEqual(f.daten.ebenen[0].bloecke[1].versatz, 4.0)
        self.assertEqual(_px(f.daten, 8.0), _px(a.daten, 8.0))

    def test_alter_clip_ohne_uebergaenge_bitgleich(self):
        # So schrieb VJ-5/VJ-8 einen Clip (vor VJ-9): ohne uebergaenge,
        # versatz_beats und lied.
        alt = {"version": 1, "laenge_beats": 16.0, "schleife": True, "takt_art": 4,
               "trigger": "normal", "spur": "clip", "gesperrt": False,
               "ebenen": [{"id": 1, "name": "Ebene 1", "mischmodus": "normal",
                           "deckkraft": 1.0, "aus": False, "solo": False,
                           "gesperrt_remix": False,
                           "bloecke": [{"id": 1, "start_beat": 0.0,
                                        "laenge_beats": 8.0, "erzeuger": "tunnel",
                                        "param": {}, "modulatoren": []},
                                       {"id": 2, "start_beat": 8.0,
                                        "laenge_beats": 8.0, "erzeuger": "vollfarbe",
                                        "param": {"farben": ROT}, "modulatoren": []}]}]}
        d = ClipDaten.aus_dict(alt)
        self.assertEqual(d.als_dict(), alt, "Datei bitgleich (keine neuen Schluessel)")
        self.assertFalse(d.liedgebunden)
        # Mit leerer Uebergangsliste rechnet der neue Pfad dasselbe Bild.
        for beat in (0.0, 3.3, 7.9, 8.0, 12.5):
            a = ebenen.clip_bild(d, 32, 18, beat, cache=ebenen.ErzeugerCache())
            ref = ebenen.clip_bild(d, 32, 18, beat, cache=ebenen.ErzeugerCache())
            self.assertTrue((a == ref).all())
        self.assertEqual(_px(d, 9.0), (255, 0, 0))

    def test_alte_show_mit_vj_clip_laedt(self):
        from src.core.engine.function_manager import FunctionManager
        fm = FunctionManager()
        # Funktions-Eintrag, wie VJ-8 ihn in die Show schrieb.
        fm.from_dict({"functions": [{"id": 41, "name": "Alt", "type": "EFX",
                                     "is_vj_clip": True,
                                     "vj_clip": einfacher_clip("tunnel").als_dict()}]})
        f = fm.get(41)
        self.assertTrue(getattr(f, "is_vj_clip", False))
        self.assertEqual(f.daten.ebenen[0].uebergaenge, [])
        self.assertFalse(f.daten.liedgebunden)

    def test_kaputte_werte_laden_robust(self):
        d = ClipDaten.aus_dict({"lied": "x", "ebenen": [{"uebergaenge": [
            {"an_beat": "?", "art": "luma", "dauer_beats": 999}, 5],
            "bloecke": [{"versatz_beats": "x"}]}]})
        self.assertFalse(d.liedgebunden)
        u = d.ebenen[0].uebergaenge
        self.assertEqual([(x.art, x.dauer_beats) for x in u],
                         [("blende", 16.0), ("blende", 1.0)])
        self.assertEqual(d.ebenen[0].bloecke[0].versatz, 0.0)


# ── Lied-Raster ────────────────────────────────────────────────────────────

class LiedRasterTest(unittest.TestCase):

    def test_raster_aus_bpm_timeline(self):
        lr = Z.lied_raster(Z.lied_aus_timeline("Mein Lied", _timeline()), 32.0)
        self.assertTrue(lr.liedgebunden)
        self.assertEqual(lr.titel, "Mein Lied")
        self.assertEqual(lr.bpm, 120.0)
        self.assertEqual(lr.takte, [2.0, 6.0, 10.0, 14.0, 18.0, 22.0, 26.0, 30.0])
        self.assertEqual(lr.abschnitte, [(10.0, "Strophe"), (18.0, "Drop")])

    def test_ohne_beatgrid_ueber_median_bpm(self):
        from src.core.audio.offline_timeline import BpmSegment, BpmTimeline
        tl = BpmTimeline(segments=[BpmSegment(0, 120.0, 1.0)], duration_ms=60000,
                         sections=[[4000, "Teil B", 0.5]])
        lr = Z.lied_raster(Z.lied_aus_timeline("L", tl), 16.0)
        self.assertTrue(lr.liedgebunden)
        self.assertEqual(lr.abschnitte, [(8.0, "Teil B")])
        self.assertEqual(lr.takte, [0.0, 4.0, 8.0, 12.0, 16.0])

    def test_ohne_analyse_4_4(self):
        lr = Z.lied_raster({}, 16.0, bpm=128.0)
        self.assertFalse(lr.liedgebunden)
        self.assertEqual(lr.quelle, "4/4")
        self.assertEqual(lr.takte, [0.0, 4.0, 8.0, 12.0, 16.0])
        self.assertEqual(lr.abschnitte, [])
        self.assertEqual(Z.lied_raster(None, 8.0).takte, [0.0, 4.0, 8.0])

    def test_auf_abschnitte_schneiden_ein_schritt(self):
        a = Arbeitskopie(einfacher_clip("tunnel", "partikel", laenge_beats=32.0), "S")
        a.lied_setzen(Z.lied_aus_timeline("L", _timeline()))
        a._undo.clear()
        vorher = a.daten.als_dict()
        lr = Z.lied_raster(a.daten.lied, 32.0)
        n = a.auf_abschnitte_schneiden([b for b, _ in lr.abschnitte])
        self.assertEqual(n, 4, "2 Grenzen × 2 Ebenen")
        for e in a.daten.ebenen:
            self.assertEqual([b.start_beat for b in e.bloecke], [0.0, 10.0, 18.0])
        self.assertEqual(len(a._undo), 1)
        a.rueckgaengig()
        self.assertEqual(a.daten.als_dict(), vorher)

    def test_kaputte_analyse_faellt_auf_4_4(self):
        """Pruefung: eine kaputte Analyse im Clip (fremde Zeilen-Form) darf
        den Editor nicht abstuerzen lassen — 4/4 statt Fehler."""
        for tl in ({"segments": [{"start_ms": 0, "bpm": 0}]},
                   {"beats_ms": [{"x": 1}], "sections": [{"a": 1}]},
                   {"beats_ms": "kaputt"}, {"segments": [1], "downbeats_ms": ["x"]}):
            c = ClipDaten.aus_dict({"laenge_beats": 16, "ebenen": [],
                                    "lied": {"titel": "T", "bpm_timeline": tl}})
            lr = Z.lied_raster(c.lied, 16.0, bpm=120.0)
            self.assertTrue(lr.takte, tl)

    def test_liedgebundene_kachel(self):
        from types import MappingProxyType

        from src.core.vj import clipbank
        from src.core.vj import live as L
        c = einfacher_clip("tunnel")
        c.lied = Z.lied_aus_timeline("Hochzeitstanz", _timeline())
        bank = clipbank.BankStand(MappingProxyType({3: c, 4: einfacher_clip("tunnel")}))
        k = {x.platz: x for x in L.kacheln_aus_bank(bank)}
        self.assertEqual(k[3].lied, "Hochzeitstanz")
        self.assertEqual(k[4].lied, "")
        _app()
        from src.ui.vj.live_deck import KachelKnopf
        knopf = KachelKnopf("clip", 0)
        self.addCleanup(knopf.deleteLater)
        knopf.setzen(k[3], None)
        self.assertIn("Liedgebunden", knopf.toolTip())
        self.assertIn("Hochzeitstanz", knopf.toolTip())
        knopf.setzen(k[4], None)
        self.assertNotIn("Liedgebunden", knopf.toolTip())
        knopf.grab()                            # zeichnet ohne Fehler


# ── Oberflaeche ────────────────────────────────────────────────────────────

class AnsichtTest(unittest.TestCase):

    def setUp(self):
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        from src.core.undo import get_undo_stack
        self.app = _app()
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
        from src.ui.vj import editor_view
        alt_offen = list(editor_view._offen)
        self.addCleanup(editor_view._offen.__setitem__, slice(None), alt_offen)
        editor_view._offen[:] = []

    def _ansicht(self, daten=None, uhr=None):
        from src.ui.vj.editor_view import VjEditorView
        v = VjEditorView(self.state, uhr=uhr or _Uhr())
        v.resize(1300, 860)
        self.addCleanup(v.deleteLater)
        v.arbeit = Arbeitskopie(daten or _zwei_bloecke(), "Ansicht")
        v.auffrischen()
        v.seite(1)
        v.show()
        self.app.processEvents()
        return v

    def _mitte(self, v, i, k):
        r = v.zeitleiste.block_rect(i, k)
        return r.center().toPoint()

    def test_klick_waehlt_block_fuer_den_inspektor(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        v = self._ansicht()
        QTest.mouseClick(v.zeitleiste, Qt.MouseButton.LeftButton, pos=self._mitte(v, 0, 1))
        self.assertEqual(v.block_wahl(), (0, 1))
        self.assertIn("Block 2/2", v.inspektor_titel.text())
        zeile = next(z for z in v.feld_zeilen if z.feld.name == "helligkeit")
        zeile.wert.setValue(0.5)
        v._wert_gesetzt(zeile)
        bl = v.arbeit.daten.ebenen[0].bloecke
        self.assertEqual(bl[1].param.get("helligkeit"), 0.5, "gewaehlter Block")
        self.assertNotIn("helligkeit", bl[0].param, "der erste bleibt")
        # „+ Beat“ ebenso nur am gewaehlten Block.
        zeile = next(z for z in v.feld_zeilen if z.feld.name == "helligkeit")
        zeile.chip.setChecked(True)
        self.app.processEvents()
        self.assertTrue(any(m.param == "helligkeit" for m in bl[1].modulatoren))
        self.assertFalse(bl[0].modulatoren)
        # Ein-Block-Ebene: Inspektor wirkt wie in VJ-8 auf alle Bloecke.
        self.assertIsNone(self._ansicht(einfacher_clip("tunnel"))._block_arg())

    def test_maus_ziehen_rastet_ein_und_ist_ein_undo_schritt(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        v = self._ansicht()
        v.raster_setzen("takt")
        vorher = v.arbeit.daten.als_dict()
        zl = v.zeitleiste
        start = self._mitte(v, 0, 1)
        schritt = zl.x_von(1.0) - zl.x_von(0.0)
        QTest.mousePress(zl, Qt.MouseButton.LeftButton, pos=start)
        for dx in (10, 40, int(-3.2 * schritt)):
            QTest.mouseMove(zl, start + QPoint(dx, 0))
        QTest.mouseRelease(zl, Qt.MouseButton.LeftButton, pos=start + QPoint(
            int(-3.2 * schritt), 0))
        self.app.processEvents()
        self.assertEqual(v.arbeit.daten.ebenen[0].bloecke[1].start_beat, 4.0,
                         "−3,2 Beats auf den Takt gerastet")
        self.assertEqual(len(v.arbeit._undo), 1)
        v.rueckgaengig()
        self.assertEqual(v.arbeit.daten.als_dict(), vorher)
        v.wiederholen()
        self.assertEqual(v.arbeit.daten.ebenen[0].bloecke[1].start_beat, 4.0)

    def _finger_zug(self, v, von, nach, schritte=4):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest
        dev = QTest.createTouchDevice()
        win = v.window().windowHandle()
        zl = v.zeitleiste
        a = zl.mapTo(v.window(), von)
        b = zl.mapTo(v.window(), nach)
        QTest.touchEvent(win, dev).press(0, a, win).commit()
        self.app.processEvents()
        for s in range(1, schritte + 1):
            p = a + QPoint((b.x() - a.x()) * s // schritte, (b.y() - a.y()) * s // schritte)
            QTest.touchEvent(win, dev).move(0, p, win).commit()
            self.app.processEvents()
        QTest.touchEvent(win, dev).release(0, b, win).commit()
        self.app.processEvents()

    def test_finger_ziehen_verschiebt_block(self):
        from PySide6.QtCore import QPoint
        v = self._ansicht()
        v.raster_setzen("1/4")
        vorher = v.arbeit.daten.als_dict()
        zl = v.zeitleiste
        start = self._mitte(v, 0, 1)
        dx = int(round(zl.x_von(2.0) - zl.x_von(0.0)))
        self._finger_zug(v, start, start + QPoint(-dx, 0))
        self.assertEqual(v.arbeit.daten.ebenen[0].bloecke[1].start_beat, 6.0)
        self.assertEqual(v.block_wahl(), (0, 1))
        self.assertEqual(len(v.arbeit._undo), 1, "eine Geste = ein Schritt")
        v.rueckgaengig()
        self.assertEqual(v.arbeit.daten.als_dict(), vorher)

    def test_finger_griff_44px_aendert_laenge(self):
        from PySide6.QtCore import QPoint, QPointF

        from src.ui import touch_keyboard
        from src.ui.vj import zeitleiste_view as ZV
        self.assertGreaterEqual(2 * ZV.GRIFF_FINGER, 44)
        self.assertGreaterEqual(ZV.SPUR_H, 44)
        alt = touch_keyboard.is_touch_mode()
        touch_keyboard.setze_touch_modus(True)
        self.addCleanup(touch_keyboard.setze_touch_modus, alt)
        v = self._ansicht()
        v.raster_setzen("1/4")
        zl = v.zeitleiste
        r = zl.block_rect(0, 0)
        # 15 px neben dem Rand (ausserhalb des Blocks) trifft am Finger den Griff.
        griff = QPoint(int(r.right()) - 15, int(r.center().y()))
        self.assertEqual(zl.treffer(QPointF(griff), True)[2], "griff")
        ziel = QPoint(int(zl.x_von(5.0)), griff.y())
        self._finger_zug(v, griff, ziel)
        self.assertEqual(v.arbeit.daten.ebenen[0].bloecke[0].laenge_beats, 5.0)

    def test_finger_ziehen_in_scroll_flaeche_scrollt_nicht(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QScrollArea

        from src.ui import ziehen_scrollen
        ziehen_scrollen.einrichten(self.app)
        from src.ui.vj.editor_view import VjEditorView
        v = VjEditorView(self.state, uhr=_Uhr())
        v.arbeit = Arbeitskopie(_zwei_bloecke(), "Scroll")
        v.auffrischen()
        v.seite(1)
        v.setMinimumSize(1300, 1400)
        flaeche = QScrollArea()
        flaeche.setWidget(v)
        flaeche.resize(1300, 700)
        self.addCleanup(flaeche.deleteLater)
        flaeche.show()
        self.app.processEvents()
        flaeche.ensureWidgetVisible(v.zeitleiste)
        self.app.processEvents()
        bar = flaeche.verticalScrollBar().value()
        zl = v.zeitleiste
        start = zl.block_rect(0, 1).center().toPoint()
        dx = int(round(zl.x_von(2.0) - zl.x_von(0.0)))
        from PySide6.QtTest import QTest
        dev = QTest.createTouchDevice()
        win = flaeche.windowHandle()
        a = zl.mapTo(flaeche.window(), start)
        QTest.touchEvent(win, dev).press(0, a, win).commit()
        self.app.processEvents()
        for s in range(1, 5):
            QTest.touchEvent(win, dev).move(0, a + QPoint(-dx * s // 4, 30 * s // 4),
                                            win).commit()
            self.app.processEvents()
        QTest.touchEvent(win, dev).release(0, a + QPoint(-dx, 30), win).commit()
        self.app.processEvents()
        self.assertEqual(v.arbeit.daten.ebenen[0].bloecke[1].start_beat, 6.0)
        self.assertEqual(flaeche.verticalScrollBar().value(), bar,
                         "die Zeitleiste ist Zieh-Flaeche, keine Scroll-Flaeche")

    def test_knoepfe_teilen_duplizieren_loeschen_uebergang(self):
        uhr = _Uhr()
        v = self._ansicht(uhr=uhr)
        v.block_waehlen(0, 0)
        uhr.beat = 16.0 + 3.1                 # Schleife: Clip-Beat 3,1
        v.vorschau_rechnen()
        self.assertAlmostEqual(v.zeitleiste.kopf, 3.1, places=6, msg="Kopf folgt")
        v.teilen_knopf.click()
        bl = v.arbeit.daten.ebenen[0].bloecke
        self.assertEqual([(b.start_beat, b.laenge_beats) for b in bl],
                         [(0.0, 3.0), (3.0, 5.0), (8.0, 8.0)])
        self.assertEqual(v.block_wahl(), (0, 1))
        v.ueb_art.setCurrentIndex(v.ueb_art.findData("blende"))
        v.ueb_knopf.click()
        self.assertEqual([(u.an_beat, u.art) for u in v.arbeit.daten.ebenen[0].uebergaenge],
                         [(3.0, "blende")])
        self.assertTrue(v.ueb_weg_knopf.isEnabled())
        v.ueb_weg_knopf.click()
        self.assertEqual(v.arbeit.daten.ebenen[0].uebergaenge, [])
        v.block_waehlen(0, 0)
        v.dupl_knopf.click()
        self.assertEqual(len(v.arbeit.daten.ebenen[0].bloecke), 4)
        v.block_weg_knopf.click()
        self.assertEqual(len(v.arbeit.daten.ebenen[0].bloecke), 3)
        for _ in range(5):
            v.undo_knopf.click()
        self.assertEqual(v.arbeit.daten.als_dict(), _zwei_bloecke().als_dict())

    def test_lied_waehlen_und_anzeigen(self):
        from unittest import mock
        v = self._ansicht(einfacher_clip("tunnel", laenge_beats=32.0))
        self.assertIn("4/4", v.zeitleiste_info.text())
        self.assertFalse(v.abschnitte_knopf.isEnabled())
        self.assertEqual(v.zeitleiste.lied.takte, [0.0, 4.0, 8.0, 12.0, 16.0, 20.0,
                                                    24.0, 28.0, 32.0])
        tl = _timeline().to_dict()
        with mock.patch.object(Z, "lied_quellen", return_value=[("Testlied", tl)]):
            v.auffrischen()
            i = v.lied_wahl.findText("Lied: Testlied")
            self.assertGreater(i, 0)
            v.lied_wahl.setCurrentIndex(i)
            v._lied_gewaehlt()
        self.assertTrue(v.arbeit.daten.liedgebunden)
        self.assertIn("liedgebunden", v.zeitleiste_info.text())
        self.assertTrue(v.abschnitte_knopf.isEnabled())
        v.abschnitte_knopf.click()
        self.assertEqual([b.start_beat for b in v.arbeit.daten.ebenen[0].bloecke],
                         [0.0, 10.0, 18.0])
        v.lied_wahl.setCurrentIndex(0)
        v._lied_gewaehlt()
        self.assertFalse(v.arbeit.daten.liedgebunden)
        v.zeitleiste.grab()

    def test_grossansicht(self):
        v = self._ansicht()
        v.gross_knopf.click()
        self.assertFalse(v._links.isVisible())
        v.gross_knopf.click()
        self.assertTrue(v._links.isVisible())

    def test_kontextmenue_waehrend_zug_schliesst_geste(self):
        """Pruefung: kommt waehrend eines Zugs das Kontextmenue (Rechtsklick,
        langes Druecken) und danach kein passendes Loslassen, darf die Geste
        nicht offen bleiben — sonst landet kein Schritt mehr im Undo."""
        from PySide6.QtCore import QPoint, Qt, QTimer
        from PySide6.QtGui import QContextMenuEvent
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QMenu
        v = self._ansicht()
        zl = v.zeitleiste
        start = self._mitte(v, 0, 1)
        dx = int(round(zl.x_von(3.0) - zl.x_von(0.0)))
        QTest.mousePress(zl, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(zl, start + QPoint(-dx, 0))
        self.assertIsNotNone(v.arbeit._geste)

        def zu():
            for w in QApplication.topLevelWidgets():
                if isinstance(w, QMenu) and w.isVisible():
                    w.close()
        QTimer.singleShot(50, zu)
        QApplication.sendEvent(zl, QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, start + QPoint(-dx, 0), zl.mapToGlobal(start)))
        self.app.processEvents()
        self.assertIsNone(v.arbeit._geste)
        self.assertEqual(len(v.arbeit._undo), 1, "der Zug ist ein Schritt")
        v.arbeit.block_laenge(0, 0, 6.0)
        self.assertEqual(len(v.arbeit._undo), 2, "spaetere Aenderung im Undo")

    def test_undo_waehrend_zug(self):
        """Pruefung: ↶ mitten im Zug schliesst die Geste ab und beendet den
        Zug; ↶ fuehrt danach sauber bis zum Ausgangszustand zurueck."""
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        v = self._ansicht()
        v.arbeit.block_laenge(0, 0, 6.0)
        zl = v.zeitleiste
        start = self._mitte(v, 0, 1)
        QTest.mousePress(zl, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(zl, start + QPoint(60, 0))
        v.rueckgaengig()
        nach_undo = v.arbeit.daten.als_dict()
        QTest.mouseMove(zl, start + QPoint(80, 0))
        QTest.mouseRelease(zl, Qt.MouseButton.LeftButton, pos=start + QPoint(80, 0))
        self.app.processEvents()
        self.assertEqual(v.arbeit.daten.als_dict(), nach_undo, "Zug ist vorbei")
        while v.arbeit.kann_rueckgaengig():
            v.rueckgaengig()
        self.assertEqual(v.arbeit.daten.als_dict(), _zwei_bloecke().als_dict())

    def test_abbau_still_an_ereignis_overrides(self):
        from src.ui.vj import zeitleiste_view
        for cls in vars(zeitleiste_view).values():
            if isinstance(cls, type) and cls.__module__ == zeitleiste_view.__name__:
                for name, f in vars(cls).items():
                    if name.endswith("Event"):
                        self.assertTrue(getattr(f, "__abbau_still__", False),
                                        f"{cls.__name__}.{name} ohne @abbau_still")

    def test_abbau_ohne_warnungen(self):
        import gc
        import warnings
        v = self._ansicht()
        v._takt.timeout.emit()
        v.zeitleiste.grab()
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            v.hide()
            v.deleteLater()
            self.app.processEvents()
            del v
            gc.collect()
            self.app.processEvents()
        self.assertEqual([str(x.message) for x in w], [])


if __name__ == "__main__":
    unittest.main()
