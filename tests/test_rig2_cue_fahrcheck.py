from src.core.stage.hubprofil import fahrt_pruefen

def test_beispiele():
    assert fahrt_pruefen(0, 4, 5, 1, 1) == {"ok": True, "noetig_s": 5.0, "text": ""}
    assert fahrt_pruefen(0, 4, 3, 1, 1) == {"ok": False, "noetig_s": 5.0, "text": "Fahrt braucht mindestens 5.0 s, Cue hat 3.0 s"}
