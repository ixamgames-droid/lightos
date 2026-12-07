"""Parser fuer die Command-Line.

Wandelt Tokens (siehe lexer.py) in eine Command-Instanz um.
Jede Command-Instanz besitzt eine execute(state)-Methode und
liefert ein CommandResult zurueck.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from .lexer import Token, TokenType, tokenize


# ── AST / Selektion ──────────────────────────────────────────────────────────

@dataclass
class SelectionExpr:
    """Beschreibt eine Fixture-Selektion.

    ``cells`` (FM-9/A8) haelt zusaetzlich **getippte Kopf-Ziele** als
    ``(fid, kopf_index)`` — ``1:2`` im Befehl wird hier als ``(1, 1)`` abgelegt.
    Die Umrechnung passiert an genau EINER Stelle (im Parser, beim Verbrauchen
    des Tokens): getippt wird **1-basiert**, weil jede Oberflaeche den Kopf als
    ``K1``/``K2`` beschriftet (``programmer_view``, ``efx_view``, ``fan_tool``,
    ``fixture_group_view`` — alle ``f"K{head + 1}"``); gespeichert wird
    **0-basiert**, weil das Zellformat ``"fid:head"`` von
    ``core.group_cells.parse_group_cell`` es so definiert. Wer beides mischt,
    verschiebt die Auswahl still um einen Kopf."""
    add: list[int] = field(default_factory=list)
    ranges: list[tuple[int, int]] = field(default_factory=list)
    excludes: list[int] = field(default_factory=list)
    all_fixtures: bool = False
    cells: list[tuple[int, int]] = field(default_factory=list)

    def is_empty(self) -> bool:
        return (not self.add and not self.ranges and not self.all_fixtures
                and not self.cells)

    def whole_fids(self, all_fids: list[int]) -> list[int]:
        """Die als GANZE Geraete genannten fids (ohne Kopf-Ziele) —
        byte-identisch zum Verhalten vor FM-9/A8."""
        try:
            if self.all_fixtures:
                sel = set(all_fids)
            else:
                sel = set()
                for f in self.add:
                    if f in all_fids:
                        sel.add(f)
                for s, e in self.ranges:
                    lo, hi = (s, e) if s <= e else (e, s)
                    # Ueber die GEPATCHTEN fids iterieren, nicht ueber range(lo,hi+1):
                    # ein Tippfehler wie `1 thru 999999999` iterierte sonst
                    # milliardenfach und fror die GUI ein (DoS per Command-Line).
                    for f in all_fids:
                        if lo <= f <= hi:
                            sel.add(f)
            for ex in self.excludes:
                sel.discard(ex)
            return sorted(sel)
        except Exception as e:
            print(f"[cmdline.parser] SelectionExpr.whole_fids error: {e}")
            return []

    def resolve(self, all_fids: list[int]) -> list[int]:
        """Alle betroffenen Geraete — ganze UND kopf-weise genannte."""
        try:
            sel = set(self.whole_fids(all_fids))
            for fid, _head in self.cells:
                if fid in all_fids and fid not in self.excludes:
                    sel.add(fid)
            return sorted(sel)
        except Exception as e:
            print(f"[cmdline.parser] SelectionExpr.resolve error: {e}")
            return []

    def cell_strings(self, all_fids: list[int]) -> list[str]:
        """Die Selektion im **Zellformat** (``"7"`` / ``"7:2"``) — die Sprache,
        die ``AppState.set_selected_cells`` spricht."""
        whole = set(self.whole_fids(all_fids))
        heads: dict[int, set] = {}
        for fid, head in self.cells:
            if fid in all_fids and fid not in self.excludes:
                heads.setdefault(fid, set()).add(head)
        out: list[str] = []
        for fid in self.resolve(all_fids):
            if fid in whole or fid not in heads:
                out.append(str(fid))
            else:
                out.extend(f"{fid}:{h}" for h in sorted(heads[fid]))
        return out

    def head_map(self, all_fids: list[int]) -> dict:
        """Kopf-Einschraenkung ``{fid: {head}}`` der getippten Zellen.

        Geht bewusst durch ``group_cells.head_restrictions`` — dieselbe EINE
        Quelle, die Auswahl-Zellen und Gruppen-Raster auswerten. Damit gilt hier
        automatisch dieselbe Vorrang-Regel: wer ``1 + 1:2`` tippt, hat das ganze
        Geraet genannt, und das schlaegt das Kopf-Ziel."""
        try:
            from src.core.group_cells import head_restrictions
            return head_restrictions(self.cell_strings(all_fids)) or {}
        except Exception as e:
            print(f"[cmdline.parser] SelectionExpr.head_map error: {e}")
            return {}


# ── Auswahl: EIN Zugang statt roher Attributzugriffe ─────────────────────────
#
# ★ Warum es diese zwei Helfer gibt (FM-9-Rest, 2026-07-30): die Kommandozeile war
# der letzte Schreiber, der ``state.selected_fids`` ROH als Attribut setzte, also
# an ``set_selected_fids`` vorbei. Das ist genau die Fehlerklasse, die FM-9
# beseitigen sollte („zweites Feld, das ein Schreiber vergisst"):
# ``set_selected_fids`` DELEGIERT an ``set_selected_cells`` und pflegt damit die
# feine Kopf-Auswahl mit — eine rohe Zuweisung tut das nicht.
#
# Gemessen an einem echten AppState mit drei Hydrabeams: nach ``1 thru 3`` stand
#   selected_fids  = [1, 2, 3]      (richtig)
#   selected_cells = ['2:1']        (die ALTE Kopf-Auswahl, unveraendert)
#   SELECTION_CHANGED-Events = 0
# Zwei Folgen, beide still: kein Konsument (Programmer, EFX, Matrix, Live-View,
# Laser, Visualizer) erfaehrt von der neuen Auswahl, und eine spaetere Aktion
# (Faecher, Snap, EFX, XY-Pad) blieb auf „Kopf 2 von Geraet 2" eingeschraenkt,
# obwohl der Nutzer gerade drei ganze Geraete gewaehlt hatte.


def _set_selection(state, fids):
    """Auswahl setzen — ueber den Vertrag, wenn es ihn gibt.

    Der Fallback auf die rohe Zuweisung ist bewusst und nicht Bequemlichkeit:
    die Kommandozeile wird in Tests und Werkzeugen gegen Minimal-States
    gefahren, die kein ``set_selected_fids`` mitbringen. Ohne Fallback wuerde
    dort eine ``AttributeError`` im ``except`` des Aufrufers verschwinden — und
    damit in genau der Fehlerklasse landen, die hier behoben wird.
    """
    setter = getattr(state, "set_selected_fids", None)
    if callable(setter):
        setter(list(fids))
        return
    state.selected_fids = list(fids)


def _auswahl_uebernehmen(state, selection, all_fids, fids) -> bool:
    """UI-146 (6): eine getippte Auswahl als Programmer-Auswahl setzen.

    Kopf-Ziele (``1:2``) gehen als feine Zellen ueber ``set_selected_cells``,
    sonst ganze Geraete ueber :func:`_set_selection`. Fehlt einem
    Minimal-State der Zellen-Vertrag, bleibt die Auswahl unveraendert
    (False) — der Wert ist dann trotzdem geschrieben."""
    if selection.cells:
        setter = getattr(state, "set_selected_cells", None)
        if not callable(setter):
            return False
        setter(selection.cell_strings(all_fids))
        return True
    _set_selection(state, fids)
    return True


def _get_selection(state) -> list:
    """Aktuelle Auswahl lesen — ueber ``get_selected_fids``, wenn vorhanden."""
    getter = getattr(state, "get_selected_fids", None)
    if callable(getter):
        try:
            return list(getter() or [])
        except Exception:
            return []
    return list(getattr(state, "selected_fids", []) or [])


def _auswahl_leer(state) -> bool:
    """FM-51: ist WIRKLICH nichts gewaehlt (auch keine Weiss-Zelle)? Ohne den
    AppState-Helfer (Test-Attrappen) gilt die alte Lesung: leere fid-Liste."""
    fn = getattr(state, "auswahl_ist_leer", None)
    if callable(fn):
        try:
            return bool(fn())
        except Exception:
            pass
    return not _get_selection(state)


def _get_ziel_fids(state, rueckfall: str | None = None) -> list:
    """FM-51: Zwilling von :func:`_get_selection` ueber den zentralen Helfer
    ``AppState.auswahl_ziel_fids`` — der ``rueckfall`` greift NUR bei wirklich
    leerer Auswahl, eine reine Weiss-Auswahl liefert ``[]``."""
    fn = getattr(state, "auswahl_ziel_fids", None)
    if callable(fn):
        try:
            return list(fn(rueckfall=rueckfall) or [])
        except Exception:
            pass
    fids = _get_selection(state)
    if fids or rueckfall != "alle":
        return fids
    return [f.fid for f in state.get_patched_fixtures()]


def _referenzierte_fids(state) -> list:
    """FM-51: alle Geraete, auf die die Auswahl VERWEIST (auch nur ueber
    Weiss-Segmente) — fuer Ausnahmen, nicht als Schreibziel."""
    fn = getattr(state, "auswahl_referenzierte_fids", None)
    if callable(fn):
        try:
            return list(fn() or [])
        except Exception:
            pass
    return _get_selection(state)


def _nur_weiss_fids(state) -> list:
    fn = getattr(state, "nur_weiss_fids", None)
    if callable(fn):
        try:
            return list(fn() or [])
        except Exception:
            pass
    return []


def _selection_heads(state, attribute: str) -> dict:
    """Kopf-Einschraenkung der aktuellen Auswahl fuer EIN Attribut —
    ``{fid: {head}}``, leer = keine Einschraenkung.

    Validiert gegen die Kopfzahl DIESES Attributs (FM-9/A6): eine
    ``HYDRABEAM 4000 RGBW [19-Kanal]`` hat 4 Pan, 4 Tilt, 5 Intensity und 1
    Farbbank — mit der falschen Zaehlung entstuende entweder ein ``attr#N`` ohne
    Kanal (der Kopf faellt auf seinen Default) oder die Einschraenkung fiele weg.
    """
    try:
        from src.core.app_state import head_counter_for_attr
        from src.core.group_cells import head_restrictions
        cells = state.get_selected_cells()
        return state.validate_head_restrictions(
            head_restrictions(cells),
            count_heads=head_counter_for_attr(attribute)) or {}
    except Exception:
        return {}


def _kopf_spanne(fixture, n: int) -> str:
    """Die Koepfe, die es WIRKLICH gibt — in denselben Namen wie ueberall sonst.

    ``K1–K4`` an einem gewoehnlichen Mehrkopf-Geraet (wortwoertlich der
    Bestand), ``GR–P19`` am Pixel-Kopf. Beide kommen aus der EINEN Quelle
    (``app_state.head_label_gemeinsam``), damit die Fehlermeldung nicht die
    zweite Benennung ist, gegen die FM-14b angeht.

    Die zu gross getippte Nummer daneben bleibt bewusst in der GETIPPTEN
    Zaehlung (``K21``): sie beschreibt die Eingabe und benennt kein vorhandenes
    Segment. Am Pixel-Kopf ist sie damit auch nicht verwechselbar — dort heisst
    kein einziges Segment ``K…``.
    """
    try:
        from src.core.app_state import head_label_gemeinsam
        return (f"{head_label_gemeinsam([fixture], 0, kurz=True)}–"
                f"{head_label_gemeinsam([fixture], n - 1, kurz=True)}")
    except Exception:
        return f"K1–K{n}"


def _geraet_kopfzahl(fx, chans, zaehle_farbe, zaehle_bewegung) -> int:
    """Wie viele Koepfe hat das GERAET (nicht: das Attribut)? Pan/Tilt und
    Farbbaenke sind die beiden belastbaren Belege; ohne beide gibt es keinen.

    ★ Gebraucht wird das nur als **Gegenprobe** (FM-9/A8): widerspricht die
    Kanalzahl eines Attributs der Kopfzahl, ist ein getipptes Kopf-Ziel dort
    nicht aufloesbar — s. ``_typed_heads``."""
    try:
        return max(int(zaehle_farbe(fx, chans)), int(zaehle_bewegung(fx, chans)))
    except Exception:
        return 0


def _typed_heads(state, selection: "SelectionExpr", attribute: str,
                 all_fids: list) -> tuple:
    """GETIPPTE Kopf-Ziele (``1:2 @ 50``) pruefen — ``({fid: {head}}, fehler)``.

    ★ Warum das nicht dasselbe ist wie :func:`_selection_heads` (FM-9/A8): eine
    **geklickte** Kopf-Auswahl ist implizit, deshalb darf sie still auf
    geraeteweit zurueckfallen, wenn das Attribut dort gar keine Koepfe hat
    (``validate_head_restrictions`` verwirft sie einfach). Eine **getippte**
    ist eine ausdrueckliche Ansage — faellt die still zurueck, schreibt
    ``1:3 @ 100`` bei einem Tippfehler die volle Intensitaet auf ALLE Koepfe,
    also sichtbar auf die Buehne. Darum meldet der getippte Weg den Fehlgriff,
    statt ihn zu schlucken.

    Die Kopfzahl haengt am **Attribut**, nicht am Geraet (FM-9/A6): eine
    ``HYDRABEAM 4000 RGBW [19-Kanal]`` hat 4 Pan, 4 Tilt, 5 Intensity und 1
    Farbbank — ``1:2 red 200`` ist dort also ein echter Fehlgriff, ``1:2 pan
    128`` nicht. Ohne diese Pruefung entstuende ``color_r#1``: ein Schluessel,
    den ``_flush_programmer_to_dmx`` nie liest, der Kopf faellt auf seinen
    ``default_value`` (A5, an echten Kanaelen gemessen).

    ★★ Und eine dritte Lage, die erst diese Runde ans Licht brachte
    (Zonen-Master-Falle der Review-Checkliste): **die Vorkommen eines Attributs
    sind nicht immer die Koepfe.** Dieselbe Hydrabeam legt ihre 5
    Intensity-Kanaele als *Master Dimmer* (CH1) + *Kopf 1..4 Dimmer*
    (CH9/12/15/18) an. Das ``attr#N``-Vokabular zaehlt aber stur die Vorkommen,
    also waere ``1:2 @ 50`` = ``intensity#1`` = **CH9 = „Kopf 1 Dimmer"** — ein
    Kopf daneben, und ``1:1`` traefe sogar den gemeinsamen Master. Nachgezaehlt
    ueber die eingebaute Library: bei **123 von 5116 Modi** widerspricht die
    Intensity-Kanalzahl der Kopfzahl (37 davon exakt „Master + je Kopf einer",
    darunter Davids Hydrabeam), bei 338 gibt es gar keinen Pan-/Farb-Beleg fuer
    eine Kopfzahl und bei 77 stimmen beide ueberein.

    Der getippte Weg **raet dort nicht**, sondern verweigert mit Begruendung.
    Abgewiesen wird nur bei echtem **Widerspruch** (Geraet hat >=2 belegte
    Koepfe UND das Attribut hat eine andere Anzahl) — fehlender Beleg ist kein
    Widerspruch, ein reiner Dimmer-Balken ohne Pan/Farbe bleibt also bedienbar.
    Der geklickte Weg (A6/A7) schreibt in diesen Faellen weiterhin um einen Kopf
    versetzt; das ist eine aeltere, tiefer sitzende Sache am ``attr#N``-Vertrag
    (Show-Persistenz!) und als eigenes Backlog-Item erfasst, nicht hier
    nebenbei umgebogen.
    """
    typed = selection.head_map(all_fids)
    if not typed:
        return {}, None
    try:
        from src.core.app_state import (head_counter_for_attr,
                                        get_channels_for_patched,
                                        color_head_count_for_channels,
                                        move_head_count_for_channels)
        counter = head_counter_for_attr(attribute)
    except Exception:
        counter = None
    if counter is not None:
        try:
            by_fid = {int(fx.fid): fx for fx in state.get_patched_fixtures()}
        except Exception:
            by_fid = {}
        for fid in sorted(typed):
            fx = by_fid.get(fid)
            if fx is None:
                continue        # nicht gepatcht — resolve() hat es schon aussortiert
            try:
                n = int(counter(fx, get_channels_for_patched(fx)))
            except Exception:
                continue        # Zaehlung unmoeglich -> nicht raten, Bestandspfad
            hs = sorted(typed[fid])
            if n < 2:
                return {}, (f"Gerät {fid} hat für '{attribute}' nur einen Kopf — "
                            f"'{fid}:{hs[0] + 1}' gibt es dort nicht")
            koepfe = _geraet_kopfzahl(fx, get_channels_for_patched(fx),
                                      color_head_count_for_channels,
                                      move_head_count_for_channels)
            if koepfe >= 2 and n != koepfe:
                return {}, (f"Gerät {fid} hat {koepfe} Köpfe, aber {n} "
                            f"'{attribute}'-Kanäle — welcher davon zu K"
                            f"{hs[0] + 1} gehört, ist nicht eindeutig "
                            f"(typischer Fall: ein gemeinsamer Master plus je "
                            f"Kopf einer). Kopf-Ziele gehen hier über Pan/Tilt/"
                            f"Farbe")
            zu_gross = [h for h in hs if h >= n]
            if zu_gross:
                return {}, (f"Gerät {fid} hat für '{attribute}' {n} Köpfe "
                            f"({_kopf_spanne(fx, n)}) — K{zu_gross[0] + 1} "
                            f"gibt es dort nicht")
    validator = getattr(state, "validate_head_restrictions", None)
    if callable(validator) and counter is not None:
        try:
            # Die EINE Quelle fuer die Verwerfungsregeln (u.a. „alle Koepfe
            # genannt = ganzes Geraet"). Ein leeres Ergebnis heisst hier also
            # geraeteweit schreiben — und ist nach der Pruefung oben kein
            # verschluckter Fehlgriff mehr, sondern genau das Gemeinte.
            return validator(typed, count_heads=counter) or {}, None
        except Exception:
            pass
    return typed, None


# ── CommandResult ────────────────────────────────────────────────────────────

@dataclass
class CommandResult:
    ok: bool
    message: str


class Command:
    def execute(self, state) -> CommandResult:
        raise NotImplementedError


# ── Konkrete Commands ────────────────────────────────────────────────────────

@dataclass
class SetValueCommand(Command):
    selection: SelectionExpr
    attribute: str
    value_pct: int | None = None
    value_raw: int | None = None

    def execute(self, state) -> CommandResult:
        try:
            all_fids = [f.fid for f in state.get_patched_fixtures()]
            # Eine im Kommando GENANNTE Selektion meint ganze Geraete und hebt
            # eine bestehende Kopf-Einschraenkung damit auf — der Fallback auf
            # die gespeicherte (geklickte) Auswahl darf kopf-fein sein…
            if self.selection.is_empty():
                fids = _get_selection(state)
                heads = _selection_heads(state, self.attribute)
            else:
                fids = self.selection.resolve(all_fids)
                # …ausser der Kopf wurde ausdruecklich MITGETIPPT (`1:2 @ 50`).
                heads, fehler = _typed_heads(state, self.selection,
                                             self.attribute, all_fids)
                if fehler:
                    return CommandResult(False, fehler)
            if not fids:
                # FM-51: eine reine Weiss-Auswahl ist NICHT „nichts gewaehlt" —
                # der Befehl bedient die Weiss-Achse nur nicht (kein Schreiben).
                if self.selection.is_empty() and not _auswahl_leer(state):
                    return CommandResult(False, "Nur Weiß-Segmente gewählt")
                return CommandResult(False, "Keine Fixtures selektiert")
            # UI-146: eine Begrenzung nicht still schlucken ('1 @ 300').
            begrenzt = ""
            if self.value_pct is not None:
                pct = max(0, min(100, int(self.value_pct)))
                if pct != int(self.value_pct):
                    begrenzt = f" (auf {pct} % begrenzt)"
                val = int(round(pct * 255 / 100))
            else:
                val = max(0, min(255, int(self.value_raw or 0)))
                if val != int(self.value_raw or 0):
                    begrenzt = f" (auf {val} begrenzt)"
            geschrieben = 0
            for fid in fids:
                # Kein Eintrag = geraeteweit (FM-17: head=None), byte-identisch
                # zum Bestand. „Kopf 1" ist seit der Kopf-Karte etwas anderes.
                for head in (sorted(heads[fid]) if heads.get(fid) else (None,)):
                    state.set_programmer_value(fid, self.attribute, val, head=head)
                    geschrieben += 1
            if not self.selection.is_empty():
                # UI-146 (6): die GETIPPTE Auswahl auch sichtbar machen — wie
                # an Pulten waehlt '1 thru 5 @ 80' bzw. 'all @ full' die
                # Geraete mit; frueher standen die Werte im Programmer, die
                # Geraeteliste zeigte aber „Kein Gerät ausgewählt".
                _auswahl_uebernehmen(state, self.selection, all_fids, fids)
            koepfe = f" ({geschrieben} Koepfe)" if geschrieben != len(fids) else ""
            return CommandResult(True,
                                 f"{len(fids)}x {self.attribute}={val}{koepfe}"
                                 f"{begrenzt}")
        except Exception as e:
            return CommandResult(False, f"SetValue Fehler: {e}")


@dataclass
class SelectionCommand(Command):
    """Nur Selektion ohne Wert (z.B. '1 thru 5')."""
    selection: SelectionExpr

    def execute(self, state) -> CommandResult:
        try:
            all_fids = [f.fid for f in state.get_patched_fixtures()]
            fids = self.selection.resolve(all_fids)
            zellen = self.selection.cell_strings(all_fids)
            setter = getattr(state, "set_selected_cells", None)
            if self.selection.cells:
                # Kopf-Ziele getippt -> die FEINE Auswahl setzen. Ueber
                # _set_selection ginge die Kopf-Information verloren:
                # set_selected_fids waehlt jedes fid als GANZES Geraet.
                if not callable(setter):
                    # Kein stiller Rueckfall auf „ganze Geraete": der Nutzer hat
                    # den Kopf ausdruecklich genannt. Erreichbar nur mit
                    # Minimal-States (Werkzeuge/Stubs) — die echte App bringt
                    # den Vertrag mit.
                    return CommandResult(
                        False, "Dieser Zustand kennt keine Kopf-Auswahl "
                               "(set_selected_cells fehlt)")
                setter(zellen)
            else:
                _set_selection(state, fids)
            if not fids:
                return CommandResult(True, "Selektion leer")
            # Ohne Kopf-Ziele bleibt die Meldung wortgleich zum Bestand.
            # FM-14b: die Modelle kommen aus DEM state, den dieser Befehl
            # bekommen hat — nicht aus dem globalen Zustand daneben.
            liste = (_short_cells(zellen, _head_beschriftung(state))
                     if self.selection.cells else _short_list(fids))
            return CommandResult(True, f"Selektiert: {len(fids)} ({liste})")
        except Exception as e:
            return CommandResult(False, f"Selektion Fehler: {e}")


@dataclass
class ClearCommand(Command):
    def execute(self, state) -> CommandResult:
        try:
            state.clear_programmer()
            _set_selection(state, [])
            return CommandResult(True, "Programmer geleert")
        except Exception as e:
            return CommandResult(False, f"Clear Fehler: {e}")


def _transport_ohne_liste(state, aktion: str, anzeige: str) -> CommandResult:
    """UI-66: ``go``/``back`` OHNE Nummer treffen die Transport-Ziel-Liste
    (gewaehlte, wenn auf einem Executor; sonst erster Executor der aktuellen Page
    mit Liste; ...) — dieselbe wie Leertaste, Web und OSC. Regel zentral in
    src/core/cueliste_ziel.py. ok=False, wenn die Liste kein Licht macht."""
    from src.core.cueliste_ziel import (bediene_cueliste, liegt_auf_executor,
                                        listen_name)
    stack = bediene_cueliste(state, aktion)
    if stack is None:
        return CommandResult(False, "Keine Cueliste vorhanden")
    msg = f"{anzeige} „{listen_name(stack)}“"
    if not liegt_auf_executor(state, stack):
        return CommandResult(
            False, msg + " — keine Cueliste liegt auf einem Executor, kein Licht")
    return CommandResult(True, msg)


@dataclass
class GoCommand(Command):
    # UI-66: None = ohne Nummer -> Transport-Ziel-Liste; Zahl = Executor-Slot.
    slot: int | None = None

    def execute(self, state) -> CommandResult:
        try:
            if self.slot is None:
                return _transport_ohne_liste(state, "go", "GO")
            # Executor-Slots sind 1-basiert; get_executor(0) wuerde per
            # Python-Negativindex den LETZTEN Executor treffen.
            if self.slot < 1:
                return CommandResult(False, f"Ungültiger Executor {self.slot} (1-basiert)")
            pe = state.playback_engine
            if pe is None:
                return CommandResult(False, "Kein Playback-Engine")
            ex = pe.get_executor(self.slot)
            ex.press_btn("go")
            return CommandResult(True, f"GO Exec {self.slot}")
        except Exception as e:
            return CommandResult(False, f"GO Fehler: {e}")


@dataclass
class BackCommand(Command):
    # UI-66: None = ohne Nummer -> Transport-Ziel-Liste; Zahl = Executor-Slot.
    slot: int | None = None

    def execute(self, state) -> CommandResult:
        try:
            if self.slot is None:
                return _transport_ohne_liste(state, "back", "BACK")
            if self.slot < 1:   # 1-basiert; 0 waere Negativindex (letzter Executor)
                return CommandResult(False, f"Ungültiger Executor {self.slot} (1-basiert)")
            pe = state.playback_engine
            if pe is None:
                return CommandResult(False, "Kein Playback")
            ex = pe.get_executor(self.slot)
            ex.press_btn("back")
            return CommandResult(True, f"BACK Exec {self.slot}")
        except Exception as e:
            return CommandResult(False, f"BACK Fehler: {e}")


@dataclass
class StopCommand(Command):
    slot: int | None = None

    def execute(self, state) -> CommandResult:
        try:
            pe = state.playback_engine
            if pe is None:
                return CommandResult(False, "Kein Playback")
            if self.slot is None:
                # „Stop All" = Panik-Superset (wie der STOP_ALL-Button): Cuestacks UND
                # FunctionManager-Funktionen (getoggelte Szenen/EFX/Programmer-Matrizen).
                pe.stop_all()
                try:
                    state.function_manager.stop_all()
                except Exception:
                    pass
                return CommandResult(True, "Stop All")
            if self.slot < 1:   # 1-basiert; 0 waere Negativindex (letzter Executor)
                return CommandResult(False, f"Ungültiger Executor {self.slot} (1-basiert)")
            ex = pe.get_executor(self.slot)
            ex.press_btn("stop")
            return CommandResult(True, f"Stop Exec {self.slot}")
        except Exception as e:
            return CommandResult(False, f"Stop Fehler: {e}")


@dataclass
class BlackoutCommand(Command):
    def execute(self, state) -> CommandResult:
        try:
            om = state.output_manager
            new_val = not bool(getattr(om, "_blackout", False))
            om.set_blackout(new_val)
            if not new_val and bool(getattr(om, "blackout", False)):
                # VCB-43: der Schalter ist aus, aber eine VC-Taste haelt noch.
                return CommandResult(
                    True, "Blackout AUS — eine gehaltene Taste hält noch dunkel")
            return CommandResult(True, "Blackout " + ("AN" if new_val else "AUS"))
        except Exception as e:
            return CommandResult(False, f"Blackout Fehler: {e}")


@dataclass
class RecordCueCommand(Command):
    number: float = 1.0

    def execute(self, state) -> CommandResult:
        try:
            stacks = getattr(state, "cue_stacks", [])
            if not stacks:
                return CommandResult(False, "Keine Cueliste vorhanden")
            # UI-62: gewaehlte Cueliste des Playbacks (Rueckfall: erste).
            wahl = getattr(state, "aufnahme_cueliste", None)
            stack = (wahl() if callable(wahl) else None) or stacks[0]
            if any(abs(c.number - float(self.number)) < 0.001
                   for c in getattr(stack, "cues", ())):
                # UI-147 (3): keine zweite Cue mit derselben Nummer.
                return CommandResult(
                    False, f"Cue {self.number:g} gibt es in „{stack.name}“ "
                    f"schon — andere Nummer, z. B. 'record cue "
                    f"{float(self.number) + 0.1:g}'")
            cue = state.record_cue(stack, float(self.number),
                                   f"Cue {self.number}")
            return CommandResult(
                True, f"Cue {self.number} in „{stack.name}“ aufgenommen")
        except Exception as e:
            return CommandResult(False, f"Record Fehler: {e}")


@dataclass
class RecordSceneCommand(Command):
    name: str = ""

    def execute(self, state) -> CommandResult:
        try:
            from src.core.engine.scene import Scene
            from src.core.app_state import get_channels_for_patched
            prog = getattr(state, "programmer", {})
            if not prog:
                return CommandResult(False, "Programmer leer — nichts zu speichern")
            scene = Scene(name=self.name or "Neue Szene")
            # Map (fid, attribute) -> (fid, 1-basierte Kanal-Nr.) -> value
            patched_by_fid = {f.fid: f for f in state.get_patched_fixtures()}
            count = 0
            for fid, attrs in prog.items():
                fixture = patched_by_fid.get(fid)
                if not fixture:
                    continue
                try:
                    chans = get_channels_for_patched(fixture)
                except Exception:
                    chans = []
                attr_to_ch = {ch.attribute: ch.channel_number for ch in chans}
                for attr, val in attrs.items():
                    ch_no = attr_to_ch.get(attr)
                    if ch_no is None:
                        continue
                    scene.set_value(fid, int(ch_no), int(val))
                    count += 1
            fm = getattr(state, "function_manager", None)
            if fm is not None:
                try:
                    if hasattr(fm, "add"):
                        fm.add(scene)
                    elif hasattr(fm, "add_function"):
                        fm.add_function(scene)
                except Exception as e:
                    print(f"[cmdline] scene add error: {e}")
            return CommandResult(True, f"Scene '{scene.name}' gespeichert ({count} Werte)")
        except Exception as e:
            return CommandResult(False, f"Scene-Record Fehler: {e}")


@dataclass
class PageCommand(Command):
    page: int | None = None    # 1-basiert (Anzeige)
    delta: int = 0             # +1 / -1

    def execute(self, state) -> CommandResult:
        try:
            pe = state.playback_engine
            if pe is None:
                return CommandResult(False, "Kein Playback")
            if self.page is not None:
                pe.set_page(max(0, self.page - 1))
            else:
                pe.set_page(pe.current_page + self.delta)
            return CommandResult(True, f"Page {pe.current_page + 1}")
        except Exception as e:
            return CommandResult(False, f"Page Fehler: {e}")


@dataclass
class HighlightCommand(Command):
    def execute(self, state) -> CommandResult:
        try:
            # FM-51: „alle" nur bei WIRKLICH leerer Auswahl — eine reine
            # Weiss-Auswahl macht nur ihre Segmente hell, nie das ganze Rig.
            sel = _get_ziel_fids(state, rueckfall="alle")
            for fid in sel:
                state.set_programmer_value(fid, "intensity", 255)
                state.set_programmer_value(fid, "color_r", 255)
                state.set_programmer_value(fid, "color_g", 255)
                state.set_programmer_value(fid, "color_b", 255)
            segmente = 0
            for fid in _nur_weiss_fids(state):
                for seg in sorted(state.selected_weiss_for(fid)):
                    if not state.weiss_setzen(fid, seg, 255):
                        continue
                    segmente += 1
                    # Geteilter Master-Dimmer: ohne ihn bliebe das Segment
                    # dunkel (Farbe macht nicht von selbst hell).
                    # FM-46: ueber weiss_dimmer_setzen — verankert die
                    # uebrigen Dimmer, wenn dieser der Basis-Schluessel ist.
                    state.weiss_dimmer_setzen(fid, seg, 255)
            if segmente:
                return CommandResult(
                    True, f"Highlight {len(sel)} Fixtures, {segmente} Weiß-Segmente")
            return CommandResult(True, f"Highlight {len(sel)} Fixtures")
        except Exception as e:
            return CommandResult(False, f"Highlight Fehler: {e}")


@dataclass
class LowlightCommand(Command):
    def execute(self, state) -> CommandResult:
        try:
            # FM-51: ausgenommen ist JEDES Geraet, auf das die Auswahl verweist
            # — auch eines, das nur ueber Weiss-Segmente gewaehlt ist.
            sel = set(_referenzierte_fids(state))
            count = 0
            for f in state.get_patched_fixtures():
                if f.fid not in sel:
                    state.set_programmer_value(f.fid, "intensity", 76)
                    count += 1
            return CommandResult(True, f"Lowlight {count} Fixtures")
        except Exception as e:
            return CommandResult(False, f"Lowlight Fehler: {e}")


@dataclass
class ErrorCommand(Command):
    message: str

    def execute(self, state) -> CommandResult:
        return CommandResult(False, self.message)


# ── Attribut-Mapping ─────────────────────────────────────────────────────────

ATTR_MAP = {
    "intensity": "intensity", "dim": "intensity",
    "r": "color_r", "red": "color_r",
    "g": "color_g", "green": "color_g",
    "b": "color_b", "blue": "color_b",
    "w": "color_w", "white": "color_w",
    "pan": "pan", "tilt": "tilt",
    "zoom": "zoom", "focus": "focus",
    "strobe": "shutter", "shutter": "shutter",
}


# ── Hilfsfunktionen ──────────────────────────────────────────────────────────

def _head_beschriftung(state):
    """Kopf-Beschriftung ``(fid, head, kurz=…)`` aus DEM uebergebenen State
    (FM-14b).

    Die Command-Line arbeitet grundsaetzlich auf dem ``state``, den sie bekommen
    hat (Test-Fakes, zweite Instanz); ein Griff nach ``get_state()`` waere hier
    eine zweite Quelle — die Geraete kommen deshalb ausdruecklich aus DIESEM
    State.

    **Kein Rueckfall auf „kein Geraet bekannt".** Gerufen wird erst, nachdem
    ``state.get_patched_fixtures()`` fuer die fid-Aufloesung schon geliefert hat
    — ein Fehler ist hier also kein Normalfall, sondern ein kaputter State, und
    der Aufrufer macht ihn als Fehlermeldung sichtbar. Ein stiller Rueckfall
    waere eine zweite Beschriftungsregel an der Stelle, an der FM-14b gerade die
    zweite Regel entfernt.
    """
    from src.core.app_state import head_labeller
    return head_labeller(state.get_patched_fixtures())


def _short_cells(cells: list[str], beschriften, limit: int = 8) -> str:
    """Zellen fuer die Statuszeile — ``"2:1"`` wird zu ``"2·K2"``, weil jede
    Oberflaeche den Kopf 1-basiert beschriftet. Wer hier den rohen Zellwert
    zeigte, wuerde dem Nutzer eine andere Kopf-Nummer melden, als er getippt hat.

    FM-14b: WIE der Kopf heisst, sagt ``beschriften`` — die EINE Quelle
    (``app_state.head_labeller``), aus der auch Programmer, Gruppen-Raster und
    EFX-Liste ihre Namen holen. Am Pixel-Kopf meldet die Statuszeile damit
    ``1·P3`` statt ``1·K4`` — und heisst das Segment so, wie die Geraeteliste
    daneben es nennt.

    ★ Und **nur** dort, wo es das Segment gibt: die getippte Nummer wird hier
    nicht geprueft, ``1:21`` erreicht diese Zeile also auch an einem Geraet mit
    20 Baenken. ``P20`` waere der Name eines Segments, das der Spiider nicht hat
    — und stuende zwei Zeilen neben der Fehlermeldung, die dieselbe Eingabe
    ausdruecklich als ``K21`` (= die getippte Nummer) zurueckgibt. Die Kopfzahl
    steckt deshalb in ``head_labeller``.
    """
    def _label(z: str) -> str:
        fid, _sep, head = z.partition(":")
        if not head:
            return fid
        return f"{fid}·{beschriften(int(fid), int(head), kurz=True)}"
    if len(cells) <= limit:
        return ",".join(_label(z) for z in cells)
    head = ",".join(_label(z) for z in cells[:limit])
    return f"{head},...(+{len(cells) - limit})"


def _short_list(fids: list[int], limit: int = 8) -> str:
    if not fids:
        return ""
    if len(fids) <= limit:
        return ",".join(str(x) for x in fids)
    head = ",".join(str(x) for x in fids[:limit])
    return f"{head},...(+{len(fids) - limit})"


# ── Parser ───────────────────────────────────────────────────────────────────

def parse(text: str) -> Command:
    """Parse einen Befehls-String und liefert ein Command-Objekt."""
    try:
        tokens = tokenize(text)
    except Exception as e:
        return ErrorCommand(f"Lexer-Fehler: {e}")

    pos = 0

    def peek() -> Token:
        return tokens[pos] if pos < len(tokens) else tokens[-1]

    def advance() -> Token:
        nonlocal pos
        t = tokens[pos]
        if pos < len(tokens) - 1:
            pos += 1
        return t

    def consume_number():
        t = peek()
        if t.type == TokenType.NUMBER:
            advance()
            try:
                if "." in t.value:
                    return float(t.value)
                return int(t.value)
            except ValueError:
                return None
        return None

    # ── Verben am Anfang ────────────────────────────────────────────────────
    t = peek()
    if t.type == TokenType.KEYWORD:
        kw = t.value
        if kw in ("clear", "cl"):
            advance()
            return ClearCommand()
        if kw in ("blackout", "bo"):
            advance()
            return BlackoutCommand()
        if kw in ("highlight", "hi"):
            advance()
            return HighlightCommand()
        if kw in ("lowlight", "lo"):
            advance()
            return LowlightCommand()
        if kw in ("go", "g"):
            advance()
            n = consume_number()
            # `is not None` statt Falsy-Check: `go 0`/`stop 0` fiel sonst still auf
            # den Default (Slot 1 bzw. Stop-ALL!) statt als ungueltig zu gelten.
            # UI-66: ohne Nummer -> Transport-Ziel-Liste (slot None, cueliste_ziel.py).
            return GoCommand(slot=int(n) if n is not None else None)
        if kw == "back":
            advance()
            n = consume_number()
            return BackCommand(slot=int(n) if n is not None else None)
        if kw == "stop":
            advance()
            n = consume_number()
            return StopCommand(slot=int(n) if n is not None else None)
        if kw == "page":
            advance()
            nxt = peek()
            if nxt.type == TokenType.OPERATOR and nxt.value == "+":
                advance()
                return PageCommand(delta=+1)
            if nxt.type == TokenType.OPERATOR and nxt.value == "-":
                advance()
                return PageCommand(delta=-1)
            if nxt.type == TokenType.KEYWORD and nxt.value == "next":
                advance()
                return PageCommand(delta=+1)
            if nxt.type == TokenType.KEYWORD and nxt.value == "prev":
                advance()
                return PageCommand(delta=-1)
            n = consume_number()
            return PageCommand(page=int(n) if n else 1)
        if kw == "record":
            advance()
            sub = peek()
            if sub.type == TokenType.KEYWORD and sub.value == "cue":
                advance()
                n = consume_number()
                return RecordCueCommand(number=float(n) if n is not None else 1.0)
            if sub.type == TokenType.KEYWORD and sub.value == "scene":
                advance()
                nm_t = peek()
                name = ""
                # CELL steht hier mit in der Liste, damit ein Szenen-Name der
                # Form `1:2` weiter als Name durchgeht (vor FM-9/A8 war das ein
                # gewoehnliches Wort-Token) — sonst hiesse die Szene still
                # "Neue Szene".
                if nm_t.type == TokenType.STRING:
                    name = advance().value
                elif nm_t.type in (TokenType.KEYWORD, TokenType.CELL):
                    name = advance().value
                return RecordSceneCommand(name=name)
            return RecordCueCommand()

    # ── Selektion parsen ────────────────────────────────────────────────────
    sel = SelectionExpr()
    if peek().type == TokenType.KEYWORD and peek().value == "all":
        advance()
        sel.all_fixtures = True
        if peek().type == TokenType.CELL:
            # Sonst faende die Zelle keinen Verbraucher mehr und fiele STILL
            # weg: `all 1:2 @ 50` haette alle Geraete voll aufgezogen.
            return ErrorCommand(
                f"'all' und ein Kopf-Ziel ('{peek().value}') widersprechen sich "
                f"— entweder alle Geräte oder einzelne Köpfe")
    else:
        # UI-146 (5): zuletzt gelesene Zahl/Spanne ohne Operator dahinter —
        # '1 thru 5 80' nahm die 80 sonst still als weiteres Geraet.
        letzte_zahl: str | None = None
        while True:
            tt = peek()
            # Nachbesserung: auch nach einem Kopf ('1:2 3') oder einem Abzug
            # ('1 thru 10 - 5 60') nahm die Schleife die naechste Zahl still auf.
            if (tt.type in (TokenType.NUMBER, TokenType.CELL)
                    and letzte_zahl is not None):
                if tt.type == TokenType.CELL:
                    return ErrorCommand(
                        f"Zwischen '{letzte_zahl}' und '{tt.value}' fehlt '+' "
                        f"— Beispiel: '{letzte_zahl} + {tt.value}'")
                if letzte_zahl[:1] in ("-", "m"):
                    return ErrorCommand(
                        f"Nach '{letzte_zahl}' fehlt vor '{tt.value}' ein '@' "
                        f"oder '+' — Beispiel: '1 thru 10 {letzte_zahl} @ "
                        f"{tt.value}'")
                return ErrorCommand(
                    f"Zwischen '{letzte_zahl}' und '{tt.value}' fehlt '@' oder "
                    f"'+' — Beispiel: '{letzte_zahl} @ {tt.value}' (Wert) oder "
                    f"'{letzte_zahl} + {tt.value}' (weiteres Gerät)")
            if tt.type not in (TokenType.NUMBER, TokenType.CELL):
                letzte_zahl = None
            if tt.type == TokenType.CELL:
                advance()
                letzte_zahl = tt.value
                fid_s, _sep, head_s = tt.value.partition(":")
                fid, kopf = int(fid_s), int(head_s)
                if kopf < 1:
                    return ErrorCommand(
                        f"Kopf-Nummern sind 1-basiert — '{tt.value}' gibt es "
                        f"nicht (der erste Kopf ist '{fid}:1')")
                if peek().type == TokenType.KEYWORD and peek().value == "thru":
                    return ErrorCommand(
                        f"'thru' geht nicht über Köpfe — einzeln nennen: "
                        f"'{fid}:{kopf} + {fid}:{kopf + 1}'")
                sel.cells.append((fid, kopf - 1))   # Anzeige 1-basiert -> Zelle 0-basiert
            elif tt.type == TokenType.NUMBER:
                start = int(advance().value)
                letzte_zahl = str(start)
                if peek().type == TokenType.KEYWORD and peek().value == "thru":
                    advance()
                    nn = consume_number()
                    if nn is None:
                        # UI-146 (5): '1 thru' waehlte frueher still nur Geraet 1.
                        return ErrorCommand(
                            f"'thru' ohne Ende — Beispiel: '{start} thru "
                            f"{start + 4}'")
                    sel.ranges.append((start, int(nn)))
                    letzte_zahl = f"{start} thru {int(nn)}"
                else:
                    sel.add.append(start)
            elif tt.type == TokenType.OPERATOR and tt.value == "+":
                advance()
                continue
            elif tt.type == TokenType.OPERATOR and tt.value == "-":
                advance()
                if peek().type == TokenType.CELL:
                    # Ohne diesen Riegel kehrte sich das Minus STILL um:
                    # consume_number() liefert bei einer Zelle None, die Zelle
                    # bliebe stehen und der naechste Schleifendurchlauf haette
                    # sie ADDIERT — `1 thru 4 - 2:1` haette Kopf 2 also
                    # hinzugefuegt statt abgezogen.
                    return ErrorCommand(
                        f"Ein einzelner Kopf lässt sich nicht abziehen "
                        f"('-{peek().value}') — nenne die gewünschten Köpfe "
                        f"direkt: '1:1 + 1:3'")
                nn = consume_number()
                if nn is None:
                    return ErrorCommand(
                        f"'{tt.value}' ohne Gerät — Beispiel: '1 thru 10 - 5'")
                sel.excludes.append(int(nn))
                letzte_zahl = f"{tt.value} {int(nn)}"
            elif tt.type == TokenType.KEYWORD and tt.value == "plus":
                advance()
                continue
            elif tt.type == TokenType.KEYWORD and tt.value == "minus":
                advance()
                if peek().type == TokenType.CELL:
                    return ErrorCommand(          # wie beim '-'-Operator
                        f"Ein einzelner Kopf lässt sich nicht abziehen "
                        f"('minus {peek().value}') — nenne die gewünschten "
                        f"Köpfe direkt: '1:1 + 1:3'")
                nn = consume_number()
                if nn is None:
                    return ErrorCommand(
                        f"'{tt.value}' ohne Gerät — Beispiel: '1 thru 10 - 5'")
                sel.excludes.append(int(nn))
                letzte_zahl = f"{tt.value} {int(nn)}"
            else:
                break

    # ── Wert-Teil ───────────────────────────────────────────────────────────
    tt = peek()
    # UI-147 (4): 'at' (steht in lexer.KEYWORDS) gilt wie '@' — frueher wurde
    # '1 thru 5 at 80' still zur reinen Auswahl, der Wert ging verloren.
    if (tt.type == TokenType.OPERATOR and tt.value == "@") or (
            tt.type == TokenType.KEYWORD and tt.value == "at"):
        advance()
        nt = peek()
        if nt.type == TokenType.KEYWORD and nt.value in ("full", "ff"):
            advance()
            return SetValueCommand(sel, "intensity", value_pct=100)
        if nt.type == TokenType.KEYWORD and nt.value == "off":
            advance()
            return SetValueCommand(sel, "intensity", value_pct=0)
        n = consume_number()
        if n is not None:
            return SetValueCommand(sel, "intensity", value_pct=int(n))
        return ErrorCommand("'@' ohne Wert — Beispiel: '1 thru 5 @ 80'")

    # attribute name + number (z.B. "1 thru 5 r 200")
    if tt.type == TokenType.KEYWORD and tt.value in ATTR_MAP:
        attr = ATTR_MAP[advance().value]
        n = consume_number()
        if n is None:
            return ErrorCommand(f"'{attr}' ohne Wert — Beispiel: '1 r 200'")
        return SetValueCommand(sel, attr, value_raw=int(n))

    # Nur Selektion
    if not sel.is_empty():
        rest = peek()
        if rest.type != TokenType.EOF:
            # UI-146 (5): ein unverstandener Rest wurde frueher still
            # verworfen und nur die Auswahl gesetzt.
            return ErrorCommand(
                f"'{rest.value}' nach der Auswahl nicht verstanden — "
                f"Beispiel: '1 thru 5 @ 80' oder '1 thru 5 r 200'")
        return SelectionCommand(sel)

    # Empty / unknown
    raw = (text or "").strip()
    if not raw:
        return ErrorCommand("Leerer Befehl")
    return ErrorCommand(
        f"Unbekannter Befehl: '{raw}'. "
        "Tipp: '1 thru 5 @ 80'  'all @ full'  '1:2 @ 50' (Kopf 2)  "
        "'go 1'  'page 2'  'clear'"
    )


def execute(text: str, state) -> CommandResult:
    """Hauptentry: parse + execute. Liefert immer ein CommandResult."""
    try:
        cmd = parse(text)
        result = cmd.execute(state)
        if isinstance(result, CommandResult):
            return result
        return CommandResult(True, str(result))
    except Exception as e:
        return CommandResult(False, f"Fehler: {e}")
