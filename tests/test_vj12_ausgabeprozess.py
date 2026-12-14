"""VJ-12: eigener Ausgabeprozess je Bildschirm (``src/core/vj/ausgabeprozess``).

Geprueft (offscreen, hoechstens 3 Kindprozesse gleichzeitig, alle sauber
beendet):

* Paket-Rundreise (pickle), Kanal-Ausschnitt und Clip-Bank ueber die Pipe.
* Der Kindprozess rendert fuer einen festen Beat dasselbe Bild wie der
  Thread-Weg (bitgleich: derselbe Renderer, dieselbe Takt-Formel).
* Prozess abschiessen -> Waechter startet neu, Bild nach < 2 s zurueck; ein
  44-Hz-Takt (wie der DMX-Ausgabe-Thread) laeuft dabei ohne Luecke weiter.
* Drift der Takt-Hochrechnung (AnkerTakt gegen Takt) < 1 ms/min, simulierte Uhr.
* Importsperre: ``src.core.dmx`` ist im Kind nie geladen und nicht ladbar;
  das Hauptskript wird beim spawn nicht nachgeladen.
* Kein Zombie nach dem Beenden; Rueckfall auf den Thread-Weg bei Startfehler.
* Steuerung: „eigener Prozess“ je Bildschirm, Status „antwortet“, Rueckfall
  aufs Fenster in der App; alte Shows (ohne Angabe) laden unveraendert.

Gewartet wird auf Bedingungen, nie auf feste Zeiten.
"""
from __future__ import annotations

import contextlib
import json
import multiprocessing as mp
import os
import pickle
import signal
import sys
import threading
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np                                                   # noqa: E402
import pytest                                                        # noqa: E402

from src.core.vj import ausgabeprozess as AP                         # noqa: E402
from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.core.vj import katalog as K                                 # noqa: E402
from src.core.vj.clip import ClipDaten                               # noqa: E402
from src.core.vj.clipbank import BankStand                           # noqa: E402
from src.core.vj.kanaele import Plan, attr_layout, bereich_schluessel, werte_aus_frame  # noqa: E402
from src.core.vj.renderer import Renderer                            # noqa: E402
from src.core.vj.takt import Anker, AnkerTakt, Takt, hochrechnen     # noqa: E402


def _warte(bedingung, frist=10.0):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.01)
    return bedingung()


def _plan(fid=1, z=1, s=1, b=64, h=36):
    chans = [SimpleNamespace(**c) for c in BP.kanaele(z, s)]
    lay, lo, _ = attr_layout(1, chans)
    return Plan(fid=fid, universum=32, zeilen=z, spalten=s, layout=lay, lo=lo,
                breite=b, hoehe=h, texte=("",) * BP.TEXT_PLAETZE)


def _frame(plan, inhalt="tunnel", lo_versatz=0):
    puffer = bytearray(512)
    idx = dict(plan.layout)
    puffer[plan.lo + idx["intensity"]] = 255
    for k in range(plan.anzahl):
        for a in ("intensity", "color_r", "color_g", "color_b"):
            puffer[plan.lo + idx[bereich_schluessel(a, k)]] = 255
        puffer[plan.lo + idx[bereich_schluessel("vj_inhalt", k)]] = \
            K.dmx_bereich(K.nach_schluessel(inhalt).id)[0]
    return bytes(puffer)


class _FesterTakt:
    """Thread-Weg: fester Beat. Prozess-Weg: derselbe Beat als Anker (BPM 0)."""

    def __init__(self, beat=3.25):
        self.beat = beat
        self.modus = "bus"

    def position(self):
        return self.beat

    def anker(self):
        return Anker(self.beat, time.perf_counter(), 0.0, "bus")


@pytest.fixture
def prozesse():
    liste = []
    yield liste
    for p in liste:
        p.beenden()
    assert not [c for c in mp.active_children()
                if c.name.startswith("LightOS-VJ-Ausgabe")], "Kindprozess uebrig"


def _starten(liste, plan, frame, **kw):
    kw.setdefault("takt", _FesterTakt())
    p = AP.BildschirmProzess(plan, quelle=lambda _pl: (frame, False, 1.0),
                             offscreen=True, **kw)
    liste.append(p)
    p.starten()
    return p


