"""VJ-8: Vorlagen, Inspektor-Felder, Remix und Kostenschaetzung — ohne Qt.

**Vorlagen** sind fertige Clips (:class:`~.clip.ClipDaten`) mit Name und Art:

* **Eingebaut** (:data:`EINGEBAUT`) — im Programm, schreibgeschuetzt, alle im
  Beat bewegt (Modulatoren oder Erzeuger, die selbst im Beat laufen).
* **Meine** — benutzerweit im App-Datenordner (``vj_vorlagen/``, je Vorlage
  eine JSON-Datei, ueber :func:`src.core.paths.app_data_dir`). Beim Benutzen
  entsteht IMMER eine Kopie in der Show (der Clip traegt alle Daten selbst):
  die Show bleibt auf jedem Rechner vollstaendig, auch ohne die Vorlage.

**Inspektor-Felder** (:func:`felder`): nur die Parameter, die der Erzeuger
wirklich nutzt (``used_fields``). Jedes Zahlenfeld kann einen „+ Beat“-
Modulator bekommen (:func:`beat_setzen`).

**Remix** (:func:`remix`) aendert nur Ebenen ohne ``gesperrt_remix`` —
gesperrte bleiben bitgleich. Farbe aendert dabei nur die Palette, nie die
Helligkeit (Farbe zieht den Dimmer nie mit).

**Kosten** (:func:`kosten`): geschaetzte Renderzeit je Bild bei Full-HD aus
einer Tabelle je Erzeuger (gemessen am numpy-Renderer, gerundet) — eine
Schaetzung, keine Messung.
"""
from __future__ import annotations

import copy
import json
import os
import random
import re
from dataclasses import dataclass, field

from . import katalog
from .clip import (MAX_EBENEN, MISCHMODI, QUELLEN, TEILER_MAX, TEILER_MIN,
                   Block, ClipDaten, Ebene, Modulator)

#: Filter der Galerie: Schluessel -> Anzeige. Reihenfolge = Knopfreihe.
ARTEN: tuple[tuple[str, str], ...] = (
    ("alle", "Alle"), ("tunnel", "Tunnel"), ("ringe", "Ringe"),
    ("partikel", "Partikel"), ("verlauf", "Verlauf"), ("spektrum", "Spektrum"),
    ("text", "Text"), ("medien", "Video/Bild"), ("matrix", "Matrix"),
    ("meine", "Meine"),
)
#: Ordnername der benutzerweiten Vorlagen im App-Datenordner.
ORDNER_NAME = "vj_vorlagen"
#: Formen fuer „+ Beat“ (Reihenfolge des Durchschaltens). Teilmenge von QUELLEN.
BEAT_FORMEN: tuple[str, ...] = ("puls", "sinus", "dreieck", "saege",
                                "zufall_beat", "bass")
FORM_NAMEN = {"puls": "Puls", "sinus": "Sinus", "dreieck": "Dreieck",
              "saege": "Säge", "zufall_beat": "Zufall", "bass": "Bass",
              "mid": "Mitten", "high": "Höhen", "schritte": "Schritte"}
#: Raten fuer „+ Beat“ in Beats je Zyklus.
BEAT_RATEN: tuple[float, ...] = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0)


def art_von_erzeuger(schluessel: str) -> str:
    """Galerie-Art eines Erzeugers (Katalog-Schluessel)."""
    e = katalog.nach_schluessel(schluessel)
    if e is None:
        return "verlauf"
    if e.art == "matrix":
        return "matrix"
    if e.art == "medien":
        return "medien"
    return {"tunnel": "tunnel", "ringe": "ringe", "partikel": "partikel",
            "spektrum": "spektrum", "text": "text"}.get(schluessel, "verlauf")


def art_von_clip(daten: ClipDaten) -> str:
    """Art = die der untersten Ebene mit einem Block."""
    for e in daten.ebenen:
        if e.bloecke:
            return art_von_erzeuger(e.bloecke[0].erzeuger)
    return "verlauf"


# ── Inspektor-Felder (used_fields) ─────────────────────────────────────────

