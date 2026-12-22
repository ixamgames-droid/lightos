"""VCB-51c: Mischarten fuer die Zeichen-Ebene des VC-Pixelrasters.

Bekannte Mischarten: normal, addieren, multiplizieren, aufhellen,
abdunkeln, differenz.  Jede Art liefert einen Zielwert *z* aus
dem Darunterliegenden *u* und dem gemalten Wert *w*;  das
Endergebnis ist dann  u + (z - u) * pegel  (gerundet, 0..255).
"""

import math

MISCHARTEN: tuple[str, ...] = (
    "normal",
    "addieren",
    "multiplizieren",
    "aufhellen",
    "abdunkeln",
    "differenz",
)


def _pruefe_ganzzahl(wert: object, name: str) -> int:
    """Prueft, ob *wert* eine ganzzahlige Zahl im Bereich 0..255 ist.

    bool ist explizit ausgeschlossen.

    Args:
        wert: Zu pruefender Wert.
        name: Name fuer die Fehlermeldung.

    Returns:
        Der Wert als int.

    Raises:
        ValueError: Wenn der Typ nicht passt oder der Bereich verletzt wird.
    """
    if isinstance(wert, bool):
        raise ValueError(f"{name} muss eine ganze Zahl sein, nicht bool.")
    if not isinstance(wert, int):
        raise ValueError(f"{name} muss eine ganze Zahl sein, nicht {type(wert).__name__}.")
    if not (0 <= wert <= 255):
        raise ValueError(f"{name} muss zwischen 0 und 255 liegen, ist aber {wert}.")
    return wert


def _pruefe_pegel(pegel: object) -> float:
    """Prueft, ob *pegel* eine endliche Zahl im Bereich 0..1 ist.

    bool ist explizit ausgeschlossen.

    Args:
        pegel: Zu pruefender Pegelwert.

    Returns:
        Der Pegel als float.

    Raises:
        ValueError: Wenn der Typ nicht passt oder der Bereich verletzt wird.
    """

    if isinstance(pegel, bool):
        raise ValueError("Pegel muss eine Zahl sein, nicht bool.")
    if not isinstance(pegel, (int, float)):
        raise ValueError(f"Pegel muss eine Zahl sein, nicht {type(pegel).__name__}.")
    pegel = float(pegel)
    if not math.isfinite(pegel):
        raise ValueError(f"Pegel muss endlich sein, ist aber {pegel}.")
    if not (0.0 <= pegel <= 1.0):
        raise ValueError(f"Pegel muss zwischen 0 und 1 liegen, ist aber {pegel}.")
    return pegel


def _zielwert(u: int, w: int, art: str) -> int | float:
    """Berechnet den Zielwert *z* fuer die angegebene Mischart.

    Args:
        u: Darunterliegender Farbwert (0..255).
        w: Gemalter Farbwert (0..255).
        art: Name der Mischart.

    Returns:
        Zielwert als int oder float.

    Raises:
        ValueError: Wenn die Mischart unbekannt ist.
    """
    if art == "normal":
        return w
    if art == "addieren":
        return min(255, u + w)
    if art == "multiplizieren":
        return u * w / 255
    if art == "aufhellen":
        return max(u, w)
    if art == "abdunkeln":
        return min(u, w)
    if art == "differenz":
        return abs(u - w)
    raise ValueError(f"Unbekannte Mischart: {art!r}. Erlaubt sind {MISCHARTEN}.")


def mischen(u: int, w: int, pegel: float, art: str = "normal") -> int:
    """Mischt einen gemalten Farbwert *w* mit dem darunterliegenden *u*.

    Die Mischart bestimmt einen Zielwert *z*;  das Endergebnis ist
    ``u + (z - u) * pegel``, gerundet und auf 0..255 begrenzt.

    Args:
        u: Darunterliegender Farbwert (0..255, int).
        w: Gemalter Farbwert (0..255, int).
        pegel: Mischpegel (0..1, int/float, nicht bool).
        art: Mischart (Standard: ``"normal"``).

    Returns:
        Gemischter Farbwert als int in 0..255.

    Raises:
        ValueError: Bei ungueltigen Werten oder unbekannter Mischart.
    """
    u = _pruefe_ganzzahl(u, "u")
    w = _pruefe_ganzzahl(w, "w")
    pegel = _pruefe_pegel(pegel)
    z = _zielwert(u, w, art)
    ergebnis = u + (z - u) * pegel
    return max(0, min(255, int(round(ergebnis))))


def mischen_rgb(
    u_rgb: tuple[int, ...],
    w_rgb: tuple[int, ...],
    pegel: float,
    art: str = "normal",
) -> tuple[int, int, int]:
    """Mischt zwei RGB-Farben kanalweise mit ``mischen()``.

    Args:
        u_rgb: Darunterliegende Farbe als (R, G, B).
        w_rgb: Gemalte Farbe als (R, G, B).
        pegel: Mischpegel (0..1).
        art: Mischart (Standard: ``"normal"``).

    Returns:
        Gemischte Farbe als (R, G, B).

    Raises:
        ValueError: Wenn eine Folge nicht genau 3 Werte enthaelt
                    oder ein Kanalwert ungueltig ist.
    """
    if len(u_rgb) != 3:
        raise ValueError(f"u_rgb muss genau 3 Werte haben, hat aber {len(u_rgb)}.")
    if len(w_rgb) != 3:
        raise ValueError(f"w_rgb muss genau 3 Werte haben, hat aber {len(w_rgb)}.")
    return tuple(
        mischen(u_rgb[i], w_rgb[i], pegel, art) for i in range(3)
    )  # type: ignore[return-value]
