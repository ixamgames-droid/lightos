"""VJ-1e: Ausgabefenster je Bildschirm (``src/ui/vj/bildschirm_fenster``).

Geprueft (offscreen):

* STAB-39: im Probelauf (unter pytest immer) nie ``isFullScreen``, Titel mit
  Probelauf-Zusatz — auch wenn ein Zielmonitor da ist. Ohne die Sperre in
  ``paths.vollbild_ausgabe_erlaubt`` ginge das Fenster hier ins Vollbild
  (conftest setzt ``LIGHTOS_ECHTE_AUSGABE=1``).
* ``grab()`` bei BLACKOUT bzw. Schwarz-Flag ist schwarz, obwohl der Puffer
  bunt ist (Schwarz-Weg direkt im paintEvent).
* Schliessen und ``deleteLater`` ohne Qt-Warnungen; das Blackout-Abo ist
  danach abgemeldet; eine Blackout-Meldung aus einem fremden Thread kommt
  queued an.
* Steuerung: je Bildschirm ein eigenes Fenster, einzeln an/aus; Renderer und
  Masken-Versorger laufen nur, solange ein Fenster offen ist.
* Abbau-Reihenfolge im ``MainWindow.closeEvent``: Fenster -> Renderer ->
  OutputManager.
"""
from __future__ import annotations

import inspect
import json
import os
import threading
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np                                                   # noqa: E402
import pytest                                                        # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, qInstallMessageHandler  # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402

from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.core.vj.ausgabe import VjAusgabe                            # noqa: E402
from src.core.vj.kanaele import Plan, attr_layout                    # noqa: E402
from src.ui.vj import bildschirm_fenster as BF                       # noqa: E402
from src.ui.vj.bildschirm_wahl import SchirmInfo                     # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def zeigen(monkeypatch):
    """Erlaubt dem Test, Fenster sichtbar zu machen (offscreen)."""
    monkeypatch.setenv(BF.TEST_ZEIGEN_VAR, "1")


def _warte(bedingung, frist=5.0):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        QCoreApplication.processEvents()
        if bedingung():
            return True
        time.sleep(0.005)
    return bedingung()


class _Om:
    def __init__(self):
        self._blackout = False
        self._blackout_callbacks = []
        self.grand_master = 1.0

    def get_display_frame(self, _u):
        return None

    def _blackout_wirksam(self):
        return self._blackout

    def set_blackout(self, an):
        self._blackout = an
        for cb in list(self._blackout_callbacks):
            cb(an)

    def subscribe_blackout(self, cb):
        if cb not in self._blackout_callbacks:
            self._blackout_callbacks.append(cb)

    def unsubscribe_blackout(self, cb):
        try:
            self._blackout_callbacks.remove(cb)
        except ValueError:
            pass


def _plan(fid):
    chans = [SimpleNamespace(**c) for c in BP.kanaele(1, 1)]
    lay, lo, _ = attr_layout(1, chans)
    return Plan(fid=fid, universum=32, zeilen=1, spalten=1, layout=lay, lo=lo,
                breite=64, hoehe=36, texte=("",) * BP.TEXT_PLAETZE)


def _bunt(ausgabe, fid):
    """Einen bunten (roten) Puffer ablegen, als haette der Renderer gerechnet."""
    r = ausgabe.renderer(fid)
    pix = np.zeros((36, 64, 3), np.uint8)
    pix[..., 0] = 255
    with r._lock:
        r._ablegen(pix)


class _State:
    def __init__(self, fids=(1,), monitor="HDMI-1"):
        self.output_manager = _Om()
        self._uhr = SimpleNamespace(t=100.0)
        self.vj_ausgabe = VjAusgabe(om=self.output_manager, universen={},
                                    takt=SimpleNamespace(position=lambda: 0.0, modus="bus"),
                                    uhr=lambda: self._uhr.t)
        self.fixtures = [SimpleNamespace(
            fid=f, label=f"Bildschirm {f}", fixture_type="screen", universe=32,
            mode_name="1x1", protocol="dmx",
            bildschirm_angaben=BP.BildschirmAngaben(monitor=monitor).als_json())
            for f in fids]
        self.vj_ausgabe.aktualisieren([], plaene={f: _plan(f) for f in fids})
        self.abos = []

    def get_patched_fixtures(self):
        return list(self.fixtures)

    def subscribe(self, cb):
        self.abos.append(cb)

    def unsubscribe(self, cb):
        self.abos.remove(cb)


def _schirme(app):
    s = app.primaryScreen()
    return lambda: [(SchirmInfo("eDP-1", primaer=True), s),
                    (SchirmInfo("HDMI-1", primaer=False, breite=1920, hoehe=1080), s)]


@pytest.fixture
def umgebung(app):
    st = _State(fids=(1, 2))
    steu = BF.BildschirmSteuerung(st, schirme_quelle=_schirme(app))
    yield st, steu
    steu.schliessen()
    st.vj_ausgabe.beenden()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


# ── STAB-39 ──────────────────────────────────────────────────────────────────

def test_probelauf_nie_vollbild_titel_mit_zusatz(umgebung, zeigen):
    st, steu = umgebung
    f = steu.einschalten(1)
    assert f is not None
    assert _warte(f.isVisible)
    assert not f.isFullScreen(), "STAB-39: unter pytest nie Vollbild"
    assert f.modus == "probelauf"
    assert "PROBELAUF" in f.windowTitle()
    assert (f.width(), f.height()) == BF.PROBELAUF_GROESSE


