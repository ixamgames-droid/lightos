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
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from . import bildschirm_profil as BP

#: Look-Spalten je Deck-Seite.
SPALTEN = 6
#: Spuren des Rasters (Zeilen) -> Kanal-Attribut.
SPUR_ATTR = {"clip": "vj_clip", "overlay": "vj_overlay"}
#: Halter-Name der Schwarz-Taste in ``VjAusgabe.halte_schwarz``.
SCHWARZ_HALTER = "vj7-live"
#: „Stotter“: Blitze je Beat (1/8-Noten = 2 je Viertel).
STOTTER_JE_BEAT = 2.0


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

    def _merken(self, name: str, fid: int, attr: str, k: int | None) -> None:
        schl = self._schluessel(fid, attr, k)
        if schl is None:
            return
        speicher = self._gehalten.setdefault(name, {})
        if (fid, schl) not in speicher:
            speicher[(fid, schl)] = self.state.programmer.get(int(fid), {}).get(schl)

    def _zurueck(self, name: str) -> bool:
        """Gehaltene Taste ``name`` loslassen. Haelt eine SPAETER gedrueckte
        Taste denselben Schluessel noch (Stotter halten, dann Weiss halten,
        Stotter zuerst los), wird nichts geschrieben: deren gemerkter Wert
        (= der Wert DIESER Taste) wird durch den echten Vorwert ersetzt — sonst
        schriebe ihr Loslassen spaeter den Stotter-Strobe zurueck (klemmt)."""
        namen = list(self._gehalten)
        speicher = self._gehalten.pop(name, None)
        if not speicher:
            return False
        spaeter = [self._gehalten[n] for n in namen[namen.index(name) + 1:]
                   if n in self._gehalten]
        for (fid, schl), alt in speicher.items():
            erbe = next((s for s in spaeter if (fid, schl) in s), None)
            if erbe is not None:
                erbe[(fid, schl)] = alt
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
        attr = SPUR_ATTR[spur]
        stopp = kachel.trigger == "toggle" and self.laeuft_ueberall(spur, kachel.platz, ziele)
        wert = 0 if stopp else int(kachel.platz)
        for fid, k in ziele:
            self._setzen(fid, attr, wert, k)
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
            for fid, k in ziele:
                self._merken(name, fid, attr, k)
                self._setzen(fid, attr, kachel.platz, k)
        elif not self._zurueck(name):
            return
        self.jetzt({f for f, _k in ziele})

    def spalte_starten(self, deck: Deck, spalte: int, ziele) -> int:
        """▶ einer Look-Spalte: Clip und Overlay der Spalte auf dem naechsten
        Fangpunkt. Leere Zellen lassen den Bereich unveraendert; ein Gate-
        Overlay startet nie mit der Spalte; ein laufendes gesperrtes Overlay
        (🔒 Dauer) bleibt stehen. Gibt die Zahl der gesetzten Werte zurueck."""
        n = 0
        ziele = list(ziele)
        c = deck.zelle("clip", spalte)
        if c is not None:
            for fid, k in ziele:
                self._setzen(fid, "vj_clip", c.platz, k)
                n += 1
        o = deck.zelle("overlay", spalte)
        if o is not None and o.trigger != "gate":
            bank = self.bank()
            for fid, k in ziele:
                jetzt = self.wert(fid, "vj_overlay", k) or 0
                laufend = bank.clip(jetzt) if jetzt else None
                if laufend is not None and laufend.gesperrt and jetzt != o.platz:
                    continue
                self._setzen(fid, "vj_overlay", o.platz, k)
                n += 1
        return n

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
            schl = self._schluessel(fid, "intensity", k)
            if schl is not None:
                self.state.set_programmer_value(int(fid), schl, max(0, min(255, int(wert))))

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
                             "vj_inhalt", "vj_clip", "vj_overlay"):
                    self._merken(name, fid, attr, k)
                    self._setzen(fid, attr, attrs[attr], k)
                schl = self._schluessel(fid, "intensity", k)
                if schl is not None:
                    self._merken(name, fid, schl, None)
                    self.state.set_programmer_value(int(fid), schl, 255)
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
                self._merken(name, fid, "strobe", k)
                self._setzen(fid, "strobe", w, k)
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
        self._bank_ohne_ausgabe = None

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
