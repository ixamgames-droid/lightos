"""VCButton — Virtual Console Button Widget."""
from __future__ import annotations
import os
import json
import weakref
from src.core.paths import app_data_dir
from enum import Enum
from PySide6.QtWidgets import (QDialog, QFormLayout, QLineEdit, QComboBox,
                                QDialogButtonBox, QSizePolicy, QSpinBox, QLabel,
                                QCheckBox)
from PySide6.QtCore import Qt, QRect, QRectF
from PySide6.QtGui import (QPainter, QColor, QFont, QPen, QPainterPath,
                           QPixmap, QMovie, QImageReader, QLinearGradient, QBrush,
                           QFontMetricsF)
from .vc_widget import VCWidget
from .vc_style import paint_button_surface, RADIUS as VC_RADIUS
from src.core.show import vc_assets   # VC-IMG: Button-Hintergrundbild/GIF-Assets
from src.ui.abbau import abbau_still

_SNAPSHOTS_FILE = os.path.join(app_data_dir(), "snapshots.json")


# ── Flash-/Toggle-Ruhewert-Register (BUG-MIDI-STROBE) ────────────────────────
# Mehrere VC-Tasten koennen DIESELBEN (fid, attribut) in den Programmer schreiben
# und beim Loslassen wieder zuruecknehmen wollen. Ohne gemeinsames Register
# erfasst jede Taste den Ruhewert fuer sich — und wer als ZWEITER drueckt, sieht
# als "vorher" nicht mehr den Ruhezustand, sondern den bereits gesetzten Wert des
# ersten Tasters. Sein Loslassen SCHREIBT diesen Wert dann zurueck, statt zu
# raeumen: der Strobe haengt, und nur „Programmer leeren" loest ihn.
# (Davids Meldung 2026-08-01: zwei Strobe-Taster schnell/gleichzeitig gedrueckt.)
#
# Das Register haelt pro Schluessel EINEN Ruhewert — den des ERSTEN Halters — und
# einen Stapel der aktuellen Halter in Druckreihenfolge. Erst wenn der letzte
# loslaesst, wird der Ruhewert wiederhergestellt; laesst ein mittlerer los, gilt
# wieder der Wert des obersten verbliebenen Halters.
#
# Bewusst MODUL-Funktionen und kein neues Pflichtfeld auf ``self``: Bestandstests
# fahren VCButton-Methoden auf ``SimpleNamespace``-Stubs, wo ein neues Attribut
# still im ``except`` des Aufrufers verschwaende
# (Second Brain: reference_lightos_trap_stub_state_attributes).
#
# OHNE Lock, und das ist geprueft, nicht angenommen: MIDI kommt im Fremd-Thread an,
# wird aber ueber ein Cross-Thread-Signal (`VCCanvas._midi_received` ->
# QueuedConnection, `vc_canvas.py`) in den UI-Thread gereicht. Alle Zugriffe hier
# laufen damit im UI-Thread. Sollte je ein Pfad direkt aus dem MIDI-Thread hierher
# zeigen, braucht dieses Register einen Lock — die Lese-Aendere-Schreib-Folgen
# unten sind nicht atomar.
_snap_baseline: dict[tuple[int, str], int | None] = {}
_snap_stack: dict[tuple[int, str], list[tuple[weakref.ref, int]]] = {}
# Verwaiste Ruhewerte: ein Halter verschwindet, OHNE seinen Wert zurueckzunehmen
# (Snap neu zugewiesen, Show neu geladen, Widget zerstoert). Sein Flash-Wert steht
# dann im Programmer und niemand raeumt ihn je weg — genau die Klasse, die David
# nur mit „Programmer leeren" losbekommt. Der Ruhewert darf hier NICHT mit
# verfallen, sonst erbt der naechste Taster den verwaisten Wert als „vorher" und
# schreibt ihn beim Loslassen fest. Gemerkt wird deshalb Ruhewert UND der zuletzt
# geschriebene Wert; geerbt wird nur, solange genau dieser Wert unveraendert im
# Programmer steht (s. ``_snap_adopt``).
_snap_orphan: dict[tuple[int, str], tuple[int | None, int]] = {}


def _snap_forsake(key, stack) -> None:
    """Gibt ``key`` auf, ohne zu schreiben — der oberste Wert bleibt verwaist stehen."""
    if stack:
        _snap_orphan[key] = (_snap_baseline.get(key), stack[-1][1])
    _snap_stack.pop(key, None)
    _snap_baseline.pop(key, None)


def _snap_adopt(key, current: int | None) -> int | None:
    """Ruhewert fuer einen Kanal, den gerade niemand haelt.

    Steht dort noch unveraendert der verwaiste Wert eines verschwundenen Halters,
    ist der Ruhezustand der von VOR jenem Druck — nur so kann der naechste Taster
    den haengenden Wert ueberhaupt noch aufloesen. Hat inzwischen jemand anderes
    den Kanal angefasst (manuell, Palette, Show-Load mit „Programmer leeren"),
    ist dessen Wert der Ruhezustand und die Waise gegenstandslos.
    """
    base, written = _snap_orphan.pop(key, (None, None))
    if written is not None and current == written:
        return base
    return current


def _snap_prune(key) -> list | None:
    """Haltestapel von ``key`` um gestorbene Widgets bereinigen.

    Gibt den lebenden Stapel zurueck oder ``None``, wenn niemand (mehr) haelt —
    ein zerstoertes Widget kann nicht mehr zuruecknehmen, sein Wert wird also zur
    Waise (statt den Ruhewert einfach zu verlieren).
    """
    stack = _snap_stack.get(key)
    if stack is None:
        return None
    alive = [(ref, val) for (ref, val) in stack if ref() is not None]
    if alive:
        _snap_stack[key] = alive
        return alive
    _snap_forsake(key, stack)
    return None


def _snap_discard(key) -> None:
    """Loescht alles, was das Register ueber ``key`` weiss (ohne zu schreiben)."""
    _snap_stack.pop(key, None)
    _snap_baseline.pop(key, None)
    _snap_orphan.pop(key, None)


def _snap_stale(stack, current: int | None) -> bool:
    """Zeigt der Kanal noch, was das Register zuletzt geschrieben hat?

    Wenn nicht, hat ihn jemand ANDERES uebernommen — „Programmer leeren", eine
    Palette, ein Handwert, ein Show-Load. Dann ist der gemerkte Ruhewert
    ueberholt: ihn beim Loslassen zurueckzuschreiben brachte genau den Wert
    zurueck, den David gerade weggeraeumt hat. Der Ruhewert wird deshalb
    verworfen statt geschrieben.
    """
    return bool(stack) and current != stack[-1][1]


def _snap_claim(owner, key, current: int | None, value: int) -> int | None:
    """Meldet ``owner`` als Halter von ``key`` an; liefert den Ruhewert.

    ``current`` = was gerade im Programmer steht. Es wird als Ruhewert genommen,
    wenn niemand haelt; haelt schon jemand, ist der sichtbare Wert dessen Wert und
    taugt nicht als Ruhewert. Ein erneuter Anspruch desselben Tasters (zweites
    note_on ohne dazwischenliegendes note_off) ruckt ihn nur an die Spitze, ohne
    den Ruhewert anzufassen.
    """
    stack = _snap_prune(key)
    if _snap_stale(stack, current):
        _snap_discard(key)
        stack = None
    if stack is None:
        _snap_baseline[key] = _snap_adopt(key, current)
        stack = _snap_stack[key] = []
    stack[:] = [(ref, val) for (ref, val) in stack if ref() is not owner]
    stack.append((weakref.ref(owner), int(value)))
    return _snap_baseline[key]


def _snap_release(owner, key, current: int | None) -> tuple[str, int | None]:
    """Meldet ``owner`` ab und sagt, was mit dem Kanal zu geschehen hat.

    ``("restore", ruhewert)`` — Ruhezustand wiederherstellen (``None`` = der Wert
                                war vorher ueberhaupt nicht gesetzt → loeschen).
    ``("reapply", wert)``     — ein anderer Taster haelt noch, sein Wert gilt wieder.
    ``("drop", None)``        — NICHTS schreiben: der Kanal gehoert inzwischen
                                jemand anderem (oder gar niemandem mehr).
    """
    stack = _snap_prune(key)
    if stack is not None and any(ref() is owner for (ref, _v) in stack):
        if _snap_stale(stack, current):
            kept = [(r, v) for (r, v) in stack if r() is not owner]
            if kept:
                _snap_stack[key] = kept
            else:
                _snap_discard(key)
            return ("drop", None)
        stack[:] = [(ref, val) for (ref, val) in stack if ref() is not owner]
        if stack:
            return ("reapply", stack[-1][1])
        base = _snap_baseline.pop(key, None)
        _snap_stack.pop(key, None)
        _snap_orphan.pop(key, None)   # Kanal ist wieder im Ruhezustand
        return ("restore", base)
    # ``owner`` haelt nicht (mehr) — Anspruch unterwegs verloren (Show-Neuladen,
    # Snap-Wechsel). Steht sein Wert unveraendert als Waise im Programmer, raeumt
    # er ihn trotzdem weg; sonst nicht anfassen.
    base, written = _snap_orphan.get(key, (None, None))
    if written is not None and current == written:
        _snap_orphan.pop(key, None)
        return ("restore", base)
    return ("drop", None)


def forget_snap_claims(owner) -> None:
    """Verwirft alle Anspruechen von ``owner``, OHNE Werte zu schreiben.

    Fuer Show-Neuladen und Neu-Zuweisung eines Snaps: dort schreibt die Taste die
    Kanaele nicht mehr, ein Restore aus altem Zustand waere hier gerade falsch
    (der Show-Load leert den Programmer ohnehin selbst, `show_file.py`).
    War ``owner`` der letzte Halter, bleibt sein Wert als Waise vermerkt — damit
    der naechste Taster ihn aufloesen kann statt ihn zu erben.
    """
    for key in list(_snap_stack):
        stack = _snap_stack.get(key)
        if stack is None:
            continue
        kept = [(ref, val) for (ref, val) in stack
                if ref() is not owner and ref() is not None]
        if kept:
            _snap_stack[key] = kept
        else:
            _snap_forsake(key, stack)
    dimmer_override_abgleich()


def dimmer_override_abgleich(frisch=(), halter=None) -> None:
    """VCB-46: sagt dem Renderer, wessen Dimmer gerade laufende Dimmer-Effekte
    uebersteuert.

    Abgeleitet aus dem Halter-Stapel oben, nicht aus einem zweiten Register: ein
    Geraet zaehlt, solange der OBERSTE Halter seines Dimmer-Attributs eine Taste
    mit dem Haken ``snap_dimmer_override`` ist. Damit gilt dieselbe Regel wie
    fuer die Werte selbst — zuletzt gedrueckt gewinnt, und wer loslaesst, gibt
    an die vorher gehaltene Taste zurueck (mit oder ohne Haken).

    Wird nach jedem Setzen, Zuruecknehmen und Abmelden gerufen. Fehlt der Haken
    ueberall, ist das Ergebnis leer und der Renderer rechnet wie bisher.

    Der Stapel allein genuegt nicht: er merkt nicht, wenn jemand ANDERES den
    Kanal uebernimmt („Programmer leeren“, Handwert) — die gehaltene Taste
    bliebe oberster Halter. Deshalb zaehlt ein Halter nur, wenn (1) sein Wert
    wirklich im Programmer steht UND (2) er ihn gerade selbst geschrieben hat
    (``frisch`` = die Schluessel ``(fid, attr)`` dieses Aufrufers) oder sein
    Eintrag bis jetzt unveraendert galt. Den zweiten Teil haelt der AppState
    nach: er streicht einen Eintrag, sobald der Wert im Programmer weg ist. So
    kann ein von Hand gezogener, zufaellig gleicher Wert den Vorrang nicht
    wiederbeleben. ``halter`` = eine Taste, deren Haken gerade in den
    Eigenschaften eingeschaltet wurde: ihre gehaltenen Werte zaehlen wie frisch
    geschrieben.
    """
    try:
        from src.core.app_state import get_state, ist_dimmer_attribut
        state = get_state()
    except Exception:
        return
    setzen = getattr(state, "set_snap_dimmer_override", None)
    if setzen is None:
        return                      # Test-Stub ohne das Feld
    bisher = getattr(state, "snap_dimmer_override", None) or {}
    frisch = set(frisch or ())
    ziel: dict[int, dict[str, int]] = {}
    for (fid, attr), stack in list(_snap_stack.items()):
        if not stack or not ist_dimmer_attribut(attr):
            continue
        ref, wert = stack[-1]
        oben = ref()
        if oben is None or not getattr(oben, "snap_dimmer_override", False):
            continue
        if ((fid, attr) not in frisch and oben is not halter
                and (bisher.get(int(fid)) or {}).get(attr) != int(wert)):
            continue                # Vorrang inzwischen verfallen
        try:
            if state.get_programmer_value(int(fid), attr) != int(wert):
                continue            # der Wert steht gar nicht (mehr) da
        except Exception:
            continue
        ziel.setdefault(int(fid), {})[attr] = int(wert)
    if not ziel and not bisher:
        return                      # nichts an, nichts war an
    try:
        setzen(ziel)
    except Exception as e:
        print(f"[VCButton] Dimmer-Übersteuerung-Fehler: {e}")

# Quadratische Standard-Groesse fuer NEU angelegte Buttons (Pad-Look wie im
# Demo-Show-Generator, PAD=56 → hier etwas grosszuegiger fuer Hand-Platzierung).
# GRID-aligned (8 px) damit der Button beim Anlegen sauber einrastet. Bestehende
# Shows laden ihre eigene Geometrie aus to_dict → unveraendert (nur Neuanlage).
DEFAULT_BUTTON_SIZE = 72


class ButtonAction(str, Enum):
    TOGGLE   = "Toggle"
    FLASH    = "Flash"
    FUNCTION_TOGGLE = "FunctionToggle"
    FUNCTION_FLASH  = "FunctionFlash"
    BLACKOUT = "Blackout"
    STOP_ALL = "StopAll"
    SNAPSHOT = "Snapshot"
    # Bibliothek-Snap (Farbe/Look aus der Show-Bibliothek) auf die Taste legen.
    # Verhalten ueber snap_mode: set (bleibt), flash (nur gehalten), toggle (an/aus).
    LIBRARY_SNAP = "LibrarySnap"
    CLEAR    = "Clear"        # Programmer leeren (manuelle Farben/Snaps freigeben)
    TAP      = "Tap"          # Tap-Tempo: setzt globale BPM (beat-Effekte folgen)
    AUDIO_BPM = "AudioBpm"    # Musik-Modus: BPM aus dem Audio-Eingang (an/aus)
    # WP-8: BPM-Manager live ueber Pads/MIDI steuern. Werte explizit (str-Enum) →
    # to_dict/from_dict funktionieren by-NAME wie by-VALUE, Reihenfolge egal.
    BPM_NUDGE_UP   = "BpmNudgeUp"     # Tempo um +1 BPM nachziehen (→ MANUAL)
    BPM_NUDGE_DOWN = "BpmNudgeDown"   # Tempo um -1 BPM nachziehen (→ MANUAL)
    BPM_MODE_TOGGLE = "BpmModeToggle" # Betriebsart AUTO ↔ MANUAL umschalten
    # Phase 6: loest eine Effekt-Aktion aus (effect_action_key), z. B. add_color,
    # next_color, toggle_bounce, toggle_freeze, clear_live_override, reverse_direction.
    EFFECT_ACTION = "EffectAction"
    # F-24: waehlt die Fixtures einer Gruppe (group_name) in den Programmer —
    # damit lassen sich Gruppen live per Pad/MIDI auswaehlen (statt nur Funktionen).
    SELECT_GROUP = "SelectGroup"
    # Musik-Player (core/audio/media_player.py): Wiedergabe steuern (z. B. APC-Pads).
    MEDIA_PLAY_PAUSE = "MediaPlayPause"
    MEDIA_NEXT = "MediaNext"
    MEDIA_PREV = "MediaPrev"
    # Tempo-Sync Phase 5: benannte Tempo-Buses (A/B/C/D) live steuern. Wirken ueber
    # tempo_bus_id auf get_tempo_bus_manager().resolve(bus) — unabhaengig vom globalen
    # BPM-Leader (TAP/AUDIO_BPM bleiben global).
    TAP_BUS  = "TapBus"      # Tap-Tempo auf einen benannten Bus
    SYNC_BUS = "SyncBus"     # Bus re-ankern + Downbeat ("jetzt ist die Eins")
    ARM_BUS  = "ArmBus"      # Bus scharf schalten (armed_bus_id) fuer Pads/MIDI
    # ── Farb-/Effekt-VC (F3): globale Show-Aktionen ───────────────────────────
    ALL_WHITE    = "AllWhite"     # Moment-Override: alles weiss 100% (nur gehalten); flasht die gebundene Weiss-Szene
    FREEZE       = "Freeze"       # BPM einfrieren (alle Buses + globaler Leader -> 0), Toggle; bus-gekoppelte Effekte halten (F5)
    STOP_EFFECTS = "StopEffects"  # alle laufenden Effekt-Funktionen stoppen (Tempo/BPM bleiben) -> Pause/Effekt-Stop
    AUTO_SYNC    = "AutoSync"     # Auto-Sync an/aus: neu startende bus-gekoppelte Effekte phasengleich am gemeinsamen Beat-Raster
    # ── Laser-Sicherheit (LAS-10): Netzwerk-Laser-Ausgabe von der Konsole ─────
    LASER_ARM    = "LaserArm"     # Scharf/Unscharf-Toggle des LaserOutputManagers (unscharf = Ausgabe geblankt)
    LASER_ESTOP  = "LaserEstop"   # Laser-Not-Aus: sofort dunkel + entwaffnen (Trigger)
    LASER_PATTERN = "LaserPattern"  # LAS-18: gespeichertes Laser-Muster (PaletteType.LASER) abrufen
    # VCB-48: oeffnet/schliesst ein Pop-up-Feld (VCFrame mit popup=True) ueber
    # dessen stabile Kennung ``popup_target``. Dieselbe Taste schliesst wieder.
    POPUP_TOGGLE = "PopupToggle"
    # VJ-1f: Bildschirm-Fixtures (Monitor/Beamer) schwarz — alle oder einzelne
    # (``bildschirm_fids``), einrastend oder nur gehalten (``bildschirm_modus``).
    # Wirkt nur auf die Bildschirm-Ausgabe, nie auf DMX-Lampen.
    BILDSCHIRM_SCHWARZ = "BildschirmSchwarz"
    # VJ-11: VJ aus der Konsole — alles ueber src.core.vj.vc_anbindung
    # (LiveSteuerung, VJ-7): nur Programmer-Werte, „⚡ Jetzt“ nur der Zeitpunkt.
    VJ_CLIP    = "VjClip"      # Clip-Bank-Platz starten (Fang; Gate = halten)
    VJ_LOOK    = "VjLook"      # Look-Spalte des Decks starten (wie ▶)
    VJ_JETZT   = "VjJetzt"     # ⚡ Jetzt: wartende Wechsel sofort
    VJ_WEISS   = "VjWeiss"     # Bildschirm weiss (nur gehalten)
    VJ_STOTTER = "VjStotter"   # Stotter-Strobe (nur gehalten)
    # VJ-19: Bildschirm-Palette abrufen (src.core.vj.paletten)
    VJ_PALETTE = "VjPalette"


# Benutzerfreundliche deutsche Labels für die Aktions-Auswahl (statt der rohen
# Enum-Codes). Reihenfolge = Anzeige im Dropdown.
BUTTON_ACTION_LABELS: list[tuple[str, str]] = [
    (ButtonAction.FUNCTION_TOGGLE, "Funktion an/aus"),
    (ButtonAction.FUNCTION_FLASH,  "Funktion (nur gehalten)"),
    (ButtonAction.EFFECT_ACTION,   "Effekt-Aktion (Live)"),
    (ButtonAction.SELECT_GROUP,    "Gruppe auswählen"),
    (ButtonAction.POPUP_TOGGLE,    "Pop-up-Feld öffnen/schließen"),
    (ButtonAction.LIBRARY_SNAP,    "Bibliothek-Farbe/Snap"),
    (ButtonAction.SNAPSHOT,        "Snapshot abrufen"),
    (ButtonAction.CLEAR,           "Programmer leeren (Clear)"),
    (ButtonAction.STOP_ALL,        "Alles stoppen"),
    (ButtonAction.STOP_EFFECTS,    "Effekte stoppen (Tempo bleibt)"),
    (ButtonAction.BLACKOUT,        "Blackout"),
    (ButtonAction.BILDSCHIRM_SCHWARZ, "Bildschirm schwarz (VJ)"),
    (ButtonAction.VJ_CLIP,         "Clip starten (VJ)"),
    (ButtonAction.VJ_LOOK,         "Look starten (VJ)"),
    (ButtonAction.VJ_JETZT,        "⚡ Jetzt (VJ)"),
    (ButtonAction.VJ_WEISS,        "Bildschirm weiß (gehalten, VJ)"),
    (ButtonAction.VJ_STOTTER,      "Stotter (gehalten, VJ)"),
    (ButtonAction.VJ_PALETTE,      "Bildschirm-Palette (VJ)"),
    (ButtonAction.LASER_ARM,       "Laser scharf/unscharf"),
    (ButtonAction.LASER_ESTOP,     "Laser NOT-AUS"),
    (ButtonAction.LASER_PATTERN,   "Laser-Muster abrufen"),
    (ButtonAction.ALL_WHITE,       "Alles Weiß (gehalten)"),
    (ButtonAction.FREEZE,          "Freeze (alles anhalten)"),
    (ButtonAction.AUTO_SYNC,       "Auto-Sync an/aus"),
    (ButtonAction.TAP,             "Tap-Tempo"),
    (ButtonAction.AUDIO_BPM,       "Musik-BPM"),
    (ButtonAction.BPM_NUDGE_UP,    "BPM +1 (Nudge)"),
    (ButtonAction.BPM_NUDGE_DOWN,  "BPM -1 (Nudge)"),
    (ButtonAction.BPM_MODE_TOGGLE, "BPM-Modus AUTO/MANUAL"),
    (ButtonAction.TAP_BUS,         "Tap-Tempo (Bus)"),
    (ButtonAction.SYNC_BUS,        "Sync (Bus)"),
    (ButtonAction.ARM_BUS,         "Bus scharf schalten"),
    (ButtonAction.MEDIA_PLAY_PAUSE, "Musik: Play/Pause"),
    (ButtonAction.MEDIA_NEXT,      "Musik: Nächstes Lied"),
    (ButtonAction.MEDIA_PREV,      "Musik: Voriges Lied"),
    (ButtonAction.TOGGLE,          "Executor: Umschalten (Go)"),
    (ButtonAction.FLASH,           "Executor: Flash"),
]


# Kuratierte Effekt-Aktionen (ButtonAction.EFFECT_ACTION) mit deutschen Labels —
# ersetzt das fehleranfällige Freitext-Feld. Power-User können bei einem gebundenen
# Effekt zusätzlich dessen eigene Aktionen (effect_live.list_actions) sehen.
EFFECT_ACTION_LABELS: list[tuple[str, str]] = [
    ("next_color",          "Nächste Farbe"),
    ("prev_color",          "Vorherige Farbe"),
    ("add_color",           "Farbe hinzufügen"),
    ("remove_color",        "Farbe entfernen"),
    ("toggle_color",        "Farbe an/aus"),
    ("reverse_direction",   "Richtung umkehren"),
    ("toggle_bounce",       "Bounce an/aus"),
    # ENG-23: ★ ``freeze``/``unfreeze`` sind ABSOLUT und standen bisher in
    # KEINER UI-Liste — sie existierten im Code (``rgb_matrix.do_action``) und
    # waren nur ueber das Freitextfeld des Mehrfach-Aktions-Dialogs erreichbar.
    # Wer den Toggle-Knopf nicht mehr findet (anderes VC-Blatt, MIDI-Pad
    # umbelegt), sass damit in einem Zustand fest, aus dem nur genau ein Knopf
    # herausfuehrte. Ein absoluter Ausweg gehoert sichtbar dazu.
    ("freeze",              "Einfrieren"),
    ("unfreeze",            "Weiterlaufen"),
    ("toggle_freeze",       "Einfrieren an/aus"),
    ("reseed",              "Zufall neu würfeln (Random/EFX)"),
    ("clear_live_override", "Live-Overrides löschen"),
    ("commit_live",         "Live-Werte übernehmen"),
    ("tap",                 "Tap-Tempo"),
]


