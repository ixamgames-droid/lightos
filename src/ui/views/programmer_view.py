"""Programmer-Ansicht - Live-Bearbeitung von Fixture-Attributen.

Layout:
  - Links:    Fixture-Liste + Quick-Buttons
  - Mitte:    Attribut-Gruppen-Tabs (Intensity / Color / Position / Beam / Gobo / Effect)
  - Toolbar:  Highlight, Lowlight, Clear, Copy, Paste, Undo, Redo + Fan / Color / Position
"""
from __future__ import annotations
import copy
import json
import os
import weakref
from src.core.paths import app_data_dir
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QSlider, QPushButton,
    QListWidget, QListWidgetItem, QTreeWidget, QTreeWidgetItem,
    QLineEdit, QGroupBox, QScrollArea, QFrame,
    QTabWidget, QToolButton, QSizePolicy, QMessageBox, QDialog, QSplitter,
    QStackedWidget, QButtonGroup, QInputDialog, QRadioButton, QComboBox,
    QWhatsThis, QSpacerItem, QMenu
)
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from src.core.app_state import (
    get_state, AppState, get_channels_for_patched, resolve_attr_channels,
    color_head_count, pan_tilt_head_count, attr_head_count_for_channels,
    attr_has_head_axis, channel_occurrence_keys, programmer_key_for_head,
    head_label, head_label_gemeinsam, head_label_short,
    attr_head_is_segment, gemeinsames_modell, head_channel_name,
    is_pixel_head_fixture, weiss_ist_eigene_achse_for_channels,
    weiss_segment_count_for_channels)
from src.core.database.models import PatchedFixture, FixtureChannel
from src.core.fixture_filter import (hat_kanal, Nutzlast, fixtures_fuer_nutzlast,
                                     attr_head_count, range_signature)
from src.core.group_cells import (ACHSE_WEISS, parse_group_cell, parse_zelle,
                                  zelle_fuer)
from src.core.head_mode import effective_color_head_mode, normalize_head_mode
from src.core import programmer_verlauf as _pv
from src.ui.weak_slots import weak_slot, weak_slot_fwd
from src.ui.widgets.flow_layout import FlowLayout
from src.ui.widgets.mehrfach_knopf import MehrfachKnopf
from src.ui import dialog_hilfe

#: UI-139 (Klick-Test 16.11.2026, Fund 15): Hilfeknopf am Finger.
HILFE_KNOPF_TOUCH = 44
#: UI-139 (Fund 6): unter dieser Hoehe des Programmers klappt die Lampen-
#: Vorschau auf dem Matrix-Reiter von selbst zu (der eingebettete Matrix-
#: Editor bekam bei 1280 x 800 am Finger sonst nur ~180 px). Gemessen an der
#: Hoehe, die der Programmer im Hauptfenster bei 1280 x 800 / 1366 x 768
#: (Touch) bzw. 1366 x 768 (Maus) bekommt; bei 1920 x 1080 bleibt sie offen.
MATRIX_PLATZ_TOUCH = 800
MATRIX_PLATZ_MAUS = 700

# ── UI-Praeferenzen (Layout-Modus, eingeklappte Zonen) ───────────────────────
_PREFS_DIR = app_data_dir()
_PREFS_PATH = os.path.join(_PREFS_DIR, "ui_prefs.json")

# UI-20: Leerzustand des Programmers. Der Kopf ist die Status-/Handlungszeile
# (eine Meldung MIT Anweisung), der Tab-Platzhalter beschreibt nur, was hier
# erscheinen wird — bewusst anders formuliert, damit nicht 2x derselbe Text
# uebereinander steht. Beide Konstanten halten Kopf-Text (Init + Rebuild) synchron.
_EMPTY_SELECTION_MSG = "Kein Gerät ausgewählt — links ein Gerät oder eine Gruppe wählen"
_EMPTY_TAB_HINT = "Attribute erscheinen hier, sobald ein Gerät gewählt ist."


