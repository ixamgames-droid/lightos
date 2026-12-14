"""UI-150: Befunde der Finger-Probe am Raum-Pad (200 % Skalierung).

1. Ein neu angelegtes Pad (Werkzeugleiste) liegt im sichtbaren Bereich —
   auch wenn die Flaeche groesser ist als das Fenster.
2. Angewaehlt verdeckt die Auswahl-Marke den Titel nicht mehr („Raum-Pac“);
   ein zu langer Titel wird gekuerzt und steht ganz im Tooltip.
3. Im Einstellungsdialog zeigt eine nicht angehakte Listenzeile ein
   sichtbares leeres Kaestchen (App-Stylesheet: QAbstractItemView::indicator).
4. Eine alte Show mit Raum-Pad laedt unveraendert.
"""
from __future__ import annotations

import os
import time
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                        # noqa: E402
from PySide6.QtCore import QPoint, QRect, Qt                         # noqa: E402
from PySide6.QtGui import QColor                                     # noqa: E402
from PySide6.QtTest import QTest                                     # noqa: E402
from PySide6.QtWidgets import (QApplication, QDialog, QListWidget,   # noqa: E402
                               QWidget)

from src.ui import touch_keyboard                                    # noqa: E402
from src.ui.virtualconsole import vc_raumpad                         # noqa: E402
from src.ui.virtualconsole.vc_auswahl_marke import rahmen_dicke      # noqa: E402
from src.ui.virtualconsole.vc_raumpad import VCRaumPad               # noqa: E402
from src.ui.virtualconsole.vc_widget import VCWidget                 # noqa: E402

_app = QApplication.instance() or QApplication([])

from _qt_lifecycle import destroy_all_top_level_widgets              # noqa: E402


@pytest.fixture(autouse=True)
def _aufraeumen():
    alt_touch = touch_keyboard.is_touch_mode()
    alt_lock = VCWidget.input_locked
    alt_qss = _app.styleSheet()
    touch_keyboard.setze_touch_modus(False)
    yield
    touch_keyboard.setze_touch_modus(alt_touch)
    VCWidget.input_locked = alt_lock
    if _app.styleSheet() != alt_qss:
        _app.setStyleSheet(alt_qss)
    destroy_all_top_level_widgets(_app)


def _warte_bis(bedingung, sekunden: float = 3.0) -> bool:
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        QTest.qWait(20)
    return bedingung()


# ── 1: neues Pad liegt im sichtbaren Bereich ────────────────────────────────

def _kleine_view():
    from src.ui.views.virtual_console_view import VirtualConsoleView
    v = VirtualConsoleView()
    v.resize(1280, 760)
    v.show()
    v._btn_edit.setChecked(True)
    QApplication.processEvents()
    return v


def _im_fenster(v, w) -> bool:
    scroll = v._main_scroll
    vp = scroll.viewport()
    oben_links = w.mapTo(vp, QPoint(0, 0))
    return vp.rect().contains(QRect(oben_links, w.size()))


@pytest.mark.parametrize("touch", [False, True])
def test_neues_raumpad_liegt_im_sichtbaren_bereich(touch):
    touch_keyboard.setze_touch_modus(touch)
    v = _kleine_view()
    canvas = v._canvas
    # Ein Element weit draussen laesst die Flaeche ueber das Fenster wachsen
    canvas._add_widget("VCButton", QPoint(2400, 1600))
    canvas._update_content_extent()
    v._main_scroll._grow_widget()
    QApplication.processEvents()
    assert canvas.width() > v._main_scroll.viewport().width() * 2
    v._main_scroll.horizontalScrollBar().setValue(0)
    v._main_scroll.verticalScrollBar().setValue(0)
    QApplication.processEvents()

    for _ in range(3):
        v._add_widget("VCRaumPad")
        pads = [w for w in canvas.findChildren(VCRaumPad)]
        neu = pads[-1]
        assert _warte_bis(lambda: _im_fenster(v, neu)), (
            neu.geometry(), v._main_scroll.viewport().size(),
            v._main_scroll.verticalScrollBar().value())
    # nichts liegt uebereinander (VCB-52 bleibt erhalten)
    pads = canvas.findChildren(VCRaumPad)
    for i, a in enumerate(pads):
        for b in pads[i + 1:]:
            assert not a.geometry().intersects(b.geometry())


def test_neues_pad_rollt_mit_wenn_rechts_unten_gescrollt():
    v = _kleine_view()
    canvas = v._canvas
    canvas._add_widget("VCButton", QPoint(2400, 1600))
    canvas._update_content_extent()
    v._main_scroll._grow_widget()
    QApplication.processEvents()
    sb_h = v._main_scroll.horizontalScrollBar()
    sb_v = v._main_scroll.verticalScrollBar()
    sb_h.setValue(sb_h.maximum())
    sb_v.setValue(sb_v.maximum())
    QApplication.processEvents()
    v._add_widget("VCRaumPad")
    neu = canvas.findChildren(VCRaumPad)[-1]
    assert _warte_bis(lambda: _im_fenster(v, neu)), neu.geometry()


