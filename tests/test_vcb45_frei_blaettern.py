"""VCB-45 Schritt 5: im geloesten Bank-Fenster frei blaettern.

Das Fenster einer geloesten Bank hat eigene Knoepfe ◀/▶ und zeigt damit eine
andere Bank als die Flaeche oben — unabhaengig von der Executor-Seite.
Geprueft wird:

* Blaettern im Fenster laesst die Seite oben stehen; die bisherige Bank geht
  an ihren Platz auf der Flaeche zurueck, die neue zieht ins Fenster.
* Ein Widget hat genau einen Platz: zeigt das Fenster die oben aktive Bank,
  liegen ihre Widgets nur im Fenster (oben der Hinweis „gelöst").
* MIDI (APC) folgt weiter nur der Seite oben.
* Banken anderer Fenster werden uebersprungen; an Bank 1/10 ist Schluss.
* Speichern sieht beim Blaettern immer alle Widgets; Andocken/Schliessen nach
  dem Blaettern stellt den Stand exakt her.
* Lage: der Platz des Fensters gilt nach dem Blaettern fuer die neue Bank
  (auch ueber Bearbeiten an/aus hinweg).
* Laden / Neue Show waehrend des Blaetterns, leere Bank, gehaltene Taste,
  Finger (Knoepfe >= 44 px).
"""
from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                        # noqa: E402
from PySide6.QtCore import QPoint                                    # noqa: E402
from PySide6.QtTest import QTest                                     # noqa: E402
from PySide6.QtWidgets import QApplication                           # noqa: E402

import src.ui.views.programmer_view as PV                            # noqa: E402
import src.ui.virtualconsole.popout_lage as PL                       # noqa: E402
from src.ui import touch_keyboard                                    # noqa: E402
from src.ui.virtualconsole.popout_lage import Bildschirm, Rechteck   # noqa: E402
from _qt_lifecycle import destroy_all_top_level_widgets              # noqa: E402

_app = QApplication.instance() or QApplication([])
_DEV = QTest.createTouchDevice()

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ANLEITUNG = os.path.join(_ROOT, "docs", "anleitung_vc", "ANLEITUNG_VC.md")

OBEN = Bildschirm("HDMI-1", Rechteck(0, 0, 1920, 1080), Rechteck(0, 0, 1920, 1040))
UNTEN = Bildschirm("DP-2", Rechteck(0, 1080, 1920, 1080), Rechteck(0, 1080, 1920, 1080))


@pytest.fixture(autouse=True)
def _aufraeumen():
    alt_touch = touch_keyboard.is_touch_mode()
    yield
    touch_keyboard.setze_touch_modus(alt_touch)
    try:                                   # Seite der Wiedergabe zuruecksetzen
        from src.core.app_state import get_state
        pe = getattr(get_state(), "playback_engine", None)
        if pe is not None:
            pe.set_page(0)
    except Exception:
        pass
    destroy_all_top_level_widgets(QApplication.instance())


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    """Arbeitsplatz-Einstellungen nur im Testordner (nie die echten)."""
    pfad = tmp_path / "ui_prefs.json"
    monkeypatch.setattr(PV, "_PREFS_DIR", str(tmp_path))
    monkeypatch.setattr(PV, "_PREFS_PATH", str(pfad))

    def lesen():
        return json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else {}
    return lesen


@pytest.fixture
def zwei_bildschirme(monkeypatch):
    monkeypatch.setattr(PL, "lies_bildschirme",
                        lambda: [(b, None) for b in (OBEN, UNTEN)])
    monkeypatch.setattr(PL, "haupt_index", lambda paare, widget: 0)


def _konsole():
    """Bank 0: Taste A; Bank 1: Taste B + Kasten; Bank 2: Taste C;
    alle Baenke: Etikett L. Oben steht Bank 0."""
    from src.ui.views.virtual_console_view import VirtualConsoleView
    v = VirtualConsoleView()
    cv = v._canvas
    v._btn_edit.setChecked(True)
    a = cv._add_widget("VCButton", QPoint(20, 20))
    a.caption, a.bank = "A", 0
    b = cv._add_widget("VCButton", QPoint(140, 20))
    b.caption, b.bank = "B", 1
    f = cv._add_widget("VCFrame", QPoint(400, 20))
    f.bank = 1
    c = cv._add_widget("VCButton", QPoint(260, 20))
    c.caption, c.bank = "C", 2
    lab = cv._add_widget("VCLabel", QPoint(20, 300))
    lab.bank = -1
    v._btn_edit.setChecked(False)
    v._set_bank(0)
    assert cv.active_bank == 0
    v.show()
    _app.processEvents()
    return v, {"A": a, "B": b, "F": f, "C": c, "L": lab}


