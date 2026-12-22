import pytest
from src.core.stage.hubprofil import fahrzeit, position

def test_trapez():
    assert fahrzeit(0, 4, 1.0, 1.0) == pytest.approx(5.0)
    assert position(0, 4, 0.5, 1.0, 1.0) == pytest.approx(0.125)
    assert position(0, 4, 5.0, 1.0, 1.0) == 4
