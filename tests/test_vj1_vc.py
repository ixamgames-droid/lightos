"""VJ-1f: VC-Aktion „Bildschirm schwarz“ plus die offenen Reste der Pruefung.

* Taste ``BildschirmSchwarz``: einrastend (Latch) oder nur gehalten (Flash),
  alle Bildschirme oder einer; eigener Halter je Taste (Loslassen nimmt nur
  das eigene Schwarz zurueck). Speichern/Laden (Rundreise, Alt-Layout),
  Eigenschaftsdialog, Tastenkuerzel „alle schwarz“. DMX bleibt unberuehrt.
* FunctionToggle auf eine Szene „Tunnel“ legt den Inhaltswert in den
  Bereich von „Tunnel“; Tap auf den Tempo-Bus verschiebt den Takt.
* Rest (c): Spektrum/Pegel vom BeatDetector am Renderer — ohne Musik
  taktgetrieben.
* Rest (d): Ziel-Blackout (VCB-11) auch im Rohpuffer-Rueckfall.
* Rest (a): Sperre waehrend eines CDX-22-Fensters erst nach dem Nullen
  aufheben.
* Rest (b): DDP-Strom mit Bildschirm-Teil -> dieser Teil traegt Nullen.

Gegenprobe (ohne Fix rot): ohne den Enum-Wert faellt die Aktion beim Laden
auf „Toggle“ zurueck (Rundreise); ohne ``audio`` am Renderer, ohne
``ziel_blackout_nullen``, ohne den Nachlauf der Sperre und ohne das Nullen
des DDP-Teils schlagen die Rest-Tests fehl.
"""
from __future__ import annotations

import json
import os
import unittest
from types import MethodType, SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np                                                   # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent                  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog                  # noqa: E402

from _fixture_quelle import frische_library                          # noqa: E402
from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.core.vj import katalog                                      # noqa: E402
from src.ui.virtualconsole.vc_button import ButtonAction, VCButton   # noqa: E402

_APP = QApplication.instance() or QApplication([])

BU = 32          # Bildschirm-Universum
LAMPE = 1


class _Basis(unittest.TestCase):

    def setUp(self):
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

    def _patchen(self, universum=BU):
        return BP.bildschirm_patchen(self.state, 2, 2, universum=universum,
                                     engine=self.eng)

    def _taste(self, modus="latch", fids=()):
        b = VCButton("Schwarz")
        b.action = ButtonAction.BILDSCHIRM_SCHWARZ
        b.bildschirm_modus = modus
        b.bildschirm_fids = list(fids)
        self.addCleanup(lambda: self.state.vj_schwarz_halten(id(b), False))
        return b

    def _schwarz(self, fid) -> bool:
        return self.state.vj_ausgabe.ist_schwarz(fid)


# ── Taste ────────────────────────────────────────────────────────────────────

class TasteTest(_Basis):

    def test_latch_rastet_ein_und_aus(self):
        fid = self._patchen()
        b = self._taste("latch")
        b._trigger(True)
        b._trigger(False)
        self.assertTrue(self._schwarz(fid), "Latch bleibt nach dem Loslassen")
        self.assertTrue(b._aktionszustand())
        b._trigger(True)
        b._trigger(False)
        self.assertFalse(self._schwarz(fid))
        self.assertFalse(b._aktionszustand())

    def test_flash_nur_gehalten(self):
        fid = self._patchen()
        b = self._taste("flash")
        b._trigger(True)
        self.assertTrue(self._schwarz(fid))
        b._trigger(False)
        self.assertFalse(self._schwarz(fid))

    def test_je_bildschirm(self):
        a = self._patchen(universum=BU)
        z = self._patchen(universum=BU - 1)
        b = self._taste("latch", fids=[a])
        b._trigger(True)
        self.assertTrue(self._schwarz(a))
        self.assertFalse(self._schwarz(z), "anderer Bildschirm laeuft weiter")

    def test_zwei_halter_flash_loest_latch_nicht(self):
        fid = self._patchen()
        latch, flash = self._taste("latch"), self._taste("flash")
        latch._trigger(True)
        flash._trigger(True)
        flash._trigger(False)
        self.assertTrue(self._schwarz(fid), "Loslassen nimmt nur das eigene zurueck")

    def test_dmx_und_lampen_unberuehrt(self):
        self._patchen()
        om = self.state.output_manager
        b = self._taste("latch")
        b._trigger(True)
        self.assertFalse(om._blackout_wirksam())
        self.assertFalse(om.target_blackout_slots())

    def test_geloeschte_taste_gibt_frei(self):
        fid = self._patchen()
        b = VCButton("Schwarz")
        b.action = ButtonAction.BILDSCHIRM_SCHWARZ
        b._trigger(True)
        self.assertTrue(self._schwarz(fid))
        b.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertFalse(self._schwarz(fid))

    def test_show_wechsel_loest(self):
        fid = self._patchen()
        b = self._taste("latch")
        b._trigger(True)
        self.state.vj_show_wechsel()
        self.assertFalse(self.state.vj_ausgabe.haelt_schwarz(id(b)))
        self.assertFalse(self.state.vj_ausgabe._gehalten(fid))

    def test_vor_dem_ersten_bildschirm_gedrueckt(self):
        self.state.vj_beenden()
        self.state.vj_ausgabe = None
        b = self._taste("latch")
        b._trigger(True)
        fid = self._patchen()
        self.assertTrue(self._schwarz(fid))