@dataclass(frozen=True)
class Feld:
    """Ein Inspektor-Feld. ``ort``: ``ebene`` (Deckkraft) oder ``block``."""
    name: str
    titel: str
    von: float
    bis: float
    std: float
    schritt: float = 0.01
    ort: str = "block"
    tipp: str = ""
    beat: bool = True          # „+ Beat“ moeglich


_DECKKRAFT = Feld("deckkraft", "Deckkraft", 0.0, 1.0, 1.0, ort="ebene",
                  tipp="Wie stark die Ebene ueber den unteren liegt.")
_HELL = Feld("helligkeit", "Helligkeit", 0.0, 1.0, 1.0,
             tipp="Helligkeit dieser Ebene (Master und Bereichs-Dimmer wirken "
                  "danach unveraendert).")
_TEMPO = Feld("tempo", "Tempo", 0.25, 4.0, 1.0, 0.25,
              tipp="Wie schnell der Inhalt im Beat laeuft (2 = doppelt).")


def felder(erzeuger: str) -> list[Feld]:
    """Die Felder, die der Erzeuger nutzt (used_fields). Farben sind kein
    Zahlenfeld und stehen extra (:func:`nutzt_farben`)."""
    e = katalog.nach_schluessel(erzeuger)
    if e is None or erzeuger == "schwarz":
        return [_DECKKRAFT]
    if erzeuger == "vollfarbe":
        return [_DECKKRAFT, _HELL]
    if e.art == "medien":
        return [_DECKKRAFT, _HELL,
                Feld("medien_tempo", "Video-Tempo", 0.25, 4.0, 1.0, 0.25,
                     tipp="Abspieltempo des Videos (Echtzeit = 1).")]
    if e.art == "matrix":
        return [_DECKKRAFT, _HELL, _TEMPO,
                Feld("schritte_je_beat", "Schritte je Beat", 0.25, 8.0, 1.0, 0.25,
                     tipp="Wie viele Matrix-Schritte auf einen Beat fallen."),
                Feld("matrix_spalten", "Raster (Spalten)", 8, 64, 32, 1,
                     tipp="Grobheit des LED-Looks.", beat=False)]
    return [_DECKKRAFT, _HELL, _TEMPO]


def nutzt_farben(erzeuger: str) -> bool:
    e = katalog.nach_schluessel(erzeuger)
    return e is not None and e.art != "medien" and erzeuger != "schwarz"


def nutzt_medium(erzeuger: str) -> bool:
    e = katalog.nach_schluessel(erzeuger)
    return e is not None and e.art == "medien"


def feld(erzeuger: str, name: str) -> Feld | None:
    return next((f for f in felder(erzeuger) if f.name == name), None)


def _block(ebene: Ebene, block_i: int | None):
    """VJ-9: gewaehlter Block (Index) bzw. der erste."""
    if not ebene.bloecke:
        return None
    if block_i is not None and 0 <= block_i < len(ebene.bloecke):
        return ebene.bloecke[block_i]
    return ebene.bloecke[0]


def _ziel_bloecke(ebene: Ebene, block_i: int | None) -> list:
    """VJ-9: nur der gewaehlte Block, ohne Wahl alle Bloecke der Ebene."""
    if block_i is not None and 0 <= block_i < len(ebene.bloecke):
        return [ebene.bloecke[block_i]]
    return list(ebene.bloecke)


def wert_lesen(ebene: Ebene, name: str, block_i: int | None = None) -> float:
    """Grundwert eines Felds der Ebene (ohne Modulation); VJ-9: aus dem
    Block ``block_i`` (ohne: dem ersten)."""
    blk = _block(ebene, block_i)
    f = feld(blk.erzeuger if blk else "schwarz", name)
    if name == "deckkraft":
        return float(ebene.deckkraft)
    std = f.std if f is not None else 0.0
    if blk is None:
        return std
    v = blk.param.get(name, std)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else std


