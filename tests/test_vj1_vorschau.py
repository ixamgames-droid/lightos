"""VJ-1g: Bildschirm in der 3D- und 2D-Vorschau.

* Push-Kanal ``bildschirm_vorschau.BildschirmVorschauKanal``: ein Batch
  unterwegs (Timeout 0,5 s), Groesse und Takt je Stufe, nichts ohne neue
  Bildnummer, Generation verwirft Altes, Schwarz ergibt genau EIN schwarzes
  Bild.
* Payload/Geraeteliste: Bereiche mit wirksamer Stufe, Masse und Raster.
* 2D: Symbol im Live-View, Icon im 3D-Grundriss.
* Szene (echte Seite, offscreen): ``screen`` ist registriert — ohne den
  Registry-Eintrag faende der Test den PAR-Rueckfall (Kegel).
"""
import base64
import json
import os
import re
import time
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from src.core.vj import bildschirm_profil as BP
from src.core.vj.kanaele import bereich_schluessel
from src.core.vj.renderer import Bild
from src.ui.visualizer import bildschirm_vorschau as BV
from src.ui.visualizer import quality_tiers as QT

_app = QApplication.instance() or QApplication([])

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCENE = os.path.join(_REPO, "src", "ui", "visualizer", "scene_src")
_HTML_PATH = os.path.join(_REPO, "src", "ui", "visualizer", "stage_scene.html")


# ── Attrappen ────────────────────────────────────────────────────────────────
class _Page:
    def __init__(self):
        self.aufrufe = []

    def runJavaScript(self, skript, cb):
        self.aufrufe.append((skript, cb))


class _View:
    def __init__(self):
        self._page = _Page()

    def page(self):
        return self._page


class _Ausgabe:
    """Wie ``VjAusgabe``: fids, generation, anzeige_bild."""

    def __init__(self):
        self.generation = 0
        self.bilder = {}

    def fids(self):
        return sorted(self.bilder)

    def anzeige_bild(self, fid):
        return self.bilder.get(fid)


def _bild(nr, farbe=(255, 0, 0), schwarz=False, gen=0, b=640, h=360):
    p = np.zeros((h, b, 3), np.uint8)
    if not schwarz:
        p[:, :] = farbe
    p.setflags(write=False)
    return Bild(nr, gen, 0.0, p, schwarz)


class _Uhr:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def _kanal(tier="high"):
    view, uhr = _View(), _Uhr()
    state = SimpleNamespace(vj_ausgabe=_Ausgabe())
    k = BV.BildschirmVorschauKanal(view, state, tier=tier, clock=uhr,
                                   zeitgeber=False)
    return k, view, state.vj_ausgabe, uhr


def _eintraege(skript):
    m = re.search(r"applyScreens\((\[.*\]),(\d+)\)", skript)
    return json.loads(m.group(1)), int(m.group(2))


def _antworten(view, wert=1):
    skript, cb = view.page().aufrufe[-1]
    cb(wert)
    return skript


# ── Push-Kanal ───────────────────────────────────────────────────────────────
class StufenTest(unittest.TestCase):
    def test_tabelle(self):
        self.assertEqual(QT.VORSCHAU, {"low": (64, 36, 6), "high": (128, 72, 10),
                                       "max": (160, 90, 15)})
        self.assertEqual(QT.vorschau_stufe("auto"), (128, 72, 10))

    def test_groesse_und_takt_je_stufe(self):
        for tier, (b, h, hz) in QT.VORSCHAU.items():
            k, view, aus, uhr = _kanal(tier)
            aus.bilder[7] = _bild(1)
            self.assertTrue(k.tick())
            e, _gen = _eintraege(_antworten(view))
            self.assertEqual((e[0]["w"], e[0]["h"]), (b, h), tier)
            self.assertEqual(len(base64.b64decode(e[0]["px"])), b * h * 3)
            # neues Bild, aber zu frueh fuer den Takt -> wartet
            aus.bilder[7] = _bild(2)
            uhr.t += 1.0 / hz * 0.5
            self.assertFalse(k.tick(), tier)
            uhr.t += 1.0 / hz * 0.5
            self.assertTrue(k.tick(), tier)

    def test_stufenwechsel_schickt_neu_in_neuer_groesse(self):
        k, view, aus, uhr = _kanal("low")
        aus.bilder[1] = _bild(1)
        k.tick()
        _antworten(view)
        uhr.t += 1
        self.assertFalse(k.tick(), "gleiche Bildnummer, gleiche Stufe")
        k.stufe_setzen("max")
        self.assertTrue(k.tick())
        e, _ = _eintraege(_antworten(view))
        self.assertEqual((e[0]["w"], e[0]["h"]), (160, 90))


