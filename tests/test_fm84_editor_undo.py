"""FM-84 (3b/3c/3e): Gruppen-Editor — Rueckfrage bei ungespeicherten Aenderungen
(Gruppenwechsel, Reiter, Sektion, Schliessen) und eigenes Rueckgaengig.

Headless (QT_QPA_PLATFORM=offscreen).
"""
from __future__ import annotations

import json
import os
import pathlib
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                          # noqa: E402
from PySide6.QtCore import QPoint, Qt, QTimer                                  # noqa: E402
from PySide6.QtTest import QTest                                       # noqa: E402
from PySide6.QtWidgets import (                                        # noqa: E402
    QApplication, QMainWindow, QMessageBox, QPushButton, QStackedWidget, QWidget)
from sqlalchemy.orm import Session                                     # noqa: E402

from src.core.app_state import get_state                               # noqa: E402
from src.core.database.models import FixtureGroup                      # noqa: E402
from src.core.show.show_file import reset_show                         # noqa: E402
from src.core.sync import SyncEvent, get_sync                          # noqa: E402
from src.ui import main_window as mw, touch_keyboard as tk             # noqa: E402
from src.ui.views import fixture_group_view as fgv                     # noqa: E402
from _qt_lifecycle import destroy_all_top_level_widgets                # noqa: E402

_app = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _aufraeumen():
    touch = tk.is_touch_mode()
    yield
    tk.setze_touch_modus(touch)
    destroy_all_top_level_widgets(QApplication.instance())


def _gruppe(name, cols=4, rows=2, pos=None) -> int:
    with Session(get_state()._show_engine) as s:
        g = FixtureGroup(name=name, cols=cols, rows=rows,
                         positions_json=json.dumps(pos or {}))
        s.add(g)
        s.commit()
        return g.id


def _db(gid):
    with Session(get_state()._show_engine) as s:
        g = s.get(FixtureGroup, gid)
        return g.name, g.cols, g.rows, json.loads(g.positions_json)


@pytest.fixture
def ed(monkeypatch):
    """Editor mit Gruppen A (gewaehlt) und B; Rueckfrage liefert ``antwort``."""
    reset_show()
    a = _gruppe("A", 4, 2, {"0,0": 1, "3,1": 2})
    b = _gruppe("B", 2, 2, {"0,0": 3})
    v = fgv.FixtureGroupView()
    v._reload_group_list(select_gid=a)
    merk = SimpleNamespace(v=v, a=a, b=b, fragen=0, antwort="zurueck")

    def frage():
        merk.fragen += 1
        return merk.antwort

    monkeypatch.setattr(fgv, "ohne_bildschirm", lambda: False)
    monkeypatch.setattr(v, "_frage_ungespeichert", frage)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    yield merk


def _waehle(e, gid):
    e.v._combo_group.setCurrentIndex(e.v._combo_group.findData(gid))


def _ziehe(e, von, nach):
    gw = e.v._grid_widget
    gw.positions[nach] = gw.positions.pop(von)
    gw.positions_changed.emit()


# ── 3b: Rueckfrage ──────────────────────────────────────────────────────────

def test_ohne_aenderung_keine_frage(ed):
    _waehle(ed, ed.b)
    assert ed.fragen == 0 and ed.v._current_group.id == ed.b


def test_hin_und_zurueck_ist_keine_aenderung(ed):
    _ziehe(ed, (0, 0), (1, 0))
    _ziehe(ed, (1, 0), (0, 0))
    _waehle(ed, ed.b)
    assert ed.fragen == 0


def test_gruppenwechsel_zurueck_behaelt_entwurf(ed):
    ed.v._spin_cols.setValue(6)                # nur die Rastergroesse
    _waehle(ed, ed.b)
    assert ed.fragen == 1
    assert ed.v._current_group.id == ed.a
    assert ed.v._combo_group.currentData() == ed.a
    assert ed.v._spin_cols.value() == 6 and _db(ed.a)[1] == 4