class LayoutTest(_Basis):

    def test_rundreise(self):
        b = self._taste("flash", fids=[7])
        b2 = VCButton("x")
        b2.apply_dict(json.loads(json.dumps(b.to_dict())))
        self.assertEqual(b2.action, ButtonAction.BILDSCHIRM_SCHWARZ)
        self.assertEqual((b2.bildschirm_fids, b2.bildschirm_modus), ([7], "flash"))

    def test_andere_tasten_bleiben_byte_gleich(self):
        b = VCButton("x")
        b.action = ButtonAction.BLACKOUT
        d = b.to_dict()
        self.assertNotIn("bildschirm_fids", d)
        self.assertNotIn("bildschirm_modus", d)

    def test_alt_und_kaputte_felder(self):
        b = VCButton("x")
        b.apply_dict({"action": "BildschirmSchwarz"})
        self.assertEqual((b.bildschirm_fids, b.bildschirm_modus), ([], "latch"))
        b.apply_dict({"action": "BildschirmSchwarz", "bildschirm_fids": ["a", 3, 3],
                      "bildschirm_modus": "irgendwas"})
        self.assertEqual((b.bildschirm_fids, b.bildschirm_modus), ([3], "latch"))
        b.apply_dict({"action": "BildschirmSchwarz", "bildschirm_fids": "kaputt"})
        self.assertEqual(b.bildschirm_fids, [])


class DialogTest(_Basis):

    def test_dialog_setzt_ziel_und_modus(self):
        fid = self._patchen()
        b = VCButton("x")
        dlg = QDialog()
        self.addCleanup(dlg.deleteLater)
        S = b._build_settings(dlg, live=False)
        act = S["action_combo"]
        act.setCurrentIndex(act.findData(ButtonAction.BILDSCHIRM_SCHWARZ.value))
        sichtbar = {}
        S["update_visibility"](lambda w, an: sichtbar.__setitem__(w, an))
        self.assertTrue(sichtbar[S["bs_ziel_combo"]])
        self.assertTrue(sichtbar[S["bs_modus_combo"]])
        self.assertFalse(sichtbar[S["popup_combo"]])
        ziel = S["bs_ziel_combo"]
        self.assertGreaterEqual(ziel.findData(fid), 0, "gepatchter Bildschirm waehlbar")
        # Pruefung: die Auswahl nennt das Geraet bei seiner Beschriftung.
        fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        self.assertIn(fx.label, ziel.itemText(ziel.findData(fid)))
        ziel.setCurrentIndex(ziel.findData(fid))
        modus = S["bs_modus_combo"]
        modus.setCurrentIndex(modus.findData("flash"))
        S["apply"]()
        self.assertEqual(b.action, ButtonAction.BILDSCHIRM_SCHWARZ)
        self.assertEqual((b.bildschirm_fids, b.bildschirm_modus), ([fid], "flash"))
        # Wechsel weg: Felder fallen weg (nichts Unsichtbares in der Show).
        act.setCurrentIndex(act.findData(ButtonAction.BLACKOUT.value))
        S["blackout_entscheid"]["global_ok"] = True
        S["apply"]()
        self.assertEqual((b.bildschirm_fids, b.bildschirm_modus), ([], "latch"))

    def test_umstellen_gibt_gehaltenes_schwarz_frei(self):
        fid = self._patchen()
        b = self._taste("latch")
        b._trigger(True)
        dlg = QDialog()
        self.addCleanup(dlg.deleteLater)
        S = b._build_settings(dlg, live=False)
        S["apply"]()
        self.assertFalse(self._schwarz(fid))


