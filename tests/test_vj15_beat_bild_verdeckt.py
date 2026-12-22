import math, random, json
import pytest
from src.core.vj.beat_bild import bild_fuer_beat, beats_fuer_bilder

_R = {}
exec('import math\ndef _z(v, n, hi):\n    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 < v <= hi: raise ValueError(n)\ndef bild_fuer_beat(beat, bpm, fps, bilder, *, schleife=True):\n    if isinstance(beat, bool) or not isinstance(beat, (int, float)) or not math.isfinite(beat): raise ValueError("beat")\n    _z(bpm, "bpm", 999); _z(fps, "fps", 240)\n    if isinstance(bilder, bool) or not isinstance(bilder, int) or not 1 <= bilder <= 1_000_000: raise ValueError("bilder")\n    i = math.floor(beat*60/bpm*fps + 1e-9)\n    return i % bilder if schleife else min(bilder-1, max(0, i))\ndef beats_fuer_bilder(bilder, bpm, fps):\n    _z(bpm, "bpm", 999); _z(fps, "fps", 240)\n    if isinstance(bilder, bool) or not isinstance(bilder, int) or not 1 <= bilder <= 1_000_000: raise ValueError("bilder")\n    return round(bilder/fps*bpm/60, 6)\n', _R)

def test_zufall():
    r = random.Random(15)
    for _ in range(5000):
        b = round(r.uniform(-50, 500), 4); bpm = round(r.uniform(40, 220), 2); fps = r.choice([24, 25, 29.97, 30, 50, 60, 120])
        n = r.randint(1, 5000); s = r.random() < 0.5
        assert bild_fuer_beat(b, bpm, fps, n, schleife=s) == _R["bild_fuer_beat"](b, bpm, fps, n, schleife=s)
        assert beats_fuer_bilder(n, bpm, fps) == _R["beats_fuer_bilder"](n, bpm, fps)

def test_genaue_grenze():
    # 0.5 Beat bei 120 BPM = 0.25 s = genau Bild 6 bei 24 fps (Rundungsreserve 1e-9)
    assert bild_fuer_beat(0.5, 120, 24, 1000) == 6
    assert bild_fuer_beat(0.1, 60, 30, 10) == 3
    # 6.9 * 60 / 90 * 25 = 114.99999999999999 -> Bild 115 (Reserve 1e-9 noetig)
    assert bild_fuer_beat(6.9, 90, 25, 1000) == 115 and bild_fuer_beat(4.1, 90, 30, 1000) == 82

@pytest.mark.parametrize("args", [(float("nan"), 120, 30, 10), (True, 120, 30, 10), (1, 0, 30, 10), (1, 1000, 30, 10), (1, 120, 0, 10),
                                  (1, 120, 241, 10), (1, 120, 30, 0), (1, 120, 30, 10.0), (1, 120, 30, 1_000_001)])
def test_fehler(args):
    with pytest.raises(ValueError):
        bild_fuer_beat(*args)
