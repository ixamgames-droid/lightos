"""Rechenkern des Auto-Schnitt-Assistenten (Backlog VJ-10).

Qt-frei, ohne AppState, nur Standardbibliothek. :func:`schnittliste` erzeugt
eine lueckenlose Folge von Schnitten (alle Werte in Beats) aus einem
Grundraster (``beat``, ``takt``, ``2takte`` oder ``abschnitt``). Zusaetzlich
werden die Beginne von "drop"-Abschnitten und - falls gewuenscht - akzentuierte
Onsets als weitere Schnitte eingefuegt. Die Clip-Zuordnung erfolgt ueber den
Pool-Index je Schnitt, entweder der Reihe nach oder gewuerfelt (deterministisch
ueber eine Saat, ohne den globalen Zufallsgenerator).
"""
from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

REGELN = ("beat", "takt", "2takte", "abschnitt")
#: Laengster Clip (Beats), wie ``clip.MAX_LAENGE_BEATS``: begrenzt auch das
#: Raster — ohne Deckel baut ``laenge_beats=1e9`` eine Milliarden-Liste.
MAX_LAENGE = 256
REIHENFOLGEN = ("der_reihe_nach", "wuerfeln")


@dataclass(frozen=True)
class Schnitt:
    """Ein einzelner Schnitt: Beginn und Laenge in Beats plus Kennzeichen."""

    start: float            # Beat, immer ganzzahlig
    laenge: float           # Beats, > 0
    pool: int               # Index in den Pool (0 .. pool_groesse-1)
    akzent: bool = False    # dieser Schnitt wurde durch einen Onset eingefuegt
    blitz: bool = False     # Drop-Blitz am Anfang dieses Schnitts


def _ganzer_beat(wert: float) -> int:
    """Rundet einen Beat-Wert auf die naechste ganze Zahl (.5 wird aufgerundet)."""
    return int(math.floor(float(wert) + 0.5))


def _pruefe(pool_groesse: int, regel: str, reihenfolge: str, takt_art: int) -> None:
    """Prueft die Parameter und meldet Fehler mit deutschem Text."""
    if pool_groesse < 1:
        raise ValueError("pool_groesse muss mindestens 1 sein.")
    if regel not in REGELN:
        raise ValueError(f"Unbekannte Regel: {regel!r} (erlaubt: {', '.join(REGELN)}).")
    if reihenfolge not in REIHENFOLGEN:
        raise ValueError(
            f"Unbekannte Reihenfolge: {reihenfolge!r} (erlaubt: {', '.join(REIHENFOLGEN)}).")
    if takt_art < 1:
        raise ValueError("takt_art muss mindestens 1 sein.")


def _normalisiere_abschnitte(abschnitte: Sequence, laenge: int) -> list[tuple[int, str]]:
    """Liefert (beat, name) mit gerundeten Beats, nur Werte in (0, laenge), ohne Duplikate."""
    ergebnis: list[tuple[int, str]] = []
    gesehen: set[int] = set()
    for eintrag in abschnitte:
        if not math.isfinite(float(eintrag[0])):
            continue
        beat = _ganzer_beat(eintrag[0])
        name = str(eintrag[1])
        if not 0 < beat < laenge or beat in gesehen:
            continue
        gesehen.add(beat)
        ergebnis.append((beat, name))
    ergebnis.sort(key=lambda paar: paar[0])
    return ergebnis


def _drop_beats(abschnittsliste: Sequence[tuple[int, str]]) -> set[int]:
    """Beat-Positionen aller Abschnitte, deren Name (ohne Gross/Klein) 'drop' enthaelt."""
    return {beat for beat, name in abschnittsliste if "drop" in name.lower()}


def _grundraster(regel: str, laenge: int, takt_art: int,
                 abschnittsliste: Sequence[tuple[int, str]]) -> list[int]:
    """Beat-Positionen des Grundrasters, beginnend bei 0 und unterhalb von laenge."""
    if regel == "beat":
        return list(range(0, laenge))
    if regel == "2takte":
        return list(range(0, laenge, 2 * takt_art))
    if regel == "takt":
        return list(range(0, laenge, takt_art))
    # regel == "abschnitt": ohne Abschnittsliste faellt das Raster auf takt zurueck
    if not abschnittsliste:
        return list(range(0, laenge, takt_art))
    positionen = [0] + [beat for beat, _ in abschnittsliste]
    return sorted(set(positionen))


