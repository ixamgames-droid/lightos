"""Touch / Virtual-Keyboard-Unterstützung (Tablet-Bedienung).

UI-112: Fingertipp in Zahlenfeld = app-eigener Ziffernblock (alle Systeme),
in Textfeld = app-eigene Bildschirmtastatur (Linux/macOS) bzw. System-
Tastatur TabTip (Windows) — siehe ``bildschirm_tastatur``.

Funktionsweise:
  - Der Event-Filter wird IMMER installiert und setzt WA_InputMethodEnabled
    auf alle QSpinBox/QLineEdit-Widgets, damit Windows die Touch-Tastatur
    automatisch erkennt.
  - Zusätzlich wird bei Touch-Modus (erkannt oder per --touch) die OSK
    explizit aufgerufen als Fallback.
"""
from __future__ import annotations
import sys
import os
import subprocess
from PySide6.QtWidgets import (QApplication, QSpinBox, QDoubleSpinBox, QLineEdit,
                                QAbstractSpinBox, QComboBox, QDialogButtonBox,
                                QStyledItemDelegate, QTableView)
from PySide6.QtCore import Qt, QObject, QEvent, QTimer

_touch_mode: bool = False
_filter_instance: "OskEventFilter | None" = None


def detect_touch_screen() -> bool:
    """True wenn ein Touchscreen erkannt wird (Qt oder Windows-API)."""
    # Qt-Methode
    try:
        from PySide6.QtGui import QInputDevice
        for dev in QInputDevice.devices():
            if dev.type() == QInputDevice.DeviceType.TouchScreen:
                return True
    except Exception:
        pass

    # Windows-Fallback: GetSystemMetrics(SM_DIGITIZER)
    if sys.platform == "win32":
        try:
            import ctypes
            SM_DIGITIZER = 94
            NID_INTEGRATED_TOUCH = 0x40
            NID_EXTERNAL_TOUCH = 0x20
            result = ctypes.windll.user32.GetSystemMetrics(SM_DIGITIZER)
            if result & (NID_INTEGRATED_TOUCH | NID_EXTERNAL_TOUCH):
                return True
        except Exception:
            pass

    return False


_registry_prepared = False


def _enable_tabtip_autoinvoke() -> None:
    """Setzt den Registry-Schlüssel, der TabTip auch im Desktop-Modus
    automatisch beim Fokus auf Eingabefelder erscheinen lässt.
    Nur einmal pro Sitzung nötig.
    """
    global _registry_prepared
    if _registry_prepared or sys.platform != "win32":
        return
    _registry_prepared = True
    try:
        import winreg
        key_path = r"Software\Microsoft\TabletTip\1.7"
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
        except FileNotFoundError:
            key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path)
        try:
            winreg.SetValueEx(key, "EnableDesktopModeAutoInvoke", 0, winreg.REG_DWORD, 1)
        finally:
            winreg.CloseKey(key)
    except Exception:
        pass


# ── UI-133: Touch-Tastatur unter Windows 11 ─────────────────────────────────
# Unter Windows 11 gibt es IPTip_Main_Window weiter, aber unsichtbar: der alte
# Weg (SC_RESTORE + SetForegroundWindow) fand es, tat nichts und kehrte zurueck
# - ein Tipp ins Textfeld zeigte GAR KEINE Tastatur (B, Finger-Probe 15.11.).
# Was unter Windows 10 und 11 wirkt, ist die COM-Schnittstelle von TabTip:
# ITipInvocation::Toggle. Sie SCHALTET UM - deshalb nur, wenn die Tastatur
# nicht schon zu sehen ist.

_CLSID_UIHOSTNOLAUNCH = "{4CE576FA-83DC-4F88-951C-9D0782B4E376}"
_IID_ITIPINVOCATION = "{37C994E7-432B-4834-A2F7-DCE1F13B834B}"
_CLSCTX_INPROC_UND_LOCAL = 0x1 | 0x4
_VTBL_RELEASE = 2                   # IUnknown: QueryInterface, AddRef, Release
_VTBL_TOGGLE = 3                    # ITipInvocation::Toggle(HWND)
_NACHFASSEN_MS = 600                # nach dem Start von TabTip.exe


_CLSID_FRAMEWORKINPUTPANE = "{D5120AA3-46BA-44C5-822D-CA8092C1FC72}"
_IID_IFRAMEWORKINPUTPANE = "{5752238B-24F0-495A-82F1-2FD593056796}"
_VTBL_LOCATION = 6                  # IUnknown(3) + Advise, AdviseWithHWND, Unadvise


