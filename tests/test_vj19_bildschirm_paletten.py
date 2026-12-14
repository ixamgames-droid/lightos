"""VJ-19: Bildschirm-Paletten + Langdruck-Menue im VC-Clip-Launcher.

Geprueft:

* Palette aus dem Programmer speichern — per Standard OHNE Dimmer, der
  Master kommt nie hinein (auch nicht mit Gruppe „Bereichs-Dimmer“).
* Show-Rundreise (normale Palette ``Screen`` im ``PaletteManager``), alte
  Shows ohne Bildschirm-Paletten laden unveraendert.
* Anwenden auf einen anderen Bildschirm/Bereich, je Bereich verteilt;
  fehlende Kanaele (Bildschirm ohne Clip-Modus) werden ausgelassen und
  gezaehlt; Farbe zieht nie den Dimmer mit; generisches
  ``apply_to_programmer`` trifft nur Bildschirm-Bereiche.
* VC-Taste „Bildschirm-Palette“: Layout-Rundreise, Dialog, Wirkung,
  Fang-Start mit manueller Uhr (Clip wechselt auf der Eins) bzw. sofort,
  Handy-Tabelle.
* Programmer-Reiter „Bildschirm“ (Kacheln, Speichern) und Visual Deck
  (Look → Palette).
* VJ-18-Folgearbeit: Kachel des VC-Clip-Launchers in der VC im Spielbetrieb
  mit echtem Finger (``QTest.touchEvent``): langes Druecken oeffnet
  „Bearbeiten“ ohne Start, kurzer Tipp startet, Gate halten bleibt Gate,
  Touch-Sperre und Bearbeiten-Modus ohne Kachel-Menue.

Alles in einer frischen Test-Bibliothek und der Wegwerf-Show-DB.
"""
from __future__ import annotations

import os
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint                                    # noqa: E402
from PySide6.QtTest import QTest                                     # noqa: E402
from PySide6.QtWidgets import QApplication                           # noqa: E402

_app = QApplication.instance() or QApplication([])

from _fixture_quelle import frische_library                          # noqa: E402
from _qt_lifecycle import destroy_widget                             # noqa: E402

from src.core.engine.palette import (                                # noqa: E402
    Palette, PaletteType, get_palette_manager)
from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.core.vj import clipbank                                     # noqa: E402
from src.core.vj import paletten as P                                # noqa: E402
from src.core.vj import vc_anbindung as VA                           # noqa: E402
from src.core.vj.clip import einfacher_clip                          # noqa: E402
from src.core.vj.takt import Takt                                    # noqa: E402
from src.ui.virtualconsole.vc_button import (                        # noqa: E402
    ButtonAction, VCButton)

A = ButtonAction
BILDER = os.environ.get("LIGHTOS_VJ19_BILDER", "")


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
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        QApplication.processEvents()
        if bedingung():
            return True
        time.sleep(0.005)
    return bedingung()


def _bild(widget, name):
    if not BILDER:
        return
    os.makedirs(BILDER, exist_ok=True)
    widget.grab().save(os.path.join(BILDER, name))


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

    def _prog(self, fid=None):
        return dict(self.state.programmer.get(fid or self.fid, {}))

    def _look_b1(self):
        """Programmer-Stand Bereich B1: Clip 2, Overlay 10, Farbe, Text,
        Bereichs-Dimmer 200 und Master 255."""
        s = self.state.set_programmer_value
        s(self.fid, "vj_clip", 2)
        s(self.fid, "vj_overlay", 10)
        s(self.fid, "color_r", 10)
        s(self.fid, "color_g", 20)
        s(self.fid, "color_b", 30)
        s(self.fid, "vj_text", 8)
        s(self.fid, "intensity#1", 200)
        s(self.fid, "intensity", 255)

    def _taste(self, aktion, **felder):
        b = VCButton("VJ")
        b.action = aktion
        for k, v in felder.items():
            setattr(b, k, v)
        self.addCleanup(destroy_widget, b)
        return b


