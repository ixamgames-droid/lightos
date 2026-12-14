"""VJ-7: Live-Raster („Visual Deck“) — Logik ohne Qt.

Die Live-Ansicht (``src/ui/vj/live_deck.py``) und der Programmer-Reiter
„Bildschirm“ (``src/ui/vj/bildschirm_reiter.py``) bedienen sich hier.

**Jeder Klick erzeugt nur Programmer-Werte.** Eine Kachel setzt
``vj_clip#k`` bzw. ``vj_overlay#k`` der gewaehlten Bereiche ueber
``AppState.set_programmer_value`` — nie ein Universum, nie DMX direkt. Der
Wechsel geschieht im Renderer auf dem naechsten Fangpunkt (VJ-5); damit
wirken Blackout, Grand-Master, Bildschirm-Schwarz und Ziel-Blackout
unveraendert, denn sie sitzen hinter dem Programmer.

Ausnahmen, die ebenfalls keine Werte schreiben:

* „⚡ Jetzt“ (:meth:`LiveSteuerung.jetzt`) aendert nur den ZEITPUNKT —
  wartende Wechsel geschehen sofort (``VjAusgabe.jetzt``).
* „Schwarz“ (:meth:`LiveSteuerung.schwarz`) haelt die Bildschirm-Schwarz-
  Schicht aus VJ-1f (``VjAusgabe.halte_schwarz``) — sie kann nur dunkler
  machen, nie heller.

**Deck:** zwei Zeilen (Clip, Overlay) x :data:`SPALTEN` Look-Spalten. Bis
der Editor (VJ-8) eigene Decks speichert, entsteht das Deck aus der Clip-
Bank: Clips mit Spur-Vorschlag „clip“ fuellen die obere Zeile, „overlay“ die
untere, je Seite sechs in Platz-Reihenfolge.

**Ziele:** ``(fid, k)`` = Bereich k (0-basiert) eines Bildschirms im Clip-
Modus. Mehrere Bildschirme werden einzeln oder gemeinsam bedient
(Entscheidung 06.12.2026).

**Eine Steuerung je AppState (VJ-11):** Visual Deck, Programmer-Reiter und
Virtuelle Konsole teilen sich :func:`steuerung_fuer` — gehaltene Tasten
(Gate, Weiss, Stotter) aller Flaechen liegen in EINER Halte-Liste, damit
ueberlappend gehaltene Werte ihre Vorwerte in jeder Loslass-Reihenfolge
richtig weiterreichen. Jede Flaeche haelt unter eigenen Halter-Namen
(``<art>:<halter>[:…]``) und laesst beim Schliessen nur ihre eigenen los
(:meth:`LiveSteuerung.alles_loslassen` mit ``halter``).

**Vorwerte beim Halten:** Ein Tipp, Spaltenstart, Autopilot-Schritt oder
Bereichs-Dimmer auf einen Kanal, den gerade eine Taste haelt, schreibt nicht
live (die gehaltene Taste gewinnt), sondern ersetzt den gemerkten Vorwert —
nach dem Loslassen laeuft das Neue. Hat jemand anderes den Kanal waehrend
des Haltens geaendert (Clear, Programmer), gewinnt dieser Eingriff: das
Loslassen schreibt dort nichts zurueck.

**Gate ohne ⚡ Jetzt:** Gate-Clips schalten im Compositor selbst ohne Fang
(``bild._gate_wechsel``) — ein Gate-Druck zieht andere wartende Starts
desselben Bildschirms nicht mehr vor. ⚡ Jetzt wirkt nur auf die
Bildschirme des Decks.

**Legato** (je Bildschirm, ``bildschirm_angaben.legato``): ein Clip-Wechsel
uebernimmt die Abspielposition des laufenden Clips.

**Autopilot** (:class:`Autopilot`): 16 Schritte aus den belegten Look-
Spalten, aus einer Saat bestimmt (gleiche Saat = gleiche Folge), jeder
Schritt auf einer Grenze des Beat-Rasters. Jeder manuelle Eingriff (Tipp,
Gate, Spaltenstart, geaenderter Clip-Wert) haelt ihn an.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field, replace

from . import bildschirm_profil as BP
from .takt import naechster_fang

#: Look-Spalten je Deck-Seite.
SPALTEN = 6
#: Spuren des Rasters (Zeilen) -> Kanal-Attribut.
SPUR_ATTR = {"clip": "vj_clip", "overlay": "vj_overlay"}
#: Halter-Name der Schwarz-Taste in ``VjAusgabe.halte_schwarz``.
SCHWARZ_HALTER = "vj7-live"
#: „Stotter“: Blitze je Beat (1/8-Noten = 2 je Viertel).
STOTTER_JE_BEAT = 2.0
#: Autopilot: Schritte einer Folge und waehlbare Schrittlaengen (Beats).
AUTOPILOT_SCHRITTE = 16
AUTOPILOT_BEATS = (4.0, 8.0, 16.0, 32.0)
#: Autopilot: so viele Beats vor der Rastergrenze wird der Schritt
#: geschrieben (hoechstens das halbe Fang-Raster), damit der Renderer ihn
#: genau AUF der Grenze schaltet.
AUTOPILOT_VORLAUF = 1.0


@dataclass(frozen=True)
class Kachel:
    platz: int
    name: str
    spur: str = "clip"
    trigger: str = "normal"
    gesperrt: bool = False
    laenge_beats: float = 16.0
    #: VJ-9: Titel des Lieds, wenn der Clip liedgebunden ist ("" = nicht).
    lied: str = ""

    @property
    def art(self) -> str:
        """Etikett der Kachel."""
        if self.trigger == "gate":
            return "Gate · halten"
        if self.trigger == "toggle":
            return "Toggle"
        if self.gesperrt:
            return "🔒 Dauer"
        return "Animation"


@dataclass
class Deck:
    """Eine Seite des Rasters: je Spalte ein Clip- und ein Overlay-Platz."""
    clip: list = field(default_factory=lambda: [None] * SPALTEN)
    overlay: list = field(default_factory=lambda: [None] * SPALTEN)
    kacheln: dict = field(default_factory=dict)        # platz -> Kachel

    def zelle(self, spur: str, spalte: int) -> Kachel | None:
        reihe = self.clip if spur == "clip" else self.overlay
        if not 0 <= spalte < len(reihe) or reihe[spalte] is None:
            return None
        return self.kacheln.get(reihe[spalte])


def kacheln_aus_bank(bank) -> list[Kachel]:
    """Alle belegten Plaetze eines ``BankStand`` als Kacheln (nach Platz)."""
    aus = []
    for p in sorted(getattr(bank, "clips", {}) or {}):
        c = bank.clips[p]
        aus.append(Kachel(platz=int(p), name=str(bank.namen.get(p, f"Platz {p}")),
                          spur=c.spur, trigger=c.trigger, gesperrt=bool(c.gesperrt),
                          laenge_beats=float(c.laenge_beats),
                          lied=str((getattr(c, "lied", None) or {}).get("titel", "")
                                   if isinstance(getattr(c, "lied", None), dict) else "")))
    return aus


def seiten(bank) -> int:
    k = kacheln_aus_bank(bank)
    n = max(sum(1 for x in k if x.spur == "clip"),
            sum(1 for x in k if x.spur == "overlay"))
    return max(1, -(-n // SPALTEN))


def deck_aus_bank(bank, seite: int = 0) -> Deck:
    """Deck-Seite ``seite`` aus der Clip-Bank (siehe Modulkopf)."""
    alle = kacheln_aus_bank(bank)
    d = Deck(kacheln={k.platz: k for k in alle})
    for spur, reihe in (("clip", d.clip), ("overlay", d.overlay)):
        teil = [k for k in alle if k.spur == spur][seite * SPALTEN:(seite + 1) * SPALTEN]
        for i, k in enumerate(teil):
            reihe[i] = k.platz
    return d


def steuerung_fuer(state) -> "LiveSteuerung":
    """Die EINE ``LiveSteuerung`` fuer ``state`` (Deck, Reiter und VC teilen
    sie; sonst haelt jede Flaeche eine eigene Halte-Liste und schreibt beim
    Loslassen den Halte-Wert der anderen als „Vorwert“ zurueck)."""
    st = getattr(state, "_vj_vc_steuerung", None)
    if st is None or st.state is not state:
        st = LiveSteuerung(state)
        state._vj_vc_steuerung = st
    return st


def halter_von(name: str) -> str:
    """Halter-Teil eines Halte-Namens: ``"gate:deck1:4"`` -> ``"deck1"``,
    ``"weiss:vc:7"`` -> ``"vc"``; alte Namen ohne Halter -> ``""``."""
    teile = str(name).split(":")
    return teile[1] if len(teile) > 1 and not teile[1].isdigit() else ""


def stotter_wert(bpm: float) -> int:
    """Strobe-Wert des Bildschirms fuer :data:`STOTTER_JE_BEAT` Blitze je Beat
    (Umkehrung von ``bild.strobe_hz``), mindestens „langsam“."""
    from src.core import strobe as _strobe
    from .bild import STROBE_OFFEN_BIS
    try:
        hz = max(0.0, float(bpm)) / 60.0 * STOTTER_JE_BEAT
    except (TypeError, ValueError):
        hz = 4.0
    hz = max(_strobe.HZ_MIN, min(_strobe.HZ_MAX, hz or 4.0))
    t = (hz - _strobe.HZ_MIN) / (_strobe.HZ_MAX - _strobe.HZ_MIN)
    return int(round(STROBE_OFFEN_BIS + 1 + t * (255 - STROBE_OFFEN_BIS - 1)))


class LiveSteuerung:
    """Bedienung des Live-Rasters gegen einen ``AppState``.

    Haelt nur den Zustand gehaltener Tasten (Gate, Weiss, Stotter): was vor
    dem Druecken im Programmer stand, damit Loslassen genau das zurueckholt.
    Nur aus dem GUI-Thread benutzen."""

    def __init__(self, state):
        self.state = state
        # name -> {(fid, schluessel): alter Wert | None}
        self._gehalten: dict[str, dict] = {}
        # name -> {(fid, schluessel): Wert, den die Taste geschrieben hat}
        self._geschrieben: dict[str, dict] = {}
        self.autopilot: Autopilot | None = None
        self._bank_ohne_ausgabe = None
        self._bank_zaehler = None

    # ── Bildschirme und Bereiche ────────────────────────────────────────────
    def bildschirme(self) -> list:
        """Gepatchte Bildschirme im Clip-Modus (``"2x2 Clip"`` …)."""
        aus = []
        for fx in self.state.get_patched_fixtures():
            if not BP.ist_bildschirm(fx):
                continue
            _z, _s, clip = BP.modus_aus_name(getattr(fx, "mode_name", ""),
                                             getattr(fx, "channel_count", None))
            if clip:
                aus.append(fx)
        return aus

    @staticmethod
    def raster(fx) -> tuple[int, int]:
        z, s, _c = BP.modus_aus_name(getattr(fx, "mode_name", ""),
                                     getattr(fx, "channel_count", None))
        return z, s

    def alle_ziele(self, fids=None) -> list[tuple[int, int]]:
        aus = []
        for fx in self.bildschirme():
            if fids is not None and int(fx.fid) not in fids:
                continue
            z, s = self.raster(fx)
            aus += [(int(fx.fid), k) for k in range(z * s)]
        return aus

    def bank(self):
        """Clip-Bank der Ausgabe. Ohne Ausgabe (noch nie ein Bildschirm
        gepatcht) einmal gebaut und gemerkt bis zum Show-Wechsel — jeder
        ``stand_bauen`` traegt eine neue Version, die Ansicht baute sonst in
        jedem Anzeige-Takt neu (Vorschaubilder im GUI-Thread)."""
        ausgabe = getattr(self.state, "vj_ausgabe", None)
        if ausgabe is not None:
            self._bank_ohne_ausgabe = None
            return ausgabe.bank()
        zaehler = getattr(self.state, "_vj_bank_zaehler", 0)
        if self._bank_ohne_ausgabe is None or zaehler != self._bank_zaehler:
            # VJ-8: der Editor meldet gespeicherte Clips ueber
            # ``clipbank.melden`` -> Zaehler; nur dann neu bauen.
            from .clipbank import stand_bauen
            self._bank_ohne_ausgabe = stand_bauen(self.state)
            self._bank_zaehler = zaehler
        return self._bank_ohne_ausgabe

    # ── Programmer ─────────────────────────────────────────────────────────
    def _schluessel(self, fid: int, attr: str, k: int | None) -> str | None:
        return self.state._head_key(int(fid), attr, k)

    def wert(self, fid: int, attr: str, k: int | None = None) -> int | None:
        return self.state.get_programmer_value(int(fid), attr, head=k)

    def _setzen(self, fid: int, attr: str, wert: int, k: int | None = None) -> None:
        self.state.set_programmer_value(int(fid), attr, int(wert), head=k)

    def _halter_fuer(self, fid: int, schl: str) -> dict | None:
        """Speicher der ERSTEN Taste, die ``(fid, schl)`` haelt (ihr gemerkter
        Wert ist der echte Vorwert), sonst None."""
        for speicher in self._gehalten.values():
            if (int(fid), schl) in speicher:
                return speicher
        return None

    def _schreiben(self, fid: int, schl: str | None, wert: int) -> None:
        """Ein Bedienwert (Tipp, Spalte, Autopilot, Dimmer). Haelt eine Taste
        den Kanal, wird nicht live geschrieben, sondern der Vorwert ersetzt
        — nach dem Loslassen gilt das Neue (Modulkopf)."""
        if schl is None:
            return
        speicher = self._halter_fuer(fid, schl)
        if speicher is not None:
            speicher[(int(fid), schl)] = int(wert)
            return
        self.state.set_programmer_value(int(fid), schl, int(wert))

    def _bedienen(self, fid: int, attr: str, wert: int, k: int | None = None) -> None:
        self._schreiben(fid, self._schluessel(fid, attr, k), wert)

    def basis_wert(self, fid: int, attr: str, k: int | None = None) -> int | None:
        """Wert eines Kanals OHNE gehaltene Tasten (was nach dem Loslassen
        aller Tasten gilt)."""
        schl = self._schluessel(fid, attr, k)
        if schl is None:
            return None
        speicher = self._halter_fuer(fid, schl)
        if speicher is not None:
            return speicher[(int(fid), schl)]
        return self.state.programmer.get(int(fid), {}).get(schl)

    def _merken(self, name: str, fid: int, attr: str, k: int | None) -> None:
        schl = self._schluessel(fid, attr, k)
        if schl is None:
            return
        speicher = self._gehalten.setdefault(name, {})
        if (int(fid), schl) not in speicher:
            speicher[(int(fid), schl)] = self.state.programmer.get(int(fid), {}).get(schl)

    def _halten(self, name: str, fid: int, attr: str, wert: int,
                k: int | None = None) -> None:
        """Gehaltene Taste ``name`` setzt einen Kanal: Vorwert merken, live
        schreiben, den geschriebenen Wert notieren (Loslassen erkennt daran
        einen fremden Eingriff waehrend des Haltens)."""
        schl = self._schluessel(fid, attr, k)
        if schl is None:
            return
        self._merken(name, fid, attr, k)
        self.state.set_programmer_value(int(fid), schl, int(wert))
        self._geschrieben.setdefault(name, {})[(int(fid), schl)] = int(wert)

    def _zurueck(self, name: str) -> bool:
        """Gehaltene Taste ``name`` loslassen. Haelt eine SPAETER gedrueckte
        Taste denselben Schluessel noch (Stotter halten, dann Weiss halten,
        Stotter zuerst los), wird nichts geschrieben: deren gemerkter Wert
        (= der Wert DIESER Taste) wird durch den echten Vorwert ersetzt — sonst
        schriebe ihr Loslassen spaeter den Stotter-Strobe zurueck (klemmt)."""
        namen = list(self._gehalten)
        speicher = self._gehalten.pop(name, None)
        geschrieben = self._geschrieben.pop(name, {})
        if not speicher:
            return False
        spaeter = [self._gehalten[n] for n in namen[namen.index(name) + 1:]
                   if n in self._gehalten]
        for (fid, schl), alt in speicher.items():
            erbe = next((s for s in spaeter if (fid, schl) in s), None)
            if erbe is not None:
                erbe[(fid, schl)] = alt
                continue
            if (fid, schl) in geschrieben and self.state.programmer.get(
                    int(fid), {}).get(schl) != geschrieben[(fid, schl)]:
                # Waehrend des Haltens hat jemand anderes den Kanal geaendert
                # (Clear, Programmer): dieser Eingriff gewinnt.
                continue
            if alt is None:
                self.state.clear_programmer_value(int(fid), schl)
            else:
                self.state.set_programmer_value(int(fid), schl, int(alt))
        return True

    def haelt(self, name: str) -> bool:
        return name in self._gehalten

    # ── Kacheln ────────────────────────────────────────────────────────────
    def laeuft_ueberall(self, spur: str, platz: int, ziele) -> bool:
        attr = SPUR_ATTR[spur]
        return bool(ziele) and all(self.wert(f, attr, k) == int(platz) for f, k in ziele)

    def starten(self, kachel: Kachel, ziele, spur: str | None = None) -> str:
        """Tipp auf eine Kachel. Rueckgabe: ``"start"``, ``"stopp"``,
        ``"gate"`` oder ``""`` (nichts zu tun). Normal: der Clip startet auf
        dem naechsten Fangpunkt; ein zweiter Tipp aendert nichts. Toggle: ein
        Tipp auf den schon laufenden Clip stoppt ihn (0, auch auf Fang).
        Gate: :meth:`gate` (halten)."""
        spur = spur or kachel.spur
        ziele = list(ziele)
        if not ziele:
            return ""
        if kachel.trigger == "gate":
            self.gate(kachel, ziele, True, spur)
            return "gate"
        self.eingriff("Kachel")
        attr = SPUR_ATTR[spur]
        stopp = kachel.trigger == "toggle" and all(
            self.basis_wert(f, attr, k) == int(kachel.platz) for f, k in ziele)
        wert = 0 if stopp else int(kachel.platz)
        for fid, k in ziele:
            self._bedienen(fid, attr, wert, k)
        return "stopp" if stopp else "start"

    def gate(self, kachel: Kachel, ziele, an: bool, spur: str | None = None,
             name: str | None = None) -> None:
        """Gate-Kachel: solange gedrueckt laeuft der Clip — sofort, ohne
        Fang; Loslassen holt den vorherigen Wert zurueck. ``name`` = eigener
        Halter (VJ-11: je VC-Taste), sonst je Platz."""
        name = name or f"gate:{kachel.platz}"
        spur = spur or kachel.spur
        attr = SPUR_ATTR[spur]
        if an:
            self.eingriff("Gate")
            for fid, k in ziele:
                self._halten(name, fid, attr, kachel.platz, k)
        else:
            # Kein ⚡ Jetzt: Gate-Clips schalten im Compositor selbst ohne
            # Fang (hin und zurueck) — ⚡ Jetzt zoege alle anderen wartenden
            # Starts des Bildschirms mit vor.
            self._zurueck(name)

    def spalte_starten(self, deck: Deck, spalte: int, ziele) -> int:
        """▶ einer Look-Spalte: Clip und Overlay der Spalte auf dem naechsten
        Fangpunkt. Leere Zellen lassen den Bereich unveraendert; ein Gate-
        Overlay startet nie mit der Spalte; ein laufendes gesperrtes Overlay
        (🔒 Dauer) bleibt stehen. Gibt die Zahl der gesetzten Werte zurueck."""
        self.eingriff("Spalte")
        return len(self._spalte_setzen(deck, spalte, ziele))

    def _spalte_setzen(self, deck: Deck, spalte: int, ziele) -> list:
        """Wie :meth:`spalte_starten`, ohne den Autopilot anzuhalten. Gibt
        die gesetzten ``(fid, k, attr, platz)`` zurueck."""
        aus = []
        ziele = list(ziele)
        c = deck.zelle("clip", spalte)
        if c is not None:
            for fid, k in ziele:
                self._bedienen(fid, "vj_clip", c.platz, k)
                aus.append((int(fid), k, "vj_clip", int(c.platz)))
        o = deck.zelle("overlay", spalte)
        if o is not None and o.trigger != "gate":
            bank = self.bank()
            for fid, k in ziele:
                jetzt = self.basis_wert(fid, "vj_overlay", k) or 0
                laufend = bank.clip(jetzt) if jetzt else None
                if laufend is not None and laufend.gesperrt and jetzt != o.platz:
                    continue
                self._bedienen(fid, "vj_overlay", o.platz, k)
                aus.append((int(fid), k, "vj_overlay", int(o.platz)))
        return aus

    def look_werte(self, deck: Deck, spalte: int, ziele) -> dict[int, dict[str, int]]:
        """Die Werte, die :meth:`spalte_starten` setzen wuerde, als Cue-Werte
        ``{fid: {schluessel: platz}}`` (ohne Gate-Overlay)."""
        werte: dict[int, dict[str, int]] = {}
        for spur in ("clip", "overlay"):
            z = deck.zelle(spur, spalte)
            if z is None or (spur == "overlay" and z.trigger == "gate"):
                continue
            for fid, k in ziele:
                schl = self._schluessel(fid, SPUR_ATTR[spur], k)
                if schl is not None:
                    werte.setdefault(int(fid), {})[schl] = int(z.platz)
        return werte

    def look_als_cue(self, deck: Deck, spalte: int, ziele, stack=None,
                     label: str = ""):
        """Look → Cue: eine abspielbare Cue mit den ``vj_clip#k``/
        ``vj_overlay#k``-Werten der Spalte (Fade 0 — die Plaetze springen ohnehin
        und schalten im Renderer auf Fang). Ziel ist die Aufnahme-Cueliste,
        sonst eine neue Liste „Visual Deck“. Gibt ``(stack, cue)`` oder
        ``(None, None)`` (leere Spalte) zurueck."""
        from src.core.engine.cue import Cue
        werte = self.look_werte(deck, spalte, ziele)
        if not werte:
            return None, None
        if stack is None:
            stack = self.state.aufnahme_cueliste()
        neu_liste = stack is None
        if neu_liste:
            stack = self.state.new_cue_stack("Visual Deck")
        nummer = float(int(max((c.number for c in stack.cues), default=0.0)) + 1)
        cue = Cue(number=nummer, label=label or f"Look {spalte + 1}",
                  fade_in=0.0, fade_out=0.0, values=werte)
        stack.add_cue(cue)
        self.state._emit("cue_recorded", (stack, cue))
        self.state._emit("cue_stack_changed", None)
        self._cue_undo(stack, cue, neu_liste)
        return stack, cue

    def _cue_undo(self, stack, cue, neu_liste: bool) -> None:
        """Rueckgaengig fuer Look → Cue: die Cue wieder weg — und die dafuer
        angelegte Liste „Visual Deck“, wenn sie danach leer ist."""
        st = self.state

        def _weg():
            if cue in stack.cues:
                stack.remove_cue(cue.number)
            if neu_liste and not stack.cues and stack in st.cue_stacks:
                st.remove_cue_stack(stack)
            st._emit("stacks_changed", None)
            st._emit("cue_stack_changed", None)

        def _wieder():
            if neu_liste and stack not in st.cue_stacks:
                st.cue_stacks.append(stack)
            if stack in st.cue_stacks and cue not in stack.cues:
                stack.add_cue(cue)
            st._emit("stacks_changed", None)
            st._emit("cue_stack_changed", None)

        st._push_undo(label=f"Look → Cue {cue.number:g}", do=lambda: None,
                      undo=_weg, redo=_wieder)

    # ── Zeitpunkt ──────────────────────────────────────────────────────────
    def jetzt(self, fids=None) -> int:
        """„⚡ Jetzt“: wartende Wechsel sofort (schreibt keine Werte)."""
        ausgabe = getattr(self.state, "vj_ausgabe", None)
        if ausgabe is None:
            return 0
        return ausgabe.jetzt(fids)

    # ── Master, Dimmer, Weiss, Schwarz, Stotter ────────────────────────────
    def master(self, fid: int) -> int:
        return int(self.wert(fid, "intensity") or 0)

    def master_setzen(self, fids, wert: int) -> None:
        """Master-Dimmer (Kanal 1) der Bildschirme — startet bei 0."""
        for fid in fids:
            self._setzen(fid, "intensity", max(0, min(255, int(wert))))

    def dimmer(self, fid: int, k: int) -> int:
        schl = self._schluessel(fid, "intensity", k)
        return int(self.state.programmer.get(int(fid), {}).get(schl) or 0)

    def dimmer_setzen(self, ziele, wert: int) -> None:
        """Bereichs-Dimmer (``intensity#(k+1)``) der gewaehlten Bereiche.
        Bewusst ueber den genauen Schluessel und OHNE ``head``: ein Kopf-
        Dimmer zoege sonst den geteilten Master mit (FM-17) — der Master
        bleibt hier eine eigene, bewusste Bedienung (startet bei 0)."""
        for fid, k in ziele:
            self._schreiben(fid, self._schluessel(fid, "intensity", k),
                            max(0, min(255, int(wert))))

    def weiss(self, ziele, an: bool, name: str = "weiss") -> None:
        """Weiss (halten): die gewaehlten Bereiche zeigen Vollfarbe Weiss —
        Bereichs-Dimmer voll, Farbe weiss, Strobe offen, kein Text, Clip und
        Overlay aus (sofort). Der Master bleibt, wie er ist (die Weiss-Grenze
        des Bildschirms gilt nur fuer „Alles Weiss“). Loslassen holt alle
        vorherigen Werte zurueck; die Clips laufen sofort wieder an.
        ``name`` = eigener Halter (VJ-11: je VC-Taste)."""
        ziele = list(ziele)
        if an:
            if self.haelt(name):
                return
            attrs = BP.weiss_attrs()
            for fid, k in ziele:
                for attr in ("color_r", "color_g", "color_b", "strobe", "vj_text",
                             "vj_inhalt", "vj_clip", "vj_overlay", "intensity"):
                    # Bereichs-Dimmer: genauer Schluessel ``intensity#(k+1)``.
                    self._halten(name, fid, attr, 255 if attr == "intensity"
                                 else attrs[attr], k)
        elif not self._zurueck(name):
            return
        self.jetzt({f for f, _k in ziele})

    def stotter(self, ziele, an: bool, bpm: float | None = None,
                name: str = "stotter") -> None:
        """Stotter (halten): Strobe der Bereiche im 1/8-Takt; Loslassen holt
        den vorherigen Strobe-Wert zurueck. ``name`` = eigener Halter."""
        if an:
            if self.haelt(name):
                return
            if bpm is None:
                bpm = self._bpm()
            w = stotter_wert(bpm)
            for fid, k in ziele:
                self._halten(name, fid, "strobe", w, k)
        else:
            self._zurueck(name)

    def _bpm(self) -> float:
        ausgabe = getattr(self.state, "vj_ausgabe", None)
        try:
            return float(ausgabe.takt.bpm()) if ausgabe is not None else 120.0
        except Exception:
            return 120.0

    def schwarz(self, fids, an: bool) -> None:
        """Bildschirm schwarz (VJ-1f-Schicht): kann nur abdunkeln."""
        ausgabe = getattr(self.state, "vj_ausgabe", None)
        if ausgabe is not None:
            ausgabe.halte_schwarz(SCHWARZ_HALTER, bool(an), list(fids) or None)

    def schwarz_aktiv(self) -> bool:
        ausgabe = getattr(self.state, "vj_ausgabe", None)
        return bool(ausgabe is not None and ausgabe.haelt_schwarz(SCHWARZ_HALTER))

    def vergessen(self) -> None:
        """Gehaltene Tasten verwerfen, OHNE zurueckzuschreiben (Show-Wechsel)."""
        self._gehalten.clear()
        self._geschrieben.clear()
        self._bank_ohne_ausgabe = None
        self.autopilot_stoppen("Show-Wechsel")

    def alles_loslassen(self, halter: str | None = None) -> None:
        """Gehaltene Tasten zuruecknehmen (Ansicht schliesst). ``halter`` =
        nur die Tasten dieser Flaeche (:func:`halter_von`) — die Steuerung
        ist geteilt, eine schliessende Ansicht laesst nie die VC los."""
        for name in reversed(list(self._gehalten)):
            if halter is None or halter_von(name) == halter:
                self._zurueck(name)

    # ── Fang und Zustand ────────────────────────────────────────────────────
    def fang(self, fid: int) -> str:
        fx = self._fx(fid)
        a = BP.angaben_aus_json(getattr(fx, "bildschirm_angaben", "") or "") if fx else None
        return a.fang if a is not None else "takt"

    def fang_setzen(self, fids, schluessel: str) -> None:
        """Fang der Bildschirme (Angabe des Geraets, wie im Bildschirm-Dialog)."""
        for fid in fids:
            fx = self._fx(fid)
            if fx is None:
                continue
            a = BP.angaben_aus_json(getattr(fx, "bildschirm_angaben", "") or "")
            neu = replace(a, fang=BP.fang_schluessel(schluessel)).normalisiert()
            if neu != a:
                self.state.update_fixture(int(fid), bildschirm_angaben=neu.als_json())

    def legato(self, fid: int) -> bool:
        fx = self._fx(fid)
        a = BP.angaben_aus_json(getattr(fx, "bildschirm_angaben", "") or "") if fx else None
        return bool(a is not None and a.legato)

    def legato_setzen(self, fids, an: bool) -> None:
        """Legato der Bildschirme (Angabe des Geraets wie der Fang): ein
        Clip-Wechsel uebernimmt die Abspielposition des laufenden Clips."""
        for fid in fids:
            fx = self._fx(fid)
            if fx is None:
                continue
            a = BP.angaben_aus_json(getattr(fx, "bildschirm_angaben", "") or "")
            neu = replace(a, legato=bool(an)).normalisiert()
            if neu != a:
                self.state.update_fixture(int(fid), bildschirm_angaben=neu.als_json())

    # ── Autopilot ──────────────────────────────────────────────────────────
    def eingriff(self, grund: str = "Eingriff") -> None:
        """Manuelle Bedienung (Tipp, Gate, Spaltenstart): haelt den Autopilot
        an. Weiss/Stotter/Master/Dimmer/⚡ Jetzt sind keine Eingriffe in die
        Clip-Wahl und lassen ihn laufen."""
        self.autopilot_stoppen(grund)

    def beat(self) -> float | None:
        """Beat-Position der Bildschirm-Ausgabe (None ohne Ausgabe)."""
        ausgabe = getattr(self.state, "vj_ausgabe", None)
        try:
            return float(ausgabe.takt.position()) if ausgabe is not None else None
        except Exception:
            return None

    def fang_beats(self, fids) -> float:
        """Groesstes Fang-Raster (Beats) der Bildschirme ``fids``."""
        from .takt import FANG_RASTER
        return max((FANG_RASTER.get(self.fang(f), 4.0) for f in fids), default=4.0)

    def autopilot_starten(self, deck: Deck, ziele, beat: float, *, saat: int = 1,
                          schritt_beats: float = 8.0) -> "Autopilot | None":
        """Autopilot ueber ``deck`` fuer ``ziele`` ab ``beat`` starten (ein
        laufender wird ersetzt). None, wenn das Deck leer ist oder keine Ziele
        da sind."""
        self.autopilot_stoppen("neu gestartet")
        ziele = list(ziele)
        fids = sorted({f for f, _k in ziele})
        ap = Autopilot(self, deck, ziele, saat=saat, schritt_beats=schritt_beats,
                       fang_beats=self.fang_beats(fids))
        if not ziele or not ap.folge:
            return None
        self.autopilot = ap
        ap.starten(beat)
        return ap

    def autopilot_stoppen(self, grund: str = "") -> None:
        ap = self.autopilot
        if ap is not None:
            ap.stoppen(grund)
            self.autopilot = None

    def autopilot_ticken(self, beat: float | None = None):
        """Anzeige-Takt: den faelligen Schritt schreiben. Gibt die Spalte des
        geschriebenen Schritts oder None zurueck."""
        ap = self.autopilot
        if ap is None:
            return None
        if beat is None:
            beat = self.beat()
            if beat is None:
                return None
        spalte = ap.ticken(beat)
        if not ap.laeuft:
            self.autopilot = None
        return spalte

    def _fx(self, fid: int):
        return next((f for f in self.state.get_patched_fixtures()
                     if int(f.fid) == int(fid)), None)

    def zustand(self, fid: int, k: int, spur: str = "clip") -> dict:
        """Was die Kachel zeigen soll: ``aktiv`` (laufender Platz), ``wunsch``
        (Programmer), ``wartet`` (Platz) und ``rest``/``anteil`` des
        Countdowns (Beats bis zum Fang, 0..1 des Rasters)."""
        attr = SPUR_ATTR[spur]
        wunsch = self.wert(fid, attr, k)
        aus = {"aktiv": 0, "wunsch": wunsch, "wartet": None, "rest": None, "anteil": None}
        ausgabe = getattr(self.state, "vj_ausgabe", None)
        r = ausgabe.renderer(fid) if ausgabe is not None else None
        z = r.clip_zustand(k) if r is not None else None
        if z is None:
            return aus
        aus["aktiv"] = int(z.get(spur) or 0)
        w = z.get(f"{spur}_wartet")
        raster = z.get("fang_beats") or 0.0
        if w is not None and w[1] is not None and z.get("beat") is not None:
            rest = max(0.0, float(w[1]) - float(z["beat"]))
            aus.update(wartet=int(w[0]), rest=rest,
                       anteil=min(1.0, rest / raster) if raster > 0 else 0.0)
        elif wunsch is not None and int(wunsch) != aus["aktiv"]:
            # Wert gesetzt, Renderer hat ihn noch nicht gesehen.
            aus.update(wartet=int(wunsch), rest=None, anteil=1.0)
        return aus


class Autopilot:
    """VJ-7 Autopilot: spielt :data:`AUTOPILOT_SCHRITTE` Look-Spalten im
    Beat-Raster, dann wieder von vorn.

    * **Saat:** die Folge entsteht aus ``random.Random(saat)`` ueber die
      belegten Spalten (nie zweimal dieselbe hintereinander, wenn es mehr als
      eine gibt) — gleiche Saat und gleiches Deck ergeben dieselbe Folge.
    * **Raster:** Schritt 0 geht beim Start sofort raus (schaltet auf dem
      naechsten Fang), Schritt i >= 1 schaltet auf der Grenze ``anker +
      (i-1) * schritt_beats`` (Vielfache der Schrittlaenge, nach dem Fang
      von Schritt 0 und mindestens eine halbe Schrittlaenge nach dem Start).
      Die Schrittlaenge ist mindestens das Fang-Raster. Geschrieben wird ``vorlauf`` Beats
      vorher (hoechstens das halbe Fang-Raster), damit der Renderer genau auf
      der Grenze wechselt. Verpasste Grenzen (Ansicht versteckt, Sprung)
      holen nur den letzten faelligen Schritt nach, keine Salve.
    * **Stopp bei Eingriff:** steht ein Clip-Wert, den der Autopilot
      geschrieben hat, nicht mehr so da (Tipp, Clear, Programmer, Cue in den
      Programmer), haelt er an — gehaltene Tasten (Weiss, Gate) zaehlen nicht,
      verglichen wird der Wert ohne sie (:meth:`LiveSteuerung.basis_wert`).
    * Schreibt nur Programmer-Werte wie ein Spaltenstart.
    """

    def __init__(self, steuerung: LiveSteuerung, deck: Deck, ziele, *,
                 saat: int = 1, schritt_beats: float = 8.0,
                 fang_beats: float = 4.0):
        self.steuerung = steuerung
        self.deck = deck
        self.ziele = list(ziele)
        self.saat = int(saat)
        fang = max(0.0, float(fang_beats or 0.0))
        # Kuerzer als das Fang-Raster geht nicht (der Renderer schaltet nur
        # auf Fangpunkten) — dann gilt das Fang-Raster als Schrittlaenge.
        self.schritt_beats = max(1.0, float(schritt_beats), fang)
        self.fang_beats = fang
        self.vorlauf = min(AUTOPILOT_VORLAUF, fang / 2.0, self.schritt_beats / 2.0)
        self.folge = folge(deck, self.saat)
        self.laeuft = False
        self.grund = ""
        self.anker: float | None = None
        #: Index des zuletzt geschriebenen Schritts (fortlaufend, -1 = keiner).
        self.schritt = -1
        self._gesetzt: dict = {}          # (fid, k, attr) -> platz

    # ── Zustand ────────────────────────────────────────────────────────────
    @property
    def spalte(self) -> int | None:
        if self.schritt < 0 or not self.folge:
            return None
        return self.folge[self.schritt % len(self.folge)]

    def anzeige(self) -> str:
        if not self.laeuft:
            return f"Autopilot aus ({self.grund})" if self.grund else "Autopilot aus"
        i = self.schritt % AUTOPILOT_SCHRITTE + 1
        return f"Schritt {i}/{AUTOPILOT_SCHRITTE} · Look {self.spalte + 1}"

    def grenze(self, i: int) -> float:
        """Beat, auf dem Schritt ``i`` (>= 1) schaltet."""
        return float(self.anker) + (i - 1) * self.schritt_beats

    # ── Ablauf ─────────────────────────────────────────────────────────────
    def starten(self, beat: float) -> None:
        b = float(beat)
        erster = naechster_fang(b, self.fang_beats)        # Schritt 0 schaltet
        self.anker = naechster_fang(max(erster + 1e-4, b + self.schritt_beats / 2.0),
                                    self.schritt_beats)
        self.laeuft, self.grund, self.schritt = True, "", -1
        self._schreiben(0)

    def stoppen(self, grund: str = "") -> None:
        if self.laeuft:
            self.laeuft = False
            self.grund = str(grund or "")

    def eingegriffen(self) -> bool:
        st = self.steuerung
        return any(st.basis_wert(fid, attr, k) != platz
                   for (fid, k, attr), platz in self._gesetzt.items())

    def ticken(self, beat: float) -> int | None:
        """Den faelligen Schritt schreiben; Spalte oder None."""
        if not self.laeuft or self.anker is None:
            return None
        if self.eingegriffen():
            self.stoppen("Eingriff")
            return None
        b = float(beat) + self.vorlauf + 1e-9
        if b < self.anker:
            return None
        faellig = int((b - self.anker) // self.schritt_beats) + 1
        if faellig <= self.schritt:
            return None
        return self._schreiben(faellig)

    def _schreiben(self, i: int) -> int | None:
        if not self.folge:
            self.stoppen("Deck leer")
            return None
        spalte = self.folge[i % len(self.folge)]
        gesetzt = self.steuerung._spalte_setzen(self.deck, spalte, self.ziele)
        self.schritt = i
        self._gesetzt = {(fid, k, attr): platz for fid, k, attr, platz in gesetzt}
        return spalte


def folge(deck: Deck, saat: int, schritte: int = AUTOPILOT_SCHRITTE) -> tuple:
    """Die Autopilot-Folge (Spalten) aus ``saat``: nur Spalten mit Clip oder
    startbarem Overlay, nie zweimal dieselbe hintereinander (wenn moeglich).
    Leeres Deck -> ()."""
    spalten = [s for s in range(SPALTEN)
               if deck.zelle("clip", s) is not None
               or (deck.zelle("overlay", s) is not None
                   and deck.zelle("overlay", s).trigger != "gate")]
    if not spalten:
        return ()
    rng = random.Random(int(saat))
    aus: list[int] = []
    for _ in range(int(schritte)):
        wahl = [s for s in spalten if not aus or s != aus[-1]] or spalten
        aus.append(rng.choice(wahl))
    return tuple(aus)
