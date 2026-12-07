"""VJ-1h Abnahme-Show — ein Bildschirm 2x2 mit Tunnel, Text, Ringen, Partikeln.

Fuer die Abnahme von VJ-1 (Bildschirm als Geraet). Ein Bildschirm-Fixture im
Raster 2x2 (eigenes, gesperrtes Bildschirm-Universum) mit:

* Texten: Platz 1 „Happy Birthday“, Platz 2 „LightOS VJ“ (Demo-Texte).
* Szenen (VC-Seite 1, je eine Taste):
  - „VJ Mix“: B1 Tunnel + „Happy Birthday“ pulsierend, B2 Pulsierende Ringe,
    B3 Partikel, B4 Farbverlauf — alles voll.
  - „VJ Ringe Laufschrift“: vier Bereiche Ringe, B1 mit Laufschrift Platz 2.
  - „VJ Tunnel magenta“: vier Bereiche Tunnel, magenta eingefaerbt.
* Cueliste „VJ Cues“ mit denselben drei Bildern als Cues 1-3 (Cue-Wechsel).
* Tasten: Tap, BLACKOUT, „Bildschirm schwarz“ (einrastend, alle Bildschirme),
  „Alles Weiss“ (nur gehalten).

Aufruf:  ./venv/bin/python tools/build_vj1_abnahme_show.py
         (Windows: venv/Scripts/python.exe)
Erzeugt: shows/VJ1_Abnahme.lshow, mit ``LIGHTOS_GEN_OUT`` woanders hin
(z. B. in einen Wegwerf-Ordner). Selbstpruefend, headless, eigene Sandbox.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _gen_env  # noqa: F401,E402  # DEMO-02: spawn-sichere Env-Schalter vor src.core (tools/_gen_env.py)
from _builder import ShowBuilder, ButtonAction, build_and_verify   # noqa: E402

from src.core.app_state import get_channels_for_patched   # noqa: E402
from src.core.engine.cue import Cue                       # noqa: E402
from src.core.vj import bildschirm_profil as BP           # noqa: E402
from src.core.vj import katalog                           # noqa: E402
from src.core.vj.kanaele import bereich_schluessel        # noqa: E402
from src.ui.virtualconsole.vc_cuelist import VCCueList    # noqa: E402

TEXTE = ["Happy Birthday", "LightOS VJ"]


def inhalt(schluessel: str) -> int:
    """DMX-Wert eines Inhalts (Mitte seiner Stufe)."""
    return katalog.dmx_bereich(katalog.nach_schluessel(schluessel).id)[0] + 2


def textart(schluessel: str) -> int:
    i = [s for s, _n in BP.TEXTARTEN].index(schluessel)
    return i * katalog.STUFE + 2


def text_platz(n: int) -> int:
    return n * katalog.STUFE + 2


def bild(bereiche: list[dict]) -> dict[str, int]:
    """Attributwerte (Programmer-Schluessel) fuer ein ganzes Bild: Master voll,
    je Bereich Dimmer voll plus die angegebenen Werte."""
    werte = {"intensity": 255}
    for k, b in enumerate(bereiche):
        werte[bereich_schluessel("intensity", k)] = 255
        for attr in ("color_r", "color_g", "color_b"):
            werte[bereich_schluessel(attr, k)] = b.get(attr, 255)
        werte[bereich_schluessel("vj_inhalt", k)] = inhalt(b["inhalt"])
        werte[bereich_schluessel("vj_text", k)] = b.get("text", 0)
        werte[bereich_schluessel("vj_textart", k)] = b.get("textart", 0)
    return werte


BILDER = {
    "VJ Mix": bild([
        {"inhalt": "tunnel", "text": text_platz(1), "textart": textart("puls")},
        {"inhalt": "ringe"},
        {"inhalt": "partikel"},
        {"inhalt": "verlauf"},
    ]),
    "VJ Ringe Laufschrift": bild([
        {"inhalt": "ringe", "text": text_platz(2), "textart": textart("lauf")},
        {"inhalt": "ringe"}, {"inhalt": "ringe"}, {"inhalt": "ringe"},
    ]),
    "VJ Tunnel magenta": bild([
        {"inhalt": "tunnel", "color_g": 0} for _ in range(4)
    ]),
}

b = ShowBuilder()
angaben = BP.BildschirmAngaben(texte=TEXTE + [""] * (BP.TEXT_PLAETZE - 2),
                               textfarbe="#ffd400")
FID = BP.bildschirm_patchen(b.state, 2, 2, label="Bildschirm 2x2",
                            angaben=angaben)
_fx = next(f for f in b.state.get_patched_fixtures() if f.fid == FID)

# Kanalnummer je Programmer-Schluessel (attr, attr#1 … wie kanaele.py).
KANAL: dict[str, int] = {}
_zaehler: dict[str, int] = {}
for _c in sorted(get_channels_for_patched(_fx), key=lambda c: c.channel_number):
    n = _zaehler.get(_c.attribute, 0)
    _zaehler[_c.attribute] = n + 1
    if _c.attribute == "intensity":
        key = "intensity" if n == 0 else f"intensity#{n}"
    else:
        key = _c.attribute if n == 0 else f"{_c.attribute}#{n}"
    KANAL[key] = _c.channel_number

SZENEN = {}
for name, werte in BILDER.items():
    h = b.scene(name)
    for key, wert in werte.items():
        h.fn.set_value(FID, KANAL[key], int(wert))
    SZENEN[name] = h

stack = b.state.new_cue_stack("VJ Cues")
stack.mode = "loop"
for i, (name, werte) in enumerate(BILDER.items(), start=1):
    stack.add_cue(Cue(number=float(i), label=name, fade_in=0.0, follow=None,
                      values={FID: dict(werte)}))
# Executor 1 auf Seite 1 — dort zeigt die Cuelisten-Taste (stack_slot 0) sie.
_ex = b.state.playback_engine.get_executor(1, page=0)
_ex.stack = stack
_ex.label = stack.name

x = 20
for name, h in SZENEN.items():
    w = b.button(name, ButtonAction.FUNCTION_TOGGLE, function=h, bank=0,
                 exclusive=True)
    w.setGeometry(x, 20, 170, 80)
    x += 190

cl = VCCueList("VJ Cues")
cl.stack_slot = 0
b._add(cl, 0)
cl.setGeometry(20, 120, 360, 200)

knoepfe = [("TAP", ButtonAction.TAP, {}),
           ("BLACKOUT", ButtonAction.BLACKOUT, {}),
           ("Bildschirm schwarz", ButtonAction.BILDSCHIRM_SCHWARZ,
            {"bildschirm_modus": "latch"}),
           ("Alles Weiss", ButtonAction.ALL_WHITE, {})]
x = 400
for cap, act, attrs in knoepfe:
    w = b.button(cap, act, bank=0, **attrs)
    w.setGeometry(x, 120, 150, 80)
    x += 170

if __name__ == "__main__":
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.environ.get("LIGHTOS_GEN_OUT") or os.path.join(
        root, "shows", "VJ1_Abnahme.lshow")
    build_and_verify(b, out, render=list(SZENEN.values()),
                     universe=_fx.universe, name="VJ-1 Abnahme")
    print("Bildschirm fid", FID, "Universum", _fx.universe, "Adresse",
          _fx.address, "->", out)
