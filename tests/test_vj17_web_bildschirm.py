"""VJ-17: Web-Bildschirm — ein Browser-Geraet zeigt das Bild eines Bildschirms.

Geprueft (offscreen, ohne echtes Netz: Flask-Testclient bzw. echter Server
nur auf 127.0.0.1 mit freiem Port, Wegwerf-Einstellungen):

* Seite und Bilder nur mit dem Bildschirm-Schluessel (nicht ohne, nicht mit
  falschem, nicht mit dem Schluessel der Handy-Konsole); die Seite kann nichts
  steuern (nur GET-Routen, kein Socket).
* Das Bild kommt an (JPEG dekodierbar, Groesse passt) und zeigt dasselbe wie
  der Renderer; kein zweiter Renderer.
* Bildrate begrenzt; ein langsamer Client bremst den Renderer nicht und
  bekommt immer das neueste Bild.
* Abbruch -> die Seite schaltet nach 1 s ohne Bild auf Schwarz (Textpruefung
  der Client-Logik); Bildschirm schwarz und Blackout ergeben schwarze Bilder.
* Takt-Vorlauf je Web-Bildschirm; Show-Rundreise der neuen Angaben, alte
  Angaben/Shows unveraendert.
* Steuerung: Ausgabeart „Web“ startet statt eines Fensters den Sender;
  Abbau ohne haengende Threads/Sockets.
"""
from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import time
import unittest
import zipfile
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LIGHTOS_PREFS_DIR"] = tempfile.mkdtemp(prefix="lightos_prefs_vj17_")

import numpy as np                                                   # noqa: E402
from PySide6.QtGui import QImage                                     # noqa: E402
from PySide6.QtWidgets import QApplication                           # noqa: E402

from src.core.vj import bildschirm_profil as BP                      # noqa: E402
from src.core.vj import katalog as K                                 # noqa: E402
from src.core.vj.ausgabe import VjAusgabe                            # noqa: E402
from src.core.vj.kanaele import Plan, attr_layout, bereich_schluessel  # noqa: E402
from src.web import bildschirm as web_bs                             # noqa: E402
from src.web import remote_settings                                  # noqa: E402

try:
    import flask  # noqa: F401
    import flask_socketio  # noqa: F401
    HAS_FLASK = True
except ImportError:
    HAS_FLASK = False

import src.web.app as webapp                                         # noqa: E402

_APP = QApplication.instance() or QApplication([])
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BILD_K = "bildK333"
KONSOLE_K = "konsoleK1"
FEST_K = "festeK22"


def _warte(bedingung, frist=5.0):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.005)
    return bedingung()


def _dekodieren(jpeg: bytes) -> np.ndarray:
    img = QImage.fromData(jpeg, "JPEG")
    assert not img.isNull(), "JPEG nicht dekodierbar"
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    roh = np.frombuffer(bytes(img.constBits()), np.uint8).reshape(h, bpl)
    return roh[:, :w * 3].reshape(h, w, 3).copy()


class _Om:
    def __init__(self):
        self._blackout = False
        self._cbs = []
        self.grand_master = 1.0

    def get_display_frame(self, _u):
        return None

    def _blackout_wirksam(self):
        return self._blackout

    def set_blackout(self, an):
        self._blackout = an
        for cb in list(self._cbs):
            cb(an)

    def subscribe_blackout(self, cb):
        self._cbs.append(cb)

    def unsubscribe_blackout(self, cb):
        self._cbs.remove(cb)


class _Universum:
    def __init__(self):
        self.puffer = bytearray(512)

    def get_all(self):
        return bytes(self.puffer)


class _Takt:
    def __init__(self):
        self.pos = 0.0
        self.bpm = 120.0
        self.modus = "bus"

    def position(self):
        return self.pos