class KanalTest(unittest.TestCase):
    def test_hoechstens_ein_batch_unterwegs_und_timeout(self):
        k, view, aus, uhr = _kanal()
        aus.bilder[1] = _bild(1)
        self.assertTrue(k.tick())
        aus.bilder[1] = _bild(2)
        uhr.t += 0.2
        self.assertFalse(k.tick(), "zweiter Batch, obwohl einer unterwegs ist")
        self.assertEqual(len(view.page().aufrufe), 1)
        uhr.t += 0.31                         # 0,51 s ohne Antwort
        self.assertTrue(k.tick())
        self.assertEqual(k.stats["timeouts"], 1)
        e, _ = _eintraege(view.page().aufrufe[-1][0])
        self.assertEqual(e[0]["nr"], 2)
        # spaete Antwort auf den verlorenen Batch zaehlt nicht
        view.page().aufrufe[0][1](1)
        self.assertIsNotNone(k._inflight)

    def test_nichts_ohne_neue_bildnummer(self):
        k, view, aus, uhr = _kanal()
        aus.bilder[1] = _bild(5)
        k.tick()
        _antworten(view)
        for _ in range(5):
            uhr.t += 0.2
            self.assertFalse(k.tick())
        self.assertEqual(len(view.page().aufrufe), 1)
        aus.bilder[1] = _bild(6)
        uhr.t += 0.2
        self.assertTrue(k.tick())

    def test_nur_geaenderte_bildschirme_im_batch(self):
        k, view, aus, uhr = _kanal()
        aus.bilder[1] = _bild(1)
        aus.bilder[2] = _bild(1, (0, 255, 0))
        k.tick()
        e, _ = _eintraege(_antworten(view))
        self.assertEqual([x["fid"] for x in e], [1, 2])
        aus.bilder[2] = _bild(2, (0, 0, 255))
        uhr.t += 0.2
        k.tick()
        e, _ = _eintraege(_antworten(view))
        self.assertEqual([x["fid"] for x in e], [2])
        self.assertGreater(e[0]["seq"], 1)

    def test_generation_verwirft_altes_und_schickt_neu(self):
        k, view, aus, uhr = _kanal()
        aus.bilder[1] = _bild(3)
        k.tick()
        _e, gen = _eintraege(_antworten(view))
        self.assertEqual(gen, 0)
        aus.generation = 1                    # Show-Wechsel, gleiche Nummer
        uhr.t += 0.2
        self.assertTrue(k.tick())
        _e, gen = _eintraege(_antworten(view))
        self.assertEqual(gen, 1)

    def test_schwarz_genau_ein_schwarzes_bild(self):
        k, view, aus, uhr = _kanal()
        aus.bilder[1] = _bild(1)
        k.tick()
        _antworten(view)
        gesendet = []
        for nr in range(2, 12):               # BLACKOUT: jedes Bild schwarz
            aus.bilder[1] = _bild(nr, schwarz=True)
            uhr.t += 0.2
            if k.tick():
                gesendet.append(_eintraege(_antworten(view))[0][0])
        self.assertEqual(len(gesendet), 1)
        self.assertTrue(gesendet[0]["schwarz"])
        self.assertNotIn("px", gesendet[0])
        aus.bilder[1] = _bild(12)             # BLACKOUT aus
        uhr.t += 0.2
        self.assertTrue(k.tick())
        e, _ = _eintraege(_antworten(view))
        self.assertFalse(e[0]["schwarz"])

    def test_seite_nicht_bereit_schickt_neu(self):
        k, view, aus, uhr = _kanal()
        aus.bilder[1] = _bild(1)
        k.tick()
        _antworten(view, -1)
        uhr.t += 0.2
        self.assertTrue(k.tick(), "nach -1 muss der Stand neu kommen")

    def test_neuladen_und_wieder_zeigen_schicken_neu(self):
        k, view, aus, uhr = _kanal()
        aus.bilder[1] = _bild(1)
        k.tick()
        _antworten(view)
        k.reset()
        uhr.t += 0.2
        self.assertTrue(k.tick())
        _antworten(view)
        k.aktiv(False)
        k.aktiv(True)
        uhr.t += 0.2
        self.assertTrue(k.tick())

    def test_ohne_ausgabe_oder_bildschirm_nichts(self):
        k, view, aus, uhr = _kanal()
        self.assertFalse(k.tick())
        k._state_ref = lambda: SimpleNamespace(vj_ausgabe=None)
        self.assertFalse(k.tick())
        self.assertEqual(view.page().aufrufe, [])

    def test_zeitgeber_laeuft_nur_wenn_aktiv(self):
        view = _View()
        state = SimpleNamespace(vj_ausgabe=_Ausgabe())
        k = BV.BildschirmVorschauKanal(view, state, tier="max")
        try:
            self.assertFalse(k._timer.isActive())
            k.aktiv(True)
            self.assertTrue(k._timer.isActive())
            self.assertEqual(k._timer.interval(), 1000 // 15)
            k.aktiv(False)
            self.assertFalse(k._timer.isActive())
        finally:
            k.beenden()

    def test_verkleinern_haelt_die_lage(self):
        p = np.zeros((360, 640, 3), np.uint8)
        p[:180, :320] = (255, 0, 0)           # oben links rot
        p[180:, 320:] = (0, 0, 255)           # unten rechts blau
        k = BV.verkleinern(p, 64, 36)
        self.assertEqual(k.shape, (36, 64, 3))
        self.assertEqual(tuple(k[5, 5]), (255, 0, 0))
        self.assertEqual(tuple(k[30, 60]), (0, 0, 255))
        self.assertEqual(tuple(k[5, 60]), (0, 0, 0))
        # nie groesser als die Quelle
        self.assertEqual(BV.verkleinern(p[:20, :30], 64, 36).shape, (20, 30, 3))


def _echte_ausgabe():
    from src.core.vj.ausgabe import VjAusgabe
    from src.core.vj.kanaele import Plan, attr_layout
    ch = [SimpleNamespace(**c) for c in BP.kanaele(1, 1)]
    layout, lo, _hi = attr_layout(1, ch)
    plan = Plan(fid=3, universum=32, zeilen=1, spalten=1, layout=layout, lo=lo,
                breite=64, hoehe=36)
    a = VjAusgabe(None, om=None)
    a.aktualisieren([], plaene={3: plan})
    return a


class RendererHalterTest(unittest.TestCase):
    """Die Vorschau haelt die Renderer am Laufen — auch ohne Ausgabefenster;
    Fenster und Vorschau lassen einander nicht die Threads wegfallen."""

    def _warte(self, bed, s=3.0):
        ende = time.monotonic() + s
        while time.monotonic() < ende and not bed():
            time.sleep(0.01)
        return bed()

    def test_halter_fenster_und_vorschau(self):
        a = _echte_ausgabe()
        try:
            a.starten()                               # Fenster
            a.starten(halter="vorschau")
            self.assertTrue(a.stoppen(halter="fenster"))
            self.assertTrue(a.threads_laufen(), "Fenster zu stoppt die Vorschau")
            a.starten()                               # Fenster wieder auf
            a.stoppen(halter="vorschau")
            self.assertTrue(a.threads_laufen(), "Vorschau zu stoppt das Fenster")
            a.stoppen()
            self.assertTrue(self._warte(lambda: not a.threads_laufen()))
            self.assertFalse(a.aktiv)
        finally:
            a.beenden()

    def test_beenden_haelt_alles_an(self):
        a = _echte_ausgabe()
        a.starten(halter="vorschau")
        a.starten()
        a.beenden()
        self.assertFalse(a.threads_laufen())
        a.starten(halter="vorschau")              # Takt nach dem App-Ende
        self.assertFalse(a.threads_laufen(), "nach beenden wieder gestartet")

    def test_kanal_haelt_solange_sichtbar(self):
        a = _echte_ausgabe()
        try:
            view = _View()
            k = BV.BildschirmVorschauKanal(view, SimpleNamespace(vj_ausgabe=a),
                                           zeitgeber=False)
            k.tick()
            self.assertFalse(a.threads_laufen(), "unsichtbare Seite startet Renderer")
            k.aktiv(True)
            k.tick()
            self.assertTrue(a.threads_laufen())
            self.assertTrue(self._warte(lambda: a.renderer(3).letztes() is not None))
            k.aktiv(False)
            self.assertFalse(a.threads_laufen())
        finally:
            a.beenden()


class AnbindungTest(unittest.TestCase):
    def test_stufe_des_fensters_setzt_auch_die_vorschau(self):
        import src.ui.visualizer.visualizer_window as VW
        k, _view, _aus, _uhr = _kanal("high")
        b = SimpleNamespace(_bildschirm_vorschau=k)
        VW.apply_push_tier(b, "low")
        self.assertEqual((k.breite, k.hoehe, k.hz), (64, 36, 6))

    def test_ohne_seite_kein_kanal(self):
        import src.ui.visualizer.visualizer_window as VW
        self.assertIsNone(VW.create_screen_preview(SimpleNamespace(_view=None)))
        VW.screen_preview_active(SimpleNamespace(), True)   # kein Fehler


# ── Payload, Geraeteliste, 2D ────────────────────────────────────────────────
def _schirm(z=2, s=2, angaben=""):
    return SimpleNamespace(fid=9, fixture_type="screen", mode_name=f"{z}x{s}",
                           channel_count=BP.kanalzahl(z, s), universe=32,
                           address=1, bildschirm_angaben=angaben, label="Screen")


class PayloadTest(unittest.TestCase):
    def test_bereiche_mit_wirksamer_stufe(self):
        from src.ui.visualizer.visualizer_service import _build_fixture_payload
        attrs = {"intensity": 255}
        farben = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]
        dimmer = [255, 128, 0, 255]
        for k, ((r, g, b), d) in enumerate(zip(farben, dimmer)):
            attrs[bereich_schluessel("color_r", k)] = r
            attrs[bereich_schluessel("color_g", k)] = g
            attrs[bereich_schluessel("color_b", k)] = b
            attrs[bereich_schluessel("intensity", k)] = d
            attrs[bereich_schluessel("strobe", k)] = 200
        p = _build_fixture_payload(_schirm(), attrs)
        self.assertEqual(len(p["heads"]), 4)
        self.assertEqual([(h["r"], h["g"], h["b"]) for h in p["heads"]], farben)
        self.assertEqual([h["i"] for h in p["heads"]], [255, 128, 0, 255])
        self.assertEqual(p["strobe_hz"], 0, "Strobe steckt schon im Bild")
        attrs["intensity"] = 0                # Master zu (z. B. BLACKOUT)
        p = _build_fixture_payload(_schirm(), attrs)
        self.assertEqual([h["i"] for h in p["heads"]], [0, 0, 0, 0])

    def test_masse_und_raster(self):
        import src.ui.visualizer.visualizer_window as VW
        a = BP.BildschirmAngaben(breite_m=4.0, hoehe_m=2.25).als_json()
        self.assertEqual(VW.bildschirm_masse(_schirm(2, 3, a)),
                         {"breiteM": 4.0, "hoeheM": 2.25, "rows": 2, "cols": 3})

    def test_alt_geraet_ohne_angaben_bekommt_standard(self):
        """Ein Bildschirm aus einer Show ohne ``bildschirm_angaben`` (leer oder
        kaputt) laedt mit Standardmassen — nie ein Fehler."""
        import src.ui.visualizer.visualizer_window as VW
        for alt in ("", "{kaputt", "[]"):
            m = VW.bildschirm_masse(_schirm(1, 1, alt))
            self.assertEqual(m, {"breiteM": 2.0, "hoeheM": 1.125, "rows": 1, "cols": 1})

    def test_2d_symbol_im_live_view(self):
        from src.ui.views import live_view as LV
        f = LV.bildschirm_glyph_form(_schirm(2, 3))
        self.assertEqual((f["zeilen"], f["spalten"]), (2, 3))
        bild = QImage(200, 200, QImage.Format.Format_ARGB32)
        bild.fill(QColor("#000000"))
        p = QPainter(bild)
        try:
            LV.FixtureRenderer.draw(p, "screen", 100, 100, 40, QColor(255, 0, 0),
                                    255, "1", matrix_form=f)
        finally:
            p.end()
        # rote Zellen im Rechteck: 2 x 3 Zellen in einer Zeile = 3 rote Laeufe
        zeile = [QColor(bild.pixel(x, 95)).red() > 150 for x in range(60, 140)]
        laeufe = sum(1 for a, b in zip([False] + zeile, zeile) if b and not a)
        self.assertEqual(laeufe, 3, zeile)


