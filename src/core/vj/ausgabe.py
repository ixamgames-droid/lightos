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


class VjAusgabe:
    def __init__(self, state=None, *, om=None, universen=None, takt=None,
                 uhr: Callable[[], float] | None = None, fps: float = FPS,
                 ist_eingefroren: Callable[[], bool] | None = None):
        self._state = state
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
        self.generation = 0
        self._lock = threading.Lock()
        self._renderer: dict[int, Renderer] = {}
        self._schwarz_global = False
        self._schwarz_fids: set[int] = set()
        self.aktiv = False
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

    def blackout(self) -> bool:
        om = self._om
        if om is None:
            return False
        try:
            f = getattr(om, "_blackout_wirksam", None)
            return bool(f()) if f is not None else bool(getattr(om, "blackout", False))
        except Exception:
            return True                    # im Zweifel dunkel

    def ist_schwarz(self, fid: int) -> bool:
        return (self._schwarz_global or int(fid) in self._schwarz_fids
                or self.blackout())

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
        return frame, self.ist_schwarz(plan.fid), gm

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
                                 fps=self.fps, generation=self.generation)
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
        self.text_masken.leeren()
        for r in self.renderer_liste():
            r.show_wechsel(gen)
        return gen

    # ── Lebenszyklus ─────────────────────────────────────────────────────────
    def starten(self) -> None:
        self.aktiv = True
        for r in self.renderer_liste():
            r.starten()

    def stoppen(self, timeout: float = 1.0) -> bool:
        self.aktiv = False
        ok = True
        for r in self.renderer_liste():
            ok = r.stoppen(timeout) and ok
        return ok

    def beenden(self, timeout: float = 1.0) -> bool:
        """Renderer anhalten (join) und das Blackout-Abo abmelden."""
        ok = self.stoppen(timeout)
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