def _load_prefs() -> dict:
    try:
        with open(_PREFS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def programmer_to_scene_values(filtered_programmer: dict, fixtures) -> list[tuple[int, int, int]]:
    """Wandelt einen (ggf. attribut-gefilterten) Programmer-Stand
    ``{fid: {attr: val}}`` in Scene-Werte ``(fid, channel_number, value)`` um —
    via Attribut→Kanal-Aufloesung je Fixture (get_channels_for_patched).

    Nur die im Programmer enthaltenen Attribute landen in der Szene; alle anderen
    Kanaele bleiben "leer" (werden von der Szene nicht angefasst) — Grundlage fuer
    das Stapeln attribut-getrennter Ebenen (Farbe + Dimmer kombinieren)."""
    patch = {}
    for f in fixtures:
        fid = getattr(f, "fid", None)
        if fid is not None:
            patch[int(fid)] = f
    out: list[tuple[int, int, int]] = []
    for fid, attrs in (filtered_programmer or {}).items():
        try:
            fx = patch.get(int(fid))
        except (TypeError, ValueError):
            continue
        if fx is None or not isinstance(attrs, dict):
            continue
        # Mehrkopf (X-6): vorkommens-bewusste Aufloesung statt eines
        # ``{attribute: channel}``-Dicts. Letzteres KOLLIDIERT bei wiederholten
        # Attributen (zwei ``color_r`` beim Spider) — nur das letzte Vorkommen
        # ueberlebt, ``color_r#1`` verfaellt und der Kopf-0-Wert ruschte auf den
        # ZWEITEN Kanal. resolve_attr_channels mappt jeden ``attr``/``attr#N`` auf
        # sein eigenes Kanal-Vorkommen (gleiche Logik wie _flush_programmer_to_dmx).
        for ch_no, _mkey, val in resolve_attr_channels(get_channels_for_patched(fx), attrs):
            try:
                out.append((int(fid), int(ch_no), max(0, min(255, int(val)))))
            except (TypeError, ValueError):
                continue
    return out


def _save_prefs(updates: dict) -> None:
    data = _load_prefs()
    data.update(updates)
    try:
        os.makedirs(_PREFS_DIR, exist_ok=True)
        with open(_PREFS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[programmer_view] save prefs error: {e}")


# U-3 (P-08): Hilfetexte fuer den Hilfe-Modus (Qt "What's This?"). Per setWhatsThis
# an die Bedienelemente gehaengt; der Hilfe-Modus zeigt sie statt die Aktion auszuloesen.
_PROGRAMMER_HELP = {
    # UI-64b: beide Knoepfe schreiben BLEIBENDE Programmer-Werte (kein
    # „vorübergehend") — der Hilfetext sagt das und nennt den Weg zurück.
    "Hervorheben": "Setzt die ausgewählten Geräte auf volle Helligkeit, Weiß "
                   "und Pan/Tilt in die Mitte, um sie auf der Bühne zu finden "
                   "(Taste H). Die Werte bleiben im Programmer stehen, bis du "
                   "sie löschst oder Rückgängig drückst.",
    "Abdunkeln": "Dimmt alle NICHT ausgewählten Geräte auf etwa 30 %, damit "
                 "die Auswahl hervorsticht (Umschalt+H). Die Werte bleiben im "
                 "Programmer stehen — zum Aufräumen „Keine“ wählen und dann "
                 "„Alles löschen“ oder Rückgängig drücken.",
    # BUG-CLEAR: Der Knopf hat ZWEI Reichweiten (Auswahl / alles) — welche gilt,
    # sagen Beschriftung und Hilfetext seit 2026-08-02 selbst. Die Eintraege hier
    # sind die beiden Fassungen; ``_clear_button_labels`` waehlt aus.
    "Löschen": "Leert den Programmer (alle hier manuell gesetzten Werte). "
             "Gespeicherte Funktionen, Cues und Snapshots bleiben unberührt.",
    "Kopieren": "Kopiert die aktuellen Programmer-Werte in die Zwischenablage.",
    "Einfügen": "Fügt zuvor kopierte Programmer-Werte wieder ein.",
    # FM-52: eigener Programmer-Verlauf — Patch/Geraete gehoeren zu Strg+Z.
    # UI-93: Wiederholen traegt auf jeder Plattform beide Folgen
    # (Strg+Y und Strg+Umschalt+Z), siehe src/ui/undo_kuerzel.py.
    "Rückgängig": "Nimmt den letzten Programmer-Schritt zurück (Regler-Zug, "
                  "Kachel, Palette, Hervorheben, Löschen …). Geräte- und "
                  "Patch-Änderungen nimmt Bearbeiten → Rückgängig (Strg+Z) "
                  "zurück.",
    "Wiederholen": "Stellt einen im Programmer zurückgenommenen Schritt wieder "
                   "her. Geräte- und Patch-Änderungen holt Bearbeiten → "
                   "Wiederholen (Strg+Y oder Strg+Umschalt+Z) wieder.",
    "Farb-Werkzeug...": "Öffnet den Farbwähler als eigenes, frei platzierbares Fenster "
                     "für die ausgewählten Fixtures.",
    "Positions-Werkzeug...": "Öffnet das Pan/Tilt-Pad für Moving Heads als eigenes Fenster "
                        "(Position live setzen, inkl. Fine-Kanäle).",
    "Fächer...": "Verteilt einen Wert fächerförmig über die ausgewählten Fixtures "
              "(z. B. Pan-Fächer oder Farbverlauf über die Gruppe).",
}

# Bestehende Attribut-Konstanten (Kompatibilitaet)
COLOR_ATTRS = {"color_r", "color_g", "color_b", "color_w", "color_a", "color_uv"}
PAN_TILT_ATTRS = {"pan", "tilt", "pan_fine", "tilt_fine"}
INTENSITY_ATTRS = {"intensity", "dimmer", "master"}

# Attribut-Gruppen + Klassifikation: kanonisch aus src/core/attr_groups,
# gemeinsam mit dem Save-Kanal-Dialog (snap_file_panel) -> kein Auseinanderdriften
# mehr (siehe Bug E: Strobe wurde im Save-Dialog faelschlich "Beam" genannt).
from src.core.attr_groups import (ATTR_GROUPS, attr_label,
                                  classify_attr as _classify_attribute)


class ProgrammerView(QWidget):
    """Hauptansicht des Programmers."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state: AppState = get_state()
        # FM-51 Scheibe B: Geraete, fuer die der EDITOR Regler baut — inkl. der
        # NUR ueber Weiss gewaehlten (die stehen bewusst NICHT in
        # ``AppState.selected_fids``). KEIN Aktionsziel: Toolbar-Aktionen lesen
        # ihre Ziele ueber die AppState-Helfer (``auswahl_ziel_fids``,
        # ``auswahl_programmer_scope``, ``nur_weiss_fids``).
        self._editor_fids: list[int] = []
        self._clipboard: dict[int, dict[str, int]] = {}
        self._state.subscribe(self._on_state_change)
        self._setup_ui()  # baut Body + befuellt Listen/Editor aus dem State
        try:
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            sync.subscribe_widget(SyncEvent.REFRESH_ALL, self, lambda *_: self._sync_refresh())
            sync.subscribe_widget(SyncEvent.PATCH_CHANGED, self, lambda *_: self._sync_refresh())
            # Abschnitt 1: neue/geaenderte Funktionen + Gruppen erscheinen sofort,
            # ohne manuelles Neuladen (kein Refresh-Button als Hauptloesung).
            sync.subscribe_widget(SyncEvent.FUNCTION_CHANGED, self, lambda *_: self._refresh_effects_list())
            sync.subscribe_widget(SyncEvent.GROUP_CHANGED, self, lambda *_: self._refresh_group_list())
            # P7: Slider folgen externen Programmer-Aenderungen live (Quick-
            # Colors, Paletten, Snaps, VC/MIDI). Kurzer Coalescing-Timer, damit
            # ein Farbklick (mehrere set_programmer_value-Emits) nur EINEN
            # Refresh ausloest.
            self._slider_sync_timer = QTimer(self)
            self._slider_sync_timer.setSingleShot(True)
            self._slider_sync_timer.setInterval(30)
            self._slider_sync_timer.timeout.connect(self._refresh_sliders_from_state)
            sync.subscribe_widget(SyncEvent.PROGRAMMER_CHANGED, self,
                                  lambda *_: self._slider_sync_timer.start())
            # UI-09: externe Selektion (z. B. Preset-Browser-Gruppenauswahl ueber
            # select_group_by_name -> set_selected_fids) in den Attribut-Tab
            # spiegeln. Ohne dies bleibt der Tab auf der alten Auswahl stehen, die
            # Gruppenauswahl wirkt im Programmer unsichtbar. _sync_follow_selection
            # publisht NICHT zurueck (Guard) -> kein SELECTION_CHANGED-Ping-Pong.
            sync.subscribe_widget(SyncEvent.SELECTION_CHANGED, self,
                                  lambda *_: self._sync_follow_selection())
        except Exception as e:
            print(f"[programmer_view] sync subscribe error: {e}")

    # ── Public Helpers ───────────────────────────────────────────────────────

    def get_selected_fids(self) -> list[int]:
        """GANZE Geraete und Kopf-Geraete der Auswahl — dieselbe Antwort wie
        ``AppState.get_selected_fids`` (FM-51 Scheibe B). Frueher kam hier die
        Editor-Liste heraus, die nur-Weiss-Geraete als ganze Geraete fuehrt."""
        try:
            return list(self._state.auswahl_ziel_fids())
        except Exception:
            return list(self._state.get_selected_fids())

    # Alt-Name der Editor-Liste (Tests/Alt-Aufrufer). Neuer Code liest
    # ``_editor_fids`` fuer den Editor-Aufbau und die AppState-Helfer fuer Ziele.
    @property
    def _selected_fids(self) -> list[int]:
        return self._editor_fids

    @_selected_fids.setter
    def _selected_fids(self, fids) -> None:
        self._editor_fids = list(fids or [])

    def _sync_refresh(self):
        try:
            self._refresh_fixture_list()
            self._refresh_group_list()
            self._rebuild_attr_editor()
            self._refresh_effects_list()
        except Exception as e:
            print(f"[programmer_view] sync_refresh error: {e}")
        # FM-52: Show oeffnen/Neue Show leeren den Verlauf teils unter
        # _suppress_emits (Meldung verworfen) — der Voll-Refresh danach zieht die
        # Verlaufsknoepfe deshalb selbst nach.
        self._sync_verlauf_buttons()

    def _refresh_sliders_from_state(self):
        """P7: Alle sichtbaren AttributeSlider aus dem Programmer-State neu
        laden. _load_current_value() blockt Signale (keine Echo-Loops);
        Slider, die der Nutzer gerade zieht, werden nicht angefasst."""
        try:
            sliders = self.findChildren(AttributeSlider)
        except RuntimeError:
            return  # View bereits zerstoert
        for s in sliders:
            try:
                if s._slider.isSliderDown():
                    continue
                s._load_current_value()
            except Exception:
                continue
        # UI-146: auch das eingebettete XY-Pad folgt dem Programmer
        # (Befehlszeile, Rueckgaengig/Wiederholen, Paletten ...).
        try:
            from src.ui.widgets.position_tool import PositionTool
            tools = self.findChildren(PositionTool)
        except RuntimeError:
            return
        for pt in tools:
            try:
                pt.aus_programmer_laden()
            except Exception:
                continue

    # ── UI Build ─────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(8, 8, 8, 8)
        self._root.setSpacing(6)
        self._layout_mode = _load_prefs().get("programmer_layout", "zones")
        self._body: QWidget | None = None
        self._build_toolbar()
        self._build_body()

    def _build_toolbar(self):
        """Gemeinsame Toolbar (beide Layouts) inkl. Layout-Umschalter.

        UI-98: Bearbeiten- und Werkzeug-Knoepfe liegen in einem umbrechenden
        :class:`FlowLayout`. In einer starren ``QHBoxLayout`` passten sie bei
        1000×640 nicht in eine Zeile; Qt quetschte sie dann unter ihre
        Wunschbreite („Alles lösche“, „arb-Werkzeug.“, „itions-Werkzeu“).
        Jetzt bricht die Leiste in eine zweite Zeile um, Hilfe- und
        Layout-Knopf bleiben rechts oben.
        """
        tb = QHBoxLayout()
        tb.setContentsMargins(0, 0, 0, 0)
        self._toolbar_flow_host = QWidget()
        _sp = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        _sp.setHeightForWidth(True)
        self._toolbar_flow_host.setSizePolicy(_sp)
        # Zeilen mittig: die Bearbeiten-Knöpfe sind niedriger als die
        # Werkzeug-Knöpfe und stünden sonst oben versetzt.
        flow = FlowLayout(self._toolbar_flow_host, margin=0, h_spacing=6,
                          v_spacing=4, zeilen_zentrieren=True)
        for label, slot, color in [
            ("Hervorheben", self._highlight, "#FFD700"),
            ("Abdunkeln",  self._lowlight,  "#888888"),
            ("Löschen",     self._clear_programmer, "#ff5555"),
            ("Kopieren",      self._copy_to_clipboard, "#88aaff"),
            ("Einfügen",     self._paste_from_clipboard, "#88ffaa"),
            ("Rückgängig",      self._undo, "#cccccc"),
            ("Wiederholen",      self._redo, "#cccccc"),
        ]:
            b = QPushButton(label)
            b.setFixedHeight(26)
            b.setStyleSheet(
                f"QPushButton {{ color: {color}; font-weight: bold; padding: 0 10px; }}"
            )
            b.clicked.connect(slot)
            b.setWhatsThis(_PROGRAMMER_HELP.get(label, ""))   # U-3: Hilfe-Modus
            if label == "Rückgängig":
                self._btn_undo = b      # FM-52: aktiv nur mit Verlauf
            elif label == "Wiederholen":
                self._btn_redo = b
            if label == "Löschen":
                # BUG-CLEAR: Beschriftung folgt der Reichweite (s. _sync_clear_button).
                # Breite auf die LAENGERE der beiden Fassungen festnageln, sonst
                # huepft die halbe Toolbar bei jedem Auswahlwechsel.
                self._btn_clear = b
                # UI-98: mit FETTER Schrift messen (das Stylesheet setzt
                # font-weight: bold) und beide Fassungen beruecksichtigen —
                # mit der normalen Schrift gemessen war „Alles löschen“
                # breiter als der Knopf.
                _f = QFont(b.font())
                _f.setBold(True)
                _fm = QFontMetrics(_f)
                b.setMinimumWidth(max(
                    _fm.horizontalAdvance(self._clear_button_labels(n)[0])
                    for n in (0, 99)) + 24)
            flow.addWidget(b)
        self._sync_clear_button()
        self._sync_verlauf_buttons()
        flow.addItem(QSpacerItem(14, 26, QSizePolicy.Policy.Fixed,
                                 QSizePolicy.Policy.Fixed))

        # Tool-Buttons (Color, Position, Fan) — als eine Gruppe, damit der
        # Umbruch sie nur gemeinsam in die nächste Zeile nimmt.
        self._toolbar_werkzeuge = QWidget()
        _wz = QHBoxLayout(self._toolbar_werkzeuge)
        _wz.setContentsMargins(0, 0, 0, 0)
        _wz.setSpacing(6)
        for label, slot in [
            ("Farb-Werkzeug...",    self._open_color_tool),
            ("Positions-Werkzeug...", self._open_position_tool),
            ("Fächer...",           self._open_fan_tool),
        ]:
            b = QPushButton(label)
            # dark.qss (min-height + Innenabstand) macht die Knöpfe ohnehin
            # 32 px hoch; mit 26 px fester Höhe zentrierte die Gruppe sie
            # versetzt.
            b.setFixedHeight(32)
            b.clicked.connect(slot)
            b.setWhatsThis(_PROGRAMMER_HELP.get(label, ""))   # U-3
            _wz.addWidget(b)
        flow.addWidget(self._toolbar_werkzeuge)

        tb.addWidget(self._toolbar_flow_host, 1)

        # U-3 (P-08): Hilfe-Modus. Aktiviert Qts "What's This?" — der naechste Klick
        # auf ein Bedienelement zeigt dessen Hilfetext (setWhatsThis) als Sprechblase,
        # statt die Aktion auszuloesen. Esc beendet den Modus.
        self._btn_help = QPushButton("?")
        if self._is_touch():
            # UI-139 (Klick-Test, Fund 15): am Finger 44 x 44 px und ohne den
            # Touch-Innenabstand (14 px je Seite) — der frass bei 30 px Breite
            # das „?“, der Knopf war leer. Hoehe im eigenen Stil, sonst
            # schlaegt sie das Fenster-Stylesheet.
            self._btn_help.setFixedSize(HILFE_KNOPF_TOUCH, HILFE_KNOPF_TOUCH)
            self._btn_help.setStyleSheet(
                "QPushButton { padding: 0; font-size: 16px; "
                f"min-height: {HILFE_KNOPF_TOUCH - 2}px; }}")
        else:
            self._btn_help.setFixedHeight(26)
            self._btn_help.setFixedWidth(30)
        self._btn_help.setToolTip(
            "Hilfe-Modus: danach auf ein Bedienelement klicken, um seine "
            "Erklärung zu sehen (Esc beendet)."
        )
        self._btn_help.setWhatsThis(
            "Hilfe-Modus. Klicke nach dem Aktivieren ein beliebiges Bedienelement "
            "an, um zu erfahren, was es tut."
        )
        self._btn_help.clicked.connect(lambda: QWhatsThis.enterWhatsThisMode())
        tb.addWidget(self._btn_help, 0, Qt.AlignmentFlag.AlignTop)

        self._btn_layout = QPushButton()
        self._btn_layout.setFixedHeight(26)
        self._btn_layout.setToolTip("Programmer-Layout umschalten (Klassisch / Zonen)")
        self._btn_layout.setWhatsThis(
            "Schaltet zwischen dem klassischen Programmer-Layout und dem "
            "5-Zonen-Layout um (links wählen · Mitte programmieren · rechts "
            "Bibliothek · unten Vorschau)."
        )
        self._btn_layout.clicked.connect(self._toggle_layout)
        self._update_layout_button()
        tb.addWidget(self._btn_layout, 0, Qt.AlignmentFlag.AlignTop)

        self._root.addLayout(tb)

    def _update_layout_button(self):
        self._btn_layout.setText(
            "Layout: Zonen" if self._layout_mode == "zones" else "Layout: Klassisch"
        )

    def _toggle_layout(self):
        self._layout_mode = "zones" if self._layout_mode == "classic" else "classic"
        self._update_layout_button()
        _save_prefs({"programmer_layout": self._layout_mode})
        self._build_body()

    def _build_body(self):
        """(Re)baut den Body-Bereich gemaess Layout-Modus. Sicher beim Umschalten,
        da aller Zustand in self/AppState liegt und die Widgets aus dem State
        refreshen."""
        if self._body is not None:
            self._root.removeWidget(self._body)
            self._body.deleteLater()
        # Zonen-spezifische Referenzen invalidieren (werden ggf. neu erzeugt).
        self._tile_preview = None
        # LAS-34: Lampen-Vorschau für reine Laser von selbst zugeklappt?
        self._vorschau_auto_zu = False
        self._vorschau_vorher = False
        # LAS-34 / UI-139: Gruende fuer das automatische Zuklappen
        self._vorschau_grund_laser = False
        self._effects_list = None
        self._body = QWidget()
        self._root.addWidget(self._body, stretch=1)
        if self._layout_mode == "zones":
            self._build_zones(self._body)
        else:
            self._build_classic(self._body)
        # Inhalte aus dem State befuellen.
        self._refresh_fixture_list()
        self._refresh_group_list()
        self._rebuild_attr_editor()

    # ── Gemeinsame Widget-Erzeuger ───────────────────────────────────────────

    def _make_fixture_panel(self) -> QWidget:
        """LINKS: Fixture-Liste + Alle/Keine + Gruppen-Box (LAYOUT-02)."""
        left = QVBoxLayout()
        hdr = QLabel("Geräte")
        hdr.setObjectName("label_header")
        left.addWidget(hdr)
        # UI-61: Baum statt flacher Liste. Die Kopf-Zeilen sind jetzt KINDER
        # ihres Geraets und damit ein-/ausklappbar — bei 48 Zonen waren es
        # vorher 49 Zeilen fuer EIN Geraet, beim Pixel Panel 144 waeren es 145
        # („dann sitzt die Liste sehr, sehr schnell sehr unuebersichtlich",
        # Rig 03.09.2026). Voreinstellung ZU: wer die Koepfe einzeln braucht,
        # klappt auf; wer sie nie braucht, sieht sie nie.
        # UI-61: welcher Geraete-Knoten offen ist, ueberlebt den Neuaufbau der
        # Liste (`_refresh_fixture_list` laeuft bei jeder Patch-Aenderung).
        # Ohne den Merker klappt jede Adressaenderung alles wieder zu.
        self._offene_koepfe: set[int] = set()
        self._fixture_list = QTreeWidget()
        self._fixture_list.setHeaderHidden(True)
        self._fixture_list.setSelectionMode(
            QTreeWidget.SelectionMode.ExtendedSelection
        )
        self._fixture_list.itemSelectionChanged.connect(self._on_fixture_selected)
        self._fixture_list.itemExpanded.connect(self._on_kopf_knoten_geklappt)
        self._fixture_list.itemCollapsed.connect(self._on_kopf_knoten_geklappt)
        left.addWidget(self._fixture_list)

        btn_row = QHBoxLayout()
        b_all = QPushButton("Alle")
        b_all.clicked.connect(self._select_all)
        b_none = QPushButton("Keine")
        b_none.clicked.connect(self._fixture_list.clearSelection)
        btn_row.addWidget(b_all)
        btn_row.addWidget(b_none)
        # UI-116 (A-06): Luecken wie „Geraet 1, 3, 5“ am Finger — „Mehrfach“
        # (nur im Touch-Modus sichtbar) laesst jeden Tipp ein Geraet umschalten.
        self._mehrfach = MehrfachKnopf(self._fixture_list)
        btn_row.addWidget(self._mehrfach)
        left.addLayout(btn_row)

        grp_box = QGroupBox("Gruppen")
        grp_layout = QVBoxLayout(grp_box)
        grp_layout.setContentsMargins(4, 6, 4, 4)
        grp_layout.setSpacing(4)
        # F-1: Such-/Filterfeld fuer die Gruppen-Liste (filtert nach Name/Ordner).
        self._group_search = QLineEdit()
        self._group_search.setPlaceholderText("Gruppe suchen…")
        self._group_search.setClearButtonEnabled(True)
        self._group_search.setStyleSheet("font-size: 11px; padding: 2px 4px;")
        self._group_search.textChanged.connect(weak_slot(self._refresh_group_list))
        # UI-123 (Touch-Audit A-09): „Gruppe addieren“ ging nur per
        # Doppelklick. Jetzt sichtbar: Umschalter „＋ Addieren“ — eingeschaltet
        # fuegt jeder Tipp auf eine Gruppe deren Geraete zur Auswahl hinzu,
        # statt sie zu ersetzen. Dazu im Kontextmenue (lang druecken).
        such_zeile = QHBoxLayout()
        such_zeile.setSpacing(4)
        such_zeile.addWidget(self._group_search, 1)
        self._btn_gruppe_addieren = QPushButton("＋ Addieren")
        self._btn_gruppe_addieren.setObjectName("gruppeAddierenKnopf")
        self._btn_gruppe_addieren.setCheckable(True)
        self._btn_gruppe_addieren.setToolTip(
            "Eingeschaltet: ein Tipp auf eine Gruppe fügt ihre Geräte zur "
            "Auswahl hinzu (statt sie zu ersetzen) — wie ein Doppelklick.")
        try:
            from src.ui.widgets.mehrfach_knopf import TOUCH_HOEHE as _TH
            from src.ui.touch_keyboard import is_touch_mode as _itm
            if _itm():
                self._btn_gruppe_addieren.setMinimumHeight(_TH)
        except Exception:
            pass
        such_zeile.addWidget(self._btn_gruppe_addieren)
        grp_layout.addLayout(such_zeile)
        self._group_list = QListWidget()
        self._group_list.setMaximumHeight(130)
        self._group_list.itemClicked.connect(self._on_group_clicked)
        self._group_list.itemDoubleClicked.connect(self._on_group_add_clicked)
        self._group_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._group_list.customContextMenuRequested.connect(self._gruppen_menue)
        grp_layout.addWidget(self._group_list)
        grp_hint = QLabel("Tippen = Gruppe wählen · „＋ Addieren“ an (oder Doppelklick)"
                          " = zur Auswahl addieren")
        grp_hint.setWordWrap(True)
        grp_hint.setStyleSheet("color: #888; font-size: 10px;")
        grp_layout.addWidget(grp_hint)
        left.addWidget(grp_box)

        left_w = QWidget()
        left_w.setLayout(left)
        return left_w

    def _make_attr_area(self) -> QWidget:
        """Einheitliche Tab-Leiste (WP-5/Abschnitt 7).

        Ersetzt die fruehere Doppel-Navigation (obere Kategorie-Leiste + untere
        Attribut-Tabs) durch EINE Tab-Leiste:
          Attribut-Tabs: Intensity · Color · Position · Weitere
            (Weitere buendelt Beam + Gobo + Effect + Other — keine Doppelungen).
          Funktions-Tabs: Helper (Auto-Programm/Assistent + Effektliste) · EFX ·
            Matrix · Paletten.
        Selektions-Label + Farb-Vorschau bleiben darueber. Oben in der Toolbar
        bleiben nur Color-/Position-/Fan-Tool.
        """
        area = QWidget()
        al = QVBoxLayout(area)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(4)

        self._lbl_selection = QLabel(_EMPTY_SELECTION_MSG)
        self._lbl_selection.setObjectName("label_header")
        self._lbl_selection.setWordWrap(True)
        al.addWidget(self._lbl_selection)

        self._color_preview = ColorPreview([], self._state)
        al.addWidget(self._color_preview)

        # Gruppen-Modus-Leiste (M5.2): Linked / Einzeln / Relativ + Fixture-Wahl.
        self._group_mode = _load_prefs().get("programmer_group_mode", "linked")
        # Farb-Kopf-Modus (Spider & Co.): "sync" = ein Regler je Farbe treibt alle
        # Koepfe gemeinsam; "separate" = ein Regler je Kopf (linke/rechte Bar usw.).
        self._color_head_mode = _load_prefs().get(
            "programmer_color_head_mode", "sync")
        self._active_fixture_idx = 0
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Gruppe:"))
        self._mode_btn_group = QButtonGroup(self)
        for label, key, tip in (
            ("Verknüpft", "linked", "Ein Regler wirkt auf alle Geräte gleich"),
            ("Einzeln", "individual", "Nur das gewählte Fixture ändern"),
            ("Relativ", "relative", "Relative Änderung — Unterschiede bleiben erhalten"),
        ):
            rb = QRadioButton(label)
            rb.setToolTip(tip)
            rb.setChecked(self._group_mode == key)
            rb.toggled.connect(weak_slot_fwd(self._on_group_mode_toggled, key))
            self._mode_btn_group.addButton(rb)
            mode_row.addWidget(rb)
        self._fixture_combo = QComboBox()
        self._fixture_combo.setToolTip("Aktives Fixture im Einzelmodus")
        # UI-70: leer (noch keine Auswahl) -> aus, s. _update_fixture_combo.
        self._fixture_combo.setEnabled(False)
        self._fixture_combo.currentIndexChanged.connect(self._on_active_fixture_changed)
        mode_row.addWidget(self._fixture_combo, stretch=1)
        al.addLayout(mode_row)

        self._main_tabs = QTabWidget()
        self._main_tabs.setTabPosition(QTabWidget.TabPosition.North)

        # Attribut-Tabs: je ein Container, dessen Inhalt _rebuild_attr_editor
        # abhaengig von der Auswahl neu befuellt. "Weitere" = Beam+Gobo+Effect+Other.
        self._attr_group_tabs: dict[str, QWidget] = {}
        for label, key in (("Intensity", "Intensity"), ("Color", "Color"),
                           ("Position", "Position"), ("Gobo", "Gobo"),
                           ("Weitere", "Weitere")):
            cont = QWidget()
            cl = QVBoxLayout(cont)
            cl.setContentsMargins(0, 0, 0, 0)
            self._main_tabs.addTab(cont, label)
            self._attr_group_tabs[key] = cont
        # Gobo-Tab nur sichtbar, wenn das Geraet Gobos hat (M2.1).
        self._gobo_tab_index = self._main_tabs.indexOf(self._attr_group_tabs["Gobo"])
        self._main_tabs.setTabVisible(self._gobo_tab_index, False)
        # Position-Tab: Index merken — wird in _rebuild_attr_editor ausgeblendet,
        # wenn die Auswahl keine Pan/Tilt-Kanaele hat.
        self._position_tab_index = self._main_tabs.indexOf(self._attr_group_tabs["Position"])
        self._main_tabs.setTabVisible(self._position_tab_index, False)

        # Mapping-Tab (Kanal-Mapping, M-Map): bildet eine Live-Position (Tilt/Pan/
        # X-Y) auf beliebige Ziel-Kanaele ab. Nur sichtbar, wenn die Auswahl
        # Pan/Tilt hat (Moving Heads / Spider) — gesetzt in _rebuild_attr_editor.
        self._mapping_page = self._make_mapping_page()
        self._main_tabs.addTab(self._mapping_page, "Mapping")
        self._mapping_tab_index = self._main_tabs.indexOf(self._mapping_page)
        self._main_tabs.setTabVisible(self._mapping_tab_index, False)

        # Funktions-Tabs (einmalig gebaut). Der "Assistent"-Tab (intern "Helper":
        # Effekt-Assistent + Effekt-/Funktions-/Szenen-Liste) ist reine Anzeige —
        # der an set_programmer_focus gemeldete Tab-Text wird nur gegen "Intensity"
        # verglichen (app_state), nie gegen "Helper"/"Assistent".
        # QOL-04: frueher "Hilfe" beschriftet -> irrefuehrend (enthaelt keine Hilfe,
        # sondern die Effekt-/Funktionsverwaltung); zu "Assistent" umbenannt.
        self._main_tabs.addTab(self._make_effects_page(), "Assistent")
        # EFX-Tab: Widget merken, damit der Index via indexOf ermittelt werden kann.
        self._efx_page = self._make_efx_page()
        self._main_tabs.addTab(self._efx_page, "EFX")
        self._efx_tab_index = self._main_tabs.indexOf(self._efx_page)
        self._main_tabs.setTabVisible(self._efx_tab_index, False)
        # F-1: Matrix-Tab-Index merken, damit ein Gruppenklick direkt dorthin springt.
        self._rgb_page = self._make_rgb_page()
        self._main_tabs.addTab(self._rgb_page, "Matrix")
        self._matrix_tab_index = self._main_tabs.indexOf(self._rgb_page)
        # LAS-02: Laser-Tab — nur sichtbar, wenn die Auswahl Laser-Geraete
        # enthaelt (gesetzt in _rebuild_attr_editor, analog EFX).
        self._laser_page = self._make_laser_page()
        self._main_tabs.addTab(self._laser_page, "Laser")
        self._laser_tab_index = self._main_tabs.indexOf(self._laser_page)
        self._main_tabs.setTabVisible(self._laser_tab_index, False)
        # VJ-7: Reiter „Bildschirm“ — nur sichtbar, wenn ein Bildschirm in
        # der Auswahl ist (gesetzt in _rebuild_attr_editor, analog Laser).
        self._bildschirm_page = self._make_bildschirm_page()
        self._main_tabs.addTab(self._bildschirm_page, "Bildschirm")
        self._main_tabs.setTabVisible(
            self._main_tabs.indexOf(self._bildschirm_page), False)
        self._main_tabs.addTab(self._make_palette_page(), "Paletten")

        # ENG-02: aktiven Tab an app_state melden — der Renderer entscheidet damit bei
        # Dimmer-Konflikten, ob die manuelle Intensitaet oder ein laufender Dimmer-
        # Effekt (Matrix/EFX) gewinnt („aktiver Tab gewinnt", scoped auf die Auswahl).
        self._main_tabs.currentChanged.connect(self._on_main_tab_changed)
        # UI-05: QTabWidget.currentChanged feuert NICHT fuer den initial aktiven Tab
        # (Index 0 = "Intensity" ist schon current). Ohne diesen Bootstrap bliebe
        # programmer_focus auf None, bis der Nutzer einmal den Tab wechselt — d. h.
        # "aktiver Tab gewinnt" (ENG-02) greift beim Start nicht, ein laufender
        # Dimmer-Effekt schlaegt die manuelle Intensitaet trotz sichtbarem
        # Intensity-Tab. Einmal manuell feuern stellt den Fokus passend zum sichtbaren
        # Tab her.
        self._on_main_tab_changed(self._main_tabs.currentIndex())

        al.addWidget(self._main_tabs, stretch=1)
        return area

    def _on_main_tab_changed(self, idx: int):
        """ENG-02: Aktiven Programmer-Tab als Key an app_state weiterreichen
        (Attribut-Tabs ueber ihren Key, Funktions-Tabs ueber ihr Label, z. B.
        "Intensity"/"Matrix"). Nur "Intensity" hat Sonderwirkung (manuelle Intensitaet
        gewinnt fuer selektierte Lampen ueber einen laufenden Dimmer-Effekt)."""
        try:
            w = self._main_tabs.widget(idx)
            key = None
            for k, cont in self._attr_group_tabs.items():
                if cont is w:
                    key = k
                    break
            if key is None:
                key = self._main_tabs.tabText(idx) or None
            self._state.set_programmer_focus(key)
        except Exception as e:
            print(f"[programmer_view] tab-focus error: {e}")
        self._vorschau_auto_anwenden()          # UI-139: Matrix-Reiter

    def _make_snap_panel(self) -> QWidget:
        """RECHTS: Snap-/Datei-Browser (LAYOUT-04)."""
        try:
            from src.ui.views.snap_file_panel import SnapFilePanel
            self._snap_file_panel = SnapFilePanel()
        except Exception as e:
            print(f"[programmer_view] snap_file_panel load error: {e}")
            self._snap_file_panel = QWidget()
        return self._snap_file_panel

    # ── Klassisches Layout ────────────────────────────────────────────────────

    def _build_classic(self, container: QWidget):
        body = QHBoxLayout(container)
        body.setContentsMargins(0, 0, 0, 0)

        left_w = self._make_fixture_panel()
        left_w.setFixedWidth(220)
        body.addWidget(left_w)

        right_top = self._make_attr_area()
        snap = self._make_snap_panel()

        right_splitter = QSplitter(Qt.Orientation.Horizontal)
        right_splitter.addWidget(right_top)
        right_splitter.addWidget(snap)
        right_splitter.setSizes([760, 320])
        right_splitter.setStretchFactor(0, 3)
        right_splitter.setStretchFactor(1, 1)
        right_splitter.setChildrenCollapsible(False)
        body.addWidget(right_splitter, stretch=1)

    # ── 5-Zonen-Layout (LAYOUT-01) ─────────────────────────────────────────────

    def _build_zones(self, container: QWidget):
        outer = QHBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        h = QSplitter(Qt.Orientation.Horizontal)

        # LINKS
        left_w = self._make_fixture_panel()
        left_w.setMaximumWidth(300)
        h.addWidget(left_w)

        # CENTER: [ einheitliche Tab-Leiste (oben) | Fixture-Vorschau (unten) ]
        center = QSplitter(Qt.Orientation.Vertical)
        center.addWidget(self._make_attr_area())
        try:
            from src.ui.widgets.fixture_tile_preview import FixtureTilePreview
            self._tile_preview = FixtureTilePreview()
            self._tile_preview.set_collapsed(
                _load_prefs().get("programmer_bottom_collapsed", False)
            )
            self._tile_preview.collapsed_changed.connect(self._on_bottom_collapsed)
            center.addWidget(self._tile_preview)
        except Exception as e:
            print(f"[programmer_view] tile preview load error: {e}")
        center.setStretchFactor(0, 4)
        center.setStretchFactor(1, 1)
        center.setSizes([520, 160])

        # RECHTS-Spalte: Snap-Browser (Effekt-Mini-Vorschau entfernt, I2.7)
        right = self._make_snap_panel()

        h.addWidget(center)
        h.addWidget(right)
        h.setSizes([220, 640, 320])
        h.setStretchFactor(1, 1)
        h.setChildrenCollapsible(False)
        outer.addWidget(h)

    # _make_mitte/_on_category/_select_attr_tab wurden entfernt (WP-5/Abschnitt 7):
    # die einheitliche Tab-Leiste (_make_attr_area) ersetzt die fruehere
    # Doppel-Navigation (obere Kategorie-Leiste + untere Attribut-Tabs).

    def _make_effects_page(self) -> QWidget:
        """Effekte-Seite: Assistent + eigene Effekte anlegen + Liste mit Start/Stop."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 4, 4, 4)
        create_row = QHBoxLayout()
        btn = QPushButton("Effekt-Assistent...")
        btn.clicked.connect(self._open_effect_wizard)
        create_row.addWidget(btn)
        b_scene = QPushButton("+ Szene")
        b_scene.setToolTip("Neue Szene anlegen und direkt bearbeiten")
        b_scene.clicked.connect(weak_slot(self._new_effect, "scene"))
        create_row.addWidget(b_scene)
        b_chaser = QPushButton("+ Chaser")
        b_chaser.setToolTip("Neuen Chaser anlegen und direkt bearbeiten")
        b_chaser.clicked.connect(weak_slot(self._new_effect, "chaser"))
        create_row.addWidget(b_chaser)
        b_capture = QPushButton("Programmer → Szene")
        b_capture.setToolTip(
            "Aktuellen Programmer als Szene speichern — mit Auswahl, WELCHE "
            "Attribut-Gruppen (nur Farbe / nur Dimmer / …) gespeichert werden.\n"
            "So entstehen kombinierbare Bausteine (z. B. eine reine Farb-Szene)."
        )
        b_capture.clicked.connect(self._save_as_scene)
        create_row.addWidget(b_capture)
        create_row.addStretch(1)
        v.addLayout(create_row)
        # IMP-2: Szenen aus einem anderen Lichtprogramm ueber den DMX-Eingang
        # mitschneiden. Eigene Zeile, damit die obere nicht breiter wird.
        import_row = QHBoxLayout()
        b_mitschnitt = QPushButton("Mitschnitt-Assistent...")
        b_mitschnitt.setToolTip(
            "Szenen aus einem anderen Lichtprogramm übernehmen: LightOS hält das "
            "über Art-Net/sACN empfangene DMX auf Knopfdruck als Szene fest.\n"
            "Der Assistent liest nur den Eingang und gibt selbst nichts aus.\n"
            "Er öffnet als eigenes Fenster — LightOS bleibt daneben bedienbar."
        )
        b_mitschnitt.clicked.connect(self._open_mitschnitt)
        import_row.addWidget(b_mitschnitt)
        import_row.addStretch(1)
        v.addLayout(import_row)
        self._btn_mitschnitt = b_mitschnitt
        self._effects_list = QListWidget()
        self._effects_list.itemDoubleClicked.connect(self._on_effect_toggle)
        v.addWidget(self._effects_list, stretch=1)
        row = QHBoxLayout()
        b_start = QPushButton("Start")
        b_start.clicked.connect(self._effect_start)
        b_stop = QPushButton("Stop")
        b_stop.clicked.connect(self._effect_stop)
        row.addWidget(b_start)
        row.addWidget(b_stop)
        row.addStretch(1)
        v.addLayout(row)
        # LAS-44 (QA96-46): die Assistent-Knoepfe waren 32 px hoch — jetzt
        # mindestens 36 px, im Touch-Modus 46 px (wie der Laser-Reiter).
        try:
            from src.ui.widgets.laser_tab_bausteine import bedien_hoehe
            h = bedien_hoehe()
            for b in (btn, b_scene, b_chaser, b_capture, b_mitschnitt,
                      b_start, b_stop):
                b.setMinimumHeight(max(b.minimumHeight(), h))
        except Exception as e:                           # noqa: BLE001
            print(f"[programmer_view] Assistent-Knopfhoehe: {e}")
        self._assistent_knoepfe = (btn, b_scene, b_chaser, b_capture,
                                   b_mitschnitt, b_start, b_stop)
        self._refresh_effects_list()
        return w

    def _make_efx_page(self) -> QWidget:
        try:
            from src.ui.views.efx_view import EfxView
            # M0.1: eingebettet folgt EFX automatisch der Programmer-Auswahl
            # (analog zur RGB-Matrix nebenan).
            self._embedded_efx = EfxView(follow_selection=True)
            return self._embedded_efx
        except Exception as e:
            print(f"[programmer_view] efx embed error: {e}")
            return QLabel(f"EFX nicht verfügbar: {e}")

    def _make_mapping_page(self) -> QWidget:
        """Kanal-Mapping-Editor eingebettet (folgt der Auswahl, M-Map)."""
        try:
            from src.ui.widgets.mapped_channel_editor import MappedChannelEditor
            self._embedded_mapping = MappedChannelEditor()
            return self._embedded_mapping
        except Exception as e:
            print(f"[programmer_view] mapping embed error: {e}")
            return QLabel(f"Mapping nicht verfügbar: {e}")

    def _make_rgb_page(self) -> QWidget:
        """RGB-Matrix-Editor eingebettet (arbeitet via 'Aus Auswahl' auf der
        Programmer-Auswahl, R2)."""
        try:
            from src.ui.views.rgb_matrix_view import RgbMatrixView
            self._embedded_rgb = RgbMatrixView(follow_selection=True)
            return self._embedded_rgb
        except Exception as e:
            print(f"[programmer_view] rgb embed error: {e}")
            return QLabel(f"Matrix nicht verfügbar: {e}")

    def _make_laser_page(self) -> QWidget:
        """Laser-Steuerseite eingebettet (LAS-02, folgt der Auswahl)."""
        try:
            from src.ui.views.laser_view import LaserView
            self._embedded_laser = LaserView(follow_selection=True)
            return self._embedded_laser
        except Exception as e:
            print(f"[programmer_view] laser embed error: {e}")
            return QLabel(f"Laser nicht verfügbar: {e}")

    def _make_bildschirm_page(self) -> QWidget:
        """VJ-7: Clip-Galerie fuer Bildschirme (folgt der Auswahl)."""
        try:
            from src.ui.vj.live_deck import BildschirmReiter
            self._embedded_bildschirm = BildschirmReiter()
            return self._embedded_bildschirm
        except Exception as e:
            print(f"[programmer_view] bildschirm embed error: {e}")
            return QLabel(f"Bildschirm nicht verfügbar: {e}")

    def _make_palette_page(self) -> QWidget:
        """Paletten-Manager eingebettet (Anwenden wirkt auf die Auswahl, R2)."""
        try:
            from src.ui.views.palette_view import PaletteView
            self._embedded_palette = PaletteView()
            return self._embedded_palette
        except Exception as e:
            print(f"[programmer_view] palette embed error: {e}")
            return QLabel(f"Paletten nicht verfügbar: {e}")

    # ── Effekte-Seite: Logik ──────────────────────────────────────────────────

    def _refresh_effects_list(self):
        if not hasattr(self, "_effects_list") or self._effects_list is None:
            return
        try:
            fm = self._state.function_manager
        except Exception:
            return
        try:
            self._effects_list.clear()
            for f in fm.all():
                fid = getattr(f, "id", None)
                if fid is None:
                    continue
                name = getattr(f, "name", f"Funktion {fid}")
                running = fm.is_running(fid)
                it = QListWidgetItem(("▶ " if running else "") + name)
                it.setData(Qt.ItemDataRole.UserRole, fid)
                self._effects_list.addItem(it)
        except RuntimeError:
            pass  # Widget zwischenzeitlich geloescht (Layout-Wechsel)
        except Exception as e:
            print(f"[programmer_view] effects list error: {e}")

    def _on_effect_toggle(self, item: QListWidgetItem):
        fid = item.data(Qt.ItemDataRole.UserRole)
        if fid is None:
            return
        try:
            fm = self._state.function_manager
            if fm.is_running(fid):
                fm.stop(fid)
            else:
                fm.start(fid)
        except Exception as e:
            print(f"[programmer_view] effect toggle error: {e}")
        self._refresh_effects_list()

    def _current_effect_fid(self):
        it = self._effects_list.currentItem() if hasattr(self, "_effects_list") else None
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _effect_start(self):
        fid = self._current_effect_fid()
        if fid is not None:
            try:
                self._state.function_manager.start(fid)
            except Exception as e:
                print(f"[programmer_view] effect start error: {e}")
            self._refresh_effects_list()

    def _effect_stop(self):
        fid = self._current_effect_fid()
        if fid is not None:
            try:
                self._state.function_manager.stop(fid)
            except Exception as e:
                print(f"[programmer_view] effect stop error: {e}")
            self._refresh_effects_list()

    def _open_effect_wizard(self):
        try:
            from src.ui.widgets.effect_wizard import EffectWizard
            wiz = EffectWizard(self)
            with dialog_hilfe.offen(wiz):
                if wiz.exec() == QDialog.DialogCode.Accepted:
                    self._refresh_effects_list()
        except Exception as e:
            QMessageBox.warning(self, "Effekt-Assistent", str(e))

    def _open_mitschnitt(self):
        """IMP-2: Mitschnitt-Assistent — legt Szenen (und auf Wunsch einen
        Chaser) aus dem empfangenen DMX an."""
        # Nicht modal: der Assistent ist ein eigenes Fenster, daneben bleiben
        # DMX-Monitor, 3D-Fenster und Funktionsliste bedienbar. Ein zweiter
        # Klick holt den offenen nach vorn. Die Funktionsliste zieht ueber
        # FUNCTION_CHANGED von selbst nach.
        try:
            from src.ui.widgets.mitschnitt_dialog import zeige_assistent
            zeige_assistent(self)
        except Exception as e:
            QMessageBox.warning(self, "Mitschnitt-Assistent", str(e))

    def _new_effect(self, kind: str):
        """Legt eine Szene/einen Chaser an und öffnet direkt den Editor."""
        try:
            fm = self._state.function_manager
            if kind == "chaser":
                f = fm.new_chaser()
                f.name = "Neuer Chaser"
            else:
                f = fm.new_scene()
                f.name = "Neue Szene"
        except Exception as e:
            QMessageBox.warning(self, "Neuer Effekt", str(e))
            return
        try:
            from src.ui.views.function_manager_view import create_function_editor
            editor = create_function_editor(f)
            dlg = QDialog(self)
            dlg.setWindowTitle(f"Bearbeiten: {f.name}")
            dlg.resize(720, 560)
            lay = QVBoxLayout(dlg)
            lay.addWidget(editor)
            btn = QPushButton("Schließen")
            btn.clicked.connect(dlg.accept)
            lay.addWidget(btn)
            dialog_hilfe.ausfuehren(dlg)
        except Exception as e:
            QMessageBox.warning(self, "Editor", str(e))
        # Liste + Bibliothek aktualisieren
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.FUNCTION_CHANGED, {"id": getattr(f, "id", None)})
        except Exception:
            pass
        self._refresh_effects_list()

    def _save_as_scene(self):
        """Aktuellen Programmer als attribut-gefilterte Szene speichern.

        Wiederverwendet den ChannelSelectDialog (gleiche Gruppen wie beim
        Snap-Speichern): der Nutzer waehlt, WELCHE Attribut-Gruppen (nur Farbe /
        nur Dimmer / …) in die Szene wandern. Alle anderen Kanaele bleiben leer,
        sodass die Szene als Ebene mit anderen kombinierbar ist."""
        state = self._state
        prog = getattr(state, "programmer", {}) or {}
        if not prog:
            QMessageBox.information(self, "Programmer → Szene",
                                   "Programmer ist leer — nichts zu speichern.")
            return
        try:
            from src.ui.views.snap_file_panel import (
                KEINE_WERTE_IM_SCOPE, ChannelSelectDialog, _scope,
                scope_ohne_werte)
            # FM-51 Scheibe B: derselbe Schluessel-Scope wie alle Speicherwege;
            # hat die Auswahl keine Werte, gar nicht erst den Dialog oeffnen.
            if scope_ohne_werte(state, prog):
                QMessageBox.information(self, "Programmer → Szene",
                                        KEINE_WERTE_IM_SCOPE)
                return
            dlg = ChannelSelectDialog(prog, self, **_scope(state))
            with dialog_hilfe.offen(dlg):
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                filtered = dlg.filter_programmer(prog)
        except Exception as e:
            QMessageBox.warning(self, "Programmer → Szene", str(e))
            return
        if not filtered:
            QMessageBox.information(self, "Programmer → Szene",
                                   "Keine Kanäle ausgewählt.")
            return
        values = programmer_to_scene_values(filtered, state.get_patched_fixtures())
        if not values:
            QMessageBox.information(self, "Programmer → Szene",
                                   "Keine gepatchten Kanäle für die Auswahl gefunden.")
            return
        name, ok = QInputDialog.getText(self, "Programmer → Szene", "Name der Szene:")
        if not ok or not name.strip():
            return
        try:
            fm = state.function_manager
            scene = fm.new_scene(name.strip())
            for fid, ch, val in values:
                scene.set_value(fid, ch, val)
        except Exception as e:
            QMessageBox.warning(self, "Programmer → Szene", str(e))
            return
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.FUNCTION_CHANGED, {"id": getattr(scene, "id", None)})
        except Exception:
            pass
        self._refresh_effects_list()

    def _on_bottom_collapsed(self, collapsed: bool):
        # LAS-34: Solange die Vorschau für einen reinen Laser von selbst zu
        # ist, gilt ein Klick nur für jetzt — gemerkt wird der Zustand der
        # anderen Geräte.
        if getattr(self, "_vorschau_auto_zu", False):
            return
        _save_prefs({"programmer_bottom_collapsed": bool(collapsed)})

    def _push_selection_to_preview(self):
        tp = getattr(self, "_tile_preview", None)
        if tp is not None:
            try:
                tp.set_fixtures(self._editor_fids)
            except RuntimeError:
                pass  # Widget beim Layout-Wechsel geloescht

    # ── Fixture List ─────────────────────────────────────────────────────────

    def _refresh_fixture_list(self):
        # STAB-07: Signale waehrend clear()+Neuaufbau blocken. Sonst feuert
        # QListWidget.clear() synchron itemSelectionChanged -> _on_fixture_selected
        # -> _rebuild_attr_editor MITTEN im Neuaufbau (re-entrant) und loescht/
        # ersetzt dabei Geschwister-Widgets, waehrend die Liste noch inkonsistent
        # ist -> Zugriff auf halb-geloeschte Qt-Objekte -> native Access Violation
        # (haeufigste Crash-Klasse, crash.log Jun 2026).
        lst = self._fixture_list
        blocked = lst.blockSignals(True)
        try:
            lst.clear()
            for f in self._state.get_patched_fixtures():
                it = QTreeWidgetItem(lst, [f"[{f.fid:03d}] {f.label}"])
                # FM-HEADLAYOUT Slice 5: UserRole traegt jetzt den ZELL-Schluessel
                # ("fid" fuer das ganze Geraet, "fid:head" fuer einen Kopf) —
                # dieselbe Syntax wie Gruppen-Zellen. Bestandsleser MUESSEN ihn
                # ueber parse_group_cell lesen (int(v) wirft bei "5:2").
                it.setData(0, Qt.ItemDataRole.UserRole, str(f.fid))
                anzahl = self._head_row_count(f)
                for h in range(anzahl):
                    # UI-61: Kind statt Geschwister — die Einrueckung macht jetzt
                    # der Baum, der Text traegt sie nicht mehr selbst.
                    # FM-14b: Wie die Kopf-Zeile heisst, sagt EINE Quelle
                    # (app_state.head_label). Am Pixel-Kopf ist Kopf 0 die
                    # GRUNDFARBE des Geraets und nicht das erste Pixel — hiesse
                    # sie weiter „Kopf 1", griffe man beim ersten Pixel ins
                    # ganze Geraet.
                    _hl = head_label(f, h)
                    hit = QTreeWidgetItem(it, [_hl])
                    hit.setData(0, Qt.ItemDataRole.UserRole, f"{f.fid}:{h}")
                    hit.setToolTip(
                        0,
                        f"Nur „{_hl}“ von „{f.label}“ programmieren "
                        f"(Regler/Schnellwahl schreiben dann ausschließlich auf "
                        f"diesen Kopf). Die Geräte-Zeile darüber wählt alle Köpfe.")
                # FM-41: die zweite Achse — eigene Weiss-Segmente (ZQ06121: 8
                # neben 48 RGB-Zonen) als eigene Kind-Zeilen. Nur, wo das Weiss
                # WIRKLICH ein eigener Satz ist (ENG-25-Regel); am RGBW-PAR
                # gehoert das Weiss zur Farbzelle und bekommt keine Zeile.
                n_weiss = self._weiss_segment_zahl(f)
                for k in range(n_weiss):
                    wit = QTreeWidgetItem(it, [f"Weiß {k + 1}"])
                    wit.setData(0, Qt.ItemDataRole.UserRole,
                                zelle_fuer(f.fid, ACHSE_WEISS, k))
                    wit.setToolTip(
                        0,
                        f"Nur das Weiß-Segment {k + 1} von „{f.label}“ "
                        f"programmieren — die RGB-Zonen bleiben unberührt.")
                if anzahl or n_weiss:
                    # Die Zahl gehoert an die Geraete-Zeile: zugeklappt ist sonst
                    # nicht zu sehen, DASS es Koepfe gibt — und ein Pfeil allein
                    # sagt nicht, wie viele dahinter liegen.
                    # FM-14b: am Pixel-Kopf dieselbe Sprache wie in den Zeilen
                    # darunter — „Grundfarbe + 19 Pixel", nicht „20 Köpfe".
                    if anzahl > 1 and is_pixel_head_fixture(f):
                        zahl = f"Grundfarbe + {anzahl - 1} Pixel"
                    elif anzahl:
                        zahl = f"{anzahl} Köpfe"
                    else:
                        zahl = ""
                    if n_weiss:
                        zahl = (f"{zahl} + {n_weiss} Weiß" if zahl
                                else f"{n_weiss} Weiß")
                    it.setText(0, f"[{f.fid:03d}] {f.label}  ({zahl})")
                    it.setExpanded(f.fid in self._offene_koepfe)
        finally:
            lst.blockSignals(blocked)
        # clear() hat die Auswahl geleert. Die Auswahl-Folgelogik (Auswahl
        # publizieren + Attr-Editor neu bauen) GENAU EINMAL auf der fertig
        # aufgebauten, konsistenten Liste ausfuehren — statt re-entrant je
        # clear()/addItem. Reproduziert den bisherigen Endzustand ohne den Crash.
        self._on_fixture_selected()

    def _on_kopf_knoten_geklappt(self, item):
        """Klappzustand je Geraet merken (UI-61).

        Haengt am fid, nicht an der Zeilennummer: nach einem Neuaufbau steht das
        Geraet womoeglich woanders, und ein Index waere dann der falsche Knoten.
        """
        fid, head = self._cell_of_item(item)
        if fid is None or head is not None:
            return
        if item.isExpanded():
            self._offene_koepfe.add(fid)
        else:
            self._offene_koepfe.discard(fid)

    def _alle_items(self):
        """Alle Items des Baums — Geraete-Zeilen UND Kopf-Zeilen.

        UI-61: ersetzt die frueheren ``range(count())``/``item(i)``-Schleifen der
        flachen Liste. Bewusst EIN Helfer und nicht viermal derselbe Baum-Gang:
        genau daran laufen Fassungen auseinander. Auch die Tests lesen ueber ihn,
        damit sie nicht ihre eigene Vorstellung vom Aufbau pflegen.

        Kopf-Zeilen kommen auch dann, wenn ihr Geraet ZUGEKLAPPT ist — sie sind
        vorhanden, nur nicht sichtbar. Die Auswahl-Abgleiche haengen daran: ein
        zugeklapptes Geraet darf seine Kopf-Auswahl nicht verlieren.
        """
        wurzel = self._fixture_list.invisibleRootItem()
        for i in range(wurzel.childCount()):
            geraet = wurzel.child(i)
            yield geraet
            for j in range(geraet.childCount()):
                yield geraet.child(j)

    def _head_row_count(self, fixture) -> int:
        """Wie viele Kopf-Zeilen bekommt dieses Geraet in der Liste? 0 = keine.

        Ein Kopf ist, was sich EIGEN BEWEGT **oder** EIGEN FAERBT — also
        ``max(Farbbaenke, Pan/Tilt-Koepfe)``. Nur wenn der Patch-Dialog das Geraet
        ausdruecklich als EINE Lampe fuehrt (``head_mode == 'single'``), bleibt es
        bei 0 — sonst widerspraeche die Liste der Geraete-Einstellung aus
        Slice 1/2. ``auto``/``heads`` bekommen Kopf-Zeilen.

        ★ FM-18: die Bewegungsachse kam hier frueher nicht vor, gezaehlt wurden nur
        Farbbaenke. Ausgerechnet die ``HYDRABEAM 4000 RGBW [19-Kanal]`` aus Davids
        Rig faellt damit durch — vier Bewegungskoepfe, aber EINE gemeinsame
        RGBW-Bank. In der Liste erschien also keine einzige Kopf-Zeile, und der
        FM-17-Fix („Kopf 2 dimmt Kopf 2") war ueber diese Flaeche gar nicht
        erreichbar. Ueber die Library betrifft das **108 Modi** (Bewegung >= 2,
        Farbe < 2): Hydrabeam, Event Bar LED/Pro/Q4, Nucleus, Inno Pocket Spot
        Twins …

        BEWUSST NICHT mitgeaendert: die Auto-Kopf-Matrix beim Patchen
        (``create_head_matrix_group``) und die Hand-Anlage im Gruppen-Editor
        (``_place_heads``) zaehlen weiter Farbbaenke. Beide legen FARB-Zellen an —
        ein Bewegungskopf ohne eigene Farbbank haette dort nichts zu faerben, und
        an dieser Zahl haengen die A4-Regeln (Auto-Gruppe „… · Koepfe" +
        Submaster-Voll-Abdeckung). Eine Kopf-ZEILE zum Programmieren ist etwas
        anderes als eine Farb-ZELLE im Raster."""
        try:
            if normalize_head_mode(getattr(fixture, "head_mode", "auto")) == "single":
                return 0
            n = max(int(color_head_count(fixture)),
                    int(pan_tilt_head_count(fixture)))
        except Exception:
            return 0
        return n if n >= 2 else 0

    def _select_all(self):
        """„Alle" waehlt Geraete UND Kopf-Zeilen — genau wie die flache Liste.

        UI-61: bewusst nicht ueber ``selectAll()``. Bei einem Baum haengt dessen
        Ergebnis daran, was gerade aufgeklappt ist; die Bedeutung von „Alle"
        darf aber nicht davon abhaengen, wie der Nutzer seine Pfeile stehen hat.
        """
        lst = self._fixture_list
        blocked = lst.blockSignals(True)
        try:
            for it in self._alle_items():
                it.setSelected(True)
        finally:
            lst.blockSignals(blocked)
        self._on_fixture_selected()

    @staticmethod
    def _weiss_segment_zahl(fixture) -> int:
        """FM-41: wie viele EIGENE Weiss-Segmente bekommen eine Zeile? 0, wenn das
        Weiss zur Farbzelle gehoert (ENG-25-Regel) oder das Geraet im Patch als
        EINE Lampe gefuehrt wird."""
        try:
            if normalize_head_mode(getattr(fixture, "head_mode", "auto")) == "single":
                return 0
            chans = get_channels_for_patched(fixture)
            if not weiss_ist_eigene_achse_for_channels(chans, fixture):
                return 0
            return int(weiss_segment_count_for_channels(chans))
        except Exception:
            return 0

    @staticmethod
    def _zelle_of_item(item) -> tuple:
        """UserRole -> ``(fid, zellwert)`` ACHSEN-BEWUSST (FM-41): ``"7"``,
        ``"7:2"`` oder ``"7:w3"``, normalisiert ueber ``zelle_fuer``."""
        fid, achse, index = parse_zelle(item.data(0, Qt.ItemDataRole.UserRole))
        if fid is None:
            return None, None
        return fid, zelle_fuer(fid, achse, index)

    @staticmethod
    def _cell_of_item(item) -> tuple:
        """UserRole eines Listen-Items -> ``(fid, head)`` ueber die kanonische
        Parse-Quelle. Deckt auch Alt-Items ab, die noch ein int tragen."""
        return parse_group_cell(item.data(0, Qt.ItemDataRole.UserRole))

    def _on_fixture_selected(self):
        # FM-HEADLAYOUT Slice 5: Auswahl auf Zell-Ebene publizieren (Geraet ODER
        # Kopf). _editor_fids ist die Editor-Liste (kein Aktionsziel, FM-51 B).
        cells: list[str] = []
        self._editor_fids = []
        for it in self._fixture_list.selectedItems():
            fid, zelle = self._zelle_of_item(it)       # FM-41: auch „7:w3"
            if fid is None:
                continue
            cells.append(zelle)
            if fid not in self._editor_fids:
                self._editor_fids.append(fid)
        self._selected_cells = cells
        # Einzelauswahl = keine Gruppe aktiv; VOR dem Publish setzen
        try:
            self._state.set_selected_group_id(None)
        except Exception:
            pass
        self._publish_selection()
        self._rebuild_attr_editor()

    def _publish_selection(self):
        """Gemeinsame Auswahl in den App-Zustand schreiben (R1), damit alle
        Kategorien (RGB Matrix, Effekte, Paletten …) darauf reagieren.

        FM-HEADLAYOUT Slice 5: bevorzugt die ZELL-Auswahl (Geraet ODER Kopf) —
        ``set_selected_cells`` pflegt ``selected_fids`` mit, der Vertrag fuer alle
        Bestandskonsumenten bleibt also gleich. Der Fallback deckt Test-Fakes und
        aeltere AppState-APIs ohne die neue Methode ab."""
        try:
            cells = getattr(self, "_selected_cells", None)
            setter = getattr(self._state, "set_selected_cells", None)
            if cells is not None and callable(setter):
                # Das eigene Echo (SELECTION_CHANGED kommt synchron zurueck) nicht
                # als fremde Aenderung behandeln — siehe `_sync_follow_selection`.
                self._veroeffentliche = True
                try:
                    setter(cells)
                finally:
                    self._veroeffentliche = False
                # FM-41: die vom State NORMALISIERTE Zellliste merken („ganzes
                # Geraet schlaegt seine Koepfe"). Sonst hielte der Zellen-Vergleich
                # in `_sync_follow_selection` das eigene Echo fuer eine fremde
                # Aenderung und naehme z. B. nach „Alle" die Kopfzeilen-Markierung
                # zurueck.
                norm = getattr(self._state, "get_selected_cells", None)
                if callable(norm):
                    self._selected_cells = list(norm() or [])
            else:
                self._state.set_selected_fids(self._editor_fids)
        except Exception as e:
            print(f"[programmer_view] publish selection error: {e}")

    # ── Gruppen ──────────────────────────────────────────────────────────────

    def _session(self):
        """Öffnet eine DB-Session, sofern eine Show geladen ist."""
        eng = getattr(self._state, "_show_engine", None)
        if eng is None:
            return None
        from sqlalchemy.orm import Session
        return Session(eng)

    @staticmethod
    def _gruppen_weiss(group, fids) -> list[str]:
        """FM-41: Weiss-Zellen einer Gruppe fuer Geraete, die NICHT schon als
        Ganzes/Kopf darin stehen — dieselbe Regel wie
        ``AppState.select_group_by_name``."""
        try:
            from src.core.database.models import aufgeloeste_positionen
            pos = aufgeloeste_positionen(group)   # FM-20: Bloecke aufloesen
        except Exception:
            return []
        from src.core.group_cells import zellen_in_grid_order
        return [z for z in zellen_in_grid_order(pos)
                if parse_zelle(z)[1] == ACHSE_WEISS and parse_zelle(z)[0] not in fids]

    @classmethod
    def _gruppen_zahl(cls, group, fids) -> str:
        """„(3)" wie bisher; mit Weiss-Segmenten „(8 Weiß)" bzw. „(2 + 8 Weiß)" —
        eine reine Weiss-Gruppe hiess sonst „(0)" und sah leer aus."""
        n_w = len(cls._gruppen_weiss(group, fids))
        if not n_w:
            return f"{len(fids)}"
        return f"{len(fids)} + {n_w} Weiß" if fids else f"{n_w} Weiß"

    @staticmethod
    def _group_fids(group) -> list[int]:
        """Fids einer Gruppe in Raster-Reihenfolge (Zeile, dann Spalte).

        Die Reihenfolge ist wichtig für Fan/Chase: so laufen Effekte in der
        Reihenfolge, wie die Geräte auf dem Raster platziert wurden.
        """
        try:
            from src.core.database.models import aufgeloeste_positionen
            pos = aufgeloeste_positionen(group)   # FM-20: Bloecke aufloesen
        except Exception:
            return []
        # FM16E-HEADCOUNT: Kopf-Zellen "fid:head" -> Basis-fid (eine Parse-Quelle
        # group_cells) — sonst ueberspringt int("5:2") die Kopf-Matrix-Gruppe still.
        from src.core.group_cells import base_fids_in_grid_order
        return base_fids_in_grid_order(pos)

    def _refresh_group_list(self):
        self._group_list.clear()
        s = self._session()
        if s is None:
            return
        q = (self._group_search.text().strip().lower()
             if hasattr(self, "_group_search") else "")
        try:
            from src.core.database.models import FixtureGroup
            from sqlalchemy import select
            with s:
                # P5/Ordner-Fix: nach Ordner + Name sortieren und Ordner als
                # (nicht waehlbare) Kopfzeilen anzeigen — vorher wurden die im
                # Patch-Bereich angelegten Ordner hier komplett ignoriert.
                groups = list(
                    s.execute(select(FixtureGroup)
                              .order_by(FixtureGroup.folder, FixtureGroup.name)
                              ).scalars()
                )
                if q:
                    # F-1: bei aktiver Suche eine gefilterte Flach-Liste zeigen
                    # (Name oder Ordner), ohne Ordner-Kopfzeilen/Einklappen — so
                    # erscheinen alle Treffer unabhaengig vom Collapse-Zustand.
                    for g in groups:
                        name = g.name or ""
                        folder = (getattr(g, "folder", "") or "").strip()
                        if q not in name.lower() and q not in folder.lower():
                            continue
                        fids = self._group_fids(g)
                        suffix = f"   📁 {folder}" if folder else ""
                        it = QListWidgetItem(
                            f"{name}  ({self._gruppen_zahl(g, fids)}){suffix}")
                        it.setData(Qt.ItemDataRole.UserRole, fids)
                        it.setData(Qt.ItemDataRole.UserRole + 1, g.id)
                        it.setData(Qt.ItemDataRole.UserRole + 3,
                                   self._gruppen_weiss(g, fids))   # FM-41
                        self._group_list.addItem(it)
                    return
                # Ordner-Kopfzeilen sind antippbar und klappen ihre Gruppen
                # ein/aus; der Zustand überlebt Neustarts (ui_prefs.json).
                collapsed = set(_load_prefs().get(
                    "programmer_collapsed_group_folders", []) or [])
                current_folder: str | None = None
                for g in groups:
                    folder = (getattr(g, "folder", "") or "").strip()
                    if folder != (current_folder or "") and folder:
                        arrow = "▸" if folder in collapsed else "▾"
                        header = QListWidgetItem(f"{arrow} 📁 {folder}")
                        header.setFlags(Qt.ItemFlag.ItemIsEnabled)
                        header.setData(Qt.ItemDataRole.UserRole + 2, folder)
                        f = header.font()
                        f.setBold(True)
                        header.setFont(f)
                        self._group_list.addItem(header)
                    current_folder = folder
                    if folder and folder in collapsed:
                        continue  # Inhalt eingeklappter Ordner verbergen
                    fids = self._group_fids(g)
                    prefix = "    " if folder else ""
                    it = QListWidgetItem(
                        f"{prefix}{g.name}  ({self._gruppen_zahl(g, fids)})")
                    it.setData(Qt.ItemDataRole.UserRole, fids)
                    # Gruppen-ID fuer den Gruppen-Pfad in der Matrix speichern
                    it.setData(Qt.ItemDataRole.UserRole + 1, g.id)
                    it.setData(Qt.ItemDataRole.UserRole + 3,
                               self._gruppen_weiss(g, fids))       # FM-41
                    self._group_list.addItem(it)
        except Exception as e:
            print(f"[programmer_view] group list error: {e}")

    def _gruppen_menue_eintraege(self, item: QListWidgetItem | None) -> list[tuple]:
        """UI-123 (A-09): ``[(text, aufruf)]`` fuer das Kontextmenue der
        Gruppenliste (ohne offenes Menue pruefbar). Ordnerzeilen: keins."""
        if item is None or item.data(Qt.ItemDataRole.UserRole + 2):
            return []
        return [("Nur diese Gruppe wählen", lambda: self._gruppe_waehlen(item)),
                ("＋ Zur Auswahl addieren", lambda: self._on_group_add_clicked(item))]

    def _gruppen_menue(self, pos):
        idx = self._group_list.indexAt(pos)
        item = self._group_list.itemFromIndex(idx) if idx.isValid() else None
        eintraege = self._gruppen_menue_eintraege(item)
        if not eintraege:
            return
        menu = QMenu(self)
        aktionen = {menu.addAction(text): aufruf for text, aufruf in eintraege}
        gewaehlt = menu.exec(self._group_list.viewport().mapToGlobal(pos))
        if gewaehlt in aktionen:
            aktionen[gewaehlt]()

    def _on_group_clicked(self, item: QListWidgetItem):
        if (getattr(self, "_btn_gruppe_addieren", None) is not None
                and self._btn_gruppe_addieren.isChecked()
                and not item.data(Qt.ItemDataRole.UserRole + 2)):
            self._on_group_add_clicked(item)     # UI-123: „＋ Addieren“ ist an
            return
        self._gruppe_waehlen(item)

    def _gruppe_waehlen(self, item: QListWidgetItem):
        # Ordner-Kopfzeile angetippt → Ordner auf-/zuklappen (Feature:
        # klappbare Programmer-Ordner), Zustand in ui_prefs persistieren.
        folder = item.data(Qt.ItemDataRole.UserRole + 2)
        if folder:
            collapsed = set(_load_prefs().get(
                "programmer_collapsed_group_folders", []) or [])
            if folder in collapsed:
                collapsed.discard(folder)
            else:
                collapsed.add(folder)
            _save_prefs({"programmer_collapsed_group_folders": sorted(collapsed)})
            self._refresh_group_list()
            return
        # Gruppen-ID VOR dem Publish setzen (Matrix liest sie beim SELECTION_CHANGED)
        gid = item.data(Qt.ItemDataRole.UserRole + 1)
        try:
            self._state.set_selected_group_id(gid)
        except Exception:
            pass
        fids = item.data(Qt.ItemDataRole.UserRole) or []
        weiss = item.data(Qt.ItemDataRole.UserRole + 3) or []
        if weiss:
            # FM-41: eine Gruppe mit Weiss-Segmenten waehlt GENAU diese Segmente
            # (vorher: eine reine Weiss-Gruppe hatte keine fids -> nichts).
            self._select_cells([str(f) for f in fids] + list(weiss))
        else:
            self._select_fids(fids, add=False)
        # F-1: Gruppenklick oeffnet direkt die Matrix-Ansicht der Gruppe.
        try:
            idx = getattr(self, "_matrix_tab_index", -1)
            # UI-89: nur, wenn die Auswahl eine Matrix treiben kann — der
            # Reiter ist sonst ausgeblendet (z. B. eine reine Laser-Gruppe).
            if (idx is not None and idx >= 0
                    and self._main_tabs.isTabVisible(idx)):
                self._main_tabs.setCurrentIndex(idx)
        except Exception:
            pass

    def _on_group_add_clicked(self, item: QListWidgetItem):
        # Additive Auswahl = gemischte Auswahl → keine einzelne Gruppe aktiv
        try:
            self._state.set_selected_group_id(None)
        except Exception:
            pass
        self._select_fids(item.data(Qt.ItemDataRole.UserRole) or [], add=True)

    def _select_cells(self, cells: list[str]):
        """FM-41: Auswahl auf Zell-Ebene (Geraet, Kopf ODER Weiss-Segment) in
        Baum + State uebernehmen — Gegenstueck zu ``_select_fids`` fuer Gruppen,
        die mehr als ganze Geraete meinen."""
        want = set(cells)
        self._fixture_list.blockSignals(True)
        self._fixture_list.clearSelection()
        for it in self._alle_items():
            fid, zelle = self._zelle_of_item(it)
            if fid is not None and zelle in want:
                it.setSelected(True)
                if it.parent() is not None:
                    it.parent().setExpanded(True)
        self._fixture_list.blockSignals(False)
        self._editor_fids = []
        for c in cells:
            fid = parse_zelle(c)[0]
            if fid is not None and fid not in self._editor_fids:
                self._editor_fids.append(fid)
        self._selected_cells = list(cells)
        self._publish_selection()
        self._rebuild_attr_editor()

    def _select_fids(self, fids: list[int], add: bool = False):
        """Markiert die übergebenen Fids in der Fixture-Liste.

        Die interne Auswahl-Reihenfolge folgt der Gruppen-Reihenfolge (nicht
        der Listen-Reihenfolge), damit Fan/Chase korrekt durchlaufen.
        """
        # FM-HEADLAYOUT Slice 5: die Liste enthaelt jetzt AUCH Kopf-Zeilen. Eine
        # fid-Auswahl (Gruppe/Preset) meint IMMER das ganze Geraet -> nur die
        # Geraete-Zeilen (head is None) markieren. Ohne die Unterscheidung liefe
        # der Vergleich gegen den Zell-String ins Leere und die Gruppenwahl
        # markierte gar nichts mehr (FM16E-Fehlerklasse).
        present = set()
        for it in self._alle_items():
            fid, head = self._cell_of_item(it)
            if fid is not None and head is None:
                present.add(fid)
        # Visuelle Selektion aktualisieren (ohne _on_fixture_selected zu triggern)
        self._fixture_list.blockSignals(True)
        if not add:
            self._fixture_list.clearSelection()
        want = set(fids)
        for it in self._alle_items():
            fid, head = self._cell_of_item(it)
            if head is None and fid in want:
                it.setSelected(True)
        self._fixture_list.blockSignals(False)
        # Interne Auswahl in Gruppen-Reihenfolge setzen
        existing = list(self._editor_fids) if add else []
        ordered = existing + [f for f in fids if f not in existing]
        self._editor_fids = [f for f in ordered if f in present]
        self._selected_cells = [str(f) for f in self._editor_fids]
        self._publish_selection()
        self._rebuild_attr_editor()

    def _sync_follow_selection(self):
        """UI-09: externe SELECTION_CHANGED in die Fixture-Liste + Attribut-Tabs
        spiegeln, OHNE selbst neu zu publishen (sonst Ping-Pong).

        Greift, wenn z. B. der Preset-Browser eine Gruppe waehlt
        (``set_selected_fids``). Der Gleichheits-Guard verhindert, dass das eigene
        Echo (nach ``_publish_selection``) einen ueberfluessigen Rebuild ausloest.
        """
        if getattr(self, "_veroeffentliche", False):
            return  # FM-41: eigenes Echo aus _publish_selection
        try:
            new_fids = list(getattr(self._state, "selected_fids", []) or [])
        except Exception:
            return
        # FM-HEADLAYOUT Slice 5: Kopf-Zeilen mitdenken. Traegt der State eine
        # ZELL-Auswahl (z. B. weil eine andere View Koepfe gewaehlt hat), spiegeln
        # wir genau die; sonst meint eine reine fid-Liste das ganze Geraet.
        cells = None
        getter = getattr(self._state, "get_selected_cells", None)
        if callable(getter):
            try:
                cells = list(getter() or [])
            except Exception:
                cells = None
        # FM-41: nur-Weiss-gewaehlte Geraete stehen nicht in ``selected_fids`` —
        # die Programmer-Liste der Geraete kommt deshalb aus den ZELLEN.
        if cells:
            new_fids = []
            for c in cells:
                f = parse_zelle(c)[0]
                if f is not None and f not in new_fids:
                    new_fids.append(f)
        # Gleichheit ueber fids UND Zellen (Review 29.09.): ein Wechsel „ganzes
        # Geraet" -> „nur Weiss 4" aendert die fids nicht, und die View blieb
        # sonst mit gerätweiten Reglern stehen — ein Rot-Regler fuhr dann alle
        # 48 RGB-Zonen.
        if new_fids == self._editor_fids and (
                cells is None or list(cells) == list(getattr(self, "_selected_cells", None) or [])):
            return  # eigenes Echo oder keine Aenderung
        want_cells = set(cells) if cells else {str(f) for f in new_fids}
        present = set()
        for it in self._alle_items():
            fid, head = self._cell_of_item(it)
            if fid is not None and head is None:
                present.add(fid)
        # Visuelle Selektion ohne _on_fixture_selected-Trigger (kein Re-Publish).
        self._fixture_list.blockSignals(True)
        self._fixture_list.clearSelection()
        for it in self._alle_items():
            fid, key = self._zelle_of_item(it)         # FM-41: auch „7:w3"
            if fid is None:
                continue
            if key in want_cells:
                it.setSelected(True)
                # UI-61: eine getroffene Kopf-Zeile aufklappen, sonst steht die
                # Auswahl unsichtbar hinter einem zugeklappten Pfeil.
                if it.parent() is not None:
                    it.parent().setExpanded(True)
        self._fixture_list.blockSignals(False)
        # Interne Auswahl in der vom Publisher vorgegebenen Reihenfolge uebernehmen.
        self._editor_fids = [f for f in new_fids if f in present]
        self._selected_cells = (list(cells) if cells
                                else [str(f) for f in self._editor_fids])
        self._rebuild_attr_editor()

    # ── Attr Tabs Build ──────────────────────────────────────────────────────

    def _rebuild_attr_editor(self):
        # BUG-CLEAR: gemeinsamer Punkt beider Auswahlwege — hier VOR dem
        # Early-Return unten, sonst bliebe die Beschriftung in Layouts ohne
        # Attribut-Tabs auf der zuletzt gesetzten Reichweite stehen.
        self._sync_clear_button()
        # UNTEN-Vorschau (Zonen-Layout) an aktuelle Auswahl koppeln.
        self._push_selection_to_preview()
        # Neue einheitliche Tab-Struktur (WP-5): die 4 Attribut-Container befuellen.
        if not hasattr(self, "_attr_group_tabs"):
            return

        def _clear(container):
            lay = container.layout()
            while lay.count():
                w = lay.takeAt(0).widget()
                if w:
                    # UI-64a: takeAt loest das Widget nur aus dem Layout — bis
                    # deleteLater greift, bliebe es an alter Stelle SICHTBAR
                    # stehen (Leer-Hinweis stand so doppelt im Reiter).
                    w.hide()
                    w.deleteLater()
            return lay

        try:
            fixtures = {f.fid: f for f in self._state.get_patched_fixtures()}
            selected = [fixtures[fid] for fid in self._editor_fids if fid in fixtures]
            if not selected:
                # UI-70: Einzelgeraete-Combo und Reiter ZUERST in den Grundzustand
                # (wie ein frisch geoeffneter Programmer ohne Auswahl). Vorher
                # blieb die Combo mit dem zuletzt gewaehlten Geraet („[1] PARD")
                # stehen — im Einzelmodus zielte sie damit auf ein Geraet, das
                # gar nicht mehr gewaehlt ist — und der Laser-Reiter blieb offen.
                self._update_fixture_combo([])
                self._tabs_grundzustand()
                self._vorschau_fuer_laser(False)
                self._lbl_selection.setText(_EMPTY_SELECTION_MSG)
                self._color_preview.set_fixtures([])
                self._template_channels = []
                for cont in self._attr_group_tabs.values():
                    hint = QLabel(_EMPTY_TAB_HINT)
                    hint.setObjectName("label_hint")
                    hint.setWordWrap(True)
                    _clear(cont).addWidget(hint)
                return

            # FM-HEADLAYOUT Slice 5: Ist die Auswahl auf Köpfe eingeschränkt, muss
            # die Kopfzeile das sagen — sonst steht dort „1 Gerät", während die
            # Regler nur einen Kopf treiben.
            # FM-14b (Nachbesserung): der Kopf-Name kommt aus DERSELBEN Quelle
            # wie die Zeile in der Geraeteliste. Vorher stand hier fest „K{h+1}"
            # — die Liste sagte „Pixel 3", die Kopfzeile darueber „K4", und der
            # Nutzer sah zwei Namen fuer dasselbe Segment nebeneinander.
            def _sel_name(f):
                ws = self._weiss_filter_for(f)
                if ws and self._nur_weiss(f):
                    return (f"[{f.fid}] {f.label} · "
                            + ", ".join(f"W{w + 1}" for w in sorted(ws)))
                hs = self._heads_filter_for(f)
                if not hs:
                    return f"[{f.fid}] {f.label}"
                ks = ", ".join(head_label_gemeinsam([f], h, kurz=True)
                               for h in sorted(hs))
                return f"[{f.fid}] {f.label} · {ks}"
            self._lbl_selection.setText(
                f"{len(selected)} Gerät(e): " +
                ", ".join(_sel_name(f) for f in selected[:3]) +
                ("..." if len(selected) > 3 else "")
            )
            self._color_preview.set_fixtures(selected)
            self._update_fixture_combo(selected)   # M5: Einzelmodus-Auswahl

            # Kanaele ALLER selektierten Geraete vereinigen (NICHT nur selected[0]),
            # damit Tabs (z.B. Gobo) UND die Schnellwahl-Bars erscheinen, sobald
            # IRGENDEIN selektiertes Geraet die Faehigkeit hat — unabhaengig von der
            # Auswahl-Reihenfolge. Vorher entschied nur das erste Geraet: stand ein
            # PAR vorne, blieben Gobo/Color/Shutter-Bars trotz Moving Heads versteckt
            # (dieselbe Template-Schwaeche wurde fuer den Mapping-Tab schon behoben).
            # Dedup pro Attribut; ein Kanal MIT ranges/kind wird als Repraesentant
            # bevorzugt (fuer die Slot-/Kind-Schnellwahl, z.B. Gobo-Bilder).
            # "Weitere" buendelt Beam+Effect+Other (eine Stelle, keine Doppelung).
            # FM-41: Geraete, die NUR ueber Weiss-Segmente gewaehlt sind, bekommen
            # KEINE geraeteweiten Regler — die fuehren den ganzen Balken (48
            # RGB-Zonen + Master), gemeint waren acht Weiss-Segmente. Sie werden
            # unten ueber den eigenen Weiss-Block bedient.
            normal = [f for f in selected if not self._nur_weiss(f)]
            union: dict[str, FixtureChannel] = {}
            for f in normal:
                for ch in get_channels_for_patched(f):
                    prev = union.get(ch.attribute)
                    if prev is None or (
                            not getattr(prev, "ranges", None)
                            and getattr(ch, "ranges", None)):
                        union[ch.attribute] = ch
            self._template_channels = list(union.values())
            groups: dict[str, list[FixtureChannel]] = {
                "Intensity": [], "Color": [], "Position": [], "Gobo": [],
                "Weitere": []
            }
            for ch in self._template_channels:
                grp = _classify_attribute(ch.attribute)
                if grp in ("Intensity", "Color", "Position", "Gobo"):
                    groups[grp].append(ch)
                else:  # Beam, Effect, Other
                    groups["Weitere"].append(ch)
            # Dimmer vor Shutter/Strobe (Strobe liegt "neben" dem Dimmer).
            groups["Intensity"].sort(
                key=lambda c: 0 if c.attribute in INTENSITY_ATTRS else 1)

            for key, cont in self._attr_group_tabs.items():
                inner = self._build_group_tab(key, groups.get(key, []), normal)
                _clear(cont).addWidget(inner)
            # FM-41: die gewaehlten Weiss-Segmente — ein Regler je Segment.
            weiss_block = self._weiss_block(selected)
            if weiss_block is not None:
                if normal:
                    self._attr_group_tabs["Color"].layout().addWidget(weiss_block)
                else:
                    # Nur Weiss gewaehlt: der Farb-Reiter zeigt NUR den Block —
                    # „Keine Color-Kanäle gefunden", Kopf-Umschalter und
                    # Farbwaehler darueber waeren hier irrefuehrend (in der
                    # echten App gesehen).
                    lay = _clear(self._attr_group_tabs["Color"])
                    lay.addWidget(weiss_block)
                    lay.addStretch(1)

            # UI-89: EINE Stelle entscheidet ueber die Reiterleiste und setzt
            # sie in einem Zug (nur Aenderungen, offener Reiter bleibt).
            nur_laser = all(self._ist_laser(f) for f in selected)
            self._reiter_anwenden(
                self._reiter_sichtbarkeit(selected, normal,
                                          weiss_block is not None),
                laser_zuerst=nur_laser)
            self._vorschau_fuer_laser(nur_laser and self._reiner_laser(selected))
        except RuntimeError:
            pass  # Widgets beim Layout-Wechsel zwischenzeitlich geloescht

    def _reiner_laser(self, selected) -> bool:
        """LAS-34: Laser OHNE Dimmer/Farbmischung — für sie zeigen Farbstreifen
        und Lampen-Vorschau nichts (ein schwarzes Feld mit dem Wort „Laser“)."""
        try:
            from src.ui.views.laser_view import LASER_KOMBI_ATTRS
            for f in selected:
                for ch in get_channels_for_patched(f):
                    if (getattr(ch, "attribute", "") or "") in LASER_KOMBI_ATTRS:
                        return False
            return bool(selected)
        except Exception:
            return False

    def _vorschau_fuer_laser(self, reiner_laser: bool):
        """LAS-34: Beim reinen Laser klappt die Lampen-Vorschau zu und der
        Farbstreifen verschwindet — der Laser-Reiter braucht die Höhe, und
        beide zeigen dort nichts. Der GEMERKTE Zustand (für alle anderen
        Geräte) bleibt unberührt: sobald etwas anderes gewählt ist, steht die
        Vorschau wieder so da wie vorher."""
        try:
            self._color_preview.setVisible(not reiner_laser)
            self._vorschau_grund_laser = bool(reiner_laser)
            self._vorschau_auto_anwenden()
        except RuntimeError:
            pass

    def _matrix_platz_knapp(self) -> bool:
        """UI-139 (Klick-Test, Fund 6): Matrix-Reiter offen und der Programmer
        so niedrig, dass der eingebettete Matrix-Editor mit offener Lampen-
        Vorschau nicht mehr bedienbar ist (1280 x 800 am Finger: ~180 px)."""
        try:
            tabs = getattr(self, "_main_tabs", None)
            idx = getattr(self, "_matrix_tab_index", -1)
            if tabs is None or idx < 0 or tabs.currentIndex() != idx:
                return False
            grenze = MATRIX_PLATZ_TOUCH if self._is_touch() else MATRIX_PLATZ_MAUS
            return 0 < self.height() < grenze
        except RuntimeError:
            return False

    def _vorschau_auto_anwenden(self):
        """LAS-34 / UI-139: Lampen-Vorschau von selbst zu, solange ein Grund
        besteht (reiner Laser gewaehlt; Matrix-Reiter bei knapper Hoehe).
        Das Zuklappen wird nicht gemerkt; faellt der letzte Grund weg, steht
        die Vorschau wieder so da wie vorher."""
        try:
            tp = getattr(self, "_tile_preview", None)
            if tp is None:
                return
            soll = (getattr(self, "_vorschau_grund_laser", False)
                    or self._matrix_platz_knapp())
            if soll and not self._vorschau_auto_zu:
                self._vorschau_vorher = tp.is_collapsed()
                self._vorschau_auto_zu = True
                tp.set_collapsed(True)          # ohne Signal: nichts gemerkt
            elif not soll and self._vorschau_auto_zu:
                self._vorschau_auto_zu = False
                tp.set_collapsed(self._vorschau_vorher)
        except RuntimeError:
            pass

    def resizeEvent(self, event):  # noqa: N802 (Qt-Name)
        super().resizeEvent(event)
        self._vorschau_auto_anwenden()          # UI-139: Hoehe geaendert

    @staticmethod
    def _ist_laser(fx) -> bool:
        try:
            from src.ui.views.laser_view import fixture_has_laser_capability
            return bool(fixture_has_laser_capability(fx))
        except Exception:
            return False

    def _reiter_sichtbarkeit(self, selected, normal, hat_weiss: bool) -> dict:
        """UI-89: welche Reiter die Auswahl braucht — ``{Seite: sichtbar}``.

        Entschieden wird ueber die FAEHIGKEITEN der Auswahl (Vereinigung aller
        gewaehlten Geraete), nicht ueber den Geraetetyp. Ein Reiter erscheint
        nur, wenn er fuer die Auswahl etwas Bedienbares enthaelt:

        * Was ein Laser allein ueber seinen eigenen Reiter bedient
          (``nur_im_laser_reiter``: Betriebsart, Musterauswahl, Groesse,
          Geschwindigkeiten, Laserfarbe …), zaehlt nicht fuer Intensity/Gobo/
          Weitere. Vorher standen diese Reiter bei einem reinen Laser, weil
          die Betriebsart ein ``shutter``-, die Musterauswahl ein
          ``gobo_wheel``-Kanal ist. Dimmer/RGB/Strobe eines Kombi-Lasers und
          alles, was der Laser-Reiter nicht kennt, zaehlen weiter.
        * Intensity: bei Dimmer-/Shutter-Kanaelen — oder bei Farbe (FM-48/
          UXT-10: dort steht der Hinweis „Helligkeit laeuft ueber die Farbe").
        * Matrix: nur wenn die Auswahl etwas hat, das eine Matrix treiben
          kann (Dimmer oder Farbe). Vorher hing der Reiter gar nicht an der
          Auswahl.
        * Assistent und Paletten bleiben immer: Szene/Chaser anlegen,
          „Programmer → Szene" und die Funktionsliste haengen nicht an der
          Geraeteart, und Paletten gibt es auch fuer Laser-Muster.
        """
        from src.core.app_state import _DIM_INTENSITY_ATTRS
        try:
            from src.ui.views.laser_view import nur_im_laser_reiter
        except Exception:
            def nur_im_laser_reiter(_attr):
                return False
        alle: set[str] = set()       # jedes Attribut der Auswahl
        zaehlt: set[str] = set()     # … ohne das Laser-Eigene der Laser
        hat_laser = False
        hat_bildschirm = False
        for f in selected:
            if (getattr(f, "fixture_type", "") or "").strip().lower() == "screen":
                hat_bildschirm = True
            ist_laser = self._ist_laser(f)
            hat_laser = hat_laser or ist_laser
            for ch in get_channels_for_patched(f):
                attr = getattr(ch, "attribute", "") or ""
                alle.add(attr)
                if f in normal and not (ist_laser
                                        and nur_im_laser_reiter(attr)):
                    zaehlt.add(attr)
        gruppen = {_classify_attribute(a) for a in zaehlt}
        hat_farbe = "Color" in gruppen or hat_weiss
        hat_pos = "Position" in gruppen
        hat_efx = hat_pos
        if not hat_efx:
            # LAS-22: auch fuer Laser, die ihr Bild ueber laser_x/laser_y
            # bewegen — der EFX-Editor schreibt dann diese Achsen.
            try:
                from src.ui.views.efx_view import laser_achsen_attrs
                hat_efx = any(
                    laser_achsen_attrs(
                        getattr(ch, "attribute", "")
                        for ch in get_channels_for_patched(f))
                    for f in selected)
            except Exception:
                hat_efx = False
        tabs = self._attr_group_tabs
        plan = {
            tabs["Intensity"]: "Intensity" in gruppen or hat_farbe,
            tabs["Color"]: hat_farbe,
            tabs["Position"]: hat_pos,
            # M2.1: Gobo-Tab nur bei vorhandenen Gobo-Kanaelen.
            tabs["Gobo"]: "Gobo" in gruppen,
            # FM-48: kein leeres „Weitere" (Beam + Effect + Other).
            tabs["Weitere"]: bool(
                gruppen - {"Intensity", "Color", "Position", "Gobo"}),
            # M-Map: sobald EIN Pan/Tilt-Geraet in der Auswahl ist.
            self._mapping_page: bool(alle & {"pan", "tilt"}),
            self._efx_page: hat_efx,
            self._rgb_page: hat_farbe or bool(zaehlt & _DIM_INTENSITY_ATTRS),
            # LAS-02: sobald EIN Laser in der Auswahl ist.
            self._laser_page: hat_laser,
        }
        if getattr(self, "_bildschirm_page", None) is not None:
            plan[self._bildschirm_page] = hat_bildschirm
        return plan

    def _reiter_anwenden(self, plan: dict, laser_zuerst: bool = False):
        """UI-89: Reiter-Sichtbarkeit in einem Zug setzen.

        Nur ECHTE Aenderungen gehen an Qt — eine unveraenderte Auswahl baut
        die Leiste nicht um (kein Flackern). Der offene Reiter bleibt, wenn es
        ihn danach noch gibt; sonst springt die Ansicht auf den ersten
        sinnvollen (``_erster_reiter``). ``currentChanged`` feuert dabei
        hoechstens EINMAL — Qt waehlt beim Ausblenden des offenen Reiters
        selbst einen Nachbarn, der als Zwischenhalt den Programmer-Fokus
        (ENG-02) kurz falsch gesetzt haette.
        """
        t = self._main_tabs
        offen = t.currentWidget()
        offen_idx = t.currentIndex()
        geblockt = t.blockSignals(True)
        try:
            for seite, sichtbar in plan.items():
                idx = t.indexOf(seite)
                if idx >= 0 and t.isTabVisible(idx) != bool(sichtbar):
                    t.setTabVisible(idx, bool(sichtbar))
            idx = t.indexOf(offen) if offen is not None else -1
            if idx < 0 or not t.isTabVisible(idx):
                idx = self._erster_reiter(laser_zuerst)
            if idx >= 0 and idx != t.currentIndex():
                t.setCurrentIndex(idx)
        finally:
            t.blockSignals(geblockt)
        if t.currentIndex() != offen_idx:
            t.currentChanged.emit(t.currentIndex())

    def _erster_reiter(self, laser_zuerst: bool = False) -> int:
        """Erster sinnvoller Reiter: der erste sichtbare Attribut-Reiter; gibt
        es keinen oder besteht die Auswahl nur aus Lasern, der Laser-Reiter;
        sonst der erste sichtbare ueberhaupt."""
        t = self._main_tabs

        def _sichtbar(seite) -> int:
            idx = t.indexOf(seite)
            return idx if idx >= 0 and t.isTabVisible(idx) else -1

        attr = [i for i in map(_sichtbar, self._attr_group_tabs.values())
                if i >= 0]
        laser = _sichtbar(getattr(self, "_laser_page", None))
        if laser >= 0 and (laser_zuerst or not attr):
            return laser
        if attr:
            return attr[0]
        return next((i for i in range(t.count()) if t.isTabVisible(i)), -1)

    def _tabs_grundzustand(self):
        """UI-70: Reiter-Sichtbarkeit wie beim Aufbau ohne Auswahl.

        Faehigkeits-Reiter (Gobo, Position, Mapping, EFX, Laser) aus;
        Intensity, Color und Weitere AN — dort steht der Hinweis „erst ein
        Geraet waehlen" — und Matrix AN (arbeitet auch auf Gruppen). Eine
        Quelle fuer den Leer-Zweig von ``_rebuild_attr_editor``; ein Reiter,
        der hier fehlt, bliebe nach dem Leeren mit dem Stand der alten Auswahl
        offen.
        """
        tabs = self._attr_group_tabs
        plan = {tabs[k]: k in ("Intensity", "Color", "Weitere") for k in tabs}
        for name, sichtbar in (("_mapping_page", False), ("_efx_page", False),
                               ("_laser_page", False), ("_rgb_page", True),
                               ("_bildschirm_page", False)):
            seite = getattr(self, name, None)
            if seite is not None:
                plan[seite] = sichtbar
        self._reiter_anwenden(plan)

    def _build_group_tab(self, group_name: str,
                         channels: list[FixtureChannel],
                         fixtures: list[PatchedFixture]) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # Sub-Toolbar (bleibt FEST oben, scrollt nicht mit)
        sub_tb = QHBoxLayout()
        # Anzeige-Label fuer den Fan-Button: group_name bleibt der interne Routing-
        # Key (durchgereicht an _open_fan_tool_for_group), nur die ANZEIGE wird
        # eingedeutscht.
        _fan_group_labels = {
            "Intensity": "Intensität", "Color": "Farbe", "Position": "Position",
            "Gobo": "Gobo", "Weitere": "Weitere",
        }
        b_fan = QPushButton(
            f"Fächern: {_fan_group_labels.get(group_name, group_name)}...")
        b_fan.clicked.connect(weak_slot(self._open_fan_tool_for_group, group_name))
        sub_tb.addWidget(b_fan)

        if group_name == "Color":
            b_ct = QPushButton("Color Picker (Fenster)")
            b_ct.setCheckable(True)
            b_ct.setToolTip("Öffnet den Color Picker als eigenes, frei platzierbares "
                            "Fenster (statt unten eingebettet/abgeschnitten).")
            b_ct._cp_tab = tab
            b_ct.toggled.connect(self._on_cp_button_toggled)
            tab._cp_button = b_ct
            sub_tb.addWidget(b_ct)
            # Mehrkopf-Farbgeraet (z. B. Spider mit 2 RGBW-Baenken): Umschalter
            # Synchron <-> Getrennt fuer die Farbregler.
            if self._color_head_count() > 1:
                sub_tb.addWidget(QLabel("Köpfe:"))
                head_combo = QComboBox()
                head_combo.addItem("Synchron (beide gleich)"
                                   if self._color_head_count() == 2
                                   else "Synchron (alle gleich)", "sync")
                head_combo.addItem("Getrennt (pro Kopf)", "separate")
                head_combo.setCurrentIndex(
                    0 if self.color_head_mode() == "sync" else 1)
                head_combo.setToolTip(
                    "Synchron: ein Regler je Farbe steuert alle Köpfe gemeinsam.\n"
                    "Getrennt: jeder Kopf (z. B. linke/rechte Spider-Bar) hat "
                    "eigene Farbregler.\n\n"
                    "Gilt nur für Geräte, die im Patch-Dialog auf "
                    "„Mehrkopf-Programmierung: Automatisch“ stehen — eine dort "
                    "fest gesetzte Wahl („Köpfe einzeln“ / „Als eine Lampe“) "
                    "schlägt diese Voreinstellung.")
                head_combo.currentIndexChanged.connect(
                    self._on_color_head_combo_changed)
                # FM-HEADLAYOUT Slice 2: Hat KEIN ausgewaehltes Mehrkopf-Geraet
                # mehr „auto", entscheidet die Pro-Fixture-Wahl allein — dann
                # waere ein bedienbarer Umschalter eine Luege. Deaktiviert statt
                # versteckt: die globale Voreinstellung bleibt sichtbar.
                _pinned = not self._has_auto_mode_color_head_fixture()
                if _pinned:
                    head_combo.setEnabled(False)
                    # Das App-Stylesheet greyt eine disabled QComboBox NICHT ab
                    # (live geprueft): ohne eigenen Hinweis klickt man ins Leere,
                    # ohne den Grund zu sehen. Darum abgeblendet + Klartext daneben.
                    head_combo.setStyleSheet(
                        "QComboBox:disabled { color: #8a8a8a; }")
                    head_combo.setToolTip(
                        head_combo.toolTip() + "\n\nHier ohne Wirkung: alle "
                        "ausgewählten Mehrkopf-Geräte haben im Patch-Dialog eine "
                        "feste Wahl.")
                sub_tb.addWidget(head_combo)
                if _pinned:
                    # Slice 5: Grund benennen — „Kopf gewählt" ist etwas anderes
                    # als „im Patch-Dialog festgelegt", auch wenn beide den
                    # Umschalter überstimmen.
                    _by_head = any(self._heads_filter_for(f) is not None
                                   for f in self._kopf_fixtures())
                    _pin_hint = QLabel("↳ Kopf gewählt — Regler folgen der Auswahl"
                                       if _by_head
                                       else "↳ pro Gerät gesetzt (Patch-Dialog)")
                    _pin_hint.setStyleSheet("color: #8a8a8a;")
                    _pin_hint.setToolTip(head_combo.toolTip())
                    sub_tb.addWidget(_pin_hint)
        sub_tb.addStretch(1)
        layout.addLayout(sub_tb)

        # EIN äußerer Scroll für den GESAMTEN Tab-Inhalt (Schnellwahl + Tools +
        # Slider). Früher hingen Schnellwahl/Auto-Bar fix ÜBER dem Slider-Scroll
        # und konnten unter --touch abgeschnitten werden; jetzt scrollt alles
        # zusammen (wie der Matrix-Editor), nichts wird mehr geklippt.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        ilay = QVBoxLayout(inner)
        ilay.setContentsMargins(0, 0, 0, 0)
        ilay.setSpacing(6)
        ilay.setAlignment(Qt.AlignmentFlag.AlignTop)

        # Capability-Schnellwahl (M2.2/M2.4): Kacheln aus den Fixture-Daten.
        self._add_quick_select(ilay, group_name, fixtures)

        # P8: Position-Tool fest als Aufklapp-Bereich im Layoutfluss — ersetzt
        # den frueheren "einbetten"-Toggle (dynamisches add/delete verschob das
        # Layout und konnte ueberlappen). Zustand merkt sich ui_prefs.
        # Spider (Doppelbar, zwei separate Tilts, kein Pan) bekommen ein eigenes
        # Tool: das XY-Pad waere irrefuehrend (Pan tut nichts, beide Bars sind nur
        # ueber den Mehrkopf-Schluessel tilt/tilt#1 getrennt steuerbar).
        if group_name == "Position":
            spider = self._selection_is_spider(fixtures)
            try:
                from src.ui.widgets.collapsible_section import CollapsibleSection
                if spider:
                    from src.ui.widgets.spider_position_tool import SpiderPositionTool
                    from src.core.app_state import tilt_head_count
                    heads = tilt_head_count(fixtures[0]) if fixtures else 2
                    spt = SpiderPositionTool(head_count=heads)
                    spt.set_live(True)
                    section = CollapsibleSection(
                        f"Spider-Position ({heads} Tilts)", spt, collapsed=False,
                        prefs_key="programmer_spider_position_tool")
                else:
                    from src.ui.widgets.position_tool import PositionTool
                    pt = PositionTool()
                    pt.set_live(True)   # M3.1: eingebettet wirkt das Pad sofort
                    # UI-146: mit den echten Pan/Tilt-Werten starten (nur lesen).
                    pt.aus_programmer_laden()
                    section = CollapsibleSection(
                        "Position-Tool (XY-Pad)", pt, collapsed=True,
                        prefs_key="programmer_position_tool")
                ilay.addWidget(section)
            except Exception as e:
                print(f"[programmer_view] position tool embed error: {e}")

        # Slider-Liste
        if not channels:
            msg = f"Keine {group_name}-Kanäle gefunden."
            # UXT-10: Bei reinen RGBW-Geräten ohne separaten Dimmer sucht der
            # Einsteiger im Intensity-Tab vergeblich — Helligkeit läuft dort über
            # die Farbe. Statt einer sackgassigen Meldung ein Hinweis mit Weg.
            if group_name == "Intensity" and any(
                    (getattr(ch, "attribute", "") or "").startswith("color_")
                    for fx in fixtures
                    for ch in get_channels_for_patched(fx)):
                msg = ("Dieser Modus hat keinen separaten Dimmer — die "
                       "Helligkeit läuft über die Farbe (Color-Tab).")
            lbl = QLabel(msg)
            lbl.setWordWrap(True)
            ilay.addWidget(lbl)
        elif group_name == "Color" and self._color_head_count() > 1:
            # Mehrkopf-Farbgeraet (Spider): je nach Modus Synchron-/Pro-Kopf-Regler
            # statt der pro Attribut deduplizierten Standard-Slider.
            self._add_color_head_sliders(ilay, fixtures)
        else:
            # Spider-Position: die generischen Pan/Tilt-Slider entfallen (ein
            # einzelner "tilt"-Slider koennte die zwei Bars nicht trennen) — das
            # SpiderPositionTool oben uebernimmt beide Tilts.
            spider_pos = (group_name == "Position"
                          and self._selection_is_spider(fixtures))
            # A3D-36: … das galt aber nur, solange die Auswahl NUR aus Spidern
            # besteht (`_selection_is_spider` ist ein hartes all(...)). Bei
            # GEMISCHTER Auswahl (Spider + Moving Head) fiel der Tab in den
            # generischen Loop mit dem pro Attribut deduplizierten Template —
            # gemessen: EIN "tilt"-Regler fuer BEIDE Geraete, also war die zweite
            # Bar des Spiders ueberhaupt nicht mehr erreichbar, und der
            # "pan"-Regler zielte zusaetzlich auf ein Geraet ohne Pan-Kanal.
            # Zwei Eimer statt alles-oder-nichts, genau wie es
            # _add_color_head_sliders seit FM-HEADLAYOUT Slice 2 vormacht.
            spider_fx, rest_fx = self._position_head_buckets(group_name, fixtures)
            gemischt = bool(spider_fx) and bool(rest_fx)
            if gemischt:
                ilay.addWidget(self._head_block_label(
                    "Tilt je Bar (Spider)", spider_fx))
                self._add_per_head_tilt_sliders(ilay, spider_fx)
                ilay.addWidget(self._head_block_label(
                    "Position geräteweit", rest_fx))
            for ch in channels:
                # Reset/Rekalibrierung bekommt bewusst KEINEN Dauer-Slider —
                # nur den sicheren Button (ResetActionButton, _add_quick_select).
                if ch.attribute == "reset":
                    continue
                if spider_pos and ch.attribute in ("pan", "tilt",
                                                   "pan_fine", "tilt_fine"):
                    continue
                ziele = fixtures
                if gemischt and ch.attribute in ("pan", "tilt", "pan_fine"):
                    # Die Spider haben ihren eigenen Block; ein geraeteweiter
                    # "tilt"-Regler wuerde sie nur wieder auf Kopf 0 ziehen, und
                    # "pan"/"pan_fine" gibt es bei ihnen ueberhaupt nicht
                    # (>=2 Tilt, 0 Pan — genau das macht sie zu Dual-Tiltern).
                    # ``tilt_fine`` bleibt BEWUSST beim geraeteweiten Regler:
                    # das ist das untere Byte derselben Achse, ein Regler je Kopf
                    # dafuer waere eine neue Semantik statt eines Bugfixes. Von
                    # 22 Dual-Tilt-Modi der Library haben 2 ueberhaupt ein
                    # tilt_fine; deren Verhalten bleibt damit unveraendert.
                    ziele = rest_fx
                if not ziele:
                    continue
                if ch.attribute == "raw":
                    # FM-33: unerkannte Kanaele — Sammelregler + (bei EINEM
                    # gewaehlten Geraet) ein Regler je Kanal.
                    self._add_raw_regler(ilay, ch, ziele, fixtures)
                    continue
                for _head, _owners in self._slider_head_buckets(ziele, ch):
                    # FM-14b: dieselbe EINE Quelle wie die Geraeteliste — und
                    # sie nennt nur dort ein Segment, wo der Kopf-Index eines
                    # adressiert (s. _head_slider_label).
                    ilay.addWidget(AttributeSlider(
                        ch, _owners, self._state, owner=self, head=_head,
                        display_name=(None if _head is None else
                                      self._head_slider_label(
                                          _owners, ch, _head))))
                    if _head is None:
                        for k, owners_k, ch_k in self._weitere_gleiche_kanaele(_owners, ch):
                            ilay.addWidget(AttributeSlider(
                                ch_k, owners_k, self._state, owner=self, head=k,
                                display_name=ch_k.name))
        ilay.addStretch(1)

        scroll.setWidget(inner)
        layout.addWidget(scroll, stretch=1)

        return tab

    # ── Gruppen-Modus (M5) ────────────────────────────────────────────────────

    def group_mode(self) -> str:
        return getattr(self, "_group_mode", "linked")

    def active_fixture_index(self) -> int:
        return getattr(self, "_active_fixture_idx", 0)

    def active_fixture_fid(self):
        """fid des in der Einzeln-Combo aktiven Fixtures (None wenn unbekannt).
        Identitaets-basiert statt Index-basiert: Kopf-Slider im Getrennt-Modus
        arbeiten auf einer GEFILTERTEN Fixture-Teilmenge, dort zeigt der rohe
        Combo-Index sonst aufs falsche Geraet."""
        fids = getattr(self, "_combo_selected_fids", None)
        idx = self.active_fixture_index()
        if fids and 0 <= idx < len(fids):
            return fids[idx]
        return None

    def _on_group_mode_toggled(self, key: str, checked: bool):
        """Bound-Slot statt Lambda (STAB-10): nur der AKTIV werdende Radio-Button
        schaltet den Modus (toggled feuert auch für den abgewählten)."""
        if checked:
            self._set_group_mode(key)

    def _set_group_mode(self, key: str):
        self._group_mode = key
        if hasattr(self, "_fixture_combo"):
            self._fixture_combo.setEnabled(
                key == "individual" and self._fixture_combo.count() > 0)
        try:
            prefs = _load_prefs()
            prefs["programmer_group_mode"] = key
            _save_prefs(prefs)
        except Exception:
            pass
        self._rebuild_attr_editor()

    def _on_active_fixture_changed(self, idx: int):
        self._active_fixture_idx = max(0, idx)
        if self.group_mode() == "individual":
            self._rebuild_attr_editor()

    def _update_fixture_combo(self, selected):
        if not hasattr(self, "_fixture_combo"):
            return
        combo = self._fixture_combo
        combo.blockSignals(True)
        combo.clear()
        # fid-Liste parallel zur Combo pflegen (Quelle fuer active_fixture_fid()).
        self._combo_selected_fids = [f.fid for f in selected]
        for f in selected:
            combo.addItem(f"[{f.fid}] {f.label}")
        if self._active_fixture_idx >= len(selected):
            self._active_fixture_idx = 0
        combo.setCurrentIndex(self._active_fixture_idx if selected else -1)
        # UI-70: ohne Auswahl gibt es kein Geraet zu waehlen -> Combo aus.
        combo.setEnabled(self.group_mode() == "individual" and bool(selected))
        combo.blockSignals(False)

    def _is_touch(self) -> bool:
        try:
            from src.ui.touch_keyboard import is_touch_mode
            return bool(is_touch_mode())
        except Exception:
            return False

    def _template_channel_in(self, attrs: tuple):
        """Erstes Template-Kanalobjekt mit einem dieser Attribute (oder None)."""
        for ch in getattr(self, "_template_channels", []):
            if ch.attribute in attrs:
                return ch
        return None

    def _position_head_buckets(self, group_name: str, fixtures) -> tuple:
        """A3D-36: Position-Auswahl in ``(mehrkopf_tilt, rest)`` teilen.

        Nur fuer den Position-Tab und nur, wenn ueberhaupt ein Mehrkopf-Tilter
        dabei ist — sonst ist der erste Eimer leer und der Aufbau bleibt
        byte-identisch zum Bestand (auch die reine Spider-Auswahl, die weiterhin
        ueber ``spider_pos`` + SpiderPositionTool laeuft)."""
        if group_name != "Position":
            return [], list(fixtures or [])
        try:
            from src.core.app_state import is_dual_tilt_fixture
        except Exception:
            return [], list(fixtures or [])
        spider, rest = [], []
        for f in fixtures or []:
            try:
                (spider if is_dual_tilt_fixture(f) else rest).append(f)
            except Exception:
                rest.append(f)
        return spider, rest

    def _add_per_head_tilt_sliders(self, ilay, fixtures):
        """Ein Tilt-Regler JE BAR fuer die Mehrkopf-Tilter der Auswahl.

        Vorlage ist das tilt-reichste Geraet des Blocks (nicht ``fixtures[0]``);
        jeder Regler bekommt nur die Geraete, die diesen Kopf wirklich haben —
        sonst entstuende ein ``tilt#N`` ohne Kanal, und der Kopf fiele im
        DMX-Pfad still auf seinen Default zurueck (Fehlerklasse FM-9/A5).
        Beschriftung aus derselben EINEN Quelle wie ueberall sonst
        (``_head_slider_label``): am gewoehnlichen Doppeltilter ``· K1``/``· K2``
        wie bisher, an einem als ``pixel_head`` gefuehrten Geraet der Name des
        Tilt-Kanals selbst — die zweite TILT-Achse ist dort kein Pixel."""
        if not fixtures:
            return
        template = max(fixtures, key=self._tilt_count)
        occ = 0
        for ch in get_channels_for_patched(template):
            if ch.attribute != "tilt":
                continue
            owners = [f for f in fixtures if self._tilt_count(f) > occ]
            if owners:
                if occ > 0:
                    self._seed_separate_head(owners, ch, occ)
                ilay.addWidget(AttributeSlider(
                    ch, owners, self._state, owner=self, head=occ,
                    display_name=self._head_slider_label(owners, ch, occ)))
            occ += 1

    @staticmethod
    def _tilt_count(fixture) -> int:
        """Kopfzahl der TILT-Achse — dieselbe Quelle, die auch das
        SpiderPositionTool nach der Zahl seiner Regler fragt."""
        try:
            from src.core.app_state import tilt_head_count
            return int(tilt_head_count(fixture))
        except Exception:
            return 1

    def _selection_is_spider(self, fixtures) -> bool:
        """True, wenn die uebergebene Auswahl ausschliesslich aus spider-/doppel-
        tilter-artigen Geraeten besteht (>=2 Tilt, KEIN Pan — egal ob mit/ohne
        Farbe). Nur dann schalten Position-/FX-Tab auf die Spider-Bedienung um;
        gemischte oder Moving-Head-Auswahlen bleiben unveraendert (zentrale
        is_dual_tilt_fixture — breiter als is_spider_fixture)."""
        try:
            from src.core.app_state import is_dual_tilt_fixture
            return bool(fixtures) and all(is_dual_tilt_fixture(f) for f in fixtures)
        except Exception:
            return False

    # ── Farb-Kopf-Modus (Spider & Co.: Synchron vs. Getrennt) ──────────────────

    def color_head_mode(self) -> str:
        return getattr(self, "_color_head_mode", "sync")

    def _selected_fixtures(self) -> list:
        """Die aktuell ausgewaehlten Fixture-Objekte (in Auswahl-Reihenfolge)."""
        by_fid = {f.fid: f for f in self._state.get_patched_fixtures()}
        return [by_fid[fid] for fid in getattr(self, "_editor_fids", [])
                if fid in by_fid]

    def _kopf_fixtures(self) -> list:
        """FM-51 Scheibe B: die Geraete, auf die der Kopf-Umschalter
        („Köpfe: Synchron/Getrennt") wirkt — die Editor-Liste OHNE Geraete, die
        NUR ueber Weiss-Segmente gewaehlt sind. Deren Farbkoepfe (z. B. die 48
        RGB-Zonen des Balkens) sind nicht gewaehlt: sie duerfen den Umschalter
        weder einblenden noch von „Synchron" ihre ``color_*#N`` geloescht
        bekommen."""
        return [f for f in self._selected_fixtures() if not self._nur_weiss(f)]

    @staticmethod
    def _color_head_counts(fixture) -> dict:
        """Vorkommen je RGB(W)-Farb-Attribut in DIESEM Fixture (= Farb-Koepfe)."""
        counts: dict[str, int] = {}
        chans = get_channels_for_patched(fixture)
        for ch in chans:
            if ch.attribute in COLOR_ATTRS:
                counts[ch.attribute] = counts.get(ch.attribute, 0) + 1
        # FM-41 (Scheibe 3b): eine EIGENE Weiss-Achse ist kein Farbkopf-Attribut
        # (ZQ06121: 8 Weiss-Segmente neben 48 RGB-Zonen). Sonst bekaeme Kopf 4
        # einen Weiss-Regler, der seit 3b nichts mehr schreibt — die Segmente
        # stehen als eigene Zeilen „Weiß N" im Baum.
        if "color_w" in counts and weiss_ist_eigene_achse_for_channels(chans, fixture):
            counts.pop("color_w", None)
        return counts

    def _color_head_count(self) -> int:
        """Maximale Farb-Kopf-Zahl ueber ALLE ausgewaehlten Fixtures (nicht nur
        das Template selected[0]). >1 => mind. ein Mehrkopf-Farbgeraet ist dabei
        (z. B. Spider mit zwei RGBW-Baenken) -> Synchron/Getrennt-Umschalter."""
        best = 1
        for f in self._kopf_fixtures():
            c = self._color_head_counts(f)
            if c:
                best = max(best, max(c.values()))
        return best

    def _has_auto_mode_color_head_fixture(self) -> bool:
        """FM-HEADLAYOUT Slice 2: Gibt es in der Auswahl ein Mehrkopf-Farbgeraet,
        das noch der GLOBALEN Voreinstellung folgt (``head_mode == "auto"``)?
        Nur dann hat der Umschalter im Color-Tab ueberhaupt eine Wirkung.

        Slice 5: Ein Geraet mit aktiver KOPF-Auswahl zaehlt hier NICHT mehr — die
        Kopf-Wahl schlaegt den Modus, der Umschalter waere fuer dieses Geraet also
        wirkungslos. Sonst zeigte er „Synchron", waehrend sichtbar Pro-Kopf-Regler
        stehen (die Klasse „sichtbarer Zustand != Logikzustand", die schon zweimal
        live aufgefallen ist)."""
        for f in self._kopf_fixtures():
            if self._heads_filter_for(f) is not None:
                continue
            counts = self._color_head_counts(f)
            if counts and max(counts.values()) > 1 \
                    and normalize_head_mode(getattr(f, "head_mode", "auto")) == "auto":
                return True
        return False

    def _on_color_head_combo_changed(self, index: int):
        """Bound-Slot statt Lambda (STAB-10): Combo über den Sender auflösen."""
        combo = self.sender()
        if combo is not None:
            self._set_color_head_mode(combo.itemData(index))

    def _set_color_head_mode(self, key: str):
        if key not in ("sync", "separate") or key == self.color_head_mode():
            return
        self._color_head_mode = key
        try:
            prefs = _load_prefs()
            prefs["programmer_color_head_mode"] = key
            _save_prefs(prefs)
        except Exception:
            pass
        # Synchron: vorhandene Pro-Kopf-Abweichungen entfernen, damit alle Koepfe
        # wieder dem einfachen Schluessel folgen. Getrennt braucht KEIN Seeding —
        # die Pro-Kopf-Regler lesen den effektiven Wert (Kopf N, sonst Kopf 0),
        # es entstehen also keine toten "attr#N"-Schluessel.
        if key == "sync":
            self._normalize_color_heads_to_sync()
        self._rebuild_attr_editor()

    def _normalize_color_heads_to_sync(self):
        """Entfernt die "attr#N"-Pro-Kopf-Farbwerte der Auswahl (pro Fixture nur
        bis zu dessen echter Kopf-Zahl), sodass alle Koepfe wieder dem einfachen
        Schluessel folgen (Flush-Fallback) — so wirken auch Schnellwahl/Picker
        wieder auf beide Koepfe.

        FM-HEADLAYOUT Slice 2: Fixtures, die PRO FIXTURE auf „Koepfe einzeln"
        stehen, bleiben verschont — ihre Pro-Kopf-Werte sind gewollt, und der
        globale Umschalter darf sie nicht plattmachen."""
        with _pv.schritt(self._state, "Köpfe synchron"):   # FM-52: EIN Schritt
            for f in self._kopf_fixtures():
                if self._fixture_color_head_mode(f) == "separate":
                    continue
                prog = self._state.programmer.get(f.fid, {})
                for attr, cnt in self._color_head_counts(f).items():
                    for h in range(1, cnt):
                        if f"{attr}#{h}" in prog:
                            self._state.clear_programmer_value(f.fid, f"{attr}#{h}")

    def _fixture_color_head_mode(self, fixture) -> str:
        """FM-HEADLAYOUT Slice 2: „sync"/„separate" fuer DIESES Fixture.

        Der Pro-Fixture-``head_mode`` (Patch-Dialog „Mehrkopf-Programmierung")
        schlaegt den globalen Umschalter; ``auto`` erbt ihn. Vorrang-Regel liegt
        als reine Funktion im Leaf-Modul ``core.head_mode`` (EINE Quelle)."""
        return effective_color_head_mode(
            getattr(fixture, "head_mode", "auto"), self.color_head_mode())

    def _add_color_head_sliders(self, ilay, fixtures):
        """Baut die Farbregler der Mehrkopf-Geraete der Auswahl.

        Der Modus wird PRO FIXTURE bestimmt (``_fixture_color_head_mode``):
        - "sync": ein Regler je Farbe, treibt alle Koepfe des Geraets gemeinsam.
        - "separate": ein Regler je Kopf (N-tes Vorkommen).
        Enthaelt die Auswahl beide Sorten (z. B. ein als „eine Lampe" gesetzter
        Hydrabeam + ein Spider auf „Koepfe einzeln"), entstehen BEIDE Bloecke —
        mit Zwischen-Ueberschrift, damit sichtbar ist, warum es zwei Saetze
        Farbregler gibt. Ist nur eine Sorte dabei (der Normalfall: alles
        ``auto``), ist der Aufbau byte-identisch zu vorher."""
        if not fixtures:
            return
        # Slice 5: Eine aktive KOPF-Auswahl ist eine ausdrückliche Nutzer-Ansage
        # („nur dieser Kopf") und schlägt daher den Modus — das Gerät landet im
        # Pro-Kopf-Block, auch wenn es sonst synchron liefe.
        sync_fx = [f for f in fixtures
                   if self._heads_filter_for(f) is None
                   and self._fixture_color_head_mode(f) == "sync"]
        sep_fx = [f for f in fixtures
                  if self._heads_filter_for(f) is not None
                  or self._fixture_color_head_mode(f) == "separate"]
        mixed = bool(sync_fx) and bool(sep_fx)
        if sync_fx:
            if mixed:
                ilay.addWidget(self._head_block_label(
                    "Als eine Lampe (Köpfe synchron)", sync_fx))
            self._add_sync_color_sliders(ilay, sync_fx)
        if sep_fx:
            if mixed:
                ilay.addWidget(self._head_block_label(
                    "Köpfe einzeln", sep_fx))
            self._add_per_head_color_sliders(ilay, sep_fx)

    @staticmethod
    def _head_block_label(title: str, fixtures) -> QLabel:
        """Zwischen-Ueberschrift fuer einen Farbregler-Block (nur bei gemischter
        Auswahl) — nennt die betroffenen Geraete, damit die zwei Saetze Regler
        zuordenbar sind."""
        names = ", ".join(str(getattr(f, "label", "") or f"Fixture {f.fid}")
                          for f in fixtures)
        lbl = QLabel(f"<b>{title}</b> — {names}")
        lbl.setWordWrap(True)
        return lbl

    def _color_template_channels(self, fixtures):
        """(Farb-Kanaele mit Kopf-Index, Vorkommen je Attribut) der Vorlage.

        Kanal-Vorlage ist das farb-reichste Geraet der uebergebenen Menge (nicht
        zwingend selected[0]) — bei der Bucket-Aufteilung also jeweils das
        reichste Geraet DES BLOCKS."""
        template = max(
            fixtures,
            key=lambda f: max(self._color_head_counts(f).values(), default=0))
        occ: dict[str, int] = {}
        color_chs = []   # (channel, head_index)
        for ch in get_channels_for_patched(template):
            if ch.attribute in COLOR_ATTRS:
                h = occ.get(ch.attribute, 0)
                occ[ch.attribute] = h + 1
                color_chs.append((ch, h))
        return color_chs, occ

    @staticmethod
    def _head_slider_label(owners, ch, head: int) -> str:
        """Beschriftung eines Pro-Kopf-Reglers — EINE Quelle fuer zwei Regeln.

        ★ FM-24: der Name ist der des Kanals, den der Regler WIRKLICH schreibt —
        ueber genau den Schluessel, den ``AttributeSlider._apply_value`` ->
        ``set_programmer_value(head=…)`` gleich schreibt
        (:func:`programmer_key_for_head`, zurueckgefuehrt ueber
        :func:`channel_occurrence_keys`). ``ch`` ist nur die VORLAGE aus
        ``_template_channels`` und kann aus einem anderen Kopf oder Geraet
        stammen (gemessen: MOVBAR4 Kopf 4 hiess „Kopf 1 Pan · K4"). Gefragt
        werden alle ``owners`` in ihrer Reihenfolge; der Rueckfall ist das
        ATTRIBUT (:func:`attr_label`), nie ein fremdes Geraet.

        ★ FM-14b: dahinter steht die Kurzform des Kopfnamens aus
        :func:`head_label_gemeinsam` — am Pixel-Kopf ``P3`` statt ``K4``, weil
        Kopf 0 die Grundfarbe ist. Das gilt aber nur, wo der Kopf-Index
        wirklich ein SEGMENT adressiert (:func:`attr_head_is_segment`): am
        Spiider ist ``raw#3`` der vierte Rohkanal („Grundfarbe Blau Fein"),
        nicht Pixel 3. Dort steht nur der Kanalname — und laesst der sich
        nicht fuer alle Besitzer gleich aufloesen, die Kopf-NUMMER (``K2``),
        nie ein Pixelname: unbekannt ist dann der Kanal, nicht der Index."""
        attr = getattr(ch, "attribute", "") or ""
        modell = gemeinsames_modell(owners)
        if not attr_head_is_segment(modell, attr):
            echt = head_channel_name(owners, attr, head)
            if echt:
                return echt
            return f"{attr_label(attr)} · {head_label_short('', head)}"
        name = None
        for fx in owners:
            chans = get_channels_for_patched(fx)
            key = programmer_key_for_head(chans, attr, head)
            eigen = {k: c for c, k in channel_occurrence_keys(chans)}.get(key)
            name = getattr(eigen, "name", None)
            if name:
                break
        return (f"{name or attr_label(attr)} · "
                f"{head_label_gemeinsam(owners, head, kurz=True)}")

    def _slider_head_buckets(self, fixtures, ch) -> list:
        """Auf welche Koepfe verteilt sich EIN Attribut-Regler? ``[(head, owners)]``.

        ★ FM-18. Die Werkzeugleiste verspricht bei aktiver Kopf-Auswahl „↳ Kopf
        gewaehlt — Regler folgen der Auswahl". Das galt bisher nur fuer die
        Farb- und Tilt-Bloecke, die ohnehin pro Kopf gebaut werden; der
        allgemeine Attribut-Regler (Dimmer, Strobe, Makro …) wurde geraeteweit
        gebaut und schrieb weiter auf den Basis-Schluessel. Seit FM-17 ist das
        ein sichtbarer Unterschied statt eines Gleichstands: bei einem geteilten
        Master-Dimmer IST der Basis-Schluessel der Master, nicht Kopf 1.

        ``[(None, alle)]`` = kein Geraet ist auf Koepfe eingeschraenkt, also
        genau der Bestandsfall (ein geraeteweiter Regler, byte-identisch).
        Sonst ein Eintrag je gewaehltem Kopf-Index mit den Geraeten, die diesen
        Kopf **fuer dieses Attribut wirklich haben** — ein ``attr#N`` ohne Kanal
        faellt im DMX-Pfad still auf den ``default_value`` zurueck (FM-9/A5).
        Geraete ohne Kopf-Einschraenkung behalten ihren geraeteweiten Regler,
        auch wenn danebenstehende Geraete einen Kopf gewaehlt haben.

        ★★ FM-27/28/29 — hier landen alle drei Befunde, weil hier aus einer
        Kopfzahl ein Regler wird:

        * **FM-27:** die Vorlage (``_template_channels``) ist die UNION aller
          Attribute der Auswahl, also steht ein ``speed``-Regler auch dann da,
          wenn ihn nur EIN Geraet hat. Wer den Kanal nicht hat, faellt jetzt aus
          dem Regler heraus — **auch aus dem geraeteweiten** (``frei``), nicht
          nur aus den Kopf-Eimern. Vorher antwortete die Zaehlung fuer ein
          fehlendes Attribut ``1``, also blieb jedes Geraet als „Kopf 1" drin
          und bekam einen Wert, der nirgends auf DMX ankommt.
        * **FM-28:** ein Attribut ohne Kopf-Achse (``raw``) wird gar nicht erst
          auf Koepfe verteilt — das Geraet geht in den geraeteweiten Eimer,
          selbst wenn eine Kopf-Zelle gewaehlt ist
          (:func:`attr_has_head_axis`).
        * **FM-29:** die Kopfzahl kommt aus :func:`attr_head_count_for_channels`
          und damit aus der Kopf-Karte statt aus der Vorkommens-Zahl — die
          Gruppen-Zelle ``1:4`` einer Hydrabeam 19ch erzeugt deshalb keinen
          fuenften Dimmer-Regler mehr."""
        attr = getattr(ch, "attribute", "") or ""
        pro_kopf_moeglich = attr_has_head_axis(attr)
        frei, per_head, hat_attr = [], {}, []
        for f in fixtures:
            have = self._attr_head_count(f, attr)
            if have < 1:
                continue              # FM-27: Geraet hat diesen Kanal gar nicht
            hat_attr.append(f)
            sel = self._heads_filter_for(f)
            if sel is None or not pro_kopf_moeglich:
                frei.append(f)
                continue
            for h in sorted(sel):
                if 0 <= h < have:
                    per_head.setdefault(h, []).append(f)
        out = []
        if frei:
            out.append((None, frei))
        for h in sorted(per_head):
            self._anchor_other_heads(per_head[h], ch, h)
            out.append((h, per_head[h]))
        if out:
            return out
        # Hat KEIN Geraet den gewaehlten Kopf fuer dieses Attribut (z. B. Farbe
        # auf einer Hydrabeam mit EINER gemeinsamen RGBW-Bank), bleibt der
        # geraeteweite Regler stehen — sonst verschwaende der Regler ganz und
        # das Attribut waere gar nicht mehr bedienbar. Besitzer sind dann die
        # Geraete, die den Kanal WIRKLICH haben; ist das keines, entsteht auch
        # kein Regler (er koennte ohnehin nichts ausgeben).
        return [(None, hat_attr)] if hat_attr else []

    #: FM-33 (b): ab so vielen unerkannten Kanaelen werden die Einzelregler
    #: eingeklappt — gemessen: 21 am Spiider 91ch, 40 im gewachsenen Bestand.
    RAW_OFFEN_BIS = 8

    def _raw_kanaele(self, fixture) -> list:
        try:
            return [c for c in self._kanaele(fixture)
                    if (getattr(c, "attribute", "") or "") == "raw"]
        except Exception:
            return []

    def _add_raw_regler(self, ilay, ch, owners, auswahl) -> None:
        """FM-33 — unerkannte Kanaele (``raw``), entschieden 2026-08-30.

        Vorher stand dort EIN geraeteweiter Regler, beschriftet nach einem
        einzigen Rohkanal (gemessen: „Grundfarbe Shutter") — und ein Zug daran
        setzte am Spiider 91ch alle 21 Rohkanaele (Shutter, Zoom Fein,
        Blumeneffekt …). Jetzt:

        (a) **Einzelregler nur bei genau EINEM gewaehlten Geraet**, je Rohkanal
            einer mit dem Kanalnamen. Der Schluessel ``raw#k`` ist
            POSITIONSbezogen — bei mehreren Geraeten traefe derselbe Index am
            Nachbargeraet einen anders benannten Kanal. Darum dort nur der
            Sammelregler.
        (b) **Ab mehr als 8 Rohkanaelen eingeklappt** (``CollapsibleSection``).
        (c) **Der Sammelregler bleibt**, ehrlich beschriftet als „Unerkannte
            Kanäle (N)", und schreibt auf ALLE Rohkanal-Schluessel — auch auf
            die einzeln gesetzten (``_RawSammelRegler``).

        Ein Geraet mit genau EINEM Rohkanal behaelt genau einen Regler, mit dem
        Kanalnamen beschriftet; ein Geraet ohne ``raw`` bekommt keinen (es
        gelangt gar nicht erst hierher)."""
        zahlen = {f.fid: len(self._raw_kanaele(f)) for f in owners}
        owners = [f for f in owners if zahlen.get(f.fid, 0) > 0]
        if not owners:
            return
        einzeln = len(auswahl) == 1 and len(owners) == 1
        if einzeln and zahlen[owners[0].fid] == 1:
            nur = self._raw_kanaele(owners[0])[0]
            ilay.addWidget(AttributeSlider(nur, owners, self._state, owner=self,
                                           display_name=nur.name))
            return
        werte = sorted(set(zahlen[f.fid] for f in owners))
        anzahl = (str(werte[0]) if len(werte) == 1
                  else f"je Gerät {werte[0]}–{werte[-1]}")
        ilay.addWidget(_RawSammelRegler(
            ch, owners, self._state, owner=self,
            display_name=f"Unerkannte Kanäle ({anzahl})"))
        if not einzeln:
            return
        fx = owners[0]
        kanaele = self._raw_kanaele(fx)
        block = QWidget()
        blay = QVBoxLayout(block)
        blay.setContentsMargins(0, 0, 0, 0)
        blay.setSpacing(4)
        for k, ck in enumerate(kanaele):
            regler = _RawKanalRegler(ck, [fx], self._state, owner=self,
                                     head=k, display_name=ck.name)
            if k == 0:
                regler._andere = list(enumerate(kanaele))[1:]
            blay.addWidget(regler)
        if len(kanaele) > self.RAW_OFFEN_BIS:
            from src.ui.widgets.collapsible_section import CollapsibleSection
            ilay.addWidget(CollapsibleSection(
                f"Einzelne Kanäle ({len(kanaele)})", block, collapsed=True,
                prefs_key="programmer_raw_einzeln"))
        else:
            ilay.addWidget(block)

    def _weitere_gleiche_kanaele(self, owners, ch) -> list:
        """FM-48: weitere Kanaele DESSELBEN Attributs an einem EINKOPF-Geraet —
        ``[(k, owners_k, kanal_k)]`` fuer k = 1, 2, …

        An einem Einkopf-Geraet sind zwei gleiche Attribute zwei verschiedene
        Funktionen: Varytec Hero Spot 90 „Gobo 1"/„Gobo 2" (festes + rotierendes
        Goborad), „Shows"/„Moving Programs". Die Vorlage ist aber EIN Kanal je
        Attribut (``_rebuild_attr_editor``), und ohne Kopf-Auswahl entsteht nur
        der geraeteweite Regler auf dem Basis-Schluessel — der zweite Kanal hatte
        gar keinen Regler. Gemessen: 1328 Einkopf-Modi der Bibliothek haben
        doppelte Attribute (615 macro, 545 speed, 349 color_wheel, 217
        gobo_rotation, 181 zoom, 150 gobo_wheel …).

        Adressiert wird ueber denselben Weg wie ein Kopf: ``head=k`` ->
        ``programmer_key_for_head`` -> ``attr#k``, das der DMX-Pfad dem k-ten
        Vorkommen zuordnet. Mehrkopf-Geraete (>= 2 Farbbaenke ODER >= 2
        Bewegungskoepfe) bleiben aussen vor — dort SIND die Vorkommen Koepfe und
        laufen ueber die Kopf-Auswahl. ``reset`` bekommt nie einen Regler."""
        attr = getattr(ch, "attribute", "") or ""
        if attr in ("reset", "", "raw"):
            return []
        eimer: dict[int, list] = {}
        vorlage: dict[int, object] = {}
        for f in owners:
            try:
                if self._head_row_count(f) >= 2:
                    continue
                gleiche = [c for c in self._kanaele(f)
                           if (getattr(c, "attribute", "") or "") == attr]
            except Exception:
                continue
            for k in range(1, len(gleiche)):
                eimer.setdefault(k, []).append(f)
                vorlage.setdefault(k, gleiche[k])
        return [(k, eimer[k], vorlage[k]) for k in sorted(eimer)]

    def _kanaele(self, fixture):
        """Kanal-Zugriff fuer die Geraete-Regeln — ueber das MODUL-Global.

        Absicht: ``get_channels_for_patched`` wird hier zur LAUFZEIT aus den
        Globals dieses Moduls geholt. So sieht der ausgelagerte Einstieg
        (:mod:`src.core.fixture_filter`) dieselbe Kanalquelle wie die View,
        auch wenn ein Test sie an diesem Modul ersetzt
        (``test_programmer_codex_audit``)."""
        return get_channels_for_patched(fixture)

    def _attr_head_count(self, fixture, attr: str) -> int:
        """Kopfzahl dieses Geraets fuer dieses Attribut — ``0`` = hat es nicht.

        Eine Zeile Kapselung, damit **jeder** Regler-Bauweg dieselbe Antwort
        bekommt: ``_slider_head_buckets`` fragte sie schon, die Schnellwahl und
        die Farb-Synchronregler taten es nicht (Gegenpruefung zu #663). Der
        ``except``-Rueckfall auf ``1`` ist Absicht: „nicht messbar" darf ein
        Geraet nicht aus dem Bestandspfad werfen.

        UI-53: die Rechnung selbst steht in
        :func:`src.core.fixture_filter.attr_head_count` — dieselbe Quelle, aus
        der auch der Geraete-Einstieg schoepft."""
        return attr_head_count(fixture, attr, self._kanaele)

    def _fixtures_fuer(self, nutzlast: Nutzlast, fixtures, ziel) -> list:
        """★★ UI-53 — DER EINE EINSTIEG: welche Geraete darf diese Reihe anfassen?

        Bis 2026-09-07 beantworteten VIER Fassungen diese Frage, und jede der
        sieben Schnellwahl-Reihen suchte sich ihre Fassung selbst aus. Gemessen
        stand dabei eine Reihe auf der falschen: der RESET-Knopf backt den
        Bereichs-Mittelwert der VORLAGE ein (``ResetActionButton``,
        ``_range_mid`` des Bereichs ``kind='reset'``) und schrieb ihn literal
        auf jedes Geraet mit einem ``reset``-Kanal. An einer ``CONTIMH``
        (reset 0–255 „Neustart") neben einem ``Inno Scan LED`` traf derselbe
        Wert 127 dort den Bereich „Disable blackout while Gobo Change";
        bibliotheksweit landen 82,2 % der 100128 Modus-Paare mit ``reset``-Kanal
        in einem FREMDEN Bereich.

        Der Parameter benennt darum die Art der **Nutzlast**, nicht die
        Filter-Technik (:class:`~src.core.fixture_filter.Nutzlast`) — die Frage
        „schreibe ich einen Literalwert aus einem Vorlagen-Bereich?" kann der
        Bauer einer Kachelreihe beantworten, „Range-Regel oder Kanal-Existenz?"
        konnte er nachweislich nicht. Ohne diese Antwort laesst sich keine
        Reihe mehr bauen: ``nutzlast`` ist positionell und hat keinen
        Vorgabewert."""
        return fixtures_fuer_nutzlast(nutzlast, fixtures, ziel, self._kanaele)

    def _anchor_other_heads(self, owners, ch, head: int) -> None:
        """Verankert die ANDEREN Koepfe, wenn dieser Kopf ueber den BASIS-Schluessel
        schreibt — sonst hielte die Kopf-Einschraenkung nicht.

        ★ FM-18, gemessen an der ``HYDRA4000 [56-Kanal]`` (Strobe je Kopf, kein
        gemeinsamer Master): „Kopf 1" adressiert dort ``shutter`` — den
        Basis-Schluessel — und der DMX-Flush spiegelt einen gesetzten Basis-Wert
        auf JEDEN Kopf-Kanal, der nichts Eigenes hat. Gemessen: Kopf 1 + Strobe
        traf **alle vier** Koepfe, Kopf 2 nur seinen eigenen. Ein Regler, der
        „· K1" heisst und vier Koepfe treibt, waere schlimmer als gar keiner.

        Die Spiegelung selbst ist ein bewusster Vertrag („ein nie separat
        gesetzter Kopf spiegelt Kopf 0", `test_multihead_sweep`) — sie wird
        deshalb nicht angefasst, sondern wie ueberall im Getrennt-Modus mit
        Verankerung beantwortet (`_seed_separate_head`, UI-06). Verankert wird
        der Wert, den der Kopf JETZT ausgibt: die Ausgabe bleibt im Moment des
        Verankerns byte-genau gleich.

        Nur noetig, wenn dieser Kopf wirklich auf dem Basis-Schluessel landet —
        bei einem geteilten Master (Hydrabeam 19ch) tut Kopf 1 das nicht, dort
        hat FM-17 die Verankerung schon im Schreibweg."""
        attr = getattr(ch, "attribute", "") or ""
        for f in owners:
            try:
                chans = get_channels_for_patched(f)
                if programmer_key_for_head(chans, attr, head) != attr:
                    continue          # eigener Kopf-Schluessel -> kein Leck
                n = int(attr_head_count_for_channels(f, chans, attr))
            except Exception:
                continue
            if n < 2:
                continue              # geteilter Kanal -> Spiegelung ist gewollt
            for other in range(n):
                if other == head:
                    continue
                self._seed_separate_head([f], ch, other)

    def _weiss_filter_for(self, fixture) -> set:
        """FM-41: welche Weiss-Segmente dieses Geraets sind gewaehlt (leer = keine)."""
        fn = getattr(self._state, "selected_weiss_for", None)
        try:
            return set(fn(getattr(fixture, "fid", None))) if callable(fn) else set()
        except Exception:
            return set()

    def _nur_weiss(self, fixture) -> bool:
        fn = getattr(self._state, "nur_weiss_gewaehlt", None)
        try:
            return bool(fn(getattr(fixture, "fid", None))) if callable(fn) else False
        except Exception:
            return False

    def _weiss_block(self, fixtures):
        """FM-41: ``WeissSegmentBlock`` fuer die gewaehlten Weiss-Segmente — oder
        ``None``, wenn keines gewaehlt ist."""
        segmente: dict[int, list] = {}
        dimmer: list = []
        for f in fixtures:
            for w in sorted(self._weiss_filter_for(f)):
                key = self._state.weiss_programmer_key(f.fid, w)
                if key:
                    segmente.setdefault(w, []).append((f.fid, key, w))
                    # Nur wenn das Geraet NICHT zusaetzlich normal gewaehlt ist —
                    # dann hat es seinen Dimmer-Regler schon oben.
                    dk = self._state.weiss_dimmer_key(f.fid, w)
                    if dk and self._nur_weiss(f) and (f.fid, dk) not in dimmer:
                        dimmer.append((f.fid, dk))
        if not segmente:
            return None
        return WeissSegmentBlock(segmente, self._state, dimmer)

    def _heads_filter_for(self, fixture) -> set | None:
        """FM-HEADLAYOUT Slice 5: Auf welche Koepfe ist dieses Geraet gerade
        eingeschraenkt? ``None`` = ganzes Geraet (alle Koepfe) = Bestandsverhalten.

        Quelle ist die ZELL-Auswahl im AppState (``selected_heads_for``); fehlt die
        API (Test-Fake/alter State), gilt „alle Koepfe"."""
        fn = getattr(self._state, "selected_heads_for", None)
        if not callable(fn):
            return None
        try:
            sel = fn(getattr(fixture, "fid", None))
        except Exception:
            return None
        # Leeres Set (Geraet gar nicht in der Auswahl) NICHT als „keine Koepfe"
        # deuten — sonst verschwaenden die Regler eines Geraets, das der Aufrufer
        # bewusst uebergeben hat. Nur ein echtes Kopf-Set schraenkt ein.
        return sel or None

    def _add_per_head_color_sliders(self, ilay, fixtures):
        """Ein Regler je Kopf. Jeder Pro-Kopf-Regler bekommt NUR die Fixtures,
        die diesen Kopf wirklich besitzen (kein "attr#N" auf Einzelkopf-
        Geraeten).

        Slice 5: Ist in der Geraeteliste NUR ein Kopf gewaehlt, erscheinen auch nur
        dessen Regler — „Kopf 2 anklicken und programmieren" ohne die anderen
        versehentlich mitzuziehen."""
        color_chs, _occ = self._color_template_channels(fixtures)
        for ch, h in color_chs:
            owners = [f for f in fixtures
                      if self._color_head_counts(f).get(ch.attribute, 0) > h
                      and ((sel := self._heads_filter_for(f)) is None or h in sel)]
            if not owners:
                continue
            if h > 0:
                self._seed_separate_head(owners, ch, h)
            ilay.addWidget(AttributeSlider(
                ch, owners, self._state, owner=self, head=h))

    def _add_sync_color_sliders(self, ilay, fixtures):
        """Ein Regler je Farbe (erstes Vorkommen), treibt alle Koepfe gemeinsam.

        ``sync_heads`` ist die Kopfzahl der Block-Vorlage; der Regler raeumt beim
        Schreiben etwaige "attr#N"-Abweichungen weg (AttributeSlider._apply_value)
        — so wird ein auf „als eine Lampe" gestelltes Geraet auch dann wieder
        einheitlich, wenn frueher pro Kopf programmiert wurde.

        ★★ FM-27, Gegenpruefung zu #663: die Farb-Vorlage ist die UNION der
        Auswahl, ``fixtures`` ging hier aber unveraendert an den Regler. Gemessen
        an ``SHARPY [16-Kanal]`` (kein ``color_r``) neben einem ``Robin Spiider
        [91-Kanal Pixel]``: der Regler „Grundfarbe Rot" zeigte beide Geraete an,
        bewegte am SHARPY aber **keinen einzigen Kanal** und legte den Wert nur
        ins Programmer-Dict. Jetzt bekommt jeder Farbregler nur die Geraete, die
        seine Farbe wirklich haben.

        UI-53: die Reihe schreibt einen ABSOLUTEN Wert auf EINEN Kanal — sie
        faehrt deshalb ueber denselben Einstieg wie die Schnellwahl-Reihen
        (:meth:`_fixtures_fuer`), obwohl sie keine Kachelreihe ist. Ein
        Einstieg, der nur ``_add_quick_select`` bedient, liesse genau die
        Aufrufer draussen, die spaeter falsch abbiegen."""
        color_chs, occ = self._color_template_channels(fixtures)
        for ch, h in color_chs:
            if h != 0:
                continue
            besitzer = self._fixtures_fuer(
                Nutzlast.ABSOLUTWERT_EIN_KANAL, fixtures, ch.attribute)
            if not besitzer:
                continue
            ilay.addWidget(AttributeSlider(
                ch, besitzer, self._state, owner=self,
                sync_heads=occ.get(ch.attribute, 1),
                display_name=self._color_label(ch)))

    def _seed_separate_head(self, owners, ch, head: int):
        """Getrennt-Modus: verankert den aktuell EFFEKTIVEN Wert eines Kopf>0
        (Wert von Kopf 0, sonst Kanal-Default) als eigenen "attr#head"-Schluessel,
        falls er noch keinen hat.

        Ohne das spiegelt ein noch nie separat gesetzter Kopf weiter Kopf 0 — in
        Anzeige (``_values_per_fixture``-Fallback) UND DMX-Ausgabe (``_flush_…``-
        Fallback). Folge: Bewegt man Kopf 0, zieht es die anderen Koepfe mit, bis
        man sie einmal selbst anfasst. Das Verankern macht jeden Kopf ab dem ersten
        Zug unabhaengig; die Ausgabe bleibt im Moment des Verankerns byte-genau
        gleich (gleicher Wert, nur jetzt explizit pro Kopf). ``owners`` sind bereits
        owner-gefiltert (nur Fixtures mit diesem Kopf) -> keine toten "attr#N"-
        Schluessel auf Einzelkopf-Geraeten. Rueckweg via _normalize_color_heads_to_sync.

        UI-06 (David-Entscheidung 2026-07-20, „wontfix bewusst"): das Seeding wird
        BEHALTEN. Codex' Vorschlag „nur Anzeige-Fallback, nicht persistieren"
        (PR #35) wurde VERWORFEN — das Tab-Bau-Seeding ist der einzige robuste Weg,
        dass Bewegen von Kopf 0 die anderen Koepfe NICHT mitzieht (deckt Slider,
        Color-Picker, Palette, VC ab). Ohne Seeding kehrt Davids urspruenglich
        gemeldeter Kopf-Unabhaengigkeits-Bug zurueck. Dass ein noch nie separat
        gesetzter Kopf dadurch einen (byte-gleichen) Default-Wert persistiert, ist
        der bewusst akzeptierte Trade-off fuer die Getrennt-Kopf-Unabhaengigkeit."""
        attr = ch.attribute
        # FM-52: Aufbau eines Reiters ist keine Bedienung (Ausgabe byte-gleich)
        # -> kein Schritt im Programmer-Verlauf.
        with _pv.ohne_verlauf(self._state):
            for f in owners:
                if self._state.get_programmer_value(f.fid, attr, head=head) is not None:
                    continue
                # FM-17: Saat ist der GERAETEWEITE Wert (head=None), nicht „Kopf 1".
                base = self._state.get_programmer_value(f.fid, attr, head=None)
                if base is None:
                    base = ch.default_value
                self._state.set_programmer_value(f.fid, attr, base, head=head)

    _COLOR_LABELS = {
        "color_r": "Rot", "color_g": "Grün", "color_b": "Blau",
        "color_w": "Weiß", "color_a": "Amber", "color_uv": "UV",
    }

    def _color_label(self, ch) -> str:
        """Head-agnostisches Farb-Label fuer den Synchron-Regler — aus dem Attribut
        abgeleitet (robust gegen Kanalnamen wie "Seg.1 Rot"), Fallback Kanalname."""
        return self._COLOR_LABELS.get(ch.attribute,
                                      self._strip_head_suffix(ch.name))

    @staticmethod
    def _strip_head_suffix(name: str) -> str:
        """ "Rot 1" -> "Rot" (haengende Kopf-Nummer entfernen; sonst unveraendert)."""
        parts = (name or "").rsplit(" ", 1)
        if len(parts) == 2 and parts[1].isdigit():
            return parts[0]
        return name

    def _add_quick_select(self, layout, group_name: str, fixtures):
        """Fuegt die capability-basierten Schnellwahl-Kacheln zum Tab hinzu."""
        touch = self._is_touch()
        try:
            if group_name == "Intensity":
                sh = self._template_channel_in(("shutter", "strobe"))
                if sh is not None:
                    # Nutzlast (i): die Kachel traegt den Mittelwert eines
                    # VORLAGEN-Bereichs (UI-07) — sonst landet er in einem
                    # inkompatiblen Shutter-Kanal.
                    sh_fixtures = self._fixtures_fuer(
                        Nutzlast.LITERAL_AUS_VORLAGEN_BEREICH, fixtures, sh)
                    if sh_fixtures:
                        from src.ui.widgets.preset_tile import ShutterQuickBar
                        layout.addWidget(QLabel("Shutter / Strobe:"))
                        layout.addWidget(ShutterQuickBar(sh, sh_fixtures, self._state, touch=touch))
            elif group_name == "Color":
                attrs_present = {c.attribute for c in getattr(self, "_template_channels", [])}
                cw = self._template_channel_in(("color_wheel",))
                # FM-34, dieselbe Filterung wie in #663: die Vorlage ist die
                # UNION der Auswahl — ``color_r`` und ``color_wheel`` stehen
                # hier also auch dann, wenn sie je nur EIN Geraet hat. Die
                # beiden Kachelfamilien schreiben verschiedene Kanaele und
                # bekommen deshalb getrennte Listen; wer den Kanal nicht hat,
                # gehoert an keine von beiden (sonst Wert im Dict, nichts auf
                # DMX — stille Klasse FM-9/A5).
                #
                # ★ Die beiden Familien tragen VERSCHIEDENE Nutzlasten:
                # (iii) die RGB-Kacheln schreiben absolute Farbwerte auf eine
                # KANALMENGE (0..255 sind an jedem RGB-Geraet dasselbe) — wer
                # mindestens einen der Kanaele hat, gehoert dazu. (i) die
                # Farbrad-Kacheln tragen den Mittelwert eines VORLAGEN-Bereichs
                # wie Shutter und Gobo; ein Farbrad mit anderem Slot-Layout
                # bekaeme denselben Literal-Wert und zeigte eine ANDERE Farbe.
                rgb_fixtures = self._fixtures_fuer(
                    Nutzlast.ABSOLUTWERTE_KANALMENGE, fixtures,
                    ("color_r", "color_g", "color_b", "color_w"))
                cw_fixtures = (self._fixtures_fuer(
                    Nutzlast.LITERAL_AUS_VORLAGEN_BEREICH, fixtures, cw)
                    if cw is not None else [])
                if rgb_fixtures or cw_fixtures:
                    from src.ui.widgets.preset_tile import ColorQuickBar
                    layout.addWidget(QLabel("Schnellwahl:"))
                    layout.addWidget(ColorQuickBar(
                        rgb_fixtures, self._state, attrs_present,
                        cw if cw_fixtures else None, touch=touch,
                        wheel_fixtures=cw_fixtures))
            elif group_name == "Gobo":
                gw = self._template_channel_in(("gobo_wheel",))
                if gw is not None:
                    # Nutzlast (i): die Kachel traegt einen Gobo-Slot der
                    # VORLAGE als Literalwert (UI-07).
                    gw_fixtures = self._fixtures_fuer(
                        Nutzlast.LITERAL_AUS_VORLAGEN_BEREICH, fixtures, gw)
                    if gw_fixtures:
                        from src.ui.widgets.preset_tile import GoboQuickBar
                        layout.addWidget(QLabel("Gobo-Auswahl:"))
                        layout.addWidget(GoboQuickBar(gw, gw_fixtures, self._state, touch=touch))
            elif group_name == "Position":
                spider = self._selection_is_spider(fixtures)
                # Pan/Tilt-Invert/Swap ist nur fuer echte Pan/Tilt-Moving-Heads
                # sinnvoll — beim Spider (kein Pan) blendet es aus.
                if not spider and self._template_channel_in(("pan", "tilt")) is not None:
                    bar = self._build_orientation_bar(fixtures)
                    if bar is not None:
                        layout.addWidget(bar)
                sp = self._template_channel_in(("speed",))
                if sp is not None:
                    # FM-27, Gegenpruefung zu #663: die Vorlage ist die UNION der
                    # Auswahl — ``speed`` steht hier also auch dann, wenn ihn nur
                    # EIN Geraet hat. Wer den Kanal nicht hat, gehoert nicht an
                    # diesen Regler (sonst Wert im Dict, nichts auf DMX).
                    sp_fixtures = self._fixtures_fuer(
                        Nutzlast.ABSOLUTWERT_EIN_KANAL, fixtures, "speed")
                    if sp_fixtures:
                        layout.addWidget(QLabel("Bewegungs-Speed:" if spider
                                                else "Pan/Tilt-Speed:"))
                        layout.addWidget(AttributeSlider(sp, sp_fixtures,
                                                         self._state, owner=self))
            elif group_name == "Weitere":
                rs = self._template_channel_in(("reset",))
                if rs is not None:
                    # ★★ UI-53, Nutzlast (i): der ``ResetActionButton`` backt
                    # den Mittelwert des VORLAGEN-Bereichs ``kind='reset'``
                    # ein und schreibt ihn literal auf alle Geraete — genau
                    # das Muster, fuer das UI-07 die Range-Regel gebaut hat.
                    # Gefiltert wurde hier bis 2026-09-07 nur nach
                    # Kanal-Existenz (FM-34); gemessen bekam ein
                    # ``Inno Scan LED`` neben einer ``CONTIMH`` den Wert 127
                    # auf seinen Reset-Kanal, wo er „Disable blackout while
                    # Gobo Change" bedeutet. Die Range-Regel ist strikt
                    # staerker als die Kanal-Existenz und deckt FM-34 mit ab.
                    rs_fixtures = self._fixtures_fuer(
                        Nutzlast.LITERAL_AUS_VORLAGEN_BEREICH, fixtures, rs)
                    if rs_fixtures:
                        from src.ui.widgets.preset_tile import ResetActionButton
                        layout.addWidget(QLabel("Reset / Rekalibrierung:"))
                        # ★★ UI-53: die Regel darf die Auswahl verkleinern —
                        # aber nicht STUMM. Der Bestaetigungsdialog versprach
                        # „die AUSGEWAEHLTEN Moving Heads"; wer acht Mover
                        # waehlt und vier fahren nicht, kann das waehrend einer
                        # Show nicht von einem haengenden Geraet unterscheiden.
                        #
                        # Gezaehlt wird ueber `hat_kanal` und NICHT ueber einen
                        # zweiten `_fixtures_fuer`-Aufruf: das hier ist keine
                        # zweite Nutzlast, sondern eine reine Auskunft. Ein
                        # zweiter Aufruf haette die Zuordnung Reihe -> Nutzlast
                        # verwaschen, die der AST-Test festhaelt.
                        mit_kanal = sum(1 for f in fixtures
                                        if hat_kanal(f, "reset"))
                        layout.addWidget(ResetActionButton(
                            rs, rs_fixtures, self._state,
                            uebergangen=max(0, mit_kanal - len(rs_fixtures))))
                # FM-48: Programm-/Makrokanaele als Kacheln aus ihren benannten
                # Bereichen (vorher nur ein nackter Regler). Nutzlast (i): ein
                # Literalwert aus dem VORLAGEN-Bereich -> nur Geraete mit
                # passenden Bereichen (UI-53).
                for _attr in ("macro", "gobo_fx", "effect", "animation"):
                    mk = self._template_channel_in((_attr,))
                    if mk is None or len(getattr(mk, "ranges", None) or []) < 2:
                        continue
                    mk_fixtures = self._fixtures_fuer(
                        Nutzlast.LITERAL_AUS_VORLAGEN_BEREICH, fixtures, mk)
                    if mk_fixtures:
                        from src.ui.widgets.preset_tile import ProgrammQuickBar
                        layout.addWidget(ProgrammQuickBar(mk, mk_fixtures, self._state,
                                                          touch=touch))
        except Exception as e:
            print(f"[programmer_view] quick-select error: {e}")

    _range_signature = staticmethod(range_signature)
    """Stabile Signatur des Range-Layouts eines Kanals — UI-53: die Rechnung
    steht in :func:`src.core.fixture_filter.range_signature`."""

    def _range_compatible_fixtures(self, template_channel, fixtures):
        """UI-07 als benannter Name — durchgereicht an den EINEN Einstieg.

        ★ Regel „gibt es einen ZWEITEN WEG?": diese Methode IST ein zweiter
        Name fuer dieselbe Frage, aber kein zweiter Weg zu einer anderen
        Antwort — sie rechnet nichts selbst, sondern ruft
        :meth:`_fixtures_fuer` mit der Nutzlast (i). Ein Test nagelt fest, dass
        beide Namen dieselbe Liste liefern."""
        return self._fixtures_fuer(Nutzlast.LITERAL_AUS_VORLAGEN_BEREICH,
                                   fixtures, template_channel)

    def _build_orientation_bar(self, fixtures):
        """Invert/Swap-Toggles fuer Pan/Tilt (M3.3). Schreibt die Flags pro
        Fixture via update_fixture (persistiert + im Renderer wirksam)."""
        if not fixtures:
            return None
        # UI-08: nur Pan/Tilt-faehige Fixtures beruecksichtigen. Statische Geraete
        # (PAR/Wash ohne Pan/Tilt) in einer gemischten Auswahl verfaelschen sonst
        # den Tri-State (ihr Spalten-Default invert_*=False mischt sich in die
        # Mehrheit der Mover) UND bekaemen beim Klick bedeutungslose Orientierungs-
        # Flags persistiert.
        #
        # ★ UI-53: das war die VIERTE Fassung derselben Frage — hier inline
        # ausgeschrieben. Nutzlast (iii): die Leiste schreibt absolute Flags,
        # die fuer eine KANALMENGE gelten (Pan ODER Tilt).
        #
        # ⚠️ ZAHLEN MIT IHRER GRUNDGESAMTHEIT: gemessen ueber die 5125 Modi der
        # Bibliothek DIESES Rechners antwortet der gemeinsame Einstieg 1608 mal
        # „ja", genau wie die alte Inline-Fassung — 0 Abweichungen; 101 dieser
        # Modi haben Tilt ohne Pan. Davon sind aber nur **97 Modi**
        # `source='builtin'`, die uebrigen 5028 stammen aus einer lokal
        # importierten QLC+-Bibliothek. Die Zahl gilt also fuer diesen Rechner,
        # nicht fuer den mitgelieferten Bestand (im Builtin-Anteil allein: 21
        # mal „ja", 1 Modus mit Tilt ohne Pan).
        #
        # ★ Das ist die Fallenklasse QA-61: eine Messung an der LOKALEN
        # Bibliothek als Aussage ueber die AUSGELIEFERTE auszugeben. Die
        # Aussage des Vergleichs — alte und neue Fassung antworten gleich —
        # traegt trotzdem, denn sie ist ein Vergleich, kein Absolutwert.
        # nirgends ein Geraet weg.
        fixtures = self._fixtures_fuer(Nutzlast.ABSOLUTWERTE_KANALMENGE,
                                       fixtures, ("pan", "tilt"))
        if not fixtures:
            return None
        from PySide6.QtWidgets import QCheckBox, QGroupBox
        from PySide6.QtCore import Qt
        box = QGroupBox("Ausrichtung (pro Fixture)")
        row = QHBoxLayout(box)
        for label, attr in (("Pan invertieren", "invert_pan"),
                            ("Tilt invertieren", "invert_tilt"),
                            ("Pan/Tilt tauschen", "swap_pan_tilt")):
            cb = QCheckBox(label)
            vals = [bool(getattr(f, attr, False)) for f in fixtures]
            if all(vals):
                cb.setChecked(True)
            elif not any(vals):
                cb.setChecked(False)
            else:
                # Divergente Flags ueber die Auswahl -> Tri-State sichtbar machen,
                # statt nur fixtures[0] zu zeigen und beim ersten Klick blind alle
                # gleichzusetzen. clicked() feuert nur bei echtem Nutzer-Klick und
                # liefert den (binaeren) Zielzustand, der dann einheitlich auf ALLE
                # geschrieben wird; danach Tri-State aus (verhaelt sich binaer).
                cb.setTristate(True)
                cb.setCheckState(Qt.CheckState.PartiallyChecked)
            cb._orient_attr = attr
            cb._orient_fixtures = fixtures
            cb.clicked.connect(self._on_orientation_clicked)
            row.addWidget(cb)
        row.addStretch(1)
        return box

    def _on_orientation_clicked(self, checked: bool):
        """Bound-Slot statt Lambda (STAB-10): Attribut/Fixtures hängen am Sender."""
        cb = self.sender()
        if cb is None:
            return
        cb.setTristate(False)
        self._set_orientation(cb._orient_attr, checked, cb._orient_fixtures)

    def _set_orientation(self, attr: str, value: bool, fixtures):
        for f in fixtures:
            try:
                self._state.update_fixture(f.fid, undoable=True, **{attr: bool(value)})
            except Exception as e:
                print(f"[programmer_view] orientation set error: {e}")

    def _toggle_embedded_color(self, tab: QWidget, on: bool):
        """Color Picker als schwebendes Popup-Fenster zeigen/schließen.

        Früher wurde der Picker unten in den Color-Tab eingebettet — dort war er
        oft abgeschnitten/nicht ganz sichtbar. Jetzt ein eigenes, NICHT-modales
        Fenster (Programmer bleibt bedienbar, Fenster frei verschiebbar)."""
        win = getattr(tab, "_cp_window", None)
        if on:
            if win is None:
                try:
                    from src.ui.widgets.color_picker import ColorPicker
                    win = _ToolDialog("Color Picker", self)
                    win.setModal(False)
                    win.set_content(ColorPicker())
                    win._cp_tab = tab
                    win.finished.connect(self._on_color_window_finished)
                    tab._cp_window = win
                except Exception as e:
                    print(f"[programmer_view] color picker window error: {e}")
                    return
            win.show()
            win.raise_()
            win.activateWindow()
        elif win is not None:
            win.close()

    def _on_cp_button_toggled(self, on: bool):
        """Bound-Slot statt Lambda (STAB-10): der Color-Tab hängt am Button."""
        btn = self.sender()
        if btn is not None:
            self._toggle_embedded_color(btn._cp_tab, on)

    def _on_color_window_finished(self, _result):
        """Bound-Slot statt Lambda (STAB-10): der Color-Tab hängt am Fenster."""
        win = self.sender()
        if win is not None:
            self._on_color_window_closed(win._cp_tab)

    def _on_color_window_closed(self, tab: QWidget):
        """Color-Picker-Fenster wurde geschlossen (X/„Schliessen") → Toggle lösen."""
        btn = getattr(tab, "_cp_button", None)
        if btn is not None:
            btn.blockSignals(True)
            btn.setChecked(False)
            btn.blockSignals(False)
        win = getattr(tab, "_cp_window", None)
        if win is not None:
            win.deleteLater()
            tab._cp_window = None

    

    # ── Toolbar Actions ──────────────────────────────────────────────────────

    def _nur_weiss_ziel(self, fid) -> bool:
        """FM-51: ist ``fid`` laut AppState NUR ueber Weiss-Segmente gewaehlt?
        Die Editor-Liste ``_editor_fids`` fuehrt solche Geraete mit (sie kommt
        aus den Zellen) — die Toolbar-Aktionen duerfen sie aber nicht als GANZES
        Geraet behandeln, sonst faehrt z. B. Highlight alle 48 RGB-Zonen."""
        fn = getattr(self._state, "nur_weiss_gewaehlt", None)
        try:
            return bool(fn(fid)) if callable(fn) else False
        except Exception:
            return False

    def _weiss_segmente(self, fid) -> list:
        """FM-51: die gewaehlten Weiss-Segmente von ``fid`` in fester Reihenfolge."""
        try:
            return sorted(self._state.selected_weiss_for(fid))
        except Exception:
            return []

    def _aktions_ziele(self) -> list:
        """FM-51 Scheibe B: Ziele einer Toolbar-Aktion aus dem AppState — in
        Auswahl-Reihenfolge ``(fid, nur_weiss)``. Ganze Geraete und Kopf-Geraete
        (``auswahl_ziel_fids``) wirken als Geraet, NUR ueber Weiss gewaehlte
        (``nur_weiss_gewaehlt``) nur auf ihre Segmente. Die Editor-Liste
        ``_editor_fids`` ist KEIN Aktionsziel."""
        st = self._state
        try:
            ganz = set(st.auswahl_ziel_fids())
            reihe = list(st.auswahl_referenzierte_fids())
        except Exception:
            ganz = set(st.get_selected_fids())
            reihe = list(ganz)
        out = []
        for fid in reihe:
            if fid in ganz:
                out.append((fid, False))
            elif self._nur_weiss_ziel(fid):
                out.append((fid, True))
        return out

    def _highlight(self):
        """Setzt selektierte Fixtures auf: Intensity 255, Pan/Tilt center, weiss.

        FM-51: ein Geraet, das NUR ueber Weiss-Segmente gewaehlt ist, bekommt
        wie beim Command-Line-Highlight nur SEINE Segmente (``weiss_setzen``)
        plus den geteilten Master-Dimmer — nicht den ganzen Balken."""
        if not self._aktions_ziele():
            return
        with _pv.schritt(self._state, "Hervorheben"):   # FM-52: EIN Schritt
            self._highlight_werte()

    def _highlight_werte(self):
        st = self._state
        for fid, nur_weiss in self._aktions_ziele():
            if nur_weiss:
                for seg in self._weiss_segmente(fid):
                    if not st.weiss_setzen(fid, seg, 255):
                        continue
                    # Geteilter Master-Dimmer: ohne ihn bliebe das Segment
                    # dunkel (Farbe macht nicht von selbst hell).
                    # FM-46: ueber weiss_dimmer_setzen — verankert die
                    # uebrigen Dimmer, wenn dieser der Basis-Schluessel ist.
                    st.weiss_dimmer_setzen(fid, seg, 255)
                continue
            self._state.set_programmer_value(fid, "intensity", 255)
            self._state.set_programmer_value(fid, "pan", 127)
            self._state.set_programmer_value(fid, "tilt", 127)
            self._state.set_programmer_value(fid, "color_r", 255)
            self._state.set_programmer_value(fid, "color_g", 255)
            self._state.set_programmer_value(fid, "color_b", 255)

    def _lowlight(self):
        """Dimmt nicht-selektierte Fixtures auf ca 30 % (intensity 76).

        FM-51: ausgenommen ist JEDES Geraet, auf das die Auswahl verweist — auch
        eines, das nur ueber Weiss-Segmente gewaehlt ist."""
        all_fids = [f.fid for f in self._state.get_patched_fixtures()]
        try:
            sel = set(self._state.auswahl_referenzierte_fids())
        except Exception:
            sel = set(self._state.get_selected_fids())
        with _pv.schritt(self._state, "Abdunkeln"):     # FM-52: EIN Schritt
            for fid in all_fids:
                if fid in sel:
                    continue
                self._state.set_programmer_value(fid, "intensity", 76)

    @staticmethod
    def _clear_button_labels(anzahl: int, segmente: int = 0) -> tuple[str, str]:
        """Beschriftung + Hilfetext des „Löschen"-Knopfs zu einer Auswahlgroesse.

        BUG-CLEAR (David 2026-08-01: „Programmer leeren hat manchmal nicht alles
        geleert"): der Knopf hatte immer schon ZWEI Reichweiten — mit Auswahl
        leert er nur diese, ohne Auswahl alles. Sein Hilfetext versprach aber
        „alle hier manuell gesetzten Werte", und im Programmer ist fast immer
        etwas ausgewaehlt, weil man die Auswahl zum Einstellen braucht. Das
        „manchmal" WAR die Auswahl. Reine Funktion, damit die Zuordnung ohne
        gebaute View pruefbar ist.

        FM-51 Scheibe B: ``segmente`` = gewaehlte Weiss-Segmente von Geraeten,
        die NUR ueber Weiss gewaehlt sind. Die leert der Knopf einzeln — er
        heisst dann nie „Alles löschen" und spricht nicht von ganzen Geraeten.
        """
        if segmente:
            seg_txt = f"{segmente} Segment" + ("e" if segmente != 1 else "")
            if anzahl:
                text = f"Auswahl löschen ({anzahl} + {seg_txt})"
            elif segmente == 1:
                text = "Auswahl löschen (1 Segment)"
            else:
                text = f"Segmente löschen ({segmente})"
            if anzahl == 1:
                geraete = "die Programmer-Werte des ausgewählten Geräts und "
            elif anzahl:
                geraete = (f"die Programmer-Werte der {anzahl} ausgewählten "
                           f"Geräte und ")
            else:
                geraete = ""
            segs = ("das gewählte Weiß-Segment" if segmente == 1
                    else f"die {segmente} gewählten Weiß-Segmente")
            return (text,
                    f"Leert {geraete}{segs}. Am Gerät der Segmente "
                    f"bleiben die übrigen Weiß-Segmente, die Farbzonen (RGB) "
                    f"und der gemeinsame Master-Dimmer stehen, ebenso alle "
                    f"anderen Geräte. Ohne Auswahl leert derselbe Knopf den GANZEN "
                    f"Programmer. Gespeicherte Funktionen, Cues und Snapshots "
                    f"bleiben unberührt.")
        if anzahl:
            return (f"Auswahl löschen ({anzahl})",
                    f"Leert die Programmer-Werte der {anzahl} ausgewählten "
                    f"Geräte — die übrigen bleiben scharf. Ohne Auswahl leert "
                    f"derselbe Knopf den GANZEN Programmer. Gespeicherte "
                    f"Funktionen, Cues und Snapshots bleiben unberührt.")
        return ("Alles löschen", _PROGRAMMER_HELP["Löschen"])

    def _sync_clear_button(self):
        """Haelt Beschriftung/Hilfetext des „Löschen"-Knopfs an der Auswahl.

        Wird aus ``_rebuild_attr_editor`` gerufen — dem gemeinsamen Punkt beider
        Auswahlwege (eigene Liste UND externes SELECTION_CHANGED).
        """
        btn = getattr(self, "_btn_clear", None)
        if btn is None:
            return
        try:
            anzahl, segmente = self._state.auswahl_umfang()
        except Exception:
            anzahl, segmente = len(self._state.get_selected_fids()), 0
        text, hilfe = self._clear_button_labels(anzahl, segmente)
        try:
            btn.setText(text)
            btn.setToolTip(hilfe)
            btn.setWhatsThis(hilfe)
        except RuntimeError:
            self._btn_clear = None      # Widget schon abgebaut (Teardown)

    def _clear_programmer(self):
        """Leert die Auswahl — oder alles, wenn nichts gewaehlt ist.

        Die Reichweite steht seit BUG-CLEAR auf dem Knopf (``_sync_clear_button``).
        Ist ein Geraet NUR ueber Weiss-Segmente gewaehlt, werden genau diese
        Segmente geleert (FM-51 Scheibe B, ``AppState.auswahl_leeren``).
        Ist ein KOPF gewaehlt, wird trotzdem das ganze Geraet geleert: die
        Kopf-Zeile ist eine Verfeinerung der Geraeteauswahl, und beim Aufraeumen
        ist „mehr" die sichere Richtung — ein halb geleertes Geraet waere genau
        die Sorte Rest, um die es in diesem Item geht.
        """
        # FM-51 Scheibe B: die Reichweite entscheidet der AppState
        # (``auswahl_leeren``) — ganzer Programmer NUR bei wirklich leerer
        # Auswahl, nur-Weiss-Geraete segmentgenau (mit Verankerung gegen die
        # color_w-Spiegelung). FM-52: EIN Schritt (auswahl_leeren klammert).
        self._state.auswahl_leeren()
        # Der Neuaufbau verankert Koepfe (Seeding) — kein eigener Schritt.
        with _pv.ohne_verlauf(self._state):
            self._rebuild_attr_editor()

    def _copy_to_clipboard(self):
        """Kopiert die Programmer-Werte der Auswahl.

        FM-51: von einem NUR ueber Weiss-Segmente gewaehlten Geraet nur die
        Schluessel der gewaehlten Segmente — nicht RGB und die uebrigen
        Segmente des ganzen Balkens."""
        clip = {}
        for fid, nur_weiss in self._aktions_ziele():
            prog = self._state.programmer.get(fid, {})
            if nur_weiss:
                keys = [self._state.weiss_programmer_key(fid, seg)
                        for seg in self._weiss_segmente(fid)]
                prog = {k: prog[k] for k in keys if k and k in prog}
            clip[fid] = prog
        self._clipboard = copy.deepcopy(clip)

    @staticmethod
    def _weiss_werte(src: dict) -> list:
        """FM-51: die Weiss-Werte eines Clip-Eintrags in Segment-Reihenfolge
        (``color_w``, ``color_w#1``, ...)."""
        def nr(attr):
            _, _, n = attr.partition("#")
            return int(n) if n.isdigit() else 0
        keys = [a for a in src if a.split("#", 1)[0] == "color_w"]
        return [src[a] for a in sorted(keys, key=nr)]

    def _paste_weiss(self, fid, src: dict):
        """FM-51: Clip-Eintrag auf ein NUR ueber Weiss gewaehltes Geraet —
        eingefuegt werden nur Weiss-Werte, und zwar auf die gewaehlten Segmente
        (``weiss_setzen``); alle uebrigen Attribute werden verworfen."""
        werte = self._weiss_werte(src)
        if not werte:
            return
        for i, seg in enumerate(self._weiss_segmente(fid)):
            key = self._state.weiss_programmer_key(fid, seg)
            # Gleicher Segment-Schluessel im Clip (Balken -> Balken) gewinnt,
            # sonst reihum ueber die Weiss-Werte der Quelle.
            val = src[key] if key and key in src else werte[i % len(werte)]
            try:
                self._state.weiss_setzen(fid, seg, int(val))
            except (TypeError, ValueError):
                continue

    def _paste_from_clipboard(self):
        ziele = self._aktions_ziele()
        if not self._clipboard or not ziele:
            return
        clip_list = list(self._clipboard.values())
        if not clip_list:
            return
        # Round-robin: clip Value n -> selected fixture n (mod len)
        with _pv.schritt(self._state, "Einfügen"):      # FM-52: EIN Schritt
            for i, (fid, nur_weiss) in enumerate(ziele):
                src = clip_list[i % len(clip_list)]
                if nur_weiss:
                    self._paste_weiss(fid, src)
                    continue
                for attr, val in src.items():
                    self._state.set_programmer_value(fid, attr, val)

    # FM-52: „Rückgängig"/„Wiederholen" wirken NUR auf den eigenen
    # Programmer-Verlauf (AppState.programmer_verlauf). Bis FM-52 riefen sie den
    # globalen Undo-Stapel — in dem landen Programmer-Werte nie, also nahm der
    # Knopf still die letzte Patch-/Geraete-Aenderung zurueck. Strg+Z im
    # Hauptfenster bleibt fuer Patch/Geraete; bewusst KEIN zweites Strg+Z hier
    # (zwei gleiche Kuerzel im Fenster = mehrdeutig, Qt loest dann keins aus).

    def _undo(self):
        try:
            label = self._state.programmer_rueckgaengig()
        except Exception as e:
            print(f"[programmer_view] undo error: {e}")
            return
        if label is not None:
            self._nach_verlauf_schritt()

    def _redo(self):
        try:
            label = self._state.programmer_wiederholen()
        except Exception as e:
            print(f"[programmer_view] redo error: {e}")
            return
        if label is not None:
            self._nach_verlauf_schritt()

    def _nach_verlauf_schritt(self):
        """Nach Rueckgaengig/Wiederholen die Oberflaeche nachziehen: der
        Neuaufbau erfasst auch den Weiss-Block (den der Regler-Sync nicht laedt);
        sein Seeding darf keinen neuen Schritt erzeugen."""
        with _pv.ohne_verlauf(self._state):
            self._rebuild_attr_editor()
        self._sync_verlauf_buttons()

    def _sync_verlauf_buttons(self):
        """FM-52: Knoepfe nur aktiv, wenn es etwas zurueckzunehmen bzw.
        wiederherzustellen gibt; der Tooltip nennt den Schritt."""
        v = _pv.verlauf_von(self._state)
        for attr, kann, label, praefix in (
                ("_btn_undo", "kann_rueckgaengig", "label_rueckgaengig", "Rückgängig"),
                ("_btn_redo", "kann_wiederholen", "label_wiederholen", "Wiederholen")):
            btn = getattr(self, attr, None)
            if btn is None:
                continue
            try:
                if v is None:
                    btn.setEnabled(False)
                    btn.setToolTip(_PROGRAMMER_HELP[praefix])
                    continue
                aktiv = getattr(v, kann)()
                btn.setEnabled(aktiv)
                text = getattr(v, label)() if aktiv else None
                btn.setToolTip(f"{praefix}: {text}" if text
                               else _PROGRAMMER_HELP[praefix])
            except RuntimeError:
                setattr(self, attr, None)   # Widget schon abgebaut (Teardown)

    # ── Tools (Dialoge) ──────────────────────────────────────────────────────

    def _open_color_tool(self):
        try:
            from src.ui.widgets.color_picker import ColorPicker
            dlg = _ToolDialog("Color Tool", self)
            cp = ColorPicker()
            dlg.set_content(cp)
            dialog_hilfe.ausfuehren(dlg)
        except Exception as e:
            QMessageBox.warning(self, "Color Tool", str(e))

    def _open_position_tool(self):
        try:
            from src.ui.widgets.position_tool import PositionTool
            dlg = _ToolDialog("Position Tool", self)
            pt = PositionTool()
            pt.aus_programmer_laden()   # UI-146: echte Werte statt 127/127
            dlg.set_content(pt)
            dialog_hilfe.ausfuehren(dlg)
        except Exception as e:
            QMessageBox.warning(self, "Position Tool", str(e))

    def _feed_fan_targets(self, ft):
        """FM-HEADLAYOUT A2: Ziele ins Fächer-Werkzeug geben.

        Mit KOPF-Auswahl fächert es über die Köpfe (die 4 Köpfe einer PAR-Bar
        bekommen einen Verlauf, statt alle denselben Wert) — sonst wie bisher über
        ganze Geräte. Eine Zell-Liste, die nur ganze Geräte enthält, ist dabei
        gleichwertig zur fid-Liste; der Umweg schadet also nie."""
        # FM-51 Scheibe B: Ziele aus dem AppState, nicht aus View-Listen.
        try:
            cells = list(self._state.get_selected_cells())
        except Exception:
            cells = None
        if cells and hasattr(ft, "set_cells"):
            ft.set_cells(cells)
        else:
            ft.set_selection(self._state.auswahl_ziel_fids())

    def _open_fan_tool(self):
        try:
            from src.ui.widgets.fan_tool import FanTool
            dlg = _ToolDialog("Fan Tool", self)
            ft = FanTool()
            self._feed_fan_targets(ft)
            dlg.set_content(ft)
            dialog_hilfe.ausfuehren(dlg)
        except Exception as e:
            QMessageBox.warning(self, "Fan Tool", str(e))

    def _open_fan_tool_for_group(self, group_name: str):
        try:
            from src.ui.widgets.fan_tool import FanTool, FAN_ATTRIBUTES
            dlg = _ToolDialog(f"Fan Tool - {group_name}", self)
            ft = FanTool()
            self._feed_fan_targets(ft)
            # Default attribute fuer die Gruppe
            default_attr = {
                "Intensity": "intensity",
                "Color":     "color_r",
                "Position":  "pan",
                "Beam":      "zoom",
                "Gobo":      "gobo",
                "Effect":    "macro",
            }.get(group_name, "intensity")
            for i in range(ft._combo_attr.count()):
                if ft._combo_attr.itemData(i) == default_attr:
                    ft._combo_attr.setCurrentIndex(i)
                    break
            dlg.set_content(ft)
            dialog_hilfe.ausfuehren(dlg)
        except Exception as e:
            QMessageBox.warning(self, "Fan Tool", str(e))

    # ── Legacy State Events ──────────────────────────────────────────────────

    def _on_state_change(self, event: str, _data):
        # STAB-07: patch_changed wird zentral ueber den Sync-Pfad behandelt
        # (_sync_refresh, SyncEvent.PATCH_CHANGED in __init__). Hier NICHT
        # zusaetzlich refreshen — sonst laufen Fixture-Liste + Attr-Editor pro
        # Patch-Aenderung DOPPELT (Legacy-Callback UND Sync-Emit feuern beide aus
        # app_state._emit_impl), was die re-entrante Refresh-Kaskade verdoppelt.
        if event == "programmer_changed":
            if hasattr(self, "_color_preview"):
                self._color_preview.update_colors()
        elif event == "programmer_verlauf_changed":
            self._sync_verlauf_buttons()


