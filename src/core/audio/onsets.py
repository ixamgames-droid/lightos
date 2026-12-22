"""Onset-Erkennung fuer den Auto-Schnitt (reines numpy, ohne librosa/scipy).

Grundidee: Die Signalfolge wird in ueberlappende Rahmen zerlegt. Pro Rahmen
wird die mittlere Quadratenergie berechnet, die Differenz zum vorherigen
Rahmen (nur positive Anteile) ergibt den Energiefluss. Lokale, ausreichende
Fluss-Maxima sind die Akzent-Kandidaten; diese werden noch ueber einen
Mindestabstand gefiltert.
"""

from __future__ import annotations

import math

import numpy as np

__all__ = ["onsets_sekunden", "onsets_als_beats"]

# Obergrenze fuer die Anzahl Samples (48 kHz, 60 Minuten, 20 Kanäle-frei).
_MAX_SAMPLES = 48000 * 60 * 20
# Relative Schwelle, unter der der Fluss nur Rechenrauschen ist.
_FLUX_EPSILON = 1e-9
# Sekunden pro Minute fuer die Beat-Umrechnung.
_SEKUNDEN_PRO_MINUTE = 60.0
# Nachkommastellen der Beat-Ausgabe.
_BEAT_RUNDE = 6


def _samples_als_array(samples) -> np.ndarray:
    """Liefert samples als 1-D-float64-Array; NaN/inf werden wie 0 behandelt.

    Args:
        samples: Liste oder numpy-Array mit Monodaten.

    Returns:
        Kopie bzw. Ansicht als float64-Array ohne nicht endliche Werte.

    Raises:
        ValueError: wenn die Folge nicht 1-D ist.
    """
    if isinstance(samples, np.ndarray):
        x = samples
    else:
        x = np.asarray(samples, dtype=np.float64)
    if x.ndim != 1:
        raise ValueError("samples muss eine 1-D-Folge (Mono) sein.")
    x = np.ascontiguousarray(x, dtype=np.float64)
    return np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)


def _parameter_pruefen(
    rate: float,
    fenster: int,
    schritt: int,
    anteil: float,
    mindestabstand_s: float,
) -> None:
    """Prueft die Parameter von onsets_sekunden.

    Raises:
        ValueError: bei ungueltigen Werten (deutsche Meldung).
    """
    if rate <= 0:
        raise ValueError("rate muss groesser als 0 sein.")
    if fenster < 2:
        raise ValueError("fenster muss mindestens 2 Samples betragen.")
    if schritt < 1:
        raise ValueError("schritt muss mindestens 1 Sample betragen.")
    if schritt > fenster:
        raise ValueError("schritt darf nicht groesser als fenster sein.")
    if anteil <= 0 or anteil > 1:
        raise ValueError("anteil muss im Bereich (0, 1] liegen.")
    if mindestabstand_s < 0:
        raise ValueError("mindestabstand_s darf nicht negativ sein.")


def _rahmen_energien(x: np.ndarray, fenster: int, schritt: int) -> np.ndarray:
    """Berechnet die mittlere Quadratenergie je Rahmen (je Rahmen einzeln).

    Args:
        x: Monosignal als float64-Array.
        fenster: Rahmenlaenge in Samples.
        schritt: Sprungweite in Samples.

    Returns:
        Array der Rahmenenergien (float64), aufsteigend nach Rahmenbeginn.
    """
    anzahl = (x.size - fenster) // schritt + 1
    energien = np.empty(anzahl, dtype=np.float64)
    for k in range(anzahl):
        a = k * schritt
        energien[k] = np.mean(x[a:a + fenster] ** 2)
    return energien


def _fluss(energien: np.ndarray) -> np.ndarray:
    """Berechnet den Fluss max(0, e[k] - e[k-1]); f[0] ist 0."""
    f = np.zeros(energien.size, dtype=np.float64)
    if energien.size > 1:
        differenz = energien[1:] - energien[:-1]
        f[1:] = np.maximum(differenz, 0.0)
    return f