def _tip_rahmen_sichtbar(ole32=None) -> bool | None:
    """UI-133 (1b): ``IFrameworkInputPane::Location`` - wo liegt die Tastatur?

    Nicht leeres Rechteck = offen, leeres = zu, None = Schnittstelle fehlt.
    Unter Windows 11 (deutsch, Probe 07.12.) aendert sich beim Oeffnen KEIN
    Fenster: der Titel heisst lokalisiert „Windows-Eingabeerfahrung“, bleibt
    verhuellt, auch IPTip_Main_Window bleibt unsichtbar - nur das hier stimmt."""
    import ctypes
    from ctypes import wintypes

    class _GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                    ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    ole32 = ole32 or ctypes.windll.ole32
    clsid, iid = _GUID(), _GUID()
    if (ole32.CLSIDFromString(_CLSID_FRAMEWORKINPUTPANE, ctypes.byref(clsid)) != 0
            or ole32.IIDFromString(_IID_IFRAMEWORKINPUTPANE, ctypes.byref(iid)) != 0):
        return None
    init = ole32.CoInitializeEx(None, 0x2)
    try:
        zeiger = ctypes.c_void_p()
        if (ole32.CoCreateInstance(ctypes.byref(clsid), None, _CLSCTX_INPROC_UND_LOCAL,
                                   ctypes.byref(iid), ctypes.byref(zeiger)) != 0
                or not zeiger.value):
            return None
        vtbl = ctypes.cast(zeiger, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        lage = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p,
                                  ctypes.POINTER(wintypes.RECT))(vtbl[_VTBL_LOCATION])
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[_VTBL_RELEASE])
        r = wintypes.RECT()
        try:
            if lage(zeiger, ctypes.byref(r)) != 0:
                return None
        finally:
            release(zeiger)
        return r.right > r.left and r.bottom > r.top
    finally:
        if init in (0, 1):
            ole32.CoUninitialize()


def _tip_sichtbar(user32=None, dwmapi=None, rahmen=None) -> bool:
    """Ist die Touch-Tastatur schon zu sehen?

    Zuerst ``IFrameworkInputPane`` (``_tip_rahmen_sichtbar``, UI-133 1b).
    Fehlt die Schnittstelle: Windows 11 - das Fenster „Microsoft Text Input
    Application“ von TextInputHost ist da und nicht verhuellt (DWM
    ``cloaked``); Windows 10 - ``IPTip_Main_Window`` sichtbar, nicht deaktiviert.
    ``rahmen``: Vorgabe nur ohne Attrappen (Tests geben ``user32`` mit)."""
    import ctypes
    if rahmen is None and user32 is None and dwmapi is None:
        rahmen = _tip_rahmen_sichtbar
    if rahmen is not None:
        try:
            antwort = rahmen()
        except Exception:
            antwort = None
        if antwort is not None:
            return bool(antwort)
    user32 = user32 or ctypes.windll.user32
    hwnd = user32.FindWindowW("Windows.UI.Core.CoreWindow",
                              "Microsoft Text Input Application")
    if hwnd:
        dwmapi = dwmapi or ctypes.windll.dwmapi
        verhuellt = ctypes.c_int(0)
        if dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(verhuellt),  # DWMWA_CLOAKED
                                        ctypes.sizeof(verhuellt)) == 0:
            return verhuellt.value == 0 and bool(user32.IsWindowVisible(hwnd))
    hwnd = user32.FindWindowW("IPTip_Main_Window", None)
    if hwnd:
        stil = user32.GetWindowLongW(hwnd, -16)                  # GWL_STYLE
        return bool(user32.IsWindowVisible(hwnd)) and not (stil & 0x08000000)
    return False


def _tip_umschalten(ole32=None, user32=None) -> bool:
    """``ITipInvocation::Toggle`` per COM, ohne neue Abhaengigkeit (ctypes).

    ``UIHostNoLaunch`` startet TabTip nicht selbst: laeuft es nicht, scheitert
    ``CoCreateInstance`` - dann False, und der alte Weg startet TabTip.exe."""
    import ctypes

    class _GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                    ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    ole32 = ole32 or ctypes.windll.ole32
    user32 = user32 or ctypes.windll.user32
    clsid, iid = _GUID(), _GUID()
    if (ole32.CLSIDFromString(_CLSID_UIHOSTNOLAUNCH, ctypes.byref(clsid)) != 0
            or ole32.IIDFromString(_IID_ITIPINVOCATION, ctypes.byref(iid)) != 0):
        return False
    init = ole32.CoInitializeEx(None, 0x2)               # COINIT_APARTMENTTHREADED
    try:
        zeiger = ctypes.c_void_p()
        if (ole32.CoCreateInstance(ctypes.byref(clsid), None, _CLSCTX_INPROC_UND_LOCAL,
                                   ctypes.byref(iid), ctypes.byref(zeiger)) != 0
                or not zeiger.value):
            return False
        vtbl = ctypes.cast(zeiger, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        toggle = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(
            vtbl[_VTBL_TOGGLE])
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[_VTBL_RELEASE])
        try:
            return toggle(zeiger, user32.GetDesktopWindow()) == 0
        finally:
            release(zeiger)
    finally:
        if init in (0, 1):          # S_OK/S_FALSE: eigene Anmeldung wieder abgeben
            ole32.CoUninitialize()


