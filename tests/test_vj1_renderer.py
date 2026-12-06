"""VJ-1d: Render-Thread (``src/core/vj/renderer``) und ``VjAusgabe``
(``src/core/vj/ausgabe``) mit ihrem Lebenszyklus im AppState.

Geprueft: Start, Stopp und join ohne haengenden Thread, Blackout-Abo wird
abgemeldet; Show-Wechsel liefert sofort ein schwarzes Bild mit neuer
Generation und leert den Text-Cache; Watchdog (Bild aelter als 1 s ->
schwarz); Schwarz-Flag je Bildschirm und global; Freeze haelt das Bild;
der AppState legt Renderer beim Patchen an, entfernt sie beim Show-Wechsel
und haelt sie beim Beenden an.

Gewartet wird auf Bedingungen, nie auf feste Zeiten.
"""
from __future__ import annotations

import os
import threading
import time
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.core.vj import katalog as K                                 # noqa: E402
from src.core.vj.ausgabe import WATCHDOG_S, VjAusgabe                # noqa: E402
from src.core.vj.kanaele import Plan, attr_layout, bereich_schluessel  # noqa: E402


def _warte(bedingung, frist=5.0):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.005)
    return bedingung()


class _Uhr:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


class _Takt:
    def __init__(self):
        self.pos = 0.0
        self.modus = "bus"

    def position(self):
        return self.pos


class _Om:
    """Attrappe: kein Display-Frame (kein Ausgabe-Thread), Blackout-Abo."""

    def __init__(self):
        self._blackout = False
        self._blackout_callbacks = []
        self.grand_master = 1.0

    def get_display_frame(self, _u):
        return None

    def _blackout_wirksam(self):
        return self._blackout

    def set_blackout(self, an):
        self._blackout = an
        for cb in list(self._blackout_callbacks):
            cb(an)

    def subscribe_blackout(self, cb):
        self._blackout_callbacks.append(cb)

    def unsubscribe_blackout(self, cb):
        self._blackout_callbacks.remove(cb)


class _Universum:
    def __init__(self):
        self.puffer = bytearray(512)

    def get_all(self):
        return bytes(self.puffer)


def _plan(fid=1, z=2, s=2):
    chans = [SimpleNamespace(**c) for c in BP.kanaele(z, s)]
    lay, lo, _ = attr_layout(1, chans)
    return Plan(fid=fid, universum=32, zeilen=z, spalten=s, layout=lay, lo=lo,
                breite=64, hoehe=36, texte=("",) * BP.TEXT_PLAETZE)


def _hell(uni: _Universum, plan: Plan, inhalt="vollfarbe"):
    idx = dict(plan.layout)
    uni.puffer[plan.lo + idx["intensity"]] = 255
    for k in range(plan.anzahl):
        for a in ("intensity", "color_r", "color_g", "color_b"):
            uni.puffer[plan.lo + idx[bereich_schluessel(a, k)]] = 255
        uni.puffer[plan.lo + idx[bereich_schluessel("vj_inhalt", k)]] = \
            K.dmx_bereich(K.nach_schluessel(inhalt).id)[0]