def test_gruppenwechsel_verwerfen(ed):
    ed.antwort = "verwerfen"
    _ziehe(ed, (0, 0), (1, 0))
    _waehle(ed, ed.b)
    assert ed.v._current_group.id == ed.b == ed.v._combo_group.currentData()
    assert ed.v._grid_widget.positions == {(0, 0): 3}
    assert _db(ed.a)[3] == {"0,0": 1, "3,1": 2}
    assert not ed.v.hat_aenderungen()


def test_gruppenwechsel_speichern(ed):
    ed.antwort = "speichern"
    _ziehe(ed, (0, 0), (1, 0))
    ed.v._spin_rows.setValue(3)
    _waehle(ed, ed.b)
    assert ed.v._current_group.id == ed.b == ed.v._combo_group.currentData()
    assert _db(ed.a) == ("A", 4, 3, {"1,0": 1, "3,1": 2})
    assert _db(ed.b)[3] == {"0,0": 3}


def test_neu_und_bearbeiten_fragen_auch(ed, monkeypatch):
    monkeypatch.setattr(fgv.QInputDialog, "getText", lambda *a, **k: ("Neu", True))
    from src.ui.widgets.group_edit_dialog import GroupEditDialog
    monkeypatch.setattr(GroupEditDialog, "exec", lambda _s: 0)   # ohne Fix nicht haengen
    _ziehe(ed, (0, 0), (1, 0))
    anzahl = ed.v._combo_group.count()
    ed.v._new_group()
    ed.v._edit_group()
    assert ed.fragen == 2 and ed.v._combo_group.count() == anzahl
    assert ed.v.hat_aenderungen()


def test_umbenennen_behaelt_entwurf(ed, monkeypatch):
    """Der Name schreibt sofort; frueher ging dabei das Raster still verloren."""
    monkeypatch.setattr(fgv.QInputDialog, "getText", lambda *a, **k: ("A2", True))
    _ziehe(ed, (0, 0), (1, 0))
    ed.v._rename_group()
    assert _db(ed.a)[0] == "A2" and ed.v._current_group.name == "A2"
    assert ed.v._grid_widget.positions[(1, 0)] == 1 and ed.v.hat_aenderungen()
    get_sync().emit(SyncEvent.PATCH_CHANGED, None)
    assert ed.v.hat_aenderungen()


def test_woanders_geaendert_gilt_die_show_entwurf_ueber_undo(ed):
    _ziehe(ed, (0, 0), (1, 0))
    with Session(get_state()._show_engine) as s:
        s.get(FixtureGroup, ed.a).positions_json = json.dumps({"2,0": 9})
        s.commit()
    get_sync().emit(SyncEvent.GROUP_CHANGED, None)
    assert ed.v._grid_widget.positions == {(2, 0): 9}
    ed.v._rueckgaengig()
    assert ed.v._grid_widget.positions[(1, 0)] == 1


def test_andere_show_verwirft_entwurf_und_verlauf(ed):
    _ziehe(ed, (0, 0), (1, 0))
    get_sync().emit(SyncEvent.SHOW_LOADED, None)
    assert not ed.v.hat_aenderungen() and not ed.v._undo_staende


def test_ohne_bildschirm_keine_frage(ed, monkeypatch):
    monkeypatch.setattr(fgv, "ohne_bildschirm", lambda: True)
    _ziehe(ed, (0, 0), (1, 0))
    assert ed.v.darf_verlassen() and ed.fragen == 0


@pytest.mark.parametrize("was,erwartet", [
    ("esc", "zurueck"), ("enter", "zurueck"),
    ("Speichern", "speichern"), ("Verwerfen", "verwerfen")])
