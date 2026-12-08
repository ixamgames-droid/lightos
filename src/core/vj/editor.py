"""VJ-8: Arbeitskopie des Clip-Editors — ohne Qt.

Der Editor arbeitet nie am Clip der Show, sondern an einer
:class:`Arbeitskopie`. Erst „Speichern“ schreibt sie in die Show
(:meth:`Arbeitskopie.speichern`): neuer ``VjClip`` auf einem Platz der
Clip-Bank oder die neue Fassung eines vorhandenen Clips — danach immer
``clipbank.melden`` (Bank-Stand fuer Renderer und Live-Raster neu; offener
Punkt aus VJ-5). Bis dahin zeigt :attr:`Arbeitskopie.dirty` „ungespeichert“.

**Undo:** jede Aenderung legt vorher einen Stand ab (``↶``/``↷``). Ein Remix
ist eine Undo-Gruppe: „Remix zurueck“ stellt den Stand VOR dem letzten
Remix bitgleich her (``als_dict`` gleich), auch wenn danach noch Felder
geaendert wurden.
"""
from __future__ import annotations

import json

from . import vorlagen as V
from .clip import MAX_EBENEN, MISCHMODI, Block, ClipDaten, Ebene

#: Tiefe des Editor-Undo.
UNDO_MAX = 100


def _stand(daten: ClipDaten, name: str) -> str:
    return json.dumps({"n": name, "d": daten.als_dict()}, sort_keys=True)


