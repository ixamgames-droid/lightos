import math, random, json
import pytest
from src.core.stage.zug_auslastung import auslastung, auslastung_liste

_R = {}
exec('import math\ndef auslastung(last_kg, nennlast_kg, *, faktor=1.0):\n    for v, n in ((last_kg,"last_kg"),(nennlast_kg,"nennlast_kg"),(faktor,"faktor")):\n        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v): raise ValueError(n)\n    if abs(last_kg) > 100000: raise ValueError("last_kg")\n    if not 0 < nennlast_kg <= 100000: raise ValueError("nennlast_kg")\n    if not 1 <= faktor <= 3: raise ValueError("faktor")\n    if last_kg < 0: return {"prozent": 0.0, "stufe": "abheben"}\n    p = last_kg*faktor/nennlast_kg*100\n    return {"prozent": round(p, 1), "stufe": "gruen" if p <= 80 else ("gelb" if p <= 100 else "rot")}\ndef auslastung_liste(lasten_kg, nennlast_kg, *, faktor=1.0):\n    l = list(lasten_kg)\n    if not 1 <= len(l) <= 64: raise ValueError("Anzahl")\n    einzeln = [auslastung(x, nennlast_kg, faktor=faktor) for x in l]\n    rang = {"gruen": 0, "gelb": 1, "rot": 2, "abheben": 3}\n    return {"punkte": einzeln, "schlimmste": max(einzeln, key=lambda e: rang[e["stufe"]])["stufe"]}\n', _R)

def test_zufall():
    r = random.Random(17)
    for _ in range(3000):
        n = round(r.uniform(50, 2000), 1); f = r.choice([1, 1.2, round(r.uniform(1, 3), 2)])
        l = [round(r.uniform(-50, 2500), 1) for _ in range(r.randint(1, 6))]
        assert auslastung(l[0], n, faktor=f) == _R["auslastung"](l[0], n, faktor=f)
        assert auslastung_liste(l, n, faktor=f) == _R["auslastung_liste"](l, n, faktor=f)

def test_ungerundet_entscheidet():
    assert auslastung(80.04, 100) == {"prozent": 80.0, "stufe": "gelb"}
    assert auslastung(100.04, 100) == {"prozent": 100.0, "stufe": "rot"}
    assert auslastung(0, 100) == {"prozent": 0.0, "stufe": "gruen"}

@pytest.mark.parametrize("args,kw", [((1, 0), {}), ((1, 100001), {}), ((100001, 10), {}), ((1, 10), {"faktor": 0.9}), ((1, 10), {"faktor": 3.1}),
                                     ((float("nan"), 10), {}), ((True, 10), {}), ((1, 10), {"faktor": float("inf")})])
def test_fehler(args, kw):
    with pytest.raises(ValueError):
        auslastung(*args, **kw)

def test_liste_fehler():
    for l in ([], [1] * 65):
        with pytest.raises(ValueError):
            auslastung_liste(l, 100)