def _dump(v) -> str:
    return json.dumps(v.to_dict(), sort_keys=True)


def _menge(v) -> list:
    return sorted(json.dumps(w, sort_keys=True) for w in v.to_dict()["widgets"])


def _tippen(knopf) -> None:
    mitte = knopf.rect().center()
    QTest.touchEvent(knopf, _DEV).press(0, mitte, knopf).commit()
    _app.processEvents()
    QTest.touchEvent(knopf, _DEV).release(0, mitte, knopf).commit()
    _app.processEvents()


def _seite_oben() -> int | None:
    try:
        from src.core.app_state import get_state
        pe = getattr(get_state(), "playback_engine", None)
        return None if pe is None else pe.current_page
    except Exception:
        return None


def test_fenster_blaettert_frei_und_oben_bleibt_stehen(prefs, zwei_bildschirme):
    v, w = _konsole()
    cv = v._canvas
    vorher = _menge(v)
    seite = _seite_oben()
    fenster = cv.bank_loesen(1, haupt=v)
    _app.processEvents()
    assert w["B"] in fenster.widgets() and w["F"] in fenster.widgets()

    fenster.knopf_vor.click()
    _app.processEvents()
    # Dasselbe Fenster zeigt jetzt Bank 3; oben steht weiter Bank 1.
    assert cv.geloeste_baenke() == [2]
    assert cv.bank_fenster(2) is fenster and fenster.bank == 2
    assert fenster.isVisible()
    assert fenster.widgets() == [w["C"]] and w["C"].isVisible()
    assert "Bank 3" in fenster.etikett.text() and "Bank 3" in fenster.windowTitle()
    assert cv.active_bank == 0 and _seite_oben() == seite
    # Bank 2 liegt wieder auf der Flaeche — oben nicht sichtbar (Bank 1 aktiv).
    assert w["B"].parent() is cv and w["F"].parent() is cv
    assert not w["B"].isVisible() and not w["F"].isVisible()
    assert w["A"].isVisible() and w["L"].isVisible()
    # Speichern sieht dieselben Widgets.
    assert _menge(v) == vorher

    fenster.knopf_zurueck.click()
    fenster.knopf_zurueck.click()
    _app.processEvents()
    assert cv.geloeste_baenke() == [0] and fenster.widgets() == [w["A"]]
    assert w["B"].parent() is cv and w["C"].parent() is cv
    assert cv.active_bank == 0 and _seite_oben() == seite
    assert _menge(v) == vorher


def test_fenster_zeigt_die_oben_aktive_bank_ohne_doppel(prefs, zwei_bildschirme):
    """Ein Widget hat genau einen Platz: das Fenster behaelt die Bank, auch
    wenn oben dieselbe Seite steht; oben erscheint der Hinweis „gelöst"."""
    from src.ui.virtualconsole.vc_widget import VCWidget
    v, w = _konsole()
    cv = v._canvas
    v._set_bank(2)
    fenster = cv.bank_loesen(1, haupt=v)
    fenster.knopf_vor.click()                 # Fenster -> Bank 3 = oben aktiv
    _app.processEvents()
    assert cv.active_bank == 2 and cv.geloeste_baenke() == [2]
    assert w["C"].parent() is fenster.flaeche and w["C"].isVisible()
    direkt = [x for x in cv.findChildren(VCWidget) if x.parent() is cv]
    assert w["C"] not in direkt
    oberste = cv.oberste_widgets()
    assert oberste.count(w["C"]) == 1
    assert len(oberste) == len({id(x) for x in oberste})
    assert len(v.to_dict()["widgets"]) == 5
    assert cv.active_bank in cv.geloeste_baenke()    # Hinweis oben
    # Oben weiterblaettern laesst das Fenster stehen.
    v._set_bank(0)
    assert w["C"].parent() is fenster.flaeche and w["C"].isVisible()
    assert not w["B"].isVisible()


