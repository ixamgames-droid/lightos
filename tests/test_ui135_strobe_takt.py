import pytest
from src.core.strobe import strobe_takt_ms

def test_grundfall():
    assert strobe_takt_ms(10) == 50          # 10/0.33=30.3 -> ceil 31 < 50
    assert strobe_takt_ms(37) == 113         # 37/0.33=112.1 -> 113

def test_hysterese_haelt():
    assert strobe_takt_ms(37, 110) == 110    # 113 vs 110: 2.7 % <= 15 %

def test_ungueltig():
    with pytest.raises(ValueError):
        strobe_takt_ms(10, anteil=0)
