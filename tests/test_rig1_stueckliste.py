from src.core.stage.traversen import stueckliste

def test_zwei_strecken():
    s = stueckliste([6.0, 2.0], kg_je_m=5.0)
    assert s["stuecke"] == {2.0: 2, 4.0: 1}
    assert s["stoesse"] == 1 and s["verbinder"] == 1
    assert s["meter"] == 8.0 and s["gewicht_kg"] == 40.0
