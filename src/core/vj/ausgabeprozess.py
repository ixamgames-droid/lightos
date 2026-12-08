"""VJ-12: eigener Ausgabeprozess je Bildschirm.

Rendern und Vollbildfenster eines Bildschirms laufen in einem eigenen
Python-Prozess (``multiprocessing`` mit ``spawn`` — Linux und Windows
gleich). Ein haengender oder abstuerzender Renderer bremst so weder den
DMX-Takt noch die App (kein gemeinsamer GIL, kein gemeinsamer Absturz).

**Hauptprozess** (:class:`BildschirmProzess`):

* Ein Sende-Thread schickt mit :data:`SENDE_HZ` nur kleine
  :class:`Paket`\\ e ueber eine Pipe: die Kanalwerte DIESES Bildschirms
  (Ausschnitt des Universums), Schwarz (Flag, BLACKOUT, Halter), Grand-
  Master, „Alles Weiss“, den Beat-Anker (:class:`~.takt.Anker`) — die
  Clip-Bank und der Plan nur bei Aenderung (und nach jedem Neustart).
  Der DMX-Ausgabe-Thread schickt nichts und wartet auf nichts.
* Ein Waechter-Thread prueft den Herzschlag (Zaehler im Shared Memory, den
  die Qt-Schleife des Kindes hochzaehlt) und die Bildfolge des Renderers.
  Ist der Prozess tot oder steht einer der Zaehler laenger als
  :data:`HERZSCHLAG_S`, wird er abgeschossen und mit dem aktuellen Zustand
  neu gestartet (Plan, Bank, Generation kommen mit dem ersten Paket).
  Scheitert der Start :data:`START_VERSUCHE`-mal hintereinander, gilt der
  Prozessweg als fehlgeschlagen — :class:`~.ausgabe.VjAusgabe` faellt auf
  den Thread-Weg (VJ-1) zurueck.

**Kindprozess** (:func:`kind_main`):

* importiert NIE ``src.core.dmx`` (Importsperre, s. :data:`GESPERRT`) und
  oeffnet keine App-Daten; das Hauptskript der App wird beim ``spawn``
  bewusst NICHT als ``__mp_main__`` nachgeladen (:func:`_ohne_hauptmodul`).
* rendert mit DEMSELBEN :class:`~.renderer.Renderer` wie der Thread-Weg; die
  Beat-Position rechnet :class:`~.takt.AnkerTakt` mit derselben Formel
  (:func:`~.takt.hochrechnen`) wie der Hauptprozess hoch.
* zeigt das Bild im :class:`~src.ui.vj.bildschirm_fenster.BildschirmFenster`
  (gleiche Monitor-Wahl ``bildschirm_wahl.ziel``; Vollbild nur mit
  ``paths.vollbild_ausgabe_erlaubt()``). Unter pytest laeuft er offscreen.
* legt jedes Bild ins Shared Memory (Ein-Platz-Puffer mit Folgezaehler) —
  daraus lesen Waechter, Tests und die Vorschau (:meth:`letztes`).
* endet, wenn die Pipe zum Hauptprozess zugeht (App weg -> kein Waisen-
  prozess), auf ein Ende-Paket oder per ``terminate``/``kill``.

Bildschirm schwarz / BLACKOUT / Weiss-Grenze / Master gelten unveraendert:
sie kommen als Werte im Paket an, der Renderer wendet sie an wie bisher.
"""
from __future__ import annotations

import contextlib
import os
import struct
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .takt import Anker

#: So oft (Hz) schickt der Hauptprozess ein Zustandspaket.
SENDE_HZ = 60.0
#: So lange (s) darf Herzschlag oder Bildfolge stehen, sonst Neustart.
HERZSCHLAG_S = 0.6
#: So lange (s) darf der Start (spawn, Imports, Qt) bis zum ersten
#: Herzschlag dauern.
START_FRIST_S = 8.0
#: Hintereinander gescheiterte Starts, ab denen der Thread-Weg uebernimmt.
START_VERSUCHE = 3
#: Waechter-Abfrage (s).
WAECHTER_S = 0.05
#: Module, die der Kindprozess nie laden darf (Ausgabe-Treiber).
GESPERRT = ("src.core.dmx",)
#: Hoechstens so viele Pakete sind unterwegs (gesendet, vom Kind noch nicht
#: gelesen). Liest das Kind nicht (haengt), sendet der Hauptprozess nichts
#: mehr — die Pipe laeuft nie voll, ``send`` blockiert nie; es zaehlt nur der
#: neueste Zustand (Plan/Bank gehen mit dem naechsten Paket, das rausgeht).
UNTERWEGS_MAX = 4
#: Neustarts nach dem Bereitsein: hoechstens so viele in
#: :data:`NEUSTART_FENSTER_S`, sonst gilt der Prozessweg als fehlgeschlagen
#: (Rueckfall auf den Thread-Weg) — keine endlose Neustart-Schleife, die
#: CPU frisst.
NEUSTART_GRENZE = 5
NEUSTART_FENSTER_S = 60.0

