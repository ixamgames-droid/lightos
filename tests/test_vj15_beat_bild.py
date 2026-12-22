from src.core.vj.beat_bild import bild_fuer_beat, beats_fuer_bilder

def test_beispiele():
    assert bild_fuer_beat(4, 120, 30, 100) == 60
    assert bild_fuer_beat(-1, 120, 30, 100) == 85
    assert bild_fuer_beat(100, 120, 30, 100, schleife=False) == 99
    assert beats_fuer_bilder(60, 120, 30) == 4.0