def _plan(fid=1, b=64, h=36, vorlauf=0.0):
    chans = [SimpleNamespace(**c) for c in BP.kanaele(1, 1)]
    lay, lo, _ = attr_layout(1, chans)
    return Plan(fid=fid, universum=32, zeilen=1, spalten=1, layout=lay, lo=lo,
                breite=b, hoehe=h, texte=("",) * BP.TEXT_PLAETZE, vorlauf_s=vorlauf)


def _farbe(uni, plan, rgb, inhalt="vollfarbe"):
    idx = dict(plan.layout)
    uni.puffer[plan.lo + idx["intensity"]] = 255
    for a, v in zip(("color_r", "color_g", "color_b"), rgb):
        uni.puffer[plan.lo + idx[bereich_schluessel(a, 0)]] = v
    uni.puffer[plan.lo + idx[bereich_schluessel("intensity", 0)]] = 255
    uni.puffer[plan.lo + idx[bereich_schluessel("vj_inhalt", 0)]] = \
        K.dmx_bereich(K.nach_schluessel(inhalt).id)[0]


class _AusgabeBasis(unittest.TestCase):
    """VjAusgabe mit Attrappen (kein AppState, kein DMX)."""

    def setUp(self):
        self.om, self.uni, self.takt = _Om(), _Universum(), _Takt()
        self.a = VjAusgabe(om=self.om, universen={32: self.uni}, takt=self.takt)
        self.addCleanup(self.a.beenden)
        self.plan = _plan(b=160, h=90)
        self.a.aktualisieren([], plaene={1: self.plan})
        self.r = self.a.renderer(1)
        _farbe(self.uni, self.plan, (255, 0, 0))
        self.s = web_bs.WebSender(1, lambda: self.a.anzeige_bild(1), fps=25)
        self.addCleanup(self.s.stoppen)


# ── Angaben, Show-Rundreise ─────────────────────────────────────────────────

class AngabenTest(unittest.TestCase):

    def test_alt_angaben_bleiben_monitor_und_byte_gleich(self):
        alt = BP.BildschirmAngaben(monitor="HDMI-1").als_json()
        for k in ("ausgabe", "web_fps", "web_qualitaet", "web_vorlauf_ms"):
            self.assertNotIn(k, alt)
        a = BP.angaben_aus_json('{"version": 1, "monitor": "HDMI-1"}')
        self.assertEqual((a.ausgabe, a.web_fps, a.web_qualitaet, a.web_vorlauf_ms),
                         ("monitor", 25, 70, 0))
        self.assertFalse(a.ist_web)

    def test_web_angaben_rundreise_und_grenzen(self):
        a = BP.BildschirmAngaben(ausgabe="web", web_fps=12, web_qualitaet=55,
                                 web_vorlauf_ms=120)
        b = BP.angaben_aus_json(a.als_json())
        self.assertEqual((b.ausgabe, b.web_fps, b.web_qualitaet, b.web_vorlauf_ms),
                         ("web", 12, 55, 120))
        c = BP.angaben_aus_json('{"ausgabe": "ndi", "web_fps": 500, '
                                '"web_qualitaet": 1, "web_vorlauf_ms": -9}')
        self.assertEqual((c.ausgabe, c.web_fps, c.web_qualitaet, c.web_vorlauf_ms),
                         ("monitor", 30, 20, 0))

    def test_vorlauf_nur_bei_web(self):
        from src.core.vj.kanaele import plan_fuer
        fx = SimpleNamespace(fid=3, universe=32, address=1, mode_name="1x1",
                             channel_count=10, bildschirm_angaben=BP.BildschirmAngaben(
                                 ausgabe="web", web_vorlauf_ms=200).als_json())
        self.assertAlmostEqual(plan_fuer(fx, channels=[]).vorlauf_s, 0.2)
        fx.bildschirm_angaben = BP.BildschirmAngaben(web_vorlauf_ms=200).als_json()
        self.assertEqual(plan_fuer(fx, channels=[]).vorlauf_s, 0.0)