class KuerzelTest(_Basis):

    def test_kuerzel_schaltet_alle(self):
        from src.ui import main_window as MW
        self.assertEqual(MW.VJ_SCHWARZ_KUERZEL, "Ctrl+Shift+B")
        fid = self._patchen()
        fake = SimpleNamespace(_state=self.state, _act_vj_schwarz=None,
                               statusBar=lambda: SimpleNamespace(
                                   showMessage=lambda *a: None))
        fake._vj_schwarz_anzeige = MethodType(MW.MainWindow._vj_schwarz_anzeige, fake)
        self.addCleanup(lambda: self.state.vj_schwarz_halten(MW.VJ_SCHWARZ_SLOT, False))
        self.assertTrue(MW.MainWindow.vj_schwarz_umschalten(fake))
        self.assertTrue(self._schwarz(fid))
        self.assertFalse(MW.MainWindow.vj_schwarz_umschalten(fake))
        self.assertFalse(self._schwarz(fid))


# ── Szene „Tunnel“ und Tap ─────────────────────────────────────────────────

class FunktionUndTaktTest(_Basis):

    def test_function_toggle_szene_tunnel(self):
        from src.core.app_state import get_channels_for_patched
        from src.core.engine.scene import Scene
        fid = self._patchen()
        fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        chans = {c.attribute: c.channel_number for c in get_channels_for_patched(fx)}
        tunnel = katalog.nach_schluessel("tunnel")
        lo, hi = katalog.dmx_bereich(tunnel.id)
        sc = Scene("Tunnel")
        sc.set_value(fid, chans["vj_inhalt"], lo + 2)
        sc.set_value(fid, chans["intensity"], 255)
        fm = self.state.function_manager
        fm.add(sc)
        self.addCleanup(lambda: fm.remove(sc.id))
        self.addCleanup(lambda: fm.stop(sc.id))
        b = VCButton("Tunnel")
        b.action = ButtonAction.FUNCTION_TOGGLE
        b.function_id = sc.id
        b._trigger(True)
        b._trigger(False)
        self.assertTrue(fm.is_running(sc.id))
        self.state._render_frame(0.02)
        wert = self.state.universes[fx.universe].get_all()[
            int(fx.address) + chans["vj_inhalt"] - 2]
        self.assertTrue(lo <= wert <= hi, (wert, lo, hi))
        self.assertEqual(katalog.id_aus_dmx(wert), tunnel.id)

    def test_tap_verschiebt_den_takt(self):
        from src.core.engine import show_zeit, tap_uhr
        from src.core.engine.tempo_bus import (get_tempo_bus_manager,
                                               reset_tempo_bus_manager)
        from src.core.vj.takt import Takt
        reset_tempo_bus_manager()
        self.addCleanup(reset_tempo_bus_manager)
        bus = get_tempo_bus_manager().get("default")
        bus.source = "manual"
        bus.set_bpm(120.0)
        jetzt = {"t": 100.0}
        orig = tap_uhr.jetzt
        tap_uhr.jetzt = lambda: jetzt["t"]
        self.addCleanup(lambda: setattr(tap_uhr, "jetzt", orig))
        b = VCButton("Tap")
        b.action = ButtonAction.TAP_BUS
        with show_zeit.manuelle_uhr(0.0) as uhr:
            takt = Takt(ist_eingefroren=lambda: False)
            for _ in range(20):
                uhr.vorruecken(1 / 44)
                bus.advance_frame(1 / 44)
                takt.position()
            self.assertAlmostEqual(takt.bpm, 120.0, delta=0.5)
            for _ in range(5):                           # 4 Abstaende a 0,4 s
                b._trigger(True)
                b._trigger(False)
                jetzt["t"] += 0.4
            self.assertAlmostEqual(bus.bpm, 150.0, delta=0.5)
            vorher = takt.position()
            for _ in range(44):
                uhr.vorruecken(1 / 44)
                bus.advance_frame(1 / 44)
                takt.position()
            self.assertAlmostEqual(takt.bpm, 150.0, delta=0.5)
            self.assertAlmostEqual(takt.position() - vorher, 2.5, delta=0.1)


# ── Rest (c): Spektrum vom BeatDetector ───────────────────────────────────

