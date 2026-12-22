"""VJ-6: Video auf Bildschirmen — Zeitmodi und Bildschirm-Leser.

**Zeitmodi** (Block-Parameter ``zeitmodus``, gerechnet ueber den Beat im
Block — damit laeuft es im eigenen Ausgabeprozess (VJ-12) gleich):

* ``echtzeit``  — Video laeuft in seiner eigenen Zeit (x ``medien_tempo``)
  ab dem Start des Blocks; Schleife.
* ``strecken``  — die Videolaenge liegt genau auf ``zeit_beats`` Beats
  (Standard 16): das Ende trifft auf die Eins, bei jedem Tempo.
* ``neustart``  — Echtzeit, springt aber alle ``zeit_beats`` Beats (Standard
  4 = je Takt) auf den Anfang.
* ``halten``    — Standbild an ``halten_bei`` (0..1 der Laenge).

Fehlt ``zeitmodus`` (Clips vor VJ-6), bleibt der alte Weg (FM-81-Leser,
Echtzeit ueber ``ktx.zeit``) bitgleich.

**Bildschirm-Leser** (:class:`BildschirmLeser`): EIN Thread je Video-Ebene,
dekodiert direkt in die Groesse des Bereichs (fuellend), haelt einen Puffer
von :data:`PUFFER_BILDER` Bildern vor dem Abspielpunkt plus die ersten
:data:`KOPF_BILDER` (Schleife/Neustart ohne Luecke). Der Render-Takt ruft nur
:meth:`BildschirmLeser.bild` — die Sperre wird nie blockierend genommen; ist
ein Bild nicht da, kommt das zuletzt gezeigte (nie ein schwarzes Zwischenbild).
:meth:`vorladen` dekodiert die Startbilder, bevor der Clip auf dem Fang
sichtbar wird.

**A/B-Slot:** :class:`VideoErzeuger` haelt bei einem Medienwechsel den alten
Leser (A), bis der neue (B) sein erstes Bild hat.

**4K-Grenze:** je Ausgabe (= Render-Thread) hoechstens EIN Leser auf einer
4K-Quelle; weitere laufen auf dem 720p-Proxy und melden „backen“ (VJ-15).
"""
from __future__ import annotations

import math
import threading
import time
import weakref

import numpy as np

from src.core.video_format import format_meldung

from . import medien

ZEITMODI = ("echtzeit", "strecken", "neustart", "halten")
ZEITMODUS_NAMEN = {"echtzeit": "Echtzeit", "strecken": "Strecken (Länge auf N Beats)",
                   "neustart": "Neustart je N Beats", "halten": "Halten (Standbild)"}
STANDARD_BEATS = {"strecken": 16.0, "neustart": 4.0}
PUFFER_BILDER = 12
KOPF_BILDER = 6
#: Nachbesserung VJ-6: Speicher je Leser begrenzt. Bei 4K-Bereichen (25 MB je
#: Bild) wuerden 12 + 6 + 3 Bilder ~520 MB je Leser belegen — mit A/B-Slot und
#: Vorladen ein Vielfaches. Puffer und Kopf schrumpfen dann auf dieses Budget.
PUFFER_BYTES = 160 * 1024 * 1024
LEERLAUF_S = 10.0
#: So oft prueft ein Erzeuger seine Quelle neu (4K-Platz frei? Datei da?).
QUELLE_PRUEFEN_S = 1.0
#: So oft darf ein Leser an einer kaputten Datei scheitern, bevor er aufgibt.
FEHLER_HOECHSTENS = 3
FEHLT = "Video fehlt: {name} — Datei nicht im Medien-Ordner (Ebene bleibt schwarz)."
VIER_K_HINWEIS = ("Nur ein 4K-Video je Ausgabe live — dieses läuft als 720p-Proxy; "
                  "für volle Auflösung backen (VJ-15).")


def _zahl(wert, standard: float) -> float:
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return standard
    w = float(wert)
    return w if math.isfinite(w) else standard