class ShowRundreiseTest(unittest.TestCase):

    def setUp(self):
        from _fixture_quelle import frische_library
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        self.eng = frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        self.state = get_state()
        self.addCleanup(self.state.vj_beenden)

    def _fx(self, fid):
        return next(f for f in self.state.get_patched_fixtures() if f.fid == fid)

    def test_show_rundreise_und_alt_show(self):
        from src.core.show.show_file import load_show, save_show
        web = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng,
                                    angaben=BP.BildschirmAngaben(
                                        ausgabe="web", web_fps=15, web_qualitaet=60,
                                        web_vorlauf_ms=80))
        mon = BP.bildschirm_patchen(self.state, 2, 2, engine=self.eng,
                                    angaben=BP.BildschirmAngaben(monitor="HDMI-1"))
        mon_json = self._fx(mon).bildschirm_angaben
        tmp = tempfile.mkdtemp(prefix="lightos_vj17_")
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        pfad = os.path.join(tmp, "web.lshow")
        save_show(pfad)
        load_show(pfad)
        a = BP.angaben_aus_json(self._fx(web).bildschirm_angaben)
        self.assertEqual((a.ausgabe, a.web_fps, a.web_qualitaet, a.web_vorlauf_ms),
                         ("web", 15, 60, 80))
        self.assertEqual(self._fx(mon).bildschirm_angaben, mon_json,
                         "Monitor-Bildschirm byte-gleich")
        # Alt-Show (vor VJ-17): Angaben ohne die neuen Schluessel.
        alt = os.path.join(tmp, "alt.lshow")
        with zipfile.ZipFile(pfad) as zin, zipfile.ZipFile(alt, "w") as zout:
            for name in zin.namelist():
                daten = zin.read(name)
                if name == "show.json":
                    show = json.loads(daten.decode("utf-8"))
                    for f in show.get("patch", show.get("fixtures", [])) or []:
                        if isinstance(f, dict) and f.get("bildschirm_angaben"):
                            d = json.loads(f["bildschirm_angaben"])
                            for k in ("ausgabe", "web_fps", "web_qualitaet",
                                      "web_vorlauf_ms"):
                                d.pop(k, None)
                            f["bildschirm_angaben"] = json.dumps(d)
                    daten = json.dumps(show).encode("utf-8")
                zout.writestr(name, daten)
        load_show(alt)
        a = BP.angaben_aus_json(self._fx(web).bildschirm_angaben)
        self.assertEqual(a.ausgabe, "monitor", "alte Show: Monitor-Ausgabe wie bisher")
        self.assertEqual(self._fx(mon).bildschirm_angaben, mon_json)


# ── Sender ──────────────────────────────────────────────────────────────────

