"""VJ-7: Live-Raster („Visual Deck“) und Programmer-Reiter „Bildschirm“.

Geprueft (Erledigt-Kriterium aus Backlog VJ-7):

* **Jeder Klick erzeugt nur Programmer-Werte** — Kachel, Spaltenstart,
  Master, Bereichs-Dimmer, Weiss/Stotter (halten), Gate: kein Universum wird
  ausserhalb des Programmer-Flushs/Render-Takts beschrieben; „⚡ Jetzt“ und
  „Schwarz“ schreiben gar nichts.
* **Countdown/Fang mit manueller Uhr** — der Tipp startet auf der naechsten
  Eins, die Kachel zeigt bis dahin den Ring (Rest in Beats).
* **Spaltenstart**, Toggle, Gate, gesperrtes Overlay bleibt.
* **⚡ Jetzt** — der wartende Wechsel geschieht sofort; Blackout bleibt schwarz.
* **Look → Cue** ergibt eine abspielbare Cue (GO schaltet den Clip).
* **44-px-Ziele** im Touch-Modus, Programmer-Reiter nur mit Bildschirm.
* **Abbau ohne Warnungen** — Ereignis-Overrides tragen ``@abbau_still``.

Alles in einer frischen Test-Bibliothek und der Wegwerf-Show-DB.
"""
from __future__ import annotations

import inspect
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from _fixture_quelle import frische_library                           # noqa: E402

from src.core.vj import bildschirm_profil as BP                       # noqa: E402
from src.core.vj import clipbank                                      # noqa: E402
from src.core.vj import katalog as K                                  # noqa: E402
from src.core.vj import live as L                                     # noqa: E402
from src.core.vj.clip import einfacher_clip                           # noqa: E402
from src.core.vj.takt import Takt                                     # noqa: E402

VOLL = K.dmx_bereich(K.nach_schluessel("vollfarbe").id)[0]


def _farbclip(farbe, spur="clip", trigger="normal", gesperrt=False):
    c = einfacher_clip("vollfarbe", laenge_beats=16.0)
    c.ebenen[0].bloecke[0].param["farben"] = [farbe]
    c.spur, c.trigger, c.gesperrt = spur, trigger, gesperrt
    return c


class _Bus:
    """Tempo-Bus-Attrappe: 120 BPM, kein Vorschub -> ``Takt`` laeuft frei."""
    bpm = 120.0

    def letzter_vorschub(self):
        return None

    def position(self):
        return 0.0


class _Basis(unittest.TestCase):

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
        alt = list(self.state.cue_stacks)
        self.addCleanup(lambda: self.state.cue_stacks.__setitem__(slice(None), alt))
        self.fid = BP.bildschirm_patchen(self.state, 2, 2, engine=self.eng, clip=True)
        self.fx = next(f for f in self.state.get_patched_fixtures() if f.fid == self.fid)
        self.st = L.LiveSteuerung(self.state)

    def _clip(self, daten, name, platz):
        from src.core.engine.vj_clip import VjClip
        c = VjClip(name, daten=daten)
        self.state.function_manager.add(c)
        clipbank.belegen(self.state, c.id, platz)
        clipbank.melden(self.state)
        return c

    def _bank_fuellen(self):
        self._clip(_farbclip([255, 0, 0]), "Rot", 1)
        self._clip(_farbclip([0, 255, 0]), "Gruen", 2)
        self._clip(_farbclip([0, 0, 255], trigger="toggle"), "Blau", 3)
        self._clip(_farbclip([255, 255, 0], spur="overlay"), "Gelb drueber", 10)
        self._clip(_farbclip([255, 255, 255], spur="overlay", trigger="gate"),
                   "Blitz", 11)
        self._clip(_farbclip([0, 255, 255], spur="overlay", gesperrt=True), "Logo", 12)
        return L.deck_aus_bank(self.st.bank())

    def _frame(self):
        self.state._render_frame(0.02)
        self.state.output_manager._display_frame.pop(self.fx.universe, None)
        return self.state.universes[self.fx.universe].get_all()

    def _adr(self, schluessel):
        from src.core.app_state import channel_occurrence_keys, get_channels_for_patched
        for ch, k in channel_occurrence_keys(get_channels_for_patched(self.fx)):
            if k == schluessel:
                return self.fx.address + ch.channel_number - 1
        raise AssertionError(f"kein Kanal {schluessel}")

    def _kanal(self, schluessel):
        return self._frame()[self._adr(schluessel) - 1]

    def _alle(self):
        return [(self.fid, k) for k in range(4)]