def wert_setzen(ebene: Ebene, name: str, wert: float,
                block_i: int | None = None) -> None:
    """Grundwert setzen (auf den Bereich des Felds begrenzt). Deckkraft an
    der Ebene, alles andere als Parameter ALLER Bloecke der Ebene — VJ-9:
    mit ``block_i`` nur dieses Blocks."""
    blk = _block(ebene, block_i)
    f = feld(blk.erzeuger if blk else "schwarz", name)
    w = float(wert)
    if f is not None:
        w = max(f.von, min(f.bis, w))
    if name == "deckkraft":
        ebene.deckkraft = w
        return
    for b in _ziel_bloecke(ebene, block_i):
        b.param[name] = int(round(w)) if name == "matrix_spalten" else w
        # „+ Beat“ faehrt zwischen Feld-Minimum und GRUNDWERT (``bis``, siehe
        # :func:`beat_setzen`). Den Grundwert spaeter aendern muss den
        # Modulator mitnehmen — sonst wirkt das Feld bei Tiefe 1 gar nicht.
        if name != "tempo":
            for m in b.modulatoren:
                if m.param == name:
                    m.bis = b.param[name]


def beat_lesen(ebene: Ebene, name: str, block_i: int | None = None) -> Modulator | None:
    """Der „+ Beat“-Modulator dieses Felds (gewaehlter/erster Block) oder None."""
    blk = _block(ebene, block_i)
    if blk is None:
        return None
    return next((m for m in blk.modulatoren if m.param == name), None)


def beat_setzen(ebene: Ebene, name: str, form: str | None = "puls",
                rate: float = 1.0, tiefe: float = 1.0,
                block_i: int | None = None) -> None:
    """„+ Beat“: Modulator auf Feld ``name`` (an jedem Block der Ebene)
    anlegen/aendern; ``form=None`` entfernt ihn. Der Modulator faehrt den
    Wert im Zyklus von ``rate`` Beats zwischen Feld-Minimum und Grundwert
    (Tiefe 1 = ganz). VJ-9: mit ``block_i`` nur an diesem Block."""
    for b in _ziel_bloecke(ebene, block_i):
        b.modulatoren = [m for m in b.modulatoren if m.param != name]
        if form is None:
            continue
        f = feld(b.erzeuger, name)
        von = f.von if f is not None else 0.0
        bis = (wert_lesen(ebene, name, ebene.bloecke.index(b))
               if name != "deckkraft" else 1.0)
        if name == "tempo":
            von, bis = 0.5, 2.0
        b.modulatoren.append(Modulator(
            param=name, quelle=form if form in QUELLEN else "puls",
            teiler=max(TEILER_MIN, min(TEILER_MAX, float(rate))),
            tiefe=max(0.0, min(1.0, float(tiefe))), von=von, bis=bis))


# ── Paletten (nur Farbton — Helligkeit regelt der Dimmer) ──────────────────

PALETTEN: tuple[tuple[str, tuple], ...] = (
    ("Neon", ((255, 0, 200), (0, 220, 255), (255, 255, 255))),
    ("Feuer", ((255, 40, 0), (255, 160, 0), (255, 255, 120))),
    ("Ozean", ((0, 60, 255), (0, 220, 200), (180, 255, 255))),
    ("Wald", ((0, 180, 60), (160, 255, 0), (255, 255, 200))),
    ("Sonnenuntergang", ((255, 80, 0), (255, 0, 120), (120, 0, 255))),
    ("Eis", ((255, 255, 255), (120, 200, 255), (0, 90, 255))),
    ("Rot-Weiss", ((255, 0, 0), (255, 255, 255))),
    ("Regenbogen", ((255, 0, 0), (255, 200, 0), (0, 255, 0), (0, 120, 255),
                    (200, 0, 255))),
)


def _pal(name: str) -> list:
    return [list(c) for c in dict(PALETTEN)[name]]


# ── Vorlagen ───────────────────────────────────────────────────────────────

@dataclass
class Vorlage:
    schluessel: str
    name: str
    daten: ClipDaten
    eingebaut: bool = True
    art: str = ""
    beschreibung: str = ""
    datei: str = ""            # nur bei „Meine“

    def __post_init__(self):
        if not self.art:
            self.art = art_von_clip(self.daten)

    def kopie(self) -> ClipDaten:
        """Arbeitskopie (traegt ``vorlage_herkunft``)."""
        d = self.daten.kopie()
        d.rest["vorlage_herkunft"] = ("eingebaut:" if self.eingebaut else "meine:") \
            + self.schluessel
        return d


