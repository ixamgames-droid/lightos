import math, random
import pytest
from src.core.strobe import strobe_takt_ms

def _ref(z, b=None, basis=50, anteil=0.33, h=0.15, deckel=1000):
    if not math.isfinite(z) or z < 0: z = 0
    ziel = min(deckel, max(basis, math.ceil(z / anteil)))
    if b is None or not math.isfinite(b) or b <= 0: return ziel
    return int(b) if abs(ziel - b) / b <= h else ziel

def test_zufall_gegen_referenz():
    r = random.Random(4711)
    for _ in range(3000):
        z = r.uniform(-5, 400); b = r.choice([None, r.uniform(1, 1200)])
        basis = r.randint(1, 120); anteil = r.uniform(0.05, 1.0)
        h = r.uniform(0, 0.5); deckel = r.randint(basis, 1500)
        erg = strobe_takt_ms(z, b, basis_ms=basis, anteil=anteil, hysterese=h, deckel_ms=deckel)
        assert erg == _ref(z, b, basis, anteil, h, deckel)
        assert type(erg) is int

def test_grenzen():
    assert strobe_takt_ms(float("nan")) == 50
    assert strobe_takt_ms(float("inf")) == 50
    assert strobe_takt_ms(-3) == 50
    assert strobe_takt_ms(5000) == 1000
    assert strobe_takt_ms(33, 100) == 100        # ziel 100 -> gleich
    assert strobe_takt_ms(38, 100) == 116        # ziel 116: 16 % > 15 %
    assert strobe_takt_ms(37.95, 100) == 100     # ziel 115: genau 15 % -> bleibt
    assert strobe_takt_ms(20, float("nan")) == 61
    assert strobe_takt_ms(20, 0) == 61
    assert strobe_takt_ms(20, 61.9) == 61

@pytest.mark.parametrize("kw", [dict(basis_ms=0), dict(anteil=1.5), dict(anteil=-0.1),
                                dict(hysterese=-0.01), dict(deckel_ms=10)])
def test_parameterfehler(kw):
    with pytest.raises(ValueError):
        strobe_takt_ms(10, **kw)