class SenderTest(_AusgabeBasis):

    def test_bild_gleich_dem_renderer(self):
        self.r.bild_rechnen()
        b = self.s.takt()
        self.assertIsNotNone(b)
        px = _dekodieren(b.jpeg)
        self.assertEqual(px.shape, (90, 160, 3))
        roh = self.a.anzeige_bild(1).pixel.astype(int)
        self.assertLess(np.abs(px.astype(int) - roh).mean(), 6.0,
                        "JPEG zeigt dasselbe wie der Renderer")
        self.assertGreater(px[..., 0].mean(), 200)
        self.assertLess(px[..., 1].mean(), 40)
        self.assertFalse(b.schwarz)

    def test_kein_zweiter_renderer(self):
        self.r.bild_rechnen()
        n = self.r.letztes().nummer
        for _ in range(3):
            self.s.takt()
        self.assertEqual(self.r.letztes().nummer, n, "Sender rechnet keine Bilder")
        self.assertEqual(self.s.kodiert, 1, "unveraendertes Bild nur einmal kodiert")

    def test_schwarz_und_blackout_ergeben_schwarze_bilder(self):
        self.r.bild_rechnen()
        self.assertGreater(_dekodieren(self.s.takt().jpeg).mean(), 50)
        self.a.setze_schwarz(True, 1)
        self.r.bild_rechnen()
        b = self.s.takt()
        self.assertTrue(b.schwarz)
        self.assertLess(_dekodieren(b.jpeg).max(), 8)
        self.a.setze_schwarz(False, 1)
        self.r.bild_rechnen()
        self.assertGreater(_dekodieren(self.s.takt().jpeg).mean(), 50)
        self.om.set_blackout(True)
        self.r.bild_rechnen()
        b = self.s.takt()
        self.assertTrue(b.schwarz)
        self.assertLess(_dekodieren(b.jpeg).max(), 8)

    def test_master_ueber_die_kanalwerte(self):
        idx = dict(self.plan.layout)
        self.uni.puffer[self.plan.lo + idx["intensity"]] = 0
        self.r.bild_rechnen()
        self.assertLess(_dekodieren(self.s.takt().jpeg).max(), 8, "Master 0 = schwarz")

    def test_ohne_renderer_bild_schwarz(self):
        s = web_bs.WebSender(9, lambda: None)
        b = s.takt()
        self.assertTrue(b.schwarz)
        self.assertLess(_dekodieren(b.jpeg).max(), 8)

    def test_lebenszeichen_bei_standbild(self):
        uhr = [10.0]
        s = web_bs.WebSender(1, lambda: self.a.anzeige_bild(1), uhr=lambda: uhr[0])
        self.r.bild_rechnen()
        b1 = s.takt()
        self.assertIsNone(s.takt(), "gleiches Bild, kein Lebenszeichen faellig")
        uhr[0] += web_bs.LEBENSZEICHEN_S + 0.01
        self.r.bild_rechnen()   # gleicher Inhalt, neue Nummer -> neu kodiert
        b2 = s.takt()
        self.assertGreater(b2.nummer, b1.nummer)

    def test_bildrate_begrenzt(self):
        # Renderer liefert ein neues Bild je Abfrage (schneller als jede fps).
        zaehler = [0]
        pixel = np.zeros((36, 64, 3), np.uint8)

        def quelle():
            zaehler[0] += 1
            return SimpleNamespace(nummer=zaehler[0], generation=0, pixel=pixel,
                                   schwarz=False)
        s = web_bs.WebSender(5, quelle, fps=10, kodierer=lambda p, q: b"x")
        self.addCleanup(s.stoppen)
        s.client_gesehen("a")
        s.starten()
        t0 = time.monotonic()
        stopp = threading.Event()

        def halten():                         # Client bleibt „verbunden“
            while not stopp.is_set():
                s.client_gesehen("a")
                time.sleep(0.05)
        th = threading.Thread(target=halten, daemon=True)
        th.start()
        self.assertTrue(_warte(lambda: s.kodiert >= 8, frist=5.0))
        dauer = time.monotonic() - t0
        stopp.set()
        th.join(1.0)
        self.assertTrue(s.stoppen(2.0))
        self.assertLessEqual(s.kodiert / dauer, 10 * 1.5,
                             f"{s.kodiert} Bilder in {dauer:.2f} s")

    def test_langsamer_client_blockiert_den_renderer_nicht(self):
        self.a.starten()
        self.s.client_gesehen("langsam")
        self.s.starten()
        # QA-126: Der Sender legt schon vor dem ersten Renderer-Bild ein
        # Schwarzbild ab (``anzeige_bild`` ohne Bild = schwarz, gewollt: der
        # Browser zeigt Schwarz statt nichts). Unter Last ist der Sender-Thread
        # schneller als der Renderer — erst warten, bis beide ein Bild haben.
        self.assertTrue(_warte(lambda: self.r.letztes() is not None
                               and self.s.neuestes() is not None))
        erstes = self.s.naechstes(0, "langsam")
        n_r = self.r.letztes().nummer
        # Der Client holt lange nichts ab — der Renderer laeuft weiter.
        stopp = threading.Event()

        def halten():
            while not stopp.is_set():
                self.s.client_gesehen("langsam")
                time.sleep(0.05)
        th = threading.Thread(target=halten, daemon=True)
        th.start()
        self.assertTrue(_warte(lambda: self.r.letztes().nummer >= n_r + 10))
        self.assertTrue(_warte(lambda: self.s.neuestes().nummer >= erstes.nummer + 3))
        # Nachbesserung QA-126: das Neueste VOR der Abfrage festhalten. Der
        # Sender-Thread laeuft weiter; las der Test ``neuestes()`` erst danach,
        # konnte unter Last dazwischen ein weiteres Bild abgelegt sein.
        neuestes_vorher = self.s.neuestes().nummer
        b = self.s.naechstes(erstes.nummer, "langsam")
        self.assertGreaterEqual(b.nummer, neuestes_vorher,
                                "nur das neueste Bild zaehlt, keine Warteschlange")
        stopp.set()
        th.join(1.0)

    def test_ohne_client_wird_nicht_kodiert(self):
        self.a.starten()
        self.s.starten()
        self.assertTrue(_warte(lambda: self.r.letztes() is not None
                               and self.r.letztes().nummer > 3))
        self.assertEqual(self.s.kodiert, 0)
        self.assertTrue(self.s.stoppen(2.0))

    def test_clients_zaehlen_und_vergessen(self):
        uhr = [0.0]
        s = web_bs.WebSender(1, lambda: None, uhr=lambda: uhr[0])
        s.client_gesehen("a")
        s.client_gesehen("b")
        self.assertEqual(s.clients(), 2)
        uhr[0] += web_bs.CLIENT_WEG_S + 0.1
        self.assertEqual(s.clients(), 0)

    def test_vorlauf_verschiebt_nur_die_phase(self):
        self.r.plan_setzen(_plan(b=160, h=90, vorlauf=0.5))
        gesehen = []
        alt = self.r._compositor.bild_aus_frame

        def merken(frame, beat, **kw):
            gesehen.append(beat)
            return alt(frame, beat, **kw)
        self.r._compositor.bild_aus_frame = merken
        self.takt.pos = 8.0
        self.r.bild_rechnen()
        self.assertAlmostEqual(gesehen[-1], 9.0, "0,5 s bei 120 BPM = 1 Beat voraus")


