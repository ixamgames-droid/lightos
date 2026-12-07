"""Programmatisch gezeichnete Mini-Icons fuer Listen/Baeume (UI-ICONS-01).

Zweck: in allen Ordner-/Listen-Ansichten (Bibliothek, Patch, Fixture-Gruppen,
Funktions-Manager) links neben dem Namen ein kleines Symbol zeigen, damit auf
einen Blick klar ist, *was* ein Eintrag ist:

  * Snaps  -> gelber Punkt
  * Effekte/Funktionen -> typ-spezifisches Glyph (RGB-Matrix = kleine Matrix,
    Chaser = Pfeile, Audio = Wellenform, …) in der Bibliotheks-Typfarbe
  * Ordner -> Ordner-Symbol
  * Fixtures -> Geraetetyp (Moving Head, PAR, LED-Bar, Strobe, Dimmer, …)

Alle Icons werden mit QPainter auf transparente Pixmaps gezeichnet (keine
externen Bilddateien) und nach (kind, size) gecacht. Die Farben sind bewusst an
die bereits genutzte Bibliotheks-Farbcodierung (snap_file_panel) angelehnt.
"""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import (
    QIcon, QPixmap, QPainter, QColor, QPen, QBrush, QPolygonF, QPainterPath, QFont,
)

# ── Farben (an snap_file_panel._FUNC_COLORS / _SNAP_COLOR angelehnt) ───────────
_SNAP      = "#FFD700"   # gelb
_FOLDER    = "#d9b25a"   # warmes ocker
_SCENE     = "#5ec8ff"   # hellblau
_CHASER    = "#ff9a55"   # orange
_SEQUENCE  = "#ff77bb"   # pink
_COLLECTION= "#b388ff"   # violett
_SHOW      = "#cfcfcf"   # hellgrau
_AUDIO     = "#9aa0a6"   # grau
_EFFECT    = "#5effa6"   # gruen (EFX / Layered / Carousel)
_SCRIPT    = "#88ddcc"   # teal
_MATRIX    = "#ffd166"   # gold-orange (Rahmen der Mini-Matrix)

# Fixture-Typ-Farben (heller als die dunklen Tabellen-Hintergruende in patch_view)
_FX_MOVING  = "#4aa3ff"
_FX_PAR     = "#5fd35f"
_FX_BAR     = "#e0c64a"
_FX_STROBE  = "#ff6b6b"
_FX_DIMMER  = "#b8b8b8"
_FX_OTHER   = "#8a8aa0"
_FX_SCANNER = "#5ab4e8"
_FX_LASER   = "#cc55ff"
_FX_SMOKE   = "#a0a8b0"
_FX_HAZER   = "#88b8b0"
_FX_SPIDER  = "#5ab0ff"
_FX_SCREEN  = "#4fd1c5"   # VJ-1h: Bildschirm/Beamer (eigene Farbe, kein Licht-Typ)


# ── Cache ─────────────────────────────────────────────────────────────────────
_cache: dict[tuple[str, int, int], QIcon] = {}


def _pixmap(size: int) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    return pm, p


def _qc(c) -> QColor:
    return c if isinstance(c, QColor) else QColor(c)


# ── Einzelne Glyph-Maler (Canvas 0..size) ─────────────────────────────────────

def _draw_dot(p: QPainter, s: int, color):
    """Gefuellter Kreis mit dunklem Rand (Snap / Szene / generisch)."""
    col = _qc(color)
    p.setBrush(QBrush(col))
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.06)))
    m = s * 0.22
    p.drawEllipse(QRectF(m, m, s - 2 * m, s - 2 * m))


def _draw_folder(p: QPainter, s: int, color):
    col = _qc(color)
    p.setPen(QPen(col.darker(170), max(1.0, s * 0.06)))
    p.setBrush(QBrush(col))
    x0, y0 = s * 0.12, s * 0.28
    w, h = s * 0.76, s * 0.5
    # Reiter
    tab = QRectF(x0, y0 - s * 0.12, w * 0.45, s * 0.16)
    p.drawRoundedRect(tab, s * 0.05, s * 0.05)
    # Korpus
    p.drawRoundedRect(QRectF(x0, y0, w, h), s * 0.08, s * 0.08)


def _draw_chevrons(p: QPainter, s: int, color):
    """Zwei Pfeil-Winkel ›› (Chaser/Lauflicht)."""
    pen = QPen(_qc(color), max(1.4, s * 0.13))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for dx in (-s * 0.18, s * 0.14):
        cx = s * 0.5 + dx
        poly = QPolygonF([
            QPointF(cx - s * 0.12, s * 0.28),
            QPointF(cx + s * 0.10, s * 0.5),
            QPointF(cx - s * 0.12, s * 0.72),
        ])
        p.drawPolyline(poly)


