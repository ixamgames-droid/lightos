"""Command-Line Widget unten in der App (MA-/Avolites-Style)."""
from __future__ import annotations
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QLineEdit, QLabel)
from PySide6.QtCore import Qt, Signal, QEvent
from PySide6.QtGui import QFont, QKeyEvent, QPainter

from src.core.cmdline.parser import execute as cmd_execute
from src.core.cmdline.lexer import KEYWORDS as _CMD_KEYWORDS
from src.core.app_state import get_state


# Verben, die als Befehl am Anfang stehen. Werden fuer Tab-Completion verwendet.
_VERBS = {
    "clear", "cl", "all",
    "go", "back", "stop",
    "blackout", "bo",
    "highlight", "hi", "lowlight", "lo",
    "page", "next", "prev",
    "record", "cue", "scene",
    "thru", "at", "full", "off", "ff",
    "intensity", "dim",
    "red", "green", "blue", "white",
    "pan", "tilt", "zoom", "focus", "strobe", "shutter",
} | set(_CMD_KEYWORDS)


class _CmdEdit(QLineEdit):
    """QLineEdit mit History (Up/Down) und Tab-Completion fuer Verben."""
    submitted = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._history: list[str] = []
        self._history_idx: int = 0

    def event(self, ev):  # noqa: N802 (Qt-Name)
        # UI-146: Qt verbraucht Tab fuer den Fokuswechsel, BEVOR keyPressEvent
        # laeuft — die Vervollstaendigung kam nie an und der Fokus sprang aus
        # der Befehlszeile (danach loesten Buchstaben globale Kuerzel aus,
        # z. B. H = Highlight). Tab bleibt deshalb hier; Umschalt+Tab
        # verlaesst das Feld weiter wie gewohnt.
        if (ev.type() == QEvent.Type.KeyPress
                and ev.key() == Qt.Key.Key_Tab
                and not (ev.modifiers() & (Qt.KeyboardModifier.ShiftModifier
                                           | Qt.KeyboardModifier.ControlModifier
                                           | Qt.KeyboardModifier.AltModifier))):
            self._complete_current_word()
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, event: QKeyEvent):
        key = event.key()
        # History zurueck
        if key == Qt.Key.Key_Up:
            if self._history and self._history_idx > 0:
                self._history_idx -= 1
                self.setText(self._history[self._history_idx])
            event.accept()
            return
        # History vor
        if key == Qt.Key.Key_Down:
            if self._history_idx < len(self._history) - 1:
                self._history_idx += 1
                self.setText(self._history[self._history_idx])
            else:
                self.clear()
                self._history_idx = len(self._history)
            event.accept()
            return
        # Enter — abschicken
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            text = self.text().strip()
            if text:
                # Duplikat-Verhalten: hintereinander gleicher Befehl nur einmal
                if not self._history or self._history[-1] != text:
                    self._history.append(text)
                self._history_idx = len(self._history)
                self.submitted.emit(text)
                self.clear()
            event.accept()
            return
        # Tab — Verb-Completion
        if key == Qt.Key.Key_Tab:
            self._complete_current_word()
            event.accept()
            return
        super().keyPressEvent(event)

    def _complete_current_word(self):
        text = self.text()
        cursor = self.cursorPosition()
        # Trenne in vorderen Teil + aktuelles Wort
        left = text[:cursor]
        right = text[cursor:]
        # Letztes Wort im linken Teil
        i = len(left)
        while i > 0 and not left[i - 1].isspace():
            i -= 1
        word = left[i:].lower()
        if not word:
            return
        # Match suchen
        candidates = sorted(k for k in _VERBS if k.startswith(word))
        if not candidates:
            return
        # UI-146: ein exakter Kurz-Treffer ('cl') soll zum ausgeschriebenen
        # Wort ('clear') ergaenzen statt stehen zu bleiben.
        laenger = [k for k in candidates if k != word]
        chosen = laenger[0] if laenger else candidates[0]
        new_left = left[:i] + chosen
        self.setText(new_left + right)
        self.setCursorPosition(len(new_left))


class _StatusLabel(QLabel):
    """UI-146 (8): Meldung der Befehlszeile mit fester Breite.

    Eine lange Fehlermeldung hat frueher ueber ihre ``sizeHint`` das
    Eingabefeld auf die halbe Breite gedrueckt und wurde rechts abgeschnitten.
    Jetzt bleibt die Breite fest, der Text endet mit „…" und steht voll im
    Tooltip; ``text()`` liefert weiter die ganze Meldung."""

    BREITE = 420

    def setText(self, text: str):  # noqa: N802 (Qt-Name)
        super().setText(text)
        self.setToolTip(text if self.fontMetrics().horizontalAdvance(text)
                        > self.width() - 16 else "")

    def sizeHint(self):  # noqa: N802
        h = super().sizeHint()
        h.setWidth(self.BREITE)
        return h

    def minimumSizeHint(self):  # noqa: N802
        h = super().minimumSizeHint()
        h.setWidth(min(self.BREITE, 320))
        return h

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        r = self.contentsRect()
        p.drawText(r, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   self.fontMetrics().elidedText(
                       self.text(), Qt.TextElideMode.ElideRight, r.width()))
        p.end()

    def elidierter_text(self) -> str:
        r = self.contentsRect()
        return self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, r.width())


class CommandLine(QWidget):
    """Command-Line am unteren Rand der App."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setStyleSheet("background:#1a1a1a;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)
        layout.setSpacing(6)

        prompt = QLabel(">")
        prompt.setStyleSheet(
            "color:#ffd700;font-weight:bold;font-size:14px;font-family:Consolas;"
        )
        layout.addWidget(prompt)

        self._edit = _CmdEdit()
        self._edit.setPlaceholderText(
            "Befehl: '1 thru 5 @ 80'  'all @ full'  '1:2 pan 128' (nur Kopf 2)  "
            "'go 1'  'page +'  'clear'   (Tab = vervollst., Pfeile = History)"
        )
        font = QFont("Consolas", 10)
        self._edit.setFont(font)
        self._edit.setStyleSheet(
            "color:#fff;background:#000;border:1px solid #444;padding:2px 6px;"
        )
        self._edit.submitted.connect(self._execute)
        layout.addWidget(self._edit, 1)

        self._status = _StatusLabel("")
        self._status.setStyleSheet("color:#999;padding:0 8px;font-family:Consolas;")
        self._status.setMinimumWidth(320)
        self._status.setMaximumWidth(_StatusLabel.BREITE)
        layout.addWidget(self._status)

    def _execute(self, text: str):
        try:
            state = get_state()
            # FM-52: eine Kommandozeile = EIN Schritt im Programmer-Verlauf.
            from src.core.programmer_verlauf import schritt
            with schritt(state, f"Befehl {text.strip()}"[:60]):
                result = cmd_execute(text, state)
        except Exception as e:
            self._set_status(False, f"Fehler: {e}")
            return
        ok = bool(getattr(result, "ok", False))
        msg = str(getattr(result, "message", "?"))
        self._set_status(ok, msg)

    def _set_status(self, ok: bool, msg: str):
        color = "#9dff52" if ok else "#ff5555"
        self._status.setText(msg)
        self._status.setStyleSheet(
            f"color:{color};padding:0 8px;font-family:Consolas;"
        )

    def focus_input(self):
        self._edit.setFocus()
        self._edit.selectAll()
