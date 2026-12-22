import math, random
import pytest
from src.core.stage.hubprofil import fahrzeit, position

def _ref(s0, z, t, v, a):
    d = abs(z - s0); r = 1 if z >= s0 else -1
    if d == 0: return 0.0, s0
    if d >= v * v / a:
        T = d / v + v / a; ta = v / a
        if t <= 0: return T, s0
        if t >= T: return T, z
        if t < ta: s = a * t * t / 2
        elif t <= T - ta: s = v * v / (2 * a) + v * (t - ta)
        else: s = d - a * (T - t) ** 2 / 2
    else:
        T = 2 * math.sqrt(d / a)
        if t <= 0: return T, s0
        if t >= T: return T, z
        s = a * t * t / 2 if t <= T / 2 else d - a * (T - t) ** 2 / 2
    return T, s0 + r * s

def test_zufall():
    rnd = random.Random(42)
    for _ in range(3000):
        s0, z = rnd.uniform(-20, 20), rnd.uniform(-20, 20); v, a = rnd.uniform(0.05, 10), rnd.uniform(0.05, 20)
        T, _ = _ref(s0, z, 0, v, a)
        assert fahrzeit(s0, z, v, a) == pytest.approx(T, rel=1e-9, abs=1e-12)
        t = rnd.uniform(-1, T * 1.2 + 0.1)
        assert position(s0, z, t, v, a) == pytest.approx(_ref(s0, z, t, v, a)[1], rel=1e-9, abs=1e-9)

def test_ende_genau_und_monoton():
    rnd = random.Random(1)
    for _ in range(50):
        s0, z = rnd.uniform(-5, 5), rnd.uniform(-5, 5); v, a = rnd.uniform(0.1, 3), rnd.uniform(0.1, 5)
        T = fahrzeit(s0, z, v, a)
        assert position(s0, z, T, v, a) == z and position(s0, z, T + 7, v, a) == z
        werte = [position(s0, z, T * i / 200, v, a) for i in range(201)]
        paare = list(zip(werte, werte[1:]))
        assert all((b - a_) * (z - s0) >= -1e-12 for a_, b in paare)
        assert all(min(s0, z) - 1e-9 <= w <= max(s0, z) + 1e-9 for w in werte)

def test_stillstand():
    assert fahrzeit(2.0, 2.0, 1, 1) == 0.0 and position(2.0, 2.0, 3.0, 1, 1) == 2.0

def test_dreieck():
    assert fahrzeit(0, 1, 5, 1) == pytest.approx(2.0)
    assert position(0, -1, 1.0, 5, 1) == pytest.approx(-0.5)

@pytest.mark.parametrize("args", [(0, 1, 0, 1), (0, 1, 1, 0), (0, 1, -1, 1), (0, 1, 10.5, 1), (0, 1, 1, 21),
                                  (0, 101, 1, 1), (-101, 0, 1, 1), (float("nan"), 1, 1, 1), (0, float("inf"), 1, 1)])
def test_fehler(args):
    with pytest.raises(ValueError):
        fahrzeit(*args)
    with pytest.raises(ValueError):
        position(args[0], args[1], 0.5, args[2], args[3])

def test_t_nicht_endlich():
    with pytest.raises(ValueError):
        position(0, 1, float("nan"), 1, 1)
