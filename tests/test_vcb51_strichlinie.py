from src.core.engine.zeichen_linie import linie, pinselstrich

def test_linie_und_pinsel():
    assert linie(0, 0, 5, 2) == [(0, 0), (1, 0), (2, 1), (3, 1), (4, 2), (5, 2)]
    assert pinselstrich(0, 0, 3, 1, 4, 4, groesse=2) == [(0, 0), (1, 0), (0, 1), (1, 1), (2, 0), (2, 1), (3, 1), (2, 2), (3, 2)]
