"""VJ-11: VJ-Bedienung aus der Virtuellen Konsole — Logik ohne Qt.

Clip-Launcher (``src/ui/virtualconsole/vc_clip_launcher.py``) und die VC-
Tasten-Aktionen „Clip starten“, „Look starten“, „⚡ Jetzt“, „Bildschirm weiss
(halten)“ und „Stotter (halten)“ bedienen sich hier. Es gibt KEINE eigene
Logik: alles laeuft ueber :class:`src.core.vj.live.LiveSteuerung` (VJ-7) —
**jede Bedienung schreibt nur Programmer-Werte**, „⚡ Jetzt“ nur den Zeitpunkt.
Blackout, Grand-Master und Bildschirm-Schwarz sitzen hinter dem Programmer
und gewinnen damit immer.

Die VC teilt sich EINE ``LiveSteuerung`` je ``AppState``
(:func:`steuerung` = ``live.steuerung_fuer``) — dieselbe wie Visual Deck
und Programmer-Reiter. Gehaltene Tasten (Gate, Weiss, Stotter) verschiedener
VC-Elemente und des Decks reichen ihre Vorwerte so richtig aneinander weiter
(``LiveSteuerung._zurueck``), auch wenn sie in anderer Reihenfolge
losgelassen werden. Jede Taste haelt unter ihrem eigenen Halter-Namen
(``<art>:<halter>``). Ein Show-Wechsel verwirft gehaltene Vorwerte ohne
Zurueckschreiben (``AppState.vj_show_wechsel``).

Ziele: ``fids`` leer = alle Bildschirme im Clip-Modus, ``bereiche`` leer =
alle Bereiche (0-basiert, Anzeige B1 …).
"""
from __future__ import annotations

from . import bildschirm_profil as BP
from . import live as L

#: Arten gehaltener Tasten (Praefix des Halter-Namens).
HALTE_ARTEN = ("gate", "weiss", "stotter")


def steuerung(state) -> L.LiveSteuerung:
    """Die gemeinsame ``LiveSteuerung`` fuer ``state`` (VC, Deck, Reiter)."""
    return L.steuerung_fuer(state)


def zahlen(werte) -> list[int]:
    """Robuste, eindeutige Ganzzahl-Liste (Laden aus Layouts)."""
    aus: list[int] = []
    for w in werte if isinstance(werte, (list, tuple)) else []:
        try:
            iv = int(w)
        except (TypeError, ValueError):
            continue
        if iv >= 0 and iv not in aus:
            aus.append(iv)
    return aus


def bereiche_aus_text(text: str) -> list[int]:
    """``"1, 3"`` (Anzeige B1 …) -> ``[0, 2]``; leer/ungueltig -> ``[]`` (alle)."""
    aus: list[int] = []
    for teil in str(text or "").replace(";", ",").split(","):
        teil = teil.strip().upper().lstrip("B")
        try:
            k = int(teil) - 1
        except ValueError:
            continue
        if k >= 0 and k not in aus:
            aus.append(k)
    return sorted(aus)


def bereiche_als_text(bereiche) -> str:
    return ", ".join(str(int(k) + 1) for k in bereiche)


def ziele(state, fids=(), bereiche=()) -> list[tuple[int, int]]:
    """``(fid, k)`` der gewaehlten Bildschirme/Bereiche (leer = alle)."""
    st = steuerung(state)
    alle = st.alle_ziele({int(f) for f in fids} if fids else None)
    if bereiche:
        b = {int(k) for k in bereiche}
        alle = [z for z in alle if z[1] in b]
    return alle


def kachel(state, platz: int) -> L.Kachel | None:
    """Die Kachel des Bank-Platzes ``platz`` (None = leer)."""
    try:
        bank = steuerung(state).bank()
    except Exception:
        return None
    return next((k for k in L.kacheln_aus_bank(bank) if k.platz == int(platz)), None)


def kacheln(state, spur: str = "clip") -> list[L.Kachel]:
    """Alle belegten Plaetze einer Spur (``clip``/``overlay``/``alle``)."""
    try:
        bank = steuerung(state).bank()
    except Exception:
        return []
    alle = L.kacheln_aus_bank(bank)
    return alle if spur == "alle" else [k for k in alle if k.spur == spur]


def _name(art: str, halter) -> str:
    return f"{art}:vc:{halter}"