class _Waechter:
    """Zaehlt Schreibzugriffe auf Universen AUSSERHALB von Programmer-Flush
    und Render-Takt — die muessen 0 bleiben."""

    ERLAUBT = ("_flush_programmer_to_dmx", "_render_frame")

    def __init__(self, test):
        from src.core.dmx.universe import Universe
        self.fremd = []
        self.prog = 0
        for name in ("set_channel", "set_range", "clear"):
            orig = getattr(Universe, name)
            test.addCleanup(setattr, Universe, name, orig)
            setattr(Universe, name, self._huelle(orig))
        orig_set = test.state.set_programmer_value

        def zaehlen(*a, **kw):
            self.prog += 1
            return orig_set(*a, **kw)
        p = mock.patch.object(test.state, "set_programmer_value", side_effect=zaehlen)
        p.start()
        test.addCleanup(p.stop)

    def _huelle(self, orig):
        waechter = self

        def huelle(uni, *a, **kw):
            namen = {f.function for f in inspect.stack()[1:12]}
            if not namen & set(waechter.ERLAUBT):
                waechter.fremd.append((orig.__name__, sorted(namen)[:4]))
            return orig(uni, *a, **kw)
        return huelle


class NurProgrammerTest(_Basis):

    def test_jeder_klick_nur_programmer_werte(self):
        from PySide6.QtWidgets import QApplication
        from src.ui.vj.live_deck import LiveDeckView
        QApplication.instance() or QApplication([])
        deck = self._bank_fuellen()
        w = _Waechter(self)
        v = LiveDeckView(self.state)
        self.addCleanup(v.deleteLater)
        v.neu_aufbauen()
        kachel = next(k for k in v._kacheln if k.kachel and k.kachel.platz == 2)
        kachel.click()
        v.spalte_starten(0)
        v._master.setValue(200)
        v._dimmer.setValue(180)
        v._weiss.pressed.emit()
        v._weiss.released.emit()
        v._stotter.pressed.emit()
        v._stotter.released.emit()
        gate = next(k for k in v._kacheln if k.kachel and k.kachel.platz == 11)
        gate.pressed.emit()
        gate.released.emit()
        vorher = w.prog
        v._jetzt.click()
        v._schwarz.setChecked(True)
        v._schwarz.setChecked(False)
        self.assertEqual(w.prog, vorher, "⚡ Jetzt / Schwarz schreiben keine Werte")
        self.assertGreater(w.prog, 10)
        self.assertEqual(w.fremd, [], "Universum ausserhalb des Programmers beschrieben")
        self.assertEqual(self.state.get_programmer_value(self.fid, "vj_clip", head=0), 1)
        self.assertEqual(self.state.get_programmer_value(self.fid, "intensity"), 200)
        self.assertEqual(self.st.dimmer(self.fid, 0), 180)
        self.assertEqual(self._kanal("vj_clip"), 1)
        self.assertEqual(deck.clip[:3], [1, 2, 3])

    def test_bereichs_dimmer_zieht_den_master_nicht(self):
        self.st.dimmer_setzen([(self.fid, 1)], 255)
        self.assertEqual(self.st.master(self.fid), 0, "Master startet bei 0 und bleibt")
        self.assertEqual(self._kanal("intensity"), 0)
        self.assertEqual(self._kanal("intensity#1"), 0)
        self.assertEqual(self._kanal("intensity#2"), 255, "Bereich k=1")
        self.assertEqual(self._kanal("intensity#3"), 0)

    def test_weiss_halten_und_zurueck(self):
        self._bank_fuellen()
        self.st.starten(L.Kachel(2, "Gruen"), self._alle())
        self.state.set_programmer_value(self.fid, "color_r", 10, head=0)
        self.st.weiss([(self.fid, 0)], True)
        self.assertEqual(self.st.wert(self.fid, "vj_clip", 0), 0)
        self.assertEqual(self.st.wert(self.fid, "color_r", 0), 255)
        self.assertEqual(self.st.dimmer(self.fid, 0), 255)
        self.assertEqual(self.st.master(self.fid), 0, "Weiss zieht den Master nicht")
        self.st.weiss([(self.fid, 0)], False)
        self.assertEqual(self.st.wert(self.fid, "vj_clip", 0), 2)
        self.assertEqual(self.st.wert(self.fid, "color_r", 0), 10)
        self.assertIsNone(self.st.wert(self.fid, "vj_inhalt", 0))
        self.assertEqual(self.st.dimmer(self.fid, 0), 0)

    def test_stotter_strobe_im_achtel(self):
        from src.core.vj.bild import strobe_hz
        self.st.stotter([(self.fid, 0)], True, bpm=120)
        self.assertAlmostEqual(strobe_hz(self.st.wert(self.fid, "strobe", 0)), 4.0, delta=0.1)
        self.st.stotter([(self.fid, 0)], False)
        self.assertIsNone(self.st.wert(self.fid, "strobe", 0))


