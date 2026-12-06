"""VJ-1d: Compositor — aus Kanalwerten und Takt ein Bildschirm-Bild.

Reihenfolge je Bereich (Bauplan):

    Inhalt(Beat x Tempo) x Einfaerbung, + Textmaske, x Dimmer x Master,
    x Strobe-Gatter

Regeln:

* **Farbe aendert nie die Helligkeit.** ``color_r/g/b`` faerben den Inhalt
  ein (Multiplikator); hell wird ein Bereich nur ueber Bereichs-Dimmer und
  Master. Farbe 0 macht den Bereich schwarz, laesst aber den Dimmerwert in
  Ruhe.
* **Intensitaet 0 haelt Inhalt und Phase.** Ist ein Bereich dunkel (Dimmer
  oder Master 0), uebernimmt er ein ``vj_inhalt``/``vj_tempo``/``vj_text``
  von 0 NICHT — BLACKOUT nullt alle Kanaele, und danach soll derselbe
  Inhalt mit fortlaufender Phase zurueckkommen, nicht neu anlaufen. Ein
  Wert ungleich 0 wird auch im Dunkeln uebernommen (Vorwahl).
* **Phase je Bereich** laeuft mit ``Takt x Tempo`` immer weiter, auch im
  Dunkeln und bei Inhaltswechsel.
* **Schwarz** (Blackout, Schwarz-Flag) liefert ein schwarzes Bild; der
  Zustand laeuft trotzdem weiter.

Die Textmaske entsteht NIE hier: :class:`TextMasken` ist nur ein Cache, den
der GUI-Thread (``src/ui/vj/text_maske.py``) fuellt. Fehlt eine Maske, wird
sie vorgemerkt und der Bereich zeigt so lange keinen Text.

Qt-frei.
"""
from __future__ import annotations

import math
import threading

import numpy as np

from src.core import strobe as _strobe

from . import inhalte, katalog
from .bildschirm_profil import TEXT_PLAETZE, TEXTARTEN
from .kanaele import BereichWerte, Plan, bereiche, werte_aus_frame
from .takt import tempo_faktor

#: Strobe-Kanal: bis hier offen (Profil-Bereich „Offen“ 0-9).
STROBE_OFFEN_BIS = 9
#: Textart-Schluessel nach Index (Kanal ``vj_textart``, Stufen zu je 8).
TEXTART_SCHLUESSEL = tuple(s for s, _n in TEXTARTEN)
#: Anteil der Bereichshoehe, den ein Text einnimmt.
TEXT_HOEHE = 0.35
#: Beats fuer einen Durchlauf der Laufschrift.
LAUF_BEATS = 8.0


def strobe_hz(wert: int) -> float:
    """``strobe``-Kanal des Bildschirms -> Hz (0 = offen)."""
    w = int(wert)
    if w <= STROBE_OFFEN_BIS:
        return 0.0
    return _strobe.HZ_MIN + (w - STROBE_OFFEN_BIS - 1) / (255 - STROBE_OFFEN_BIS - 1) \
        * (_strobe.HZ_MAX - _strobe.HZ_MIN)


def text_platz(wert: int) -> int:
    """``vj_text`` -> Platz 1..16, 0 = aus."""
    p = int(wert) // katalog.STUFE
    return p if 1 <= p <= TEXT_PLAETZE else 0


def textart(wert: int) -> str:
    i = int(wert) // katalog.STUFE
    return TEXTART_SCHLUESSEL[i] if 0 <= i < len(TEXTART_SCHLUESSEL) else "mitte"


# ── Text-Cache (gefuellt im GUI-Thread) ─────────────────────────────────────

