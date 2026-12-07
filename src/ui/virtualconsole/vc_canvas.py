"""VCCanvas — Free-form layout surface for all VC widgets."""
from __future__ import annotations
import json
import time
from PySide6.QtWidgets import (QWidget, QScrollArea, QMenu, QFileDialog,
                                QMessageBox, QInputDialog, QSizePolicy)
from PySide6.QtCore import Qt, QEvent, QPoint, QRect, QSize, Signal, QTimer
from PySide6.QtGui import QPainter, QColor, QAction, QPen

from .vc_widget import VCWidget, KENNUNG_FELD
from src.ui.widgets.ueberschneidung_hinweis import belegung_geaendert   # ENG-41
from src.core import undo as _verlauf      # UI-93: gemeinsame Schrittnummern
from src.ui.ziehen_scrollen import FingerHalten, ist_touch   # UI-117
from src.ui.abbau import abbau_still


WIDGET_REGISTRY: dict[str, type] = {}

def _register():
    from .vc_button   import VCButton
    from .vc_slider   import VCSlider
    from .vc_xypad    import VCXYPad
    from .vc_raumpad  import VCRaumPad
    from .vc_pixelraster import VCPixelraster
    from .vc_label    import VCLabel
    from .vc_cuelist  import VCCueList
    from .vc_speedial import VCSpeedDial
    from .vc_frame    import VCFrame
    from .vc_color    import VCColor
    from .vc_encoder  import VCEncoder
    from .vc_color_list import VCColorList
    from .vc_song_info import VCSongInfo
    from .vc_bpm_display import VCBpmDisplay
    from .vc_bus_selector import VCBusSelector
    from .vc_tempo_bus_controller import VCTempoBusController
    from .vc_effect_colors import VCEffectColors
    from .vc_stepper import VCStepper
    from .vc_effect_editor import VCEffectEditor
    from .vc_effect_display import VCEffectDisplay
    from .vc_multi_live_editor import VCMultiLiveEditor
    from .vc_clip_launcher import VCClipLauncher
    WIDGET_REGISTRY.update({
        "VCButton":   VCButton,
        "VCSlider":   VCSlider,
        "VCXYPad":    VCXYPad,
        "VCRaumPad":  VCRaumPad,       # UI-127
        "VCPixelraster": VCPixelraster,  # VCB-51
        "VCLabel":    VCLabel,
        "VCCueList":  VCCueList,
        "VCSpeedDial":VCSpeedDial,
        "VCEncoder":  VCEncoder,
        "VCStepper":  VCStepper,
        "VCColor":    VCColor,
        "VCColorList":VCColorList,
        "VCSongInfo": VCSongInfo,
        "VCBpmDisplay": VCBpmDisplay,
        "VCBusSelector": VCBusSelector,
        "VCTempoBusController": VCTempoBusController,
        "VCEffectColors": VCEffectColors,
        "VCFrame":    VCFrame,
        "VCEffectEditor": VCEffectEditor,
        "VCEffectDisplay": VCEffectDisplay,
        "VCMultiLiveEditor": VCMultiLiveEditor,
        "VCClipLauncher": VCClipLauncher,   # VJ-11
    })

_register()


#: VCB-52: deutsche Namen fuer die Menues „Hinzufügen" (Flaeche) und „Widget
#: hinzufügen" (Rahmen) — dieselben Woerter wie die Werkzeugleiste.
MENUE_NAMEN: dict[str, str] = {
    "VCButton": "Button", "VCSlider": "Fader", "VCXYPad": "XY Pad",
    "VCRaumPad": "Raum-Pad", "VCPixelraster": "Pixelraster",
    "VCLabel": "Label", "VCCueList": "Cueliste", "VCSpeedDial": "SpeedDial",
    "VCEncoder": "Encoder", "VCStepper": "Schrittzähler", "VCColor": "Farbe",
    "VCColorList": "Chase-Liste", "VCSongInfo": "Musik", "VCBpmDisplay": "BPM",
    "VCBusSelector": "Tempo-Bus", "VCTempoBusController": "Tempo-Controller",
    "VCEffectColors": "Effekt-Farben", "VCFrame": "Frame",
    "VCEffectEditor": "Effekt-Box", "VCEffectDisplay": "Effekt-Vorschau",
    "VCMultiLiveEditor": "Live-Edit", "VCClipLauncher": "Clip-Launcher",
}


def menue_name(wtype: str) -> str:
    """Anzeigename eines Widget-Typs im Hinzufuegen-Menue (VCB-52)."""
    return MENUE_NAMEN.get(wtype, wtype.replace("VC", ""))