class SpeichernTest(_Basis):

    def test_standard_ohne_dimmer_und_nie_master(self):
        self._look_b1()
        p = P.aus_programmer(self.state, "Logo", [(self.fid, 0)])
        self.assertEqual(p.type, PaletteType.SCREEN)
        self.assertEqual(p.values, {"vj_clip": 2, "vj_overlay": 10, "color_r": 10,
                                    "color_g": 20, "color_b": 30, "vj_text": 8})
        self.assertNotIn("intensity", p.values, "Standard ohne Dimmer")
        mit = P.aus_programmer(self.state, "X", [(self.fid, 0)], ["farbe", "dimmer"])
        self.assertEqual(mit.values, {"color_r": 10, "color_g": 20, "color_b": 30,
                                      "intensity": 200}, "Bereichs-Dimmer, nicht Master")

    def test_je_bereich_verschieden(self):
        self.state.set_programmer_value(self.fid, "vj_clip", 1)
        self.state.set_programmer_value(self.fid, "vj_clip#1", 2)
        p = P.aus_programmer(self.state, "Zwei", [(self.fid, 0), (self.fid, 1)], ["clip"])
        self.assertEqual(p.values, {"vj_clip@0": 1, "vj_clip@1": 2, "vj_bereiche": 2})
        self.assertEqual(P.bereichs_werte(p), [{"vj_clip": 1}, {"vj_clip": 2}])
        self.state.clear_programmer()
        P.anwenden(self.state, p, P.ziele(self.state, [self.fid]))
        pr = self._prog()
        self.assertEqual((pr["vj_clip"], pr["vj_clip#1"], pr["vj_clip#2"],
                          pr["vj_clip#3"]), (1, 2, 1, 2), "j mod n")

    def test_leerer_bereich_behaelt_seinen_platz(self):
        """Pruefung VJ-19: B1 und B3 belegt, B2 leer — B3 darf nicht auf B2
        rutschen."""
        self.state.set_programmer_value(self.fid, "vj_clip", 1)
        self.state.set_programmer_value(self.fid, "vj_clip#2", 2)
        z = P.ziele(self.state, [self.fid])
        p = P.aus_programmer(self.state, "Luecke", z, ["clip"])
        self.assertEqual(p.values, {"vj_clip@0": 1, "vj_clip@2": 2, "vj_bereiche": 4})
        self.state.clear_programmer()
        P.anwenden(self.state, p, z)
        pr = self._prog()
        self.assertEqual((pr.get("vj_clip"), pr.get("vj_clip#2")), (1, 2))
        self.assertNotIn("vj_clip#1", pr, "leerer Bereich bleibt leer")

    def test_platz_verschieben_zieht_bereichs_palette_mit(self):
        """Pruefung VJ-19: Clip auf anderen Platz -> auch ``vj_clip@i``."""
        P.speichern(Palette("Z", PaletteType.SCREEN,
                            {"vj_clip@0": 1, "vj_clip@1": 2}))
        clipbank.verschieben(self.state, 1, 7)
        self.assertEqual(P.finden("Z").values, {"vj_clip@0": 7, "vj_clip@1": 2})

    def test_nichts_zu_speichern(self):
        self.assertIsNone(P.aus_programmer(self.state, "leer", [(self.fid, 0)]))

    def test_gleicher_name_ersetzt(self):
        P.speichern(Palette("A", PaletteType.SCREEN, {"vj_clip": 1}))
        P.speichern(Palette("A", PaletteType.SCREEN, {"vj_clip": 3}))
        self.assertEqual([p.values for p in P.liste()], [{"vj_clip": 3}])


class AnwendenTest(_Basis):

    def test_anderer_bildschirm_und_bereich(self):
        self._look_b1()
        p = P.speichern(P.aus_programmer(self.state, "Logo", [(self.fid, 0)]))
        zweiter = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng, clip=True)
        self.state.clear_programmer()
        b = P.anwenden(self.state, p, [(zweiter, 0), (self.fid, 3)])
        self.assertEqual((b.gesetzt, b.ausgelassen, b.ziele), (12, 0, 2))
        z = self._prog(zweiter)
        self.assertEqual((z["vj_clip"], z["vj_overlay"], z["color_b"], z["vj_text"]),
                         (2, 10, 30, 8))
        e = self._prog()
        self.assertEqual((e["vj_clip#3"], e["color_r#3"]), (2, 10))
        self.assertNotIn("vj_clip", e, "B1 bleibt unberuehrt")
        for fid in (zweiter, self.fid):
            self.assertFalse([k for k in self._prog(fid) if k.startswith("intensity")],
                             "nie Master oder Dimmer")

    def test_fehlende_kanaele_ausgelassen(self):
        ohne_clip = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng, clip=False)
        p = Palette("L", PaletteType.SCREEN, {"vj_clip": 2, "vj_overlay": 10,
                                              "color_r": 5})
        b = P.anwenden(self.state, p, P.ziele(self.state, [ohne_clip]))
        self.assertEqual((b.gesetzt, b.ausgelassen), (1, 2))
        self.assertIn("2 ausgelassen", b.text())
        self.assertEqual(self._prog(ohne_clip), {"color_r": 5})

    def test_farbe_zieht_nie_den_dimmer(self):
        p = Palette("Blau", PaletteType.SCREEN,
                    {"color_r": 0, "color_g": 0, "color_b": 255})
        schreib = []
        orig = self.state.set_programmer_value

        def zaehlen(*a, **kw):
            schreib.append(a[1])
            return orig(*a, **kw)
        with mock.patch.object(self.state, "set_programmer_value", side_effect=zaehlen):
            P.anwenden(self.state, p, P.ziele(self.state))
        self.assertTrue(schreib)
        self.assertFalse([k for k in schreib if k.startswith("intensity")], schreib)
        self.assertFalse([k for k in self._prog() if k.startswith("intensity")])

    def test_master_nie_auch_bei_falscher_palette(self):
        p = Palette("bös", PaletteType.SCREEN, {"intensity": 255, "pan": 9})
        P.anwenden(self.state, p, [(self.fid, 0), (self.fid, 1)])
        pr = self._prog()
        self.assertNotIn("intensity", pr, "Master nie")
        self.assertEqual((pr.get("intensity#1"), pr.get("intensity#2")), (255, 255))
        self.assertNotIn("pan", pr)

    def test_generisches_apply_trifft_nur_bildschirme(self):
        from src.core.database.models import PatchedFixture  # noqa: F401
        p = Palette("Grün", PaletteType.SCREEN, {"color_g": 200})
        p.apply_to_programmer(None)
        self.assertEqual(self._prog()["color_g#3"], 200)
        for fx in self.state.get_patched_fixtures():
            if not BP.ist_bildschirm(fx):
                self.assertNotIn(fx.fid, self.state.programmer)
        # Aufnehmen ueber den generischen Weg: nie Master.
        self.state.set_programmer_value(self.fid, "intensity", 255)
        q = Palette("neu", PaletteType.SCREEN)
        q.record_from_programmer([self.fid])
        self.assertNotIn("intensity", {k.partition("@")[0] for k in q.values})
        self.assertIn("color_g", {k.partition("@")[0] for k in q.values})


