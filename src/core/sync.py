"""StateSync - Zentrale Validierung und Event-Verteilung.

Ein einziger Event-Bus fuer alle State-Aenderungen.
Validator prueft + repariert die App in einem Pass.

Wird beim Show-Laden automatisch ausgefuehrt; kann manuell via
Menue "Show pruefen & reparieren..." oder F5 angestossen werden.
"""
from __future__ import annotations
import weakref
from typing import Callable
from enum import Enum

try:
    # Prueft, ob das C++-Backing eines Qt-Widgets noch lebt (STAB-03-Guard unten).
    from shiboken6 import isValid as _qt_is_valid
except Exception:  # pragma: no cover - PySide6/shiboken ist im App-Run immer da
    _qt_is_valid = None


def _ist_umbenennung(alt: str | None, neu: str | None) -> bool:
    """Ist der Unterschied zweier Modusnamen bloss ein Zusatz — in BEIDE
    Richtungen?

    UXT-08 fuehrte diese Pruefung ein, aber nur einseitig (`alt in neu`), also
    nur fuer ANGEHAENGTE Zusaetze: „34-Kanal" -> „34-Kanal (Professional DMX)".

    ★ Der umgekehrte Fall ist kein Exot, sondern der Regelfall jedes
    Reifegrad-Vermerks: „… (ungeprueft)", „(Beta)", „(vorlaeufig)" stehen im
    Namen, solange etwas unbestaetigt ist, und VERSCHWINDEN, sobald es geprueft
    ist. Einseitig geprueft meldete genau das „Mode fehlt" — ein Fehlalarm
    ausgerechnet in dem Moment, in dem sich ein Profil VERBESSERT.

    Bewusst weiterhin Teilstring und nicht Praefix: beide bekannten Faelle sind
    zwar Praefixe, aber eine Verschaerfung wuerde Umbenennungen mit
    vorangestelltem Zusatz stillschweigend zu „fehlt" machen. Der Preis ist ein
    seltenes falsch-positives „umbenannt" („34-Kanal" ⊂ „134-Kanal"); das
    betrifft nur den MELDUNGSTEXT, beide Zweige reparieren identisch.
    """
    a = (alt or "").strip().lower()
    b = (neu or "").strip().lower()
    if not a or not b:
        return False
    return a in b or b in a


# =============================================================================
# Event Bus
# =============================================================================

class SyncEvent(str, Enum):
    PATCH_CHANGED = "patch_changed"            # Fixtures hinzugefuegt/entfernt
    PROGRAMMER_CHANGED = "programmer_changed"  # Programmer-Werte aktualisiert
    DMX_CHANGED = "dmx_changed"                # Direktes Universe-Update (Simple Desk)
    PALETTE_CHANGED = "palette_changed"        # Paletten erstellt/geaendert
    FUNCTION_CHANGED = "function_changed"      # Funktionen erstellt/gestartet/gestoppt
    GROUP_CHANGED = "group_changed"            # Fixture-Gruppen erstellt/geaendert/geloescht
    CUE_STACK_CHANGED = "cue_stack_changed"    # CueStacks geaendert
    OUTPUT_CONFIG_CHANGED = "output_config_changed"  # Enttec/ArtNet/sACN
    SHOW_LOADED = "show_loaded"
    SHOW_SAVED = "show_saved"
    SELECTION_CHANGED = "selection_changed"    # Programmer-Geraeteauswahl geaendert
    LIVE_VIEW_CHANGED = "live_view_changed"    # Live-View-Layout (Positionen/Zoom/Grid) geaendert
    LASER_ARMED_CHANGED = "laser_armed_changed"  # Laser scharf/unscharf/Not-Aus (LAS-10) — Anzeige-Sync
    LASER_ESTOP = "laser_estop"                # Laser-NOT-AUS ausgelöst (UXT-09) oder gelöst (LAS-36, Daten False) — Zustand: AppState.laser_estop_active
    REFRESH_ALL = "refresh_all"                # Globale "Alle neu laden"
    # Codex-Review #1078: Show-Inhalt geaendert, fuer den es kein eigenes Event
    # gibt (Klonen in Grundwerte und Konsolen-Tasten). Gehoert nur dem Auto-Save.
    SHOW_INHALT_CHANGED = "show_inhalt_changed"