def freie_stelle(eltern, groesse: QSize, wunsch: QPoint, bereich: QRect,
                 ohne=None, raster: int = 8) -> QPoint:
    """VCB-52: Stelle fuer ein neues Element der Groesse ``groesse``, die kein
    sichtbares Geschwister-Element in ``eltern`` ueberdeckt. Ist ``wunsch``
    frei, bleibt es dort; sonst die naechstgelegene freie Rasterstelle in
    ``bereich``; ist dort nichts frei, unter allen vorhandenen Elementen."""
    andere = [o.geometry().adjusted(-2, -2, 2, 2)
              for o in eltern.findChildren(
                  VCWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
              if o is not ohne and not o.isHidden()]

    def frei(pt: QPoint) -> bool:
        r = QRect(pt, groesse)
        return not any(r.intersects(a) for a in andere)

    if frei(wunsch):
        return wunsch
    schritt = max(4, raster * 2)
    best, best_d = None, None
    y = bereich.top()
    while y + groesse.height() <= bereich.bottom() + 1:
        x = bereich.left()
        while x + groesse.width() <= bereich.right() + 1:
            pt = QPoint(x, y)
            if frei(pt):
                d = (x - wunsch.x()) ** 2 + (y - wunsch.y()) ** 2
                if best_d is None or d < best_d:
                    best, best_d = pt, d
            x += schritt
        y += schritt
    if best is not None:
        return best
    unten = max((a.bottom() for a in andere), default=bereich.top())
    y = ((unten + raster) // raster + 1) * raster
    return QPoint(bereich.left(), y)


def _lebt(obj) -> bool:
    """UI-126: lebt das C++-Objekt noch?"""
    try:
        import shiboken6
        return shiboken6.isValid(obj)
    except Exception:
        return obj is not None


class _DragTargetOverlay(QWidget):
    """Transientes Overlay fuers Drag-Feedback: zeichnet einen farbigen Rahmen
    ueber dem Widget, ueber das gerade ein Effekt gezogen wird.
      gruen (#22c55e) = der Effekt bindet hier (gueltiges Ziel),
      rot  (#ef4444) = dieses Widget nimmt den Effekt nicht an.
    ``WA_TransparentForMouseEvents`` haelt es aus jedem Hit-Test heraus — weder
    ``childAt`` (Drop-Ziel-Suche) noch der Drop selbst sehen das Overlay, und es
    faengt keine Maus-/Drag-Events ab."""

    def __init__(self, parent):
        super().__init__(parent)
        self._valid = True
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hide()

    def show_over(self, rect: QRect, valid: bool):
        self._valid = bool(valid)
        self.setGeometry(rect)
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        col = QColor("#22c55e") if self._valid else QColor("#ef4444")
        fill = QColor(col)
        fill.setAlpha(40)
        r = self.rect().adjusted(1, 1, -2, -2)
        p.setPen(QPen(col, 2))
        p.setBrush(fill)
        p.drawRoundedRect(r, 6, 6)


class VCCanvas(QWidget):
    """The free-form canvas. Widgets are placed as direct children."""

    GRID = 8

    # Signale nach außen (für VirtualConsoleView)
    midi_learn_done = Signal()          # MIDI-Learn für Button abgeschlossen
    snapshot_assign_done = Signal()     # Snapshot-Assign abgeschlossen
    function_assign_done = Signal()     # Funktions-Assign abgeschlossen
    snap_assign_done = Signal()         # Bibliothek-Snap-Assign abgeschlossen
    bank_changed = Signal(int)          # aktive Bank (0-basiert) gewechselt
    geloeste_baenke_geaendert = Signal()  # VCB-45: Bank geloest/angedockt
    widget_selected = Signal(object)    # VC-Widget gewaehlt (None = Auswahl aufgehoben) -> Inspector-Panel
    auswahl_geaendert = Signal(list)    # UI-126: alle gewaehlten Widgets (Mehrfachauswahl)
    handy_seiten_changed = Signal()     # WEB-09: Handy-Seiten geaendert (Editor/Seitenleiste)
    handy_seite_gewaehlt = Signal(int)  # WEB-10: in der Seitenleiste gezeigte Handy-Seite
    handy_abgelegt = Signal(str)        # WEB-10: Widget (Kennung) auf eine Handy-Seite gelegt
    # Intern: MIDI aus dem Dispatch-Thread thread-sicher in den UI-Thread holen
    _midi_received = Signal(object)
    # Intern: Page/Bank-Wechsel der Engine (kann aus MIDI-Thread kommen)
    _bank_change_sig = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._edit_mode = False
        # UI-96: Kiosk-Modus — kein Bearbeiten, keine Zuweisungs-/Lern-Modi.
        self._kiosk = False
        self._snap_to_grid = False
        self._active_bank = 0
        # VCB-45 Schritt 3: geloeste Baenke (Bank -> BankFenster). Die Fenster
        # haengen als Qt-Fenster an der Flaeche (bleiben im Objektbaum), s.
        # vc_bank_fenster.py. Arbeitsplatz-Zustand, nicht Teil der Show.
        self._geloeste_baenke: dict = {}
        # Beim Wechsel in den Bearbeiten-Modus vorlaeufig angedockte Baenke.
        self._bearbeiten_angedockt: list[int] = []
        # Undo/Redo: Snapshot-Verlauf der VC-Layouts (Hinzufuegen/Loeschen/…).
        self._undo_stack: list[dict] = []
        self._redo_stack: list[dict] = []
        # UI-93: Platz jedes Eintrags im gemeinsamen Verlauf (src/core/undo.py),
        # gleich lang wie die Stapel. Undo: Schrittnummer. Redo: (Ruecknahme-
        # Marke, Schrittnummer) — die Schrittnummer kehrt beim Wiederholen
        # auf den Undo-Stapel zurueck.
        self._undo_marken: list[int] = []
        self._redo_marken: list[tuple[int, int]] = []
        self._restoring = False
        self._laedt_layout = False     # WEB-08: from_dict laeuft (Kennungen am Ende pruefen)
        # WEB-09: Handy-Seiten (Verknuepfungen auf Widgets), s. src/core/handy_seiten.py.
        # Teil des VC-Layouts — to_dict/from_dict und damit Show, Export und Undo.
        self._handy_seiten: dict = {"version": 1, "seiten": []}
        # WEB-10: die Seite, die die Seitenleiste gerade zeigt — dorthin legt
        # „Auf Handy-Konsole legen". Reiner Anzeigezustand, nicht in der Show.
        self._handy_seite_nr = 0
        # WEB-10: die Seitenleiste als Ablageziel beim Ziehen eines Widgets
        # (schwach gehalten; s. ``handy_ablageziel_setzen``).
        self._handy_ablageziel = None
        self.handy_seiten_changed.connect(self._handy_abzeichen_aktualisieren)
        self._UNDO_MAX = 50
        # Basis-Arbeitsflaeche. Die tatsaechliche Mindestgroesse waechst mit dem
        # Inhalt mit (siehe _update_content_extent) — sonst haette die
        # umgebende QScrollArea keinen Scrollweg zu Widgets, die auf einem
        # breiten Bildschirm jenseits von 1200 px abgelegt wurden.
        self.BASE_W = 1200
        self.BASE_H = 800
        self.setMinimumSize(QSize(self.BASE_W, self.BASE_H))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        # UI-117 (Touch-Audit B-03): auf der freien Flaeche scrollt ein Wisch
        # am Finger die VC (Spielbetrieb und Bearbeiten; Widgets bleiben, wo
        # sie sind). Ein Druck ins Leere wirkt am Finger erst beim Loslassen
        # eines Tipps (``_finger_leer``) — ein Wisch hebt weder die Auswahl
        # noch einen Zuweisungsmodus auf. Die Maus bleibt unveraendert.
        self.setProperty("ziehen_scrollen_finger", True)
        self._finger_leer = None
        # UI-126: Mehrfachauswahl. ``_mehrfach_an`` = Umschalter „Mehrfach"
        # (Finger: jeder Tipp nimmt dazu/heraus); ``_rahmen_*`` = Auswahlrahmen
        # der Maus auf der freien Flaeche.
        self._mehrfach_an = False
        self._rahmen_start = None
        self._rahmen_additiv = False
        self._rahmen = None
        self._bg = QColor("#0d1117")
        self.setAcceptDrops(True)

        # Drag-Feedback: Overlay, das beim Effekt-Drag das Ziel-Widget gruen
        # (bindet hier) bzw. rot (nimmt der Effekt nicht an) umrahmt. Lazy erzeugt.
        self._drag_overlay: _DragTargetOverlay | None = None
        self._drag_caps_fid: int | None = None   # gecachte Capabilities pro Drag
        self._drag_caps = None

        # MIDI-Learn-Modus
        self._midi_learn_btn = None       # VCButton das auf MIDI wartet

        # Snapshot-Assign-Modus
        self._assign_snapshot_index: int | None = None  # welcher Snap zugewiesen wird
        # Funktions-Assign-Modus (Effekt/Matrix/Scene auf VC-Button legen)
        self._assign_function_id: int | None = None
        # Bibliothek-Snap-Assign-Modus (Farbe/Look auf VC-Button legen)
        self._assign_snap_id: int | None = None
        self._awaiting_button_click_for: str | None = None

        # MIDI aus dem Dispatch-Thread sicher in den UI-Thread marshallen.
        # (Cross-Thread-Signal -> automatisch QueuedConnection -> _handle_midi laeuft im UI-Thread)
        self._midi_received.connect(self._handle_midi)
        self._bank_change_sig.connect(self.set_active_bank)
        # MIDI-18: Tasten-LEDs am Pult (VCButton.midi_led). Der Abgleich laeuft
        # nur, solange es eine solche Taste gibt (led_rueckmeldung_pruefen).
        self._led_spiegel = None
        # CDX-72: Beruehrungs-Note -> Zeitpunkt (Motorfader, bankunabhaengig).
        self._motor_beruehrt: dict[int, float] = {}
        # CDX-72 (Pruefung): Pitchbend-Kanal -> letzte Fader-Eingabe, fuer
        # Motorfader OHNE Beruehrungssensor (Hand schiebt beim Bankwechsel).
        self._motor_hand: dict[int, float] = {}
        self._led_timer = QTimer(self)
        self._led_timer.setInterval(150)
        self._led_timer.timeout.connect(self._led_abgleich)
        self._setup_midi()
        self._setup_keyboard()
        self._setup_engine_page()

    # ── MIDI ─────────────────────────────────────────────────────────────────

    def _setup_midi(self):
        self._mm = None
        try:
            from src.core.midi.midi_manager import get_midi_manager
            self._mm = get_midi_manager()
            self._mm.subscribe(self._on_midi_raw)
            # Beim Zerstoeren der Canvas zuverlaessig abmelden (sonst Leak +
            # MIDI-Dispatch auf bereits geloeschte Widgets → Crash/Doppeltrigger).
            self.destroyed.connect(lambda *_: self._teardown_midi())
        except Exception as e:
            print(f"[VCCanvas] MIDI-Subscribe-Fehler: {e}")
        # STAB-12 (Option B): dem Mapper unsere Widget-Bindungen abfragbar machen,
        # damit er beim globalen Learn cross-Ebene warnen kann (rein additiv).
        try:
            from src.core.midi import midi_mapper
            midi_mapper.register_vc_binding_provider(self.iter_midi_bindings)
        except Exception as e:
            print(f"[VCCanvas] MIDI-Konflikt-Provider-Fehler: {e}")

    def led_abschalten(self) -> None:
        """MIDI-18/CDX-72: alle Pult-LEDs dieser Konsole ausschalten und den
        Abgleich anhalten. Das Hauptfenster ruft das beim Beenden VOR
        ``close_all()`` — danach erreicht kein Note-Off mehr das Pult."""
        try:
            self._led_timer.stop()
        except (AttributeError, RuntimeError):
            pass
        spiegel = getattr(self, "_led_spiegel", None)
        if spiegel is not None:
            try:
                spiegel.alle_aus()
            except Exception:
                pass

    def _teardown_midi(self):
        # MIDI-18: angeschaltete Pult-LEDs nicht brennen lassen.
        self.led_abschalten()
        try:
            from src.core.midi import midi_mapper
            midi_mapper.unregister_vc_binding_provider(self.iter_midi_bindings)
        except Exception:
            pass
        mm = getattr(self, "_mm", None)
        if mm is not None:
            try:
                mm.unsubscribe(self._on_midi_raw)
            except Exception:
                pass
            self._mm = None

    def iter_midi_bindings(self) -> list[tuple]:
        """Aktuelle MIDI-Bindungen aller VC-Widgets als (label, msg_type,
        channel, data1). Fuer die Learn-Konflikt-Warnung des MidiMapper
        (STAB-12, Option B)."""
        out: list[tuple] = []
        try:
            widgets = self.findChildren(VCWidget)
        except RuntimeError:
            return out
        for w in widgets:
            getter = getattr(w, "current_midi_binding", None)
            if not callable(getter):
                continue
            try:
                binding = getter()
            except Exception:
                continue
            if not binding:
                continue
            msg_type, channel, data1 = binding
            label = getattr(w, "caption", "") or type(w).__name__
            out.append((label, msg_type, channel, data1))
        return out

    @abbau_still
    def closeEvent(self, event):
        self._teardown_midi()
        self._teardown_keyboard()
        super().closeEvent(event)

    # ── Keyboard-Hotkeys (Feature: Tasten in der VC patchen) ──────────────────
    #
    # Gleiche Architektur wie MIDI: ein zentraler App-Filter
    # (core/input/keyboard_hotkeys.py) liefert (seq, pressed) — die Canvas
    # verteilt an die Widgets der aktiven Bank. Textfelder/Modal-Dialoge
    # blockt bereits der Filter.

    def _setup_keyboard(self):
        self._kb = None
        try:
            from src.core.input.keyboard_hotkeys import get_keyboard_hotkeys
            self._kb = get_keyboard_hotkeys()
            self._kb.subscribe(self._on_hotkey)
            self.destroyed.connect(lambda *_: self._teardown_keyboard())
        except Exception as e:
            print(f"[VCCanvas] Keyboard-Subscribe-Fehler: {e}")

    def _teardown_keyboard(self):
        kb = getattr(self, "_kb", None)
        if kb is not None:
            try:
                kb.unsubscribe(self._on_hotkey)
            except Exception:
                pass
            self._kb = None

    def _on_hotkey(self, seq: str, pressed: bool) -> bool:
        """Hotkey an die Widgets der aktiven Bank verteilen (wie _handle_midi)."""
        if not self.isVisible():
            return False
        try:
            widgets = self.findChildren(VCWidget)
        except RuntimeError:
            self._teardown_keyboard()
            return False
        consumed = False
        for widget in widgets:
            if not self.on_active_bank(widget):
                continue
            try:
                if widget.handle_key(seq, pressed):
                    consumed = True
            except Exception as e:
                print(f"[VCCanvas] handle_key error: {e}")
        return consumed

    def key_binding_owners(self, seq: str, exclude=None) -> list[str]:
        """Captions aller Widgets, die `seq` bereits gebunden haben
        (Konfliktprüfung für den Tasten-Lern-Dialog)."""
        owners: list[str] = []
        if not seq:
            return owners
        try:
            widgets = self.findChildren(VCWidget)
        except RuntimeError:
            return owners
        for w in widgets:
            if w is exclude:
                continue
            try:
                if w.current_key_binding() == seq:
                    owners.append(w.caption or w.__class__.__name__)
            except Exception:
                continue
        return owners

    # ── Bank/Page (= Executor-Page der Engine) ────────────────────────────────

    def _setup_engine_page(self):
        """Koppelt die VC-Bank an die Executor-Page der Engine: ein Page-Wechsel
        (z.B. via APC-Page-Button) blendet die passenden VC-Widgets ein."""
        self._pe = None
        try:
            from src.core.app_state import get_state
            pe = getattr(get_state(), "playback_engine", None)
            if pe is not None:
                self._pe = pe
                self._active_bank = pe.current_page
                pe.subscribe_page(self._on_engine_page)
                self.destroyed.connect(lambda *_: self._teardown_engine_page())
        except Exception as e:
            print(f"[VCCanvas] Page-Subscribe-Fehler: {e}")

    def _teardown_engine_page(self):
        pe = getattr(self, "_pe", None)
        if pe is not None:
            try:
                pe.unsubscribe_page(self._on_engine_page)
            except Exception:
                pass
            self._pe = None

    def _on_engine_page(self, page_idx: int):
        # Kann aus dem MIDI-Thread kommen -> thread-sicher in den UI-Thread.
        self._bank_change_sig.emit(int(page_idx))

    def set_active_bank(self, b: int):
        b = max(0, min(9, int(b)))
        gewechselt = b != self._active_bank
        if gewechselt:
            self._release_held_widgets()
        self._active_bank = b
        self._apply_bank_visibility()
        if gewechselt:
            self._auswahl_unsichtbare_loesen()   # UI-132
        self._rearm_slider_pickup()    # Soft-Takeover: Fader nach Seitenwechsel neu armieren
        self.update()
        self.bank_changed.emit(b)

    def _auswahl_unsichtbare_loesen(self) -> None:
        """UI-132: Nach dem Bankwechsel sind Widgets der verlassenen Bank
        unsichtbar. Ihre Auswahl-Marke faellt weg (sie kaeme sonst beim
        Zurueckwechseln wieder), und der Inspector bekommt die verbleibende
        Auswahl gemeldet — sonst bliebe er an ein unsichtbares Widget
        gebunden und „Löschen" traefe etwas, das man nicht sieht. Widgets auf
        „Alle Banks" bleiben sichtbar und gewaehlt."""
        geaendert = False
        for w in self.alle_widgets():
            try:
                if getattr(w, "_selected", False) and not w.isVisibleTo(self):
                    w._selected = False
                    w.update()
                    geaendert = True
            except RuntimeError:
                pass
        if geaendert and self._edit_mode:
            self.auswahl_melden()

    def _release_held_widgets(self):
        """UI-57: gehaltene Moment-Taster der VERLASSENEN Bank freigeben.

        Der MIDI-Dispatch laesst nur Widgets der aktiven Bank durch
        (:meth:`on_active_bank` in :meth:`_handle_midi`). Wer einen Moment-Taster
        HAELT und dabei die Bank wechselt, dessen ``note_off`` erreicht den
        Taster deshalb nie mehr — er bleibt gedrueckt. Bei BLACKOUT oder
        „Alles Weiss" heisst das: das Rig bleibt stockdunkel bzw. voll weiss, und
        zurueck kommt man nur, indem man exakt auf die alte Bank schaltet und
        dort noch einmal loslaesst. Vor Publikum ist das die falsche Suche.

        Deshalb wird beim Verlassen einer Bank genau das nachgeholt, was das
        verschluckte ``note_off`` getan haette. **Nur physisch GEHALTENE**
        Widgets: ein laufender FUNCTION_TOGGLE gehoert NICHT dazu — Toggles
        sollen ueber Bankwechsel hinweg weiterlaufen, das ist ihr Zweck. Genau
        darin unterscheidet sich das hier von ``deactivate_for_solo``, das fuer
        den Solo-Frame zusaetzlich laufende Toggles beendet.

        Aufgerufen VOR dem Umsetzen von ``_active_bank``, damit
        :meth:`on_active_bank` noch die alte Bank bewertet.
        """
        try:
            widgets = self.findChildren(VCWidget)
        except RuntimeError:
            return                      # Canvas wird gerade zerstoert
        for w in widgets:
            if not self.on_active_bank(w):
                continue
            fn = getattr(w, "release_if_held", None)
            if not callable(fn):
                continue
            try:
                fn()
            except Exception as e:
                # Ein haengender Taster ist schlimm, aber ein Fehler beim
                # Freigeben darf den Bankwechsel nicht verschlucken.
                print(f"[VCCanvas] Release beim Bankwechsel fehlgeschlagen: {e}")

    def _rearm_slider_pickup(self):
        """Soft-Takeover: nach einem Bank-/Seitenwechsel alle Fader neu armieren,
        damit ein nicht-motorisierter Controller keine Wertsprünge auslöst (der
        physische Fader steht ggf. woanders als der VC-Wert der neuen Seite).
        arm_pickup() prüft selbst, ob Soft-Takeover global aktiv ist."""
        from .vc_slider import VCSlider
        for w in self.findChildren(VCSlider):
            try:
                # VCB-50: ein Playback-Fader zeigt zuerst den Pegel des Executors
                # der NEUEN Seite (nur Anzeige); Pickup/Motor danach wie bisher.
                if not self._edit_mode:
                    w.pegel_nachziehen(nachfuehren=False)
            except Exception:
                pass
            try:
                w.arm_pickup()
            except Exception:
                pass

    @property
    def active_bank(self) -> int:
        return self._active_bank

    def on_active_bank(self, w) -> bool:
        """True, wenn das Widget auf der aktuell aktiven Bank sichtbar/aktiv ist.

        Bank < 0 (Default) = „kein eigener Bank-Pin". VCB-04: Widgets in einem
        VCFrame erben dessen Bank — ihr eigenes ``bank=-1`` heisst „von der
        Eltern-Bank erben", NICHT „auf allen Banks". Wir laufen daher die
        Parent-Kette hoch bis zum naechsten Vorfahren (Frame) mit fester Bank
        (``bank>=0``); dessen Bank entscheidet. Kein fester Vorfahre bis zur
        Canvas = wirklich alle Banks. Fixt: Frame-Kinder feuerten nach einem
        Bank-Wechsel weiter MIDI/Hotkey, obwohl der Frame (auf fester Bank)
        verdeckt war.
        """
        obj = w
        while obj is not None and obj is not self:
            bnk = getattr(obj, "bank", -1)
            if bnk is not None and bnk >= 0:
                return bnk == self._active_bank
            obj = obj.parent()
        return True

    def soll_sichtbar(self, w) -> bool:
        """Sichtbarkeit eines Canvas-Kinds: aktive Bank UND — bei einem
        Pop-up-Feld (VCB-48) — offen. MIDI/Hotkey fragen weiter nur
        :meth:`on_active_bank`: Kinder eines geschlossenen Pop-ups bleiben
        ausloesbar und behalten ihren Zustand (wie Elemente anderer Seiten)."""
        if not self.bank_sichtbar(w):
            return False
        if getattr(w, "_popup", False):
            return bool(getattr(w, "_popup_offen", False))
        return True

    # ── VCB-45 Schritt 2/3: Bank loesen / andocken ───────────────────────────

    def in_geloester_bank(self, w) -> bool:
        """True, wenn ``w`` im Fenster einer geloesten Bank liegt."""
        from .vc_bank_fenster import BankFlaeche
        obj = w
        while obj is not None and obj is not self:
            if isinstance(obj, BankFlaeche):
                return True
            obj = obj.parent()
        return False

    def bank_sichtbar(self, w) -> bool:
        """Bank-Anteil der Sichtbarkeit: Widgets einer geloesten Bank sind
        immer sichtbar (oben weiterblaettern laesst das Fenster stehen), alle
        anderen nach :meth:`on_active_bank`. MIDI/Tastenkuerzel fragen
        weiter nur :meth:`on_active_bank` — das Pult bedient die oben
        gewaehlte Seite."""
        if self.in_geloester_bank(w):
            return True
        return self.on_active_bank(w)

    def oberste_widgets(self) -> list:
        """Die obersten VC-Widgets: direkt auf der Flaeche UND direkt in den
        Fenstern geloester Baenke. Ersetzt ``FindDirectChildrenOnly`` ueberall,
        wo die ganze Konsole gemeint ist (Speichern, Leeren, Sichtbarkeit)."""
        try:
            liste = list(self.findChildren(
                VCWidget, options=Qt.FindChildOption.FindDirectChildrenOnly))
        except RuntimeError:
            return []
        for b in sorted(self._geloeste_baenke):
            liste.extend(self._geloeste_baenke[b].widgets())
        return liste

    def geloeste_baenke(self) -> list[int]:
        return sorted(self._geloeste_baenke)

    def bank_fenster(self, bank: int):
        return self._geloeste_baenke.get(int(bank))

    def bank_loesen(self, bank: int, haupt=None):
        """Bank ``bank`` (0..9) als eigenes Fenster loesen und zeigen. Nur im
        Spielbetrieb (beim Bearbeiten liegt alles auf der Flaeche). Ist die
        Bank schon geloest, wird ihr Fenster nach vorn geholt. Gibt das
        Fenster zurueck oder None."""
        bank = int(bank)
        if not 0 <= bank <= 9 or self._edit_mode:
            return None
        fenster = self._geloeste_baenke.get(bank)
        if fenster is not None:
            fenster.show()
            fenster.raise_()
            return fenster
        from .vc_bank_fenster import BankFenster, zeige
        fenster = BankFenster(self, bank)
        self._geloeste_baenke[bank] = fenster
        self._in_bank_fenster_verschieben(bank)
        zeige(fenster, haupt if haupt is not None else self)
        self._apply_bank_visibility()
        self.update()
        self._geloeste_melden()
        return fenster

    def _geloeste_melden(self) -> None:
        """Geloeste Baenke haben sich geaendert: die Blaettern-Knoepfe aller
        Fenster neu bewerten (sie ueberspringen Baenke anderer Fenster) und
        die Leiste oben benachrichtigen."""
        for f in list(self._geloeste_baenke.values()):
            try:
                f.anzeige_auffrischen()
            except RuntimeError:
                pass
        self.geloeste_baenke_geaendert.emit()

    # ── VCB-45 Schritt 5: im geloesten Fenster frei blaettern ────────────────

    def naechste_freie_bank(self, bank: int, schritt: int):
        """Naechste Bank von ``bank`` aus in Richtung ``schritt`` (+1/-1), die
        kein ANDERES Fenster zeigt — eine Bank hat genau einen Platz. ``None``
        am Rand (Bank 1 bzw. 10, kein Umlauf wie oben)."""
        richtung = 1 if int(schritt) > 0 else -1
        b = int(bank) + richtung
        while 0 <= b <= 9:
            if b not in self._geloeste_baenke:
                return b
            b += richtung
        return None

    def bank_fenster_blaettern(self, bank: int, schritt: int):
        """Das Fenster, das Bank ``bank`` zeigt, eine Bank weiter (+1) bzw.
        zurueck (-1) blaettern. Gibt die neue Bank zurueck oder ``None``."""
        ziel = self.naechste_freie_bank(bank, schritt)
        if ziel is None or not self.bank_im_fenster_wechseln(bank, ziel):
            return None
        return ziel

    def bank_im_fenster_wechseln(self, von: int, nach: int) -> bool:
        """VCB-45 Schritt 5: das Fenster der geloesten Bank ``von`` zeigt ab
        jetzt Bank ``nach`` — unabhaengig von der Executor-Seite oben.

        * Bank ``von`` kommt dabei an ihren Platz auf der Flaeche zurueck
          (Koordinaten + Stapel-Reihenfolge wie beim Andocken); ``nach``
          wandert ins Fenster. Ein Widget hat genau einen Platz: zeigt das
          Fenster die Bank, die oben gerade aktiv ist, liegen ihre Widgets im
          Fenster, und oben steht der Hinweis „gelöst" (wie seit Schritt 3).
        * Eine Bank, die schon ein anderes Fenster zeigt, ist kein Ziel.
        * Wie der Bankwechsel oben (UI-57): gehaltene Moment-Taster der
          verlassenen Bank werden losgelassen, laufende Toggles bleiben.
        * MIDI/Tastenkuerzel/LEDs aendert das nicht — sie folgen weiter nur
          der Seite oben (:meth:`on_active_bank`).
        * Die Lage des Fensters gilt ab jetzt (auch) fuer Bank ``nach``.
        """
        von, nach = int(von), int(nach)
        fenster = self._geloeste_baenke.get(von)
        if (fenster is None or self._edit_mode or von == nach
                or not 0 <= nach <= 9 or nach in self._geloeste_baenke):
            return False
        try:
            gehalten = list(fenster.flaeche.findChildren(VCWidget))
        except RuntimeError:
            gehalten = []
        for w in gehalten:
            fn = getattr(w, "release_if_held", None)
            if callable(fn):
                try:
                    fn()
                except Exception as e:
                    print(f"[VCCanvas] Release beim Blaettern fehlgeschlagen: {e}")
        del self._geloeste_baenke[von]
        self._aus_bank_fenster_zurueck(fenster)
        fenster.bank_wechseln(nach)
        self._geloeste_baenke[nach] = fenster
        self._in_bank_fenster_verschieben(nach)
        self._update_content_extent()
        self._apply_bank_visibility()
        self.update()                    # Hinweis „gelöst" oben neu zeichnen
        self._geloeste_melden()
        return True

    def _in_bank_fenster_verschieben(self, bank: int) -> None:
        """Oberste Widgets der Bank von der Flaeche ins Fenster umhaengen
        (gleiche Koordinaten — beim Andocken liegen sie wieder genau da)."""
        fenster = self._geloeste_baenke.get(int(bank))
        if fenster is None:
            return
        reihenfolge = getattr(fenster, "_reihenfolge", None)
        alle = list(self.findChildren(
            VCWidget, options=Qt.FindChildOption.FindDirectChildrenOnly))
        bekannt = {id(w) for w in (reihenfolge or []) if _lebt(w)}
        if reihenfolge is None or any(
                getattr(w, "bank", -1) == int(bank) and id(w) not in bekannt
                for w in alle):
            # Erstes Loesen oder neu geladene Widgets (Laden/Undo/Vorlage):
            # die Stapel-Reihenfolge der Flaeche JETZT ist die zum Andocken.
            fenster._reihenfolge = list(alle) + [
                w for w in fenster.widgets() if w not in alle]
        for w in alle:
            if getattr(w, "bank", -1) != int(bank):
                continue
            pos = w.pos()
            w.setParent(fenster.flaeche)
            w.move(pos)
            w.setVisible(self.soll_sichtbar(w))
            if hasattr(w, "_apply_bank_visibility"):
                w._apply_bank_visibility()
        fenster.flaeche.groesse_anpassen()
        try:
            fenster.anzeige_auffrischen()      # Schritt 5: „leer" im Etikett
        except RuntimeError:
            pass

    def _geloeste_neu_befuellen(self) -> None:
        """Nach Laden/Undo/Vorlage: Widgets geloester Baenke, die (neu) auf
        der Flaeche liegen, ins jeweilige Fenster bringen."""
        for b in list(self._geloeste_baenke):
            self._in_bank_fenster_verschieben(b)

    def bank_andocken(self, bank: int, merken: bool = True) -> bool:
        """Geloeste Bank zurueck auf die Flaeche legen und ihr Fenster
        schliessen. Die Stapel-Reihenfolge von vor dem Loesen kommt wieder."""
        fenster = self._geloeste_baenke.pop(int(bank), None)
        if fenster is None:
            return False
        widgets = self._aus_bank_fenster_zurueck(fenster)
        fenster._andocken_laeuft = True
        if merken:
            try:
                if fenster._lage_merker is not None:
                    fenster._lage_merker.sichern()
            except Exception as e:
                print(f"[VC] Lage von Bank {int(bank) + 1} nicht gemerkt: {e}")
        try:
            fenster.hide()
            fenster.deleteLater()
        except RuntimeError:
            pass
        self._update_content_extent()
        self._apply_bank_visibility()
        if self._edit_mode:
            for w in widgets:
                w.set_edit_mode(True)
        self.update()
        self._geloeste_melden()
        return True

    def _aus_bank_fenster_zurueck(self, fenster) -> list:
        """Die Widgets eines Bank-Fensters zurueck auf die Flaeche legen —
        gleiche Koordinaten, Stapel-Reihenfolge von vor dem Loesen. Das
        Fenster selbst bleibt (Andocken schliesst es danach, Blaettern
        befuellt es neu). Gibt die zurueckgelegten Widgets zurueck."""
        try:
            widgets = fenster.widgets()
        except RuntimeError:
            widgets = []
        for w in widgets:
            pos = w.pos()
            w.setParent(self)
            w.move(pos)
        reihenfolge = [w for w in (getattr(fenster, "_reihenfolge", None) or [])
                       if _lebt(w)]
        rang = {id(w): i for i, w in enumerate(reihenfolge)}
        try:
            jetzt = list(self.findChildren(
                VCWidget, options=Qt.FindChildOption.FindDirectChildrenOnly))
        except RuntimeError:
            jetzt = []
        if widgets and reihenfolge:
            ende = len(rang)
            for _i, w in sorted(enumerate(jetzt),
                                key=lambda iw: (rang.get(id(iw[1]), ende), iw[0])):
                w.raise_()
        for w in widgets:
            w.setVisible(self.soll_sichtbar(w))
            if hasattr(w, "_apply_bank_visibility"):
                w._apply_bank_visibility()
        return widgets

    def alle_baenke_andocken(self) -> list[int]:
        baenke = self.geloeste_baenke()
        for b in baenke:
            self.bank_andocken(b)
        return baenke

    def popups_nach_oben(self) -> None:
        """VCB-48: offene Pop-up-Felder liegen ueber allen anderen Elementen —
        auch nachdem ein anderes Widget angelegt/abgelegt (raise_) wurde."""
        from . import vc_popup
        for f in vc_popup.alle_popups(self):
            if f.popup_offen():
                f.raise_()

    def popup_tasten_auffrischen(self, popup_id: str = "") -> None:
        """VCB-48: Pop-up-Tasten neu zeichnen (sie zeigen offen/zu)."""
        from . import vc_popup
        try:
            widgets = self.findChildren(VCWidget)
        except RuntimeError:
            return
        for w in widgets:
            if vc_popup.ist_popup_taste(w) and (
                    not popup_id or getattr(w, "popup_target", "") == popup_id):
                w.update()

    def popup_umschalten(self, popup_id: str) -> bool:
        """Pop-up-Feld mit dieser Kennung oeffnen/schliessen. False = gibt es nicht."""
        from . import vc_popup
        f = vc_popup.finde_popup(self, popup_id)
        if f is None:
            return False
        f.popup_umschalten()
        return True

    def _apply_bank_visibility(self):
        for child in self.oberste_widgets():   # VCB-45: auch geloeste Baenke
            child.setVisible(self.soll_sichtbar(child))
            # Frames haben eigene (Seiten x Bank)-Sichtbarkeit fuer ihre Kinder —
            # sonst blieben Bank-Pins verschachtelter Widgets unbeachtet.
            if hasattr(child, "_apply_bank_visibility"):
                child._apply_bank_visibility()
        self.popups_nach_oben()
        self.popup_tasten_auffrischen()   # VCB-48: offen-Anzeige haengt an der Bank

    def _on_midi_raw(self, msg):
        # Laeuft im MidiDispatch-Thread (kein Qt-Event-Loop!). QTimer.singleShot
        # wuerde hier NIE feuern. Ein Qt-Signal marshallt thread-sicher in den UI-Thread.
        self._midi_received.emit(msg)

    def _handle_midi(self, msg):
        # MIDI-Learn: nächste Message wird dem bewaffneten Button zugewiesen
        if self._midi_learn_btn is not None:
            btn = self._midi_learn_btn
            self._midi_learn_btn = None
            # STAB-12 (Option B): VOR dem Binden auf bereits belegte Note/CC
            # pruefen (global ODER anderes VC-Widget) und ggf. warnen. Vor dem
            # accept_midi, damit sich der Button nicht selbst als Konflikt meldet.
            try:
                from src.core.midi.midi_mapper import get_midi_mapper
                mapper = get_midi_mapper()
                if mapper is not None:
                    mapper.check_and_warn_conflicts(
                        msg.msg_type, msg.channel, msg.data1,
                        learned_label="VC-Widget-Learn")
            except Exception:
                pass
            btn.accept_midi(msg.channel, msg.data1, msg.msg_type)
            self.midi_learn_done.emit()
            return

        self._motor_beruehrung_merken(msg)
        # Dispatch an alle VCWidgets (VCButton, VCSlider, …)
        try:
            widgets = self.findChildren(VCWidget)
        except RuntimeError:
            # Canvas wird gerade zerstoert — abmelden und aussteigen.
            self._teardown_midi()
            return
        for widget in widgets:
            # Nur Widgets der aktiven Bank reagieren (verdeckte Banks stumm).
            if not self.on_active_bank(widget):
                continue
            widget.handle_midi(msg)

    def _motor_beruehrung_merken(self, msg) -> None:
        """CDX-72: Beruehrungs-Noten der Motorfader je physischem Fader merken,
        unabhaengig von der Bank. Ein Bankwechsel bei gehaltenem Fader gibt so
        die Sperre an den Fader der neuen Bank weiter (``motor_beruehrt``)."""
        try:
            from src.core.midi.midi_mapper import TOUCH_KANAL
            if msg.msg_type == "pitchbend":
                hand = getattr(self, "_motor_hand", None)
                if hand is not None:
                    hand[int(msg.channel)] = time.monotonic()
                return
            if msg.msg_type not in ("note_on", "note_off") or msg.channel != TOUCH_KANAL:
                return
            note = int(msg.data1)
        except Exception:
            return
        gemerkt = getattr(self, "_motor_beruehrt", None)
        if gemerkt is None:
            return
        if msg.msg_type == "note_on" and msg.data2 > 0:
            gemerkt[note] = time.monotonic()
        else:
            gemerkt.pop(note, None)

    def motor_hand_vor(self, kanal: int) -> float | None:
        """CDX-72 (Pruefung): vor wie vielen Sekunden kam zuletzt eine
        Fader-Eingabe (Pitchbend) auf diesem Kanal — egal an welche Bank.
        ``None`` = noch nie. Ein Fader ohne Beruehrungssensor erkennt die Hand
        nur so; der Fader der neuen Bank wartet dann wie nach eigener Eingabe."""
        ts = (getattr(self, "_motor_hand", None) or {}).get(int(kanal))
        return None if ts is None else max(0.0, time.monotonic() - ts)

    def motor_beruehrt(self, note: int) -> bool:
        """Haelt gerade eine Hand den Pult-Fader mit dieser Beruehrungs-Note?
        Ein verlorenes Loslassen gilt nach ``MOTOR_BERUEHRT_MAX_S`` als vorbei."""
        from src.core.midi.midi_mapper import MOTOR_BERUEHRT_MAX_S
        ts = (getattr(self, "_motor_beruehrt", None) or {}).get(int(note))
        return ts is not None and time.monotonic() - ts < MOTOR_BERUEHRT_MAX_S

    # ── MIDI-Learn-Modus ─────────────────────────────────────────────────────

    def start_midi_learn(self):
        """
        Aktiviert MIDI-Learn: der nächste Klick auf einen VCButton bewaffnet ihn,
        die darauf folgende MIDI-Message wird ihm zugewiesen.
        """
        if self._kiosk:
            return          # UI-96: im Kiosk keine Zuweisung
        self._midi_learn_btn = None
        # Signalisiere allen Buttons dass sie für MIDI-Learn klickbar sind
        self._awaiting_button_click_for = "midi_learn"
        self.setCursor(Qt.CursorShape.CrossCursor)

    def cancel_midi_learn(self):
        if self._midi_learn_btn is not None:
            try:
                self._midi_learn_btn._midi_armed = False
                self._midi_learn_btn.update()
            except Exception:
                pass
        self._midi_learn_btn = None
        self._awaiting_button_click_for = None
        self.setCursor(Qt.CursorShape.ArrowCursor)

    # ── Snapshot-Assign-Modus ─────────────────────────────────────────────────

    def start_snapshot_assign(self, snapshot_index: int):
        """
        Aktiviert Assign-Modus: nächster Klick auf einen VCButton weist ihm
        den angegebenen Snapshot zu.
        """
        if self._kiosk:
            return          # UI-96: im Kiosk keine Zuweisung
        self._assign_snapshot_index = snapshot_index
        self._awaiting_button_click_for = "snapshot"
        self.setCursor(Qt.CursorShape.CrossCursor)

    def cancel_snapshot_assign(self):
        self._assign_snapshot_index = None
        self._awaiting_button_click_for = None
        self.setCursor(Qt.CursorShape.ArrowCursor)

    # ── Funktions-Assign-Modus ────────────────────────────────────────────────

    def start_function_assign(self, function_id: int):
        """Aktiviert Assign-Modus: nächster Klick auf einen VCButton macht ihn
        zum Funktions-Toggle für die gewählte Funktion (Effekt/Matrix/Scene)."""
        if self._kiosk:
            return          # UI-96: im Kiosk keine Zuweisung
        self._assign_function_id = function_id
        self._awaiting_button_click_for = "function"
        self.setCursor(Qt.CursorShape.CrossCursor)

    def cancel_function_assign(self):
        self._assign_function_id = None
        self._awaiting_button_click_for = None
        self.setCursor(Qt.CursorShape.ArrowCursor)

    # ── Bibliothek-Snap-Assign-Modus ──────────────────────────────────────────

    def start_snap_assign(self, snap_id: int):
        """Aktiviert Assign-Modus: naechster Klick auf einen VCButton macht ihn
        zur Farb-/Snap-Taste fuer den gewaehlten Bibliothek-Snap."""
        if self._kiosk:
            return          # UI-96: im Kiosk keine Zuweisung
        self._assign_snap_id = snap_id
        self._awaiting_button_click_for = "library_snap"
        self.setCursor(Qt.CursorShape.CrossCursor)

    def cancel_snap_assign(self):
        self._assign_snap_id = None
        self._awaiting_button_click_for = None
        self.setCursor(Qt.CursorShape.ArrowCursor)

    # ── Mausereignisse für Learn/Assign ──────────────────────────────────────

    def mousePressEvent(self, event):
        self._finger_leer = None
        self._rahmen_start = None
        if (event.button() == Qt.MouseButton.LeftButton and ist_touch(event)
                and self.childAt(event.position().toPoint()) is None):
            # UI-117: Finger ins Leere — erst beim Loslassen (Tippen) auswerten
            self._finger_leer = event.globalPosition()
            super().mousePressEvent(event)
            return
        if (self._edit_mode and event.button() == Qt.MouseButton.LeftButton
                and not getattr(self, "_awaiting_button_click_for", None)
                and self.childAt(event.position().toPoint()) is None):
            # UI-126: Maus ins Leere -> moeglicher Auswahlrahmen. Mit Strg/
            # Umschalt bleibt die bisherige Auswahl stehen (Rahmen nimmt dazu).
            self._rahmen_start = event.position().toPoint()
            self._rahmen_additiv = self._modifikator(event)
            if self._rahmen_additiv:
                event.accept()
                return
        self._druck_auswerten(event)

    def _druck_auswerten(self, event):
        mode = getattr(self, "_awaiting_button_click_for", None)
        if mode and event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child is not None:
                # VCButton-Elternteil suchen
                from .vc_button import VCButton
                btn = child if isinstance(child, VCButton) else None
                p = child.parent()
                while p is not None and not isinstance(p, VCCanvas):
                    if isinstance(p, VCButton):
                        btn = p
                        break
                    p = p.parent()

                if btn is not None:
                    if mode == "midi_learn":
                        self._midi_learn_btn = btn
                        btn.arm_midi_learn()
                        self._awaiting_button_click_for = None
                        self.setCursor(Qt.CursorShape.ArrowCursor)
                        return
                    elif mode == "snapshot":
                        from .vc_button import ButtonAction
                        btn.action = ButtonAction.SNAPSHOT
                        btn.snapshot_index = self._assign_snapshot_index
                        btn.update()
                        self._assign_snapshot_index = None
                        self._awaiting_button_click_for = None
                        self.setCursor(Qt.CursorShape.ArrowCursor)
                        belegung_geaendert()      # ENG-41
                        self.snapshot_assign_done.emit()
                        return
                    elif mode == "function":
                        from .vc_button import ButtonAction
                        btn.action = ButtonAction.FUNCTION_TOGGLE
                        btn.function_id = self._assign_function_id
                        # Caption auf den Funktionsnamen setzen (falls auffindbar).
                        try:
                            from src.core.engine.function_manager import get_function_manager
                            fn = get_function_manager().get(self._assign_function_id)
                            if fn is not None and getattr(btn, "caption", None) in (None, "", "Button"):
                                btn.caption = fn.name
                        except Exception:
                            pass
                        btn.update()
                        self._assign_function_id = None
                        self._awaiting_button_click_for = None
                        self.setCursor(Qt.CursorShape.ArrowCursor)
                        belegung_geaendert()      # ENG-41
                        self.function_assign_done.emit()
                        return
                    elif mode == "library_snap":
                        self._assign_snap_to_button(btn, self._assign_snap_id)
                        self._assign_snap_id = None
                        self._awaiting_button_click_for = None
                        self.setCursor(Qt.CursorShape.ArrowCursor)
                        belegung_geaendert()      # ENG-41
                        self.snap_assign_done.emit()
                        return

            # Klick ins Leere bricht Modus ab
            self.cancel_midi_learn()
            self.cancel_snapshot_assign()
            self.cancel_function_assign()
            self.cancel_snap_assign()
            return

        # Klick ins Leere (kein Widget) -> Effekt-Gruppen-Hervorhebung + Inspector-
        # Auswahl aufheben.
        if self._edit_mode and event.button() == Qt.MouseButton.LeftButton:
            self.clear_effect_highlight()
            self.auswahl_aufheben()              # UI-126: auch die Markierungen
            self._on_widget_selected(None)
        if event.type() != QEvent.Type.MouseButtonRelease:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._rahmen_start is not None and self._edit_mode:
            from PySide6.QtWidgets import QApplication, QRubberBand
            p = event.position().toPoint()
            if self._rahmen is None:
                if (p - self._rahmen_start).manhattanLength() < QApplication.startDragDistance():
                    return
                self._rahmen = QRubberBand(QRubberBand.Shape.Rectangle, self)
            self._rahmen.setGeometry(QRect(self._rahmen_start, p).normalized())
            self._rahmen.show()
            self._rahmen.raise_()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._rahmen_start is not None:
            self._rahmen_start = None
            rahmen, self._rahmen = self._rahmen, None
            if rahmen is not None:
                r = rahmen.geometry()
                rahmen.hide()
                rahmen.deleteLater()
                if self._edit_mode:
                    self._rahmen_auswaehlen(r, self._rahmen_additiv)
                event.accept()
                return
        start, self._finger_leer = self._finger_leer, None
        if start is not None and event.button() == Qt.MouseButton.LeftButton:
            d = event.globalPosition() - start
            if abs(d.x()) + abs(d.y()) <= FingerHalten.schwelle():
                self._druck_auswerten(event)    # UI-117: Tippen ins Leere
        super().mouseReleaseEvent(event)

    # ── Edit mode ────────────────────────────────────────────────────────────

    def set_kiosk(self, kiosk: bool) -> None:
        """UI-96: Kiosk-Modus setzen. Beim Einschalten endet ein laufender
        Bearbeiten-/Zuweisungs-Modus sofort."""
        self._kiosk = bool(kiosk)
        if self._kiosk:
            self.cancel_midi_learn()
            self.cancel_snapshot_assign()
            self.cancel_function_assign()
            self.cancel_snap_assign()
            if self._edit_mode:
                self.set_edit_mode(False)

    @property
    def kiosk(self) -> bool:
        return self._kiosk

    def set_edit_mode(self, enabled: bool):
        if self._kiosk and enabled:
            enabled = False     # UI-96: im Kiosk nie Bearbeiten-Modus
        # VCB-45: Bearbeitet wird auf der Flaeche — geloeste Baenke kommen
        # dafuer vorlaeufig zurueck und gehen danach wieder an ihren Platz.
        if enabled and not self._edit_mode and self._geloeste_baenke:
            self._bearbeiten_angedockt = self.alle_baenke_andocken()
        self._edit_mode = enabled
        for child in self.findChildren(VCWidget):
            child.set_edit_mode(enabled)
        if not enabled and self._bearbeiten_angedockt:
            baenke, self._bearbeiten_angedockt = self._bearbeiten_angedockt, []
            for b in baenke:
                self.bank_loesen(b)
        if not enabled:
            self._on_widget_selected(None)   # Inspector leeren, wenn Edit-Modus aus
        self._handy_abzeichen_aktualisieren()   # WEB-10: Abzeichen nur beim Bearbeiten
        if getattr(self, "_auswahl_marke_w", None) is not None:
            self.auswahl_marke().planen()      # UI-136: im Spielbetrieb unsichtbar
        self.update()

    def auswahl_marke_geaendert(self) -> None:
        """UI-136: eine Auswahl-Marke (``VCWidget._selected``) hat sich
        geaendert — die Ueberlagerung liest die Auswahl gebuendelt neu ein."""
        self.auswahl_marke().planen()

    def auswahl_marke(self):
        """UI-136: die Ueberlagerung, die die Auswahl sichtbar macht (bei
        Bedarf angelegt)."""
        m = getattr(self, "_auswahl_marke_w", None)
        if m is None or not _lebt(m):
            from src.ui.virtualconsole.vc_auswahl_marke import AuswahlMarke
            m = self._auswahl_marke_w = AuswahlMarke(self)
        return m

    def _on_widget_selected(self, w):
        """Von einem VCWidget beim Anklicken (oder vom Canvas bei Klick ins Leere mit
        ``None``) aufgerufen; reicht die Auswahl als Signal an den VC-Host
        (Inspector-Panel) weiter."""
        self.widget_selected.emit(w)
        self.auswahl_geaendert.emit(self.ausgewaehlte())

    # ── UI-126: Mehrfachauswahl ──────────────────────────────────────────────
    # Quelle der Auswahl sind die ``_selected``-Marken der Widgets. Maus:
    # Strg/Umschalt-Klick nimmt dazu/heraus, ein Rahmen auf der freien Flaeche
    # waehlt alles, was er beruehrt. Finger: Umschalter „Mehrfach" (Werkzeug-
    # leiste), dann wirkt jeder Tipp wie Strg-Klick. Nur im Bearbeiten-Modus;
    # im Spielbetrieb erreicht kein Druck diese Wege (VCWidget prueft
    # ``_edit_mode`` zuerst).

    @staticmethod
    def _modifikator(event) -> bool:
        try:
            m = event.modifiers()
        except Exception:
            return False
        return bool(m & (Qt.KeyboardModifier.ControlModifier
                         | Qt.KeyboardModifier.ShiftModifier))

    def mehrfach_additiv(self, event) -> bool:
        """Nimmt ein Druck auf ein Widget es zur Auswahl dazu (statt sie zu
        ersetzen)? Strg/Umschalt oder Umschalter „Mehrfach"."""
        return bool(self._edit_mode and (self._mehrfach_an or self._modifikator(event)))

    def set_mehrfach_modus(self, an: bool) -> None:
        self._mehrfach_an = bool(an)

    @property
    def mehrfach_modus(self) -> bool:
        return self._mehrfach_an

    def ausgewaehlte(self) -> list:
        """Alle gewaehlten (sichtbaren) VC-Widgets in Anlage-Reihenfolge."""
        if not self._edit_mode:
            return []
        out = []
        for w in self.alle_widgets():
            try:
                if getattr(w, "_selected", False) and w.isVisibleTo(self):
                    out.append(w)
            except RuntimeError:
                pass
        return out

    def _oberste(self, widgets) -> list:
        """Ohne Widgets, deren Kasten selbst gewaehlt ist — der Kasten nimmt
        seinen Inhalt mit (sonst wanderte der Inhalt doppelt)."""
        menge = {id(w) for w in widgets}
        out = []
        for w in widgets:
            p = w.parent()
            innen = False
            while p is not None and p is not self:
                if id(p) in menge:
                    innen = True
                    break
                p = p.parent()
            if not innen:
                out.append(w)
        return out

    def auswahl_setzen(self, widgets) -> None:
        """Genau diese Widgets waehlen (Rest abwaehlen) und — nur wenn sich
        etwas aenderte — melden (ein leerer Rahmen nach dem Klick ins Leere
        meldet nicht noch einmal „keine Auswahl")."""
        menge = {id(w) for w in widgets}
        geaendert = False
        for w in self.alle_widgets():
            an = id(w) in menge
            if getattr(w, "_selected", False) != an:
                w._selected = an
                w.update()
                geaendert = True
        if geaendert:
            self.auswahl_melden()

    def auswahl_aufheben(self) -> None:
        for w in self.alle_widgets():
            if getattr(w, "_selected", False):
                w._selected = False
                w.update()

    def auswahl_melden(self) -> None:
        """Auswahl an den VC-Host melden: ein Widget wie bisher
        (``widget_selected``), mehrere ueber ``auswahl_geaendert``."""
        aus = self.ausgewaehlte()
        if len(aus) > 1:
            self.auswahl_geaendert.emit(aus)
        else:
            self._on_widget_selected(aus[0] if aus else None)

    # ── UI-83: Gesten am Finger ──────────────────────────────────────────────

    def _vc_widget_bei(self, glob):
        """Innerstes VC-Widget dieser Konsole unter der Bildschirmlage."""
        from PySide6.QtWidgets import QApplication
        w = QApplication.widgetAt(glob.toPoint())
        while w is not None and w is not self:
            if isinstance(w, VCWidget):
                return w if self.isAncestorOf(w) else None
            w = w.parentWidget()
        return None

    def halten_antippen_start(self, glob) -> bool:
        """Halten + Antippen (``ziehen_scrollen``): nur im Bearbeiten-Modus,
        der erste Finger liegt auf einem (gewaehlten) Widget. Sein Druck
        verschiebt danach nichts mehr und waehlt beim Loslassen nicht um."""
        if not self._edit_mode or self._kiosk:
            return False
        w = self._vc_widget_bei(glob)
        if w is None or not getattr(w, "_selected", False):
            return False
        w._mehrfach_klick = None
        # CDX-72: der erste Finger hat beim Zittern unter der Gesten-Schwelle
        # schon die ganze gewaehlte Gruppe verschoben (gruppe_ziehen) — alle
        # zuruecksetzen, nicht nur das gehaltene Widget. Ohne Gruppe legt das
        # Loslassen keinen Rueckgaengig-Schritt an; die Verschiebung bliebe.
        gruppe, w._gruppe = list(getattr(w, "_gruppe", []) or []), []
        zurueck = False
        for gw, r in gruppe:
            if gw is w or not _lebt(gw) or gw.geometry() == r:
                continue
            gw.setGeometry(r)
            gw.moved.emit(r.x(), r.y())
            zurueck = True
        w._dragging = False
        w._resizing = False
        if w.geometry() != getattr(w, "_orig_rect", w.geometry()):
            w.setGeometry(w._orig_rect)
            w.moved.emit(w._orig_rect.x(), w._orig_rect.y())
            zurueck = True
        if zurueck:
            self._update_content_extent()
        self._halten_w = w
        return True

    def halten_antippen(self, glob) -> None:
        """Weiterer Finger tippt ein Widget an: dazu bzw. heraus."""
        if not self._edit_mode:
            return
        w = self._vc_widget_bei(glob)
        if w is None or w is getattr(self, "_halten_w", None):
            return
        w._selected = not w._selected
        w.update()
        self.clear_effect_highlight()
        self.auswahl_melden()

    def wisch_flaeche(self, glob) -> bool:
        """Liegt die Bildschirmlage auf freier Flaeche (kein Widget)?
        Pruefung UI-83: nie bei Touch-Lock im Spielbetrieb — „Display-only"
        heisst, der Finger steuert nichts, auch nicht die Executor-Page."""
        if not self._edit_mode and VCWidget.input_locked:
            return False
        p = self.mapFromGlobal(glob.toPoint())
        return (self.rect().contains(p) and self.childAt(p) is None
                and self._rahmen_start is None)

    def zwei_finger_wischen(self, schritt: int) -> None:
        """Zwei Finger waagerecht gewischt: Bank weiter (+1) bzw. zurueck (-1),
        ueber die Executor-Page wie die Bank-Knoepfe der Leiste."""
        ziel = max(0, min(9, self._active_bank + int(schritt)))
        if ziel == self._active_bank:
            return
        pe = getattr(self, "_pe", None)
        if pe is not None:
            pe.set_page(ziel)           # -> _on_engine_page -> set_active_bank
        else:
            self.set_active_bank(ziel)

    def _rahmen_auswaehlen(self, rect: QRect, additiv: bool) -> None:
        """Auswahlrahmen: alle sichtbaren Widgets direkt auf der Flaeche, die
        der Rahmen beruehrt (ein Kasten zaehlt als Ganzes)."""
        treffer = [w for w in self.findChildren(
                       VCWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
                   if w.isVisibleTo(self) and w.geometry().intersects(rect)]
        if additiv:
            treffer = self.ausgewaehlte() + [w for w in treffer if not w._selected]
        self.clear_effect_highlight()
        self.auswahl_setzen(treffer)

    def gruppe_fuer_zug(self) -> list:
        """(Widget, Ausgangs-Rechteck) fuer das gemeinsame Verschieben."""
        return [(w, QRect(w.geometry())) for w in self._oberste(self.ausgewaehlte())]

    def gruppe_ziehen(self, gruppe, delta: QPoint, grid: int = 0) -> None:
        """Alle Widgets der Gruppe um ``delta`` (Bildschirm-Pixel) gegenueber
        ihrer Ausgangslage verschieben. Die Gruppe bleibt am linken/oberen
        Rand stehen, statt sich zu stauchen; mit Raster rastet jedes Widget
        einzeln ein."""
        gruppe = [(w, r) for w, r in gruppe if _lebt(w)]
        if not gruppe:
            return
        # UI-132: r liegt in Koordinaten des jeweiligen Elternteils. Die
        # Gruppe bleibt deshalb nur am Rand der FLAECHE stehen (Widgets direkt
        # auf ihr); ein Kasten-Kind klemmt fuer sich an seinem Kastenrand,
        # statt die ganze Gruppe auszubremsen.
        rand = [r for w, r in gruppe if w.parent() is self] or [r for _w, r in gruppe]
        dx = max(delta.x(), -min(r.x() for r in rand))
        dy = max(delta.y(), -min(r.y() for r in rand))
        for w, r in gruppe:
            nx, ny = r.x() + dx, r.y() + dy
            if grid > 0:
                nx = round(nx / grid) * grid
                ny = round(ny / grid) * grid
            nx, ny = max(0, nx), max(0, ny)
            if w.pos() != QPoint(nx, ny):
                w.move(nx, ny)
                w.moved.emit(nx, ny)
        self._update_content_extent()

    def _lage(self, w) -> QRect:
        """Rechteck eines Widgets in Flaechen-Koordinaten (auch im Kasten)."""
        return QRect(w.mapTo(self, QPoint(0, 0)), w.size())

    AUSRICHTUNGEN = (
        ("links", "⇤ Links ausrichten", 2),
        ("rechts", "⇥ Rechts ausrichten", 2),
        ("oben", "⤒ Oben ausrichten", 2),
        ("unten", "⤓ Unten ausrichten", 2),
        ("waagerecht", "↔ Waagerecht gleich verteilen", 3),
        ("senkrecht", "↕ Senkrecht gleich verteilen", 3),
    )

    def auswahl_ausrichten(self, art: str) -> bool:
        """Gewaehlte Widgets ausrichten oder mit gleichen Abstaenden verteilen
        (ein Rueckgaengig-Schritt). Rueckgabe: True, wenn sich etwas bewegte."""
        ws = self._oberste(self.ausgewaehlte())
        mindest = {a: n for a, _t, n in self.AUSRICHTUNGEN}.get(art)
        if mindest is None or len(ws) < mindest:
            return False
        lagen = {id(w): self._lage(w) for w in ws}
        # UI-132: gerastert wird in Flaechen-Koordinaten und nur an der
        # Bezugskante/-achse (rechts/unten an der Kante, nicht an der
        # linken oberen Ecke) — sonst laegen Kasten-Kinder und Widgets mit
        # krummer Breite nach dem Rastern nicht buendig.
        grid = self.GRID if self._snap_to_grid else 0

        def ras(v):
            return int(round(v / grid) * grid) if grid > 0 else int(v)
        ziel: dict[int, QPoint] = {}
        if art == "links":
            x = ras(min(r.left() for r in lagen.values()))
            ziel = {k: QPoint(x, r.y()) for k, r in lagen.items()}
        elif art == "rechts":
            x = ras(max(r.x() + r.width() for r in lagen.values()))
            ziel = {k: QPoint(x - r.width(), r.y()) for k, r in lagen.items()}
        elif art == "oben":
            y = ras(min(r.top() for r in lagen.values()))
            ziel = {k: QPoint(r.x(), y) for k, r in lagen.items()}
        elif art == "unten":
            y = ras(max(r.y() + r.height() for r in lagen.values()))
            ziel = {k: QPoint(r.x(), y - r.height()) for k, r in lagen.items()}
        else:
            waag = art == "waagerecht"
            def a(r):
                return r.x() if waag else r.y()

            def g(r):
                return r.width() if waag else r.height()
            reihe = sorted(ws, key=lambda w: a(lagen[id(w)]))
            erst, letzt = lagen[id(reihe[0])], lagen[id(reihe[-1])]
            frei = (a(letzt) + g(letzt)) - a(erst) - sum(g(lagen[id(w)]) for w in reihe)
            luecke = frei / (len(reihe) - 1)
            pos = float(a(erst))
            for w in reihe:
                r = lagen[id(w)]
                v = ras(pos) if grid > 0 else int(round(pos))
                ziel[id(w)] = QPoint(v, r.y()) if waag else QPoint(r.x(), v)
                pos += g(r) + luecke
        vorher = self.to_dict()
        bewegt = False
        for w in ws:
            r = lagen[id(w)]
            neu = w.pos() + (ziel[id(w)] - r.topLeft())
            nx, ny = max(0, neu.x()), max(0, neu.y())
            if w.pos() != QPoint(nx, ny):
                w.move(nx, ny)
                w.moved.emit(nx, ny)
                bewegt = True
        if bewegt:
            self.push_undo_snapshot(vorher)
            self._update_content_extent()
        return bewegt

    def auswahl_loeschen(self) -> int:
        """Alle gewaehlten Widgets loeschen — EIN Rueckgaengig-Schritt
        (Strg+Z holt alle zurueck). Rueckgabe: Zahl der geloeschten."""
        ws = self._oberste(self.ausgewaehlte())
        if not ws:
            return 0
        self._push_undo()
        for w in ws:
            self._remove_widget(w, undo=False)
        self._on_widget_selected(None)
        return len(ws)

    def auswahl_menue_fuellen(self, menu) -> None:
        """Eintraege fuer die Mehrfachauswahl (Kontextmenue, Werkzeugleiste)."""
        n = len(self._oberste(self.ausgewaehlte()))
        for art, text, mindest in self.AUSRICHTUNGEN:
            if art == "waagerecht":
                menu.addSeparator()
            act = menu.addAction(text)
            act.setEnabled(n >= mindest)
            act.triggered.connect(
                lambda checked=False, a=art: self.auswahl_ausrichten(a))
        menu.addSeparator()
        act = menu.addAction(f"Auswahl löschen ({n})")
        act.setEnabled(n > 0)
        act.triggered.connect(lambda checked=False: self.auswahl_loeschen())

    def set_snap_to_grid(self, enabled: bool):
        self._snap_to_grid = enabled
        grid = self.GRID if enabled else 0
        for child in self.findChildren(VCWidget):
            child.set_snap_grid(grid)

    # ── Drag & Drop ──────────────────────────────────────────────────────────

    _MIME_FUNCTION = "application/x-lightos-function"
    _MIME_SNAPSHOT  = "application/x-lightos-snapshot"
    _MIME_SNAP      = "application/x-lightos-snap"   # Bibliothek-Snap (Farbe/Look)

    def _accepts(self, md) -> bool:
        return (md.hasFormat(self._MIME_FUNCTION)
                or md.hasFormat(self._MIME_SNAPSHOT)
                or md.hasFormat(self._MIME_SNAP))

    def dragEnterEvent(self, event):
        if self._accepts(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._accepts(event.mimeData()):
            event.acceptProposedAction()
            self._update_drag_highlight(event)
        else:
            event.ignore()
            self._clear_drag_highlight()

    def dragLeaveEvent(self, event):
        # Verlaesst der Drag die Canvas (oder wird er abgebrochen), das Ziel-
        # Highlight ausblenden.
        self._clear_drag_highlight()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        # Beim Loslassen das Drag-Highlight in jedem Fall ausblenden (auch wenn der
        # Drop gleich verworfen wird) — sonst bliebe der Rahmen stehen.
        self._clear_drag_highlight()
        if not self._edit_mode:
            event.ignore()
            return

        md = event.mimeData()
        pos = event.position().toPoint()

        # Ziel-Widget unter dem Mauszeiger suchen (wie in mousePressEvent).
        # Funktions-Drops akzeptieren jetzt auch Farbe/Encoder/XY/SpeedDial — die
        # konkrete Zuordnung passiert in apply_drop je nach Widget-Typ.
        target = None
        droppable = self._droppable_types()
        child = self.childAt(pos)
        if child is not None:
            if isinstance(child, droppable):
                target = child
            else:
                p = child.parent()
                while p is not None and not isinstance(p, VCCanvas):
                    if isinstance(p, droppable):
                        target = p
                        break
                    p = p.parent()

        if md.hasFormat(self._MIME_FUNCTION):
            try:
                fid = int(md.data(self._MIME_FUNCTION).data().decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                event.ignore()
                return
            self.apply_drop(function_id=fid, pos=pos, target=target, interactive=True)

        elif md.hasFormat(self._MIME_SNAPSHOT):
            try:
                idx = int(md.data(self._MIME_SNAPSHOT).data().decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                event.ignore()
                return
            self.apply_drop(snapshot_index=idx, pos=pos, target=target)

        elif md.hasFormat(self._MIME_SNAP):
            try:
                sid = int(md.data(self._MIME_SNAP).data().decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                event.ignore()
                return
            self.apply_drop(snap_id=sid, pos=pos, target=target)

        else:
            event.ignore()
            return

        event.acceptProposedAction()

    @staticmethod
    def _droppable_types():
        """Widget-Typen, die einen Funktions-Drop direkt annehmen."""
        from .vc_button import VCButton
        from .vc_slider import VCSlider
        from .vc_color import VCColor
        from .vc_encoder import VCEncoder
        from .vc_xypad import VCXYPad
        from .vc_speedial import VCSpeedDial
        from .vc_stepper import VCStepper
        from .vc_effect_display import VCEffectDisplay
        from .vc_effect_editor import VCEffectEditor
        from .vc_bus_selector import VCBusSelector
        from .vc_tempo_bus_controller import VCTempoBusController
        return (VCButton, VCSlider, VCColor, VCEncoder, VCXYPad, VCSpeedDial,
                VCStepper, VCEffectDisplay, VCEffectEditor, VCBusSelector,
                VCTempoBusController)

    # ── Drag-Feedback: Ziel-Widget gruen/rot umrahmen ─────────────────────────
    #
    # Beim Ziehen eines Effekts (Funktions-MIME) ueber die Canvas zeigt ein
    # transientes Overlay, ob der Drop auf dem Widget unterm Cursor sinnvoll
    # bindet (gruen) oder nicht (rot) — bevor man loslaesst.

    def _update_drag_highlight(self, event):
        """dragMove-Handler: Ziel unterm Cursor ermitteln und gruen/rot umrahmen.
        Nur fuer Effekt-(Funktions-)Drops im Bearbeiten-Modus — Snapshot/Snap und
        der Betriebs-Modus zeigen kein Feedback (dort gilt die alte, stumme Logik)."""
        md = event.mimeData()
        if not self._edit_mode or not md.hasFormat(self._MIME_FUNCTION):
            self._clear_drag_highlight()
            return
        try:
            fid = int(md.data(self._MIME_FUNCTION).data().decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._clear_drag_highlight()
            return
        target, valid = self._drag_highlight_info(event.position().toPoint(), fid)
        if target is None:
            self._clear_drag_highlight()      # leere Flaeche -> kein Rahmen
        else:
            self._show_drag_highlight(target, valid)

    def _drag_highlight_info(self, pos, fid):
        """``(ziel_widget, gueltig)`` fuers Drag-Feedback an Position ``pos``.
        ``ziel_widget`` ist das naechste VCWidget unterm Cursor (oder None ueber
        leerer Flaeche); ``gueltig`` = der Effekt ``fid`` bindet dort sinnvoll."""
        w = self._vc_widget_under(pos)
        if w is None:
            return None, False
        return w, self._drag_target_valid(w, fid)

    def _vc_widget_under(self, pos):
        """Naechstes VCWidget unter ``pos`` (Qt-Innenkinder wie QSlider hochlaufen)."""
        w = self.childAt(pos)
        while w is not None and not isinstance(w, VCWidget):
            w = w.parent()
        return w if isinstance(w, VCWidget) else None

    def _drag_target_valid(self, w, fid) -> bool:
        """Nimmt das Widget ``w`` den Effekt ``fid`` sinnvoll an? Erst die
        Typ-Huerde (``_droppable_types``), dann der Capability-Abgleich gegen die
        Live-Faehigkeiten des Effekts."""
        if not isinstance(w, self._droppable_types()):
            return False
        return self._effect_fits_widget(w, self._drag_caps_for(fid))

    def _drag_caps_for(self, fid):
        """Capabilities des gezogenen Effekts — pro Drag gecacht, weil dragMove
        sehr oft feuert. ``_clear_drag_highlight`` setzt den Cache zurueck."""
        if self._drag_caps_fid != fid or self._drag_caps is None:
            from .vc_effect_meta import function_capabilities
            self._drag_caps_fid = fid
            self._drag_caps = function_capabilities(fid)
        return self._drag_caps

    @staticmethod
    def _caps_have_numeric_param(caps) -> bool:
        """Hat der Effekt einen live-steuerbaren Zahl-Parameter (Speed/Helligkeit/
        beliebiger int/float)? -> Fader/Encoder/Stepper koennen sinnvoll binden."""
        if getattr(caps, "has_speed", False) or getattr(caps, "has_intensity", False):
            return True
        for s in getattr(caps, "param_specs", []):
            if (getattr(s, "kind", "") in ("int", "float")
                    and getattr(s, "live_editable", True)
                    and getattr(s, "mappable", True)):
                return True
        return False

    @staticmethod
    def _caps_have_step_param(caps) -> bool:
        """Hat der Effekt einen diskreten int/bool/select-Parameter?"""
        return any(
            getattr(spec, "kind", "") in ("int", "bool", "select")
            and getattr(spec, "live_editable", True)
            and getattr(spec, "mappable", True)
            for spec in getattr(caps, "param_specs", [])
        )

    def _effect_fits_widget(self, w, caps) -> bool:
        """Capability-Abgleich Effekt<->Widget-Typ (vgl. _apply_function_to_special):
        spiegelt, was der Drop tatsaechlich binden wuerde."""
        from .vc_button import VCButton
        from .vc_slider import VCSlider
        from .vc_color import VCColor
        from .vc_encoder import VCEncoder
        from .vc_xypad import VCXYPad
        from .vc_speedial import VCSpeedDial
        from .vc_stepper import VCStepper
        from .vc_effect_display import VCEffectDisplay
        from .vc_effect_editor import VCEffectEditor
        from .vc_bus_selector import VCBusSelector
        if isinstance(w, (VCButton, VCEffectDisplay)):
            return True                                  # togglen / anzeigen: jede Funktion
        if isinstance(w, VCEffectEditor):
            return bool(getattr(caps, "has_params", False))
        if isinstance(w, (VCSlider, VCEncoder)):
            return self._caps_have_numeric_param(caps)   # braucht steuerbaren Zahl-Param
        if isinstance(w, VCStepper):
            return self._caps_have_step_param(caps)
        if isinstance(w, VCSpeedDial):
            return bool(getattr(caps, "has_speed", False))
        if isinstance(w, VCBusSelector):
            return bool(getattr(caps, "is_tempo_syncable", False))
        from .vc_tempo_bus_controller import VCTempoBusController
        if isinstance(w, VCTempoBusController):
            return bool(getattr(caps, "is_tempo_syncable", False))
        if isinstance(w, VCColor):
            return bool(getattr(caps, "has_colors", False))
        if isinstance(w, VCXYPad):
            return bool(getattr(caps, "has_movement", False))
        return False

    def _show_drag_highlight(self, target, valid: bool):
        """Overlay ueber ``target`` (in Canvas-Koordinaten) positionieren + zeigen."""
        if self._drag_overlay is None:
            self._drag_overlay = _DragTargetOverlay(self)
        tl = target.mapTo(self, QPoint(0, 0))
        self._drag_overlay.show_over(QRect(tl, target.size()), valid)

    def _clear_drag_highlight(self):
        """Drag-Feedback ausblenden und den Capability-Cache zuruecksetzen."""
        self._drag_caps_fid = None
        self._drag_caps = None
        if self._drag_overlay is not None:
            self._drag_overlay.hide()

    # ── apply_drop (testbar ohne echten Drag) ────────────────────────────────

    def apply_drop(self, **kwargs):
        """Wie :meth:`_apply_drop` — danach ziehen offene Ueberschneidungs-
        Hinweise anderer Bedienelemente nach (ENG-41), auch nach Abbruch."""
        try:
            return self._apply_drop(**kwargs)
        finally:
            belegung_geaendert()

    def _apply_drop(self, *, function_id=None, snapshot_index=None, snap_id=None,
                    pos=None, target=None, interactive: bool = False):
        """Fuehrt den Drop aus: Funktion, Snapshot oder Bibliothek-Snap (Farbe/Look)
        auf ein Ziel-Widget oder das leere Canvas anwenden.

        Args:
            function_id:    Funktions-ID eines Effekts/Matrix/Scene (oder None).
            snapshot_index: Snapshot-Index (oder None).
            snap_id:        Bibliothek-Snap-ID (Farbe/Look) (oder None).
            pos:            QPoint der Drop-Position (benoetigt wenn target None).
            target:         VCButton oder VCSlider unter dem Mauszeiger, oder None
                            fuer leeres Canvas.
        Reihenfolge der Prioritaet: function_id > snapshot_index > snap_id.
        """
        from .vc_button import VCButton, ButtonAction
        from .vc_slider import VCSlider, SliderMode

        # VCB-48: Ablage auf die freie Flaeche eines OFFENEN Pop-up-Felds ->
        # neue Elemente gehoeren ins Feld (sonst laegen sie verdeckt darunter).
        feld = self._offenes_popup_an(pos) if target is None else None

        if function_id is not None:
            # WS1: gefuehrter Smart-Drop auf leeres Canvas (statt fixem Toggle-Button).
            # Nur im interaktiven Pfad (echter Drag&Drop); Direktaufrufe/Tests bleiben
            # beim alten, stummen Verhalten (interactive=False).
            if interactive and target is None:
                # Drop aufs leere Canvas -> Checkbox-Karte (Mehrfachauswahl), je
                # angekreuztem Aspekt ein vorverdrahtetes Widget in EINEM Undo.
                from .vc_drop_panel import VCDropPanel
                panel = VCDropPanel(function_id, parent=self)
                results = panel.run()
                if not results:
                    return
                created = self.build_from_smart_results(
                    results, pos=pos, box=getattr(panel, "box_mode", False))
                self._drop_ins_popup(feld, created, pos)
                return
            # Funktionsnamen fuer Caption ermitteln
            fn_name: str | None = None
            try:
                from src.core.engine.function_manager import get_function_manager
                fn = get_function_manager().get(function_id)
                fn_name = fn.name if fn is not None else None
            except Exception:
                pass

            if isinstance(target, VCSlider):
                # Phase E: haelt der Fader schon einen Effekt, wird der neue
                # ANGEHAENGT (gekoppelt) statt ersetzt; sonst frisch binden.
                already_bound = (target.function_id is not None) or bool(target.function_ids)
                if already_bound:
                    # Doppelbelegungs-Schutz: statt stumm zu koppeln entscheidet der
                    # Resolver. Phase 2/nicht-interaktiv -> Default 'couple' (Verhalten
                    # unveraendert); Phase 3 reicht die Erklaer-Karten-Wahl ein.
                    if not self._resolve_coupling_conflict(
                            target, function_id, aspect=self._widget_aspect(target),
                            interactive=interactive):
                        return
                    if target.mode not in (SliderMode.EFFECT_INTENSITY,
                                           SliderMode.EFFECT_SPEED,
                                           SliderMode.EFFECT_PARAM):
                        target.mode = SliderMode.EFFECT_PARAM
                    target.update()
                else:
                    # Effekt-Parameter-Fader konfigurieren
                    target.mode = SliderMode.EFFECT_PARAM
                    target.function_id = function_id
                    try:
                        from src.core.engine import effect_live
                        default_key = effect_live.default_param_key(function_id)
                        if default_key:
                            target.param_key = default_key
                    except Exception:
                        pass
                    if fn_name and getattr(target, "caption", None) in (None, "", "Fader"):
                        target.caption = fn_name
                    target.update()

            elif isinstance(target, VCButton):
                # Funktions-Buttons koennen wie Slider mehrere Ziele koppeln:
                # ein weiterer Drop wird angehaengt statt die erste Bindung zu
                # ersetzen. Andere Button-Arten (Executor, Snapshot, …) werden
                # weiterhin bewusst in einen Funktions-Toggle umgewandelt.
                function_button = target.action in (
                    ButtonAction.FUNCTION_TOGGLE,
                    ButtonAction.FUNCTION_FLASH,
                )
                already_bound = function_button and (
                    target.function_id is not None or bool(target.function_ids)
                )
                if already_bound:
                    if not self._resolve_coupling_conflict(
                            target, function_id, aspect="toggle",
                            interactive=interactive):
                        return
                else:
                    target.action = ButtonAction.FUNCTION_TOGGLE
                    target.function_id = function_id
                    target.function_ids = []
                if fn_name and getattr(target, "caption", None) in (None, "", "Button"):
                    target.caption = fn_name
                target.update()

            elif self._apply_function_to_special(target, function_id, fn_name,
                                                 interactive=interactive):
                # Farbe / Encoder / XY-Pad / SpeedDial haben den Drop verarbeitet.
                pass

            else:
                # Leeres Canvas → neuen Button anlegen
                drop_pos = pos if pos is not None else QPoint(40, 40)
                w = self._add_widget("VCButton", drop_pos)
                if w is not None:
                    w.action = ButtonAction.FUNCTION_TOGGLE
                    w.function_id = function_id
                    if fn_name:
                        w.caption = fn_name
                    w.setVisible(self.on_active_bank(w))
                    w.show()
                    self._drop_ins_popup(feld, [w], drop_pos)

        elif snapshot_index is not None:
            if isinstance(target, VCButton):
                target.action = ButtonAction.SNAPSHOT
                target.snapshot_index = snapshot_index
                target.update()

            else:
                drop_pos = pos if pos is not None else QPoint(40, 40)
                w = self._add_widget("VCButton", drop_pos)
                if w is not None:
                    w.action = ButtonAction.SNAPSHOT
                    w.snapshot_index = snapshot_index
                    w.setVisible(self.on_active_bank(w))
                    w.show()
                    self._drop_ins_popup(feld, [w], drop_pos)

        elif snap_id is not None:
            if isinstance(target, VCButton):
                self._assign_snap_to_button(target, snap_id)
            else:
                drop_pos = pos if pos is not None else QPoint(40, 40)
                w = self._add_widget("VCButton", drop_pos)
                if w is not None:
                    self._assign_snap_to_button(w, snap_id)
                    w.setVisible(self.on_active_bank(w))
                    w.show()
                    self._drop_ins_popup(feld, [w], drop_pos)

    def _offenes_popup_an(self, pos):
        """VCB-48: oberstes OFFENES (sichtbares) Pop-up-Feld an ``pos`` — oder None."""
        if pos is None:
            return None
        from . import vc_popup
        treffer = None
        for f in vc_popup.alle_popups(self):
            if self.soll_sichtbar(f) and f.geometry().contains(pos):
                treffer = f          # letzter Treffer liegt im Stapel zuoberst
        return treffer

    def _drop_ins_popup(self, feld, widgets, pos) -> None:
        """VCB-48: frisch per Drop angelegte Widgets in das offene Pop-up-Feld
        ``feld`` umhaengen (Position relativ zum Feld, in dessen Inhaltsflaeche).
        Rahmen bleiben auf der Konsole (keine verschachtelten Rahmen). Der
        Undo-Punkt liegt schon VOR dem Anlegen — ein Strg+Z nimmt alles zurueck."""
        if feld is None or not widgets:
            return
        from .vc_frame import VCFrame
        grid = self.GRID if self._snap_to_grid else 0
        cr = feld._content_rect()
        for w in widgets:
            if w is None or isinstance(w, VCFrame):
                continue
            local = feld.mapFrom(self, w.pos())
            lx = min(max(local.x(), cr.x()), max(cr.x(), cr.right() - w.width()))
            ly = min(max(local.y(), cr.y()), max(cr.y(), cr.bottom() - w.height()))
            if grid > 0:
                lx = round(lx / grid) * grid
                ly = round(ly / grid) * grid
            feld.add_child_to_page(w, feld._current_page)
            w.set_snap_grid(grid)
            w.move(lx, ly)
            w.raise_()
            w.update()
        feld.update()
        self.popups_nach_oben()
        self._update_content_extent()

    def _build_from_smart_result(self, res, pos):
        """WS1: erzeugt aus einem SmartDropResult ein vorverdrahtetes VC-Widget."""
        from .vc_button import VCButton, ButtonAction
        from .vc_slider import VCSlider, SliderMode
        drop_pos = pos if pos is not None else QPoint(40, 40)

        # Sammel-Option: alle Live-Regler des Effekts erzeugen (kein Einzel-Widget).
        if res.widget_type == "BULK":
            try:
                from src.core.engine import effect_live
                pkeys = [getattr(s, "key", "")
                          for s in effect_live.list_params(res.function_id)
                          if getattr(s, "kind", "") in ("int", "float", "bool", "select")
                          and getattr(s, "live_editable", True)
                          and getattr(s, "mappable", True)]
                akeys = [k for k, _l in effect_live.list_actions(res.function_id)]
                self.add_live_controls(res.function_id, pkeys, akeys,
                                       origin=None if pos is None else None)
            except Exception as e:
                print(f"[VCCanvas] smart-drop bulk error: {e}")
            return

        w = self._add_widget(res.widget_type, drop_pos)
        if w is None:
            return
        fid = res.function_id
        wt = res.widget_type
        if wt == "VCButton":
            w.action = res.action or ButtonAction.FUNCTION_TOGGLE
            w.function_id = fid
            if res.effect_action_key:
                w.effect_action_key = res.effect_action_key
        elif wt == "VCSlider":
            w.mode = res.slider_mode or SliderMode.EFFECT_INTENSITY
            w.function_id = fid
            if res.param_key:
                w.param_key = res.param_key
        elif wt == "VCEncoder":
            w.function_id = fid
            if res.param_key:
                w.param_key = res.param_key
        elif wt == "VCStepper":
            w.function_id = fid
            if res.param_key:
                w.param_key = res.param_key
        elif wt == "VCSpeedDial":
            from .vc_speedial import SpeedTarget
            w.target_mode = getattr(res, "speed_target", None) or SpeedTarget.FUNCTION
            w.function_id = fid
        elif wt == "VCEffectColors":
            w.function_id = fid
        elif wt == "VCXYPad":
            # Bewegungs-Aspekt (EFX): Feld-Modus steuert Zentrum/Groesse.
            w.mode = "area"
            w.efx_function_id = fid
        elif wt == "VCBusSelector":
            w.function_id = fid
        # Phase E: optionale Multi-Effekt-Kopplung aus dem SmartDropResult
        # uebernehmen (nur Widgets, die die Felder kennen).
        _extra_ids = [int(i) for i in getattr(res, "function_ids", []) if str(i).lstrip("-").isdigit()]
        if _extra_ids and hasattr(w, "function_ids"):
            _existing = list(getattr(w, "function_ids", []) or [])
            for _i in _extra_ids:
                if _i != fid and _i not in _existing:
                    _existing.append(_i)
            w.function_ids = _existing
        _pkpi = getattr(res, "param_keys_per_id", None)
        if _pkpi and hasattr(w, "param_keys_per_id"):
            _clean: dict[int, str] = {}
            for _k, _v in _pkpi.items():
                try:
                    _clean[int(_k)] = str(_v)
                except (TypeError, ValueError):
                    pass
            w.param_keys_per_id = _clean
        if res.caption:
            w.caption = res.caption
        w.setVisible(self.on_active_bank(w))
        w.show()
        return w

    def _apply_function_to_special(self, target, function_id, fn_name,
                                   interactive: bool = False) -> bool:
        """Funktions-Drop auf Farbe / Encoder / XY-Pad / SpeedDial anwenden.
        Gibt True zurück, wenn der Drop von einem dieser Typen verarbeitet wurde."""
        from .vc_color import VCColor, ColorTarget
        from .vc_encoder import VCEncoder
        from .vc_stepper import VCStepper
        from .vc_effect_display import VCEffectDisplay
        from .vc_effect_editor import VCEffectEditor
        from .vc_bus_selector import VCBusSelector
        from .vc_xypad import VCXYPad
        from .vc_speedial import VCSpeedDial, SpeedTarget

        if isinstance(target, VCEffectEditor):
            # Effekt auf die Editor-Box gezogen -> Box an den Effekt binden
            # (Header + Live-Vorschau).
            # Wird die Box auf einen ANDEREN Effekt umgebunden und hat schon
            # Bedien-Widgets (die den ALTEN Effekt steuern), diese erst entfernen
            # (ein Undo-Snapshot, _restoring-Guard) -> keine veralteten Regler,
            # die unsichtbar den falschen Effekt steuern.
            try:
                _old = target.effect_id
                _had = target._control_children()
            except Exception:
                _old, _had = None, []
            if _old is not None and _old != int(function_id) and _had:
                self.push_undo_snapshot(self.to_dict())
                _prev = self._restoring
                self._restoring = True
                try:
                    for _w in list(_had):
                        target._remove_child(_w)
                finally:
                    self._restoring = _prev
            # Beim interaktiven Drop oeffnet sich gleich das Auswahlmenue
            # (open_control_chooser baut nur, wenn die Box danach leer ist).
            target.set_effect(function_id, open_chooser=interactive)
            return True

        if isinstance(target, VCBusSelector):
            target.function_id = function_id
            if fn_name and getattr(target, "caption", None) in (None, "", "Tempo-Bus"):
                target.caption = f"{fn_name} Tempo-Bus"
            target.update()
            return True

        from .vc_tempo_bus_controller import VCTempoBusController
        if isinstance(target, VCTempoBusController):
            # Effekt auf den Controller ziehen -> taktgleich an dessen Bus koppeln
            # (mehrfach moeglich; couple_effect haengt an statt zu ersetzen).
            target.couple_effect(function_id)
            if fn_name and getattr(target, "caption", None) in (None, "", "Tempo-Bus"):
                target.caption = f"{fn_name} Tempo"
            target.update()
            return True

        if isinstance(target, VCColor):
            # Farb-Kachel färbt live die aktive Sequence-Farbe DIESES Effekts.
            target.target = ColorTarget.EFFECT
            target.function_id = function_id
            if fn_name and getattr(target, "caption", None) in (None, "", "Farbe"):
                target.caption = fn_name
            target.update()
            return True

        if isinstance(target, VCEncoder):
            # Encoder verstellt einen Parameter dieses Effekts relativ.
            target.function_id = function_id
            try:
                from src.core.engine import effect_live
                dk = effect_live.default_param_key(function_id)
                if dk:
                    target.param_key = dk
            except Exception:
                pass
            if fn_name and getattr(target, "caption", None) in (None, "", "Encoder"):
                target.caption = fn_name
            target.update()
            return True

        if isinstance(target, VCStepper):
            # Schrittwahl braucht einen diskreten int/bool/select-Parameter.
            target.function_id = function_id
            try:
                from src.core.engine import effect_live
                dk = next(
                    (
                        spec.key for spec in effect_live.list_params(function_id)
                        if spec.kind in ("int", "bool", "select")
                        and getattr(spec, "live_editable", True)
                        and getattr(spec, "mappable", True)
                    ),
                    None,
                )
                if dk:
                    target.param_key = dk
            except Exception:
                pass
            if fn_name and getattr(target, "caption", None) in (None, "", "Anzahl"):
                target.caption = fn_name
            target.update()
            return True

        if isinstance(target, VCEffectDisplay):
            # Live-Anzeige rendert genau diesen Effekt (keine Bedien-Aspekte).
            target.function_id = function_id
            if fn_name and getattr(target, "caption", None) in (None, "", "Effekt"):
                target.caption = fn_name
            target.update()
            return True

        if isinstance(target, VCXYPad):
            # XY-Pad im Feld-Modus steuert Zentrum/Größe dieses EFX.
            target.mode = "area"
            target.efx_function_id = function_id
            if fn_name and getattr(target, "caption", None) in (None, "", "XY Pad"):
                target.caption = fn_name
            target.update()
            return True

        if isinstance(target, VCSpeedDial):
            # Speed-Dial steuert das Tempo dieser Funktion/dieses Effekts.
            # Phase E: haelt der Dial schon einen Effekt, neuen ANHAENGEN statt
            # ersetzen (so koppelt man mehrere Effekte an EINEN Tempo-Regler).
            already_bound = (target.function_id is not None) or bool(target.function_ids)
            if already_bound:
                # Doppelbelegungs-Schutz wie beim Slider; Rueckgabewert wird jetzt
                # beachtet (frueher ignoriert -> latenter Bug).
                if not self._resolve_coupling_conflict(
                        target, function_id, aspect="tempo", interactive=interactive):
                    return True   # Drop verarbeitet (No-op/abgelehnt), kein neues Widget
                if target.target_mode not in (SpeedTarget.FUNCTION,
                                               SpeedTarget.TEMPO_BUS_MULT):
                    target.target_mode = SpeedTarget.FUNCTION
            else:
                target.target_mode = SpeedTarget.FUNCTION
                target.function_id = function_id
                if fn_name and getattr(target, "caption", None) in (None, "", "Speed"):
                    target.caption = fn_name
            target.update()
            return True

        return False

    def _couple_effect(self, target, function_id) -> bool:
        """Phase E: haengt einen weiteren Effekt an ein bereits gebundenes Multi-
        Effekt-Widget (z. B. VCButton/VCSlider/VCSpeedDial) an. Dedupliziert gegen die
        Primaer-ID und die bestehende Liste. Gibt False zurueck, wenn der Effekt
        schon gekoppelt ist (nichts zu tun)."""
        try:
            fid = int(function_id)
        except (TypeError, ValueError):
            return False
        ids = list(getattr(target, "function_ids", []) or [])
        primary = getattr(target, "function_id", None)
        if fid == primary or fid in ids:
            return False
        ids.append(fid)
        target.function_ids = ids
        return True

    # ── Doppelbelegungs-Schutz + Widget-Typ-Tausch (Phase 2) ──────────────────

    def _widget_aspect(self, w):
        """Welchen EFFEKT-Aspekt steuert ``w``? -> Vokabular wie ControlKind
        ('tempo'/'intensity'/'colors'/'movement'/'param'/'tempo_bus'/'toggle'/
        'action'); None = keine (relevante) Effekt-Bindung. Basis fuer
        Konflikt-Erkennung + bindungserhaltenden Typ-Tausch."""
        from .vc_slider import VCSlider, SliderMode
        from .vc_speedial import VCSpeedDial, SpeedTarget
        from .vc_encoder import VCEncoder
        from .vc_stepper import VCStepper
        from .vc_effect_colors import VCEffectColors
        from .vc_color import VCColor, ColorTarget
        from .vc_xypad import VCXYPad
        from .vc_bus_selector import VCBusSelector
        from .vc_button import VCButton, ButtonAction
        if isinstance(w, VCSlider):
            return {SliderMode.EFFECT_SPEED: "tempo",
                    SliderMode.EFFECT_INTENSITY: "intensity",
                    SliderMode.EFFECT_PARAM: "param",
                    SliderMode.TEMPO_BUS: "tempo_bus"}.get(getattr(w, "mode", None))
        if isinstance(w, VCSpeedDial):
            if getattr(w, "target_mode", None) == SpeedTarget.TEMPO_BUS_MULT:
                return "tempo_bus"
            return "tempo"
        if isinstance(w, VCEncoder):
            return "param"
        if isinstance(w, VCStepper):
            return "param"
        if isinstance(w, VCEffectColors):
            return "colors"
        if isinstance(w, VCColor):
            return "colors" if getattr(w, "target", None) == ColorTarget.EFFECT else None
        if isinstance(w, VCXYPad):
            return "movement" if getattr(w, "mode", None) == "area" else None
        if isinstance(w, VCBusSelector):
            return "tempo_bus"
        if isinstance(w, VCButton):
            a = getattr(w, "action", None)
            if a in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH):
                return "toggle"
            if a == ButtonAction.EFFECT_ACTION:
                return "action"
        return None

    def _effect_ids_of(self, w) -> set:
        """Alle Effekt-/Funktions-IDs, die ``w`` bindet (function_id +
        function_ids + efx_function_id)."""
        ids = set()
        # effect_id: die VCEffectEditor-Box bindet ihren Effekt hierueber (nicht
        # ueber function_id) -> aufnehmen, damit die Box als Einheit mit-leuchtet.
        for attr in ("function_id", "efx_function_id", "effect_id"):
            v = getattr(w, attr, None)
            if isinstance(v, int):
                ids.add(v)
        for v in (getattr(w, "function_ids", None) or []):
            if isinstance(v, int):
                ids.add(v)
        return ids

    def effect_binding_owners(self, function_id, aspect=None, exclude=None) -> list:
        """Captions aller Widgets, die ``function_id`` bereits steuern — optional
        nur fuer einen bestimmten ``aspect`` (siehe _widget_aspect). Vorbild:
        key_binding_owners. Basis fuer den Doppelbelegungs-Schutz (Phase-3-Karte:
        „Tempo -> liegt schon auf Fader 3")."""
        owners: list = []
        try:
            fid = int(function_id)
        except (TypeError, ValueError):
            return owners
        try:
            widgets = self.findChildren(VCWidget)
        except RuntimeError:
            return owners
        for w in widgets:
            if w is exclude:
                continue
            if fid not in self._effect_ids_of(w):
                continue
            if aspect is not None and self._widget_aspect(w) != aspect:
                continue
            owners.append(getattr(w, "caption", "") or w.__class__.__name__)
        return owners

    def highlight_effects(self, fids, exclude=None):
        """Hebt alle Widgets hervor (oranger Glow), die einen der Effekte aus
        ``fids`` steuern — macht die Gruppe „was beeinflusst diesen Effekt"
        sichtbar (Antippen eines Widgets ODER Auswahl eines Effekts in der
        Bibliothek). Leeres/None ``fids`` -> Hervorhebung komplett aufheben.
        Nur im Bearbeiten-Modus aktiv — im Betrieb stoert der Glow live laufende
        Widgets nicht."""
        want: set = set()
        if self._edit_mode:
            for f in (fids or []):
                try:
                    want.add(int(f))
                except (TypeError, ValueError):
                    pass
        try:
            widgets = self.findChildren(VCWidget)
        except RuntimeError:
            return
        for w in widgets:
            on = False if w is exclude else (bool(want) and bool(self._effect_ids_of(w) & want))
            try:
                w.set_effect_highlight(on)
            except Exception:
                pass

    def clear_effect_highlight(self):
        """Hebt jede Effekt-Gruppen-Hervorhebung auf."""
        self.highlight_effects(None)

    def refresh_effect_badges(self, function_id):
        """UI-14b: Nach einem Live-Color-Edit (ein SEPARATES Farb-Widget mutiert die
        ColorSequence eines Effekts) die Vorschau-Badges aller VCButtons, die diesen
        Effekt binden, neu aufloesen + repainten. Die UI-14-Cache-Invalidierung
        (Sequence-Signatur im Cache-Key) greift sonst erst beim naechsten
        unabhaengigen Repaint/Bank-Wechsel — der gebundene Button zeigt bis dahin die
        alte Farbe. Duck-typed (kein VCButton-Import noetig)."""
        # UI-14c: Im Aktiv-Effekt-Modus (VCColor/VCEffectColors ohne feste
        # function_id und ohne Edit-Slot) liefert der Aufrufer function_id=None.
        # effect_live mutiert dann den aktiven Effekt — also hier dieselbe Aufloesung
        # nachziehen, sonst greift der int(None)-Guard unten und KEIN Badge repaintet.
        if function_id is None:
            try:
                from src.core.engine import effect_live
                _act = effect_live.resolve_target(None)
                function_id = getattr(_act, "id", None)
            except Exception:
                function_id = None
        try:
            fid = int(function_id)
        except (TypeError, ValueError):
            return
        try:
            widgets = self.findChildren(VCWidget)
        except RuntimeError:
            return
        for w in widgets:
            if not hasattr(w, "_color_badge_colors"):
                continue
            if fid not in self._effect_ids_of(w):
                continue
            try:
                w._color_badge_colors()   # re-resolve (Sig geaendert) + Timer-Sync
                w.update()                # Repaint mit den neuen Farben
            except Exception:
                pass

    def _rebind_widget_to(self, target, function_id):
        """Konflikt-Aufloesung 'Ersetzen': biegt ein Multi-Effekt-Widget komplett
        auf EINEN Effekt um (leert function_ids + param_keys_per_id)."""
        try:
            fid = int(function_id)
        except (TypeError, ValueError):
            return
        if hasattr(target, "function_ids"):
            target.function_ids = []
        if hasattr(target, "param_keys_per_id"):
            target.param_keys_per_id = {}
        target.function_id = fid
        target.update()

    def _resolve_coupling_conflict(self, target, function_id, aspect=None, *,
                                   interactive: bool = False,
                                   resolution: "str | None" = None) -> bool:
        """Entscheidet, was beim Drop eines Effekts auf einen BEREITS gebundenen
        Multi-Ziel-Widget passiert — statt stumm zu koppeln:
          'couple'  -> bestehendes _couple_effect (heutiges Verhalten)
          'replace' -> Ziel auf den neuen Effekt umbiegen
          'new'     -> Ziel unangetastet (Aufrufer legt ein neues Widget an)
          'cancel'  -> nichts tun
        Nicht-interaktiv/programmatisch (Tests): ohne ``resolution`` -> Default
        'couple' (Verhalten unveraendert). Interaktiv: ohne ``resolution`` wird die
        Erklaer-Karte (VCConflictCard) gezeigt; „Neues Widget" legt einen
        gleichartigen Regler DANEBEN an (kein stummes Koppeln mehr). Rueckgabe:
        True, wenn am ZIEL etwas gebunden/geaendert wurde (sonst No-op)."""
        if resolution is None:
            if interactive:
                resolution = self._ask_coupling_resolution(target, function_id)
                if resolution == "new":
                    self._spawn_sibling_control(target, function_id)
                    return False        # Ziel unangetastet, neues Widget daneben
                if resolution is None:
                    return False        # Abbruch
            else:
                resolution = "couple"
        if resolution in ("cancel", "new"):
            return False                # explizites 'new' (Tests): reiner No-op
        if resolution == "replace":
            self._rebind_widget_to(target, function_id)
            return True
        return self._couple_effect(target, function_id)

    def _ask_coupling_resolution(self, target, function_id):
        """Zeigt die Erklaer-Karte und liefert 'replace'/'couple'/'new'/None
        (None = Abbruch). Bei UI-Fehlern defensiv 'couple' (nicht blockieren)."""
        try:
            from .vc_conflict_card import VCConflictCard
            from .vc_effect_meta import effect_name
            owners = [getattr(target, "caption", "") or target.__class__.__name__]
            return VCConflictCard(effect_name(function_id), owners, parent=self).run()
        except Exception:
            return "couple"

    def _spawn_sibling_control(self, target, function_id, aspect=None):
        """Konflikt-Aufloesung 'Neues Widget': legt einen GLEICHARTIGEN Regler
        (selber Typ + Aspekt) fuer den neuen Effekt direkt unter dem Ziel an.
        Ein Undo-Schritt."""
        new_type = target.__class__.__name__
        if WIDGET_REGISTRY.get(new_type) is None:
            return None
        if aspect is None:
            aspect = self._widget_aspect(target)
        pos = QPoint(target.x(), target.y() + target.height() + self.GRID)
        self.push_undo_snapshot(self.to_dict())
        _prev = self._restoring
        self._restoring = True
        try:
            w = self._add_widget(new_type, pos)
            if w is None:
                return None
            try:
                w.function_id = int(function_id)
            except (TypeError, ValueError):
                pass
            if hasattr(w, "param_key") and not getattr(w, "param_key", ""):
                try:
                    from src.core.engine import effect_live
                    dk = effect_live.default_param_key(function_id)
                    if dk:
                        w.param_key = dk
                except Exception:
                    pass
            self._prime_widget_for_aspect(w, aspect)
            if not getattr(w, "caption", ""):
                try:
                    from .vc_effect_meta import effect_name
                    w.caption = effect_name(function_id)
                except Exception:
                    pass
            w.setVisible(self.on_active_bank(w))
            w.show()
            w.update()
        finally:
            self._restoring = _prev
        return w

    def _prime_widget_for_aspect(self, w, aspect):
        """Belegt Modus/Ziel eines (frisch getauschten) Widgets so, dass die
        erhaltene Effekt-Bindung fuer ``aspect`` wirkt."""
        from .vc_slider import VCSlider, SliderMode
        from .vc_speedial import VCSpeedDial, SpeedTarget
        from .vc_xypad import VCXYPad
        from .vc_button import VCButton, ButtonAction
        if isinstance(w, VCSlider):
            w.mode = {"tempo": SliderMode.EFFECT_SPEED,
                      "intensity": SliderMode.EFFECT_INTENSITY,
                      "param": SliderMode.EFFECT_PARAM,
                      "tempo_bus": SliderMode.TEMPO_BUS}.get(aspect, SliderMode.EFFECT_PARAM)
        elif isinstance(w, VCSpeedDial):
            w.target_mode = SpeedTarget.FUNCTION
        elif isinstance(w, VCXYPad):
            w.mode = "area"
        elif isinstance(w, VCButton):
            w.action = (ButtonAction.EFFECT_ACTION if aspect == "action"
                        else ButtonAction.FUNCTION_TOGGLE)

    def replace_widget_type(self, widget, new_type, aspect=None):
        """Tauscht den Widget-TYP eines Bedienelements und ERHAELT die Effekt-
        Bindung (function_id(s), param_key(s), efx_function_id, Caption, Position,
        Bank). Fuer die grafische Widget-Galerie / „↔ Widget aendern". Ein
        Undo-Schritt. Gibt das neue Widget zurueck (oder None)."""
        if widget is None or WIDGET_REGISTRY.get(new_type) is None:
            return None
        if widget.__class__.__name__ == new_type:
            return widget
        if aspect is None:
            aspect = self._widget_aspect(widget)
        pos = widget.pos()
        carry = {}
        # WEB-08: ``widget_id`` wandert mit — gemeint ist dasselbe Bedienelement
        # an derselben Stelle, eine Verknuepfung der Handy-Konsole soll halten.
        for attr in ("function_id", "function_ids", "param_keys_per_id",
                     "param_key", "efx_function_id", "caption", "bank",
                     "widget_id"):
            if hasattr(widget, attr):
                carry[attr] = getattr(widget, attr)
        # VCB-30: Vorher-Stand erst SICHERN, aber den Undo-Schritt erst NACH
        # erfolgreichem _add_widget pushen — sonst bleibt bei fehlgeschlagenem
        # Typ-Tausch (new is None) ein Phantom-Undo-Eintrag auf dem Stack. Der Push
        # MUSS ausserhalb des _restoring-Fensters liegen (push_undo_snapshot ist bei
        # _restoring=True ein No-op).
        _pre_snapshot = self.to_dict()
        _prev = self._restoring
        self._restoring = True
        _ok = False
        try:
            new = self._add_widget(new_type, pos)
            if new is None:
                return None
            for attr, val in carry.items():
                if hasattr(new, attr):
                    try:
                        setattr(new, attr, val)
                    except Exception:
                        pass
            self._prime_widget_for_aspect(new, aspect)
            new.setVisible(self.on_active_bank(new))
            new.show()
            new.update()
            self._remove_widget(widget)
            _ok = True
        finally:
            self._restoring = _prev
        if _ok:
            self.push_undo_snapshot(_pre_snapshot)   # _restoring wieder aus -> wirkt; nur bei Erfolg
            # WEB-10: die Kennung ist mitgewandert — Abzeichen und Seitenleiste
            # zeigen jetzt das neue Widget (das evtl. nicht mehr fernbedienbar ist).
            self.handy_seiten_changed.emit()
        return new

    def build_from_smart_results(self, results, pos=None, origin=None, box=False) -> list:
        """Phase 2: baut aus MEHREREN SmartDropResults je ein vorverdrahtetes
        Widget (ueber _build_from_smart_result) und legt sie in einer Reihe ab —
        alles als EIN Undo-Schritt (Muster add_live_controls). ``origin`` =
        Anker-Widget (Reihe darunter), sonst ``pos``. Gibt die erzeugten Widgets
        zurueck (BULK-Results erzeugen eigene Regler und liefern kein Einzel-W)."""
        results = [r for r in (results or []) if r is not None]
        if not results:
            return []
        if origin is not None:
            x0 = origin.x()
            y0 = origin.y() + origin.height() + self.GRID
        elif pos is not None:
            x0, y0 = pos.x(), pos.y()
        else:
            x0, y0 = 40, 40
        created: list = []
        self.push_undo_snapshot(self.to_dict())
        _prev = self._restoring
        self._restoring = True
        try:
            if box:
                created = self._build_box(results, x0, y0)
            else:
                x = x0
                for res in results:
                    w = self._build_from_smart_result(res, QPoint(x, y0))
                    if w is None:
                        continue
                    created.append(w)
                    x += w.width() + self.GRID
        finally:
            self._restoring = _prev
        return created

    def _build_box(self, results, x0, y0) -> list:
        """Welle 4 (L/N): erzeugt eine VCEffectEditor-Box, baut ALLE gewaehlten
        Widgets DARIN (auto-gelabelt via aspect_caption) und bettet eine Live-
        Vorschau ein. Snap-out + Teil-Entfernen erbt die Box von VCFrame.
        BULK (None) bleibt bewusst lose ausserhalb der Box."""
        frame = self._add_widget("VCEffectEditor", QPoint(x0, y0))
        if frame is None:
            return []
        prim = next((r.function_id for r in results
                     if getattr(r, "function_id", None) is not None), None)
        if prim is not None:
            frame.set_effect(int(prim))
        children: list = []
        for res in results:
            w = self._build_from_smart_result(res, QPoint(0, 0))
            if w is not None:               # BULK liefert None -> bleibt lose
                children.append(w)
        pad = self.GRID
        band = (frame._tab_height if frame._show_header else 0) + 2 + frame._preview_h
        total_w = sum(c.width() + pad for c in children) + pad
        max_h = max((c.height() for c in children), default=40)
        frame.resize(max(240, total_w), band + max_h + 2 * pad)
        cx, cy = pad, band + pad
        for w in children:
            frame.add_effect_child(w, frame._current_page)
            w.move(cx, cy)
            cx += w.width() + pad
        frame.setVisible(self.on_active_bank(frame))
        return [frame] + children

    def build_results_into_box(self, box, results) -> list:
        """Baut die gewaehlten SmartDropResults als Bedien-Widgets IN eine
        bestehende VCEffectEditor-Box (ein Undo-Schritt) und legt sie unter dem
        Vorschau-Band in einer Reihe aus. Wird vom ⚙-Auswahlmenue der Box genutzt.
        BULK (None) bleibt bewusst aussen vor."""
        results = [r for r in (results or []) if r is not None]
        if not results:
            return []
        self.push_undo_snapshot(self.to_dict())
        _prev = self._restoring
        self._restoring = True
        created: list = []
        try:
            for res in results:
                w = self._build_from_smart_result(res, QPoint(0, 0))
                if w is None:                 # BULK liefert None -> bleibt lose
                    continue
                box.add_effect_child(w, box._current_page)
                created.append(w)
            try:
                box._relayout_controls()
            except Exception as e:
                print(f"[VCCanvas] _relayout_controls failed: {e}")
        finally:
            self._restoring = _prev
        return created

    def _assign_snap_to_button(self, btn, snap_id):
        """Macht einen VCButton zur Bibliothek-Farb-/Snap-Taste (Standard: Umschalten).
        Setzt die Beschriftung auf den Snap-Namen, wenn noch generisch."""
        from .vc_button import ButtonAction
        if snap_id is None:
            return
        sid = int(snap_id)
        already_library_snap = getattr(btn, "action", None) == ButtonAction.LIBRARY_SNAP
        already_bound = already_library_snap and (
            getattr(btn, "snap_id", None) is not None or bool(getattr(btn, "snap_ids", []))
        )
        btn.action = ButtonAction.LIBRARY_SNAP
        if already_bound:
            primary = getattr(btn, "snap_id", None)
            try:
                primary = int(primary) if primary is not None else None
            except (TypeError, ValueError):
                primary = None
            ids = []
            for raw in (getattr(btn, "snap_ids", []) or []):
                try:
                    iv = int(raw)
                except (TypeError, ValueError):
                    continue
                if iv != primary and iv not in ids:
                    ids.append(iv)
            if sid != primary and sid not in ids:
                ids.append(sid)
            btn.snap_ids = ids
        else:
            btn.snap_id = sid
            btn.snap_ids = []
        btn._snap_active = False
        # BUG-MIDI-STROBE: beim Neu-Zuweisen eines Snaps auch den Anspruch im
        # gemeinsamen Ruhewert-Register abmelden — sonst haelt diese Taste den
        # Ruhewert der alten Kanaele fest, obwohl sie sie nicht mehr schreibt.
        from .vc_button import forget_snap_claims
        forget_snap_claims(btn)
        btn._snap_prev = {}
        try:
            from src.core.engine.snap_library import get_snap_library
            snap = get_snap_library().get(sid)
            if snap is not None and getattr(btn, "caption", None) in (None, "", "Button"):
                btn.caption = snap.name
        except Exception:
            pass
        btn.update()

    # ── Context menu ─────────────────────────────────────────────────────────

    def lang_druck_menue_erlaubt(self) -> bool:
        """UI-114: langes Druecken am Finger oeffnet auf der VC-Flaeche (und auf
        allem darauf) nur im Bearbeiten-Modus ein Menue — im Spielbetrieb nie."""
        return bool(self._edit_mode)

    def _context_menu(self, local_pos: QPoint):
        if not self._edit_mode:
            return
        menu = QMenu(self)
        menu.setTitle("Widget hinzufügen")

        add_menu = menu.addMenu("Hinzufügen")
        for wtype in WIDGET_REGISTRY:
            act = add_menu.addAction(menue_name(wtype))     # VCB-52: deutsch
            act.setData((wtype, local_pos))

        # VCB-48: Pop-up-Felder sind geschlossen unsichtbar — hier lassen sie
        # sich im Bearbeiten-Modus zum Befuellen oeffnen (und wiederfinden).
        from . import vc_popup
        _pops = vc_popup.alle_popups(self)
        if _pops:
            pop_menu = menu.addMenu("Pop-up-Felder")
            for f in _pops:
                a = pop_menu.addAction(f.caption or "(ohne Namen)")
                a.setCheckable(True)
                a.setChecked(f.popup_offen())
                a.triggered.connect(
                    lambda checked=False, ff=f: ff.set_popup_offen(bool(checked)))

        menu.addSeparator()
        act_clear = menu.addAction("Alle löschen")
        # UIC-05: Canvas-Export/Import nur noch über die Toolbar (keine Dopplung im
        # Kontextmenü). Das Menü dient dem Hinzufügen + schnellen Leeren.

        chosen = menu.exec(self.mapToGlobal(local_pos))
        if chosen is None:
            return
        if chosen == act_clear:
            self._push_undo()      # VCB-06: "Alle loeschen" per Strg+Z rueckgaengig
            self._clear()
        elif chosen.data():
            wtype, pos = chosen.data()
            self._add_widget(wtype, pos)

    def _add_widget(self, wtype: str, pos: QPoint, d: dict | None = None):
        cls = WIDGET_REGISTRY.get(wtype)
        if cls is None:
            return
        if d is None and not self._restoring:
            self._push_undo()      # Benutzer legt ein NEUES Widget an -> Undo-Punkt
        w = cls(parent=self)
        w.set_edit_mode(self._edit_mode)
        w.set_snap_grid(self.GRID if self._snap_to_grid else 0)
        if d:
            w.apply_dict(d)
            # WEB-08: ein aus einem Dict gebautes Widget kann eine Kennung
            # mitbringen, die es auf der Flaeche schon gibt (Kopie, Einfuegen).
            # Beim Laden einer ganzen Konsole prueft ``from_dict`` einmal am Ende.
            if not self._laedt_layout:
                self._kennungen_reparieren()
                belegung_geaendert()      # ENG-41: eingefuegt/kopiert
        else:
            snapped = QPoint(
                round(pos.x() / self.GRID) * self.GRID,
                round(pos.y() / self.GRID) * self.GRID,
            )
            w.move(snapped)
            # UI-121 B-09: im Touch-Modus starten neue Widgets um TOUCH_SKALA
            # groesser (Standardgroesse am Finger). Geladene/kopierte Widgets
            # behalten ihre gespeicherte Groesse; ohne Touch bleibt alles gleich.
            from src.ui.virtualconsole.vc_style import touch_aktiv, tz
            if touch_aktiv():
                w.resize(tz(w.width()), tz(w.height()))
            # Neu angelegte Widgets landen auf der aktuell sichtbaren Bank.
            w.bank = self._active_bank
        w.delete_requested.connect(self._on_widget_delete_requested)
        # Verschieben kann das Widget ueber die bisherige Flaeche hinausziehen —
        # dann muss der Scrollweg mitwachsen, sonst ist es spaeter unerreichbar.
        try:
            w.moved.connect(self._on_widget_moved)
        except (AttributeError, RuntimeError):
            pass
        w.setVisible(self.soll_sichtbar(w))
        self.popups_nach_oben()          # VCB-48: neues Widget nicht ueber ein offenes Pop-up
        self._update_content_extent()
        if not self._laedt_layout:
            self.led_rueckmeldung_pruefen()     # MIDI-18
        return w

    def freie_stelle_fuer(self, w, wunsch: QPoint) -> QPoint:
        """VCB-52: freie Stelle fuer das neue Widget ``w`` im sichtbaren Teil
        der Flaeche (Raster eingehalten)."""
        bereich = self.visibleRegion().boundingRect()
        if bereich.width() < w.width() or bereich.height() < w.height():
            bereich = QRect(0, 0, max(self.width(), 800), max(self.height(), 600))
        return freie_stelle(self, w.size(), wunsch, bereich, ohne=w, raster=self.GRID)

    def _on_widget_moved(self, _x=0, _y=0):
        self._update_content_extent()

    def _on_widget_delete_requested(self):
        # STAB-09: sender()-Adapter statt Lambda — die C++-Connection wuerde ein
        # self-fangendes Lambda stark und GC-unsichtbar pinnen.
        w = self.sender()
        if w is not None:
            self._remove_widget(w)

    def add_live_controls(self, function_id, param_keys, action_keys, origin=None):
        """MLV-02: erzeugt passende Regler und Tasten, fest an function_id gebunden."""
        from .vc_button import VCButton, ButtonAction
        from .vc_slider import VCSlider, SliderMode

        labels = {}
        specs = {}
        try:
            from src.core.engine import effect_live
            for s in effect_live.list_params(function_id):
                labels[s.key] = getattr(s, "label", s.key)
                specs[s.key] = s
        except Exception:
            pass
        try:
            from src.ui.widgets.matrix_live_dialog import ACTION_LABELS
        except Exception:
            ACTION_LABELS = {}

        if origin is not None:
            x0, y0 = origin.x(), origin.y() + origin.height() + self.GRID
        else:
            x0, y0 = 40, 40
        gap = self.GRID
        created = []

        # Das ganze Kit soll EIN Undo-Schritt sein: einmal den Vorher-Stand sichern,
        # dann die Pro-Widget-Undo-Punkte waehrend des Aufbaus unterdruecken
        # (_restoring deaktiviert die _push_undo-Hooks in _add_widget).
        self.push_undo_snapshot(self.to_dict())
        _prev_restoring = self._restoring
        self._restoring = True
        try:
            x = x0
            for key in (param_keys or []):
                spec = specs.get(key)
                kind = getattr(spec, "kind", "float")
                try:
                    small_int = (kind == "int"
                                 and (float(spec.max) - float(spec.min)) <= 64)
                except (TypeError, ValueError, AttributeError):
                    small_int = False
                widget_type = ("VCStepper"
                               if kind in ("bool", "select") or small_int
                               else "VCSlider")
                w = self._add_widget(widget_type, QPoint(x, y0))
                if w is None:
                    continue
                if isinstance(w, VCSlider):
                    w.mode = SliderMode.EFFECT_PARAM
                w.function_id = function_id
                w.param_key = key
                w.caption = labels.get(key, key)
                w.update()
                w.show()
                created.append(w)
                x += w.width() + gap

            if action_keys:
                x = x0
                # VCB-29: Reihe dynamisch unter die TATSAECHLICHE Faderhoehe legen
                # (created enthaelt bisher nur die erste Reihe = Fader/Stepper) statt
                # fix +200 — sonst Ueberlappung (hohe Fader) oder Leerraum (kleine).
                _row_h = max((w.height() for w in created), default=0)
                yb = y0 + _row_h + gap     # Reihe unter den Fadern
                for akey in action_keys:
                    w = self._add_widget("VCButton", QPoint(x, yb))
                    if w is None:
                        continue
                    w.action = ButtonAction.EFFECT_ACTION
                    w.function_id = function_id
                    w.effect_action_key = akey
                    w.caption = ACTION_LABELS.get(akey, akey)
                    w.update()
                    w.show()
                    created.append(w)
                    x += w.width() + gap
        finally:
            self._restoring = _prev_restoring
            belegung_geaendert()      # ENG-41: neue Effekt-Fader mit festem Ziel
        return created

    def handle_drag_drop(self, widget):
        """FRM-01: Reparenting nach einem Drag. Liegt der Widget-Mittelpunkt über
        einem Frame, wird das Widget dessen Kind (Position relativ zum Frame); wird
        es aus einem Frame heraus gezogen, kehrt es auf den Canvas zurück. Frames
        selbst werden nicht verschachtelt.

        FRM-02: Ein aktiver Effekt-Glow (``QGraphicsDropShadowEffect`` aus
        ``set_effect_highlight``) ueberlebt das ``setParent()`` — Qt rendert das
        Widget dann ueber ein Offscreen-Pixmap mit einem unter dem ALTEN Parent
        berechneten Clip-Rechteck, das nie neu berechnet wird → das Widget zeichnet
        nichts mehr und wirkt geloescht. Darum den Glow VOR dem Umhaengen loesen,
        danach ``raise_()`` (Z-Order) + Frame neu zeichnen und den Glow frisch
        setzen. Beim Drop wird die Position zusaetzlich aufs Grid gerundet."""
        from .vc_frame import VCFrame
        if isinstance(widget, VCFrame):
            return
        center_canvas = self.mapFromGlobal(widget.mapToGlobal(widget.rect().center()))
        # FRM-03: Ziel-Frame NUR unter den auf der aktiven Bank sichtbaren Frames
        # suchen. Frames anderer Baenke liegen (unsichtbar) an derselben Geometrie —
        # ohne diesen Filter gewann immer das zuerst erstellte (= Bank 1), egal auf
        # welcher Bank man wirklich ablegt. Bei Ueberlappung auf DERSELBEN Bank das
        # OBERSTE waehlen: kein `break`, der letzte Treffer in der Kind-/Stapel-
        # reihenfolge liegt zuoberst (raise_() haengt das Widget hinten an).
        target = None
        for f in self.findChildren(VCFrame, options=Qt.FindChildOption.FindDirectChildrenOnly):
            # VCB-48: ein geschlossenes Pop-up-Feld ist kein Ablageziel.
            if f is widget or not self.soll_sichtbar(f):
                continue
            if f.geometry().contains(center_canvas):
                target = f
        parent = widget.parent()
        grid = self.GRID if self._snap_to_grid else 0

        from . import vc_popup
        if (target is not None and parent is not target and target.is_popup()
                and (vc_popup.ist_popup_taste(widget)
                     or vc_popup.enthaelt_popup_elemente(widget))):
            # VCB-48: keine Pop-up-Taste in ein Pop-up-Feld — zurueck an den
            # Ausgangsplatz, mit Hinweis.
            vc_popup.hinweis(self, vc_popup.HINWEIS_TASTE_IM_POPUP)
            orig = getattr(widget, "_orig_rect", None)
            if orig is not None and orig.isValid():
                widget.setGeometry(orig)
            widget.update()
            return

        if target is not None and parent is not target:
            # In den Frame hinein.
            local = target.mapFromGlobal(widget.mapToGlobal(QPoint(0, 0)))
            cr = target._content_rect()
            lx = min(max(local.x(), cr.x()), max(cr.x(), cr.right() - widget.width()))
            ly = min(max(local.y(), cr.y()), max(cr.y(), cr.bottom() - widget.height()))
            if grid > 0:
                lx = round(lx / grid) * grid
                ly = round(ly / grid) * grid
            had_hl = self._detach_highlight(widget)        # FRM-02: Glow loesen
            target.add_child_to_page(widget, target._current_page)
            widget.set_snap_grid(grid)
            widget.move(lx, ly)
            widget.raise_()                                # sonst unten im Stapel -> verdeckt
            self._reattach_highlight(widget, had_hl)       # frisches Effekt-Objekt
            widget.update()
            target.update()                                # Frame-Backing-Store auffrischen
        elif target is None and isinstance(parent, VCFrame):
            # Aus dem Frame heraus -> zurück auf den Canvas.
            canvas_tl = self.mapFromGlobal(widget.mapToGlobal(QPoint(0, 0)))
            nx, ny = max(0, canvas_tl.x()), max(0, canvas_tl.y())
            if grid > 0:
                nx = round(nx / grid) * grid
                ny = round(ny / grid) * grid
            had_hl = self._detach_highlight(widget)        # FRM-02: Glow loesen
            widget.setParent(self)
            widget.setProperty("vc_page", None)
            widget.set_edit_mode(self._edit_mode)
            widget.set_snap_grid(grid)
            widget.bank = self._active_bank
            widget.move(nx, ny)
            widget.raise_()
            widget.setVisible(self.on_active_bank(widget))
            self._reattach_highlight(widget, had_hl)
            widget.show()
            widget.update()
        # ENG-41: in einen/aus einem Solo-Frame gezogen -> andere Exklusiv-Gruppe.
        belegung_geaendert()
        self.popups_nach_oben()

    @staticmethod
    def _detach_highlight(widget) -> bool:
        """Entfernt einen aktiven Effekt-Glow VOR einem Reparent (FRM-02) und meldet,
        ob er an war. Der ``QGraphicsDropShadowEffect`` wuerde ``setParent()`` sonst
        mit einem veralteten Offscreen-Clip ueberleben und das Widget verschwindet."""
        had = bool(getattr(widget, "_effect_highlight", False))
        if had:
            try:
                widget.set_effect_highlight(False)
            except Exception:
                pass
        return had

    @staticmethod
    def _reattach_highlight(widget, had: bool):
        """Setzt den Effekt-Glow nach dem Reparent neu — frisches Effekt-Objekt unter
        dem neuen Parent (korrektes Clip-Rechteck)."""
        if had:
            try:
                widget.set_effect_highlight(True)
            except Exception:
                pass

    @staticmethod
    def _snap_ansprueche_abmelden(widget) -> None:
        """VCB-46: eine Taste, die von der Flaeche verschwindet, meldet ihre
        Snap-Ansprueche ab — auch Tasten IN einem geloeschten Rahmen. Sonst
        bliebe eine aktive Taste mit Haken „übersteuert laufende Dimmer-Effekte“
        als Halter stehen und ihr Vorrang gaelte ohne Taste weiter. Geschrieben
        wird dabei nichts (wie beim Show-Neuladen)."""
        from .vc_button import VCButton, forget_snap_claims
        try:
            betroffen = [widget] + list(widget.findChildren(VCButton))
        except RuntimeError:
            return                      # schon abgebaut
        for w in betroffen:
            if isinstance(w, VCButton):
                w._snap_active = False
                w._snap_prev = {}
                forget_snap_claims(w)

    def _gehaltene_loslassen(self, widget) -> None:
        """WEB-12 (Codex zu #1039): eine gedrueckt gehaltene Taste (Handy,
        MIDI) vor dem Loeschen/Typ-Tausch loslassen. Sonst findet das spaetere
        Loslassen die Kennung nicht mehr, und Flash oder Blackout bleibt
        haengen — auch beim Laden einer Show (``_clear``)."""
        from .vc_button import VCButton
        # CDX-72: Widgets mit eigenen Programmer-Werten (Raum-Pad) geben sie
        # hier frei — unabhaengig vom Lock. hideEvent darf das nicht, weil ein
        # Bankwechsel ein eingerastetes Ziel bewusst behaelt.
        try:
            alle = [widget] + list(widget.findChildren(VCWidget))
        except RuntimeError:
            return
        for w in alle:
            fn = getattr(w, "vor_entfernen", None)
            if callable(fn):
                try:
                    fn()
                except Exception as e:
                    print(f"[VCCanvas] ERROR: Freigeben vor dem Loeschen: {e}")
        try:
            betroffen = [widget] + list(widget.findChildren(VCButton))
        except RuntimeError:
            return
        kennungen = []
        for w in betroffen:
            if not isinstance(w, VCButton):
                continue
            kennungen.append(getattr(w, "widget_id", None))
            try:
                w.release_if_held()
            except Exception as e:
                print(f"[VCCanvas] ERROR: Loslassen vor dem Loeschen: {e}")
        try:
            from src.web import vc_remote
            vc_remote.vergessen(k for k in kennungen if k)
        except Exception as e:
            print(f"[VCCanvas] ERROR: Handy-Halter vergessen: {e}")

    def _remove_widget(self, widget: VCWidget, undo: bool = True):
        if undo and not self._restoring:
            self._push_undo()      # Widget geloescht -> per Strg+Z wiederherstellbar
        self._gehaltene_loslassen(widget)
        self._snap_ansprueche_abmelden(widget)
        # WEB-10: mit dem Widget (und bei einem Kasten: seinem Inhalt) fallen
        # seine Verknuepfungen weg — Seitenleiste und Abzeichen erfahren es.
        try:
            _handy_vorher = self.handy_seiten()
        except Exception:
            _handy_vorher = None
        widget.hide()
        widget.setParent(None)
        widget.deleteLater()
        self._update_content_extent()
        belegung_geaendert()              # ENG-41
        try:
            if _handy_vorher is not None and self.handy_seiten() != _handy_vorher:
                self.handy_seiten_changed.emit()
        except Exception as e:
            print(f"[VCCanvas] ERROR: Handy-Seiten nach Loeschen: {e}")

    def _clear(self):
        for child in self.oberste_widgets():    # VCB-45: auch geloeste Baenke
            self._gehaltene_loslassen(child)        # WEB-12
            self._snap_ansprueche_abmelden(child)
            child.setParent(None)
            child.deleteLater()
        self.setMinimumSize(QSize(self.BASE_W, self.BASE_H))

    # ── Undo/Redo ───────────────────────────────────────────────────────────────
    def _push_undo(self):
        """Aktuellen VC-Stand vor einer Aenderung auf den Undo-Stapel legen."""
        self.push_undo_snapshot(self.to_dict())

    def push_undo_snapshot(self, snapshot: dict):
        """Einen (ggf. vor der Aenderung erfassten) Stand auf den Undo-Stapel legen.
        Fuer Move/Resize/Eigenschafts-Edits, die den Vorher-Stand selbst erfassen.
        No-op waehrend Restore/Laden; dedupliziert identische Folge-Stände; cappt + leert Redo."""
        if self._restoring or not isinstance(snapshot, dict):
            return
        if self._undo_stack and self._undo_stack[-1] == snapshot:
            return
        self._marken_angleichen()
        self._undo_stack.append(snapshot)
        self._undo_marken.append(_verlauf.neuer_schritt())
        if len(self._undo_stack) > self._UNDO_MAX:
            self._undo_stack.pop(0)
            self._undo_marken.pop(0)
        self._redo_stack.clear()
        self._redo_marken.clear()

    def _marken_angleichen(self) -> None:
        """UI-93: Marken so lang halten wie die Stapel. Wer einen Stapel direkt
        leert oder fuellt, bekommt keine Verschiebung: fehlende Marken zaehlen
        als „aeltester Schritt“ (0), ueberzaehlige fallen unten weg."""
        for stapel, marken, leer in ((self._undo_stack, self._undo_marken, 0),
                                     (self._redo_stack, self._redo_marken, (0, 0))):
            zuviel = len(marken) - len(stapel)
            if zuviel > 0:
                del marken[:zuviel]
            elif zuviel < 0:
                marken[:0] = [leer] * (-zuviel)

    def _redo_pruefen(self) -> None:
        """UI-93: Wiederholen-Zweig verwerfen, wenn seit der Ruecknahme in einem
        ANDEREN Verlauf (Bearbeiten → Rückgängig) ein neuer Schritt gemacht
        wurde. Eintraege ohne Marke (direkt abgelegt) bleiben gueltig."""
        self._marken_angleichen()
        if (self._redo_marken and self._redo_marken[-1][0]
                and _verlauf.wiederholen_verworfen(self._redo_marken[-1][0])):
            self._redo_stack.clear()
            self._redo_marken.clear()

    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def can_redo(self) -> bool:
        self._redo_pruefen()
        return bool(self._redo_stack)

    def undo_schritt(self):
        """UI-93: Schrittnummer des naechsten Rueckgaengig (None = leer)."""
        self._marken_angleichen()
        return self._undo_marken[-1] if self._undo_stack else None

    def redo_marke(self):
        """UI-93: Ruecknahme-Marke des naechsten Wiederholen (None = leer)."""
        self._redo_pruefen()
        return self._redo_marken[-1][0] if self._redo_stack else None

    def verlauf_leeren(self) -> None:
        """Layout-Verlauf leeren (Bearbeiten → Verlauf löschen)."""
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._undo_marken.clear()
        self._redo_marken.clear()

    def undo(self):
        """Letzte Aenderung rueckgaengig (Strg+Z)."""
        self._auswahl_vor_restore_loesen()
        if not self._undo_stack:
            return
        self._redo_pruefen()
        schritt = self._undo_marken.pop()
        self._redo_stack.append(self.to_dict())
        self._redo_marken.append((_verlauf.ruecknahme_marke(), schritt))
        self._restore(self._undo_stack.pop())

    def redo(self):
        """Rueckgaengig gemachte Aenderung wiederholen (Strg+Y / Strg+Umschalt+Z)."""
        self._auswahl_vor_restore_loesen()
        self._redo_pruefen()
        if not self._redo_stack:
            return
        self._undo_stack.append(self.to_dict())
        self._undo_marken.append(self._redo_marken.pop()[1])
        self._restore(self._redo_stack.pop())

    def _auswahl_vor_restore_loesen(self) -> None:
        """UI-132: Undo/Redo baut alle Widgets neu (``from_dict``). Vorher die
        Auswahl loesen und ``widget_selected(None)`` melden, damit der
        Inspector nicht an abgebauten Widgets haengen bleibt. Das geschieht
        VOR dem Stapel-Umbau: eine offene Panel-Aenderung schliesst der
        Inspector dabei als eigenen Schritt ab (letztes Apply am noch
        lebenden Widget) — Strg+Z nimmt dann genau sie zurueck."""
        if self._restoring:
            return
        hatte = bool([w for w in self.alle_widgets() if getattr(w, "_selected", False)])
        self.auswahl_aufheben()
        if hatte or self._edit_mode:
            self._on_widget_selected(None)

    def _restore(self, layout: dict):
        # VCB-48: offen/zu ist Laufzeit und steht nicht im Layout. Ein Undo
        # im Bearbeiten-Modus soll das gerade befuellte Pop-up nicht zuklappen.
        from . import vc_popup
        vorher = vc_popup.alle_popups(self)
        offen = {f.popup_id for f in vorher if f.popup_offen()}
        bekannt = {f.popup_id for f in vorher}
        self._restoring = True
        try:
            self.from_dict(layout)
        finally:
            self._restoring = False
        for f in vc_popup.alle_popups(self):
            # Im Bearbeiten-Modus bleibt ein Feld, das eben noch kein Pop-up war
            # (Redo von „Rahmen wird Pop-up-Feld“), offen — wie beim Anhaken.
            if f.popup_id in offen or (self._edit_mode and f.popup_id not in bekannt):
                f.set_popup_offen(True)

    # ── Serialization ─────────────────────────────────────────────────────────

    def _update_content_extent(self) -> None:
        """Mindestgroesse an den tatsaechlichen Inhalt anpassen.

        Auf einem breiten Touchscreen darf die VC die ganze Flaeche nutzen.
        Ohne diese Kopplung waere ein dort abgelegtes Widget auf einem
        kleineren Bildschirm (oder im 1280-px-Popout) weder sichtbar NOCH
        erscrollbar: die QScrollArea kennt als Scrollweg nur die
        Mindestgroesse des Inhalts, und die lag fest bei 1200x800.
        Jetzt reicht der Scrollweg immer bis zum aeussersten Widget — das
        Layout bleibt damit zwischen Linux-Touchscreen und Windows-Laptop
        portabel. Gespeicherte Koordinaten aendern sich nicht.
        """
        pad = self.GRID * 2
        right = self.BASE_W
        bottom = self.BASE_H
        try:
            children = self.findChildren(
                VCWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
        except RuntimeError:
            return
        for child in children:
            try:
                geo = child.geometry()
            except RuntimeError:
                continue
            right = max(right, geo.right() + pad)
            bottom = max(bottom, geo.bottom() + pad)
        if (self.minimumWidth(), self.minimumHeight()) != (right, bottom):
            self.setMinimumSize(QSize(right, bottom))

    # ── WEB-08: Kennungen ────────────────────────────────────────────────────

    def alle_widgets(self) -> list:
        """Alle VC-Widgets der Konsole, auch die in Kaesten und auf anderen
        Baenken — in Anlage-Reihenfolge (ein Kasten vor seinem Inhalt)."""
        try:
            return list(self.findChildren(VCWidget))
        except RuntimeError:
            return []

    def widget_mit_kennung(self, kennung):
        """Das Widget zu einer Kennung oder None. Unabhaengig von Bank, Seite
        und Sichtbarkeit — eine Verknuepfung meint das Widget, nicht den Ort."""
        if not isinstance(kennung, str) or not kennung:
            return None
        for w in self.alle_widgets():
            if getattr(w, "widget_id", None) == kennung:
                return w
        return None

    def _kennungen_reparieren(self) -> int:
        """Stellt sicher, dass jede Kennung auf der Flaeche genau EINMAL
        vorkommt. Gibt die Zahl der neu vergebenen Kennungen zurueck.

        Das ERSTE Vorkommen behaelt die Kennung: ein eingefuegtes oder
        kopiertes Widget haengt hinter den vorhandenen, also bekommt die Kopie
        die neue und das Original behaelt seine — und beim Laden einer Datei
        mit Dubletten bleibt die Zuordnung so, wie sie beim naechsten Laden
        wieder waere.
        """
        from .vc_widget import kennung_gueltig, neue_kennung
        gesehen: set[str] = set()
        doppelt = []
        for w in self.alle_widgets():
            k = getattr(w, "widget_id", None)
            if not kennung_gueltig(k) or k in gesehen:
                doppelt.append(w)
            else:
                gesehen.add(k)
        for w in doppelt:
            k = neue_kennung()
            while k in gesehen:
                k = neue_kennung()
            w.widget_id = k
            gesehen.add(k)
        if doppelt:
            print(f"[VCCanvas] info: {len(doppelt)} VC-Kennung(en) neu vergeben "
                  f"(doppelt oder ungueltig)")
        return len(doppelt)

    # ── WEB-09: Handy-Seiten ─────────────────────────────────────────────────

    def _alle_kennungen(self) -> set:
        return {getattr(w, "widget_id", None) for w in self.alle_widgets()}

    def handy_seiten(self) -> dict:
        """Die Handy-Seiten als eigener (kopierter) Abschnitt — bereinigt um
        Verknuepfungen, deren Widget inzwischen geloescht wurde. Der gespeicherte
        Stand bleibt dabei unberuehrt: ein Rueckgaengig des Loeschens bringt
        Widget UND Verknuepfung zurueck (der Undo-Schnappschuss entsteht vor dem
        Loeschen)."""
        from src.core import handy_seiten as _hs
        return _hs.normalisiere(self._handy_seiten, self._alle_kennungen())

    def setze_handy_seiten(self, abschnitt, undo: bool = True) -> bool:
        """Neue Handy-Seiten uebernehmen (ein Rueckgaengig-Schritt). Gibt True
        zurueck, wenn sich etwas geaendert hat."""
        from src.core import handy_seiten as _hs
        neu = _hs.normalisiere(abschnitt, self._alle_kennungen())
        if neu == self.handy_seiten():
            return False
        if undo:
            self._push_undo()
        self._handy_seiten = neu
        self.handy_seiten_changed.emit()
        return True

    def handy_konsole_automatisch_fuellen(self) -> tuple[int, int]:
        """WEB-09: alle fernbedienbaren Widgets auf die Handy-Seiten ordnen
        (ersetzt die bisherigen Seiten; ein Rueckgaengig-Schritt). Rueckgabe:
        (Zahl der Verknuepfungen, Zahl der Seiten)."""
        from src.core import handy_seiten as _hs
        from .vc_fernbedienung import beschreibe
        auskuenfte = []
        for w in self.alle_widgets():
            try:
                a = beschreibe(w)
            except Exception as e:
                print(f"[VCCanvas] ERROR: Auskunft {type(w).__name__}: {e}")
                a = None
            # WEB-12 (QA96-05): Laser-Inhalt legt „Automatisch fuellen“ nur
            # aufs Handy, wenn „Laser vom Handy erlauben“ an ist.
            if a is not None and a.get("gesperrt") != "laser":
                auskuenfte.append(a)
        neu = _hs.automatisch_fuellen(auskuenfte)
        # WEB-14: eigene Handy-Gruppen bleiben, soweit ihre Kacheln wieder
        # auf einer Seite liegen.
        alte_gruppen = self.handy_seiten().get(_hs.GRUPPEN)
        if alte_gruppen:
            neu = _hs.normalisiere(dict(neu, **{_hs.GRUPPEN: alte_gruppen}))
        self.setze_handy_seiten(neu)
        return _hs.anzahl_eintraege(neu), len(neu["seiten"])

    # ── WEB-10: Handy-Konsole von Hand bauen (Seitenleiste des Editors) ──────
    #
    # Jede Aenderung laeuft ueber ``setze_handy_seiten`` und ist damit EIN
    # Rueckgaengig-Schritt. Die Regeln (was aufs Handy darf, wie gross, wo Platz
    # ist) stehen hier und nicht in der Seitenleiste: was diese Methoden nicht
    # ablegen, liegt auf keiner Seite und ist am Handy nicht erreichbar.

    #: Bezeichnungen fuer die Begruendung „nicht fernbedienbar".
    _HANDY_TYPNAMEN = {
        "VCXYPad": "XY-Pad", "VCRaumPad": "Raum-Pad", "VCPixelraster": "Pixelraster", "VCLabel": "Beschriftung", "VCSpeedDial": "Tempo-Rad",
        "VCFrame": "Kasten", "VCColor": "Farbwähler", "VCEncoder": "Drehregler",
        "VCColorList": "Chase-Liste", "VCSongInfo": "Musik-Anzeige",
        "VCBpmDisplay": "BPM-Anzeige", "VCBusSelector": "Tempo-Bus-Wahl",
        "VCTempoBusController": "Tempo-Controller", "VCEffectColors": "Effekt-Farben",
        "VCStepper": "Schrittschalter", "VCEffectEditor": "Effekt-Editor",
        "VCEffectDisplay": "Effekt-Anzeige", "VCMultiLiveEditor": "Live-Editor",
        "VCClipLauncher": "Clip-Launcher",
    }

    def handy_auskunft(self, widget) -> dict | None:
        """Fernbedien-Auskunft eines Widgets (``vc_fernbedienung.beschreibe``)
        oder None — wirft nicht."""
        if widget is None:
            return None
        try:
            from .vc_fernbedienung import beschreibe
            return beschreibe(widget)
        except Exception as e:
            print(f"[VCCanvas] ERROR: Auskunft {type(widget).__name__}: {e}")
            return None

    def handy_ablegbar(self, widget) -> tuple[bool, str]:
        """Darf dieses Widget auf eine Handy-Seite? (ja/nein, Begruendung).

        Genau das, was die Fernausloesung bedienen kann (WEB-08): Taste, Fader,
        Cueliste — ohne Laser-Muster. Kein eigener Massstab: ein Widget, das
        ``beschreibe`` nicht kennt, zeigte das Handy ohnehin nur als leeres Feld.
        """
        if widget is None:
            return False, "Das Element gibt es nicht mehr."
        auskunft = self.handy_auskunft(widget)
        if auskunft is not None:
            # WEB-12: Laser-Inhalt nur mit „Laser vom Handy erlauben“.
            if auskunft.get("gesperrt") == "laser":
                return False, ("Steuert einen Laser — aufs Handy nur mit „Laser vom "
                               "Handy erlauben“ (Ausgabe → Web-Remote: Verbindung & Token).")
            return True, ""
        name = type(widget).__name__
        typ = self._HANDY_TYPNAMEN.get(name, name.replace("VC", ""))
        return False, (f"{typ} ist nicht fernbedienbar — aufs Handy können "
                       f"Tasten, Fader und Cuelisten.")

    def handy_kennungen(self) -> set:
        """Kennungen der Widgets, die auf irgendeiner Handy-Seite liegen."""
        from src.core import handy_seiten as _hs
        return _hs.freigegebene_kennungen(self.handy_seiten())

    def handy_seite_nr(self) -> int:
        """Die in der Seitenleiste gezeigte Handy-Seite (0, wenn es keine gibt)."""
        n = len(self.handy_seiten()["seiten"])
        return max(0, min(n - 1, int(self._handy_seite_nr))) if n else 0

    def setze_handy_seite_nr(self, nr) -> None:
        try:
            nr = int(nr)
        except (TypeError, ValueError):
            return
        n = len(self.handy_seiten()["seiten"])
        nr = max(0, min(n - 1, nr)) if n else 0
        if nr != self._handy_seite_nr:
            self._handy_seite_nr = nr
            self.handy_seite_gewaehlt.emit(nr)

    def handy_zielfeld(self, widget, seite: int, spalte: int, zeile: int,
                       abschnitt=None):
        """Wohin ein Ablegen bei Zelle (spalte, zeile) fuehrte:
        ``(spalte, zeile, breite, hoehe, passt)`` — oder None, wenn das Widget
        nicht ablegbar ist. Liegt es schon auf der Seite, behaelt es seine
        Groesse (es wird verschoben); sonst gilt die Standardgroesse seiner Art.
        Ein Feld, das ueber den Rand ragte, wird hereingeschoben."""
        from src.core import handy_seiten as _hs
        auskunft = self.handy_auskunft(widget)
        if auskunft is None:
            return None
        if abschnitt is None:
            abschnitt = self.handy_seiten()
        vorhanden = _hs.eintrag(abschnitt, seite, widget.widget_id)
        if vorhanden is not None:
            breite, hoehe = vorhanden["breite"], vorhanden["hoehe"]
        else:
            breite, hoehe = _hs.standard_groesse(auskunft)
        try:
            spalte = max(0, min(_hs.SPALTEN - breite, int(spalte)))
            zeile = max(0, min(_hs.ZEILEN - hoehe, int(zeile)))
        except (TypeError, ValueError):
            return None
        ok = _hs.passt(abschnitt, seite, spalte, zeile, breite, hoehe,
                       ausser=widget.widget_id)
        return (spalte, zeile, breite, hoehe, ok)

    def handy_ablegen(self, widget, seite=None, spalte=None, zeile=None) -> tuple[bool, str]:
        """Legt ein Widget als Verknuepfung auf die Handy-Konsole.

        Ohne Zelle (Rechtsklick „Auf Handy-Konsole legen"): der naechste freie
        Platz der gezeigten Seite, sonst der einer folgenden, sonst eine neue
        Seite. Mit Zelle (Ziehen in die Seitenleiste): genau dorthin — liegt das
        Widget schon auf der Seite, wird es verschoben.

        Ein Widget liegt je Seite hoechstens EINMAL (auf mehreren Seiten darf
        es liegen): die Kennung ist auf einer Seite der Name des Eintrags, und
        das Dateiformat aus WEB-09 verwirft ein zweites Vorkommen beim Laden.

        Rueckgabe (ok, Text) — der Text ist die Begruendung bzw. der Ort.
        """
        from src.core import handy_seiten as _hs
        ok, grund = self.handy_ablegbar(widget)
        if not ok:
            return False, grund
        kennung = widget.widget_id
        abschnitt = self.handy_seiten()
        if spalte is None or zeile is None:
            start = self.handy_seite_nr() if seite is None else int(seite)
            if abschnitt["seiten"] and _hs.eintrag(abschnitt, start, kennung) is not None:
                return False, (f"Liegt schon auf „{abschnitt['seiten'][start]['name']}“ "
                               f"— für eine weitere Seite diese zuerst in der "
                               f"Seitenleiste wählen.")
            breite, hoehe = _hs.standard_groesse(self.handy_auskunft(widget))
            platz = _hs.naechster_platz(abschnitt, kennung, breite, hoehe, start)
            if platz is None:
                return False, (f"Kein Platz mehr: alle Seiten sind voll und mehr als "
                               f"{_hs.MAX_SEITEN} Seiten gibt es nicht.")
            abschnitt, nr, spalte, zeile = platz
        else:
            if not abschnitt["seiten"]:
                abschnitt = _hs.seite_hinzufuegen(abschnitt)   # die erste Seite
                nr = 0
            else:
                nr = self.handy_seite_nr() if seite is None else int(seite)
            ziel = self.handy_zielfeld(widget, nr, spalte, zeile, abschnitt)
            if ziel is None:
                return False, "Dort ist kein Platz."
            spalte, zeile, breite, hoehe, _passt = ziel
        neu = _hs.eintrag_setzen(abschnitt, nr, kennung, spalte, zeile, breite, hoehe)
        if neu is None:
            return False, "Dort ist kein Platz — das Feld ist belegt."
        if not self.setze_handy_seiten(neu):
            return False, "Liegt dort schon."
        self.setze_handy_seite_nr(nr)
        self.handy_abgelegt.emit(kennung)
        return True, neu["seiten"][nr]["name"]

    def handy_eintrag_aendern(self, seite: int, kennung: str, spalte: int, zeile: int,
                              breite=None, hoehe=None) -> bool:
        """Verknuepfung im Raster verschieben und/oder ihre Groesse aendern.
        Die Groesse wird auf das begrenzt, was die Handy-Ansicht fuer diese Art
        darstellen kann (``handy_seiten.groesse_begrenzen``). False, wenn der
        Platz belegt ist, ausserhalb liegt oder sich nichts aendert."""
        from src.core import handy_seiten as _hs
        abschnitt = self.handy_seiten()
        alt = _hs.eintrag(abschnitt, seite, kennung)
        if alt is None:
            return False
        breite = alt["breite"] if breite is None else breite
        hoehe = alt["hoehe"] if hoehe is None else hoehe
        if (breite, hoehe) != (alt["breite"], alt["hoehe"]):
            auskunft = self.handy_auskunft(self.widget_mit_kennung(kennung))
            if auskunft is None:
                return False            # nicht (mehr) fernbedienbar: nur verschieben
            breite, hoehe = _hs.groesse_begrenzen(auskunft["typ"], breite, hoehe)
        neu = _hs.eintrag_setzen(abschnitt, seite, kennung, spalte, zeile, breite, hoehe)
        return neu is not None and self.setze_handy_seiten(neu)

    def handy_eintrag_entfernen(self, seite: int, kennung: str) -> bool:
        """Verknuepfung von der Seite nehmen. Das Original bleibt, wo es ist."""
        from src.core import handy_seiten as _hs
        neu = _hs.eintrag_entfernen(self.handy_seiten(), seite, kennung)
        return neu is not None and self.setze_handy_seiten(neu)

    #: WEB-13: Tasten mit festem Warnaussehen — am Handy nicht umfaerbbar
    #: und nicht umbenennbar (man muss sie im Ernstfall blind erkennen).
    HANDY_FESTES_AUSSEHEN = ("Blackout", "LaserEstop")

    def handy_aussehen_erlaubt(self, kennung) -> tuple[bool, bool]:
        """WEB-13: (Farbe aenderbar, Beschriftung aenderbar) fuer die Kachel
        ``kennung``. Farbe nur bei Tasten; BLACKOUT und Laser-NOT-AUS weder
        noch."""
        auskunft = self.handy_auskunft(self.widget_mit_kennung(kennung))
        if auskunft is None:
            return (False, False)
        if auskunft.get("funktion") in self.HANDY_FESTES_AUSSEHEN:
            return (False, False)
        return (auskunft.get("typ") == "taste", True)

    def handy_aussehen_setzen(self, seite: int, kennung: str, farbe=None,
                              text=None) -> bool:
        """WEB-13: eigene Handy-Farbe/-Beschriftung der Kachel setzen (None =
        wie Original; ein Rueckgaengig-Schritt). Aendert NUR den Eintrag der
        Handy-Seite, nie das Original-Widget. False, wenn nicht erlaubt oder
        nichts geaendert."""
        from src.core import handy_seiten as _hs
        darf_farbe, darf_text = self.handy_aussehen_erlaubt(kennung)
        if (farbe is not None and not darf_farbe) or (text is not None and not darf_text):
            return False
        neu = _hs.eintrag_aussehen(self.handy_seiten(), seite, kennung, farbe, text)
        return neu is not None and self.setze_handy_seiten(neu)

    # ── WEB-14: eigene Handy-Gruppen ─────────────────────────────────────────

    def handy_gruppe_erlaubt(self, kennung) -> tuple[bool, str]:
        """WEB-14: darf die Kachel ``kennung`` in eine Handy-Gruppe? Nur
        Tasten, nie BLACKOUT, Laser-NOT-AUS, STOP ALL oder Laser scharf."""
        from .vc_fernbedienung import gruppe_erlaubt
        return gruppe_erlaubt(self.widget_mit_kennung(kennung))

    def handy_gruppen(self) -> list:
        from src.core import handy_seiten as _hs
        return _hs.gruppen(self.handy_seiten())

    def handy_gruppe_setzen(self, nr, name, kennungen) -> tuple[bool, str]:
        """WEB-14: Handy-Gruppe anlegen (``nr`` = None) oder neu fassen — ein
        Rueckgaengig-Schritt. Nicht erlaubte Kacheln werden abgewiesen (nicht
        still weggelassen). Rueckgabe (ok, Text)."""
        from src.core import handy_seiten as _hs
        liste = [k for k in (kennungen or []) if isinstance(k, str)]
        if not liste:
            return False, "Mindestens eine Kachel für die Gruppe wählen."
        frei = self.handy_kennungen()
        for k in liste:
            if k not in frei:
                return False, "Die Kachel liegt auf keiner Handy-Seite."
            ok, grund = self.handy_gruppe_erlaubt(k)
            if not ok:
                return False, grund
        neu = _hs.gruppe_setzen(self.handy_seiten(), nr, name, liste)
        if neu is None:
            return False, (f"Mehr als {_hs.MAX_GRUPPEN} Handy-Gruppen gibt es nicht."
                           if nr is None else "Die Gruppe gibt es nicht mehr.")
        if not self.setze_handy_seiten(neu):
            return False, "Nichts geändert."
        return True, ""

    def handy_gruppe_entfernen(self, nr) -> bool:
        from src.core import handy_seiten as _hs
        neu = _hs.gruppe_entfernen(self.handy_seiten(), nr)
        return neu is not None and self.setze_handy_seiten(neu)

    def handy_aus_gruppe_nehmen(self, kennung) -> bool:
        from src.core import handy_seiten as _hs
        neu = _hs.aus_gruppe_nehmen(self.handy_seiten(), kennung)
        return neu is not None and self.setze_handy_seiten(neu)

    def handy_seite_hinzufuegen(self, name=None) -> int | None:
        """Neue leere Seite am Ende; gibt ihre Nummer zurueck (None bei 12)."""
        from src.core import handy_seiten as _hs
        neu = _hs.seite_hinzufuegen(self.handy_seiten(), name)
        if neu is None or not self.setze_handy_seiten(neu):
            return None
        nr = len(neu["seiten"]) - 1
        self.setze_handy_seite_nr(nr)
        return nr

    def handy_seite_umbenennen(self, seite: int, name) -> bool:
        from src.core import handy_seiten as _hs
        neu = _hs.seite_umbenennen(self.handy_seiten(), seite, name)
        return neu is not None and self.setze_handy_seiten(neu)

    def handy_seite_loeschen(self, seite: int) -> bool:
        from src.core import handy_seiten as _hs
        neu = _hs.seite_entfernen(self.handy_seiten(), seite)
        if neu is None:
            return False
        # Die gezeigte Seite bleibt dieselbe, wenn eine davor verschwindet.
        # VOR dem Uebernehmen gesetzt: die Seitenleiste liest sie beim Neuaufbau.
        gezeigt = self.handy_seite_nr()
        if seite < gezeigt:
            gezeigt -= 1
        self._handy_seite_nr = max(0, min(len(neu["seiten"]) - 1, gezeigt))
        self.setze_handy_seiten(neu)
        self.handy_seite_gewaehlt.emit(self._handy_seite_nr)
        return True

    def handy_seite_verschieben(self, von: int, nach: int) -> bool:
        """Seite ``von`` an Stelle ``nach`` setzen (Inhalt und Name wandern mit)."""
        n = len(self.handy_seiten()["seiten"])
        if not (isinstance(von, int) and isinstance(nach, int)
                and 0 <= von < n and 0 <= nach < n):
            return False
        folge = list(range(n))
        folge.insert(nach, folge.pop(von))
        return self.handy_seiten_ordnen(folge)

    def handy_seiten_ordnen(self, reihenfolge) -> bool:
        """Seiten in neuer Reihenfolge (``reihenfolge[i]`` = bisherige Nummer
        der Seite an Stelle i) — ein Rueckgaengig-Schritt, auch wenn eine Seite
        ueber mehrere Plaetze gezogen wurde."""
        from src.core import handy_seiten as _hs
        neu = _hs.seiten_ordnen(self.handy_seiten(), reihenfolge)
        if neu is None or not neu["seiten"]:
            return False                # ohne Seiten gibt es nichts zu ordnen
        # Die gezeigte Seite wandert mit ihrem Inhalt. VOR dem Uebernehmen
        # gesetzt: die Seitenleiste liest sie beim Neuaufbau.
        vorher = self._handy_seite_nr
        self._handy_seite_nr = list(reihenfolge).index(self.handy_seite_nr())
        if not self.setze_handy_seiten(neu):
            self._handy_seite_nr = vorher
            return False
        self.handy_seite_gewaehlt.emit(self._handy_seite_nr)
        return True

    def handy_alles_leeren(self) -> bool:
        """Alle Handy-Seiten entfernen (ein Rueckgaengig-Schritt)."""
        from src.core import handy_seiten as _hs
        if _hs.ist_leer(self.handy_seiten()):
            return False
        self._handy_seite_nr = 0
        self.setze_handy_seiten(_hs.leer())
        self.handy_seite_gewaehlt.emit(0)
        return True

    def _handy_abzeichen_aktualisieren(self) -> None:
        """Im Bearbeiten-Modus tragen Widgets, die auf einer Handy-Seite
        liegen, ein kleines Abzeichen. Im Betrieb keines."""
        try:
            kennungen = self.handy_kennungen() if self._edit_mode else set()
            for w in self.alle_widgets():
                w.setze_handy_abzeichen(getattr(w, "widget_id", None) in kennungen)
        except Exception as e:
            print(f"[VCCanvas] ERROR: Handy-Abzeichen: {e}")

    # Ziehen eines Widgets in die Seitenleiste. Ein VC-Widget wird im
    # Bearbeiten-Modus mit der Maus VERSCHOBEN (kein Qt-Drag); liegt der Zeiger
    # dabei ueber dem Raster der Seitenleiste, bleibt das Widget an seinem Platz
    # und die Seitenleiste zeigt die Zielzelle. Beim Loslassen dort entsteht
    # die Verknuepfung — das Original wird nicht bewegt.

    def handy_ablageziel_setzen(self, ziel) -> None:
        """Die Seitenleiste meldet sich als Ablageziel an (None = ab). Sie muss
        ``zieh_vorschau(widget, global_pos) -> bool``, ``zieh_ablegen(widget,
        global_pos) -> bool`` und ``zieh_ende()`` haben."""
        import weakref
        self._handy_ablageziel = weakref.ref(ziel) if ziel is not None else None

    def _handy_ziel(self):
        ref = self._handy_ablageziel
        ziel = ref() if ref is not None else None
        if ziel is None:
            return None
        try:
            import shiboken6
            if not shiboken6.isValid(ziel):
                return None
        except Exception:
            pass
        return ziel

    def handy_zieh_bewegt(self, widget, global_pos) -> bool:
        """Waehrend ein Widget gezogen wird. True = der Zeiger ist ueber dem
        Raster der Seitenleiste (das Widget soll dann nicht mitwandern)."""
        ziel = self._handy_ziel()
        if ziel is None or not self._edit_mode:
            return False
        try:
            return bool(ziel.zieh_vorschau(widget, global_pos))
        except Exception as e:
            print(f"[VCCanvas] ERROR: Handy-Ablage (Vorschau): {e}")
            return False

    def handy_zieh_losgelassen(self, widget, global_pos) -> bool:
        """Beim Loslassen. True = ueber der Seitenleiste losgelassen (ob die
        Ablage dort gelang oder nicht — das Widget wird nicht verschoben)."""
        ziel = self._handy_ziel()
        if ziel is None or not self._edit_mode:
            return False
        try:
            return bool(ziel.zieh_ablegen(widget, global_pos))
        except Exception as e:
            print(f"[VCCanvas] ERROR: Handy-Ablage: {e}")
            return False
        finally:
            try:
                ziel.zieh_ende()
            except Exception:
                pass

    def uebersprungene_widgets(self) -> list[str]:
        """QA-50: VC-Widgets, die beim letzten Laden nicht gebaut werden konnten.

        Sie stehen NICHT in :meth:`to_dict` — ein Speichern loescht sie also
        endgueltig aus der Show. Leere Liste = vollstaendig geladen.
        """
        return list(getattr(self, "_uebersprungen", []))

    def to_dict(self) -> dict:
        widgets = []
        # VCI-11: NUR direkte Kinder serialisieren. Kinder, die in einem VCFrame
        # liegen, schreibt der Frame selbst in seinem to_dict (verschachtelt) — ohne
        # FindDirectChildrenOnly wuerden Frame-Kinder doppelt (einmal hier flach,
        # einmal im Frame) gespeichert.
        # VCB-45: Widgets geloester Baenke gehoeren genauso zur Show.
        for child in self.oberste_widgets():
            widgets.append(child.to_dict())
        d = {"widgets": widgets}
        # WEB-09: Handy-Seiten nur schreiben, wenn es welche gibt — eine Show
        # ohne Handy-Konsole sieht in der Datei aus wie vorher.
        seiten = self.handy_seiten()
        if seiten["seiten"]:
            from src.core import handy_seiten as _hs
            d[_hs.SCHLUESSEL] = seiten
        return d

    def from_dict(self, d: dict):
        if not self._restoring:
            # Echtes Laden einer Show -> Undo-Verlauf zuruecksetzen (nicht beim Restore).
            self.verlauf_leeren()
        self._clear()
        # ★ QA-50: Was hier uebersprungen wird, ist beim naechsten Speichern
        # WEG — `to_dict()` kennt nur die Widgets, die es auf die Flaeche
        # geschafft haben. Das Ueberspringen selbst bleibt richtig (eine
        # kaputte Taste darf nicht die ganze Konsole kosten), aber es darf
        # nicht lautlos sein. Gesammelt wird hier, gewarnt wird beim Speichern —
        # dort entsteht der Verlust, und dort ist die Warnung noch nutzbar.
        self._uebersprungen: list[str] = []
        self._laedt_layout = True
        try:
            for wd in d.get("widgets", []):
                wtype = wd.get("type", "")
                # Pro-Widget abgesichert: ein einzelnes defektes Widget (unbekannter Typ,
                # unbekannte Aktion/Feld aus einer anderen Version) darf NICHT das Laden der
                # restlichen VC abbrechen (sonst verschwindet fast die ganze Konsole).
                try:
                    self._add_widget(wtype, QPoint(wd.get("x", 0), wd.get("y", 0)), wd)
                except Exception as e:
                    print(f"[VCCanvas] Widget '{wtype}' uebersprungen: {e}")
                    self._uebersprungen.append(f"{wtype or '(ohne Typ)'}: {e}")
        finally:
            self._laedt_layout = False
        # VCB-45: Widgets einer geloesten Bank gleich wieder in ihr Fenster.
        self._geloeste_neu_befuellen()
        # WEB-08: eine von Hand zusammenkopierte Layout-Datei kann dieselbe
        # Kennung zweimal tragen — einmal pruefen, wenn alles steht.
        self._kennungen_reparieren()
        # WEB-09: Handy-Seiten uebernehmen — NACH den Kennungen, damit eine
        # Verknuepfung auf das Widget zeigt, das die Kennung behalten hat.
        # Fehlt der Abschnitt (Show/Layout von frueher), gibt es keine Seiten;
        # Verknuepfungen auf nicht (mehr) vorhandene Widgets fallen weg.
        try:
            from src.core import handy_seiten as _hs
            self._handy_seiten = _hs.normalisiere(
                d.get(_hs.SCHLUESSEL), self._alle_kennungen())
        except Exception as e:
            print(f"[VCCanvas] ERROR: Handy-Seiten nicht lesbar: {e}")
            self._handy_seiten = {"version": 1, "seiten": []}
            # WEB-15: der Nutzer erfaehrt es wie bei uebersprungenen Widgets
            self._uebersprungen.append(f"Handy-Seiten: {type(e).__name__}")
        self.handy_seiten_changed.emit()
        # Aktive Bank an die (ggf. aus der Show geladene) Engine-Page angleichen
        # und Sichtbarkeit setzen.
        if getattr(self, "_pe", None) is not None:
            self._active_bank = self._pe.current_page
        self._apply_bank_visibility()
        self._update_content_extent()
        self.bank_changed.emit(self._active_bank)
        self.led_rueckmeldung_pruefen()         # MIDI-18

    # ── MIDI-18: Tasten-LEDs am Pult ─────────────────────────────────────────

    def _led_tasten(self) -> list:
        from .vc_button import VCButton
        try:
            return [b for b in self.findChildren(VCButton) if b.led_ziel() is not None]
        except RuntimeError:
            return []

    def led_rueckmeldung_pruefen(self) -> None:
        """Abgleich starten, sobald es eine Taste mit LED-Rueckmeldung gibt.
        Gestoppt wird er im Abgleich selbst (nach dem letzten Ausschalten)."""
        try:
            if self._led_tasten() and not self._led_timer.isActive():
                self._led_timer.start()
                self._led_abgleich()
        except RuntimeError:
            pass                        # Canvas wird gerade zerstoert

    def _led_senden(self, msg) -> bool:
        try:
            from src.core.midi.midi_manager import (
                get_midi_manager, ist_apc_ausgang)
            mm = get_midi_manager()
            if ist_apc_ausgang(mm):
                return False            # die Pads des APC nicht ueberschreiben
            return bool(mm.send_message(msg))
        except Exception:
            return False

    def _led_abgleich(self) -> None:
        """Je (Kanal, Note) der aktiven Bank: an, wenn eine Taste leuchtet.
        Tasten anderer Seiten melden nichts — ihre LED geht aus."""
        if self._led_spiegel is None:
            from src.core.midi.note_led import NoteLedSpiegel
            self._led_spiegel = NoteLedSpiegel(self._led_senden)
        wunsch: dict = {}
        tasten = self._led_tasten()
        for b in tasten:
            if not self.on_active_bank(b):
                continue
            ziel = b.led_ziel()
            try:
                an = bool(b.leuchtet())
            except Exception:
                an = False
            wunsch[ziel] = wunsch.get(ziel, False) or an
        self._led_spiegel.abgleichen(wunsch)
        if not tasten and not self._led_spiegel.stand:
            self._led_timer.stop()

    # ── MIDI-18: Vorlage einfuegen ───────────────────────────────────────────

    @staticmethod
    def _bindung_aus_dict(d: dict):
        """MIDI-Bindung eines ``to_dict``-Dicts wie ``current_midi_binding``."""
        typ = d.get("type")
        try:
            if typ == "VCSlider":
                cc = int(d.get("midi_cc", -1))
                if cc < 0:
                    return None
                if d.get("midi_type", "cc") == "pitchbend":
                    return ("pitchbend", int(d.get("midi_ch", 0)), 0)
                return ("cc", int(d.get("midi_ch", 0)), cc)
            if typ == "VCButton":
                d1 = int(d.get("midi_data1", -1))
                if d1 < 0:
                    return None
                return (d.get("midi_type", "note_on"), int(d.get("midi_ch", 0)), d1)
            if typ == "VCEncoder":
                cc = int(d.get("midi_cc", -1))
                return ("cc", int(d.get("midi_ch", 0)), cc) if cc >= 0 else None
        except (TypeError, ValueError):
            return None
        return None

    @staticmethod
    def _bindungen_treffen(a, b) -> bool:
        """Reagieren zwei Bindungen auf dasselbe Signal? Kanal 0 = alle."""
        def art(t):
            return "note" if t in ("note_on", "note_off") else t
        return (art(a[0]) == art(b[0]) and int(a[2]) == int(b[2])
                and (int(a[1]) == int(b[1]) or 0 in (int(a[1]), int(b[1]))))

    def vorlage_ueberschneidungen(self, widgets: list[dict]) -> int:
        """MIDI-18: Wie viele Widgets der AKTIVEN Seite hoeren schon auf ein
        Signal der Vorlage? (Zweimal eingefuegt: zwei Fader auf demselben
        Motor, ein Tastendruck schaltet zwei Tasten.)"""
        neu = [b for b in (self._bindung_aus_dict(d) for d in (widgets or [])
                           if isinstance(d, dict)) if b]
        if not neu:
            return 0
        zahl = 0
        for child in self.findChildren(
                VCWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if not self.on_active_bank(child):
                continue
            getter = getattr(child, "current_midi_binding", None)
            try:
                b = getter() if callable(getter) else None
            except Exception:
                b = None
            if b and any(self._bindungen_treffen(b, n) for n in neu):
                zahl += 1
        return zahl

    def vorlage_einfuegen(self, widgets: list[dict]) -> list:
        """Eine fertige Widget-Liste (``to_dict``-Dicts, z. B. aus
        ``controller_templates``) auf die aktuelle Seite legen — als EIN
        Undo-Schritt, unter das, was auf dieser Seite schon liegt. Gibt die
        erzeugten Widgets zurueck."""
        widgets = [dict(d) for d in (widgets or []) if isinstance(d, dict)]
        if not widgets:
            return []
        x_min = min(int(d.get("x", 0)) for d in widgets)
        y_min = min(int(d.get("y", 0)) for d in widgets)
        # Freie Stelle: unter dem untersten Widget der aktiven Seite.
        unten = 0
        for child in self.findChildren(
                VCWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if self.on_active_bank(child):
                unten = max(unten, child.y() + child.height())
        x0 = self.GRID * 2
        y0 = (unten + self.GRID * 3) if unten else self.GRID * 2
        dx, dy = x0 - x_min, y0 - y_min
        self.push_undo_snapshot(self.to_dict())
        _prev_restoring, _prev_laedt = self._restoring, self._laedt_layout
        self._restoring = True
        self._laedt_layout = True
        erzeugt: list = []
        try:
            for d in widgets:
                d["x"] = int(d.get("x", 0)) + dx
                d["y"] = int(d.get("y", 0)) + dy
                d["bank"] = self._active_bank       # auf die aktuelle Seite
                d.pop(KENNUNG_FELD, None)           # frische Kennung
                try:
                    w = self._add_widget(d.get("type", ""), QPoint(d["x"], d["y"]), d)
                except Exception as e:
                    print(f"[VCCanvas] Vorlage: '{d.get('type')}' uebersprungen: {e}")
                    continue
                if w is not None:
                    erzeugt.append(w)
        finally:
            self._restoring = _prev_restoring
            self._laedt_layout = _prev_laedt
        self._kennungen_reparieren()
        belegung_geaendert()
        self._geloeste_neu_befuellen()       # VCB-45: Seite liegt evtl. geloest
        self._apply_bank_visibility()
        self._update_content_extent()
        self.led_rueckmeldung_pruefen()
        return erzeugt

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(self, "VC Layout speichern",
                                               "", "JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, indent=2)

    def _load(self):
        if self._kiosk:
            return          # UI-96: kein Layout-Import im Kiosk
        path, _ = QFileDialog.getOpenFileName(self, "VC Layout laden",
                                               "", "JSON (*.json)")
        if path:
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
                self.from_dict(d)
            except Exception as e:
                QMessageBox.warning(self, "Fehler", str(e))

    # ── Paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), self._bg)
        if self._edit_mode:
            p.setPen(QColor("#1f2937"))
            g = self.GRID * 4
            for x in range(0, self.width(), g):
                p.drawLine(x, 0, x, self.height())
            for y in range(0, self.height(), g):
                p.drawLine(0, y, self.width(), y)

        # VCB-45: die gezeigte Bank liegt in einem eigenen Fenster
        if self._active_bank in getattr(self, "_geloeste_baenke", {}):
            p.setPen(QColor("#8b949e"))
            p.drawText(self.rect().adjusted(8, 28, -8, 0),
                       Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                       f"Bank {self._active_bank + 1} ist gelöst und liegt "
                       f"in einem eigenen Fenster.")

        # Hinweis wenn MIDI-Learn oder Snapshot-Assign aktiv
        mode = getattr(self, "_awaiting_button_click_for", None)
        if mode == "midi_learn":
            p.setPen(QColor("#ff8800"))
            p.drawText(self.rect().adjusted(8, 4, -8, 0),
                       Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                       "MIDI-Learn: Klicke einen Button an...")
        elif mode == "snapshot":
            p.setPen(QColor("#ffd700"))
            p.drawText(self.rect().adjusted(8, 4, -8, 0),
                       Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                       "Snapshot zuweisen: Klicke einen Button an...")
        elif mode == "function":
            # VCI-02: auch der Funktions-Assign-Modus bekommt einen Hinweis (vorher
            # zeigte nur snapshot/midi_learn einen Overlay-Text -> Modus unsichtbar).
            p.setPen(QColor("#3fb950"))
            p.drawText(self.rect().adjusted(8, 4, -8, 0),
                       Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                       "Funktion zuweisen: Klicke einen Button an...")
        elif mode == "library_snap":
            # VCI-02: dito fuer den Bibliothek-Snap-Assign-Modus.
            p.setPen(QColor("#b388ff"))
            p.drawText(self.rect().adjusted(8, 4, -8, 0),
                       Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                       "Snap zuweisen: Klicke einen Button an...")
        p.end()
