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



_BELASTUNG_MAX_EINTRAEGE = 200
_BELASTUNG_STUFE_KNAPP = 0.8
_BELASTUNG_STUFE_ZU_HOCH = 1.0


def _belastung_endlich(wert: object, name: str) -> float:
    """Wert als endliche float-Zahl pruefen.

    Args:
        wert: Zu pruefender Wert (irgendein Typ, der in float wandelbar ist).
        name: Name fuer die Fehlermeldung.

    Returns:
        Der Wert als float, garantiert endlich (weder NaN noch unendlich).

    Raises:
        ValueError: Wenn der Wert keine Zahl ist oder NaN/unendlich ist.
    """
    try:
        zahl = float(wert)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} muss eine Zahl sein: {wert!r}") from exc
    if not math.isfinite(zahl):
        raise ValueError(f"{name} muss endlich sein (kein NaN/inf): {wert!r}")
    return zahl


def _belastung_tabelle_pruefen(tabelle: object) -> list[tuple[float, float]]:
    """Belastungstabelle pruefen und als Liste von (spannweite, zulaessig) liefern.

    Args:
        tabelle: Liste von (spannweite_m, zulaessig_kg) mit mindestens 2 und
            hoechstens 200 Eintraegen.

    Returns:
        Neue Liste mit (spannweite_m, zulaessig_kg) als float-Paaren, die
            Eingabe bleibt unveraendert.

    Raises:
        ValueError: Bei falscher Anzahl, ungueltigen Werten, nicht streng
            aufsteigenden Spannweiten oder steigender zulassiger Last.
    """
    if tabelle is None:
        raise ValueError("tabelle darf nicht None sein")
    try:
        eintraege = list(tabelle)
    except TypeError as exc:
        raise ValueError(
            f"tabelle muss eine Liste von (spannweite_m, zulaessig_kg) sein: {tabelle!r}"
        ) from exc

    anzahl = len(eintraege)
    if anzahl < 2:
        raise ValueError(f"tabelle braucht mindestens 2 Eintraege: {anzahl}")
    if anzahl > _BELASTUNG_MAX_EINTRAEGE:
        raise ValueError(
            "tabelle darf hoechstens "
            f"{_BELASTUNG_MAX_EINTRAEGE} Eintraege haben: {anzahl}"
        )

    punkte: list[tuple[float, float]] = []
    for index, eintrag in enumerate(eintraege):
        try:
            paar = tuple(eintrag)
        except TypeError as exc:
            raise ValueError(
                f"tabelle[{index}] muss ein Paar (spannweite_m, zulaessig_kg) sein: "
                f"{eintrag!r}"
            ) from exc
        if len(paar) != 2:
            raise ValueError(
                f"tabelle[{index}] muss genau 2 Werte haben (spannweite_m, "
                f"zulaessig_kg): {eintrag!r}"
            )

        spanne = _belastung_endlich(paar[0], f"tabelle[{index}].spannweite_m")
        zulaessig = _belastung_endlich(paar[1], f"tabelle[{index}].zulaessig_kg")
        if spanne <= 0.0:
            raise ValueError(
                f"tabelle[{index}].spannweite_m muss > 0 sein: {spanne}"
            )
        if zulaessig <= 0.0:
            raise ValueError(
                f"tabelle[{index}].zulaessig_kg muss > 0 sein: {zulaessig}"
            )

        if punkte:
            letzte_spanne, letzte_last = punkte[-1]
            if spanne <= letzte_spanne:
                raise ValueError(
                    "Spannweiten der Tabelle muessen streng aufsteigend sein: "
                    f"tabelle[{index}] = {spanne} <= {letzte_spanne}"
                )
            if zulaessig > letzte_last:
                raise ValueError(
                    "Die zulaessige Last der Tabelle darf mit der Spannweite nicht "
                    f"steigen: tabelle[{index}] = {zulaessig} > {letzte_last}"
                )
        punkte.append((spanne, zulaessig))

    return punkte