class TextMasken:
    """Thread-sicherer Cache ``(text, schrift) -> Maske (H x W uint8)``.

    Der Render-Thread ruft :meth:`holen`; fehlt eine Maske, merkt er sie in
    :meth:`wuensche` vor. Der GUI-Thread baut sie und ruft :meth:`liefern`.
    :meth:`leeren` beim Show-Wechsel (Generation): danach werden Lieferungen
    der alten Generation verworfen."""

    def __init__(self):
        self._lock = threading.Lock()
        self._masken: dict = {}
        self._wuensche: set = set()
        self.generation = 0

    def holen(self, text: str, schrift: str = ""):
        key = (str(text), str(schrift))
        with self._lock:
            m = self._masken.get(key)
            if m is None:
                self._wuensche.add(key)
            return m

    def wuensche(self) -> list[tuple[tuple, int]]:
        """``[((text, schrift), generation), …]`` — und leert die Liste."""
        with self._lock:
            w = sorted(self._wuensche)
            self._wuensche.clear()
            return [(k, self.generation) for k in w]

    def liefern(self, key, maske, generation: int | None = None) -> bool:
        m = np.ascontiguousarray(np.asarray(maske, np.uint8))
        m.setflags(write=False)
        with self._lock:
            if generation is not None and generation != self.generation:
                return False
            self._masken[tuple(key)] = m
            return True

    def leeren(self) -> None:
        with self._lock:
            self._masken.clear()
            self._wuensche.clear()
            self.generation += 1

    def __len__(self) -> int:
        with self._lock:
            return len(self._masken)