# Kopf des Shared Memory: folge (gerade = fertig), herz, zaehler, nummer,
# zeit, generation, breite, hoehe, schwarz. Dahinter (eigene Felder, je
# genau ein Schreiber): empfangene Pakete (Kind) und Ende-Wunsch (Haupt).
_KOPF = struct.Struct("<QQQQdIIII")
_EMPFANGEN_AB = 56
_ENDE_AB = 64
_KOPF_GROESSE = 80

_start_lock = threading.Lock()


# ── Pakete ──────────────────────────────────────────────────────────────────

@dataclass
class Paket:
    """Zustand eines Bildschirms fuer den Kindprozess (klein, picklebar)."""
    nr: int = 0
    generation: int = 0
    lo: int = 0                       # Startindex des Ausschnitts im Frame
    werte: bytes = b""                # Kanalwerte des Bildschirms
    schwarz: bool = True
    gm: float = 1.0
    weiss: bool = False
    anker: Anker | None = None
    plan: object = None               # kanaele.Plan, nur bei Aenderung
    bank: dict | None = None          # bank_daten(), nur bei Aenderung
    spektrum: list | None = None
    pegel: float = 0.0
    jetzt_dauer: float = 0.0          # VJ-7 „⚡ Jetzt“ (> 0 = ausloesen)
    ende: bool = False

    def frame(self) -> bytes:
        """Frame fuer ``werte_aus_frame`` (vor dem Ausschnitt Nullen)."""
        return bytes(self.lo) + bytes(self.werte)


def ausschnitt(plan, frame) -> tuple[int, bytes]:
    """``(lo, werte)``: nur die Kanaele des Bildschirms aus dem Frame."""
    if frame is None:
        return int(plan.lo), b""
    idx = [int(i) for _k, i in plan.layout] or [0]
    lo = max(0, int(plan.lo) + min(0, min(idx)))
    hi = int(plan.lo) + max(idx) + 1
    return lo, bytes(frame[lo:hi])


def bank_daten(stand) -> dict | None:
    """``BankStand`` -> picklebares dict (MappingProxy geht nicht durch die
    Pipe)."""
    if stand is None:
        return None
    return {"clips": dict(stand.clips), "namen": dict(stand.namen),
            "version": int(stand.version), "umzug": dict(stand.umzug)}


def bank_aus_daten(d: dict | None):
    from types import MappingProxyType

    from .clipbank import LEER, BankStand
    if not d:
        return LEER
    return BankStand(clips=MappingProxyType(dict(d.get("clips") or {})),
                     namen=MappingProxyType(dict(d.get("namen") or {})),
                     version=int(d.get("version") or 0),
                     umzug=MappingProxyType(dict(d.get("umzug") or {})))


# ── Shared Memory ──────────────────────────────────────────────────────────

def _groesse(plan) -> int:
    return _KOPF_GROESSE + int(plan.breite) * int(plan.hoehe) * 3


def _kopf_lesen(buf):
    return _KOPF.unpack_from(buf, 0)


def _bild_schreiben(buf, herz: int, zaehler: int, bild) -> bool:
    """Bild in den Puffer legen (Folgezaehler: ungerade = wird geschrieben)."""
    pix = bild.pixel
    h, w = int(pix.shape[0]), int(pix.shape[1])
    if _KOPF_GROESSE + w * h * 3 > len(buf):
        return False
    folge = _KOPF.unpack_from(buf, 0)[0]
    struct.pack_into("<Q", buf, 0, folge + 1)
    buf[_KOPF_GROESSE:_KOPF_GROESSE + w * h * 3] = np.ascontiguousarray(pix).tobytes()
    _KOPF.pack_into(buf, 0, folge + 2, herz, zaehler, int(bild.nummer),
                    float(bild.zeit), int(bild.generation), w, h,
                    1 if bild.schwarz else 0)
    return True


def _herz_schreiben(buf, herz: int) -> None:
    struct.pack_into("<Q", buf, 8, herz)


