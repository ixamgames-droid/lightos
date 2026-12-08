"""VJ-1: Beat-Position fuer den Bildschirm-Renderer.

Der Renderer laeuft mit ~30 fps in einem eigenen Thread, der Tempo-Bus wird
mit 44 Hz vom Ausgabe-Thread fortgeschrieben (``advance_frame``). Wuerde der
Renderer nur ``bus.position()`` lesen, spraenge ein Tunnel in 23-ms-Stufen.
:class:`Takt` rechnet deshalb ab dem letzten Vorschub (``letzter_vorschub``)
mit der aktuellen BPM hoch.

Regeln:

* **Hochrechnung** hoechstens :data:`FREILAUF_NACH` Sekunden weit. Steht der
  Bus laenger (kein Ausgabe-Thread, Probelauf-Start, BPM 0), laeuft der Takt
  frei: mit der BPM des Bus, sonst mit ``freilauf_bpm``.
* **Freeze haelt.** Solange ``ist_eingefroren()`` True ist (Standard: der
  Freeze des Tempo-Bus-Managers; die App reicht ``AppState.is_frozen``
  durch), bleibt die Position stehen und laeuft danach ohne Sprung weiter.
* **Nie rueckwaerts.** Weicht der Bus um mehr als :data:`SPRUNG_BEATS` von der
  erwarteten Position ab (Sync, Downbeat-Reset, anderer Bus), wird auf ganze
  Beats neu verankert: die Phase im Beat folgt dem Bus, die Ausgabe springt
  nicht zurueck (sie haelt hoechstens kurz an).

Die Zeit kommt aus ``show_zeit.jetzt`` (in Tests ``manuelle_uhr``).
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Callable

from src.core.engine import show_zeit

#: So lange (s) ohne Vorschub wird hochgerechnet, danach Freilauf.
FREILAUF_NACH = 0.25
#: Abweichung (Beats) von der erwarteten Position, ab der neu verankert wird.
SPRUNG_BEATS = 0.5
#: Tempo im Freilauf, wenn der Bus keines hat (BPM 0).
FREILAUF_BPM = 120.0


#: VJ-5: Fang fuer Inhalts-/Clip-Wechsel — Schluessel -> Raster in Beats.
#: Ohne Liedanalyse gilt das 4/4-Raster: die Eins eines Takts liegt auf
#: jeder durch 4 teilbaren Beat-Position (der Takt verankert nur ganze
#: Beats neu, ``Takt._versatz``). NUR ANHAENGEN (Show-Dateien nennen den
#: Schluessel).
FANG_RASTER: dict[str, float] = {
    "aus": 0.0,          # sofort
    "1/16": 0.25,
    "beat": 1.0,
    "takt": 4.0,         # naechste Eins
    "4takte": 16.0,
    "phrase": 32.0,      # 8 Takte
}
#: Anzeige-Namen zum Fang (Bedienung, Manifest).
FANG_NAMEN: dict[str, str] = {
    "aus": "Aus (sofort)", "1/16": "1/16", "beat": "Beat", "takt": "Takt",
    "4takte": "4 Takte", "phrase": "Phrase (8 Takte)",
}
#: Toleranz, ab der eine Position schon AUF dem Fangpunkt liegt.
FANG_EPS = 1e-6


def naechster_fang(beat: float, raster_beats: float) -> float:
    """Erster Fangpunkt ab ``beat`` (einschliesslich): das kleinste
    Vielfache von ``raster_beats``, das nicht vor ``beat`` liegt. Raster 0
    (Fang aus) -> ``beat`` selbst."""
    r = float(raster_beats or 0.0)
    b = float(beat)
    if r <= 0.0:
        return b
    n = math.ceil(b / r - FANG_EPS)
    return n * r


def hochrechnen(beat: float, t: float, bpm: float, jetzt: float) -> float:
    """VJ-12: Beat-Position ab dem Anker ``(beat, t)`` mit ``bpm`` bis
    ``jetzt`` hochrechnen — die EINE Formel fuer den Hauptprozess
    (:class:`Takt`) und den Ausgabeprozess (:class:`AnkerTakt`)."""
    return float(beat) + max(0.0, float(jetzt) - float(t)) * float(bpm) / 60.0


@dataclass(frozen=True)
class Anker:
    """VJ-12: Beat-Anker fuer den Ausgabeprozess — Position ``beat`` zur Zeit
    ``t`` (Show-Uhr, in der App ``time.perf_counter``: prozessuebergreifend
    dieselbe Uhr), Tempo ``bpm`` (0 im Freeze) und ``modus`` des Takts."""
    beat: float
    t: float
    bpm: float
    modus: str = "bus"


class AnkerTakt:
    """VJ-12: Takt im Ausgabeprozess. Bekommt je Paket einen :class:`Anker`
    und rechnet dazwischen mit :func:`hochrechnen` selbst hoch. Wie
    :class:`Takt`: nie rueckwaerts, im Freeze steht er."""

    def __init__(self, uhr: Callable[[], float] | None = None):
        import time as _time
        self._uhr = uhr or _time.perf_counter
        self._lock = threading.Lock()
        self._anker: Anker | None = None
        self._pos: float | None = None

    def setzen(self, anker: Anker | None) -> None:
        if anker is None:
            return
        with self._lock:
            self._anker = anker

    @property
    def modus(self) -> str:
        a = self._anker
        return a.modus if a is not None else "start"

    @property
    def bpm(self) -> float:
        a = self._anker
        return float(a.bpm) if a is not None else 0.0

    def position(self) -> float:
        jetzt = self._uhr()
        with self._lock:
            a = self._anker
            if a is None:
                return self._pos or 0.0
            p = hochrechnen(a.beat, a.t, a.bpm, jetzt)
            if self._pos is not None:
                p = max(self._pos, p)
            self._pos = p
            return p

    def phase(self) -> float:
        p = self.position()
        return p - math.floor(p)


def tempo_faktor(wert) -> float:
    """DMX-Wert des Kanals ``vj_tempo`` -> Faktor ¼ … 4 (128 = 1, logarithmisch)."""
    try:
        w = max(0, min(255, int(wert)))
    except (TypeError, ValueError):
        return 1.0
    return float(2.0 ** ((w - 128) / 64.0)) if w < 255 else 4.0


class Takt:
    """Fortlaufende Beat-Position fuer einen Render-Thread (thread-sicher)."""

    def __init__(self, bus=None, *, bus_id: str = "default",
                 uhr: Callable[[], float] | None = None,
                 ist_eingefroren: Callable[[], bool] | None = None,
                 freilauf_bpm: float = FREILAUF_BPM):
        self._bus_fest = bus
        self._bus_id = bus_id
        self._uhr = uhr
        self._ist_eingefroren = ist_eingefroren
        self.freilauf_bpm = float(freilauf_bpm)
        self._lock = threading.Lock()
        self._pos: float | None = None      # zuletzt gelieferte Position
        self._t: float = 0.0                # Zeit dazu
        self._bpm: float = 0.0              # Tempo dazu
        self._versatz: float = 0.0          # ganze Beats: Ausgabe = Bus + versatz
        self.modus: str = "start"           # "bus" | "freilauf" | "freeze"

    # ── Quellen ────────────────────────────────────────────────────────────
    def _jetzt(self) -> float:
        return (self._uhr or show_zeit.jetzt)()

    def _bus(self):
        if self._bus_fest is not None:
            return self._bus_fest
        from src.core.engine.tempo_bus import get_tempo_bus_manager
        return get_tempo_bus_manager().get(self._bus_id)

    def _eingefroren(self) -> bool:
        if self._ist_eingefroren is not None:
            try:
                return bool(self._ist_eingefroren())
            except Exception:
                return False
        if self._bus_fest is not None:
            return False
        from src.core.engine.tempo_bus import get_tempo_bus_manager
        return get_tempo_bus_manager().is_frozen()

    # ── Lesen ──────────────────────────────────────────────────────────────
    @property
    def bpm(self) -> float:
        """Tempo der letzten Abfrage (0 im Freeze)."""
        return self._bpm

    def position(self) -> float:
        """Aktuelle Beat-Position (monoton, ohne Sprung zurueck)."""
        jetzt = self._jetzt()
        with self._lock:
            return self._position(jetzt)

    def _position(self, jetzt: float) -> float:
        letzte = self._pos
        dt = 0.0 if letzte is None else max(0.0, jetzt - self._t)
        if letzte is not None and self._eingefroren():
            self._t, self._bpm, self.modus = jetzt, 0.0, "freeze"
            return letzte
        bus = self._bus()
        bpm, ziel = 0.0, None
        if bus is not None:
            bpm = max(0.0, float(bus.bpm))
            t_adv = bus.letzter_vorschub()
            if bpm > 0 and t_adv is not None:
                seit = jetzt - t_adv
                if -1e-9 <= seit <= FREILAUF_NACH:
                    ziel = hochrechnen(bus.position(), t_adv, bpm, jetzt)
        if ziel is None:                                   # Freilauf
            fb = bpm if bpm > 0 else self.freilauf_bpm
            pos = hochrechnen(letzte or 0.0, jetzt - dt, fb, jetzt)
            self._pos, self._t, self._bpm, self.modus = pos, jetzt, fb, "freilauf"
            return pos
        if letzte is None:
            self._versatz = 0.0
            pos = ziel
        else:
            erwartet = letzte + dt * bpm / 60.0
            pos = ziel + self._versatz
            if self.modus != "bus" or abs(pos - erwartet) > SPRUNG_BEATS:
                # Neu verankern: Phase vom Bus, ganze Beats so, dass es passt.
                self._versatz = float(round(erwartet - ziel))
                pos = ziel + self._versatz
            pos = max(letzte, pos)
        self._pos, self._t, self._bpm, self.modus = pos, jetzt, bpm, "bus"
        return pos

    def anker(self) -> Anker:
        """VJ-12: aktuelle Position als :class:`Anker` fuer den
        Ausgabeprozess (rechnet die Position jetzt neu)."""
        jetzt = self._jetzt()
        with self._lock:
            pos = self._position(jetzt)
            return Anker(pos, self._t, self._bpm, self.modus)

    def phase(self) -> float:
        """Bruchteil im aktuellen Beat [0, 1)."""
        p = self.position()
        return p - math.floor(p)
