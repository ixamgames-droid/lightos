"""Matrix Engine — LED-Grid Effekte wie in QLC+.

Seit dem Programmer-Umbau ist eine Matrix eine **echte Funktion**
(`Function`-Subklasse, `FunctionType.RGBMatrix`). Dadurch:
  - wird sie im zentralen Renderer (`AppState._render_frame` →
    `FunctionManager.tick`) tatsaechlich ins DMX geschrieben (write()),
  - erscheint sie in der Bibliothek und ist auf VC-Buttons/Fader + MIDI legbar,
  - wird sie ueber den normalen `functions`-Block der Show gespeichert.

Der Matrix-Style (RGB/RGBW/Dimmer/Shutter) ist eine Kanalmaske: je Style
werden NUR die passenden Kanaele geschrieben, alle anderen bleiben unangetastet
(damit sich mehrere Matrix-Effekte ueberlagern ohne sich zu ueberschreiben).

Das Fixture-Grid sind einfach die fids der gewaehlten Geraete (1×N), siehe
`RgbMatrixView` (follow_selection).
"""
from __future__ import annotations
import math
import random
from enum import Enum
from typing import TYPE_CHECKING

from . import show_zeit  # ENG-33: Vorschau-Zeit = Show-Zeit
from .farbkorrektur import korrigieren_schnell
from .function import Function, FunctionType
from .function import gibt_ueber_dmx_aus as _gibt_ueber_dmx_aus
from .patch_index import PatchListe

if TYPE_CHECKING:
    from src.core.dmx.universe import Universe
    from src.core.database.models import PatchedFixture


class MatrixStyle(str, Enum):
    RGB     = "RGB"
    RGBW    = "RGBW"
    DIMMER  = "Dimmer"
    SHUTTER = "Shutter"


# ENG-37/ENG-38: Stile, in denen der Haken „Modify-Effekt" wirkt. Dimmer und
# Farbe sind MENGEN (lassen sich addieren/abziehen/abdunkeln); eine
# Shutter-Stellung ist keine. EINE Liste — Engine und Editor fragen sie beide.
_MODIFY_STILE = frozenset({MatrixStyle.DIMMER, MatrixStyle.RGB, MatrixStyle.RGBW})
# ENG-40: „keine Kanalwahl" — EIN Objekt statt einer neuen leeren Menge je Frame.
_KEINE_KANALWAHL: frozenset = frozenset()


class RgbAlgorithm(str, Enum):
    PLAIN      = "Plain"
    # ── Konsolidierte Grundalgorithmen (Phase 3) ──────────────────────────────
    # Richtungs-/Bewegungs-Varianten sind jetzt PARAMETER (axis / movement /
    # origin / blend), nicht mehr eigene Algorithmen. Alte Shows werden ueber
    # _LEGACY_ALGO_MAP transparent migriert (siehe apply_dict).
    CHASE      = "Chase"      # Lauflicht: axis H/V/Diag · movement normal/bounce/center_out/outside_in · Schweif (ex-Komet) · color_cycle (ex-Multicolor)
    WIPE       = "Wipe"       # Wisch: axis · movement · edge_fade
    WAVE       = "Wave"       # Welle: origin links/rechts/oben/unten/center/radial (ex-Welle H / Diagonal-Welle / Ripple)
    GRADIENT   = "Gradient"   # Farbverlauf ueber die Color-Sequence: axis · blend smooth/steps (ex-Gradient H/V / Color Scroll)
    RAINBOW    = "Rainbow"    # Phase 4: + movement/spread/saturation/value
    FILL       = "Fill"       # Phase 4: zeitlicher Aufbau ueber fill_speed/loop_mode, Richtung, Kante
    RANDOM     = "Random"     # Phase 4: vereinheitlicht — mode dimmer/color/strobe/flash/sparkle/pulse, nur echte Fixtures (ex-Sparkle)
    COLORFADE  = "Color Fade" # Phase 4: Multi-Color-Crossfade ueber die Color-Sequence (deaktivierte Farben werden uebersprungen)
    STROBE     = "Strobe"     # ganzes Feld an/aus (Tempo = Speed)
    CHECKER    = "Schachbrett" # benachbarte Zellen abwechselnd Farbe A/B (rot-blau / rot-aus), optional pro Beat tauschen
    # ── Texturen / Einzel-Looks (bewusst eigenstaendig, nicht verschmolzen) ────
    RADAR      = "Radar"
    SPIRAL     = "Spirale"
    SINEPLASMA = "Sine Plasma"
    PINWHEEL   = "Windrad"               # rotierende Segmente c1/c2
    BREATHE    = "Atmen (Puls)"          # ganzes Feld pulsiert in c1 (Sinus)
    FIRE       = "Feuer"                 # flackernder Flammen-Look c1→c2
    RAIN       = "Regen"                 # fallende Tropfen je Spalte
    # FM-81: Bild/GIF als Quelle — Pixel kommen aus einer vorberechneten
    # Bildfolge (matrix_media), nicht aus einer Formel.
    MEDIA      = "Bild/Video"


# Migration: alte (Varianten-)Algorithmus-Namen -> (neuer Grundalgorithmus, params).
# Wird in apply_dict angewandt, BEVOR der Enum-Wert gebildet wird, damit alte
# Shows mit entfernten Algorithmen weiter laden (Rueckwaertskompatibilitaet #18).
_LEGACY_ALGO_MAP: dict[str, tuple[str, dict]] = {
    "Chase Horizontal":    ("Chase", {"axis": "H", "movement": "normal"}),
    "Chase Vertical":      ("Chase", {"axis": "V", "movement": "normal"}),
    "Chase Diagonal":      ("Chase", {"axis": "Diag", "movement": "normal"}),
    "Bounce H":            ("Chase", {"axis": "H", "movement": "bounce"}),
    "Bounce V":            ("Chase", {"axis": "V", "movement": "bounce"}),
    "Center→Außen":        ("Chase", {"movement": "center_out"}),
    "Außen→Center":        ("Chase", {"movement": "outside_in"}),
    "Komet Horizontal":    ("Chase", {"axis": "H", "movement": "normal", "fade": 0.3, "runner_width": 1}),
    "Chase Multicolor":    ("Chase", {"axis": "H", "movement": "normal", "runner_count": 1, "color_cycle": True}),
    "Wipe Horizontal":     ("Wipe", {"axis": "H"}),
    "Wipe Vertical":       ("Wipe", {"axis": "V"}),
    "Welle Horizontal":    ("Wave", {"origin": "left"}),
    "Diagonal Welle":      ("Wave", {"origin": "diag"}),
    "Ripple (Ringe)":      ("Wave", {"origin": "radial"}),
    "Gradient Horizontal": ("Gradient", {"axis": "H", "blend": "smooth"}),
    "Gradient Vertikal":   ("Gradient", {"axis": "V", "blend": "smooth"}),
    "Color Scroll":        ("Gradient", {"axis": "H", "blend": "steps"}),
    # Phase 4: Sparkle ist jetzt ein Random-Modus (kein eigener Algorithmus mehr).
    "Sparkle":             ("Random", {"mode": "sparkle"}),
}


# Farbe = (R, G, B) als int 0-255
Color = tuple[int, int, int]


def lerp_color(a: Color, b: Color, t: float) -> Color:
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


def hsv_to_rgb(h: float, s: float, v: float) -> Color:
    """h 0-360, s 0-1, v 0-1"""
    h = h % 360
    c = v * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = v - c
    if h < 60:   r, g, b = c, x, 0
    elif h < 120: r, g, b = x, c, 0
    elif h < 180: r, g, b = 0, c, x
    elif h < 240: r, g, b = 0, x, c
    elif h < 300: r, g, b = x, 0, c
    else:         r, g, b = c, 0, x
    return int((r+m)*255), int((g+m)*255), int((b+m)*255)


def _find_fixture(patch_cache, fid):
    if type(patch_cache) is PatchListe:         # ENG-30: nachschlagen
        return patch_cache.finde(fid)
    for fx in patch_cache or ():
        if getattr(fx, "fid", None) == fid:
            return fx
    return None


def _axis_coord(col: int, row: int, cols: int, rows: int, axis: str) -> tuple[int, int]:
    """Position und Laenge entlang der gewaehlten Bewegungsachse — gemeinsame
    Logik fuer Chase/Wipe/Gradient, damit Richtung nicht je Algorithmus dupliziert
    wird. H=(col,cols), V=(row,rows), Diag=(col+row, cols+rows-1)."""
    if axis == "V":
        return row, max(1, rows)
    if axis in ("Diag", "diag", "Diagonal", "diagonal"):
        return col + row, max(1, cols + rows - 1)
    return col, max(1, cols)  # H (Default)


def _scale(rgb: Color, b: float) -> Color:
    """Skaliert eine Farbe mit Helligkeit b (0..1, geklemmt)."""
    if b <= 0.0:
        return (0, 0, 0)
    if b > 1.0:
        b = 1.0
    return (int(rgb[0] * b), int(rgb[1] * b), int(rgb[2] * b))


def _parse_cell(value) -> tuple:
    """Zerlegt einen positions_json-Zellwert in ``(fid, head|None)`` — rueckwaerts-
    kompatibel (FM-16). Ein reiner Zahlwert (``5`` oder ``"5"``) = GANZES Fixture
    -> ``(5, None)``; ``"5:2"`` = KOPF 2 des Fixtures 5 -> ``(5, 2)`` (Pro-Kopf-
    Matrix). Alt-Shows/-Gruppen (nur fids) laden damit unveraendert.

    Delegiert an die kanonische ``group_cells.parse_group_cell`` (EINE Parse-Quelle
    fuer Matrix-Engine UND alle Gruppen-fid-Resolver, FM16E-HEADCOUNT)."""
    from src.core.group_cells import parse_group_cell
    return parse_group_cell(value)


def _zellen_indizes(positions: dict, cols: int, rows: int):
    """``(index, zellwert)`` je gueltigem Rasterschluessel — EINE Stelle, die
    ``"col,row"`` liest und den Bereich prueft.

    ★ FM-41: herausgezogen, BEVOR die zweite Ableitung daneben entstand.
    ``grids_from_positions`` und ``weiss_grid_from_positions`` beantworten
    verschiedene Fragen ueber DASSELBE Raster; die Schluessel-Lesung ist keine
    davon. Nebeneinander kopiert waeren es acht Zeilen, die byte-genau
    synchron bleiben muessen — laufen sie auseinander, verschiebt sich die
    eine Achse gegen die andere und niemand sieht es.
    """
    for key, value in (positions or {}).items():
        try:
            c_str, r_str = str(key).split(",")
            c, r = int(c_str), int(r_str)
        except Exception:
            continue
        if not (0 <= c < cols and 0 <= r < rows):
            continue
        yield r * cols + c, value


def grids_from_positions(positions: dict, cols: int, rows: int) -> tuple:
    """Baut PARALLEL die dichte ``fixture_grid``-Liste (fids) UND die
    ``head_grid``-Liste (Kopf-Index je Zelle, ``None`` = ganzes Fixture) aus einem
    ``{"col,row": fid|"fid:head"}``-Dict (FixtureGroup.positions_json). Beide
    Laenge cols*rows, None-Luecken bleiben. Out-of-range-Schluessel ignoriert."""
    fid_grid: list = [None] * (cols * rows)
    head_grid: list = [None] * (cols * rows)
    for idx, value in _zellen_indizes(positions, cols, rows):
        fid, head = _parse_cell(value)
        if fid is None:
            continue
        fid_grid[idx] = fid
        head_grid[idx] = head
    return fid_grid, head_grid


def weiss_grid_from_positions(positions: dict, cols: int, rows: int) -> list:
    """FM-41: ``(fid, segment_index)`` je WEISS-Zelle, sonst ``None``.
    Laenge ``cols*rows``, parallel zu :func:`grids_from_positions`.

    ★★ **Warum eine eigene Liste und nicht ein drittes Element im Tupel.**
    Gemessen entpacken fuenf Zeilen in vier Dateien genau zwei Werte aus
    ``grids_from_positions`` (Produktion: ``rgb_matrix_view``; dazu vier
    Testzeilen); ein 3-Tupel waere ein harter ``ValueError`` fuer eine
    Signaturaenderung, die keinen einzigen Aufrufer besser macht.

    ★★★ **Und warum die Achse NICHT in den Kopf-Slot darf** — alle drei
    denkbaren Traeger degradieren gemessen FALSCH statt leer:

    * ``head_grid = 3`` plus Achsenliste daneben: drei Konsumenten lesen
      ``head_grid`` ohne Achsenkenntnis und faerben **RGB-Zone 4**
      (``matrix_pattern.cell_channel_values``, ``rgb_matrix_view._head_at``,
      ``head_counts``).
    * ``head_grid = None``: dieselben lesen „ganzes Geraet" — gemessen **145
      Kanaele** statt nichts.
    * Achse als String im Kopf-Slot (``"w3"``): ``channels_for_head`` wirft
      ``TypeError``, den ``function_manager`` schluckt — der Tick bricht
      **mitten in der Zellschleife** ab, die gueltigen Zellen dahinter
      rendern NIE, und zwar jedes Frame aufs Neue.

    Deshalb bleibt die Weiss-Zelle in ``fixture_grid`` eine **Luecke**
    (``is_gap`` = True, gemessen 0 geschriebene Kanaele). Jeder Konsument, der
    diese Liste hier nicht kennt, erzeugt damit **nichts** statt etwas
    Falschem — dieselbe Eigenschaft, die ``parse_group_cell`` bewusst hat.
    """
    from src.core.group_cells import ACHSE_WEISS, parse_zelle
    out: list = [None] * (cols * rows)
    for idx, value in _zellen_indizes(positions, cols, rows):
        fid, achse, index = parse_zelle(value)
        if fid is None or achse != ACHSE_WEISS or index is None:
            continue
        out[idx] = (int(fid), int(index))
    return out


def grid_from_positions(positions: dict, cols: int, rows: int) -> list:
    """Rueckwaertskompatible Fassade: nur die fixture_grid-Liste (fids). Neue
    Aufrufer, die Pro-Kopf-Matrizen unterstuetzen, nutzen ``grids_from_positions``
    (fids + head_grid)."""
    return grids_from_positions(positions, cols, rows)[0]


def is_gap(fixture_grid: list, idx: int) -> bool:
    """True, wenn die Matrix-Zelle ``idx`` eine bewusste Luecke ist
    (raeumlich vorhanden, aber kein echtes Fixture → kein Output, keine Farbe).

    Klar getrennt von „Zelle existiert raeumlich": die Zelle bleibt Teil der
    Matrixstruktur, bekommt aber nie Farbe/Dimmer/Strobe (Vorschau zeichnet sie
    sichtbar leer). Ein **leeres** fixture_grid (noch keine Geraete-Zuweisung)
    gilt als luecken-frei → die geraeteunabhaengige Demo-/Such-Vorschau zeigt
    weiterhin alle Zellen."""
    if not fixture_grid:
        return False
    if idx < 0 or idx >= len(fixture_grid):
        return True
    return fixture_grid[idx] is None


def _zahl(wert, ersatz: float) -> float:
    """Endliche Zahl aus einem Parameter (Show-Datei, VC, MIDI) oder ``ersatz``."""
    try:
        z = float(wert)
    except (TypeError, ValueError):
        return ersatz
    return z if math.isfinite(z) else ersatz


def _clamp8(v) -> int:
    try:
        return max(0, min(255, int(round(float(v)))))
    except (TypeError, ValueError):
        return 0


class ColorSequence:
    """Geordnete, live-editierbare Farbliste — das kanonische Farbmodell der
    Matrix (Anforderung #12).

    Jeder Eintrag ist ``[(r,g,b), enabled]``. Deaktivierte Farben werden von
    Fade-/Sequence-Effekten **uebersprungen**, bleiben aber erhalten (Live-
    Toggle). ``active_index`` = aktuell ausgewaehlte Farbe (fuer next/prev/
    selected-Aktionen der virtuellen Konsole).

    Rueckwaertskompatibilitaet: ``RgbMatrixInstance.color1/2/3`` sind Properties,
    die auf die ersten drei Eintraege zeigen — alter Code/alte Shows mit nur
    drei festen Farben funktionieren unveraendert weiter.
    """
    __slots__ = ("entries", "active_index")

    def __init__(self, colors=None):
        self.entries: list[list] = []
        for c in (colors or []):
            self.add(c)
        self.active_index = 0

    # ── Editieren ──────────────────────────────────────────────────────────
    def add(self, rgb, enabled: bool = True, index: int | None = None) -> int:
        entry = [(_clamp8(rgb[0]), _clamp8(rgb[1]), _clamp8(rgb[2])), bool(enabled)]
        if index is None or index >= len(self.entries):
            self.entries.append(entry)
        else:
            self.entries.insert(max(0, index), entry)
        return len(self.entries) - 1

    def remove(self, index: int):
        if 0 <= index < len(self.entries):
            self.entries.pop(index)
            if self.active_index >= len(self.entries):
                self.active_index = max(0, len(self.entries) - 1)

    def toggle(self, index: int):
        if 0 <= index < len(self.entries):
            self.entries[index][1] = not self.entries[index][1]

    def set_enabled(self, index: int, on: bool):
        if 0 <= index < len(self.entries):
            self.entries[index][1] = bool(on)

    def set_color(self, index: int, rgb):
        if 0 <= index < len(self.entries):
            self.entries[index][0] = (_clamp8(rgb[0]), _clamp8(rgb[1]), _clamp8(rgb[2]))

    def move(self, src: int, dst: int):
        if 0 <= src < len(self.entries) and 0 <= dst < len(self.entries):
            e = self.entries.pop(src)
            self.entries.insert(dst, e)

    # ── Lesen ──────────────────────────────────────────────────────────────
    def color_at(self, index: int, default: Color = (0, 0, 0)) -> Color:
        """Farbe an Position ``index``. Out-of-range faellt graceful auf die
        letzte vorhandene Farbe zurueck (damit color2/color3 nie crashen)."""
        if 0 <= index < len(self.entries):
            return self.entries[index][0]
        if self.entries:
            return self.entries[-1][0] if index >= 0 else self.entries[0][0]
        return default

    def enabled_colors(self) -> list[Color]:
        """Nur aktive Farben (fuer Fade/Sequence). Garantiert mind. 1 Eintrag."""
        out = [rgb for rgb, on in self.entries if on]
        if out:
            return out
        if self.entries:
            return [self.entries[0][0]]
        return [(0, 0, 0)]

    def all_colors(self) -> list[Color]:
        return [rgb for rgb, _on in self.entries]

    def selected(self, default: Color = (0, 0, 0)) -> Color:
        return self.color_at(self.active_index, default)

    def next(self) -> int:
        if self.entries:
            self.active_index = (self.active_index + 1) % len(self.entries)
        return self.active_index

    def prev(self) -> int:
        if self.entries:
            self.active_index = (self.active_index - 1) % len(self.entries)
        return self.active_index

    def __len__(self) -> int:
        return len(self.entries)

    def __iter__(self):
        """Iteriert ueber ALLE Eintraege und liefert deren ``(r,g,b)``-Tupel
        (konsistent mit ``len()``, das ebenfalls alle Eintraege zaehlt). So gilt
        ``list(seq) == seq.all_colors()`` und ``len(list(seq)) == len(seq)``."""
        return iter(rgb for rgb, _on in self.entries)

    def __getitem__(self, index: int) -> Color:
        """``(r,g,b)``-Tupel an ``index`` mit normaler Listen-Index-Semantik
        (negative Indizes erlaubt, Out-of-range wirft ``IndexError`` — anders als
        das graceful ``color_at()``, damit Iteration/Slicing korrekt terminiert)."""
        return self.entries[index][0]

    # ── Persistenz ───────────────────────────────────────────────────────────
    def to_list(self) -> list:
        return [{"rgb": list(rgb), "on": bool(on)} for rgb, on in self.entries]

    @classmethod
    def from_list(cls, data) -> "ColorSequence":
        seq = cls()
        for item in data or []:
            try:
                if isinstance(item, dict):
                    seq.add(tuple(item.get("rgb", (0, 0, 0))), item.get("on", True))
                else:
                    seq.add(tuple(item), True)
            except Exception:
                continue
        return seq


