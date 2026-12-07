"""CueStack — Führt eine Cueliste aus mit Crossfades."""
from __future__ import annotations
import math
import threading
from typing import Callable, Optional
from .cue import Cue
from .fade_curve import eval_named
from . import show_zeit
from ..debug_log import debug_swallow

TICK = 0.02  # 50 Hz Fade-Update
#: ENG-33: so viele faellige Follow-Schritte holt ein Tick hoechstens nach.
FOLLOW_NACHHOLEN_MAX = 256


def fade_uhr() -> float:
    """Zeitquelle des Fade-Fortschritts (QA-89) — hochaufloesend auf allen Plattformen.

    ``time.monotonic()`` ist unter Windows ``GetTickCount64()`` mit 15,625 ms
    Aufloesung: ein Fade rueckte nur in diesen Schritten vor, und der 44-Hz-
    Ausgang (22,7 ms) sah abwechselnd einen und zwei Schritte — ein ungleich-
    maessiger Verlauf. Eine Cue mit Fade 0 (intern 1 ms) blieb nach GO bis zum
    naechsten Tick dunkel; ``test_ui68_go_ohne_executor`` wartete 10 ms und
    wackelte deshalb unter Windows (vorher 8 von 10 Laeufen rot, 2026-10-08).
    ``time.perf_counter()`` ist dort QueryPerformanceCounter (100 ns), unter
    Linux dieselbe Uhr wie ``monotonic``.

    ⚠️ Nur fuer ``FadeState`` selbst: ``start_time`` und der Fortschritt muessen
    von DERSELBEN Uhr kommen (``perf_counter`` und ``monotonic`` haben
    verschiedene Nullpunkte). Von aussen kommen nur Dauern hinein
    (``shift_clock``), und die sind uhrunabhaengig. Tests ersetzen diese
    Funktion gezielt, statt ``time.monotonic`` prozessweit zu verbiegen.

    ENG-33: liest die gemeinsame Show-Zeit (``show_zeit.jetzt``). Deren
    Standard ist weiter ``perf_counter`` — in der App unveraendert; Aufnahmen
    und Tests setzen eine manuelle Uhr ein und sehen Fades Bild fuer Bild.
    """
    return show_zeit.jetzt()


#: VJ-5: Attribute, die NIE faden, sondern beim Start des Fades auf den
#: Zielwert springen. Ein Clip-Platz ist eine Nummer, kein Pegel: ein Fade
#: von Platz 3 auf 7 riefe sonst 4, 5 und 6 auf. Der Bildschirm-Renderer
#: rastet den Wechsel danach auf den Takt (Fang) und blendet in Beats.
SPRUNG_ATTRIBUTE = frozenset({"vj_clip", "vj_overlay"})


def _springt(attr: str) -> bool:
    return attr.split("#", 1)[0] in SPRUNG_ATTRIBUTE


