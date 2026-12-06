"""VJ-1d: Textmasken fuer den Bildschirm-Renderer — NUR im GUI-Thread.

QPainter/QFont duerfen nicht im Render-Thread laufen (Schriften, Font-Cache
und QPainter auf QImage sind ausserhalb des GUI-Threads nicht verlaesslich,
Bauplan „Risiken“). Deshalb:

* :func:`maske_bauen` zeichnet einen Text einmal je ``(text, schrift)`` als
  Graustufen-Maske fester Hoehe (:data:`MASKEN_HOEHE`) und gibt sie als
  numpy-Array zurueck. Wird sie ausserhalb des GUI-Threads gerufen, wirft
  sie ``RuntimeError``.
* :class:`MaskenVersorger` holt die Wuensche des Renderers
  (``TextMasken.wuensche``) per QTimer ab und liefert die Masken. Der
  Render-Thread verschiebt und skaliert sie nur noch (``bild.text_alpha``).

Lieferungen tragen die Generation: nach einem Show-Wechsel (Cache geleert)
wird eine Maske der alten Show verworfen.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QCoreApplication, QObject, QPointF, QThread, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter

#: Hoehe (px) der Maske; der Renderer skaliert auf die Bereichsgroesse.
MASKEN_HOEHE = 96
#: Laengster Text in Zeichen (wie ``BildschirmAngaben``).
MAX_ZEICHEN = 200


def im_gui_thread() -> bool:
    app = QCoreApplication.instance()
    return app is not None and QThread.currentThread() is app.thread()


def maske_bauen(text: str, schrift: str = "", hoehe: int = MASKEN_HOEHE) -> np.ndarray:
    """Text als Maske (H x W uint8, 255 = Text). Nur im GUI-Thread."""
    if not im_gui_thread():
        raise RuntimeError("Textmaske nur im GUI-Thread bauen")
    text = str(text or "")[:MAX_ZEICHEN]
    h = max(8, int(hoehe))
    font = QFont(schrift) if schrift else QFont()
    font.setPixelSize(max(6, int(h * 0.78)))
    font.setBold(True)
    fm = QFontMetricsF(font)
    b = max(1, int(fm.horizontalAdvance(text) + h * 0.2))
    img = QImage(b, h, QImage.Format.Format_Grayscale8)
    img.fill(0)
    p = QPainter(img)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255))
        y = (h - fm.height()) / 2.0 + fm.ascent()
        p.drawText(QPointF(h * 0.1, y), text)
    finally:
        p.end()
    zeile = img.bytesPerLine()
    roh = np.frombuffer(img.constBits(), np.uint8, count=zeile * h)
    return np.ascontiguousarray(roh.reshape(h, zeile)[:, :b])


class MaskenVersorger(QObject):
    """Liefert fehlende Masken an ``text_masken`` (``bild.TextMasken``)."""

    INTERVALL_MS = 100

    def __init__(self, text_masken, parent=None):
        super().__init__(parent)
        self._masken = text_masken
        self._timer = QTimer(self)
        self._timer.setInterval(self.INTERVALL_MS)
        self._timer.timeout.connect(self.versorgen)

    def starten(self) -> None:
        self._timer.start()

    def stoppen(self) -> None:
        self._timer.stop()

    def versorgen(self) -> int:
        """Alle offenen Wuensche erfuellen; gibt die Zahl der Lieferungen zurueck."""
        n = 0
        for (text, schrift), gen in self._masken.wuensche():
            if self._masken.liefern((text, schrift), maske_bauen(text, schrift), gen):
                n += 1
        return n
