"""VCSlider — Virtual Console Fader Widget."""
from __future__ import annotations
from PySide6.QtWidgets import (QDialog, QFormLayout, QLineEdit, QComboBox,
                                QDialogButtonBox, QSizePolicy, QSpinBox, QLabel,
                                QCheckBox, QWidget, QVBoxLayout, QHBoxLayout)
from PySide6.QtCore import Qt, QRect, QPoint, Signal, QTimer
from PySide6.QtGui import QPainter, QColor, QFont, QLinearGradient, QPen
from src.core.midi.midi_manager import fader_wert, wert14  # MIDI-10
from src.core.midi.motor_fader import MotorFader            # MIDI-17
from .vc_widget import VCWidget
from .vc_style import paint_slider_handle, tz   # VC3D-02 / UI-121 B-09


def _clear_submaster_slot(slot):
    """Raeumt den Submaster-Slot eines geloeschten oder umgestellten Faders im
    OutputManager (sonst dimmt sein letzter Wert als Geist weiter)."""
    try:
        from src.core.app_state import get_state
        get_state().output_manager.clear_submaster(slot)
    except Exception:
        pass


def _clear_feature_dimmer_slot(slot):
    """F-26b: raeumt den Feature-Dimmer-Slot eines geloeschten/umgestellten Faders
    in AppState.feature_dimmers (sonst dimmt sein letzter Wert als Geist weiter)."""
    try:
        from src.core.app_state import get_state
        get_state().feature_dimmers.pop(slot, None)
    except Exception:
        pass



def _auswahl_ziel_fids(state, rueckfall=None) -> list:
    """FM-41/FM-51: Ziel-Geraete der Auswahl ueber den zentralen Helfer
    ``AppState.auswahl_ziel_fids`` — „nichts gewaehlt -> alle" nur, wenn
    wirklich NICHTS gewaehlt ist (auch keine Weiss-Zelle)."""
    fn = getattr(state, "auswahl_ziel_fids", None)
    if callable(fn):
        try:
            return list(fn(rueckfall=rueckfall) or [])
        except Exception:
            pass
    fids = list(state.get_selected_fids())
    if not fids and rueckfall == "alle":
        fids = [f.fid for f in state.get_patched_fixtures()]
    return fids

class SliderMode(str):
    LEVEL    = "Level"
    PLAYBACK = "Playback"
    SUBMASTER = "Submaster"
    GRANDMASTER = "GrandMaster"   # steuert die globale Gesamthelligkeit
    PROGRAMMER  = "Programmer"    # setzt ein Programmer-Attribut (programmer_attr)
    BPM         = "BPM"           # steuert das globale Tempo (Beat-Effekte folgen)
    SPEED       = "Speed"         # steuert die Geschwindigkeit ALLER laufenden Effekte
    EFFECT_INTENSITY = "EffectIntensity"  # Helligkeits-Master EINES Effekts
    EFFECT_SPEED     = "EffectSpeed"       # Tempo-Master EINES Effekts
    # Phase 6: bindet einen BELIEBIGEN Effekt-Parameter (param_key) live —
    # Fader 0..255 wird auf den Wertebereich der ParamSpec abgebildet.
    EFFECT_PARAM     = "EffectParam"
    # F-25: multiplikativer Gruppen-Dimmer — der Fader skaliert die Helligkeit
    # einer festen Fixture-Gruppe (programmer_group) über set_group_dimmer().
    GROUP_DIMMER     = "GroupDimmer"
    # F-26b: Feature-Dimmer-Master — wie GROUP_DIMMER, aber dimmt eine WAEHLBARE
    # Feature-Gruppe (feature_attr: Intensity/Color/Gobo/Beam/Position/Effect) statt
    # nur der Helligkeit; effekt-unabhaengig via set_feature_dimmer (Render 4b²).
    FEATURE_DIMMER   = "FeatureDimmer"
    # Tempo-Sync Phase 5: steuert die BPM EINES benannten Tempo-Bus (A/B/C/D),
    # unabhaengig vom globalen Leader (tempo_bus_id, "" = aktiver/Default-Bus).
    TEMPO_BUS        = "TempoBus"
    # VJ-11: Master-Dimmer (Kanal 1) ALLER gepatchten Bildschirme, ohne Gruppe.
    # Nur der Master-Kanal als Programmer-Wert — keine Bereichs-Dimmer, keine
    # Farbe (Farbe und Dimmer bleiben getrennt).
    VJ_MASTER        = "VjMaster"


# Benutzerfreundliche deutsche Labels für die Modus-Auswahl (statt roher Codes).
SLIDER_MODE_LABELS: list[tuple[str, str]] = [
    (SliderMode.EFFECT_INTENSITY, "Effekt-Helligkeit"),
    (SliderMode.EFFECT_SPEED,     "Effekt-Tempo"),
    (SliderMode.EFFECT_PARAM,     "Effekt-Parameter"),
    (SliderMode.PROGRAMMER,       "Programmer-Attribut"),
    (SliderMode.GROUP_DIMMER,     "Gruppen-Dimmer"),
    (SliderMode.FEATURE_DIMMER,   "Feature-Dimmer (Gruppe)"),
    (SliderMode.SUBMASTER,        "Submaster"),
    (SliderMode.GRANDMASTER,      "Grand Master"),
    (SliderMode.VJ_MASTER,        "Bildschirm-Master (alle Bildschirme)"),
    (SliderMode.SPEED,            "Speed (alle Effekte)"),
    (SliderMode.BPM,              "Tempo (BPM)"),
    (SliderMode.TEMPO_BUS,        "Tempo-Bus (BPM)"),
    (SliderMode.PLAYBACK,         "Playback (Executor)"),
    (SliderMode.LEVEL,            "DMX-Kanal (Level)"),
]

# VCI-05: gueltige Modi (SliderMode ist kein echtes Enum) — fuer die Validierung
# beim Laden, damit ein unbekannter Modus nicht still ein wirkungsloses Widget ergibt.
_VALID_SLIDER_MODES = frozenset(m for m, _ in SLIDER_MODE_LABELS)


