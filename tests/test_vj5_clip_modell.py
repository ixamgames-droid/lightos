"""VJ-5: Clip-Modell, Clip-Bank und Fang im Bildschirm-Renderer.

Geprueft (Erledigt-Kriterium aus ``backlog.d/VJ-5.md``):

* **Show-Rundreise** — ``VjClip`` (EFX-Tag + ``is_vj_clip``) mit Ebenen,
  Bloecken und Modulatoren und die Clip-Bank (Tabelle ``vj_clipbank``)
  ueberstehen Speichern und Laden; eine Alt-DB bekommt die Tabelle.
* **Cue mit vj_clip=7 schaltet auf der naechsten Eins** — manuelle Uhr ueber
  den echten ``takt.Takt`` (Freilauf 120 BPM): der Wechsel wartet bis Beat 4
  und der Clip beginnt genau dort.
* **Farbe aendert den Dimmer nicht**, auch nicht bei laufendem Clip.
* **Blackout schwarz** — ohne Ausgabe-Thread (Rohpuffer), Clip und Phase
  bleiben gemerkt; „Alles Weiss“ zeigt sofort Weiss und behaelt den Clip.
* **Platz verschieben zieht Cue-Werte mit** (Cues, Szenen, Programmer);
  Plaetze werden nie automatisch wiederverwendet.
* **Alt-Show mit Bildschirm ohne neue Kanaele laedt unveraendert** — die
  VJ-1-Modi bleiben Kanal fuer Kanal gleich, auch wenn eine VJ-1-Bibliothek
  um die Clip-Modi ergaenzt wird.

Dazu Modell (robust laden), Mischmodi, Modulatoren, Fang-Raster,
Ueberblendung in Beats und der Sprung der Platz-Kanaele im Cue-Fade.
Alles in einer frischen Test-Bibliothek und der Wegwerf-Show-DB.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
import zipfile
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np                                                    # noqa: E402

from _fixture_quelle import frische_library                           # noqa: E402

from src.core.vj import bildschirm_profil as BP                       # noqa: E402
from src.core.vj import clipbank, ebenen                              # noqa: E402
from src.core.vj import katalog as K                                  # noqa: E402
from src.core.vj.bild import Compositor                               # noqa: E402
from src.core.vj.clip import (Block, ClipDaten, Ebene, Modulator,     # noqa: E402
                              einfacher_clip)
from src.core.vj.kanaele import BereichWerte, Plan, attr_layout       # noqa: E402
from src.core.vj.takt import FANG_RASTER, Takt, naechster_fang        # noqa: E402

ROT = [[255, 0, 0]]
GRUEN = [[0, 255, 0]]
VOLL = K.dmx_bereich(K.nach_schluessel("vollfarbe").id)[0]


def _farbclip(farbe, laenge=16.0) -> ClipDaten:
    c = einfacher_clip("vollfarbe", laenge_beats=laenge)
    c.ebenen[0].bloecke[0].param["farben"] = farbe
    return c


def _bank(**plaetze) -> clipbank.BankStand:
    from types import MappingProxyType
    return clipbank.BankStand(MappingProxyType(
        {int(k[1:]): v for k, v in plaetze.items()}))


def _plan(fang="takt", ueberblend=0.0, b=64, h=36) -> Plan:
    from types import SimpleNamespace as NS
    kan = [NS(**c) for c in BP.kanaele(1, 1, True)]
    layout, lo, _hi = attr_layout(1, kan)
    return Plan(fid=1, universum=32, zeilen=1, spalten=1, layout=layout, lo=lo,
                breite=b, hoehe=h, fang_beats=FANG_RASTER[fang],
                ueberblend_beats=ueberblend)


def _hell(clip=0, overlay=0, r=255, g=255, b=255, dimmer=255, master=255,
          inhalt=VOLL) -> BereichWerte:
    return BereichWerte(master=master, dimmer=dimmer, r=r, g=g, b=b,
                        inhalt=inhalt, clip=clip, overlay=overlay)


class _Bus:
    """Tempo-Bus-Attrappe: 120 BPM, kein Vorschub -> ``Takt`` laeuft frei."""
    bpm = 120.0

    def letzter_vorschub(self):
        return None

    def position(self):
        return 0.0


# ── Modell ─────────────────────────────────────────────────────────────────

class ModellTest(unittest.TestCase):

    def _voll(self) -> ClipDaten:
        return ClipDaten(laenge_beats=32, schleife=False, trigger="gate", spur="overlay",
                         ebenen=[Ebene(id=1, name="Tunnel", mischmodus="normal",
                                       deckkraft=0.8, bloecke=[
                                           Block(id=1, start_beat=0, laenge_beats=8,
                                                 erzeuger="tunnel", param={"x": 2},
                                                 modulatoren=[Modulator(
                                                     param="deckkraft", quelle="sinus",
                                                     teiler=2, tiefe=0.5)]),
                                           Block(id=2, start_beat=8, laenge_beats=24,
                                                 erzeuger="ringe")]),
                                 Ebene(id=2, mischmodus="bildschirm", solo=True,
                                       bloecke=[Block(erzeuger="partikel")])])

    def test_rundreise_und_unbekanntes_bleibt(self):
        c = self._voll()
        d = c.als_dict()
        d["neu_in_v2"] = {"a": 1}
        d["ebenen"][0]["bloecke"][0]["keyframes"] = [{"beat": 1}]
        c2 = ClipDaten.aus_dict(json.loads(json.dumps(d)))
        self.assertEqual(c2.als_dict(), d)

    def test_kaputtes_wirft_nie(self):
        for roh in (None, 3, "x", [], {"ebenen": "x", "laenge_beats": "nan"},
                    {"ebenen": [None, {"mischmodus": "quatsch", "deckkraft": 9}],
                     "laenge_beats": -5, "takt_art": True}):
            c = ClipDaten.aus_dict(roh)
            self.assertIsInstance(c, ClipDaten)
            self.assertGreater(c.laenge_beats, 0)
        c = ClipDaten.aus_dict({"ebenen": [{"mischmodus": "quatsch", "deckkraft": 9}]})
        self.assertEqual((c.ebenen[0].mischmodus, c.ebenen[0].deckkraft), ("normal", 1.0))

    def test_hoechstens_drei_ebenen_rest_bleibt_in_der_datei(self):
        d = {"ebenen": [{"id": i} for i in range(1, 6)]}
        c = ClipDaten.aus_dict(d)
        self.assertEqual([e.id for e in c.ebenen], [1, 2, 3])
        self.assertEqual(len(c.als_dict()["ebenen_ueberzaehlig"]), 2)

    def test_zeiten_in_beats_auf_1_16_raster(self):
        b = Block.aus_dict({"start_beat": 1.13, "laenge_beats": 0.01})
        self.assertEqual((b.start_beat, b.laenge_beats), (1.25, 0.25))

    def test_lokal_schleife_und_halten(self):
        c = ClipDaten(laenge_beats=8)
        self.assertAlmostEqual(c.lokal(9.5), 1.5)
        c.schleife = False
        self.assertLess(c.lokal(20), 8)

    def test_solo_und_aus(self):
        c = self._voll()
        self.assertEqual([e.id for e in c.sichtbare_ebenen()], [2])
        c.ebenen[1].solo = False
        c.ebenen[0].aus = True
        self.assertEqual([e.id for e in c.sichtbare_ebenen()], [2])

    def test_block_bei_spaeterer_gewinnt(self):
        e = Ebene(bloecke=[Block(id=1, start_beat=0, laenge_beats=16),
                           Block(id=2, start_beat=4, laenge_beats=4)])
        self.assertEqual(e.block_bei(5).id, 2)
        self.assertEqual(e.block_bei(9).id, 1)
        self.assertIsNone(e.block_bei(16))

    def test_modulator_formel(self):
        m = Modulator(param="deckkraft", quelle="saege", teiler=4, tiefe=0.5)
        # Basis·(1−tiefe) + tiefe·q  (Endkonzept)
        self.assertAlmostEqual(m.anwenden(1.0, 1.0), 0.5 + 0.5 * 0.25)
        m = Modulator(quelle="dreieck", teiler=2, tiefe=1.0, von=10, bis=20)
        self.assertAlmostEqual(m.anwenden(0.0, 1.0), 20.0)
        self.assertAlmostEqual(Modulator(quelle="puls").quelle_wert(3.0), 1.0)
        z = Modulator(quelle="zufall_beat")
        self.assertEqual(z.quelle_wert(2.2, saat=4), z.quelle_wert(2.9, saat=4))
        self.assertEqual(Modulator(quelle="bass").quelle_wert(0.0), 0.0, "ohne Musik")
        self.assertAlmostEqual(Modulator(quelle="bass").quelle_wert(
            0.0, spektrum=[1, 1, 0, 0, 0, 0]), 1.0)

    def test_fang_raster(self):
        self.assertEqual(naechster_fang(1.3, 4.0), 4.0)
        self.assertEqual(naechster_fang(4.0, 4.0), 4.0, "auf der Eins: sofort")
        self.assertEqual(naechster_fang(4.0000001, 4.0), 4.0)
        self.assertEqual(naechster_fang(5.1, 1.0), 6.0)
        self.assertEqual(naechster_fang(5.1, 0.0), 5.1)
        self.assertEqual(naechster_fang(17, 16), 32)


class MischTest(unittest.TestCase):

    def _px(self, wert):
        return np.full((2, 2, 3), wert, np.uint8)

    def test_vier_mischmodi(self):
        u, o = self._px(100), self._px(200)
        m = ebenen.mischen
        self.assertEqual(int(m(u, o, "normal")[0, 0, 0]), 200)
        self.assertEqual(int(m(u, o, "addieren")[0, 0, 0]), 255)
        self.assertEqual(int(m(u, o, "multiplizieren")[0, 0, 0]), round(100 * 200 / 255))
        self.assertEqual(int(m(u, o, "bildschirm")[0, 0, 0]),
                         255 - round(155 * 55 / 255))
        self.assertEqual(int(m(self._px(255), self._px(255), "multiplizieren")[0, 0, 0]), 255)

    def test_deckkraft(self):
        u, o = self._px(0), self._px(200)
        self.assertIs(ebenen.mischen(u, o, "normal", 0.0), u)
        self.assertAlmostEqual(int(ebenen.mischen(u, o, "normal", 0.5)[0, 0, 0]), 100, delta=1)
        self.assertEqual(int(ebenen.mischen(u, o, "unbekannt", 1.0)[0, 0, 0]), 200)

    def test_drei_ebenen_clip(self):
        c = einfacher_clip("vollfarbe", "vollfarbe", "vollfarbe",
                           mischmodi=("normal", "addieren", "multiplizieren"))
        c.ebenen[0].bloecke[0].param["farben"] = [[100, 0, 0]]
        c.ebenen[1].bloecke[0].param["farben"] = [[100, 50, 0]]
        c.ebenen[2].bloecke[0].param["farben"] = [[128, 255, 255]]
        bild = ebenen.clip_bild(c, 8, 4, 1.0, cache=ebenen.ErzeugerCache())
        self.assertEqual(tuple(int(v) for v in bild[0, 0]), (100, 50, 0))

    def test_modulator_deckkraft_im_bild(self):
        c = _farbclip(ROT)
        c.ebenen[0].bloecke[0].modulatoren = [Modulator(param="deckkraft",
                                                        quelle="saege", teiler=4)]
        cache = ebenen.ErzeugerCache()
        self.assertEqual(int(ebenen.clip_bild(c, 4, 4, 0.0, cache=cache)[0, 0, 0]), 0)
        self.assertAlmostEqual(int(ebenen.clip_bild(c, 4, 4, 2.0, cache=cache)[0, 0, 0]),
                               128, delta=2)

    def test_cache_raeumt_auf(self):
        cache = ebenen.ErzeugerCache()
        ebenen.clip_bild(einfacher_clip("tunnel", "ringe"), 8, 4, 0.0, cache=cache)
        self.assertEqual(len(cache), 2)
        cache.aufraeumen()
        ebenen.clip_bild(einfacher_clip("tunnel"), 8, 4, 0.0, cache=cache)
        cache.aufraeumen()
        self.assertEqual(len(cache), 1)


class FadeSprungTest(unittest.TestCase):

    def test_platz_kanaele_springen_im_cue_fade(self):
        from src.core.engine.cue_stack import FadeState
        f = FadeState({1: {"vj_clip": 3, "vj_overlay#2": 0, "intensity": 0}},
                      {1: {"vj_clip": 7, "vj_overlay#2": 9, "intensity": 200}}, 2.0, 0.0)
        m = f._blend(0.5)[1]
        self.assertEqual((m["vj_clip"], m["vj_overlay#2"], m["intensity"]), (7, 9, 100))
        f.attr_delays = {1: {"intensity": 0.5}}
        self.assertEqual(f.current_values()[1]["vj_clip"], 7)
        # Manueller Crossfade: auf Position 0 noch der Ausgangsplatz.
        f.manual, f.manual_pos = True, 0.0
        self.assertEqual(f.current_values()[1]["vj_clip"], 3)
        f.manual_pos = 0.1
        self.assertEqual(f.current_values()[1]["vj_clip"], 7)


# ── Profil und Kanaele ─────────────────────────────────────────────────────

class ProfilTest(unittest.TestCase):

    def test_clip_kanaele_nur_angehaengt(self):
        for z, s in BP.RASTER:
            alt, neu = BP.kanaele(z, s), BP.kanaele(z, s, True)
            self.assertEqual(neu[:len(alt)], alt, f"{z}x{s}: VJ-1-Teil unveraendert")
            n = z * s
            self.assertEqual([c["attribute"] for c in neu[len(alt):]],
                             ["vj_clip", "vj_overlay"] * n)
            self.assertEqual(len(neu), BP.kanalzahl(z, s, True))
            self.assertEqual(len(alt), BP.kanalzahl(z, s))
        self.assertEqual(BP.kanalzahl(2, 2, True), 45)

    def test_modi_im_profil(self):
        namen = [m["name"] for m in BP.profil_payload()["modes"]]
        self.assertEqual(namen[:7], ["1x1", "1x2", "2x1", "2x2", "2x3", "3x3", "4x4"])
        self.assertIn("2x2 Clip", namen)

    def test_modus_aus_name(self):
        self.assertEqual(BP.modus_aus_name("2x3 Clip"), (2, 3, True))
        self.assertEqual(BP.modus_aus_name("2x3"), (2, 3, False))
        self.assertEqual(BP.modus_aus_name("??", 45), (2, 2, True))
        self.assertEqual(BP.modus_aus_name("??", 37), (2, 2, False))
        from src.core.vj.kanaele import raster_aus_modus
        self.assertEqual(raster_aus_modus("4x4 Clip"), (4, 4))

    def test_bereich_schluessel_und_kopf(self):
        """Bereich k traegt ``vj_clip``/``vj_clip#k`` — auch ein Kopf-Ziel
        (``programmer_key_for_head``) trifft genau diesen Kanal."""
        from src.core.app_state import channel_occurrence_keys, programmer_key_for_head
        from src.core.vj.kanaele import bereich_schluessel
        kan = [SimpleNamespace(**c) for c in BP.kanaele(2, 2, True)]
        keys = [k for _c, k in channel_occurrence_keys(kan)]
        for k in range(4):
            self.assertIn(bereich_schluessel("vj_clip", k), keys)
            self.assertEqual(programmer_key_for_head(kan, "vj_clip", k),
                             bereich_schluessel("vj_clip", k))
        alt = [k for _c, k in channel_occurrence_keys(
            [SimpleNamespace(**c) for c in BP.kanaele(2, 2)])]
        self.assertEqual(keys[:len(alt)], alt, "alte Schluessel an alter Stelle")

    def test_angaben_fang_robust(self):
        a = BP.angaben_aus_json(json.dumps({"fang": "quatsch", "ueberblend_beats": 99}))
        self.assertEqual((a.fang, a.ueberblend_beats), ("takt", 32.0))
        a = BP.angaben_aus_json(BP.BildschirmAngaben(fang="beat").als_json())
        self.assertEqual(a.fang, "beat")
        self.assertEqual(BP.angaben_aus_json("").fang, "takt")

    def test_weiss_ohne_clip(self):
        w = BP.weiss_attrs()
        self.assertEqual((w["vj_clip"], w["vj_overlay"]), (0, 0))

    def test_vjclip_funktion_und_pruefungen(self):
        from src.core.capability.validate import _check_efx
        from src.core.engine import stufen
        from src.core.engine.function_manager import FunctionManager
        from src.core.engine.vj_clip import VjClip
        c = VjClip("Tunnel", daten=_farbclip(ROT))
        d = c.to_dict()
        self.assertEqual((d["type"], d["is_vj_clip"]), ("EFX", True))
        for k in ("motion", "speed_hz", "layers", "pattern"):
            self.assertNotIn(k, d, "darf keinen anderen EFX-Untertyp vortaeuschen")
        fm = FunctionManager()
        fm.from_dict({"functions": [d]})
        f = fm.get(c.id)
        self.assertTrue(getattr(f, "is_vj_clip", False))
        self.assertEqual(f.daten.als_dict(), c.daten.als_dict())
        self.assertEqual(_check_efx(d, "x", SimpleNamespace(efx_algorithms=())), [])
        self.assertEqual(stufen.bausteine_von(f).menge, frozenset())
        self.assertFalse(stufen.bausteine_von(f).unbekannt)
        self.assertEqual(stufen.art_von(f), "Bildschirm-Clip")
        self.assertIsNone(f.write({}, [], 0.02))


# ── Compositor mit Fang ────────────────────────────────────────────────────

class FangTest(unittest.TestCase):

    def setUp(self):
        self.bank = _bank(p7=_farbclip(ROT), p8=_farbclip(GRUEN))

    def _px(self, comp, beat, w, **kw):
        return tuple(int(v) for v in comp.bild([w], beat, bank=self.bank, **kw)[18, 32])

    def test_wechsel_wartet_auf_die_eins(self):
        comp = Compositor(_plan())
        self.assertEqual(self._px(comp, 0.0, _hell(clip=0)), (255, 255, 255), "Inhalt")
        self.assertEqual(self._px(comp, 1.3, _hell(clip=7)), (255, 255, 255))
        self.assertEqual(comp.clip_zustand(0)["clip_wartet"], (7, 4.0))
        self.assertEqual(self._px(comp, 3.99, _hell(clip=7)), (255, 255, 255))
        self.assertEqual(self._px(comp, 4.02, _hell(clip=7)), (255, 0, 0))
        z = comp.clip_zustand(0)
        self.assertEqual(z["clip"], 7)
        self.assertAlmostEqual(z["clip_start"], 4.0, places=6, msg="Start AUF der Eins")

    def test_zurueck_vor_dem_fang_hebt_auf(self):
        comp = Compositor(_plan())
        self._px(comp, 0.0, _hell(clip=8))
        self._px(comp, 1.0, _hell(clip=7))
        self.assertEqual(self._px(comp, 2.0, _hell(clip=8)), (0, 255, 0))
        self.assertIsNone(comp.clip_zustand(0)["clip_wartet"])
        self.assertEqual(self._px(comp, 4.5, _hell(clip=8)), (0, 255, 0))

    def test_fang_aus_und_beat(self):
        comp = Compositor(_plan(fang="aus"))
        self._px(comp, 0.0, _hell(clip=0))
        self.assertEqual(self._px(comp, 1.3, _hell(clip=7)), (255, 0, 0))
        comp = Compositor(_plan(fang="beat"))
        self._px(comp, 0.0, _hell(clip=0))
        self.assertEqual(self._px(comp, 1.3, _hell(clip=7)), (255, 255, 255))
        self.assertEqual(self._px(comp, 2.0, _hell(clip=7)), (255, 0, 0))

    def test_ueberblendung_in_beats(self):
        comp = Compositor(_plan(ueberblend=2.0))
        self._px(comp, 0.0, _hell(clip=8))
        self._px(comp, 3.0, _hell(clip=7))
        self.assertEqual(self._px(comp, 4.0, _hell(clip=7)), (0, 255, 0), "t=0")
        r, g, _b = self._px(comp, 5.0, _hell(clip=7))
        self.assertAlmostEqual(r, 128, delta=2)
        self.assertAlmostEqual(g, 128, delta=2)
        self.assertEqual(self._px(comp, 6.0, _hell(clip=7)), (255, 0, 0))

    def test_overlay_ueber_dem_hauptclip(self):
        ovl = _farbclip([[0, 0, 200]])
        ovl.ebenen[0].mischmodus = "addieren"
        self.bank = _bank(p7=_farbclip(ROT), p9=ovl)
        comp = Compositor(_plan())
        self.assertEqual(self._px(comp, 0.0, _hell(clip=7, overlay=9)), (255, 0, 200))

    def test_leerer_platz_schwarz_mit_meldung(self):
        comp = Compositor(_plan())
        self.assertEqual(self._px(comp, 0.0, _hell(clip=42)), (0, 0, 0))
        self.assertIn("42", comp.meldungen[0])

    def test_farbe_ist_multiplikator_nie_helligkeit(self):
        comp = Compositor(_plan())
        self.assertEqual(self._px(comp, 0.0, _hell(clip=7, dimmer=128)),
                         (128, 0, 0), "Dimmer halbiert")
        self.assertEqual(self._px(comp, 0.1, _hell(clip=7, dimmer=128, r=0)), (0, 0, 0))
        self.assertEqual(self._px(comp, 0.2, _hell(clip=7, dimmer=0, r=255)), (0, 0, 0),
                         "Farbe voll zieht den Dimmer nicht auf")

    def test_dunkel_haelt_clip_und_phase(self):
        comp = Compositor(_plan())
        self._px(comp, 0.0, _hell(clip=7))
        start = comp.clip_zustand(0)["clip_start"]
        # Blackout: alles 0 (auch vj_clip) -> schwarz, Clip bleibt gemerkt.
        null = BereichWerte(master=0, dimmer=0, r=0, g=0, b=0, tempo=0)
        self.assertEqual(self._px(comp, 1.0, null), (0, 0, 0))
        self.assertEqual(self._px(comp, 6.0, null), (0, 0, 0))
        self.assertEqual(self._px(comp, 6.5, _hell(clip=7)), (255, 0, 0))
        self.assertEqual(comp.clip_zustand(0)["clip_start"], start, "nicht neu gestartet")

    def test_schwarz_flag(self):
        comp = Compositor(_plan())
        self.assertEqual(self._px(comp, 0.0, _hell(clip=7), schwarz=True), (0, 0, 0))

    def test_weiss_sofort_clip_bleibt(self):
        comp = Compositor(_plan())
        self._px(comp, 0.0, _hell(clip=7))
        self.assertEqual(self._px(comp, 1.3, _hell(clip=0), weiss=True), (255, 255, 255))
        self.assertEqual(comp.clip_zustand(0)["clip"], 7)
        self.assertEqual(self._px(comp, 1.5, _hell(clip=7)), (255, 0, 0), "sofort zurueck")


# ── Mit echtem AppState ────────────────────────────────────────────────────

class _ShowBasis(unittest.TestCase):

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
        self.tmp = tempfile.mkdtemp(prefix="lightos_vj5_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _patchen(self, z=1, s=1, clip=True, **kw):
        fid = BP.bildschirm_patchen(self.state, z, s, engine=self.eng, clip=clip, **kw)
        self.fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        return fid

    def _clip(self, daten, name="Clip", platz=None):
        from src.core.engine.vj_clip import VjClip
        c = VjClip(name, daten=daten)
        self.state.function_manager.add(c)
        p = clipbank.belegen(self.state, c.id, platz)
        return c, p

    def _adr(self, schluessel):
        from src.core.app_state import channel_occurrence_keys, get_channels_for_patched
        for ch, k in channel_occurrence_keys(get_channels_for_patched(self.fx)):
            if k == schluessel:
                return self.fx.address + ch.channel_number - 1
        raise AssertionError(f"kein Kanal {schluessel}")

    def _frame(self):
        self.state._render_frame(0.02)
        self.state.output_manager._display_frame.pop(self.fx.universe, None)
        return self.state.universes[self.fx.universe].get_all()

    def _mitte(self, bild):
        h, b = bild.pixel.shape[:2]
        return tuple(int(v) for v in bild.pixel[h // 2, b // 2])


class CueFangTest(_ShowBasis):

    def test_cue_mit_vj_clip_7_schaltet_auf_der_naechsten_eins(self):
        from src.core.engine.cue import Cue
        from src.core.engine.cue_stack import CueStack
        fid = self._patchen()
        self._clip(_farbclip(ROT), "Rot", platz=7)
        stack = CueStack("VJ-5")
        stack.cues.append(Cue(number=1.0, fade_in=0.0, values={fid: {
            "intensity": 255, "intensity#1": 255, "vj_inhalt": VOLL}}))
        # Cue 2 blendet 2 s — der Platz springt trotzdem (kein 4, 5, 6).
        stack.cues.append(Cue(number=2.0, fade_in=2.0, values={fid: {"vj_clip": 7}}))
        alt = list(self.state.cue_stacks)
        self.state.cue_stacks.append(stack)
        self.addCleanup(lambda: self.state.cue_stacks.__setitem__(slice(None), alt))
        ex = self.state.playback_engine.get_executor(1)
        self.addCleanup(ex.reset)
        ex.stack = stack

        from src.core.engine.show_zeit import manuelle_uhr
        with manuelle_uhr(50.0) as uhr:
            # Eine Uhr fuer Cue-Fades UND Takt (show_zeit), 120 BPM Freilauf.
            r = self.state.vj_ausgabe.renderer(fid)
            r.takt = Takt(bus=_Bus())
            self._lauf(stack, r, uhr)

    def _lauf(self, stack, r, uhr):
        def bei(beat):
            uhr.vorruecken(50.0 + beat * 0.5 - uhr())
            self._frame()
            return self._mitte(r.bild_rechnen())

        r.takt.position()                             # Beat 0 bei t = 50 s
        stack.go()
        self.assertEqual(bei(0.01), (255, 255, 255), "Cue 1: Vollfarbe")
        bei(1.3)
        stack.go()
        self.assertEqual(bei(1.3), (255, 255, 255), "wartet auf die Eins")
        self.assertEqual(self._frame()[self._adr("vj_clip") - 1], 7, "Kanal sprang")
        self.assertEqual(r._compositor.clip_zustand(0)["clip_wartet"], (7, 4.0))
        self.assertEqual(bei(3.9), (255, 255, 255))
        self.assertEqual(bei(4.0), (255, 0, 0), "auf der Eins")
        self.assertAlmostEqual(r._compositor.clip_zustand(0)["clip_start"], 4.0, places=6)
        self.assertEqual(bei(7.9), (255, 0, 0), "Clip laeuft weiter")


class BildTest(_ShowBasis):

    def _hell_mit_clip(self, platz=7):
        fid = self.fx.fid
        prog = self.state.programmer.setdefault(fid, {})
        prog.update({"intensity": 255, "intensity#1": 255, "vj_clip": platz})

    def test_farbe_aendert_den_dimmer_nicht(self):
        self._patchen()
        self._clip(_farbclip(ROT), platz=7)
        self.state.set_programmer_value(self.fx.fid, "intensity#1", 200)
        self.state.set_programmer_value(self.fx.fid, "vj_clip", 7)
        for wert in (0, 255, 0, 255):
            for a in ("color_r", "color_g", "color_b"):
                self.state.set_programmer_value(self.fx.fid, a, wert)
            frame = self._frame()
            self.assertEqual(frame[self._adr("intensity#1") - 1], 200, wert)
            self.assertEqual(frame[self._adr("intensity") - 1], 0, "Master bleibt 0")
            self.assertEqual(frame[self._adr("vj_clip") - 1], 7)

    def test_blackout_schwarz_und_clip_bleibt(self):
        self._patchen()
        self._clip(_farbclip(ROT), platz=7)
        self._hell_mit_clip()
        om = self.state.output_manager
        r = self.state.vj_ausgabe.renderer(self.fx.fid)
        r.takt = SimpleNamespace(position=lambda: 1.0, modus="bus")
        self._frame()
        self.assertEqual(self._mitte(r.bild_rechnen()), (255, 0, 0), "Vorbedingung")
        start = r._compositor.clip_zustand(0)["clip_start"]
        om.set_blackout(True)
        self.addCleanup(om.set_blackout, False)
        self._frame()
        self.assertFalse(r.bild_rechnen().pixel.any(), "Blackout ohne Ausgabe-Thread")
        self.assertFalse(self.state.vj_ausgabe.anzeige_bild(self.fx.fid).pixel.any())
        om.set_blackout(False)
        self._frame()
        self.assertEqual(self._mitte(r.bild_rechnen()), (255, 0, 0))
        self.assertEqual(r._compositor.clip_zustand(0)["clip_start"], start)

    def test_alles_weiss_zeigt_sofort_weiss(self):
        self._patchen()
        self._clip(_farbclip(ROT), platz=7)
        self._hell_mit_clip()
        r = self.state.vj_ausgabe.renderer(self.fx.fid)
        r.takt = SimpleNamespace(position=lambda: 1.0, modus="bus")
        self._frame()
        self.assertEqual(self._mitte(r.bild_rechnen()), (255, 0, 0))
        self.addCleanup(self.state.set_all_white, False)
        self.state.set_all_white(True)
        self._frame()
        self.assertEqual(self._mitte(r.bild_rechnen()), (255, 255, 255))
        self.state.set_all_white(False)
        self._frame()
        self.assertEqual(self._mitte(r.bild_rechnen()), (255, 0, 0), "Clip ohne Fang zurueck")


class BankTest(_ShowBasis):

    def test_platz_verschieben_zieht_cue_werte_mit(self):
        from src.core.app_state import channel_occurrence_keys, get_channels_for_patched
        from src.core.engine.cue import Cue
        from src.core.engine.cue_stack import CueStack
        from src.core.engine.scene import Scene
        fid = self._patchen(2, 2)
        clip, p = self._clip(_farbclip(ROT), platz=7)
        anderer, _p3 = self._clip(_farbclip(GRUEN), platz=3)
        stack = CueStack("VJ-5")
        stack.cues.append(Cue(number=1.0, values={
            fid: {"vj_clip": 7, "vj_overlay#1": 7, "vj_clip#2": 3, "intensity": 7},
            999: {"vj_clip": 7}}))
        alt = list(self.state.cue_stacks)
        self.state.cue_stacks.append(stack)
        self.addCleanup(lambda: self.state.cue_stacks.__setitem__(slice(None), alt))
        kanal = {k: ch.channel_number for ch, k in
                 channel_occurrence_keys(get_channels_for_patched(self.fx))}
        sc = Scene("Look")
        sc.set_value(fid, kanal["vj_clip#3"], 7)
        sc.set_value(fid, kanal["vj_inhalt"], 7)       # gleicher Wert, anderer Kanal
        self.state.function_manager.add(sc)
        self.state.set_programmer_value(fid, "vj_clip#1", 7)

        self.assertEqual(clipbank.verwendungen(self.state, 7), 3)
        self.assertEqual(clipbank.verschieben(self.state, 7, 9), 3)
        werte = stack.cues[0].values
        self.assertEqual(werte[fid], {"vj_clip": 9, "vj_overlay#1": 9,
                                      "vj_clip#2": 3, "intensity": 7})
        self.assertEqual(werte[999], {"vj_clip": 7}, "kein Bildschirm: unberuehrt")
        self.assertEqual(sc.get_value(fid, kanal["vj_clip#3"]), 9)
        self.assertEqual(sc.get_value(fid, kanal["vj_inhalt"]), 7)
        self.assertEqual(self.state.programmer[fid]["vj_clip#1"], 9)
        self.assertEqual(clipbank.plaetze(self.state), {3: anderer.id, 7: None, 9: clip.id})
        self.assertIs(self.state.vj_ausgabe.bank().clip(9).ebenen[0].bloecke[0]
                      .param["farben"] == ROT, True)
        self.assertIsNone(self.state.vj_ausgabe.bank().clip(7))
        # Nie wiederverwenden: der naechste automatische Platz ist 10, nicht 7.
        neu, p_neu = self._clip(_farbclip(ROT))
        self.assertEqual(p_neu, 10)
        with self.assertRaises(ValueError):
            clipbank.verschieben(self.state, 9, 3)       # belegt
        with self.assertRaises(ValueError):
            clipbank.verschieben(self.state, 7, 11)      # leer

    def test_bank_stand_ist_eine_kopie(self):
        self._patchen()
        clip, _p = self._clip(_farbclip(ROT), platz=1)
        stand = self.state.vj_ausgabe.bank()
        clip.daten.ebenen[0].deckkraft = 0.1          # Editor aendert live
        self.assertEqual(stand.clip(1).ebenen[0].deckkraft, 1.0)
        self.assertIsNot(stand.clip(1), clip.daten)


class NachbesserungTest(_ShowBasis):
    """Nachbesserung nach Pruefung: Verschieben zieht auch den LAUFENDEN Stand
    (Cueliste, Renderer) sowie Snaps und Paletten mit; ein geloeschter Clip
    verschwindet aus dem Bank-Stand."""

    def test_verschieben_waehrend_die_cue_steht_bleibt_sichtbar(self):
        from src.core.engine.cue import Cue
        from src.core.engine.cue_stack import CueStack
        fid = self._patchen()
        self._clip(_farbclip(ROT), "Rot", platz=7)
        stack = CueStack("VJ-5")
        stack.cues.append(Cue(number=1.0, fade_in=0.0, values={fid: {
            "intensity": 255, "intensity#1": 255, "vj_clip": 7}}))
        alt = list(self.state.cue_stacks)
        self.state.cue_stacks.append(stack)
        self.addCleanup(lambda: self.state.cue_stacks.__setitem__(slice(None), alt))
        ex = self.state.playback_engine.get_executor(1)
        self.addCleanup(ex.reset)
        ex.stack = stack
        r = self.state.vj_ausgabe.renderer(fid)
        r.takt = SimpleNamespace(position=lambda: 1.0, modus="bus")   # weit vor der Eins
        from src.core.engine.show_zeit import manuelle_uhr
        uhr = self.enterContext(manuelle_uhr(50.0))
        stack.go()
        uhr.vorruecken(0.5)                       # Cue-Fade (0 s) sicher fertig
        self._frame()
        self.assertEqual(self._mitte(r.bild_rechnen()), (255, 0, 0), "Vorbedingung")
        clipbank.verschieben(self.state, 7, 9)
        frame = self._frame()
        self.assertEqual(frame[self._adr("vj_clip") - 1], 9, "laufende Cue zeigt den neuen Platz")
        self.assertEqual(self._mitte(r.bild_rechnen()), (255, 0, 0),
                         "kein Fang, kein Schwarz: Verschieben ist nur Umbenennen")
        z = r._compositor.clip_zustand(0)
        self.assertEqual((z["clip"], z["clip_wartet"]), (9, None))

    def test_verschieben_zieht_snaps_und_paletten_mit(self):
        from src.core.engine.palette import Palette, PaletteType, get_palette_manager
        from src.core.engine.snap_library import get_snap_library
        fid = self._patchen()
        self._clip(_farbclip(ROT), "Rot", platz=7)
        lib = get_snap_library()
        snap = lib.add_snap("Clip", "", {fid: {"vj_clip": 7, "intensity": 7}})
        self.addCleanup(lib.remove_snap, snap.id)
        pm = get_palette_manager()
        pal = Palette("Clip", PaletteType.ALL, values={"vj_overlay": 7},
                      fixture_values={fid: {"vj_clip": 7}})
        pm.add(pal)
        self.addCleanup(pm.remove, pal)
        self.assertEqual(clipbank.verwendungen(self.state, 7), 3)
        self.assertEqual(clipbank.verschieben(self.state, 7, 9), 3)
        self.assertEqual(lib.get(snap.id).values[fid], {"vj_clip": 9, "intensity": 7})
        self.assertEqual(pal.fixture_values[fid], {"vj_clip": 9})
        self.assertEqual(pal.values, {"vj_overlay": 9})

    def test_geloeschter_clip_faellt_aus_dem_bank_stand(self):
        self._patchen()
        c, _p = self._clip(_farbclip(ROT), "Rot", platz=7)
        self.assertIsNotNone(self.state.vj_ausgabe.bank().clip(7))
        self.state.function_manager.remove(c.id)
        self.assertIsNone(self.state.vj_ausgabe.bank().clip(7), "nicht weiterspielen")
        self.state.function_manager.add(c)                  # Rueckgaengig
        self.assertIsNotNone(self.state.vj_ausgabe.bank().clip(7))

    def test_umzug_vergisst_neu_belegten_platz(self):
        self._patchen()
        self._clip(_farbclip(ROT), "Rot", platz=7)
        clipbank.verschieben(self.state, 7, 9)
        self.assertEqual(dict(self.state.vj_ausgabe.bank().umzug), {7: 9})
        self._clip(_farbclip(GRUEN), "Gruen", platz=7)
        self.assertEqual(dict(self.state.vj_ausgabe.bank().umzug), {})


class PersistenzTest(_ShowBasis):

    def _speichern(self, name="vj5.lshow"):
        from src.core.show.show_file import save_show
        pfad = os.path.join(self.tmp, name)
        save_show(pfad)
        with zipfile.ZipFile(pfad) as z:
            return pfad, json.loads(z.read("show.json").decode("utf-8"))

    def test_show_rundreise(self):
        from src.core.show.show_file import load_show
        fid = self._patchen(2, 2, angaben=BP.BildschirmAngaben(fang="beat",
                                                               ueberblend_beats=2))
        daten = ModellTest._voll(None)
        clip, _p = self._clip(daten, "Drei Ebenen", platz=7)
        pfad, show = self._speichern()
        self.assertEqual(show["vj_clipbank"], [{"platz": 7, "clip_id": clip.id}])
        eintrag = next(f for f in show["functions"]["functions"] if f["id"] == clip.id)
        self.assertEqual((eintrag["type"], eintrag["is_vj_clip"]), ("EFX", True))

        clipbank.leeren(self.state, 7)
        self.state.function_manager.remove(clip.id)
        load_show(pfad)
        f = self.state.function_manager.get(clip.id)
        self.assertTrue(getattr(f, "is_vj_clip", False))
        self.assertEqual(f.name, "Drei Ebenen")
        self.assertEqual(f.daten.als_dict(), daten.als_dict())
        self.assertEqual(clipbank.plaetze(self.state), {7: clip.id})
        fx = next(x for x in self.state.get_patched_fixtures() if x.fid == fid)
        self.assertEqual((fx.mode_name, fx.channel_count), ("2x2 Clip", 45))
        a = BP.angaben_aus_json(fx.bildschirm_angaben)
        self.assertEqual((a.fang, a.ueberblend_beats), ("beat", 2.0))
        ausgabe = self.state.vj_ausgabe
        self.assertEqual(ausgabe.bank().clip(7).als_dict(), daten.als_dict())
        self.assertEqual(ausgabe.renderer(fid).plan.fang_beats, 1.0)

    def test_neue_show_leert_die_bank(self):
        from src.core.show.show_file import reset_show
        self._patchen()
        self._clip(_farbclip(ROT), platz=7)
        reset_show()
        self.assertEqual(clipbank.plaetze(self.state), {})

    def test_alt_show_mit_bildschirm_ohne_neue_kanaele_laedt_unveraendert(self):
        """Eine Show aus VJ-1 (Modus "2x2", 37 Kanaele, kein Bank-Block) auf
        einer VJ-1-Bibliothek: die Bibliothek bekommt die Clip-Modi dazu,
        der gepatchte Bildschirm verrutscht keinen Kanal."""
        from sqlalchemy.orm import Session
        from src.core.app_state import (channel_occurrence_keys, clear_channel_cache,
                                        get_channels_for_patched)
        from src.core.database import fixture_db as fdb
        from src.core.database.models import FixtureMode
        from src.core.show.show_file import load_show
        # Bibliothek wie unter VJ-1: Profil nur mit den VJ-1-Modi.
        vj1 = BP._payload([m for m in BP._modi() if not m["name"].endswith("Clip")])
        pid = fdb.create_user_profile(vj1, engine=self.eng)

        def kanaele_2x2():
            with Session(self.eng) as s:
                m = s.query(FixtureMode).filter_by(fixture_id=pid, name="2x2").one()
                return [(c.channel_number, c.attribute, c.default_value)
                        for c in sorted(m.channels, key=lambda c: c.channel_number)]
        vorher_kan = kanaele_2x2()
        fid = self._patchen(2, 2, clip=False)
        self.assertEqual(self.fx.fixture_profile_id, pid)
        self.assertEqual(kanaele_2x2(), vorher_kan, "VJ-1-Modus unveraendert")
        with Session(self.eng) as s:
            namen = {m.name for m in s.query(FixtureMode).filter_by(fixture_id=pid)}
        self.assertIn("2x2 Clip", namen, "Clip-Modi angehaengt")
        zweiter = self._patchen(1, 1, clip=False)           # direkt dahinter
        self.fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        self.state.programmer.setdefault(fid, {}).update(
            {"intensity": 255, "intensity#2": 255, "vj_inhalt#1": VOLL})
        clear_channel_cache()
        vorher = {k: self.fx.address + ch.channel_number - 1 for ch, k in
                  channel_occurrence_keys(get_channels_for_patched(self.fx))}
        r = self.state.vj_ausgabe.renderer(fid)
        r.takt = SimpleNamespace(position=lambda: 0.0, modus="bus")
        self._frame()
        bild_vorher = r.bild_rechnen().pixel.copy()

        pfad, show = self._speichern("alt.lshow")
        self.assertNotIn("vj_clipbank", show, "Show ohne Clips bleibt ohne Block")
        self.assertNotIn("vj_clip", json.dumps(show["patch"]))
        load_show(pfad)
        clear_channel_cache()
        fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        self.assertEqual((fx.mode_name, fx.channel_count, fx.address), ("2x2", 37, 1))
        z2 = next(f for f in self.state.get_patched_fixtures() if f.fid == zweiter)
        self.assertEqual(z2.address, 38, "Nachbar verrutscht nicht")
        nachher = {k: fx.address + ch.channel_number - 1 for ch, k in
                   channel_occurrence_keys(get_channels_for_patched(fx))}
        self.assertEqual(nachher, vorher)
        self.assertNotIn("vj_clip", nachher)
        self.assertEqual(clipbank.plaetze(self.state), {})
        self.fx = fx
        self.state.programmer.setdefault(fid, {}).update(
            {"intensity": 255, "intensity#2": 255, "vj_inhalt#1": VOLL})
        r = self.state.vj_ausgabe.renderer(fid)
        r.takt = SimpleNamespace(position=lambda: 0.0, modus="bus")
        self._frame()
        self.assertTrue(np.array_equal(r.bild_rechnen().pixel, bild_vorher))


class MigrationTest(unittest.TestCase):

    def test_alt_db_bekommt_die_tabelle(self):
        import sqlite3
        from sqlalchemy import create_engine, inspect
        from src.core.database.models import migrate_show_db
        tmp = tempfile.mkdtemp(prefix="lightos_vj5_mig_")
        self.addCleanup(shutil.rmtree, tmp, True)
        pfad = os.path.join(tmp, "alt.db")
        con = sqlite3.connect(pfad)
        con.execute("CREATE TABLE patched_fixtures (id INTEGER PRIMARY KEY, fid INTEGER, "
                    "label VARCHAR(80), universe INTEGER, address INTEGER)")
        con.commit()
        con.close()
        eng = create_engine(f"sqlite:///{pfad}")
        self.addCleanup(eng.dispose)
        migrate_show_db(eng)
        migrate_show_db(eng)                       # idempotent
        cols = {c["name"] for c in inspect(eng).get_columns("vj_clipbank")}
        self.assertEqual(cols, {"platz", "clip_id"})


if __name__ == "__main__":
    unittest.main()
