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

from . import drehung, ebenen, inhalte, katalog
from .bildschirm_profil import TEXT_PLAETZE, TEXTARTEN
from .kanaele import BereichWerte, Plan, bereiche, werte_aus_frame
from .takt import FANG_EPS, naechster_fang, tempo_faktor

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
               phase: float, uhr: float = 0.0) -> np.ndarray | None:
    """Maske im Bereich ``b x h`` platziert (uint8 Alpha) oder None (unsichtbar).

    VJ-20: Drehen-Arten (``drehung.VOREINSTELLUNGEN``) gehen ueber
    :func:`text_gedreht`; ``uhr`` (Sekunden x Tempo) braucht nur „frei“."""
    mh, mb = maske.shape[:2]
    if mh == 0 or mb == 0:
        return None
    d = drehung.VOREINSTELLUNGEN.get(art)
    if d is not None:
        return text_gedreht(maske, b, h, d, phase, uhr)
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


def text_gedreht(maske: np.ndarray, b: int, h: int, d: drehung.Drehung,
                 phase: float, uhr: float = 0.0) -> np.ndarray | None:
    """VJ-20: Text in der Mitte, gedreht nach ``d``. Die Groesse ist je
    (Achsen, Maske, Bereich) fest (``drehung.passung``): nie abgeschnitten,
    kein Pumpen. Beat-Modi rechnen mit ``phase`` (Takt x Tempo)."""
    mh, mb = maske.shape[:2]
    if mh == 0 or mb == 0 or b <= 0 or h <= 0:
        return None
    th = h * TEXT_HOEHE
    tb = mb * th / mh
    if tb > b * 0.92:
        tb = b * 0.92
        th = mh * tb / mb
    f = drehung.passung(d.achsen, tb, th, b, h)
    wx, wy, wz = drehung.winkel(d, phase, uhr)
    return drehung.abbilden(maske, b, h, tb * f, th * f, d.achsen, wx, wy, wz)


# ── Compositor ──────────────────────────────────────────────────────────────

def _ist_gate(bank, platz) -> bool:
    clip = bank.clip(platz) if (bank is not None and platz) else None
    return clip is not None and getattr(clip, "trigger", "") == "gate"


def _gate_wechsel(spur: "_Spur", wunsch: int, bank) -> bool:
    """VJ-7: Wechsel AUF einen Gate-Clip oder VON einem laufenden Gate-Clip
    zurueck geschieht sofort (Gate = solange gedrueckt, ohne Fang)."""
    if spur.aktiv is None or int(wunsch) == spur.ziel:
        return False
    return _ist_gate(bank, wunsch) or _ist_gate(bank, spur.aktiv)