def _empfangen_lesen(buf) -> int:
    return struct.unpack_from("<Q", buf, _EMPFANGEN_AB)[0]


def _ende_gewuenscht(buf) -> bool:
    return struct.unpack_from("<Q", buf, _ENDE_AB)[0] != 0


def _ende_setzen(buf) -> None:
    """Ende-Wunsch ans Kind — ueber das Shared Memory, NIE ueber die Pipe:
    ein haengendes Kind liest die Pipe nicht, ``send`` koennte blockieren."""
    struct.pack_into("<Q", buf, _ENDE_AB, 1)


# ── Kindprozess ────────────────────────────────────────────────────────────

class _Sperre:
    """Meta-Path-Finder: :data:`GESPERRT` darf im Kind nie geladen werden."""

    def find_spec(self, name, path=None, target=None):
        for g in GESPERRT:
            if name == g or name.startswith(g + "."):
                raise ImportError(f"VJ-12: {name} ist im Ausgabeprozess gesperrt")
        return None


def verbotene_module() -> list[str]:
    return sorted(m for m in sys.modules
                  if any(m == g or m.startswith(g + ".") for g in GESPERRT))


class _KindZustand:
    """Letztes Paket fuer Renderer und Fenster im Kind (thread-sicher genug:
    nur ganze Zuweisungen)."""

    def __init__(self, plan, generation: int):
        self.paket = Paket(generation=generation)
        self.frame = b""
        self.plan = plan
        self.bank = None
        self.generation = int(generation)

    # Renderer-Schnittstelle
    def quelle(self, _plan):
        p = self.paket
        return self.frame, bool(p.schwarz), float(p.gm)

    def weiss(self, _fid) -> bool:
        return bool(self.paket.weiss)

    def bank_holen(self):
        return self.bank

    def audio(self):
        p = self.paket
        if p.spektrum is None:
            return None, float(p.pegel)
        return np.asarray(p.spektrum, np.float32), float(p.pegel)


class _FensterQuelle:
    """Adapter fuer ``BildschirmFenster`` (``ist_schwarz``/``anzeige_bild``)."""

    def __init__(self, zustand: _KindZustand, renderer):
        self._z = zustand
        self._r = renderer

    def ist_schwarz(self, _fid) -> bool:
        return bool(self._z.paket.schwarz)

    def anzeige_bild(self, _fid):
        return self._r.letztes()


def kind_main(steuer, meldung, shm_name: str, konfig: dict) -> None:
    """Einstieg des Ausgabeprozesses (Top-Level, picklebar fuer spawn)."""
    sys.meta_path.insert(0, _Sperre())
    if konfig.get("offscreen"):
        # Erzwingen, auch wenn der Hauptprozess eine Plattform vererbt hat;
        # gesetzt wird nur ueber den einen Ort (STAB-34, qt_plattform).
        from src.core import qt_plattform
        os.environ.pop(qt_plattform.VARIABLE, None)
        qt_plattform.offscreen_fuer_werkzeuge()
    try:
        _kind_laufen(steuer, meldung, shm_name, konfig)
    except BaseException:                       # noqa: BLE001
        try:
            meldung.send({"fehler": traceback.format_exc()})
        except Exception:
            pass
        os._exit(3)


