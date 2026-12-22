import pytest
from src.core.stage.traversen import normstuecke

def test_einfach():
    assert normstuecke(6.0) == [4.0, 2.0]
    assert normstuecke(0.5) == [0.5]

def test_unmoeglich():
    with pytest.raises(ValueError):
        normstuecke(0.3)
