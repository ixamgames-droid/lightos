import pytest
from src.core.stage.kippachse import winkel_zu_dmx, dmx_zu_winkel

def test_beispiele():
    assert winkel_zu_dmx(0, -45, 45) == (128, 0)
    assert winkel_zu_dmx(45, -45, 45, invertiert=True) == (0, 0)
    assert winkel_zu_dmx(50, -45, 45, rand_grad=5) == (241, 198)
    assert dmx_zu_winkel(128, 0, -45, 45) == pytest.approx(0.0006866559853477838)