def _ebene(nr: int, erzeuger: str, *, modus: str = "normal", deck: float = 1.0,
           palette: str = "Neon", param: dict | None = None, mods=(),
           laenge: float = 16.0) -> Ebene:
    p = {"farben": _pal(palette)} if nutzt_farben(erzeuger) else {}
    p.update(param or {})
    return Ebene(id=nr, name=f"Ebene {nr}", mischmodus=modus, deckkraft=deck,
                 bloecke=[Block(id=1, start_beat=0.0, laenge_beats=laenge,
                                erzeuger=erzeuger, param=p,
                                modulatoren=[Modulator(**m) for m in mods])])


def _clip(*ebenen: Ebene, laenge: float = 16.0, spur: str = "clip",
          trigger: str = "normal") -> ClipDaten:
    return ClipDaten(laenge_beats=laenge, spur=spur, trigger=trigger,
                     ebenen=list(ebenen))


def _puls(param: str, teiler: float = 1.0, tiefe: float = 0.6, von=0.0, bis=1.0):
    return {"param": param, "quelle": "puls", "teiler": teiler, "tiefe": tiefe,
            "von": von, "bis": bis}


def _sinus(param: str, teiler: float = 4.0, tiefe: float = 0.5, von=0.0, bis=1.0):
    return {"param": param, "quelle": "sinus", "teiler": teiler, "tiefe": tiefe,
            "von": von, "bis": bis}


def _eingebaut() -> tuple[Vorlage, ...]:
    v = []

    def neu(sch, name, daten, text=""):
        v.append(Vorlage(sch, name, daten, True, beschreibung=text))

    neu("neon_tunnel", "Neon-Tunnel",
        _clip(_ebene(1, "tunnel", palette="Neon", mods=[_puls("helligkeit", 1, 0.4)])),
        "Ein Ring je Beat, Helligkeit pumpt auf dem Schlag.")
    neu("tunnel_ringe", "Tunnel + Ringe",
        _clip(_ebene(1, "tunnel", palette="Rot-Weiss", param={"tempo": 0.5}),
              _ebene(2, "ringe", modus="addieren", palette="Eis", deck=0.8)),
        "Langsamer Tunnel, darueber pulsierende Ringe (Addieren).")
    neu("bass_ringe", "Bass-Ringe",
        _clip(_ebene(1, "ringe", palette="Feuer", mods=[_puls("helligkeit", 1, 0.5)])),
        "Je Beat ein Ring aus der Mitte.")
    neu("ringe_regenbogen", "Ringe Regenbogen",
        _clip(_ebene(1, "ringe", palette="Regenbogen", param={"tempo": 2.0})),
        "Doppelt so schnelle Ringe durch den Regenbogen.")
    neu("funkenregen", "Funkenregen",
        _clip(_ebene(1, "partikel", palette="Feuer")),
        "Funken fliegen nach aussen und blitzen auf dem Schlag.")
    neu("sterne_verlauf", "Sterne über Verlauf",
        _clip(_ebene(1, "verlauf", palette="Ozean", mods=[_sinus("helligkeit", 8, 0.5)]),
              _ebene(2, "partikel", modus="bildschirm", palette="Eis")),
        "Ruhiger Ozean-Verlauf, darueber helle Sterne.")
    neu("sonnenuntergang", "Sonnenuntergang",
        _clip(_ebene(1, "verlauf", palette="Sonnenuntergang",
                     mods=[_sinus("helligkeit", 4, 0.4)])),
        "Weicher Verlauf, atmet ueber einen Takt.")
    neu("ozean_welle", "Ozean-Welle",
        _clip(_ebene(1, "verlauf", palette="Ozean", param={"tempo": 2.0}),
              _ebene(2, "matrix_wave", modus="addieren", deck=0.5, palette="Eis")),
        "Verlauf mit einer Matrix-Welle darueber.")
    neu("spektrum", "Spektrum-Balken",
        _clip(_ebene(1, "spektrum", palette="Neon")),
        "Echte Baender mit Musik, sonst im Takt.")
    neu("spektrum_tunnel", "Spektrum über Tunnel",
        _clip(_ebene(1, "tunnel", palette="Ozean", deck=0.7),
              _ebene(2, "spektrum", modus="addieren", palette="Feuer")),
        "Tunnel als Hintergrund, Spektrum darueber.")
    neu("plasma", "Plasma",
        _clip(_ebene(1, "matrix_plasma", palette="Neon",
                     param={"schritte_je_beat": 2.0},
                     mods=[_puls("helligkeit", 2, 0.3)])),
        "Matrix-Plasma, pumpt alle zwei Beats.")
    neu("feuer", "Feuer",
        _clip(_ebene(1, "matrix_feuer", palette="Feuer")),
        "Grobes LED-Feuer.")
    neu("radar", "Radar",
        _clip(_ebene(1, "matrix_radar", palette="Wald",
                     param={"schritte_je_beat": 0.5})),
        "Radarstrahl, eine Runde je Takt.")
    neu("schachbrett", "Schachbrett im Takt",
        _clip(_ebene(1, "matrix_schachbrett", palette="Rot-Weiss",
                     mods=[_puls("helligkeit", 1, 0.7)])),
        "Schachbrett springt auf jedem Beat.")
    neu("regen", "Regen",
        _clip(_ebene(1, "matrix_regen", palette="Ozean")),
        "Fallende Tropfen.")
    neu("medium", "Bild/Video",
        _clip(_ebene(1, "medien", param={"medien": "", "einpassen": "fill",
                                          # VJ-6: importiertes Video im Takt
                                          "zeitmodus": "strecken", "zeit_beats": 16},
                     mods=[_puls("helligkeit", 1, 0.3)])),
        "Ein Video (importiert, im Takt gestreckt) oder Bild — im Editor waehlen.")
    return tuple(v)