def _name_von(cb) -> str:
    """Name eines Abonnenten fuer die Fehlerzeile — wirft nie.

    LAS-36: ``repr`` der Methode eines abgebauten Fensters wirft selbst
    („Internal C++ object already deleted“). Frueher stand ``repr(cb)`` als
    Vorgabewert im ``getattr`` und wurde IMMER ausgewertet; der Fehler brach
    ``emit`` mitten in der Fehlerbehandlung ab, und alle Abonnenten dahinter
    bekamen das Ereignis nicht (z. B. „Laser-NOT-AUS geloest“)."""
    try:
        name = getattr(cb, "__name__", None)
        return str(name) if name else repr(cb)
    except Exception:
        return "<Abonnent>"


class StateSync:
    """Single point of state change notifications across the whole app."""

    def __init__(self):
        self._subscribers: dict[SyncEvent, list[Callable]] = {ev: [] for ev in SyncEvent}

    def subscribe(self, event: SyncEvent, callback: Callable):
        """Abonniere ein Event. Callback wird mit (event, data) aufgerufen.

        Doppelte Anmeldungen desselben Callbacks fuer dasselbe Event werden
        verhindert (Idempotenz).
        """
        if event not in self._subscribers:
            self._subscribers[event] = []
        if callback not in self._subscribers[event]:
            self._subscribers[event].append(callback)

    def unsubscribe(self, event: SyncEvent, callback: Callable):
        if event in self._subscribers and callback in self._subscribers[event]:
            self._subscribers[event].remove(callback)

    def subscribe_widget(self, event: SyncEvent, widget, callback: Callable):
        """Wie subscribe(), aber an die Lebenszeit eines QWidgets gebunden:
        beim destroyed()-Signal des Widgets wird der Callback automatisch
        abgemeldet.

        Hintergrund (Crash-Klasse, siehe crash.log 2026-06): Views, die bei
        jedem Programmer-Layout-Wechsel neu gebaut werden (eingebettete
        EFX-/Matrix-/Paletten-Seiten, SnapFilePanel), subscriben mit Lambdas
        und wurden nie abgemeldet. Der naechste Emit lief dann in geloeschte
        Qt-Objekte (RuntimeError bis Access Violation).

        STAB-03: Qt loescht das C++-Objekt mitunter, BEVOR sein destroyed-Signal
        die Abmeldung ausloest. Ein Emit in genau diesem Fenster fasst ein totes
        Qt-Objekt an -> native Access Violation, die KEIN try/except faengt. Darum
        prueft ein Guard vor jedem Aufruf die Gueltigkeit des Widgets und ueber-
        springt + entfernt den Subscriber, wenn es schon weg ist. Rein additiv:
        fuer lebende Widgets unveraendert; ohne shiboken faellt es aufs alte
        Verhalten zurueck."""
        # WICHTIG: nur eine SCHWACHE Referenz aufs Widget halten — eine starke
        # (z. B. als Default-Arg) wuerde das Widget am Leben halten, dessen
        # destroyed nie feuern und ein Leak erzeugen.
        _wref = None
        if _qt_is_valid is not None:
            try:
                _wref = weakref.ref(widget)
            except TypeError:
                _wref = None  # nicht referenzierbar -> Verhalten wie subscribe()
        if _wref is not None and _qt_is_valid is not None:
            def guarded(ev, data, _ref=_wref, _valid=_qt_is_valid):
                w = _ref()
                if w is None or not _valid(w):
                    self.unsubscribe(event, guarded)
                    return
                callback(ev, data)
            registered = guarded
        else:
            registered = callback
        self.subscribe(event, registered)
        try:
            widget.destroyed.connect(lambda *_: self.unsubscribe(event, registered))
        except Exception:
            pass  # kein Qt-Objekt -> Verhalten wie subscribe()

    def emit(self, event: SyncEvent, data=None):
        """Emit an event to all subscribers. Errors don't break other subscribers."""
        subs = list(self._subscribers.get(event, []))
        for cb in subs:
            try:
                cb(event, data)
            except RuntimeError as e:
                # PySide6 wirft "Internal C++ object ... already deleted", wenn
                # ein Subscriber an einem zerstoerten Widget haengt (Zombie).
                # Selbstheilung: abmelden, damit kein weiterer Emit ins
                # geloeschte Objekt laeuft (Vorstufe der Access-Violation-
                # Crashes aus crash.log).
                # LAS-36: ebenso „Signal source has been deleted“ — so meldet
                # sich die Methode eines abgebauten Fensters, die nur ein Signal
                # weiterreicht (``MainWindow._laser_estop_melden``).
                text = str(e).lower()
                if "already deleted" in text or "has been deleted" in text:
                    self._toten_abmelden(event, cb)
                    print(f"[StateSync] toter Subscriber entfernt ({event.value}): {e}")
                else:
                    print(f"[StateSync] error in {_name_von(cb)} for {event.value}: {e}")
            except Exception as e:
                print(f"[StateSync] error in {_name_von(cb)} for {event.value}: {e}")

    def _toten_abmelden(self, event: SyncEvent, cb):
        """Entfernt genau dieses Objekt (Identitaet, kein Vergleich — der
        koennte ein geloeschtes Qt-Objekt anfassen). Wirft nie."""
        try:
            liste = self._subscribers.get(event)
            if liste is not None:
                liste[:] = [c for c in liste if c is not cb]
        except Exception:
            pass

    def refresh_all(self):
        """Broadcast: alle Views sollen sich frisch aus dem State aufbauen."""
        self.emit(SyncEvent.REFRESH_ALL, None)


