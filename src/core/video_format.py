"""Klare Meldungen, wenn ein Video hier nicht abgespielt werden kann (FM-81).

Eine Quelle fuer beide Import-Wege (Matrix-Medien und VJ-Medien): welches
Format es ist und wie man es umwandelt. Ob ein Format geht, entscheidet allein
der vorhandene Dekoder (PyAV/FFmpeg) — keine eigene Liste, die veralten kann.

Hintergrund zur Lizenz-Entscheidung vom 22.12.2026 (XPLAT-63, Setup nur mit
LGPL-Bausteinen, ohne x264/x265): das sind Encoder. H.264 und H.265 abzuspielen
uebernehmen die in FFmpeg eingebauten Dekoder, das geht auch ohne sie.
"""
from __future__ import annotations

UMWANDELN = ("Umwandeln: Datei z. B. mit HandBrake (kostenlos) als MP4 mit H.264 "
             "speichern und noch einmal wählen.")
ALS_GIF = ("Bilder und GIFs gehen ohne: das Video in einem Schnittprogramm "
           "(z. B. Shotcut) als animiertes GIF exportieren.")


def format_meldung(name: str, spur) -> str:
    """Leer, wenn es fuer die Bildspur einen Dekoder gibt, sonst die Meldung.
    PyAV gibt einer Spur ohne Dekoder keinen ``codec_context``."""
    if getattr(spur, "codec_context", None) is not None:
        return ""
    return f"Videoformat wird hier nicht unterstützt: {name}. {UMWANDELN}"