def _tastatur_zeigen(sichtbar, umschalten, alter_weg, spaeter) -> str:
    """Reihenfolge fuer Windows; Rueckgabe = genommener Weg (fuer Tests).

    Erst nachsehen, dann COM; scheitert COM, der alte Weg. Hat der TabTip.exe
    gestartet, einmal nachfassen: Windows 10 zeigt die Tastatur dabei selbst,
    Windows 11 erst auf Toggle."""
    try:
        if sichtbar():
            return "schon sichtbar"
    except Exception:
        pass
    try:
        if umschalten():
            return "com"
    except Exception:
        pass
    weg = alter_weg()
    if weg == "tabtip":
        def _nachfassen():
            try:
                if not sichtbar():
                    umschalten()
            except Exception:
                pass
        spaeter(_NACHFASSEN_MS, _nachfassen)
    return weg


def _tastatur_verbergen(sichtbar, umschalten) -> bool:
    """UI-133 (1b): Windows-Tastatur schliessen, wenn sie offen ist.

    ``ITipInvocation::Toggle`` schaltet um - ohne den Blick vorher wuerde eine
    geschlossene Tastatur dabei AUFgehen. Rueckgabe: True = umgeschaltet."""
    try:
        if not sichtbar():
            return False
        return bool(umschalten())
    except Exception:
        return False


def _windows_tastatur_weg_fuer_ziffernblock(feld) -> bool:
    """UI-133 (1b): Vor dem app-eigenen Ziffernblock die Windows-Tastatur
    schliessen - sonst bleibt sie vom vorigen Textfeld offen und verdeckt den
    Block halb (B, Finger-Probe 07.12.). Nur unter Windows, nur fuer Zahlen."""
    if sys.platform != "win32":
        return False
    from src.ui import bildschirm_tastatur as bt
    ziel = bt.ziel_fuer(feld)
    if ziel is None or ziel[0] != "zahl":
        return False
    return _tastatur_verbergen(_tip_sichtbar, _tip_umschalten)


def _show_windows_osk() -> None:
    """Öffnet die Windows-Bildschirmtastatur (Windows 10 und 11)."""
    if sys.platform != "win32":
        return
    _tastatur_zeigen(_tip_sichtbar, _tip_umschalten, _tabtip_alter_weg,
                     lambda ms, f: QTimer.singleShot(ms, f))


def _tabtip_alter_weg(user32=None, starten=None) -> str:
    """Der Weg bis UI-133 - jetzt nur noch Rueckfall, wenn COM scheitert.

    ``user32``/``starten`` (Vorgabe: ``ctypes.windll.user32``/``subprocess.Popen``)
    sind die beiden Systemzugriffe - Tests geben Attrappen mit."""
    import ctypes
    user32 = user32 or ctypes.windll.user32
    starten = starten or subprocess.Popen

    # Versuch 1: vorhandenes TabTip-Fenster reaktivieren
    # Windows 10 1803+ ignoriert ShowWindow auf IPTip_Main_Window;
    # stattdessen WM_SYSCOMMAND SC_RESTORE senden.
    try:
        hwnd = user32.FindWindowW("IPTip_Main_Window", None)
        if hwnd:
            WM_SYSCOMMAND = 0x0112
            SC_RESTORE = 0xF120
            user32.SendMessageW(hwnd, WM_SYSCOMMAND, SC_RESTORE, 0)
            user32.SetForegroundWindow(hwnd)
            # UI-133: das Fenster zaehlt nur, wenn es danach wirklich offen
            # ist (sichtbar, nicht deaktiviert - wie in ``_tip_sichtbar``).
            # Unter Windows 11 gibt es das Fenster, es bleibt aber unsichtbar:
            # hier aufzuhoeren war das alte Fehlerbild - keine Tastatur, und
            # TabTip.exe wurde nie gestartet. Dann weiter mit Versuch 2.
            stil = user32.GetWindowLongW(hwnd, -16)              # GWL_STYLE
            if user32.IsWindowVisible(hwnd) and not (stil & 0x08000000):
                return "iptip"
    except Exception:
        pass

    # Versuch 2: TabTip.exe starten
    tabtip_candidates = [
        os.path.join(
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            r"Common Files\microsoft shared\ink\tabtip.exe",
        ),
        os.path.join(
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            r"Common Files\microsoft shared\ink\tabtip.exe",
        ),
        r"C:\Program Files\Common Files\microsoft shared\ink\tabtip.exe",
    ]
    for path in tabtip_candidates:
        if os.path.exists(path):
            try:
                starten([path])
                return "tabtip"
            except OSError:
                pass

    # Versuch 3: klassische On-Screen-Keyboard als Fallback
    try:
        starten(["osk.exe"])
        return "osk"
    except OSError:
        return "nichts"