def test_dialog_tasten_und_touch(was, erwartet):
    reset_show()
    _gruppe("A")
    tk.setze_touch_modus(True)
    v = fgv.FixtureGroupView()
    gesehen = {}

    def bedienen():
        box = QApplication.activeModalWidget()
        if not isinstance(box, QMessageBox):
            QTimer.singleShot(20, bedienen)
            return
        gesehen.update({b.text(): b for b in box.buttons()})
        assert all(b.minimumHeight() >= 44 for b in box.buttons())
        if was == "esc":
            QTest.keyClick(box, Qt.Key.Key_Escape)
        elif was == "enter":
            QTest.keyClick(box, Qt.Key.Key_Return)
        else:
            gesehen[was].click()

    QTimer.singleShot(0, bedienen)
    assert v._frage_ungespeichert() == erwartet
    assert set(gesehen) == {"Speichern", "Verwerfen", "Zurück"}


class _Fenster(QMainWindow):
    """Nur die FM-84-Wege des Hauptfensters um einen echten Editor."""
    _sektion_gewaehlt = mw.MainWindow._sektion_gewaehlt
    _switch_section = mw.MainWindow._switch_section
    _gruppen_editor_offen = mw.MainWindow._gruppen_editor_offen
    _gruppen_editor_klaeren = mw.MainWindow._gruppen_editor_klaeren
    _fixtures_reiter_gewechselt = mw.MainWindow._fixtures_reiter_gewechselt

    def __init__(self, editor):
        super().__init__()
        self._fixture_group_view = editor
        self._fixtures_tabs = mw._SubTabs()
        self._fixtures_tabs.addTab(QWidget(), "Patch")
        self._fixtures_tabs.addTab(editor, "Fixture-Gruppen")
        self._fixtures_tabs.currentChanged.connect(self._fixtures_reiter_gewechselt)
        self._fixtures_tabs.setCurrentIndex(1)
        self._stack = QStackedWidget()
        self._stack.addWidget(self._fixtures_tabs)
        self._stack.addWidget(QWidget())
        self._section_btns = [QPushButton("a", self), QPushButton("b", self)]
        for b in self._section_btns:
            b.setCheckable(True)
            b.setAutoExclusive(True)
        self._section_btns[0].setChecked(True)
        self.setCentralWidget(self._stack)


def test_reiterwechsel(ed):
    f = _Fenster(ed.v)
    f._fixtures_tabs.setCurrentIndex(0)
    f._fixtures_tabs.setCurrentIndex(1)
    assert ed.fragen == 0
    _ziehe(ed, (0, 0), (1, 0))
    f._fixtures_tabs.setCurrentIndex(0)
    assert ed.fragen == 1 and f._fixtures_tabs.currentIndex() == 1
    assert ed.v.hat_aenderungen()
    ed.antwort = "speichern"
    f._fixtures_tabs.setCurrentIndex(0)
    assert f._fixtures_tabs.currentIndex() == 0
    assert _db(ed.a)[3] == {"1,0": 1, "3,1": 2}


def test_sektionswechsel(ed):
    f = _Fenster(ed.v)
    _ziehe(ed, (0, 0), (1, 0))
    f._switch_section(1)
    assert ed.fragen == 1 and f._stack.currentIndex() == 0
    assert f._section_btns[0].isChecked() and not f._section_btns[1].isChecked()
    ed.antwort = "verwerfen"
    f._switch_section(1)
    assert f._stack.currentIndex() == 1 and not ed.v.hat_aenderungen()


def test_hauptfenster_ist_verdrahtet():
    """Schliessen, Neue Show, Öffnen, Demo, Sicherung; Sektionsknoepfe, Reiter."""
    q = pathlib.Path(mw.__file__).read_text(encoding="utf-8")
    assert q.count("if not self._gruppen_editor_klaeren():") == 5
    assert "idClicked.connect(self._sektion_gewaehlt)" in q
    assert "currentChanged.connect(self._fixtures_reiter_gewechselt)" in q


def test_schliessen_mit_zurueck_bricht_ab():
    ereignis = SimpleNamespace(ignoriert=False)
    ereignis.ignore = lambda: setattr(ereignis, "ignoriert", True)
    stub = SimpleNamespace(_visualizer_window=None,
                           _gruppen_editor_klaeren=lambda: False)
    mw.MainWindow.closeEvent(stub, ereignis)
    assert ereignis.ignoriert


