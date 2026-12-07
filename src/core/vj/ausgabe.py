"""VJ-1d: ``VjAusgabe`` — alle Bildschirme einer Show, ihr Schwarz und ihr
Lebenszyklus.

* **Patch** (:meth:`aktualisieren`, aus ``AppState._rebuild_render_plan``):
  je gepatchtem Bildschirm ein :class:`~.renderer.Renderer`; entfernte
  Bildschirme werden angehalten (``join``). Threads laufen erst nach
  :meth:`starten` (Ausgabefenster/Vorschau) — Patchen allein startet nichts.
* **Show-Wechsel** (:meth:`show_wechsel`, aus ``show_file._reset_state``):
  neue Generation, Text-Cache leeren, jeder Renderer sofort schwarz.
* **Beenden** (:meth:`beenden`): Renderer anhalten und joinen, Blackout-Abo
  abmelden. Reihenfolge beim Schliessen: Fenster -> VjAusgabe -> OutputManager.

**Schwarz-Wege** (jeder fuer sich reicht):

1. Der Display-Frame ist bei BLACKOUT/GM 0 schon dunkel.
2. :meth:`ist_schwarz` fragt ``_blackout_wirksam()`` des OutputManagers
   DIREKT ab — Pflicht, denn ohne Ausgabe-Thread gibt es keinen
   Display-Frame und der Rohpuffer kennt weder Blackout noch GM.
3. Schwarz-Flag je Bildschirm und global (VC „Bildschirm schwarz“, VJ-1f).
4. :meth:`anzeige_bild`: ein Bild aelter als :data:`WATCHDOG_S` (Renderer
   haengt) zeigt schwarz.

Qt-frei.
"""
from __future__ import annotations

import threading
import time
from typing import Callable

import numpy as np

from . import bildschirm_profil as BP
from .bild import TextMasken
from .kanaele import Plan, anzeige_frame, plan_fuer
from .renderer import FPS, Bild, Renderer

#: So alt (s) darf das neueste Bild hoechstens sein, sonst schwarz.
WATCHDOG_S = 1.0

#: Ab diesem Pegel (0..1, ~ -54 dBFS) gilt der Eingang als „Musik“. Darunter
#: zeigt „Spektrum“ die taktgetriebenen Balken statt normiertem Rauschen.
AUDIO_MIN_PEGEL = 0.1


def ziel_blackout_nullen(om, frame, universum: int):
    """VJ-1 (Pruefung d): Ziel-Blackout (VCB-11) auch im Rohpuffer-Rueckfall —
    der Rohpuffer kennt ihn nicht, der Display-Frame schon. Nullt dieselben
    Adressen wie ``_send_all`` (Vereinigung aller Ziel-Tasten)."""
    if frame is None or om is None:
        return frame
    union = getattr(om, "_ziel_blackout_union", None)
    maske = union.get(universum) if union else None
    if not maske:
        return frame
    buf = bytearray(frame)
    n = len(buf)
    for a in maske:
        if 1 <= a <= n:
            buf[a - 1] = 0
    return bytes(buf)


def audio_vom_detektor():
    """``(spektrum, pegel)`` vom BeatDetector — nur, wenn es ihn schon gibt
    (nie einen anlegen) und er Musik hoert. Sonst ``(None, pegel)``."""
    try:
        from src.core.audio import beat_detector as _bd
    except Exception:
        return None, 0.0
    det = getattr(_bd, "_detector", None)
    if det is None:
        return None, 0.0
    try:
        pegel = float(det.get_volume_level())
        if pegel < AUDIO_MIN_PEGEL:
            return None, pegel
        spek = np.asarray(det.get_spectrum(), np.float32)
        if not spek.size or float(spek.max()) <= 0.0:
            return None, pegel
        return spek, pegel
    except Exception:
        return None, 0.0