# ── Seite und Routen ────────────────────────────────────────────────────────

class _Stub:
    def get_patched_fixtures(self):
        return []


@unittest.skipUnless(HAS_FLASK, "flask / flask-socketio nicht installiert")
class RoutenTest(_AusgabeBasis):

    def setUp(self):
        super().setUp()
        self._alt = webapp._get_state
        webapp._get_state = lambda: _Stub()
        self.addCleanup(setattr, webapp, "_get_state", self._alt)
        self.app, self.sio = webapp.create_app()
        self.app.config["TESTING"] = True
        self.app.config["LIGHTOS_REMOTE_TOKEN"] = KONSOLE_K
        self.app.config["LIGHTOS_FESTE_TOKEN"] = FEST_K
        self.app.config["LIGHTOS_BILDSCHIRM_TOKEN"] = BILD_K
        remote_settings.set_feste_seite_enabled(True)
        self.addCleanup(remote_settings.set_feste_seite_enabled, False)
        web_bs.anmelden(self.s)
        self.addCleanup(web_bs.abmelden, 1, self.s)

    def test_seite_nur_mit_bildschirm_schluessel(self):
        for k in (None, "falsch", KONSOLE_K, FEST_K):
            with self.subTest(k=k):
                c = self.app.test_client()
                r = c.get("/bildschirm/1" + (f"?k={k}" if k else ""))
                self.assertEqual(r.status_code, 403)
                self.assertEqual(c.get("/bildschirm/1/bild?nach=0").status_code, 403)
        c = self.app.test_client()
        r = c.get(f"/bildschirm/1?k={BILD_K}")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn("<canvas", html)
        self.assertEqual(r.headers.get("Referrer-Policy"), "no-referrer")
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        self.assertNotIn(BILD_K, html, "Schluessel steht nicht in der Seite")

    def test_bildschirm_schluessel_steuert_nichts(self):
        c = self.app.test_client()
        c.get(f"/bildschirm/1?k={BILD_K}")
        for methode, pfad in (("post", "/api/go"), ("post", "/api/blackout"),
                              ("get", "/api/status"), ("get", "/api/vc/konsole"),
                              ("post", "/api/vc/pult"), ("get", "/konsole/../api/status")):
            with self.subTest(pfad=pfad):
                r = getattr(c, methode)(pfad, json={})
                self.assertIn(r.status_code, (403, 404), pfad)
        r = c.post("/bildschirm/1/bild")
        self.assertIn(r.status_code, (403, 405), "nur GET")
        # Socket: die Bildschirm-Rolle allein oeffnet keine Verbindung.
        sc = self.sio.test_client(self.app, flask_test_client=c)
        self.assertFalse(sc.is_connected())

    def test_bild_kommt_an(self):
        c = self.app.test_client()
        c.get(f"/bildschirm/1?k={BILD_K}")
        self.r.bild_rechnen()
        self.s.takt()
        r = c.get("/bildschirm/1/bild?nach=0&c=t1")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "image/jpeg")
        px = _dekodieren(r.get_data())
        self.assertEqual(px.shape, (90, 160, 3))
        self.assertGreater(px[..., 0].mean(), 200)
        nr = int(r.headers["X-Bild"])
        self.assertEqual(self.s.clients(), 1)
        # Kein neueres Bild -> nach kurzem Warten 204 (Client fragt erneut).
        t0 = time.monotonic()
        r2 = c.get(f"/bildschirm/1/bild?nach={nr}&c=t1")
        self.assertEqual(r2.status_code, 204)
        self.assertLess(time.monotonic() - t0, 3.0)
        self.assertEqual(c.get("/bildschirm/2/bild?nach=0").status_code, 404,
                         "kein Web-Bildschirm 2")

    def test_client_logik_schaltet_auf_schwarz(self):
        pfad = os.path.join(_REPO, "src", "web", "templates", "bildschirm.html")
        with open(pfad, encoding="utf-8") as f:
            js = f.read()
        self.assertIn("SCHWARZ_NACH_MS = 1000", js)
        self.assertRegex(js, r"Date\.now\(\) - letztesBild > SCHWARZ_NACH_MS\) \{ schwarz\(\)")
        self.assertRegex(js, r"\.catch\(function \(\) \{\s*clearTimeout\(uhr\);\s*schwarz\(\);")
        self.assertIn('fillStyle = "#000"', js)
        # Nur GET-Abfragen der Bilder — kein POST, kein Socket.
        self.assertNotIn("method:", js)
        self.assertNotIn("io(", js)
        self.assertNotIn("socket.io", js)