class FangTest(_Basis):

    def _uhr_lauf(self, fn):
        from src.core.engine.show_zeit import manuelle_uhr
        with manuelle_uhr(50.0) as uhr:
            r = self.state.vj_ausgabe.renderer(self.fid)
            r.takt = Takt(bus=_Bus())
            r.takt.position()                         # Beat 0 bei t = 50 s

            def bei(beat):
                uhr.vorruecken(50.0 + beat * 0.5 - uhr())
                self._frame()
                return r.bild_rechnen()
            fn(r, bei)

    def test_tipp_wartet_auf_die_eins_mit_countdown(self):
        self._bank_fuellen()
        self.state.set_programmer_value(self.fid, "intensity", 255)
        self.st.dimmer_setzen(self._alle(), 255)

        def lauf(r, bei):
            bei(0.01)
            bei(1.0)
            self.st.starten(L.Kachel(1, "Rot"), [(self.fid, 0)])
            z = self.st.zustand(self.fid, 0)
            self.assertEqual((z["wartet"], z["anteil"]), (1, 1.0), "vor dem Renderer: Ring voll")
            bei(1.0)
            z = self.st.zustand(self.fid, 0)
            self.assertEqual(z["aktiv"], 0)
            self.assertEqual(z["wartet"], 1)
            self.assertAlmostEqual(z["rest"], 3.0, places=3)
            self.assertAlmostEqual(z["anteil"], 0.75, places=3)
            bei(3.0)
            self.assertAlmostEqual(self.st.zustand(self.fid, 0)["rest"], 1.0, places=3)
            bei(4.0)
            z = self.st.zustand(self.fid, 0)
            self.assertEqual((z["aktiv"], z["wartet"]), (1, None), "auf der Eins")
        self._uhr_lauf(lauf)

    def test_jetzt_schaltet_sofort_blackout_bleibt_schwarz(self):
        self._bank_fuellen()
        self.state.set_programmer_value(self.fid, "intensity", 255)
        self.st.dimmer_setzen(self._alle(), 255)

        def lauf(r, bei):
            bei(0.01)
            self.st.starten(L.Kachel(2, "Gruen"), [(self.fid, 0)])
            bei(1.0)
            self.assertEqual(self.st.zustand(self.fid, 0)["wartet"], 2)
            self.assertEqual(self.st.jetzt([self.fid]), 1)
            bei(1.01)
            z = self.st.zustand(self.fid, 0)
            self.assertEqual((z["aktiv"], z["wartet"]), (2, None), "sofort")
            # Blackout schlaegt ⚡ Jetzt
            self.state.output_manager.set_blackout(True)
            self.addCleanup(self.state.output_manager.set_blackout, False)
            self.st.starten(L.Kachel(1, "Rot"), [(self.fid, 0)])
            self.st.jetzt()
            b = bei(1.02)
            self.assertFalse(b.pixel.any(), "Blackout bleibt schwarz")
        self._uhr_lauf(lauf)

    def test_ohne_jetzt_rot(self):
        """Gegenprobe: ohne ⚡ Jetzt wartet derselbe Wechsel."""
        self._bank_fuellen()

        def lauf(r, bei):
            bei(0.01)
            self.st.starten(L.Kachel(2, "Gruen"), [(self.fid, 0)])
            bei(1.0)
            bei(1.01)
            self.assertEqual(self.st.zustand(self.fid, 0)["aktiv"], 0)
        self._uhr_lauf(lauf)