# ── Pakete ──────────────────────────────────────────────────────────────────

def test_paket_rundreise_mit_ausschnitt_und_bank():
    plan = _plan(z=2, s=2)
    frame = _frame(plan)
    lo, werte = AP.ausschnitt(plan, frame)
    assert len(werte) < 512, "nur die Kanaele des Bildschirms"
    clip = ClipDaten() if callable(ClipDaten) else None
    stand = BankStand(clips={3: clip}, namen={3: "Tunnel"}, version=7, umzug={1: 2})
    p = AP.Paket(nr=5, generation=2, lo=lo, werte=werte, schwarz=False, gm=0.5,
                 weiss=True, anker=Anker(12.5, 1.0, 128.0), plan=plan,
                 bank=AP.bank_daten(stand), spektrum=[0.1, 0.2], pegel=0.3)
    q = pickle.loads(pickle.dumps(p))
    assert q == p
    assert werte_aus_frame(q.frame(), plan.layout, plan.lo) == \
        werte_aus_frame(frame, plan.layout, plan.lo)
    b = AP.bank_aus_daten(q.bank)
    assert b.version == 7 and b.namen[3] == "Tunnel" and dict(b.umzug) == {1: 2}
    assert b.clip(3) == clip


# ── Gleiches Bild wie der Thread-Weg ───────────────────────────────────────

def test_kind_rendert_dasselbe_bild_wie_der_thread(prozesse):
    plan = _plan(z=2, s=2)
    frame = _frame(plan, "tunnel")
    takt = _FesterTakt(3.25)
    zeit = 1000.0
    r = Renderer(plan, lambda _pl: (frame, False, 1.0), takt=takt, uhr=lambda: zeit)
    for _ in range(3):
        soll = r.bild_rechnen()
    assert soll.pixel.any()
    p = _starten(prozesse, plan, frame, takt=takt, feste_zeit=zeit)
    assert p.warten_bis_bereit(15), p.letzter_fehler

    def gleich():
        b = p.letztes()
        return b is not None and not b.schwarz and np.array_equal(b.pixel, soll.pixel)
    assert _warte(gleich), "Prozess-Bild weicht vom Thread-Bild ab"


# ── Abschiessen, Neustart, DMX-Takt ────────────────────────────────────────

def test_abschiessen_neustart_unter_2s_und_takt_ohne_luecke(prozesse):
    plan = _plan()
    p = _starten(prozesse, plan, _frame(plan, "vollfarbe"))
    assert p.warten_bis_bereit(15), p.letzter_fehler
    assert _warte(lambda: p.letztes() is not None and p.letztes().pixel.any())

    periode = 1.0 / 44.0
    spaet: list[float] = []
    halt = threading.Event()

    def dmx_takt():                       # wie der Ausgabe-Thread: Deadline
        naechste = time.perf_counter()
        while not halt.is_set():
            naechste += periode
            rest = naechste - time.perf_counter()
            if rest > 0:
                time.sleep(rest)
            spaet.append(time.perf_counter() - naechste)

    t = threading.Thread(target=dmx_takt, daemon=True)
    t.start()
    try:
        alt_pid = p.pid
        _warte(lambda: len(spaet) > 10)
        os.kill(alt_pid, signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM)
        t0 = time.monotonic()

        def zurueck():
            lauf = p._lauf
            b = p.letztes()
            return (p.pid not in (None, alt_pid) and lauf is not None
                    and lauf.zaehler > 0 and p.antwortet()
                    and b is not None and b.pixel.any())
        assert _warte(zurueck, 5.0), p.letzter_fehler
        dauer = time.monotonic() - t0
        n = len(spaet)
        _warte(lambda: len(spaet) > n + 10)
    finally:
        halt.set()
        t.join(2)
    assert dauer < 2.0, f"Bild erst nach {dauer:.2f} s zurueck"
    assert p.neustarts >= 1 and "beendet" in p.letzter_fehler
    assert max(spaet) < 2 * periode, f"Takt-Luecke {max(spaet) * 1000:.1f} ms"


