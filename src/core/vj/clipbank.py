"""VJ-5: die Clip-Bank einer Show — nummerierte Plaetze 1..255 -> Clip.

Ein Bereich eines Bildschirms waehlt seinen Clip ueber den Kanal
``vj_clip#k`` (Overlay: ``vj_overlay#k``): der DMX-Wert IST der Platz
(0 = aus). Damit schalten Cues, Szenen, Chaser, Executor und VC Clips auf
demselben Weg wie Licht.

**Speicherort:** Tabelle ``vj_clipbank`` der Show-DB (Modell
``VjClipBankPlatz``, Muster ``fixture_groups``): eine Zeile je je vergebenem
Platz mit der Funktions-ID des Clips (``VjClip``). In der Show-Datei steht
sie als eigener Block ``vj_clipbank`` — nur, wenn es Plaetze gibt; eine Show
ohne Clips bleibt Byte fuer Byte wie vorher. Eine Alt-Show ohne den Block
laedt mit leerer Bank.

**Plaetze werden nie wiederverwendet:** Ein geleerter Platz behaelt seine
Zeile (``clip_id`` leer). Das automatische Belegen nimmt immer den Platz
hinter dem hoechsten je vergebenen — ein Cue, der noch auf einen alten Platz
zeigt, ruft so nie still einen fremden Clip ab. „Platz verschieben“
schreibt alle Cue-, Szenen-, Sequenz- und Programmer-Werte mit um.

**Render-Thread:** Er sieht nie die DB und nie die lebenden Funktionen,
sondern einen :class:`BankStand` — unveraenderliche Kopien der Clips, im
GUI-Thread gebaut (:func:`stand_bauen`) und als Ganzes ausgetauscht
(:func:`melden` -> ``VjAusgabe.bank_setzen``).
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

from . import bildschirm_profil as BP
from .clip import ClipDaten

PLATZ_MIN, PLATZ_MAX = 1, BP.BANK_PLAETZE

_versionen = itertools.count(1)


@dataclass(frozen=True)
class BankStand:
    """Unveraenderlicher Stand der Bank fuer den Render-Thread."""
    clips: Mapping = field(default_factory=lambda: MappingProxyType({}))
    namen: Mapping = field(default_factory=lambda: MappingProxyType({}))
    version: int = 0

    def clip(self, platz: int) -> ClipDaten | None:
        try:
            return self.clips.get(int(platz))
        except (TypeError, ValueError):
            return None


LEER = BankStand()


def _platz(wert) -> int:
    try:
        p = int(wert)
    except (TypeError, ValueError):
        raise ValueError(f"Platz „{wert}“ ist keine Zahl.") from None
    if not PLATZ_MIN <= p <= PLATZ_MAX:
        raise ValueError(f"Platz {p} gibt es nicht ({PLATZ_MIN} bis {PLATZ_MAX}).")
    return p


# ── Lesen ──────────────────────────────────────────────────────────────────

def plaetze(state) -> dict[int, int | None]:
    """``{platz: clip_id | None}`` aller je vergebenen Plaetze."""
    from sqlalchemy import select
    from src.core.database.models import VjClipBankPlatz
    with state._session() as s:
        return {int(z.platz): (int(z.clip_id) if z.clip_id is not None else None)
                for z in s.execute(select(VjClipBankPlatz)).scalars()}


def _clips_der_show(state) -> dict[int, object]:
    fm = getattr(state, "function_manager", None)
    if fm is None:
        return {}
    return {int(f.id): f for f in fm.all() if getattr(f, "is_vj_clip", False)}


def stand_bauen(state) -> BankStand:
    """Bank-Stand fuer den Renderer (GUI-Thread): Platz -> KOPIE des Clips.
    Ein Platz, dessen Clip fehlt (geloescht), faellt weg — der Bereich zeigt
    dann schwarz."""
    try:
        belegt = plaetze(state)
    except Exception as e:
        from src.core.diagnose_log import melde_still
        melde_still("vj.clipbank", e)
        belegt = {}
    funktionen = _clips_der_show(state)
    clips, namen = {}, {}
    for p, cid in belegt.items():
        f = funktionen.get(cid) if cid is not None else None
        if f is None:
            continue
        clips[p] = f.daten.kopie()
        namen[p] = str(f.name)
    return BankStand(MappingProxyType(clips), MappingProxyType(namen), next(_versionen))


def melden(state) -> None:
    """Neuen Bank-Stand an die Bildschirm-Ausgabe geben (falls es eine gibt)."""
    ausgabe = getattr(state, "vj_ausgabe", None)
    if ausgabe is not None:
        ausgabe.bank_setzen(stand_bauen(state))


# ── Aendern ────────────────────────────────────────────────────────────────

def belegen(state, clip_id: int, platz: int | None = None) -> int:
    """Clip ``clip_id`` auf einen Platz legen; gibt den Platz zurueck.

    Ohne ``platz``: der Platz hinter dem hoechsten je vergebenen (nie ein
    alter). Mit ``platz``: nur, wenn dort kein anderer Clip liegt.
    ``ValueError`` mit Begruendung, wenn es nicht geht."""
    from src.core.database.models import VjClipBankPlatz
    clip_id = int(clip_id)
    if clip_id not in _clips_der_show(state):
        raise ValueError(f"Funktion {clip_id} ist kein Bildschirm-Clip dieser Show.")
    with state._session() as s:
        alle = {int(z.platz): z for z in s.query(VjClipBankPlatz).all()}
        if platz is None:
            p = max(alle, default=0) + 1
            if p > PLATZ_MAX:
                raise ValueError("Die Clip-Bank ist voll (255 Plätze vergeben) — "
                                 "einen Platz verschieben oder leeren.")
        else:
            p = _platz(platz)
            z = alle.get(p)
            if z is not None and z.clip_id is not None and int(z.clip_id) != clip_id:
                raise ValueError(f"Auf Platz {p} liegt schon ein anderer Clip.")
        z = alle.get(p)
        if z is None:
            s.add(VjClipBankPlatz(platz=p, clip_id=clip_id))
        else:
            z.clip_id = clip_id
        s.commit()
    melden(state)
    return p


def leeren(state, platz: int) -> None:
    """Platz leeren. Die Zeile bleibt (Platz wird nie automatisch neu vergeben)."""
    from src.core.database.models import VjClipBankPlatz
    p = _platz(platz)
    with state._session() as s:
        z = s.get(VjClipBankPlatz, p)
        if z is not None:
            z.clip_id = None
            s.commit()
    melden(state)


def _bildschirm_fids(state) -> set[int]:
    return {int(f.fid) for f in state.get_patched_fixtures() if BP.ist_bildschirm(f)}


def _ist_platz_schluessel(attr) -> bool:
    return str(attr).split("#", 1)[0] in BP.CLIP_ATTRS


def _attr_dict_umschreiben(werte: dict, von: int, nach: int, fids: set[int]) -> int:
    """``{fid: {attr: wert}}`` in place; gibt die Zahl der Treffer zurueck."""
    n = 0
    for fid, attrs in list((werte or {}).items()):
        try:
            if int(fid) not in fids or not isinstance(attrs, dict):
                continue
        except (TypeError, ValueError):
            continue
        for a, w in list(attrs.items()):
            if _ist_platz_schluessel(a) and w == von:
                attrs[a] = nach
                n += 1
    return n


def _szenen_kanaele(state, fids: set[int]) -> dict[int, set[int]]:
    """``{fid: {Kanalnummer der Platz-Kanaele}}`` der Bildschirme."""
    from src.core.app_state import get_channels_for_patched
    out: dict[int, set[int]] = {}
    for f in state.get_patched_fixtures():
        if int(f.fid) not in fids:
            continue
        try:
            kan = get_channels_for_patched(f)
        except Exception:
            kan = []
        out[int(f.fid)] = {int(c.channel_number) for c in kan
                           if (getattr(c, "attribute", "") or "") in BP.CLIP_ATTRS}
    return out


def verwendungen(state, platz: int) -> int:
    """Wie viele gespeicherte Werte (Cues, Szenen, Sequenz-Schritte) rufen
    diesen Platz ab? Fuer die Warnung „in n Cues benutzt“."""
    return _umschreiben(state, _platz(platz), None)


def _umschreiben(state, von: int, nach: int | None) -> int:
    """Zaehlen (``nach=None``) oder umschreiben. Programmer zaehlt nicht mit
    (kein gespeicherter Wert), wird beim Umschreiben aber mitgezogen."""
    fids = _bildschirm_fids(state)
    if not fids:
        return 0
    ziel = von if nach is None else nach
    n = 0
    for stack in getattr(state, "cue_stacks", []) or []:
        for cue in getattr(stack, "cues", []) or []:
            n += _attr_dict_umschreiben(cue.values, von, ziel, fids)
    kanaele = _szenen_kanaele(state, fids)
    fm = getattr(state, "function_manager", None)
    for f in (fm.all() if fm is not None else []):
        typ = getattr(getattr(f, "function_type", None), "value", "")
        if typ == "Scene":
            for sv in f.values:
                if sv.value == von and sv.channel in kanaele.get(int(sv.fixture_id), ()):
                    if nach is not None:
                        f.set_value(sv.fixture_id, sv.channel, nach)
                    n += 1
        elif typ == "Sequence":
            for schritt in getattr(f, "steps", None) or ():
                n += _attr_dict_umschreiben(getattr(schritt, "values", None) or {},
                                            von, ziel, fids)
    if nach is not None:
        lock = getattr(state, "_prog_lock", None)
        prog = getattr(state, "programmer", None) or {}
        if lock is not None:
            with lock:
                _attr_dict_umschreiben(prog, von, nach, fids)
        else:
            _attr_dict_umschreiben(prog, von, nach, fids)
    return n


def verschieben(state, von: int, nach: int) -> int:
    """Den Clip von Platz ``von`` auf ``nach`` legen und ALLE Werte, die
    ``von`` abrufen (Cues, Szenen, Sequenz-Schritte, Programmer), auf
    ``nach`` umschreiben. ``von`` bleibt als vergebener, leerer Platz
    stehen. Gibt die Zahl der umgeschriebenen gespeicherten Werte zurueck.
    ``ValueError``, wenn ``von`` leer oder ``nach`` belegt ist."""
    from src.core.database.models import VjClipBankPlatz
    von, nach = _platz(von), _platz(nach)
    if von == nach:
        return 0
    with state._session() as s:
        quelle = s.get(VjClipBankPlatz, von)
        if quelle is None or quelle.clip_id is None:
            raise ValueError(f"Auf Platz {von} liegt kein Clip.")
        z = s.get(VjClipBankPlatz, nach)
        if z is not None and z.clip_id is not None:
            raise ValueError(f"Auf Platz {nach} liegt schon ein Clip.")
        cid = quelle.clip_id
        if z is None:
            s.add(VjClipBankPlatz(platz=nach, clip_id=cid))
        else:
            z.clip_id = cid
        quelle.clip_id = None
        s.commit()
    n = _umschreiben(state, von, nach)
    melden(state)
    return n


# ── Show-Datei ─────────────────────────────────────────────────────────────

def als_liste(state) -> list[dict]:
    """Block ``vj_clipbank`` der Show-Datei (sortiert, leer = keine Plaetze)."""
    return [{"platz": p, "clip_id": c} for p, c in sorted(plaetze(state).items())]


def aus_liste(state, liste, melde=None) -> int:
    """Block ``vj_clipbank`` in die Show-DB (vorher leeren). Kaputte Eintraege
    werden einzeln uebersprungen und ueber ``melde(text, fehler)`` gemeldet;
    doppelte Plaetze: der erste gewinnt. Gibt die Zahl der Plaetze zurueck."""
    from sqlalchemy import delete
    from src.core.database.models import VjClipBankPlatz
    zeilen: dict[int, int | None] = {}
    for nr, e in enumerate(liste if isinstance(liste, list) else [], start=1):
        try:
            if not isinstance(e, dict):
                raise TypeError(f"Eintrag ist kein Objekt, sondern {type(e).__name__}")
            p = _platz(e.get("platz"))
            cid = e.get("clip_id")
            cid = None if cid is None else int(cid)
            if p in zeilen:
                raise ValueError(f"Platz {p} steht doppelt in der Datei")
            zeilen[p] = cid
        except Exception as ex:
            if melde is not None:
                melde(f"Clip-Bank-Eintrag {nr} übersprungen", ex)
    with state._session() as s:
        s.execute(delete(VjClipBankPlatz))
        for p, cid in sorted(zeilen.items()):
            s.add(VjClipBankPlatz(platz=p, clip_id=cid))
        s.commit()
    return len(zeilen)


def leeren_alle(state) -> None:
    """Show-Reset: Bank leeren."""
    from sqlalchemy import delete
    from src.core.database.models import VjClipBankPlatz
    with state._session() as s:
        s.execute(delete(VjClipBankPlatz))
        s.commit()
