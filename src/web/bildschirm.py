"""VJ-17: Web-Bildschirm — ein Browser-Geraet zeigt das Bild eines Bildschirms.

Variante A aus dem Backlog: **der Rechner rendert**, der Browser zeigt nur an.
Es gibt keinen zweiten Renderer: der :class:`WebSender` eines Bildschirms
liest das Bild, das der vorhandene Renderer ohnehin in seinen Ein-Platz-Puffer
legt (``VjAusgabe.anzeige_bild`` — mit Blackout, Schwarz-Flag, Watchdog), und
kodiert es als JPEG.

**Transport: Long-Poll ueber HTTP** (``GET /bildschirm/<fid>/bild?nach=<nr>``)
statt WebSocket oder MJPEG. Begruendung:

* Jede Anfrage laeuft durch das vorhandene ``before_request``-Gate des
  Webservers (Schluessel, Auth-Epoche) — ein Socket laeuft nach dem Verbinden
  nicht mehr hindurch (CDX-24/QA96-20).
* Ein Client hat immer genau **ein** Bild unterwegs: die naechste Anfrage
  bekommt das dann *neueste* Bild. Ein langsamer Client verpasst Bilder, baut
  aber nie eine Warteschlange auf (Socket.IO puffert je Verbindung beliebig
  viele Nachrichten, MJPEG schreibt in einen blockierenden Strom).
* Kodiert wird einmal je Bild im Sender-Thread, nie im Render- oder im
  DMX-Thread; der Renderer merkt nichts von den Clients.
* Der Browser erkennt einen Abbruch selbst (kein Bild seit 1 s -> Schwarz),
  das geht mit ``fetch`` einfach, mit einem MJPEG-``<img>`` nicht.

Bildrate: der Sender kodiert hoechstens ``fps`` Bilder je Sekunde und nur,
wenn sich das Bild geaendert hat — alle :data:`LEBENSZEICHEN_S` kommt dasselbe
Bild mit neuer Nummer erneut (Freeze), damit der Browser nicht auf Schwarz
faellt. Ohne Client (seit :data:`CLIENT_WEG_S`) kodiert er nichts.

Die Seite kann nichts steuern: es gibt nur die beiden GET-Routen.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np

#: Ein Client gilt als verbunden, solange er spaetestens so oft (s) fragt.
CLIENT_WEG_S = 2.5
#: So lange (s) wartet eine Bild-Anfrage hoechstens auf ein neues Bild.
WARTEN_S = 0.8
#: Spaetestens so oft (s) geht dasselbe Bild erneut raus (Freeze, Standbild
#: des Inhalts) — der Browser schaltet nach 1 s ohne Bild auf Schwarz.
LEBENSZEICHEN_S = 0.4
#: Schwarzbild, wenn der Renderer (noch) nichts hat.
_SCHWARZ_GROESSE = (640, 360)


@dataclass(frozen=True)
class WebBild:
    nummer: int
    jpeg: bytes
    breite: int
    hoehe: int
    zeit: float
    schwarz: bool = False


def kodiere_jpeg(pixel: np.ndarray, qualitaet: int = 70) -> bytes:
    """``(H, W, 3) uint8`` -> JPEG-Bytes ueber Qt (``QImage.save`` in einen
    ``QBuffer``; Qt ist ohnehin da, Pillow nur eine Entwickler-Abhaengigkeit)."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage
    a = np.ascontiguousarray(pixel, dtype=np.uint8)
    h, w = int(a.shape[0]), int(a.shape[1])
    img = QImage(a.data, w, h, 3 * w, QImage.Format.Format_RGB888)
    daten = QByteArray()
    puffer = QBuffer(daten)
    puffer.open(QIODevice.OpenModeFlag.WriteOnly)
    try:
        if not img.save(puffer, "JPEG", int(max(1, min(100, qualitaet)))):
            raise RuntimeError("JPEG-Kodierung fehlgeschlagen")
    finally:
        puffer.close()
    return bytes(daten.data())


