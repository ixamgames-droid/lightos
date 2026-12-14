"""VJ-19: Bildschirm-Paletten — ein gespeicherter Bildschirm-Look.

Wunsch des Betreibers (07.12.2026): im Programmer ein paar Bildschirm-Looks
vorgeben und ueber die Virtuelle Konsole abrufen. Eine Bildschirm-Palette ist
KEINE Parallelwelt, sondern eine normale :class:`~src.core.engine.palette.
Palette` vom Typ ``PaletteType.SCREEN`` („Screen“): gleiche Speicherung im
``PaletteManager``, gleiche Show-Rundreise (``palettes`` in der Show-Datei),
gleiche Suche im Preset-Browser.

**Werte je Bereich, nie der Master.** Gespeichert werden nur Bereichs-
Attribute (:data:`GRUPPEN`): Clip, Overlay, Inhalt, Farbe, Text, Tempo,
Strobe und — nur wenn beim Speichern gewaehlt — der Bereichs-Dimmer. Der
Master-Dimmer (Kanal 1, ``intensity``) kommt nie hinein und wird nie
geschrieben; Farbe zieht den Dimmer nie mit (Standard ohne Dimmer).

**Schluessel:** bereichs-relativ wie Bereich B1 (``vj_clip``, ``color_r``,
``intensity`` = Bereichs-Dimmer). Unterscheiden sich die Bereiche beim
Speichern, traegt jeder Bereich ``attr@i`` (i = 0, 1, … in der Reihenfolge
der Ziele). Beim Anwenden bekommt Ziel j den gespeicherten Bereich
``j mod n`` — ein Ein-Bereich-Look passt damit auf jeden Bildschirm, ein
2x2-Look verteilt sich auf ein 2x2-Raster.

**Anwenden** schreibt nur Programmer-Werte (``AppState.set_programmer_value``
mit dem genauen Bereichs-Schluessel, ohne ``head`` — ein Kopf-Dimmer zoege
sonst den geteilten Master mit, FM-17). Kanaele, die der Ziel-Modus nicht
hat (z. B. ``vj_clip`` auf einem Bildschirm ohne Clip-Modus), werden still
ausgelassen und im Bericht gezaehlt. Clip und Overlay wechseln im Renderer
wie beim Clip-Start auf dem naechsten Fangpunkt; ``sofort`` zieht den
Wechsel mit „⚡ Jetzt“ vor. Die uebrigen Werte gelten sofort. Blackout,
Grand-Master und Bildschirm-Schwarz sitzen hinter dem Programmer und
gewinnen immer.

Qt-frei.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import bildschirm_profil as BP
from .kanaele import bereich_schluessel

#: Attribut-Gruppen, die man beim Speichern waehlt (Schluessel -> Attribute).
GRUPPEN: dict[str, tuple[str, ...]] = {
    "clip": ("vj_clip",),
    "overlay": ("vj_overlay",),
    "inhalt": ("vj_inhalt",),
    "farbe": ("color_r", "color_g", "color_b"),
    "text": ("vj_text", "vj_textart"),
    "tempo": ("vj_tempo",),
    "strobe": ("strobe",),
    "dimmer": ("intensity",),
}
#: Anzeige-Namen der Gruppen (Speichern-Dialog).
GRUPPEN_NAMEN: dict[str, str] = {
    "clip": "Clip", "overlay": "Overlay", "inhalt": "Inhalt", "farbe": "Farbe",
    "text": "Text", "tempo": "Tempo", "strobe": "Strobe",
    "dimmer": "Bereichs-Dimmer",
}
#: Standard beim Speichern: alles ausser Strobe und Bereichs-Dimmer.
STANDARD: tuple[str, ...] = ("clip", "overlay", "inhalt", "farbe", "text", "tempo")
#: Alle erlaubten Bereichs-Attribute (``intensity`` = Bereichs-Dimmer).
ATTRIBUTE: frozenset = frozenset(a for t in GRUPPEN.values() for a in t)
#: Ordner neuer Bildschirm-Paletten im ``PaletteManager``.
ORDNER = "Bildschirm"
#: Zusatz-Schluessel einer Mehr-Bereich-Palette: Zahl der gespeicherten
#: Bereiche (auch leere am Ende). Kein Kanal, wird nie geschrieben. Alte
#: Paletten ohne ihn: Zahl = hoechster ``@i`` + 1 (wie bisher).
BEREICHE_SCHLUESSEL = "vj_bereiche"


@dataclass
class Bericht:
    """Ergebnis von :func:`anwenden`."""
    gesetzt: int = 0
    ausgelassen: int = 0      # Kanal fehlt im Ziel-Modus
    ziele: int = 0

    def text(self) -> str:
        t = f"{self.gesetzt} Werte auf {self.ziele} Bereiche"
        if self.ausgelassen:
            t += f", {self.ausgelassen} ausgelassen (Kanal fehlt im Modus)"
        return t


# ── Typ ──────────────────────────────────────────────────────────────────────

def typ():
    from src.core.engine.palette import PaletteType
    return PaletteType.SCREEN


def ist_bildschirm_palette(p) -> bool:
    return p is not None and getattr(p, "type", None) == typ()


def liste(manager=None) -> list:
    """Alle Bildschirm-Paletten (Reihenfolge des Managers)."""
    if manager is None:
        from src.core.engine.palette import get_palette_manager
        manager = get_palette_manager()
    return list(manager.get_by_type(typ()))


def finden(name: str, manager=None):
    return next((p for p in liste(manager) if p.name == str(name or "")), None)


# ── Ziele ────────────────────────────────────────────────────────────────────

def bildschirme(state) -> list:
    """Alle gepatchten Bildschirme (jeder Modus, nicht nur Clip)."""
    return [fx for fx in state.get_patched_fixtures() if BP.ist_bildschirm(fx)]


def bereichszahl(fx) -> int:
    z, s, _c = BP.modus_aus_name(getattr(fx, "mode_name", ""),
                                 getattr(fx, "channel_count", None))
    return int(z) * int(s)


def ziele(state, fids=(), bereiche=()) -> list[tuple[int, int]]:
    """``(fid, k)`` der gewaehlten Bildschirme/Bereiche (leer = alle)."""
    fset = {int(f) for f in fids} if fids else None
    bset = {int(k) for k in bereiche} if bereiche else None
    aus = []
    for fx in bildschirme(state):
        if fset is not None and int(fx.fid) not in fset:
            continue
        for k in range(bereichszahl(fx)):
            if bset is None or k in bset:
                aus.append((int(fx.fid), k))
    return aus


def _schluessel_von(state, fid: int) -> set[str]:
    """Programmer-Schluessel, die der Bildschirm ``fid`` wirklich hat."""
    fx = next((f for f in state.get_patched_fixtures() if int(f.fid) == int(fid)), None)
    if fx is None:
        return set()
    from .kanaele import plan_fuer
    try:
        return {k for k, _i in plan_fuer(fx).layout}
    except Exception:
        return set()


# ── Werte ────────────────────────────────────────────────────────────────────

def attribute_von(gruppen) -> list[str]:
    aus: list[str] = []
    for g in gruppen or ():
        for a in GRUPPEN.get(str(g), ()):
            if a not in aus:
                aus.append(a)
    return aus


def werte_als_palette(bereichs_werte: list[dict]) -> dict[str, int]:
    """Bereichs-Werte -> ``Palette.values``.

    Tragen alle belegten Bereiche dieselben Werte, ist es ein Ein-Bereich-
    Look mit einfachen Schluesseln (leere Bereiche zaehlen dann nicht — der
    Look passt so auf jeden Bildschirm). Sonst ``attr@i`` je Bereich und
    :data:`BEREICHE_SCHLUESSEL` = Zahl der Bereiche: ein leerer Bereich bleibt
    ein leerer Bereich — auch am Ende der Liste — und laesst beim Anwenden
    sein Ziel unveraendert (nie genullt)."""
    teile = [{a: int(v) for a, v in w.items() if a in ATTRIBUTE}
             for w in bereichs_werte]
    voll = [t for t in teile if t]
    if not voll:
        return {}
    if all(t == voll[0] for t in voll):
        return dict(voll[0])
    # Leere Bereiche behalten ihren Index (sonst rutschte B3 auf B2) und
    # zaehlen mit (sonst bekam ein leerer B4 beim Anwenden B1 = 4 mod 3).
    aus = {f"{a}@{i}": v for i, t in enumerate(teile) for a, v in t.items()}
    aus[BEREICHE_SCHLUESSEL] = len(teile)
    return aus


def bereichs_werte(palette) -> list[dict[str, int]]:
    """``Palette.values`` -> Werte je gespeichertem Bereich (``[{attr: v}]``)."""
    einfach: dict[str, int] = {}
    je: dict[int, dict[str, int]] = {}
    werte = getattr(palette, "values", None) or {}
    try:
        anzahl = max(0, min(64, int(werte.get(BEREICHE_SCHLUESSEL, 0) or 0)))
    except (TypeError, ValueError, AttributeError):
        anzahl = 0
    for schl, v in werte.items():
        attr, at, idx = str(schl).partition("@")
        if attr not in ATTRIBUTE:
            continue
        try:
            wert = max(0, min(255, int(v)))
        except (TypeError, ValueError):
            continue
        if not at:
            einfach[attr] = wert
        elif idx.isdigit():
            je.setdefault(int(idx), {})[attr] = wert
    if je or anzahl > 1:
        # Luecken (Bereich ohne Werte) bleiben als leerer Bereich stehen —
        # mit ``vj_bereiche`` auch leere Bereiche am Ende.
        n = max(anzahl, (max(je) + 1) if je else 0)
        return [dict(einfach, **je.get(i, {})) for i in range(n)]
    return [einfach] if einfach else []


def aus_programmer(state, name: str, ziele_liste, gruppen=STANDARD,
                   ordner: str = ORDNER):
    """Neue Bildschirm-Palette aus dem Programmer-Stand der Ziele. Nur
    Attribute der gewaehlten ``gruppen`` (Standard ohne Dimmer); nur Werte,
    die wirklich im Programmer stehen. ``None``, wenn nichts zu speichern ist."""
    from src.core.engine.palette import Palette
    attrs = attribute_von(gruppen)
    teile = []
    for fid, k in ziele_liste:
        prog = state.programmer.get(int(fid), {}) or {}
        w = {}
        for a in attrs:
            v = prog.get(bereich_schluessel(a, int(k)))
            if v is not None:
                w[a] = int(v)
        teile.append(w)
    werte = werte_als_palette(teile)
    if not werte:
        return None
    return Palette(name=str(name), type=typ(), values=werte,
                   tags=["bildschirm"], folder=ordner)


def look_als_palette(name: str, clip_platz: int | None, overlay_platz: int | None,
                     ordner: str = ORDNER):
    """Visual Deck „Look → Palette“: Clip und Overlay einer Look-Spalte."""
    from src.core.engine.palette import Palette
    werte = {}
    if clip_platz:
        werte["vj_clip"] = int(clip_platz)
    if overlay_platz:
        werte["vj_overlay"] = int(overlay_platz)
    if not werte:
        return None
    return Palette(name=str(name), type=typ(), values=werte,
                   tags=["bildschirm", "look"], folder=ordner)


def speichern(palette, manager=None):
    """Palette in den Manager (gleichnamige Bildschirm-Palette wird ersetzt)."""
    from src.core.engine.palette import get_palette_manager
    m = manager or get_palette_manager()
    alt = finden(palette.name, m)
    if alt is not None:
        alt.values = dict(palette.values)
        alt.fixture_values = {}
        alt.tags = list(palette.tags)
        m._notify_palettes_changed()
        return alt
    m.add(palette)
    return palette


def anwenden(state, palette, ziele_liste=None, sofort: bool = False) -> Bericht:
    """Palette auf die Ziele ``[(fid, k)]`` (None = alle Bildschirme)."""
    bericht = Bericht()
    teile = bereichs_werte(palette)
    zl = list(ziele(state) if ziele_liste is None else ziele_liste)
    bericht.ziele = len(zl)
    if not any(teile) or not zl:
        return bericht
    from src.core.programmer_verlauf import schritt
    vorhanden: dict[int, set] = {}
    with schritt(state, f"Bildschirm-Palette {getattr(palette, 'name', '')}".strip()):
        for j, (fid, k) in enumerate(zl):
            fid = int(fid)
            if fid not in vorhanden:
                vorhanden[fid] = _schluessel_von(state, fid)
            # Leerer gespeicherter Bereich: Ziel bleibt unveraendert.
            for attr, wert in teile[j % len(teile)].items():
                schl = bereich_schluessel(attr, int(k))
                # Nie der Master: ``intensity`` ist hier stets der Bereichs-
                # Dimmer (intensity#(k+1)); fehlende Kanaele still auslassen.
                if attr not in ATTRIBUTE or schl == "intensity" \
                        or schl not in vorhanden[fid]:
                    bericht.ausgelassen += 1
                    continue
                state.set_programmer_value(fid, schl, int(wert))
                bericht.gesetzt += 1
    if sofort and bericht.gesetzt:
        ausgabe = getattr(state, "vj_ausgabe", None)
        if ausgabe is not None:
            ausgabe.jetzt({f for f, _k in zl})
    return bericht


def aufnehmen_in(palette, state, fixture_ids=None) -> None:
    """``Palette.record_from_programmer`` fuer den Typ SCREEN: aus allen
    Bereichen der (gewaehlten) Bildschirme, Standard-Gruppen, nie Master."""
    fids = [int(f) for f in fixture_ids] if fixture_ids else ()
    neu = aus_programmer(state, palette.name, ziele(state, fids), STANDARD)
    palette.values = dict(neu.values) if neu is not None else {}
    palette.fixture_values = {}