# ── Steuerung (Bildschirm-Dialog) ───────────────────────────────────────────

class SteuerungTest(unittest.TestCase):

    def setUp(self):
        from _fixture_quelle import frische_library
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        self.eng = frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        self.state = get_state()
        # Eine beendete Ausgabe (frueherer Test) startet nie wieder: frisch.
        self.state.vj_beenden()
        self.state.vj_ausgabe = None
        self.addCleanup(self.state.vj_beenden)
        from src.ui.vj.bildschirm_fenster import BildschirmSteuerung
        self.steu = BildschirmSteuerung(self.state, schirme_quelle=lambda: [])
        self.addCleanup(self.steu.schliessen)

    def _fx(self, fid):
        return next(f for f in self.state.get_patched_fixtures() if f.fid == fid)

    def test_web_statt_fenster_und_umschalten(self):
        fid = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng,
                                    angaben=BP.BildschirmAngaben(ausgabe="web"))
        s = self.steu.einschalten(fid)
        self.assertIsInstance(s, web_bs.WebSender)
        self.assertIsNone(self.steu.fenster(fid), "kein Ausgabefenster")
        self.assertIs(web_bs.sender(fid), s)
        self.assertTrue(self.steu.ist_an(fid))
        self.assertTrue(s.laeuft())
        self.assertTrue(self.state.vj_ausgabe.renderer(fid).laeuft())
        self.assertIn("Web", self.steu.status(fid))
        s.client_gesehen("x")
        self.assertEqual(self.steu.web_clients(fid), 1)
        # Umstellen auf Monitor: Sender weg, Fenster statt dessen.
        a = BP.angaben_aus_json(self._fx(fid).bildschirm_angaben)
        a.ausgabe = "monitor"
        self.state.update_fixture(fid, bildschirm_angaben=a.als_json())
        self.steu.patch_abgleichen()
        self.assertIsNone(web_bs.sender(fid))
        self.assertFalse(s.laeuft())
        self.assertIsNotNone(self.steu.fenster(fid))
        self.steu.alle_aus()
        self.assertFalse(self.steu.ist_an(fid))

    def test_abbau_ohne_haengende_threads(self):
        fid = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng,
                                    angaben=BP.BildschirmAngaben(ausgabe="web"))
        self.steu.einschalten(fid)
        self.steu.schliessen()
        self.state.vj_beenden(timeout=2.0)
        self.assertIsNone(web_bs.sender(fid))
        namen = [t.name for t in threading.enumerate()]
        self.assertNotIn(f"VJ-Web-{fid}", namen)

    def test_dialog_bietet_web_an(self):
        from src.ui.vj.bildschirm_dialog import WEB_WAHL, BildschirmDialog
        fid = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng)
        dlg = BildschirmDialog(self.state, self.steu)
        self.addCleanup(dlg.deleteLater)
        z = dlg.zeile(fid)
        self.assertGreaterEqual(z["combo"].findData(WEB_WAHL), 0)
        self.assertFalse(z["web"].isEnabled())
        z["combo"].setCurrentIndex(z["combo"].findData(WEB_WAHL))
        self.assertTrue(BP.angaben_aus_json(self._fx(fid).bildschirm_angaben).ist_web)
        self.assertTrue(z["web"].isEnabled())
        dlg._web_uhr.stop()

    def test_kopplung_zeigt_schritt_ohne_server(self):
        from src.ui.vj.web_bildschirm_dialog import WebBildschirmDialog
        fid = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng,
                                    angaben=BP.BildschirmAngaben(ausgabe="web"))
        dlg = WebBildschirmDialog(self.state, self.steu, fid)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.url(), "", "Server aus: kein Code")
        self.assertIn("Web-Interface", dlg._schritt.text())
        dlg.vorlauf.setValue(150)
        dlg.fps.setValue(12)
        dlg._speichern()
        a = BP.angaben_aus_json(self._fx(fid).bildschirm_angaben)
        self.assertEqual((a.web_vorlauf_ms, a.web_fps), (150, 12))
        self.assertAlmostEqual(self.state.vj_ausgabe.renderer(fid).plan.vorlauf_s, 0.15)
        dlg.aufraeumen()

    def test_kopplungs_link(self):
        from src.web import handy_verbindung as hv
        lage = hv.lage(laeuft=True, bind_host="0.0.0.0", konsole_an=True,
                       schnittstellen=[hv.Schnittstelle("wlan0", ("192.0.2.10",))],
                       schluessel="ab c", port=5000,
                       url_bauer=lambda ip, p, k: hv.bildschirm_url(ip, p, k, 7))
        self.assertTrue(lage.bereit)
        self.assertEqual(lage.url, "http://192.0.2.10:5000/bildschirm/7?k=ab%20c")


