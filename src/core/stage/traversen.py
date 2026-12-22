"""Traversen-Stueckliste fuer die Aufbau-Stueckliste (Backlog RIG-1).

Qt-freie Hilfsfunktionen fuer RIG-1: Eine gerade Traversenstrecke wird in
echte Normstuecke zerlegt (ein halbes Stueck laesst sich nicht an zwei
Stellen verwenden). Alle Rechnungen laufen intern in ganzen Zentimetern,
damit keine Gleitkomma-Summen miteinander verglichen werden muessen.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

NORM_LAENGEN: tuple[float, ...] = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0)
MAX_STRECKE_M: float = 100.0


def _cm(wert_m: float) -> int:
    """Meterwert als ganzen Zentimeterwert umrechnen (kaufmaennisch gerundet)."""
    return round(wert_m * 100)


def _pruefe_strecke(laenge_m: float) -> int:
    """Streckenlaenge pruefen und in ganzen Zentimetern zurueckgeben."""
    if not math.isfinite(laenge_m):
        raise ValueError("Die Streckenlaenge muss eine endliche Zahl sein.")
    if laenge_m <= 0:
        raise ValueError("Die Streckenlaenge muss groesser als 0 sein.")
    if laenge_m > MAX_STRECKE_M:
        raise ValueError(
            f"Die Streckenlaenge {laenge_m} m ueberschreitet die maximale "
            f"Streckenlaenge von {MAX_STRECKE_M} m."
        )
    return _cm(laenge_m)


def _pruefe_laengen(laengen: Sequence[float]) -> dict[int, float]:
    """Normlaengen pruefen und auf Zentimeter mit Originalwert abbilden.

    Doppelte Zentimeterwerte werden zusammengefasst; es bleibt jeweils die
    erste vorkommende Normlaenge stehen.
    """
    if laengen is None or len(laengen) == 0:
        raise ValueError("Es muss mindestens eine Normlaenge angegeben werden.")
    stuecke: dict[int, float] = {}
    for laenge in laengen:
        if not math.isfinite(laenge):
            raise ValueError("Jede Normlaenge muss eine endliche Zahl sein.")
        if laenge <= 0:
            raise ValueError("Jede Normlaenge muss groesser als 0 sein.")
        cm = _cm(laenge)
        if cm <= 0:
            raise ValueError("Jede Normlaenge muss groesser als 0 sein.")
        if cm not in stuecke:
            stuecke[cm] = laenge
    return stuecke


def _pruefe_toleranz(toleranz_m: float) -> int:
    """Toleranz pruefen und in ganzen Zentimetern zurueckgeben."""
    if not math.isfinite(toleranz_m):
        raise ValueError("Die Toleranz muss eine endliche Zahl sein.")
    if toleranz_m < 0:
        raise ValueError("Die Toleranz darf nicht negativ sein.")
    return _cm(toleranz_m)


def _dp_tabelle(limit_cm: int, laengen_cm: Sequence[int]) -> list[tuple[int, tuple[int, ...]] | None]:
    """Dynamische Tabelle best[s] als (Anzahl, Liste negativer cm-Werte).

    best[0] ist die leere Auswahl, alle anderen Eintraege sind None, wenn sie
    nicht erreichbar sind. Die Liste liegt aufsteigend nach negativen Werten,
    also absteigend nach Stuecklaenge, sortiert vor.
    """
    best: list[tuple[int, tuple[int, ...]] | None] = [None] * (limit_cm + 1)
    best[0] = (0, ())
    for s in range(1, limit_cm + 1):
        bestes: tuple[int, tuple[int, ...]] | None = None
        for c in laengen_cm:
            if c > s:
                break
            vorher = best[s - c]
            if vorher is None:
                continue
            kandidat = (vorher[0] + 1, tuple(sorted(vorher[1] + (-c,))))
            if bestes is None or kandidat < bestes:
                bestes = kandidat
        best[s] = bestes
    return best


def normstuecke(
    laenge_m: float,
    laengen: Sequence[float] = NORM_LAENGEN,
    toleranz_m: float = 0.01,
) -> list[float]:
    """Strecke in echte Normstuecke zerlegen (Backlog RIG-1).

    Gesucht wird eine Auswahl von Normstuecken (jede Laenge beliebig oft),
    deren Summe S die Bedingung |S - laenge_m| <= toleranz_m erfuellt. Unter
    allen solchen Auswahlen gilt: (a) moeglichst wenige Stuecke, (b) bei
    Gleichstand die Summe am naechsten an der Zielstrecke, (c) bei weiterem
    Gleichstand die absteigend sortierte Liste, die lexikografisch am
    groessten ist (lange Stuecke zuerst).

    Args:
        laenge_m: Gewuenschte Streckenlaenge in Metern (> 0, <= MAX_STRECKE_M).
        laengen: Verfügbare Normlaengen in Metern.
        toleranz_m: Erlaubte Abweichung der Summe in Metern.

    Returns:
        Absteigend sortierte Liste der Stuecklaengen in Metern, jeweils als
        Wert aus `laengen`.

    Raises:
        ValueError: Bei ungueltigen Eingaben oder wenn die Strecke nicht in
            Normlaengen zerlegt werden kann.
    """
    laenge_cm = _pruefe_strecke(laenge_m)
    stuecke_cm = _pruefe_laengen(laengen)
    toleranz_cm = _pruefe_toleranz(toleranz_m)

    limit_cm = laenge_cm + toleranz_cm
    laengen_cm = sorted(stuecke_cm)
    best = _dp_tabelle(limit_cm, laengen_cm)

    start_cm = max(1, laenge_cm - toleranz_cm)
    bester_schluessel: tuple[int, int, tuple[int, ...]] | None = None
    bestes_tupel: tuple[int, tuple[int, ...]] | None = None
    for s in range(start_cm, limit_cm + 1):
        eintrag = best[s]
        if eintrag is None:
            continue
        anzahl, neg_liste = eintrag
        schluessel = (anzahl, abs(s - laenge_cm), neg_liste)
        if bestes_tupel is None or schluessel < bester_schluessel:
            bester_schluessel = schluessel
            bestes_tupel = eintrag

    if bestes_tupel is None:
        raise ValueError(
            f"Eine Strecke von {laenge_m} m ist nicht in Normlaengen "
            f"(Toleranz {toleranz_m} m) darstellbar."
        )

    _, neg_liste = bestes_tupel
    return [stuecke_cm[-cm] for cm in neg_liste]


import math

_MAX_STRECKEN_PRO_STUECKLISTE = 500


def _pruefe_stueckliste_parameter(kg_je_m: float, verbinder_je_stoss: int) -> None:
    """Prueft die Kenngroessen-Parameter von `stueckliste`.

    Args:
        kg_je_m: Gewicht pro Meter, muss eine endliche Zahl >= 0 sein.
        verbinder_je_stoss: Verbinder pro Stoss, muss eine ganze Zahl >= 0
            sein (bool zaehlt hier nicht als ganze Zahl).

    Raises:
        ValueError: Wenn ein Parameter ungueltig ist.
    """
    if isinstance(kg_je_m, bool) or not isinstance(kg_je_m, (int, float)):
        raise ValueError("kg_je_m muss eine Zahl sein.")
    if kg_je_m < 0 or not math.isfinite(kg_je_m):
        raise ValueError("kg_je_m muss >= 0 und endlich sein.")
    if isinstance(verbinder_je_stoss, bool) or not isinstance(verbinder_je_stoss, int):
        raise ValueError("verbinder_je_stoss muss eine ganze Zahl sein.")
    if verbinder_je_stoss < 0:
        raise ValueError("verbinder_je_stoss muss >= 0 sein.")


def _zaehle_stuecke(zaehlung: dict[float, int], zerlegung: list[float]) -> float:
    """Erhoeht die Zaehlung je Normlaenge und liefert die Summe der Stuecke.

    Args:
        zaehlung: Zaehlung pro Normlaenge (wird an Ort und Stelle gefuehrt).
        zerlegung: Zerlegung einer Strecke als Liste von Stuecklaengen.

    Returns:
        Summe der Stuecklaengen dieser Strecke in Metern.
    """
    meter = 0.0
    for stueck in zerlegung:
        zaehlung[stueck] = zaehlung.get(stueck, 0) + 1
        meter += stueck
    return meter


def stueckliste(
    strecken: Sequence[float],
    *,
    laengen: Sequence[float] = NORM_LAENGEN,
    toleranz_m: float = 0.01,
    kg_je_m: float = 0.0,
    verbinder_je_stoss: int = 1,
) -> dict:
    """Stueckliste fuer mehrere gerade Strecken zaehlen.

    Jede Strecke wird einzeln mit `normstuecke` zerlegt; Stuecke werden nicht
    ueber Strecken hinweg geteilt.

    Args:
        strecken: Liste von Streckenlaengen in Metern (maximal 500 Eintraege).
        laengen: Verfügbare Normlaengen in Metern.
        toleranz_m: Erlaubte Abweichung der Summe je Strecke in Metern.
        kg_je_m: Gewicht pro Meter in kg (>= 0, endlich).
        verbinder_je_stoss: Verbinder pro Stoss (ganze Zahl >= 0).

    Returns:
        Dict mit den Schluesseln "stuecke", "je_strecke", "stoesse",
        "verbinder", "meter" und "gewicht_kg".

    Raises:
        ValueError: Bei ungueltigen Parametern, mehr als 500 Strecken oder
            wenn eine Strecke nicht zerlegt werden kann (dann mit Streckennummer).
    """
    _pruefe_stueckliste_parameter(kg_je_m, verbinder_je_stoss)

    if len(strecken) > _MAX_STRECKEN_PRO_STUECKLISTE:
        raise ValueError(
            f"Hoechstens {_MAX_STRECKEN_PRO_STUECKLISTE} Strecken pro Stueckliste "
            f"erlaubt, erhalten wurden {len(strecken)}."
        )

    je_strecke: list[list[float]] = []
    zaehlung: dict[float, int] = {}
    stoesse = 0
    meter_ungerundet = 0.0

    for nummer, laenge in enumerate(strecken, start=1):
        try:
            zerlegung = normstuecke(laenge, laengen, toleranz_m)
        except ValueError as fehler:
            raise ValueError(f"Strecke {nummer}: {fehler}") from fehler
        je_strecke.append(zerlegung)
        stoesse += max(0, len(zerlegung) - 1)
        meter_ungerundet += _zaehle_stuecke(zaehlung, zerlegung)

    stuecke = {
        laenge: anzahl
        for laenge in sorted(zaehlung)
        if (anzahl := zaehlung[laenge]) > 0
    }

    return {
        "stuecke": stuecke,
        "je_strecke": je_strecke,
        "stoesse": stoesse,
        "verbinder": stoesse * verbinder_je_stoss,
        "meter": round(meter_ungerundet, 2),
        "gewicht_kg": round(meter_ungerundet * kg_je_m, 1),
    }