class RasterTest(_Basis):

    def test_spaltenstart_overlay_und_dauer(self):
        deck = self._bank_fuellen()
        self.assertEqual(deck.overlay[:3], [10, 11, 12])
        ziele = self._alle()
        # Spalte 3: Clip Blau + Overlay Logo (gesperrt)
        self.st.spalte_starten(deck, 2, ziele)
        for k in range(4):
            self.assertEqual(self.st.wert(self.fid, "vj_clip", k), 3)
            self.assertEqual(self.st.wert(self.fid, "vj_overlay", k), 12)
        # Spalte 1: Overlay 10 — das gesperrte Logo bleibt
        self.st.spalte_starten(deck, 0, ziele)
        self.assertEqual(self.st.wert(self.fid, "vj_clip", 0), 1)
        self.assertEqual(self.st.wert(self.fid, "vj_overlay", 0), 12)
        # Spalte 2: Gate-Overlay startet nie mit der Spalte
        self.st.spalte_starten(deck, 1, ziele)
        self.assertEqual(self.st.wert(self.fid, "vj_clip", 0), 2)
        self.assertEqual(self.st.wert(self.fid, "vj_overlay", 0), 12)

    def test_toggle_und_gate(self):
        deck = self._bank_fuellen()
        blau = deck.kacheln[3]
        z = [(self.fid, 0), (self.fid, 1)]
        self.assertEqual(self.st.starten(blau, z), "start")
        self.assertEqual(self.st.starten(blau, z), "stopp")
        self.assertEqual(self.st.wert(self.fid, "vj_clip", 0), 0)
        rot = deck.kacheln[1]
        self.st.starten(rot, z)
        self.assertEqual(self.st.starten(rot, z), "start", "normal: nochmal = bleibt")
        self.assertEqual(self.st.wert(self.fid, "vj_clip", 0), 1)
        blitz = deck.kacheln[11]
        self.st.starten(deck.kacheln[10], z)
        self.st.gate(blitz, z, True)
        self.assertEqual(self.st.wert(self.fid, "vj_overlay", 1), 11)
        self.st.gate(blitz, z, False)
        self.assertEqual(self.st.wert(self.fid, "vj_overlay", 1), 10, "Gate: zurueck")

    def test_mehrere_bildschirme_einzeln_oder_gemeinsam(self):
        fid2 = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng, clip=True)
        self.assertEqual({f.fid for f in self.st.bildschirme()}, {self.fid, fid2})
        self.assertEqual(len(self.st.alle_ziele()), 5)
        self.assertEqual(self.st.alle_ziele({fid2}), [(fid2, 0)])

    def test_look_als_cue_ist_abspielbar(self):
        deck = self._bank_fuellen()
        stack, cue = self.st.look_als_cue(deck, 0, self._alle())
        self.assertIn(stack, self.state.cue_stacks)
        self.assertEqual(cue.values[self.fid]["vj_clip"], 1)
        self.assertEqual(cue.values[self.fid]["vj_overlay#3"], 10)
        self.assertEqual(self.state.programmer, {}, "Look → Cue schreibt nichts")
        ex = self.state.playback_engine.get_executor(1)
        self.addCleanup(ex.reset)
        ex.stack = stack
        stack.go()
        self.assertEqual(self._kanal("vj_clip"), 1)
        self.assertEqual(self._kanal("vj_clip#3"), 1)
        self.assertEqual(self._kanal("vj_overlay#2"), 10)
        _s, leer = self.st.look_als_cue(deck, 5, self._alle())
        self.assertIsNone(leer)

    def test_show_wechsel_schreibt_gehaltenes_nicht_zurueck(self):
        from PySide6.QtWidgets import QApplication
        from src.core.sync import SyncEvent, get_sync
        from src.ui.vj.live_deck import LiveDeckView
        QApplication.instance() or QApplication([])
        v = LiveDeckView(self.state)
        self.addCleanup(v.deleteLater)
        v.neu_aufbauen()
        v._weiss.pressed.emit()
        self.assertTrue(v.steuerung.haelt(f"weiss:{v._halter}"))
        get_sync().emit(SyncEvent.SHOW_LOADED, None)
        self.assertFalse(v.steuerung.haelt(f"weiss:{v._halter}"),
                         "alte Show: Vorwerte verworfen")
        self.state.clear_programmer()
        v._weiss.released.emit()
        self.assertEqual(self.state.programmer, {}, "nichts in die neue Show geschrieben")

    def test_fang_einstellen(self):
        self.st.fang_setzen([self.fid], "beat")
        self.assertEqual(self.st.fang(self.fid), "beat")
        self.assertEqual(self.state.vj_ausgabe.renderer(self.fid).plan.fang_beats, 1.0)