class WebSender:
    """Kodiert das neueste Bild eines Bildschirms fuer die Browser (Thread)."""

    def __init__(self, fid: int, quelle: Callable, *, fps: float = 25,
                 qualitaet: int = 70, uhr: Callable[[], float] | None = None,
                 kodierer: Callable = kodiere_jpeg):
        self.fid = int(fid)
        self._quelle = quelle            # () -> renderer.Bild | None
        self._uhr = uhr or time.monotonic
        self._kodierer = kodierer
        self.fps = 25.0
        self.qualitaet = 70
        self.einstellen(fps, qualitaet)
        self._bed = threading.Condition()
        self._bild: WebBild | None = None
        self._nummer = 0
        self._schluessel = None          # (Renderer-Nummer, Generation, schwarz, q)
        self._clients: dict[str, float] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.kodiert = 0                 # Zahl der kodierten Bilder (Messung)
        self.kodierzeit = 0.0            # s, letztes Bild
        self.fehler = 0

    # ── Einstellungen ────────────────────────────────────────────────────────
    def einstellen(self, fps=None, qualitaet=None) -> None:
        if fps is not None:
            try:
                self.fps = max(1.0, min(30.0, float(fps)))
            except (TypeError, ValueError):
                pass
        if qualitaet is not None:
            try:
                self.qualitaet = int(max(20, min(95, int(qualitaet))))
            except (TypeError, ValueError):
                pass

    # ── Clients ──────────────────────────────────────────────────────────────
    def client_gesehen(self, kennung: str) -> None:
        with self._bed:
            self._clients[str(kennung)[:40]] = self._uhr()

    def clients(self) -> int:
        """Zahl der Browser, die in den letzten :data:`CLIENT_WEG_S` gefragt
        haben (Anzeige im Bildschirm-Dialog)."""
        jetzt = self._uhr()
        with self._bed:
            for k in [k for k, t in self._clients.items() if jetzt - t > CLIENT_WEG_S]:
                del self._clients[k]
            return len(self._clients)

    # ── Bilder ───────────────────────────────────────────────────────────────
    def neuestes(self) -> WebBild | None:
        with self._bed:
            return self._bild

    def naechstes(self, nach: int, kennung: str = "", warten: float = WARTEN_S):
        """Das neueste Bild mit Nummer > ``nach`` — wartet hoechstens
        ``warten`` Sekunden (``None`` = keins). Blockiert nur den
        Anfrage-Thread dieses Clients."""
        if kennung:
            self.client_gesehen(kennung)
        ende = self._uhr() + max(0.0, float(warten))
        with self._bed:
            while not self._stop.is_set():
                b = self._bild
                # Nummer des Browsers groesser als alles, was dieser Sender
                # je vergeben hat: der Sender ist neu (Show-Wechsel, Aus/Ein,
                # Ausgabeart umgestellt) und zaehlt wieder ab 1 — dann gilt
                # sofort das neueste Bild statt minutenlang Schwarz.
                if b is not None and (b.nummer > int(nach) or int(nach) > self._nummer):
                    return b
                rest = ende - self._uhr()
                if rest <= 0:
                    return None
                self._bed.wait(min(rest, 0.1))
        return None

    def takt(self) -> WebBild | None:
        """Einen Sende-Takt: das Renderer-Bild holen und — wenn neu oder ein
        Lebenszeichen faellig ist — als neues :class:`WebBild` ablegen.
        Thread-Schleife; Tests rufen es direkt."""
        b = self._quelle()
        jetzt = self._uhr()
        if b is None:
            pixel = np.zeros((_SCHWARZ_GROESSE[1], _SCHWARZ_GROESSE[0], 3), np.uint8)
            schluessel, schwarz = ("leer",), True
        else:
            pixel, schwarz = b.pixel, bool(b.schwarz)
            # Schwarzbilder bekommen von anzeige_bild jedes Mal eine neue
            # Zeit — der Schluessel haengt deshalb nicht an der Zeit.
            schluessel = ("schwarz",) if schwarz else (b.nummer, b.generation)
        schluessel = schluessel + (self.qualitaet, pixel.shape)
        with self._bed:
            alt, alt_schluessel = self._bild, self._schluessel
        if alt is not None and schluessel == alt_schluessel:
            if jetzt - alt.zeit < LEBENSZEICHEN_S:
                return None
            neu_jpeg = alt.jpeg                     # dasselbe Bild erneut
        else:
            t0 = time.perf_counter()
            neu_jpeg = self._kodierer(pixel, self.qualitaet)
            self.kodierzeit = time.perf_counter() - t0
            self.kodiert += 1
        with self._bed:
            self._nummer += 1
            self._bild = WebBild(self._nummer, neu_jpeg, int(pixel.shape[1]),
                                 int(pixel.shape[0]), jetzt, schwarz)
            self._schluessel = schluessel
            self._bed.notify_all()
            return self._bild

    # ── Thread ───────────────────────────────────────────────────────────────
    def laeuft(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    def starten(self) -> None:
        if self.laeuft():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._schleife,
                                        name=f"VJ-Web-{self.fid}", daemon=True)
        self._thread.start()

    def stoppen(self, timeout: float = 1.0) -> bool:
        self._stop.set()
        with self._bed:
            self._bed.notify_all()       # wartende Anfragen sofort frei
        t = self._thread
        if t is None:
            return True
        if t is not threading.current_thread():
            t.join(timeout)
        if t.is_alive():
            return False
        self._thread = None
        return True

    def _schleife(self) -> None:
        naechste = time.monotonic()
        while not self._stop.is_set():
            if self.clients() > 0:
                try:
                    self.takt()
                except Exception as e:           # nie still sterben
                    self.fehler += 1
                    try:
                        from src.core.diagnose_log import melde_still
                        melde_still("vj.web", e)
                    except Exception:
                        pass
            naechste += 1.0 / self.fps
            rest = naechste - time.monotonic()
            if rest < -0.5:
                naechste, rest = time.monotonic(), 0.0
            self._stop.wait(max(0.0, rest))


# ── Verzeichnis der laufenden Sender (Webserver-Routen lesen hier) ───────────

_lock = threading.Lock()
_sender: dict[int, WebSender] = {}


def anmelden(sender: WebSender) -> None:
    with _lock:
        alt = _sender.get(sender.fid)
        _sender[sender.fid] = sender
    if alt is not None and alt is not sender:
        alt.stoppen()


def abmelden(fid: int, sender: WebSender | None = None) -> None:
    with _lock:
        s = _sender.get(int(fid))
        if s is None or (sender is not None and s is not sender):
            return
        del _sender[int(fid)]
    s.stoppen()


def sender(fid: int) -> WebSender | None:
    with _lock:
        return _sender.get(int(fid))


def alle_abmelden() -> None:
    with _lock:
        liste = list(_sender.values())
        _sender.clear()
    for s in liste:
        s.stoppen()