class ShowTest(_Basis):

    def test_rundreise_und_alte_show(self):
        import json
        import tempfile
        import zipfile
        from src.core.show.show_file import load_show, save_show
        with tempfile.TemporaryDirectory(prefix="lightos_vj19_") as tmp:
            # Alt-Show ohne Bildschirm-Paletten: Paletten bleiben, wie sie sind.
            alt = os.path.join(tmp, "alt.lshow")
            save_show(alt)
            vorher = get_palette_manager().to_dict()
            self.assertFalse([p for p in vorher["palettes"] if p["type"] == "Screen"])
            ok, msg = load_show(alt)
            self.assertTrue(ok, msg)
            self.assertEqual(get_palette_manager().to_dict(), vorher)
            # Neu: Bildschirm-Palette reist mit.
            self._look_b1()
            P.speichern(P.aus_programmer(self.state, "Logo", [(self.fid, 0)]))
            pfad = os.path.join(tmp, "neu.lshow")
            save_show(pfad)
            with zipfile.ZipFile(pfad) as z:
                self.assertTrue(z.namelist())
            get_palette_manager().from_dict({})
            ok, msg = load_show(pfad)
            self.assertTrue(ok, msg)
            p = P.finden("Logo")
            self.assertIsNotNone(p)
            self.assertEqual(p.type, PaletteType.SCREEN)
            self.assertEqual(p.values["vj_clip"], 2)
            self.assertEqual(json.loads(json.dumps(p.to_dict()))["type"], "Screen")


class TasteTest(_Basis):

    def test_layout_rundreise_und_alte_tasten(self):
        from src.ui.virtualconsole.vc_canvas import VCCanvas
        c = VCCanvas()
        self.addCleanup(destroy_widget, c)
        c.from_dict({"widgets": [
            {"type": "VCButton", "caption": "Pal", "x": 0, "y": 0, "w": 80, "h": 60,
             "action": "VjPalette", "vj_palette": "Logo", "vj_fids": [self.fid],
             "vj_bereiche": [1], "vj_sofort": True},
            {"type": "VCButton", "caption": "Clip", "x": 90, "y": 0, "w": 80, "h": 60,
             "action": "VjClip", "vj_platz": 2},
            {"type": "VCButton", "caption": "BO", "x": 180, "y": 0, "w": 80, "h": 60,
             "action": "Blackout"}]})
        eins = c.to_dict()
        c2 = VCCanvas()
        self.addCleanup(destroy_widget, c2)
        c2.from_dict(eins)
        self.assertEqual(c2.to_dict(), eins)
        w = {x["caption"]: x for x in eins["widgets"]}
        self.assertEqual((w["Pal"]["action"], w["Pal"]["vj_palette"],
                          w["Pal"]["vj_bereiche"], w["Pal"]["vj_sofort"]),
                         ("VjPalette", "Logo", [1], True))
        self.assertNotIn("vj_palette", w["Clip"], "andere VJ-Tasten ohne neues Feld")
        self.assertFalse([k for k in w["BO"] if k.startswith("vj_")])

    def test_taste_wirkt(self):
        P.speichern(Palette("Logo", PaletteType.SCREEN, {"vj_overlay": 10, "color_b": 9}))
        b = self._taste(A.VJ_PALETTE, vj_palette="Logo", vj_bereiche=[2])
        b._trigger(True)
        b._trigger(False)
        pr = self._prog()
        self.assertEqual((pr["vj_overlay#2"], pr["color_b#2"]), (10, 9))
        self.assertNotIn("vj_overlay", pr)
        self.assertIsNone(VA.paletten_taste(self.state, "fehlt"))
        leer = self._taste(A.VJ_PALETTE)
        leer._trigger(True)       # ohne Palette: nichts, kein Fehler

    def test_dialog(self):
        from PySide6.QtWidgets import QDialog
        P.speichern(Palette("Logo", PaletteType.SCREEN, {"vj_clip": 1}))
        b = self._taste(A.VJ_CLIP)
        dlg = QDialog()
        self.addCleanup(destroy_widget, dlg)
        s = b._build_settings(dlg, live=False)
        combo = s["vj_palette_combo"]
        self.assertGreaterEqual(combo.findText("Logo"), 0)
        s["action_combo"].setCurrentIndex(s["action_combo"].findData(A.VJ_PALETTE.value))
        combo.setCurrentText("Logo")
        s["vj_bereiche_edit"].setText("1")
        s["apply"]()
        self.assertEqual((b.action, b.vj_palette, b.vj_bereiche), (A.VJ_PALETTE, "Logo", [0]))
        sicht = {}
        s["update_visibility"](lambda w, an: sicht.__setitem__(id(w), an))
        self.assertTrue(sicht[id(combo)])
        self.assertTrue(sicht[id(s["vj_sofort_cb"])])
        self.assertFalse(sicht[id(s["vj_platz_spin"])])

    def test_umbenennen_zieht_taste_mit(self):
        """Pruefung VJ-19: Umbenennen in der Paletten-Ansicht zieht die
        VC-Taste mit (wie bei Laser-Paletten); Loeschen laesst die Taste
        ohne Fehler wirkungslos."""
        from PySide6.QtWidgets import QInputDialog
        from src.ui.views.palette_view import PalettePage
        pal = P.speichern(Palette("Alt", PaletteType.SCREEN, {"vj_clip": 1}))
        b = self._taste(A.VJ_PALETTE, vj_palette="Alt")
        andere = self._taste(A.VJ_CLIP)
        seite = PalettePage(PaletteType.ALL, get_palette_manager())
        self.addCleanup(destroy_widget, seite)
        with mock.patch.object(QInputDialog, "getText", return_value=("Neu", True)):
            seite._rename(pal)
        self.assertEqual((b.vj_palette, andere.vj_palette), ("Neu", ""))
        b._trigger(True)
        b._trigger(False)
        self.assertEqual(self._prog().get("vj_clip"), 1)
        self.state.clear_programmer()
        get_palette_manager().remove(pal)
        b._trigger(True)
        b._trigger(False)
        self.assertNotIn("vj_clip", self._prog())

    def test_handy(self):
        from src.ui.virtualconsole import vc_fernbedienung as vf
        from src.web.vc_remote import SICHERE_TASTEN
        b = self._taste(A.VJ_PALETTE, vj_palette="x")
        self.assertIn(A.VJ_PALETTE, vf._harmlose_tastenaktionen())
        self.assertNotIn(A.VJ_PALETTE.value, SICHERE_TASTEN)
        self.assertEqual(vf._halteart(b), "tippen")

    def test_manifest(self):
        from src.core.capability.manifest import build_manifest
        m = build_manifest()
        txt = repr(m)
        self.assertIn("VjPalette", txt)
        self.assertIn("src.core.vj.paletten", txt)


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

    def test_fang_wie_clip_start(self):
        P.speichern(Palette("Gruen", PaletteType.SCREEN, {"vj_clip": 2}))
        b = self._taste(A.VJ_PALETTE, vj_palette="Gruen", vj_bereiche=[0])

        def lauf(r, bei):
            bei(0.01)
            bei(1.0)
            b._trigger(True)
            b._trigger(False)
            bei(1.0)
            z = VA.zustand(self.state, self.fid, 0)
            self.assertEqual((z["aktiv"], z["wartet"]), (0, 2))
            self.assertAlmostEqual(z["rest"], 3.0, places=3)
            bei(4.0)
            z = VA.zustand(self.state, self.fid, 0)
            self.assertEqual((z["aktiv"], z["wartet"]), (2, None), "auf der Eins")
        self._uhr_lauf(lauf)

    def test_sofort(self):
        P.speichern(Palette("Rot", PaletteType.SCREEN, {"vj_clip": 1}))
        b = self._taste(A.VJ_PALETTE, vj_palette="Rot", vj_bereiche=[0], vj_sofort=True)

        def lauf(r, bei):
            bei(0.01)
            b._trigger(True)
            bei(1.0)
            self.assertEqual(VA.zustand(self.state, self.fid, 0)["aktiv"], 1)
        self._uhr_lauf(lauf)

    def test_blackout_gewinnt(self):
        """Palette schreibt nur Programmer-Werte — Blackout bleibt dunkel."""
        P.speichern(Palette("Weiss", PaletteType.SCREEN,
                            {"color_r": 255, "color_g": 255, "color_b": 255,
                             "vj_clip": 1}))
        self.state.set_programmer_value(self.fid, "intensity", 255)
        self.state.set_programmer_value(self.fid, "intensity#1", 255)
        self.state.output_manager.set_blackout(True)
        self.addCleanup(self.state.output_manager.set_blackout, False)
        VA.paletten_taste(self.state, "Weiss", [self.fid], [0], sofort=True)
        self.state._render_frame(0.02)
        bild = self.state.vj_ausgabe.renderer(self.fid).bild_rechnen()
        self.assertFalse(bild.pixel.any(), "Blackout bleibt schwarz")


