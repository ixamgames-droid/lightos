"""FM-81: Medien (Bild, animiertes GIF, Video) als Quelle des Matrix-Effekts.

Die Matrix-Art „Bild/Video" (``RgbAlgorithm.MEDIA``) legt ein Bild, ein
animiertes GIF oder ein Video auf das Raster der Gruppe. Dieses Modul haelt
alles, was mit der Datei zu tun hat — der Render-Takt fasst nie eine Datei an:

* **Ablage:** Medien liegen im Datenordner unter ``matrix_media/`` (wie die
  ``vc_assets``), NICHT in der Show-Datei. Die Show speichert nur den Pfad
  RELATIV zu diesem Ordner (``params["media_path"]``). ``import_file`` kopiert
  eine gewaehlte Datei dorthin und liefert den relativen Namen.
* **Dekodieren ausserhalb des Render-Takts:** ``bilder()`` ist nicht blockierend.
  Ist die Bildfolge fuer (Datei, Rastergroesse, Einpassung, Drehung) noch nicht
  da, startet sie EINEN Hintergrund-Thread, der die Datei mit ``QImageReader``
  liest, dreht, auf ``cols x rows`` abbildet und als fertige Pixel-Listen
  ablegt. Bis dahin liefert sie ``None`` (die Matrix bleibt dunkel). Danach ist
  ein Frame nur noch ein Listenzugriff.
* **Video (FM-81 Rest, 2026-12-02):** dekodiert ``_VideoLeser`` mit PyAV
  (FFmpeg) in einem eigenen Thread — gestreamt statt vorberechnet: der Leser
  haelt fertige Raster-Bilder (3 Byte je Zelle) in einem gedeckelten Puffer um
  den Abspielpunkt (``VIDEO_SPEICHER``); passt das ganze Video hinein, bleibt es
  nach dem ersten Durchlauf komplett im Speicher (wie ein GIF). Der Render-Takt
  ruft nur ``bild_bei`` — die Sperre dort wird nie blockierend genommen.
  Einpassen/Fuellen/Strecken rechnet wie ``QSize.scaled`` (Bild/GIF-Weg),
  Drehung wie dort im Uhrzeigersinn; die Drehung aus den Video-Metadaten
  (Handy hochkant) wird vorher angewandt wie ``setAutoTransform`` bei Bildern.
  Ohne PyAV (nicht installiert, im Windows-Setup ausgenommen) bleibt die Matrix
  dunkel und meldet das — Bild/GIF laufen unveraendert.
* **Abspielart (22.12.2026):** mit Schleife durchlaufend oder Ping-Pong; ohne
  Schleife einmal und stehen bleiben. Rueckwaerts macht wie bisher die Richtung
  des Effekts (negative Medienzeit).
* **Kamerafahrt (22.12.2026):** nur fuer Standbilder. Der Hintergrund-Thread
  schneidet ``FAHRT_BILDER`` Ausschnitte aus dem ORIGINAL (nicht aus dem schon
  verkleinerten Raster) und legt sie als Folge mit der Laenge 1 ab; die Dauer
  rechnet der Renderer ueber die Zeit, damit ein Regler dafuer nichts neu
  dekodiert.
* **Fehler:** fehlende/unlesbare Datei -> klare Meldung, kein Absturz.
"""
from __future__ import annotations

import atexit
import bisect
import math
import os
import shutil
import threading
import time
from dataclasses import dataclass, field

from src.core.video_format import ALS_GIF, format_meldung

from .medien_abspiel import bild_index
from .medien_ausschnitt import pixel_rechteck
from .medien_kamerafahrt import ausschnitt_bei

Color = tuple

FIT_OPTIONS = ("fit", "fill", "stretch")
ROTATION_OPTIONS = ("0", "90", "180", "270")
ABSPIEL_OPTIONS = ("durchlaufend", "pingpong")
#: Kamerafahrt: Name -> (Start, Ende) als Anteile (x, y, w, h) des Bildes
FAHRTEN = {
    "hinein": ((0.0, 0.0, 1.0, 1.0), (0.25, 0.25, 0.5, 0.5)),
    "heraus": ((0.25, 0.25, 0.5, 0.5), (0.0, 0.0, 1.0, 1.0)),
    "nach_rechts": ((0.0, 0.15, 0.7, 0.7), (0.3, 0.15, 0.7, 0.7)),
    "nach_links": ((0.3, 0.15, 0.7, 0.7), (0.0, 0.15, 0.7, 0.7)),
    "nach_unten": ((0.15, 0.0, 0.7, 0.7), (0.15, 0.3, 0.7, 0.7)),
    "nach_oben": ((0.15, 0.3, 0.7, 0.7), (0.15, 0.0, 0.7, 0.7)),
}
FAHRT_OPTIONS = ("aus", *FAHRTEN)
#: Stuetzbilder je Fahrt (10 s Dauer = 24 Bilder/s)
FAHRT_BILDER = 240
#: Vor der Fahrt wird das Standbild verkleinert: laengste Kante = so viele Pixel
#: je Rasterzelle, in diesen Grenzen. Volle Aufloesung braechte auf LED nichts
#: und kostete bei 24 Megapixeln fast 9 s bis zum ersten Bild (gemessen).
FAHRT_PX_JE_ZELLE = 16
FAHRT_KANTE = (640, 4000)
BILD_ENDUNGEN = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
VIDEO_ENDUNGEN = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".mpg", ".mpeg",
                  ".ts", ".mts", ".m2ts", ".wmv", ".flv", ".3gp", ".ogv"}
# Obergrenze der vorberechneten Bilder je Medium (Speicher-Deckel).
MAX_BILDER = 3000
# Standard-Bildzeit, wenn ein GIF keine (oder 0) Verzoegerung angibt.
STANDARD_BILDZEIT = 0.1
# Hoechstzahl gehaltener Bildfolgen. Jede Aenderung an Drehung/Einpassung/
# Rastergroesse/Datei ergibt einen neuen Schluessel; ohne Deckel blieben alle
# alten Folgen (bis MAX_BILDER x Raster Pixel je Folge) im Speicher liegen.
MAX_CACHE = 8

