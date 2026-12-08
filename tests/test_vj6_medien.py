"""VJ-6: Medien-Import (vj_media) und Video im Takt auf Bildschirmen.

Geprueft (Erledigt-Kriterium aus Backlog VJ-6):

* **Import mit Hash** — gleiche Datei (auch unter anderem Namen) liegt nur
  einmal im Medien-Ordner; Metadaten, Thumbnail, Sprite 160x90-Kacheln und
  der Intra-Proxy (MJPEG, jedes Bild ein Schluesselbild) entstehen; Import
  im Hintergrund mit Fortschritt und Abbruch (nichts bleibt liegen).
* **Show-Rundreise** — Tabelle ``vj_media`` uebersteht Speichern/Laden; eine
  Show ohne Medien bleibt ohne Block, eine Alt-Show ohne Block laedt leer.
* **Strecken auf 16 Beats trifft bei 120 und 140 BPM das Ende auf der Eins.**
* **Wechsel auf Fang ohne schwarzen Frame** — der wartende Clip wird vor der
  Eins dekodiert (Gegenprobe: ohne Vorladen ist das erste Bild schwarz).
* **Neustart je Takt**, **Halten**, **fehlende Datei = schwarz + Meldung**,
  **ohne PyAV sauberer Banner** (Import gemockt), 4K-Grenze je Ausgabe,
  Abbau ohne haengende Decoder-Threads.

Das Testvideo entsteht hier per PyAV im Wegwerf-Ordner (nichts Binaeres im
Repo): Bild i ist grau mit Wert 40 + 4 * i (nie schwarz).
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import zipfile
from types import MappingProxyType
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                         # noqa: E402

av = pytest.importorskip("av")
np = pytest.importorskip("numpy")

from src.core.vj import bildschirm_profil as BP                       # noqa: E402
from src.core.vj import clipbank, ebenen, medien, video               # noqa: E402
from src.core.vj import katalog as K                                  # noqa: E402
from src.core.vj.bild import Compositor                               # noqa: E402
from src.core.vj.clip import einfacher_clip                           # noqa: E402
from src.core.vj.kanaele import BereichWerte, Plan, attr_layout       # noqa: E402
from src.core.vj.takt import FANG_RASTER                              # noqa: E402

FPS = 24
BILDER = 48                    # 2 s
VOLL = K.dmx_bereich(K.nach_schluessel("vollfarbe").id)[0]


def _warte(bedingung, timeout=8.0):
    ende = time.monotonic() + timeout
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.01)
    return bedingung()


def _testvideo(pfad: str, bilder: int = BILDER, b: int = 320, h: int = 180) -> str:
    with av.open(pfad, "w") as c:
        s = c.add_stream("mpeg4", rate=FPS)
        s.width, s.height, s.pix_fmt = b, h, "yuv420p"
        s.codec_context.options = {"qscale": "2"}
        for i in range(bilder):
            a = np.zeros((h, b, 3), np.uint8)
            a[:] = 40 + 4 * i
            for p in s.encode(av.VideoFrame.from_ndarray(a, format="rgb24")):
                c.mux(p)
        for p in s.encode():
            c.mux(p)
    return pfad


def bild_nr(bild) -> int:
    """Bildnummer aus dem Grauwert (verlustbehaftet: gerundet)."""
    return int(round((float(bild.mean()) - 40.0) / 4.0))


def _plan(fang="takt", b=64, h=36) -> Plan:
    from types import SimpleNamespace as NS
    kan = [NS(**c) for c in BP.kanaele(1, 1, True)]
    layout, lo, _hi = attr_layout(1, kan)
    return Plan(fid=1, universum=32, zeilen=1, spalten=1, layout=layout, lo=lo,
                breite=b, hoehe=h, fang_beats=FANG_RASTER[fang], ueberblend_beats=0.0)


def _werte(clip=0) -> list:
    return [BereichWerte(master=255, dimmer=255, r=255, g=255, b=255,
                         inhalt=VOLL, clip=clip, overlay=0)]


def _bank(**plaetze):
    return clipbank.BankStand(MappingProxyType({int(k[1:]): v for k, v in plaetze.items()}))


def videoclip(h: str, **param):
    c = einfacher_clip("medien", laenge_beats=16.0)
    c.ebenen[0].bloecke[0].param.update({"medien": medien.PRAEFIX + h, **param})
    return c


class _Basis(unittest.TestCase):
    """Wegwerf-Medien-Ordner + ein importiertes Testvideo je Klasse."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="lightos_vj6_")
        medien.set_media_dir_for_test(os.path.join(cls.tmp, "media"))
        cls.quelle = _testvideo(os.path.join(cls.tmp, "lauf.mp4"))
        cls.info = medien.importieren(cls.quelle)

    @classmethod
    def tearDownClass(cls):
        video.alle_stoppen(2.0)
        medien.set_media_dir_for_test(None)
        shutil.rmtree(cls.tmp, True)

    def tearDown(self):
        video.alle_stoppen(2.0)