class _ToolDialog(QDialog):
    """Schmaler modaler Wrapper fuer Tool-Widgets."""
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(640, 520)
        self._layout = QVBoxLayout(self)

    def set_content(self, widget: QWidget):
        self._layout.addWidget(widget)
        btn = QPushButton("Schließen")
        btn.clicked.connect(self.accept)
        self._layout.addWidget(btn)


# ─────────────────────────────────────────────────────────────────────────────
# Slider + Color Preview (Reused)
# ─────────────────────────────────────────────────────────────────────────────

class AttributeSlider(QWidget):
    """Ein Slider + Label + Wert-Anzeige fuer ein Fixture-Attribut."""

    ATTR_COLORS = {
        "intensity": "#ffcc00",
        "color_r": "#ff4444",
        "color_g": "#44ff44",
        "color_b": "#4488ff",
        "color_w": "#ffffff",
        "color_a": "#ffaa00",
        "color_uv": "#aa44ff",
        "pan": "#00ccff",
        "tilt": "#00ccff",
        "pan_fine": "#007799",
        "tilt_fine": "#007799",
    }

    def __init__(self, channel: FixtureChannel, fixtures: list[PatchedFixture],
                 state: AppState, owner=None, parent=None,
                 head=None, sync_heads: int = 0,
                 display_name: str | None = None):
        super().__init__(parent)
        self._channel = channel
        self._fixtures = fixtures
        self._state = state
        # SCHWACHE Referenz auf den Owner (ProgrammerView; None = Linked):
        # eine starke Ref zykelt den Owner über Shibokens Parent->Kind-Kante
        # (View -> Slider -> View) -> der Owner-Wrapper stirbt nur noch in der
        # ZYKLISCHEN GC -> native AV beim GC-Teardown (PySide6 6.11/Py 3.14,
        # Crash-Klasse STAB-09). Ohne Zyklus stirbt die View per Refcount.
        self._owner_ref = weakref.ref(owner) if owner is not None else None
        # Mehrkopf (X-6): head = WELCHER KOPF dieser Slider steuert.
        # FM-17: ``None`` (Default) = geraeteweiter Regler — der Basis-Schluessel,
        # byte-genau wie bisher. Ein echter Kopf-Index kommt nur von den
        # Pro-Kopf-Bloecken (Farbe/Tilt). Der Unterschied wurde mit der Kopf-Karte
        # sichtbar: bei einem geteilten Master ist „Kopf 1" NICHT der
        # geraeteweite Kanal, und ein geraeteweiter Regler darf nicht ploetzlich
        # auf dem ersten Kopf landen.
        # sync_heads>0 => Synchron-Regler, der die Koepfe 0..N-1 GEMEINSAM ueber
        # den geraeteweiten Schluessel treibt (und etwaige "attr#N"-Abweichungen
        # der anderen Koepfe aufraeumt, damit der Flush-Fallback spiegelt).
        self._head = None if head is None else int(head)
        self._sync_heads = int(sync_heads)
        self._display_name = display_name
        self._last_value = channel.default_value
        self._setup_ui()
        self._load_current_value()

    @property
    def _owner(self):
        """Die besitzende ProgrammerView — None im Linked-Modus oder wenn die
        View bereits zerstört ist (Teardown-Fenster)."""
        return self._owner_ref() if self._owner_ref is not None else None

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(8)

        indicator = QFrame()
        indicator.setFixedSize(6, 24)
        color = self.ATTR_COLORS.get(self._channel.attribute, "#555")
        indicator.setStyleSheet(f"background: {color}; border-radius: 3px;")
        layout.addWidget(indicator)

        _name = self._display_name or self._channel.name
        lbl = QLabel(_name)
        lbl.setMinimumWidth(120)
        lbl.setToolTip(_name)
        layout.addWidget(lbl)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, 255)
        self._slider.setValue(self._channel.default_value)
        self._slider.valueChanged.connect(self._on_value_changed)
        # FM-52: ein Regler-Zug (Druecken bis Loslassen) = EIN Verlaufsschritt.
        # Rad/Tastatur laufen ohne Pressed/Released -> Ruhe-Zeitfenster.
        self._slider.sliderPressed.connect(self._zug_beginn)
        self._slider.sliderReleased.connect(self._zug_ende)
        layout.addWidget(self._slider, stretch=1)

        self._lbl_val = QLabel("0")
        self._lbl_val.setObjectName("label_value")
        self._lbl_val.setFixedWidth(38)
        self._lbl_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._lbl_val)

        self._lbl_pct = QLabel("0%")
        self._lbl_pct.setFixedWidth(38)
        self._lbl_pct.setStyleSheet("color: #888; font-size: 11px;")
        layout.addWidget(self._lbl_pct)

        btn_reset = QPushButton("↺")
        btn_reset.setFixedSize(24, 24)
        btn_reset.setToolTip("Auf Standard zurücksetzen")
        btn_reset.clicked.connect(self._reset)
        layout.addWidget(btn_reset)

        # M2.5: groessere Touch-Targets im Touch-Modus.
        try:
            from src.ui.touch_keyboard import is_touch_mode
            if is_touch_mode():
                self.setMinimumHeight(44)
                self._slider.setMinimumHeight(30)
                btn_reset.setFixedSize(36, 36)
        except Exception:
            pass

    def _values_per_fixture(self) -> list[int]:
        h = self._base_head()
        out = []
        for f in self._fixtures:
            v = self._state.get_programmer_value(
                f.fid, self._channel.attribute, head=h)
            # Getrennt: ein noch nicht separat gesetzter Kopf spiegelt den
            # geraeteweiten Wert (wie der DMX-Flush) -> der Regler zeigt den
            # echten Ausgabewert.
            if v is None and h is not None:
                v = self._state.get_programmer_value(
                    f.fid, self._channel.attribute, head=None)
            out.append(self._channel.default_value if v is None else v)
        return out

    def _load_current_value(self):
        if not self._fixtures:
            return
        vals = self._values_per_fixture()
        # M5.1: im Einzelmodus den Wert des aktiven Fixtures anzeigen.
        idx = self._active_index()
        template = vals[idx] if 0 <= idx < len(vals) else vals[0]
        self._slider.blockSignals(True)
        self._slider.setValue(template)
        self._slider.blockSignals(False)
        self._last_value = template
        divergent = len(set(vals)) > 1 and self._mode() != "individual"
        self._update_labels(template, divergent)

    def _mode(self) -> str:
        owner = self._owner
        if owner is not None and hasattr(owner, "group_mode"):
            try:
                return owner.group_mode()
            except Exception:
                return "linked"
        return "linked"

    def _active_index(self) -> int:
        owner = self._owner
        if owner is None:
            return 0
        # Identitaets- statt Index-Mapping: self._fixtures kann eine GEFILTERTE
        # Teilmenge der Selektion sein (Getrennt-Modus-Kopf-Slider laesst
        # Fixtures ohne diesen Kopf weg). Der rohe Combo-Index (Index in die
        # VOLLE Selektion) traf dann das falsche Geraet bzw. lief ins Leere.
        if hasattr(owner, "active_fixture_fid"):
            try:
                fid = owner.active_fixture_fid()
            except Exception:
                fid = None
            if fid is not None:
                for i, f in enumerate(self._fixtures):
                    if f.fid == fid:
                        return i
                return -1   # aktives Fixture besitzt diesen Kopf nicht -> No-Op
        if hasattr(owner, "active_fixture_index"):
            try:
                return int(owner.active_fixture_index())
            except Exception:
                return 0
        return 0

    def _on_value_changed(self, value: int):
        mode = self._mode()
        if mode == "individual":
            idx = self._active_index()
            if 0 <= idx < len(self._fixtures):
                self._apply_value(self._fixtures[idx].fid, value)
            self._update_labels(value)
        elif mode == "relative":
            delta = value - self._last_value
            for f, cur in zip(self._fixtures, self._values_per_fixture()):
                self._apply_value(f.fid, max(0, min(255, cur + delta)))
            self._update_labels(value)
        else:  # linked
            for f in self._fixtures:
                self._apply_value(f.fid, value)
            self._update_labels(value)
        self._last_value = value

    def _base_head(self):
        """Kopf, dessen Wert dieser Slider anzeigt/liest.

        FM-17: Synchron liest das GANZE GERAET (``None``), nicht „Kopf 1" —
        seit der Kopf-Karte sind das bei einem geteilten Master zwei
        verschiedene Kanaele."""
        return None if self._sync_heads > 0 else self._head

    def _apply_value(self, fid: int, value: int):
        """Schreibt den Wert in den/die Ziel-Kopf-Schluessel.

        Synchron (sync_heads>0): geraeteweiter Schluessel (``head=None``) +
        entfernt etwaige "attr#N"-Abweichungen der anderen Koepfe, sodass der
        DMX-Flush-Fallback und auch Schnellwahl/Color-Picker (die geraeteweit
        schreiben) beide Koepfe gleich treiben. Getrennt: genau der Kanal dieses
        Kopfes — welcher Schluessel das ist, entscheidet die Kopf-Karte (FM-17)."""
        attr = self._channel.attribute
        if self._sync_heads > 0:
            self._state.set_programmer_value(fid, attr, value, head=None)
            prog = self._state.programmer.get(fid, {})
            for h in range(1, self._sync_heads):
                if f"{attr}#{h}" in prog:
                    self._state.clear_programmer_value(fid, f"{attr}#{h}")
        else:
            self._state.set_programmer_value(fid, attr, value, head=self._head)

    def _zug_beginn(self):
        v = _pv.verlauf_von(self._state)
        if v is not None and not getattr(self, "_zug_offen", False):
            self._zug_offen = True
            v.beginne(self._display_name or self._channel.name)

    def _zug_ende(self):
        v = _pv.verlauf_von(self._state)
        if v is not None and getattr(self, "_zug_offen", False):
            self._zug_offen = False
            v.beende()

    def _reset(self):
        with _pv.schritt(self._state, "Zurücksetzen"):   # FM-52
            self._slider.setValue(self._channel.default_value)

    def _update_labels(self, value: int, divergent: bool = False):
        self._lbl_val.setText("—" if divergent else str(value))
        self._lbl_pct.setText("" if divergent else f"{int(value / 255 * 100)}%")