def test_ohne_test_erlaubnis_kein_show(umgebung):
    _st, steu = umgebung
    f = steu.einschalten(1)
    assert f.modus == "probelauf"
    assert not f.isVisible(), "unter pytest kein show() ohne Fixture"


def test_vollbild_nur_mit_freigabe_auf_dem_zielschirm(umgebung, zeigen, monkeypatch):
    _st, steu = umgebung
    monkeypatch.setattr(BF, "vollbild_erlaubt", lambda: True)
    f = steu.einschalten(1)
    assert _warte(f.isVisible)
    assert f.isFullScreen() and f.modus == "vollbild"
    assert "PROBELAUF" not in f.windowTitle()


# ── Schwarz ──────────────────────────────────────────────────────────────────

def _farbe_mitte(f):
    img = f.grab().toImage()
    return img.pixelColor(img.width() // 2, img.height() // 2)


def test_grab_bei_blackout_und_schwarz_flag_schwarz(umgebung):
    st, steu = umgebung
    f = steu.einschalten(1)
    f.resize(160, 90)
    _bunt(st.vj_ausgabe, 1)
    c = _farbe_mitte(f)
    assert (c.red(), c.green(), c.blue()) == (255, 0, 0), "Vorbedingung: bunt"
    st.output_manager.set_blackout(True)
    c = _farbe_mitte(f)
    assert (c.red(), c.green(), c.blue()) == (0, 0, 0), "BLACKOUT trotz buntem Puffer"
    st.output_manager.set_blackout(False)
    _bunt(st.vj_ausgabe, 1)
    st.vj_ausgabe.setze_schwarz(True, fid=1)
    assert _farbe_mitte(f).red() == 0, "Schwarz-Flag je Bildschirm"
    st.vj_ausgabe.setze_schwarz(False, fid=1)
    st.vj_ausgabe.setze_schwarz(True)
    assert _farbe_mitte(f).red() == 0, "Schwarz-Flag global"


def test_blackout_aus_fremdem_thread_kommt_queued_an(umgebung):
    st, steu = umgebung
    f = steu.einschalten(1)
    gesehen = []
    orig = f._auf_blackout
    f._blackout_gemeldet.connect(lambda d: gesehen.append(
        threading.current_thread() is threading.main_thread()))
    t = threading.Thread(target=st.output_manager.set_blackout, args=(True,))
    t.start()
    t.join(5)
    assert _warte(lambda: gesehen), "Meldung kommt im GUI-Thread an"
    assert all(gesehen)
    assert orig is not None


# ── Schliessen / Abo ─────────────────────────────────────────────────────────

def test_schliessen_ohne_warnungen_abo_abgemeldet(umgebung):
    st, steu = umgebung
    meldungen = []
    alt = qInstallMessageHandler(lambda _t, _c, text: meldungen.append(text))
    try:
        f = steu.einschalten(1)
        assert f.abo_aktiv()
        abo = f._abo
        f.schliessen()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()
        assert abo not in st.output_manager._blackout_callbacks
        assert not steu.ist_an(1)
        st.output_manager.set_blackout(True)      # kein Rueckruf auf Totes
        QCoreApplication.processEvents()
    finally:
        qInstallMessageHandler(alt)
    assert meldungen == []


# ── Steuerung: mehrere Bildschirme ───────────────────────────────────────────

def test_je_bildschirm_eigenes_fenster_einzeln_an_aus(umgebung):
    st, steu = umgebung
    f1 = steu.einschalten(1)
    f2 = steu.einschalten(2)
    assert f1 is not f2 and steu.ist_an(1) and steu.ist_an(2)
    assert steu.einschalten(1) is f1, "kein zweites Fenster je Bildschirm"
    assert st.vj_ausgabe.aktiv and steu._versorger is not None
    steu.ausschalten(1)
    assert not steu.ist_an(1) and steu.ist_an(2)
    assert st.vj_ausgabe.aktiv, "Bildschirm 2 laeuft weiter"
    steu.ausschalten(2)
    assert not st.vj_ausgabe.aktiv, "letztes Fenster zu -> Renderer aus"
    assert steu._versorger is None
    assert steu.alle_ein() == 2
    steu.alle_aus()
    assert steu.fenster_liste() == []


def test_entfernter_bildschirm_schliesst_sein_fenster(umgebung):
    st, steu = umgebung
    steu.einschalten(1)
    steu.einschalten(2)
    st.fixtures = [f for f in st.fixtures if f.fid != 2]
    st.vj_ausgabe.aktualisieren([], plaene={1: _plan(1)})
    steu.patch_abgleichen()
    assert steu.ist_an(1) and not steu.ist_an(2)


def test_steuerung_schliessen_meldet_alles_ab(umgebung):
    st, steu = umgebung
    steu.einschalten(1)
    steu.einschalten(2)
    steu.schliessen()
    assert steu.fenster_liste() == []
    assert st.output_manager._blackout_callbacks == [st.vj_ausgabe._abo]
    assert st.abos == []
    assert st.vj_ausgabe.beenden(timeout=2.0)
    assert not st.vj_ausgabe.threads_laufen()


def test_abbau_reihenfolge_im_main_window():
    from src.ui.main_window import MainWindow
    quelle = inspect.getsource(MainWindow.closeEvent)
    i_fenster = quelle.index("_vj_steuerung")
    i_renderer = quelle.index("vj_beenden")
    i_om = quelle.index("output_manager.stop(")
    assert i_fenster < i_renderer < i_om


def test_angaben_json_monitor(umgebung):
    st, steu = umgebung
    assert steu.monitor_von(1) == "HDMI-1"
    assert json.loads(st.fixtures[0].bildschirm_angaben)["weiss_grenze"] == 100