def test_midi_folgt_weiter_nur_der_oberen_seite(prefs, zwei_bildschirme):
    """Entscheidung 22.11.: der APC folgt der oberen Seite, die geloeste
    Bank wird per Finger bedient — Blaettern im Fenster aendert daran nichts."""
    from types import SimpleNamespace
    v, w = _konsole()
    cv = v._canvas
    rufe = {"A": 0, "B": 0, "C": 0}
    for name in rufe:
        w[name].handle_midi = (lambda n: lambda msg: rufe.__setitem__(n, rufe[n] + 1)
                               or True)(name)
    note = SimpleNamespace(msg_type="note_on", channel=0, data1=60, data2=127)
    fenster = cv.bank_loesen(1, haupt=v)
    fenster.knopf_vor.click()                 # Fenster zeigt Bank 3
    cv._handle_midi(note)                     # oben Bank 1
    assert rufe == {"A": 1, "B": 0, "C": 0}
    v._set_bank(2)                            # Seitentaste 3: Fenster-Bank
    cv._handle_midi(note)
    assert rufe == {"A": 1, "B": 0, "C": 1}
    fenster.knopf_zurueck.click()             # Fenster zurueck auf Bank 2
    assert cv.active_bank == 2
    cv._handle_midi(note)                     # Pult bleibt bei Seite 3
    assert rufe == {"A": 1, "B": 0, "C": 2}
    assert cv.on_active_bank(w["C"]) and not cv.on_active_bank(w["B"])


def test_rand_und_baenke_anderer_fenster(prefs, zwei_bildschirme):
    v, w = _konsole()
    cv = v._canvas
    f0 = cv.bank_loesen(0, haupt=v)
    assert not f0.knopf_zurueck.isEnabled() and f0.knopf_vor.isEnabled()
    assert cv.bank_fenster_blaettern(0, -1) is None    # vor Bank 1: Schluss
    assert cv.geloeste_baenke() == [0]
    f1 = cv.bank_loesen(1, haupt=v)
    assert not f1.knopf_zurueck.isEnabled()            # Bank 1 hat f0
    f0.knopf_vor.click()                               # ueberspringt Bank 2
    _app.processEvents()
    assert cv.geloeste_baenke() == [1, 2]
    assert cv.bank_fenster(2) is f0 and cv.bank_fenster(1) is f1
    assert w["A"].parent() is cv and w["C"] in f0.widgets()
    assert f1.knopf_zurueck.isEnabled()                # Bank 1 ist frei
    assert cv.bank_im_fenster_wechseln(1, 2) is False  # belegt
    for _ in range(12):
        f0.knopf_vor.click()
    assert f0.bank == 9 and not f0.knopf_vor.isEnabled()
    assert cv.bank_fenster_blaettern(9, 1) is None     # ueber Bank 10: Schluss
    assert cv.geloeste_baenke() == [1, 9]
    # Alles wieder da, nichts doppelt.
    assert len(v.to_dict()["widgets"]) == 5


def test_leere_bank_zeigt_leer(prefs, zwei_bildschirme):
    v, w = _konsole()
    cv = v._canvas
    fenster = cv.bank_loesen(2, haupt=v)
    assert "leer" not in fenster.etikett.text()
    fenster.knopf_vor.click()                 # Bank 4 hat nichts
    _app.processEvents()
    assert fenster.bank == 3 and fenster.widgets() == []
    assert "leer" in fenster.etikett.text()
    assert w["C"].parent() is cv
    fenster.knopf_zurueck.click()
    assert "leer" not in fenster.etikett.text()


def test_andocken_und_schliessen_nach_blaettern_stellt_alles_her(
        prefs, zwei_bildschirme):
    from src.ui.virtualconsole.vc_widget import VCWidget
    v, w = _konsole()
    cv = v._canvas
    vorher = _dump(v)
    reihe = [x for x in cv.findChildren(VCWidget) if x.parent() is cv]
    fenster = cv.bank_loesen(1, haupt=v)
    fenster.knopf_vor.click()
    fenster.knopf_vor.click()
    fenster.knopf_zurueck.click()             # zeigt Bank 3
    fenster.knopf_andocken.click()
    assert cv.geloeste_baenke() == []
    assert [x for x in cv.findChildren(VCWidget) if x.parent() is cv] == reihe
    assert _dump(v) == vorher
    # Fenster schliessen (wie beim Beenden) nach dem Blaettern.
    fenster = cv.bank_loesen(0, haupt=v)
    fenster.knopf_vor.click()
    fenster.knopf_vor.click()
    fenster.close()
    _app.processEvents()
    assert cv.geloeste_baenke() == []
    assert [x for x in cv.findChildren(VCWidget) if x.parent() is cv] == reihe
    assert _dump(v) == vorher
    v._set_bank(2)
    assert w["C"].isVisible() and not w["A"].isVisible()