# ── Video (PyAV) ─────────────────────────────────────────────────────────────
#: Speicher-Deckel je Video: fertige Raster-Pixel, 3 Byte je Zelle. 32 MiB
#: fassen auf einem 20 x 40-Panel (2,4 KB je Bild) rund 14 000 Bilder =
#: 7,7 min bei 30 B/s — typische Schleifen-Clips liegen damit nach dem ersten
#: Durchlauf ganz im Speicher (Rueckwaerts, Tempo, Schleife ohne Nachladen).
#: Laengere Videos oder groessere Raster werden gestreamt: gehalten werden der
#: Anfang (Schleife ohne Ruckler) und ein Fenster um den Abspielpunkt.
VIDEO_SPEICHER = 32 * 1024 * 1024
#: Hoechstens so viele Video-Leser (je ein Thread + Puffer) gleichzeitig: der
#: am laengsten nicht benutzte wird angehalten. Video-Speicher insgesamt also
#: <= 4 x 32 MiB, auch wenn Drehung/Einpassung/Raster oft wechseln.
MAX_VIDEO_LESER = 4
#: So viele Sekunden dekodiert der Leser dem Abspielpunkt voraus.
VORLAUF_S = 2.0
#: Hinter dem Abspielpunkt bleiben so viele Sekunden geschuetzt (Ruckeln der
#: Phase, kurzes Zurueckspringen).
NACHLAUF_S = 0.5
#: Die ersten Sekunden bleiben im Puffer, damit die Schleife nahtlos springt.
KOPF_S = 2.0
#: Liegt der Wunsch so weit vor dem Dekodierstand, wird gesprungen statt
#: durchdekodiert.
SPRUNG_S = 1.0
#: Mehr Bilder je Sekunde braucht niemand: die Ausgabe laeuft mit 44 Hz.
#: Dichtere Bilder (60/120 B/s) werden beim Dekodieren uebersprungen.
MAX_BILDRATE = 50.0
#: Ohne Abruf aus dem Render-Takt so lange -> Datei zu, Thread endet (Show
#: gewechselt, Effekt gestoppt). Der naechste Abruf startet ihn neu.
LEERLAUF_S = 10.0
#: Groesste Quelle (8K). Darueber ist schon das Dekodieren eines Bildes zu
#: teuer fuer Echtzeit; Meldung statt stiller Diashow.
MAX_QUELL_PIXEL = 7680 * 4320
VIDEO_OHNE_AV = ("Video braucht das Zusatzpaket PyAV (FFmpeg) — hier nicht "
                 "installiert. " + ALS_GIF)

_override_dir: str | None = None


def set_media_dir_for_test(path: str | None) -> None:
    """Test-Hook: Medien-Ordner umbiegen."""
    global _override_dir
    _override_dir = path
    leeren()


def media_dir() -> str:
    if _override_dir:
        os.makedirs(_override_dir, exist_ok=True)
        return _override_dir
    eigen = os.environ.get("LIGHTOS_MATRIX_MEDIA_DIR")
    if eigen:
        os.makedirs(eigen, exist_ok=True)
        return eigen
    from src.core.paths import app_data_dir
    d = os.path.join(app_data_dir(), "matrix_media")
    os.makedirs(d, exist_ok=True)
    return d


def pruefen(pfad: str) -> str:
    """FM-85 (3): Kann ``pfad`` als Medium dienen? Leerer Text = ja, sonst die
    Meldung. Liest nur das erste Bild (billig) — vor ``import_file`` aufrufen,
    damit Unbrauchbares gar nicht erst in den Medien-Ordner kopiert wird."""
    name = os.path.basename(pfad)
    if not os.path.isfile(pfad):
        return f"Datei nicht gefunden: {name}"
    endung = os.path.splitext(pfad)[1].lower()
    if endung in VIDEO_ENDUNGEN:
        return _video_pruefen(pfad)
    from PySide6.QtGui import QImageReader
    reader = QImageReader(pfad)
    img = reader.read()
    if img.isNull():
        return f"Medium nicht lesbar: {name} ({reader.errorString()})"
    return ""


def import_file(src: str) -> str:
    """Kopiert ``src`` in den Medien-Ordner (falls nicht schon dort) und liefert
    den RELATIVEN Namen, der in der Show gespeichert wird."""
    base = os.path.realpath(media_dir())
    src_real = os.path.realpath(src)
    if os.path.commonpath([base, src_real]) == base:
        return os.path.relpath(src_real, base).replace(os.sep, "/")
    name = os.path.basename(src_real)
    stamm, endung = os.path.splitext(name)
    ziel = os.path.join(base, name)
    n = 1
    while os.path.exists(ziel):
        try:
            if os.path.getsize(ziel) == os.path.getsize(src_real) and \
                    open(ziel, "rb").read() == open(src_real, "rb").read():
                break
        except OSError:
            pass
        ziel = os.path.join(base, f"{stamm}_{n}{endung}")
        n += 1
    if not os.path.exists(ziel):
        shutil.copyfile(src_real, ziel)
    return os.path.basename(ziel)


def resolve(rel: str) -> str | None:
    """Absoluter Pfad zu einem gespeicherten Medium oder ``None``.

    Relative Namen werden im Medien-Ordner aufgeloest und duerfen ihn nicht
    verlassen (kein ``../``). Absolute Pfade werden toleriert (Handeintrag)."""
    if not rel:
        return None
    if os.path.isabs(rel):
        pfad = rel
    else:
        base = os.path.realpath(media_dir())
        pfad = os.path.realpath(os.path.join(base, rel))
        if os.path.commonpath([base, pfad]) != base:
            return None
    return pfad if os.path.isfile(pfad) else None


