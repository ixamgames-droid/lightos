"""VIZ-116 — Klicktest-Befunde 2D-/3D-Ansicht (23.11.2026).

1. Eigene Profile (LED-Matrix-Assistent) reisen mit der Show: nach dem Laden
   auf einer Bibliothek OHNE das Profil bleibt das Geraet nicht dunkel. Eine
   Alt-Show ohne den neuen Block laedt unveraendert, die Bibliothek bleibt
   unberuehrt, wenn das Profil schon da ist.
2. Kleines Fenster: die Minimap blendet sich aus, die Zoom-Leiste wird
   kompakt statt in voller Laenge ueber der Buehne zu liegen.
3. Einpassen: wird der Rahmen „BÜHNE“ angeschnitten, kommt er ganz ins Bild.
4. Eine neu gepatchte Matrix landet unter dem Rig, nicht oben links; das
   2D-Symbol zeigt Bauform und Raster.
5. Ring-Vorschau im Assistenten ist ein Kranz, keine bildhohen Streifen.
6. Kosmetik: dicht beieinander liegende ausgewaehlte Geraete zeigen die
   Nummer statt ineinanderlaufender Namen; eine Statusmeldung vor dem ersten
   Zeigen des Fensters liegt nicht ueber den Feldern der Statusleiste.

Alles offscreen, Wegwerf-Show, frische Bibliothek (nie die echte fixtures.db).
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage, QPainter                  # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402
from sqlalchemy import func, select                                 # noqa: E402
from sqlalchemy.orm import Session                                  # noqa: E402

import pytest                                                       # noqa: E402
from _fixture_quelle import frische_library                         # noqa: E402
from _qt_lifecycle import destroy_all_top_level_widgets             # noqa: E402

from src.core import led_matrix as LM                               # noqa: E402


@pytest.fixture(autouse=True)
def _keine_fenster_uebrig():
    yield
    destroy_all_top_level_widgets(QApplication.instance())


def _app():
    return QApplication.instance() or QApplication([])


def _profil_zahl(eng) -> int:
    from src.core.database.models import FixtureProfile
    with Session(eng) as s:
        return int(s.execute(select(func.count(FixtureProfile.id))).scalar())


class _Basis(unittest.TestCase):

    def setUp(self):
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        _app()
        self.eng = frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        self.state = get_state()
        self.dir = tempfile.mkdtemp(prefix="viz116_")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def _matrix(self, modell, **kw):
        from src.core.database import fixture_db as fdb
        a = LM.MatrixAngaben(hersteller="Eigenbau", modell=modell, **kw)
        return fdb.create_user_profile(LM.profil_payload(a), engine=self.eng)


# ════════════════════════════════════════════════════════════════════════════
# 1. Eigene Profile in der Show
# ════════════════════════════════════════════════════════════════════════════

class EigeneProfileTest(_Basis):

    def _speichern_und_neue_bibliothek(self):
        from src.core.app_state import clear_channel_cache
        from src.core.show.show_file import reset_show, save_show
        pid_v = self._matrix("Vorhang Buehne", breite_px=16, hoehe_px=8,
                             bauform="vorhang")
        pid_r = self._matrix("Ring Buehne", breite_px=24, hoehe_px=1,
                             bauform="ring")
        LM.matrix_patchen(self.state, pid_v, start_universum=1)
        LM.matrix_patchen(self.state, pid_r, start_universum=2)
        pfad = os.path.join(self.dir, "eigen.lshow")
        save_show(pfad)
        reset_show()
        # anderer Rechner / Probelauf: frische Bibliothek OHNE die beiden
        self.eng = frische_library(self)
        clear_channel_cache()
        return pfad, pid_v, pid_r

    def test_show_traegt_eigene_profile(self):
        pfad, pid_v, pid_r = self._speichern_und_neue_bibliothek()
        with zipfile.ZipFile(pfad) as z:
            show = json.loads(z.read("show.json"))
        block = show.get("eigene_profile")
        self.assertIsInstance(block, list)
        self.assertEqual(sorted(e["profil_id"] for e in block), sorted([pid_v, pid_r]))
        ring = next(e["profil"] for e in block if e["profil_id"] == pid_r)
        self.assertEqual(ring["bauform"], "ring")
        self.assertEqual(ring["matrix"]["breite_px"], 24)

    def test_laden_ohne_profil_bleibt_nicht_dunkel(self):
        from src.core.app_state import get_channels_for_patched
        from src.core.database.models import FixtureProfile
        from src.core.show.show_file import (letzte_ladehinweise,
                                             letzte_ladeprobleme, load_show)
        pfad, _v, _r = self._speichern_und_neue_bibliothek()
        vorher = _profil_zahl(self.eng)
        ok, msg = load_show(pfad)
        self.assertTrue(ok, msg)
        probleme = " ".join(letzte_ladeprobleme())
        self.assertNotIn("DUNKEL", probleme)
        self.assertNotIn("steht nicht in der Geraetebibliothek", probleme)
        self.assertEqual(_profil_zahl(self.eng), vorher + 2)
        hinweise = " ".join(letzte_ladehinweise())
        self.assertIn("Vorhang Buehne", hinweise, "nie still angelegt")
        self.assertIn("Ring Buehne", hinweise)
        fx = self.state.get_patched_fixtures()
        self.assertEqual(len(fx), 2)
        with Session(self.eng) as s:
            for f in fx:
                p = s.get(FixtureProfile, f.fixture_profile_id)
                self.assertIsNotNone(p)
                self.assertEqual(p.name, f.fixture_name)
                self.assertEqual(p.source, "user")
        for f in fx:
            self.assertGreater(len(get_channels_for_patched(f)), 0, f.fixture_name)

    def test_zweites_laden_legt_nichts_doppelt_an(self):
        from src.core.show.show_file import letzte_ladeprobleme, load_show
        pfad, _v, _r = self._speichern_und_neue_bibliothek()
        load_show(pfad)
        zahl = _profil_zahl(self.eng)
        ok, msg = load_show(pfad)
        self.assertTrue(ok, msg)
        self.assertEqual(_profil_zahl(self.eng), zahl)
        self.assertFalse([p for p in letzte_ladeprobleme() if "Eigenbau" in p])

    def test_show_ohne_eigene_profile_bleibt_wie_bisher(self):
        from src.core.database.models import FixtureProfile, PatchedFixture
        from src.core.show.show_file import save_show
        with Session(self.eng) as s:
            p = s.execute(select(FixtureProfile).where(
                FixtureProfile.source == "builtin")).scalars().first()
            pid, name, n = p.id, p.name, int(p.modes[0].channel_count)
            mfr, mode = p.manufacturer.name, p.modes[0].name
        self.state.add_fixture(PatchedFixture(
            fid=1, label="PAR", fixture_profile_id=pid, mode_name=mode,
            universe=1, address=1, channel_count=n, manufacturer_name=mfr,
            fixture_name=name, fixture_type=p.fixture_type))
        pfad = os.path.join(self.dir, "builtin.lshow")
        save_show(pfad)
        with zipfile.ZipFile(pfad) as z:
            self.assertNotIn("eigene_profile", json.loads(z.read("show.json")))

    def test_alt_show_laedt_unveraendert(self):
        """Alt-Show (vor VIZ-116, ohne Block) mit einem fehlenden Eigenbau-
        Profil: laedt wie bisher, meldet laut, die Bibliothek bleibt gleich."""
        from src.core.show.show_file import letzte_ladeprobleme, load_show
        alt = {
            "version": "1.0", "name": "Alt",
            "patch": [{"fid": 1, "label": "Vorhang", "fixture_profile_id": 99999,
                       "mode_name": "Teil 1", "universe": 1, "address": 1,
                       "channel_count": 384, "manufacturer_name": "Eigenbau",
                       "fixture_name": "Gibt es nicht", "fixture_type": "matrix"}],
            "live_view": {"positions": {"1": [400.0, 300.0]}, "meta": {}},
        }
        pfad = os.path.join(self.dir, "alt.lshow")
        with zipfile.ZipFile(pfad, "w") as z:
            z.writestr("show.json", json.dumps(alt))
        vorher = _profil_zahl(self.eng)
        ok, msg = load_show(pfad)
        self.assertTrue(ok, msg)
        self.assertEqual(_profil_zahl(self.eng), vorher)
        self.assertEqual([f.fid for f in self.state.get_patched_fixtures()], [1])
        self.assertIn("DUNKEL", " ".join(letzte_ladeprobleme()))


# ════════════════════════════════════════════════════════════════════════════
# 2.–4. 2D-Ansicht
# ════════════════════════════════════════════════════════════════════════════

class _LiveViewBasis(_Basis):

    def _view(self, w, h):
        from src.ui.views.live_view import LiveView
        lv = LiveView()
        self.addCleanup(lv.deleteLater)
        lv.resize(w, h)
        lv.show()
        _app().processEvents()
        lv._position_minimap()
        return lv


class KleinesFensterTest(_LiveViewBasis):

    def test_minimap_weicht_im_kleinen_fenster(self):
        lv = self._view(700, 500)
        lv._btn_minimap.setChecked(True)
        lv._spalten_anwenden()
        lv._position_minimap()
        vp = lv._scroll.viewport()
        self.assertTrue(vp.width() < 560 or vp.height() < 400, (vp.width(), vp.height()))
        self.assertTrue(lv._minimap.isHidden(), "Karte laege ueber den Geraeten")
        self.assertTrue(lv._btn_minimap.isChecked(), "Schalter bleibt unberuehrt")
        lv.resize(1600, 1000)
        _app().processEvents()
        lv._position_minimap()
        self.assertFalse(lv._minimap.isHidden(), "gross genug -> Karte wieder da")

    def test_zoom_leiste_hoechstens_anteil_der_breite(self):
        from src.ui.views.live_view import ZOOM_LEISTE_ANTEIL
        lv = self._view(800, 560)
        lv._position_minimap()
        vp = lv._scroll.viewport()
        self.assertLessEqual(lv._zoom_overlay.width(),
                             vp.width() * ZOOM_LEISTE_ANTEIL + 1)
        for b in (lv._btn_zoom_out, lv._btn_zoom_in, lv._btn_fit):
            self.assertTrue(b.isVisibleTo(lv._zoom_overlay))


class EinpassenTest(_LiveViewBasis):

    def test_buehnenrahmen_ganz_im_bild(self):
        from PySide6.QtCore import QRectF
        lv = self._view(1200, 800)
        c = lv._canvas
        # Rig knapp unter der Buehne, rechts versetzt (wie im Klicktest)
        c._positions = {i: (500.0 + i * 60, 180.0 + (i % 2) * 120)
                        for i in range(8)}
        lv._fit_2d_to_fixtures(force=True)
        _app().processEvents()
        z = c.zoom
        sb_h, sb_v = lv._scroll.horizontalScrollBar(), lv._scroll.verticalScrollBar()
        vp = lv._scroll.viewport()
        sicht = QRectF(sb_h.value() / z, sb_v.value() / z,
                       vp.width() / z, vp.height() / z)
        br = c.buehnen_rechteck()
        self.assertTrue(sicht.contains(br), (sicht, br))
        for x, y in c._positions.values():
            self.assertTrue(sicht.contains(x, y))


class NeueMatrixTest(_LiveViewBasis):

    def test_neues_geraet_unter_dem_rig(self):
        from src.ui.views.live_view import _plaetze_neben_rig
        rig = [(500.0 + i * 90, 300.0) for i in range(5)]
        (x, y), = _plaetze_neben_rig(1, rig, 1200, 800)
        self.assertAlmostEqual(x, 680.0)
        self.assertAlmostEqual(y, 390.0)
        # unten kein Platz -> rutscht hoch, trifft kein Geraet
        rig = [(600.0, 740.0)]
        pl = _plaetze_neben_rig(3, rig, 1200, 800)
        for px, py in pl:
            self.assertTrue(60 <= px <= 1140 and 60 <= py <= 740)
            self.assertFalse(abs(px - 600) < 45 and abs(py - 740) < 45)

    def test_gepatchte_matrix_nicht_oben_links(self):
        from src.core.database.models import FixtureProfile, PatchedFixture
        with Session(self.eng) as s:
            p = s.execute(select(FixtureProfile).where(
                FixtureProfile.source == "builtin")).scalars().first()
            pid, name, n = p.id, p.name, int(p.modes[0].channel_count)
            mode, ft = p.modes[0].name, p.fixture_type
        for fid in (1, 2, 3):
            self.state.add_fixture(PatchedFixture(
                fid=fid, label=f"P{fid}", fixture_profile_id=pid, mode_name=mode,
                universe=1, address=1 + (fid - 1) * n, channel_count=n,
                fixture_name=name, fixture_type=ft))
        self.state.live_view_positions = {1: (500.0, 400.0), 2: (600.0, 400.0),
                                          3: (700.0, 400.0)}
        fids = LM.matrix_patchen(self.state, self._matrix(
            "Vorhang", breite_px=16, hoehe_px=8, bauform="vorhang"),
            start_universum=2)
        lv = self._view(1000, 700)
        lv._canvas._load_positions()
        x, y = lv._canvas._positions[fids[0]]
        self.assertAlmostEqual(x, 600.0)
        self.assertGreater(y, 400.0)

    def test_symbol_zeigt_bauform_und_raster(self):
        from src.ui.views.live_view import FixtureRenderer, matrix_glyph_raster
        self.assertEqual(matrix_glyph_raster({}), ("panel", 4, 4))
        self.assertEqual(matrix_glyph_raster(
            {"bauform": "vorhang", "spalten": 16, "zeilen": 8}), ("vorhang", 16, 8))
        self.assertEqual(matrix_glyph_raster(
            {"bauform": "ring", "spalten": 24, "zeilen": 1}), ("ring", 24, 1))
        self.assertEqual(matrix_glyph_raster(
            {"bauform": "vorhang", "spalten": 64, "zeilen": 32})[1:], (16, 16))

        def bild(mf):
            img = QImage(120, 120, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(QColor("#000000"))
            p = QPainter(img)
            FixtureRenderer.draw(p, "matrix", 60, 50, 60, QColor("#ff0000"), 255,
                                 "M", matrix_form=mf)
            p.end()
            return img

        ring = bild({"bauform": "ring", "spalten": 24, "zeilen": 1})
        vorhang = bild({"bauform": "vorhang", "spalten": 16, "zeilen": 8,
                        "breiteM": 2.0, "hoeheM": 1.0})
        self.assertNotEqual(ring, vorhang, "Ring und Vorhang sehen gleich aus")
        # Ring: die Mitte ist frei (kein Pixel), der Kranz leuchtet
        mitte = QColor(ring.pixel(60, 50))
        self.assertLess(mitte.red(), 100)
        # Vorhang 2:1 -> ueber und unter dem flachen Gehaeuse nichts
        self.assertEqual(QColor(vorhang.pixel(60, 50 - 26)).red(), 0)


# ════════════════════════════════════════════════════════════════════════════
# 5. Ring-Vorschau im Assistenten
# ════════════════════════════════════════════════════════════════════════════

class RingVorschauTest(_Basis):

    def test_ring_ist_ein_kranz(self):
        from src.ui.widgets.led_matrix_assistent import LedMatrixAssistent
        dlg = LedMatrixAssistent()
        self.addCleanup(dlg.deleteLater)
        dlg.cb_bauform.setCurrentIndex(dlg.cb_bauform.findData("ring"))
        dlg.sp_breite.setValue(24)
        dlg.sp_hoehe.setValue(1)
        dlg.sp_breite_cm.setValue(30)
        lbl = dlg._f_groesse.labelForField(dlg.sp_breite_cm)
        self.assertEqual(lbl.text(), "Durchmesser:")
        self.assertIn("entlang des Rings", dlg.lbl_abstand.text())
        self.assertNotIn("500", dlg.lbl_abstand.text())
        # wie das 3D (matrix_formen.js): Band = min(D/2, Hoehe) = 15 cm,
        # Pixelkreis-Radius 15 - 7.5 = 7.5 cm -> 2*pi*75 mm / 24 = 19.6 mm
        dlg.sp_hoehe_cm.setValue(50)
        self.assertIn("19.6 mm", dlg.lbl_abstand.text())
        v = dlg.vorschau
        img = v.grab().toImage()
        # Mitte frei (Hintergrund), statt eines bildhohen Streifens
        self.assertEqual(QColor(img.pixel(v.width() // 2, v.height() // 2)).name(),
                         "#11151a")
        x, y, _r = v.ring_platz(0, 0, 24, 1)
        self.assertNotEqual(QColor(img.pixel(int(x), int(y))).name(), "#11151a")
        # zurueck auf Panel: Beschriftung wieder wie bisher
        dlg.cb_bauform.setCurrentIndex(dlg.cb_bauform.findData("panel"))
        self.assertEqual(lbl.text(), "Fläche breit:")


if __name__ == "__main__":
    unittest.main()


# ════════════════════════════════════════════════════════════════════════════
# 6. Kosmetik: Beschriftungen, Listennamen, Statuszeile beim Start
# ════════════════════════════════════════════════════════════════════════════

class KosmetikTest(_LiveViewBasis):

    def _rig(self, labels):
        from src.core.database.models import FixtureProfile, PatchedFixture
        with Session(self.eng) as s:
            p = s.execute(select(FixtureProfile).where(
                FixtureProfile.source == "builtin")).scalars().first()
            pid, name, n = p.id, p.name, int(p.modes[0].channel_count)
            mode, ft = p.modes[0].name, p.fixture_type
        for i, lab in enumerate(labels, start=1):
            self.state.add_fixture(PatchedFixture(
                fid=i, label=lab, fixture_profile_id=pid, mode_name=mode,
                universe=1, address=1 + (i - 1) * n, channel_count=n,
                fixture_name=name, fixture_type=ft))

    def test_abstand_nur_unter_ausgewaehlten(self):
        from src.ui.views.live_view import abstaende_unter
        pos = {1: (100.0, 100.0), 2: (110.0, 100.0), 3: (400.0, 100.0)}
        self.assertEqual(abstaende_unter(pos, {1}), {1: 1e9})
        g = abstaende_unter(pos, {1, 3})
        self.assertAlmostEqual(g[1], 300.0)
        self.assertAlmostEqual(abstaende_unter(pos, {1, 2})[2], 10.0)
        self.assertEqual(abstaende_unter(pos, {7}), {})

    def _gezeichnete_labels(self, lv):
        from unittest import mock
        from src.ui.views import live_view as LVM
        gesehen = {}
        echt = LVM.FixtureRenderer.draw

        def spion(painter, rt, x, y, size, color, intensity, label, **kw):
            gesehen[(round(x), round(y))] = label
            return echt(painter, rt, x, y, size, color, intensity, label, **kw)

        c = lv._canvas
        img = QImage(c.size(), QImage.Format.Format_ARGB32_Premultiplied)
        with mock.patch.object(LVM.FixtureRenderer, "draw", staticmethod(spion)):
            c.render(img)
        return gesehen

    def test_ausgewaehlte_namen_laufen_nicht_ineinander(self):
        # Spider liegt (fast) auf dem PAR — Rahmen ueber beide waehlt beide aus.
        self._rig(["ZQ01424 1", "SPIDER14 1", "Einzelner Wash"])
        lv = self._view(1200, 800)
        c = lv._canvas
        c._positions = {1: (400.0, 400.0), 2: (404.0, 400.0), 3: (800.0, 400.0)}
        c._compute_label_gaps()
        c.zoom = 1.0
        c._selected_fids = [1, 2, 3]
        lab = self._gezeichnete_labels(lv)
        self.assertEqual(lab[(400, 400)], "1")
        self.assertEqual(lab[(404, 400)], "2")
        self.assertEqual(lab[(800, 400)], "Einzelner Wash",
                         "ein freistehendes ausgewaehltes Geraet zeigt seinen Namen")
        # Nur EINES ausgewaehlt -> es zeigt seinen Namen wie bisher
        c._selected_fids = [2]
        lab = self._gezeichnete_labels(lv)
        self.assertEqual(lab[(404, 400)], "SPIDER14 1")


class StatuszeileBeimStartTest(unittest.TestCase):

    def test_meldung_vor_dem_zeigen_verdeckt_nichts(self):
        from PySide6.QtWidgets import QLabel, QMainWindow
        from src.ui.main_window import StatusLeiste
        _app()
        w = QMainWindow()
        self.addCleanup(w.deleteLater)
        sb = StatusLeiste()
        w.setStatusBar(sb)
        lbl = QLabel("Enttec: nicht gefunden")
        sb.addWidget(lbl)
        sb.addPermanentWidget(QLabel("Ausgabe"))
        sb.showMessage("Show 'Rig' geladen", 60000)   # noch vor show()
        w.show()
        _app().processEvents()
        self.assertFalse(lbl.isVisible(), "Meldung und Feld lagen uebereinander")
        sb.clearMessage()
        _app().processEvents()
        self.assertTrue(lbl.isVisible(), "nach der Meldung kommt das Feld zurueck")