# VCB-36: Namen, die KEINE Gruppe traegt — sie halten eine Blackout-Taste ein
# Ziel-Blackout, wenn ihr eigentliches Ziel nicht (mehr) benennbar ist. Ein
# Name ohne Gruppe schaltet nichts; ein leeres Ziel waere der globale Blackout.
_BLACKOUT_ZIEL_PLATZHALTER = "(Gruppe #{gid} — gelöscht oder ohne Namen)"
_BLACKOUT_ZIEL_UNLESBAR = "(unlesbares Blackout-Ziel)"


def _clear_target_blackout_slot(slot) -> None:
    """VCB-11: gibt den gezielten Blackout einer (geloeschten/umgestellten) Taste
    frei — sonst bliebe ihr Teil-Blackout als Geist haengen. VCB-43: ebenso
    ihren gehaltenen globalen Blackout."""
    try:
        from src.core.app_state import get_state
        get_state().clear_target_blackout(slot)
    except Exception:
        pass
    _loese_halte_blackout(slot)
    _loese_bildschirm_schwarz(slot)
    _loese_vj(slot)


def _loese_vj(slot) -> None:
    """VJ-11: gehaltenes Gate/Weiss/Stotter einer geloeschten/umgestellten
    Taste zuruecknehmen — sonst bliebe der Bildschirm weiss/stotternd."""
    try:
        from src.core.app_state import get_state
        from src.core.vj import vc_anbindung
        vc_anbindung.loslassen(get_state(), slot)
    except Exception:
        pass


#: VJ-11: VJ-Tasten-Aktionen (eigene Felder, nur bei ihnen gespeichert).
def vj_aktionen() -> frozenset:
    A = ButtonAction
    return frozenset({A.VJ_CLIP, A.VJ_LOOK, A.VJ_JETZT, A.VJ_WEISS, A.VJ_STOTTER,
                      A.VJ_PALETTE})


def _loese_bildschirm_schwarz(slot) -> None:
    """VJ-1f: „Bildschirm schwarz“ einer geloeschten/umgestellten Taste
    freigeben — sonst bliebe der Bildschirm ohne gedrueckte Taste schwarz."""
    try:
        from src.core.app_state import get_state
        get_state().vj_schwarz_halten(slot, False)
    except Exception:
        pass


#: VJ-1f: Tasten-Modi der Aktion „Bildschirm schwarz“.
BILDSCHIRM_MODI: list[tuple[str, str]] = [
    ("latch", "Einrasten (an/aus)"),
    ("flash", "Nur gehalten (Flash)"),
]


def _loese_halte_blackout(slot) -> None:
    """VCB-43: den gehaltenen Blackout einer Taste freigeben (Taste geloescht
    oder umgestellt, waehrend sie gedrueckt war) — sonst bliebe es dunkel, ohne
    dass irgendwo etwas gedrueckt ist."""
    try:
        from src.core.app_state import get_state
        om = get_state().output_manager
        # Nur, wenn die Taste wirklich haelt — dieses Aufraeumen laeuft bei jedem
        # Umstellen und Loeschen einer Taste.
        if slot in (getattr(om, "_blackout_halter", None) or ()):
            om.halte_blackout(slot, False)
    except Exception:
        pass


# ── UI-138: Beschriftung einpassen ─────────────────────────────────────────
# Die Beschriftung stand immer in fester Schrift „Segoe UI 9 bold" mit
# Zeilenumbruch im Tastenrechteck. Ein Wort, breiter als die Taste, wurde links
# und rechts abgeschnitten („PAR egenboge", „uflic"); zu viele Zeilen liefen
# oben und unten heraus. Jetzt: die Schrift schrittweise bis 7 pt verkleinern,
# bis der umbrochene Text passt. Reicht das nicht, bricht ein zu langes Wort mit
# Bindestrich um und die letzte Zeile endet mit „…" — der Volltext steht dann im
# Tooltip. Kurze Texte bleiben Zeichen fuer Zeichen wie bisher (9 pt, derselbe
# drawText-Aufruf). Die gespeicherte Show bleibt unberuehrt (nur Anzeige).
BESCHRIFTUNG_FAMILIE = "Segoe UI"
BESCHRIFTUNG_STUFEN = (9.0, 8.5, 8.0, 7.5, 7.0)
BESCHRIFTUNG_FLAGS = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
# Gemessen wird gegen ein um 1 px eingerueckten Rechteck — Kanten-Pixel der
# Glyphen sollen nicht auf dem Tastenrand landen.
_BESCHRIFTUNG_RAND = 1
# Nachbesserung UI-138: Bei der Ausgangsschrift (9 pt) gilt das alte Mass —
# das ganze Textrechteck, und in der Hoehe darf der Zeilenkasten bis 2 px
# ueberstehen. Das ist leerer Raum ueber den Grossbuchstaben (Oberlaenge 12,8 px,
# Versalhoehe 8,6 px): sichtbar war dort nichts abgeschnitten. Sonst wuerden
# zweizeilige kurze Texte wie „Farbe Blau" auf 64x40 ohne Not kleiner.
_ALTES_MASS_LUFT = 2.0


def beschriftung_schrift(pt: float) -> QFont:
    f = QFont(BESCHRIFTUNG_FAMILIE)
    f.setPointSizeF(pt)
    f.setBold(True)
    return f


def _umbrechen(text: str, fm: QFontMetricsF, breite: float) -> tuple[list[str], bool]:
    """Text zeilenweise so umbrechen, dass jede Zeile <= ``breite`` ist. Ein
    Wort, das allein nicht passt, wird mit Bindestrich getrennt. Liefert
    (Zeilen, ob ein Wort getrennt wurde)."""
    zeilen: list[str] = []
    getrennt = False
    for absatz in text.split("\n"):
        woerter = absatz.split()
        if not woerter:
            zeilen.append("")
            continue
        akt = ""
        for wort in woerter:
            kand = f"{akt} {wort}" if akt else wort
            if fm.horizontalAdvance(kand) <= breite:
                akt = kand
                continue
            if akt:
                zeilen.append(akt)
                akt = ""
            while len(wort) > 1 and fm.horizontalAdvance(wort) > breite:
                n = len(wort) - 1
                while n > 1 and fm.horizontalAdvance(wort[:n] + "-") > breite:
                    n -= 1
                if len(wort) >= 4:              # kein einzelner Rest-Buchstabe
                    n = max(1, min(n, len(wort) - 2))
                zeilen.append(wort[:n] + "-")
                wort = wort[n:]
                getrennt = True
            akt = wort
        zeilen.append(akt)
    return zeilen, getrennt