class AnsichtTest(_Basis):

    def test_programmer_reiter_speichern_und_abrufen(self):
        from src.ui.vj.live_deck import BildschirmReiter
        with mock.patch.object(self.state, "get_selected_fids",
                               return_value=[self.fid]):
            r = BildschirmReiter(self.state)
            self.addCleanup(destroy_widget, r)
            r.resize(900, 500)
            r.show()
            QTest.qWaitForWindowExposed(r)
            r.neu_aufbauen()
            self._look_b1()
            leiste = r.paletten
            self.assertEqual(leiste.kacheln(), [])
            with mock.patch("src.ui.vj.paletten_leiste.speichern_dialog",
                            return_value=("Logo", list(P.STANDARD))):
                p = leiste.speichern_fragen()
            self.assertIsNotNone(p)
            self.assertNotIn("intensity", p.values)
            # Nur B1 hat Werte: leere Bereiche zaehlen nicht -> ein Look.
            self.assertEqual(p.values["vj_clip"], 2)
            self.assertTrue(_warte_bis(lambda: len(leiste.kacheln()) == 1))
            _bild(r, "programmer_reiter_paletten.png")
            self.state.clear_programmer()
            r._karte.knoepfe()[0].setChecked(False)      # nur B2..B4
            leiste.kacheln()[0].click()
            pr = self._prog()
            self.assertNotIn("vj_clip", pr)
            self.assertEqual(pr.get("vj_clip#1"), 2)
            self.assertIn("Werte auf 3 Bereiche", leiste.meldung.text())

    def test_visual_deck_look_als_palette(self):
        from src.ui.vj.live_deck import LiveDeckView
        live = LiveDeckView(self.state)
        self.addCleanup(destroy_widget, live)
        live.resize(1300, 800)
        live.show()
        QTest.qWaitForWindowExposed(live)
        live.neu_aufbauen()
        self.assertIsNone(live.look_als_palette("X"), "erst eine Spalte starten")
        live.spalte_starten(0)
        p = live.look_als_palette("Look 1")
        self.assertEqual(p.values, {"vj_clip": 1, "vj_overlay": 10})
        self.assertIn(p, P.liste())
        # „Als Palette speichern“ im Deck: aus dem Programmer.
        self.state.set_programmer_value(self.fid, "color_r", 7)
        q = live._paletten.speichern("Rotstich", ["farbe"])
        self.assertEqual(q.values, {"color_r": 7})
        _bild(live, "visual_deck_look_palette.png")


