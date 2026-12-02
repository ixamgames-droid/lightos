"""Matrix View — GUI for LED grid effects (RGB/RGBW/Dimmer/Shutter)."""
from __future__ import annotations
from src.ui.touch_keyboard import touch_hoehe, touch_schrift  # UI-119 (C-14)
from src.ui.touch_keyboard import is_touch_mode  # UI-139
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
                                QListWidget, QListWidgetItem, QPushButton, QGroupBox,
                                QFormLayout, QDoubleSpinBox, QSpinBox,
                                QComboBox, QLineEdit, QLabel, QScrollArea,
                                QColorDialog, QFrame, QSlider, QCheckBox, QDialog,
                                QGridLayout, QMessageBox)
from PySide6.QtCore import Qt, QTimer, QRect, Signal
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush
from src.core.engine.rgb_matrix import (RgbMatrixInstance, RgbAlgorithm, MatrixStyle,
                                        Color, is_gap, _MODIFY_STILE)
from src.core.engine.rgb_matrix_meta import ALGO_META
from src.core.engine.modify import (MODIFY_LABELS, MODIFY_MODES, MODIFY_KANAELE,
                                    MODIFY_KANAL_LABELS, ist_modify,
                                    normalize_channels, normalize_mode,
                                    vorschau_mischen)
from src.ui.virtualconsole.vc_effect_meta import option_label
from src.ui.widgets.select_all_spinbox import SelectAllSpinBox
from src.ui.widgets.modify_zeichen import MODIFY_VORSCHAU_RGB, MODIFY_ZEICHEN
from src.ui.widgets.color_sequence_editor import ColorSequenceField
from src.ui.widgets.dimmer_sequence_editor import DimmerSequenceField
from src.ui.weak_slots import weak_slot, weak_slot_fwd
from src.ui.widgets.stufe_auswahl import StufeAuswahl, stufen_melder
from src.ui.head_cell_colors import (
    fixture_cell_color, head_count_suffix, head_counts,
)
from src.ui import dialog_hilfe
from src.ui.abbau import abbau_still

# FM-85 (4): deutsche Anzeigenamen der Algorithmen. NUR Anzeige — gespeichert
# wird weiter der Enum-Wert (``RgbAlgorithm.value``), alte Shows laden unveraendert.
ALGO_ANZEIGE = {
    RgbAlgorithm.PLAIN: "Einfarbig",
    RgbAlgorithm.WIPE: "Wischen",
    RgbAlgorithm.WAVE: "Welle",
    RgbAlgorithm.GRADIENT: "Farbverlauf",
    RgbAlgorithm.RAINBOW: "Regenbogen",
    RgbAlgorithm.FILL: "Füllen",
    RgbAlgorithm.RANDOM: "Zufall",
    RgbAlgorithm.COLORFADE: "Farbüberblendung",
    RgbAlgorithm.SINEPLASMA: "Plasma (Sinus)",
}


def algo_anzeige(algo) -> str:
    """Anzeigename eines Algorithmus (FM-85)."""
    try:
        algo = RgbAlgorithm(algo)
    except ValueError:
        return str(algo)
    return ALGO_ANZEIGE.get(algo, algo.value)


class _AlgoCombo(QComboBox):
    """FM-85 (4): zeigt deutsche Namen, haelt als Daten den gespeicherten
    Schluessel. ``wert()`` liefert den Schluessel; ``setCurrentText`` nimmt
    Schluessel ODER Anzeigename (Aufrufer und Tests setzen den Schluessel)."""

    wertGeaendert = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.currentIndexChanged.connect(
            lambda _i: self.wertGeaendert.emit(self.wert()))

    def wert(self) -> str:
        d = self.currentData()
        return d if isinstance(d, str) else self.currentText()

    def setCurrentText(self, text: str) -> None:  # noqa: N802 (Qt-Name)
        i = self.findData(text)
        if i < 0:
            i = self.findText(text)
        if i >= 0:
            self.setCurrentIndex(i)


# UI-12 / ENG-08 / #6: Parameter, die NICHT mehr dynamisch im "Bewegung &
# Parameter"-Block erscheinen, sondern als feste Bedienelemente in der "Farben"-
# Gruppe leben (direkt beim jeweiligen Sequence-Editor / Farb-Cycle-Schalter).
# Sie werden aus visible_specs heraus-gefiltert, damit sie nicht doppelt auftauchen.
# color_order/color_interval ziehen mit color_cycle in die Farben-Gruppe um, damit
# alle Farb-Sequenz-Steuerungen beieinander stehen (statt verstreut im Bewegungs-
# Block). engineseitig (list_params/VC) bleiben sie unveraendert verfuegbar.
#: UI-139 (Klick-Test 16.11.2026, Fund 6): Listen-Knoepfe am Finger.
MATRIX_KNOPF_TOUCH = 44

_PROMOTED_PARAM_KEYS = frozenset({"color_cycle", "dimmer_cycle",
                                  "color_order", "color_interval",
                                  # ENG-37: Schrittweite des Lauflichts — festes
                                  # Feld neben der Richtung, nur ein-/ausgeblendet.
                                  "runner_step"})


# Entscheidung des Betreibers (ENG-37/38): der Schweif gehoert zum Effekt und
# wird mit verrechnet; der Haken „Modify-Effekt" stellt ihn nicht um. Der Satz
# steht am Haken und — bei gesetztem Haken — am Feld „Schweif (%)“.
_SCHWEIF_HINWEIS_MODIFY = (
    "Bei einem Modify-Effekt zieht auch der Schweif die Veränderung nach. "
    "Für einen scharfen Läufer den Schweif auf 0 % stellen.")


# ENG-40: Vorschau-Farbe je angekreuztem Kanal eines Farb-Modify. Mehrere
# Kanaele mischen sich additiv (Rot + Blau = Magenta), je Anteil bei 255 gekappt.
_MODIFY_KANAL_FARBE = {
    "r": (255, 0, 0), "g": (0, 255, 0), "b": (0, 0, 255),
    "w": (255, 255, 255), "a": (255, 160, 0), "uv": (140, 0, 255),
}


def modify_kanal_vorschaufarbe(kanaele) -> tuple[int, int, int]:
    """Mischfarbe der angekreuzten Kanaele fuer die Vorschau (volle Helligkeit)."""
    r = g = b = 0
    for k in normalize_channels(kanaele):
        fr, fg, fb = _MODIFY_KANAL_FARBE[k]
        r, g, b = r + fr, g + fg, b + fb
    return (min(255, r), min(255, g), min(255, b))


def _show_laedt() -> bool:
    """UI-84: wird gerade eine Show geladen (``AppState.show_wird_geladen``)?
    Dann folgt der Editor der Auswahl NICHT mit Zuweisung — das Laden setzt
    die Auswahl nur als Nebenwirkung neu."""
    try:
        from src.core.app_state import get_state
        return bool(get_state().laedt_show())
    except Exception:
        return False


def _viz_modell(fixture) -> str:
    """Render-Modell eines gepatchten Geraets — lokal importiert wie alle
    app_state-Zugriffe dieser Datei (Zyklus Views <-> app_state)."""
    try:
        from src.core.app_state import viz_model_for
        return viz_model_for(fixture) or ""
    except Exception:
        return ""


def _grundbild_aus_state():
    """ENG-37: ``(Grundbild, Geraeteliste)`` fuer die gemischte Vorschau aus
    dem laufenden AppState — nur, wenn es ihn schon gibt (die Vorschau legt
    keinen an). Fordert das Grundbild beim Renderer im Takt nach. ``None``,
    solange keines vorliegt (z. B. Renderer laeuft nicht)."""
    try:
        import src.core.app_state as _A
        st = getattr(_A, "_state", None)
        if st is None:
            return None
        st.grundbild_anfordern()
        gb = st.grundbild()
        if not gb:
            return None
        return gb, (getattr(st, "_patch_cache", None) or [])
    except Exception:
        return None


