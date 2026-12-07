"""VJ-1g: das Bild der Bildschirme in der 3D-Vorschau — ein Kanal je Seite.

Der Bildschirm-Renderer (``src/core/vj/renderer.py``) legt sein neuestes Bild
mit Bildnummer und Show-Generation in einen Ein-Platz-Puffer.
``VjAusgabe.anzeige_bild`` liefert davon das, was auch das Ausgabefenster
zeigt — schwarz bei BLACKOUT, „Bildschirm schwarz“ oder Watchdog. Dieser Kanal
verkleinert es und schiebt es per ``runJavaScript`` an
``window.__lightos.applyScreens`` (``scene_src/bridge/screen_apply.js``).

Regeln (Muster ``dmx_push.py``):
  * Groesse und Takt je Qualitaetsstufe (``quality_tiers.VORSCHAU``):
    Niedrig 64x36 bei 6 Hz, Hoch 128x72 bei 10 Hz, Maximal 160x90 bei 15 Hz.
  * Hoechstens EIN Batch je Seite unterwegs; ohne Rueckruf nach
    ``timeout_s`` (0,5 s) gilt er als verloren und wird neu gebaut.
  * Gesendet wird nur, was neu ist: eine neue Bildnummer je Bildschirm.
    Steht das Bild (Freeze, kein neues Bild), geht nichts ueber die Leitung.
  * Schwarz (``Bild.schwarz``) geht GENAU EINMAL als schwarzes Bild hinaus,
    danach Pause bis zum ersten nicht-schwarzen Bild.
  * ``gen`` = Show-Generation der ``VjAusgabe``, ``seq`` = Sendenummer. JS
    verwirft Bilder einer aelteren Generation und aeltere Sendenummern je
    Bildschirm.
  * Bestaetigt gilt ein Bild erst mit dem Rueckruf der Seite. ``-1`` (Seite
    nicht bereit), Timeout oder Neuladen (``loadStarted``) -> alles vergessen,
    der naechste Takt schickt den aktuellen Stand neu.
  * Am VIZ-70-Gate des ``VisualizerService`` vorbei: der Kanal hat einen
    eigenen Zeitgeber, der nur laeuft, solange die Seite sichtbar ist
    (:meth:`aktiv`).
  * Solange die Seite sichtbar ist, haelt der Kanal die Renderer der
    ``VjAusgabe`` am Laufen (eigener Halter, ``VjAusgabe.starten(halter=…)``)
    — die Vorschau zeigt den Inhalt also auch ohne offenes Ausgabefenster.
    Beim Verstecken laesst er los. Texte erscheinen erst mit offenem
    Ausgabefenster (die Textmasken entstehen dort im GUI-Thread).

Threads: alles hier laeuft im UI-Thread. ``anzeige_bild`` liest den Puffer
unter dem Lock des Renderers; der Renderer selbst fasst Qt nie an.
"""
from __future__ import annotations

import base64
import json
import time
import weakref
from typing import Callable, Optional

import numpy as np

from src.ui.visualizer.quality_tiers import vorschau_stufe

PUSH_TIMEOUT_S = 0.5
# Wie dmx_push: ein Takt ein paar Millisekunden zu frueh darf schon senden.
_TAKT_TOLERANZ_S = 0.008


def verkleinern(pixel, breite: int, hoehe: int) -> np.ndarray:
    """``(H, W, 3)`` uint8 -> ``(hoehe, breite, 3)``, je Zielpixel der Wert in
    der Mitte seines Quellfelds. Groesser als die Quelle wird nie gerechnet."""
    a = np.asarray(pixel)
    if a.ndim != 3 or a.shape[2] < 3 or a.shape[0] == 0 or a.shape[1] == 0:
        return np.zeros((max(1, int(hoehe)), max(1, int(breite)), 3), np.uint8)
    h0, w0 = a.shape[0], a.shape[1]
    b = max(1, min(int(breite), w0))
    h = max(1, min(int(hoehe), h0))
    ys = ((np.arange(h) + 0.5) * h0 / h).astype(np.intp)
    xs = ((np.arange(b) + 0.5) * w0 / b).astype(np.intp)
    return np.ascontiguousarray(a[ys][:, xs, :3], dtype=np.uint8)


def bild_eintrag(fid: int, bild, breite: int, hoehe: int, seq: int) -> dict:
    """Eintrag fuer ``applyScreens``. Schwarz traegt keine Pixel — JS legt
    ein schwarzes Bild in der gemeldeten Groesse an."""
    if getattr(bild, "schwarz", False):
        p = getattr(bild, "pixel", None)
        h0, w0 = (p.shape[0], p.shape[1]) if p is not None and p.ndim == 3 else (hoehe, breite)
        return {"fid": int(fid), "w": max(1, min(int(breite), w0)),
                "h": max(1, min(int(hoehe), h0)), "seq": int(seq),
                "nr": int(bild.nummer), "schwarz": True}
    klein = verkleinern(bild.pixel, breite, hoehe)
    return {"fid": int(fid), "w": int(klein.shape[1]), "h": int(klein.shape[0]),
            "seq": int(seq), "nr": int(bild.nummer), "schwarz": False,
            "px": base64.b64encode(klein.tobytes()).decode("ascii")}


