"""VJ-1: Bildschirm-Inhalte (VJ-Ausgabe) — Qt-freier Kern.

Ein Bildschirm ist in LightOS ein DMX-Geraet (``fixture_type='screen'``). Was
er zeigt, entsteht hier als numpy-Bild, Qt kommt erst im Ausgabefenster dazu:

* :mod:`.katalog` — Inhalts-Tabelle (feste IDs, nur angehaengt) und die
  DMX-Stufen des Kanals ``vj_inhalt`` (je 8 Werte ein Inhalt, 0 = schwarz).
* :mod:`.inhalte` — die Generatoren (Tunnel, Ringe, Partikel, Spektrum,
  Verlauf, Vollfarbe, Matrix-Algorithmen, Bild/GIF/Video ueber FM-81).
* :mod:`.takt` — Beat-Position fuer den Render-Thread: Tempo-Bus plus
  Hochrechnung zwischen zwei Render-Frames, Freilauf, Halt bei Freeze.

Dieses Paket importiert NIE Qt (Importtest ``tests/test_vj1_inhalte.py``).
Nur der Medien-Inhalt laesst ``matrix_media`` im Hintergrund-Thread Bilder
mit ``QImageReader`` lesen — erst beim ersten Bild, nie beim Import.
"""
from __future__ import annotations

from .katalog import INHALTE, Inhalt, dmx_bereich, id_aus_dmx, nach_id, nach_schluessel

__all__ = ["INHALTE", "Inhalt", "dmx_bereich", "id_aus_dmx", "nach_id", "nach_schluessel"]