# ── 3c: Rueckgaengig / Wiederholen ──────────────────────────────────────────

def test_undo_redo_zellen_und_groesse(ed):
    v, gw = ed.v, ed.v._grid_widget
    start = dict(gw.positions)
    _ziehe(ed, (0, 0), (1, 0))
    v._spin_cols.setValue(2)                   # kappt die Zelle (3,1)
    assert (3, 1) not in gw.positions
    v._rueckgaengig()
    assert gw.cols == 4 == v._spin_cols.value() and gw.positions[(3, 1)] == 2
    v._rueckgaengig()
    assert gw.positions == start and not v.hat_aenderungen()
    v._wiederholen()
    assert gw.positions[(1, 0)] == 1
    v._wiederholen()
    assert gw.cols == 2
    v._rueckgaengig()
    _ziehe(ed, (1, 0), (2, 0))                 # neuer Schritt verwirft Redo
    assert not v._redo_staende


def test_groesse_buendelt_und_grenze(ed):
    v = ed.v
    v.GROESSE_BUENDELN_S = 1e9
    for n in (5, 6, 7):
        v._spin_cols.setValue(n)
    assert len(v._undo_staende) == 1
    v._spin_rows.setValue(3)                   # anderes Feld = eigener Schritt
    assert len(v._undo_staende) == 2
    v.GROESSE_BUENDELN_S = 0
    for i in range(v.MAX_SCHRITTE + 10):
        v._spin_rows.setValue(4 + i % 2)
    assert len(v._undo_staende) == v.MAX_SCHRITTE


def test_groesse_hin_und_zurueck_verschluckt_keinen_schritt(ed):
    """4→5→4→5 nach einer Zellaenderung: zwei Schritte, nicht einer."""
    v = ed.v
    v.GROESSE_BUENDELN_S = 1e9
    _ziehe(ed, (0, 0), (1, 0))
    for n in (5, 4, 5):
        v._spin_cols.setValue(n)
    v._rueckgaengig()
    assert v._grid_widget.cols == 4 and (1, 0) in v._grid_widget.positions
    v._rueckgaengig()
    assert (0, 0) in v._grid_widget.positions


def test_verlauf_bleibt_nach_speichern_und_endet_beim_gruppenwechsel(ed):
    v = ed.v
    _ziehe(ed, (0, 0), (1, 0))
    v._save_group()
    assert not v.hat_aenderungen() and v._btn_undo.isEnabled()
    v._rueckgaengig()
    assert v.hat_aenderungen() and v._grid_widget.positions[(0, 0)] == 1
    ed.antwort = "verwerfen"
    _waehle(ed, ed.b)
    assert not v._btn_undo.isEnabled() and not v._btn_redo.isEnabled()


def test_block_einsetzen_ist_ein_schritt(ed):
    v, gw = ed.v, ed.v._grid_widget
    with Session(get_state()._show_engine) as s:
        uid = s.get(FixtureGroup, ed.b).uid
    vorher = v._stand()
    assert v._block_einsetzen(uid, 3, 0)       # Raster waechst mit
    assert gw.cols == 5 and len(v._undo_staende) == 1
    v._block_drehen(3, 0)
    v._block_aufteilen(3, 0)
    assert gw.positions[(4, 0)] == 3
    for _ in range(3):
        v._rueckgaengig()
    assert v._stand() == vorher


def test_undo_waehrend_verschieben_wirft_nicht(ed):
    gw = ed.v._grid_widget
    gw.resize(400, 200)                        # Zellen 100 x 100
    _ziehe(ed, (0, 0), (1, 0))
    QTest.mousePress(gw, Qt.MouseButton.LeftButton, pos=QPoint(150, 50))
    assert gw._drag_from == (1, 0)
    ed.v._rueckgaengig()
    QTest.mouseRelease(gw, Qt.MouseButton.LeftButton, pos=QPoint(250, 50))
    assert gw._drag_from is None and gw.positions[(0, 0)] == 1


