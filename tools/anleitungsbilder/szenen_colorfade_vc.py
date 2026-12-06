"""DOC-82: Bild fuer ``docs/anleitung_colorfade_vc/ANLEITUNG_COLORFADE_VC.md``.

Neu erzeugen::

    venv/bin/python tools/anleitungsbilder.py colorfade_vc

Bisher eine Handaufnahme von vor FM-85 (Klappliste noch englisch „Color
Fade"). Die Szene legt wie in Abschnitt 1 der Anleitung auf der Gruppe
„Alle PAR" der Doku-Demo eine Matrix „Farb wechsel" an (Programmer, Reiter
Matrix, „+ Neu"), stellt den Algorithmus auf „Farbüberblendung", die
Übergangs-Pause auf 0,00 und speichert. Aufgenommen wird nur der
Matrix-Editor, der Algorithmus ist markiert.

``farbmatrix_zeigen`` nutzt auch ``szenen_vc_widgets`` (``editor_matrix``).
Die Szene raeumt die Matrix danach wieder ab.

Die Bilder 02 und 03 dieses Ordners sind weiterhin Handaufnahmen.
"""
from __future__ import annotations

from anleitungsbilder.runner import Szene, SzenenFehler
from anleitungsbilder.szenen_dimmermatrix import (
    _fm, _mx, alles_aus, funktion, matrix_neu, speichern)

ZIEL = "docs/anleitung_colorfade_vc/img"

NAME = "Farb wechsel"
ALGO = "Farbüberblendung"


def farbmatrix_zeigen(ui, name, *, stil="RGB", tempo=None):
    """Matrix ``name`` mit Algorithmus Farbüberblendung anlegen, speichern
    und im Editor nach oben scrollen. Prueft die Klappliste."""
    alles_aus(ui)
    m = matrix_neu(ui, name, stil=stil, algo=ALGO)
    w = m._param_widgets
    if "crossfade_hold" in w:
        w["crossfade_hold"].setValue(0.0)
    if tempo is not None:
        m._speed_spin.setValue(tempo)
    ui.pump(0.3)
    speichern(ui)
    if m._algo_combo.currentText() != ALGO:
        raise SzenenFehler(f"Klappliste zeigt {m._algo_combo.currentText()!r}, "
                           f"erwartet {ALGO!r}")
    m._editor_scroll.verticalScrollBar().setValue(0)
    ui.pump(0.3)
    return m


def matrix_weg(name):
    def _weg(ui):
        alles_aus(ui)
        try:
            _fm().remove(funktion(name).id)
        except SzenenFehler:
            pass
        ui.pump(0.2)
    return _weg


def _vorher(ui):
    farbmatrix_zeigen(ui, NAME)


SZENEN = [
    Szene("01_algorithmus_color_fade", sektion="Programmer",
          vorher=_vorher, nachher=matrix_weg(NAME),
          ausschnitt=lambda ui: _mx(ui),
          marken=[(lambda ui: _mx(ui)._algo_combo, 1, "Algorithmus: Farbüberblendung",
                   "rechts")],
          beschriftungen=True,
          titel="Matrix-Editor: Algorithmus „Farbüberblendung“"),
]
