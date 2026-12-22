"""Farbkorrektur fuer die Matrix-Medien-Ebene (Qt-frei, nur Standardbibliothek).

Korrigiert eine zeilenweise (row-major) Liste von Pixeln, wie sie die
Matrix-Medien-Ebene liefert: Liste von (r, g, b)-Tupeln mit ganzen Werten
0..255. Die Korrekturreihenfolge ist fest: Saettigung, Kontrast, Helligkeit,
Begrenzen, Gamma.
"""

from math import isfinite

_MAX_PIXEL: int = 7680 * 4320
_LUMA_R: float = 0.299
_LUMA_G: float = 0.587
_LUMA_B: float = 0.114


def _pruefe_parameter(name: str, wert: object, minimum: float, maximum: float) -> float:
    """Einen Parameter pruefen: Zahl, endlich und im Bereich minimum..maximum."""
    try:
        z = float(wert)
    except (TypeError, ValueError):
        raise ValueError(f"{name} muss eine Zahl sein") from None
    if not isfinite(z) or z < minimum or z > maximum:
        raise ValueError(
            f"{name} liegt ausserhalb des erlaubten Bereichs "
            f"{minimum}..{maximum} (einschliesslich)"
        )
    return z


def _pruefe_pixel(index: int, pixel: object) -> tuple[int, int, int]:
    """Ein einzelnes Pixel pruefen und als Tupel aus ganzen Werten liefern."""
    try:
        kanaele = list(pixel)
    except TypeError:
        raise ValueError(f"Pixel {index} ist keine Folge von drei Zahlen") from None
    if len(kanaele) != 3:
        raise ValueError(f"Pixel {index} hat {len(kanaele)} statt 3 Kanalwerte")
    werte: list[int] = []
    for k in kanaele:
        if isinstance(k, bool) or not isinstance(k, int):
            raise ValueError(f"Pixel {index} enthaelt keine ganze Zahl")
        if k < 0 or k > 255:
            raise ValueError(f"Pixel {index} hat einen Kanalwert ausserhalb von 0..255")
        werte.append(k)
    return (werte[0], werte[1], werte[2])


def _begrenzen(x: float) -> float:
    """Wert auf 0..1 begrenzen."""
    if x < 0.0:
        return 0.0
    if x > 1.0:
        return 1.0
    return x


def _korrigiere_kanal(x: float, *, kontrast: float, helligkeit: float,
                      exponent: float) -> float:
    """Kontrast, Helligkeit, Begrenzen und Gamma fuer einen normierten Kanal."""
    x = (x - 0.5) * kontrast + 0.5
    x = x * helligkeit
    x = _begrenzen(x)
    return x ** exponent


def korrigieren(pixel, *, helligkeit=1.0, kontrast=1.0, saettigung=1.0,
                gamma=1.0) -> list[tuple[int, int, int]]:
    """Pixel der Matrix-Medien-Ebene farbkorrigieren.

    Args:
        pixel: zeilenweise Liste von (r, g, b)-Tupeln mit Werten 0..255.
        helligkeit: Multiplikator nach der Korrektion, 0..4.
        kontrast: Multiplikator um die Mitte 0.5, 0..4.
        saettigung: Staerkung der Abweichung vom Luma-Wert, 0..4.
        gamma: Gamma-Wert fuer die Kennlinie, 0.1..10.

    Returns:
        Neue Liste von (r, g, b)-Tupeln mit Werten 0..255. Bei neutralen
        Parametern (alle 1.0) die Eingabewerte unveraendert.
    """
    helligkeit_w = _pruefe_parameter("helligkeit", helligkeit, 0.0, 4.0)
    kontrast_w = _pruefe_parameter("kontrast", kontrast, 0.0, 4.0)
    saettigung_w = _pruefe_parameter("saettigung", saettigung, 0.0, 4.0)
    gamma_w = _pruefe_parameter("gamma", gamma, 0.1, 10.0)

    try:
        daten = list(pixel)
    except TypeError:
        raise ValueError("pixel ist keine Folge von Pixeln") from None

    anzahl = len(daten)
    if anzahl > _MAX_PIXEL:
        raise ValueError(f"zu viele Pixel: {anzahl} > {_MAX_PIXEL}")
    if anzahl == 0:
        return []

    geprueft: list[tuple[int, int, int]] = [
        _pruefe_pixel(i, p) for i, p in enumerate(daten)
    ]

    if (helligkeit_w == 1.0 and kontrast_w == 1.0
            and saettigung_w == 1.0 and gamma_w == 1.0):
        return geprueft

    exponent = 1.0 / gamma_w
    ergebnis: list[tuple[int, int, int]] = []
    for r0, g0, b0 in geprueft:
        r = r0 / 255.0
        g = g0 / 255.0
        b = b0 / 255.0
        luma = _LUMA_R * r + _LUMA_G * g + _LUMA_B * b
        r = luma + (r - luma) * saettigung_w
        g = luma + (g - luma) * saettigung_w
        b = luma + (b - luma) * saettigung_w
        r = _korrigiere_kanal(r, kontrast=kontrast_w, helligkeit=helligkeit_w,
                              exponent=exponent)
        g = _korrigiere_kanal(g, kontrast=kontrast_w, helligkeit=helligkeit_w,
                              exponent=exponent)
        b = _korrigiere_kanal(b, kontrast=kontrast_w, helligkeit=helligkeit_w,
                              exponent=exponent)
        ergebnis.append((int(round(r * 255)), int(round(g * 255)),
                         int(round(b * 255))))
    return ergebnis


def korrigieren_schnell(pixel, *, helligkeit=1.0, kontrast=1.0, saettigung=1.0,
                        gamma=1.0) -> list[tuple[int, int, int]]:
    """Dieselbe Rechnung wie :func:`korrigieren` mit numpy, fuer den Render-Takt.

    Ohne Pruefung der Pixel (sie kommen aus ``matrix_media``), die Parameter
    werden wie dort geprueft. Gemessen bei 5000 Pixeln: rund 3 statt 12 ms;
    der Takt hat 22,7 ms fuer alles.
    """
    h = _pruefe_parameter("helligkeit", helligkeit, 0.0, 4.0)
    k = _pruefe_parameter("kontrast", kontrast, 0.0, 4.0)
    s = _pruefe_parameter("saettigung", saettigung, 0.0, 4.0)
    g = _pruefe_parameter("gamma", gamma, 0.1, 10.0)
    if not pixel:
        return []
    import numpy as np
    x = np.array(pixel, dtype=np.float64) / 255.0
    luma = (_LUMA_R * x[:, 0] + _LUMA_G * x[:, 1] + _LUMA_B * x[:, 2])[:, None]
    x = luma + (x - luma) * s
    x = np.clip(((x - 0.5) * k + 0.5) * h, 0.0, 1.0)
    if g != 1.0:
        x = x ** (1.0 / g)
    r, gr, b = np.rint(x * 255.0).astype(int).T.tolist()
    return list(zip(r, gr, b))