class LauncherLangdruckTest(_Basis):
    """VJ-18-Folgearbeit: Kacheln des VC-Clip-Launchers mit echtem Finger."""

    def _vc(self, plaetze=4, **extra):
        from PySide6.QtWidgets import QMenu
        from src.ui import ziehen_scrollen as zs
        from src.ui.virtualconsole.vc_canvas import VCCanvas
        from src.ui.vj import live_deck
        f = zs.einrichten(QApplication.instance())
        alt = f.aktiv
        f.aktiv = True
        self.addCleanup(setattr, f, "aktiv", alt)
        self.addCleanup(f._abbrechen)
        self.addCleanup(f._menue_aus)
        self.addCleanup(setattr, f, "_menue_schlucken", False)
        c = VCCanvas()
        self.addCleanup(destroy_widget, c)
        c.from_dict({"widgets": [
            {"type": "VCClipLauncher", "caption": "Clips", "x": 10, "y": 10,
             "w": 560, "h": 300, "vj_bereiche": [0], "plaetze": plaetze,
             **extra}]})
        if getattr(c, "_edit_mode", False):
            c.set_edit_mode(False)
        c.resize(800, 500)
        c.show()
        QTest.qWaitForWindowExposed(c)
        la = next(w for w in c.oberste_widgets() if type(w).__name__ == "VCClipLauncher")
        la.neu_aufbauen()
        QApplication.processEvents()
        menues = []

        class _Menue(QMenu):
            def exec(self, *a, **kw):          # nie blockierend
                menues.append([x.text() for x in self.actions()])

        p = mock.patch.object(live_deck, "QMenu", _Menue)
        p.start()
        self.addCleanup(p.stop)
        return c, la, menues

    def _finger(self, k, halten_s):
        win = k.window()
        geraet = getattr(type(self), "_geraet", None)
        if geraet is None:
            geraet = type(self)._geraet = QTest.createTouchDevice()
        pos = k.mapTo(win, QPoint(k.width() // 2, k.height() // 2))
        QTest.touchEvent(win, geraet).press(0, pos, win).commit()
        QApplication.processEvents()
        ende = time.monotonic() + halten_s
        unten = []
        while time.monotonic() < ende:
            QApplication.processEvents()
            unten.append(k.isDown())
            time.sleep(0.01)
        QTest.touchEvent(win, geraet).release(0, pos, win).commit()
        QApplication.processEvents()
        return unten

    def _wert(self):
        return self.state.get_programmer_value(self.fid, "vj_clip", head=0)

    def test_langdruck_oeffnet_bearbeiten_ohne_start(self):
        from src.ui import ziehen_scrollen as zs
        c, la, menues = self._vc()
        for i in (0, 2):                         # Rot (normal), Blau (toggle)
            with self.subTest(platz=i + 1):
                menues.clear()
                k = la.kacheln()[i]
                self.assertTrue(zs.lang_druck_menue_moeglich(k))
                with mock.patch("src.ui.vj.editor_view.oeffnen") as oeffnen:
                    self._finger(k, zs.LANG_MENUE_S + 0.4)
                    self.assertEqual(len(menues), 1, "genau ein Menue")
                    self.assertTrue(any("Bearbeiten" in t for t in menues[0]), menues)
                    k.bearbeiten.emit(k.kachel.platz)
                    oeffnen.assert_called_once()
                self.assertIn(self._wert(), (None, 0), "Langdruck startet nichts")
                self.assertFalse(k.isDown())

    def test_kurzer_tipp_startet(self):
        c, la, menues = self._vc()
        k = la.kacheln()[1]
        self._finger(k, 0.05)
        self.assertEqual(menues, [])
        self.assertTrue(_warte_bis(lambda: self._wert() == 2))

    def test_gate_halten_bleibt_gate(self):
        from src.ui import ziehen_scrollen as zs
        c, la, menues = self._vc()
        k = la.kacheln()[3]
        self.assertEqual(k.kachel.trigger, "gate")
        self.assertFalse(zs.lang_druck_menue_moeglich(k))
        werte = []
        win = k.window()
        geraet = QTest.createTouchDevice()
        pos = k.mapTo(win, QPoint(k.width() // 2, k.height() // 2))
        QTest.touchEvent(win, geraet).press(0, pos, win).commit()
        ende = time.monotonic() + zs.LANG_MENUE_S + 0.4
        while time.monotonic() < ende:
            QApplication.processEvents()
            werte.append(self._wert())
            time.sleep(0.01)
        QTest.touchEvent(win, geraet).release(0, pos, win).commit()
        QApplication.processEvents()
        self.assertEqual(menues, [], "Gate: Halten ist Bedienung")
        self.assertEqual(werte[-1], 4, "laeuft, solange gehalten")
        self.assertTrue(_warte_bis(lambda: self._wert() in (None, 0)))

    def test_touch_sperre_und_bearbeiten_modus_ohne_menue(self):
        from src.ui import ziehen_scrollen as zs
        from src.ui.virtualconsole.vc_widget import VCWidget
        c, la, menues = self._vc()
        k = la.kacheln()[0]
        alt = VCWidget.input_locked
        VCWidget.input_locked = True
        try:
            self.assertFalse(zs.lang_druck_menue_moeglich(k))
            self._finger(k, zs.LANG_MENUE_S + 0.4)
            self.assertEqual(menues, [])
            self.assertIn(self._wert(), (None, 0))
        finally:
            VCWidget.input_locked = alt
        la.set_edit_mode(True)
        self.assertFalse(k.lang_druck_menue_erlaubt(), "Bearbeiten-Modus: Widget ziehen")
        la.set_edit_mode(False)
        self.assertTrue(k.lang_druck_menue_erlaubt())

    def test_kiosk_ohne_menue(self):
        """Pruefung VJ-19: im Kiosk (UI-96) kein Weg in den Editor — weder
        Finger noch Rechtsklick; der Tipp startet weiter."""
        from PySide6.QtGui import QContextMenuEvent
        from src.ui import ziehen_scrollen as zs
        c, la, menues = self._vc()
        c.set_kiosk(True)
        self.addCleanup(c.set_kiosk, False)
        k = la.kacheln()[1]
        self.assertFalse(zs.lang_druck_menue_moeglich(k))
        QApplication.sendEvent(k, QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, QPoint(5, 5), k.mapToGlobal(QPoint(5, 5))))
        self.assertEqual(menues, [])
        with mock.patch("src.ui.vj.editor_view.oeffnen") as oeffnen:
            la.clip_bearbeiten(2)
            oeffnen.assert_not_called()
        self._finger(k, 0.05)
        self.assertTrue(_warte_bis(lambda: self._wert() == 2))

    def test_rechtsklick_maus(self):
        from PySide6.QtGui import QContextMenuEvent
        from src.ui.virtualconsole.vc_widget import VCWidget
        c, la, menues = self._vc()
        k = la.kacheln()[0]
        ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5),
                               k.mapToGlobal(QPoint(5, 5)))
        QApplication.sendEvent(k, ev)
        self.assertEqual(len(menues), 1)
        alt = VCWidget.input_locked
        VCWidget.input_locked = True
        self.addCleanup(setattr, VCWidget, "input_locked", alt)
        QApplication.sendEvent(k, QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, QPoint(5, 5), k.mapToGlobal(QPoint(5, 5))))
        self.assertEqual(len(menues), 1, "gesperrt: kein Menue")
        _bild(la, "launcher.png")