def vorschau_skript(eintraege: list, gen: int) -> str:
    """Skript fuer ``runJavaScript``; Rueckgabe in JS ist eine ZAHL (VIZ-65)."""
    arr = json.dumps(eintraege, ensure_ascii=True, separators=(",", ":"))
    return ("(function(){var L=window.__lightos;"
            "return(L&&L.applyScreens)?L.applyScreens(%s,%d):-1;})()"
            % (arr, int(gen)))


class BildschirmVorschauKanal:
    """Bild der Bildschirme an EINE Seite (3D-Fenster oder Live-View-Spiegel)."""

    def __init__(self, view, state, *, tier: str = "high",
                 clock: Callable[[], float] = time.monotonic,
                 timeout_s: float = PUSH_TIMEOUT_S, zeitgeber: bool = True):
        self._view_ref = weakref.ref(view)
        self._state_ref = weakref.ref(state) if _schwach_moeglich(state) else (lambda s=state: s)
        self._clock = clock
        self.timeout_s = float(timeout_s)
        self.breite, self.hoehe, self.hz = vorschau_stufe(tier)
        # fid -> (bildnummer, schwarz, (b, h)) des zuletzt BESTAETIGTEN Bilds.
        self._gesendet: dict = {}
        self._gen: Optional[int] = None
        # (Sendenummer, gesendet_um, {fid: schluessel}) des Batches unterwegs.
        self._inflight: Optional[tuple] = None
        self._send_nr = 0
        self._last_send = float("-inf")
        self._aktiv = False
        self._timer = None
        # Halter in ``VjAusgabe``: die Renderer laufen auch ohne offenes
        # Ausgabefenster, solange diese Seite sichtbar ist.
        self._halter = f"vorschau-{id(self):x}"
        self._gehalten = None            # die VjAusgabe, die wir halten
        self.stats = {"batches": 0, "bilder": 0, "schwarz": 0, "bytes": 0,
                      "nicht_bereit": 0, "timeouts": 0, "resets": 0}
        if zeitgeber:
            self._timer_anlegen()
        self._verbinden(view)

    # ── Lebenszyklus ─────────────────────────────────────────────────────────
    def _timer_anlegen(self) -> None:
        from PySide6.QtCore import QTimer, Qt
        t = QTimer()
        t.setTimerType(Qt.TimerType.PreciseTimer)        # VIZ-86
        ref = weakref.ref(self)

        def _tick():
            kanal = ref()
            if kanal is not None:
                kanal.tick()
        t.timeout.connect(_tick)
        self._timer = t

    def _verbinden(self, view) -> None:
        ref = weakref.ref(self)

        def _reset(*_a):
            kanal = ref()
            if kanal is not None:
                kanal.reset()
        for quelle, signal in ((view, "loadStarted"),
                               (getattr(view, "page", lambda: None)(),
                                "renderProcessTerminated")):
            sig = getattr(quelle, signal, None) if quelle is not None else None
            if sig is None:
                continue
            try:
                sig.connect(_reset)
            except Exception:                            # noqa: BLE001
                pass

    def aktiv(self, an: bool) -> None:
        """Seite sichtbar/versteckt: Zeitgeber an/aus. Beim Wieder-Zeigen
        alles neu schicken (die Seite koennte inzwischen neu gebaut sein)."""
        an = bool(an)
        if an and not self._aktiv:
            self._gesendet = {}
        self._aktiv = an
        if not an:
            self._renderer_loslassen()
        t = self._timer
        if t is None:
            return
        try:
            if an:
                t.start(max(1, int(1000 / self.hz)))
            else:
                t.stop()
        except RuntimeError:
            pass

    def _renderer_halten(self, ausgabe) -> None:
        if self._gehalten is not ausgabe:
            self._renderer_loslassen()
        try:
            if not ausgabe.haelt_laufen(self._halter):
                ausgabe.starten(halter=self._halter)
                self._gehalten = ausgabe
        except Exception as e:                           # noqa: BLE001
            print(f"[BildschirmVorschau] ERROR: Renderer nicht gestartet: {e}")

    def _renderer_loslassen(self) -> None:
        ausgabe, self._gehalten = self._gehalten, None
        if ausgabe is None:
            return
        try:
            ausgabe.stoppen(0.5, halter=self._halter)
        except Exception as e:                           # noqa: BLE001
            print(f"[BildschirmVorschau] ERROR: Renderer nicht freigegeben: {e}")

    @property
    def ist_aktiv(self) -> bool:
        return self._aktiv

    def stufe_setzen(self, tier) -> None:
        b, h, hz = vorschau_stufe(tier)
        if (b, h) != (self.breite, self.hoehe):
            self._gesendet = {}              # andere Groesse -> neu schicken
        self.breite, self.hoehe, self.hz = b, h, hz
        if self._aktiv and self._timer is not None:
            try:
                self._timer.start(max(1, int(1000 / hz)))
            except RuntimeError:
                pass

    def reset(self) -> None:
        """Seite laedt neu / Renderer weg: nichts gilt mehr als angekommen."""
        self._inflight = None
        self._gesendet = {}
        self.stats["resets"] += 1

    def beenden(self) -> None:
        self.aktiv(False)
        t, self._timer = self._timer, None
        if t is not None:
            try:
                t.deleteLater()
            except RuntimeError:
                pass

    # ── Takt ─────────────────────────────────────────────────────────────────
    def _ausgabe(self):
        state = self._state_ref()
        return getattr(state, "vj_ausgabe", None) if state is not None else None

    def tick(self) -> bool:
        """Ein Takt: True, wenn ein Batch hinausging."""
        jetzt = self._clock()
        ausgabe = self._ausgabe()
        if (self._aktiv and ausgabe is not None
                and hasattr(ausgabe, "haelt_laufen") and ausgabe.fids()):
            self._renderer_halten(ausgabe)
        if self._inflight is not None:
            if jetzt - self._inflight[1] < self.timeout_s:
                return False
            # Rueckruf verloren (Reload, Renderer weg, Seite haengt).
            self.stats["timeouts"] += 1
            self._inflight = None
            self._gesendet = {}
        if jetzt - self._last_send < 1.0 / self.hz - _TAKT_TOLERANZ_S:
            return False
        if ausgabe is None:
            return False
        try:
            fids = list(ausgabe.fids())
        except Exception:                                # noqa: BLE001
            return False
        if not fids:
            return False
        gen = int(getattr(ausgabe, "generation", 0) or 0)
        if gen != self._gen:
            self._gesendet = {}
            self._gen = gen
        groesse = (self.breite, self.hoehe)
        eintraege, neu = [], {}
        seq = self._send_nr + 1
        for fid in fids:
            try:
                bild = ausgabe.anzeige_bild(fid)
            except Exception:                            # noqa: BLE001
                bild = None
            if bild is None:
                continue
            schwarz = bool(getattr(bild, "schwarz", False))
            alt = self._gesendet.get(fid)
            if alt is not None and alt[2] == groesse:
                if schwarz and alt[1]:
                    continue                 # schwarz steht schon da
                if not schwarz and not alt[1] and alt[0] == bild.nummer:
                    continue                 # kein neues Bild
            eintraege.append(bild_eintrag(fid, bild, self.breite, self.hoehe, seq))
            neu[fid] = (bild.nummer, schwarz, groesse)
        if not eintraege:
            return False
        return self._senden(eintraege, neu, gen, jetzt)

    def _senden(self, eintraege, neu, gen, jetzt) -> bool:
        view = self._view_ref()
        if view is None:
            return False
        skript = vorschau_skript(eintraege, gen)
        self._send_nr += 1
        nr = self._send_nr
        self._inflight = (nr, jetzt, neu)
        self._last_send = jetzt
        self.stats["batches"] += 1
        self.stats["bytes"] += len(skript)
        for e in eintraege:
            self.stats["schwarz" if e["schwarz"] else "bilder"] += 1
        ref = weakref.ref(self)

        def _antwort(r, nr=nr):
            kanal = ref()
            if kanal is not None:
                kanal._on_result(nr, r)
        try:
            view.page().runJavaScript(skript, _antwort)
        except Exception as e:                           # noqa: BLE001
            self._inflight = None
            print(f"[BildschirmVorschau] runJavaScript fehlgeschlagen: {e}")
            return False
        return True

    def _on_result(self, nr: int, r) -> None:
        if self._inflight is None or self._inflight[0] != nr:
            return                       # Antwort auf einen verworfenen Batch
        neu = self._inflight[2]
        self._inflight = None
        try:
            n = int(r)
        except (TypeError, ValueError):
            n = -1
        if n < 0:
            self.stats["nicht_bereit"] += 1
            self._gesendet = {}
            return
        self._gesendet.update(neu)


def _schwach_moeglich(obj) -> bool:
    try:
        weakref.ref(obj)
        return True
    except TypeError:
        return False


def create_bildschirm_vorschau(besitzer, tier: str = "high"):
    """Kanal fuer ``besitzer._view`` — ``None`` ohne echte Seite (Bestands-
    tests mit ``SimpleNamespace``-Besitzern, s. ``create_dmx_push``)."""
    view = getattr(besitzer, "_view", None)
    state = getattr(besitzer, "_state", None)
    if view is None or state is None or not hasattr(view, "page"):
        return None
    try:
        return BildschirmVorschauKanal(view, state, tier=tier)
    except Exception as e:                               # noqa: BLE001
        print(f"[BildschirmVorschau] ERROR: Kanal nicht angelegt: {e}")
        return None