def _fenster_mit_undo(ed):
    f = QMainWindow()
    rufe = []
    a = f.menuBar().addAction("Rückgängig")
    from src.ui import undo_kuerzel
    a.setShortcuts(undo_kuerzel.undo_folgen() + undo_kuerzel.redo_folgen())
    a.triggered.connect(lambda: rufe.append(1))
    mitte = QWidget()
    from PySide6.QtWidgets import QVBoxLayout
    lay = QVBoxLayout(mitte)
    lay.addWidget(ed.v)
    f.draussen = QPushButton("draussen")
    lay.addWidget(f.draussen)
    f.setCentralWidget(mitte)
    f.resize(1000, 700)
    f.show()
    f.activateWindow()
    assert QTest.qWaitForWindowActive(f, 5000)
    return f, rufe


def test_tasten_nur_mit_fokus_im_editor(ed):
    v, gw = ed.v, ed.v._grid_widget
    f, rufe = _fenster_mit_undo(ed)
    _ziehe(ed, (0, 0), (1, 0))
    f.draussen.setFocus()
    QTest.keyClick(f.draussen, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert rufe == [1] and (1, 0) in gw.positions      # globales Undo
    for ziel in (gw, v._fixture_list, v._spin_cols):
        ziel.setFocus()
        assert QApplication.focusWidget() is ziel
        QTest.keyClick(ziel, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert (0, 0) in gw.positions, ziel
        # nichts mehr da: trotzdem NICHT in den Verlauf der Show durchschlagen
        QTest.keyClick(ziel, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(ziel, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        assert (1, 0) in gw.positions, ziel
    QTest.keyClick(gw, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(gw, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier
                   | Qt.KeyboardModifier.ShiftModifier)
    assert (1, 0) in gw.positions and rufe == [1]


def test_strg_z_nach_pfeil_im_groessenfeld(ed):
    v = ed.v
    f, rufe = _fenster_mit_undo(ed)
    v._spin_cols.setFocus()
    QTest.keyClick(v._spin_cols, Qt.Key.Key_Up)
    assert v._grid_widget.cols == 5
    QTest.keyClick(v._spin_cols, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert v._grid_widget.cols == 4 == v._spin_cols.value() and not rufe


def test_finger_tipp_ins_raster_holt_fokus(ed):
    f, _rufe = _fenster_mit_undo(ed)
    f.draussen.setFocus()
    gw = ed.v._grid_widget
    from PySide6.QtGui import QPointingDevice
    geraet = QTest.createTouchDevice()
    assert geraet.type() == QPointingDevice.DeviceType.TouchScreen
    p = gw.rect().center()
    QTest.touchEvent(gw, geraet).press(0, p, gw)
    QTest.touchEvent(gw, geraet).release(0, p, gw)
    ende = time.monotonic() + 5
    while not gw.hasFocus() and time.monotonic() < ende:
        QTest.qWait(10)
    assert gw.hasFocus()


def test_knoepfe_touch_44():
    reset_show()
    tk.setze_touch_modus(True)
    v = fgv.FixtureGroupView()
    for b in (v._btn_undo, v._btn_redo):
        assert b.minimumHeight() >= 44


# ── 3e: Loeschfrage nennt die Verwendung ────────────────────────────────────

def test_loeschfrage_nennt_obergruppe(ed, monkeypatch):
    with Session(get_state()._show_engine) as s:
        uid = s.get(FixtureGroup, ed.a).uid
    _gruppe("Ober", 4, 2, {"0,0": f"g:{uid}@90"})
    texte = []

    def frage(_s, _t, text, *_a):
        texte.append(text)
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", frage)
    ed.v._delete_group()
    assert "Ober" in texte[0]
    _waehle(ed, ed.b)
    ed.v._delete_group()
    assert "Block" not in texte[1]
