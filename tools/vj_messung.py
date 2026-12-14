#!/usr/bin/env python3
"""VJ-1a: Leistungsmessung fuer die Bildschirm-Ausgabe (numpy-Renderer).

Misst auf DIESEM Rechner, ob der geplante Weg (numpy im eigenen Thread,
Anzeige per QPainter) traegt — bevor Fenster und Renderer gebaut werden:

* **render**  Renderzeit je Inhalt (``src/core/vj/inhalte``) bei 640x360 und
              960x540, fuer ein 2x2-Raster (vier Bereiche) und (VJ-5) fuer
              einen Clip mit 3 Ebenen (Tunnel normal, Ringe addieren,
              Partikel bildschirm, ``src/core/vj/ebenen``) — Median, p95.
* **jitter**  Takt-Treue einer 44-Hz-Schleife (wie der DMX-Ausgabe-Thread:
              Schlaf bis zur Deadline) ohne und mit laufendem Render-Thread
              (Tunnel, 30 fps). Gemessen wird die Verspaetung je Takt.
* **prozess** (VJ-12, ``--nur prozess``) Takt-Treue der 44-Hz-Schleife mit
              1 und 3 Bildschirmen (``--prozesse 1,3``) — einmal als Render-
              Threads im selben Prozess (Thread-Weg), einmal als eigene
              Ausgabeprozesse (``src/core/vj/ausgabeprozess``, Tunnel
              640x360, immer offscreen) samt Sende-Threads im Hauptprozess.
* **anzeige** (nur mit ``--anzeigen``) Zeichenzeit von ``drawImage`` in einem
              Qt-Fenster, das die gerenderten Bilder zeigt.

    python tools/vj_messung.py                       # render + jitter, Tabelle
    python tools/vj_messung.py --dauer 5 --json m.json
    python tools/vj_messung.py --anzeigen            # Fenster 640x360
    python tools/vj_messung.py --nur prozess --prozesse 1,3 --dauer 10
    LIGHTOS_ECHTE_AUSGABE=1 python tools/vj_messung.py --anzeigen --vollbild
        (Windows: venv/Scripts/python.exe, Linux/macOS: ./venv/bin/python)

Sicherheitsregel (STAB-39): **Vollbild nur mit LIGHTOS_ECHTE_AUSGABE=1**
(und ``--vollbild``). Ohne die Freigabe oeffnet das Werkzeug ein normales
Fenster mit Probelauf-Hinweis im Titel; unter ``QT_QPA_PLATFORM=offscreen``
laeuft es ohne Bildschirm durch. Das Werkzeug liest und schreibt keine
App-Daten und oeffnet keine DMX-Ausgabe.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import threading
import time

_WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _WURZEL not in sys.path:
    sys.path.insert(0, _WURZEL)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # tools/ fuer _werkzeug_sandbox, auch beim Import aus Tests

import _werkzeug_sandbox  # noqa: F401,E402  (TOOL-27: eigene Sandbox, vor jedem src-Import)
from src.core.vj import inhalte, katalog          # noqa: E402

GROESSEN = ((640, 360), (960, 540))
TAKT_HZ = 44.0
RENDER_FPS = 30.0
FREIGABE_VAR = "LIGHTOS_ECHTE_AUSGABE"
#: Inhalte, deren Renderzeit gemessen wird (Schluessel aus dem Katalog).
MESS_INHALTE = ("tunnel", "ringe", "partikel", "spektrum", "verlauf",
                "vollfarbe", "matrix_chase", "matrix_plasma")


# ── Freigabe ───────────────────────────────────────────────────────────────

def vollbild_erlaubt() -> bool:
    """Vollbild nur mit ausdruecklicher Freigabe der echten Ausgabe."""
    return (os.environ.get(FREIGABE_VAR) or "").strip() == "1"


def anzeige_modus(vollbild_gewuenscht: bool) -> str:
    """``"vollbild"`` nur bei Wunsch UND Freigabe, sonst ``"fenster"``."""
    return "vollbild" if (vollbild_gewuenscht and vollbild_erlaubt()) else "fenster"


# ── Messen ─────────────────────────────────────────────────────────────────

def _kennzahlen(werte_ms: list[float]) -> dict:
    if not werte_ms:
        return {"n": 0, "median_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
    s = sorted(werte_ms)
    p95 = s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]
    p99 = s[min(len(s) - 1, int(round(0.99 * (len(s) - 1))))]
    return {"n": len(s), "median_ms": round(statistics.median(s), 3),
            "p95_ms": round(p95, 3), "p99_ms": round(p99, 3), "max_ms": round(s[-1], 3)}


def messe_render(bilder: int = 30, groessen=None, schluessel=None) -> list[dict]:
    """Renderzeit je Inhalt und Groesse; dazu ein 2x2-Raster (Tunnel, Ringe,
    Partikel, Spektrum, je ein Viertel)."""
    groessen = GROESSEN if groessen is None else groessen
    schluessel = MESS_INHALTE if schluessel is None else schluessel
    ergebnisse = []
    for b, h in groessen:
        for k in schluessel:
            e = katalog.nach_schluessel(k)
            gen = inhalte.erzeuger_fuer(e.id)
            gen.bild(b, h, inhalte.Kontext())             # Caches fuellen
            zeiten = []
            for i in range(bilder):
                ktx = inhalte.Kontext(beat=i / RENDER_FPS * 2.0, zeit=i / RENDER_FPS)
                t0 = time.perf_counter()
                gen.bild(b, h, ktx)
                zeiten.append((time.perf_counter() - t0) * 1000.0)
            ergebnisse.append({"inhalt": k, "groesse": f"{b}x{h}", **_kennzahlen(zeiten)})
        viertel = [inhalte.erzeuger_fuer(katalog.nach_schluessel(k).id)
                   for k in ("tunnel", "ringe", "partikel", "spektrum")]
        hb, hh = b // 2, h // 2
        zeiten = []
        for i in range(bilder + 1):
            ktx = inhalte.Kontext(beat=i / RENDER_FPS * 2.0)
            t0 = time.perf_counter()
            bild = inhalte.np.empty((h, b, 3), inhalte.np.uint8)
            for j, gen in enumerate(viertel):
                y, x = (j // 2) * hh, (j % 2) * hb
                bild[y:y + hh, x:x + hb] = gen.bild(hb, hh, ktx)
            if i:                                          # erstes = Caches
                zeiten.append((time.perf_counter() - t0) * 1000.0)
        ergebnisse.append({"inhalt": "2x2 (4 Inhalte)", "groesse": f"{b}x{h}",
                           **_kennzahlen(zeiten)})
        ergebnisse.append({"inhalt": "Clip 3 Ebenen", "groesse": f"{b}x{h}",
                           **_kennzahlen(messe_clip(b, h, bilder))})
    return ergebnisse


def messe_clip(b: int, h: int, bilder: int = 30) -> list[float]:
    """VJ-5: Renderzeiten (ms) eines Clips mit 3 Ebenen und 3 Mischmodi."""
    from src.core.vj import clip as vjclip
    from src.core.vj import ebenen
    c = vjclip.einfacher_clip("tunnel", "ringe", "partikel",
                              mischmodi=("normal", "addieren", "bildschirm"))
    cache = ebenen.ErzeugerCache()
    zeiten = []
    for i in range(bilder + 1):
        t0 = time.perf_counter()
        ebenen.clip_bild(c, b, h, i / RENDER_FPS * 2.0, cache=cache)
        if i:                                              # erstes = Caches
            zeiten.append((time.perf_counter() - t0) * 1000.0)
    return zeiten


class _RenderLast(threading.Thread):
    """Render-Thread wie geplant: Tunnel mit 30 fps, Schlaf bis zur Deadline."""

    def __init__(self, b: int, h: int):
        super().__init__(name="vj-messung-render", daemon=True)
        self.b, self.h = b, h
        self.halt = threading.Event()
        self.bilder = 0
        self.letztes = None

    def run(self):
        gen = inhalte.erzeuger_fuer(katalog.nach_schluessel("tunnel").id)
        schritt = 1.0 / RENDER_FPS
        start = naechster = time.perf_counter()
        while not self.halt.is_set():
            t = time.perf_counter() - start
            self.letztes = gen.bild(self.b, self.h, inhalte.Kontext(beat=t * 2.0, zeit=t))
            self.bilder += 1
            naechster += schritt
            rest = naechster - time.perf_counter()
            if rest > 0:
                self.halt.wait(rest)
            else:
                naechster = time.perf_counter()


def messe_takt(dauer: float, last: "_RenderLast | None" = None) -> dict:
    """Verspaetung einer 44-Hz-Schleife (Deadline-Schlaf wie der Ausgabe-Thread)."""
    schritt = 1.0 / TAKT_HZ
    spaet = []
    if last is not None:
        last.start()
    try:
        start = naechster = time.perf_counter() + schritt
        ende = start + max(0.05, float(dauer))
        while True:
            rest = naechster - time.perf_counter()
            if rest > 0:
                time.sleep(rest)
            jetzt = time.perf_counter()
            spaet.append((jetzt - naechster) * 1000.0)
            if jetzt >= ende:
                break
            naechster += schritt
    finally:
        if last is not None:
            last.halt.set()
            last.join(2.0)
    erg = _kennzahlen(spaet)
    if last is not None:
        erg["render_fps"] = round(last.bilder / max(1e-6, dauer), 1)
    return erg


def messe_jitter(dauer: float, groessen=None) -> list[dict]:
    groessen = GROESSEN if groessen is None else groessen
    zeilen = [{"last": "ohne Renderer", **messe_takt(dauer)}]
    for b, h in groessen:
        zeilen.append({"last": f"Tunnel {b}x{h} @ 30 fps",
                       **messe_takt(dauer, _RenderLast(b, h))})
    return zeilen


class _MehrLast:
    """Mehrere Render-Threads als eine Last fuer :func:`messe_takt`."""

    def __init__(self, n: int, b: int, h: int):
        self.lasten = [_RenderLast(b, h) for _ in range(n)]

    def start(self):
        for t in self.lasten:
            t.start()

    @property
    def halt(self):
        return self

    def set(self):
        for t in self.lasten:
            t.halt.set()

    def join(self, frist=2.0):
        for t in self.lasten:
            t.join(frist)

    @property
    def bilder(self):
        return sum(t.bilder for t in self.lasten) / max(1, len(self.lasten))


def _prozess_plan(fid: int, b: int, h: int):
    from types import SimpleNamespace

    from src.core.vj import bildschirm_profil as BP
    from src.core.vj.kanaele import Plan, attr_layout, bereich_schluessel
    chans = [SimpleNamespace(**c) for c in BP.kanaele(1, 1)]
    lay, lo, _ = attr_layout(1, chans)
    plan = Plan(fid=fid, universum=32, zeilen=1, spalten=1, layout=lay, lo=lo,
                breite=b, hoehe=h, texte=("",) * BP.TEXT_PLAETZE)
    puffer = bytearray(512)
    idx = dict(lay)
    for a in ("intensity", "color_r", "color_g", "color_b"):
        puffer[lo + idx[bereich_schluessel(a, 0)]] = 255
    puffer[lo + idx["intensity"]] = 255
    puffer[lo + idx[bereich_schluessel("vj_inhalt", 0)]] = \
        katalog.dmx_bereich(katalog.nach_schluessel("tunnel").id)[0]
    return plan, bytes(puffer)


def messe_prozess(dauer: float, anzahlen=(1, 3), b: int = 640, h: int = 360) -> list[dict]:
    """VJ-12: 44-Hz-Takt mit n Bildschirmen als Threads bzw. Prozessen."""
    from src.core.vj.ausgabeprozess import BildschirmProzess
    from src.core.vj.takt import Takt
    zeilen = [{"last": "ohne Renderer", **messe_takt(dauer)}]
    for n in anzahlen:
        zeilen.append({"last": f"Thread-Weg: {n} x Tunnel {b}x{h}",
                       **messe_takt(dauer, _MehrLast(n, b, h))})
        takt = Takt(ist_eingefroren=lambda: False)
        prozesse = []
        try:
            for i in range(n):
                plan, frame = _prozess_plan(i + 1, b, h)
                p = BildschirmProzess(plan, quelle=lambda _pl, f=frame: (f, False, 1.0),
                                      takt=takt, offscreen=True)
                p.starten()
                prozesse.append(p)
            bereit = all(p.warten_bis_bereit(20) for p in prozesse)
            z0 = [p._lauf.zaehler if p._lauf else 0 for p in prozesse]
            erg = messe_takt(dauer)
            z1 = [p._lauf.zaehler if p._lauf else 0 for p in prozesse]
            erg["render_fps"] = round(sum(b1 - a1 for a1, b1 in zip(z0, z1))
                                      / max(1, n) / max(1e-6, dauer), 1)
            erg["bereit"] = bereit
            erg["neustarts"] = sum(p.neustarts for p in prozesse)
        finally:
            for p in prozesse:
                p.beenden()
        zeilen.append({"last": f"Prozess-Weg: {n} x Tunnel {b}x{h}", **erg})
    return zeilen


# ── Anzeige (Qt) ───────────────────────────────────────────────────────────

def erzeuge_fenster(b: int, h: int, vollbild_gewuenscht: bool):
    """Anzeigefenster; Vollbild NUR bei Freigabe (siehe Modulkopf)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QWidget

    class Fenster(QWidget):
        def __init__(self):
            super().__init__()
            self.bild = None
            self.zeichen_ms: list[float] = []
            self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

        def zeige(self, feld):
            self._feld = feld                              # Speicher am Leben halten
            hh, bb = feld.shape[:2]
            self.bild = QImage(feld.data, bb, hh, 3 * bb, QImage.Format.Format_RGB888)
            self.update()

        def paintEvent(self, _ev):
            t0 = time.perf_counter()
            p = QPainter(self)
            if self.bild is None:
                p.fillRect(self.rect(), Qt.GlobalColor.black)
            else:
                p.drawImage(self.rect(), self.bild)
            p.end()
            self.zeichen_ms.append((time.perf_counter() - t0) * 1000.0)

    f = Fenster()
    modus = anzeige_modus(vollbild_gewuenscht)
    titel = "LightOS VJ-Messung"
    if modus != "vollbild":
        titel += " — PROBELAUF (Fenster, kein Vollbild)"
    f.setWindowTitle(titel)
    f.resize(b, h)
    f.modus = modus
    return f


