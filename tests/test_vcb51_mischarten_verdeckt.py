import math, random, json
import pytest
from src.core.engine.zeichen_misch import MISCHARTEN, mischen, mischen_rgb

_R = {}
exec('import math\nMISCHARTEN = ("normal", "addieren", "multiplizieren", "aufhellen", "abdunkeln", "differenz")\ndef mischen(u, w, pegel, art="normal"):\n    for v, n in ((u,"u"),(w,"w")):\n        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 255: raise ValueError(f"{n} ungueltig")\n    if isinstance(pegel, bool) or not isinstance(pegel, (int, float)) or not math.isfinite(pegel) or not 0 <= pegel <= 1: raise ValueError("pegel")\n    if art not in MISCHARTEN: raise ValueError("art")\n    z = {"normal": w, "addieren": min(255, u+w), "multiplizieren": u*w/255, "aufhellen": max(u, w), "abdunkeln": min(u, w), "differenz": abs(u-w)}[art]\n    return min(255, max(0, int(round(u + (z-u)*pegel))))\ndef mischen_rgb(u_rgb, w_rgb, pegel, art="normal"):\n    u_rgb = tuple(u_rgb); w_rgb = tuple(w_rgb)\n    if len(u_rgb) != 3 or len(w_rgb) != 3: raise ValueError("rgb")\n    return tuple(mischen(a, b, pegel, art) for a, b in zip(u_rgb, w_rgb))\n', _R)

def test_zufall():
    r = random.Random(52)
    for _ in range(4000):
        u, w = r.randint(0, 255), r.randint(0, 255); p = r.choice([0, 1, 0.5, r.random()]); art = r.choice(_R["MISCHARTEN"])
        assert mischen(u, w, p, art) == _R["mischen"](u, w, p, art)
    assert tuple(MISCHARTEN) == _R["MISCHARTEN"]

def test_pegel_null_und_typ():
    for art in _R["MISCHARTEN"]:
        assert mischen(77, 200, 0, art) == 77 and type(mischen(77, 200, 0.3, art)) is int
    assert mischen_rgb([1, 2, 3], [4, 5, 6], 1, "addieren") == (5, 7, 9)

@pytest.mark.parametrize("args", [(256, 0, 1), (0, -1, 1), (True, 0, 1), (1.0, 0, 1), (0, 0, 1.01), (0, 0, -0.1),
                                  (0, 0, float("nan")), (0, 0, True)])
def test_fehler(args):
    with pytest.raises(ValueError):
        mischen(*args)

def test_fehler_art_und_rgb():
    with pytest.raises(ValueError):
        mischen(1, 2, 0.5, "ueberlagern")
    with pytest.raises(ValueError):
        mischen_rgb((1, 2), (1, 2, 3), 0.5)
