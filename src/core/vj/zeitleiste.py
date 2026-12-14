"""VJ-9: Beat-Zeitleiste des VJ-Editors — Raster, Einrasten, Lied-Raster.

Qt-frei. Die Block-Operationen selbst (Ziehen, Laenge, Teilen, Loeschen,
Duplizieren, Uebergaenge, „Auf Abschnitte schneiden“) stehen als Undo-
Schritte in :class:`src.core.vj.editor.Arbeitskopie`; hier nur, was die
Zeitleiste rechnen muss.

**Raster** (Werkzeugleiste): 1/16, 1/8, 1/4 (= 1 Beat), 1/2 Takt, 1 Takt —
in Beats; ein Takt hat ``takt_art`` Beats. Feiner als 1/16 (0,25 Beat)
kann das Clip-Modell nicht (:data:`~.clip.RASTER_BEATS`).

**Lied-Raster:** hat der Clip eine Lied-Analyse (``ClipDaten.lied`` mit
``BpmTimeline.to_dict()`` des BPM-Generators), zaehlt jeder Beat des
Beatgrids als ein Clip-Beat (Beat 0 = erster Beat des Lieds). Taktmarken
kommen aus ``downbeats_ms``, Abschnitte aus ``sections``. Ohne Beatgrid
rechnet es mit dem Median-BPM. **Ohne Analyse** gilt das 4/4-Raster aus
dem aktuellen BPM: eine Taktmarke je 4 Beats, keine Abschnitte.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field

from .clip import MAX_LAENGE_BEATS, RASTER_BEATS

#: Raster der Zeitleiste: (Schluessel, Anzeige, Beats; None = 1 Takt).
RASTER: tuple[tuple[str, str, float | None], ...] = (
    ("1/16", "1/16", 0.25),
    ("1/8", "1/8", 0.5),
    ("1/4", "1/4 (1 Beat)", 1.0),
    ("1/2", "1/2 Takt", 2.0),
    ("takt", "1 Takt", None),
)
RASTER_STANDARD = "1/4"


def raster_beats(schluessel: str, takt_art: int = 4) -> float:
    """Raster-Schluessel -> Beats (unbekannt -> 1 Beat)."""
    for k, _n, beats in RASTER:
        if k == schluessel:
            return float(beats if beats is not None else max(1, int(takt_art)))
    return 1.0


def einrasten(beat: float, raster: float, marken: list | None = None) -> float:
    """``beat`` auf das naechste Vielfache von ``raster`` (mindestens 1/16).
    Mit ``marken`` (Taktmarken des Lied-Rasters) rastet ein Takt-Raster auf
    die naechste Marke ein — Lieder beginnen nicht immer auf Beat 0."""
    r = max(RASTER_BEATS, float(raster or RASTER_BEATS))
    b = float(beat)
    if marken:
        i = bisect.bisect_left(marken, b)
        kand = [marken[j] for j in (i - 1, i) if 0 <= j < len(marken)]
        if kand:
            return float(min(kand, key=lambda m: abs(m - b)))
    return round(b / r) * r


@dataclass
class LiedRaster:
    """Marken in Clip-Beats fuer die Zeitleiste."""
    quelle: str = "4/4"              # "lied" | "4/4"
    titel: str = ""
    bpm: float = 0.0
    takte: list = field(default_factory=list)         # Beat je Taktanfang
    abschnitte: list = field(default_factory=list)    # [(beat, name)]

    @property
    def liedgebunden(self) -> bool:
        return self.quelle == "lied"


def _beat_von_ms(ms: float, beats_ms: list, bpm: float, erster_ms: float) -> float:
    """Zeit im Lied -> Clip-Beat (Beatgrid, sonst gleichmaessig mit ``bpm``)."""
    if beats_ms:
        i = bisect.bisect_right(beats_ms, ms) - 1
        if i < 0:
            return 0.0
        if i + 1 < len(beats_ms):
            span = max(1.0, beats_ms[i + 1] - beats_ms[i])
            return i + max(0.0, min(1.0, (ms - beats_ms[i]) / span))
        return float(i)
    if bpm <= 0:
        return 0.0
    return max(0.0, (ms - erster_ms) / 1000.0 * bpm / 60.0)


def lied_raster(lied: dict | None, laenge_beats: float, bpm: float = 0.0,
                takt_art: int = 4) -> LiedRaster:
    """Raster fuer einen Clip der Laenge ``laenge_beats``. ``lied`` =
    ``ClipDaten.lied`` (oder leer). Ohne Analyse: 4/4 aus ``bpm``."""
    n = max(RASTER_BEATS, min(MAX_LAENGE_BEATS, float(laenge_beats)))
    tl = (lied or {}).get("bpm_timeline") if isinstance(lied, dict) else None
    if isinstance(tl, dict) and (tl.get("beats_ms") or tl.get("segments")):
        try:
            return _raster_aus_lied(lied, tl, n)
        except Exception:
            # Kaputte/fremde Analyse im Clip: Editor bleibt bedienbar, 4/4.
            pass
    schritt = 4                       # ohne Analyse: sauber 4/4
    return LiedRaster(quelle="4/4", bpm=float(bpm or 0.0),
                      takte=[float(i) for i in range(0, int(math.floor(n)) + 1, schritt)])


def _raster_aus_lied(lied: dict, tl: dict, n: float) -> LiedRaster:
    """Raster aus der Lied-Analyse ``tl`` (darf bei kaputten Daten werfen)."""
    from src.core.audio.offline_timeline import BpmTimeline
    t = BpmTimeline.from_dict(tl)
    med = float(t.summary().get("median", 0.0) or 0.0)
    beats = list(t.beats_ms)
    erster = float(beats[0]) if beats else 0.0
    bpb = max(1, int(t.beats_per_bar or 4))
    if t.downbeats_ms:
        takte = sorted({round(_beat_von_ms(ms, beats, med, erster) / RASTER_BEATS)
                        * RASTER_BEATS for ms in t.downbeats_ms})
    else:
        takte = [float(i) for i in range(0, int(math.ceil(n)) + 1, bpb)]
    abschnitte = []
    for row in t.sections:
        try:
            ms, name = float(row[0]), str(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        beat = round(_beat_von_ms(ms, beats, med, erster) / RASTER_BEATS) * RASTER_BEATS
        if 0.0 < beat < n and all(abs(beat - a) > 1e-9 for a, _ in abschnitte):
            abschnitte.append((beat, name))
    return LiedRaster(quelle="lied", titel=str(lied.get("titel") or "Lied"),
                      bpm=med, takte=[x for x in takte if 0.0 <= x <= n],
                      abschnitte=sorted(abschnitte))


def lied_aus_timeline(titel: str, timeline) -> dict:
    """``ClipDaten.lied`` aus einer ``BpmTimeline`` (oder ihrem dict)."""
    d = timeline.to_dict() if hasattr(timeline, "to_dict") else dict(timeline or {})
    return {"titel": str(titel or "Lied")[:120], "bpm_timeline": d}


def lied_quellen() -> list[tuple[str, dict]]:
    """Analysierte Lieder der Playlist des Players: ``[(titel, timeline)]``.
    Legt keinen Player an (ohne Player: leer)."""
    try:
        from src.core.audio import media_player
    except Exception:
        return []
    mp = getattr(media_player, "_player", None)
    out = []
    for t in list(getattr(mp, "tracks", None) or []):
        tl = getattr(t, "bpm_timeline", None)
        if isinstance(tl, dict) and tl:
            out.append((str(getattr(t, "title", "") or "Lied"), tl))
    return out


def sekunden(beats: float, bpm: float) -> float:
    """Beats -> Sekunden bei ``bpm`` (0 BPM -> 0)."""
    return float(beats) * 60.0 / bpm if bpm > 0 else 0.0