_sync: StateSync | None = None


def get_sync() -> StateSync:
    """Globaler Singleton-Zugriff auf den Event-Bus."""
    global _sync
    if _sync is None:
        _sync = StateSync()
    return _sync


# =============================================================================
# Validation
# =============================================================================

class ValidationIssue:
    """Ein gefundenes Problem mit Severity, Ort und Nachricht."""

    def __init__(self, severity: str, location: str, message: str,
                 auto_fixed: bool = False, reparierbar: bool = False):
        self.severity = severity   # 'info', 'warn', 'error'
        self.location = location
        self.message = message
        self.auto_fixed = auto_fixed
        # VCB-44: nur gemeldet (``fix=False``), liesse sich aber reparieren —
        # der Dialog „Show prüfen“ bietet dafuer „Reparieren“ an, statt es
        # ungefragt zu tun.
        self.reparierbar = reparierbar

    def __str__(self):
        prefix = '[OK]' if self.auto_fixed else f'[{self.severity.upper()}]'
        return f"{prefix} {self.location}: {self.message}"

    def __repr__(self):
        return self.__str__()


BANNER_FEHLER = "#ff4444"
BANNER_WARNUNG = "#ffaa00"
BANNER_HINWEIS = "#58a6ff"


def banner_zusammenfassung(issues) -> tuple[str, str] | None:
    """Text und Farbe des „Issues"-Banners; ``None`` = nichts zu melden.

    Fehler und Warnungen wie bisher („N Issues", rot bzw. gelb). CDX-58: gibt
    es NUR Hinweise (Schwere ``info``, z. B. „Snaps widersprechen sich"),
    erscheint das Banner trotzdem — ruhiger gefaerbt und als „Hinweis"
    benannt. Vorher blieb so ein Befund unsichtbar, bis jemand von sich aus
    „Show pruefen & reparieren" oeffnete.
    """
    issues = list(issues or ())
    fehler = sum(1 for i in issues if getattr(i, "severity", "") == "error")
    warnungen = sum(1 for i in issues if getattr(i, "severity", "") == "warn")
    if fehler or warnungen:
        zeichen, farbe = ("!", BANNER_FEHLER) if fehler else ("*", BANNER_WARNUNG)
        # FM-83 Nr. 5: Deutsch und in der richtigen Zahl (vorher „1 Issues“).
        n = fehler + warnungen
        return f" {zeichen} {n} {'Problem' if n == 1 else 'Probleme'} ", farbe
    hinweise = sum(1 for i in issues if getattr(i, "severity", "") == "info"
                   and not getattr(i, "auto_fixed", False))
    if hinweise:
        wort = "Hinweis" if hinweise == 1 else "Hinweise"
        return f" i {hinweise} {wort} ", BANNER_HINWEIS
    return None