def test_haengender_prozess_wird_neu_gestartet(prozesse):
    if not hasattr(signal, "SIGSTOP"):
        pytest.skip("SIGSTOP nur unter POSIX")
    plan = _plan()
    p = _starten(prozesse, plan, _frame(plan, "vollfarbe"))
    assert p.warten_bis_bereit(15), p.letzter_fehler
    alt = p.pid
    os.kill(alt, signal.SIGSTOP)          # haengt: lebt, schlaegt aber nicht
    assert _warte(lambda: p.pid not in (None, alt) and p.antwortet(), 5.0)
    assert p.letzter_fehler in ("kein Herzschlag", "Renderer steht")


# ── Drift ──────────────────────────────────────────────────────────────────

class _Bus:
    def __init__(self, uhr, bpm=128.0):
        self.uhr, self.bpm, self._pos, self._t = uhr, bpm, 0.0, uhr()

    def vorruecken(self):
        jetzt = self.uhr()
        self._pos += (jetzt - self._t) * self.bpm / 60.0
        self._t = jetzt

    def position(self):
        return self._pos

    def letzter_vorschub(self):
        return self._t


def test_drift_der_hochrechnung_unter_1ms_pro_minute():
    uhr = SimpleNamespace(t=50.0)
    jetzt = lambda: uhr.t                                    # noqa: E731
    bus = _Bus(jetzt)
    haupt = Takt(bus, uhr=jetzt, ist_eingefroren=lambda: False)
    kind = AnkerTakt(uhr=jetzt)
    max_ms = 0.0
    for i in range(1, 60 * 44 + 1):                          # 1 min, 44 Hz
        uhr.t += 1.0 / 44.0
        bus.vorruecken()
        if i % 44 == 1:                                      # Anker nur 1x/s
            kind.setzen(haupt.anker())
        for _ in range(2):                                   # Kind rendert dazwischen
            uhr.t += 0.004
            d = abs(kind.position() - haupt.position()) * 60.0 / bus.bpm * 1000.0
            max_ms = max(max_ms, d)
        uhr.t -= 0.008
    assert max_ms < 1.0, f"Drift {max_ms:.4f} ms"
    assert hochrechnen(4.0, 10.0, 120.0, 11.0) == pytest.approx(6.0)


def test_ankertakt_nie_rueckwaerts_und_freeze_haelt():
    uhr = SimpleNamespace(t=0.0)
    k = AnkerTakt(uhr=lambda: uhr.t)
    k.setzen(Anker(10.0, 0.0, 120.0))
    uhr.t = 1.0
    assert k.position() == pytest.approx(12.0)
    k.setzen(Anker(11.5, 1.0, 120.0))                        # Anker etwas hinten
    assert k.position() == pytest.approx(12.0)
    k.setzen(Anker(12.0, 1.0, 0.0, "freeze"))
    uhr.t = 5.0
    assert k.position() == pytest.approx(12.0) and k.modus == "freeze"


# ── Importsperre ────────────────────────────────────────────────────────────

def test_importsperre_im_kind(prozesse):
    plan = _plan()
    p = _starten(prozesse, plan, _frame(plan))
    assert p.warten_bis_bereit(15), p.letzter_fehler
    assert p.verbotene_module() == []
    sperre = AP._Sperre()
    with pytest.raises(ImportError):
        sperre.find_spec("src.core.dmx.output_manager")
    assert sperre.find_spec("src.core.vj.renderer") is None


def test_hauptskript_wird_beim_spawn_nicht_nachgeladen(monkeypatch):
    main = sys.modules["__main__"]
    monkeypatch.setattr(main, "__file__", "/irgendwo/main.py", raising=False)
    from multiprocessing import spawn
    with AP._ohne_hauptmodul():
        d = spawn.get_preparation_data("x")
        assert "init_main_from_path" not in d and "init_main_from_name" not in d
    assert main.__file__ == "/irgendwo/main.py"


# ── Beenden / Zombies / Rueckfall ───────────────────────────────────────────