# ── Echter Server nur auf 127.0.0.1 ─────────────────────────────────────────

def _freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(HAS_FLASK, "flask / flask-socketio nicht installiert")
class EchterServerTest(_AusgabeBasis):

    def test_loopback_bild_und_abbruch(self):
        import http.cookiejar
        import urllib.request
        remote_settings.set_lan_remote_enabled(False)
        self.addCleanup(webapp.stop_server)
        port = _freier_port()
        webapp.start_server(port)
        self.assertEqual(webapp.bind_host(), "127.0.0.1")
        k = remote_settings.get_bildschirm_token()
        self.assertNotIn(k, (remote_settings.get_token(),
                             remote_settings.get_feste_token()))
        web_bs.anmelden(self.s)
        self.addCleanup(web_bs.abmelden, 1, self.s)
        self.a.starten()
        self.s.starten()
        jar = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        basis = f"http://127.0.0.1:{port}"
        with op.open(f"{basis}/bildschirm/1?k={k}", timeout=5) as r:
            self.assertEqual(r.status, 200)
        nach, bilder = 0, 0
        ende = time.monotonic() + 5
        while bilder < 5 and time.monotonic() < ende:
            with op.open(f"{basis}/bildschirm/1/bild?nach={nach}&c=echt", timeout=5) as r:
                if r.status == 200:
                    nach = int(r.headers["X-Bild"])
                    px = _dekodieren(r.read())
                    self.assertEqual(px.shape, (90, 160, 3))
                    bilder += 1
        self.assertEqual(bilder, 5)
        webapp.stop_server()
        with self.assertRaises(OSError):
            op.open(f"{basis}/bildschirm/1/bild?nach={nach}", timeout=2)
        self.assertTrue(self.s.stoppen(2.0))
        self.assertTrue(_warte(lambda: "WebServer" not in
                               [t.name for t in threading.enumerate()]))