def _kind_laufen(steuer, meldung, shm_name, konfig) -> None:
    from multiprocessing import shared_memory

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from .bild import TextMasken
    from .renderer import Renderer
    from .takt import AnkerTakt

    if konfig.get("test_fehler"):
        raise RuntimeError("VJ-12 Testfehler beim Start")
    shm = shared_memory.SharedMemory(name=shm_name)
    buf = shm.buf
    plan = konfig["plan"]
    zustand = _KindZustand(plan, konfig.get("generation", 0))
    zustand.bank = bank_aus_daten(konfig.get("bank"))
    feste_zeit = konfig.get("feste_zeit")
    uhr = (lambda: float(feste_zeit)) if feste_zeit is not None else time.perf_counter
    takt = AnkerTakt(uhr=uhr)
    takt.setzen(konfig.get("anker"))
    masken = TextMasken()
    renderer = Renderer(plan, zustand.quelle, takt=takt, text_masken=masken,
                        uhr=uhr, fps=float(konfig.get("fps", 30.0)),
                        generation=zustand.generation, audio=zustand.audio,
                        bank=zustand.bank_holen, weiss=zustand.weiss)

    app = QApplication.instance() or QApplication([])
    ende = threading.Event()

    def uebernehmen(p: Paket) -> None:
        if p.plan is not None and p.plan != zustand.plan:
            zustand.plan = p.plan
            renderer.plan_setzen(p.plan)
        if p.bank is not None:
            zustand.bank = bank_aus_daten(p.bank)
        zustand.frame = p.frame()
        zustand.paket = p
        takt.setzen(p.anker)
        if p.generation != zustand.generation:
            zustand.generation = p.generation
            renderer.show_wechsel(p.generation)
        if p.jetzt_dauer > 0:
            renderer.jetzt(p.jetzt_dauer)

    empfangen = [0]

    def lesen() -> None:
        while not ende.is_set():
            try:
                p = steuer.recv()
            except (EOFError, OSError):
                break                     # Hauptprozess weg -> Ende
            except Exception:             # noqa: BLE001  kaputtes Paket
                continue
            if p is None or getattr(p, "ende", False):
                break
            try:
                empfangen[0] += 1
                struct.pack_into("<Q", buf, _EMPFANGEN_AB, empfangen[0])
                uebernehmen(p)
            except Exception:             # noqa: BLE001
                pass
        ende.set()

    leser = threading.Thread(target=lesen, name="VJ12-Leser", daemon=True)
    leser.start()
    renderer.starten()

    from src.ui.vj import bildschirm_wahl as wahl
    from src.ui.vj.bildschirm_fenster import BildschirmFenster, vollbild_erlaubt
    fenster = BildschirmFenster(_FensterQuelle(zustand, renderer), plan.fid,
                                label=str(konfig.get("label") or ""))
    monitor = str(konfig.get("monitor") or "")

    def platzieren(*_a) -> None:
        if fenster._zu:
            return
        prim = QGuiApplication.primaryScreen()
        paare = [(wahl.SchirmInfo(s.name(), s is prim, s.geometry().width(),
                                  s.geometry().height()), s)
                 for s in QGuiApplication.screens()]
        info = wahl.ziel(monitor, [i for i, _s in paare])
        if vollbild_erlaubt() and not konfig.get("offscreen"):
            screen = next((s for i, s in paare if i == info), None)
            if info is None or screen is None:
                fenster.warten()
            else:
                fenster.zeigen_vollbild(screen)
        else:
            fenster.zeigen_probelauf()

    platzieren()
    app.screenAdded.connect(platzieren)
    app.screenRemoved.connect(platzieren)
    app.primaryScreenChanged.connect(platzieren)

    versorger = None
    if not konfig.get("ohne_masken"):
        try:
            from src.ui.vj.text_maske import MaskenVersorger
            versorger = MaskenVersorger(masken)
            versorger.starten()
        except Exception:                 # noqa: BLE001
            versorger = None

    stand = {"herz": 0, "zaehler": 0, "bild": None}

    def ticken() -> None:
        if ende.is_set() or _ende_gewuenscht(buf):
            ende.set()
            app.quit()
            return
        stand["herz"] += 1
        b = renderer.letztes()
        if b is not None and b is not stand["bild"]:
            stand["bild"] = b
            stand["zaehler"] += 1
            _bild_schreiben(buf, stand["herz"], stand["zaehler"], b)
        else:
            _herz_schreiben(buf, stand["herz"])

    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(ticken)
    timer.start()
    if _ende_gewuenscht(buf):            # beenden kam schon waehrend des Starts
        ende.set()
    meldung.send({"bereit": True, "pid": os.getpid(),
                  "verboten": verbotene_module()})
    app.exec()
    timer.stop()
    renderer.stoppen(1.0)
    if versorger is not None:
        versorger.stoppen()
    fenster.schliessen()
    del buf
    shm.close()


# ── Hauptprozess ───────────────────────────────────────────────────────────

@contextlib.contextmanager
def _ohne_hauptmodul():
    """``spawn`` laedt sonst das Hauptskript der App (``main.py`` -> ganze App
    samt ``src.core.dmx``) im Kind als ``__mp_main__`` nach. Fuer die Dauer
    von ``Process.start`` sieht ``spawn`` kein Hauptmodul."""
    main = sys.modules.get("__main__")
    if main is None:
        yield
        return
    alt_spec = getattr(main, "__spec__", None)
    hat_datei = hasattr(main, "__file__")
    alt_datei = getattr(main, "__file__", None)
    with _start_lock:
        try:
            main.__spec__ = None
            if hat_datei:
                del main.__file__
            yield
        finally:
            main.__spec__ = alt_spec
            if hat_datei:
                main.__file__ = alt_datei