class _RawKanalRegler(AttributeSlider):
    """FM-33 (a): Regler fuer EINEN unerkannten Kanal eines Geraets.

    Der erste Rohkanal traegt den Basis-Schluessel ``raw``, und den spiegelt der
    DMX-Flush auf jeden Rohkanal ohne eigenen ``raw#k``. Sein Regler verankert
    darum VOR dem ersten Schreiben die anderen auf dem Wert, den sie GERADE
    AUSGEBEN — sonst zoege er sie mit. Quelle ist das Live-Universe (was der
    letzte Frame aus Grundwerten, Szenen, Cues und Programmer gerechnet hat;
    Review #867: ein Profil-Standard liesse einen Kanal springen, den eine
    laufende Szene gerade treibt). Ohne Live-Wert: ``raw``, sonst
    ``default_value``.

    Bewusst erst beim Zug und nicht beim Aufbau des Reiters (anders als
    ``_seed_separate_head`` bei den Farbkoepfen): ein Anker ist ein
    Programmer-Wert und uebersteuert, was eine laufende Szene auf dem Kanal
    ausgibt. Das Oeffnen des Reiters darf 20 Kanaele nicht still an sich
    ziehen. Das Verankern laeuft im selben Verlaufsschritt wie der Zug (FM-52),
    ein Rueckgaengig nimmt beides zurueck."""

    _andere: list = []

    def _ausgabe(self, fid: int, kanal, ersatz: int) -> int:
        """Was ``kanal`` dieses Geraets gerade ausgibt — ``ersatz`` ohne Live-Wert."""
        try:
            fx = next(f for f in self._fixtures if f.fid == fid)
            uni = self._state.universes.get(int(fx.universe))
            adr = int(fx.address) + int(kanal.channel_number) - 1
            if uni is not None and 1 <= adr <= 512:
                return int(uni.get_channel(adr))
        except Exception:
            pass
        return int(ersatz)

    def _apply_value(self, fid: int, value: int):
        if self._andere:
            basis = self._state.get_programmer_value(fid, "raw")
            # ERST alle Live-Werte lesen, DANN schreiben: jedes
            # set_programmer_value spuelt das Geraet sofort neu und setzt dabei
            # die noch nicht verankerten Kanaele im Live-Universe bis zum
            # naechsten Frame auf ihren Grundwert zurueck — der zweite Anker
            # laese sonst schon den Grundwert statt der Szene.
            anker = [(k, self._ausgabe(fid, ck, ck.default_value if basis is None
                                       else basis))
                     for k, ck in self._andere
                     if self._state.get_programmer_value(fid, "raw", head=k) is None]
            for k, wert in anker:
                self._state.set_programmer_value(fid, "raw", wert, head=k)
        super()._apply_value(fid, value)