class OberflaecheTest(_Basis):

    def setUp(self):
        super().setUp()
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])

    def test_touch_44px_ziele(self):
        from PySide6.QtWidgets import QAbstractButton, QComboBox, QSlider
        from src.ui import touch_keyboard
        from src.ui.vj.live_deck import BildschirmReiter, LiveDeckView
        self._bank_fuellen()
        alt = touch_keyboard.is_touch_mode()
        touch_keyboard.setze_touch_modus(True)
        self.addCleanup(touch_keyboard.setze_touch_modus, alt)
        self.state.set_selected_fids([self.fid])
        for cls in (LiveDeckView, BildschirmReiter):
            v = cls(self.state)
            self.addCleanup(v.deleteLater)
            v.neu_aufbauen()
            ziele = v.findChildren(QAbstractButton) + v.findChildren(QComboBox) \
                + v.findChildren(QSlider)
            self.assertGreater(len(ziele), 8)
            for w in ziele:
                if w.inherits("QScrollBar"):
                    continue
                self.assertGreaterEqual(w.minimumHeight(), 44, f"{cls.__name__}: {w}")

    def test_party_modus_grosse_kacheln(self):
        from src.ui.vj.live_deck import KACHEL_PARTY, LiveDeckView
        self._bank_fuellen()
        v = LiveDeckView(self.state)
        self.addCleanup(v.deleteLater)
        v.neu_aufbauen()
        v._party_knopf.setChecked(True)
        clip = [k for k in v._kacheln if k.spur == "clip"]
        self.assertTrue(all(k.minimumWidth() >= KACHEL_PARTY.width() for k in clip))
        self.assertTrue(all(k.isHidden() for k in v._kacheln if k.spur == "overlay"))

    def test_kachel_zeigt_name_vorschau_und_ring(self):
        from src.ui.vj.live_deck import LiveDeckView
        self._bank_fuellen()
        v = LiveDeckView(self.state)
        self.addCleanup(v.deleteLater)
        v.resize(1200, 600)
        v.neu_aufbauen()
        k = next(x for x in v._kacheln if x.kachel and x.kachel.platz == 1)
        self.assertEqual(k.kachel.name, "Rot")
        self.assertIsNotNone(k.bild)
        self.assertEqual(k.bild.pixelColor(10, 10).red(), 255)
        k.click()
        v.anzeige_auffrischen()
        self.assertEqual(k.anteil, 1.0, "Countdown-Ring nach dem Tipp")
        self.assertFalse(v.grab().isNull())

    def test_programmer_reiter_nur_mit_bildschirm(self):
        from src.ui.views.programmer_view import ProgrammerView
        self._bank_fuellen()
        pv = ProgrammerView()
        self.addCleanup(pv.deleteLater)
        t = pv._main_tabs
        idx = t.indexOf(pv._bildschirm_page)
        self.state.set_selected_fids([])
        pv._rebuild_attr_editor() if hasattr(pv, "_rebuild_attr_editor") else None
        self.assertFalse(t.isTabVisible(idx))
        self.state.set_selected_fids([self.fid])
        self.app.processEvents()
        pv._rebuild_attr_editor()
        self.assertTrue(t.isTabVisible(idx))
        reiter = pv._bildschirm_page
        reiter.neu_aufbauen()
        self.assertEqual(reiter.fids(), [self.fid])
        rot = next(k for k in reiter._kacheln if k.kachel.platz == 1)
        rot.click()
        self.assertEqual(self.state.get_programmer_value(self.fid, "vj_clip", head=3), 1)

    def test_abbau_still_an_ereignis_overrides(self):
        from src.ui.vj import live_deck
        for cls in (live_deck._Basis, live_deck.LiveDeckView,
                    live_deck.BildschirmReiter, live_deck.KachelKnopf):
            for name, f in vars(cls).items():
                if name.endswith("Event") and name not in ("paintEvent", "showEvent"):
                    self.assertTrue(getattr(f, "__abbau_still__", False),
                                    f"{cls.__name__}.{name} ohne @abbau_still")

    def test_abbau_ohne_warnungen(self):
        import gc
        import warnings
        from src.ui import abbau
        from src.ui.vj.live_deck import LiveDeckView
        self._bank_fuellen()
        v = LiveDeckView(self.state)
        v.show()
        self.app.processEvents()
        v._weiss.pressed.emit()          # gehaltene Taste beim Schliessen
        vor = abbau.uebergangen
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            v.hide()
            v.deleteLater()
            self.app.processEvents()
            del v
            gc.collect()
            self.app.processEvents()
        self.assertEqual([str(x.message) for x in w], [])
        self.assertGreaterEqual(abbau.uebergangen, vor)
        self.assertIsNone(self.st.wert(self.fid, "vj_clip", 0),
                          "Verstecken laesst gehaltenes Weiss los")


