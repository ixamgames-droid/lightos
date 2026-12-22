from src.core.stage.zug_auslastung import auslastung, auslastung_liste

def test_beispiele():
    assert auslastung(400, 500) == {"prozent": 80.0, "stufe": "gruen"}
    assert auslastung(400, 500, faktor=1.2) == {"prozent": 96.0, "stufe": "gelb"}
    assert auslastung(600, 500)["stufe"] == "rot"
    assert auslastung_liste([100, 450, -1], 500)["schlimmste"] == "abheben"
