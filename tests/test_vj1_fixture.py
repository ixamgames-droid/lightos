"""VJ-1c: der Bildschirm als DMX-Geraet (``fixture_type='screen'``).

Geprueft wird das per Code erzeugte Profil (Kanalzahlen, Kopf-Aufteilung,
keine LED-Matrix), das Patchen mit Kopfgruppe, die Steuerung ueber Szene und
Programmer, die Rundreise der ``bildschirm_angaben`` durch Show-Datei und
Undo, die Migration einer Alt-DB, Blackout, die implizite Grundhelligkeit
(4a² darf den Bildschirm nie aufziehen), die Farb-Matrix und „Alles Weiss“
(Entscheidung 06.12.2026: Bildschirme werden mit weiss).

Alles in einer FRISCHEN Test-Bibliothek (nie die echte fixtures.db) und der
Wegwerf-Show-DB der Testumgebung.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from _fixture_quelle import frische_library                        # noqa: E402

from src.core.vj import bildschirm_profil as BP                    # noqa: E402
from src.core.vj import katalog as K                               # noqa: E402


class ProfilTest(unittest.TestCase):

    def test_kanalzahlen(self):
        self.assertEqual(len(BP.kanaele(2, 2)), 37)
        self.assertEqual(len(BP.kanaele(4, 4)), 145)
        self.assertEqual(len(BP.kanaele(1, 1)), 10)
        for z, s in BP.RASTER:
            self.assertEqual(len(BP.kanaele(z, s)), BP.kanalzahl(z, s))

    def test_master_vorn_default_0_farbe_als_multiplikator(self):
        kan = BP.kanaele(2, 2)
        self.assertEqual((kan[0]["attribute"], kan[0]["default_value"]),
                         ("intensity", 0))
        for c in kan[1:]:
            erwartet = {"color_r": 255, "color_g": 255, "color_b": 255,
                        "vj_tempo": 128}.get(c["attribute"], 0)
            self.assertEqual(c["default_value"], erwartet, c["name"])

    def test_eigene_vj_attribute_nicht_effect(self):
        attrs = {c["attribute"] for c in BP.kanaele(2, 2)}
        self.assertTrue({"vj_inhalt", "vj_text", "vj_textart", "vj_tempo"} <= attrs)
        self.assertFalse({"effect", "effect_speed", "macro"} & attrs)
        from src.core.attr_groups import classify_attr
        for a in ("vj_inhalt", "vj_text", "vj_textart", "vj_tempo"):
            self.assertEqual(classify_attr(a), "Effect", a)

    def test_inhalt_stufen_aus_dem_katalog(self):
        ch = next(c for c in BP.kanaele(1, 1) if c["attribute"] == "vj_inhalt")
        self.assertEqual(len(ch["ranges"]), len(K.INHALTE))
        self.assertEqual((ch["ranges"][3]["range_from"], ch["ranges"][3]["name"]),
                         (24, "Tunnel"))

    def test_kopf_aufteilung_master_geteilt(self):
        """Der Bereichs-Dimmer gehoert zu SEINEM Bereich, der Master zu keinem."""
        from types import SimpleNamespace
        from src.core.app_state import (color_head_count_for_channels,
                                        programmer_key_for_head)
        chans = [SimpleNamespace(**c) for c in BP.kanaele(2, 2)]
        fx = SimpleNamespace(fixture_type="screen")
        self.assertEqual(color_head_count_for_channels(fx, chans), 4)
        self.assertEqual(programmer_key_for_head(chans, "intensity", 0), "intensity#1")
        self.assertEqual(programmer_key_for_head(chans, "intensity", 3), "intensity#4")
        self.assertEqual(programmer_key_for_head(chans, "color_r", 1), "color_r#1")
        self.assertEqual(programmer_key_for_head(chans, "vj_inhalt", 2), "vj_inhalt#2")

    def test_angaben_json_robust(self):
        a = BP.angaben_aus_json("")
        self.assertEqual((a.render_b, a.render_h, len(a.texte)), (640, 360, 16))
        self.assertEqual(BP.angaben_aus_json("{kaputt").monitor, "")
        b = BP.angaben_aus_json(json.dumps({"render_b": 4000, "texte": ["Robin"],
                                            "neu_in_v9": 1}))
        self.assertEqual((b.render_b, b.texte[0], len(b.texte)), (960, "Robin", 16))


class BibliothekTest(unittest.TestCase):

    def setUp(self):
        self.eng = frische_library(self)

    def test_profil_einmal_angelegt_keine_led_matrix(self):
        from sqlalchemy.orm import Session
        from src.core.database.models import FixtureProfile
        from src.core.led_matrix import angaben_von_profil
        pid = BP.profil_sicherstellen(self.eng)
        self.assertEqual(BP.profil_sicherstellen(self.eng), pid, "idempotent")
        with Session(self.eng) as s:
            p = s.get(FixtureProfile, pid)
            self.assertEqual((p.fixture_type, p.viz_model, p.matrix_angaben),
                             ("screen", "screen", ""))
            self.assertIsNone(angaben_von_profil(p))
            modi = {m.name: (m.channel_count, m.grid_rows, m.grid_cols) for m in p.modes}
        self.assertEqual(modi["2x2"], (37, 2, 2))
        self.assertEqual(modi["4x4"], (145, 4, 4))
        # VJ-5 haengt die Clip-Modi („2x2 Clip“ …) an; die VJ-1-Modi bleiben.
        self.assertLessEqual({"1x1", "1x2", "2x1", "2x2", "2x3", "3x3", "4x4"}, set(modi))

    def test_bibliotheksformat_kennt_typ_und_attribute(self):
        from src.core.database import bibliothek_format as BF
        self.assertIn("screen", BF.TYPEN)
        for a in ("vj_inhalt", "vj_text", "vj_textart", "vj_tempo"):
            self.assertIn(a, BF.ATTRIBUTE)


class _ShowBasis(unittest.TestCase):

    def setUp(self):
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        from src.core.undo import get_undo_stack
        self.eng = frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        get_undo_stack().clear()
        self.addCleanup(get_undo_stack().clear)
        self.state = get_state()
        self.addCleanup(self.state.clear_programmer)
        alt_ib = self.state.implicit_brightness
        self.addCleanup(setattr, self.state, "implicit_brightness", alt_ib)

    def _patchen(self, z=2, s=2, **kw):
        fid = BP.bildschirm_patchen(self.state, z, s, engine=self.eng, **kw)
        self.fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        return fid

    def _adr(self, schluessel: str) -> int:
        from src.core.app_state import channel_occurrence_keys, get_channels_for_patched
        for ch, k in channel_occurrence_keys(get_channels_for_patched(self.fx)):
            if k == schluessel:
                return self.fx.address + ch.channel_number - 1
        raise AssertionError(f"kein Kanal {schluessel}")

    def _frame(self):
        self.state._render_frame(0.02)
        return self.state.universes[self.fx.universe].get_all()


class PatchTest(_ShowBasis):

    def test_2x2_vier_koepfe_gruppe_2x2_universum_32(self):
        from sqlalchemy import select
        from src.core.app_state import color_head_count
        from src.core.database.models import FixtureGroup
        fid = self._patchen()
        self.assertEqual((self.fx.universe, self.fx.address, self.fx.channel_count),
                         (32, 1, 37))
        self.assertEqual(self.fx.fixture_type, "screen")
        self.assertEqual(color_head_count(self.fx), 4)
        with self.state._session() as s:
            gruppen = [g for g in s.execute(select(FixtureGroup)).scalars()
                       if f'"{fid}:' in (g.positions_json or "")]
            self.assertEqual(len(gruppen), 1)
            g = gruppen[0]
            self.assertEqual((g.cols, g.rows), (2, 2))
            self.assertEqual(sorted(json.loads(g.positions_json).values()),
                             [f"{fid}:{h}" for h in range(4)])

    def test_1x1_ohne_kopfgruppe(self):
        from sqlalchemy import select
        from src.core.database.models import FixtureGroup
        self._patchen(1, 1)
        with self.state._session() as s:
            self.assertEqual(list(s.execute(select(FixtureGroup)).scalars()), [])

    def test_zweiter_bildschirm_ins_selbe_universum(self):
        self._patchen()
        f2 = BP.bildschirm_patchen(self.state, 1, 2, engine=self.eng)
        fx2 = next(f for f in self.state.get_patched_fixtures() if f.fid == f2)
        self.assertEqual((fx2.universe, fx2.address), (32, 38))

    def test_kein_mischen_mit_lampen(self):
        from src.core.database.models import PatchedFixture
        self.state.add_fixture(PatchedFixture(
            fid=50, label="PAR", fixture_profile_id=0, mode_name="x", universe=5,
            address=1, channel_count=4, fixture_type="par"), undoable=False)
        with self.assertRaisesRegex(ValueError, "eigenes Universum"):
            BP.bildschirm_patchen(self.state, 2, 2, universum=5, engine=self.eng)
        self._patchen(universum=6)
        self.assertIn("Bildschirm-Universum", BP.mischung_grund(
            self.state.get_patched_fixtures(), 6, False))
        self.assertEqual(BP.mischung_grund(
            self.state.get_patched_fixtures(), 6, True), "")


class SteuerungTest(_ShowBasis):

    def test_szene_ruft_vj_inhalt_2_ab(self):
        from src.core.app_state import channel_occurrence_keys, get_channels_for_patched
        from src.core.engine.scene import Scene
        self._patchen()
        kanal = next(ch.channel_number for ch, k in channel_occurrence_keys(
            get_channels_for_patched(self.fx)) if k == "vj_inhalt#2")
        tunnel = K.dmx_bereich(K.nach_schluessel("tunnel").id)[0]
        sc = Scene("Tunnel")
        sc.set_value(self.fx.fid, kanal, tunnel)
        fm = self.state.function_manager
        fm.add(sc)
        self.addCleanup(lambda: fm.remove(sc.id))
        fm.start(sc.id)
        frame = self._frame()
        self.assertEqual(frame[self._adr("vj_inhalt#2") - 1], tunnel)
        self.assertEqual(K.id_aus_dmx(frame[self._adr("vj_inhalt#2") - 1]),
                         K.nach_schluessel("tunnel").id)
        self.assertEqual(frame[self._adr("vj_inhalt#1") - 1], 0, "Nachbar unberuehrt")

    def test_frisch_gepatcht_dunkel(self):
        self._patchen()
        frame = self._frame()
        self.assertEqual(frame[self._adr("intensity") - 1], 0, "Master startet bei 0")
        for k in range(1, 5):
            self.assertEqual(frame[self._adr(f"intensity#{k}") - 1], 0)
        self.assertEqual(frame[self._adr("color_r#3") - 1], 255)

    def test_blackout_nullt_das_universum(self):
        self._patchen()
        om = self.state.output_manager
        for k in ("intensity", "intensity#1", "vj_inhalt"):
            self.state.programmer.setdefault(self.fx.fid, {})[k] = 200
        self._frame()
        om._send_all()
        self.assertTrue(any(om.get_display_frame(32)), "Vorbedingung: hell")
        om.set_blackout(True)
        self.addCleanup(om.set_blackout, False)
        om._send_all()
        self.assertEqual(om.get_display_frame(32), bytes(512))

    def _farbe_bei_implicit(self):
        self.state.implicit_brightness = True
        self.state.set_programmer_value(self.fx.fid, "color_r", 255)
        self.state.set_programmer_value(self.fx.fid, "color_g", 255)
        frame = self._frame()
        return [frame[self._adr(k) - 1] for k in
                ("intensity", "intensity#1", "intensity#2", "intensity#3", "intensity#4")]

    def test_farbe_bei_implicit_brightness_laesst_dimmer_0(self):
        self._patchen()
        self.assertEqual(self._farbe_bei_implicit(), [0] * 5)

    def test_farbe_bei_implicit_auch_mit_bearbeitetem_profil(self):
        """Ein im Editor bearbeitetes Profil (Farb-Default 0) macht Farbe
        „aktiv“ im Sinne von 4a² — der Sonderfall fuer ``screen`` haelt den
        Dimmer trotzdem auf 0 (ohne ihn: 255)."""
        from src.core.database import fixture_db as fdb
        p = BP.profil_payload()
        for m in p["modes"]:
            for c in m["channels"]:
                if c["attribute"].startswith("color_"):
                    c["default_value"] = 0
        fdb.create_user_profile(p, engine=self.eng)      # wird zuerst gefunden
        self._patchen()
        self.assertEqual(self._farbe_bei_implicit(), [0] * 5)

    def test_farb_matrix_mit_standard_laesst_dimmer_unveraendert(self):
        from src.core.engine.rgb_matrix import RgbAlgorithm, RgbMatrixInstance
        fid = self._patchen()
        m = RgbMatrixInstance("Rot", cols=2, rows=2, fixture_grid=[fid] * 4,
                              head_grid=[0, 1, 2, 3], algorithm=RgbAlgorithm.FILL,
                              color1=(255, 0, 0), color2=(255, 0, 0),
                              color3=(255, 0, 0))
        self.assertFalse(m.drive_intensity)
        fm = self.state.function_manager
        fm.add(m)
        self.addCleanup(lambda: fm.remove(m.id))
        fm.start(m.id)
        frame = self._frame()
        self.assertTrue(any(frame[self._adr(k) - 1] != 255 for k in
                            ("color_g", "color_g#1", "color_g#2", "color_g#3")),
                        "Vorbedingung: die Matrix faerbt")
        for k in ("intensity", "intensity#1", "intensity#2", "intensity#3", "intensity#4"):
            self.assertEqual(frame[self._adr(k) - 1], 0, k)

    def test_alles_weiss_macht_den_bildschirm_weiss(self):
        """Entscheidung 06.12.2026: ein Beamer ist auch Lichtquelle."""
        from src.core.all_white import ist_geraet_ohne_licht
        self._patchen()
        self.assertFalse(ist_geraet_ohne_licht(self.fx))
        self.addCleanup(self.state.set_all_white, False)
        self.assertEqual(self.state.set_all_white(True), 1)
        frame = self._frame()
        voll = K.dmx_bereich(K.nach_schluessel("vollfarbe").id)
        self.assertEqual(frame[self._adr("intensity") - 1], 255)
        for k in range(4):
            sfx = "" if k == 0 else f"#{k}"
            self.assertEqual(frame[self._adr(f"intensity#{k + 1}") - 1], 255)
            for c in ("color_r", "color_g", "color_b"):
                self.assertEqual(frame[self._adr(c + sfx) - 1], 255)
            self.assertTrue(voll[0] <= frame[self._adr("vj_inhalt" + sfx) - 1] <= voll[1])
            self.assertEqual(frame[self._adr("vj_text" + sfx) - 1], 0)


class PersistenzTest(_ShowBasis):

    def _angaben(self):
        return BP.BildschirmAngaben(monitor="HDMI-1", breite_m=3.0, hoehe_m=1.7,
                                    texte=["Happy Birthday Robin"] + [""] * 15)

    def test_undo_dict_rundreise(self):
        self._patchen(angaben=self._angaben())
        d = self.state._fixture_to_dict(self.fx)
        self.assertIn("HDMI-1", d["bildschirm_angaben"])
        f2 = self.state._restore_fixture_dict(d)
        self.assertEqual(getattr(f2, "bildschirm_angaben", None) or
                         next(f for f in self.state.get_patched_fixtures()
                              if f.fid == self.fx.fid).bildschirm_angaben,
                         d["bildschirm_angaben"])

    def test_show_rundreise_und_alt_show(self):
        from src.core.show.show_file import load_show, save_show
        fid = self._patchen(angaben=self._angaben())
        tmp = tempfile.mkdtemp(prefix="lightos_vj1_")
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        pfad = os.path.join(tmp, "vj.lshow")
        save_show(pfad)
        load_show(pfad)
        fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        a = BP.angaben_aus_json(fx.bildschirm_angaben)
        self.assertEqual((a.monitor, a.breite_m, a.texte[0]),
                         ("HDMI-1", 3.0, "Happy Birthday Robin"))
        self.assertEqual(fx.fixture_type, "screen")

        # Alt-Show: dieselbe Datei ohne das Feld (wie von einer Version vor VJ-1).
        alt = os.path.join(tmp, "alt.lshow")
        with zipfile.ZipFile(pfad) as zin, zipfile.ZipFile(alt, "w") as zout:
            for name in zin.namelist():
                daten = zin.read(name)
                if name == "show.json":
                    show = json.loads(daten.decode("utf-8"))
                    for f in show.get("patch", show.get("fixtures", [])) or []:
                        if isinstance(f, dict):
                            f.pop("bildschirm_angaben", None)
                    roh = json.dumps(show)
                    self.assertNotIn("bildschirm_angaben", roh)
                    daten = roh.encode("utf-8")
                zout.writestr(name, daten)
        load_show(alt)
        fx = next(f for f in self.state.get_patched_fixtures() if f.fid == fid)
        self.assertEqual(fx.bildschirm_angaben or "", "")
        self.assertEqual(BP.angaben_aus_json(fx.bildschirm_angaben).render_b, 640)

    def test_show_ohne_bildschirm_bleibt_ohne_feld(self):
        from src.core.show.show_file import _fixture_to_dict
        from src.core.database.models import PatchedFixture
        d = _fixture_to_dict(PatchedFixture(fid=1, label="PAR", universe=1, address=1,
                                            channel_count=3))
        self.assertNotIn("bildschirm_angaben", d)


class MigrationTest(unittest.TestCase):

    def test_alt_db_bekommt_die_spalte(self):
        import sqlite3
        from sqlalchemy import create_engine, text
        from src.core.database.models import migrate_show_db
        tmp = tempfile.mkdtemp(prefix="lightos_vj1_mig_")
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        pfad = os.path.join(tmp, "alt.db")
        con = sqlite3.connect(pfad)
        con.execute("CREATE TABLE patched_fixtures (id INTEGER PRIMARY KEY, fid INTEGER, "
                    "label VARCHAR(80), universe INTEGER, address INTEGER)")
        con.execute("INSERT INTO patched_fixtures (fid, label, universe, address) "
                    "VALUES (1, 'PAR', 1, 1)")
        con.commit()
        con.close()
        eng = create_engine(f"sqlite:///{pfad}")
        self.addCleanup(eng.dispose)
        migrate_show_db(eng)
        migrate_show_db(eng)                  # idempotent
        with eng.connect() as c:
            cols = {r[1] for r in c.execute(text("PRAGMA table_info(patched_fixtures)"))}
            wert = c.execute(text("SELECT bildschirm_angaben FROM patched_fixtures")).scalar()
        self.assertIn("bildschirm_angaben", cols)
        self.assertEqual(wert, "")


if __name__ == "__main__":
    unittest.main()