def _draw_lines(p: QPainter, s: int, color):
    """Drei horizontale Linien (Sequence/Liste)."""
    pen = QPen(_qc(color), max(1.3, s * 0.11))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    for i, y in enumerate((0.32, 0.5, 0.68)):
        x1 = s * 0.26
        x2 = s * (0.74 if i != 1 else 0.66)
        p.drawLine(QPointF(x1, s * y), QPointF(x2, s * y))


def _draw_stack(p: QPainter, s: int, color):
    """Zwei versetzte Rechtecke (Collection)."""
    col = _qc(color)
    p.setPen(QPen(col.darker(170), max(1.0, s * 0.06)))
    p.setBrush(QBrush(col.lighter(115)))
    p.drawRoundedRect(QRectF(s * 0.18, s * 0.18, s * 0.5, s * 0.5), s * 0.06, s * 0.06)
    p.setBrush(QBrush(col))
    p.drawRoundedRect(QRectF(s * 0.34, s * 0.34, s * 0.5, s * 0.5), s * 0.06, s * 0.06)


def _draw_play(p: QPainter, s: int, color):
    """Play-Dreieck (Show)."""
    col = _qc(color)
    p.setPen(QPen(col.darker(170), max(1.0, s * 0.05)))
    p.setBrush(QBrush(col))
    tri = QPolygonF([
        QPointF(s * 0.34, s * 0.26),
        QPointF(s * 0.74, s * 0.5),
        QPointF(s * 0.34, s * 0.74),
    ])
    p.drawPolygon(tri)


def _draw_wave(p: QPainter, s: int, color):
    """Vertikale Balken unterschiedlicher Hoehe (Audio/Wellenform)."""
    col = _qc(color)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(col))
    heights = [0.32, 0.6, 0.85, 0.5, 0.7, 0.36]
    n = len(heights)
    bw = s * 0.62 / (2 * n - 1)
    x = s * 0.19
    for hfac in heights:
        bh = s * 0.62 * hfac
        y = s * 0.5 - bh / 2
        p.drawRoundedRect(QRectF(x, y, bw, bh), bw * 0.4, bw * 0.4)
        x += 2 * bw


def _draw_curve(p: QPainter, s: int, color):
    """Liegende Acht / Lissajous (EFX)."""
    pen = QPen(_qc(color), max(1.4, s * 0.11))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(s * 0.5, s * 0.5)
    path.cubicTo(s * 0.18, s * 0.16, s * 0.18, s * 0.84, s * 0.5, s * 0.5)
    path.cubicTo(s * 0.82, s * 0.16, s * 0.82, s * 0.84, s * 0.5, s * 0.5)
    p.drawPath(path)


def _draw_brackets(p: QPainter, s: int, color):
    """</>  (Script)."""
    pen = QPen(_qc(color), max(1.4, s * 0.12))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(QPolygonF([
        QPointF(s * 0.38, s * 0.28), QPointF(s * 0.2, s * 0.5), QPointF(s * 0.38, s * 0.72)]))
    p.drawPolyline(QPolygonF([
        QPointF(s * 0.62, s * 0.28), QPointF(s * 0.8, s * 0.5), QPointF(s * 0.62, s * 0.72)]))


def _draw_layers(p: QPainter, s: int, color):
    """Drei gestapelte Rauten (Layered-Effekt)."""
    col = _qc(color)
    p.setPen(QPen(col.darker(170), max(1.0, s * 0.05)))
    cx = s * 0.5
    for i, cy in enumerate((0.66, 0.5, 0.34)):
        shade = col.lighter(100 + i * 16)
        p.setBrush(QBrush(shade))
        dia = QPolygonF([
            QPointF(cx, s * (cy - 0.16)),
            QPointF(cx + s * 0.26, s * cy),
            QPointF(cx, s * (cy + 0.16)),
            QPointF(cx - s * 0.26, s * cy),
        ])
        p.drawPolygon(dia)