def beschriftung_einpassen(text: str, breite: float, hoehe: float,
                           geraet=None) -> tuple[QFont, str, object, bool]:
    """Schrift und Text fuer eine Beschriftung im Rechteck ``breite``x``hoehe``.

    Liefert (Schrift, zu zeichnender Text, drawText-Flags, gekuerzt). Reine
    Funktion (``geraet`` = Paint-Device fuer die Masse, sonst Bildschirm)."""
    def _fm(f):
        return QFontMetricsF(f, geraet) if geraet is not None else QFontMetricsF(f)

    w = max(1.0, float(breite) - 2 * _BESCHRIFTUNG_RAND)
    h = max(1.0, float(hoehe) - 2 * _BESCHRIFTUNG_RAND)
    erste = beschriftung_schrift(BESCHRIFTUNG_STUFEN[0])
    if not text:
        return erste, text, BESCHRIFTUNG_FLAGS, False
    # Ausgangsschrift: altes Mass (siehe ``_ALTES_MASS_LUFT``) — was bisher
    # vollstaendig zu sehen war, bleibt Zeichen fuer Zeichen gleich.
    voll_w, voll_h = max(1.0, float(breite)), max(1.0, float(hoehe))
    br = _fm(erste).boundingRect(QRectF(0, 0, voll_w, voll_h), BESCHRIFTUNG_FLAGS, text)
    if br.width() <= voll_w + 0.01 and br.height() <= voll_h + _ALTES_MASS_LUFT:
        return erste, text, BESCHRIFTUNG_FLAGS, False
    for pt in BESCHRIFTUNG_STUFEN[1:]:
        f = beschriftung_schrift(pt)
        br = _fm(f).boundingRect(QRectF(0, 0, w, h), BESCHRIFTUNG_FLAGS, text)
        if br.width() <= w + 0.01 and br.height() <= h + 0.01:
            return f, text, BESCHRIFTUNG_FLAGS, False
    # Kleinste Stufe reicht nicht: selbst umbrechen, notfalls kuerzen.
    f = beschriftung_schrift(BESCHRIFTUNG_STUFEN[-1])
    fm = _fm(f)
    zeilen, getrennt = _umbrechen(text, fm, w)
    platz = max(1, int((h + fm.leading()) // fm.lineSpacing()))
    gekuerzt = getrennt
    if len(zeilen) > platz:
        rest = " ".join(z for z in zeilen[platz - 1:] if z)
        zeilen = zeilen[:platz - 1] + [rest]
        gekuerzt = True
    letzte = zeilen[-1]
    if fm.horizontalAdvance(letzte) > w:
        zeilen[-1] = fm.elidedText(letzte, Qt.TextElideMode.ElideRight, w)
        gekuerzt = True
    return f, "\n".join(zeilen), Qt.AlignmentFlag.AlignCenter, gekuerzt


def _badge_text_right_inset(has_gobo: bool, gobo_w: int, has_badge: bool,
                            face_w: float | None = None,
                            badge_d: int = 16, margin: int = 8) -> int:
    """VC3D-03: Breite der oben-rechts belegten Spalte (Gobo-Icon / Farb-Badge),
    die aus dem Text-Rechteck ausgespart werden muss, damit umbrochener
    Tastentext nicht unter das Badge laeuft (Live-Audit: „…arbwechs"). Reine
    Funktion — deterministisch testbar.

    ``face_w`` (falls gegeben) deckelt den Inset auf die halbe Face-Breite: auf
    sehr schmalen Gobo-/Badge-Buttons (min. 40px) wuerde der volle Inset sonst
    fast die ganze Breite fressen und die Beschriftung unlesbar machen — lieber
    etwas Badge-Ueberlappung als eine verschwundene Beschriftung."""
    inset = 0
    if has_gobo:
        inset = max(inset, gobo_w + margin)
    if has_badge:
        inset = max(inset, badge_d + margin)
    if face_w is not None and face_w > 0:
        inset = min(inset, max(0, int(face_w * 0.5)))
    return inset


class VCButton(VCWidget):
    """Pushbutton — Flash / Toggle / Blackout / StopAll / Snapshot."""

    def __init__(self, caption: str = "Button", parent=None):
        super().__init__(caption, parent)
        self.action = ButtonAction.TOGGLE
        self.function_id: int | None = None
        # Phase E (Multi-Effekt): weitere gekoppelte Effekt-IDs. FUNCTION_TOGGLE/
        # FUNCTION_FLASH wirken auf function_id + alle function_ids. Leer =
        # klassischer Ein-Funktions-Button (vollstaendig rueckwaertskompatibel).
        self.function_ids: list[int] = []
        self.snapshot_index: int | None = None
        # Bibliothek-Snap (ButtonAction.LIBRARY_SNAP): Referenz auf einen Snap der
        # Show-Bibliothek (src.core.engine.snap_library) + Tastenverhalten.
        self.snap_id: int | None = None
        # Weitere Bibliothek-Snaps, die gemeinsam mit snap_id geschaltet werden.
        # Analog function_ids: snap_id bleibt das Primaerziel, snap_ids sind Extras.
        self.snap_ids: list[int] = []
        self.snap_mode: str = "toggle"      # "set" | "flash" | "toggle"
        # VCB-46: Haken „übersteuert laufende Dimmer-Effekte“. An = solange die
        # Snap-Taste aktiv ist, gewinnen ihre DIMMER-Werte an ihren Geraeten
        # gegen einen laufenden Dimmer-Effekt (sonst behaelt der Effekt den
        # Dimmer). Nur der Dimmer — Farbe bleibt davon getrennt. Vorgabe aus;
        # gespeichert wird das Feld nur, wenn es an ist.
        self.snap_dimmer_override: bool = False
        self._snap_active: bool = False     # Laufzeit-Zustand fuer toggle
        # Vorherige Programmer-Werte (fuer Toggle/Flash-Ruecknahme):
        # {(fid, attr): alter_wert_oder_None}
        self._snap_prev: dict[tuple[int, str], int | None] = {}
        # Phase 6: Effekt-Aktions-Name fuer ButtonAction.EFFECT_ACTION.
        self.effect_action_key: str = "next_color"
        # F-24: Gruppenname fuer ButtonAction.SELECT_GROUP.
        self.group_name: str = ""
        # LAS-18: Name des Laser-Musters (PaletteType.LASER) fuer LASER_PATTERN.
        self.laser_palette: str = ""
        # VCB-48: Kennung (popup_id) des Pop-up-Felds fuer POPUP_TOGGLE —
        # nicht der Name, damit Umbenennen die Verknuepfung nicht bricht.
        self.popup_target: str = ""
        # VJ-1f: Ziel und Modus von BILDSCHIRM_SCHWARZ. Leer = alle Bildschirme.
        self.bildschirm_fids: list[int] = []
        self.bildschirm_modus: str = "latch"      # "latch" | "flash"
        # VJ-11: Ziel und Inhalt der VJ-Tasten. Leer = alle Bildschirme bzw.
        # alle Bereiche (0-basiert). Platz der Clip-Bank, Look-Spalte/-Seite
        # (0-basiert), „sofort“ = mit ⚡ Jetzt statt auf den Fang.
        self.vj_fids: list[int] = []
        self.vj_bereiche: list[int] = []
        self.vj_platz: int = 1
        self.vj_spalte: int = 0
        self.vj_seite: int = 0
        self.vj_sofort: bool = False
        # VJ-19: Name der Bildschirm-Palette fuer VJ_PALETTE.
        self.vj_palette: str = ""
        # VCB-11: Ziel einer BLACKOUT-Taste — einzelne Geraete (fids) und/oder
        # Fixture-Gruppen (zur Laufzeit aufgeloest). Alles leer = globaler
        # Blackout wie bisher (alte Layouts ohne die Felder laden genau so).
        # VCB-36: Gruppen ueber ihre ID (``blackout_group_ids``) — zwei Gruppen
        # duerfen gleich heissen. ``blackout_groups`` haelt nur noch NAMEN aus
        # alten Layouts, die sich keiner Gruppe eindeutig zuordnen liessen.
        # VCB-42: je Gruppen-ID der Steckbrief ``{"uid", "name", "folder"}`` der
        # Gruppe, die GEMEINT ist. Die Nummer allein sagt das nicht (sie wird
        # nach dem Loeschen neu vergeben und gilt nur in einer Show). Eine ID
        # ohne Eintrag stammt aus einem Layout von vor VCB-42; ``name`` None
        # heisst: die Gruppe gab es schon beim Uebernehmen nicht.
        self.blackout_fids: list[int] = []
        self.blackout_group_ids: list[int] = []
        self.blackout_group_refs: dict[int, dict] = {}
        self.blackout_groups: list[str] = []
        self._bo_verloren_cache = None
        self._bo_tip_gesetzt = False
        # Slot des gezielten Blackouts raeumen, wenn die Taste geloescht wird.
        self.destroyed.connect(lambda *_, s=id(self): _clear_target_blackout_slot(s))
        # Tempo-Sync Phase 5: Ziel-Bus fuer TAP_BUS/SYNC_BUS/ARM_BUS ("" = aktiver/Default-Bus).
        self.tempo_bus_id: str = ""
        # Live-Bearbeitung: macht den gestarteten Effekt zum aktiven Bearbeitungsziel
        # dieses Slots (FUNCTION_TOGGLE/FLASH). Fader/Farb-Kacheln mit gleichem
        # edit_slot bearbeiten dann GENAU diesen Effekt (quadrantenweise exklusiv).
        self.edit_slot: str = ""
        # BTN-01: zusaetzliche Aktionen, die beim Druck (nach der Primaer-Aktion)
        # der Reihe nach ausgefuehrt werden. Jede Aktion = Dict:
        # {type, function_id, snapshot_index, snap_id, effect_action_key, mode, delay}.
        # Leer = klassischer Ein-Aktions-Button (vollstaendig rueckwaertskompatibel).
        self.actions: list[dict] = []
        # Verhalten beim Starten einer Funktion:
        #   exclusive        -> stoppt alle anderen Funktionen (nur 1 aktiv)
        #   solo_fixtures    -> stoppt nur andere Effekte, die DIESELBEN Geraete
        #                       benutzen (chirurgisch: neuer Farb-Effekt loest den
        #                       alten auf denselben Strahlern ab, Effekte auf
        #                       anderen Geraeten laufen weiter). Loest das
        #                       „Effekt aus einer anderen Bank ueberschreibt mit".
        #   clear_programmer -> leert vorher den Programmer (manuelle Farben/Snaps
        #                       blockieren sonst den Effekt, da Programmer = hoechste Prioritaet)
        self.exclusive: bool = False
        self.solo_fixtures: bool = False
        self.clear_programmer: bool = False
        # Welle 4 (O): Long-Press im Live-Modus oeffnet den Effekt-Mini-Editor
        # (deferred apply). Pro Button schaltbar (Flash-Buttons sollen es nicht haben).
        self.long_press_editor: bool = False
        # APC-Pad-Anzeige-Stil: mirror = Effekt-Farbe spiegeln, solid = feste Farbe,
        # pulse = pulsieren, alternate = zwei Farben im Wechsel, wave = Dauer-Welle.
        self.pad_style: str = "mirror"
        self.pad_color2 = (0, 0, 255)   # zweite Farbe fuer 'alternate'

        # MIDI binding (-1 = keine Bindung)
        self.midi_ch: int = 0          # 0 = alle Kanäle
        self.midi_data1: int = -1      # Note / CC-Nummer
        self.midi_type: str = "note_on"
        # MIDI-18: Leuchtzustand als Note an das Pult zurueckmelden (Mackie:
        # 127 = an, 0 = aus, gleiche Note wie die Taste). Nur Note-Bindung mit
        # festem Kanal; gespeichert nur, wenn an. Gesendet wird von der
        # VCCanvas (``_led_abgleich``), nicht von der Taste selbst.
        self.midi_led: bool = False
        self.key_binding: str = ""     # Tastatur-Hotkey ("Ctrl+F5", "" = keiner)

        self._pressed = False
        self._midi_armed = False       # leuchtet auf im MIDI-Learn-Modus
        # Long-Press-Timer (Welle 4, O): feuert nach ~500 ms gedrueckt-halten.
        from PySide6.QtCore import QTimer
        self._lp_timer = QTimer(self)
        self._lp_timer.setSingleShot(True)
        self._lp_timer.setInterval(500)
        self._lp_timer.timeout.connect(self._open_live_mini_editor)
        self._live_editor = None
        self._bg_color = QColor("#1a3a5c")
        self._fg_color = QColor("#ffffff")

        # VC-IMG: optionales user-gewaehltes Hintergrundbild/GIF (Content-Hash-Key,
        # s. vc_assets). Text bleibt zusaetzlich moeglich. Medien lazy aufgebaut.
        self.bg_image: str = ""          # "" = kein Bild
        self._bg_pm: QPixmap | None = None      # statisches Bild
        self._bg_movie: QMovie | None = None    # animiertes GIF
        self._bg_scaled: QPixmap | None = None  # auf die aktuelle Face skaliert (Cache)
        self._bg_scaled_key = None              # (id(src), w, h) des Cache-Standes

        # Farb-Vorschau-Badge (oben rechts): zeigt die Farbe(n) des gebundenen
        # Farb-Effekts/-Snaps. Mehrere Farben (Farbwechsel) => Eck-Icon wechselt
        # zyklisch durch (animiert). Aufloesung pro Bindung gecacht (paintEvent
        # laeuft oft); Timer nur aktiv, solange das Widget sichtbar UND mehrfarbig
        # ist (off-bank/einfarbig = keine CPU).
        self._badge_colors: list[QColor] = []
        self._badge_cache_key = None
        self._badge_index = 0
        self._badge_timer = QTimer(self)
        self._badge_timer.setInterval(900)   # ~0.9 s pro Farbe
        self._badge_timer.timeout.connect(self._advance_badge)
        # UI-129: zuletzt gemalte Flaeche des Live-Sternchens (None = keins).
        self._live_stern_rect = None

        self.resize(DEFAULT_BUTTON_SIZE, DEFAULT_BUTTON_SIZE)

    # ── MIDI-Learn ───────────────────────────────────────────────────────────

    def arm_midi_learn(self):
        """Aktiviert den MIDI-Learn-Modus für diesen Button (visuelles Feedback)."""
        self._midi_armed = True
        self.update()

    def accept_midi(self, ch: int, data1: int, msg_type: str):
        """Speichert die empfangene MIDI-Bindung."""
        self.midi_ch = ch
        self.midi_data1 = data1
        self.midi_type = msg_type
        self._midi_armed = False
        self.update()

    # ── MLV: Effekt-Bindung (siehe VCWidget) ───────────────────────────────────

    def is_effect_bound(self) -> bool:
        return self.action in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH,
                               ButtonAction.EFFECT_ACTION)

    def live_effect_function_id(self):
        return self.function_id

    def _all_function_ids(self) -> list[int]:
        """Phase E: alle gekoppelten Funktions-IDs (function_id + function_ids),
        function_id zuerst, dedupliziert. Leer = keine Bindung."""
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

    def _all_snap_ids(self) -> list[int]:
        """Alle gekoppelten Bibliothek-Snap-IDs (snap_id + snap_ids),
        snap_id zuerst, dedupliziert. Leer = keine Snap-Bindung."""
        ids: list[int] = []
        if self.snap_id is not None:
            try:
                ids.append(int(self.snap_id))
            except (TypeError, ValueError):
                pass
        for i in self.snap_ids:
            try:
                iv = int(i)
            except (TypeError, ValueError):
                continue
            if iv not in ids:
                ids.append(iv)
        return ids

    @staticmethod
    def _snap_binding_for_action(action, sids):
        """snap_id/snap_ids fuer eine Aktion bestimmen: nur LIBRARY_SNAP traegt
        Snaps, jede andere Aktion -> (None, []). VCB-31: verhindert ein stale
        snap_id, das beim Wechsel WEG von LIBRARY_SNAP sonst in to_dict/Trigger
        zurueckbliebe (Show-Serialisierung mit Phantom-ID)."""
        if action == ButtonAction.LIBRARY_SNAP:
            ids = list(sids or [])
            return (ids[0] if ids else None, ids[1:])
        return (None, [])

    def _start_function_group(self, state, fids: list[int]):
        """Startet alle gebundenen Funktionen als atomare Button-Gruppe.

        Startregeln wie Edit-Slot, Exklusivitaet und Geraete-Solo werden einmal
        auf die gesamte Gruppe angewendet. Sonst wuerde der zweite Effekt den
        gerade gestarteten ersten Effekt sofort wieder stoppen.
        """
        fm = state.function_manager

        if self.clear_programmer:
            try:
                state.clear_programmer()
            except Exception:
                pass

        # EFX-Ziele vor der Konfliktpruefung automatisch mit Moving-Heads
        # belegen. Erst dann kennt Geraete-Solo ihre tatsaechlichen Fixtures.
        for fid in fids:
            try:
                fn = fm.get(fid)
                if (fn is not None and hasattr(fn, "assign_movers_auto")
                        and not getattr(fn, "fixtures", None)):
                    fn.assign_movers_auto(allow_all=True)
            except Exception:
                pass

        if self.edit_slot:
            try:
                from src.core.engine import effect_live
                previous = effect_live.get_edit_target(self.edit_slot)
                if (previous is not None and previous not in fids
                        and fm.is_running(previous)):
                    fm.stop(previous)
            except Exception:
                pass
        elif self.exclusive:
            try:
                fm.stop_all()
            except Exception:
                pass

        if self.solo_fixtures:
            try:
                stop_group = getattr(fm, "stop_others_sharing_fixture_group", None)
                if callable(stop_group):
                    stop_group(fids)
                else:
                    for fid in fids:
                        fm.stop_others_sharing_fixtures(fid)
            except Exception:
                pass

        for fid in fids:
            fm.start(fid)
            try:
                problem = fm.start_problem(fid)
            except Exception:
                problem = None
            if problem:
                self._show_status(problem)

        # Ein Edit-Slot kann genau ein Live-Bearbeitungsziel halten. Bei einer
        # Gruppe ist das erste erfolgreich gestartete Ziel der stabile Master.
        if self.edit_slot:
            try:
                from src.core.engine import effect_live
                edit_fid = next((fid for fid in fids if fm.is_running(fid)), None)
                effect_live.set_edit_target(self.edit_slot, edit_fid)
            except Exception:
                pass

    # ── MIDI Teach (siehe VCWidget) ────────────────────────────────────────────

    def supports_midi_teach(self) -> bool:
        return True

    def current_midi_binding(self):
        if self.midi_data1 is None or self.midi_data1 < 0:
            return None
        return (self.midi_type, self.midi_ch, self.midi_data1)

    def apply_midi_binding(self, msg_type, channel, data1):
        if data1 is None or data1 < 0:
            self.midi_data1 = -1
            return
        # APC-Tasten -> note_on, Fader -> cc (VCButton kann beides auswerten)
        self.midi_type = "cc" if msg_type == "cc" else "note_on"
        self.midi_ch = channel or 0
        self.midi_data1 = data1

    def matches_midi(self, msg) -> bool:
        """True wenn die MIDI-Message zu dieser Bindung passt (T-6: zentral)."""
        from .vc_widget import midi_binding_matches
        return midi_binding_matches(msg, self.midi_type, self.midi_ch, self.midi_data1)

    def handle_midi(self, msg) -> bool:
        if not self.matches_midi(msg):
            return False
        self.trigger_from_midi(msg)
        return True

    # ── Keyboard-Bindung (analog MIDI) ───────────────────────────────────────

    def supports_key_teach(self) -> bool:
        return True

    def current_key_binding(self) -> str:
        return self.key_binding or ""

    def apply_key_binding(self, seq: str):
        self.key_binding = (seq or "").strip()

    def handle_key(self, seq: str, pressed: bool) -> bool:
        """Hotkey wie eine MIDI-Note behandeln: Press = note_on, Release =
        note_off — damit funktionieren Toggle UND Flash exakt wie über MIDI."""
        if not self.key_binding or seq != self.key_binding:
            return False
        self._pressed = pressed
        self._trigger(pressed)
        self.update()
        return True

    def trigger_from_midi(self, msg):
        """Löst den Button durch eine MIDI-Message aus."""
        if msg.msg_type == "note_on" and msg.data2 > 0:
            self._pressed = True
            self._trigger(True)
            self.update()
        elif msg.msg_type in ("note_off",) or (msg.msg_type == "note_on" and msg.data2 == 0):
            self._pressed = False
            self._trigger(False)
            self.update()
        elif msg.msg_type == "cc":
            press = msg.data2 > 63
            if press != self._pressed:
                self._pressed = press
                self._trigger(press)
                self.update()

    # ── Snapshot ─────────────────────────────────────────────────────────────

    def _apply_snapshot(self, index: int):
        try:
            with open(_SNAPSHOTS_FILE, encoding="utf-8") as f:
                payload = json.load(f)
            # VCB-09: auch negativen Index abfangen — sonst laedt payload[-1] den
            # letzten Snapshot statt abzubrechen.
            if not isinstance(payload, list) or not (0 <= index < len(payload)):
                return
            snap_data = payload[index]
            if not snap_data:
                return
            raw = snap_data.get("values", {})
            from src.core.app_state import get_state
            state = get_state()
            for k, attrs in raw.items():
                for attr, val in attrs.items():
                    try:
                        state.set_programmer_value(int(k), attr, int(val))
                    except Exception:
                        pass
        except Exception as e:
            print(f"[VCButton] Snapshot-Apply-Fehler: {e}")

    # ── Bibliothek-Snap (Farbe / Look) ───────────────────────────────────────

    def _library_snap(self):
        """Liefert den referenzierten Snap aus der Show-Bibliothek (oder None)."""
        if self.snap_id is None:
            return None
        try:
            from src.core.engine.snap_library import get_snap_library
            return get_snap_library().get(int(self.snap_id))
        except Exception as e:
            print(f"[VCButton] Snap-Lookup-Fehler: {e}")
            return None

    def _library_snaps(self) -> list:
        """Alle referenzierten Bibliothek-Snaps in Schalt-Reihenfolge."""
        ids = self._all_snap_ids()
        if not ids:
            return []
        out: list = []
        try:
            from src.core.engine.snap_library import get_snap_library
            lib = get_snap_library()
            for sid in ids:
                snap = lib.get(int(sid))
                if snap is not None:
                    out.append(snap)
        except Exception as e:
            print(f"[VCButton] Snap-Gruppen-Lookup-Fehler: {e}")
        return out

    def _apply_library_snap(self):
        """Schreibt die Werte der Bibliothek-Snaps in den Programmer und merkt
        sich die vorherigen Werte, damit Toggle/Flash sie zuruecknehmen koennen."""
        snaps = self._library_snaps()
        if not snaps:
            return
        try:
            from src.core.app_state import get_state
            state = get_state()
            # BUG-MIDI-STROBE: den Ruhewert bestimmt NICHT mehr die einzelne
            # Taste, sondern das gemeinsame Register. Sonst sieht die ZWEITE
            # Taste als "vorher" den bereits gesetzten Wert der ersten und
            # schreibt ihn beim Loslassen fest — der Strobe haengt, und nur
            # „Programmer leeren" loest ihn. Dasselbe gilt fuer ein zweites
            # note_on ohne dazwischenliegendes note_off (schnelles
            # Doppeldruecken, verschlucktes Release).
            prev = dict(getattr(self, "_snap_prev", None) or {})
            with self._snap_verlauf(state):
                for snap in snaps:
                    for fid, attrs in snap.values.items():
                        for attr, val in attrs.items():
                            fid_i = int(fid)
                            key = (fid_i, attr)
                            val_i = max(0, min(255, int(val)))
                            current = state.get_programmer_value(fid_i, attr)
                            prev[key] = _snap_claim(self, key, current, val_i)
                            state.set_programmer_value(fid_i, attr, val_i)
            self._snap_prev = prev
        except Exception as e:
            print(f"[VCButton] Snap-Apply-Fehler: {e}")
        dimmer_override_abgleich(frisch=prev)   # VCB-46

    def _snap_verlauf(self, state):
        """FM-52: Halten/Loslassen einer Flash-Snap-Taste ist Wiedergabe und
        kommt NICHT in den Programmer-Verlauf — sonst schaltete ein Rueckgaengig
        nach dem Loslassen den Strobe wieder ein. Setzen/Umschalten ist
        Bedienung und wird EIN Schritt."""
        from src.core import programmer_verlauf as pv
        if getattr(self, "snap_mode", "") == "flash":
            return pv.ohne_verlauf(state)
        return pv.schritt(state, f"Taste {getattr(self, 'caption', '')}".strip())

    def _restore_library_snap(self):
        """Stellt die vor dem Snap aktiven Programmer-Werte wieder her.

        Haelt ein ANDERER Taster denselben Kanal noch gedrueckt, wird nicht der
        Ruhewert geschrieben, sondern dessen Wert wieder gueltig gemacht — sonst
        loescht das Loslassen der einen Taste den noch gehaltenen Strobe der
        anderen (BUG-MIDI-STROBE).
        """
        prev = getattr(self, "_snap_prev", None) or {}
        if not prev:
            return
        zurueck: set = set()        # VCB-46: an die vorige Taste zurueckgegeben
        try:
            from src.core.app_state import get_state
            state = get_state()
            with self._snap_verlauf(state):
                for (fid, attr) in list(prev):
                    current = state.get_programmer_value(fid, attr)
                    what, value = _snap_release(self, (fid, attr), current)
                    if what == "drop":
                        continue          # Kanal gehoert inzwischen jemand anderem
                    if what == "reapply":
                        state.set_programmer_value(fid, attr, int(value))
                        zurueck.add((fid, attr))
                    elif value is None:
                        state.clear_programmer_value(fid, attr)
                    else:
                        state.set_programmer_value(fid, attr, int(value))
        except Exception as e:
            print(f"[VCButton] Snap-Restore-Fehler: {e}")
        finally:
            self._snap_prev = {}
            dimmer_override_abgleich(frisch=zurueck)    # VCB-46

    def release_if_held(self) -> bool:
        """UI-57: das verschluckte Loslassen nachholen.

        Genau das, was ``trigger_from_midi`` bei einem ``note_off`` taete — nicht
        mehr. Ein laufender FUNCTION_TOGGLE oder ein aktiver Library-Snap bleibt
        ausdruecklich bestehen: Toggles sollen einen Bankwechsel ueberleben, das
        ist ihr Zweck. Beendet werden sie nur im Solo-Fall
        (:meth:`deactivate_for_solo`), und das ist eine andere Frage.
        """
        if not self._pressed:
            return False
        self._pressed = False
        self._trigger(False)
        self.update()
        return True

    def deactivate_for_solo(self, activator=None):
        """Schaltet diesen Button fuer einen Solo-Frame gezielt aus.

        ``_pressed`` beschreibt nur den physischen Tastendruck. Toggle-Buttons
        bleiben dagegen ueber den laufenden Effekt bzw. ``_snap_active`` aktiv.
        Ein blosses ``_trigger(False)`` kann diese Zustaende nicht beenden, weil
        FUNCTION_TOGGLE und Library-Snap-Toggle nur auf den Druck reagieren.

        VCB-41: Funktionen, die der ausloesende Knopf (``activator``) SELBST
        steuert, bleiben unangetastet — sonst stoppte der Zwilling sie, und der
        gedrueckte Toggle saehe „steht" und startete sie sofort neu (Ausschalten
        unmoeglich). Ueber diese Funktionen entscheidet allein der Ausloeser,
        Ein/Aus verhaelt sich wie bei einem einzelnen Knopf.
        """
        was_pressed = self._pressed
        self._pressed = False

        if self.action in (ButtonAction.FUNCTION_TOGGLE,
                           ButtonAction.FUNCTION_FLASH):
            try:
                from src.core.app_state import get_state
                fm = get_state().function_manager
                geschuetzt = set()
                if (activator is not None and activator is not self
                        and getattr(activator, "action", None) in (
                            ButtonAction.FUNCTION_TOGGLE,
                            ButtonAction.FUNCTION_FLASH)):
                    geschuetzt = set(activator._all_function_ids())
                for fid in self._all_function_ids():
                    if fid in geschuetzt:
                        continue
                    if fm.is_running(fid):
                        # Solo bedeutet wirklich nur ein aktiver Button. Ein
                        # Fade-Out duerfte den alten Effekt sonst parallel zum
                        # neu gestarteten weiterlaufen lassen.
                        fm.stop(fid, allow_release=False)
            except Exception:
                pass
        elif self.action == ButtonAction.LIBRARY_SNAP:
            if self._snap_active or was_pressed:
                self._restore_library_snap()
            self._snap_active = False
        elif was_pressed:
            # Moment-Aktionen wie Blackout, AllWhite, Executor-Flash usw.
            # benoetigen ihr normales Release, wenn waehrend des Haltens ein
            # anderer Button im Solo-Frame gedrueckt wird.
            try:
                self._trigger_primary(False)
            except Exception:
                pass

        self.update()

    def _snap_swatch_color(self) -> QColor | None:
        """Repraesentative Farbe des Snaps (erstes Fixture mit Farbe) fuer die Kachel.

        Faltet ueber ``display_rgb_from_attrs`` den Weiss-Kanal (RGBW) additiv in
        die Anzeige-RGB — reines Weiss (``color_w=255``, RGB=0) wird damit **weiss**
        statt schwarz (frueher las diese Methode nur ``color_r/g/b``)."""
        from src.core.color_utils import display_rgb_from_attrs
        for snap in self._library_snaps():
            for attrs in snap.values.values():
                rgb = display_rgb_from_attrs(attrs)
                if rgb is not None:
                    return QColor(*rgb)
        return None

    # ── ENG-37-B: Zeichen der Modify-Betriebsart (unten links) ───────────────
    def _modify_arten(self) -> list[str]:
        """Betriebsarten (``add``/``sub``/``dim``) der gebundenen Funktionen, die
        als Modify-Effekt laufen — leer fuer jede andere Taste.

        Bewusst ohne Cache: Haken und Betriebsart lassen sich im Editor und live
        (Effekt-Parameter) umstellen, ohne dass sich die Bindung aendert; ein
        Dict-Zugriff je Funktion ist billiger als jede Invalidierung."""
        if self.action not in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH,
                               ButtonAction.EFFECT_ACTION):
            return []
        fids = self._all_function_ids()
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
        # UI-138: gekuerzte Beschriftung -> Volltext im Tooltip.
        if e.type() == e.Type.ToolTip and self.beschriftung_gekuerzt():
            from PySide6.QtWidgets import QToolTip
            QToolTip.showText(e.globalPos(), self.beschriftung_tooltip(), self)
            return True
        return super().event(e)

    # ── UI-138: Beschriftung einpassen ───────────────────────────────────────
    def _beschriftung(self, text_rect: QRect, text: str):
        """(Schrift, Text, Flags) fuer die Beschriftung — zwischengespeichert
        je (Text, Groesse des Textrechtecks)."""
        key = (text, text_rect.width(), text_rect.height(), self.logicalDpiY())
        cache = getattr(self, "_beschriftung_cache", None)
        if cache is None or cache[0] != key:
            f, t, flags, gekuerzt = beschriftung_einpassen(
                text, text_rect.width(), text_rect.height(), self)
            cache = (key, f, t, flags, gekuerzt)
            self._beschriftung_cache = cache
        return cache[1], cache[2], cache[3]

    def beschriftung_gekuerzt(self) -> bool:
        """True, wenn die Beschriftung zuletzt nicht vollstaendig passte."""
        cache = getattr(self, "_beschriftung_cache", None)
        return bool(cache and cache[4] and cache[0][0])

    def beschriftung_tooltip(self) -> str:
        """Volltext der Beschriftung (plus eigener Tooltip, falls gesetzt)."""
        cache = getattr(self, "_beschriftung_cache", None)
        voll = cache[0][0] if cache else self.caption
        eigen = self.toolTip()
        return f"{voll}\n\n{eigen}" if eigen else voll

    # ── UI-129: Sternchen „Effekt live bearbeitet" ───────────────────────────
    def live_stern_fid(self):
        """Die EINE eigene Funktion dieser Taste — oder None.

        Nur Tasten, die genau eine fest gebundene Funktion starten/umschalten
        oder auf ihr eine Effekt-Aktion ausloesen, zeigen das Sternchen. Eine
        Gruppen-Taste (mehrere Funktionen) und eine reine Bearbeitungs-Taste
        (Edit-Slot ohne eigene Funktion: wirkt auf „das aktuelle Ziel") nicht.
        Bei anderen Aktionen ist ``function_id`` z. B. ein Executor-Slot."""
        if self.action not in (ButtonAction.FUNCTION_TOGGLE,
                               ButtonAction.FUNCTION_FLASH,
                               ButtonAction.EFFECT_ACTION):
            return None
        fids = self._all_function_ids()
        return fids[0] if len(fids) == 1 else None

    def live_stern_sichtbar(self) -> bool:
        """Zeigt diese Taste gerade das Sternchen? (Zustand ohne Malen pruefbar.)"""
        from src.ui.widgets.live_stern import ist_live_editiert_fid
        return ist_live_editiert_fid(self.live_stern_fid())

    # ── Farb-Vorschau-Badge (oben rechts) ────────────────────────────────────
    def _color_badge_colors(self) -> list:
        """Anzeige-Farben des gebundenen Farb-Effekts/-Snaps (gecacht pro Bindung).

        Eine Farbe => einfarbiges Badge; mehrere => Farbwechsel (animiert). Leer =>
        kein Badge (Button steuert keine Farbe)."""
        # UI-14: Die ColorSequence eines gebundenen Farb-Effekts kann LIVE geaendert
        # werden (VCColor EFFECT/EFFECT_ADD, add_color/toggle_color ueber
        # effect_live), OHNE dass sich Bindung (action/snap_ids/function_id) aendert.
        # Eine Signatur der aktuellen Effekt-Farben in den Cache-Key aufnehmen, sonst
        # liefert der Cache (auch in showEvent) das alte _badge_colors zurueck und
        # das Badge zeigt entfernte/alte Farben + falschen Cycle-Zustand bis zum
        # naechsten Bindungswechsel.
        sig = None
        if (self.action in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH,
                            ButtonAction.EFFECT_ACTION)
                and self.function_id is not None):
            try:
                from src.core.engine import effect_live
                seq = effect_live.get_param("colors", int(self.function_id))
                if seq is not None and hasattr(seq, "enabled_colors"):
                    sig = tuple(tuple(int(x) for x in c)
                                for c in seq.enabled_colors())
                elif isinstance(seq, (list, tuple)):
                    sig = tuple(tuple(c) for c in seq
                                if isinstance(c, (list, tuple)))
            except Exception:
                sig = None
        key = (self.action, tuple(self._all_snap_ids()), self.function_id, sig)
        if getattr(self, "_badge_cache_key", None) == key:
            return self._badge_colors
        cols = self._resolve_badge_colors()
        self._badge_cache_key = key
        self._badge_colors = cols
        if self._badge_index >= len(cols):
            self._badge_index = 0
        self._sync_badge_timer()
        return cols

    def _resolve_badge_colors(self) -> list:
        """Loest die Vorschau-Farben auf: aus Bibliothek-Snaps (LIBRARY_SNAP, mit
        W-Faltung) oder aus der Color-Sequence eines gebundenen Farb-Effekts
        (FUNCTION_TOGGLE/FLASH/EFFECT_ACTION). Nicht-farbige Effekte (Dimmer-/
        Shutter-Style → ``has_colors=False``) liefern bewusst KEIN Badge."""
        out: list = []
        seen: set = set()

        def _push(qc: QColor):
            n = qc.name()
            if n not in seen:
                seen.add(n)
                out.append(qc)

        try:
            from src.core.color_utils import display_rgb_from_attrs
            if self.action == ButtonAction.LIBRARY_SNAP:
                for snap in self._library_snaps():
                    for attrs in snap.values.values():
                        rgb = display_rgb_from_attrs(attrs)
                        if rgb is not None:
                            _push(QColor(*rgb))
            elif (self.action in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH,
                                  ButtonAction.EFFECT_ACTION)
                  and self.function_id is not None):
                fid = int(self.function_id)
                # Nur fuer Effekte, die wirklich Farbe steuern (Style-Guard spiegeln).
                from src.ui.virtualconsole.vc_effect_meta import function_capabilities
                caps = function_capabilities(fid)
                if not getattr(caps, "has_colors", False):
                    return []
                from src.core.engine import effect_live
                seq = effect_live.get_param("colors", fid)
                rgbs = []
                if seq is not None and hasattr(seq, "enabled_colors"):
                    rgbs = list(seq.enabled_colors())
                elif isinstance(seq, (list, tuple)):
                    rgbs = [c for c in seq
                            if isinstance(c, (list, tuple)) and len(c) >= 3]
                for rgb in rgbs:
                    _push(QColor(int(rgb[0]), int(rgb[1]), int(rgb[2])))
        except Exception:
            return []
        return out[:8]   # mehr als 8 Zyklus-Farben braucht das Eck-Icon nicht

    def _sync_badge_timer(self):
        """Cycle-Timer nur laufen lassen, wenn sichtbar UND mehrfarbig."""
        multi = len(self._badge_colors) > 1
        if multi and self.isVisible():
            if not self._badge_timer.isActive():
                self._badge_timer.start()
        else:
            if self._badge_timer.isActive():
                self._badge_timer.stop()
            if not multi:
                self._badge_index = 0

    def _advance_badge(self):
        n = len(self._badge_colors)
        if n <= 1:
            self._badge_timer.stop()
            return
        self._badge_index = (self._badge_index + 1) % n
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        # Beim Sichtbarwerden (Bank-Wechsel) Farben frisch aufloesen + Timer steuern.
        self._color_badge_colors()
        self._sync_badge_timer()
        if self._bg_movie is not None:      # VC-IMG: GIF nur laufen lassen wenn sichtbar
            self._bg_movie.start()

    def has_blackout_target(self) -> bool:
        """VCB-11: Hat diese (BLACKOUT-)Taste ein Ziel? Nein = globaler Blackout."""
        return bool(self.blackout_fids or self.blackout_group_ids
                    or self.blackout_groups)

    def _blackout_gruppen_ziele(self) -> list:
        """VCB-36: Gruppen-Ziele fuer ``set_target_blackout`` — je ID ein Ref
        (meint genau diese Gruppe), dahinter die Alt-Namen.

        VCB-42: der Ref traegt den Steckbrief ``(gid, name, ordner, kennung)``;
        der State prueft ihn bei jedem Aufloesen."""
        return self._blackout_pruefen()[0]

    # ── VCB-42: Gruppen-Ziele wiedererkennen ─────────────────────────────────

    @staticmethod
    def _gruppen_steckbriefe() -> dict | None:
        """``{id: (Name, Ordner, Kennung)}`` aller Gruppen; ``None`` = Show-DB
        nicht lesbar (dann wird nichts gefolgert und nichts vergessen)."""
        try:
            from src.core.app_state import get_state
            return get_state().gruppen_steckbriefe()
        except Exception:
            return None

    @staticmethod
    def _steckbrief(ref) -> tuple | None:
        """Eintrag aus ``blackout_group_refs`` -> ``(Name, Ordner, Kennung)``."""
        if not isinstance(ref, dict):
            return None
        return (ref.get("name"), ref.get("folder") or "", ref.get("uid") or "")

    def blackout_gruppen_waehlen(self, ids):
        """Gruppen als Ziel waehlen, wie es der Dialog tut: je ID wird der
        Steckbrief der Gruppe gemerkt, die JETZT diese Nummer traegt."""
        jetzt = self._gruppen_steckbriefe()
        alt = self.blackout_group_refs
        self.blackout_group_ids, self.blackout_group_refs = [], {}
        for g in (ids or []):
            try:
                gid = int(g)
            except (TypeError, ValueError):
                continue
            if gid in self.blackout_group_ids:
                continue
            self.blackout_group_ids.append(gid)
            if jetzt is None:
                if gid in alt:              # DB nicht lesbar: nichts vergessen
                    self.blackout_group_refs[gid] = dict(alt[gid])
            elif gid in jetzt:
                name, ordner, uid = jetzt[gid]
                self.blackout_group_refs[gid] = {"uid": uid, "name": name, "folder": ordner}
        self._blackout_anzeige_veraltet()

    def _blackout_ziele_nachziehen(self) -> dict | None:
        """Die Steckbriefe auf den Stand der Show bringen und die Steckbriefe
        aller Gruppen liefern (``None`` = Show-DB nicht lesbar, nichts geaendert).

        * Ziel gilt (``group_ref.ziel_gilt``) -> Name/Ordner/Kennung der Gruppe
          uebernehmen. So folgt der Steckbrief dem Umbenennen, und ein Ziel, das
          nur noch ueber den Namen passte, bekommt die neue Kennung.
        * Nur die Nummer bekannt (Layout von vor VCB-42) -> die Gruppe, die sie
          jetzt traegt, ist gemeint; traegt sie keine, wird das gemerkt — eine
          SPAETER angelegte Gruppe mit dieser Nummer erbt das Ziel nicht.
        * Ziel verloren -> Steckbrief bleibt, wie er ist."""
        from src.core.group_ref import ziel_gilt
        if not self.blackout_group_ids:
            self.blackout_group_refs = {}
            return {}
        jetzt = self._gruppen_steckbriefe()
        if jetzt is None:
            return None
        refs: dict[int, dict] = {}
        for gid in self.blackout_group_ids:
            ref = self.blackout_group_refs.get(gid)
            aktuell = jetzt.get(gid)
            if aktuell is not None and ziel_gilt(self._steckbrief(ref), aktuell):
                refs[gid] = {"uid": aktuell[2], "name": aktuell[0], "folder": aktuell[1]}
            elif ref is None:
                refs[gid] = {"uid": "", "name": None, "folder": ""}
            else:
                refs[gid] = dict(ref)
        self.blackout_group_refs = refs
        return jetzt

    def _blackout_ziel_text(self, gid) -> str:
        """Ein Gruppen-Ziel fuer Meldungen — mit dem Namen, den es HATTE."""
        ref = self.blackout_group_refs.get(gid) or {}
        name, ordner = ref.get("name") or "", ref.get("folder") or ""
        if not name:
            return f"Gruppe #{gid}"
        return f"„{name}“ ({ordner})" if ordner else f"„{name}“"

    def _blackout_pruefen(self) -> tuple[list, list[int]]:
        """``(Gruppen-Ziele fuer set_target_blackout, IDs der verlorenen Ziele)``
        — mit EINER Abfrage der Show-DB (laeuft bei jedem Tastendruck)."""
        from src.core.group_ref import ziel_gilt
        jetzt = self._blackout_ziele_nachziehen()
        ziele: list = []
        verloren: list[int] = []
        for gid in self.blackout_group_ids:
            ref = self.blackout_group_refs.get(gid)
            if ref is None:
                # Show-DB nicht lesbar und kein Steckbrief: nur die Nummer.
                ziele.append((int(gid), ""))
                continue
            ziele.append((int(gid), ref.get("name"), ref.get("folder") or "",
                          ref.get("uid") or ""))
            if jetzt is not None and not ziel_gilt(self._steckbrief(ref), jetzt.get(gid)):
                verloren.append(gid)
        return ziele + list(self.blackout_groups), verloren

    def _blackout_ziele_verloren(self) -> list[str]:
        """VCB-42: die Gruppen-Ziele dieser Blackout-Taste, die es nicht mehr
        gibt (geloescht, oder die Nummer gehoert jetzt einer anderen Gruppe) —
        als Text mit ihrem frueheren Namen. Leer = alles da. Ohne lesbare
        Show-DB defensiv leer (kein Fehlalarm)."""
        if self.action != ButtonAction.BLACKOUT or not self.blackout_group_ids:
            return []
        return [self._blackout_ziel_text(g) for g in self._blackout_pruefen()[1]]

    def _blackout_anzeige_veraltet(self):
        """Die gemerkte Antwort fuer die Warn-Anzeige verwerfen."""
        self._bo_verloren_cache = None

    def _blackout_verloren_anzeige(self) -> list[str]:
        """``_blackout_ziele_verloren`` fuer ``paintEvent``: hoechstens einmal je
        Sekunde gegen die Show-DB geprueft (gezeichnet wird viel oefter)."""
        if self.action != ButtonAction.BLACKOUT or not self.blackout_group_ids:
            return []
        import time
        jetzt = time.monotonic()
        c = self._bo_verloren_cache
        if c is None or jetzt - c[0] > 1.0:
            c = self._bo_verloren_cache = (jetzt, self._blackout_ziele_verloren())
        return c[1]

    def _blackout_leer_bestaetigt(self, S: dict, parent=None) -> bool:
        """VCB-44: ``True`` = der Dialog darf mit OK schliessen.

        Steht die Aktion auf Blackout und hat der Ziel-Editor nur leere Zeilen,
        wird gefragt, ob die Taste wirklich ALLES dunkel schalten soll. „Ja“
        merkt das in ``S["blackout_entscheid"]`` (dann uebernimmt ``apply`` das leere
        Ziel), „Nein“ laesst den Dialog offen. Vorgabe ist „Nein“.
        """
        from PySide6.QtWidgets import QMessageBox
        editor = S.get("blackout_editor")
        combo = S.get("action_combo")
        if editor is None or combo is None:
            return True
        if (combo.currentData() != ButtonAction.BLACKOUT.value
                or not editor.nur_leere_zeilen()):
            return True
        antwort = QMessageBox.question(
            parent, "Blackout ohne Ziel?",
            "Im Blackout-Ziel steht eine leere Zeile, aber kein Gerät und keine "
            "Gruppe.\n\nOhne Ziel schaltet die Taste ALLES dunkel (globaler "
            "Blackout).\n\nSoll sie ein globaler Blackout sein?\n\n"
            "„Nein“ führt zurück in den Dialog — dort ein Ziel wählen oder die "
            "leere Zeile entfernen.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if antwort == QMessageBox.StandardButton.Yes:
            S.get("blackout_entscheid", {})["global_ok"] = True
            return True
        return False

    def _blackout_editor_fuellen(self, editor):
        """Den Ziel-Editor des Dialogs mit dem Ziel dieser Taste fuellen.
        Verlorene Gruppen-Ziele stehen als eigene Zeile da (``gx:``), mit ihrem
        frueheren Namen — nicht als die Gruppe, die die Nummer jetzt traegt."""
        from .target_list_editor import blackout_ziel_schluessel
        verloren = self._blackout_pruefen()[1]
        editor.set_verlorene({
            g: ((self.blackout_group_refs.get(g) or {}).get("name") or "",
                (self.blackout_group_refs.get(g) or {}).get("folder") or "")
            for g in verloren})
        editor.set_targets(blackout_ziel_schluessel(
            self.blackout_fids, self.blackout_groups, self.blackout_group_ids,
            verloren=verloren))

    def _blackout_ziel_aus_editor(self, editor):
        """Das Ziel aus dem Dialog uebernehmen (OK). Gewaehlte Gruppen bekommen
        ihren Steckbrief neu; ein verlorenes Ziel, dessen Zeile stehen geblieben
        ist, bleibt verloren — die Taste wird dadurch weder an eine fremde
        Gruppe gebunden noch zum globalen Blackout."""
        alt = self.blackout_group_refs
        self.blackout_fids = editor.fids()
        self.blackout_groups = editor.groups()
        self.blackout_gruppen_waehlen(editor.group_ids())
        for gid in editor.verlorene_ids():
            if gid not in self.blackout_group_ids:
                self.blackout_group_ids.append(gid)
                self.blackout_group_refs[gid] = dict(
                    alt.get(gid) or {"uid": "", "name": None, "folder": ""})

    def _blackout_gruppen_fuer_alte_versionen(self, jetzt=None) -> list[str]:
        """VCB-36: Inhalt des Feldes ``blackout_groups`` in der Datei — die
        Alt-Namen UND die Namen der ID-Ziele. Eine aeltere Programmversion kennt
        nur dieses Feld; bliebe es leer, waere die Taste dort ein GLOBALER
        Blackout statt eines gezielten.

        ``jetzt``: die Steckbriefe aller Gruppen, wenn der Aufrufer sie schon
        hat (``_blackout_ziele_nachziehen``) — spart die zweite Abfrage."""
        namen = list(self.blackout_groups)
        if self.blackout_group_ids:
            from src.core.group_ref import ziel_gilt
            if jetzt is None:
                jetzt = self._gruppen_steckbriefe()
            for gid in self.blackout_group_ids:
                ref = self.blackout_group_refs.get(gid)
                if jetzt is None:
                    # Show-DB nicht lesbar: der Name, den die Taste sich gemerkt hat.
                    name = (ref or {}).get("name") or ""
                elif gid in jetzt and ziel_gilt(self._steckbrief(ref), jetzt[gid]):
                    name = jetzt[gid][0]
                else:
                    # VCB-42: verlorenes Ziel. NICHT der Name der Gruppe, die die
                    # Nummer jetzt traegt — eine aeltere Version schaltete sie.
                    name = ""
                # Geloeschte, verlorene oder namenlose Gruppe: ein Platzhalter,
                # den keine Gruppe traegt. Die aeltere Version findet dazu
                # nichts und schaltet nichts — liesse man den Eintrag weg,
                # bliebe das Feld leer und die Taste waere dort doch der
                # GLOBALE Blackout.
                name = name or _BLACKOUT_ZIEL_PLATZHALTER.format(gid=gid)
                if name not in namen:
                    namen.append(name)
        return namen

    def _release_target_blackout(self):
        """VCB-11: eigenen gezielten Blackout freigeben (no-op wenn keiner)."""
        _clear_target_blackout_slot(id(self))

    @abbau_still
    def hideEvent(self, event):
        super().hideEvent(event)
        # VCB-11: BEWUSST keine Teil-Blackout-Freigabe hier. hideEvent kommt auch,
        # wenn nur die Hauptansicht wechselt oder das Fenster minimiert wird,
        # waehrend ein MIDI-Pad gehalten ist — dann muss es dunkel bleiben (wie
        # beim globalen Blackout). Den Bankwechsel erledigt VCCanvas ueber
        # ``release_if_held`` (UI-57).
        if self._badge_timer.isActive():
            self._badge_timer.stop()
        if self._bg_movie is not None:      # VC-IMG: off-bank -> GIF stoppen (keine CPU)
            self._bg_movie.stop()

    # ── VC-IMG: Hintergrundbild / GIF ─────────────────────────────────────────
    def set_bg_image(self, key: str):
        """Hintergrundbild/GIF setzen (Content-Hash-Key aus vc_assets) und neu bauen."""
        self.bg_image = key or ""
        self._teardown_bg_media()
        self._ensure_bg_media()
        self.update()

    def clear_bg_image(self):
        self.bg_image = ""
        self._teardown_bg_media()
        self.update()

    def _teardown_bg_media(self):
        if self._bg_movie is not None:
            try:
                self._bg_movie.stop()
                self._bg_movie.frameChanged.disconnect(self.update)
            except Exception:
                pass
        self._bg_movie = None
        self._bg_pm = None
        self._bg_scaled = None
        self._bg_scaled_key = None

    def _ensure_bg_media(self):
        """QPixmap (statisch) ODER QMovie (GIF) aus dem Asset-Cache bauen. Headless-
        sicher: fehlt das Asset ODER das GIF-Plugin, bleibt es beim statischen
        ersten Frame bzw. None (Button ohne Bild — nie Crash)."""
        if self._bg_pm is not None or self._bg_movie is not None:
            return
        path = vc_assets.resolve(self.bg_image)
        if not path:
            return
        if path.lower().endswith(".gif"):
            mv = QMovie(path)
            if mv.isValid():
                mv.frameChanged.connect(self.update)
                self._bg_movie = mv
                if self.isVisible():
                    mv.start()
                return
            # kein GIF-Plugin (z. B. offscreen) -> statischer erster Frame
            try:
                img = QImageReader(path).read()
                if not img.isNull():
                    self._bg_pm = QPixmap.fromImage(img)
            except Exception:
                self._bg_pm = None
            return
        pm = QPixmap(path)
        self._bg_pm = pm if not pm.isNull() else None

    def _bg_current_pixmap(self):
        if self._bg_movie is not None:
            pm = self._bg_movie.currentPixmap()
            return pm if not pm.isNull() else None
        return self._bg_pm

    def _paint_bg_image(self, p, face):
        """Bild/GIF-Frame auf die Face zeichnen — deckend skaliert (Ueberstand
        mittig, auf die runde Face geclippt) + dezenter Scrim fuer Text-Lesbarkeit.
        Wird VOR Text/Badges gezeichnet (die bleiben oben, lesbar)."""
        if not self.bg_image:
            return
        self._ensure_bg_media()
        src = self._bg_current_pixmap()
        if src is None or src.isNull():
            return
        fw, fh = max(1, int(face.width())), max(1, int(face.height()))
        key = (src.cacheKey(), fw, fh)
        if key != self._bg_scaled_key or self._bg_scaled is None:
            self._bg_scaled = src.scaled(
                fw, fh, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation)
            self._bg_scaled_key = key
        scaled = self._bg_scaled
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(face, VC_RADIUS, VC_RADIUS)
        p.setClipPath(clip)
        ox = face.left() + (fw - scaled.width()) / 2.0
        oy = face.top() + (fh - scaled.height()) / 2.0
        p.drawPixmap(int(ox), int(oy), scaled)
        scrim = QLinearGradient(face.topLeft(), face.bottomLeft())
        scrim.setColorAt(0.0, QColor(0, 0, 0, 60))
        scrim.setColorAt(1.0, QColor(0, 0, 0, 120))
        p.fillRect(face, QBrush(scrim))
        p.restore()

    def _extend_context_menu(self, menu):
        if self._popup_ziel() is not None:
            # VCB-48: im Bearbeiten-Modus loest ein Klick nichts aus — hier
            # oeffnet man das Feld zum Befuellen (und schliesst es wieder).
            menu.addSeparator()
            _f = self._popup_ziel()
            menu.addAction("Pop-up-Feld schließen" if _f.popup_offen()
                           else "Pop-up-Feld öffnen").triggered.connect(
                lambda checked=False, ff=_f: ff.popup_umschalten())
        menu.addSeparator()
        menu.addAction("Hintergrundbild wählen…").triggered.connect(self._pick_bg_image)
        rm = menu.addAction("Hintergrundbild entfernen")
        rm.setEnabled(bool(self.bg_image))
        rm.triggered.connect(self.clear_bg_image)

    def _pick_bg_image(self):
        # VC-IMG: grafische Galerie (fertige Effekt-Grafiken/GIFs) mit "Eigene
        # Datei…"-Fallback; liefert einen fertigen Asset-Key oder None.
        from src.ui.virtualconsole.vc_gallery_dialog import pick_bg_image_key
        key = pick_bg_image_key(self)
        if key:
            self.set_bg_image(key)

    def _gobo_icon(self):
        """Gobo-Icon (QPixmap) wenn dieser Button einen Gobo setzt, sonst None.

        Erkennt Gobos aus einem Bibliothek-Snap (LIBRARY_SNAP) ODER einer Szene
        (FUNCTION_TOGGLE/FLASH): findet einen ``gobo_wheel``-Wert, schlaegt im
        Fixture-Profil den Range-Namen nach und zeichnet ihn ueber gobo_icons.
        Ergebnis wird pro Bindung gecacht (paintEvent laeuft oft)."""
        key = (self.action, tuple(self._all_snap_ids()), self.function_id)
        if getattr(self, "_gobo_cache_key", None) == key:
            return getattr(self, "_gobo_cache_pm", None)
        pm = self._resolve_gobo_icon()
        self._gobo_cache_key = key
        self._gobo_cache_pm = pm
        return pm

    def _resolve_gobo_icon(self):
        cands: list[tuple[int, int]] = []   # (fid, gobo_wheel-Wert)
        try:
            if self.action == ButtonAction.LIBRARY_SNAP:
                for snap in self._library_snaps():
                    for fid, attrs in snap.values.items():
                        if "gobo_wheel" in attrs:
                            cands.append((int(fid), int(attrs["gobo_wheel"])))
            elif (self.action in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH)
                  and self.function_id is not None):
                from src.core.app_state import get_state, get_channels_for_patched
                from src.core.engine.scene import Scene
                st = get_state()
                fn = st.function_manager.get(int(self.function_id))
                if isinstance(fn, Scene):
                    fxs = {f.fid: f for f in st.get_patched_fixtures()}
                    for sv in fn.values:
                        fx = fxs.get(sv.fixture_id)
                        if fx is None:
                            continue
                        ch = next((c for c in get_channels_for_patched(fx)
                                   if c.channel_number == sv.channel), None)
                        if ch is not None and (ch.attribute or "") == "gobo_wheel":
                            cands.append((sv.fixture_id, int(sv.value)))
            if not cands:
                return None
            from src.core.app_state import get_state, get_channels_for_patched
            from src.ui.widgets.gobo_icons import gobo_pixmap_for_name, gobo_style_for
            st = get_state()
            fxs = {f.fid: f for f in st.get_patched_fixtures()}
            for fid, val in cands:
                fx = fxs.get(fid)
                if fx is None:
                    continue
                gch = next((c for c in get_channels_for_patched(fx)
                            if (c.attribute or "") == "gobo_wheel"), None)
                if gch is None:
                    continue
                rng = next((r for r in getattr(gch, "ranges", [])
                            if r.range_from <= val <= r.range_to), None)
                if rng is None or (getattr(rng, "kind", "") or "") not in ("gobo", "shake", "rotate"):
                    continue
                if not gobo_style_for(rng.name):   # nur echte Muster (kein "offen")
                    continue
                pm = gobo_pixmap_for_name(rng.name, size=26)
                if pm is not None and not pm.isNull():
                    return pm
        except Exception:
            return None
        return None

    # ── Action ───────────────────────────────────────────────────────────────

    # ── VCB-48: Pop-up-Taste ──────────────────────────────────────────────────

    def _popup_ziel(self):
        """Das Pop-up-Feld, das diese Taste schaltet — oder None."""
        from . import vc_popup
        if self.action != ButtonAction.POPUP_TOGGLE or not self.popup_target:
            return None
        return vc_popup.finde_popup(self._find_canvas(), self.popup_target)

    def popup_offen(self) -> bool:
        """Taste (und APC-Pad) zeigt „offen“ nur, wenn das Feld offen ist UND
        auf der aktiven Bank liegt — sonst leuchtete sie fuer ein Feld, das man
        gar nicht sieht."""
        f = self._popup_ziel()
        if f is None or not f.popup_offen():
            return False
        cv = self._find_canvas()
        if cv is not None and hasattr(cv, "bank_sichtbar"):
            return bool(cv.bank_sichtbar(f))   # VCB-45: geloeste Bank sichtbar
        if cv is not None and hasattr(cv, "on_active_bank"):
            return bool(cv.on_active_bank(f))
        return True

    def _popup_umschalten(self) -> None:
        from . import vc_popup
        if vc_popup.popup_vorfahr(self) is not None:
            # Verschachtelung (z. B. aus einer handbearbeiteten Show): wirkungslos.
            vc_popup.hinweis(self, vc_popup.HINWEIS_TASTE_IM_POPUP)
            return
        f = self._popup_ziel()
        if f is None:
            vc_popup.hinweis(self, vc_popup.HINWEIS_ZIEL_FEHLT)
            return
        cv = self._find_canvas()
        # VCB-45: ein Feld im Fenster einer geloesten Bank ist sichtbar und
        # darf umgeschaltet werden, auch wenn oben eine andere Seite steht.
        sichtbar = getattr(cv, "bank_sichtbar", None) or getattr(
            cv, "on_active_bank", None)
        if sichtbar is not None and not sichtbar(f):
            # Feld liegt auf einer anderen Bank: nichts unsichtbar umschalten.
            vc_popup.hinweis(self, vc_popup.HINWEIS_FELD_ANDERE_BANK)
            return
        f.popup_umschalten()
        self.update()

    def _trigger(self, press: bool):
        """Primaer-Aktion + (auf Druck) die zusaetzlichen Multi-Aktionen (BTN-01)."""
        self._trigger_primary(press)
        if press and self.actions:
            self._run_extra_actions()

    def _run_extra_actions(self):
        from PySide6.QtCore import QTimer
        # WEB-08: kam der Druck aus der Ferne, gilt „Laser-NOT-AUS nicht
        # aufhebbar" auch fuer die VERZOEGERTEN Zusatzaktionen — sie laufen
        # spaeter aus dem Timer, ausserhalb des Kontexts der Fernausloesung.
        from src.core.app_state import laser_notaus_loesen_gesperrt
        aus_der_ferne = laser_notaus_loesen_gesperrt()
        for entry in list(self.actions):
            try:
                delay = float(entry.get("delay", 0) or 0)
            except (TypeError, ValueError):
                delay = 0.0
            if delay > 0:
                if aus_der_ferne:
                    QTimer.singleShot(int(delay * 1000),
                                      lambda e=entry: self._execute_extra_fern(e))
                else:
                    QTimer.singleShot(int(delay * 1000),
                                      lambda e=entry: self._execute_extra(e))
            else:
                self._execute_extra(entry)

    def _execute_extra_fern(self, entry: dict):
        """WEB-08: verzoegerte Zusatzaktion eines Drucks aus der Ferne.

        WEB-12: beim Ausfuehren NEU geprueft, nicht nur beim Druck — in der
        Wartezeit kann am Pult der Blackout gesetzt oder „Laser vom Handy
        erlauben“ ausgeschaltet worden sein."""
        from src.core.app_state import laser_notaus_nicht_loesbar
        from .vc_fernbedienung import verzoegert_erlaubt
        if not verzoegert_erlaubt(entry):
            return
        with laser_notaus_nicht_loesbar():
            self._execute_extra(entry)

    def _execute_extra(self, entry: dict):
        """Fuehrt eine einzelne Zusatz-Aktion diskret aus (kein Press/Release-State).
        Unterstuetzt: function (on/off/toggle), effect_action, snapshot, library_snap,
        blackout (on/off), stop_all, clear, clear_non_vc, tap."""
        from src.core.app_state import get_state
        state = get_state()
        t = str(entry.get("type", ""))
        mode = str(entry.get("mode", "toggle"))
        try:
            if t == "function":
                fid = entry.get("function_id")
                if fid is None:
                    return
                fid = int(fid)
                fm = state.function_manager
                if mode == "on":
                    fm.start(fid)
                elif mode == "off":
                    fm.stop(fid)
                else:
                    fm.stop(fid) if fm.is_running(fid) else fm.start(fid)
            elif t == "effect_action":
                from src.core.engine import effect_live
                effect_live.do_action(entry.get("effect_action_key", "next_color"),
                                      entry.get("function_id"))
            elif t == "snapshot":
                idx = entry.get("snapshot_index")
                if idx is not None:
                    self._apply_snapshot(int(idx))
            elif t == "library_snap":
                self._apply_snap_id_oneshot(entry.get("snap_id"))
            elif t == "blackout":
                state.output_manager.set_blackout(mode != "off")
            elif t == "stop_all":
                # NUR Executor-Cuestacks (Label „Alle Executors stoppen") — BEWUSST
                # NICHT das Panik-Superset. Als komponierbarer Baustein (z. B. „Master-
                # Look": Szene per Primäraktion starten + Cuelists leeren) müssen die
                # per Button gestarteten Funktionen weiterlaufen. Das Superset ist der
                # PANIK-Knopf (ButtonAction.STOP_ALL) + cmdline `stop`, nicht dieser
                # Baustein. (Review-Fund: sonst kill der Extra die eigene Primär-Szene.)
                state.playback_engine.stop_all()
            elif t == "clear":
                state.clear_programmer()
            elif t == "clear_non_vc":
                state.clear_all_non_vc()
            elif t == "tap":
                from src.core.engine.bpm_manager import get_bpm_manager
                get_bpm_manager().tap()
        except Exception as e:
            print(f"[VCButton] extra action '{t}' error: {e}")

    def _apply_snap_id_oneshot(self, snap_id):
        """Schreibt einen Bibliothek-Snap einmalig in den Programmer (ohne Restore)."""
        if snap_id is None:
            return
        try:
            from src.core.engine.snap_library import get_snap_library
            from src.core.app_state import get_state
            snap = get_snap_library().get(int(snap_id))
            if snap is None:
                return
            state = get_state()
            for fid, attrs in snap.values.items():
                for attr, val in attrs.items():
                    state.set_programmer_value(int(fid), attr, int(val))
        except Exception as e:
            print(f"[VCButton] oneshot snap error: {e}")

    def _trigger_primary(self, press: bool):
        if press:
            try:
                from .vc_frame import VCFrame
                p = self.parent()
                while p is not None:
                    if isinstance(p, VCFrame) and p.is_solo():
                        p.on_child_activated(self)
                        break
                    p = p.parent()
            except Exception:
                pass

        if self.action == ButtonAction.POPUP_TOGGLE:
            # VCB-48: reine Oberflaechen-Aktion, kein AppState noetig.
            if press:
                self._popup_umschalten()
            return

        from src.core.app_state import get_state
        state = get_state()

        if self.action == ButtonAction.BLACKOUT:
            if self.has_blackout_target():
                # VCB-11: nur die Ziel-Geraete dunkel, der Rest laeuft weiter.
                if press:
                    ziele, verloren = self._blackout_pruefen()
                    state.set_target_blackout(id(self), self.blackout_fids, ziele)
                    self._blackout_anzeige_veraltet()
                    if verloren:
                        # VCB-42: nicht still ins Leere schalten.
                        self._show_status(
                            "Blackout-Ziel verloren: "
                            + ", ".join(self._blackout_ziel_text(g) for g in verloren)
                            + " — die Taste schaltet dafür nichts. Ziel neu wählen.")
                else:
                    state.clear_target_blackout(id(self))
            else:
                # VCB-43: HALTEN auf einem eigenen Platz — Loslassen nimmt nur
                # zurueck, was diese Taste gesetzt hat. Steht der Blackout am
                # Pult oder haelt ihn eine andere Taste, bleibt es dunkel.
                state.output_manager.halte_blackout(id(self), bool(press))
            return

        if self.action == ButtonAction.BILDSCHIRM_SCHWARZ:
            # VJ-1f: nur die Bildschirm-Ausgabe; eigener Halter je Taste (wie
            # VCB-43) — Loslassen/Ausrasten nimmt nur das eigene Schwarz zurueck.
            slot = id(self)
            if self.bildschirm_modus == "flash":
                state.vj_schwarz_halten(slot, bool(press), self.bildschirm_fids)
            elif press:
                state.vj_schwarz_halten(slot, not state.vj_schwarz_gehalten(slot),
                                        self.bildschirm_fids)
            self.update()
            return

        if self.action in vj_aktionen():
            self._vj_taste(state, bool(press))
            self.update()
            return

        if self.action == ButtonAction.STOP_ALL:
            # STOP ALL = echter Panik-Knopf: BEIDE Laufwerke stoppen — die Playback-
            # Cuestacks (Executor) UND die FunctionManager-Funktionen (VC-getriggerte
            # Szenen/EFX/Programmer-Matrizen, die in FunctionManager._running_ids leben).
            # Frueher lief nur `playback_engine.stop_all()` (nur Cuestacks) → getoggelte
            # Szenen/Matrizen liefen weiter (Banner „Aktiver Effekt" + DMX blieben, bis
            # die Show neu geladen wurde). STOP_EFFECTS macht nur die FM-Hälfte;
            # STOP_ALL ist jetzt das Superset. (Der Programmer bleibt bewusst unberührt —
            # das ist CLEARs Aufgabe, kein Panik-Datenverlust.)
            if press:
                state.playback_engine.stop_all()
                try:
                    state.function_manager.stop_all()
                except Exception:
                    pass
            return

        if self.action == ButtonAction.STOP_EFFECTS:
            # F3: Effekte aus, aber Tempo/BPM bleiben (Pause / Effekt-Stop).
            if press:
                try:
                    state.function_manager.stop_all()
                except Exception:
                    pass
            return

        if self.action == ButtonAction.ALL_WHITE:
            # BUG-FBW Slice 2 (Davids Entscheidung 2026-08-02): der Knopf setzt
            # jetzt SELBST alle gepatchten Geraete weiss (Render-Schritt 4a³),
            # statt sich auf eine gebundene Szene zu verlassen. Vorher hiess es
            # „die Szene weiss das, nicht der Button" — und eine Szene aus einer
            # Zeit mit weniger Geraeten liess die spaeter dazugepatchten dunkel,
            # ohne Bindung passierte gar nichts.
            #
            # Eine gebundene Funktion laeuft WEITER mit: wer bewusst einen
            # Weiss-Look eingestellt hat (warmweisse PARs o. Ae.), behaelt ihn.
            # Die Ueberdeckung fuellt nur die Luecke — welche Geraete die Bindung
            # deckt, sagt ``function_coverage``; ist das nicht bestimmbar
            # (Matrix/EFX/Skript), deckt der Override sicherheitshalber alles ab.
            fids = self._all_function_ids()
            fm = state.function_manager
            if press:
                gedeckt = set()
                if fids:
                    try:
                        from src.core.engine.function_coverage import coverage_of_bindings
                        gedeckt = coverage_of_bindings(fids, fm.get) or set()
                    except Exception as e:
                        print(f"[VCButton] all-white coverage error: {e}")
                    for fid in fids:
                        fm.start(fid)
                state.set_all_white(True, exclude_fids=gedeckt)
            else:
                state.set_all_white(False)
                for fid in fids:
                    fm.stop(fid)
            return

        if self.action == ButtonAction.FREEZE:
            # BUG-FBW Slice 3 (Davids Entscheidung 2026-08-02): Freeze haelt jetzt
            # ALLES an, nicht mehr nur den Tempo-Bus. Der Renderer rechnet im
            # Freeze gar nicht mehr, der Output haelt seinen Stand
            # (AppState.set_freeze). Der Tempo-Bus wird dort mitgefroren, das
            # Bestandsverhalten bleibt also enthalten.
            if press:
                try:
                    state.set_freeze(not state.is_frozen())
                except Exception as e:
                    print(f"[VCButton] freeze error: {e}")
                self.update()
            return

        if self.action == ButtonAction.AUTO_SYNC:
            # Auto-Sync an/aus (Toggle): neu startende bus-gekoppelte Effekte uebernehmen
            # den gemeinsamen Beat-Raster-Ursprung -> phasengleicher Start, egal wann.
            if press:
                try:
                    from src.core.engine.tempo_bus import get_tempo_bus_manager
                    m = get_tempo_bus_manager()
                    m.set_auto_sync(not m.auto_sync)
                except Exception as e:
                    print(f"[VCButton] auto-sync toggle error: {e}")
                self.update()
            return

        if self.action == ButtonAction.LASER_ARM:
            # LAS-10: Netzwerk-Laser scharf/unscharf schalten (Toggle). Unscharf
            # blankt jede Streaming-Ausgabe (Safety-Ebene im LaserOutputManager).
            if press:
                try:
                    lo = state.ensure_laser_output()
                    lo.set_armed(not lo.armed)
                except Exception as e:
                    print(f"[VCButton] laser arm error: {e}")
                self.update()
            return

        if self.action == ButtonAction.LASER_ESTOP:
            # LAS-10: Laser-Not-Aus (Trigger) — sofort dunkel + entwaffnen.
            # LAS-31: derselbe EINE Weg wie Kopfleiste, Tastenkuerzel und
            # Laser-Seite (AppState.laser_notaus_ausloesen: verriegeln ->
            # unscharf -> Geraete-Verriegelung loesen). Die Taste loest nur aus.
            if press:
                try:
                    state.laser_notaus_ausloesen()
                except Exception as e:
                    print(f"[VCButton] laser estop error: {e}")
                self.update()
            return

        if self.action == ButtonAction.LASER_PATTERN:
            # LAS-18: gespeichertes Laser-Muster abrufen — schreibt die
            # Programmer-Werte der Palette (Musterauswahl/Bank/Farbe/…) auf die
            # damals aufgenommenen Laser. Auf DMX-Lasern (L2600) wirkt das direkt
            # über die normale Ausgabe (kein Arming nötig; das gilt nur für den
            # Netzwerk-Streamer).
            if press and self.laser_palette:
                try:
                    from src.core.engine.palette import (get_palette_manager,
                                                         PaletteType)
                    pal = get_palette_manager().find(self.laser_palette)
                    # NUR die aufgenommenen Fixtures ansteuern — niemals mit
                    # leerer Liste/None auf ALLE gepatchten Geräte ausweiten
                    # (apply_to_programmer würde bei [] / None sonst die
                    # generischen Palettenwerte über alle Fixtures streuen).
                    if (pal is not None and pal.type == PaletteType.LASER
                            and pal.fixture_values):
                        pal.apply_to_programmer(list(pal.fixture_values.keys()))
                except Exception as e:
                    print(f"[VCButton] laser pattern error: {e}")
            return

        if self.action == ButtonAction.SNAPSHOT:
            if press and self.snapshot_index is not None:
                self._apply_snapshot(self.snapshot_index)
            return

        if self.action == ButtonAction.LIBRARY_SNAP:
            if self.snap_mode == "flash":
                # Halten: beim Druck setzen, beim Loslassen zuruecknehmen.
                if press:
                    self._apply_library_snap()
                else:
                    self._restore_library_snap()
            elif self.snap_mode == "set":
                # Setzen: bleibt bestehen (kein Toggle/Restore).
                if press:
                    self._apply_library_snap()
                    self._snap_active = True
            else:  # "toggle"
                if press:
                    if self._snap_active:
                        self._restore_library_snap()
                        self._snap_active = False
                    else:
                        self._apply_library_snap()
                        self._snap_active = True
            return

        if self.action == ButtonAction.CLEAR:
            if press:
                try:
                    state.clear_programmer()
                except Exception:
                    pass
            return

        if self.action == ButtonAction.SELECT_GROUP:
            # F-24: Fixtures der Gruppe in den Programmer waehlen (Live-Auswahl per Pad).
            if press and self.group_name:
                try:
                    state.select_group_by_name(self.group_name)
                except Exception as e:
                    print(f"[VCButton] select group error: {e}")
            return

        if self.action == ButtonAction.TAP:
            if press:
                try:
                    from src.core.engine.bpm_manager import get_bpm_manager
                    get_bpm_manager().tap()
                except Exception:
                    pass
            return

        if self.action in (ButtonAction.TAP_BUS, ButtonAction.SYNC_BUS,
                           ButtonAction.ARM_BUS):
            # Tempo-Sync Phase 5: auf einen benannten Tempo-Bus wirken.
            if press:
                try:
                    from src.core.engine.tempo_bus import get_tempo_bus_manager
                    mgr = get_tempo_bus_manager()
                    if self.action == ButtonAction.ARM_BUS:
                        mgr.armed_bus_id = self.tempo_bus_id
                    else:
                        bus = mgr.resolve(self.tempo_bus_id)
                        if bus is not None:
                            if self.action == ButtonAction.TAP_BUS:
                                bus.tap()
                            else:
                                bus.sync(reset_downbeat=True)
                except Exception as e:
                    print(f"[VCButton] tempo-bus action error: {e}")
                self.update()
            return

        if self.action == ButtonAction.AUDIO_BPM:
            # BPM-16: ueber den SourceController (die eine Schaltstelle der
            # Quelle-Liste), nicht mehr ``use_audio_source`` direkt am Manager —
            # sonst blieben Liste, Capture und OS2L auf der alten Quelle stehen.
            if press:
                try:
                    from src.ui.bpm_source_controller import get_source_controller
                    get_source_controller().toggle_audio()
                except Exception as e:
                    print(f"[VCButton] audio-bpm toggle error: {e}")
                self.update()
            return

        if self.action in (ButtonAction.BPM_NUDGE_UP, ButtonAction.BPM_NUDGE_DOWN):
            # WP-8: Tempo manuell nachziehen (+/-1 BPM → MANUAL). Kein
            # per-Button-Schritt vorhanden, daher fester Default d = 1.0.
            if press:
                try:
                    from src.core.engine.bpm_manager import get_bpm_manager
                    d = 1.0 if self.action == ButtonAction.BPM_NUDGE_UP else -1.0
                    get_bpm_manager().nudge(d)
                except Exception as e:
                    print(f"[VCButton] bpm-nudge error: {e}")
            return

        if self.action == ButtonAction.BPM_MODE_TOGGLE:
            # WP-8: Betriebsart AUTO ↔ MANUAL umschalten.
            if press:
                try:
                    from src.core.engine.bpm_manager import get_bpm_manager, BpmMode
                    mgr = get_bpm_manager()
                    new_mode = BpmMode.MANUAL if mgr.mode == BpmMode.AUTO else BpmMode.AUTO
                    mgr.set_mode(new_mode)
                except Exception as e:
                    print(f"[VCButton] bpm-mode toggle error: {e}")
                self.update()
            return

        if self.action in (ButtonAction.MEDIA_PLAY_PAUSE, ButtonAction.MEDIA_NEXT,
                           ButtonAction.MEDIA_PREV):
            if press:
                try:
                    from src.core.audio.media_player import get_media_player
                    mp = get_media_player()
                    if self.action == ButtonAction.MEDIA_PLAY_PAUSE:
                        mp.toggle()
                    elif self.action == ButtonAction.MEDIA_NEXT:
                        mp.next()
                    else:
                        mp.prev()
                except Exception as e:
                    print(f"[VCButton] media action error: {e}")
            return

        if self.action == ButtonAction.EFFECT_ACTION:
            # Phase 6: Effekt-Aktion auf dem gebundenen / aktiven Effekt ausloesen.
            # Live-Bearbeitung: ohne feste function_id den Effekt aus dem Edit-Slot nehmen.
            if press:
                try:
                    from src.core.engine import effect_live
                    fids = self._all_function_ids()
                    if fids:
                        for fid in fids:
                            effect_live.do_action(self.effect_action_key, fid)
                        return
                    fid = None
                    if self.edit_slot:
                        fid = effect_live.get_edit_target(self.edit_slot)
                    effect_live.do_action(self.effect_action_key, fid)
                except Exception:
                    pass
            return

        if self.action in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH):
            fids = self._all_function_ids()
            if not fids:
                return
            fm = state.function_manager

            if self.action == ButtonAction.FUNCTION_TOGGLE:
                # Laeuft irgendein Gruppenmitglied, schaltet der naechste Druck
                # die komplette Gruppe aus. Nur eine komplett inaktive Gruppe
                # wird gemeinsam gestartet.
                if press:
                    if any(fm.is_running(fid) for fid in fids):
                        for fid in fids:
                            if fm.is_running(fid):
                                fm.stop(fid)
                    else:
                        self._start_function_group(state, fids)
            else:  # FUNCTION_FLASH
                if press:
                    self._start_function_group(state, fids)
                else:
                    for fid in fids:
                        fm.stop(fid)
            return

        if self.function_id is None:
            return
        slot = self.function_id
        executors = state.playback_engine.executors
        # VCB-08: negativer slot (z. B. aus korrupter Show) wuerde sonst executors[-1]
        # (den letzten Executor) treffen statt zu stoppen.
        if slot < 0 or slot >= len(executors):
            return
        ex = executors[slot]
        if self.action == ButtonAction.FLASH:
            ex.press_btn("flash") if press else ex.release_btn("flash")
        elif self.action == ButtonAction.TOGGLE and press:
            ex.press_btn("go")

    # ── Druck / Loslassen ─────────────────────────────────────────────────────

    def _taste(self, press: bool):
        """Der Weg eines Mausklicks im Bedien-Modus: Zustand setzen, ausloesen,
        neu zeichnen. WEB-08: als eigene Methode, damit die Fernausloesung
        (``vc_fernbedienung``) nachweislich DENSELBEN Weg nimmt und nicht eine
        vierte Abschrift davon pflegt."""
        self._pressed = bool(press)
        self._trigger(bool(press))
        self.update()

    def fern_taste(self, press: bool) -> bool:
        """WEB-08: Druck/Loslassen aus der Ferne. Wie die Maus, mit einer
        Abweichung: ein wiederholter Druck auf eine schon gedrueckte Taste (und
        ein Loslassen ohne Druck) tut nichts. Ein doppelt angekommener Befehl
        schaltete ein Toggle sonst sofort wieder aus. Kein Long-Press — der
        oeffnet einen Editor am Pult. Rueckgabe: True, wenn ausgeloest wurde."""
        press = bool(press)
        if press == bool(self._pressed):
            return False
        self._taste(press)
        return True

    def led_ziel(self) -> tuple[int, int] | None:
        """MIDI-18: ``(kanal, note)`` fuer die LED-Rueckmeldung ans Pult —
        nur mit Haken, Note-Bindung und festem Kanal, sonst ``None``."""
        if not self.midi_led or self.midi_type != "note_on":
            return None
        try:
            kanal, note = int(self.midi_ch), int(self.midi_data1)
        except (TypeError, ValueError):
            return None
        if not (1 <= kanal <= 16 and 0 <= note <= 127):
            return None
        return kanal, note

    def _led_anmelden(self) -> None:
        """MIDI-18: der Canvas Bescheid geben, dass es (wieder) eine Taste mit
        LED-Rueckmeldung geben kann — sie startet dann ihren Abgleich."""
        canvas = self._find_canvas()
        fn = getattr(canvas, "led_rueckmeldung_pruefen", None)
        if callable(fn):
            fn()

    def leuchtet(self) -> bool:
        """WEB-08: „ist diese Taste gerade an?" — dieselbe Summe, aus der
        ``paintEvent`` sein ``lit`` bildet (gedrueckt, Snap-Toggle an, Musik-BPM
        an, Funktion laeuft, Aktionszustand). Fuer die Rueckmeldung ans Handy,
        ohne zu zeichnen."""
        if self._pressed:
            return True
        if self.action == ButtonAction.LIBRARY_SNAP and self._snap_active:
            return True
        if self.action == ButtonAction.AUDIO_BPM:
            try:
                from src.core.engine.bpm_manager import get_bpm_manager
                if get_bpm_manager().audio_active:
                    return True
            except Exception:
                pass
        return bool(self._function_running() or self._aktionszustand())

    # ── Mouse ─────────────────────────────────────────────────────────────────

    def mousePressEvent(self, event):
        if self._edit_mode:
            super().mousePressEvent(event)
            return
        if self._run_input_blocked():       # Display-only: Touch gesperrt
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._taste(True)
            self._maybe_arm_long_press()
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._edit_mode:
            super().mouseReleaseEvent(event)
            return
        self._lp_timer.stop()           # kurzer Tap -> Long-Press abbrechen
        if event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._taste(False)
        event.accept()

    # ── Live-Mini-Editor (Welle 4, O): Long-Press im Live-Modus ───────────────

    def _maybe_arm_long_press(self):
        """Startet den Long-Press-Timer, wenn dieser Button das Editor-Oeffnen
        erlaubt (pro-Button-Flag) UND einen Effekt steuert. Nur Toggle/Effekt-
        Aktion — bei FLASH wuerde Halten mit dem Flash kollidieren."""
        if (self.long_press_editor
                and self.action in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.EFFECT_ACTION)
                and self.live_effect_function_id() is not None):
            self._lp_timer.start()

    def _open_live_mini_editor(self):
        """Timer-Callback: oeffnet den nicht-modalen Deferred-Apply-Editor fuer den
        gebundenen Effekt (Werte werden erst beim Klick auf „Anwenden" gesendet)."""
        fid = self.live_effect_function_id()
        if fid is None:
            ids = self._all_function_ids()
            fid = ids[0] if ids else None
        if fid is None:
            return
        try:
            from .vc_live_editor import VCLiveEditor
            ed = VCLiveEditor(int(fid), self)
            self._live_editor = ed       # Referenz halten (nicht-modal)
            ed.show()
            ed.raise_()
        except Exception:
            pass

    def _binding_unresolved(self) -> bool:
        """True, wenn dieser Funktions-Button auf eine ID zeigt, die der
        FunctionManager nicht (mehr) kennt — eine tote Bindung (z. B. Effekt
        geloescht/neu angelegt, Button behaelt die alte ID). Quelle des roten
        „ungebunden"-Markers im paintEvent. Nur Toggle/Flash mit gesetzter ID;
        bei Lookup-Fehlern defensiv False (kein Fehlalarm beim Laden)."""
        if self.action not in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH,
                               ButtonAction.EFFECT_ACTION, ButtonAction.ALL_WHITE):
            return False
        fids = self._all_function_ids()
        if not fids:
            return False
        try:
            from src.core.app_state import get_state
            fm = get_state().function_manager
            return any(fm.get(fid) is None for fid in fids)
        except Exception:
            return False

    def _show_status(self, msg: str, ms: int = 4000):
        """Kurzer Hinweis fuer den Nutzer — bevorzugt in der Statusleiste des
        Hauptfensters, sonst (Popout/ohne Statusleiste) als Log. Best effort,
        nie eine Exception nach aussen."""
        try:
            win = self.window()
            sb = win.statusBar() if hasattr(win, "statusBar") else None
            if sb is not None:
                sb.showMessage(f"⚠ {msg}", ms)
                return
        except Exception:
            pass
        print(f"[vc_button] {msg}")

    def _function_running(self) -> bool:
        """True, wenn dieser Button eine Funktion steuert, die gerade laeuft.
        Quelle der On-Screen-Rueckmeldung (Toggle-Pad bleibt beleuchtet, solange
        sein Effekt laeuft). Die VC-View repaintet den Button bei jedem Wechsel
        des Laufzustands (UI-Thread-Timer)."""
        if self.action not in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH):
            return False
        fids = self._all_function_ids()
        if not fids:
            return False
        try:
            from src.core.app_state import get_state
            fm = get_state().function_manager
            return any(fm.is_running(fid) for fid in fids)
        except Exception:
            return False

    # ── Paint ─────────────────────────────────────────────────────────────────

    def _vj_taste(self, state, press: bool) -> None:
        """VJ-11: die VJ-Aktionen — nur ueber ``vc_anbindung`` (LiveSteuerung)."""
        from src.core.vj import vc_anbindung as VA
        A, halter = ButtonAction, id(self)
        try:
            if self.action == A.VJ_CLIP:
                VA.clip_taste(state, self.vj_platz, press, halter, self.vj_fids,
                              self.vj_bereiche, self.vj_sofort)
            elif self.action == A.VJ_LOOK:
                if press:
                    VA.look_taste(state, self.vj_spalte, self.vj_seite, self.vj_fids,
                                  self.vj_bereiche, self.vj_sofort)
            elif self.action == A.VJ_JETZT:
                if press:
                    VA.jetzt_taste(state, self.vj_fids)
            elif self.action == A.VJ_WEISS:
                VA.weiss_taste(state, press, halter, self.vj_fids, self.vj_bereiche)
            elif self.action == A.VJ_STOTTER:
                VA.stotter_taste(state, press, halter, self.vj_fids, self.vj_bereiche)
            elif self.action == A.VJ_PALETTE:
                if press and self.vj_palette:
                    VA.paletten_taste(state, self.vj_palette, self.vj_fids,
                                      self.vj_bereiche, self.vj_sofort)
        except Exception as e:
            from src.core.diagnose_log import melde_still
            melde_still("vc.vj_taste", e)

    def _aktionszustand(self) -> bool:
        """VCI-01: „ist der Zustand, den dieser Knopf schaltet, gerade AN?"

        ★ Als eigene Methode, nicht als Block in ``paintEvent`` — sonst ist die
        Aussage nur ueber das Zeichnen pruefbar, und ein `repaint()` auf einem
        elternlosen Widget reisst headless den Renderer mit (bei ENG-23 genau so
        passiert). Eine Anzeige-Regel gehoert dorthin, wo man sie befragen kann,
        ohne sie zu malen.
        """
        try:
            if self.action == ButtonAction.POPUP_TOGGLE:
                return self.popup_offen()    # VCB-48: offen = Taste leuchtet
            if self.action == ButtonAction.BILDSCHIRM_SCHWARZ:
                from src.core.app_state import get_state as _gs
                return _gs().vj_schwarz_gehalten(id(self))
            if self.action in (ButtonAction.VJ_WEISS, ButtonAction.VJ_STOTTER,
                               ButtonAction.VJ_CLIP):
                # VJ-11: leuchtet, solange die Taste haelt (Gate/Weiss/Stotter).
                from src.core.app_state import get_state as _gs
                from src.core.vj import vc_anbindung as _va
                art = {ButtonAction.VJ_WEISS: "weiss",
                       ButtonAction.VJ_STOTTER: "stotter"}.get(self.action, "gate")
                return _va.haelt(_gs(), art, id(self))
            if self.action == ButtonAction.FREEZE:
                # EINE Quelle: der globale Freeze-Zustand (er friert den Tempo-Bus
                # mit, die Anzeige darf also nicht mehr am Bus haengen).
                from src.core.app_state import get_state as _gs
                return bool(_gs().is_frozen())
            elif (self.action == ButtonAction.EFFECT_ACTION
                  and self.effect_action_key in ("freeze", "unfreeze",
                                                 "toggle_freeze", "toggleFreeze")):
                # ENG-23: dasselbe Recht wie der globale Freeze (VCI-01). Ein
                # eingefrorener Effekt sieht sonst aus wie ein langsamer — und
                # der Bediener sucht den Fehler im Rig. Gezeigt wird der Zustand
                # des GEBUNDENEN Effekts; bei mehreren gilt „einer reicht",
                # damit ein noch stehender Effekt nicht unsichtbar bleibt.
                from src.core.engine.function_manager import get_function_manager
                _fm = get_function_manager()
                return any(
                    bool(getattr(_fm.get(_fid), "_frozen", False))
                    for _fid in self._all_function_ids())
            elif self.action == ButtonAction.AUTO_SYNC:
                from src.core.engine.tempo_bus import get_tempo_bus_manager
                return bool(get_tempo_bus_manager().auto_sync)
            elif self.action == ButtonAction.BPM_MODE_TOGGLE:
                from src.core.engine.bpm_manager import get_bpm_manager, BpmMode
                return bool(get_bpm_manager().mode == BpmMode.MANUAL)
            elif self.action == ButtonAction.LASER_ARM:
                # LAS-10: scharfer Laser bekommt denselben prominenten Aktiv-
                # Zustand wie Freeze/Auto-Sync (Safety-Sichtbarkeit).
                from src.core.app_state import get_state
                lo = getattr(get_state(), "_laser_output", None)
                return bool(lo is not None and lo.armed)
        except Exception:
            return False
        return False

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        # "lit" = gedrueckt ODER ein Bibliothek-Snap-Toggle ist aktiv (bleibt an).
        snap_on = (self.action == ButtonAction.LIBRARY_SNAP and self._snap_active)
        audio_on = False
        if self.action == ButtonAction.AUDIO_BPM:
            try:
                from src.core.engine.bpm_manager import get_bpm_manager
                audio_on = get_bpm_manager().audio_active
            except Exception:
                audio_on = False
        action_on = self._aktionszustand()
        # Laufzustand der gebundenen Funktion: ein Toggle-Pad bleibt „an", solange
        # sein Effekt laeuft — nicht nur waehrend des Drucks. Sonst sah es aus, als
        # liefe nichts mehr, obwohl die Geraete sich noch bewegten (Anzeige-Desync).
        func_on = self._function_running()
        lit = self._pressed or snap_on or audio_on or func_on or action_on
        # 3D-/Haptik-Optik: plastische Taste (Verlauf + Bevel + Tiefe), die beim
        # Druck sichtbar einsinkt und aktiv leuchtet. ``face`` = obere Sichtflaeche;
        # Text/Zustands-Rahmen sitzen darauf und wandern beim Druck mit (haptisch).
        face = paint_button_surface(p, self.rect(), self._bg_color, self._pressed, lit)
        # AA fuer die runden Rahmen/Clips (der Helfer stellt seinen State zurueck).
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # VC-IMG: optionales Hintergrundbild/GIF auf die Face (unter Text/Badges).
        self._paint_bg_image(p, face)
        brect = face.adjusted(1, 1, -1, -1)
        br = VC_RADIUS - 1

        # Zustands-Rahmen — die FARBE traegt die Bedeutung (welcher Zustand aktiv):
        state_pen = None
        if self._pressed:
            state_pen = QPen(QColor("#ffe680"), 3)   # gerade gedrueckt (Maus/MIDI)
        elif func_on:
            state_pen = QPen(QColor("#3fb950"), 2)   # Funktion laeuft (Toggle aktiv)
        elif snap_on:
            state_pen = QPen(QColor("#58d68d"), 2)   # Snap-Toggle an
        elif audio_on:
            state_pen = QPen(QColor("#00d4ff"), 2)   # Musik-Modus (BPM vom Audio)
        elif action_on:
            state_pen = QPen(QColor("#ffb000"), 2)   # Tempo-Toggle (Freeze/Sync/Mode)
        if state_pen is not None:
            p.setPen(state_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(brect, br, br)

        # MIDI-Learn-Arm: orange Rahmen
        if self._midi_armed:
            p.setPen(QPen(QColor("#ff8800"), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(brect, br, br)

        p.setPen(self._fg_color)

        # Snapshot-Index anzeigen wenn Snapshot-Aktion
        display = self.caption
        if self.action == ButtonAction.SNAPSHOT and self.snapshot_index is not None:
            display += f"\n[Snap {self.snapshot_index + 1}]"

        # VC3D-03: Gobo-Icon und Farb-Badge liegen oben rechts. Ihre Geometrie
        # EINMAL bestimmen und die belegte rechte Spalte aus dem Text-Rechteck
        # aussparen — sonst laeuft umbrochener Text unter das Badge ("…arbwechs").
        _gpm = self._gobo_icon()
        _has_gobo = _gpm is not None and not _gpm.isNull()
        _badge = self._color_badge_colors()
        _badge_d = 16
        _right_inset = _badge_text_right_inset(
            _has_gobo, _gpm.width() if _has_gobo else 0, bool(_badge),
            face_w=float(face.width()), badge_d=_badge_d)
        text_rect = face.adjusted(0, 0, -_right_inset, 0) if _right_inset else face
        # ENG-37-B: Modify-Taste -> Zeichen der Betriebsart unten links. Die
        # Beschriftung weicht um die Zeichenhoehe nach oben aus (bleibt zentriert
        # im Rest), damit ein umbrochener Text nicht unter dem Zeichen landet.
        _modify = self._modify_arten()
        _mz_h = 16
        if _modify and face.height() >= 3 * _mz_h:
            text_rect = text_rect.adjusted(0, 0, 0, -(_mz_h + 2))
        # UI-138: Schrift/Text passend zum Textrechteck (je Taste zwischen-
        # gespeichert — gesucht wird nur bei neuem Text oder neuer Groesse).
        font, display, _tflags = self._beschriftung(text_rect, display)
        p.setFont(font)
        p.drawText(text_rect, _tflags, display)
        # UI-129: belegte Flaeche der Beschriftung (mit IHRER Schrift gemessen) —
        # das Live-Sternchen weicht ihr aus.
        _text_bb = (p.boundingRect(text_rect, _tflags, display)
                    if display else None)

        # Gobo-Icon (oben rechts), wenn dieser Button einen Gobo setzt.
        if _has_gobo:
            p.drawPixmap(self.width() - _gpm.width() - 4, 4, _gpm)

        # Farb-Vorschau-Badge (oben rechts): kleiner Kreis in der aktuellen
        # Effekt-/Snap-Farbe. Mehrere Farben (Farbwechsel) => der Kreis wechselt
        # zyklisch durch (Timer). Liegt schon ein Gobo oben rechts, wird das Badge
        # darunter gestapelt, damit beide sichtbar bleiben.
        if _badge:
            d = _badge_d
            bx = self.width() - d - 4
            by = 4
            if _has_gobo:
                by = 4 + _gpm.height() + 2
            idx = self._badge_index if self._badge_index < len(_badge) else 0
            cur = _badge[idx]
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(QPen(QColor(0, 0, 0, 170), 1))   # dunkler Ring → helle Farben sichtbar
            p.setBrush(cur)
            p.drawEllipse(bx, by, d, d)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        # Farbbalken je nach Aktion — als Streifen am UNTEREN Rand der Taste, auf
        # die runde Face-Form geclippt (bleibt so Teil des Pads statt ueber den
        # 3D-Rand/die Ecken zu laufen) und wandert beim Druck mit der Taste mit.
        bar_color = None
        if self.action == ButtonAction.FLASH:
            bar_color = QColor("#ff8800")
        elif self.action in (ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH):
            bar_color = QColor("#3fb950")
        elif self.action == ButtonAction.BLACKOUT:
            bar_color = QColor("#ff2222")
        elif self.action == ButtonAction.LASER_ESTOP:
            bar_color = QColor("#ff2222")
        elif self.action == ButtonAction.BILDSCHIRM_SCHWARZ:
            bar_color = QColor("#3a6cff")      # VJ-1f: Bildschirm-Familie
        elif self.action in vj_aktionen():
            bar_color = QColor("#3a6cff")      # VJ-11: Bildschirm-Familie
        elif self.action == ButtonAction.LASER_PATTERN:
            # LAS-18: Laser-Muster-Abruf = gedämpftes Lila (Laser-Familie).
            bar_color = QColor("#a371f7")
        elif self.action == ButtonAction.LASER_ARM:
            # Scharf = leuchtend lila (Laser-Farbe), unscharf = gedämpft.
            armed = False
            try:
                from src.core.app_state import get_state
                lo = getattr(get_state(), "_laser_output", None)
                armed = bool(lo is not None and lo.armed)
            except Exception:
                armed = False
            bar_color = QColor("#cc55ff") if armed else QColor("#4a2a5a")
        elif self.action == ButtonAction.SNAPSHOT:
            bar_color = QColor("#ffd700")
        elif self.action == ButtonAction.LIBRARY_SNAP:
            # Farbbalken in der Snap-Farbe (Bibliothek-Look auf einen Blick).
            bar_color = self._snap_swatch_color() or QColor("#b388ff")
        elif self.action == ButtonAction.AUDIO_BPM:
            bar_color = QColor("#00d4ff")
        elif self.action in (ButtonAction.MEDIA_PLAY_PAUSE, ButtonAction.MEDIA_NEXT,
                             ButtonAction.MEDIA_PREV):
            bar_color = QColor("#ff5fb0")
        if bar_color is not None:
            clip = QPainterPath()
            clip.addRoundedRect(face, VC_RADIUS, VC_RADIUS)
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setClipPath(clip)
            bh = 4.0
            p.fillRect(QRectF(face.left(), face.bottom() - bh, face.width(), bh), bar_color)
            p.restore()

        # ENG-37-B: Zeichen der Modify-Betriebsart unten links, ueber dem
        # Aktions-Streifen (4 px) — oben rechts gehoert Farb-Badge/Gobo.
        self._modify_zeichen_rect = None
        if _modify:
            from src.ui.widgets.modify_zeichen import zeichne_modify_zeichen
            _mx, _my = int(face.left()) + 4, int(face.bottom()) - 4 - 2 - _mz_h
            _mw = zeichne_modify_zeichen(p, _mx, _my, _modify, _mz_h)
            self._modify_zeichen_rect = QRect(_mx, _my, _mw, _mz_h)

        # MIDI-Bindung-Indikator oben rechts
        if self.midi_data1 >= 0:
            p.fillRect(self.width() - 8, 0, 8, 8, QColor("#00aaff"))

        # Tastatur-Bindung: Taste klein oben links anzeigen (⌨ + Sequenz);
        # rückt nach rechts, wenn der Multi-Action-Indikator dort sitzt.
        if self.key_binding:
            kx = 16 if self.actions else 2
            p.setPen(QColor("#9acbff"))
            p.setFont(QFont("Segoe UI", 6))
            p.drawText(QRect(kx, 0, self.width() - kx - 10, 10),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"⌨{self.key_binding}")

        # Tote Bindung: zeigt der Button auf eine nicht (mehr) existierende
        # Funktions-ID, einen roten gestrichelten Rahmen + ⚠ zeichnen, damit der
        # Klick nicht still ins Leere geht (statt frustfreiem "passiert nichts").
        tot = self._binding_unresolved()
        # VCB-42: derselbe Marker fuer ein verlorenes Blackout-Ziel — die Taste
        # schaltet dann (fuer diese Gruppe) nichts.
        bo_verloren = [] if tot else self._blackout_verloren_anzeige()
        if not bo_verloren and self._bo_tip_gesetzt:
            self._bo_tip_gesetzt = False
            self.setToolTip("")
        if tot or bo_verloren:
            pen = QPen(QColor("#ff5555"), 2)
            pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.drawRoundedRect(brect, br, br)
            p.setPen(QColor("#ff5555"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            p.drawText(self.rect().adjusted(0, 2, -4, 0),
                       Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight, "⚠")
            if tot:
                self.setToolTip(f"Funktion #{self.function_id} nicht gefunden — "
                                f"tote Bindung. Funktion neu zuweisen.")
            else:
                self._bo_tip_gesetzt = True
                self.setToolTip(
                    "Blackout-Ziel verloren: " + ", ".join(bo_verloren)
                    + " — gelöscht oder aus einer anderen Show. Die Taste schaltet "
                      "dafür nichts (kein globaler Blackout). Ziel im Dialog neu wählen.")

        # BTN-01: Multi-Action-Indikator oben links (Anzahl Zusatz-Aktionen)
        if self.actions:
            p.fillRect(0, 0, 14, 10, QColor("#b388ff"))
            p.setPen(QColor("#000000"))
            p.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            p.drawText(QRect(0, 0, 14, 10), Qt.AlignmentFlag.AlignCenter, f"+{len(self.actions)}")

        # UI-129: Sternchen oben links, wenn die eigene Funktion live bearbeitet
        # ist. Oben rechts gehoeren MIDI-Punkt/Gobo/Farb-Badge/⚠, unten links das
        # Modify-Zeichen. Belegen Tasten-Kuerzel oder „+n" die Ecke, rutscht der
        # Stern darunter; trifft er die Beschriftung, weicht er nach unten rechts
        # (ueber den Aktions-Streifen) aus.
        self._live_stern_rect = None
        if self.live_stern_sichtbar():
            from src.ui.widgets.live_stern import (STERN_D, waehle_stern_rect,
                                                   zeichne_live_stern)
            d = STERN_D
            fx, fy = int(face.left()), int(face.top())
            oben_y = fy + 3 if not (self.actions or self.key_binding) else 12
            kandidaten = [
                QRect(fx + 3, oben_y, d, d),
                QRect(int(face.right()) - 3 - d, int(face.bottom()) - 4 - 2 - d, d, d),
            ]
            belegt = [_text_bb, self._modify_zeichen_rect]
            if self.key_binding:
                belegt.append(QRect(16 if self.actions else 2, 0,
                                    max(0, self.width() - 26), 10))
            self._live_stern_rect = waehle_stern_rect(kandidaten, belegt)
            zeichne_live_stern(p, self._live_stern_rect)

        p.end()

    # ── Properties dialog ────────────────────────────────────────────────────

    def _build_settings(self, host, live=False):
        """Baut alle Eigenschafts-Felder + Apply-/Sichtbarkeits-Logik EINMAL und gibt
        eine Struktur zurueck, aus der sowohl der modale Dialog (``_open_properties``)
        als auch das Inspector-Panel (``build_inspector_body``) ihr Layout
        zusammensetzen. ``live=True`` = jede Aenderung wird sofort angewendet
        (Inspector); ``live=False`` = erst beim OK (modaler Dialog)."""
        from PySide6.QtWidgets import QPushButton, QColorDialog
        from .target_list_editor import (TargetListEditor, SnapListEditor,
                                         BlackoutTargetEditor)

        cap = QLineEdit(self.caption)

        act = QComboBox()
        for a, lbl in BUTTON_ACTION_LABELS:
            act.addItem(lbl, a.value)        # Label sichtbar, Enum-Wert als Data
        for i in range(act.count()):
            if act.itemData(i) == self.action.value:
                act.setCurrentIndex(i)
                break

        # HAUPTWEG: Funktion/Chase nach NAME auswaehlen; Roh-ID/Slot liegt unter „Erweitert".
        slot = QLineEdit(str(self.function_id) if self.function_id is not None else "")
        slot.setToolTip("Roh-Function-ID bzw. Executor-Slot-Nummer (Aktion 'Executor'). "
                        "Normalerweise per Namen gewählt.")

        func_combo = QComboBox()
        func_combo.addItem("(per Erweitert / Roh-ID)", -1)
        self._populate_function_combo(func_combo)
        if self.function_id is not None:
            for i in range(func_combo.count()):
                if func_combo.itemData(i) == self.function_id:
                    func_combo.setCurrentIndex(i)
                    break
        extra_ids = QLineEdit(",".join(str(i) for i in self.function_ids))
        extra_ids.setToolTip("Weitere Funktions-IDs (Komma-getrennt) — Toggle/Flash "
                             "wirkt zusaetzlich auf diese Funktionen (als Gruppe).")

        target_editor = TargetListEditor(with_params=False, title="Schaltet mit")
        _t0 = ([int(self.function_id)] if self.function_id is not None else []) \
            + [int(i) for i in self.function_ids]
        target_editor.set_targets(_t0)
        target_editor.setToolTip("Funktionen/Effekte, die dieser Button schaltet — "
                                 "per Dropdown auswählen, mit ✕ entfernen, „+\" hinzufügen.")

        _namen_sync = {"aktiv": False}

        def _namenswahl(_i=None):
            # VCB-35 (b): die Namenswahl unter „Erweitert" traegt sich sichtbar in
            # „Ziele" ein (eine Quelle der Wahrheit). Sonst setzte sie nur das
            # Roh-ID-Feld, und apply() band Umschalten/Flash/Effekt-Aktion/„Alle
            # Weiss" an die LEERE Ziel-Liste -> Knopf ungebunden, ohne Meldung.
            fid = func_combo.currentData()
            if fid is None or fid < 0:
                return
            fid = int(fid)
            ids = target_editor.ids()
            if not ids or ids[0] != fid:
                # gewaehlte Funktion wird Haupt-Ziel (wie function_id): ersetzt das
                # bisherige erste Ziel, weitere bleiben (ohne Doppel).
                _namen_sync["aktiv"] = True
                try:
                    target_editor.set_targets([fid] + [i for i in ids[1:] if i != fid])
                finally:
                    _namen_sync["aktiv"] = False
            slot.setText(str(fid))

        def _ziele_zur_namenswahl():
            # VCB-35: Rueckrichtung — die Namens-Combo zeigt immer das Haupt-Ziel
            # (sonst stand nach Leeren/Aendern von „Ziele" ein veralteter Name da,
            # und dieselbe Wahl erneut loeste kein Signal aus).
            if _namen_sync["aktiv"]:
                return
            ids = target_editor.ids()
            idx = func_combo.findData(ids[0]) if ids else 0
            func_combo.blockSignals(True)
            func_combo.setCurrentIndex(idx if idx >= 0 else 0)
            func_combo.blockSignals(False)

        func_combo.currentIndexChanged.connect(_namenswahl)
        target_editor.changed.connect(_ziele_zur_namenswahl)

        snap_combo = QComboBox()
        snap_combo.addItem("(keiner)", -1)
        self._populate_snapshot_combo(snap_combo)
        if self.snapshot_index is not None:
            for i in range(snap_combo.count()):
                if snap_combo.itemData(i) == self.snapshot_index:
                    snap_combo.setCurrentIndex(i)
                    break

        # Bibliothek-Snap (Aktion = LibrarySnap): der SnapListEditor verwaltet
        # Einzel- UND Mehrfach-Snaps; die fruehere, immer unsichtbare Einzel-Combo
        # (lib_combo) entfaellt (Audit-Bug: Einzel-Snap war nicht mehr waehlbar).
        snap_editor = SnapListEditor(title="Schaltet Snaps")
        snap_editor.set_targets(self._all_snap_ids())
        snap_editor.setToolTip("Bibliothek-Snaps/Looks, die dieser Button gemeinsam "
                               "setzt, flasht oder toggelt. Auch fuer einen einzelnen "
                               "Snap. Ideal fuer mehrere Strobe-Snaps verschiedener Gruppen.")

        snap_mode_combo = QComboBox()
        _SNAP_MODES = [("toggle", "Umschalten (an/aus)"),
                       ("set", "Setzen (bleibt)"),
                       ("flash", "Halten (nur gedrückt)")]
        for key, label in _SNAP_MODES:
            snap_mode_combo.addItem(label, key)
        for i, (key, _l) in enumerate(_SNAP_MODES):
            if key == self.snap_mode:
                snap_mode_combo.setCurrentIndex(i)
                break

        # VCB-46: Haken je Snap-Taste — steht direkt beim Tasten-Modus.
        snap_dim_ovr_cb = QCheckBox("übersteuert laufende Dimmer-Effekte")
        snap_dim_ovr_cb.setChecked(bool(getattr(self, "snap_dimmer_override", False)))
        snap_dim_ovr_cb.setToolTip(
            "Aus (Vorgabe): Treibt ein laufender Effekt den Dimmer einer Lampe, "
            "behält er ihn — der Dimmer-Wert dieses Snaps wird dort übergangen.\n"
            "An: Solange die Taste aktiv ist, gewinnt der Dimmer-Wert des Snaps an "
            "seinen Lampen gegen laufende Dimmer-Effekte (Blinder, Strobe Weiß). "
            "Danach läuft der Effekt weiter.\n"
            "Betrifft nur den Dimmer von Lampen mit eigenem Dimmer-Kanal — Farbe "
            "bleibt unberührt. Master, Gruppen-Fader, Blackout und NOT-AUS "
            "behalten das letzte Wort.")

        eff_action_combo = QComboBox()
        _eff_keys: list[str] = []
        for _k, _lbl in EFFECT_ACTION_LABELS:
            eff_action_combo.addItem(_lbl, _k)
            _eff_keys.append(_k)
        try:
            from src.core.engine import effect_live
            for _k, _lbl in effect_live.list_actions(self.function_id):
                if _k not in _eff_keys:
                    eff_action_combo.addItem(f"{_lbl}  ({_k})", _k)
                    _eff_keys.append(_k)
        except Exception:
            pass
        if self.effect_action_key not in _eff_keys:   # gespeicherten Key erhalten
            eff_action_combo.addItem(self.effect_action_key, self.effect_action_key)
            _eff_keys.append(self.effect_action_key)
        for i in range(eff_action_combo.count()):
            if eff_action_combo.itemData(i) == self.effect_action_key:
                eff_action_combo.setCurrentIndex(i)
                break
        eff_action_combo.setToolTip("Welche Live-Aktion der gebundene Effekt ausführt.")

        group_combo = QComboBox()
        group_combo.setEditable(True)
        group_combo.addItem("")
        try:
            from sqlalchemy import select
            from src.core.database.models import FixtureGroup
            from src.core.app_state import get_state as _gs
            with _gs()._session() as _s:
                for _gn in _s.execute(select(FixtureGroup.name)).scalars().all():
                    group_combo.addItem(_gn)
        except Exception:
            pass
        group_combo.setCurrentText(self.group_name or "")
        group_combo.setToolTip("Fixture-Gruppe für Aktion = SelectGroup.")

        # VCB-11: Ziel der Blackout-Taste — Geraete und/oder Gruppen; leer = global.
        blackout_editor = BlackoutTargetEditor(title="Blackout-Ziel")
        self._blackout_editor_fuellen(blackout_editor)
        blackout_editor.setToolTip(
            "Leer = globaler Blackout. Mit Ziel schaltet die Taste NUR diese Geräte/"
            "Gruppen dunkel (Dimmer/Farbe auf 0, Pan/Tilt/Gobo bleiben); der Rest "
            "läuft weiter. Gruppen werden beim Drücken aufgelöst.")

        # VCB-48: Ziel der Pop-up-Taste — die Pop-up-Felder der Konsole nach
        # Namen, gespeichert wird ihre Kennung.
        from . import vc_popup as _vp
        popup_combo = QComboBox()
        popup_combo.addItem("(kein Pop-up-Feld)", "")
        for _f in _vp.alle_popups(self._find_canvas()):
            popup_combo.addItem(_f.caption or "(ohne Namen)", _f.popup_id)
        if self.popup_target and popup_combo.findData(self.popup_target) < 0:
            popup_combo.addItem("(Feld nicht gefunden)", self.popup_target)
        popup_combo.setCurrentIndex(max(0, popup_combo.findData(self.popup_target)))
        popup_combo.setToolTip(
            "Welches Pop-up-Feld diese Taste öffnet und wieder schließt. Ein Rahmen "
            "wird in seinen Einstellungen zum Pop-up-Feld.")

        # VJ-1f: „Bildschirm schwarz“ — Ziel (alle oder ein Bildschirm) und Modus.
        bs_ziel_combo = QComboBox()
        bs_ziel_combo.addItem("Alle Bildschirme", -1)
        try:
            from src.core.app_state import get_state as _gs_bs
            from src.core.vj.bildschirm_profil import ist_bildschirm as _ist_bs
            for _fx in _gs_bs().get_patched_fixtures():
                if _ist_bs(_fx):
                    bs_ziel_combo.addItem(
                        f"{getattr(_fx, 'label', '') or 'Bildschirm'} (#{_fx.fid})",
                        int(_fx.fid))
        except Exception:
            pass
        _bs_ist = self.bildschirm_fids[0] if self.bildschirm_fids else -1
        if _bs_ist != -1 and bs_ziel_combo.findData(_bs_ist) < 0:
            bs_ziel_combo.addItem(f"(Bildschirm #{_bs_ist} nicht gepatcht)", _bs_ist)
        bs_ziel_combo.setCurrentIndex(max(0, bs_ziel_combo.findData(_bs_ist)))
        bs_ziel_combo.setToolTip(
            "Welcher Bildschirm schwarz wird. „Alle Bildschirme“ wirkt auch auf "
            "später gepatchte. DMX-Lampen bleiben unberührt.")
        bs_modus_combo = QComboBox()
        for _k, _lbl in BILDSCHIRM_MODI:
            bs_modus_combo.addItem(_lbl, _k)
        bs_modus_combo.setCurrentIndex(max(0, bs_modus_combo.findData(self.bildschirm_modus)))
        bs_modus_combo.setToolTip(
            "Einrasten: ein Druck schwarz, der nächste wieder an. "
            "Nur gehalten: schwarz, solange die Taste gedrückt ist.")

        # VJ-11: Ziel und Inhalt der VJ-Tasten.
        from src.core.vj import vc_anbindung as _VA
        vj_ziel_combo = QComboBox()
        for _i in range(bs_ziel_combo.count()):
            vj_ziel_combo.addItem(bs_ziel_combo.itemText(_i), bs_ziel_combo.itemData(_i))
        _vj_ist = self.vj_fids[0] if self.vj_fids else -1
        if _vj_ist != -1 and vj_ziel_combo.findData(_vj_ist) < 0:
            vj_ziel_combo.addItem(f"(Bildschirm #{_vj_ist} nicht gepatcht)", _vj_ist)
        vj_ziel_combo.setCurrentIndex(max(0, vj_ziel_combo.findData(_vj_ist)))
        vj_ziel_combo.setToolTip("Welcher Bildschirm (im Clip-Modus). „Alle "
                                 "Bildschirme“ wirkt auf alle gemeinsam.")
        vj_bereiche_edit = QLineEdit(_VA.bereiche_als_text(self.vj_bereiche))
        vj_bereiche_edit.setPlaceholderText("leer = alle Bereiche, z. B. 1, 3")
        vj_bereiche_edit.setToolTip("Bereiche B1 … Bn des Bildschirms, mit Komma "
                                    "getrennt. Leer = alle Bereiche.")
        vj_platz_spin = QSpinBox()
        vj_platz_spin.setRange(1, 999)
        vj_platz_spin.setValue(max(1, int(self.vj_platz)))
        vj_platz_spin.setToolTip(
            "Platz der Clip-Bank. Normaler Clip: startet auf dem nächsten Fangpunkt; "
            "Toggle: nochmal drücken stoppt; Gate: läuft nur, solange gedrückt.")
        vj_spalte_spin = QSpinBox()
        vj_spalte_spin.setRange(1, 6)
        vj_spalte_spin.setValue(max(0, int(self.vj_spalte)) + 1)
        vj_spalte_spin.setToolTip("Look-Spalte des Visual Deck (Clip + Overlay).")
        vj_seite_spin = QSpinBox()
        vj_seite_spin.setRange(1, 99)
        vj_seite_spin.setValue(max(0, int(self.vj_seite)) + 1)
        vj_seite_spin.setToolTip("Deck-Seite (je Seite sechs Looks).")
        vj_sofort_cb = QCheckBox("sofort (⚡ Jetzt statt Fang)")
        vj_sofort_cb.setChecked(bool(self.vj_sofort))
        vj_sofort_cb.setToolTip("Aus: der Wechsel wartet auf den Fangpunkt "
                                "(Countdown). An: schaltet sofort.")
        # VJ-19: Auswahl der Bildschirm-Palette (PaletteType.SCREEN).
        vj_palette_combo = QComboBox()
        vj_palette_combo.setEditable(True)
        vj_palette_combo.addItem("")
        try:
            from src.core.vj import paletten as _vjp
            for _p in _vjp.liste():
                vj_palette_combo.addItem(getattr(_p, "name", "") or "")
        except Exception:
            pass
        vj_palette_combo.setCurrentText(self.vj_palette or "")
        vj_palette_combo.setToolTip(
            "Bildschirm-Palette (im Programmer-Reiter „Bildschirm“ oder im "
            "Visual Deck gespeichert). Schreibt nur Programmer-Werte der "
            "gewählten Bereiche — nie den Master; fehlende Kanäle bleiben aus.")

        # LAS-18: Auswahl des Laser-Musters (PaletteType.LASER) für LASER_PATTERN.
        laser_pal_combo = QComboBox()
        laser_pal_combo.setEditable(True)
        laser_pal_combo.addItem("")
        try:
            from src.core.engine.palette import (get_palette_manager,
                                                 PaletteType)
            for _p in get_palette_manager().get_by_type(PaletteType.LASER):
                laser_pal_combo.addItem(getattr(_p, "name", "") or "")
        except Exception:
            pass
        laser_pal_combo.setCurrentText(self.laser_palette or "")
        laser_pal_combo.setToolTip(
            "Gespeichertes Laser-Muster (im Programmer per Muster-Speichern "
            "angelegt), das dieser Button abruft.")

        bus_combo = QComboBox()
        for _bid, _blbl in (("", "(aktiver/Default-Bus)"), ("A", "Bus A"),
                            ("B", "Bus B"), ("C", "Bus C"), ("D", "Bus D")):
            bus_combo.addItem(_blbl, _bid)
        for i in range(bus_combo.count()):
            if bus_combo.itemData(i) == self.tempo_bus_id:
                bus_combo.setCurrentIndex(i)
                break
        bus_combo.setToolTip("Auf welchen Tempo-Bus Tap/Sync/Scharfschalten wirkt.")

        edit_slot_edit = QLineEdit(self.edit_slot)
        edit_slot_edit.setToolTip("Live-Edit-Slot (Freitext, z. B. MH oder MX). Beim Start "
                                  "wird dieser Effekt das Bearbeitungsziel des Slots; Fader/"
                                  "Farb-Kacheln mit demselben Slot bearbeiten ihn (pro Quadrant).")

        exclusive_cb = QCheckBox("Andere Funktionen stoppen (nur diese aktiv)")
        exclusive_cb.setChecked(self.exclusive)
        exclusive_cb.setToolTip("Beim Start dieser Funktion alle anderen laufenden "
                                "Funktionen stoppen (Solo). Nur FUNCTION-Aktionen.")
        solo_fix_cb = QCheckBox("Andere Effekte auf denselben Geräten stoppen")
        solo_fix_cb.setChecked(self.solo_fixtures)
        solo_fix_cb.setToolTip("Beim Start nur die Effekte stoppen, die DIESELBEN "
                               "Strahler benutzen (auch aus einer anderen Bank) — der "
                               "neue Effekt löst den alten auf diesen Geräten ab. "
                               "Effekte auf anderen Geräten laufen weiter. "
                               "Nur FUNCTION-Aktionen.")
        clear_prog_cb = QCheckBox("Programmer vorher leeren")
        clear_prog_cb.setChecked(self.clear_programmer)
        clear_prog_cb.setToolTip("Vor dem Start den Programmer leeren — manuelle "
                                 "Farben/Snaps haben sonst Vorrang und überdecken den "
                                 "Effekt. Nur FUNCTION-Aktionen.")

        midi_type_combo = QComboBox()
        midi_type_combo.addItems(["note_on", "cc"])
        midi_type_combo.setCurrentText(self.midi_type)
        midi_ch_spin = QSpinBox()
        midi_ch_spin.setRange(0, 16)
        midi_ch_spin.setValue(self.midi_ch)
        midi_ch_spin.setSpecialValueText("Alle")
        midi_note_spin = QSpinBox()
        midi_note_spin.setRange(-1, 127)
        midi_note_spin.setValue(self.midi_data1)
        midi_note_spin.setSpecialValueText("keine")
        # MIDI-18: LED am Pult leuchten lassen
        midi_led_cb = QCheckBox("LED am Pult zeigt den Zustand")
        midi_led_cb.setChecked(bool(self.midi_led))
        midi_led_cb.setToolTip(
            "Leuchtet die Taste in LightOS, schickt LightOS dieselbe Note mit "
            "Wert 127 an das Pult, sonst 0 (Mackie Control, X-Touch). Nur bei "
            "MIDI-Typ note_on mit festem Kanal.")

        pad_style_combo = QComboBox()
        _PAD_STYLES = [("mirror", "Spiegel (Effekt-Farbe)"), ("solid", "Feste Farbe"),
                       ("pulse", "Pulsieren"), ("alternate", "Zwei Farben im Wechsel"),
                       ("wave", "Dauer-Welle")]
        for key, label in _PAD_STYLES:
            pad_style_combo.addItem(label, key)
        for i, (key, _l) in enumerate(_PAD_STYLES):
            if key == self.pad_style:
                pad_style_combo.setCurrentIndex(i)
                break

        _pad2 = {"rgb": tuple(self.pad_color2)}
        pad_color2_btn = QPushButton()

        def _refresh_pad2_btn():
            r, g, b = _pad2["rgb"]
            pad_color2_btn.setText(f"RGB {r},{g},{b}")
            pad_color2_btn.setStyleSheet(f"background-color: rgb({r},{g},{b}); color: #fff;")

        def _pick_pad2():
            r, g, b = _pad2["rgb"]
            c = QColorDialog.getColor(QColor(r, g, b), host, "Zweite Pad-Farbe")
            if c.isValid():
                _pad2["rgb"] = (c.red(), c.green(), c.blue())
                _refresh_pad2_btn()
                _live()

        _refresh_pad2_btn()
        pad_color2_btn.clicked.connect(_pick_pad2)
        pad_color2_btn.setToolTip("Zweite Farbe für Pad-Stil 'Zwei Farben im Wechsel'.")

        _edited = {"list": [dict(a) for a in self.actions]}
        actions_btn = QPushButton(f"Mehrfach-Aktionen… ({len(self.actions)})")

        def _edit_actions():
            from src.ui.widgets.multi_action_dialog import MultiActionDialog
            d2 = MultiActionDialog(_edited["list"], host)
            if d2.exec() == QDialog.DialogCode.Accepted:
                _edited["list"] = d2.get_actions()
                actions_btn.setText(f"Mehrfach-Aktionen… ({len(_edited['list'])})")
                _live()

        actions_btn.clicked.connect(_edit_actions)

        long_press_cb = QCheckBox("Lang drücken → Live-Einstellungen (erst Anwenden sendet)")
        long_press_cb.setChecked(self.long_press_editor)
        long_press_cb.setToolTip("Im Live-Modus den Button lange halten, um die Effekt-"
                                 "Parameter zu bearbeiten (deferred apply). Bei Flash sinnlos.")

        # ENG-39: gelbe Hinweiszeile, wenn eine andere Taste / ein Fader an
        # denselben Geraeten denselben Baustein steuert. Reine Auskunft. Sie
        # liest die Ziele aus den FELDERN (im Dialog ist noch nichts
        # uebernommen) und rechnet nur beim Oeffnen und bei Aenderungen.
        from src.ui.widgets.ueberschneidung_hinweis import (
            StartRegeln, UeberschneidungsHinweis)

        def _hinweis_ziele():
            if act.currentData() not in (ButtonAction.FUNCTION_TOGGLE.value,
                                         ButtonAction.FUNCTION_FLASH.value):
                return []
            return target_editor.ids()

        # ENG-41: die eigenen Tasten-Haken und der Live-Edit-Slot aus den Feldern.
        def _hinweis_regeln():
            return StartRegeln.aus(exclusive_cb.isChecked(),
                                   solo_fix_cb.isChecked(),
                                   edit_slot_edit.text())

        ueberschn_hinweis = UeberschneidungsHinweis(
            self, _hinweis_ziele, regeln_selbst=_hinweis_regeln)
        _hinweis_setzer = {"f": None}
        ueberschn_hinweis.sichtbar_setzen = (
            lambda an: _hinweis_setzer["f"](ueberschn_hinweis, an)
            if _hinweis_setzer["f"] is not None else None)
        target_editor.changed.connect(ueberschn_hinweis.veraltet)
        act.currentIndexChanged.connect(ueberschn_hinweis.veraltet)
        exclusive_cb.toggled.connect(ueberschn_hinweis.veraltet)
        solo_fix_cb.toggled.connect(ueberschn_hinweis.veraltet)
        edit_slot_edit.textChanged.connect(ueberschn_hinweis.veraltet)

        # ── Aktions-Konstanten (Sichtbarkeit) ──
        FT, FF = ButtonAction.FUNCTION_TOGGLE, ButtonAction.FUNCTION_FLASH
        EA, SG = ButtonAction.EFFECT_ACTION, ButtonAction.SELECT_GROUP
        LS, SN = ButtonAction.LIBRARY_SNAP, ButtonAction.SNAPSHOT
        TG, FL = ButtonAction.TOGGLE, ButtonAction.FLASH
        TB, SB, AB = ButtonAction.TAP_BUS, ButtonAction.SYNC_BUS, ButtonAction.ARM_BUS
        AW = ButtonAction.ALL_WHITE   # bindet die (hochpriore) Weiss-Szene wie ein Flash
        LP = ButtonAction.LASER_PATTERN   # LAS-18: Laser-Muster abrufen
        BO = ButtonAction.BLACKOUT        # VCB-11: Blackout mit optionalem Ziel
        PT = ButtonAction.POPUP_TOGGLE    # VCB-48: Pop-up-Feld öffnen/schließen
        BS = ButtonAction.BILDSCHIRM_SCHWARZ  # VJ-1f: Bildschirm schwarz
        VJC, VJL = ButtonAction.VJ_CLIP, ButtonAction.VJ_LOOK   # VJ-11
        VJ_ALLE = vj_aktionen()

        # VCB-44: ob ein Blackout OHNE Ziel ausdruecklich bestaetigt wurde
        # (Rueckfrage beim OK des Dialogs). ``apply`` liest es.
        blackout_entscheid: dict = {}

        def apply():
            self.caption = cap.text() or self.caption
            _neu = ButtonAction(act.currentData() or self.action.value)
            if _neu == PT and self.action != PT and _vp.popup_vorfahr(self) is not None:
                # VCB-48: keine Pop-up-Taste in einem Pop-up-Feld. Aktion bleibt,
                # die Auswahl springt zurueck, der Editor sagt warum.
                _vp.hinweis(self, _vp.HINWEIS_TASTE_IM_POPUP)
                _neu = self.action
                act.blockSignals(True)
                act.setCurrentIndex(max(0, act.findData(self.action.value)))
                act.blockSignals(False)
            self.action = _neu
            self.popup_target = (popup_combo.currentData() or "") if _neu == PT else ""
            # VJ-1f: ein gehaltenes Schwarz dieser Taste freigeben (Ziel/Modus/
            # Aktion koennten sich gerade geaendert haben), dann neu uebernehmen.
            _loese_bildschirm_schwarz(id(self))
            if _neu == BS:
                _bz = bs_ziel_combo.currentData()
                self.bildschirm_fids = [int(_bz)] if _bz not in (None, -1) else []
                self.bildschirm_modus = bs_modus_combo.currentData() or "latch"
            else:
                self.bildschirm_fids, self.bildschirm_modus = [], "latch"
            # VJ-11: gehaltenes Gate/Weiss/Stotter dieser Taste freigeben,
            # dann die Felder uebernehmen (andere Aktionen: Grundwerte).
            _loese_vj(id(self))
            if _neu in VJ_ALLE:
                _vz = vj_ziel_combo.currentData()
                self.vj_fids = [int(_vz)] if _vz not in (None, -1) else []
                self.vj_bereiche = _VA.bereiche_aus_text(vj_bereiche_edit.text())
                self.vj_platz = int(vj_platz_spin.value())
                self.vj_spalte = int(vj_spalte_spin.value()) - 1
                self.vj_seite = int(vj_seite_spin.value()) - 1
                self.vj_sofort = bool(vj_sofort_cb.isChecked())
                self.vj_palette = (vj_palette_combo.currentText().strip()
                                   if _neu == ButtonAction.VJ_PALETTE else "")
            else:
                self.vj_fids, self.vj_bereiche = [], []
                self.vj_platz, self.vj_spalte, self.vj_seite = 1, 0, 0
                self.vj_sofort = False
                self.vj_palette = ""
            try:
                _fid = int(slot.text())
                self.function_id = _fid if _fid >= 0 else None
            except ValueError:
                self.function_id = None
            _eids = []
            for part in extra_ids.text().split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    _eids.append(int(part))
                except ValueError:
                    pass
            self.function_ids = _eids
            # „Schaltet mit"-Liste ist die Quelle (nur Funktions-Aktionen); leer = ungebunden.
            # Die Namenswahl unter „Erweitert" traegt sich dort ein (VCB-35).
            if self.action in (FT, FF, EA, AW):
                _tids = target_editor.ids()
                self.function_id = _tids[0] if _tids else None
                self.function_ids = _tids[1:]
            snap_idx = snap_combo.currentData()
            self.snapshot_index = snap_idx if snap_idx >= 0 else None
            # VCB-31: snap_id/snap_ids zentral aus der Aktion ableiten — bei einem
            # Wechsel WEG von LIBRARY_SNAP wird snap_id jetzt geleert (vorher blieb
            # es als Phantom-ID stehen und wanderte in to_dict).
            _sids = snap_editor.ids() if self.action == LS else []
            self.snap_id, self.snap_ids = self._snap_binding_for_action(self.action, _sids)
            self.snap_mode = snap_mode_combo.currentData() or "toggle"
            # VCB-46: der Haken gehoert zur Snap-Taste; bei jeder anderen Aktion
            # faellt er weg (sonst wanderte ein unsichtbarer Haken in die Show).
            _haken_alt = bool(getattr(self, "snap_dimmer_override", False))
            self.snap_dimmer_override = (self.action == LS
                                         and snap_dim_ovr_cb.isChecked())
            self._snap_active = False
            # Codex-Review #1087: wie in ``from_dict`` auch die Anspruechen im
            # Snap-Register abmelden. Sonst blieb die (jetzt inaktive) Taste
            # oberster Halter, und ihre Dimmer-Uebersteuerung wirkte weiter.
            forget_snap_claims(self)
            self._snap_prev = {}
            dimmer_override_abgleich(
                halter=self if self.snap_dimmer_override and not _haken_alt
                else None)
            self.effect_action_key = eff_action_combo.currentData() or self.effect_action_key
            self.group_name = group_combo.currentText().strip()
            self.laser_palette = laser_pal_combo.currentText().strip()
            # VCB-11: Ziel nur bei BLACKOUT; ein gehaltener Teil-Blackout wird
            # freigegeben (Ziel/Aktion koennten sich gerade geaendert haben).
            self._release_target_blackout()
            if self.action == BO:
                # ★ VCB-44: eine Zeile, in der nichts gewaehlt ist, lieferte
                # „kein Ziel“ — und kein Ziel heisst GLOBALER Blackout. Die
                # Taste wurde so still vom gezielten zum globalen Blackout
                # (oder ein neues Ziel ging verloren). Ohne ausdrueckliches Ja
                # (Rueckfrage im Dialog, s. ``_blackout_leer_bestaetigt``)
                # bleibt das Ziel, wie es war.
                if blackout_editor.nur_leere_zeilen() and not blackout_entscheid.get("global_ok"):
                    self._show_status(
                        "Blackout-Ziel: leere Zeile — kein Gerät und keine "
                        "Gruppe gewählt. Das Ziel der Taste bleibt unverändert.")
                else:
                    self._blackout_ziel_aus_editor(blackout_editor)
            else:
                self.blackout_fids, self.blackout_groups = [], []
                self.blackout_group_ids, self.blackout_group_refs = [], {}
            self._blackout_anzeige_veraltet()
            self.edit_slot = edit_slot_edit.text().strip()
            self.tempo_bus_id = bus_combo.currentData() or ""
            self.midi_type = midi_type_combo.currentText()
            self.midi_ch = midi_ch_spin.value()
            self.midi_data1 = midi_note_spin.value()
            self.midi_led = bool(midi_led_cb.isChecked())     # MIDI-18
            self._led_anmelden()
            self.pad_style = pad_style_combo.currentData() or "mirror"
            self.pad_color2 = tuple(_pad2["rgb"])
            self.exclusive = exclusive_cb.isChecked()
            self.solo_fixtures = solo_fix_cb.isChecked()
            self.clear_programmer = clear_prog_cb.isChecked()
            self.long_press_editor = long_press_cb.isChecked()
            self.actions = _edited["list"]
            self.update()
            # ENG-41: offene Hinweiszeilen ANDERER Bedienelemente ziehen nach.
            from src.ui.widgets.ueberschneidung_hinweis import belegung_geaendert
            belegung_geaendert()

        def _live():
            if live:
                apply()

        def update_visibility(set_row_visible, set_section_visible=None):
            a = act.currentData()        # roher Enum-Wert (str)
            func_like = a in (FT, FF, EA, TG, FL, AW)
            target_editor.set_title("Aktion auf" if a == EA else "Schaltet mit")
            _hinweis_setzer["f"] = set_row_visible      # ENG-39
            rows = {
                target_editor:    a in (FT, FF, EA, AW),
                ueberschn_hinweis: ueberschn_hinweis.hat_hinweis(),
                snap_combo:       a == SN,
                snap_editor:      a == LS,
                snap_mode_combo:  a == LS,
                snap_dim_ovr_cb:  a == LS,
                eff_action_combo: a == EA,
                group_combo:      a == SG,
                blackout_editor:  a == BO,
                laser_pal_combo:  a == LP,
                popup_combo:      a == PT,
                bs_ziel_combo:    a == BS,
                bs_modus_combo:   a == BS,
                vj_ziel_combo:    a in VJ_ALLE,
                vj_bereiche_edit: a in VJ_ALLE and a != ButtonAction.VJ_JETZT,
                vj_platz_spin:    a == VJC,
                vj_spalte_spin:   a == VJL,
                vj_seite_spin:    a == VJL,
                vj_sofort_cb:     a in (VJC, VJL, ButtonAction.VJ_PALETTE),
                vj_palette_combo: a == ButtonAction.VJ_PALETTE,
                bus_combo:        a in (TB, SB, AB),
                edit_slot_edit:   a in (FT, FF, EA),
                exclusive_cb:     a in (FT, FF),
                solo_fix_cb:      a in (FT, FF),
                clear_prog_cb:    a in (FT, FF),
                long_press_cb:    a in (FT, EA),
                actions_btn:      True,
                pad_style_combo:  True,
                pad_color2_btn:   pad_style_combo.currentData() == "alternate",
                midi_type_combo:  True,
                midi_ch_spin:     True,
                midi_note_spin:   True,
                midi_led_cb:      True,
            }
            for widget, show in rows.items():
                set_row_visible(widget, bool(show))
            if set_section_visible is not None:
                set_section_visible("advanced", func_like)

        # Live-Modus: jede Aenderung sofort anwenden (Inspector-Panel).
        if live:
            cap.textChanged.connect(lambda *_: _live())
            act.currentIndexChanged.connect(lambda *_: _live())
            slot.textChanged.connect(lambda *_: _live())
            extra_ids.textChanged.connect(lambda *_: _live())
            func_combo.currentIndexChanged.connect(lambda *_: _live())
            target_editor.changed.connect(lambda *_: _live())
            snap_combo.currentIndexChanged.connect(lambda *_: _live())
            snap_editor.changed.connect(lambda *_: _live())
            snap_mode_combo.currentIndexChanged.connect(lambda *_: _live())
            snap_dim_ovr_cb.toggled.connect(lambda *_: _live())
            eff_action_combo.currentIndexChanged.connect(lambda *_: _live())
            group_combo.currentTextChanged.connect(lambda *_: _live())
            blackout_editor.changed.connect(lambda *_: _live())
            laser_pal_combo.currentTextChanged.connect(lambda *_: _live())
            popup_combo.currentIndexChanged.connect(lambda *_: _live())
            bs_ziel_combo.currentIndexChanged.connect(lambda *_: _live())
            bs_modus_combo.currentIndexChanged.connect(lambda *_: _live())
            vj_ziel_combo.currentIndexChanged.connect(lambda *_: _live())
            vj_bereiche_edit.textChanged.connect(lambda *_: _live())
            vj_platz_spin.valueChanged.connect(lambda *_: _live())
            vj_spalte_spin.valueChanged.connect(lambda *_: _live())
            vj_seite_spin.valueChanged.connect(lambda *_: _live())
            vj_sofort_cb.toggled.connect(lambda *_: _live())
            vj_palette_combo.currentTextChanged.connect(lambda *_: _live())
            bus_combo.currentIndexChanged.connect(lambda *_: _live())
            edit_slot_edit.textChanged.connect(lambda *_: _live())
            exclusive_cb.toggled.connect(lambda *_: _live())
            solo_fix_cb.toggled.connect(lambda *_: _live())
            clear_prog_cb.toggled.connect(lambda *_: _live())
            long_press_cb.toggled.connect(lambda *_: _live())
            midi_type_combo.currentIndexChanged.connect(lambda *_: _live())
            midi_ch_spin.valueChanged.connect(lambda *_: _live())
            midi_note_spin.valueChanged.connect(lambda *_: _live())
            midi_led_cb.toggled.connect(lambda *_: _live())
            pad_style_combo.currentIndexChanged.connect(lambda *_: _live())

        return {
            "apply": apply,
            "blackout_editor": blackout_editor,
            "blackout_entscheid": blackout_entscheid,
            "update_visibility": update_visibility,
            "action_combo": act,
            "popup_combo": popup_combo,
            "bs_ziel_combo": bs_ziel_combo,
            "bs_modus_combo": bs_modus_combo,
            "vj_ziel_combo": vj_ziel_combo,
            "vj_bereiche_edit": vj_bereiche_edit,
            "vj_platz_spin": vj_platz_spin,
            "vj_spalte_spin": vj_spalte_spin,
            "vj_seite_spin": vj_seite_spin,
            "vj_sofort_cb": vj_sofort_cb,
            "vj_palette_combo": vj_palette_combo,
            "pad_combo": pad_style_combo,
            "ueberschneidungs_hinweis": ueberschn_hinweis,
            "top": [("Beschriftung:", cap), ("Aktion:", act)],
            "sections": [
                ("target", "Ziel und Verhalten", False, "vc_button_sec_target", [
                    ("Ziele:", target_editor),
                    ("Snapshot:", snap_combo),
                    ("Snap-Ziele:", snap_editor),
                    ("Tasten-Modus (Snap):", snap_mode_combo),
                    ("Dimmer (Snap):", snap_dim_ovr_cb),
                    ("Effekt-Aktion:", eff_action_combo),
                    ("Gruppe (SelectGroup):", group_combo),
                    ("Blackout-Ziel:", blackout_editor),
                    ("Laser-Muster (Palette):", laser_pal_combo),
                    ("Pop-up-Feld:", popup_combo),
                    ("Bildschirm:", bs_ziel_combo),
                    ("Tasten-Modus (Bildschirm):", bs_modus_combo),
                    ("Bildschirm (VJ):", vj_ziel_combo),
                    ("Bereiche (VJ):", vj_bereiche_edit),
                    ("Clip-Platz:", vj_platz_spin),
                    ("Look-Spalte:", vj_spalte_spin),
                    ("Deck-Seite:", vj_seite_spin),
                    ("Zeitpunkt:", vj_sofort_cb),
                    ("Bildschirm-Palette:", vj_palette_combo),
                    ("Tempo-Bus:", bus_combo),
                    ("Live-Edit-Slot:", edit_slot_edit),
                    ("Exklusiv:", exclusive_cb),
                    ("Geräte-Solo:", solo_fix_cb),
                    ("Programmer leeren:", clear_prog_cb),
                    ("Long-Press:", long_press_cb),
                    ("Zusatz-Aktionen:", actions_btn),
                ]),
                ("apc", "APC-Pad", False, "vc_button_sec_apc", [
                    ("Pad-Stil:", pad_style_combo),
                    ("2. Pad-Farbe (Wechsel):", pad_color2_btn),
                ]),
                ("midi", "MIDI und Tastatur", True, "vc_button_sec_midi", [
                    ("MIDI-Typ:", midi_type_combo),
                    ("MIDI-Kanal (0=alle):", midi_ch_spin),
                    ("Note / CC (-1=keine):", midi_note_spin),
                    ("", midi_led_cb),
                ]),
                ("advanced", "Erweitert (Roh-ID / Executor-Slot)", True, "vc_button_advanced", [
                    ("Funktion / Chase (Name):", func_combo),
                    ("Executor-Slot / Function-ID:", slot),
                    ("Weitere Schalt-IDs:", extra_ids),
                ]),
            ],
        }

    def _open_properties(self):
        """Modaler Eigenschaften-Dialog (Fallback / Doppelklick ausserhalb des
        Inspector-Panels). Baut die Felder ueber ``_build_settings`` und legt sie als
        flaches Formular mit Sektions-Trennern + „Erweitert"-Klappbereich aus."""
        from PySide6.QtWidgets import QWidget as _QWidget, QVBoxLayout  # noqa: F401
        from src.ui.widgets.collapsible_section import CollapsibleSection
        dlg = QDialog(self)
        dlg.setWindowTitle("Button Einstellungen")
        form = QFormLayout(dlg)
        S = self._build_settings(dlg, live=False)

        for label, w in S["top"]:
            form.addRow(label, w)
        # ENG-39: der gelbe Hinweis steht gleich unter „Aktion“, ueber die
        # ganze Breite — nicht in einem Bereich, der zugeklappt sein kann.
        form.addRow(S["ueberschneidungs_hinweis"])

        adv_section = None
        for key, title, _collapsed, prefs, rows in S["sections"]:
            if key == "advanced":
                inner = _QWidget()
                inner_form = QFormLayout(inner)
                inner_form.setContentsMargins(0, 0, 0, 0)
                for label, w in rows:
                    inner_form.addRow(label, w)
                adv_section = CollapsibleSection(title, inner, collapsed=True, prefs_key=prefs)
                form.addRow(adv_section)
            else:
                form.addRow(QLabel(f"── {title} ──"))
                for label, w in rows:
                    form.addRow(label, w)

        def set_row_visible(w, show):
            try:
                form.setRowVisible(w, bool(show))
            except Exception:
                w.setVisible(bool(show))

        def set_section_visible(k, show):
            if k == "advanced" and adv_section is not None:
                try:
                    form.setRowVisible(adv_section, bool(show))
                except Exception:
                    adv_section.setVisible(bool(show))

        def refresh():
            S["update_visibility"](set_row_visible, set_section_visible)

        S["action_combo"].currentIndexChanged.connect(lambda _i: refresh())
        S["pad_combo"].currentIndexChanged.connect(lambda _i: refresh())
        refresh()

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                QDialogButtonBox.StandardButton.Cancel)
        def _ok():
            # VCB-48: Pop-up-Taste in einem Pop-up-Feld -> Hinweis, Dialog bleibt offen.
            from . import vc_popup as _vp
            if (S["action_combo"].currentData() == ButtonAction.POPUP_TOGGLE.value
                    and self.action != ButtonAction.POPUP_TOGGLE
                    and _vp.popup_vorfahr(self) is not None):
                _vp.hinweis(dlg, _vp.HINWEIS_TASTE_IM_POPUP, modal=True)
                return
            # VCB-44: erst fragen, dann schliessen — bei „Nein“ bleibt der
            # Dialog offen, damit das Ziel gewaehlt werden kann.
            if self._blackout_leer_bestaetigt(S, dlg):
                dlg.accept()

        btns.accepted.connect(_ok)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)

        angenommen = dlg.exec() == QDialog.DialogCode.Accepted
        # ENG-39: der Dialog bleibt als Kind der Taste bestehen — seine
        # Hinweiszeile soll danach nicht bei jeder Aenderung weiterrechnen.
        S["ueberschneidungs_hinweis"].stilllegen()
        if angenommen:
            S["apply"]()

    def build_inspector_body(self, host=None):
        """Liefert den in Sektionen gegliederten Einstellungs-Inhalt fuer das
        Inspector-Panel (Live-Bearbeitung). Speichert die Apply-Funktion unter
        ``self._inspector_apply``, damit das Panel beim Verlassen ein letztes Mal
        anwenden und einen Undo-Punkt setzen kann."""
        from PySide6.QtWidgets import QWidget as _QWidget, QVBoxLayout
        from src.ui.widgets.collapsible_section import CollapsibleSection
        host = host or self
        S = self._build_settings(host, live=True)
        self._inspector_apply = S["apply"]

        container = _QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        top_inner = _QWidget()
        top_form = QFormLayout(top_inner)
        top_form.setContentsMargins(0, 0, 0, 0)
        for label, w in S["top"]:
            top_form.addRow(label, w)
        v.addWidget(top_inner)
        # ENG-39: der gelbe Hinweis steht gleich unter „Aktion“, ueber die
        # ganze Breite und ausserhalb der Klappbereiche — er bleibt zu sehen,
        # auch wenn „Ziel und Verhalten“ zugeklappt ist. Die Zeile bricht um
        # und haelt sich im schmalen Inspector an die sichtbare Breite.
        v.addWidget(S["ueberschneidungs_hinweis"])

        row_form_of = {}
        sections = []   # (key, CollapsibleSection, [row_widgets])
        for key, title, collapsed, prefs, rows in S["sections"]:
            inner = _QWidget()
            f = QFormLayout(inner)
            f.setContentsMargins(0, 0, 0, 0)
            # Im schmalen Inspector rutscht ein Feld, das neben seiner
            # Beschriftung nicht passt, unter sie — statt den ganzen Inhalt
            # breiter zu machen als das Panel (vorher 478 px Mindestbreite).
            f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            row_widgets = []
            for label, w in rows:
                f.addRow(label, w)
                row_form_of[w] = f
                row_widgets.append(w)
            sec = CollapsibleSection(title, inner, collapsed=collapsed, prefs_key=prefs)
            v.addWidget(sec)
            sections.append((key, sec, row_widgets))
        v.addStretch(1)

        shown = {}

        def set_row_visible(w, show):
            shown[w] = bool(show)
            f = row_form_of.get(w)
            if f is not None:
                try:
                    f.setRowVisible(w, bool(show))
                except Exception:
                    w.setVisible(bool(show))
            else:
                w.setVisible(bool(show))    # ENG-39: Hinweis liegt in keinem Formular

        def set_section_visible(k, show):
            for key, sec, _rws in sections:
                if key == k:
                    sec.setVisible(bool(show))

        def refresh():
            S["update_visibility"](set_row_visible, set_section_visible)
            # Leere Sektionen ausblenden (advanced wird per Predicate gesteuert).
            for key, sec, row_widgets in sections:
                if key == "advanced":
                    continue
                sec.setVisible(any(shown.get(w, True) for w in row_widgets))

        S["action_combo"].currentIndexChanged.connect(lambda _i: refresh())
        S["pad_combo"].currentIndexChanged.connect(lambda _i: refresh())
        refresh()
        return container

    def _populate_function_combo(self, combo: QComboBox):
        """Listet alle Funktionen (Chases/Sequences/Scenes...) nach Namen auf."""
        try:
            from src.core.app_state import get_state
            funcs = get_state().function_manager.all()
            for f in sorted(funcs, key=lambda x: (x.name or "").lower()):
                ftype = getattr(f.function_type, "value", str(f.function_type))
                combo.addItem(f"{f.name}  [{ftype} #{f.id}]", int(f.id))
        except Exception as e:
            print(f"[VCButton] function combo error: {e}")

    def _populate_snapshot_combo(self, combo: QComboBox):
        try:
            with open(_SNAPSHOTS_FILE, encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, list):
                return
            for i, s in enumerate(payload):
                if s and s.get("values"):
                    name = s.get("name") or f"Snap {i + 1}"
                    combo.addItem(f"{i + 1}: {name}", i)
        except Exception:
            pass

    def _populate_library_combo(self, combo: QComboBox):
        """Listet die Snaps der Show-Bibliothek (Farben/Looks) nach Ordner+Name."""
        try:
            from src.core.engine.snap_library import get_snap_library
            for s in get_snap_library().snaps_sorted():
                label = f"{s.folder}/{s.name}" if s.folder else s.name
                combo.addItem(label, int(s.id))
        except Exception as e:
            print(f"[VCButton] library combo error: {e}")

    # ── Serialization ─────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["action"] = self.action.value
        d["function_id"] = self.function_id
        d["function_ids"] = list(self.function_ids)
        d["snapshot_index"] = self.snapshot_index
        d["snap_id"] = self.snap_id
        # VCI-14: snap_ids auch beim Speichern deduplizieren (snap_id + Doppelte raus),
        # konsistent zum Lade-Pfad in apply_dict — sonst persistieren zur Laufzeit
        # angesammelte Duplikate in die Show-Datei.
        _save_sids = []
        for i in self.snap_ids:
            try:
                iv = int(i)
            except (TypeError, ValueError):
                continue
            if iv != self.snap_id and iv not in _save_sids:
                _save_sids.append(iv)
        d["snap_ids"] = _save_sids
        d["snap_mode"] = self.snap_mode
        # VCB-46: nur schreiben, wenn an — eine Show ohne den Haken bleibt
        # byte-gleich.
        if getattr(self, "snap_dimmer_override", False):
            d["snap_dimmer_override"] = True
        d["effect_action_key"] = self.effect_action_key
        d["group_name"] = self.group_name
        d["laser_palette"] = self.laser_palette
        # VCB-48: nur bei der Pop-up-Taste — andere Tasten bleiben byte-gleich.
        if self.action == ButtonAction.POPUP_TOGGLE:
            d["popup_target"] = self.popup_target
        # VJ-1f: nur bei „Bildschirm schwarz“ — andere Tasten bleiben byte-gleich.
        if self.action == ButtonAction.BILDSCHIRM_SCHWARZ:
            d["bildschirm_fids"] = list(self.bildschirm_fids)
            d["bildschirm_modus"] = self.bildschirm_modus
        # VJ-11: nur bei den VJ-Tasten — andere Tasten bleiben byte-gleich.
        if self.action in vj_aktionen():
            d["vj_fids"] = list(self.vj_fids)
            d["vj_bereiche"] = list(self.vj_bereiche)
            d["vj_platz"] = int(self.vj_platz)
            d["vj_spalte"] = int(self.vj_spalte)
            d["vj_seite"] = int(self.vj_seite)
            d["vj_sofort"] = bool(self.vj_sofort)
            if self.action == ButtonAction.VJ_PALETTE:     # VJ-19
                d["vj_palette"] = self.vj_palette
        # VCB-11: Ziel der Blackout-Taste (leer = global).
        d["blackout_fids"] = list(self.blackout_fids)
        jetzt = self._blackout_ziele_nachziehen()   # VCB-42: Umbenanntes mitnehmen
        d["blackout_groups"] = self._blackout_gruppen_fuer_alte_versionen(jetzt)
        if self.blackout_group_ids:
            # VCB-36: die IDs sind massgeblich. ``blackout_groups`` traegt dann
            # auch die Namen der ID-Ziele (fuer aeltere Programmversionen) — die
            # echten Alt-Namen stehen deshalb getrennt daneben. Ohne ID-Ziel
            # bleibt das Layout Zeichen fuer Zeichen wie bisher.
            d["blackout_group_ids"] = list(self.blackout_group_ids)
            d["blackout_groups_nur_name"] = list(self.blackout_groups)
            # VCB-42: je ID der Steckbrief der gemeinten Gruppe. Die Nummer
            # allein traegt nicht in eine andere Show (VC-Layout laden) und
            # nicht ueber Loeschen + Neuanlegen. Auch ein VERLORENES Ziel bleibt
            # mit seinem Steckbrief stehen: zurueck in der eigenen Show wirkt
            # die Taste wieder.
            refs = [{"id": gid,
                     "uid": self.blackout_group_refs[gid].get("uid") or "",
                     "name": self.blackout_group_refs[gid].get("name"),
                     "folder": self.blackout_group_refs[gid].get("folder") or ""}
                    for gid in self.blackout_group_ids if gid in self.blackout_group_refs]
            if refs:
                d["blackout_group_refs"] = refs
        d["tempo_bus_id"] = self.tempo_bus_id
        d["edit_slot"] = self.edit_slot
        d["actions"] = [dict(a) for a in self.actions]
        d["exclusive"] = self.exclusive
        d["solo_fixtures"] = self.solo_fixtures
        d["clear_programmer"] = self.clear_programmer
        d["pad_style"] = self.pad_style
        d["pad_color2"] = list(self.pad_color2)
        d["midi_ch"] = self.midi_ch
        d["midi_data1"] = self.midi_data1
        d["midi_type"] = self.midi_type
        if self.midi_led:
            d["midi_led"] = True           # MIDI-18: nur wenn an
        d["key_binding"] = self.key_binding
        d["long_press_editor"] = self.long_press_editor
        d["bg_image"] = self.bg_image      # VC-IMG: Content-Hash-Key (Asset im ZIP)
        return d

    def apply_dict(self, d: dict):
        super().apply_dict(d)
        try:
            self.action = ButtonAction(d.get("action", "Toggle"))
        except ValueError:
            # Unbekannte Aktion (z. B. aus einer neueren Version) -> sicherer Default
            # statt Absturz; das Widget bleibt erhalten (Vorwaerts-/Rueckwaerts-Kompat).
            self.action = ButtonAction.TOGGLE
        # int-Cast wie bei snap_id/function_ids: ein Float aus einer (manuell
        # editierten/aelteren) .lshow -> spaeter `executors[float]` = TypeError-Crash
        # bei TOGGLE/FLASH (_trigger_primary indiziert die Executor-Liste ungefangen).
        try:
            _fid0 = d.get("function_id")
            self.function_id = int(_fid0) if _fid0 is not None else None
        except (TypeError, ValueError):
            self.function_id = None
        _fids = []
        for i in d.get("function_ids", []):
            try:
                _fids.append(int(i))
            except (TypeError, ValueError):
                pass
        self.function_ids = _fids
        try:
            _sidx = d.get("snapshot_index")
            self.snapshot_index = int(_sidx) if _sidx is not None else None
        except (TypeError, ValueError):
            self.snapshot_index = None
        try:
            _sid0 = d.get("snap_id")
            self.snap_id = int(_sid0) if _sid0 is not None else None
        except (TypeError, ValueError):
            self.snap_id = None
        _sids = []
        for i in d.get("snap_ids", []):
            try:
                iv = int(i)
            except (TypeError, ValueError):
                continue
            if iv != self.snap_id and iv not in _sids:
                _sids.append(iv)
        self.snap_ids = _sids
        self.snap_mode = d.get("snap_mode", "toggle")
        self.snap_dimmer_override = bool(d.get("snap_dimmer_override", False))
        self.effect_action_key = d.get("effect_action_key", "next_color")
        self.group_name = d.get("group_name", "")
        self.laser_palette = d.get("laser_palette", "")
        _pt = d.get("popup_target", "")
        self.popup_target = _pt if isinstance(_pt, str) else ""
        # VJ-1f: fehlende/kaputte Felder = alle Bildschirme, einrastend.
        _bsf = []
        _bsf_roh = d.get("bildschirm_fids", None)
        for i in (_bsf_roh if isinstance(_bsf_roh, (list, tuple)) else []):
            try:
                iv = int(i)
            except (TypeError, ValueError):
                continue
            if iv not in _bsf:
                _bsf.append(iv)
        self.bildschirm_fids = _bsf
        _bsm = d.get("bildschirm_modus", "latch")
        self.bildschirm_modus = _bsm if _bsm in ("latch", "flash") else "latch"
        # VJ-11: fehlende/kaputte Felder = alle Bildschirme/Bereiche, Platz 1.
        from src.core.vj.vc_anbindung import zahlen as _vj_zahlen

        def _vj_int(schl, std, lo, hi):
            try:
                return max(lo, min(hi, int(d.get(schl, std))))
            except (TypeError, ValueError):
                return std
        self.vj_fids = _vj_zahlen(d.get("vj_fids"))
        self.vj_bereiche = _vj_zahlen(d.get("vj_bereiche"))
        self.vj_platz = _vj_int("vj_platz", 1, 1, 999)
        self.vj_spalte = _vj_int("vj_spalte", 0, 0, 5)
        self.vj_seite = _vj_int("vj_seite", 0, 0, 98)
        self.vj_sofort = d.get("vj_sofort") is True
        _vjpal = d.get("vj_palette", "")                   # VJ-19
        self.vj_palette = _vjpal.strip() if isinstance(_vjpal, str) else ""
        # VCB-11: Blackout-Ziel; fehlende Felder (altes Layout) = globaler Blackout.
        _bf = []
        _bf_roh = d.get("blackout_fids", None)
        for i in (_bf_roh if isinstance(_bf_roh, (list, tuple)) else []):
            try:
                iv = int(i)
            except (TypeError, ValueError):
                continue
            if iv not in _bf:
                _bf.append(iv)
        self.blackout_fids = _bf
        # VCB-36: Gruppen-IDs. Nur echte positive Ganzzahlen — ein unlesbarer
        # Eintrag kostet sich selbst, nicht die Taste.
        _bgi = []
        _bgi_roh = d.get("blackout_group_ids", None)
        for i in (_bgi_roh if isinstance(_bgi_roh, (list, tuple)) else []):
            if isinstance(i, int) and not isinstance(i, bool) and i > 0 and i not in _bgi:
                _bgi.append(i)
        self.blackout_group_ids = _bgi
        # Mit IDs im Layout stehen die echten Alt-Namen in
        # ``blackout_groups_nur_name`` (``blackout_groups`` wiederholt dann die
        # Namen der ID-Ziele); ein altes Layout kennt nur ``blackout_groups``.
        # Hat KEINE ID das Lesen ueberlebt (alle unlesbar, etwa als Text
        # gespeichert), gelten die Namen aus ``blackout_groups`` — dort stehen
        # auch die der ID-Ziele. Ein Ziel-Blackout darf durch kaputte Eintraege
        # ungenauer werden (Name statt ID) oder ins Leere gehen, aber NIE zum
        # globalen werden.
        _bg_roh = d.get("blackout_groups_nur_name" if _bgi else "blackout_groups", None)
        self.blackout_groups = [g for g in (_bg_roh if isinstance(_bg_roh, (list, tuple)) else [])
                                if isinstance(g, str) and g.strip()]
        if _bgi_roh and not (_bgi or self.blackout_groups or self.blackout_fids):
            self.blackout_groups = [_BLACKOUT_ZIEL_UNLESBAR]
        # VCB-42: Steckbrief je ID. Ein unlesbarer Eintrag kostet nur sich
        # selbst — die ID gilt dann wie in einem Layout von vor VCB-42 (ueber
        # die Nummer) und bekommt gleich unten ihren Steckbrief.
        from src.core.group_ref import uid_lesbar
        _refs: dict[int, dict] = {}
        _refs_roh = d.get("blackout_group_refs", None)
        for r in (_refs_roh if isinstance(_refs_roh, (list, tuple)) else []):
            if not isinstance(r, dict) or "name" not in r:
                continue
            gid, name, ordner = r.get("id"), r.get("name"), r.get("folder")
            if (not isinstance(gid, int) or isinstance(gid, bool)
                    or gid not in _bgi or gid in _refs
                    or not (name is None or isinstance(name, str))):
                continue
            _refs[gid] = {"uid": uid_lesbar(r.get("uid")), "name": name,
                          "folder": ordner if isinstance(ordner, str) else ""}
        self.blackout_group_refs = _refs
        # Die Gruppen der Show stehen beim Laden schon (erst die Show, dann das
        # VC-Layout): IDs ohne Steckbrief jetzt festlegen, nicht erst beim
        # ersten Druck — bis dahin koennte die Nummer neu vergeben sein.
        self._blackout_ziele_nachziehen()
        self._blackout_anzeige_veraltet()
        # Show neu geladen: ein noch gehaltener Teil-Blackout gehoert zur alten Show.
        self._release_target_blackout()
        self.tempo_bus_id = d.get("tempo_bus_id", "") or ""
        self.edit_slot = d.get("edit_slot", "")
        self.actions = [dict(a) for a in d.get("actions", []) if isinstance(a, dict)]
        self.exclusive = bool(d.get("exclusive", False))
        self.solo_fixtures = bool(d.get("solo_fixtures", False))
        self.clear_programmer = bool(d.get("clear_programmer", False))
        self.pad_style = d.get("pad_style", "mirror")
        c2 = d.get("pad_color2", [0, 0, 255])
        self.pad_color2 = tuple(c2) if isinstance(c2, (list, tuple)) and len(c2) == 3 else (0, 0, 255)
        self.midi_ch = d.get("midi_ch", 0)
        self.midi_data1 = d.get("midi_data1", -1)
        self.midi_type = d.get("midi_type", "note_on")
        self.midi_led = bool(d.get("midi_led", False))                  # MIDI-18
        self.key_binding = d.get("key_binding", "") or ""
        # VCB-18: Laufzeit-Snap-Toggle-Zustand zuruecksetzen. Wird eine Show neu
        # geladen, waehrend ein LIBRARY_SNAP-Toggle aktiv war, schriebe der naechste
        # Druck sonst ueber stale _snap_prev alte DMX-Werte in den Programmer.
        # BUG-MIDI-STROBE: den Anspruch auch im gemeinsamen Register abmelden,
        # sonst blockiert diese Taste den Ruhewert fuer alle anderen weiter.
        self._snap_active = False
        forget_snap_claims(self)
        self._snap_prev = {}
        self.long_press_editor = bool(d.get("long_press_editor", False))
        # VC-IMG: Hintergrundbild/GIF-Key (leer/None -> kein Bild). Medien werden
        # lazy beim ersten paintEvent gebaut; hier nur den alten Stand verwerfen.
        _bg = d.get("bg_image", "")
        self.bg_image = str(_bg) if isinstance(_bg, str) else ""
        self._teardown_bg_media()
