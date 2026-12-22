from src.core.engine.medien_kamerafahrt import ausschnitt_bei

def test_beispiele():
    assert ausschnitt_bei((0, 0, 1, 1), (0.5, 0.5, 0.5, 0.5), 5, 10) == (0.25, 0.25, 0.75, 0.75)
    assert ausschnitt_bei((0, 0, 1, 1), (0.5, 0.5, 0.5, 0.5), 2.5, 10, kurve="weich") == (0.078125, 0.078125, 0.921875, 0.921875)