def test_kein_zombie_nach_beenden(prozesse):
    plan = _plan()
    p = _starten(prozesse, plan, _frame(plan))
    assert p.warten_bis_bereit(15), p.letzter_fehler
    pid = p.pid
    assert p.beenden()
    assert p.pid is None and not p.laeuft()
    if os.name == "posix":
        with pytest.raises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)                       # schon abgeholt
        assert not os.path.exists(f"/proc/{pid}/status") or \
            "zombie" not in open(f"/proc/{pid}/status", encoding="utf-8",
                                 errors="replace").read()
    assert not [c for c in mp.active_children() if c.pid == pid]
    assert p.beenden(), "zweites Beenden schadet nicht"


def test_startfehler_faellt_zurueck(prozesse):
    plan = _plan()
    gemeldet = []
    p = _starten(prozesse, plan, _frame(plan), test_fehler=True,
                 bei_fehlschlag=gemeldet.append)
    assert _warte(lambda: p.fehlgeschlagen, 30.0)
    assert gemeldet == [p] and p.fehlstarts >= AP.START_VERSUCHE
    assert "Testfehler" in p.letzter_fehler
    assert not p.laeuft()


def test_vjausgabe_reicht_durch_und_beendet(prozesse):
    from src.core.vj.ausgabe import VjAusgabe
    plan = _plan()
    frame = _frame(plan, "vollfarbe")
    a = VjAusgabe(om=None, universen={32: SimpleNamespace(get_all=lambda: frame)},
                  takt=_FesterTakt())
    try:
        a.aktualisieren([], plaene={1: plan, 2: _plan(2)})
        p1 = a.prozess_starten(1, label="B1")
        p2 = a.prozess_starten(2, label="B2")
        assert p1 is not None and p2 is not None
        assert p1.warten_bis_bereit(15) and p2.warten_bis_bereit(15)
        assert a.prozess_status(1) == "antwortet"
        assert _warte(lambda: a.anzeige_bild(1) is not None and a.anzeige_bild(1).pixel.any())
        a.setze_schwarz(True, 1)
        assert _warte(lambda: not p1.letztes().pixel.any()), "Schwarz kommt ueber das Paket"
        a.setze_schwarz(False, 1)
        a.aktualisieren([], plaene={1: plan})               # Bildschirm 2 entfernt
        assert a.prozess(2) is None and not p2.laeuft()
        a.show_wechsel()                                    # Show-Wechsel beendet
        assert a.prozess(1) is None and not p1.laeuft()
        p1 = a.prozess_starten(1)
        assert p1.warten_bis_bereit(15)
    finally:
        assert a.beenden()
    assert not p1.laeuft() and a.prozess_starten(1) is None


# ── Einstellung und Steuerung ─────────────────────────────────────────────

def test_einstellung_je_bildschirm_alte_show_unveraendert():
    alt = json.dumps({"version": 1, "monitor": "HDMI-1", "weiss_grenze": 80})
    a = BP.angaben_aus_json(alt)                        # Show vor VJ-12
    assert a.prozess == "" and a.eigener_prozess() is BP.PROZESS_STANDARD
    assert "prozess" not in json.loads(a.als_json()), "Standard wird nicht gespeichert"
    a.prozess = "an"
    b = BP.angaben_aus_json(a.als_json())
    assert b.eigener_prozess() and b.weiss_grenze == 80
    b.prozess = "quatsch"
    assert BP.angaben_aus_json(b.als_json()).prozess == ""