def _draw_carousel(p: QPainter, s: int, color):
    """Kreis-Pfeil (Carousel/Rotation)."""
    pen = QPen(_qc(color), max(1.4, s * 0.11))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    m = s * 0.26
    rect = QRectF(m, m, s - 2 * m, s - 2 * m)
    # offener Bogen
    p.drawArc(rect, 40 * 16, 280 * 16)
    # Pfeilspitze am Bogenende
    tip = QPointF(s * 0.5 + (s * 0.5 - m) * 0.77, s * 0.5 - (s * 0.5 - m) * 0.64)
    p.setBrush(QBrush(_qc(color)))
    p.setPen(Qt.PenStyle.NoPen)
    a = s * 0.13
    p.drawPolygon(QPolygonF([
        QPointF(tip.x() - a, tip.y() - a * 0.2),
        QPointF(tip.x() + a * 0.4, tip.y() - a),
        QPointF(tip.x() + a * 0.2, tip.y() + a * 0.5),
    ]))


def _draw_matrix(p: QPainter, s: int, _color):
    """Kleine 3x3-Matrix aus bunten Zellen (RGB-Matrix) — wie vom Nutzer gewuenscht."""
    cells = [
        _FX_STROBE, _MATRIX,   _SCENE,
        _MATRIX,    _SCENE,    _EFFECT,
        _SCENE,     _EFFECT,   _FX_STROBE,
    ]
    n = 3
    gap = s * 0.06
    total = s * 0.74
    cw = (total - gap * (n - 1)) / n
    x0 = (s - total) / 2
    y0 = (s - total) / 2
    p.setPen(Qt.PenStyle.NoPen)
    for r in range(n):
        for c in range(n):
            p.setBrush(QBrush(_qc(cells[r * n + c])))
            x = x0 + c * (cw + gap)
            y = y0 + r * (cw + gap)
            p.drawRoundedRect(QRectF(x, y, cw, cw), cw * 0.22, cw * 0.22)


def _draw_moving_head(p: QPainter, s: int, color):
    """Kopf (Kreis) auf Buegel (Moving Head)."""
    col = _qc(color)
    # Basis/Buegel
    p.setPen(QPen(col.darker(150), max(1.2, s * 0.08)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(s * 0.22, s * 0.30, s * 0.56, s * 0.56), 20 * 16, 140 * 16)
    # Kopf
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.05)))
    p.setBrush(QBrush(col))
    p.drawEllipse(QRectF(s * 0.34, s * 0.30, s * 0.32, s * 0.32))
    # Linse
    p.setBrush(QBrush(col.lighter(150)))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QRectF(s * 0.43, s * 0.39, s * 0.14, s * 0.14))


def _draw_par(p: QPainter, s: int, color):
    """PAR: Kreis mit Lichtkegel."""
    col = _qc(color)
    # Kegel
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(col.lighter(150)))
    cone = QPolygonF([
        QPointF(s * 0.5, s * 0.5),
        QPointF(s * 0.86, s * 0.26),
        QPointF(s * 0.86, s * 0.74),
    ])
    p.drawPolygon(cone)
    # Gehaeuse
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.05)))
    p.setBrush(QBrush(col))
    p.drawEllipse(QRectF(s * 0.16, s * 0.30, s * 0.4, s * 0.4))


def _draw_bar(p: QPainter, s: int, color):
    """LED-Bar: Reihe aus Punkten."""
    col = _qc(color)
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.05)))
    p.setBrush(QBrush(col.darker(115)))
    p.drawRoundedRect(QRectF(s * 0.12, s * 0.38, s * 0.76, s * 0.24), s * 0.08, s * 0.08)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(col.lighter(140)))
    n = 4
    for i in range(n):
        x = s * 0.2 + i * (s * 0.6 / (n - 1))
        p.drawEllipse(QRectF(x - s * 0.05, s * 0.44, s * 0.1, s * 0.1))


def _draw_strobe(p: QPainter, s: int, color):
    """Strobe: Blitz."""
    col = _qc(color)
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.05)))
    p.setBrush(QBrush(col))
    bolt = QPolygonF([
        QPointF(s * 0.56, s * 0.16),
        QPointF(s * 0.30, s * 0.56),
        QPointF(s * 0.48, s * 0.56),
        QPointF(s * 0.42, s * 0.84),
        QPointF(s * 0.72, s * 0.42),
        QPointF(s * 0.52, s * 0.42),
    ])
    p.drawPolygon(bolt)


