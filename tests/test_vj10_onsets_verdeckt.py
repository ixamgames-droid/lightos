import math, random
import numpy as np
import pytest
from src.core.audio.onsets import onsets_sekunden, onsets_als_beats

def test_zufaellige_klicks_werden_gefunden():
    r = random.Random(31)
    for _ in range(15):
        rate = r.choice([8000, 11025, 16000]); dauer = r.uniform(3, 6)
        s = np.array([r.uniform(-0.01, 0.01) for _ in range(int(rate * dauer))])
        zeiten = sorted(r.sample([round(x * 0.37 + 0.3, 3) for x in range(int((dauer - 0.6) / 0.37))], 4))
        for t in zeiten:
            i = int(t * rate); s[i:i + rate // 20] += r.uniform(0.5, 1.0) * np.sin(np.arange(rate // 20) * 0.3)
        z = onsets_sekunden(s, rate, fenster=512, schritt=256)
        assert len(z) == len(zeiten), (z, zeiten)
        for a, b in zip(z, zeiten):
            assert abs(a - b) < 512 / rate + 0.02

def test_mindestabstand():
    rate = 8000; s = np.zeros(rate) + 0.001
    for t in (0.20, 0.25, 0.60):
        i = int(t * rate); s[i:i + 200] = 0.9; s[i + 200:i + 260] = 0.0
    z = onsets_sekunden(s, rate, fenster=128, schritt=64, mindestabstand_s=0.1)
    assert len(z) == 2 and z[0] < 0.23 and abs(z[1] - 0.6) < 0.03

def test_leer_kurz_still():
    assert onsets_sekunden([], 8000) == []
    assert onsets_sekunden([0.5] * 100, 8000) == []
    assert onsets_sekunden(np.zeros(9000), 8000) == []
    assert onsets_sekunden([0.3] * 9000, 8000) == []

def test_nan_wie_null():
    rate = 8000; s = np.zeros(rate) + 0.001; s[4000:4400] = 0.9; s[100] = np.nan; s[200] = np.inf
    z = onsets_sekunden(s, rate, fenster=256, schritt=128)
    assert len(z) == 1 and abs(z[0] - 0.5) < 0.04

def test_liste_wie_array():
    rate = 8000; s = np.zeros(rate) + 0.001; s[3000:3300] = 0.8
    assert onsets_sekunden(list(s), rate, fenster=256, schritt=128) == onsets_sekunden(s, rate, fenster=256, schritt=128)

@pytest.mark.parametrize("kw", [dict(rate=0), dict(fenster=1), dict(schritt=0), dict(schritt=2048),
                                dict(anteil=0), dict(anteil=1.5), dict(mindestabstand_s=-1)])
def test_parameter(kw):
    args = dict(rate=8000); args.update(kw); rate = args.pop("rate")
    with pytest.raises(ValueError):
        onsets_sekunden(np.zeros(5000), rate, **args)

def test_zwei_d():
    with pytest.raises(ValueError):
        onsets_sekunden(np.zeros((100, 2)), 8000)

def test_beats_regeln():
    assert onsets_als_beats([1.0, 1.5, 0.25, float("nan"), 3.0], 90, beat0_s=0.5) == [0.75, 1.5, 3.75]
    assert onsets_als_beats([], 120) == []
    assert onsets_als_beats([1/3], 100) == [round(1/3 * 100 / 60, 6)]
    for bpm in (0, -5, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            onsets_als_beats([1.0], bpm)
    with pytest.raises(ValueError):
        onsets_als_beats([1.0], 120, beat0_s=float("nan"))

def test_rauschgrenze_und_leiser_einsatz():
    # langes konstantes Signal: nur Rechenrauschen, kein Onset
    assert onsets_sekunden(np.full(48000 * 3, 0.7), 48000) == []
    # sehr leiser, aber echter Einsatz wird trotzdem gefunden
    rate = 8000; s = np.full(rate, 0.0001); s[6000:6400] = 0.002
    z = onsets_sekunden(s, rate, fenster=256, schritt=128)
    assert len(z) == 1 and abs(z[0] - 0.75) < 0.04