@dataclass
class Bildfolge:
    """Vorberechnete Bildfolge in Rastergroesse."""
    bilder: list = field(default_factory=list)      # je Bild: list[Color] (row-major)
    zeiten: list = field(default_factory=list)      # Dauer je Bild in s
    gesamt: float = 0.0
    fahrt: bool = False     # Kamerafahrt: Zeiten sind Anteile der Dauer (Summe 1)

    def index_bei(self, t: float, schleife: bool, art: str = "durchlaufend") -> int:
        n = len(self.bilder)
        if n <= 1 or self.gesamt <= 0:
            return 0
        if schleife and art == "pingpong":
            return bild_index(self.zeiten, t, "pingpong")
        if schleife:
            t = t % self.gesamt
        elif t <= 0:
            return 0
        elif t >= self.gesamt:
            return n - 1
        acc = 0.0
        for i, d in enumerate(self.zeiten):
            acc += d
            if t < acc:
                return i
        return n - 1


@dataclass
class Ergebnis:
    folge: Bildfolge | None = None
    meldung: str = ""          # leer = alles gut
    laedt: bool = False
    video: "_VideoLeser | None" = None   # Video: Pixel kommen gestreamt

    def bild_bei(self, t: float, schleife: bool, art: str = "durchlaufend"):
        """Pixel (row-major ``list[Color]``) zur Medienzeit ``t`` oder ``None``.
        ``art`` (``ABSPIEL_OPTIONS``) gilt nur mit Schleife.
        Blockiert nie — Render-Takt-tauglich."""
        if self.video is not None:
            if schleife:
                t = _video_zeit(t, self.video.gesamt or self.video.meta_dauer, art)
            return self.video.bild_bei(t, schleife)
        f = self.folge
        if f is None or not f.bilder:
            return None
        return f.bilder[f.index_bei(t, schleife, art)]


def _video_zeit(t: float, laenge: float | None, art: str) -> float:
    """Medienzeit eines Videos je Abspielart. Solange die Laenge unbekannt ist
    (Datei ohne Angabe, erster Durchlauf), laeuft es durch."""
    if not laenge or not math.isfinite(t) or art != "pingpong":
        return t
    ende = laenge * (1.0 - 1e-9)
    q = t % (2.0 * laenge)
    return q if q < laenge else min(ende, max(0.0, 2.0 * laenge - q))


_lock = threading.Lock()
_cache: dict = {}               # key -> Ergebnis (Bild/GIF) | _VideoLeser
_threads: dict = {}             # key -> Thread


def leeren() -> None:
    with _lock:
        alte = list(_cache.values())
        _cache.clear()
    for v in alte:
        if isinstance(v, _VideoLeser):
            v.stoppen()


def videos_stoppen() -> None:
    """Alle Video-Leser anhalten und ihren Puffer freigeben (Show-Wechsel,
    Programmende). Bilder/GIFs bleiben im Cache; ein Video, das danach wieder
    abgerufen wird, bekommt einen frischen Leser."""
    with _lock:
        weg = [k for k, v in _cache.items() if isinstance(v, _VideoLeser)]
        leser = [_cache.pop(k) for k in weg]
    for v in leser:
        v.stoppen()


def _beim_beenden() -> None:
    with _lock:
        leser = [v for v in _cache.values() if isinstance(v, _VideoLeser)]
    for v in leser:
        v.stoppen(warten=0.5)


atexit.register(_beim_beenden)


def _deckeln_gesperrt() -> None:
    """Cache-Deckel durchsetzen (``_lock`` gehalten). Aelteste zuerst — das
    dict haelt die Einfuegereihenfolge, ``bilder`` schiebt Benutztes ans Ende."""
    while len(_cache) > MAX_CACHE:
        alt = _cache.pop(next(iter(_cache)))
        if isinstance(alt, _VideoLeser):
            alt.stoppen()
    videos = [k for k, v in _cache.items() if isinstance(v, _VideoLeser)]
    for k in videos[:max(0, len(videos) - MAX_VIDEO_LESER)]:
        _cache.pop(k).stoppen()