class MehrBereichRestTest(_Basis):
    """VJ-19 Rest: leere Bereiche einer Mehr-Bereich-Palette bleiben leer —
    auch am Ende und wenn nur ein Bereich Werte hat. Leer = unveraendert
    lassen, nie nullen."""

    def _vorbelegen(self, wert=5):
        for k in range(4):
            self.state.set_programmer_value(
                self.fid, "vj_clip" if k == 0 else f"vj_clip#{k}", wert)

    def test_ein_belegter_bereich_bleibt_ein_look(self):
        """Wie bisher (Programmer-Reiter): nur B1 belegt = Ein-Bereich-Look,
        der auf jeden Bildschirm/Bereich passt."""
        self.state.set_programmer_value(self.fid, "vj_clip", 1)
        z = P.ziele(self.state, [self.fid])
        p = P.aus_programmer(self.state, "NurB1", z, ["clip"])
        self.assertEqual(p.values, {"vj_clip": 1})

    def test_leerer_bereich_dazwischen_bleibt_unveraendert(self):
        self.state.set_programmer_value(self.fid, "vj_clip", 1)
        self.state.set_programmer_value(self.fid, "vj_clip#3", 3)
        z = P.ziele(self.state, [self.fid])
        p = P.aus_programmer(self.state, "B1B4", z, ["clip"])
        self.assertEqual(P.bereichs_werte(p), [{"vj_clip": 1}, {}, {}, {"vj_clip": 3}])
        self.state.clear_programmer()
        self._vorbelegen(5)
        b = P.anwenden(self.state, p, z)
        pr = self._prog()
        self.assertEqual((pr["vj_clip"], pr["vj_clip#1"], pr["vj_clip#2"],
                          pr["vj_clip#3"]), (1, 5, 5, 3), "leer = unveraendert")
        self.assertEqual((b.gesetzt, b.ausgelassen), (2, 0))

    def test_leere_bereiche_am_ende(self):
        self.state.set_programmer_value(self.fid, "vj_clip", 1)
        self.state.set_programmer_value(self.fid, "vj_clip#1", 2)
        z = P.ziele(self.state, [self.fid])
        p = P.aus_programmer(self.state, "B1B2", z, ["clip"])
        self.assertEqual(P.bereichs_werte(p), [{"vj_clip": 1}, {"vj_clip": 2}, {}, {}])
        self.state.clear_programmer()
        self._vorbelegen(9)
        P.anwenden(self.state, p, z)
        pr = self._prog()
        self.assertEqual((pr["vj_clip"], pr["vj_clip#1"], pr["vj_clip#2"],
                          pr["vj_clip#3"]), (1, 2, 9, 9),
                         "B3/B4 bekamen frueher B1/B2 (j mod 2)")
        self.state.clear_programmer()
        P.anwenden(self.state, p, z)
        self.assertNotIn("vj_clip#2", self._prog(), "nie genullt")
        self.assertNotIn("vj_clip#3", self._prog())

    def test_zaehler_nie_im_programmer(self):
        p = Palette("Z", PaletteType.SCREEN,
                    {"color_r@0": 7, "vj_bereiche": 3})
        P.anwenden(self.state, p, P.ziele(self.state, [self.fid]))
        pr = self._prog()
        self.assertFalse([k for k in pr if k.startswith("vj_bereiche")], pr)
        self.assertEqual(pr.get("color_r"), 7)
        self.assertNotIn("color_r#1", pr)
        self.assertEqual(pr.get("color_r#3"), 7, "Ziel 4 = Bereich 4 mod 3 = B1")
        self.assertFalse([k for k in pr if k.startswith("intensity")],
                         "Farbe zieht nie den Dimmer")

    def test_alte_palette_ohne_zaehler(self):
        alt = Palette("Alt", PaletteType.SCREEN, {"vj_clip@0": 1, "vj_clip@1": 2})
        self.assertEqual(P.bereichs_werte(alt), [{"vj_clip": 1}, {"vj_clip": 2}])
        kaputt = Palette("K", PaletteType.SCREEN, {"vj_clip": 3, "vj_bereiche": "x"})
        self.assertEqual(P.bereichs_werte(kaputt), [{"vj_clip": 3}])
        gleich = P.werte_als_palette([{"vj_clip": 1}, {"vj_clip": 1}])
        self.assertEqual(gleich, {"vj_clip": 1}, "gleiche Bereiche bleiben einfach")

    def test_alt_show_und_rundreise_mit_zaehler(self):
        import tempfile
        from src.core.show.show_file import load_show, save_show
        with tempfile.TemporaryDirectory(prefix="lightos_vj19r_") as tmp:
            # Alt-Show: Mehr-Bereich-Palette im alten Format (ohne Zaehler).
            P.speichern(Palette("Alt", PaletteType.SCREEN,
                                {"vj_clip@0": 1, "vj_clip@1": 2}))
            alt = os.path.join(tmp, "alt.lshow")
            save_show(alt)
            get_palette_manager().from_dict({})
            ok, msg = load_show(alt)
            self.assertTrue(ok, msg)
            self.assertEqual(P.finden("Alt").values, {"vj_clip@0": 1, "vj_clip@1": 2})
            self.state.clear_programmer()
            P.anwenden(self.state, P.finden("Alt"), P.ziele(self.state, [self.fid]))
            pr = self._prog()
            self.assertEqual((pr["vj_clip"], pr["vj_clip#1"], pr["vj_clip#2"],
                              pr["vj_clip#3"]), (1, 2, 1, 2), "alt wie bisher")
            # Neu: Zaehler reist mit.
            P.speichern(Palette("Neu", PaletteType.SCREEN,
                                {"vj_clip@0": 1, "vj_bereiche": 4}))
            neu = os.path.join(tmp, "neu.lshow")
            save_show(neu)
            get_palette_manager().from_dict({})
            ok, msg = load_show(neu)
            self.assertTrue(ok, msg)
            self.assertEqual(P.finden("Neu").values, {"vj_clip@0": 1, "vj_bereiche": 4})


