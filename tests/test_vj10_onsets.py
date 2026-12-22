import numpy as np
from src.core.audio.onsets import onsets_sekunden, onsets_als_beats

def test_zwei_klicks():
    rate = 8000; s = np.zeros(rate * 2) + 0.001
    for t in (0.5, 1.25):
        i = int(t * rate); s[i:i + 400] = 0.9
    z = onsets_sekunden(s, rate, fenster=256, schritt=128)
    assert len(z) == 2
    assert abs(z[0] - 0.5) < 0.04 and abs(z[1] - 1.25) < 0.04

def test_beats():
    assert onsets_als_beats([0.5, 1.0, -1.0], 120) == [1.0, 2.0]