def _show_osk() -> None:
    """Zeigt die On-Screen-Tastatur an."""
    try:
        im = QApplication.inputMethod()
        if im is not None:
            im.show()
    except Exception:
        pass
    _show_windows_osk()


def _configure_widget(widget: QObject) -> None:
    """Setzt WA_InputMethodEnabled und InputMethodHints.

    Wird IMMER aufgerufen (nicht nur im Touch-Modus), damit Windows
    QSpinBox als Texteingabefeld erkennt und die Tastatur ggf. von
    selbst öffnet.

    Hinweis zu SpinBox-Hints: Im Touch-Modus werden NumberPad-Hints
    NICHT gesetzt, weil TabTip auf manchen Windows-Versionen das
    Numeric-Layout unterdrückt statt anzeigt.  Ohne Hint zeigt es
    zuverlässig das Standard-Layout.
    """
    if isinstance(widget, QDoubleSpinBox):
        le = widget.lineEdit()
        # UI-112: im Touch-Modus uebernimmt der app-eigene Ziffernblock —
        # ohne Eingabemethode oeffnet Windows nicht zusaetzlich TabTip.
        le.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, not _touch_mode)
        if not _touch_mode:
            le.setInputMethodHints(Qt.InputMethodHint.ImhFormattedNumbersOnly)
    elif isinstance(widget, QSpinBox):
        le = widget.lineEdit()
        le.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, not _touch_mode)
        if not _touch_mode:
            le.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)
    elif isinstance(widget, QLineEdit):
        widget.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled,
                            not (_touch_mode and isinstance(widget.parent(), _NUMBER_TYPES)))
        if not _touch_mode:
            parent = widget.parent()
            if isinstance(parent, QDoubleSpinBox):
                widget.setInputMethodHints(Qt.InputMethodHint.ImhFormattedNumbersOnly)
            elif isinstance(parent, QSpinBox):
                widget.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly)


# UI-112 (Touch-Audit C-02/D-16): Zahlenfelder am Finger. Die Pfeile waren
# 17x13 px (mit --touch 17x18 px) und lagen ohne Abstand uebereinander. Jetzt
# sitzt „−" links und „+" rechts neben der Zahl, jeder Knopf 40x36 px, der
# Abstand zwischen beiden ist das ganze Zahlenfeld. Gilt nur im Touch-Modus.
ZAHL_KNOPF_B = 40
ZAHL_KNOPF_H = 36


def _icon_url(name: str) -> str:
    try:
        from src.core.paths import programm_datei
        pfad = programm_datei("assets", "icons", name)
    except Exception:
        pfad = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))), "assets", "icons", name)
    return pfad.replace("\\", "/")


def zahlenfeld_touch_qss(typen: str = "QSpinBox, QDoubleSpinBox") -> str:
    """Touch-Regeln fuer Zahlenfelder: grosse −/+-Knoepfe links/rechts.

    ``typen``: die Selektoren (kommagetrennt), z. B. ``"QSpinBox"`` fuer ein
    Widget-Stylesheet, das selbst nur ``QSpinBox`` stylt (Live-Spalte)."""
    t = [x.strip() for x in typen.split(",") if x.strip()]

    def sel(suffix: str) -> str:
        return ", ".join(f"{x}{suffix}" for x in t)

    plus, minus = _icon_url("zahl_plus.svg"), _icon_url("zahl_minus.svg")
    return (
        f"{sel('')} {{ min-height: {ZAHL_KNOPF_H}px; min-width: 64px; font-size: 15px; }}\n"
        f"{sel('::up-button')} {{ subcontrol-origin: border; "
        f"subcontrol-position: center right; width: {ZAHL_KNOPF_B}px; "
        f"height: {ZAHL_KNOPF_H}px; border-left: 1px solid #161616; }}\n"
        f"{sel('::down-button')} {{ subcontrol-origin: border; "
        f"subcontrol-position: center left; width: {ZAHL_KNOPF_B}px; "
        f"height: {ZAHL_KNOPF_H}px; border-left: none; border-right: 1px solid #161616; }}\n"
        f"{sel('::up-arrow')} {{ image: url({plus}); width: 18px; height: 18px; }}\n"
        f"{sel('::down-arrow')} {{ image: url({minus}); width: 18px; height: 18px; }}\n"
    )