class PalettenReiterTest(_Basis):
    """VJ-19 Rest: Reiter „Bildschirm“ in der Paletten-Ansicht."""

    def _seite(self):
        from src.ui.views.palette_view import PaletteView
        v = PaletteView()
        self.addCleanup(destroy_widget, v)
        seite = next(s for s in v._pages if s.ptype == PaletteType.SCREEN)
        return v, seite

    def _namen(self, seite):
        from src.ui.views.palette_view import PaletteButton
        QApplication.processEvents()
        return sorted(b.palette.name
                      for b in seite._grid_widget.findChildren(PaletteButton))

    def test_reiter_vorhanden_mit_leerzustand(self):
        from PySide6.QtWidgets import QTabWidget
        from src.ui.views.palette_view import LEER_TEXT_BILDSCHIRM
        v, seite = self._seite()
        tabs = v.findChild(QTabWidget)
        namen = [tabs.tabText(i) for i in range(tabs.count())]
        self.assertIn("Bildschirm", namen)
        self.assertEqual(namen[:5], ["Farben", "Position", "Beam", "Effekte", "Laser"],
                         "bestehende Reiter unveraendert")
        self.assertEqual(seite._leer_hinweis.text(), LEER_TEXT_BILDSCHIRM)

    def test_umbenennen_und_loeschen(self):
        from PySide6.QtWidgets import QInputDialog
        pal = P.speichern(Palette("Logo", PaletteType.SCREEN, {"vj_clip": 2},
                                  folder=P.ORDNER))
        laser = Palette("L", PaletteType.LASER, {"laser_pattern": 1})
        get_palette_manager().add(laser)
        taste = self._taste(A.VJ_PALETTE, vj_palette="Logo")
        v, seite = self._seite()
        self.assertEqual(self._namen(seite), ["Logo"], "nur Bildschirm-Paletten")
        with mock.patch.object(QInputDialog, "getText", return_value=("Logo 2", True)):
            seite._rename(pal)
        self.assertIsNone(P.finden("Logo"))
        self.assertIs(P.finden("Logo 2"), pal)
        self.assertEqual(taste.vj_palette, "Logo 2", "VC-Taste zieht mit")
        # Doppelter Name wird eindeutig gemacht.
        P.speichern(Palette("Blau", PaletteType.SCREEN, {"color_b": 255}))
        with mock.patch.object(QInputDialog, "getText", return_value=("Blau", True)):
            seite._rename(pal)
        self.assertEqual(pal.name, "Blau (2)")
        # Loeschen: weg aus Manager und Reiter, Laser-Palette bleibt.
        seite._loeschen(pal)
        self.assertEqual([p.name for p in P.liste()], ["Blau"])
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertEqual(self._namen(seite), ["Blau"])
        self.assertIn(laser, get_palette_manager().get_all())
        seite._loeschen(pal)                     # zweimal: kein Fehler
        taste._trigger(True)
        taste._trigger(False)
        self.assertNotIn("vj_clip", self._prog(), "Taste ohne Palette tut nichts")

    def test_kachel_wendet_auf_gewaehlten_bildschirm_an(self):
        from src.ui.views.palette_view import PaletteButton
        P.speichern(Palette("Gruen", PaletteType.SCREEN, {"color_g": 200}))
        v, seite = self._seite()
        knopf = next(b for b in seite._grid_widget.findChildren(PaletteButton)
                     if b.palette.name == "Gruen")
        from src.ui import ziehen_scrollen as zs
        self.assertTrue(zs.lang_druck_menue_moeglich(knopf),
                        "am Finger: Langdruck oeffnet Umbenennen/Loeschen")
        with mock.patch.object(seite, "_target_fids", return_value=[self.fid]):
            seite._apply(knopf.palette)
        pr = self._prog()
        self.assertEqual((pr.get("color_g"), pr.get("color_g#3")), (200, 200))
        self.assertFalse([k for k in pr if k.startswith("intensity")])

    def test_neu_aufzeichnen_im_bildschirm_ordner(self):
        from PySide6.QtWidgets import QInputDialog
        self._look_b1()
        v, seite = self._seite()
        with mock.patch.object(QInputDialog, "getText", return_value=("Neu", True)), \
                mock.patch.object(seite, "_target_fids", return_value=[self.fid]), \
                mock.patch.object(seite, "_nur_weiss", return_value=False):
            seite._record_new()
        p = P.finden("Neu")
        self.assertIsNotNone(p)
        self.assertEqual(p.folder, P.ORDNER)
        self.assertNotIn("intensity", p.values, "nie Master, Standard ohne Dimmer")


