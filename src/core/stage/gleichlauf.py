"""Gleichlauf mehrerer Zuege an einer Traverse (Qt-frei).

Rechnung: Alle Zuege fahren das Trapezprofil mit derselben Beschleunigung
a_max (beschleunigen, fahren, bremsen). Die gemeinsame Zeit T ist die laengste
Einzel-Fahrzeit. Fuer jede Strecke wird die Spitzengeschwindigkeit gesucht, mit
der diese Strecke in genau T gefahren wird (Traverse bleibt waagerecht).
"""

from __future__ import annotations

import math
from typing import Any, Sequence

# Grenzen aus dem Auftrag
_MIN_STRECKEN = 1
_MAX_STRECKEN = 32
_MAX_STRECKE_M = 100.0
_MAX_V = 10.0
_MAX_A = 20.0
_RUNDUNG = 9


def _ist_zahl(wert: Any) -> bool:
    """True, wenn wert eine endliche Zahl ist (bool ist keine Zahl)."""
    if isinstance(wert, bool):
        return False
    if not isinstance(wert, (int, float)):
        return False
    try:
        return math.isfinite(float(wert))
    except (OverflowError, ValueError):
        return False


def _pruefe_strecken(strecken_m: Any) -> list[float]:
    """Liest die Streckenliste und prueft Anzahl, Typ, Endlichkeit und Bereich."""
    if isinstance(strecken_m, (str, bytes)) or not isinstance(strecken_m, Sequence):
        raise ValueError("strecken_m muss eine Liste aus 1 bis 32 Strecken sein.")
    strecken = list(strecken_m)
    if not (_MIN_STRECKEN <= len(strecken) <= _MAX_STRECKEN):
        raise ValueError("strecken_m muss 1 bis 32 Strecken enthalten.")
    ergebnis: list[float] = []
    for strecke in strecken:
        if not _ist_zahl(strecke):
            raise ValueError("Jede Strecke muss eine endliche Zahl sein.")
        wert = float(strecke)
        if not (0.0 <= wert <= _MAX_STRECKE_M):
            raise ValueError("Jede Strecke muss zwischen 0 und 100 m liegen.")
        ergebnis.append(wert)
    return ergebnis


def _pruefe_kenngroesse(wert: Any, name: str, groesst_wert: float) -> float:
    """Prueft eine positive Kenngroesse (v_max oder a_max) und gibt sie zurueck."""
    if not _ist_zahl(wert):
        raise ValueError(f"{name} muss eine endliche Zahl sein.")
    zahl = float(wert)
    if not (0.0 < zahl <= groesst_wert):
        raise ValueError(f"{name} muss groesser als 0 und maximal {groesst_wert} sein.")
    return zahl


def _zeit_einzeln(strecke: float, v_max: float, a_max: float) -> float:
    """Fahrzeit einer Strecke d allein (Trapezprofil oder Dreieck)."""
    if strecke == 0.0:
        return 0.0
    if strecke >= v_max * v_max / a_max:
        return strecke / v_max + v_max / a_max
    return 2.0 * math.sqrt(strecke / a_max)


def _spitzengeschwindigkeit(strecke: float, zeit: float, v_max: float, a_max: float) -> float:
    """Spitzengeschwindigkeit v, mit der die Strecke in der Zeit T liegt."""
    diskriminante = a_max * a_max * zeit * zeit - 4.0 * a_max * strecke
    v = (a_max * zeit - math.sqrt(max(0.0, diskriminante))) / 2.0
    return min(v, v_max)


def gleichlauf(strecken_m: Sequence[float], v_max: float, a_max: float) -> dict:
    """Gibt {"fahrzeit_s": float, "geschw": list[float]} zurueck.

    fahrzeit_s ist die groesste Einzel-Fahrzeit der Strecken (gerundet auf 9
    Stellen), geschw die Spitzengeschwindigkeiten in Eingabereihenfolge.
    """
    strecken = _pruefe_strecken(strecken_m)
    v_max = _pruefe_kenngroesse(v_max, "v_max", _MAX_V)
    a_max = _pruefe_kenngroesse(a_max, "a_max", _MAX_A)

    fahrzeiten = [_zeit_einzeln(strecke, v_max, a_max) for strecke in strecken]
    zeit_gesamt = max(fahrzeiten)

    geschw: list[float] = []
    for strecke in strecken:
        if strecke == 0.0:
            geschw.append(0.0)
            continue
        geschw.append(round(_spitzengeschwindigkeit(strecke, zeit_gesamt, v_max, a_max), _RUNDUNG))

    return {"fahrzeit_s": round(zeit_gesamt, _RUNDUNG), "geschw": geschw}