class _RawSammelRegler(AttributeSlider):
    """FM-33 (c): „Unerkannte Kanäle (N)" — EIN Zug setzt alle Rohkanaele.

    Ein schlichter geraeteweiter Regler schriebe nur den Basis-Schluessel
    ``raw`` (= erster Rohkanal); die einzeln gesetzten ``raw#k`` behielten ihren
    Wert, der Sammelregler waere also keiner mehr. Darum setzt er zusaetzlich
    jeden vorhandenen ``raw#k`` mit. Ein noch nie einzeln gesetzter Rohkanal
    folgt ``raw`` ohnehin ueber den DMX-Flush."""

    def _apply_value(self, fid: int, value: int):
        super()._apply_value(fid, value)
        for key in [k for k in self._state.programmer.get(fid, {})
                    if k.startswith("raw#")]:
            self._state.set_programmer_value(fid, key, value)

    def _load_current_value(self):
        super()._load_current_value()
        # Stehen die Rohkanaele eines Geraets verschieden, zeigt der Regler
        # „—" statt den Wert des ersten Kanals als den aller auszugeben.
        # Gezaehlt wird JEDER Rohkanal mit dem Wert, den der Flush schreiben
        # wuerde (eigener ``raw#k``, sonst ``raw``, sonst ``default_value``) —
        # nicht nur die gesetzten Schluessel (Review #867: ein einzeln gesetztes
        # ``raw#5`` neben lauter ungesetzten waere sonst „einheitlich").
        for f in self._fixtures:
            prog = self._state.programmer.get(f.fid, {})
            werte = set()
            try:
                kanaele = [c for c in get_channels_for_patched(f)
                           if (getattr(c, "attribute", "") or "") == "raw"]
            except Exception:
                kanaele = []
            for k, c in enumerate(kanaele):
                v = prog.get("raw" if k == 0 else f"raw#{k}")
                if v is None:
                    v = prog.get("raw", c.default_value)
                werte.add(int(v))
            if len(werte) > 1:
                self._update_labels(self._slider.value(), True)
                return


