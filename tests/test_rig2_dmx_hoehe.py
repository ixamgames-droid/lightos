from src.core.stage.hubprofil import hoehe_zu_dmx, dmx_zu_hoehe

def test_enden():
    assert hoehe_zu_dmx(0.0, 0.0, 10.0) == (0, 0)
    assert hoehe_zu_dmx(10.0, 0.0, 10.0) == (255, 255)
    assert dmx_zu_hoehe(255, 255, 0.0, 10.0) == 10.0
