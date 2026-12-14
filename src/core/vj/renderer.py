"""VJ-1d: Render-Thread eines Bildschirms.

Ein :class:`Renderer` je Bildschirm rechnet mit ~30 fps (Schlaf bis zur
Deadline) ein Bild und legt es in einen **Ein-Platz-Puffer**: immer nur das
neueste :class:`Bild` mit Bildnummer, Show-Generation und Zeitstempel. Wer
anzeigt (Fenster, 3D-Vorschau), holt sich das neueste und vergleicht die
Bildnummer — es gibt keine Warteschlange, die volllaufen kann.

* Die Eingaben (Frame-Bytes, Schwarz, Grand-Master) liefert eine
  ``quelle(plan) -> (frame, schwarz, gm)``; der Thread fasst weder AppState
  noch Qt an. Der :class:`~.kanaele.Plan` wird im GUI-Thread gebaut. VJ-5:
  die Clip-Bank kommt als unveraenderlicher ``BankStand`` ueber ``bank()``,
  „Alles Weiss“ ueber ``weiss(fid)``.
* **Show-Wechsel** (:meth:`show_wechsel`): neue Generation, sofort ein
  schwarzes Bild, neuer Compositor — kein altes Bild einer fremden fid.
* **Freeze:** steht der Takt (``takt.modus == "freeze"``), bleibt das letzte
  Bild stehen (nur der Zeitstempel wird frisch, sonst schluege der Watchdog
  an). Schwarz wirkt auch im Freeze.
* :meth:`stoppen` hält den Thread an und wartet (``join`` mit Timeout).

Qt-frei. Der 44-Hz-Ausgabe-Thread und der GUI-Thread rendern nie Pixel.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .bild import Compositor, TextMasken
from .kanaele import Plan

FPS = 30.0
#: VJ-7: so lange (s) nach „⚡ Jetzt“ schalten ankommende Wechsel ohne Fang.
JETZT_FENSTER = 0.3


@dataclass(frozen=True)
class Bild:
    nummer: int
    generation: int
    zeit: float
    pixel: np.ndarray        # (H, W, 3) uint8, nur lesen
    schwarz: bool = False


def _schwarzbild(plan: Plan) -> np.ndarray:
    a = np.zeros((plan.hoehe, plan.breite, 3), np.uint8)
    a.setflags(write=False)
    return a


class Renderer:
    def __init__(self, plan: Plan, quelle: Callable, *, takt,
                 text_masken: TextMasken | None = None,
                 uhr: Callable[[], float] | None = None, fps: float = FPS,
                 generation: int = 0, audio: Callable | None = None,
                 bank: Callable | None = None,
                 weiss: Callable[[int], bool] | None = None):
        self._plan = plan
        self._quelle = quelle
        self._audio = audio        # -> (spektrum|None, pegel), VJ-1 (Pruefung c)
        # VJ-5: -> clipbank.BankStand (unveraenderlich, als Ganzes getauscht).
        self._bank = bank
        # VJ-5: -> True, solange „Alles Weiss“ diesen Bildschirm haelt.
        self._weiss = weiss
        self.takt = takt
        self.text_masken = text_masken
        self._uhr = uhr or time.monotonic
        self.fps = float(fps)
        self._lock = threading.Lock()
        self._compositor = Compositor(plan, text_masken, fps)
        self._bild: Bild | None = None
        self._nummer = 0
        self._generation = int(generation)
        self._stop = threading.Event()
        self._wecker = threading.Event()
        self._thread: threading.Thread | None = None
        self.renderzeit = 0.0       # Sekunden, letztes Bild
        self.fehler = 0

    # ── Lesen ──────────────────────────────────────────────────────────────
    @property
    def plan(self) -> Plan:
        return self._plan

    @property
    def generation(self) -> int:
        return self._generation

    def letztes(self) -> Bild | None:
        with self._lock:
            return self._bild

    def laeuft(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    # ── Steuerung (GUI-Thread) ───────────────────────────────────────────────
    def plan_setzen(self, plan: Plan) -> None:
        """Patch geaendert (Adresse, Angaben). Gleiches Raster: Zustand bleibt."""
        with self._lock:
            if not self._compositor.passt(plan) or (
                    plan.breite, plan.hoehe) != (self._plan.breite, self._plan.hoehe):
                self._compositor.schliessen()          # VJ-6: Video-Leser beenden
                self._compositor = Compositor(plan, self.text_masken, self.fps)
            else:
                self._compositor.plan = plan
            self._plan = plan
        self.wecken()

    def show_wechsel(self, generation: int) -> None:
        """Neue Show: Generation setzen, sofort schwarz, Zustand verwerfen."""
        with self._lock:
            self._generation = int(generation)
            self._compositor.schliessen()              # VJ-6: Video-Leser beenden
            self._compositor = Compositor(self._plan, self.text_masken, self.fps)
            self._ablegen(_schwarzbild(self._plan), schwarz=True)
        self.wecken()

    def jetzt(self, dauer: float = JETZT_FENSTER) -> None:
        """VJ-7 „⚡ Jetzt“: wartende Clip-Wechsel sofort ausfuehren — und
        alle, die in den naechsten ``dauer`` Sekunden ankommen (der Wert aus
        dem Programmer erreicht den Renderer erst ueber den Ausgabe-Thread).
        Aendert nur den Zeitpunkt, nie Werte: Schwarz, Blackout und Master
        wirken unveraendert."""
        with self._lock:
            self._compositor.jetzt_bis = self._uhr() + max(0.0, float(dauer))
        self.wecken()

    def clip_zustand(self, k: int) -> dict | None:
        """VJ-7: Clip-Spuren des Bereichs k (Countdown-Ring der Kachel) plus
        die aktuelle Beat-Position; None, wenn es den Bereich nicht gibt."""
        with self._lock:
            comp = self._compositor
        try:
            d = dict(comp.clip_zustand(int(k)))
        except (IndexError, ValueError, TypeError):
            return None
        try:
            d["beat"] = float(self.takt.position())
        except Exception:
            d["beat"] = None
        d["fang_beats"] = float(getattr(comp.plan, "fang_beats", 0.0) or 0.0)
        return d

    def wecken(self) -> None:
        """Sofort ein neues Bild rechnen (z. B. Blackout-Meldung)."""
        self._wecker.set()

    # ── Rechnen ────────────────────────────────────────────────────────────
    def _ablegen(self, pixel: np.ndarray, schwarz: bool = False) -> Bild:
        """Unter ``self._lock`` aufrufen."""
        self._nummer += 1
        pixel.setflags(write=False)
        self._bild = Bild(self._nummer, self._generation, self._uhr(), pixel, schwarz)
        return self._bild

    def bild_rechnen(self) -> Bild:
        """Ein Bild rechnen und ablegen (Thread-Schleife; Tests direkt)."""
        t0 = time.perf_counter()
        with self._lock:
            plan, comp, gen = self._plan, self._compositor, self._generation
        frame, schwarz, gm = self._quelle(plan)
        weiss = False
        if self._weiss is not None:
            try:
                weiss = bool(self._weiss(plan.fid))
            except Exception:
                weiss = False
        bank = None
        if self._bank is not None:
            try:
                bank = self._bank()
            except Exception:
                bank = None
        beat = self.takt.position()
        if plan.vorlauf_s > 0:
            # VJ-17: Web-Bildschirm rechnet um seine Latenz voraus (nur die
            # Phase; Werte, Schwarz und Master bleiben die aktuellen).
            try:
                beat += plan.vorlauf_s * max(0.0, float(self.takt.bpm)) / 60.0
            except (TypeError, ValueError):
                pass
        eingefroren = getattr(self.takt, "modus", "") == "freeze"
        with self._lock:
            alt = self._bild
            if (eingefroren and not schwarz and alt is not None
                    and alt.generation == gen and not alt.schwarz):
                self._bild = Bild(alt.nummer, alt.generation, self._uhr(), alt.pixel)
                # Nachbesserung VJ-20: „frei“ drehende Schrift haelt im Freeze
                # wie die Beat-Modi (sonst springt sie danach um bis zu 1 s).
                halten = getattr(comp, "uhr_anhalten", None)
                if halten is not None:
                    halten()
                return self._bild
        spektrum, pegel = None, 0.0
        if self._audio is not None and not schwarz:
            try:
                spektrum, pegel = self._audio()
            except Exception:
                spektrum, pegel = None, 0.0
        pixel = comp.bild_aus_frame(frame, beat, zeit=self._uhr(),
                                    bildnummer=self._nummer + 1,
                                    schwarz=bool(schwarz), gm=gm,
                                    spektrum=spektrum, pegel=pegel,
                                    bank=bank, weiss=weiss)
        with self._lock:
            verwaist = comp is not self._compositor
            veraltet = gen != self._generation or verwaist
            # Show-Wechsel waehrend des Rechnens: das abgelegte Bild bleibt.
            bild = self._bild if veraltet else self._ablegen(pixel, schwarz=bool(schwarz))
        if verwaist:
            # Nachbesserung VJ-6: der GUI-Thread hat diesen Compositor schon
            # geschlossen, waehrend hier noch gerechnet wurde — dabei neu
            # gestartete Video-Leser (und ein 4K-Platz) wuerden sonst liegen
            # bleiben. Erneut schliessen ist harmlos.
            comp.schliessen()
        if veraltet:
            return bild
        self.renderzeit = time.perf_counter() - t0
        return bild

    # ── Thread ─────────────────────────────────────────────────────────────
    def starten(self) -> None:
        if self.laeuft():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._schleife, name=f"VJ-Renderer-{self._plan.fid}", daemon=True)
        self._thread.start()

    def stoppen(self, timeout: float = 1.0) -> bool:
        """Anhalten und ``join``. True = Thread ist beendet."""
        self._stop.set()
        self._wecker.set()
        t = self._thread
        if t is None:
            return True
        if t is not threading.current_thread():
            t.join(timeout)
        if t.is_alive():
            return False
        self._thread = None
        self._compositor.schliessen()                  # VJ-6: Video-Leser beenden
        return True

    def _schleife(self) -> None:
        takt = 1.0 / self.fps
        naechste = time.monotonic()
        while not self._stop.is_set():
            try:
                self.bild_rechnen()
            except Exception as e:                 # nie still sterben
                self.fehler += 1
                try:
                    from src.core.diagnose_log import melde_still
                    melde_still("vj.renderer", e)
                except Exception:
                    pass
            naechste += takt
            rest = naechste - time.monotonic()
            if rest < -takt:                        # zu langsam: nicht aufholen
                naechste = time.monotonic()
                rest = 0.0
            if self._wecker.wait(max(0.0, rest)):
                self._wecker.clear()
                naechste = time.monotonic()
