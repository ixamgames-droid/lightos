"""VJ-10 Auto-Schnitt, Rechenkern: ``src/core/vj/auto_schnitt.py`` (Schnittliste).

Die Regeln (Raster, Drop-Beginne, Akzent-Onsets, Lueckenlosigkeit, Pool-Reihenfolge,
Wuerfeln mit Saat) stehen in der Modul-Doku; hier ist jede einzeln belegt. Alle
Schnitte liegen auf ganzen Beats, gleiche Argumente geben gleiche Listen."""
import dataclasses
import pytest
from src.core.vj.auto_schnitt import REGELN, REIHENFOLGEN, Schnitt, schnittliste


def _starts(l): return [s.start for s in l]


def test_konstanten_und_schnitt():
    assert REGELN == ("beat", "takt", "2takte", "abschnitt")
    assert REIHENFOLGEN == ("der_reihe_nach", "wuerfeln")
    s = Schnitt(0.0, 4.0, 1)
    assert s.akzent is False and s.blitz is False
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.start = 1.0


def test_takt_32_pool3():
    l = schnittliste(32.0, pool_groesse=3, regel="takt")
    assert _starts(l) == [0.0, 4.0, 8.0, 12.0, 16.0, 20.0, 24.0, 28.0]
    assert all(s.laenge == 4.0 for s in l)
    assert [s.pool for s in l] == [0, 1, 2, 0, 1, 2, 0, 1]


def test_beat_und_2takte_anzahl():
    assert len(schnittliste(32.0, pool_groesse=2, regel="beat")) == 32
    assert len(schnittliste(32.0, pool_groesse=2, regel="2takte")) == 4


def test_abschnitt_mit_drop_blitz():
    ab = [(8, "Strophe"), (16, "Drop"), (24, "Refrain")]
    l = schnittliste(32.0, pool_groesse=2, regel="abschnitt", abschnitte=ab)
    assert _starts(l) == [0.0, 8.0, 16.0, 24.0]
    assert [s.blitz for s in l] == [False, False, True, False]


def test_abschnitt_ohne_abschnitte_faellt_auf_takt():
    l = schnittliste(16.0, pool_groesse=2, regel="abschnitt")
    assert _starts(l) == [0.0, 4.0, 8.0, 12.0]


def test_drop_ausserhalb_des_rasters_und_ohne_blitz():
    ab = [(18, "DROP!")]
    l = schnittliste(32.0, pool_groesse=2, regel="takt", abschnitte=ab)
    assert 18.0 in _starts(l)
    assert [s for s in l if s.start == 18.0][0].blitz is True
    assert not any(s.blitz for s in schnittliste(32.0, pool_groesse=2, regel="takt", abschnitte=ab, drop_blitz=False))
    assert 18.0 in _starts(schnittliste(32.0, pool_groesse=2, regel="takt", abschnitte=ab, drop_blitz=False))


def test_lueckenlos_ganzzahlig_und_ende():
    for laenge, regel in ((30.0, "2takte"), (30.7, "takt"), (32.0, "beat")):
        l = schnittliste(laenge, pool_groesse=3, regel=regel)
        assert l[0].start == 0.0
        for a, b in zip(l, l[1:]):
            assert a.start + a.laenge == b.start
        ende = l[-1].start + l[-1].laenge
        assert ende == float(int(laenge))
        assert all(s.start == int(s.start) and s.laenge > 0 for s in l)
    assert schnittliste(30.0, pool_groesse=1, regel="2takte")[-1].laenge == 6.0


def test_sehr_kurz():
    l = schnittliste(0.3, pool_groesse=2)
    assert len(l) == 1 and l[0].start == 0.0 and l[0].laenge == 1.0


def test_akzent():
    l = schnittliste(32.0, pool_groesse=2, regel="takt", onsets=[5.9])
    assert 6.0 in _starts(l) and [s for s in l if s.start == 6.0][0].akzent is True
    l = schnittliste(32.0, pool_groesse=2, regel="takt", onsets=[8.0, 0.2, 40, 5.5])
    assert _starts(l).count(8.0) == 1
    assert [s for s in l if s.start == 8.0][0].akzent is False
    assert 0.0 in _starts(l) and 40.0 not in _starts(l)
    assert 6.0 in _starts(l)                       # 5.5 rundet auf 6
    assert len(_starts(l)) == len(set(_starts(l)))
    l = schnittliste(32.0, pool_groesse=2, regel="takt", onsets=[5.9], akzent=False)
    assert 6.0 not in _starts(l)


