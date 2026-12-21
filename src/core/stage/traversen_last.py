"""Lastverteilung fuer eine gerade Traverse mit genau zwei Aufhaengepunkten.

Auftrag RIG-1 (Backlog RIG-1: "Gewichte je Traverse, je Aufhaengepunkt und
gesamt"). Die Traverse liegt auf der x-Achse: x = 0 ist der Anfang,
x = laenge_m ist das Ende. Die Aufhaengepunkte sind ein Paar (a, b) mit
0 <= a < b <= laenge_m.

Gelastet wird mit Punktlasten (Geraete) an beliebigen Stellen - auch ausserhalb
der Aufhaengepunkte (Kragarm) ist erlaubt - sowie mit dem Eigengewicht
(kg_je_m * laenge_m) als Einzellast in der Traverse-Mitte. Die Verteilung auf
die beiden Aufhaengepunkte erfolgt ueber das Momentengleichgewicht um a.

Alle Werte sind Massen in kg, es wird nicht in Newton umgerechnet.

Naeherung fuer die Planung, ersetzt keine Statik.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

__all__ = ["punktlasten"]

_MAX_LAENGE_M = 100.0
_MAX_LASTEN = 1000
_ABHEBE_TOLERANZ = 1e-9


def _endliche_zahl(wert: Any, name: str) -> float:
    """Wert als endliche float-Zahl zurueckgeben, sonst ValueError (deutsch)."""
    try:
        zahl = float(wert)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} muss eine Zahl sein, erhalten: {wert!r}") from exc
    if not math.isfinite(zahl):
        raise ValueError(f"{name} muss eine endliche Zahl sein, erhalten: {wert!r}")
    return zahl


def _aufhaengepunkte_pruefen(punkte_m: Any, laenge_m: float) -> tuple[float, float]:
    """Die zwei Aufhaengepunkte pruefen und als (a, b) zurueckgeben."""
    try:
        punkte: Sequence[Any] = list(punkte_m)
    except TypeError as exc:
        raise ValueError("punkte_m muss genau zwei Aufhaengepunkte enthalten") from exc
    if len(punkte) != 2:
        raise ValueError(
            f"punkte_m muss genau zwei Aufhaengepunkte enthalten, erhalten: {len(punkte)}"
        )
    a = _endliche_zahl(punkte[0], "aufhaengepunkt a_m")
    b = _endliche_zahl(punkte[1], "aufhaengepunkt b_m")
    if a < 0.0 or a > laenge_m:
        raise ValueError(
            f"aufhaengepunkt a_m liegt ausserhalb der Traverse (0 bis {laenge_m}): {a}"
        )
    if b < 0.0 or b > laenge_m:
        raise ValueError(
            f"aufhaengepunkt b_m liegt ausserhalb der Traverse (0 bis {laenge_m}): {b}"
        )
    if a >= b:
        raise ValueError(
            f"aufhaengepunkt a_m muss kleiner als aufhaengepunkt b_m sein: {a} >= {b}"
        )
    return a, b


def _lasten_pruefen(lasten: Any, laenge_m: float) -> list[tuple[float, float]]:
    """Punktlasten pruefen und als Liste von (x_m, kg) zurueckgeben."""
    try:
        roh: Iterable[Any] = list(lasten)
    except TypeError as exc:
        raise ValueError("lasten muss eine Folge von (x_m, kg)-Paaren sein") from exc
    eintraege = list(roh)
    if len(eintraege) > _MAX_LASTEN:
        raise ValueError(
            f"maximal {_MAX_LASTEN} Lasten erlaubt, erhalten: {len(eintraege)}"
        )
    prueflasten: list[tuple[float, float]] = []
    for index, eintrag in enumerate(eintraege):
        try:
            paar = list(eintrag)
        except TypeError as exc:
            raise ValueError(
                f"lasten[{index}] muss ein Paar (x_m, kg) sein"
            ) from exc
        if len(paar) != 2:
            raise ValueError(
                f"lasten[{index}] muss ein Paar (x_m, kg) sein, erhalten: {len(paar)}"
            )
        x_m = _endliche_zahl(paar[0], f"lasten[{index}].x_m")
        kg = _endliche_zahl(paar[1], f"lasten[{index}].kg")
        if x_m < 0.0 or x_m > laenge_m:
            raise ValueError(
                f"lasten[{index}].x_m liegt ausserhalb der Traverse (0 bis {laenge_m}): {x_m}"
            )
        if kg < 0.0:
            raise ValueError(f"lasten[{index}].kg muss >= 0 sein: {kg}")
        prueflasten.append((x_m, kg))
    return prueflasten


def punktlasten(
    laenge_m: float,
    punkte_m: Sequence[float],
    lasten: Iterable[Sequence[float]] = (),
    *,
    kg_je_m: float = 0.0,
) -> dict:
    """Lasten einer Traverse mit zwei Aufhaengepunkten je Punkt berechnen.

    Args:
        laenge_m: Laenge der Traverse in m, 0 < laenge_m <= 100.
        punkte_m: Aufhaengepunkte (a, b) in m mit 0 <= a < b <= laenge_m.
        lasten: Punktlasten als (x_m, kg), x_m darf auch ausserhalb der
            Aufhaengepunkte liegen (Kragarm), kg >= 0.
        kg_je_m: Eigengewicht je Meter in kg/m, wird als Einzellast in der
            Traverse-Mitte angesetzt.

    Returns:
        dict mit {"a_kg": float, "b_kg": float, "gesamt_kg": float,
        "abheben": bool}; die Massen sind auf 2 Nachkommastellen gerundet,
        "abheben" ist True, wenn ein ungerundeter Aufhaengepunkt negativ ist
        (die Traverse wuerde dort nach oben ziehen).

    Raises:
        ValueError: Bei ungueltigen oder unendlichen Werten, falscher Anzahl
            von Aufhaengepunkten oder zuvielen Lasten.
    """
    laenge = _endliche_zahl(laenge_m, "laenge_m")
    if laenge <= 0.0 or laenge > _MAX_LAENGE_M:
        raise ValueError(
            f"laenge_m muss groesser 0 und <= {_MAX_LAENGE_M} sein: {laenge}"
        )

    je_meter = _endliche_zahl(kg_je_m, "kg_je_m")
    if je_meter < 0.0:
        raise ValueError(f"kg_je_m muss >= 0 sein: {je_meter}")

    a, b = _aufhaengepunkte_pruefen(punkte_m, laenge)
    alle_lasten = _lasten_pruefen(lasten, laenge)
    # Eigengewicht als Einzellast in der Mitte der Traverse
    alle_lasten.append((laenge / 2.0, je_meter * laenge))

    gesamt = sum(kg for _, kg in alle_lasten)
    # Momentengleichgewicht um den Aufhaengepunkt a
    moment_b = sum(kg * (x_m - a) for x_m, kg in alle_lasten)
    f_b = moment_b / (b - a)
    f_a = gesamt - f_b

    abheben = f_a < -_ABHEBE_TOLERANZ or f_b < -_ABHEBE_TOLERANZ
    return {
        "a_kg": round(f_a, 2),
        "b_kg": round(f_b, 2),
        "gesamt_kg": round(gesamt, 2),
        "abheben": bool(abheben),
    }