#: UI-112 (D-16): Haken in den Seitenspalten (Live-Ansicht, Visualizer).
#: Die Spalten tragen ``objectName == "touchSpalte"``; das allgemeine Touch-
#: Stylesheet fuer Haken ueberall ist UI-119 (A-16).
SPALTE_TOUCH_QSS = (
    "#touchSpalte QCheckBox, #touchSpalte QRadioButton { min-height: 36px; spacing: 10px; }\n"
    "#touchSpalte QCheckBox::indicator, #touchSpalte QRadioButton::indicator "
    "{ width: 26px; height: 26px; }\n"
    "#touchSpalte QRadioButton::indicator { border-radius: 13px; }\n"
)


#: UI-119 (Touch-Audit A-11/A-13/A-14/A-16/B-10/C-09/C-11/C-12/C-16/D-10/D-16):
#: Zielgroessen am Finger fuer alles, was das Hauptfenster-QSS bisher auslies.
#: Nur im Touch-Modus — mit der Maus bleibt das Theme unveraendert.
HAKEN_ZEILE = 36          # Haken/Radio: Zeilenhoehe (Text zaehlt zur Flaeche)
HAKEN_INDIKATOR = 26      # Haken/Radio: Kaestchen (+ 1 px Rand je Seite = 28 px)
LEISTE_BREITE = 24        # Bildlaufleisten
LEISTE_GRIFF_MIN = 48     # Mindestlaenge des Leistengriffs
SPLITTER_GRIFF = 16       # Splitter-Griff (mit Punkt-Marke)
TABELLEN_ZEILE = 44       # Tabellen-, Klapplisten- und Menue-Zeilen
KOPFZEILE = 40            # Tabellen-Kopfzeile
SEITENPFEIL = 40          # Pfeile an zu vielen Reitern
KNOPF_ABSTAND = 16        # Abstand Ja <-> Nein in Dialog-Knopfleisten
TOUCH_KNOPF_H = 38        # wie ``QPushButton { min-height }`` im Hauptfenster
TOUCH_SCHRIFT_PX = 13     # kleinste Knopfschrift im Touch-Modus