def _draw_dimmer(p: QPainter, s: int, color):
    """Dimmer: Gluehfaden-Kreis."""
    col = _qc(color)
    p.setPen(QPen(col, max(1.2, s * 0.07)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(s * 0.26, s * 0.2, s * 0.48, s * 0.48))
    pen = QPen(col.lighter(140), max(1.0, s * 0.06))
    p.setPen(pen)
    p.drawLine(QPointF(s * 0.43, s * 0.7), QPointF(s * 0.43, s * 0.82))
    p.drawLine(QPointF(s * 0.57, s * 0.7), QPointF(s * 0.57, s * 0.82))


def _draw_other(p: QPainter, s: int, color):
    """Neutrales Import-Geraet: technisches Gehaeuse mit Fragezeichen."""
    col = _qc(color)
    p.setPen(QPen(col.lighter(155), max(1.0, s * 0.065)))
    p.setBrush(QBrush(col.darker(145)))
    p.drawRoundedRect(QRectF(s * 0.14, s * 0.16, s * 0.72, s * 0.68),
                      s * 0.08, s * 0.08)
    # Kleine obere Halteschiene macht das Symbol als technisches Geraet lesbar.
    p.setBrush(QBrush(col.darker(120)))
    p.drawRoundedRect(QRectF(s * 0.25, s * 0.08, s * 0.50, s * 0.12),
                      s * 0.04, s * 0.04)
    font = QFont("Arial")
    font.setBold(True)
    font.setPixelSize(max(7, int(s * 0.50)))
    p.setFont(font)
    p.setPen(QPen(col.lighter(190), max(1.0, s * 0.04)))
    p.drawText(QRectF(s * 0.14, s * 0.20, s * 0.72, s * 0.58),
               Qt.AlignmentFlag.AlignCenter, "?")


def _draw_scanner(p: QPainter, s: int, color):
    """Scanner: Spiegel auf Sockel mit Lichtstrahl."""
    col = _qc(color)
    # Sockel
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.06)))
    p.setBrush(QBrush(col.darker(130)))
    p.drawRoundedRect(QRectF(s * 0.2, s * 0.72, s * 0.6, s * 0.14), s * 0.04, s * 0.04)
    # Spiegel (geneigtes Oval)
    p.setBrush(QBrush(col))
    p.save()
    p.translate(s * 0.5, s * 0.5)
    p.rotate(-35)
    p.drawEllipse(QRectF(-s * 0.22, -s * 0.1, s * 0.44, s * 0.2))
    p.restore()
    # Lichtstrahl (Keil nach rechts-oben)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(col.lighter(160)))
    beam = QPolygonF([
        QPointF(s * 0.56, s * 0.44),
        QPointF(s * 0.88, s * 0.12),
        QPointF(s * 0.82, s * 0.18),
    ])
    p.drawPolygon(beam)


def _draw_laser(p: QPainter, s: int, color):
    """Laser: Geraet mit Strahlenfaecher."""
    col = _qc(color)
    # Geraetegehaeuse
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.05)))
    p.setBrush(QBrush(col.darker(115)))
    p.drawRoundedRect(QRectF(s * 0.12, s * 0.58, s * 0.32, s * 0.26), s * 0.06, s * 0.06)
    # Strahlenfaecher (3 duenne Linien von Emitter-Punkt aus)
    pen = QPen(col.lighter(150), max(1.0, s * 0.055))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    origin = QPointF(s * 0.44, s * 0.71)
    targets = [
        QPointF(s * 0.88, s * 0.18),
        QPointF(s * 0.76, s * 0.12),
        QPointF(s * 0.62, s * 0.10),
    ]
    for t in targets:
        p.drawLine(origin, t)


def _draw_smoke(p: QPainter, s: int, color):
    """Smoke: Maschinengehaeuse mit Duese und Rauchwolke."""
    col = _qc(color)
    # Gehaeuse
    p.setPen(QPen(col.darker(150), max(1.0, s * 0.06)))
    p.setBrush(QBrush(col.darker(110)))
    p.drawRoundedRect(QRectF(s * 0.14, s * 0.52, s * 0.5, s * 0.34), s * 0.06, s * 0.06)
    # Duese (kleines Rechteck rechts)
    p.setBrush(QBrush(col))
    p.drawRoundedRect(QRectF(s * 0.64, s * 0.60, s * 0.12, s * 0.16), s * 0.03, s * 0.03)
    # Rauchwolke (3 kleine Kreise oben)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(col.lighter(130)))
    for cx, cy, r in (
        (s * 0.38, s * 0.38, s * 0.12),
        (s * 0.52, s * 0.30, s * 0.10),
        (s * 0.26, s * 0.33, s * 0.09),
    ):
        p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))


