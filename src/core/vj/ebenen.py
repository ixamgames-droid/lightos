"""VJ-5: Ebenen-Compositor — einen :class:`~.clip.ClipDaten` zu einem Bild.

Je Ebene (unten zuerst, hoechstens :data:`~.clip.MAX_EBENEN`):

    Block an der Clip-Position bestimmen -> Modulatoren -> Erzeuger
    (Katalog-Inhalt) -> Helligkeit -> Mischmodus mit Deckkraft

**Mischmodi** (ganzzahlig in uint16, kein float-Bild):

* ``normal``          oben ersetzt unten
* ``addieren``        unten + oben, bei 255 gekappt
* ``multiplizieren``  unten · oben / 255 (dunkelt ab)
* ``bildschirm``      255 − (255−unten)·(255−oben)/255 (hellt auf)

Die Deckkraft blendet zwischen „unten“ und dem Mischergebnis.

Farbe, Dimmer, Master und Strobe wirken erst danach im Bereichs-Compositor
(:mod:`.bild`) — ein Clip arbeitet mit voller Helligkeit, die Einfaerbung
aendert den Dimmer nie.

**Zustand:** Erzeuger halten zum Teil Zustand (Matrix, Medien). Der
:class:`ErzeugerCache` gehoert EINEM Bereichs-Compositor und damit einem
Render-Thread; er wird nie geteilt. Was ein Bild lang nicht gebraucht wurde,
faellt beim naechsten :meth:`ErzeugerCache.aufraeumen` heraus.

Qt-frei.
"""
from __future__ import annotations

import numpy as np

from . import inhalte, katalog
from .clip import ClipDaten, MISCHMODI

#: Parameter, die ein Modulator ausser den Block-Parametern treffen kann.
#: ``deckkraft`` gehoert zur Ebene, ``helligkeit`` (0..1) zum Block.
#: VJ-8: ``tempo`` ist ein gewoehnlicher Block-Parameter (Beat-Faktor).
EBENEN_PARAMETER = ("deckkraft", "helligkeit")


def mischen(unten: np.ndarray, oben: np.ndarray, modus: str,
            deckkraft: float = 1.0) -> np.ndarray:
    """``oben`` mit ``modus`` und ``deckkraft`` (0..1) auf ``unten`` (beide
    HxWx3 uint8, gleiche Form). Gibt ein neues uint8-Bild zurueck."""
    try:
        d = float(deckkraft)
    except (TypeError, ValueError):
        d = 1.0
    a = int(round(max(0.0, min(1.0, d if d == d else 0.0)) * 256))
    if a <= 0:
        return unten
    if modus not in MISCHMODI:
        modus = "normal"
    if modus == "normal" and a >= 256:
        return oben                      # deckt ganz: nichts zu rechnen
    o = oben.astype(np.uint16)
    if modus == "normal":
        z = o
    else:
        u = unten.astype(np.uint16)
        if modus == "addieren":
            z = np.minimum(u + o, 255)
        elif modus == "multiplizieren":
            z = (u * o + 127) // 255
        else:                                   # bildschirm
            z = 255 - ((255 - u) * (255 - o) + 127) // 255
    if a >= 256:
        return z.astype(np.uint8)
    u = unten.astype(np.uint16)
    return ((u * (256 - a) + z * a) >> 8).astype(np.uint8)


def ueberblenden(alt: np.ndarray, neu: np.ndarray, t: float) -> np.ndarray:
    """Lineare Ueberblendung ``alt`` -> ``neu`` (t 0..1)."""
    return mischen(alt, neu, "normal", t)


class ErzeugerCache:
    """``schluessel -> Erzeuger`` fuer einen Bereich; nur im Render-Thread."""

    def __init__(self):
        self._erzeuger: dict = {}
        self._benutzt: set = set()

    def holen(self, schluessel, inhalt_id: int) -> inhalte.Erzeuger:
        key = (schluessel, int(inhalt_id))
        erz = self._erzeuger.get(key)
        if erz is None:
            erz = self._erzeuger[key] = inhalte.erzeuger_fuer(inhalt_id)
        self._benutzt.add(key)
        return erz

    def umbenennen(self, spur: str, umzug) -> None:
        """Nachbesserung VJ-5: Schluessel ``(spur, alt, …)`` auf den neuen
        Platz umhaengen — ein verschobener Clip rechnet ohne Neustart weiter."""
        neu = {}
        for key, erz in self._erzeuger.items():
            sch, iid = key
            if (isinstance(sch, tuple) and len(sch) >= 2 and sch[0] == spur
                    and sch[1] in umzug):
                key = ((sch[0], int(umzug[sch[1]]), *sch[2:]), iid)
            neu[key] = erz
        self._erzeuger = neu
        self._benutzt = set()

    def aufraeumen(self) -> None:
        """Erzeuger verwerfen, die seit dem letzten Aufraeumen ungenutzt sind.
        VJ-6: wer Threads haelt (Video), wird dabei geschlossen."""
        for k in [k for k in self._erzeuger if k not in self._benutzt]:
            _schliessen(self._erzeuger.pop(k))
        self._benutzt = set()

    def schliessen(self) -> None:
        """Alle Erzeuger schliessen (Abbau des Bereichs)."""
        for erz in self._erzeuger.values():
            _schliessen(erz)
        self._erzeuger = {}
        self._benutzt = set()

    def meldung(self) -> str:
        """VJ-6: erste Meldung eines benutzten Erzeugers (fehlendes Video …)."""
        for k in self._benutzt:
            m = getattr(self._erzeuger.get(k), "meldung", "")
            if m:
                return m
        return ""

    def __len__(self) -> int:
        return len(self._erzeuger)