EINGEBAUT: tuple[Vorlage, ...] = _eingebaut()


def eingebaut(schluessel: str) -> Vorlage | None:
    return next((v for v in EINGEBAUT if v.schluessel == schluessel), None)


# ── „Meine“ (benutzerweit) ─────────────────────────────────────────────────

#: Tests koennen den Ordner umlenken (Wegwerf-Ordner).
ordner_vorgabe: str | None = None


def meine_ordner() -> str:
    if ordner_vorgabe:
        return ordner_vorgabe
    from src.core.paths import app_data_dir
    return os.path.join(app_data_dir(), ORDNER_NAME)


def _dateiname(name: str) -> str:
    # Umlaute bleiben (``\w`` ist Unicode): „Größe“ und „Gr_e“ sind zwei Dateien.
    s = re.sub(r"[^\w-]+", "_", name.strip())[:40].strip("_") or "vorlage"
    return s


def _freier_pfad(o: str, sch: str, name: str) -> tuple[str, str]:
    """Datei fuer ``name``: dieselbe, wenn sie schon diesen Namen traegt
    (gleicher Name ueberschreibt), sonst ``sch``, ``sch_2`` … — ein ANDERER
    Name, der auf denselben Dateinamen faellt, ueberschreibt nie still."""
    for n in range(1, 1000):
        kand = sch if n == 1 else f"{sch}_{n}"
        pfad = os.path.join(o, kand + ".json")
        if not os.path.exists(pfad):
            return kand, pfad
        try:
            with open(pfad, encoding="utf-8") as fh:
                roh = json.load(fh)
            if isinstance(roh, dict) and roh.get("name") == name:
                return kand, pfad
        except (OSError, ValueError):
            continue
    raise OSError(f"Kein freier Dateiname fuer „{name}“.")