def allgemein_touch_qss() -> str:
    """UI-119: Haken, Bildlaufleisten, Splitter, Tabellen/Kopfzeilen,
    Klapplisten- und Menue-Eintraege, Reiter-Pfeile."""
    senk, waag = _icon_url("griff_senkrecht.svg"), _icon_url("griff_waagerecht.svg")
    r = HAKEN_INDIKATOR // 2
    return (
        # A-16/D-16: Haken + Radio
        f"QCheckBox, QRadioButton {{ min-height: {HAKEN_ZEILE}px; spacing: 10px; }}\n"
        f"QCheckBox::indicator, QRadioButton::indicator {{ width: {HAKEN_INDIKATOR}px; "
        f"height: {HAKEN_INDIKATOR}px; }}\n"
        "QCheckBox::indicator { border-radius: 4px; }\n"
        f"QRadioButton::indicator {{ border-radius: {r}px; }}\n"
        f"QGroupBox::indicator {{ width: {HAKEN_INDIKATOR}px; height: {HAKEN_INDIKATOR}px; }}\n"
        # A-14/C-16: Bildlaufleisten
        f"QScrollBar:vertical {{ width: {LEISTE_BREITE}px; }}\n"
        f"QScrollBar:horizontal {{ height: {LEISTE_BREITE}px; }}\n"
        f"QScrollBar::handle:vertical {{ min-height: {LEISTE_GRIFF_MIN}px; "
        "border-radius: 9px; margin: 3px; }\n"
        f"QScrollBar::handle:horizontal {{ min-width: {LEISTE_GRIFF_MIN}px; "
        "border-radius: 9px; margin: 3px; }\n"
        # A-13/B-10/C-09/D-10: Splitter-Griffe mit sichtbarer Punkt-Marke
        "QSplitter::handle { background: #262626; }\n"
        f"QSplitter::handle:horizontal {{ width: {SPLITTER_GRIFF}px; image: url({senk}); }}\n"
        f"QSplitter::handle:vertical {{ height: {SPLITTER_GRIFF}px; image: url({waag}); }}\n"
        "QSplitter::handle:pressed { background: #0978FF; }\n"
        # A-11: Tabellenzeilen + Kopfzeilen
        f"QTableView::item, QTableWidget::item {{ min-height: {TABELLEN_ZEILE}px; }}\n"
        f"QHeaderView::section {{ min-height: {KOPFZEILE - 12}px; padding: 6px 8px; }}\n"
        # C-11: aufgeklappte Klappliste
        f"QComboBox QAbstractItemView::item {{ min-height: {TABELLEN_ZEILE}px; "
        "padding: 0 10px; }\n"
        # C-12: Menue-Eintraege (auch Kontextmenues, Langdruck-Menue).
        # QA-118: nur der Innenabstand reichte unter Windows nicht (Schrift
        # niedriger: 42 px). min-height zaehlt bei QMenu::item OHNE Innenabstand
        # - Zeile = 2 x 14 + Inhalt, also Inhalt mindestens 44 - 28.
        f"QMenu::item {{ padding: 14px 32px 14px 16px; "
        f"min-height: {TABELLEN_ZEILE - 2 * 14}px; }}\n"
        "QMenu::separator { height: 9px; }\n"
        # A-11: Seitenpfeile an zu vielen Reitern
        f"QTabBar QToolButton {{ min-width: {SEITENPFEIL}px; min-height: {SEITENPFEIL}px; }}\n"
        f"QTabBar::scroller {{ width: {2 * SEITENPFEIL}px; }}\n"
    )


def touch_hoehe(normal: int) -> int:
    """UI-119 (C-14): feste Knopfhoehe, im Touch-Modus mindestens 38 px."""
    return max(int(normal), TOUCH_KNOPF_H) if _touch_mode else int(normal)


def touch_schrift(qss: str) -> str:
    """UI-119 (C-14): kleine feste Schrift (9-12 px) in einem Widget-Stylesheet
    im Touch-Modus auf 13 px anheben; ohne Touch unveraendert."""
    if not _touch_mode:
        return qss
    import re
    return re.sub(r"font-size\s*:\s*(?:9|10|11|12)px",
                  f"font-size:{TOUCH_SCHRIFT_PX}px", qss)


def touch_qss() -> str:
    """Alle Touch-Regeln dieses Moduls (Hauptfenster haengt sie an sein QSS)."""
    return zahlenfeld_touch_qss() + SPALTE_TOUCH_QSS + allgemein_touch_qss()


# Globaler Stylesheet-Zusatz fuer den Touch-Modus (App-weit, fuer Fenster ohne
# Hauptfenster als Eltern). Das Hauptfenster setzt ein eigenes Stylesheet, das
# den App-Stil ueberdeckt — es haengt deshalb ``touch_qss()`` selbst an.
_TOUCH_STYLESHEET = touch_qss()


def _apply_touch_styles(app: QApplication) -> None:
    """Hängt den Touch-Stylesheet an die App, ohne bestehende Styles zu ersetzen."""
    existing = app.styleSheet() or ""
    if "/* lightos-touch-style */" in existing:
        return
    app.setStyleSheet(existing + "\n/* lightos-touch-style */\n" + _TOUCH_STYLESHEET
                      + "\n/* lightos-touch-style-ende */\n")


def _remove_touch_styles(app: QApplication) -> None:
    """UI-112: Touch-Zusatz wieder entfernen (install(touch=False))."""
    existing = app.styleSheet() or ""
    a = existing.find("\n/* lightos-touch-style */\n")
    if a < 0:
        return
    ende = "\n/* lightos-touch-style-ende */\n"
    b = existing.find(ende, a)
    rest = existing[b + len(ende):] if b >= 0 else ""
    app.setStyleSheet(existing[:a] + rest)


def _enlarge_spinbox_buttons(widget: QObject) -> None:
    """Setzt PlusMinus-Style auf SpinBoxes; macht die Buttons noch deutlicher."""
    if isinstance(widget, QAbstractSpinBox):
        widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)


# Typen die als Zahlenfelder gelten (Touch-Modus: Ziffernblock, UI-112)
_NUMBER_TYPES = (QSpinBox, QDoubleSpinBox)