def _draw_spider(p: QPainter, s: int, color):
    """Spider / Dual-LED-Bar: zwei parallele horizontale Balken mit Kreis-Enden."""
    col = _qc(color)
    bar_h = s * 0.14
    gap = s * 0.16
    # Beide Balken vertikal zentriert mit 'gap' Abstand zwischen ihnen
    y_top = s * 0.5 - gap / 2 - bar_h
    y_bot = s * 0.5 + gap / 2
    x0 = s * 0.14
    x1 = s * 0.86
    bar_w = x1 - x0
    for y in (y_top, y_bot):
        # Balken-Rechteck
        p.setPen(QPen(col.darker(160), max(1.0, s * 0.05)))
        p.setBrush(QBrush(col.darker(115)))
        p.drawRoundedRect(QRectF(x0, y, bar_w, bar_h), bar_h * 0.4, bar_h * 0.4)
        # Kleiner Kreis an jedem Balkenende
        r = s * 0.07
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(col.lighter(150)))
        cy = y + bar_h / 2
        p.drawEllipse(QRectF(x0 - r, cy - r, r * 2, r * 2))
        p.drawEllipse(QRectF(x1 - r, cy - r, r * 2, r * 2))


def _draw_par_bar(p: QPainter, s: int, color):
    """PAR-Bar (FM-6): Gehaeuse-Balken mit 4 einzelnen PAR-Zellen."""
    col = _qc(color)
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.05)))
    p.setBrush(QBrush(col.darker(120)))
    p.drawRoundedRect(QRectF(s * 0.08, s * 0.34, s * 0.84, s * 0.32), s * 0.06, s * 0.06)
    p.setPen(Qt.PenStyle.NoPen)
    n = 4
    r = s * 0.10
    for i in range(n):
        cx = s * 0.20 + i * (s * 0.6 / (n - 1))
        p.setBrush(QBrush(col.lighter(150)))
        p.drawEllipse(QRectF(cx - r, s * 0.5 - r, r * 2, r * 2))


def _draw_mover_bar(p: QPainter, s: int, color):
    """Mover-Bar (FM-6): Gehaeuse-Balken mit 4 kleinen Moving-Heads."""
    col = _qc(color)
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.06)))
    p.setBrush(QBrush(col.darker(125)))
    p.drawRoundedRect(QRectF(s * 0.08, s * 0.26, s * 0.84, s * 0.22), s * 0.05, s * 0.05)
    n = 4
    r = s * 0.085
    for i in range(n):
        cx = s * 0.20 + i * (s * 0.6 / (n - 1))
        # Kopf
        p.setPen(QPen(col.darker(160), max(0.8, s * 0.04)))
        p.setBrush(QBrush(col))
        p.drawEllipse(QRectF(cx - r, s * 0.52, r * 2, r * 2))
        # Linse
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(col.lighter(150)))
        p.drawEllipse(QRectF(cx - r * 0.45, s * 0.52 + r * 0.55, r * 0.9, r * 0.9))


# ── FM-14/VIZ-53: der Ring eines Pixel-Kopfes (beide 2D-Stellen) ─────────────

# Schematische Segmentzahl, wenn der Aufrufer keine kennt (Icon-Galerie,
# `fixture_icon("pixel_head")` ueber den blossen Typ-String). Ein Pixel-Kopf
# OHNE Ring saehe aus wie ein gewoehnlicher Moving Head — also genau wie der
# Zustand, den VIZ-53 beseitigt. Fuer ein gepatchtes Geraet kommt die echte
# Zahl aus `fixture_icon_for` und wird hier nie gebraucht.
RING_SCHEMA_SEGMENTE = 7