def meine(ordner: str | None = None) -> list[Vorlage]:
    """Alle eigenen Vorlagen (kaputte Dateien werden uebersprungen)."""
    o = ordner or meine_ordner()
    out = []
    try:
        namen = sorted(n for n in os.listdir(o) if n.endswith(".json"))
    except OSError:
        return []
    for n in namen:
        pfad = os.path.join(o, n)
        try:
            with open(pfad, encoding="utf-8") as fh:
                roh = json.load(fh)
            if not isinstance(roh, dict):
                continue
            out.append(Vorlage(n[:-5], str(roh.get("name") or n[:-5])[:80],
                               ClipDaten.aus_dict(roh.get("clip")), False,
                               beschreibung=str(roh.get("beschreibung") or "")[:200],
                               datei=pfad))
        except (OSError, ValueError) as e:
            from src.core.diagnose_log import melde_still
            melde_still("vj.vorlagen", e)
    return out


def meine_speichern(name: str, daten: ClipDaten, beschreibung: str = "",
                    ordner: str | None = None) -> Vorlage:
    """Als eigene Vorlage ablegen (gleicher Name ueberschreibt)."""
    o = ordner or meine_ordner()
    os.makedirs(o, exist_ok=True)
    sch, pfad = _freier_pfad(o, _dateiname(name), name)
    d = daten.kopie()
    d.rest.pop("vorlage_herkunft", None)
    tmp = pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"name": name, "beschreibung": beschreibung, "clip": d.als_dict()},
                  fh, ensure_ascii=False, indent=1)
    os.replace(tmp, pfad)
    return Vorlage(sch, name, d, False, beschreibung=beschreibung, datei=pfad)


def meine_loeschen(vorlage: Vorlage) -> bool:
    if vorlage.eingebaut or not vorlage.datei:
        return False
    try:
        os.remove(vorlage.datei)
        return True
    except OSError:
        return False


def alle(filter_art: str = "alle", ordner: str | None = None) -> list[Vorlage]:
    """Galerie-Inhalt fuer einen Filter."""
    if filter_art == "meine":
        return meine(ordner)
    liste = list(EINGEBAUT) + meine(ordner)
    if filter_art in ("", "alle"):
        return liste
    return [v for v in liste if v.art == filter_art]


# ── Stapeln ────────────────────────────────────────────────────────────────

def stapeln(daten: ClipDaten, oben: ClipDaten, modus: str = "addieren") -> bool:
    """Unterste Ebene von ``oben`` als weitere Ebene auf ``daten`` legen.
    False, wenn schon :data:`MAX_EBENEN` Ebenen da sind."""
    if len(daten.ebenen) >= MAX_EBENEN or not oben.ebenen:
        return False
    neu = Ebene.aus_dict(oben.ebenen[0].als_dict())
    neu.id = max((e.id for e in daten.ebenen), default=0) + 1
    neu.name = f"Ebene {len(daten.ebenen) + 1}"
    neu.mischmodus = modus if modus in MISCHMODI else "addieren"
    neu.gesperrt_remix = False
    for b in neu.bloecke:                   # auf die Clip-Laenge ziehen
        b.start_beat, b.laenge_beats = 0.0, daten.laenge_beats
    daten.ebenen.append(neu)
    return True


# ── Remix ──────────────────────────────────────────────────────────────────

def remix(daten: ClipDaten, saat: int | None = None) -> int:
    """Nicht gesperrte Ebenen neu wuerfeln (Palette, Tempo, Mischmodus,
    Beat-Formen). Gibt die Zahl der geaenderten Ebenen zurueck. Gesperrte
    Ebenen werden nicht angefasst."""
    rng = random.Random(saat)
    n = 0
    for i, e in enumerate(daten.ebenen):
        if e.gesperrt_remix:
            continue
        n += 1
        if i > 0:
            e.mischmodus = rng.choice(("addieren", "bildschirm", "normal"))
            e.deckkraft = rng.choice((0.6, 0.8, 1.0))
        pal = rng.choice(PALETTEN)[1]
        for b in e.bloecke:
            if nutzt_farben(b.erzeuger):
                b.param["farben"] = [list(c) for c in pal]
            if feld(b.erzeuger, "tempo") is not None:
                b.param["tempo"] = rng.choice((0.5, 1.0, 1.0, 2.0))
            for m in b.modulatoren:
                m.quelle = rng.choice(BEAT_FORMEN[:5])
                m.teiler = rng.choice((0.5, 1.0, 2.0, 4.0))
            if not b.modulatoren and feld(b.erzeuger, "helligkeit") is not None \
                    and rng.random() < 0.5:
                b.modulatoren.append(Modulator(param="helligkeit", quelle="puls",
                                               teiler=1.0, tiefe=0.4))
    return n


