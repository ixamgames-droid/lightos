"""VJ-1: Katalog der Bildschirm-Inhalte.

Der Kanal ``vj_inhalt`` waehlt den Inhalt in Stufen zu je :data:`STUFE`
DMX-Werten: 0-7 = Inhalt 0 (schwarz), 8-15 = Inhalt 1 usw. Damit passen
256 / 8 = 32 Inhalte in einen Kanal.

⚠️ **IDs werden nur angehaengt.** Szenen, Cues und Presets speichern den
DMX-Wert, nicht den Namen. Wuerde ein Eintrag verschoben oder entfernt,
zeigte eine gespeicherte Show ploetzlich etwas anderes. Neue Inhalte kommen
deshalb immer ans Ende; ``tests/test_vj1_inhalte.py`` haelt die Liste fest.
Ein unbekannter Wert (hinter dem letzten Eintrag) zeigt schwarz.
"""
from __future__ import annotations

from dataclasses import dataclass

#: DMX-Werte je Inhalt.
STUFE = 8
#: Hoechstzahl der Inhalte in einem Kanal.
MAX_INHALTE = 256 // STUFE


@dataclass(frozen=True)
class Inhalt:
    id: int
    schluessel: str          # stabil, fuer Code/Tests
    name: str                # Anzeige (deutsch)
    art: str                 # "formel" | "matrix" | "medien"
    matrix_algorithmus: str = ""   # RgbAlgorithm.value, nur bei art="matrix"


# Reihenfolge = ID. NUR ANHAENGEN (siehe Modulkopf).
_TABELLE = (
    ("schwarz", "Schwarz", "formel", ""),
    ("vollfarbe", "Vollfarbe", "formel", ""),
    ("verlauf", "Farbverlauf", "formel", ""),
    ("tunnel", "Tunnel", "formel", ""),
    ("ringe", "Pulsierende Ringe", "formel", ""),
    ("partikel", "Partikel", "formel", ""),
    ("spektrum", "Spektrum-Balken", "formel", ""),
    ("medien", "Bild/GIF/Video", "medien", ""),
    # Matrix-Algorithmen (rgb_matrix), grob gerechnet und hochskaliert.
    ("matrix_chase", "Matrix: Lauflicht", "matrix", "Chase"),
    ("matrix_wipe", "Matrix: Wisch", "matrix", "Wipe"),
    ("matrix_wave", "Matrix: Welle", "matrix", "Wave"),
    ("matrix_gradient", "Matrix: Verlauf", "matrix", "Gradient"),
    ("matrix_rainbow", "Matrix: Regenbogen", "matrix", "Rainbow"),
    ("matrix_fill", "Matrix: Fuellen", "matrix", "Fill"),
    ("matrix_random", "Matrix: Zufall", "matrix", "Random"),
    ("matrix_colorfade", "Matrix: Farbwechsel", "matrix", "Color Fade"),
    ("matrix_strobe", "Matrix: Strobe", "matrix", "Strobe"),
    ("matrix_schachbrett", "Matrix: Schachbrett", "matrix", "Schachbrett"),
    ("matrix_radar", "Matrix: Radar", "matrix", "Radar"),
    ("matrix_spirale", "Matrix: Spirale", "matrix", "Spirale"),
    ("matrix_plasma", "Matrix: Plasma", "matrix", "Sine Plasma"),
    ("matrix_windrad", "Matrix: Windrad", "matrix", "Windrad"),
    ("matrix_atmen", "Matrix: Atmen", "matrix", "Atmen (Puls)"),
    ("matrix_feuer", "Matrix: Feuer", "matrix", "Feuer"),
    ("matrix_regen", "Matrix: Regen", "matrix", "Regen"),
)

INHALTE: tuple[Inhalt, ...] = tuple(
    Inhalt(i, s, n, a, m) for i, (s, n, a, m) in enumerate(_TABELLE))
assert len(INHALTE) <= MAX_INHALTE

_NACH_SCHLUESSEL = {i.schluessel: i for i in INHALTE}

SCHWARZ = 0


def nach_id(inhalt_id: int) -> Inhalt | None:
    """Eintrag zur ID oder None (unbekannt)."""
    try:
        i = int(inhalt_id)
    except (TypeError, ValueError):
        return None
    return INHALTE[i] if 0 <= i < len(INHALTE) else None


def nach_schluessel(schluessel: str) -> Inhalt | None:
    return _NACH_SCHLUESSEL.get(schluessel)


def id_aus_dmx(wert) -> int:
    """DMX-Wert des Kanals ``vj_inhalt`` -> Inhalts-ID. Unbekannt -> 0 (schwarz)."""
    try:
        w = int(wert)
    except (TypeError, ValueError):
        return SCHWARZ
    w = max(0, min(255, w))
    i = w // STUFE
    return i if i < len(INHALTE) else SCHWARZ


def dmx_bereich(inhalt_id: int) -> tuple[int, int]:
    """DMX-Bereich (von, bis) eines Inhalts — fuer Profil und Kanal-Stufen."""
    i = int(inhalt_id)
    if not 0 <= i < MAX_INHALTE:
        raise ValueError(f"Inhalts-ID ausserhalb 0..{MAX_INHALTE - 1}: {i}")
    return i * STUFE, i * STUFE + STUFE - 1
