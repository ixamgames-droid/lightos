from src.core.stage.gleichlauf import gleichlauf

def test_beispiel():
    assert gleichlauf([4, 2, 0], 1, 1) == {"fahrzeit_s": 5.0, "geschw": [1.0, 0.438447187, 0.0]}