class SpektrumTest(unittest.TestCase):

    def _plan(self):
        from src.core.vj.kanaele import plan_fuer
        fx = SimpleNamespace(fid=1, universe=BU, address=1, mode_name="1x1",
                             channel_count=None, bildschirm_angaben="",
                             fixture_type=BP.TYP)
        return plan_fuer(fx, channels=[])

    def _frame(self, plan):
        werte = {"intensity": 255, "intensity#1": 255, "vj_inhalt":
                 katalog.dmx_bereich(katalog.nach_schluessel("spektrum").id)[0],
                 "color_r": 255, "color_g": 255, "color_b": 255,
                 "color_r#1": 255, "color_g#1": 255, "color_b#1": 255}
        buf = bytearray(512)
        for k, i in plan.layout:
            if k in werte:
                buf[plan.lo + i] = werte[k]
        return bytes(buf)

    def _renderer(self, audio):
        from src.core.vj.renderer import Renderer
        plan = self._plan()
        frame = self._frame(plan)
        takt = SimpleNamespace(position=lambda: 0.0, modus="bus")
        return Renderer(plan, lambda _p: (frame, False, 1.0), takt=takt,
                        uhr=lambda: 0.0, audio=audio)

    def test_musik_treibt_die_balken(self):
        voll = self._renderer(lambda: (np.ones(8, np.float32), 0.8)).bild_rechnen()
        leer = self._renderer(lambda: (np.zeros(8, np.float32), 0.8)).bild_rechnen()
        self.assertGreater(int(voll.pixel[1].sum()), 0, "volle Baender bis oben")
        self.assertEqual(int(leer.pixel[: leer.pixel.shape[0] // 2].sum()), 0,
                         "leere Baender: oben dunkel")

    def test_ohne_audio_taktgetrieben(self):
        ohne = self._renderer(lambda: (None, 0.0)).bild_rechnen()
        self.assertGreater(int(ohne.pixel.sum()), 0)

    def test_detektor_quelle(self):
        from src.core.audio import beat_detector as BD
        from src.core.vj import ausgabe as A
        alt = BD._detector
        self.addCleanup(lambda: setattr(BD, "_detector", alt))
        BD._detector = None
        self.assertEqual(A.audio_vom_detektor(), (None, 0.0))
        self.assertIsNone(BD._detector, "nie einen Detektor anlegen")

        class _Det:
            pegel = 0.0

            def get_volume_level(self):
                return self.pegel

            def get_spectrum(self):
                return np.linspace(0.1, 1.0, 8)

        d = BD._detector = _Det()
        self.assertIsNone(A.audio_vom_detektor()[0], "Stille -> taktgetrieben")
        d.pegel = 0.7
        spek, pegel = A.audio_vom_detektor()
        self.assertEqual(len(spek), 8)
        self.assertAlmostEqual(pegel, 0.7)

    def test_ausgabe_reicht_audio_an_den_renderer(self):
        from src.core.vj.ausgabe import VjAusgabe
        aufrufe = []
        aus = VjAusgabe(om=None, universen={}, takt=SimpleNamespace(
            position=lambda: 0.0, modus="bus"),
            audio=lambda: aufrufe.append(1) or (None, 0.0))
        aus.aktualisieren((), plaene={1: self._plan()})
        aus.renderer(1).bild_rechnen()
        self.assertTrue(aufrufe)


# ── Rest (d): Ziel-Blackout im Rohpuffer ──────────────────────────────────

class ZielBlackoutRohTest(unittest.TestCase):

    def test_rohpuffer_nullt_die_ziel_adressen(self):
        from src.core.vj.ausgabe import VjAusgabe
        om = SimpleNamespace(get_display_frame=lambda u: None, grand_master=1.0,
                             _blackout_wirksam=lambda: False,
                             _ziel_blackout_union={BU: frozenset({1, 3})})
        uni = SimpleNamespace(get_all=lambda: bytes([200] * 512))
        aus = VjAusgabe(om=om, universen={BU: uni},
                        takt=SimpleNamespace(position=lambda: 0.0, modus="bus"))
        frame, schwarz, gm = aus.quelle(SimpleNamespace(universum=BU, fid=1))
        self.assertEqual((frame[0], frame[1], frame[2]), (0, 200, 0))
        self.assertFalse(schwarz)

    def test_display_frame_bleibt_wie_er_ist(self):
        from src.core.vj.ausgabe import VjAusgabe
        fertig = bytes([9] * 512)
        om = SimpleNamespace(get_display_frame=lambda u: fertig, grand_master=1.0,
                             _blackout_wirksam=lambda: False,
                             _ziel_blackout_union={BU: frozenset({1})})
        aus = VjAusgabe(om=om, universen={},
                        takt=SimpleNamespace(position=lambda: 0.0, modus="bus"))
        frame, _s, _g = aus.quelle(SimpleNamespace(universum=BU, fid=1))
        self.assertIs(frame, fertig, "Display-Frame hat den Ziel-Blackout schon")


# ── Rest (a): Sperre im CDX-22-Fenster ────────────────────────────────────

class SperreNachlaufTest(_Basis):

    def test_sperre_faellt_erst_nach_dem_nullen(self):
        om = self.state.output_manager
        fid = self._patchen()
        fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        self.state.programmer.setdefault(fid, {}).update(
            {"intensity": 200, "intensity#1": 200})
        self.state._render_frame(0.02)
        adr = int(fx.address)
        self.assertEqual(self.state.universes[BU].get_all()[adr - 1], 200)
        gesehen = []
        orig = om.setze_bildschirm_universen

        def spion(universen):
            universen = set(universen or ())
            if BU not in universen:
                gesehen.append(self.state.universes[BU].get_all()[adr - 1])
            return orig(universen)

        om.setze_bildschirm_universen = spion
        self.addCleanup(lambda: delattr(om, "setze_bildschirm_universen"))
        with self.state.deferred_unpatched_release():
            self.state.remove_fixture(fid)
            self.assertIn(BU, om.bildschirm_universen(),
                          "im Fenster: alte Werte stehen noch -> gesperrt")
        self.assertNotIn(BU, om.bildschirm_universen())
        self.assertTrue(gesehen)
        self.assertEqual(gesehen, [0] * len(gesehen),
                         "Sperre faellt erst, wenn die Adresse genullt ist")

    def test_ohne_fenster_wie_bisher(self):
        om = self.state.output_manager
        fid = self._patchen()
        self.state.remove_fixture(fid)
        self.assertNotIn(BU, om.bildschirm_universen())
        self.assertFalse(getattr(self.state, "_vj_sperre_nachlauf", set()))


# ── Rest (b): DDP-Strom mit Bildschirm-Teil ───────────────────────────────

class _Strom:
    def __init__(self, target_ip, port=None):
        self.target_ip = target_ip
        self._nutzer = 0
        self._teile: list = []
        self.puffer = bytearray()
        self.gesendet = 0

    def setze(self, offset, daten):
        ende = offset + len(daten)
        if len(self.puffer) < ende:
            self.puffer.extend(bytes(ende - len(self.puffer)))
        self.puffer[offset:ende] = daten

    def senden(self):
        self.gesendet += 1
        return 1

    def close(self):
        pass


class DdpTeilTest(unittest.TestCase):

    def setUp(self):
        from src.core.dmx import output_manager as om_mod
        alt = om_mod.DDPStrom
        om_mod.DDPStrom = _Strom
        self.addCleanup(lambda: setattr(om_mod, "DDPStrom", alt))

    def _manager(self):
        from src.core.dmx.output_manager import OutputManager
        om = OutputManager()
        for u, w in ((LAMPE, 100), (BU, 200)):
            om.add_universe(u)
            for a in range(1, 513):
                om.universes[u].set_channel(a, w)
        om.add_ddp(LAMPE, "192.0.2.50", offset=0)
        om.add_ddp(BU, "192.0.2.50", offset=512)
        return om

    def test_bildschirm_teil_traegt_nullen(self):
        om = self._manager()
        strom = om._ddp_tabelle()[LAMPE].strom
        self.assertIs(strom, om._ddp_tabelle()[BU].strom, "Vorbedingung: ein Strom")
        om._send_all()                           # noch ohne Sperre: Altinhalt
        self.assertEqual(strom.puffer[512], 200)
        om.setze_bildschirm_universen({BU})
        om._send_all()
        self.assertEqual(bytes(strom.puffer[512:1024]), bytes(512),
                         "Bildschirm-Teil genullt")
        self.assertEqual(strom.puffer[0], 100, "Lampen-Teil laeuft weiter")
        self.assertGreaterEqual(strom.gesendet, 2)

    def test_strom_nur_aus_bildschirm_sendet_nichts(self):
        from src.core.dmx.output_manager import OutputManager
        om = OutputManager()
        om.add_universe(BU)
        om.add_ddp(BU, "192.0.2.51", offset=0)
        strom = om._ddp_tabelle()[BU].strom
        om.setze_bildschirm_universen({BU})
        om._send_all()
        self.assertEqual((len(strom.puffer), strom.gesendet), (0, 0))


if __name__ == "__main__":
    unittest.main()