def medienzeit(modus: str, beat: float, dauer: float, *, zeit_beats=None,
               echt_s: float = 0.0, tempo: float = 1.0, halten_bei: float = 0.0,
               s_je_beat: float = 0.5) -> float:
    """Sekunde im Video fuer Beat ``beat`` im Block.

    ``echt_s``: vergangene Sekunden seit Blockstart (Echtzeit),
    ``s_je_beat``: Sekunden je Beat (fuer Neustart; aus dem Takt geschaetzt).
    Ergebnis liegt in ``[0, dauer)``."""
    if dauer <= 0:
        return 0.0
    beat = max(0.0, _zahl(beat, 0.0))
    tempo = max(0.0, _zahl(tempo, 1.0))
    if modus == "halten":
        t = max(0.0, min(1.0, _zahl(halten_bei, 0.0))) * dauer
        # Nachbesserung VJ-6: 100 % = letztes Bild (nicht per Modulo das erste).
        return min(t, dauer * (1.0 - 1e-9))
    elif modus == "strecken":
        n = max(0.25, _zahl(zeit_beats, STANDARD_BEATS["strecken"]))
        t = (beat % n) / n * dauer
    elif modus == "neustart":
        n = max(0.25, _zahl(zeit_beats, STANDARD_BEATS["neustart"]))
        t = (beat % n) * max(0.0, s_je_beat) * tempo
        return min(t, dauer * (1.0 - 1e-9))     # danach steht es bis zum Neustart
    else:                                        # echtzeit
        t = max(0.0, echt_s) * tempo
    return t % dauer


# ── 4K-Grenze je Ausgabe (Render-Thread) ────────────────────────────────────
_vier_k_lock = threading.Lock()
#: Ausgabe -> schwache Referenz auf den Besitzer (Nachbesserung VJ-6: ein
#: verworfener, nie geschlossener Erzeuger blockiert den Platz nicht ewig).
_vier_k: dict[int, "weakref.ref"] = {}


def _vier_k_belegen(besitzer, ausgabe: int) -> bool:
    with _vier_k_lock:
        ref = _vier_k.get(ausgabe)
        alt = ref() if ref is not None else None
        if alt is None or alt is besitzer or getattr(alt, "beendet", False):
            _vier_k[ausgabe] = weakref.ref(besitzer)
            return True
        return False


def _vier_k_freigeben(besitzer) -> None:
    with _vier_k_lock:
        for k in [k for k, v in _vier_k.items() if v() is besitzer or v() is None]:
            del _vier_k[k]


_alle_lock = threading.Lock()
_alle: "weakref.WeakSet[BildschirmLeser]" = weakref.WeakSet()   # nie festhalten


def alle_stoppen(warten: float = 1.0) -> None:
    """Alle Leser beenden (Show-Wechsel, Programmende, Tests)."""
    with _alle_lock:
        leser = list(_alle)
    for l_ in leser:
        l_.stoppen(warten)


def laufende() -> int:
    with _alle_lock:
        return sum(1 for l_ in _alle if l_.laeuft())