if __name__ == "__main__":
    unittest.main()


# ── Nachbesserung nach Pruefung ─────────────────────────────────────────────

class NachbesserungTest(_AusgabeBasis):

    def test_neuer_sender_liefert_sofort_trotz_alter_nummer(self):
        # Browser kennt Nummer 500 vom alten Sender; der neue Sender (Show-
        # Wechsel, Aus/Ein) zaehlt ab 1. Ohne Fix: 204 bis Nummer 501 —
        # bei Standbild minutenlang Schwarz.
        self.r.bild_rechnen()
        b = self.s.takt()
        self.assertEqual(b.nummer, 1)
        t0 = time.monotonic()
        n = self.s.naechstes(500, "alt", warten=0.5)
        self.assertIsNotNone(n, "neuer Sender: sofort das neueste Bild")
        self.assertIs(n, b)
        self.assertLess(time.monotonic() - t0, 0.3)
        # Normalfall unveraendert: nichts Neueres -> nach Wartezeit None.
        self.assertIsNone(self.s.naechstes(b.nummer, "alt", warten=0.2))

    def test_log_filter_schluckt_nur_erfolgreiche_bild_abfragen(self):
        import logging
        def zeile(status, zeit="20:15:01"):
            return logging.LogRecord(
                "werkzeug", logging.INFO, __file__, 1,
                f"192.0.2.7 - - [08/Dec/2026 {zeit}] "
                f"\"GET /bildschirm/1/bild?nach=3&c=ab HTTP/1.1\" {status} -", (), None)
        f = webapp._SchluesselFilter()
        self.assertFalse(f.filter(zeile(200)))
        self.assertFalse(f.filter(zeile(204, "09:00:00")))
        for status in (403, 404, 500):
            with self.subTest(status=status):
                self.assertTrue(f.filter(zeile(status)),
                                "Fehler bleiben sichtbar, auch um 20 Uhr")