def test_pool_nach_einfuegen():
    l = schnittliste(16.0, pool_groesse=3, regel="takt", onsets=[1.0])
    assert _starts(l) == [0.0, 1.0, 4.0, 8.0, 12.0]
    assert [s.pool for s in l] == [0, 1, 2, 0, 1]


def test_wuerfeln_deterministisch_und_nie_doppelt():
    a = schnittliste(64.0, pool_groesse=4, regel="beat", reihenfolge="wuerfeln", saat=7)
    b = schnittliste(64.0, pool_groesse=4, regel="beat", reihenfolge="wuerfeln", saat=7)
    assert a == b
    assert all(x.pool != y.pool for x, y in zip(a, a[1:]))
    assert all(0 <= s.pool < 4 for s in a)
    assert any(schnittliste(16.0, pool_groesse=4, regel="beat", reihenfolge="wuerfeln", saat=s)
               != schnittliste(16.0, pool_groesse=4, regel="beat", reihenfolge="wuerfeln", saat=7)
               for s in range(8, 20))
    assert {s.pool for s in schnittliste(16.0, pool_groesse=1, regel="beat", reihenfolge="wuerfeln")} == {0}


def test_fehler():
    for kw in ({"pool_groesse": 0}, {"pool_groesse": 2, "regel": "quatsch"},
               {"pool_groesse": 2, "takt_art": 0}, {"pool_groesse": 2, "reihenfolge": "x"}):
        with pytest.raises(ValueError):
            schnittliste(16.0, **kw)


def test_ohne_seiteneffekte_auf_random():
    import random
    random.seed(123); x = random.random()
    random.seed(123)
    schnittliste(16.0, pool_groesse=3, reihenfolge="wuerfeln", saat=1)
    assert random.random() == x


def test_wuerfeln_start_ist_gleichverteilt_und_saatabhaengig():
    """Auch bei zwei Clips aendert die Saat den Ablauf (Neu-Wuerfeln); jeder Pool-Index kann der erste sein."""
    for pg in (2, 3, 4):
        ersten = {schnittliste(16.0, pool_groesse=pg, regel="takt", reihenfolge="wuerfeln", saat=s)[0].pool for s in range(60)}
        assert ersten == set(range(pg)), (pg, ersten)
    a = [s.pool for s in schnittliste(32.0, pool_groesse=2, regel="beat", reihenfolge="wuerfeln", saat=1)]
    b = [s.pool for s in schnittliste(32.0, pool_groesse=2, regel="beat", reihenfolge="wuerfeln", saat=2)]
    assert a != b or any(
        [s.pool for s in schnittliste(32.0, pool_groesse=2, regel="beat", reihenfolge="wuerfeln", saat=k)] != a for k in range(3, 12))


def test_rundung_der_abschnitte_und_drop():
    ab = [(7.6, "Strophe"), (15.5, "Drop")]
    l = schnittliste(32.0, pool_groesse=2, regel="abschnitt", abschnitte=ab)
    assert _starts(l) == [0.0, 8.0, 16.0]
    assert [s.blitz for s in l] == [False, False, True]


def test_abschnitte_ausserhalb_und_doppelte_werden_ignoriert():
    ab = [(0, "Intro"), (32, "Ende"), (40, "Drop"), (-3, "Drop"), (8, "A"), (8.2, "B")]
    assert _starts(schnittliste(32.0, pool_groesse=2, regel="abschnitt", abschnitte=ab)) == [0.0, 8.0]


# ── Pruefung durch Session A (21.12.2026) ──────────────────────────────────

def test_riesige_laenge_wird_gedeckelt():
    from src.core.vj.auto_schnitt import MAX_LAENGE
    sl = schnittliste(1e9, pool_groesse=1, regel="beat")
    assert len(sl) == MAX_LAENGE
    assert sl[-1].start + sl[-1].laenge == MAX_LAENGE


def test_nicht_endliche_werte():
    import math
    import pytest
    with pytest.raises(ValueError):
        schnittliste(math.nan, pool_groesse=1)
    sl = schnittliste(16, pool_groesse=1, regel="takt",
                      onsets=[math.nan, math.inf, 5.0],
                      abschnitte=[(math.inf, "drop"), (math.nan, "x")])
    assert [s.start for s in sl] == [0.0, 4.0, 5.0, 8.0, 12.0]
