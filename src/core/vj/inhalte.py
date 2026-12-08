"""VJ-1: Bildschirm-Inhalte als numpy-Generatoren.

Jeder Inhalt liefert fuer eine Bereichsgroesse ``breite x hoehe`` ein Bild
``(hoehe, breite, 3)`` uint8 (RGB). Die Zeitachse ist die Beat-Position
(:class:`Kontext.beat`, aus :mod:`.takt`), damit alles zur Musik laeuft.

* **Formel-Inhalte** (schwarz, Vollfarbe, Verlauf, Tunnel, Ringe, Partikel,
  Spektrum) sind reine Funktionen von Groesse und Kontext: gleicher Kontext,
  gleiches Bild (auch die Partikel — ihr Zufall kommt aus ``saat``).
* **Matrix-Adapter:** die vorhandenen Matrix-Algorithmen (``rgb_matrix``)
  rechnen grob (:data:`MATRIX_SPALTEN` x passend viele Zeilen je Bereich) und
  werden mit nearest hochskaliert — der LED-Look ist gewollt. Zufalls-
  Algorithmen (Zufall, Feuer, Regen) sind dabei nicht deterministisch.
* **Medien** (Bild, animiertes GIF, Video) kommen ueber den FM-81-Leser
  (``matrix_media``): Dekodieren im Hintergrund, der Renderer holt nur das
  fertige Raster. Ohne PyAV meldet ein Video ``VIDEO_OHNE_AV`` und bleibt
  schwarz, Bild/GIF gehen immer.

Farbe aendert nie die Helligkeit des Bereichs: Dimmer, Master und Strobe
wirken erst im Compositor (VJ-1d). Die Inhalte arbeiten mit voller
Helligkeit; die Palette (``farben``) bestimmt nur den Farbton.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from . import katalog

#: Standard-Palette: Weiss zuerst, damit „Vollfarbe" mit der Einfaerbung
#: (color_r/g/b als Multiplikator) jede Farbe zeigen kann.
STANDARD_FARBEN = ((255, 255, 255), (255, 0, 128), (0, 128, 255), (255, 160, 0))
#: Grobraster des Matrix-Adapters (Spalten je Bereich).
MATRIX_SPALTEN = 32
#: Raster, in dem Medien dekodiert werden (Spalten je Bereich).
MEDIEN_SPALTEN = 160


@dataclass
class Kontext:
    """Eingaben eines Bilds. ``beat`` = Beat-Position, ``zeit`` = Sekunden."""
    beat: float = 0.0
    zeit: float = 0.0
    farben: tuple = STANDARD_FARBEN
    spektrum: "np.ndarray | None" = None    # Baender 0..1 (BeatDetector.get_spectrum)
    pegel: float = 0.0                       # 0..1 (BeatDetector.get_volume_level)
    saat: int = 0
    parameter: dict = field(default_factory=dict)


# ── Hilfen ─────────────────────────────────────────────────────────────────

def _schwarz(b: int, h: int) -> np.ndarray:
    return np.zeros((h, b, 3), np.uint8)


def _farben(ktx: Kontext) -> np.ndarray:
    f = [tuple(c)[:3] for c in (ktx.farben or ()) if c is not None]
    return np.asarray(f or STANDARD_FARBEN, np.float32)


@lru_cache(maxsize=16)
def _gitter(b: int, h: int):
    """Normierte Koordinaten (Mitte 0, kurze Seite -1..1), Radius, Winkel."""
    s = 2.0 / max(1, min(b, h))
    x = (np.arange(b, dtype=np.float32) - (b - 1) / 2.0) * s
    y = (np.arange(h, dtype=np.float32) - (h - 1) / 2.0) * s
    xx, yy = np.meshgrid(x, y)
    r = np.sqrt(xx * xx + yy * yy)
    a = np.arctan2(yy, xx)
    for arr in (xx, yy, r, a):
        arr.setflags(write=False)
    return xx, yy, r, a


def _palette(werte: np.ndarray, pal: np.ndarray) -> np.ndarray:
    """Werte 0..1 (zyklisch) -> weich ueberblendete Palettenfarbe (float32 RGB)."""
    n = len(pal)
    if n == 1:
        return np.broadcast_to(pal[0], werte.shape + (3,)).astype(np.float32)
    t = (werte % 1.0) * n
    i0 = np.floor(t).astype(np.int32) % n
    i1 = (i0 + 1) % n
    f = (t - np.floor(t))[..., None]
    return pal[i0] * (1.0 - f) + pal[i1] * f


def _u8(bild: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(np.clip(bild, 0, 255).astype(np.uint8))


def _puls(beat: float, schaerfe: float = 4.0) -> float:
    """1 auf dem Schlag, faellt bis zum naechsten ab."""
    return float(math.exp(-schaerfe * (beat - math.floor(beat))))


# ── Formel-Inhalte ─────────────────────────────────────────────────────────

class Erzeuger:
    """Basis: ``bild(b, h, ktx)``; ``meldung`` traegt einen Hinweis (leer = gut)."""
    meldung: str = ""

    def bild(self, b: int, h: int, ktx: Kontext) -> np.ndarray:  # pragma: no cover
        raise NotImplementedError


class _Schwarz(Erzeuger):
    def bild(self, b, h, ktx):
        return _schwarz(b, h)


class _Vollfarbe(Erzeuger):
    def bild(self, b, h, ktx):
        out = np.empty((h, b, 3), np.uint8)
        out[:] = np.clip(_farben(ktx)[0], 0, 255).astype(np.uint8)
        return out


LUT_GROESSE = 1024


def _palette_lut(pal: np.ndarray) -> np.ndarray:
    """Palette als Tabelle (LUT_GROESSE x 3, uint8) fuer zyklische Werte 0..1."""
    return _u8(_palette(np.arange(LUT_GROESSE, dtype=np.float32) / LUT_GROESSE, pal))


@lru_cache(maxsize=16)
def _verlauf_basis(b: int, h: int) -> np.ndarray:
    xx, yy, _r, _a = _gitter(b, h)
    breite = float(xx.max() - xx.min()) or 1.0
    w = ((xx - xx.min()) / breite * 0.999 + yy * 0.15) * LUT_GROESSE
    w = w.astype(np.int32)
    w.setflags(write=False)
    return w


class _Verlauf(Erzeuger):
    """Farbverlauf durch die Palette, wandert einen Durchlauf je 4 Beats."""
    def bild(self, b, h, ktx):
        versatz = int((-ktx.beat / 4.0 % 1.0) * LUT_GROESSE)
        idx = (_verlauf_basis(b, h) + versatz) & (LUT_GROESSE - 1)
        return _palette_lut(_farben(ktx))[idx]


NEBEL_STUFEN = 64


@lru_cache(maxsize=16)
def _tunnel_basis(b: int, h: int):
    _xx, _yy, r, a = _gitter(b, h)
    rr = np.maximum(r, 0.02)
    tiefe = (2.0 / rr).astype(np.float32)               # zwei Halbringe je Beat
    winkel = (a / (2 * math.pi) * 8.0 + 8.0).astype(np.float32)
    # Nebel (Mitte dunkel) in NEBEL_STUFEN Stufen -> Farbe per Tabelle.
    nebel = (np.clip(rr * 1.4, 0.0, 1.0) * (NEBEL_STUFEN - 1) + 0.5).astype(np.int32)
    for arr in (tiefe, winkel, nebel):
        arr.setflags(write=False)
    return tiefe, winkel, nebel


class _Tunnel(Erzeuger):
    """Klassischer Tunnel: ein Ring je Beat kommt auf einen zu, Segmente drehen."""
    def bild(self, b, h, ktx):
        tiefe, winkel, nebel = _tunnel_basis(b, h)
        beat = float(ktx.beat)
        ring = (tiefe + (beat % 1024.0) * 2.0).astype(np.int32)
        seg = (winkel + (beat * 0.25) % 2.0).astype(np.int32)
        muster = (ring ^ seg) & 1                          # Schachbrett im Tunnel
        pal = _farben(ktx)
        hell = 0.75 + 0.25 * _puls(beat)
        stufen = np.linspace(0.0, hell, NEBEL_STUFEN, dtype=np.float32)
        zwei = np.stack([pal[1 % len(pal)], pal[0]])                 # (2, 3)
        tabelle = _u8(zwei[:, None, :] * stufen[None, :, None]).reshape(-1, 3)
        return tabelle[muster * NEBEL_STUFEN + nebel]


@lru_cache(maxsize=16)
def _radius_index(b: int, h: int):
    _xx, _yy, r, _a = _gitter(b, h)
    rmax = float(r.max()) or 1.0
    idx = np.minimum((r / rmax * (LUT_GROESSE - 1)).astype(np.int32), LUT_GROESSE - 1)
    idx.setflags(write=False)
    return idx


class _Ringe(Erzeuger):
    """Pulsierende Ringe: je Beat startet ein Ring in der Mitte und laeuft aus."""
    def bild(self, b, h, ktx):
        pal = _farben(ktx)
        r = np.linspace(0.0, 1.0, LUT_GROESSE, dtype=np.float32)   # Radius / rmax
        profil = np.zeros((LUT_GROESSE, 3), np.float32)
        breite = 0.06
        beat = float(ktx.beat)
        ganz = math.floor(beat)
        for k in range(4):                                 # die letzten 4 Ringe
            alter = beat - (ganz - k)                      # Beats seit Start
            staerke = max(0.0, 1.0 - alter / 4.0)
            if staerke <= 0:
                continue
            band = np.exp(-((r - alter / 3.0) / breite) ** 2) * staerke
            profil += band[:, None] * pal[(ganz - k) % len(pal)]
        return _u8(profil)[_radius_index(b, h)]


class _Partikel(Erzeuger):
    """Partikel fliegen von der Mitte nach aussen, blitzen auf dem Schlag."""
    ANZAHL = 160

    def bild(self, b, h, ktx):
        rng = np.random.default_rng(int(ktx.saat) & 0xFFFFFFFF)
        n = self.ANZAHL
        start = rng.random(n)
        winkel = rng.random(n) * 2 * math.pi
        tempo = 0.15 + rng.random(n) * 0.35                # Radius je Beat
        groesse = 1 + (rng.random(n) * 3).astype(np.int32)
        farb_i = rng.integers(0, 1 << 16, n)
        pal = _farben(ktx)
        weg = (start + tempo * ktx.beat) % 1.0             # 0 Mitte .. 1 Rand
        halb = 0.5 * math.hypot(b, h)
        px = (b / 2.0 + np.cos(winkel) * weg * halb).astype(np.int32)
        py = (h / 2.0 + np.sin(winkel) * weg * halb).astype(np.int32)
        hell = (0.35 + 0.65 * _puls(ktx.beat, 6.0)) * np.minimum(1.0, weg * 3.0)
        skala = max(1, min(b, h) // 120)
        out = np.zeros((h, b, 3), np.float32)
        for i in range(n):
            g = int(groesse[i]) * skala
            x0, y0 = int(px[i]) - g, int(py[i]) - g
            x1, y1 = x0 + 2 * g + 1, y0 + 2 * g + 1
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(b, x1), min(h, y1)
            if x0 < x1 and y0 < y1:
                out[y0:y1, x0:x1] += pal[int(farb_i[i]) % len(pal)] * float(hell[i])
        return _u8(out)


class _Spektrum(Erzeuger):
    """Spektrum-Balken: echte Baender vom BeatDetector, sonst taktgetrieben."""
    BAENDER = 16

    def bild(self, b, h, ktx):
        if ktx.spektrum is not None and len(ktx.spektrum):
            roh = np.clip(np.asarray(ktx.spektrum, np.float32), 0.0, 1.0)
            werte = np.interp(np.linspace(0, len(roh) - 1, self.BAENDER),
                              np.arange(len(roh)), roh)
        else:
            i = np.arange(self.BAENDER, dtype=np.float32)
            welle = 0.5 + 0.5 * np.sin(i * 0.9 + ktx.beat * math.pi * 0.5)
            werte = np.clip(0.15 + 0.85 * welle * (0.4 + 0.6 * _puls(ktx.beat, 3.0)), 0, 1)
        pal = _farben(ktx)
        oben = pal[1 % len(pal)]
        unten = pal[0]
        hoehe_y = (np.arange(h, dtype=np.float32)[::-1] + 0.5) / max(1, h)   # 0 unten .. 1 oben
        verlauf = unten * (1 - hoehe_y[:, None]) + oben * hoehe_y[:, None]   # (h, 3)
        spalte = (np.arange(b) * self.BAENDER // max(1, b)).astype(np.int32)
        innen = ((np.arange(b) * self.BAENDER) % max(1, b)) < max(1, b) * 0.8
        an = (hoehe_y[:, None] <= werte[spalte][None, :]) & innen[None, :]
        out = np.where(an[..., None], verlauf[:, None, :], 0.0)
        return _u8(out)


# ── Matrix-Adapter ─────────────────────────────────────────────────────────

@lru_cache(maxsize=32)
def _hochskalierung(quell_b: int, quell_h: int, b: int, h: int):
    zeilen = (np.arange(h) * quell_h // max(1, h)).astype(np.intp)
    spalten = (np.arange(b) * quell_b // max(1, b)).astype(np.intp)
    return zeilen, spalten


def raster_fuer(b: int, h: int, spalten: int) -> tuple[int, int]:
    """Grobraster (Spalten, Zeilen) mit dem Seitenverhaeltnis des Bereichs."""
    sp = max(1, min(int(spalten), int(b)))
    ze = max(1, min(int(h), int(round(sp * h / max(1, b)))))
    return sp, ze


class MatrixErzeuger(Erzeuger):
    """Ein Matrix-Algorithmus aus ``rgb_matrix`` auf einem Bildschirm-Bereich."""

    def __init__(self, algorithmus: str):
        from src.core.engine.rgb_matrix import RgbAlgorithm, RgbMatrixInstance
        self.algorithmus = RgbAlgorithm(algorithmus)
        self._klasse = RgbMatrixInstance
        self._matrix = None
        self._raster = (0, 0)

    def _matrix_fuer(self, sp: int, ze: int):
        if self._matrix is None or self._raster != (sp, ze):
            m = self._klasse(name="VJ", cols=sp, rows=ze,
                             fixture_grid=list(range(1, sp * ze + 1)),
                             algorithm=self.algorithmus)
            self._matrix, self._raster = m, (sp, ze)
        return self._matrix

    def bild(self, b, h, ktx):
        sp, ze = raster_fuer(b, h, int(ktx.parameter.get("matrix_spalten", MATRIX_SPALTEN)))
        m = self._matrix_fuer(sp, ze)
        pal = [tuple(int(v) for v in c) for c in _farben(ktx)]
        m.color1 = pal[0 % len(pal)]
        m.color2 = pal[1 % len(pal)]
        m.color3 = pal[2 % len(pal)]
        schritte = float(ktx.parameter.get("schritte_je_beat", 1.0))
        pixel = m._render(ktx.beat * schritte)
        grob = np.asarray(pixel, np.uint8).reshape(ze, sp, 3)
        zeilen, spalten = _hochskalierung(sp, ze, b, h)
        return np.ascontiguousarray(grob[zeilen][:, spalten])


# ── Medien (FM-81: Bild, GIF, Video) ───────────────────────────────────────

class MedienErzeuger(Erzeuger):
    """Bild/GIF/Video aus dem Medien-Ordner (``parameter['medien']``, relativ).

    ``parameter``: ``medien`` (Name im Medien-Ordner), ``einpassen``
    (fit/fill/stretch, Standard fill), ``schleife`` (Standard True),
    ``medien_tempo`` (Abspieltempo, Standard 1). Die Medienzeit ist
    ``ktx.zeit`` x Tempo — Videos laufen in Echtzeit, nicht im Beat.
    """

    def __init__(self):
        self.meldung = ""
        self._quelle = None        # zuletzt umgewandelte Pixel-Liste
        self._feld = None
        self._video = None         # VJ-6: importiertes Video (``vj:<hash>``)

    def _vj_video(self):
        if self._video is None:
            from . import video
            self._video = video.VideoErzeuger()
        return self._video

    def vorladen(self, b, h, parameter) -> bool:
        """VJ-6: Startbild eines importierten Videos vor dem Fang dekodieren."""
        from . import medien
        hsh = medien.hash_aus(parameter.get("medien"))
        if hsh is None:
            return True
        return self._vj_video().vorladen(hsh, b, h, parameter)

    def schliessen(self) -> None:
        if self._video is not None:
            self._video.schliessen()
            self._video = None

    def bild(self, b, h, ktx):
        from src.core.engine import matrix_media
        from . import medien
        p = ktx.parameter
        hsh = medien.hash_aus(p.get("medien"))
        if hsh is not None:
            # VJ-6: volle Bereichsgroesse, Zeitmodus ueber den Beat.
            vid = self._vj_video()
            bild = vid.bild(hsh, b, h, float(ktx.beat), float(ktx.zeit), p)
            self.meldung = vid.meldung or vid.hinweis
            if bild is None:
                return _schwarz(b, h)
            if bild.shape[:2] != (h, b):     # A-Slot noch in alter Groesse
                zeilen, spalten = _hochskalierung(bild.shape[1], bild.shape[0], b, h)
                return np.ascontiguousarray(bild[zeilen][:, spalten])
            return bild
        rel = str(p.get("medien") or "")
        sp, ze = raster_fuer(b, h, int(p.get("medien_spalten", MEDIEN_SPALTEN)))
        erg = matrix_media.bilder(rel, sp, ze, str(p.get("einpassen", "fill")), 0)
        self.meldung = erg.meldung
        t = float(ktx.zeit) * float(p.get("medien_tempo", 1.0))
        pixel = erg.bild_bei(t, bool(p.get("schleife", True)))
        if not pixel or len(pixel) != sp * ze:
            return _schwarz(b, h)
        if pixel is not self._quelle:
            self._feld = np.asarray(pixel, np.uint8).reshape(ze, sp, 3)
            self._quelle = pixel
        zeilen, spalten = _hochskalierung(sp, ze, b, h)
        return np.ascontiguousarray(self._feld[zeilen][:, spalten])


# ── Zugriff ────────────────────────────────────────────────────────────────

_FORMELN = {
    "schwarz": _Schwarz, "vollfarbe": _Vollfarbe, "verlauf": _Verlauf,
    "tunnel": _Tunnel, "ringe": _Ringe, "partikel": _Partikel,
    "spektrum": _Spektrum,
}


def erzeuger_fuer(inhalt_id: int) -> Erzeuger:
    """Neuer Erzeuger fuer eine Inhalts-ID (je Bereich einer; Matrix und
    Medien halten Zustand). Unbekannte ID -> schwarz."""
    eintrag = katalog.nach_id(inhalt_id)
    if eintrag is None:
        return _Schwarz()
    if eintrag.art == "matrix":
        return MatrixErzeuger(eintrag.matrix_algorithmus)
    if eintrag.art == "medien":
        return MedienErzeuger()
    return _FORMELN[eintrag.schluessel]()


def rendern(inhalt_id: int, breite: int, hoehe: int, ktx: Kontext | None = None) -> np.ndarray:
    """Ein Bild ohne gehaltenen Zustand (Tests, Vorschau eines Einzelbilds)."""
    b, h = max(1, int(breite)), max(1, int(hoehe))
    return erzeuger_fuer(inhalt_id).bild(b, h, ktx or Kontext())
