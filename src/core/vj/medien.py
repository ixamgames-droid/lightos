"""VJ-6: Medien-Import fuer Bildschirme (``vj_media``).

Ein Video wird EINMAL importiert und danach nur noch ueber seinen Hash
angesprochen (Block-Parameter ``medien = "vj:<hash>"``):

* **Ablage:** Ordner ``vj_media/<sha256>/`` im Datenordner der App (wie
  ``matrix_media`` von FM-81; Umgebungsvariable ``LIGHTOS_VJ_MEDIA_DIR``
  biegt ihn um — so findet auch ein eigener Ausgabeprozess dieselben
  Dateien). Darin: ``original.<endung>`` (die Datei selbst, unveraendert),
  ``thumb.jpg`` (Vorschaubild 160 x 90), ``sprite.jpg`` (``SPRITE_KACHELN``
  Kacheln 160 x 90 nebeneinander, gleichmaessig ueber die Laenge verteilt —
  fuer Galerie/Kacheln), ``proxy.avi`` (MJPEG 720p: JEDES Bild ein
  Schluesselbild, Springen ohne Nachdekodieren) und ``meta.json``.
* **Hash:** gleiche Datei = gleicher Hash = nur einmal im Ordner, egal unter
  welchem Namen sie zweimal importiert wird.
* **Show:** die Tabelle ``vj_media`` der Show-DB (Modell ``VjMedium``) merkt,
  welche Medien die Show nutzt (Hash, Name, Metadaten). In der Show-Datei
  steht sie als Block ``vj_media`` — nur, wenn es Medien gibt: eine Show ohne
  Medien bleibt Byte fuer Byte wie vorher, eine Alt-Show laedt ohne den Block.
  Die Videodateien liegen NICHT in der Show-Datei; fehlt eine auf einem
  anderen Rechner, bleibt die Ebene schwarz und meldet das (Show-Check).
* **Import im Hintergrund:** :class:`ImportAuftrag` (Thread) mit Fortschritt
  0..1 und Abbruch. Abgebrochen/fehlgeschlagen = nichts bleibt liegen
  (Arbeitsordner ``<hash>.tmp`` wird verworfen).
* **Ohne PyAV** (nicht installiert, unter Windows evtl. ausgenommen):
  :data:`OHNE_AV` als Banner; der Rest der App laeuft unveraendert.

Qt-frei.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
from dataclasses import asdict, dataclass, field

from src.core.video_format import format_meldung

#: Praefix eines importierten Mediums im Block-Parameter ``medien``.
PRAEFIX = "vj:"
THUMB_GROESSE = (160, 90)
SPRITE_KACHELN = 10
PROXY_HOEHE = 720
PROXY_DATEI = "proxy.avi"
META_DATEI = "meta.json"
#: Ab dieser Bildgroesse (Pixel) gilt ein Video als „4K“ (Grenze je Ausgabe).
VIER_K_PIXEL = 3840 * 2160 * 0.9
VIDEO_ENDUNGEN = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".mpg", ".mpeg",
                  ".ts", ".mts", ".m2ts", ".wmv", ".flv", ".3gp", ".ogv"}
OHNE_AV = ("Videos brauchen das Zusatzpaket PyAV (FFmpeg) — hier nicht installiert. "
           "Import und Video-Ebenen sind aus; alles andere läuft normal.")

_override_dir: str | None = None


class ImportFehler(Exception):
    """Import nicht moeglich (Meldung fuer die Bedienung im Text)."""


class Abgebrochen(Exception):
    """Import vom Bediener abgebrochen."""


def av_laden():
    """PyAV oder ``None`` (nicht installiert/DLL fehlt). Tests patchen das."""
    try:
        import av
    except (ImportError, OSError):
        return None
    return av


def av_da() -> bool:
    return av_laden() is not None


def set_media_dir_for_test(path: str | None) -> None:
    global _override_dir
    _override_dir = path


def medien_ordner() -> str:
    if _override_dir:
        d = _override_dir
    else:
        d = os.environ.get("LIGHTOS_VJ_MEDIA_DIR") or ""
        if not d:
            from src.core.paths import app_data_dir
            d = os.path.join(app_data_dir(), "vj_media")
    os.makedirs(d, exist_ok=True)
    return d


@dataclass
class MedienInfo:
    hash: str
    name: str
    endung: str = ""
    dauer: float = 0.0
    fps: float = 0.0
    bilder: int = 0
    breite: int = 0
    hoehe: int = 0
    codec: str = ""
    groesse: int = 0
    proxy: bool = False
    sprite_kacheln: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def schluessel(self) -> str:
        return PRAEFIX + self.hash

    @property
    def ist_4k(self) -> bool:
        return self.breite * self.hoehe >= VIER_K_PIXEL

    def text(self) -> str:
        d = f"{self.dauer:.1f} s".replace(".", ",")
        return f"{self.breite} x {self.hoehe}, {d}, {self.fps:.0f} B/s, {self.codec}"

    def als_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def aus_dict(cls, d: dict) -> "MedienInfo":
        if not isinstance(d, dict) or not _hash_ok(d.get("hash")):
            raise ValueError("Medium ohne gültigen Hash")
        bekannt = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        info = cls(**bekannt)
        info.dauer, info.fps = float(info.dauer or 0), float(info.fps or 0)
        for k in ("bilder", "breite", "hoehe", "groesse", "sprite_kacheln"):
            setattr(info, k, int(getattr(info, k) or 0))
        return info


def _hash_ok(h) -> bool:
    return isinstance(h, str) and len(h) == 64 and all(c in "0123456789abcdef" for c in h)


def hash_aus(schluessel) -> str | None:
    """``"vj:<hash>"`` -> Hash, sonst ``None`` (alter Medienname)."""
    if isinstance(schluessel, str) and schluessel.startswith(PRAEFIX):
        h = schluessel[len(PRAEFIX):]
        return h if _hash_ok(h) else None
    return None


def ordner_von(h: str) -> str:
    return os.path.join(medien_ordner(), h)


def info_laden(h: str) -> MedienInfo | None:
    """Metadaten eines importierten Mediums (``None`` = nicht da)."""
    if not _hash_ok(h):
        return None
    try:
        with open(os.path.join(ordner_von(h), META_DATEI), encoding="utf-8") as f:
            return MedienInfo.aus_dict(json.load(f))
    except (OSError, ValueError, TypeError):
        return None


def original_pfad(h: str) -> str | None:
    info = info_laden(h)
    if info is None:
        return None
    p = os.path.join(ordner_von(h), "original" + info.endung)
    return p if os.path.isfile(p) else None


def proxy_pfad(h: str) -> str | None:
    p = os.path.join(ordner_von(h), PROXY_DATEI) if _hash_ok(h) else ""
    return p if p and os.path.isfile(p) else None


def datei_pfad(h: str, name: str) -> str | None:
    p = os.path.join(ordner_von(h), name) if _hash_ok(h) else ""
    return p if p and os.path.isfile(p) else None


def alle() -> list[MedienInfo]:
    """Alle importierten Medien im Ordner (sortiert nach Name)."""
    out = []
    try:
        namen = os.listdir(medien_ordner())
    except OSError:
        return out
    for n in namen:
        info = info_laden(n) if _hash_ok(n) else None
        if info is not None:
            out.append(info)
    return sorted(out, key=lambda i: (i.name.lower(), i.hash))


def sha256_datei(pfad: str, fortschritt=None, abbruch=None) -> str:
    h = hashlib.sha256()
    gesamt = max(1, os.path.getsize(pfad))
    gelesen = 0
    with open(pfad, "rb") as f:
        while True:
            if abbruch is not None and abbruch():
                raise Abgebrochen()
            stueck = f.read(1 << 20)
            if not stueck:
                break
            h.update(stueck)
            gelesen += len(stueck)
            if fortschritt is not None:
                fortschritt(gelesen / gesamt)
    return h.hexdigest()


# ── Import ─────────────────────────────────────────────────────────────────

def _kopieren(quelle: str, ziel: str, fortschritt=None, abbruch=None) -> None:
    """Nachbesserung VJ-6: Kopie in Stuecken — ein Abbruch greift auch bei
    einer mehrere GB grossen 4K-Datei sofort (sonst haengt „Abbrechen“ bzw.
    das Schliessen des Dialogs bis die Kopie durch ist)."""
    gesamt = max(1, os.path.getsize(quelle))
    kopiert = 0
    with open(quelle, "rb") as ein, open(ziel, "wb") as aus:
        while True:
            if abbruch is not None and abbruch():
                raise Abgebrochen()
            stueck = ein.read(4 << 20)
            if not stueck:
                break
            aus.write(stueck)
            kopiert += len(stueck)
            if fortschritt is not None:
                fortschritt(kopiert / gesamt)
    shutil.copystat(quelle, ziel)


def _bild_np(frame, b: int, h: int, np):
    """Frame -> RGB (h, b, 3), fuellend beschnitten (kein Rand)."""
    w0, h0 = frame.width, frame.height
    s = max(b / max(1, w0), h / max(1, h0))
    sw, sh = max(b, int(round(w0 * s))), max(h, int(round(h0 * s)))
    a = frame.reformat(width=sw, height=sh, format="rgb24",
                       interpolation="AREA").to_ndarray()
    x, y = (sw - b) // 2, (sh - h) // 2
    return np.ascontiguousarray(a[y:y + h, x:x + b])


def _jpeg_schreiben(av, np, bild, pfad: str) -> None:
    """Ein RGB-Bild als JPEG ueber PyAV (kein Qt im Import-Thread noetig)."""
    h, b = bild.shape[:2]
    with av.open(pfad, "w", format="image2") as c:
        s = c.add_stream("mjpeg", rate=1)
        s.width, s.height, s.pix_fmt = b, h, "yuvj420p"
        fr = av.VideoFrame.from_ndarray(bild, format="rgb24")
        for p in s.encode(fr):
            c.mux(p)
        for p in s.encode():
            c.mux(p)


def importieren(pfad: str, fortschritt=None, abbruch=None) -> MedienInfo:
    """Video in den Medien-Ordner holen (blockierend — im Hintergrund-Thread
    aufrufen, siehe :class:`ImportAuftrag`). Gleiche Datei = vorhandener
    Eintrag ohne neue Arbeit. ``fortschritt(0..1)``, ``abbruch() -> bool``."""
    melde = fortschritt or (lambda _x: None)
    name = os.path.basename(pfad)
    if not os.path.isfile(pfad):
        raise ImportFehler(f"Datei nicht gefunden: {name}")
    endung = os.path.splitext(pfad)[1].lower()
    if endung not in VIDEO_ENDUNGEN:
        raise ImportFehler(f"Kein Video: {name} (Bilder/GIFs gehen weiter über "
                           f"den Namen im Medien-Ordner)")
    av = av_laden()
    if av is None:
        raise ImportFehler(OHNE_AV)
    h = sha256_datei(pfad, lambda x: melde(0.1 * x), abbruch)
    vorhanden = info_laden(h)
    if vorhanden is not None:
        melde(1.0)
        return vorhanden
    ziel = ordner_von(h)
    arbeit = ziel + ".tmp"
    shutil.rmtree(arbeit, ignore_errors=True)
    os.makedirs(arbeit)
    try:
        info = _verarbeiten(av, pfad, h, name, endung, arbeit, melde, abbruch)
        with open(os.path.join(arbeit, META_DATEI), "w", encoding="utf-8") as f:
            json.dump(info.als_dict(), f, ensure_ascii=False, indent=1)
        if os.path.isdir(ziel):           # halber Rest eines frueheren Laufs
            shutil.rmtree(ziel, ignore_errors=True)
        os.replace(arbeit, ziel)
    except BaseException:
        shutil.rmtree(arbeit, ignore_errors=True)
        raise
    melde(1.0)
    return info


def _verarbeiten(av, pfad, h, name, endung, arbeit, melde, abbruch) -> MedienInfo:
    import numpy as np
    _kopieren(pfad, os.path.join(arbeit, "original" + endung),
              lambda x: melde(0.1 + 0.05 * x), abbruch)
    melde(0.15)
    try:
        ein = av.open(pfad)
    except Exception as exc:
        raise ImportFehler(f"Video nicht lesbar: {name} ({str(exc)[:100]})") from None
    try:
        if not ein.streams.video:
            raise ImportFehler(f"Video nicht lesbar: {name} (keine Bildspur)")
        vs = ein.streams.video[0]
        unbekannt = format_meldung(name, vs)
        if unbekannt:
            raise ImportFehler(unbekannt)
        cc = vs.codec_context
        rate = vs.average_rate or vs.guessed_rate
        fps = float(rate) if rate else 25.0
        tb = vs.time_base
        dauer = 0.0
        if vs.duration and tb:
            dauer = float(vs.duration * tb)
        elif ein.duration:
            dauer = ein.duration / 1_000_000
        info = MedienInfo(hash=h, name=name, endung=endung, fps=fps,
                          breite=int(cc.width or 0), hoehe=int(cc.height or 0),
                          codec=str(cc.name or ""), groesse=os.path.getsize(pfad))
        # Proxy 720p (Hoehe hoechstens Original), Breite gerade.
        ph = min(PROXY_HOEHE, info.hoehe or PROXY_HOEHE)
        ph -= ph % 2
        pb = int(round((info.breite or 16) * ph / max(1, info.hoehe or ph)))
        pb -= pb % 2
        aus = av.open(os.path.join(arbeit, PROXY_DATEI), "w")
        try:
            from fractions import Fraction
            ps = aus.add_stream("mjpeg", rate=Fraction(fps).limit_denominator(1001))
            ps.width, ps.height, ps.pix_fmt = max(2, pb), max(2, ph), "yuvj420p"
            ps.codec_context.options = {"qscale": "3"}
            schaetz = max(1, int(round(dauer * fps)) if dauer else 0)
            sprite_bilder: list = []
            schritt = [1]                  # jedes wievielte Bild in den Sprite
            n = 0
            vs.thread_type = "AUTO"
            for frame in ein.decode(vs):
                if abbruch is not None and abbruch():
                    raise Abgebrochen()
                bild = _bild_np(frame, ps.width, ps.height, np)
                vf = av.VideoFrame.from_ndarray(bild, format="rgb24")
                vf.pts = n
                vf.time_base = ps.codec_context.time_base or Fraction(1, 25)
                for p in ps.encode(vf):
                    aus.mux(p)
                if n % schritt[0] == 0:
                    _sprite_sammeln(sprite_bilder, schritt, frame, np)
                n += 1
                if n % 5 == 0:
                    melde(0.15 + 0.8 * min(1.0, n / max(schaetz, n + 1)))
            for p in ps.encode():
                aus.mux(p)
        finally:
            aus.close()
        if n == 0:
            raise ImportFehler(f"Video enthält keine Bilder: {name}")
        info.bilder = n
        info.dauer = dauer or n / fps
        info.proxy = True
        kacheln = _sprite_fertig(sprite_bilder, n)
        if kacheln:
            leiste = np.concatenate(kacheln, axis=1)
            _jpeg_schreiben(av, np, leiste, os.path.join(arbeit, "sprite.jpg"))
            _jpeg_schreiben(av, np, kacheln[min(len(kacheln) - 1, len(kacheln) // 3)],
                            os.path.join(arbeit, "thumb.jpg"))
            info.sprite_kacheln = len(kacheln)
        return info
    finally:
        ein.close()


# Sprite: kleine Kacheln aller Bilder sammeln waere teuer; wir merken je
# Bild eine 160x90-Kachel nur an Stellen, die fuer die Verteilung in Frage
# kommen (bei unbekannter Laenge: ausduennen, sobald es zu viele werden).
def _sprite_sammeln(liste, schritt, frame, np) -> None:
    tw, th = THUMB_GROESSE
    liste.append((0, _bild_np(frame, tw, th, np)))
    if len(liste) > SPRITE_KACHELN * 8:
        del liste[1::2]                  # gleichmaessig ausduennen
        schritt[0] *= 2


def _sprite_fertig(liste, n) -> list:
    if not liste:
        return []
    k = min(SPRITE_KACHELN, len(liste))
    idx = [round(i * (len(liste) - 1) / max(1, k - 1)) for i in range(k)]
    return [liste[i][1] for i in idx]


class ImportAuftrag:
    """Import im Hintergrund-Thread: ``fortschritt`` (0..1), ``abbrechen()``,
    ``fertig`` (Event), danach ``info`` oder ``fehler`` (Text)."""

    def __init__(self, pfad: str, beendet=None):
        self.pfad = pfad
        self.fortschritt = 0.0
        self.info: MedienInfo | None = None
        self.fehler = ""
        self.abgebrochen = False
        self.fertig = threading.Event()
        self._abbruch = threading.Event()
        self._beendet = beendet
        self._thread = threading.Thread(target=self._lauf, name="vj-medien-import",
                                        daemon=True)

    def starten(self) -> "ImportAuftrag":
        self._thread.start()
        return self

    def abbrechen(self) -> None:
        self._abbruch.set()

    def warten(self, sekunden: float | None = None) -> bool:
        ok = self.fertig.wait(sekunden)
        if ok:
            self._thread.join(1.0)
        return ok

    def _melde(self, x: float) -> None:
        self.fortschritt = max(self.fortschritt, min(1.0, float(x)))

    def _lauf(self) -> None:
        try:
            self.info = importieren(self.pfad, self._melde, self._abbruch.is_set)
        except Abgebrochen:
            self.abgebrochen = True
            self.fehler = "Import abgebrochen."
        except ImportFehler as exc:
            self.fehler = str(exc)
        except Exception as exc:  # Schutz: ein Dekoderfehler reisst nie die App
            self.fehler = f"Import fehlgeschlagen: {str(exc)[:120]}"
        finally:
            self.fertig.set()
            if self._beendet is not None:
                try:
                    self._beendet(self)
                except Exception:
                    pass


# ── Show (Tabelle ``vj_media``) ────────────────────────────────────────────

def in_show(state) -> dict[str, MedienInfo]:
    """Medien der Show: Hash -> Info (aus der Show-DB)."""
    from src.core.database.models import VjMedium
    out = {}
    if getattr(state, "_session", None) is None:
        return out
    with state._session() as s:
        for z in s.query(VjMedium).all():
            try:
                d = json.loads(z.meta_json or "{}")
                d["hash"], d["name"] = z.hash, z.name
                out[z.hash] = MedienInfo.aus_dict(d)
            except (ValueError, TypeError):
                continue
    return out


def aufnehmen(state, info: MedienInfo) -> None:
    """Medium in die Show uebernehmen (doppelt = nichts passiert)."""
    from src.core.database.models import VjMedium
    meta = {k: v for k, v in info.als_dict().items() if k not in ("hash", "name")}
    with state._session() as s:
        z = s.get(VjMedium, info.hash)
        if z is None:
            s.add(VjMedium(hash=info.hash, name=info.name,
                           meta_json=json.dumps(meta, ensure_ascii=False, sort_keys=True)))
            s.commit()


def entfernen(state, h: str) -> None:
    from src.core.database.models import VjMedium
    with state._session() as s:
        z = s.get(VjMedium, h)
        if z is not None:
            s.delete(z)
            s.commit()


def als_liste(state) -> list[dict]:
    """Block ``vj_media`` der Show-Datei (sortiert, leer = keine Medien)."""
    return [m.als_dict() for _h, m in sorted(in_show(state).items())]


def aus_liste(state, liste, melde=None) -> int:
    from sqlalchemy import delete
    from src.core.database.models import VjMedium
    infos: dict[str, MedienInfo] = {}
    for nr, e in enumerate(liste if isinstance(liste, list) else [], start=1):
        try:
            info = MedienInfo.aus_dict(e)
            infos.setdefault(info.hash, info)
        except Exception as ex:
            if melde is not None:
                melde(f"Medien-Eintrag {nr} übersprungen", ex)
    with state._session() as s:
        s.execute(delete(VjMedium))
        for h, info in sorted(infos.items()):
            meta = {k: v for k, v in info.als_dict().items() if k not in ("hash", "name")}
            s.add(VjMedium(hash=h, name=info.name,
                           meta_json=json.dumps(meta, ensure_ascii=False, sort_keys=True)))
        s.commit()
    return len(infos)


def leeren_alle(state) -> None:
    from sqlalchemy import delete
    from src.core.database.models import VjMedium
    with state._session() as s:
        s.execute(delete(VjMedium))
        s.commit()


def fehlende(state) -> list[MedienInfo]:
    """Show-Check: Medien der Show, deren Datei hier fehlt."""
    return [m for h, m in sorted(in_show(state).items())
            if original_pfad(h) is None and proxy_pfad(h) is None]