def _schliessen(erz) -> None:
    f = getattr(erz, "schliessen", None)
    if f is not None:
        try:
            f()
        except Exception:
            pass


def clip_vorladen(clip: ClipDaten, b: int, h: int, *, cache: ErzeugerCache,
                  schluessel=()) -> bool:
    """VJ-6: Medien-Ebenen eines Clips, der gleich auf dem Fang startet, schon
    jetzt dekodieren (Startbild). Dieselben Cache-Schluessel wie
    :func:`clip_bild` — nach dem Fang rechnet derselbe Erzeuger weiter, ohne
    schwarzes Bild. True = alles bereit."""
    bereit = True
    for ebene in clip.sichtbare_ebenen():
        block = ebene.block_bei(clip.lokal(0.0))
        if block is None:
            continue
        iid = block.inhalt_id()
        e = katalog.nach_id(iid)
        if e is None or e.art != "medien":
            continue
        erz = cache.holen((*schluessel, ebene.id, block.id), iid)
        f = getattr(erz, "vorladen", None)
        if f is not None and not f(b, h, dict(block.param)):
            bereit = False
    return bereit


def _farben(param: dict):
    roh = param.get("farben")
    if not isinstance(roh, list):
        return None
    out = []
    for c in roh[:8]:
        if isinstance(c, (list, tuple)) and len(c) >= 3:
            try:
                out.append(tuple(max(0, min(255, int(v))) for v in c[:3]))
            except (TypeError, ValueError):
                continue
    return tuple(out) or None


def _block_bild(ebene, block, pos: float, b: int, h: int, *, cache, schluessel,
                zeit, saat, spektrum, pegel):
    """Bild und Deckkraft EINES Blocks an der Clip-Position ``pos`` (darf fuer
    Uebergaenge hinter seinem Ende liegen). None = traegt nichts bei."""
    iid = block.inhalt_id()
    if iid == katalog.SCHWARZ and ebene.mischmodus in ("addieren", "bildschirm"):
        return None                  # Schwarz addiert/hellt nichts auf
    im_block = pos - block.start_beat
    if block.versatz:
        # VJ-9: hinterer Teil eines geteilten Blocks laeuft ohne Sprung weiter.
        im_block += block.versatz
    im_block = max(0.0, im_block)
    param = dict(block.param)
    deck = float(ebene.deckkraft)
    # VJ-8 Pruefung: der Grundwert „Helligkeit“ (Block-Parameter, Inspektor
    # und Makro) wirkt. Clips vor VJ-8 haben den Schluessel nie: 1.0, bitgleich.
    hell = param.get("helligkeit", 1.0)
    if not isinstance(hell, (int, float)) or isinstance(hell, bool):
        hell = 1.0
    hell = float(hell)
    for m in block.modulatoren:
        if m.param == "deckkraft":
            deck = m.anwenden(deck, im_block, saat=saat, spektrum=spektrum)
        elif m.param == "helligkeit":
            hell = m.anwenden(hell, im_block, saat=saat, spektrum=spektrum)
        else:
            grund = param.get(m.param, 0.0)
            if isinstance(grund, (int, float)) and not isinstance(grund, bool):
                param[m.param] = m.anwenden(float(grund), im_block, saat=saat,
                                            spektrum=spektrum)
    deck = max(0.0, min(1.0, deck))
    if deck <= 0.0:
        return None
    erz = cache.holen((*schluessel, ebene.id, block.id), iid)
    # VJ-8: ``tempo`` (Block-Parameter, Standard 1) streckt die Beat-Zeit
    # des Erzeugers — 2 = doppelt so schnell. Ohne den Schluessel (alle
    # Clips vor VJ-8) bleibt das Bild bitgleich.
    tempo = param.get("tempo")
    beat_e = im_block
    if isinstance(tempo, (int, float)) and not isinstance(tempo, bool):
        beat_e = im_block * max(0.0, min(16.0, float(tempo)))
    ktx = inhalte.Kontext(beat=beat_e, zeit=zeit, saat=saat + ebene.id * 7919,
                          spektrum=spektrum, pegel=float(pegel or 0.0),
                          parameter=param)
    farben = _farben(param)
    if farben:
        ktx.farben = farben
    bild = erz.bild(b, h, ktx)
    hell = max(0.0, min(1.0, hell))
    if hell < 1.0:
        bild = ((bild.astype(np.uint16) * int(round(hell * 256))) >> 8).astype(np.uint8)
    return bild, deck