class FadeState:
    """Laufender Fade zwischen zwei Cue-Zuständen."""

    def __init__(self, from_vals: dict, to_vals: dict,
                 duration: float, delay: float, curve: str = "scurve",
                 attr_delays: dict | None = None,
                 start_time: float | None = None):
        self.from_vals = from_vals    # {fid: {attr: int}}
        self.to_vals = to_vals
        self.duration = max(duration, 0.001)
        self.delay = delay
        self.curve = curve            # F-5: benannter Fade-Verlauf
        # F-6: optionale Pro-Attribut-Verzögerung {fid: {attr: extra_delay_s}};
        # leer = ein gemeinsamer Fortschritt für die ganze Cue (bisheriges Verhalten).
        self.attr_delays = attr_delays or {}
        # QA-89: nicht monotonic (Windows-Raster). ENG-33: ein Follow-GO gibt
        # seinen Faelligkeitszeitpunkt mit, damit der Folge-Fade nicht um das
        # Frame-Raster spaeter beginnt (Follow-Ketten driften sonst).
        self.start_time = fade_uhr() if start_time is None else float(start_time)
        self.done = False
        # Manueller Crossfade: wenn aktiv, treibt manual_pos (0..1) den Uebergang
        # statt der verstrichenen Zeit (Fader scrubbt von Hand).
        self.manual = False
        self.manual_pos = 0.0

    def _progress(self, zeit: float | None = None) -> float:
        """Roher Fortschritt 0..1 (oder -1 = noch in der Delay-Phase).

        ``zeit``: Zeitpunkt auf der Fade-Uhr (Default: jetzt)."""
        if self.manual:
            return max(0.0, min(1.0, self.manual_pos))
        jetzt = fade_uhr() if zeit is None else float(zeit)
        elapsed = jetzt - self.start_time - self.delay
        if elapsed < 0:
            return -1.0
        return min(1.0, elapsed / self.duration)

    def current_values(self, zeit: float | None = None) -> dict[int, dict[str, int]]:
        # ``zeit``: Stand zu diesem Zeitpunkt der Fade-Uhr statt jetzt — der
        # Follow-Nachholer (ENG-33/CDX-62) fragt den Stand zur Faelligkeit ab.
        # F-6: Mit Pro-Attribut-Verzögerungen bekommt jedes Attribut seinen eigenen
        # Fortschritt. Ohne (Normalfall) ODER beim manuellen Scrub gilt der bisherige
        # gemeinsame Fortschritt 1:1 (manueller Crossfade ignoriert Attr-Delays).
        if self.attr_delays and not self.manual:
            return self._blend_per_attr(zeit)
        raw = self._progress(zeit)
        if raw < 0:                       # Delay laeuft noch
            return self.from_vals
        if raw >= 1.0:                    # fertig -> exakt Zielwerte (kurvenunabhaengig)
            self.done = True
            # ★★★ ENG-19: DIESELBE Fassung wie waehrend des Fades, mit t=1.0.
            #
            # Vorher stand hier `{fid: dict(attrs) for fid, attrs in
            # self.to_vals.items()}` — nur die ZIELWERTE. Damit beantworteten die
            # beiden Haelften desselben Uebergangs dieselbe Frage verschieden:
            #
            #   `_blend` (der ganze Fade):  ein im Ziel fehlendes Attribut HAELT
            #                               seinen Wert (`tv = to_f.get(attr, fv)`)
            #   das Ende (t >= 1.0):        es faellt WEG
            #
            # Gemessen an einer Cue 1 (intensity=255, color_r=0) und einer Cue 2,
            # die NUR color_r=255 nennt: intensity steht ueber den ganzen Fade auf
            # 255 und ist bei Fortschritt 1.0 schlagartig verschwunden. Das ist
            # kein Fade, das ist ein Sprung — Review-Checkliste 17 in einer
            # einzigen Methode.
            #
            # ★ Warum HALTEN und nicht "auf den Default fahren", was der
            # Backlog-Eintrag vorschlug: LightOS fuehrt Cues nach LTP
            # ("Cues behalten LTP-Ersatz durch den Programmer",
            # app_state.py:3082). Eine Cue setzt, was sie NENNT; was sie nicht
            # nennt, bleibt stehen. Waere es anders, wuerde eine Cue, die nur die
            # FARBE wechselt, die Intensitaet auf 0 ziehen — ein Blackout mitten
            # in der Show. Gemessen: genau dieser Fall, s. Test.
            #
            # `_blend(1.0)` liefert fuer genannte Attribute exakt den Zielwert
            # (`int(fv + (tv - fv) * 1.0)`), ist also kurvenunabhaengig wie zuvor,
            # und baut frische innere dicts — die Aliasing-Falle von damals bleibt
            # damit geschlossen: `to_vals` ist die `cue.values` des Ziel-Cues
            # (per Referenz), und ein spaeterer In-Place-Merge wuerde die
            # persistente Cue mutieren.
            return self._blend(1.0)
        # F-5: Fade-Verlauf der Cue (Default scurve = bisheriges Smoothstep-Verhalten)
        t = eval_named(self.curve, raw)
        return self._blend(t)

    def _blend_per_attr(self, zeit: float | None = None) -> dict[int, dict[str, int]]:
        """F-6: Blend mit eigener, um ``attr_delays`` verschobener Zeitachse je
        Attribut. ``done`` erst, wenn auch das am längsten verzögerte Attribut fertig
        ist. Attribute ohne Eintrag verhalten sich exakt wie im Normalpfad."""
        jetzt = fade_uhr() if zeit is None else float(zeit)
        base = jetzt - self.start_time - self.delay
        max_extra = 0.0
        result: dict[int, dict[str, int]] = {}
        all_fids = set(self.from_vals) | set(self.to_vals)
        for fid in all_fids:
            from_f = self.from_vals.get(fid, {})
            to_f = self.to_vals.get(fid, {})
            delays_f = self.attr_delays.get(fid, {})
            merged = {}
            for attr in set(from_f) | set(to_f):
                fv = from_f.get(attr, 0)
                tv = to_f.get(attr, fv)
                extra = delays_f.get(attr, 0.0)
                if extra > max_extra:
                    max_extra = extra
                e = base - extra
                if e < 0:                 # dieses Attribut noch in seiner Verzögerung
                    merged[attr] = fv
                elif e >= self.duration or _springt(attr):  # fertig/Sprung -> Ziel
                    merged[attr] = tv
                else:
                    t = eval_named(self.curve, e / self.duration)
                    merged[attr] = int(fv + (tv - fv) * t)
            result[fid] = merged
        if base - max_extra >= self.duration:
            self.done = True
        return result

    def _blend(self, t: float) -> dict[int, dict[str, int]]:
        result: dict[int, dict[str, int]] = {}
        all_fids = set(self.from_vals) | set(self.to_vals)
        for fid in all_fids:
            from_f = self.from_vals.get(fid, {})
            to_f = self.to_vals.get(fid, {})
            all_attrs = set(from_f) | set(to_f)
            merged = {}
            for attr in all_attrs:
                fv = from_f.get(attr, 0)
                tv = to_f.get(attr, fv)
                if _springt(attr):
                    # Beim manuellen Crossfade auf Position 0 noch der Ausgang.
                    merged[attr] = tv if (t > 0 or not self.manual) else fv
                    continue
                merged[attr] = int(fv + (tv - fv) * t)
            result[fid] = merged
        return result


