import math, random, json
import pytest
from src.core.stage.gleichlauf import gleichlauf

_R = {}
exec('import math\ndef gleichlauf(strecken_m, v_max, a_max):\n    s = list(strecken_m)\n    if not 1 <= len(s) <= 32: raise ValueError("Anzahl")\n    for d in s:\n        if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d) or not 0 <= d <= 100: raise ValueError("strecke")\n    for v, n, hi in ((v_max,"v_max",10),(a_max,"a_max",20)):\n        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 < v <= hi: raise ValueError(n)\n    def T(d):\n        if d == 0: return 0.0\n        return d/v_max + v_max/a_max if d >= v_max**2/a_max else 2*math.sqrt(d/a_max)\n    Tg = max(T(d) for d in s); a = a_max; out = []\n    for d in s:\n        if d == 0: out.append(0.0); continue\n        v = (a*Tg - math.sqrt(max(0.0, a*a*Tg*Tg - 4*a*d)))/2\n        out.append(round(min(v, v_max), 9))\n    return {"fahrzeit_s": round(Tg, 9), "geschw": out}\n', _R)

def test_zufall():
    r = random.Random(22)
    for _ in range(2000):
        s = [round(r.uniform(0, 30), 3) if r.random() > 0.1 else 0 for _ in range(r.randint(1, 8))]
        v, a = round(r.uniform(0.05, 10), 3), round(r.uniform(0.05, 20), 3)
        erg = gleichlauf(s, v, a); ref = _R["gleichlauf"](s, v, a)
        assert erg["fahrzeit_s"] == pytest.approx(ref["fahrzeit_s"], abs=1e-8)
        assert erg["geschw"] == pytest.approx(ref["geschw"], abs=1e-8)

def test_dreieck_und_null():
    e = gleichlauf([1, 0.25], 5, 1)
    assert e["fahrzeit_s"] == pytest.approx(2.0) and e["geschw"] == pytest.approx([1.0, 0.133974596], abs=1e-8)
    assert gleichlauf([0, 0], 1, 1) == {"fahrzeit_s": 0.0, "geschw": [0.0, 0.0]}

@pytest.mark.parametrize("args", [([], 1, 1), ([1] * 33, 1, 1), ([-1], 1, 1), ([101], 1, 1), ([True], 1, 1), ([float("nan")], 1, 1),
                                  ([1], 0, 1), ([1], 10.5, 1), ([1], 1, 0), ([1], 1, 21)])
def test_fehler(args):
    with pytest.raises(ValueError):
        gleichlauf(*args)