class MatrixPreview(QWidget):
    """Live LED grid preview.

    Zeigt die GERENDERTEN Effektfarben — das ist ihr Zweck, deshalb wird die
    Zellfarbe nie durch etwas anderes ersetzt. Fuer „welche Zelle gehoert zu
    welchem Geraet/Kopf" (das Problem, das FM-HEADLAYOUT Slice 4 im Gruppen-
    Editor mit Farbe geloest hat) gibt es das **Zuordnungs-Overlay**: ein duenner
    Rahmen je Zelle in derselben Farbsprache — Farbton je Geraet, Helligkeit je
    Kopf, aus ``src.ui.head_cell_colors`` und damit garantiert identisch zum
    Gruppen-Editor. Der Rahmen liegt UEBER der Effektfarbe, nimmt ihr also nichts."""

    def modify_eckentext(self) -> str:
        """Text in der Ecke der Vorschau: Zeichen der Betriebsart (ENG-37) und,
        bei getroffener Kanalwahl im Farb-Modify, die betroffenen Kanaele
        (ENG-40). Leer, wenn der Effekt kein Modify-Effekt ist."""
        m = getattr(self, "_matrix", None)
        mw = getattr(m, "modify_wirksam", None)
        if mw is None or not mw():
            return ""
        # Zeichen aus derselben Quelle wie Taste/Fader (modify_zeichen) — auch
        # „◐" fuer Abdunkeln (Entscheidung Projektinhaber 19.10.2026).
        _art = normalize_mode(getattr(m, "modify_mode", "add"))
        text = MODIFY_ZEICHEN[_art]
        if getattr(m, "style", None) in (MatrixStyle.RGB, MatrixStyle.RGBW):
            kan = normalize_channels(getattr(m, "modify_channels", ()))
            if kan:
                text += " nur " + ", ".join(MODIFY_KANAL_LABELS[k] for k in kan)
        return text

    def __init__(self, parent=None):
        super().__init__(parent)
        self._matrix: RgbMatrixInstance | None = None
        self._grid: list[Color] = []
        self._show_assignment = False
        self._labels: dict = {}
        self._models: dict = {}          # FM-14b: fid -> Render-Modell
        # ENG-37: gemischte Vorschau eines Modify-Effekts — Grundbild (was
        # darunter laeuft) plus Modify, verrechnet nach der Regel des
        # Renderers. Vorgabe an; ``None`` = nichts zu mischen (dann „nur
        # Modify" wie bisher). Die Quelle ist austauschbar (Tests).
        self._gemischt = True
        self._misch: list | None = None
        self._grundbild_quelle = _grundbild_aus_state
        self.setFixedSize(240, 160)
        self.setStyleSheet("background:#0d1117; border:1px solid #21262d; border-radius:4px;")
        self.setMouseTracking(True)          # Tooltip ohne Klick

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(50)

    def set_matrix(self, m: RgbMatrixInstance | None):
        self._matrix = m
        self._grid = []
        self._misch = None

    def set_gemischt(self, on: bool):
        """Umschalter „gemischt" / „nur Modify" (ENG-37)."""
        self._gemischt = bool(on)
        self._misch = self.gemischte_zellen()
        self.update()

    def gemischte_zellen(self) -> list | None:
        """ENG-37: je Zelle, was am Ende herauskommt — das Grundbild mit dem
        Modify-Effekt verrechnet (``modify.vorschau_mischen``, dieselbe Regel
        wie der Renderer), abgelesen an den Kanaelen der Zelle. ``None``, wenn
        nicht gemischt wird: kein Modify-Effekt, Umschalter auf „nur Modify“
        oder (noch) kein Grundbild vom Renderer."""
        m = self._matrix
        if not self._gemischt or m is None or not ist_modify(m):
            return None
        quelle = self._grundbild_quelle() if self._grundbild_quelle else None
        if not quelle:
            return None
        grundbild, patch = quelle
        try:
            ergebnis = vorschau_mischen(m, grundbild, patch)
            if ergebnis is None:
                return None
            zellen = m.zellen_ablesen(ergebnis, patch)
        except Exception:
            return None
        return zellen if any(z is not None for z in zellen) else None

    # ── Zuordnung (FM-HEADLAYOUT: Geraet/Kopf je Zelle) ───────────────────────

    def set_assignment_visible(self, on: bool):
        self._show_assignment = bool(on)
        self.update()

    def set_labels(self, labels: dict, models: dict | None = None):
        """fid -> Anzeigename (fuer Tooltip/Legende).

        ``models`` (FM-14b) ist fid -> Render-Modell und entscheidet, wie eine
        Kopf-Zelle heisst: am Pixel-Kopf ist Kopf 0 die GRUNDFARBE und Kopf N
        das Pixel N. Ohne Angabe bleibt es bei „Kopf N" (Bestandsverhalten) —
        die Vorschau haelt nur fids, das Modell muss von aussen kommen."""
        self._labels = dict(labels or {})
        self._models = dict(models or {})

    def fid_order(self) -> list:
        """Basis-fids in Raster-Reihenfolge, dedupliziert — die Reihenfolge, aus
        der ``fixture_cell_color`` seinen Farb-Index zieht.

        Der Matrix-Index ist ``row * cols + col``, also zeilenweise — dieselbe
        Ordnung wie ``group_cells.base_fids_in_grid_order`` (sortiert nach
        Zeile, dann Spalte). Nur so stimmen die Toene zwischen Gruppen-Editor und
        Matrix-Vorschau ueberein. Luecken zaehlen nicht mit (via ``is_gap``, EINE
        Luecken-Quelle)."""
        m = self._matrix
        if m is None:
            return []
        grid = list(getattr(m, "fixture_grid", []) or [])
        out: list = []
        for idx, fid in enumerate(grid):
            if is_gap(grid, idx):
                # FM-41: eine Weiss-Zelle ist in `fixture_grid` eine Luecke,
                # traegt ihr Geraet aber sehr wohl bei — sonst fehlt es in der
                # Legende und bekommt keinen eigenen Farbton.
                _w = self._weiss_at(idx)
                if _w and _w[0] not in out:
                    out.append(_w[0])
                continue
            try:
                f = int(fid)
            except (TypeError, ValueError):
                continue
            if f not in out:
                out.append(f)
        return out

    def _weiss_at(self, idx: int):
        """``(fid, segment)`` der Weiss-Zelle ``idx``, sonst ``None`` (FM-41).

        Die Weiss-Achse liegt bewusst NEBEN ``fixture_grid`` (dort ist die Zelle
        eine Luecke), damit kein unbelehrter Konsument sie falsch deutet. Die
        Vorschau ist aber ein Konsument, der es WISSEN muss — sonst zeichnet und
        beschriftet sie eine gefahrene Zelle als „Luecke (kein Geraet)"."""
        wg = list(getattr(self._matrix, "weiss_grid", []) or [])
        if 0 <= idx < len(wg):
            e = wg[idx]
            if isinstance(e, (tuple, list)) and len(e) == 2:
                try:
                    return int(e[0]), int(e[1])
                except (TypeError, ValueError):
                    return None
        return None

    def _head_at(self, idx: int):
        hg = list(getattr(self._matrix, "head_grid", []) or [])
        if 0 <= idx < len(hg) and hg[idx] is not None:
            try:
                return int(hg[idx])
            except (TypeError, ValueError):
                return None
        return None

    def cell_index_at(self, pos) -> int | None:
        """Bildschirmpunkt -> Zellindex (oder ``None`` ausserhalb). Spiegelt exakt
        die Geometrie aus ``paintEvent`` — Hit-Test und Malen duerfen nie
        auseinanderlaufen (VCB-26-Klasse)."""
        m = self._matrix
        if m is None or not m.cols or not m.rows:
            return None
        cell_w = (self.width() - 10) / m.cols
        cell_h = (self.height() - 10) / m.rows
        if cell_w <= 0 or cell_h <= 0:
            return None
        col = int((pos.x() - 5) // cell_w)
        row = int((pos.y() - 5) // cell_h)
        if not (0 <= col < m.cols and 0 <= row < m.rows):
            return None
        return row * m.cols + col

    def assignment_text(self, idx) -> str:
        """Tooltip-Text einer Zelle: „Gerät … · Kopf N" bzw. „Lücke". Leer, wenn
        die Zelle nicht existiert oder noch keine Geraete zugewiesen sind."""
        m = self._matrix
        if m is None or idx is None:
            return ""
        grid = list(getattr(m, "fixture_grid", []) or [])
        if not grid:
            return ""
        if idx < 0 or idx >= (m.cols * m.rows):
            return ""
        if is_gap(grid, idx):
            # FM-41: erst pruefen, ob dort ein WEISS-Segment sitzt. Es wird
            # gefahren; „Luecke" waere schlicht falsch.
            _w = self._weiss_at(idx)
            if _w:
                _name = self._labels.get(_w[0]) or f"Fixture {_w[0]}"
                return f"{_name} · Weiß-Segment {_w[1] + 1}"
            return "Lücke (kein Gerät)"
        try:
            fid = int(grid[idx])
        except (TypeError, ValueError, IndexError):
            return ""
        name = self._labels.get(fid) or f"Fixture {fid}"
        head = self._head_at(idx)
        if head is None:
            return str(name)
        from src.core.app_state import head_label_for_model
        return f"{name} · {head_label_for_model(self._models.get(fid, ''), head)}"

    def mouseMoveEvent(self, event):
        self.setToolTip(self.assignment_text(self.cell_index_at(event.position().toPoint())))
        super().mouseMoveEvent(event)

    def _tick(self):
        if self._matrix is None:
            return
        # VIZ-70: unsichtbar (anderer Reiter, Fenster minimiert) nichts tun —
        # der Dauer-Takt lief sonst im UI-Thread weiter; der naechste Takt nach
        # dem Einblenden holt den Stand nach.
        if not self.isVisible() or self.window().isMinimized():
            return
        # Vorschau treibt die Phase selbst (Draft laeuft nicht im Manager).
        self._matrix._step = (
            getattr(self._matrix, "_step", 0.0)
            + float(getattr(self._matrix, "matrix_speed", 1.0)) * 0.05
        )
        self._grid = self._matrix.preview_pixels()
        self._misch = self.gemischte_zellen()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0d1117"))
        if self._matrix is None or not self._grid:
            p.setPen(QColor("#30363d"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Keine Matrix")
            p.end()
            return
        cols = self._matrix.cols
        rows = self._matrix.rows
        cell_w = (self.width() - 10) / cols
        cell_h = (self.height() - 10) / rows
        grid_assign = self._matrix.fixture_grid
        modify_art = None
        _mw = getattr(self._matrix, "modify_wirksam", None)
        if _mw is not None and _mw():
            modify_art = normalize_mode(getattr(self._matrix, "modify_mode", "add"))
        # ENG-38: ein Farb-Modify zeigt seine ECHTEN Farben (das ist der Betrag
        # je Farbkanal); die Betriebsart steht als Zeichen in der Ecke,
        # Abdunkeln bleibt schraffiert.
        modify_farbe = modify_art is not None and getattr(
            self._matrix, "style", None) in (MatrixStyle.RGB, MatrixStyle.RGBW)
        # ENG-40: mit Kanalwahl zeigt die Vorschau, WELCHE Kanaele betroffen
        # sind — die Zelle in der Mischfarbe der angekreuzten Kanaele, so hell
        # wie der Betrag; die Namen stehen neben dem Zeichen der Betriebsart.
        modify_kanaele = (normalize_channels(getattr(
            self._matrix, "modify_channels", ())) if modify_farbe else ())
        kanal_farbe = modify_kanal_vorschaufarbe(modify_kanaele)
        for row in range(rows):
            for col in range(cols):
                idx = row * cols + col
                if idx >= len(self._grid):
                    break
                x = int(5 + col * cell_w)
                y = int(5 + row * cell_h)
                w = max(1, int(cell_w) - 1)
                h = max(1, int(cell_h) - 1)
                if is_gap(grid_assign, idx):
                    # Luecke: sichtbar leer (kein Licht/keine Farbe), klar von einem
                    # dunklen echten Pixel unterscheidbar (gepunkteter Rahmen + Schraege).
                    p.fillRect(x, y, w, h, QColor("#0d1117"))
                    p.setPen(QPen(QColor("#30363d"), 1, Qt.PenStyle.DotLine))
                    p.drawRect(x, y, w - 1, h - 1)
                    p.drawLine(x, y, x + w - 1, y + h - 1)
                    continue
                r, g, b = self._grid[idx]
                _mz = (self._misch[idx] if (modify_art is not None and self._misch
                                            and idx < len(self._misch)) else None)
                if _mz is not None:
                    # ENG-37: gemischt — so sieht die Lampe am Ende aus.
                    p.fillRect(x, y, w, h, QColor(*_mz))
                    continue
                if modify_kanaele:
                    _lvl = max(r, g, b) / 255.0
                    r, g, b = (int(kanal_farbe[0] * _lvl),
                               int(kanal_farbe[1] * _lvl),
                               int(kanal_farbe[2] * _lvl))
                if modify_art is None:
                    p.fillRect(x, y, w, h, QColor(r, g, b))
                elif modify_farbe:
                    if modify_art == "dim":
                        p.fillRect(x, y, w, h, QColor("#0d1117"))
                        p.fillRect(x, y, w, h, QBrush(
                            QColor(r, g, b), Qt.BrushStyle.BDiagPattern))
                    else:
                        p.fillRect(x, y, w, h, QColor(r, g, b))
                else:
                    # ENG-37: Modify allein, nach Art eingefaerbt (Betrag = Helligkeit).
                    lvl = max(r, g, b) / 255.0
                    # ENG-37-B: Farben aus EINER Quelle (modify_zeichen) — die
                    # Konsole zeigt das Zeichen der Betriebsart in denselben.
                    vr, vg, vb = MODIFY_VORSCHAU_RGB[modify_art]
                    if modify_art in ("add", "sub"):
                        p.fillRect(x, y, w, h, QColor(
                            int(vr * lvl), int(vg * lvl), int(vb * lvl)))
                    else:
                        p.fillRect(x, y, w, h, QColor("#0d1117"))
                        p.fillRect(x, y, w, h, QBrush(
                            QColor(int(vr * lvl), int(vg * lvl), int(vb * lvl)),
                            Qt.BrushStyle.BDiagPattern))
        if modify_art is not None:
            p.setPen(QColor("#e6edf3"))
            p.drawText(8, 18, self.modify_eckentext())
            if self._misch is not None:
                p.drawText(8, self.height() - 8, "gemischt")
        # Zuordnungs-Overlay ZULETZT und nur als Rahmen: die Effektfarbe darunter
        # bleibt vollstaendig sichtbar (sie ist der Zweck der Vorschau).
        if self._show_assignment:
            self._paint_assignment(p, cols, rows, cell_w, cell_h, grid_assign)
        p.end()

    def _paint_assignment(self, p, cols, rows, cell_w, cell_h, grid_assign):
        """Identitaets-Rahmen je Zelle in der Slice-4-Farbsprache (Farbton je
        Geraet, Helligkeit je Kopf) — EINE Farbquelle mit dem Gruppen-Editor.

        Zusaetzlich die Kopfnummer, aber nur wenn die Zelle gross genug ist:
        bei einer 32x32-Matrix sind Zellen wenige Pixel breit, dort waere Text
        unleserlicher Matsch."""
        if not grid_assign:
            return
        order = self.fid_order()
        if not order:
            return
        font = QFont()
        font.setPixelSize(9)
        p.setFont(font)
        for row in range(rows):
            for col in range(cols):
                idx = row * cols + col
                if is_gap(grid_assign, idx):
                    continue
                try:
                    fid = int(grid_assign[idx])
                except (TypeError, ValueError, IndexError):
                    continue
                head = self._head_at(idx)
                x = int(5 + col * cell_w)
                y = int(5 + row * cell_h)
                w = max(1, int(cell_w) - 1)
                h = max(1, int(cell_h) - 1)
                p.setPen(QPen(fixture_cell_color(fid, head, order), 2))
                p.drawRect(x + 1, y + 1, max(1, w - 3), max(1, h - 3))
                if head is not None and w >= 16 and h >= 14:
                    p.setPen(QColor("#ffffff"))
                    p.drawText(x + 3, y + 11, str(head + 1))


class ColorButton(QPushButton):
    """Button that shows a color swatch and opens color dialog."""

    def __init__(self, color: Color, parent=None):
        super().__init__(parent)
        self._color = color
        self.setFixedSize(40, 24)
        self._update_style()
        self.clicked.connect(self._pick)

    def _update_style(self):
        r, g, b = self._color
        self.setStyleSheet(f"background: rgb({r},{g},{b}); border:1px solid #30363d; border-radius:3px;")

    def _pick(self):
        c = QColorDialog.getColor(QColor(*self._color), self, "Farbe wählen")
        if c.isValid():
            self._color = (c.red(), c.green(), c.blue())
            self._update_style()
            self.color_changed(self._color)

    def color_changed(self, color: Color):
        pass

    @property
    def color(self) -> Color:
        return self._color


class RgbMatrixView(QWidget):
    """RGB Matrix manager."""

    def __init__(self, parent=None, follow_selection: bool = False):
        super().__init__(parent)
        # SSOT seit dem Umbau: RGB-Matrizen sind echte Funktionen im
        # FunctionManager (RGBMatrix-Typ). Beide RgbMatrixView-Instanzen
        # (Programmer-Seite + Sub-Tab) lesen denselben Manager.
        from src.core.engine.function_manager import get_function_manager
        self._fm = get_function_manager()
        # _saved = echte Instanz im FunctionManager (gespeichert/laufend).
        # _current = Draft (Arbeitskopie) der aktuell editierten Matrix.
        self._saved: RgbMatrixInstance | None = None
        self._current: RgbMatrixInstance | None = None
        # Guard: True während _load_ui die Widgets aus dem Draft befüllt —
        # verhindert, dass Widget-Signale die Werte zurück in den (frisch
        # erzeugten) Draft schreiben (sonst erbt die Matrix die alten Werte der
        # zuvor angezeigten Matrix und gilt sofort als „geändert").
        self._loading = False
        # Einbettungs-Modus: die Matrix folgt automatisch der Programmer-Auswahl,
        # statt dass man hier separat Geräte zuweist (siehe R3-Fix).
        self._follow_selection = follow_selection
        # UI-91: id der Matrix, die in DIESEM Editor frisch mit „+ Neu" angelegt
        # wurde und deshalb der Programmer-Auswahl folgt — bis sie gespeichert,
        # eine andere Zeile gewaehlt oder der Reiter verlassen wird. Jede andere
        # Matrix aendert ihr Raster nur ueber „Auswahl übernehmen".
        self._folgt_id: int | None = None
        self._setup_ui()
        self._connect_sync()
        self._rebuild_from_state()
        if follow_selection:
            self._enable_follow_selection()

    @property
    def _instances(self) -> list[RgbMatrixInstance]:
        """Aktuelle RGB-Matrizen aus dem FunctionManager (Reihenfolge stabil)."""
        from src.core.engine.function import FunctionType
        return [f for f in self._fm.all()
                if f.function_type == FunctionType.RGBMatrix]

    def _group_context(self):
        """(Name der aktiven Gruppe, set ALLER Gruppen-Namen) fuer die Listen-
        Filterung im Programmer-Folgemodus.

        Die Bindung der Matrizen erfolgt per Gruppen-NAME (stabil ueber Show-
        Save/Load — DB-ids aendern sich beim Neuladen). Liefert (None, set()),
        wenn keine Gruppe aktiv ist oder kein Show-Engine vorhanden ist."""
        try:
            from src.core.app_state import get_state
            state = get_state()
            gid = state.get_selected_group_id()
            eng = getattr(state, "_show_engine", None)
            if eng is None:
                return None, set()
            from sqlalchemy import select
            from sqlalchemy.orm import Session
            from src.core.database.models import FixtureGroup
            with Session(eng) as s:
                names = {g.name for g in s.execute(select(FixtureGroup)).scalars().all()}
                cur = None
                if gid is not None:
                    g = s.get(FixtureGroup, gid)
                    cur = g.name if g is not None else None
            return cur, names
        except Exception:
            return None, set()

    def _visible_instances(self) -> list[RgbMatrixInstance]:
        """Die im aktuellen Kontext anzuzeigenden Matrizen.

        - Bibliothek (kein Folgemodus): ALLE Matrizen.
        - Programmer (Folgemodus) mit aktiver Gruppe: nur Matrizen DIESER Gruppe
          plus ungebundene (source_group=None) und „verwaiste" (Gruppe existiert
          nicht mehr, z. B. nach Umbenennen) — die erscheinen ueberall, damit nie
          ein Effekt unsichtbar „verloren" geht.
        - Folgemodus ohne aktive Gruppe (lose Auswahl): ALLE Matrizen (Alt-Verhalten)."""
        insts = self._instances
        if not self._follow_selection:
            return insts
        gname, known = self._group_context()
        if gname is None:
            return insts
        out = []
        for m in insts:
            sg = getattr(m, "source_group", None) or None
            if sg is None or sg not in known:   # ungebunden ODER verwaist -> ueberall
                out.append(m)
            elif sg == gname:                   # genau dieser Gruppe zugeordnet
                out.append(m)
        return out

    # ── FM-HEADLAYOUT: Zuordnung Gerät/Kopf in der Vorschau ───────────────────

    def _sync_preview(self, m):
        """EINZIGE Naht, die die Vorschau umschaltet — sie zieht Legende und
        head_mode-Hinweis gleich mit. Sechs Stellen riefen vorher direkt
        ``_preview.set_matrix``; jede neue Stelle würde die Zusatz-Anzeigen sonst
        stillschweigend stale lassen."""
        self._preview.set_matrix(m)
        self._update_assignment_ui()

    def _on_assignment_toggled(self, on):
        self._preview.set_assignment_visible(bool(on))
        self._update_assignment_ui()

    def _patched_by_fid(self) -> dict:
        """fid -> gepatchtes Fixture (eine Abfrage, von Legende UND Hinweis genutzt)."""
        try:
            from src.core.app_state import get_state
            out = {}
            for fx in get_state().get_patched_fixtures():
                try:
                    out[int(fx.fid)] = fx
                except (TypeError, ValueError):
                    continue
            return out
        except Exception:
            return {}

    @staticmethod
    def _fixture_label(fx, fid) -> str:
        for attr in ("name", "label", "fixture_name"):
            v = getattr(fx, attr, None)
            if v:
                return str(v)
        return f"Fixture {fid}"

    def legend_html(self, order, by_fid, heads) -> str:
        """Legende „Farbe → Gerät" als HTML. Zieht die Farben aus DERSELBEN
        Funktion wie die Zellrahmen (Slice-4-Regel: Legende und gerendertes
        Element nie aus zwei Farbquellen). Leer bei < 2 Geräten — dort gibt es
        nichts zu unterscheiden und die Zeile wäre nur Rauschen.

        Reine Funktion der übergebenen Daten -> headless testbar."""
        if len(order) < 2:
            return ""
        parts = []
        for fid in order:
            col = fixture_cell_color(fid, None, order).name()
            name = self._fixture_label(by_fid.get(fid), fid)
            suffix = head_count_suffix(heads.get(fid))
            parts.append(
                f"<span style='background:{col}; color:#fff;'>&nbsp;&nbsp;&nbsp;</span>"
                f" {name}{suffix}")
        return "Farbe → Gerät: " + " &nbsp;·&nbsp; ".join(parts)

    def head_mode_conflict_text(self, order, by_fid, heads) -> str:
        """Hinweis, wenn das Raster ein Gerät in KOPF-Zellen zerlegt, das im
        Patch-Dialog auf „als eine Lampe" (``head_mode == 'single'``) steht.

        Der Widerspruch wird bewusst nur GEMELDET, nicht stillschweigend
        aufgelöst: das Raster hat der Nutzer von Hand gebaut, ein automatisches
        Zusammenlegen würde sein Layout zerstören. Sichtbarer Text statt Tooltip
        — die Slice-2-Lehre („disabled sieht aus wie bedienbar, der Grund stand
        nur im Tooltip")."""
        try:
            from src.core.head_mode import normalize_head_mode
        except Exception:
            return ""
        names = []
        for fid in order:
            if not heads.get(fid):
                continue                       # ohne Kopf-Zellen kein Widerspruch
            fx = by_fid.get(fid)
            if fx is None:
                continue
            if normalize_head_mode(getattr(fx, "head_mode", "auto")) == "single":
                names.append(self._fixture_label(fx, fid))
        if not names:
            return ""
        return ("⚠ " + ", ".join(names)
                + (" ist" if len(names) == 1 else " sind")
                + " im Patch-Dialog auf „als eine Lampe“ gestellt, wird hier aber "
                  "in Kopf-Zellen angesteuert. Das Raster gilt — ändere es im "
                  "Fixture-Gruppen-Editor oder stelle die Mehrkopf-Programmierung um.")

    def weiss_dimmer_hint_text(self, m, by_fid, chans_of=None) -> str:
        """Hinweis, wenn ein Gerät auf der WEISS-Achse mehrere Dimmer hat, aber
        keine (vollständige) Zuordnung Dimmer → Weiß-Segment trägt (FM-46,
        Etappe 2). Dieselbe Prüfung wie im Fixture-Editor
        (``dimmer_segmente.zuordnung_fehlt`` / ``zuordnung_probleme``).

        Der Wortlaut hängt an ``drive_intensity`` — das hat seit dem Umbau der
        Bedienelemente KEIN UI mehr (neue Matrizen ``False``, Alt-Shows ohne
        Schlüssel ``True``), der Nutzer kann es hier also weder sehen noch
        ändern. Darum sagt der Text, was die Matrix tatsächlich tut:

        * an: ohne Zuordnung fahren alle freien Dimmer gemeinsam
          (``weiss_rueckfall_dimmer``: keinem anderen Segment, keinem Farbkopf
          und keinem Farbabschnitt zugehörig);
        * aus: die Matrix fährt gar keinen Dimmer; die Weiß-Segmente leuchten
          nur, wenn die Dimmer anderweitig offen sind. Die Zuordnung wirkt dann
          für Weiß-Regler und Kommandozeile.

        Nur bei Stil RGB/RGBW: unter Dimmer/Shutter fährt die Matrix die
        Weiß-Achse gar nicht (``_weiss_achse_schreiben`` steigt aus) — dort gibt
        es nichts zu melden (Review FM-46).

        Reine Funktion der übergebenen Daten (``chans_of`` = Kanal-Auflösung,
        Vorgabe ``get_channels_for_patched``) -> headless testbar."""
        stil = getattr(getattr(m, "style", "RGB"), "value", getattr(m, "style", "RGB"))
        if str(stil) not in ("RGB", "RGBW"):
            return ""
        try:
            from src.core.dimmer_segmente import zuordnung_fehlt, zuordnung_probleme
            if chans_of is None:
                from src.core.app_state import get_channels_for_patched as chans_of
        except Exception:
            return ""
        fids: list = []
        for e in list(getattr(m, "weiss_grid", None) or []):
            if not isinstance(e, (tuple, list)) or len(e) != 2:
                continue
            try:
                f = int(e[0])
            except (TypeError, ValueError):
                continue
            if f not in fids:
                fids.append(f)
        fehlt, unstimmig = [], []
        for fid in fids:
            fx = by_fid.get(fid)
            if fx is None:
                continue
            try:
                chans = list(chans_of(fx) or ())
            except Exception:
                continue
            if zuordnung_fehlt(chans):
                fehlt.append(self._fixture_label(fx, fid))
            elif zuordnung_probleme(chans):
                unstimmig.append(self._fixture_label(fx, fid))
        if not (fehlt or unstimmig):
            return ""
        drive = bool(getattr(m, "drive_intensity", False))
        ort = "Zuordnung im Fixture-Editor setzen (Spalte „Weiß-Segment“)."
        zeilen = []
        if fehlt:
            wer = ", ".join(fehlt)
            if drive:
                zeilen.append(f"⚠ Für {wer} sind die Dimmer keinem Weiß-Segment "
                              f"zugeordnet — alle freien Dimmer (keinem anderen "
                              f"Segment und keinem Farbteil zugeordnet) werden "
                              f"gemeinsam gefahren. {ort}")
            else:
                zeilen.append(f"⚠ Für {wer} sind die Dimmer keinem Weiß-Segment "
                              f"zugeordnet. Diese Matrix fährt keine Dimmer — die "
                              f"Weiß-Segmente leuchten nur, wenn die Dimmer "
                              f"anderweitig offen sind (Programmer, Szene). {ort}")
        if unstimmig:
            wer = ", ".join(unstimmig)
            if drive:
                zeilen.append(f"⚠ Für {wer} ist die Zuordnung Dimmer → Weiß-Segment "
                              f"unvollständig oder widersprüchlich — Segmente ohne "
                              f"eigenen Dimmer fahren die freien Dimmer (keinem "
                              f"anderen Segment und keinem Farbteil zugeordnet) "
                              f"gemeinsam. "
                              f"Im Fixture-Editor prüfen (Spalte „Weiß-Segment“).")
            else:
                zeilen.append(f"⚠ Für {wer} ist die Zuordnung Dimmer → Weiß-Segment "
                              f"unvollständig oder widersprüchlich. Diese Matrix "
                              f"fährt keine Dimmer. Im Fixture-Editor prüfen "
                              f"(Spalte „Weiß-Segment“).")
        return "\n".join(zeilen)

    def _update_assignment_ui(self):
        """Legende + head_mode-Hinweis an den aktuellen Matrix-Zustand anpassen."""
        legend = getattr(self, "_legend", None)
        hint = getattr(self, "_head_mode_hint", None)
        if legend is None or hint is None:
            return
        order = self._preview.fid_order()
        by_fid = self._patched_by_fid() if order else {}
        self._preview.set_labels(
            {f: self._fixture_label(by_fid.get(f), f) for f in order},
            {f: _viz_modell(by_fid[f]) for f in order if f in by_fid})
        # UI-52: die belegten KOPF-ZELLEN zaehlen (gemeinsame Regel mit dem
        # Fixture-Gruppen-Editor: `head_cell_colors.head_counts`). Frueher stand
        # hier `heads[fid] = max(heads.get(fid, 0), int(h) + 1)` — dieselbe
        # Formel, die der Gruppen-Editor trug, mit demselben Fehler: das aus
        # einer Gruppe uebernommene Ring-Raster eines Robin Spiiders (Koepfe
        # 1..19, Kopf 0 = Grundfarbe) meldete „20 Koepfe" fuer 19 Zellen. Beide
        # Ansichten zeigen dasselbe Raster; sie duerfen nicht zwei Zahlen nennen.
        m = getattr(self, "_current", None)
        _fg = list(getattr(m, "fixture_grid", []) or []) if m else []
        heads: dict = head_counts(
            ((_fg[idx] if idx < len(_fg) else None), h)
            for idx, h in enumerate(list(getattr(m, "head_grid", []) or []) if m else []))
        # Legende nur zusammen mit dem Overlay — sonst erklärt sie Farben, die
        # gerade niemand sieht.
        txt = self.legend_html(order, by_fid, heads) if self._chk_assignment.isChecked() else ""
        legend.setText(txt)
        legend.setVisible(bool(txt))
        # Der head_mode-Widerspruch gilt unabhängig vom Overlay — er ist ein
        # echter Konfigurations-Konflikt, kein Anzeige-Detail.
        htxt = self.head_mode_conflict_text(order, by_fid, heads)
        hint.setText(htxt)
        hint.setVisible(bool(htxt))
        # FM-46 (Etappe 2): fehlende Zuordnung Dimmer -> Weiss-Segment. Auch
        # unabhaengig vom Overlay — sie entscheidet, welche Dimmer fahren.
        whint = getattr(self, "_weiss_dimmer_hint", None)
        if whint is not None:
            wtxt = self.weiss_dimmer_hint_text(m, by_fid) if m is not None else ""
            whint.setText(wtxt)
            whint.setVisible(bool(wtxt))

    def _update_group_header(self):
        """Aktualisiert die Kopfzeile ueber der Liste: zeigt im Programmer, fuer
        welche Gruppe die aufgelisteten Matrizen gelten (Nutzer-Wunsch: sehen,
        welche Matrix-Programme auf welcher Gruppe liegen)."""
        if not getattr(self, "_group_header", None):
            return
        if not self._follow_selection:
            self._group_header.setVisible(False)
            return
        gname, _ = self._group_context()
        if gname:
            # FM-85 (2): die Liste zeigt neben den Matrizen DIESER Gruppe auch
            # ungebundene und verwaiste (damit nie ein Effekt unsichtbar wird).
            # Der Titel sagt das ehrlich und nennt die Anzahl.
            vis = self._visible_instances()
            eigene = sum(1 for m in vis
                         if (getattr(m, "source_group", None) or None) == gname)
            fremde = len(vis) - eigene
            txt = f"Matrizen der Gruppe „{gname}“"
            if not vis:
                txt += " — noch keine. „+ Neu“ erstellt eine."
            elif fremde:
                txt = (f"Gruppe „{gname}“: {eigene} eigene + {fremde} ohne "
                       f"Gruppenbindung")
        else:
            txt = "Alle Matrizen (keine Gruppe gewählt)"
        self._group_header.setText(txt)
        self._group_header.setVisible(True)

    def _on_show_loaded(self):
        """SHOW_LOADED: Funktions-ids stehen in der Show-Datei. Traegt eine
        geladene Matrix zufaellig die id der zuvor hier frisch angelegten, darf
        sie der Auswahl nicht folgen (UI-91) — geladen = gespeichert."""
        self._folgt_id = None
        self._rebuild_from_state()

    def _connect_sync(self):
        try:
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            sync.subscribe_widget(SyncEvent.SHOW_LOADED, self, lambda *_: self._on_show_loaded())
            sync.subscribe_widget(SyncEvent.REFRESH_ALL, self, lambda *_: self._rebuild_from_state())
            # Abschnitt 1: neu erstellte/umbenannte/geloeschte Matrizen erscheinen
            # sofort in beiden Matrix-Ansichten (Programmer-Seite + Sub-Tab).
            sync.subscribe_widget(SyncEvent.FUNCTION_CHANGED, self, lambda *_: self._rebuild_from_state())
            # Geaenderte Gruppe -> im Folgemodus das Grid sofort neu uebernehmen.
            sync.subscribe_widget(SyncEvent.GROUP_CHANGED, self, lambda *_: self._on_group_changed())
        except Exception as e:
            print(f"[rgb_matrix_view] sync subscribe error: {e}")

    def _on_group_changed(self):
        """GROUP_CHANGED: im Folgemodus das Grid aus der (ggf. geaenderten) Auswahl
        neu uebernehmen, damit Geraete-Aenderungen einer Gruppe sofort wirken."""
        if self._follow_selection:
            try:
                self._sync_follow_selection()
            except RuntimeError:
                pass

    def _rebuild_from_state(self):
        """Liste aus den sichtbaren Matrizen neu aufbauen (nach Show-Load /
        Tab-Wechsel / Gruppenwechsel). Im Programmer-Folgemodus ist die Liste auf
        die aktive Gruppe gefiltert (siehe _visible_instances). Die Selektion wird
        ueber die Matrix-id (nicht den Zeilenindex) erhalten, weil sich die Indizes
        beim Gruppenwechsel verschieben."""
        try:
            vis = self._visible_instances()
            prev_id = self._saved.id if self._saved is not None else None
            gruppe_jetzt = (self._group_context()[0]
                            if self._follow_selection else None)
            self._list.blockSignals(True)
            self._list.clear()
            for m in vis:
                label = m.name
                # In der Bibliothek (kein Folgemodus) die Gruppen-Bindung mit
                # anzeigen, damit man auf einen Blick sieht, welche Matrix zu
                # welcher Gruppe gehoert. Im Programmer ist die Liste ohnehin
                # schon pro Gruppe gefiltert -> dort kein Suffix.
                sg = getattr(m, "source_group", None) or None
                if not self._follow_selection and sg:
                    label = f"{m.name}   · {sg}"
                elif self._follow_selection and sg != gruppe_jetzt and \
                        gruppe_jetzt is not None:
                    # FM-85 (2): nicht an diese Gruppe gebunden -> kenntlich.
                    label = f"{m.name}   · ohne Gruppe"
                self._list.addItem(label)
            self._list.blockSignals(False)
            if not vis:
                self._saved = None
                self._current = None
                self._folgt_id = None
                self._sync_preview(None)
                self._update_group_header()
                return
            target = next((i for i, m in enumerate(vis) if m.id == prev_id), -1)
            self._list.setCurrentRow(target if target >= 0 else 0)
            self._update_group_header()
        except RuntimeError:
            pass  # Widget beim Layout-Wechsel gelöscht

    def showEvent(self, event):
        # Beim Sichtbarwerden aus dem geteilten State neu aufbauen, damit die
        # zweite Instanz (Sub-Tab vs. Programmer) nicht divergiert.
        super().showEvent(event)
        self._rebuild_from_state()
        # Folgemodus: die Liste sofort auf die aktive Gruppe filtern, sobald die
        # Matrix-Ansicht sichtbar wird (set_selected_group_id() feuert kein
        # Event). UI-91: Sichtbarwerden schreibt KEIN Raster mehr — frueher
        # uebernahm die vorgewaehlte Matrix hier die Auswahl, Reiter oeffnen
        # genuegte fuer eine stille Aenderung der Show.
        if self._follow_selection:
            try:
                self._sync_follow_selection()
            except RuntimeError:
                pass

    @abbau_still
    def hideEvent(self, event):
        # UI-91: Wer den Reiter verlaesst, hat die frisch angelegte Matrix
        # fertig gebunden — beim Wiederkommen folgt sie nicht mehr von selbst.
        super().hideEvent(event)
        self._folgt_id = None

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # ── Left: list ────────────────────────────────────────────────────────
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)

        # Kopfzeile: zeigt im Programmer, fuer welche Gruppe die Liste gilt.
        self._group_header = QLabel("")
        self._group_header.setWordWrap(True)
        self._group_header.setStyleSheet(
            "color:#8b949e; font-size:10px; font-weight:bold; padding:2px 2px 4px 2px;")
        self._group_header.setVisible(False)
        ll.addWidget(self._group_header)

        self._list = QListWidget()
        self._list.setStyleSheet("""
            QListWidget { background:#161b22; color:#e6edf3; border:none; }
            QListWidget::item:selected { background:#1f6feb; }
        """)
        self._list.currentRowChanged.connect(self._select)
        ll.addWidget(self._list)

        # UI-139 (Klick-Test 16.11.2026, Fund 6): am Finger stehen die vier
        # Knoepfe 2 x 2 (44 px hoch, Hoehe im eigenen Stil — sonst machte das
        # Fenster-Stylesheet sie 52 px hoch und sie lagen bei 1280 x 800
        # uebereinander). Mit der Maus wie bisher untereinander.
        touch = is_touch_mode()
        knopf_qss = """
                QPushButton { background:#21262d; color:#e6edf3; border:1px solid #30363d;
                              border-radius:3px; font-size:10px; }
                QPushButton:hover { background:#30363d; }
            """
        if touch:
            knopf_qss += ("QPushButton { padding: 0 6px; "
                          f"min-height: {MATRIX_KNOPF_TOUCH - 2}px; }}")
        knopf_raster = QGridLayout()
        knopf_raster.setContentsMargins(0, 0, 0, 0)
        knopf_raster.setSpacing(4)
        for i, (label, cb) in enumerate([("+ Neu", self._add), ("Löschen", self._delete),
                                         ("▶ Start", self._start), ("■ Stop", self._stop)]):
            btn = QPushButton(label)
            btn.setFixedHeight(MATRIX_KNOPF_TOUCH if touch else touch_hoehe(26))
            btn.setStyleSheet(touch_schrift(knopf_qss))
            btn.clicked.connect(cb)
            if touch:
                knopf_raster.addWidget(btn, i // 2, i % 2)
            else:
                knopf_raster.addWidget(btn, i, 0)
        ll.addLayout(knopf_raster)
        # Die Liste darf schrumpfen (Qt-Vorgabe ~126 px) — so passt die
        # Spalte bei 1280 x 800 (Touch) und 1366 x 768 (Maus) ohne dass die
        # Knoepfe sich ueberlappen.
        self._list.setMinimumHeight(60)

        left.setMaximumWidth(200)
        splitter.addWidget(left)

        # ── Right: editor (gruppiert, scrollbar, in grosses Fenster auskoppelbar) ─
        # Loest das alte Platzproblem: statt eines einzigen, ueberfuellten Formulars
        # (dessen Labels sich ohne Scroll stauchten/ueberlappten) liegt der ganze
        # Editor jetzt in beschrifteten Gruppen innerhalb EINES Scrollbereichs, der
        # sich per Knopf in ein grosses eigenes Fenster auskoppeln laesst.
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)

        _grp_style = (
            "QGroupBox{color:#8b949e;font-size:10px;font-weight:bold;"
            "border:1px solid #21262d;border-radius:5px;margin-top:8px;padding-top:4px;}"
            "QGroupBox::title{subcontrol-origin:margin;subcontrol-position:top left;"
            "left:8px;padding:0 4px;}"
        )

        # ── Header: Pop-out-Knopf (bleibt im Hauptfenster, auch wenn ausgekoppelt) ─
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addStretch(1)
        self._btn_editor_popout = QPushButton("⤢ Großes Fenster")
        self._btn_editor_popout.setFixedHeight(touch_hoehe(24))
        self._btn_editor_popout.setToolTip(
            "Den ganzen Matrix-Editor in einem großen, scrollbaren Fenster bearbeiten")
        self._btn_editor_popout.setStyleSheet(
            touch_schrift("QPushButton{background:#21262d;color:#e6edf3;border:1px solid #30363d;"
            "border-radius:3px;font-size:10px;padding:1px 8px;} "
            "QPushButton:hover{background:#30363d;}")
        )
        self._btn_editor_popout.clicked.connect(self._toggle_editor_popout)
        header.addWidget(self._btn_editor_popout)
        rl.addLayout(header)

        # ── Editor-Koerper (alles ausser dem Header; wandert komplett ins Pop-out) ─
        self._editor_body = QWidget()
        body = QVBoxLayout(self._editor_body)
        body.setContentsMargins(2, 2, 2, 2)
        body.setSpacing(8)

        # Speichern / Zuruecksetzen (Dirty-State-Bar) — reist mit ins Pop-out.
        save_bar = QHBoxLayout()
        self._dirty_lbl = QLabel("")
        self._dirty_lbl.setStyleSheet("color:#d29922; font-size:10px;")
        self._btn_save = QPushButton("💾 Speichern")
        self._btn_reset = QPushButton("↩ Zurücksetzen")
        for b in (self._btn_save, self._btn_reset):
            b.setFixedHeight(touch_hoehe(24))
            b.setStyleSheet(
                touch_schrift("QPushButton{background:#21262d;color:#e6edf3;border:1px solid #30363d;"
                "border-radius:3px;font-size:10px;} "
                "QPushButton:hover{background:#30363d;} "
                "QPushButton:disabled{color:#484f58;}")
            )
        self._btn_save.clicked.connect(self._save_edit)
        self._btn_reset.clicked.connect(self._reset_edit)
        save_bar.addWidget(self._dirty_lbl)
        save_bar.addStretch(1)
        save_bar.addWidget(self._btn_reset)
        save_bar.addWidget(self._btn_save)
        body.addLayout(save_bar)

        # ── Gruppe: Grundeinstellungen (+ Vorschau daneben) ───────────────────
        grp_general = QGroupBox("Grundeinstellungen")
        grp_general.setStyleSheet(_grp_style)
        fg = QFormLayout(grp_general)
        fg.setSpacing(6)

        self._name_edit = QLineEdit()
        self._name_edit.textChanged.connect(self._name_change)
        fg.addRow("Name:", self._name_edit)

        self._algo_combo = _AlgoCombo()
        for a in RgbAlgorithm:
            self._algo_combo.addItem(algo_anzeige(a), a.value)
        self._algo_combo.wertGeaendert.connect(self._on_algo_change)
        fg.addRow("Algorithmus:", self._algo_combo)

        self._style_combo = QComboBox()
        for s in MatrixStyle:
            self._style_combo.addItem(s.value)
        self._style_combo.currentTextChanged.connect(self._on_style_change)
        fg.addRow("Stil:", self._style_combo)

        # ENG-37: Modify-Effekt — verrechnen statt setzen. FESTES Feld; die
        # zugehoerige Gruppe „Modify" (weiter unten) wird nur ein-/ausgeblendet,
        # nie neu gebaut (STAB-38).
        self._cb_modify = QCheckBox("Modify-Effekt")
        self._cb_modify.toggled.connect(self._on_modify_toggled)
        fg.addRow("", self._cb_modify)

        # ENG-42: echter Läufer über einem Untergrund. FESTES Feld (STAB-38),
        # nur freigegeben/gesperrt, nie neu gebaut.
        self._cb_durchlassen = QCheckBox("Dunkle Lampen durchlassen")
        self._cb_durchlassen.toggled.connect(self._on_durchlassen_toggled)
        fg.addRow("", self._cb_durchlassen)

        self._cols_spin = SelectAllSpinBox()   # UXT-11a
        self._cols_spin.setRange(1, 64)
        self._cols_spin.setValue(8)
        self._cols_spin.valueChanged.connect(self._param_change)
        fg.addRow("Spalten:", self._cols_spin)

        self._rows_spin = SelectAllSpinBox()   # UXT-11a
        self._rows_spin.setRange(1, 32)
        self._rows_spin.setValue(4)
        self._rows_spin.valueChanged.connect(self._param_change)
        fg.addRow("Reihen:", self._rows_spin)

        pv_box = QGroupBox("Vorschau")
        pv_box.setStyleSheet(_grp_style)
        pv_l = QVBoxLayout(pv_box)
        self._preview = MatrixPreview()
        pv_l.addWidget(self._preview, alignment=Qt.AlignmentFlag.AlignTop)

        # FM-HEADLAYOUT: Zuordnung Gerät/Kopf sichtbar machen, ohne die Effekt-
        # farben zu ersetzen. Aus (Default) = Vorschau exakt wie bisher.
        self._chk_assignment = QCheckBox("Zuordnung zeigen")
        self._chk_assignment.setToolTip(
            "Legt einen dünnen Rahmen je Zelle über die Vorschau: Farbton = Gerät, "
            "Helligkeit = Kopf — dieselben Farben wie im Fixture-Gruppen-Editor. "
            "Die Effektfarben darunter bleiben sichtbar. Zeigt beim Überfahren "
            "ausserdem Gerät und Kopf der Zelle an.")
        # weak_slot_fwd (NICHT weak_slot): toggled(bool) traegt den Zustand, und
        # weak_slot verwirft Signal-Argumente per Vertrag — genau daran starb der
        # Laser-Scharfschalter (test_weak_slot_arity.py).
        self._chk_assignment.toggled.connect(
            weak_slot_fwd(self._on_assignment_toggled))
        pv_l.addWidget(self._chk_assignment)

        # Legende „Farbe → Gerät" — zieht ihre Farben aus DERSELBEN Funktion wie
        # die Zellrahmen (Slice-4-Regel: nie zwei Farbquellen).
        self._legend = QLabel("")
        self._legend.setWordWrap(True)
        self._legend.setStyleSheet("color:#8b949e; font-size:10px;")
        self._legend.setVisible(False)
        pv_l.addWidget(self._legend)

        # Sichtbarer Hinweis, wenn das Raster ein Gerät in Kopf-Zellen zerlegt,
        # das im Patch-Dialog auf „als eine Lampe" steht (Slice-2-Lehre: den
        # Grund als TEXT zeigen, nicht nur im Tooltip).
        self._head_mode_hint = QLabel("")
        self._head_mode_hint.setWordWrap(True)
        self._head_mode_hint.setStyleSheet("color:#d29922; font-size:10px;")
        self._head_mode_hint.setVisible(False)
        pv_l.addWidget(self._head_mode_hint)

        # FM-46 (Etappe 2): Gerät auf der Weiß-Achse mit mehreren Dimmern ohne
        # Zuordnung — sagen, was die Matrix dann tut, statt still zu bleiben.
        self._weiss_dimmer_hint = QLabel("")
        self._weiss_dimmer_hint.setWordWrap(True)
        self._weiss_dimmer_hint.setStyleSheet("color:#d29922; font-size:10px;")
        self._weiss_dimmer_hint.setVisible(False)
        pv_l.addWidget(self._weiss_dimmer_hint)

        top = QHBoxLayout()
        top.addWidget(grp_general, 1)
        top.addWidget(pv_box, 0)
        body.addLayout(top)

        # ── Gruppe: Tempo & Blende ────────────────────────────────────────────
        grp_time = QGroupBox("Tempo && Blende")
        grp_time.setStyleSheet(_grp_style)
        ft = QFormLayout(grp_time)
        ft.setSpacing(6)
        # Referenz fuer _update_tempo_mode_visibility (blendet bus-spezifische
        # Regler aus, wenn kein Tempo-Bus gewaehlt ist).
        self._tempo_form = ft

        self._speed_spin = QDoubleSpinBox()
        self._speed_spin.setRange(0.01, 20)
        self._speed_spin.setSingleStep(0.1)
        self._speed_spin.setValue(1.0)
        self._speed_spin.setToolTip(
            "Eigene Animationsrate (Schritte/s) im Frei-Lauf. Wirkt, wenn KEIN "
            "Tempo-Bus gewählt ist — und als Rückfall, solange ein gewählter Bus "
            "noch nicht läuft. Bei laufendem Bus bestimmt stattdessen „Tempo ד das Tempo.")
        self._speed_spin.valueChanged.connect(self._param_change)
        ft.addRow("Geschwindigkeit:", self._speed_spin)

        self._tempo_bus_combo = QComboBox()
        self._tempo_bus_combo.addItem("Global (taktgleich, Standard)", "Global")
        self._tempo_bus_combo.addItem("Frei (nicht taktgebunden)", "")
        for _bus_id in ("A", "B", "C", "D"):
            self._tempo_bus_combo.addItem(f"Bus {_bus_id}", _bus_id)
        self._tempo_bus_combo.setToolTip(
            "Global = folgt der Master-/Musik-BPM und startet mit Auto-Sync "
            "taktgleich zu anderen Effekten. Frei = bewusster eigener Lauf.")
        self._tempo_bus_combo.currentIndexChanged.connect(self._param_change)
        # Bus-spezifische Regler (Tempo ×, Tempo-Versatz, Taktgleich starten) nur
        # zeigen, wenn ein Bus gewaehlt ist — im Frei-Lauf sind sie wirkungslos
        # (rgb_matrix.py _advance_step: Free-Run nutzt nur matrix_speed).
        self._tempo_bus_combo.currentIndexChanged.connect(
            self._update_tempo_mode_visibility)
        ft.addRow("Tempo-Bus:", self._tempo_bus_combo)

        self._tempo_mult_spin = QDoubleSpinBox()
        self._tempo_mult_spin.setRange(0.0625, 16.0)
        self._tempo_mult_spin.setSingleStep(0.25)
        self._tempo_mult_spin.setDecimals(4)
        self._tempo_mult_spin.setValue(1.0)
        self._tempo_mult_spin.setToolTip(
            "Geschwindigkeit relativ zum Tempo-Bus, z. B. 0,5 = halb, 2 = doppelt.")
        self._tempo_mult_spin.valueChanged.connect(self._param_change)
        ft.addRow("Tempo ×:", self._tempo_mult_spin)

        self._tempo_phase_spin = QDoubleSpinBox()
        self._tempo_phase_spin.setRange(0.0, 1.0)
        self._tempo_phase_spin.setSingleStep(0.05)
        self._tempo_phase_spin.setDecimals(2)
        self._tempo_phase_spin.setValue(0.0)
        self._tempo_phase_spin.setToolTip(
            "Phasenversatz in Beats. 0 = gemeinsamer Start auf der Eins.")
        self._tempo_phase_spin.valueChanged.connect(self._param_change)
        ft.addRow("Tempo-Versatz:", self._tempo_phase_spin)
        self._tempo_align_check = QCheckBox("Taktgleich starten")
        self._tempo_align_check.setToolTip(
            "An (Standard): startet auf dem gemeinsamen Beat-Raster des Bus, zusammen "
            "mit allen anderen taktgleichen Effekten. Aus: startet bewusst frei.")
        self._tempo_align_check.toggled.connect(self._param_change)
        ft.addRow("", self._tempo_align_check)

        # ENG-35: Stufe statt Zahlenfeld „Layer-Priorität“. Lose Betriebsart —
        # der Editor rechnet auf einer Arbeitskopie und schreibt beim Speichern.
        self._stufe_combo = StufeAuswahl()
        self._stufe_combo.stufe_gewaehlt.connect(self._param_change)
        ft.addRow("Stufe:", self._stufe_combo)
        stufen_melder().geaendert.connect(self._stufe_von_aussen)

        self._env_in_spin = QDoubleSpinBox()
        self._env_in_spin.setRange(0.0, 60.0)
        self._env_in_spin.setSingleStep(0.1)
        self._env_in_spin.setSuffix(" s")
        self._env_in_spin.setToolTip("Einblendzeit beim Start des Effekts (0 = sofort).")
        self._env_in_spin.valueChanged.connect(self._param_change)
        ft.addRow("Einblenden:", self._env_in_spin)

        self._env_out_spin = QDoubleSpinBox()
        self._env_out_spin.setRange(0.0, 60.0)
        self._env_out_spin.setSingleStep(0.1)
        self._env_out_spin.setSuffix(" s")
        self._env_out_spin.setToolTip("Ausblendzeit beim Stoppen des Effekts (0 = sofort).")
        self._env_out_spin.valueChanged.connect(self._param_change)
        ft.addRow("Ausblenden:", self._env_out_spin)

        from src.core.engine.fade_curve import CURVE_NAMES, CURVE_LABELS
        self._env_curve_combo = QComboBox()
        for _nm in CURVE_NAMES:
            self._env_curve_combo.addItem(CURVE_LABELS.get(_nm, _nm), _nm)
        self._env_curve_combo.setToolTip("Form der Ein-/Ausblend-Hüllkurve.")
        self._env_curve_combo.currentIndexChanged.connect(self._param_change)
        ft.addRow("Hüllkurven-Form:", self._env_curve_combo)
        body.addWidget(grp_time)

        # ── Gruppe: Farben (style-/algorithmusabhaengig sichtbar) ─────────────
        grp_colors = QGroupBox("Farben")
        grp_colors.setStyleSheet(_grp_style)
        self._grp_colors = grp_colors
        fc = QFormLayout(grp_colors)
        fc.setSpacing(6)

        # Farben-Gruppe (RGB + RGBW): C1/C2/C3
        color_row = QHBoxLayout()
        self._c1_btn = ColorButton((255, 0, 0))
        self._c2_btn = ColorButton((0, 0, 255))
        self._c3_btn = ColorButton((0, 255, 0))
        self._color_btns = (self._c1_btn, self._c2_btn, self._c3_btn)
        # Pro Farbfeld ein eigenes "Cx:"-Label merken, damit einzelne Slots
        # (je nach Algorithmus) ein-/ausgeblendet werden koennen (UI-01).
        self._c_labels: list[QLabel] = []
        for i, b in enumerate(self._color_btns):
            # Farb-Buttons schreiben gezielt nur ihre Sequence-Position (nicht ueber
            # _param_change, das sonst c1/2/3 ueberschreiben wuerde).
            # weak_slot_fwd statt Lambda: Button -> Lambda -> View waere ein
            # GC-Zyklus um den Owner (STAB-10, native AV-Klasse; genau dieser
            # Zyklus crashte die Matrix-Testdateien unter dem weak-sync-Stand).
            b.color_changed = weak_slot_fwd(self._on_color_button, i)
            lbl = QLabel(f"C{i+1}:")
            self._c_labels.append(lbl)
            color_row.addWidget(lbl)
            color_row.addWidget(b)
        color_row.addStretch(1)
        self._color_label = QLabel("Farbe:")
        fc.addRow(self._color_label, color_row)
        self._color_row_widget = color_row  # handle fuer Sichtbarkeit via label

        # Color-Sequence-UI (kanonisch, geteiltes Widget): kompaktes Feld mit
        # Swatch-Vorschau + Popout-Button. Wird bei Sequence-Algorithmen gezeigt.
        self._seq_editor = ColorSequenceField(title="Color Sequence")
        self._seq_editor.changed.connect(self._on_sequence_changed)
        self._seq_label = QLabel("Color Sequence:")
        fc.addRow(self._seq_label, self._seq_editor)

        # UI-12: "Farbe pro Runde wechseln" (color_cycle) lebt jetzt direkt hier
        # bei der Color-Sequence statt ganz unten im dynamischen Param-Block.
        # Die abhaengigen Felder (Farb-Reihenfolge/Intervall) bleiben konditional
        # im "Bewegung & Parameter"-Block (when=color_cycle).
        self._cb_color_cycle = QCheckBox("Farbe pro Runde wechseln")
        self._cb_color_cycle.setToolTip(
            "Läufer wechselt pro Durchlauf durch die Color-Sequence")
        self._cb_color_cycle.toggled.connect(self._param_change)
        self._color_cycle_label = QLabel("")
        fc.addRow(self._color_cycle_label, self._cb_color_cycle)

        # #6: Die von color_cycle abhaengigen Regler (Farb-Reihenfolge + Farbwechsel-
        # Intervall) leben jetzt ebenfalls hier in der Farben-Gruppe, direkt unter
        # dem Schalter — statt im dynamischen "Bewegung & Parameter"-Block (sie sind
        # logisch Farb-Sequenz-Steuerung). Aus visible_specs herausgefiltert
        # (_PROMOTED_PARAM_KEYS); nur sichtbar, wenn der Farb-Chase aktiv ist.
        self._color_order_combo = QComboBox()
        for _co_val in ("normal", "random", "pingpong"):
            self._color_order_combo.addItem(option_label(_co_val, "color_order"), _co_val)
        self._color_order_combo.setToolTip(
            "Reihenfolge, in der pro Runde durch die Color-Sequence gewechselt wird")
        self._color_order_combo.currentIndexChanged.connect(self._param_change)
        self._color_order_label = QLabel("Farb-Reihenfolge:")
        fc.addRow(self._color_order_label, self._color_order_combo)

        self._color_interval_spin = QSpinBox()
        self._color_interval_spin.setRange(1, 16)
        self._color_interval_spin.setValue(1)
        self._color_interval_spin.setToolTip(
            "Farbe bleibt N Durchläufe gleich, bevor sie zur nächsten Farbe der "
            "Sequence wechselt (1 = jeder Durchlauf, 2/4/8 = langsamer)")
        self._color_interval_spin.valueChanged.connect(self._param_change)
        self._color_interval_label = QLabel("Farbwechsel-Intervall:")
        fc.addRow(self._color_interval_label, self._color_interval_spin)

        # Dimmer-Bereich (nur DIMMER)
        dim_row = QHBoxLayout()
        self._imin_spin = QSpinBox()
        self._imin_spin.setRange(0, 255)
        self._imin_spin.setValue(0)
        self._imin_spin.setPrefix("Min ")
        self._imin_spin.valueChanged.connect(self._param_change)
        self._imax_spin = QSpinBox()
        self._imax_spin.setRange(0, 255)
        self._imax_spin.setValue(255)
        self._imax_spin.setPrefix("Max ")
        self._imax_spin.valueChanged.connect(self._param_change)
        dim_row.addWidget(self._imin_spin)
        dim_row.addWidget(self._imax_spin)
        self._dim_form_label = QLabel("Dimmer-Bereich:")
        fc.addRow(self._dim_form_label, dim_row)

        # ENG-08: "Dimmer pro Runde wechseln" (dimmer_cycle) + Dimmerwert-Sequenz —
        # das Dimmer-Pendant zu color_cycle + Color-Sequence. Nur beim Dimmer-Chase
        # sichtbar; ersetzt dann den festen Min/Max-Bereich durch explizite Stufen.
        self._cb_dimmer_cycle = QCheckBox("Dimmer pro Runde wechseln")
        self._cb_dimmer_cycle.setToolTip(
            "Läufer wechselt pro Durchlauf durch die Dimmerwert-Sequenz "
            "(explizite Helligkeitsstufen statt fester Min/Max-Bereich)")
        self._cb_dimmer_cycle.toggled.connect(self._param_change)
        self._dimmer_cycle_label = QLabel("")
        fc.addRow(self._dimmer_cycle_label, self._cb_dimmer_cycle)

        self._dimmer_seq_editor = DimmerSequenceField(title="Dimmer Sequence")
        self._dimmer_seq_editor.changed.connect(self._on_dimmer_sequence_changed)
        self._dimmer_seq_label = QLabel("Dimmer Sequence:")
        fc.addRow(self._dimmer_seq_label, self._dimmer_seq_editor)

        # Shutter-Bereich (nur SHUTTER)
        shut_row = QHBoxLayout()
        self._smin_spin = QSpinBox()
        self._smin_spin.setRange(0, 255)
        self._smin_spin.setValue(0)
        self._smin_spin.setPrefix("Min ")
        self._smin_spin.valueChanged.connect(self._param_change)
        self._smax_spin = QSpinBox()
        self._smax_spin.setRange(0, 255)
        self._smax_spin.setValue(255)
        self._smax_spin.setPrefix("Max ")
        self._smax_spin.valueChanged.connect(self._param_change)
        shut_row.addWidget(self._smin_spin)
        shut_row.addWidget(self._smax_spin)
        self._shut_form_label = QLabel("Shutter-Bereich:")
        fc.addRow(self._shut_form_label, shut_row)
        body.addWidget(grp_colors)

        # ── Gruppe: Modify (ENG-37) — feste Felder, nur ein-/ausgeblendet ─────
        self._grp_modify = QGroupBox("Modify")
        self._grp_modify.setStyleSheet(_grp_style)
        fm_ = QFormLayout(self._grp_modify)
        fm_.setSpacing(6)
        self._modify_mode_combo = QComboBox()
        for _mode in MODIFY_MODES:
            self._modify_mode_combo.addItem(MODIFY_LABELS[_mode], _mode)
        self._modify_mode_combo.setToolTip(
            "Addieren: legt den Betrag obendrauf.\n"
            "Abziehen: nimmt den Betrag weg.\n"
            "Abdunkeln: macht um so viel Prozent dunkler.\n"
            "Wo der Effekt gerade nichts ausgibt, bleibt das Darunterliegende "
            "unverändert.")
        self._modify_mode_combo.currentIndexChanged.connect(self._param_change)
        fm_.addRow("Betriebsart:", self._modify_mode_combo)
        self._modify_strength_spin = SelectAllSpinBox()
        self._modify_strength_spin.setRange(0, 100)
        self._modify_strength_spin.setValue(100)
        self._modify_strength_spin.setSuffix(" %")
        self._modify_strength_spin.setToolTip(
            "Wie kräftig der Modify-Effekt zugreift. Der Regler "
            "„Helligkeit“ des Effekts und seine Ein-/Ausblendzeit wirken "
            "ebenfalls nur auf diese Stärke.")
        self._modify_strength_spin.valueChanged.connect(self._param_change)
        fm_.addRow("Stärke:", self._modify_strength_spin)
        # ENG-40: Kanalwahl „Wirkt auf" — feste Felder, nur im Stil RGB/RGBW
        # sichtbar. Vorgabe: die Modify-Farbe bestimmt die Kanaele (ENG-38).
        self._modify_kanal_box = QWidget()
        _kg = QGridLayout(self._modify_kanal_box)
        _kg.setContentsMargins(0, 0, 0, 0)
        _kg.setHorizontalSpacing(10)
        _kg.setVerticalSpacing(2)
        self._cb_modify_standard = QCheckBox("Kanäle der Modify-Farbe")
        self._cb_modify_standard.setChecked(True)
        self._cb_modify_standard.setToolTip(
            "Vorgabe: Die Farbe des Modify-Effekts bestimmt, welche Farbkanäle "
            "er verändert — Rot verändert Rot, bei RGBW läuft der Weißanteil "
            "über den Weiß-Kanal.\n"
            "Soll der Effekt nur bestimmte Kanäle verändern, darunter die "
            "Kanäle ankreuzen. Dieser Haken setzt die Auswahl zurück.")
        self._cb_modify_standard.toggled.connect(self._on_modify_standard_toggled)
        _kg.addWidget(self._cb_modify_standard, 0, 0, 1, 3)
        self._modify_kanal_cbs: dict[str, QCheckBox] = {}
        for _i, _k in enumerate(MODIFY_KANAELE):
            _cb = QCheckBox(MODIFY_KANAL_LABELS[_k])
            _cb.setToolTip(
                f"Der Modify-Effekt verändert nur den Kanal "
                f"„{MODIFY_KANAL_LABELS[_k]}“ (und weitere angekreuzte) — mit "
                "Betriebsart und Stärke von oben. Wie kräftig, bestimmt die "
                "Helligkeit des Effekts an der Lampe; sein Farbton zählt dann "
                "nicht mehr.\n"
                "Lampen ohne diesen Kanal bleiben unberührt, es wird nichts "
                "auf andere Kanäle umgerechnet. Der Dimmer gehört nicht dazu: "
                "ihn verrechnet ein Modify-Effekt im Stil „Dimmer“.")
            _cb.toggled.connect(self._on_modify_kanal_toggled)
            _kg.addWidget(_cb, 1 + _i // 3, _i % 3)
            self._modify_kanal_cbs[_k] = _cb
        self._modify_kanal_label = QLabel("Wirkt auf:")
        fm_.addRow(self._modify_kanal_label, self._modify_kanal_box)
        self._modify_hint = QLabel("")
        self._modify_hint.setWordWrap(True)
        self._modify_hint.setStyleSheet("color:#8b949e; font-size:11px;")
        fm_.addRow(self._modify_hint)
        # ENG-37: Umschalter der Vorschau — gemischt (Vorgabe) zeigt, was am
        # Ende herauskommt; aus = nur der Betrag des Modify-Effekts.
        self._cb_vorschau_gemischt = QCheckBox("Vorschau gemischt")
        self._cb_vorschau_gemischt.setChecked(True)
        self._cb_vorschau_gemischt.setToolTip(
            "An: die Vorschau zeigt, was am Ende herauskommt — das, was "
            "gerade darunter läuft, mit dem Modify-Effekt verrechnet (dieselbe "
            "Rechnung wie am Ausgang, vor den Mastern).\n"
            "Aus: nur der Modify-Effekt allein, eingefärbt nach Betriebsart.\n"
            "Ohne laufende Ausgabe gibt es nichts zu mischen — dann zeigt die "
            "Vorschau den Modify-Effekt allein.")
        self._cb_vorschau_gemischt.toggled.connect(
            weak_slot_fwd(self._preview.set_gemischt))
        fm_.addRow(self._cb_vorschau_gemischt)
        self._grp_modify.setVisible(False)
        body.addWidget(self._grp_modify)

        # ── Gruppe: Bewegung & Parameter (Richtung + dynamische Algo-Parameter) ─
        # Richtung liegt in einer EIGENEN, dauerhaften Form-Zeile; die dynamischen
        # Felder darunter werden je Algorithmus komplett neu aufgebaut
        # (_rebuild_param_fields leert nur _param_form, nicht die Richtung).
        self._dir_combo = QComboBox()
        self._dir_combo.addItem("Vorwärts")
        self._dir_combo.addItem("Rückwärts")
        self._dir_combo.currentTextChanged.connect(self._param_change)
        self._dir_label = QLabel("Richtung:")

        self._param_widgets: dict[str, object] = {}
        self._param_box = QGroupBox("Bewegung && Parameter")
        self._param_box.setStyleSheet(_grp_style)
        pbl = QVBoxLayout(self._param_box)
        pbl.setContentsMargins(8, 6, 8, 6)
        pbl.setSpacing(4)
        dir_form = QFormLayout()
        dir_form.setSpacing(6)
        dir_form.addRow(self._dir_label, self._dir_combo)
        # ENG-37: Schrittweite des Lauflichts als FESTES Feld (wird nie neu
        # gebaut, nur ein-/ausgeblendet — STAB-38). 1 = Lampe fuer Lampe wie
        # bisher; 0 = „wie Breite“ (erst 1+2, dann 3+4 …).
        self._runner_step_spin = QSpinBox()
        self._runner_step_spin.setRange(0, 16)
        self._runner_step_spin.setSpecialValueText("wie Breite")
        self._runner_step_spin.setValue(1)
        self._runner_step_spin.setToolTip(
            "Um wie viele Lampen der Läufer je Schritt weiterspringt.\n"
            "1 = Lampe für Lampe (wie bisher). „wie Breite“ = Block an Block: "
            "bei Läufer-Breite 2 erst Lampe 1+2, dann 3+4, dann 5+6 …")
        self._runner_step_spin.valueChanged.connect(self._param_change)
        self._runner_step_label = QLabel("Schrittweite:")
        dir_form.addRow(self._runner_step_label, self._runner_step_spin)
        self._runner_step_label.setVisible(False)
        self._runner_step_spin.setVisible(False)
        pbl.addLayout(dir_form)
        # STAB-38: die dynamischen Felder sitzen in einem eigenen Traeger-Widget,
        # das beim Neuaufbau als Ganzes ersetzt wird (_neues_param_formular).
        self._param_box_layout = pbl
        self._param_traeger = None
        self._param_form = None
        self._neues_param_formular()
        body.addWidget(self._param_box)

        # ── Gruppe: Fixture-Grid-Zuweisung ────────────────────────────────────
        grid_box = QGroupBox("Fixture-Grid (Fixture-IDs, Zeile × Spalte)")
        grid_box.setStyleSheet(_grp_style)
        self._grid_box = grid_box
        grid_l = QVBoxLayout(grid_box)
        self._grid_label = QLabel("Keine Grid-Zuweisung")
        self._grid_label.setStyleSheet("color:#484f58; font-size:9px;")
        grid_l.addWidget(self._grid_label)

        _assign_style = touch_schrift("""
            QPushButton { background:#21262d; color:#e6edf3; border:1px solid #30363d;
                          border-radius:3px; font-size:10px; }
            QPushButton:hover { background:#30363d; }
        """)
        self._btn_from_sel = QPushButton("Aus Auswahl")
        self._btn_from_sel.setFixedHeight(touch_hoehe(26))
        self._btn_from_sel.setToolTip("Grid aus den links im Programmer gewählten Geräten bilden")
        self._btn_from_sel.setStyleSheet(_assign_style)
        self._btn_from_sel.clicked.connect(self._assign_from_selection)
        grid_l.addWidget(self._btn_from_sel)

        self._btn_auto_assign = QPushButton("Auto-Zuweisung aus Patch")
        self._btn_auto_assign.setFixedHeight(touch_hoehe(26))
        self._btn_auto_assign.setStyleSheet(_assign_style)
        self._btn_auto_assign.clicked.connect(self._auto_assign)
        grid_l.addWidget(self._btn_auto_assign)

        # FM-22 (1): der direkte Weg fuer ein Panel. „Aus Auswahl" braucht eine
        # fertig angeordnete Fixture-Gruppe — fuer ein 48-Zonen-Geraet hiess das
        # bisher: Gruppen-Tab, Raster vergroessern, Geraet finden, aufteilen,
        # zurueck. Hier steht dasselbe Ergebnis in zwei Klicks.
        self._btn_panel_grid = QPushButton("Raster aus Gerät…")
        self._btn_panel_grid.setFixedHeight(touch_hoehe(26))
        self._btn_panel_grid.setToolTip(
            "Ein Gerät mit mehreren Zonen (Panel/Bar) direkt als Raster "
            "übernehmen — mit Nummerierung und Montage-Drehung des Geräts")
        self._btn_panel_grid.setStyleSheet(_assign_style)
        self._btn_panel_grid.clicked.connect(self._grid_from_fixture)
        grid_l.addWidget(self._btn_panel_grid)

        # FM-22 (2): harte Kanten, die kein Flaechen-Algorithmus liefert.
        self._btn_pattern = QPushButton("Muster-Assistent…")
        self._btn_pattern.setFixedHeight(touch_hoehe(26))
        self._btn_pattern.setToolTip(
            "Spalten-/Reihen-/Diagonal-Lauflicht als fertigen Chaser erzeugen")
        self._btn_pattern.setStyleSheet(_assign_style)
        self._btn_pattern.clicked.connect(self._pattern_wizard)
        grid_l.addWidget(self._btn_pattern)
        body.addWidget(grid_box)

        body.addStretch(1)

        # Initial-Sichtbarkeit (RGB ist Standard) + Param-Felder fuer Default-Algo.
        self._apply_style_visibility(MatrixStyle.RGB)
        self._rebuild_param_fields(RgbAlgorithm.CHASE)
        self._update_tempo_mode_visibility()

        # ── Aeusserer Scrollbereich + Pop-out-Verwaltung ──────────────────────
        # Der ganze Editor-Koerper liegt in EINEM Scrollbereich (kein Stauchen mehr)
        # und laesst sich per _toggle_editor_popout komplett in ein grosses Fenster
        # auskoppeln; inline bleibt dann nur der Platzhalter.
        self._editor_window = None
        self._editor_window_scroll = None
        self._editor_scroll = QScrollArea()
        self._editor_scroll.setWidgetResizable(True)
        self._editor_scroll.setWidget(self._editor_body)
        self._editor_scroll.setStyleSheet("QScrollArea{border:none;}")
        rl.addWidget(self._editor_scroll, 1)

        self._editor_placeholder = QLabel(
            "⤢ Der Matrix-Editor ist in einem eigenen Fenster geöffnet.\n\n"
            "Zum Andocken das Fenster schließen oder erneut auf »Großes Fenster« tippen.")
        self._editor_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._editor_placeholder.setWordWrap(True)
        self._editor_placeholder.setStyleSheet("color:#8b949e; font-size:11px; padding:24px;")
        self._editor_placeholder.setVisible(False)
        rl.addWidget(self._editor_placeholder, 1)

        splitter.addWidget(right)
        layout.addWidget(splitter)

    # ── CRUD ─────────────────────────────────────────────────────────────────

    def _notify_change(self):
        """Bibliothek/andere Views ueber Funktions-Aenderung informieren."""
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.FUNCTION_CHANGED)
        except Exception:
            pass

    def _add(self):
        m = self._fm.new_rgb_matrix(name=f"Matrix {len(self._instances)+1}")
        # Programmer-Folgemodus: die neue Matrix sofort an die aktuell gewaehlte
        # Gruppe binden, damit sie nur unter DIESER Gruppe gelistet wird (Nutzer-
        # Wunsch: pro Gruppe sehen, welche Matrix-Effekte es gibt). Ohne aktive
        # Gruppe bleibt sie ungebunden (erscheint ueberall).
        if self._follow_selection:
            gname, _ = self._group_context()
            if gname:
                m.source_group = gname
        # new_rgb_matrix() -> FunctionManager.add() emittiert FUNCTION_CHANGED;
        # Liste (gefiltert) neu aufbauen und die neue Matrix selektieren.
        self._rebuild_from_state()
        for i, inst in enumerate(self._visible_instances()):
            if inst.id == m.id:
                self._list.setCurrentRow(i)
                break
        # Folgemodus: die neue Matrix sofort mit dem Gruppen-Grid versorgen, damit
        # nie die leere 8x4-Standardmatrix als „Phantom" sichtbar bleibt.
        # UI-91: ausdruecklich hier (Neuanlage) — und nur DIESE Matrix folgt
        # danach der Auswahl (_folgt_auswahl).
        if self._follow_selection and self._current is not None:
            self._folgt_id = m.id
            self._assign_from_selection()

    def _delete(self):
        row = self._list.currentRow()
        vis = self._visible_instances()
        if row < 0 or row >= len(vis):
            return
        # remove() emittiert FUNCTION_CHANGED -> _rebuild_from_state aktualisiert die
        # Liste und selektiert automatisch einen Nachbarn (oder leert bei n==0).
        self._fm.remove(vis[row].id)

    def _ist_dirty(self) -> bool:
        return (self._saved is not None and self._current is not None
                and self._editor_dict(self._current) != self._editor_dict(self._saved))

    def _frage_ungespeichert(self) -> str:
        """FM-85 (1): Rueckfrage bei ungespeicherten Aenderungen. Liefert
        ``"speichern"``, ``"verwerfen"`` oder ``"zurueck"`` (Test-Naht)."""
        name = self._saved.name if self._saved is not None else ""
        box = QMessageBox(QMessageBox.Icon.Question, "Ungespeicherte Änderungen",
                          f"„{name}“ hat ungespeicherte Änderungen.\n"
                          "Vor dem Wechsel speichern?",
                          QMessageBox.StandardButton.Save
                          | QMessageBox.StandardButton.Discard
                          | QMessageBox.StandardButton.Cancel, self)
        for knopf, text in ((QMessageBox.StandardButton.Save, "Speichern"),
                            (QMessageBox.StandardButton.Discard, "Verwerfen"),
                            (QMessageBox.StandardButton.Cancel, "Zurück")):
            b = box.button(knopf)
            if b is not None:
                b.setText(text)
        # Sicher vorbelegt: Enter/Esc gehen zurueck, nichts geht verloren.
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.setEscapeButton(QMessageBox.StandardButton.Cancel)
        with dialog_hilfe.offen(box):
            box.exec()
            geklickt = box.standardButton(box.clickedButton())
        if geklickt == QMessageBox.StandardButton.Save:
            return "speichern"
        if geklickt == QMessageBox.StandardButton.Discard:
            return "verwerfen"
        return "zurueck"

    def _select(self, row: int):
        vis = self._visible_instances()
        # FM-85 (1): Wechsel auf einen ANDEREN Effekt mit offenem Entwurf ->
        # erst fragen. Gleiche Matrix (Neuaufbau der Liste) bleibt still.
        if (0 <= row < len(vis) and self._saved is not None
                and vis[row].id != self._saved.id and self._ist_dirty()):
            ziel_id = vis[row].id
            alt_id = self._saved.id
            antwort = self._frage_ungespeichert()
            if antwort == "zurueck":
                alt = next((i for i, m in enumerate(self._visible_instances())
                            if m.id == alt_id), -1)
                self._list.blockSignals(True)
                self._list.setCurrentRow(alt)
                self._list.blockSignals(False)
                return
            if antwort == "speichern":
                self._save_edit()   # kann die Liste neu aufbauen (FUNCTION_CHANGED)
                vis = self._visible_instances()
                row = next((i for i, m in enumerate(vis) if m.id == ziel_id), -1)
                if row >= 0 and self._list.currentRow() != row:
                    self._list.setCurrentRow(row)
                    return
        if row < 0 or row >= len(vis):
            self._saved = None
            self._current = None
            self._sync_preview(None)
            return
        self._saved = vis[row]
        # UI-91: eine andere Zeile beendet das Folgen der frisch angelegten Matrix.
        if self._saved.id != self._folgt_id:
            self._folgt_id = None
        self._make_draft()
        self._sync_preview(self._current)
        self._load_ui(self._current)
        self._update_dirty()
        self._grid_abweichung_anzeigen()

    def _on_style_change(self, text: str):
        """Style-Combo hat sich geaendert: Sichtbarkeit anpassen, style-abhaengige
        Algorithmus-Parameter neu aufbauen (WP-2) + param_change."""
        try:
            style = MatrixStyle(text)
        except ValueError:
            style = MatrixStyle.RGB
        self._apply_style_visibility(style)
        # Der Style bestimmt mit, welche Algorithmus-Parameter relevant sind
        # (z. B. Random: Color- vs. Dimmer-Modus) -> Felder neu aufbauen.
        try:
            algo = RgbAlgorithm(self._algo_combo.wert())
        except ValueError:
            algo = RgbAlgorithm.PLAIN
        self._rebuild_param_fields(algo)
        if self._current is not None:
            self._load_params_into_widgets(self._current)
        self._param_change()
        # FM-46 (Review): der Weiss-Dimmer-Hinweis haengt am Stil (nur RGB/RGBW
        # fahren die Weiss-Achse) — nach dem Wechsel neu bewerten.
        self._update_assignment_ui()

    def _update_tempo_mode_visibility(self):
        """Blendet die bus-spezifischen Tempo-Regler aus, wenn kein Tempo-Bus
        gewaehlt ist (Frei-Lauf). „Tempo ×", „Tempo-Versatz" und „Taktgleich
        starten" wirken NUR im Bus-Sync-Pfad (rgb_matrix.py::_advance_step); im
        Frei-Lauf zaehlt allein „Geschwindigkeit" — die bleibt darum immer sichtbar.
        Reine Sichtbarkeit: die Werte bleiben im Modell erhalten (werden in
        _param_change unbedingt geschrieben) und tauchen unveraendert wieder auf,
        sobald wieder ein Bus gewaehlt wird — kein Datenverlust."""
        bus_active = bool(self._tempo_bus_combo.currentData())  # "" (Frei) -> False
        ft = getattr(self, "_tempo_form", None)
        for w in (self._tempo_mult_spin, self._tempo_phase_spin,
                  self._tempo_align_check):
            if ft is not None:
                lbl = ft.labelForField(w)
                if lbl is not None:
                    lbl.setVisible(bus_active)
            w.setVisible(bus_active)

    def _on_algo_change(self, text: str):
        """Algorithmus-Combo hat sich geaendert: Param-Felder dynamisch neu aufbauen."""
        try:
            algo = RgbAlgorithm(text)
        except ValueError:
            return
        self._rebuild_param_fields(algo)
        # Nur die vom Algorithmus genutzten Farbfelder zeigen (UI-01).
        self._apply_color_visibility()
        if self._current is not None:
            self._load_params_into_widgets(self._current)
        self._param_change()

    def _neues_param_formular(self):
        """Ersetzt das Formular der dynamischen Parameterfelder durch ein leeres.

        STAB-38: der Neuaufbau laeuft oft IM Signal eines dieser Felder — wer
        „Bewegung“ auf „Ping-Pong“ stellt, laesst damit „Laeufer-Anzahl“ und
        „Schweif“ verschwinden. Die alten Felder duerfen deshalb NICHT sofort
        geloescht werden (``QFormLayout.removeRow`` tat genau das): Qt arbeitet
        nach dem Signal auf der sendenden Auswahlbox weiter (Aufklappliste
        schliessen, ``activated`` senden) und griff dann in freigegebenen
        Speicher — harter Absturz ohne Python-Traceback.

        Darum: den ganzen Traeger aus dem Layout nehmen, verstecken und
        VERZOEGERT loeschen. Er lebt, bis die Ereignisschleife wieder dran ist,
        also bis das laufende Signal sicher zurueckgekehrt ist."""
        alt = self._param_traeger
        if alt is not None:
            self._param_box_layout.removeWidget(alt)
            # Bis das verzoegerte Loeschen greift, bliebe der alte Traeger sonst
            # an alter Stelle sichtbar (vgl. UI-64a).
            alt.hide()
            alt.deleteLater()
        self._param_traeger = QWidget(self._param_box)
        self._param_form = QFormLayout(self._param_traeger)
        self._param_form.setContentsMargins(0, 0, 0, 0)
        self._param_form.setSpacing(6)
        self._param_box_layout.addWidget(self._param_traeger)

    def _rebuild_param_fields(self, algo):
        """Baut die Param-Felder dynamisch aus den Algorithmus-Metadaten —
        gefiltert nach aktuellem Style und Bedingungen (WP-2): es werden nur die
        Parameter angezeigt (und spaeter geschrieben), die fuer den gewaehlten
        Style/Modus relevant sind."""
        from PySide6.QtWidgets import QSpinBox, QDoubleSpinBox, QCheckBox, QComboBox
        from src.core.engine.rgb_matrix_meta import visible_specs
        # alte Felder entfernen
        self._neues_param_formular()
        self._param_widgets = {}
        meta = ALGO_META.get(algo)
        # Richtung je Metadaten — ENG-22: und nur, wenn sie an dieser Stelle
        # ueberhaupt etwas tut. Bei `movement=bounce` ohne Rundenzaehler ist sie
        # beweisbar wirkungslos (beide Bahnformeln sind gerade Funktionen).
        from src.core.engine.rgb_matrix_meta import richtung_wirkt
        cur_p = dict(self._current.params) if self._current is not None else {}
        has_dir = richtung_wirkt(algo, cur_p)
        self._dir_label.setVisible(has_dir)
        self._dir_combo.setVisible(has_dir)
        self._apply_runner_step_visibility(algo)
        # Style + aktuelle Werte bestimmen, welche Specs relevant sind.
        style_value = self._style_combo.currentText()
        cur_params = dict(self._current.params) if self._current is not None else {}
        specs = visible_specs(algo, style_value, cur_params)
        # UI-12: hochgezogene Params (color_cycle) nicht im dynamischen Block bauen
        # — sie leben als feste Bedienelemente in der Farben-Gruppe.
        specs = [s for s in specs if s.key not in _PROMOTED_PARAM_KEYS]
        self._param_specs = specs
        if not specs:
            # Keine Algo-Parameter -> Box nur zeigen, wenn wenigstens die Richtung
            # relevant ist (z. B. SinePlasma: Richtung ja, Parameter nein).
            self._param_box.setVisible(has_dir)
            return
        for spec in specs:
            if spec.kind == "bool":
                w = QCheckBox(spec.label)
                if spec.tooltip:
                    w.setToolTip(spec.tooltip)
                w.toggled.connect(self._param_change)
                self._param_form.addRow("", w)
            elif spec.kind == "int":
                w = QSpinBox()
                w.setRange(int(spec.min), int(spec.max))
                w.setSingleStep(int(spec.step))
                w.setValue(int(spec.default))
                if spec.tooltip:
                    w.setToolTip(spec.tooltip)
                w.valueChanged.connect(self._param_change)
                self._param_form.addRow(spec.label + ":", w)
            elif spec.kind == "select":
                # Bewegungs-/Achsen-/Ursprungs-Auswahl (Phase 3). Die volle
                # Color-Sequence-/Action-UI folgt in Phase 5.
                w = QComboBox()
                for opt in spec.options:
                    # ParamSpec.options koennen interne Werte ODER
                    # (wert, label)-Paare sein (rgb_matrix_meta.py): den
                    # internen Wert IMMER als userData mitgeben, damit das
                    # Datenmodell den Wert (nicht das Label) erhaelt.
                    if isinstance(opt, (tuple, list)) and len(opt) == 2:
                        w.addItem(str(opt[1]), opt[0])
                    else:
                        w.addItem(option_label(opt, getattr(spec, "key", "")), opt)
                # Default ueber userData treffen (Fallback: angezeigter Text).
                _idx = w.findData(spec.default)
                if _idx >= 0:
                    w.setCurrentIndex(_idx)
                else:
                    w.setCurrentText(str(spec.default))
                if spec.tooltip:
                    w.setToolTip(spec.tooltip)
                w.currentTextChanged.connect(self._param_change)
                self._param_form.addRow(spec.label + ":", w)
            else:  # float
                w = QDoubleSpinBox()
                w.setRange(float(spec.min), float(spec.max))
                w.setSingleStep(float(spec.step))
                w.setValue(float(spec.default))
                if spec.tooltip:
                    w.setToolTip(spec.tooltip)
                w.valueChanged.connect(self._param_change)
                self._param_form.addRow(spec.label + ":", w)
            self._param_widgets[spec.key] = w
        if algo == RgbAlgorithm.MEDIA:
            self._medien_zeile_bauen()
        self._param_box.setVisible(True)
        self._apply_schweif_hinweis()

    # ── FM-81: Medium (Bild/GIF/Video) waehlen ──────────────────────────────
    def _medien_zeile_bauen(self):
        """Knopf „Medium wählen …" + Statuszeile fuer die Art „Bild/Video".
        Die Datei wird in den Medien-Ordner kopiert; die Show speichert nur
        den relativen Namen (``params["media_path"]``)."""
        from PySide6.QtWidgets import QPushButton, QLabel, QWidget, QVBoxLayout
        traeger = QWidget()
        lay = QVBoxLayout(traeger)
        lay.setContentsMargins(0, 0, 0, 0)
        knopf = QPushButton("Medium wählen …")
        knopf.setToolTip("Bild (PNG/JPG), animiertes GIF oder Video (MP4, MOV, WebM, "
                         "MKV, AVI …) auf die Matrix legen. Die Datei wird in den "
                         "Medien-Ordner neben den Show-Daten kopiert.")
        try:
            from src.ui.touch_keyboard import is_touch_mode
            if is_touch_mode():
                knopf.setMinimumHeight(44)
        except Exception:
            pass
        knopf.clicked.connect(self._medium_waehlen)
        status = QLabel()
        status.setWordWrap(True)
        lay.addWidget(knopf)
        lay.addWidget(status)
        self._medien_knopf = knopf
        self._medien_status = status
        self._param_form.addRow("Medium:", traeger)
        self._medien_status_auffrischen()

    def _medien_status_auffrischen(self):
        lbl = getattr(self, "_medien_status", None)
        if lbl is None or self._current is None:
            return
        from src.core.engine import matrix_media
        m = self._current
        rel = str(m.params.get("media_path", "") or "")
        erg = matrix_media.bilder(rel, m.cols, m.rows,
                                  str(m.params.get("media_fit", "fit")),
                                  m.params.get("media_rotation", "0"))
        if erg.video is not None and not erg.laedt:
            text = f"{rel} — {erg.video.beschreibung()}"
        elif erg.folge is not None:
            n = len(erg.folge.bilder)
            text = f"{rel} — {n} Bild{'er' if n != 1 else ''}"
        elif erg.laedt:
            text = f"{rel} — wird geladen …"
        else:
            text = erg.meldung
        try:
            lbl.setText(text)
        except RuntimeError:
            return
        if erg.laedt:
            # Das Dekodieren laeuft im Hintergrund: Status nachziehen, bis es
            # fertig ist. Kontext = Statuszeile — wird sie abgebaut (andere Art,
            # anderer Effekt), verfaellt der Nachlauf von selbst.
            try:
                QTimer.singleShot(150, lbl, self._medien_status_auffrischen)
            except RuntimeError:
                pass

    def medium_setzen(self, pfad: str) -> str:
        """Weist dem aktuellen Matrix-Effekt ein Medium zu (Datei wird in den
        Medien-Ordner kopiert, Dekodieren startet sofort im Hintergrund).
        Liefert den gespeicherten relativen Namen."""
        from src.core.engine import matrix_media
        if self._current is None or not pfad:
            return ""
        # FM-85 (3): erst pruefen, dann kopieren. Unbrauchbares (kaputtes Bild
        # oder Video, Video ohne PyAV) landet nicht im Medien-Ordner, das alte
        # Medium bleibt.
        fehler = matrix_media.pruefen(pfad)
        if fehler:
            lbl = getattr(self, "_medien_status", None)
            if lbl is not None:
                try:
                    lbl.setText(f"Nicht übernommen: {fehler}")
                except RuntimeError:
                    pass
            return ""
        rel = matrix_media.import_file(pfad)
        m = self._current
        m.params["media_path"] = rel
        matrix_media.vorbereiten(rel, m.cols, m.rows,
                                 str(m.params.get("media_fit", "fit")),
                                 m.params.get("media_rotation", "0"))
        self._medien_status_auffrischen()
        self._update_dirty()
        return rel

    def _medium_waehlen(self):
        from PySide6.QtWidgets import QFileDialog
        pfad, _ = QFileDialog.getOpenFileName(
            self, "Medium für die Matrix wählen", "",
            _medien_filter())
        if pfad:
            self.medium_setzen(pfad)

    def _apply_runner_step_visibility(self, algo=None):
        """ENG-37: Feld „Schrittweite“ nur beim Lauflicht mit linearer Bewegung
        (normal/Ping-Pong) zeigen. Reines Ein-/Ausblenden eines festen Feldes."""
        if algo is None:
            try:
                algo = RgbAlgorithm(self._algo_combo.wert())
            except ValueError:
                algo = None
        params = self._current.params if self._current is not None else {}
        sichtbar = (algo == RgbAlgorithm.CHASE and
                    str(params.get("movement", "normal")) in ("normal", "bounce"))
        self._runner_step_label.setVisible(sichtbar)
        self._runner_step_spin.setVisible(sichtbar)

    def _load_params_into_widgets(self, m):
        """Laedt die gespeicherten Param-Werte in die dynamisch erstellten Felder.
        Iteriert nur die tatsaechlich gebauten (style-/bedingungs-relevanten) Specs."""
        from PySide6.QtWidgets import QCheckBox
        for spec in getattr(self, "_param_specs", []):
            w = self._param_widgets.get(spec.key)
            if w is None:
                continue
            val = m.params.get(spec.key, spec.default)
            w.blockSignals(True)
            if spec.kind == "bool":
                w.setChecked(bool(val))
            elif spec.kind == "int":
                w.setValue(int(val))
            elif spec.kind == "select":
                # Index ueber userData (interner Wert) treffen; Fallback Text,
                # falls der gespeicherte Wert nicht als userData existiert.
                _idx = w.findData(val)
                if _idx >= 0:
                    w.setCurrentIndex(_idx)
                else:
                    w.setCurrentText(str(val))
            else:
                w.setValue(float(val))
            w.blockSignals(False)

    def _apply_style_visibility(self, style: MatrixStyle):
        """Zeigt/verbirgt style-spezifische Form-Zeilen."""
        is_dimmer = style == MatrixStyle.DIMMER
        is_shutter = style == MatrixStyle.SHUTTER

        # Dimmer-Bereich
        self._dim_form_label.setVisible(is_dimmer)
        self._imin_spin.setVisible(is_dimmer)
        self._imax_spin.setVisible(is_dimmer)
        # Shutter-Bereich
        self._shut_form_label.setVisible(is_shutter)
        self._smin_spin.setVisible(is_shutter)
        self._smax_spin.setVisible(is_shutter)
        # ENG-37/ENG-38: Modify gibt es in den Stilen Dimmer, RGB und RGBW.
        self._apply_modify_visibility(style)
        # ENG-42: „dunkle Lampen durchlassen" gibt es (vorerst) nur im Stil Dimmer.
        self._apply_durchlassen_visibility(style)
        # Farben-Zeile (C1/C2/C3 bzw. Sequence): Anzahl haengt von Style UND
        # Algorithmus ab. ZULETZT aufrufen, damit die Sichtbarkeit der ganzen
        # "Farben"-Gruppe den vollstaendigen, gerade gesetzten Zustand sieht.
        self._apply_color_visibility(style)

    def _apply_modify_visibility(self, style: MatrixStyle | None = None):
        """ENG-37: Haken freigeben/sperren und die Gruppe „Modify" zeigen.

        ★ Reine Sichtbarkeit (``setVisible``/``setEnabled``) auf FESTEN Feldern —
        hier wird nichts gebaut und nichts geloescht; die Methode laeuft auch aus
        dem ``toggled``-Signal des Hakens selbst (STAB-38)."""
        if style is None:
            try:
                style = MatrixStyle(self._style_combo.currentText())
            except ValueError:
                style = MatrixStyle.RGB
        erlaubt = style in _MODIFY_STILE
        farbe = style in (MatrixStyle.RGB, MatrixStyle.RGBW)
        self._cb_modify.setEnabled(erlaubt)
        self._cb_modify.setToolTip(
            "Der Effekt setzt seine Werte nicht, sondern verrechnet sie mit dem, "
            "was die Lampe gerade tut (addieren, abziehen, abdunkeln).\n"
            "Stil Dimmer: verrechnet die Helligkeit. Stil RGB/RGBW: verrechnet "
            "jeden Farbkanal einzeln und fasst den Dimmer nie an.\n"
            + _SCHWEIF_HINWEIS_MODIFY
            if erlaubt else
            "Modify-Effekte gibt es in den Stilen „Dimmer“, „RGB“ und „RGBW“.\n"
            "Ein Shutter ist eine Stellung, keine Menge — dort lässt sich nichts "
            "addieren oder abziehen. Ein hier noch gesetzter Haken wirkt nicht.")
        aktiv = erlaubt and self._cb_modify.isChecked()
        self._grp_modify.setVisible(aktiv)
        # ENG-40: die Kanalwahl gibt es nur fuer die Farbkanaele. Im Stil
        # Dimmer ist die Zeile weg — den Dimmer verrechnet der Stil selbst.
        self._modify_kanal_label.setVisible(farbe)
        self._modify_kanal_box.setVisible(farbe)
        kanaele = self._modify_kanalwahl_aus_feldern() if farbe else ()
        hinweis = ("Wirkt auf das, was die Lampe gerade tut — Effekte, Cuelisten, "
                   "Snaps und Grundhelligkeit — und vor den Mastern (Fader, "
                   "Grand Master, Blackout). Als Chaser-Schritt ist er gesperrt.")
        # ENG-40: „nur Dimmer" ist keine Kanalwahl, sondern der Stil Dimmer.
        nur_dimmer = ("Nur den Dimmer verrechnet ein Modify-Effekt im Stil "
                      "„Dimmer“ — er steht deshalb nicht bei „Wirkt auf“. ")
        if aktiv and farbe and kanaele:
            namen = ", ".join(MODIFY_KANAL_LABELS[k] for k in kanaele)
            hinweis = (f"Verändert nur: {namen}. Jeder dieser Kanäle wird um "
                       "die Helligkeit des Effekts an der Lampe verrechnet und "
                       "für sich bei 0 und 100 % gekappt; der Farbton des "
                       "Effekts zählt nicht. Alle anderen Kanäle bleiben "
                       "stehen. Lampen ohne einen angekreuzten Kanal bleiben "
                       "unberührt — es wird nichts umgerechnet. "
                       "Der Dimmer wird nie angefasst: eine dunkle Lampe bleibt "
                       "dunkel. " + nur_dimmer + hinweis)
        elif aktiv and farbe:
            # ENG-38: Farbe und Dimmer bleiben getrennt.
            hinweis = ("Verrechnet jeden Farbkanal einzeln (Rot, Grün, Blau"
                       + (", Weiß" if style == MatrixStyle.RGBW else "")
                       + "), jeder wird für sich bei 0 und 100 % gekappt. "
                       "Der Dimmer wird nie angefasst: eine dunkle Lampe bleibt "
                       "dunkel. Lampen nur mit Farbrad bleiben unberührt. "
                       + nur_dimmer + hinweis)
        elif aktiv and self._imin_spin.value() > 0:
            hinweis = ("Dimmer-Bereich „Min“ steht über 0: jede Lampe bekommt "
                       "diesen Grundbetrag ab. " + hinweis)
        self._modify_hint.setText(hinweis)
        self._apply_schweif_hinweis()

    def _apply_schweif_hinweis(self):
        """Tooltip des Feldes „Schweif (%)“ an den Modify-Haken anpassen.

        Entscheidung des Betreibers: der Schweif gehoert zum Effekt und wird
        mit verrechnet — der Haken „Modify-Effekt" stellt ihn NICHT um. Damit
        das nicht ueberrascht, steht es bei gesetztem Haken am Schweif-Feld.
        Das Feld ist ein dynamisches (wird je Algorithmus neu gebaut), darum
        laeuft diese Methode auch am Ende von ``_rebuild_param_fields``. Sie
        setzt nur einen Tooltip — kein Wert, kein Bauen, kein Loeschen."""
        w = getattr(self, "_param_widgets", {}).get("after_fade")
        if w is None:
            return
        tip = next((s.tooltip for s in getattr(self, "_param_specs", ())
                    if s.key == "after_fade"), "") or ""
        if (self._cb_modify.isChecked() and self._cb_modify.isEnabled()):
            tip = (tip + "\n" if tip else "") + _SCHWEIF_HINWEIS_MODIFY
        w.setToolTip(tip)

    def _modify_kanalwahl_aus_feldern(self) -> tuple:
        """ENG-40: die angekreuzten Kanaele in fester Reihenfolge (leer = Vorgabe)."""
        return tuple(k for k in MODIFY_KANAELE
                     if self._modify_kanal_cbs[k].isChecked())

    def _setze_modify_kanalwahl(self, kanaele) -> None:
        """Felder der Kanalwahl ohne Signale auf ``kanaele`` stellen."""
        gewaehlt = set(normalize_channels(kanaele))
        for k, cb in self._modify_kanal_cbs.items():
            cb.blockSignals(True)
            cb.setChecked(k in gewaehlt)
            cb.blockSignals(False)
        self._cb_modify_standard.blockSignals(True)
        self._cb_modify_standard.setChecked(not gewaehlt)
        self._cb_modify_standard.blockSignals(False)

    def _on_modify_kanal_toggled(self, _checked: bool = False):
        """Ein Kanal wurde an-/abgekreuzt: der Vorgabe-Haken folgt (an, sobald
        kein Kanal mehr angekreuzt ist), dann den Wert uebernehmen."""
        self._setze_modify_kanalwahl(self._modify_kanalwahl_aus_feldern())
        self._param_change()

    def _on_modify_standard_toggled(self, checked: bool = False):
        """Haken „Kanäle der Modify-Farbe": setzen = Auswahl zuruecksetzen.
        Abwaehlen ohne angekreuzten Kanal gibt es nicht — dann gilt die
        Vorgabe ohnehin, der Haken springt zurueck."""
        self._setze_modify_kanalwahl(
            () if checked else self._modify_kanalwahl_aus_feldern())
        self._param_change()

    def _on_modify_toggled(self, _checked: bool = False):
        """Haken „Modify-Effekt": Gruppe ein-/ausblenden, Wert uebernehmen."""
        self._apply_modify_visibility()
        self._param_change()

    def _on_durchlassen_toggled(self, _checked: bool = False):
        """ENG-42: Haken „Dunkle Lampen durchlassen" uebernehmen."""
        self._param_change()

    def _apply_durchlassen_visibility(self, style: MatrixStyle | None = None):
        """ENG-42: Haken freigeben/sperren — reine ``setEnabled``/Tooltip auf
        einem FESTEN Feld (STAB-38). Wirkt nur im Stil Dimmer und nicht bei
        einem Modify-Effekt (der setzt ohnehin nichts)."""
        if style is None:
            try:
                style = MatrixStyle(self._style_combo.currentText())
            except ValueError:
                style = MatrixStyle.RGB
        dimmer = style == MatrixStyle.DIMMER
        modify = self._cb_modify.isChecked() and self._cb_modify.isEnabled()
        self._cb_durchlassen.setEnabled(dimmer and not modify)
        if not dimmer:
            tip = ("„Dunkle Lampen durchlassen“ gibt es nur im Stil „Dimmer“. "
                   "Ein hier noch gesetzter Haken bleibt gemerkt, wirkt aber nicht.")
        elif modify:
            tip = ("Ein Modify-Effekt setzt keine Werte, er verrechnet sie — "
                   "eine dunkle Lampe verändert dort ohnehin nichts. Der Haken "
                   "wirkt nur bei einem normalen Effekt.")
        else:
            tip = ("Echter Läufer über einem Untergrund: Der Effekt setzt nur die "
                   "Lampen, die er gerade hell macht (Wert über 0, auch der "
                   "Schweif) — genau auf seinen Wert, wie ein normaler Effekt "
                   "in seiner Stufe. Die dunklen gibt er an das zurück, was "
                   "darunter läuft (anderer Effekt, Snap, Grundhelligkeit).\n"
                   "Anders als Modify „Addieren“: der legt obendrauf "
                   "(40 % + 70 % = 100 %), hier stehen genau 70 %.\n"
                   "Steht „Min“ im Dimmer-Bereich über 0, ist keine Lampe dunkel.")
        self._cb_durchlassen.setToolTip(tip)

    def _apply_color_visibility(self, style: MatrixStyle | None = None):
        """Zeigt nur so viele Farbfelder, wie der aktive Algorithmus auswertet.

        Farben sind nur bei RGB/RGBW-Style relevant; die konkrete Anzahl (0..3)
        liefert ALGO_META[algo].colors. So sieht man nur die Farben, die man
        tatsaechlich programmieren kann (z. B. Plain=1, Wipe=2, Color Scroll=3,
        Rainbow=0)."""
        if style is None:
            try:
                style = MatrixStyle(self._style_combo.currentText())
            except ValueError:
                style = MatrixStyle.RGB
        is_color = style in (MatrixStyle.RGB, MatrixStyle.RGBW)
        try:
            algo = RgbAlgorithm(self._algo_combo.wert())
        except ValueError:
            algo = RgbAlgorithm.PLAIN
        meta = ALGO_META.get(algo)
        n_colors = meta.colors if (meta and is_color) else (1 if is_color else 0)
        # M2: Der Sequence-Editor erscheint nur fuer Algorithmen, die die GANZE
        # Color-Sequence auswerten (meta.sequence). Wipe/Wave/SinePlasma/Windrad
        # haben colors>=2, nutzen aber nur feste c1/c2 -> dort feste Farbknoepfe
        # statt eines Sequence-Editors, der mehr verspricht als die Engine einloest.
        uses_seq = bool(meta and meta.sequence)
        # Abschnitt 6: Chase mit "Farbe pro Runde wechseln" nutzt die ganze
        # Color-Sequence -> Multi-Color-UI zeigen (statt nur Einzelfarbe).
        if (is_color and algo == RgbAlgorithm.CHASE
                and self._current is not None and self._current.params.get("color_cycle")):
            uses_seq = True
            n_colors = max(2, n_colors)
        # Sequence-Algorithmus → Color-Sequence-Feld (kanonische Multi-Color-UI mit
        # Popout); sonst so viele feste C1..Cn-Knoepfe wie der Algorithmus nutzt
        # (1..3); keine Farbe (0) → nichts.
        use_seq = is_color and uses_seq
        for i, (lbl, btn) in enumerate(zip(self._c_labels, self._color_btns)):
            visible = is_color and (not use_seq) and (i < n_colors)
            lbl.setVisible(visible)
            btn.setVisible(visible)
        self._color_label.setVisible(is_color and (not use_seq) and n_colors >= 1)
        self._seq_editor.setVisible(use_seq)
        self._seq_label.setVisible(use_seq)
        # UI-12: Die "Farbe pro Runde wechseln"-Checkbox ist nur fuer den Farb-Chase
        # relevant (RGB/RGBW + CHASE). Sie sitzt direkt in der Farben-Gruppe beim
        # Color-Sequence-Editor.
        cc_relevant = (is_color and algo == RgbAlgorithm.CHASE)
        self._cb_color_cycle.setVisible(cc_relevant)
        self._color_cycle_label.setVisible(cc_relevant)
        # #6: Farb-Reihenfolge + Intervall nur, wenn der Farb-Chase wirklich aktiv
        # ist (color_cycle an) — entspricht der when=color_cycle-Bedingung, die
        # diese Specs frueher im dynamischen Block hatten.
        cc_active = (cc_relevant and self._current is not None
                     and bool(self._current.params.get("color_cycle")))
        self._color_order_combo.setVisible(cc_active)
        self._color_order_label.setVisible(cc_active)
        self._color_interval_spin.setVisible(cc_active)
        self._color_interval_label.setVisible(cc_active)
        # ENG-08: "Dimmer pro Runde wechseln" + Dimmerwert-Sequenz sind das Pendant
        # fuer den Dimmer-Chase (DIMMER + CHASE). Bei aktivem dimmer_cycle ersetzt
        # die Sequenz den festen Min/Max-Bereich (der wird dann ausgeblendet).
        is_dimmer = (style == MatrixStyle.DIMMER)
        dc_relevant = (is_dimmer and algo == RgbAlgorithm.CHASE)
        dc_active = (dc_relevant and self._current is not None
                     and bool(self._current.params.get("dimmer_cycle")))
        self._cb_dimmer_cycle.setVisible(dc_relevant)
        self._dimmer_cycle_label.setVisible(dc_relevant)
        self._dimmer_seq_editor.setVisible(dc_active)
        self._dimmer_seq_label.setVisible(dc_active)
        # Min/Max-Bereich nur ohne aktive Dimmer-Sequenz (sonst irrelevant).
        self._dim_form_label.setVisible(is_dimmer and not dc_active)
        self._imin_spin.setVisible(is_dimmer and not dc_active)
        self._imax_spin.setVisible(is_dimmer and not dc_active)
        # Die ganze "Farben"-Gruppe ausblenden, wenn nichts darin sichtbar ist
        # (z. B. Rainbow ohne Farben bei RGB) — kein leerer Gruppenkasten.
        any_color = (
            (not self._seq_editor.isHidden())
            or any(not b.isHidden() for b in self._color_btns)
            or (not self._color_label.isHidden())
            or (not self._dim_form_label.isHidden())
            or (not self._shut_form_label.isHidden())
            or (not self._cb_color_cycle.isHidden())
            or (not self._cb_dimmer_cycle.isHidden())
            or (not self._dimmer_seq_editor.isHidden())
        )
        self._grp_colors.setVisible(any_color)

    def _load_ui(self, m: RgbMatrixInstance):
        # Guard: Beim Befüllen der Widgets aus dem Draft dürfen die Widget-
        # Signale (cols/rows/speed sind NICHT blockiert) NICHT _param_change
        # auslösen, sonst würden die noch-alten Werte der zuvor angezeigten
        # Matrix in den frisch erzeugten Draft zurückgeschrieben.
        self._loading = True
        try:
            self._name_edit.blockSignals(True)
            self._name_edit.setText(m.name)
            self._name_edit.blockSignals(False)
            self._algo_combo.blockSignals(True)
            self._algo_combo.setCurrentText(m.algorithm.value)
            self._algo_combo.blockSignals(False)
            self._style_combo.blockSignals(True)
            self._style_combo.setCurrentText(m.style.value)
            self._style_combo.blockSignals(False)
            self._cols_spin.setValue(m.cols)
            self._rows_spin.setValue(m.rows)
            self._speed_spin.setValue(m.matrix_speed)
            _bi = self._tempo_bus_combo.findData(getattr(m, "tempo_bus_id", "Global"))
            self._tempo_bus_combo.setCurrentIndex(_bi if _bi >= 0 else 0)
            self._tempo_mult_spin.setValue(
                float(getattr(m, "tempo_multiplier", 1.0)))
            self._tempo_phase_spin.setValue(
                float(getattr(m, "phase_offset", 0.0)))
            self._tempo_align_check.setChecked(bool(getattr(m, "align_on_start", True)))
            # Bus-spezifische Regler je nach geladenem Tempo-Bus ein-/ausblenden
            # (setCurrentIndex feuert das Signal nicht, wenn der Index gleich bleibt).
            self._update_tempo_mode_visibility()
            self._stufe_combo.setze_zahl(getattr(m, "priority", 0))
            self._env_in_spin.setValue(float(getattr(m, "env_fade_in", 0.0)))
            self._env_out_spin.setValue(float(getattr(m, "env_fade_out", 0.0)))
            _ci = self._env_curve_combo.findData(getattr(m, "env_curve", "linear"))
            self._env_curve_combo.setCurrentIndex(_ci if _ci >= 0 else 0)
            # Neue Style-Felder laden
            self._imin_spin.blockSignals(True)
            self._imin_spin.setValue(m.intensity_min)
            self._imin_spin.blockSignals(False)
            self._imax_spin.blockSignals(True)
            self._imax_spin.setValue(m.intensity_max)
            self._imax_spin.blockSignals(False)
            self._smin_spin.blockSignals(True)
            self._smin_spin.setValue(m.shutter_min)
            self._smin_spin.blockSignals(False)
            self._smax_spin.blockSignals(True)
            self._smax_spin.setValue(m.shutter_max)
            self._smax_spin.blockSignals(False)
            self._c1_btn._color = m.color1; self._c1_btn._update_style()
            self._c2_btn._color = m.color2; self._c2_btn._update_style()
            self._c3_btn._color = m.color3; self._c3_btn._update_style()
            # Color-Sequence-Editor an die Draft-Sequence binden (mutiert sie direkt).
            self._seq_editor.set_sequence(m.colors)
            # UI-12: "Farbe pro Runde wechseln" sitzt jetzt fest in der Farben-
            # Gruppe (nicht mehr im dynamischen Param-Block) -> hier laden.
            self._cb_color_cycle.blockSignals(True)
            self._cb_color_cycle.setChecked(bool(m.params.get("color_cycle", False)))
            self._cb_color_cycle.blockSignals(False)
            # #6: Farb-Reihenfolge + Intervall (jetzt fest in der Farben-Gruppe).
            self._color_order_combo.blockSignals(True)
            _coi = self._color_order_combo.findData(m.params.get("color_order", "normal"))
            self._color_order_combo.setCurrentIndex(_coi if _coi >= 0 else 0)
            self._color_order_combo.blockSignals(False)
            self._color_interval_spin.blockSignals(True)
            self._color_interval_spin.setValue(int(m.params.get("color_interval", 1)))
            self._color_interval_spin.blockSignals(False)
            # ENG-37: Schrittweite (festes Feld).
            self._runner_step_spin.blockSignals(True)
            try:
                self._runner_step_spin.setValue(int(m.params.get("runner_step", 1)))
            except (TypeError, ValueError):
                self._runner_step_spin.setValue(1)
            self._runner_step_spin.blockSignals(False)
            # ENG-08: Dimmer-Sequenz an die Draft-Sequence binden + Checkbox laden.
            self._dimmer_seq_editor.set_sequence(m.dimmer_levels)
            self._cb_dimmer_cycle.blockSignals(True)
            self._cb_dimmer_cycle.setChecked(bool(m.params.get("dimmer_cycle", False)))
            self._cb_dimmer_cycle.blockSignals(False)
            # ENG-37: Modify-Felder (fest) befuellen; Sichtbarkeit setzt
            # _apply_style_visibility gleich darunter.
            self._cb_modify.blockSignals(True)
            self._cb_modify.setChecked(bool(getattr(m, "modify", False)))
            self._cb_modify.blockSignals(False)
            # ENG-42: Haken „Dunkle Lampen durchlassen".
            self._cb_durchlassen.blockSignals(True)
            self._cb_durchlassen.setChecked(
                bool(getattr(m, "dunkle_durchlassen", False)))
            self._cb_durchlassen.blockSignals(False)
            self._modify_mode_combo.blockSignals(True)
            _mi = self._modify_mode_combo.findData(getattr(m, "modify_mode", "add"))
            self._modify_mode_combo.setCurrentIndex(_mi if _mi >= 0 else 0)
            self._modify_mode_combo.blockSignals(False)
            self._modify_strength_spin.blockSignals(True)
            self._modify_strength_spin.setValue(
                int(getattr(m, "modify_strength", 100)))
            self._modify_strength_spin.blockSignals(False)
            self._setze_modify_kanalwahl(getattr(m, "modify_channels", ()))
            self._apply_style_visibility(m.style)
            # I2.4: Algorithmus-Parameter laden (erst Felder aufbauen, dann Werte laden)
            self._dir_combo.blockSignals(True)
            self._dir_combo.setCurrentIndex(1 if m.direction == "reverse" else 0)
            self._dir_combo.blockSignals(False)
            self._rebuild_param_fields(m.algorithm)
            self._load_params_into_widgets(m)
            n = sum(1 for f in m.fixture_grid if f is not None)
            luecken = len(m.fixture_grid) - n
            suffix = f", {luecken} Lücken" if luecken else ""
            self._grid_label.setText(f"{m.rows}×{m.cols} = {n} Fixtures{suffix}")
        finally:
            self._loading = False

    def _name_change(self, text: str):
        # Name ist deferred wie alle anderen Felder: er landet nur im Draft und
        # erzeugt damit einen Dirty-State. Erst beim Speichern wird er in die
        # echte Instanz uebernommen und die Bibliothek benachrichtigt (sonst
        # bliebe der alte Name in der Ordnerstruktur stehen). Der Listeneintrag
        # zeigt den Draft-Namen als Live-Vorschau.
        if self._current is None:
            return
        self._current.name = text
        row = self._list.currentRow()
        if row >= 0 and self._list.item(row) is not None:
            self._list.item(row).setText(text)
        self._update_dirty()

    def _param_change(self):
        if self._current is None or self._loading:
            return
        self._current.algorithm = RgbAlgorithm(self._algo_combo.wert())
        try:
            self._current.style = MatrixStyle(self._style_combo.currentText())
        except ValueError:
            self._current.style = MatrixStyle.RGB
        self._current.cols  = self._cols_spin.value()
        self._current.rows  = self._rows_spin.value()
        self._current.matrix_speed = self._speed_spin.value()
        self._current.tempo_bus_id = str(
            self._tempo_bus_combo.currentData() or "")
        self._current.tempo_multiplier = self._tempo_mult_spin.value()
        self._current.phase_offset = self._tempo_phase_spin.value()
        self._current.align_on_start = self._tempo_align_check.isChecked()
        # drive_intensity wird nicht mehr aus UI gesetzt (bleibt im Datenmodell).
        # Farben werden separat ueber _on_color_button / _on_sequence_changed
        # geschrieben (nicht hier, sonst wuerde eine laengere Color-Sequence bei
        # jeder Param-Aenderung auf die ersten 3 Knopf-Farben gekuerzt).
        self._current.intensity_min = self._imin_spin.value()
        self._current.intensity_max = self._imax_spin.value()
        self._current.shutter_min = self._smin_spin.value()
        self._current.shutter_max = self._smax_spin.value()
        self._current.priority = self._stufe_combo.zahl()
        # ENG-37: Modify-Kennzeichnung. Art und Staerke bleiben auch bei
        # entferntem Haken gemerkt.
        self._current.modify = self._cb_modify.isChecked()
        self._current.modify_mode = self._modify_mode_combo.currentData() or "add"
        self._current.modify_strength = self._modify_strength_spin.value()
        # ENG-40: Kanalwahl; bleibt wie Art und Staerke auch ohne Haken und
        # im Stil Dimmer gemerkt.
        self._current.modify_channels = self._modify_kanalwahl_aus_feldern()
        self._apply_modify_visibility()
        # ENG-42: bleibt auch in anderen Stilen gemerkt (wirkt dort nicht).
        self._current.dunkle_durchlassen = self._cb_durchlassen.isChecked()
        self._apply_durchlassen_visibility()
        self._current.env_fade_in = self._env_in_spin.value()
        self._current.env_fade_out = self._env_out_spin.value()
        self._current.env_curve = self._env_curve_combo.currentData() or "linear"
        # I2.4: Richtung + dynamische Algorithmus-Parameter schreiben
        self._current.direction = "reverse" if self._dir_combo.currentText().startswith("Rück") else "forward"
        from PySide6.QtWidgets import QCheckBox, QSpinBox, QDoubleSpinBox, QComboBox
        # Es werden NUR die aktuell gebauten (style-/bedingungs-relevanten) Felder
        # geschrieben (WP-2/Abschnitt 3/10) — kein Cross-Overwrite Dimmer/Color/Effect.
        for key, w in self._param_widgets.items():
            if isinstance(w, QCheckBox):
                self._current.params[key] = w.isChecked()
            elif isinstance(w, QComboBox):
                # Internen Wert (userData) schreiben; Fallback auf den
                # angezeigten Text, falls keine userData gesetzt ist.
                _data = w.currentData()
                self._current.params[key] = _data if _data is not None else w.currentText()
            elif isinstance(w, QSpinBox):
                self._current.params[key] = w.value()
            elif isinstance(w, QDoubleSpinBox):
                self._current.params[key] = float(w.value())
        # UI-12 / ENG-08: color_cycle (Farb-Chase) bzw. dimmer_cycle (Dimmer-Chase)
        # leben als feste Checkboxen in der Farben-Gruppe. Nur fuer den passenden
        # Style + CHASE schreiben, damit fremde Algorithmen/Styles keinen toten Key
        # bekommen (und sich Farb-/Dimmer-Zyklus nicht gegenseitig setzen).
        if self._current.algorithm == RgbAlgorithm.CHASE:
            # ENG-37: Schrittweite. Die Vorgabe 1 wird NICHT gespeichert — eine
            # Show ohne Schrittweite bleibt auch nach dem Bearbeiten byte-gleich.
            _sw = self._runner_step_spin.value()
            if _sw == 1:
                self._current.params.pop("runner_step", None)
            else:
                self._current.params["runner_step"] = _sw
            if self._current.style in (MatrixStyle.RGB, MatrixStyle.RGBW):
                self._current.params["color_cycle"] = self._cb_color_cycle.isChecked()
                # #6: abhaengige Farb-Cycle-Regler (fest in der Farben-Gruppe).
                self._current.params["color_order"] = (
                    self._color_order_combo.currentData() or "normal")
                self._current.params["color_interval"] = self._color_interval_spin.value()
            elif self._current.style == MatrixStyle.DIMMER:
                self._current.params["dimmer_cycle"] = self._cb_dimmer_cycle.isChecked()
        # Sichtbarkeit kann sich durch die eben geschriebenen Werte aendern
        # (z. B. mode=strobe -> Strobe-Rate, color_cycle=an -> Farb-Reihenfolge +
        # Color-Sequence). Felder bei Bedarf neu aufbauen.
        self._refresh_param_visibility()
        self._update_dirty()

    def _refresh_param_visibility(self):
        """Baut die Param-Felder neu auf, wenn sich durch geaenderte Werte die
        Menge der relevanten Parameter veraendert hat (WP-2). Verhindert Endlos-
        Schleifen, da nur bei tatsaechlicher Aenderung neu aufgebaut wird."""
        if self._current is None:
            return
        try:
            algo = RgbAlgorithm(self._algo_combo.wert())
        except ValueError:
            return
        from src.core.engine.rgb_matrix_meta import visible_specs
        # UI-12: color_cycle ist hochgezogen (feste Checkbox) -> beim Soll/Ist-
        # Vergleich der dynamischen Keys herausfiltern, sonst rebuildet die Form
        # endlos (Key in visible_specs, aber nie als Widget gebaut).
        new_keys = [s.key for s in visible_specs(
            algo, self._style_combo.currentText(), self._current.params)
            if s.key not in _PROMOTED_PARAM_KEYS]
        if new_keys != list(self._param_widgets.keys()):
            self._rebuild_param_fields(algo)
            self._load_params_into_widgets(self._current)
        else:
            # ENG-37: Bewegung kann wechseln, ohne dass sich die Feldmenge
            # aendert (Ping-Pong <-> Ring) — die Schrittweite trotzdem nachziehen.
            self._apply_runner_step_visibility(algo)
        # Color-Sequence vs. Einzelfarbe kann ebenfalls vom color_cycle abhaengen.
        self._apply_color_visibility()

    # ── Farben (Einzel-Knopf + Sequence-Editor) ───────────────────────────────

    def _on_color_button(self, idx: int, color: Color):
        """Schreibt eine einzelne Farbe (C1..C3-Knopf) in die Draft-Sequence."""
        if self._current is None:
            return
        self._current._set_seq_color(idx, color)
        # Editor spiegelt denselben Sequence-Zustand (falls sichtbar).
        self._seq_editor.set_sequence(self._current.colors)
        self._update_dirty()

    def _on_sequence_changed(self):
        """Der Sequence-Editor hat die Draft-Farbliste (per Referenz) veraendert."""
        if self._current is None:
            return
        # Einzel-Knopf-Anzeige mit den ersten Farben synchron halten.
        for i, btn in enumerate(self._color_btns):
            btn._color = self._current.colors.color_at(i)
            btn._update_style()
        self._update_dirty()

    def _on_dimmer_sequence_changed(self):
        """ENG-08: Der Dimmer-Sequence-Editor hat die Draft-Stufenliste (per
        Referenz) veraendert -> nur Dirty-State aktualisieren."""
        if self._current is None:
            return
        self._update_dirty()

    def _toggle_editor_popout(self):
        """Koppelt den GANZEN Matrix-Editor in ein grosses, scrollbares Fenster
        aus / dockt ihn zurueck. Loest das Platzproblem bei vielen Einstellwerten:
        statt im schmalen Tab arbeitet man in einem frei vergroesserbaren Fenster."""
        if self._editor_window is not None:
            self._editor_window.close()      # → finished → _redock_editor
            return
        body = self._editor_scroll.takeWidget()
        if body is None:
            return
        win = QDialog(self)
        win.setWindowTitle("Matrix-Editor")
        win.setModal(False)
        wl = QVBoxLayout(win)
        wl.setContentsMargins(6, 6, 6, 6)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(body)
        sc.setStyleSheet("QScrollArea{border:none;}")
        wl.addWidget(sc)
        win.resize(760, 980)
        win.finished.connect(self._redock_editor)
        self._editor_window = win
        self._editor_window_scroll = sc
        self._btn_editor_popout.setText("⤡ Andocken")
        self._editor_scroll.setVisible(False)
        self._editor_placeholder.setVisible(True)
        win.show()
        # UXT-07: das nicht-modale Fenster sonst hinter dem (maximierten)
        # Hauptfenster -> wirkte wie "kein Effekt". In den Vordergrund holen.
        win.raise_()
        win.activateWindow()

    def _redock_editor(self):
        """Holt den Editor-Koerper aus dem Fenster zurueck in die Inline-Ansicht."""
        if self._editor_window is None:
            return
        try:
            body = self._editor_window_scroll.takeWidget()
            if body is not None:
                self._editor_scroll.setWidget(body)
            self._editor_scroll.setVisible(True)
            self._editor_placeholder.setVisible(False)
            self._btn_editor_popout.setText("⤢ Großes Fenster")
        except RuntimeError:
            pass  # Widgets beim Layout-Wechsel zerstoert
        self._editor_window = None

    def _start(self):
        # Gestartet wird immer die gespeicherte (echte) Instanz im FunctionManager.
        if self._saved:
            self._fm.start(self._saved.id)

    def _stop(self):
        # Gestoppt wird immer die gespeicherte (echte) Instanz im FunctionManager.
        if self._saved:
            self._fm.stop(self._saved.id)

    # ── Draft / Dirty-State ───────────────────────────────────────────────────

    #: UI-80: Felder der Function-Basis, die NICHT dieser Editor bearbeitet.
    #: ``speed``/``intensity`` setzen die VC-Regler „Effekt-Tempo" und
    #: „Effekt-Helligkeit" am laufenden Effekt, ``folder`` die Bibliothek. Der
    #: Entwurf uebernimmt sie (die Vorschau laeuft so schnell wie der echte
    #: Effekt), aber sie zaehlen nicht als Aenderung und werden beim Speichern
    #: nicht zurueckgeschrieben (``apply_dict`` fasst sie nicht an).
    _FREMDE_BASISFELDER = ("speed", "intensity", "folder")

    def _stufe_von_aussen(self, ids):
        """ENG-35: Die Stufe der geoeffneten Matrix wurde anderswo geaendert
        (Ansicht „Prioritäten“, Rueckgaengig). Arbeitskopie und Feld ziehen
        nach — sonst schriebe das naechste Speichern die alte Stufe zurueck.
        Kein Neuaufbau, nur dieser eine Wert."""
        saved = getattr(self, "_saved", None)
        if saved is None or getattr(saved, "id", None) not in ids:
            return
        try:
            z = int(getattr(saved, "priority", 0))
            if self._current is not None:
                self._current.priority = z
            self._stufe_combo.setze_zahl(z)
            self._update_dirty()
        except RuntimeError:
            pass

    def _make_draft(self):
        """Erzeugt einen Draft (Arbeitskopie) aus self._saved."""
        if self._saved is None:
            self._current = None
        else:
            self._current = RgbMatrixInstance.from_dict(self._saved.to_dict())
            for feld in self._FREMDE_BASISFELDER:
                setattr(self._current, feld, getattr(self._saved, feld))

    def _editor_dict(self, inst) -> dict:
        """Was der Editor an ``inst`` bearbeiten kann — der Massstab fuer
        „ungespeicherte Aenderungen". Ohne die fremden Basisfelder: ein
        VC-Regler, der das Tempo der Matrix veraendert, ist keine Aenderung
        im Editor (UI-80: sonst stand der Hinweis an jeder Matrix mit
        Regler-Tempo ungleich 1, und „Speichern" bekam ihn nie weg)."""
        d = inst.to_dict()
        for feld in self._FREMDE_BASISFELDER:
            d.pop(feld, None)
        return d

    def _save_edit(self):
        """Kopiert alle editierbaren Felder vom Draft in die gespeicherte Instanz."""
        if self._saved is None or self._current is None:
            return
        self._saved.apply_dict(self._current.to_dict())
        # Im Programmer-Folgemodus beim Speichern an die aktuell gewaehlte Gruppe
        # binden. So „organisiert" man auch bestehende (ungebundene) Matrizen: unter
        # einer Gruppe oeffnen + speichern -> die Matrix erscheint danach nur noch
        # unter dieser Gruppe. Bindung per Name (stabil ueber Show-Save/Load).
        if self._follow_selection:
            gname, _ = self._group_context()
            # FM-85 (Pruefung): nur binden, wenn die Matrix in DIESER Gruppe
            # ueberhaupt gelistet ist. Nach einem Gruppenwechsel mit offenem
            # Entwurf (Rueckfrage -> Speichern/Zurueck) gehoert sie weiter zu
            # ihrer alten Gruppe und darf nicht umgebunden werden.
            sid = self._saved.id
            if gname and any(m.id == sid for m in self._visible_instances()):
                self._saved.source_group = gname
                self._current.source_group = gname  # Draft synchron (kein dirty)
        # UI-91: gespeichert = fest gebunden, folgt der Auswahl nicht mehr.
        self._folgt_id = None
        self._update_dirty()
        self._notify_change()

    def _reset_edit(self):
        """Verwirft den Draft und klont neu aus der gespeicherten Instanz."""
        if self._saved is None:
            return
        self._make_draft()
        self._sync_preview(self._current)
        self._load_ui(self._current)
        # Live-Vorschau des Namens in der Liste auf den gespeicherten Wert zurueck.
        row = self._list.currentRow()
        if row >= 0 and self._list.item(row) is not None:
            self._list.item(row).setText(self._saved.name)
        self._update_dirty()

    def _update_dirty(self):
        """Aktualisiert Dirty-Label und Button-Zustand."""
        dirty = (
            self._saved is not None
            and self._current is not None
            and self._editor_dict(self._current) != self._editor_dict(self._saved)
        )
        self._dirty_lbl.setText("● ungespeicherte Änderungen" if dirty else "")
        self._btn_save.setEnabled(dirty)
        self._btn_reset.setEnabled(dirty)

    def _enable_follow_selection(self):
        """Einbettungs-Modus im Programmer: die Liste ist auf die aktive Gruppe
        gefiltert. Der Auswahl FOLGT nur eine hier frisch angelegte Matrix
        (UI-91, _folgt_auswahl); jede andere bekommt die Auswahl ueber den Knopf
        „Auswahl übernehmen"."""
        # UI-91: der Knopf bleibt sichtbar — er ist die ausdrueckliche Handlung.
        self._btn_from_sel.setText("Auswahl übernehmen")
        self._btn_from_sel.setToolTip(
            "Setzt das Raster dieser Matrix auf die links im Programmer gewählte "
            "Gruppe bzw. Auswahl. Eine gespeicherte Matrix ändert ihr Raster nur "
            "über diesen Knopf.")
        self._btn_from_sel.setVisible(True)
        self._btn_auto_assign.setVisible(False)
        # FM-22: „Raster aus Gerät" setzt das Grid VON HAND — an einer frisch
        # angelegten, folgenden Matrix wuerde der naechste SELECTION_CHANGED es
        # sofort wieder ueberschreiben. Ein Knopf, dessen Wirkung Sekunden
        # spaeter verschwindet, ist schlimmer als keiner.
        # Der Muster-Assistent liest das Grid nur und bleibt deshalb sichtbar.
        self._btn_panel_grid.setVisible(False)
        self._grid_box.setTitle("Geräte")
        self._grid_label.setText("Mit „+ Neu“ entsteht eine Matrix für die "
                                 "links gewählte Gruppe.")
        # KEIN Auto-Anlegen mehr: frueher wurde hier eine 8x4-Standardmatrix erzeugt.
        # Solange noch keine Gruppe/Geraete gewaehlt waren (oder die Grid-Uebernahme
        # nicht griff), blieb diese leere Standardmatrix als „Phantom" sichtbar.
        # Stattdessen bleibt die Liste leer (mit Hinweis im Kopf), bis der Nutzer mit
        # „+ Neu" eine Matrix fuer die aktive Gruppe anlegt — diese bekommt dann
        # sofort das Gruppen-Grid (kein Phantom mehr).
        try:
            from src.core.sync import get_sync, SyncEvent
            # weak_slot statt Lambda: der globale Bus hielte das self-fangende
            # Lambda sonst fuer immer -> Wrapper-Pin ueber den C++-Tod hinaus
            # (STAB-03-Falle). Nach dem View-Tod ist der Callback ein No-Op.
            get_sync().subscribe(
                SyncEvent.SELECTION_CHANGED,
                weak_slot(self._sync_follow_selection),
            )
        except Exception as e:
            print(f"[rgb_matrix_view] follow subscribe error: {e}")
        self._sync_follow_selection()

    def _sync_follow_selection(self):
        """Auswahl-/Gruppenwechsel im Programmer: Liste auf die aktive Gruppe
        filtern. Nur eine hier frisch angelegte Matrix bekommt dabei das Raster
        der Auswahl (UI-91, _folgt_auswahl); an jeder anderen wird nur angezeigt,
        ob ihr Raster von der Auswahl abweicht."""
        # WURZEL-FIX (2026-06-24): Follow-Grid-Uebernahme NUR, waehrend diese
        # eingebettete Matrix-Editor-Seite wirklich sichtbar/aktiv ist. Sonst wuerde
        # eine Auswahländerung in einem ANDEREN Tab (z. B. Virtual Console) das
        # fixture_grid der gespielten Matrix im Hintergrund ueberschreiben/leeren
        # (_assign_from_selection setzt _current.fixture_grid = Auswahl/Gruppe) ->
        # eine per VC getriggerte RGB-Matrix verloere ihr Grid. Beim Sichtbarwerden
        # holt showEvent den Sync nach. Spiegelt efx_view._sync_follow_selection.
        try:
            if not self.isVisible():
                return
        except Exception:
            pass
        try:
            # Gefilterte Liste neu aufbauen (setzt _saved auf eine Matrix der Gruppe).
            self._rebuild_from_state()
            vis = self._visible_instances()
            if self._saved is None and vis:
                self._list.setCurrentRow(0)
            if self._saved is None:
                self._update_group_header()
                return
            # UI-84: _assign_from_selection schreibt das Grid LIVE in die
            # gespeicherte Matrix (_current UND _saved). Waehrend eine Show
            # geladen wird, ist ein SELECTION_CHANGED/GROUP_CHANGED nur
            # Nebenwirkung des Ladens -> nur Anzeige neu, Grid unangetastet.
            if self._folgt_auswahl() and not _show_laedt():
                self._assign_from_selection()
            else:
                self._grid_abweichung_anzeigen()
            self._update_group_header()
        except RuntimeError:
            pass  # Widget beim Layout-Wechsel gelöscht

    def _folgt_auswahl(self) -> bool:
        """UI-91: Folgt die angezeigte Matrix der Programmer-Auswahl? Nur die in
        diesem Editor frisch angelegte (``_folgt_id``). Eine gespeicherte Matrix
        aendert ihr Raster nie von selbst — nicht beim Oeffnen des Reiters, nicht
        bei einer vorgewaehlten Zeile und nicht beim Auswahlwechsel."""
        return bool(self._follow_selection and self._saved is not None
                    and self._folgt_id is not None
                    and self._saved.id == self._folgt_id)

    @staticmethod
    def _raster_schluessel(cols, rows, fixture_grid, head_grid, weiss_grid):
        """Vergleichsform eines Rasters; eine Achse nur aus None gilt als leer."""
        def _achse(werte):
            werte = list(werte or [])
            return werte if any(w is not None for w in werte) else []
        return (int(cols), int(rows), list(fixture_grid or []),
                _achse(head_grid), _achse(weiss_grid))

    def _grid_abweichung_anzeigen(self):
        """UI-91: Raster-Zeile einer NICHT folgenden Matrix im Programmer — nennt
        das gespeicherte Raster und ob die Auswahl davon abweicht. Schreibt
        nichts in die Matrix."""
        if not self._follow_selection or self._folgt_auswahl():
            return
        m = self._saved
        if m is None:
            return
        try:
            n = sum(1 for f in m.fixture_grid if f is not None)
            text = f"{m.rows}×{m.cols} = {n} Fixtures gespeichert"
            raster, _t = self._auswahl_raster()
            if raster is not None and (
                    self._raster_schluessel(**raster) != self._raster_schluessel(
                        m.cols, m.rows, m.fixture_grid,
                        getattr(m, "head_grid", []),
                        getattr(m, "weiss_grid", []))):
                text += " – weicht von der Auswahl ab"
            self._grid_label.setText(text)
        except RuntimeError:
            pass  # Widget beim Layout-Wechsel gelöscht
        except Exception as e:
            print(f"[rgb_matrix_view] ERROR: Raster-Vergleich: {e}")

    def _auswahl_raster(self):
        """Raster, das die Programmer-Auswahl ergaebe — nur lesend.

        Liefert ``(raster, text)``: ``raster`` ist ein dict mit ``cols``,
        ``rows``, ``fixture_grid``, ``head_grid``, ``weiss_grid`` — oder None,
        wenn es nichts zu uebernehmen gibt (``text`` sagt dann warum).
        Gruppen-Pfad: echtes 2D-Grid inkl. Luecken; sonst 1×N aus der losen
        Einzel-/Mehrfachauswahl."""
        from src.core.app_state import get_state
        state = get_state()

        # 1) Gruppen-Pfad: echtes 2D-Grid inkl. Luecken aus der aktiven Gruppe
        gid = None
        try:
            gid = state.get_selected_group_id()
        except Exception:
            gid = None
        if gid is not None:
            eng = getattr(state, "_show_engine", None)
            if eng is not None:
                try:
                    import json
                    from sqlalchemy.orm import Session
                    from src.core.database.models import FixtureGroup
                    from src.core.engine.rgb_matrix import (
                        grids_from_positions, weiss_grid_from_positions)
                    with Session(eng) as s:
                        g = s.get(FixtureGroup, gid)
                        # FM-20: Untergruppen-Bloecke aufloesen, solange die
                        # Session offen ist.
                        # Das Raster waechst mit einem ueberstehenden Block mit
                        # (sonst verwirft grids_from_positions dessen Zellen).
                        from src.core.database.models import aufgeloestes_raster
                        g_cols, g_rows, positions = (
                            aufgeloestes_raster(g, s) if g is not None else (1, 1, {}))
                    if g is not None:
                        # FM-16: fixture_grid + head_grid parallel (Pro-Kopf-Zellen
                        # "fid:head" tragen einen Kopf-Index; reine fids -> None).
                        grid, head_grid = grids_from_positions(positions, g_cols, g_rows)
                        # ★ FM-41: die Weiss-Zellen kommen als EIGENE Liste
                        # daneben. In `grid` sind sie bewusst Luecken (None) —
                        # so sieht jeder Konsument ohne Achsenkenntnis nichts
                        # statt etwas Falsches (s. `weiss_grid_from_positions`).
                        weiss_grid = weiss_grid_from_positions(positions, g_cols, g_rows)
                        n = sum(1 for f in grid if f is not None)
                        n_weiss = sum(1 for w in weiss_grid if w is not None)
                        # FM-41: Weiss-Zellen sind in `grid` Luecken — sie hier
                        # als solche zu zaehlen waere zwar wahr, aber
                        # irrefuehrend („da fehlt was", obwohl da etwas steht).
                        luecken = len(grid) - n - n_weiss
                        _weiss_text = f", {n_weiss} Weiß-Segmente" if n_weiss else ""
                        return (dict(cols=g_cols, rows=g_rows, fixture_grid=grid,
                                     head_grid=head_grid, weiss_grid=weiss_grid),
                                f"{g_rows}×{g_cols} = {n} Fixtures{_weiss_text}, "
                                f"{luecken} Lücken (Gruppe »{g.name}«)")
                except Exception as e:
                    print(f"[rgb_matrix_view] ERROR: Gruppen-Grid: {e}")
                    # weiter zum Fallback

        # 2) Fallback: lose Auswahl -> 1×N (bisheriges Verhalten)
        try:
            fids = [int(f) for f in state.get_selected_fids()]
        except Exception as e:
            return None, f"Fehler: {e}"
        if not fids:
            # FM-51: reine Weiss-Auswahl ist nicht „nichts gewaehlt" — die lose
            # Auswahl kennt keine Weiss-Achse, dafuer gibt es das Gruppen-Raster.
            return None, (
                "Keine Geräte im Programmer ausgewählt." if state.auswahl_ist_leer()
                else "Nur Weiß-Segmente gewählt – für die Matrix eine Gruppe "
                     "mit Weiß-Raster verwenden.")
        # FM-16: lose Auswahl = ganze Fixtures (head_grid leer).
        # ★★ FM-41 (nachgemessen 05.09.): weiss_grid MUSS hier mit zurueck.
        # Sonst fuhr die Matrix weiter die Weiss-Segmente eines Geraets, das in
        # `fixture_grid` gar nicht mehr vorkommt — gemessen blieb CH154 eines
        # abgewaehlten ZQ06121 stehen, und der Zustand ueberlebte Speichern und
        # Laden. Genau die Richtung, die der `to_dict`-Docstring ausschliessen
        # will: eine verlorene Weiss-Angabe darf zu „leuchtet nicht"
        # degradieren, nie zu ungewolltem Licht.
        return (dict(cols=len(fids), rows=1, fixture_grid=list(fids),
                     head_grid=[], weiss_grid=[]),
                f"1×{len(fids)} = {len(fids)} Fixtures (aus Auswahl)")

    def _assign_from_selection(self):
        """Bildet das Grid aus dem Programmer: Gruppen-Pfad (echtes 2D-Grid inkl.
        Luecken) oder Fallback 1×N bei loser Einzel-/Mehrfachauswahl.

        UI-91: SCHREIBT in die gespeicherte Matrix (Grid-Zuweisung ist live:
        sofort in beide Instanzen, kein dirty). Aufrufer sind nur ausdrueckliche
        Handlungen (Knopf, „+ Neu") und die frisch angelegte Matrix, solange sie
        der Auswahl folgt — nie eine blosse Anzeige."""
        if self._current is None:
            self._grid_label.setText("Erst eine Matrix anlegen/auswählen.")
            return
        raster, text = self._auswahl_raster()
        if raster is None:
            self._grid_label.setText(text)
            return
        self._apply_panel_grid(raster["cols"], raster["rows"],
                               raster["fixture_grid"], raster["head_grid"], text,
                               weiss_grid=raster["weiss_grid"])

    def _auto_assign(self):
        # Auto-Zuweisung: bevorzugt die aktive Auswahl/Gruppe, damit die Matrix nur
        # die Geraete der gewaehlten Gruppe nutzt (A: Gruppen-Scope). Nur ohne aktive
        # Auswahl faellt sie auf den ganzen Patch zurueck. Deferred (Draft -> dirty).
        if self._current is None:
            return
        try:
            from src.core.app_state import get_state
            state = get_state()
            # FM-51: ganzer Patch NUR bei wirklich leerer Auswahl. Reine
            # Weiss-Auswahl -> [] -> keine Zuweisung (sonst stand der Balken als
            # ganzes Geraet im Raster).
            fids = [int(f) for f in state.auswahl_ziel_fids(rueckfall="alle")]
            if not fids:
                self._grid_label.setText(
                    "Keine Geräte gepatcht." if state.auswahl_ist_leer() else
                    "Nur Weiß-Segmente gewählt – keine ganzen Geräte zum Zuweisen.")
                return
            total = self._current.cols * self._current.rows
            grid = []
            for i in range(total):
                grid.append(fids[i % len(fids)] if fids else 0)
            self._current.fixture_grid = grid
            self._grid_label.setText(
                f"{self._current.rows}×{self._current.cols} = {total} Fixtures zugewiesen"
            )
        except Exception as e:
            self._grid_label.setText(f"Fehler: {e}")
        self._update_dirty()

    # ── FM-22: Panel-Raster und Muster-Assistent ─────────────────────────────

    def _apply_panel_grid(self, cols, rows, fixture_grid, head_grid, text,
                          weiss_grid=None):
        """Raster in BEIDE Instanzen schreiben und die Anzeige nachziehen.

        Gleiche Politik wie ``_assign_from_selection``: eine Grid-Zuweisung ist
        LIVE, sie erzeugt also keinen ungespeicherten Zustand. Stuende sie nur
        im Draft, waere der Effekt nach dem naechsten Umschalten in der Liste
        wieder ohne Geraete — ohne dass ein Fehler zu sehen waere.
        """
        for inst in (self._current, self._saved):
            if inst is None:
                continue
            inst.cols = cols
            inst.rows = rows
            inst.fixture_grid = list(fixture_grid)
            inst.head_grid = list(head_grid)
            # FM-41, s. `_assign_from_selection`: ein neues Raster ersetzt ALLE
            # Achsen. Der Vorgabewert ist bewusst die leere Liste und nicht
            # „unveraendert lassen" — ein Aufrufer, der die Achse nicht kennt,
            # soll sie loeschen statt sie stehenzulassen.
            inst.weiss_grid = list(weiss_grid or [])
        for spin, val in ((self._cols_spin, cols), (self._rows_spin, rows)):
            spin.blockSignals(True)
            spin.setValue(val)
            spin.blockSignals(False)
        self._grid_label.setText(text)
        self._sync_preview(self._current)
        self._update_dirty()

    def _grid_from_fixture(self):
        """FM-22 (1): ein Mehrzonen-Geraet direkt als Raster uebernehmen."""
        from src.ui.views.matrix_pattern_dialogs import (PanelGridDialog,
                                                         panel_candidates)
        if self._current is None:
            self._grid_label.setText("Erst eine Matrix anlegen/auswählen.")
            return
        try:
            from src.core.app_state import get_state
            fixtures = get_state().get_patched_fixtures()
        except Exception as e:
            self._grid_label.setText(f"Fehler: {e}")
            return
        cands = panel_candidates(fixtures)
        if not cands:
            self._grid_label.setText(
                "Kein Gerät mit mehreren Zonen im Patch — "
                "ein einzonisches Gerät ergäbe ein 1×1-Raster.")
            return
        dlg = PanelGridDialog(cands, self)
        with dialog_hilfe.offen(dlg):
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            cols, rows, fixture_grid, head_grid = dlg.result_grid()
            if not fixture_grid:
                self._grid_label.setText("Raster leer — nichts übernommen.")
                return
            cand = dlg.candidate()
            belegt = sum(1 for f in fixture_grid if f is not None)
            name = cand.label if cand is not None else ""
            self._apply_panel_grid(
                cols, rows, fixture_grid, head_grid,
                f"{rows}×{cols} = {belegt} Zonen aus »{name}«")

    def _pattern_wizard(self):
        """FM-22 (2): Muster-Assistent -> Szenen + Chaser mit harten Kanten."""
        from src.ui.views.matrix_pattern_dialogs import PatternWizardDialog
        from src.core.matrix_pattern import build_pattern_chaser
        m = self._current
        if m is None or not m.fixture_grid:
            self._grid_label.setText(
                "Erst ein Raster zuweisen — der Assistent braucht die Zellen.")
            return
        dlg = PatternWizardDialog(m.cols, m.rows,
                                  default_name=f"{m.name} Lauflicht",
                                  parent=self)
        with dialog_hilfe.offen(dlg):
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            res = dlg.result()
            ch, szenen = build_pattern_chaser(
                self._fm, m, dlg.frames(), name=res.name, color=res.color,
                hold=res.hold)
            if ch is None:
                self._grid_label.setText(
                    "Kein Schritt erzeugt — im Raster steht kein gepatchtes Gerät.")
                return
            self._notify_change()
            self._grid_label.setText(
                f"Chaser »{ch.name}« mit {len(szenen)} Schritten angelegt.")


def _medien_filter() -> str:
    """FM-81: Dateifilter fuer „Medium wählen …" — aus den Endungslisten von
    ``matrix_media``, damit Dialog und Pruefung nie auseinanderlaufen."""
    from src.core.engine import matrix_media
    bild = " ".join(f"*{e}" for e in sorted(matrix_media.BILD_ENDUNGEN))
    video = " ".join(f"*{e}" for e in sorted(matrix_media.VIDEO_ENDUNGEN))
    return (f"Bilder, GIFs und Videos ({bild} {video});;Bilder und GIFs ({bild});;"
            f"Videos ({video});;Alle Dateien (*)")
