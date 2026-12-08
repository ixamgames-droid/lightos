"""VJ-16: Monitore mit gleichem Anschlussnamen unterscheiden.

Ein X-Server mit zwei Bildschirmen ohne RandR-Namen (Xephyr mit zwei
``-screen``, X11-Zaphod) meldet beide QScreens als „default“. Bis VJ-16
fand ``bildschirm_wahl.ziel`` zuerst den gleichnamigen Primaerschirm und
lieferte kein Ziel — die Ausgabe blieb versteckt.

* Kennung je Schirm: eindeutiger Name bleibt Name, doppelter Name wird
  ``Name@x,y`` (gleiche Lage zusaetzlich ``#n``).
* Rangfolge: genaue Kennung, Name+Lage, bei Alt-Angaben (nur Name) der erste
  Nicht-Primaerschirm. Nie der gleichnamige Nachbar als Ersatz.
* Alt-Angaben mit nur „HDMI-1“ treffen weiter; Primaerschirm nie Ziel.
* Dialog: eindeutige Beschriftung, Kennung als Wert, Alt-Angabe zeigt auf
  den getroffenen Eintrag.
"""
from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                        # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent                  # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402

from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.ui.vj import bildschirm_fenster as BF                       # noqa: E402
from src.ui.vj import bildschirm_wahl as W                           # noqa: E402
from src.ui.vj.bildschirm_wahl import SchirmInfo                     # noqa: E402
from test_vj1_bedienung import _Basis                                # noqa: E402
from test_vj1_fenster import _State, _warte                          # noqa: E402

_APP = QApplication.instance() or QApplication([])

# Xephyr/Zaphod: beide heissen „default“, beide liegen bei 0,0.
Z_PRIM = SchirmInfo("default", primaer=True, breite=1280, hoehe=720)
Z_ZWEI = SchirmInfo("default", breite=640, hoehe=360)

# Zwei gleiche Monitore mit kollidierendem Namen an verschiedenen Stellen.
PRIM = SchirmInfo("eDP-1", primaer=True, breite=1920, hoehe=1200)
LINKS = SchirmInfo("HDMI-1", breite=1920, hoehe=1080, x=1920, y=0, modell="Beamer A")
RECHTS = SchirmInfo("HDMI-1", breite=1920, hoehe=1080, x=3840, y=0, modell="Beamer A")


# ── Qt-frei ──────────────────────────────────────────────────────────────────

def test_zweitschirm_mit_gleichem_namen_wie_primaer_wird_ziel():
    liste = [Z_PRIM, Z_ZWEI]
    assert W.waehlbare(liste) == [Z_ZWEI]
    k = W.kennung_von(Z_ZWEI, liste)
    assert k != W.kennung_von(Z_PRIM, liste)
    assert W.ziel(k, liste) is Z_ZWEI
    assert W.vorschlag(liste) == k
    # Alt-Angabe mit nur dem Namen: der Nicht-Primaerschirm, nie der primaere
    assert W.ziel("default", liste) is Z_ZWEI
    assert "angeschlossen" in W.status_text("default", liste)


def test_zaphod_reihenfolge_vertauscht_primaer_bleibt_tabu():
    liste = [Z_PRIM, Z_ZWEI]
    k = W.kennung_von(Z_ZWEI, liste)
    assert k.endswith("#2")
    # Qt liefert die Schirme in anderer Reihenfolge: #2 waere nun primaer
    gedreht = [Z_ZWEI, Z_PRIM]
    assert W.ziel(k, gedreht) is Z_ZWEI
    # nur noch der Primaerschirm da: kein Ziel
    assert W.ziel(k, [Z_PRIM]) is None
    # ... und die Meldung sagt „fehlt“, nicht „ist der Bedienschirm“
    # (Pruefung VJ-16: der Zweitschirm war nie der Bedienschirm).
    text = W.status_text(k, [Z_PRIM])
    assert "fehlt" in text and "Bedienschirm" not in text, text


def test_zwei_gleiche_monitore_nach_lage_unterschieden():
    liste = [PRIM, LINKS, RECHTS]
    kl, kr = W.kennung_von(LINKS, liste), W.kennung_von(RECHTS, liste)
    assert kl == "HDMI-1@1920,0" and kr == "HDMI-1@3840,0"
    assert W.ziel(kr, liste) is RECHTS
    assert W.ziel(kl, liste) is LINKS
    # wechselnde Reihenfolge nach Neustart
    assert W.ziel(kr, [RECHTS, PRIM, LINKS]) is RECHTS
    assert W.ziel(kl, [RECHTS, LINKS, PRIM]) is LINKS
    assert W.vorschlag(liste, belegt=[kl]) == kr