def offscreen_noetig() -> bool:
    """Unter pytest oder ohne Bildschirm (offscreen) zeigt das Kind nichts."""
    try:
        from src.core.paths import unter_pytest
        if unter_pytest():
            return True
    except Exception:
        return True
    return os.environ.get("QT_QPA_PLATFORM", "") == "offscreen"


@dataclass
class _Lauf:
    """Ein gestarteter Kindprozess mit Pipes und Shared Memory."""
    proc: object
    steuer: object                    # Sende-Ende (Haupt -> Kind)
    meldung: object                   # Empfangs-Ende (Kind -> Haupt)
    shm: object
    start: float
    bereit: bool = False
    herz: int = 0
    zaehler: int = 0
    herz_t: float = 0.0
    zaehler_t: float = 0.0
    verboten: list = field(default_factory=list)
    fehler: str = ""
    gesendet: int = 0
    zu: bool = False
    #: Nur der Sende-Thread schreibt in die Pipe; Schliessen wartet darauf.
    senden_lock: threading.Lock = field(default_factory=threading.Lock)


class BildschirmProzess:
    """Ausgabeprozess EINES Bildschirms samt Sende-Thread und Waechter."""

    def __init__(self, plan, *, quelle: Callable, takt, bank: Callable | None = None,
                 weiss: Callable | None = None, audio: Callable | None = None,
                 generation: int = 0, monitor: str = "", label: str = "",
                 offscreen: bool | None = None, fps: float = 30.0,
                 sende_hz: float = SENDE_HZ, herzschlag_s: float = HERZSCHLAG_S,
                 start_frist_s: float = START_FRIST_S,
                 uhr: Callable[[], float] | None = None,
                 feste_zeit: float | None = None, test_fehler: bool = False,
                 bei_fehlschlag: Callable | None = None):
        self._plan = plan
        self._quelle = quelle
        self.takt = takt
        self._bank = bank
        self._weiss = weiss
        self._audio = audio
        self.generation = int(generation)
        self.monitor = str(monitor or "")
        self.label = str(label or "")
        self.offscreen = offscreen_noetig() if offscreen is None else bool(offscreen)
        self.fps = float(fps)
        self.sende_hz = float(sende_hz)
        self.herzschlag_s = float(herzschlag_s)
        self.start_frist_s = float(start_frist_s)
        self._uhr = uhr or time.monotonic
        self._feste_zeit = feste_zeit
        self._test_fehler = bool(test_fehler)
        self._bei_fehlschlag = bei_fehlschlag
        self._lock = threading.RLock()
        #: Haelt Waechter-Durchgang und Neustart auseinander (nie zwei Kinder).
        self._start_lock = threading.RLock()
        self._lauf: _Lauf | None = None
        self._ctx = None
        self._stop = threading.Event()
        self._wecker = threading.Event()
        self._sender: threading.Thread | None = None
        self._waechter: threading.Thread | None = None
        self._nr = 0
        self._bank_version = None
        self._plan_gesendet = None
        self._jetzt_dauer = 0.0
        self._letztes = None
        self.neustarts = 0
        self.fehlstarts = 0
        self.fehlgeschlagen = False
        self.letzter_fehler = ""
        #: Zeitpunkte (uhr) der Neustarts — fuer Tests und Statusanzeige.
        self.neustart_zeiten: list[float] = []

    # ── Lesen ──────────────────────────────────────────────────────────────
    @property
    def plan(self):
        return self._plan

    @property
    def pid(self) -> int | None:
        lauf = self._lauf
        return getattr(lauf.proc, "pid", None) if lauf is not None else None

    def laeuft(self) -> bool:
        lauf = self._lauf
        return lauf is not None and lauf.proc.is_alive()

    def antwortet(self) -> bool:
        """Lebt der Prozess und schlaegt sein Herz (frisch)?"""
        lauf = self._lauf
        if lauf is None or not lauf.bereit or not lauf.proc.is_alive():
            return False
        return self._uhr() - lauf.herz_t <= self.herzschlag_s

    def verbotene_module(self) -> list[str]:
        lauf = self._lauf
        return list(lauf.verboten) if lauf is not None else []

    def letztes(self):
        """Neuestes Bild aus dem Shared Memory (Kopie) oder None."""
        from .renderer import Bild
        lauf = self._lauf
        if lauf is None:
            return self._letztes
        try:
            buf = lauf.shm.buf
            for _ in range(5):
                k = _kopf_lesen(buf)
                if k[0] % 2 or k[2] == 0:
                    if k[2] == 0:
                        return self._letztes
                    continue
                w, h = int(k[6]), int(k[7])
                pix = np.frombuffer(bytes(buf[_KOPF_GROESSE:_KOPF_GROESSE + w * h * 3]),
                                    np.uint8).reshape(h, w, 3)
                if _kopf_lesen(buf)[0] != k[0]:
                    continue
                pix.setflags(write=False)
                # Zeit = wann der Waechter dieses Bild zuerst sah (Uhr des
                # Hauptprozesses) — die Uhr des Kindes kann eine andere sein.
                zeit = lauf.zaehler_t if lauf.zaehler == k[2] else self._uhr()
                self._letztes = Bild(int(k[3]), int(k[5]), float(zeit), pix, bool(k[8]))
                return self._letztes
        except (TypeError, ValueError, AttributeError):
            pass
        return self._letztes

    # ── Steuerung ────────────────────────────────────────────────────────────
    def plan_setzen(self, plan) -> None:
        alt = self._plan
        self._plan = plan
        if (plan.breite, plan.hoehe) != (alt.breite, alt.hoehe):
            self._neu_starten("Rastergroesse geaendert")   # neuer Puffer
        self.wecken()

    def show_wechsel(self, generation: int) -> None:
        self.generation = int(generation)
        self.wecken()

    def jetzt(self, dauer: float = 0.3) -> None:
        self._jetzt_dauer = max(self._jetzt_dauer, float(dauer))
        self.wecken()

    def wecken(self) -> None:
        self._wecker.set()

    # ── Start / Ende ─────────────────────────────────────────────────────────
    def starten(self) -> bool:
        """Prozess und Threads starten. False = Start sofort gescheitert."""
        if self._sender is not None:
            return not self.fehlgeschlagen
        import multiprocessing as mp
        self._ctx = mp.get_context("spawn")
        self._stop.clear()
        ok = self._lauf_starten()
        self._sender = threading.Thread(target=self._senden_schleife,
                                        name=f"VJ12-Sender-{self._plan.fid}", daemon=True)
        self._waechter = threading.Thread(target=self._waechter_schleife,
                                          name=f"VJ12-Waechter-{self._plan.fid}", daemon=True)
        self._sender.start()
        self._waechter.start()
        return ok

    def warten_bis_bereit(self, timeout: float = 10.0) -> bool:
        ende = time.monotonic() + timeout
        while time.monotonic() < ende:
            if self.fehlgeschlagen:
                return False
            if self.antwortet() and self.letztes() is not None:
                return True
            time.sleep(0.02)
        return False

    def beenden(self, timeout: float = 2.0) -> bool:
        """Prozess beenden (Ende-Paket, dann terminate/kill, join) und
        Threads anhalten. Idempotent. True = kein Kind laeuft mehr."""
        self._stop.set()
        self._wecker.set()
        with self._lock:
            lauf, self._lauf = self._lauf, None
        ok = self._lauf_beenden(lauf, timeout)
        for t in (self._sender, self._waechter):
            if t is not None and t is not threading.current_thread():
                t.join(timeout)
        self._sender = self._waechter = None
        return ok

    def _lauf_starten(self) -> bool:
        from multiprocessing import shared_memory
        plan = self._plan
        shm = None
        try:
            shm = shared_memory.SharedMemory(create=True, size=_groesse(plan))
            shm.buf[:_KOPF_GROESSE] = bytes(_KOPF_GROESSE)
            steuer_lesen, steuer_senden = self._ctx.Pipe(duplex=False)
            meldung_lesen, meldung_senden = self._ctx.Pipe(duplex=False)
            konfig = {"plan": plan, "generation": self.generation,
                      "bank": bank_daten(self._bank_jetzt()),
                      "anker": self._anker(), "monitor": self.monitor,
                      "label": self.label, "offscreen": self.offscreen,
                      "fps": self.fps, "feste_zeit": self._feste_zeit,
                      "test_fehler": self._test_fehler}
            proc = self._ctx.Process(
                target=kind_main, name=f"LightOS-VJ-Ausgabe-{plan.fid}",
                args=(steuer_lesen, meldung_senden, shm.name, konfig), daemon=True)
            with _ohne_hauptmodul():
                proc.start()
            steuer_lesen.close()
            meldung_senden.close()
        except Exception as e:                          # noqa: BLE001
            self.letzter_fehler = f"Start: {e}"
            if shm is not None:
                with contextlib.suppress(Exception):
                    shm.close()
                    shm.unlink()
            self._fehlstart()
            return False
        jetzt = self._uhr()
        lauf = _Lauf(proc, steuer_senden, meldung_lesen, shm, jetzt,
                     herz_t=jetzt, zaehler_t=jetzt)
        with self._lock:
            weg = self._stop.is_set() and self._sender is not None
            if not weg:
                self._lauf = lauf
                self._bank_version = None
                self._plan_gesendet = plan
        if weg:                    # beenden lief waehrend des Starts: nie verwaisen
            self._lauf_beenden(lauf, 0.5)
            return False
        return True

    def _lauf_beenden(self, lauf: _Lauf | None, timeout: float = 2.0) -> bool:
        if lauf is None:
            return True
        proc = lauf.proc
        with contextlib.suppress(Exception):
            _ende_setzen(lauf.shm.buf)
        with contextlib.suppress(Exception):
            proc.join(min(timeout, 1.0))
        if proc.is_alive():
            with contextlib.suppress(Exception):
                proc.terminate()
                proc.join(0.5)
        if proc.is_alive():
            with contextlib.suppress(Exception):
                proc.kill()
                proc.join(timeout)
        # Die Pipe erst schliessen, wenn kein send mehr darauf laeuft (das
        # Kind ist tot -> ein haengender send kehrt mit Fehler zurueck).
        if lauf.senden_lock.acquire(timeout=1.0):
            try:
                lauf.zu = True
                with contextlib.suppress(Exception):
                    lauf.steuer.close()
            finally:
                lauf.senden_lock.release()
        with contextlib.suppress(Exception):
            lauf.meldung.close()
        with contextlib.suppress(Exception):
            lauf.shm.close()
        with contextlib.suppress(Exception):
            lauf.shm.unlink()
        with contextlib.suppress(Exception):
            proc.close()
            return True
        return not proc.is_alive()

    def _fehlstart(self) -> None:
        self.fehlstarts += 1
        if self.fehlstarts >= START_VERSUCHE:
            self._aufgeben()

    def _aufgeben(self) -> None:
        """Prozessweg fehlgeschlagen: laufendes Kind beenden (nie eines
        stehen lassen), Rueckfall melden."""
        if self.fehlgeschlagen:
            return
        self.fehlgeschlagen = True
        self._stop.set()
        with self._lock:
            lauf, self._lauf = self._lauf, None
        self._lauf_beenden(lauf, 0.5)
        cb = self._bei_fehlschlag
        if cb is not None:
            with contextlib.suppress(Exception):
                cb(self)

    def _neu_starten(self, grund: str) -> None:
        with self._start_lock:
            self._neu_starten_ohne_sperre(grund)

    def _neu_starten_ohne_sperre(self, grund: str) -> None:
        if self._stop.is_set() or self._ctx is None:
            return
        with self._lock:
            lauf, self._lauf = self._lauf, None
        self.letzter_fehler = grund
        self._lauf_beenden(lauf, 0.5)
        if self._stop.is_set():
            return
        jetzt = self._uhr()
        juengst = [t for t in self.neustart_zeiten if jetzt - t < NEUSTART_FENSTER_S]
        if len(juengst) >= NEUSTART_GRENZE:
            self.letzter_fehler = (f"{grund} — {len(juengst) + 1}. Neustart in "
                                   f"{NEUSTART_FENSTER_S:.0f} s, aufgegeben")
            self._aufgeben()
            return
        self.neustarts += 1
        self.neustart_zeiten.append(jetzt)
        self._lauf_starten()

    # ── Pakete ───────────────────────────────────────────────────────────────
    def _bank_jetzt(self):
        if self._bank is None:
            return None
        try:
            return self._bank()
        except Exception:
            return None

    def _anker(self):
        try:
            return self.takt.anker()
        except Exception:
            return None

    def paket(self) -> Paket:
        """Naechstes Paket bauen (Sende-Thread; Tests direkt)."""
        plan = self._plan
        frame, schwarz, gm = self._quelle(plan)
        lo, werte = ausschnitt(plan, frame)
        weiss = False
        if self._weiss is not None:
            with contextlib.suppress(Exception):
                weiss = bool(self._weiss(plan.fid))
        spektrum, pegel = None, 0.0
        if self._audio is not None and not schwarz:
            with contextlib.suppress(Exception):
                s, pegel = self._audio()
                spektrum = None if s is None else [float(x) for x in np.asarray(s).ravel()]
        self._nr += 1
        p = Paket(nr=self._nr, generation=self.generation, lo=lo, werte=werte,
                  schwarz=bool(schwarz), gm=float(gm), weiss=weiss,
                  anker=self._anker(), spektrum=spektrum, pegel=float(pegel or 0.0))
        with self._lock:
            if self._plan_gesendet != plan:
                p.plan = plan
            stand = self._bank_jetzt()
            version = getattr(stand, "version", None)
            if stand is not None and version != self._bank_version:
                p.bank = bank_daten(stand)
            if self._jetzt_dauer > 0:
                p.jetzt_dauer, self._jetzt_dauer = self._jetzt_dauer, 0.0
        return p

    def _gesendet(self, p: Paket) -> None:
        with self._lock:
            if p.plan is not None:
                self._plan_gesendet = p.plan
            if p.bank is not None:
                self._bank_version = p.bank.get("version")

    def _senden(self, lauf: _Lauf) -> bool:
        """Ein Paket an ``lauf`` — nur, wenn das Kind die vorigen gelesen hat
        (hoechstens :data:`UNTERWEGS_MAX` unterwegs). False = nicht gesendet."""
        if lauf.gesendet - _empfangen_lesen(lauf.shm.buf) >= UNTERWEGS_MAX:
            return False                 # Kind liest nicht (haengt?) -> nichts
        with lauf.senden_lock:
            if lauf.zu or lauf is not self._lauf:
                return False
            p = self.paket()
            lauf.steuer.send(p)
            lauf.gesendet += 1
        self._gesendet(p)
        return True

    def _senden_schleife(self) -> None:
        schritt = 1.0 / max(1.0, self.sende_hz)
        while not self._stop.is_set():
            lauf = self._lauf
            if lauf is not None and lauf.bereit:
                try:
                    self._senden(lauf)
                except Exception:          # noqa: BLE001  Kind weg -> Waechter
                    pass
            if self._wecker.wait(schritt):
                self._wecker.clear()

    # ── Waechter ─────────────────────────────────────────────────────────────
    def pruefen(self) -> str:
        """Ein Waechter-Durchgang. Gibt den Grund eines Neustarts zurueck
        (leer = alles gut)."""
        if not self._start_lock.acquire(blocking=False):
            return ""                    # ein Neustart laeuft gerade
        try:
            return self._pruefen()
        finally:
            self._start_lock.release()

    def _pruefen(self) -> str:
        lauf = self._lauf
        if self._stop.is_set():
            return ""
        if lauf is None:
            # Start ist schon im Prozessaufruf gescheitert: erneut versuchen
            # (zaehlt als Fehlstart, nach START_VERSUCHE Rueckfall).
            if not self.fehlgeschlagen and self._ctx is not None:
                self._lauf_starten()
                return "Start gescheitert"
            return ""
        jetzt = self._uhr()
        with contextlib.suppress(Exception):
            while lauf.meldung.poll():
                m = lauf.meldung.recv()
                if m.get("bereit"):
                    lauf.bereit = True
                    lauf.verboten = list(m.get("verboten") or [])
                    lauf.herz_t = lauf.zaehler_t = jetzt
                    self.fehlstarts = 0
                    self._wecker.set()
                if m.get("fehler"):
                    lauf.fehler = str(m["fehler"])
        grund = ""
        if not lauf.proc.is_alive():
            grund = "Prozess beendet" + (f": {lauf.fehler.strip().splitlines()[-1]}"
                                         if lauf.fehler else "")
            if not lauf.bereit:
                self.letzter_fehler = grund
                with self._lock:
                    if self._lauf is lauf:
                        self._lauf = None
                self._lauf_beenden(lauf, 0.2)
                self._fehlstart()
                if not self.fehlgeschlagen and not self._stop.is_set():
                    self._lauf_starten()
                return grund
        elif not lauf.bereit:
            if jetzt - lauf.start > self.start_frist_s:
                grund = "Start dauert zu lange"
                self._fehlstart()
        else:
            k = _kopf_lesen(lauf.shm.buf)
            if k[1] != lauf.herz:
                lauf.herz, lauf.herz_t = k[1], jetzt
            if k[2] != lauf.zaehler:
                lauf.zaehler, lauf.zaehler_t = k[2], jetzt
            if jetzt - lauf.herz_t > self.herzschlag_s:
                grund = "kein Herzschlag"
            elif jetzt - lauf.zaehler_t > self.herzschlag_s:
                grund = "Renderer steht"
        if grund and not self.fehlgeschlagen:
            self._neu_starten(grund)
        return grund

    def _waechter_schleife(self) -> None:
        while not self._stop.wait(WAECHTER_S):
            try:
                self.pruefen()
            except Exception as e:         # noqa: BLE001
                self.letzter_fehler = f"Waechter: {e}"