def validate_and_repair(state, fix: bool = True) -> list[ValidationIssue]:
    """Pruefe und repariere den App-State.

    Pruefungen:
    1. Jede PatchedFixture hat einen gueltigen FixtureProfile + Mode
    2. Wenn Mode nicht existiert: ersetze durch Mode mit passender Kanalanzahl
    3. Jedes Fixture hat eine gueltige Universe-Nummer (1-32)
    4. Address + ChannelCount darf 512 nicht ueberschreiten
    5. Keine Adress-Konflikte innerhalb eines Universe
    6. Programmer enthaelt nur fids von gepatchten Fixtures
    7. CueStack-Cues referenzieren nur gepatchte Fixtures
    8. Function-Manager Functions referenzieren nur gepatchte Fixtures
    9. VC-Knoepfe verweisen nur auf vorhandene Bibliothek-Snaps (nur Meldung)
    10. Blackout-Tasten haben ein gueltiges Ziel (VCB-44, nur Meldung)

    Returns: Liste von Issues. Wenn fix=True werden auto-fixable Issues behoben.
    Validation darf NIE crashen - alle Fehler werden abgefangen.
    """
    issues: list[ValidationIssue] = []

    try:
        from sqlalchemy import update
        from sqlalchemy.orm import Session
        from src.core.database import modus_wahl
        from src.core.database.fixture_db import engine as fdb_engine
        from src.core.database.models import FixtureProfile, PatchedFixture

        # Hole alle PatchedFixtures
        try:
            patched = state.get_patched_fixtures()
        except Exception as e:
            issues.append(ValidationIssue('error', 'AppState', f"get_patched_fixtures failed: {e}"))
            return issues

        valid_fids: set[int] = set()
        # FM-73: die Modi je Profil nur einmal lesen (32 gleiche Geraete =
        # eine Abfrage statt 32).
        modi_je_profil: dict = {}

        with Session(fdb_engine()) as s_fix:
            for f in patched:
                try:
                    fid = getattr(f, "fid", None)
                    label = getattr(f, "label", "?")
                    location = f"PatchedFixture[{fid}] '{label}'"

                    # ★★★ ZWEI FRAGEN, EINE MENGE — und ihre sicheren Richtungen
                    # zeigen gegeneinander (Review-Checkliste 18):
                    #
                    #   „EXISTIERT dieses Geraet im Patch?"  -> Loeschgrundlage
                    #      unten (:441/:469/:500 raeumen Programmer-, Cue- und
                    #      Szenenwerte fuer fids, die NICHT drinstehen).
                    #      Uebertreiben ist hier sicher: ein Geraet zu viel
                    #      heisst „ein verwaister Wert bleibt liegen".
                    #   „Ist seine KONFIGURATION in Ordnung?" -> das sind die
                    #      `issues` weiter unten. Untertreiben ist dort sicher.
                    #
                    # Bis 2026-09-06 beantwortete `valid_fids` beide: der
                    # `add` stand am ENDE des try, also NACH allen Pruefungen.
                    # Warf eine davon, wurde er nie erreicht — und das Geraet
                    # galt als nicht vorhanden. Die Folge war kein Hinweis,
                    # sondern ein LOESCHEN seiner Programmer-, Cue- und
                    # Szenenwerte, bei JEDEM `open_show`.
                    #
                    # ⚠️ Der Ausloeser lag real vor: in der Bibliothek des
                    # Betreibers stehen 2 doppelte `(fixture_id, name)`-
                    # Modus-Paare, und die Modus-Suche unten warf darauf
                    # `MultipleResultsFound` (behoben mit FM-73). Ein Geraet
                    # auf so einem Profil verlor seine Werte still.
                    #
                    # Deshalb steht der `add` jetzt HIER: das Geraet steht im
                    # Patch, damit sind seine Werte nicht verwaist — ob seine
                    # Konfiguration taugt, ist eine andere Frage und wird als
                    # `issue` gemeldet, nicht durch Loeschen beantwortet.
                    if fid is not None:
                        valid_fids.add(fid)

                    profile_id = getattr(f, "fixture_profile_id", None)
                    mode_name = getattr(f, "mode_name", "")
                    channel_count = getattr(f, "channel_count", 0)
                    universe = getattr(f, "universe", 0)
                    address = getattr(f, "address", 0)

                    # 1. Mode existiert?
                    #
                    # ★ FM-73: dieselbe Aufloesung wie ueberall sonst
                    # (`modus_wahl`, auch `app_state._resolve_mode`). Vorher
                    # standen hier eigene Abfragen per Name bzw. Kanalzahl,
                    # die bei mehreren Treffern eine Ausnahme warfen: bei
                    # gleichnamigen Modi (die liegen in echten Bibliotheken
                    # vor) und bei zwei Modi gleicher Kanalzahl (voellig
                    # normal). Die Folge war bei JEDEM Oeffnen eine
                    # Fehlerzeile, keine Reparatur, und die Pruefungen 2b-4
                    # fielen fuer das Geraet aus.
                    if profile_id not in modi_je_profil:
                        modi_je_profil[profile_id] = modus_wahl.modi_des_profils(
                            s_fix, profile_id)
                    modi = modi_je_profil[profile_id]
                    mode = modus_wahl.gleichnamiger_modus(
                        modi, mode_name, channel_count)
                    # FM-73 (Review): der Treffer kann ein umbenannter
                    # Zwilling sein („Standard (2)“ statt gespeichert
                    # „Standard“, Alias-Regel in `modus_wahl`). Der Modus
                    # ist da — aber der gespeicherte Name wird nachgezogen,
                    # damit Show und Profil wieder dasselbe sagen.
                    umbenannt = bool(mode) and mode.name != mode_name

                    if not mode or umbenannt:
                        # 2. Fallback: Mode mit passender Kanalanzahl, sonst
                        #    der erste des Profils (Stufen 2/3 der Regel).
                        fallback = mode if umbenannt else modus_wahl.modus_waehlen(
                            modi, mode_name, channel_count)

                        if fallback:
                            if fix:
                                old = mode_name
                                try:
                                    with state._session() as s_show:
                                        s_show.execute(
                                            update(PatchedFixture)
                                            .where(PatchedFixture.fid == fid)
                                            .values(
                                                mode_name=fallback.name,
                                                channel_count=fallback.channel_count,
                                            )
                                        )
                                        s_show.commit()
                                    # In-memory Cache auch updaten
                                    f.mode_name = fallback.name
                                    f.channel_count = fallback.channel_count
                                    # UXT-08: Ist der eine Name nur eine Kurzform
                                    # des anderen (z. B. „34-Kanal" ⊂ „34-Kanal
                                    # (Professional DMX)"), ist das eine harmlose
                                    # Umbenennung — nicht als „fehlt" alarmieren.
                                    #
                                    # ★ SYMMETRISCH, seit 2026-08-05. Die Pruefung
                                    # lief nur in eine Richtung (alt ⊂ neu) und
                                    # deckte damit nur ANGEHAENGTE Zusaetze ab. Der
                                    # umgekehrte Fall — ein ENTFERNTER Zusatz — ist
                                    # kein Sonderfall, sondern der Normalfall jedes
                                    # Reifegrad-Vermerks: „… (ungeprueft)", „(Beta)",
                                    # „(vorlaeufig)" verschwinden, sobald geprueft
                                    # ist. Vorher meldete genau DAS „Mode fehlt".
                                    _renamed = _ist_umbenennung(old, fallback.name)
                                    issues.append(ValidationIssue(
                                        'warn', location,
                                        (f"Modus '{old}' zu '{fallback.name}' "
                                         "aktualisiert (nur umbenannt)."
                                         if _renamed else
                                         f"Mode '{old}' fehlt -> ersetzt durch "
                                         f"'{fallback.name}'"),
                                        auto_fixed=True,
                                    ))
                                except Exception as e_fix:
                                    issues.append(ValidationIssue(
                                        'error', location,
                                        f"Mode-Fix fehlgeschlagen: {e_fix}",
                                    ))
                            else:
                                _renamed = _ist_umbenennung(mode_name, fallback.name)
                                issues.append(ValidationIssue(
                                    'warn', location,
                                    (f"Modus '{mode_name}' wird als "
                                     f"'{fallback.name}' geführt (umbenannt)."
                                     if _renamed else
                                     f"Mode '{mode_name}' fehlt - wäre ersetzt "
                                     f"durch '{fallback.name}'"),
                                    reparierbar=True,
                                ))
                        else:
                            issues.append(ValidationIssue(
                                'error', location,
                                f"FixtureProfile {profile_id} hat keine Modes",
                            ))

                    # 2b. fixture_type re-sync: copy from FixtureProfile when the
                    #     patched type is missing or the generic default ('other').
                    #     NEVER overwrites an already-specific type (e.g. 'moving_head',
                    #     'par') to avoid clobbering deliberate user choices.
                    try:
                        current_type = getattr(f, "fixture_type", None)
                        _GENERIC_TYPES = {None, "", "other"}
                        if current_type in _GENERIC_TYPES and profile_id is not None:
                            profile = s_fix.get(FixtureProfile, profile_id)
                            if profile is not None:
                                profile_type = getattr(profile, "fixture_type", None)
                                if profile_type not in _GENERIC_TYPES:
                                    # Profile has a more specific type — apply it.
                                    if fix:
                                        try:
                                            with state._session() as s_show:
                                                s_show.execute(
                                                    update(PatchedFixture)
                                                    .where(PatchedFixture.fid == fid)
                                                    .values(fixture_type=profile_type)
                                                )
                                                s_show.commit()
                                            # Update in-memory object so subsequent
                                            # checks within this pass see the new value.
                                            f.fixture_type = profile_type
                                            issues.append(ValidationIssue(
                                                'info', location,
                                                f"fixture_type '{current_type}' -> '{profile_type}' "
                                                f"(aus FixtureProfile {profile_id} übernommen)",
                                                auto_fixed=True,
                                            ))
                                        except Exception as e_type_fix:
                                            issues.append(ValidationIssue(
                                                'warn', location,
                                                f"fixture_type-Fix fehlgeschlagen: {e_type_fix}",
                                            ))
                                    else:
                                        issues.append(ValidationIssue(
                                            'info', location,
                                            f"fixture_type '{current_type}' wäre -> '{profile_type}' "
                                            f"(aus FixtureProfile {profile_id})",
                                            reparierbar=True,
                                        ))
                    except Exception as e_type:
                        # Defensive: profile lookup failure must not interrupt validation.
                        issues.append(ValidationIssue(
                            'warn', location,
                            f"fixture_type-Sync übersprungen: {e_type}",
                        ))

                    # 3. Universe gueltig?
                    if universe < 1 or universe > 32:
                        issues.append(ValidationIssue(
                            'error', location,
                            f"Ungültige Universumsnummer: {universe}",
                        ))

                    # 4. Adresse + Channels <= 512?
                    end = address + channel_count - 1
                    if end > 512:
                        issues.append(ValidationIssue(
                            'error', location,
                            f"Adresse {address} + {channel_count}ch = {end} > 512",
                        ))
                    if address < 1:
                        issues.append(ValidationIssue(
                            'error', location,
                            f"Ungültige Startadresse: {address}",
                        ))

                except Exception as e_inner:
                    # Die fid gehoert in die Meldung: ohne sie stand hier nur
                    # „PatchedFixture", und man konnte nicht sehen, WELCHES
                    # Geraet sich nicht pruefen liess.
                    issues.append(ValidationIssue(
                        'error',
                        f"PatchedFixture[{locals().get('fid')}]",
                        f"Fehler beim Prüfen: {e_inner}",
                    ))

            # 5. Adresskonflikte innerhalb eines Universe
            try:
                by_univ: dict[int, list] = {}
                for f in patched:
                    u = getattr(f, "universe", 0)
                    by_univ.setdefault(u, []).append(f)
                for univ, fxs in by_univ.items():
                    # STAB-26/QA-67: JEDES Paar mit Ueberschneidung, nicht nur
                    # Nachbarn — EINE Regel mit dem Show-Lint.
                    from src.core.patch_ueberlappung import ueberlappende_paare
                    paare = [(a[2], b[2]) for a, b in ueberlappende_paare(
                        (getattr(f, "address", 0),
                         getattr(f, "address", 0) + getattr(f, "channel_count", 0) - 1,
                         f) for f in fxs)]
                    for a, b in paare:
                        a_end = getattr(a, "address", 0) + getattr(a, "channel_count", 0) - 1
                        b_addr = getattr(b, "address", 0)
                        b_end = b_addr + getattr(b, "channel_count", 0) - 1
                        if a_end >= b_addr:
                            # STAB-CURSHOW: Adress-Ueberlappung zwischen zwei
                            # DISTINKTEN fids wird nur GEMELDET, nie auto-geloescht
                            # (fid ist UNIQUE -> beide sind eigenstaendige Fixtures;
                            # am Startzeitpunkt nicht von einem legitimen Nutzer-
                            # Stapel unterscheidbar -> Auto-Delete = stiller Verlust).
                            # Meldung nennt beide fids + volle Adressbereiche +
                            # Universe, damit sie manuell aufloesbar ist.
                            issues.append(ValidationIssue(
                                'error', f"Universum {univ}",
                                f"Adresskonflikt (U{univ}): "
                                f"{getattr(a, 'label', '?')}[fid {getattr(a, 'fid', '?')}] "
                                f"@ {getattr(a, 'address', '?')}-{a_end} überlappt "
                                f"{getattr(b, 'label', '?')}[fid {getattr(b, 'fid', '?')}] "
                                f"@ {b_addr}-{b_end} — report-only, manuell aufloesen.",
                            ))
            except Exception as e:
                issues.append(ValidationIssue(
                    'error', 'Address-Conflict-Check',
                    f"Fehler: {e}",
                ))

        # 6. Programmer cleanup
        try:
            programmer = getattr(state, "programmer", {}) or {}
            stale_progs = [fid for fid in list(programmer.keys()) if fid not in valid_fids]
            if stale_progs:
                if fix:
                    for fid in stale_progs:
                        programmer.pop(fid, None)
                    issues.append(ValidationIssue(
                        'info', 'Programmer',
                        f"{len(stale_progs)} verwaiste fids entfernt: {stale_progs}",
                        auto_fixed=True,
                    ))
                else:
                    issues.append(ValidationIssue(
                        'info', 'Programmer',
                        f"{len(stale_progs)} verwaiste fids: {stale_progs}",
                        reparierbar=True,
                    ))
        except Exception as e:
            issues.append(ValidationIssue('error', 'Programmer', f"Fehler: {e}"))

        # 7. CueStack-Cues bereinigen
        try:
            stacks = getattr(state, "cue_stacks", []) or []
            for stack in stacks:
                cues = getattr(stack, "cues", []) or []
                stack_name = getattr(stack, "name", "?")
                for cue in cues:
                    cue_values = getattr(cue, "values", None)
                    if not isinstance(cue_values, dict):
                        continue
                    stale_in_cue = [fid for fid in list(cue_values.keys()) if fid not in valid_fids]
                    if stale_in_cue:
                        if fix:
                            for fid in stale_in_cue:
                                cue_values.pop(fid, None)
                            issues.append(ValidationIssue(
                                'info',
                                f"Cue {getattr(cue, 'number', '?')} '{getattr(cue, 'label', '')}' "
                                f"(Stack '{stack_name}')",
                                f"{len(stale_in_cue)} verwaiste fids entfernt",
                                auto_fixed=True,
                            ))
                        else:
                            issues.append(ValidationIssue(
                                'info',
                                f"Cue {getattr(cue, 'number', '?')} '{getattr(cue, 'label', '')}' "
                                f"(Stack '{stack_name}')",
                                f"{len(stale_in_cue)} verwaiste fids",
                                reparierbar=True,
                            ))
        except Exception as e:
            issues.append(ValidationIssue('error', 'CueStacks', f"Fehler: {e}"))

        # 8. Function Manager - Scenes
        try:
            from src.core.engine.function_manager import get_function_manager
            from src.core.engine.scene import Scene
            fm = get_function_manager()
            for func in fm.all():
                try:
                    if isinstance(func, Scene):
                        stale_vals = [sv for sv in func._values
                                      if getattr(sv, "fixture_id", None) not in valid_fids]
                        if stale_vals:
                            if fix:
                                func._values = [sv for sv in func._values
                                                if getattr(sv, "fixture_id", None) in valid_fids]
                                issues.append(ValidationIssue(
                                    'info', f"Scene '{getattr(func, 'name', '?')}'",
                                    f"{len(stale_vals)} verwaiste SceneValues entfernt",
                                    auto_fixed=True,
                                ))
                            else:
                                issues.append(ValidationIssue(
                                    'info', f"Scene '{getattr(func, 'name', '?')}'",
                                    f"{len(stale_vals)} verwaiste SceneValues",
                                    reparierbar=True,
                                ))
                except Exception as e_func:
                    issues.append(ValidationIssue(
                        'error', f"Function '{getattr(func, 'name', '?')}'",
                        f"Fehler: {e_func}",
                    ))
        except Exception as e:
            issues.append(ValidationIssue('error', 'FunctionManager', f"Fehler: {e}"))

    except Exception as e_outer:
        # Top-level Safety-Net - validation darf NIE crashen
        issues.append(ValidationIssue(
            'error', 'validate_and_repair',
            f"Unerwarteter Fehler: {e_outer}",
        ))

    # 9. TOOL-25: VC-Knoepfe mit Verweis auf geloeschte Snaps ('warn') und
    #    Knoepfe, deren Snaps sich auf demselben Kanal widersprechen ('info').
    #    NUR melden — nie reparieren (welcher Snap gemeint war, weiss nur der
    #    Nutzer). Eigener try: unabhaengig von DB/Patch oben.
    try:
        vc = getattr(state, "_vc_layout", None)
        widgets = vc.get("widgets", []) if isinstance(vc, dict) else []
        if widgets:
            from src.core.capability.validate import (
                INFO as _INFO, snap_verweis_befunde)
            from src.core.engine.snap_library import get_snap_library
            for b in snap_verweis_befunde(widgets, get_snap_library().to_dict()):
                issues.append(ValidationIssue(
                    'info' if b.severity == _INFO else 'warn',
                    f"VC {b.where}", b.message))
    except Exception as e:
        issues.append(ValidationIssue('error', 'VC-Snap-Verweise', f"Fehler: {e}"))

    # 10. VCB-44: Blackout-Tasten mit verlorenem Ziel. Bis hierhin meldete die
    #     Pruefung „sauber“, waehrend eine Taste auf eine geloeschte Gruppe
    #     zeigte (und damit nichts schaltete). NUR melden. Ist die Show-DB
    #     nicht lesbar (``None``), wird nichts behauptet.
    try:
        vc = getattr(state, "_vc_layout", None)
        widgets = vc.get("widgets", []) if isinstance(vc, dict) else []
        lesen = getattr(state, "gruppen_steckbriefe", None)
        gruppen = lesen() if (widgets and callable(lesen)) else None
        if gruppen is not None:
            from src.core.capability.validate import blackout_ziel_befunde
            for b in blackout_ziel_befunde(widgets, gruppen):
                issues.append(ValidationIssue('warn', f"VC {b.where}", b.message))
    except Exception as e:
        issues.append(ValidationIssue('error', 'VC-Blackout-Ziele', f"Fehler: {e}"))

    return issues
