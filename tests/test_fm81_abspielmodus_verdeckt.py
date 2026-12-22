import math, random, json
import pytest
from src.core.engine.medien_abspiel import MODI, bild_index

_R = {}
exec('import math, bisect, itertools\nMODI = ("vorwaerts", "rueckwaerts", "pingpong", "einmal")\ndef bild_index(zeiten, t, modus="vorwaerts", tempo=1.0):\n    zeiten = list(zeiten)\n    if not 1 <= len(zeiten) <= 3000: raise ValueError("zeiten Anzahl")\n    for z in zeiten:\n        if isinstance(z, bool) or not isinstance(z, (int, float)) or not math.isfinite(z) or z <= 0: raise ValueError("zeit")\n    if not math.isfinite(t): raise ValueError("t")\n    if not math.isfinite(tempo) or not 0 < tempo <= 10: raise ValueError("tempo")\n    if modus not in MODI: raise ValueError("modus")\n    n = len(zeiten)\n    if n == 1: return 0\n    cum = list(itertools.accumulate(zeiten)); G = cum[-1]; tt = t*tempo\n    rcum = list(itertools.accumulate(reversed(zeiten)))\n    idx = lambda p: min(n-1, bisect.bisect_right(cum, p))\n    ridx = lambda p: n-1-min(n-1, bisect.bisect_right(rcum, p))\n    if modus == "vorwaerts": return idx(tt % G)\n    if modus == "rueckwaerts": return ridx(tt % rcum[-1])\n    if modus == "pingpong":\n        q = tt % (2*G)\n        return idx(q) if q < G else ridx(q-G)\n    if tt <= 0: return 0\n    if tt >= G: return n-1\n    return idx(tt)\n', _R)

def test_zufall():
    r = random.Random(81)
    for _ in range(3000):
        z = [round(r.uniform(0.01, 0.5), 3) for _ in range(r.randint(1, 12))]
        t = round(r.uniform(-5, 10), 3); m = r.choice(_R["MODI"]); tp = r.choice([1.0, 0.5, 2.0, round(r.uniform(0.1, 10), 2)])
        assert bild_index(z, t, m, tp) == _R["bild_index"](z, t, m, tp)

def test_ein_bild_und_einmal():
    assert bild_index([0.2], 99.0, "pingpong") == 0
    assert bild_index([0.1, 0.1, 0.1], -3, "einmal") == 0 and bild_index([0.1, 0.1, 0.1], 7, "einmal") == 2

@pytest.mark.parametrize("args", [([], 0), ([0.1, 0], 0), ([0.1, -1], 0), ([0.1, True], 0), ([0.1], float("nan")),
                                  ([0.1, 0.2], 0, "vorwaerts", 0), ([0.1, 0.2], 0, "vorwaerts", 10.5), ([0.1, 0.2], 0, "zufall"),
                                  ([0.1] * 3001, 0), ([0.1, float("inf")], 0)])
def test_fehler(args):
    with pytest.raises(ValueError):
        bild_index(*args)