class VCSlider(VCWidget):
    """Vertikaler Fader — Level / Playback / Submaster."""

    # ★ GM-THREAD: `OutputManager.set_grand_master` ruft seine Callbacks INLINE
    # im aufrufenden Thread — und einer der Aufrufer ist der MidiDispatch-Thread
    # (MidiMapper, ACTION_GRAND_MASTER; im ausgelieferten APC-mini-Profil liegt
    # das auf CC 56, dem Master-Fader). `_on_grand_master_pushed` ruft
    # `self.update()`, also Qt-Widget-Code. Dieselbe Ursache wie der Absturz aus
    # crash.log 2026-06-14, den `MainWindow._page_changed_sig` bereits abfängt.
    # AutoConnection: aus dem UI-Thread (eigener Drag) laufen die Emits DIREKT
    # durch, damit `_gm_self_push` weiter greift; nur Fremd-Thread wird gequeued.
    _gm_pushed_sig = Signal(float)

    # Soft-Takeover / „Pickup" (global, von der VC-Toolbar gesetzt): für nicht-
    # motorisierte Controller (APC mini & Co.). Nach einem Bank-/Seitenwechsel steht
    # der physische Fader woanders als der VC-Wert — bei aktivem Pickup übernimmt der
    # Fader erst, wenn er den aktuellen VC-Wert EINMAL durchfahren hat (kein Sprung).
    soft_takeover: bool = False

    def is_effect_bound(self) -> bool:
        return self.mode in (SliderMode.EFFECT_PARAM, SliderMode.EFFECT_INTENSITY,
                             SliderMode.EFFECT_SPEED)

    def live_effect_function_id(self):
        if self.function_ids:
            return self.function_ids[0]
        return self.function_id

    def __init__(self, caption: str = "Fader", parent=None):
        super().__init__(caption, parent)
        self.mode = SliderMode.LEVEL
        self.function_id: int | None = None
        # DQ-2: dedizierter Executor-Slot fuer den PLAYBACK-Modus (frueher wurde
        # function_id zweckentfremdet). None = nicht gesetzt.
        self.playback_slot: int | None = None
        # Mehrere Effekt-IDs = Gruppen-Submaster: der Fader regelt in den
        # EFFECT_*-Modi ALLE gelisteten Effekte gemeinsam (Intensitaet/Speed).
        # Leer -> Einzel-Effekt ueber function_id (bzw. aktiver Effekt).
        self.function_ids: list[int] = []
        self.dmx_channel: int = 1
        self.dmx_universe: int = 1
        self.programmer_attr: str = "intensity"   # fuer PROGRAMMER-Modus
        # LAS-47: weitere Attribute, die im PROGRAMMER-Modus denselben Wert
        # bekommen. Leer im Normalfall; die Lade-Migration alter
        # SH-LASER3W-Shows haengt ``laser_twist_y`` an einen Fader auf
        # ``laser_twist`` (vor LAS-28 trugen alle vier Flips ``laser_twist``).
        # Ein neues Attribut im Einstellungsdialog leert die Liste.
        self.programmer_attr_zusatz: list[str] = []
        # CDX-75: nur Kopf 0 des Attributs steuern. Der Basis-Schluessel
        # (``attr``) spiegelt sich in der Mehrkopf-Aufloesung auf jeden Kopf
        # ohne eigenen Wert; mit dieser Markierung verankert der Fader die
        # anderen Koepfe vorher (wie der Getrennt-Modus, UI-06). Setzt nur die
        # Lade-Migration (``laser_twist#1`` -> ``laser_twist_y``, LAS-47).
        self.programmer_nur_kopf0: bool = False
        # FDR-01: Reichweite im PROGRAMMER-Modus — "all" = alle gepatchten Fixtures,
        # "selected" = nur die aktuelle Programmer-Auswahl, "group" = eine FESTE
        # Fixture-Gruppe (programmer_group), unabhaengig von der Live-Auswahl
        # (APC-Probier To-Do #4: PAR-Dim trifft die PARs ohne vorher anzuklicken).
        self.programmer_scope: str = "all"
        self.programmer_group: str = ""           # Gruppenname fuer scope == "group"
        # LAS-Speed: im PROGRAMMER-Modus 0..100% auf ein Wert-Teilband [min,max]
        # mappen (Default 0/255 = volle Reichweite = altes Verhalten). Für Laser
        # z. B. gobo_rotation-Dynamikbereich 192..223 = „Geschwindigkeit im
        # Uhrzeigersinn-Modus" (Fader hält das Muster im Modus + regelt Tempo).
        self.programmer_min: int = 0
        self.programmer_max: int = 255
        # F-26b: zu dimmende Feature-Gruppe im FEATURE_DIMMER-Modus (classify_attr-
        # Gruppenname: Intensity/Color/Gobo/Beam/Position/Effect). "" = Intensity.
        self.feature_attr: str = "Intensity"
        self.param_key: str = "speed"             # fuer EFFECT_PARAM-Modus
        # Phase E (Multi-Effekt): je gekoppeltem Effekt ein eigener gesteuerter
        # Parameter (Map fid -> param_key). Fehlt ein Eintrag -> param_key (Default).
        # Greift nur im EFFECT_PARAM-Modus; leer = alle Ziele nutzen param_key.
        self.param_keys_per_id: dict[int, str] = {}
        self.tempo_bus_id: str = ""               # fuer TEMPO_BUS-Modus ("" = aktiv/Default)
        # Live-Bearbeitung: bearbeitet den Effekt im benannten Edit-Slot (von einem
        # Effekt-Pad gesetzt). Greift nur, wenn keine feste function_id/-ids gesetzt
        # sind — dann statt „aktiver Effekt" das Slot-Ziel.
        self.edit_slot: str = ""
        # Effekt-Fader-Verhalten am unteren Anschlag (nur EFFECT_*-Modi):
        #   False = Fader REGELT nur (Effekt muss separat gestartet werden;
        #           bei 0 laeuft der Effekt mit Wert 0 weiter) — bisheriges Verhalten.
        #   True  = Fader STEUERT AN/AUS: Wert > 0 startet den/die Ziel-Effekte
        #           (falls noch nicht laufend), Wert == 0 stoppt sie wirklich.
        self.effect_autostart: bool = False
        self._value: int = 0          # 0–255
        self._drag_y: int | None = None
        self._drag_start_val: int = 0
        self._pegel_bei_druck: int | None = None   # VCB-50
        self._bg_color = QColor("#1a1a2e")
        self._fg_color = QColor("#ffffff")
        # MIDI CC binding
        self.midi_cc: int = -1        # -1 = kein MIDI
        self.midi_ch: int = 0         # 0 = alle Kanäle
        # MIDI-10: "cc" (wie bisher) oder "pitchbend" — Mackie-/X-Touch-Fader
        # senden Pitchbend, je Fader ein Kanal, 14 Bit. Bei Pitchbend ist
        # ``midi_cc`` nur der Merker „gebunden" (0), die Kennung ist ``midi_ch``.
        self.midi_type: str = "cc"
        # MIDI-17: Motor des Pult-Faders nachfuehren (nur Pitchbend mit festem
        # Kanal). Gespeichert nur, wenn an — alte Layouts bleiben gleich.
        self.midi_motor: bool = False
        self._motor = MotorFader(self._motor_senden)
        self._motor_timer = QTimer(self)
        self._motor_timer.setInterval(60)
        self._motor_timer.timeout.connect(self._motor_nachtrag)
        # Soft-Takeover-Laufzeitzustand (s. Klassen-Flag soft_takeover):
        #   _pickup_armed = True  -> wartet, bis der physische Fader den VC-Wert
        #                            durchfährt; bis dahin wird MIDI ignoriert.
        #   _last_cc      = letzter empfangener CC-Wert (0–255) zur Richtungs-/
        #                   Durchfahr-Erkennung; None = noch keine Referenz.
        self._pickup_armed: bool = False
        self._last_cc: int | None = None
        # Wert-Leitplanken: der Fader bildet seinen Hub 0..255 auf
        # [range_min, range_max] ab; invert dreht die Richtung. So lassen sich
        # Kanäle/Effekte bewusst nur in einem Teilbereich regeln ("halb anpassen"),
        # z. B. ein Dimmer der nie unter 30% oder ein invertierter Nebel-Fader.
        self.invert: bool = False
        self.range_min: int = 0       # 0–255
        self.range_max: int = 255     # 0–255
        self._live_stern_rect = None   # UI-129: zuletzt gemaltes Live-Sternchen
        self.resize(60, 200)
        # Zuweisbarer Submaster: jeder Fader ist ein eigener Submaster-Slot (eindeutig
        # pro Widget, id(self)). Wird der Fader geloescht, muss sein Slot im
        # OutputManager geraeumt werden — sonst dimmt sein letzter Wert weiter.
        self.destroyed.connect(lambda *_, s=id(self): _clear_submaster_slot(s))
        # F-26b: ebenso den Feature-Dimmer-Slot raeumen (sonst Geister-Feature-Dimmer).
        self.destroyed.connect(lambda *_, s=id(self): _clear_feature_dimmer_slot(s))
        # GDS-1: GRANDMASTER-Fader spiegelt den EINEN globalen grand_master (Load-Init
        # aus dem Live-Wert + Push-Sync). Hier nur der Callback-Slot; die Subscription
        # setzt _ensure_grandmaster_sync (idempotent) und wird bei destroy geraeumt.
        self._gm_sync_cb = None
        # GDS-1: Re-Entrancy-Guard — waehrend der Fader SELBST set_grand_master ruft
        # (Drag), seinen eigenen Push ignorieren, sonst ueberschriebe das effektive
        # (invert/range-gemappte) Ergebnis den rohen Griff-Wert (Snap/Blackout).
        self._gm_self_push = False

    # ── Value ─────────────────────────────────────────────────────────────────

    @property
    def value(self) -> int:
        return self._value

    @value.setter
    def value(self, v: int):
        self._value = max(0, min(255, v))
        self._apply()
        self.update()
        self._motor_folgen()            # MIDI-17

    # ── GDS-1: Grand-Master-Spiegelung ──────────────────────────────────────────
    def _ensure_grandmaster_sync(self):
        """Ein GRANDMASTER-Fader ist eine ANSICHT/Steuerung des EINEN globalen
        grand_master. Beim Laden/Modus-Wechsel den Fader aus dem LIVE-Wert fuellen
        (nicht dem gespeicherten 0) und Push-Aenderungen abonnieren — sonst zeigt er
        0 % trotz GM=voll und die erste Beruehrung schreibt die 0 -> Blackout-Sprung."""
        try:
            from src.core.app_state import get_state
            om = get_state().output_manager
        except Exception:
            return
        self._value = max(0, min(255, int(round(float(om.grand_master) * 255))))
        self.update()
        if self._gm_sync_cb is None:
            # GM-THREAD: nicht die Methode selbst abonnieren, sondern das Signal
            # emittieren — der Push kann aus dem MIDI-Thread kommen (s. Klassenkopf).
            self._gm_pushed_sig.connect(self._on_grand_master_pushed)
            self._gm_sync_cb = lambda gm: self._gm_pushed_sig.emit(float(gm))
            om.subscribe_grand_master(self._gm_sync_cb)
            # GC-sicher raeumen: die Lambda haelt NUR om + cb (nicht self ueber eine
            # zusaetzliche Closure) — bei Qt-Loeschung wird die Subscription geloest.
            self.destroyed.connect(
                lambda *_, om=om, cb=self._gm_sync_cb: om.unsubscribe_grand_master(cb))

    def _teardown_grandmaster_sync(self):
        """Beim Verlassen des GRANDMASTER-Modus die Push-Subscription loesen."""
        if self._gm_sync_cb is not None:
            try:
                from src.core.app_state import get_state
                get_state().output_manager.unsubscribe_grand_master(self._gm_sync_cb)
            except Exception:
                pass
            self._gm_sync_cb = None

    def _value_for_output(self, out: int) -> int:
        """Umkehrung von _effective_value: der rohe Griff-Wert (_value), dessen
        Ausgabe ``out`` (0..255) ergibt — damit der Griff bei externer GM-Aenderung
        an der richtigen Stelle steht (identisch fuer Default-Fader lo=0/hi=255/kein
        invert; korrekt fuer invertierte/geranged Fader)."""
        lo, hi = self.range_min, self.range_max
        if lo > hi:
            lo, hi = hi, lo
        if hi == lo:                          # kollabierter Bereich -> Griff belassen
            return self._value
        ratio = max(0.0, min(1.0, (out - lo) / (hi - lo)))
        if self.invert:
            ratio = 1.0 - ratio
        return max(0, min(255, int(round(ratio * 255))))

    # ── VCB-50: Pegel von aussen nachziehen (nur Modus „Playback (Executor)“) ──
    #: Toleranz in Ausgabe-Stufen (0..255): ein Reglerschritt. Rundung aus
    #: Web/OSC/MIDI (z. B. 0,505) bewegt den Griff nicht.
    NACHZIEH_TOLERANZ = 1

    def _engine_pegel(self) -> int | None:
        """Pegel des zugeordneten Executors (0..255) — derselbe Executor, den
        ``_apply`` schreibt (``playback_engine.executors[playback_slot]``, also
        die aktuelle Seite). ``None`` = anderer Modus, kein Slot, nicht lesbar."""
        if self.mode != SliderMode.PLAYBACK or self.playback_slot is None:
            return None
        try:
            from src.core.app_state import get_state
            executors = get_state().playback_engine.executors
            slot = int(self.playback_slot)
            if not 0 <= slot < len(executors):
                return None
            fv = float(executors[slot].fader_value)
        except Exception:
            return None
        if fv != fv:                      # NaN
            return None
        return max(0, min(255, int(round(fv * 255))))

    def gehalten(self) -> bool:
        """Haelt der Bediener den Griff (Maus oder Finger)? Am VC-Fader kommt
        auch der Finger als Mausdruck an (``_drag_y``); ``finger_haelt`` deckt
        zusaetzlich einen von ziehen_scrollen zurueckgehaltenen Druck ab."""
        if self._drag_y is not None:
            return True
        try:
            from src.ui.ziehen_scrollen import finger_haelt
            return bool(finger_haelt(self))
        except Exception:
            return False

    def pegel_nachziehen(self, nachfuehren: bool = True) -> bool:
        """VCB-50: einen Pegel, der von AUSSEN in den Executor kam (Web/Socket,
        OSC, MIDI-Mapping, Executor-Leiste, anderer VC-Fader), am Griff zeigen.

        * Nur Modus PLAYBACK; im Bearbeiten-Modus nichts; gehalten (Maus/Finger)
          nichts — danach gilt der Bedienerwert (``mouseReleaseEvent``).
        * Nur Anzeige: KEIN ``_apply`` -> 0 Schreibzugriffe in die Engine, kein
          Echo an Web/OSC.
        * Invert/Bereich: ``_value_for_output`` rechnet den Engine-Pegel auf die
          Griffstellung zurueck; ausserhalb des Bereichs steht der Griff am
          Anschlag (geklemmt) — danach wird nichts mehr gesetzt (kein Flattern).
        * Toleranz ein Reglerschritt, gesetzt wird nur bei Aenderung.
        * ``nachfuehren``: Motorfader fahren dem neuen Wert nach (der Bericht
          der Motorfahrt gilt per ``MotorFader.eingang`` als Echo, nicht als
          Eingabe — kein Ping-Pong); ohne Motor, aber mit MIDI-Bindung und
          Soft-Takeover wird der Fader armiert, damit der Pult-Fader erst beim
          Durchfahren des neuen Werts uebernimmt (kein Sprung). ``False`` nutzt
          der Bankwechsel, der beides danach selbst macht (``arm_pickup``).

        ``True`` = Griff bewegt."""
        if self.mode != SliderMode.PLAYBACK or self.playback_slot is None:
            return False                  # andere Modi bleiben unveraendert
        if getattr(self, "_edit_mode", False) or self.gehalten():
            return False
        if not self._motor_auf_aktiver_bank():
            return False
        out = self._engine_pegel()
        if out is None:
            return False
        if abs(self._effective_value() - out) <= self.NACHZIEH_TOLERANZ:
            return False
        roh = self._value_for_output(out)
        if roh == self._value:
            return False                  # geklemmt: steht schon am Anschlag
        self._value = roh
        if nachfuehren:
            if VCSlider.soft_takeover and self.midi_cc is not None and self.midi_cc >= 0:
                self._pickup_armed = True
                self._last_cc = None
            self._motor_folgen()          # Motor faehrt mit; sendet er, faellt Pickup weg
        self.update()
        return True

    def _on_grand_master_pushed(self, gm: float):
        """Externe grand_master-Aenderung (Header-Fader, MIDI, anderer VC-Fader) ->
        NUR die Anzeige nachfuehren, KEIN _apply (sonst Feedback-Loop
        set_grand_master -> cb -> set_grand_master). Den EIGENEN Push (Drag) ignorieren,
        damit der rohe Griff-Wert nicht durch das effektive Ergebnis ersetzt wird."""
        if self._gm_self_push:
            return
        try:
            out = max(0, min(255, int(round(float(gm) * 255))))
            self._value = self._value_for_output(out)
            self.update()
        except Exception:
            pass
        self._motor_folgen()            # MIDI-17: GM von woanders -> Motor folgt

    def _effective_value(self) -> int:
        """Tatsächlicher Ausgabewert: der Hub 0..255 wird auf [range_min, range_max]
        abgebildet, optional invertiert. min==max -> konstanter Wert (kein
        Division-by-zero, da hier nicht geteilt wird). Ergebnis stets 0..255."""
        ratio = self._value / 255.0
        if self.invert:
            ratio = 1.0 - ratio
        lo, hi = self.range_min, self.range_max
        if lo > hi:                       # vertauschte Grenzen tolerieren
            lo, hi = hi, lo
        return max(0, min(255, int(round(lo + ratio * (hi - lo)))))

    @staticmethod
    def _andere_koepfe_verankern(state, fid, attr: str) -> None:
        """CDX-75: vor dem Schreiben des Basis-Schluessels ``attr`` jeden
        weiteren Kopf (``attr#N``) ohne eigenen Wert auf seinen JETZT
        wirksamen Wert setzen (Basis-Wert, sonst Kanal-Default) — dieselbe
        Regel wie ``ProgrammerView._seed_separate_head`` (UI-06). Danach
        trifft der Fader nur Kopf 0. Best-effort: ein Fehler laesst alles,
        wie es war."""
        try:
            from src.core.app_state import channel_occurrence_keys
            chans = state._channels_for_fid(fid)
            if not chans:
                return
            prog = state.programmer.get(fid, {})
            for ch, key in channel_occurrence_keys(chans):
                if ch.attribute != attr or key == attr or key in prog:
                    continue
                base = prog.get(attr)
                if base is None:
                    base = int(getattr(ch, "default_value", 0) or 0)
                state.set_programmer_value(fid, key, base)
                prog = state.programmer.get(fid, {})
        except Exception:
            pass

    def _programmer_mapped(self, v) -> int:
        """0..255-Faderwert auf das Teilband [programmer_min, programmer_max]
        abbilden (Default 0/255 = identisch). Für Laser-Speed: der Fader hält den
        Kanal im gewählten Dynamik-Bereich und regelt darin das Tempo."""
        lo = max(0, min(255, int(getattr(self, "programmer_min", 0))))
        hi = max(0, min(255, int(getattr(self, "programmer_max", 255))))
        if hi < lo:
            lo, hi = hi, lo
        if lo == 0 and hi == 255:
            return int(v)
        return int(round(lo + (int(v) / 255.0) * (hi - lo)))

    def _apply(self):
        from src.core.app_state import get_state
        state = get_state()
        v = self._effective_value()       # Leitplanken (Range/Invert) angewandt
        # Optional: Effekt-Fader steuert auch An/Aus (siehe effect_autostart).
        if self.mode in (SliderMode.EFFECT_INTENSITY, SliderMode.EFFECT_SPEED,
                         SliderMode.EFFECT_PARAM):
            self._autostart_targets()
        if self.mode == SliderMode.GRANDMASTER:
            try:
                self._gm_self_push = True    # eigenen Push im Callback ignorieren
                state.output_manager.set_grand_master(v / 255.0)
            except Exception:
                pass
            finally:
                self._gm_self_push = False
        elif self.mode == SliderMode.BPM:
            # Globales Tempo 30..300 BPM -> Beat-Effekte folgen.
            # WP-8: set_manual_bpm() statt set_bpm() — das Ziehen des BPM-Faders
            # erzwingt damit den MANUAL-Modus (der Fader ist die Tempo-Quelle).
            try:
                from src.core.engine.bpm_manager import get_bpm_manager
                get_bpm_manager().set_manual_bpm(30.0 + (v / 255.0) * 270.0)
            except Exception:
                pass
        elif self.mode == SliderMode.TEMPO_BUS:
            # Tempo-Sync Phase 5: BPM eines benannten Bus (30..300), unabhaengig
            # vom globalen Leader. "" = aktiver/Default-Bus.
            try:
                from src.core.engine.tempo_bus import get_tempo_bus_manager
                bus = get_tempo_bus_manager().resolve(self.tempo_bus_id)
                if bus is not None:
                    bus.set_bpm(30.0 + (v / 255.0) * 270.0)
            except Exception:
                pass
        elif self.mode == SliderMode.SPEED:
            # Geschwindigkeit ALLER laufenden zeitbasierten Effekte 0.1..4.0x
            # (Chaser, Sequence, Carousel, RGB-Matrix, EFX). Der Master multipliziert
            # die jeweilige Basisrate.
            try:
                from src.core.engine.function_manager import get_function_manager
                from src.core.engine.chaser import Chaser
                from src.core.engine.sequence import Sequence
                from src.core.engine.carousel import Carousel
                from src.core.engine.rgb_matrix import RgbMatrixInstance
                from src.core.engine.efx import EfxInstance
                timed = (Chaser, Sequence, Carousel, RgbMatrixInstance, EfxInstance)
                mult = 0.1 + (v / 255.0) * 3.9
                for f in get_function_manager().all():
                    if isinstance(f, timed) and f.is_running:
                        f.speed = mult
            except Exception:
                pass
        elif self.mode == SliderMode.EFFECT_INTENSITY:
            # Helligkeits-Master eines Effekts ODER einer Effekt-Gruppe
            # (function_ids). Leer -> aktiver Effekt.
            lvl = v / 255.0
            for f in self._effect_targets():
                f.intensity = lvl
        elif self.mode == SliderMode.EFFECT_SPEED:
            # Tempo-Master eines Effekts/einer Gruppe (0.1..4.0x).
            spd = 0.1 + (v / 255.0) * 3.9
            for f in self._effect_targets():
                f.speed = spd
        elif self.mode == SliderMode.EFFECT_PARAM:
            # Phase 6: beliebiger Effekt-Parameter live. Fader 0..255 → Wertebereich
            # der ParamSpec (im Effekt). Leere Bindung = aktiver Effekt.
            try:
                from src.core.engine import effect_live
                targets = self._all_target_fids() or [self._resolved_effect_fid()]
                for fid in targets:
                    # Phase E: je Effekt darf ein eigener Parameter gesteuert werden;
                    # fehlt ein Eintrag, gilt der Default-param_key des Faders.
                    key = self.param_keys_per_id.get(fid, self.param_key) if fid is not None else self.param_key
                    effect_live.set_param_normalized(key, v / 255.0, fid)
            except Exception:
                pass
        elif self.mode == SliderMode.PROGRAMMER:
            attr = self.programmer_attr or "intensity"
            try:
                if self.programmer_scope == "group" and self.programmer_group:
                    fids = self._group_fids(state, self.programmer_group)
                    # „leer -> alle" nur, wenn die Gruppe WIRKLICH keine Zellen
                    # hat (FM-41): eine reine Weiss-Gruppe hat keine ganzen
                    # Geraete und fuehre sonst das ganze Rig.
                    if not fids and not self._hat_zellen(state, self.programmer_group):
                        fids = [f.fid for f in state.get_patched_fixtures()]
                elif self.programmer_scope == "selected":
                    # Fallback „nichts gewaehlt -> alle" — aber nur, wenn wirklich
                    # NICHTS gewaehlt ist (FM-41: reine Weiss-Auswahl -> nichts).
                    fids = _auswahl_ziel_fids(state, rueckfall="alle")
                else:
                    fids = [f.fid for f in state.get_patched_fixtures()]
                pv = self._programmer_mapped(v)   # LAS-Speed: 0..255 → [min,max]
                attrs = [attr] + [a for a in self.programmer_attr_zusatz
                                  if a and a != attr]
                for fid in fids:
                    if self.programmer_nur_kopf0:
                        self._andere_koepfe_verankern(state, fid, attr)
                    for _a in attrs:
                        state.set_programmer_value(fid, _a, pv)
            except Exception:
                pass
        elif self.mode == SliderMode.VJ_MASTER:
            # VJ-11: Master-Dimmer aller Bildschirme (ohne Gruppe).
            try:
                from src.core.vj.vc_anbindung import master_fader
                master_fader(state, v)
            except Exception:
                pass
        elif self.mode == SliderMode.LEVEL:
            # universes ist ein dict mit 1-basierten Keys — Universe bei Bedarf
            # anlegen, damit der Fader auch ohne gepatchte Fixture funktioniert
            # (analog SimpleDesk). Frueher: "< len(...)" -> KeyError: 0 -> Crash.
            u = state.universes.get(self.dmx_universe)
            if u is None:
                u = state.output_manager.add_universe(self.dmx_universe)
                state.universes[self.dmx_universe] = u
            u.set_channel(self.dmx_channel, v)
        elif self.mode == SliderMode.PLAYBACK and self.playback_slot is not None:
            slot = self.playback_slot
            executors = state.playback_engine.executors
            if 0 <= slot < len(executors):
                executors[slot].fader_value = v / 255.0
        elif self.mode == SliderMode.SUBMASTER:
            # Zuweisbarer Submaster: eigener Slot pro Fader (id(self)), optional auf
            # bestimmte Geraete/Gruppen beschraenkt (Reichweite). fids=None ->
            # globaler Submaster (wirkt auf alles, bisheriges Verhalten).
            try:
                fids, heads = self._submaster_targets(state)
                state.output_manager.set_submaster(id(self), v / 255.0, fids,
                                                   heads=heads or None)
            except Exception:
                pass
        elif self.mode == SliderMode.GROUP_DIMMER:
            # F-25: multiplikativer Gruppen-Dimmer über set_group_dimmer().
            try:
                fids = self._group_fids(state, self.programmer_group)
                state.set_group_dimmer(fids, v / 255.0)
            except Exception:
                pass
        elif self.mode == SliderMode.FEATURE_DIMMER:
            # F-26b: per-Slot Feature-Dimmer ueber set_feature_dimmer (Render 4b²).
            # Dimmt die gewaehlte Feature-Gruppe (feature_attr) einer festen Gruppe;
            # leeres/"Intensity" feature_attr -> Default = Helligkeit.
            try:
                fids = self._group_fids(state, self.programmer_group)
                feats = ({self.feature_attr}
                         if self.feature_attr and self.feature_attr != "Intensity"
                         else None)
                state.set_feature_dimmer(id(self), fids, feats, v / 255.0)
            except Exception:
                pass

    @staticmethod
    def _group_fids(state, group_name: str) -> list[int]:
        """Fids einer FESTEN Fixture-Gruppe (Name) in Raster-Reihenfolge (To-Do #4).
        Delegiert an die zentrale Auflösung in app_state (dedupliziert)."""
        try:
            return state.group_fids_by_name(group_name)
        except Exception:
            return []

    @staticmethod
    def _hat_zellen(state, group_name) -> bool:
        """Hat die Gruppe ueberhaupt Zellen (auch Weiss-Zellen)? FM-41."""
        fn = getattr(state, "group_zellen_by_name", None)
        try:
            return bool(fn(group_name)) if callable(fn) else False
        except Exception:
            return False

    @staticmethod
    def _group_zellen(state, group_name: str) -> list[str]:
        """Achsen-bewusste Zellen der Gruppe (FM-41); faellt auf die
        kopf-aufloesende Fassung zurueck, wenn der State sie nicht kennt."""
        fn = getattr(state, "group_zellen_by_name", None)
        try:
            if callable(fn):
                return fn(group_name)
            return state.group_cells_by_name(group_name)
        except Exception:
            return []

    @staticmethod
    def _group_cells(state, group_name: str) -> list[str]:
        """FEINE Zellen einer FESTEN Fixture-Gruppe (``"fid"`` / ``"fid:head"``) in
        Raster-Reihenfolge — die kopf-aufloesende Schwester von ``_group_fids``
        (FM-HEADLAYOUT A4). Der Submaster nutzt DIESE, weil er beides braucht
        (Geraete UND Koepfe) und die Gruppe pro Fader-Bewegung nur EINMAL abfragen
        darf; ``base_fids_in_cells`` liefert daraus dieselben fids wie
        ``_group_fids``."""
        try:
            return state.group_cells_by_name(group_name)
        except Exception:
            return []

    @staticmethod
    def _available_feature_groups(group_name: str) -> list[str]:
        """F-26b: die in den Fixtures der gewaehlten Gruppe tatsaechlich vorhandenen
        classify_attr-Feature-Gruppen (Capabilities), in sinnvoller Reihenfolge,
        Intensity immer zuerst. Ohne Gruppe / ohne Treffer -> Standardliste. Qt-frei."""
        _ORDER = ["Intensity", "Color", "Position", "Gobo", "Beam", "Effect"]
        try:
            from src.core.app_state import get_state
            from src.core.attr_groups import classify_attr
            st = get_state()
            fids = st.group_fids_by_name(group_name) if group_name else []
            present = set()
            for fid in fids:
                entry = st._fix_index.get(fid)
                if not entry:
                    continue
                _fx, chans = entry
                for ch in chans:
                    attr = (getattr(ch, "attribute", "") or "").lower()
                    if attr:
                        present.add(classify_attr(attr))
            avail = [g for g in _ORDER if g in present]
            if avail:
                return avail if "Intensity" in avail else (["Intensity"] + avail)
        except Exception:
            pass
        return list(_ORDER)

    def _submaster_target_fids(self, state):
        """Reichweite eines Submaster-Faders -> Ziel-fids oder None (= global/alle).
        'all' -> None (wirkt auf alles, bisheriges Verhalten); 'group' -> fids der
        festen Gruppe; 'selected' -> aktuelle Programmer-Auswahl (Snapshot). Leere
        Aufloesung -> [] (Fader ohne Wirkung, statt versehentlich alles zu dimmen).
        Nur die fid-Sicht auf ``_submaster_targets`` — EINE Aufloesungs-Quelle."""
        return self._submaster_targets(state)[0]

    def _submaster_targets(self, state):
        """FM-HEADLAYOUT A4: ``(fids, heads)`` eines Submaster-Faders in EINEM
        Durchgang — ``fids`` wie bisher (``None`` = global/alle), ``heads`` als
        ``{fid: {head}}`` bzw. leeres Dict.

        Leeres ``heads`` = keine Kopf-Einschraenkung (ganze Geraete) und damit exakt
        das Bestandsverhalten — der Normalfall. Die Koepfe stammen aus den FEINEN
        Zellen DERSELBEN Reichweite, die auch die fids bestimmt:

        * ``'selected'`` -> die Programmer-Kopf-Auswahl (Slice 5, ``fid:head``),
        * ``'group'``    -> die Kopf-Zellen des Gruppen-Rasters (Slice 3
          „Koepfe einzeln → Raster") — das ist der PERSISTENTE Weg: die Gruppe
          liegt in der Show, der Fader braucht kein eigenes neues Feld,
        * ``'all'``      -> nie (ein globaler Submaster kennt keine Koepfe).

        Die Vorrang-Regel („ganze Zelle schlaegt Kopf-Zellen") liegt in
        ``group_cells.head_restrictions``, die Pruefung gegen den echten Patch in
        ``AppState.validate_head_restrictions`` — dort faellt „alle Koepfe" wieder
        auf das ganze Geraet zurueck. Beides EINE Quelle fuer beide Reichweiten.

        Die Gruppe wird bewusst nur EINMAL abgefragt (``group_cells_by_name`` statt
        zusaetzlich ``group_fids_by_name``): ``_apply`` laeuft bei jeder Maus-/MIDI-
        Bewegung des Faders, zwei DB-Sessions pro Tick waeren spuerbar."""
        scope = self.programmer_scope or "all"
        if scope not in ("group", "selected"):
            return None, {}
        try:
            from src.core.group_cells import (head_restrictions, base_fids_in_cells,
                                              weiss_restrictions)
            if scope == "group":
                if not self.programmer_group:
                    return None, {}
                # FM-41: achsen-bewusst, EINE Abfrage (Weiss-Zellen inklusive).
                cells = self._group_zellen(state, self.programmer_group)
                fids = base_fids_in_cells(cells)
            else:
                cells = state.get_selected_cells()
                fids = list(state.get_selected_fids())
            heads = dict(state.validate_head_restrictions(head_restrictions(cells)) or {})
            # FM-41: Geraete NUR mit Weiss-Zellen — der Fader dimmt genau deren
            # Weiss-Segmente. Ziel-fid UND Einschraenkung kommen ZUSAMMEN dazu:
            # ein fid ohne Einschraenkung hiesse „ganzes Geraet" (der Befund,
            # vor dem der Backlog warnte).
            validate_w = getattr(state, "validate_weiss_restrictions", None)
            if callable(validate_w):
                for fid, keys in (validate_w(weiss_restrictions(cells)) or {}).items():
                    if fid in fids:
                        continue
                    fids.append(fid)
                    heads[fid] = set(keys)
            return fids, heads
        except Exception:
            return [], {}

    def _submaster_target_heads(self, state) -> dict:
        """Nur die Kopf-Einschraenkung (Sicht auf ``_submaster_targets``)."""
        return self._submaster_targets(state)[1]

    def _resolved_effect_fid(self):
        """Einzel-Ziel-fid für Effekt-Modi: feste function_id, sonst der Live-Edit-Slot
        (von einem Effekt-Pad gesetzt), sonst None (= aktiver Effekt)."""
        if self.function_id is not None:
            return self.function_id
        if self.edit_slot:
            try:
                from src.core.engine import effect_live
                fid = effect_live.get_edit_target(self.edit_slot)
                if fid is not None:
                    return fid
            except Exception:
                pass
        return None

    def _effect_target(self):
        """Einzel-Zielfunktion fuer die EFFECT_*-Modi: feste Bindung ueber
        function_id / Live-Edit-Slot, sonst der gerade aktive Effekt."""
        try:
            from src.core.engine.function_manager import get_function_manager
            fm = get_function_manager()
            fid = self._resolved_effect_fid()
            if fid is not None:
                return fm.get(fid)
            return fm.active_function()
        except Exception:
            return None

    def _effect_targets(self) -> list:
        """Alle Zielfunktionen: function_ids (Gruppen-Submaster) ODER der eine
        function_id / der aktive Effekt. Nicht gefundene IDs werden uebersprungen."""
        try:
            from src.core.engine.function_manager import get_function_manager
            fm = get_function_manager()
            # VCB-20: function_id UND function_ids zusammenfuehren (wie _all_target_fids),
            # statt function_id zu verwerfen, sobald function_ids gesetzt ist.
            ids = self._all_target_fids()
            if ids:
                return [f for f in (fm.get(i) for i in ids) if f is not None]
        except Exception:
            return []
        f = self._effect_target()
        return [f] if f is not None else []

    def _all_target_fids(self) -> list[int]:
        """Phase E: alle gekoppelten Effekt-IDs (function_id + function_ids),
        function_id zuerst, dedupliziert. Leer = keine feste Bindung
        (-> der Aufrufer faellt auf den aktiven/Edit-Slot-Effekt zurueck)."""
        ids: list[int] = []
        if self.function_id is not None:
            ids.append(int(self.function_id))
        for i in self.function_ids:
            try:
                iv = int(i)
            except (TypeError, ValueError):
                continue
            if iv not in ids:
                ids.append(iv)
        return ids

    def _modify_arten(self) -> list[str]:
        """ENG-37-B: Betriebsarten der FEST gebundenen Ziel-Effekte, die als
        Modify-Effekt laufen (nur Effekt-Modi). Der Rueckfall „aktiver Effekt"
        zeigt bewusst nichts — sein Ziel wechselt mit jedem Start."""
        if self.mode not in (SliderMode.EFFECT_INTENSITY, SliderMode.EFFECT_SPEED,
                             SliderMode.EFFECT_PARAM):
            return []
        fids = self._all_target_fids()
        if not fids:
            return []
        try:
            from src.core.engine.function_manager import get_function_manager
            from src.ui.widgets.modify_zeichen import modify_arten
            return modify_arten(fids, get_function_manager())
        except Exception:
            return []

    def event(self, e):
        # ENG-37-B: Tooltip ueber dem Zeichen erklaert die Betriebsart.
        try:
            from src.ui.widgets.modify_zeichen import zeige_modify_tooltip
            if zeige_modify_tooltip(self, e):
                return True
        except Exception:
            pass
        # UI-129: Tooltip-Zusatz „live bearbeitet", solange das Sternchen steht.
        try:
            from src.ui.widgets.live_stern import zeige_live_stern_tooltip
            if zeige_live_stern_tooltip(self, e):
                return True
        except Exception:
            pass
        return super().event(e)

    # ── UI-129: Sternchen „Effekt live bearbeitet" ───────────────────────────
    def live_stern_fid(self):
        """Die EINE fest gebundene Funktion dieses Faders — oder None.

        Nur die Effekt-Modi (Helligkeit/Tempo/Parameter) mit genau einem festen
        Ziel. Ein Fader ohne feste Funktion (Edit-Slot bzw. „aktiver Effekt")
        wirkt auf das aktuelle Ziel und zeigt nichts; ein Gruppen-Fader
        (mehrere Effekte) ebenso nicht."""
        if self.mode not in (SliderMode.EFFECT_INTENSITY, SliderMode.EFFECT_SPEED,
                             SliderMode.EFFECT_PARAM):
            return None
        fids = self._all_target_fids()
        return fids[0] if len(fids) == 1 else None

    def live_stern_sichtbar(self) -> bool:
        """Zeigt dieser Fader gerade das Sternchen? (ohne Malen pruefbar)"""
        from src.ui.widgets.live_stern import ist_live_editiert_fid
        return ist_live_editiert_fid(self.live_stern_fid())

    def _autostart_targets(self):
        """Nur wenn ``effect_autostart`` aktiv ist: der Fader steuert zusaetzlich
        An/Aus der Ziel-Effekte. Wert > 0 startet sie (falls noch nicht laufend),
        Wert == 0 stoppt sie wirklich. Ohne festes Ziel (function_id/-ids leer ->
        „aktiver Effekt") wird nichts erzwungen. Bei effect_autostart == False
        bleibt der Effekt unberuehrt und der Fader regelt nur."""
        if not self.effect_autostart:
            return
        _fid = self._resolved_effect_fid()
        # VCB-20: function_id + function_ids zusammenfuehren; nur wenn beide leer
        # sind, auf den aufgeloesten (aktiven/Edit-Slot-)Effekt zurueckfallen.
        ids = self._all_target_fids() or ([_fid] if _fid is not None else [])
        if not ids:
            return
        try:
            from src.core.engine.function_manager import get_function_manager
            fm = get_function_manager()
        except Exception:
            return
        on = self._effective_value() > 0
        for fid in ids:
            if fid is None:
                continue
            try:
                fid = int(fid)
                if on:
                    # ENG-37: Ein Effekt mit Ausblendzeit „laeuft" nach dem Stopp
                    # noch, waehrend er ausblendet. Zieht man den Fader in dieser
                    # Zeit wieder auf, muss er neu starten — sonst blendet er zu
                    # Ende aus und bleibt aus, obwohl der Fader oben steht.
                    if (not fm.is_running(fid)
                            or getattr(fm.get(fid), "_releasing", False)):
                        fm.start(fid)
                elif fm.is_running(fid):
                    fm.stop(fid)
            except Exception:
                pass

    # ── MIDI ─────────────────────────────────────────────────────────────────

    # Toleranz (0–255) für den Pickup-„Treffer".  ~2 MIDI-Schritte.
    _PICKUP_TOLERANCE = 4

    def arm_pickup(self):
        """Aktiviert Soft-Takeover für diesen Fader (falls global eingeschaltet):
        der nächste MIDI-Zugriff wirkt erst, wenn der physische Fader den aktuellen
        VC-Wert durchfährt. Wird bei jedem Bank-/Seitenwechsel aufgerufen."""
        # MIDI-17: ein Motorfader faehrt nach dem Wechsel auf den Wert der
        # neuen Seite (nur der Fader der aktiven Bank, s. _motor_folgen).
        if VCSlider.soft_takeover:
            # Zuerst armieren: kommt die Motorfahrt gleich an (_motor_senden),
            # steht der Pult-Fader am VC-Wert und der Pickup faellt wieder weg
            # (CDX-72). Ohne Motor oder ohne Ausgang bleibt er armiert.
            self._pickup_armed = True
            self._last_cc = None
        if self._motor_aktiv():
            if not self._motor_auf_aktiver_bank():
                # Bank verlassen: das Loslassen erreicht diesen Fader nicht mehr
                # (MIDI geht nur an die aktive Bank) — keine haengende Sperre.
                self._motor.vergessen()
            else:
                # CDX-72: haelt die Hand den Pult-Fader gerade (Beruehrung kam
                # noch an den Fader der vorigen Bank), uebernimmt der Fader der
                # neuen Bank die Sperre — sonst fuehre er gegen die Hand.
                self._beruehrung_uebernehmen()
        self._motor_folgen(erzwingen=True)
        if VCSlider.soft_takeover:
            self.update()

    def _beruehrung_uebernehmen(self) -> None:
        canvas = self._find_canvas()
        # CDX-72 (Pruefung): auch ohne Beruehrungssensor — hat die Hand den
        # Pult-Fader eben noch geschoben (Eingabe ging an den Fader der vorigen
        # Bank), wartet der Motor die Hand-Ruhe ab wie nach eigener Eingabe.
        vor = getattr(canvas, "motor_hand_vor", None)
        if callable(vor):
            try:
                from src.core.midi.midi_mapper import MOTOR_HAND_RUHE_S
                seit = vor(int(self.midi_ch))
                if seit is not None and seit < MOTOR_HAND_RUHE_S:
                    self._motor.hand_gesehen(seit)
            except Exception:
                pass
        fn = getattr(canvas, "motor_beruehrt", None)
        if not callable(fn):
            return
        try:
            from src.core.midi.midi_mapper import mackie_touch_note
            note = mackie_touch_note(self.midi_ch)
            if note is not None and fn(note):
                self._motor.beruehrung(True)
        except Exception:
            pass

    def handle_midi(self, msg) -> bool:
        if self._motor_aktiv() and self._motor_beruehrung(msg):
            return False                # die Note laeuft normal weiter
        if self.midi_cc < 0 or msg.msg_type != self.midi_type:
            return False
        if self.midi_ch != 0 and self.midi_ch != msg.channel:
            return False
        if self.midi_type == "cc" and msg.data1 != self.midi_cc:
            return False
        # MIDI-17: Bericht der eigenen Motorfahrt ist keine Eingabe.
        if self._motor_aktiv() and self._motor.eingang(wert14(msg)):
            return True
        # MIDI-10: Pitchbend mit 14 Bit — alle 256 Stufen erreichbar (CC: 128).
        iv = round(fader_wert(msg) * 255)

        # Ohne Soft-Takeover (oder nicht „armiert"): direkt übernehmen.
        if not VCSlider.soft_takeover or not self._pickup_armed:
            self._last_cc = iv
            self.value = iv
            return True

        # Soft-Takeover: erst übernehmen, wenn der physische Fader den aktuellen
        # VC-Wert erreicht/durchfährt — sonst MIDI ignorieren (kein Sprung).
        prev = self._last_cc
        self._last_cc = iv
        cur = self._value
        caught = abs(iv - cur) <= self._PICKUP_TOLERANCE
        if not caught and prev is not None:
            caught = (prev <= cur <= iv) or (iv <= cur <= prev)
        if caught:
            self._pickup_armed = False
            self.value = iv            # ab jetzt normal mitlaufen
        else:
            self.update()              # nur den Pickup-Hinweis (Pfeil) auffrischen
        return True

    # ── MIDI-17: Motorfader nachführen ─────────────────────────────────────────

    def _motor_aktiv(self) -> bool:
        """Nur ein Pitchbend-Fader mit festem Kanal hat einen Motor, den man
        anfahren kann („Alle“ wüsste nicht, welchen)."""
        if getattr(self, "_motor", None) is None:
            return False                # noch im Aufbau (__init__)
        return (bool(self.midi_motor) and self.midi_type == "pitchbend"
                and self.midi_cc >= 0 and 1 <= int(self.midi_ch) <= 16)

    def _motor_beruehrung(self, msg) -> bool:
        """Beruehrungs-Note dieses Faders (Mackie: Fader n = Note 103+n auf
        Kanal 1). ``True`` = war die Note dieses Faders."""
        from src.core.midi.midi_mapper import TOUCH_KANAL, mackie_touch_note
        if msg.msg_type not in ("note_on", "note_off") or msg.channel != TOUCH_KANAL:
            return False
        if msg.data1 != mackie_touch_note(self.midi_ch):
            return False
        self._motor.beruehrung(msg.msg_type == "note_on" and msg.data2 > 0)
        self._motor_timer_planen()
        return True

    def _motor_auf_aktiver_bank(self) -> bool:
        canvas = self._find_canvas()
        fn = getattr(canvas, "on_active_bank", None)
        if not callable(fn):
            return True                 # ohne Canvas (Test, Vorschau) kein Bankbegriff
        try:
            return bool(fn(self))
        except Exception:
            return False

    def _motor_folgen(self, erzwingen: bool = False) -> None:
        """Den Motor auf die aktuelle Griff-Stellung fahren (oder den Auftrag
        merken, solange die Hand am Fader ist)."""
        if not self._motor_aktiv() or not self._motor_auf_aktiver_bank():
            return
        wert = int(round(self._value / 255.0 * 16383))
        self._motor.melden(wert, erzwingen=erzwingen)
        self._motor_timer_planen()

    def _motor_timer_planen(self) -> None:
        try:
            if self._motor.wartet:
                if not self._motor_timer.isActive():
                    self._motor_timer.start()
            elif self._motor_timer.isActive():
                self._motor_timer.stop()
        except RuntimeError:
            pass                        # Widget wird gerade zerstoert

    def _motor_nachtrag(self) -> None:
        if not self._motor_aktiv() or not self._motor_auf_aktiver_bank():
            self._motor.vergessen()
        else:
            self._motor.nachtrag()
        self._motor_timer_planen()

    def _motor_senden(self, wert: int) -> bool:
        try:
            from src.core.midi.midi_manager import (
                get_midi_manager, ist_apc_ausgang)
            mm = get_midi_manager()
            if ist_apc_ausgang(mm):
                return False            # MIDI-18: kein Motor am APC, spaeter erneut
            ok = bool(mm.send_pitchbend(int(self.midi_ch), wert))
        except Exception:
            return False
        if ok and getattr(self, "_pickup_armed", False):
            # CDX-72: der Motor faehrt den Pult-Fader auf den VC-Wert — es gibt
            # nichts mehr abzuholen. Sonst entschiede der erste Handbericht
            # allein, und ein Sprung > Toleranz wuerde ignoriert.
            self._pickup_armed = False
            self._last_cc = None
            try:
                self.update()
            except RuntimeError:
                pass
        return ok

    # ── MIDI Teach (siehe VCWidget) — Fader bindet CC oder Pitchbend ───────────

    def supports_midi_teach(self) -> bool:
        return True

    def _midi_teach_kinds(self):
        return ("cc", "pitchbend")          # MIDI-10

    def current_midi_binding(self):
        if self.midi_cc is None or self.midi_cc < 0:
            return None
        if self.midi_type == "pitchbend":
            return ("pitchbend", self.midi_ch, 0)
        return ("cc", self.midi_ch, self.midi_cc)

    def apply_midi_binding(self, msg_type, channel, data1):
        self._motor.vergessen(sensor=True)  # MIDI-17: anderer Fader, neuer Zustand
        if data1 is None or data1 < 0:
            self.midi_cc = -1
            self.midi_type = "cc"
            return
        if msg_type == "pitchbend":
            self.midi_type = "pitchbend"
            self.midi_cc = 0                # gebunden; die Kennung ist der Kanal
            self.midi_ch = channel or 0
        elif msg_type == "cc":
            self.midi_type = "cc"
            self.midi_cc = data1
            self.midi_ch = channel or 0

    def _midi_bindung_aus_dialog(self, art: str, cc: int, kanal: int):
        """MIDI-10: Eingaben des Eigenschaften-Dialogs uebernehmen. Pitchbend
        hat keine Nummer — gewaehlt heisst gebunden, die Kennung ist der Kanal."""
        if (art, int(kanal)) != (self.midi_type, int(self.midi_ch)):
            self._motor.vergessen(sensor=True)  # MIDI-17: anderer Fader
        if art == "pitchbend":
            self.midi_type = "pitchbend"
            self.midi_cc = 0
        else:
            self.midi_type = "cc"
            self.midi_cc = int(cc)
        self.midi_ch = int(kanal)

    # ── Track geometry ────────────────────────────────────────────────────────

    def _track_rect(self) -> QRect:
        m = 20
        bw = tz(12)                        # UI-121 B-09: Touch ×1,3
        return QRect(self.width() // 2 - bw // 2, m, bw, self.height() - m * 2)

    def _handle_y(self) -> int:
        tr = self._track_rect()
        ratio = 1.0 - self._value / 255.0
        return int(tr.y() + ratio * tr.height())

    # ── Mouse ─────────────────────────────────────────────────────────────────

    def mousePressEvent(self, event):
        if self._edit_mode:
            super().mousePressEvent(event)
            return
        if self._run_input_blocked():
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_y = event.position().toPoint().y()
            self._drag_start_val = self._value
            # VCB-50: Engine-Pegel beim Druck merken — kommt waehrend des
            # Haltens einer von aussen, gilt nach dem Loslassen der Bedienerwert.
            self._pegel_bei_druck = self._engine_pegel()
        event.accept()

    def mouseMoveEvent(self, event):
        if self._edit_mode:
            super().mouseMoveEvent(event)
            return
        if self._drag_y is not None:
            dy = self._drag_y - event.position().toPoint().y()
            tr = self._track_rect()
            # VCB-15: _track_rect()-Hoehe = height - 40; bei einem auf <=40 px
            # geschrumpften Fader wird sie 0/negativ -> ZeroDivisionError beim Ziehen.
            th = tr.height()
            if th > 0:
                delta = int(dy / th * 255)
                self.value = self._drag_start_val + delta
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._edit_mode:
            super().mouseReleaseEvent(event)
            return
        war_gehalten = self._drag_y is not None
        self._drag_y = None
        if war_gehalten:
            self._bedienerwert_nach_halten()
        event.accept()

    def _bedienerwert_nach_halten(self) -> None:
        """VCB-50: kam waehrend des Haltens ein Pegel von aussen (der Griff wurde
        dann nicht nachgezogen), gilt nach dem Loslassen der Wert des Bedieners —
        sonst stuende die Engine anders als der Griff und der naechste Takt zoege
        ihn weg. Ohne Aenderung von aussen wird nichts geschrieben (ein blosser
        Klick aendert die Engine nicht)."""
        vorher = getattr(self, "_pegel_bei_druck", None)
        self._pegel_bei_druck = None
        jetzt = self._engine_pegel()
        if jetzt is None or vorher is None or jetzt == vorher:
            return
        if abs(self._effective_value() - jetzt) > self.NACHZIEH_TOLERANZ:
            self._apply()

    def wheelEvent(self, event):
        if self._edit_mode:
            return
        # UI-121 (wie B-07): die Touch-Sperre blockt auch das Mausrad.
        if self._run_input_blocked():
            event.accept()
            return
        steps = event.angleDelta().y() // 120
        self.value = self._value + steps * 5

    # ── Paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.fillRect(self.rect(), self._bg_color)

        tr = self._track_rect()
        # Track background
        p.fillRect(tr, QColor("#333355"))

        # Fill from bottom to handle
        hy = self._handle_y()
        fill = QRect(tr.x(), hy, tr.width(), tr.bottom() - hy)
        grad = QLinearGradient(0, fill.bottom(), 0, fill.top())
        grad.setColorAt(0.0, QColor("#003366"))
        grad.setColorAt(1.0, QColor("#0088ff"))
        p.fillRect(fill, grad)

        # Handle knob — VC3D-02: plastischer Griff (Woelbung + Bevel + Griff-Rille)
        # statt flachem fillRect, konsistent mit dem 3D-Look der VC-Buttons.
        # UI-121 B-09: im Touch-Modus ×1,3 (Maus unveraendert 8 px hoch).
        _gx, _gh = tz(8), tz(8)
        paint_slider_handle(p, QRect(tr.x() - _gx, hy - _gh // 2, tr.width() + 2 * _gx, _gh),
                            QColor("#aaccff"))

        # Soft-Takeover-Hinweis: Fader „armiert" und wartet, bis der physische
        # Fader den VC-Wert (hy) durchfährt. Ziel-Linie + Geist-Position + Pfeil.
        if self._pickup_armed:
            p.setPen(QPen(QColor("#ffb000"), 1, Qt.PenStyle.DashLine))
            p.drawLine(tr.x() - 6, hy, tr.right() + 6, hy)   # Ziel = aktueller VC-Wert
            arrow = ""
            if self._last_cc is not None:
                gy = int(tr.y() + (1.0 - self._last_cc / 255.0) * tr.height())
                p.fillRect(tr.x() - 4, gy - 1, tr.width() + 8, 3, QColor("#ffb000"))
                arrow = "▲" if self._last_cc < self._value else "▼"
            p.setPen(QColor("#ffb000"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            p.drawText(QRect(0, 16, self.width(), 14),
                       Qt.AlignmentFlag.AlignCenter, f"⊘{arrow}")

        # Label at bottom
        p.setPen(self._fg_color)
        p.setFont(QFont("Segoe UI", 8))
        label_rect = QRect(0, self.height() - 18, self.width(), 18)
        p.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, self.caption)

        # Value — zeigt den TATSÄCHLICHEN Ausgabewert (Range/Invert angewandt),
        # damit eine gesetzte Leitplanke direkt ablesbar ist.
        p.setFont(QFont("Segoe UI", 7))
        val_rect = QRect(0, 2, self.width(), 14)
        pct = int(self._effective_value() / 255 * 100)
        p.drawText(val_rect, Qt.AlignmentFlag.AlignCenter, f"{pct}%")

        # Leitplanken-Indikator oben links: ⇅ wenn invertiert / ▯ wenn Teilbereich.
        if self.invert or self.range_min > 0 or self.range_max < 255:
            p.setPen(QColor("#ffcc55"))
            p.setFont(QFont("Segoe UI", 7))
            mark = "⇅" if self.invert else "▯"
            p.drawText(QRect(2, 0, 12, 12), Qt.AlignmentFlag.AlignCenter, mark)

        # ENG-37-B: Zeichen der Modify-Betriebsart unten links — links neben dem
        # Spurende, ueber der Beschriftung (die bleibt frei und zentriert).
        _modify = self._modify_arten()
        self._modify_zeichen_rect = None
        if _modify:
            from src.ui.widgets.modify_zeichen import zeichne_modify_zeichen
            _h = 14
            _my = self.height() - 18 - _h - 1
            _mw = zeichne_modify_zeichen(p, 2, _my, _modify[:1], _h)
            self._modify_zeichen_rect = QRect(2, _my, _mw, _h)

        # MIDI-Bindung-Indikator oben rechts (cyan dot)
        if self.midi_cc >= 0:
            p.fillRect(self.width() - 8, 0, 8, 8, QColor("#00aaff"))

        # UI-129: Sternchen in einer freien oberen Ecke, wenn der gebundene
        # Effekt live bearbeitet ist. Oben links sitzt ggf. das Leitplanken-
        # Zeichen, oben rechts der MIDI-Punkt, mittig der Prozentwert.
        self._live_stern_rect = None
        if self.live_stern_sichtbar():
            from src.ui.widgets.live_stern import (STERN_D, waehle_stern_rect,
                                                   zeichne_live_stern)
            d = STERN_D
            w = self.width()
            wert_b = 26                       # Breite „100%" in 7 pt, grosszuegig
            belegt = [QRect(w // 2 - wert_b // 2, 2, wert_b, 14)]
            if self.invert or self.range_min > 0 or self.range_max < 255:
                belegt.append(QRect(2, 0, 12, 12))
            if self.midi_cc >= 0:
                belegt.append(QRect(w - 8, 0, 8, 8))
            kandidaten = [QRect(2, 2, d, d), QRect(w - 2 - d, 2, d, d),
                          QRect(2, 17, d, d), QRect(w - 2 - d, 17, d, d)]
            self._live_stern_rect = waehle_stern_rect(kandidaten, belegt)
            zeichne_live_stern(p, self._live_stern_rect)
        p.end()

    # ── Properties ───────────────────────────────────────────────────────────

    def _open_properties(self):
        _old_mode = self.mode      # fuer Submaster-Slot-Aufraeumen bei Moduswechsel
        _old_group = self.programmer_group   # VCB-34: alte Gruppe vor Form-Overwrite
        dlg = QDialog(self)
        dlg.setWindowTitle("Fader Einstellungen")
        form = QFormLayout(dlg)
        cap = QLineEdit(self.caption)
        form.addRow("Beschriftung:", cap)
        mode_cb = QComboBox()
        for m, lbl in SLIDER_MODE_LABELS:
            mode_cb.addItem(lbl, m)          # Label sichtbar, Modus-Wert als Data
        for i in range(mode_cb.count()):
            if mode_cb.itemData(i) == self.mode:
                mode_cb.setCurrentIndex(i)
                break
        form.addRow("Modus:", mode_cb)

        # Parameter-Key fuer EFFECT_PARAM — Auswahl aus den Parametern des
        # gebundenen Effekts (list_params: Label + Key) statt blindem Freitext.
        # Editierbar, damit Power-User auch ohne aktiven Effekt einen Key tippen
        # koennen; der gespeicherte Key bleibt immer erhalten.
        param_key_combo = QComboBox()
        param_key_combo.setEditable(True)
        _pk_keys: list[str] = []
        try:
            from src.core.engine import effect_live
            _fid = self.function_id if self.function_id is not None else (self.function_ids[0] if self.function_ids else None)
            for _spec in effect_live.list_params(_fid):
                _key = getattr(_spec, "key", None)
                if not _key:
                    continue
                _lbl = getattr(_spec, "label", _key)
                param_key_combo.addItem(f"{_lbl}  ({_key})", _key)
                _pk_keys.append(_key)
        except Exception:
            pass
        if self.param_key and self.param_key not in _pk_keys:
            param_key_combo.addItem(self.param_key, self.param_key)
            _pk_keys.append(self.param_key)
        # aktuellen Key vorwaehlen (per Data; sonst als Freitext setzen)
        _pk_idx = next((i for i in range(param_key_combo.count())
                        if param_key_combo.itemData(i) == self.param_key), -1)
        if _pk_idx >= 0:
            param_key_combo.setCurrentIndex(_pk_idx)
        else:
            param_key_combo.setCurrentText(self.param_key)
        param_key_combo.setToolTip("Effekt-Parameter (nur Modus Effekt-Parameter). "
                                   "Liste = Parameter des gebundenen Effekts; eigener Key tippbar.")
        form.addRow("Parameter (Effekt-Parameter):", param_key_combo)

        # ── Aufklappbare „Steuert"-Liste (ersetzt die fruehere Gekoppelte-Effekte-
        # Tabelle): listet die gesteuerten Effekte/Funktionen nach NAMEN, je Zeile
        # mit Parameter-Combo, auswaehl-/loeschbar + „+"-Hinzufuegen. Bei den
        # EFFECT-Modi ist sie maßgeblich fuer die ID-Liste UND die je-Effekt-Parameter.
        from .target_list_editor import TargetListEditor
        target_editor = TargetListEditor(with_params=True, title="Steuert")
        target_editor.set_targets(self._all_target_fids(), dict(self.param_keys_per_id))
        target_editor.setToolTip("Effekte/Funktionen, die dieser Fader steuert — je Zeile "
                                 "den Parameter wählen, mit ✕ entfernen, „+“ hinzufügen. "
                                 "Bei Effekt-Modi maßgeblich (überschreibt das Slot-Feld).")
        form.addRow("Steuert:", target_editor)

        # FDR-01 / To-Do #4: Reichweite im Programmer-Modus.
        scope_cb = QComboBox()
        scope_cb.addItem("Alle Geräte", "all")
        scope_cb.addItem("Nur Auswahl", "selected")
        scope_cb.addItem("Feste Gruppe", "group")
        _scope_idx = {"selected": 1, "group": 2}.get(self.programmer_scope, 0)
        scope_cb.setCurrentIndex(_scope_idx)
        scope_cb.setToolTip("Modus Programmer/Submaster: auf welche Fixtures der Fader "
                            "wirkt (alle gepatchten, die aktuelle Auswahl, oder eine fest "
                            "gewählte Gruppe — unabhängig von der Live-Auswahl). Beim "
                            "Submaster = 'Alle Geräte' ist der bisherige globale Submaster.\n\n"
                            "Mehrkopf-Geräte: sind KÖPFE gemeint statt ganzer Geräte — "
                            "einzelne Köpfe ausgewählt bzw. eine Gruppe mit Kopf-Zellen "
                            "(Gruppen-Editor → „Köpfe einzeln → Raster“) — dimmt der "
                            "Submaster genau diese Köpfe. Nur Kanäle, die es je Kopf gibt "
                            "(eigener Dimmer bzw. eigene Farbe); ein von allen Köpfen "
                            "GETEILTER Master-Dimmer bleibt unangetastet.")
        form.addRow("Reichweite (Programmer/Submaster):", scope_cb)

        # Feste Gruppe (nur scope == "group"): Auswahl aus den vorhandenen Gruppen.
        group_cb = QComboBox()
        group_cb.setEditable(True)
        group_cb.addItem("")
        try:
            from sqlalchemy import select
            from src.core.database.models import FixtureGroup
            from src.core.app_state import get_state as _gs
            with _gs()._session() as _s:
                for _g in _s.execute(select(FixtureGroup.name)).scalars().all():
                    group_cb.addItem(_g)
        except Exception:
            pass
        group_cb.setCurrentText(self.programmer_group or "")
        group_cb.setToolTip("Fixture-Gruppe für Reichweite = 'Feste Gruppe' "
                            "(Programmer/Submaster) bzw. für 'GroupDimmer'/'FeatureDimmer'.")
        form.addRow("Feste Gruppe:", group_cb)

        # UXT-01: Ziel-Attribut für den PROGRAMMER-Modus. Ohne dieses Feld war der
        # Modus faktisch auf "intensity" festgenagelt (ein Fader auf z. B.
        # gobo_rotation war per GUI unbaubar → der LAS-Speed-Fader blieb
        # unerreichbar). Editierbare Combo, befüllt aus den bekannten Attributen
        # (attr_groups.ATTR_LABELS, Label + roher Key); Freitext für Power-User.
        prog_attr_combo = QComboBox()
        prog_attr_combo.setEditable(True)
        _pa_keys: list[str] = []
        try:
            from src.core.attr_groups import ATTR_LABELS
            for _a in sorted(ATTR_LABELS):
                prog_attr_combo.addItem(f"{ATTR_LABELS[_a]}  ({_a})", _a)
                _pa_keys.append(_a)
        except Exception:
            pass
        _cur_attr = self.programmer_attr or "intensity"
        if _cur_attr not in _pa_keys:
            prog_attr_combo.addItem(_cur_attr, _cur_attr)
            _pa_keys.append(_cur_attr)
        _pa_idx = next((i for i in range(prog_attr_combo.count())
                        if prog_attr_combo.itemData(i) == _cur_attr), -1)
        if _pa_idx >= 0:
            prog_attr_combo.setCurrentIndex(_pa_idx)
        else:
            prog_attr_combo.setCurrentText(_cur_attr)
        prog_attr_combo.setToolTip("Welches Programmer-Attribut dieser Fader setzt "
                                   "(Modus Programmer-Attribut). Liste = bekannte "
                                   "Attribute; eigener Name tippbar. Beispiel "
                                   "Laser-Tempo: gobo_rotation mit Wert 192–223.")
        form.addRow("Attribut (Programmer):", prog_attr_combo)

        # LAS-Speed: Wert-Teilband für den PROGRAMMER-Modus (0..100% → [min,max]).
        prog_min_spin = QSpinBox()
        prog_min_spin.setRange(0, 255)
        prog_min_spin.setValue(int(self.programmer_min))
        prog_min_spin.setToolTip("Kanalwert bei Fader 0 %. Für Laser-Speed = "
                                 "Anfang des Dynamik-Bereichs (z. B. 192).")
        form.addRow("Wert bei 0 % (Programmer):", prog_min_spin)
        prog_max_spin = QSpinBox()
        prog_max_spin.setRange(0, 255)
        prog_max_spin.setValue(int(self.programmer_max))
        prog_max_spin.setToolTip("Kanalwert bei Fader 100 %. Für Laser-Speed = "
                                 "Ende des Dynamik-Bereichs (z. B. 223).")
        form.addRow("Wert bei 100 % (Programmer):", prog_max_spin)

        # F-26b: Feature-Auswahl fuer den FEATURE_DIMMER-Modus — aus den Capabilities
        # der gewaehlten Gruppe (vorhandene classify_attr-Feature-Gruppen) befuellt,
        # Fallback Standardliste. Nicht-editierbare ComboBox -> keine Tippfehler.
        feature_attr_cb = QComboBox()
        for _fg in self._available_feature_groups(self.programmer_group):
            feature_attr_cb.addItem(_fg, _fg)
        _fa_idx = feature_attr_cb.findData(self.feature_attr or "Intensity")
        if _fa_idx >= 0:
            feature_attr_cb.setCurrentIndex(_fa_idx)
        feature_attr_cb.setToolTip("Welche Feature-Gruppe der Feature-Dimmer skaliert "
                                   "(Intensity = Helligkeit) — aus den Faehigkeiten der Gruppe.")
        form.addRow("Feature (Feature-Dimmer):", feature_attr_cb)

        # Live-Edit-Slot: bei EFFECT-Modi ohne feste Funktions-ID den Effekt aus
        # diesem Slot bearbeiten (von einem Effekt-Pad gesetzt).
        edit_slot_edit = QLineEdit(self.edit_slot)
        edit_slot_edit.setToolTip("Live-Edit-Slot (Freitext, z. B. MH/MX). EFFECT-Modi ohne "
                                  "feste ID bearbeiten den Effekt aus diesem Slot statt den "
                                  "global aktiven.")
        form.addRow("Live-Edit-Slot (EFFECT):", edit_slot_edit)

        # Tempo-Sync Phase 5: Ziel-Bus (nur Modus Tempo-Bus). "" = aktiver/Default-Bus.
        bus_cb = QComboBox()
        for _bid, _blbl in (("", "(aktiver/Default-Bus)"), ("A", "Bus A"),
                            ("B", "Bus B"), ("C", "Bus C"), ("D", "Bus D")):
            bus_cb.addItem(_blbl, _bid)
        for i in range(bus_cb.count()):
            if bus_cb.itemData(i) == self.tempo_bus_id:
                bus_cb.setCurrentIndex(i)
                break
        bus_cb.setToolTip("Welcher Tempo-Bus vom Fader gesetzt wird (Modus Tempo-Bus).")
        form.addRow("Tempo-Bus:", bus_cb)

        autostart_cb = QCheckBox("bei 0 wirklich stoppen (sonst nur runterregeln)")
        autostart_cb.setChecked(self.effect_autostart)
        autostart_cb.setToolTip(
            "Nur EFFECT-Modi (Intensity/Speed/Param):\n"
            "An  = Fader steuert An/Aus — Wert > 0 startet den Ziel-Effekt,\n"
            "      Wert 0 stoppt ihn wirklich.\n"
            "Aus = Fader regelt nur; den Effekt separat per Taste starten.")
        form.addRow("Effekt An/Aus (EFFECT-Modi):", autostart_cb)

        # ── Wert-Leitplanken (gelten für ALLE Modi) ──
        invert_cb = QCheckBox("Fader invertieren (oben = klein)")
        invert_cb.setChecked(self.invert)
        invert_cb.setToolTip("Dreht die Wirkrichtung um: ganz oben = range_min, "
                             "ganz unten = range_max.")
        form.addRow("Invertieren:", invert_cb)
        rmin = QSpinBox()
        rmin.setRange(0, 255)
        rmin.setValue(self.range_min)
        rmin.setToolTip("Unterer Ausgabewert (Leitplanke), 0–255. Der Fader regelt "
                        "nie darunter — z. B. ein Dimmer der nie ganz aus geht.")
        form.addRow("Wert min:", rmin)
        rmax = QSpinBox()
        rmax.setRange(0, 255)
        rmax.setValue(self.range_max)
        rmax.setToolTip("Oberer Ausgabewert (Leitplanke), 0–255. Der Fader regelt "
                        "nie darüber — z. B. ein Speed-Fader der bei 70% deckelt.")
        form.addRow("Wert max:", rmax)

        univ = QLineEdit(str(self.dmx_universe))
        form.addRow("DMX-Universe (Level-Modus):", univ)
        ch = QLineEdit(str(self.dmx_channel))
        form.addRow("DMX-Kanal (Level-Modus):", ch)
        if self.function_ids:
            slot_text = ", ".join(str(i) for i in self.function_ids)
        elif self.function_id is not None:
            slot_text = str(self.function_id)
        else:
            slot_text = ""
        slot = QLineEdit(slot_text)
        # Roh-Slot/ID-Feld -> unter „Erweitert" (David: Effekte per Name via „Steuert"
        # waehlen, nicht per Slot-Zahl). Bei Playback/Submaster ist es der einzige
        # Eingang und wird automatisch aufgeklappt (siehe _update_slider_fields).
        from src.ui.widgets.collapsible_section import CollapsibleSection
        from PySide6.QtWidgets import QWidget as _QWidget, QVBoxLayout as _QVBoxLayout
        _adv_inner = _QWidget()
        _adv_lay = _QVBoxLayout(_adv_inner)
        _adv_lay.setContentsMargins(0, 0, 0, 0)
        _adv_lay.addWidget(QLabel("Slot/Funktions-ID (Playback/Effekt):"))
        _adv_lay.addWidget(slot)
        _adv_lay.addWidget(QLabel("↳ Effekt-Modi: leer = aktiver Effekt · mehrere IDs mit Komma = Gruppe"))
        adv_section = CollapsibleSection("Erweitert (Slot / Roh-ID)", _adv_inner,
                                         collapsed=True, prefs_key="vc_slider_advanced")
        form.addRow(adv_section)

        # DQ-2: dediziertes Playback-Slot-Feld (eigener Eingang statt function_id-
        # Zweckentfremdung). Nur im PLAYBACK-Modus sichtbar (siehe Sichtbarkeit unten).
        playback_slot_spin = QSpinBox()
        playback_slot_spin.setRange(-1, 999)
        playback_slot_spin.setValue(self.playback_slot if self.playback_slot is not None else -1)
        playback_slot_spin.setSpecialValueText("nicht gesetzt")
        playback_slot_spin.setToolTip("Executor-Slot-Index (0-basiert) fuer den Playback-Modus.")
        form.addRow("Playback Executor-Slot:", playback_slot_spin)

        # ── Kontextabhängige Feld-Sichtbarkeit ──
        # Zeigt je Modus nur die passenden Felder; Beschriftung/Modus + Leitplanken
        # (Invert/Min/Max) bleiben immer sichtbar.
        _EFFECT_MODES = (SliderMode.EFFECT_INTENSITY, SliderMode.EFFECT_SPEED,
                         SliderMode.EFFECT_PARAM)

        # ENG-39: gelbe Hinweiszeile gleich unter „Steuert“, wenn eine andere
        # Taste / ein anderer Fader an denselben Geraeten denselben Baustein
        # steuert. Reine Auskunft; liest Modus, Ziele und den Haken „bei 0
        # wirklich stoppen“ aus den FELDERN (noch nichts uebernommen).
        from src.ui.widgets.ueberschneidung_hinweis import UeberschneidungsHinweis

        def _hinweis_ziele():
            if (mode_cb.currentData() or self.mode) not in _EFFECT_MODES:
                return []
            return target_editor.ids()

        ueberschn_hinweis = UeberschneidungsHinweis(
            self, _hinweis_ziele, subjekt="Fader",
            haelt_selbst=lambda: not autostart_cb.isChecked())
        form.insertRow(form.getWidgetPosition(target_editor)[0] + 1,
                       ueberschn_hinweis)
        ueberschn_hinweis.sichtbar_setzen = (
            lambda an: form.setRowVisible(ueberschn_hinweis, bool(an)))
        ueberschn_hinweis.neu_berechnen()
        target_editor.changed.connect(ueberschn_hinweis.veraltet)
        mode_cb.currentIndexChanged.connect(ueberschn_hinweis.veraltet)
        autostart_cb.toggled.connect(ueberschn_hinweis.veraltet)

        def _update_slider_fields():
            m = mode_cb.currentData() or self.mode
            eff = m in _EFFECT_MODES
            vis = {
                param_key_combo: m == SliderMode.EFFECT_PARAM,
                scope_cb:        m in (SliderMode.PROGRAMMER, SliderMode.SUBMASTER),
                prog_attr_combo: m == SliderMode.PROGRAMMER,
                prog_min_spin:   m == SliderMode.PROGRAMMER,
                prog_max_spin:   m == SliderMode.PROGRAMMER,
                group_cb:        m in (SliderMode.PROGRAMMER, SliderMode.GROUP_DIMMER,
                                       SliderMode.SUBMASTER, SliderMode.FEATURE_DIMMER),
                feature_attr_cb: m == SliderMode.FEATURE_DIMMER,
                edit_slot_edit:  eff,
                autostart_cb:    eff,
                univ:            m == SliderMode.LEVEL,
                ch:              m == SliderMode.LEVEL,
                adv_section:        eff,
                playback_slot_spin: m == SliderMode.PLAYBACK,
                bus_cb:             m == SliderMode.TEMPO_BUS,
                target_editor:      eff,
            }
            for widget, show in vis.items():
                form.setRowVisible(widget, bool(show))

        mode_cb.currentIndexChanged.connect(lambda _i: _update_slider_fields())
        _update_slider_fields()

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        form.addRow(QLabel("── MIDI-Bindung ──"))

        # MIDI-10: CC (APC & Co.) oder Pitchbend (Mackie Control, X-Touch).
        midi_type_combo = QComboBox()
        midi_type_combo.addItem("CC", "cc")
        midi_type_combo.addItem("Pitchbend (Motorfader, 14 Bit)", "pitchbend")
        midi_type_combo.setCurrentIndex(1 if self.midi_type == "pitchbend" else 0)
        midi_type_combo.setToolTip(
            "CC: Fader mit Controller-Nummer. Pitchbend: Mackie-Control-/X-Touch-"
            "Fader — je Fader ein MIDI-Kanal, keine Nummer. Bei Pitchbend den "
            "Kanal wählen: mit „Alle“ bewegt jeder Fader des Pults diesen Regler.")
        form.addRow("Art:", midi_type_combo)

        midi_cc_spin = QSpinBox()
        midi_cc_spin.setRange(-1, 127)
        # Bei Pitchbend ist midi_cc nur der Merker „gebunden“ — beim Wechsel
        # auf CC soll daraus nicht still CC 0 werden.
        midi_cc_spin.setValue(-1 if self.midi_type == "pitchbend" else self.midi_cc)
        midi_cc_spin.setSpecialValueText("keine")
        form.addRow("CC-Nummer (-1=keine):", midi_cc_spin)

        def _midi_art_gewechselt(_index=0):
            midi_cc_spin.setEnabled(midi_type_combo.currentData() != "pitchbend")
        midi_type_combo.currentIndexChanged.connect(_midi_art_gewechselt)
        _midi_art_gewechselt()

        midi_ch_spin = QSpinBox()
        midi_ch_spin.setRange(0, 16)
        midi_ch_spin.setValue(self.midi_ch)
        midi_ch_spin.setSpecialValueText("Alle")
        form.addRow("MIDI-Kanal (0=alle):", midi_ch_spin)

        # MIDI-17: Motor des Pult-Faders nachfuehren.
        motor_cb = QCheckBox("Motorfader nachführen")
        motor_cb.setChecked(bool(self.midi_motor))
        motor_cb.setToolTip(
            "Der Motor des Pult-Faders fährt mit, wenn sich der Wert in LightOS "
            "ändert (Maus, Seitenwechsel, Grand Master von woanders). Nur bei "
            "Art „Pitchbend“ mit festem Kanal. Solange du den Fader bewegst oder "
            "berührst, wartet der Motor.")
        form.addRow("", motor_cb)

        def _motor_erlaubt(_x=0):
            motor_cb.setEnabled(midi_type_combo.currentData() == "pitchbend"
                                and midi_ch_spin.value() != 0)
        midi_type_combo.currentIndexChanged.connect(_motor_erlaubt)
        midi_ch_spin.valueChanged.connect(_motor_erlaubt)
        _motor_erlaubt()

        angenommen = dlg.exec() == QDialog.DialogCode.Accepted
        # ENG-39: der Dialog bleibt als Kind des Faders bestehen — seine
        # Hinweiszeile soll danach nicht bei jeder Aenderung weiterrechnen.
        ueberschn_hinweis.stilllegen()
        if angenommen:
            self.caption = cap.text() or self.caption
            self.mode = mode_cb.currentData() or self.mode
            try:
                self.dmx_universe = int(univ.text())
            except ValueError:
                pass
            try:
                self.dmx_channel = int(ch.text())
            except ValueError:
                pass
            ids = []
            for part in slot.text().replace(";", ",").split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    ids.append(int(part))
                except ValueError:
                    pass
            # Bei EFFECT-Modi ist die „Steuert"-Liste maßgeblich (IDs + je-Effekt-
            # Parameter); sonst zaehlt das Slot-Feld (Playback-Slot etc.).
            # WICHTIG: param_keys_per_id nur bei BEFUELLTEM Editor ersetzen — sonst
            # (Editor leer / Funktionen nicht geladen) die vorhandenen Parameter
            # behalten und nur auf die noch gueltigen IDs beschraenken (kein Wipen).
            if self.mode in _EFFECT_MODES:
                _eids = target_editor.ids()
                if _eids:
                    ids = _eids
                    self.param_keys_per_id = target_editor.param_keys()
                else:
                    _keep = set(ids)
                    self.param_keys_per_id = {k: v for k, v in self.param_keys_per_id.items()
                                              if k in _keep}
            self.function_ids = ids
            self.function_id = ids[0] if ids else None
            # DQ-2: Playback-Executor-Slot aus dem dedizierten Feld (>=0), sonst None.
            _ps = playback_slot_spin.value()
            self.playback_slot = _ps if _ps >= 0 else None
            _pk_text = param_key_combo.currentText().strip()
            _pk_hit = param_key_combo.findText(_pk_text)
            if _pk_hit >= 0 and param_key_combo.itemData(_pk_hit):
                self.param_key = param_key_combo.itemData(_pk_hit)
            else:
                self.param_key = _pk_text or self.param_key
            self.edit_slot = edit_slot_edit.text().strip()
            self.tempo_bus_id = bus_cb.currentData() or ""
            self.programmer_scope = scope_cb.currentData() or "all"
            self.programmer_group = group_cb.currentText().strip()
            # UXT-01: Ziel-Attribut zurücklesen — Auswahl liefert den rohen Key
            # per itemData, Freitext bleibt wie getippt (leer → alten Wert halten).
            _pa_text = prog_attr_combo.currentText().strip()
            _pa_hit = prog_attr_combo.findText(_pa_text)
            _pa_alt = self.programmer_attr
            if _pa_hit >= 0 and prog_attr_combo.itemData(_pa_hit):
                self.programmer_attr = prog_attr_combo.itemData(_pa_hit)
            else:
                self.programmer_attr = _pa_text or self.programmer_attr
            if self.programmer_attr != _pa_alt:
                self.programmer_attr_zusatz = []     # LAS-47
                self.programmer_nur_kopf0 = False    # CDX-75
            self.programmer_min = prog_min_spin.value()
            self.programmer_max = prog_max_spin.value()
            self.feature_attr = feature_attr_cb.currentData() or "Intensity"   # F-26b
            self.effect_autostart = autostart_cb.isChecked()
            self.invert = invert_cb.isChecked()
            self.range_min = rmin.value()
            self.range_max = rmax.value()
            self._midi_bindung_aus_dialog(
                midi_type_combo.currentData() or "cc",
                midi_cc_spin.value(), midi_ch_spin.value())
            self.midi_motor = bool(motor_cb.isChecked() and motor_cb.isEnabled())
            self.update()
            self._post_dialog_mode_sync(_old_mode, _old_group)
            # MIDI-17: erst NACH dem Modus-Sync (GM spiegelt dort den Live-Wert).
            self._motor_folgen(erzwingen=True)
            # ENG-41: offene Hinweiszeilen ANDERER Bedienelemente ziehen nach.
            from src.ui.widgets.ueberschneidung_hinweis import belegung_geaendert
            belegung_geaendert()

    def _reset_group_dimmer(self, group_name: str):
        """Setzt die Fixture-Dimmer einer (alten) Gruppe auf 1.0 zurueck — sonst
        bleibt sie als Geist gedimmt, weil set_group_dimmer pro-fid in
        state.fixture_dimmers schreibt (VCB-19/VCB-34). Tolerant bei fehlender
        Gruppe/State."""
        if not group_name:
            return
        try:
            from src.core.app_state import get_state
            _st = get_state()
            _st.set_group_dimmer(self._group_fids(_st, group_name), 1.0)
        except Exception:
            pass

    def _post_dialog_mode_sync(self, _old_mode, _old_group):
        """Nach dem Properties-Dialog die Submaster-/Gruppen-Dimmer-Slots sofort
        synchronisieren (nicht erst beim naechsten Ziehen). Ausgelagert aus
        _open_properties, damit der Retarget-Pfad (VCB-34) ohne modalen Dialog
        testbar ist.

        - neuer/geaenderter Submaster -> Slot mit aktueller Reichweite setzen;
          weg vom Submaster -> alten Slot raeumen (sonst Geister-Dimmer).
        - GROUP_DIMMER: bei Retarget A->B (beide GROUP_DIMMER, Gruppe gewechselt)
          die alte Gruppe A zuerst zuruecksetzen (VCB-34), dann B anwenden;
          weg vom GROUP_DIMMER -> die (alte) Gruppe zuruecksetzen (VCB-19).
        """
        # ZWEI unabhaengige Phasen statt einer elif-Kette: "alten Modus aufraeumen"
        # und "neuen Modus sofort anwenden" schliessen sich NICHT aus. Die fruehere
        # elif-Kette liess z. B. bei GROUP_DIMMER->SUBMASTER die alte Gruppe als
        # Geister-Dimmer stehen (Zweig 1 beendete die Kette) und wandte bei
        # SUBMASTER->GROUP_DIMMER den neuen Modus nicht sofort an (Zweig 2 endete).
        #
        # Phase 1: Alt-Modus aufraeumen (nur wenn verlassen bzw. Gruppe gewechselt).
        if _old_mode == SliderMode.SUBMASTER and self.mode != SliderMode.SUBMASTER:
            _clear_submaster_slot(id(self))
        if _old_mode == SliderMode.GROUP_DIMMER and (
                self.mode != SliderMode.GROUP_DIMMER
                or (_old_group and _old_group != self.programmer_group)):
            self._reset_group_dimmer(_old_group)         # VCB-19 / VCB-34
        if (_old_mode == SliderMode.FEATURE_DIMMER
                and self.mode != SliderMode.FEATURE_DIMMER):
            _clear_feature_dimmer_slot(id(self))         # F-26b: weg -> Slot raeumen
        if (_old_mode == SliderMode.GRANDMASTER
                and self.mode != SliderMode.GRANDMASTER):
            self._teardown_grandmaster_sync()            # GDS-1: Push-Sync loesen
        # Phase 2: Neu-Modus sofort anwenden (nicht erst beim naechsten Ziehen).
        if self.mode in (SliderMode.SUBMASTER, SliderMode.GROUP_DIMMER,
                         SliderMode.FEATURE_DIMMER):
            self._apply()
        if self.mode == SliderMode.GRANDMASTER:          # GDS-1: aus live GM spiegeln
            self._ensure_grandmaster_sync()

    # ── Serialization ─────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["mode"] = self.mode
        d["function_id"] = self.function_id
        d["function_ids"] = list(self.function_ids)
        d["playback_slot"] = self.playback_slot      # DQ-2
        d["dmx_channel"] = self.dmx_channel
        d["dmx_universe"] = self.dmx_universe
        d["programmer_attr"] = self.programmer_attr
        if self.programmer_attr_zusatz:
            # LAS-47: nur wenn belegt (Datei sonst unveraendert).
            d["programmer_attr_zusatz"] = list(self.programmer_attr_zusatz)
        if self.programmer_nur_kopf0:
            # CDX-75: nur wenn gesetzt (Datei sonst unveraendert).
            d["programmer_attr_nur_kopf0"] = True
        d["programmer_scope"] = self.programmer_scope
        d["programmer_min"] = self.programmer_min
        d["programmer_max"] = self.programmer_max
        d["programmer_group"] = self.programmer_group
        d["feature_attr"] = self.feature_attr      # F-26b

        d["param_key"] = self.param_key
        d["param_keys_per_id"] = {str(k): v for k, v in self.param_keys_per_id.items()}
        d["edit_slot"] = self.edit_slot
        d["tempo_bus_id"] = self.tempo_bus_id
        d["effect_autostart"] = self.effect_autostart
        d["invert"] = self.invert
        d["range_min"] = self.range_min
        d["range_max"] = self.range_max
        d["value"] = self._value
        d["midi_cc"] = self.midi_cc
        d["midi_ch"] = self.midi_ch
        if self.midi_type != "cc":
            # MIDI-10: nur schreiben, wenn es kein CC ist — ein CC-Fader bleibt
            # in der Datei Zeichen fuer Zeichen wie bisher.
            d["midi_type"] = self.midi_type
        if self.midi_motor:
            d["midi_motor"] = True      # MIDI-17: nur wenn an
        return d

    def apply_dict(self, d: dict):
        super().apply_dict(d)
        # VCI-05: unbekannten Modus nicht still schlucken (sonst wirkungsloses Widget),
        # sondern melden und auf LEVEL zurueckfallen.
        _mode = d.get("mode", SliderMode.LEVEL)
        if _mode not in _VALID_SLIDER_MODES:
            print(f"[VCSlider] WARN: unbekannter Modus {_mode!r} -> LEVEL")
            _mode = SliderMode.LEVEL
        self.mode = _mode
        self.function_id = d.get("function_id")
        self.function_ids = [int(i) for i in d.get("function_ids", []) if str(i).strip().lstrip("-").isdigit()]
        # DQ-2: dediziertes playback_slot-Feld. Alt-Shows speicherten den Executor-
        # Slot im PLAYBACK-Modus in function_id -> migrieren, wenn playback_slot FEHLT.
        # A3D-39: auf Abwesenheit des Keys pruefen, NICHT auf None. to_dict schreibt
        # playback_slot IMMER mit; ein bewusst geloester Slot einer NEUEN Show ist ein
        # explizites null. `d.get() is None` konnte beides nicht unterscheiden und
        # migrierte den geloesten Slot faelschlich aus der (stale) function_id zurueck.
        if "playback_slot" not in d and self.mode == SliderMode.PLAYBACK:
            _ps = d.get("function_id")          # Legacy-Migration (Alt-Show ohne Key)
        else:
            _ps = d.get("playback_slot")        # explizites null bleibt None (kein Rueckfall)
        try:
            self.playback_slot = int(_ps) if _ps is not None else None
        except (TypeError, ValueError):
            self.playback_slot = None
        self.dmx_channel = d.get("dmx_channel", 1)
        self.dmx_universe = d.get("dmx_universe", 1)
        self.programmer_attr = d.get("programmer_attr", "intensity")
        _pz = d.get("programmer_attr_zusatz")
        self.programmer_attr_zusatz = (
            [str(a) for a in _pz if isinstance(a, str) and a]
            if isinstance(_pz, list) else [])
        self.programmer_nur_kopf0 = d.get("programmer_attr_nur_kopf0") is True
        self.programmer_scope = d.get("programmer_scope", "all")
        self.programmer_min = int(d.get("programmer_min", 0))
        self.programmer_max = int(d.get("programmer_max", 255))
        self.programmer_group = d.get("programmer_group", "")
        self.feature_attr = d.get("feature_attr", "Intensity") or "Intensity"   # F-26b
        self.param_key = d.get("param_key", "speed")
        self.param_keys_per_id = {}
        for k, v in (d.get("param_keys_per_id") or {}).items():
            try:
                self.param_keys_per_id[int(k)] = str(v)
            except (TypeError, ValueError):
                pass
        self.edit_slot = d.get("edit_slot", "")
        self.tempo_bus_id = d.get("tempo_bus_id", "") or ""
        self.effect_autostart = bool(d.get("effect_autostart", False))
        self.invert = bool(d.get("invert", False))
        # VCB-27: JSON-null (Key vorhanden, Wert null) -> d.get(default) liefert None
        # -> int(None) crasht. range_min: 0 ist zugleich der Default, `or 0` harmlos.
        self.range_min = int(d.get("range_min") or 0)
        # VCB-33: range_max=0 ist eine GUELTIGE Konfiguration (Fader kappt/mutet die
        # Ausgabe; _effective_value erlaubt min==max). `or 255` wuerde die bewusste 0
        # als „fehlt" behandeln und auf 255 hochsetzen -> Ausgabe nach Reload statt
        # stummem Fader. Nur echtes None/Fehlen faellt auf 255 zurueck.
        _rm = d.get("range_max")
        self.range_max = int(_rm if _rm is not None else 255)
        # VCB-23: Direktzuweisung umging den @value.setter-Clamp -> Ratio>1.0/undef.
        # DMX bei Out-of-Range. Hier klemmen (0..255, int).
        self._value = max(0, min(255, int(d.get("value", 0) or 0)))
        self.midi_cc = d.get("midi_cc", -1)
        self.midi_ch = d.get("midi_ch", 0)
        _mt = d.get("midi_type", "cc")
        self.midi_type = "pitchbend" if _mt == "pitchbend" else "cc"   # MIDI-10
        self.midi_motor = bool(d.get("midi_motor", False))              # MIDI-17
        self._motor.vergessen()
        # VCB-32: Die Direktzuweisung an self._value (oben) umgeht den @value.setter,
        # der _apply() ruft. Modi mit persistentem App-State (GROUP_DIMMER schreibt
        # fixture_dimmers, SUBMASTER einen Output-Slot) muessen ihren geladenen Wert
        # beim Show-Laden aktiv setzen — sonst kommt die Show zu hell hoch, bis der
        # Nutzer den Fader bewegt (fixture_dimmers wird bei load/reset geleert, VCB-05).
        if self.mode in (SliderMode.GROUP_DIMMER, SliderMode.SUBMASTER,
                         SliderMode.FEATURE_DIMMER):
            try:
                self._apply()
            except Exception:
                pass
        elif self.mode == SliderMode.GRANDMASTER:
            # GDS-1: NICHT den gespeicherten (oft 0-)Wert pushen — das wuerde die Show
            # beim Laden schwarz ziehen. Stattdessen den Fader aus dem live
            # grand_master spiegeln und Aenderungen abonnieren.
            self._ensure_grandmaster_sync()
        # MIDI-17: der Motor faehrt auf den geladenen (bzw. live gespiegelten)
        # Wert — sonst springt die erste Beruehrung auf die alte Pult-Stellung.
        self._motor_folgen(erzwingen=True)