def _belastung_wert(spanne: float, punkte: list[tuple[float, float]]) -> tuple[float, bool]:
    """Zulaessige Gleichlast fuer eine Spannweite aus der Tabelle bestimmen.

    Args:
        spanne: Gewuenschte Spannweite in m (positiv, endlich).
        punkte: Gepruefte Tabelle als aufsteigende (spannweite, zulaessig)-Paare.

    Returns:
        (zulaessig_kg, ausserhalb). Bei Stuetzstellen wird linear interpoliert,
        auf einem Tabellenpunkt gilt dessen Wert. Unterhalb des ersten
        Punkts gilt der erste Wert, oberhalb des letzten 0 (keine
        Extrapolation nach aussen); in beiden Faellen ist "ausserhalb" True.
    """
    if spanne < punkte[0][0]:
        return punkte[0][1], True
    if spanne > punkte[-1][0]:
        return 0.0, True

    for index in range(len(punkte) - 1):
        x0, y0 = punkte[index]
        x1, y1 = punkte[index + 1]
        if spanne <= x1:
            if spanne == x0:
                return y0, False
            anteil = (spanne - x0) / (x1 - x0)
            return y0 + (y1 - y0) * anteil, False

    return punkte[-1][1], False


def _belastung_stufe(auslastung: float) -> str:
    """Auslastung in eine Rechenstufe einordnen.

    Args:
        auslastung: Ungerundete Auslastung (darf unendlich sein).

    Returns:
        "ok" bei auslastung <= 0.8, "knapp" bei 0.8 < auslastung <= 1.0,
        sonst "zu_hoch".
    """
    if auslastung <= _BELASTUNG_STUFE_KNAPP:
        return "ok"
    if auslastung <= _BELASTUNG_STUFE_ZU_HOCH:
        return "knapp"
    return "zu_hoch"


def belastung_pruefen(spannweite_m, last_kg, tabelle) -> dict:
    """Gleichlast gegen die Hersteller-Belastungstabelle pruefen (Hinweis).

    Args:
        Spannweite und Last werden gegen eine Tabelle von (spannweite_m,
        zulaessig_kg) abgeglichen; dazwischen wird linear interpoliert.

    Args:
        spannweite_m: Spannweite der Traverse in m, muss > 0 und endlich sein.
        last_kg: Gleichlast in kg, muss >= 0 und endlich sein.
        tabelle: Liste von (spannweite_m, zulaessig_kg), mindestens 2 und
            hoechstens 200 Eintraege, Spannweiten streng aufsteigend,
            zulaessig_kg > 0 und endlich, zulaessige Last darf nicht steigen.

    Returns:
        dict mit {"zulaessig_kg": float (1 Nachkommastelle),
        "auslastung": float (3 Nachkommastellen, bei zulaessig 0 inf),
        "stufe": "ok" | "knapp" | "zu_hoch", "ausserhalb": bool}.
        Die Stufe wird aus der ungerundeten Auslastung bestimmt.

    Raises:
        ValueError: Bei ungueltigen oder unendlichen Werten, negativer Last,
        Spannweite <= 0 oder einer ungueltigen Tabelle.
    """
    spanne = _belastung_endlich(spannweite_m, "spannweite_m")
    if spanne <= 0.0:
        raise ValueError(f"spannweite_m muss groesser 0 sein: {spanne}")

    laste = _belastung_endlich(last_kg, "last_kg")
    if laste < 0.0:
        raise ValueError(f"last_kg muss >= 0 sein: {laste}")

    punkte = _belastung_tabelle_pruefen(tabelle)
    zulaessig, ausserhalb = _belastung_wert(spanne, punkte)

    if zulaessig <= 0.0:
        auslastung = float("inf")
    else:
        auslastung = laste / zulaessig

    stufe = _belastung_stufe(auslastung)
    auslastung_rund = (
        auslastung if auslastung == float("inf") else round(auslastung, 3)
    )
    return {
        "zulaessig_kg": round(zulaessig, 1),
        "auslastung": auslastung_rund,
        "stufe": str(stufe),
        "ausserhalb": bool(ausserhalb),
    }