class OskEventFilter(QObject):
    """App-weiter Event-Filter für Eingabefelder.

    UI-112: Im Touch-Modus oeffnet ein Fingertipp (Druck + Loslassen ohne Zug)
    in ein Zahlenfeld den app-eigenen Ziffernblock, in ein Textfeld die app-
    eigene Bildschirmtastatur (ausser unter Windows: dort die System-
    Tastatur). Maus und echte Tastatur oeffnen nie etwas."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._druck_feld = None
        self._druck_pos = None

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # type: ignore[override]
        typ = event.type()
        if typ in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            if _touch_mode and isinstance(obj, QLineEdit):
                self._finger_tipp(obj, event, typ == QEvent.Type.MouseButtonPress)
        elif typ == QEvent.Type.Show:
            if _touch_mode:
                _touch_masse(obj)
        elif typ == QEvent.Type.FocusIn:
            if isinstance(obj, (QLineEdit, QSpinBox, QDoubleSpinBox)):
                # Immer konfigurieren → Windows erkennt das Feld als Text-Input
                _configure_widget(obj)
        return False  # Event nicht verbrauchen

    def _finger_tipp(self, feld: QLineEdit, event, druck: bool) -> None:
        try:
            from src.ui import ziehen_scrollen as zs
            if event.button() != Qt.MouseButton.LeftButton or not zs.ist_touch(event):
                return
            pos = event.globalPosition()
        except Exception:
            return
        if druck:
            self._druck_feld, self._druck_pos = feld, pos
            return
        start, gedrueckt = self._druck_pos, self._druck_feld
        self._druck_feld = self._druck_pos = None
        if start is None or gedrueckt is not feld:
            return
        d = pos - start
        if abs(d.x()) + abs(d.y()) > QApplication.startDragDistance() * zs.TOUCH_FAKTOR:
            return                      # Zug (Text markieren), kein Tipp
        from src.ui import bildschirm_tastatur as bt
        if bt.ziel_fuer(feld) is None:
            if (sys.platform != "win32" or isinstance(feld.parent(), QAbstractSpinBox)
                    or feld.isReadOnly() or not feld.isEnabled()):
                return
            QTimer.singleShot(50, _show_osk)      # Windows: System-Tastatur
            return
        # Nach dem Loslassen: das Feld hat Fokus und Cursor schon gesetzt.
        QTimer.singleShot(0, lambda f=feld: _oeffnen_wenn_gueltig(f))


class _KlapplistenDelegat(QStyledItemDelegate):
    """C-11: QSS-faehiger Delegat fuer Klapplisten, der Trennlinien
    (``QComboBox.insertSeparator``) wie Qts eigener Delegat als schmale
    Linie zeichnet statt als leere 44-px-Zeile."""

    @staticmethod
    def _trenner(index) -> bool:
        return index.data(Qt.ItemDataRole.AccessibleDescriptionRole) == "separator"

    def sizeHint(self, option, index):  # noqa: N802
        if self._trenner(index):
            from PySide6.QtCore import QSize
            return QSize(option.rect.width(), 9)
        return super().sizeHint(option, index)

    def paint(self, painter, option, index):
        if self._trenner(index):
            from PySide6.QtGui import QColor
            r = option.rect
            y = r.center().y()
            painter.save()
            painter.setPen(QColor("#3a3a3a"))
            painter.drawLine(r.left() + 6, y, r.right() - 6, y)
            painter.restore()
            return
        super().paint(painter, option, index)


#: Qt-Eigenschaft an einer Tabelle: Hoehe ist auf den Inhalt fixiert (CDX-74).
INHALT_HOEHE = "inhalt_hoehe"


def inhalt_hoehe_fixieren(tbl, minimum: int = 60, ersatz_zeile: int = 30) -> int:
    """CDX-74: Tabelle ohne eigenen Bildlauf auf Inhaltshoehe fixieren.

    Kopfzeile + 4 px Rahmen + Summe der Zeilenhoehen. Markiert die Tabelle
    (``INHALT_HOEHE``), damit ``_touch_masse`` nach dem Anheben der Zeilen
    im Touch-Modus neu bemisst. Gibt die gesetzte Hoehe zurueck."""
    hh = tbl.horizontalHeader()
    kopf = 0
    if hh is not None and not hh.isHidden():
        kopf = max(hh.height(), hh.sizeHint().height())
    h = kopf + 4
    for r in range(tbl.rowCount()):
        h += tbl.rowHeight(r) or ersatz_zeile
    h = max(h, int(minimum))
    tbl.setProperty(INHALT_HOEHE, True)
    tbl.setFixedHeight(h)
    return h


def _touch_masse(obj: QObject) -> None:
    """UI-119: was das Stylesheet nicht erreicht, beim Zeigen nachziehen.

    * A-11: Tabellenzeilen — die Hoehe kommt aus ``verticalHeader()``, nicht
      aus ``::item``; zu niedrige Standardhoehen werden auf 44 px gehoben.
    * C-11: Klapplisten bekommen einen QSS-faehigen Delegaten (44-px-Zeilen).
    * C-13: Ja/Nein-Abstand in Dialog-Knopfleisten >= 16 px (Qt nimmt sonst
      den Stil-Abstand von 6 px)."""
    try:
        if isinstance(obj, QTableView):
            vh = obj.verticalHeader()
            if vh is not None and vh.defaultSectionSize() < TABELLEN_ZEILE:
                vh.setDefaultSectionSize(TABELLEN_ZEILE)
            # CDX-74: auf Inhaltshoehe fixierte Tabellen (Snap-Editor) muessen
            # die groesseren Zeilen mitnehmen, sonst fehlen unten Zeilen.
            if obj.property(INHALT_HOEHE) is True:
                inhalt_hoehe_fixieren(obj)
        elif isinstance(obj, QComboBox):
            # C-11: ``QComboBox QAbstractItemView::item`` greift nur mit einem
            # QStyledItemDelegate — Qts eigener Menue-Delegat ignoriert das QSS.
            if not isinstance(obj.itemDelegate(), QStyledItemDelegate):
                obj.setItemDelegate(_KlapplistenDelegat(obj))
        elif isinstance(obj, QDialogButtonBox):
            lay = obj.layout()
            if lay is not None and lay.spacing() < KNOPF_ABSTAND:
                lay.setSpacing(KNOPF_ABSTAND)
    except Exception as e:                       # nie die Bedienung abbrechen
        print(f"[touch_keyboard] Touch-Masse: {e}")


def _oeffnen_wenn_gueltig(feld) -> None:
    try:
        from shiboken6 import isValid
        if not isValid(feld) or not feld.isVisible():
            return
        from src.ui import bildschirm_tastatur as bt
        _windows_tastatur_weg_fuer_ziffernblock(feld)
        bt.oeffnen(feld)
    except Exception as e:                       # nie die Bedienung abbrechen
        print(f"[touch_keyboard] Bildschirmtastatur: {e}")


def install(app: QApplication, touch: bool | None = None) -> bool:
    """Installiert Touch-Keyboard-Unterstützung.

    *touch*: True = erzwingen, False = deaktivieren, None = auto-erkennen.
    Gibt True zurück wenn Touch-Modus aktiv ist.

    Der Event-Filter (für WA_InputMethodEnabled) wird IMMER installiert,
    unabhängig vom Touch-Modus.
    """
    global _touch_mode, _filter_instance

    if touch is None:
        touch = detect_touch_screen()

    _touch_mode = bool(touch)

    # Filter immer installieren (WA_InputMethodEnabled braucht kein Touch-Modus)
    # — UI-111: nur einmal, auch wenn install() mehrfach laeuft.
    vorhanden = getattr(app, "_touch_keyboard_filter", None)
    if vorhanden is None:
        _filter_instance = OskEventFilter(app)
        app.installEventFilter(_filter_instance)
        app._touch_keyboard_filter = _filter_instance  # type: ignore[attr-defined]
    else:
        _filter_instance = vorhanden

    # Im Touch-Modus große ±-Buttons auf allen SpinBoxes aktivieren
    # und Windows TabTip-AutoInvoke im Registry aktivieren.
    if touch:
        _apply_touch_styles(app)
        _enable_tabtip_autoinvoke()
    else:
        _remove_touch_styles(app)

    return touch


def setze_touch_modus(an: bool) -> None:
    """UI-111: Touch-Zustand setzen, ohne Filter, Stylesheet oder Registry.

    Das Hauptfenster ruft das mit seinem ``touch``-Wert auf, BEVOR es seine
    Ansichten baut — so lesen Programmer, Laser-Bausteine und VC-Effekt-
    Editor denselben Zustand wie das Hauptfenster (vorher war
    ``is_touch_mode()`` immer False, weil ``install()`` nie lief)."""
    global _touch_mode
    _touch_mode = bool(an)


def is_touch_mode() -> bool:
    """True wenn Touch-Modus aktiv ist."""
    return _touch_mode
