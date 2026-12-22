import math, random
import pytest
from src.core.engine.medien_ausschnitt import pixel_rechteck

def _ref(B, H, x, y, w, h):
    x0, y0, x1, y1 = max(0, x), max(0, y), min(1, x + w), min(1, y + h)
    l, o, r, u = math.floor(x0 * B), math.floor(y0 * H), math.ceil(x1 * B), math.ceil(y1 * H)
    if r - l < 1:
        r = l + 1
        if r > B: l, r = B - 1, B
    if u - o < 1:
        u = o + 1
        if u > H: o, u = H - 1, H
    return (l, o, r - l, u - o)

def test_zufall():
    rnd = random.Random(5)
    n = 0
    while n < 2000:
        B, H = rnd.randint(1, 400), rnd.randint(1, 300)
        x, y = rnd.uniform(-0.3, 1.1), rnd.uniform(-0.3, 1.1); w, h = rnd.uniform(0.0001, 1.4), rnd.uniform(0.0001, 1.4)
        if min(1, x + w) <= max(0, x) or min(1, y + h) <= max(0, y):
            with pytest.raises(ValueError): pixel_rechteck(B, H, x, y, w, h)
            continue
        erg = pixel_rechteck(B, H, x, y, w, h)
        assert erg == _ref(B, H, x, y, w, h) and all(type(v) is int for v in erg)
        l, o, bw, bh = erg
        assert 0 <= l and 0 <= o and bw >= 1 and bh >= 1 and l + bw <= B and o + bh <= H
        n += 1

def test_winzig_am_rand():
    assert pixel_rechteck(10, 10, 0.9999, 0.9999, 0.00001, 0.00001) == (9, 9, 1, 1)
    assert pixel_rechteck(1, 1, 0.5, 0.5, 0.1, 0.1) == (0, 0, 1, 1)

@pytest.mark.parametrize("args", [(0, 10), (10, 0), (7681, 10), (10, 4321), (True, 10), (10.0, 10),
                                  (10, 10, float("nan")), (10, 10, 0, 0, 0, 1), (10, 10, 0, 0, 1, -1),
                                  (10, 10, 1.0, 0, 0.5, 0.5), (10, 10, -2, 0, 1, 1)])
def test_fehler(args):
    with pytest.raises(ValueError):
        pixel_rechteck(*args)