class _Spur:
    """VJ-5: eine Clip-Spur eines Bereichs (Hauptclip oder Overlay).

    Der Kanal nennt den GEWUENSCHTEN Platz (``ziel``); gezeigt wird ``aktiv``.
    Ein Wechsel rastet auf den naechsten Fangpunkt (``takt.naechster_fang``)
    und startet den neuen Clip genau dort bei Beat 0. ``start``/``alt_start``
    sind Phasen (Takt x Tempo) des Clip-Starts. Danach blendet die Spur
    ``ueberblend_beats`` lang vom alten Platz (``alt``) her."""
    __slots__ = ("aktiv", "ziel", "fang_bei", "start", "alt", "alt_start", "blende_ab")

    def __init__(self):
        self.aktiv: int | None = None
        self.ziel = 0
        self.fang_bei: float | None = None
        self.start = 0.0
        self.alt = 0
        self.alt_start = 0.0
        self.blende_ab: float | None = None

    def melden(self, wunsch: int, beat: float, phase: float, tf: float,
               raster_beats: float, sofort: bool = False,
               legato: bool = False) -> None:
        """``sofort`` (VJ-7, „⚡ Jetzt“): ein vorgemerkter oder neuer Wechsel
        geschieht in diesem Bild, ohne auf den Fangpunkt zu warten.
        ``legato`` (VJ-7): der neue Clip uebernimmt die Abspielposition des
        alten (gleicher Start) statt bei Beat 0 zu beginnen."""
        w = int(wunsch)
        if self.aktiv is None:                 # erstes Bild: sofort, ohne Fang
            self.aktiv = self.ziel = w
            self.start = phase
            return
        if w != self.ziel:
            self.ziel = w
            self.fang_bei = (None if w == self.aktiv
                             else naechster_fang(beat, 0.0 if sofort else raster_beats))
        elif sofort and self.fang_bei is not None:
            self.fang_bei = beat
        if self.fang_bei is not None and beat >= self.fang_bei - FANG_EPS:
            self.alt, self.alt_start = self.aktiv, self.start
            self.aktiv = self.ziel
            # Legato nur von einem laufenden Clip aus: aus dem Leeren (Platz 0)
            # gibt es keine Abspielposition zu uebernehmen — dann wie ohne.
            if not (legato and self.alt):
                # Der Clip beginnt AUF dem Fangpunkt, nicht beim (spaeteren) Bild.
                self.start = phase - max(0.0, beat - self.fang_bei) * tf
            self.blende_ab = self.fang_bei
            self.fang_bei = None

    def blende(self, beat: float, dauer: float) -> float | None:
        """Fortschritt 0..1 der laufenden Ueberblendung oder None."""
        if self.blende_ab is None or dauer <= 0.0 or self.alt == self.aktiv:
            self.blende_ab = None
            return None
        t = (beat - self.blende_ab) / dauer
        if t >= 1.0:
            self.blende_ab = None
            return None
        return max(0.0, t)

    def umziehen(self, umzug) -> bool:
        """Nachbesserung VJ-5: Platz verschoben (``clipbank.verschieben``) —
        gezeigte, vorgemerkte und auslaufende Nummer uebernehmen die neue
        Nummer sofort, ohne Fang und ohne Neustart. Gibt True zurueck, wenn
        sich etwas aenderte."""
        geaendert = False
        for name in ("aktiv", "ziel", "alt"):
            v = getattr(self, name)
            neu = umzug.get(v) if v else None
            if neu is not None and neu != v:
                setattr(self, name, int(neu))
                geaendert = True
        if self.fang_bei is not None and self.ziel == self.aktiv:
            self.fang_bei = None
        return geaendert

    def wartet(self, beat: float) -> tuple[int, float] | None:
        """``(Platz, Beats bis zum Wechsel)`` eines vorgemerkten Wechsels
        (Countdown-Ring der Kachel, VJ-7) oder None."""
        if self.fang_bei is None:
            return None
        return self.ziel, max(0.0, self.fang_bei - beat)


class _Bereich:
    __slots__ = ("inhalt", "tempo", "text", "textart", "erzeuger", "phase",
                 "clip", "overlay", "haupt", "ueber", "cache", "uhr")

    def __init__(self):
        self.inhalt = katalog.SCHWARZ
        self.tempo = 128
        self.text = 0
        self.textart = 0
        self.erzeuger = None
        self.phase: float | None = None
        self.clip = 0
        self.overlay = 0
        self.haupt = _Spur()
        self.ueber = _Spur()
        self.cache = ebenen.ErzeugerCache()
        #: VJ-20: Bereichs-Uhr (Sekunden x Tempo) fuer „frei“ drehende Schrift.
        self.uhr = 0.0


