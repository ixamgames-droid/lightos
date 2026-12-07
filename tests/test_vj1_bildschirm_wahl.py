"""VJ-1e: Monitorwahl (``src/ui/vj/bildschirm_wahl``) und das Verhalten der
Ausgabefenster, wenn ein Monitor fehlt oder abgezogen wird.

* Attrappen: HDMI-1 fehlt -> kein Ziel, nie Ersatz; der Primaerschirm ist nie
  Ziel, auch wenn er so heisst wie der gespeicherte Monitor.
* ``screenRemoved`` -> das Fenster wird versteckt (``hide``) und springt
  nicht auf den Bedienschirm; ``screenAdded`` mit gleichem Namen zeigt es
  wieder.
* Mit Vollbild-Freigabe und fehlendem Monitor bleibt das Fenster versteckt.
"""
from __future__ import annotations

import os
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                        # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent                  # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402

from src.ui.vj import bildschirm_fenster as BF                       # noqa: E402
from src.ui.vj import bildschirm_wahl as W                           # noqa: E402
from src.ui.vj.bildschirm_wahl import SchirmInfo                     # noqa: E402

PRIM = SchirmInfo("eDP-1", primaer=True, breite=1920, hoehe=1200)
HDMI1 = SchirmInfo("HDMI-1", breite=1920, hoehe=1080)
HDMI2 = SchirmInfo("HDMI-2", breite=1280, hoehe=720)


# ── Qt-frei ──────────────────────────────────────────────────────────────────

def test_hdmi1_fehlt_kein_ziel_kein_ersatz():
    assert W.ziel("HDMI-1", [PRIM, HDMI2]) is None
    assert W.ziel("", [PRIM, HDMI1]) is None
    assert W.ziel("HDMI-1", [PRIM, HDMI1, HDMI2]) == HDMI1


def test_primaerschirm_nie_ziel():
    prim_hdmi = SchirmInfo("HDMI-1", primaer=True)
    assert W.ziel("HDMI-1", [prim_hdmi, HDMI2]) is None
    assert W.ziel("eDP-1", [PRIM]) is None
    assert PRIM not in W.waehlbare([PRIM, HDMI1])
    assert W.vorschlag([PRIM]) == ""


def test_vorschlag_nimmt_freien_monitor():
    assert W.vorschlag([PRIM, HDMI1, HDMI2]) == "HDMI-1"
    assert W.vorschlag([PRIM, HDMI1, HDMI2], belegt=["HDMI-1"]) == "HDMI-2"
    assert W.vorschlag([PRIM, HDMI1], belegt=["HDMI-1"]) == ""


def test_status_texte():
    assert "fehlt" in W.status_text("HDMI-1", [PRIM])
    assert "Bedienschirm" in W.status_text("eDP-1", [PRIM])
    assert "angeschlossen" in W.status_text("HDMI-1", [PRIM, HDMI1])


# ── Mit Fenstern ─────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class _Om:
    def __init__(self):
        self._blackout_callbacks = []

    def _blackout_wirksam(self):
        return False

    def get_display_frame(self, _u):
        return None

    def subscribe_blackout(self, cb):
        self._blackout_callbacks.append(cb)

    def unsubscribe_blackout(self, cb):
        if cb in self._blackout_callbacks:
            self._blackout_callbacks.remove(cb)


def _state(monitor):
    from src.core.vj import bildschirm_profil as BP
    from src.core.vj.ausgabe import VjAusgabe
    from src.core.vj.kanaele import Plan, attr_layout
    chans = [SimpleNamespace(**c) for c in BP.kanaele(1, 1)]
    lay, lo, _ = attr_layout(1, chans)
    om = _Om()
    a = VjAusgabe(om=om, universen={},
                  takt=SimpleNamespace(position=lambda: 0.0, modus="bus"))
    a.aktualisieren([], plaene={1: Plan(fid=1, universum=32, zeilen=1, spalten=1,
                                        layout=lay, lo=lo, breite=64, hoehe=36)})
    fx = SimpleNamespace(fid=1, label="Beamer", fixture_type="screen", universe=32,
                         mode_name="1x1", protocol="dmx",
                         bildschirm_angaben=BP.BildschirmAngaben(monitor=monitor).als_json())
    return SimpleNamespace(output_manager=om, vj_ausgabe=a,
                           get_patched_fixtures=lambda: [fx],
                           subscribe=lambda cb: None, unsubscribe=lambda cb: None)