class DimmerSequence:
    """Geordnete, live-editierbare Dimmerwert-Liste — das Pendant zu
    :class:`ColorSequence` fuer den Dimmer-Style (ENG-08).

    Jeder Eintrag ist ``[level, enabled]`` mit ``level`` 0..255. Deaktivierte
    Stufen werden von der Sequenz **uebersprungen**, bleiben aber erhalten
    (Live-Toggle). ``active_index`` = aktuell ausgewaehlte Stufe (fuer
    next/prev/selected). So kann ein Dimmer-Chase pro Runde durch beliebig
    viele *explizite* Helligkeitswerte schalten (z. B. 255, 50, 100) — genau
    wie die Farbauswahl bei einer Color-Matrix, nur mit Dimmerwerten.
    """
    __slots__ = ("entries", "active_index")

    def __init__(self, levels=None):
        self.entries: list[list] = []
        for v in (levels or []):
            self.add(v)
        self.active_index = 0

    # ── Editieren ──────────────────────────────────────────────────────────
    def add(self, level, enabled: bool = True, index: int | None = None) -> int:
        entry = [_clamp8(level), bool(enabled)]
        if index is None or index >= len(self.entries):
            self.entries.append(entry)
        else:
            self.entries.insert(max(0, index), entry)
        return len(self.entries) - 1

    def remove(self, index: int):
        if 0 <= index < len(self.entries):
            self.entries.pop(index)
            if self.active_index >= len(self.entries):
                self.active_index = max(0, len(self.entries) - 1)

    def toggle(self, index: int):
        if 0 <= index < len(self.entries):
            self.entries[index][1] = not self.entries[index][1]

    def set_enabled(self, index: int, on: bool):
        if 0 <= index < len(self.entries):
            self.entries[index][1] = bool(on)

    def set_level(self, index: int, level):
        if 0 <= index < len(self.entries):
            self.entries[index][0] = _clamp8(level)

    def move(self, src: int, dst: int):
        if 0 <= src < len(self.entries) and 0 <= dst < len(self.entries):
            e = self.entries.pop(src)
            self.entries.insert(dst, e)

    # ── Lesen ──────────────────────────────────────────────────────────────
    def level_at(self, index: int, default: int = 0) -> int:
        """Stufe an Position ``index``. Out-of-range faellt graceful auf die
        letzte vorhandene Stufe zurueck."""
        if 0 <= index < len(self.entries):
            return self.entries[index][0]
        if self.entries:
            return self.entries[-1][0] if index >= 0 else self.entries[0][0]
        return default

    def enabled_levels(self) -> list[int]:
        """Nur aktive Stufen (fuer die Runden-Sequenz). Garantiert mind. 1."""
        out = [v for v, on in self.entries if on]
        if out:
            return out
        if self.entries:
            return [self.entries[0][0]]
        return [255]

    def all_levels(self) -> list[int]:
        return [v for v, _on in self.entries]

    def selected(self, default: int = 255) -> int:
        return self.level_at(self.active_index, default)

    def next(self) -> int:
        if self.entries:
            self.active_index = (self.active_index + 1) % len(self.entries)
        return self.active_index

    def prev(self) -> int:
        if self.entries:
            self.active_index = (self.active_index - 1) % len(self.entries)
        return self.active_index

    def __len__(self) -> int:
        return len(self.entries)

    # ── Persistenz ───────────────────────────────────────────────────────────
    def to_list(self) -> list:
        return [{"level": int(v), "on": bool(on)} for v, on in self.entries]

    @classmethod
    def from_list(cls, data) -> "DimmerSequence":
        seq = cls()
        for item in data or []:
            try:
                if isinstance(item, dict):
                    seq.add(item.get("level", 0), item.get("on", True))
                else:
                    seq.add(item, True)
            except Exception:
                continue
        return seq


