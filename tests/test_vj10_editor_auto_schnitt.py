"""VJ-10 Auto-Schnitt, Editor-Teil: ``Arbeitskopie.auto_schnitt`` ersetzt die Bloecke einer Ebene durch eine Schnittliste
(ein Undo-Schritt, Weiss-Blitz-Uebergaenge, ungueltige Eingaben aendern nichts)."""
from src.core.vj.auto_schnitt import Schnitt, schnittliste
from src.core.vj.clip import einfacher_clip
from src.core.vj.editor import Arbeitskopie


def _ak():
    return Arbeitskopie(einfacher_clip("tunnel", laenge_beats=32.0))


POOL = ["tunnel", "ringe", "partikel"]


def test_ersetzt_bloecke():
    ak = _ak()
    sl = schnittliste(32.0, pool_groesse=3, regel="takt")
    assert ak.auto_schnitt(0, sl, POOL) == 8
    bl = ak.daten.ebenen[0].bloecke
    assert len(bl) == 8
    assert [b.start_beat for b in bl] == [s.start for s in sl]
    assert [b.laenge_beats for b in bl] == [s.laenge for s in sl]
    assert [b.erzeuger for b in bl] == [POOL[s.pool] for s in sl]
    assert len({b.id for b in bl}) == 8


def test_ein_undo_schritt_und_wiederholen():
    ak = _ak()
    vorher = ak.daten.als_dict()
    ak.auto_schnitt(0, schnittliste(32.0, pool_groesse=3), POOL)
    nachher = ak.daten.als_dict()
    assert ak.rueckgaengig() is True
    assert ak.daten.als_dict() == vorher
    assert ak.kann_rueckgaengig() is False
    assert ak.wiederholen() is True
    assert ak.daten.als_dict() == nachher


def test_blitz_erzeugt_uebergang_und_alte_sind_weg():
    ak = _ak()
    ak.uebergang_setzen(0, 5.0, "blende", 1.0)
    sl = schnittliste(32.0, pool_groesse=2, regel="abschnitt", abschnitte=[(16, "Drop")])
    ak.auto_schnitt(0, sl, ["tunnel", "ringe"])
    ue = ak.daten.ebenen[0].uebergaenge
    assert [(u.an_beat, u.art) for u in ue] == [(16.0, "weiss_blitz")]
    assert ue[0].dauer_beats == 0.25
    ak.auto_schnitt(0, schnittliste(32.0, pool_groesse=2), ["tunnel", "ringe"])
    assert ak.daten.ebenen[0].uebergaenge == []


def test_weiter_bearbeitbar():
    ak = _ak()
    ak.auto_schnitt(0, schnittliste(32.0, pool_groesse=3), POOL)
    assert ak.block_verschieben(0, 0, 1.0) is not False
    assert ak.block_teilen(0, 1, 6.0) is not None
    assert ak.block_loeschen(0, 0) is not False


def test_ungueltiges_aendert_nichts():
    ak = _ak()
    sl = schnittliste(32.0, pool_groesse=3)
    vorher = ak.daten.als_dict()
    assert ak.auto_schnitt(0, sl, ["tunnel", "gibt_es_nicht", "ringe"]) == 0
    assert ak.auto_schnitt(0, sl, []) == 0
    assert ak.auto_schnitt(99, sl, POOL) == 0
    assert ak.auto_schnitt(0, [], POOL) == 0
    assert ak.daten.als_dict() == vorher
    assert ak.kann_rueckgaengig() is False


def test_zu_kleiner_pool_ist_ungueltig():
    ak = _ak()
    vorher = ak.daten.als_dict()
    assert ak.auto_schnitt(0, [Schnitt(0.0, 32.0, 2)], ["tunnel"]) == 0
    assert ak.daten.als_dict() == vorher


def test_bloecke_genau_nach_schnitten_und_ids_eindeutig():
    ak = _ak()
    sl = schnittliste(32.0, pool_groesse=3, regel="takt", onsets=[6.0])
    assert ak.auto_schnitt(0, sl, POOL) == len(sl)
    bl = ak.daten.ebenen[0].bloecke
    assert [(b.start_beat, b.laenge_beats, b.erzeuger) for b in bl] == [(s.start, s.laenge, POOL[s.pool]) for s in sl]
    assert len({b.id for b in bl}) == len(bl)


def test_blitz_uebergang_wert_und_nur_dort():
    ak = _ak()
    ak.uebergang_setzen(0, 3.0, "blende", 1.0)
    sl = schnittliste(32.0, pool_groesse=2, regel="takt", abschnitte=[(16, "Drop"), (24, "drop")])
    ak.auto_schnitt(0, sl, POOL[:2])
    ue = ak.daten.ebenen[0].uebergaenge
    assert sorted((u.an_beat, u.art, u.dauer_beats) for u in ue) == [(16.0, "weiss_blitz", 0.25), (24.0, "weiss_blitz", 0.25)]


def test_ohne_blitz_keine_uebergaenge():
    ak = _ak()
    ak.uebergang_setzen(0, 3.0, "blende", 1.0)
    ak.auto_schnitt(0, schnittliste(32.0, pool_groesse=2, abschnitte=[(16, "Drop")], drop_blitz=False), POOL[:2])
    assert ak.daten.ebenen[0].uebergaenge == []