def ring_offsets(segments: int, radius: float, max_cell: float = 0.0) -> list:
    """Ring-Segmente als ``(dx, dy, r)`` relativ zur Ringmitte (VIZ-53).

    EINE Quelle fuer beide 2D-Stellen: das Listen-Icon hier und das
    Top-Down-Glyph der Live-View (``live_view.FixtureRenderer``). Zwei eigene
    Kraenze waeren zwei Stellen, an denen die Segmentzahl falsch werden kann.

    ``segments`` ist die ECHTE Zahl aus ``app_state.pixel_ring_segments`` —
    dieselbe, die das 3D bekommt. Gekappt wird sie hier NICHT (CDX-56): die
    Punkte werden eng, aber der Kranz bleibt vollzaehlig.

    ★ Warum ein gleichmaessiger Kranz und nicht die Wabe des 3D-Icons: im 2D
    tragen ALLE Segmente dieselbe Farbe (die Live-View faerbt ein Geraet mit
    EINER Farbe, per-Pixel zeigt nur das 3D). Die Plaetze tragen hier also
    keine Information, nur ihre ANZAHL — und ein Kranz bleibt in Icon-Groesse
    lesbar, wo drei ineinanderliegende Wabenringe zu einem Fleck verlaufen.
    EIN Segment sitzt in der Mitte, genau wie ``wabenPlatz(0)`` im 3D.
    """
    n = max(0, int(segments or 0))
    kappe = float(max_cell) if max_cell else float(radius)
    if n <= 0:
        return []
    if n == 1:
        return [(0.0, 0.0, kappe)]
    # Abstand benachbarter Segmente auf dem Kranz -> Punktgroesse, damit sich
    # 19 Segmente nicht ueberlappen und 3 nicht wie Kruemel aussehen.
    abstand = 2.0 * radius * math.sin(math.pi / n)
    r = max(0.35, min(kappe, abstand * 0.45))
    # Unten beginnend, im Uhrzeigersinn — dieselbe Leserichtung wie `wabenPlatz`
    # im 3D (270°, dann im Uhrzeigersinn).
    return [(math.cos(w) * radius, math.sin(w) * radius, r)
            for w in (math.pi / 2 + 2 * math.pi * i / n for i in range(n))]


def _draw_pixel_head(p: QPainter, s: int, color, segments: int = 0):
    """Pixel-Moving-Head (FM-14/VIZ-53): Kopf auf Buegel — Ring statt Linse.

    Dieselbe Silhouette wie ``_draw_moving_head`` (es IST einer), aber die
    Lichtquelle ist in einzeln ansteuerbare Segmente zerlegt. Bis VIZ-53 gab es
    dieses Glyph nicht: ein Pixel-Kopf ist als ``moving_head`` gepatcht und bekam
    deshalb das gewoehnliche Moving-Head-Icon, waehrend das 3D-Top-Down-Icon
    laengst seinen Ring zeigte.
    """
    col = _qc(color)
    # Basis/Buegel — identisch zu _draw_moving_head.
    p.setPen(QPen(col.darker(150), max(1.2, s * 0.08)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(s * 0.22, s * 0.30, s * 0.56, s * 0.56), 20 * 16, 140 * 16)
    # Kopf-Gehaeuse dunkel: die Farbe tragen die Segmente.
    p.setPen(QPen(col.darker(160), max(1.0, s * 0.05)))
    p.setBrush(QBrush(col.darker(240)))
    p.drawEllipse(QRectF(s * 0.34, s * 0.30, s * 0.32, s * 0.32))
    # Segmente. Der Kranz sitzt dicht an der Gehaeuse-Innenkante: bei 16 px
    # Icon-Groesse hat der Spiider-Ring 19 Punkte auf gut 2 px Radius — sie
    # verlaufen dann zu einem hellen Ring, und genau das soll man sehen. Die
    # ZAHL bleibt vollzaehlig, gekappt wird nichts.
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(col.lighter(150)))
    n = int(segments or 0) or RING_SCHEMA_SEGMENTE
    cx, cy = s * 0.5, s * 0.46
    for dx, dy, r in ring_offsets(n, s * 0.115, s * 0.055):
        p.drawEllipse(QRectF(cx + dx - r, cy + dy - r, r * 2, r * 2))


def _draw_hazer(p: QPainter, s: int, color):
    """Hazer: Maschinengehaeuse mit Duese und feinerer Nebelwolke."""
    col = _qc(color)
    # Gehaeuse
    p.setPen(QPen(col.darker(150), max(1.0, s * 0.06)))
    p.setBrush(QBrush(col.darker(110)))
    p.drawRoundedRect(QRectF(s * 0.12, s * 0.50, s * 0.52, s * 0.36), s * 0.07, s * 0.07)
    # Duese (oben rechts am Gehaeuse)
    p.setBrush(QBrush(col))
    p.drawRoundedRect(QRectF(s * 0.64, s * 0.46, s * 0.14, s * 0.12), s * 0.03, s * 0.03)
    # Nebelwolke: 4 kleine halbdurchsichtige Kreise, breiter gestreut
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(col.lighter(145)))
    for cx, cy, r in (
        (s * 0.72, s * 0.34, s * 0.09),
        (s * 0.82, s * 0.26, s * 0.08),
        (s * 0.64, s * 0.28, s * 0.07),
        (s * 0.78, s * 0.18, s * 0.07),
    ):
        p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))