class QuelltextTest(unittest.TestCase):
    def _js(self, *teile):
        return open(os.path.join(_SCENE, *teile), encoding="utf-8").read()

    def test_screen_in_der_registry(self):
        self.assertRegex(self._js("fixtures", "registry.js"),
                         r"(?m)^\s*screen:\s*\{\s*build:.*buildScreen.*updateScreenDmx")

    def test_2d_icon_kennt_screen(self):
        self.assertIn("type === 'screen'", self._js("fixtures", "topdown_icons.js"))

    def test_app_exportiert_ziel_und_probe(self):
        app = self._js("app.js")
        self.assertIn("applyScreens", app)
        self.assertIn("registerLiveAnimation(screenBildAktiv)", app)


# ── Szene (echte Seite, offscreen) ───────────────────────────────────────────
_SIGNALE = [("fixtureAdded", (str,)), ("fixtureRemoved", (int,)),
            ("dmxBatch", (str,)), ("allFixtures", (str,)),
            ("settingsChanged", (str,)), ("viewModeChanged", (str,)),
            ("editModeChanged", (str,)), ("stageLoaded", (str,)),
            ("pixelRatioSignal", (float,))]


def _bridge_klasse():
    attrs = {n: Signal(*t) for n, t in _SIGNALE}

    @Slot()
    def requestFixtures(self):
        pass

    @Slot(result=str)
    def pollControl(self):
        return "{}"

    attrs.update(requestFixtures=requestFixtures, pollControl=pollControl,
                 requestFullResync=Signal())
    return type("MockBridgeVj1Vorschau", (QObject,), attrs)