def test_undo_redo_ein_schritt_mit_uebergaengen():
    ak = _ak()
    ak.uebergang_setzen(0, 3.0, "blende", 1.0)
    vorher = ak.daten.als_dict()
    sl = schnittliste(32.0, pool_groesse=3, abschnitte=[(16, "Drop")], onsets=[5.0])
    ak.auto_schnitt(0, sl, POOL)
    nachher = ak.daten.als_dict()
    assert nachher != vorher
    assert ak.rueckgaengig() is True and ak.daten.als_dict() == vorher
    assert ak.wiederholen() is True and ak.daten.als_dict() == nachher
    assert ak.rueckgaengig() is True and ak.daten.als_dict() == vorher
    assert ak.rueckgaengig() is True      # der Schritt DAVOR (uebergang_setzen) ist ein eigener


def test_ungueltig_aendert_nichts_auch_nicht_den_undo_stapel():
    ak = _ak()
    vorher = ak.daten.als_dict()
    sl = schnittliste(32.0, pool_groesse=3)
    assert ak.auto_schnitt(0, sl, ["tunnel", "ringe", "gibt_es_nicht_xyz"]) == 0
    assert ak.auto_schnitt(-1, sl, POOL) == 0
    assert ak.auto_schnitt(1, sl, POOL) == 0
    assert ak.auto_schnitt(0, sl[:2] + [Schnitt(16.0, 16.0, 3)], POOL) == 0
    assert ak.auto_schnitt(0, sl[:2] + [Schnitt(16.0, 16.0, -1)], POOL) == 0
    assert ak.auto_schnitt(0, sl, POOL[:2]) == 0           # pool 2 existiert nicht
    assert ak.daten.als_dict() == vorher and ak.kann_rueckgaengig() is False


def test_zweimal_hintereinander_und_dann_weiter_bearbeitbar():
    ak = _ak()
    ak.auto_schnitt(0, schnittliste(32.0, pool_groesse=3), POOL)
    n = ak.auto_schnitt(0, schnittliste(32.0, pool_groesse=2, regel="beat"), POOL[:2])
    assert n == 32 and len(ak.daten.ebenen[0].bloecke) == 32
    assert len({b.id for b in ak.daten.ebenen[0].bloecke}) == 32
    assert ak.block_teilen(0, 3, 3.5) is not None
    assert ak.rueckgaengig() is True
    assert ak.rueckgaengig() is True
    assert len(ak.daten.ebenen[0].bloecke) == 8                 # Stand nach dem ersten Aufruf (takt, 32 Beats)


def test_unbekannter_schluessel_zaehlt_auch_wenn_kein_schnitt_ihn_benutzt():
    """Vorgabe: ist EIN Pool-Schluessel unbekannt, aendert sich nichts - auch wenn er nie gebraucht wird."""
    ak = _ak()
    vorher = ak.daten.als_dict()
    sl = schnittliste(32.0, pool_groesse=2)                  # benutzt nur Index 0 und 1
    assert ak.auto_schnitt(0, sl, ["tunnel", "ringe", "gibt_es_nicht_xyz"]) == 0
    assert ak.daten.als_dict() == vorher and ak.kann_rueckgaengig() is False


# ── Pruefung durch Session A (21.12.2026) ──────────────────────────────────

def test_schnitte_hinter_dem_clip_aendern_nichts():
    ak = _ak()                                    # Clip 32 Beats
    vorher = ak.daten.als_dict()
    assert ak.auto_schnitt(0, schnittliste(64.0, pool_groesse=2), POOL) == 0
    assert ak.daten.als_dict() == vorher
    assert ak.kann_rueckgaengig() is False


def test_ueberlappend_oder_negativ_aendert_nichts():
    ak = _ak()
    vorher = ak.daten.als_dict()
    assert ak.auto_schnitt(0, [Schnitt(0, 8, 0), Schnitt(4, 8, 1)], POOL) == 0
    assert ak.auto_schnitt(0, [Schnitt(-4, 2, 0)], POOL) == 0
    assert ak.auto_schnitt(0, [Schnitt(8, 4, 0), Schnitt(0, 4, 1)], POOL) == 0
    assert ak.daten.als_dict() == vorher


def test_kommazahl_als_pool_index_aendert_nichts():
    ak = _ak()
    assert ak.auto_schnitt(0, [Schnitt(0, 4, 1.0)], POOL) == 0
    assert ak.auto_schnitt(0, [Schnitt(0, 4, True)], POOL) == 0


def test_laufende_geste_bleibt_offen():
    ak = _ak()
    ak.geste_beginnen()
    ak.laenge_setzen(16.0)
    ak.auto_schnitt(0, schnittliste(16.0, pool_groesse=2), POOL)
    assert ak._geste is not None                  # aeussere Geste laeuft weiter
    assert ak.kann_rueckgaengig() is False
    assert ak.geste_beenden() is True
    assert len(ak._undo) == 1                     # Geste + Auto-Schnitt = EIN Schritt
