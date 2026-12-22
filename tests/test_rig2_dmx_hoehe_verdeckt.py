import random
import pytest
from src.core.stage.hubprofil import hoehe_zu_dmx, dmx_zu_hoehe

def test_zufall_und_rundreise():
    r = random.Random(8)
    for _ in range(3000):
        lo = r.uniform(-20, 20); hi = lo + r.uniform(0.01, 80); h = r.uniform(lo - 5, hi + 5)
        g, f = hoehe_zu_dmx(h, lo, hi)
        hc = min(hi, max(lo, h)); w = round((hc - lo) / (hi - lo) * 65535)
        assert (g, f) == (w // 256, w % 256) and type(g) is int and type(f) is int
        assert abs(dmx_zu_hoehe(g, f, lo, hi) - hc) <= (hi - lo) / 65535 + 1e-12

def test_mitte():
    assert hoehe_zu_dmx(5.0, 0.0, 10.0) == (128, 0)
    assert dmx_zu_hoehe(128, 0, 0.0, 10.0) == pytest.approx(5.000076295109483)

@pytest.mark.parametrize("args", [(1.0, 5.0, 5.0), (1.0, 6.0, 5.0), (1.0, 0.0, 101.0), (float("nan"), 0.0, 1.0),
                                  (1.0, float("-inf"), 1.0)])
def test_hoehe_fehler(args):
    with pytest.raises(ValueError):
        hoehe_zu_dmx(*args)

@pytest.mark.parametrize("g,f", [(256, 0), (-1, 0), (0, 256), (True, 0), (1.0, 0), (0, None)])
def test_dmx_fehler(g, f):
    with pytest.raises(ValueError):
        dmx_zu_hoehe(g, f, 0.0, 1.0)


# --- Regression Vorgaenger (test_rig2_hubprofil.py) ---
import pytest
from src.core.stage.hubprofil import fahrzeit, position

def test_vorgaenger_rig2_hubprofil_trapez():
    assert fahrzeit(0, 4, 1.0, 1.0) == pytest.approx(5.0)
    assert position(0, 4, 0.5, 1.0, 1.0) == pytest.approx(0.125)
    assert position(0, 4, 5.0, 1.0, 1.0) == 4