def test_fehlender_monitor_rueckfall_und_meldung():
    liste = [PRIM, LINKS, RECHTS]
    kr = W.kennung_von(RECHTS, liste)
    # RECHTS abgezogen: der gleichnamige LINKS ist KEIN Ersatz
    assert W.ziel(kr, [PRIM, LINKS]) is None
    text = W.status_text(kr, [PRIM, LINKS])
    assert "neu wählen" in text and "versteckt" in text
    # ganz weg
    assert W.ziel(kr, [PRIM]) is None
    assert "fehlt" in W.status_text(kr, [PRIM])
    # kommt wieder: wieder Ziel (Name ist dann eindeutig, Lage passt)
    assert W.ziel(kr, [PRIM, RECHTS]) is RECHTS
    assert W.ziel(kr, [PRIM, LINKS, RECHTS]) is RECHTS


def test_alt_angabe_mit_nur_namen_trifft_wie_bisher():
    h1 = SchirmInfo("HDMI-1", breite=1920, hoehe=1080, x=1920)
    h2 = SchirmInfo("HDMI-2", breite=1280, hoehe=720, x=3840)
    assert W.ziel("HDMI-1", [PRIM, h1, h2]) is h1
    assert W.kennung_von(h1, [PRIM, h1, h2]) == "HDMI-1", "eindeutig = Name"
    assert W.ziel("HDMI-1", [PRIM, h2]) is None
    assert W.ziel("HDMI-1", [SchirmInfo("HDMI-1", primaer=True), h2]) is None
    # Alt-Show-Angabe (JSON von vor VJ-16) laedt unveraendert
    alt = json.dumps({"version": 1, "monitor": "HDMI-1", "breite_m": 4.0})
    a = BP.angaben_aus_json(alt)
    assert a.monitor == "HDMI-1"
    assert W.ziel(a.monitor, [PRIM, h1, h2]) is h1
    # neue Kennung uebersteht Speichern/Laden
    neu = BP.angaben_aus_json(BP.BildschirmAngaben(monitor="HDMI-1@3840,0").als_json())
    assert neu.monitor == "HDMI-1@3840,0"


def test_beschriftung_eindeutig():
    liste = [PRIM, LINKS, RECHTS]
    bl, br = W.beschriftung(LINKS, liste), W.beschriftung(RECHTS, liste)
    assert bl != br
    assert bl.startswith("HDMI-1 · Beamer A · 1920×1080")
    assert "rechts" in br and "3840,0" in br
    z = [Z_PRIM, Z_ZWEI]
    assert "Nr. 2" in W.beschriftung(Z_ZWEI, z)
    # eindeutiger Name: ohne Koordinaten
    h = SchirmInfo("HDMI-2", breite=1280, hoehe=720, x=1920)
    assert W.beschriftung(h, [PRIM, h]) == "HDMI-2 · 1280×720 · rechts"


# ── Fenster ──────────────────────────────────────────────────────────────────

@pytest.fixture
def steuerung(monkeypatch):
    monkeypatch.setenv(BF.TEST_ZEIGEN_VAR, "1")
    monkeypatch.setattr(BF, "vollbild_erlaubt", lambda: True)
    qs = _APP.primaryScreen()
    liste = {"s": [Z_PRIM, Z_ZWEI]}
    st = _State(fids=(1,), monitor="")
    steu = BF.BildschirmSteuerung(st, schirme_quelle=lambda: [(i, qs) for i in liste["s"]])
    yield st, steu, liste
    steu.schliessen()
    st.vj_ausgabe.beenden()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("angabe", ["default", "default@0,0#2"])