class ImportTest(_Basis):

    def test_import_mit_hash_nur_einmal_und_alle_dateien(self):
        info = self.info
        self.assertEqual(len(info.hash), 64)
        self.assertEqual((info.bilder, info.breite, info.hoehe), (BILDER, 320, 180))
        self.assertAlmostEqual(info.fps, FPS, places=3)
        self.assertAlmostEqual(info.dauer, BILDER / FPS, delta=0.05)
        self.assertEqual(info.codec, "mpeg4")
        ordner = medien.ordner_von(info.hash)
        for n in ("original.mp4", "thumb.jpg", "sprite.jpg", "proxy.avi", "meta.json"):
            self.assertTrue(os.path.isfile(os.path.join(ordner, n)), n)
        # Gleiche Datei unter anderem Namen -> derselbe Eintrag, kein zweiter Ordner.
        kopie = shutil.copy(self.quelle, os.path.join(self.tmp, "anders.mp4"))
        vorher = len(medien.alle())
        zweit = medien.importieren(kopie)
        self.assertEqual(zweit.hash, info.hash)
        self.assertEqual(len(medien.alle()), vorher, "kein zweiter Eintrag")
        self.assertEqual([i.hash for i in medien.alle()].count(info.hash), 1)
        # Sprite: 10 Kacheln 160x90 nebeneinander, Thumbnail 160x90.
        with av.open(os.path.join(ordner, "sprite.jpg")) as c:
            f = next(c.decode(video=0))
            self.assertEqual((f.width, f.height), (160 * medien.SPRITE_KACHELN, 90))
        with av.open(os.path.join(ordner, "thumb.jpg")) as c:
            f = next(c.decode(video=0))
            self.assertEqual((f.width, f.height), (160, 90))

    def test_proxy_ist_intra_und_hat_alle_bilder(self):
        with av.open(medien.proxy_pfad(self.info.hash)) as c:
            vs = c.streams.video[0]
            self.assertEqual(vs.codec_context.name, "mjpeg")
            pakete = [p for p in c.demux(vs) if p.size]
        self.assertEqual(len(pakete), BILDER)
        self.assertTrue(all(p.is_keyframe for p in pakete), "jedes Bild ein Keyframe")

    def test_import_im_hintergrund_fortschritt_und_abbruch(self):
        zweit = _testvideo(os.path.join(self.tmp, "zwei.mp4"), bilder=30)
        auftrag = medien.ImportAuftrag(zweit)
        auftrag.abbrechen()
        auftrag.starten()
        self.assertTrue(auftrag.warten(10))
        self.assertTrue(auftrag.abgebrochen)
        self.assertIsNone(auftrag.info)
        rest = [n for n in os.listdir(medien.medien_ordner()) if n != self.info.hash]
        self.assertEqual(rest, [], "abgebrochen: nichts bleibt liegen")
        fertig = []
        auftrag = medien.ImportAuftrag(zweit, beendet=fertig.append).starten()
        self.assertTrue(auftrag.warten(20))
        self.assertEqual(auftrag.fehler, "")
        self.assertEqual(auftrag.fortschritt, 1.0)
        self.assertEqual(fertig, [auftrag])
        self.assertEqual(auftrag.info.bilder, 30)

    def test_kein_video_und_fehlende_datei_sauber_abgelehnt(self):
        with self.assertRaises(medien.ImportFehler):
            medien.importieren(os.path.join(self.tmp, "gibt_es_nicht.mp4"))
        txt = os.path.join(self.tmp, "x.txt")
        with open(txt, "w", encoding="utf-8") as f:
            f.write("kein Video")
        with self.assertRaises(medien.ImportFehler):
            medien.importieren(txt)