class BildschirmLeser:
    """Dekodiert EIN Video in ``breite x hoehe`` (fuellend) im eigenen Thread."""

    def __init__(self, pfad: str, breite: int, hoehe: int, fps: float,
                 bilder: int = 0, name: str = ""):
        self.pfad = pfad
        self.name = name or pfad
        self.breite, self.hoehe = max(1, int(breite)), max(1, int(hoehe))
        self.fps = fps if fps > 0 else 25.0
        self.bilder = int(bilder) if bilder > 0 else 0   # 0 = unbekannt
        # Nachbesserung VJ-6: Puffer in Bildern nach Speicherbudget.
        je_bild = self.breite * self.hoehe * 3
        platz = max(4, PUFFER_BYTES // max(1, je_bild))
        self.puffer_n = max(2, min(PUFFER_BILDER, platz * 2 // 3))
        self.kopf_n = max(1, min(KOPF_BILDER, platz - self.puffer_n - 3))
        self.meldung = ""
        self.beendet = False
        self.dekodiert = 0
        self.dekodier_s = 0.0
        self.spruenge = 0
        self._fehler = 0
        self._lock = threading.Lock()
        self._wecker = threading.Event()
        self._puffer: dict[int, np.ndarray] = {}
        self._wunsch = 0
        self._abruf = time.monotonic()
        self._zuletzt: np.ndarray | None = None
        self._thread: threading.Thread | None = None
        with _alle_lock:
            _alle.add(self)
        self._starten()

    # ── Render-Takt ─────────────────────────────────────────────────────────
    def index(self, t: float) -> int:
        i = int(max(0.0, t) * self.fps + 1e-6)
        return min(i, self.bilder - 1) if self.bilder else i

    def hat(self, t: float) -> bool:
        i = self.index(t)
        with self._lock:
            return i in self._puffer

    def vorladen(self, t: float = 0.0) -> None:
        self._wunsch_setzen(self.index(t))

    def bild(self, t: float) -> np.ndarray | None:
        """Bild zur Videozeit ``t`` oder das zuletzt gezeigte — blockiert nie."""
        i = self.index(t)
        self._wunsch_setzen(i)
        if not self._lock.acquire(blocking=False):
            return self._zuletzt
        try:
            b = self._puffer.get(i)
            if b is None and self._puffer:
                # Nicht exakt da: das naechste fruehere (Sprung laeuft noch).
                frueher = [k for k in self._puffer if k <= i]
                if frueher and i - max(frueher) <= 2:
                    b = self._puffer[max(frueher)]
        finally:
            self._lock.release()
        if b is not None:
            self._zuletzt = b
        return self._zuletzt

    def _wunsch_setzen(self, i: int) -> None:
        self._abruf = time.monotonic()
        if i != self._wunsch:
            self._wunsch = i
            self._wecker.set()
        if not self.laeuft() and not self.beendet and not self.meldung:
            self._starten()

    # ── Lebenszyklus ────────────────────────────────────────────────────────
    def _starten(self) -> None:
        self._abruf = time.monotonic()
        self._thread = threading.Thread(target=self._lauf_sicher, name="vj-video",
                                        daemon=True)
        self._thread.start()

    def laeuft(self) -> bool:
        th = self._thread
        return th is not None and th.is_alive()

    def stoppen(self, warten: float = 1.0) -> None:
        self.beendet = True
        self._wecker.set()
        th = self._thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(warten)
        with self._lock:
            self._puffer = {}
        with _alle_lock:
            _alle.discard(self)
        _vier_k_freigeben(self)

    # ── Thread ──────────────────────────────────────────────────────────────
    def _lauf_sicher(self) -> None:
        try:
            self._lauf()
        except Exception as exc:  # Schutz: ein Dekoderfehler reisst nie die App
            # Nachbesserung VJ-6: eine kaputte Stelle mitten in der Datei
            # startete den Thread sonst bei jedem Abruf neu (Oeffnen, Springen,
            # Absturz …). Nach FEHLER_HOECHSTENS Laeufen bleibt er aus.
            self._fehler += 1
            if self._zuletzt is None or self._fehler >= FEHLER_HOECHSTENS:
                self.meldung = f"Video nicht lesbar: {self.name} ({str(exc)[:100]})"

    def _lauf(self) -> None:
        av = medien.av_laden()
        if av is None:
            self.meldung = medien.OHNE_AV
            return
        with av.open(self.pfad) as c:
            if not c.streams.video:
                self.meldung = f"Video nicht lesbar: {self.name} (keine Bildspur)"
                return
            vs = c.streams.video[0]
            self.meldung = format_meldung(self.name, vs) or self.meldung
            if vs.codec_context is None:
                return
            try:
                vs.thread_type = "AUTO"
            except Exception:
                pass
            tb = vs.time_base
            null = float(vs.start_time * tb) if (vs.start_time is not None and tb) else 0.0
            quelle = None
            pos = None                   # Index des zuletzt dekodierten Bildes
            frisch = True                # Datei steht am Anfang
            while not self.beendet:
                if time.monotonic() - self._abruf > LEERLAUF_S:
                    # Niemand schaut: Datei zu, nur der Kopf bleibt (naechster
                    # Abruf startet neu, ohne schwarzes Bild am Anfang).
                    with self._lock:
                        self._puffer = {k: v for k, v in self._puffer.items()
                                        if k < self.kopf_n}
                    return
                w = self._wunsch
                fehlt = self._erster_fehlender(w)
                if fehlt is None:
                    self._wecker.wait(0.05)
                    self._wecker.clear()
                    continue
                if quelle is None or (pos is not None
                                      and not (pos < fehlt <= pos + self.puffer_n)):
                    ziel_s = fehlt / self.fps
                    if fehlt > 0 or not frisch:
                        c.seek(max(0, int((ziel_s + null - 0.5 / self.fps) / tb)),
                               stream=vs, backward=True, any_frame=False)
                        self.spruenge += 1
                    frisch = False
                    quelle = c.decode(vs)
                    pos = None
                t0 = time.perf_counter()
                try:
                    frame = next(quelle)
                except StopIteration:
                    frame = None
                if frame is None:
                    if pos is not None and (not self.bilder or pos + 1 < self.bilder):
                        self.bilder = pos + 1           # Datei kuerzer als gedacht
                    quelle = None
                    if pos is None:
                        self._wecker.wait(0.05)
                        self._wecker.clear()
                    continue
                ft = frame.time
                if ft is not None:
                    i = int(round((ft - null) * self.fps))
                else:
                    i = pos + 1 if pos is not None else fehlt
                pos = i
                if i < fehlt:
                    continue                            # vor dem Ziel (Keyframe davor)
                bild = frame.reformat(width=self.breite, height=self.hoehe,
                                      format="rgb24", interpolation="AREA").to_ndarray() \
                    if (frame.width, frame.height) == (self.breite, self.hoehe) \
                    else _fuellend(frame, self.breite, self.hoehe)
                self.dekodier_s += time.perf_counter() - t0
                self.dekodiert += 1
                with self._lock:
                    self._puffer[i] = bild
                    self._ausduennen_gesperrt()

    def _erster_fehlender(self, w: int):
        """Erster Index im Fenster ``w .. w+PUFFER`` (und Kopf), der fehlt."""
        n = self.bilder
        with self._lock:
            for k in range(w, w + self.puffer_n):
                kk = k % n if n else k
                if kk not in self._puffer:
                    return kk
            for k in range(min(self.kopf_n, n or self.kopf_n)):
                if k not in self._puffer:
                    return k
        return None

    def _ausduennen_gesperrt(self) -> None:
        w, n = self._wunsch, self.bilder
        behalten = {k for k in range(min(self.kopf_n, n or self.kopf_n))}
        for k in range(w - 2, w + self.puffer_n + 1):
            behalten.add(k % n if n else k)
        for k in [k for k in self._puffer if k not in behalten]:
            del self._puffer[k]


def _fuellend(frame, b: int, h: int) -> np.ndarray:
    w0, h0 = frame.width, frame.height
    s = max(b / max(1, w0), h / max(1, h0))
    sw, sh = max(b, int(round(w0 * s))), max(h, int(round(h0 * s)))
    a = frame.reformat(width=sw, height=sh, format="rgb24",
                       interpolation="AREA").to_ndarray()
    x, y = (sw - b) // 2, (sh - h) // 2
    return np.ascontiguousarray(a[y:y + h, x:x + b])


class VideoErzeuger:
    """Inhalt fuer importierte Videos (``medien = "vj:<hash>"``) mit Zeitmodus.

    Wird von :class:`~.inhalte.MedienErzeuger` benutzt; haelt A/B-Slot und
    die Echtzeit-Uhr des Blocks."""

    def __init__(self):
        self.meldung = ""
        self.hinweis = ""
        self.beendet = False
        self._quelle_cache = None   # ((h, b, hh), zeitpunkt, (pfad, info, hinweis))
        self._a: BildschirmLeser | None = None     # sichtbar
        self._b: BildschirmLeser | None = None     # wird vorbereitet
        self._a_key = None
        self._b_key = None
        self._anker = None          # (zeit, beat) beim Blockstart
        self._letzt = None          # (zeit, beat) des vorigen Bildes
        self._s_je_beat = 0.5

    # Quelle waehlen: Original oder Proxy (4K-Grenze, kleine Ausgabe).
    def _quelle(self, h: str, b: int, hh: int):
        info = medien.info_laden(h)
        if info is None:
            return None, None, ""
        orig, proxy = medien.original_pfad(h), medien.proxy_pfad(h)
        hinweis = ""
        pfad = orig
        if proxy and (hh <= medien.PROXY_HOEHE or orig is None):
            pfad = proxy
        elif info.ist_4k and not _vier_k_belegen(self, threading.get_ident()):
            pfad, hinweis = proxy, VIER_K_HINWEIS
        if not (info.ist_4k and pfad is not None and pfad == orig):
            # Nachbesserung VJ-6: kein 4K-Original (mehr) -> Platz frei geben.
            _vier_k_freigeben(self)
        if pfad is None:
            return None, info, ""
        return pfad, info, hinweis

    def _leser(self, h: str, b: int, hh: int):
        if self.beendet:
            return None              # geschlossen (Abbau lief parallel zum Render)
        # Nachbesserung VJ-6: die Quelle gehoert zum Schluessel — wird der
        # 4K-Platz frei (Fang von einem 4K-Clip auf den naechsten), wechselt
        # der Proxy ueber den A/B-Slot ohne Luecke aufs Original.
        jetzt = time.monotonic()
        qc = self._quelle_cache
        if qc is None or qc[0] != (h, b, hh) or jetzt - qc[1] > QUELLE_PRUEFEN_S:
            qc = self._quelle_cache = ((h, b, hh), jetzt, self._quelle(h, b, hh))
        pfad, info, hinweis = qc[2]
        key = (h, b, hh, pfad)
        if self._a is not None and self._a_key == key:
            return self._a
        if self._b is not None and self._b_key == key:
            return self._b
        if pfad is None:
            name = info.name if info else h[:12]
            self.meldung = FEHLT.format(name=name)
            return None
        self.hinweis = hinweis
        ist_proxy = pfad.endswith(medien.PROXY_DATEI)
        if self._b is not None:
            self._b.stoppen(0.5)
        self._b = BildschirmLeser(pfad, b, hh, info.fps,
                                  info.bilder if ist_proxy else 0, info.name)
        self._b_key = key
        return self._b

    def _tauschen(self) -> None:
        if self._a is not None:
            self._a.stoppen(0.5)
        self._a, self._a_key, self._b, self._b_key = self._b, self._b_key, None, None

    def _zeit(self, p: dict, beat: float, zeit: float, dauer: float) -> float:
        if self._letzt is not None:
            dz, db = zeit - self._letzt[0], beat - self._letzt[1]
            if 0 < db < 4 and 0 < dz < 4:
                self._s_je_beat = 0.8 * self._s_je_beat + 0.2 * (dz / db)
        if self._anker is None or (self._letzt is not None and beat < self._letzt[1] - 1e-9):
            self._anker = (zeit, beat)              # Blockstart / Neustart
        self._letzt = (zeit, beat)
        modus = p.get("zeitmodus")
        modus = modus if modus in ZEITMODI else "echtzeit"
        return medienzeit(modus, beat, dauer, zeit_beats=p.get("zeit_beats"),
                          echt_s=zeit - self._anker[0], tempo=p.get("medien_tempo", 1.0),
                          halten_bei=p.get("halten_bei", 0.0), s_je_beat=self._s_je_beat)

    def vorladen(self, h: str, b: int, hh: int, p: dict) -> bool:
        """Startbild (Beat 0) vor dem Fang dekodieren; True = liegt bereit."""
        if not medien.av_da():
            return False
        leser = self._leser(h, b, hh)
        info = medien.info_laden(h)
        if leser is None or info is None:
            return False
        t = medienzeit(p.get("zeitmodus") if p.get("zeitmodus") in ZEITMODI else "echtzeit",
                       0.0, info.dauer, zeit_beats=p.get("zeit_beats"),
                       halten_bei=p.get("halten_bei", 0.0))
        leser.vorladen(t)
        return leser.hat(t)

    def bild(self, h: str, b: int, hh: int, beat: float, zeit: float, p: dict):
        self.meldung = ""
        if not medien.av_da():
            self.meldung = medien.OHNE_AV
            return None
        info = medien.info_laden(h)
        leser = self._leser(h, b, hh)
        if leser is None or info is None:
            if info is None:
                self.meldung = FEHLT.format(name=h[:12])
            self._tauschen_leer()
            return None
        t = self._zeit(p, beat, zeit, info.dauer)
        if leser is self._b:
            bild = leser.bild(t)
            if bild is not None or self._a is None:
                if bild is not None:
                    self._tauschen()
                return bild
            return self._a.bild(t)                     # A zeigt weiter, bis B da ist
        bild = leser.bild(t)
        if leser.meldung:
            self.meldung = leser.meldung
        return bild

    def _tauschen_leer(self) -> None:
        for l_ in (self._a, self._b):
            if l_ is not None:
                l_.stoppen(0.2)
        self._a = self._b = None
        self._a_key = self._b_key = None

    def schliessen(self) -> None:
        self.beendet = True
        self._tauschen_leer()
        _vier_k_freigeben(self)
