import itertools, math, random
import pytest
from src.core.stage.traversen import normstuecke, NORM_LAENGEN, MAX_STRECKE_M

def _ref(l, laengen, tol):
    lc, tc = round(l * 100), round(tol * 100)
    cm = sorted({round(x * 100): x for x in laengen}.items(), reverse=True)
    best = None
    for n in range(1, (lc + tc) // min(c for c, _ in cm) + 1):
        for combo in itertools.combinations_with_replacement(cm, n):
            s = sum(c for c, _ in combo)
            if abs(s - lc) <= tc:
                key = (abs(s - lc), [-c for c, _ in combo])
                if best is None or key < best[0]:
                    best = (key, [x for _, x in combo])
        if best: return sorted(best[1], reverse=True)
    raise AssertionError

def test_gegen_referenz():
    r = random.Random(99)
    for _ in range(120):
        l = round(r.uniform(0.4, 6.0), 2); tol = r.choice([0.0, 0.01, 0.05, 0.2])
        try: erwartet = _ref(l, NORM_LAENGEN, tol)
        except AssertionError: erwartet = None
        if erwartet is None:
            continue
        assert normstuecke(l, toleranz_m=tol) == erwartet, (l, tol)

def test_eigene_laengen_und_reihenfolge():
    assert normstuecke(3.0, laengen=(1.0, 1.5)) == [1.5, 1.5]
    assert normstuecke(4.42, laengen=(2.21, 1.0)) == [2.21, 2.21]
    assert normstuecke(1.0, laengen=(1.0, 1.0, 0.5)) == [1.0]
    assert normstuecke(4.0, laengen=(3.0, 2.0)) == [2.0, 2.0]      # gierig waere 3 + Rest
    assert normstuecke(6.0, laengen=(4.0, 3.0), toleranz_m=0.0) == [3.0, 3.0]

def test_toleranz_naeher_dran_gewinnt():
    assert normstuecke(2.98, toleranz_m=0.05) == [3.0]
    assert normstuecke(3.52, laengen=(1.0, 2.5, 3.0, 0.5), toleranz_m=0.05) == [3.0, 0.5]

@pytest.mark.parametrize("l", [0, -1, float("nan"), float("inf"), MAX_STRECKE_M + 0.5])
def test_ungueltig(l):
    with pytest.raises(ValueError):
        normstuecke(l)

def test_laengen_ungueltig():
    for laengen in [(), (1.0, 0.0), (float("nan"),)]:
        with pytest.raises(ValueError):
            normstuecke(2.0, laengen=laengen)
    with pytest.raises(ValueError):
        normstuecke(2.0, toleranz_m=-0.1)

def test_unmoeglich_meldet_deutsch():
    with pytest.raises(ValueError, match="nicht in Normlaengen"):
        normstuecke(1.23, toleranz_m=0.0)

def test_lange_strecke_schnell():
    import time
    t = time.perf_counter(); s = normstuecke(MAX_STRECKE_M)
    assert time.perf_counter() - t < 2.0
    assert s == [4.0] * 25
