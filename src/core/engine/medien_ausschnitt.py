"""Normierten Ausschnitt (Anteile 0..1) in ein Pixel-Rechteck umrechnen."""

import math


def _pruefe_ganzwert(wert: object, name: str, minimum: int, maximum: int) -> int:
    """Prueft, ob wert eine gueltige ganze Zahl im Bereich ist."""
    if isinstance(wert, bool):
        raise ValueError(f"{name} muss eine ganze Zahl sein, nicht bool.")
    if not isinstance(wert, int):
        raise ValueError(f"{name} muss eine ganze Zahl sein.")
    if wert < minimum or wert > maximum:
        raise ValueError(f"{name} muss zwischen {minimum} und {maximum} liegen.")
    return wert


def _pruefe_anteil(wert: object, name: str) -> float:
    """Prueft, ob wert eine endliche Zahl ist, und gibt sie als float zurueck."""
    if isinstance(wert, bool):
        raise ValueError(f"{name} muss eine Zahl sein, nicht bool.")
    if not isinstance(wert, (int, float)):
        raise ValueError(f"{name} muss eine Zahl sein.")
    f = float(wert)
    if not math.isfinite(f):
        raise ValueError(f"{name} muss eine endliche Zahl sein.")
    return f


def pixel_rechteck(
    breite: int,
    hoehe: int,
    x: float = 0.0,
    y: float = 0.0,
    w: float = 1.0,
    h: float = 1.0,
) -> tuple[int, int, int, int]:
    """Rechnet einen normierten Ausschnitt in ein Pixel-Rechteck um.

    Args:
        breite: Quellbreite in Pixeln (1..7680).
        hoehe:  Quellhoehe in Pixeln (1..4320).
        x:      Linke Kante des Ausschnitts als Anteil (0..1).
        y:      Obere Kante des Ausschnitts als Anteil (0..1).
        w:      Breite des Ausschnitts als Anteil (> 0).
        h:      Hoehe des Ausschnitts als Anteil (> 0).

    Returns:
        Tuple (links, oben, breite, hoehe) in Pixeln.

    Raises:
        ValueError: Bei ungueltigen Eingabewerten oder wenn der
                    Ausschnitt ausserhalb der Quelle liegt.
    """
    # 1. Breite und Hoehe pruefen
    breite = _pruefe_ganzwert(breite, "breite", 1, 7680)
    hoehe = _pruefe_ganzwert(hoehe, "hoehe", 1, 4320)

    # 2. Anteile pruefen
    x = _pruefe_anteil(x, "x")
    y = _pruefe_anteil(y, "y")
    w = _pruefe_anteil(w, "w")
    h = _pruefe_anteil(h, "h")

    if w <= 0:
        raise ValueError("w muss groesser als 0 sein.")
    if h <= 0:
        raise ValueError("h muss groesser als 0 sein.")

    # 3. Auf die Quelle begrenzen
    x0 = max(0.0, x)
    y0 = max(0.0, y)
    x1 = min(1.0, x + w)
    y1 = min(1.0, y + h)

    if x1 <= x0 or y1 <= y0:
        raise ValueError("Ausschnitt liegt ausserhalb der Quelle.")

    # 4. In Pixel umrechnen
    links = math.floor(x0 * breite)
    oben = math.floor(y0 * hoehe)
    rechts = math.ceil(x1 * breite)
    unten = math.ceil(y1 * hoehe)

    # 5. Mindestens 1 Pixel sicherstellen
    if rechts - links < 1:
        rechts = links + 1
        if rechts > breite:
            links = breite - 1
            rechts = breite

    if unten - oben < 1:
        unten = oben + 1
        if unten > hoehe:
            oben = hoehe - 1
            unten = hoehe

    # 6. Rueckgabe als int-Tupel
    return (int(links), int(oben), int(rechts - links), int(unten - oben))
