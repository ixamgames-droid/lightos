"""LightOS Hauptfenster."""
from __future__ import annotations
import os
import json
import time
from src.core.paths import app_data_dir, probelauf_titelzusatz
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QLabel,
    QPushButton, QButtonGroup, QStackedWidget, QStatusBar,
    QMessageBox, QFileDialog, QTabWidget, QSizePolicy, QFrame,
    QMenu, QSlider, QInputDialog, QToolButton,
)
from PySide6.QtCore import Qt, QEvent, QPoint, QSize, QTimer, Signal
from PySide6.QtGui import (
    QAction, QKeySequence, QIcon, QPixmap, QColor, QPainter, QShortcut,
)
from src.core.app_state import get_state
from src.core.dmx.enttec_pro import find_enttec_port, port_art
from src.ui.views.patch_view import PatchView
from src.ui.views.programmer_view import ProgrammerView
from src.ui.views.playback_view import PlaybackView
from src.ui.views.curve_library_view import CurveLibraryView
from src.ui.views.output_view import OutputView
from src.ui.views.midi_view import MidiView
from src.ui.views.virtual_console_view import VirtualConsoleView
from src.ui.views.simple_desk import SimpleDeskView
from src.ui.views.efx_view import EfxView
from src.ui.views.rgb_matrix_view import RgbMatrixView
from src.ui.views.palette_view import PaletteView
from src.ui.views.function_manager_view import FunctionManagerView
from src.ui.views.show_manager_view import ShowManagerView
from src.ui.views.dmx_monitor_view import DmxMonitorView
from src.ui.views.fixture_group_view import FixtureGroupView
from src.ui.views.channel_groups_view import ChannelGroupsView
from src.ui.views.live_view import LiveView
from src.ui import dialog_hilfe
from src.ui.weak_slots import weak_slot
from src.ui import undo_kuerzel
from src.ui import leertaste_fokus
from src.ui import textfeld_vorrang
from src.ui.abbau import abbau_still, abbau_still_filter


# Recent files storage
_QtMessageBox = QMessageBox


class QMessageBox(_QtMessageBox):          # noqa: F811 — bewusst derselbe Name
    """UI-92: ``question`` mit FESTEN Beschriftungen fuer Speichern / Verwerfen /
    Abbrechen.

    ``QMessageBox.question`` nimmt die Texte der Standard-Knoepfe vom
    Betriebssystem. Unter Linux heisst „Discard“ je nach Oberflaeche
    „Schließen ohne zu Speichern“ — der Knopf der Speichern-Frage war damit
    abgeschnitten, und die Anleitung nennt ihn „Verwerfen“ (Bedientest QA-96).
    Hier heissen die drei Knoepfe ueberall gleich, und zwar so wie in der
    Anleitung.

    Als Unterklasse unter demselben Namen, damit jede Frage des Hauptfensters
    sie bekommt und die Stelle, an der Tests die Antwort einsetzen
    (``main_window.QMessageBox.question``), dieselbe bleibt. Alles andere
    (``information``, ``warning``, ``StandardButton`` …) ist unveraendert Qt.
    """

    FESTE_TEXTE = (
        (_QtMessageBox.StandardButton.Save, "Speichern"),
        (_QtMessageBox.StandardButton.Discard, "Verwerfen"),
        (_QtMessageBox.StandardButton.Cancel, "Abbrechen"),
    )

    @staticmethod
    def question(parent, title, text,
                 buttons=(_QtMessageBox.StandardButton.Yes
                          | _QtMessageBox.StandardButton.No),
                 defaultButton=_QtMessageBox.StandardButton.NoButton):
        box = _QtMessageBox(_QtMessageBox.Icon.Question, title, text, buttons, parent)
        for knopf, beschriftung in QMessageBox.FESTE_TEXTE:
            b = box.button(knopf)
            if b is not None:
                b.setText(beschriftung)
        if defaultButton != _QtMessageBox.StandardButton.NoButton:
            box.setDefaultButton(defaultButton)
        return _QtMessageBox.StandardButton(dialog_hilfe.ausfuehren(box))


def _recent_files_path() -> str:
    base = app_data_dir()
    try:
        os.makedirs(base, exist_ok=True)
    except Exception:
        pass
    return os.path.join(base, "recent.json")


def _load_recent_files() -> list[str]:
    path = _recent_files_path()
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [str(x) for x in data][:10]
    except Exception:
        pass
    return []


