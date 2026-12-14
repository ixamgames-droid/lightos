"""VJ-1d: Kanalwerte eines Bildschirms aus dem DMX-Frame lesen.

Eine Quelle fuer zwei Leser: den Bildschirm-Renderer (:mod:`.renderer`) und
den 3D-Visualizer (``VisualizerService._collect_attrs``). Beide lesen
dieselben Bytes auf dieselbe Weise:

* **Frame:** bevorzugt der Display-Frame des ``OutputManager`` (das, was
  nach Grand-Master, Blackout und Kanal-Modifiern gerechnet wurde). Solange
  kein Ausgabe-Thread laeuft (Tests, Probelauf-Start) gibt es den nicht —
  dann der Rohpuffer ``universe.get_all()``. ⚠️ Der Rohpuffer enthaelt
  WEDER Grand-Master NOCH Blackout. Der Renderer fragt deshalb zusaetzlich
  ``_blackout_wirksam()`` direkt ab (:mod:`.ausgabe`).
* **Schluessel:** Kopf 0 = ``attr``, Kopf N = ``attr#N`` (Vorkommens-
  Zaehlung wie ``channel_occurrence_keys``); Kanaele ausserhalb 1..512
  fallen weg.

Beim Bildschirm (``bildschirm_profil``) heisst das: ``intensity`` ist der
Master, Bereich k (0-basiert) traegt ``intensity#(k+1)`` und fuer alle
anderen Attribute ``attr`` (k = 0) bzw. ``attr#k``.

Qt-frei; ``app_state`` wird nur in :func:`plan_fuer` (GUI-Thread) gebraucht.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import bildschirm_profil as BP
from .takt import FANG_RASTER


def attr_layout(address: int, channels) -> tuple[tuple, int, int]:
    """Welche Frame-Bytes ein Geraet liest — ``((attr_key, index), …)`` plus
    der Ausschnitt ``[lo, hi)``, den diese Indizes ueberspannen (VIZ-77)."""
    layout = []
    seen: dict[str, int] = {}
    for ch in channels:
        dmx_addr = address + ch.channel_number - 1
        if 1 <= dmx_addr <= 512:
            a = ch.attribute
            h = seen.get(a, 0)
            seen[a] = h + 1
            layout.append((a if h == 0 else f"{a}#{h}", dmx_addr - 1))
    if not layout:
        return (), 0, 0
    idx = [i for _k, i in layout]
    lo = min(idx)
    hi = max(idx) + 1
    return tuple((k, i - lo) for k, i in layout), lo, hi


def anzeige_frame(om, universum_obj, u) -> tuple[bytes | None, bool]:
    """``(frame, roh)``: Display-Frame (``roh=False``) oder Rohpuffer
    (``roh=True``, ohne GM/Blackout). ``(None, True)``, wenn das Universum
    keinen ganzen Puffer liefern kann."""
    if om is not None:
        try:
            frame = om.get_display_frame(u)
        except Exception:
            frame = None
        if frame is not None:
            return frame, False
    get_all = getattr(universum_obj, "get_all", None)
    if get_all is None:
        return None, True
    try:
        return get_all(), True
    except Exception:
        return None, True


def werte_aus_frame(frame, layout, lo: int) -> dict[str, int]:
    """Attributwerte aus dem Frame (fehlende Bytes = 0)."""
    n = len(frame) if frame is not None else 0
    out = {}
    for k, i in layout:
        j = lo + i
        out[k] = int(frame[j]) if 0 <= j < n else 0
    return out


def bereich_schluessel(attr: str, k: int) -> str:
    """Programmer-/Frame-Schluessel von ``attr`` im Bereich ``k`` (0-basiert)."""
    if attr == "intensity":
        return f"intensity#{k + 1}"
    return attr if k == 0 else f"{attr}#{k}"


@dataclass(frozen=True)
class BereichWerte:
    master: int = 0
    dimmer: int = 0
    r: int = 255
    g: int = 255
    b: int = 255
    strobe: int = 0
    inhalt: int = 0
    text: int = 0
    textart: int = 0
    tempo: int = 128
    clip: int = 0          # VJ-5: Platz der Clip-Bank (0 = aus)
    overlay: int = 0       # VJ-5: Overlay-Platz (0 = aus)


def bereiche(werte: dict, anzahl: int) -> list[BereichWerte]:
    """Die Werte je Bereich (``anzahl`` = Zeilen x Spalten)."""
    g = werte.get
    master = int(g("intensity", 0))
    out = []
    for k in range(int(anzahl)):
        s = lambda a, d=0, k=k: int(g(bereich_schluessel(a, k), d))  # noqa: E731
        out.append(BereichWerte(
            master=master, dimmer=s("intensity"), r=s("color_r", 255),
            g=s("color_g", 255), b=s("color_b", 255), strobe=s("strobe"),
            inhalt=s("vj_inhalt"), text=s("vj_text"), textart=s("vj_textart"),
            tempo=s("vj_tempo", 128), clip=s("vj_clip"),
            overlay=s("vj_overlay")))
    return out


# ── Plan je Bildschirm (im GUI-Thread gebaut, im Render-Thread gelesen) ──────

@dataclass(frozen=True)
class Plan:
    fid: int
    universum: int
    zeilen: int
    spalten: int
    layout: tuple
    lo: int
    breite: int = BP.RENDER_STANDARD[0]
    hoehe: int = BP.RENDER_STANDARD[1]
    texte: tuple = ()
    schrift: str = ""
    textfarbe: tuple = (255, 255, 255)
    #: VJ-5: Fang (Beats, 0 = sofort) und Ueberblendung (Beats) der Clips.
    fang_beats: float = 4.0
    ueberblend_beats: float = 0.0
    #: VJ-17: Takt-Vorlauf (s) eines Web-Bildschirms (0 bei Monitoren).
    vorlauf_s: float = 0.0
    #: VJ-7: Legato — ein Clip-Wechsel uebernimmt die Abspielposition.
    legato: bool = False

    @property
    def anzahl(self) -> int:
        return self.zeilen * self.spalten


def raster_aus_modus(mode_name, channel_count=None) -> tuple[int, int]:
    """``"2x3"`` bzw. ``"2x3 Clip"`` -> (2, 3). Unbekannt: aus der
    Kanalzahl, sonst 1x1."""
    z, s, _clip = BP.modus_aus_name(mode_name, channel_count)
    return z, s


def _farbe(hexwert: str) -> tuple:
    try:
        return tuple(int(hexwert[i:i + 2], 16) for i in (1, 3, 5))
    except (TypeError, ValueError, IndexError):
        return (255, 255, 255)


def plan_fuer(fx, channels=None) -> Plan:
    """Plan eines gepatchten Bildschirms. ``channels`` fehlt -> aus der
    Bibliothek (``get_channels_for_patched``, gecached), leer -> das per Code
    erzeugte Profil des Modus."""
    zeilen, spalten, clip = BP.modus_aus_name(getattr(fx, "mode_name", ""),
                                              getattr(fx, "channel_count", None))
    if channels is None:
        try:
            from src.core.app_state import get_channels_for_patched
            channels = get_channels_for_patched(fx)
        except Exception:
            channels = []
    if not channels:
        from types import SimpleNamespace
        channels = [SimpleNamespace(**c) for c in BP.kanaele(zeilen, spalten, clip)]
    layout, lo, _hi = attr_layout(int(fx.address), channels)
    a = BP.angaben_aus_json(getattr(fx, "bildschirm_angaben", "") or "")
    return Plan(fid=int(fx.fid), universum=int(fx.universe), zeilen=zeilen,
                spalten=spalten, layout=layout, lo=lo, breite=a.render_b,
                hoehe=a.render_h, texte=tuple(a.texte), schrift=a.schrift,
                textfarbe=_farbe(a.textfarbe),
                fang_beats=FANG_RASTER.get(a.fang, 4.0),
                ueberblend_beats=float(a.ueberblend_beats),
                vorlauf_s=(a.web_vorlauf_ms / 1000.0) if a.ist_web else 0.0,
                legato=bool(a.legato))