class NachbesserungTest(_Basis):
    """Nachbesserung nach Pruefung: klemmende Tasten, Thread-Lesen,
    Dauer-Neubau ohne Ausgabe, Rueckgaengig fuer Look → Cue."""

    def _app(self):
        from PySide6.QtWidgets import QApplication
        return QApplication.instance() or QApplication([])

    def _strobe(self):
        return self.state.get_programmer_value(self.fid, "strobe", head=0)

    def test_stotter_unter_weiss_klemmt_nicht(self):
        self._bank_fuellen()
        z = [(self.fid, 0)]
        vor = self._strobe()
        self.st.stotter(z, True, 120)
        self.st.weiss(z, True)
        self.st.stotter(z, False)          # zuerst los: Weiss haelt noch
        self.assertEqual(self._strobe(), 0, "Weiss bleibt waehrenddessen ruhig")
        self.st.weiss(z, False)
        self.assertEqual(self._strobe(), vor, "Stotter-Strobe klemmt nicht")

    def test_gate_unter_weiss_klemmt_nicht(self):
        deck = self._bank_fuellen()
        z = [(self.fid, 0)]
        gate = deck.kacheln[11]
        self.st.gate(gate, z, True)
        self.st.weiss(z, True)
        self.st.gate(gate, z, False)
        self.st.weiss(z, False)
        self.assertIsNone(self.st.wert(self.fid, "vj_overlay", 0))

    def test_alles_loslassen_bei_ueberlappung(self):
        self._bank_fuellen()
        z = [(self.fid, 0)]
        vor = self._strobe()
        self.st.stotter(z, True, 120)
        self.st.weiss(z, True)
        self.st.alles_loslassen()
        self.assertEqual(self._strobe(), vor)
        self.assertFalse(self.st._gehalten)

    def test_zustand_zerrissenes_lesen_wirft_nicht(self):
        """Der Render-Thread setzt ``fang_bei`` zwischen zwei Lesungen auf
        None — die Anzeige darf veraltet sein, aber nie werfen."""
        self._bank_fuellen()
        comp = self.state.vj_ausgabe.renderer(self.fid)._compositor
        alt = comp._bereiche[0]

        class Spur:
            aktiv, ziel, start = 1, 2, 0.0
            n = 0

            @property
            def fang_bei(self):
                Spur.n += 1
                return 4.0 if Spur.n % 2 == 1 else None

        class Bereich:
            haupt = Spur()
            ueber = alt.ueber

        comp._bereiche[0] = Bereich()
        try:
            z = self.st.zustand(self.fid, 0, "clip")
        finally:
            comp._bereiche[0] = alt
        self.assertEqual(z["wartet"], 2)

    def test_reiter_neubau_beim_gate_halten_klemmt_nicht(self):
        from src.ui.vj.live_deck import BildschirmReiter
        app = self._app()
        self._bank_fuellen()
        self.state.set_selected_fids([self.fid])
        v = BildschirmReiter(self.state)
        self.addCleanup(v.deleteLater)
        v.show()
        app.processEvents()
        knopf = next(k for k in v._kacheln if k.kachel and k.kachel.trigger == "gate")
        knopf.pressed.emit()
        self.assertEqual(self.st.wert(self.fid, "vj_overlay", 0), 11)
        self._clip(_farbclip([1, 2, 3], spur="overlay"), "Neu", 13)
        v._ticken()                       # Bank neu -> Knoepfe neu gebaut
        app.processEvents()
        self.assertIsNone(self.st.wert(self.fid, "vj_overlay", 0))
        v.hide()

    def test_gate_loslassen_nimmt_gedrueckte_kachel(self):
        from src.ui.vj.live_deck import LiveDeckView
        app = self._app()
        self._bank_fuellen()
        v = LiveDeckView(self.state)
        self.addCleanup(v.deleteLater)
        v.show()
        app.processEvents()
        knopf = next(k for k in v._kacheln if k.kachel and k.kachel.trigger == "gate")
        knopf.pressed.emit()
        knopf.setzen(L.Kachel(platz=99, name="anders", spur="overlay"), None)
        knopf.released.emit()
        self.assertIsNone(self.st.wert(self.fid, "vj_overlay", 0))
        v.hide()

    def test_ohne_ausgabe_kein_neubau_je_takt(self):
        from src.ui.vj.live_deck import LiveDeckView
        app = self._app()
        self._bank_fuellen()
        aus = self.state.vj_ausgabe
        self.state.vj_ausgabe = None
        self.addCleanup(setattr, self.state, "vj_ausgabe", aus)
        v = LiveDeckView(self.state)
        self.addCleanup(v.deleteLater)
        v.show()
        app.processEvents()
        n = []
        with mock.patch.object(v, "neu_aufbauen", side_effect=lambda: n.append(1)):
            for _ in range(5):
                v._ticken()
        self.assertEqual(n, [], "Vorschaubilder nicht in jedem Takt neu")
        v.hide()

    def test_look_cue_rueckgaengig(self):
        from src.core.undo import get_undo_stack
        deck = self._bank_fuellen()
        self.state.cue_stacks[:] = []
        stack, cue = self.st.look_als_cue(deck, 0, self._alle())
        self.assertIn(stack, self.state.cue_stacks)
        stack2, cue2 = self.st.look_als_cue(deck, 0, self._alle())
        self.assertIs(stack2, stack, "keine zweite Liste")
        self.assertEqual([c.number for c in stack.cues], [1.0, 2.0])
        get_undo_stack().undo()
        self.assertEqual([c.number for c in stack.cues], [1.0])
        get_undo_stack().undo()
        self.assertNotIn(stack, self.state.cue_stacks, "leere neue Liste weg")
        get_undo_stack().redo()
        self.assertIn(stack, self.state.cue_stacks)
        self.assertEqual([c.number for c in stack.cues], [1.0])


if __name__ == "__main__":
    unittest.main()