def test_steuerung_prozess_status_und_rueckfall(prozesse):
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    from src.core.vj.ausgabe import VjAusgabe
    from src.ui.vj import bildschirm_fenster as BF
    app = QApplication.instance() or QApplication([])
    plan = _plan()
    frame = _frame(plan, "vollfarbe")
    ausgabe = VjAusgabe(om=None, universen={32: SimpleNamespace(get_all=lambda: frame)},
                        takt=_FesterTakt())
    ausgabe.aktualisieren([], plaene={1: plan})
    fx = SimpleNamespace(fid=1, label="Beamer", fixture_type="screen", universe=32,
                         mode_name="1x1", protocol="dmx",
                         bildschirm_angaben=BP.BildschirmAngaben(prozess="an").als_json())
    state = SimpleNamespace(vj_ausgabe=ausgabe, output_manager=None,
                            get_patched_fixtures=lambda: [fx],
                            subscribe=lambda cb: None, unsubscribe=lambda cb: None)
    st = BF.BildschirmSteuerung(state, schirme_quelle=lambda: [])
    meldungen = []
    st.meldung.connect(meldungen.append)
    try:
        p = st.einschalten(1)
        assert isinstance(p, AP.BildschirmProzess) and st.ist_prozess(1) and st.ist_an(1)
        assert st.fenster(1) is None, "kein Fenster in der App"
        assert p.warten_bis_bereit(15)
        assert st.status(1) == "Eigener Prozess — antwortet"
        # Rueckfall: Start endgueltig gescheitert -> Fenster in der App.
        p._bei_fehlschlag(p)
        ok = _warte(lambda: (QCoreApplication.processEvents(), st.fenster(1))[1] is not None)
        assert ok and not st.ist_prozess(1) and not p.laeuft()
        assert any("Fenster der App" in m for m in meldungen)
        st.ausschalten(1)
        assert not st.ist_an(1)
    finally:
        st.schliessen()
        ausgabe.beenden()
        app.processEvents()


def test_neue_rastergroesse_startet_mit_neuem_puffer(prozesse):
    plan = _plan()
    p = _starten(prozesse, plan, _frame(plan, "vollfarbe"))
    assert p.warten_bis_bereit(15), p.letzter_fehler
    alt = p.pid
    import dataclasses
    p.plan_setzen(dataclasses.replace(plan, breite=32, hoehe=18))
    assert _warte(lambda: p.pid not in (None, alt) and p.letztes() is not None
                  and p.letztes().pixel.shape == (18, 32, 3))
    assert len([c for c in mp.active_children()
                if c.name.startswith("LightOS-VJ-Ausgabe")]) == 1


# ── Nachbesserung nach Pruefung ────────────────────────────────────────────

def _kinder():
    return [c for c in mp.active_children() if c.name.startswith("LightOS-VJ-Ausgabe")]


def test_haengendes_kind_pipe_laeuft_nie_voll_und_beenden_blockiert_nicht(prozesse):
    """Grosse Pakete + haengendes Kind: der Hauptprozess schickt hoechstens
    UNTERWEGS_MAX Pakete auf Vorrat (nie volle Pipe, nie blockierendes send),
    der Waechter startet neu, Beenden kehrt sofort zurueck."""
    if not hasattr(signal, "SIGSTOP"):
        pytest.skip("SIGSTOP nur unter POSIX")
    plan = _plan()
    gross = np.ones(1500)                     # ~14 KB je Paket: Pipe waere schnell voll
    p = _starten(prozesse, plan, _frame(plan, "vollfarbe"),
                 audio=lambda: (gross, 0.5))
    assert p.warten_bis_bereit(15), p.letzter_fehler
    alt = p.pid
    lauf = p._lauf
    os.kill(alt, signal.SIGSTOP)
    try:
        t0 = time.monotonic()
        assert _warte(lambda: p.pid not in (None, alt) and p.antwortet(), 5.0), \
            p.letzter_fehler
        # < 2 s prueft test_abschiessen_…; hier zaehlt, dass er ueberhaupt
        # neu startet (vorher blockierte das Ende-Paket den Waechter).
        assert time.monotonic() - t0 < 3.0
        assert lauf.gesendet - AP._empfangen_lesen(lauf.shm.buf) <= AP.UNTERWEGS_MAX \
            if lauf.shm.buf is not None else True
        fertig = threading.Event()
        threading.Thread(target=lambda: (p.beenden(), fertig.set()), daemon=True).start()
        assert fertig.wait(5.0), "Beenden blockiert"
    finally:
        if os.path.exists(f"/proc/{alt}"):
            with contextlib.suppress(ProcessLookupError):
                os.kill(alt, signal.SIGKILL)
    assert not _kinder()


