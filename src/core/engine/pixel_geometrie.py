"""Pixelgeometrie fuer ein massstabsgetreues Pixel-Panel (Qt-frei).

Berechnet Pixelabstaende in mm und die Weltposition der Pixel-Mitten
in Metern (Ursprung in der Panelmitte, y-Achse nach oben).
"""

import math


def _pruefe_ganzzahl(wert: object, name: str) -> int:
    """Prueft, ob wert eine gueltige Ganzzahl im Bereich 1..1000 ist.

    bool wird abgelehnt.
    """
    if isinstance(wert, bool) or not isinstance(wert, int):
        raise ValueError(f"{name} muss eine ganze Zahl sein (nicht bool).")
    if not (1 <= wert <= 1000):
        raise ValueError(f"{name} muss zwischen 1 und 1000 liegen, war {wert}.")
    return wert


def _pruefe_mass(wert: object, name: str) -> float:
    """Prueft, ob wert eine gueltige Zahl (nicht bool) ist: endlich, 0 < x <= 20000."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        raise ValueError(f"{name} muss eine Zahl sein (nicht bool).")
    if not math.isfinite(wert):
        raise ValueError(f"{name} muss endlich sein, war {wert}.")
    if not (0 < wert <= 20000):
        raise ValueError(f"{name} muss 0 < x <= 20000 erfuellen, war {wert}.")
    return float(wert)


def _validiere(breite_px: object, hoehe_px: object,
               breite_mm: object, hoehe_mm: object) -> tuple[int, int, float, float]:
    """Gemeinsame Validierung fuer beide oeffentlichen Funktionen."""
    bpx = _pruefe_ganzzahl(breite_px, "breite_px")
    hpx = _pruefe_ganzzahl(hoehe_px, "hoehe_px")
    if bpx * hpx > 100000:
        raise ValueError(
            f"breite_px * hoehe_px darf 100000 nicht ueberschreiten, war {bpx * hpx}."
        )
    bmm = _pruefe_mass(breite_mm, "breite_mm")
    hmm = _pruefe_mass(hoehe_mm, "hoehe_mm")
    return bpx, hpx, bmm, hmm


def pixelabstand_mm(breite_px: int, hoehe_px: int,
                    breite_mm: float, hoehe_mm: float) -> tuple[float, float]:
    """Gibt den Pixelabstand in mm zurueck, auf 3 Nachkommastellen gerundet.

    Parameter:
        breite_px: Anzahl Spalten (1..1000).
        hoehe_px:  Anzahl Zeilen (1..1000).
        breite_mm: Panelbreite in mm (0 < x <= 20000).
        hoehe_mm:  Panelhoehe in mm (0 < x <= 20000).

    Returns:
        Tuple (Schrittweite_x, Schrittweite_y) in mm.
    """
    bpx, hpx, bmm, hmm = _validiere(breite_px, hoehe_px, breite_mm, hoehe_mm)
    return (round(bmm / bpx, 3), round(hmm / hpx, 3))


def pixel_mitten_m(breite_px: int, hoehe_px: int,
                   breite_mm: float, hoehe_mm: float) -> list[tuple[float, float]]:
    """Gibt die Weltposition aller Pixel-Mitten in Metern zurueck.

    Reihenfolge: zeilenweise, Zeile 0 = oben, Spalte 0 = links.
    Koordinatensystem: Ursprung in der Panelmitte, y nach oben, Einheit Meter.
    Jeder Wert ist auf 6 Nachkommastellen gerundet.

    Parameter:
        breite_px: Anzahl Spalten (1..1000).
        hoehe_px:  Anzahl Zeilen (1..1000).
        breite_mm: Panelbreite in mm (0 < x <= 20000).
        hoehe_mm:  Panelhoehe in mm (0 < x <= 20000).

    Returns:
        Liste von (x, y)-Tupeln in Metern.
    """
    bpx, hpx, bmm, hmm = _validiere(breite_px, hoehe_px, breite_mm, hoehe_mm)
    ax = bmm / bpx
    ay = hmm / hpx
    mitten = []
    for r in range(hpx):
        for c in range(bpx):
            x = round(((c + 0.5) * ax - bmm / 2) / 1000, 6)
            y = round((hmm / 2 - (r + 0.5) * ay) / 1000, 6)
            mitten.append((x, y))
    return mitten