class AusgabeTest(unittest.TestCase):

    def setUp(self):
        self.om, self.uni, self.uhr, self.takt = _Om(), _Universum(), _Uhr(), _Takt()
        self.a = VjAusgabe(om=self.om, universen={32: self.uni}, takt=self.takt,
                           uhr=self.uhr)
        self.addCleanup(self.a.beenden)
        self.plan = _plan()
        self.a.aktualisieren([], plaene={1: self.plan})
        _hell(self.uni, self.plan)
        self.r = self.a.renderer(1)

    def test_start_stopp_join(self):
        self.assertFalse(self.r.laeuft(), "Patchen allein startet keinen Thread")
        self.a.starten()
        self.assertTrue(_warte(lambda: self.r.letztes() is not None
                               and self.r.letztes().nummer >= 3))
        namen = [t.name for t in threading.enumerate()]
        self.assertIn("VJ-Renderer-1", namen)
        self.assertTrue(self.a.beenden(timeout=2.0))
        self.assertFalse(self.a.threads_laufen())
        self.assertNotIn("VJ-Renderer-1", [t.name for t in threading.enumerate()])
        self.assertEqual(self.om._blackout_callbacks, [], "Blackout-Abo abgemeldet")
        self.assertTrue(self.a.beenden(), "zweites Beenden schadet nicht")

    def test_blackout_meldung_weckt_den_thread(self):
        self.a.starten()
        self.assertTrue(_warte(lambda: (self.r.letztes() or SimpleNamespace(
            pixel=None)).pixel is not None and self.r.letztes().pixel.any()))
        self.om.set_blackout(True)
        self.assertTrue(_warte(lambda: not self.r.letztes().pixel.any()))

    def test_neuer_bildschirm_startet_bei_laufender_ausgabe_weg_stoppt(self):
        self.a.starten()
        self.a.aktualisieren([], plaene={1: self.plan, 2: _plan(2, 1, 1)})
        r2 = self.a.renderer(2)
        self.assertTrue(_warte(r2.laeuft))
        self.a.aktualisieren([], plaene={1: self.plan})
        self.assertIsNone(self.a.renderer(2))
        self.assertFalse(r2.laeuft(), "entfernter Bildschirm: Thread gejoint")

    def test_show_wechsel_schwarz_und_neue_generation(self):
        self.assertTrue(self.r.bild_rechnen().pixel.any())
        self.a.text_masken.liefern(("Robin", ""), [[255]])
        gen = self.a.show_wechsel()
        self.assertEqual(gen, 1)
        b = self.r.letztes()
        self.assertEqual((b.generation, b.schwarz, bool(b.pixel.any())), (1, True, False))
        self.assertEqual(len(self.a.text_masken), 0, "Text-Cache geleert")
        self.assertIsNone(self.a.text_masken.holen("Robin"))
        nach = self.r.bild_rechnen()
        self.assertEqual(nach.generation, 1)
        self.assertGreater(nach.nummer, b.nummer)

    def test_watchdog(self):
        self.r.bild_rechnen()
        self.assertTrue(self.a.anzeige_bild(1).pixel.any())
        self.uhr.t += WATCHDOG_S * 0.5
        self.assertTrue(self.a.anzeige_bild(1).pixel.any())
        self.uhr.t += WATCHDOG_S                     # Renderer haengt
        b = self.a.anzeige_bild(1)
        self.assertTrue(b.schwarz)
        self.assertFalse(b.pixel.any())
        self.r.bild_rechnen()
        self.assertTrue(self.a.anzeige_bild(1).pixel.any())

    def test_schwarz_flag_je_bildschirm_und_global(self):
        self.a.aktualisieren([], plaene={1: self.plan, 2: _plan(2)})
        r2 = self.a.renderer(2)
        self.a.setze_schwarz(True, fid=1)
        self.assertFalse(self.r.bild_rechnen().pixel.any())
        self.assertTrue(r2.bild_rechnen().pixel.any())
        self.assertFalse(self.a.anzeige_bild(1).pixel.any())
        self.a.setze_schwarz(False, fid=1)
        self.a.setze_schwarz(True)
        self.assertFalse(r2.bild_rechnen().pixel.any())
        self.assertFalse(self.r.bild_rechnen().pixel.any())
        self.a.setze_schwarz(False)
        self.assertTrue(self.r.bild_rechnen().pixel.any())

    def test_freeze_haelt_das_bild(self):
        _hell(self.uni, self.plan, "tunnel")
        self.takt.pos = 1.0
        b1 = self.r.bild_rechnen()
        self.takt.modus = "freeze"
        _hell(self.uni, self.plan, "ringe")
        self.uhr.t += 0.5
        b2 = self.r.bild_rechnen()
        self.assertEqual(b2.nummer, b1.nummer, "keine neue Bildnummer im Freeze")
        self.assertIs(b2.pixel, b1.pixel)
        self.uhr.t += WATCHDOG_S * 0.9
        self.r.bild_rechnen()
        self.assertFalse(self.a.anzeige_bild(1).schwarz, "Watchdog bleibt ruhig")
        self.om.set_blackout(True)
        self.assertFalse(self.r.bild_rechnen().pixel.any(), "Blackout wirkt auch im Freeze")

    def test_freeze_haelt_den_takt(self):
        from src.core.engine import show_zeit
        from src.core.engine.tempo_bus import TempoBus
        from src.core.vj.takt import Takt
        eingefroren = [False]
        with show_zeit.manuelle_uhr(0.0) as uhr:
            bus = TempoBus("vj-r", source="manual")
            bus.set_bpm(120.0)
            t = Takt(bus, ist_eingefroren=lambda: eingefroren[0])
            for _ in range(10):
                uhr.vorruecken(1 / 44)
                bus.advance_frame(1 / 44)
                t.position()
            eingefroren[0] = True
            p = t.position()
            uhr.vorruecken(1.0)
            self.assertEqual(t.position(), p)
            self.assertEqual(t.modus, "freeze")


class AppStateLebenszyklusTest(unittest.TestCase):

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
        self.addCleanup(self.state.vj_beenden)

    def test_patch_show_wechsel_beenden(self):
        from src.core.show.show_file import reset_show
        fid = BP.bildschirm_patchen(self.state, 2, 2, engine=self.eng)
        a = self.state.vj_ausgabe
        self.assertIsNotNone(a)
        r = a.renderer(fid)
        self.assertIsNotNone(r)
        self.assertEqual((r.plan.zeilen, r.plan.spalten, r.plan.universum), (2, 2, 32))
        a.starten()
        self.assertTrue(_warte(lambda: r.letztes() is not None))
        gen = a.generation
        reset_show()
        self.assertEqual(a.generation, gen + 1)
        self.assertIsNone(a.renderer(fid), "Patch leer -> Renderer weg")
        self.assertFalse(r.laeuft(), "Thread des alten Bildschirms gejoint")
        fid2 = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng)
        r2 = a.renderer(fid2)
        self.assertTrue(_warte(r2.laeuft), "Ausgabe aktiv -> neuer Renderer laeuft")
        self.assertEqual(r2.generation, a.generation)
        self.assertTrue(self.state.vj_beenden(timeout=2.0))
        self.assertFalse(a.threads_laufen())
        self.assertNotIn(a._blackout_gemeldet,
                         self.state.output_manager._blackout_callbacks)

    def test_ohne_bildschirm_keine_ausgabe(self):
        from src.core.database.models import PatchedFixture
        self.state.vj_ausgabe = None
        self.state.add_fixture(PatchedFixture(
            fid=60, label="PAR", fixture_profile_id=0, mode_name="x", universe=3,
            address=1, channel_count=4, fixture_type="par"), undoable=False)
        self.assertIsNone(self.state.vj_ausgabe)
        self.assertTrue(self.state.vj_beenden())


if __name__ == "__main__":
    unittest.main()