def test_neustart_schleife_ist_begrenzt(prozesse, monkeypatch):
    """Stuerzt das Kind immer wieder ab, gibt der Waechter nach
    NEUSTART_GRENZE Neustarts auf (Rueckfall) statt endlos CPU zu fressen."""
    monkeypatch.setattr(AP, "NEUSTART_GRENZE", 2)
    plan = _plan()
    gemeldet = []
    p = _starten(prozesse, plan, _frame(plan), bei_fehlschlag=gemeldet.append)
    for _ in range(3):
        assert _warte(lambda: p.fehlgeschlagen or (p.antwortet() and p.pid), 15.0)
        if p.fehlgeschlagen:
            break
        os.kill(p.pid, signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM)
        alt = p.pid
        _warte(lambda: p.pid != alt or p.fehlgeschlagen, 5.0)
    assert _warte(lambda: p.fehlgeschlagen, 10.0)
    assert gemeldet == [p] and p.neustarts == 2 and "aufgegeben" in p.letzter_fehler
    assert _warte(lambda: not _kinder(), 5.0), "Kind nach Aufgeben uebrig"


def test_zu_langsamer_start_gibt_auf_ohne_waisen(prozesse):
    """Kommt der Start nie in der Frist an, gibt der Waechter nach
    START_VERSUCHE auf — und beendet dabei auch das letzte Kind selbst."""
    plan = _plan()
    p = _starten(prozesse, plan, _frame(plan), start_frist_s=0.0)
    assert _warte(lambda: p.fehlgeschlagen, 30.0)
    assert p.letzter_fehler and not p.laeuft()
    assert _warte(lambda: not _kinder(), 5.0), "Kind nach Aufgeben uebrig"


def test_web_bildschirm_nie_im_eigenen_prozess():
    """VJ-12 x VJ-17: „eigener Prozess = an“ gilt nur fuer Monitor-Ausgaben;
    ein Web-Bildschirm hat kein Fenster und rendert fuer den Sender in der App."""
    a = BP.BildschirmAngaben(prozess="an", ausgabe=BP.AUSGABE_WEB)
    assert not a.eigener_prozess()
    b = BP.angaben_aus_json(a.als_json())
    assert b.prozess == "an" and b.ist_web and not b.eigener_prozess()
    b.ausgabe = BP.AUSGABE_MONITOR
    assert b.eigener_prozess(), "zurueck auf Monitor: die Wahl gilt wieder"


def test_steuerung_wechselt_vom_prozess_auf_web(prozesse):
    from PySide6.QtWidgets import QApplication

    from src.core.vj.ausgabe import VjAusgabe
    from src.ui.vj import bildschirm_fenster as BF
    app = QApplication.instance() or QApplication([])
    plan = _plan()
    frame = _frame(plan, "vollfarbe")
    ausgabe = VjAusgabe(om=None, universen={32: SimpleNamespace(get_all=lambda: frame)},
                        takt=_FesterTakt())
    ausgabe.aktualisieren([], plaene={1: plan})
    fx = SimpleNamespace(fid=1, label="Beamer", fixture_type="screen", universe=32,
                         mode_name="1x1", protocol="dmx",
                         bildschirm_angaben=BP.BildschirmAngaben(prozess="an").als_json())
    state = SimpleNamespace(vj_ausgabe=ausgabe, output_manager=None,
                            get_patched_fixtures=lambda: [fx],
                            subscribe=lambda cb: None, unsubscribe=lambda cb: None)
    st = BF.BildschirmSteuerung(state, schirme_quelle=lambda: [])
    try:
        p = st.einschalten(1)
        assert isinstance(p, AP.BildschirmProzess) and st.ist_prozess(1)
        # Ausgabeart auf Web umgestellt: Prozess aus, Sender an, kein Fenster.
        fx.bildschirm_angaben = BP.BildschirmAngaben(
            prozess="an", ausgabe=BP.AUSGABE_WEB).als_json()
        st.patch_abgleichen()
        assert not st.ist_prozess(1) and not p.laeuft()
        assert st.web_sender(1) is not None and st.fenster(1) is None
        assert st.ist_an(1) and st.status(1).startswith("Web:")
        # Und zurueck: Sender aus, wieder im eigenen Prozess.
        fx.bildschirm_angaben = BP.BildschirmAngaben(prozess="an").als_json()
        st.patch_abgleichen()
        assert st.web_sender(1) is None and st.ist_prozess(1)
        st.alle_aus()
        assert not st.ist_an(1)
    finally:
        st.schliessen()
        ausgabe.beenden()
        app.processEvents()
