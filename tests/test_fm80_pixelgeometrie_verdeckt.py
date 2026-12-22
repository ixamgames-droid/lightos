import math, random, json
import pytest
from src.core.engine.pixel_geometrie import pixelabstand_mm, pixel_mitten_m

_R = {}
exec('import math\ndef _pruef(bp, hp, bm, hm):\n    for v, n in ((bp,"breite_px"),(hp,"hoehe_px")):\n        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 1000: raise ValueError(n)\n    if bp*hp > 100000: raise ValueError("zu viele Pixel")\n    for v, n in ((bm,"breite_mm"),(hm,"hoehe_mm")):\n        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 < v <= 20000: raise ValueError(n)\ndef pixelabstand_mm(breite_px, hoehe_px, breite_mm, hoehe_mm):\n    _pruef(breite_px, hoehe_px, breite_mm, hoehe_mm)\n    return (round(breite_mm/breite_px, 3), round(hoehe_mm/hoehe_px, 3))\ndef pixel_mitten_m(breite_px, hoehe_px, breite_mm, hoehe_mm):\n    _pruef(breite_px, hoehe_px, breite_mm, hoehe_mm)\n    ax = breite_mm/breite_px; ay = hoehe_mm/hoehe_px; out = []\n    for r in range(hoehe_px):\n        for c in range(breite_px):\n            out.append((round(((c+0.5)*ax - breite_mm/2)/1000, 6), round((hoehe_mm/2 - (r+0.5)*ay)/1000, 6)))\n    return out\n', _R)

def test_zufall():
    r = random.Random(80)
    for _ in range(400):
        a = (r.randint(1, 60), r.randint(1, 60), round(r.uniform(1, 5000), 2), round(r.uniform(1, 5000), 2))
        assert pixelabstand_mm(*a) == _R["pixelabstand_mm"](*a)
        assert pixel_mitten_m(*a) == _R["pixel_mitten_m"](*a)

def test_symmetrie():
    m = pixel_mitten_m(5, 3, 500, 300)
    assert len(m) == 15 and m[7] == (0.0, 0.0) and m[0] == (-0.2, 0.1)

@pytest.mark.parametrize("a", [(0, 1, 1, 1), (1001, 1, 1, 1), (400, 400, 1, 1), (2.0, 2, 1, 1), (True, 2, 1, 1),
                               (2, 2, 0, 1), (2, 2, 1, 20001), (2, 2, float("nan"), 1), (2, 2, 1, True)])
def test_fehler(a):
    with pytest.raises(ValueError):
        pixelabstand_mm(*a)
    with pytest.raises(ValueError):
        pixel_mitten_m(*a)
