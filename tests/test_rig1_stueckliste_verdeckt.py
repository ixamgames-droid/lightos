import random
import pytest
from src.core.stage import traversen as T

def test_gegen_normstuecke():
    r = random.Random(7)
    for _ in range(60):
        st = [round(r.choice([0.5, 1, 1.5, 2, 2.5, 3, 4]) * r.randint(1, 4), 2) for _ in range(r.randint(1, 6))]
        kg = round(r.uniform(0, 9), 2); v = r.randint(0, 4)
        s = T.stueckliste(st, kg_je_m=kg, verbinder_je_stoss=v)
        je = [T.normstuecke(x) for x in st]
        assert s["je_strecke"] == je
        zaehl = {}
        for z in je:
            for x in z: zaehl[x] = zaehl.get(x, 0) + 1
        assert s["stuecke"] == zaehl and list(s["stuecke"]) == sorted(zaehl)
        st_ = sum(len(z) - 1 for z in je)
        assert s["stoesse"] == st_ and s["verbinder"] == st_ * v
        m = sum(sum(z) for z in je)
        assert s["meter"] == round(m, 2) and s["gewicht_kg"] == round(m * kg, 1)
        assert set(s) == {"stuecke", "je_strecke", "stoesse", "verbinder", "meter", "gewicht_kg"}

def test_leer():
    assert T.stueckliste([]) == {"stuecke": {}, "je_strecke": [], "stoesse": 0,
                                "verbinder": 0, "meter": 0, "gewicht_kg": 0}

def test_fehler_nennt_strecke():
    with pytest.raises(ValueError, match="Strecke 3"):
        T.stueckliste([1.0, 2.0, 0.3])

@pytest.mark.parametrize("kw", [dict(kg_je_m=-1), dict(kg_je_m=float("nan")),
                                dict(verbinder_je_stoss=True), dict(verbinder_je_stoss=1.5),
                                dict(verbinder_je_stoss=-1)])
def test_parameter(kw):
    with pytest.raises(ValueError):
        T.stueckliste([2.0], **kw)

def test_deckel():
    with pytest.raises(ValueError):
        T.stueckliste([1.0] * 501)
    assert T.stueckliste([1.0] * 500)["stuecke"] == {1.0: 500}

def test_normstuecke_unveraendert_aufgerufen(monkeypatch):
    aufrufe = []
    echt = T.normstuecke
    monkeypatch.setattr(T, "normstuecke", lambda *a, **k: aufrufe.append(a) or echt(*a, **k))
    T.stueckliste([2.0, 3.0])
    assert len(aufrufe) == 2


# --- Regression Vorgaenger (test_rig1_normstuecke.py) ---
import pytest
from src.core.stage.traversen import normstuecke

def test_vorgaenger_rig1_normstuecke_einfach():
    assert normstuecke(6.0) == [4.0, 2.0]
    assert normstuecke(0.5) == [0.5]

def test_vorgaenger_rig1_normstuecke_unmoeglich():
    with pytest.raises(ValueError):
        normstuecke(0.3)
