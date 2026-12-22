from src.core.stage.traversen_last import belastung_pruefen
TAB = [(2.0, 1000.0), (4.0, 600.0), (6.0, 300.0)]

def test_interpolation():
    r = belastung_pruefen(3.0, 400.0, TAB)
    assert r == {"zulaessig_kg": 800.0, "auslastung": 0.5, "stufe": "ok", "ausserhalb": False}
