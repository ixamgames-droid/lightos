import math, random, json
import pytest
from src.core.stage.kippachse import winkel_zu_dmx, dmx_zu_winkel

_R = {}
exec('import math\ndef _f(v, n):\n    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v): raise ValueError(n)\n    return float(v)\ndef _bereich(mn, mx):\n    mn = _f(mn, "min_grad"); mx = _f(mx, "max_grad")\n    if mn >= mx or mx-mn > 360: raise ValueError("bereich")\n    return mn, mx\ndef winkel_zu_dmx(winkel, min_grad, max_grad, *, invertiert=False, rand_grad=0.0):\n    mn, mx = _bereich(min_grad, max_grad); w = _f(winkel, "winkel"); r = _f(rand_grad, "rand_grad")\n    if r < 0 or 2*r >= mx-mn: raise ValueError("rand")\n    w = min(mx-r, max(mn+r, w)); a = (w-mn)/(mx-mn)\n    if invertiert: a = 1-a\n    return divmod(round(a*65535), 256)\ndef dmx_zu_winkel(grob, fein, min_grad, max_grad, *, invertiert=False):\n    mn, mx = _bereich(min_grad, max_grad)\n    for v in (grob, fein):\n        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 255: raise ValueError("dmx")\n    a = (grob*256+fein)/65535\n    if invertiert: a = 1-a\n    return mn + a*(mx-mn)\n', _R)

def test_zufall():
    r = random.Random(3)
    for _ in range(3000):
        mn = r.uniform(-180, 90); mx = mn + r.uniform(1, 270); rand = r.choice([0.0, r.uniform(0, (mx - mn) / 2.1)])
        inv = r.random() < 0.5; w = r.uniform(mn - 30, mx + 30)
        g = winkel_zu_dmx(w, mn, mx, invertiert=inv, rand_grad=rand)
        assert g == _R["winkel_zu_dmx"](w, mn, mx, invertiert=inv, rand_grad=rand) and all(type(v) is int for v in g)
        gg, ff = r.randint(0, 255), r.randint(0, 255)
        assert dmx_zu_winkel(gg, ff, mn, mx, invertiert=inv) == pytest.approx(_R["dmx_zu_winkel"](gg, ff, mn, mx, invertiert=inv), abs=1e-9)

@pytest.mark.parametrize("args,kw", [((0, 10, 10), {}), ((0, 10, 5), {}), ((0, 0, 361), {}), ((0, 0, 10), {"rand_grad": 5}),
                                     ((0, 0, 10), {"rand_grad": -1}), ((float("nan"), 0, 10), {}), ((True, 0, 10), {}),
                                     ((0, 0, float("inf")), {})])
def test_fehler(args, kw):
    with pytest.raises(ValueError):
        winkel_zu_dmx(*args, **kw)

@pytest.mark.parametrize("g,f", [(256, 0), (-1, 0), (0, 1.0), (False, 0)])
def test_dmx_fehler(g, f):
    with pytest.raises(ValueError):
        dmx_zu_winkel(g, f, 0, 90)
