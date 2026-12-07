"""VJ-5: das Clip-Modell — eine Bildschirm-Animation in Beats, ohne Pixel.

Ein Clip ist eine reine Funktion ``f(beat, audio, parameter)`` (Endkonzept
„Visual Deck“, Abschnitt 4). Er kennt weder Pixel noch Sekunden: dieselbe
Beschreibung laeuft im numpy-Renderer (VJ-1/VJ-5) und spaeter auf der GPU
(VJ-13), Vorschau und Ausgabe sehen gleich aus.

Aufbau (alle Zeiten in Beats):

* :class:`ClipDaten` — Laenge (hoechstens :data:`MAX_LAENGE_BEATS`),
  Schleife, Taktart, Trigger, Spur-Vorschlag (Clip/Overlay) und hoechstens
  :data:`MAX_EBENEN` Ebenen.
* :class:`Ebene` — Mischmodus (:data:`MISCHMODI`), Deckkraft 0..1, aus/solo
  und die Bloecke darauf.
* :class:`Block` — Start und Laenge in Beats (Raster 1/16), ein Erzeuger
  (Schluessel aus dem Katalog, z. B. ``"tunnel"``), Parameter und
  Modulatoren.
* :class:`Modulator` — ``Wert = Basis·(1−tiefe) + tiefe·(von + q·(bis−von))``
  mit ``q`` = Quelle (Puls, Sinus, Dreieck, Saege, Zufall je Zyklus,
  16 Schritte, Bass/Mitten/Hoehen) im Zyklus von ``teiler`` Beats. Mit
  ``von=0, bis=1`` ist das genau die Formel des Endkonzepts.

**Robust laden:** :meth:`ClipDaten.aus_dict` wirft nie. Unbekannte Werte
fallen auf den Standard, zu viele Ebenen werden abgeschnitten, unbekannte
Schluessel (eine neuere Programmversion) bleiben in ``rest`` erhalten und
gehen beim Speichern wieder mit hinaus.

Qt-frei, ohne AppState. Die Funktion dazu (Speichern in der Show) ist
``src/core/engine/vj_clip.VjClip``.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

from . import katalog

#: Hoechstzahl der Ebenen je Clip (numpy-Renderer, Endkonzept Abschnitt 6).
MAX_EBENEN = 3
#: Laengster Clip (Beats) — 64 Takte zu 4 Beats.
MAX_LAENGE_BEATS = 256.0
#: Feinstes Raster fuer Block-Start und -Laenge (1/16 Takt = 1/4 Beat).
RASTER_BEATS = 0.25
#: Mischmodi. NUR ANHAENGEN (gespeicherte Clips nennen den Namen).
MISCHMODI: tuple[str, ...] = ("normal", "addieren", "multiplizieren", "bildschirm")
#: Modulator-Quellen. NUR ANHAENGEN.
QUELLEN: tuple[str, ...] = ("puls", "sinus", "dreieck", "saege", "zufall_beat",
                            "schritte", "bass", "mid", "high")
#: Trigger und Spur-Vorschlag (Endkonzept Abschnitt 4).
TRIGGER: tuple[str, ...] = ("normal", "toggle", "gate")
SPUREN: tuple[str, ...] = ("clip", "overlay")
#: Kuerzester und laengster Modulator-Zyklus (1/16 Takt … 8 Takte).
TEILER_MIN, TEILER_MAX = 0.25, 32.0
#: Schritte eines Schritt-Modulators.
SCHRITTE = 16

_ZAHL_MAX = 1e6


def _zahl(v, std: float, lo: float = -_ZAHL_MAX, hi: float = _ZAHL_MAX) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return std
    if f != f or f in (float("inf"), float("-inf")):
        return std
    return max(lo, min(hi, f))


def _ganz(v, std: int, lo: int, hi: int) -> int:
    try:
        if isinstance(v, bool):
            raise TypeError
        i = int(v)
    except (TypeError, ValueError, OverflowError):
        return std
    return max(lo, min(hi, i))


def _wahl(v, erlaubt: tuple[str, ...], std: str) -> str:
    s = str(v or "").strip().lower()
    return s if s in erlaubt else std


def _raster(beats: float) -> float:
    """Auf 1/16 Takt runden (Endkonzept: Raster bis 1/16)."""
    return round(beats / RASTER_BEATS) * RASTER_BEATS


def _rest(d: dict, bekannt: tuple[str, ...]) -> dict:
    """Unbekannte Schluessel einer neueren Version — unveraendert mitnehmen."""
    return {k: copy.deepcopy(v) for k, v in d.items() if k not in bekannt}


def _param(d) -> dict:
    """Block-Parameter: nur JSON-taugliche Grundwerte (Zahl, Text, bool,
    Listen davon) — alles andere faellt weg."""
    if not isinstance(d, dict):
        return {}
    out = {}
    for k, v in d.items():
        if isinstance(v, (bool, int, float, str)) or v is None:
            out[str(k)] = v
        elif isinstance(v, (list, tuple)):
            out[str(k)] = copy.deepcopy(list(v))
    return out


# ── Modulator ──────────────────────────────────────────────────────────────

_MOD_SCHLUESSEL = ("param", "quelle", "teiler", "tiefe", "von", "bis", "schritte")


@dataclass
class Modulator:
    param: str = "deckkraft"
    quelle: str = "puls"
    teiler: float = 1.0          # Beats je Zyklus
    tiefe: float = 1.0           # 0..1
    von: float = 0.0
    bis: float = 1.0
    schritte: list = field(default_factory=lambda: [1.0] * SCHRITTE)
    rest: dict = field(default_factory=dict)

    @classmethod
    def aus_dict(cls, d) -> Modulator:
        if not isinstance(d, dict):
            return cls()
        roh = d.get("schritte")
        schritte = ([_zahl(x, 0.0, 0.0, 1.0) for x in roh[:SCHRITTE]]
                    if isinstance(roh, list) and roh else [1.0] * SCHRITTE)
        return cls(param=str(d.get("param") or "deckkraft")[:40],
                   quelle=_wahl(d.get("quelle"), QUELLEN, "puls"),
                   teiler=_zahl(d.get("teiler"), 1.0, TEILER_MIN, TEILER_MAX),
                   tiefe=_zahl(d.get("tiefe"), 1.0, 0.0, 1.0),
                   von=_zahl(d.get("von"), 0.0), bis=_zahl(d.get("bis"), 1.0),
                   schritte=schritte, rest=_rest(d, _MOD_SCHLUESSEL))

    def als_dict(self) -> dict:
        d = copy.deepcopy(self.rest)
        d.update({"param": self.param, "quelle": self.quelle,
                  "teiler": self.teiler, "tiefe": self.tiefe,
                  "von": self.von, "bis": self.bis})
        if self.quelle == "schritte":
            d["schritte"] = list(self.schritte)
        return d

    def quelle_wert(self, beat: float, *, saat: int = 0, spektrum=None) -> float:
        """Quelle 0..1 an der Beat-Position (Zyklus = ``teiler`` Beats)."""
        t = beat / max(TEILER_MIN, self.teiler)
        f = t - math.floor(t)
        q = self.quelle
        if q == "puls":
            return math.exp(-4.0 * f)
        if q == "sinus":
            return 0.5 - 0.5 * math.cos(2.0 * math.pi * f)
        if q == "dreieck":
            return 1.0 - abs(2.0 * f - 1.0)
        if q == "saege":
            return f
        if q == "zufall_beat":
            n = int(math.floor(t)) & 0xFFFFFFFF
            x = (n * 2654435761 + int(saat) * 40503 + 12345) & 0xFFFFFFFF
            x ^= x >> 15
            x = (x * 2246822519) & 0xFFFFFFFF
            x ^= x >> 13
            return (x & 0xFFFF) / 65535.0
        if q == "schritte":
            s = self.schritte or [1.0]
            return float(s[int(math.floor(t)) % len(s)])
        if q in ("bass", "mid", "high"):
            return _band(spektrum, ("bass", "mid", "high").index(q))
        return 0.0

    def anwenden(self, basis: float, beat: float, *, saat: int = 0,
                 spektrum=None) -> float:
        q = self.quelle_wert(beat, saat=saat, spektrum=spektrum)
        return basis * (1.0 - self.tiefe) + self.tiefe * (self.von + q * (self.bis - self.von))


def _band(spektrum, i: int) -> float:
    """Drittel ``i`` (0 Bass, 1 Mitten, 2 Hoehen) des Spektrums, 0..1. Ohne
    Musik 0 — der Modulator haelt dann seinen Grundwert (Basis·(1−tiefe))."""
    if spektrum is None:
        return 0.0
    try:
        werte = [float(x) for x in spektrum]
    except (TypeError, ValueError):
        return 0.0
    n = len(werte)
    if n == 0:
        return 0.0
    a, b = n * i // 3, max(n * i // 3 + 1, n * (i + 1) // 3)
    teil = werte[a:b]
    return max(0.0, min(1.0, sum(teil) / len(teil))) if teil else 0.0


# ── Block ──────────────────────────────────────────────────────────────────

_BLOCK_SCHLUESSEL = ("id", "start_beat", "laenge_beats", "erzeuger", "param",
                     "modulatoren")


@dataclass
class Block:
    id: int = 1
    start_beat: float = 0.0
    laenge_beats: float = 16.0
    erzeuger: str = "tunnel"     # Katalog-Schluessel (src/core/vj/katalog.py)
    param: dict = field(default_factory=dict)
    modulatoren: list = field(default_factory=list)
    rest: dict = field(default_factory=dict)

    @classmethod
    def aus_dict(cls, d) -> Block:
        if not isinstance(d, dict):
            return cls()
        mods = d.get("modulatoren")
        return cls(id=_ganz(d.get("id"), 1, 0, 2**31 - 1),
                   start_beat=_raster(_zahl(d.get("start_beat"), 0.0, 0.0,
                                            MAX_LAENGE_BEATS)),
                   laenge_beats=max(RASTER_BEATS, _raster(_zahl(
                       d.get("laenge_beats"), 16.0, RASTER_BEATS, MAX_LAENGE_BEATS))),
                   erzeuger=str(d.get("erzeuger") or "schwarz")[:60],
                   param=_param(d.get("param")),
                   modulatoren=[Modulator.aus_dict(m) for m in mods]
                   if isinstance(mods, list) else [],
                   rest=_rest(d, _BLOCK_SCHLUESSEL))

    def als_dict(self) -> dict:
        d = copy.deepcopy(self.rest)
        d.update({"id": self.id, "start_beat": self.start_beat,
                  "laenge_beats": self.laenge_beats, "erzeuger": self.erzeuger,
                  "param": copy.deepcopy(self.param),
                  "modulatoren": [m.als_dict() for m in self.modulatoren]})
        return d

    def enthaelt(self, beat: float) -> bool:
        return self.start_beat <= beat < self.start_beat + self.laenge_beats

    def inhalt_id(self) -> int:
        """Katalog-ID des Erzeugers; unbekannt -> schwarz."""
        e = katalog.nach_schluessel(self.erzeuger)
        return e.id if e is not None else katalog.SCHWARZ


# ── Ebene ──────────────────────────────────────────────────────────────────

_EBENE_SCHLUESSEL = ("id", "name", "mischmodus", "deckkraft", "aus", "solo",
                     "gesperrt_remix", "bloecke")


@dataclass
class Ebene:
    id: int = 1
    name: str = "Ebene"
    mischmodus: str = "normal"
    deckkraft: float = 1.0
    aus: bool = False
    solo: bool = False
    gesperrt_remix: bool = False
    bloecke: list = field(default_factory=list)
    rest: dict = field(default_factory=dict)

    @classmethod
    def aus_dict(cls, d) -> Ebene:
        if not isinstance(d, dict):
            return cls()
        bl = d.get("bloecke")
        return cls(id=_ganz(d.get("id"), 1, 0, 2**31 - 1),
                   name=str(d.get("name") or "Ebene")[:80],
                   mischmodus=_wahl(d.get("mischmodus"), MISCHMODI, "normal"),
                   deckkraft=_zahl(d.get("deckkraft"), 1.0, 0.0, 1.0),
                   aus=bool(d.get("aus", False)), solo=bool(d.get("solo", False)),
                   gesperrt_remix=bool(d.get("gesperrt_remix", False)),
                   bloecke=[Block.aus_dict(b) for b in bl] if isinstance(bl, list) else [],
                   rest=_rest(d, _EBENE_SCHLUESSEL))

    def als_dict(self) -> dict:
        d = copy.deepcopy(self.rest)
        d.update({"id": self.id, "name": self.name, "mischmodus": self.mischmodus,
                  "deckkraft": self.deckkraft, "aus": self.aus, "solo": self.solo,
                  "gesperrt_remix": self.gesperrt_remix,
                  "bloecke": [b.als_dict() for b in self.bloecke]})
        return d

    def block_bei(self, beat: float) -> Block | None:
        """Der Block an dieser Clip-Position. Ueberlappen sich Bloecke, gewinnt
        der spaeter beginnende (er liegt in der Zeitleiste „oben“)."""
        treffer = None
        for b in self.bloecke:
            if b.enthaelt(beat) and (treffer is None or b.start_beat >= treffer.start_beat):
                treffer = b
        return treffer


# ── Clip ───────────────────────────────────────────────────────────────────

_CLIP_SCHLUESSEL = ("version", "laenge_beats", "schleife", "takt_art", "trigger",
                    "spur", "gesperrt", "ebenen")
#: Format-Version der Clip-Beschreibung (``vj_clip.version``).
VERSION = 1


@dataclass
class ClipDaten:
    laenge_beats: float = 16.0
    schleife: bool = True
    takt_art: int = 4
    trigger: str = "normal"
    spur: str = "clip"           # Spur-Vorschlag: clip | overlay
    gesperrt: bool = False       # Dauerebene (bleibt bei Look-Wechsel)
    ebenen: list = field(default_factory=list)
    rest: dict = field(default_factory=dict)

    @classmethod
    def aus_dict(cls, d) -> ClipDaten:
        """Nie werfen: kaputt -> Standard, zu viele Ebenen -> die ersten drei."""
        if not isinstance(d, dict):
            return cls()
        eb = d.get("ebenen")
        ebenen = [Ebene.aus_dict(e) for e in eb[:MAX_EBENEN]] if isinstance(eb, list) else []
        rest = _rest(d, _CLIP_SCHLUESSEL)
        if isinstance(eb, list) and len(eb) > MAX_EBENEN:
            # Nicht still verlieren: die ueberzaehligen Ebenen bleiben als Rest
            # in der Datei (ein spaeterer GPU-Renderer kann mehr).
            rest["ebenen_ueberzaehlig"] = copy.deepcopy(eb[MAX_EBENEN:])
        return cls(laenge_beats=max(RASTER_BEATS, _raster(_zahl(
                       d.get("laenge_beats"), 16.0, RASTER_BEATS, MAX_LAENGE_BEATS))),
                   schleife=bool(d.get("schleife", True)),
                   takt_art=_ganz(d.get("takt_art"), 4, 1, 16),
                   trigger=_wahl(d.get("trigger"), TRIGGER, "normal"),
                   spur=_wahl(d.get("spur"), SPUREN, "clip"),
                   gesperrt=bool(d.get("gesperrt", False)),
                   ebenen=ebenen, rest=rest)

    def als_dict(self) -> dict:
        d = copy.deepcopy(self.rest)
        d.update({"version": VERSION, "laenge_beats": self.laenge_beats,
                  "schleife": self.schleife, "takt_art": self.takt_art,
                  "trigger": self.trigger, "spur": self.spur,
                  "gesperrt": self.gesperrt,
                  "ebenen": [e.als_dict() for e in self.ebenen[:MAX_EBENEN]]})
        return d

    def kopie(self) -> ClipDaten:
        """Unabhaengige Kopie (fuer den Render-Thread: nie geteilt)."""
        return ClipDaten.aus_dict(self.als_dict())

    def lokal(self, beat: float) -> float:
        """Clip-Position zur Laufzeit ``beat`` seit dem Start: Schleife ->
        modulo Laenge, sonst am Ende stehen bleiben (letztes Raster davor)."""
        b = max(0.0, float(beat))
        n = max(RASTER_BEATS, self.laenge_beats)
        if self.schleife:
            return b % n
        return min(b, n - 1e-6)

    def sichtbare_ebenen(self) -> list:
        """Ebenen in Zeichenreihenfolge (unten zuerst): ``aus`` faellt weg;
        ist eine Ebene ``solo``, zaehlen nur die Solo-Ebenen."""
        ebenen = [e for e in self.ebenen[:MAX_EBENEN] if not e.aus]
        solo = [e for e in ebenen if e.solo]
        return solo or ebenen


def einfacher_clip(*erzeuger: str, laenge_beats: float = 16.0,
                   mischmodi: tuple = ()) -> ClipDaten:
    """Bequemer Clip: je Erzeuger eine Ebene mit einem Block ueber die ganze
    Laenge (Tests, Vorlagen, Messung)."""
    ebenen = []
    for i, e in enumerate(erzeuger[:MAX_EBENEN]):
        modus = mischmodi[i] if i < len(mischmodi) else ("normal" if i == 0 else "addieren")
        ebenen.append(Ebene(id=i + 1, name=f"Ebene {i + 1}", mischmodus=modus,
                            bloecke=[Block(id=1, start_beat=0.0,
                                           laenge_beats=laenge_beats, erzeuger=e)]))
    return ClipDaten(laenge_beats=laenge_beats, ebenen=ebenen)