def messe_anzeige(dauer: float, b: int, h: int, vollbild_gewuenscht: bool) -> dict:
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    f = erzeuge_fenster(b, h, vollbild_gewuenscht)
    if f.modus == "vollbild":
        f.showFullScreen()
    else:
        f.show()
    gen = inhalte.erzeuger_fuer(katalog.nach_schluessel("tunnel").id)
    start = time.perf_counter()
    try:
        while time.perf_counter() - start < max(0.05, float(dauer)):
            t = time.perf_counter() - start
            f.zeige(gen.bild(b, h, inhalte.Kontext(beat=t * 2.0)))
            f.repaint()
            app.processEvents()
            time.sleep(1.0 / RENDER_FPS)
        erg = {"modus": f.modus, "vollbild": f.isFullScreen(),
               "fenster": f"{f.width()}x{f.height()}", **_kennzahlen(f.zeichen_ms)}
    finally:
        f.close()
        f.deleteLater()
        app.processEvents()
    return erg


# ── Ausgabe ────────────────────────────────────────────────────────────────

def als_tabelle(daten: dict) -> str:
    z = ["| Inhalt | Groesse | Median ms | p95 ms | max ms |", "|---|---|---|---|---|"]
    for r in daten.get("render", []):
        z.append(f"| {r['inhalt']} | {r['groesse']} | {r['median_ms']:.2f} | "
                 f"{r['p95_ms']:.2f} | {r['max_ms']:.2f} |")
    z += ["", "| 44-Hz-Takt | Verspaetung Median ms | p99 ms | max ms | Render-fps |",
          "|---|---|---|---|---|"]
    for r in daten.get("jitter", []) + daten.get("prozess", []):
        z.append(f"| {r['last']} | {r['median_ms']:.2f} | {r['p99_ms']:.2f} | "
                 f"{r['max_ms']:.2f} | {r.get('render_fps', '-')} |")
    if daten.get("anzeige"):
        a = daten["anzeige"]
        z += ["", f"drawImage ({a['modus']}, {a['fenster']}): Median {a['median_ms']:.2f} ms, "
                  f"p95 {a['p95_ms']:.2f} ms"]
    return "\n".join(z)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="VJ-1a: Render- und Taktmessung")
    ap.add_argument("--dauer", type=float, default=3.0, help="Sekunden je Taktmessung")
    ap.add_argument("--bilder", type=int, default=30, help="Bilder je Rendermessung")
    ap.add_argument("--nur", choices=("render", "jitter", "prozess", "alles"),
                    default="alles")
    ap.add_argument("--prozesse", default="1,3",
                    help="VJ-12: Bildschirm-Anzahlen fuer --nur prozess (hoechstens 3)")
    ap.add_argument("--anzeigen", action="store_true", help="Qt-Fenster messen")
    ap.add_argument("--vollbild", action="store_true",
                    help=f"Vollbild (nur mit {FREIGABE_VAR}=1)")
    ap.add_argument("--json", help="Ergebnis zusaetzlich als JSON hierhin")
    a = ap.parse_args(argv)
    if a.vollbild and not vollbild_erlaubt():
        print(f"Hinweis: kein Vollbild ohne {FREIGABE_VAR}=1 - Messung im Fenster.",
              file=sys.stderr)
    daten: dict = {"python": sys.version.split()[0], "plattform": sys.platform,
                   "numpy": inhalte.np.__version__}
    if a.nur in ("render", "alles"):
        daten["render"] = messe_render(max(1, a.bilder))
    if a.nur in ("jitter", "alles"):
        daten["jitter"] = messe_jitter(a.dauer)
    if a.nur == "prozess":
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        anz = [max(1, min(3, int(x))) for x in str(a.prozesse).split(",") if x.strip()]
        daten["prozess"] = messe_prozess(a.dauer, anz or [1])
    if a.anzeigen:
        daten["anzeige"] = messe_anzeige(a.dauer, 640, 360, a.vollbild)
    print(als_tabelle(daten))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(daten, fh, indent=2, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