class WeissSegmentBlock(QGroupBox):
    """FM-41: Regler fuer gewaehlte EIGENE Weiss-Segmente (ZQ06121: 8 neben 48
    RGB-Zonen). Ein Regler je Segment-Nummer; er schreibt fuer JEDES Geraet
    dessen eigenen Programmer-Schluessel (``AppState.weiss_programmer_key``) —
    zwei Geraete koennen dasselbe Segment unter verschiedenen Schluesseln
    fuehren. Bei mehr als einem Segment kommt ein Sammelregler „Alle gewählten"
    darueber.

    Bewusst ein eigener Block statt eines ``AttributeSlider``: der liest und
    schreibt ueber die FARBKOPF-Projektion (``channels_for_head``), und genau
    dort gehoert das Weiss-Segment nicht hin."""

    def __init__(self, segmente: dict, state, dimmer=None, parent=None):
        super().__init__("Weiß-Segmente", parent)
        self._state = state
        self._segmente = {w: list(z) for w, z in sorted(segmente.items())}
        self._regler: dict = {}
        lay = QVBoxLayout(self)
        if dimmer:
            # Der Dimmer des GANZEN Geraets — ohne ihn bleibt das Segment dunkel
            # (Farbe macht nicht von selbst hell). Beschriftet, damit niemand
            # glaubt, er dimme nur das Weiss.
            lay.addLayout(self._zeile("Dimmer (ganzes Gerät)", list(dimmer), "dimmer"))
        if len(self._segmente) > 1:
            alle = [z for ziele in self._segmente.values() for z in ziele]
            lay.addLayout(self._zeile("Alle gewählten", alle, None))
        for w, ziele in self._segmente.items():
            lay.addLayout(self._zeile(f"Weiß {w + 1}", ziele, w))

    def _wert(self, ziele) -> int:
        for fid, key, *_ in ziele:
            v = (self._state.programmer.get(fid, {}) or {}).get(key)
            if v is not None:
                return int(v)
        return 0

    def _zeile(self, titel, ziele, w):
        row = QHBoxLayout()
        lbl = QLabel(titel)
        lbl.setMinimumWidth(120)
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(0, 255)
        sl.setValue(self._wert(ziele))
        wert = QLabel(str(sl.value()))
        wert.setMinimumWidth(36)
        sl.valueChanged.connect(
            lambda v, z=list(ziele), l=wert, seg=w: self._setzen(z, v, l, seg))
        # FM-52: ein Zug = EIN Verlaufsschritt (wie AttributeSlider).
        sl.sliderPressed.connect(lambda t=titel: self._zug(True, t))
        sl.sliderReleased.connect(lambda: self._zug(False))
        row.addWidget(lbl)
        row.addWidget(sl, 1)
        row.addWidget(wert)
        self._regler[w] = (sl, wert)
        return row

    def _zug(self, beginn: bool, titel: str = ""):
        v = _pv.verlauf_von(self._state)
        if v is None or beginn == getattr(self, "_zug_offen", False):
            return
        self._zug_offen = beginn
        if beginn:
            v.beginne(titel)
        else:
            v.beende()

    def _setzen(self, ziele, value, lbl, seg):
        lbl.setText(str(value))
        # FM-52: ein Regler-Wert ueber ALLE Ziele = EIN Verlaufsschritt
        # (weiss_setzen oeffnet keinen eigenen; im Zug verschachtelt).
        with _pv.schritt(self._state, "Weiß"):
            for fid, key, *rest in ziele:
                if rest and rest[0] is not None:
                    # Segment: ueber AppState.weiss_setzen — verankert die
                    # uebrigen Segmente, sonst faehrt der Basis-Schluessel alle mit.
                    self._state.weiss_setzen(fid, rest[0], int(value))
                else:
                    # Dimmer-Zeile. FM-46: ueber dimmer_key_setzen, damit ein
                    # zugeordneter Dimmer, der das erste Vorkommen ist, die
                    # uebrigen nicht ueber den Basis-Schluessel mitzieht.
                    self._state.dimmer_key_setzen(fid, key, int(value))
        if seg is None:
            # Sammelregler: die Einzelregler optisch nachziehen, ohne erneut zu
            # schreiben.
            for w, (sl, wl) in self._regler.items():
                if w is not None and w != "dimmer":
                    sl.blockSignals(True)
                    sl.setValue(int(value))
                    sl.blockSignals(False)
                    wl.setText(str(int(value)))


class ColorPreview(QWidget):
    """Zeigt aktuelle Farbe pro Fixture."""

    def __init__(self, fixtures: list[PatchedFixture], state: AppState, parent=None):
        super().__init__(parent)
        self._fixtures = fixtures
        self._state = state
        self.setFixedHeight(36)
        self.update_colors()

    def set_fixtures(self, fixtures: list[PatchedFixture]):
        self._fixtures = fixtures
        self.update_colors()

    def update_colors(self):
        self._colors = []
        for f in self._fixtures:
            r = self._state.get_programmer_value(f.fid, "color_r") or 0
            g = self._state.get_programmer_value(f.fid, "color_g") or 0
            b = self._state.get_programmer_value(f.fid, "color_b") or 0
            self._colors.append(QColor(r, g, b))
        self.update()

    def paintEvent(self, _event):
        if not self._colors:
            return
        p = QPainter(self)
        w = self.width()
        h = self.height()
        sw = w // len(self._colors) if self._colors else w
        for i, color in enumerate(self._colors):
            p.fillRect(i * sw, 0, sw, h, color)
        p.setPen(QColor("#333"))
        p.drawRect(0, 0, w - 1, h - 1)
        p.end()
