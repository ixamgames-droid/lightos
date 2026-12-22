"""2D Top-Down Live-View - zeigt alle gepatchten Fixtures aus der Vogelperspektive."""
from __future__ import annotations
import json
from src.core.stage.einmessen import effektive_nullpunkte   # VIZ-55
from src.ui.abbau import abbau_still
_PT_ATTRS = frozenset(("pan", "tilt", "pan_fine", "tilt_fine"))


# VIZ-104: die Formel lebt in src/core/strobe.py — EINE Quelle fuer die 2D-
# Ansicht hier und den 3D-Visualizer. Der Name bleibt als Alias bestehen.
from src.core.strobe import strobe_hz as _strobe_hz   # noqa: E402
from src.core.strobe import TAST as _STROBE_TAST, blitz_an as _blitz_an   # noqa: E402
from src.core.strobe import strobe_takt_ms as _strobe_takt_ms   # noqa: E402
import math
import os
import re
import time
from collections import deque
from src.core.paths import app_data_dir
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                                QPushButton, QSlider, QFrame, QSizePolicy,
                                QScrollArea, QListWidget, QListWidgetItem,
                                QGroupBox, QFormLayout, QSpinBox, QCheckBox,
                                QTabWidget, QInputDialog, QMessageBox,
                                QTreeWidgetItem, QLineEdit,
                                QButtonGroup, QStackedWidget)
from PySide6.QtCore import (Qt, QTimer, QPoint, QPointF, QRect, QRectF, Signal, QByteArray,
                            QMimeData)
from PySide6.QtGui import (QPainter, QColor, QBrush, QPen, QFont, QPolygonF,
                            QLinearGradient, QRadialGradient, QMouseEvent,
                            QDrag, QFontMetricsF, QImage, QTransform,
                            QPaintEngine)
from src.core.app_state import (
    get_state, get_channels_for_patched, pixel_ring_segments, viz_model_for,
    matrix_form_for,
    unapply_pan_tilt_orientation)
from src.core.color_utils import visual_intensity, visual_rgb
from src.core.stage.coords import world3d_to_live
from src.ui.widgets import mini_icons as _mini
from src.ui.weak_slots import weak_slot
from src.ui.ziehen_scrollen import LANG_DRUCK_S, FingerHalten, ist_touch   # UI-115, UI-117
from src.core.stage import scene_commands as _scmd


# ── UI-Praeferenzen (analog zu programmer_view.py) ───────────────────────────

_PREFS_DIR = app_data_dir()
_PREFS_PATH = os.path.join(_PREFS_DIR, "ui_prefs.json")