class VjAusgabe:
    def __init__(self, state=None, *, om=None, universen=None, takt=None,
                 uhr: Callable[[], float] | None = None, fps: float = FPS,
                 ist_eingefroren: Callable[[], bool] | None = None,
                 audio: Callable | None = None):
        self._state = state
        self._audio = audio
        self._om = om if om is not None else getattr(state, "output_manager", None)
        self._universen = universen
        self._uhr = uhr or time.monotonic
        self.fps = float(fps)
        if takt is None:
            from .takt import Takt
            if ist_eingefroren is None and state is not None:
                ist_eingefroren = getattr(state, "is_frozen", None)
            takt = Takt(ist_eingefroren=ist_eingefroren)
        self.takt = takt
        self.text_masken = TextMasken()
        # VJ-5: Clip-Bank fuer die Render-Threads. Wird nur als Ganzes
        # ersetzt (eine Zuweisung), nie veraendert — kein Lock noetig.
        from .clipbank import LEER
        self._bank = LEER
        if state is not None and getattr(state, "_session", None) is not None:
            try:
                from .clipbank import stand_bauen
                self._bank = stand_bauen(state)
            except Exception as e:
                from src.core.diagnose_log import melde_still
                melde_still("vj.clipbank", e)
        self.generation = 0
        self._lock = threading.Lock()
        self._renderer: dict[int, Renderer] = {}
        self._schwarz_global = False
        self._schwarz_fids: set[int] = set()
        # VJ-1f: gehaltenes Schwarz je Halter (VC-Taste, Tastenkuerzel):
        # slot -> None (alle Bildschirme) oder frozenset(fids). Wie VCB-43:
        # Loslassen nimmt nur zurueck, was DIESER Halter gesetzt hat.
        self._schwarz_halter: dict = {}
        self.aktiv = False
        # VJ-1g: wer die Renderer laufen lassen will — "fenster" (Ausgabefenster,
        # BildschirmSteuerung) und je 3D-Seite ein Vorschau-Halter. Die Threads
        # stehen erst, wenn der letzte Halter loslaesst.
        self._laeufer: set = set()
        # Nach ``beenden`` startet niemand mehr Threads (die 3D-Vorschau
        # koennte beim App-Ende noch einen Takt bekommen).
        self._beendet = False
        self._abo = None
        self._abonnieren()

    # ── Blackout-Abo ─────────────────────────────────────────────────────────
    def _abonnieren(self) -> None:
        om = self._om
        if om is None or not hasattr(om, "subscribe_blackout"):
            return
        self._abo = self._blackout_gemeldet
        om.subscribe_blackout(self._abo)

    def _blackout_gemeldet(self, _dunkel) -> None:
        for r in self.renderer_liste():
            r.wecken()

    # ── Schwarz ──────────────────────────────────────────────────────────────
    @property
    def schwarz_global(self) -> bool:
        return self._schwarz_global

    def setze_schwarz(self, an: bool, fid: int | None = None) -> None:
        """Schwarz-Flag global (``fid=None``) oder je Bildschirm."""
        with self._lock:
            if fid is None:
                self._schwarz_global = bool(an)
            elif an:
                self._schwarz_fids.add(int(fid))
            else:
                self._schwarz_fids.discard(int(fid))
        for r in self.renderer_liste():
            r.wecken()

    def halte_schwarz(self, slot, an: bool, fids=None) -> None:
        """VJ-1f: Schwarz eines Halters (VC-Taste/Kuerzel) setzen oder
        freigeben. ``fids`` leer/None = alle Bildschirme."""
        ziel = None
        if fids:
            try:
                ziel = frozenset(int(f) for f in fids)
            except (TypeError, ValueError):
                ziel = None          # unlesbar -> im Zweifel alle schwarz
        with self._lock:
            if an:
                self._schwarz_halter[slot] = ziel
            elif self._schwarz_halter.pop(slot, 0) == 0:
                return
        for r in self.renderer_liste():
            r.wecken()

    def haelt_schwarz(self, slot) -> bool:
        with self._lock:
            return slot in self._schwarz_halter

    def schwarz_halter_loesen(self) -> None:
        """Alle gehaltenen Schwarz freigeben (Show-Wechsel)."""
        with self._lock:
            self._schwarz_halter.clear()

    def _gehalten(self, fid: int) -> bool:
        for ziel in list(self._schwarz_halter.values()):
            if ziel is None or fid in ziel:
                return True
        return False

    def blackout(self) -> bool:
        om = self._om
        if om is None:
            return False
        try:
            f = getattr(om, "_blackout_wirksam", None)
            return bool(f()) if f is not None else bool(getattr(om, "blackout", False))
        except Exception:
            return True                    # im Zweifel dunkel

    # ── VJ-5: Clip-Bank ──────────────────────────────────────────────────────
    def bank_setzen(self, stand) -> None:
        """Neuen ``BankStand`` uebernehmen (GUI-Thread, ``clipbank.melden``)."""
        self._bank = stand
        for r in self.renderer_liste():
            r.wecken()

    def bank(self):
        """Aktueller ``BankStand`` (Render-Thread)."""
        return self._bank

    def jetzt(self, fids=None) -> int:
        """VJ-7 „⚡ Jetzt“: wartende Clip-Wechsel der Bildschirme ``fids``
        (None = alle) sofort ausfuehren. Gibt die Zahl der Renderer zurueck.
        Schreibt weder DMX noch Programmer."""
        ziel = None if fids is None else {int(f) for f in fids}
        n = 0
        for r in self.renderer_liste():
            if ziel is None or r.plan.fid in ziel:
                r.jetzt()
                n += 1
        return n

    def weiss(self, fid: int) -> bool:
        """Steht „Alles Weiss“ fuer diesen Bildschirm? (Render-Thread; die
        Schicht wird im AppState nur als Ganzes ersetzt.)"""
        if self._state is None:
            return False
        karte = getattr(self._state, "_all_white_map", None)
        try:
            return bool(karte) and int(fid) in karte
        except Exception:
            return False

    def ist_schwarz(self, fid: int) -> bool:
        return (self._schwarz_global or int(fid) in self._schwarz_fids
                or self._gehalten(int(fid)) or self.blackout())

    # ── Eingaben fuer den Render-Thread ─────────────────────────────────────
    def _universum(self, u):
        if self._universen is not None:
            return self._universen.get(u) if hasattr(self._universen, "get") \
                else self._universen[u]
        try:
            return self._state.universes[u]
        except Exception:
            return None

    def quelle(self, plan: Plan):
        """``(frame, schwarz, gm)`` fuer einen Bildschirm (Render-Thread)."""
        frame, roh = anzeige_frame(self._om, self._universum(plan.universum),
                                   plan.universum)
        gm = 1.0
        if roh and self._om is not None:
            # Rohpuffer: ohne GM -> hier nachziehen (Display-Frame hat ihn).
            try:
                gm = float(getattr(self._om, "grand_master", 1.0))
            except (TypeError, ValueError):
                gm = 1.0
            frame = ziel_blackout_nullen(self._om, frame, plan.universum)
        return frame, self.ist_schwarz(plan.fid), gm

    def audio(self):
        """``(spektrum, pegel)`` fuer den Inhalt „Spektrum“ (Render-Thread).
        ``spektrum=None`` = keine Musik -> der Inhalt laeuft taktgetrieben."""
        if self._audio is not None:
            try:
                return self._audio()
            except Exception:
                return None, 0.0
        return audio_vom_detektor()

    # ── Patch ────────────────────────────────────────────────────────────────
    def renderer(self, fid: int) -> Renderer | None:
        with self._lock:
            return self._renderer.get(int(fid))

    def renderer_liste(self) -> list[Renderer]:
        with self._lock:
            return list(self._renderer.values())

    def fids(self) -> list[int]:
        with self._lock:
            return sorted(self._renderer)

    def aktualisieren(self, fixtures, plaene: dict | None = None) -> None:
        """Bildschirme aus dem Patch uebernehmen (GUI-Thread). ``plaene``
        (fid -> Plan) ersetzt das Bauen aus der Bibliothek (Tests)."""
        neu: dict[int, Plan] = dict(plaene or {})
        for fx in fixtures or ():
            if not BP.ist_bildschirm(fx) or int(fx.fid) in neu:
                continue
            if (getattr(fx, "protocol", "dmx") or "dmx") != "dmx":
                continue
            try:
                neu[int(fx.fid)] = plan_fuer(fx)
            except Exception as e:
                from src.core.diagnose_log import melde_still
                melde_still("vj.plan", e)
        weg: list[Renderer] = []
        start: list[Renderer] = []
        with self._lock:
            for fid in list(self._renderer):
                if fid not in neu:
                    weg.append(self._renderer.pop(fid))
            for fid, plan in neu.items():
                r = self._renderer.get(fid)
                if r is None:
                    r = Renderer(plan, self.quelle, takt=self.takt,
                                 text_masken=self.text_masken, uhr=self._uhr,
                                 fps=self.fps, generation=self.generation,
                                 audio=self.audio, bank=self.bank,
                                 weiss=self.weiss)
                    self._renderer[fid] = r
                    if self.aktiv:
                        start.append(r)
                elif r.plan != plan:
                    r.plan_setzen(plan)
            self._schwarz_fids &= set(neu)
        for r in weg:
            r.stoppen()
        for r in start:
            r.starten()

    def show_wechsel(self) -> int:
        """Neue Show: Generation +1, Text-Cache leeren, alles sofort schwarz."""
        with self._lock:
            self.generation += 1
            gen = self.generation
            self._schwarz_fids.clear()
            self._schwarz_halter.clear()
        self.text_masken.leeren()
        for r in self.renderer_liste():
            r.show_wechsel(gen)
        return gen

    # ── Lebenszyklus ─────────────────────────────────────────────────────────
    def starten(self, halter="fenster") -> None:
        """Renderer laufen lassen (idempotent). ``halter`` = wer sie braucht."""
        with self._lock:
            if self._beendet:
                return
            self._laeufer.add(halter)
        self.aktiv = True
        for r in self.renderer_liste():
            r.starten()

    def haelt_laufen(self, halter) -> bool:
        with self._lock:
            return halter in self._laeufer

    def stoppen(self, timeout: float = 1.0, halter="fenster") -> bool:
        """``halter`` laesst los; die Threads halten erst an, wenn niemand
        mehr sie braucht (``halter=None``: alle loslassen, sofort anhalten)."""
        with self._lock:
            if halter is None:
                self._laeufer.clear()
            else:
                self._laeufer.discard(halter)
            if self._laeufer:
                return True
        self.aktiv = False
        ok = True
        for r in self.renderer_liste():
            ok = r.stoppen(timeout) and ok
        return ok

    def beenden(self, timeout: float = 1.0) -> bool:
        """Renderer anhalten (join) und das Blackout-Abo abmelden."""
        with self._lock:
            self._beendet = True
        ok = self.stoppen(timeout, halter=None)
        om, abo = self._om, self._abo
        if om is not None and abo is not None:
            try:
                om.unsubscribe_blackout(abo)
            except Exception:
                pass
        self._abo = None
        return ok

    def threads_laufen(self) -> bool:
        return any(r.laeuft() for r in self.renderer_liste())

    # ── Anzeige ──────────────────────────────────────────────────────────────
    def anzeige_bild(self, fid: int) -> Bild | None:
        """Das Bild fuers Fenster/die Vorschau: schwarz bei Blackout, Flag
        oder Watchdog (Bild aelter als :data:`WATCHDOG_S`). ``None`` = kein
        Bildschirm mit dieser fid."""
        r = self.renderer(fid)
        if r is None:
            return None
        b = r.letztes()
        jetzt = self._uhr()
        if (b is None or self.ist_schwarz(fid) or jetzt - b.zeit > WATCHDOG_S
                or b.generation != self.generation):
            p = r.plan
            pixel = np.zeros((p.hoehe, p.breite, 3), np.uint8)
            pixel.setflags(write=False)
            return Bild(b.nummer if b else 0, self.generation, jetzt, pixel, True)
        return b