class RgbMatrixInstance(Function):
    """RGB-Matrix als echte Funktion.

    Das ``fixture_grid`` (row-major Liste von fids oder None, Laenge = cols*rows)
    bestimmt, welche Geraete welche „Pixel" sind — so wird der Matrix-Style direkt
    auf eine Strahler-Gruppe angewandt (1×N). Eintraege koennen ``None`` sein =
    Luecke: raeumlich vorhanden (von _render gefaerbt), aber kein Fixture wird
    angesteuert. Animationsrate = ``matrix_speed`` (Schritte/s, bewusst getrennt
    vom generischen ``Function.speed``-Master, der auf [0.1,4.0] geklemmt wird).
    ``intensity`` (Function-Master) skaliert die Ausgabe und kann so an einen
    VC-Fader gebunden werden.
    """

    function_type = FunctionType.RGBMatrix
    tempo_sync_default = True

    def __init__(self, name: str = "RGB Matrix", fid: int | None = None, *,
                 cols: int = 8, rows: int = 4,
                 fixture_grid: list[int] | None = None,
                 head_grid: list[int] | None = None,
                 weiss_grid: list | None = None,
                 algorithm: RgbAlgorithm = RgbAlgorithm.CHASE,
                 color1: Color = (255, 0, 0),
                 color2: Color = (0, 0, 255),
                 color3: Color = (0, 255, 0),
                 speed: float = 1.0,
                 direction: str = "forward",
                 drive_intensity: bool = False):
        super().__init__(name, fid)
        self.cols = cols
        self.rows = rows
        # None-Eintraege = Luecken (raeumlich vorhanden, kein Fixture)
        self.fixture_grid: list[int | None] = list(fixture_grid or [])
        # FM-16: paralleler Kopf-Index je Zelle (None = ganzes Fixture, wie bisher;
        # int = NUR dieser Kopf des Multi-Head-Fixtures wird gefaerbt). Leer/kuerzer
        # als fixture_grid -> die fehlenden Zellen gelten als „ganzes Fixture"
        # (Alt-Shows byte-identisch). Siehe write() + channels_for_head.
        self.head_grid: list[int | None] = list(head_grid or [])
        # FM-41: parallel zu fixture_grid — (fid, segment_index) je Weiss-Zelle,
        # sonst None. Leer = keine Weiss-Zelle (die SCHMALERE Richtung, s.
        # `apply_dict`). Die zugehoerigen fixture_grid-Eintraege sind bewusst
        # None, damit jeder Konsument ohne Achsenkenntnis eine Luecke sieht.
        self.weiss_grid: list = list(weiss_grid or [])
        # Gruppen-Bindung (nur fuer die Programmer-Listen-Filterung): Name der
        # Fixture-Gruppe, fuer die dieser Matrix-Effekt erstellt wurde. Bewusst per
        # NAME (nicht DB-id), weil Gruppen beim Show-Save/Load per Name neu angelegt
        # werden und ihre id sich dabei aendern kann. None = ungebunden (erscheint
        # in jeder Gruppe). Beeinflusst NICHT das Rendering/DMX — nur, unter welcher
        # Gruppe der Effekt im Programmer aufgelistet wird.
        self.source_group: str | None = None
        self.algorithm = algorithm
        # Kanonisches Farbmodell: eine live-editierbare ColorSequence. color1/2/3
        # sind Properties darauf (Rueckwaertskompatibilitaet, siehe unten).
        self.colors = ColorSequence([color1, color2, color3])
        # Schritte pro Sekunde (Animationsrate). Getrennt vom Function.speed-Master.
        self.matrix_speed = float(speed)
        self.direction = direction
        # Treibt die Matrix auch den Dimmer-/Intensitaets-Kanal („Fader") auf voll?
        # True  = selbststaendig (Farbe wird sofort sichtbar).
        # False = NUR Farbe; Helligkeit bleibt frei fuer eine separate Dimmer-Ebene
        #         (Fader/Dimmer-Effekt) -> Matrix als reine Farb-Ebene kombinierbar.
        # HINWEIS: Default ist False fuer neue Matrizen (reine Farb-Ebene);
        # from_dict laedt True fuer Alt-Shows (Rueckwaertskompatibilitaet R1).
        self.drive_intensity = bool(drive_intensity)
        # Style-Felder (Phase 3)
        self.style: MatrixStyle = MatrixStyle.RGB
        # Legacy/No-op: RGBW-Weiss wird in write() aus rgbw_split abgeleitet; Feld nur
        # fuer Back-compat-Serialisierung, nicht in der UI/VC exponiert.
        self.white_amount: int = 100       # 0–100 %, RGBW-Weissanteil (Legacy)
        self.intensity_min: int = 0        # Dimmer-Style Untergrenze (ohne dimmer_cycle)
        self.intensity_max: int = 255      # Dimmer-Style Obergrenze (ohne dimmer_cycle)
        # ENG-08: explizite Dimmerwert-Sequenz fuer den Dimmer-Chase. Aktiv nur,
        # wenn params["dimmer_cycle"] True ist (sonst greift intensity_min/max).
        # Pendant zur ColorSequence: pro Runde die naechste explizite Stufe.
        self.dimmer_levels = DimmerSequence([255, 128, 64])
        self.shutter_min: int = 0          # Shutter-Style Untergrenze
        self.shutter_max: int = 255        # Shutter-Style Obergrenze
        # ENG-42: Haken „dunkle Lampen durchlassen" (nur Stil Dimmer). Gesetzt
        # schreibt der Effekt nur Lampen, deren Dimmerwert ueber 0 liegt; die
        # dunklen schreibt er gar nicht — sie gehoeren dann dem, was darunter
        # liegt (anderer Effekt, Cue, Snap, Grundhelligkeit). Gespeichert wird
        # der Schluessel nur bei gesetztem Haken (Alt-Shows byte-gleich).
        self.dunkle_durchlassen: bool = False
        # Phase 4: unbeschraenkte Phase (kein % max(cols,rows) mehr)
        self._step: float = 0.0
        self._last_tick: float = 0.0
        # Phase 4: Algorithmus-Parameter-Dict
        self.params: dict = {}
        # FM-81: letzte Meldung der Medien-Ebene (fehlende Datei usw.), fuer den Editor.
        self.medien_meldung: str = ""
        # Phase 6: Preset-Schnappschuss fuer Live-Overrides. Live-Aenderungen der
        # virtuellen Konsole muten die laufenden Felder; clear_live_override()
        # stellt diesen Schnappschuss wieder her (gespeicherte Werte), ohne dass
        # die VC etwas dauerhaft zerstoert. Wird bei from_dict/Save gesetzt.
        self._preset: dict | None = None
        # Phase 6: Freeze/Pause — friert die Animation ein (Phase laeuft nicht weiter),
        # Ausgabe bleibt aber bestehen. Per VC-Button (do_action "toggle_freeze").
        self._frozen: bool = False
        # DEMO-04: zuletzt gesehene Bus-Position (Stall-Erkennung in _advance_step).
        # None = noch keine; ein nicht-vorrueckender Bus (bpm>0, gleiche Position) loest
        # Free-Run statt Einfrieren aus.
        self._last_bus_pos: float | None = None

    def _on_start(self):
        self._step = 0.0
        self._last_bus_pos = None
        self._last_tick = show_zeit.jetzt()
        # WP-Tempo: bei Bus-Sync ankern. „Taktgleich" (align_on_start, Default) klinkt
        # den Effekt auf das gemeinsame Beat-Raster seines Bus ein (note_groove_start
        # legt bei frischer Groove den Downbeat auf jetzt); bewusst frei (False) ankert
        # auf die eigene aktuelle Bus-Position. bus_for_effect erzeugt feste Buses A-D
        # bei Bedarf, damit eine gespeicherte/zugewiesene A-D-Bindung sofort greift.
        bus_id = getattr(self, "tempo_bus_id", "") or ""
        if bus_id:
            try:
                from src.core.engine.tempo_bus import get_tempo_bus_manager
                bus = get_tempo_bus_manager().bus_for_effect(bus_id)
                if bus is not None:
                    if getattr(self, "align_on_start", True):
                        bus.note_groove_start(self)
                        self._beat_anchor = bus.take_anchor()
                    else:
                        self._beat_anchor = bus.position()
            except Exception:
                pass

    def sync_phase(self):
        """Setzt die Animations-Phase zurueck (Speed-Dial-Sync, SPD-03). Mehrere
        Effekte lassen sich so auf einen gemeinsamen Startpunkt angleichen.

        Bus-synchron (``tempo_bus_id`` gesetzt): re-ankert auf die aktuelle Bus-Position
        (``_beat_anchor = bus.position``), sodass ``local_beats`` wieder bei 0 startet —
        so beginnen alle Effekte derselben ``sync_group`` GEMEINSAM. ``_step`` wird
        in beiden Faellen auf 0 gesetzt (gemeinsamer Animations-Startpunkt)."""
        bus_id = getattr(self, "tempo_bus_id", "") or ""
        if bus_id:
            try:
                from src.core.engine.tempo_bus import get_tempo_bus_manager
                bus = get_tempo_bus_manager().bus_for_effect(bus_id)
                if bus is not None:
                    self._beat_anchor = bus.take_anchor()
                    self._last_tick = show_zeit.jetzt()
                    self._step = 0.0
                    # ENG-10: Stall-Cache loeschen. Hatte die Matrix vorher gegen
                    # einen STEHENDEN Bus gerendert, gilt ``_last_bus_pos == pos``;
                    # ohne Reset wuerde der DEMO-04-Stall-Check (``dt>0`` + ``pos==last``)
                    # im naechsten Frame die Bus-Sync ueberspringen und free-runnen
                    # -> der gerade gesetzte Anker/Phasen-Offset (Sync-Aktion) wuerde
                    # ignoriert, bis der Bus vorrueckt.
                    self._last_bus_pos = None
                    return
            except Exception:
                pass
        self._step = 0.0
        self._last_tick = show_zeit.jetzt()

    # ── Farb-Kompatibilitaet: color1/2/3 zeigen auf die ColorSequence ──────────
    # So funktioniert aller bestehender Code (View, Show-Builder, Tests, _render),
    # waehrend die Sequence das kanonische, beliebig lange Farbmodell ist.
    @property
    def color1(self) -> Color:
        return self.colors.color_at(0, (255, 0, 0))

    @color1.setter
    def color1(self, rgb):
        self._set_seq_color(0, rgb)

    @property
    def color2(self) -> Color:
        return self.colors.color_at(1, (0, 0, 255))

    @color2.setter
    def color2(self, rgb):
        self._set_seq_color(1, rgb)

    @property
    def color3(self) -> Color:
        return self.colors.color_at(2, (0, 255, 0))

    @color3.setter
    def color3(self, rgb):
        self._set_seq_color(2, rgb)

    def _set_seq_color(self, i: int, rgb):
        """Setzt die i-te Sequence-Farbe; legt fehlende Eintraege bei Bedarf an."""
        while len(self.colors) <= i:
            self.colors.add((0, 0, 0))
        self.colors.set_color(i, rgb)

    # ── Style-Hilfsmethoden ───────────────────────────────────────────────────

    def _pixel_brightness(self, rgb: Color) -> float:
        """Helligkeit eines Pixels als 0.0..1.0 (max-Kanal)."""
        return max(rgb) / 255.0

    def _scalar_level(self, rgb: Color, lo: int, hi: int) -> int:
        """Mappt die Pixel-Helligkeit in [lo, hi] und gibt einen int-Wert 0..255 zurueck."""
        L = self._pixel_brightness(rgb)
        return max(0, min(255, int(round(lo + (hi - lo) * L))))

    def _dimmer_output(self, rgb: Color) -> int:
        """Dimmer-Kanalwert fuer ein gerendertes Pixel (ENG-08).

        Bei aktivem ``dimmer_cycle`` (nur CHASE) liefert ``_render`` bereits
        explizite Grau-Stufen ``(lvl, lvl, lvl)`` aus der ``DimmerSequence`` —
        dann den Wert *direkt* durchreichen: die programmierten Stufen SIND die
        Ausgabe, ``intensity_min``/``intensity_max`` werden bewusst ignoriert
        (sonst wuerde der gewuenschte Wert verschoben). Sonst das bisherige
        Verhalten: Pixel-Helligkeit linear in ``[intensity_min, intensity_max]``.
        """
        if self.algorithm == RgbAlgorithm.CHASE and self.params.get("dimmer_cycle"):
            return max(0, min(255, int(round(self._pixel_brightness(rgb) * 255))))
        return self._scalar_level(rgb, self.intensity_min, self.intensity_max)

    def preview_pixels(self) -> list[Color]:
        """Style-aware Pixelliste fuer die Vorschau (ruft intern _generate()).

        RGB/RGBW: unveraendert — die echten Farben.
        DIMMER:   Grau-Pixel entsprechend der Dimmer-Skalierung.
        SHUTTER:  Grau-Pixel entsprechend der Shutter-Skalierung.
        """
        grid = self._generate()
        if self.style in (MatrixStyle.RGB, MatrixStyle.RGBW):
            return grid
        if self.style == MatrixStyle.DIMMER:
            result = []
            for rgb in grid:
                v = self._dimmer_output(rgb)
                result.append((v, v, v))
            return result
        if self.style == MatrixStyle.SHUTTER:
            result = []
            for rgb in grid:
                v = self._scalar_level(rgb, self.shutter_min, self.shutter_max)
                result.append((v, v, v))
            return result
        return grid

    def tick(self) -> dict[int, dict[str, int]]:
        """Nur fuer die Vorschau (zeitbasiert via Show-Zeit, ENG-33). Treibt _step voran
        und liefert {fid: {color_r/g/b}}. Der echte Output laeuft ueber write().

        Achtung: liefert IMMER rohe color_r/g/b — die Style-Kanalmaske (write()
        schreibt bei DIMMER/SHUTTER intensity/shutter statt Farbe) wird hier NICHT
        beruecksichtigt. Wer style-aware Pixel braucht, nutzt preview_pixels()
        (style-gemappte Graustufen)."""
        if not self._running or not self.fixture_grid:
            return {}
        now = show_zeit.jetzt()
        dt = now - self._last_tick
        self._last_tick = now
        # WP-Tempo: self._step bus-synchron oder frei fortschreiben (Vorschau).
        self._advance_step(dt)

        grid = self._generate()
        result = {}
        for idx, fid in enumerate(self.fixture_grid):
            if fid is None:
                continue  # Luecke: kein Vorschau-Eintrag
            if idx >= len(grid):
                break
            r, g, b = grid[idx]
            result[fid] = {"color_r": r, "color_g": g, "color_b": b}
        return result

    def _advance_step(self, dt: float) -> None:
        """Schreibt ``self._step`` fort.

        Bus-synchron (``tempo_bus_id`` gesetzt UND Bus laeuft, bpm>0):
            ``self._step = (bus.position - _beat_anchor) * tempo_multiplier + phase_offset``
        — Einheit Beats (1 Schritt = 1 Beat). So koppeln zwei Matrizen auf demselben
        Bus exakt (z. B. Farbe ×1, Dimmer ×2 phasengleich), unabhaengig von Frame-Jitter
        und Startzeitpunkt, weil beide aus derselben Bus-Position + demselben Anker ableiten.
        Sonst Free-Run wie bisher: ``matrix_speed × Function.speed × dt`` (byte-identisch).
        ``_frozen`` haelt die Animation in beiden Modi an.

        DEMO-04: Ein gekoppelter Bus mit ``bpm>0``, dessen **Position nicht vorrueckt**
        (keine laufende ``advance_frame``-Schleife — Vorschau-/Probe-/Validierungs-Render,
        pausierte Bus-Uhr), friert NICHT mehr ein: er faellt auf Free-Run zurueck, statt
        dunkel zu erstarren (bei Dimmer-Style = Black-out). Erkannt am Positions-Delta
        seit dem letzten Frame; bei Bus-Wiederanlauf snappt der naechste Frame zurueck auf
        Bus-Sync. Live (Render-Thread tickt ``advance_frame`` jeden Frame) bleibt
        byte-identisch, weil die Position dort immer vorrueckt. Globaler Freeze (F5) haelt
        bewusst weiter an."""
        if self._frozen:
            return
        bus_id = getattr(self, "tempo_bus_id", "") or ""
        if bus_id:
            bus = None
            _tbm = None
            try:
                from src.core.engine.tempo_bus import get_tempo_bus_manager
                _tbm = get_tempo_bus_manager()
                bus = _tbm.get(bus_id)
            except Exception:
                bus = None
            if bus is not None:
                bpm, _bc, _bp, pos = bus.snapshot()
                if bpm > 0:
                    last = getattr(self, "_last_bus_pos", None)
                    self._last_bus_pos = pos
                    # Bus-Sync, wenn der Bus vorrueckt (``pos != last``), beim ersten
                    # Frame (``last is None``) ODER bei einer Null-dt-Re-Evaluation
                    # (``dt <= 0`` — z. B. direkt nach ``sync()`` neu auswerten): dann den
                    # bus-synchronen Wert frisch aus Position + Anker berechnen.
                    if last is None or pos != last or dt <= 0.0:
                        # Echte Bus-Synchronitaet: zwei Matrizen auf demselben Bus koppeln
                        # exakt (z. B. Farbe ×1, Dimmer ×2 phasengleich).
                        mult = getattr(self, "tempo_multiplier", 1.0) or 1.0
                        off = getattr(self, "phase_offset", 0.0) or 0.0
                        anchor = getattr(self, "_beat_anchor", 0.0)
                        # round(...,9) killt die Float-Kante an ganzzahligen Beats: die
                        # Bus-Position landet oft als N-1e-16, und int(N-1e-16)=N-1 → ein
                        # STROBE (on=int(p)%2==0) liefe genau am Beat 1 Frame falsch. 9
                        # Nachkommastellen sind fuers Rendering mehr als genug; betrifft
                        # NUR den bus-synchronen Pfad (Free-Run bleibt byte-identisch).
                        self._step = round((pos - anchor) * mult + off, 9)
                        return
                    # bpm>0, aber Position steht ueber einen echten Zeitschritt (dt>0):
                    # Bus rueckt nicht vor (keine advance_frame-Schleife) → DEMO-04:
                    # nicht einfrieren, frei weiterlaufen. Nur globaler Freeze haelt an.
                    if _tbm is not None and _tbm.is_frozen():
                        return
                else:
                    # bpm 0 (Bus noch nicht gestartet): Free-Run, ausser globalem Freeze.
                    # Anker-Position vergessen, damit der Bus-Wiederanlauf sauber re-synct.
                    self._last_bus_pos = None
                    if _tbm is not None and _tbm.is_frozen():
                        return
            else:
                self._last_bus_pos = None
        # Free-Run (alt-Verhalten, byte-identisch).
        rate = self.matrix_speed * max(0.0, float(self.speed))
        self._step = self._step + rate * dt

    def write(self, universes: dict[int, "Universe"],
              patch_cache: list["PatchedFixture"],
              dt: float,
              function_registry=None):
        """Per-Frame-Output (vom FunctionManager getickt): faerbt die Grid-Fixtures.

        Schreibt color_r/g/b je Pixel und hebt vorhandene Intensitaets-/Dimmer-
        Kanaele der beteiligten Geraete auf voll, damit die Farbe sichtbar wird
        (der Programmer-/Submaster-Dimmer skaliert spaeter im Renderer)."""
        if not self._running or not self.fixture_grid:
            return
        # WP-Tempo: self._step bus-synchron (tempo_bus_id) ODER frei (matrix_speed ×
        # Function.speed × dt, byte-identisch) fortschreiben; Freeze haelt an.
        self._advance_step(dt)
        grid = self._render(self._step)
        # FM-41: die Weiss-/Farbkopf-Zahlen sind Eigenschaften des GERAETS, nicht
        # der Zelle — einmal je Fixture und Frame reicht. Vorher lief die
        # Zaehlung in der Zellschleife, also 48x pro Frame fuer EIN Geraet
        # (gemessen 16 us je Aufruf = 31 ms/s bei 40 fps, nur fuers Zaehlen).
        # Der Merker lebt genau einen Frame; die Kanaele koennen sich zwischen
        # Frames aendern (Patch-Aenderung), zwischen Zellen nicht.
        _achsen_cache: dict[int, bool] = {}
        # ENG-38: Farb-Modify (Haken „Modify-Effekt" im Stil RGB/RGBW). Was hier
        # geschrieben wird, ist dann kein Bild, sondern der BETRAG je Farbkanal
        # (core/engine/modify.py verrechnet ihn spaeter). Drei Dinge gelten:
        #   * der Dimmer wird NIE geschrieben (`drive_intensity` zaehlt nicht) —
        #     Farbe und Dimmer bleiben getrennt, eine dunkle Lampe bleibt dunkel;
        #   * die Farben werden nicht mit der Effekt-Helligkeit skaliert — die
        #     steckt schon in der Staerke, sonst wirkte sie quadratisch;
        #   * ein Farbrad wird nicht angefasst (eine Stellung ist keine Menge).
        # Einmal je Frame bestimmt; ohne Haken ist es ein Attribut-Test.
        farb_modify = self._farb_modify()
        # ENG-40: Kanalwahl („Wirkt auf"). Leer = Vorgabe, dann bleibt alles
        # unten Zeichen fuer Zeichen beim ENG-38-Verhalten. Sonst die Menge der
        # Kanal-Attribute, die dieser Modify-Effekt als EINZIGE schreibt.
        kanalwahl = self._modify_kanalwahl() if farb_modify else _KEINE_KANALWAHL
        # ENG-42: „dunkle Lampen durchlassen" — einmal je Frame bestimmt; ohne
        # Haken bleibt die Zellschleife bis auf diesen einen Wahrheitstest
        # Zeichen fuer Zeichen wie bisher.
        durchlassen = self._dunkle_durchlassen()
        try:
            from src.core.app_state import (get_channels_for_patched,
                                            channels_for_head,
                                            shared_master_channels,
                                            _DIM_INTENSITY_ATTRS)
        except Exception:
            return
        for idx, fid in enumerate(self.fixture_grid):
            if fid is None:
                continue  # Luecke: kein DMX-Schreiben
            if idx >= len(grid):
                break
            r, g, b = grid[idx]
            rgb = (r, g, b)
            # ENG-42: dunkle Lampe (Dimmerwert 0) gar nicht schreiben — dann
            # steht sie in keinem Schreib-Protokoll, besitzt keinen Dimmer und
            # der Effekt darunter (bzw. Snap/Grundhelligkeit) bleibt sichtbar.
            # Schweif-Lampen haben einen Wert ueber 0 und zaehlen als hell.
            if durchlassen and self._dimmer_output(rgb) <= 0:
                continue
            fx = _find_fixture(patch_cache, fid)
            if fx is None:
                continue
            # QA-78: gemessen erreichbar — ein Netzwerk-Laser in der Matrix-
            # Gruppe schrieb ueber seine Platzhalter-Adresse 1 auf CH1-4.
            if not _gibt_ueber_dmx_aus(fx):
                continue
            universe = universes.get(fx.universe)
            if universe is None:
                continue
            chans = get_channels_for_patched(fx)
            # FM-16 Pro-Kopf-Matrix: Traegt diese Zelle einen Kopf-Index (head_grid),
            # faerbt sie NUR die Kanaele DIESES Kopfes (das head-te color_r#h/g#h/b#h/
            # w#h + die geteilten Dimmer/Shutter) statt aller Vorkommen uniform. Ohne
            # head_grid-Eintrag (None / Alt-Show) bleibt es das ganze Fixture
            # (byte-identisch). channels_for_head projiziert {attr: channel} des Kopfes.
            # ENG-37: die Projektion steht in ``_ziel_kanaele`` — dieselbe, mit
            # der die gemischte Vorschau (``zellen_ablesen``) die Zelle abliest.
            target_chans = self._ziel_kanaele(
                chans, idx, channels_for_head, shared_master_channels,
                _DIM_INTENSITY_ATTRS)
            # M1: Per-Effekt-Master (intensity) auf die Farbkanaele anwenden — aber
            # NUR wenn der generische FunctionManager-Merge sie nicht ohnehin
            # skaliert. Der Merge skaliert pro Fixture entweder dessen Dimmer-Kanal
            # (falls vorhanden) ODER – als Fallback – die Farbkanaele. Hat das
            # Fixture also einen eigenen Dimmer, den die Matrix NICHT treibt
            # (drive_intensity False), bleibt der Dimmer unangetastet -> der Merge
            # skaliert nichts -> die Farben muessen hier gedimmt werden. Bei reinen
            # Farb-Fixtures (Fallback skaliert die Farben) oder drive_intensity True
            # (Dimmer-Kanal wird gedimmt) uebernimmt der Merge -> kein Doppel-Dimmen.
            inten = max(0.0, min(1.0, float(self.intensity)))
            has_dimmer = any((c.attribute or "").lower() in ("intensity", "dimmer", "master")
                             for c in chans)
            scale_colors = (has_dimmer and not self.drive_intensity
                            and inten < 0.999 and not farb_modify)
            # Farbrad-Fallback: hat das Fixture KEINE RGB-Kanaele, aber einen
            # Farbrad-Kanal (attribute=="color"), wird der passende Slot gesetzt.
            # Der Slot-Wert wird bewusst NICHT mit intensity skaliert (das wuerde
            # den Slot verschieben → andere Farbe); Helligkeit gehoert auf den
            # Dimmer. Der RGB(W)-Pfad bleibt davon bit-identisch unberuehrt.
            has_rgb = any((c.attribute or "").lower() in ("color_r", "color_g", "color_b")
                          for c in chans)
            # ENG-15: hier importiert, nicht im `not has_rgb`-Zweig — die
            # Kanalmaske unten braucht den Namen fuer JEDES Geraet, auch fuer
            # RGB-Geraete. (Eigener Fehler, von der ersten Messung gefangen:
            # UnboundLocalError am RGBW-PAR.)
            from src.core.color_utils import _WHEEL_ATTRS
            wheel_val: int | None = None
            if not has_rgb and not farb_modify:
                try:
                    # ★★★ ENG-15: der Schluessel ist das ATTRIBUT DES GERAETS,
                    # nicht die Zeichenkette "color" — `color_attrs_for_fixture`
                    # gibt `{getattr(color_ch, "attribute"): wert}` zurueck.
                    # Gemessen tragen ALLE 2171 Farbrad-Modi der echten
                    # Bibliothek das Attribut `color_wheel`; `color` kommt in
                    # 5125 Modi **null**-mal vor. `.get("color")` lieferte damit
                    # immer None, und der Zweig unten war toter Code: ein
                    # Matrix-Effekt hat das Farbrad NIE angefasst.
                    from src.core.color_utils import color_attrs_for_fixture
                    _payload = color_attrs_for_fixture(chans, rgb)
                    wheel_val = next((_payload[k] for k in _WHEEL_ATTRS
                                      if k in _payload), None)
                except Exception:
                    wheel_val = None
            # RGBW: echtes Weiss -> Weissanteil cw=min(r,g,b) auf den W-Kanal, RGB
            # nur der Rest (r-cw, g-cw, b-cw). Pures Weiss laeuft damit rein ueber
            # den weissen Chip (R=G=B=0), nicht zusaetzlich ueber RGB. RGB-Style:
            # r,g,b unveraendert, der W-Kanal wird nie angefasst. Gemeinsame Quelle
            # fuer die Subtraktion: color_utils.rgbw_split (siehe test_color_white_channel).
            #
            # ★★ ENG-25: die Subtraktion gilt NUR, wenn das Weiss zu DIESER Zelle
            # gehoert. Beim ZQ06121 tut es das nicht: 48 RGB-Zonen, aber nur 8
            # eigene Warmweiss-Segmente, die physisch mittig zwischen Reihe 2 und
            # 3 sitzen und je anderthalb Spalten abdecken. Gemessen an einem
            # Vollweiss-Frame lief das so: `rgbw_split` zog den Weissanteil aus
            # ALLEN 48 Zellen heraus, aufnehmen konnten ihn aber nur die Koepfe
            # 0-7 -> **144 von 144 Farbkanaelen auf 0**, es leuchteten allein die
            # acht Mittelsegmente. Ein weisser Chase zeigte statt des Balkens
            # einen Streifen.
            #
            # Die Regel dafuer ist nicht neu, sie stand nur an der anderen
            # Stelle: `matrix_pattern.cell_channel_values` bedient `color_w`
            # ausdruecklich NICHT und begruendet es mit Robins Entscheidung vom
            # 2026-08-05 — „Weiss soll bei Farbeffekten nicht mitlaufen".
            # Derselbe Renderer, zwei Pfade, zwei Antworten. Hier zieht der
            # Matrix-Pfad nach.
            #
            # Massstab ist die AUSRICHTUNG, nicht der Geraetename: deckt sich die
            # Zahl der Weiss-Emitter mit der Zahl der Farbkoepfe (Blinder 5x5:
            # 25 zu 25, oder ein Einzelkopf-RGBW-PAR: 1 zu 1), gehoert das Weiss
            # zum Pixel und der Split bleibt exakt wie bisher. Weichen sie ab,
            # ist das Weiss eine eigene Leiste — und die faehrt ein Dimmer- oder
            # Szenen-Effekt, kein Farbeffekt.
            #
            # ⚠️ NACHTRAG (gefunden von der FM-41-Jury, bevor es jemand am Rig
            # merkte): die erste Fassung schrieb `_n_w == max(_n_c, 1)` und
            # sperrte damit ein Geraet OHNE Farbkoepfe und mit MEHREREN
            # Weiss-Kanaelen aus — Tunable White (warm + kalt). Gemessen: ein
            # solches Geraet schrieb danach **gar nichts** mehr ({}), vorher
            # beide Weiss-Kanaele. Betroffen waren 72 Modi der Bibliothek.
            # Der Fehler war eine zu enge Formulierung derselben Absicht: hat
            # ein Geraet gar keine Farbkoepfe, IST das Weiss sein Emitter-Satz
            # und gehoert damit sehr wohl zur Zelle. Deshalb steht `_n_c == 0`
            # jetzt ausdruecklich da, statt sich auf `max(_n_c, 1)` zu
            # verlassen — das deckte zufaellig nur den Ein-Kanal-Fall ab.
            _weiss_gehoert_zur_zelle = True
            # ENG-40: die Frage stellt sich auch, wenn „Weiss" ausdruecklich
            # angekreuzt ist — unabhaengig vom Stil. Dieselbe Regel: gehoert
            # das Weiss nicht zur Farbzelle (eigene Leiste), faehrt es die
            # Weiss-ZELLE, nicht die Farbzelle.
            if self.style == MatrixStyle.RGBW or "color_w" in kanalwahl:
                _achsen = _achsen_cache.get(fid)
                if _achsen is None:
                    # FM-41: EINE Zaehl-Regel — dieselbe, die der Gruppen-Editor
                    # und der Visualizer fragen. Vorher stand sie hier inline und
                    # damit zum dritten Mal im Baum.
                    #
                    # ★ Bewusst `attr_head_count_for_channels` und NICHT
                    # `color_head_count_for_channels`: letzteres rundet auf 1 auf
                    # („ein Geraet hat immer mindestens einen Farbkopf"), was fuer
                    # die Frage „wie viele Koepfe" richtig ist und fuer die
                    # AUSRICHTUNGSFRAGE falsch waere. Ein Geraet ohne `color_r`
                    # hat 0 Farbkoepfe — und dann IST das Weiss sein Emitter-Satz
                    # (Tunable White). Die allgemeine Zaehlung liefert diese 0
                    # ausdruecklich (FM-27).
                    # ★★★ FM-41: EINE benannte Regel statt der ausgeschriebenen
                    # Bedingung. „Gehoert das Weiss zur Farbzelle" und „gibt es
                    # eine eigene Weiss-Achse" sind DIESELBE Frage, nur einmal
                    # bejaht und einmal verneint — sie zweimal auszuformulieren
                    # waere die Doppelstellen-Klasse, aus der ENG-25 entstand.
                    from src.core.app_state import weiss_ist_eigene_achse_for_channels
                    _achsen = weiss_ist_eigene_achse_for_channels(chans, fx)
                    _achsen_cache[fid] = _achsen
                _weiss_gehoert_zur_zelle = not _achsen
            if self.style == MatrixStyle.RGBW and _weiss_gehoert_zur_zelle:
                from src.core.color_utils import rgbw_split
                cr, cg, cb, cw = rgbw_split(r, g, b)
            else:
                cw = 0
                cr, cg, cb = r, g, b
            # ENG-40: Betrag der Kanalwahl EINMAL je Zelle, nicht je Kanal.
            _kanal_betrag = (max(0, min(255, int(round(
                self._pixel_brightness(rgb) * 255)))) if kanalwahl else 0)
            for ch in target_chans:      # FM-16: ganzes Fixture ODER nur ein Kopf
                attr = (ch.attribute or "").lower()
                # ── Style-Kanalmaske ────────────────────────────────────────
                if self.style in (MatrixStyle.RGB, MatrixStyle.RGBW):
                    if kanalwahl:
                        # ENG-40: NUR die angekreuzten Farbkanaele, je Kanal
                        # die Helligkeit der Zelle (dieselbe Groesse wie im
                        # Dimmer-Stil und auf der Weiss-Achse). Kein Split,
                        # kein Umrechnen: hat das Geraet den Kanal nicht,
                        # entsteht kein Betrag. Dimmer/Farbrad nie.
                        if attr not in kanalwahl or (
                                attr == "color_w"
                                and not _weiss_gehoert_zur_zelle):
                            continue
                        val = _kanal_betrag
                    elif attr == "color_r":
                        val = cr
                    elif attr == "color_g":
                        val = cg
                    elif attr == "color_b":
                        val = cb
                    elif (attr == "color_w" and self.style == MatrixStyle.RGBW
                          and _weiss_gehoert_zur_zelle):
                        val = cw
                    elif attr in _WHEEL_ATTRS and not has_rgb and wheel_val is not None:
                        # Farbrad: Slot setzen, NICHT mit intensity skalieren
                        # (Helligkeit gehoert auf den Dimmer, nicht aufs Farbrad).
                        # ENG-15: `attr in _WHEEL_ATTRS` statt `== "color"` —
                        # dieselbe Namensfrage wie oben, dieselbe Antwort.
                        #
                        # ★ Ein SCHWARZER Pixel waehlt keinen Slot. Schwarz ist
                        # keine Farbe, die auf einem Rad vorkommt — die naechste
                        # ist rechnerisch irgendein bunter Slot (am generischen
                        # Moving Head Spot 16ch gemessen: 71). Der Dimmer ist
                        # dann ohnehin zu, also waere es nur ein Rad, das ohne
                        # sichtbaren Grund fuer nichts dreht: Geraeusch und
                        # Verschleiss. Es behaelt seine Stellung.
                        if self._pixel_brightness(rgb) <= 0.0:
                            continue
                        val = wheel_val
                    elif attr in ("intensity", "dimmer", "master"):
                        if not self.drive_intensity or farb_modify:
                            continue
                        # ★★ ENG-15: Bei einem Geraet OHNE RGB traegt der Dimmer
                        # die Helligkeit — es gibt sonst nichts, was sie tragen
                        # koennte. Der Farbrad-Slot ist eine ORTSANGABE auf dem
                        # Rad, kein Pegel; ein schwarzer Pixel waehlt sonst
                        # weiterhin einen Slot und der Kopf steht auf VOLL.
                        # Gemessen vorher: alle vier Zellen eines Rasters
                        # `[weiss, schwarz, dunkel, weiss]` schrieben CH6 = 255,
                        # die Animation war am Geraet gar nicht zu sehen.
                        #
                        # Fuer RGB-Geraete bleibt es byte-gleich bei 255: dort
                        # tragen die Farbkanaele die Helligkeit, und der Dimmer
                        # soll nur oeffnen (sonst wuerde doppelt gedimmt — die
                        # `scale_colors`-Ueberlegung eine Ebene tiefer).
                        val = (255 if has_rgb
                               else max(0, min(255, int(round(
                                   self._pixel_brightness(rgb) * 255)))))
                    else:
                        continue  # andere Kanaele unangetastet lassen
                    if scale_colors and attr in ("color_r", "color_g", "color_b", "color_w"):
                        val = int(val * inten)
                elif self.style == MatrixStyle.DIMMER:
                    if attr in ("intensity", "dimmer", "master"):
                        val = self._dimmer_output(rgb)
                    else:
                        continue  # Farb-/Shutter-Kanaele unangetastet lassen
                elif self.style == MatrixStyle.SHUTTER:
                    if attr == "shutter":
                        val = self._scalar_level(rgb, self.shutter_min, self.shutter_max)
                    else:
                        continue  # Farb-/Dimmer-Kanaele unangetastet lassen
                else:
                    continue
                # ────────────────────────────────────────────────────────────
                addr = fx.address + ch.channel_number - 1
                if 1 <= addr <= 512:
                    universe.set_channel(addr, max(0, min(255, int(val))))

        # ── FM-41: die WEISS-Achse, eine eigene Schleife ────────────────────
        #
        # ★ Bewusst getrennt von der Schleife oben, nicht als dritter Zweig
        # darin: die Zellschleife oben und der ENG-25-Torwaechter bleiben damit
        # Zeichen fuer Zeichen, wie sie waren — sonst waere diese Scheibe doch
        # eine Verhaltensaenderung fuer alles Bestehende.
        #
        # ★★ Und der Torwaechter gilt hier ausdruecklich NICHT. Er beantwortet
        # „gehoert das Weiss zur FARB-Zelle" (also: darf ein Farbeffekt den
        # Weissanteil aus R/G/B ziehen). Das ist eine ANDERE Frage als „diese
        # Zelle IST ein Weiss-Segment". Die zweite mit der Antwort der ersten
        # zu beantworten waere genau der Fehler, aus dem ENG-25 entstanden ist.
        # ENG-40: ist eine Kanalwahl getroffen und Weiss NICHT dabei, bleibt
        # auch die eigene Weiss-Leiste unberuehrt.
        if kanalwahl and "color_w" not in kanalwahl:
            return
        self._weiss_achse_schreiben(universes, patch_cache, grid, farb_modify)

    def _ziel_kanaele(self, chans, idx, channels_for_head,
                      shared_master_channels, dim_attrs) -> list:
        """Kanaele, die Zelle ``idx`` an ihrem Geraet faerbt (FM-16).

        Traegt die Zelle einen Kopf-Index (``head_grid``), nur die Kanaele
        DIESES Kopfes plus die geteilten Dimmer; sonst das ganze Geraet.
        Die Helfer kommen als Argumente herein (``write`` importiert sie einmal
        je Frame, nicht je Zelle)."""
        _head = self.head_grid[idx] if (self.head_grid and idx < len(self.head_grid)) else None
        if _head is None:
            return chans
        _proj = channels_for_head(chans, _head)
        target_chans = list(_proj.values())
        # FM-17: Hat das Attribut eine Kopf-Karte, gehoert der geteilte
        # Master KEINEM Kopf mehr — die Zelle wuerde ihren eigenen Dimmer
        # hochziehen und bliebe hinter dem gemeinsamen Dimmer (Hydrabeam
        # CH1, default 0) trotzdem dunkel. Darum bei Dimmer-Attributen
        # ausdruecklich mitnehmen.
        for _a in list(_proj):
            if _a in dim_attrs:
                target_chans.extend(shared_master_channels(chans, _a))
        return target_chans

    def zellen_ablesen(self, universes, patch_cache) -> list:
        """ENG-37 (gemischte Vorschau): je Zelle ablesen, was die Lampe in
        ``universes`` zeigt — im Stil Dimmer die Helligkeit als Grau, in den
        Farb-Stilen die Farbe (``color_utils.visual_rgb``: Rot/Gruen/Blau,
        Weiss auf alle drei, Amber/UV additiv — CDX-67). Liest dieselben
        Kanaele, die ``write`` fuer die Zelle schreibt (``_ziel_kanaele``). ``None`` fuer Luecken und Zellen ohne Geraet bzw.
        ohne passenden Kanal. Rechnet nichts — die Verrechnung macht
        ``modify.vorschau_mischen`` mit derselben Regel wie der Renderer."""
        try:
            from src.core.app_state import (get_channels_for_patched,
                                            channels_for_head,
                                            shared_master_channels,
                                            _DIM_INTENSITY_ATTRS)
            from src.core.color_utils import visual_rgb as _visual_rgb
        except Exception:
            return []
        _ANZEIGE_FARB_ATTRS = ("color_r", "color_g", "color_b", "color_w",
                               "color_a", "color_uv")
        n = int(self.cols or 0) * int(self.rows or 0)
        out: list = [None] * n
        grid = list(self.fixture_grid or [])
        for idx in range(min(n, len(grid))):
            fid = grid[idx]
            if is_gap(grid, idx):
                continue
            fx = _find_fixture(patch_cache, fid)
            if fx is None:
                continue
            uni = universes.get(fx.universe)
            if uni is None:
                continue
            roh = uni.get_all()
            werte: dict[str, int] = {}
            for ch in self._ziel_kanaele(get_channels_for_patched(fx), idx,
                                         channels_for_head,
                                         shared_master_channels,
                                         _DIM_INTENSITY_ATTRS):
                attr = (ch.attribute or "").lower()
                addr = fx.address + ch.channel_number - 1
                if attr in werte or not (1 <= addr <= 512):
                    continue
                werte[attr] = roh[addr - 1]
            if self.style == MatrixStyle.DIMMER:
                v = next((werte[a] for a in ("intensity", "dimmer", "master")
                          if a in werte), None)
                if v is not None:
                    out[idx] = (v, v, v)
            elif any(a in werte for a in _ANZEIGE_FARB_ATTRS):
                # CDX-67: Anzeigefarbe nach DERSELBEN Regel wie 3D/2D-Plan
                # (visual_rgb): Weiss auf alle drei, Amber/UV als eigene
                # Emitter additiv — sonst malt ein Modify, der nur Amber
                # oder UV faehrt, die aktive Lampe schwarz.
                out[idx] = _visual_rgb(werte)
        return out

    def _weiss_achse_schreiben(self, universes, patch_cache, grid,
                               farb_modify: bool = False) -> None:
        """Die Weiss-Zellen des Rasters fahren (FM-41).

        Eine Weiss-Zelle adressiert **ein** eigenes Weiss-Segment eines Geraets
        (``color_w`` Nr. n) plus dessen geteilte Kanaele — ``channels_for_axis``
        liefert genau das und verweigert ein Segment, das es nicht gibt (kein
        Phantom-Emitter, dieselbe Grenze wie FM-45).

        **Nur Farb-Stile.** Ein Weiss-Segment hat keinen EIGENEN Dimmer und
        keinen eigenen Shutter — unter ``DIMMER``/``SHUTTER`` wuerden alle
        Weiss-Zellen desselben Geraets auf DENSELBEN geteilten Kanal schreiben
        und einander ueberholen (letzter gewinnt, sichtbar als Flackern). Es
        gibt dort schlicht nichts Pro-Segment zu fahren, also faehrt die Achse
        dort nicht. Das ist dieselbe Zurueckhaltung, mit der DIMMER-Stil die
        Farbkanaele „unangetastet laesst".

        **RGB und RGBW fahren beide.** Diese Unterscheidung betrifft die
        FARB-Zellen (ob deren ``color_w`` aus dem RGBW-Split mitlaeuft) und hat
        mit einem eigenstaendigen Weiss-Segment nichts zu tun.

        Der Wert ist die **Helligkeit** der gerenderten Zelle: ein
        Weiss-Emitter kann nichts anderes darstellen. Dieselbe Groesse, die
        ``_dimmer_output`` fuer den Dimmer-Stil benutzt — EINE Helligkeitsregel
        im Modul, nicht zwei.
        """
        if not self.weiss_grid:
            return
        if self.style not in (MatrixStyle.RGB, MatrixStyle.RGBW):
            return
        try:
            from src.core.app_state import (get_channels_for_patched,
                                            channels_for_axis,
                                            weiss_rueckfall_dimmer,
                                            weiss_ist_eigene_achse_for_channels)
            from src.core.group_cells import ACHSE_WEISS
        except Exception:
            return
        inten = max(0.0, min(1.0, float(self.intensity)))
        # ENG-38: im Farb-Modify treibt die Matrix nie einen Dimmer und skaliert
        # das Weiss nicht selbst (s. write()).
        drive = self.drive_intensity and not farb_modify
        _eigen_cache: dict[int, bool] = {}
        # FM-54: Geraete, deren Dimmer die Farbschleife dieser Matrix treibt.
        _farb_fids = {f for f in (self.fixture_grid or ()) if f is not None}
        for idx, eintrag in enumerate(self.weiss_grid):
            # Dieselbe strenge Form wie in `function_manager.affected_fids`:
            # ein missgeformter Eintrag darf die Schleife nicht abreissen —
            # ein ValueError beim Entpacken kaeme aus write() heraus, und der
            # FunctionManager schluckt ihn: der Tick braeche mitten in der
            # Schleife ab und die gueltigen Zellen dahinter blieben JEDES Frame
            # dunkel. Genau die Falle, wegen der die Achse nicht in den
            # Kopf-Slot durfte.
            if (idx >= len(grid) or not isinstance(eintrag, (tuple, list))
                    or len(eintrag) != 2):
                continue
            fid, segment = eintrag
            fx = _find_fixture(patch_cache, fid)
            if fx is None:
                continue
            # QA-78: gemessen erreichbar — die Weiss-Zelle eines Netzwerk-
            # Lasers schrieb ueber die Platzhalter-Adresse in fremde Kanaele
            # (Segment-Kanal CH6 bei Adresse 1).
            if not _gibt_ueber_dmx_aus(fx):
                continue
            universe = universes.get(fx.universe)
            if universe is None:
                continue
            chans = get_channels_for_patched(fx)
            # ★★★ FM-41 (nachgemessen 05.09.): NUR Geraete, deren Weiss ein
            # eigener Satz IST. Wo das Weiss zur Farbzelle gehoert, adressieren
            # beide Zellen DENSELBEN Kanal — gemessen an einem 4-Kanal-RGBW-PAR
            # schrieb die Farbzelle ueber den Split `color_w = 0` (rot) und die
            # Weiss-Zelle ueberschrieb CH4 mit 255. Und sie gewann IMMER, weil
            # diese Schleife baulich nach der Farbschleife laeuft; der Vorrang
            # liesse sich nicht einmal umdrehen. Ueber die echte Bibliothek:
            # 1564 von 5125 Modi waren so betroffen, 71 haben wirklich eine
            # eigene Achse. Dieselbe Regel wie der ENG-25-Torwaechter oben, nur
            # andersherum gelesen.
            _eigen = _eigen_cache.get(fid)
            if _eigen is None:
                _eigen = weiss_ist_eigene_achse_for_channels(chans, fx)
                _eigen_cache[fid] = _eigen
            if not _eigen:
                continue
            proj = channels_for_axis(chans, ACHSE_WEISS, segment)
            if not proj:
                # Segment gibt es nicht -> nichts fahren. ★ EHRLICHER HINWEIS:
                # diese Zeile ist ein frueher Ausstieg, NICHT die Zusicherung —
                # ein leeres Dict iteriert unten ohnehin nullmal. Der Riegel
                # gegen den Phantom-Emitter sitzt in `channels_for_axis`
                # (FM-45-Grenze: kein Segment -> {} und ausdruecklich NICHT die
                # geteilten Kanaele allein, sonst zoege eine Zelle jenseits der
                # Segmentzahl den Master-Dimmer des ganzen Geraets hoch).
                # Mutationsgemessen: diese Zeile zu entfernen aendert nichts,
                # die Zusicherung dort zu brechen macht 2 Tests rot.
                continue
            hell = max(0, min(255, int(round(
                self._pixel_brightness(grid[idx]) * 255))))
            # ★★ FM-41 (nachgemessen): DERSELBE Vorbehalt wie in der
            # Farbschleife (`scale_colors`, s. dort). Treibt die Matrix den
            # Dimmer selbst, skaliert der FunctionManager-Merge bereits ueber
            # den Dimmer-Kanal — hier nochmal zu multiplizieren dimmt QUADRATISCH.
            # Gemessen am ZQ06121 mit drive_intensity=True: bei Master 0,5 stand
            # die Farbzone bei 255 (der Merge dimmt sie ueber CH1), das
            # Weiss-Segment aber schon bei 127 und wurde danach nochmal halbiert
            # — acht Segmente auf einem Viertel, waehrend die 48 Farbzonen
            # desselben Geraets im selben Frame korrekt auf der Haelfte standen.
            #
            # ★ FM-54: „treibt die Matrix den Dimmer" heisst nicht schon
            # `drive_intensity`. Bei einem Geraet mit ZWEI `intensity`-Kanaelen
            # liefert `channels_for_axis` keinen Dimmer fuer das Weiss-Segment
            # (welcher es dimmt, steht nicht in der Kanalliste) — die Matrix
            # schrieb dann keinen, der Merge skaliert bei Geraeten mit Dimmer
            # nur Dimmer-Adressen, und das Segment blieb bei Master 0,5 auf 255.
            # Gedimmt wird hier also, sobald die Matrix an DIESEM Geraet keinen
            # Dimmer treibt: weder ueber die Projektion noch ueber eigene
            # Farbzellen (die ziehen bei `drive_intensity` die Dimmer auf).
            #
            # ★ FM-46 (Etappe 2): ohne gespeicherte Zuordnung oeffnet die Matrix
            # bei `drive_intensity` ALLE freien Vorkommen des mehrfachen Dimmers
            # gemeinsam (`weiss_rueckfall_dimmer` — keine Auswahl, also kein
            # Raten; Begruendung dort). Dann treibt sie wieder einen Dimmer, und
            # der Merge dimmt ueber ihn wie beim geteilten Master — das Weiss
            # bleibt im Wert voll, sonst waere es doppelt gedimmt.
            _rueckfall = (weiss_rueckfall_dimmer(chans, segment, proj)
                          if drive else [])
            _hat_dimmer = any((c.attribute or "").lower()
                              in ("intensity", "dimmer", "master") for c in chans)
            _treibt_dimmer = drive and (
                fid in _farb_fids
                or bool(_rueckfall)
                or any((a or "").lower() in ("intensity", "dimmer", "master")
                       for a in proj))
            _skalieren = (_hat_dimmer and not _treibt_dimmer and inten < 0.999
                          and not farb_modify)
            for ch in _rueckfall:
                addr = fx.address + ch.channel_number - 1
                if 1 <= addr <= 512:
                    universe.set_channel(addr, 255)
            for attr, ch in proj.items():
                a = (attr or "").lower()
                if a == "color_w":
                    val = int(hell * inten) if _skalieren else hell
                elif a in ("intensity", "dimmer", "master"):
                    # Geteilter Master: nur hochziehen, wenn die Matrix ihn
                    # ohnehin treibt — sonst gehoert er dem Nutzer bzw. dem
                    # Merge, und mehrere Weiss-Zellen wuerden sich um ihn
                    # streiten. (Gleiche Regel wie oben in der Farb-Schleife.)
                    if not drive:
                        continue
                    val = 255
                else:
                    continue             # Shutter u. a. unangetastet
                addr = fx.address + ch.channel_number - 1
                if 1 <= addr <= 512:
                    universe.set_channel(addr, max(0, min(255, int(val))))

    def _render(self, phase: float) -> list[Color]:
        """Reine Rendering-Funktion der Phase (Phase 4).

        Verwendet ``phase`` statt ``self._step`` direkt, damit die Methode
        unabhaengig vom internen Zustand aufrufbar ist (z. B. Stetigkeit-Tests).
        Richtung wird hier angewandt: direction=="reverse" negiert die Phase.
        Python-Modulo liefert korrekte Ergebnisse auch fuer negative Werte.
        """
        cols, rows = self.cols, self.rows
        # MXP-02: Phasen-Versatz (versetzte Effekte).
        phase = phase + float(self.params.get("offset", 0.0))
        # Richtung anwenden: reverse negiert die Phase
        p = -phase if self.direction == "reverse" else phase
        pixels: list[Color] = [(0, 0, 0)] * (cols * rows)
        algo = self.algorithm
        # Kanonische Farben (Sequence) + c1/2/3-Sicht fuer die Textur-Algorithmen.
        enabled = self.colors.enabled_colors()
        c1, c2, c3 = self.color1, self.color2, self.color3

        # ── Konsolidierte Grundalgorithmen → eigene Render-Helfer (Phase 3) ───────
        # Bewegung/Richtung/Ursprung sind Parameter, keine eigenen Algorithmen mehr.
        if algo == RgbAlgorithm.CHASE:
            return self._render_chase(p, cols, rows, enabled)
        if algo == RgbAlgorithm.WIPE:
            return self._render_wipe(p, cols, rows, c1, c2)
        if algo == RgbAlgorithm.WAVE:
            return self._render_wave(p, cols, rows, c1, c2)
        if algo == RgbAlgorithm.GRADIENT:
            return self._render_gradient(p, cols, rows, enabled)
        if algo == RgbAlgorithm.RAINBOW:
            return self._render_rainbow(p, cols, rows)
        if algo == RgbAlgorithm.FILL:
            return self._render_fill(p, cols, rows, enabled)
        if algo == RgbAlgorithm.RANDOM:
            return self._render_random(p, cols, rows, enabled)
        if algo == RgbAlgorithm.COLORFADE:
            return self._render_colorfade(p, cols, rows, enabled)
        if algo == RgbAlgorithm.CHECKER:
            return self._render_checker(p, cols, rows, enabled)
        if algo == RgbAlgorithm.MEDIA:
            return self._render_media(p, cols, rows)

        # ── Texturen / Einzel-Looks: per-Zelle (bewusst eigenstaendig) ────────────
        for row in range(rows):
            for col in range(cols):
                idx = row * cols + col

                if algo == RgbAlgorithm.PLAIN:
                    pixels[idx] = c1

                elif algo == RgbAlgorithm.RADAR:
                    # Phase 4: wrap-sicherer Winkelstrahl (kuerzeste Winkeldistanz mod 2pi)
                    # Kein Sprung an der 360->0-Naht, framerate-unabhaengig, rastergroessen-unabhaengig.
                    cx, cy = (cols - 1) / 2.0, (rows - 1) / 2.0
                    ang = math.atan2(row - cy, col - cx)            # -pi..pi
                    beam = (p * 0.1 * 2 * math.pi) % (2 * math.pi)  # 0..2pi, 0.1 Umdrehung/Schritt
                    signed = ((ang - beam + math.pi) % (2 * math.pi)) - math.pi  # -pi..pi, 0=am Strahl
                    d = abs(signed)
                    beam_width = float(self.params.get("beam_width", 0.15))      # Anteil (0.02..1.0)
                    fade = float(self.params.get("fade", 0.3))                   # Schweif 0..1
                    invert = bool(self.params.get("invert", False))
                    bw = max(0.01, beam_width) * math.pi
                    core = max(0.0, 1.0 - d / bw) if d <= bw else 0.0
                    tail_arc = fade * math.pi
                    tail = 0.0
                    if fade > 0 and -tail_arc <= signed < 0:        # nachlaufender Schweif hinter dem Strahl
                        tail = (1.0 + signed / tail_arc) * 0.6
                    bright = max(core, tail)
                    if invert:
                        bright = 1.0 - bright
                    pixels[idx] = (int(c1[0] * bright), int(c1[1] * bright), int(c1[2] * bright))

                elif algo == RgbAlgorithm.SINEPLASMA:
                    v = (math.sin(col * 0.8 + p) +
                         math.sin(row * 0.8 + p * 0.7) +
                         math.sin((col + row) * 0.5 + p * 1.3)) / 3
                    t = (v + 1) / 2
                    pixels[idx] = lerp_color(c1, c2, t)

                elif algo == RgbAlgorithm.SPIRAL:
                    # Rotierender Spiralarm (winkel- + radienbasiert).
                    cx = (cols - 1) / 2.0
                    cy = (rows - 1) / 2.0
                    c1 = self.color1
                    off = (0, 0, 0)
                    invert = bool(self.params.get("invert", False))
                    maxr = math.hypot(cx, cy) or 1e-9
                    ang = math.atan2(row - cy, col - cx)
                    a = (ang / (2 * math.pi)) % 1.0
                    d = math.hypot(col - cx, row - cy)
                    turns = float(self.params.get("turns", 1.0))
                    bw = max(0.01, float(self.params.get("beam_width", 0.15)))
                    s = (a + (d / maxr) * turns - p * 0.1) % 1.0
                    lit = s < bw
                    pixels[idx] = c1 if (lit != invert) else off

                # ── Texturen / Puls / Natur ───────────────────────────────────

                elif algo == RgbAlgorithm.BREATHE:
                    # Ganzes Feld pulsiert in c1; startet bei 0 (1-cos).
                    bright = (1.0 - math.cos(p)) / 2.0
                    pixels[idx] = (int(c1[0] * bright), int(c1[1] * bright), int(c1[2] * bright))

                elif algo == RgbAlgorithm.STROBE:
                    # Ganzes Feld an/aus; Tempo ueber matrix_speed/Speed-Master.
                    on = int(p) % 2 == 0
                    pixels[idx] = c1 if on else (0, 0, 0)

                elif algo == RgbAlgorithm.FIRE:
                    # Flackernder Flammen-Look: c1 (Glut) → c2 (Spitze), Spitzen
                    # eher oben (kleiner row). Zufalls-Effekt wie SPARKLE.
                    import random
                    hfac = 1.0 - (row / max(1, rows - 1)) if rows > 1 else 1.0
                    t = random.random() * hfac
                    flick = random.uniform(0.5, 1.0)
                    base = lerp_color(c1, c2, t)
                    pixels[idx] = (int(base[0] * flick), int(base[1] * flick), int(base[2] * flick))

                elif algo == RgbAlgorithm.RAIN:
                    # Fallende Tropfen je Spalte (deterministischer Versatz pro Spalte),
                    # Kopf hell, kurzer Schweif nach oben.
                    fade = float(self.params.get("fade", 0.3))
                    off_col = (col * 53) % max(1, rows)
                    head = (p * 0.8 + off_col) % rows
                    d = (row - head) % rows                 # Abstand oberhalb des Kopfes
                    taillen = max(1.0, fade * rows)
                    bright = max(0.0, 1.0 - d / taillen)
                    pixels[idx] = (int(c1[0] * bright), int(c1[1] * bright), int(c1[2] * bright))

                elif algo == RgbAlgorithm.PINWHEEL:
                    # Rotierende Segmente (Windrad) abwechselnd c1/c2.
                    cx, cy = (cols - 1) / 2.0, (rows - 1) / 2.0
                    # #5: segment_count (Fallback runner_count fuer Alt-Shows/VC).
                    seg = max(1, int(self.params.get("segment_count",
                                                     self.params.get("runner_count", 1))))
                    invert = bool(self.params.get("invert", False))
                    ang = math.atan2(row - cy, col - cx)
                    a = (ang / (2 * math.pi) + p * 0.05) % 1.0
                    even = int(a * seg * 2) % 2 == 0
                    pixels[idx] = c1 if (even != invert) else c2

        return pixels

    def _render_media(self, p: float, cols: int, rows: int) -> list[Color]:
        """FM-81: ein Bild des Mediums (Bild/GIF/Video) zur Phase.

        Der Render-Takt dekodiert NIE: ``matrix_media.bilder`` liefert die
        fertige Folge (Bild/GIF), den streamenden Video-Leser oder stoesst das
        Dekodieren im Hintergrund an (solange bleibt die Matrix dunkel);
        ``Ergebnis.bild_bei`` blockiert nie. Medienzeit in Sekunden = Phase /
        Schritte-pro-s x Tempo-Faktor — im freien Lauf also Echtzeit,
        unabhaengig vom Schritte-Regler; „Rueckwaerts" spielt (mit Schleife)
        rueckwaerts. Die Ausgabe sind nur Pixelfarben: ob der Dimmer mitlaeuft,
        entscheidet wie bei jedem Farb-Effekt allein ``drive_intensity``
        (Default aus)."""
        from . import matrix_media
        pr = self.params
        erg = matrix_media.aus_params(pr, cols, rows)
        self.medien_meldung = erg.meldung
        speed = float(self.matrix_speed) or 1.0
        # Begrenzt und endlich: ein ``Infinity`` aus der Show-Datei braeche sonst
        # den Render-Durchlauf ab.
        t = _zahl(p / speed * max(0.0, min(100.0, _zahl(pr.get("media_tempo"), 1.0))), 0.0)
        if erg.folge is not None and erg.folge.fahrt:
            t /= max(0.1, _zahl(pr.get("media_fahrt_dauer"), 10.0))
        bild = erg.bild_bei(t, bool(pr.get("media_loop", True)),
                            str(pr.get("media_abspielart", "durchlaufend")))
        stelle = (pr.get("media_path"), cols, rows)
        if not bild and erg.laedt and getattr(self, "_medien_zuletzt", (None,))[0] == stelle:
            # Einpassung, Drehung oder Kamerafahrt im Betrieb umgestellt: das
            # alte Bild bleibt stehen, bis das neue gerechnet ist (kein Schwarz).
            bild = self._medien_zuletzt[1]
        if not bild or len(bild) != cols * rows:
            return [(0, 0, 0)] * (cols * rows)
        self._medien_zuletzt = (stelle, bild)
        hell = max(0.0, min(1.0, _zahl(pr.get("media_brightness"), 1.0)))
        farbe = (max(0.0, min(4.0, _zahl(pr.get("media_kontrast"), 1.0))),
                 max(0.0, min(4.0, _zahl(pr.get("media_saettigung"), 1.0))),
                 max(0.1, min(10.0, _zahl(pr.get("media_gamma"), 1.0))))
        if farbe != (1.0, 1.0, 1.0):
            # Das Medium liefert dasselbe Listenobjekt, bis ein neues Bild dran
            # ist: gerechnet wird nur dann oder wenn ein Regler bewegt wurde.
            merk = getattr(self, "_medien_farbe", None)
            if merk is None or merk[0] is not bild or merk[1] != (hell, farbe):
                merk = (bild, (hell, farbe),
                        korrigieren_schnell(bild, helligkeit=hell, kontrast=farbe[0],
                                    saettigung=farbe[1], gamma=farbe[2]))
                self._medien_farbe = merk
            return list(merk[2])
        if hell >= 1.0:
            return list(bild)
        return [(int(r * hell), int(g * hell), int(b * hell)) for r, g, b in bild]

    def _render_checker(self, p: float, cols: int, rows: int,
                        enabled: list[Color]) -> list[Color]:
        """Schachbrett/Wechsel: benachbarte Zellen abwechselnd Farbe A/B/...

        Statisches raeumliches Muster A/B/A/B ueber die Fixtures (Kachelgroesse
        ``tile``). Bei ``blink`` (Default) tauschen die Farben pro Beat
        (= Wechsellicht/Blinken): rot-blau -> blau-rot bzw. rot-aus -> aus-rot.
        Nutzt die aktiven Farben der Color-Sequence (2 = A/B; eine schwarze Farbe
        (0,0,0) ergibt 'rot-nichts'). Reihenfolge row-major (idx = row*cols+col).
        """
        n = len(enabled) or 1
        tile = max(1, int(self.params.get("tile", 1)))
        step = int(p) if bool(self.params.get("blink", True)) else 0
        pixels: list[Color] = []
        for row in range(rows):
            for col in range(cols):
                k = ((col + row) // tile + step) % n
                pixels.append(enabled[k])
        return pixels

    # ── Konsolidierte Grundalgorithmen (Phase 3) ──────────────────────────────
    # Bewegung/Richtung/Ursprung als Parameter statt als getrennte Algorithmen.
    # Luecken werden von write()/tick() ohnehin uebersprungen; _render liefert das
    # volle Raster (Lücken zaehlen raeumlich mit, bekommen aber keinen Output #6).

    def _real_indices(self, n: int) -> list[int]:
        """Indizes der Zellen mit ECHTEM Fixture (Basis fuer Random/Fill, #6).

        Leeres fixture_grid (geraeteunabhaengige Vorschau/Tests) → alle Zellen
        gelten als echt. Sonst nur die Nicht-Luecken (fixture_grid[idx] is not None).
        So waehlt Random nie eine Luecke und Fill zaehlt nur echte Fixtures."""
        fg = self.fixture_grid
        if not fg:
            return list(range(n))
        return [i for i in range(n) if i < len(fg) and fg[i] is not None]

    def _render_chase(self, p: float, cols: int, rows: int, enabled: list) -> list[Color]:
        """Lauflicht. params: axis(H/V/Diag), movement(normal/bounce/center_out/
        outside_in), runner_count, runner_width, runner_step(Schrittweite),
        fade(Schweif), color_cycle, invert.

        ENG-37 Schrittweite (``runner_step``, Vorgabe 1 = wie bisher, 0 = „wie
        Breite“): bei Schrittweite > 1 springt der Laeufer je Schritt um so
        viele Lampen und steht dazwischen still. Dann gilt die Block-Regel:

          * Die Reihe ist in Bloecke geteilt, Block j beginnt bei Lampe
            j * Schrittweite; je Runde ``ceil(Laenge / Schrittweite)`` Schritte,
            jede Runde beginnt wieder bei Lampe 1.
          * Der Laeufer belegt ``Breite`` Lampen AB dem Blockanfang (Breite 2,
            Schrittweite 2 auf acht Lampen: 1+2, 3+4, 5+6, 7+8).
          * Rueckwaerts: dieselben Bloecke in umgekehrter Folge (1+2, 7+8, 5+6,
            3+4) — wie bei Schrittweite 1 startet der Lauf auf Lampe 1.
          * Ping-Pong: die Bloecke hin und zurueck, am Rand abgeschnitten statt
            umlaufend.
          * Mehrere Laeufer: jeder weitere um Laenge/Anzahl versetzt (wie bisher).
          * Schweif: bleibt RAEUMLICH und haengt an der Hinterkante des Blocks —
            er liegt damit ueber den eben verlassenen bzw. uebersprungenen
            Lampen und springt mit dem Laeufer (kein Nachlaufen zwischen zwei
            Schritten).
          * Ring (center_out/outside_in): Schrittweite wirkt dort nicht.
        """
        params = self.params
        axis = str(params.get("axis", "H"))
        movement = str(params.get("movement", "normal"))
        width = max(1, int(params.get("runner_width", 1)))
        count = max(1, int(params.get("runner_count", 1)))
        try:
            stepw = int(params.get("runner_step", 1))
        except (TypeError, ValueError):
            stepw = 1
        if stepw <= 0:                  # 0 = „wie Breite“
            stepw = width
        # Nur die linearen Bewegungen kennen Bloecke.
        if movement not in ("normal", "bounce"):
            stepw = 1
        # After Fade (Abschnitt 5): Nachfaden in % (0..100) -> 0..1. Alt-Shows mit
        # "fade" (0..1) werden in apply_dict migriert; hier nur der neue Key.
        fade = max(0.0, min(100.0, float(params.get("after_fade", 30.0)))) / 100.0
        invert = bool(params.get("invert", False))
        n = cols * rows
        pixels: list[Color] = [(0, 0, 0)] * n

        # ENG-08: Dimmer-Style-Chase mit eigener Dimmerwert-Sequenz — pro Runde
        # die naechste explizite Stufe (0..255) statt einer Farbe. base wird ein
        # Grau (lvl,lvl,lvl); _dimmer_output/write() reichen den Wert direkt auf
        # den Dimmer-Kanal durch (intensity_min/max werden dann ignoriert).
        # Reihenfolge normal / zufaellig / Ping-Pong (dimmer_order), Intervall
        # wie bei der Color-Sequence (dimmer_interval).
        if self.style == MatrixStyle.DIMMER and params.get("dimmer_cycle"):
            levels = self.dimmer_levels.enabled_levels()
            length_hint = cols if axis == "H" else (rows if axis == "V" else max(1, cols + rows - 1))
            if stepw > 1:               # ENG-37: Runde = Anzahl Bloecke
                length_hint = -(-length_hint // stepw)
            interval = max(1, int(params.get("dimmer_interval", 1)))
            rnd = int(p) // max(1, length_hint * interval)   # Runden-Index (×Intervall)
            nl = len(levels)
            order = str(params.get("dimmer_order", "normal"))
            if order == "random":
                lvl = levels[random.Random((rnd * 2654435761) & 0x7FFFFFFF).randrange(nl)]
            elif order == "pingpong" and nl > 2:
                period = 2 * (nl - 1)
                pos = rnd % period
                lvl = levels[pos if pos < nl else period - pos]
            else:  # normal
                lvl = levels[rnd % nl]
            base = (lvl, lvl, lvl)
        # Farbe: optional pro Runde durch die Color-Sequence wechselnd (Abschnitt 6).
        # Reihenfolge normal / zufällig / Ping-Pong (color_order).
        elif params.get("color_cycle") and enabled:
            length_hint = cols if axis == "H" else (rows if axis == "V" else max(1, cols + rows - 1))
            if stepw > 1:               # ENG-37: Runde = Anzahl Bloecke
                length_hint = -(-length_hint // stepw)
            # MXP-01: Farbe erst alle N Durchlaeufe wechseln (Default 1 = jeder Lauf).
            interval = max(1, int(params.get("color_interval", 1)))
            rnd = int(p) // max(1, length_hint * interval)   # Runden-Index (×Intervall)
            nc = len(enabled)
            order = str(params.get("color_order", "normal"))
            if order == "random":
                base = enabled[random.Random((rnd * 2654435761) & 0x7FFFFFFF).randrange(nc)]
            elif order == "pingpong" and nc > 2:
                period = 2 * (nc - 1)
                pos = rnd % period
                base = enabled[pos if pos < nc else period - pos]
            else:  # normal
                base = enabled[rnd % nc]
        else:
            base = self.colors.selected(enabled[0] if enabled else (255, 0, 0))

        if movement in ("center_out", "outside_in"):
            # Expandierender/kontrahierender Ring ab Matrix-Mitte (Chebyshev).
            cx, cy = (cols - 1) / 2.0, (rows - 1) / 2.0
            maxr = max(cx, cy)
            front = p % (maxr + width + 1)
            for row in range(rows):
                for col in range(cols):
                    base_d = max(abs(col - cx), abs(row - cy))
                    d = base_d if movement == "center_out" else (maxr - base_d)
                    lit = (d <= front) and (d > front - width)
                    bright = 1.0 if lit else 0.0
                    if invert:
                        bright = 1.0 - bright
                    pixels[row * cols + col] = _scale(base, bright)
            return pixels

        # Linear: normal (mit optionalem Schweif = ex-Komet) / bounce (Pingpong).
        for row in range(rows):
            for col in range(cols):
                pos, length = _axis_coord(col, row, cols, rows, axis)
                if movement == "bounce" and stepw > 1:
                    # ENG-37: Bloecke hin und zurueck, am Rand abgeschnitten.
                    span = -(-length // stepw) - 1
                    blk = (span - abs((int(p) % (2 * span)) - span)) if span >= 1 else 0
                    anfang = blk * stepw
                    bright = 1.0 if anfang <= pos < anfang + width else 0.0
                elif movement == "bounce":
                    span = max(1, length - 1)
                    head = span - abs((int(p) % (2 * span)) - span)
                    bright = 1.0 if abs(pos - head) < width else 0.0
                else:  # normal
                    # runner_width = vollwertiger solider Kopf (unabhaengig vom After-
                    # Fade); danach NUR bei fade>0 ein linearer Schweif. Mehrere
                    # Laeufer akkumulieren via max(); solider Kopf darf brechen.
                    spacing = length / count
                    fadelen = fade * length
                    bright = 0.0
                    # Der Schweif haengt HINTER dem Laeufer — und "hinten" haengt
                    # an der Laufrichtung. Die Richtung wird oben durch Negieren
                    # der Phase umgesetzt (der Kopf laeuft dann rueckwaerts),
                    # dieser Abstand wurde aber weiter vorwaerts gemessen: der
                    # Schweif blieb auf derselben Seite und zog dem Laeufer damit
                    # VORAUS statt nach (Davids Befund 2026-08-01 im Live-Edit).
                    rueckwaerts = (self.direction == "reverse")
                    pk = p
                    if stepw > 1:
                        # ENG-37: Kopf steht auf der VORDERKANTE des Blocks —
                        # vorwaerts die letzte, rueckwaerts die erste Lampe.
                        # ceil/floor wie der stufenlose Lauf: dort leuchtet
                        # rueckwaerts ceil(Kopf), vorwaerts floor(Kopf).
                        bloecke = -(-length // stepw)
                        blk = (math.ceil(p) if rueckwaerts
                               else math.floor(p)) % bloecke
                        pk = blk * stepw + (0 if rueckwaerts else width - 1)
                    for k in range(count):
                        head = (pk + k * spacing) % length
                        dist = ((pos - head) if rueckwaerts
                                else (head - pos)) % length
                        if dist < width:                  # solider Kopf
                            bright = 1.0
                            break
                        if fade > 0.0 and dist < width + fadelen:   # linearer Schweif
                            bright = max(bright, 1.0 - (dist - width) / max(1.0, fadelen))
                if invert:
                    bright = 1.0 - bright
                pixels[row * cols + col] = _scale(base, bright)
        return pixels

    def _render_wipe(self, p: float, cols: int, rows: int, c1: Color, c2: Color) -> list[Color]:
        """Wisch c1 ueber Hintergrund c2. params: axis, movement, edge_fade."""
        params = self.params
        axis = str(params.get("axis", "H"))
        movement = str(params.get("movement", "normal"))
        edge = max(0.0, float(params.get("edge_fade", 0.0)))
        n = cols * rows
        pixels: list[Color] = [(0, 0, 0)] * n
        cx, cy = (cols - 1) / 2.0, (rows - 1) / 2.0
        maxr = max(cx, cy) or 1.0
        for row in range(rows):
            for col in range(cols):
                pos, length = _axis_coord(col, row, cols, rows, axis)
                if movement in ("center_out", "outside_in"):
                    frac = max(abs(col - cx), abs(row - cy)) / maxr
                    if movement == "outside_in":
                        frac = 1.0 - frac
                    t = (p % length) / length
                elif movement == "bounce":
                    frac = pos / length
                    tt = (p % (2 * length)) / length
                    t = tt if tt <= 1.0 else (2.0 - tt)
                else:  # normal
                    frac = pos / length
                    t = (p % length) / length
                if edge > 0.0:
                    m = max(0.0, min(1.0, (t - frac) / edge + 0.5))
                    pixels[row * cols + col] = lerp_color(c2, c1, m)
                else:
                    pixels[row * cols + col] = c1 if frac < t else c2
        return pixels

    def _render_wave(self, p: float, cols: int, rows: int, c1: Color, c2: Color) -> list[Color]:
        """Welle. params: origin(left/right/top/bottom/center/radial), density, spread."""
        params = self.params
        origin = str(params.get("origin", "left"))
        density = float(params.get("density", params.get("turns", 1.0)))
        spread = max(0.1, float(params.get("spread", 1.0)))
        n = cols * rows
        pixels: list[Color] = [(0, 0, 0)] * n
        cx, cy = (cols - 1) / 2.0, (rows - 1) / 2.0
        for row in range(rows):
            for col in range(cols):
                if origin == "radial":
                    dist = math.hypot(col - cx, row - cy)
                    v = math.sin(dist * density - p)
                    pixels[row * cols + col] = lerp_color(c1, c2, (v + 1.0) / 2.0)
                    continue
                if origin in ("top", "bottom"):
                    coord = row
                elif origin == "center":
                    coord = abs(col - cx) + abs(row - cy)
                elif origin in ("diag", "Diag"):
                    coord = col + row
                else:  # left / right
                    coord = col
                if origin in ("right", "bottom"):
                    coord = -coord
                v = math.sin(coord * 0.6 * density - p)
                bright = max(0.0, v)
                if spread != 1.0 and bright > 0.0:
                    bright = bright ** (1.0 / spread)
                pixels[row * cols + col] = _scale(c1, bright)
        return pixels

    def _render_gradient(self, p: float, cols: int, rows: int, enabled: list) -> list[Color]:
        """Scrollender Farbverlauf ueber die Color-Sequence. params: axis,
        blend(smooth/steps). steps = harte Baender (ex-Color-Scroll)."""
        params = self.params
        axis = str(params.get("axis", "H"))
        blend = str(params.get("blend", "smooth"))
        cnt = max(1, len(enabled))
        n = cols * rows
        pixels: list[Color] = [(0, 0, 0)] * n
        for row in range(rows):
            for col in range(cols):
                pos, length = _axis_coord(col, row, cols, rows, axis)
                t = ((pos / length) + p * 0.05) % 1.0
                if blend == "steps" or cnt == 1:
                    pixels[row * cols + col] = enabled[int(t * cnt) % cnt]
                else:
                    f = t * cnt
                    i0 = int(f) % cnt
                    i1 = (i0 + 1) % cnt
                    pixels[row * cols + col] = lerp_color(enabled[i0], enabled[i1], f - math.floor(f))
        return pixels

    # ── Phase 4: neue/ueberarbeitete Algorithmen ──────────────────────────────

    def _render_rainbow(self, p: float, cols: int, rows: int) -> list[Color]:
        """Regenbogen. params: movement(linear/radial/center_out/outside_in),
        spread(Hue-Zyklen ueber die Matrix), saturation, value."""
        params = self.params
        # #5: eigene Keys rainbow_movement/hue_spread (Fallback movement/spread fuer
        # Alt-Shows/VC) — verhindert Param-Bleed von CHASE/WIPE bzw. WAVE.
        movement = str(params.get("rainbow_movement", params.get("movement", "linear")))
        spread = float(params.get("hue_spread", params.get("spread", 1.0)))
        sat = max(0.0, min(1.0, float(params.get("saturation", 1.0))))
        val = max(0.0, min(1.0, float(params.get("value", 1.0))))
        n = cols * rows
        pixels: list[Color] = [(0, 0, 0)] * n
        cx, cy = (cols - 1) / 2.0, (rows - 1) / 2.0
        maxr = math.hypot(cx, cy) or 1.0
        for row in range(rows):
            for col in range(cols):
                if movement in ("radial", "center_out", "outside_in"):
                    d = math.hypot(col - cx, row - cy) / maxr
                    if movement == "outside_in":
                        d = 1.0 - d
                    hue = (d * 360.0 * spread + p * 30.0) % 360.0
                else:  # linear
                    hue = ((col + row * 0.5) / max(1, cols) * 360.0 * spread + p * 30.0) % 360.0
                pixels[row * cols + col] = hsv_to_rgb(hue, sat, val)
        return pixels

    def _fill_order(self, real: list[int], direction: str, cols: int, rows: int) -> list[int]:
        """Reihenfolge, in der echte Fixtures gefuellt werden (je Richtung)."""
        def cr(i):
            return (i % cols, i // cols)
        cx, cy = (cols - 1) / 2.0, (rows - 1) / 2.0
        if direction == "random":
            order = list(real)
            random.Random(1234567).shuffle(order)
            return order
        keys = {
            "left":        lambda i: (cr(i)[0], cr(i)[1]),
            "right":       lambda i: (-cr(i)[0], cr(i)[1]),
            "top":         lambda i: (cr(i)[1], cr(i)[0]),
            "bottom":      lambda i: (-cr(i)[1], cr(i)[0]),
            "diag":        lambda i: (cr(i)[0] + cr(i)[1]),
            "center_out":  lambda i: max(abs(cr(i)[0] - cx), abs(cr(i)[1] - cy)),
            "outside_in":  lambda i: -max(abs(cr(i)[0] - cx), abs(cr(i)[1] - cy)),
        }
        return sorted(real, key=keys.get(direction, keys["left"]))

    def _render_fill(self, p: float, cols: int, rows: int, enabled: list) -> list[Color]:
        """Zeitlicher Aufbau (Abschnitt 4): fuellt die echten Fixtures NACHEINANDER
        in der gewaehlten Reihenfolge. Style-abhaengig (WP-2):
          Dimmer/Shutter: fill_mode up (nacheinander heller) / down (nacheinander
                          dunkler) / random (zufaellige Helligkeit) — Graustufen-
                          Pixel, die die Style-Maske auf den Dimmer-/Shutter-Bereich
                          (intensity_min..max bzw. shutter_min..max) abbildet.
          RGB/RGBW:       fill_mode target (aktive Farbe) / random (zufaellige Farbe
                          aus der Sequence) / sequence (Farben der Reihe nach).
        params: fill_dir (Reihenfolge), fill_speed, fade (pro Fixture), hold,
        loop_mode (restart/stay/reverse/fadeout). Nur echte Fixtures (#6)."""
        params = self.params
        n = cols * rows
        pixels: list[Color] = [(0, 0, 0)] * n
        real = self._real_indices(n)
        k = len(real)
        if k == 0:
            return pixels
        order = self._fill_order(real, str(params.get("fill_dir", "left")), cols, rows)
        speed = max(0.05, float(params.get("fill_speed", 1.0)))
        # #5: fixture_fade (Fallback "fade" fuer Alt-Shows/VC). FILL-„hold" bleibt
        # „hold" (Halte-Schritte) — nur ColorFade-hold heisst jetzt crossfade_hold.
        fade = max(0.0, min(1.0, float(params.get("fixture_fade", params.get("fade", 0.4)))))
        hold = max(0.0, float(params.get("hold", 0.0)))
        loop_mode = str(params.get("loop_mode", "restart"))
        is_intensity = self.style in (MatrixStyle.DIMMER, MatrixStyle.SHUTTER)
        fmode = str(params.get("fill_mode", "up" if is_intensity else "target"))

        # ── Zeit -> Fuellfortschritt (in "Fixtures") + globaler Fade (fadeout) ──
        t = max(0.0, p) * speed
        span = k + hold                       # Fuellen (k) + Halten (hold)
        global_scale = 1.0
        if loop_mode == "stay":
            progress = min(float(k), t)
        elif loop_mode == "reverse":
            period = 2.0 * span
            pp = t % period
            progress = pp if pp <= span else max(0.0, 2.0 * span - pp)
        elif loop_mode == "fadeout":
            fade_len = max(1.0, float(k))
            period = span + fade_len
            pp = t % period
            if pp <= span:
                progress = min(float(k), pp)
            else:                              # voll, dann gemeinsam ausfaden
                progress = float(k)
                global_scale = max(0.0, 1.0 - (pp - span) / fade_len)
        else:  # restart
            progress = t % span

        full = int(progress)                  # vollstaendig gefuellte Fixtures
        frac = progress - full                # Fortschritt des gerade fuellenden
        a = min(1.0, frac / fade) if fade > 0.0 else (1.0 if frac >= 0.5 else 0.0)
        ncol = max(1, len(enabled))

        def _target_color(rank: int) -> Color:
            if fmode == "sequence" and enabled:
                return enabled[rank % len(enabled)]
            if fmode == "random" and enabled:
                return enabled[random.Random(((rank + 1) * 2654435761) & 0x7FFFFFFF).randrange(ncol)]
            return self.colors.selected(enabled[0] if enabled else (255, 255, 255))

        def _rand_level(rank: int) -> float:
            return random.Random(((rank + 1) * 40503) & 0x7FFFFFFF).uniform(0.3, 1.0)

        for rank, idx in enumerate(order):
            if rank < full:
                prog_f = 1.0
            elif rank == full:
                prog_f = a
            else:
                prog_f = 0.0
            if is_intensity:
                if fmode == "down":
                    bright = 1.0 - prog_f          # voll -> nacheinander aus
                elif fmode == "random":
                    bright = prog_f * _rand_level(rank)
                else:                              # up
                    bright = prog_f
                v = max(0, min(255, int(round(255 * bright * global_scale))))
                pixels[idx] = (v, v, v)            # Graustufe -> Dimmer/Shutter-Maske
            else:
                pixels[idx] = _scale(_target_color(rank), prog_f * global_scale)
        return pixels

    def _random_selection(self, real, count, bucket, scope, cols, rows, no_repeat):
        """Deterministische Auswahl von count echten Zellen je Zeit-Bucket
        (reproduzierbar → Vorschau == Output, framerate-unabhaengig). NIE Luecken."""
        def pick(bk):
            rng = random.Random((bk * 2654435761) & 0x7FFFFFFF)
            if scope in ("row", "col"):
                lines: dict = {}
                for idx in real:
                    key = (idx // cols) if scope == "row" else (idx % cols)
                    lines.setdefault(key, []).append(idx)
                ks = list(lines.keys())
                rng.shuffle(ks)
                chosen: list = []
                for k in ks[:max(1, count)]:
                    chosen.extend(lines[k])
                return chosen
            pool = list(real)
            rng.shuffle(pool)
            return pool[:min(count, len(pool))]

        sel = pick(bucket)
        if no_repeat and scope == "all" and len(real) > count:
            prev = set(pick(bucket - 1))
            if set(sel) & prev:
                pool = [i for i in real if i not in prev]
                if len(pool) >= count:
                    random.Random((bucket * 40503) & 0x7FFFFFFF).shuffle(pool)
                    sel = pool[:count]
        return sel

    def _render_random(self, p: float, cols: int, rows: int, enabled: list) -> list[Color]:
        """Vereinheitlichter Random. params: mode(dimmer/color/strobe/flash/
        sparkle/pulse), count(gleichzeitig aktive echte Fixtures), rate, scope
        (all/row/col), no_repeat, strobe_rate. Waehlt NIE eine Luecke (#6)."""
        params = self.params
        mode = str(params.get("mode", "color"))
        count = max(1, int(params.get("count", 1)))
        rate = max(0.1, float(params.get("rate", 1.0)))
        scope = str(params.get("scope", "all"))
        no_repeat = bool(params.get("no_repeat", True))
        n = cols * rows
        pixels: list[Color] = [(0, 0, 0)] * n
        real = self._real_indices(n)
        if not real:
            return pixels
        bucket = int(p * rate)
        frac = (p * rate) - bucket
        sel = self._random_selection(real, count, bucket, scope, cols, rows, no_repeat)
        first = enabled[0] if enabled else (255, 255, 255)
        sr = max(1, int(params.get("strobe_rate", 4)))
        for idx in sel:
            rng = random.Random(((idx + 1) * 1009) ^ (bucket * 9176))
            if mode == "color":
                rgb = enabled[rng.randrange(len(enabled))] if enabled else first
                bright = 1.0
            elif mode == "flash":
                rgb = enabled[rng.randrange(len(enabled))] if enabled else first
                bright = 1.0
            elif mode == "dimmer":
                rgb = first
                bright = rng.uniform(0.3, 1.0)
            elif mode == "strobe":
                rgb = first
                bright = 1.0 if (int(frac * sr * 2) % 2 == 0) else 0.0
            elif mode == "sparkle":
                rgb = first
                bright = max(0.0, 1.0 - frac / 0.4)     # kurzes Aufblitzen + Abklingen
            elif mode == "pulse":
                rgb = first
                bright = math.sin(frac * math.pi)        # weich auf/ab
            else:
                rgb = first
                bright = 1.0
            pixels[idx] = _scale(rgb, bright)
        return pixels

    def _render_colorfade(self, p: float, cols: int, rows: int, enabled: list) -> list[Color]:
        """Ganzes Feld faded durch die Color-Sequence. params: hold(0..1),
        pingpong. Deaktivierte Farben sind in enabled gar nicht enthalten →
        werden automatisch uebersprungen (#8.7)."""
        params = self.params
        # #5: crossfade_hold (Fallback "hold" fuer Alt-Shows/VC) — eigener Key, weil
        # FILL „hold" als Halte-Schritte (0..20) nutzt, ColorFade als Anteil (0..0.95).
        hold = max(0.0, min(0.95, float(params.get("crossfade_hold", params.get("hold", 0.0)))))
        pingpong = bool(params.get("pingpong", False))
        n = cols * rows
        cnt = len(enabled)
        if cnt <= 1:
            return [enabled[0] if enabled else (0, 0, 0)] * n
        if pingpong and cnt > 2:
            order = list(range(cnt)) + list(range(cnt - 2, 0, -1))
        else:
            order = list(range(cnt))
        L = len(order)
        seg = int(p) % L
        t = p - math.floor(p)
        i0 = order[seg]
        nx = order[(seg + 1) % L]
        if t < hold:
            color = enabled[i0]
        else:
            tt = (t - hold) / (1.0 - hold) if hold < 1.0 else 1.0
            color = lerp_color(enabled[i0], enabled[nx], tt)
        return [color] * n

    def _generate(self) -> list[Color]:
        """Back-Compat-Wrapper fuer MatrixPreview und _DemoGrid in effect_mini_preview.py."""
        return self._render(self._step)

    # ── Generisches Parameter-Modell (Live-Programming-Fundament, Phase 2) ─────
    # Eine einzige Quelle dafuer, welche Parameter ein Effekt hat, wie sie heissen,
    # welchen Typ/Bereich sie haben und ob sie live/mappbar sind. VC, MIDI und die
    # Programmer-UI lesen kuenftig genau hier — kein hartcodiertes Wissen mehr ueber
    # einzelne Effekt-Parameter (Anforderung #10–#13).

    def list_params(self) -> list:
        """ParamSpecs aller live steuerbaren Parameter des aktuellen Algorithmus:
        universell (speed, intensity, ggf. direction) + Farben + algo-spezifisch.

        VC und MIDI sehen dieselbe Style-/when-Auswahl wie der Matrix-Programmer:
        RGB bietet keine Dimmer-/Shutter-Grenzen an, Dimmer/Shutter keine Farben."""
        from .rgb_matrix_meta import (ALGO_META, ParamSpec, richtung_wirkt,
                                      visible_specs)
        specs = [
            ParamSpec("speed", "Geschwindigkeit", "float", 1.0, 0.01, 20.0, 0.1,
                      "Animationsrate (Schritte/s)"),
        ]
        if self.style != MatrixStyle.SHUTTER:
            specs.append(
                ParamSpec("intensity", "Helligkeit", "float", 1.0, 0.0, 1.0, 0.01,
                          "Effekt-Master 0..1")
            )
        specs.append(
            ParamSpec("offset", "Versatz", "float", 0.0, 0.0, 16.0, 0.1,
                      "Phasen-Versatz in Schritten (versetzte Effekte)")
        )
        if self.style == MatrixStyle.DIMMER:
            specs.extend([
                ParamSpec("intensity_min", "Dimmer min", "int", 0, 0, 255, 1,
                          "Untergrenze des Dimmer-Styles"),
                ParamSpec("intensity_max", "Dimmer max", "int", 255, 0, 255, 1,
                          "Obergrenze des Dimmer-Styles"),
            ])
        elif self.style == MatrixStyle.SHUTTER:
            specs.extend([
                ParamSpec("shutter_min", "Shutter min", "int", 0, 0, 255, 1,
                          "Untergrenze des Shutter-Styles"),
                ParamSpec("shutter_max", "Shutter max", "int", 255, 0, 255, 1,
                          "Obergrenze des Shutter-Styles"),
            ])
        # ENG-37/ENG-38: nur bei gesetztem Haken (Stil Dimmer, RGB, RGBW) — ein
        # normaler Effekt bietet der Konsole exakt dieselbe Parameterliste an
        # wie bisher.
        if self.modify_wirksam():
            from .modify import MODIFY_MODES
            specs.extend([
                ParamSpec("modify_strength", "Modify-Stärke", "int", 100, 0, 100, 1,
                          "Wie kräftig der Modify-Effekt zugreift (Prozent)"),
                ParamSpec("modify_mode", "Modify-Art", "select", "add",
                          options=MODIFY_MODES,
                          tooltip="Addieren, Abziehen oder Abdunkeln"),
            ])
        specs.extend([
            # WP-Tempo: Anbindung an einen Tempo-Bus (A/B/C/D) — leer = frei/eigene
            # Geschwindigkeit. Multiplier frei (×0.5/×2/×3…), Versatz in Beats.
            ParamSpec("tempo_bus_id", "Tempo-Bus", "select", "Global",
                      options=("Global", "", "A", "B", "C", "D"),
                      tooltip="Auf welchen Tempo-Bus synchronisieren (leer = frei, "
                              "Global = Master-BPM, A–D = eigene Buses)"),
            ParamSpec("tempo_multiplier", "Tempo ×", "float", 1.0, 0.0625, 16.0, 0.25,
                      "Verhältnis zum Bus (frei, z. B. 0.5 halb, 2 doppelt, 3 dreifach)"),
            ParamSpec("phase_offset", "Tempo-Versatz (Beats)", "float", 0.0, 0.0, 1.0, 0.05,
                      "Phasen-Versatz in Beats (versetzter Start auf dem Bus)"),
            # F2: Ein-/Ausblendzeit des Effekts (Hüllkurve, Function-Basis) live steuerbar
            # -> Fade-Fader in der VC (SliderMode.EFFECT_PARAM, param_key env_fade_in/out).
            ParamSpec("env_fade_in", "Fade ein (s)", "float", 0.0, 0.0, 10.0, 0.1,
                      "Einblendzeit des Effekts in Sekunden"),
            ParamSpec("env_fade_out", "Fade aus (s)", "float", 0.0, 0.0, 10.0, 0.1,
                      "Ausblendzeit des Effekts in Sekunden"),
            ParamSpec("env_fade", "Fade ein+aus (s)", "float", 0.0, 0.0, 10.0, 0.1,
                      "Komfort-Fader: setzt Einblend- UND Ausblendzeit gemeinsam auf "
                      "denselben Wert. Wer beide getrennt steuern will, nutzt „Fade ein“ "
                      "und „Fade aus“."),
        ])
        meta = ALGO_META.get(self.algorithm)
        # ENG-22: nur anbieten, wenn die Richtung hier auch etwas bewirkt.
        if richtung_wirkt(self.algorithm, self.params):
            specs.append(ParamSpec("direction", "Richtung", "select", "forward",
                                   options=("forward", "reverse"), tooltip="Laufrichtung"))
        n_colors = meta.colors if meta else 1
        if self.style in (MatrixStyle.RGB, MatrixStyle.RGBW) and n_colors > 0:
            specs.append(ParamSpec("colors", "Farben", "color_sequence", None,
                                   tooltip="Farbliste (aktiv/inaktiv, hinzufügen/entfernen)"))
        if (self.style == MatrixStyle.DIMMER and self.algorithm == RgbAlgorithm.CHASE
                and bool(self.params.get("dimmer_cycle"))):
            specs.append(ParamSpec("dimmer_levels", "Dimmer-Stufen", "dimmer_sequence", None,
                                   tooltip="Stufenliste des Dimmer-Wechsels (aktiv/inaktiv, hinzufügen/entfernen)"))
        if meta:
            specs.extend(visible_specs(self.algorithm, self.style.value, self.params))
        return specs

    def get_param(self, key: str):
        """Aktuellen Wert eines Parameters lesen (key wie in list_params)."""
        if key == "speed":
            return self.matrix_speed
        if key == "intensity":
            return self.intensity
        if key == "direction":
            return self.direction
        if key == "algorithm":
            return self.algorithm.value
        if key in ("colors", "color_sequence"):
            return self.colors
        if key in ("dimmer_sequence", "dimmer_levels"):
            return self.dimmer_levels
        if key in ("color1", "color2", "color3"):
            return getattr(self, key)
        if key == "offset":
            return float(self.params.get("offset", 0.0))
        if key in ("white_amount", "intensity_min", "intensity_max", "shutter_min", "shutter_max"):
            return getattr(self, key)
        if key == "modify_strength":
            return int(getattr(self, "modify_strength", 100))
        if key == "modify_mode":
            return getattr(self, "modify_mode", "add")
        if key == "tempo_bus_id":
            return getattr(self, "tempo_bus_id", "")
        if key == "tempo_multiplier":
            return getattr(self, "tempo_multiplier", 1.0)
        if key == "phase_offset":
            return getattr(self, "phase_offset", 0.0)
        if key in ("env_fade_in", "env_fade_out"):
            return float(getattr(self, key, 0.0))
        if key == "env_fade":
            return float(getattr(self, "env_fade_in", 0.0))
        if key == "env_curve":
            return getattr(self, "env_curve", "linear")
        return self.params.get(key)

    def set_param(self, key: str, value) -> bool:
        """Setzt einen Parameter live (geklemmt). Aenderung wirkt sofort, weil
        _render bei JEDEM Frame aus diesen Feldern liest (kein Snapshot beim
        Start) — genau die Voraussetzung fuer Live-Programming (Anforderung #16)."""
        from .rgb_matrix_meta import ALGO_META  # lazy
        if key == "speed":
            self.matrix_speed = max(0.0, float(value)); return True
        if key == "intensity":
            self.intensity = max(0.0, min(1.0, float(value))); return True
        if key == "direction":
            if isinstance(value, bool):
                self.direction = "reverse" if value else "forward"
            else:
                s = str(value).lower()
                self.direction = "reverse" if s.startswith(("rev", "rück", "ruck", "back")) else "forward"
            return True
        if key == "algorithm":
            try:
                self.algorithm = RgbAlgorithm(str(value))
                return True
            except ValueError:
                # Legacy-Varianten-Namen (z. B. "Chase Horizontal") mit migrieren.
                mapped = _LEGACY_ALGO_MAP.get(str(value))
                if mapped:
                    self.algorithm = RgbAlgorithm(mapped[0])
                    for _k, _v in mapped[1].items():
                        self.params.setdefault(_k, _v)
                    return True
                return False
        if key in ("colors", "color_sequence"):
            if isinstance(value, ColorSequence):
                self.colors = value
            elif isinstance(value, list):
                if value and isinstance(value[0], dict):
                    self.colors = ColorSequence.from_list(value)
                else:
                    self.colors = ColorSequence(value)
            return True
        if key in ("dimmer_sequence", "dimmer_levels"):
            if isinstance(value, DimmerSequence):
                self.dimmer_levels = value
            elif isinstance(value, list):
                if value and isinstance(value[0], dict):
                    self.dimmer_levels = DimmerSequence.from_list(value)
                else:
                    self.dimmer_levels = DimmerSequence(value)
            return True
        if key in ("color1", "color2", "color3"):
            setattr(self, key, tuple(value)); return True
        if key == "offset":
            self.params["offset"] = max(0.0, min(16.0, float(value))); return True
        if key in ("white_amount", "intensity_min", "intensity_max", "shutter_min", "shutter_max"):
            hi = 100 if key == "white_amount" else 255
            setattr(self, key, max(0, min(hi, int(round(float(value)))))); return True
        if key == "modify_strength":
            from .modify import normalize_strength
            self.modify_strength = normalize_strength(value); return True
        if key == "modify_mode":
            from .modify import MODIFY_MODES
            s = str(value or "").strip().lower()
            if s not in MODIFY_MODES:
                return False
            self.modify_mode = s; return True
        if key == "tempo_bus_id":
            self.tempo_bus_id = str(value or "").strip(); return True
        if key == "tempo_multiplier":
            try:
                self.tempo_multiplier = max(0.0625, min(16.0, float(value)))
            except (TypeError, ValueError):
                pass
            return True
        if key == "phase_offset":
            try:
                self.phase_offset = max(0.0, min(1.0, float(value)))
            except (TypeError, ValueError):
                pass
            return True
        if key in ("env_fade_in", "env_fade_out"):
            try:
                setattr(self, key, max(0.0, min(60.0, float(value))))
            except (TypeError, ValueError):
                pass
            return True
        if key == "env_fade":
            try:
                v = max(0.0, min(60.0, float(value)))
                self.env_fade_in = v
                self.env_fade_out = v
            except (TypeError, ValueError):
                pass
            return True
        if key == "env_curve":
            self.env_curve = str(value or "linear")
            return True
        # Algo-spezifisch: in params ablegen, ueber die Meta-Spec klemmen.
        spec = None
        meta = ALGO_META.get(self.algorithm)
        if meta:
            for s in meta.params:
                if s.key == key:
                    spec = s
                    break
        if spec is not None:
            if spec.kind == "bool":
                self.params[key] = bool(value)
            elif spec.kind == "int":
                v = int(round(float(value)))
                if spec.max > spec.min:
                    v = max(int(spec.min), min(int(spec.max), v))
                self.params[key] = v
            elif spec.kind == "float":
                v = float(value)
                if spec.max > spec.min:
                    v = max(float(spec.min), min(float(spec.max), v))
                self.params[key] = v
            else:
                self.params[key] = value
            return True
        # Unbekannter Key: dennoch in params ablegen (vorwaerts-kompatibel).
        self.params[key] = value
        return True

    def _cycle_algorithm(self, step: int) -> bool:
        """Schaltet live auf den naechsten/vorherigen Algorithmus um (APC-Probier
        To-Do #3: EINE Matrix + "Form +/-"-Pad statt ein Pad je Algorithmus).

        Es wird durch alle RgbAlgorithm-Werte rotiert; leftover params des alten
        Algorithmus sind harmlos (jeder Render-Helfer liest nur seine eigenen
        Keys mit Defaults). Die Animations-Phase laeuft bewusst weiter."""
        algos = list(RgbAlgorithm)
        try:
            i = algos.index(self.algorithm)
        except ValueError:
            i = 0
        self.algorithm = algos[(i + step) % len(algos)]
        return True

    def do_action(self, action: str, **kw) -> bool:
        """Loest eine Live-Aktion aus (Buttons der virtuellen Konsole, MIDI-Notes).
        Gibt True zurueck, wenn die Aktion bekannt war (Anforderung #14)."""
        a = str(action)
        seq = self.colors
        if a in ("add_color", "addColor"):
            seq.add(tuple(kw.get("rgb", seq.selected((255, 255, 255)))), True)
            return True
        if a in ("clear_colors", "clearColors"):
            seq.entries.clear()
            seq.active_index = 0
            return True
        if a in ("remove_color", "removeColor"):
            seq.remove(int(kw.get("index", seq.active_index)))
            return True
        if a in ("toggle_color", "toggleColor"):
            seq.toggle(int(kw.get("index", seq.active_index)))
            return True
        if a in ("next_color", "nextColor"):
            seq.next(); return True
        if a in ("prev_color", "previous_color", "prevColor", "previousColor"):
            seq.prev(); return True
        if a in ("reverse_direction", "reverseDirection"):
            self.direction = "forward" if self.direction == "reverse" else "reverse"
            return True
        if a in ("next_algorithm", "nextAlgorithm", "next_form"):
            return self._cycle_algorithm(+1)
        if a in ("prev_algorithm", "prevAlgorithm", "previous_algorithm", "prev_form"):
            return self._cycle_algorithm(-1)
        if a in ("toggle_bounce", "toggleBounce"):
            cur = self.params.get("movement", "normal")
            self.params["movement"] = "normal" if cur == "bounce" else "bounce"
            return True
        # ENG-23: freeze/unfreeze/toggle_freeze standen hier als drei nackte
        # Zuweisungen auf ``_frozen``. Sie sind in die Basisklasse gewandert —
        # nicht aus Ordnungsliebe, sondern weil sie dort etwas KOENNEN muessen,
        # das eine Zuweisung nicht kann: den Anker beim Auftauen nachziehen,
        # damit ein bus-synchroner Effekt nicht um die eingefrorene Zeit
        # springt (gemessen +4,0 Beats nach 2 s Freeze bei 120 BPM).
        if a in ("clear_live_override", "clearLiveOverride"):
            self.clear_live_override()
            return True
        if a in ("commit_live", "save_live", "saveLiveChangesToPreset"):
            self.commit_live_to_preset()
            return True
        if a in ("tap", "tap_tempo", "tapTempo"):
            try:
                from .bpm_manager import get_bpm_manager
                get_bpm_manager().tap()
                return True
            except Exception:
                return False
        # ENG-23: die drei Freeze-Aktionen beantwortet die Basisklasse fuer ALLE
        # Funktionstypen (frueher kannte sie nur die Matrix, und derselbe
        # VC-Knopf tat auf einem Chaser stumm gar nichts).
        return super().do_action(action, **kw)

    def list_actions(self) -> list[tuple[str, str]]:
        """Aktuell sinnvolle Matrix-Live-Aktionen für VC/MIDI."""
        from .rgb_matrix_meta import ALGO_META, richtung_wirkt, visible_specs

        meta = ALGO_META.get(self.algorithm)
        actions: list[tuple[str, str]] = []
        if (self.style in (MatrixStyle.RGB, MatrixStyle.RGBW)
                and meta is not None and meta.colors > 0):
            actions.extend([
                ("next_color",   "Farbe +"),
                ("prev_color",   "Farbe −"),
                ("add_color",    "+ Farbe"),
                ("toggle_color", "Farbe an/aus"),
            ])
        actions.extend([
            ("next_algorithm", "Form +"),
            ("prev_algorithm", "Form −"),
        ])
        # ENG-22: dieselbe Frage, dieselbe Antwort. Ein VC-Knopf „Richtung" auf
        # einem Bounce-Chase waere genau der Knopf, der stumm nichts tut
        # (dieselbe Klasse wie ENG-23).
        if richtung_wirkt(self.algorithm, self.params):
            actions.append(("reverse_direction", "Richtung"))
        movement = next(
            (spec for spec in visible_specs(
                self.algorithm, self.style.value, self.params
            ) if spec.key == "movement"),
            None,
        )
        if movement is not None and "bounce" in tuple(movement.options or ()):
            actions.append(("toggle_bounce", "Bounce"))
        actions.extend(self.FREEZE_ACTIONS)
        actions.extend([
            ("clear_live_override", "Reset Live"),
            ("commit_live",         "Commit"),
            ("tap",                 "Tap"),
        ])
        return actions

    # ── Live-Override-Modell (Phase 6, #17) ───────────────────────────────────
    # Die VC veraendert die laufenden Felder direkt (sofort sichtbar). Der
    # Preset-Schnappschuss erlaubt es, Live-Aenderungen wieder zu verwerfen
    # (clear_live_override) oder bewusst als neuen Preset zu uebernehmen
    # (commit_live_to_preset). Gespeichert wird die Show weiterhin nur bewusst.

    def snapshot_preset(self) -> None:
        """Merkt den aktuellen Zustand als Preset (Basis fuer clear_live_override)."""
        self._preset = self.to_dict()

    def clear_live_override(self) -> None:
        """Verwirft Live-Aenderungen und faellt auf den letzten Preset zurueck."""
        if self._preset:
            running = self._running
            step = self._step
            self.apply_dict(self._preset)
            self._running = running
            self._step = step
            from . import effect_live
            effect_live.discard_live_override_tracking(self.id)

    def commit_live_to_preset(self) -> None:
        """Uebernimmt die aktuellen (live geaenderten) Werte als neuen Preset."""
        self._preset = self.to_dict()
        from . import effect_live
        effect_live.commit_live_override(self.id)

    def shift_clock(self, seconds: float) -> None:
        """Freeze-Auftauen: eigener Show-Zeit-Anker mit (s. Function.shift_clock)."""
        self._last_tick += float(seconds)

    def modify_wirksam(self) -> bool:
        """ENG-37/ENG-38: Modify gibt es in den Stilen Dimmer, RGB und RGBW.

        Dimmer verrechnet den Dimmer, RGB/RGBW die Farbkanaele (und nur die —
        siehe ``_farb_modify``). Steht der Haken beim Stil Shutter (z. B. nach
        einem Stilwechsel), laeuft der Effekt als ganz normaler Effekt: eine
        Shutter-Stellung ist keine Menge, die sich addieren liesse."""
        return bool(getattr(self, "modify", False)) and self.style in _MODIFY_STILE

    def _dunkle_durchlassen(self) -> bool:
        """ENG-42: wirkt der Haken „dunkle Lampen durchlassen"?

        Nur im Stil Dimmer und nur beim normalen Effekt. In den anderen Stilen
        und bei Modify bleibt ein gesetzter Haken gemerkt, wirkt aber nicht
        (die Farbe kommt spaeter; ein Modify-Betrag darf sich durch den Haken
        nicht aendern, z. B. bei mehreren Zellen auf einem Geraet)."""
        return (bool(getattr(self, "dunkle_durchlassen", False))
                and self.style == MatrixStyle.DIMMER
                and not getattr(self, "modify", False))

    def _farb_modify(self) -> bool:
        """ENG-38: laeuft diese Matrix als Modify-Effekt im Stil FARBE?

        Dann schreibt ``write`` nur Farbkanaele (color_r/g/b, bei RGBW color_w)
        — nie einen Dimmer, kein Farbrad, keine eigene Helligkeits-Skalierung."""
        return (bool(getattr(self, "modify", False))
                and self.style in (MatrixStyle.RGB, MatrixStyle.RGBW))

    def _modify_kanalwahl(self) -> frozenset:
        """ENG-40: die Kanal-Attribute, auf die ein Farb-Modify ALLEIN wirkt.

        Leer = Vorgabe („Kanaele der Modify-Farbe", ENG-38). Gilt nur im
        Farb-Modify: im Stil Dimmer wird der Dimmer verrechnet, die Auswahl
        bleibt dort gemerkt, wirkt aber nicht — Farbe und Dimmer sind getrennt."""
        if not self._farb_modify():
            return _KEINE_KANALWAHL
        roh = getattr(self, "modify_channels", ())
        if not roh:
            return _KEINE_KANALWAHL
        # ENG-30: nicht in jedem Frame neu bauen. Die Menge haengt allein an
        # der Auswahl; gemerkt wird sie zusammen mit dem Objekt, aus dem sie
        # entstand. Der Editor weist bei jeder Aenderung ein NEUES Tupel zu —
        # der Identitaetsvergleich genuegt also und kostet einen Zeiger-Test.
        # Gemerkt wird nur ein Tupel: eine Liste liesse sich an Ort und Stelle
        # aendern, ohne dass der Vergleich es saehe.
        merker = getattr(self, "_kanalwahl_merker", None)
        if merker is not None and merker[0] is roh:
            return merker[1]
        from .modify import MODIFY_KANAL_ATTR, normalize_channels
        menge = frozenset(MODIFY_KANAL_ATTR[k] for k in normalize_channels(roh))
        if isinstance(roh, tuple):
            self._kanalwahl_merker = (roh, menge)
        return menge

    def to_dict(self) -> dict:
        d = super().to_dict()  # id, name, type, intensity, speed, folder
        d.update({
            "cols": self.cols, "rows": self.rows,
            "fixture_grid": self.fixture_grid,
            "head_grid": self.head_grid,       # FM-16: Pro-Kopf-Zellen ("" = Alt)
            # FM-41: Weiss-Zellen. Fehlt der Schluessel (Alt-Show ODER eine mit
            # aelterem LightOS zurueckgespeicherte Show), heisst das KEINE
            # Weiss-Zelle — die schmalere Richtung. Bewusst anders herum als
            # `head_grid`, wo ein fehlender Key „ganzes Geraet" bedeutet und
            # damit MEHR Ausgabe erzeugt: eine verlorene Weiss-Angabe darf zu
            # „leuchtet nicht" degradieren, nie zu ungewolltem Licht.
            "weiss_grid": self.weiss_grid,
            # Gruppen-Bindung (Programmer-Listen-Scope) — per Name, stabil ueber Save/Load.
            "source_group": self.source_group,
            "algorithm": self.algorithm.value,
            # Kanonisches Farbmodell (beliebig lang, aktiv/inaktiv je Farbe).
            "color_sequence": self.colors.to_list(),
            "color_active": self.colors.active_index,
            # ENG-08: explizite Dimmerwert-Sequenz (Dimmer-Chase, dimmer_cycle).
            "dimmer_sequence": self.dimmer_levels.to_list(),
            "dimmer_active": self.dimmer_levels.active_index,
            # Abgeleitet fuer Alt-Leser (Rueckwaertskompatibilitaet): erste 3 Farben.
            "color1": list(self.color1),
            "color2": list(self.color2),
            "color3": list(self.color3),
            "matrix_speed": self.matrix_speed,
            "direction": self.direction,
            "drive_intensity": self.drive_intensity,
            # Phase-3-Style-Felder
            "style": self.style.value,
            "white_amount": self.white_amount,
            "intensity_min": self.intensity_min,
            "intensity_max": self.intensity_max,
            "shutter_min": self.shutter_min,
            "shutter_max": self.shutter_max,
            # Phase-4-Parameter
            "params": self.params,
        })
        # ENG-42: nur bei gesetztem Haken speichern — Alt-Shows byte-gleich.
        if getattr(self, "dunkle_durchlassen", False):
            d["dunkle_durchlassen"] = True
        return d

    def apply_dict(self, d: dict) -> None:
        """Setzt alle editierbaren Felder aus einem Dict (in-place).

        Wird von from_dict (Konstruktion) und _save_edit (Dirty-State-Modell) genutzt,
        damit die Feld-Zuweisung nur an einer Stelle steht (DRY).
        id und Laufzustand (_running, _step, …) werden NICHT angefasst.
        """
        self.name = d.get("name", self.name)
        self.cols = d.get("cols", 8)
        self.rows = d.get("rows", 4)
        # FM-41, s. to_dict: fehlender Schluessel -> [] -> keine Weiss-Zelle.
        # Die Tupel kommen als Listen aus JSON zurueck und werden hier wieder
        # zu (fid, index) — die Zellschleife entpackt zwei Werte.
        self.weiss_grid = [tuple(x) if isinstance(x, (list, tuple)) and len(x) == 2
                           else None
                           for x in (d.get("weiss_grid") or [])]
        # None-Eintraege = Luecken; alte dichte Listen (ohne None) laden unveraendert (Migration).
        self.fixture_grid = list(d.get("fixture_grid", []))
        # FM-16: Pro-Kopf-Index je Zelle. Alt-Shows ohne den Key -> [] (= alle Zellen
        # „ganzes Fixture", byte-identisches Verhalten).
        self.head_grid = list(d.get("head_grid", []))
        # Gruppen-Bindung (Programmer-Listen-Scope). Fehlender Key (Alt-Shows) ODER
        # leerer String = ungebunden (None) -> erscheint in jeder Gruppe.
        _sg = d.get("source_group", getattr(self, "source_group", None))
        self.source_group = str(_sg) if _sg else None
        # Algorithmus + Migration alter Varianten-Namen → (Grundalgorithmus, params).
        # Legacy-Strings werden auf den neuen Enum-Wert + Default-Parameter gemappt,
        # BEVOR das Enum gebildet wird (sonst ValueError bei alten Shows, #18).
        algo_value = d.get("algorithm", "Plain")
        self._migrated_params: dict = {}
        _mapped = _LEGACY_ALGO_MAP.get(algo_value)
        if _mapped:
            algo_value, self._migrated_params = _mapped[0], dict(_mapped[1])
        try:
            self.algorithm = RgbAlgorithm(algo_value)
        except ValueError:
            self.algorithm = RgbAlgorithm.PLAIN
        # Farben: kanonisch ueber color_sequence; Alt-Shows ohne diesen Key
        # werden aus color1/2/3 geseedet (Migration zu "Sequence ueberall").
        if "color_sequence" in d:
            self.colors = ColorSequence.from_list(d.get("color_sequence") or [])
            if len(self.colors) == 0:
                self.colors = ColorSequence([(255, 0, 0), (0, 0, 255), (0, 255, 0)])
        else:
            self.colors = ColorSequence([
                tuple(d.get("color1", [255, 0, 0])),
                tuple(d.get("color2", [0, 0, 255])),
                tuple(d.get("color3", [0, 255, 0])),
            ])
        try:
            self.colors.active_index = int(d.get("color_active", 0))
        except (TypeError, ValueError):
            self.colors.active_index = 0
        # ENG-08: Dimmerwert-Sequenz; Alt-Shows ohne Key bekommen den Default.
        if "dimmer_sequence" in d:
            self.dimmer_levels = DimmerSequence.from_list(d.get("dimmer_sequence") or [])
            if len(self.dimmer_levels) == 0:
                self.dimmer_levels = DimmerSequence([255, 128, 64])
        else:
            self.dimmer_levels = DimmerSequence([255, 128, 64])
        try:
            self.dimmer_levels.active_index = int(d.get("dimmer_active", 0))
        except (TypeError, ValueError):
            self.dimmer_levels.active_index = 0
        # Animationsrate: neuer Key "matrix_speed"; Alt-Shows hatten "speed".
        self.matrix_speed = float(d.get("matrix_speed", d.get("speed", 1.0)))
        self.direction = d.get("direction", "forward")
        # F-17: Layer-Prioritaet (Function-Basisfeld) auch im Draft-Roundtrip
        # (_save_edit -> apply_dict) erhalten — apply_dict laedt sonst keine
        # Basisfelder. Default = aktueller Wert bzw. 0 (alt-kompatibel).
        try:
            self.priority = int(d.get("priority", getattr(self, "priority", 0)))
        except (TypeError, ValueError):
            self.priority = 0
        # ENG-37: Modify-Kennzeichnung im Draft-/Preset-Roundtrip. to_dict laesst
        # die Schluessel bei Vorgabewerten WEG — ein fehlender Schluessel heisst
        # hier deshalb „Vorgabe", nicht „aktuellen Wert behalten" (sonst bliebe
        # ein im Editor entfernter Haken beim Speichern stehen).
        from .modify import (normalize_channels, normalize_mode,
                             normalize_strength)
        self.modify = bool(d.get("modify", False))
        self.modify_mode = normalize_mode(d.get("modify_mode", "add"))
        self.modify_strength = normalize_strength(d.get("modify_strength", 100))
        # ENG-40: Kanalwahl. Fehlt der Schluessel -> Vorgabe (leer).
        self.modify_channels = normalize_channels(d.get("modify_channels"))
        # ARC-04: Hüllkurven-Zeiten ebenfalls im Draft-Roundtrip erhalten.
        try:
            self.env_fade_in = max(0.0, float(d.get("env_fade_in",
                                                    getattr(self, "env_fade_in", 0.0))))
            self.env_fade_out = max(0.0, float(d.get("env_fade_out",
                                                     getattr(self, "env_fade_out", 0.0))))
        except (TypeError, ValueError):
            self.env_fade_in = self.env_fade_out = 0.0
        self.env_curve = str(d.get("env_curve",
                                   getattr(self, "env_curve", "linear")) or "linear")
        # Tempo-Sync-Felder gehoeren ebenfalls zur Function-Basis. Der Matrix-
        # Editor erzeugt seinen Draft via from_dict(to_dict()); ohne diesen
        # Roundtrip verlor der Draft die Bus-Bindung und blieb faelschlich dirty.
        self.tempo_bus_id = str(d.get(
            "tempo_bus_id", getattr(self, "tempo_bus_id", "")) or "")
        try:
            self.tempo_multiplier = float(d.get(
                "tempo_multiplier", getattr(self, "tempo_multiplier", 1.0)))
        except (TypeError, ValueError):
            self.tempo_multiplier = 1.0
        try:
            self.phase_offset = float(d.get(
                "phase_offset", getattr(self, "phase_offset", 0.0)))
        except (TypeError, ValueError):
            self.phase_offset = 0.0
        self.sync_group = str(d.get(
            "sync_group", getattr(self, "sync_group", "")) or "")
        # UI-80: „Beim Start am Takt ausrichten" hat im Matrix-Editor einen
        # Haken, wurde hier aber nicht uebernommen — der Entwurf fiel auf den
        # Vorgabewert zurueck (Aenderungs-Hinweis ohne Aenderung), und ein im
        # Editor umgestellter Haken kam beim Speichern nie in der Matrix an.
        self.align_on_start = bool(d.get(
            "align_on_start", getattr(self, "align_on_start", True)))
        # ★ BEWUSST NICHT hier: ``speed``, ``intensity`` und ``folder`` der
        # Function-Basis. Tempo- und Helligkeits-Master setzen VC-Regler am
        # LAUFENDEN Effekt, den Ordner die Bibliothek — der Editor bearbeitet
        # keins davon. Uebernaehme apply_dict sie, schriebe „Speichern" im Editor
        # den Stand von beim Oeffnen zurueck und setzte ein inzwischen bewegtes
        # Regler-Tempo zurueck. Beim Laden einer Show stellt sie der
        # FunctionManager her (eine Stelle fuer alle Funktionstypen).
        # drive_intensity: R1-Default True fuer Alt-Shows (ohne Key) bleibt hell.
        self.drive_intensity = bool(d.get("drive_intensity", True))
        # Phase-3-Style-Felder (Default RGB damit Alt-Shows unveraendert bleiben).
        self.style = MatrixStyle(d.get("style", "RGB"))
        self.white_amount = int(d.get("white_amount", 100))
        self.intensity_min = int(d.get("intensity_min", 0))
        self.intensity_max = int(d.get("intensity_max", 255))
        self.shutter_min = int(d.get("shutter_min", 0))
        self.shutter_max = int(d.get("shutter_max", 255))
        # ENG-42: fehlender Schluessel = Vorgabe (aus), wie bei ``modify`` —
        # sonst bliebe ein im Editor entfernter Haken beim Speichern stehen.
        self.dunkle_durchlassen = bool(d.get("dunkle_durchlassen", False))
        # Parameter: gespeicherte params + Migrations-Defaults (setdefault, damit
        # explizit gespeicherte Werte Vorrang vor den Migrations-Defaults haben).
        self.params = dict(d.get("params", {}))
        for _k, _v in getattr(self, "_migrated_params", {}).items():
            self.params.setdefault(_k, _v)
        self._migrated_params = {}
        # WP-4/Abschnitt 5: Chase-"Schweif" (fade 0..1) -> "After Fade" (% 0..100).
        # Eindeutige Migration: nur CHASE, nur wenn after_fade noch fehlt — so
        # bleiben Alt-Shows kompatibel (Testfall 17) und es gibt keine Doppeldeutung.
        if (self.algorithm == RgbAlgorithm.CHASE
                and "after_fade" not in self.params and "fade" in self.params):
            try:
                self.params["after_fade"] = max(0.0, min(100.0, float(self.params["fade"]) * 100.0))
            except (TypeError, ValueError):
                self.params["after_fade"] = 30.0
            self.params.pop("fade", None)
        # #5: Param-Key-Disambiguierung — eigene Keys pro Algorithmus, damit kein
        # geteilter Key beim Algo-Wechsel durchblutet. Alt-Shows speicherten den
        # alten (geteilten) Key; hier auf den neuen umziehen, wenn der neue fehlt.
        # (Die Renderer lesen zusaetzlich mit Fallback auf den alten Key, falls die
        # params per API direkt gesetzt wurden und nie durch apply_dict liefen.)
        _key_migration = {
            RgbAlgorithm.PINWHEEL:  (("segment_count", "runner_count"),),
            RgbAlgorithm.RAINBOW:   (("hue_spread", "spread"),
                                     ("rainbow_movement", "movement")),
            RgbAlgorithm.COLORFADE: (("crossfade_hold", "hold"),),
            RgbAlgorithm.FILL:      (("fixture_fade", "fade"),),
        }
        for _new_key, _old_key in _key_migration.get(self.algorithm, ()):
            if _new_key not in self.params and _old_key in self.params:
                self.params[_new_key] = self.params.pop(_old_key)

    @classmethod
    def from_dict(cls, d: dict) -> "RgbMatrixInstance":
        m = cls(name=d.get("name", "RGB Matrix"), fid=d.get("id"))
        m.apply_dict(d)
        m.snapshot_preset()   # Phase 6: Basis fuer Live-Override-Rueckfall
        return m
