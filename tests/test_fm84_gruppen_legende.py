"""FM-84: Klicktest-Befunde Gruppen.

1. Die „Farbe → Gerät"-Legende im Raster-Editor nahm die Reihenfolge, in der
   die Zellen in ``positions`` eingefuegt wurden; der Renderer (paintEvent) nimmt
   die Raster-Reihenfolge (``referenzierte_fids_in_grid_order``). Sobald beides
   auseinanderlief (z. B. nach dem Loeschen einer Untergruppe), zeigte die
   Legende fremde Farben. Hier: Geraet 2 wird ZUERST eingefuegt, liegt im Raster
   aber HINTER Geraet 1 — jede Legendenfarbe muss die Zellfarbe ihres Geraets sein.
3a. „+ Gruppe aus Auswahl" mit leerem Namen und OK meldet sich statt still nichts.

Headless (QT_QPA_PLATFORM=offscreen).
"""
from __future__ import annotations
import os
import re
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.app_state import get_state
from src.core.database.fixture_db import engine as fdb_engine, ensure_builtins
from src.core.database.models import PatchedFixture, FixtureProfile
from src.core.group_cells import referenzierte_fids_in_grid_order
from src.core.show.show_file import reset_show
from src.ui.views.fixture_group_view import FixtureGroupView, fixture_cell_color

import pytest as _pytest                                   # noqa: E402
from _qt_lifecycle import destroy_all_top_level_widgets    # noqa: E402


@_pytest.fixture(autouse=True)
def _no_leaked_widgets():
    yield
    destroy_all_top_level_widgets(QApplication.instance())


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _pid(short: str) -> int:
    with Session(fdb_engine()) as s:
        return int(s.execute(select(FixtureProfile.id).where(
            FixtureProfile.short_name == short)).scalar_one())


def _patch(state, fid, label, addr):
    state.add_fixture(PatchedFixture(
        fid=fid, label=label, fixture_profile_id=_pid("PARBAR4"),
        mode_name="12-Kanal 4×RGB", universe=1, address=addr, channel_count=12,
        manufacturer_name="Generic", fixture_name="LED PAR Bar 4×",
        fixture_type="led_bar"), undoable=False)


class LegendeFolgtRasterTest(unittest.TestCase):
    def setUp(self):
        _app()
        ensure_builtins()
        reset_show()
        st = get_state()
        for fid, label, addr in ((1, "Tor", 1), (2, "PAR1", 20), (3, "PAR2", 40)):
            _patch(st, fid, label, addr)
        self.view = FixtureGroupView()
        self.addCleanup(self.view.deleteLater)

    def test_legendenfarbe_gleich_zellfarbe(self):
        gw = self.view._grid_widget
        gw.positions.clear()
        gw.set_grid(6, 6)
        # Einfuegereihenfolge 3, 2, 1 — Raster-Reihenfolge 1, 2, 3.
        gw.place_fixture(3, 2, 0)
        gw.place_fixture(2, 1, 0)
        gw.place_fixture(1, 0, 0)
        self.view._highlight_group_members()
        txt = self.view._legend.text()
        paare = re.findall(r"background:(#[0-9a-fA-F]{6});[^<]*</span> ([^ &<]+)", txt)
        self.assertEqual(len(paare), 3, txt)
        renderer_order = referenzierte_fids_in_grid_order(
            {f"{c},{r}": v for (c, r), v in gw.positions.items()})
        fid_by_name = {"Tor": 1, "PAR1": 2, "PAR2": 3}
        for farbe, name in paare:
            self.assertEqual(
                farbe.lower(),
                fixture_cell_color(fid_by_name[name], None, renderer_order).name().lower(),
                f"Legende {name}")


class LeererGruppennameTest(unittest.TestCase):
    def test_leerer_name_gibt_hinweis(self):
        _app()
        from src.ui.views.live_view import LiveView
        lv = LiveView()
        self.addCleanup(lv.deleteLater)
        lv._canvas._selected_fids = [1]
        with patch("src.ui.views.live_view.QInputDialog.getText",
                   return_value=("   ", True)), \
                patch.object(lv, "create_group_from_selection") as cg:
            lv._on_create_group_clicked()
        cg.assert_not_called()
        self.assertIn("Namen", lv._lbl_selected.text())


if __name__ == "__main__":
    unittest.main()