def _akzent_beats(onsets: Sequence, positionen: set[int], laenge: int) -> set[int]:
    """Beat-Positionen der Onsets, die als zusaetzlicher Schnitt eingefuegt werden."""
    ergebnis: set[int] = set()
    for onset in sorted(o for o in onsets if math.isfinite(float(o))):
        beat = _ganzer_beat(onset)
        if 0 < beat < laenge and beat not in positionen:
            positionen.add(beat)
            ergebnis.add(beat)
    return ergebnis


def _pool_werte(anzahl: int, pool_groesse: int, reihenfolge: str, saat: int) -> list[int]:
    """Pool-Indizes je Schnitt: der Reihe nach oder gewuerfelt (nie doppelt hintereinander).

    Beim Wuerfeln ist der erste Index gleichverteilt ueber den ganzen Pool, jeder
    weitere gleichverteilt ueber alle Indizes ausser dem letzten. So aendert die
    Saat auch bei zwei Clips etwas (Neu-Wuerfeln)."""
    if anzahl < 1:
        return []
    if reihenfolge == "der_reihe_nach":
        return [i % pool_groesse for i in range(anzahl)]
    zufall = random.Random(saat)
    werte: list[int] = [zufall.randrange(pool_groesse)]
    for _ in range(anzahl - 1):
        if pool_groesse == 1:
            werte.append(0)
            continue
        index = zufall.randrange(pool_groesse - 1)      # ohne den letzten Index
        werte.append(index + 1 if index >= werte[-1] else index)
    return werte


def schnittliste(laenge_beats: float, *, pool_groesse: int, regel: str = "takt",
                 reihenfolge: str = "der_reihe_nach", saat: int = 0, takt_art: int = 4,
                 abschnitte=(), onsets=(), akzent: bool = True, drop_blitz: bool = True) -> list[Schnitt]:
    """Erzeugt die lueckenlose Schnittliste fuer den Auto-Schnitt.

    ``laenge_beats`` wird auf ganze Beats abgerundet (mindestens 1, hoechstens
    :data:`MAX_LAENGE`); nicht endliche Werte sind ein Fehler, nicht endliche
    Onsets/Abschnitte werden uebergangen. Schnittpunkte
    sind das Grundraster, die Beginne der "drop"-Abschnitte und (bei ``akzent``)
    die auf ganze Beats gerundeten Onsets, soweit dort noch kein Schnitt liegt.
    Alle Positionen werden sortiert und zu einer lueckenlosen Folge verbunden;
    das letzte Ende ist die abgerundete Gesamtlaenge. Gleiche Argumente ergeben
    immer die gleiche Liste.
    """
    _pruefe(pool_groesse, regel, reihenfolge, takt_art)
    if not math.isfinite(float(laenge_beats)):
        raise ValueError("laenge_beats muss eine endliche Zahl sein.")
    laenge = min(MAX_LAENGE, max(1, int(math.floor(float(laenge_beats)))))

    abschnittsliste = _normalisiere_abschnitte(abschnitte, laenge)
    drop_start = _drop_beats(abschnittsliste)

    positionen = set(_grundraster(regel, laenge, takt_art, abschnittsliste))
    positionen.update(drop_start)                       # Regel 3: Drop immer als Schnitt
    akzent_start = _akzent_beats(onsets, positionen, laenge) if akzent else set()

    positionen_liste = sorted(positionen)
    pool_werte = _pool_werte(len(positionen_liste), pool_groesse, reihenfolge, saat)

    ergebnis: list[Schnitt] = []
    for i, start in enumerate(positionen_liste):
        ende = positionen_liste[i + 1] if i + 1 < len(positionen_liste) else laenge
        ergebnis.append(Schnitt(
            start=float(start),
            laenge=float(ende - start),
            pool=pool_werte[i],
            akzent=start in akzent_start,
            blitz=drop_blitz and start in drop_start,
        ))
    return ergebnis
