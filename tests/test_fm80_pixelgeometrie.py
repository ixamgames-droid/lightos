from src.core.engine.pixel_geometrie import pixelabstand_mm, pixel_mitten_m

def test_beispiele():
    assert pixelabstand_mm(20, 40, 300, 500) == (15.0, 12.5)
    assert pixel_mitten_m(2, 2, 100, 50) == [(-0.025, 0.0125), (0.025, 0.0125), (-0.025, -0.0125), (0.025, -0.0125)]
