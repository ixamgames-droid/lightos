"""VJ-5: ``VjClip`` — ein Bildschirm-Clip als Funktion der Show.

Warum eine Funktion mit dem EFX-Typ-Tag (Endkonzept „Visual Deck“,
Abschnitt 4: ``FunctionType.EFX + is_vj_clip``) und kein neuer
``FunctionType``:

* Clips leben dann dort, wo alle Effekte leben: im ``functions``-Block der
  Show, mit ID, Name, Ordner, Undo und Bibliothek — kein zweiter Speicherort.
* Dasselbe Muster wie ``Carousel`` (``is_carousel``) und ``LayeredEffect``
  (``is_layered_effect``): ``FunctionManager.from_dict`` unterscheidet die
  EFX-Untertypen an einem Schluessel. Ein neuer Enum-Wert muesste dagegen
  in jeder ``FunctionType``-Verzweigung (Editor-Fabrik, Baum, Symbole)
  nachgezogen werden.
* Eine aeltere Programmversion ohne VJ-5 ueberspringt den Eintrag beim Laden
  (EFX ohne ``motion``/``layers``/``pattern``), statt ihn falsch als
  Bewegung auszufuehren — die Bank-Plaetze bleiben im eigenen Block.

Ein Clip schreibt **nie** selbst DMX: abgespielt wird er vom Bildschirm-
Renderer, ausgewaehlt ueber die Kanaele ``vj_clip#k``/``vj_overlay#k`` und
die Clip-Bank (:mod:`src.core.vj.clipbank`). ``write`` ist deshalb leer.
"""
from __future__ import annotations

from src.core.vj.clip import ClipDaten

from .function import Function, FunctionType


class VjClip(Function):
    function_type = FunctionType.EFX   # EFX-Typ-Tag, Untertyp ueber is_vj_clip
    #: Marker fuer FunctionManager.from_dict, Editor-Fabrik, Stufen-Analyse.
    is_vj_clip = True

    def __init__(self, name: str = "Neuer Clip", fid: int | None = None,
                 daten: ClipDaten | None = None):
        super().__init__(name, fid)
        self.daten: ClipDaten = daten if daten is not None else ClipDaten()

    def write(self, universes, patch_cache, dt, function_registry=None):
        """Ein Clip gibt kein DMX aus (siehe Modulkopf)."""
        return None

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["is_vj_clip"] = True
        d["vj_clip"] = self.daten.als_dict()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> VjClip:
        return cls(name=str(d.get("name") or "Clip"), fid=d.get("id"),
                   daten=ClipDaten.aus_dict(d.get("vj_clip")))
