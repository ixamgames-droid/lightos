from src.core.engine.farbkorrektur import korrigieren

def test_neutral_und_dunkler():
    px = [(10, 200, 30), (255, 255, 255)]
    assert korrigieren(px) == px
    assert korrigieren(px, helligkeit=0.5) == [(5, 100, 15), (128, 128, 128)]

def test_grau():
    assert korrigieren([(200, 50, 100)], saettigung=0.0) == [(101, 101, 101)]
