"""Zeichenprogramm: Bresenham-Linien und Pinselstrich (Qt-frei)."""


def _pruefe_ganzzahl(wert: object, name: str) -> int:
    """Prueft, ob wert eine gueltige ganze Zahl ist (bool ist KEINE Zahl).

    Args:
        wert: Zu pruefender Wert.
        name: Name fuer die Fehlermeldung.

    Returns:
        Der Wert als int.

    Raises:
        ValueError: Wenn wert keine ganze Zahl ist.
    """
    if isinstance(wert, bool) or not isinstance(wert, int):
        raise ValueError(f"{name} muss eine ganze Zahl sein, erhalten: {wert!r}")
    return wert


def linie(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    """Ganzzahlige Bresenham-Linie von (x0, y0) nach (x1, y1).

    Alle vier Koordinaten muessen ganze Zahlen mit Betrag <= 10000 sein.
    Beide Endpunkte sind enthalten, erster Punkt ist (x0, y0).

    Args:
        x0: Start-X.
        y0: Start-Y.
        x1: Ziel-X.
        y1: Ziel-Y.

    Returns:
        Liste von (x, y)-Paaren entlang der Linie.

    Raises:
        ValueError: Wenn ein Wert keine ganze Zahl ist oder ausserhalb
            [-10000, 10000] liegt.
    """
    for name, wert in [("x0", x0), ("y0", y0), ("x1", x1), ("y1", y1)]:
        _pruefe_ganzzahl(wert, name)
        if wert < -10000 or wert > 10000:
            raise ValueError(
                f"{name} muss im Bereich [-10000, 10000] liegen, erhalten: {wert}"
            )

    punkte: list[tuple[int, int]] = []
    dx = abs(x1 - x0)
    sx = 1 if x0 < x1 else -1
    dy = -abs(y1 - y0)
    sy = 1 if y0 < y1 else -1
    err = dx + dy

    cx, cy = x0, y0
    while True:
        punkte.append((cx, cy))
        if cx == x1 and cy == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            cx += sx
        if e2 <= dx:
            err += dx
            cy += sy

    return punkte


def pinselstrich(
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    breite: int,
    hoehe: int,
    *,
    groesse: int = 1,
) -> list[tuple[int, int]]:
    """Pinselstrich entlang einer Bresenham-Linie.

    Fuer jeden Punkt der Linie wird ein Quadrat der Seite *groesse*
    gezeichnet (linke obere Ecke bei (x - off, y - off),
    off = (groesse - 1) // 2). Zellen werden zeilenweise durchlaufen
    (dy aussen, dx innen), nur wenn sie im Bereich
    [0, breite) x [0, hoehe) liegen. Jede Zelle erscheint nur einmal
    (erstes Auftreten, Reihenfolge bleibt erhalten).

    Args:
        x0: Start-X der Linie.
        y0: Start-Y der Linie.
        x1: Ziel-X der Linie.
        y1: Ziel-Y der Linie.
        breite: Breite des Rasters (1..1000).
        hoehe: Hoehe des Rasters (1..1000).
        groesse: Kantenlaenge des Pinselquadrats (1..9).

    Returns:
        Liste eindeutiger (x, y)-Zellen in Reihenfolge des ersten Auftretens.

    Raises:
        ValueError: Wenn Parameter ungueltig sind.
    """
    for name, wert in [("breite", breite), ("hoehe", hoehe), ("groesse", groesse)]:
        _pruefe_ganzzahl(wert, name)
    if breite < 1 or breite > 1000:
        raise ValueError(f"breite muss 1..1000 sein, erhalten: {breite}")
    if hoehe < 1 or hoehe > 1000:
        raise ValueError(f"hoehe muss 1..1000 sein, erhalten: {hoehe}")
    if groesse < 1 or groesse > 9:
        raise ValueError(f"groesse muss 1..9 sein, erhalten: {groesse}")

    linienpunkte = linie(x0, y0, x1, y1)
    off = (groesse - 1) // 2

    gesehen: set[tuple[int, int]] = set()
    ergebnis: list[tuple[int, int]] = []

    for px, py in linienpunkte:
        for dy in range(groesse):
            for dx in range(groesse):
                zx = px - off + dx
                zy = py - off + dy
                if 0 <= zx < breite and 0 <= zy < hoehe:
                    if (zx, zy) not in gesehen:
                        gesehen.add((zx, zy))
                        ergebnis.append((zx, zy))

    return ergebnis
