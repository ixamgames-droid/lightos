"""VJ-9: Beat-Zeitleiste im VJ-Editor (unter der Vorschau).

Je Ebene eine Spur mit ihren Bloecken (Start/Laenge in Beats). Oben das
Lineal in Takten mit dem Lied-Raster (Taktmarken, Abschnitte), darunter die
Uebergangszeile, dann die Spuren (oberste Ebene oben, wie im Stapel). Ein
roter Abspielkopf laeuft mit der Vorschau.

Bedienung (Maus und Finger gleich, Logik in
:class:`src.core.vj.editor.Arbeitskopie`):

* **Tippen/Klicken auf einen Block** waehlt ihn fuer den Inspektor.
* **Ziehen** verschiebt ihn, **am rechten Rand** (Laengen-Griff; am Finger
  44 px breit) aendert die Laenge — beides rastet auf das gewaehlte Raster
  ein. Eine Zieh-Geste ist EIN Undo-Schritt.
* **Rechtsklick** (am Finger langes Druecken): Teilen am Abspielkopf,
  Duplizieren, Loeschen, Uebergang am Blockanfang.

Die Flaeche wertet die Maus selbst aus — ``ziehen_scrollen`` scrollt hier
nicht (eigene ``mouse*Event``), Wischen auf der Zeitleiste zieht Bloecke.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPalette, QPen
from PySide6.QtWidgets import QMenu, QSizePolicy, QWidget

from src.core.vj import katalog
from src.core.vj import zeitleiste as Z
from src.ui.abbau import abbau_still
from src.ui.weak_slots import weak_slot

#: Hoehe einer Spur (Touch-Ziel >= 44 px), Lineal und Uebergangszeile.
SPUR_H = 44
LINEAL_H = 24
UEB_H = 22
#: Breite der Spur-Beschriftung links.
KOPF_B = 64
#: Laengen-Griff: halbe Trefferbreite um den rechten Blockrand (Maus/Finger).
GRIFF_MAUS = 6
GRIFF_FINGER = 22

UEB_NAMEN = {"weiss_blitz": "Weiß-Blitz", "blende": "Blende",
             "wischen_links": "Wischen ←", "wischen_rechts": "Wischen →"}
UEB_KURZ = {"weiss_blitz": "⚡", "blende": "◐", "wischen_links": "⇠",
            "wischen_rechts": "⇢"}


def _touch() -> bool:
    try:
        from src.ui.touch_keyboard import is_touch_mode
        return bool(is_touch_mode())
    except Exception:
        return False


def _finger(ev) -> bool:
    try:
        from src.ui.ziehen_scrollen import ist_touch
        return bool(ist_touch(ev))
    except Exception:
        return False


class ZeitleisteFlaeche(QWidget):
    """Selbst gezeichnete Zeitleiste; ``ansicht`` ist der ``VjEditorView``."""

    def __init__(self, ansicht, parent=None):
        super().__init__(parent)
        self._ansicht = ansicht
        self.kopf: float = 0.0               # Abspielkopf (Clip-Beat)
        self.raster: str = Z.RASTER_STANDARD
        self.lied: Z.LiedRaster = Z.LiedRaster()
        self._zug: dict | None = None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip("Beat-Zeitleiste: Block antippen = im Inspektor bearbeiten; "
                        "ziehen = verschieben; am rechten Rand ziehen = Länge. "
                        "Rechtsklick/lange drücken: Teilen, Duplizieren, Löschen, "
                        "Übergang.")
        self.setAccessibleName("Beat-Zeitleiste")
        self.passend()

    # ── Geometrie ──────────────────────────────────────────────────────────
    @property
    def arbeit(self):
        return self._ansicht.arbeit

    def passend(self) -> None:
        n = max(1, len(self.arbeit.daten.ebenen))
        self.setFixedHeight(LINEAL_H + UEB_H + n * SPUR_H + 2)

    def _n(self) -> float:
        return max(0.25, float(self.arbeit.daten.laenge_beats))

    def _breite(self) -> float:
        return max(10.0, self.width() - KOPF_B - 4)

    def x_von(self, beat: float) -> float:
        return KOPF_B + float(beat) / self._n() * self._breite()

    def beat_von(self, x: float) -> float:
        return (float(x) - KOPF_B) / self._breite() * self._n()

    def spur_y(self, i: int) -> float:
        """Oberkante der Spur von Ebene ``i`` (oberste Ebene oben)."""
        n = len(self.arbeit.daten.ebenen)
        return LINEAL_H + UEB_H + (n - 1 - i) * SPUR_H

    def ebene_bei(self, y: float) -> int | None:
        n = len(self.arbeit.daten.ebenen)
        r = int((y - LINEAL_H - UEB_H) // SPUR_H)
        if y < LINEAL_H + UEB_H or not 0 <= r < n:
            return None
        return n - 1 - r

    def block_rect(self, i: int, k: int) -> QRectF:
        b = self.arbeit.daten.ebenen[i].bloecke[k]
        x0, x1 = self.x_von(b.start_beat), self.x_von(b.ende_beat)
        return QRectF(x0, self.spur_y(i) + 3, max(4.0, x1 - x0), SPUR_H - 6)

    def raster_beats(self) -> float:
        return Z.raster_beats(self.raster, self.arbeit.daten.takt_art)

    def einrasten(self, beat: float) -> float:
        marken = self.lied.takte if (self.raster == "takt" and self.lied.liedgebunden) \
            else None
        return Z.einrasten(beat, self.raster_beats(), marken)

    def treffer(self, pos: QPointF, finger: bool = False):
        """``(ebene, block, "griff"|"block")`` unter ``pos`` oder None. Der
        Griff am rechten Rand hat Vorrang (am Finger 44 px breit)."""
        i = self.ebene_bei(pos.y())
        if i is None:
            return None
        zone = GRIFF_FINGER if (finger or _touch()) else GRIFF_MAUS
        bloecke = self.arbeit.daten.ebenen[i].bloecke
        # Spaeter beginnende Bloecke liegen oben (wie im Renderer).
        reihen = sorted(range(len(bloecke)), key=lambda k: bloecke[k].start_beat,
                        reverse=True)
        for k in reihen:
            r = self.block_rect(i, k)
            if abs(pos.x() - r.right()) <= zone:
                return i, k, "griff"
        for k in reihen:
            if self.block_rect(i, k).contains(pos):
                return i, k, "block"
        return None

    def uebergang_bei(self, pos: QPointF):
        """``(ebene, an_beat)`` des Uebergangs-Markers unter ``pos``."""
        if not LINEAL_H <= pos.y() < LINEAL_H + UEB_H:
            return None
        best = None
        for i, e in enumerate(self.arbeit.daten.ebenen):
            for u in e.uebergaenge:
                d = abs(self.x_von(u.an_beat) - pos.x())
                if d <= SPUR_H / 2 and (best is None or d < best[0]):
                    best = (d, i, u.an_beat)
        return None if best is None else (best[1], best[2])

    # ── Zeichnen ───────────────────────────────────────────────────────────
    @abbau_still
    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        try:
            self._zeichnen(p)
        finally:
            p.end()

    def _zeichnen(self, p: QPainter) -> None:
        pal = self.palette()
        text = pal.color(QPalette.ColorRole.Text)
        mid = pal.color(QPalette.ColorRole.Mid)
        hl = pal.color(QPalette.ColorRole.Highlight)
        p.fillRect(self.rect(), pal.color(QPalette.ColorRole.Base))
        daten = self.arbeit.daten
        n = self._n()
        oben, unten = LINEAL_H + UEB_H, self.height() - 2
        # Feines Raster (nur, wenn es nicht zu dicht wird).
        r = self.raster_beats()
        if r / n * self._breite() >= 6:
            p.setPen(QPen(mid, 1, Qt.PenStyle.DotLine))
            k = 0
            while k * r <= n + 1e-9:
                x = self.x_von(k * r)
                p.drawLine(QPointF(x, oben), QPointF(x, unten))
                k += 1
        # Taktmarken (Lied-Raster oder 4/4) mit Nummer im Lineal.
        p.setPen(QPen(text, 1))
        f = QFont(self.font())
        f.setPointSizeF(max(6.0, f.pointSizeF() - 1))
        p.setFont(f)
        schritt = max(1, int(len(self.lied.takte) / max(1, self._breite() / 28)) or 1)
        for nr, t in enumerate(self.lied.takte):
            x = self.x_von(t)
            p.setPen(QPen(hl if self.lied.liedgebunden else text, 1))
            p.drawLine(QPointF(x, LINEAL_H - 8), QPointF(x, unten))
            if nr % schritt == 0:
                p.drawText(QRectF(x + 2, 0, 40, LINEAL_H - 8),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           str(nr + 1))
        # Abschnitte des Lieds: kraeftige Linie + Name.
        for beat, name in self.lied.abschnitte:
            x = self.x_von(beat)
            p.setPen(QPen(hl, 3))
            p.drawLine(QPointF(x, 0), QPointF(x, unten))
            p.setPen(QPen(text, 1))
            p.drawText(QRectF(x + 3, 0, 90, LINEAL_H - 4),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, name)
        if self.lied.liedgebunden:
            p.setPen(QPen(text, 1))
            p.drawText(QRectF(0, 0, KOPF_B - 4, LINEAL_H), Qt.AlignmentFlag.AlignCenter,
                       "♪ Lied")
        else:
            p.drawText(QRectF(0, 0, KOPF_B - 4, LINEAL_H), Qt.AlignmentFlag.AlignCenter,
                       "Takt")
        p.drawText(QRectF(0, LINEAL_H, KOPF_B - 4, UEB_H), Qt.AlignmentFlag.AlignCenter,
                   "Überg.")
        # Spuren und Bloecke.
        wahl = self._ansicht.block_wahl()
        for i, e in enumerate(daten.ebenen):
            y = self.spur_y(i)
            p.setPen(QPen(mid, 1))
            p.drawLine(QPointF(0, y), QPointF(self.width(), y))
            p.setPen(QPen(text, 1))
            p.drawText(QRectF(2, y, KOPF_B - 6, SPUR_H), Qt.AlignmentFlag.AlignVCenter
                       | Qt.AlignmentFlag.AlignLeft,
                       f"Ebene {i + 1}" + (" (aus)" if e.aus else ""))
            for k, b in enumerate(e.bloecke):
                rr = self.block_rect(i, k)
                gewaehlt = wahl == (i, k)
                fuell = QColor(hl) if gewaehlt else QColor(pal.color(QPalette.ColorRole.Button))
                if e.aus:
                    fuell.setAlpha(110)
                p.setPen(QPen(text if gewaehlt else mid, 2 if gewaehlt else 1))
                p.setBrush(fuell)
                p.drawRoundedRect(rr, 4, 4)
                kat = katalog.nach_schluessel(b.erzeuger)
                p.setPen(QPen(pal.color(QPalette.ColorRole.HighlightedText) if gewaehlt
                              else pal.color(QPalette.ColorRole.ButtonText), 1))
                p.drawText(rr.adjusted(5, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter
                           | Qt.AlignmentFlag.AlignLeft,
                           p.fontMetrics().elidedText(kat.name if kat else b.erzeuger,
                                                      Qt.TextElideMode.ElideRight,
                                                      max(0, int(rr.width()) - 15)))
                # Laengen-Griff
                p.fillRect(QRectF(rr.right() - 5, rr.top() + 6, 3, rr.height() - 12),
                           text if gewaehlt else mid)
            # Uebergaenge: schraffiertes Fenster auf der Spur + Marker oben.
            for u in e.uebergaenge:
                x0 = self.x_von(u.an_beat - u.dauer_beats / 2)
                x1 = self.x_von(u.an_beat + u.dauer_beats / 2)
                if e.hat_grenze(u.an_beat):      # verwaist (keine Grenze): nur Marker
                    p.fillRect(QRectF(x0, y + 1, x1 - x0, SPUR_H - 2),
                               QColor(255, 255, 255, 60) if u.art == "weiss_blitz"
                               else QColor(hl.red(), hl.green(), hl.blue(), 60))
                xm = self.x_von(u.an_beat)
                gew = self._ansicht.uebergang_wahl == (i, u.an_beat)
                p.setPen(QPen(text, 2 if gew else 1))
                p.setBrush(QColor(hl) if gew else pal.color(QPalette.ColorRole.Button))
                p.drawRoundedRect(QRectF(xm - 11, LINEAL_H + 1, 22, UEB_H - 2), 4, 4)
                p.drawText(QRectF(xm - 11, LINEAL_H + 1, 22, UEB_H - 2),
                           Qt.AlignmentFlag.AlignCenter, UEB_KURZ.get(u.art, "?"))
        # Abspielkopf
        x = self.x_von(self.kopf)
        p.setPen(QPen(QColor(230, 40, 40), 2))
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def kopf_setzen(self, beat: float) -> None:
        if abs(beat - self.kopf) > 1e-6:
            self.kopf = beat
            self.update()

    # ── Maus / Finger ──────────────────────────────────────────────────────
    @abbau_still
    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(ev)
            return
        pos = ev.position()
        ueb = self.uebergang_bei(pos)
        if ueb is not None:
            self._ansicht.uebergang_waehlen(*ueb)
            ev.accept()
            return
        t = self.treffer(pos, _finger(ev))
        if t is None:
            i = self.ebene_bei(pos.y())
            if i is not None:
                self._ansicht.ebene_waehlen(i)
            ev.accept()
            return
        i, k, art = t
        b = self.arbeit.daten.ebenen[i].bloecke[k]
        self._zug = {"i": i, "k": k, "art": art, "x0": pos.x(),
                     "versatz": self.beat_von(pos.x()) - b.start_beat,
                     "laeuft": False, "finger": _finger(ev)}
        self._ansicht.block_waehlen(i, k)
        ev.accept()

    @abbau_still
    def mouseMoveEvent(self, ev):  # noqa: N802
        z = self._zug
        if z is None:
            t = self.treffer(ev.position())
            self.setCursor(Qt.CursorShape.SizeHorCursor if t and t[2] == "griff"
                           else Qt.CursorShape.ArrowCursor)
            return
        if z["laeuft"] and self.arbeit._geste is None:
            # Geste von aussen beendet (↶/↷ oder anderer Clip geladen):
            # der Zug ist vorbei, Indizes koennen nicht mehr stimmen.
            self._zug = None
            return
        x = ev.position().x()
        if not z["laeuft"]:
            from PySide6.QtWidgets import QApplication
            schwelle = QApplication.startDragDistance() * (2 if z["finger"] else 1)
            if abs(x - z["x0"]) < schwelle:
                return
            z["laeuft"] = True
            self.arbeit.geste_beginnen()
        a = self.arbeit
        if z["art"] == "griff":
            b = a.block(z["i"], z["k"])
            if b is not None:
                ende = self.einrasten(self.beat_von(x))
                a.block_laenge(z["i"], z["k"], ende - b.start_beat)
        else:
            a.block_verschieben(z["i"], z["k"],
                                self.einrasten(self.beat_von(x) - z["versatz"]))
        self.update()
        self._ansicht.vorschau_rechnen()
        ev.accept()

    @abbau_still
    def mouseReleaseEvent(self, ev):  # noqa: N802
        self.zug_beenden()
        ev.accept()

    def zug_beenden(self) -> None:
        """Laufenden Zug abschliessen (EIN Undo-Schritt). Auch, wenn das
        Loslassen nie ankommt (Kontextmenue, langes Druecken) — sonst bliebe
        die Geste offen und kein spaeterer Schritt kaeme mehr ins Undo."""
        z, self._zug = self._zug, None
        if z is not None and z["laeuft"]:
            self.arbeit.geste_beenden()
            self._ansicht._geaendert()

    @abbau_still
    def contextMenuEvent(self, ev):  # noqa: N802
        self.zug_beenden()
        t = self.treffer(QPointF(ev.pos()))
        if t is None:
            ev.ignore()
            return
        i, k, _ = t
        self._ansicht.block_waehlen(i, k)
        menue = QMenu(self)
        self.menue_aktionen(menue)
        menue.exec(ev.globalPos())
        menue.deleteLater()

    def menue_aktionen(self, menue: QMenu) -> None:
        v = self._ansicht
        for text, slot in (("✂ Teilen am Abspielkopf", v.block_teilen),
                           ("⧉ Duplizieren", v.block_duplizieren),
                           ("🗑 Block löschen", v.block_loeschen),
                           ("Übergang am Blockanfang", v.uebergang_setzen)):
            menue.addAction(text).triggered.connect(weak_slot(slot))