def _draw_screen(p: QPainter, s: int, color):
    """VJ-1h: Bildschirm/Beamer — Monitor mit 2 x 2 Bereichen und Fuss.
    Vorher fiel ``screen`` auf das Fragezeichen (``fx_other``) zurueck."""
    col = _qc(color)
    p.setPen(QPen(col.darker(150), max(1.0, s * 0.06)))
    p.setBrush(QBrush(col.darker(260)))
    rahmen = QRectF(s * 0.08, s * 0.14, s * 0.84, s * 0.56)
    p.drawRoundedRect(rahmen, s * 0.06, s * 0.06)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(col))
    gap = s * 0.05
    bw = (rahmen.width() - gap * 3) / 2
    bh = (rahmen.height() - gap * 3) / 2
    for r in range(2):
        for c in range(2):
            p.drawRect(QRectF(rahmen.left() + gap + c * (bw + gap),
                              rahmen.top() + gap + r * (bh + gap), bw, bh))
    p.setBrush(QBrush(col.darker(150)))
    p.drawRect(QRectF(s * 0.44, s * 0.70, s * 0.12, s * 0.12))
    p.drawRoundedRect(QRectF(s * 0.28, s * 0.80, s * 0.44, s * 0.08),
                      s * 0.03, s * 0.03)


# ── kind -> (Maler, Farbe) ────────────────────────────────────────────────────
_PAINTERS = {
    "snap":       (_draw_dot,      _SNAP),
    "folder":     (_draw_folder,   _FOLDER),
    "scene":      (_draw_dot,      _SCENE),
    "chaser":     (_draw_chevrons, _CHASER),
    "sequence":   (_draw_lines,    _SEQUENCE),
    "collection": (_draw_stack,    _COLLECTION),
    "show":       (_draw_play,     _SHOW),
    "efx":        (_draw_curve,    _EFFECT),
    "rgbmatrix":  (_draw_matrix,   _MATRIX),
    "audio":      (_draw_wave,     _AUDIO),
    "script":     (_draw_brackets, _SCRIPT),
    "layered":    (_draw_layers,   _EFFECT),
    "carousel":   (_draw_carousel, _EFFECT),
    # Fixtures
    "fx_moving_head": (_draw_moving_head, _FX_MOVING),
    "fx_par":         (_draw_par,         _FX_PAR),
    "fx_led_bar":     (_draw_bar,         _FX_BAR),
    "fx_par_bar":     (_draw_par_bar,     _FX_PAR),
    "fx_mover_bar":   (_draw_mover_bar,   _FX_MOVING),
    "fx_pixel_head":  (_draw_pixel_head,  _FX_MOVING),  # FM-14/VIZ-53
    "fx_strobe":      (_draw_strobe,      _FX_STROBE),
    "fx_dimmer":      (_draw_dimmer,      _FX_DIMMER),
    "fx_scanner":     (_draw_scanner,     _FX_SCANNER),
    "fx_laser":       (_draw_laser,       _FX_LASER),
    "fx_smoke":       (_draw_smoke,       _FX_SMOKE),
    "fx_hazer":       (_draw_hazer,       _FX_HAZER),
    "fx_spider":      (_draw_spider,      _FX_SPIDER),
    "fx_screen":      (_draw_screen,      _FX_SCREEN),  # VJ-1h
    "fx_matrix":      (_draw_matrix,      _MATRIX),   # FM-13: Pixel-Panel = buntes Raster-Glyph
    "fx_other":       (_draw_other,       _FX_OTHER),
}

# Maler, die neben Groesse und Farbe eine Geraete-Zahl brauchen (VIZ-53).
_KINDS_MIT_SEGMENTEN = frozenset({"fx_pixel_head"})


def icon_for_kind(kind: str, size: int = 16, segments: int = 0) -> QIcon:
    """Liefert (gecacht) ein Mini-Icon fuer einen normalisierten kind-String.

    Unbekannte kinds → kleiner grauer Punkt (nie ein Fehler/leeres Icon).

    ``segments`` (VIZ-53) benutzt nur ``fx_pixel_head``: die Zahl der Ring-
    Segmente ist eine Eigenschaft des GEPATCHTEN Geraets, nicht des kinds — sie
    gehoert deshalb in den Cache-Schluessel, sonst bekaeme der zweite Pixel-Kopf
    das Bild des ersten."""
    key = (kind, size, segments)
    cached = _cache.get(key)
    if cached is not None:
        return cached
    painter_fn, color = _PAINTERS.get(kind, (_draw_dot, _FX_OTHER))
    pm, p = _pixmap(size)
    try:
        if kind in _KINDS_MIT_SEGMENTEN:
            painter_fn(p, size, color, segments)
        else:
            painter_fn(p, size, color)
    finally:
        p.end()
    icon = QIcon(pm)
    _cache[key] = icon
    return icon


