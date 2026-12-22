import math, random, json
import pytest
from src.core.engine.medien_kamerafahrt import ausschnitt_bei

_R = {}
exec('import math\ndef _r(q, n):\n    q = tuple(q)\n    if len(q) != 4: raise ValueError(n)\n    for v in q:\n        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v): raise ValueError(n)\n    if q[2] <= 0 or q[3] <= 0: raise ValueError(n)\n    return q\ndef ausschnitt_bei(start, ende, t, dauer_s, *, kurve="linear", schleife=False):\n    a = _r(start, "start"); b = _r(ende, "ende")\n    if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t): raise ValueError("t")\n    if isinstance(dauer_s, bool) or not isinstance(dauer_s, (int, float)) or not math.isfinite(dauer_s) or not 0 < dauer_s <= 3600: raise ValueError("dauer_s")\n    if kurve not in ("linear", "weich"): raise ValueError("kurve")\n    s = t/dauer_s\n    s = s % 1.0 if schleife else min(1.0, max(0.0, s))\n    k = s if kurve == "linear" else s*s*(3-2*s)\n    return tuple(round(x + (y-x)*k, 6) for x, y in zip(a, b))\n', _R)

def test_zufall():
    r = random.Random(84)
    for _ in range(3000):
        a = (r.uniform(-1, 1), r.uniform(-1, 1), r.uniform(0.01, 2), r.uniform(0.01, 2)); b = (r.uniform(-1, 1), r.uniform(-1, 1), r.uniform(0.01, 2), r.uniform(0.01, 2))
        t = r.uniform(-20, 60); d = r.uniform(0.1, 30); k = r.choice(["linear", "weich"]); s = r.random() < 0.5
        assert ausschnitt_bei(a, b, t, d, kurve=k, schleife=s) == _R["ausschnitt_bei"](a, b, t, d, kurve=k, schleife=s)

def test_schleife_und_enden():
    assert ausschnitt_bei((0, 0, 1, 1), (1, 1, 1, 1), 12, 10, schleife=True) == (0.2, 0.2, 1.0, 1.0)
    assert ausschnitt_bei([0, 0, 1, 1], [1, 1, 1, 1], -3, 10) == (0.0, 0.0, 1.0, 1.0)
    assert ausschnitt_bei((0, 0, 1, 1), (1, 1, 2, 2), 99, 10, kurve="weich") == (1.0, 1.0, 2.0, 2.0)

@pytest.mark.parametrize("args,kw", [(((0, 0, 1), (0, 0, 1, 1), 0, 1), {}), (((0, 0, 0, 1), (0, 0, 1, 1), 0, 1), {}),
                                     (((0, 0, 1, 1), (0, 0, 1, -1), 0, 1), {}), (((0, 0, 1, 1), (0, 0, 1, 1), float("nan"), 1), {}),
                                     (((0, 0, 1, 1), (0, 0, 1, 1), 0, 0), {}), (((0, 0, 1, 1), (0, 0, 1, 1), 0, 3601), {}),
                                     (((0, 0, 1, 1), (0, 0, 1, 1), 0, 1), {"kurve": "sinus"}), (((True, 0, 1, 1), (0, 0, 1, 1), 0, 1), {})])
def test_fehler(args, kw):
    with pytest.raises(ValueError):
        ausschnitt_bei(*args, **kw)
