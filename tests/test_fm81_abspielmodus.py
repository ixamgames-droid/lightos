from src.core.engine.medien_abspiel import MODI, bild_index

def test_modi():
    z = [0.1, 0.2, 0.1]
    assert [bild_index(z, t, m) for m in MODI for t in (0.05, 0.25, 0.45, 0.65)] == [0, 1, 0, 1, 2, 1, 2, 1, 0, 1, 2, 1, 0, 1, 2, 2]

def test_rueckwaerts_eigene_dauern():
    assert [bild_index([0.1, 0.3], t, "rueckwaerts") for t in (0.05, 0.15, 0.35)] == [1, 1, 0]