# ── Makros (Dial-Range) ────────────────────────────────────────────────────

#: Makros je Clip (Endkonzept: Energie, Farbe/Deckkraft, Tiefe, Helligkeit).
MAKRO_ANZAHL = 4
#: Ziel-Parameter fuer die Tiefe aller Beat-Modulatoren einer Ebene.
MOD_TIEFE = "beat_tiefe"


@dataclass
class Makro:
    """Ein Regler, der mehrere Parameter zugleich faehrt (Dial-Range):
    ``ziele`` = ``[{ebene_id, param, von, bis}]``, ``wert`` 0..1."""
    name: str
    wert: float
    ziele: list

    def als_dict(self) -> dict:
        return {"name": self.name, "wert": self.wert,
                "ziele": [dict(z) for z in self.ziele]}


def _ziel_lesen(daten: ClipDaten, z: dict) -> float | None:
    e = next((x for x in daten.ebenen if x.id == z.get("ebene_id")), None)
    if e is None:
        return None
    if z.get("param") == MOD_TIEFE:
        mods = [m for b in e.bloecke[:1] for m in b.modulatoren]
        return mods[0].tiefe if mods else None
    return wert_lesen(e, str(z.get("param")))


def _anteil(daten: ClipDaten, ziele: list) -> float:
    """Stellung = Mittel der lesbaren Ziele (0..1)."""
    werte = []
    for z in ziele:
        w = _ziel_lesen(daten, z)
        try:
            von, bis = float(z.get("von", 0.0)), float(z.get("bis", 1.0))
        except (TypeError, ValueError):
            continue
        if w is not None and bis != von:
            werte.append(max(0.0, min(1.0, (w - von) / (bis - von))))
    return sum(werte) / len(werte) if werte else 0.5


def standard_makros(daten: ClipDaten) -> list[Makro]:
    """Vier Makros passend zum Clip: Energie (Tempo aller Ebenen),
    Beat-Tiefe (alle Modulatoren), Deckkraft der obersten Ebene, Helligkeit
    (alle Ebenen). Farbe zieht dabei nie den Dimmer: kein Makro fasst
    Farbe und Helligkeit zusammen."""
    tempo, tiefe, hell = [], [], []
    for e in daten.ebenen:
        erz = e.bloecke[0].erzeuger if e.bloecke else "schwarz"
        if feld(erz, "tempo") is not None:
            tempo.append({"ebene_id": e.id, "param": "tempo", "von": 0.5, "bis": 2.0})
        if feld(erz, "helligkeit") is not None:
            hell.append({"ebene_id": e.id, "param": "helligkeit", "von": 0.2, "bis": 1.0})
        tiefe.append({"ebene_id": e.id, "param": MOD_TIEFE, "von": 0.0, "bis": 1.0})
    oben = daten.ebenen[-1].id if daten.ebenen else 1
    deck = [{"ebene_id": oben, "param": "deckkraft", "von": 0.0, "bis": 1.0}]
    out = []
    for name, ziele in (("Energie", tempo), ("Beat-Tiefe", tiefe),
                        ("Deckkraft oben", deck), ("Helligkeit", hell)):
        out.append(Makro(name, _anteil(daten, ziele), ziele))
    return out


def makros(daten: ClipDaten) -> list[Makro]:
    """Gespeicherte Makros des Clips (``rest['makros']``) oder die
    Standard-Makros. Kaputte Eintraege fallen auf den Standard."""
    roh = daten.rest.get("makros")
    std = standard_makros(daten)
    if not isinstance(roh, list):
        return std
    out = []
    for i in range(MAKRO_ANZAHL):
        m = roh[i] if i < len(roh) and isinstance(roh[i], dict) else None
        if m is None or not isinstance(m.get("ziele"), list):
            out.append(std[i])
            continue
        ziele = [z for z in m["ziele"] if isinstance(z, dict)]
        # Stellung aus dem Clip ablesen (Remix/Felder koennen sie verschoben
        # haben), nicht blind den gemerkten Wert nehmen.
        out.append(Makro(str(m.get("name") or std[i].name)[:40],
                         _anteil(daten, ziele), ziele))
    return out