def _load_prefs() -> dict:
    try:
        with open(_PREFS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_prefs(updates: dict) -> None:
    data = _load_prefs()
    data.update(updates)
    try:
        os.makedirs(_PREFS_DIR, exist_ok=True)
        with open(_PREFS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[live_view] save prefs error: {e}")


# UI-122 (D-08): Seitenspalten/Minimap-Schalter und kompaktes Zoom-Overlay.
SPALTEN_PREF = "live_view_spalten"
#: UI-141: Zustand der einklappbaren Zoom-Leiste (je Geraet, ui_prefs.json).
ZOOM_LEISTE_PREF = "live_view_zoom_leiste"
#: UI-141: Linke Geraeteliste — am Finger breiter (Touch-Innenabstand und
#: Bildlaufleiste fressen sonst den Namen), mit Maus wie bisher.
LISTE_BREITE_MAUS = 190
LISTE_BREITE_TOUCH = 214
LISTE_TOUCH_AB_BREITE = 1000
ZOOM_REGLER_BREITE = 200
ZOOM_REGLER_MIN = 80
ZOOM_RAND = 10
#: VIZ-116: unter dieser Viewport-Groesse (px) blendet sich die Minimap von
#: selbst aus — sie laege sonst mitten ueber den Geraeten (900x600-Fenster).
#: Der Schalter „Karte“ bleibt dabei unberuehrt; wird die Flaeche wieder
#: groesser, kommt sie zurueck.
MINIKARTE_AB_BREITE = 560
MINIKARTE_AB_HOEHE = 400
#: VIZ-116: die Zoom-Leiste belegt hoechstens diesen Anteil der Breite; danach
#: wird sie kompakt (Regler kuerzer, dann ohne Titel/Regler) — vorher lag sie
#: im kleinen Fenster in voller Laenge ueber der Buehne.
ZOOM_LEISTE_ANTEIL = 0.6


# ── Pan/Tilt-Winkel (EINE Quelle fuer 2D-Glyph, Info-Box UND 3D-Visualizer) ──

def dmx_to_angle_deg(dmx: float, zero_dmx: float = 128.0,
                     range_deg: float = 540.0) -> float:
    """DMX-Wert (0..255) -> Auslenkung in Grad ueber den physischen Bereich des
    Geraets. Spiegelt exakt aim.py / stage_scene.html:
    ``winkel = (dmx - zero)/128 * (range_deg/2)``. Dadurch zeigen 2D-Beam-Glyph,
    Info-Box und 3D-Visualizer denselben Winkel fuer denselben DMX-Wert."""
    half = max(1.0, range_deg) / 2.0
    return (dmx - zero_dmx) / 128.0 * half


# Render-Typen, deren 2D-Glyph einen RICHTUNGS-gedrehten Strahl zeichnet.
# Muss zu den beam-zeichnenden Zweigen des FixtureRenderer passen.
# VIZ-53: 'pixel_head' zeichnet seit dem eigenen Zweig ebenfalls einen Strahl.
_BEAM_DIRECTED_TYPES = frozenset({"moving_head", "scanner", "mover_bar",
                                  "pixel_head"})


def _has_pan_tilt(fixture, render_type: str | None = None) -> bool:
    """Soll die Info-Box eine Pan/Tilt-Zeile zeigen?

    Frueher entschied ein Substring auf ``fixture_type`` (``"moving"``/``"head"``).
    Der Renderer zeichnet einen gedrehten Strahl aber auch fuer ``scanner`` und
    ``mover_bar`` — dort zeigte das Glyph also eine sichtbare, DMX-abhaengige
    Strahlrichtung, waehrend die Info-Box dazu schwieg (A3D-21). Massgeblich ist
    jetzt derselbe Render-Typ wie fuer das Glyph, plus als Rueckfall die real
    vorhandenen Pan/Tilt-Kanaele des Geraets.
    """
    rt = (render_type or getattr(fixture, "fixture_type", "") or "").lower()
    if rt in _BEAM_DIRECTED_TYPES or "moving" in rt or "head" in rt or "scanner" in rt:
        return True
    try:
        attrs = {ch.attribute for ch in get_channels_for_patched(fixture)}
    except Exception:
        return False
    return "pan" in attrs or "tilt" in attrs


# ── Fixture-Renderer ──────────────────────────────────────────────────────────

# VIZ-70: Schriften fuer FixtureRenderer.draw werden je (Punktgroesse, fett)
# einmal gebaut statt je Geraet und Bild neu (draw lief bis zu 3x QFont +
# QFontMetricsF je Geraet). Der Painter kopiert die Schrift bei setFont — die
# gecachten Objekte werden nie veraendert. Begrenzt, weil die Groesse mit dem
# (stufenlosen) Zoom variiert.
_SCHRIFT_CACHE: dict = {}
_METRIK_CACHE: dict = {}


def _schrift(pt: float, bold: bool = False) -> QFont:
    key = (pt, bold)
    f = _SCHRIFT_CACHE.get(key)
    if f is None:
        if len(_SCHRIFT_CACHE) > 256:
            _SCHRIFT_CACHE.clear()
            _METRIK_CACHE.clear()
        f = QFont("Arial")
        f.setPointSizeF(pt)
        if bold:
            f.setBold(True)
        _SCHRIFT_CACHE[key] = f
    return f


def _text_breite(pt: float, text: str) -> float:
    m = _METRIK_CACHE.get(pt)
    if m is None:
        m = QFontMetricsF(_schrift(pt))
        _METRIK_CACHE[pt] = m
    return m.horizontalAdvance(text)


# ── VIZ-78: Kachel-Cache fuer einzelne Zeichen-Durchgaenge ───────────────────
# Gemessen (headless, Mega-Arena, 32 Geraete mit Effekten): ~2/3 eines Bilds
# steckten in ``drawEllipse`` — geglaettete Ringe, Verlaufs-Kreise, Gehaeuse,
# jedes Bild fuer jedes Geraet neu gerastert, obwohl z. B. der Pulsring in
# einem Bild bei ALLEN Geraeten gleich aussieht.
#
# Pixelgleich, weil EIN Durchgang (nur Fuellung ODER nur Kontur) jedes Pixel
# genau einmal mit „Source Over" mischt: auf eine durchsichtige Kachel gemalt
# steht dort exakt die vormultiplizierte Quellfarbe s' (s' + 0·…), und das
# Aufblenden der Kachel rechnet danach dieselbe Formel s' + d·(1−a') wie das
# direkte Zeichnen. Eine Form mit Fuellung UND Kontur wird deshalb als zwei
# Durchgaenge gezeichnet (genau das tut Qt intern auch: erst fuellen, dann
# konturieren). Die Kachel liegt um eine GANZE Zahl Geraetepixel verschoben;
# Matrix-Skalierung und Nachkomma-Anteil der Verschiebung sind Teil des
# Schluessels. Gedrehte/gescherte Painter, Deckkraft != 1, anderer
# Zeichenmodus als „Source Over", skalierte oder nicht ganzzahlige Umlenkung
# (JEDE Pixeldichte != 1, also auch 2,0 / Retina / 200 %-Windows) und Ziele,
# die nicht 8 Bit je Kanal vormultipliziert speichern (10-Bit-X11, RGBA64,
# ARGB32 ohne Vormultiplikation, RGB16 — dort rundet das Aufblenden anders),
# -> direkt wie bisher. Bitgleich ist der Cache also nur auf 8-Bit-Zielen.
#
# UI-88: bei Pixeldichte != 1 zeichnet die Flaeche deshalb nicht mehr direkt
# aufs Fenster, sondern in ein Zwischenbild in Geraetepixeln
# (``StageCanvas._zwischenbild``) — dort gibt es keine Umlenkung, und der
# Cache gilt wie bei Pixeldichte 1.
#
# Eine Kachel entsteht erst, wenn derselbe Schluessel ZUM DRITTEN Mal kommt
# (``KACHEL_AB``). Einzelstuecke und Paare kosten so nichts extra — z. B. ein
# symmetrischer Chase, bei dem je zwei Geraete eine Farbe teilen, die sich
# jedes Bild aendert: beim Bau schon beim zweiten Mal wurde dort jede Kachel
# gebaut, einmal benutzt und nie wieder getroffen (gemessen: doppelt so teuer
# wie direkt).
_KACHELN: dict = {}
_GESEHEN: dict = {}                   # Schluessel -> bisherige Vorkommen
KACHEL_AB = 3
GESEHEN_MAX = 20_000
_KACHEL_PIXEL = [0]
KACHEL_MAX_PIXEL = 4_000_000          # Summe aller Kacheln (~16 MB), dann leeren
KACHEL_MAX_FLAECHE = 160_000          # groessere Einzelform -> direkt
_IDENTITAET = QTransform()
_KACHEL_STATS = {"treffer": 0, "gebaut": 0, "direkt": 0}


def _ck(c: QColor) -> tuple:
    """Hashbarer Schluessel einer Farbe in der Genauigkeit, mit der Qt sie
    rastert (16 Bit je Kanal — ``lighter()``/``darker()`` landen dazwischen)."""
    r = c.rgba64()
    return (r.red(), r.green(), r.blue(), r.alpha())


def _form_direkt(painter: QPainter, art: str, geo: tuple, pen, brush) -> None:
    painter.setPen(pen if pen is not None else Qt.PenStyle.NoPen)
    painter.setBrush(brush if brush is not None else Qt.BrushStyle.NoBrush)
    if art == "e":
        painter.drawEllipse(QRectF(*geo))
    elif art == "r":
        painter.drawRect(QRectF(*geo[:4]))
    else:
        painter.drawRoundedRect(QRectF(*geo[:4]), geo[4], geo[5])


# Zielformate, auf denen das Aufblenden einer Kachel bitgleich zum direkten
# Zeichnen ist (8 Bit je Kanal, vormultipliziert bzw. ohne Alpha).
_KACHEL_FORMATE = frozenset((
    QImage.Format.Format_RGB32, QImage.Format.Format_ARGB32_Premultiplied,
    QImage.Format.Format_RGBX8888, QImage.Format.Format_RGBA8888_Premultiplied,
    QImage.Format.Format_RGB888))
_SOURCE_OVER = QPainter.CompositionMode.CompositionMode_SourceOver


def _kachel_ziel_ok(painter: QPainter) -> bool:
    """Rastert der Painter in ein 8-Bit-Ziel? Nur Raster-Engine (kein Druck/
    SVG/OpenGL); Bild -> Format aus der Erlaubt-Liste; Widget/Pixmap -> Tiefe
    24/32 (ein 10-Bit-Bildschirm meldet 30, RGB16 meldet 16)."""
    eng = painter.paintEngine()
    if eng is None or eng.type() != QPaintEngine.Type.Raster:
        return False
    dev = painter.device()
    if isinstance(dev, QImage):
        return dev.format() in _KACHEL_FORMATE
    try:
        return dev.depth() in (24, 32)
    except Exception:
        return False


def _kachel_kontext(painter: QPainter):
    """Einmal je Geraet (nach ``translate``): Matrix, Umlenkung und Hinweise
    fuer :func:`_form`. ``None`` = Kachel-Cache hier nicht anwendbar (gedreht,
    Deckkraft != 1, Zeichenmodus != Source Over, Ziel nicht 8 Bit, Umlenkung
    skaliert oder nicht ganzzahlig — jede Pixeldichte != 1)."""
    t = painter.deviceTransform()
    if (t.isRotating() or painter.opacity() != 1.0
            or painter.compositionMode() != _SOURCE_OVER
            or not _kachel_ziel_ok(painter)):
        return None
    wt = painter.worldTransform()
    painter.setWorldTransform(_IDENTITAET)
    r = painter.deviceTransform()
    painter.setWorldTransform(wt)
    rdx, rdy = r.dx(), r.dy()
    if r.isScaling() or r.isRotating() or rdx != int(rdx) or rdy != int(rdy):
        return None
    return (t.m11(), t.m22(), t.dx(), t.dy(), rdx, rdy, wt, painter.renderHints())


def _form_durchgang(painter: QPainter, kx, art: str, geo: tuple, pen, brush,
                    schluessel) -> None:
    """Ein Durchgang (pen ODER brush) ueber den Kachel-Cache."""
    # Rechtecke rastert Qt mit einem eigenen Rasterer, der Kanten per floor()
    # in 1/65536 Pixel setzt: liegt eine Kante (rechnerisch) genau auf einer
    # Pixelgrenze, entscheidet das letzte Bit der Gleitkommarechnung — und das
    # faellt in der Kachel (kleinere Koordinaten) anders. Rechtecke sind
    # ohnehin billig -> immer direkt.
    if kx is None or schluessel is None or art == "r":
        _KACHEL_STATS["direkt"] += 1
        _form_direkt(painter, art, geo, pen, brush)
        return
    m11, m22, dx, dy, rdx, rdy, wt, hints = kx
    # Verlaeufe rechnet Qt je Pixel ueber die INVERSE Matrix zurueck; nur ohne
    # Skalierung (Zoom 1) ist das in der Kachel bitgleich (reine, exakte
    # Verschiebung um ganze Pixel). UI-90: skaliert kommen sie trotzdem aus der
    # Kachel — die Rundung der Rueckrechnung verschiebt dort einzelne Kanten-
    # pixel um hoechstens 2 Stufen (Grenze von A: <= 2 Stufen je Kanal, <= 2 %
    # der Pixel; getestet in test_ui90_2d_kachelwege). Gemessen bei 250 %:
    # ~40 Glow-Verlaeufe je Bild, die vorher jedes Mal neu gerastert wurden.
    # Deckende Verlaeufe (``"gd"``, s. ``_verlauf``) ungeskaliert weiter direkt.
    if (m11 == 1.0 and m22 == 1.0 and any(
            isinstance(t, tuple) and t and t[0] == "gd" for t in schluessel[1:])):
        _KACHEL_STATS["direkt"] += 1
        _form_direkt(painter, art, geo, pen, brush)
        return
    # Duenne Stifte (<= 1 Geraetepixel) zeichnet Qt mit dem Kosmetik-Stroker,
    # der Pixel an Stossstellen mehrfach mischt -> nicht kachelbar.
    if pen is not None and pen.widthF() * max(abs(m11), abs(m22)) <= 1.0:
        _KACHEL_STATS["direkt"] += 1
        _form_direkt(painter, art, geo, pen, brush)
        return
    x, y, w, h = geo[0], geo[1], geo[2], geo[3]
    rand = (pen.widthF() + 2.0) if pen is not None else 1.0
    x0, x1 = m11 * (x - rand) + dx, m11 * (x + w + rand) + dx
    y0, y1 = m22 * (y - rand) + dy, m22 * (y + h + rand) + dy
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    ox, oy = math.floor(x0) - 2, math.floor(y0) - 2
    bw, bh = math.ceil(x1) - ox + 2, math.ceil(y1) - oy + 2
    if bw * bh > KACHEL_MAX_FLAECHE or bw <= 0 or bh <= 0:
        _KACHEL_STATS["direkt"] += 1
        _form_direkt(painter, art, geo, pen, brush)
        return
    # Ganzzahlige Verschiebung: dx - ox ist exakt (beide Vielfache derselben
    # Zweierpotenz, Ergebnis kleiner) -> gleiche Kachel fuer jede Lage mit
    # demselben Nachkomma-Anteil.
    tdx, tdy = dx - ox, dy - oy
    key = (art, geo, schluessel, m11, m22, tdx, tdy, bw, bh, hints.value)
    img = _KACHELN.get(key)
    if img is None:
        n = _GESEHEN.get(key, 0) + 1
        if n < KACHEL_AB:
            # Erst beim dritten Mal bauen; die Merkliste waechst mit jeder
            # neuen Farbe (Chase) und wird deshalb eigenstaendig geleert.
            if n == 1 and len(_GESEHEN) > GESEHEN_MAX:
                _GESEHEN.clear()
            _GESEHEN[key] = n
            _KACHEL_STATS["direkt"] += 1
            _form_direkt(painter, art, geo, pen, brush)
            return
        if _KACHEL_PIXEL[0] + bw * bh > KACHEL_MAX_PIXEL:
            _kacheln_leeren()
        img = QImage(bw, bh, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        kp = QPainter(img)
        try:
            kp.setRenderHints(hints)
            kp.setTransform(QTransform(m11, 0.0, 0.0, m22, tdx, tdy))
            _form_direkt(kp, art, geo, pen, brush)
        finally:
            kp.end()
        _KACHELN[key] = img
        _GESEHEN.pop(key, None)
        _KACHEL_PIXEL[0] += bw * bh
        _KACHEL_STATS["gebaut"] += 1
    else:
        _KACHEL_STATS["treffer"] += 1
    painter.setWorldTransform(_IDENTITAET)
    painter.drawImage(QPointF(ox - rdx, oy - rdy), img)
    painter.setWorldTransform(wt)


def _kacheln_leeren() -> None:
    _KACHELN.clear()
    _GESEHEN.clear()
    _KACHEL_PIXEL[0] = 0


def _form(painter: QPainter, kx, art: str, geo: tuple, pen=None, brush=None,
          pen_key=None, brush_key=None) -> None:
    """Zeichnet eine Form wie ``drawEllipse``/``drawRect``/``drawRoundedRect``
    mit ``pen``/``brush`` — Fuellung und Kontur je als eigener Durchgang ueber
    den Kachel-Cache. ``art``: ``"e"`` Ellipse, ``"r"`` Rechteck, ``"rr"``
    abgerundet; ``geo`` = (x, y, w, h[, rx, ry]) in lokalen Koordinaten;
    ``kx`` = :func:`_kachel_kontext` des Painters in genau diesem Zustand.
    ``*_key`` beschreibt Stift/Pinsel vollstaendig (``None`` = nicht cachen)."""
    # UI-90: skaliert (Zoom/Pixeldichte != 1) Fuellung UND Kontur in EINER
    # Kachel — ein Aufblenden statt zwei (bei 250 % ~150 solcher Formen je
    # Bild). Die Kachel mischt Kontur und Fuellung vor dem Aufblenden; an
    # Kantenpixeln weicht das um hoechstens 2 Stufen ab (Grenze von A, wie bei
    # den Verlaeufen oben). Ungeskaliert bleibt es bei zwei Durchgaengen —
    # bitgleich wie seit VIZ-78. Duenne Stifte gehen weiter einzeln (direkt).
    if (brush is not None and pen is not None and brush_key is not None
            and pen_key is not None and kx is not None and art != "r"
            and (kx[0] != 1.0 or kx[1] != 1.0)
            and pen.widthF() * max(abs(kx[0]), abs(kx[1])) > 1.0):
        _form_durchgang(painter, kx, art, geo, pen, brush,
                        ("bp", brush_key, pen_key))
        return
    if brush is not None:
        _form_durchgang(painter, kx, art, geo, None, brush,
                        None if brush_key is None else ("b", brush_key))
    if pen is not None:
        _form_durchgang(painter, kx, art, geo, pen, None,
                        None if pen_key is None else ("p", pen_key))


def _ellipse(cx: float, cy: float, rx: float, ry: float) -> tuple:
    """Geometrie wie ``QPainter.drawEllipse(QPointF(cx, cy), rx, ry)``."""
    return (cx - rx, cy - ry, 2 * rx, 2 * ry)


_SOLID = Qt.PenStyle.SolidLine
_STIL_NR = {Qt.PenStyle.SolidLine: 1, Qt.PenStyle.DashLine: 2}


def _stift(color: QColor, breite: float, stil=_SOLID):
    """(QPen, Schluessel) — gleicher Konstruktor wie ``QPen(color, breite[, stil])``."""
    return QPen(color, breite, stil), (_ck(color), breite, _STIL_NR[stil])


def _pinsel(color: QColor):
    return QBrush(color), ("s", _ck(color))


def _verlauf(cx: float, cy: float, r: float, stops):
    """Radialer Verlauf wie ``QRadialGradient(cx, cy, r)`` + ``setColorAt``.

    Ein durchgehend DECKENDER Verlauf ist nicht bitgleich kachelbar: Qt mischt
    ihn als „Source" mit Abdeckung (eine Rundung: s·c + d·(1−c)), die Kachel
    rechnet zweimal gerundet — bis zu 2 Stufen Unterschied an den Kanten.
    UI-90: er bekommt deshalb die eigene Art ``"gd"``; ungeskaliert zeichnet
    ``_form_durchgang`` ihn weiter direkt (bitgleich), skaliert kommt er aus
    der Kachel (Toleranz von A, <= 2 Stufen). Gemessen bei 250 %: 20 solche
    Gehaeuse-Verlaeufe je Bild kosteten direkt 3,8 ms.
    Sobald ein Stop durchscheint (Glow), mischt Qt „Source Over" wie die
    Kachel."""
    g = QRadialGradient(cx, cy, r)
    keys = []
    for pos, c in stops:
        g.setColorAt(pos, c)
        keys.append((pos, _ck(c)))
    if all(k[1][3] == 0xFFFF for k in keys):
        return QBrush(g), ("gd", cx, cy, r, tuple(keys))
    return QBrush(g), ("g", cx, cy, r, tuple(keys))


def _pb(brush_hex: str, pen_hex: str, breite: float) -> tuple:
    """(pen, brush, pen_key, brush_key) fuer ``_form(painter, _kx, art, geo, *…)``."""
    pen, pk = _stift(QColor(pen_hex), breite)
    br, bk = _pinsel(QColor(brush_hex))
    return (pen, br, pk, bk)


# Feste Gehaeuse-Stifte/-Pinsel einmal statt je Bild und Geraet.
_PB_161616_555_15 = _pb("#161616", "#555", 1.5)
_PB_222_666_15 = _pb("#222", "#666", 1.5)
_PB_2a2a2a_666_1 = _pb("#2a2a2a", "#666", 1)
_PB_1c1c22_888_15 = _pb("#1c1c22", "#888", 1.5)
_PB_1a1a1a_555_2 = _pb("#1a1a1a", "#555", 2)
_PB_1a1a1a_555_15 = _pb("#1a1a1a", "#555", 1.5)
_PB_1a1a1a_888_1 = _pb("#1a1a1a", "#888", 1)
_PB_1e1e28_555_15 = _pb("#1e1e28", "#555", 1.5)
_PB_333_777_1 = _pb("#333", "#777", 1)
_P_222_1 = _stift(QColor("#222"), 1)
_P_888_15 = _stift(QColor("#888"), 1.5)
_P_444_1 = _stift(QColor("#444"), 1)
_B_FX = _pinsel(QColor(60, 130, 255, 200))

# UI-88: was ``draw`` je Geraet und Bild neu gebaut hat, einmal vormerken. Die
# Flag-Kombinationen sind in PySide6 Python-Enums — jedes ``|`` ist dort ein
# Python-Aufruf (gemessen: rund 290 je Bild bei 80 Geraeten); die Farben
# wurden je Aufruf aus ihrem Text gelesen.
_AL_LABEL = (Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
             | Qt.TextFlag.TextDontClip)
_AL_PROZENT = (Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom
               | Qt.TextFlag.TextDontClip)
_AL_MITTE = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip
_C_LABEL = QColor("#bbb")
_C_GOLD = QColor("#FFD700")
_C_GRAU = QColor("#aaa")
_C_FX_TEXT = QColor(210, 230, 255)
_C_DUNKEL = QColor(18, 18, 22)


#: VIZ-116: hoechstens so viele Zellen je Achse im 2D-Matrix-Symbol (ein
#: 64x32-Vorhang bleibt sonst ein grauer Fleck).
MATRIX_GLYPH_MAX_ZELLEN = 16
#: VIZ-116: hoechstens so viele Punkte im Kranz eines Rings.
MATRIX_GLYPH_MAX_RING = 48


def matrix_glyph_raster(matrix_form: dict) -> tuple[str, int, int]:
    """VIZ-116: ``(bauform, spalten, zeilen)`` des 2D-Symbols einer Matrix.
    Ohne Assistenten-Angaben das Bestands-Panel 4x4; sonst das echte Raster,
    je Achse auf :data:`MATRIX_GLYPH_MAX_ZELLEN` gekappt (Ring: Punkte im
    Kranz, gekappt auf :data:`MATRIX_GLYPH_MAX_RING`). Reine Funktion."""
    mf = matrix_form if isinstance(matrix_form, dict) else {}
    bau = str(mf.get("bauform") or "panel")
    try:
        sp, ze = int(mf.get("spalten") or 0), int(mf.get("zeilen") or 0)
    except (TypeError, ValueError):
        sp = ze = 0
    if sp <= 0 or ze <= 0:
        return (bau, 4, 4) if bau != "ring" else (bau, 12, 1)
    if bau == "ring":
        return bau, min(sp * ze, MATRIX_GLYPH_MAX_RING), 1
    return (bau, min(sp, MATRIX_GLYPH_MAX_ZELLEN),
            min(ze, MATRIX_GLYPH_MAX_ZELLEN))


def bildschirm_glyph_form(fixture) -> dict:
    """VJ-1g: Raster und Masse eines Bildschirms fuers 2D-Symbol (dieselbe
    Quelle wie die 3D-Szene: Modus + Bildschirm-Angaben)."""
    from src.core.vj import bildschirm_profil as BP
    from src.core.vj.kanaele import raster_aus_modus
    z, s = raster_aus_modus(getattr(fixture, "mode_name", ""),
                            getattr(fixture, "channel_count", None))
    a = BP.angaben_aus_json(getattr(fixture, "bildschirm_angaben", "") or "")
    return {"bauform": "panel", "spalten": s, "zeilen": z,
            "breiteM": a.breite_m, "hoeheM": a.hoehe_m}


def _matrix_glyph(painter, _kx, size: float, farbe, matrix_form: dict) -> None:
    """VIZ-116: Matrix-Symbol nach Bauform — Kranz fuer Ringe, sonst ein
    Raster im Seitenverhaeltnis der Flaeche (bzw. des Rasters)."""
    bau, sp, ze = matrix_glyph_raster(matrix_form)
    _br, _bk = _pinsel(farbe)
    if bau == "ring":
        painter.setBrush(QBrush(QColor("#161616")))
        painter.setPen(QPen(QColor("#555"), 1.5))
        painter.drawEllipse(QRectF(-size*0.55, -size*0.55, size*1.1, size*1.1))
        painter.setBrush(QBrush(QColor("#0d1117")))
        painter.drawEllipse(QRectF(-size*0.28, -size*0.28, size*0.56, size*0.56))
        painter.setPen(Qt.PenStyle.NoPen)
        for dx, dy, r in _mini.ring_offsets(sp, size*0.42, size*0.09):
            _form(painter, _kx, "e", (dx - r, dy - r, r*2, r*2),
                  brush=_br, brush_key=_bk)
        return
    mf = matrix_form if isinstance(matrix_form, dict) else {}
    try:
        bw, bh = float(mf.get("breiteM") or 0), float(mf.get("hoeheM") or 0)
    except (TypeError, ValueError):
        bw = bh = 0.0
    seite = (bw / bh) if (bw > 0 and bh > 0) else (sp / ze)
    seite = max(0.2, min(5.0, seite))
    box = size * 1.1
    w, h = (box, box / seite) if seite >= 1 else (box * seite, box)
    w, h = max(w, size*0.3), max(h, size*0.3)
    painter.setBrush(QBrush(QColor("#161616")))
    painter.setPen(QPen(QColor("#555"), 1.5))
    painter.drawRoundedRect(QRectF(-w/2, -h/2, w, h), 3, 3)
    innen_w, innen_h = w - size*0.12, h - size*0.12
    sx, sy = innen_w / sp, innen_h / ze
    cw, ch = sx * 0.72, sy * 0.72
    painter.setPen(Qt.PenStyle.NoPen)
    for r in range(ze):
        for c in range(sp):
            cx = -innen_w/2 + sx*(c + 0.5)
            cy = -innen_h/2 + sy*(r + 0.5)
            _form(painter, _kx, "rr", (cx - cw/2, cy - ch/2, cw, ch,
                                       min(1.5, cw/3), min(1.5, ch/3)),
                  brush=_br, brush_key=_bk)


class FixtureRenderer:
    """Zeichnet ein Fixture je nach Typ unterscheidbar."""

    @staticmethod
    def draw(painter: QPainter, fixture_type: str, x: float, y: float,
             size: float, color: QColor, intensity: int, label: str,
             selected: bool = False, pan: int = 128, tilt: int = 128,
             effects: list | None = None, anim_phase: float = 0.0,
             blink_off: bool = False, highlighted: bool = False,
             zoom: float = 1.0, pan_range_deg: float = 540.0,
             tilt_range_deg: float = 270.0, pan_zero_dmx: float = 128.0,
             tilt_zero_dmx: float = 128.0, lod: int = 0,
             ring_segments: int = 0, einrasten=None, ist_name: bool = False,
             matrix_form: dict | None = None):
        # ist_name (DEMO-9): ``label`` ist der Geraetename aus dem Patch (siehe
        # ``buehnen_beschriftung``) und steht dann OHNE Typ-Praefix da — sonst
        # ist ``label`` die Nummer und bekommt den Praefix ("MH 9").
        # ring_segments (VIZ-53): Zahl der Ring-Segmente eines 'pixel_head'.
        # Sie ist eine Eigenschaft des GEPATCHTEN Geraets und kommt deshalb vom
        # Canvas mit (`app_state.pixel_ring_segments`) — dieselbe Zahl, die auch
        # die 3D-Nutzlast bekommt. 0 = unbekannt -> schematischer Kranz.
        # lod (Level-of-Detail, QOL/UI-26): 0 = volles Label + Intensity% + FX-Badge,
        # 1 = nur Kurz-Label (ohne Typ-Praefix), 2 = gar kein Text. Wird vom Canvas
        # aus dem Bildschirm-Nachbarabstand bestimmt -> keine ueberlappenden Labels
        # bei dichten Fixtures/kleinem Zoom. Default 0 = rueckwaertskompatibel.
        effects = effects or []
        painter.save()
        painter.translate(x, y)
        if einrasten is not None:
            # UI-88: ``einrasten`` = die Zeichen-Hinweise des Painters, der ins
            # Zwischenbild der Flaeche zeichnet (Geraetepixel, keine Umlenkung —
            # Welt- und Geraetematrix sind dort dieselbe, nur Skalierung und
            # Verschiebung). Das Symbol rastet auf GANZE Geraetepixel ein: bei
            # 250 % und Zoom 2,24 hatte sonst jedes Geraet einen anderen
            # Nachkomma-Anteil; gleiche Formen (Gehaeuse, Pulsring) bekamen je
            # Geraet eine eigene Kachel und trafen nie. Symbol samt Beschriftung
            # verschieben sich dabei um hoechstens einen halben Geraetepixel
            # (0,2 logische Pixel bei 250 %).
            # Der Kachel-Kontext steht damit fest und wird nicht bei Qt erfragt
            # (``_kachel_kontext`` kostete je Geraet sechs Rueckfragen).
            _wt = painter.worldTransform()
            _m11, _m22 = _wt.m11(), _wt.m22()
            _dx, _dy = float(round(_wt.dx())), float(round(_wt.dy()))
            _wt = QTransform(_m11, 0.0, 0.0, _m22, _dx, _dy)
            painter.setWorldTransform(_wt)
            _kx = (_m11, _m22, _dx, _dy, 0.0, 0.0, _wt, einrasten)
        else:
            _kx = _kachel_kontext(painter)      # VIZ-78
        # Texte in konstanter Bildschirmgroesse: der Painter ist global mit dem
        # Zoom skaliert, also Punktgroessen/Badge-Geometrie mit 1/Zoom
        # gegenrechnen, damit Labels bei kleinem Zoom lesbar bleiben und bei
        # grossem Zoom nicht ueberlaufen.
        tscale = 1.0 / zoom if zoom > 0 else 1.0

        # Blinkt die Fixture gerade im "Aus"-Phase → Licht ausschalten
        if blink_off:
            color = _C_DUNKEL
            intensity = 0

        # 2D-Helligkeit an die Intensitaet koppeln (wie 3D): bei niedriger
        # Intensitaet die Fixture-Farbe Richtung dunkel mischen, statt sie immer
        # voll gesaettigt zu zeichnen — ein auf 0% geparktes Geraet sieht dann
        # auch im 2D dunkel aus (3D faerbt das Icon bei ~0% nach 0x3a3a4a).
        _inorm = max(0.0, min(1.0, intensity / 255.0))
        color = QColor(
            int(0x3a + (color.red()   - 0x3a) * _inorm),
            int(0x3a + (color.green() - 0x3a) * _inorm),
            int(0x4a + (color.blue()  - 0x4a) * _inorm),
        )

        # Effekt-Ring (pulsierend, blau) — hinter Selection-Ring
        if effects:
            pulse = 0.5 + 0.5 * math.sin(anim_phase * 2 * math.pi)
            ring_alpha = int(60 + 160 * pulse)
            ring_color = QColor(80, 160, 255, ring_alpha)
            _pen, _pk = _stift(ring_color, 2, Qt.PenStyle.DashLine)
            _form(painter, _kx, "e", _ellipse(0, 0, size * 0.72, size * 0.72),
                  pen=_pen, pen_key=_pk)

        # Highlight-Ring (cyan, dicker Ring) — Gruppen-Hervorhebung
        if highlighted:
            painter.setPen(QPen(QColor("#00E5FF"), 4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(-size*0.82, -size*0.82, size*1.64, size*1.64))

        # Selection-Ring (gold)
        if selected:
            painter.setPen(QPen(QColor("#FFD700"), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(-size*0.7, -size*0.7, size*1.4, size*1.4))

        intensity_alpha = max(0, min(255, intensity))  # kein Floor mehr: 0% -> kein Glow
        glow_color = QColor(color)
        glow_color.setAlpha(intensity_alpha // 2)

        ft = (fixture_type or "").lower()

        if ft == "par_bar":
            # PAR-Bar (FM-3): Gehaeuse-Balken mit N einzelnen PAR-Zellen
            # (grandMA3-Lichtplan-Stil). Exakter Match VOR "par"/"bar", sonst
            # faengt der PAR- bzw. LED-Bar-Zweig es ab.
            _form(painter, _kx, "rr", (-size*0.95, -size*0.30, size*1.9, size*0.6, 4, 4),
                  *_PB_161616_555_15)
            n_cells = 4
            step = size*1.7 / n_cells
            cell_r = min(size*0.20, step*0.42)
            _stops = ((0, color.lighter(180)), (0.6, color), (1, glow_color))
            for i in range(n_cells):
                cx = -size*0.85 + step*(i+0.5)
                _br, _bk = _verlauf(cx, 0, cell_r, _stops)
                _form(painter, _kx, "e", _ellipse(cx, 0, cell_r, cell_r),
                      _P_222_1[0], _br, _P_222_1[1], _bk)
            label_prefix = "PARBAR"

        elif ft == "mover_bar":
            # Mover-Bar (FM-4): Gehaeuse-Balken mit N kleinen Moving-Heads, je mit
            # Beam-Richtung (gemeinsamer Pan im 2D; Pro-Kopf-Pan nur 3D/DMX).
            from math import cos, sin
            _form(painter, _kx, "rr", (-size*0.95, -size*0.24, size*1.9, size*0.48, 4, 4),
                  *_PB_222_666_15)
            n_cells = 4
            step = size*1.7 / n_cells
            head_r = min(size*0.16, step*0.36)
            pan_rad = math.radians(dmx_to_angle_deg(pan, pan_zero_dmx, pan_range_deg))
            for i in range(n_cells):
                cx = -size*0.85 + step*(i+0.5)
                grad = QRadialGradient(cx, 0, head_r)
                grad.setColorAt(0, color.lighter(150))
                grad.setColorAt(0.7, color)
                grad.setColorAt(1, color.darker(120))
                painter.setBrush(QBrush(grad))
                painter.setPen(QPen(QColor("#888"), 1))
                painter.drawEllipse(QPointF(cx, 0), head_r, head_r)
                bx = cx + cos(pan_rad - 1.5708) * size*0.26
                by = sin(pan_rad - 1.5708) * size*0.26
                painter.setPen(QPen(color, 1.5))
                painter.drawLine(QPointF(cx, 0), QPointF(bx, by))
            label_prefix = "MOVBAR"

        elif ft == "screen":
            # VJ-1g: Bildschirm/Beamer — Rechteck im Seitenverhaeltnis der
            # Bildflaeche mit N x M Bereichs-Zellen (``matrix_form`` traegt
            # hier ``bildschirm_glyph_form``: Raster + Masse). Schematisch in
            # der Farbe von Bereich 1; das Bild selbst zeigt die 3D-Vorschau.
            _matrix_glyph(painter, _kx, size, color if intensity > 12
                          else QColor("#3a3a44"), matrix_form or {})
            label_prefix = "SCR"

        elif ft == "matrix":
            # FM-13: Pixel-Panel — Gehaeuse mit kleinem Zell-Raster (schematisch
            # in der Fixture-Farbe; Per-Pixel-Farbe zeigt das 3D).
            # VIZ-116: Bauform und Raster aus dem Assistenten-Profil
            # (``matrix_form`` = ``app_state.matrix_form_for``, dieselbe Quelle
            # wie das 3D) — ein Ring ist ein Kranz, ein Vorhang 16x8 ein
            # breites Raster. Ohne Angaben: das Bestands-Panel 4x4.
            _matrix_glyph(painter, _kx, size, color if intensity > 12
                          else QColor("#3a3a44"), matrix_form or {})
            label_prefix = "MTX"

        elif ft == "pixel_head":
            # FM-14/VIZ-53: Pixel-Moving-Head (Robe Spiider) — EIN Kopf, dessen
            # Lichtquelle in Ring-Segmente zerlegt ist. Exakter Match VOR dem
            # Moving-Head-Zweig: `"head" in ft` faengt ihn sonst ab, und genau
            # dort stand er bis hierher als gewoehnlicher Kopf, waehrend das
            # 3D-Top-Down-Icon laengst seinen Ring zeigte.
            from math import cos, sin
            # Yoke wie beim Moving Head (es IST einer).
            _form(painter, _kx, "r", (-size*0.5, -size*0.15, size*0.15, size*0.3),
                  *_PB_2a2a2a_666_1)
            _form(painter, _kx, "r", (size*0.35, -size*0.15, size*0.15, size*0.3),
                  *_PB_2a2a2a_666_1)
            # Kopf-Gehaeuse dunkel: die Farbe tragen die Segmente, nicht die
            # geschlossene Linse des gewoehnlichen Kopfes.
            _form(painter, _kx, "e", (-size*0.42, -size*0.42, size*0.84, size*0.84),
                  *_PB_1c1c22_888_15)
            # Die Segmente: so viele, wie das Geraet hat — dieselbe Zahl, die
            # das 3D bekommt (`app_state.pixel_ring_segments`), und dieselbe
            # Kranz-Geometrie wie das Listen-Icon (`mini_icons.ring_offsets`).
            painter.setPen(Qt.PenStyle.NoPen)
            _stops = ((0, color.lighter(160)), (0.7, color), (1, glow_color))
            for dx, dy, cell_r in _mini.ring_offsets(
                    ring_segments or _mini.RING_SCHEMA_SEGMENTE,
                    size*0.27, size*0.10):
                _br, _bk = _verlauf(dx, dy, max(0.5, cell_r), _stops)
                _form(painter, _kx, "e", (dx - cell_r, dy - cell_r, cell_r*2, cell_r*2),
                      brush=_br, brush_key=_bk)
            # Beam-Richtung (Pan) wie beim Moving Head — der Kopf bewegt sich.
            pan_rad = math.radians(dmx_to_angle_deg(pan, pan_zero_dmx, pan_range_deg))
            painter.setPen(QPen(color, 2))
            painter.drawLine(QPointF(0, 0),
                             QPointF(cos(pan_rad - 1.5708) * size * 0.6,
                                     sin(pan_rad - 1.5708) * size * 0.6))
            label_prefix = "PIX"

        elif "moving" in ft or "head" in ft:
            # Moving Head: Diamant + Yoke
            # Yoke (2 Arme links/rechts)
            _form(painter, _kx, "r", (-size*0.5, -size*0.15, size*0.15, size*0.3),
                  *_PB_2a2a2a_666_1)
            _form(painter, _kx, "r", (size*0.35, -size*0.15, size*0.15, size*0.3),
                  *_PB_2a2a2a_666_1)
            # Head (Kreis)
            _br, _bk = _verlauf(0, 0, size*0.4, ((0, color.lighter(140)), (0.7, color),
                                                 (1, color.darker(120))))
            _form(painter, _kx, "e", _ellipse(0, 0, size*0.4, size*0.4),
                  _P_888_15[0], _br, _P_888_15[1], _bk)
            # Beam-Richtung (Pan) — Winkel ueber den ECHTEN Pan-Bereich, damit
            # 2D-Glyph, Info-Box und 3D-Visualizer uebereinstimmen.
            from math import cos, sin
            pan_rad = math.radians(dmx_to_angle_deg(pan, pan_zero_dmx, pan_range_deg))
            beam_x = cos(pan_rad - 1.5708) * size * 0.6
            beam_y = sin(pan_rad - 1.5708) * size * 0.6
            painter.setPen(QPen(color, 2))
            painter.drawLine(QPointF(0, 0), QPointF(beam_x, beam_y))
            label_prefix = "MH"

        elif any(_t.startswith("par") for _t in ft.split()):  # nicht bloss "par" in ft (sonst matcht z.B. "Sparkular")
            # PAR: Kreis (von oben gesehen)
            _form(painter, _kx, "e", _ellipse(0, 0, size*0.5, size*0.5),
                  *_PB_1a1a1a_555_2)
            # Innen-Glow (LED-Farbe)
            _br, _bk = _verlauf(0, 0, size*0.45, ((0, color.lighter(180)), (0.6, color),
                                                  (1, glow_color)))
            _form(painter, _kx, "e", _ellipse(0, 0, size*0.4, size*0.4),
                  _P_222_1[0], _br, _P_222_1[1], _bk)
            label_prefix = "PAR"

        elif "bar" in ft:
            # LED Bar: langes Rechteck horizontal
            _form(painter, _kx, "rr", (-size*0.9, -size*0.15, size*1.8, size*0.3, 3, 3),
                  *_PB_1a1a1a_555_15)
            # Pixel-Segments
            n_seg = 8
            seg_w = size*1.7 / n_seg
            _br, _bk = _pinsel(color)
            for i in range(n_seg):
                px = -size*0.85 + i*seg_w
                _form(painter, _kx, "r", (px+1, -size*0.1, seg_w-2, size*0.2),
                      brush=_br, brush_key=_bk)
            label_prefix = "BAR"

        elif "strobe" in ft:
            # Strobe: Hexagon
            painter.setBrush(QBrush(QColor("#222")))
            painter.setPen(QPen(QColor("#888"), 1.5))
            from math import cos, sin, pi
            pts = QPolygonF([QPointF(cos(i*pi/3)*size*0.5, sin(i*pi/3)*size*0.5) for i in range(6)])
            painter.drawPolygon(pts)
            # Inner glow (weiss bei Strobe)
            white_glow = QColor(255, 255, 255, intensity_alpha)
            _br, _bk = _pinsel(white_glow)
            _form(painter, _kx, "e", _ellipse(0, 0, size*0.3, size*0.3),
                  brush=_br, brush_key=_bk)
            label_prefix = "STR"

        elif "dimmer" in ft:
            # Dimmer: einfacher Kreis
            _br, _bk = _pinsel(color)
            _form(painter, _kx, "e", _ellipse(0, 0, size*0.35, size*0.35),
                  _P_444_1[0], _br, _P_444_1[1], _bk)
            label_prefix = "DIM"

        elif "spider" in ft:
            # Spider: zwei parallele, leicht schraege Balken (Scheren-Symbol)
            from math import cos, sin, pi
            # Oberer Balken: leicht nach rechts geneigt
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(color.darker(120), 1))
            angle1 = 0.35  # ~20 Grad
            bw = size * 0.7
            bh = size * 0.18
            painter.save()
            painter.rotate(-angle1 * 180.0 / pi)
            painter.drawRoundedRect(QRectF(-bw*0.5, -size*0.45, bw, bh), 2, 2)
            painter.restore()
            # Unterer Balken: leicht nach links geneigt (Spiegel)
            painter.save()
            painter.rotate(angle1 * 180.0 / pi)
            painter.drawRoundedRect(QRectF(-bw*0.5, size*0.27, bw, bh), 2, 2)
            painter.restore()
            # Verbindungs-Mittelstreifen (Gehaeuse)
            _form(painter, _kx, "rr", (-size*0.18, -size*0.22, size*0.36, size*0.44, 3, 3),
                  *_PB_2a2a2a_666_1)
            # Glow-Punkte an Balken-Enden
            glow_c = QColor(color)
            glow_c.setAlpha(intensity_alpha)
            _br, _bk = _pinsel(glow_c)
            for _gx, _gy in ((-0.38, -0.35), (0.38, -0.35), (-0.38, 0.35), (0.38, 0.35)):
                _form(painter, _kx, "e", _ellipse(size*_gx, size*_gy, size*0.07, size*0.07),
                      brush=_br, brush_key=_bk)
            label_prefix = "SPI"

        elif "scanner" in ft:
            # Scanner: Sockel-Box + gekippter Spiegel-Flap + abgelenkter Strahlstreifen
            from math import cos, sin, pi
            # Sockel
            painter.setBrush(QBrush(QColor("#2a2a2a")))
            painter.setPen(QPen(QColor("#666"), 1))
            painter.drawRoundedRect(QRectF(-size*0.45, size*0.05, size*0.9, size*0.4), 3, 3)
            # Spiegel-Flap (gekippt ~45 Grad)
            painter.setBrush(QBrush(QColor("#888888")))
            painter.setPen(QPen(QColor("#aaa"), 1.5))
            painter.save()
            painter.rotate(-45)
            painter.drawRoundedRect(QRectF(-size*0.08, -size*0.32, size*0.16, size*0.45), 2, 2)
            painter.restore()
            # Abgelenkter Strahl (vom Spiegel) — Auslenkung ueber den ECHTEN
            # Pan-Bereich des Geraets (statt fix +-90 Grad).
            pan_rad = math.radians(dmx_to_angle_deg(pan, pan_zero_dmx, pan_range_deg))
            beam_ex = cos(pan_rad - 0.785) * size * 0.7
            beam_ey = sin(pan_rad - 0.785) * size * 0.7
            painter.setPen(QPen(color, 2))
            painter.drawLine(QPointF(0, -size*0.05), QPointF(beam_ex, beam_ey - size*0.05))
            label_prefix = "SCAN"

        elif "laser" in ft:
            # Laser: kleines Emitter-Gehaeuse + Faecher aus 4 Strahlen
            from math import cos, sin, pi
            # Emitter-Box
            _form(painter, _kx, "rr", (-size*0.2, -size*0.2, size*0.4, size*0.4, 3, 3),
                  *_PB_1a1a1a_888_1)
            # Emitter-Punkt
            _br, _bk = _pinsel(color.lighter(160))
            _form(painter, _kx, "e", _ellipse(0, 0, size*0.09, size*0.09),
                  brush=_br, brush_key=_bk)
            # Strahlen-Faecher (4 Strahlen, symmetrisch aufgefaechert)
            n_beams = 4
            spread = 1.2  # Gesamtwinkel in Rad
            base_angle = -1.5708  # nach oben zeigend
            painter.setPen(QPen(color, 1.5))
            for i in range(n_beams):
                a = base_angle - spread/2 + spread * i / max(1, n_beams - 1)
                ex = cos(a) * size * 0.75
                ey = sin(a) * size * 0.75
                beam_col = QColor(color)
                beam_col.setAlpha(max(60, intensity_alpha - i * 20))
                painter.setPen(QPen(beam_col, 1.5))
                painter.drawLine(QPointF(0, 0), QPointF(ex, ey))
            label_prefix = "LSR"

        elif "smoke" in ft or "hazer" in ft or "fog" in ft:
            # Smoke/Hazer/Fog: Maschinen-Box + Duese + Puff-Boegen
            from math import cos, sin, pi
            # Geraete-Box
            _form(painter, _kx, "rr", (-size*0.35, -size*0.25, size*0.7, size*0.5, 4, 4),
                  *_PB_1e1e28_555_15)
            # Duese oben
            _form(painter, _kx, "rr", (-size*0.08, -size*0.45, size*0.16, size*0.22, 2, 2),
                  *_PB_333_777_1)
            # Puff-Arcs (helle Boegen ueber der Duese)
            fog_col = QColor(color)
            fog_col.setAlpha(max(30, intensity_alpha // 2))
            painter.setPen(QPen(fog_col, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for i in range(1, 3):
                r_puff = size * (0.22 + i * 0.14)
                painter.drawArc(
                    QRectF(-r_puff, -size*0.55 - r_puff, r_puff*2, r_puff*2),
                    30 * 16, 120 * 16
                )
            label_prefix = "FOG"

        elif ft == "other":
            # FLA-4: echte Geräteklasse statt namenlosem Default. Das neutrale
            # Gehäuse entspricht dem dedizierten 3D-/Listen-Modell und behauptet
            # weder PAR noch Moving Head (QLC+ mappt Fan/Effect/Other hierhin).
            painter.setBrush(QBrush(QColor("#252833")))
            painter.setPen(QPen(QColor("#7d8494"), 1.5))
            painter.drawRoundedRect(
                QRectF(-size*0.46, -size*0.40, size*0.92, size*0.80), 4, 4)
            painter.setBrush(QBrush(QColor("#343947")))
            painter.drawRoundedRect(
                QRectF(-size*0.30, -size*0.50, size*0.60, size*0.12), 2, 2)
            # DMX-Statuspanel: `color` ist oben bereits mit der Intensitaet
            # gegen den Unlit-Farbton gemischt. Damit bleiben Farbe, Dimmer und
            # Blink-Phase wie beim frueheren Default-Quadrat direkt sichtbar.
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(color.lighter(145), 1))
            painter.drawRoundedRect(
                QRectF(-size*0.34, -size*0.27, size*0.68, size*0.54), 3, 3)
            painter.setFont(_schrift(12 * tscale, True))
            painter.setPen(color.lighter(185))
            painter.drawText(
                QRectF(-size*0.35, -size*0.32, size*0.70, size*0.64),
                Qt.AlignmentFlag.AlignCenter, "?")
            label_prefix = "OTHER"

        else:
            # Unbekannt: Quadrat
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(QColor("#666"), 1))
            painter.drawRect(QRectF(-size*0.4, -size*0.4, size*0.8, size*0.8))
            label_prefix = "?"

        # Label darunter (konstante Bildschirmgroesse, nicht abschneiden).
        # LOD 0 = Geraetename (ohne Namen "PREFIX Nummer"), LOD 1 = nur Kurz-Label
        # (Nummer, spart Breite bei Dichte),
        # LOD 2 = kein Label (Selektion/Hover bekommt vom Canvas immer LOD 0).
        if lod <= 1:
            painter.setPen(_C_LABEL)
            painter.setFont(_schrift(8 * tscale))
            text_rect = label_rect(size, tscale)
            if lod == 0:
                if ist_name and label:
                    _txt = label
                else:
                    _txt = (f"{label_prefix} {label}" if label else label_prefix)
            else:
                _txt = (label if label else label_prefix)
            painter.drawText(text_rect, _AL_LABEL, _txt)

        # Intensity-Wert oben — nur bei voller Detailstufe (sonst Text-Salat)
        _pct_w = 0.0
        if intensity > 0 and lod == 0:
            painter.setPen(_C_GOLD if intensity > 200 else _C_GRAU)
            painter.setFont(_schrift(7 * tscale))
            inten_pct = int(intensity / 255 * 100)
            _pct_txt = f"{inten_pct}%"
            _pct_w = _text_breite(7 * tscale, _pct_txt)
            painter.drawText(oben_rect(size, tscale), _AL_PROZENT, _pct_txt)

        # FX-Badge oben rechts (Geometrie + Schrift bildschirm-konstant) — nur LOD 0
        if effects and lod == 0:
            badge_rect = fx_badge_rect(size, tscale, _pct_w)
            _form(painter, _kx, "rr", (badge_rect.x(), badge_rect.y(), badge_rect.width(),
                                  badge_rect.height(), 3 * tscale, 3 * tscale),
                  brush=_B_FX[0], brush_key=_B_FX[1])
            painter.setPen(_C_FX_TEXT)
            painter.setFont(_schrift(6 * tscale, True))
            painter.drawText(badge_rect, _AL_MITTE,
                             f"FX{len(effects)}" if len(effects) > 1 else "FX")

        painter.restore()


# ── UI-64(g): Text-Geometrie rund um das Symbol ─────────────────────────────
# Die Ringe (Effekt 0.72, Auswahl 0.70, Gruppe 0.82 x size plus halbe
# Stiftbreite) liegen in Weltkoordinaten. Frueher sass das Label ab
# ``size*0.55`` — der gelbe Auswahlring lief mitten durch die Schrift — und das
# FX-Badge ab ``size*0.25`` rechts der Mitte, also ueber dem zentrierten
# „100%". Jetzt beginnen alle Texte ausserhalb des AEUSSERSTEN Rings, auch wenn
# er gerade nicht gezeichnet wird: so springt beim Anklicken nichts.

def ring_aussenradius(size: float) -> float:
    """Aeusserer Rand des groessten Rings (Gruppen-Highlight, Stift 4)."""
    return size * 0.82 + 2.0


def label_rect(size: float, tscale: float = 1.0) -> QRectF:
    """Rahmen des Labels unter dem Symbol (Text oben buendig darin)."""
    top = ring_aussenradius(size) + 2.0 * tscale
    return QRectF(-size, top, size * 2, 16 * tscale)


def oben_rect(size: float, tscale: float = 1.0) -> QRectF:
    """Rahmen des %-Schilds ueber dem Symbol (Text unten buendig darin)."""
    h = 12 * tscale
    bottom = -(ring_aussenradius(size) + 2.0 * tscale)
    return QRectF(-size, bottom - h, size * 2, h)


def fx_badge_rect(size: float, tscale: float = 1.0,
                  pct_breite: float = 0.0) -> QRectF:
    """FX-Badge auf Hoehe des %-Schilds, rechts NEBEN dessen Text.

    ``pct_breite`` = Breite des zentrierten %-Texts (0, wenn keiner da ist)."""
    bw, bh = 22 * tscale, 12 * tscale
    oben = oben_rect(size, tscale)
    x = max(size * 0.25, pct_breite / 2 + 3.0 * tscale)
    return QRectF(x, oben.bottom() - bh, bw, bh)


#: DEMO-9: laengere Geraetenamen werden fuer die 2D-Beschriftung gekuerzt —
#: der volle Name steht in der Info-Box und in der Geraeteliste.
BUEHNEN_NAME_MAX = 16


#: DEMO-9: eine Nummer am Namensende („… 3", „… 12/2") bleibt beim Kuerzen
#: stehen — an ihr unterscheidet man gleich benannte Geraete.
_END_NUMMER = re.compile(r"\s(\S{0,5}\d)$")

#: DEMO-9: so viel Luft (Bildschirm-px) braucht ein Name zusaetzlich zu seiner
#: Breite, damit er nicht in den Namen des naechsten Nachbarn laeuft.
BUEHNEN_LABEL_LUFT = 6.0


def _buehnen_name_kuerzen(name: str) -> str:
    """Auf ``BUEHNEN_NAME_MAX`` Zeichen kuerzen; eine Endnummer bleibt
    erhalten („Stairville MH-X50+ 3" -> „Stairville MH… 3")."""
    if len(name) <= BUEHNEN_NAME_MAX:
        return name
    m = _END_NUMMER.search(name)
    if m:
        ende = m.group(1)
        kopf = name[:BUEHNEN_NAME_MAX - 2 - len(ende)].rstrip()
        if kopf:
            return f"{kopf}… {ende}"
    return name[:BUEHNEN_NAME_MAX - 1].rstrip() + "…"


def buehnen_beschriftung(fixture, doppelt=frozenset()) -> tuple[str, bool]:
    """DEMO-9: Text unter dem Symbol der 2D-Buehne -> ``(text, ist_name)``.

    Bis hierher stand dort immer Typ-Kuerzel + Geraetenummer („MH 9",
    „PARBAR 13"), waehrend Geraeteliste, Gruppen und Info-Box den Namen aus dem
    Patch zeigen („Wash 1", „LED-Leiste"). Jetzt folgt die Buehne dem Namen; ein
    Geraet ohne Namen behaelt Kuerzel + Nummer — ebenso eines, dessen
    (gekuerzter) Name in ``doppelt`` steht, also auf der Buehne nicht
    eindeutig waere (Kopien per „Mit Offset kopieren" heissen gleich)."""
    name = " ".join(str(getattr(fixture, "label", "") or "").split())
    if not name:
        return f"{fixture.fid}", False
    name = _buehnen_name_kuerzen(name)
    if name in doppelt:
        return f"{fixture.fid}", False
    return name, True


def buehnen_beschriftungen(fixtures) -> dict:
    """DEMO-9: ``buehnen_beschriftung`` fuer alle Geraete eines Patches —
    {fid: (text, ist_name)}. Ein Name, der (nach dem Kuerzen) mehrfach
    vorkommt, faellt bei allen Traegern auf Kuerzel + Nummer zurück."""
    zaehler: dict = {}
    for f in fixtures:
        t, ist = buehnen_beschriftung(f)
        if ist:
            zaehler[t] = zaehler.get(t, 0) + 1
    doppelt = frozenset(t for t, n in zaehler.items() if n > 1)
    return {f.fid: buehnen_beschriftung(f, doppelt) for f in fixtures}


def buehnen_label_waehlen(sb: dict, lod: int, screen_gap: float) -> tuple[str, bool]:
    """DEMO-9: welches Label der Zeichner bekommt -> ``(label, ist_name)``.

    LOD 1 zeigt die Nummer. Bei LOD 0 steht der Name nur, wenn er samt
    ``BUEHNEN_LABEL_LUFT`` in den Bildschirm-Abstand zum naechsten Nachbarn
    passt (``sb["name_breite"]`` = Breite bei 8 pt) — sonst liefen benachbarte
    Namen ineinander (das Label wird nicht abgeschnitten); dann Kuerzel +
    Nummer wie frueher."""
    if lod == 1:
        return sb["fid_text"], False
    if sb["ist_name"] and sb.get("name_breite", 0.0) + BUEHNEN_LABEL_LUFT > screen_gap:
        return sb["fid_text"], False
    return sb["label"], sb["ist_name"]


def abstaende_unter(positionen: dict, fids) -> dict:
    """VIZ-116 (6): Welt-Abstand jedes Geraets in ``fids`` zum naechsten
    ANDEREN Geraet aus ``fids`` -> {fid: abstand}; ohne Partner 1e9.

    Ausgewaehlte/hervorgehobene Geraete zeigen immer ihr volles Label. Liegen
    zwei davon dicht beieinander (Rahmen ueber eine Reihe, Spider auf einem
    PAR), liefen ihre Namen ineinander („SPIDER14 1" ueber „ZQ01424 1"). Der
    Abstand zu den uebrigen Nachbarn zaehlt hier bewusst nicht: die zeigen
    nur die kurze Nummer oder gar nichts."""
    pts = [(f, positionen[f]) for f in fids if f in positionen]
    out: dict = {}
    for fid, (x, y) in pts:
        best = 1e9
        for ofid, (ox, oy) in pts:
            if ofid == fid:
                continue
            d = ((x - ox) ** 2 + (y - oy) ** 2) ** 0.5
            if d < best:
                best = d
        out[fid] = best
    return out


def _lod_for_screen_gap(screen_gap: float) -> int:
    """UI-26/QOL: Bildschirm-Abstand zum naechsten Nachbarn -> Label-Detailgrad.
    0 = volles Label + Intensity% + FX-Badge, 1 = nur Kurz-Label, 2 = kein Text.
    Reine Schwellenfunktion (kein Qt) -> trivial unit-testbar. Schwellen so, dass
    das ~72 px breite Label-Rect erst faellt, wenn Nachbarn wirklich zu nah sind."""
    if screen_gap >= 48.0:
        return 0
    if screen_gap >= 22.0:
        return 1
    return 2


def _positionen_melden(fids) -> None:
    """VIZ-106: „die Weltposition dieser Geraete hat sich geaendert“ — an alle,
    die sie zeigen. Traegt die Geraete mit, damit eine offene 3D-Seite genau
    die nachzieht (``VisualizerBridge._on_live_view_changed``); ohne Geraete
    heisst dasselbe Ereignis nur „Layout geaendert“ (Zoom, Raster).

    Bewusst eine Modul-Funktion: der Rueckgaengig-Schritt ruft sie spaeter
    wieder und darf dafuer keine Ansicht festhalten."""
    try:
        from src.core.sync import get_sync, SyncEvent
        get_sync().emit(SyncEvent.LIVE_VIEW_CHANGED,
                        {"positionen": [int(f) for f in fids]})
    except Exception as e:
        print(f"[live_view] Positionen melden: {e}")


def _grid_positions(n: int, world_w: float, world_h: float,
                    min_step: float = 90.0,
                    margin: float = 60.0) -> list[tuple[float, float]]:
    """QOL-01: n Fixtures ohne gespeicherte Position in ein zeilenweises Raster
    INNERHALB der Welt legen (frueher ein dicht gedraengter Halbkreis -> beim ersten
    Start unlesbarer Label-Salat). Normalfall: Schrittweite ``min_step`` (>= Label-
    Breite ~72 px) -> bei Zoom 1.0 sind alle Labels frei. Passen bei ``min_step``
    nicht alle Zeilen in ``world_h`` (sehr grosse Rigs), wird die Schrittweite so
    geschrumpft, dass ALLE Fixtures im sichtbaren, fix-grossen Canvas
    ``[margin, world-margin]`` bleiben (die dann dichteren Labels uebernimmt das
    LOD-System) — statt sie wie zuvor unbegrenzt ueber ``world_h`` hinaus
    off-canvas/unerreichbar wachsen zu lassen. Reine Funktion -> testbar."""
    if n <= 0:
        return []
    usable_w = max(1.0, world_w - 2.0 * margin)
    usable_h = max(1.0, world_h - 2.0 * margin)
    cols = max(1, min(n, int(usable_w // min_step) or 1))
    rows = (n + cols - 1) // cols
    step_x = step_y = min_step
    if rows > 1 and (rows - 1) * step_y > usable_h:
        # Zeilen sprengen die Hoehe -> flaechenfuellendes Raster, das sicher passt.
        from math import sqrt, ceil
        cols = max(1, min(n, int(ceil(sqrt(n * usable_w / usable_h)))))
        rows = (n + cols - 1) // cols
        step_x = usable_w / (cols - 1) if cols > 1 else 0.0
        step_y = usable_h / (rows - 1) if rows > 1 else 0.0
    out: list[tuple[float, float]] = []
    for i in range(n):
        r, c = divmod(i, cols)
        out.append((margin + c * step_x, margin + r * step_y))
    return out


def _plaetze_neben_rig(n: int, belegt: list, world_w: float, world_h: float,
                       step: float = 90.0, margin: float = 60.0
                       ) -> list[tuple[float, float]]:
    """VIZ-116: n neue Geraete neben ein bestehendes Rig legen — eine Reihe,
    mittig unter dessen Mitte, eine Schrittweite unter dem untersten Geraet.
    Ist dort kein Platz mehr (Weltrand), rutscht die Reihe nach oben, bis kein
    Platz ein vorhandenes Geraet trifft. Alles bleibt innerhalb
    ``[margin, world-margin]``. Reine Funktion -> testbar."""
    if n <= 0:
        return []
    if not belegt:
        return _grid_positions(n, world_w, world_h, step, margin)
    xs = [float(p[0]) for p in belegt]
    ys = [float(p[1]) for p in belegt]
    usable_w = max(1.0, world_w - 2.0 * margin)
    cols = max(1, min(n, int(usable_w // step) + 1))
    mitte = (min(xs) + max(xs)) / 2.0

    def reihe(y0: float) -> list[tuple[float, float]]:
        out = []
        for i in range(n):
            r, c = divmod(i, cols)
            im = min(cols, n - r * cols)
            x = mitte + (c - (im - 1) / 2.0) * step
            x = max(margin, min(world_w - margin, x))
            y = max(margin, min(world_h - margin, y0 + r * step))
            out.append((x, y))
        return out

    def frei(pl) -> bool:
        return all(abs(px - bx) >= step / 2 or abs(py - by) >= step / 2
                   for px, py in pl for bx, by in zip(xs, ys))

    y0 = max(ys) + step
    for _ in range(int(world_h // step) + 2):
        kandidat = reihe(y0)
        if frei(kandidat):
            return kandidat
        y0 -= step
        if y0 < margin:
            break
    return _grid_positions(n, world_w, world_h, step, margin)


def _compute_fit_zoom(bbox_w: float, bbox_h: float, view_w: float, view_h: float,
                      margin: float = 1.3, lo: float = 0.25, hi: float = 4.0) -> float:
    """QOL-05: Zoom, der ein ``bbox_w × bbox_h`` (Welt-px) grosses Fixture-Rechteck
    in ein ``view_w × view_h`` Sichtfeld einpasst (mit etwas Rand), geklemmt auf
    ``[lo, hi]``. Reine Funktion — die 2D-Ansicht zoomt damit beim Laden so, dass
    ein kompaktes (aus 3D projiziertes) Rig die Flaeche fuellt statt zu klumpen."""
    bw = max(1.0, float(bbox_w)) * max(1.0, margin)
    bh = max(1.0, float(bbox_h)) * max(1.0, margin)
    z = min(max(1.0, view_w) / bw, max(1.0, view_h) / bh)
    return max(lo, min(hi, z))


# ── Stage-Canvas ──────────────────────────────────────────────────────────────

#: UI-117 (Touch-Audit D-07): Mindest-Trefferradius eines Geraets in
#: Bildschirm-Pixeln — unabhaengig vom Zoom (6,4 mm bei 96 dpi).
TREFFER_MIN_PX = 24.0


class StageCanvas(QWidget):
    """Zeichnet die Stage von oben mit allen Fixtures."""

    fixture_clicked = Signal(int)   # fid
    selection_changed = Signal()    # Auswahl geaendert (Phase 7b)
    zoom_requested = Signal(int)    # Strg+Mausrad -> gewuenschter Zoom in %
    context_menu_requested = Signal(int, object)  # (fid|-1, global QPoint)
    einpassen_requested = Signal()  # UI-117: Doppeltippen ins Leere = Einpassen

    # Takt der 2D-Vorschau. Sie zeichnet Raster, Fixtures und Overlays komplett
    # in Python/QPainter; 50 ms (20 FPS) belegten auf dem Linux-Zielrechner
    # schon im Leerlauf einen grossen Teil eines CPU-Kerns. 100 ms sind fuer die
    # Vorschau fluessig genug — DMX-Ausgabe und Playback haben ihren EIGENEN
    # Takt und sind davon nicht betroffen. Eine Zahl, beide Startstellen:
    # wer die Vorschau wieder fluessiger will, aendert nur diese Konstante.
    RENDER_INTERVAL_MS = 100

    def __init__(self, parent=None):
        super().__init__(parent)

        # Welt-Groesse und Raster aus Prefs laden
        lv_prefs = _load_prefs().get("live_view", {})
        self.world_w: int = int(lv_prefs.get("world_w", 1200))
        self.world_h: int = int(lv_prefs.get("world_h", 800))
        self.grid_size: int = int(lv_prefs.get("grid_size", 50))
        self.snap_enabled: bool = bool(lv_prefs.get("snap", True))
        self.grid_visible: bool = bool(lv_prefs.get("grid_visible", True))
        self.zoom: float = max(0.25, min(4.0, float(lv_prefs.get("zoom", 1.0))))

        self._apply_canvas_size()
        self.setStyleSheet("background:#0d1117;")
        # VIZ-70: paintEvent deckt die ganze Flaeche selbst deckend ab
        # (Hintergrund-Pixmap bzw. fillRect ueber die Welt, Canvas = Welt x Zoom)
        # -> Qt muss den Stylesheet-Hintergrund vorher nicht extra fuellen.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAcceptDrops(True)
        # Fokus annehmen, damit Tastatur (Esc = Auswahl leeren) ankommt
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._state = get_state()
        # Fixture-Positionen (fid -> (x, y) in Welt-Koordinaten)
        self._positions: dict[int, tuple[float, float]] = {}
        # QOL/UI-26: Nachbar-Abstand (Welt-px) je Fixture fuer die LOD-Label-Wahl;
        # in _load_positions() UND _notify_layout_changed() (nach Drag/place_fixture)
        # neu berechnet -> bleibt nach jeder Positions-Aenderung konsistent.
        self._nn_gap: dict[int, float] = {}
        # Icon-Groesse per Pref justierbar (Davids "kleiner skalieren"-Wunsch als
        # Self-Service); Default moderat 30 -> MH-Kopf (size*0.4) bleibt erkennbar.
        self._fixture_size: float = float(lv_prefs.get("fixture_size", 30.0))
        self._selected_fids: list[int] = []
        # FM-51 C: Geraete, die NUR ueber Weiss-Segmente gewaehlt sind ("1:w3").
        # Reine ANZEIGE (Ring) — bewusst getrennt von ``_selected_fids``, denn
        # die Canvas-Auswahl wird bei Klick/Gummiband/„Gruppe aus Auswahl"
        # zurueckgeschrieben und machte das Segment sonst zum ganzen Geraet.
        self._teil_fids: set[int] = set()
        self._drag_fid: int | None = None
        self._drag_offset: QPointF = QPointF()
        # Drag-Schwelle: ein reiner Klick (ohne Bewegung) darf das Fixture weder
        # ans Raster snappen noch die Show als "geaendert" markieren.
        self._drag_press: QPointF = QPointF()
        self._drag_moved: bool = False
        # UI-115 (Touch-Audit D-02): am Finger verschiebt ein Zug ein Geraet
        # erst nach langem Druck — ein Wisch, der auf einem Geraet beginnt,
        # versetzt es nicht mehr. Die Maus zieht sofort wie bisher.
        # UI-117 (D-01): ein sofortiger Wisch verschiebt stattdessen die
        # Ansicht (den Bildlauf drumherum) — auf einem Geraet wie im Leeren.
        self._finger = FingerHalten(self, scrollen=True)
        # UI-117 (D-01): am Finger wartet der Auswahlrahmen auf langen Druck
        # (``_band_wartet``); Tippen ins Leere leert die Auswahl erst beim
        # Loslassen. Zwei Finger: Pinch-Zoom (``_pinch``), der Rest des Drucks
        # bis zum Loslassen zaehlt nicht (``_sperre_bis_los``).
        self._band_wartet: bool = False
        self._band_bewegt: bool = False
        self._band_glob: QPointF = QPointF()
        self._pinch: tuple | None = None
        self._pinch_mitte: QPointF = QPointF()
        self._sperre_bis_los: bool = False
        # UI-117 Nachbesserung: Fingerdruck auf ein Geraet (fid, Weltlage,
        # Umschalt) wartet auf Tippen oder langen Druck — ein Wisch waehlt nicht.
        self._geraet_wartet: tuple | None = None
        self._geraet_timer = QTimer(self)
        self._geraet_timer.setSingleShot(True)
        self._geraet_timer.timeout.connect(self._geraet_lang)

        # Gruppen-Hervorhebung (Phase 7a)
        self._highlight_fids: set[int] = set()

        # Rubber-Band + Multi-Drag (Phase 7b)
        self._band_origin: QPointF | None = None
        self._band_rect: QRectF | None = None
        self._multi_drag_start: dict[int, tuple] | None = None
        self._multi_mouse_start: QPointF | None = None
        self._multi_moved: bool = False
        # VIZ-106: True, solange diese Ansicht selbst eine Aenderung meldet —
        # ihre eigene Meldung ist kein Anlass, Positionen nachzuziehen.
        self._meldet_selbst: bool = False
        # ... und True, wenn waehrend eines Drags eine fremde Meldung kam.
        self._nachziehen_offen: bool = False

        # Touch-Mehrfachauswahl-Modus: Antippen toggelt die Auswahl (kein Shift noetig)
        self._multi_select_mode: bool = False

        # Positionen aus der Show laden (eigener 2D-Store, Migration aus 3D-Viz)
        self._load_positions()

        # VIZ-70: Zustand fuer gedrosseltes Neuzeichnen und den Hintergrund-Cache.
        # ``_paint_sig`` = Signatur der angezeigten Werte beim letzten Takt,
        # ``_animiert`` = das letzte Bild hatte Pulsringe/Strobe-Blinken (dann
        # aendert sich das Bild auch ohne neue Werte und jeder Takt zeichnet).
        self._paint_sig: tuple | None = None
        self._animiert: bool = True
        self._takte_ohne_paint: int = 0
        self._bg_pixmap = None
        self._bg_key: tuple | None = None
        # UI-86: Ausschnitt (Widget-Koordinaten), den das Cache-Bild abdeckt.
        self._bg_rect: QRect | None = None
        # UI-88: Zwischenbild in Geraetepixeln (siehe _zwischenbild).
        self._zb: QImage | None = None
        # UI-86: gemessene Zeichenzeit -> Abstand der Takt-Bilder (siehe
        # _bild_abstand_s). Die Uhr ist austauschbar, damit Tests ohne Warten
        # und ohne echte Zeichenlast rechnen koennen.
        self._uhr = time.perf_counter
        self._zeichenzeiten: deque = deque(maxlen=self.ZEICHENZEIT_PROBEN)
        self._naechstes_bild: float = 0.0
        self._strobe_bild: int = 0     # VIZ-104: Zaehler der Takt-Bilder
        self._takt_bild_offen: bool = False     # UI-135: Takt-Bild angefordert, noch nicht gezeichnet
        # VIZ-78: Geraete-Steckbriefe (siehe _steckbrief).
        self._steckbriefe: dict = {}
        # DEMO-9: {fid: (Patch-Label, (text, ist_name))} — siehe _beschriftung_fuer.
        self._beschriftungen: dict | None = None
        self._tick_fp: dict | None = None
        # Nullpunkt der Steckbrief-Uhr; ``_sb_uhr`` = Sekunden seither (je Bild
        # einmal gesetzt), ``_sb_rest`` = wie viele das laufende Bild noch
        # auffrischen darf (UI-88).
        self._steckbrief_zeit: float = time.monotonic()
        self._sb_uhr: float = 0.0
        self._sb_rest: int = 1 << 30

        # Live-Update: der Takt fragt erst, ob sich ueberhaupt etwas zeigt
        # (siehe _on_render_tick), statt blind update() zu rufen.
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(self._on_render_tick)
        self._update_timer.start(self.RENDER_INTERVAL_MS)

        # Bei Show-Load / Refresh die Positionen neu laden
        try:
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            # QA-97: an die Widget-Lebenszeit gebunden. Mit plain subscribe()
            # lief der Abonnent einer abgebauten Ansicht beim naechsten
            # Show-Laden weiter und schrieb noch Positionen in den State.
            sync.subscribe_widget(SyncEvent.SHOW_LOADED, self,
                                  lambda *_: self._reload_positions_safe())
            sync.subscribe_widget(SyncEvent.REFRESH_ALL, self,
                                  lambda *_: self._reload_positions_safe())
            # VIZ-70: Patch-/Profil-Aenderung (Umadressieren, Mode, Bereiche,
            # Invert …) -> beim naechsten Takt sofort neu zeichnen, nicht erst
            # nach dem Sicherheitsnetz. An die Widget-Lebenszeit gebunden.
            sync.subscribe_widget(SyncEvent.PATCH_CHANGED, self,
                                  weak_slot(self._patch_geaendert))
            # VIZ-106: Verschieben im 3D und jedes Rueckgaengig melden dieses
            # Ereignis — die 2D-Ansicht las ihre Positionen sonst nur beim Laden.
            sync.subscribe_widget(SyncEvent.LIVE_VIEW_CHANGED, self,
                                  weak_slot(self._positionen_nachziehen))
        except Exception as e:
            print(f"[live_view] sync subscribe error: {e}")

    # ── Highlight (Gruppen-Hervorhebung) ─────────────────────────────────────

    def set_highlight(self, fids: set[int]) -> None:
        """Setzt die Menge der hervorgehobenen Fixtures (Gruppen-Highlight, cyan Ring)."""
        self._highlight_fids = set(fids)
        self.update()

    def set_selection(self, fids) -> None:
        """P2: Auswahl von aussen setzen (linke Liste → Canvas-Highlight).
        Bewusst OHNE selection_changed-Emit — der Aufrufer pflegt den globalen
        State selbst (sonst Ping-Pong zwischen Liste und Canvas)."""
        self._selected_fids = list(fids)
        self.update()

    def _teil_auswahl_entfernen(self, fid: int) -> None:
        """Nimmt die Weiss-Segment-Zellen von ``fid`` aus der globalen Auswahl."""
        try:
            from src.core.group_cells import ACHSE_WEISS, parse_zelle
            st = get_state()
            rest = []
            for z in st.get_selected_cells():
                zf, achse, _idx = parse_zelle(z)
                if zf is not None and int(zf) == int(fid) and achse == ACHSE_WEISS:
                    continue
                rest.append(z)
            self._teil_fids.discard(int(fid))
            st.set_selected_cells(rest)
        except Exception as e:
            print(f"[live_view] Teil-Auswahl entfernen: {e}")

    def set_teil_markierung(self, fids) -> None:
        """FM-51 C: nur ueber Weiss-Segmente gewaehlte Geraete markieren (Ring),
        ohne sie in die Canvas-Auswahl aufzunehmen."""
        self._teil_fids = {int(f) for f in (fids or ())}
        self.update()

    # ── Canvas-Groesse (Welt × Zoom) ─────────────────────────────────────────

    def _apply_canvas_size(self) -> None:
        """Berechnet Canvas-Groesse aus Welt-Groesse mal Zoom und setzt setFixedSize."""
        self.setFixedSize(int(self.world_w * self.zoom), int(self.world_h * self.zoom))

    def set_zoom(self, z: float) -> None:
        """Setzt neuen Zoom-Faktor (geklemmt auf [0.25, 4.0])."""
        self.zoom = max(0.25, min(4.0, float(z)))
        self._apply_canvas_size()
        self.update()

    def set_active(self, on: bool) -> None:
        """Startet/stoppt den 20-FPS-Render-Timer — pausiert, wenn die Live View
        nicht der sichtbare Tab ist (spart CPU im Hintergrund)."""
        try:
            if on:
                # Nach dem Wiedereinblenden sofort ein frisches Bild.
                self._paint_sig = None
                self._naechstes_bild = 0.0
                if not self._update_timer.isActive():
                    self._update_timer.start(self.RENDER_INTERVAL_MS)
            else:
                self._update_timer.stop()
        except (RuntimeError, AttributeError):
            pass

    # ── VIZ-70: gedrosseltes Neuzeichnen ─────────────────────────────────────
    # Gemessen am Windows-Rig (Extremfall, 2D-Buehne sichtbar, 3D-Fenster
    # offen): ~65 % des Hauptthreads in paintEvent/draw — und genau dort setzt
    # QtWebEngine auch das 3D-Bild zusammen (3,6 FPS statt 57,7). Der Takt
    # zeichnet deshalb nur noch, wenn (1) die Flaeche ueberhaupt zu sehen ist
    # und (2) sich die angezeigten Werte geaendert haben oder das Bild animiert
    # ist. Hoechstens ein Bild je RENDER_INTERVAL_MS bleibt die Obergrenze.

    # Sicherheitsnetz: spaetestens nach so vielen Takten ohne Bild wird doch
    # gezeichnet (~1 s) — fuer Aenderungen, die die Signatur nicht sieht
    # (z. B. umbenanntes Geraet ohne Patch-Event).
    MAX_TAKTE_OHNE_PAINT = 10

    def _darf_zeichnen(self) -> bool:
        """Ist die Buehnenflaeche gerade irgendwo zu sehen?"""
        try:
            if not self.isVisible():
                return False
            win = self.window()
            if win is not None and win.isMinimized():
                return False
            if self.visibleRegion().isEmpty():
                return False
        except RuntimeError:
            return False
        return True

    def _anzeige_signatur(self) -> tuple | None:
        """Billige Signatur von allem, was paintEvent aus dem State liest:
        Rohwerte der Universen, laufende Funktionen (Effekt-Badges/Strobe),
        Programmer-Belegung (Badge „Programmer") und gepatchte Geraete.
        ``None`` = nicht ermittelbar -> immer zeichnen (altes Verhalten)."""
        try:
            st = self._state
            om = getattr(st, "output_manager", None)
            # WYSIWYG: dieselbe Quelle wie _wert_leser (Display-Frame, sonst
            # Rohpuffer) — sonst loest ein Blackout kein Neuzeichnen aus.
            unis = tuple(
                (u, bytes(self._display_frame(om, u) or uni.get_all()))
                for u, uni in sorted(st.universes.items()))
            running = tuple(st.function_manager.running_ids())
            with st._prog_lock:
                prog = frozenset(f for f, v in st.programmer.items() if v)
            fids = tuple(self._patch_fingerabdruck(f)
                         for f in st.get_patched_fixtures())
        except Exception:
            return None
        return (unis, running, prog, fids)

    # Alles am gepatchten Geraet, was das 2D-Bild bestimmt (Adresse, Profil/
    # Mode, Typ, Label, Pan/Tilt-Bereich, Nullpunkte, Einmess-Versatz,
    # Invert/Swap). Fehlt ein Feld, steht None — die Signatur bleibt billig.
    _PATCH_FELDER = ("universe", "address", "fixture_profile_id", "mode_name",
                     "channel_count", "fixture_type", "label",
                     "pan_range_deg", "tilt_range_deg", "pan_zero_dmx",
                     "tilt_zero_dmx", "aim_offset_pan", "aim_offset_tilt",
                     "invert_pan", "invert_tilt", "swap_pan_tilt",
                     # get_channels_for_patched schluesselt auch danach
                     "spider_dual_tilt")
    _PATCH_FELDER_MENGE = frozenset(("fid",) + _PATCH_FELDER)

    @classmethod
    def _patch_fingerabdruck(cls, f) -> tuple:
        # UI-90: die Felder sind ORM-Spalten (``PatchedFixture``). ``getattr``
        # geht je Feld durch den SQLAlchemy-Deskriptor — 17 Felder × 80 Geraete
        # in jedem Takt kosteten so ~2 ms je Bild (gemessen bei 250 %). Geladene
        # Spaltenwerte stehen im ``__dict__`` der Instanz; dasselbe Ergebnis
        # ohne Deskriptor. Objekte ohne ``__dict__`` (Attrappen mit ``__slots__``)
        # gehen den alten Weg.
        # UI-109: ebenso ein (auch nur teilweise) VERFALLENES Objekt (nach
        # ``commit``/``expire``) — ihm fehlen Spalten im ``__dict__``, und
        # ``dict.get`` lieferte still ``None``: ein geaenderter Patch fiel dem
        # Abdruck nicht auf. Der Deskriptor laedt dann nach.
        d = getattr(f, "__dict__", None)
        if (d is None or "_sa_instance_state" not in d
                or not cls._PATCH_FELDER_MENGE <= d.keys()):
            return (f.fid,) + tuple(getattr(f, k, None) for k in cls._PATCH_FELDER)
        return (d["fid"],) + tuple(d[k] for k in cls._PATCH_FELDER)

    def _patch_geaendert(self, *_a) -> None:
        self._paint_sig = None
        self._steckbriefe.clear()
        self._beschriftungen = None

    # ── UI-86: Bildrate aus der gemessenen Zeichenzeit ───────────────────────
    # Bei hoher Pixeldichte (200 % Skalierung) kostete ein Bild der 2D-Ansicht
    # ~58 ms im UI-Thread; bei 10 Bildern/s blieb fuer Bedienung und 3D-Fenster
    # kaum etwas uebrig. Der Takt zeichnet deshalb hoechstens so oft, dass die
    # Zeichenzeit rund MAX_UI_ANTEIL des UI-Threads belegt. Die Regel haengt
    # nur an der GEMESSENEN Zeit, nicht an Rechner oder Pixeldichte: wer
    # schnell zeichnet (<= RENDER_INTERVAL_MS * MAX_UI_ANTEIL = 25 ms), behaelt
    # die volle Rate. Bedienung (Auswahl, Ziehen, Zoom) ruft update() direkt
    # und wird nie gebremst.
    MAX_UI_ANTEIL = 0.25            # <= 0 schaltet die Regel ab
    MAX_BILD_ABSTAND_S = 1.0        # nie seltener als ein Bild je Sekunde
    ZEICHENZEIT_PROBEN = 5          # Median darueber: ein Ausreisser bremst nicht
    # Erst ab so vielen Proben wird gebremst. Das allererste Bild ist oft das
    # teuerste (Cache-Aufbau, Schriften); als einzige Probe waere es zugleich
    # der Median und hielte den Takt bis zum naechsten Bild zurueck.
    ZEICHENZEIT_MIN_PROBEN = 3

    def _zeichenzeit_s(self) -> float:
        """Typische Dauer eines vollen Bildes (Median der letzten Proben)."""
        proben = sorted(self._zeichenzeiten)
        if len(proben) < self.ZEICHENZEIT_MIN_PROBEN:
            return 0.0
        return proben[(len(proben) - 1) // 2]

    # ── UI-130: schnellerer Takt, solange ein Strobe blinkt ─────────────────
    # Bei 7-8 Bildern/s (Takt 100 ms + Budget 0,25, gemessen 250 %, 80 Geraete,
    # ~34 ms je Bild) zeigte die 2D-Ansicht jeden Strobe ab 5 Hz als dasselbe
    # langsame Blinken (~2-2,5 Blitze/s, VIZ-104). Solange ein Geraet sichtbar
    # blinkt, gelten deshalb STROBE_TAKT_MS und STROBE_UI_ANTEIL. Ein Drittel,
    # nicht mehr: das Budget misst nur paintEvent, ein volles Bild samt Ausgabe
    # ans Fenster kostet mehr - nach einmal geoeffnetem 3D-Fenster ~60 statt
    # ~40 ms. Gemessen in der echten App (68 blinkende Geraete): 0,40 ergab
    # 10-12 Bilder/s, aber nach dem 3D-Fenster einen Anteil von 0,62; 0,33
    # ergibt 8 Bilder/s (bisher 5-6) bei 0,30-0,37. NICHT bei sichtbarem
    # 3D-Fenster: das setzt sein Bild im selben UI-Thread zusammen (VIZ-70)
    # und zeigt den Strobe selbst.
    STROBE_TAKT_MS = 50
    STROBE_UI_ANTEIL = 0.33
    STROBE_NACHLAUF_S = 1.0         # so lange nach dem letzten blinkenden Geraet
    STROBE_NACHLAUF_MAX_S = 5.0     # Deckel fuer langsame Blink-Effekte, s. u.
    DREID_PRUEF_S = 0.25            # so lange gilt die Antwort "3D-Fenster offen?"

    @staticmethod
    def _leuchtet(color: QColor, intensity: int) -> bool:
        """Zeichnet dieses Bild das Geraet hell? Massgeblich ist, was die
        Ansicht zeigt (Display-Frame: nach Blackout, Grand Master, NOT-AUS):
        Helligkeit 0 oder Farbe Schwarz (Geraet ohne Dimmer) ist dunkel."""
        return intensity > 0 and (color.red() > 0 or color.green() > 0
                                  or color.blue() > 0)

    def _strobe_gesehen(self, freq_hz: float = 0.0) -> None:
        """Ein Geraet blinkt in diesem Bild UND leuchtet sichtbar. Nur dann
        lohnt der schnellere Takt: ein Strobe-Wert bei Helligkeit 0 (Blackout,
        geparkter Strobe-Kanal) zeigt nichts und zaehlt nicht. Ein Blink-Effekt
        auf dem Dimmer ist die halbe Periode dunkel - der Nachlauf reicht
        deshalb mindestens eine Periode weit (``freq_hz``), sonst spraenge der
        Takt bei langsamen Effekten je Periode hin und her."""
        jetzt = self._uhr()
        bis = getattr(self, "_strobe_bis", None)
        if bis is None or not 0.0 <= bis - jetzt <= self.STROBE_NACHLAUF_MAX_S:
            self._strobe_takt_merk = None       # UI-135: ein neuer Strobe rechnet neu
        halt = self.STROBE_NACHLAUF_S
        if freq_hz > 0.0:
            halt = max(halt, min(1.0 / freq_hz, self.STROBE_NACHLAUF_MAX_S))
        self._strobe_bis = jetzt + halt

    def _3d_fenster_sichtbar(self) -> bool:
        """Gemerkt fuer DREID_PRUEF_S. Gefragt wird je blinkendem Geraet und
        Bild (``_blink_an`` -> ``_strobe_bildrate`` -> ``_takt_ms``/
        ``_ui_anteil``), gesucht ueber alle Top-Level-Fenster: ungemerkt
        kostete das bei 68 blinkenden Geraeten (echte App, 250 %) ein Bild
        70-95 statt ~40 ms."""
        jetzt = self._uhr()
        merk = getattr(self, "_dreid_merk", None)
        if merk is None or not 0.0 <= jetzt - merk[0] < self.DREID_PRUEF_S:
            merk = (jetzt, self._3d_fenster_suchen())
            self._dreid_merk = merk
        return merk[1]

    @staticmethod
    def _3d_fenster_suchen() -> bool:
        try:
            from PySide6.QtWidgets import QApplication
            for w in QApplication.topLevelWidgets():
                if (type(w).__name__ == "VisualizerWindow" and w.isVisible()
                        and not w.isMinimized()):
                    return True
        except Exception:
            pass
        return False

    def _strobe_takt_aktiv(self) -> bool:
        bis = getattr(self, "_strobe_bis", None)
        # Untergrenze: eine zurueckgestellte Uhr haelt den Takt nicht fest.
        if bis is None or not 0.0 <= bis - self._uhr() <= self.STROBE_NACHLAUF_MAX_S:
            return False
        return not self._3d_fenster_sichtbar()

    # ── UI-135: im Strobe-Takt IST der Zeitgeber der Budget-Abstand ──────────
    # Befund (B am echten Bildschirm, 15.11.2026): Strobe 1x gleichmaessig,
    # 2x/4x unregelmaessig. Geblitzt wird in ganzen Takt-Bildern (VIZ-104) -
    # die Bilder selbst kamen aber ungleichmaessig: der Zeitgeber feuerte fest
    # alle STROBE_TAKT_MS, und das Budget liess nur jedes zweite oder dritte
    # Feuern zeichnen. Gemessen (16.11., Windows x64, 250 %, 68 blinkende
    # Geraete): Bildabstaende rund 63 und 125 ms im Wechsel (der grobe
    # Windows-Zeitgeber rastet auf 15,6 ms), Blitzabstand bei 3 Bildern je
    # Blitz 239-315 ms. Jetzt stellt sich der Zeitgeber selbst auf den
    # Budget-Abstand (Zeichenzeit / STROBE_UI_ANTEIL, mindestens
    # STROBE_TAKT_MS), als GENAUER Zeitgeber, und jedes Feuern zeichnet. Die
    # Hysterese haelt den Takt bei kleinen Schwankungen der Zeichenzeit fest -
    # sonst spraenge die Blitzperiode (ganze Bilder aus Bildrate / Frequenz).
    STROBE_TAKT_HYSTERESE = 0.15
    # ... und nur, wenn die Abweichung so viele Feuern hintereinander anhaelt.
    # Gemessen (16.11.): eine kurze Stoerung (einige langsame Bilder, UI-Thread
    # belegt) hob den Takt sonst an und gleich wieder ab - zwei Spruenge der
    # Blitzphase fuer nichts, und danach ein leicht anderer Takt (85, 81, 88 ms
    # in aufeinanderfolgenden Messfenstern bei gleicher Lage).
    STROBE_TAKT_GEDULD = 8

    def _strobe_takt_roh(self, bisher: int | None = None) -> int:
        """Budget-Abstand in ms aus der gemessenen Zeichenzeit. Mit ``bisher``
        gilt die Hysterese: kleine Abweichungen geben ``bisher`` zurueck."""
        if self.STROBE_UI_ANTEIL <= 0:
            return self.STROBE_TAKT_MS
        return _strobe_takt_ms(self._zeichenzeit_s() * 1000.0, bisher,
                               basis_ms=self.STROBE_TAKT_MS,
                               anteil=self.STROBE_UI_ANTEIL,
                               hysterese=self.STROBE_TAKT_HYSTERESE,
                               deckel_ms=int(self.MAX_BILD_ABSTAND_S * 1000))

    def _strobe_takt_nachfuehren(self) -> None:
        """Einmal je Feuern: den gemerkten Strobe-Takt nur bei deutlicher UND
        anhaltender Aenderung der Zeichenzeit neu setzen."""
        if not self._strobe_takt_aktiv():
            self._strobe_takt_merk = None
            self._strobe_takt_abweichung = 0
            return
        merk = getattr(self, "_strobe_takt_merk", None)
        neu = self._strobe_takt_roh(merk)
        if merk is None:
            self._strobe_takt_merk = neu
            self._strobe_takt_abweichung = 0
        elif neu != merk:
            n = getattr(self, "_strobe_takt_abweichung", 0) + 1
            if n >= self.STROBE_TAKT_GEDULD:
                self._strobe_takt_merk, n = neu, 0
            self._strobe_takt_abweichung = n
        else:
            self._strobe_takt_abweichung = 0

    def _takt_ms(self) -> int:
        if not self._strobe_takt_aktiv():
            self._strobe_takt_merk = None
            return self.RENDER_INTERVAL_MS
        merk = getattr(self, "_strobe_takt_merk", None)
        if merk is None:
            merk = self._strobe_takt_merk = self._strobe_takt_roh()
        return merk

    def _ui_anteil(self) -> float:
        return self.STROBE_UI_ANTEIL if self._strobe_takt_aktiv() else self.MAX_UI_ANTEIL

    def _bild_abstand_s(self) -> float:
        """Mindestabstand zweier Takt-Bilder; 0 = volle Rate (jeder Takt)."""
        if self._strobe_takt_aktiv():
            return 0.0          # UI-135: der Zeitgeber haelt das Budget selbst
        anteil = self._ui_anteil()
        if anteil <= 0:
            return 0.0
        abstand = self._zeichenzeit_s() / anteil
        if abstand <= self._takt_ms() / 1000.0:
            return 0.0
        return min(abstand, self.MAX_BILD_ABSTAND_S)

    def _bild_im_budget(self, jetzt: float) -> bool:
        """Darf dieser Takt zeichnen? Halber Takt Toleranz, weil der Timer nur
        im Raster von RENDER_INTERVAL_MS feuert; _bild_verbucht gleicht das
        aus, sodass der MITTLERE Abstand stimmt."""
        if self._bild_abstand_s() <= 0.0:
            return True
        return jetzt >= self._naechstes_bild - self._takt_ms() / 2000.0

    def _bild_verbucht(self, jetzt: float) -> None:
        abstand = self._bild_abstand_s()
        if abstand <= 0.0:
            self._naechstes_bild = 0.0
            return
        halb = self._takt_ms() / 2000.0
        # Nach einer Pause kein Guthaben ansparen: ab jetzt zaehlen.
        self._naechstes_bild = max(self._naechstes_bild, jetzt - halb) + abstand

    def _zeitgeber_auf(self, takt_ms: int, genau: bool = False) -> None:
        """Abstand und Art des Zeitgebers. ``genau`` (UI-135, im Strobe-Takt):
        der grobe Zeitgeber rastet unter Windows auf 15,6 ms - aus 50 ms
        wurden 62,5, aus 100 ms 109. Fuer gleichmaessige Blitze muss der
        Bildabstand stimmen; ausserhalb des Strobe-Takts bleibt er grob."""
        try:
            t = self._update_timer
            art = Qt.TimerType.PreciseTimer if genau else Qt.TimerType.CoarseTimer
            if t.timerType() != art:
                t.setTimerType(art)
                if t.isActive():
                    t.start(takt_ms)        # die Art gilt erst ab dem naechsten Start
                    return
            if t.interval() != takt_ms:
                t.setInterval(takt_ms)
        except (RuntimeError, AttributeError):
            pass

    def _on_render_tick(self) -> None:
        if not self._darf_zeichnen():
            # UI-130: verdeckt/minimiert zeichnet nichts - dann auch nicht im
            # Strobe-Takt feuern (der wird sonst erst nach einem Bild umgestellt).
            self._zeitgeber_auf(self.RENDER_INTERVAL_MS)
            return
        # UI-135: Zeitgeber ZUERST auf den Takt der Lage - auch wenn dieses
        # Feuern gleich nichts zeichnet (nichts animiert, Signatur gleich).
        self._strobe_takt_nachfuehren()
        self._zeitgeber_auf(self._takt_ms(), genau=self._strobe_takt_aktiv())
        jetzt = self._uhr()
        if not self._bild_im_budget(jetzt):
            return      # Signatur bleibt stehen -> Aenderung kommt im naechsten
        sig = self._anzeige_signatur()
        self._takte_ohne_paint += 1
        if (not self._animiert and sig is not None and sig == self._paint_sig
                and self._takte_ohne_paint < self.MAX_TAKTE_OHNE_PAINT):
            return
        self._paint_sig = sig
        self._takte_ohne_paint = 0
        # VIZ-78: die Fingerabdruecke hat die Signatur eben schon gelesen —
        # das gleich folgende Bild nimmt sie, statt sie erneut abzufragen.
        self._tick_fp = ({fp[0]: fp for fp in sig[3]} if sig is not None else None)
        self._bild_verbucht(jetzt)
        # VIZ-104: ein Takt-Bild weiter — danach blinkt der Strobe (_blink_an).
        # Bilder aus der Bedienung (Maus, Auswahl) zaehlen nicht mit: sie
        # zeigen den Stand des laufenden Takt-Bildes noch einmal.
        # UI-135: weitergezaehlt wird erst, wenn das Bild wirklich gezeichnet
        # wird (_takt_bild_zaehlen in paintEvent), nicht schon hier.
        self._takt_bild_offen = True
        self.update()

    # ── VIZ-70: statischer Hintergrund als Pixmap ────────────────────────────
    # Raster (gepunktete, geglaettete Linien), Buehne und Publikum aendern sich
    # nur mit Welt-/Raster-/Zoom-Einstellung, wurden aber jedes Bild neu
    # gezeichnet. Ab dieser Pixelzahl wird nicht gecacht (Speicher: 4 Byte je
    # Pixel; Zoom 4 auf 1200x800 waeren ~61 MB) — dann wie bisher direkt.
    BG_CACHE_MAX_PIXEL = 6_000_000

    def buehnen_rechteck(self) -> QRectF:
        """Der Rahmen „BÜHNE“ in Weltkoordinaten (VIZ-116: EINE Stelle fuer
        Zeichnen und Einpassen)."""
        return QRectF(self.world_w*0.15, 20, self.world_w*0.7, 60)

    def _zeichne_hintergrund(self, painter: QPainter, tscale: float,
                             flaechen: bool = True, texte: bool = True) -> None:
        """Hintergrund, Raster, Buehne, Publikum — Painter ist bereits mit dem
        Zoom skaliert (Weltkoordinaten). ``flaechen``/``texte`` trennen, was in
        den Cache darf: die zwei Beschriftungen bekommen auf dem Widget
        Subpixel-Glaettung, in einem Bild nur Graustufen — sie werden deshalb
        immer direkt gezeichnet (liegen ueber ihrer Flaeche, nichts darueber)."""
        stage_rect = self.buehnen_rechteck()
        aud_rect = QRectF(self.world_w*0.1, self.world_h - 60, self.world_w*0.8, 40)
        if not flaechen:
            self._zeichne_bereichstexte(painter, tscale, stage_rect, aud_rect)
            return
        painter.fillRect(QRectF(0, 0, self.world_w, self.world_h), QColor("#0d1117"))

        # Raster (ersetzt Punkt-Raster, wenn grid_visible)
        if self.grid_visible and self.grid_size > 0:
            painter.setPen(QPen(QColor("#1a1a25"), 1, Qt.PenStyle.DotLine))
            gs = self.grid_size
            x = 0
            while x <= self.world_w:
                painter.drawLine(x, 0, x, self.world_h)
                x += gs
            y = 0
            while y <= self.world_h:
                painter.drawLine(0, y, self.world_w, y)
                y += gs

        # "Stage"-Bereich oben (vereinfacht)
        painter.setPen(QPen(QColor("#444"), 2))
        painter.setBrush(QBrush(QColor("#1a1a2a")))
        painter.drawRoundedRect(stage_rect, 6, 6)

        # "Publikum"-Bereich unten
        painter.setPen(QPen(QColor("#333"), 1))
        painter.setBrush(QBrush(QColor("#0a0a10")))
        painter.drawRoundedRect(aud_rect, 4, 4)
        if texte:
            self._zeichne_bereichstexte(painter, tscale, stage_rect, aud_rect)

    @staticmethod
    def _zeichne_bereichstexte(painter: QPainter, tscale: float,
                               stage_rect: QRectF, aud_rect: QRectF) -> None:
        painter.setPen(QColor("#666"))
        painter.setFont(_schrift(9 * tscale, True))
        painter.drawText(stage_rect, Qt.AlignmentFlag.AlignCenter, "BÜHNE")
        painter.setPen(QColor("#555"))
        painter.setFont(_schrift(8 * tscale))
        painter.drawText(aud_rect, Qt.AlignmentFlag.AlignCenter, "PUBLIKUM")

    # UI-86: Passt die ganze Flaeche nicht unter BG_CACHE_MAX_PIXEL (bei 200 %
    # Skalierung schon ab Zoom ~1,25), wird nur der sichtbare Ausschnitt
    # gecacht — plus dieser Rand je Seite (Anteil der Ausschnittgroesse), damit
    # nicht jeder Scroll-Schritt das Bild neu baut.
    BG_CACHE_RAND = 0.25
    # Ursprung des Ausschnitts auf dieses Raster legen: bei gebrochenem DPR
    # (1,25/1,5/1,75) faellt er so auf ganze Geraetepixel.
    _BG_RASTER = 4

    def _hintergrund_pixmap(self, bedarf: QRect | None = None):
        """Gecachter Hintergrund in Geraetepixeln (oder ``None`` = direkt
        zeichnen); ``_bg_rect`` sagt, welchen Ausschnitt er abdeckt. Neu gebaut
        nur, wenn sich Welt, Raster, Zoom oder die Pixeldichte des Bildschirms
        aendern — oder der sichtbare Ausschnitt (samt ``bedarf``, dem gerade
        neu zu zeichnenden Rechteck) das gecachte Stueck verlaesst."""
        try:
            dpr = float(self.devicePixelRatioF()) or 1.0
        except Exception:
            dpr = 1.0
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return None
        grenze = self.BG_CACHE_MAX_PIXEL
        key = (self.world_w, self.world_h, self.zoom, self.grid_visible,
               self.grid_size, w, h, dpr)
        voll = QRect(0, 0, w, h)
        passt = lambda r: r.width() * r.height() * dpr * dpr <= grenze
        if passt(voll):
            ziel = noetig = voll
        else:
            try:
                noetig = self.visibleRegion().boundingRect()
            except RuntimeError:
                return None
            if bedarf is not None:
                noetig = noetig.united(bedarf)
            noetig = noetig.intersected(voll)
            if noetig.isEmpty() or not passt(noetig):
                return None
            ziel = None
        if (key == self._bg_key and self._bg_pixmap is not None
                and self._bg_rect is not None
                and self._bg_rect.contains(noetig)):
            return self._bg_pixmap
        if ziel is None:
            rx = int(noetig.width() * self.BG_CACHE_RAND)
            ry = int(noetig.height() * self.BG_CACHE_RAND)
            for kandidat in (noetig.adjusted(-rx, -ry, rx, ry), noetig):
                kandidat = kandidat.intersected(voll)
                q = self._BG_RASTER
                x0, y0 = kandidat.x() // q * q, kandidat.y() // q * q
                kandidat = QRect(x0, y0, kandidat.right() + 1 - x0,
                                 kandidat.bottom() + 1 - y0)
                if passt(kandidat):
                    ziel = kandidat
                    break
            if ziel is None:
                return None
        # Deckendes RGB32-Bild; die Beschriftungen kommen NICHT hinein (siehe
        # _zeichne_hintergrund).
        from PySide6.QtGui import QImage
        # Aufrunden: bei gebrochenem DPR (1,25/1,5/1,75) waere round() eine
        # Geraetepixel-Spalte zu schmal — wegen WA_OpaquePaintEvent bliebe dort
        # Altes bzw. Schwarz stehen.
        pm = QImage(max(1, math.ceil(ziel.width() * dpr)),
                    max(1, math.ceil(ziel.height() * dpr)),
                    QImage.Format.Format_RGB32)
        pm.setDevicePixelRatio(dpr)
        pm.fill(QColor("#0d1117"))
        p = QPainter(pm)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(-ziel.x(), -ziel.y())
            p.scale(self.zoom, self.zoom)
            self._zeichne_hintergrund(p, 1.0 / self.zoom if self.zoom > 0 else 1.0,
                                      texte=False)
        finally:
            p.end()
        self._bg_pixmap = pm
        self._bg_key = key
        self._bg_rect = ziel
        return pm

    # ── Koordinaten-Umrechnung Canvas→Welt ───────────────────────────────────

    def _to_world(self, pt) -> QPointF:
        """Rechnet Canvas-Pixel-Koordinaten in Welt-Koordinaten um."""
        return QPointF(pt.x() / self.zoom, pt.y() / self.zoom)

    def set_multi_select_mode(self, on: bool) -> None:
        """Touch-Modus: Antippen toggelt Fixtures in die Auswahl (statt zu ersetzen).

        Ohne Shift-Taste (Touch-Display) kann man so mehrere Geraete sammeln.
        Auf leerer Flaeche ziehen waehlt weiterhin einen Rahmen (im Modus additiv).
        """
        self._multi_select_mode = bool(on)

    # ── Welt-Groesse ──────────────────────────────────────────────────────────

    def set_world_size(self, w: int, h: int) -> None:
        """Setzt neue Welt-Groesse und passt Canvas-Groesse an."""
        self.world_w = int(w)
        self.world_h = int(h)
        self._apply_canvas_size()
        self.update()

    # ── Snap-Helfer ───────────────────────────────────────────────────────────

    def _snap(self, x: float, y: float) -> tuple[float, float]:
        """Snappt Koordinaten ans Raster und clampt in Welt-Grenzen."""
        if self.snap_enabled and self.grid_size > 0:
            gs = self.grid_size
            x = round(x / gs) * gs
            y = round(y / gs) * gs
        x = max(0.0, min(float(self.world_w), x))
        y = max(0.0, min(float(self.world_h), y))
        return x, y

    # ── Auswahl-Helfer (Phase 7b) ─────────────────────────────────────────────

    def _fixture_at(self, pos: QPointF):
        """Gibt die fid des Fixtures an Canvas-Position pos zurueck, oder None.

        Touch: Es gewinnt das NÄCHSTE Fixture im Trefferradius (nicht das
        erste in Dict-Reihenfolge — wichtig bei dicht platzierten Geräten).
        Der Radius ist immer mindestens ``TREFFER_MIN_PX`` Bildschirm-Pixel,
        damit auch bei kleinem Zoom mit dem Finger getroffen wird (UI-117,
        Touch-Audit D-07: vorher nur im Mehrfachauswahl-Modus — bei 25 %
        Zoom blieben sonst 9 px)."""
        r = self._fixture_size * 0.6
        r = max(r, TREFFER_MIN_PX / max(0.25, self.zoom))
        best_fid, best_d = None, r * r
        for fid, (x, y) in self._positions.items():
            dx = pos.x() - x
            dy = pos.y() - y
            d = dx * dx + dy * dy
            if d < best_d:
                best_fid, best_d = fid, d
        return best_fid

    def _select_in_rect(self, rect: QRectF | None, additive: bool) -> None:
        """Waehlt alle Fixtures innerhalb von rect aus (canvas-Koordinaten).

        FM-86: das Gummiband hat keine Klick-Reihenfolge — die Treffer kommen
        deshalb nach Geraetenummer, nicht in der Reihenfolge von
        ``_positions``. Die setzt sich beim Laden aus gespeicherten
        2D-Positionen, aus dem 3D-Visualizer uebernommenen und dem Auto-Layout
        zusammen (z. B. 2, 4, 3, 1) und landete sonst als „Auswahlreihenfolge"
        in Layer +, EFX, Faecher und Matrix. Einzeln angetippte Geraete
        (Strg-Klick, Halten + Antippen) behalten ihre Reihenfolge."""
        inside = sorted(
            fid for fid, (x, y) in self._positions.items()
            if rect is not None and rect.contains(QPointF(x, y))
        )
        if additive:
            for fid in inside:
                if fid not in self._selected_fids:
                    self._selected_fids.append(fid)
        else:
            self._selected_fids = inside
        self._emit_selection()

    def _emit_selection(self) -> None:
        """Feuert selection_changed und synchronisiert den globalen State."""
        try:
            self.selection_changed.emit()
        except Exception:
            pass

    # ── Platzier-Methode (auch von dropEvent genutzt) ─────────────────────────

    def place_fixture(self, fid: int, x: float, y: float) -> None:
        """Platziert ein Fixture an Position (x, y) — mit Snap und Persistenz."""
        x, y = self._snap(x, y)
        self._positions[fid] = (x, y)
        self._verschiebung_uebernehmen([fid])
        self.update()

    def _verschiebung_uebernehmen(self, fids) -> None:
        """VIZ-106: die frisch gesetzten 2D-Positionen von ``fids`` in die Show
        schreiben — als EIN Rueckgaengig-Schritt und mit Meldung.

        2D und 3D zeigen dieselbe Position (ein Szenengraph: X/Z gemeinsam, die
        Hoehe gehoert dem 3D). Das Schreiben verstellte also schon immer die
        3D-Position; nur erfuhr es weder die offene 3D-Seite (sie holt ihre
        Geraete beim Laden) noch der Undo-Stack — Strg+Z nahm die Aktion DAVOR
        zurueck. Der Schritt merkt sich Weltpositionen, nicht Pixel: so kommt
        das Undo ohne Umrechnungs-Rest zurueck, auch bei angedockten Geraeten.
        """
        fids = [fid for fid in fids if fid in self._positions]
        try:
            alt = dict(self._state.visualizer_positions)
        except Exception:
            alt = {}
        for fid in fids:
            x, y = self._positions[fid]
            try:
                self._state.live_view_positions[fid] = (float(x), float(y))
            except Exception:
                pass
        try:
            neu = self._state.visualizer_positions
            # Ohne alten Platz (erstes Platzieren) gibt es nichts zurueckzunehmen.
            schritte = [(fid, alt[fid], neu[fid])
                        for fid in fids if fid in alt and fid in neu]
            _scmd.push_transform_fixtures(
                self._state, schritte, label="Fixture bewegen (2D)",
                on_applied=_positionen_melden)
        except Exception as e:
            print(f"[live_view] Rueckgaengig-Schritt fuer 2D-Verschieben: {e}")
        self._notify_layout_changed(fids)

    def _positionen_nachziehen(self) -> None:
        """VIZ-106: Positionen aus dem gemeinsamen Stand uebernehmen (nach einem
        Rueckgaengig oder einer Verschiebung im 3D). Ein laufender Drag gewinnt:
        dessen Positionen stehen noch nicht in der Show."""
        if self._meldet_selbst:
            return
        if self._drag_fid is not None or self._multi_drag_start is not None:
            # Nach dem Loslassen nachholen — sonst blieben die ANDEREN Geraete
            # stehen, bis irgendwann wieder jemand meldet.
            self._nachziehen_offen = True
            return
        self._nachziehen_offen = False
        try:
            lv = self._state.live_view_positions
        except Exception:
            return
        geaendert = False
        for fid, (x, y) in list(self._positions.items()):
            try:
                nx, ny = float(lv[fid][0]), float(lv[fid][1])
            except Exception:
                continue
            # Pixel -> Meter -> Pixel laesst einen Rundungsrest; der ist keine
            # Aenderung und soll gerastete Werte nicht verwackeln.
            if abs(nx - x) > 1e-6 or abs(ny - y) > 1e-6:
                self._positions[fid] = (nx, ny)
                geaendert = True
        if geaendert:
            self._compute_label_gaps()
            self.update()

    def _notify_layout_changed(self, positionen=None) -> None:
        """P4: Layout-Aenderung melden (Dirty-Flag fuer Auto-Save).

        UI-26: Dieser Hook laeuft nach JEDER Positions-Mutation ausserhalb von
        ``_load_positions`` (place_fixture, Einzel-/Multi-Drag-Release, Snap) — hier
        die Nachbar-Abstaende fuer die LOD-Label-Wahl neu berechnen. Sonst blieb der
        ``_nn_gap``-Cache nach dem Verschieben stale: zusammengeschobene Fixtures
        zeigten weiter volle, ueberlappende Labels (und auseinandergezogene blieben
        faelschlich abgekuerzt), bis erst der naechste Show-Reload korrigierte."""
        self._compute_label_gaps()
        self._meldet_selbst = True
        try:
            if positionen:
                # VIZ-106: mit Geraeten — offene 3D-Seiten ziehen genau die nach.
                _positionen_melden(positionen)
            else:
                from src.core.sync import get_sync, SyncEvent
                get_sync().emit(SyncEvent.LIVE_VIEW_CHANGED, None)
        except Exception:
            pass
        finally:
            self._meldet_selbst = False

    # ── Drag & Drop von der Fixture-Liste ─────────────────────────────────────

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-fid"):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat("application/x-fid"):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if not event.mimeData().hasFormat("application/x-fid"):
            return
        try:
            fid = int(bytes(event.mimeData().data("application/x-fid")).decode())
        except Exception:
            return
        raw = event.position() if hasattr(event, "position") else QPointF(event.pos())
        pos = self._to_world(raw)
        self.place_fixture(fid, float(pos.x()), float(pos.y()))
        event.acceptProposedAction()

    # ── Positions-Laden ───────────────────────────────────────────────────────

    def _reload_positions_safe(self):
        try:
            self._steckbriefe.clear()
            self._beschriftungen = None
            self._load_positions()
            self._apply_meta_from_state()
            self.update()
        except RuntimeError:
            pass  # Widget beim Layout-Wechsel geloescht

    def _apply_meta_from_state(self):
        """P4: Show-spezifische Live-View-Einstellungen (Zoom/Grid/Snap/Welt)
        aus state.live_view_meta anwenden. Alte Shows ohne Meta-Block behalten
        die ui_prefs-Defaults (Fallback) — kein Fehler, kein Reset."""
        meta = getattr(self._state, "live_view_meta", None)
        if not isinstance(meta, dict) or not meta:
            return
        try:
            if "world_w" in meta and "world_h" in meta:
                self.set_world_size(int(meta["world_w"]), int(meta["world_h"]))
            if "grid_size" in meta:
                self.grid_size = int(meta["grid_size"])
            if "snap" in meta:
                self.snap_enabled = bool(meta["snap"])
            if "grid_visible" in meta:
                self.grid_visible = bool(meta["grid_visible"])
            if "zoom" in meta:
                self.set_zoom(float(meta["zoom"]))
        except Exception as e:
            print(f"[live_view] apply meta error: {e}")

    def _load_positions(self):
        """Live-View-Positionen aus dem persistenten 2D-Store laden.

        Reihenfolge: (1) gespeicherte 2D-Positionen, (2) Migration aus dem
        3D-Visualizer (x,z), (3) Auto-Layout im Halbkreis. Das Ergebnis wird in
        ``state.live_view_positions`` zurueckgeschrieben, damit es mit der Show
        persistiert — auch ohne dass ein Fixture verschoben wurde.
        """
        state = self._state
        lv = getattr(state, "live_view_positions", None)
        if lv is None:
            state.live_view_positions = {}
            lv = state.live_view_positions
        try:
            fixtures = state.get_patched_fixtures()
        except Exception:
            fixtures = []
        if not fixtures:
            # UI-145: nach „Neue Show" (leerer Patch) blieben hier die Punkte
            # der alten Show stehen — die Minimap (liest ``_positions``) zeigte
            # sie weiter, und das Einpassen zoomte auf sie (247 %).
            self._positions = {}
            return
        self._positions = {}
        # 1) gespeicherte 2D-Positionen
        for f in fixtures:
            if f.fid in lv:
                try:
                    x, y = lv[f.fid]
                    self._positions[f.fid] = (float(x), float(y))
                except Exception:
                    pass
        # 2) Migration aus dem 3D-Visualizer (x=links/rechts, z=vorne/hinten)
        viz = getattr(state, "visualizer_positions", {}) or {}
        for f in fixtures:
            if f.fid not in self._positions and f.fid in viz:
                try:
                    x3d, _y3d, z3d = viz[f.fid]
                    # EINE Quelle fuer die 2D<->3D-Umrechnung (coords), statt die
                    # Konstanten PX_PER_M/ORIGIN_PX hier ein drittes Mal zu verdrahten.
                    self._positions[f.fid] = world3d_to_live(x3d, z3d)
                except Exception:
                    pass
        # 3) Auto-Layout: gleichmaessiges Raster mit label-sicherem Abstand.
        #    QOL-01: frueher ein dicht gedraengter Halbkreis -> beim ersten Start
        #    (Patch ohne gespeicherte Positionen) lagen die Fixtures fast
        #    uebereinander und die Labels wurden zu unlesbarem Salat. Ein Raster mit
        #    STEP_X >= Label-Breite (~72 px) zeigt bei Zoom 1.0 ALLE Labels. Nur der
        #    Auto-Layout-Zweig aendert sich -> gespeicherte 2D-/3D-Positionen (1+2)
        #    bleiben unangetastet und persistieren wie bisher.
        missing = [f for f in fixtures if f.fid not in self._positions]
        if missing:
            # VIZ-116: steht schon ein Rig, kommen neue Geraete (z. B. eine
            # frisch gepatchte Matrix) UNTER dessen Mitte statt in die Ecke
            # oben links, wo sie halb ausserhalb des Ausschnitts lagen.
            if self._positions:
                plaetze = _plaetze_neben_rig(len(missing),
                                             list(self._positions.values()),
                                             self.world_w, self.world_h)
            else:
                plaetze = _grid_positions(len(missing), self.world_w, self.world_h)
            for f, (px, py) in zip(missing, plaetze):
                self._positions[f.fid] = (px, py)
        # zurueckschreiben -> persistiert mit der Show
        for fid, (x, y) in self._positions.items():
            lv[fid] = (float(x), float(y))
        # UI-26: Nachbar-Abstaende fuer die LOD-Label-Wahl neu berechnen. Weitere
        # Positions-Mutationen (Drag/place_fixture) frischen ueber
        # _notify_layout_changed() ebenfalls auf -> nn_gap bleibt konsistent.
        self._compute_label_gaps()

    def _compute_label_gaps(self) -> None:
        """UI-26: pro Fixture den WELT-Abstand zum naechsten Nachbarn cachen
        (``self._nn_gap``). Mal Zoom ergibt das den Bildschirm-Abstand, aus dem
        ``_lod_for_screen_gap`` den Label-Detailgrad waehlt. Naiv O(n^2) — reicht
        fuer reale Rigs (Dutzende bis wenige hundert Fixtures); Einzel-Fixture ->
        Default 1e9 (immer volles Label)."""
        pts = list(self._positions.items())
        gaps: dict[int, float] = {}
        for i, (fid, (x, y)) in enumerate(pts):
            best = 1e9
            for j, (_ofid, (ox, oy)) in enumerate(pts):
                if i == j:
                    continue
                d = ((x - ox) ** 2 + (y - oy) ** 2) ** 0.5
                if d < best:
                    best = d
            gaps[fid] = best
        self._nn_gap = gaps

    # ── Strobe / Effekte ──────────────────────────────────────────────────────

    def _running_functions(self) -> list:
        """Thread-sicherer Snapshot der laufenden Funktionen (einmal pro Frame
        bauen und an _get_strobe_info / _get_active_effects durchreichen, statt
        pro Fixture erneut fm.running_ids()/get() aufzurufen — B-8)."""
        out = []
        try:
            fm = self._state.function_manager
            for func_id in fm.running_ids():
                func = fm.get(func_id)
                if func is not None:
                    out.append(func)
        except Exception:
            pass
        return out

    @staticmethod
    def _menge(seq) -> set:
        """``set(seq)`` ohne Ausnahme bei nicht hashbaren Elementen (die ohnehin
        nie gleich einer fid sind) — ``fid in menge`` == ``fid in seq``."""
        out = set()
        for x in seq:
            try:
                out.add(x)
            except TypeError:
                pass
        return out

    def _effekt_vorab(self, running) -> dict:
        """VIZ-70: EINMAL je Bild, was bisher je Fixture ueber ALLE laufenden
        Funktionen und deren Geraetelisten lief (O(Fixtures x Funktionen x
        Mitglieder)). Liefert dieselben Ergebnisse wie die Schleifen in
        ``_get_strobe_info``/``_get_active_effects``:

        - ``"namen"``: fid -> Funktionsnamen in Laufreihenfolge
        - ``"square"``: fid -> Frequenz der ersten SQUARE-Ebene (erste > 0 gewinnt,
          sonst der zuletzt gefundene Wert — wie dort)
        - ``"prog"``: fids mit Programmer-Werten"""
        namen: dict[int, list[str]] = {}
        square: dict[int, float] = {}
        prog: set = set()
        try:
            from src.core.engine.effect_layers import LayerType
            _square = LayerType.SQUARE
        except Exception:
            _square = None
        for func in running:
            try:
                fixture_ids = getattr(func, 'fixture_ids', None)
                fixtures = getattr(func, 'fixtures', None)
                grid = getattr(func, 'fixture_grid', None)
                vals = getattr(func, '_values', None)
                hit: set = set()
                if isinstance(fixture_ids, (list, tuple, set)):
                    hit |= self._menge(fixture_ids)
                if isinstance(fixtures, (list, tuple)):
                    hit |= self._menge(getattr(fx, 'fid', None) for fx in fixtures)
                if isinstance(grid, (list, tuple)):
                    hit |= self._menge(grid)
                if isinstance(vals, (list, tuple)):
                    hit |= self._menge(getattr(sv, 'fixture_id', None) for sv in vals)
                for fid in hit:
                    namen.setdefault(fid, []).append(func.name)
            except Exception:
                pass
            try:
                if (_square is not None and hasattr(func, 'fixture_ids')
                        and hasattr(func, 'layers')
                        and getattr(func, 'target_attribute', '') == 'intensity'):
                    freq = None
                    for layer in func.layers:
                        if layer.type == _square:
                            freq = layer.frequency
                            break
                    if freq is not None:
                        for fid in self._menge(func.fixture_ids):
                            if square.get(fid, 0.0) > 0.0:
                                continue
                            square[fid] = freq
            except Exception:
                pass
        try:
            with self._state._prog_lock:
                prog = {f for f, v in self._state.programmer.items() if v}
        except Exception:
            prog = set()
        return {"namen": namen, "square": square, "prog": prog}

    def _get_strobe_info(self, fid: int, fixture, running=None,
                         vorab: dict | None = None,
                         leuchtet: bool = True) -> tuple[float, bool]:
        """Gibt (freq_hz, is_currently_on) zurück. freq_hz=0 → kein Blinken.
        ``vorab`` (VIZ-70): Ergebnis von ``_effekt_vorab`` fuer dieses Bild.
        ``leuchtet`` (UI-130): das Geraet ist in diesem Bild sichtbar hell."""
        freq_hz = 0.0

        # 1. Shutter/Strobe-DMX-Kanal auslesen
        try:
            universe = self._state.universes.get(fixture.universe)
            if universe:
                channels = get_channels_for_patched(fixture)
                for ch in channels:
                    if ch.attribute in ("shutter", "strobe"):
                        addr = fixture.address + ch.channel_number - 1
                        if 1 <= addr <= 512:
                            freq_hz = max(freq_hz, _strobe_hz(ch, universe.get_channel(addr)))
        except Exception:
            pass

        # 2. LayeredEffect mit Square-Wave auf Intensity
        rechteck = freq_hz == 0.0
        if freq_hz == 0.0 and vorab is not None:
            freq_hz = vorab["square"].get(fid, 0.0)
        elif freq_hz == 0.0:
            try:
                from src.core.engine.effect_layers import LayerType
                funcs = running if running is not None else self._running_functions()
                for func in funcs:
                    if (hasattr(func, 'fixture_ids') and fid in func.fixture_ids
                            and hasattr(func, 'layers')
                            and getattr(func, 'target_attribute', '') == 'intensity'):
                        for layer in func.layers:
                            if layer.type == LayerType.SQUARE:
                                freq_hz = layer.frequency
                                break
                    if freq_hz > 0.0:
                        break
            except Exception:
                pass

        if freq_hz == 0.0:
            return 0.0, True
        if leuchtet:
            self._strobe_gesehen(freq_hz)   # UI-130: schnellerer Takt
        return freq_hz, self._blink_an(freq_hz, rechteck)

    def _get_active_effects(self, fid: int, strobe_hz: float = 0.0,
                            running=None, vorab: dict | None = None) -> list[str]:
        """Gibt Liste der aktiven Effekt-/Funktionsnamen zurück, die dieses Fixture betreffen."""
        effects = []
        if strobe_hz > 0.0:
            effects.append(f"Strobe {strobe_hz:.1f} Hz")
        if vorab is not None:
            # VIZ-70: einmal je Bild vorberechnet (gleiche Treffer-Regeln).
            effects.extend(vorab["namen"].get(fid, ()))
            if fid in vorab["prog"]:
                effects.append("Programmer")
            return effects
        try:
            funcs = running if running is not None else self._running_functions()
            for func in funcs:
                # Welche Geraete steuert die Funktion? Je Typ anders gespeichert —
                # und nur ECHTE Sequenz-Attribute pruefen: EfxInstance._values() ist
                # eine Methode (nicht Scene's Liste), daher isinstance-Guard. Vorher
                # warf das bei laufenden EFX/Matrix eine Exception -> sie wurden in
                # der Info-Box NIE als aktiv angezeigt.
                fixture_ids = getattr(func, 'fixture_ids', None)   # Carousel/LayeredEffect
                fixtures = getattr(func, 'fixtures', None)         # EFX (Objekte mit .fid)
                grid = getattr(func, 'fixture_grid', None)         # RGB-Matrix
                vals = getattr(func, '_values', None)              # Scene
                hit = False
                if isinstance(fixture_ids, (list, tuple, set)) and fid in fixture_ids:
                    hit = True
                elif isinstance(fixtures, (list, tuple)) and \
                        any(getattr(fx, 'fid', None) == fid for fx in fixtures):
                    hit = True
                elif isinstance(grid, (list, tuple)) and fid in grid:
                    hit = True
                elif isinstance(vals, (list, tuple)) and \
                        any(getattr(sv, 'fixture_id', None) == fid for sv in vals):
                    hit = True
                if hit:
                    effects.append(func.name)
        except Exception:
            pass
        # Programmer-Werte (unter demselben Lock lesen, den der Output-/MIDI-
        # Thread beim Mutieren haelt — sonst "dict changed size").
        try:
            with self._state._prog_lock:
                has_prog = bool(self._state.programmer.get(fid))
            if has_prog:
                effects.append("Programmer")
        except Exception:
            pass
        return effects

    # ── Info-Box ──────────────────────────────────────────────────────────────

    def _draw_info_box(self, painter: QPainter, fixture, color: QColor,
                       intensity: int, pan: int, tilt: int,
                       effects: list[str], fx: float, fy: float,
                       render_type: str | None = None):
        """Zeichnet ein Info-Overlay neben dem selektierten Fixture.

        Geometrie und Schrift werden mit 1/Zoom skaliert, damit die Box auf dem
        Bildschirm immer gleich gross und lesbar bleibt (der Painter ist global
        mit dem Zoom skaliert)."""
        s = 1.0 / self.zoom if self.zoom > 0 else 1.0
        has_pantilt = _has_pan_tilt(fixture, render_type)

        line_h = 15 * s
        # +1 Zeile fuer "Keine Effekte aktiv", wenn keine Effekte aktiv sind
        eff_lines = min(len(effects), 3) if effects else 1
        n_lines = 4 + (1 if has_pantilt else 0) + eff_lines
        box_w, box_h = 185 * s, 14 * s + n_lines * line_h

        # Position: rechts neben Fixture, bei Randüberschreitung links — und in
        # beide Richtungen in die Welt geklemmt (kein Abschneiden am Rand).
        bx = fx + self._fixture_size * 0.85
        by = fy - box_h / 2
        if bx + box_w > self.world_w - 8:
            bx = fx - self._fixture_size * 0.85 - box_w
        bx = max(8.0, min(bx, self.world_w - box_w - 8))
        by = max(8.0, min(by, self.world_h - box_h - 8))

        # Hintergrund (Rahmen bildschirm-konstant ~1 px)
        painter.setBrush(QBrush(QColor(12, 14, 32, 230)))
        painter.setPen(QPen(QColor("#FFD700"), 1 * s))
        painter.drawRoundedRect(QRectF(bx, by, box_w, box_h), 7 * s, 7 * s)

        tx = bx + 9 * s
        ty = by + 12 * s
        inner_w = box_w - 18 * s
        _AL = Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextDontClip

        def _font(pt, bold=False):
            f = QFont("Arial"); f.setPointSizeF(pt * s); f.setBold(bold)
            return f

        # Titel
        painter.setFont(_font(10, True))
        painter.setPen(QColor("#FFD700"))
        name = fixture.label or fixture.fixture_type or "?"
        painter.drawText(QRectF(tx, ty, inner_w, line_h), _AL, f"#{fixture.fid}  {name}")
        ty += line_h + 1 * s

        painter.setFont(_font(9))
        painter.setPen(QColor("#aaaaaa"))
        painter.drawText(QRectF(tx, ty, inner_w, line_h), _AL,
                         f"Typ: {fixture.fixture_type or '?'}")
        ty += line_h

        # Farb-Swatch + Hex
        swatch = QRectF(tx, ty + 2 * s, 11 * s, 11 * s)
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(swatch)
        painter.setPen(QColor("#cccccc"))
        painter.setFont(_font(9))
        painter.drawText(QRectF(tx + 14 * s, ty, inner_w - 14 * s, line_h), _AL,
                         f"#{color.red():02X}{color.green():02X}{color.blue():02X}"
                         f"  ({color.red()},{color.green()},{color.blue()})")
        ty += line_h

        # Intensitäts-Balken
        pct = int(intensity / 255 * 100)
        bar_max = inner_w
        bar_fill = bar_max * intensity / 255
        painter.setBrush(QBrush(QColor(255, 200, 0, 40)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(tx, ty + 3 * s, bar_max, 9 * s))
        painter.setBrush(QBrush(QColor(255, 200, 0, 130)))
        painter.drawRect(QRectF(tx, ty + 3 * s, bar_fill, 9 * s))
        painter.setPen(QColor("#FFD700"))
        painter.setFont(_font(8))
        painter.drawText(QRectF(tx, ty, inner_w, line_h), _AL, f"Intensität: {pct}%")
        ty += line_h

        # Pan/Tilt — Grad ueber den ECHTEN Bereich des Geraets (gleiche Quelle wie
        # 2D-Beam-Glyph und 3D-Visualizer), nicht mehr fix +-270/+-135.
        if has_pantilt:
            pan_rng = float(getattr(fixture, "pan_range_deg", 540) or 540)
            tilt_rng = float(getattr(fixture, "tilt_range_deg", 270) or 270)
            pan_z, tilt_z = effektive_nullpunkte(fixture)     # VIZ-55: inkl. Versatz
            pan_deg = int(dmx_to_angle_deg(pan, pan_z, pan_rng))
            tilt_deg = int(dmx_to_angle_deg(tilt, tilt_z, tilt_rng))
            painter.setPen(QColor("#aaaaaa"))
            painter.setFont(_font(9))
            painter.drawText(QRectF(tx, ty, inner_w, line_h), _AL,
                             f"Pan: {pan_deg:+d}°  Tilt: {tilt_deg:+d}°")
            ty += line_h

        # Effekte
        if effects:
            painter.setPen(QColor("#6699ff"))
            painter.setFont(_font(8))
            for eff in effects[:3]:
                painter.drawText(QRectF(tx, ty, inner_w, line_h), _AL, f"~ {eff}")
                ty += line_h
        else:
            painter.setPen(QColor("#555555"))
            painter.setFont(_font(8))
            painter.drawText(QRectF(tx, ty, inner_w, line_h), _AL, "Keine Effekte aktiv")

    # ── Farbe / Intensität ────────────────────────────────────────────────────

    def _fixture_color_and_intensity(self, fixture) -> tuple[QColor, int]:
        """Liest aktuelle DMX-Werte und gibt Farbe + Intensity zurueck.

        Farbe/Helligkeit kommen aus derselben Quelle wie im 3D-Visualizer
        (``color_utils.visual_rgb``/``visual_intensity``) — sonst driften 2D und
        3D auseinander. Insbesondere: Geraete OHNE RGB-Kanaele (Strobe/Blinder,
        Farbrad-Mover, reiner Dimmer-PAR) sind weiss statt schwarz, und Geraete
        OHNE Dimmer-Kanal folgen dem Shutter statt konstant 255 zu sein.
        """
        try:
            universe = self._state.universes.get(fixture.universe)
            if universe is None:
                return QColor(60, 60, 60), 0
            channels = get_channels_for_patched(fixture)
            # Mehrkopf-Geraete (Spider) liefern mehrere color_r/g/b-Kanaele —
            # wie der 3D-Top-Down-Icon den ERSTEN Satz (Kopf 0) verwenden, sonst
            # weicht die 2D-Farbe von der 3D-Farbe ab (letzter-gewinnt = Bank 2).
            attrs: dict[str, int] = {}
            for ch in channels:
                addr = fixture.address + ch.channel_number - 1
                if not (1 <= addr <= 512):
                    continue
                attr = ch.attribute
                if attr in attrs:
                    continue        # nur das ERSTE Vorkommen = Kopf 0
                attrs[attr] = universe.get_channel(addr)
            r, g, b = visual_rgb(attrs, channels)
            return QColor(r, g, b), visual_intensity(attrs, channels)
        except Exception:
            return QColor(60, 60, 60), 0

    # ── VIZ-78: Geraete-Steckbrief (was sich nur mit dem Patch aendert) ──────
    # Bis hierher fragte jedes Bild je Geraet Kanalliste, Render-Typ, Ring-
    # Segmente, Pan/Tilt-Bereich und Nullpunkte neu ab — ~140 ORM-Attribut-
    # zugriffe je Geraet und Bild. Der Steckbrief haelt das, gueltig solange
    # der Patch-Fingerabdruck gleich bleibt; Patch-Event, Show-Laden und
    # spaetestens STECKBRIEF_MAX_ALTER_S verwerfen ihn (Profil-Bearbeitung
    # ohne Fingerabdruck-Aenderung).
    STECKBRIEF_MAX_ALTER_S = 1.0
    # UI-88: nach dem Hoechstalter wird NICHT mehr alles auf einmal verworfen.
    # Das kostete einmal je Sekunde ein Bild, das alle Steckbriefe neu baute —
    # bei 80 Geraeten doppelt so lang wie die anderen (gemessen: p90 195 ms bei
    # einem Median von 96 ms; in der App der Ausreisser im Ereignis-Verzug).
    # Jetzt hat jeder Steckbrief sein eigenes Alter, und ein Bild frischt
    # hoechstens den STECKBRIEF_BILDER-ten Teil auf: dieselbe Arbeit, verteilt
    # auf so viele Bilder. Eine Profil-Aenderung ohne Patch-Ereignis ist damit
    # nach Hoechstalter + STECKBRIEF_BILDER Bildern ueberall angekommen.
    STECKBRIEF_BILDER = 8

    def _steckbriefe_verwerfen(self) -> None:
        self._steckbriefe.clear()
        self._beschriftungen = None

    def _beschriftung_fuer(self, fixture) -> tuple[str, bool]:
        """DEMO-9: Buehnen-Label eines Geraets. Ob ein Name doppelt ist, haengt
        am ganzen Patch — deshalb einmal fuer alle berechnet und neu, sobald
        das Label dieses Geraets nicht mehr dem gemerkten entspricht."""
        b = self._beschriftungen
        e = b.get(fixture.fid) if b is not None else None
        if e is None or e[0] != getattr(fixture, "label", None):
            try:
                alle = list(self._state.get_patched_fixtures())
            except Exception:
                alle = []
            if not any(f.fid == fixture.fid for f in alle):
                alle.append(fixture)
            texte = buehnen_beschriftungen(alle)
            b = self._beschriftungen = {
                f.fid: (getattr(f, "label", None), texte[f.fid]) for f in alle}
            e = b[fixture.fid]
        return e[1]

    def _steckbrief(self, fixture, fp_map=None) -> dict:
        fp = fp_map.get(fixture.fid) if fp_map else None
        if fp is None:
            fp = self._patch_fingerabdruck(fixture)
        sb = self._steckbriefe.get(fixture.fid)
        if sb is not None and sb["fp"] == fp:
            if (self._sb_uhr - sb["t"] <= self.STECKBRIEF_MAX_ALTER_S
                    or self._sb_rest <= 0):
                return sb
            self._sb_rest -= 1          # zu alt: auffrischen, solange das Bild noch darf
        _name, _ist_name = self._beschriftung_fuer(fixture)
        sb = {"fp": fp, "t": self._sb_uhr, "uni": fixture.universe,
              "label": _name, "ist_name": _ist_name, "fid_text": f"{fixture.fid}",
              # DEMO-9: Breite des Namens auf dem Bildschirm (8 pt wie das
              # Label in ``FixtureRenderer.draw``) fuer buehnen_label_waehlen
              "name_breite": _text_breite(8.0, _name) if _ist_name else 0.0,
              "farbe": [], "kanaele": [], "pt": [], "strobe": [], "ok": True}
        try:
            channels = get_channels_for_patched(fixture)
            sb["kanaele"] = channels
            gesehen = set()
            for ch in channels:
                addr = fixture.address + ch.channel_number - 1
                if not (1 <= addr <= 512):
                    continue
                attr = ch.attribute
                if attr not in gesehen:     # nur das ERSTE Vorkommen = Kopf 0
                    gesehen.add(attr)
                    sb["farbe"].append((attr, addr))
                if attr in _PT_ATTRS:
                    sb["pt"].append((attr, addr))
                if attr in ("shutter", "strobe"):
                    sb["strobe"].append((ch, addr, {}))
        except Exception:
            sb["ok"] = False
        # Verfeinerter Render-Typ: par_bar/mover_bar/spider werden von
        # moving_head getrennt — dieselbe zentrale Quelle wie das 3D-Modell
        # (viz_model_for), damit 2D-Symbol und 3D-Render nicht driften (FM-6/7).
        _base_type = fixture.fixture_type or "par"
        try:
            sb["render_type"] = viz_model_for(fixture) or _base_type
        except Exception:
            sb["render_type"] = _base_type
        # VIZ-53: Ring-Segmente eines Pixel-Kopfs stehen in den Kanaelen des
        # GEPATCHTEN Geraets — dieselbe Funktion beliefert die 3D-Nutzlast.
        sb["ring"] = 0
        if sb["render_type"] == "pixel_head":
            try:
                sb["ring"] = pixel_ring_segments(fixture)
            except Exception:
                sb["ring"] = 0
        # VIZ-116: Bauform/Raster einer Assistenten-Matrix fuers 2D-Symbol —
        # dieselbe Quelle wie das 3D-Modell (VIZ-114).
        sb["mform"] = {}
        if sb["render_type"] == "matrix":
            try:
                sb["mform"] = matrix_form_for(fixture)
            except Exception:
                sb["mform"] = {}
        elif sb["render_type"] == "screen":
            try:
                sb["mform"] = bildschirm_glyph_form(fixture)
            except Exception:
                sb["mform"] = {}
        sb["pr"] = float(getattr(fixture, "pan_range_deg", 540) or 540)
        sb["tr"] = float(getattr(fixture, "tilt_range_deg", 270) or 270)
        # VIZ-55: effektiver Nullpunkt (inkl. Einmess-Versatz), dieselbe Quelle
        # wie Zielen und 3D.
        sb["pz"], sb["tz"] = effektive_nullpunkte(fixture)
        self._steckbriefe[fixture.fid] = sb
        return sb

    @staticmethod
    def _display_frame(om, u):
        """WYSIWYG: zuletzt gesendeter Frame (nach Grand Master/Blackout/
        NOT-AUS-Masken) oder ``None`` (kein Output-Manager/noch nichts
        gesendet) -> der Aufrufer faellt auf den Rohpuffer zurueck."""
        if om is None:
            return None
        try:
            f = om.get_display_frame(u)
        except Exception:
            return None
        return f if isinstance(f, (bytes, bytearray)) and f else None

    def _wert_leser(self):
        """Liest DMX-Werte EINES Bilds — WYSIWYG aus dem Display-Frame des
        Output-Managers (was wirklich rausgeht: Blackout, Grand Master,
        NOT-AUS-Masken), solange noch keiner gesendet wurde aus dem Rohpuffer:
        je Universum einmal ``get_all()`` (ein Lock statt einer je Kanal),
        sonst ``get_channel``. Liefert ``None``, wenn es das Universum nicht
        gibt."""
        unis = self._state.universes
        om = getattr(self._state, "output_manager", None)
        puffer: dict = {}

        def lese(u, addr):
            b = puffer.get(u)
            if b is None:
                uni = unis.get(u)
                if not uni:
                    return None
                b = self._display_frame(om, u)
                if b is None:
                    ga = getattr(uni, "get_all", None)
                    b = ga() if ga is not None else uni
                puffer[u] = b
            if isinstance(b, (bytes, bytearray)):
                return b[addr - 1]
            return b.get_channel(addr)
        return lese

    def _farbe_aus_steckbrief(self, sb: dict, lese) -> tuple[QColor, int]:
        """Wie :meth:`_fixture_color_and_intensity`, aus dem Steckbrief."""
        try:
            if not sb["ok"] or lese(sb["uni"], 1) is None:
                return QColor(60, 60, 60), 0
            uni = sb["uni"]
            attrs = {a: lese(uni, addr) for a, addr in sb["farbe"]}
            r, g, b = visual_rgb(attrs, sb["kanaele"])
            return QColor(r, g, b), visual_intensity(attrs, sb["kanaele"])
        except Exception:
            return QColor(60, 60, 60), 0

    def _strobe_aus_steckbrief(self, sb: dict, lese, vorab,
                               leuchtet: bool = True) -> tuple[float, bool]:
        """Wie :meth:`_get_strobe_info` mit ``vorab``, aus dem Steckbrief;
        ``_strobe_hz`` je Kanal und Wert gemerkt."""
        freq_hz = 0.0
        try:
            if sb["strobe"] and lese(sb["uni"], 1) is not None:
                for ch, addr, memo in sb["strobe"]:
                    val = lese(sb["uni"], addr)
                    hz = memo.get(val)
                    if hz is None:
                        hz = memo[val] = _strobe_hz(ch, val)
                    freq_hz = max(freq_hz, hz)
        except Exception:
            pass
        rechteck = freq_hz == 0.0
        if rechteck:
            freq_hz = vorab["square"].get(sb["fp"][0], 0.0)
        if freq_hz == 0.0:
            return 0.0, True
        if leuchtet:
            self._strobe_gesehen(freq_hz)   # UI-130: schnellerer Takt
        return freq_hz, self._blink_an(freq_hz, rechteck)

    # ── VIZ-104: Blinken im Bildtakt ─────────────────────────────────────────
    # Bis zur Sichtprobe vom 2026-10-12 wurde die Phase je Bild aus der Uhr
    # abgetastet (``time.time() * hz``). Bei 10 Bildern/s und einem Strobe von
    # 5-20 Hz ist das eine Schwebung: die Ansicht blinkte langsam und
    # unregelmaessig (~0,7 s an, lange aus), ohne Bezug zur gemeldeten
    # Frequenz. Jetzt zaehlt die Ansicht ihre Takt-Bilder, und Periode und
    # Blitzlaenge sind ganze Bilder (``core.strobe.blitz_bilder`` — dieselbe
    # Rechnung und derselbe Deckel wie im 3D). Bei 10 Bildern/s heisst das:
    # hoechstens 3,3 Blitze je Sekunde (ein Bild an, zwei aus), darunter die
    # gemeldete Frequenz. Ein Zaehler fuer alle Geraete — gleiche Frequenz
    # blinkt gemeinsam.

    def _strobe_bildrate(self) -> float:
        """Takt-Bilder je Sekunde: der Timer, gebremst durch UI-86."""
        abstand = self._takt_ms() / 1000.0
        try:
            abstand = max(abstand, self._bild_abstand_s())
        except Exception:
            pass
        return 1.0 / abstand

    def _blink_an(self, freq_hz: float, rechteck: bool = False) -> bool:
        """Leuchtet ein mit ``freq_hz`` blinkendes Geraet im laufenden Bild?
        ``rechteck``: Rechteck-Effekt auf dem Dimmer (halb an, halb aus) statt
        Shutter-Strobe (kurzer Blitz)."""
        return _blitz_an(getattr(self, "_strobe_bild", 0), freq_hz,
                         self._strobe_bildrate(),
                         tast=0.5 if rechteck else _STROBE_TAST)

    # ── Paint ─────────────────────────────────────────────────────────────────

    def _ist_vollbild(self, event) -> bool:
        """Zeichnet dieses Ereignis die ganze SICHTBARE Flaeche neu?"""
        try:
            sichtbar = self.visibleRegion().boundingRect()
            return sichtbar.isEmpty() or event.rect().contains(sichtbar)
        except Exception:
            return True

    def _takt_bild_zaehlen(self) -> None:
        """UI-135: am Anfang jedes Zeichnens - steht ein Takt-Bild aus, zaehlt
        es JETZT, genau einmal. Bis dahin zaehlte ``_on_render_tick`` selbst:
        feuerte der Zeitgeber zweimal, bevor gezeichnet war (UI-Thread kurz
        belegt), stand der Zaehler zwei Bilder weiter fuer EIN gezeichnetes
        Bild. Traf das uebersprungene Bild den Blitz (bei der kleinsten Periode
        ein Bild von dreien), fiel der Blitz aus - gemessen (16.11., Windows
        x64, 250 %, 68 blinkende Geraete) war rund jeder zwanzigste
        Blitzabstand doppelt so lang."""
        if getattr(self, "_takt_bild_offen", False):
            self._takt_bild_offen = False
            self._strobe_bild = getattr(self, "_strobe_bild", 0) + 1

    def paintEvent(self, event):
        self._takt_bild_zaehlen()
        # UI-86: Zeichenzeit messen — nur volle Bilder, ein Teil-Repaint (z. B.
        # unter der Minimap) ist billiger und wuerde die Rate schoenrechnen.
        voll = self._ist_vollbild(event)
        t0 = self._uhr()
        try:
            self._zeichne(event, voll)
        finally:
            if voll:
                self._zeichenzeiten.append(max(0.0, self._uhr() - t0))

    # ── UI-88: Zwischenbild in Geraetepixeln ─────────────────────────────────
    # Der Kachel-Cache (VIZ-78) gilt nur, wenn der Painter ohne skalierte
    # Umlenkung in ein 8-Bit-Ziel zeichnet — also bei Pixeldichte 1. Auf einem
    # Bildschirm mit 125–300 % fiel er komplett aus: jede Ellipse wurde je Bild
    # neu gerastert (gemessen bei 250 %, 80 Geraete: 278 Ellipsen, 40 von 83 ms).
    # Bei Pixeldichte != 1 zeichnet die Flaeche deshalb zuerst in ein eigenes
    # Bild in GERAETEPIXELN (Pixeldichte als gewoehnliche Skalierung der
    # Weltmatrix, keine Umlenkung) und legt es danach 1:1 auf das Fenster. Im
    # Zwischenbild gelten genau die Bedingungen von Pixeldichte 1 — der Cache
    # greift wieder, bitgleich zum direkten Zeichnen in dieses Bild.
    #
    # Obergrenze wie beim Hintergrund-Cache: passt der neu zu zeichnende
    # Bereich nicht darunter, wird direkt gezeichnet wie bisher.
    ZWISCHENBILD_MAX_PIXEL = 9_000_000      # <= 0 schaltet das Zwischenbild ab

    def _zwischenbild(self, rect: QRect):
        """``(Bild, x0, y0, dpr)`` fuer den Bereich ``rect`` (Widget-Koordinaten)
        oder ``None`` = direkt zeichnen (Pixeldichte 1, Bereich leer/zu gross).
        ``x0, y0`` = linke obere Ecke des Bilds in Geraetepixeln der Flaeche."""
        if self.ZWISCHENBILD_MAX_PIXEL <= 0:
            return None
        try:
            dpr = float(self.devicePixelRatioF()) or 1.0
        except Exception:
            return None
        if dpr == 1.0:
            return None
        x0, y0 = math.floor(rect.x() * dpr), math.floor(rect.y() * dpr)
        w = math.ceil((rect.x() + rect.width()) * dpr) - x0
        h = math.ceil((rect.y() + rect.height()) * dpr) - y0
        if w <= 0 or h <= 0 or w * h > self.ZWISCHENBILD_MAX_PIXEL:
            return None
        img = self._zb
        if img is None or img.width() != w or img.height() != h:
            neu = QImage(w, h, QImage.Format.Format_RGB32)
            if neu.isNull():
                return None
            # Das groesste Bild bleibt (volles Bild je Takt); ein kleineres
            # (Teil-Repaint unter der Minimap) ist ein Wegwerf-Bild.
            if img is None or w * h >= img.width() * img.height():
                self._zb = neu
            img = neu
        return img, x0, y0, dpr

    def _zeichne(self, event, _voll: bool = True) -> None:
        zb = self._zwischenbild(event.rect())
        if zb is None:
            painter = QPainter(self)
            try:
                self._zeichne_inhalt(painter, event, _voll, False)
            finally:
                painter.end()
            return
        img, x0, y0, dpr = zb
        painter = QPainter(img)
        try:
            painter.translate(-x0, -y0)
            painter.scale(dpr, dpr)
            self._zeichne_inhalt(painter, event, _voll, True)
        finally:
            painter.end()
        ziel = QPainter(self)
        try:
            # 1:1 in Geraetepixeln: das Bild traegt dafuer kurz die Pixeldichte
            # des Fensters (wie der Hintergrund-Cache).
            img.setDevicePixelRatio(dpr)
            ziel.drawImage(QPointF(x0 / dpr, y0 / dpr), img)
        finally:
            ziel.end()
            img.setDevicePixelRatio(1.0)

    def _hintergrund_1zu1(self, painter: QPainter, bg: QImage) -> bool:
        """UI-88: den Hintergrund-Cache als reine Kopie ins Zwischenbild legen.

        Mit Pixeldichte am Bild und Skalierung am Painter nimmt Qt den Weg fuer
        skalierte Bilder (je Pixel abgetastet) — obwohl 1:1 herauskommt. Hier
        liegen beide in Geraetepixeln; ohne Matrix ist es ein Kopieren. Liefert
        ``False``, wenn die Lage kein ganzer Geraetepixel ist (dann zeichnet
        der Aufrufer wie bisher)."""
        wt = painter.worldTransform()
        dpr = bg.devicePixelRatio()
        x = self._bg_rect.x() * dpr + wt.dx()
        y = self._bg_rect.y() * dpr + wt.dy()
        if abs(x - round(x)) > 1e-6 or abs(y - round(y)) > 1e-6:
            return False
        bg.setDevicePixelRatio(1.0)
        try:
            painter.setWorldTransform(_IDENTITAET)
            painter.drawImage(QPoint(round(x), round(y)), bg)
        finally:
            painter.setWorldTransform(wt)
            bg.setDevicePixelRatio(dpr)
        return True

    def _zeichne_inhalt(self, painter: QPainter, event, _voll: bool,
                        einrasten: bool) -> None:
        """Zeichnet den Inhalt mit ``painter`` — direkt auf die Flaeche oder
        ins Zwischenbild (``einrasten``: Symbole auf ganze Geraetepixel)."""
        # VIZ-70: statischer Hintergrund aus dem Pixmap-Cache (1:1 in
        # Geraetepixeln, VOR Skalierung/Antialiasing) — sonst direkt wie bisher.
        # UI-86: bei grosser Flaeche deckt er nur den sichtbaren Ausschnitt ab.
        bg = self._hintergrund_pixmap(event.rect())
        if bg is not None and not (einrasten and self._hintergrund_1zu1(painter, bg)):
            painter.drawImage(self._bg_rect.topLeft(), bg)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(self.zoom, self.zoom)
        # UI-88: im Zwischenbild bekommt ``draw`` die Zeichen-Hinweise mit
        # (einmal je Bild gelesen) und rastet die Symbole ein.
        _einr = painter.renderHints() if einrasten else None
        # Bereichs-Beschriftungen bildschirm-konstant halten (Painter ist skaliert)
        tscale = 1.0 / self.zoom if self.zoom > 0 else 1.0
        if bg is None:
            self._zeichne_hintergrund(painter, tscale)
        else:
            self._zeichne_hintergrund(painter, tscale, flaechen=False)

        # VIZ-70: nur Geraete im neu zu zeichnenden Bereich bearbeiten (Scroll-
        # Ausschnitt, Teil-Repaint unter der Minimap). Rand in Weltkoordinaten
        # grosszuegig: Symbol (<1x size), Ringe, Beam, Label/%/FX (bildschirm-
        # konstant, daher x tscale). Ausgewaehlte Geraete werden nie
        # uebersprungen (Info-Box).
        # Nur ein Bild, das die ganze SICHTBARE Flaeche neu zeichnet, darf
        # entscheiden, ob noch etwas animiert ist (``_voll``).
        try:
            _er = event.rect()
            _rand = self._fixture_size * 1.5 + 150 * tscale
            _clip = QRectF(_er.x() / self.zoom - _rand, _er.y() / self.zoom - _rand,
                           _er.width() / self.zoom + 2 * _rand,
                           _er.height() / self.zoom + 2 * _rand)
        except Exception:
            _clip = None

        # Fixtures
        try:
            fixtures = self._state.get_patched_fixtures()
        except Exception:
            fixtures = []
        # Falls neue Fixtures dazugekommen sind - Auto-Layout
        new_fids = [f.fid for f in fixtures if f.fid not in self._positions]
        if new_fids:
            self._load_positions()

        anim_phase = time.time() % 2.0 / 2.0  # 0..1 über 2 Sekunden (0.5 Hz)
        running = self._running_functions()  # einmal pro Frame statt pro Fixture
        vorab = self._effekt_vorab(running)  # VIZ-70: Effekt-Zuordnung je Bild
        animiert = False
        info_box_data = None  # (fixture, color, intensity, pan, tilt, effects, x, y)
        # VIZ-116 (6): Abstand der immer voll beschrifteten Geraete untereinander.
        _vorn = set(self._selected_fids) | set(self._teil_fids) | set(self._highlight_fids)
        # Zwischengespeichert: bei Strg+A ueber ein grosses Rig waere das je
        # Bild O(n^2); neu gerechnet nur, wenn Auswahl oder deren Lage wechselt.
        _vorn_gap: dict = {}
        if len(_vorn) > 1:
            _schl = tuple(sorted((f, self._positions.get(f)) for f in _vorn))
            _cache = getattr(self, "_vorn_gap_cache", None)
            if _cache is not None and _cache[0] == _schl:
                _vorn_gap = _cache[1]
            else:
                _vorn_gap = abstaende_unter(self._positions, _vorn)
                self._vorn_gap_cache = (_schl, _vorn_gap)

        lese = self._wert_leser()
        fp_map, self._tick_fp = self._tick_fp, None
        # UI-88: Steckbriefe altern einzeln; dieses Bild frischt hoechstens
        # einen Teil auf (siehe STECKBRIEF_BILDER).
        self._sb_uhr = time.monotonic() - self._steckbrief_zeit
        self._sb_rest = max(1, -(-len(fixtures) // max(1, self.STECKBRIEF_BILDER)))
        for fixture in fixtures:
            if fixture.fid not in self._positions:
                continue
            x, y = self._positions[fixture.fid]
            if (_clip is not None and not _clip.contains(x, y)
                    and fixture.fid not in self._selected_fids):
                continue    # ausserhalb des Neuzeichen-Bereichs
            sb = self._steckbrief(fixture, fp_map)
            color, intensity = self._farbe_aus_steckbrief(sb, lese)
            pan = tilt = 128
            try:
                if sb["pt"] and lese(sb["uni"], 1) is not None:
                    _pt = {a: lese(sb["uni"], addr) for a, addr in sb["pt"]}
                    # VIZ-55: DRAHT -> MODELL wie im 3D (visualizer_service): die
                    # Ausgabestufe hat invert/swap angewandt, die 2D-Winkelformel
                    # kennt sie nicht — ohne Ruecknahme stand der Beam bei solchen
                    # Geraeten gespiegelt, und der Einmess-Versatz (Modellraum)
                    # bekam das falsche Vorzeichen. Feinkanal wie im 3D mit.
                    _pt = unapply_pan_tilt_orientation(fixture, _pt)
                    pan = _pt.get("pan", 128) + (_pt.get("pan_fine", 0) or 0) / 256.0
                    tilt = _pt.get("tilt", 128) + (_pt.get("tilt_fine", 0) or 0) / 256.0
            except Exception:
                pass
            strobe_hz, blink_on = self._strobe_aus_steckbrief(
                sb, lese, vorab, self._leuchtet(color, intensity))
            effects = self._get_active_effects(fixture.fid, strobe_hz, running, vorab)
            if effects or strobe_hz != 0.0:
                animiert = True
            _render_type = sb["render_type"]
            _ring = sb["ring"]
            _pr, _tr = sb["pr"], sb["tr"]
            _pz, _tz = sb["pz"], sb["tz"]
            # UI-26: Label-Detailgrad aus dem Bildschirm-Nachbarabstand. Selektierte
            # oder hervorgehobene Fixtures bekommen IMMER das volle Label (der Nutzer
            # will genau die sehen), unabhaengig von der Dichte.
            _gap = self._nn_gap.get(fixture.fid, 1e9) * self.zoom
            _lod = _lod_for_screen_gap(_gap)
            _teil = fixture.fid in self._teil_fids
            if (fixture.fid in self._selected_fids or _teil
                    or fixture.fid in self._highlight_fids):
                _lod = 0
                # Der Nutzer will genau dieses Geraet lesen — den Namen aber nur,
                # wenn er nicht in den eines ebenfalls ausgewaehlten Nachbarn
                # laeuft (VIZ-116); sonst Nummer wie bei den uebrigen.
                _gap = _vorn_gap.get(fixture.fid, 1e9) * self.zoom
            # DEMO-9: LOD 1 -> Nummer; LOD 0 -> Name nur, wenn er neben den
            # Nachbarn passt, sonst Kuerzel + Nummer.
            label, _ist_name = buehnen_label_waehlen(sb, _lod, _gap)
            FixtureRenderer.draw(
                painter, _render_type, x, y,
                self._fixture_size, color, intensity, label,
                selected=(fixture.fid in self._selected_fids or _teil),
                pan=pan, tilt=tilt,
                effects=effects, anim_phase=anim_phase,
                blink_off=not blink_on,
                highlighted=(fixture.fid in self._highlight_fids),
                zoom=self.zoom,
                pan_range_deg=_pr, tilt_range_deg=_tr,
                pan_zero_dmx=_pz, tilt_zero_dmx=_tz,
                lod=_lod, ring_segments=_ring, einrasten=_einr,
                ist_name=_ist_name, matrix_form=sb.get("mform"),
            )
            # Info-Box für genau ein selektiertes Fixture vorbereiten
            if fixture.fid in self._selected_fids and len(self._selected_fids) == 1:
                # Render-Typ mitgeben: die Info-Box muss dieselbe Quelle nutzen
                # wie das Glyph, sonst zeigt der Strahl eine Richtung an, ueber
                # die die Box schweigt (A3D-21).
                info_box_data = (fixture, color, intensity, pan, tilt, effects,
                                 x, y, _render_type)

        # VIZ-70: Pulsring/Blinken aendern das Bild ohne neue Werte -> der
        # Takt muss weiter zeichnen. Ein Teil-Repaint sieht nicht alle
        # sichtbaren Geraete; dort nur einschalten, nie ausschalten.
        if _voll:
            self._animiert = animiert
        elif animiert:
            self._animiert = True

        # Info-Box über allem zeichnen
        if info_box_data:
            self._draw_info_box(painter, *info_box_data)

        # Rubber-Band-Auswahlrahmen (Phase 7b)
        if self._band_rect is not None:
            painter.setBrush(QBrush(QColor(80, 160, 255, 40)))
            band_pen = QPen(QColor(120, 180, 255), 1, Qt.PenStyle.DashLine)
            painter.setPen(band_pen)
            painter.drawRect(self._band_rect)

    # ── Maus-Events ───────────────────────────────────────────────────────────

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._pinch is not None:
                return      # UI-117: zwei Finger liegen schon (Pinch)
            self._sperre_bis_los = False
            self._band_wartet = False
            self._band_bewegt = False
            self._geraet_timer.stop()
            self._geraet_wartet = None
            self.setFocus()  # Tastaturfokus holen (Esc = Auswahl leeren)
            self._finger.druck(event)
            pos = self._to_world(event.position())
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            hit = self._fixture_at(pos)

            if hit is not None and self._finger.touch:
                # UI-117 Nachbesserung: am Finger waehlt ein Druck auf ein
                # Geraet erst beim Tippen (Loslassen) oder nach langem Druck
                # (Verschieben, Menue). Ein Wisch, der auf einem Geraet
                # beginnt, verschiebt nur die Ansicht und laesst die (globale)
                # Auswahl stehen — wie in den Listen (UI-110).
                self._geraet_wartet = (hit, QPointF(pos), shift)
                self._geraet_timer.start(int(LANG_DRUCK_S * 1000))
                return

            if hit is not None:
                self._druck_auf_geraet(hit, pos, shift)
                return

            if self._finger.touch and not shift:
                # UI-117 (D-01): am Finger verschiebt ein Wisch ins Leere die
                # Ansicht; den Rahmen gibt es erst nach langem Druck, Tippen
                # leert die Auswahl beim Loslassen (nicht schon beim Aufsetzen).
                self._band_origin = QPointF(pos)
                self._band_rect = None
                self._band_wartet = True
                self._band_glob = QPointF(event.globalPosition())
                return

            # Klick ins Leere → Rubber-Band starten
            # (im Mehrfachauswahl-Modus NICHT leeren, damit man additiv sammeln kann)
            if not shift and not self._multi_select_mode:
                self._selected_fids = []
                self._emit_selection()
            self._band_origin = QPointF(pos)
            self._band_rect = QRectF(pos, pos)
            self.update()

    def _druck_auf_geraet(self, hit: int, pos: QPointF, shift: bool) -> None:
        """Druck auf ein Geraet: waehlen/umschalten, Verschieben vorbereiten
        (Maus sofort beim Druecken, am Finger erst beim Tippen oder nach
        langem Druck — ``_geraet_wartet``)."""
        x, y = self._positions[hit]
        if shift or self._multi_select_mode:
            # Toggle ohne Drag (Shift ODER Touch-Mehrfachauswahl-Modus)
            if hit in self._teil_fids and hit not in self._selected_fids:
                # FM-51 C (Review): Das Geraet ist nur ueber Weiss-Segmente
                # gewaehlt und traegt den Ring der Teil-Markierung. Umschalten
                # heisst hier ABWAEHLEN (seine Segment-Zellen raus) — nicht
                # hinzufuegen, sonst wuerde aus dem Segment das ganze Geraet.
                self._teil_auswahl_entfernen(hit)
                self.fixture_clicked.emit(hit)
                self.update()
                return
            if hit in self._selected_fids:
                self._selected_fids.remove(hit)
            else:
                self._selected_fids.append(hit)
            self._emit_selection()
            self.fixture_clicked.emit(hit)
            self.update()
            return
        elif hit in self._selected_fids and len(self._selected_fids) > 1:
            # Multi-Drag starten (Auswahl unveraendert)
            self._multi_mouse_start = QPointF(pos)
            self._multi_moved = False
            self._multi_drag_start = {
                fid: self._positions[fid]
                for fid in self._selected_fids
                if fid in self._positions
            }
        else:
            # Einzel-Select + Einzel-Drag
            self._selected_fids = [hit]
            self._drag_fid = hit
            self._drag_offset = QPointF(pos.x() - x, pos.y() - y)
            self._drag_press = QPointF(pos)
            self._drag_moved = False
            self._emit_selection()
        self.fixture_clicked.emit(hit)
        self.update()

    def _geraet_freigeben(self) -> None:
        """UI-117 Nachbesserung: vorgemerkter Fingerdruck auf ein Geraet wird
        wirksam (Tippen oder langer Druck ohne Wisch)."""
        self._geraet_timer.stop()
        w, self._geraet_wartet = self._geraet_wartet, None
        if w is None:
            return
        hit, pos, shift = w
        if hit in self._positions:
            self._druck_auf_geraet(hit, pos, shift)

    def _geraet_lang(self) -> None:
        """Zeitgeber: Finger lag ``LANG_DRUCK_S`` still auf dem Geraet."""
        if (self._geraet_wartet is None or self._finger._bewegt
                or self._pinch is not None or self._sperre_bis_los):
            return
        self._geraet_freigeben()

    def lang_druck_menue_erlaubt(self) -> bool:
        """UI-115 Nachbesserung: ein laufendes Verschieben gewinnt gegen das
        Lang-Druck-Menue (UI-114). Hat der Finger nach der Freigabe
        (FingerHalten, 0,45 s) ein Geraet schon bewegt, oeffnet sich bei 0,6 s
        kein Menue mehr — sonst saehe man ein Menue und haette zugleich eine
        gespeicherte Verschiebung."""
        if self._drag_fid is not None and self._drag_moved:
            return False
        if self._multi_drag_start is not None and self._multi_moved:
            return False
        if self._band_origin is not None and not self._band_wartet and self._band_bewegt:
            return False        # UI-117: Rahmen wird gezogen
        if self._pinch is not None or self._sperre_bis_los:
            return False        # UI-117: zwei Finger / Doppeltippen
        return True

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        """UI-117 (D-01): Doppeltippen am Finger ins Leere = Einpassen. Sonst
        (Maus, auf einem Geraet) ein Druck wie bisher."""
        if (event.button() == Qt.MouseButton.LeftButton and ist_touch(event)
                and self._pinch is None
                and self._fixture_at(self._to_world(event.position())) is None):
            self._band_origin = None
            self._band_rect = None
            self._band_wartet = False
            self._sperre_bis_los = True
            self.update()
            self.einpassen_requested.emit()
            return
        self.mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._sperre_bis_los or self._pinch is not None:
            return          # UI-117: Rest eines Zwei-Finger-Drucks/Doppeltipps
        if self._geraet_wartet is not None:
            # UI-117 Nachbesserung: Finger auf einem Geraet — Wisch verschiebt
            # die Ansicht (FingerHalten), nach langem Druck gilt der Druck.
            if not (event.buttons() & Qt.MouseButton.LeftButton):
                return
            if not self._finger.ziehen_erlaubt(event):
                if self._finger._bewegt:
                    self._geraet_timer.stop()
                    self._geraet_wartet = None
                return
            self._geraet_freigeben()
        pos = self._to_world(event.position())
        if ((self._drag_fid is not None or self._multi_drag_start is not None)
                and not self._finger.ziehen_erlaubt(event)):
            return          # UI-115: Finger ohne langen Druck verschiebt nichts
        if self._drag_fid is not None:
            if (abs(pos.x() - self._drag_press.x())
                    + abs(pos.y() - self._drag_press.y())) > 3:
                self._drag_moved = True
            self._positions[self._drag_fid] = (
                pos.x() - self._drag_offset.x(),
                pos.y() - self._drag_offset.y()
            )
            self.update()
        elif self._multi_drag_start is not None:
            dx = pos.x() - self._multi_mouse_start.x()
            dy = pos.y() - self._multi_mouse_start.y()
            if abs(dx) + abs(dy) > 3:
                self._multi_moved = True
            for fid, (sx, sy) in self._multi_drag_start.items():
                self._positions[fid] = (sx + dx, sy + dy)
            self.update()
        elif self._band_origin is not None:
            if self._band_wartet:
                # UI-117: Finger — ein sofortiger Wisch verschiebt die Ansicht
                # (FingerHalten), nach langem Druck zieht er den Rahmen.
                if not (event.buttons() & Qt.MouseButton.LeftButton):
                    return
                if not self._finger.ziehen_erlaubt(event):
                    return
                d = QPointF(event.globalPosition()) - self._band_glob
                if abs(d.x()) + abs(d.y()) < FingerHalten.schwelle():
                    return      # still gehalten: das Lang-Druck-Menue darf kommen
                self._band_wartet = False
                if not self._multi_select_mode:
                    self._selected_fids = []
                    self._emit_selection()
            self._band_rect = QRectF(self._band_origin, pos).normalized()
            if (abs(pos.x() - self._band_origin.x())
                    + abs(pos.y() - self._band_origin.y())) > 3:
                self._band_bewegt = True
            self.update()
        elif self._finger.touch and event.buttons() & Qt.MouseButton.LeftButton:
            self._finger.ziehen_erlaubt(event)  # UI-117: Wisch verschiebt die Ansicht

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self._sperre_bis_los or self._pinch is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self._sperre_bis_los = False
            return
        if self._geraet_wartet is not None:
            # UI-117 Nachbesserung: Tippen auf ein Geraet waehlt es jetzt
            # (wie ein Mausklick); nach einem Wisch bleibt alles, wie es war.
            if event.button() != Qt.MouseButton.LeftButton:
                return
            if self._finger.tipp(event):
                self._geraet_freigeben()
            else:
                self._geraet_timer.stop()
                self._geraet_wartet = None
        if self._band_wartet and self._band_origin is not None:
            # UI-117: Finger ohne Rahmen — Tippen ins Leere leert die Auswahl
            # (wie ein Mausklick), ein Wisch (Ansicht verschoben) laesst sie.
            self._band_wartet = False
            self._band_origin = None
            self._band_rect = None
            if self._finger.tipp(event) and not self._multi_select_mode:
                self._selected_fids = []
                self._emit_selection()
            self.update()
            if self._nachziehen_offen:
                self._positionen_nachziehen()
            return
        if self._drag_fid is not None:
            # Einzel-Drag: nur bei echter Bewegung snappen + persistieren
            # (ein reiner Klick darf das Fixture nicht versetzen / dirty machen).
            if self._drag_moved and self._drag_fid in self._positions:
                x, y = self._positions[self._drag_fid]
                x, y = self._snap(x, y)
                self._positions[self._drag_fid] = (x, y)
                self._verschiebung_uebernehmen([self._drag_fid])
            self._drag_fid = None
            self._drag_moved = False
        elif self._multi_drag_start is not None:
            # Multi-Drag: nur bei echter Bewegung snappen + persistieren
            if self._multi_moved:
                for fid in self._multi_drag_start:
                    if fid in self._positions:
                        self._positions[fid] = self._snap(*self._positions[fid])
                self._verschiebung_uebernehmen(list(self._multi_drag_start))
            self._multi_drag_start = None
            self._multi_mouse_start = None
            self._multi_moved = False
            self.update()
        elif self._band_origin is not None:
            # Rubber-Band abschliessen: Fixtures in Rechteck auswaehlen
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._select_in_rect(self._band_rect,
                                 additive=(shift or self._multi_select_mode))
            self._band_origin = None
            self._band_rect = None
            self.update()
        if self._nachziehen_offen:
            self._positionen_nachziehen()      # VIZ-106: waehrend des Drags verpasst

    # ── UI-117: zwei Finger (Pinch-Zoom, Verschieben) ────────────────────────

    def _bildlauf(self) -> QScrollArea | None:
        w = self.parentWidget()
        while w is not None and not isinstance(w, QScrollArea):
            w = w.parentWidget()
        return w

    def _finger_aktion_abbrechen(self) -> None:
        """Laufendes Ein-Finger-Verschieben/Rahmen ohne Folgen beenden."""
        if self._drag_fid is not None and self._drag_fid in self._positions and self._drag_moved:
            self._positions[self._drag_fid] = (self._drag_press.x() - self._drag_offset.x(),
                                               self._drag_press.y() - self._drag_offset.y())
        if self._multi_drag_start is not None and self._multi_moved:
            for fid, xy in self._multi_drag_start.items():
                if fid in self._positions:
                    self._positions[fid] = xy
        self._drag_fid = None
        self._drag_moved = False
        self._multi_drag_start = None
        self._multi_mouse_start = None
        self._multi_moved = False
        self._band_origin = None
        self._band_rect = None
        self._band_wartet = False
        self._band_bewegt = False
        self._geraet_timer.stop()
        self._geraet_wartet = None
        self.update()

    @staticmethod
    def _abstand(a: QPointF, b: QPointF) -> float:
        d = a - b
        return max(1.0, math.hypot(d.x(), d.y()))

    def zwei_finger_start(self, a: QPointF, b: QPointF) -> None:
        """Zwei Finger liegen (``ziehen_scrollen``): die Weltstelle unter
        ihrer Mitte bleibt beim Zoomen und Verschieben unter der Mitte."""
        self._finger_aktion_abbrechen()
        self._sperre_bis_los = True
        mitte = (a + b) / 2
        self._pinch_mitte = QPointF(mitte)
        fokus = self._to_world(QPointF(self.mapFromGlobal(mitte)))
        self._pinch = (self.zoom, self._abstand(a, b), fokus)

    def zwei_finger_zug(self, a: QPointF, b: QPointF) -> None:
        if self._pinch is None:
            return
        z0, d0, fokus = self._pinch
        z = max(0.25, min(4.0, z0 * self._abstand(a, b) / d0))
        if abs(z - self.zoom) > 1e-6:
            self.set_zoom(z)
        self._pinch_mitte = (a + b) / 2
        self._fokus_halten(fokus, self._pinch_mitte)

    def zwei_finger_ende(self) -> None:
        if self._pinch is None:
            return
        _z0, _d0, fokus = self._pinch
        self._pinch = None
        pct = int(max(25, min(400, round(self.zoom * 100))))
        self.set_zoom(pct / 100.0)
        self._fokus_halten(fokus, self._pinch_mitte)
        self.zoom_requested.emit(pct)      # LiveView: Regler, Anzeige, Speichern

    # ── UI-83: Halten + Antippen = Mehrfachauswahl ───────────────────────────

    def _geraet_bei(self, glob: QPointF):
        return self._fixture_at(self._to_world(QPointF(self.mapFromGlobal(glob))))

    def halten_antippen_start(self, glob: QPointF) -> bool:
        """Ein Finger liegt still auf einem Geraet, ein zweiter setzt auf
        (``ziehen_scrollen``): das gehaltene Geraet kommt in die Auswahl
        (eine Auswahl, zu der es schon gehoert, bleibt), der Rest dieses
        Drucks verschiebt nichts und waehlt nichts mehr um."""
        if self._pinch is not None:
            return False
        hit = self._geraet_bei(glob)
        if hit is None:
            return False
        self._finger_aktion_abbrechen()        # Zug/Rahmen/Vormerkung ohne Folgen
        self._sperre_bis_los = True
        if hit not in self._selected_fids:
            self._selected_fids = [hit]
            self._emit_selection()
            self.fixture_clicked.emit(hit)
        self.update()
        return True

    def halten_antippen(self, glob: QPointF) -> None:
        """Weiterer Finger tippt ein Geraet an: dazu bzw. heraus (wie
        Umschalt-Klick)."""
        hit = self._geraet_bei(glob)
        if hit is None or hit not in self._positions:
            return
        self._druck_auf_geraet(hit, self._to_world(QPointF(self.mapFromGlobal(glob))), True)

    def _fokus_halten(self, fokus: QPointF, mitte_glob: QPointF) -> None:
        area = self._bildlauf()
        if area is None:
            return
        m = QPointF(area.viewport().mapFromGlobal(mitte_glob))
        area.horizontalScrollBar().setValue(round(fokus.x() * self.zoom - m.x()))
        area.verticalScrollBar().setValue(round(fokus.y() * self.zoom - m.y()))

    # ── Tastatur / Mausrad / Kontextmenue ─────────────────────────────────────

    def keyPressEvent(self, event):
        """Esc leert die Auswahl (und das Gruppen-Highlight)."""
        if event.key() == Qt.Key.Key_Escape and (self._selected_fids
                                                  or self._highlight_fids):
            self._selected_fids = []
            self._highlight_fids = set()
            self._emit_selection()
            self.update()
            event.accept()
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event):
        """Strg+Mausrad zoomt (über die LiveView, die Slider/Persistenz pflegt);
        ohne Strg läuft das Ereignis an die ScrollArea (normales Scrollen)."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            step = 10 if event.angleDelta().y() > 0 else -10
            new_pct = int(max(25, min(400, round(self.zoom * 100) + step)))
            self.zoom_requested.emit(new_pct)
            event.accept()
        else:
            event.ignore()

    def contextMenuEvent(self, event):
        """Rechtsklick: trifft er ein (noch nicht ausgewähltes) Fixture, wird es
        selektiert; danach baut die LiveView das Menü (Gruppe / Auswahl leeren)."""
        pos = self._to_world(QPointF(event.pos()))
        hit = self._fixture_at(pos)
        if hit is not None and hit not in self._selected_fids:
            self._selected_fids = [hit]
            self._emit_selection()
            self.update()
        self.context_menu_requested.emit(
            hit if hit is not None else -1, event.globalPos())


# ── Minimap / Navigator ───────────────────────────────────────────────────────

class Minimap(QWidget):
    """Schwebende Minimap unten rechts im Viewport — zeigt Welt + Viewport-Ausschnitt."""

    def __init__(self, scroll: QScrollArea, canvas: "StageCanvas", parent=None):
        super().__init__(parent)
        self._scroll = scroll
        self._canvas = canvas
        self.setFixedSize(170, 120)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setStyleSheet(
            "background: rgba(10, 12, 22, 210); border: 1px solid #334; border-radius: 5px;"
        )
        # VIZ-70: nur neu zeichnen, wenn sich Inhalt (Positionen, Ausschnitt,
        # Welt/Zoom) aendert — die halbtransparente Minimap liegt UEBER der
        # Canvas, jedes Neuzeichnen zieht dort ein Teil-Repaint der Canvas nach.
        self._last_sig: tuple | None = None
        self._repaint_timer = QTimer(self)
        self._repaint_timer.timeout.connect(self._on_repaint_tick)
        self._repaint_timer.start(200)

    def _on_repaint_tick(self) -> None:
        try:
            if not self.isVisible():
                return
            win = self.window()
            if win is not None and win.isMinimized():
                return
            c = self._canvas
            vp = self._scroll.viewport()
            sig = (tuple(c._positions.items()), c.world_w, c.world_h, c.zoom,
                   self._scroll.horizontalScrollBar().value(),
                   self._scroll.verticalScrollBar().value(),
                   vp.width(), vp.height(), self.width(), self.height())
        except (RuntimeError, AttributeError):
            return
        if sig == self._last_sig:
            return
        self._last_sig = sig
        self.update()

    def set_active(self, on: bool) -> None:
        """Startet/stoppt das Repaint-Timer der Minimap (Pause im Hintergrund)."""
        try:
            if on:
                self._last_sig = None
                if not self._repaint_timer.isActive():
                    self._repaint_timer.start(200)
            else:
                self._repaint_timer.stop()
        except (RuntimeError, AttributeError):
            pass

    def _scale(self) -> float:
        """Welt→Minimap-Faktor (mit 6 px Rand)."""
        margin = 6
        sx = (self.width() - margin * 2) / max(1, self._canvas.world_w)
        sy = (self.height() - margin * 2) / max(1, self._canvas.world_h)
        return min(sx, sy)

    def _margin_xy(self, scale: float) -> tuple[float, float]:
        """Gibt (mx, my) zurueck, damit die Welt zentriert auf der Minimap liegt."""
        map_w = self._canvas.world_w * scale
        map_h = self._canvas.world_h * scale
        mx = (self.width() - map_w) / 2
        my = (self.height() - map_h) / 2
        return mx, my

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Hintergrund
        painter.fillRect(self.rect(), QColor(10, 12, 22, 210))
        painter.setPen(QPen(QColor("#334"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 5, 5)

        scale = self._scale()
        mx, my = self._margin_xy(scale)
        canvas = self._canvas
        zoom = max(0.001, canvas.zoom)

        # Welt-Rechteck
        world_rect = QRectF(mx, my, canvas.world_w * scale, canvas.world_h * scale)
        painter.setPen(QPen(QColor("#445"), 1))
        painter.setBrush(QBrush(QColor(20, 22, 35, 180)))
        painter.drawRect(world_rect)

        # Fixture-Punkte (Welt-Koordinaten → Minimap-Koordinaten)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(180, 200, 255, 200)))
        for (fx, fy) in canvas._positions.values():
            px = mx + fx * scale
            py = my + fy * scale
            painter.drawEllipse(QPointF(px, py), 2.0, 2.0)

        # Viewport-Rechteck (sichtbarer Ausschnitt)
        hbar = self._scroll.horizontalScrollBar()
        vbar = self._scroll.verticalScrollBar()
        vp = self._scroll.viewport()
        vp_world_x = hbar.value() / zoom
        vp_world_y = vbar.value() / zoom
        vp_world_w = vp.width() / zoom
        vp_world_h = vp.height() / zoom
        vp_rect = QRectF(
            mx + vp_world_x * scale,
            my + vp_world_y * scale,
            vp_world_w * scale,
            vp_world_h * scale,
        )
        painter.setPen(QPen(QColor(255, 220, 60, 200), 1.5))
        painter.setBrush(QBrush(QColor(255, 220, 60, 18)))
        painter.drawRect(vp_rect)

        painter.end()

    def _navigate_to(self, mx_widget: float, my_widget: float) -> None:
        """Scrollt die ScrollArea so, dass Minimap-Klickpunkt zentriert wird."""
        scale = self._scale()
        mmx, mmy = self._margin_xy(scale)
        canvas = self._canvas
        zoom = max(0.001, canvas.zoom)
        # Welt-Koordinate des Klick-Punkts
        world_x = (mx_widget - mmx) / scale
        world_y = (my_widget - mmy) / scale
        vp = self._scroll.viewport()
        hbar = self._scroll.horizontalScrollBar()
        vbar = self._scroll.verticalScrollBar()
        hbar.setValue(int(world_x * zoom - vp.width() / 2))
        vbar.setValue(int(world_y * zoom - vp.height() / 2))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._navigate_to(event.position().x(), event.position().y())

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._navigate_to(event.position().x(), event.position().y())


# ── Live View ─────────────────────────────────────────────────────────────────

class LiveView(QWidget):
    """Komplette Live-View: Geraete-Liste | 2D-Top-Down Canvas | Editor-Panel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = get_state()
        self._setup_ui()
        self._refresh_fixture_list()
        self._refresh_group_list()

        # Sync-Subscription fuer Fixture-Liste + Gruppen-Liste
        try:
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            # QA-97: alle an die Lebenszeit der Ansicht gebunden (siehe StageCanvas).
            sync.subscribe_widget(SyncEvent.PATCH_CHANGED, self,
                                  lambda *_: self._on_patch_changed())
            sync.subscribe_widget(SyncEvent.REFRESH_ALL, self,
                                  lambda *_: self._on_patch_changed())
            # Gruppe anderswo erstellt/geaendert (Gruppen-Editor, …) -> Liste auffrischen.
            sync.subscribe_widget(SyncEvent.GROUP_CHANGED, self,
                                  lambda *_: self._refresh_group_list())
            # Globale Programmer-Auswahl (anderswo gesetzt) in der Live View
            # spiegeln (goldener Ring + Listen-Markierung). cb(event, data).
            sync.subscribe_widget(SyncEvent.SELECTION_CHANGED, self,
                                  lambda *a: self._on_global_selection_changed(
                                      a[1] if len(a) > 1 else None))
            # P4: Nach Show-Load die Steuerelemente (Zoom/Grid/Snap/Welt) an den
            # wiederhergestellten Canvas-Zustand angleichen; QOL-05: danach die
            # 2D-Ansicht auf die Fixtures einpassen (kompakte, aus 3D migrierte Rigs
            # lagen sonst als ueberlappender Klumpen im Weltraum).
            sync.subscribe_widget(SyncEvent.SHOW_LOADED, self,
                                  lambda *_: self._on_show_loaded_2d())
        except Exception as e:
            print(f"[live_view] sync (fixture list) subscribe error: {e}")

        # UI-21: Gerätezähler + Auswahl-Label gleich beim Bau füllen (Initial-Pull),
        # sonst zeigt die Kopfzeile "0 Geräte im Patch" bis zum ersten 500ms-Tick des
        # _info_timer — auch wenn beim Bau schon gepatcht ist (Bug-Klasse UI-05/UI-09).
        self._refresh_info()

    def _on_patch_changed(self):
        """Wird bei PATCH_CHANGED und REFRESH_ALL aufgerufen."""
        # Hinweis: live_view_positions werden hier BEWUSST nicht geprunt — das
        # Event feuert auch beim Laden einer Show (vor/waehrend dem Wiederher-
        # stellen), ein Prune wuerde gerade geladene Positionen loeschen. Das
        # Aufraeumen verwaister Eintraege beim echten Unpatch macht die
        # VisualizerBridge (_on_state, dort ist `stale` beim Laden leer).
        self._refresh_fixture_list()
        self._refresh_group_list()

    def _set_view_3d(self, on: bool):
        """Umschalten zwischen 2D-Top-Down-Canvas und eingebetteter 3D-Ansicht.

        Die eingebettete 3D-Ansicht dient der Live-Vorschau und dem Verschieben
        von Strahlern; das Bauen der Buehne bleibt dem separaten 3D-Editor-
        Fenster vorbehalten. Die 3D-View wird beim ersten Umschalten lazy erzeugt.
        """
        # VIZ-POPOUT: ist die 3D-Ansicht bereits in ein eigenes Fenster
        # ausgeklinkt, KEIN zweites eingebettetes GL-Fenster oeffnen (GPU-
        # Invariante: nur EINE WebGL-Szene gleichzeitig). Stattdessen in 2D
        # bleiben und das Pop-out nach vorne holen.
        if on and self._viz_popout is not None:
            self._view_stack.setCurrentWidget(self._page2d)
            self._btn_view2d.setChecked(True)
            self._btn_view3d.setChecked(False)
            try:
                self._viz_popout.raise_()
                self._viz_popout.activateWindow()
            except Exception:
                pass
            return
        self._btn_view2d.setChecked(not on)
        self._btn_view3d.setChecked(on)
        if on:
            if self._viz3d is None:
                # VIZ-115: ohne WebGL riss der native Teil die ganze App mit
                # (Segfault). Vorher per Kindprozess pruefen; „aus" -> 2D bleibt,
                # verstaendliche Meldung statt Absturz.
                try:
                    from src.ui.visualizer.webgl_probe import vor_3d_start
                    _ent = vor_3d_start()
                except Exception as e:
                    print(f"[live_view] WebGL-Probe nicht verfuegbar: {e}")
                    _ent = None
                if _ent is not None and not _ent.erlaubt:
                    self._melde_3d_gesperrt(_ent.meldung)
                    self._set_view_3d(False)
                    return
                if _ent is not None and _ent.meldung:
                    try:
                        self._set_status(_ent.meldung, 8.0)
                    except Exception:
                        pass
                try:
                    from src.ui.visualizer.visualizer_view import Visualizer3DView
                    # show_popout_button=True: nur die eingebettete View bietet das
                    # Ausklinken an (das Pop-out-Fenster selbst braucht es nicht).
                    self._viz3d = Visualizer3DView(self, show_popout_button=True)
                    self._viz3d.popOutRequested.connect(self._pop_out_3d)
                    self._view_stack.addWidget(self._viz3d)   # index 1
                except Exception as e:
                    print(f"[live_view] 3D-Ansicht nicht verfügbar: {e}")
                    self._set_view_3d(False)
                    return
            self._view_stack.setCurrentWidget(self._viz3d)
            try:
                self._minimap.hide()
            except Exception:
                pass
            try:
                self._viz3d.on_shown()
            except Exception:
                pass
        else:
            if self._viz3d is not None:
                try:
                    self._viz3d.on_hidden()
                except Exception:
                    pass
            self._view_stack.setCurrentWidget(self._page2d)
            try:
                # UI-122: nur zurueck, wenn der Schalter „Karte“ sie zeigen will
                # (VIZ-116: und die Flaeche gross genug ist).
                self._minimap.setVisible(self._minimap_soll())
            except Exception:
                pass
            # 2D-Canvas neu aus dem State laden -> spiegelt im 3D vorgenommene
            # Verschiebungen (Live View ist die Quelle der Top-Down-Positionen).
            try:
                self._canvas._reload_positions_safe()
            except Exception:
                pass

    def _melde_3d_gesperrt(self, text: str) -> None:
        """VIZ-115: 3D gesperrt -> Statuszeile + Hinweis am 3D-Knopf."""
        print(f"[live_view] {text}")
        try:
            self._set_status(text, 15.0)
        except Exception:
            pass
        try:
            self._btn_view3d.setToolTip(text)
        except Exception:
            pass

    # ── VIZ-POPOUT: 3D-Ansicht ausklinken / andocken ────────────────────────
    def _build_popout_banner(self) -> QFrame:
        """Schmaler Hinweis-Balken oben in der 2D-Seite, sichtbar nur solange die
        3D-Ansicht ausgeklinkt ist. Bietet den sichtbaren Rueckhol-Weg (zweiter
        Weg: Pop-out-Fenster schliessen)."""
        bar = QFrame()
        bar.setStyleSheet(
            "QFrame { background:#14263a; border-bottom:1px solid #2a4a6a; }"
            "QLabel { color:#9acbff; font-size:12px; }"
            "QPushButton { background:#1f6feb; color:#fff; border:none;"
            " border-radius:4px; padding:5px 12px; font-size:12px; }"
            "QPushButton:hover { background:#3b82f6; }"
        )
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.addWidget(QLabel("🧊 3D läuft im separaten Fenster (Zweitmonitor)."))
        lay.addStretch()
        btn = QPushButton("⇲ Zurückholen")
        btn.setToolTip("3D-Fenster schließen und wieder hier einbetten")
        btn.clicked.connect(weak_slot(self._redock_popout))
        lay.addWidget(btn)
        return bar

    def _pop_out_3d(self):
        """Eingebettete 3D-Ansicht in ein eigenes Fenster loesen (Zweitmonitor).
        Bereits offen -> nur nach vorne holen. Sonst: ZUERST das Pop-out-Fenster
        bauen (das kann bei WebEngine/GL-Init fehlschlagen) und ERST bei Erfolg
        die eingebettete View auf 2D zuruecknehmen (GPU-Invariante: nur EINE
        GL-Szene) + Banner zeigen. Scheitert der Bau, bleibt die eingebettete
        3D-Ansicht stehen und der Nutzer bekommt einen sichtbaren Hinweis statt
        still in einer nackten 2D-Ansicht zu landen (Review-Fix)."""
        if self._viz_popout is not None:
            try:
                self._viz_popout.raise_()
                self._viz_popout.activateWindow()
            except Exception:
                pass
            return
        try:
            from src.ui.visualizer.visualizer_view import VisualizerPopoutWindow
            # Als Sekundaerfenster des Hauptfensters: frei auf einen zweiten
            # Monitor ziehbar, aber an die App-Lebenszeit gebunden (blockiert den
            # App-Exit nicht, wird beim Beenden mit abgeraeumt). Noch NICHT gezeigt
            # -> Page-Visibility 'hidden' -> rAF gedrosselt, rendert noch nicht.
            win = VisualizerPopoutWindow(self.window())
        except Exception as e:
            print(f"[live_view] Pop-out-Fenster-Fehler: {e}")
            try:
                self._set_status("3D-Fenster konnte nicht geöffnet werden — Ansicht bleibt eingebettet.")
            except Exception:
                pass
            return
        # Fenster steht -> jetzt die eingebettete 3D-View auf 2D zuruecknehmen
        # (on_hidden: Target inaktiv + dispose) und das Pop-out zeigen; so rendert
        # nur die Pop-out-Szene.
        self._set_view_3d(False)
        self._viz_popout = win
        try:
            win.closed.connect(weak_slot(self._on_popout_closed))
            win.show()
            win.raise_()
            win.activateWindow()
        except Exception as e:
            print(f"[live_view] Pop-out-Show-Fehler: {e}")
        try:
            self._popout_banner.show()
        except Exception:
            pass

    def _on_popout_closed(self):
        """Dock-back-Einstieg: Pop-out geschlossen (X-Knopf, Banner-Button, App-
        Ende). Banner weg + Referenz loesen SOFORT; das eigentliche Wieder-
        Andocken wird per singleShot AUS dem synchronen closeEvent-Pfad des
        Pop-outs geloest, damit das Fenster sicher versteckt/compositor-
        suspendiert ist, bevor die eingebettete Szene wieder rendert (Review-Fix
        Reentrancy)."""
        self._viz_popout = None
        try:
            self._popout_banner.hide()
        except Exception:
            pass
        QTimer.singleShot(0, self._redock_after_popout)

    def _redock_after_popout(self):
        """Deferred Dock-back: eingebettete 3D-Ansicht wieder einblenden — aber
        nur AKTIV schalten, wenn der Live-View-Tab ueberhaupt sichtbar ist. Sonst
        wuerde on_shown das Service-Target trotz verborgenem Tab aktivieren
        (Umgehung des Sichtbarkeits-Gates, Review-Fix)."""
        if self._viz_popout is not None:
            return   # zwischenzeitlich erneut ausgeklinkt
        self._set_view_3d(True)
        # Sichtbarkeits-Gate idempotent nachziehen: verborgener Tab -> das gerade
        # aktivierte 3D-Target wieder deaktivieren.
        try:
            self._set_views_active(self.isVisible())
        except Exception:
            pass

    def _redock_popout(self):
        """Banner-Button '⇲ Zurückholen': schliesst das Pop-out — der closeEvent
        laeuft ueber _on_popout_closed (gemeinsamer Dock-back-Pfad)."""
        if self._viz_popout is not None:
            try:
                self._viz_popout.close()
            except Exception:
                pass

    def _setup_ui(self):
        # Zeitpunkt, bis zu dem eine sticky-Statusmeldung im Footer nicht vom
        # Info-Timer ueberschrieben wird (siehe _set_status / _update_selection_label).
        self._sticky_until: float = 0.0
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Header ────────────────────────────────────────────────────────────
        header = QHBoxLayout()
        header.setContentsMargins(8, 4, 8, 4)
        title = QLabel("LIVE")
        title.setStyleSheet("color:#FFD700; font-weight:bold; font-size:13px;")
        header.addWidget(title)

        self._lbl_info = QLabel("0 Geräte im Patch")
        self._lbl_info.setStyleSheet("color:#888; padding-left:20px;")
        header.addWidget(self._lbl_info)
        header.addStretch()

        legend = QLabel("PAR  Bar  Moving-Head  Spider  Scanner  Laser  Strobe  Dimmer  Fog")
        legend.setStyleSheet("color:#666; font-size:10px;")
        legend.setWordWrap(True)        # UI-122 (D-08): bricht bei Platzmangel um
        legend.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(legend, 1)
        root.addLayout(header)

        # ── Aktionsleiste (touch-tauglich, immer sichtbar) ────────────────────
        # UI-122 (Touch-Audit D-08): die Leiste bricht um, statt bei hoher
        # Skalierung (250 % = ~770 px logisch) die Mindestbreite der Ansicht
        # hochzutreiben. Dazu kommen Schalter fuer die beiden Seitenspalten und
        # die Minimap — so bekommt die 2D-Flaeche am kleinen Bildschirm Platz.
        from src.ui.widgets.flow_layout import FlowLayout
        self._aktionsleiste = QWidget()
        toolbar = FlowLayout(self._aktionsleiste, margin=0, h_spacing=6,
                             v_spacing=4, zeilen_zentrieren=True)
        toolbar.setContentsMargins(8, 2, 8, 4)
        _tb_style = (
            "QPushButton { background:#1a2a3a; color:#9acbff; border:1px solid #2a4a6a;"
            " border-radius:4px; padding:7px 12px; font-size:12px; }"
            " QPushButton:hover { background:#223344; color:#bfe0ff; }"
            " QPushButton:checked { background:#1f6feb; color:#fff; border-color:#1f6feb; }"
        )
        self._btn_multi = QPushButton("☑ Mehrfachauswahl")
        self._btn_multi.setCheckable(True)
        self._btn_multi.setMinimumHeight(34)
        self._btn_multi.setStyleSheet(_tb_style)
        self._btn_multi.setToolTip(
            "An: Antippen sammelt mehrere Geräte (für Touch, kein Shift nötig).\n"
            "Aus: Antippen wählt einzeln. Auf leerer Fläche ziehen = Auswahlrahmen."
        )
        self._btn_multi.toggled.connect(self._on_multi_toggle)
        toolbar.addWidget(self._btn_multi)

        self._btn_make_group = QPushButton("＋ Gruppe aus Auswahl")
        self._btn_make_group.setMinimumHeight(34)
        self._btn_make_group.setStyleSheet(_tb_style)
        self._btn_make_group.clicked.connect(self._on_create_group_clicked)
        toolbar.addWidget(self._btn_make_group)

        self._btn_clear_sel = QPushButton("Auswahl leeren")
        self._btn_clear_sel.setMinimumHeight(34)
        self._btn_clear_sel.setStyleSheet(_tb_style)
        self._btn_clear_sel.clicked.connect(self._on_clear_selection)
        toolbar.addWidget(self._btn_clear_sel)

        # ── 2D/3D-Umschalter (eingebettete 3D-Ansicht ohne Extra-Fenster) ─────
        self._btn_view2d = QPushButton("🗺 2D")
        self._btn_view3d = QPushButton("🧊 3D")
        for b in (self._btn_view2d, self._btn_view3d):
            b.setCheckable(True)
            b.setMinimumHeight(34)
            b.setStyleSheet(_tb_style)
        self._btn_view2d.setChecked(True)
        self._btn_view2d.setToolTip("2D Top-Down-Arbeitsfläche (Strahler platzieren)")
        self._btn_view3d.setToolTip(
            "Eingebettete 3D-Ansicht (Live-Vorschau). Zum Bauen der Bühne das\n"
            "separate 3D-Editor-Fenster nutzen (Menü Visualizer)."
        )
        self._view_mode_group = QButtonGroup(self)
        self._view_mode_group.setExclusive(True)
        self._view_mode_group.addButton(self._btn_view2d, 0)
        self._view_mode_group.addButton(self._btn_view3d, 1)
        self._btn_view2d.clicked.connect(weak_slot(self._set_view_3d, False))
        self._btn_view3d.clicked.connect(weak_slot(self._set_view_3d, True))
        toolbar.addWidget(self._btn_view2d)
        toolbar.addWidget(self._btn_view3d)

        # UI-122 (D-08): Seitenspalten + Minimap ein-/ausblenden. Der Zustand
        # gilt fuer dieses Geraet (ui_prefs.json), nicht fuer die Show.
        _spalten = _load_prefs().get(SPALTEN_PREF, {})
        if not isinstance(_spalten, dict):
            _spalten = {}
        self._btn_spalte_links = QPushButton("◧ Liste")
        self._btn_spalte_links.setToolTip("Linke Spalte (Geräte / Gruppen) zeigen oder ausblenden")
        self._btn_spalte_rechts = QPushButton("Editor ◨")
        self._btn_spalte_rechts.setToolTip("Rechte Spalte (Welt / Ansicht, Gruppe) zeigen oder ausblenden")
        self._btn_minimap = QPushButton("▣ Karte")
        self._btn_minimap.setToolTip("Minimap unten rechts zeigen oder ausblenden")
        for b, key in ((self._btn_spalte_links, "links"),
                       (self._btn_spalte_rechts, "rechts"),
                       (self._btn_minimap, "minimap")):
            b.setCheckable(True)
            b.setChecked(bool(_spalten.get(key, True)))
            b.setMinimumHeight(34)
            b.setStyleSheet(_tb_style)
            toolbar.addWidget(b)
        root.addWidget(self._aktionsleiste)

        # ── Mittlere Zeile: Links | Canvas | Rechts ───────────────────────────
        mid = QHBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)

        # -- Linkes Panel: Tab-Widget mit "Fixtures" und "Gruppen" --
        self._left_panel = QWidget()
        self._left_panel.setFixedWidth(LISTE_BREITE_MAUS)   # UI-141: s. _liste_breite_anpassen
        self._left_panel.setStyleSheet("background:#10121a; border-right:1px solid #222;")
        left_layout = QVBoxLayout(self._left_panel)
        left_layout.setContentsMargins(4, 6, 4, 6)
        left_layout.setSpacing(4)

        # QTabWidget für Fixtures / Gruppen
        self._left_tabs = QTabWidget()
        self._left_tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #333;
                background: #10121a;
            }
            QTabBar::tab {
                background: #1a1c28;
                color: #aaa;
                padding: 4px 8px;
                font-size: 11px;
                border: 1px solid #333;
                border-bottom: none;
                border-top-left-radius: 3px;
                border-top-right-radius: 3px;
            }
            QTabBar::tab:selected {
                background: #10121a;
                color: #FFD700;
                border-bottom: 1px solid #10121a;
            }
            QTabBar::tab:hover { background: #252838; }
        """)

        # ── Reiter 1: Fixtures ────────────────────────────────────────────────
        tab_fixtures = QWidget()
        tab_fixtures.setStyleSheet("background:#10121a;")
        tf_layout = QVBoxLayout(tab_fixtures)
        tf_layout.setContentsMargins(2, 4, 2, 4)
        tf_layout.setSpacing(4)

        from src.ui.views.fixture_group_view import FixtureTreeWithDrag
        self._fixture_search = QLineEdit()
        self._fixture_search.setPlaceholderText("Suchen…")
        self._fixture_search.setStyleSheet(
            "QLineEdit{background:#12141c;color:#ccc;border:1px solid #333;"
            "border-radius:3px;padding:3px 6px;font-size:11px;}")
        self._fixture_search.textChanged.connect(self._apply_fixture_filter)
        tf_layout.addWidget(self._fixture_search)
        self._fixture_list = FixtureTreeWithDrag()
        # P2: Mehrfachauswahl (Klick / Strg+Klick / Shift+Klick) — Auswahl
        # spiegelt sich als goldener Ring auf der Canvas und in der globalen
        # Programmer-Auswahl (Gruppenbildung ueber die Toolbar).
        from PySide6.QtWidgets import QAbstractItemView
        self._fixture_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self._fixture_list.itemSelectionChanged.connect(
            self._on_tree_selection_changed)
        self._tree_sync_guard = False
        tf_layout.addWidget(self._fixture_list)
        _hint_fx = QLabel("Tipp: Geräte auf die Fläche ziehen. Auswählen & gruppieren\nüber die Leiste oben.")
        _hint_fx.setStyleSheet("color:#667; font-size:9px; padding:2px 4px;")
        _hint_fx.setWordWrap(True)
        tf_layout.addWidget(_hint_fx)

        self._left_tabs.addTab(tab_fixtures, "Fixtures")

        # ── Reiter 2: Gruppen ─────────────────────────────────────────────────
        tab_groups = QWidget()
        tab_groups.setStyleSheet("background:#10121a;")
        tg_layout = QVBoxLayout(tab_groups)
        tg_layout.setContentsMargins(2, 4, 2, 4)
        tg_layout.setSpacing(4)

        self._group_list = QListWidget()
        self._group_list.setStyleSheet("""
            QListWidget {
                background: #12141c;
                color: #cccccc;
                border: 1px solid #333;
                border-radius: 4px;
                font-size: 11px;
            }
            QListWidget::item { padding: 3px 6px; }
            QListWidget::item:hover { background: #2a2a3a; }
            QListWidget::item:selected { background: #1a4a2a; color: #88ffaa; }
        """)
        self._group_list.itemClicked.connect(self._on_group_selected)
        tg_layout.addWidget(self._group_list)

        # Buttons unter der Gruppenliste
        grp_btn_row = QHBoxLayout()
        grp_btn_row.setSpacing(4)

        btn_refresh_groups = QPushButton("Aktualisieren")
        btn_refresh_groups.setStyleSheet("""
            QPushButton {
                background: #1a1c28;
                color: #aaa;
                border: 1px solid #333;
                border-radius: 3px;
                padding: 3px 5px;
                font-size: 10px;
            }
            QPushButton:hover { background: #252838; color: #ccc; }
        """)
        btn_refresh_groups.clicked.connect(self._refresh_group_list)
        grp_btn_row.addWidget(btn_refresh_groups)

        btn_delete_group = QPushButton("Gruppe löschen")
        btn_delete_group.setStyleSheet("""
            QPushButton {
                background: #2a1a1a;
                color: #ff8888;
                border: 1px solid #5a2a2a;
                border-radius: 3px;
                padding: 3px 5px;
                font-size: 10px;
            }
            QPushButton:hover { background: #3a2020; color: #ffaaaa; }
            QPushButton:pressed { background: #1a0f0f; }
        """)
        btn_delete_group.clicked.connect(self._on_delete_group_clicked)
        grp_btn_row.addWidget(btn_delete_group)

        tg_layout.addLayout(grp_btn_row)

        self._left_tabs.addTab(tab_groups, "Gruppen")

        left_layout.addWidget(self._left_tabs)
        mid.addWidget(self._left_panel)

        # -- Mitte: ScrollArea + Canvas --
        self._canvas = StageCanvas()
        self._canvas.fixture_clicked.connect(self._on_fixture_clicked)
        self._canvas.selection_changed.connect(self._on_canvas_selection_changed)
        self._canvas.context_menu_requested.connect(self._on_canvas_context_menu)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(False)
        self._scroll.setWidget(self._canvas)
        self._scroll.setStyleSheet(
            "QScrollArea { border: none; background: #0d1117; }"
        )

        # VIZ-POPOUT: 2D-Seite = Banner (verborgen) ueber dem Canvas. Der Banner
        # erscheint nur, waehrend die 3D-Ansicht in ein eigenes Fenster ausgeklinkt
        # ist, und bietet einen sichtbaren Weg zurueck (der zweite Weg: Pop-out-
        # Fenster schliessen). So bleibt der 2D-Ueberblick auf Monitor 1, waehrend
        # die 3D-Schoenheit auf Monitor 2 laeuft.
        self._page2d = QWidget()
        _p2 = QVBoxLayout(self._page2d)
        _p2.setContentsMargins(0, 0, 0, 0)
        _p2.setSpacing(0)
        self._popout_banner = self._build_popout_banner()
        self._popout_banner.hide()
        _p2.addWidget(self._popout_banner)
        _p2.addWidget(self._scroll, 1)

        # QStackedWidget: Seite 0 = 2D-Canvas(+Banner), Seite 1 = eingebettete
        # 3D-Ansicht (lazy erzeugt beim ersten Umschalten auf 3D).
        self._view_stack = QStackedWidget()
        self._view_stack.addWidget(self._page2d)        # index 0
        self._viz3d = None                              # type: ignore[assignment]
        self._viz_popout = None                         # aktives Pop-out-Fenster (VIZ-POPOUT)
        mid.addWidget(self._view_stack, 1)

        # Minimap als schwebende Overlay-Widget im Viewport
        self._minimap = Minimap(self._scroll, self._canvas, self._scroll.viewport())
        self._minimap.raise_()
        QTimer.singleShot(0, self._position_minimap)

        # -- Rechtes Panel: Editor --
        self._right_panel = QWidget()
        # UI-112 (D-16): Touch-QSS vergroessert hier Haken (#touchSpalte); die
        # Zahlenfelder mit −/+ links/rechts brauchen am Finger mehr Breite.
        self._right_panel.setObjectName("touchSpalte")
        self._right_panel.setFixedWidth(260 if self._touch_aktiv() else 210)
        self._right_panel.setStyleSheet("background:#10121a; border-left:1px solid #222;")
        right_layout = QVBoxLayout(self._right_panel)
        right_layout.setContentsMargins(6, 8, 6, 8)
        right_layout.setSpacing(6)

        gb = QGroupBox("Welt / Ansicht")
        gb.setStyleSheet("""
            QGroupBox {
                color: #aaa;
                font-size: 11px;
                border: 1px solid #333;
                border-radius: 4px;
                margin-top: 8px;
                padding-top: 6px;
            }
            QGroupBox::title { subcontrol-origin: margin; left: 8px; }
        """)
        form = QFormLayout(gb)
        form.setContentsMargins(6, 4, 6, 6)
        form.setSpacing(6)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        if self._touch_aktiv():          # UI-112: Beschriftung ueber dem Feld
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)

        lv_prefs = _load_prefs().get("live_view", {})

        # World-Breite
        self._sb_world_w = QSpinBox()
        self._sb_world_w.setRange(400, 8000)
        self._sb_world_w.setSingleStep(50)
        self._sb_world_w.setValue(int(lv_prefs.get("world_w", 1200)))
        self._sb_world_w.setStyleSheet(self._spinbox_style())
        form.addRow("Breite (px):", self._sb_world_w)

        # World-Hoehe
        self._sb_world_h = QSpinBox()
        self._sb_world_h.setRange(400, 8000)
        self._sb_world_h.setSingleStep(50)
        self._sb_world_h.setValue(int(lv_prefs.get("world_h", 800)))
        self._sb_world_h.setStyleSheet(self._spinbox_style())
        form.addRow("Höhe (px):", self._sb_world_h)

        # Raster-Groesse
        self._sb_grid = QSpinBox()
        self._sb_grid.setRange(5, 200)
        self._sb_grid.setSingleStep(5)
        self._sb_grid.setValue(int(lv_prefs.get("grid_size", 50)))
        self._sb_grid.setStyleSheet(self._spinbox_style())
        form.addRow("Raster (px):", self._sb_grid)

        # Snap
        self._cb_snap = QCheckBox()
        self._cb_snap.setChecked(bool(lv_prefs.get("snap", True)))
        self._cb_snap.setStyleSheet("color:#ccc;")
        form.addRow("Snap:", self._cb_snap)

        # Raster sichtbar
        self._cb_grid_vis = QCheckBox()
        self._cb_grid_vis.setChecked(bool(lv_prefs.get("grid_visible", True)))
        self._cb_grid_vis.setStyleSheet("color:#ccc;")
        form.addRow("Raster zeigen:", self._cb_grid_vis)

        # ── Zoom-Overlay (I2.9): schwebend unten rechts ueber der Minimap, gross/touch-tauglich ──
        zoom_init = max(0.25, min(4.0, float(lv_prefs.get("zoom", 1.0))))
        self._zoom_overlay = QWidget(self._scroll.viewport())
        self._zoom_overlay.setStyleSheet(
            "background: rgba(16,18,26,215); border:1px solid #333; border-radius:6px;")
        zo = QHBoxLayout(self._zoom_overlay)
        zo.setContentsMargins(8, 4, 8, 4)
        # UI-113 (Touch-Audit D-09): am Finger 44 x 44 px, Abstand 8 px
        try:
            from src.ui.touch_keyboard import is_touch_mode
            _touch = bool(is_touch_mode())
        except Exception as e:
            print(f"[live_view] ERROR: Touch-Zustand: {e}")
            _touch = False
        _zk = 44 if _touch else 30
        zo.setSpacing(8 if _touch else 6)

        # UI-141: die Leiste liegt ueber der Zeichenflaeche -> einklappbar,
        # damit sie keine Geraete dauerhaft verdeckt. Zoomen geht eingeklappt
        # weiter (Strg+Mausrad, zwei Finger, Doppeltippen = Einpassen).
        _zl = _load_prefs().get(ZOOM_LEISTE_PREF, {})
        self._zoom_eingeklappt = bool(_zl.get("eingeklappt", False)) if isinstance(_zl, dict) else False
        self._btn_zoom_klapp = QPushButton()
        # Groesse im eigenen QSS (Inhalt + 1 px Rahmen je Seite): das Touch-QSS
        # des Hauptfensters (min-height/padding fuer alle Knoepfe) wuerde ein
        # setFixedHeight beim Neu-Polieren nach dem Textwechsel ueberstimmen.
        self._btn_zoom_klapp.setStyleSheet(
            "QPushButton{background:#1a1c28;color:#FFD700;border:1px solid #333;"
            "border-radius:4px;font-size:13px;font-weight:bold;padding:0 6px;"
            f"min-height:{_zk - 2}px;max-height:{_zk - 2}px;min-width:{_zk - 14}px;}}"
            " QPushButton:hover{background:#252838;}")
        self._btn_zoom_klapp.clicked.connect(weak_slot(self._zoom_leiste_umschalten))
        zo.addWidget(self._btn_zoom_klapp)

        _zlbl = QLabel("Zoom")
        _zlbl.setStyleSheet("color:#FFD700; font-size:12px; font-weight:bold;")
        zo.addWidget(_zlbl)

        self._btn_zoom_out = QPushButton("−")  # echtes Minuszeichen
        self._btn_zoom_in = QPushButton("+")
        for _b in (self._btn_zoom_out, self._btn_zoom_in):
            _b.setFixedSize(_zk, _zk)
            _b.setStyleSheet(
                "QPushButton{background:#1a1c28;color:#ccc;border:1px solid #333;"
                "border-radius:4px;font-size:18px;} QPushButton:hover{background:#252838;color:#fff;}")
        zo.addWidget(self._btn_zoom_out)

        self._zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self._zoom_slider.setRange(25, 400)
        self._zoom_slider.setSingleStep(5)
        self._zoom_slider.setPageStep(25)
        self._zoom_slider.setFixedWidth(ZOOM_REGLER_BREITE)
        self._zoom_slider.blockSignals(True)
        self._zoom_slider.setValue(int(round(zoom_init * 100)))
        self._zoom_slider.blockSignals(False)
        self._zoom_slider.setStyleSheet("""
            QSlider::groove:horizontal { height:8px; background:#333; border-radius:4px; }
            QSlider::handle:horizontal { width:22px; height:22px; margin:-7px 0;
                background:#FFD700; border-radius:11px; }
            QSlider::handle:horizontal:hover { background:#ffe34d; }
            QSlider::sub-page:horizontal { background:#0978FF; border-radius:4px; }
        """)
        zo.addWidget(self._zoom_slider)
        zo.addWidget(self._btn_zoom_in)

        # QOL-05: „Einpassen" — Ansicht auf die Fixtures zoomen/zentrieren.
        self._btn_fit = QPushButton("⤢")
        self._btn_fit.setFixedSize(_zk, _zk)
        self._btn_fit.setToolTip("Ansicht auf die Geräte einpassen")
        self._btn_fit.setStyleSheet(
            "QPushButton{background:#1a1c28;color:#ccc;border:1px solid #333;"
            "border-radius:4px;font-size:15px;} QPushButton:hover{background:#252838;color:#fff;}")
        self._btn_fit.clicked.connect(weak_slot(self._fit_view_clicked))
        zo.addWidget(self._btn_fit)

        self._lbl_zoom = QLabel(f"{int(round(zoom_init * 100))} %")
        self._lbl_zoom.setStyleSheet("color:#ccc; font-size:12px; min-width:44px;")
        self._lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        zo.addWidget(self._lbl_zoom)

        self._zoom_overlay.adjustSize()
        self._btn_zoom_out.clicked.connect(weak_slot(self._zoom_step, -10))
        self._btn_zoom_in.clicked.connect(weak_slot(self._zoom_step, +10))
        self._zoom_overlay.raise_()
        self._zoom_titel = _zlbl
        self._zoom_klapp_text()

        right_layout.addWidget(gb)

        # ── Gruppen-Detail-Box (Phase 7a) ─────────────────────────────────────
        _grp_detail_style = """
            QGroupBox {
                color: #88ffaa;
                font-size: 11px;
                border: 1px solid #2a5a3a;
                border-radius: 4px;
                margin-top: 8px;
                padding-top: 6px;
            }
            QGroupBox::title { subcontrol-origin: margin; left: 8px; }
        """
        self._group_detail_box = QGroupBox("Gruppe")
        self._group_detail_box.setStyleSheet(_grp_detail_style)
        detail_layout = QVBoxLayout(self._group_detail_box)
        detail_layout.setContentsMargins(6, 4, 6, 6)
        detail_layout.setSpacing(4)

        # P3: Gruppenname ist direkt editierbar (Enter/Fokusverlust speichert).
        name_row = QHBoxLayout()
        name_row.setSpacing(4)
        self._edit_group_name = QLineEdit()
        self._edit_group_name.setPlaceholderText("Gruppenname")
        self._edit_group_name.setStyleSheet(
            "QLineEdit { background:#0e1318; color:#88ffaa; font-weight:bold;"
            " font-size:11px; border:1px solid #2a4a3a; border-radius:3px;"
            " padding:2px 4px; }"
        )
        self._edit_group_name.editingFinished.connect(self._on_group_name_edited)
        name_row.addWidget(self._edit_group_name, 1)
        self._lbl_group_count = QLabel("")
        self._lbl_group_count.setStyleSheet("color:#7d8590; font-size:10px;")
        name_row.addWidget(self._lbl_group_count)
        detail_layout.addLayout(name_row)

        self._group_members = QListWidget()
        self._group_members.setStyleSheet("""
            QListWidget {
                background: #0e1318;
                color: #cccccc;
                border: 1px solid #2a4a3a;
                border-radius: 3px;
                font-size: 10px;
            }
            QListWidget::item { padding: 2px 4px; }
            QListWidget::item:selected { background: #1a4a2a; color: #88ffaa; }
        """)
        self._group_members.setMaximumHeight(120)
        # Entf-Taste in der Mitglieder-Liste entfernt das markierte Fixture
        from PySide6.QtGui import QShortcut, QKeySequence
        _sc_del = QShortcut(QKeySequence(Qt.Key.Key_Delete), self._group_members)
        _sc_del.setContext(Qt.ShortcutContext.WidgetShortcut)
        _sc_del.activated.connect(self._on_remove_member_clicked)
        detail_layout.addWidget(self._group_members)

        btn_add_sel = QPushButton("＋ Auswahl zur Gruppe hinzufügen")
        btn_add_sel.setStyleSheet("""
            QPushButton {
                background: #14321f;
                color: #88ffaa;
                border: 1px solid #2a5a3a;
                border-radius: 3px;
                padding: 5px 6px;
                font-size: 10px;
            }
            QPushButton:hover { background: #1c4429; color: #aaffcc; }
            QPushButton:pressed { background: #0e2014; }
        """)
        btn_add_sel.setMinimumHeight(30)
        btn_add_sel.setToolTip("Fügt die aktuell im Bühnen-Layout ausgewählten Geräte dieser Gruppe hinzu.")
        btn_add_sel.clicked.connect(self._on_add_selection_to_group_clicked)
        detail_layout.addWidget(btn_add_sel)

        btn_remove_member = QPushButton("Fixture aus Gruppe entfernen")
        btn_remove_member.setStyleSheet("""
            QPushButton {
                background: #2a1a1a;
                color: #ff8888;
                border: 1px solid #5a2a2a;
                border-radius: 3px;
                padding: 3px 5px;
                font-size: 10px;
            }
            QPushButton:hover { background: #3a2020; color: #ffaaaa; }
            QPushButton:pressed { background: #1a0f0f; }
        """)
        btn_remove_member.clicked.connect(self._on_remove_member_clicked)
        detail_layout.addWidget(btn_remove_member)

        self._group_detail_box.setVisible(False)
        right_layout.addWidget(self._group_detail_box)

        right_layout.addStretch()
        mid.addWidget(self._right_panel)

        root.addLayout(mid, 1)

        # UI-122 (D-08): gemerkten Zustand anwenden, dann erst verbinden.
        self._spalten_anwenden()
        for b in (self._btn_spalte_links, self._btn_spalte_rechts, self._btn_minimap):
            b.toggled.connect(self._on_spalten_schalter)

        # ── Footer ────────────────────────────────────────────────────────────
        footer = QHBoxLayout()
        footer.setContentsMargins(8, 2, 8, 2)
        self._lbl_selected = QLabel("Selektion: -")
        self._lbl_selected.setStyleSheet("color:#aaa; font-size:11px;")
        footer.addWidget(self._lbl_selected)
        footer.addStretch()
        hint = QLabel("Tippen = Auswahl  ·  Rahmen ziehen = mehrere  ·  'Mehrfachauswahl' (oben) = sammeln  ·  Ziehen = verschieben  ·  Liste→Fläche = platzieren")
        hint.setStyleSheet("color:#555; font-size:10px;")
        # UI-122 (D-08): der lange Hinweis trieb die Mindestbreite der Ansicht
        # auf 724 px (bei 250 % passt sie dann nicht mehr) — er bricht um.
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        footer.addWidget(hint, 1)
        root.addLayout(footer)

        # ── Signals verbinden ─────────────────────────────────────────────────
        self._sb_world_w.valueChanged.connect(self._on_world_size_changed)
        self._sb_world_h.valueChanged.connect(self._on_world_size_changed)
        self._sb_grid.valueChanged.connect(self._on_grid_changed)
        self._cb_snap.toggled.connect(self._on_snap_toggled)
        self._cb_grid_vis.toggled.connect(self._on_grid_vis_toggled)
        self._zoom_slider.valueChanged.connect(self._on_zoom_changed)
        # Strg+Mausrad auf der Canvas -> Slider setzen (treibt set_zoom + Persistenz)
        self._canvas.zoom_requested.connect(self._on_zoom_requested)
        # UI-117: Doppeltippen ins Leere = Einpassen (wie der Knopf)
        self._canvas.einpassen_requested.connect(weak_slot(self._fit_view_clicked))

        # Refresh-Timer fuer Status-Texte
        self._info_timer = QTimer(self)
        self._info_timer.timeout.connect(self._refresh_info)
        self._info_timer.start(500)

        # Interne Referenz: aktuell in der Gruppen-Detail-Box angezeigte Gruppen-ID
        self._detail_group_id: int | None = None

    # ── Hilfsmethode: SpinBox-Style ───────────────────────────────────────────

    @staticmethod
    def _touch_aktiv() -> bool:
        try:
            from src.ui.touch_keyboard import is_touch_mode
            return bool(is_touch_mode())
        except Exception:
            return False

    @staticmethod
    def _spinbox_style() -> str:
        stil = """
            QSpinBox {
                background: #1a1c28;
                color: #ccc;
                border: 1px solid #333;
                border-radius: 3px;
                padding: 2px 4px;
            }
            QSpinBox::up-button, QSpinBox::down-button { width: 16px; }
        """
        # UI-112 (D-16): das eigene Stylesheet ueberdeckt das Touch-QSS des
        # Hauptfensters — die grossen −/+-Knoepfe deshalb hier anhaengen.
        if LiveView._touch_aktiv():
            from src.ui.touch_keyboard import zahlenfeld_touch_qss
            stil += zahlenfeld_touch_qss("QSpinBox")
        return stil

    # ── Editor-Handler ────────────────────────────────────────────────────────

    def _on_world_size_changed(self):
        w = self._sb_world_w.value()
        h = self._sb_world_h.value()
        self._canvas.set_world_size(w, h)
        self._persist_live_view_prefs()

    def _on_grid_changed(self, value: int):
        self._canvas.grid_size = value
        self._canvas.update()
        self._persist_live_view_prefs()

    def _on_snap_toggled(self, checked: bool):
        self._canvas.snap_enabled = checked
        self._persist_live_view_prefs()

    def _on_grid_vis_toggled(self, checked: bool):
        self._canvas.grid_visible = checked
        self._canvas.update()
        self._persist_live_view_prefs()

    def _zoom_step(self, delta: int):
        self._zoom_slider.setValue(self._zoom_slider.value() + delta)

    def _on_zoom_requested(self, p):
        self._zoom_slider.setValue(int(p))

    def _on_zoom_changed(self, value: int):
        self._canvas.set_zoom(value / 100.0)
        self._lbl_zoom.setText(f"{int(round(self._canvas.zoom * 100))} %")
        self._persist_live_view_prefs()   # P4: Zoom-Aenderung persistieren (Show + ui_prefs)

    def _fit_2d_to_fixtures(self, *, force: bool = False) -> None:
        """QOL-05: Auto-Fit-Zoom — die 2D-Ansicht so zoomen/zentrieren, dass die
        Fixtures die Flaeche mit etwas Rand fuellen. Positionen bleiben unveraendert
        (nur die Ansicht skaliert — treu zur 3D-Projektion). Ohne ``force`` nur, wenn
        das Rig das Sichtfeld aktuell schlecht ausfuellt (kompakter Klumpen) — eine
        bewusst gesetzte Zoom-Stufe bleibt so erhalten."""
        canvas = getattr(self, "_canvas", None)
        scroll = getattr(self, "_scroll", None)
        if canvas is None or scroll is None:
            return
        pts = list(getattr(canvas, "_positions", {}).values())
        if len(pts) < 2:
            return
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bw = max(xs) - min(xs)
        bh = max(ys) - min(ys)
        vp = scroll.viewport().size()
        vw, vh = max(1, vp.width()), max(1, vp.height())
        # UI-141: Zoom-Leiste und Karte liegen unten ueber der Flaeche. Beim
        # Einpassen zaehlt nur der freie Teil darueber — sonst landeten die
        # vorderen Geraete (Laser 4, MH 6) genau darunter. Bleibt darueber
        # kaum Platz (sehr flaches Fenster), gilt die ganze Hoehe.
        # Zwei freie Rechtecke: ueber den Overlays (volle Breite) oder links
        # daneben (volle Hoehe) — das mit dem groesseren Zoom gewinnt.
        frei_h, frei_w = vh, vw
        try:
            self._position_minimap()
            belegt = [w.geometry() for w in (getattr(self, "_zoom_overlay", None),
                                             getattr(self, "_minimap", None))
                      if w is not None and not w.isHidden()]
            if belegt:
                frei_h = min(g.top() for g in belegt) - ZOOM_RAND
                frei_w = min(g.left() for g in belegt) - ZOOM_RAND
        except (RuntimeError, AttributeError):
            pass
        # UI-141: die Geraete selbst (nicht nur ihre Mittelpunkte) muessen
        # hinein — je Seite eine Geraetegroesse in Welt-px plus Platz fuer die
        # Beschriftung (feste Bildschirmgroesse) unter dem Glyph.
        rand = float(getattr(canvas, "_fixture_size", 30.0))
        bbw, bbh = bw + 2 * rand, bh + 2 * rand
        beschr = 32                      # Beschriftung unter dem untersten Glyph
        if not force:
            # CDX-09: nur beim kompakten KLUMPEN eingreifen. `or` statt `and`: fuellt
            # das Rig schon EINE Achse gut aus (breite flache Reihe / hohe schmale
            # Saeule), gilt es als ausreichend gespreizt und wird NICHT geschrumpft;
            # nur ein Rig, das BEIDE Achsen schlecht ausfuellt, ist ein echter Klumpen.
            if bw * canvas.zoom >= 0.35 * vw or bh * canvas.zoom >= 0.35 * vh:
                # UI-141 (Nachbesserung): der Zoom bleibt — passt das Rig bei
                # diesem Zoom aber in den freien Teil ueber bzw. links neben
                # Zoom-Leiste und Karte, wird es dorthin geschoben (1280x800:
                # die vorderen Geraete lagen sonst unter der Leiste).
                # Senkrecht reicht der Glyph-Radius (0.6 x Groesse, wie der
                # Treffertest) — die Beschriftung steht unten extra.
                z = canvas.zoom
                hoehe = (bh + 2 * 0.6 * rand) * z + beschr
                for ziel_w, ziel_h in ((vw, frei_h), (frei_w, vh)):
                    if (ziel_w, ziel_h) == (vw, vh):
                        break                    # keine Overlays -> nichts zu tun
                    if bbw * z <= ziel_w - ZOOM_RAND and hoehe <= ziel_h:
                        cx = (min(xs) + max(xs)) / 2 * z
                        cy = (min(ys) + max(ys)) / 2 * z
                        scroll.horizontalScrollBar().setValue(int(cx - ziel_w / 2))
                        scroll.verticalScrollBar().setValue(int(cy - ziel_h / 2))
                        break
                return
        def _wahl(bbw, bbh):
            kandidaten = [(_compute_fit_zoom(bbw, bbh, vw - 2 * ZOOM_RAND, vh - beschr), vw, vh)]
            if frei_h < vh and frei_h >= 0.4 * vh:     # ueber den Overlays
                kandidaten.append((_compute_fit_zoom(bbw, bbh, vw - 2 * ZOOM_RAND,
                                                     frei_h - beschr), vw, frei_h))
            if frei_w < vw and frei_w >= 0.4 * vw:     # links neben den Overlays
                kandidaten.append((_compute_fit_zoom(bbw, bbh, frei_w - ZOOM_RAND,
                                                     vh - beschr), frei_w, vh))
            if len(kandidaten) > 1:
                kandidaten = kandidaten[1:]  # ohne Overlays nur, wenn kein Teil reicht
            return max(kandidaten, key=lambda k: k[0])

        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        z, ziel_w, ziel_h = _wahl(bbw, bbh)
        # VIZ-116: schneidet der Ausschnitt den Rahmen „BÜHNE“ nur an (er lief
        # rechts ueber den Rand), wird der ganze Rahmen mit eingepasst. Liegt
        # er ganz ausserhalb (kleines Rig weit vorn), bleibt es beim Rig.
        try:
            br = canvas.buehnen_rechteck()
            sicht = QRectF((x0 + x1) / 2 - ziel_w / (2 * z),
                           (y0 + y1) / 2 - ziel_h / (2 * z),
                           ziel_w / z, ziel_h / z)
            if sicht.intersects(br) and not sicht.contains(br):
                x0, x1 = min(x0 - rand, br.left()), max(x1 + rand, br.right())
                y0, y1 = min(y0 - rand, br.top()), max(y1 + rand, br.bottom())
                z, ziel_w, ziel_h = _wahl(x1 - x0, y1 - y0)
        except (RuntimeError, AttributeError):
            pass
        self._zoom_slider.setValue(int(round(z * 100)))   # -> _on_zoom_changed: Canvas-Zoom + Label
        # Fixture-Bbox-Mitte in den freien Teil des Sichtfelds zentrieren
        cx = (x0 + x1) / 2 * canvas.zoom
        cy = (y0 + y1) / 2 * canvas.zoom
        scroll.horizontalScrollBar().setValue(int(cx - ziel_w / 2))
        scroll.verticalScrollBar().setValue(int(cy - ziel_h / 2))

    def _on_show_loaded_2d(self) -> None:
        """Show-Load: Steuerelemente angleichen. QOL-05: die 2D-Ansicht NUR
        auto-einpassen, wenn die Show KEINEN eigenen 2D-Zoom gespeichert hat (z. B.
        aus 3D projiziert) — ein bewusst gewaehlter Zoom bleibt so unangetastet.
        Deferred, damit Viewport + Positionen stehen. Nach dem Fit ist der Zoom
        gespeichert -> ein Reload passt nicht erneut ungefragt an."""
        self._sync_controls_from_canvas()
        meta = getattr(self._state, "live_view_meta", None) or {}
        if "zoom" not in meta:
            QTimer.singleShot(0, self._fit_2d_to_fixtures)

    def _fit_view_clicked(self, *_) -> None:
        """„Einpassen"-Button (QOL-05): Ansicht bewusst (force) auf die Geräte fitten.
        Die Zoom-Aenderung persistiert ueber ``_on_zoom_changed`` mit."""
        self._fit_2d_to_fixtures(force=True)

    def _persist_live_view_prefs(self):
        meta = {
            "world_w": self._canvas.world_w,
            "world_h": self._canvas.world_h,
            "grid_size": self._canvas.grid_size,
            "snap": self._canvas.snap_enabled,
            "grid_visible": self._canvas.grid_visible,
            "zoom": self._canvas.zoom,
        }
        # Nutzer-Default fuer NEUE Shows (ui_prefs.json) ...
        _save_prefs({"live_view": meta})
        # ... und P4: Show-spezifischer Zustand — wandert mit save_show /
        # Auto-Save in die .lshow und wird beim Laden wiederhergestellt.
        try:
            self._state.live_view_meta = dict(meta)
            self._canvas._notify_layout_changed()
        except Exception:
            pass

    def _sync_controls_from_canvas(self):
        """P4: Slider/Checkboxen an den (z. B. nach Show-Load) geaenderten
        Canvas-Zustand angleichen — ohne Echo-Persistierung."""
        try:
            widgets = [
                (self._zoom_slider, int(round(self._canvas.zoom * 100))),
                (self._sb_grid, int(self._canvas.grid_size)),
                (self._sb_world_w, int(self._canvas.world_w)),
                (self._sb_world_h, int(self._canvas.world_h)),
            ]
            for w, val in widgets:
                w.blockSignals(True)
                w.setValue(val)
                w.blockSignals(False)
            for cb, val in ((self._cb_snap, self._canvas.snap_enabled),
                            (self._cb_grid_vis, self._canvas.grid_visible)):
                cb.blockSignals(True)
                cb.setChecked(bool(val))
                cb.blockSignals(False)
            self._lbl_zoom.setText(f"{int(round(self._canvas.zoom * 100))} %")
        except (RuntimeError, AttributeError):
            pass  # View/Widgets (noch) nicht gebaut oder bereits zerstoert

    # ── Minimap positionieren ─────────────────────────────────────────────────

    def _minimap_passt(self) -> bool:
        """VIZ-116: ist die 2D-Flaeche gross genug fuer die Minimap?"""
        vp = self._scroll.viewport()
        return (vp.width() >= MINIKARTE_AB_BREITE
                and vp.height() >= MINIKARTE_AB_HOEHE)

    def _minimap_soll(self) -> bool:
        """VIZ-116: Schalter „Karte“ an UND genug Platz."""
        return bool(self._btn_minimap.isChecked()) and self._minimap_passt()

    def _position_minimap(self):
        """Positioniert die Minimap unten rechts im Viewport."""
        vp = self._scroll.viewport()
        mm = self._minimap
        # VIZ-116: nur in der 2D-Ansicht nachfuehren (3D blendet sie selbst aus).
        try:
            if self._view_stack.currentWidget() is self._page2d:
                soll = self._minimap_soll()
                if mm.isHidden() == soll:
                    mm.setVisible(soll)
        except (RuntimeError, AttributeError):
            pass
        mm.move(vp.width() - mm.width() - 10,
                vp.height() - mm.height() - 10)
        mm.raise_()
        self._position_zoom_overlay()

    def _position_zoom_overlay(self):
        """Positioniert das Zoom-Overlay unten rechts, direkt ueber der Minimap
        (ohne Minimap: ganz unten)."""
        if not hasattr(self, "_zoom_overlay") or not hasattr(self, "_minimap"):
            return
        vp = self._scroll.viewport()
        zo = self._zoom_overlay
        # VIZ-116: hoechstens ZOOM_LEISTE_ANTEIL der Breite (s. Konstante).
        self._zoom_overlay_kompakt(int(min(vp.width() - 2 * ZOOM_RAND,
                                           vp.width() * ZOOM_LEISTE_ANTEIL)),
                                   vp.width() - 2 * ZOOM_RAND)
        zo.adjustSize()
        x = vp.width() - zo.width() - ZOOM_RAND
        if self._minimap.isHidden():
            y = vp.height() - zo.height() - ZOOM_RAND
        else:
            y = vp.height() - self._minimap.height() - zo.height() - 18
        zo.move(max(4, x), max(4, y))
        zo.raise_()

    def _zoom_overlay_kompakt(self, platz: int, platz_knoepfe: int | None = None) -> None:
        """UI-122 (D-08): das Zoom-Overlay passt sich der Breite an.

        Bei 250 % ragte es 73 px aus der Flaeche, „+“ und „⤢“ fehlten. Jetzt
        wird erst der Regler kuerzer, dann faellt das Wort „Zoom“ weg, zuletzt
        der Regler ganz, ganz zuletzt die Prozentanzeige. −, + und ⤢ bleiben
        immer (Ziel am Finger 44 px)."""
        titel = getattr(self, "_zoom_titel", None)
        sl = self._zoom_slider
        lay = self._zoom_overlay.layout()
        if titel is None or lay is None:
            return
        klapp = getattr(self, "_btn_zoom_klapp", None)
        if klapp is not None and getattr(self, "_zoom_eingeklappt", False):
            # UI-141: eingeklappt bleibt nur der Knopf zum Aufklappen.
            for w in (titel, sl, self._lbl_zoom, self._btn_zoom_out,
                      self._btn_zoom_in, self._btn_fit):
                w.setVisible(False)
            klapp.setVisible(True)
            return
        for w in (self._btn_zoom_out, self._btn_zoom_in, self._btn_fit):
            w.setVisible(True)
        m = lay.contentsMargins()
        sp = lay.spacing()
        feste = [self._btn_zoom_out, self._btn_zoom_in, self._btn_fit]
        knoepfe = (m.left() + m.right()
                   + sum(max(w.sizeHint().width(), w.minimumWidth()) for w in feste)
                   + sp * (len(feste) - 1))
        if klapp is not None:
            # UI-141: der Klapp-Knopf kommt vor Prozent, Titel und Regler —
            # nur wenn selbst −, + und ⤢ kaum Platz haben, faellt er weg.
            klapp_b = max(klapp.sizeHint().width(), klapp.minimumWidth()) + sp
            # VIZ-116: der Klapp-Knopf misst an der vollen Breite — gerade im
            # kleinen Fenster soll die Leiste einklappbar bleiben.
            klapp_platz = platz if platz_knoepfe is None else max(platz, platz_knoepfe)
            klapp.setVisible(klapp_platz >= knoepfe + klapp_b)
            if klapp.isVisibleTo(self._zoom_overlay):
                knoepfe += klapp_b
        prozent_b = max(self._lbl_zoom.sizeHint().width(), 44) + sp
        self._lbl_zoom.setVisible(platz >= knoepfe + prozent_b)
        basis = knoepfe + prozent_b + sp
        titel_b = titel.sizeHint().width() + sp
        frei = platz - basis
        if frei >= ZOOM_REGLER_BREITE + titel_b:
            titel.setVisible(True)
            sl.setVisible(True)
            sl.setFixedWidth(ZOOM_REGLER_BREITE)
        elif frei >= ZOOM_REGLER_MIN + titel_b:
            titel.setVisible(True)
            sl.setVisible(True)
            sl.setFixedWidth(frei - titel_b)
        elif frei >= ZOOM_REGLER_MIN:
            titel.setVisible(False)
            sl.setVisible(True)
            sl.setFixedWidth(min(ZOOM_REGLER_BREITE, frei))
        else:
            titel.setVisible(False)
            sl.setVisible(False)

    def _zoom_klapp_text(self) -> None:
        """UI-141: Beschriftung/Tooltip des Klapp-Knopfs zum Zustand."""
        b = getattr(self, "_btn_zoom_klapp", None)
        if b is None:
            return
        if self._zoom_eingeklappt:
            b.setText("◂ Zoom")
            b.setToolTip("Zoom-Leiste aufklappen")
        else:
            b.setText("▸")
            b.setToolTip("Zoom-Leiste einklappen (gibt die Fläche darunter frei; "
                         "Zoomen geht weiter mit Strg+Mausrad oder zwei Fingern)")

    def _zoom_leiste_umschalten(self, *_) -> None:
        """UI-141: Zoom-Leiste ein-/ausklappen und den Zustand merken."""
        self._zoom_eingeklappt = not self._zoom_eingeklappt
        self._zoom_klapp_text()
        _save_prefs({ZOOM_LEISTE_PREF: {"eingeklappt": self._zoom_eingeklappt}})
        self._position_zoom_overlay()

    def _spalten_anwenden(self) -> None:
        """UI-122 (D-08): Schalter -> Sichtbarkeit von Spalten und Minimap."""
        self._left_panel.setVisible(self._btn_spalte_links.isChecked())
        self._right_panel.setVisible(self._btn_spalte_rechts.isChecked())
        self._minimap.setVisible(self._minimap_soll())

    def _on_spalten_schalter(self, _checked: bool = False) -> None:
        self._spalten_anwenden()
        _save_prefs({SPALTEN_PREF: {
            "links": self._btn_spalte_links.isChecked(),
            "rechts": self._btn_spalte_rechts.isChecked(),
            "minimap": self._btn_minimap.isChecked(),
        }})
        QTimer.singleShot(0, self._position_minimap)

    def _liste_breite_anpassen(self) -> None:
        """UI-141: am Finger bekommt die Geraeteliste mehr Breite — aber nur,
        wenn die Ansicht breit genug ist. In schmalen Fenstern (UI-122, 250 %
        Skalierung) bleibt die Zeichenflaeche wichtiger."""
        lp = getattr(self, "_left_panel", None)
        if lp is None:
            return
        breit = self._touch_aktiv() and self.width() >= LISTE_TOUCH_AB_BREITE
        soll = LISTE_BREITE_TOUCH if breit else LISTE_BREITE_MAUS
        if lp.width() != soll or lp.minimumWidth() != soll:
            lp.setFixedWidth(soll)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._liste_breite_anpassen()
        QTimer.singleShot(0, self._position_minimap)

    # ── Timer pausieren, wenn die Live View nicht der sichtbare Tab ist ───────

    def showEvent(self, event):
        super().showEvent(event)
        self._set_views_active(True)
        QTimer.singleShot(0, self._position_minimap)

    @abbau_still
    def hideEvent(self, event):
        super().hideEvent(event)
        self._set_views_active(False)

    def _set_views_active(self, on: bool):
        """Startet/stoppt Canvas-, Minimap- und Info-Timer (CPU sparen, wenn der
        Live-View-Tab nicht sichtbar ist)."""
        for obj in (getattr(self, "_canvas", None), getattr(self, "_minimap", None)):
            try:
                if obj is not None:
                    obj.set_active(on)
            except RuntimeError:
                pass
        try:
            if on:
                if not self._info_timer.isActive():
                    self._info_timer.start(500)
            else:
                self._info_timer.stop()
        except (RuntimeError, AttributeError):
            pass
        # Eingebettete 3D-Ansicht: DMX-Timer nur laufen lassen, wenn der Live-View-
        # Tab sichtbar UND die 3D-Seite aktiv ist.
        try:
            viz = getattr(self, "_viz3d", None)
            if viz is not None:
                if on and self._view_stack.currentWidget() is viz:
                    viz.on_shown()
                else:
                    viz.on_hidden()
        except (RuntimeError, AttributeError):
            pass

    # ── Fixture-Liste befuellen ───────────────────────────────────────────────

    def _refresh_fixture_list(self):
        """Befuellt den Geraete-Baum aus dem aktuellen Patch (Universe-Ordner)."""
        try:
            fixtures = self._state.get_patched_fixtures()
        except Exception:
            fixtures = []
        self._fixture_list.clear()
        by_universe: dict[int, list] = {}
        for f in fixtures:
            by_universe.setdefault(getattr(f, "universe", 0), []).append(f)
        for uni in by_universe.values():
            uni.sort(key=lambda x: getattr(x, "address", 0))
        for uni_num in sorted(by_universe.keys()):
            uni_item = QTreeWidgetItem(self._fixture_list, [f"Universe {uni_num}"])
            uni_item.setFlags(uni_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            uni_item.setExpanded(True)
            for f in by_universe[uni_num]:
                label = getattr(f, "label", None) or getattr(f, "fixture_type", "?") or "?"
                _txt = f"[{f.fid:03d}] {label}"
                child = QTreeWidgetItem(uni_item, [_txt])
                child.setToolTip(0, _txt)  # QOL-03: Vollname auch bei Kuerzung
                child.setData(0, Qt.ItemDataRole.UserRole, f.fid)
                child.setIcon(0, _mini.fixture_icon_for(f))
        self._apply_fixture_filter()

    def _apply_fixture_filter(self):
        """Blendet Kind-Items aus, deren Label nicht zum Suchtext passt;
        leere Universe-Ordner werden ausgeblendet."""
        text = (self._fixture_search.text() or "").strip().lower()
        root = self._fixture_list.invisibleRootItem()
        for i in range(root.childCount()):
            uni = root.child(i)
            visible = 0
            for j in range(uni.childCount()):
                child = uni.child(j)
                match = (text == "") or (text in child.text(0).lower())
                child.setHidden(not match)
                if match:
                    visible += 1
            uni.setHidden(visible == 0)

    # ── Gruppen-Liste befuellen ───────────────────────────────────────────────

    def _refresh_group_list(self):
        """Liest alle FixtureGroups aus der DB und befuellt self._group_list."""
        eng = getattr(self._state, "_show_engine", None)
        if eng is None:
            return
        try:
            import json as _json
            from sqlalchemy.orm import Session as _Session
            from src.core.database.models import FixtureGroup as _FG
            from sqlalchemy import select as _select
            with _Session(eng) as s:
                groups = list(
                    s.execute(_select(_FG).order_by(_FG.name)).scalars()
                )
                self._group_list.clear()
                from src.core.group_cells import base_fids_in_grid_order
                for g in groups:
                    # Anzahl GERAETE (Basis-fids) — Kopf-Matrix-Zellen "fid:head"
                    # zaehlen als EIN Geraet, nicht als N Zellen (FM16E-HEADCOUNT).
                    try:
                        from src.core.database.models import aufgeloeste_positionen
                        pos = aufgeloeste_positionen(g)   # FM-20
                        n = len(base_fids_in_grid_order(pos))
                    except Exception:
                        n = 0
                    item = QListWidgetItem(f"{g.name} ({n})")
                    item.setData(Qt.ItemDataRole.UserRole, g.id)
                    item.setIcon(_mini.folder_icon())
                    self._group_list.addItem(item)
        except Exception as e:
            print(f"[live_view] _refresh_group_list error: {e}")

    # ── Gruppe aus Auswahl erstellen ──────────────────────────────────────────

    def create_group_from_selection(self, name: str) -> int | None:
        """Erstellt eine neue FixtureGroup aus der aktuellen Canvas-Auswahl.

        Speichert als 1×N-Gruppe (cols=N, rows=1) in Auswahl-Reihenfolge.
        Gibt die neue Gruppen-ID zurueck, oder None bei Fehler.
        """
        fids = list(self._canvas._selected_fids)
        if not fids or not name.strip():
            return None
        eng = getattr(self._state, "_show_engine", None)
        if eng is None:
            return None
        # 1xN in Auswahl-Reihenfolge -> Programmer-Reihenfolge = Auswahl
        # Format: {"col,row": fid}  row-major → sortiere nach (row, col)
        positions = {f"{i},0": fid for i, fid in enumerate(fids)}
        import json as _json
        from sqlalchemy.orm import Session as _Session
        from src.core.database.models import FixtureGroup as _FG
        gid = None
        try:
            with _Session(eng) as s:
                g = _FG(name=name.strip(), cols=len(fids), rows=1,
                        positions_json=_json.dumps(positions))
                s.add(g)
                s.commit()
                gid = g.id
        except Exception as e:
            print(f"[live_view] create group error: {e}")
            return None
        # Programmer + Patcher aktualisieren (beide lauschen auf PATCH_CHANGED)
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.GROUP_CHANGED, None)
        except Exception:
            pass
        self._refresh_group_list()
        return gid

    # ── Gruppen-Button-Handler ────────────────────────────────────────────────

    def _on_create_group_clicked(self):
        """Handler fuer 'Gruppe aus Auswahl…' Button."""
        if not self._canvas._selected_fids:
            QMessageBox.information(
                self, "Gruppe erstellen",
                "Erst Fixtures auswählen — 'Mehrfachauswahl' oben einschalten und antippen, "
                "oder auf leerer Fläche einen Rahmen ziehen."
            )
            return
        name, ok = QInputDialog.getText(
            self, "Gruppe erstellen",
            f"Name der neuen Gruppe ({len(self._canvas._selected_fids)} Fixture(s)):"
        )
        if not ok:
            return
        if not name.strip():
            # FM-84: leerer Name mit OK — nicht still nichts tun.
            self._set_status("Keine Gruppe erstellt: bitte einen Namen eingeben")
            return
        gid = self.create_group_from_selection(name)
        if gid is not None:
            # Auf den Gruppen-Reiter wechseln
            self._left_tabs.setCurrentIndex(1)
            # Statushinweis im Footer (sticky, wird nicht sofort ueberschrieben)
            self._set_status(f"Gruppe \"{name.strip()}\" erstellt (ID {gid})")

    def _on_multi_toggle(self, checked: bool):
        """Schaltet den Touch-Mehrfachauswahl-Modus um.

        Wirkt auf Canvas UND linke Liste: im Modus toggelt einfaches Antippen
        eines Listeneintrags die Auswahl (Qt MultiSelection — kein Strg/Shift
        nötig); aus = gewohnte ExtendedSelection mit Strg/Shift."""
        self._canvas.set_multi_select_mode(checked)
        from PySide6.QtWidgets import QAbstractItemView
        mode = (QAbstractItemView.SelectionMode.MultiSelection if checked
                else QAbstractItemView.SelectionMode.ExtendedSelection)
        self._fixture_list.setSelectionMode(mode)
        if checked:
            self._set_status("Mehrfachauswahl AN: Antippen sammelt (Fläche und Liste)")
        else:
            self._clear_status()
            self._update_selection_label()

    def _on_clear_selection(self):
        """Leert die aktuelle Auswahl in der Live View."""
        self._canvas._selected_fids = []
        self._canvas._emit_selection()
        self._canvas.update()

    def _on_add_selection_to_group_clicked(self):
        """Fügt die aktuell ausgewählten Fixtures der angezeigten Gruppe hinzu."""
        gid = self._detail_group_id
        if gid is None:
            return
        to_add = list(self._canvas._selected_fids)
        if not to_add:
            QMessageBox.information(
                self, "Zur Gruppe hinzufügen",
                "Erst Fixtures im Bühnen-Layout auswählen — 'Mehrfachauswahl' oben "
                "einschalten und antippen, oder auf leerer Fläche einen Rahmen ziehen."
            )
            return
        eng = getattr(self._state, "_show_engine", None)
        if eng is None:
            return
        try:
            import json as _json
            from sqlalchemy.orm import Session as _Session
            from src.core.database.models import FixtureGroup as _FG
            with _Session(eng) as s:
                g = s.get(_FG, gid)
                if g is None:
                    return
                try:
                    pos = _json.loads(g.positions_json or "{}")
                except Exception:
                    pos = {}
                # bestehende Reihenfolge (row-major) + neue fids anhängen (keine Duplikate)
                merged = [
                    fid for _, fid in sorted(
                        pos.items(),
                        key=lambda kv: (int(kv[0].split(",")[1]),
                                        int(kv[0].split(",")[0]))
                    )
                ]
                added = 0
                for fid in to_add:
                    if fid not in merged:
                        merged.append(fid)
                        added += 1
                new_pos = {f"{i},0": fid for i, fid in enumerate(merged)}
                g.positions_json = _json.dumps(new_pos)
                g.cols = max(1, len(merged))
                s.commit()
        except Exception as e:
            print(f"[live_view] _on_add_selection_to_group_clicked error: {e}")
            return
        # Sync + Detail/Liste/Highlight aktualisieren (gleiches Muster wie entfernen)
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.GROUP_CHANGED, None)
        except Exception:
            pass
        self._refresh_group_list()
        for i in range(self._group_list.count()):
            it = self._group_list.item(i)
            if it and it.data(Qt.ItemDataRole.UserRole) == gid:
                self._on_group_selected(it)
                break
        self._set_status(f"{added} Fixture(s) zur Gruppe hinzugefügt")

    def _on_delete_group_clicked(self):
        """Loescht die aktuell in der Gruppen-Liste gewaehlte Gruppe."""
        item = self._group_list.currentItem()
        if item is None:
            return
        gid = item.data(Qt.ItemDataRole.UserRole)
        group_name = item.text()
        reply = QMessageBox.question(
            self, "Gruppe löschen",
            f'Gruppe "{group_name}" wirklich löschen?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        eng = getattr(self._state, "_show_engine", None)
        if eng is None:
            return
        try:
            from sqlalchemy.orm import Session as _Session
            from src.core.database.models import FixtureGroup as _FG
            from sqlalchemy import delete as _delete
            with _Session(eng) as s:
                # FM-20: Obergruppen behalten die Geraete dieses Blocks.
                from src.core.database.models import verweise_einbetten
                _alt = s.get(_FG, gid)
                if _alt is not None:
                    verweise_einbetten(s, _alt.uid)
                s.execute(_delete(_FG).where(_FG.id == gid))
                s.commit()
        except Exception as e:
            QMessageBox.warning(self, "Fehler", str(e))
            return
        # Wenn die gerade im Detail angezeigte Gruppe gelöscht wurde → verstecken
        if self._detail_group_id == gid:
            self._detail_group_id = None
            self._group_detail_box.setVisible(False)
            self._canvas.set_highlight(set())
        # Sync + Refresh
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.GROUP_CHANGED, None)
        except Exception:
            pass
        self._refresh_group_list()

    # ── Gruppen-Selektion → Highlight + Detail ────────────────────────────────

    def _on_group_selected(self, item: QListWidgetItem):
        """Wird aufgerufen wenn eine Gruppe in der Liste angeklickt wird."""
        gid = item.data(Qt.ItemDataRole.UserRole)
        if gid is None:
            return
        eng = getattr(self._state, "_show_engine", None)
        if eng is None:
            return
        try:
            import json as _json
            from sqlalchemy.orm import Session as _Session
            from src.core.database.models import FixtureGroup as _FG
            with _Session(eng) as s:
                g = s.get(_FG, gid)
                if g is None:
                    return
                try:
                    from src.core.database.models import aufgeloeste_positionen
                    pos = aufgeloeste_positionen(g, s)   # FM-20
                except Exception:
                    pos = {}
                # FM16E-HEADCOUNT: Basis-fids in Rasterreihenfolge (eine Quelle
                # group_cells). Kopf-Zellen "fid:head" -> int-Basis-fid -> Canvas-
                # Highlight matcht, Count zeigt GERAETE, und f"{fid:03d}" unten wirft
                # nicht mehr auf einem Roh-String.
                from src.core.group_cells import base_fids_in_grid_order
                fids = base_fids_in_grid_order(pos)
                self._detail_group_id = gid
                # Canvas Highlight setzen
                self._canvas.set_highlight(set(fids))
                # Detail-Panel befuellen
                self._edit_group_name.blockSignals(True)
                self._edit_group_name.setText(g.name or "")
                self._edit_group_name.blockSignals(False)
                self._lbl_group_count.setText(f"{len(fids)} Fixtures")
                self._group_members.clear()
                # Fixture-Labels holen
                try:
                    fixtures = self._state.get_patched_fixtures()
                    label_map = {f.fid: (getattr(f, "label", None) or
                                         getattr(f, "fixture_type", "?") or "?")
                                 for f in fixtures}
                    fixture_map = {f.fid: f for f in fixtures}
                except Exception:
                    label_map = {}
                    fixture_map = {}
                for fid in fids:
                    lbl = label_map.get(fid, "?")
                    member_item = QListWidgetItem(f"[{fid:03d}] {lbl}")
                    member_item.setData(Qt.ItemDataRole.UserRole, fid)
                    if fid in fixture_map:
                        member_item.setIcon(_mini.fixture_icon_for(fixture_map[fid]))
                    self._group_members.addItem(member_item)
                self._group_detail_box.setVisible(True)
        except Exception as e:
            print(f"[live_view] _on_group_selected error: {e}")

    def _on_group_name_edited(self):
        """P3: Gruppenname aus dem Detail-Panel speichern. Leerer Name wird
        verworfen (alter Name bleibt); der neue Name verteilt sich ueber
        GROUP_CHANGED an Programmer/Patch/Matrix."""
        gid = getattr(self, "_detail_group_id", None)
        if gid is None:
            return
        name = (self._edit_group_name.text() or "").strip()
        eng = getattr(self._state, "_show_engine", None)
        if eng is None:
            return
        try:
            from sqlalchemy.orm import Session as _Session
            from src.core.database.models import FixtureGroup as _FG
            with _Session(eng) as s:
                g = s.get(_FG, gid)
                if g is None:
                    return
                if not name:
                    # leeren Namen nicht zulassen -> Feld zuruecksetzen
                    self._edit_group_name.blockSignals(True)
                    self._edit_group_name.setText(g.name or "")
                    self._edit_group_name.blockSignals(False)
                    return
                if name == (g.name or ""):
                    return
                g.name = name
                s.commit()
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.GROUP_CHANGED, None)
        except Exception as e:
            print(f"[live_view] group rename error: {e}")

    # ── Fixture aus Gruppe entfernen ──────────────────────────────────────────

    def _on_remove_member_clicked(self):
        """Entfernt das gewaehlte Fixture aus der aktuell angezeigten Gruppe."""
        member_item = self._group_members.currentItem()
        if member_item is None:
            return
        fid_to_remove = member_item.data(Qt.ItemDataRole.UserRole)
        if fid_to_remove is None:
            return
        gid = self._detail_group_id
        if gid is None:
            return
        eng = getattr(self._state, "_show_engine", None)
        if eng is None:
            return
        try:
            import json as _json
            from sqlalchemy.orm import Session as _Session
            from src.core.database.models import FixtureGroup as _FG
            with _Session(eng) as s:
                g = s.get(_FG, gid)
                if g is None:
                    return
                try:
                    pos = _json.loads(g.positions_json or "{}")
                except Exception:
                    pos = {}
                # Reihenfolge der uebrigen beibehalten (row-major), neu nummerieren
                remaining = [
                    fid for _, fid in sorted(
                        pos.items(),
                        key=lambda kv: (int(kv[0].split(",")[1]),
                                        int(kv[0].split(",")[0]))
                    )
                    if fid != fid_to_remove
                ]
                new_pos = {f"{i},0": fid for i, fid in enumerate(remaining)}
                g.positions_json = _json.dumps(new_pos)
                g.cols = max(1, len(remaining))
                s.commit()
        except Exception as e:
            print(f"[live_view] _on_remove_member_clicked error: {e}")
            return
        # Sync + Refresh Detail + Liste + Highlight
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.GROUP_CHANGED, None)
        except Exception:
            pass
        self._refresh_group_list()
        # Detail neu laden: Gruppe aus Liste neu selektieren
        for i in range(self._group_list.count()):
            it = self._group_list.item(i)
            if it and it.data(Qt.ItemDataRole.UserRole) == gid:
                self._on_group_selected(it)
                break

    # ── Status-Refresh ────────────────────────────────────────────────────────

    def _refresh_info(self):
        try:
            fixtures = self._state.get_patched_fixtures()
        except Exception:
            fixtures = []
        self._lbl_info.setText(f"{len(fixtures)} Geräte im Patch")
        self._update_selection_label()

    # ── Footer-Status (sticky-faehig) ─────────────────────────────────────────

    def _set_status(self, msg: str, sticky_sec: float = 4.0):
        """Zeigt eine kurzlebige Statusmeldung im Footer, die der Info-Timer
        sticky_sec Sekunden lang NICHT mit dem Auswahl-Text ueberschreibt."""
        self._sticky_until = time.time() + sticky_sec
        self._lbl_selected.setText(msg)

    def _clear_status(self):
        """Hebt eine sticky-Meldung sofort auf (z. B. bei neuer Auswahl)."""
        self._sticky_until = 0.0

    def _update_selection_label(self):
        """Schreibt den Auswahl-Text in den Footer — respektiert sticky-Meldungen
        und nutzt ein einheitliches, lesbares Format (kein rohes fids=[…])."""
        if time.time() < getattr(self, "_sticky_until", 0.0):
            return
        sel = self._canvas._selected_fids
        n = len(sel)
        if n == 0:
            self._lbl_selected.setText("Selektion: -")
        elif n == 1:
            self._lbl_selected.setText(f"Selektion: 1 Fixture (fid={sel[0]})")
        else:
            self._lbl_selected.setText(f"Selektion: {n} Fixtures")

    def _on_fixture_clicked(self, fid: int):
        # Globaler State + Footer werden bereits ueber selection_changed
        # (_on_canvas_selection_changed) gepflegt — hier nichts doppelt setzen,
        # sonst zwei SELECTION_CHANGED-Emits pro Klick.
        pass

    def _on_tree_selection_changed(self):
        """P2: Auswahl in der linken Liste -> Canvas-Highlight + globaler State.
        Universe-Ordner (UserRole=None) werden ignoriert."""
        if self._tree_sync_guard:
            return
        fids: list[int] = []
        for it in self._fixture_list.selectedItems():
            fid = it.data(0, Qt.ItemDataRole.UserRole)
            if fid is not None:
                fids.append(int(fid))
        self._canvas.set_selection(fids)
        try:
            self._state.set_selected_fids(fids)
        except Exception:
            pass
        self._clear_status()
        self._update_selection_label()

    def _mirror_selection_to_tree(self, fids):
        """Canvas-Auswahl in der linken Liste markieren (ohne Echo)."""
        self._tree_sync_guard = True
        try:
            wanted = set(int(f) for f in fids)
            for i in range(self._fixture_list.topLevelItemCount()):
                top = self._fixture_list.topLevelItem(i)
                for j in range(top.childCount()):
                    ch = top.child(j)
                    fid = ch.data(0, Qt.ItemDataRole.UserRole)
                    ch.setSelected(fid is not None and int(fid) in wanted)
        except Exception:
            pass
        finally:
            self._tree_sync_guard = False

    def _on_canvas_selection_changed(self):
        """Wird bei jeder Aenderung der Canvas-Auswahl aufgerufen (Phase 7b)."""
        try:
            self._state.set_selected_fids(list(self._canvas._selected_fids))
        except Exception:
            pass
        self._mirror_selection_to_tree(self._canvas._selected_fids)
        self._clear_status()
        self._update_selection_label()

    def _on_global_selection_changed(self, fids=None):
        """Globale Programmer-Auswahl in der Live View spiegeln (goldener Ring +
        Listen-Markierung). set_selection emittiert NICHT zurueck -> kein Loop;
        set_selected_fids feuert bei gleicher Auswahl ohnehin nicht erneut."""
        try:
            if fids is None:
                fids = self._state.get_selected_fids()
            self._canvas.set_selection(list(fids))
            # FM-51 C: ein nur ueber Weiss gewaehltes Geraet fehlt im Payload
            # (selected_fids) — es bekommt trotzdem seinen Ring.
            nur_weiss = getattr(self._state, "nur_weiss_fids", None)
            self._canvas.set_teil_markierung(
                nur_weiss() if callable(nur_weiss) else ())
            self._mirror_selection_to_tree(fids)
            self._clear_status()
            self._update_selection_label()
        except (RuntimeError, AttributeError):
            pass

    def _on_canvas_context_menu(self, fid: int, global_pos):
        """Kontextmenue auf der Canvas (Rechtsklick) — bleibt im Live-View-Umfang."""
        from PySide6.QtWidgets import QMenu
        n = len(self._canvas._selected_fids)
        menu = QMenu(self)
        act_group = menu.addAction("＋ Gruppe aus Auswahl …")
        act_group.setEnabled(n > 0)
        act_clear = menu.addAction("Auswahl leeren")
        act_clear.setEnabled(n > 0)
        chosen = menu.exec(global_pos)
        if chosen is act_group:
            self._on_create_group_clicked()
        elif chosen is act_clear:
            self._on_clear_selection()
