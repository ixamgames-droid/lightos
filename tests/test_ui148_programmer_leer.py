"""UI-148: nach dem Laden einer Show startet der Programmer LEER.

Jeder Weg (Show oeffnen, Neustart, Auto-Save-Wiederherstellung, aeltere Version)
laeuft ueber ``load_show`` — dort darf der Block ``programmer`` der Datei nie in
den Programmer gelangen, auch nicht kurz (der Render-Thread gaebe ihn aus).
Basiswerte bleiben unveraendert."""
from __future__ import annotations

import json
import os
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from src.core.app_state import AppState, get_state
from src.core.capability.dimmer_check import _basiswert_auf_dimmer
from src.core.database import fixture_db as fdb
from src.core.database.models import FixtureProfile
from src.core.show.show_file import load_show, reset_show, save_show

ADR = 31


@pytest.fixture(autouse=True)
def _sauber():
    reset_show()
    yield
    reset_show()


def _patch() -> list[dict]:
    fdb.ensure_builtins()
    with Session(fdb.engine()) as s:
        prof = s.execute(
            select(FixtureProfile)
            .options(selectinload(FixtureProfile.modes))
            .where(FixtureProfile.short_name == "EURON10")).scalars().first()
        modus = next(m for m in prof.modes if m.name.startswith("2-Kanal"))
        return [{"fid": 1, "label": "Nebel", "fixture_profile_id": prof.id,
                 "mode_name": modus.name, "universe": 1, "address": ADR,
                 "channel_count": 2, "fixture_name": prof.name,
                 "manufacturer_name": "Eurolite", "fixture_type": "hazer"}]


def _alte_show(tmp_path, **extra) -> str:
    show = {"version": "1.2", "name": "Alt", "patch": _patch(),
            "programmer": {"1": {"dimmer": 200, "fan": 150}}}
    show.update(extra)
    pfad = tmp_path / "alt.lshow"
    with zipfile.ZipFile(pfad, "w") as z:
        z.writestr("show.json", json.dumps(show))
    return str(pfad)


def _dmx() -> list[int]:
    st = get_state()
    st._render_frame(0.02)
    return [st.universes[1].get_channel(a) for a in (ADR, ADR + 1)]


def test_alte_show_laedt_ohne_ausgabe(tmp_path):
    ok, msg = load_show(_alte_show(tmp_path))
    assert ok, msg
    st = get_state()
    assert [f.fid for f in st.get_patched_fixtures()] == [1]
    assert st.programmer == {}
    # schon vor dem ersten Frame und danach: Grundzustand
    assert [st.universes[1].get_channel(a) for a in (ADR, ADR + 1)] == [0, 0]
    assert _dmx() == [0, 0]


def test_basiswerte_bleiben(tmp_path):
    ok, msg = load_show(_alte_show(
        tmp_path, base_levels={"1": {"dimmer": 60, "fan": 0}}))
    assert ok, msg
    assert get_state().base_levels[1]["dimmer"] == 60
    assert _dmx() == [60, 0]


def test_werte_stehen_auch_waehrend_des_ladens_nie_im_programmer(
        tmp_path, monkeypatch):
    gesehen = []
    echt = AppState._flush_all_to_dmx

    def _spion(self):
        gesehen.append(dict(self.programmer))
        return echt(self)

    monkeypatch.setattr(AppState, "_flush_all_to_dmx", _spion)
    ok, msg = load_show(_alte_show(tmp_path))
    assert ok, msg
    assert gesehen and not any(gesehen), gesehen


def test_laufender_programmer_wird_beim_laden_geleert(tmp_path):
    pfad = _alte_show(tmp_path)
    assert load_show(pfad)[0]
    st = get_state()
    st.set_programmer_value(1, "dimmer", 222)
    assert _dmx()[0] == 222
    ok, msg = load_show(pfad)
    assert ok, msg
    assert st.programmer == {}
    assert _dmx() == [0, 0]
    assert not st.programmer_rueckgaengig()   # kein Verlauf der alten Show


def test_speichern_und_wiederherstellen_startet_leer(tmp_path):
    """Auto-Save/Sicherung = ``save_show`` + ``load_show``. Der Block bleibt in
    der Datei (Format unveraendert), wird aber nicht uebernommen."""
    assert load_show(_alte_show(tmp_path))[0]
    st = get_state()
    st.set_programmer_value(1, "dimmer", 180)
    auto = str(tmp_path / "auto_save.lshow")
    save_show(auto)
    with zipfile.ZipFile(auto) as z:
        assert json.loads(z.read("show.json"))["programmer"]["1"]["dimmer"] == 180
    assert st.programmer[1]["dimmer"] == 180   # Speichern aendert live nichts

    reset_show()                               # Neustart
    ok, msg = load_show(auto)
    assert ok, msg
    assert st.programmer == {}
    assert _dmx() == [0, 0]


@pytest.mark.parametrize("block", [None, [], "x", {"1": [1]}, {"a": {"dimmer": 1}}])
def test_kaputter_block_stoert_nicht(tmp_path, block):
    ok, msg = load_show(_alte_show(tmp_path, programmer=block))
    assert ok, msg
    assert get_state().programmer == {}


def test_show_pruefung_zaehlt_programmer_nicht_als_helligkeit():
    assert not _basiswert_auf_dimmer({"programmer": {"1": {"dimmer": 255}}}, 1)
    assert _basiswert_auf_dimmer({"base_levels": {"1": {"dimmer": 255}}}, 1)
