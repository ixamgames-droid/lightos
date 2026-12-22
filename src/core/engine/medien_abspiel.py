"""Ablaufmodi fuer Medien auf der Matrix (Qt-frei, nur Standardbibliothek).

Bekannt sind die Modi vorwaerts, rueckwaerts, pingpong und einmal.
Jeder Fehler wird als ValueError mit deutscher Meldung geworfen.
"""

from __future__ import annotations

import bisect
import itertools
import math

__all__ = ["MODI", "bild_index"]

MODI = ("vorwaerts", "rueckwaerts", "pingpong", "einmal")

_MIN_BILDER = 1
_MAX_BILDER = 3000
_MAX_TEMPO = 10.0


def _zahl_wert(wert: object, name: str) -> float:
    """Liefere den Wert als float, wenn er eine endliche Zahl (kein bool) ist."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        raise ValueError(f"{name} muss eine Zahl sein (kein bool).")
    zahl = float(wert)
    if not math.isfinite(zahl):
        raise ValueError(f"{name} muss eine endliche Zahl sein.")
    return zahl


def _pruefe_zeiten(zeiten: object) -> list[float]:
    """Prueft die Anzeigedauern je Bild und liefert sie als float-Liste."""
    if isinstance(zeiten, (str, bytes, bytearray)) or not hasattr(zeiten, "__iter__"):
        raise ValueError("zeiten muss eine Folge von Zahlen sein.")
    try:
        roh = list(zeiten)
    except TypeError as exc:
        raise ValueError("zeiten muss eine Folge von Zahlen sein.") from exc
    n = len(roh)
    if n < _MIN_BILDER or n > _MAX_BILDER:
        raise ValueError(f"zeiten braucht {_MIN_BILDER} bis {_MAX_BILDER} Eintraege.")
    dauer: list[float] = []
    for i, w in enumerate(roh):
        d = _zahl_wert(w, f"zeiten[{i}]")
        if d <= 0.0:
            raise ValueError(f"zeiten[{i}] muss groesser als 0 sein.")
        dauer.append(d)
    return dauer


def _pruefe_tempo(tempo: object) -> float:
    """Prueft das Abspieltempo: endlich und 0 < tempo <= 10."""
    rate = _zahl_wert(tempo, "tempo")
    if rate <= 0.0 or rate > _MAX_TEMPO:
        raise ValueError("tempo muss im Bereich 0 < tempo <= 10 liegen.")
    return rate


def _index_vorwaerts(cum: list[float], p: float) -> int:
    """Bildindex zur Vorlaufzeit p (Grenze: letztes Bild)."""
    return min(len(cum) - 1, bisect.bisect_right(cum, p))


def _index_rueckwaerts(rcum: list[float], n: int, p: float) -> int:
    """Bildindex in umgekehrter Reihenfolge mit den eigenen Dauern."""
    return n - 1 - min(n - 1, bisect.bisect_right(rcum, p))


def bild_index(zeiten, t, modus: str = "vorwaerts", tempo: float = 1.0) -> int:
    """Liefert den Bildindex zum Anzeigepunkt t im gewaehlten Modus.

    zeiten: Anzeigedauer je Bild in s (1..3000 Eintraege, je Zahl > 0).
    t: Anzeigepunkt in s (darf negativ sein, dann laeuft die Schleife zurueck).
    modus: einer der MODI.
    tempo: Abspielgeschwindigkeit, endlich und 0 < tempo <= 10.
    """
    if modus not in MODI:
        raise ValueError(f"Unbekannter Modus {modus!r}; erlaubt sind {MODI}.")
    dauern = _pruefe_zeiten(zeiten)
    zeit = _zahl_wert(t, "t")
    rate = _pruefe_tempo(tempo)

    n = len(dauern)
    if n == 1:
        return 0

    tt = zeit * rate
    cum = list(itertools.accumulate(dauern))
    g = cum[-1]
    rcum = list(itertools.accumulate(reversed(dauern)))

    if modus == "einmal":
        if tt <= 0.0:
            return 0
        if tt >= g:
            return n - 1
        return _index_vorwaerts(cum, tt)
    if modus == "vorwaerts":
        return _index_vorwaerts(cum, tt % g)
    if modus == "rueckwaerts":
        return _index_rueckwaerts(rcum, n, tt % rcum[-1])

    # pingpong: hin (0..G) und zurueck (G..2G)
    q = tt % (2.0 * g)
    if q < g:
        return _index_vorwaerts(cum, q)
    return _index_rueckwaerts(rcum, n, q - g)