# ── 2: Titel nicht von der Auswahl verdeckt ──────────────────────────────────

def _pad(caption="Raum-Pad", breite=260, hoehe=240):
    eltern = QWidget()
    eltern.resize(breite + 40, hoehe + 40)
    p = VCRaumPad(caption)
    p.setParent(eltern)
    p.resize(breite, hoehe)
    p.move(20, 20)
    eltern.show()
    QApplication.processEvents()
    p._test_eltern = eltern              # Eltern sonst vom GC abgeraeumt
    return p


def _titel(p):
    p.grab()
    t = [x for x in p.gezeichnete_texte() if x[0] == "titel"]
    return t[0] if t else None


@pytest.mark.parametrize("touch", [False, True])
def test_titel_endet_vor_der_auswahl_marke(touch):
    touch_keyboard.setze_touch_modus(touch)
    p = _pad()
    p.set_selected(True) if hasattr(p, "set_selected") else setattr(p, "_selected", True)
    t = _titel(p)
    assert t is not None
    _art, br, _fl, text = t
    assert text == "Raum-Pad"                    # Standardgroesse: ganz lesbar
    # innerer Rand der Marke: Kontur rahmen_dicke() + 2 px ab Widget-Kante
    assert br.right() <= p.width() - (rahmen_dicke() + 2), (br, p.width())


def test_langer_titel_gekuerzt_und_im_tooltip():
    touch_keyboard.setze_touch_modus(True)
    p = _pad("Raum-Pad Bühne links hinten", breite=200)
    t = _titel(p)
    assert t is not None and t[3].endswith("…")
    assert "Raum-Pad Bühne links hinten" in p.toolTip()
    assert t[1].right() <= p.width() - (rahmen_dicke() + 2)


def test_kurzer_titel_nicht_im_tooltip():
    p = _pad()
    _titel(p)
    assert not p.toolTip().startswith("„")


# ── 3: leeres Kaestchen in Listenzeilen sichtbar ─────────────────────────────

def _app_qss(touch=False) -> str:
    from src.ui.haken_stil import haken_qss
    pfad = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "assets", "themes", "dark.qss")
    with open(pfad, encoding="utf-8") as f:
        return f.read() + "\n" + haken_qss(touch)


def _hell(c: QColor) -> bool:
    return c.lightness() >= 120


def _kaestchen_pixel(liste: QListWidget, zeile: int):
    img = liste.viewport().grab().toImage()
    r = liste.visualItemRect(liste.item(zeile))
    # Text beginnt hinter dem Kaestchen — nur den linken Streifen ansehen
    fm = liste.fontMetrics()
    text_b = fm.horizontalAdvance(liste.item(zeile).text())
    rechts = r.right() - text_b - 4
    return [img.pixelColor(x, y)
            for x in range(r.left(), max(r.left() + 1, rechts))
            for y in range(r.top(), r.bottom() + 1)]


@pytest.mark.parametrize("touch", [False, True])
def test_einstellungen_leere_hakenzeile_zeigt_kaestchen(monkeypatch, touch):
    touch_keyboard.setze_touch_modus(touch)
    _app.setStyleSheet(_app_qss(touch))
    stub = NS(get_patched_fixtures=lambda: [],
              list_fixture_groups=lambda: [{"name": "Front"}, {"name": "Hinten"}],
              get_selected_fids=lambda: [])
    monkeypatch.setattr(vc_raumpad, "_state", lambda: stub)
    p = _pad()
    p.gruppen = ["Front"]
    gefunden = {}

    def _exec(dlg):
        dlg.show()
        QApplication.processEvents()
        for lw in dlg.findChildren(QListWidget):
            for i in range(lw.count()):
                if lw.item(i).text() in ("Front", "Hinten"):
                    gefunden[lw.item(i).text()] = _kaestchen_pixel(lw, i)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", _exec)
    p._open_properties()
    assert set(gefunden) == {"Front", "Hinten"}
    # AUS: heller Rahmen sichtbar (vorher dunkel auf dunkel)
    assert any(_hell(c) for c in gefunden["Hinten"])
    # AN: blau gefuellt
    assert any(c.blue() > 200 and c.red() < 60 for c in gefunden["Front"])


# ── 4: alte Show ─────────────────────────────────────────────────────────────

def test_alte_show_mit_raumpad_laedt_unveraendert():
    from src.ui.virtualconsole.vc_canvas import VCCanvas
    c = VCCanvas()
    alt = {"widgets": [{"type": "VCRaumPad", "caption": "Raum-Pad", "x": 40, "y": 48,
                        "w": 260, "h": 240}]}
    c.from_dict(alt)
    pads = c.findChildren(VCRaumPad)
    assert len(pads) == 1
    assert pads[0].caption == "Raum-Pad"
    assert (pads[0].x(), pads[0].y(), pads[0].width(), pads[0].height()) == (40, 48, 260, 240)