def _abbilden(img, cols: int, rows: int, fit: str, rotation: int) -> list:
    """Ein QImage drehen und auf cols x rows abbilden -> row-major Pixel."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter, QTransform
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    if rotation % 360:
        img = img.transformed(QTransform().rotate(rotation % 360),
                              Qt.TransformationMode.SmoothTransformation)
    ziel = QImage(cols, rows, QImage.Format.Format_ARGB32)
    ziel.fill(0xFF000000)
    w, h = img.width(), img.height()
    if w <= 0 or h <= 0:
        return [(0, 0, 0)] * (cols * rows)
    if fit == "stretch":
        mode = Qt.AspectRatioMode.IgnoreAspectRatio
    elif fit == "fill":
        mode = Qt.AspectRatioMode.KeepAspectRatioByExpanding
    else:
        mode = Qt.AspectRatioMode.KeepAspectRatio
    skaliert = img.scaled(cols, rows, mode, Qt.TransformationMode.SmoothTransformation)
    x = (cols - skaliert.width()) // 2
    y = (rows - skaliert.height()) // 2
    p = QPainter(ziel)
    try:
        p.drawImage(x, y, skaliert)
    finally:
        p.end()
    out = []
    for r in range(rows):
        for c in range(cols):
            px = ziel.pixel(c, r)
            a = (px >> 24) & 0xFF
            rr, gg, bb = (px >> 16) & 0xFF, (px >> 8) & 0xFF, px & 0xFF
            if a < 255:   # Transparenz gegen Schwarz
                rr, gg, bb = rr * a // 255, gg * a // 255, bb * a // 255
            out.append((rr, gg, bb))
    return out


def _fahrt_folge(img, cols: int, rows: int, fit: str, rotation: int,
                 fahrt: str) -> Bildfolge:
    """Kamerafahrt ueber ein Standbild: erst drehen (die Richtung gilt fuer das
    gezeigte Bild), dann je Stuetzbild ausschneiden und abbilden."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QTransform
    kante = min(FAHRT_KANTE[1], max(FAHRT_KANTE[0], FAHRT_PX_JE_ZELLE * max(cols, rows)))
    if max(img.width(), img.height()) > kante:
        img = img.scaled(kante, kante, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    if rotation:
        img = img.transformed(QTransform().rotate(rotation),
                              Qt.TransformationMode.SmoothTransformation)
    start, ende = FAHRTEN[fahrt]
    folge = Bildfolge(fahrt=True, gesamt=1.0)
    for i in range(FAHRT_BILDER):
        teil = ausschnitt_bei(start, ende, i, FAHRT_BILDER - 1, kurve="weich")
        folge.bilder.append(_abbilden(img.copy(*pixel_rechteck(img.width(), img.height(), *teil)),
                                      cols, rows, fit, 0))
        folge.zeiten.append(1.0 / FAHRT_BILDER)
    return folge


def dekodieren(pfad: str, cols: int, rows: int, fit: str, rotation: int,
               fahrt: str = "aus") -> Ergebnis:
    """Liest ein Bild/GIF vollstaendig (blockierend) — nur im Hintergrund-Thread
    oder beim Zuweisen aufrufen, nie im Render-Takt. Videos laufen nicht hier
    durch, sondern gestreamt ueber ``bilder`` (``_VideoLeser``)."""
    endung = os.path.splitext(pfad)[1].lower()
    if endung in VIDEO_ENDUNGEN:
        return Ergebnis(meldung="Video wird gestreamt — über bilder() abrufen.")
    from PySide6.QtGui import QImageReader
    reader = QImageReader(pfad)
    reader.setAutoTransform(True)
    folge = Bildfolge()
    while len(folge.bilder) < MAX_BILDER:
        img = reader.read()
        if img.isNull():
            break
        dauer = reader.nextImageDelay() / 1000.0
        if (fahrt in FAHRTEN and not folge.bilder
                and not (reader.supportsAnimation() and reader.canRead())):
            return Ergebnis(folge=_fahrt_folge(img, cols, rows, fit, rotation, fahrt))
        folge.bilder.append(_abbilden(img, cols, rows, fit, rotation))
        folge.zeiten.append(dauer if dauer > 0 else STANDARD_BILDZEIT)
        if not reader.supportsAnimation() or not reader.canRead():
            break
    if not folge.bilder:
        return Ergebnis(meldung=f"Medium nicht lesbar: {os.path.basename(pfad)} "
                                f"({reader.errorString()})")
    folge.gesamt = sum(folge.zeiten)
    return Ergebnis(folge=folge)


def _key(rel: str, cols: int, rows: int, fit: str, rotation: int, fahrt: str = "aus"):
    pfad = resolve(rel)
    try:
        mtime = os.path.getmtime(pfad) if pfad else None
    except OSError:
        mtime = None
    if fahrt not in FAHRTEN or os.path.splitext(pfad or "")[1].lower() in VIDEO_ENDUNGEN:
        fahrt = "aus"
    return (pfad, mtime, int(cols), int(rows), fit, int(rotation), fahrt), pfad


def _normieren(fit, rotation):
    fit = fit if fit in FIT_OPTIONS else "fit"
    try:
        rotation = int(rotation) % 360
    except (TypeError, ValueError):
        rotation = 0
    if rotation not in (0, 90, 180, 270):
        rotation = 0
    return fit, rotation


def aus_params(params: dict, cols: int, rows: int, warten: float | None = None) -> Ergebnis:
    """``bilder`` bzw. (mit ``warten``) ``vorbereiten`` mit den Parametern eines
    Matrix-Effekts — Renderer und Editor fragen so immer dieselbe Folge ab."""
    a = (str(params.get("media_path", "") or ""), cols, rows,
         str(params.get("media_fit", "fit")), params.get("media_rotation", "0"))
    fahrt = str(params.get("media_fahrt", "aus"))
    if warten is None:
        return bilder(*a, fahrt=fahrt)
    return vorbereiten(*a, warten=warten, fahrt=fahrt)


def bilder(rel: str, cols: int, rows: int, fit: str = "fit", rotation=0,
           fahrt: str = "aus") -> Ergebnis:
    """NICHT blockierend: fertige Bildfolge, Fehlermeldung oder „laedt".
    Startet beim ersten Aufruf das Dekodieren im Hintergrund. Bei Videos
    traegt das Ergebnis den Leser (``Ergebnis.video``), die Pixel holt der
    Render-Takt mit ``Ergebnis.bild_bei``."""
    if not rel:
        return Ergebnis(meldung="Kein Medium gewählt.")
    fit, rotation = _normieren(fit, rotation)
    key, pfad = _key(rel, cols, rows, fit, rotation, fahrt)
    if pfad is None:
        return Ergebnis(meldung=f"Medium fehlt: {rel} (erwartet im Medien-Ordner "
                                f"neben den Show-Daten)")
    with _lock:
        fertig = _cache.get(key)
        if fertig is not None:
            # Zuletzt benutzt -> ans Ende, damit der Deckel die alten trifft.
            _cache[key] = _cache.pop(key)
        elif os.path.splitext(pfad)[1].lower() in VIDEO_ENDUNGEN:
            fertig = _VideoLeser(pfad, cols, rows, fit, rotation)
            _cache[key] = fertig
            _deckeln_gesperrt()
        if fertig is not None:
            return fertig.ergebnis() if isinstance(fertig, _VideoLeser) else fertig
        t = _threads.get(key)
        if t is None or not t.is_alive():
            t = threading.Thread(target=_arbeiter, args=(key, pfad, cols, rows, fit, rotation, key[-1]),
                                 name="matrix-medien", daemon=True)
            _threads[key] = t
            t.start()
    return Ergebnis(laedt=True, meldung="Medium wird geladen …")


def _arbeiter(key, pfad, cols, rows, fit, rotation, fahrt="aus"):
    try:
        erg = dekodieren(pfad, cols, rows, fit, rotation, fahrt)
    except Exception as exc:  # pragma: no cover - Schutz gegen Dekoder-Fehler
        erg = Ergebnis(meldung=f"Medium nicht lesbar: {exc}")
    with _lock:
        _cache[key] = erg
        _threads.pop(key, None)
        _deckeln_gesperrt()


def vorbereiten(rel: str, cols: int, rows: int, fit: str = "fit", rotation=0,
                warten: float = 0.0, fahrt: str = "aus") -> Ergebnis:
    """Beim Zuweisen aufrufen: stoesst das Dekodieren an; mit ``warten`` > 0
    wird bis zu so viele Sekunden auf das Ergebnis (bei Video: das erste
    Bild) gewartet."""
    erg = bilder(rel, cols, rows, fit, rotation, fahrt)
    if warten > 0 and erg.laedt:
        if erg.video is not None:
            erg.video.warte_auf_erstes(warten)
        else:
            fit, rotation = _normieren(fit, rotation)
            key, _ = _key(rel, cols, rows, fit, rotation, fahrt)
            with _lock:
                t = _threads.get(key)
            if t is not None:
                t.join(warten)
        erg = bilder(rel, cols, rows, fit, rotation, fahrt)
    return erg


# ── Video (FM-81 Rest): PyAV, gestreamt ──────────────────────────────────────

def _av_laden():
    """PyAV oder ``None`` (nicht installiert, im Setup ausgenommen, DLL fehlt)."""
    try:
        import av
    except (ImportError, OSError):
        return None
    return av


def _fehlertext(exc) -> str:
    """Kurzer Grund ohne Pfad (FFmpeg-Fehler tragen den vollen Dateipfad)."""
    text = getattr(exc, "strerror", None) or str(exc) or type(exc).__name__
    return str(text).strip()[:120]


def _video_pruefen(pfad: str) -> str:
    """FM-85 (3) fuer Videos: Bildspur da, Groesse im Rahmen, erstes Bild
    dekodierbar? Leerer Text = ja."""
    name = os.path.basename(pfad)
    av = _av_laden()
    if av is None:
        return VIDEO_OHNE_AV
    try:
        with av.open(pfad) as c:
            if not c.streams.video:
                return f"Video nicht lesbar: {name} (keine Bildspur)"
            vs = c.streams.video[0]
            unbekannt = format_meldung(name, vs)
            if unbekannt:
                return unbekannt
            w, h = vs.codec_context.width, vs.codec_context.height
            if w * h > MAX_QUELL_PIXEL:
                return f"Video zu groß: {name} ({w} x {h}) — höchstens 8K (7680 x 4320)."
            for _bild in c.decode(vs):
                return ""
            return f"Video enthält keine Bilder: {name}"
    except Exception as exc:
        return f"Video nicht lesbar: {name} ({_fehlertext(exc)})"


def _qt_groesse(w: int, h: int, dw: int, dh: int, fit: str) -> tuple[int, int]:
    """Zielgroesse wie ``QSize.scaled`` im Bild/GIF-Weg (``_abbilden``):
    einpassen = KeepAspectRatio, fuellen = KeepAspectRatioByExpanding,
    strecken = IgnoreAspectRatio — gleiche Ganzzahl-Rechnung wie Qt."""
    if fit == "stretch" or w <= 0 or h <= 0:
        return dw, dh
    rw = dh * w // h
    nach_hoehe = rw <= dw if fit == "fit" else rw >= dw
    # Eine auf 0 gerundete Seite macht Qt beim Skalieren zu 1 Pixel (sehr
    # schmales Motiv auf sehr flachem Raster) — hier genauso.
    if nach_hoehe:
        return max(1, rw), dh
    return dw, max(1, dw * h // w)


_NP_DREHUNG = {90: -1, 180: 2, 270: 1}     # np.rot90-k fuer „im Uhrzeigersinn"


def _video_bild(frame, cols: int, rows: int, fit: str, rotation: int,
                np, formatierer) -> bytes:
    """Ein dekodiertes Videobild -> ``cols x rows`` RGB-Bytes (row-major).

    Wie ``_abbilden``: erst drehen, dann einpassen/fuellen/strecken, mittig auf
    Schwarz. Gerechnet wird aber andersherum, damit nie ein grosses Bild durch
    Python muss: libswscale skaliert das UNGEDREHTE Bild gleich auf die
    Endgroesse (bei 90/270 mit vertauschten Seiten), numpy dreht und setzt die
    paar Pixel auf die Leinwand."""
    w, h = frame.width, frame.height
    quer = rotation in (90, 270)
    sw, sh = _qt_groesse(h if quer else w, w if quer else h, cols, rows, fit)
    leinwand = np.zeros((rows, cols, 3), np.uint8)
    a = formatierer.reformat(frame, width=sh if quer else sw, height=sw if quer else sh,
                             format="rgb24", interpolation="AREA").to_ndarray()
    if rotation:
        a = np.rot90(a, k=_NP_DREHUNG[rotation])
    x, y = (cols - sw) // 2, (rows - sh) // 2
    sx, sy, dx, dy = max(0, -x), max(0, -y), max(0, x), max(0, y)
    bw, bh = min(sw - sx, cols - dx), min(sh - sy, rows - dy)
    if bw > 0 and bh > 0:
        leinwand[dy:dy + bh, dx:dx + bw] = a[sy:sy + bh, sx:sx + bw]
    return leinwand.tobytes()


class _VideoLeser:
    """Streamt EIN Video (Datei, Rastergroesse, Einpassung, Drehung) in fertige
    Raster-Bilder.

    * Eigener Thread (``matrix-video``) oeffnet die Datei, dekodiert dem
      Abspielpunkt ``VORLAUF_S`` voraus, springt bei grossen Spruengen
      (Keyframe davor, dann vorwaerts) und haelt Bilder als ``bytes`` (3 Byte je
      Zelle) mit Start-/Endzeit — variable Bildrate: ein Bild gilt bis zum
      Start des naechsten.
    * Puffer gedeckelt (``VIDEO_SPEICHER``): verworfen wird zuerst, was am
      spaetesten wieder gebraucht wird; Anfang (``KOPF_S``) und das Fenster um
      den Abspielpunkt bleiben. Liegt das Video lueckenlos im Puffer, ist es
      ``komplett`` — der Thread endet, alles Weitere ist Listenzugriff.
    * Render-Takt: nur ``bild_bei`` — nimmt die Sperre NIE blockierend; ist
      sie belegt oder das Bild noch nicht da, kommt das zuletzt gezeigte.
    """

    def __init__(self, pfad: str, cols: int, rows: int, fit: str, rotation: int):
        self.pfad = pfad
        self.name = os.path.basename(pfad)
        self.cols, self.rows = int(cols), int(rows)
        self.fit, self.rotation = fit, int(rotation)
        self._lock = threading.Lock()          # Puffer (_starts/_bilder/_belegt)
        self._start_lock = threading.Lock()
        self._wecker = threading.Event()
        self._erstes = threading.Event()       # erstes Bild da ODER Fehler
        self._starts: list = []                # sortierte Startzeiten
        self._bilder: dict = {}                # start -> (ende, bytes)
        self._belegt = 0
        self.verworfen = 0
        self.gesamt: float | None = None       # Laenge in s, sobald bekannt
        self.meta_dauer: float | None = None   # Laenge laut Datei (nur Anzeige)
        self.meldung = ""
        self.komplett = False
        self.quelle = (0, 0)
        self.bildrate = 0.0
        self.dekodiert = 0                     # Messung: abgelegte Bilder
        self.dekodier_s = 0.0                  # Messung: Zeit dafuer im Thread
        self.spruenge = 0
        self._wunsch = 0.0
        self._rueckwaerts = False
        self._schleife = True
        self._abruf = time.monotonic()
        self._stopp = False
        self._defekt = False
        self._thread: threading.Thread | None = None
        self._zuletzt = None                   # (start, pixel, bytes)
        self.starten()

    # ── Render-Takt / Editor ────────────────────────────────────────────────
    def ergebnis(self) -> Ergebnis:
        if self.meldung:
            return Ergebnis(meldung=self.meldung)
        if not self._erstes.is_set():
            return Ergebnis(laedt=True, meldung="Video wird geladen …", video=self)
        return Ergebnis(video=self)

    def warte_auf_erstes(self, sekunden: float) -> bool:
        return self._erstes.wait(sekunden)

    def beschreibung(self) -> str:
        w, h = self.quelle
        teile = [f"Video {w} x {h}"]
        dauer = self.gesamt or self.meta_dauer
        if dauer:
            teile.append(f"{dauer:.1f} s".replace(".", ","))
        if self.bildrate:
            teile.append(f"{self.bildrate:.0f} B/s")
        teile.append("ganz im Speicher" if self.komplett else "gestreamt")
        return ", ".join(teile)

    def bild_bei(self, t: float, schleife: bool):
        """Pixel zur Medienzeit ``t`` (s) oder ``None`` — blockiert nie."""
        self._abruf = time.monotonic()
        self._schleife = bool(schleife)
        if not math.isfinite(t):
            t = 0.0
        g = self.gesamt
        if g:
            t = t % g if schleife else min(max(t, 0.0), g * (1.0 - 1e-9))
        elif t < 0:
            t = 0.0
        alt = self._wunsch
        if t < alt - 1e-6 and not (g and alt - t > g / 2):   # Schleifensprung ist vorwaerts
            self._rueckwaerts = True
        elif t > alt + 1e-6:
            self._rueckwaerts = False
        self._wunsch = t
        if not self.komplett:
            self._wecker.set()
            th = self._thread
            if th is None or not th.is_alive():
                self.starten()
        if not self._lock.acquire(blocking=False):
            z = self._zuletzt
            return z[1] if z else None
        try:
            treffer = self._suche(t)
        finally:
            self._lock.release()
        z = self._zuletzt
        if treffer is None:
            return z[1] if z else None
        start, daten = treffer
        if z is not None and z[2] is daten:
            return z[1]
        pixel = list(zip(daten[0::3], daten[1::3], daten[2::3]))
        self._zuletzt = (start, pixel, daten)
        return pixel

    # ── Lebenszyklus ────────────────────────────────────────────────────────
    def starten(self) -> None:
        if self._stopp or self._defekt or self.meldung or self.komplett:
            return
        if not self._start_lock.acquire(blocking=False):
            return
        try:
            th = self._thread
            if th is not None and th.is_alive():
                return
            self._abruf = time.monotonic()
            th = threading.Thread(target=self._lauf_sicher, name="matrix-video",
                                  daemon=True)
            self._thread = th
            th.start()
        finally:
            self._start_lock.release()

    def stoppen(self, warten: float = 0.0) -> None:
        """Thread beenden, Puffer freigeben. Ein laufender Abruf bekommt danach
        nur noch das zuletzt gezeigte Bild."""
        self._stopp = True
        self._wecker.set()
        th = self._thread
        if warten > 0 and th is not None and th.is_alive() \
                and th is not threading.current_thread():
            th.join(warten)
        with self._lock:
            self._bilder = {}
            self._starts = []
            self._belegt = 0

    def laeuft(self) -> bool:
        th = self._thread
        return th is not None and th.is_alive()

    # ── Puffer (Aufrufer haelt self._lock) ──────────────────────────────────
    def _suche(self, t: float):
        i = bisect.bisect_right(self._starts, t) - 1
        # Nach einem Sprung koennen sich zwei Bilder ueberlappen (die Strecke
        # beginnt am Keyframe, das beim ersten Durchlauf ausgeduennt war) —
        # dann deckt evtl. erst das davor ``t`` ab.
        for j in (i, i - 1):
            if j < 0:
                return None
            s = self._starts[j]
            ende, daten = self._bilder[s]
            if t < ende:
                return s, daten
        return None

    def _abdeckung(self, t: float):
        """Ende des lueckenlosen Puffers ab ``t`` (hoechstens bis t+VORLAUF_S
        gesucht) oder ``None``, wenn ``t`` nicht im Puffer liegt."""
        i = bisect.bisect_right(self._starts, t) - 1
        if i < 0:
            return None
        ende = self._bilder[self._starts[i]][0]
        if t >= ende:
            return None
        grenze, n = t + VORLAUF_S, len(self._starts)
        while ende < grenze and i + 1 < n and self._starts[i + 1] <= ende + 1e-6:
            i += 1
            ende = max(ende, self._bilder[self._starts[i]][0])
        return ende

    def _lueckenlos(self) -> bool:
        if not self._starts or self._starts[0] > 1e-6 or not self.gesamt:
            return False
        ende = 0.0
        for s in self._starts:
            if s > ende + 1e-6:
                return False
            ende = max(ende, self._bilder[s][0])
        return ende >= self.gesamt - 1e-6

    def _ablegen(self, start: float, ende: float, daten: bytes) -> None:
        if self._stopp:
            return
        with self._lock:
            if start not in self._bilder:
                bisect.insort(self._starts, start)
                self._belegt += len(daten)
            self._bilder[start] = (ende, daten)
        self.dekodiert += 1
        if not self._erstes.is_set():
            self._erstes.set()
        if self._belegt > VIDEO_SPEICHER:
            self._ausduennen()

    def _ausduennen(self) -> None:
        """Auf 85 % des Deckels zurueck: zuerst, was am spaetesten wieder
        gebraucht wird (bei Schleife: gerade Gespieltes; ohne: alles hinter dem
        Abspielpunkt). Geschuetzt: Fenster um den Abspielpunkt und der Anfang
        (letzterer hoechstens mit einem Viertel des Deckels)."""
        t, g, schleife = self._wunsch, self.gesamt, self._schleife
        vor, nach = (NACHLAUF_S, VORLAUF_S + SPRUNG_S) if self._rueckwaerts \
            else (VORLAUF_S + SPRUNG_S, NACHLAUF_S)
        with self._lock:
            eintraege = [(s, len(self._bilder[s][1])) for s in self._starts]
            belegt = self._belegt
        kopf = 0
        kandidaten = []
        for s, n in eintraege:
            if t - nach <= s <= t + vor:
                continue
            if s < KOPF_S and kopf + n <= VIDEO_SPEICHER // 4:
                kopf += n
                continue
            if g and schleife:
                abstand = (s - t) % g
            else:
                abstand = s - t if s >= t else float("inf")
            kandidaten.append((abstand, s, n))
        kandidaten.sort(reverse=True)
        ziel = int(VIDEO_SPEICHER * 0.85)
        opfer = []
        for _abstand, s, n in kandidaten:
            if belegt <= ziel:
                break
            opfer.append(s)
            belegt -= n
        if not opfer:
            return
        with self._lock:
            for s in opfer:
                e = self._bilder.pop(s, None)
                if e is not None:
                    self._belegt -= len(e[1])
            self._starts = [s for s in self._starts if s in self._bilder]
        self.verworfen += len(opfer)

    def _leerlauf(self) -> None:
        """Niemand ruft mehr ab: nur den Anfang behalten (Neustart ohne
        schwarzes Bild), ausser das Video liegt ohnehin ganz im Speicher."""
        if self.komplett:
            return
        with self._lock:
            behalten = {s: e for s, e in self._bilder.items() if s < KOPF_S}
            weg = len(self._bilder) - len(behalten)
            self._bilder = behalten
            self._starts = sorted(behalten)
            self._belegt = sum(len(e[1]) for e in behalten.values())
        self.verworfen += weg

    def _fehler(self, text: str) -> None:
        if self._bilder:
            self._defekt = True            # Gezeigtes bleibt, kein Neustart
        else:
            self.meldung = text
        self._erstes.set()

    # ── Dekodier-Thread ─────────────────────────────────────────────────────
    def _lauf_sicher(self) -> None:
        try:
            self._lauf()
        except Exception as exc:  # Schutz: ein Dekoderfehler reisst nie die App
            self._fehler(f"Video nicht lesbar: {self.name} ({_fehlertext(exc)})")

    def _lauf(self) -> None:
        av = _av_laden()
        if av is None:
            self._fehler(VIDEO_OHNE_AV)
            return
        import numpy as np
        try:
            container = av.open(self.pfad)
        except Exception as exc:
            self._fehler(f"Video nicht lesbar: {self.name} ({_fehlertext(exc)})")
            return
        try:
            self._abspielen(av, np, container)
        finally:
            try:
                container.close()
            except Exception:
                pass

    @staticmethod
    def _bilder_aus(av, container, vs):
        """Bilder der Bildspur; einzelne kaputte Pakete werden uebersprungen."""
        fehlerart = getattr(av, "FFmpegError", Exception)
        in_folge = 0
        for paket in container.demux(vs):
            try:
                bilder = paket.decode()
            except fehlerart:
                in_folge += 1
                if in_folge > 50:
                    return
                continue
            in_folge = 0
            yield from bilder

    def _abspielen(self, av, np, container) -> None:
        if not container.streams.video:
            self._fehler(f"Video nicht lesbar: {self.name} (keine Bildspur)")
            return
        vs = container.streams.video[0]
        unbekannt = format_meldung(self.name, vs)
        if unbekannt:
            self._fehler(unbekannt)
            return
        cc = vs.codec_context
        w, h = int(cc.width or 0), int(cc.height or 0)
        if w * h > MAX_QUELL_PIXEL:
            self._fehler(f"Video zu groß: {self.name} ({w} x {h}) — höchstens 8K "
                         f"(7680 x 4320).")
            return
        self.quelle = (w, h)
        try:
            vs.thread_type = "AUTO"
            cc.thread_count = 2       # 2 Kerne reichen bis 4K; Rest bleibt der App
        except Exception:
            pass
        tb = vs.time_base
        rate = vs.average_rate or vs.guessed_rate
        self.bildrate = float(rate) if rate else 0.0
        bildzeit = 1.0 / self.bildrate if self.bildrate > 0 else STANDARD_BILDZEIT
        try:
            if vs.duration and tb:
                self.meta_dauer = float(vs.duration * tb)
            elif container.duration:
                self.meta_dauer = container.duration / 1_000_000
        except Exception:
            pass
        null = float(vs.start_time * tb) if (vs.start_time is not None and tb) else None
        from av.video.reformatter import VideoReformatter
        formatierer = VideoReformatter()
        auto_dreh = None
        quelle = None              # Bild-Iterator der laufenden Strecke
        frisch = True              # Datei steht noch am Anfang
        lauf_von = anker = 0.0     # Sprungziel / Abspielpunkt beim Sprung
        erster = None              # Start des ersten Bildes der Strecke
        pos = None                 # Ende des zuletzt abgelegten Bildes der Strecke
        vorher = None              # (start, bytes, dauer): wartet auf den Nachfolger
        am_ende = False
        while not self._stopp and not self.komplett:
            if time.monotonic() - self._abruf > LEERLAUF_S:
                self._leerlauf()
                return
            t = self._wunsch
            g = self.gesamt
            with self._lock:
                deckung = self._abdeckung(t)
            # Front der laufenden Strecke: bis hierhin liefert sie, weiter nur
            # vorwaerts. Ohne Strecke (oder am Dateiende) gibt es keine Front.
            front = None
            if quelle is not None and not am_ende:
                front = pos if pos is not None else lauf_von
            if deckung is not None:
                if deckung - t >= VORLAUF_S or (g and deckung >= g - 1e-6):
                    self._schlafen()                    # Puffer reicht
                    continue
                ziel = deckung                          # Luecke hinter dem Puffer
                weiter = front is not None and deckung >= front - 1e-6
            else:
                ziel = max(0.0, t - VORLAUF_S) if self._rueckwaerts else t
                weiter = front is not None and \
                    front - 1e-6 <= t <= max(front, anker) + SPRUNG_S
            # Datei ohne genauen Index: der Sprung landete HINTER seinem Ziel.
            # Davor ist mit dieser Strecke nichts zu holen, ein neuer Sprung
            # landete wieder dort — also nicht springen, sondern (gedeckelt)
            # weiterlesen bzw. warten, bis der Abspielpunkt das Loch verlaesst.
            if not weiter and erster is not None and \
                    lauf_von - 1e-6 <= ziel < erster - 1e-6:
                if front is None or front - t >= VORLAUF_S + SPRUNG_S:
                    self._schlafen()
                    continue
                weiter = True
            if not weiter:
                if g is not None and ziel >= g - 1e-6:
                    self._schlafen()
                    continue
                if not (frisch and ziel <= 1e-6):
                    if null is None:
                        null = 0.0
                    try:
                        # Etwas vor dem Ziel aufsetzen: Container ohne genauen
                        # Index (MPEG-PS/TS, AVI) landen sonst gern dahinter.
                        container.seek(max(0, int((max(0.0, ziel - 0.5) + null) / tb)),
                                       stream=vs, backward=True, any_frame=False)
                    except Exception:
                        container.seek(0)               # nicht springbar: von vorn
                        ziel = 0.0
                    self.spruenge += 1
                frisch = False
                quelle = self._bilder_aus(av, container, vs)
                lauf_von, anker, pos, vorher, am_ende = ziel, t, None, None, False
                erster = None
                continue
            t0 = time.perf_counter()
            try:
                frame = next(quelle)
            except StopIteration:
                frame = None
            except Exception:
                frame = None       # Datei bricht ab: wie Ende behandeln
            if frame is None:
                am_ende = True
                if vorher is not None:
                    pos = vorher[0] + vorher[2]
                    self._ablegen(vorher[0], pos, vorher[1])
                    vorher = None
                with self._lock:
                    if pos is not None:
                        self.gesamt = pos
                    elif self._starts and self.gesamt is None:
                        letzte = self._bilder[self._starts[-1]][0]
                        self.gesamt = max(letzte, self.meta_dauer or 0.0)
                    leer = not self._starts
                    if not leer:
                        self.komplett = self._lueckenlos()
                if leer:
                    self._fehler(f"Video enthält keine Bilder: {self.name}")
                    return
                continue
            roh = frame.time
            if roh is None:
                start = vorher[0] + bildzeit if vorher else (pos if pos is not None else lauf_von)
            else:
                if null is None:
                    null = roh
                start = roh - null
            # Vorlauf-Bild (negative Zeit) / nicht aufsteigend / im selben
            # 1/MAX_BILDRATE-Fenster wie das vorige: nicht ablegen (das vorige
            # gilt dann einfach laenger). Fenster statt Mindestabstand, damit
            # 60 B/s nicht auf 30 B/s faellt.
            if start < -1e-6 or (vorher is not None and (
                    start <= vorher[0] + 1e-9
                    or int(start * MAX_BILDRATE + 1e-6)
                    <= int(vorher[0] * MAX_BILDRATE + 1e-6))):
                continue
            if vorher is None and pos is None and lauf_von <= 1e-6:
                start = 0.0        # erstes Bild gilt ab 0 (Edit-Listen, Versatz)
            start = max(0.0, start)
            if erster is None:
                erster = start
            if auto_dreh is None:
                try:
                    auto_dreh = (-int(round((frame.rotation or 0) / 90.0)) * 90) % 360
                except Exception:
                    auto_dreh = 0
            daten = _video_bild(frame, self.cols, self.rows, self.fit,
                                (self.rotation + auto_dreh) % 360, np, formatierer)
            try:
                dauer = float(frame.duration * frame.time_base) if frame.duration else bildzeit
            except Exception:
                dauer = bildzeit
            if vorher is not None:
                self._ablegen(vorher[0], start, vorher[1])
                pos = start
            vorher = (start, daten, dauer if dauer > 0 else bildzeit)
            self.dekodier_s += time.perf_counter() - t0

    def _schlafen(self) -> None:
        self._wecker.wait(0.05)
        self._wecker.clear()
