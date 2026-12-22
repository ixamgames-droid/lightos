"""Kamerafahrt (Ken-Burns) fuer Einzelbilder – Qt-frei, nur Standardbibliothek."""

import math


def _pruefe_rechteck(wert: tuple, name: str) -> tuple[float, float, float, float]:
    """Prueft, ob wert ein gueltiges Rechteck (x, y, w, h) ist.

    Genau 4 Zahlen (nicht bool), endlich, w > 0 und h > 0.
    Gibt das Rechteck als Float-Tuple zurueck.
    """
    if not isinstance(wert, (tuple, list)) or len(wert) != 4:
        raise ValueError(f"{name}: genau 4 Zahlen erwartet")
    for i, v in enumerate(wert):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"{name}: Element {i} ist keine Zahl")
        if not math.isfinite(v):
            raise ValueError(f"{name}: Element {i} ist nicht endlich")
    x, y, w, h = (float(v) for v in wert)
    if w <= 0:
        raise ValueError(f"{name}: Breite muss > 0 sein")
    if h <= 0:
        raise ValueError(f"{name}: Hoehe muss > 0 sein")
    return (x, y, w, h)


def ausschnitt_bei(
    start: tuple[float, float, float, float],
    ende: tuple[float, float, float, float],
    t: float,
    dauer_s: float,
    *,
    kurve: str = "linear",
    schleife: bool = False,
) -> tuple[float, float, float, float]:
    """Berechnet den Ausschnitt (x, y, w, h) zur Zeit t fuer eine Kamerafahrt.

    Parameter:
        start: Startrechteck (x, y, w, h).
        ende: Endrechteck (x, y, w, h).
        t: Aktuelle Zeit in Sekunden.
        dauer_s: Gesamtdauer der Fahrt in Sekunden (0 < dauer_s <= 3600).
        kurve: "linear" oder "weich" (Smoothstep).
        schleife: Wenn True, wird s modulo 1.0 berechnet (Endlosschleife).

    Returns:
        Tuple (x, y, w, h) mit 6 Dezimalstellen gerundet.
    """
    # --- Eingaben pruefen ---
    start_rect = _pruefe_rechteck(start, "start")
    ende_rect = _pruefe_rechteck(ende, "ende")

    if isinstance(t, bool) or not isinstance(t, (int, float)):
        raise ValueError("t: keine Zahl")
    if not math.isfinite(t):
        raise ValueError("t: nicht endlich")

    if isinstance(dauer_s, bool) or not isinstance(dauer_s, (int, float)):
        raise ValueError("dauer_s: keine Zahl")
    if not math.isfinite(dauer_s):
        raise ValueError("dauer_s: nicht endlich")
    if dauer_s <= 0 or dauer_s > 3600:
        raise ValueError("dauer_s: muss im Bereich (0, 3600] liegen")

    if kurve not in ("linear", "weich"):
        raise ValueError(f"kurve: '{kurve}' ist ungueltig, erlaubt sind 'linear' oder 'weich'")

    # --- Fortschritt berechnen ---
    s = float(t) / float(dauer_s)
    if schleife:
        s = s % 1.0
    else:
        s = max(0.0, min(1.0, s))

    # --- Kurve anwenden ---
    if kurve == "weich":
        k = s * s * (3.0 - 2.0 * s)
    else:
        k = s

    # --- Interpolation ---
    result = []
    for a, b in zip(start_rect, ende_rect):
        val = a + (b - a) * k
        result.append(round(val, 6))

    return (result[0], result[1], result[2], result[3])