def test_lage_gilt_nach_dem_blaettern_fuer_die_neue_bank(prefs, zwei_bildschirme):
    v, w = _konsole()
    cv = v._canvas
    fenster = cv.bank_loesen(1, haupt=v)
    _app.processEvents()
    fenster.showNormal()
    _app.processEvents()
    fenster.move(100, 1200)
    fenster.resize(800, 500)
    _app.processEvents()
    fenster.knopf_vor.click()
    _app.processEvents()
    lagen = prefs()[PL.BANK_PREF_SCHLUESSEL]
    assert lagen["1"]["fenster"] == [100, 1200, 800, 500]
    assert lagen["2"]["fenster"] == [100, 1200, 800, 500]
    assert (fenster.x(), fenster.y()) == (100, 1200)     # Fenster bleibt stehen
    # Bearbeiten an/aus: die gezeigte Bank (3) kommt an denselben Platz.
    v._btn_edit.setChecked(True)
    _app.processEvents()
    assert cv.geloeste_baenke() == []
    v._btn_edit.setChecked(False)
    _app.processEvents()
    assert cv.geloeste_baenke() == [2]
    neu = cv.bank_fenster(2)
    assert w["C"] in neu.widgets()
    assert (neu.x(), neu.y(), neu.width(), neu.height()) == (100, 1200, 800, 500)
    assert PL.PREF_SCHLUESSEL not in prefs()       # das Popout bleibt unberuehrt


def test_bank_menue_oben_kennt_die_gezeigte_bank(prefs, zwei_bildschirme):
    v, w = _konsole()
    cv = v._canvas
    fenster = cv.bank_loesen(1, haupt=v)
    fenster.knopf_vor.click()
    v._set_bank(2)
    v._bank_menue()
    v._bank_menue_offen.close()
    assert v._bank_loesen_aktion.text() == "⇱ Bank 3 andocken"
    assert "gelöst" in v._lbl_bank.toolTip()
    v._set_bank(1)
    v._bank_menue()
    v._bank_menue_offen.close()
    assert v._bank_loesen_aktion.text() == "⇲ Bank 2 lösen (eigenes Fenster)"


def test_show_laden_und_neue_show_waehrend_geblaettert(prefs, zwei_bildschirme):
    v, w = _konsole()
    cv = v._canvas
    fenster = cv.bank_loesen(1, haupt=v)
    fenster.knopf_vor.click()                 # zeigt Bank 3
    v.from_dict({"widgets": [
        {"type": "VCButton", "x": 30, "y": 40, "w": 72, "h": 72,
         "caption": "N2", "bank": 2},
        {"type": "VCButton", "x": 130, "y": 40, "w": 72, "h": 72,
         "caption": "N1", "bank": 1},
    ]})
    _app.processEvents()
    assert [x.caption for x in cv.bank_fenster(2).widgets()] == ["N2"]
    assert sorted(d["caption"] for d in v.to_dict()["widgets"]) == ["N1", "N2"]
    fenster.knopf_zurueck.click()
    assert [x.caption for x in fenster.widgets()] == ["N1"]
    # Neue Show (leer): Fenster bleibt, zeigt „leer", nichts haengt nach.
    v.from_dict({"widgets": []})
    _app.processEvents()
    assert fenster.widgets() == [] and "leer" in fenster.etikett.text()
    assert v.to_dict()["widgets"] == []
    fenster.knopf_vor.click()
    assert cv.geloeste_baenke() == [2] and v.to_dict()["widgets"] == []


def test_blaettern_laesst_gehaltene_taste_der_bank_los(prefs, zwei_bildschirme):
    """Wie oben beim Bankwechsel (UI-57): wer im Fenster wegblaettert, waehrend
    ein Finger eine Moment-Taste haelt, bekommt das Loslassen nachgeholt."""
    v, w = _konsole()
    cv = v._canvas
    fenster = cv.bank_loesen(1, haupt=v)
    gerufen = []
    w["B"].release_if_held = lambda: gerufen.append("B") or True
    w["C"].release_if_held = lambda: gerufen.append("C") or True
    fenster.knopf_vor.click()
    assert gerufen == ["B"]


def test_blaettern_am_finger(prefs, zwei_bildschirme):
    touch_keyboard.setze_touch_modus(True)
    v, w = _konsole()
    cv = v._canvas
    fenster = cv.bank_loesen(1, haupt=v)
    _app.processEvents()
    for k in (fenster.knopf_zurueck, fenster.knopf_vor):
        assert k.height() >= 44 and k.width() >= 44
    _tippen(fenster.knopf_vor)
    assert cv.geloeste_baenke() == [2] and w["C"] in fenster.widgets()
    _tippen(fenster.knopf_zurueck)
    assert cv.geloeste_baenke() == [1] and w["B"] in fenster.widgets()
    assert cv.active_bank == 0


def test_anleitung_nennt_blaettern_im_fenster():
    text = open(_ANLEITUNG, encoding="utf-8").read()
    assert "Im gelösten Fenster blättern" in text
    assert "nur an einer Stelle" in text
