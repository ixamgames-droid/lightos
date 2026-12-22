from src.core.engine.medien_ausschnitt import pixel_rechteck

def test_ganz_und_mitte():
    assert pixel_rechteck(100, 50) == (0, 0, 100, 50)
    assert pixel_rechteck(100, 50, 0.25, 0.5, 0.5, 0.5) == (25, 25, 50, 25)
