from src.core.stage.traversen_last import punktlasten

def test_mittig():
    r = punktlasten(4.0, (0.0, 4.0), [(2.0, 20.0)])
    assert r == {"a_kg": 10.0, "b_kg": 10.0, "gesamt_kg": 20.0, "abheben": False}
