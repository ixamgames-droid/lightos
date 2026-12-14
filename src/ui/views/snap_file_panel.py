"""Snap File Panel - Bibliotheks-Panel fuer show-gebundene Programmer-Snaps.

Speicher: src.core.engine.snap_library (mit der Show serialisiert, nicht mehr als
globale Einzeldateien). Siehe docs/PROGRAMMER_REBUILD.md (Phase 2).

Features:
  - Baumansicht der Snaps nach (verschachtelbaren) Ordnern, Snaps gelb markiert
  - Aktuellen Programmer als benannten Snap speichern (mit Kanal-Filter)
  - Snap auf Programmer anwenden (Doppelklick oder Button)
  - Ordner anlegen, umbenennen, Snaps und Ordner loeschen
  - Snaps per Drag & Drop oder "In Ordner verschieben" zwischen Ordnern bewegen
  - Rechtsklick-Kontextmenue
"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QTreeWidget,
    QAbstractItemView, QTreeWidgetItem, QLabel, QInputDialog, QMessageBox,
    QDialog, QCheckBox, QMenu, QFormLayout, QLineEdit,
    QDoubleSpinBox, QComboBox, QDialogButtonBox, QToolButton,
)
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QCursor, QColor
from src.ui.widgets import mini_icons as _mini
from src.ui.widgets.flow_layout import FlowLayout
from src.ui.widgets.mehrfach_knopf import MehrfachKnopf
from src.ui.weak_slots import weak_slot
from src.ui import dialog_hilfe

try:
    from src.core.app_state import get_state
except Exception:
    get_state = None  # type: ignore

# Kanonische Attribut-Gruppen-Klassifikation: EINE Quelle (src/core/attr_groups),
# gemeinsam mit dem Programmer-Attribut-Tab. Frueher gab es hier eine eigene Map,
# die mit programmer_view divergierte -> ein im Intensity-Tab geschobener Strobe
# wurde beim Speichern faelschlich "Beam" genannt (Bug E). palette bleibt separat.
from src.core.attr_groups import (
    ATTR_GROUPS as _ATTR_GROUPS,
    ATTR_GROUP_ORDER as _ATTR_GROUP_ORDER,
    classify_attr as _classify_attr,
    attr_label as _attr_label,
    group_label as _group_label,
)


# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Kanal-Auswahl-Dialog
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _scope_heads(state) -> dict:
    """FM-HEADLAYOUT A2: Kopf-Einschraenkung des aktiven Speicher-Scopes
    (``{fid: {head}}``) — tolerant gegen aeltere States/Test-Fakes ohne die API
    (dann ``{}`` = keine Einschraenkung, Bestandsverhalten). Von allen drei
    Aufrufern des ChannelSelectDialog genutzt, damit „nur Kopf 2 gewaehlt" ueberall
    dasselbe bedeutet."""
    fn = getattr(state, "active_scope_heads", None)
    if not callable(fn):
        return {}
    try:
        return dict(fn() or {})
    except Exception:
        return {}


def _scope(state) -> dict:
    """FM-51 Scheibe B: der EINE Speicher-Scope fuer alle Aufrufer des
    ChannelSelectDialog (Snapshot-Slot, Quick-Snapshot, Snap-Bibliothek,
    Programmer -> Szene) — als Keyword-Argumente fuer den Dialog.

    Bevorzugt ``AppState.auswahl_programmer_scope()`` (Schluessel-Scope je
    Geraet, ``None`` NUR bei wirklich leerer Auswahl). Eine reine Weiss-Auswahl
    speichert damit nur die gewaehlten Segment-Schluessel (+ geteilten Dimmer)
    statt des ganzen Programmers. Aeltere States/Test-Fakes ohne die API
    bekommen den Bestandsweg (``scope_fids`` + ``scope_heads``)."""
    fn = getattr(state, "auswahl_programmer_scope", None)
    if callable(fn):
        try:
            return {"scope_keys": fn()}
        except Exception as e:
            print(f"[snap_file_panel] scope error: {e}")
    fids_fn = getattr(state, "active_scope_fids", None)
    fids = fids_fn() if callable(fids_fn) else None
    return {"scope_fids": fids, "scope_heads": _scope_heads(state)}


# FM-51 Scheibe B: Klartext, wenn eine Auswahl besteht, aber keiner ihrer
# Schluessel einen Wert im Programmer hat (z. B. reine Weiss-Auswahl ohne
# Segmentwert, waehrend nur ein PAR-Rest im Programmer steht). „Keine Werte im
# Programmer." stimmte dann nicht, „Keine Kanäle ausgewählt" auch nicht.
KEINE_WERTE_IM_SCOPE = ("Die gewählten Geräte/Segmente haben keine Werte im "
                        "Programmer.")


def _head_of_key(attr: str) -> int:
    """Kopf-Index eines Programmer-Schluessels: ``"color_r"`` -> 0,
    ``"color_r#2"`` -> 2 (die ``attr#N``-Konvention des Programmers)."""
    if "#" in str(attr):
        try:
            return int(str(attr).rsplit("#", 1)[1])
        except ValueError:
            return 0
    return 0


def _im_scope(programmer: dict, *, scope_keys=None, scope_fids=None,
              scope_heads=None) -> dict:
    """Programmer auf einen Scope reduzieren — die EINE Regel fuer den
    Kanal-Dialog und den Vorab-Check :func:`scope_ohne_werte`.

    ``scope_keys`` (``{fid: None | set}``, ``None`` = keine Einschraenkung)
    geht vor; sonst ``scope_fids`` (leer = alle) und je Geraet ``scope_heads``."""
    out: dict = {}
    if scope_keys is not None:
        sk = {int(f): ks for f, ks in scope_keys.items()}
        for fid, attrs in programmer.items():
            if int(fid) not in sk:
                continue
            keys = sk[int(fid)]
            if keys is not None:
                attrs = {a: v for a, v in attrs.items() if a in keys}
                if not attrs:
                    continue
            out[fid] = attrs
        return out
    fids = {int(f) for f in scope_fids} if scope_fids else None
    heads_by = {int(f): {int(h) for h in hs}
                for f, hs in (scope_heads or {}).items() if hs}
    for fid, attrs in programmer.items():
        if fids and int(fid) not in fids:
            continue
        heads = heads_by.get(int(fid))
        if heads:
            attrs = {a: v for a, v in attrs.items() if _head_of_key(a) in heads}
            if not attrs:
                continue
        out[fid] = attrs
    return out


def scope_ohne_werte(state, programmer: dict) -> bool:
    """FM-51 Scheibe B: gemeinsamer Vorab-Check aller Speicherwege
    (Snapshot-Slot, Quick-Snapshot, Snap speichern, Programmer -> Szene).

    ``True``, wenn etwas gewaehlt ist, der Programmer aber fuer genau diese
    Auswahl nichts enthaelt — dann melden die Aufrufer
    :data:`KEINE_WERTE_IM_SCOPE` und oeffnen den Kanal-Dialog gar nicht. Ein
    LEERER Programmer ist nicht gemeint (dafuer hat jeder Aufrufer seine eigene
    Meldung), ebenso wenig „nichts gewaehlt" (dann gilt der ganze Programmer)."""
    if not programmer:
        return False
    kw = _scope(state)
    if "scope_keys" in kw:
        if kw["scope_keys"] is None:
            return False
        return not _im_scope(programmer, scope_keys=kw["scope_keys"])
    if not kw.get("scope_fids"):
        return False
    return not _im_scope(programmer, scope_fids=kw.get("scope_fids"),
                         scope_heads=kw.get("scope_heads"))


def _knopf_mindestmass(btn: QPushButton, *, symbol: bool = False) -> None:
    """UI-104: Mindesthöhe (und bei Symbolknöpfen -breite) aus den
    fontMetrics — nie ein festes Höchstmaß; die Wunschgröße setzt das Theme."""
    fm = btn.fontMetrics()
    # 2×4 px Innenabstand + 2×1 px Rahmen (dark.qss) + Luft.
    btn.setMinimumHeight(max(24, fm.height() + 12))
    if symbol:
        # 2×10 px Innenabstand + 2×1 px Rahmen; mindestens 32 px, damit
        # ein einzelnes Zeichen wie „↻“ nicht zum „:“ zusammenfällt.
        btn.setMinimumWidth(max(32, fm.horizontalAdvance(btn.text()) + 24))


class ChannelSelectDialog(QDialog):
    """Auswahl, WAS beim Speichern (Snap/Szene) uebernommen wird.

    Zwei Ebenen (David-Wunsch 2026-06-22):
      * **Gruppen-Checkbox** je Attribut-Gruppe (Intensity/Color/…) wie bisher —
        schnell „nur Farbe / nur Dimmer".
      * **Kanal-Drilldown** je Gruppe (aufklappbar): einzelne Kanaele an-/abwaehlen
        (z. B. nur Shutter statt Dimmer, nur R/G/B ohne W). Eine Gruppe mit nur
        einem unterscheidbaren Attribut bekommt keinen Aufklapper.

    Ein Kanal wird gespeichert, wenn **seine Gruppe** UND **sein Kanal** angehakt
    sind. ``_checks`` (Gruppen) bleibt erhalten — aeltere Aufrufer/Tests greifen
    direkt darauf zu.
    """

    def __init__(self, programmer: dict, parent=None, *, scope_fids=None,
                 scope_heads=None, scope_keys=None):
        super().__init__(parent)
        self.setWindowTitle("Kanäle auswählen")
        self.setMinimumWidth(320)
        self._checks: dict[str, QCheckBox] = {}        # Gruppe -> Checkbox (back-compat)
        self._attr_checks: dict[str, QCheckBox] = {}   # Attribut -> Checkbox (Kanal-Ebene)
        # scope_fids: nur diese Geraete (aktive Gruppe/Auswahl) beruecksichtigen,
        # damit liegengebliebene Werte zuvor gewaehlter Gruppen NICHT mitgespeichert
        # werden. None/leer -> kein Scope (alle Programmer-Werte, Alt-Verhalten).
        self._scope = {int(f) for f in scope_fids} if scope_fids else None
        # FM-HEADLAYOUT A2: zusaetzlich pro Geraet auf KOEPFE einschraenken
        # ({fid: {head, ...}}). Ist im Programmer nur Kopf 2 gewaehlt, soll auch
        # nur dessen Wert in den Snap — sonst nimmt man die anderen Koepfe still
        # mit auf. Ohne Angabe: alle Koepfe (Bestandsverhalten).
        self._scope_heads = {int(f): {int(h) for h in hs}
                             for f, hs in (scope_heads or {}).items() if hs}
        # FM-51 Scheibe B: Schluessel-Scope {fid: None | set(Programmer-
        # Schluessel)} aus ``AppState.auswahl_programmer_scope`` — geht vor
        # scope_fids/scope_heads. ``None`` = keine Einschraenkung (wirklich
        # nichts gewaehlt); ein LEERES Dict heisst „gewaehlt, aber nichts davon
        # im Programmer" und nimmt nichts mit — nie „alles".
        self._scope_keys = None
        if scope_keys is not None:
            self._scope_keys = {int(f): (None if ks is None else set(ks))
                                for f, ks in scope_keys.items()}
            self._scope = set(self._scope_keys)
        self._setup_ui(programmer)

    @staticmethod
    def _head_of_key(attr: str) -> int:
        """Kopf-Index eines Programmer-Schluessels (siehe :func:`_head_of_key`)."""
        return _head_of_key(attr)

    def _in_scope(self, programmer: dict) -> dict:
        """Programmer auf die Geraete im aktiven Scope reduzieren — und, falls
        gesetzt, je Geraet auf die gewaehlten Schluessel (Schluessel-Scope) bzw.
        KOEPFE (Bestandsweg). Regel: :func:`_im_scope`."""
        if self._scope_keys is not None:
            return _im_scope(programmer, scope_keys=self._scope_keys)
        return _im_scope(programmer, scope_fids=self._scope,
                         scope_heads=self._scope_heads)

    @staticmethod
    def _attr_text(attr: str, attr_fids: dict) -> str:
        """Beschriftung EINER Kanal-Checkbox — mit den Geraeten, die den Kanal
        wirklich liefern (FM-14b, ``app_state.attr_label_for``).

        Ohne ``AppState`` (Test-Fakes, Kopflos-Aufrufer) bleibt es bei der
        kontextfreien ``attr_label`` — dann ist gar kein Geraet bekannt, und ein
        Segmentname waere geraten."""
        try:
            from src.core.app_state import attr_label_for, get_state as _gs
            gepatcht = {int(f.fid): f for f in _gs().get_patched_fixtures()}
        except Exception:
            return _attr_label(attr)
        fixtures = [gepatcht[f] for f in attr_fids.get(attr, ()) if f in gepatcht]
        return attr_label_for(attr, fixtures)

    def _setup_ui(self, programmer: dict):
        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        lbl = QLabel("Welche Kanäle sollen gespeichert werden?")
        lbl.setStyleSheet("font-weight: bold;")
        layout.addWidget(lbl)

        scoped = self._in_scope(programmer)
        if self._scope is not None:
            info = QLabel(f"Nur aktive Auswahl: {len(scoped)} von {len(programmer)} Gerät(en)")
            info.setStyleSheet("color: #8b949e; font-size: 11px;")
            layout.addWidget(info)

        # Werte pro Gruppe -> pro Attribut zaehlen (nur Geraete im aktiven Scope).
        # FM-14b: nebenbei die fids MITSCHREIBEN, die dieses Attribut liefern —
        # nur mit ihnen kann die Beschriftung sagen, WELCHES Segment ein ``#N``
        # meint (am Pixel-Kopf „Pixel 3" statt „Kopf 4"). Kommen mehrere
        # Geraete-Modelle zusammen, benennt sie wieder den Kopf-Index; das
        # entscheidet ``attr_label_for`` an EINER Stelle.
        group_attr_counts: dict[str, dict[str, int]] = {}
        attr_fids: dict[str, list[int]] = {}
        for fid, attrs in scoped.items():
            for attr in attrs:
                grp = _classify_attr(attr)
                per = group_attr_counts.setdefault(grp, {})
                per[attr] = per.get(attr, 0) + 1
                attr_fids.setdefault(attr, []).append(int(fid))

        for grp in _ATTR_GROUP_ORDER:
            attr_counts = group_attr_counts.get(grp)
            if not attr_counts:
                continue
            total = sum(attr_counts.values())

            row = QHBoxLayout()
            row.setSpacing(4)
            # UI-56: Anzeigename („Optik" statt „Beam"); Schluessel bleibt grp.
            cb = QCheckBox(f"{_group_label(grp)}  ({total} Wert{'e' if total != 1 else ''})")
            cb.setChecked(True)
            self._checks[grp] = cb
            row.addWidget(cb)
            row.addStretch(1)

            multi = len(attr_counts) > 1
            toggle = None
            if multi:
                toggle = QToolButton()
                toggle.setText("Kanäle ▾")
                toggle.setCheckable(True)
                toggle.setAutoRaise(True)
                toggle.setStyleSheet("QToolButton { border: none; color: #8b949e; }")
                row.addWidget(toggle)
            layout.addLayout(row)

            # Eingerueckter Kind-Container mit den Einzelkanaelen (default eingeklappt).
            child_box = QWidget()
            cbl = QVBoxLayout(child_box)
            cbl.setContentsMargins(22, 0, 0, 4)
            cbl.setSpacing(2)
            for attr in sorted(attr_counts, key=lambda a: _attr_label(a).lower()):
                c = attr_counts[attr]
                acb = QCheckBox(f"{self._attr_text(attr, attr_fids)}  ({c})")
                acb.setChecked(True)
                self._attr_checks[attr] = acb
                cbl.addWidget(acb)
            child_box.setVisible(False)
            layout.addWidget(child_box)

            # Verdrahtung: Aufklapper zeigt/versteckt; Gruppe (de)aktiviert Kinder.
            if toggle is not None:
                toggle.toggled.connect(child_box.setVisible)
                toggle.toggled.connect(
                    lambda on, t=toggle: t.setText("Kanäle ▴" if on else "Kanäle ▾"))
            cb.toggled.connect(child_box.setEnabled)

        if not self._checks:
            # FM-51 Scheibe B: bei eingeschraenktem Scope ehrlich sagen, dass
            # nur die AUSWAHL nichts hat — der Programmer ist evtl. nicht leer.
            eingeschraenkt = (self._scope_keys is not None) or bool(self._scope)
            layout.addWidget(QLabel(
                KEINE_WERTE_IM_SCOPE if eingeschraenkt and programmer
                else "Keine Werte im Programmer."))

        layout.addSpacing(4)
        btn_row = QHBoxLayout()
        btn_ok = QPushButton("OK")
        btn_ok.setDefault(True)
        btn_ok.setEnabled(bool(self._checks))   # nichts im Scope -> nichts zu bestätigen
        btn_ok.clicked.connect(self.accept)
        btn_cancel = QPushButton("Abbrechen")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addStretch()
        btn_row.addWidget(btn_ok)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

    def get_selected_groups(self) -> set[str]:
        """Gruppen mit angehakter Gruppen-Checkbox (back-compat-API)."""
        return {grp for grp, cb in self._checks.items() if cb.isChecked()}

    def _attr_is_selected(self, attr: str) -> bool:
        """Ein Kanal wird uebernommen, wenn seine GRUPPE UND sein KANAL aktiv sind.
        Unbekannte Kanaele (kein eigener Haken) folgen ihrer Gruppe.

        **Single Source of Truth** fuer die Auswahl: das Abwaehlen einer Gruppe
        deaktiviert die Kind-Checkboxen nur optisch (ihr ``isChecked`` bleibt) —
        weil hier die Gruppe ZUERST geprueft wird, ist das korrekt. Wer kuenftig
        ``_attr_checks`` direkt liest, muss diese Reihenfolge nachbilden."""
        gcb = self._checks.get(_classify_attr(attr))
        if gcb is not None and not gcb.isChecked():
            return False
        acb = self._attr_checks.get(attr)
        return acb.isChecked() if acb is not None else True

    def get_selected_attrs(self) -> set[str]:
        """Alle angehakten Einzelkanaele (Gruppe + Kanal beide aktiv)."""
        return {a for a in self._attr_checks if self._attr_is_selected(a)}

    def filter_programmer(self, programmer: dict) -> dict:
        """Gefilterte Kopie des Programmers: nur angehakte Kanaele UND nur Geraete
        im aktiven Scope."""
        result: dict = {}
        for fid, attrs in self._in_scope(programmer).items():
            filtered = {
                attr: val for attr, val in attrs.items()
                if self._attr_is_selected(attr)
            }
            if filtered:
                result[fid] = filtered
        return result


class ChaseCreateDialog(QDialog):
    """Dialog, um mehrere Snaps in einen Sequence-Chase umzuwandeln."""

    def __init__(self, default_name: str = "Snap Chase", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chase aus Snaps erstellen")
        self.setMinimumWidth(340)
        self._setup_ui(default_name)

    def _setup_ui(self, default_name: str):
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._name = QLineEdit(default_name)
        form.addRow("Name:", self._name)

        self._fade_in = QDoubleSpinBox()
        self._fade_in.setRange(0.0, 30.0)
        self._fade_in.setDecimals(2)
        self._fade_in.setValue(0.15)
        form.addRow("Einblenden (s):", self._fade_in)

        self._hold = QDoubleSpinBox()
        self._hold.setRange(0.01, 120.0)
        self._hold.setDecimals(2)
        self._hold.setValue(0.80)
        form.addRow("Halten (s):", self._hold)

        self._fade_out = QDoubleSpinBox()
        self._fade_out.setRange(0.0, 30.0)
        self._fade_out.setDecimals(2)
        self._fade_out.setValue(0.10)
        form.addRow("Ausblenden (s):", self._fade_out)

        self._speed = QDoubleSpinBox()
        self._speed.setRange(0.05, 20.0)
        self._speed.setDecimals(2)
        self._speed.setValue(1.0)
        form.addRow("Geschwindigkeitsfaktor:", self._speed)

        self._order = QComboBox()
        # Anzeige deutsch, interner Wert = RunOrder-Enum-Wert (per currentData gelesen).
        self._order.addItem("Schleife", "Loop")
        self._order.addItem("Einmal", "SingleShot")
        self._order.addItem("Hin und Her", "PingPong")
        form.addRow("Ablauf:", self._order)

        self._direction = QComboBox()
        # Anzeige deutsch, interner Wert = Direction-Enum-Wert (per currentData gelesen).
        self._direction.addItem("Vorwärts", "Forward")
        self._direction.addItem("Rückwärts", "Backward")
        form.addRow("Richtung:", self._direction)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> dict:
        name = self._name.text().strip() or "Snap Chase"
        return {
            "name": name,
            "fade_in": float(self._fade_in.value()),
            "hold": float(self._hold.value()),
            "fade_out": float(self._fade_out.value()),
            "speed": float(self._speed.value()),
            "order": self._order.currentData(),
            "direction": self._direction.currentData(),
        }


# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
# Snap File Panel
# â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

_ROLE_REF = Qt.ItemDataRole.UserRole       # Snap-ID (int) | Ordnerpfad (str)
_ROLE_KIND = Qt.ItemDataRole.UserRole + 1  # "snap" | "folder"
# Rückwärtskompatibler Alias (frühere Versionen nutzten _ROLE_PATH).
_ROLE_PATH = _ROLE_REF

# Farbcode der Bibliothek (Phase 3): Snaps gelb, Funktionen je Typ eingefärbt,
# damit auf einen Blick klar ist „was ist was". Siehe docs/PROGRAMMER_REBUILD.md.
_SNAP_COLOR = QColor("#FFD700")
_FUNC_COLOR_DEFAULT = QColor("#5ec8ff")
_FUNC_COLORS = {
    "Scene":     "#5ec8ff",   # hellblau
    "Chaser":    "#ff9a55",   # orange
    "Sequence":  "#ff77bb",   # pink
    "Collection":"#b388ff",   # violett
    "RGBMatrix": "#ffd166",   # gold-orange
    "Audio":     "#9aa0a6",   # grau
    "Show":      "#cfcfcf",   # hellgrau
}
_FUNC_COLOR_EFFECT = QColor("#5effa6")  # EFX / Layered / Carousel: grün
_FUNC_COLOR_SCRIPT = QColor("#88ddcc")  # Script: teal


def _func_color(f) -> QColor:
    """Farbe eines Funktions-Items je nach Typ."""
    if getattr(f, "is_script", False):
        return _FUNC_COLOR_SCRIPT
    if getattr(f, "is_layered_effect", False) or getattr(f, "is_carousel", False):
        return _FUNC_COLOR_EFFECT
    ft = getattr(f, "function_type", None)
    name = getattr(ft, "value", str(ft))
    if name == "EFX":
        return _FUNC_COLOR_EFFECT
    return QColor(_FUNC_COLORS.get(name, _FUNC_COLOR_DEFAULT.name()))


class _SnapTree(QTreeWidget):
    """QTreeWidget mit Drag & Drop zum Verschieben von Snaps zwischen Ordnern."""

    def __init__(self, panel: "SnapFilePanel", parent=None):
        super().__init__(parent)
        self._panel = panel
        self.setDragEnabled(True)
        if getattr(panel, "_drag_to_canvas", False):
            # VC-Modus: Items werden auf das VC-Canvas gezogen (Drag-out, kein
            # internes Verschieben zwischen Ordnern).
            self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        else:
            self.setAcceptDrops(True)
            self.setDropIndicatorShown(True)
            self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)

    def startDrag(self, supportedActions):
        """Im VC-Modus: Snap/Funktion mit eigenem MIME-Type exportieren, damit das
        VC-Canvas daraus eine Taste machen kann. Sonst Standard (internes Move)."""
        if not getattr(self._panel, "_drag_to_canvas", False):
            return super().startDrag(supportedActions)
        item = self.currentItem()
        if item is None:
            return
        kind = item.data(0, _ROLE_KIND)
        ref = item.data(0, _ROLE_REF)
        if kind == "snap":
            mime, payload = "application/x-lightos-snap", str(int(ref))
        elif kind == "function":
            mime, payload = "application/x-lightos-function", str(int(ref))
        else:
            return  # Ordner sind nicht auf Tasten legbar
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag
        md = QMimeData()
        md.setData(mime, payload.encode("utf-8"))
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.exec(Qt.DropAction.CopyAction)

    def dropEvent(self, event):
        target_item = self.itemAt(event.position().toPoint())
        dragged = self.selectedItems()
        if not dragged:
            event.ignore()
            return

        dragged_item = dragged[0]
        src_kind = dragged_item.data(0, _ROLE_KIND)

        # Ziel-Ordner aus dem Drop-Ziel bestimmen (Ordner→Pfad, Snap/Funktion→deren
        # Ordner, leere Flaeche→Wurzel).
        dest = self._panel._folder_of_item(target_item)

        # Ordner in einen anderen Ordner ziehen (Re-Parenting).
        if src_kind == "folder":
            src_path = str(dragged_item.data(0, _ROLE_REF) or "")
            if self._panel._move_folder(src_path, dest):
                event.accept()
            else:
                event.ignore()
            return

        if src_kind not in ("snap", "function"):
            event.ignore()
            return
        ref = dragged_item.data(0, _ROLE_REF)

        if src_kind == "snap":
            lib = self._panel._lib()
            if lib is not None:
                lib.move_snap(ref, dest)
        else:  # function
            f = self._panel._get_func(int(ref))
            if f is not None:
                f.folder = dest
            self._panel._emit_function_changed()
        self._panel._refresh_tree()
        event.accept()


class SnapFilePanel(QWidget):
    """Bibliotheks-Panel für show-gebundene Programmer-Snaps."""

    # MIDI-Learn läuft im MIDI-Thread → thread-sicher in den UI-Thread marshallen.
    _midi_learned_sig = Signal(object)

    def __init__(self, parent=None, *, drag_to_canvas: bool = False, canvas=None,
                 show_header: bool = True, mindest_spalten: int = 1):
        super().__init__(parent)
        # UI-104: so viele Knöpfe der Leiste sollen mindestens nebeneinander
        # passen (s. minimumSizeHint). Die Snapshots-Ansicht setzt 2 — dort
        # drückt das 12-spaltige Raster die Bibliothek sonst auf Knopfbreite.
        self._mindest_spalten = max(1, int(mindest_spalten))
        self._leisten_knoepfe: list[QPushButton] = []
        # VC-Modus: Baum-Items lassen sich auf das VC-Canvas ziehen und per
        # Kontextmenue direkt auf eine Taste legen. Muss VOR _setup_ui() stehen
        # (der Baum liest das Flag im Konstruktor).
        self._drag_to_canvas = bool(drag_to_canvas)
        self._canvas = canvas
        # In der VC-Sidebar liefert SnapshotSidebar bereits einen "Bibliothek"-
        # Header -> dort den eigenen Header unterdruecken (sonst doppelt sichtbar).
        self._show_header = bool(show_header)
        self._learn_fid: int | None = None
        self._learn_name: str = ""
        self._learn_box = None
        # Eingeklappte Ordner überleben Baum-Rebuilds (FUNCTION_CHANGED feuert
        # oft) und werden in ui_prefs.json gemerkt (Neustart).
        self._collapsed_folders: set[str] = self._load_collapsed_folders()
        self._tree_rebuilding = False
        self._midi_learned_sig.connect(self._apply_learned_midi)
        self._setup_ui()
        self._refresh_tree()
        # Bei Show-Wechsel / Funktionsänderung den Baum neu aufbauen.
        try:
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            sync.subscribe_widget(SyncEvent.REFRESH_ALL, self, lambda *_: self._safe_refresh())
            sync.subscribe_widget(SyncEvent.FUNCTION_CHANGED, self, lambda *_: self._safe_refresh())
        except Exception as e:
            print(f"[snap_file_panel] sync subscribe error: {e}")
        # Laufende Funktionen alle 500 ms fett markieren (ohne Neuaufbau).
        try:
            from PySide6.QtCore import QTimer
            self._run_timer = QTimer(self)
            self._run_timer.setInterval(500)
            self._run_timer.timeout.connect(self._update_running)
            self._run_timer.start()
        except Exception as e:
            print(f"[snap_file_panel] run timer error: {e}")

    def _lib(self):
        try:
            from src.core.engine.snap_library import get_snap_library
            return get_snap_library()
        except Exception as e:
            print(f"[snap_file_panel] library unavailable: {e}")
            return None

    def _fm(self):
        try:
            from src.core.engine.function_manager import get_function_manager
            return get_function_manager()
        except Exception as e:
            print(f"[snap_file_panel] function manager unavailable: {e}")
            return None

    def _safe_refresh(self):
        try:
            self._refresh_tree()
        except RuntimeError:
            pass  # Widget zwischenzeitlich gelöscht (Layout-Wechsel)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        if self._show_header:
            hdr = QLabel("Bibliothek")
            hdr.setStyleSheet("font-weight: bold; font-size: 12px; color: #ccc;")
            hdr.setToolTip("Snaps (gelb) und Effekte/Funktionen (farbig) in einer "
                           "gemeinsamen Ordnerstruktur")
            layout.addWidget(hdr)

        # Toolbar — umbrechend: unter --touch-QSS (groessere Schrift/Padding) und
        # 200%-Skalierung passen sonst nicht alle Buttons in eine Zeile und die
        # Beschriftungen werden abgeschnitten. FlowLayout bricht stattdessen um.
        tb_host = QWidget()
        _sp = tb_host.sizePolicy()
        _sp.setHeightForWidth(True)
        tb_host.setSizePolicy(_sp)
        tb = FlowLayout(tb_host, margin=0, h_spacing=4, v_spacing=4)

        b_save = QPushButton("Speichern")
        b_save.setToolTip("Aktuellen Programmer hier speichern")
        b_save.clicked.connect(self._save_snap)

        b_folder = QPushButton("Ordner +")
        b_folder.clicked.connect(self._new_folder)

        b_apply = QPushButton("Anwenden")
        # UI-123 (Touch-Audit A-09): Effekte starteten nur per Doppelklick —
        # „Anwenden“ startet jetzt auch den markierten Effekt (Snap: anwenden).
        # Pruefung: „Anwenden“ STOPPT nie — ein zweiter Tipp (oder ein Tipp auf
        # einen schon laufenden Effekt) darf live nichts ausschalten. Stoppen:
        # lang druecken -> „Stop“ oder Doppelklick.
        b_apply.setToolTip("Markierten Snap auf den Programmer anwenden bzw. "
                           "markierten Effekt starten (läuft er schon, bleibt er an; "
                           "Stoppen: lang drücken → „Stop“ oder Doppelklick).")
        b_apply.clicked.connect(self._apply_selected)
        self._btn_anwenden = b_apply

        b_chase = QPushButton("Chase +")
        b_chase.setToolTip("Aus mehreren selektierten Snaps eine Sequence/Chase erzeugen")
        b_chase.clicked.connect(self._create_chase_from_selection)

        # FM-79: leeren Layered-Effekt fuer die gewaehlten Geraete anlegen —
        # die alte Funktionsansicht mit „+ Layered Effekt" ist nicht mehr
        # eingehaengt, ohne diesen Knopf ging es nur per Skript.
        b_layer = QPushButton("Layer +")
        b_layer.setToolTip("Leeren Layered-Effekt für die im Programmer "
                           "gewählten Geräte anlegen und im Editor öffnen")
        b_layer.clicked.connect(self._new_layered_effect)

        b_del = QPushButton("Löschen")
        b_del.setStyleSheet("color: #ff6666;")
        b_del.clicked.connect(self._delete_selected)

        b_ref = QPushButton("↻")
        b_ref.setToolTip("Aktualisieren")
        b_ref.clicked.connect(self._refresh_tree)

        # UI-104: keine festen 24 px mehr. Das Stylesheet (min-height 22 px +
        # 2×4 px Innenabstand) setzt die Mindesthöhe auf 32 px, die feste
        # Höchsthöhe blieb 24 -> das Flow-Layout plante 32-px-Zeilen, setzte die
        # Knöpfe aber 4 px tiefer (Höchst- gegen Mindestmaß), die zweite Zeile
        # ragte unten 4 px aus der Leiste. „↻“ war auf 24 px Breite gezwungen,
        # hinter 2×10 px Innenabstand blieb vom Zeichen nur ein „:“.
        # Jetzt: Mindestmaße aus der Schrift, Wunschgröße bestimmt das Theme.
        self._leisten_knoepfe = [b_save, b_folder, b_apply, b_chase, b_layer,
                                 b_del, b_ref]
        for btn in self._leisten_knoepfe:
            _knopf_mindestmass(btn, symbol=btn is b_ref)
            tb.addWidget(btn)

        # Tree mit Drag & Drop
        self._tree = _SnapTree(self)
        self._tree.setHeaderLabel("Name")
        self._tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        # UI-116 (A-06): am Finger gibt es kein Strg-Klick — „Mehrfach“ (nur
        # im Touch-Modus sichtbar) laesst jeden Tipp eine Zeile umschalten.
        self._mehrfach = MehrfachKnopf(self._tree)
        tb.addWidget(self._mehrfach)
        self._leisten_knoepfe.append(self._mehrfach)
        layout.addWidget(tb_host)
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._context_menu)
        self._tree.itemDoubleClicked.connect(self._on_double_click)
        # VC: Auswahl eines Effekts im Baum -> dessen VC-Widgets hervorheben.
        self._tree.itemSelectionChanged.connect(self._on_selection_highlight)
        # Gebundene Methoden statt Lambdas: einen Lambda-Slot haelt die
        # C++-Connection des Baums STARK und fuer die Python-GC unsichtbar ->
        # das gefangene `self` (dieses Panel) bleibt uneinsammelbar, waehrend
        # sein C++-Objekt ueber die Qt-Eltern-Kaskade sterben kann -> Wrapper
        # auf freiem Speicher = native AV beim GC-Teardown. Bound-Method-Slots
        # bindet PySide6 dagegen schwach an den Receiver.
        self._tree.itemExpanded.connect(self._on_item_expanded)
        self._tree.itemCollapsed.connect(self._on_item_collapsed)
        layout.addWidget(self._tree, stretch=1)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """UI-104: bei ``mindest_spalten`` > 1 mindestens so breit, dass die
        breitesten Knöpfe der Leiste nebeneinander passen. Sonst bricht die
        Leiste (Touch-QSS: 52-px-Knöpfe) in sechs Zeilen um und nimmt dem Baum
        die ganze Höhe. Wunschbreiten aus dem Theme, nicht fest."""
        s = super().minimumSizeHint()
        if self._mindest_spalten <= 1 or not self._leisten_knoepfe:
            return s
        breiten = sorted((b.sizeHint().width() for b in self._leisten_knoepfe
                          if not b.isHidden()), reverse=True)
        n = min(self._mindest_spalten, len(breiten))
        m = self.layout().contentsMargins() if self.layout() else None
        rand = (m.left() + m.right()) if m is not None else 0
        soll = sum(breiten[:n]) + 4 * (n - 1) + rand
        return QSize(max(s.width(), soll), s.height())

    # ── Ordner-Zustand (auf-/zugeklappt) ──────────────────────────────────────

    def _on_item_expanded(self, item):
        self._on_folder_toggled(item, expanded=True)

    def _on_item_collapsed(self, item):
        self._on_folder_toggled(item, expanded=False)

    @staticmethod
    def _prefs_path() -> str:
        import os
        from src.core.paths import app_data_dir
        return os.path.join(app_data_dir(), "ui_prefs.json")

    def _load_collapsed_folders(self) -> set[str]:
        import json
        try:
            with open(self._prefs_path(), encoding="utf-8") as f:
                data = json.load(f) or {}
            return set(data.get("library_collapsed_folders", []) or [])
        except Exception:
            return set()

    def _save_collapsed_folders(self):
        import json
        import os
        try:
            path = self._prefs_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            data = {}
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f) or {}
            except Exception:
                data = {}
            data["library_collapsed_folders"] = sorted(self._collapsed_folders)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass  # Prefs sind nice-to-have, nie fatal

    def _on_folder_toggled(self, item, expanded: bool):
        """Merkt sich den Klapp-Zustand eines Ordners (ohne Rebuild-Echos)."""
        if self._tree_rebuilding:
            return
        if item.data(0, _ROLE_KIND) != "folder":
            return
        path = item.data(0, _ROLE_REF)
        if not isinstance(path, str):
            return
        if expanded:
            self._collapsed_folders.discard(path)
        else:
            self._collapsed_folders.add(path)
        self._save_collapsed_folders()

    # â”€â”€ Baum aufbauen â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _all_folders(self) -> set[str]:
        """Ordnerpfade aus Snap-Bibliothek ∪ Funktions-Ordnern (inkl. Eltern)."""
        lib = self._lib()
        folders: set[str] = set(lib.folders()) if lib is not None else set()
        fm = self._fm()
        if fm is not None:
            for f in fm.all():
                path = getattr(f, "folder", "") or ""
                if not path:
                    continue
                parts = path.split("/")
                for i in range(1, len(parts) + 1):
                    folders.add("/".join(parts[:i]))
        return folders

    def _refresh_tree(self):
        self._tree_rebuilding = True  # Expand/Collapse-Echos unterdrücken
        self._tree.clear()
        lib = self._lib()
        if lib is None:
            self._tree_rebuilding = False
            return
        self._folder_items: dict[str, QTreeWidgetItem] = {}
        self._func_items: list[tuple[QTreeWidgetItem, int]] = []
        for fpath in sorted(self._all_folders(), key=str.lower):
            self._ensure_folder_item(fpath)
        # Snaps (gelb)
        for snap in lib.snaps_sorted():
            parent = self._ensure_folder_item(snap.folder)
            item = QTreeWidgetItem(parent, [snap.name])
            item.setData(0, _ROLE_REF, snap.id)
            item.setData(0, _ROLE_KIND, "snap")
            item.setForeground(0, _SNAP_COLOR)
            item.setIcon(0, _mini.snap_icon())
            # UI-24f: Farbcode erklären — gelb = gespeicherter Snap.
            item.setToolTip(0, f"{snap.name} — Snap (gelb): gespeicherter "
                               "Programmer-Look. Doppelklick oder „Anwenden“ wendet ihn an.")
        # Funktionen/Effekte (je Typ farbig)
        fm = self._fm()
        if fm is not None:
            for f in sorted(fm.all(), key=lambda x: (getattr(x, "folder", "") or "").lower()
                            + "\x00" + getattr(x, "name", "").lower()):
                fid = getattr(f, "id", None)
                if fid is None:
                    continue
                parent = self._ensure_folder_item(getattr(f, "folder", "") or "")
                item = QTreeWidgetItem(parent, [f.name])
                item.setData(0, _ROLE_REF, int(fid))
                item.setData(0, _ROLE_KIND, "function")
                item.setForeground(0, _func_color(f))
                item.setIcon(0, _mini.function_icon(f))
                # UI-24f: Farbcode erklären — blau/farbig = Effekt/Funktion (nach Typ).
                item.setToolTip(0, f"{f.name} — Effekt/Funktion (Farbe = Typ, "
                                   "z. B. blau = Szene). Doppelklick startet/stoppt, „Anwenden“ startet.")
                self._func_items.append((item, int(fid)))
        self._update_running()
        self._tree_rebuilding = False

    def _update_running(self):
        """Laufende Funktionen fett markieren (ohne den Baum neu aufzubauen)."""
        fm = self._fm()
        if fm is None:
            return
        from PySide6.QtGui import QFont
        bold = QFont(); bold.setBold(True)
        normal = QFont()
        for item, fid in getattr(self, "_func_items", []):
            try:
                item.setFont(0, bold if fm.is_running(fid) else normal)
            except RuntimeError:
                pass

    def _ensure_folder_item(self, path: str) -> QTreeWidgetItem:
        """Liefert (und erzeugt bei Bedarf rekursiv) das Baum-Item für einen
        verschachtelten Ordnerpfad. "" = Wurzel (unsichtbares Root-Item)."""
        if not path:
            return self._tree.invisibleRootItem()
        existing = self._folder_items.get(path)
        if existing is not None:
            return existing
        parent_path, _, name = path.rpartition("/")
        parent_item = self._ensure_folder_item(parent_path)
        item = QTreeWidgetItem(parent_item, [name])
        item.setData(0, _ROLE_REF, path)
        item.setData(0, _ROLE_KIND, "folder")
        item.setIcon(0, _mini.folder_icon())
        # Klapp-Zustand aus den Prefs wiederherstellen (statt immer auf)
        item.setExpanded(path not in self._collapsed_folders)
        self._folder_items[path] = item
        return item

    # â”€â”€ Hilfs-Methoden â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _selected(self) -> tuple[object, str | None]:
        items = self._tree.selectedItems()
        if not items:
            return None, None
        item = items[0]
        return (item.data(0, _ROLE_REF), item.data(0, _ROLE_KIND))

    def _selected_snap_ids(self) -> list[int]:
        ids: list[int] = []
        for item in self._tree.selectedItems():
            if item.data(0, _ROLE_KIND) == "snap":
                ids.append(int(item.data(0, _ROLE_REF)))
        return ids

    def _target_folder(self) -> str:
        """Ordnerpfad für neue Snaps/Unterordner aus der aktuellen Auswahl."""
        ref, kind = self._selected()
        if kind == "folder" and ref:
            return str(ref)
        if kind == "snap" and ref is not None:
            lib = self._lib()
            snap = lib.get(ref) if lib is not None else None
            return snap.folder if snap is not None else ""
        if kind == "function" and ref is not None:
            f = self._get_func(int(ref))
            return getattr(f, "folder", "") or "" if f is not None else ""
        return ""

    def _get_func(self, fid: int):
        fm = self._fm()
        if fm is None:
            return None
        try:
            return fm.get(fid)
        except Exception:
            return None

    def _folder_of_item(self, item) -> str:
        """Ziel-Ordnerpfad eines (Drop-)Items: Ordner→Pfad, Snap/Funktion→deren Ordner."""
        if item is None:
            return ""
        kind = item.data(0, _ROLE_KIND)
        ref = item.data(0, _ROLE_REF)
        if kind == "folder":
            return str(ref)
        if kind == "snap":
            lib = self._lib()
            snap = lib.get(ref) if lib is not None else None
            return snap.folder if snap is not None else ""
        if kind == "function":
            f = self._get_func(int(ref))
            return getattr(f, "folder", "") or "" if f is not None else ""
        return ""

    def _move_folder(self, src_path: str, dest_parent: str) -> bool:
        """Verschiebt den Ordner ``src_path`` unter ``dest_parent`` — zieht Snaps
        (ueber die Bibliothek) UND Funktionen (deren ``folder``-Attribut) mit.
        Liefert True bei Erfolg, False wenn der Zug ungueltig ist (in sich selbst /
        einen eigenen Unterordner) oder keine Bibliothek vorhanden ist."""
        src_path = (src_path or "").strip("/")
        if not src_path:
            return False
        lib = self._lib()
        if lib is None:
            return False
        new_path = lib.move_folder(src_path, dest_parent)
        if new_path is None:
            return False
        # Funktionen mitziehen (sie liegen nicht in der Snap-Bibliothek).
        prefix = src_path + "/"
        fm = self._fm()
        moved_func = False
        if fm is not None:
            try:
                funcs = list(fm.all())
            except Exception:
                funcs = []
            for f in funcs:
                fld = getattr(f, "folder", "") or ""
                if fld == src_path:
                    f.folder = new_path
                    moved_func = True
                elif fld.startswith(prefix):
                    f.folder = new_path + "/" + fld[len(prefix):]
                    moved_func = True
        # Eingeklappt-Zustand der betroffenen Pfade mit-umschreiben (kosmetisch).
        remapped: set[str] = set()
        for p in self._collapsed_folders:
            if p == src_path:
                remapped.add(new_path)
            elif p.startswith(prefix):
                remapped.add(new_path + "/" + p[len(prefix):])
            else:
                remapped.add(p)
        self._collapsed_folders = remapped
        self._save_collapsed_folders()
        if moved_func:
            self._emit_function_changed()
        self._refresh_tree()
        return True

    # â”€â”€ Aktionen â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _save_snap(self):
        if get_state is None:
            return
        lib = self._lib()
        if lib is None:
            return
        try:
            state = get_state()
            prog = state.programmer
            if not prog:
                QMessageBox.information(self, "Snap speichern",
                    "Programmer ist leer - nichts zu speichern.")
                return

            if scope_ohne_werte(state, prog):
                QMessageBox.information(self, "Snap speichern",
                                        KEINE_WERTE_IM_SCOPE)
                return
            dlg = ChannelSelectDialog(prog, self, **_scope(state))
            with dialog_hilfe.offen(dlg):
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                filtered = dlg.filter_programmer(prog)
                if not filtered:
                    QMessageBox.information(self, "Snap speichern",
                        "Keine Kanäle ausgewählt.")
                    return

                name, ok = QInputDialog.getText(self, "Snap speichern", "Name:")
                if not ok or not name.strip():
                    return

                lib.add_snap(name.strip(), self._target_folder(), filtered)
                self._refresh_tree()
        except Exception as e:
            QMessageBox.warning(self, "Fehler", str(e))

    def _new_folder(self):
        lib = self._lib()
        if lib is None:
            return
        name, ok = QInputDialog.getText(self, "Neuer Ordner", "Ordner-Name:")
        if not ok or not name.strip():
            return
        parent = self._target_folder()
        leaf = name.strip().strip("/")
        path = f"{parent}/{leaf}" if parent else leaf
        lib.add_folder(path)
        self._refresh_tree()

    def _apply_selected(self):
        ref, kind = self._selected()
        if kind == "snap" and ref is not None:
            self._apply_snap(int(ref))
        elif kind == "function" and ref is not None:
            # UI-123 (A-09): starten, nie stoppen (Pruefung: kein Live-Aus
            # durch einen versehentlichen zweiten Tipp)
            fm = self._fm()
            try:
                laeuft = bool(fm is not None and fm.is_running(int(ref)))
            except Exception:
                laeuft = False
            if not laeuft:
                self._start_function(int(ref))

    def _apply_snap(self, sid: int):
        if get_state is None:
            return
        lib = self._lib()
        snap = lib.get(sid) if lib is not None else None
        if snap is None:
            return
        try:
            state = get_state()
            # FM-52: ein Snap-Abruf = EIN Schritt im Programmer-Verlauf.
            from src.core.programmer_verlauf import schritt
            with schritt(state, f"Snap {getattr(snap, 'name', '')}".strip()):
                for fid, attrs in snap.values.items():
                    for attr, val in attrs.items():
                        state.set_programmer_value(int(fid), attr, int(val))
        except Exception as e:
            QMessageBox.warning(self, "Fehler beim Anwenden", str(e))

    def _new_empty_chaser(self):
        """Leeren Chaser anlegen und im Editor-Overlay oeffnen — dort wird er ueber
        den Inline-Funktions-Picker zusammengebaut (Fall: <2 Snaps markiert)."""
        try:
            from src.core.engine.function_manager import get_function_manager
            chaser = get_function_manager().new_chaser("Neuer Chase")
        except Exception as e:
            QMessageBox.warning(self, "Chase erstellen", f"Konnte keinen Chase anlegen: {e}")
            return
        try:   # in den aktuellen Ziel-Ordner legen, falls unterstuetzt
            folder = self._target_folder()
            if folder and hasattr(chaser, "folder"):
                chaser.folder = folder
        except Exception:
            pass
        try:
            from src.ui.views.function_manager_view import create_function_editor
            editor = create_function_editor(chaser)
        except Exception as e:
            QMessageBox.warning(self, "Chase bearbeiten", f"Editor nicht verfügbar: {e}")
            self._refresh_tree()
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Chase bearbeiten: {getattr(chaser, 'name', '')}")
        dlg.resize(720, 600)
        lay = QVBoxLayout(dlg)
        lay.addWidget(editor)
        dialog_hilfe.ausfuehren(dlg)
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.FUNCTION_CHANGED, {"id": getattr(chaser, "id", None)})
        except Exception:
            pass
        self._refresh_tree()

    def _new_layered_effect(self):
        """FM-79: leeren Layered-Effekt fuer die im Programmer gewaehlten Geraete
        anlegen (Ziel wie die Engine es vorgibt, ``new_layered_effect``) und im
        Editor oeffnen — wie „Bearbeiten". Ohne Auswahl: Hinweis, nichts
        angelegt (ein Effekt ohne Geraete wirkt nicht).

        FM-86: die Geraete kommen in AUSWAHL-Reihenfolge (``selected_fids``),
        bewusst nicht sortiert — wie EFX, Faecher und Matrix. Der Effekt
        verteilt seine Phase ueber den Index je Geraet; wer 4, 3, 2, 1 waehlt,
        will den Lauf rueckwaerts. Auswahlwege ohne Klick-Reihenfolge (Rahmen
        auf der 2D-Buehne) liefern Geraetenummer-Reihenfolge."""
        titel = "Layered-Effekt anlegen"
        fids: list[int] = []
        try:
            if get_state is not None:
                fids = [int(f) for f in get_state().auswahl_ziel_fids()]
        except Exception as e:
            print(f"[snap_file_panel] Auswahl nicht lesbar: {e}")
        if not fids:
            QMessageBox.information(
                self, titel,
                "Keine Geräte gewählt — erst im Programmer Geräte wählen, "
                "dann „Layer +“.")
            return
        fm = self._fm()
        if fm is None:
            return
        try:
            effekt = fm.new_layered_effect()
        except Exception as e:
            QMessageBox.warning(self, titel, f"Konnte keinen Layered-Effekt anlegen: {e}")
            return
        effekt.fixture_ids = fids
        try:   # in den aktuellen Ziel-Ordner legen (wie „Chase +")
            folder = self._target_folder()
            if folder:
                effekt.folder = folder
        except Exception:
            pass
        self._emit_function_changed()
        self._refresh_tree()
        self._edit_function(int(effekt.id))

    def _create_chase_from_selection(self):
        snap_ids = self._selected_snap_ids()
        if len(snap_ids) < 2:
            # Keine/eine Auswahl -> leeren Chaser anlegen + im Editor oeffnen
            # (dort Inline-Funktions-Picker), statt nur eine Hinweis-Box zu zeigen.
            self._new_empty_chaser()
            return

        dlg = ChaseCreateDialog(parent=self)
        with dialog_hilfe.offen(dlg):
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            opts = dlg.values()

            lib = self._lib()
            snap_payloads: list[tuple[str, dict]] = []
            for sid in snap_ids:
                snap = lib.get(sid) if lib is not None else None
                if snap is None or not snap.values:
                    continue
                values = {str(fid): attrs for fid, attrs in snap.values.items()}
                snap_payloads.append((snap.name, values))
            if len(snap_payloads) < 2:
                QMessageBox.warning(
                    self,
                    "Chase erstellen",
                    "Zu wenige gültige Snaps gefunden (mindestens 2 mit Werten nötig).",
                )
                return

            try:
                from src.core.engine.function import RunOrder, Direction
                from src.core.engine.function_manager import get_function_manager
                from src.core.engine.sequence import SequenceStep
            except Exception as e:
                QMessageBox.warning(self, "Chase erstellen", f"Engine-Import fehlgeschlagen: {e}")
                return

            fm = get_function_manager()
            seq = fm.new_sequence(opts["name"])
            seq.speed = float(opts["speed"])
            try:
                seq.run_order = RunOrder(str(opts["order"]))
            except Exception:
                seq.run_order = RunOrder.Loop
            try:
                seq.direction = Direction(str(opts["direction"]))
            except Exception:
                seq.direction = Direction.Forward

            bound: set[int] = set()
            for snap_name, snap_values in snap_payloads:
                for fid_str in snap_values.keys():
                    try:
                        bound.add(int(fid_str))
                    except Exception:
                        continue
                seq.steps.append(
                    SequenceStep(
                        values=snap_values,
                        fade_in=float(opts["fade_in"]),
                        hold=float(opts["hold"]),
                        fade_out=float(opts["fade_out"]),
                        note=snap_name,
                    )
                )
            seq.bound_fixtures = sorted(bound)

            try:
                from src.core.sync import get_sync, SyncEvent
                sync = get_sync()
                sync.emit(SyncEvent.FUNCTION_CHANGED, {"id": seq.id})
                sync.emit(SyncEvent.REFRESH_ALL, None)
            except Exception:
                pass

            QMessageBox.information(
                self,
                "Chase erstellt",
                (
                    f"Sequence '{seq.name}' erstellt.\n"
                    f"Funktions-ID: {seq.id}\n"
                    f"Schritte: {len(seq.steps)}\n\n"
                    "Virtuelle Konsole – Tipp:\n"
                    "Im Button-Dialog Aktion 'FunctionToggle' wählen und die Funktion\n"
                    "im Dropdown 'Funktion/Chase (Name)' direkt nach Namen auswählen.\n"
                    "Beim SpeedDial dieselbe Funktion im Namens-Dropdown wählen\n"
                    "(Target wird automatisch auf 'Function' gesetzt)."
                ),
            )

    def _create_scene_from_selection(self):
        """UXT-03: markierte Snaps in wiederverwendbare **Szenen**-Funktionen
        wandeln (Brücke Snap→Szene). Anders als „Chase aus Auswahl" entsteht je
        Snap EINE Szene, die im Chaser-Editor als Schritt (Funktions-Picker)
        wählbar ist — der bisher fehlende Weg von „schöne Farben gespeichert" zu
        „Baustein für einen Chaser"."""
        snap_ids = self._selected_snap_ids()
        if not snap_ids:
            return
        lib = self._lib()
        fm = self._fm()
        if lib is None or fm is None or get_state is None:
            QMessageBox.warning(self, "Snap → Szene",
                                "Bibliothek/Funktionsmanager nicht verfügbar.")
            return
        try:
            from src.ui.views.programmer_view import programmer_to_scene_values
            fixtures = get_state().get_patched_fixtures()
        except Exception as e:
            QMessageBox.warning(self, "Snap → Szene",
                                f"Konnte Szene nicht anlegen: {e}")
            return

        created, skipped, last_id = 0, 0, None
        for sid in snap_ids:
            snap = lib.get(sid)
            if snap is None or not snap.values:
                skipped += 1
                continue
            # snap.values == {fid: {attr: val}} == das filtered_programmer-Format.
            values = programmer_to_scene_values(snap.values, fixtures)
            if not values:
                skipped += 1                 # keine gepatchten Kanäle mehr
                continue
            scene = fm.new_scene(f"{snap.name} (Szene)")
            for fid, ch, val in values:
                scene.set_value(fid, ch, val)
            created += 1
            last_id = scene.id

        if created:
            try:
                from src.core.sync import get_sync, SyncEvent
                sync = get_sync()
                if last_id is not None:
                    sync.emit(SyncEvent.FUNCTION_CHANGED, {"id": last_id})
                sync.emit(SyncEvent.REFRESH_ALL, None)
            except Exception:
                pass
        self._safe_refresh()

        if not created:
            QMessageBox.warning(
                self, "Snap → Szene",
                "Keine Szene erstellt — die Snaps hatten keine gepatchten "
                "Kanäle (evtl. nach Re-Patch?).")
            return
        msg = (f"{created} Szene(n) angelegt — im Chaser-Editor per "
               "'+ Hinzufügen' als Schritt wählbar.")
        if skipped:
            msg += f"\n{skipped} Snap(s) übersprungen (leer / nicht gepatcht)."
        QMessageBox.information(self, "Snap → Szene", msg)

    def _delete_selected(self):
        ref, kind = self._selected()
        if ref is None or not kind:
            return
        lib = self._lib()
        if lib is None:
            return
        if kind == "folder":
            # Snaps im Ordner werden gelöscht; Funktionen werden zur Sicherheit
            # in den Elternordner verschoben (nie still gelöscht — sie können in
            # Playback/VC referenziert sein).
            path = str(ref)
            n_funcs = self._move_functions_up(path, dry_run=True)
            extra = (f"\n{n_funcs} Funktion(en) darin werden in den übergeordneten "
                     f"Ordner verschoben (nicht gelöscht)." if n_funcs else "")
            reply = QMessageBox.question(self, "Ordner löschen",
                f"Ordner '{path.rsplit('/', 1)[-1]}' und alle enthaltenen Snaps "
                f"wirklich löschen?{extra}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self._move_functions_up(path, dry_run=False)
                lib.remove_folder(path)
                self._refresh_tree()
        elif kind == "function":
            f = self._get_func(int(ref))
            display = getattr(f, "name", str(ref)) if f is not None else str(ref)
            reply = QMessageBox.question(self, "Funktion löschen",
                f"Funktion '{display}' wirklich löschen?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                fm = self._fm()
                if fm is not None:
                    fm.remove(int(ref))
                self._emit_function_changed()
                self._refresh_tree()
        else:
            snap = lib.get(int(ref))
            display = snap.name if snap is not None else str(ref)
            reply = QMessageBox.question(self, "Snap löschen",
                f"Snap '{display}' wirklich löschen?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                lib.remove_snap(int(ref))
                self._refresh_tree()

    def _on_selection_highlight(self):
        """VC: hebt beim Auswaehlen von Effekt(en) im Bibliotheks-Baum alle
        VC-Widgets hervor, die diese Effekte steuern. Nur wirksam, wenn das Panel
        an einen VC-Canvas gekoppelt ist (sonst No-op, z. B. im Programmer)."""
        canvas = getattr(self, "_canvas", None)
        if canvas is None or not hasattr(canvas, "highlight_effects"):
            return
        fids: list[int] = []
        for item in self._tree.selectedItems():
            if item.data(0, _ROLE_KIND) == "function":
                try:
                    fids.append(int(item.data(0, _ROLE_REF)))
                except (TypeError, ValueError):
                    pass
        try:
            canvas.highlight_effects(fids)
        except Exception:
            pass

    def _on_double_click(self, item: QTreeWidgetItem, _col: int):
        kind = item.data(0, _ROLE_KIND)
        ref = item.data(0, _ROLE_REF)
        if kind == "snap":
            self._apply_snap(int(ref))
        elif kind == "function":
            self._toggle_function(int(ref))

    def _add_move_menu(self, menu: QMenu):
        """Untermenü „In Ordner verschieben" für das aktuell gewählte Item."""
        move_menu = menu.addMenu("In Ordner verschieben")
        act_root = move_menu.addAction("(Stammordner)")
        act_root.triggered.connect(lambda: self._move_to(""))
        folders = self._collect_folders()
        if folders:
            move_menu.addSeparator()
        for display, fpath in folders:
            act = move_menu.addAction(display)
            act.triggered.connect(lambda checked, p=fpath: self._move_to(p))

    def set_canvas(self, canvas):
        """Hinterlegt das VC-Canvas (fuer „Auf VC-Taste legen" im Kontextmenue)."""
        self._canvas = canvas

    def _add_vc_assign_action(self, menu: QMenu, kind: str, ref):
        """Fuegt im VC-Modus „➡ Auf VC-Taste legen" hinzu (Klick-Alternative zum Ziehen)."""
        if not self._drag_to_canvas or self._canvas is None or ref is None:
            return
        if kind == "snap":
            act = menu.addAction("➡ Auf VC-Taste legen")
            act.triggered.connect(lambda: self._canvas.start_snap_assign(int(ref)))
            menu.addSeparator()
        elif kind == "function":
            act = menu.addAction("➡ Auf VC-Taste legen")
            act.triggered.connect(lambda: self._canvas.start_function_assign(int(ref)))
            menu.addSeparator()

    def _context_menu(self, _pos):
        ref, kind = self._selected()
        menu = QMenu(self)
        if kind == "snap":
            self._add_vc_assign_action(menu, kind, ref)
            menu.addAction("Bearbeiten...").triggered.connect(
                lambda: self._edit_snap(int(ref)))
            menu.addAction("Anwenden").triggered.connect(self._apply_selected)
            menu.addAction("Chase aus Auswahl erstellen").triggered.connect(
                self._create_chase_from_selection
            )
            menu.addAction("Als Szene(n) übernehmen").triggered.connect(
                self._create_scene_from_selection
            )
            menu.addSeparator()
            menu.addAction("Umbenennen...").triggered.connect(self._rename_selected)
            self._add_move_menu(menu)
            menu.addSeparator()
            menu.addAction("Löschen").triggered.connect(self._delete_selected)
        elif kind == "function":
            self._add_vc_assign_action(menu, kind, ref)
            fm = self._fm()
            running = fm.is_running(int(ref)) if fm is not None else False
            if running:
                menu.addAction("Stop").triggered.connect(
                    lambda: self._stop_function(int(ref)))
            else:
                menu.addAction("Start").triggered.connect(
                    lambda: self._start_function(int(ref)))
            menu.addAction("Bearbeiten...").triggered.connect(
                lambda: self._edit_function(int(ref)))
            menu.addAction("🎹 MIDI lernen (Pad/Fader drücken)").triggered.connect(
                lambda: self._learn_midi_for_function(int(ref)))
            menu.addSeparator()
            menu.addAction("Umbenennen...").triggered.connect(self._rename_selected)
            self._add_move_menu(menu)
            menu.addSeparator()
            menu.addAction("Löschen").triggered.connect(self._delete_selected)
        elif kind == "folder":
            menu.addAction("Unterordner erstellen").triggered.connect(self._new_folder)
            menu.addAction("Layered-Effekt anlegen").triggered.connect(
                self._new_layered_effect)
            menu.addAction("Umbenennen...").triggered.connect(self._rename_selected)
            menu.addSeparator()
            menu.addAction("Ordner löschen").triggered.connect(self._delete_selected)
        else:
            menu.addAction("Snap speichern").triggered.connect(self._save_snap)
            menu.addAction("Ordner erstellen").triggered.connect(self._new_folder)
            menu.addAction("Layered-Effekt anlegen").triggered.connect(
                self._new_layered_effect)
        if not menu.isEmpty():
            menu.exec(QCursor.pos())

    # â”€â”€ Ordner-/Snap-Aktionen â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _collect_folders(self) -> list[tuple[str, str]]:
        """Alle Ordner als (Anzeigename, Ordnerpfad)-Paare (Snaps ∪ Funktionen)."""
        return [
            (path.replace("/", " / "), path)
            for path in sorted(self._all_folders(), key=str.lower)
        ]

    def _rename_selected(self):
        ref, kind = self._selected()
        if ref is None or kind not in ("snap", "function", "folder"):
            return
        lib = self._lib()
        if lib is None:
            return
        if kind == "snap":
            snap = lib.get(int(ref))
            old_name = snap.name if snap is not None else ""
        elif kind == "function":
            f = self._get_func(int(ref))
            old_name = getattr(f, "name", "") if f is not None else ""
        else:
            old_name = str(ref).rsplit("/", 1)[-1]
        new_name, ok = QInputDialog.getText(
            self, "Umbenennen", "Neuer Name:", text=old_name
        )
        if not ok or not new_name.strip():
            return
        if kind == "snap":
            lib.rename_snap(int(ref), new_name.strip())
        elif kind == "function":
            f = self._get_func(int(ref))
            if f is not None:
                f.name = new_name.strip()
            self._emit_function_changed()
        else:
            # Ordner: Snap-Seite umbenennen, dann Funktions-Ordner mitziehen.
            new_path = lib.rename_folder(str(ref), new_name.strip())
            if new_path:
                self._rewrite_function_folders(str(ref), new_path)
            self._emit_function_changed()
        self._refresh_tree()

    def _move_to(self, dest_folder: str):
        ref, kind = self._selected()
        if ref is None:
            return
        if kind == "snap":
            lib = self._lib()
            if lib is not None:
                lib.move_snap(int(ref), dest_folder or "")
        elif kind == "function":
            f = self._get_func(int(ref))
            if f is not None:
                f.folder = dest_folder or ""
            self._emit_function_changed()
        else:
            return
        self._refresh_tree()

    # â”€â”€ Funktions-Aktionen â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _toggle_function(self, fid: int):
        fm = self._fm()
        if fm is None:
            return
        try:
            if fm.is_running(fid):
                fm.stop(fid)
            else:
                fm.start(fid)
        except Exception as e:
            print(f"[snap_file_panel] toggle function error: {e}")
        self._update_running()

    def _start_function(self, fid: int):
        fm = self._fm()
        if fm is not None:
            try:
                fm.start(fid)
            except Exception as e:
                print(f"[snap_file_panel] start function error: {e}")
        self._update_running()

    def _stop_function(self, fid: int):
        fm = self._fm()
        if fm is not None:
            try:
                fm.stop(fid)
            except Exception as e:
                print(f"[snap_file_panel] stop function error: {e}")
        self._update_running()

    def _learn_midi_for_function(self, fid: int):
        """Legt die Funktion live auf ein MIDI-Pad/-Fader (aus dem Funktions-Browser
        portiert, damit das Feature nach Auflösung des Funktionen-Tabs erhalten bleibt)."""
        f = self._get_func(fid)
        if f is None:
            return
        try:
            from src.core.app_state import get_state
            mapper = get_state().midi_mapper
        except Exception:
            mapper = None
        if mapper is None:
            QMessageBox.warning(self, "MIDI lernen",
                                "Kein MIDI-Mapper verfügbar (MIDI nicht initialisiert).")
            return
        self._learn_fid = int(fid)
        self._learn_name = f.name
        box = QMessageBox(self)
        box.setWindowTitle("MIDI lernen")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(f'Drücke jetzt das Pad / den Fader für\n„{f.name}" …')
        box.setStandardButtons(QMessageBox.StandardButton.Cancel)
        box.buttonClicked.connect(weak_slot(self._cancel_learn))
        self._learn_box = box
        mapper.start_learn(self._on_midi_learned)
        box.show()

    def _cancel_learn(self):
        try:
            from src.core.app_state import get_state
            mapper = get_state().midi_mapper
            if mapper is not None:
                mapper.stop_learn()
        except Exception:
            pass
        self._learn_fid = None
        self._learn_box = None

    def _on_midi_learned(self, msg):
        # Läuft im MIDI-Thread → thread-sicher in den UI-Thread marshallen.
        self._midi_learned_sig.emit(msg)

    def _apply_learned_midi(self, msg):
        box = self._learn_box
        self._learn_box = None
        if box is not None:
            try:
                box.close()
            except Exception:
                pass
        fid = self._learn_fid
        self._learn_fid = None
        if fid is None:
            return
        try:
            from src.core.app_state import get_state
            from src.core.midi.midi_mapper import MidiMapping, MidiOutFeedback
            mapper = get_state().midi_mapper
            if mapper is None:
                return
            is_cc = (msg.msg_type == "cc")
            # Vorhandene Bindung auf demselben Bedienelement entfernen.
            existing = mapper.get_mappings()
            for i in range(len(existing) - 1, -1, -1):
                m = existing[i]
                same_type = (m.msg_type == "cc") == is_cc
                if (same_type and int(m.channel) == int(msg.channel)
                        and int(m.data1) == int(msg.data1)):
                    mapper.remove_mapping(i)
            mapping = MidiMapping(
                name=f"Funktion: {self._learn_name}",
                msg_type="cc" if is_cc else "note_on",
                channel=int(msg.channel),
                data1=int(msg.data1),
                target_id=f"function:{int(fid)}",
                button_mode="toggle",
                port_filter=getattr(msg, "port_name", "") or "",
                midi_out=MidiOutFeedback(message_type="cc" if is_cc else "note"),
            )
            mapper.add_mapping(mapping)
            from src.core.paths import user_data_file
            mapper.save(user_data_file("midi_mappings.json"))
            kind = "CC" if is_cc else "Note"
            QMessageBox.information(
                self, "MIDI gelernt",
                f'„{self._learn_name}" liegt jetzt auf {kind} {int(msg.data1)} '
                f'(Kanal {int(msg.channel)}).')
        except Exception as e:
            QMessageBox.warning(self, "MIDI lernen", f"Fehler: {e}")

    def _edit_snap(self, sid: int):
        """Snap-Editor-Overlay oeffnen (Liste der programmierten Kanaele bearbeiten)."""
        lib = self._lib()
        snap = lib.get(int(sid)) if lib is not None else None
        if snap is None:
            return
        try:
            from src.ui.views.snap_editor import SnapEditor
            editor = SnapEditor(snap)
        except Exception as e:
            QMessageBox.warning(self, "Bearbeiten", f"Editor nicht verfügbar: {e}")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Snap bearbeiten: {getattr(snap, 'name', '')}")
        dlg.resize(640, 480)
        lay = QVBoxLayout(dlg)
        lay.addWidget(editor)
        dialog_hilfe.ausfuehren(dlg)
        self._refresh_tree()

    def _edit_function(self, fid: int):
        f = self._get_func(fid)
        if f is None:
            return
        try:
            from src.ui.views.function_manager_view import create_function_editor
            editor = create_function_editor(f)
        except Exception as e:
            QMessageBox.warning(self, "Bearbeiten", f"Editor nicht verfügbar: {e}")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Bearbeiten: {getattr(f, 'name', '')}")
        dlg.resize(720, 560)
        v = QVBoxLayout(dlg)
        v.addWidget(editor)
        btn = QPushButton("Schließen")
        btn.clicked.connect(dlg.accept)
        v.addWidget(btn)
        dialog_hilfe.ausfuehren(dlg)
        self._emit_function_changed()
        self._refresh_tree()

    # â”€â”€ Ordner ↔ Funktionen ────────────────────────────────────────────────────

    def _rewrite_function_folders(self, old_path: str, new_path: str):
        """Zieht Funktions-Ordner beim Ordner-Umbenennen mit (inkl. Unterordner)."""
        fm = self._fm()
        if fm is None:
            return
        prefix = old_path + "/"
        for f in fm.all():
            fp = getattr(f, "folder", "") or ""
            if fp == old_path:
                f.folder = new_path
            elif fp.startswith(prefix):
                f.folder = new_path + "/" + fp[len(prefix):]

    def _move_functions_up(self, folder: str, dry_run: bool) -> int:
        """Verschiebt Funktionen aus folder (+ Unterordnern) in dessen Elternordner.
        Mit dry_run=True wird nur gezählt. Gibt die Anzahl betroffener Funktionen."""
        fm = self._fm()
        if fm is None:
            return 0
        parent = folder.rsplit("/", 1)[0] if "/" in folder else ""
        prefix = folder + "/"
        count = 0
        for f in fm.all():
            fp = getattr(f, "folder", "") or ""
            if fp == folder or fp.startswith(prefix):
                count += 1
                if not dry_run:
                    f.folder = parent
        return count

    def _emit_function_changed(self):
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.FUNCTION_CHANGED, None)
        except Exception:
            pass