class ZeitmodusTest(unittest.TestCase):

    def test_strecken_16_beats_trifft_ende_auf_der_eins_bei_120_und_140_bpm(self):
        dauer = BILDER / FPS
        for bpm in (120.0, 140.0):
            s_je_beat = 60.0 / bpm
            letzte = None
            t = 0.0
            # Bilder mit 30 fps ueber zwei Durchlaeufe (32 Beats).
            while t < 32 * s_je_beat:
                beat = t / s_je_beat
                mz = video.medienzeit("strecken", beat, dauer, zeit_beats=16)
                nr = min(BILDER - 1, int(mz * FPS + 1e-6))
                if letzte is not None and beat >= 16.0 and letzte[0] < 16.0:
                    self.assertEqual(letzte[1], BILDER - 1, f"{bpm} BPM: Ende vor der Eins")
                    self.assertEqual(nr, 0, f"{bpm} BPM: Anfang auf der Eins")
                if letzte is not None and int(beat // 16) == int(letzte[0] // 16):
                    self.assertGreaterEqual(nr, letzte[1], "laeuft nur vorwaerts")
                letzte = (beat, nr)
                t += 1.0 / 30
            # Genau auf den Beats: 8 = Mitte, 16 = Anfang.
            self.assertAlmostEqual(video.medienzeit("strecken", 8.0, dauer, zeit_beats=16),
                                   dauer / 2)
            self.assertEqual(video.medienzeit("strecken", 16.0, dauer, zeit_beats=16), 0.0)

    def test_halten_und_echtzeit(self):
        self.assertAlmostEqual(video.medienzeit("halten", 7.3, 2.0, halten_bei=0.5), 1.0)
        self.assertAlmostEqual(video.medienzeit("echtzeit", 0, 2.0, echt_s=2.5), 0.5)
        self.assertAlmostEqual(video.medienzeit("echtzeit", 0, 2.0, echt_s=0.5,
                                                tempo=2.0), 1.0)


class LeserTest(_Basis):

    def _vid(self, param, beat, zeit, b=64, h=36):
        """VideoErzeuger bis das Bild zur Position wirklich da ist (Bedingung)."""
        erz = self.erz
        erg = []

        def da():
            bild = erz.bild(self.info.hash, b, h, beat, zeit, param)
            leser = erz._a
            if bild is None or leser is None:
                return False
            t = erz._zeit(param, beat, zeit, self.info.dauer)
            erz._letzt = (zeit, beat)
            if not leser.hat(t):
                return False
            erg.append(erz.bild(self.info.hash, b, h, beat, zeit, param))
            return True
        self.assertTrue(_warte(da), f"Bild bei Beat {beat} kam nicht")
        return erg[-1]

    def setUp(self):
        self.erz = video.VideoErzeuger()
        self.addCleanup(self.erz.schliessen)

    def test_neustart_je_takt(self):
        p = {"zeitmodus": "neustart", "zeit_beats": 4}
        # 120 BPM: 0,5 s je Beat. Beat 1 = 0,5 s = Bild 12; Beat 4 = Neustart.
        for beat, erwartet in ((0.0, 0), (1.0, 12), (2.0, 24), (4.0, 0), (5.0, 12)):
            bild = self._vid(p, beat, beat * 0.5)
            self.assertLessEqual(abs(bild_nr(bild) - erwartet), 1, f"Beat {beat}")

    def test_halten_zeigt_standbild(self):
        p = {"zeitmodus": "halten", "halten_bei": 0.5}
        for beat in (0.0, 3.0, 9.5):
            self.assertLessEqual(abs(bild_nr(self._vid(p, beat, beat * 0.5)) - 24), 1)

    def test_bild_in_bereichsgroesse(self):
        bild = self._vid({"zeitmodus": "halten"}, 0.0, 0.0, b=200, h=50)
        self.assertEqual(bild.shape, (50, 200, 3))

    def test_vier_k_nur_eines_je_ausgabe(self):
        NachbesserungTest._vier_k_meta(self)
        a, b = video.VideoErzeuger(), video.VideoErzeuger()
        self.addCleanup(a.schliessen)
        self.addCleanup(b.schliessen)
        a.bild(self.info.hash, 1920, 1080, 0.0, 0.0, {})
        b.bild(self.info.hash, 1920, 1080, 0.0, 0.0, {})
        self.assertEqual(a.hinweis, "")
        self.assertIn("backen", b.hinweis)
        self.assertTrue(b._b.pfad.endswith(medien.PROXY_DATEI))
        a.schliessen()
        c = video.VideoErzeuger()
        self.addCleanup(c.schliessen)
        c.bild(self.info.hash, 1920, 1080, 0.0, 0.0, {})
        self.assertEqual(c.hinweis, "", "nach dem Schliessen ist der Platz frei")


class CompositorTest(_Basis):

    def _comp(self, vorladen=True):
        comp = Compositor(_plan("takt"))
        self.addCleanup(comp.schliessen)
        bank = _bank(p1=einfacher_clip("vollfarbe"),
                     p2=videoclip(self.info.hash, zeitmodus="strecken", zeit_beats=16))
        return comp, bank

    def _video_bereit(self, comp):
        cache = comp._bereiche[0].cache
        for (sch, _iid), erz in list(cache._erzeuger.items()):
            if sch[:2] == ("c", 2) and getattr(erz, "_video", None) is not None:
                leser = erz._video._b or erz._video._a
                return leser is not None and leser.hat(0.0)
        return False

    def _langsamer_start(self):
        """Nachbesserung: Dekodieranfang realistisch verzoegern (Oeffnen und
        Springen in einer grossen Datei ~165 ms, siehe Messung) — sonst ist
        das winzige Testvideo manchmal schneller dekodiert als der Render-Takt
        nachschaut, und die Gegenprobe wackelt unter Last."""
        echt = video.BildschirmLeser._lauf

        def langsam(selbst):
            time.sleep(0.2)
            return echt(selbst)
        p = mock.patch.object(video.BildschirmLeser, "_lauf", langsam)
        p.start()
        self.addCleanup(p.stop)

    def test_wechsel_auf_fang_ohne_schwarzen_frame(self):
        self._langsamer_start()
        comp, bank = self._comp()
        comp.bild(_werte(1), 0.0, zeit=0.0, bank=bank)
        beat = 1.0
        comp.bild(_werte(2), beat, zeit=0.5, bank=bank)     # wartet auf Beat 4
        self.assertEqual(comp.clip_zustand(0)["clip_wartet"], (2, 4.0))
        self.assertTrue(_warte(lambda: (comp.bild(_werte(2), beat, zeit=0.5, bank=bank)
                                        is not None) and self._video_bereit(comp)),
                        "vor der Eins vorgeladen")
        while beat < 3.9:
            beat += 0.1
            comp.bild(_werte(2), beat, zeit=beat / 2, bank=bank)
        bild = comp.bild(_werte(2), 4.0, zeit=2.0, bank=bank)   # die Eins
        self.assertEqual(comp.clip_zustand(0)["clip"], 2)
        self.assertGreater(int(bild.mean()), 25, "erstes Bild nach dem Fang nicht schwarz")
        self.assertLessEqual(bild_nr(bild), 1)

    def test_gegenprobe_ohne_vorladen_waere_es_schwarz(self):
        self._langsamer_start()
        comp, bank = self._comp()
        with mock.patch.object(Compositor, "_vorladen", lambda *a, **k: None):
            comp.bild(_werte(1), 0.0, zeit=0.0, bank=bank)
            comp.bild(_werte(2), 1.0, zeit=0.5, bank=bank)
            bild = comp.bild(_werte(2), 4.0, zeit=2.0, bank=bank)
        self.assertEqual(int(bild.max()), 0)

    def test_fehlende_datei_schwarz_und_meldung(self):
        comp = Compositor(_plan("aus"))
        self.addCleanup(comp.schliessen)
        bank = _bank(p3=videoclip("0" * 64))
        bild = comp.bild(_werte(3), 0.0, zeit=0.0, bank=bank)
        self.assertEqual(int(bild.max()), 0)
        self.assertIn("fehlt", comp.meldungen[0])
        # Importiert, aber Dateien hier weg (andere Maschine): Name in der Meldung.
        kopie = _testvideo(os.path.join(self.tmp, "weg.mp4"), bilder=12)
        info = medien.importieren(kopie)
        ordner = medien.ordner_von(info.hash)
        for n in ("original.mp4", "proxy.avi"):
            os.remove(os.path.join(ordner, n))
        bank = _bank(p3=videoclip(info.hash))
        bild = comp.bild(_werte(3), 1.0, zeit=0.5, bank=bank)
        self.assertEqual(int(bild.max()), 0)
        self.assertIn("weg.mp4", comp.meldungen[0])

    def test_abbau_ohne_haengende_decoder_threads(self):
        comp, bank = self._comp()
        comp.bild(_werte(2), 0.0, zeit=0.0, bank=bank)
        self.assertTrue(_warte(lambda: video.laufende() >= 1))
        comp.schliessen()
        self.assertEqual(video.laufende(), 0)
        self.assertFalse([t for t in threading.enumerate()
                          if t.name == "vj-video" and t.is_alive()])

    def test_alter_clip_ohne_vj_medium_bleibt_auf_dem_alten_weg(self):
        c = einfacher_clip("medien")
        c.ebenen[0].bloecke[0].param["medien"] = "gibt_es_nicht.mp4"
        cache = ebenen.ErzeugerCache()
        bild = ebenen.clip_bild(c, 32, 18, 0.0, cache=cache)
        self.assertEqual(int(bild.max()), 0)
        self.assertIn("Medium fehlt", cache.meldung())


class OhneAvTest(_Basis):

    def test_ohne_pyav_sauberer_banner(self):
        with mock.patch.object(medien, "av_laden", return_value=None):
            with self.assertRaises(medien.ImportFehler) as fehler:
                medien.importieren(self.quelle)
            self.assertEqual(str(fehler.exception), medien.OHNE_AV)
            auftrag = medien.ImportAuftrag(self.quelle).starten()
            self.assertTrue(auftrag.warten(5))
            self.assertEqual(auftrag.fehler, medien.OHNE_AV)
            comp = Compositor(_plan("aus"))
            self.addCleanup(comp.schliessen)
            bild = comp.bild(_werte(2), 0.0, zeit=0.0,
                             bank=_bank(p2=videoclip(self.info.hash)))
            self.assertEqual(int(bild.max()), 0)
            self.assertEqual(comp.meldungen[0], medien.OHNE_AV)
            self.assertEqual(video.laufende(), 0)


# ── Show-Rundreise (echter AppState, Wegwerf-Show-DB) ──────────────────────

class ShowTest(_Basis):

    def setUp(self):
        from _fixture_quelle import frische_library
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        self.state = get_state()
        self.addCleanup(self.state.vj_beenden)

    def _speichern(self, name):
        from src.core.show.show_file import save_show
        pfad = os.path.join(self.tmp, name)
        save_show(pfad)
        with zipfile.ZipFile(pfad) as z:
            return pfad, json.loads(z.read("show.json").decode("utf-8"))

    def test_show_rundreise_und_alt_show(self):
        from src.core.show.show_file import load_show
        pfad, show = self._speichern("leer.lshow")
        self.assertNotIn("vj_media", show, "Show ohne Medien bleibt ohne Block")
        medien.aufnehmen(self.state, self.info)
        medien.aufnehmen(self.state, self.info)            # doppelt: einmal
        pfad, show = self._speichern("mit.lshow")
        self.assertEqual([m["hash"] for m in show["vj_media"]], [self.info.hash])
        medien.leeren_alle(self.state)
        load_show(pfad)
        geladen = medien.in_show(self.state)
        self.assertEqual(list(geladen), [self.info.hash])
        self.assertEqual(geladen[self.info.hash].als_dict(), self.info.als_dict())
        self.assertEqual(medien.fehlende(self.state), [])
        # Alt-Show (im Test erzeugt): Block fehlt -> keine Medien, kein Fehler.
        alt = os.path.join(self.tmp, "alt.lshow")
        with zipfile.ZipFile(pfad) as z_ein, zipfile.ZipFile(alt, "w") as z_aus:
            for n in z_ein.namelist():
                daten = z_ein.read(n)
                if n == "show.json":
                    d = json.loads(daten.decode("utf-8"))
                    d.pop("vj_media", None)
                    daten = json.dumps(d).encode("utf-8")
                z_aus.writestr(n, daten)
        load_show(alt)
        self.assertEqual(medien.in_show(self.state), {})

    def test_show_check_meldet_fehlende_datei(self):
        from src.core.show.show_file import letzte_ladehinweise, load_show
        kopie = _testvideo(os.path.join(self.tmp, "show_weg.mp4"), bilder=12)
        info = medien.importieren(kopie)
        medien.aufnehmen(self.state, info)
        pfad, _show = self._speichern("weg.lshow")
        ordner = medien.ordner_von(info.hash)
        for n in ("original.mp4", "proxy.avi"):
            os.remove(os.path.join(ordner, n))
        load_show(pfad)
        self.assertEqual([m.hash for m in medien.fehlende(self.state)], [info.hash])
        self.assertTrue(any("show_weg.mp4" in h for h in letzte_ladehinweise()))


# ── Oberflaeche: Medienauswahl und Inspektor ───────────────────────────────

def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class DialogTest(_Basis):

    def setUp(self):
        self.app = _app()

    def tearDown(self):
        from _qt_lifecycle import destroy_all_top_level_widgets
        destroy_all_top_level_widgets(self.app)
        super().tearDown()

    def _dialog(self, **kw):
        from src.ui.vj.medien_dialog import MedienDialog
        d = MedienDialog(None, **kw)
        return d

    def test_auswahl_mit_vorschau_und_import_mit_fortschritt(self):
        d = self._dialog(gewaehlt=self.info.schluessel)
        self.assertFalse(d.banner.isVisible() and not d.banner.isHidden())
        self.assertTrue(d.banner.isHidden())
        self.assertEqual(d.auswahl(), self.info.schluessel)
        self.assertIsNotNone(d.vorschau.pixmap())
        self.assertFalse(d.vorschau.pixmap().isNull(), "Sprite-Vorschau sichtbar")
        neu = _testvideo(os.path.join(self.tmp, "dialog.mp4"), bilder=20)
        d.importieren_datei(neu)
        self.assertTrue(d.import_laeuft())
        self.assertTrue(_warte(lambda: (self.app.processEvents(), not d.import_laeuft())[1],
                               20))
        self.assertIn("Importiert", d.meldung.text())
        self.assertEqual(d.info().name, "dialog.mp4")

    def test_import_abbrechen_im_dialog(self):
        d = self._dialog()
        neu = _testvideo(os.path.join(self.tmp, "abbruch.mp4"), bilder=20)
        with mock.patch.object(medien, "sha256_datei",
                               side_effect=medien.Abgebrochen()):
            d.importieren_datei(neu)
            self.assertTrue(_warte(lambda: (self.app.processEvents(),
                                            not d.import_laeuft())[1], 10))
        self.assertEqual(d.meldung.text(), "Import abgebrochen.")
        self.assertTrue(d.import_knopf.isEnabled())

    def test_ohne_pyav_banner_und_import_aus(self):
        with mock.patch.object(medien, "av_laden", return_value=None):
            d = self._dialog()
            self.assertFalse(d.banner.isHidden())
            self.assertEqual(d.banner.text(), medien.OHNE_AV)
            self.assertFalse(d.import_knopf.isEnabled())

    def test_finger_tipp_auf_uebernehmen_nimmt_medium_in_die_show(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest
        from src.core.app_state import get_state
        from src.core.show.show_file import reset_show
        reset_show()
        self.addCleanup(reset_show)
        state = get_state()
        d = self._dialog(state=state, gewaehlt=self.info.schluessel)
        d.show()
        self.assertTrue(_warte(lambda: (self.app.processEvents(), d.isVisible())[1], 3))
        dev = QTest.createTouchDevice()
        win = d.windowHandle()
        p = d.ok_knopf.mapTo(d, QPoint(d.ok_knopf.width() // 2, d.ok_knopf.height() // 2))
        QTest.touchEvent(win, dev).press(0, p, win).commit()
        QTest.touchEvent(win, dev).release(0, p, win).commit()
        self.assertTrue(_warte(lambda: (self.app.processEvents(), not d.isVisible())[1], 3))
        self.assertEqual(d.result(), d.DialogCode.Accepted)
        self.assertIn(self.info.hash, medien.in_show(state))

    def test_touch_ziele_44px(self):
        from src.ui import touch_keyboard
        with mock.patch.object(touch_keyboard, "is_touch_mode", return_value=True):
            d = self._dialog()
        for w in (d.import_knopf, d.ok_knopf, d.abbr_knopf):
            self.assertGreaterEqual(w.minimumHeight(), 44)


class InspektorTest(_Basis):

    def setUp(self):
        from src.core.app_state import get_state
        self.app = _app()
        self.state = get_state()

    def tearDown(self):
        from _qt_lifecycle import destroy_all_top_level_widgets
        destroy_all_top_level_widgets(self.app)
        super().tearDown()

    def test_video_vorlage_waehlt_medium_und_zeitmodus(self):
        from src.core.vj import vorlagen as V
        from src.ui.vj.editor_view import VjEditorView
        v = VjEditorView(self.state, uhr=lambda: 0.0)
        v.auswahl_oeffnen(V.eingebaut("medium"))
        blk = v.arbeit.daten.ebenen[0].bloecke[0]
        self.assertEqual(blk.param.get("zeitmodus"), "strecken")
        d = mock.Mock()
        d.auswahl.return_value = self.info.schluessel
        v.medium_waehlen(d)
        blk = v.arbeit.daten.ebenen[0].bloecke[0]
        self.assertEqual(blk.param["medien"], self.info.schluessel)
        self.assertIn("lauf.mp4", v.medium_feld.placeholderText())
        # Leeres Namensfeld loescht das gewaehlte Video nicht.
        v._medium_gesetzt()
        self.assertEqual(v.arbeit.daten.ebenen[0].bloecke[0].param["medien"],
                         self.info.schluessel)
        v.zeitmodus_wahl.setCurrentIndex(v.zeitmodus_wahl.findData("neustart"))
        v.zeit_beats_wahl.setCurrentIndex(v.zeit_beats_wahl.findData(4.0))
        v._zeitmodus_gewaehlt()
        blk = v.arbeit.daten.ebenen[0].bloecke[0]
        self.assertEqual((blk.param["zeitmodus"], blk.param["zeit_beats"]), ("neustart", 4.0))
        self.assertTrue(v.arbeit.dirty)


class KindprozessTest(_Basis):
    """Vorgriff auf VJ-12: der Leser laeuft in einem eigenen Prozess, der den
    Medien-Ordner nur ueber ``LIGHTOS_VJ_MEDIA_DIR`` kennt."""

    def test_leser_im_kindprozess(self):
        import subprocess
        import sys
        code = (
            "import sys, time\n"
            "from src.core.vj import video\n"
            f"h = {self.info.hash!r}\n"
            "e = video.VideoErzeuger()\n"
            "ende = time.monotonic() + 10\n"
            "b = None\n"
            "while time.monotonic() < ende:\n"
            "    b = e.bild(h, 32, 18, 8.0, 4.0, {'zeitmodus': 'strecken', 'zeit_beats': 16})\n"
            "    if b is not None and e._a is not None and e._a.hat(1.0):\n"
            "        b = e.bild(h, 32, 18, 8.0, 4.0, {'zeitmodus': 'strecken', 'zeit_beats': 16})\n"
            "        break\n"
            "    time.sleep(0.02)\n"
            "e.schliessen()\n"
            "print('BILD', int(round((float(b.mean()) - 40) / 4)), b.shape, e.meldung)\n"
        )
        wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ, LIGHTOS_VJ_MEDIA_DIR=medien.medien_ordner(),
                   PYTHONPATH=wurzel)
        erg = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", env=env, timeout=60,
                             cwd=wurzel)
        self.assertEqual(erg.returncode, 0, erg.stderr[-2000:])
        zeile = next(z for z in erg.stdout.splitlines() if z.startswith("BILD"))
        nr = int(zeile.split()[1])
        self.assertLessEqual(abs(nr - BILDER // 2), 1, zeile)     # Beat 8 von 16 = Mitte


# ── Nachbesserung nach Pruefung ────────────────────────────────────────────

class NachbesserungTest(_Basis):
    """Funde der adversarialen Pruefung (jeweils ohne Fix rot)."""

    def _vier_k_meta(self):
        meta = os.path.join(medien.ordner_von(self.info.hash), medien.META_DATEI)
        with open(meta, encoding="utf-8") as f:
            alt = f.read()

        def zurueck():
            with open(meta, "w", encoding="utf-8") as f:
                f.write(alt)
        self.addCleanup(zurueck)
        d = json.loads(alt)
        d.update(breite=3840, hoehe=2160)
        with open(meta, "w", encoding="utf-8") as f:
            json.dump(d, f)

    def test_halten_bei_100_prozent_ist_das_letzte_bild(self):
        dauer = BILDER / FPS
        t = video.medienzeit("halten", 3.0, dauer, halten_bei=1.0)
        self.assertGreater(t, dauer * 0.99, "100 % zeigte das erste Bild")
        self.assertLess(t, dauer)

    def test_puffer_bei_4k_bereich_im_speicherbudget(self):
        with mock.patch.object(video.BildschirmLeser, "_starten", lambda self: None):
            gross = video.BildschirmLeser("x", 3840, 2160, 25.0)
            klein = video.BildschirmLeser("x", 1920, 1080, 25.0)
        self.addCleanup(gross.stoppen, 0)
        self.addCleanup(klein.stoppen, 0)
        je_bild = 3840 * 2160 * 3
        # behalten: Kopf + Fenster w-2 .. w+puffer
        hoechstens = (gross.kopf_n + gross.puffer_n + 3) * je_bild
        self.assertLessEqual(hoechstens, 220 * 1024 * 1024)
        self.assertGreaterEqual(gross.puffer_n, 2)
        self.assertEqual((klein.puffer_n, klein.kopf_n),
                         (video.PUFFER_BILDER, video.KOPF_BILDER), "1080p unveraendert")

    def test_vier_k_platz_wechselt_nach_dem_fang_aufs_original(self):
        self._vier_k_meta()
        a, b = video.VideoErzeuger(), video.VideoErzeuger()
        self.addCleanup(a.schliessen)
        self.addCleanup(b.schliessen)
        a.bild(self.info.hash, 1920, 1080, 0.0, 0.0, {})
        b.bild(self.info.hash, 1920, 1080, 0.0, 0.0, {})
        self.assertIn("backen", b.hinweis)
        a.schliessen()                     # alter Clip nach dem Fang abgebaut
        with mock.patch.object(video, "QUELLE_PRUEFEN_S", 0.0):
            b.bild(self.info.hash, 1920, 1080, 0.0, 0.0, {})
        leser = b._b or b._a
        self.assertEqual(b.hinweis, "")
        self.assertFalse(leser.pfad.endswith(medien.PROXY_DATEI),
                         "bleibt nach dem Fang dauerhaft auf dem Proxy")

    def test_verworfener_4k_besitzer_blockiert_nicht(self):
        import gc
        self._vier_k_meta()
        a = video.VideoErzeuger()
        a.bild(self.info.hash, 1920, 1080, 0.0, 0.0, {})
        self.assertEqual(a.hinweis, "")
        for l_ in (a._a, a._b):
            if l_ is not None:
                l_.stoppen(1.0)
        del a, l_
        gc.collect()
        b = video.VideoErzeuger()
        self.addCleanup(b.schliessen)
        b.bild(self.info.hash, 1920, 1080, 0.0, 0.0, {})
        self.assertEqual(b.hinweis, "", "toter Besitzer haelt den 4K-Platz")

    def test_geschlossener_erzeuger_startet_keinen_leser(self):
        e = video.VideoErzeuger()
        e.schliessen()
        self.assertIsNone(e.bild(self.info.hash, 64, 36, 0.0, 0.0, {}))
        self.assertEqual(video.laufende(), 0)

    def test_show_wechsel_waehrend_des_rechnens_laesst_keinen_leser_liegen(self):
        from types import SimpleNamespace
        from src.core.vj.renderer import Renderer
        plan = _plan("aus")
        bank = _bank(p2=videoclip(self.info.hash, zeitmodus="strecken"))
        takt = SimpleNamespace(position=lambda: 0.0, modus="bus")
        r = Renderer(plan, lambda _p: (bytes(512), False, 1.0), takt=takt,
                     uhr=lambda: 0.0, bank=lambda: bank)
        self.addCleanup(r.stoppen)
        comp = r._compositor

        def rechnen(_frame, beat, **_k):
            r.show_wechsel(1)                     # GUI-Thread schliesst jetzt
            return comp.bild(_werte(2), beat, zeit=0.0, bank=bank)   # rechnet weiter
        comp.bild_aus_frame = rechnen
        r.bild_rechnen()
        self.assertTrue(_warte(lambda: video.laufende() == 0, 3.0),
                        "Leser des verworfenen Compositors laeuft weiter")

    def test_abbruch_greift_schon_beim_kopieren(self):
        quelle = os.path.join(self.tmp, "gross.bin")
        with open(quelle, "wb") as f:
            f.write(b"\0" * (12 << 20))
        ziel = os.path.join(self.tmp, "gross_kopie.bin")
        aufrufe = []

        def abbruch():
            aufrufe.append(1)
            return len(aufrufe) > 1          # nach dem ersten Stueck
        with self.assertRaises(medien.Abgebrochen):
            medien._kopieren(quelle, ziel, None, abbruch)
        self.assertLess(os.path.getsize(ziel), 12 << 20)

    def test_kaputte_stelle_startet_den_leser_nicht_endlos_neu(self):
        starts = []

        def kaputt(selbst):
            starts.append(1)
            selbst._zuletzt = np.zeros((36, 64, 3), np.uint8)   # schon etwas gezeigt
            raise av.error.InvalidDataError(1094995529, "kaputt")
        with mock.patch.object(video.BildschirmLeser, "_lauf", kaputt):
            leser = video.BildschirmLeser(self.info_pfad(), 64, 36, FPS, BILDER)
            self.addCleanup(leser.stoppen, 1.0)
            for _ in range(200):
                leser.bild(0.0)
                time.sleep(0.002)
        self.assertLessEqual(len(starts), video.FEHLER_HOECHSTENS + 1)
        self.assertIn("nicht lesbar", leser.meldung)

    def info_pfad(self):
        return medien.proxy_pfad(self.info.hash)
