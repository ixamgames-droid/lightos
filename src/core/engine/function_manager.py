"""FunctionManager singleton — owns all Functions and drives their tick loop."""
from __future__ import annotations
import threading
from typing import TYPE_CHECKING
from .function import Function, FunctionType, _alloc_id, bump_next_id
from .patch_index import PatchListe
from .scene import Scene
from .chaser import Chaser
from .collection import Collection
from .show_engine import Show
from .sequence import Sequence
from .audio_func import AudioFunction
from .effect_func import LayeredEffect
from .carousel import Carousel
from .efx import EfxInstance, MODIFY_BEWEGUNG_ARTEN
from .rgb_matrix import RgbMatrixInstance
from .modify import (ModifySammler, ist_modify, modify_posten,
                     normalize_channels, normalize_mode, normalize_strength,
                     posten_anwenden, setze_sammler)
from . import wer_gewinnt

if TYPE_CHECKING:
    from src.core.dmx.universe import Universe
    from src.core.database.models import PatchedFixture


class FunctionManager:
    """
    Singleton that holds all QLC+ Function objects.
    tick() is called every frame by the OutputManager callback.
    """

    def __init__(self):
        self._functions: dict[int, Function] = {}
        self._running_ids: set[int] = set()
        # Schuetzt _running_ids/_start_order. start()/stop() laufen aus dem MIDI-/
        # OSC-Thread, tick() aus dem Output-Thread — ohne Lock drohte beim Bilden
        # der Tick-Reihenfolge "set/list changed size during iteration". RLock,
        # weil stop_all() ueber stop() reentrant ist.
        self._lock = threading.RLock()
        # Start-Reihenfolge laufender Funktionen (zuletzt gestartete am Ende) —
        # fuer active_function() / Aktiv-Effekt-Master (Block B).
        self._start_order: list[int] = []
        # Cache der Dim-Adressen je Universum fuer die Per-Effekt-Intensitaet.
        # An die Identitaet des patch_cache gebunden (Re-Patch => Neuaufbau).
        self._dim_map_cache: dict[int, frozenset[int]] | None = None
        self._dim_map_key: int = -1
        # ENG-30: die Patch-Liste mit fid-Tabelle, die ``write`` bekommt.
        self._patch_liste: PatchListe | None = None
        # ENG-35 Schritt 4: „wer gewinnt“ — Protokoll nur, solange eine Anzeige
        # es angefordert hat (Zaehler). 0 = aus, der Takt bleibt wie bisher.
        self._wg_zaehler = 0
        self._wg_protokoll: wer_gewinnt.SchreibProtokoll | None = None
        self._wg_oben: dict | None = None

    # ── CRUD ──────────────────────────────────────────────────────────────────

    def add(self, f: Function) -> Function:
        self._functions[f.id] = f
        # Zentrale Benachrichtigung: jede neu erstellte Funktion (Scene, Chaser,
        # Matrix, EFX, …) erscheint sofort in allen Listen/Auswahlfeldern
        # (Abschnitt 1). from_dict() umgeht add() bewusst (Bulk-Load → SHOW_LOADED),
        # daher kein Event-Spam beim Show-Laden.
        self._notify_functions_changed({"id": f.id})
        if getattr(f, "is_vj_clip", False):
            self._vj_bank_melden()
        return f

    def remove(self, fid: int):
        self.stop(fid)
        f = self._functions.pop(fid, None)
        self._notify_functions_changed({"id": fid, "removed": True})
        if getattr(f, "is_vj_clip", False):
            self._vj_bank_melden()

    def _vj_bank_melden(self) -> None:
        """VJ-5 Nachbesserung: ein Bildschirm-Clip kam dazu oder fiel weg —
        der Renderer bekommt einen neuen Bank-Stand. Sonst spielte ein
        geloeschter Clip auf seinem Platz weiter (der Stand haelt Kopien).
        Nur fuer den FunctionManager des schon gebauten AppState; legt nie
        einen an."""
        try:
            from src.core import app_state as _as
            st = getattr(_as, "_state", None)
            if st is None or getattr(st, "function_manager", None) is not self:
                return
            from src.core.vj import clipbank
            clipbank.melden(st)
        except Exception as e:
            from src.core.diagnose_log import melde_still
            melde_still("vj.clipbank", e)

    @staticmethod
    def _notify_functions_changed(data=None):
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.FUNCTION_CHANGED, data)
        except Exception:
            pass

    def get(self, fid: int) -> Function | None:
        return self._functions.get(fid)

    def all(self) -> list[Function]:
        return list(self._functions.values())

    def by_type(self, ftype: FunctionType) -> list[Function]:
        return [f for f in self._functions.values() if f.function_type == ftype]

    # ── Factory helpers ───────────────────────────────────────────────────────

    def new_scene(self, name: str = "Neue Szene") -> Scene:
        f = Scene(name)
        return self.add(f)

    def new_chaser(self, name: str = "Neuer Chaser") -> Chaser:
        f = Chaser(name)
        return self.add(f)

    def new_collection(self, name: str = "Neue Collection") -> Collection:
        f = Collection(name)
        return self.add(f)

    def new_show(self, name: str = "Neue Show") -> Show:
        f = Show(name)
        return self.add(f)

    def new_sequence(self, name: str = "Neue Sequence") -> Sequence:
        f = Sequence(name)
        return self.add(f)

    def new_audio(self, name: str = "Neues Audio") -> AudioFunction:
        f = AudioFunction(name)
        return self.add(f)

    def new_layered_effect(self, name: str = "Neuer Effekt") -> LayeredEffect:
        f = LayeredEffect(name)
        return self.add(f)

    def new_carousel(self, name: str = "Neues Carousel") -> Carousel:
        f = Carousel(name)
        return self.add(f)

    def new_efx(self, name: str = "Neue Bewegung") -> EfxInstance:
        f = EfxInstance(name)
        return self.add(f)

    def new_rgb_matrix(self, name: str = "Neue Matrix") -> RgbMatrixInstance:
        f = RgbMatrixInstance(name)
        return self.add(f)


    # ── Playback ──────────────────────────────────────────────────────────────

    def start(self, fid: int):
        f = self._functions.get(fid)
        if f is None:
            # Tote Bindung: VC-Button/Executor/MIDI zeigt auf eine geloeschte oder
            # nie existierende Funktions-ID. Frueher still -> "Button tut nichts"
            # ganz ohne Hinweis. Jetzt laut im Log (UI-Hinweis via start_problem).
            print(f"[function_manager] WARN: start({fid}) ignoriert — keine Funktion "
                  f"mit dieser ID (tote Bindung? Ziel geloescht oder neu angelegt?).")
            return
        f.start()
        with self._lock:
            self._running_ids.add(fid)
            # Start-Reihenfolge pflegen: ans Ende (= zuletzt gestartet) verschieben.
            try:
                self._start_order.remove(fid)
            except ValueError:
                pass
            self._start_order.append(fid)
        # EFX-Bewegung ohne Geraete: write() ist ein stiller No-Op (efx.py) -> kein
        # Pan/Tilt-DMX, der Moving Head bleibt stehen, der Simple Desk zeigt nichts.
        # Einmal beim Start laut warnen (statt frustfreiem "nichts passiert").
        prob = self.start_problem(fid)
        if prob:
            print(f"[function_manager] WARN: {prob}")

    def start_problem(self, fid: int) -> str | None:
        """Diagnose, warum ``start(fid)`` wirkungslos bleiben koennte — fuer
        UI-Hinweise (z. B. VC-Button-Statusleiste). ``None`` = kein erkanntes
        Problem. Reine Abfrage ohne Seiteneffekte.

        Erkennt: (1) tote Bindung (ID existiert nicht) und (2) EFX-Bewegung ohne
        Geraete (eigene ``fixtures``-Liste leer -> ``EfxInstance.write()`` No-Op).
        Andere Typen (Scene/Chaser/RGB-Matrix) haben keine ``fixtures``-Liste und
        loesen hier bewusst keinen Fehlalarm aus."""
        f = self._functions.get(fid)
        if f is None:
            return f"Funktion #{fid} existiert nicht (tote Bindung)."
        if hasattr(f, "fixtures") and not getattr(f, "fixtures"):
            name = getattr(f, "name", None) or f"#{fid}"
            return (f"„{name}“ hat keine Geräte — kein Pan/Tilt-DMX "
                    f"(write() bleibt ein No-Op).")
        return None

    def stop(self, fid: int, allow_release: bool = True):
        f = self._functions.get(fid)
        # ARC-04: Bei gesetztem Fade-Out (und erlaubtem Release) NICHT sofort
        # entfernen — die Funktion bleibt laufend und blendet im tick() ueber
        # env_fade_out aus; tick() raeumt sie ab, wenn der Fade-Out fertig ist.
        if (allow_release and f is not None and getattr(f, "env_fade_out", 0.0) > 0.0
                and f.is_running and not getattr(f, "_releasing", False)):
            f.release()
            return
        if f is not None:
            f.stop()
        with self._lock:
            self._running_ids.discard(fid)
            try:
                self._start_order.remove(fid)
            except ValueError:
                pass

    def active_function(self) -> Function | None:
        """Die zuletzt gestartete, noch laufende Funktion (Aktiv-Effekt-Master).
        Aufraeumen stiller Eintraege (z. B. selbst-stoppende SingleShot-Chaser)."""
        while self._start_order:
            fid = self._start_order[-1]
            f = self._functions.get(fid)
            if f is not None and f.is_running:
                return f
            self._start_order.pop()
        return None

    def shift_clocks(self, seconds: float):
        """Alle LAUFENDEN Funktionen um ``seconds`` weiterschieben.

        BUG-FBW Slice 3 (Freeze-Auftauen): waehrend des Freeze wird gar nicht
        getickt. Funktionen, die ihren Fortschritt aus der Show-Zeit (ENG-33)
        ziehen, rechneten die eingefrorene Dauer sonst beim ersten Tick danach in
        EINEM Schritt ab (s. ``Function.shift_clock``). Nur laufende: eine
        gestoppte Funktion setzt ihren Anker beim Start ohnehin neu.
        """
        for fid in list(self._running_ids):
            f = self._functions.get(fid)
            if f is None:
                continue
            try:
                f.shift_clock(seconds)
            except Exception as e:
                print(f"[FunctionManager] shift_clock({fid}) error: {e}")

    def stop_all(self):
        # Sofort-Stopp ohne Fade-Out (fuer Show-Reset/Blackout/Clear).
        for fid in list(self._running_ids):
            self.stop(fid, allow_release=False)
        # ENG-18: Audio blendet beim Stoppen sonst aus — auch hier, wo es sofort
        # still sein muss. Ueber ALLE Funktionen, nicht nur die laufenden: eine,
        # die noch aus einem frueheren Stopp ausblendet, steht nicht mehr in
        # ``_running_ids`` (sonst hilft ein zweites STOP ALL nicht).
        for f in list(self._functions.values()):
            hart = getattr(f, "sofort_stoppen", None)
            if hart is not None:
                try:
                    hart()
                except Exception as e:
                    print(f"[FunctionManager] sofort_stoppen({getattr(f, 'id', '?')}) error: {e}")

    # ── Geraete-Zuordnung / „Solo auf gleichen Geraeten" ────────────────────────

    def affected_fids(self, fid: int, _seen: set[int] | None = None) -> set[int]:
        """Menge der Fixture-IDs (fids), die die Funktion ``fid`` ansteuert.

        Deckt alle Funktionstypen ab (EFX ``fixtures``, Carousel/LayeredEffect
        ``fixture_ids``, RGB-Matrix ``fixture_grid``, Scene ``_values``) und loest
        Chaser/Collection/Sequence rekursiv ueber ihre referenzierten Funktionen
        auf (mit Zyklus-Schutz). Defensiv: unbekannte Formen werden ignoriert,
        nie eine Exception nach aussen."""
        f = self._functions.get(fid)
        if f is None:
            return set()
        _seen = _seen if _seen is not None else set()
        if fid in _seen:
            return set()
        _seen.add(fid)
        out: set[int] = set()

        def _seq(name):
            # Nur echte Sequenz-Attribute zurueckgeben — NICHT gleichnamige
            # Methoden (EfxInstance._values() ist z. B. eine Methode, Scene._values
            # eine Liste). Sonst iteriert die Schleife ein Bound-Method-Objekt.
            v = getattr(f, name, None)
            return v if isinstance(v, (list, tuple, set)) else ()

        # EFX: fixtures-Liste (Objekte mit .fid)
        for fx in _seq("fixtures"):
            sub = getattr(fx, "fid", None)
            if sub is not None:
                try:
                    out.add(int(sub))
                except (TypeError, ValueError):
                    pass
        # Carousel / LayeredEffect: fixture_ids (list[int])
        for sub in _seq("fixture_ids"):
            try:
                out.add(int(sub))
            except (TypeError, ValueError):
                pass
        # RGB-Matrix: fixture_grid (list[int|None], None = leere Zelle)
        for sub in _seq("fixture_grid"):
            if sub is None:
                continue
            try:
                out.add(int(sub))
            except (TypeError, ValueError):
                pass
        # ★★ FM-41: und die WEISS-Achse. Ihre Zellen tragen ihren fid
        # ausdruecklich NICHT in `fixture_grid` — dort steht bewusst eine
        # Luecke, damit jeder Konsument ohne Achsenkenntnis nichts erzeugt statt
        # etwas Falschem. Diese Funktion ist aber genau der Konsument, der es
        # WISSEN muss: eine Matrix, die acht Weiss-Segmente eines Geraets
        # faehrt, meldete sonst „steuert kein Geraet". Gemessen fiel damit
        # zweierlei aus — Solo bzw. „Effekte auf denselben Geraeten stoppen"
        # liess Farb- und Weiss-Matrix desselben Geraets nebeneinander laufen,
        # und `patch_dedup` (:184 fragt hier) hielt ein nur ueber Weiss-Zellen
        # gefahrenes Geraet fuer eine WAISE — dieselbe Datenverlust-Klasse wie
        # STAB-22, nur ueber Funktionen statt Gruppen.
        #
        # ★ Hier fallen die beiden Fragen „was FAEHRT das" und „was wird
        # ERWAEHNT" ausnahmsweise zusammen, denn der Renderer faehrt die
        # Weiss-Achse seit FM-41 wirklich. Eine Trennung wie bei
        # `base_fids_in_grid_order` waere hier also erfunden, nicht gefunden.
        for sub in _seq("weiss_grid"):
            # Streng auf die vereinbarte Form (fid, index): ein Text wie
            # "5abc" wuerde ueber sub[0] sonst als Geraet 5 durchgehen.
            if not isinstance(sub, (tuple, list)) or len(sub) != 2:
                continue
            try:
                out.add(int(sub[0]))
            except (TypeError, ValueError):
                pass
        # Scene: _values (Objekte mit .fixture_id)
        for sv in _seq("_values"):
            sub = getattr(sv, "fixture_id", None)
            if sub is not None:
                try:
                    out.add(int(sub))
                except (TypeError, ValueError):
                    pass
        # Collection: referenzierte Funktionen (rekursiv)
        for sub in _seq("function_ids"):
            try:
                out |= self.affected_fids(int(sub), _seen)
            except (TypeError, ValueError):
                pass
        # Chaser/Sequence: Schritte -> referenzierte Funktion (rekursiv) bzw.
        # direkt im Schritt hinterlegte Geraete-Werte.
        for st in _seq("steps"):
            ref = getattr(st, "function_id", None)
            if ref is None:
                ref = getattr(st, "scene_id", None)
            if ref is not None:
                try:
                    out |= self.affected_fids(int(ref), _seen)
                except (TypeError, ValueError):
                    pass
            vals = getattr(st, "values", None)
            if isinstance(vals, dict):
                for k in vals:
                    try:
                        out.add(int(k))
                    except (TypeError, ValueError):
                        pass
        return out

    def stop_others_sharing_fixture_group(self, fids) -> int:
        """Stoppt laufende Funktionen, die Geraete mit einer Zielgruppe teilen.

        Die Funktionen in ``fids`` selbst bleiben geschuetzt. Dadurch kann ein
        einzelner VC-Switch mehrere Effekte als atomare Gruppe starten, auch wenn
        diese Effekte dieselben Fixtures verwenden.
        """
        targets: set[int] = set()
        for fid in fids:
            try:
                targets.add(int(fid))
            except (TypeError, ValueError):
                pass
        own: set[int] = set()
        for fid in targets:
            own |= self.affected_fids(fid)
        if not own:
            return 0
        stopped = 0
        for other in self.running_ids():
            if other in targets:
                continue
            if self.affected_fids(other) & own:
                self.stop(other)
                stopped += 1
        return stopped

    def stop_others_sharing_fixtures(self, fid: int) -> int:
        """Rueckwaertskompatibler Einzelziel-Wrapper fuer Geraete-Solo."""
        return self.stop_others_sharing_fixture_group([fid])

    def is_running(self, fid: int) -> bool:
        f = self._functions.get(fid)
        return f is not None and f.is_running

    def running_ids(self) -> list[int]:
        """Thread-sicherer Snapshot der laufenden Funktions-IDs (B-8).

        UI-Threads (z. B. live_view) sollen NICHT direkt ueber ``_running_ids``
        iterieren — das Set wird aus dem MIDI-/DMX-Thread mutiert. Diese Kopie
        unter dem Lock vermeidet ein „Set changed size during iteration"/Race."""
        with self._lock:
            return list(self._running_ids)

    # ── Frame tick ────────────────────────────────────────────────────────────

    # Attribut-Klassen fuer die Per-Effekt-Intensitaet (Block B).
    _INTENSITY_ATTRS = frozenset({"intensity", "dimmer", "master"})
    _COLOR_ATTRS = frozenset({
        "color_r", "color_g", "color_b", "color_w", "color_a", "color_uv",
        "red", "green", "blue", "white", "amber", "uv",
        "cyan", "magenta", "yellow",
    })

    def _dim_addr_map(self, patch_cache: list["PatchedFixture"]
                      ) -> dict[int, frozenset[int]]:
        """{universe: frozenset(addr)} — Adressen, die die Per-Effekt-Intensitaet
        skaliert. Pro Fixture: gibt es einen Dimmer/Intensitaets-Kanal, werden nur
        dessen Adressen skaliert (virtueller Dimmer, kein Doppel-Dimmen). Sonst
        Fallback auf die Farbkanaele. Pan/Tilt/Gobo etc. werden nie skaliert.
        Ergebnis an die patch_cache-Identitaet gebunden gecached."""
        key = id(patch_cache)
        if self._dim_map_cache is not None and self._dim_map_key == key:
            return self._dim_map_cache
        try:
            from src.core.app_state import get_channels_for_patched
        except Exception:
            return {}
        acc: dict[int, set[int]] = {}
        for fx in patch_cache or ():
            try:
                channels = get_channels_for_patched(fx)
            except Exception:
                continue
            inten_addrs: set[int] = set()
            color_addrs: set[int] = set()
            for ch in channels:
                attr = (getattr(ch, "attribute", "") or "").lower()
                addr = fx.address + ch.channel_number - 1
                if not (1 <= addr <= 512):
                    continue
                if attr in self._INTENSITY_ATTRS:
                    inten_addrs.add(addr)
                elif attr in self._COLOR_ATTRS:
                    color_addrs.add(addr)
            scal = inten_addrs if inten_addrs else color_addrs
            if scal:
                acc.setdefault(fx.universe, set()).update(scal)
        result = {u: frozenset(a) for u, a in acc.items()}
        self._dim_map_cache = result
        self._dim_map_key = key
        return result

    def _patch_mit_tabelle(self, patch_cache):
        """ENG-30: ``patch_cache`` als :class:`PatchListe` — neu gebaut nur,
        wenn sich die Liste geaendert hat (andere Liste oder andere Geraete).
        Alles, was keine gewoehnliche Liste ist, geht unveraendert durch."""
        if type(patch_cache) is not list:
            return patch_cache
        liste = getattr(self, "_patch_liste", None)
        if liste is None or not liste.passt_zu(patch_cache):
            liste = self._patch_liste = PatchListe(patch_cache)
        return liste

    # ── ENG-35 Schritt 4: wer gewinnt ─────────────────────────────────────────

    def wer_gewinnt_anfordern(self) -> None:
        """Eine Anzeige will das Protokoll „Adresse -> letzter Schreiber“.
        Jede Anforderung braucht genau ein ``wer_gewinnt_freigeben``."""
        with self._lock:
            self._wg_zaehler += 1

    def wer_gewinnt_freigeben(self) -> None:
        with self._lock:
            self._wg_zaehler = max(0, self._wg_zaehler - 1)
            if self._wg_zaehler == 0:
                self._wg_protokoll = None
                self._wg_oben = None

    @property
    def wer_gewinnt_aktiv(self) -> bool:
        return getattr(self, "_wg_zaehler", 0) > 0

    def wer_gewinnt_oben(self, oben: dict | None) -> None:
        """Der Renderer meldet die Schicht ueber den Funktionen dieses Frames:
        ``{universum: {adresse: "Cueliste"|"Programmer"|"Snap"}}``. Wird
        als Ganzes getauscht (der Leser bekommt nie einen halben Stand)."""
        if self.wer_gewinnt_aktiv:
            self._wg_oben = oben

    def wer_gewinnt(self, patch) -> dict[int, "wer_gewinnt.Ergebnis"]:
        """Je Funktion des letzten Frames: gewinnt auf n / verdeckt auf m
        Geraeten von X. Leer, solange niemand das Protokoll angefordert hat
        oder noch kein Frame gelaufen ist."""
        protokoll = getattr(self, "_wg_protokoll", None)
        oben = getattr(self, "_wg_oben", None)

        def name_von(fid):
            f = self._functions.get(fid)
            return getattr(f, "name", None) if f is not None else None

        return wer_gewinnt.auswerten(protokoll, oben, patch, name_von)

    def modify_aufschieben(self, an: bool = True) -> None:
        """ENG-37: den NAECHSTEN ``tick`` anweisen, die Modify-Posten nur zu
        sammeln (``True``) — der Aufrufer verrechnet sie dann selbst ueber
        ``modify_anwenden``. Der Renderer meldet das vor jedem ``tick`` an und
        nimmt es danach wieder zurueck (``False``); so bleibt die Signatur von
        ``tick`` fuer alle Aufrufer und Ersatz-Manager unveraendert."""
        self._modify_aufschieben = bool(an)

    def modify_anwenden(self, universes: dict[int, "Universe"]) -> bool:
        """ENG-37: die im letzten ``tick`` gesammelten Modify-Posten auf
        ``universes`` verrechnen (und verbrauchen). Der Renderer ruft das NACH
        Cuelisten, Programmer/Snaps und Grundhelligkeit und VOR den Mastern.
        ``True``, wenn es etwas zu verrechnen gab."""
        posten = getattr(self, "_modify_posten", None)
        if not posten:
            return False
        self._modify_posten = []
        posten_anwenden(posten, universes)
        return True

    def tick(self, universes: dict[int, "Universe"],
             patch_cache: list["PatchedFixture"],
             dt: float, modify_spaeter: bool = False):
        """Called every frame (44 Hz). Drives all running functions.

        ENG-37: Modify-Effekte schreiben hier NICHT. Ihre Betraege werden
        gesammelt und entweder am Ende dieses Aufrufs verrechnet (Vorgabe) oder
        — ``modify_spaeter=True`` bzw. vorher ``modify_aufschieben()``, so macht
        es der Renderer — erst durch ``modify_anwenden`` auf das fertige Bild
        vor den Mastern.

        Per-Effekt-Intensitaet (Block B): Funktionen mit intensity < 1.0 werden
        in ein privates Universum gerendert und ihre geaenderten Kanaele skaliert
        ins gemeinsame Scratch gemerged (Dim-/Farbadressen * intensity). Bei
        intensity == 1.0 wird direkt geschrieben (Fast-Path, kein Kopieraufwand)."""
        finished = set()
        # ENG-30: Funktionen bekommen die Liste mit fid-Tabelle. ``patch_cache``
        # selbst bleibt fuer _dim_addr_map (an dessen Identitaet gebunden).
        patch_fn = self._patch_mit_tabelle(patch_cache)
        # LTP-Reihenfolge: in Start-Reihenfolge ticken — die zuletzt gestartete
        # Funktion schreibt zuletzt und gewinnt damit bei Kanal-Ueberschneidung
        # (z. B. zwei Effekte auf denselben Dimmer-/Farbkanal). Frueher wurde
        # ueber das ungeordnete _running_ids-Set iteriert -> nicht-deterministisches
        # Ueberschreiben. IDs, die (defensiv) nur im Set stehen, hinten anhaengen.
        # Tick-Reihenfolge unter Lock als Snapshot bilden: start()/stop() koennen
        # _start_order/_running_ids aus anderen Threads mutieren. Der Lock wird
        # NICHT waehrend der (potenziell langsamen) f.write()-Schleife gehalten.
        with self._lock:
            running = set(self._running_ids)
            ordered = [fid for fid in self._start_order if fid in running]
            if len(ordered) != len(running):
                ordered += [fid for fid in running
                            if fid not in self._start_order]
            # F-17: nach Layer-Prioritaet sortieren (stabil -> Start-Reihenfolge
            # bleibt der Tie-Break). Hoehere Prioritaet steht hinten und schreibt
            # damit zuletzt = gewinnt LTP bei Kanal-Ueberschneidung. Default 0
            # laesst die Reihenfolge unveraendert (kein Regressionsrisiko).
            ordered.sort(key=lambda fid: getattr(
                self._functions.get(fid), "priority", 0))
        # ENG-37: Sammler fuer die Modify-Posten dieses Frames. Modify-Effekte
        # (auch als Kind einer Sammlung/Show) legen ihre Betraege hier ab statt
        # zu schreiben; die Reihenfolge der Posten ist die Tick-Reihenfolge
        # (Layer-Prioritaet, darin Start-Reihenfolge).
        sammler = ModifySammler()
        sammler_alt = setze_sammler(sammler)
        # ENG-35 Schritt 4: Protokoll nur, wenn angefordert — sonst None und
        # der Takt laeuft exakt wie bisher.
        protokoll = (wer_gewinnt.SchreibProtokoll()
                     if getattr(self, "_wg_zaehler", 0) > 0 else None)
        try:
            if protokoll is None:
                self._tick_funktionen(ordered, universes, patch_cache, dt,
                                      finished, sammler, patch_fn)
            else:
                self._tick_mitgeschnitten(ordered, universes, patch_cache, dt,
                                          finished, sammler, patch_fn,
                                          protokoll)
        finally:
            setze_sammler(sammler_alt)
        if protokoll is not None and self._wg_zaehler > 0:
            # (zwischendurch freigegeben -> nichts Veraltetes liegen lassen)
            self._wg_protokoll = protokoll
        self._modify_posten = sammler.posten
        if not (modify_spaeter or getattr(self, "_modify_aufschieben", False)):
            self.modify_anwenden(universes)
        if finished:
            with self._lock:
                self._running_ids -= finished
                # _start_order mit _running_ids synchron halten: selbst-beendete
                # Funktionen (die nicht ueber stop() liefen) hier entfernen, damit
                # die Liste nicht mit stale-IDs volllaeuft.
                self._start_order = [fid for fid in self._start_order
                                     if fid in self._running_ids]

    def _tick_mitgeschnitten(self, ordered, universes, patch_cache, dt,
                             finished, sammler, patch_fn, protokoll) -> None:
        """ENG-35 Schritt 4: der Funktions-Durchlauf mit Protokoll.

        Je Universum wird EINMAL je Takt ein :class:`wer_gewinnt.Mitschnitt`
        an Stelle des Schreib-Protokolls eingehaengt (ein evtl. laufendes
        Protokoll des Renderers bekommt jede Adresse unveraendert
        weitergereicht). Je Funktion wird nur ``takt.fid`` umgesetzt — der
        Mehraufwand waechst mit den geschriebenen Adressen, nicht mit
        (laufende Funktionen x Universen)."""
        takt = wer_gewinnt.Takt()
        mitschnitte = {}
        for u, su in universes.items():
            tauschen = getattr(su, "write_log_tauschen", None)
            if tauschen is None:
                continue
            m = wer_gewinnt.Mitschnitt(None, takt)
            m.aussen = tauschen(m)
            mitschnitte[u] = (su, m)
        try:
            self._tick_funktionen(ordered, universes, patch_cache, dt,
                                  finished, sammler, patch_fn, takt=takt)
        finally:
            for u, (su, m) in mitschnitte.items():
                su.write_log_tauschen(m.aussen)
                for fid, adressen in m.je_fid.items():
                    protokoll.eintragen(fid, u, adressen)

    def _tick_funktionen(self, ordered, universes, patch_cache, dt,
                         finished, sammler, patch_fn=None, takt=None):
        """Schleife ueber die laufenden Funktionen (Rumpf von ``tick``).

        ENG-30: ``patch_fn`` ist ``patch_cache`` mit fid-Tabelle (siehe
        ``_patch_mit_tabelle``) — die Funktionen bekommen diese Liste,
        ``_dim_addr_map`` bleibt an ``patch_cache`` gebunden."""
        if patch_fn is None:
            patch_fn = patch_cache
        from src.core.dmx.universe import Universe
        dim_map = None  # lazy — nur bei Bedarf aufbauen
        for fid in ordered:
            f = self._functions.get(fid)
            if f is None or not f.is_running:
                finished.add(fid)
                continue
            if takt is not None:
                takt.fid = fid          # ENG-35 Schritt 4: wer schreibt jetzt
            try:
                inten = f.intensity
                try:
                    inten = max(0.0, min(1.0, float(inten)))
                except (TypeError, ValueError):
                    inten = 1.0
                # ARC-04: Ein-/Ausblend-Huellkurve — pro Frame genau einmal die
                # Uhr treiben. env<1.0 skaliert ALLE Kanaele (nicht nur Dimmer),
                # daher dann ebenfalls den priv-Pfad nehmen.
                try:
                    env = f.env_factor(dt)
                except AttributeError:
                    env = 1.0
                # ENG-37: Helligkeit x Huellkurve dieser Funktion — Staerke-
                # Faktor fuer sie selbst (Modify) bzw. fuer ihre Modify-Kinder
                # (Sammlung/Show). Skaliert NIE das Darunterliegende.
                try:
                    sammler.faktor = inten * max(0.0, min(1.0, float(env)))
                except (TypeError, ValueError):
                    sammler.faktor = inten
                if ist_modify(f):
                    # Verrechnen statt setzen: nur den Posten merken.
                    p = modify_posten(f, universes, patch_fn, dt,
                                      self._functions, sammler.faktor)
                    if p is not None:
                        sammler.posten.append(p)
                elif inten >= 0.999 and env >= 0.999:
                    f.write(universes, patch_fn, dt, self._functions)
                else:
                    if dim_map is None:
                        dim_map = self._dim_addr_map(patch_cache)
                    # Privates Universum je Universum = Kopie des aktuellen Scratch.
                    # F-17: Welche Kanaele die Funktion schreibt, ueber das WRITE-LOG
                    # erfassen (wert-unabhaengig) statt per Wert-Diff. Sonst
                    # "verschwindet" eine hoeher-priorisierte Funktion mit
                    # intensity<1.0, die zufaellig denselben Rohwert wie ein
                    # darunterliegender Effekt schreibt — die Skalierung wuerde nie
                    # angewandt und der unskalierte Wert ueberlebte (Prioritaet
                    # verletzt). Per Log gewinnt die zuletzt tickende Funktion immer.
                    priv: dict[int, Universe] = {}
                    for u, su in universes.items():
                        pu = Universe(u)
                        pu.set_range(1, su.get_all())   # Seed — NICHT geloggt
                        pu.begin_write_log()            # ab hier nur Funktions-Writes
                        priv[u] = pu
                    f.write(priv, patch_fn, dt, self._functions)
                    for u, pu in priv.items():
                        shared = universes.get(u)
                        if shared is None:
                            continue
                        touched = pu.end_write_log()
                        after = pu.get_all()
                        dims = dim_map.get(u, frozenset())
                        for ch in touched:
                            av = after[ch - 1]
                            if ch in dims:
                                av = int(av * inten)
                            if env < 0.999:
                                av = int(av * env)
                            shared.set_channel(ch, av if av < 255 else 255)
                # ARC-04: Fade-Out fertig -> Funktion endgueltig stoppen (der
                # finished-Pfad unten raeumt sie aus _running_ids/_start_order).
                done = getattr(f, "env_release_done", None)
                if done is not None and done():
                    f.stop()
            except Exception as exc:
                print(f"[FunctionManager] tick error in function {fid}: {exc}")
            if not f.is_running:
                finished.add(fid)

    # ── Serialisation ─────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        # Entwuerfe (committed==False, EFX-„Entwurf bis Speichern") NICHT
        # serialisieren -- sie laufen nur live zur Vorschau. getattr-Default True
        # haelt alle anderen Funktionstypen (ohne committed-Attribut) unveraendert
        # serialisierbar.
        from . import effect_live
        return {
            "functions": [effect_live.serialization_dict(f)
                          for f in self._functions.values()
                          if getattr(f, "committed", True)]
        }

    def from_dict(self, d: dict):
        """Load functions from dict, clearing existing ones first."""
        self.stop_all()
        self._functions.clear()
        for fd in d.get("functions", []):
            ftype = fd.get("type", "Scene")
            try:
                if ftype == "Script" or ftype == FunctionType.Script.value:
                    from .script_func import ScriptFunction
                    f = ScriptFunction.from_dict(fd)
                elif ftype == FunctionType.Scene.value:
                    f = Scene.from_dict(fd)
                elif ftype == FunctionType.Chaser.value:
                    f = Chaser.from_dict(fd)
                elif ftype == FunctionType.Sequence.value:
                    f = Sequence.from_dict(fd)
                elif ftype == FunctionType.Collection.value:
                    f = Collection.from_dict(fd)
                elif ftype == FunctionType.Show.value:
                    f = Show.from_dict(fd)
                elif ftype == FunctionType.Audio.value:
                    f = AudioFunction.from_dict(fd)
                elif ftype == FunctionType.EFX.value:
                    # EFX-Tag wird von EfxInstance (Pan/Tilt-Bewegung), LayeredEffect
                    # und Carousel geteilt. Unterscheidung anhand der Keys.
                    # VJ-5: der Bildschirm-Clip zuerst — sein Marker ist
                    # eindeutig, er traegt keinen der anderen Schluessel.
                    if fd.get("is_vj_clip"):
                        from .vj_clip import VjClip
                        f = VjClip.from_dict(fd)
                    elif fd.get("motion") or "speed_hz" in fd:
                        f = EfxInstance.from_dict(fd)
                    elif "layers" in fd:
                        f = LayeredEffect.from_dict(fd)
                    elif "pattern" in fd:
                        f = Carousel.from_dict(fd)
                    else:
                        continue
                elif ftype == FunctionType.RGBMatrix.value:
                    f = RgbMatrixInstance.from_dict(fd)
                elif ftype == FunctionType.MappedChannelChange.value:
                    from .mapped_channel import MappedChannelChange
                    f = MappedChannelChange.from_dict(fd)
                else:
                    continue
            except Exception as exc:
                print(f"[FunctionManager] from_dict skip {ftype}: {exc}")
                # Phase 6: im Strict-Modus (LIGHTOS_STRICT) eine kaputte Funktion
                # NICHT still droppen, sondern laut scheitern (src/core/strict.py).
                from src.core.strict import strict_mode
                if strict_mode():
                    raise
                continue
            # Per-Effekt-Master generisch laden (Block B) — eine Stelle statt in
            # jeder Subtyp-from_dict. Chaser/Sequence setzen speed schon selbst,
            # das ueberschreibt der gespeicherte Wert hier konsistent.
            try:
                f.intensity = max(0.0, min(1.0, float(fd.get("intensity", 1.0))))
            except (TypeError, ValueError):
                f.intensity = 1.0
            try:
                f.speed = max(0.1, min(4.0, float(fd.get("speed", f.speed))))
            except (TypeError, ValueError):
                pass
            # Bibliotheks-Ordner generisch laden (Phase 1). Fehlt = Wurzel.
            try:
                f.folder = str(fd.get("folder", "") or "")
            except (TypeError, ValueError):
                f.folder = ""
            # F-17: Layer-Prioritaet generisch laden (Default 0 -> alt-kompatibel).
            try:
                f.priority = int(fd.get("priority", 0))
            except (TypeError, ValueError):
                f.priority = 0
            # ARC-04: Huellkurven-Zeiten generisch laden (Default 0 = aus).
            try:
                f.env_fade_in = max(0.0, float(fd.get("env_fade_in", 0.0)))
                f.env_fade_out = max(0.0, float(fd.get("env_fade_out", 0.0)))
            except (TypeError, ValueError):
                f.env_fade_in = f.env_fade_out = 0.0
            f.env_curve = str(fd.get("env_curve", "linear") or "linear")
            # WP-Tempo: Tempo-Bus-Anbindung generisch laden (alt-kompatibel —
            # fehlende Keys -> Free-Run-Defaults, also kein Verhaltenswechsel).
            try:
                f.tempo_bus_id = str(fd.get("tempo_bus_id", "") or "")
            except (TypeError, ValueError):
                f.tempo_bus_id = ""
            try:
                f.tempo_multiplier = float(fd.get("tempo_multiplier", 1.0))
            except (TypeError, ValueError):
                f.tempo_multiplier = 1.0
            try:
                f.phase_offset = float(fd.get("phase_offset", 0.0))
            except (TypeError, ValueError):
                f.phase_offset = 0.0
            try:
                f.sync_group = str(fd.get("sync_group", "") or "")
            except (TypeError, ValueError):
                f.sync_group = ""
            # WP-Tempo „taktgleich"-Flag generisch laden. Fehlt der Key (Alt-Show),
            # gilt True: ein bus-gebundener Effekt startet taktgleich auf dem
            # gemeinsamen Beat-Raster (Free-Run-Effekte mit leerer tempo_bus_id
            # bleiben davon unberuehrt).
            f.align_on_start = bool(fd.get("align_on_start", True))
            # ENG-37: Modify-Kennzeichnung generisch laden. Fehlende Schluessel
            # (jede Alt-Show) -> Vorgaben = normaler Effekt.
            f.modify = bool(fd.get("modify", False))
            f.modify_mode = normalize_mode(fd.get("modify_mode", "add"))
            # ENG-43: Eine Bewegung kennt nur Addieren/Abziehen. normalize_mode
            # liesse „dim" durch — dann behielten Show und Konsole einen Wert,
            # den die Auswahl nicht anbietet. Auf die EFX-Arten begrenzen.
            if (isinstance(f, EfxInstance)
                    and f.modify_mode not in MODIFY_BEWEGUNG_ARTEN):
                f.modify_mode = "add"
            f.modify_strength = normalize_strength(fd.get("modify_strength", 100))
            # ENG-40: Kanalwahl; fehlt der Schluessel, gilt die Vorgabe.
            f.modify_channels = normalize_channels(fd.get("modify_channels"))
            self._functions[f.id] = f
        # ID-Zaehler hinter die hoechste geladene ID setzen, sonst kollidieren
        # neu erstellte Funktionen mit geladenen und ueberschreiben sie.
        bump_next_id(self._functions.keys())


# ── Singleton ─────────────────────────────────────────────────────────────────

_manager: FunctionManager | None = None


def get_function_manager() -> FunctionManager:
    global _manager
    if _manager is None:
        _manager = FunctionManager()
    return _manager
