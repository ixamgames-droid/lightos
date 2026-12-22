"""Bildgenaue Synchronisation von VJ-Clips mit dem Beat."""

import math


def _pruefe_beat(beat: float) -> None:
    """Prueft, ob beat eine endliche Zahl (nicht bool) ist."""
    if isinstance(beat, bool) or not isinstance(beat, (int, float)) or not math.isfinite(beat):
        raise ValueError("beat muss eine endliche Zahl (nicht bool) sein")


def _pruefe_bpm(bpm: float) -> None:
    """Prueft, ob bpm eine endliche Zahl (nicht bool) mit 0 < bpm <= 999 ist."""
    if isinstance(bpm, bool) or not isinstance(bpm, (int, float)) or not math.isfinite(bpm) or not (0 < bpm <= 999):
        raise ValueError("bpm muss eine endliche Zahl (nicht bool) mit 0 < bpm <= 999 sein")


def _pruefe_fps(fps: float) -> None:
    """Prueft, ob fps eine endliche Zahl (nicht bool) mit 0 < fps <= 240 ist."""
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps) or not (0 < fps <= 240):
        raise ValueError("fps muss eine endliche Zahl (nicht bool) mit 0 < fps <= 240 sein")


def _pruefe_bilder(bilder: int) -> None:
    """Prueft, ob bilder eine ganze Zahl (nicht bool) im Bereich 1..1_000_000 ist."""
    if isinstance(bilder, bool) or not isinstance(bilder, int) or not (1 <= bilder <= 1_000_000):
        raise ValueError("bilder muss eine ganze Zahl (nicht bool) zwischen 1 und 1000000 sein")


def bild_fuer_beat(beat: float, bpm: float, fps: float, bilder: int, *, schleife: bool = True) -> int:
    """Berechnet den Bildindex fuer einen gegebenen Beat-Wert.

    Args:
        beat: Position in Beats (endliche Zahl, nicht bool).
        bpm: Schläge pro Minute (0 < bpm <= 999).
        fps: Bilder pro Sekunde (0 < fps <= 240).
        bilder: Gesamtzahl der Bilder (1..1_000_000).
        schleife: Wenn True, ergiebt sich der Index per Modulo (negative Beats
            laufen rueckwaerts herum); sonst wird auf 0..bilder-1 begrenzt.

    Returns:
        Bildindex als ganze Zahl.
    """
    _pruefe_beat(beat)
    _pruefe_bpm(bpm)
    _pruefe_fps(fps)
    _pruefe_bilder(bilder)

    i = math.floor(beat * 60 / bpm * fps + 1e-9)

    if schleife:
        return i % bilder
    return max(0, min(i, bilder - 1))


def beats_fuer_bilder(bilder: int, bpm: float, fps: float) -> float:
    """Berechnet die Dauer eines Videos in Beats.

    Args:
        bilder: Gesamtzahl der Bilder (1..1_000_000).
        bpm: Schläge pro Minute (0 < bpm <= 999).
        fps: Bilder pro Sekunde (0 < fps <= 240).

    Returns:
        Dauer in Beats, auf 6 Dezimalstellen gerundet.
    """
    _pruefe_bpm(bpm)
    _pruefe_fps(fps)
    _pruefe_bilder(bilder)

    return round(bilder / fps * bpm / 60, 6)
