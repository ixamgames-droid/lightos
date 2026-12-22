import math, random, json
import pytest
from src.core.engine.zeichen_linie import linie, pinselstrich

_R = {}
exec('def _int(v, n):\n    if isinstance(v, bool) or not isinstance(v, int): raise ValueError(f"{n} muss ganze Zahl sein")\n    return v\ndef linie(x0, y0, x1, y1):\n    for v, n in ((x0,"x0"),(y0,"y0"),(x1,"x1"),(y1,"y1")):\n        _int(v, n)\n        if abs(v) > 10000: raise ValueError(f"{n} zu gross")\n    dx = abs(x1-x0); sx = 1 if x0 < x1 else -1; dy = -abs(y1-y0); sy = 1 if y0 < y1 else -1; err = dx+dy; out = []\n    while True:\n        out.append((x0, y0))\n        if x0 == x1 and y0 == y1: break\n        e2 = 2*err\n        if e2 >= dy: err += dy; x0 += sx\n        if e2 <= dx: err += dx; y0 += sy\n    return out\ndef pinselstrich(x0, y0, x1, y1, breite, hoehe, *, groesse=1):\n    for v, n, lo, hi in ((breite,"breite",1,1000),(hoehe,"hoehe",1,1000),(groesse,"groesse",1,9)):\n        _int(v, n)\n        if not lo <= v <= hi: raise ValueError(f"{n} ausserhalb")\n    off = (groesse-1)//2; seen = set(); out = []\n    for x, y in linie(x0, y0, x1, y1):\n        for dy in range(groesse):\n            for dx in range(groesse):\n                c = (x-off+dx, y-off+dy)\n                if 0 <= c[0] < breite and 0 <= c[1] < hoehe and c not in seen:\n                    seen.add(c); out.append(c)\n    return out\n', _R)

def test_zufall():
    r = random.Random(51)
    for _ in range(1500):
        p = [r.randint(-60, 60) for _ in range(4)]
        assert linie(*p) == _R["linie"](*p)
        b, h, g = r.randint(1, 40), r.randint(1, 40), r.randint(1, 9)
        assert pinselstrich(*p, b, h, groesse=g) == _R["pinselstrich"](*p, b, h, groesse=g)

def test_punkt_und_richtungen():
    assert linie(3, 3, 3, 3) == [(3, 3)]
    assert linie(5, 2, 0, 0)[0] == (5, 2) and linie(5, 2, 0, 0)[-1] == (0, 0)
    assert linie(0, 0, 0, -3) == [(0, 0), (0, -1), (0, -2), (0, -3)]
    assert pinselstrich(-5, -5, -1, -1, 3, 3) == []

@pytest.mark.parametrize("args", [(0, 0, 1.0, 1), (True, 0, 1, 1), (0, 0, 10001, 0), (0, 0, 0, -10001)])
def test_linie_fehler(args):
    with pytest.raises(ValueError):
        linie(*args)

@pytest.mark.parametrize("b,h,g", [(0, 5, 1), (5, 1001, 1), (5, 5, 0), (5, 5, 10), (5.0, 5, 1), (5, 5, True)])
def test_pinsel_fehler(b, h, g):
    with pytest.raises(ValueError):
        pinselstrich(0, 0, 1, 1, b, h, groesse=g)