def makro_setzen(daten: ClipDaten, i: int, wert: float) -> None:
    """Makro ``i`` auf ``wert`` (0..1): alle Ziele zugleich auf
    ``von + wert·(bis−von)``. Die Makros stehen danach im Clip."""
    liste = makros(daten)
    if not 0 <= i < len(liste):
        return
    w = max(0.0, min(1.0, float(wert)))
    m = liste[i]
    m.wert = w
    for z in m.ziele:
        e = next((x for x in daten.ebenen if x.id == z.get("ebene_id")), None)
        if e is None:
            continue
        try:
            von, bis = float(z.get("von", 0.0)), float(z.get("bis", 1.0))
        except (TypeError, ValueError):
            continue
        ziel = von + w * (bis - von)
        if z.get("param") == MOD_TIEFE:
            for b in e.bloecke:
                for mod in b.modulatoren:
                    mod.tiefe = max(0.0, min(1.0, ziel))
        else:
            wert_setzen(e, str(z.get("param")), ziel)
    daten.rest["makros"] = [x.als_dict() for x in liste]


# ── Kosten ─────────────────────────────────────────────────────────────────

#: Geschaetzte ms je Bild bei 1920x1080 (numpy, ein Kern; gerundet).
_KOSTEN_MS = {"schwarz": 0.5, "vollfarbe": 2.0, "verlauf": 8.0, "tunnel": 14.0,
              "ringe": 8.0, "partikel": 18.0, "spektrum": 12.0, "medien": 10.0}
_KOSTEN_MATRIX = 9.0
_KOSTEN_MISCHEN = 7.0      # je Ebene mit Mischmodus/Deckkraft
_KOSTEN_HELL = 4.0         # Helligkeit < 1 bzw. moduliert
#: Bild-Budget bei 25 Bildern/s.
BUDGET_MS = 40.0


@dataclass
class Kosten:
    ms: float
    stufe: str            # leicht | mittel | schwer
    text: str


def kosten(daten: ClipDaten, breite: int = 1920, hoehe: int = 1080) -> Kosten:
    """Geschaetzte Renderzeit je Bild (schlechtester Zeitpunkt: alle Ebenen)."""
    faktor = max(1, int(breite)) * max(1, int(hoehe)) / (1920 * 1080)
    ms = 0.0
    for i, e in enumerate(daten.sichtbare_ebenen()):
        teuer = 0.0
        for b in e.bloecke:
            k = katalog.nach_schluessel(b.erzeuger)
            basis = (_KOSTEN_MATRIX if k is not None and k.art == "matrix"
                     else _KOSTEN_MS.get(b.erzeuger, 10.0))
            if any(m.param == "helligkeit" for m in b.modulatoren) \
                    or float(b.param.get("helligkeit", 1.0) or 0) < 1.0:
                basis += _KOSTEN_HELL
            teuer = max(teuer, basis)
        if i > 0 or e.mischmodus != "normal" or e.deckkraft < 1.0:
            teuer += _KOSTEN_MISCHEN
        ms += teuer
    ms *= faktor
    stufe = "leicht" if ms < BUDGET_MS * 0.4 else ("mittel" if ms < BUDGET_MS * 0.8
                                                    else "schwer")
    return Kosten(round(ms, 1), stufe,
                  f"≈ {ms:.0f} ms je Bild (Full-HD, geschätzt) — {stufe}")


def kopie(d: dict) -> dict:
    return copy.deepcopy(d)


__all__ = ["ARTEN", "EINGEBAUT", "Feld", "Kosten", "Vorlage", "alle", "art_von_clip",
           "beat_lesen", "beat_setzen", "felder", "kosten", "meine", "meine_loeschen",
           "meine_speichern", "remix", "stapeln", "wert_lesen", "wert_setzen"]
_ = field
