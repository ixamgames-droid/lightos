import math, random
import pytest
from src.core.engine.farbkorrektur import korrigieren

def _ref(px, h, k, s, g):
    out = []
    for r, gg, b in px:
        x = [r / 255, gg / 255, b / 255]
        l = 0.299 * x[0] + 0.587 * x[1] + 0.114 * x[2]
        x = [l + (v - l) * s for v in x]
        x = [(v - 0.5) * k + 0.5 for v in x]
        x = [min(1.0, max(0.0, v * h)) for v in x]
        x = [v ** (1 / g) for v in x]
        out.append(tuple(int(round(v * 255)) for v in x))
    return out

def test_zufall():
    r = random.Random(77)
    for _ in range(300):
        px = [tuple(r.randint(0, 255) for _ in range(3)) for _ in range(r.randint(1, 12))]
        h = round(r.uniform(0, 4), 3); k = round(r.uniform(0, 4), 3); s = round(r.uniform(0, 4), 3); g = round(r.uniform(0.1, 10), 3)
        assert korrigieren(px, helligkeit=h, kontrast=k, saettigung=s, gamma=g) == _ref(px, h, k, s, g)

def test_typen_und_neue_liste():
    px = [(1, 2, 3)]; out = korrigieren(px)
    assert out == px and out is not px and all(type(v) is int for t in korrigieren(px, gamma=2.0) for v in t)
    assert korrigieren([[9, 8, 7]]) == [(9, 8, 7)]

def test_grenzwerte_erlaubt():
    assert korrigieren([(100, 100, 100)], helligkeit=0) == [(0, 0, 0)]
    assert korrigieren([(100, 100, 100)], helligkeit=4, kontrast=4, saettigung=4, gamma=10)
    assert korrigieren([(100, 100, 100)], gamma=0.1)

@pytest.mark.parametrize("kw", [dict(helligkeit=-0.01), dict(kontrast=4.01), dict(saettigung=float("nan")),
                                dict(gamma=0.09), dict(gamma=float("inf")), dict(helligkeit=10)])
def test_parameter(kw):
    with pytest.raises(ValueError):
        korrigieren([(1, 2, 3)], **kw)

@pytest.mark.parametrize("px,idx", [([(1, 2, 3), (1, 2)], 1), ([(0, 0, 256)], 0), ([(1, 2, 3)] * 7 + [(True, 0, 0)], 7),
                                    ([(1, 2, 3.5)], 0), ([(1, -1, 3)], 0), ([(1, 2, 3, 4)], 0)])
def test_pixel_fehler(px, idx):
    with pytest.raises(ValueError, match=f"Pixel {idx}"):
        korrigieren(px)

def test_leer():
    assert korrigieren([]) == []
