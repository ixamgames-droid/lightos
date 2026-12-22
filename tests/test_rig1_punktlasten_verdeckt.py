import random
import pytest
from src.core.stage.traversen_last import punktlasten

def test_gleichgewicht_zufall():
    r = random.Random(12)
    for _ in range(400):
        L = round(r.uniform(0.5, 20), 2)
        a = round(r.uniform(0, L * 0.6), 2); b = round(r.uniform(a + 0.01, L), 2)
        if b > L: b = L
        lasten = [(round(r.uniform(0, L), 2), round(r.uniform(0, 80), 1)) for _ in range(r.randint(0, 7))]
        kg = r.choice([0.0, 3.5, 7.2])
        erg = punktlasten(L, (a, b), lasten, kg_je_m=kg)
        alle = lasten + [(L / 2, kg * L)]
        G = sum(k for _, k in alle)
        Fb = sum(k * (x - a) for x, k in alle) / (b - a); Fa = G - Fb
        assert erg == {"a_kg": round(Fa, 2), "b_kg": round(Fb, 2), "gesamt_kg": round(G, 2),
                       "abheben": Fa < -1e-9 or Fb < -1e-9}

def test_kragarm_hebt_ab():
    e = punktlasten(6.0, (0.0, 3.0), [(6.0, 30.0)])
    assert e["abheben"] is True and e["a_kg"] == -30.0 and e["b_kg"] == 60.0

def test_eigengewicht_allein():
    assert punktlasten(5.0, (1.0, 4.0), kg_je_m=4.0) == {"a_kg": 10.0, "b_kg": 10.0, "gesamt_kg": 20.0, "abheben": False}

@pytest.mark.parametrize("args,kw", [
    ((4.0, (0.0,)), {}), ((4.0, (2.0, 2.0)), {}), ((4.0, (0.0, 4.5)), {}), ((4.0, (-0.1, 3.0)), {}),
    ((4.0, (0.0, 4.0), [(5.0, 1.0)]), {}), ((4.0, (0.0, 4.0), [(1.0, -1.0)]), {}),
    ((4.0, (0.0, 4.0), [(float("nan"), 1.0)]), {}), ((0.0, (0.0, 1.0)), {}), ((101.0, (0.0, 1.0)), {}),
    ((4.0, (0.0, 4.0)), {"kg_je_m": -1.0}), ((4.0, (0.0, 4.0)), {"kg_je_m": float("inf")}),
    ((4.0, (0.0, 4.0), [(1.0, 1.0)] * 1001), {}),
])
def test_fehler(args, kw):
    with pytest.raises(ValueError):
        punktlasten(*args, **kw)