@pytest.fixture
def aufbau(app, monkeypatch):
    monkeypatch.setenv(BF.TEST_ZEIGEN_VAR, "1")
    schirme = {"liste": [PRIM, HDMI1]}
    qs = app.primaryScreen()
    st = _state("HDMI-1")
    steu = BF.BildschirmSteuerung(
        st, schirme_quelle=lambda: [(i, qs) for i in schirme["liste"]])
    yield st, steu, schirme
    steu.schliessen()
    st.vj_ausgabe.beenden()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _warte(bed, frist=3.0):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        QCoreApplication.processEvents()
        if bed():
            return True
        time.sleep(0.005)
    return bed()


class _Schirm:
    def __init__(self, name):
        self._n = name

    def name(self):
        return self._n


@pytest.mark.parametrize("vollbild", [False, True])
def test_screen_removed_versteckt_und_kommt_wieder(aufbau, monkeypatch, vollbild):
    _st, steu, schirme = aufbau
    monkeypatch.setattr(BF, "vollbild_erlaubt", lambda: vollbild)
    f = steu.einschalten(1)
    assert _warte(f.isVisible)
    geo_vorher = f.geometry()
    schirme["liste"] = [PRIM]
    steu._schirm_weg(_Schirm("HDMI-1"))
    assert not f.isVisible(), "screenRemoved -> hide"
    assert f.modus == "wartet"
    assert steu.ist_an(1), "bleibt eingeschaltet, nur versteckt"
    # anderer Monitor geht weg: nichts passiert
    steu._schirm_weg(_Schirm("DP-3"))
    assert f.modus == "wartet"
    schirme["liste"] = [PRIM, HDMI1]
    steu._schirm_da(_Schirm("HDMI-1"))
    assert _warte(f.isVisible)
    assert f.modus == ("vollbild" if vollbild else "probelauf")
    if not vollbild:
        assert f.geometry().size() == geo_vorher.size()


def test_vollbild_fehlender_monitor_bleibt_versteckt(aufbau, monkeypatch):
    _st, steu, schirme = aufbau
    monkeypatch.setattr(BF, "vollbild_erlaubt", lambda: True)
    schirme["liste"] = [PRIM]                     # HDMI-1 fehlt beim Start
    f = steu.einschalten(1)
    QCoreApplication.processEvents()
    assert not f.isVisible() and not f.isFullScreen()
    assert f.modus == "wartet"
    assert steu.status(1) == "wartet auf Monitor"


def test_vollbild_nie_auf_den_primaerschirm(app, monkeypatch):
    monkeypatch.setenv(BF.TEST_ZEIGEN_VAR, "1")
    monkeypatch.setattr(BF, "vollbild_erlaubt", lambda: True)
    qs = app.primaryScreen()
    st = _state("eDP-1")                           # gespeichert: Bedienschirm
    steu = BF.BildschirmSteuerung(st, schirme_quelle=lambda: [(PRIM, qs)])
    try:
        f = steu.einschalten(1)
        QCoreApplication.processEvents()
        assert not f.isVisible() and f.modus == "wartet"
    finally:
        steu.schliessen()
        st.vj_ausgabe.beenden()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_ausgabemonitor_wird_primaer_fenster_versteckt(aufbau, monkeypatch):
    """Pruefung: wird der Ausgabe-Monitor zum Primaerschirm (Bedienschirm
    abgezogen), darf dort kein Vollbild bleiben — es verdeckte BLACKOUT.
    Wird er wieder Zweitschirm, kommt das Fenster zurueck."""
    _st, steu, schirme = aufbau
    monkeypatch.setattr(BF, "vollbild_erlaubt", lambda: True)
    f = steu.einschalten(1)
    assert _warte(f.isVisible) and f.modus == "vollbild"
    schirme["liste"] = [SchirmInfo("HDMI-1", primaer=True, breite=1920, hoehe=1080)]
    steu._primaer_gewechselt(None)
    assert not f.isVisible() and f.modus == "wartet"
    assert steu.ist_an(1)
    schirme["liste"] = [PRIM, HDMI1]
    steu._primaer_gewechselt(None)
    assert _warte(f.isVisible) and f.modus == "vollbild"