def clip_taste(state, platz: int, press: bool, halter, fids=(), bereiche=(),
               sofort: bool = False) -> str:
    """Taste „Clip starten“. Normal/Toggle: Druck startet (bzw. stoppt) auf
    dem naechsten Fangpunkt, ``sofort`` zieht ihn mit ⚡ Jetzt vor. Gate:
    laeuft sofort, nur solange gedrueckt. Rueckgabe wie
    ``LiveSteuerung.starten`` (``""`` = nichts getan)."""
    st = steuerung(state)
    name = _name("gate", halter)
    z = ziele(state, fids, bereiche)
    if not press:
        # Loslassen beendet genau das eigene Gate — auch wenn der Platz
        # inzwischen anders belegt ist (sonst klemmt es).
        if st.haelt(name):
            st.gate(L.Kachel(int(platz), ""), z, False, "clip", name=name)
            return "gate"
        return ""
    k = kachel(state, platz)
    if k is None or not z:
        return ""
    if k.trigger == "gate":
        st.gate(k, z, True, k.spur, name=name)
        return "gate"
    r = st.starten(k, z, k.spur)
    if r and sofort:
        st.jetzt({f for f, _k in z})
    return r


def look_taste(state, spalte: int, seite: int = 0, fids=(), bereiche=(),
               sofort: bool = False) -> int:
    """Taste „Look starten“: Spalte ``spalte`` (0-basiert) der Deck-Seite
    ``seite`` wie ▶ im Visual Deck. Gibt die Zahl gesetzter Werte zurueck."""
    st = steuerung(state)
    z = ziele(state, fids, bereiche)
    if not z:
        return 0
    deck = L.deck_aus_bank(st.bank(), max(0, int(seite)))
    n = st.spalte_starten(deck, max(0, int(spalte)), z)
    if n and sofort:
        st.jetzt({f for f, _k in z})
    return n


def jetzt_taste(state, fids=()) -> int:
    """„⚡ Jetzt“: wartende Wechsel sofort (schreibt nichts)."""
    return steuerung(state).jetzt({int(f) for f in fids} if fids else None)


def weiss_taste(state, press: bool, halter, fids=(), bereiche=()) -> None:
    steuerung(state).weiss(ziele(state, fids, bereiche), bool(press),
                           name=_name("weiss", halter))


def stotter_taste(state, press: bool, halter, fids=(), bereiche=()) -> None:
    steuerung(state).stotter(ziele(state, fids, bereiche), bool(press),
                             name=_name("stotter", halter))


def haelt(state, art: str, halter) -> bool:
    st = getattr(state, "_vj_vc_steuerung", None)
    return bool(st is not None and st.haelt(_name(art, halter)))


def loslassen(state, halter) -> bool:
    """Alles, was der Halter ``halter`` gedrueckt haelt, zuruecknehmen
    (Taste geloescht/umgestellt, Widget abgebaut). True = etwas losgelassen."""
    st = getattr(state, "_vj_vc_steuerung", None)
    if st is None:
        return False
    los = False
    for art in HALTE_ARTEN:
        name = _name(art, halter)
        if st.haelt(name):
            if art == "gate":
                st.gate(L.Kachel(0, ""), [], False, "clip", name=name)
            else:
                st._zurueck(name)
            los = True
    return los


def zustand(state, fid: int, k: int, spur: str = "clip") -> dict:
    """Anzeige-Zustand (laufender/wartender Platz, Countdown) — VJ-7."""
    return steuerung(state).zustand(fid, k, spur)


def show_wechsel(state) -> None:
    """Gehaltene Vorwerte gehoeren zur alten Show: verwerfen, nie zurueckschreiben."""
    st = getattr(state, "_vj_vc_steuerung", None)
    if st is not None:
        st.vergessen()


def bildschirm_fids(state) -> list[int]:
    """fids ALLER gepatchten Bildschirme (jeder Modus, nicht nur Clip)."""
    try:
        return [int(fx.fid) for fx in state.get_patched_fixtures()
                if BP.ist_bildschirm(fx)]
    except Exception:
        return []


def master_fader(state, wert: int) -> int:
    """Fader „Bildschirm-Master (alle Bildschirme)“: Master-Dimmer (Kanal 1,
    Attribut ``intensity``) aller gepatchten Bildschirme — ohne Gruppe. Nur
    dieser eine Programmer-Wert je Bildschirm: Bereichs-Dimmer und Farbe
    bleiben unberuehrt (Farbe zieht nie den Dimmer mit und umgekehrt).
    Blackout und Grand-Master gewinnen weiter. Gibt die Zahl der
    Bildschirme zurueck."""
    fids = bildschirm_fids(state)
    if fids:
        steuerung(state).master_setzen(fids, wert)
    return len(fids)


def paletten_taste(state, name: str, fids=(), bereiche=(), sofort: bool = False):
    """VJ-19: Taste „Bildschirm-Palette“ — die Bildschirm-Palette ``name`` auf
    die gewaehlten Bildschirme/Bereiche (leer = alle, jeder Modus). Clip/
    Overlay wechseln auf dem Fangpunkt (``sofort`` = ⚡ Jetzt), fehlende
    Kanaele werden ausgelassen. Nur Programmer-Werte, nie der Master.
    Gibt den ``paletten.Bericht`` zurueck (``None`` = Palette fehlt)."""
    from . import paletten as P
    p = P.finden(name)
    if p is None:
        return None
    return P.anwenden(state, p, P.ziele(state, fids, bereiche), sofort=sofort)
