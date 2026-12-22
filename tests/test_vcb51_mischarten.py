from src.core.engine.zeichen_misch import MISCHARTEN, mischen, mischen_rgb

def test_beispiele():
    assert [mischen(100, 200, 0.5, a) for a in MISCHARTEN] == [150, 178, 89, 150, 100, 100]
    assert mischen_rgb((10, 20, 30), (200, 100, 0), 1.0, "aufhellen") == (200, 100, 30)
