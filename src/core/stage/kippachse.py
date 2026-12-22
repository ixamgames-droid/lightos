"""Kippachse: Winkel <-> DMX-Umrechnung fuer eine Kipp-Halterung."""

import math


def _pruefe_finite(name: str, wert) -> float:
    """Prueft, ob wert eine endliche Zahl (nicht bool) ist, sonst ValueError."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        raise ValueError(f"{name} muss eine Zahl sein, nicht bool.")
    if not math.isfinite(wert):
        raise ValueError(f"{name} muss endlich sein.")
    return float(wert)


def _pruefe_bereich(min_grad: float, max_grad: float) -> None:
    """Prueft Grundbedingungen fuer den Winkelbereich."""
    if min_grad >= max_grad:
        raise ValueError("min_grad muss kleiner als max_grad sein.")
    if max_grad - min_grad > 360:
        raise ValueError("Der Bereich (max_grad - min_grad) darf 360 Grad nicht ueberschreiten.")


def _pruefe_rand(rand_grad: float, min_grad: float, max_grad: float) -> None:
    """Prueft Randbedingung fuer rand_grad."""
    if rand_grad < 0:
        raise ValueError("rand_grad muss >= 0 sein.")
    if 2 * rand_grad >= (max_grad - min_grad):
        raise ValueError("2 * rand_grad muss kleiner als (max_grad - min_grad) sein.")


def winkel_zu_dmx(
    winkel: float,
    min_grad: float,
    max_grad: float,
    *,
    invertiert: bool = False,
    rand_grad: float = 0.0,
) -> tuple[int, int]:
    """Wandelt einen Winkel in einen 16-Bit-DMX-Wert um.

    Der Winkel wird auf [min_grad + rand_grad, max_grad - rand_grad] begrenzt.
    Rueckgabe: (grob, fein) als Tuple aus zwei Integern 0..255.
    """
    winkel = _pruefe_finite("winkel", winkel)
    min_grad = _pruefe_finite("min_grad", min_grad)
    max_grad = _pruefe_finite("max_grad", max_grad)
    rand_grad = _pruefe_finite("rand_grad", rand_grad)

    _pruefe_bereich(min_grad, max_grad)
    _pruefe_rand(rand_grad, min_grad, max_grad)

    # Winkel auf erlaubten Bereich begrenzen
    untere = min_grad + rand_grad
    obere = max_grad - rand_grad
    w = max(untere, min(obere, winkel))

    spanne = max_grad - min_grad
    anteil = (w - min_grad) / spanne
    if invertiert:
        anteil = 1.0 - anteil

    wert = round(anteil * 65535)
    return (wert // 256, wert % 256)


def dmx_zu_winkel(
    grob: int,
    fein: int,
    min_grad: float,
    max_grad: float,
    *,
    invertiert: bool = False,
) -> float:
    """Wandelt einen 16-Bit-DMX-Wert (grob, fein) in einen Winkel zurueck.

    grob und fein muessen ganze Zahlen im Bereich 0..255 sein (kein bool).
    Rueckgabe: Winkel als float.
    """
    if isinstance(grob, bool) or not isinstance(grob, int):
        raise ValueError("grob muss eine ganze Zahl sein (kein bool).")
    if isinstance(fein, bool) or not isinstance(fein, int):
        raise ValueError("fein muss eine ganze Zahl sein (kein bool).")
    if not (0 <= grob <= 255):
        raise ValueError("grob muss im Bereich 0..255 liegen.")
    if not (0 <= fein <= 255):
        raise ValueError("fein muss im Bereich 0..255 liegen.")

    min_grad = _pruefe_finite("min_grad", min_grad)
    max_grad = _pruefe_finite("max_grad", max_grad)

    _pruefe_bereich(min_grad, max_grad)

    anteil = (grob * 256 + fein) / 65535.0
    if invertiert:
        anteil = 1.0 - anteil

    return min_grad + anteil * (max_grad - min_grad)