class LauncherPalettenZeileTest(LauncherLangdruckTest):
    """VJ-19 Rest: Paletten-Zeile im VC-Clip-Launcher."""

    # Die geerbten Langdruck-Tests laufen hier nicht doppelt.
    test_langdruck_oeffnet_bearbeiten_ohne_start = None
    test_kurzer_tipp_startet = None
    test_gate_halten_bleibt_gate = None
    test_touch_sperre_und_bearbeiten_modus_ohne_menue = None
    test_kiosk_ohne_menue = None
    test_rechtsklick_maus = None

    def setUp(self):
        super().setUp()
        P.speichern(Palette("Rotstich", PaletteType.SCREEN,
                            {"color_r": 7, "vj_clip": 2}))

    def test_aus_per_standard_und_alte_layouts(self):
        c, la, _m = self._vc()
        self.assertFalse(la.paletten_zeile)
        self.assertEqual(la.paletten_knoepfe(), [])
        self.assertNotIn("paletten_zeile", la.to_dict(), "byte-gleich ohne Zeile")
        la.paletten_zeile = True
        self.assertTrue(la.to_dict()["paletten_zeile"])

    def test_finger_tipp_ruft_anwenden(self):
        c, la, _m = self._vc(paletten_zeile=True)
        knoepfe = la.paletten_knoepfe()
        self.assertEqual([b.text() for b in knoepfe], ["Rotstich"])
        aufrufe = []
        orig = P.anwenden

        def zaehlen(*a, **kw):
            aufrufe.append(a)
            return orig(*a, **kw)
        with mock.patch.object(P, "anwenden", side_effect=zaehlen):
            self._finger(knoepfe[0], 0.05)
            self.assertTrue(_warte_bis(lambda: bool(aufrufe)))
        self.assertEqual(aufrufe[0][1].name, "Rotstich")
        self.assertEqual(aufrufe[0][2], [(self.fid, 0)], "nur Bereiche des Launchers")
        pr = self._prog()
        self.assertEqual((pr.get("color_r"), pr.get("vj_clip")), (7, 2))
        self.assertNotIn("color_r#1", pr)
        self.assertFalse([k for k in pr if k.startswith("intensity")])

    def test_maus_klick_und_sperren(self):
        from PySide6.QtCore import Qt
        from src.ui.virtualconsole.vc_widget import VCWidget
        c, la, _m = self._vc(paletten_zeile=True)
        b = la.paletten_knoepfe()[0]
        QTest.mouseClick(b, Qt.MouseButton.LeftButton)
        self.assertEqual(self._prog().get("color_r"), 7)
        self.state.clear_programmer()
        alt = VCWidget.input_locked
        VCWidget.input_locked = True
        try:
            self.assertIsNone(la.palette_abrufen("Rotstich"))
        finally:
            VCWidget.input_locked = alt
        la.set_edit_mode(True)
        self.assertIsNone(la.palette_abrufen("Rotstich"))
        self.assertTrue(b.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        la.set_edit_mode(False)
        self.assertNotIn("color_r", self._prog())
        self.assertIsNone(la.palette_abrufen("gibt es nicht"))

    def test_neue_palette_erscheint_und_touch_groesse(self):
        from src.ui.vj import live_deck
        c, la, _m = self._vc(paletten_zeile=True)
        P.speichern(Palette("Blau", PaletteType.SCREEN, {"color_b": 255}))
        self.assertTrue(_warte_bis(lambda: len(la.paletten_knoepfe()) == 2))
        with mock.patch.object(live_deck, "_touch", return_value=True):
            la.neu_aufbauen()
        for b in la.paletten_knoepfe():
            self.assertGreaterEqual(b.minimumHeight(), 44)
            self.assertGreaterEqual(b.minimumWidth(), 44)
        _bild(la, "launcher_paletten_zeile.png")

    def test_neue_palette_laesst_gehaltenes_gate_nicht_los(self):
        """Pruefung: eine neue/umbenannte Palette baut nur die Paletten-Zeile
        neu — ein gerade gehaltenes Gate im Raster bleibt gehalten."""
        c, la, _m = self._vc(paletten_zeile=True)
        k = la.kacheln()[3]
        self.assertEqual(k.kachel.trigger, "gate")
        la._druck(k, 0, True)
        self.assertEqual(self._wert(), 4)
        P.speichern(Palette("Blau", PaletteType.SCREEN, {"color_b": 255}))
        self.assertTrue(_warte_bis(lambda: len(la.paletten_knoepfe()) == 2))
        self.assertIn(k, la.kacheln(), "Raster nicht neu gebaut")
        self.assertEqual(self._wert(), 4, "Gate haelt weiter")
        la._druck(k, 0, False)
        self.assertIn(self._wert(), (None, 0))


if __name__ == "__main__":
    unittest.main()