def test_fenster_geht_auf_gleichnamigen_zweitschirm(steuerung, angabe):
    st, steu, liste = steuerung
    st.fixtures[0].bildschirm_angaben = BP.BildschirmAngaben(monitor=angabe).als_json()
    f = steu.einschalten(1)
    assert _warte(lambda: f.modus == "vollbild"), steu.status(1)
    # Zweitschirm abgezogen: versteckt, nie auf den Bedienschirm
    liste["s"] = [Z_PRIM]
    steu.schirm_weg("default")
    assert f.modus == "wartet" and not f.isVisible()
    # kommt wieder
    liste["s"] = [Z_PRIM, Z_ZWEI]
    steu.schirm_da("default")
    assert _warte(lambda: f.modus == "vollbild")


def test_abziehen_des_nachbarn_laesst_fenster_stehen(steuerung):
    st, steu, liste = steuerung
    liste["s"] = [PRIM, LINKS, RECHTS]
    st.fixtures[0].bildschirm_angaben = BP.BildschirmAngaben(
        monitor="HDMI-1@3840,0").als_json()
    f = steu.einschalten(1)
    assert _warte(lambda: f.modus == "vollbild")
    liste["s"] = [PRIM, RECHTS]                  # LINKS (gleicher Name) weg
    steu.schirm_weg("HDMI-1")
    assert f.modus == "vollbild"
    liste["s"] = [PRIM, LINKS]                   # jetzt ist RECHTS weg
    steu.schirm_weg("HDMI-1")
    assert f.modus == "wartet" and not f.isVisible()


# ── Dialog ───────────────────────────────────────────────────────────────────

class DialogGleicheNamenTest(_Basis):

    def setUp(self):
        super().setUp()
        qs = _APP.primaryScreen()
        self.liste = [PRIM, LINKS, RECHTS]
        self.steu = BF.BildschirmSteuerung(
            self.state, schirme_quelle=lambda: [(i, qs) for i in self.liste])
        self.addCleanup(lambda: QCoreApplication.sendPostedEvents(
            None, QEvent.Type.DeferredDelete))
        self.addCleanup(self.steu.schliessen)

    def _dialog(self):
        from src.ui.vj.bildschirm_dialog import BildschirmDialog
        dlg = BildschirmDialog(self.state, self.steu)
        self.addCleanup(dlg.deleteLater)
        return dlg

    def test_combo_eindeutig_und_speichert_kennung(self):
        fid = self._patchen(angaben=BP.BildschirmAngaben(monitor=""))
        dlg = self._dialog()
        combo = dlg.zeile(fid)["combo"]
        texte = [combo.itemText(i) for i in range(combo.count())]
        daten = [combo.itemData(i) for i in range(combo.count())]
        self.assertIn("HDMI-1@1920,0", daten)
        self.assertIn("HDMI-1@3840,0", daten)
        self.assertEqual(len(set(texte)), len(texte), texte)
        combo.setCurrentIndex(combo.findData("HDMI-1@3840,0"))
        a = BP.angaben_aus_json(self._fx(fid).bildschirm_angaben)
        self.assertEqual(a.monitor, "HDMI-1@3840,0")

    def test_alt_angabe_zeigt_auf_getroffenen_eintrag(self):
        fid = self._patchen(angaben=BP.BildschirmAngaben(monitor="HDMI-1"))
        dlg = self._dialog()
        combo = dlg.zeile(fid)["combo"]
        self.assertEqual(combo.currentData(), "HDMI-1@1920,0")
        self.assertNotIn("fehlt", combo.currentText())
        # unveraendert gespeichert, solange niemand waehlt
        a = BP.angaben_aus_json(self._fx(fid).bildschirm_angaben)
        self.assertEqual(a.monitor, "HDMI-1")

    def test_fehlender_monitor_meldung_im_dialog(self):
        self.liste = [PRIM, LINKS]
        fid = self._patchen(angaben=BP.BildschirmAngaben(monitor="HDMI-1@3840,0"))
        dlg = self._dialog()
        combo = dlg.zeile(fid)["combo"]
        self.assertEqual(combo.currentData(), "HDMI-1@3840,0")
        self.assertIn("neu wählen", combo.currentText())
        self.assertIn("neu wählen", combo.toolTip())

    def test_warnung_alt_und_neu_auf_demselben_monitor(self):
        a = self._patchen(angaben=BP.BildschirmAngaben(monitor="HDMI-1"))
        b = self._patchen(angaben=BP.BildschirmAngaben(monitor="HDMI-1@1920,0"))
        dlg = self._dialog()
        w = dlg.warnung()
        self.assertIn(self._fx(a).label, w)
        self.assertIn(self._fx(b).label, w)