def _skalieren(maske: np.ndarray, b: int, h: int) -> np.ndarray:
    mh, mb = maske.shape[:2]
    zeilen = (np.arange(h) * mh // max(1, h)).astype(np.intp)
    spalten = (np.arange(b) * mb // max(1, b)).astype(np.intp)
    return maske[zeilen][:, spalten]


def text_alpha(maske: np.ndarray, b: int, h: int, art: str,
               phase: float) -> np.ndarray | None:
    """Maske im Bereich ``b x h`` platziert (uint8 Alpha) oder None (unsichtbar)."""
    mh, mb = maske.shape[:2]
    if mh == 0 or mb == 0:
        return None
    frac = phase - math.floor(phase)
    skala = 1.0
    if art == "blinken" and frac >= 0.5:
        return None
    if art == "puls":
        skala = 0.8 + 0.2 * math.exp(-4.0 * frac)
    th = max(1, int(h * TEXT_HOEHE * skala))
    tb = max(1, int(round(mb * th / mh)))
    if art != "lauf" and tb > b * 0.92:          # muss in den Bereich passen
        tb = max(1, int(b * 0.92))
        th = max(1, int(round(mh * tb / mb)))
    m = _skalieren(maske, tb, th)
    y0 = (h - th) // 2
    if art == "lauf":
        weg = ((phase / LAUF_BEATS) % 1.0) * (b + tb)
        x0 = int(b - weg)
    else:
        x0 = (b - tb) // 2
    out = np.zeros((h, b), np.uint8)
    qx0, qx1 = max(0, -x0), min(tb, b - x0)
    if qx0 >= qx1:
        return None
    out[y0:y0 + th, x0 + qx0:x0 + qx1] = m[:, qx0:qx1]
    return out


# ── Compositor ──────────────────────────────────────────────────────────────

class _Bereich:
    __slots__ = ("inhalt", "tempo", "text", "textart", "erzeuger", "phase")

    def __init__(self):
        self.inhalt = katalog.SCHWARZ
        self.tempo = 128
        self.text = 0
        self.textart = 0
        self.erzeuger = None
        self.phase: float | None = None


def raster_kanten(laenge: int, n: int) -> list[int]:
    return [laenge * i // n for i in range(n + 1)]


class Compositor:
    """Ein Bildschirm: haelt je Bereich Inhalt, Erzeuger und Phase."""

    def __init__(self, plan: Plan, text_masken: TextMasken | None = None,
                 fps: float = 30.0):
        self.plan = plan
        self.text_masken = text_masken
        self.fps = float(fps)
        self._bereiche = [_Bereich() for _ in range(plan.anzahl)]
        self._beat: float | None = None
        self.meldungen: dict[int, str] = {}

    def passt(self, plan: Plan) -> bool:
        """Kann dieser Compositor ``plan`` uebernehmen (gleiches Raster)?"""
        return (plan.fid, plan.zeilen, plan.spalten) == \
            (self.plan.fid, self.plan.zeilen, self.plan.spalten)

    def zustand(self, k: int) -> tuple[int, float | None]:
        """(gemerkte Inhalts-ID, Phase) des Bereichs k — fuer Tests/Vorschau."""
        z = self._bereiche[k]
        return katalog.id_aus_dmx(z.inhalt), z.phase

    def _merken(self, z: _Bereich, w: BereichWerte, dunkel: bool) -> None:
        for name, wert in (("inhalt", w.inhalt), ("tempo", w.tempo),
                           ("text", w.text), ("textart", w.textart)):
            if dunkel and wert == 0:
                continue                      # Blackout/Dimmer 0: Inhalt halten
            setattr(z, name, wert)

    def bild_aus_frame(self, frame, beat: float, *, zeit: float = 0.0,
                       bildnummer: int = 0, schwarz: bool = False,
                       gm: float = 1.0, spektrum=None,
                       pegel: float = 0.0) -> np.ndarray:
        werte = werte_aus_frame(frame, self.plan.layout, self.plan.lo)
        return self.bild(bereiche(werte, self.plan.anzahl), beat, zeit=zeit,
                         bildnummer=bildnummer, schwarz=schwarz, gm=gm,
                         spektrum=spektrum, pegel=pegel)

    def bild(self, werte: list[BereichWerte], beat: float, *, zeit: float = 0.0,
             bildnummer: int = 0, schwarz: bool = False,
             gm: float = 1.0, spektrum=None, pegel: float = 0.0) -> np.ndarray:
        p = self.plan
        out = np.zeros((p.hoehe, p.breite, 3), np.uint8)
        d_beat = 0.0 if self._beat is None else max(0.0, beat - self._beat)
        self._beat = beat
        xs = raster_kanten(p.breite, p.spalten)
        ys = raster_kanten(p.hoehe, p.zeilen)
        gm = max(0.0, min(1.0, float(gm)))
        for k, (z, w) in enumerate(zip(self._bereiche, werte)):
            hell = (w.dimmer / 255.0) * (w.master / 255.0) * gm
            self._merken(z, w, dunkel=hell <= 0.0)
            z.phase = beat if z.phase is None else z.phase + d_beat * tempo_faktor(z.tempo)
            if schwarz or hell <= 0.0:
                continue
            if not _strobe.blitz_an(bildnummer, strobe_hz(w.strobe), self.fps):
                continue
            iid = katalog.id_aus_dmx(z.inhalt)
            if iid == katalog.SCHWARZ:
                z.erzeuger = None
                continue
            if z.erzeuger is None or getattr(z.erzeuger, "_vj_id", None) != iid:
                z.erzeuger = inhalte.erzeuger_fuer(iid)
                z.erzeuger._vj_id = iid
            r, c = divmod(k, p.spalten)
            x0, x1, y0, y1 = xs[c], xs[c + 1], ys[r], ys[r + 1]
            b, h = x1 - x0, y1 - y0
            if b <= 0 or h <= 0:
                continue
            ktx = inhalte.Kontext(beat=z.phase, zeit=zeit, saat=p.fid * 31 + k,
                                  spektrum=spektrum, pegel=float(pegel or 0.0))
            roh = z.erzeuger.bild(b, h, ktx)
            self.meldungen[k] = getattr(z.erzeuger, "meldung", "")
            ziel = out[y0:y1, x0:x1]
            faktor = int(round(hell * 256))
            # Einfaerbung x Dimmer x Master in EINEM Faktor (1/256, uint16).
            f = (np.array([w.r, w.g, w.b], np.uint32) * faktor // 255).astype(np.uint16)
            ziel[:] = (roh.astype(np.uint16) * f) >> 8
            alpha = self._text(z, p, b, h)
            if alpha is None:
                continue
            # Text nur im Band, in dem er steht: Einfaerbung, + Text, x Dimmer.
            zeilen = np.flatnonzero(alpha.any(axis=1))
            if not zeilen.size:
                continue
            ya, yb = int(zeilen[0]), int(zeilen[-1]) + 1
            farbe = (np.array([w.r, w.g, w.b], np.uint32) * 256 // 255).astype(np.uint16)
            teil = (roh[ya:yb].astype(np.uint16) * farbe) >> 8
            a = alpha[ya:yb].astype(np.uint16)[..., None]
            tf = np.array(p.textfarbe, np.uint16)
            teil = (teil * (255 - a) + tf * a) // 255
            ziel[ya:yb] = (teil * faktor) >> 8
        return out

    def _text(self, z: _Bereich, p: Plan, b: int, h: int):
        platz = text_platz(z.text)
        if not platz or self.text_masken is None or platz > len(p.texte):
            return None
        text = p.texte[platz - 1]
        if not text:
            return None
        maske = self.text_masken.holen(text, p.schrift)
        if maske is None:
            return None
        return text_alpha(maske, b, h, textart(z.textart), z.phase or 0.0)