class CueStack:
    # F-7: Ablauf-Modi am Ende der Liste.
    #   single   = am Ende stehen bleiben
    #   loop     = wieder bei Cue 1 beginnen
    #   bounce / pingpong = am Ende umkehren (… 3 → 2 → 1 → 2 → 3 …)
    MODES = ("single", "loop", "bounce", "pingpong")

    def __init__(self, name: str = "Neue Cueliste"):
        self.name = name
        self.cues: list[Cue] = []
        self.mode: str = "single"
        # Beat-Sync: statt der Zeit-`follow` der Cues schaltet der BPM-Manager die
        # aktive Cueliste alle ``beats_per_cue`` Beats eine Cue weiter (taktgenau
        # zur Musik). Treiber: BPMManager._emit_beat() → on_beat(). Default aus →
        # Alt-Shows verhalten sich unverändert (rein zeitbasiert).
        self.beat_sync: bool = False
        self.beats_per_cue: int = 4
        # BPM-29: Taktquelle der Beat-Sync. "" = globale BPM (BPMManager treibt
        # on_beat, bisheriges Verhalten); "A".."D" bzw. ein anderer Bus-Name =
        # dieser Tempo-Bus treibt on_beat ueber on_bus_position() (Render-Thread,
        # nach advance_frame). Der BPMManager laesst bus-gekoppelte Listen aus.
        self.tempo_bus: str = ""
        self._bus_letzter_beat: int | None = None
        self._bus_anker_id: str = ""     # Bus, auf dem _bus_letzter_beat gilt
        self._beat_count: int = 0
        self._dir: int = 1                # Laufrichtung für bounce/pingpong
        self._current_idx = -1
        self._fade: FadeState | None = None
        # _own_output = nur diese Cueliste (Fade/gehaltene Cue);
        # _output = sichtbares Ergebnis inkl. gemischter Sub-Cueliste (F-16).
        self._own_output: dict[int, dict[str, int]] = {}
        self._output: dict[int, dict[str, int]] = {}
        self._manual_target: int = -1     # Zielzeile eines laufenden manuellen Crossfades
        # A3D-16: zusaetzlich die Ziel-Cue als OBJEKT-Referenz (Identitaets-Anker).
        # Der reine Index verschiebt sich bei Live-Insert/-Remove waehrend des
        # Scrubs (bleibt in-bounds, zeigt aber auf eine ANDERE Cue) -> ein Commit
        # gegen den Index wuerde die falsche Cue aktivieren. Ueber die Referenz
        # wird der Index bei jeder Mutation identitaets-treu nachgefuehrt bzw. der
        # Fade verworfen, wenn die Ziel-Cue entfernt wurde.
        self._manual_target_cue: "Cue | None" = None
        self._manual_dir: int = 1
        self._lock = threading.Lock()
        # ENG-33: Follow-Cue = Faelligkeit auf der Show-Uhr (``fade_uhr``), im
        # Render-Takt (``tick``) geprueft — statt eines Timer-Threads. Grund:
        # (1) Bild-fuer-Bild-Render und Tests mit manueller Uhr sehen Follows;
        # (2) Licht macht ohnehin nur eine getickte Liste (Executor, s.
        #     cueliste_ziel.py) — der Follow laeuft jetzt im selben Takt wie
        #     ihr Fade, statt in einem fremden Thread;
        # (3) Freeze haelt den Follow mit an (kein Tick), ``shift_clock``
        #     schiebt die Faelligkeit — vorher feuerte der Timer mitten im Freeze.
        # Genauigkeit: der Folge-Fade startet rueckdatiert auf die Faelligkeit,
        # das Frame-Raster (22,7 ms) geht also nicht in den Fade ein.
        self._follow_faellig: float | None = None
        self._on_cue_change: list = []        # callbacks(idx, cue)
        self._on_output_change: list = []     # callbacks(output_dict)
        # F-16: Sequence-in-Sequence. _resolve_sub(idx)->CueStack|None wird von
        # AppState injiziert; _active_sub ist die aktuell mitlaufende Sub-Cueliste;
        # _rendering bricht Zyklen (A→B→A) deadlockfrei (Check VOR dem Lock).
        self._resolve_sub: Optional[Callable[[int], "CueStack | None"]] = None
        self._active_sub: "CueStack | None" = None
        self._rendering: bool = False

    # ── Kompatibilität: loop ⇄ mode ────────────────────────────────────────────
    @property
    def loop(self) -> bool:
        """Rückwärtskompatibel: True, sobald NICHT 'single' (UI-Checkbox)."""
        return self.mode != "single"

    @loop.setter
    def loop(self, value: bool):
        # Bounce/Ping-Pong nicht überschreiben, wenn nur die alte Checkbox umschaltet.
        if value:
            if self.mode == "single":
                self.mode = "loop"
        else:
            self.mode = "single"

    # ── Navigation ────────────────────────────────────────────────────────────

    def go(self):
        with self._lock:
            self._go_locked()

    def _go_locked(self, start_time: float | None = None):
        """GO-Logik; Aufrufer haelt ``_lock``. ``start_time``: Follow-GO (ENG-33)."""
        self._cancel_follow()
        if not self.cues:
            return
        n = len(self.cues)
        if self._current_idx < 0:
            self._dir = 1
            self._fade_to(0, start_time=start_time)            # erster GO -> Cue 1
            return
        if self.mode in ("bounce", "pingpong") and n >= 2:
            next_idx = self._current_idx + self._dir
            if next_idx >= n:           # am Ende umkehren (ohne Endpunkt-Wiederholung)
                self._dir = -1
                next_idx = self._current_idx - 1
            elif next_idx < 0:          # am Anfang umkehren
                self._dir = 1
                next_idx = self._current_idx + 1
        else:                            # single / loop
            next_idx = self._current_idx + 1
            if next_idx >= n:
                if self.mode == "loop":
                    next_idx = 0
                else:
                    return               # single: am Ende stehen bleiben
        self._fade_to(next_idx, start_time=start_time)

    def back(self):
        with self._lock:
            self._cancel_follow()
            if not self.cues or self._current_idx <= 0:
                return
            self._fade_to(self._current_idx - 1, use_fade_out=True)

    def go_to(self, number: float):
        with self._lock:
            for i, cue in enumerate(self.cues):
                if abs(cue.number - number) < 0.001:
                    self._fade_to(i)
                    return

    def on_beat(self):
        """Vom BPMManager pro Beat aufgerufen. Schaltet bei aktiver Beat-Sync und
        laufender Cueliste alle ``beats_per_cue`` Beats eine Cue weiter (taktgenau).
        No-op, wenn Beat-Sync aus ist oder die Liste nicht läuft."""
        if not self.beat_sync:
            return
        with self._lock:
            if self._current_idx < 0 or not self.cues:
                return
            per = max(1, int(self.beats_per_cue or 1))
            self._beat_count += 1
            if self._beat_count < per:
                return
            self._beat_count = 0
        self.go()   # eigener Lock — daher außerhalb des with aufrufen

    @staticmethod
    def normalisiere_tempo_bus(bus_id) -> str:
        """BPM-29: ``""``/``None``/``"global"``/``"default"`` → ``""`` (globale
        BPM), sonst der getrimmte Bus-Name (z. B. ``"A"``)."""
        if not isinstance(bus_id, str):
            return ""
        bid = bus_id.strip()
        if bid.lower() in ("", "global", "default"):
            return ""
        return bid

    #: Mehr ganze Beats pro Frame gelten als Sprung (Bus neu gesetzt), nicht
    #: als verpasste Beats — sonst schaltete die Liste mehrere Cues auf einmal.
    MAX_BUS_BEATS_PRO_FRAME = 4

    def on_bus_position(self, position: float) -> int:
        """BPM-29: vom Render-Thread pro Frame mit der Position des gekoppelten
        Tempo-Busses aufgerufen. Jeder ueberschrittene ganze Beat → ein
        :meth:`on_beat`. Rueckwaertssprung (Bus-Reset) oder grosser Sprung
        setzt nur den Anker neu. Liefert die Zahl der ausgeloesten Beats."""
        try:
            ganz = int(position // 1)
        except (TypeError, ValueError):
            return 0
        # Anker gilt nur fuer den Bus, auf dem er gesetzt wurde: nach einem
        # Wechsel (A -> B, global -> A) zaehlt die Differenz zweier fremder
        # Positionen nicht als Beats — erst neu ankern.
        if self._bus_anker_id != self.tempo_bus:
            self._bus_anker_id = self.tempo_bus
            self._bus_letzter_beat = None
        letzter = self._bus_letzter_beat
        self._bus_letzter_beat = ganz
        if letzter is None or not self.beat_sync or not self.tempo_bus:
            return 0
        delta = ganz - letzter
        if delta <= 0 or delta > self.MAX_BUS_BEATS_PRO_FRAME:
            return 0
        for _ in range(delta):
            self.on_beat()
        return delta

    def _peek_next(self) -> tuple[int | None, int]:
        """Liefert (naechster_index, neue_richtung) wie ein GO ihn waehlen wuerde,
        OHNE den Zustand zu aendern. (None, dir) wenn es kein Weiter gibt
        (single am Ende). Wird vom manuellen Crossfade genutzt."""
        n = len(self.cues)
        if n == 0:
            return None, self._dir
        if self._current_idx < 0:
            return 0, 1
        if self.mode in ("bounce", "pingpong") and n >= 2:
            nxt = self._current_idx + self._dir
            if nxt >= n:
                return self._current_idx - 1, -1
            if nxt < 0:
                return self._current_idx + 1, 1
            return nxt, self._dir
        nxt = self._current_idx + 1
        if nxt >= n:
            if self.mode == "loop":
                return 0, 1
            return None, self._dir
        return nxt, self._dir

    def peek_next(self) -> tuple[int | None, int]:
        """Public read-only: (naechster_index, richtung) wie ein GO ihn waehlen
        wuerde — fuer UI-Vorschauen (loop/bounce/pingpong-korrekt statt naivem
        idx+1)."""
        with self._lock:
            return self._peek_next()

    def manual_crossfade(self, pos: float) -> bool:
        """Manueller Crossfade: pos 0..1 scrubbt den Uebergang von der aktiven
        zur naechsten Cue von Hand (Fader). Bei pos>=1.0 wird der Uebergang
        uebernommen (Zielcue wird aktiv) und True zurueckgegeben — die UI sollte
        ihren Fader dann auf 0 zuruecksetzen, um den naechsten Schritt zu armieren.
        """
        pos = max(0.0, min(1.0, pos))
        committed = False
        commit_cb = None
        with self._lock:
            if not self.cues:
                return False
            # Manuellen Fade armieren, sobald der Fader 0 verlaesst.
            if self._fade is None or not self._fade.manual:
                if pos <= 0.0:
                    return False
                nxt, d = self._peek_next()
                if nxt is None:
                    return False
                self._cancel_follow()
                self._manual_target = nxt
                self._manual_target_cue = self.cues[nxt]
                self._manual_dir = d
                self._fade = FadeState(dict(self._own_output),
                                       self.cues[nxt].values, 1.0, 0.0)
                self._fade.manual = True
            if pos >= 1.0:
                # F4/A3D-16: Ziel-Cue per IDENTITAET aufloesen statt den evtl.
                # waehrend des Scrubs verschobenen Index blind zu uebernehmen.
                # Wurde die Ziel-Cue entfernt (oder ist sonst nicht mehr auffindbar),
                # den Fade sauber verwerfen statt die falsche/ungueltige Cue zu
                # aktivieren.
                target_idx = None
                if self._manual_target_cue is not None:
                    target_idx = next(
                        (i for i, c in enumerate(self.cues)
                         if c is self._manual_target_cue), None)
                if target_idx is None:
                    self._fade = None
                    self._manual_target = -1
                    self._manual_target_cue = None
                else:
                    # Uebernehmen: Zielcue wird aktiv, manueller Fade beendet.
                    self._dir = self._manual_dir
                    self._current_idx = target_idx
                    self._manual_target = target_idx
                    self._own_output = dict(self._fade.to_vals)
                    self._output = dict(self._own_output)
                    self._fade = None
                    self._manual_target_cue = None
                    committed = True
                    commit_cb = (self._current_idx, self.cues[self._current_idx])
            else:
                self._fade.manual_pos = pos
                self._own_output = self._fade.current_values()
                self._output = dict(self._own_output)
        self._emit_output()
        if committed and commit_cb is not None:
            for cb in self._on_cue_change:
                try:
                    cb(*commit_cb)
                except Exception as e:
                    debug_swallow("cue_stack.cue_cb", e)
        return committed

    def shift_clock(self, seconds: float, _gesehen: set | None = None) -> None:
        """Laufenden Cue-Fade um ``seconds`` weiterschieben (Freeze-Auftauen).

        ``FadeState`` misst seinen Fortschritt gegen ``fade_uhr()`` (QA-89;
        ``seconds`` ist eine Dauer und damit uhrunabhaengig); ohne
        das Verschieben waere ein 3-Sekunden-Fade nach einem 10-Sekunden-Freeze
        beim Auftauen sofort fertig, statt dort weiterzumachen, wo er stand.
        Ein von Hand gescrubbter Fade (``manual``) haengt an der Faderposition,
        nicht an der Zeit — der bleibt unangetastet. Verschachtelte Stacks
        (``_active_sub``) werden mitgenommen.

        ENG-33: ``_gesehen`` (Menge von ``id``) sorgt dafuer, dass jede Liste
        nur EINMAL geschoben wird — auch wenn sie auf zwei Executoren liegt
        oder zugleich Unter-Cueliste ist (und bricht Sub-Zyklen ab). Fade und
        Follow-Faelligkeit werden unter dem Lock geschoben: der Ausgabe-Thread
        kann die Faelligkeit im ``tick`` gleichzeitig verbrauchen.
        """
        if _gesehen is None:
            _gesehen = set()
        if id(self) in _gesehen:
            return
        _gesehen.add(id(self))
        with self._lock:
            fade = getattr(self, "_fade", None)
            if fade is not None and not getattr(fade, "manual", False):
                fade.start_time += float(seconds)
            # ENG-33: die Follow-Faelligkeit laeuft auf derselben Uhr mit.
            if self._follow_faellig is not None:
                self._follow_faellig += float(seconds)
            sub = getattr(self, "_active_sub", None)
        if sub is not None:
            sub.shift_clock(seconds, _gesehen)

    def stop(self):
        sub = None
        with self._lock:
            self._cancel_follow()
            self._fade = None
            self._own_output = {}
            self._output = {}
            self._current_idx = -1
            self._dir = 1
            self._manual_target = -1
            self._manual_target_cue = None
            sub = self._active_sub        # F-16: mitlaufende Sub-Cueliste mit stoppen
            self._active_sub = None
        if sub is not None:
            sub.stop()
        self._emit_output()

    @property
    def current_cue(self) -> Cue | None:
        if 0 <= self._current_idx < len(self.cues):
            return self.cues[self._current_idx]
        return None

    @property
    def current_index(self) -> int:
        return self._current_idx

    # ── Cue-Verwaltung ────────────────────────────────────────────────────────

    def _active_cue_obj(self) -> "Cue | None":
        """Die aktuell aktive Cue als OBJEKT (oder None), fuer identitaets-
        basiertes Nachfuehren ueber eine Cues-Mutation hinweg."""
        if 0 <= self._current_idx < len(self.cues):
            return self.cues[self._current_idx]
        return None

    def _reindex_after_mutation(self, active_cue: "Cue | None"):
        """Nach jeder Mutation von ``self.cues`` (add/remove/sort) den laufenden
        Zustand konsistent halten: ``_current_idx`` der zuvor aktiven Cue per
        IDENTITAET nachfuehren (Cue ist ein value-eq dataclass -> ``.index()``
        traefe die falsche gleichwertige Cue), sonst in den gueltigen Bereich
        clampen. Stale ``_manual_target`` eines laufenden manuellen Crossfades
        entschaerfen. Behebt IndexError in go/back/manual_crossfade nach Live-
        Loeschen und die falsche Playback-Position nach Live-Insert."""
        n = len(self.cues)
        if active_cue is not None:
            idx = next((i for i, c in enumerate(self.cues) if c is active_cue), None)
            self._current_idx = idx if idx is not None else min(self._current_idx, n - 1)
        else:
            self._current_idx = min(self._current_idx, n - 1)
        if self._current_idx < 0:
            self._current_idx = -1
        # A3D-16: einen laufenden manuellen Crossfade identitaets-treu nachfuehren
        # (nicht nur bounds-klemmen) -- sonst zeigt der in-bounds gebliebene Index
        # nach einem Insert/Remove auf die falsche Cue.
        if self._manual_target_cue is not None:
            midx = next((i for i, c in enumerate(self.cues)
                         if c is self._manual_target_cue), None)
            if midx is None:
                self._manual_target = -1
                self._manual_target_cue = None
            else:
                self._manual_target = midx
        elif not (0 <= self._manual_target < n):
            self._manual_target = -1

    def add_cue(self, cue: Cue):
        with self._lock:
            active = self._active_cue_obj()
            self.cues.append(cue)
            self.cues.sort(key=lambda c: c.number)
            self._reindex_after_mutation(active)

    def remove_cue(self, number: float):
        with self._lock:
            active = self._active_cue_obj()
            self.cues = [c for c in self.cues if abs(c.number - number) > 0.001]
            self._reindex_after_mutation(active)

    def update_cue(self, cue: Cue):
        with self._lock:
            for i, c in enumerate(self.cues):
                if abs(c.number - cue.number) < 0.001:
                    # Gleiche Nummer -> Position in der sortierten Liste unveraendert,
                    # _current_idx bleibt gueltig (zeigt auf dieselbe Zeile).
                    # A3D-16: ersetzt die In-Place-Bearbeitung die Ziel-Cue eines
                    # laufenden manuellen Crossfades, den Identitaets-Anker mitziehen
                    # (sonst verwirft die naechste Mutation den Fade faelschlich) UND
                    # die Fade-Zielwerte auffrischen: _fade.to_vals haelt die alten
                    # cue.values by-ref (Arm-Snapshot); ohne Auffrischen zeigten
                    # Live-Scrub UND Commit sonst die VERALTETEN Werte, obwohl der
                    # Anker bereits die neue Cue trifft (Review-Fund A3D-16).
                    if self._manual_target_cue is c:
                        self._manual_target_cue = cue
                        if self._fade is not None and self._fade.manual:
                            self._fade.to_vals = cue.values
                    self.cues[i] = cue
                    return
        # Neue Nummer -> einsortieren. add_cue nimmt selbst den (nicht-reentranten)
        # Lock, daher AUSSERHALB des with-Blocks aufrufen.
        self.add_cue(cue)

    def renumber_cue(self, cue: Cue, new_number: float):
        """ENG-13: Die Nummer EINER bereits eingelisteten Cue aendern und die Liste
        konsistent neu sortieren. MUSS ueber diese API laufen — ``cue.number`` von
        aussen setzen + ``cues.sort()`` (wie der Playback-Editor es frueher tat) umging
        die einzige konsistenz-wahrende Stelle: nur ``_reindex_after_mutation`` fuehrt
        ``_current_idx``/``_manual_target`` einer LAUFENDEN Cueliste identitaets-treu
        nach (sonst zeigt der Index nach dem Re-Sort auf die falsche Cue -> Replay/Skip),
        und das ``_lock`` serialisiert die Mutation gegen den Engine-Tick-Thread."""
        try:
            num = round(float(new_number), 3)
        except (TypeError, ValueError):
            return
        # NaN/inf wuerde die Sortierung undefiniert machen (und ist ueber go_to eh nie
        # erreichbar) -> verwerfen statt die Liste zu korrumpieren.
        if not math.isfinite(num):
            return
        with self._lock:
            active = self._active_cue_obj()
            cue.number = num
            self.cues.sort(key=lambda c: c.number)
            self._reindex_after_mutation(active)

    # ── Tick (wird von Engine-Timer aufgerufen) ───────────────────────────────

    def tick(self) -> dict[int, dict[str, int]] | None:
        """Gibt aktuellen Output zurück oder None wenn weder Fade noch Sub läuft.

        F-16: Eine per ``sub_stack_ref`` referenzierte Sub-Cueliste der aktiven Cue
        wird hier gestartet, mitgetickt und in den Output gemischt. ``_rendering``
        bricht Zyklen (A→B→A) VOR dem Lock ab — ``get_output()`` nimmt keinen Lock,
        daher kein Deadlock auf der eigenen, nicht-reentranten ``_lock``."""
        if self._rendering:
            return self.get_output() or None
        self._rendering = True
        try:
            old_sub = None
            with self._lock:
                # ENG-33: faelliger Follow — VOR dem Fade-Schritt, damit derselbe
                # Tick schon den (rueckdatierten) Folge-Fade ausgibt.
                if self._follow_faellig is not None:
                    self._follow_nachholen(fade_uhr())
                # WICHTIG: VOR dem Abräumen merken — sonst unterbleibt auf dem
                # Abschluss-Tick eines Fades der finale Emit/Return (alter Kontrakt:
                # der Tick, der den Fade beendet, liefert noch die Zielwerte).
                fade_active = self._fade is not None
                if self._fade is not None:
                    self._own_output = self._fade.current_values()
                    if self._fade.done:
                        self._fade = None
                # gewünschte Sub-Cueliste = sub_stack_ref der aktiven Cue
                desired = None
                if 0 <= self._current_idx < len(self.cues) and self._resolve_sub:
                    ref = getattr(self.cues[self._current_idx], "sub_stack_ref", None)
                    if ref is not None:
                        cand = self._resolve_sub(ref)
                        if cand is not None and cand is not self:
                            desired = cand
                if desired is not self._active_sub:
                    old_sub = self._active_sub
                    self._active_sub = desired
                sub = self._active_sub
            # Ausserhalb des Locks: alte Sub stoppen, neue treiben + mischen.
            if old_sub is not None and old_sub is not sub:
                old_sub.stop()
            sub_out = None
            if sub is not None:
                if sub.current_index < 0:
                    sub.go()              # beim Erreichen der Cue erstmals starten
                sub.tick()
                sub_out = sub.get_output()
            with self._lock:
                merged = dict(self._own_output)
                if sub_out:               # F-16: Sub mischt sich oben drauf (LTP)
                    for fid, attrs in sub_out.items():
                        # NEUES inneres dict bauen statt setdefault(...).update():
                        # _own_output[fid] kann das mit cue.values geteilte dict
                        # sein (FadeState.current_values liefert to_vals by-ref),
                        # ein .update() daran wuerde die gespeicherte Cue mutieren.
                        base = merged.get(fid)
                        merged[fid] = {**base, **attrs} if base else dict(attrs)
                self._output = merged
                active = fade_active or (sub is not None)
                out = dict(self._output)
        finally:
            self._rendering = False
        if not active:
            return None
        self._emit_output()
        return out

    def get_output(self) -> dict[int, dict[str, int]]:
        return dict(self._output)

    # ── Internes ──────────────────────────────────────────────────────────────

    def _fade_to(self, idx: int, use_fade_out: bool = False,
                 start_time: float | None = None):
        # ENG-33: jeder neue Fade (auch ``go_to``) verwirft einen wartenden
        # Follow der alten Cue; die neue Cue armiert unten ihren eigenen.
        self._cancel_follow()
        cue = self.cues[idx]
        # Fade startet vom EIGENEN Stand (ohne Sub-Cueliste), damit Sub-Kanäle beim
        # Cue-Wechsel nicht nachhängen; ohne Sub ist _own_output == _output.
        from_vals = dict(self._own_output)
        # ENG-01: Richtung wählt Fade-Zeit, Cue-Delay-Basis UND die Pro-Attribut-
        # Delays symmetrisch — GO nutzt fade_in/delay_in/attr_delays, BACK (Fade-Out)
        # nutzt fade_out/delay_out/attr_delays_out. (Vorher nahm der Back-Fade immer
        # delay_in als Basis und die In-Attr-Delays — die Out-Seite griff nie.)
        if use_fade_out:
            fade_time = cue.fade_out
            base_delay = cue.delay_out
            attr_delays = getattr(cue, "attr_delays_out", None)
        else:
            fade_time = cue.fade_in
            base_delay = cue.delay_in
            attr_delays = getattr(cue, "attr_delays", None)
        self._fade = FadeState(
            from_vals, cue.values, fade_time, base_delay,
            getattr(cue, "fade_curve", "scurve"),
            attr_delays,
            start_time=start_time,
        )
        self._current_idx = idx
        # A3D-16: ein programmatischer GO/BACK bricht einen evtl. armierten
        # manuellen Crossfade ab -> Ziel-Anker verwerfen (Fader-Scrub hinfaellig).
        self._manual_target = -1
        self._manual_target_cue = None
        self._beat_count = 0          # Beat-Sync zählt ab dieser Cue neu
        for cb in self._on_cue_change:
            try:
                cb(idx, cue)
            except Exception as e:
                debug_swallow("cue_stack.cue_cb", e)
        # Bei Beat-Sync treibt der BPM-Manager (on_beat) das Weiterschalten —
        # dann keinen Zeit-Follow armieren. ENG-33: Faelligkeit ab Fade-Start
        # (wie vorher der Timer ab GO), geprueft in ``tick``.
        if not self.beat_sync and cue.follow is not None and cue.follow >= 0:
            self._follow_faellig = (self._fade.start_time
                                    + cue.follow + fade_time)

    def _cancel_follow(self):
        self._follow_faellig = None

    def _follow_nachholen(self, jetzt: float) -> None:
        """Faellige Follows schalten (Aufrufer haelt ``_lock``; ENG-33).

        Jeder Folge-Fade startet rueckdatiert auf seine Faelligkeit (kein
        Drift durch das Frame-Raster). Lag der Ausgabe-Thread laenger still
        (Freeze einer anderen Liste, blockierender Serial-Write, GC), werden
        alle inzwischen faelligen Schritte HIER in einem Zug nachgeholt — die
        Liste steht danach direkt auf der richtigen Cue, statt die Kette Bild
        fuer Bild (je Cue ein Bild auf vollem Wert) durchzuflackern. Was so
        nicht aufholbar ist (Follow+Fade ~0 oder mehr als
        ``FOLLOW_NACHHOLEN_MAX`` Schritte), setzt ab ``jetzt`` neu an.
        """
        faellig = self._follow_faellig
        schritte = 0
        while faellig is not None and jetzt >= faellig:
            self._follow_faellig = None
            # Der Folge-Fade startet vom Stand des alten ZUR FAELLIGKEIT — auch
            # wenn seit dem letzten Tick kein Bild gerechnet wurde. CDX-62: nicht
            # zum jetzigen Zeitpunkt abfragen; mit Eingangs-/Attribut-Delay laeuft
            # der alte Fade bei der Faelligkeit noch, und der rueckdatierte
            # Folge-Fade begaenne sonst von einem Wert, der damals noch gar nicht
            # erreicht war (Ausgabe hinge an ausgelassenen Bildern).
            if self._fade is not None:
                self._own_output = self._fade.current_values(faellig)
            self._go_locked(start_time=faellig)
            schritte += 1
            neu = self._follow_faellig
            if neu is None:
                return
            if neu <= faellig or schritte >= FOLLOW_NACHHOLEN_MAX:
                if jetzt >= neu and self._fade is not None:
                    # nicht weiter aufholbar: ab jetzt neu ansetzen
                    abstand = neu - self._fade.start_time
                    self._fade.start_time = jetzt
                    self._follow_faellig = jetzt + abstand
                return
            faellig = neu

    def _emit_output(self):
        for cb in self._on_output_change:
            try:
                cb(self._output)
            except Exception as e:
                debug_swallow("cue_stack.output_cb", e)

    def subscribe_cue(self, cb):
        self._on_cue_change.append(cb)

    def subscribe_output(self, cb):
        self._on_output_change.append(cb)

    def set_sub_stack_resolver(self, fn):
        """F-16: Funktion idx→CueStack|None setzen, mit der ``sub_stack_ref`` einer
        Cue zur Laufzeit aufgelöst wird (von AppState injiziert). None = keine Subs."""
        self._resolve_sub = fn

    # ── Serialisierung ────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        d = {
            "name": self.name,
            "mode": self.mode,
            "loop": self.loop,          # Rückwärtskompatibel für alte Leser
            "beat_sync": self.beat_sync,
            "beats_per_cue": self.beats_per_cue,
            "cues": [c.to_dict() for c in self.cues],
        }
        if self.tempo_bus:              # BPM-29: global = Feld fehlt (Alt-Format)
            d["tempo_bus"] = self.tempo_bus
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CueStack":
        stack = cls(d.get("name", "Cueliste"))
        mode = d.get("mode")
        if mode in cls.MODES:
            stack.mode = mode
        else:                            # Alt-Shows: nur "loop"-Bool
            stack.mode = "loop" if d.get("loop", False) else "single"
        stack.beat_sync = bool(d.get("beat_sync", False))
        try:
            stack.beats_per_cue = max(1, int(d.get("beats_per_cue", 4)))
        except (TypeError, ValueError):
            stack.beats_per_cue = 4
        stack.tempo_bus = cls.normalisiere_tempo_bus(d.get("tempo_bus", ""))
        for cd in d.get("cues", []):
            stack.add_cue(Cue.from_dict(cd))
        return stack


def treibe_bus_cuelisten(stacks, tempo_bus_manager) -> None:
    """BPM-29: bus-gekoppelte, taktgebundene Cuelisten aus ihrem Tempo-Bus
    weiterschalten. Einmal pro Frame vom Render-Thread NACH
    ``TempoBusManager.advance_frame`` (alle Listen sehen dieselbe Position).
    Listen mit ``tempo_bus == ""`` treibt weiter der BPMManager."""
    for stack in list(stacks or []):
        bid = getattr(stack, "tempo_bus", "")
        if not bid:
            # Global: alten Bus-Anker verwerfen, damit ein spaeteres Zurueck-
            # koppeln nicht gegen eine veraltete Position zaehlt.
            if getattr(stack, "_bus_letzter_beat", None) is not None:
                stack._bus_letzter_beat = None
            continue
        try:
            bus = tempo_bus_manager.bus_for_effect(bid)
            if bus is not None:
                stack.on_bus_position(bus.position())
        except Exception as exc:
            print(f"[CueStack] tempo-bus beat error: {exc}")