class Arbeitskopie:
    """Ein Clip in Bearbeitung."""

    def __init__(self, daten: ClipDaten | None = None, name: str = "Neuer Clip",
                 clip_id: int | None = None):
        self.daten: ClipDaten = (daten or ClipDaten(ebenen=[V._ebene(1, "tunnel")])).kopie()
        self.name = str(name or "Clip")[:80]
        self.clip_id = clip_id
        self.platz: int | None = None
        self._gespeichert = _stand(self.daten, self.name)
        self._undo: list = []
        self._redo: list = []
        self._remix_vorher: tuple | None = None
        #: Undo-Eintrag des letzten Remix: holt ``↶`` genau ihn zurueck, ist
        #: „Remix zurueck“ veraltet (ruht, bis ``↷`` den Remix wiederholt).
        self._remix_eintrag: tuple | None = None
        self._remix_ruhend: tuple | None = None     # (vorher, redo-Eintrag)

    # ── Erzeugen ────────────────────────────────────────────────────────────
    @classmethod
    def aus_vorlage(cls, vorlage: V.Vorlage) -> Arbeitskopie:
        """Kopie einer Vorlage (noch nicht in der Show: dirty)."""
        a = cls(vorlage.kopie(), vorlage.name)
        a._gespeichert = ""
        return a

    @classmethod
    def aus_clip(cls, state, clip_id: int) -> Arbeitskopie | None:
        fm = getattr(state, "function_manager", None)
        f = fm.get(int(clip_id)) if fm is not None else None
        if f is None or not getattr(f, "is_vj_clip", False):
            return None
        a = cls(f.daten, str(f.name), int(f.id))
        a.platz = _platz_von(state, int(f.id))
        return a

    # ── Zustand ─────────────────────────────────────────────────────────────
    @property
    def dirty(self) -> bool:
        return _stand(self.daten, self.name) != self._gespeichert

    def _merken(self) -> None:
        self._undo.append((self.daten.kopie(), self.name))
        del self._undo[:-UNDO_MAX]
        self._redo.clear()
        self._remix_ruhend = None

    def kann_rueckgaengig(self) -> bool:
        return bool(self._undo)

    def kann_wiederholen(self) -> bool:
        return bool(self._redo)

    def rueckgaengig(self) -> bool:
        if not self._undo:
            return False
        redo = (self.daten.kopie(), self.name)
        self._redo.append(redo)
        eintrag = self._undo.pop()
        self.daten, self.name = eintrag
        if self._remix_vorher is not None and eintrag is self._remix_eintrag:
            # ↶ hat den Remix selbst zurueckgenommen: „Remix zurueck“ wuerde
            # sonst spaetere Aenderungen verwerfen. ↷ holt es wieder.
            self._remix_ruhend = (self._remix_vorher, redo)
            self._remix_vorher = self._remix_eintrag = None
        return True

    def wiederholen(self) -> bool:
        if not self._redo:
            return False
        undo = (self.daten.kopie(), self.name)
        self._undo.append(undo)
        eintrag = self._redo.pop()
        self.daten, self.name = eintrag[0].kopie(), eintrag[1]
        if self._remix_ruhend is not None and eintrag is self._remix_ruhend[1]:
            self._remix_vorher, self._remix_eintrag = self._remix_ruhend[0], undo
            self._remix_ruhend = None
        return True

    # ── Aendern ─────────────────────────────────────────────────────────────
    def umbenennen(self, name: str) -> None:
        name = str(name or "").strip()[:80]
        if name and name != self.name:
            self._merken()
            self.name = name

    def ebene(self, i: int) -> Ebene | None:
        return self.daten.ebenen[i] if 0 <= i < len(self.daten.ebenen) else None

    def stapeln(self, vorlage: V.Vorlage, modus: str = "addieren") -> bool:
        """„Stapeln mit …“: unterste Ebene der Vorlage als neue Ebene oben."""
        if len(self.daten.ebenen) >= MAX_EBENEN:
            return False
        self._merken()
        ok = V.stapeln(self.daten, vorlage.daten, modus)
        if not ok:
            self._undo.pop()
        return ok

    def ebene_neu(self, erzeuger: str = "partikel") -> bool:
        if len(self.daten.ebenen) >= MAX_EBENEN:
            return False
        self._merken()
        e = V._ebene(max((x.id for x in self.daten.ebenen), default=0) + 1, erzeuger,
                     modus="addieren" if self.daten.ebenen else "normal",
                     laenge=self.daten.laenge_beats)
        e.name = f"Ebene {len(self.daten.ebenen) + 1}"
        self.daten.ebenen.append(e)
        return True

    def ebene_entfernen(self, i: int) -> bool:
        if self.ebene(i) is None or len(self.daten.ebenen) <= 1:
            return False
        self._merken()
        del self.daten.ebenen[i]
        return True

    def ebene_setzen(self, i: int, **werte) -> None:
        """mischmodus, aus, solo, gesperrt_remix, name."""
        e = self.ebene(i)
        if e is None:
            return
        neu = {k: v for k, v in werte.items() if getattr(e, k, None) != v}
        if not neu:
            return
        self._merken()
        for k, v in neu.items():
            if k == "mischmodus" and v not in MISCHMODI:
                continue
            if k in ("mischmodus", "aus", "solo", "gesperrt_remix", "name"):
                setattr(e, k, v)

    def erzeuger_setzen(self, i: int, schluessel: str) -> None:
        """Inhalt der Ebene tauschen. Farben bleiben, nicht genutzte
        Parameter/Modulatoren fallen weg (nur used_fields)."""
        e = self.ebene(i)
        if e is None:
            return
        if not e.bloecke:
            self._merken()
            e.bloecke = [Block(id=1, laenge_beats=self.daten.laenge_beats,
                               erzeuger=schluessel)]
            return
        if all(b.erzeuger == schluessel for b in e.bloecke):
            return
        self._merken()
        namen = {f.name for f in V.felder(schluessel)}
        for b in e.bloecke:
            b.erzeuger = schluessel
            farben = b.param.get("farben")
            b.param = {k: v for k, v in b.param.items() if k in namen or
                       (k == "medien" and V.nutzt_medium(schluessel))}
            if V.nutzt_farben(schluessel):
                b.param["farben"] = farben or V._pal("Neon")
            b.modulatoren = [m for m in b.modulatoren if m.param in namen]

    def wert_setzen(self, i: int, feld: str, wert: float) -> None:
        e = self.ebene(i)
        if e is None or abs(V.wert_lesen(e, feld) - float(wert)) < 1e-9:
            return
        self._merken()
        V.wert_setzen(e, feld, wert)

    def farben_setzen(self, i: int, farben: list) -> None:
        e = self.ebene(i)
        if e is None:
            return
        self._merken()
        for b in e.bloecke:
            if V.nutzt_farben(b.erzeuger):
                b.param["farben"] = [list(c)[:3] for c in farben]

    def medium_setzen(self, i: int, name: str) -> None:
        e = self.ebene(i)
        if e is None:
            return
        self._merken()
        for b in e.bloecke:
            if V.nutzt_medium(b.erzeuger):
                b.param["medien"] = str(name or "")

    def medium_param_setzen(self, i: int, **werte) -> None:
        """VJ-6: Zeitmodus (``zeitmodus``, ``zeit_beats``, ``halten_bei``) der
        Medien-Bloecke einer Ebene; ``None`` entfernt den Schluessel."""
        e = self.ebene(i)
        if e is None:
            return
        bloecke = [b for b in e.bloecke if V.nutzt_medium(b.erzeuger)]
        if all(b.param.get(k) == v for b in bloecke for k, v in werte.items()):
            return
        self._merken()
        for b in bloecke:
            for k, v in werte.items():
                if v is None:
                    b.param.pop(k, None)
                else:
                    b.param[k] = v

    def beat_setzen(self, i: int, feld: str, form: str | None = "puls",
                    rate: float = 1.0, tiefe: float = 1.0) -> None:
        """„+ Beat“ an/aendern (``form=None`` = aus)."""
        e = self.ebene(i)
        if e is None:
            return
        self._merken()
        V.beat_setzen(e, feld, form, rate, tiefe)

    def laenge_setzen(self, beats: float) -> None:
        beats = max(1.0, min(256.0, float(beats)))
        if beats == self.daten.laenge_beats:
            return
        self._merken()
        self.daten.laenge_beats = beats
        for e in self.daten.ebenen:
            for b in e.bloecke:
                if b.start_beat == 0.0:
                    b.laenge_beats = beats

    def makro_setzen(self, i: int, wert: float) -> None:
        """Makro (Dial-Range) bewegen: mehrere Parameter zugleich."""
        self._merken()
        V.makro_setzen(self.daten, i, wert)

    # ── Remix ───────────────────────────────────────────────────────────────
    def remix(self, saat: int | None = None) -> int:
        """Nicht gesperrte Ebenen wuerfeln. Merkt den Stand fuer
        „Remix zurueck“ (Undo-Gruppe)."""
        vorher = (self.daten.kopie(), self.name)
        self._merken()
        n = V.remix(self.daten, saat)
        if n == 0:
            self._undo.pop()
            return 0
        self._remix_vorher = vorher
        self._remix_eintrag = self._undo[-1]
        return n

    def kann_remix_zurueck(self) -> bool:
        return self._remix_vorher is not None

    def remix_zurueck(self) -> bool:
        """Stand vor dem letzten Remix bitgleich herstellen (selbst ein
        Undo-Schritt: ``↶`` holt den Remix wieder)."""
        if self._remix_vorher is None:
            return False
        self._merken()
        daten, name = self._remix_vorher
        self.daten, self.name = daten.kopie(), name
        self._remix_vorher = None
        return True

    # ── Speichern ───────────────────────────────────────────────────────────
    def kosten(self) -> V.Kosten:
        return V.kosten(self.daten)

    def speichern(self, state, platz: int | None = None) -> tuple[int, int | None]:
        """In die Show: neuer Clip (auf ``platz`` oder dem naechsten freien)
        bzw. neue Fassung des vorhandenen. Gibt ``(clip_id, platz)``.
        ``ValueError`` (Platz belegt …) laesst die Show unveraendert."""
        from src.core.engine.vj_clip import VjClip

        from . import clipbank
        fm = state.function_manager
        f = fm.get(self.clip_id) if self.clip_id is not None else None
        if f is not None and getattr(f, "is_vj_clip", False):
            if platz is not None and platz != self.platz:
                self.platz = clipbank.belegen(state, int(f.id), platz)
            f.daten = self.daten.kopie()
            f.name = self.name
            clipbank.melden(state)
        else:
            if platz is not None:
                frei = clipbank.plaetze(state).get(int(platz))
                if frei is not None:
                    raise ValueError(f"Platz {platz} ist schon belegt.")
            f = VjClip(self.name, daten=self.daten.kopie())
            fm.add(f)
            try:
                self.platz = clipbank.belegen(state, int(f.id), platz)
            except ValueError:
                fm.remove(f.id)
                raise
            self.clip_id = int(f.id)
            clipbank.melden(state)
        self._gespeichert = _stand(self.daten, self.name)
        _funktionen_melden()
        return int(f.id), self.platz

    def als_vorlage(self, name: str | None = None, ordner: str | None = None) -> V.Vorlage:
        """„Als Vorlage merken“ (benutzerweit, „Meine“)."""
        return V.meine_speichern(name or self.name, self.daten, ordner=ordner)


def _platz_von(state, clip_id: int) -> int | None:
    from . import clipbank
    try:
        for p, cid in sorted(clipbank.plaetze(state).items()):
            if cid == clip_id:
                return p
    except Exception:
        return None
    return None


def _funktionen_melden() -> None:
    try:
        from src.core.sync import SyncEvent, get_sync
        get_sync().emit(SyncEvent.FUNCTION_CHANGED)
    except Exception as e:
        from src.core.diagnose_log import melde_still
        melde_still("vj.editor", e)
