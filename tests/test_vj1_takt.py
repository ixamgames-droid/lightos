"""VJ-1b: Takt fuer den Bildschirm-Renderer (``src/core/vj/takt``) und der
neue Vorschub-Zeitstempel des Tempo-Bus (``TempoBus.letzter_vorschub``).

Alle Zeiten laufen ueber ``show_zeit.manuelle_uhr`` — kein Schlafen.

Gegenprobe: ohne ``_t_advance`` im Tempo-Bus gibt es keine Hochrechnung ab
dem letzten Vorschub — der Takt faellt in den Freilauf und verliert die Phase
des Bus (``test_hochrechnung_ohne_stufen``, ``test_phase_folgt_dem_bus`` und
``test_bus_merkt_letzten_vorschub`` werden rot). Liest ein Renderer nur
``position()``, springt er in 23-ms-Stufen (``min(schritte) > 0`` faellt).
"""
from __future__ import annotations

import pytest

from src.core.engine import show_zeit
from src.core.engine.tempo_bus import TempoBus, TempoBusManager
from src.core.vj import takt as T

FRAME = 1.0 / 44.0
UNTER = 6                      # Abfragen des Renderers je Ausgabe-Frame


def _bus(bpm=120.0):
    b = TempoBus("vj-test", source="manual")
    b.set_bpm(bpm)
    return b


def _lauf(uhr, bus, takt, frames, mit_vorschub=True):
    """Simuliert Ausgabe-Thread (44 Hz advance_frame) und Renderer dazwischen."""
    werte = []
    for _ in range(frames):
        uhr.vorruecken(FRAME / UNTER)
        if mit_vorschub:
            bus.advance_frame(FRAME)
        werte.append(takt.position())
        for _ in range(UNTER - 1):
            uhr.vorruecken(FRAME / UNTER)
            werte.append(takt.position())
    return werte


def test_bus_merkt_letzten_vorschub():
    with show_zeit.manuelle_uhr(10.0) as uhr:
        bus = _bus()
        assert bus.letzter_vorschub() is None
        bus.advance_frame(FRAME)
        assert bus.letzter_vorschub() == pytest.approx(10.0)
        uhr.vorruecken(0.5)
        bus.advance_frame(FRAME)
        assert bus.letzter_vorschub() == pytest.approx(10.5)
        sub = TempoBus("vj-sub")
        sub.role = "sub"
        sub.advance_frame(FRAME)                     # Sub integriert nichts, merkt aber die Zeit
        assert sub.letzter_vorschub() == pytest.approx(10.5)


def test_hochrechnung_ohne_stufen():
    with show_zeit.manuelle_uhr(0.0) as uhr:
        bus = _bus(120.0)
        bus.advance_frame(FRAME)
        takt = T.Takt(bus, ist_eingefroren=lambda: False)
        takt.position()
        werte = _lauf(uhr, bus, takt, 88)
        schritte = [b - a for a, b in zip(werte, werte[1:])]
        soll = FRAME / UNTER * 2.0                   # 120 BPM = 2 Beats/s
        assert min(schritte) > 0, "Position muss zwischen den Frames weiterlaufen"
        assert max(schritte) < 2.0 * soll, "kein Sprung um einen ganzen Frame"
        assert takt.modus == "bus"
        # Ueber 2 s genau 4 Beats (wie der Bus selbst).
        assert werte[-1] - werte[0] == pytest.approx(4.0 - soll, abs=0.02)
        assert werte[-1] == pytest.approx(bus.position() + (UNTER - 1) * soll)


def test_phase_folgt_dem_bus():
    with show_zeit.manuelle_uhr(0.0) as uhr:
        bus = _bus(120.0)
        bus.advance_frame(FRAME)
        takt = T.Takt(bus, ist_eingefroren=lambda: False)
        _lauf(uhr, bus, takt, 20)
        uhr.vorruecken(FRAME)
        bus.advance_frame(FRAME)
        assert takt.position() == pytest.approx(bus.position(), abs=1e-6)