def _kandidaten_und_mindestabstand(
    f: np.ndarray, grenze: float, rate: float, schritt: int, mindestabstand_s: float
) -> list[float]:
    """Sammelt lokale Fluss-Maxima ueber der Grenze und filtert den Abstand.

    Args:
        f: Fluss pro Rahmen.
        grenze: Schwelle, die der Fluss ueberschreiten muss.
        rate: Abtastrate in Hz.
        schritt: Sprungweite der Rahmen in Samples.
        mindestabstand_s: kleinstmoe glicher Abstand zwischen Onsets in s.

    Returns:
        Onset-Zeiten in Sekunden, aufsteigend.
    """
    zeiten: list[float] = []
    letzte: float | None = None
    anzahl = f.size
    for k in range(anzahl):
        fk = float(f[k])
        if fk <= grenze:
            continue
        vorher = float(f[k - 1]) if k > 0 else 0.0
        nachher = float(f[k + 1]) if k + 1 < anzahl else 0.0
        if fk < vorher or fk < nachher:
            continue
        t = k * schritt / rate
        if letzte is not None and t - letzte < mindestabstand_s:
            continue
        zeiten.append(float(t))
        letzte = t
    return zeiten


def onsets_sekunden(
    samples,
    rate,
    *,
    fenster: int = 1024,
    schritt: int = 512,
    anteil: float = 0.2,
    mindestabstand_s: float = 0.1,
) -> list[float]:
    """Akzent-Onsets (in Sekunden) aus einem Monosignal ableiten.

    Args:
        samples: 1-D-Folge (Liste oder numpy-Array) mit Monodaten.
        rate: Abtastrate in Hz (muss > 0 sein).
        fenster: Rahmenlaenge in Samples (Standard 1024).
        schritt: Sprungweite in Samples (Standard 512).
        anteil: Anteil des staerksten Anstiegs als Schwelle (0 < anteil <= 1).
        mindestabstand_s: Mindestabstand uebernommener Onsets in Sekunden.

    Returns:
        Liste der Onset-Zeiten in Sekunden, aufsteigend; leer, wenn das Signal
        zu kurz ist oder keinen echten Anstieg enthaelt.

    Raises:
        ValueError: bei ungueltigen Parametern, 2-D-Daten oder ueberlangen
            Signalen.
    """
    _parameter_pruefen(rate, fenster, schritt, anteil, mindestabstand_s)
    x = _samples_als_array(samples)
    if x.size > _MAX_SAMPLES:
        raise ValueError("samples enthaelt mehr als zulaessige 57600000 Werte.")
    if x.size < fenster:
        return []

    energien = _rahmen_energien(x, fenster, schritt)
    f = _fluss(energien)

    max_energie = float(energien.max())
    max_fluss = float(f.max())
    if max_energie <= 0.0 or max_fluss <= _FLUX_EPSILON * max_energie:
        return []

    grenze = anteil * max_fluss
    return _kandidaten_und_mindestabstand(f, grenze, rate, schritt, mindestabstand_s)


def onsets_als_beats(zeiten_s, bpm, beat0_s: float = 0.0) -> list[float]:
    """Rechnet onset-Zeiten in Beat-Positionen um.

    Args:
        Zeiten_s: Onset-Zeiten in Sekunden (iterierbar, Reihenfolge bleibt).
        bpm: Schläge pro Minute (endlich und > 0).
        beat0_s: Referenzzeit in Sekunden, ab der Beat 0 liegt.

    Returns:
        Liste der Beat-Positionen, gerundet auf 6 Nachkommastellen; Zeiten vor
        beat0_s und nicht endliche Zeiten entfallen.

    Raises:
        ValueError: wenn bpm oder beat0_s ungueltig sind.
    """
    if not math.isfinite(bpm) or bpm <= 0:
        raise ValueError("bpm muss eine endliche Zahl groesser als 0 sein.")
    if not math.isfinite(beat0_s):
        raise ValueError("beat0_s muss eine endliche Zahl sein.")

    ergebnis: list[float] = []
    for t in zeiten_s:
        tv = float(t)
        if not math.isfinite(tv):
            continue
        beat = (tv - beat0_s) * bpm / _SEKUNDEN_PRO_MINUTE
        if beat < 0:
            continue
        ergebnis.append(round(beat, _BEAT_RUNDE))
    return ergebnis
