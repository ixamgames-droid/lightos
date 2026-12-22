import math, random
import pytest
from src.core.stage.traversen_last import belastung_pruefen

def _zul(s, tab):
    if s < tab[0][0]: return tab[0][1], True
    if s > tab[-1][0]: return 0.0, True
    for (x0, y0), (x1, y1) in zip(tab, tab[1:]):
        if x0 <= s <= x1: return y0 + (y1 - y0) * (s - x0) / (x1 - x0), False

def test_zufall():
    r = random.Random(21)
    for _ in range(500):
        n = r.randint(2, 7); xs = sorted(r.sample(range(1, 30), n)); ys = sorted((r.uniform(50, 2000) for _ in range(n)), reverse=True)
        tab = list(zip([float(x) for x in xs], ys))
        s = round(r.uniform(0.2, 32), 2); last = round(r.uniform(0, 2500), 1)
        z, aus = _zul(s, tab); ausl = last / z if z else math.inf
        stufe = "ok" if ausl <= 0.8 else "knapp" if ausl <= 1.0 else "zu_hoch"
        erg = belastung_pruefen(s, last, tab)
        assert erg["stufe"] == stufe and erg["ausserhalb"] is aus
        assert erg["zulaessig_kg"] == round(z, 1)
        assert (erg["auslastung"] == math.inf) if ausl == math.inf else erg["auslastung"] == round(ausl, 3)

def test_grenzen_genau():
    tab = [(1.0, 1000.0), (5.0, 500.0)]
    assert belastung_pruefen(1.0, 800.0, tab)["stufe"] == "ok"
    assert belastung_pruefen(5.0, 500.0, tab)["stufe"] == "knapp"
    assert belastung_pruefen(5.0, 500.5, tab)["stufe"] == "zu_hoch"
    e = belastung_pruefen(6.0, 1.0, tab)
    assert e["zulaessig_kg"] == 0 and e["auslastung"] == math.inf and e["ausserhalb"] is True
    assert belastung_pruefen(0.5, 100.0, tab)["zulaessig_kg"] == 1000.0

@pytest.mark.parametrize("tab", [[(1.0, 100.0)], [(2.0, 100.0), (1.0, 50.0)], [(1.0, 100.0), (1.0, 90.0)],
                                 [(1.0, 100.0), (2.0, 120.0)], [(1.0, 0.0), (2.0, 0.0)],
                                 [(1.0, float("nan")), (2.0, 1.0)], [(float(i), 1000.0 - i) for i in range(1, 202)]])
def test_tabelle_falsch(tab):
    with pytest.raises(ValueError):
        belastung_pruefen(1.5, 10.0, tab)

@pytest.mark.parametrize("s,l", [(0, 1), (-1, 1), (2, -1), (float("nan"), 1), (2, float("inf"))])
def test_eingabe_falsch(s, l):
    with pytest.raises(ValueError):
        belastung_pruefen(s, l, [(1.0, 100.0), (3.0, 50.0)])

def test_steigend_meldet_tabelle():
    with pytest.raises(ValueError, match="Tabelle"):
        belastung_pruefen(1.5, 10.0, [(1.0, 100.0), (2.0, 120.0)])


# --- Regression Vorgaenger (test_rig1_punktlasten.py) ---
from src.core.stage.traversen_last import punktlasten

def test_vorgaenger_rig1_punktlasten_mittig():
    r = punktlasten(4.0, (0.0, 4.0), [(2.0, 20.0)])
    assert r == {"a_kg": 10.0, "b_kg": 10.0, "gesamt_kg": 20.0, "abheben": False}