def weiss_blitz_staerke(anteil: float) -> float:
    """VJ-9: Weiss-Blitz 0..1 im Fenster — Spitze (1) genau auf der Grenze."""
    return max(0.0, 1.0 - abs(2.0 * float(anteil) - 1.0))


def _aufhellen(bild: np.ndarray, k: float) -> np.ndarray:
    """``bild`` um ``k`` (0..1) Richtung Weiss ziehen (neues Bild)."""
    a = int(round(max(0.0, min(1.0, k)) * 256))
    if a <= 0:
        return bild
    u = bild.astype(np.uint16)
    return ((u * (256 - a) + 255 * a) >> 8).astype(np.uint8)


def _uebergang(out, ebene, u, pos, b, h, kw):
    """VJ-9: Ebene mit Uebergang ``u`` auf ``out`` mischen."""
    t = u.anteil(pos) or 0.0
    if u.art == "weiss_blitz":
        blk = ebene.block_bei(pos)
        r = _block_bild(ebene, blk, pos, b, h, **kw) if blk is not None else None
        bild, deck = r if r is not None else (np.zeros((h, b, 3), np.uint8),
                                              max(0.0, min(1.0, float(ebene.deckkraft))))
        if deck <= 0.0:
            return out
        return mischen(out, _aufhellen(bild, weiss_blitz_staerke(t)),
                       ebene.mischmodus, deck)
    alt = ebene.block_bei(u.an_beat - 1e-6)
    neu = ebene.block_bei(u.an_beat)
    teile = []
    for blk in (alt, neu):
        r = _block_bild(ebene, blk, pos, b, h, **kw) if blk is not None else None
        teile.append(out if r is None else mischen(out, r[0], ebene.mischmodus, r[1]))
    a_bild, n_bild = teile
    if u.art == "blende":
        return ueberblenden(a_bild, n_bild, t)
    g = int(round(t * b))
    res = np.array(a_bild, copy=True)
    if g > 0:
        if u.art == "wischen_rechts":       # Grenze wandert nach rechts
            res[:, :g] = n_bild[:, :g]
        else:                               # wischen_links: nach links
            res[:, b - g:] = n_bild[:, b - g:]
    return res


def clip_bild(clip: ClipDaten, b: int, h: int, laufzeit_beats: float, *,
              cache: ErzeugerCache, schluessel=(), zeit: float = 0.0,
              saat: int = 0, spektrum=None, pegel: float = 0.0,
              basis: np.ndarray | None = None) -> np.ndarray:
    """Bild eines Clips ``laufzeit_beats`` Beats nach seinem Start.

    ``schluessel`` macht die Erzeuger im ``cache`` eindeutig (Spur, Platz) —
    derselbe Clip auf Clip- und Overlay-Spur rechnet getrennt. ``basis``:
    die Ebenen mischen sich auf dieses Bild statt auf Schwarz (Overlay-Spur
    ueber dem Hauptclip); es wird nicht veraendert.

    VJ-9: liegt die Position im Fenster eines Uebergangs der Ebene
    (Weiss-Blitz, Blende, Wischen), rechnet :func:`_uebergang`. Ebenen ohne
    Uebergaenge (alle Clips vor VJ-9) laufen unveraendert, bitgleich."""
    out = np.zeros((h, b, 3), np.uint8) if basis is None else basis
    pos = clip.lokal(laufzeit_beats)
    kw = dict(cache=cache, schluessel=schluessel, zeit=zeit, saat=saat,
              spektrum=spektrum, pegel=pegel)
    for ebene in clip.sichtbare_ebenen():
        u = ebene.uebergang_bei(pos) if ebene.uebergaenge else None
        if u is not None:
            out = _uebergang(out, ebene, u, pos, b, h, kw)
            continue
        block = ebene.block_bei(pos)
        if block is None:
            continue
        r = _block_bild(ebene, block, pos, b, h, **kw)
        if r is None:
            continue
        out = mischen(out, r[0], ebene.mischmodus, r[1])
    return out