def raster_kanten(laenge: int, n: int) -> list[int]:
    return [laenge * i // n for i in range(n + 1)]


class Compositor:
    """Ein Bildschirm: haelt je Bereich Inhalt, Erzeuger und Phase.

    VJ-5: dazu je Bereich zwei Clip-Spuren (``vj_clip``, ``vj_overlay``).
    Ein Clip-Platz > 0 ersetzt den ``vj_inhalt`` des Bereichs; die Overlay-
    Ebenen mischen sich darueber. Die Clips kommen aus dem
    :class:`~.clipbank.BankStand`, den der Renderer je Bild uebergibt."""

    def __init__(self, plan: Plan, text_masken: TextMasken | None = None,
                 fps: float = 30.0):
        self.plan = plan
        self.text_masken = text_masken
        self.fps = float(fps)
        self._bereiche = [_Bereich() for _ in range(plan.anzahl)]
        self._beat: float | None = None
        self._zeit: float | None = None
        self.meldungen: dict[int, str] = {}
        #: VJ-7 „⚡ Jetzt“: bis zu dieser Zeit (``zeit`` des Bildes) schalten
        #: Clip-Wechsel ohne Fang. Eine Zuweisung aus dem GUI-Thread
        #: (``Renderer.jetzt``), der Render-Thread liest nur.
        self.jetzt_bis = float("-inf")

    def schliessen(self) -> None:
        """VJ-6: Erzeuger mit eigenen Threads (Video-Leser) beenden."""
        for z in self._bereiche:
            z.cache.schliessen()
            f = getattr(z.erzeuger, "schliessen", None)
            if f is not None:
                try:
                    f()
                except Exception:
                    pass

    def passt(self, plan: Plan) -> bool:
        """Kann dieser Compositor ``plan`` uebernehmen (gleiches Raster)?"""
        return (plan.fid, plan.zeilen, plan.spalten) == \
            (self.plan.fid, self.plan.zeilen, self.plan.spalten)

    def zustand(self, k: int) -> tuple[int, float | None]:
        """(gemerkte Inhalts-ID, Phase) des Bereichs k — fuer Tests/Vorschau."""
        z = self._bereiche[k]
        return katalog.id_aus_dmx(z.inhalt), z.phase

    def clip_zustand(self, k: int) -> dict:
        """VJ-5: Clip-Spuren des Bereichs k — aktiver Platz, vorgemerkter
        Wechsel (Platz, Fangpunkt in Beats), Clip-Start (Phase)."""
        z = self._bereiche[k]
        # VJ-7: aus dem GUI-Thread ohne Sperre gelesen — jedes Feld GENAU
        # einmal lesen; ein zweites Lesen von ``fang_bei`` kann schon None
        # sein (Render-Thread hat gewechselt) -> (Platz, None) im Ring.
        h_fang, h_ziel = z.haupt.fang_bei, z.haupt.ziel
        u_fang, u_ziel = z.ueber.fang_bei, z.ueber.ziel
        return {"clip": z.haupt.aktiv or 0, "overlay": z.ueber.aktiv or 0,
                "clip_wartet": (h_ziel, h_fang) if h_fang is not None else None,
                "overlay_wartet": (u_ziel, u_fang) if u_fang is not None else None,
                "clip_start": z.haupt.start}

    def uhr_anhalten(self) -> None:
        """VJ-20: das naechste Bild zaehlt keine Uhr-Zeit (Freeze haelt das
        Bild, ohne den Compositor zu rufen; „frei“ soll danach nicht springen).
        Nur aus dem Render-Thread rufen."""
        self._zeit = None

    def _merken(self, z: _Bereich, w: BereichWerte, dunkel: bool) -> None:
        for name, wert in (("inhalt", w.inhalt), ("tempo", w.tempo),
                           ("text", w.text), ("textart", w.textart),
                           ("clip", w.clip), ("overlay", w.overlay)):
            if dunkel and wert == 0:
                continue                      # Blackout/Dimmer 0: Inhalt halten
            setattr(z, name, wert)

    def bild_aus_frame(self, frame, beat: float, *, zeit: float = 0.0,
                       bildnummer: int = 0, schwarz: bool = False,
                       gm: float = 1.0, spektrum=None,
                       pegel: float = 0.0, bank=None,
                       weiss: bool = False) -> np.ndarray:
        werte = werte_aus_frame(frame, self.plan.layout, self.plan.lo)
        return self.bild(bereiche(werte, self.plan.anzahl), beat, zeit=zeit,
                         bildnummer=bildnummer, schwarz=schwarz, gm=gm,
                         spektrum=spektrum, pegel=pegel, bank=bank, weiss=weiss)

    def bild(self, werte: list[BereichWerte], beat: float, *, zeit: float = 0.0,
             bildnummer: int = 0, schwarz: bool = False,
             gm: float = 1.0, spektrum=None, pegel: float = 0.0,
             bank=None, weiss: bool = False) -> np.ndarray:
        """``weiss`` (VJ-5): „Alles Weiss“ ist fuer diesen Bildschirm aktiv —
        Clips treten sofort zurueck (kein Fang), ihre Spuren bleiben aber
        stehen und laufen nach dem Loslassen unveraendert weiter."""
        p = self.plan
        out = np.zeros((p.hoehe, p.breite, 3), np.uint8)
        d_beat = 0.0 if self._beat is None else max(0.0, beat - self._beat)
        self._beat = beat
        # VJ-20: Uhr-Schritt (fuer „frei“), Spruenge > 1 s nicht nachholen.
        zt = float(zeit)
        d_zeit = 0.0 if self._zeit is None else min(1.0, max(0.0, zt - self._zeit))
        self._zeit = zt
        xs = raster_kanten(p.breite, p.spalten)
        ys = raster_kanten(p.hoehe, p.zeilen)
        gm = max(0.0, min(1.0, float(gm)))
        sofort = float(zeit) <= self.jetzt_bis
        for k, (z, w) in enumerate(zip(self._bereiche, werte)):
            hell = (w.dimmer / 255.0) * (w.master / 255.0) * gm
            self._merken(z, w, dunkel=hell <= 0.0)
            tf = tempo_faktor(z.tempo)
            z.phase = beat if z.phase is None else z.phase + d_beat * tf
            z.uhr += d_zeit * tf
            umzug = getattr(bank, "umzug", None)
            if umzug:
                for spur, art in ((z.haupt, "c"), (z.ueber, "o")):
                    if spur.umziehen(umzug):
                        z.cache.umbenennen(art, umzug)
            if not weiss:
                # Der Fang laeuft auch im Dunkeln weiter (Vorwahl bei Dimmer 0).
                # VJ-7: Gate-Clips schalten selbst ohne Fang (hin und zurueck)
                # — kein ⚡ Jetzt fuer den ganzen Bildschirm, das zoege andere
                # wartende Starts mit vor. Legato je Bildschirm (Plan).
                legato = bool(getattr(p, "legato", False))
                for spur, wunsch in ((z.haupt, z.clip), (z.ueber, z.overlay)):
                    spur.melden(wunsch, beat, z.phase, tf, p.fang_beats,
                                sofort or _gate_wechsel(spur, wunsch, bank), legato)
                self._vorladen(z, k, bank)
            if schwarz or hell <= 0.0:
                continue
            if not _strobe.blitz_an(bildnummer, strobe_hz(w.strobe), self.fps):
                continue
            r, c = divmod(k, p.spalten)
            x0, x1, y0, y1 = xs[c], xs[c + 1], ys[r], ys[r + 1]
            b, h = x1 - x0, y1 - y0
            if b <= 0 or h <= 0:
                continue
            ktx = inhalte.Kontext(beat=z.phase, zeit=zeit, saat=p.fid * 31 + k,
                                  spektrum=spektrum, pegel=float(pegel or 0.0))
            roh = self._flaeche(z, k, b, h, beat, ktx, bank, weiss)
            if roh is None:
                continue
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
            tf_ = np.array(p.textfarbe, np.uint16)
            teil = (teil * (255 - a) + tf_ * a) // 255
            ziel[ya:yb] = (teil * faktor) >> 8
        return out

    # ── Flaeche eines Bereichs (volle Helligkeit, vor Farbe/Dimmer) ──────────

    def _inhalt(self, z: _Bereich, b: int, h: int, ktx) -> np.ndarray | None:
        """Der ``vj_inhalt`` des Bereichs (VJ-1). None = schwarz."""
        iid = katalog.id_aus_dmx(z.inhalt)
        if iid == katalog.SCHWARZ:
            z.erzeuger = None
            return None
        if z.erzeuger is None or getattr(z.erzeuger, "_vj_id", None) != iid:
            z.erzeuger = inhalte.erzeuger_fuer(iid)
            z.erzeuger._vj_id = iid
        return z.erzeuger.bild(b, h, ktx)

    def _clip(self, z: _Bereich, k: int, spur: str, platz: int, start: float,
              b: int, h: int, ktx, bank, basis=None) -> np.ndarray | None:
        clip = bank.clip(platz) if bank is not None else None
        if clip is None:
            self.meldungen[k] = f"Clip-Platz {platz} ist leer"
            return basis
        return ebenen.clip_bild(clip, b, h, (z.phase or 0.0) - start,
                                cache=z.cache, schluessel=(spur, platz),
                                zeit=ktx.zeit, saat=ktx.saat,
                                spektrum=ktx.spektrum, pegel=ktx.pegel, basis=basis)

    def _haupt(self, z: _Bereich, k: int, platz: int, start: float, b: int,
               h: int, ktx, bank) -> np.ndarray:
        if platz > 0:
            bild = self._clip(z, k, "c", platz, start, b, h, ktx, bank)
        else:
            bild = self._inhalt(z, b, h, ktx)
        return bild if bild is not None else np.zeros((h, b, 3), np.uint8)

    def _flaeche(self, z: _Bereich, k: int, b: int, h: int, beat: float,
                 ktx, bank, weiss: bool) -> np.ndarray | None:
        self.meldungen[k] = ""
        if weiss or (not (z.haupt.aktiv or 0) and not (z.ueber.aktiv or 0)
                     and z.haupt.blende_ab is None and z.ueber.blende_ab is None):
            roh = self._inhalt(z, b, h, ktx)                 # VJ-1-Weg
            if not weiss and len(z.cache):
                z.cache.aufraeumen()                         # kein Clip mehr
            if roh is not None:
                self.meldungen[k] = getattr(z.erzeuger, "meldung", "")
            return roh
        p = self.plan
        hs = z.haupt
        roh = self._haupt(z, k, hs.aktiv or 0, hs.start, b, h, ktx, bank)
        t = hs.blende(beat, p.ueberblend_beats)
        if t is not None:
            alt = self._haupt(z, k, hs.alt or 0, hs.alt_start, b, h, ktx, bank)
            roh = ebenen.ueberblenden(alt, roh, t)
        us = z.ueber
        t = us.blende(beat, p.ueberblend_beats)
        neu = (self._clip(z, k, "o", us.aktiv, us.start, b, h, ktx, bank, basis=roh)
               if (us.aktiv or 0) > 0 else roh)
        if t is not None:
            alt = (self._clip(z, k, "o", us.alt, us.alt_start, b, h, ktx, bank, basis=roh)
                   if us.alt > 0 else roh)
            neu = ebenen.ueberblenden(alt, neu, t)
        self.meldungen[k] = self.meldungen[k] or z.cache.meldung()
        z.cache.aufraeumen()
        if z.erzeuger is not None and not (hs.aktiv or 0):
            self.meldungen[k] = self.meldungen[k] or getattr(z.erzeuger, "meldung", "")
        return neu

    def _vorladen(self, z: _Bereich, k: int, bank) -> None:
        """VJ-6: wartet ein Clip auf den Fang, seine Videos schon jetzt
        dekodieren — beim Wechsel ist das Startbild da (kein schwarzes Bild)."""
        if bank is None:
            return
        p = self.plan
        r, c = divmod(k, p.spalten)
        xs = raster_kanten(p.breite, p.spalten)
        ys = raster_kanten(p.hoehe, p.zeilen)
        b, h = xs[c + 1] - xs[c], ys[r + 1] - ys[r]
        if b <= 0 or h <= 0:
            return
        for spur, art in ((z.haupt, "c"), (z.ueber, "o")):
            ziel = spur.ziel or 0
            if spur.fang_bei is None or ziel <= 0 or ziel == (spur.aktiv or 0):
                continue
            clip = bank.clip(ziel)
            if clip is not None:
                try:
                    ebenen.clip_vorladen(clip, b, h, cache=z.cache, schluessel=(art, ziel))
                except Exception:
                    pass             # Vorladen ist Komfort, nie ein Absturz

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
        return text_alpha(maske, b, h, textart(z.textart), z.phase or 0.0, z.uhr)