_Bridge = _bridge_klasse()

_GERAETE = json.dumps([
    {"fid": 41, "type": "screen", "model": "screen", "label": "Screen",
     "screen": {"breiteM": 3.2, "hoeheM": 1.8, "rows": 2, "cols": 2},
     "x": 0, "y": 3, "z": 0, "rotX": 0, "rotY": 0, "rotZ": 0,
     "r": 0, "g": 0, "b": 0, "intensity": 0},
    {"fid": 42, "type": "par", "x": 4, "y": 3, "z": 0, "rotX": 0, "rotY": 0,
     "rotZ": 0, "r": 0, "g": 0, "b": 0, "intensity": 0},
])


def _pump(s):
    ende = time.monotonic() + s
    while time.monotonic() < ende:
        _app.processEvents()
        time.sleep(0.02)


class SzeneTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView
        self._view = QWebEngineView()
        try:
            self._view.page().profile().setHttpCacheType(
                QWebEngineProfile.HttpCacheType.NoCache)
        except Exception:
            pass
        st = self._view.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        self._bridge = _Bridge()
        self._kanal = QWebChannel(self._view)
        self._kanal.registerObject("bridge", self._bridge)
        self._view.page().setWebChannel(self._kanal)
        self._ok = []
        self._view.loadFinished.connect(self._ok.append)

    def tearDown(self):
        from _qt_lifecycle import destroy_webengine_view
        destroy_webengine_view(self._view, _pump)
        self._view = None

    def _eval(self, js):
        box = []
        self._view.page().runJavaScript(js, box.append)
        ende = time.monotonic() + 10
        while not box and time.monotonic() < ende:
            _app.processEvents()
            time.sleep(0.01)
        self.assertTrue(box, js)
        return box[0]

    def _warten(self, js, emit=None, s=10.0):
        ende = time.monotonic() + s
        while time.monotonic() < ende:
            if emit:
                emit()
            if self._eval(js):
                return
            time.sleep(0.05)
        self.fail(f"Timeout: {js}")

    def _info(self, fid=41):
        return json.loads(self._eval(
            f"JSON.stringify(window.__lightos.screenInfo({fid}))"))

    def test_bildschirm_in_der_szene(self):
        url = QUrl.fromLocalFile(_HTML_PATH)
        url.setQuery(f"v={int(time.time() * 1000)}&gputier=high")
        self._view.load(url)
        ende = time.monotonic() + 40
        while not self._ok and time.monotonic() < ende:
            _app.processEvents()
            time.sleep(0.05)
        self.assertTrue(self._ok and self._ok[-1])
        self._warten("!!window.__lightosAppReady")
        self._warten("typeof window.__lightos.fixtures['41'] === 'object'",
                     emit=lambda: self._bridge.allFixtures.emit(_GERAETE))

        i = self._info()
        # Ohne Registry-Eintrag: PAR-Rueckfall mit Kegel, kein isScreen.
        self.assertTrue(i["isScreen"], i)
        self.assertFalse(i["hatBeam"], "Bildschirm hat einen Lichtkegel (PAR-Rueckfall)")
        self.assertEqual((i["rows"], i["cols"], i["felder"]), (2, 2, 4))
        self.assertEqual(i["iconZellen"], 4, "2D-Icon ohne N x M Zellen")
        self.assertFalse(i["mitBild"])

        # Ohne Bild: Bereiche aus heads (Farbe x Stufe).
        heads = [{"r": 255, "g": 0, "b": 0, "i": 255}, {"r": 0, "g": 255, "b": 0, "i": 255},
                 {"r": 0, "g": 0, "b": 255, "i": 0}, {"r": 255, "g": 255, "b": 255, "i": 255}]
        batch = json.dumps([{"fid": 41, "r": 255, "g": 0, "b": 0, "intensity": 255,
                             "pan": 128, "tilt": 128, "strobe_hz": 0, "heads": heads}])
        self.assertEqual(self._eval(f"window.__lightos.applyDmx({batch}, 1)"), 1)
        f = self._info()["feldFarben"]
        self.assertGreater(f[0][0], 0.9)
        self.assertLess(f[0][1], 0.01)
        self.assertGreater(f[1][1], 0.9)
        self.assertEqual(f[2], [0, 0, 0], "Bereich mit Dimmer 0 leuchtet")

        # Bild: links rot, rechts blau (8x4), Zeile 0 oben.
        px = np.zeros((4, 8, 3), np.uint8)
        px[:, :4] = (255, 0, 0)
        px[:, 4:] = (0, 0, 255)
        e = {"fid": 41, "w": 8, "h": 4, "seq": 5, "nr": 1, "schwarz": False,
             "px": base64.b64encode(px.tobytes()).decode("ascii")}
        self.assertEqual(self._eval(f"window.__lightos.applyScreens({json.dumps([e])}, 3)"), 1)
        i = self._info()
        self.assertTrue(i["mitBild"])
        self.assertEqual((i["w"], i["h"]), (8, 4))
        self.assertEqual(i["px"]["obenLinks"], [255, 0, 0])

        # Aelteres seq und aeltere Generation werden verworfen.
        e_alt = dict(e, seq=4, px=base64.b64encode(np.zeros((4, 8, 3), np.uint8).tobytes()).decode())
        self.assertEqual(self._eval(f"window.__lightos.applyScreens({json.dumps([e_alt])}, 3)"), 0)
        self.assertEqual(self._eval(f"window.__lightos.applyScreens({json.dumps([dict(e_alt, seq=9)])}, 2)"), 0)
        self.assertEqual(self._info()["px"]["obenLinks"], [255, 0, 0])

        # Schwarz: ein Eintrag ohne Pixel -> schwarzes Bild.
        s = {"fid": 41, "w": 8, "h": 4, "seq": 6, "nr": 2, "schwarz": True}
        self.assertEqual(self._eval(f"window.__lightos.applyScreens({json.dumps([s])}, 3)"), 1)
        self.assertEqual(self._info()["px"]["mitte"], [0, 0, 0])

        # Neubau der Geraeteliste: das letzte Bild kommt wieder drauf.
        self._eval("window.__lightos.fixtures['41'] && 1")
        self._warten("window.__lightos.screenInfo(41).seq === 6")
        self._bridge.allFixtures.emit(_GERAETE)
        _pump(0.3)
        self.assertTrue(self._info()["mitBild"])

        # Der PAR daneben bleibt ein PAR.
        self.assertTrue(self._info(42)["hatBeam"])


if __name__ == "__main__":
    unittest.main()