def _save_recent_files(paths: list[str]) -> None:
    try:
        with open(_recent_files_path(), "w", encoding="utf-8") as f:
            json.dump(paths[:10], f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[main_window] save recent error: {e}")


def _canon_path(p: str) -> str:
    """Kanonische Vergleichsform eines Pfades (case-/slash-/'..'-normalisiert).

    QOL-02: nur fuer den Dedup-Vergleich — der anzeigefaehige Originalpfad bleibt
    unveraendert erhalten (Autosave-Recovery liest weiter den echten Pfad).
    Bewusst OHNE `os.path.realpath`: das wuerde beim Show-Oeffnen Filesystem-I/O
    auf dem UI-Thread ausloesen (koennte auf langsamen Netz-Shares kurz blockieren).
    `abspath` ist rein string-/cwd-basiert und deckt Gross/Klein, Slash und '..' ab;
    Symlink-Aufloesung ist fuer Show-Dateien praktisch irrelevant.
    """
    try:
        return os.path.normcase(os.path.normpath(os.path.abspath(p)))
    except Exception:
        return os.path.normcase(os.path.normpath(p))


def _add_recent_file(path: str) -> list[str]:
    recents = _load_recent_files()
    # Move to front, dedup nach Kanonpfad: dieselbe Datei in anderer Schreibweise
    # (Gross/Klein, Slash-Richtung, Symlink) zaehlt als Duplikat. Der neu
    # hinzugefuegte Originalpfad wird zur Anzeige behalten.
    key = _canon_path(path)
    recents = [p for p in recents if _canon_path(p) != key]
    recents.insert(0, path)
    recents = recents[:10]
    _save_recent_files(recents)
    return recents


def _split_dirs(path: str) -> list[str]:
    """Ordner-Komponenten eines Pfades ohne Dateiname (Trenner-agnostisch)."""
    d = os.path.dirname(path)
    return [c for c in d.replace("\\", "/").split("/") if c]


#: UI-145: Kennzeichen ungespeicherter Aenderungen vor dem Fenstertitel.
TITEL_GEAENDERT = "* "

#: UI-145: laengste Beschriftung in „Zuletzt verwendet“ (Zeichen).
ZULETZT_MAX_ZEICHEN = 60


def _mitte_kuerzen(text: str, max_zeichen: int = ZULETZT_MAX_ZEICHEN) -> str:
    """UI-145: lange Namen in der Mitte mit „…“ kuerzen — Anfang und Endung
    bleiben lesbar, der volle Pfad steht im Tooltip. Ein Name mit 230
    Zeichen machte das Untermenue sonst bildschirmbreit."""
    if len(text) <= max_zeichen:
        return text
    vorne = (max_zeichen - 1) // 2
    hinten = max_zeichen - 1 - vorne
    return text[:vorne] + "…" + text[-hinten:]


def _recent_menu_labels(paths: list[str]) -> list[str]:
    """QOL-02: Menue-Beschriftungen fuer 'Zuletzt verwendet'.

    Standard = Dateiname. Teilen sich >=2 Eintraege denselben Dateinamen
    (z. B. dieselbe Show einmal in AppData und einmal im Projektordner), wird
    das *kuerzeste unterscheidende* Ordner-Suffix angehaengt, damit gleichnamige
    Shows aus verschiedenen Ordnern auseinanderzuhalten sind. Reine Funktion.
    """
    bases = [os.path.basename(p) or p for p in paths]
    groups: dict[str, list[int]] = {}
    for i, b in enumerate(bases):
        groups.setdefault(os.path.normcase(b), []).append(i)
    labels = list(bases)
    for idxs in groups.values():
        if len(idxs) < 2:
            continue  # eindeutiger Dateiname -> schlichtes basename
        dir_parts = [_split_dirs(paths[i]) for i in idxs]
        maxlen = max((len(p) for p in dir_parts), default=0)
        if maxlen == 0:
            continue  # keine Ordner-Info -> nichts zu unterscheiden
        # kleinstes k, fuer das die letzten k Ordner alle Eintraege eindeutig machen
        k = maxlen
        for kk in range(1, maxlen + 1):
            suffixes = [os.path.normcase("/".join(p[-kk:])) for p in dir_parts]
            if len(set(suffixes)) == len(suffixes):
                k = kk
                break
        for pos, i in enumerate(idxs):
            parts = dir_parts[pos]
            tail = os.sep.join(parts[-k:]) if parts else ""
            if not tail:
                continue
            prefix = "…" + os.sep if len(parts) > k else ""
            labels[i] = f"{bases[i]}  —  {prefix}{tail}"
    return labels


def _recovery_prompt_suppressed() -> bool:
    """QA-23: Autosave-Recovery-Prompt in headless-/Test-Umgebungen unterdruecken.

    ``_check_autosave_recovery`` oeffnet ein MODALES ``QMessageBox.question``.
    Unter ``QT_QPA_PLATFORM=offscreen`` (pytest, Tools, CI) beantwortet das
    niemand -> der MainWindow-Bau haengt bis in den pytest-Timeout, SOBALD auf
    dem Rechner eine echte ``%APPDATA%/LightOS/auto_save.lshow`` neuer als alle
    Recents liegt (zustandsabhaengiger Baseline-Bruch; Regressionstest:
    ``tests/test_autosave_recovery_headless.py``).

    Zwei Netze (analog ``LIGHTOS_NO_OUTPUT_THREAD``):
    - ``LIGHTOS_NO_RECOVERY_PROMPT`` — tests/conftest.py setzt es explizit;
    - Qt laeuft ohne Bildschirm (``qt_plattform.ohne_bildschirm``) — faengt
      Tools/Skripte ohne conftest ab.

    In der echten App ist beides nie aktiv -> Live-Recovery unveraendert.
    STAB-34: gefragt wird die Plattform, die Qt WIRKLICH benutzt — nicht die
    Umgebungsvariable (siehe ``_exit_prompt_suppressed``).
    """
    if os.environ.get("LIGHTOS_NO_RECOVERY_PROMPT"):
        return True
    from src.core.qt_plattform import ohne_bildschirm
    return ohne_bildschirm()


def _ladehinweise_text(hinweise) -> str:
    """STAB-37: Hinweise UNTER den Ladeproblemen desselben Dialogs — sichtbar
    getrennt, damit sie nicht unter „konnten nicht gelesen werden“ stehen.
    Leer, wenn es keine gibt."""
    if not hinweise:
        return ""
    gekuerzt = list(hinweise)[:5]
    rest = len(hinweise) - len(gekuerzt)
    return ("\n\nAußerdem (kein Verlust, nur zur Kenntnis):\n\n  • "
            + "\n  • ".join(gekuerzt)
            + (f"\n  … und {rest} weitere" if rest else ""))


def _exit_prompt_suppressed() -> bool:
    """"Show speichern?"-Abfrage beim Schliessen unterdruecken — NUR headless.

    Bewusst NICHT ``_recovery_prompt_suppressed()`` mitbenutzen: dessen
    ``LIGHTOS_NO_RECOVERY_PROMPT`` ist ein dokumentierter Schalter mit der
    Bedeutung „kein Autosave-Wiederherstellungsdialog beim Start". Wer ihn
    setzt, will NICHT, dass beim Beenden ungespeicherte Arbeit kommentarlos
    verworfen wird. Hier zaehlt deshalb allein die headless-Plattform, auf der
    ein modaler Dialog schlicht niemanden erreicht.

    STAB-34: „headless“ heisst die Plattform, auf der Qt WIRKLICH laeuft
    (``qt_plattform.ohne_bildschirm``) — nicht die Umgebungsvariable
    ``QT_QPA_PLATFORM``. Die las Qt nur beim Start; ein spaeter nachgeladenes
    Modul hatte sie in der sichtbaren App auf „offscreen“ gestellt, und ab dem
    ersten Laden einer Show wurde hier nie mehr gefragt.
    """
    from src.core.qt_plattform import ohne_bildschirm
    return ohne_bildschirm()


def _colored_icon(color: str, size: int = 16) -> QIcon:
    """Kleines farbiges Quadrat als Fallback-Icon."""
    px = QPixmap(size, size)
    px.fill(QColor(color))
    return QIcon(px)


class SectionButton(QPushButton):
    """
    Sektions-Toolbar-Button:
    Transparenter Hintergrund, gelbe Unterstreichung wenn aktiv.
    """
    # Kleiner Klick-Floor, damit der Button nie auf Null-Breite schrumpft
    # (nur Sicherheitsnetz fuer Touch/Maus-Trefferflaeche, siehe Review-Fix
    # unten - KEIN Text-Mindestbedarf mehr, siehe resizeEvent).
    _CLICK_FLOOR_PX = 56

    def __init__(self, text: str, icon_color: str = "#6F6F6F", kurz: str = ""):
        super().__init__(text)
        # UI-122 (Nachtrag UI-120): Kurzname fuer Platzmangel. Mit --touch und
        # 1280 px hiessen Patchen, Programmer und Playback alle „P…“. Passt der
        # volle Titel nicht, steht erst der Kurzname da (z. B. „Prog“), und erst
        # wenn auch der nicht passt, wird gekuerzt — vom Kurznamen aus.
        self._kurz = kurz
        # UI-15/Review-Fix (2026-07-02): voller Titel wird fuer sizeHint/Tooltip
        # und als Elide-Quelle in resizeEvent gebraucht - der aktuell angezeigte
        # Text() darf dafuer NICHT herangezogen werden, sonst entsteht eine
        # Schrumpf-Spirale (elidierter Text -> kleinere sizeHint -> noch mehr
        # Elide, ...).
        self._full_text = text
        self.setObjectName("sectionBtn")
        self.setCheckable(True)
        self.setFlat(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._icon_voll = _colored_icon(icon_color, 14)
        self.setIcon(self._icon_voll)
        self.setIconSize(QSize(14, 14))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setToolTip(text)
        self.setMinimumWidth(self._CLICK_FLOOR_PX)

    def _full_text_size_hint(self) -> QSize:
        # Nutzt Qts EIGENE sizeHint()-Berechnung (beruecksichtigt QSS-Padding,
        # Icon-Abstand, Checkable/Flat-Extras exakt so wie Qt sie tatsaechlich
        # anwendet) - dafuer den aktuell GESETZTEN Text() kurz gegen den vollen
        # Titel tauschen. Robuster als eine eigene, von QSS-Werten abgeleitete
        # Naeherungsrechnung (die bei 1440px zu 1-6px Diskrepanz gegenueber der
        # tatsaechlichen Layout-Zuteilung fuehrte -> unnoetiges Elide trotz
        # eigentlich ausreichend Platz).
        current = self.text()
        # UI-122: ohne Symbol (Platzmangel, s. resizeEvent) trotzdem MIT Symbol
        # messen — sonst schrumpfte die Wunschbreite mit (Rueckkopplung).
        ohne_symbol = self.icon().isNull() and not self._icon_voll.isNull()
        if current == self._full_text and not ohne_symbol:
            return super().sizeHint()
        self.blockSignals(True)
        QPushButton.setText(self, self._full_text)
        if ohne_symbol:
            QPushButton.setIcon(self, self._icon_voll)
        try:
            return super().sizeHint()
        finally:
            QPushButton.setText(self, current)
            if ohne_symbol:
                QPushButton.setIcon(self, QIcon())
            self.blockSignals(False)

    def sizeHint(self):  # noqa: N802
        # Breite aus dem VOLLEN Titel, nicht aus dem aktuell ggf. bereits
        # elidierten self.text() - sonst wuerde die sizeHint mit jedem
        # Elide-Zyklus weiter schrumpfen (Feedback-Schleife).
        return self._full_text_size_hint()

    def minimumSizeHint(self):  # noqa: N802
        # QPushButtons Basis-minimumSizeHint() haengt am aktuell GESETZTEN
        # Text() (nicht an unserem sizeHint()-Override) - QHBoxLayout kann sich
        # bei der Groessenzuteilung an minimumSizeHint() statt sizeHint()
        # orientieren, was sonst zu einem Rundungsfehler ggue. sizeHint()
        # fuehrt (bei 1440px beobachtet: Buttons zu schmal -> letztes Zeichen
        # elidiert, obwohl eigentlich ausreichend Platz vorhanden war). Fix:
        # identisch zu sizeHint().
        return self.sizeHint()

    # Review-Fix (2026-07-02, Befund 1/HIGH): die vorherige harte
    # setMinimumWidth(sizeHint) in showEvent() erzwang bei 900-1439px (Fenster
    # erlaubt setMinimumSize(900,600)) eine Summe an Mindestbreiten, die groesser
    # war als die verfuegbare Bar-Breite -> QHBoxLayout konnte die Buttons NICHT
    # mehr auf ihre Mindestbreite bringen und positionierte sie enger als deren
    # Summe -> sichtbare Ueberlappung (gemessen 1024x900: bis 47px, GM-Gruppe
    # ueberdeckte den letzten Button). Fix: KEIN harter Text-Mindestbreiten-Floor
    # mehr - stattdessen elidiert der Button seinen Text graceful auf die vom
    # Layout tatsaechlich zugewiesene Breite (nie Ueberlappung, nur "..."-Kuerzung
    # unterhalb ~1440px). Tooltip zeigt weiterhin immer den vollen Titel.
    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # "Chrome"-Breite (QSS-Padding, Icon+Abstand, Checkable/Flat-Extras) =
        # Differenz zwischen Qts eigener sizeHint() fuer den vollen Titel und
        # der reinen Textbreite - so bleibt das Elide-Budget konsistent mit
        # sizeHint()/minimumSizeHint() oben (kein zweiter, potenziell
        # abweichender Naeherungswert).
        full_text_w = self.fontMetrics().horizontalAdvance(self._full_text)
        chrome = max(self._full_text_size_hint().width() - full_text_w, 0)
        avail = self.width() - chrome
        # QFontMetrics.elidedText() kann selbst bei exakt horizontalAdvance()
        # wegen Glyph-Bearings noch kuerzen. Wenn unser konsistenter
        # sizeHint-Chrome exakt Platz meldet, ist der Volltext autoritativ.
        quelle = self._full_text
        # UI-122: reicht der Platz nicht einmal fuer den Kurznamen, faellt das
        # Farbsymbol weg (bei --touch und 1280 px: 53 px je Knopf) — der Name
        # ist wichtiger als der Farbpunkt.
        symbol_b = self.iconSize().width() + 4
        brauchte = self.fontMetrics().horizontalAdvance(self._kurz or self._full_text)
        ohne_symbol = avail < full_text_w and avail < brauchte
        if ohne_symbol:
            avail += symbol_b
        if ohne_symbol != self.icon().isNull():
            QPushButton.setIcon(self, QIcon() if ohne_symbol else self._icon_voll)
        if avail >= full_text_w:
            shown = self._full_text
        elif self._kurz:
            quelle = self._kurz
            shown = self.fontMetrics().elidedText(
                self._kurz, Qt.TextElideMode.ElideRight, max(avail, 0))
        else:
            shown = self.fontMetrics().elidedText(
                self._full_text, Qt.TextElideMode.ElideRight, max(avail, 0))
        # UI-25: nie ein reines "…" (unlesbar) — dann lieber die ersten Zeichen
        # ohne Ellipse zeigen (ein sinnvolles Kuerzel statt Punkte).
        # UI-122: auch „P…“ (ein Buchstabe + Punkte) ist nicht lesbar und war
        # bei drei Knoepfen gleich — dann die ersten beiden Zeichen.
        if quelle and len(shown.rstrip("…").rstrip(".")) < 2:
            shown = quelle[:2]
        if shown != self.text():
            self.setText(shown)


def _allocate_tab_widths(full: list[float], avail: float, floor: float) -> list[float]:
    """UI-25: faire Max-Min-Verteilung der Sektions-Tab-Breiten.

    Passt alles (``sum(full) <= avail``), bekommt jeder Tab seine volle Breite.
    Sonst: kurze Labels behalten ihren Volltext, nur die LANGEN Titel schrumpfen
    (Wasserfuellung auf ein gemeinsames Level) — kein Tab faellt unter ``floor``,
    solange der Platz reicht, und die Summe ueberschreitet ``avail`` NIE (kein
    Ueberlauf/Ueberlappung). Ersetzt die unfaire QHBoxLayout-Stauchung, die kurze
    Labels wie „E/A" zu reinem „…" verhungern liess. Reine Funktion.
    """
    n = len(full)
    if n == 0:
        return []
    full = [max(1.0, float(f)) for f in full]
    if sum(full) <= avail:
        return list(full)                       # alles passt -> jeder voll
    floor = max(1.0, float(floor))
    if avail <= n * floor:
        # Fenster unter Minimalgroesse: gleichmaessig aufteilen (kann < floor sein;
        # der Elide-Guard im Button verhindert dort ein reines "…").
        share = avail / n
        return [min(f, share) for f in full]
    # Wasserfuellung: Level L finden, sodass sum(clamp(L, floor, full_i)) == avail.
    lo, hi = floor, max(full)
    for _ in range(64):
        mid = (lo + hi) / 2.0
        if sum(min(max(mid, floor), f) for f in full) < avail:
            lo = mid
        else:
            hi = mid
    level = (lo + hi) / 2.0
    return [min(max(level, floor), f) for f in full]


def _verteilen_ab_minimum(full: list[float], need: list[float],
                          avail: float) -> list[float]:
    """UI-146: jeder Reiter bekommt mindestens ``need`` (lesbarer Name), der
    Rest fuellt gleichmaessig bis zur Vollbreite auf. Summe <= ``avail``."""
    rest = avail - sum(need)
    if rest <= 0:
        return list(need)
    lo, hi = 0.0, max(f - n for f, n in zip(full, need)) if full else 0.0
    for _ in range(64):
        mid = (lo + hi) / 2.0
        if sum(min(mid, f - n) for f, n in zip(full, need)) < rest:
            lo = mid
        else:
            hi = mid
    return [n + min(lo, f - n) for f, n in zip(full, need)]


class _SectionBar(QWidget):
    """Container NUR der Sektions-Tabs (Haupt-Navigation). Nimmt im aeusseren
    Bar-Layout als EIN Element genau den fuer die Tabs uebrigen Platz ein (schrumpft
    nach dem Stretch, vor den fixen GM/TAP-Widgets) und verteilt DIESE Breite intern
    FAIR (``_allocate_tab_widths``): kurze Labels behalten Volltext, nur lange Titel
    eliden, nie ein reines „…" — statt der unfairen QHBoxLayout-Stauchung, die „E/A"
    verhungern liess (UI-25). Die gemeldete ``sizeHint`` bleibt STABIL (Summe der
    Volltextbreiten), unabhaengig von den gesetzten Fixbreiten -> keine Rueckkopplung.
    """
    _SP = 0  # Innen-Spacing zwischen Tabs (wie die alte bar_layout-Spacing)

    # UI-146: Ueberlaufknopf „»“ (wie Browser-Reiter). Maus schmal, mit
    # Touch mindestens 44 px breit.
    _UEBERLAUF_B = 30
    _UEBERLAUF_B_TOUCH = 48

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tabs: list = []
        self._reflowing = False
        self._im_ueberlauf: list = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(self._SP)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        # UI-146: bei schmalem Fenster wandern Reiter, deren Name nicht mehr
        # lesbar hineinpasst, in dieses Menue statt auf „Bü Pa Pr“ zu stauchen.
        self._ueberlauf = QToolButton(self)
        self._ueberlauf.setObjectName("sectionOverflowBtn")
        self._ueberlauf.setText("»")
        self._ueberlauf.setToolTip("Weitere Bereiche")
        self._ueberlauf.setAutoRaise(True)
        self._ueberlauf.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._ueberlauf.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ueberlauf.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._ueberlauf_menue = QMenu(self._ueberlauf)
        self._ueberlauf_menue.setObjectName("sectionOverflowMenu")
        self._ueberlauf_menue.aboutToShow.connect(self._menue_fuellen)
        self._ueberlauf.setMenu(self._ueberlauf_menue)
        self._ueberlauf.hide()
        lay.addWidget(self._ueberlauf)

    def add_tab(self, btn) -> None:
        self._tabs.append(btn)
        lay = self.layout()
        lay.insertWidget(lay.indexOf(self._ueberlauf), btn)
        # Der aktive Reiter bleibt immer sichtbar: nach jedem Wechsel neu
        # verteilen (auch per Strg+Zahl oder aus dem Ueberlaufmenue).
        btn.toggled.connect(self._nach_wechsel)

    def _nach_wechsel(self, an: bool) -> None:
        if an:
            QTimer.singleShot(0, self._reflow)

    @staticmethod
    def _touch() -> bool:
        try:
            from src.ui.touch_keyboard import is_touch_mode
            return bool(is_touch_mode())
        except Exception:
            return False

    def _ueberlauf_breite(self) -> int:
        return self._UEBERLAUF_B_TOUCH if self._touch() else self._UEBERLAUF_B

    @staticmethod
    def _lesbar_breite(b) -> int:
        """UI-146: kleinste Breite, bei der der Reiter einen ganzen Namen
        zeigt — den Kurznamen aus UI-122 („Prog“, „VC“) oder, ohne Kurznamen,
        den vollen Titel. Darunter wuerde gekuerzt („Bü“), dann lieber in den
        Ueberlauf. Nie unter 44 px (Fingerbreite)."""
        voll = max(1, b._full_text_size_hint().width())
        if not b._kurz:
            return voll
        fm = b.fontMetrics()
        chrome = max(voll - fm.horizontalAdvance(b._full_text), 0)
        # Ohne Farbsymbol (faellt bei Platzmangel weg, s. SectionButton).
        ohne_symbol = chrome - (b.iconSize().width() + 4)
        brauchte = ohne_symbol + fm.horizontalAdvance(b._kurz) + 2
        return min(voll, max(44, brauchte))

    def ueberlauf_reiter(self) -> list:
        """Reiter, die gerade im Ueberlaufmenue stehen (Reihenfolge der Leiste)."""
        return list(self._im_ueberlauf)

    def _menue_fuellen(self) -> None:
        m = self._ueberlauf_menue
        m.clear()
        if self._touch():
            m.setStyleSheet("QMenu::item { min-height: 44px; padding: 4px 24px; }")
        else:
            m.setStyleSheet("")
        for b in self._im_ueberlauf:
            titel = b._full_text
            tip = b.toolTip()
            if tip and tip != titel:
                titel = f"{titel} ({tip})" if len(tip) > len(titel) else titel
            act = m.addAction(titel)
            act.setIcon(b._icon_voll)
            act.triggered.connect(b.click)

    def _full_widths(self) -> list[int]:
        return [max(1, b._full_text_size_hint().width()) for b in self._tabs]

    def sizeHint(self):  # noqa: N802
        fw = self._full_widths()
        return QSize(sum(fw) + self._SP * max(0, len(fw) - 1), self._hoehe())

    def minimumSizeHint(self):  # noqa: N802
        n = len(self._tabs)
        return QSize(SectionButton._CLICK_FLOOR_PX * n + self._SP * max(0, n - 1),
                     self._hoehe())

    def _hoehe(self) -> int:
        # UI-120 (Touch-Audit A-19): so hoch wie die Knoepfe (36 px, mit
        # --touch 52 px) — fest 34 px schnitt sie unten ab.
        return max([34] + [b.sizeHint().height() for b in self._tabs])

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._reflow()
        # Das aeussere Layout kann die finale Containerbreite erst nach diesem
        # Resize-Durchlauf festlegen. Ein zweiter Reflow im naechsten
        # Event-Loop-Takt verhindert, dass die pro Tab gesetzten Fixbreiten von
        # einer kurzzeitig kleineren Zwischengeometrie uebrig bleiben.
        QTimer.singleShot(0, self._reflow)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self._reflow)

    def _sichtbare_waehlen(self, tabs: list) -> tuple[list, list]:
        """UI-146: welche Reiter in der Leiste bleiben. Passen alle mit
        lesbarem Namen, bleiben alle. Sonst kommt ``»`` dazu, und von links
        bleiben so viele, wie lesbar passen — der aktive Reiter immer."""
        need = [self._lesbar_breite(b) for b in tabs]
        frei = self.width() - self._SP * max(0, len(tabs) - 1)
        if sum(need) <= frei or len(tabs) <= 1:
            return tabs, []
        platz = self.width() - self._ueberlauf_breite()
        aktiv = next((i for i, b in enumerate(tabs) if b.isChecked()), 0)
        behalten = {aktiv}
        summe = need[aktiv]
        for i in range(len(tabs)):
            if i == aktiv:
                continue
            extra = need[i] + self._SP
            if summe + extra <= platz:
                behalten.add(i)
                summe += extra
            else:
                break       # Reihenfolge der Leiste: ab hier alles ins Menue
        sichtbar = [b for i, b in enumerate(tabs) if i in behalten]
        ueber = [b for i, b in enumerate(tabs) if i not in behalten]
        return sichtbar, ueber

    def _reflow(self) -> None:
        if self._reflowing or not self._tabs:
            return
        # UI-146: Reiter im Ueberlauf sind nur hier versteckt — fuer die
        # Auswahl zaehlen sie mit. Von aussen versteckte bleiben draussen.
        tabs = [b for b in self._tabs
                if not b.isHidden() or b in self._im_ueberlauf]
        if not tabs:
            return
        self._reflowing = True
        try:
            tabs, ueber = self._sichtbare_waehlen(tabs)
            self._im_ueberlauf = ueber
            for b in tabs:
                if b.isHidden() and b in self._tabs:
                    b.show()
            for b in ueber:
                b.setFixedWidth(0)      # zaehlt nicht mehr zur Leistenbreite
                b.hide()
            ub = 0
            if ueber:
                ub = self._ueberlauf_breite()
                self._ueberlauf.setFixedSize(ub, max(1, self.height()))
                self._ueberlauf.show()
            else:
                self._ueberlauf.hide()
            avail = int(self.width() - ub - self._SP * max(0, len(tabs) - 1))
            full = [max(1, b._full_text_size_hint().width()) for b in tabs]
            if sum(full) <= avail:
                # UI-TABFLOOR: `setFixedWidth` haengt `setMinimumWidth(56)` aus —
                # kurze Titel ("E/A", "BPM") landeten dadurch bei 49/54 px und
                # unterschritten die im QSS zugesagte Touch-Klickflaeche. Den
                # Floor durchsetzen, solange die gefloorte Summe noch passt;
                # sonst bleibt der Alt-Pfad (kein Ueberlauf in die GM-Gruppe).
                floored = [max(SectionButton._CLICK_FLOOR_PX, w) for w in full]
                ints = floored if sum(floored) <= avail else list(full)
            else:
                widths = _allocate_tab_widths(full, avail, float(SectionButton._CLICK_FLOOR_PX))
                # UI-146: unterschreitet ein Reiter dabei seine lesbare Breite,
                # obwohl alle lesbar passen, je Reiter vom Lesbar-Minimum aus
                # verteilen (sonst „De…“ neben breiterem „Patchen“).
                need = [min(f, self._lesbar_breite(t)) for f, t in zip(full, tabs)]
                if (sum(need) <= avail
                        and any(w + 0.5 < n for w, n in zip(widths, need))):
                    widths = _verteilen_ab_minimum(full, need, avail)
                # Ganzzahlig OHNE die Summe (== avail) zu ueberschreiten: erst
                # ABRUNDEN (Summe <= avail), dann den Rest pixelweise an die
                # groessten Nachkommaanteile verteilen. Ein pro-Tab int(round())
                # wuerde mehrere aufrunden -> Summe > avail -> Tabs liefen ueber
                # den Container in die GM-Gruppe (Overlap-Befund dieser Zone).
                ints = [int(w) for w in widths]
                residual = avail - sum(ints)            # 0..n harmlose Rest-Pixel
                if residual > 0:
                    frac = sorted(range(len(widths)),
                                  key=lambda i: widths[i] - ints[i], reverse=True)
                    for i in frac[:residual]:
                        ints[i] += 1
            for b, wi in zip(tabs, ints):
                b.setFixedWidth(max(1, wi))
        finally:
            self._reflowing = False


class _AbzeichenFesteBreite(QLabel):
    """UI-108: Abzeichen (BPM-Modus AUTO/MAN/LOCK), dessen Breite fuer ALLE
    seine moeglichen Texte reicht.

    Vorher war es so breit wie der aktuelle Text. Wechselte er zur Laufzeit
    (z. B. Freeze -> LOCK), stand bis zum naechsten Layout-Durchlauf der lange
    Text in der alten Breite („🔒 LO“), und STOP ALL/BLACKOUT daneben sprangen
    bei jedem Wechsel um gut 20 px. Gemessen wird erst, wenn das Layout fragt —
    also mit der Schrift, die das Stylesheet dann wirklich gesetzt hat.

    Die Zustandstexte muessen kurz bleiben: die feste Breite gilt auch im
    AUTO-Start, und die Kopfleiste ist bei 1440 px knapp. Mit „🔒 LOCK“ fehlten
    ihr 12–20 px, und ein Bereichsknopf wurde gekuerzt („Virtual Cons…“)."""

    def __init__(self, texte, text: str = "", parent=None):
        super().__init__(text, parent)
        self._texte = tuple(texte)

    def _breite(self) -> int:
        # fm.size wie QLabel selbst (nicht horizontalAdvance): die beiden
        # koennen auseinanderliegen (beim frueheren 🔒 unter Windows um mehrere
        # Pixel).
        fm = self.fontMetrics()
        zeile = Qt.TextFlag.TextSingleLine

        def breit(t):
            return fm.size(zeile, t).width()
        rand = super().sizeHint().width() - breit(self.text())
        return max(breit(t) for t in self._texte) + max(rand, 0)

    def sizeHint(self):  # noqa: N802 (Qt-Name)
        s = super().sizeHint()
        s.setWidth(max(s.width(), self._breite()))
        return s

    def minimumSizeHint(self):  # noqa: N802 (Qt-Name)
        s = super().minimumSizeHint()
        s.setWidth(max(s.width(), self._breite()))
        return s


class _GmReglerOhneRad(QSlider):
    """UI-95: Grand-Master-Regler im Kiosk-Streifen.

    Das Mausrad verstellt ihn nur, wenn er den Fokus hat (Muster wie
    ``StufeAuswahl``) — und da er bewusst keinen Tastaturfokus bekommt (die
    Leertaste ist GO), heisst das: nie. Wer im Kiosk ueber den Streifen rollt,
    dunkelt nicht nebenbei die Buehne ab. Gezogen und geklickt wird normal."""

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class _KioskNotausMeldung(QLabel):
    """LAS-41: rote NOT-AUS-Bestaetigung im Kiosk (dort fehlt die
    Statusleiste). Freies Kind ueber dem oberen Rand des Ansichtsstapels;
    folgt dessen Lage per Ereignisfilter (``lege_an`` setzt das Fenster).
    Nimmt keinen Fokus und schluckt Mausereignisse — Qt reicht sie ohnehin
    nie an verdeckte Geschwister weiter, angenommen sieht auch das
    Elternfenster nichts davon."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(
            "QLabel{background:#b31414; color:#ffffff; font-weight:bold;"
            " padding:6px 10px; border-bottom:2px solid #ff5050;}")
        self.lege_an = lambda: None
        self.hide()

    # STAB-42 (Nachtrag): beobachtet den Ansichtsstapel; im Abbau (leeres
    # Woerterbuch, ``lege_an`` schon weg) still ``False``. Gesund unveraendert.
    @abbau_still_filter
    def eventFilter(self, obj, ev):  # noqa: N802 (Qt-Name)
        if ev.type() in (QEvent.Type.Resize, QEvent.Type.Move,
                         QEvent.Type.Show):
            self.lege_an()
        return False

    def mousePressEvent(self, ev):  # noqa: N802 (Qt-Name)
        ev.accept()

    def mouseReleaseEvent(self, ev):  # noqa: N802 (Qt-Name)
        ev.accept()

    def mouseDoubleClickEvent(self, ev):  # noqa: N802 (Qt-Name)
        ev.accept()


class StatusLeiste(QStatusBar):
    """VIZ-116 (6): Statusleiste, die eine Meldung auch beim ersten Zeigen
    vor die normalen Felder stellt.

    ``QStatusBar.showMessage`` blendet die normalen Felder nur aus, wenn sie
    gerade sichtbar sind. Kommt die Meldung („Show … geladen") vor dem ersten
    ``show()`` des Fensters, werden die Felder danach trotzdem gezeigt — und
    Meldung und „Enttec: nicht gefunden" lagen unten links uebereinander.
    Hier holt ``showEvent`` das Ausblenden nach; ``clearMessage`` (auch nach
    Ablauf der Zeit) bringt die Felder wie gewohnt zurueck."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._normale_felder: list = []

    def addWidget(self, widget, stretch=0):  # noqa: N802 (Qt-Name)
        self._normale_felder.append(widget)
        super().addWidget(widget, stretch)

    def insertWidget(self, index, widget, stretch=0):  # noqa: N802 (Qt-Name)
        self._normale_felder.append(widget)
        return super().insertWidget(index, widget, stretch)

    def removeWidget(self, widget):  # noqa: N802 (Qt-Name)
        if widget in self._normale_felder:
            self._normale_felder.remove(widget)
        super().removeWidget(widget)

    def showEvent(self, event):  # noqa: N802 (Qt-Name)
        super().showEvent(event)
        if not self.currentMessage():
            return
        for w in self._normale_felder:
            try:
                if w.isVisible():
                    w.hide()
                    # wie QStatusBar intern: „nicht vom Nutzer versteckt", damit
                    # clearMessage das Feld wieder zeigt
                    w.setAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide,
                                   False)
            except RuntimeError:
                pass


#: VJ-1f: Tastenkuerzel und Halter von „Bildschirme schwarz (alle)“.
VJ_SCHWARZ_KUERZEL = "Ctrl+Shift+B"
VJ_SCHWARZ_SLOT = "kuerzel:bildschirm_schwarz"


class MainWindow(QMainWindow):
    # UI-93: dieses Fenster verteilt Rueckgaengig/Wiederholen selbst (event());
    # eingebettete Ansichten schalten ihre eigenen Kuerzel dafuer ab.
    UNDO_KUERZEL_ZENTRAL = True
    # BPM-Aenderung kann aus Fremd-Threads (Audio) kommen -> Signal marshallt in UI.
    _bpm_changed_sig = Signal(float)
    # Modus/Quelle/Lock-Aenderung des BPM-Leaders -> Badge in der Top-Bar.
    _bpm_state_sig = Signal()
    # Page-Wechsel meldet die PlaybackEngine ggf. aus dem MIDI-Thread -> Signal
    # marshallt die Label-Aktualisierung in den UI-Thread (crash.log 2026-06-14:
    # MIDI-Thread fasste Widgets direkt an -> Access Violation).
    _page_changed_sig = Signal(int)
    # ★ Grand Master, GENAU DIESELBE Ursache wie eine Zeile darueber — und
    # damals uebersehen. `OutputManager.set_grand_master` ruft seine Callbacks
    # INLINE im aufrufenden Thread; der MidiMapper ruft es aus dem
    # MidiDispatch-Thread (ACTION_GRAND_MASTER). `_sync_header_gm` fasst danach
    # QSlider und QLabel direkt an. Das ausgelieferte APC-mini-Profil legt CC 56
    # — den Master-Fader — auf genau diese Aktion, es ist also kein Exotenpfad.
    _gm_changed_sig = Signal(float)
    # UI-58: Blackout kann aus Fremd-Threads kommen (Web, OSC, MIDI) — wie beim
    # Grand-Master nur emittieren, der Slot laeuft im UI-Thread.
    _blackout_changed_sig = Signal(bool)
    # LAS-31: der Laser-NOT-AUS wird auch aus Fremd-Threads ausgeloest (MIDI,
    # OSC, Web) — der Abonnent emittiert nur, Statuszeile und Kopfleisten-
    # Knopf werden im UI-Thread nachgefuehrt.
    _laser_estop_sig = Signal()
    # Marshallt beliebige State-Event-Zustellungen aus Worker-Threads (MIDI/OSC/
    # Web/Audio) in den UI-Thread. AutoConnection => Cross-Thread-Emits werden
    # gequeued, Emits aus dem UI-Thread laufen direkt.
    _emit_marshal_sig = Signal(object)

    def setWindowTitle(self, title: str) -> None:  # noqa: N802 (Qt-Name)
        """STAB-39: haengt den Probelauf-Hinweis an (leer in der echten App).
        UI-145: setzt bei ungespeicherten Aenderungen ``* `` davor."""
        self._titel_basis = title
        self._titel_anwenden()

    def _titel_anwenden(self) -> None:
        title = getattr(self, "_titel_basis", "LightOS")
        zusatz = getattr(self, "_probelauf_zusatz", "")
        if zusatz and not title.endswith(zusatz):
            title = title + zusatz
        # UI-145: Kennzeichen fuer ungespeicherte Aenderungen, wie in anderen
        # Programmen ein Stern. Titel, die es schon in Worten sagen
        # („wiederhergestellt (nicht gespeichert)“), bekommen keinen zweiten.
        if (getattr(self, "_titel_geaendert", False)
                and "nicht gespeichert" not in title):
            title = TITEL_GEAENDERT + title
        super().setWindowTitle(title)

    def _titel_markierung_pruefen(self) -> None:
        """UI-145: Stern im Fenstertitel an ``_has_unsaved_changes`` angleichen.
        Laeuft kurz nach jedem Rueckgaengig-Schritt, nach Laden/Speichern/Neu
        und gedrosselt im Hintergrund (Aenderungen ohne Undo-Schritt)."""
        try:
            import shiboken6
            if not shiboken6.isValid(self) or self.isMinimized():
                return
            geaendert = bool(self._has_unsaved_changes())
        except Exception:
            return
        if geaendert != getattr(self, "_titel_geaendert", False):
            self._titel_geaendert = geaendert
            self._titel_anwenden()
            try:
                self.setProperty("ungespeichert", geaendert)
            except RuntimeError:
                pass

    def _titel_markierung_spaeter(self) -> None:
        t = getattr(self, "_titel_timer", None)
        if t is not None:
            try:
                t.start()
            except RuntimeError:
                pass

    def __init__(self, kiosk: bool = False, touch: bool = False):
        super().__init__()
        self._state = get_state()
        # UI-Marshaller registrieren, BEVOR irgendein Worker-Thread Events feuert:
        # _emit aus Fremd-Threads ruft danach _run_in_ui (Qt-Queued) statt direkt
        # Widget-Code im Fremd-Thread (Crash-Quelle, Audit B1/C8).
        self._emit_marshal_sig.connect(self._run_in_ui)
        self._state.set_ui_marshaller(self._emit_marshal_sig.emit)
        # GM-THREAD: vor dem Aufbau der Kopfleiste verbinden — das Abonnement
        # unten emittiert nur noch, der Slot laeuft garantiert im UI-Thread.
        self._gm_changed_sig.connect(self._sync_header_gm)
        self._blackout_changed_sig.connect(self._sync_blackout_button)
        self._laser_estop_sig.connect(self._on_laser_estop_ui)
        self._state.subscribe(self._on_state_event)
        # QA-97: beim Abbau wieder abmelden — sonst bekommt ein totes Fenster
        # weiter jedes State-Ereignis (Tests bauen viele Fenster je Prozess).
        self.destroyed.connect(
            lambda *_a, st=self._state, cb=self._on_state_event: st.unsubscribe(cb))
        self._visualizer_window = None
        self._current_show_path: str | None = None
        # DEMO-8: Dateiname, den „Speichern unter" nach dem Oeffnen einer
        # Demo-Show vorschlaegt (die Demo selbst hat keinen Pfad).
        self._demo_dateiname: str | None = None
        self._kiosk_mode = kiosk
        self._touch_mode = touch
        # UI-111: EIN Touch-Zustand — vor dem Bau der Ansichten, die
        # ``touch_keyboard.is_touch_mode()`` lesen (Programmer, Laser, VC).
        try:
            from src.ui.touch_keyboard import setze_touch_modus
            setze_touch_modus(bool(touch))
        except Exception as e:
            print(f"[main_window] ERROR: Touch-Zustand: {e}")
        # UI-83: Drei-Finger-Tippen fuehrt die gewaehlte Aktion hier aus
        # (Fenster nur schwach gehalten; im Kiosk nie).
        try:
            from PySide6.QtWidgets import QApplication
            from src.ui.weak_slots import weak_slot_fwd
            _zs = getattr(QApplication.instance(), "_ui110_ziehen_scrollen", None)
            if _zs is not None and not kiosk:
                _zs.drei_finger_rueckruf = weak_slot_fwd(self._drei_finger_aktion)
        except Exception as e:
            print(f"[main_window] ERROR: Drei-Finger-Geste: {e}")

        # STAB-39: ohne echte Daten (Wegwerf-Ordner) traegt JEDER Titel den
        # Probelauf-Hinweis — einmal festgestellt, ``setWindowTitle`` haengt an.
        self._probelauf_zusatz = probelauf_titelzusatz()
        self.setWindowTitle("LightOS")
        self.resize(1400, 900)
        self.setMinimumSize(900, 600)

        self._apply_theme()
        # UI-145: Stern im Titel. Kurz nach einem Undo-Schritt pruefen
        # (``_titel_timer``), sonst gedrosselt alle 3 s fuer Aenderungen, die
        # keinen Undo-Schritt anlegen.
        self._titel_geaendert = False
        self._titel_timer = QTimer(self)
        self._titel_timer.setSingleShot(True)
        self._titel_timer.setInterval(300)
        self._titel_timer.timeout.connect(self._titel_markierung_pruefen)
        self._titel_poll = QTimer(self)
        self._titel_poll.setInterval(3000)
        self._titel_poll.timeout.connect(self._titel_markierung_pruefen)
        self._titel_poll.start()
        # UI-145: Meldungen (Fehler, Warnungen, Rueckfragen) mittig ueber dem
        # Hauptfenster statt dort, wo der Fenstermanager sie hinlegt.
        try:
            from src.ui.dialog_hilfe import meldungen_mittig_halten
            self._meldungen_mittig = meldungen_mittig_halten(self)
        except Exception as e:
            print(f"[main_window] Meldungen mittig: {e}")
        self._setup_menubar()
        self._build_ui()
        self._setup_statusbar()
        self._check_hardware()
        # ★ OUT-51: Bis hierhin lief diese Pruefung nur beim Start und nach dem
        # Output-Dialog. Ein Adapter, der WAEHREND der Show ausfaellt — Kabel
        # raus, USB-Wackler, Netz weg — blieb in der Anzeige also fuer immer
        # „aktiv". Ein Ausfall, den man nur bemerkt, indem man das Fenster neu
        # oeffnet, ist keine Anzeige. Der Timer haengt am Fenster und stirbt
        # mit ihm; die Pruefung selbst kostet im Live-Fall nur dict-Zugriffe
        # (s. `_check_hardware` zur ausgelagerten Port-Enumeration).
        self._hw_timer = QTimer(self)
        self._hw_timer.setInterval(2000)
        # Bound-Method statt Lambda: ein `self` fangendes Lambda haelt das
        # Fenster GC-unsichtbar fest (Fallenklasse STAB-09/10).
        self._hw_timer.timeout.connect(self._check_hardware)
        self._hw_timer.start()
        # NET-15: DMX-Fernsteuerung (Art-Net/sACN-Eingang -> Executor/GM/GO).
        # Laedt die gespeicherte Zuordnung und richtet die Uebergabe in den
        # GUI-Thread ein; Empfaenger starten nur, wenn sie aktiv gespeichert ist.
        try:
            from src.core.dmx import fernsteuerung
            fernsteuerung.beim_start()
        except Exception as e:
            print(f"[main_window] DMX-Fernsteuerung: {e}")
        # OSC-06: gespeicherte freie OSC-Zuordnungen + Rueckmeldung laden und
        # die Uebergabe OSC-Thread -> GUI-Thread einrichten. Startet keinen
        # Server (der OSC-Eingang bleibt opt-in ueber das Menue).
        try:
            from src.core.osc import osc_zuordnung
            osc_zuordnung.beim_start()
        except Exception as e:
            print(f"[main_window] OSC-Zuordnungen: {e}")

        # OUT-70: Hinweis in der Statusleiste, wenn im Betrieb ein bekanntes
        # DMX-Interface eingesteckt wird. Sucht in einem Hilfs-Thread, rein
        # lesend, hoechstens alle 5 s; abschaltbar im Menue „Ausgabe“.
        from src.ui.interface_hinweis import InterfaceHinweis, ABFRAGE_MS
        self._interface_hinweis = InterfaceHinweis(
            self.statusBar(), self._interface_hinweis_klick,
            aktiv=self._interface_hinweis_an)
        self._interface_timer = QTimer(self)
        self._interface_timer.setInterval(ABFRAGE_MS)
        self._interface_timer.timeout.connect(self._interface_hinweis.takt)
        self._interface_timer.start()

        # LAS-31: fester Laser-NOT-AUS oben rechts (im Kiosk eigener Streifen).
        self._build_laser_notaus()

        # UI-136: im Touch-Modus einmal pruefen, ob System-Gesten die Finger
        # vor LightOS abfangen (nur lesen; Hinweis wegklickbar, Kiosk: Statuszeile).
        if touch:
            QTimer.singleShot(1500, self, self._system_gesten_pruefen)

        # Kiosk-Modus: Menubar + Statusbar ausblenden, direkt zur Virtual Console
        if kiosk:
            self.menuBar().hide()
            self.statusBar().hide()
            # Section-Bar verstecken (nur VC sichtbar lassen)
            if hasattr(self, "_section_bar"):
                self._section_bar.hide()
            if hasattr(self, "_command_line") and self._command_line:
                self._command_line.hide()
            # Wechsel zu Virtual Console Section
            try:
                vc_idx = next((i for i, b in enumerate(self._section_btns)
                              if "Virtual" in b.text()), 3)
                self._stack.setCurrentIndex(vc_idx)
            except Exception:
                pass

        # Subscribe an zentralen Sync-Event-Bus
        try:
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            # QA-97: an die Lebenszeit des Fensters gebunden (subscribe_widget).
            # Mit plain subscribe() blieben die Abos eines abgebauten Fensters
            # im globalen Bus: ein totes Fenster verbrauchte weiter den
            # Sperrzonen-Wechselhinweis, und sein NOT-AUS-Abonnent warf in
            # jedem LASER_ESTOP.
            def abo(ev, cb, _sync=sync):
                _sync.subscribe_widget(ev, self, cb)
            abo(SyncEvent.REFRESH_ALL, self._on_refresh_all)
            abo(SyncEvent.SHOW_LOADED, self._on_show_loaded)
            # Validation-Banner bei relevanten Aenderungen aktualisieren
            abo(SyncEvent.PATCH_CHANGED, lambda *_: self._refresh_validation_banner())
            abo(SyncEvent.SHOW_LOADED, lambda *_: self._refresh_validation_banner())
            abo(SyncEvent.REFRESH_ALL, lambda *_: self._refresh_validation_banner())
            # ISO-01: Fremdwert-Badges bei Simple-Desk-(DMX) und Programmer-Aenderung
            # sowie bei Show-Wechsel/Refresh aktualisieren.
            abo(SyncEvent.DMX_CHANGED, lambda *_: self._refresh_foreign_badges())
            abo(SyncEvent.PROGRAMMER_CHANGED, lambda *_: self._refresh_foreign_badges())
            abo(SyncEvent.SHOW_LOADED, lambda *_: self._refresh_foreign_badges())
            abo(SyncEvent.REFRESH_ALL, lambda *_: self._refresh_foreign_badges())
            # UXT-09: Laser-NOT-AUS unmissverständlich bestätigen (egal woher
            # ausgelöst) — prominenter, nicht-blockierender Statuszeilen-Alarm.
            # LAS-31: ueber ein Signal, weil MIDI/OSC aus ihrem Thread ausloesen.
            abo(SyncEvent.LASER_ESTOP, self._laser_estop_melden)
        except Exception as e:
            print(f"[main_window] sync subscribe error: {e}")

        # Auto-Save: alle 5 Minuten Show als auto_save.lshow speichern
        self._setup_autosave()
        # Initial: Validation-Banner einmal pruefen
        QTimer.singleShot(1000, self._refresh_validation_banner)
        # Initial: Fremdwert-Badges (ISO-01) einmal aktualisieren
        QTimer.singleShot(800, self._refresh_foreign_badges)
        # Beim Start: pruefen ob Wiederherstellung noetig. QA-23: headless/
        # Tests gar nicht erst schedulen (kein haengender Timer im Teardown);
        # das autoritative Netz ist der Guard in _check_autosave_recovery.
        if not _recovery_prompt_suppressed():
            QTimer.singleShot(500, self._check_autosave_recovery)
        # MIDI-Eingaenge automatisch verbinden (APC mini etc.) — beim Start und
        # periodisch, damit auch nachtraeglich eingestecktes Geraet erkannt wird.
        QTimer.singleShot(800, self._auto_connect_midi)
        self._midi_autoconnect_timer = QTimer(self)
        self._midi_autoconnect_timer.timeout.connect(self._auto_connect_midi)
        self._midi_autoconnect_timer.start(4000)

    # ── MIDI Auto-Connect ───────────────────────────────────────────────────────

    def _auto_connect_midi(self):
        """Öffnet automatisch alle verfügbaren MIDI-Eingänge, damit Controller
        (z.B. APC mini) ohne manuelles 'Input öffnen' in der MIDI-Ansicht
        reagieren — Voraussetzung für MIDI-Teach und Live-Feedback der VC.

        TOOL-27: ``LIGHTOS_NO_MIDI_AUTOCONNECT=1`` schaltet das ab. Werkzeuge,
        die ein Hauptfenster in ihrer Sandbox bauen, sollen die MIDI-Geräte des
        Rechners nicht von selbst öffnen (unter Windows sind Eingänge exklusiv
        — die laufende App bekäme ihren Controller nicht mehr)."""
        if os.environ.get("LIGHTOS_NO_MIDI_AUTOCONNECT"):
            return
        try:
            from src.core.midi.midi_manager import get_midi_manager
            mm = get_midi_manager()
            before = set(getattr(mm, "_inputs", {}).keys())
            mm.open_all_inputs()
            # MTC-04: Timecode aus der gemeinsamen Empfangsschleife (rtmidi und
            # WinMM) lesen und Timecode-Cues ausloesen. Idempotent.
            try:
                from src.core.timecode.mtc_cues import verdrahten
                verdrahten(mm)
            except Exception as e:
                print(f"[main_window] MTC-Cues: {e}")
            new = set(getattr(mm, "_inputs", {}).keys()) - before
            if new:
                print(f"[main_window] MIDI auto-connect: {sorted(new)}")
            # MIDI-19: ein erkanntes APC mini mk2 bekommt seine LED-Rueckmeldung
            # von selbst (auch nach spaeterem Einstecken) — bisher oeffnete nur
            # der Knopf „APC LEDs" den Ausgang.
            vc = getattr(self, "_vc_view", None)
            auto = getattr(vc, "apc_leds_automatisch", None)
            if callable(auto):
                try:
                    auto()
                except Exception as e:
                    print(f"[main_window] APC LEDs automatisch: {e}")
        except Exception as e:
            print(f"[main_window] MIDI auto-connect error: {e}")

    # ── Theme ─────────────────────────────────────────────────────────────────

    def _apply_theme(self):
        from src.core.paths import programm_datei   # XPLAT-47: auch gefroren
        theme_path = os.path.normpath(programm_datei("assets", "themes", "dark.qss"))
        qss = ""
        if os.path.exists(theme_path):
            with open(theme_path, "r", encoding="utf-8") as f:
                qss = f.read()
        # UI-140: weisser Haken im AN-Zustand (absoluter Pfad, darum nicht in dark.qss)
        try:
            from src.ui.haken_stil import haken_qss
            qss += "\n" + haken_qss(bool(getattr(self, "_touch_mode", False)))
        except Exception as e:
            print(f"[main_window] ERROR: Haken-QSS: {e}")
        # Touch-Mode: Buttons + Slider + Items vergroessern via Override
        if getattr(self, "_touch_mode", False):
            qss += "\n/* Touch-Mode Override */\n"
            qss += (
                "QPushButton { min-height: 38px; padding: 6px 14px; font-size: 14px; }\n"
                # UI-113 (Touch-Audit A-02): Regler >= 40 px, Griff 36 px (vorher
                # 15 px hoch, Griff 14 px). Der Grand Master in der 34 px hohen
                # Kopfleiste bekommt eigene Werte (32 px), damit sie nicht platzt.
                "QSlider:horizontal { min-height: 40px; }\n"
                "QSlider:vertical { min-width: 40px; }\n"
                "QSlider::handle:horizontal { width: 36px; height: 36px; "
                "margin: -15px 0; border-radius: 18px; }\n"
                "QSlider::handle:vertical { width: 36px; height: 36px; "
                "margin: 0 -15px; border-radius: 18px; }\n"
                "QSlider#gmSlider { min-height: 32px; max-height: 32px; }\n"
                # UI-120 (A-04): TAP so hoch wie STOP ALL/BLACKOUT (44 px statt 52)
                # UI-137: links/rechts 6 px statt 14 px — sonst „TAF“
                "QPushButton#tapBtn { padding: 2px 6px; }\n"
                # UI-120: Sektionsknoepfe fuellen die 54 px hohe Leiste (52 px
                # Trefferflaeche, die gelbe Linie bleibt am unteren Rand).
                "QPushButton#sectionBtn { min-height: 50px; max-height: 50px; }\n"
                "QSlider#gmSlider::handle:horizontal { width: 30px; height: 30px; "
                "margin: -12px 0; border-radius: 15px; }\n"
                "QListWidget::item, QTreeWidget::item, QTableWidget::item { "
                "min-height: 36px; padding: 6px; }\n"
                "QComboBox { min-height: 38px; font-size: 14px; }\n"
                "QTabBar::tab { min-height: 40px; padding: 8px 16px; font-size: 13px; }\n"
                "QSpinBox, QDoubleSpinBox, QLineEdit { min-height: 32px; font-size: 13px; }\n"
            )
            # UI-112 (C-02/D-16): grosse −/+-Knoepfe an Zahlenfeldern, groessere
            # Haken in den Seitenspalten — Regeln in touch_keyboard (eine Quelle).
            try:
                from src.ui.touch_keyboard import touch_qss
                qss += touch_qss()
            except Exception as e:
                print(f"[main_window] ERROR: Touch-QSS Zahlenfelder: {e}")
        self.setStyleSheet(qss)

    # ── Menu bar ──────────────────────────────────────────────────────────────

    def _setup_menubar(self):
        mb = self.menuBar()

        # Datei
        fm = mb.addMenu("&Datei")
        a = fm.addAction("Neue Show")
        a.setShortcut(QKeySequence.StandardKey.New)
        a.triggered.connect(self._new_show)

        a = fm.addAction("Öffnen...")
        a.setShortcut(QKeySequence.StandardKey.Open)
        a.triggered.connect(self._open_show)

        # DEMO-8: mitgelieferte Demo-Shows (Liste entsteht bei jedem Aufklappen
        # neu — im Quellbetrieb koennen sie waehrend der Sitzung dazukommen).
        self._demo_menu = QMenu("Demo-Show öffnen", self)
        self._demo_menu.setToolTipsVisible(True)
        self._demo_menu.aboutToShow.connect(self._rebuild_demo_menu)
        fm.addMenu(self._demo_menu)
        self._rebuild_demo_menu()

        a = fm.addAction("Speichern")
        a.setShortcut(QKeySequence.StandardKey.Save)
        a.triggered.connect(self._save_show)

        a = fm.addAction("Speichern unter...")
        a.triggered.connect(self._save_show_as)

        # Recent files submenu
        fm.addSeparator()
        self._recent_menu = QMenu("Zuletzt verwendet", self)
        fm.addMenu(self._recent_menu)
        self._rebuild_recent_menu()

        # STAB-32: versionierte Sicherungen
        a = fm.addAction("Ältere Version öffnen…")
        a.triggered.connect(self._aeltere_version_oeffnen)

        # XML-Workspace Import
        fm.addSeparator()
        a = fm.addAction("XML-Workspace importieren...")
        a.triggered.connect(self._import_qxw)
        # VIZ-56: MVR (Austauschformat anderer Lichtprogramme) — Geraete in den
        # Patch, Positionen/Drehungen ins 3D.
        a = fm.addAction("MVR-Datei importieren …")
        a.setToolTip(
            "Geräte samt Position und Ausrichtung aus einer MVR-Datei (z. B. "
            "aus grandMA, Vectorworks, Capture) übernehmen. Es folgt eine "
            "Vorschau; vorhandene Geräte bleiben unverändert.")
        a.triggered.connect(lambda: self._import_mvr())
        self._act_mvr_import = a
        a = fm.addAction("MVR-Datei exportieren …")
        a.setToolTip(
            "Den Patch samt Position und Ausrichtung im 3D als MVR-Datei "
            "speichern — zum Öffnen in grandMA, Vectorworks, Capture & Co. "
            "Eigene Profile reisen als GDTF mit.")
        a.triggered.connect(lambda: self._export_mvr())
        self._act_mvr_export = a

        # Show pruefen & reparieren
        fm.addSeparator()
        a = fm.addAction("Show prüfen && reparieren...")
        a.setShortcut("Ctrl+Shift+R")
        a.triggered.connect(self._validate_show)

        # F-10: Auto-Save-Intervall konfigurierbar
        a = fm.addAction("Auto-Save-Intervall...")
        a.triggered.connect(self._configure_autosave_interval)

        fm.addSeparator()
        fm.addAction("Beenden").triggered.connect(self.close)

        # Bearbeiten (Undo/Redo)
        em = mb.addMenu("&Bearbeiten")
        self._act_undo = em.addAction("Rückgängig")
        # UI-93: feste Belegung statt StandardKey — setShortcut(StandardKey.Redo)
        # nahm nur die ERSTE Bindung der Plattform, unter X11 fehlte Strg+Y.
        self._act_undo.setShortcuts(undo_kuerzel.undo_folgen())
        self._act_undo.triggered.connect(self._do_undo)
        self._act_redo = em.addAction("Wiederholen")
        self._act_redo.setShortcuts(undo_kuerzel.redo_folgen())
        self._act_redo.triggered.connect(self._do_redo)
        # UI-93: der Layout-Verlauf der Virtual Console meldet sich nicht von
        # selbst — vor dem Aufklappen nachsehen, welcher Schritt der naechste ist.
        em.aboutToShow.connect(self._refresh_undo_labels)
        em.addSeparator()
        a = em.addAction("Verlauf löschen")
        a.triggered.connect(self._clear_undo_history)
        try:
            from src.core.undo import get_undo_stack
            self._undo_stack = get_undo_stack()
            self._undo_stack.subscribe(self._refresh_undo_labels)
            self._refresh_undo_labels()
        except Exception as e:
            print(f"[main_window] undo init: {e}")
            self._undo_stack = None

        # Ansicht
        am = mb.addMenu("&Ansicht")
        a = am.addAction("Alle Views aktualisieren")
        a.setShortcut("F5")
        a.triggered.connect(self._refresh_all_views)
        am.addAction("Musik-Fenster (Now Playing)").triggered.connect(self._open_music_window)
        if not self._kiosk_mode:
            # UI-83: Uebersicht der Finger-Gesten mit Schaltern (Kiosk: kein
            # Weg in die Einstellungen).
            am.addSeparator()
            am.addAction("Touch-Gesten…").triggered.connect(self._open_gesten_dialog)

        # Show
        sm = mb.addMenu("&Show")
        a = sm.addAction("Cue aufnehmen")
        a.setShortcut("R")
        a.triggered.connect(self._quick_record_cue)

        # Page-Wechsel (T0.1 Multi-Page)
        a = sm.addAction("Nächste Page")
        a.setShortcut("Ctrl+PgDown")
        a.triggered.connect(self._page_next)
        a = sm.addAction("Vorherige Page")
        a.setShortcut("Ctrl+PgUp")
        a.triggered.connect(self._page_prev)

        # Programmer-Hotkeys (T0.2)
        pm = mb.addMenu("&Programmer")
        pm.setToolTipsVisible(True)   # UI-140: „Farbe macht automatisch hell“
        a = pm.addAction("Highlight (selektierte Fixtures voll an)")
        a.setShortcut("H")
        a.triggered.connect(self._global_highlight)
        a = pm.addAction("Lowlight (nicht-selektierte dimmen)")
        a.setShortcut("Shift+H")
        a.triggered.connect(self._global_lowlight)
        a = pm.addAction("Programmer leeren")
        a.setShortcut("Escape")
        a.triggered.connect(self._global_clear_programmer)
        pm.addSeparator()
        a = pm.addAction("Selektion kopieren")
        a.setShortcut("Ctrl+C")
        a.triggered.connect(self._global_copy_programmer)
        a = pm.addAction("Selektion einfügen")
        a.setShortcut("Ctrl+V")
        a.triggered.connect(self._global_paste_programmer)
        pm.addSeparator()
        a = pm.addAction("Snapshot aufnehmen")
        a.setShortcut("Ctrl+Shift+S")
        a.triggered.connect(self._quick_snapshot)
        pm.addSeparator()
        # Strikte Trennung Farbe/Dimmer: ist der Schalter AUS, macht eine reine Farbe
        # den Dimmer NICHT automatisch auf (Helligkeit kommt nur aus Dimmer-Snaps/
        # -Effekten/Mastern). AN = altes Verhalten "Farbe heisst sichtbar" (4a²).
        self._act_implicit = pm.addAction("Farbe macht automatisch hell")
        self._act_implicit.setCheckable(True)
        self._act_implicit.setToolTip(
            "AN: eine gesetzte Farbe ohne eigenen Dimmer wird automatisch sichtbar "
            "(Dimmer auf voll).\nAUS (Standard): strikte Trennung — Farbe setzt nur "
            "Farbe, Helligkeit kommt aus Dimmer-Snaps/-Effekten/Master.")
        self._act_implicit.setChecked(bool(getattr(self._state, "implicit_brightness", False)))
        self._act_implicit.toggled.connect(self._on_toggle_implicit_brightness)

        # Datenbank
        dbm = mb.addMenu("&Datenbank")
        dbm.addAction("Fixtures importieren (XML)...").triggered.connect(self._open_qxf_import)
        # FM-53: freie Geraete-Bibliothek laden (QLC+/OFL) — nur nach Zustimmung
        dbm.addAction("Geräte-Bibliothek herunterladen...").triggered.connect(
            self._open_bibliothek_download)
        dbm.addSeparator()
        dbm.addAction("Neues Fixture-Profil...").triggered.connect(self._open_fixture_editor)
        # UI-74: ein gespeichertes Profil wieder oeffnen — vorher gab es nur
        # „Neu", ein Tippfehler im eigenen Profil war nicht mehr zu beheben.
        dbm.addAction("Fixture-Profil bearbeiten...").triggered.connect(
            self._open_profil_auswahl)
        # FM-80: eigene LED-Matrix gefuehrt anlegen.
        dbm.addAction("LED-Matrix-Assistent...").triggered.connect(
            self._open_matrix_assistent)

        # Ausgabe
        om = mb.addMenu("&Ausgabe")
        om.setToolTipsVisible(True)   # UI-140: Erklaerungen der Schalter
        om.addAction("Konfigurieren...").triggered.connect(self._open_output_config)
        om.addAction("Channel-Modifier...").triggered.connect(self._open_channel_modifiers)
        om.addAction("Interface einrichten…").triggered.connect(
            self._interface_hinweis_klick)
        # VJ-1e: Bildschirm-Fixtures (Monitor/Beamer) — Ausgabefenster je
        # Bildschirm einzeln an/aus, Monitor, Weiss-Grenze, Texte.
        _act_vj = om.addAction("Bildschirme (VJ)…")
        _act_vj.setToolTip(
            "Bildschirme und Beamer als Geräte: Monitor wählen, Ausgabe je "
            "Bildschirm ein- oder ausschalten, Weiß-Grenze und Texte.")
        _act_vj.triggered.connect(lambda: self.vj_bildschirme_oeffnen())
        # VJ-1f: Tastenkuerzel „alle Bildschirme schwarz“ (einrastend). Wirkt
        # nur auf die Bildschirm-Ausgabe, nie auf DMX-Lampen.
        self._act_vj_schwarz = om.addAction("Bildschirme schwarz (alle)")
        self._act_vj_schwarz.setCheckable(True)
        self._act_vj_schwarz.setShortcut(VJ_SCHWARZ_KUERZEL)
        self._act_vj_schwarz.setToolTip(
            "Alle Bildschirme und Beamer sofort schwarz, nochmal = wieder an. "
            f"Kürzel {VJ_SCHWARZ_KUERZEL}. Lampen bleiben unberührt.")
        self._act_vj_schwarz.triggered.connect(self.vj_schwarz_umschalten)
        om.aboutToShow.connect(self._vj_schwarz_anzeige)
        self._act_interface_hinweis = om.addAction(
            "Hinweis bei neuem DMX-Interface")
        self._act_interface_hinweis.setCheckable(True)
        self._act_interface_hinweis.setChecked(self._interface_hinweis_an())
        self._act_interface_hinweis.setToolTip(
            "Meldet in der Statusleiste, wenn ein bekanntes DMX-Interface "
            "eingesteckt wird. Eingerichtet wird nichts von selbst.")
        self._act_interface_hinweis.triggered.connect(
            self._interface_hinweis_schalten)
        om.addSeparator()
        # UI-140: vorher „Mock Mode AN/AUS“. Der Schalter zeigt nur „MOCK“ in
        # der Statusleiste und oeffnet den 3D-Visualizer; der DMX-Ausgang laeuft
        # weiter. „kein DMX-Ausgang“ im Namen waere deshalb falsch (Laser!).
        self._act_mock = om.addAction("Simulations-Hinweis „MOCK“")
        self._act_mock.setCheckable(True)
        self._act_mock.setToolTip(
            "Zeigt „MOCK“ in der Statusleiste und öffnet den 3D-Visualizer.\n"
            "Der DMX-Ausgang läuft dabei unverändert weiter.")
        self._act_mock.triggered.connect(self._toggle_mock)
        om.addSeparator()
        self._act_web = om.addAction("Web-Interface (Port 5000)")
        self._act_web.setCheckable(True)
        self._act_web.triggered.connect(self._toggle_web_server)
        # CDX-24: eigener Eintrag, nicht nur beim Einschalten erreichbar — der in
        # der Anleitung dokumentierte Incident-Pfad („bei Verdacht Token neu
        # erzeugen") muss WAEHREND einer laufenden Show begehbar sein.
        om.addAction("Web-Remote: Verbindung && Token…").triggered.connect(
            self._open_web_remote_dialog)
        self._act_osc = om.addAction("OSC-Server (Port 7770)")
        self._act_osc.setCheckable(True)
        self._act_osc.triggered.connect(self._toggle_osc_server)
        # OSC-06: freie Adressen, OSC-Learn und Rueckmeldung.
        om.addAction("OSC-Zuordnungen && Rückmeldung…").triggered.connect(
            self._open_osc_einstellungen)
        self._act_os2l = om.addAction("OS2L-Server (Port 1234)")
        self._act_os2l.setCheckable(True)
        self._act_os2l.triggered.connect(self._toggle_os2l_server)
        # Der Haken spiegelt den echten Serverzustand — der Server wird auch aus
        # dem Tab „Erkennung" (Quelle OS2L) gestartet/gestoppt (BPM-09).
        om.aboutToShow.connect(self._sync_os2l_action)
        om.addSeparator()
        om.addAction("Input-Profile verwalten...").triggered.connect(self._open_input_profile_editor)

        # Visualizer
        vm = mb.addMenu("&Visualizer")
        vm.addAction("3D Visualizer öffnen").triggered.connect(self._open_visualizer)
        vm.addAction("Visualizer schließen").triggered.connect(self._close_visualizer)

        # Command-Line (T1.1)
        # UI-140: ein Eintrag mit beiden Kuerzeln statt zwei gleicher Eintraege.
        # „Be&fehl“: das B traegt schon „&Bearbeiten“.
        cm = mb.addMenu("Be&fehl")
        self._act_befehlszeile = cm.addAction("Befehlszeile fokussieren")
        self._act_befehlszeile.setShortcuts([QKeySequence(":"), QKeySequence("F12")])
        self._act_befehlszeile.setToolTip("Kürzel: „:“ oder F12")
        self._act_befehlszeile.triggered.connect(self._focus_command_line)

        # Hilfe
        hm = mb.addMenu("&Hilfe")
        # UI-85: Doku, Tastenkuerzel und die Ordner direkt aus der App.
        from src.ui import hilfe
        hm.addAction("Erste Schritte").triggered.connect(
            lambda _=False: hilfe.oeffne_doku(hilfe.ERSTE_SCHRITTE))
        hm.addAction("Anleitungen öffnen").triggered.connect(
            lambda _=False: hilfe.oeffne_doku(hilfe.ANLEITUNGEN))
        hm.addAction("Tastenkürzel…").triggered.connect(self._tastenkuerzel_zeigen)
        hm.addSeparator()
        hm.addAction("Datenordner öffnen").triggered.connect(
            lambda _=False: hilfe.oeffne_ordner(hilfe.datenordner()))
        hm.addAction("Show-Ordner öffnen").triggered.connect(
            lambda _=False: hilfe.oeffne_ordner(hilfe.show_ordner()))
        # STAB-30: ein Paket fuer die Fernhilfe (Logs + Systeminfo, keine Shows).
        hm.addAction("Diagnosepaket speichern…").triggered.connect(
            lambda _=False: self._diagnosepaket_speichern())
        hm.addSeparator()
        hm.addAction("Über LightOS").triggered.connect(self._about)

    # ── UI aufbauen ───────────────────────────────────────────────────────────

    # UI-120: Hoehe der Kopfleiste (Sektionsleiste) und ihrer kleinen Knoepfe.
    # 38 = 36 px Sektionsknopf + 2 px Rand unten; mit --touch 44 px Knoepfe.
    _KOPF_H = 38
    _KOPF_H_TOUCH = 54
    _KOPF_KNOPF = 28
    _KOPF_KNOPF_TOUCH = 44

    def _kopf_knopf_h(self) -> int:
        return (self._KOPF_KNOPF_TOUCH if getattr(self, "_touch_mode", False)
                else self._KOPF_KNOPF)

    def _etikett_knopf_stil(self, farbe: str, innen: int, extra: str = "",
                            fett: bool = False) -> str:
        """UI-123 (Touch-Audit A-15): Stil fuer anklickbare Kopfleisten-
        Etiketten (Page, BPM): duenner Rahmen wie ein flacher Knopf, damit man
        sieht, dass sie antippbar sind. ``innen`` = Innenabstand links/rechts
        (1 px weniger als ohne Rahmen — die Breite bleibt gleich). Am Finger
        mindestens so hoch wie die anderen Kopfleisten-Knoepfe."""
        hoehe = (f" min-height:{self._KOPF_KNOPF_TOUCH - 2}px;"
                 if getattr(self, "_touch_mode", False) else "")
        dick = " font-weight:bold;" if fett else ""
        return (f"QLabel {{ color:{farbe};{dick} border:1px solid #4a4f57;"
                f" border-radius:3px; padding:0 {innen}px;{hoehe} {extra} }}"
                "QLabel:hover { border-color:#8b949e; }")

    def _page_pfeil_stil(self) -> str:
        """Page-Pfeile: Mindestmass (Rand 1 px je Seite); mit --touch 44x44."""
        h = self._kopf_knopf_h() - 2
        b = h if getattr(self, "_touch_mode", False) else 20
        return f"padding:0px; min-width:{b}px; min-height:{h}px;"

    def _build_ui(self):
        """
        Layout:
          [  section toolbar  ]   <- gradient #222->#111, checkable buttons + yellow underline
          [                   ]
          [   stacked views   ]   <- Hauptinhalt
          [                   ]
        """
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Sektions-Toolbar (Haupt-Navigation) ───────────────────────────────
        self._section_bar = QWidget()
        self._section_bar.setObjectName("sectionBar")
        # UI-120 (Touch-Audit A-04/A-17/A-19): die Leiste ist so hoch wie ihre
        # Knoepfe (Sektionsknoepfe 36 px, mit ``--touch`` STOP ALL/BLACKOUT
        # 44 px) — vorher fest 35 px, die Knoepfe wurden unten abgeschnitten.
        # Unten 2 px Rand; STOP ALL/BLACKOUT sitzen unten, damit zum LASER
        # NOT-AUS darueber (Ecke der Menueleiste) >= 8 px Luft bleiben.
        _touch = bool(getattr(self, "_touch_mode", False))
        self._section_bar.setFixedHeight(
            self._KOPF_H_TOUCH if _touch else self._KOPF_H)
        bar_layout = QHBoxLayout(self._section_bar)
        # Nachbesserung UI-137: Touch links 2 statt 4 px — der 6-px-Abstand
        # zwischen STOP ALL und BLACKOUT kostete bei 1440 px 2 px zu viel,
        # „Patchen“ wurde zu „Patch“. Rechts (BLACKOUT) bleibt alles gleich.
        bar_layout.setContentsMargins(2 if _touch else 4, 0, 4, 2)
        bar_layout.setSpacing(0)

        self._btn_group = QButtonGroup(self)
        self._btn_group.setExclusive(True)

        # Sektions-Definitionen: (Label, Icon-Farbe, Index)
        # UI-15: "Bühnen-Layout"/"Eingabe / Ausgabe" gekuerzt ("Bühne"/"E/A") -
        # das sind bei 1440px die beiden breitesten Labels, die den Bar-Platz
        # sprengen; alle anderen bleiben unveraendert (Kuerzung nur wo noetig).
        sections = [
            ("Bühne",                "#FFD700"),
            ("Patchen",              "#0978FF"),
            ("Programmer",           "#FFD700"),
            ("Virtual Console",      "#9DFF52"),
            ("Simple Desk",          "#8F8F8F"),
            ("Playback",             "#FF6B35"),
            ("E/A",                  "#6F6F6F"),
            ("BPM",                  "#FF3CAC"),
        ]

        # Volle Bezeichnung fuer Tooltip der gekuerzten Buttons (UI-15).
        _section_full_names = {"Bühne": "Bühnen-Layout", "E/A": "Eingabe / Ausgabe"}
        # UI-122: Kurznamen bei Platzmangel (alle verschieden, keine zwei mit
        # gleichem Anfang wie „P…“). Kurze Titel brauchen keinen.
        _section_kurz = {"Patchen": "Patch", "Programmer": "Prog",
                         "Virtual Console": "VC", "Simple Desk": "Desk",
                         "Playback": "Play"}

        # UI-25: die Tabs leben in einem eigenen Container, der bei Platzmangel
        # ihre Breiten FAIR verteilt (kurze Labels voll, nur lange eliden) statt
        # der unfairen QHBoxLayout-Stauchung. Der Container nimmt im Bar-Layout
        # genau den fuer die Tabs uebrigen Platz ein (schrumpft nach dem Stretch).
        self._tab_container = _SectionBar()
        self._section_btns: list[SectionButton] = []
        for i, (label, color) in enumerate(sections):
            btn = SectionButton(label, color, _section_kurz.get(label, ""))
            if label in _section_full_names:
                btn.setToolTip(_section_full_names[label])
            self._btn_group.addButton(btn, i)
            self._tab_container.add_tab(btn)
            self._section_btns.append(btn)
        bar_layout.addWidget(self._tab_container)

        # Spacer rechts
        bar_layout.addStretch(1)

        # Grand Master Slider (rechts neben Stretch, vor BPM)
        # UI-16 (Visual-Audit 2026-07-02): GM-Label/Slider standen direkt als
        # Einzel-Items in `bar_layout`. Bei knappem Bar-Platz (viele
        # Section-Buttons + GM + TAP + Validation/Clear-Widgets) komprimiert
        # QHBoxLayout gestauchte Items nicht nur in der Breite, sondern kann sie
        # auch VOR das Ende ihres direkten Vorgaengers positionieren (Qt-
        # Startvations-Artefakt) -> Slider-Griff ueberlappte die erste Ziffer
        # ("00%"). Fix: GM-Gruppe (Label "GM" + Slider + Prozent-Label) in einen
        # EIGENEN Container mit eigenem Layout kapseln - dessen interne Geometrie
        # ist von der Bar-Starvation isoliert (der Container selbst kann als Ganzes
        # schrumpfen, aber Slider und Prozent-Label bleiben zueinander korrekt
        # positioniert, da ihr Mini-Layout nur sich selbst versorgen muss).
        gm_group = QWidget()
        gm_layout = QHBoxLayout(gm_group)
        gm_layout.setContentsMargins(0, 0, 0, 0)
        gm_layout.setSpacing(4)
        lbl_gm = QLabel("GM")
        lbl_gm.setStyleSheet("color: #cccccc; padding: 0 4px; font-weight: bold;")
        gm_layout.addWidget(lbl_gm)
        self._slider_gm = QSlider(Qt.Orientation.Horizontal)
        self._slider_gm.setRange(0, 100)
        self._slider_gm.setValue(100)
        self._slider_gm.setObjectName("gmSlider")
        # UI-113: im Touch-Modus breiter (Hoehe/Griff kommen aus dem Touch-QSS)
        self._slider_gm.setFixedWidth(170 if getattr(self, "_touch_mode", False) else 110)
        self._slider_gm.setToolTip(
            "Grand Master (0–100 %)\n"
            "Laser ohne Dimmerkanal werden nicht stufenlos gedimmt, "
            "sondern bei 0 % ausgeschaltet — nur, wenn das Geräteprofil "
            "einen Aus-Wert kennt (Betriebsart „Laser aus“).\n"
            "Sicher aus ist ein Laser nur mit dem Laser-NOT-AUS.")
        self._slider_gm.valueChanged.connect(self._on_grand_master_changed)
        gm_layout.addWidget(self._slider_gm)
        self._lbl_gm_val = QLabel("100%")
        self._lbl_gm_val.setStyleSheet("color: #aaaaaa; padding: 0 4px;")
        # Fixe "min-width:36px" im Stylesheet war zu schmal fuer "100%" in
        # Fettschrift-Nachbarschaft -> harte Mindestbreite aus fontMetrics
        # ("100%") + Puffer, als setMinimumWidth (Layout-Floor, siehe SectionButton).
        gm_val_min_w = self._lbl_gm_val.fontMetrics().horizontalAdvance("100%") + 8
        self._lbl_gm_val.setMinimumWidth(gm_val_min_w)
        # GDS-1: Header-GM spiegelt externe grand_master-Aenderungen (VC-Grandmaster-
        # Fader, MIDI) zurueck — feedback-sicher via blockSignals (kein
        # valueChanged -> set_grand_master -> notify -> ...-Loop).
        #
        # ★ GM-THREAD: NICHT direkt abonnieren. `set_grand_master` ruft seine
        # Callbacks inline im aufrufenden Thread, und einer der Aufrufer ist der
        # MidiDispatch-Thread (MidiMapper, ACTION_GRAND_MASTER) — `_sync_header_gm`
        # faende sich damit im Fremd-Thread an QSlider/QLabel wieder. Das Signal
        # dazwischen ist AutoConnection: aus dem UI-Thread (VC-Fader-Drag) laeuft
        # es direkt durch, damit der `_gm_self_push`-Guard der VC weiter greift;
        # nur der Cross-Thread-Fall wird gequeued.
        try:
            self._state.output_manager.subscribe_grand_master(
                lambda gm: self._gm_changed_sig.emit(float(gm)))
        except Exception:
            pass
        gm_layout.addWidget(self._lbl_gm_val)
        gm_group.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        # Container selbst braucht ebenfalls einen Layout-Floor (sonst wandert das
        # Starvations-Problem nur eine Ebene nach aussen, siehe SectionButton).
        gm_group.setMinimumWidth(gm_group.sizeHint().width())
        bar_layout.addWidget(gm_group)

        # Tap-Tempo + BPM (klickbares Label)
        # Nachbesserung UI-137: mit dem Fenster als Eltern bauen — die Leiste
        # haengt hier noch nicht am Fenster, ohne Eltern polierte der Knopf ohne
        # Theme/Touch-QSS (sizeHint = Stil-Minimum 80 px). TAP wurde dadurch im
        # Touch-Modus 80 px breit und kuerzte die Reiternamen („Büh…“ bei
        # 1280 px). ``addWidget`` unten haengt ihn in die Leiste um.
        self._btn_tap = QPushButton("TAP", self)
        self._btn_tap.setObjectName("tapBtn")    # UI-120: Touch-Hoehe im QSS
        # UI-120: mit --touch 44 px wie STOP ALL (vorher 52 px, unten abgeschnitten)
        self._btn_tap.setFixedHeight(
            self._KOPF_KNOPF_TOUCH if getattr(self, "_touch_mode", False) else 26)
        # UI-137: Breite aus Schrift + Polsterung ableiten (Theme/Touch-QSS
        # liegen ueber das Fenster an). Fest 48 px schnitt „TAP“ im Touch-Modus ab.
        self._btn_tap.ensurePolished()
        from src.ui.touch_keyboard import is_touch_mode as _touch
        self._btn_tap.setFixedWidth(
            max(48, self._btn_tap.sizeHint().width()) if _touch() else 48)
        self._btn_tap.setToolTip("TAP: einmal = Beat auf „jetzt“ setzen, 4× im Takt = Tempo setzen")
        self._btn_tap.clicked.connect(self._on_tap_tempo)
        bar_layout.addWidget(self._btn_tap)

        # Validation-Banner (zeigt Anzahl Issues, klickbar)
        self._lbl_validation = QLabel("")
        self._lbl_validation.setFixedHeight(22)
        self._lbl_validation.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lbl_validation.setToolTip("Klick: Validierung anzeigen")
        self._lbl_validation.mousePressEvent = lambda _ev: self._show_validation_dialog()
        self._lbl_validation.hide()  # Versteckt wenn keine Issues
        bar_layout.addWidget(self._lbl_validation)

        # UIC-01: Quick-Snap-Button aus der Section-Bar entfernt (redundant zu
        # Menue "Programmer -> Snapshot aufnehmen" / Strg+Shift+S, SnapshotsView
        # und VC-Sidebar). _quick_snapshot() bleibt fuer Menue/Shortcut erhalten.

        # ISO-01: Anzeige aktiver Fremdwerte (Programmer / Simple Desk). Nur
        # sichtbar wenn etwas aktiv ist; Klick oeffnet das Clear-Menue (ISO-02).
        self._lbl_foreign = QLabel("")
        self._lbl_foreign.setFixedHeight(22)
        self._lbl_foreign.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lbl_foreign.setToolTip("Aktive Programmer-/Simple-Desk-Werte — Klick: leeren")
        self._lbl_foreign.setStyleSheet(
            "QLabel { background:#3a2a00; color:#ffb000; font-weight:bold;"
            " border:1px solid #6b5000; border-radius:3px; padding:0 8px; }"
        )
        self._lbl_foreign.mousePressEvent = lambda _ev: self._open_clear_menu()
        self._lbl_foreign.hide()
        bar_layout.addWidget(self._lbl_foreign)

        # ISO-02: Zentrales Clear-Menue (immer erreichbar: Programmer / Simple Desk
        # / Alle Nicht-VC-Werte). Loescht nur aktive Werte, nie gespeicherte Daten.
        self._btn_clear_nonvc = QPushButton("✖ Clear ▾")
        self._btn_clear_nonvc.setToolTip("Aktive Werte zurücksetzen (Programmer / Simple Desk / Alle Nicht-VC)")
        # UI-120 (A-12): Mindestmass statt fester Hoehe, mit --touch 44 px.
        self._btn_clear_nonvc.setStyleSheet(
            "QPushButton { background:#21262d; color:#f85149; border:1px solid #30363d;"
            f" border-radius:3px; padding:0 8px; min-height:{self._kopf_knopf_h() - 2}px; }}"
            "QPushButton:hover { background:#30363d; }"
        )
        self._btn_clear_nonvc.clicked.connect(self._open_clear_menu)
        bar_layout.addWidget(self._btn_clear_nonvc)

        # Page-Anzeige + Pfeile (T0.1 Multi-Page)
        page_prev = QPushButton("<")
        # UI-108: dark.qss gibt jeder Taste 10 px Innenabstand links/rechts —
        # bei 22 px Breite blieb fuer das Zeichen nichts, die Pfeile waren leer.
        # UI-120 (Touch-Audit A-12): Mindestmass statt fester 22x22 px — mit
        # ``--touch`` 44x44 px, sonst 22x28 px (so hoch wie STOP ALL; breiter
        # ginge der Navigation bei 1440 px vom Platz ab: „Virtual Cons…“).
        page_prev.setStyleSheet(self._page_pfeil_stil())
        page_prev.setToolTip("Vorherige Page (Ctrl+Page Up)")
        page_prev.clicked.connect(self._page_prev)
        bar_layout.addWidget(page_prev)

        self._lbl_page = QLabel("Page 1")
        # UI-123 (Touch-Audit A-15): anklickbare Etiketten sehen wie Knoepfe
        # aus (Rahmen) — am Finger gibt es keinen Tooltip, der es verraet.
        # Innenabstand um die Rahmenbreite kleiner: die Kopfleiste wird nicht
        # breiter (bei 1440 px knapp, s. UI-15/UI-108).
        self._lbl_page.setStyleSheet(
            self._etikett_knopf_stil("#ffd700", 5, "min-width:60px;", fett=True))
        self._lbl_page.setToolTip("Klick für Page-Auswahl")
        self._lbl_page.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lbl_page.mousePressEvent = lambda _ev: self._select_page_dialog()
        bar_layout.addWidget(self._lbl_page)

        page_next = QPushButton(">")
        page_next.setStyleSheet(self._page_pfeil_stil())   # UI-108/UI-120, s. o.
        page_next.setToolTip("Nächste Page (Ctrl+Page Down)")
        page_next.clicked.connect(self._page_next)
        bar_layout.addWidget(page_next)

        # Subscribe an PlaybackEngine fuer Page-Wechsel via MIDI etc. Die Engine
        # ruft die Subscriber ggf. aus dem MIDI-Thread auf -> ueber das Signal in
        # den UI-Thread marshallen (sonst cross-thread Widget-Zugriff -> Crash).
        self._page_changed_sig.connect(self._on_page_changed)
        pe = self._state.playback_engine
        if pe:
            pe.subscribe_page(lambda idx: self._page_changed_sig.emit(int(idx)))

        self._lbl_bpm = QLabel("BPM: --")
        self._lbl_bpm.setStyleSheet(self._etikett_knopf_stil("#888888", 7))   # UI-123
        self._lbl_bpm.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lbl_bpm.setToolTip("BPM einstellen (klicken)")
        self._lbl_bpm.mousePressEvent = lambda _ev: self._set_bpm_manually()
        bar_layout.addWidget(self._lbl_bpm)

        # AUTO/MANUAL/Lock-Badge — zeigt, welcher Modus/welche Quelle den Leader
        # treibt. Klick togglet AUTO/MANUAL.
        # UI-108: „LOCK“ ohne Schloss-Zeichen — so breit wie „AUTO“, die feste
        # Breite kostet die Kopfleiste dann keinen Platz.
        self._lbl_bpm_mode = _AbzeichenFesteBreite(("AUTO", "MAN", "LOCK"), "AUTO")
        self._lbl_bpm_mode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # UI-123: am Finger so hoch wie die anderen Kopfleisten-Knoepfe
        self._lbl_bpm_mode.setFixedHeight(
            self._KOPF_KNOPF_TOUCH if getattr(self, "_touch_mode", False) else 22)
        self._lbl_bpm_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lbl_bpm_mode.setToolTip("BPM-Modus (Klick: AUTO/MANUAL umschalten)")
        self._lbl_bpm_mode.mousePressEvent = lambda _ev: self._toggle_bpm_mode()
        bar_layout.addWidget(self._lbl_bpm_mode)

        # BPM-Pulse Indikator — groesserer runder Beat-Punkt (deutlich sichtbar)
        # UI-108: 26 px − 2×2 px Rand = 22 px, Radius 11 = Kreis. Vorher Rand
        # 4 px seitlich (18×22) mit Radius 13 — passte nicht, Qt zeichnete ein
        # dunkles Viereck.
        self._BPM_DOT_IDLE = ("background:#1c1c1c; border:1px solid #333;"
                              " border-radius:11px; margin:2px;")
        self._bpm_indicator = QLabel(" ")
        self._bpm_indicator.setFixedSize(26, 26)
        self._bpm_indicator.setToolTip("Beat-Indikator (Takt 1 gelb, sonst grün)")
        self._bpm_indicator.setStyleSheet(self._BPM_DOT_IDLE)
        bar_layout.addWidget(self._bpm_indicator)
        self._bpm_indicator_timer = QTimer(self)
        self._bpm_indicator_timer.setInterval(110)
        self._bpm_indicator_timer.setSingleShot(True)
        self._bpm_indicator_timer.timeout.connect(self._on_bpm_indicator_idle)

        # BPM-Manager Subscribe
        try:
            from src.core.engine.bpm_manager import get_bpm_manager
            self._bpm_mgr = get_bpm_manager()
            self._bpm_mgr.freigeben()      # QA-103: shutdown() eines frueheren Fensters aufheben
            self._bpm_mgr.subscribe_beat(self._on_beat)
            # BPM-Aenderung (Tap/APC/Audio) -> Label sofort aktualisieren.
            self._bpm_changed_sig.connect(self._update_bpm_label)
            self._bpm_mgr.subscribe_bpm_change(lambda b: self._bpm_changed_sig.emit(b))
            # Modus/Quelle/Lock -> Badge marshallen (Audio-Thread fasst kein Widget an).
            self._bpm_state_sig.connect(self._update_bpm_mode_badge)
            self._bpm_mgr.subscribe_state_change(lambda: self._bpm_state_sig.emit())
        except Exception as e:
            print(f"[main_window] bpm subscribe error: {e}")
            self._bpm_mgr = None

        # AUTO standardmaessig an: Einstellungen laden/anwenden und (sofern nicht
        # via LIGHTOS_NO_AUDIO_AUTOSTART unterdrueckt) den Audio-Capture starten.
        try:
            from src.core.audio import bpm_settings
            bpm_settings.boot()
        except Exception as e:
            print(f"[main_window] bpm boot error: {e}")
        self._update_bpm_mode_badge()

        btn_stop = QPushButton("STOP ALL")
        btn_stop.setObjectName("blackoutBtn")
        btn_stop.setFixedHeight(26)
        # Keine feste Breite: der Button passt sich an seinen Text an, sonst
        # wird „STOP ALL" bei großer Schrift/Skalierung beidseitig abgeschnitten.
        btn_stop.setMinimumWidth(78)
        btn_stop.clicked.connect(self._stop_all)
        # UI-120 (A-17): unten in der Leiste — Abstand zum LASER NOT-AUS darueber
        bar_layout.addWidget(btn_stop, 0, Qt.AlignmentFlag.AlignBottom)
        self._btn_stop_all = btn_stop
        bar_layout.addSpacing(6)     # UI-137: STOP ALL und BLACKOUT getrennt

        btn_blackout = QPushButton("BLACKOUT")
        btn_blackout.setObjectName("blackoutBtn")
        btn_blackout.setCheckable(True)
        btn_blackout.setFixedHeight(26)
        # Keine feste Breite (s. STOP ALL): „BLACKOUT" sonst rechts abgeschnitten.
        btn_blackout.setMinimumWidth(88)
        btn_blackout.clicked.connect(self._toggle_blackout)
        self._btn_blackout = btn_blackout
        bar_layout.addWidget(btn_blackout, 0, Qt.AlignmentFlag.AlignBottom)   # UI-120
        try:
            om = self._state.output_manager
            self._blackout_abo = lambda an: self._blackout_changed_sig.emit(bool(an))
            om.subscribe_blackout(self._blackout_abo)
            # beim Abbau wieder abmelden (Tests bauen viele Fenster je Prozess)
            _abo = self._blackout_abo
            self.destroyed.connect(lambda *_a, om=om, cb=_abo: om.unsubscribe_blackout(cb))
            self._sync_blackout_button(om.blackout)
        except Exception:
            pass

        # OUT-67: Ausfall-/Probenbanner. Gefuellt wird es aus dem bestehenden
        # Hardware-Takt (`_update_ausgabe_label`).
        # VCB-47: Es liegt NICHT im Layout, sondern ueberlagert den oberen Rand
        # des Ansichtsstapels — sein Erscheinen und Verschwinden verschiebt
        # nichts mehr (vorher rutschten alle Tasten der Virtual Console, auch
        # im Kiosk-Modus). Der Stapel liegt unter Menue-, NOT-AUS- und
        # Sektionsleiste: Laser-NOT-AUS, STOP ALL, BLACKOUT und Grand Master
        # werden nie verdeckt. UI-103: ebenso wenig die Unterreiter der
        # Sektionen (das Banner steht neben den Reitern) und die Leiste der
        # Virtual Console (dort steht es in der Zeile „Aktiver Effekt“).
        from src.ui.ausgabe_banner import AusgabeBannerSteuerung
        self._ausgabe_banner = AusgabeBannerSteuerung(
            kiosk=self._kiosk_mode, parent=central)
        if not self._kiosk_mode:
            # Im Kiosk-Modus gibt es bewusst keinen Weg in die Einstellungen;
            # dort klappt ein Klick auf den Balken die Meldung ein.
            self._ausgabe_banner.bei_stoerung_klick = self._open_output_config
        root.addWidget(self._section_bar)

        # ── Stacked Widget ─────────────────────────────────────────────────────
        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)
        # UI-93: welcher Schritt als naechster dran ist, haengt davon ab, ob die
        # Virtual Console zu sehen ist — beim Wechsel der Ansicht nachziehen
        # (der Text der Menuepunkte steht auch in Hilfe → Tastenkürzel).
        self._stack.currentChanged.connect(
            lambda _i: self._refresh_undo_labels())
        # Nachtrag 2: Banner UND eingeklappter Chip haengen am Stapel.
        self._ausgabe_banner.ueberlagere(self._stack)

        # ── Command-Line (T1.1, MA-/Avolites-Style) ───────────────────────────
        try:
            from src.ui.widgets.command_line import CommandLine
            self._command_line = CommandLine()
            root.addWidget(self._command_line)
        except Exception as e:
            print(f"[main_window] CommandLine init error: {e}")
            self._command_line = None

        # Sektion 0: Live View (2D Top-Down)
        try:
            self._live_view = LiveView()
        except Exception as e:
            print(f"[main_window] LiveView init error: {e}")
            self._live_view = QWidget()
        self._stack.addWidget(self._live_view)
        # Sektion 1: Patchen (Patch | Gruppen)
        self._stack.addWidget(self._build_section_fixtures())
        # Sektion 2: Programmer (Programmer | Funktionen | EFX | RGB Matrix | Paletten | Snapshots)
        self._stack.addWidget(self._build_section_programmer())
        # Sektion 3: Virtual Console
        # UI-96: im Kiosk ohne Bibliothek-Seitenleiste und ohne Bearbeitungswege.
        self._vc_view = VirtualConsoleView(kiosk=self._kiosk_mode)
        self._stack.addWidget(self._vc_view)
        # Sektion 4: Simple Desk + Channel Groups
        sd_tabs = _SubTabs()
        self._simple_desk = SimpleDeskView()
        try:
            self._channel_groups_view = ChannelGroupsView()
        except Exception as e:
            print(f"[main_window] ChannelGroupsView init error: {e}")
            self._channel_groups_view = QWidget()
        sd_tabs.addTab(self._simple_desk, "Simple Desk")
        sd_tabs.addTab(self._channel_groups_view, "Submaster/Kanal-Gruppen")
        self._stack.addWidget(sd_tabs)
        # Sektion 5: Playback
        self._stack.addWidget(self._build_section_playback())
        # Sektion 6: Eingabe / Ausgabe
        self._stack.addWidget(self._build_section_io())
        # Sektion 7: BPM (Erkennung | Tempo-Buses | Generator)
        bpm_tabs = _SubTabs()
        try:
            from src.ui.views.bpm_manager_view import BpmManagerView
            self._bpm_manager_view = BpmManagerView()
        except Exception as e:
            print(f"[main_window] BpmManagerView init error: {e}")
            self._bpm_manager_view = QWidget()
        bpm_tabs.addTab(self._bpm_manager_view, "Erkennung")
        try:
            from src.ui.views.tempo_bus_view import TempoBusView
            self._tempo_bus_view = TempoBusView()
        except Exception as e:
            print(f"[main_window] TempoBusView init error: {e}")
            self._tempo_bus_view = QWidget()
        bpm_tabs.addTab(self._tempo_bus_view, "Tempo-Buses")
        try:
            from src.ui.views.bpm_generator_view import BpmGeneratorView
            self._bpm_generator_view = BpmGeneratorView()
        except Exception as e:
            print(f"[main_window] BpmGeneratorView init error: {e}")
            self._bpm_generator_view = QWidget()
        bpm_tabs.addTab(self._bpm_generator_view, "Generator")
        self._stack.addWidget(bpm_tabs)

        # Verbindung Buttons <-> Stack
        self._btn_group.idClicked.connect(self._sektion_gewaehlt)

        # Startseite: Live View
        self._section_btns[0].setChecked(True)
        self._stack.setCurrentIndex(0)

        # Keyboard-Shortcuts fuer Sektionswechsel (Strg+1..8, eine je Sektion)
        for i, btn in enumerate(self._section_btns):
            act = QAction(f"Sektion {i+1}: {btn._full_text}", self)
            act.setShortcut(f"Ctrl+{i+1}")
            act.triggered.connect(weak_slot(self._switch_section, i))
            self.addAction(act)

        # Globale Shortcuts
        act_go = QAction("GO", self)
        act_go.setShortcut("Space")
        act_go.triggered.connect(self._global_go)
        self.addAction(act_go)

        act_back = QAction("BACK", self)
        act_back.setShortcut("Shift+Space")
        act_back.triggered.connect(self._global_back)
        self.addAction(act_back)

        act_clear = QAction("Clear Programmer", self)
        act_clear.setShortcut("Escape")
        act_clear.triggered.connect(weak_slot(self._state.clear_programmer))
        self.addAction(act_clear)

    def _switch_section(self, idx: int):
        self._section_btns[idx].setChecked(True)
        self._sektion_gewaehlt(idx)

    def _sektion_gewaehlt(self, idx: int):
        """Sektion zeigen — FM-84: vorher den offenen Gruppen-Editor klaeren."""
        jetzt = self._stack.currentIndex()
        if (idx != jetzt and self._gruppen_editor_offen()
                and not self._gruppen_editor_klaeren()):
            self._section_btns[jetzt].setChecked(True)
            return
        self._stack.setCurrentIndex(idx)

    def _gruppen_editor_offen(self) -> bool:
        tabs = getattr(self, "_fixtures_tabs", None)
        return (tabs is not None and self._stack.currentWidget() is tabs
                and tabs.currentWidget() is self._fixture_group_view)

    def _gruppen_editor_klaeren(self) -> bool:
        """FM-84: Rueckfrage des Gruppen-Editors (nur bei ungespeicherten
        Aenderungen). False = „Zurück“, also nicht weitermachen."""
        frage = getattr(getattr(self, "_fixture_group_view", None),
                        "darf_verlassen", None)
        return True if frage is None else bool(frage())

    def _fixtures_reiter_gewechselt(self, idx: int):
        """FM-84: weg vom Gruppen-Editor nur nach Rueckfrage. Der Wechsel ist
        schon passiert; waehrend der Frage steht wieder der Editor da."""
        tabs, gv = self._fixtures_tabs, self._fixture_group_view
        if tabs.widget(idx) is gv or not getattr(gv, "hat_aenderungen", bool)():
            return
        tabs.blockSignals(True)
        try:
            tabs.setCurrentWidget(gv)
            if self._gruppen_editor_klaeren():
                tabs.setCurrentIndex(idx)
        finally:
            tabs.blockSignals(False)

    # ── Sektions-Seiten ───────────────────────────────────────────────────────

    def _build_section_fixtures(self) -> QWidget:
        """Sektion 1 (Patchen): Patch + Gruppen.

        EFX / RGB Matrix / Funktionen sind nach P-01 in den Programmer
        umgezogen (gehoeren logisch zum Programmieren, nicht zum Patchen).
        """
        tabs = _SubTabs()
        self._patch_view = PatchView()
        try:
            self._fixture_group_view = FixtureGroupView()
        except Exception as e:
            print(f"[main_window] FixtureGroupView init error: {e}")
            self._fixture_group_view = QWidget()
        tabs.addTab(self._patch_view,             "Patch")
        tabs.addTab(self._fixture_group_view,     "Fixture-Gruppen")
        self._fixtures_tabs = tabs
        tabs.currentChanged.connect(self._fixtures_reiter_gewechselt)
        return tabs

    def _build_section_programmer(self) -> QWidget:
        """Sektion 2 (Programmer): EIN Programmer + Snapshots-Schnellzugriff.

        Vereinheitlichung (REVISION/R4, siehe docs/PROGRAMMER_REBUILD.md):
        Funktionen / EFX / RGB Matrix / Paletten sind keine eigenen Sub-Tabs mehr,
        sondern Kategorien im Programmer (`programmer_view._make_mitte`) und arbeiten
        auf der gemeinsamen Auswahl (`AppState.selected_fids`). Die rechte Bibliothek
        verwaltet Snaps + Funktionen. Der Snapshots-Tab bleibt als Schnellzugriff.
        """
        tabs = _SubTabs()
        self._programmer_view = ProgrammerView()
        tabs.addTab(self._programmer_view, "Attribute")
        try:
            from src.ui.views.snapshots_view import SnapshotsView
            self._snapshots_view = SnapshotsView()
            tabs.addTab(self._snapshots_view, "Snapshots")
        except Exception as e:
            print(f"[main_window] SnapshotsView init error: {e}")
        try:
            from src.ui.views.preset_browser_view import PresetBrowserView
            self._preset_browser_view = PresetBrowserView()
            tabs.addTab(self._preset_browser_view, "Preset-Browser")
        except Exception as e:
            print(f"[main_window] PresetBrowserView init error: {e}")
        # ENG-35: Uebersicht „welcher Effekt gewinnt“ — bei den Effekten, als
        # weiterer Uebersichts-Reiter neben Snapshots und Preset-Browser.
        try:
            from src.ui.views.prioritaeten_view import PrioritaetenView
            self._prioritaeten_view = PrioritaetenView()
            tabs.addTab(self._prioritaeten_view, "Prioritäten")
        except Exception as e:
            print(f"[main_window] PrioritaetenView init error: {e}")
        return tabs

    def _build_section_playback(self) -> QWidget:
        """Sektion 4: Playback + Show Manager."""
        tabs = _SubTabs()
        self._playback_view = PlaybackView()
        self._show_manager_view = ShowManagerView()
        tabs.addTab(self._playback_view,      "Playback")
        tabs.addTab(self._show_manager_view,  "Show Manager")
        self._curve_library_view = CurveLibraryView()
        tabs.addTab(self._curve_library_view, "Kurven")
        # VJ-7: Live-Raster der Bildschirme („Visual Deck“).
        try:
            from src.ui.vj.live_deck import LiveDeckView
            self._visual_deck_view = LiveDeckView()
            tabs.addTab(self._visual_deck_view, "Visual Deck")
        except Exception as e:
            print(f"[main_window] LiveDeckView init error: {e}")
        # VJ-8: VJ-Editor (Vorlagen-Galerie + Clip-Editor). Live-Raster und
        # Programmer-Reiter „Bildschirm“ fuehren ueber editor_view.oeffnen hin.
        try:
            from src.ui.vj import editor_view
            self._vj_editor_view = editor_view.VjEditorView()
            tabs.addTab(self._vj_editor_view, "VJ-Editor")
            editor_view.registrieren(self._vj_editor_view,
                                     weak_slot(self._vj_editor_zeigen, tabs))
        except Exception as e:
            print(f"[main_window] VjEditorView init error: {e}")
        return tabs

    def _vj_editor_zeigen(self, tabs) -> None:
        """VJ-8: Sektion Playback, Reiter VJ-Editor nach vorn."""
        idx = self._stack.indexOf(tabs)
        if idx >= 0:
            self._switch_section(idx)
        tabs.setCurrentWidget(self._vj_editor_view)

    def _build_section_io(self) -> QWidget:
        """Sektion 5: Output-Monitor + DMX-Monitor + MIDI + Musik.

        Den frueheren Tab fuer die Audio-Aufnahme gibt es seit BPM-10 (S5) nicht
        mehr: Pegelmeter und Geraetewahl stehen im Sub-Tab „Erkennung" (BPM)."""
        tabs = _SubTabs()
        self._output_view = OutputView()
        try:
            self._dmx_monitor_view = DmxMonitorView()
        except Exception as e:
            print(f"[main_window] DmxMonitorView init error: {e}")
            self._dmx_monitor_view = QWidget()
        self._midi_view = MidiView()
        # MIDI-18: Controller-Browser -> „In Virtual Console einfügen“
        self._midi_view.vc_canvas_geber = self._vc_zeichenflaeche
        try:
            from src.ui.views.music_view import MusicView
            self._music_view = MusicView()
        except Exception as e:
            print(f"[main_window] MusicView init error: {e}")
            self._music_view = QWidget()
        # Auto-Lichtshow an den Musik-Player koppeln (startet beim Play die in
        # state.music_autoshow konfigurierten Funktionen). Idempotent.
        try:
            from src.core.audio.music_show import get_music_director
            get_music_director().attach()
        except Exception as e:
            print(f"[main_window] MusicShowDirector attach error: {e}")
        tabs.addTab(self._output_view,      "Output")
        tabs.addTab(self._dmx_monitor_view, "DMX Monitor")
        tabs.addTab(self._midi_view,        "MIDI")
        tabs.addTab(self._music_view,       "Musik")
        return tabs

    # ── Statusbar ─────────────────────────────────────────────────────────────

    def _setup_statusbar(self):
        # VIZ-116 (6): eigene Leiste, s. StatusLeiste (Startmeldung ueberlagerte
        # sonst die Felder).
        if not isinstance(self.statusBar(), StatusLeiste):
            self.setStatusBar(StatusLeiste(self))
        sb = self.statusBar()
        self._lbl_enttec   = QLabel("Enttec: --")
        # UI-24e: Enttec-Status anklickbar → Output-Einstellungen öffnen.
        self._lbl_enttec.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lbl_enttec.setToolTip("Klick öffnet die Output-Einstellungen")
        self._lbl_enttec.mousePressEvent = lambda _e: self._open_output_config()
        self._lbl_web      = QLabel("Web: aus")
        self._lbl_fixtures = QLabel("0 Geräte")
        self._lbl_mock     = QLabel("")
        # OUT-51: stand hier fest auf „Universe 1" und wurde NIE aktualisiert —
        # zwei Vorkommen im ganzen Baum, eines davon dieses. Bei mehreren
        # Universen war das schlicht falsch, und bei ausgefallener Ausgabe
        # behauptete es weiter, es gaebe eine. Jetzt fuellt `_check_hardware` es
        # mit dem, was tatsaechlich rausgeht.
        self._lbl_universe = QLabel("Ausgabe: —")

        for w in [self._lbl_enttec, _sep(), self._lbl_web,
                  _sep(), self._lbl_fixtures, _sep(), self._lbl_mock]:
            sb.addWidget(w)
        sb.addPermanentWidget(self._lbl_universe)

    def _check_hardware(self):
        """HW-5b: den Statusbalken sagen lassen, ob wirklich DMX rausgeht.

        Vorher fragte er nur ``find_enttec_port()`` — also ob per VID/PID
        IRGENDEIN Enttec am Rechner haengt. Ob ein Universe ihn auch benutzt,
        interessierte ihn nicht. Nach dem Linux-Umzug stand deshalb gruen
        „Enttec: /dev/ttyUSB0 OK", waehrend das Enttec-Universe noch auf den
        Windows-Rest ``COM_FAKE`` zeigte und gar nichts sendete. Ein Fehler,
        der sich als Erfolg meldete.
        """
        # OUT-51: `find_enttec_port()` zaehlt die seriellen Ports des Systems auf
        # — auf Windows je nach Treiber einige zehn Millisekunden, und das im
        # UI-Thread. Seit diese Pruefung im Sekundentakt laeuft (damit ein
        # abgezogener Adapter im BETRIEB sichtbar wird), wird sie deshalb erst
        # dort geholt, wo sie wirklich gebraucht wird: in den beiden Zweigen
        # ohne offenen Ausgang. Im Live-Fall — Adapter offen — kostet der Takt
        # jetzt nur noch dict-Zugriffe und ein Shared-Memory-Byte.
        offene = {}
        try:
            offene = dict(getattr(self._state.output_manager,
                                  "_enttec_outputs", {}) or {})
        except Exception:
            offene = {}
        notes = getattr(self._state, "enttec_port_notes", {}) or {}
        problem = next((n for n in notes.values() if n), None)

        if problem:
            # ★ Der Befund schlaegt die Registrierung — und zwar bewusst in
            # DIESER Reihenfolge. Erster Wurf fragte `if offene:` zuerst und
            # meldete im echten Betrieb gruen „Enttec: COM_FAKE aktiv
            # (1 Universe)": `add_enttec` legt naemlich auch fuer einen
            # unsinnigen Port ein Geraet an (der Subprozess-Proxy scheitert
            # nicht sofort), also war `_enttec_outputs` gefuellt. Ein
            # registrierter Adapter auf einem unmoeglichen Port ist aber genau
            # der stille Fehlerfall, den HW-5b sichtbar machen soll.
            # Headless nicht aufgefallen — erst der Blick auf die laufende App.
            self._lbl_enttec.setText("Enttec: falsch konfiguriert")
            self._lbl_enttec.setStyleSheet("color: #ffb454;")
            self._lbl_enttec.setToolTip(problem)
        elif offene:
            benutzt = sorted({getattr(d, "port", "?") for d in offene.values()})
            ziele = ", ".join(benutzt)
            anzahl = f"{len(offene)} Universum" if len(offene) == 1 else f"{len(offene)} Universen"
            # ★ OUT-51: Bis hierhin faerbte dieser Zweig gruen, sobald ein
            # Adapter REGISTRIERT war — nicht, wenn er sendet. `is_connected()`
            # (SERIAL-01) beantwortet genau diese Frage und stand seit Monaten
            # ungenutzt im Code; ein toter COM-Port meldete deshalb „aktiv",
            # waehrend das Rig dunkel blieb. Drei Zustaende, weil es drei gibt:
            # sendet / sendet nicht / weiss es noch nicht.
            from src.core.dmx.output_manager import (
                geraet_zustand, ZUSTAND_TOT, ZUSTAND_VERBINDET)
            zustand = {u: geraet_zustand(d) for u, d in offene.items()}
            tot = sorted(u for u, z in zustand.items() if z == ZUSTAND_TOT)
            # ★ NUR `verbindet` wartet — `unbekannt` nicht. Ein Geraet, das
            # keine Auskunft geben kann, ist kein Befund: es gelb blinken zu
            # lassen waere eine Warnung ohne Anlass, und die naechste echte
            # Warnung ginge darin unter.
            wartet = sorted(u for u, z in zustand.items()
                            if z == ZUSTAND_VERBINDET)
            if tot:
                liste = ", ".join(str(u) for u in tot)
                self._lbl_enttec.setText(
                    f"Enttec: {ziele} sendet NICHT "
                    f"(Universum {liste})")
                self._lbl_enttec.setStyleSheet("color: #ff4444;")
                self._lbl_enttec.setToolTip(
                    "Der Adapter ist eingerichtet, aber der Port ist nicht "
                    "offen — es geht kein DMX raus. USB-Kabel/Port pruefen.")
            elif wartet:
                self._lbl_enttec.setText(f"Enttec: {ziele} verbindet …")
                self._lbl_enttec.setStyleSheet("color: #ffb454;")
                self._lbl_enttec.setToolTip(
                    "Der Port wird gerade geoeffnet. Bleibt es dabei, ist der "
                    "Adapter nicht erreichbar.")
            else:
                self._lbl_enttec.setText(f"Enttec: {ziele} aktiv ({anzahl})")
                self._lbl_enttec.setStyleSheet("color: #9DFF52;")
                self._lbl_enttec.setToolTip("")
        elif (port := self._enttec_port_gesucht()):
            # Adapter steckt, aber kein Universum ist ihm zugewiesen.
            # OUT-70: 0403:6001 ist der FTDI-Chip — nur „Enttec“ sagen, wenn
            # sich das Geraet so ausweist (oder die Art unbekannt bleibt).
            if getattr(self, "_portsuche_art", "") == "unklar":
                self._lbl_enttec.setText(
                    f"FTDI-Adapter {port} erkannt (Typ unklar), kein Universum")
                self._lbl_enttec.setToolTip(
                    "Ein FTDI-Adapter ist da, aber kein Universum gibt darüber "
                    "aus. Enttec Pro oder Open DMX? Menü Ausgabe → "
                    "„Interface einrichten…“ zeigt, was zu tun ist.")
            else:
                self._lbl_enttec.setText(f"Enttec: {port} erkannt, kein Universum")
                self._lbl_enttec.setToolTip(
                    "Der Adapter ist da, aber kein Universum gibt darueber aus. "
                    "Unter Ausgabe → Konfigurieren… im Reiter „Universen“ einem "
                    "Universum den Ausgang „Enttec“ geben.")
            self._lbl_enttec.setStyleSheet("color: #ffb454;")
        else:
            self._lbl_enttec.setText("Enttec: nicht gefunden")
            self._lbl_enttec.setStyleSheet("color: #ff4444;")
            self._lbl_enttec.setToolTip("")
        self._update_ausgabe_label()

    # Hoechstens so oft werden die seriellen Ports durchsucht (Sekunden).
    _PORTSUCHE_ALLE_S = 5.0

    def _enttec_port_gesucht(self):
        """``find_enttec_port()`` mit Drossel — der teure Teil der Pruefung.

        Der zweite Fund der Selbstpruefung an diesem Fix: der neue Sekundentakt
        macht aus einem seltenen Aufruf einen dauernden. Bei einem Rig OHNE
        Enttec (reines Art-Net/sACN) landet `_check_hardware` immer in diesem
        Zweig — die Portsuche liefe dann alle 2 s im UI-Thread, unter Windows
        je nach Treiber einige zehn Millisekunden. Ein frisch eingesteckter
        Adapter darf ein paar Sekunden brauchen; eine ruckelnde Oberflaeche
        waehrend einer Show ist teurer als diese Verzoegerung.
        """
        import time as _t
        jetzt = _t.monotonic()
        letzte = getattr(self, "_portsuche_zeit", None)
        if letzte is not None and (jetzt - letzte) < self._PORTSUCHE_ALLE_S:
            return self._portsuche_wert
        self._portsuche_zeit = jetzt
        self._portsuche_wert = find_enttec_port()
        # OUT-70: gleich mitmerken, ob sich der Fund als Pro ausweist.
        try:
            self._portsuche_art = (port_art(self._portsuche_wert)
                                   if self._portsuche_wert else "")
        except Exception:
            self._portsuche_art = ""
        return self._portsuche_wert

    def _universen_mit_geraeten(self) -> list[int]:
        """Universen, in denen wirklich GERAETE stehen.

        ⚠️ Nicht ``state.universes``: dort landet auch, was nur in der
        Output-Konfiguration steht (``app_state.py:1786``) — vor einem solchen
        Universum zu warnen waere falsch, es rechnet ja fuer niemanden. Die
        Aussage lautet „es werden Kanaele fuer Geraete gerechnet, die nirgends
        hingehen", also ist der Patch die richtige Quelle.
        """
        try:
            return sorted({int(f.universe)
                           for f in self._state.get_patched_fixtures()})
        except Exception:
            return []

    def _update_ausgabe_label(self):
        """OUT-51/OUT-56: das Ausgabe-Label mit dem fuellen, was WIRKLICH
        rausgeht — und mit dem, was gar nicht erst rausgeht.

        Deckt alle drei Wege ab, nicht nur Enttec. Ein Ausfall schlaegt die
        Aufzaehlung: wenn etwas nicht sendet, ist das die Information, nicht die
        Liste der Universen. Die Entscheidung selbst steht in
        ``src/ui/ausgabe_label.py`` — dort ist sie ohne Fenster pruefbar.
        """
        # Der Statusbalken darf nie der Grund sein, warum das Fenster nicht
        # aufgeht: waehrend des Hochfahrens (und in Tests) gibt es weder das
        # Label noch einen fertigen OutputManager.
        if getattr(self, "_lbl_universe", None) is None:
            return
        try:
            om = self._state.output_manager
            wege = om.ausgabe_status()
            probleme = om.sende_probleme()
        except Exception:
            return
        # OUT-67: dieselbe Auskunft, laut — oben im Fenster, auch im Kiosk-
        # Modus (dort ist die Statusleiste ausgeblendet). Kein zweiter Timer,
        # keine zweite Abfrage: das Banner bekommt die eben gelesenen Wege.
        banner = getattr(self, "_ausgabe_banner", None)
        if banner is not None:
            # OUT-74: ein Adapter, der in zwei Zeilen steht, ist fuer keine
            # eingerichtet — er fehlt also in `wege`. Fuer das Banner ist das
            # trotzdem ein Ausfall („es kommt nichts an"), und im Kiosk-Modus
            # der einzige Ort, an dem es steht.
            banner_wege = wege
            try:
                from src.core.dmx import adapter_zeilen
                konflikte = adapter_zeilen.stoerungen(
                    getattr(self._state, "adapter_konflikte", None))
                if konflikte:
                    banner_wege = list(wege) + konflikte
            except Exception:
                banner_wege = wege
            banner.aktualisiere(om, banner_wege)
            # LAS-41: die Kiosk-Bestaetigung rueckt unter ein neues Banner.
            if getattr(self, "_kiosk_notaus_meldung", None) is not None:
                self._kiosk_notaus_meldung_lege_an()
        # OUT-56: gepatchte Universen ohne jeden Adapter. `sendet_wirklich` ist
        # dieselbe Frage, die der DMX-Monitor stellt (OUT-52) — eine zweite
        # Antwort darauf soll es nicht geben.
        #
        # ★★ EIGENES `try`, und das ist keine Kosmetik. Im ersten Wurf stand
        # dieser Aufruf im `try` darueber — dessen `return` bedeutet „gar keine
        # Anzeige". Ein Fehler in der ZUSATZ-Information haette damit die
        # BESTEHENDE geloescht: statt „U1 Enttec" stand dort nichts mehr. Die
        # Bestandstests aus OUT-51 sind darauf sofort rot gefallen, und sie
        # hatten recht. Dieselbe Klasse wie NET-12: ein breites `except` um
        # einen Aufruf macht dessen Ausfall unsichtbar — hier war der Ausfall
        # sogar sichtbar, nur als LEERE Anzeige, was schlimmer ist als die
        # unvollstaendige. Im Zweifel die bestehende Auskunft, nicht keine.
        try:
            # VJ-1: ein Bildschirm-Universum hat absichtlich keinen Ausgang.
            ist_bild = getattr(om, "ist_bildschirm_universum", None)
            ohne = [u for u in self._universen_mit_geraeten()
                    if not om.sendet_wirklich(u)
                    and not (callable(ist_bild) and ist_bild(u))]
        except Exception:
            ohne = []
        from src.ui.ausgabe_label import ausgabe_label
        text, farbe, tooltip = ausgabe_label(wege, probleme, ohne)
        self._lbl_universe.setText(text)
        self._lbl_universe.setStyleSheet(farbe)
        self._lbl_universe.setToolTip(tooltip)

    # ── Transport / Playback ──────────────────────────────────────────────────

    def _global_go(self):
        # UI-66: Leertaste trifft die Transport-Ziel-Liste — die gewaehlte, WENN
        # sie auf einem Executor liegt, sonst wie frueher der erste Executor der
        # aktuellen Page mit Liste (Regel a–d: src/core/cueliste_ziel.py);
        # dieselbe wie Kommandozeile, Web und OSC.
        self._global_transport("go", "GO")

    def _global_back(self):
        # UI-66: wie _global_go — frueher fest cue_stacks[0].
        self._global_transport("back", "Zurück")

    def _global_transport(self, aktion: str, anzeige: str):
        from src.core.cueliste_ziel import (bediene_cueliste, liegt_auf_executor,
                                            listen_name)
        stack = bediene_cueliste(self._state, aktion)
        if stack is None:
            return
        msg = f"{anzeige} „{listen_name(stack)}“"
        if not liegt_auf_executor(self._state, stack):
            msg += " — keine Cueliste liegt auf einem Executor, kein Licht"
        try:
            self.statusBar().showMessage(msg, 3000)
        except RuntimeError:
            pass        # Fenster schon abgebaut

    def _stop_all(self):
        pe = self._state.playback_engine
        if pe:
            # STOP ALL muss Executoren auf ALLEN Playback-Pages stoppen, nicht nur
            # auf der aktuell sichtbaren. `pe.executors` ist die Backwards-Compat-
            # Property (liefert NUR self.pages[current_page]) -> Chaser/Cues auf
            # anderen Pages liefen trotz STOP ALL weiter (sicherheitsrelevant).
            # Die korrekte Multi-Page-Logik liegt bereits in PlaybackEngine.stop_all().
            pe.stop_all()
        # Panik-Superset: auch die FunctionManager-Funktionen (VC-getriggerte Szenen/
        # EFX/Programmer-Matrizen) stoppen — nur `pe.stop_all()` liess die weiterlaufen.
        try:
            self._state.function_manager.stop_all()
        except Exception:
            pass

    # ── Undo/Redo ─────────────────────────────────────────────────────────────

    def event(self, ev):
        # UI-93: Strg+Z / Strg+Y / Strg+Umschalt+Z gehen zuerst an ein
        # Textfeld mit Fokus; bei sichtbarer Virtual Console dann an den
        # gemeinsamen Verlauf (Layout der Konsole UND Bearbeiten → Rückgängig,
        # in zeitlicher Reihenfolge) — sonst an Bearbeiten → Rückgängig.
        # Vorher lagen dieselben Folgen doppelt im Fenster (Menue +
        # VC-QShortcut); Qt wertet das als mehrdeutig und loest dann KEINE aus.
        if (ev.type() == QEvent.Type.ShortcutOverride
                and undo_kuerzel.vorrang(self, ev, self._lokales_undo)):
            return True
        # UI-146: Zeichen in ein Textfeld mit Fokus loesen nie ein
        # Fenster-Kuerzel aus (H = Highlight, Leertaste = GO, ...).
        if textfeld_vorrang.hat_vorrang(ev):
            return True
        # UI-94: Leertaste an einen per Tabulator fokussierten Knopf statt GO.
        if leertaste_fokus.hat_vorrang(self, ev):
            return True
        return super().event(ev)

    #: So heisst ein Layout-Schritt der Virtual Console im Menue und in der
    #: Statuszeile (der Layout-Verlauf kennt nur Schnappschuesse, keine Namen).
    VC_SCHRITT = "Layout der Virtual Console"

    def _vc_zeichenflaeche(self):
        """MIDI-18: die Zeichenflaeche der Virtual Console (auch wenn sie
        gerade nicht sichtbar ist), oder None, wenn sie nicht (mehr) lebt."""
        vc = getattr(self, "_vc_view", None)
        try:
            if vc is None or not vc._canvas_alive():
                return None
            return vc._canvas
        except RuntimeError:        # Ansicht schon abgebaut
            return None

    def _vc_leds_abschalten(self) -> None:
        """CDX-72: beim Beenden die Pult-LEDs der VC loeschen (vor close_all)."""
        try:
            canvas = self._vc_zeichenflaeche()
            if canvas is not None:
                canvas.led_abschalten()
        except Exception as e:
            print(f"[MainWindow] VC-LEDs beim Beenden: {e}")

    def _vc_verlauf(self):
        """Zeichenflaeche der Virtual Console, wenn sie die sichtbare Seite
        dieses Fensters ist — sonst None. Die Zeichenflaeche nimmt keinen
        Tastaturfokus, deshalb entscheidet die Sichtbarkeit, nicht der Fokus."""
        vc = getattr(self, "_vc_view", None)
        try:
            if (vc is None or not vc.isVisible() or vc.window() is not self
                    or not vc._canvas_alive()):
                return None
            return vc._canvas
        except RuntimeError:        # Ansicht schon abgebaut
            return None

    def _naechster_verlauf(self, wiederholen: bool):
        """Welcher Schritt ist als naechster dran? ``(quelle, name)`` mit
        ``quelle`` = ``"app"`` | ``"vc"`` | ``None``.

        UI-93 (Entscheidung des Betreibers, 13.10.): bei sichtbarer Virtual
        Console sind Layout-Verlauf und App-Verlauf fuer den Bediener EIN
        Verlauf. Zurueckgenommen wird der zuletzt GEMACHTE Schritt, wiederholt
        der zuletzt ZURUECKGENOMMENE — die Reihenfolge liefern die gemeinsamen
        Schrittnummern aus ``src/core/undo.py``. Ist die Virtual Console nicht
        zu sehen, gilt nur der App-Verlauf: ein Strg+Z im Patch soll kein
        Layout umbauen, das gerade niemand sieht.
        """
        app = getattr(self, "_undo_stack", None)
        canvas = self._vc_verlauf()
        a = v = None
        if app:
            a = app.redo_marke() if wiederholen else app.undo_schritt()
        if canvas is not None:
            v = canvas.redo_marke() if wiederholen else canvas.undo_schritt()
        if a is None and v is None:
            return None, None
        if v is None or (a is not None and a > v):
            return "app", (app.redo_label() if wiederholen else app.undo_label())
        return "vc", self.VC_SCHRITT

    def verlauf_schritt(self, wiederholen: bool) -> bool:
        """Den naechsten Schritt zuruecknehmen bzw. wiederholen.

        DIE eine Stelle fuer Taste, Menuepunkt und die ↶/↷-Knoepfe der
        Virtual Console — alle drei geben deshalb dieselbe Antwort.
        """
        quelle, name = self._naechster_verlauf(wiederholen)
        ok = False
        if quelle == "app":
            ok = (self._undo_stack.redo() if wiederholen
                  else self._undo_stack.undo())
        elif quelle == "vc":
            canvas = self._vc_verlauf()
            if canvas is not None:
                (canvas.redo if wiederholen else canvas.undo)()
                ok = True
        if ok:
            wort = "Wiederholt" if wiederholen else "Rückgängig"
            self.statusBar().showMessage(
                f"{wort}: {name}" if name else wort, 1500)
        self._refresh_undo_labels()
        return ok

    def _lokales_undo(self, wiederholen: bool) -> bool:
        """Tastenkuerzel bei sichtbarer Virtual Console; True = war zustaendig.

        Die Kuerzel der Menuepunkte ruhen, solange es im App-Verlauf nichts
        gibt — der gemeinsame Verlauf kann dann trotzdem einen Layout-Schritt
        haben. Deshalb nimmt das Fenster den Tastendruck hier selbst.
        """
        if self._vc_verlauf() is None:
            return False
        self.verlauf_schritt(wiederholen)
        return True

    def _do_undo(self):
        self.verlauf_schritt(False)

    def _do_redo(self):
        self.verlauf_schritt(True)

    def _clear_undo_history(self):
        if self._undo_stack:
            self._undo_stack.clear()
        # UI-93: ein Verlauf fuer den Bediener — das Layout der Virtual
        # Console gehoert dazu, auch wenn sie gerade nicht zu sehen ist.
        try:
            self._vc_view._canvas.verlauf_leeren()
        except (AttributeError, RuntimeError):
            pass
        self.statusBar().showMessage("Rückgängig-Verlauf geleert", 1500)
        self._refresh_undo_labels()

    def _refresh_undo_labels(self):
        if not hasattr(self, "_act_undo"):
            return
        # STAB-41 Nebenbefund: ``_stack.currentChanged`` und der Undo-Verlauf
        # rufen hier auch dann noch an, wenn die Menue-Aktionen schon abgebaut
        # sind (Fensterabbau; im Klick-Test nach fremdem deleteLater) — dann
        # still nichts tun statt „Internal C++ object already deleted“.
        import shiboken6
        if not (shiboken6.isValid(self._act_undo) and shiboken6.isValid(self._act_redo)):
            return
        spaeter = getattr(self, "_titel_markierung_spaeter", None)
        if spaeter is not None:
            spaeter()                         # UI-145
        quelle_u, u = self._naechster_verlauf(False)
        quelle_r, r = self._naechster_verlauf(True)
        # Die Titel tragen fremde Namen (Effekt, Stufe „Strobe & Blinder“):
        # ein einzelnes „&“ laese das Menue als Tastenkuerzel-Zeichen.
        from src.ui.menue_text import menue_text
        u = menue_text(u) if u else u
        r = menue_text(r) if r else r
        self._act_undo.setText(f"Rückgängig: {u}" if u else "Rückgängig")
        self._act_undo.setEnabled(quelle_u is not None)
        self._act_redo.setText(f"Wiederholen: {r}" if r else "Wiederholen")
        self._act_redo.setEnabled(quelle_r is not None)

    # ── Grand Master / BPM ────────────────────────────────────────────────────

    def _on_grand_master_changed(self, val: int):
        gm = val / 100.0
        try:
            self._state.output_manager.set_grand_master(gm)
        except Exception as e:
            print(f"[main_window] grand_master error: {e}")
        self._lbl_gm_val.setText(f"{val}%")
        self._gm_anzeige_setzen(val)

    def _on_kiosk_gm_changed(self, val: int):
        """UI-95: der Kiosk-Regler schreibt ueber denselben Weg wie der der
        Sektionsleiste (``output_manager.set_grand_master``); beide Anzeigen
        ziehen danach nach."""
        try:
            self._state.output_manager.set_grand_master(val / 100.0)
        except Exception as e:
            print(f"[main_window] grand_master error: {e}")
        self._gm_anzeige_setzen(val)

    def _gm_anzeige_setzen(self, val: int):
        """Alle GM-Regler und -Prozentanzeigen auf ``val`` stellen, OHNE
        valueChanged auszuloesen. Die eine Quelle der Wahrheit bleibt
        ``output_manager.grand_master``; Regler und Anzeige folgen nur."""
        for s_name, l_name in (("_slider_gm", "_lbl_gm_val"),
                               ("_slider_gm_kiosk", "_lbl_gm_val_kiosk")):
            slider = getattr(self, s_name, None)
            label = getattr(self, l_name, None)
            try:
                if slider is not None and slider.value() != val:
                    slider.blockSignals(True)
                    slider.setValue(val)
                    slider.blockSignals(False)
                if label is not None:
                    label.setText(f"{val}%")
            except RuntimeError:
                pass        # Fenster schon abgebaut

    def _sync_header_gm(self, gm: float):
        """GDS-1: externe grand_master-Aenderung -> Header-Fader/-Label nachfuehren,
        OHNE valueChanged auszuloesen (blockSignals) — sonst set_grand_master erneut
        und Feedback-Loop mit dem VC-Grandmaster-Fader.

        UI-95: der Kiosk-Regler folgt mit (``_gm_anzeige_setzen``)."""
        val = int(round(max(0.0, min(1.0, float(gm))) * 100))
        self._gm_anzeige_setzen(val)

    def _on_tap_tempo(self):
        """Topbar-TAP: derselbe Helfer wie der TAP im Tab „Erkennung" (BPM-09):
        1 Tipp = Beat-Phase auf „jetzt", ab dem 3. Tipp Suchhinweis, 4 Tipps = Tempo."""
        if not self._bpm_mgr:
            return
        from src.ui.bpm_tap_helper import get_tap_helper
        bpm = get_tap_helper().tap()
        if bpm > 0:
            self._lbl_bpm.setText(f"BPM: {bpm:.1f}".replace(".", ","))
            self._lbl_bpm.setStyleSheet(self._etikett_knopf_stil("#FFD700", 7))

    def _on_beat(self, idx: int):
        """Wird vom BPM-Manager im Background-Thread aufgerufen → in UI dispatchen."""
        try:
            QTimer.singleShot(0, lambda i=idx: self._flash_bpm_indicator(i))
        except Exception:
            pass

    def _update_bpm_label(self, bpm: float):
        """Aktualisiert die BPM-Anzeige sofort bei jeder Tempo-Aenderung (UI-Thread)."""
        try:
            if bpm and bpm > 0:
                self._lbl_bpm.setText(f"BPM: {bpm:.1f}".replace(".", ","))
                self._lbl_bpm.setStyleSheet(self._etikett_knopf_stil("#FFD700", 7))
            else:
                self._lbl_bpm.setText("BPM: --")
                self._lbl_bpm.setStyleSheet(self._etikett_knopf_stil("#888888", 7))
        except Exception:
            pass

    def _on_bpm_indicator_idle(self):
        self._bpm_indicator.setStyleSheet(self._BPM_DOT_IDLE)

    def _flash_bpm_indicator(self, idx: int = 0):
        # Akzent auf Beat 1 (alle beats_per_bar) — Index kommt direkt vom
        # Beat-Callback, kein Re-Read des privaten Zaehlers (war off-by-one).
        bpb = max(1, int(getattr(self._bpm_mgr, "beats_per_bar", 4) or 4)) if self._bpm_mgr else 4
        col = "#FFD700" if (idx % bpb == 0) else "#9DFF52"
        self._bpm_indicator.setStyleSheet(
            f"background:{col}; border:1px solid {col}; border-radius:11px; margin:2px;")
        self._bpm_indicator_timer.start()
        # BPM-Label synchron halten — auch wenn das Tempo extern (APC-TAP / Audio)
        # geaendert wurde und nicht ueber den Tap-Button im Hauptfenster.
        if self._bpm_mgr and self._bpm_mgr.bpm > 0:
            self._lbl_bpm.setText(f"BPM: {self._bpm_mgr.bpm:.1f}".replace(".", ","))
            self._lbl_bpm.setStyleSheet("color: #FFD700; padding: 0 8px;")

    def _set_bpm_manually(self):
        if not self._bpm_mgr:
            return
        current = self._bpm_mgr.bpm if self._bpm_mgr.bpm > 0 else 120.0
        val, ok = QInputDialog.getDouble(
            self, "BPM einstellen", "BPM (0 = aus, 20–999):",
            current, 0.0, 999.0, 1
        )
        if ok:
            if val > 0:
                self._bpm_mgr.set_manual_bpm(val)
            else:
                # A3D-17b: „0/aus" ueberstimmt laufende AUTO-Quellen und flippt in
                # MANUAL (turn_off), sonst setzt die naechste Audio-/OS2L-/Timeline-
                # Nachricht _bpm sofort wieder ('springt zurueck').
                self._bpm_mgr.turn_off()
            if val > 0:
                self._lbl_bpm.setText(f"BPM: {val:.1f}".replace(".", ","))
                self._lbl_bpm.setStyleSheet("color: #FFD700; padding: 0 8px;")
            else:
                self._lbl_bpm.setText("BPM: --")
                self._lbl_bpm.setStyleSheet("color: #888888; padding: 0 8px;")

    def _toggle_bpm_mode(self):
        if not self._bpm_mgr:
            return
        try:
            from src.core.engine.bpm_manager import BpmMode
            new = BpmMode.MANUAL if self._bpm_mgr.mode == BpmMode.AUTO else BpmMode.AUTO
            self._bpm_mgr.set_mode(new)
        except Exception as e:
            print(f"[main_window] toggle bpm mode error: {e}")

    def _update_bpm_mode_badge(self):
        """Aktualisiert das AUTO/MANUAL/Lock-Badge in der Top-Bar (UI-Thread)."""
        if not getattr(self, "_lbl_bpm_mode", None) or not self._bpm_mgr:
            return
        try:
            from src.core.engine.bpm_manager import BpmMode
            mgr = self._bpm_mgr
            if mgr.is_locked:
                txt, bg, fg = "LOCK", "#3a2a00", "#ffb000"   # UI-108: kurz, s. o.
            elif mgr.mode == BpmMode.AUTO:
                txt, bg, fg = "AUTO", "#10331a", "#9DFF52"
            else:
                txt, bg, fg = "MAN", "#33210f", "#f0883e"
            self._lbl_bpm_mode.setText(txt)
            # UI-123 (A-15): Rahmen in der Schriftfarbe = sichtbar antippbar;
            # Innenabstand um den Rahmen kleiner (gleiche Breite wie vorher).
            self._lbl_bpm_mode.setStyleSheet(
                f"QLabel {{ background:{bg}; color:{fg}; font-weight:bold;"
                f" border:1px solid {fg}; border-radius:3px; padding:0 5px; }}")
        except Exception:
            pass

    def _toggle_blackout(self, checked: bool):
        om = self._state.output_manager
        om.set_blackout(checked)
        # VCB-43: anzeigen, ob es wirklich dunkel IST — haelt eine VC-Taste den
        # Blackout, macht „aus“ hier nicht hell, und der Knopf bleibt an.
        self._sync_blackout_button(bool(om.blackout))

    def _sync_blackout_button(self, an: bool):
        """UI-58: der Knopf zeigt den ECHTEN Blackout-Zustand, auch wenn ihn ein
        VC-Taster, Web, OSC oder die Kommandozeile geschaltet hat.

        LAS-31: im Kiosk-Modus gibt es einen zweiten BLACKOUT-Knopf im
        NOT-AUS-Streifen. Beide zeigen dasselbe — die eine Quelle der Wahrheit
        ist ``output_manager.blackout`` (UI-58-Abo)."""
        for name in ("_btn_blackout", "_btn_blackout_kiosk"):
            btn = getattr(self, name, None)
            if btn is None:
                continue
            try:
                btn.blockSignals(True)
                btn.setChecked(bool(an))
                btn.blockSignals(False)
                btn.setStyleSheet(
                    "background:#cc0000; color:#ffffff; font-weight:bold;"
                    "border:2px solid #ff0000;" if an else "")
            except RuntimeError:
                pass        # Fenster schon abgebaut

    def _quick_record_cue(self):
        stacks = self._state.cue_stacks
        if not stacks:
            QMessageBox.information(self, "Cue aufnehmen",
                                    "Zuerst eine Cueliste im Playback-Tab anlegen.")
            return
        # UI-62: in die im Playback gewaehlte Cueliste (Rueckfall: erste) —
        # frueher fest cue_stacks[0], mit mehreren Listen landete der Cue falsch.
        stack = self._state.aufnahme_cueliste() or stacks[0]
        existing = [c.number for c in stack.cues]
        n = (max(existing) + 1.0) if existing else 1.0
        self._state.record_cue(stack, n, f"Cue {n:g}")
        try:
            self.statusBar().showMessage(
                f"Cue {n:g} in „{stack.name}“ aufgenommen", 3000)
        except RuntimeError:
            pass        # Fenster schon abgebaut

    # ── Multi-Page-Playback (T0.1) ─────────────────────────────────────────────

    def _page_prev(self):
        pe = self._state.playback_engine
        if pe:
            pe.set_page(pe.current_page - 1)

    def _page_next(self):
        pe = self._state.playback_engine
        if pe:
            pe.set_page(pe.current_page + 1)

    def _select_page_dialog(self):
        pe = self._state.playback_engine
        if not pe:
            return
        items = [f"Page {i+1}" for i in range(pe.MAX_PAGES)]
        item, ok = QInputDialog.getItem(
            self, "Page wählen", "Page:", items, pe.current_page, False
        )
        if ok and item:
            pe.set_page(items.index(item))

    def _on_page_changed(self, idx: int):
        """Engine meldet Page-Wechsel."""
        if hasattr(self, "_lbl_page"):
            self._lbl_page.setText(f"Page {idx + 1}")

    # ── Programmer-Hotkeys (T0.2) ─────────────────────────────────────────────

    def _programmer_view(self):
        """Holt den ProgrammerView falls instanziert."""
        return getattr(self, "_programmer_view_ref", None)

    def _global_highlight(self):
        pv = getattr(self, "_programmer_view", None)
        if pv and hasattr(pv, "_highlight"):
            pv._highlight()
        else:
            # FM-52: EIN Schritt im Programmer-Verlauf.
            from src.core.programmer_verlauf import schritt
            with schritt(self._state, "Hervorheben"):
                # Fallback: alle gepatchten Fixtures voll an
                for f in self._state.get_patched_fixtures():
                    self._state.set_programmer_value(f.fid, "intensity", 255)
                    self._state.set_programmer_value(f.fid, "color_r", 255)
                    self._state.set_programmer_value(f.fid, "color_g", 255)
                    self._state.set_programmer_value(f.fid, "color_b", 255)

    def _global_lowlight(self):
        pv = getattr(self, "_programmer_view", None)
        if pv and hasattr(pv, "_lowlight"):
            pv._lowlight()
        else:
            # FM-52: EIN Schritt im Programmer-Verlauf.
            from src.core.programmer_verlauf import schritt
            with schritt(self._state, "Abdunkeln"):
                for f in self._state.get_patched_fixtures():
                    self._state.set_programmer_value(f.fid, "intensity", 76)

    def _drei_finger_aktion(self, aktion: str) -> None:
        """UI-83: Drei-Finger-Tippen. Abschliessende Liste — nie eine
        Sicherheitsaktion (BLACKOUT, STOP ALL, GO, LASER NOT-AUS, Sperre)."""
        if self._kiosk_mode:
            return
        try:
            # Pruefung UI-83: Touch-Lock (Display-only) = kein Finger steuert
            from src.ui.virtualconsole.vc_widget import VCWidget
            if VCWidget.input_locked:
                return
        except Exception:
            return
        ziele = {
            "programmer_leeren": self._global_clear_programmer,
            "page_naechste": self._page_next,
            "page_vorherige": self._page_prev,
        }
        f = ziele.get(aktion)
        if f is None:
            return
        f()
        try:
            from src.ui.gesten_prefs import DREI_FINGER_AKTIONEN
            text = dict(DREI_FINGER_AKTIONEN).get(aktion, aktion)
            self.statusBar().showMessage(f"Drei-Finger-Tippen: {text}", 2500)
        except Exception:
            pass

    def _system_gesten_pruefen(self) -> None:
        """UI-136: Hinweis auf aktive System-Gesten (s. ``system_gesten``)."""
        try:
            from src.ui import system_gesten
            system_gesten.beim_start(self, bool(self._kiosk_mode))
        except Exception as e:
            print(f"[main_window] System-Gesten pruefen: {e}")

    def _open_gesten_dialog(self) -> None:
        from src.ui.widgets.gesten_dialog import GestenDialog
        dialog_hilfe.ausfuehren(GestenDialog(self))

    def _global_clear_programmer(self):
        self._state.clear_programmer()

    def _global_copy_programmer(self):
        pv = getattr(self, "_programmer_view", None)
        if pv and hasattr(pv, "_copy_to_clipboard"):
            pv._copy_to_clipboard()

    def _global_paste_programmer(self):
        pv = getattr(self, "_programmer_view", None)
        if pv and hasattr(pv, "_paste_from_clipboard"):
            pv._paste_from_clipboard()

    def _on_toggle_implicit_brightness(self, checked: bool):
        """Schaltet die implizite Grundhelligkeit (4a²) um. AUS = strikte Trennung
        Farbe/Dimmer: eine reine Farbe macht den Dimmer NICHT automatisch auf. Der
        Renderer liest das Flag live pro Frame, die Aenderung greift also sofort."""
        self._state.implicit_brightness = bool(checked)
        msg = ("Farbe macht automatisch hell: AN"
               if checked else
               "Strikte Trennung Farbe/Dimmer: AN (Farbe macht NICHT automatisch hell)")
        try:
            self.statusBar().showMessage(msg, 4000)
        except Exception:
            pass

    def _sync_render_toggles(self):
        """Spiegelt zustands-abhaengige Menue-Schalter nach Laden/Neue-Show wider
        (ohne erneut das toggled-Signal auszuloesen)."""
        act = getattr(self, "_act_implicit", None)
        if act is not None:
            act.blockSignals(True)
            act.setChecked(bool(getattr(self._state, "implicit_brightness", False)))
            act.blockSignals(False)

    # ── Validation-Banner (Section-Bar) ───────────────────────────────────────

    def _refresh_validation_banner(self):
        """Laeuft Validation (ohne Fix) und aktualisiert Banner-Text."""
        try:
            from src.core import sync
            issues = sync.validate_and_repair(self._state, fix=False)
            # CDX-58: auch ein reiner Hinweis ('info') zeigt das Banner.
            banner = sync.banner_zusammenfassung(issues)
            if banner is None:
                self._lbl_validation.hide()
                return
            text, color = banner
            self._lbl_validation.setText(text)
            self._lbl_validation.setStyleSheet(
                f"background:{color}; color:#000; font-weight:bold;"
                f" border-radius:3px; padding:2px 8px;"
            )
            self._lbl_validation.show()
            self._lbl_validation._cached_issues = issues
        except Exception as e:
            print(f"[main_window] validation refresh error: {e}")
            self._lbl_validation.hide()

    def _show_validation_dialog(self):
        """Oeffnet Validation-Dialog auf Klick aufs Banner."""
        try:
            from src.ui.widgets.validation_dialog import ValidationDialog
            issues = getattr(self._lbl_validation, "_cached_issues", None)
            if issues is None:
                from src.core.sync import validate_and_repair
                issues = validate_and_repair(self._state, fix=False)
            dialog_hilfe.ausfuehren(ValidationDialog(issues, self))
            # Nach Dialog ggf. neu pruefen (User koennte Auto-Repair gestartet haben)
            self._refresh_validation_banner()
        except Exception as e:
            print(f"[main_window] validation dialog error: {e}")

    # ── Quick-Snapshot (Section-Bar Button) ───────────────────────────────────

    def _quick_snapshot(self):
        """Speichert aktuellen Programmer in den naechsten leeren Snapshot-Slot."""
        try:
            sv = getattr(self, "_snapshots_view", None)
            if sv is None:
                QMessageBox.information(self, "Snapshot", "Snapshots-View nicht initialisiert.")
                return
            # Naechsten leeren Slot finden
            free_idx = None
            for i in range(len(sv._snapshots)):
                if sv._snapshots[i].is_empty():
                    free_idx = i
                    break
            if free_idx is None:
                QMessageBox.warning(self, "Snapshot",
                    "Alle 48 Slots belegt. Bitte einen leeren oder den Snapshots-Tab öffnen.")
                return
            # Programmer pruefen
            if not self._state.programmer:
                QMessageBox.information(self, "Snapshot",
                    "Programmer ist leer - nichts zu speichern.")
                return
            # FM-51 Scheibe B: gemeinsamer Vorab-Check aller Speicherwege —
            # hat die Auswahl keine Werte, weder Namen noch Kanaele abfragen.
            from src.ui.views.snap_file_panel import (
                KEINE_WERTE_IM_SCOPE, scope_ohne_werte)
            if scope_ohne_werte(self._state, self._state.programmer):
                QMessageBox.information(self, "Snapshot", KEINE_WERTE_IM_SCOPE)
                return
            # Name abfragen + capture
            name, ok = QInputDialog.getText(
                self, "Snapshot speichern",
                f"Name für Snapshot Slot {free_idx + 1}:",
                text=f"Snap {free_idx + 1}"
            )
            if not ok or not name.strip():
                return
            # Kanal-Auswahl wie im Snapshots-Tab / in der Snap-Bibliothek: NICHT
            # den ganzen Programmer (inkl. eines evtl. mit-scharfen Dimmers) blind
            # speichern, sondern fragen, WELCHE Attribut-Gruppen (Farbe / Dimmer /
            # …) in den Snapshot wandern. So kommt ein Dimmer nur mit, wenn man ihn
            # bewusst angehakt laesst (loest Davids "Color speichert Dimmer mit").
            import copy
            from src.ui.views.snap_file_panel import ChannelSelectDialog, _scope
            from PySide6.QtWidgets import QDialog
            vals = copy.deepcopy(self._state.programmer)
            # FM-51 Scheibe B: derselbe Schluessel-Scope wie die drei anderen
            # Speicherwege (vorher fehlte hier sogar die Kopf-Einschraenkung).
            dlg = ChannelSelectDialog(vals, self, **_scope(self._state))
            with dialog_hilfe.offen(dlg):
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                vals = dlg.filter_programmer(vals)
            if not vals:
                QMessageBox.information(self, "Snapshot",
                    "Keine Kanäle ausgewählt - Snapshot nicht gespeichert.")
                return
            sv._snapshots[free_idx].name = name.strip()
            sv._snapshots[free_idx].values = vals
            sv._buttons[free_idx].refresh()
            sv._save_to_disk()
            self.statusBar().showMessage(
                f"Snapshot '{name}' in Slot {free_idx + 1} gespeichert", 3000
            )
        except Exception as e:
            print(f"[main_window] quick_snapshot error: {e}")
            QMessageBox.warning(self, "Snapshot Fehler", str(e))

    # ── Mock / Visualizer ─────────────────────────────────────────────────────

    def _toggle_mock(self, checked: bool):
        self._state.mock_mode = checked
        if checked:
            self._lbl_mock.setText("MOCK")
            self._lbl_mock.setStyleSheet("color: #FFD700; font-weight: bold;")
            self._open_visualizer()
        else:
            self._lbl_mock.setText("")
            self._lbl_mock.setStyleSheet("")

    def _open_music_window(self):
        """Öffnet die Musik-View als kleines eigenes Fenster (Now Playing)."""
        try:
            from PySide6.QtWidgets import QMainWindow
            from src.ui.views.music_view import MusicView
            win = getattr(self, "_music_window", None)
            if win is not None:
                try:
                    win.close()
                    win.deleteLater()
                except Exception:
                    pass
            self._music_window = QMainWindow(self)
            self._music_window.setWindowTitle("LightOS — Musik")
            self._music_window.setCentralWidget(MusicView())
            self._music_window.resize(520, 560)
            self._music_window.show()
        except Exception as e:
            print(f"[main_window] music window error: {e}")

    def _open_visualizer(self):
        # VIZ-12 Schritt 4 (Dauerfenster): existiert das Fenster bereits,
        # NICHT mehr schliessen/neu bauen -- nur nach vorn holen. Kamera/
        # Modus/Helligkeit bleiben so ueber mehrfaches Oeffnen erhalten.
        # Neubau nur noch, wenn es das Fenster nie gab (None). Ein expliziter
        # "Szene neu laden"-Menuepunkt (Schritt 5) uebernimmt den Cache-Buster-
        # Reload, der frueher bei jedem Open erzwungen wurde.
        if self._visualizer_window is not None:
            # show() restauriert ein MINIMIERTES Top-Level-Fenster nicht
            # (Qt laesst den WindowMinimized-State stehen) -> showNormal().
            if self._visualizer_window.isMinimized():
                self._visualizer_window.showNormal()
            else:
                self._visualizer_window.show()
            self._visualizer_window.raise_()
            self._visualizer_window.activateWindow()
            return
        # VIZ-115: vorab per Kindprozess pruefen, ob WebGL geht — sonst
        # Meldung statt nativem Absturz der ganzen App.
        try:
            from src.ui.visualizer.webgl_probe import vor_3d_start
            _ent = vor_3d_start()
        except Exception as e:
            print(f"[MainWindow] WebGL-Probe nicht verfuegbar: {e}")
            _ent = None
        if _ent is not None and not _ent.erlaubt:
            QMessageBox.information(self, "3D-Ansicht nicht verfügbar", _ent.meldung)
            return
        try:
            from src.ui.visualizer.visualizer_window import VisualizerWindow
            self._visualizer_window = VisualizerWindow(self)
            self._visualizer_window.show()
            self._visualizer_window.raise_()
            self._visualizer_window.activateWindow()
        except Exception as e:
            self._visualizer_window = None
            print(f"[MainWindow] Visualizer start error: {e}")
            # XPLAT-46: auf nativem ARM64-Python fehlt QtWebEngine - dort
            # nennt die Meldung x64-Python als Abhilfe statt "neu installieren".
            from src.core.plattform_hinweis import visualizer_startfehler_text
            QMessageBox.warning(
                self,
                "Visualizer nicht verfügbar",
                visualizer_startfehler_text(e),
            )

    def _close_visualizer(self):
        if self._visualizer_window:
            self._visualizer_window.close()

    # ── Output-Konfiguration ──────────────────────────────────────────────────

    def _open_output_config(self, assistent: bool = False):
        from src.ui.widgets.output_config import OutputConfigDialog
        dlg = OutputConfigDialog(self)
        if assistent is True:
            # OUT-70: gleich den Assistenten zeigen — erst wenn der Dialog
            # steht (Timer haengt am Dialog und stirbt mit ihm).
            t = QTimer(dlg)
            t.setSingleShot(True)
            t.timeout.connect(dlg._assistent_oeffnen)
            t.start(0)
        dialog_hilfe.ausfuehren(dlg)
        self._check_hardware()

    # ── OUT-70: Hinweis „neues DMX-Interface“ ────────────────────────────────

    def _interface_hinweis_an(self) -> bool:
        try:
            from src.ui.views.programmer_view import _load_prefs
            from src.ui.interface_hinweis import PREF
            return bool(_load_prefs().get(PREF, True))
        except Exception:
            return True

    def _interface_hinweis_schalten(self, an: bool):
        try:
            from src.ui.views.programmer_view import _save_prefs
            from src.ui.interface_hinweis import PREF
            _save_prefs({PREF: bool(an)})
        except Exception as e:
            print(f"[main_window] interface_hinweis prefs error: {e}")
        if not an:
            hinweis = getattr(self, "_interface_hinweis", None)
            if hinweis is not None:
                hinweis.schliesse()

    def _interface_hinweis_klick(self, *_):
        self._open_output_config(assistent=True)

    def _open_channel_modifiers(self):
        try:
            from src.ui.widgets.channel_modifier_dialog import ChannelModifierDialog
            dialog_hilfe.ausfuehren(ChannelModifierDialog(self))
        except Exception as e:
            print(f"[main_window] channel_modifier open error: {e}")

    # ── Show-Datei ────────────────────────────────────────────────────────────

    def _new_show(self):
        # UI-69: mit ungespeicherten Aenderungen ersetzt die Speichern-Frage
        # die Verwerfen-Bestaetigung (zwei Dialoge hintereinander waeren einer
        # zu viel) — „Verwerfen" ist dort die ausdrueckliche Zustimmung.
        if not self._gruppen_editor_klaeren():      # FM-84
            return
        if self._has_unsaved_changes() and not _exit_prompt_suppressed():
            if not self._rueckfrage_ungespeichert(
                    "Neue Show", "Vor dem Leeren speichern?"):
                return
        else:
            reply = QMessageBox.question(self, "Neue Show",
                "Aktuelle Show komplett verwerfen und leer neu beginnen?\n\n"
                "Gepatchte Fixtures, Virtual Console, Funktionen, Paletten und "
                "Bibliothek werden geleert.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply != QMessageBox.StandardButton.Yes:
                return
            # STAB-32: ohne Speichern-Frage (headless) verwirft „Ja" auch
            # ungespeicherte Aenderungen.
            if self._has_unsaved_changes():
                self._sicherung_vor_verwerfen()
        from src.core.show.show_file import reset_show
        reset_show()
        self._current_show_path = None
        self._demo_dateiname = None
        self._aus_auto_save = False
        self._sicherung_herkunft = None
        self.setWindowTitle("LightOS")
        self._sync_render_toggles()
        self._show_stand_merken()

    def _open_show(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Show öffnen", self._default_show_dir(),
            "LightOS Show (*.lshow);;Alle Dateien (*)"
        )
        if not path:
            return
        self._open_show_nach_rueckfrage(path)

    def _open_show_nach_rueckfrage(self, path: str):
        """UI-69: „Show öffnen" und die Zuletzt-Liste ersetzen die offene Show —
        ungespeicherte Aenderungen vorher anbieten zu sichern. Die Auto-Save-
        Wiederherstellung beim Start ruft ``_open_show_path`` direkt (dort gibt
        es noch nichts zu verlieren)."""
        if not self._gruppen_editor_klaeren():      # FM-84
            return
        if self._has_unsaved_changes() and not _exit_prompt_suppressed():
            if not self._rueckfrage_ungespeichert(
                    "Show öffnen", "Vor dem Öffnen der anderen Show speichern?"):
                return
        elif self._has_unsaved_changes():
            self._sicherung_vor_verwerfen()      # STAB-32: headless ohne Frage
        self._open_show_path(path)

    def _rebuild_demo_menu(self):
        """DEMO-8: Untermenue Datei -> „Demo-Show öffnen" aus dem Demo-Ordner
        bei den Programmdateien fuellen; ohne Demos ein ausgegrauter Hinweis."""
        menu = getattr(self, "_demo_menu", None)
        if menu is None:
            return
        from src.core import demo_shows
        menu.clear()
        try:
            demos = demo_shows.liste()
        except Exception as e:
            print(f"[main_window] demo list error: {e}")
            demos = []
        if not demos:
            leer = menu.addAction("(keine Demo-Shows vorhanden)")
            leer.setEnabled(False)
            leer.setToolTip(demo_shows.BAU_HINWEIS)
            leer.setStatusTip(demo_shows.BAU_HINWEIS)
            return
        for demo in demos:
            act = menu.addAction(demo.titel)
            act.setToolTip(demo.beschreibung)
            act.setStatusTip(demo.beschreibung)
            act.triggered.connect(lambda _=False, d=demo: self._open_demo_show(d))

    def _open_demo_show(self, demo):
        """DEMO-8: Demo-Show als NEUE, ungespeicherte Show oeffnen. Das Original
        liegt bei den Programmdateien (im Setup schreibgeschuetzt) und wird nur
        gelesen."""
        if not self._gruppen_editor_klaeren():      # FM-84
            return
        if self._has_unsaved_changes() and not _exit_prompt_suppressed():
            if not self._rueckfrage_ungespeichert(
                    "Demo-Show öffnen", "Vor dem Öffnen der Demo-Show speichern?"):
                return
        self._open_show_path(demo.pfad, demo=demo)

    def _open_show_path(self, path: str, wiederherstellung: bool = False,
                        sicherung=None, demo=None, beim_start: bool = False):
        """Show laden. ``wiederherstellung``: ``path`` ist die Auto-Save-Datei
        (Absturz-Wiederherstellung beim Start) — siehe unten. ``sicherung``
        (STAB-32): ``path`` ist eine versionierte Sicherung und oeffnet sich
        als NEUE ungespeicherte Show. ``demo`` (DEMO-8): ``path`` ist eine
        mitgelieferte Demo-Show."""
        from src.core.show.show_file import (load_show, letzte_ladeprobleme,
                                              letzte_ladehinweise)
        ok, msg = load_show(path)
        if ok:
            self._demo_dateiname = None
        if ok and sicherung is not None:
            # Wie die Absturz-Wiederherstellung: der Stand steht in keiner
            # Show-Datei des Nutzers. Kein Pfad (Speichern = „Speichern
            # unter" — weder das Original noch die Sicherung wird
            # ueberschrieben), nicht in die Zuletzt-Liste, als ungespeichert
            # markiert. Der Show-Name bleibt fuer weitere Sicherungen erhalten.
            self._current_show_path = None
            self._aus_auto_save = True
            self._sicherung_herkunft = sicherung.show
            self.setWindowTitle(
                f"LightOS  -  {sicherung.show} (Sicherung vom {sicherung.zeit_text})")
            self.statusBar().showMessage(
                "Ältere Version geöffnet — zum Behalten speichern", 6000)
            self._sync_render_toggles()
        elif ok and demo is not None:
            # DEMO-8: wie nach der Wiederherstellung — kein Pfad (Speichern =
            # „Speichern unter" im Show-Ordner, nie zurueck in den
            # Programmordner), nicht in die Zuletzt-Liste. Ohne Pfad gilt die
            # Show ueber ``_neue_show_hat_inhalt`` als ungespeichert.
            self._current_show_path = None
            self._aus_auto_save = False
            self._sicherung_herkunft = None
            self._demo_dateiname = demo.dateiname
            self.setWindowTitle(f"LightOS  -  {demo.titel} (Demo, nicht gespeichert)")
            self.statusBar().showMessage(
                "Demo-Show geöffnet — „Speichern“ legt deine eigene Kopie an", 6000)
            self._sync_render_toggles()
        elif ok and wiederherstellung:
            # UI-69-Korrektur: der wiederhergestellte Stand steht NUR im
            # Auto-Save, in keiner Show-Datei des Nutzers. Galt er als „geoeffnet
            # aus auto_save.lshow", fragte Beenden nicht, und Strg+S schrieb in
            # die Auto-Save-Datei (die der naechste Auto-Save ueberschreibt).
            # Darum: kein Pfad (Speichern = „Speichern unter"), nicht in die
            # Zuletzt-Liste, und als ungespeichert markiert — auch eine Show
            # ohne Cuelisten/Funktionen fragt dann beim Beenden. Den
            # Originalpfad kennt der Auto-Save nicht; raten (z. B. der erste
            # Eintrag der Zuletzt-Liste) koennte eine fremde Show ueberschreiben.
            self._current_show_path = None
            self._aus_auto_save = True
            self._sicherung_herkunft = None
            self.setWindowTitle("LightOS  -  wiederhergestellt (nicht gespeichert)")
            self.statusBar().showMessage(
                "Auto-Save wiederhergestellt — bitte speichern", 6000)
            self._sync_render_toggles()
        elif ok:
            self._current_show_path = path
            self._aus_auto_save = False
            self._sicherung_herkunft = None
            self.setWindowTitle(f"LightOS  -  {msg}")
            # UI-145: die Lademeldung verdeckt in der Statuszeile kurz die
            # Anzeigen „Enttec/Web“. Beim Start (``--show``) steht der Name
            # ohnehin im Titel — gemeldet wird nur nach einem Handgriff.
            if not beim_start:
                self.statusBar().showMessage(msg, 4000)
            self._show_stand_merken(nachlaufend=True)   # UI-69: Laden ist keine Aenderung
            _add_recent_file(path)
            self._rebuild_recent_menu()
            self._sync_render_toggles()
        if ok:
            # QA-126: Stern (UI-145) sofort angleichen. Eine geoeffnete
            # Sicherung ist ungespeichert, der Titel kam aber ohne Stern und
            # bekam ihn erst mit dem 300-ms-/3-s-Timer — der Titel sprang
            # kurz nach dem Oeffnen um (unter Last in Tests sichtbar). Ohne
            # Pfad = Sicherung/Demo/Wiederherstellung; der normale Zweig
            # gleicht schon in ``_show_stand_merken`` an.
            if self._current_show_path is None:
                self._titel_markierung_pruefen()
            # ★★ QA-50: Der Loader ist bewusst tolerant — eine Show mit einem
            # kaputten Block soll sich oeffnen lassen. Falsch war, dass davon
            # NICHTS uebrig blieb: es stand „geladen" da, und das naechste
            # Speichern schrieb den unvollstaendigen Stand zurueck. **Der
            # Verlust entsteht nicht beim Laden, sondern beim Speichern
            # danach** — und war bis dahin fuer niemanden sichtbar.
            probleme = letzte_ladeprobleme()
            # STAB-37: Hinweise, bei denen von der Show nichts verworfen wurde
            # (ein Profil steht doppelt in der Geraete-Bibliothek). Sie standen
            # unter „konnten nicht gelesen werden … Verlust“ — eine vollstaendig
            # geladene Demo-Show meldete so einen Schaden, den es nicht gab.
            hinweise = letzte_ladehinweise()
            if probleme:
                gekuerzt = probleme[:8]
                rest = len(probleme) - len(gekuerzt)
                QMessageBox.warning(
                    self, "Show unvollstaendig geladen",
                    "Diese Teile der Show konnten nicht gelesen werden:\n\n  • "
                    + "\n  • ".join(gekuerzt)
                    + (f"\n  … und {rest} weitere" if rest else "")
                    + "\n\n⚠ SPEICHERN SCHREIBT DEN VERLUST FEST. Wenn die "
                      "Datei wichtig ist: erst eine Kopie sichern."
                    + _ladehinweise_text(hinweise))
            elif hinweise:
                # Kein Dialog: gelesen ist alles. Der Hinweis kommt HINTER das,
                # was die Statuszeile gerade sagt — „bitte speichern“ bzw.
                # „Speichern legt deine eigene Kopie an“ ist das, wonach der
                # Nutzer handeln muss, und darf nicht verdraengt werden.
                leiste = self.statusBar()
                bisher = leiste.currentMessage()
                leiste.showMessage(
                    (bisher + "  ·  " if bisher else "")
                    + "Hinweis: " + hinweise[0]
                    + (f" (und {len(hinweise) - 1} weitere)" if len(hinweise) > 1 else ""),
                    15000)
        else:
            # UI-145: eine verschwundene Datei fliegt aus „Zuletzt verwendet“.
            if not os.path.exists(path):
                key = _canon_path(path)
                recents = _load_recent_files()
                rest = [p for p in recents if _canon_path(p) != key]
                if len(rest) != len(recents):
                    _save_recent_files(rest)
                    self._rebuild_recent_menu()
                    msg += "\n\nDer Eintrag wurde aus „Zuletzt verwendet“ entfernt."
            QMessageBox.warning(self, "Show nicht geöffnet", msg)

    def _rebuild_recent_menu(self):
        if not hasattr(self, "_recent_menu") or self._recent_menu is None:
            return
        self._recent_menu.clear()
        recents = _load_recent_files()
        if not recents:
            empty = self._recent_menu.addAction("(leer)")
            empty.setEnabled(False)
            return
        labels = _recent_menu_labels(recents)
        for path, short in zip(recents, labels):
            act = self._recent_menu.addAction(_mitte_kuerzen(short))
            act.setToolTip(path)  # voller Pfad bleibt im Tooltip
            act.triggered.connect(weak_slot(self._open_show_nach_rueckfrage, path))
        self._recent_menu.addSeparator()
        clear_act = self._recent_menu.addAction("Liste leeren")
        clear_act.triggered.connect(self._clear_recent_files)

    def _clear_recent_files(self):
        _save_recent_files([])
        self._rebuild_recent_menu()

    def _import_mvr(self, pfad: str | None = None):
        """VIZ-56: MVR-Datei lesen, Vorschau zeigen, anlegen."""
        from src.ui.widgets.mvr_import_dialog import importieren_starten
        return importieren_starten(self, self._state, pfad)

    def _export_mvr(self, pfad: str | None = None):
        """VIZ-56: Patch + 3D-Lagen als MVR-Datei schreiben."""
        from src.ui.widgets.mvr_export import exportieren_starten
        return exportieren_starten(self, self._state, pfad)

    def _import_qxw(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "XML-Workspace importieren", "", "XML Workspace (*.qxw);;Alle Dateien (*)"
        )
        if not path:
            return
        try:
            from src.core.show.qxw_importer import import_qxw
            result = import_qxw(path)
        except Exception as e:
            QMessageBox.warning(self, "Import-Fehler", str(e))
            return
        if not result.get("ok"):
            QMessageBox.warning(self, "Import-Fehler", result.get("message", "Unbekannter Fehler"))
            return
        # FIMP-05: geparste Fixtures tatsächlich in die Show/Patch-Struktur
        # übernehmen — vorher wurde das Ergebnis nur angezeigt und verworfen.
        # Nutzt den regulären Patch-Pfad (AppState.add_fixture + die kanonische
        # dict→PatchedFixture-Konvertierung aus show_file). Frische fids, da
        # QLC+-IDs 0-basiert sind und mit dem bestehenden Patch kollidieren
        # können — add_fixture würde sonst umnummerieren.
        from src.core.show.show_file import _patched_fixture_from_data
        added = 0
        collided = []
        for fx in result.get("fixtures", []):
            try:
                d = dict(fx)
                d["fid"] = self._state.next_fid()
                pf = _patched_fixture_from_data(d, d["fid"])
                # FIMP-05b (Review): DMX-Adresskollision mit dem bestehenden Patch
                # (oder bereits importierten Fixtures) erkennen und MELDEN, statt sie
                # still zu überlappen — sonst überschreiben sich zwei Fixtures im
                # 44-Hz-Render auf denselben Kanälen ohne jede Warnung. Import bleibt
                # vollständig (die QLC+-Adressen sind Nutzer-Absicht); der Nutzer
                # sieht die Kollision und kann sie im Patch auflösen.
                try:
                    if self._state.check_address_conflict(
                            pf.universe, pf.address, pf.channel_count):
                        collided.append(
                            f"{d.get('name', 'Fixture')} (U{pf.universe}@{pf.address})")
                except Exception:
                    pass
                self._state.add_fixture(pf, undoable=False)
                added += 1
            except Exception as e:
                print(f"[qxw_import] Fixture-Übernahme fehlgeschlagen: {e}")
        skipped = result.get("skipped_fixtures", [])
        parts = [result.get("message", "")]
        parts.append(f"\nIn die Show übernommen: {added} Fixtures.")
        if skipped:
            parts.append(f"Übersprungen (fehlerhaft): {len(skipped)}.")
        if collided:
            _shown = ", ".join(collided[:5]) + ("…" if len(collided) > 5 else "")
            parts.append(
                f"⚠ {len(collided)} Fixture(s) überlappen im DMX mit bestehendem "
                f"Patch — bitte Adressen prüfen: {_shown}")
        parts.append(
            "\n\nHinweis: Funktionen / VC-Widgets werden geparst, "
            "aber das vollständige Mapping in LightOS-Strukturen "
            "ist nicht automatisch (Profil-IDs unterscheiden sich)."
        )
        QMessageBox.information(self, "QLC+ Import", "\n".join(parts))

    def _default_show_dir(self) -> str:
        """UXT-11: sinnvolles Start-Verzeichnis für Show-Dialoge — der Ordner der
        aktuellen Show, sonst ein angelegter ``…/LightOS/shows``-Ordner (statt
        dem Arbeitsverzeichnis/Repo-Root, wo Test-Shows bisher landeten)."""
        if self._current_show_path:
            d = os.path.dirname(self._current_show_path)
            if d and os.path.isdir(d):
                return d
        base = os.path.join(app_data_dir(), "shows")
        try:
            os.makedirs(base, exist_ok=True)
        except Exception:
            pass
        return base

    def _save_show(self) -> bool:
        """Speichern; True, wenn die Show danach in einer Datei steht (UI-69:
        die Rueckfragen brechen bei False ab, statt die Arbeit zu verwerfen)."""
        if not self._current_show_path:
            return self._save_show_as()
        return self._do_save(self._current_show_path)

    def _save_show_as(self) -> bool:
        start = self._default_show_dir()
        if self._demo_dateiname and not self._current_show_path:
            # DEMO-8: Namensvorschlag fuer die eigene Kopie einer Demo-Show.
            start = os.path.join(start, self._demo_dateiname)
        path, _ = QFileDialog.getSaveFileName(
            self, "Show speichern", start,
            "LightOS Show (*.lshow)"
        )
        if path:
            if not path.endswith(".lshow"):
                path += ".lshow"
            self._current_show_path = path
            self._demo_dateiname = None
            return self._do_save(path)
        return False

    def _views_in_state(self, nur_vergleich: dict | None = None) -> list[str]:
        """Was die Views erst beim Speichern herausgeben (VC-Layout, Snapshots,
        Kanal-Gruppen), in den State uebernehmen. Liefert die Teile, die sich
        nicht einsammeln liessen.

        UI-69: aus ``_do_save`` herausgezogen — der Aenderungs-Vergleich braucht
        denselben Stand, sonst saehe er VC-Aenderungen nie.

        ``nur_vergleich``: statt in den State in dieses Dict schreiben (Schluessel
        = Block der Show-Datei) — fuer den Vergleich. Der darf den State NICHT
        anfassen: ``state._vc_layout`` haelt nach dem Laden noch die
        uebersprungenen Widgets (QA-50), die ``to_dict`` nicht kennt; ein blosser
        Vergleich ueberschrieb sie, und der naechste Auto-Save schrieb die Show
        ohne sie (Verlust nach einem Absturz)."""
        verloren: list[str] = []

        def _ablegen(block: str, attr: str, wert) -> None:
            if nur_vergleich is None:
                setattr(self._state, attr, wert)
            else:
                nur_vergleich[block] = wert

        # VC-Layout (Buttons/Fader) aus dem aktuellen Canvas uebernehmen
        try:
            _ablegen("virtual_console", "_vc_layout", self._vc_view.to_dict() or {})
            # QA-50: Beim Laden uebersprungene Widgets stehen NICHT im
            # to_dict — dieses Speichern loescht sie endgueltig. Der
            # richtige Moment fuer die Warnung ist genau hier: beim Laden
            # war der Verlust noch nicht eingetreten.
            uebersprungen = getattr(
                self._vc_view, "uebersprungene_widgets", lambda: [])()
            if uebersprungen:
                verloren.append(
                    "Virtual Console: "
                    f"{len(uebersprungen)} Bedienelement(e) konnten beim "
                    f"Laden nicht gebaut werden und werden mit diesem "
                    f"Speichern GELOESCHT — " + "; ".join(uebersprungen[:3]))
        except Exception as e:
            print(f"[main_window] collect vc layout error: {e}")
            verloren.append(f"Virtual Console ({e})")
        # Snapshots (pro Show) aus der View uebernehmen
        try:
            sv = getattr(self, "_snapshots_view", None)
            if sv is not None:
                _ablegen("snapshots", "_snapshots_data", sv.to_dict() or [])
        except Exception as e:
            print(f"[main_window] collect snapshots error: {e}")
            verloren.append(f"Snapshots ({e})")
        # Kanal-Gruppen (pro Show, SDK-02) aus der View uebernehmen
        try:
            cg = getattr(self, "_channel_groups_view", None)
            if cg is not None and hasattr(cg, "to_dict"):
                _ablegen("channel_groups", "_channel_groups_data", cg.to_dict() or [])
        except Exception as e:
            print(f"[main_window] collect channel groups error: {e}")
            verloren.append(f"Kanal-Gruppen ({e})")
        return verloren

    def _show_stand_merken(self, nachlaufend: bool = False) -> None:
        """UI-69: aktuellen Stand als „gespeichert" merken (nach Laden,
        Speichern, Neue Show).

        ``nachlaufend``: nach dem Laden noch einmal im naechsten Durchlauf der
        Ereignisschleife. Manche Views bauen per ``singleShot(0)`` nach (z. B.
        die Live View passt beim ersten Laden ohne gespeicherten Zoom die
        Ansicht ein) — das gehoert noch zum Laden und darf die Show nicht
        „geaendert" machen."""
        try:
            from src.core.show.show_file import merke_show_stand
            views: dict = {}
            self._views_in_state(nur_vergleich=views)
            merke_show_stand(self._state, views)
        except Exception as e:
            print(f"[main_window] show stand merken error: {e}")
        self._titel_markierung_pruefen()      # UI-145: Stern weg
        if nachlaufend:
            QTimer.singleShot(0, self._show_stand_merken)

    def _do_save(self, path: str) -> bool:
        from src.core.show.show_file import save_show
        try:
            # VIZ-11 (Schritt 5, Orchestrator-Entscheidung 2): vor dem
            # destruktiven Overwrite ein Backup der Alt-Datei ziehen, aber
            # NUR wenn sie noch VOR dem SceneGraph-Format geladen wurde
            # (Version < 1.2) -- idempotent (ueberschreibt ein bestehendes
            # .pre-viz11.bak nicht nochmal).
            try:
                self._backup_pre_viz11_show(path)
            except Exception as e:
                print(f"[main_window] pre-viz11 backup error: {e}")
            # ★★ QA-50: Jeder dieser Sammelschritte konnte still scheitern —
            # gespeichert wurde dann der ALTE Stand des betroffenen Teils, und
            # die Statuszeile meldete trotzdem „Gespeichert". Der Nutzer haelt
            # seine Arbeit fuer gesichert, und beim naechsten Speichern ist sie
            # endgueltig weg. Die Fehler landeten in einem `print`, also in
            # einem Terminal, das im Betrieb niemand offen hat.
            #
            # Gespeichert wird trotzdem: nicht zu speichern hiesse, auch die
            # Teile zu verlieren, die in Ordnung sind. Nur die MELDUNG sagt
            # jetzt die Wahrheit.
            verloren: list[str] = self._views_in_state()
            # T1.6 Layout-Persistenz: Layout dazupacken
            layout = None
            try:
                from src.core.layout_state import collect_layout
                layout = collect_layout(self)
            except Exception as e:
                print(f"[main_window] collect_layout error: {e}")
                verloren.append(f"Fensterlayout ({e})")
            # STAB-32: den Stand, der gleich ueberschrieben wird, als Version
            # aufheben (kehrt sofort zurueck, Fehler nur im Log).
            self._sicherung_vor_ueberschreiben(path)
            save_show(path, layout=layout)
            # STAB-24 (c): was save_show selbst nicht einsammeln konnte (z. B. eine
            # unlesbare Fixture-Gruppe) gehoert in DIESELBE Lueckenliste.
            try:
                from src.core.show.show_file import letzte_speicherprobleme
                verloren.extend(letzte_speicherprobleme())
            except Exception:
                pass
            self.setWindowTitle(f"LightOS  -  {path}")
            _add_recent_file(path)
            self._rebuild_recent_menu()
            if verloren:
                self.statusBar().showMessage(
                    f"Gespeichert MIT LUECKEN: {path}", 8000)
                QMessageBox.warning(
                    self, "Unvollstaendig gespeichert",
                    "Die Show wurde geschrieben, aber diese Teile konnten nicht "
                    "eingesammelt werden — sie stehen in der Datei im Stand von "
                    "vorher oder FEHLEN dort ganz (steht dann dabei):\n\n  • "
                    + "\n  • ".join(verloren) +
                    "\n\nAenderungen daran sind NICHT in der Datei. Vor dem "
                    "naechsten Speichern pruefen — sonst wird der alte Stand "
                    "endgueltig festgeschrieben.")
            else:
                self.statusBar().showMessage(f"Gespeichert: {path}", 3000)
        except Exception as e:
            QMessageBox.warning(self, "Speicherfehler", str(e))
            return False
        # UI-69: die Datei entspricht jetzt dem Stand — auch „mit Luecken":
        # die fehlenden Teile kann ein erneutes Speichern nicht retten, eine
        # Speichern-Frage beim Beenden waere dafuer der falsche Hinweis.
        self._aus_auto_save = False
        self._sicherung_herkunft = None
        try:
            from src.core.show.show_file import merke_show_stand
            merke_show_stand(self._state)
        except Exception as e:
            print(f"[main_window] show stand merken error: {e}")
        return True

    @staticmethod
    def _backup_pre_viz11_show(path: str) -> None:
        """VIZ-11 (Schritt 5, Orchestrator-Entscheidung 2): legt ``<name>.pre-
        viz11.bak`` neben ``path`` an, falls die dort AKTUELL liegende Datei
        (vor dem gleich folgenden Overwrite) noch kein SceneGraph-Format
        hatte (Version < 1.2). Idempotent: ueberschreibt ein bereits
        bestehendes Backup nicht. Kein Backup fuer neue Dateien (Pfad
        existiert noch nicht -- "Speichern unter") oder unlesbare Versionen."""
        if not path or not os.path.exists(path):
            return
        bak_path = path + ".pre-viz11.bak"
        if os.path.exists(bak_path):
            return
        from src.core.show.show_file import read_show_version
        version = read_show_version(path)
        if version is None:
            return
        try:
            parts = tuple(int(p) for p in version.split("."))
        except (ValueError, AttributeError):
            return
        if parts >= (1, 2):
            return
        import shutil
        shutil.copy2(path, bak_path)

    # ── Web / OSC ─────────────────────────────────────────────────────────────

    def _open_web_remote_dialog(self, verbinden: bool = False):
        """CDX-24 / WEB-12: Verbindungs-Dialog des Web-Remotes
        (``src/ui/widgets/web_remote_dialog.py``). ``verbinden``: gleich
        „📱 Handy verbinden“ ausfuehren (Knopf in der Seitenleiste der
        virtuellen Konsole) — alles Noetige in einem Schritt einschalten."""
        from src.ui.widgets.web_remote_dialog import WebRemoteDialog
        dlg = WebRemoteDialog(self, steuerung=_WebSteuerung(self))
        if verbinden:
            dlg.handy_verbinden()
        dialog_hilfe.ausfuehren(dlg)

    def _toggle_web_server(self, checked: bool):
        if checked:
            try:
                from src.web.app import start_server
                port = start_server(5000) or 5000
                self._lbl_web.setText(f"Web: :{port} OK")
                self._lbl_web.setStyleSheet("color: #9DFF52;")
            except Exception as e:
                self._act_web.setChecked(False)
                QMessageBox.warning(self, "Web-Interface Fehler", str(e))
                return
            # CDX-24: derselbe Dialog wie unter „Ausgabe → Web-Remote", statt einer
            # reinen Info-Box — hier braucht man den Direkt-Link zum Kopieren, und
            # die Sicherheits-Bedienelemente sollen genau dort sein, wo die
            # Anleitung sie verspricht.
            #
            # BEWUSST AUSSERHALB des try oben: ein Fehler IM DIALOG darf nicht den
            # Menue-Haken zuruecksetzen, waehrend der Server laeuft — sonst zeigt
            # das Menue „aus", Port 5000 ist aber offen, und ein spaeteres
            # Umschalten von „LAN-/Handy-Remote" wuerde das Flag nur persistieren
            # statt neu zu starten. Genau die NET-09-Falle durch die Hintertuer.
            self._open_web_remote_dialog()
        else:
            try:
                from src.web.app import stop_server
                stop_server()
            except Exception:
                pass
            self._lbl_web.setText("Web: aus")
            self._lbl_web.setStyleSheet("")

    def _open_osc_einstellungen(self):
        """OSC-06: Dialog „OSC-Zuordnungen & Rückmeldung“."""
        from src.ui.widgets.osc_einstellungen_dialog import OscEinstellungenDialog
        dialog_hilfe.ausfuehren(OscEinstellungenDialog(self))

    def _toggle_osc_server(self, checked: bool):
        if checked:
            try:
                from src.core.osc.osc_server import get_osc_server
                srv = get_osc_server()
                # NET-01: nur bei aktivem Toggle 'OSC ueber Netzwerk' ans ganze LAN
                # binden; sonst Loopback (Default), damit der ungeschuetzte UDP-
                # Steuer-Eingang nicht offen im Netz haengt.
                try:
                    from src.web import remote_settings
                    if remote_settings.is_osc_network_enabled():
                        srv.set_bind_ip("0.0.0.0")
                    else:
                        srv.set_bind_ip("127.0.0.1")
                except Exception as e:
                    print(f"[main_window] osc bind flag error: {e}")
                srv.start()
                bind = "0.0.0.0" if getattr(srv, "_ip", "127.0.0.1") == "0.0.0.0" else "127.0.0.1"
                self.statusBar().showMessage(f"OSC-Server: UDP {bind}:7770", 4000)
            except Exception as e:
                self._act_osc.setChecked(False)
                QMessageBox.warning(self, "OSC-Server Fehler", str(e))
        else:
            try:
                from src.core.osc.osc_server import get_osc_server
                get_osc_server().stop()
            except Exception:
                pass

    def _sync_os2l_action(self):
        """Menue-Haken = ``os2l.is_running()`` — seit BPM-18 schaltet der Haken selbst
        die Quelle, Tab und Menue zeigen also dasselbe."""
        try:
            from src.core.audio.os2l import get_os2l_server
            self._act_os2l.setChecked(bool(get_os2l_server().is_running()))
        except Exception:
            pass

    def _toggle_os2l_server(self, checked: bool):
        """BPM-18: der Menuepunkt stellt die BPM-QUELLE um (an = OS2L, aus = zurueck
        zur Quelle davor) — ueber den SourceController, damit Liste in „Erkennung",
        Server und Capture nicht mehr auseinanderlaufen. Vorher startete/stoppte er
        den Server direkt."""
        try:
            from src.ui.bpm_source_controller import get_source_controller
            ok, grund = get_source_controller().toggle_os2l(bool(checked))
        except Exception as e:
            ok, grund = False, str(e)
        if checked and ok:
            self.statusBar().showMessage("OS2L-Server: TCP :1234 — BPM-Quelle ist jetzt OS2L", 4000)
        elif not ok:
            QMessageBox.warning(self, "OS2L-Server Fehler", grund or "unbekannter Fehler")
        self._sync_os2l_action()

    # ── QXF Import ────────────────────────────────────────────────────────────

    def _open_qxf_import(self):
        from src.ui.widgets.qxf_import_dialog import QxfImportDialog
        dialog_hilfe.ausfuehren(QxfImportDialog(self))

    def _open_bibliothek_download(self, erststart: bool = False):
        from src.ui.widgets.bibliothek_download_dialog import BibliothekDownloadDialog
        dialog_hilfe.ausfuehren(BibliothekDownloadDialog(self, erststart=erststart))

    def _bibliothek_hinweis_zeigen(self):
        """FM-72: die Erststart-Frage als Knopf in der Statuszeile statt als
        modaler Dialog (Start mit ``--show``). Ein Klick oeffnet denselben
        Dialog wie beim ersten Start; danach verschwindet der Knopf."""
        if getattr(self, "_btn_bibliothek_hinweis", None) is not None:
            return
        btn = QPushButton("Geräte-Bibliothek laden…")
        btn.setFlat(True)
        btn.setToolTip("Eine freie Geräte-Bibliothek (QLC+ oder Open Fixture "
                       "Library) herunterladen — dieselbe Frage wie beim ersten Start.")

        def _klick():
            self.statusBar().removeWidget(btn)
            btn.deleteLater()
            self._btn_bibliothek_hinweis = None
            self._open_bibliothek_download(erststart=True)

        btn.clicked.connect(_klick)
        self.statusBar().addPermanentWidget(btn)
        self._btn_bibliothek_hinweis = btn

    def _open_fixture_editor(self):
        try:
            from src.ui.widgets.fixture_editor import FixtureEditorDialog
            dialog_hilfe.ausfuehren(FixtureEditorDialog(self))
        except Exception as e:
            QMessageBox.warning(self, "Fixture-Editor", str(e))

    def _open_matrix_assistent(self):
        try:
            # OUT-85 (5e): mit AppState (Patch-Angebot, Haken aus — der
            # Menuepunkt legt zuerst nur ein Profil an) und Rueckmeldung.
            from src.ui.widgets.led_matrix_assistent import assistent_oeffnen
            assistent_oeffnen(self, state=self._state, patchen_vorgabe=False)
        except Exception as e:
            QMessageBox.warning(self, "LED-Matrix-Assistent", str(e))

    def _open_profil_auswahl(self):
        try:
            from src.ui.widgets.profil_auswahl_dialog import ProfilAuswahlDialog
            dialog_hilfe.ausfuehren(ProfilAuswahlDialog(self))
        except Exception as e:
            QMessageBox.warning(self, "Fixture-Profil bearbeiten", str(e))

    # ── Command-Line (T1.1) ──────────────────────────────────────────────────

    def _focus_command_line(self):
        cl = getattr(self, "_command_line", None)
        if cl is not None:
            try:
                cl.focus_input()
            except Exception as e:
                print(f"[main_window] focus_command_line error: {e}")

    # ── About ─────────────────────────────────────────────────────────────────

    def _about_text(self) -> str:
        """UI-85: echte Version, Build-Art, Datenordner und Doku-Link."""
        from src.ui import hilfe
        return hilfe.ueber_text()

    def _about(self):
        QMessageBox.about(self, "Über LightOS", self._about_text())

    def _tastenkuerzel_dialog(self):
        """UI-85: Dialog mit allen Kuerzeln — gesammelt aus den vorhandenen
        QAction/QShortcut-Objekten dieses Fensters und der uebrigen offenen
        Fenster (z. B. 3D-Visualizer), nicht von Hand gepflegt."""
        from PySide6.QtWidgets import QApplication
        from src.ui import hilfe
        wurzeln = [self] + [w for w in QApplication.topLevelWidgets()
                            if w is not self and w.isVisible()
                            and not isinstance(w, hilfe.TastenkuerzelDialog)]
        # Kuerzel aus einer Ansicht tragen den Namen ihrer Sektion als Bereich.
        bereiche = {self._stack.widget(i): f"Sektion {btn._full_text}"
                    for i, btn in enumerate(self._section_btns)
                    if self._stack.widget(i) is not None}
        bereiche[self] = hilfe.ALLGEMEIN   # Fenstertitel waere der Show-Name
        return hilfe.TastenkuerzelDialog(
            hilfe.sammle_tastenkuerzel(wurzeln, bereiche), self)

    def _tastenkuerzel_zeigen(self):
        dialog_hilfe.ausfuehren(self._tastenkuerzel_dialog())

    def _diagnosepaket_speichern(self, ziel: str | None = None):
        """STAB-30: Hilfe → „Diagnosepaket speichern…“. Erklaert vorher, was im
        Paket steckt (und was NICHT), fragt nach dem Ziel und schreibt das zip.
        ``ziel`` vorgegeben = ohne Dialoge (Tests). Gibt den Pfad oder None."""
        from src.core import diagnose_log as dl
        from src.ui import hilfe
        from PySide6.QtWidgets import QFileDialog
        # STAB-34: die echte Plattform, nicht die Variable — sonst blieb in der
        # sichtbaren App nach dem Laden einer Show „Gespeichert unter …“ aus.
        from src.core.qt_plattform import ohne_bildschirm
        headless = ohne_bildschirm()
        if ziel is None:
            antwort = QMessageBox.information(
                self, "Diagnosepaket speichern",
                "Das Diagnosepaket hilft bei der Fehlersuche aus der Ferne. "
                "Es enthält:\n\n" + dl.PAKET_INHALT +
                "\n\nDie Datei anschließend per E-Mail oder Messenger an die "
                "LightOS-Hilfe schicken.",
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Ok)
            if antwort != QMessageBox.StandardButton.Ok:
                return None
            ziel, _ = QFileDialog.getSaveFileName(
                self, "Diagnosepaket speichern", dl.standard_ziel(),
                "Zip-Archiv (*.zip)")
            if not ziel:
                return None
            if not ziel.lower().endswith(".zip"):
                ziel += ".zip"
        try:
            dl.melde_laufzeit_umgebung()
            # QA-92: dieselbe Quelle wie „Über LightOS“ — nicht die Qt-Version der
            # Anwendung, die unter Windows ungesetzt die der EXE ist.
            pfad = dl.erstelle_diagnosepaket(ziel, hilfe.app_version())
        except Exception as e:
            print(f"[MainWindow] ERROR: Diagnosepaket nicht geschrieben: {e}")
            if not headless:
                QMessageBox.warning(self, "Diagnosepaket",
                                    f"Das Diagnosepaket konnte nicht geschrieben "
                                    f"werden:\n\n{e}")
            return None
        print(f"[MainWindow] Diagnosepaket geschrieben: {pfad}")
        if not headless:
            QMessageBox.information(self, "Diagnosepaket",
                                    f"Gespeichert unter:\n\n{pfad}")
        return pfad

    # ── State-Events ─────────────────────────────────────────────────────────

    def _run_in_ui(self, fn):
        """Slot im UI-Thread: fuehrt die vom AppState-Marshaller uebergebene
        Zustellung aus. Wird via _emit_marshal_sig (Qt-Queued) aus Worker-Threads
        aufgerufen, sodass Widget-Code garantiert im UI-Thread laeuft."""
        try:
            fn()
        except Exception as exc:
            print(f"[MainWindow] marshalled emit error: {exc}")

    def _on_state_event(self, event: str, _data):
        if event == "patch_changed":
            count = len(self._state.get_patched_fixtures())
            self._lbl_fixtures.setText(f"{count} Gerät(e)")
        elif event == "programmer_changed":
            self._refresh_foreign_badges()
        elif event == "hinweis" and _data:
            # FM-38: z. B. ein Rueckgaengig, das eine Gruppe nicht zurueckholen
            # konnte — nicht still verschlucken.
            try:
                self.statusBar().showMessage(str(_data), 10000)
            except Exception:
                pass

    # ── ISO-01/02: aktive Fremdwerte anzeigen + zentral leeren ─────────────────

    # ── LAS-31: fester Laser-NOT-AUS in der Kopfleiste ─────────────────────────

    _NOTAUS_KUERZEL = "Ctrl+Shift+L"
    _NOTAUS_TEXT = "LASER NOT-AUS"
    _NOTAUS_TEXT_AKTIV = "LASER NOT-AUS AKTIV"
    _NOTAUS_STIL_BEREIT = (
        "QPushButton{background:#5a0f0f; color:#ffffff; font-weight:bold;"
        " font-size:11px; padding:2px 8px; border:2px solid #ff3030;"
        " border-radius:3px;}"
        "QPushButton:hover{background:#8a1515;}"
        "QPushButton:pressed{background:#ff0000;}")
    _NOTAUS_STIL_AKTIV = (
        "QPushButton{background:#ff0000; color:#ffffff; font-weight:bold;"
        " font-size:11px; padding:2px 8px; border:2px solid #ffffff;"
        " border-radius:3px;}",
        "QPushButton{background:#ffffff; color:#cc0000; font-weight:bold;"
        " font-size:11px; padding:2px 8px; border:2px solid #ff0000;"
        " border-radius:3px;}")
    # Nach dem Ausloesen wird ein weiterer Klick so lange nicht als Wunsch zum
    # Loesen gewertet — ein Doppelklick im Schreck oeffnet keine Rueckfrage.
    _NOTAUS_SPERRE_S = 1.0

    def _build_laser_notaus(self):
        """Knopf oben rechts, Takt fuer Anzeige/Blinken, Tastenkuerzel.

        Platz: die rechte Ecke der Menueleiste, direkt ueber BLACKOUT. In der
        Sektionsleiste selbst ist kein Platz — sie ist bei 1440 px exakt voll
        (UI-25: Sektions-Tabs zeigen dort gerade noch den vollen Titel), ein
        weiterer Knopf kuerzte die Navigation. Im Kiosk-Modus sind Menue- und
        Sektionsleiste ausgeblendet; dort bekommt der Knopf einen eigenen
        schmalen Streifen ueber dem Inhalt.

        Der Knopf fuehrt KEINEN eigenen Zustand: aktiv ist, was
        ``AppState.laser_estop_active`` sagt. Er ist bewusst nie ausgegraut —
        auch ein nicht als Laser erkanntes Geraet muss abschaltbar bleiben."""
        btn = QPushButton(self._NOTAUS_TEXT)
        btn.setObjectName("laserNotausBtn")
        btn.setMinimumHeight(38 if getattr(self, "_touch_mode", False) else 22)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # nie per Leertaste/Enter
        btn.setAutoRepeat(False)
        # Breite fest auf den laengeren Aktiv-Text: die Menueleiste ordnet ihre
        # Ecke bei einem Textwechsel nicht neu an („…NOT-AUS AK“ abgeschnitten),
        # und der Knopf springt beim Ausloesen nicht.
        btn.setStyleSheet(self._NOTAUS_STIL_AKTIV[0])
        btn.setText(self._NOTAUS_TEXT_AKTIV)
        btn.ensurePolished()
        btn.setMinimumWidth(btn.sizeHint().width() + 6)
        btn.setText(self._NOTAUS_TEXT)
        btn.clicked.connect(self._on_notaus_clicked)
        self._btn_laser_notaus = btn
        self._notaus_sperre_bis = 0.0
        self._notaus_blink = 0
        self._notaus_tip = None
        if getattr(self, "_kiosk_mode", False):
            self._notaus_in_kioskleiste()
        else:
            # In einem Rahmen: die Menueleiste teilt der Ecke die Breite nach
            # sizeHint() zu — der des Knopfs folgt dem (kuerzeren) Ruhetext, der
            # des Rahmen-Layouts beachtet die Mindestbreite.
            ecke = QWidget(self.menuBar())
            ecke.setObjectName("notausEcke")
            self._notaus_ecke = ecke        # Referenz halten (sonst raeumt PySide ab)
            lay = QHBoxLayout(ecke)
            lay.setContentsMargins(0, 0, 0, 0)
            self._sperrzonen_kopfzeile_bauen(lay)     # LAS-32, links vom Knopf
            lay.addWidget(btn)
            self.menuBar().setCornerWidget(ecke, Qt.Corner.TopRightCorner)
            ecke.show()

        sc = QShortcut(QKeySequence(self._NOTAUS_KUERZEL), self)
        sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
        sc.setAutoRepeat(False)
        sc.activated.connect(self._laser_notaus_ausloesen)
        self._sc_laser_notaus = sc

        # Der Zustand wird im Takt nachgelesen (der Knopf fuehrt keinen eigenen);
        # derselbe Takt blinkt.
        self._notaus_timer = QTimer(self)
        self._notaus_timer.setInterval(450)
        self._notaus_timer.timeout.connect(self._notaus_tick)
        self._notaus_timer.start()
        self._sync_notaus_button()
        self._sync_sperrzonen_kopfzeile()

    def _notaus_in_kioskleiste(self):
        """Kiosk: eigener schmaler Streifen ueber dem Inhalt, Knopf rechts
        (die Sektionsleiste mit BLACKOUT ist dort ausgeblendet).

        LAS-31: BLACKOUT steht im Kiosk mit im Streifen, direkt links neben
        LASER NOT-AUS — gleiche Bedienung wie der Knopf der Sektionsleiste
        (Klick schaltet um, ``_toggle_blackout``), gleiche Anzeige
        (``_sync_blackout_button``). Der Streifen liegt im Layout ueber dem
        Ansichtsstapel; das Ausgabe-Banner (VCB-47) ueberlagert nur den
        Stapel — beide verdecken sich nicht."""
        btn = getattr(self, "_btn_laser_notaus", None)
        if btn is None:
            return
        try:
            leiste = QWidget()
            leiste.setObjectName("notausLeiste")
            lay = QHBoxLayout(leiste)
            lay.setContentsMargins(4, 2, 4, 2)
            lay.addStretch(1)
            self._sperrzonen_kopfzeile_bauen(lay)     # LAS-32, auch im Kiosk
            bo = QPushButton("BLACKOUT")
            bo.setObjectName("blackoutBtn")
            bo.setCheckable(True)
            bo.setMinimumHeight(btn.minimumHeight())
            bo.setMinimumWidth(88)
            bo.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # wie der NOT-AUS daneben
            bo.setToolTip(
                "Schaltet die gesamte Lichtausgabe dunkel. Ein weiterer Klick "
                "schaltet sie wieder ein. Der Knopf zeigt immer den echten "
                "Zustand, auch wenn eine VC-Taste, die Kommandozeile oder "
                "die Fernbedienung den "
                "Blackout geschaltet hat.")
            bo.clicked.connect(self._toggle_blackout)
            self._btn_blackout_kiosk = bo
            self._kiosk_gm_und_stop_bauen(lay, btn.minimumHeight())
            lay.addWidget(bo)
            # UI-120 (Touch-Audit A-17): >= 8 px Luft zwischen BLACKOUT und
            # LASER NOT-AUS (vorher 6 px Layout-Abstand)
            lay.addSpacing(4)
            lay.addWidget(btn)
            root = self.centralWidget().layout()
            root.insertWidget(max(0, root.indexOf(self._section_bar)), leiste)
            self._notaus_leiste = leiste
        except Exception as e:
            print(f"[main_window] NOT-AUS-Leiste (Kiosk) fehlgeschlagen: {e}")
        try:
            self._sync_blackout_button(bool(self._state.output_manager.blackout))
        except Exception:
            pass

    def _kiosk_gm_und_stop_bauen(self, lay, hoehe: int) -> None:
        """UI-95: Grand Master und STOP ALL im Kiosk-Streifen, links vor
        BLACKOUT (Reihenfolge: GM-Regler, STOP ALL, BLACKOUT, LASER NOT-AUS).

        Gleiche Bedienung wie die Gegenstuecke der Sektionsleiste: STOP ALL
        ruft ``_stop_all`` (kein eigener Zustand), der Regler schreibt ueber
        ``output_manager.set_grand_master`` und folgt fremden Aenderungen
        (VC-Fader, MIDI, Web) ueber dasselbe Abo wie der Regler der
        Sektionsleiste (``_sync_header_gm``). Keiner von beiden nimmt
        Tastaturfokus — die Leertaste (GO) erreicht sie nie —, und das Mausrad
        verstellt den Regler nicht (``_GmReglerOhneRad``)."""
        gm_gruppe = QWidget()
        gm_gruppe.setObjectName("kioskGmGruppe")
        gl = QHBoxLayout(gm_gruppe)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(4)
        lbl = QLabel("GM")
        lbl.setStyleSheet("color: #cccccc; padding: 0 4px; font-weight: bold;")
        gl.addWidget(lbl)
        regler = _GmReglerOhneRad(Qt.Orientation.Horizontal)
        regler.setObjectName("kioskGmRegler")
        regler.setRange(0, 100)
        regler.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        regler.setFixedWidth(140)
        regler.setMinimumHeight(hoehe)
        regler.setToolTip(
            "Grand Master (0–100 %) — derselbe Wert wie der Regler der "
            "Sektionsleiste und der Grand-Master-Fader der Virtual Console.\n"
            "Das Mausrad verstellt ihn hier nicht; zum Ändern ziehen oder "
            "klicken.\n"
            "Sicher aus ist ein Laser nur mit dem Laser-NOT-AUS.")
        try:
            start = int(round(float(self._state.output_manager.grand_master) * 100))
        except Exception:
            start = 100
        regler.setValue(max(0, min(100, start)))
        regler.valueChanged.connect(self._on_kiosk_gm_changed)
        gl.addWidget(regler)
        wert = QLabel(f"{regler.value()}%")
        wert.setObjectName("kioskGmWert")
        wert.setStyleSheet("color: #aaaaaa; padding: 0 4px;")
        wert.setMinimumWidth(wert.fontMetrics().horizontalAdvance("100%") + 8)
        gl.addWidget(wert)
        gm_gruppe.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        gm_gruppe.setMinimumWidth(gm_gruppe.sizeHint().width())
        self._slider_gm_kiosk = regler
        self._lbl_gm_val_kiosk = wert
        lay.addWidget(gm_gruppe)

        stop = QPushButton("STOP ALL")
        stop.setObjectName("blackoutBtn")          # Stil wie in der Sektionsleiste
        stop.setMinimumHeight(hoehe)
        stop.setMinimumWidth(78)
        stop.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # nie per Leertaste/Enter
        stop.setAutoRepeat(False)
        stop.setToolTip(
            "Stoppt alle laufenden Cuelisten, Chaser, Szenen und Effekte auf "
            "allen Seiten — wie STOP ALL in der Sektionsleiste. Grand Master "
            "und Blackout bleiben, wie sie sind.")
        stop.clicked.connect(self._stop_all)
        self._btn_stop_all_kiosk = stop
        lay.addWidget(stop)

    def _laser_notaus_ausloesen(self):
        """Ausloesen — ein Schritt, keine Rueckfrage (Klick und Tastenkuerzel)."""
        try:
            self._state.laser_notaus_ausloesen()
        except Exception as e:
            print(f"[main_window] Laser-NOT-AUS Fehler: {e}")
            try:
                self._state.set_laser_estop(True)
            except Exception as e2:
                print(f"[main_window] Laser-NOT-AUS: Latch nicht gesetzt: {e2}")
        self._sync_notaus_button()

    def _on_notaus_clicked(self):
        """Jeder Klick schaltet ZUERST ab — auch bei stehendem Latch (ein
        Netzwerk-Laser kann inzwischen wieder scharf sein). Stand der Latch
        schon vor dem Klick, folgt danach die Rueckfrage zum Loesen."""
        war_aktiv = bool(getattr(self._state, "laser_estop_active", False))
        self._laser_notaus_ausloesen()
        jetzt = time.monotonic()
        if not war_aktiv:
            self._notaus_sperre_bis = jetzt + self._NOTAUS_SPERRE_S
            return
        if jetzt < self._notaus_sperre_bis:
            return
        # LAS-36: der EINE Loese-Weg — Rueckfrage und Loesen liegen gemeinsam in
        # src/ui/laser_notaus.py (ein spaeterer zweiter Knopf nimmt dieselbe).
        from src.ui.laser_notaus import loesen_mit_rueckfrage
        geloest = loesen_mit_rueckfrage(self, self._state)
        self._sync_notaus_button()
        if geloest:
            try:
                self.statusBar().showMessage("Laser-NOT-AUS gelöst", 5000)
            except Exception:
                pass

    def _notaus_tick(self):
        self._notaus_blink ^= 1
        self._sync_notaus_button()
        self._sync_sperrzonen_kopfzeile()

    # ── LAS-32: gelbe Zeile „Laser gepatcht — keine Sperrzonen angelegt" ──────

    def _sperrzonen_kopfzeile_bauen(self, layout) -> None:
        """Kleine gelbe Zeile links neben dem Laser-NOT-AUS (nicht modal, kein
        Knopf). Reine Anzeige: sie liest nur ``state.sperrzonen`` und den Patch.
        Ein Fehler hier darf den NOT-AUS-Knopf daneben nie mitreissen."""
        self._sperrzonen_kopfzeile = None
        try:
            from src.ui.visualizer.sperrzonen_ui import SperrzonenKopfzeile
            zeile = SperrzonenKopfzeile(lambda: self._state, layout.parentWidget())
            layout.addWidget(zeile)
            self._sperrzonen_kopfzeile = zeile
        except Exception as e:
            print(f"[main_window] Sperrzonen-Kopfzeile: {e}")

    def _sync_sperrzonen_kopfzeile(self) -> None:
        zeile = getattr(self, "_sperrzonen_kopfzeile", None)
        if zeile is None:
            return
        try:
            vorher = zeile.isHidden()
            zeile.aktualisieren()
            if vorher != zeile.isHidden():
                # Die Menueleiste teilt ihrer Ecke die Breite nur beim Setzen zu.
                ecke = getattr(self, "_notaus_ecke", None)
                if ecke is not None:
                    ecke.adjustSize()
                    self.menuBar().setCornerWidget(ecke, Qt.Corner.TopRightCorner)
                    ecke.show()
        except RuntimeError:
            pass        # Fenster schon abgebaut
        except Exception as e:
            print(f"[main_window] Sperrzonen-Kopfzeile: {e}")

    def _sperrzonen_wechsel_melden(self) -> None:
        """Von einer Show MIT Sperrzonen auf eine OHNE gewechselt, Laser
        gepatcht: einmal melden (Statuszeile, gelb, nicht modal). Das Flag
        setzt der Lader; es wird hier verbraucht."""
        try:
            if not getattr(self._state, "sperrzonen_wechsel_hinweis", False):
                return
            self._state.sperrzonen_wechsel_hinweis = False
            from src.core.laser.sperrzonen import MELDUNG_SHOW_OHNE_ZONEN
            sb = self.statusBar()
            if not getattr(self, "_sperrzonen_meldung_verdrahtet", False):
                sb.messageChanged.connect(self._sperrzonen_meldung_gewechselt)
                self._sperrzonen_meldung_verdrahtet = True
            sb.showMessage(MELDUNG_SHOW_OHNE_ZONEN, 15000)
            sb.setStyleSheet(
                "QStatusBar{background:#5a4a00; color:#ffcc00; font-weight:bold;}")
            self._sperrzonen_meldung_gelb = True
        except Exception as e:
            print(f"[main_window] Sperrzonen-Wechselmeldung: {e}")

    def _sperrzonen_meldung_gewechselt(self, text) -> None:
        """Das Gelb gehoert zu genau dieser einen Meldung: sobald sie ablaeuft
        oder eine ANDERE Meldung sie ersetzt, geht die Farbe weg. Ein fester
        Zeitgeber reichte nicht — stand nach 15 s gerade eine andere Meldung
        da, blieb die Statuszeile dauerhaft gelb, und jede spaetere Meldung sah
        wie eine Warnung aus. Der rote NOT-AUS-Alarm setzt seine Farbe NACH
        seiner Meldung und wird davon nicht beruehrt."""
        try:
            if not getattr(self, "_sperrzonen_meldung_gelb", False):
                return
            from src.core.laser.sperrzonen import MELDUNG_SHOW_OHNE_ZONEN
            if text == MELDUNG_SHOW_OHNE_ZONEN:
                return
            self._sperrzonen_meldung_gelb = False
            self._reset_statusbar_style()
        except Exception:
            pass

    def _sync_notaus_button(self):
        """Anzeige aus der einen Quelle der Wahrheit ableiten."""
        btn = getattr(self, "_btn_laser_notaus", None)
        if btn is None:
            return
        try:
            aktiv = bool(getattr(self._state, "laser_estop_active", False))
            try:
                n = int(self._state.laser_anzahl())
            except Exception:
                n = 0
            if aktiv:
                text = self._NOTAUS_TEXT_AKTIV
                stil = self._NOTAUS_STIL_AKTIV[self._notaus_blink & 1]
                tip = ("LASER NOT-AUS AKTIV — Werte werden gemerkt, der Laser "
                       "bleibt dunkel.\n"
                       "Lösen geht nur hier: klicken und die Rückfrage "
                       "bestätigen.\n")
            else:
                text = self._NOTAUS_TEXT
                stil = self._NOTAUS_STIL_BEREIT
                tip = ("Laser-NOT-AUS: alle Laser sofort dunkel — ein Klick, "
                       "keine Rückfrage (Strg+Umschalt+L).\n")
            tip += f"Erkannte Laser: {n}"
            if n == 0:
                # LAS-37: ehrlich bleiben — ohne erkannten Laser ist die
                # NOT-AUS-Maske leer, ueber DMX geht dann nichts dunkel.
                tip += (" — über DMX schaltet der Knopf dann nichts dunkel: er "
                        "deckt nur Geräte, die LightOS als Laser erkennt.")
            # LAS-39: fehlt die Profil-Auskunft (Geraete-Datenbank nicht
            # erreichbar), gelten die betroffenen Geraete vorerst als Laser —
            # das muss der Betreiber am Knopf sehen.
            try:
                unvollstaendig = str(self._state.laser_erkennung_hinweis() or "")
            except Exception:
                unvollstaendig = ""
            if unvollstaendig:
                tip += "\n" + unvollstaendig
            if btn.text() != text:
                btn.setText(text)
            if btn.styleSheet() != stil:
                btn.setStyleSheet(stil)
            if tip != self._notaus_tip:
                self._notaus_tip = tip
                btn.setToolTip(tip)
        except RuntimeError:
            pass        # Fenster schon abgebaut

    def _laser_estop_melden(self, *_):
        """SyncEvent-Abonnent: laeuft im ausloesenden Thread, fasst nichts an."""
        self._laser_estop_sig.emit()

    def _on_laser_estop_ui(self):
        # LAS-36: das Ereignis kommt auch beim Loesen — der rote Alarm
        # „ausgelöst“ gehoert nur zum stehenden Latch.
        if getattr(self._state, "laser_estop_active", False):
            self._on_laser_estop()
        else:
            self._kiosk_notaus_meldung_weg()      # LAS-41: geloest → weg
        self._sync_notaus_button()

    def _on_laser_estop(self, *_):
        """UXT-09: unmissverständliche, nicht-blockierende NOT-AUS-Bestätigung.
        Bewusst KEIN modaler Dialog (den müsste man im Ernstfall erst wegklicken)
        — stattdessen ein prominent rot eingefärbter Statuszeilen-Alarm, der sich
        nach ein paar Sekunden von selbst zurücksetzt."""
        try:
            sb = self.statusBar()
            text = ("⏹  LASER NOT-AUS ausgelöst — alle Laser dunkel (DMX-Laser "
                    "verriegelt, Netzwerk-Ausgabe unscharf)")
            # LAS-39: die Bestaetigung ersetzt die Statuszeile — fehlt die
            # Profil-Auskunft noch, gehoert der Hinweis HIER hinein, sonst
            # ueberschriebe ihn die Bestaetigung sofort.
            try:
                unvollstaendig = str(self._state.laser_erkennung_hinweis() or "")
            except Exception:
                unvollstaendig = ""
            if unvollstaendig:
                text += " · " + unvollstaendig
            sb.showMessage(text, self._NOTAUS_BESTAETIGUNG_MS)
            sb.setStyleSheet(
                "QStatusBar{background:#b31414; color:#ffffff; font-weight:bold;}")
            QTimer.singleShot(self._NOTAUS_BESTAETIGUNG_MS,
                              lambda: self._reset_statusbar_style())
            if getattr(self, "_kiosk_mode", False):
                self._kiosk_notaus_meldung_zeigen(text)
        except Exception:
            pass

    # LAS-41: Anzeigedauer der Bestaetigung — Statusleiste und Kiosk gleich.
    _NOTAUS_BESTAETIGUNG_MS = 6000

    def _kiosk_notaus_meldung_zeigen(self, text: str) -> None:
        """LAS-41: Im Kiosk ist die Statusleiste ausgeblendet — dieselbe rote
        Bestaetigung erscheint dort als Balken UNTER dem Kiosk-Streifen.

        Wie das Ausgabe-Banner (VCB-47) liegt der Balken nicht im Layout,
        sondern ueberlagert den oberen Rand des Ansichtsstapels: nichts
        rutscht, und der Streifen mit GM, STOP ALL, BLACKOUT und LASER NOT-AUS
        liegt darueber und bleibt frei. Steht das Ausgabe-Banner gerade, liegt
        der Balken direkt darunter. Er nimmt keinen Fokus, schluckt Klicks
        (eine verdeckte VC-Taste loest nicht aus) und verschwindet nach
        ``_NOTAUS_BESTAETIGUNG_MS`` — oder sofort, wenn der NOT-AUS geloest
        wird."""
        lbl = getattr(self, "_kiosk_notaus_meldung", None)
        if lbl is None:
            lbl = _KioskNotausMeldung(self._stack.parentWidget())
            lbl.setObjectName("kioskNotausMeldung")
            self._stack.installEventFilter(lbl)
            lbl.lege_an = lambda: self._kiosk_notaus_meldung_lege_an()
            self._kiosk_notaus_meldung = lbl
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._kiosk_notaus_meldung_weg)
            self._kiosk_notaus_timer = t
        lbl.setText(text)
        lbl.setToolTip(text)
        lbl.show()
        self._kiosk_notaus_meldung_lege_an()
        self._kiosk_notaus_timer.start(self._NOTAUS_BESTAETIGUNG_MS)

    def _kiosk_notaus_meldung_lege_an(self) -> None:
        lbl = getattr(self, "_kiosk_notaus_meldung", None)
        if lbl is None or lbl.isHidden():
            return
        try:
            eltern = lbl.parentWidget()
            ecke = self._stack.mapTo(eltern, QPoint(0, 0))
            y = ecke.y()
            # Ausgabe-Banner bzw. sein Chip (VCB-47) bleiben lesbar.
            steuerung = getattr(self, "_ausgabe_banner", None)
            for teil in (getattr(steuerung, "widget", None),
                         getattr(steuerung, "chip", None)):
                if teil is not None and not teil.isHidden():
                    y = max(y, teil.geometry().bottom() + 1)
            breite = self._stack.width()
            hoehe = lbl.heightForWidth(breite)
            if hoehe <= 0:
                hoehe = lbl.sizeHint().height()
            lbl.setGeometry(ecke.x(), y, breite, hoehe)
            lbl.raise_()
        except RuntimeError:
            pass

    def _kiosk_notaus_meldung_weg(self) -> None:
        lbl = getattr(self, "_kiosk_notaus_meldung", None)
        if lbl is None:
            return
        try:
            t = getattr(self, "_kiosk_notaus_timer", None)
            if t is not None:
                t.stop()
            lbl.hide()
        except RuntimeError:
            pass

    def _reset_statusbar_style(self):
        try:
            self.statusBar().setStyleSheet("")
        except Exception:
            pass

    def _refresh_foreign_badges(self):
        """Aktualisiert die Anzeige aktiver Programmer-/Simple-Desk-Werte (ISO-01)."""
        if not hasattr(self, "_lbl_foreign"):
            return
        try:
            p = self._state.programmer_active()
            s = self._state.simple_desk_active()
        except Exception:
            p, s = 0, 0
        parts = []
        if p:
            parts.append(f"Programmer {p}")
        if s:
            parts.append(f"Simple Desk {s}")
        if parts:
            self._lbl_foreign.setText("● " + " · ".join(parts))
            self._lbl_foreign.show()
        else:
            self._lbl_foreign.hide()

    def _open_clear_menu(self, *_):
        """ISO-02: Menue zum Zuruecksetzen aktiver Werte. Loescht NUR aktive
        Programmer-/Simple-Desk-Werte — keine Funktionen/Effekte/Shows/Patches."""
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        p = 0
        s = 0
        try:
            p = self._state.programmer_active()
            s = self._state.simple_desk_active()
        except Exception:
            pass
        a_prog = m.addAction(f"Programmer leeren ({p})")
        a_prog.setEnabled(p > 0)
        a_prog.triggered.connect(lambda: self._do_clear("programmer"))
        a_sd = m.addAction(f"Simple Desk leeren ({s})")
        a_sd.setEnabled(s > 0)
        a_sd.triggered.connect(lambda: self._do_clear("simple_desk"))
        m.addSeparator()
        a_all = m.addAction(f"Alle Nicht-VC-Werte leeren ({p + s})")
        a_all.setEnabled((p + s) > 0)
        a_all.triggered.connect(lambda: self._do_clear("all"))
        anchor = self._btn_clear_nonvc
        m.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _do_clear(self, what: str):
        try:
            if what == "programmer":
                self._state.clear_programmer()
            elif what == "simple_desk":
                self._state.clear_simple_desk()
            else:
                self._state.clear_all_non_vc()
        except Exception as e:
            print(f"[main_window] clear '{what}' error: {e}")
        self._refresh_foreign_badges()

    def _on_refresh_all(self, _ev, _data):
        """Globaler REFRESH_ALL Handler - re-checked Hardware + Status."""
        try:
            self._check_hardware()
            count = len(self._state.get_patched_fixtures())
            self._lbl_fixtures.setText(f"{count} Gerät(e)")
        except Exception as e:
            print(f"[main_window] refresh_all error: {e}")

    def _on_show_loaded(self, _ev, data):
        """Wenn Show geladen wurde und Issues gefunden wurden, zeige Dialog."""
        try:
            issues = (data or {}).get("issues", []) if isinstance(data, dict) else []
            # Nur Dialog wenn wirklich was zu berichten ist. Ein reiner Hinweis
            # unterbricht das Laden nicht — er steht im Banner (CDX-58).
            relevant = [i for i in issues if getattr(i, "severity", "") in ('warn', 'error')
                        or getattr(i, "auto_fixed", False)]
            if relevant:
                from src.ui.widgets.validation_dialog import ValidationDialog
                dialog_hilfe.ausfuehren(ValidationDialog(issues, self))
        except Exception as e:
            print(f"[main_window] show_loaded handler error: {e}")
        # LAS-32: Kopfzeile sofort nachziehen + einmalige Wechselmeldung.
        self._sync_sperrzonen_kopfzeile()
        self._sperrzonen_wechsel_melden()
        # T1.6 Layout aus Show anwenden
        try:
            layout = getattr(self._state, "_last_loaded_layout", None)
            if layout:
                from src.core.layout_state import apply_layout
                apply_layout(self, layout)
        except Exception as e:
            print(f"[main_window] apply_layout error: {e}")
        # VC-Layout (Buttons/Fader) in den Canvas laden. WICHTIG (VCL-04): auch ein
        # LEERES Layout-Dict muss durch from_dict() (raeumt intern via _clear() den
        # alten Canvas) — sonst ueberleben die VC-Widgets der VORIGEN Show ein
        # "Neue Show" bzw. das Laden einer Show ohne VC-Widgets. Nur ein fehlendes/
        # kaputtes _vc_layout (kein dict) laesst den Canvas unangetastet.
        try:
            vc = getattr(self._state, "_vc_layout", None)
            if isinstance(vc, dict):
                self._vc_view.from_dict(vc)
        except Exception as e:
            print(f"[main_window] vc layout restore error: {e}")
        # Snapshots (pro Show) in die View laden
        try:
            sv = getattr(self, "_snapshots_view", None)
            if sv is not None:
                sv.load_data(getattr(self._state, "_snapshots_data", []) or [])
        except Exception as e:
            print(f"[main_window] snapshots restore error: {e}")
        # Kanal-Gruppen (pro Show, SDK-02) in die View laden
        try:
            cg = getattr(self, "_channel_groups_view", None)
            if cg is not None and hasattr(cg, "load_data"):
                cg.load_data(getattr(self._state, "_channel_groups_data", []) or [])
        except Exception as e:
            print(f"[main_window] channel groups restore error: {e}")

    def _open_input_profile_editor(self):
        """T1.4 Input-Profile-Editor (MIDI/OSC/Keyboard)."""
        try:
            from src.ui.widgets.input_profile_editor import InputProfileEditor
            dialog_hilfe.ausfuehren(InputProfileEditor(self))
        except Exception as e:
            QMessageBox.warning(self, "Input-Profile", str(e))

    # ── Validation / Refresh ─────────────────────────────────────────────────

    def _validate_show(self):
        """Menue 'Show pruefen & reparieren...' - laeuft Validator + zeigt Dialog."""
        try:
            from src.core.sync import validate_and_repair
            from src.ui.widgets.validation_dialog import ValidationDialog
            # VCB-44: erst NUR pruefen. Repariert wird, wenn der Bediener im
            # Dialog „Reparieren“ waehlt — vorher lief die Reparatur ungefragt,
            # noch bevor der Dialog erschien.
            issues = validate_and_repair(self._state, fix=False)
            dlg = ValidationDialog(
                issues, self,
                reparieren=lambda: validate_and_repair(self._state, fix=True))
            dialog_hilfe.ausfuehren(dlg)
            # Trigger Refresh-All danach
            try:
                self._state.sync.refresh_all()
            except Exception:
                pass
        except Exception as e:
            QMessageBox.warning(self, "Validierung", f"Fehler: {e}")

    def _refresh_all_views(self):
        """Menue 'Alle Views aktualisieren' (F5)."""
        try:
            self._state.sync.refresh_all()
        except Exception as e:
            print(f"[main_window] refresh_all_views error: {e}")
        # Legacy-Pfad fuer aeltere Subscriber
        try:
            self._state._emit("patch_changed")
        except Exception:
            pass

    # ── Auto-Save ────────────────────────────────────────────────────────────

    def _autosave_path(self) -> str:
        base = app_data_dir()
        try:
            os.makedirs(base, exist_ok=True)
        except Exception:
            pass
        return os.path.join(base, "auto_save.lshow")

    def _autosave_minutes(self) -> int:
        """F-10: konfiguriertes Auto-Save-Intervall in Minuten (1–60, Default 5).
        Persistiert in ui_prefs.json."""
        try:
            from src.ui.views.programmer_view import _load_prefs
            val = int(_load_prefs().get("autosave_minutes", 5))
        except Exception:
            val = 5
        return max(1, min(60, val))

    def _setup_autosave(self):
        try:
            mins = self._autosave_minutes()
            self._autosave_timer = QTimer(self)
            self._autosave_timer.setInterval(mins * 60 * 1000)
            self._autosave_timer.timeout.connect(self._do_autosave)
            self._autosave_timer.start()
            # P4: Dirty-Flag — Auto-Save schreibt nur noch, wenn sich seit dem
            # letzten Lauf tatsaechlich etwas geaendert hat (sonst alle 5 min
            # ein unnoetiger Disk-Write). Gespeist aus den zentralen
            # SyncEvents inkl. neuem LIVE_VIEW_CHANGED (Fixture verschoben,
            # Zoom/Grid geaendert).
            self._autosave_dirty = True   # erster Lauf sichert immer
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            for ev in (SyncEvent.PATCH_CHANGED, SyncEvent.PROGRAMMER_CHANGED,
                       SyncEvent.FUNCTION_CHANGED, SyncEvent.GROUP_CHANGED,
                       SyncEvent.CUE_STACK_CHANGED, SyncEvent.PALETTE_CHANGED,
                       SyncEvent.OUTPUT_CONFIG_CHANGED,
                       SyncEvent.LIVE_VIEW_CHANGED,
                       SyncEvent.SHOW_INHALT_CHANGED):
                sync.subscribe_widget(ev, self, self._mark_autosave_dirty)  # QA-97
            # Codex-Review #1081: eine geaenderte Stufe (Prioritaet) meldet sich
            # bewusst NICHT ueber FUNCTION_CHANGED, sondern ueber den eigenen
            # Stufen-Melder — ohne ihn blieb sie als einzige Aenderung ungesichert.
            from src.ui.widgets.stufe_auswahl import stufen_melder
            stufen_melder().geaendert.connect(self._mark_autosave_dirty)
            print(f"[autosave] aktiv ({mins} min, dirty-basiert) -> {self._autosave_path()}")
        except Exception as e:
            print(f"[autosave] setup error: {e}")

    def _configure_autosave_interval(self):
        """F-10: Auto-Save-Intervall (1–60 min) per Dialog setzen + sofort anwenden."""
        cur = self._autosave_minutes()
        mins, ok = QInputDialog.getInt(
            self, "Auto-Save-Intervall",
            "Show automatisch sichern alle (Minuten):",
            cur, 1, 60, 1
        )
        if not ok:
            return
        try:
            from src.ui.views.programmer_view import _save_prefs
            _save_prefs({"autosave_minutes": int(mins)})
        except Exception as e:
            print(f"[autosave] save interval error: {e}")
        # Live anwenden, ohne Neustart
        if getattr(self, "_autosave_timer", None) is not None:
            self._autosave_timer.setInterval(int(mins) * 60 * 1000)
        self.statusBar().showMessage(f"Auto-Save-Intervall: {mins} min", 3000)

    def _mark_autosave_dirty(self, *_args):
        self._autosave_dirty = True

    def _do_autosave(self):
        if not getattr(self, "_autosave_dirty", True):
            return  # nichts geaendert seit dem letzten Auto-Save
        try:
            from src.core.show.show_file import save_show
            path = self._autosave_path()
            save_show(path)
            self._autosave_dirty = False
            self.statusBar().showMessage(f"Auto-Save: {path}", 2500)
        except Exception as e:
            print(f"[autosave] save error: {e}")
            return
        # STAB-32: denselben Stand zusaetzlich als Version aufheben. Die
        # Auto-Save-Datei selbst bleibt der Absturz-Wiederherstellungsweg.
        try:
            from src.core.show import sicherungen
            sicherungen.sichere_datei(path, self._sicherungs_name(),
                                      sicherungen.ANLASS_AUTO)
        except Exception as e:
            print(f"[autosave] sicherung error: {e}")

    # ── Versionierte Sicherungen (STAB-32) ───────────────────────────────────

    def _sicherungs_name(self) -> str:
        """Unter welchem Show-Namen die Sicherungen der offenen Show liegen."""
        from src.core.show import sicherungen
        if self._current_show_path:
            return sicherungen.show_name_aus_pfad(self._current_show_path)
        return getattr(self, "_sicherung_herkunft", None) or sicherungen.UNBENANNT

    def _sicherung_vor_ueberschreiben(self, path: str):
        """Vor einem manuellen Speichern ueber eine vorhandene Datei."""
        try:
            from src.core.show import sicherungen
            if os.path.isfile(path):
                sicherungen.sichere_datei(
                    path, sicherungen.show_name_aus_pfad(path),
                    sicherungen.ANLASS_VOR_SPEICHERN)
        except Exception as e:
            print(f"[main_window] sicherung vor speichern error: {e}")

    def _sicherung_vor_verwerfen(self):
        """Ungespeicherte Aenderungen werden gleich verworfen (Neue Show, Show
        laden, Beenden): den Stand vorher als Version ablegen. Er steht in
        keiner Datei, also wird er hier einmal geschrieben."""
        try:
            from src.core.show import sicherungen
            from src.core.show.show_file import save_show
            try:
                self._views_in_state()          # VC-Layout usw. wie beim Speichern
            except Exception as e:
                print(f"[main_window] sicherung views error: {e}")
            sicherungen.sichere_stand(save_show, self._sicherungs_name(),
                                      sicherungen.ANLASS_VOR_VERWERFEN)
        except Exception as e:
            print(f"[main_window] sicherung vor verwerfen error: {e}")

    def _aeltere_version_oeffnen(self):
        """Datei → „Ältere Version öffnen…"."""
        from PySide6.QtWidgets import QDialog
        from src.core.show import sicherungen
        from src.ui.widgets.sicherungen_dialog import SicherungenDialog
        # Von der Liste bis zum fertigen Laden wird keine Sicherung geloescht:
        # ein Auto-Save bei offenem Dialog oder die Sicherung, die das
        # Verwerfen der offenen Show gleich anlegt, schoebe sonst genau die
        # gewaehlte aeltere Version aus der Staffelung.
        with sicherungen.aufraeumen_angehalten():
            dlg = SicherungenDialog(self._sicherungs_name(), self)
            with dialog_hilfe.offen(dlg):
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                wahl = dlg.auswahl()
            if wahl is not None:
                self._oeffne_sicherung(wahl)

    def _oeffne_sicherung(self, sicherung):
        """Eine Sicherung als NEUE ungespeicherte Show oeffnen. Die offene Show
        wird dabei ersetzt — ungespeicherte Aenderungen vorher anbieten."""
        from src.core.show import sicherungen
        # Erst pruefen, dann fragen: ist die Datei schon weg, wird die offene
        # Show gar nicht erst zum Verwerfen angeboten.
        if not os.path.isfile(sicherung.pfad):
            QMessageBox.warning(
                self, "Ältere Version öffnen",
                "Diese Sicherung gibt es nicht mehr — sie wurde inzwischen "
                "aufgeräumt. Die offene Show bleibt unverändert.")
            return
        if not self._gruppen_editor_klaeren():      # FM-84
            return
        with sicherungen.aufraeumen_angehalten():
            if self._has_unsaved_changes() and not _exit_prompt_suppressed():
                if not self._rueckfrage_ungespeichert(
                        "Ältere Version öffnen",
                        "Vor dem Öffnen der älteren Version speichern?"):
                    return
            elif self._has_unsaved_changes():
                self._sicherung_vor_verwerfen()
            self._open_show_path(sicherung.pfad, sicherung=sicherung)

    def _check_autosave_recovery(self):
        """Wenn auto_save existiert und neuer als andere Show ist - Recovery anbieten."""
        # QA-23: headless/Tests -> NIE ein modales Prompt; VOR jedem Datei-
        # zugriff returnen, damit die echte auto_save.lshow unangetastet bleibt.
        if _recovery_prompt_suppressed():
            return
        try:
            auto = self._autosave_path()
            if not os.path.exists(auto):
                return
            auto_mtime = os.path.getmtime(auto)
            # Vergleiche mit der letzten geoeffneten / gespeicherten Show
            recents = _load_recent_files()
            for r in recents:
                if os.path.exists(r) and os.path.getmtime(r) >= auto_mtime:
                    return
            # Frage nach Wiederherstellung
            reply = QMessageBox.question(
                self, "Auto-Save Wiederherstellung",
                "Eine Auto-Save Datei existiert (neuer als die zuletzt gespeicherte Show).\n"
                "Wiederherstellen?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._open_show_path(auto, wiederherstellung=True)
        except Exception as e:
            print(f"[autosave] recovery check error: {e}")

    # ── VJ-1e: Bildschirm-Ausgabe ─────────────────────────────────────────────

    def vj_steuerung(self):
        """Die Steuerung der Bildschirm-Ausgabefenster (erst bei Bedarf)."""
        st = getattr(self, "_vj_steuerung", None)
        if st is None:
            from src.ui.vj.bildschirm_fenster import BildschirmSteuerung
            st = self._vj_steuerung = BildschirmSteuerung(self._state, self)
            # VJ-12: „Ausgabeprozess antwortet nicht“ / Rueckfall melden.
            st.meldung.connect(lambda text: self.statusBar().showMessage(text, 10000))
        return st

    def vj_schwarz_umschalten(self, *_a) -> bool:
        """VJ-1f: Kuerzel/Menue — alle Bildschirme schwarz an/aus (eigener
        Halter, unabhaengig von VC-Tasten). Gibt den neuen Zustand."""
        an = not self._state.vj_schwarz_gehalten(VJ_SCHWARZ_SLOT)
        self._state.vj_schwarz_halten(VJ_SCHWARZ_SLOT, an)
        self._vj_schwarz_anzeige()
        try:
            self.statusBar().showMessage(
                "Bildschirme schwarz" if an else "Bildschirme wieder an", 3000)
        except Exception:
            pass
        return an

    def _vj_schwarz_anzeige(self) -> None:
        act = getattr(self, "_act_vj_schwarz", None)
        if act is not None:
            act.setChecked(self._state.vj_schwarz_gehalten(VJ_SCHWARZ_SLOT))

    def vj_bildschirme_oeffnen(self, fid: int | None = None) -> None:
        from src.ui.vj.bildschirm_dialog import oeffnen
        oeffnen(self, self._state, self.vj_steuerung(), fid)

    # ── Close ─────────────────────────────────────────────────────────────────

    @abbau_still
    def closeEvent(self, event):
        # Visualizer ZUERST anfragen: sein "Buehne speichern?"-Dialog (VIZ-10)
        # kann abbrechen — dann muss der App-Exit stoppen, BEVOR Output/
        # Playback/MIDI heruntergefahren werden. NICHT close() nutzen: das
        # Dauerfenster (VIZ-12) ignoriert das Close-Event IMMER (hide statt
        # destroy) -> close() liefert IMMER False, die App liesse sich nie
        # mehr beenden (Review-Blocker). confirm_app_exit() fragt NUR das Veto.
        if self._visualizer_window:
            try:
                if not self._visualizer_window.confirm_app_exit():
                    event.ignore()
                    return
            except Exception:
                pass
        # FM-84: erst der Entwurf im Gruppen-Editor — „Speichern" dort macht die
        # Show geaendert, die Frage darunter kommt dann auch.
        if not self._gruppen_editor_klaeren():
            event.ignore()
            return
        # Warnung wenn Show ungespeicherte Aenderungen hat
        # Headless-/CI-Sitzungen duerfen niemals in einem modalen Dialog haengen;
        # dort entspricht der sichere Testpfad "verwerfen" (Testdaten liegen
        # ohnehin im isolierten APPDATA). Auf einem echten Desktop kommt die
        # Abfrage IMMER — auch wenn der Benutzer den Recovery-Dialog beim Start
        # abgeschaltet hat (eigener Guard, siehe _exit_prompt_suppressed).
        if self._has_unsaved_changes() and not _exit_prompt_suppressed():
            if not self._rueckfrage_ungespeichert(
                    "Show speichern?", "Vor dem Beenden speichern?"):
                event.ignore()
                return

        # Keine neuen MIDI-Handles mehr waehrend des Teardowns oeffnen. Der
        # 4-s-Autoconnect-Timer konnte sonst zwischen close_all() und dem
        # nativen RtMidi-Abbau erneut feuern.
        try:
            self._midi_autoconnect_timer.stop()
        except Exception:
            pass
        # QA-103: den 'BPM-Beat'-Faden VOR dem Output-/Qt-Abbau stoppen und
        # abwarten. Er griff sonst bis zum Prozessende in function_manager/
        # app_state und konnte in seinem Faden Garbage freigeben, waehrend hier
        # Widgets abgebaut werden (in der CI als SIGSEGV gemessen). Ueber das
        # Modul-Global, damit kein Singleton nur fuers Beenden entsteht.
        try:
            from src.core.engine import bpm_manager as _bpm_mod
            if _bpm_mod._mgr is not None:
                _bpm_mod._mgr.shutdown()
        except Exception as e:
            print(f"[MainWindow] bpm shutdown error: {e}")
        # PulseAudio/soundcard MUSS vor dem Python-/Qt-Abbau beendet und
        # gejoint werden. Ein daemon AudioCapture-Thread im nativen
        # pa_threaded_mainloop verursachte auf Linux nach bereits gemeldetem
        # "sauberer Exit" reproduzierbar einen SIGSEGV.
        try:
            from src.core.audio.capture import get_audio_capture
            get_audio_capture().stop()
        except Exception as e:
            print(f"[MainWindow] audio capture shutdown error: {e}")

        # VJ-1e: Abbau-Reihenfolge — ERST die Ausgabefenster schliessen
        # (Blackout-Abos ab, Masken-Versorger aus), DANN die Renderer, DANN
        # der OutputManager.
        try:
            _vj_st = getattr(self, "_vj_steuerung", None)
            if _vj_st is not None:
                _vj_st.schliessen()
        except Exception as e:
            print(f"[MainWindow] vj fenster shutdown error: {e}")
        # VJ-1d: Bildschirm-Renderer VOR dem OutputManager anhalten (join) und
        # ihr Blackout-Abo abmelden — sonst rechnet ein Thread weiter, waehrend
        # der Ausgang abgebaut wird.
        try:
            self._state.vj_beenden()
        except Exception as e:
            print(f"[MainWindow] vj shutdown error: {e}")
        # OUT-71: vor dem Schliessen EIN sicheres Schlussbild (alles dunkel,
        # Laser auf ihre Aus-Werte) — Adapter mit eigenem Prozessor halten
        # sonst das letzte Bild, ein laufender Laser bliebe an.
        self._state.output_manager.stop(schlussbild=True)
        # LAS-05: Laser-Streaming-Thread mit herunterfahren (Netzwerk-Laser).
        try:
            self._state.stop_laser_output()
        except Exception:
            pass
        if self._state.playback_engine:
            self._state.playback_engine.stop()
        # CDX-72: Pult-LEDs der VC ausschalten, solange der Ausgang noch offen
        # ist — die Canvas baut sich erst nach close_all() ab, dann gingen die
        # Note-Offs ins Leere und die LEDs blieben bis zum naechsten Start an.
        self._vc_leds_abschalten()
        from src.core.midi.midi_manager import get_midi_manager
        get_midi_manager().close_all()
        try:
            if getattr(self._state, "midi_mapper", None):
                self._state.midi_mapper.close()
        except Exception:
            pass
        # VIZ-12 Schritt 4: einziger echter Teardown-Pfad fuer den
        # VisualizerService (State-Unsubscribe) — laeuft NUR beim echten
        # App-Ende, NICHT beim Visualizer-Fenster-hide().
        try:
            from src.ui.visualizer.visualizer_service import get_visualizer_service
            get_visualizer_service(self._state).shutdown()
        except Exception as e:
            print(f"[MainWindow] visualizer service shutdown error: {e}")
        # STAB-32: laufende Sicherungs-Kopien kurz zu Ende bringen (ein Rest
        # wird sonst beim naechsten Aufraeumen fertiggestellt).
        try:
            from src.core.show import sicherungen
            sicherungen.warte_bis_fertig(2.0)
        except Exception:
            pass
        super().closeEvent(event)

    def _has_unsaved_changes(self) -> bool:
        """Gibt es Arbeit, die beim Beenden/Wechseln verloren ginge?

        * Nie gespeicherte Show: sobald es Show-Inhalt gibt (UI-75,
          ``_neue_show_hat_inhalt``).
        * Aus Datei geladene/gespeicherte Show (UI-69): wenn sich der Inhalt
          seit dem letzten Laden/Speichern geaendert hat. Frueher stand hier
          fest ``False`` — Aenderungen landeten nur im Auto-Save, Beenden schloss
          kommentarlos. Was als Aenderung zaehlt (und warum Programmer, GO,
          Fader und BPM es nicht tun), steht bei ``show_hat_aenderungen``.
        """
        try:
            # Aus dem Auto-Save wiederhergestellt und seitdem nicht gespeichert:
            # der Stand steht in keiner Show-Datei (UI-69-Korrektur).
            if getattr(self, "_aus_auto_save", False):
                return True
            # Nie gespeichert + es gibt Inhalt?
            if self._current_show_path is None:
                return self._neue_show_hat_inhalt()
            from src.core.show.show_file import show_hat_aenderungen
            views: dict = {}
            self._views_in_state(nur_vergleich=views)
            return show_hat_aenderungen(self._state, views)
        except Exception as e:
            print(f"[main_window] unsaved check error: {e}")
            return False

    def _neue_show_hat_inhalt(self) -> bool:
        """UI-75: Hat eine nie gespeicherte Show Inhalt, der beim Beenden
        verloren ginge?

        Frueher zaehlten nur Cuelisten, Funktionen und Programmer-Werte: eine
        Show mit nur Patch oder nur VC-Layout schloss ohne Rueckfrage, eine mit
        nur Programmer-Werten fragte. Die Anleitung (Erste Schritte) verspricht
        das Umgekehrte — es zaehlt Show-Inhalt (Patch, Gruppen, Cuelisten,
        Funktionen, VC-Layout), nicht die Bedienung. Programmer-Werte sind
        Bedienung, wie bei einer geladenen Show (``show_hat_aenderungen``)."""
        st = self._state
        if (st.get_patched_fixtures() or len(st.cue_stacks) > 0
                or len(st.function_manager.all()) > 0):
            return True
        try:
            if (self._vc_view.to_dict() or {}).get("widgets"):
                return True
        except Exception as e:
            print(f"[main_window] vc content check error: {e}")
        from src.core.show.show_file import _collect_fixture_groups
        return bool(_collect_fixture_groups(st, []))

    def _rueckfrage_ungespeichert(self, titel: str, frage: str) -> bool:
        """UI-69: Speichern / Verwerfen / Abbrechen. True = weitermachen
        (gespeichert oder bewusst verworfen), False = abbrechen — auch wenn
        das Speichern scheitert oder „Speichern unter" abgebrochen wird; sonst
        ginge die Arbeit genau in dem Fall verloren, vor dem gefragt wurde."""
        if getattr(self, "_sicherung_herkunft", None):
            text = ("Die Show wurde aus einer Sicherung geöffnet und noch "
                    "nicht gespeichert.")
        elif getattr(self, "_aus_auto_save", False):
            text = ("Die Show wurde aus dem Auto-Save wiederhergestellt und "
                    "noch nicht gespeichert.")
        elif self._current_show_path is None:
            text = "Die Show wurde noch nie gespeichert."
        else:
            text = ("Die Show hat ungespeicherte Änderungen "
                    "(z. B. Patch, Cuelisten, Funktionen, VC-Layout).")
        reply = QMessageBox.question(
            self, titel, f"{text}\n\n{frage}",
            QMessageBox.StandardButton.Save |
            QMessageBox.StandardButton.Discard |
            QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save
        )
        if reply == QMessageBox.StandardButton.Cancel:
            return False
        if reply == QMessageBox.StandardButton.Save:
            return bool(self._save_show())
        # STAB-32: „Verwerfen" — den Stand vorher als Version aufheben.
        self._sicherung_vor_verwerfen()
        return True


# ── Hilfklassen ───────────────────────────────────────────────────────────────

class _SubTabs(QTabWidget):
    """Innere Sub-Tab-Leiste im QLC+ v5 Stil (gelber Unterstrich)."""
    def __init__(self):
        super().__init__()
        self.setTabPosition(QTabWidget.TabPosition.North)
        self.setDocumentMode(True)


def _placeholder(text: str) -> QWidget:
    w = QWidget()
    layout = QVBoxLayout(w)
    lbl = QLabel(text)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setStyleSheet("color: #555555; font-size: 15px;")
    layout.addWidget(lbl)
    return w


def _sep() -> QLabel:
    s = QLabel("|")
    s.setStyleSheet("color: #444444; padding: 0 4px;")
    return s


class _WebSteuerung:
    """WEB-12: Server-Schalter fuer den Verbindungs-Dialog. Haelt Menue-Haken
    und Statuszeile mit dem echten Serverzustand in Takt (CDX-24: den Zustand
    aus dem Modul lesen, nie am Haken)."""

    def __init__(self, fenster):
        self._f = fenster

    def laeuft(self) -> bool:
        from src.web import app as web_app
        return bool(web_app.is_running())

    def _anzeigen(self, an: bool, port: int = 5000) -> None:
        # ``_act_web`` haengt an ``triggered`` — setChecked loest nichts aus.
        self._f._act_web.setChecked(bool(an))
        self._f._lbl_web.setText(f"Web: :{port} OK" if an else "Web: aus")
        self._f._lbl_web.setStyleSheet("color: #9DFF52;" if an else "")

    def starten(self) -> None:
        from src.web import app as web_app
        try:
            port = web_app.start_server(5000) or 5000
        except Exception:
            self._anzeigen(False)
            raise
        self._anzeigen(True, port)

    def neu_starten(self) -> None:
        # NET-09-Falle: die Bind-Adresse wird NUR beim Start gelesen.
        # stop_server kappt dabei auch bestehende Verbindungen.
        from src.web import app as web_app
        web_app.stop_server()
        try:
            port = web_app.start_server(5000) or 5000
        except Exception:
            # Server ist jetzt unten — Menue/Statusleiste ehrlich nachziehen.
            self._anzeigen(False)
            raise
        self._anzeigen(True, port)
        self.melde("Web-Interface neu gestartet — Bind-Adresse übernommen.")

    def melde(self, text: str) -> None:
        try:
            self._f.statusBar().showMessage(text, 5000)
        except Exception:
            pass
