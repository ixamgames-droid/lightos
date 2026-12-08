"""FM-86 — „Layer +" uebernimmt die Geraete in nachvollziehbarer Reihenfolge.

Befund (Finger-Probe Sitzung B zu FM-79): vier PARs gewaehlt, „Layer +" legte
den Effekt mit den Geraete-IDs 2, 4, 3, 1 an.

Entscheidung: „Layer +" nimmt die Auswahl-Reihenfolge des Programmers
(``AppState.selected_fids``), genau wie EFX, Faecher und Matrix — die
Reihenfolge ist dort Bedeutung (Phasen-Index je Geraet). Falsch war die
QUELLE: das Gummiband der 2D-Buehne lieferte die Treffer in der
Reihenfolge der Positions-Tabelle (gespeicherte 2D-, uebernommene 3D-,
Auto-Positionen gemischt). Ein Rahmen hat keine Klick-Reihenfolge, also
kommen seine Treffer jetzt nach Geraetenummer.

Offscreen, Wegwerf-Show, frische Bibliothek.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402


def _app():
    return QApplication.instance() or QApplication([])


# Positions-Tabelle in der Reihenfolge, die B gesehen hat: 2, 4, 3, 1
# (z. B. 2 und 4 mit gespeicherter 2D-Position, 3 aus dem 3D-Visualizer,
# 1 aus dem Auto-Layout). Raeumlich liegen sie von links nach rechts 1..4.
_POSITIONEN = {2: (200.0, 100.0), 4: (400.0, 100.0),
               3: (300.0, 100.0), 1: (100.0, 100.0)}


def _maus(c, art, x, y, mod=Qt.KeyboardModifier.NoModifier):
    ev = QMouseEvent(art, QPointF(x, y), QPointF(x, y), Qt.MouseButton.LeftButton,
                     Qt.MouseButton.LeftButton, mod)
    if art == QEvent.Type.MouseButtonPress:
        c.mousePressEvent(ev)
    elif art == QEvent.Type.MouseMove:
        c.mouseMoveEvent(ev)
    else:
        c.mouseReleaseEvent(ev)


class LayerReihenfolgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()
        from _fixture_quelle import frische_library
        cls._eng = frische_library(cls)

    def setUp(self):
        from src.core.show.show_file import reset_show
        from src.core.app_state import get_state
        from src.core.database.models import PatchedFixture, FixtureProfile
        from sqlalchemy import select
        from sqlalchemy.orm import Session
        import src.ui.views.snap_file_panel as sfp

        reset_show()
        self.state = get_state()
        with Session(self._eng) as s:
            pid = int(s.execute(select(FixtureProfile.id)).scalars().first())
        for fid in (1, 2, 3, 4):
            self.state.add_fixture(PatchedFixture(
                fid=fid, label=f"PAR {fid}", fixture_profile_id=pid,
                mode_name="x", universe=1, address=1 + (fid - 1) * 10,
                channel_count=4, fixture_type="par"), undoable=False)

        self._alt_info = QMessageBox.information
        self._alt_warn = QMessageBox.warning
        QMessageBox.information = staticmethod(lambda *a, **k: 0)
        QMessageBox.warning = staticmethod(lambda *a, **k: 0)
        self.addCleanup(setattr, QMessageBox, "information", self._alt_info)
        self.addCleanup(setattr, QMessageBox, "warning", self._alt_warn)

        self.dialoge: list = []
        self._alt_ausfuehren = sfp.dialog_hilfe.ausfuehren

        def _erfassen(dlg):
            self.dialoge.append(dlg)
            return 0
        sfp.dialog_hilfe.ausfuehren = _erfassen
        self.addCleanup(setattr, sfp.dialog_hilfe, "ausfuehren", self._alt_ausfuehren)

        self.panel = sfp.SnapFilePanel()
        self.addCleanup(self.panel.deleteLater)

    def tearDown(self):
        for d in self.dialoge:
            d.close()
            d.deleteLater()
        self.state.set_selected_fids([])
        _app().processEvents()

    # ── Helfer ────────────────────────────────────────────────────────────
    def _buehne(self):
        from src.ui.views.live_view import StageCanvas
        c = StageCanvas()
        self.addCleanup(c.deleteLater)
        c.set_zoom(1.0)
        c._positions = dict(_POSITIONEN)
        self.assertEqual(list(c._positions), [2, 4, 3, 1])   # Vorbedingung
        # wie LiveView._on_canvas_selection_changed: Buehne -> globale Auswahl
        c.selection_changed.connect(
            lambda: self.state.set_selected_fids(list(c._selected_fids)))
        return c

    def _rahmen(self, c, x1, x2, mod=Qt.KeyboardModifier.NoModifier):
        _maus(c, QEvent.Type.MouseButtonPress, x1, 40, mod)
        _maus(c, QEvent.Type.MouseMove, (x1 + x2) / 2, 120, mod)
        _maus(c, QEvent.Type.MouseMove, x2, 160, mod)
        _maus(c, QEvent.Type.MouseButtonRelease, x2, 160, mod)

    def _layer_plus(self):
        from src.core.engine.function_manager import get_function_manager
        vorher = {f.id for f in get_function_manager().all()}
        knopf = next(b for b in self.panel._leisten_knoepfe if b.text() == "Layer +")
        knopf.click()
        neu = [f for f in get_function_manager().all()
               if f.id not in vorher and getattr(f, "is_layered_effect", False)]
        self.assertEqual(len(neu), 1)
        return neu[0]

    # ── Tests ─────────────────────────────────────────────────────────────
    def test_gummiband_waehlt_nach_geraetenummer(self):
        c = self._buehne()
        self._rahmen(c, 50, 450)
        self.assertEqual(c._selected_fids, [1, 2, 3, 4])
        self.assertEqual(self.state.get_selected_fids(), [1, 2, 3, 4])

    def test_layer_plus_nach_gummiband_geordnet(self):
        """Der Befund: 4 PARs per Rahmen, „Layer +" -> 1, 2, 3, 4 (nicht 2, 4, 3, 1)."""
        c = self._buehne()
        self._rahmen(c, 50, 450)
        eff = self._layer_plus()
        self.assertEqual(list(eff.fixture_ids), [1, 2, 3, 4])
        from src.ui.views.effect_layer_editor import EffectLayerEditor
        ed = self.dialoge[-1].findChildren(EffectLayerEditor)[0]
        self.assertEqual(ed._fixtures_edit.text().replace(" ", ""), "1,2,3,4")

    def test_gummiband_mit_umschalt_haengt_neue_geordnet_an(self):
        """Bestehende (angeklickte) Reihenfolge bleibt vorn, die neuen Treffer
        des Rahmens folgen nach Geraetenummer."""
        c = self._buehne()
        c._selected_fids = [3]
        self._rahmen(c, 50, 450, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(c._selected_fids, [3, 1, 2, 4])

    def test_einzeln_gewaehlte_reihenfolge_bleibt(self):
        """Gegenprobe (Entscheidung): wer Geraete einzeln in einer Reihenfolge
        waehlt, bekommt sie — wie bei EFX/Faecher (Phasen-Index je Geraet)."""
        self.state.set_selected_fids([3, 1, 4, 2])
        eff = self._layer_plus()
        self.assertEqual(list(eff.fixture_ids), [3, 1, 4, 2])

    def test_alt_show_behaelt_gespeicherte_reihenfolge(self):
        """Gespeicherte Effekte werden beim Laden NICHT umsortiert — die
        Reihenfolge ist dort Absicht (Phasen-Lauf)."""
        from src.core.engine.function_manager import FunctionManager
        # Alt-Show-Abschnitt wie vor FM-86 geschrieben (von Hand, ohne
        # neuere Schluessel), in einen EIGENEN Manager geladen.
        alt_show = {"functions": [{
            "id": 7, "name": "Alt-Effekt", "type": "EFX",
            "fixture_ids": [2, 4, 3, 1], "target_attribute": "intensity",
            "base_value": 0.5, "layers": []}]}
        fm = FunctionManager()
        fm.from_dict(alt_show)
        geladen = [f for f in fm.all() if getattr(f, "is_layered_effect", False)]
        self.assertEqual(len(geladen), 1)
        self.assertEqual(list(geladen[0].fixture_ids), [2, 4, 3, 1])

def test_finger_rahmen_waehlt_nach_geraetenummer():
    """Am Finger (UI-117: langer Druck ins Leere, dann ziehen) gilt dasselbe."""
    import time
    from types import SimpleNamespace
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QScrollArea
    from src.ui import ziehen_scrollen as zs
    from src.ui.views.live_view import StageCanvas

    app = _app()
    dev = QTest.createTouchDevice()
    f = zs.einrichten(app)
    f.aktiv = True
    c = StageCanvas()
    fx = [SimpleNamespace(fid=i, universe=1, address=i, label=f"PAR-{i}",
                          fixture_type="PAR") for i in (1, 2, 3, 4)]
    c._state.get_patched_fixtures = lambda: list(fx)
    area = QScrollArea()
    try:
        c.world_w, c.world_h = 1200, 800
        c.set_zoom(1.0)
        c.snap_enabled = False
        area.setWidgetResizable(False)
        area.setWidget(c)
        area.resize(520, 320)
        area.show()
        app.processEvents()
        c._positions = dict(_POSITIONEN)
        c._verschiebung_uebernehmen = lambda fids: None
        c._selected_fids = []
        vp = area.viewport()
        start, ende = QPoint(50, 40), QPoint(450, 160)
        QTest.touchEvent(vp, dev).press(0, start, vp).commit()
        bis = time.monotonic() + zs.LANG_DRUCK_S + 0.05
        while time.monotonic() < bis:
            app.processEvents()
            time.sleep(0.01)
        for i in range(1, 7):
            QTest.touchEvent(vp, dev).move(0, start + (ende - start) * (i / 6), vp).commit()
        QTest.touchEvent(vp, dev).release(0, ende, vp).commit()
        app.processEvents()
        assert c._selected_fids == [1, 2, 3, 4]
    finally:
        f._geste = None
        c._state.__dict__.pop("get_patched_fixtures", None)
        area.close()
        area.deleteLater()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