# ── High-Level-Helfer ─────────────────────────────────────────────────────────

def snap_icon(size: int = 16) -> QIcon:
    return icon_for_kind("snap", size)


def folder_icon(size: int = 16) -> QIcon:
    return icon_for_kind("folder", size)


def kind_for_function(f) -> str:
    """Normalisierter kind-String fuer eine Funktion (gleiche Logik wie die
    Bibliotheks-Farbcodierung in snap_file_panel)."""
    if getattr(f, "is_script", False):
        return "script"
    if getattr(f, "is_layered_effect", False):
        return "layered"
    if getattr(f, "is_carousel", False):
        return "carousel"
    ft = getattr(f, "function_type", None)
    name = getattr(ft, "value", str(ft))
    return {
        "Scene": "scene", "Chaser": "chaser", "Sequence": "sequence",
        "Collection": "collection", "Show": "show", "EFX": "efx",
        "RGBMatrix": "rgbmatrix", "Audio": "audio",
    }.get(name, "scene")


def function_icon(f, size: int = 16) -> QIcon:
    return icon_for_kind(kind_for_function(f), size)


def fixture_icon(fixture_type: str, size: int = 16) -> QIcon:
    """Icon fuer einen Geraetetyp (moving_head/par/led_bar/strobe/dimmer/…)."""
    ft = (fixture_type or "other").strip().lower()
    kind = f"fx_{ft}" if f"fx_{ft}" in _PAINTERS else "fx_other"
    return icon_for_kind(kind, size)


# Module-level cache for the lazy-imported viz_model_for callable.
_viz_model_for_fn = None
_viz_model_for_loaded = False
# dito fuer die Segmentzahl des Pixel-Rings (VIZ-53) — eigener Schalter, damit
# ein alter Stand von app_state ohne diese Funktion nur den Ring kostet und
# nicht die ganze Multi-Emitter-Erkennung.
_pixel_ring_segments_fn = None
_pixel_ring_segments_loaded = False


def fixture_icon_for(fixture, size: int = 16) -> QIcon:
    """Icon fuer ein PatchedFixture-Objekt mit Multi-Emitter-Erkennung (FM-6).

    Nutzt das zentrale ``viz_model_for`` (lazy import aus src.core.app_state) —
    dieselbe Quelle wie 3D-Modell und 2D-Symbol — und liefert bei 'spider' /
    'par_bar' / 'mover_bar' / 'pixel_head' das jeweilige Icon. Bei jedem anderen
    Geraet (Rueckgabe None) delegiert es an fixture_icon. Schlaegt der Import
    fehl, wird immer auf das Typ-Icon zurueckgefallen — mini_icons bleibt
    standalone importierbar.

    ★ VIZ-53: 'pixel_head' fehlte in dieser Liste. Ein Pixel-Kopf ist als
    ``moving_head`` gepatcht und bekam deshalb das gewoehnliche Moving-Head-Icon
    — dieselbe Luecke wie in der 2D-Live-View. Seine Segmentzahl kommt aus
    ``app_state.pixel_ring_segments``, also aus derselben Rechnung wie die
    3D-Nutzlast; wer sie hier neu ausrechnete, haette wieder zwei Zahlen.
    """
    global _viz_model_for_fn, _viz_model_for_loaded
    global _pixel_ring_segments_fn, _pixel_ring_segments_loaded
    if not _viz_model_for_loaded:
        _viz_model_for_loaded = True
        try:
            from src.core.app_state import viz_model_for as _fn
            _viz_model_for_fn = _fn
        except Exception:
            _viz_model_for_fn = None
    try:
        if _viz_model_for_fn is not None:
            model = _viz_model_for_fn(fixture)
            if model == "pixel_head":
                if not _pixel_ring_segments_loaded:
                    _pixel_ring_segments_loaded = True
                    try:
                        from src.core.app_state import pixel_ring_segments as _seg
                        _pixel_ring_segments_fn = _seg
                    except Exception:
                        _pixel_ring_segments_fn = None
                segmente = (_pixel_ring_segments_fn(fixture)
                            if _pixel_ring_segments_fn is not None else 0)
                return icon_for_kind("fx_pixel_head", size, segmente)
            if model in ("spider", "par_bar", "mover_bar"):
                return icon_for_kind(f"fx_{model}", size)
    except Exception:
        pass
    return fixture_icon(getattr(fixture, "fixture_type", "other"), size)
