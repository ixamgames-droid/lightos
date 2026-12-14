"""VJ-11: VJ in der Virtuellen Konsole — Clip-Launcher, VJ-Tasten, Fader.

Geprueft (Erledigt-Kriterium VJ-11: Layout-Rundreise; Tastendruck erzeugt
den Fang-Start; Gate nur bei gedrueckter Taste):

* **Layout-Rundreise** des Widgets ``VCClipLauncher`` und der Tasten-Aktionen
  „Clip starten“, „Look starten“, „⚡ Jetzt“, „Bildschirm weiss“, „Stotter“;
  alte Layouts ohne VJ-Felder laden unveraendert (keine neuen Schluessel).
* **Fang-Start mit manueller Uhr**: Tastendruck setzt nur ``vj_clip#k``, der
  Wechsel geschieht auf der Eins, bis dahin Countdown.
* **Gate** laeuft nur, solange die Taste/Kachel gedrueckt ist; **Toggle**
  stoppt beim zweiten Druck.
* Weiss/Stotter halten, ueberlappend in anderer Reihenfolge losgelassen.
* Clip-Launcher: Raster Bereiche × Plaetze, Finger (``QTest.touchEvent``),
  Blaettern, 44-px-Ziele im Touch-Modus, Abbau ohne Warnungen.
* Handy-Tabelle: jede VJ-Aktion eingeordnet, keine ist eine „sichere“ Taste.
* Fader: Bildschirm-Master und Bereichs-Dimmer ueber den vorhandenen
  Programmer-Modus (Gruppe + Attribut ``intensity`` / ``intensity#k``).

Alles in einer frischen Test-Bibliothek und der Wegwerf-Show-DB.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest                                     # noqa: E402
from PySide6.QtWidgets import QApplication                           # noqa: E402

_app = QApplication.instance() or QApplication([])

from _fixture_quelle import frische_library                          # noqa: E402
from _qt_lifecycle import destroy_widget                             # noqa: E402

from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.core.vj import clipbank                                     # noqa: E402
from src.core.vj import vc_anbindung as VA                           # noqa: E402
from src.core.vj.clip import einfacher_clip                          # noqa: E402
from src.core.vj.takt import Takt                                    # noqa: E402
from src.ui.virtualconsole.vc_button import (                        # noqa: E402
    ButtonAction, VCButton, vj_aktionen)

_DEV = QTest.createTouchDevice()
A = ButtonAction


def _farbclip(farbe, spur="clip", trigger="normal"):
    c = einfacher_clip("vollfarbe", laenge_beats=16.0)
    c.ebenen[0].bloecke[0].param["farben"] = [farbe]
    c.spur, c.trigger = spur, trigger
    return c


class _Bus:
    bpm = 120.0

    def letzter_vorschub(self):
        return None

    def position(self):
        return 0.0


def _warte_bis(bedingung, sekunden=3.0):
    import time
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        QApplication.processEvents()
        if bedingung():
            return True
        time.sleep(0.005)
    return bedingung()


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
        self.fid = BP.bildschirm_patchen(self.state, 2, 2, engine=self.eng, clip=True)
        self.fx = next(f for f in self.state.get_patched_fixtures() if f.fid == self.fid)
        self._clip(_farbclip([255, 0, 0]), "Rot", 1)
        self._clip(_farbclip([0, 255, 0]), "Gruen", 2)
        self._clip(_farbclip([0, 0, 255], trigger="toggle"), "Blau", 3)
        self._clip(_farbclip([255, 255, 0], trigger="gate"), "Blitz", 4)
        self._clip(_farbclip([0, 255, 255], spur="overlay"), "Logo", 10)

    def _clip(self, daten, name, platz):
        from src.core.engine.vj_clip import VjClip
        c = VjClip(name, daten=daten)
        self.state.function_manager.add(c)
        clipbank.belegen(self.state, c.id, platz)
        clipbank.melden(self.state)
        return c

    def _wert(self, attr, k=None):
        return self.state.get_programmer_value(self.fid, attr, head=k)

    def _taste(self, aktion, **felder):
        b = VCButton("VJ")
        b.action = aktion
        for k, v in felder.items():
            setattr(b, k, v)
        self.addCleanup(destroy_widget, b)
        return b

    def _launcher(self, **felder):
        from src.ui.virtualconsole.vc_clip_launcher import VCClipLauncher
        w = VCClipLauncher()
        for k, v in felder.items():
            setattr(w, k, v)
        w.neu_aufbauen()
        self.addCleanup(destroy_widget, w)
        return w


class LayoutTest(_Basis):

    def test_rundreise_launcher_und_tasten(self):
        from src.ui.virtualconsole.vc_canvas import VCCanvas
        c = VCCanvas()
        self.addCleanup(destroy_widget, c)
        vorlage = {"widgets": [
            {"type": "VCClipLauncher", "caption": "Clips", "x": 10, "y": 10,
             "w": 420, "h": 240, "vj_fids": [self.fid], "vj_bereiche": [0, 2],
             "spur": "overlay", "plaetze": 3, "seite": 0, "je_bereich": False},
            {"type": "VCButton", "caption": "Rot", "x": 10, "y": 300, "w": 80, "h": 60,
             "action": "VjClip", "vj_fids": [self.fid], "vj_bereiche": [1],
             "vj_platz": 2, "vj_sofort": True},
            {"type": "VCButton", "caption": "Look", "x": 100, "y": 300, "w": 80, "h": 60,
             "action": "VjLook", "vj_spalte": 3, "vj_seite": 1},
            {"type": "VCButton", "caption": "Jetzt", "x": 190, "y": 300, "w": 80,
             "h": 60, "action": "VjJetzt"},
            {"type": "VCButton", "caption": "Weiss", "x": 280, "y": 300, "w": 80,
             "h": 60, "action": "VjWeiss", "vj_bereiche": [3]},
            {"type": "VCButton", "caption": "Stotter", "x": 370, "y": 300, "w": 80,
             "h": 60, "action": "VjStotter"},
        ]}
        c.from_dict(vorlage)
        eins = c.to_dict()
        c2 = VCCanvas()
        self.addCleanup(destroy_widget, c2)
        c2.from_dict(eins)
        self.assertEqual(c2.to_dict(), eins)
        typen = {w["caption"]: w for w in eins["widgets"]}
        la = typen["Clips"]
        self.assertEqual((la["type"], la["vj_fids"], la["vj_bereiche"], la["spur"],
                          la["plaetze"], la["je_bereich"]),
                         ("VCClipLauncher", [self.fid], [0, 2], "overlay", 3, False))
        self.assertEqual((typen["Rot"]["action"], typen["Rot"]["vj_platz"],
                          typen["Rot"]["vj_bereiche"], typen["Rot"]["vj_sofort"]),
                         ("VjClip", 2, [1], True))
        self.assertEqual((typen["Look"]["vj_spalte"], typen["Look"]["vj_seite"]), (3, 1))
        self.assertEqual(typen["Weiss"]["vj_bereiche"], [3])

    def test_alte_layouts_ohne_vj_laden_unveraendert(self):
        """Eine im Test erzeugte Alt-Show (vor VJ-11) — keine neuen Schluessel."""
        from src.core.show.show_file import load_show, save_show
        from src.ui.virtualconsole.vc_canvas import VCCanvas
        import json
        import tempfile
        import zipfile
        alt = {"widgets": [
            {"type": "VCButton", "caption": "Schwarz", "x": 0, "y": 0, "w": 80, "h": 60,
             "action": "BildschirmSchwarz"},
            {"type": "VCButton", "caption": "BO", "x": 90, "y": 0, "w": 80, "h": 60,
             "action": "Blackout"},
            {"type": "VCSlider", "caption": "GM", "x": 0, "y": 80, "w": 60, "h": 160,
             "mode": "GrandMaster"},
            {"type": "VCLabel", "caption": "Hallo", "x": 200, "y": 0, "w": 100, "h": 30},
        ]}
        c = VCCanvas()
        self.addCleanup(destroy_widget, c)
        c.from_dict(alt)
        d = c.to_dict()
        self.assertEqual([w["type"] for w in d["widgets"]],
                         ["VCButton", "VCButton", "VCSlider", "VCLabel"])
        self.assertFalse([k for w in d["widgets"] for k in w if k.startswith("vj_")],
                         "alte Tasten bekommen keine VJ-Felder")
        knoepfe = [w for w in c.oberste_widgets() if isinstance(w, VCButton)]
        self.assertEqual([b.action for b in knoepfe], [A.BILDSCHIRM_SCHWARZ, A.BLACKOUT])
        # Ganze Show: speichern, laden — Layout bleibt gleich.
        with tempfile.TemporaryDirectory(prefix="lightos_vj11_") as tmp:
            pfad = os.path.join(tmp, "alt.lshow")
            self.state._vc_layout = d
            save_show(pfad)
            with zipfile.ZipFile(pfad) as z:
                namen = z.namelist()
            self.assertTrue(namen)
            ok, msg = load_show(pfad)
            self.assertTrue(ok, msg)
            self.assertEqual(json.loads(json.dumps(self.state._vc_layout))["widgets"],
                             json.loads(json.dumps(d))["widgets"])

    def test_kaputte_felder_fallen_zurueck(self):
        b = VCButton("x")
        self.addCleanup(destroy_widget, b)
        b.apply_dict({"action": "VjClip", "vj_fids": "kaputt", "vj_bereiche": [1, "a", 1],
                      "vj_platz": "x", "vj_spalte": 99, "vj_sofort": "ja"})
        self.assertEqual((b.vj_fids, b.vj_bereiche, b.vj_platz, b.vj_spalte, b.vj_sofort),
                         ([], [1], 1, 5, False))


class FangTest(_Basis):

    def _uhr_lauf(self, fn):
        from src.core.engine.show_zeit import manuelle_uhr
        with manuelle_uhr(50.0) as uhr:
            r = self.state.vj_ausgabe.renderer(self.fid)
            r.takt = Takt(bus=_Bus())
            r.takt.position()

            def bei(beat):
                uhr.vorruecken(50.0 + beat * 0.5 - uhr())
                self.state._render_frame(0.02)
                return r.bild_rechnen()
            fn(r, bei)

    def test_tastendruck_startet_auf_dem_fang(self):
        b = self._taste(A.VJ_CLIP, vj_platz=1, vj_bereiche=[0])
        schreib = []
        orig = self.state.set_programmer_value

        def zaehlen(*a, **kw):
            schreib.append(a[:2])
            return orig(*a, **kw)

        def lauf(r, bei):
            bei(0.01)
            bei(1.0)
            with mock.patch.object(self.state, "set_programmer_value", side_effect=zaehlen):
                b._trigger(True)
                b._trigger(False)
            self.assertEqual(schreib, [(self.fid, "vj_clip")], "nur ein Programmer-Wert")
            self.assertEqual(self._wert("vj_clip", 0), 1)
            self.assertIsNone(self._wert("vj_clip", 1), "nur Bereich B1")
            bei(1.0)
            z = VA.zustand(self.state, self.fid, 0)
            self.assertEqual((z["aktiv"], z["wartet"]), (0, 1))
            self.assertAlmostEqual(z["rest"], 3.0, places=3)
            bei(4.0)
            z = VA.zustand(self.state, self.fid, 0)
            self.assertEqual((z["aktiv"], z["wartet"]), (1, None), "auf der Eins")
        self._uhr_lauf(lauf)

    def test_sofort(self):
        b = self._taste(A.VJ_CLIP, vj_platz=2, vj_bereiche=[0], vj_sofort=True)

        def lauf(r, bei):
            bei(0.01)
            b._trigger(True)
            bei(1.0)
            self.assertEqual(VA.zustand(self.state, self.fid, 0)["aktiv"], 2, "sofort")
        self._uhr_lauf(lauf)

    def test_jetzt_taste(self):
        j = self._taste(A.VJ_JETZT)
        c = self._taste(A.VJ_CLIP, vj_platz=1, vj_bereiche=[1])

        def lauf(r, bei):
            bei(0.01)
            c._trigger(True)
            bei(1.0)
            self.assertEqual(VA.zustand(self.state, self.fid, 1)["wartet"], 1)
            with mock.patch.object(self.state, "set_programmer_value") as setzen:
                j._trigger(True)
            setzen.assert_not_called()
            bei(1.01)
            self.assertEqual(VA.zustand(self.state, self.fid, 1)["aktiv"], 1, "⚡ Jetzt")
        self._uhr_lauf(lauf)


class TastenTest(_Basis):

    def test_gate_nur_solange_gedrueckt(self):
        self.state.set_programmer_value(self.fid, "vj_clip", 1, head=0)
        b = self._taste(A.VJ_CLIP, vj_platz=4, vj_bereiche=[0])
        b._trigger(True)
        self.assertEqual(self._wert("vj_clip", 0), 4)
        self.assertTrue(b._aktionszustand())
        b._trigger(False)
        self.assertEqual(self._wert("vj_clip", 0), 1, "Vorwert zurueck")
        self.assertFalse(b._aktionszustand())

    def test_gate_taste_geloescht_beim_halten(self):
        b = VCButton("g")
        b.action, b.vj_platz = A.VJ_CLIP, 4
        b._trigger(True)
        self.assertEqual(self._wert("vj_clip", 0), 4)
        destroy_widget(b)
        self.assertTrue(_warte_bis(lambda: self._wert("vj_clip", 0) is None))

    def test_toggle(self):
        b = self._taste(A.VJ_CLIP, vj_platz=3)
        b._trigger(True); b._trigger(False)                   # noqa: E702
        self.assertEqual([self._wert("vj_clip", k) for k in range(4)], [3] * 4)
        b._trigger(True); b._trigger(False)                   # noqa: E702
        self.assertEqual([self._wert("vj_clip", k) for k in range(4)], [0] * 4)

    def test_look_taste(self):
        b = self._taste(A.VJ_LOOK, vj_spalte=1)
        b._trigger(True)
        self.assertEqual(self._wert("vj_clip", 0), 2, "Spalte 2 = zweiter Clip")
        self.assertIsNone(self._wert("vj_overlay", 0), "Spalte 2 ohne Overlay")
        b2 = self._taste(A.VJ_LOOK, vj_spalte=0)
        b2._trigger(True)
        self.assertEqual((self._wert("vj_clip", 3), self._wert("vj_overlay", 3)), (1, 10))

    def test_weiss_und_stotter_ueberlappend(self):
        self.state.set_programmer_value(self.fid, "strobe", 0, head=0)
        w = self._taste(A.VJ_WEISS, vj_bereiche=[0])
        s = self._taste(A.VJ_STOTTER, vj_bereiche=[0])
        s._trigger(True)
        stotter = self._wert("strobe", 0)
        self.assertGreater(stotter, 0)
        w._trigger(True)
        self.assertEqual((self._wert("color_r", 0), self._wert("color_g", 0)), (255, 255))
        s._trigger(False)          # Stotter zuerst los
        w._trigger(False)
        self.assertEqual(self._wert("strobe", 0), 0, "nichts klemmt")
        self.assertIsNone(self._wert("color_r", 0))
        self.assertIsNone(self._wert("intensity", None) or None)

    def test_blackout_gewinnt_gegen_weiss(self):
        from src.core.app_state import channel_occurrence_keys, get_channels_for_patched
        self.state.output_manager.set_blackout(True)
        self.addCleanup(self.state.output_manager.set_blackout, False)
        self.state.set_programmer_value(self.fid, "intensity", 255)
        w = self._taste(A.VJ_WEISS)
        w._trigger(True)
        self.addCleanup(w._trigger, False)
        self.state._render_frame(0.02)
        bild = self.state.vj_ausgabe.renderer(self.fid).bild_rechnen()
        self.assertFalse(bild.pixel.any(), "Blackout bleibt schwarz")
        self.assertTrue(list(channel_occurrence_keys(get_channels_for_patched(self.fx))))

    def test_show_wechsel_verwirft_gehaltenes(self):
        b = self._taste(A.VJ_WEISS)
        b._trigger(True)
        self.state.vj_show_wechsel()
        self.assertFalse(b._aktionszustand())

    def test_handy_tabelle(self):
        from src.ui.virtualconsole import vc_fernbedienung as vf
        from src.web.vc_remote import SICHERE_TASTEN
        harmlos = vf._harmlose_tastenaktionen()
        for a in vj_aktionen():
            with self.subTest(a.name):
                self.assertIn(a, harmlos)
                self.assertNotIn(a.value, SICHERE_TASTEN, "keine sichere Taste")
                self.assertNotIn(a.value, vf.GRUPPE_VERBOTEN)
        halten = {a for a in vj_aktionen()
                  if vf._halteart(self._taste(a)) == "halten"}
        self.assertEqual(halten, {A.VJ_CLIP, A.VJ_WEISS, A.VJ_STOTTER})

    def test_dialog_rundreise(self):
        b = self._taste(A.VJ_CLIP)
        from PySide6.QtWidgets import QDialog
        dlg = QDialog()
        self.addCleanup(destroy_widget, dlg)
        s = b._build_settings(dlg, live=False)
        s["action_combo"].setCurrentIndex(s["action_combo"].findData(A.VJ_LOOK.value))
        s["vj_bereiche_edit"].setText("B2, 4")
        s["vj_spalte_spin"].setValue(3)
        s["vj_sofort_cb"].setChecked(True)
        s["apply"]()
        self.assertEqual((b.action, b.vj_bereiche, b.vj_spalte, b.vj_sofort),
                         (A.VJ_LOOK, [1, 3], 2, True))
        sicht = {}
        s["update_visibility"](lambda w, an: sicht.__setitem__(id(w), an))
        self.assertTrue(sicht[id(s["vj_spalte_spin"])])
        self.assertFalse(sicht[id(s["vj_platz_spin"])])


class FaderTest(_Basis):

    def test_master_und_bereichs_dimmer_ueber_programmer_modus(self):
        from src.ui.virtualconsole.vc_slider import SliderMode, VCSlider
        m = VCSlider("Master")
        d = VCSlider("B2")
        self.addCleanup(destroy_widget, m)
        self.addCleanup(destroy_widget, d)
        for f, attr in ((m, "intensity"), (d, "intensity#2")):
            f.mode = SliderMode.PROGRAMMER
            f.programmer_scope, f.programmer_group = "group", "Beamer"
            f.programmer_attr = attr
        with mock.patch.object(VCSlider, "_group_fids",
                               staticmethod(lambda _s, _g: [self.fid])):
            d.value = 200
            self.assertEqual(self.state.programmer[self.fid].get("intensity#2"), 200)
            self.assertIsNone(self.state.programmer[self.fid].get("intensity"),
                              "Bereichs-Dimmer zieht den Master nicht mit")
            m.value = 128
        self.assertEqual(self.state.programmer[self.fid].get("intensity"), 128)
        self.assertEqual(self.state.programmer[self.fid].get("intensity#2"), 200)


class LauncherTest(_Basis):

    def test_raster_bereiche_mal_plaetze(self):
        w = self._launcher(plaetze=3)
        self.assertEqual(w.zeilen(), [[0], [1], [2], [3]])
        self.assertEqual(len(w.kacheln()), 12)
        self.assertEqual([k.kachel.platz for k in w.kacheln()[:3]], [1, 2, 3])
        self.assertEqual(w.seiten(), 2)
        w.blaettern(1)
        self.assertEqual([k.kachel.platz if k.kachel else None for k in w.kacheln()[:3]],
                         [4, None, None])
        w.blaettern(5)
        self.assertEqual(w.seite, 1)
        g = self._launcher(je_bereich=False, vj_bereiche=[1, 2])
        self.assertEqual(g.zeilen(), [[1, 2]])

    def test_finger_startet_clip_und_gate_haelt(self):
        w = self._launcher(plaetze=4)
        w.resize(520, 320)
        w.show()
        QTest.qWaitForWindowExposed(w)
        k = w.kacheln()[4 + 1]                    # Zeile B2, Platz 2
        mitte = k.rect().center()
        QTest.touchEvent(k, _DEV).press(0, mitte, k).commit()
        QTest.touchEvent(k, _DEV).release(0, mitte, k).commit()
        self.assertTrue(_warte_bis(lambda: self._wert("vj_clip", 1) == 2))
        self.assertIsNone(self._wert("vj_clip", 0))
        gate = w.kacheln()[3]                     # Zeile B1, Platz 4 (Gate)
        QTest.mousePress(gate, Qt.MouseButton.LeftButton, pos=gate.rect().center())
        self.assertEqual(self._wert("vj_clip", 0), 4)
        QTest.mouseRelease(gate, Qt.MouseButton.LeftButton, pos=gate.rect().center())
        self.assertIsNone(self._wert("vj_clip", 0), "Gate nur solange gedrueckt")
        # Bearbeiten-Modus: kein Start
        w.set_edit_mode(True)
        QTest.mouseClick(w.kacheln()[0], Qt.MouseButton.LeftButton,
                         pos=w.kacheln()[0].rect().center())
        self.assertIsNone(self._wert("vj_clip", 0))

    def test_countdown_ring_im_launcher(self):
        w = self._launcher(plaetze=2, vj_bereiche=[0])
        k = w.kacheln()[0]
        k.click()        # VJ-19: Tipp-Kacheln starten mit clicked (VJ-18-Folge)
        w.anzeige_auffrischen()
        self.assertEqual(k.anteil, 1.0, "Ring voll bis der Renderer den Wert sieht")

    def test_44px_im_touch_modus(self):
        from src.ui import touch_keyboard
        alt = touch_keyboard.is_touch_mode()
        touch_keyboard.setze_touch_modus(True)
        self.addCleanup(touch_keyboard.setze_touch_modus, alt)
        w = self._launcher()
        for z in w.kacheln() + [w._zurueck, w._vor, w._jetzt]:
            self.assertGreaterEqual(z.minimumWidth(), 44)
            self.assertGreaterEqual(z.minimumHeight(), 44)

    def test_abbau_ohne_warnungen_laesst_gate_los(self):
        meldungen = []

        def handler(typ, _ctx, text):
            if typ in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg) \
                    and "propagateSizeHints" not in text:     # offscreen-Plugin
                meldungen.append(text)
        alt = qInstallMessageHandler(handler)
        self.addCleanup(qInstallMessageHandler, alt)
        from src.ui.virtualconsole.vc_clip_launcher import VCClipLauncher
        w = VCClipLauncher()
        w.show()
        gate = w.kacheln()[3]
        gate.pressed.emit()
        self.assertEqual(self._wert("vj_clip", 0), 4)
        destroy_widget(w)
        self.assertTrue(_warte_bis(lambda: self._wert("vj_clip", 0) is None))
        self.assertEqual(meldungen, [])

    def test_ohne_bildschirm_hinweis(self):
        w = self._launcher(vj_fids=[9999])
        self.assertEqual(w.kacheln(), [])
        self.assertFalse(w._leer.isHidden())


class TouchLockTest(_Basis):
    """Pruefung VJ-11: Touch-Lock (Display-only) sperrt jede Bedienung des
    Launchers — aber ein vorher gehaltenes Gate wird beim Loslassen frei."""

    def _sperren(self):
        from src.ui.virtualconsole.vc_widget import VCWidget
        alt = VCWidget.input_locked
        VCWidget.input_locked = True
        self.addCleanup(setattr, VCWidget, "input_locked", alt)

    def test_gate_wird_unter_sperre_frei(self):
        w = self._launcher(plaetze=4)
        gate = w.kacheln()[3]
        gate.pressed.emit()
        self.assertEqual(self._wert("vj_clip", 0), 4)
        self._sperren()
        gate.released.emit()
        self.assertIsNone(self._wert("vj_clip", 0), "Gate klemmt unter Touch-Lock")
        w.kacheln()[0].click()
        self.assertIsNone(self._wert("vj_clip", 0), "gesperrt: kein Start")

    def test_jetzt_und_blaettern_gesperrt(self):
        w = self._launcher(plaetze=2)
        self._sperren()
        with mock.patch.object(VA, "jetzt_taste") as jetzt:
            w._jetzt.click()
        jetzt.assert_not_called()
        w._vor.click()
        self.assertEqual(w.seite, 0)


if __name__ == "__main__":
    unittest.main()


class GemeinsameSteuerungTest(_Basis):
    """VJ-11 Rest: genau EINE ``LiveSteuerung`` je AppState — Visual Deck,
    Programmer-Reiter und VC halten in derselben Halte-Liste. Vorher legte
    das Deck eine eigene an: Deck-Gate und VC-Weiss gleichzeitig gehalten,
    in anderer Reihenfolge losgelassen, schrieb die eine Seite den Halte-Wert
    der anderen als „Vorwert“ zurueck (Gate klemmte)."""

    def _deck(self):
        from src.ui.vj.live_deck import LiveDeckView
        v = LiveDeckView(self.state)
        self.addCleanup(destroy_widget, v)
        v.neu_aufbauen()
        return v

    def _ausgang(self):
        # Ausgangsstand: Rot laeuft in allen Bereichen, Strobe offen, eine Farbe.
        for k in range(4):
            self.state.set_programmer_value(self.fid, "vj_clip", 1, head=k)
            self.state.set_programmer_value(self.fid, "strobe", 0, head=k)
        self.state.set_programmer_value(self.fid, "color_r", 40, head=0)
        import copy
        return copy.deepcopy(self.state.programmer)

    def test_ein_objekt_je_state(self):
        from src.core.vj import live as L
        from src.ui.vj.live_deck import BildschirmReiter
        v = self._deck()
        r = BildschirmReiter(self.state)
        self.addCleanup(destroy_widget, r)
        self.assertIs(v.steuerung, VA.steuerung(self.state))
        self.assertIs(r.steuerung, v.steuerung)
        self.assertIs(L.steuerung_fuer(self.state), v.steuerung)
        self.assertNotEqual(v._halter, r._halter, "jede Flaeche haelt unter eigenem Namen")

    def _gate_knopf(self, v):
        return next(k for k in v._kacheln if k.kachel and k.kachel.platz == 4)

    def _durchlauf(self, reihenfolge):
        vorher = self._ausgang()
        v = self._deck()
        gate = self._gate_knopf(v)
        weiss = self._taste(A.VJ_WEISS)
        gate.pressed.emit()
        self.assertEqual(self._wert("vj_clip", 0), 4, "Deck-Gate laeuft")
        weiss._trigger(True)
        self.assertEqual(self._wert("color_r", 0), 255, "VC-Weiss haelt")
        self.assertEqual(self._wert("vj_clip", 0), 0, "Weiss nimmt den Clip weg")
        for wer in reihenfolge:
            if wer == "deck":
                gate.released.emit()
            else:
                weiss._trigger(False)
        self.assertEqual(self.state.programmer, vorher,
                         f"Loslassen {reihenfolge}: exakt der Ursprungsstand")
        self.assertFalse(v.steuerung._gehalten, "nichts bleibt gehalten")

    def test_deck_gate_vc_weiss_deck_zuerst_los(self):
        self._durchlauf(("deck", "vc"))

    def test_deck_gate_vc_weiss_vc_zuerst_los(self):
        self._durchlauf(("vc", "deck"))

    def test_vc_weiss_dann_deck_stotter(self):
        vorher = self._ausgang()
        v = self._deck()
        weiss = self._taste(A.VJ_WEISS)
        weiss._trigger(True)
        v._stotter.pressed.emit()
        self.assertGreater(self._wert("strobe", 0), 0)
        weiss._trigger(False)
        self.assertGreater(self._wert("strobe", 0), 0, "Stotter haelt noch")
        v._stotter.released.emit()
        self.assertEqual(self.state.programmer, vorher)

    def test_deck_schliessen_laesst_vc_nicht_los(self):
        v = self._deck()
        v.show()
        weiss = self._taste(A.VJ_WEISS)
        weiss._trigger(True)
        v._weiss.pressed.emit()
        v.hide()
        self.assertTrue(weiss._aktionszustand(), "VC-Taste haelt weiter")
        self.assertEqual(self._wert("color_r", 0), 255)
        self.assertFalse(v.steuerung.haelt(f"weiss:{v._halter}"),
                         "nur die eigenen Tasten des Decks losgelassen")
        weiss._trigger(False)
        self.assertIsNone(self._wert("color_r", 0))

    def test_zwei_decks_halten_weiss_unabhaengig(self):
        from src.ui.vj.live_deck import BildschirmReiter
        a = self._deck()
        b = self._deck()
        a._weiss.pressed.emit()
        b._weiss.pressed.emit()
        self.assertTrue(a.steuerung.haelt(f"weiss:{a._halter}"))
        self.assertTrue(b.steuerung.haelt(f"weiss:{b._halter}"))
        a._weiss.released.emit()
        self.assertEqual(self._wert("color_r", 0), 255, "das andere Deck haelt noch")
        b._weiss.released.emit()
        self.assertIsNone(self._wert("color_r", 0))
        self.assertTrue(BildschirmReiter)  # Import geprueft


class BildschirmMasterFaderTest(_Basis):
    """VJ-11 Rest: Fader-Modus „Bildschirm-Master (alle Bildschirme)“ ohne
    Gruppe — nur der Master-Dimmer jedes Bildschirms, nie Farbe oder
    Bereichs-Dimmer, nie andere Geraete."""

    def _zweiter_bildschirm_und_par(self):
        fid2 = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng, clip=False)
        par = next((f for f in self.state.get_patched_fixtures()
                    if not BP.ist_bildschirm(f)), None)
        return fid2, par

    def _fader(self):
        from src.ui.virtualconsole.vc_slider import SliderMode, VCSlider
        f = VCSlider("Bildschirme")
        f.mode = SliderMode.VJ_MASTER
        self.addCleanup(destroy_widget, f)
        return f

    def test_wirkt_auf_alle_bildschirme_nur_master(self):
        fid2, _par = self._zweiter_bildschirm_und_par()
        self.assertEqual(sorted(VA.bildschirm_fids(self.state)), sorted([self.fid, fid2]))
        f = self._fader()
        f.value = 180
        for fid in (self.fid, fid2):
            self.assertEqual(self.state.programmer[fid].get("intensity"), 180)
        p = self.state.programmer[self.fid]
        for schl in ("intensity#2", "intensity#3", "color_r", "color_g", "color_b",
                     "vj_clip", "strobe"):
            self.assertNotIn(schl, p, f"{schl} bleibt unberuehrt")
        self.assertEqual(set(self.state.programmer[fid2]), {"intensity"})

    def test_andere_geraete_unberuehrt(self):
        from src.core.app_state import PatchedFixture
        par = max(f.fid for f in self.state.get_patched_fixtures()) + 1
        self.state.add_fixture(PatchedFixture(
            fid=par, label="PAR", fixture_profile_id=self.fx.fixture_profile_id,
            mode_name=self.fx.mode_name, universe=2, address=1,
            channel_count=self.fx.channel_count, fixture_type="par"),
            undoable=False)
        self.assertNotIn(par, VA.bildschirm_fids(self.state))
        f = self._fader()
        f.value = 90
        self.assertEqual(self.state.programmer[self.fid].get("intensity"), 90)
        self.assertNotIn(par, self.state.programmer, "nur Bildschirme bekommen einen Wert")

    def test_farbe_zieht_den_master_nicht_und_umgekehrt(self):
        f = self._fader()
        f.value = 100
        self.state.set_programmer_value(self.fid, "color_r", 255, head=0)
        self.state.set_programmer_value(self.fid, "color_g", 10, head=0)
        self.assertEqual(self.state.programmer[self.fid].get("intensity"), 100)
        f.value = 30
        self.assertEqual(self._wert("color_r", 0), 255)
        self.assertEqual(self._wert("color_g", 0), 10)

    def test_ohne_bildschirm_nichts(self):
        self.state.clear_programmer()
        for fx in list(self.state.get_patched_fixtures()):
            self.state.remove_fixture(fx.fid, undoable=False)
        self.assertEqual(VA.bildschirm_fids(self.state), [])
        self.assertEqual(VA.master_fader(self.state, 200), 0)
        self.assertEqual(self.state.programmer, {})

    def test_layout_rundreise_und_alt_layout(self):
        from src.ui.virtualconsole.vc_slider import SliderMode, VCSlider
        f = self._fader()
        f._value = 77
        d = f.to_dict()
        self.assertEqual(d["mode"], "VjMaster")
        g = VCSlider("x")
        self.addCleanup(destroy_widget, g)
        g.apply_dict(d)
        self.assertEqual(g.mode, SliderMode.VJ_MASTER)
        self.assertEqual(self.state.programmer.get(self.fid, {}).get("intensity"), None,
                         "Laden schreibt nichts (wie Programmer-Fader)")
        # Alt-Layout (vor VJ-11) mit Programmer-Fader laedt unveraendert.
        alt = {"type": "VCSlider", "caption": "Alt", "mode": "Programmer",
               "programmer_attr": "intensity", "programmer_scope": "all"}
        h = VCSlider("y")
        self.addCleanup(destroy_widget, h)
        h.apply_dict(alt)
        self.assertEqual(h.mode, SliderMode.PROGRAMMER)
        self.assertNotIn("VjMaster", str(h.to_dict()))

    def test_blackout_gewinnt(self):
        from src.core.app_state import get_channels_for_patched  # noqa: F401
        self.state.output_manager.set_blackout(True)
        self.addCleanup(self.state.output_manager.set_blackout, False)
        f = self._fader()
        f.value = 255
        self.state._render_frame(0.02)
        bild = self.state.vj_ausgabe.renderer(self.fid).bild_rechnen()
        self.assertFalse(bild.pixel.any(), "Blackout bleibt schwarz")

    def test_dimmer_pruefung_kennt_den_modus(self):
        from src.core.capability import dimmer_check
        self.assertIn("VjMaster", dimmer_check._HEBENDE_REGLER)


class MakroFaderTest(unittest.TestCase):
    """Makros als Fader: bewusst NICHT gebaut. Das Makro-Modell (VJ-8) ist
    ein Editor-Regler, der die gespeicherten Clip-Parameter umschreibt
    (``vorlagen.makro_setzen`` aendert ``ClipDaten``) — kein Programmer-Wert,
    kein Kanal. Ein Live-Fader darauf aenderte die Show-Datei bei jeder
    Bewegung und braeuchte den Renderer. Offene Frage im Backlog VJ-11."""

    def test_makro_ist_clip_daten_kein_kanal(self):
        from src.core.vj import vorlagen as V
        c = einfacher_clip("vollfarbe", laenge_beats=16.0)
        vorher = dict(c.rest)
        V.makro_setzen(c, 3, 0.5)
        self.assertNotEqual(c.rest, vorher, "Makro schreibt in den Clip selbst")
        self.assertFalse(any(m == "VjMakro" for m in __import__(
            "src.ui.virtualconsole.vc_slider", fromlist=["x"]).SliderMode.__dict__.values()
            if isinstance(m, str)))
