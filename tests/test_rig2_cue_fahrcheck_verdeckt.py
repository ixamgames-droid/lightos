import math, random
import pytest
from src.core.stage.hubprofil import fahrt_pruefen, fahrzeit

def test_zufall():
    r = random.Random(12)
    for _ in range(2000):
        s, z = round(r.uniform(-10, 10), 2), round(r.uniform(-10, 10), 2); v, a = round(r.uniform(0.1, 5), 2), round(r.uniform(0.1, 5), 2)
        c = round(r.uniform(0, 30), 2); T = fahrzeit(s, z, v, a); ok = T <= c + 1e-9
        assert fahrt_pruefen(s, z, c, v, a) == {"ok": ok, "noetig_s": round(T, 3),
                                               "text": "" if ok else f"Fahrt braucht mindestens {T:.1f} s, Cue hat {c:.1f} s"}

def test_genau_gleich_und_stillstand():
    assert fahrt_pruefen(0, 4, 5.0, 1, 1)["ok"] is True
    assert fahrt_pruefen(2, 2, 0, 1, 1) == {"ok": True, "noetig_s": 0.0, "text": ""}

@pytest.mark.parametrize("args", [(0, 1, -0.1, 1, 1), (0, 1, float("nan"), 1, 1), (0, 1, True, 1, 1), (0, 1, 2, 0, 1), (0, 200, 2, 1, 1)])
def test_fehler(args):
    with pytest.raises(ValueError):
        fahrt_pruefen(*args)


# --- Regression Vorgaenger (test_rig2_hubprofil.py) ---
import pytest
from src.core.stage.hubprofil import fahrzeit, position

def test_vorgaenger_rig2_hubprofil_trapez():
    assert fahrzeit(0, 4, 1.0, 1.0) == pytest.approx(5.0)
    assert position(0, 4, 0.5, 1.0, 1.0) == pytest.approx(0.125)
    assert position(0, 4, 5.0, 1.0, 1.0) == 4


# --- Regression Vorgaenger (test_rig2_dmx_hoehe.py) ---
from src.core.stage.hubprofil import hoehe_zu_dmx, dmx_zu_hoehe

def test_vorgaenger_rig2_dmx_hoehe_enden():
    assert hoehe_zu_dmx(0.0, 0.0, 10.0) == (0, 0)
    assert hoehe_zu_dmx(10.0, 0.0, 10.0) == (255, 255)
    assert dmx_zu_hoehe(255, 255, 0.0, 10.0) == 10.0