def test_freilauf_nach_stillstand():
    with show_zeit.manuelle_uhr(0.0) as uhr:
        bus = _bus(90.0)
        bus.advance_frame(FRAME)
        takt = T.Takt(bus, ist_eingefroren=lambda: False)
        start = takt.position()
        uhr.vorruecken(1.0)                          # kein Vorschub mehr
        p1 = takt.position()
        assert takt.modus == "freilauf"
        uhr.vorruecken(1.0)
        p2 = takt.position()
        assert p2 - p1 == pytest.approx(1.5)         # mit der BPM des Bus
        assert p1 > start


def test_freilauf_ohne_bpm_mit_standardtempo():
    with show_zeit.manuelle_uhr(0.0) as uhr:
        bus = _bus(0.0)
        takt = T.Takt(bus, ist_eingefroren=lambda: False, freilauf_bpm=60.0)
        werte = _lauf(uhr, bus, takt, 44)
        assert takt.modus == "freilauf"
        assert werte[-1] - werte[0] == pytest.approx(1.0 - FRAME / UNTER, abs=1e-6)


def test_freeze_haelt_und_laeuft_ohne_sprung_weiter():
    with show_zeit.manuelle_uhr(0.0) as uhr:
        bus = _bus(120.0)
        bus.advance_frame(FRAME)
        frei = {"an": False}
        takt = T.Takt(bus, ist_eingefroren=lambda: frei["an"])
        _lauf(uhr, bus, takt, 22)
        frei["an"] = True
        halt = takt.position()
        werte = _lauf(uhr, bus, takt, 44)            # Bus laeuft hier sogar weiter
        assert set(werte) == {halt}
        assert takt.modus == "freeze"
        frei["an"] = False
        danach = _lauf(uhr, bus, takt, 44)
        assert danach[0] >= halt
        assert danach[0] - halt < 0.6               # hoechstens ein halber Beat Phasenangleich
        assert all(b >= a for a, b in zip(danach, danach[1:]))


def test_freeze_des_tempo_bus_managers_haelt():
    """Standard-Quelle: Freeze des Managers (der setzt BPM 0 — das darf nicht
    in den Freilauf fallen)."""
    with show_zeit.manuelle_uhr(0.0) as uhr:
        mgr = TempoBusManager()
        bus = _bus(120.0)
        takt = T.Takt(bus, ist_eingefroren=mgr.is_frozen)
        _lauf(uhr, bus, takt, 10)
        mgr.toggle_freeze()
        try:
            halt = takt.position()
            _lauf(uhr, bus, takt, 30)
            assert takt.position() == halt
        finally:
            mgr.toggle_freeze()


def test_bus_reset_springt_nie_rueckwaerts():
    with show_zeit.manuelle_uhr(0.0) as uhr:
        bus = _bus(120.0)
        bus.advance_frame(FRAME)
        takt = T.Takt(bus, ist_eingefroren=lambda: False)
        werte = _lauf(uhr, bus, takt, 30)
        bus.reset_phase()                            # Downbeat-Reset: Bus faellt auf 0
        werte += _lauf(uhr, bus, takt, 60)
        assert all(b >= a for a, b in zip(werte, werte[1:]))
        # Danach folgt die Phase wieder dem Bus.
        uhr.vorruecken(FRAME)
        bus.advance_frame(FRAME)
        p = takt.position()
        assert (p - bus.position()) == pytest.approx(round(p - bus.position()), abs=1e-6)


def test_standard_bus_aus_dem_manager():
    from src.core.engine.tempo_bus import get_tempo_bus_manager
    with show_zeit.manuelle_uhr(0.0) as uhr:
        takt = T.Takt()
        a = takt.position()
        uhr.vorruecken(0.5)
        assert takt.position() > a
        assert get_tempo_bus_manager().get("default") is not None


def test_tempo_faktor():
    assert T.tempo_faktor(128) == pytest.approx(1.0)
    assert T.tempo_faktor(0) == pytest.approx(0.25)
    assert T.tempo_faktor(255) == pytest.approx(4.0)
    assert T.tempo_faktor(192) == pytest.approx(2.0)
    assert T.tempo_faktor("x") == 1.0
