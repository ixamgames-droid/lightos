"""VJ-1, zwei Reste aus „Offen nach Teil 6“:

* Zwei Bildschirme auf demselben Monitor: der Dialog warnt, und das zweite
  Ausgabefenster legt sich nicht ueber das erste — es wartet („Monitor
  belegt“) und rueckt nach, sobald das erste zu ist.
* Eine bei aktivem „Alles Weiss“ geaenderte Weiss-Grenze wirkt sofort; die
  Freigabe stellt weiterhin exakt den Vorzustand her.
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                        # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent                  # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402

from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.ui.vj import bildschirm_fenster as BF                       # noqa: E402
from src.ui.vj import bildschirm_wahl as wahl                        # noqa: E402
from src.ui.vj.bildschirm_wahl import SchirmInfo                     # noqa: E402
from test_vj1_bedienung import _Basis                                # noqa: E402
from test_vj1_fenster import _schirme, _State, _warte                # noqa: E402

_APP = QApplication.instance() or QApplication([])


# ── Qt-frei ──────────────────────────────────────────────────────────────────

def test_belegt_von_und_warnung():
    assert wahl.belegt_von("HDMI-1", 2, [(1, "HDMI-1")]) == 1
    assert wahl.belegt_von("HDMI-1", 1, [(1, "HDMI-1")]) is None
    assert wahl.belegt_von("HDMI-2", 2, [(1, "HDMI-1")]) is None
    assert wahl.belegt_von("", 2, [(1, "")]) is None
    assert wahl.doppelt_belegt([("A", "HDMI-1"), ("B", "HDMI-1"), ("C", ""),
                                ("D", "")]) == {"HDMI-1": ["A", "B"]}
    assert wahl.doppelt_warnung([("A", "HDMI-1"), ("B", "HDMI-2")]) == ""
    w = wahl.doppelt_warnung([("A", "HDMI-1"), ("B", "HDMI-1")])
    assert "HDMI-1" in w and "A" in w and "B" in w


# ── Fenster legen sich nicht uebereinander ───────────────────────────────────

@pytest.fixture
def zwei_auf_einem(monkeypatch):
    monkeypatch.setenv(BF.TEST_ZEIGEN_VAR, "1")
    monkeypatch.setattr(BF, "vollbild_erlaubt", lambda: True)
    st = _State(fids=(1, 2), monitor="HDMI-1")
    steu = BF.BildschirmSteuerung(st, schirme_quelle=_schirme(_APP))
    yield st, steu
    steu.schliessen()
    st.vj_ausgabe.beenden()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_zweites_fenster_wartet_und_rueckt_nach(zwei_auf_einem):
    _st, steu = zwei_auf_einem
    f1 = steu.einschalten(1)
    assert _warte(f1.isVisible) and f1.modus == "vollbild"
    f2 = steu.einschalten(2)
    assert f2 is not None
    assert f2.modus == "wartet" and not f2.isVisible(), "nie ueber das erste"
    assert f2.belegt_von == 1
    assert "belegt" in steu.status(2) and "Bildschirm 1" in steu.status(2)
    assert f1.modus == "vollbild" and f1.isVisible()
    steu.ausschalten(1)
    assert _warte(lambda: f2.modus == "vollbild" and f2.isVisible())
    assert f2.belegt_von is None


def test_verschiedene_monitore_beide_vollbild(zwei_auf_einem):
    st, steu = zwei_auf_einem
    st.fixtures[1].bildschirm_angaben = BP.BildschirmAngaben(monitor="HDMI-2").als_json()
    qs = _APP.primaryScreen()
    steu._schirme_quelle = lambda: [(SchirmInfo("eDP-1", primaer=True), qs),
                                    (SchirmInfo("HDMI-1"), qs), (SchirmInfo("HDMI-2"), qs)]
    f1, f2 = steu.einschalten(1), steu.einschalten(2)
    assert f1.modus == "vollbild" and f2.modus == "vollbild"


# ── Dialog warnt ─────────────────────────────────────────────────────────────

class DialogWarnungTest(_Basis):

    def setUp(self):
        super().setUp()
        qs = _APP.primaryScreen()
        liste = [SchirmInfo("eDP-1", primaer=True), SchirmInfo("HDMI-1"),
                 SchirmInfo("HDMI-2")]
        self.steu = BF.BildschirmSteuerung(
            self.state, schirme_quelle=lambda: [(i, qs) for i in liste])
        self.addCleanup(lambda: QCoreApplication.sendPostedEvents(
            None, QEvent.Type.DeferredDelete))
        self.addCleanup(self.steu.schliessen)

    def test_warnung_bei_doppeltem_monitor(self):
        from src.ui.vj.bildschirm_dialog import BildschirmDialog
        a = self._patchen(angaben=BP.BildschirmAngaben(monitor="HDMI-1"))
        b = self._patchen(angaben=BP.BildschirmAngaben(monitor="HDMI-2"))
        dlg = BildschirmDialog(self.state, self.steu)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.warnung(), "")
        combo = dlg.zeile(b)["combo"]
        combo.setCurrentIndex(combo.findData("HDMI-1"))
        w = dlg.warnung()
        self.assertIn("HDMI-1", w)
        self.assertIn(self._fx(a).label, w)
        combo.setCurrentIndex(combo.findData("HDMI-2"))
        self.assertEqual(dlg.warnung(), "")


# ── Weiss-Grenze wirkt sofort ────────────────────────────────────────────────

class WeissGrenzeSofortTest(_Basis):

    def test_grenze_bei_aktivem_alles_weiss(self):
        fid = self._patchen(angaben=BP.BildschirmAngaben(weiss_grenze=40))
        fx = self._fx(fid)
        vorher = {k: self._wert(fx, k) for k in ("intensity", "intensity#1")}
        self.addCleanup(self.state.set_all_white, False)
        self.state.set_all_white(True)
        self.assertEqual(self._wert(fx, "intensity"), 102)
        neu = BP.BildschirmAngaben(weiss_grenze=80).als_json()
        self.assertTrue(self.state.update_fixture(fid, bildschirm_angaben=neu))
        self.assertEqual(self._wert(self._fx(fid), "intensity"), 204, "sofort")
        self.state.set_all_white(False)
        fx = self._fx(fid)
        self.assertEqual({k: self._wert(fx, k) for k in vorher}, vorher)
        # beim naechsten Einschalten gilt die neue Grenze weiter
        self.state.set_all_white(True)
        self.assertEqual(self._wert(fx, "intensity"), 204)

    def test_gedeckter_bildschirm_bleibt_aussen_vor(self):
        fid = self._patchen(angaben=BP.BildschirmAngaben(weiss_grenze=40))
        self.addCleanup(self.state.set_all_white, False)
        self.state.set_all_white(True, exclude_fids=[fid])
        neu = BP.BildschirmAngaben(weiss_grenze=80).als_json()
        self.state.update_fixture(fid, bildschirm_angaben=neu)
        self.assertNotIn(fid, self.state._all_white_map or {})

    def test_aus_bleibt_aus(self):
        fid = self._patchen()
        self.state.update_fixture(
            fid, bildschirm_angaben=BP.BildschirmAngaben(weiss_grenze=10).als_json())
        self.assertIsNone(self.state._all_white_map)


if __name__ == "__main__":
    unittest.main()
