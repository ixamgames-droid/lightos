"""FM-81 (Rest) — Video auf der Matrix (PyAV, gestreamt).

Alle Testvideos entstehen hier zur Laufzeit mit PyAV in einem Wegwerf-Ordner
(nichts Binaeres im Repo). Fuer pixelgenaue Erwartungen werden VERLUSTFREIE
Codecs benutzt (``png`` in MOV, ``ffv1`` in MKV) — die erwarteten Farben sind
von Hand aus dem Testbild abgeleitet. ``mpeg4`` (verlustbehaftet, wie echte
Clips) nur mit Toleranz.

Gegenprobe: auf dem Stand vor FM-81-Video lehnt ``matrix_media`` jedes Video
mit „Video wird noch nicht unterstützt" ab — jeder Test hier, der Pixel
erwartet, wird dann rot.
"""
from __future__ import annotations

import fractions
import os
import shutil
import statistics
import sys
import tempfile
import threading
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                    # noqa: E402

av = pytest.importorskip("av")
np = pytest.importorskip("numpy")

from PySide6.QtGui import QColor, QImage                         # noqa: E402
from PySide6.QtWidgets import QApplication                       # noqa: E402

from _qt_lifecycle import destroy_all_top_level_widgets          # noqa: E402

from src.core.engine import matrix_media as MM                    # noqa: E402
from src.core.engine.rgb_matrix import (RgbAlgorithm,             # noqa: E402
                                        RgbMatrixInstance)

R, G, B, W, K = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255), (0, 0, 0)


@pytest.fixture(autouse=True)
def _keine_fenster_uebrig():
    yield
    destroy_all_top_level_widgets(QApplication.instance())


def _app():
    return QApplication.instance() or QApplication([])


def _warte(bedingung, timeout=5.0):
    ende = time.monotonic() + timeout
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.01)
    return bedingung()


def _feld(zeilen) -> np.ndarray:
    return np.array(zeilen, dtype=np.uint8)


def _schreibe(pfad, bilder, fps=10, codec="png", pts_ms=None, drehung=None):
    """Video aus einer Liste von HxWx3-Feldern (uint8, RGB)."""
    h, w = bilder[0].shape[:2]
    pix = {"png": "rgb24", "ffv1": "bgr0"}.get(codec, "yuv420p")
    with av.open(pfad, "w") as c:
        s = c.add_stream(codec, rate=fps)
        s.width, s.height, s.pix_fmt = w, h, pix
        if pts_ms is not None:
            s.codec_context.time_base = fractions.Fraction(1, 1000)
        if drehung is not None:
            s.set_display_rotation(drehung)
        for i, a in enumerate(bilder):
            f = av.VideoFrame.from_ndarray(np.ascontiguousarray(a), format="rgb24")
            if pts_ms is not None:
                f.pts = pts_ms[i]
                f.time_base = fractions.Fraction(1, 1000)
            for p in s.encode(f):
                c.mux(p)
        for p in s.encode():
            c.mux(p)
    return pfad


def _einfarbig(farbe, w=8, h=6):
    a = np.zeros((h, w, 3), np.uint8)
    a[:] = farbe
    return a


def _nah(a, b, tol=10):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


class _Basis(unittest.TestCase):

    def setUp(self):
        _app()
        self.ordner = tempfile.mkdtemp(prefix="lightos_fm81_video_")
        self.addCleanup(shutil.rmtree, self.ordner, ignore_errors=True)
        MM.set_media_dir_for_test(os.path.join(self.ordner, "medien"))
        self.addCleanup(MM.set_media_dir_for_test, None)

    def _video(self, name, bilder, **kw) -> str:
        _schreibe(os.path.join(MM.media_dir(), name), bilder, **kw)
        return name

    def _matrix(self, cols, rows, **params) -> RgbMatrixInstance:
        m = RgbMatrixInstance("Video", cols=cols, rows=rows,
                              fixture_grid=list(range(1, cols * rows + 1)),
                              algorithm=RgbAlgorithm.MEDIA)
        m.matrix_speed = 1.0
        m.params.update(params)
        return m

    def _erg(self, m):
        return MM.bilder(m.params.get("media_path", ""), m.cols, m.rows,
                         m.params.get("media_fit", "fit"),
                         m.params.get("media_rotation", "0"))

    def _render_bei(self, m, t, timeout=5.0):
        """Rendert zur Medienzeit t, bis das passende Bild im Puffer liegt
        (der Leser dekodiert im Hintergrund; der Render-Takt wartet nie)."""
        # Medienzeit wie in RgbMatrixInstance._render_media
        tm = t / (float(m.matrix_speed) or 1.0) * max(0.0, float(m.params.get("media_tempo", 1.0)))

        def da():
            m._render(t)
            leser = self._erg(m).video
            if leser is None:
                return True                       # Meldung statt Video
            with leser._lock:
                g = leser.gesamt
                tt = tm % g if (g and m.params.get("media_loop", True)) else max(tm, 0.0)
                if g and not m.params.get("media_loop", True):
                    tt = min(max(tm, 0.0), g * (1 - 1e-9))
                return leser._suche(tt) is not None
        self.assertTrue(_warte(da, timeout), f"kein Bild bei t={t}")
        return m._render(t)


# ── Grundlauf: Pixel, Bildwechsel, Schleife, Tempo, Helligkeit ──────────────

class VideoGrundlaufTest(_Basis):

    def _rgb3(self):
        return self._video("rgb.mov", [_einfarbig(R), _einfarbig(G), _einfarbig(B)])

    def test_bildwechsel_pixelgenau(self):
        rel = self._rgb3()
        m = self._matrix(4, 3, media_path=rel, media_fit="stretch")
        self.assertEqual(self._render_bei(m, 0.0), [R] * 12)
        self.assertEqual(m.medien_meldung, "")
        self.assertEqual(self._render_bei(m, 0.15), [G] * 12)
        self.assertEqual(self._render_bei(m, 0.25), [B] * 12)
        leser = self._erg(m).video
        self.assertTrue(_warte(lambda: leser.gesamt is not None))
        self.assertAlmostEqual(leser.gesamt, 0.3, places=3)

    def test_schleife_tempo_und_ende(self):
        rel = self._rgb3()
        m = self._matrix(2, 2, media_path=rel)
        self._render_bei(m, 0.25)
        self.assertTrue(_warte(lambda: self._erg(m).video.gesamt is not None))
        self.assertEqual(self._render_bei(m, 0.35)[0], R)       # Schleife
        self.assertEqual(self._render_bei(m, 0.45)[0], G)
        m.params["media_tempo"] = 2.0                           # 0.075 s -> 0.15 s
        self.assertEqual(self._render_bei(m, 0.075)[0], G)
        m.params["media_tempo"] = 1.0
        m.params["media_loop"] = False                          # letztes Bild bleibt
        self.assertEqual(self._render_bei(m, 5.0)[0], B)
        self.assertEqual(self._render_bei(m, -1.0)[0], R)

    def test_rueckwaerts_mit_schleife(self):
        rel = self._rgb3()
        m = self._matrix(2, 2, media_path=rel)
        self._render_bei(m, 0.25)
        self.assertTrue(_warte(lambda: self._erg(m).video.gesamt is not None))
        # Phase laeuft rueckwaerts: -0.05 s == 0.25 s in der Schleife
        self.assertEqual(self._render_bei(m, -0.05)[0], B)
        self.assertEqual(self._render_bei(m, -0.15)[0], G)

    def test_helligkeit_nur_farbe(self):
        rel = self._video("w.mov", [_einfarbig(W)])
        m = self._matrix(2, 2, media_path=rel, media_brightness=0.5)
        self.assertEqual(self._render_bei(m, 0.0), [(127, 127, 127)] * 4)

    def test_kurzes_video_liegt_danach_ganz_im_speicher(self):
        rel = self._rgb3()
        m = self._matrix(3, 3, media_path=rel)
        self._render_bei(m, 0.0)
        leser = self._erg(m).video
        self.assertTrue(_warte(lambda: leser.komplett))
        self.assertTrue(_warte(lambda: not leser.laeuft()))      # Thread fertig
        self.assertEqual(leser.verworfen, 0)
        self.assertIn("ganz im Speicher", leser.beschreibung())

    def test_show_speichern_laden(self):
        from src.core.app_state import get_state
        from src.core.show.show_file import load_show, reset_show, save_show
        reset_show()
        self.addCleanup(reset_show)
        state = get_state()
        rel = self._rgb3()
        state.function_manager.add(self._matrix(2, 2, media_path=rel, media_tempo=2.0,
                                                media_rotation="90", media_loop=False))
        pfad = os.path.join(self.ordner, "video.lshow")
        save_show(pfad)
        reset_show()
        ok, msg = load_show(pfad)
        self.assertTrue(ok, msg)
        n = [f for f in state.function_manager.all() if f.name == "Video"][0]
        self.assertEqual((n.params["media_path"], n.params["media_tempo"],
                          n.params["media_rotation"], n.params["media_loop"]),
                         (rel, 2.0, "90", False))
        n.matrix_speed = 1.0
        self.assertEqual(self._render_bei(n, 0.075)[0], G)     # Tempo 2
        self.assertEqual(self._render_bei(n, 9.0)[0], B)       # ohne Schleife
        import zipfile
        if zipfile.is_zipfile(pfad):                           # Video nicht in der Show
            with zipfile.ZipFile(pfad) as zf:
                self.assertFalse([e for e in zf.namelist() if e.endswith(".mov")])

    def test_verlustbehaftetes_mpeg4_mit_toleranz(self):
        bilder = [_einfarbig(c, 64, 48) for c in (R, G, B)] * 2
        rel = self._video("echt.mp4", bilder, codec="mpeg4")
        m = self._matrix(4, 3, media_path=rel, media_fit="fill")
        self.assertTrue(_nah(self._render_bei(m, 0.05)[5], R))
        self.assertTrue(_nah(self._render_bei(m, 0.15)[5], G))
        self.assertTrue(_nah(self._render_bei(m, 0.25)[5], B))


# ── Geometrie wie Bild/GIF ───────────────────────────────────────────────────

class VideoGeometrieTest(_Basis):

    BILD = [[R, G, B],
            [W, K, R]]          # 3 breit, 2 hoch — wie test_fm81_medien_matrix

    def _png(self, name, zeilen):
        h, w = len(zeilen), len(zeilen[0])
        img = QImage(w, h, QImage.Format.Format_RGB32)
        for y, zeile in enumerate(zeilen):
            for x, c in enumerate(zeile):
                img.setPixelColor(x, y, QColor(*c))
        self.assertTrue(img.save(os.path.join(MM.media_dir(), name), "PNG"))
        return name

    def test_drehung_wie_bild(self):
        rel = self._video("b.mov", [_feld(self.BILD)])
        m90 = self._matrix(2, 3, media_path=rel, media_rotation="90")
        self.assertEqual(self._render_bei(m90, 0.0), [W, R, K, G, R, B])
        m180 = self._matrix(3, 2, media_path=rel, media_rotation="180")
        self.assertEqual(self._render_bei(m180, 0.0), [R, K, W, B, G, R])
        m270 = self._matrix(2, 3, media_path=rel, media_rotation="270")
        self.assertEqual(self._render_bei(m270, 0.0), [B, R, G, K, R, W])

    def test_einpassen_fuellen_strecken_gleich_wie_bild(self):
        """Dasselbe Motiv als PNG und als Video: jede Einpassung/Drehung muss
        dieselben Pixel ergeben (Bloecke so gewaehlt, dass jede Zielzelle eine
        einfarbige Flaeche trifft — Skalierverfahren spielen dann keine Rolle)."""
        a = np.zeros((16, 32, 3), np.uint8)       # 32 x 16: links rot, rechts blau
        a[:, :16] = R
        a[:, 16:] = B
        rel_v = self._video("m.mov", [a])
        rel_b = self._png("m.png", a.tolist())
        for cols, rows in ((4, 4), (8, 2), (2, 8), (4, 1)):
            for fit in MM.FIT_OPTIONS:
                for dreh in ("0", "90", "180", "270"):
                    mb = self._matrix(cols, rows, media_path=rel_b, media_fit=fit,
                                      media_rotation=dreh)
                    mv = self._matrix(cols, rows, media_path=rel_v, media_fit=fit,
                                      media_rotation=dreh)
                    MM.vorbereiten(rel_b, cols, rows, fit, dreh, warten=5)
                    erwartet = mb._render(0.0)
                    ist = self._render_bei(mv, 0.0)
                    # Gemittelte Randfaelle (ein Pixel aus rot+blau) runden Qt
                    # und libswscale um 1 verschieden — Geometrie ist exakt.
                    self.assertTrue(all(_nah(a, b, 1) for a, b in zip(ist, erwartet)),
                                    (cols, rows, fit, dreh, ist, erwartet))

    def test_drehung_aus_metadaten_wie_autotransform(self):
        """Handy hochkant: Display-Matrix „90° im Uhrzeigersinn" wird vor der
        eigenen Drehung angewandt (wie setAutoTransform bei Bildern)."""
        a = _feld([[R, K, K, K],
                   [R, K, K, K]])               # linke Spalte rot
        rel = self._video("hoch.mov", [a], drehung=-90)
        m = self._matrix(2, 4, media_path=rel, media_fit="stretch")
        # 90° im Uhrzeigersinn: die linke Spalte wird zur oberen Zeile
        self.assertEqual(self._render_bei(m, 0.0), [R, R] + [K] * 6)

    def test_sehr_hohe_aufloesung(self):
        a = np.zeros((1080, 1920, 3), np.uint8)
        a[:, :960] = G
        a[:, 960:] = B
        rel = self._video("fullhd.mov", [a, a])
        m = self._matrix(20, 40, media_path=rel, media_fit="fill")
        px = self._render_bei(m, 0.0)
        self.assertEqual(len(px), 800)
        self.assertEqual(px[0], G)
        self.assertEqual(px[19], B)

    def test_zu_grosse_quelle_meldet_statt_zu_rechnen(self):
        rel = self._video("gross.mov", [_einfarbig(R, 64, 48)])
        alt = MM.MAX_QUELL_PIXEL
        MM.MAX_QUELL_PIXEL = 64 * 48 - 1
        self.addCleanup(setattr, MM, "MAX_QUELL_PIXEL", alt)
        self.assertIn("zu groß", MM.pruefen(os.path.join(MM.media_dir(), rel)))
        m = self._matrix(2, 2, media_path=rel)
        self.assertTrue(_warte(lambda: (m._render(0.0), "zu groß" in m.medien_meldung)[1]))
        self.assertEqual(m._render(0.0), [K] * 4)


# ── Zeitachse: variable Bildrate ─────────────────────────────────────────────

class VideoZeitTest(_Basis):

    def test_variable_bildrate(self):
        bilder = [_einfarbig(c) for c in (R, G, B, W)]
        rel = self._video("vfr.mkv", bilder, codec="ffv1", pts_ms=[0, 100, 400, 500])
        m = self._matrix(2, 2, media_path=rel)
        self.assertEqual(self._render_bei(m, 0.05)[0], R)
        self.assertEqual(self._render_bei(m, 0.25)[0], G)    # G gilt 100..400 ms
        self.assertEqual(self._render_bei(m, 0.39)[0], G)
        self.assertEqual(self._render_bei(m, 0.45)[0], B)
        self.assertEqual(self._render_bei(m, 0.55)[0], W)

    def test_hohe_bildrate_wird_ausgeduennt(self):
        """120 B/s: mehr als MAX_BILDRATE wird nicht abgelegt (Ausgabe 44 Hz)."""
        bilder = [_einfarbig((i, 0, 0)) for i in range(120)]
        rel = self._video("schnell.mov", bilder, fps=120)
        m = self._matrix(2, 2, media_path=rel)
        self._render_bei(m, 0.0)
        leser = self._erg(m).video
        self.assertTrue(_warte(lambda: leser.komplett))
        self.assertEqual(len(leser._starts), int(MM.MAX_BILDRATE))   # je Fenster eins
        # Zeitlich trotzdem richtig: bei 0,5 s laeuft ein Bild um Nummer 60
        self.assertLess(abs(self._render_bei(m, 0.5)[0][0] - 60), 3)


# ── Speicher: lange Videos werden gestreamt ──────────────────────────────────

class VideoStreamTest(_Basis):

    def _deckel(self, **werte):
        for k, v in werte.items():
            alt = getattr(MM, k)
            setattr(MM, k, v)
            self.addCleanup(setattr, MM, k, alt)

    def test_deckel_haelt_und_bilder_stimmen(self):
        # 4 s bei 50 B/s, Bildnummer im Rotkanal; Deckel = 40 Bilder eines 4x2-Rasters
        bilder = [_einfarbig((i, 255 - i, 0)) for i in range(200)]
        rel = self._video("lang.mkv", bilder, fps=50, codec="ffv1")
        bild_bytes = 4 * 2 * 3
        self._deckel(VIDEO_SPEICHER=40 * bild_bytes, VORLAUF_S=0.2, KOPF_S=0.1,
                     NACHLAUF_S=0.05, SPRUNG_S=0.2)
        m = self._matrix(4, 2, media_path=rel, media_fit="stretch")
        leser = None
        hoechst = 0
        for schritt in range(0, 260, 7):           # einmal durch und ueber das Ende
            t = schritt * 0.02
            px = self._render_bei(m, t)
            leser = self._erg(m).video
            hoechst = max(hoechst, leser._belegt)
            erwartet = int(round((t % 4.0) / 0.02)) if t >= 4.0 else schritt
            self.assertLessEqual(abs(px[0][0] - erwartet % 200), 1, (t, px[0]))
        self.assertFalse(leser.komplett)
        self.assertGreater(leser.verworfen, 0)
        # Deckel + hoechstens das geschuetzte Fenster (Vorlauf/Nachlauf/Sprung)
        fenster = int((0.2 + 0.2 + 0.05) * 50 + 3) * bild_bytes
        self.assertLessEqual(hoechst, MM.VIDEO_SPEICHER + fenster)

    def test_container_ohne_genauen_index(self):
        """MPEG-PS/-TS und AVI landen beim Springen gern hinter dem Ziel und
        beginnen nicht bei 0 — trotzdem das richtige Bild, ohne Sprung-Schleife."""
        for name, codec, fmt in (("x.mpg", "mpeg1video", "mpeg"),
                                 ("x.ts", "mpeg2video", "mpegts"),
                                 ("x.avi", "mpeg4", "avi")):
            pfad = os.path.join(MM.media_dir(), name)
            with av.open(pfad, "w", format=fmt) as c:
                s = c.add_stream(codec, rate=25)
                s.width, s.height, s.pix_fmt = 64, 48, "yuv420p"
                s.codec_context.gop_size = 50
                for i in range(250):
                    a = np.zeros((48, 64, 3), np.uint8)
                    a[:, :, 0] = i
                    for p in s.encode(av.VideoFrame.from_ndarray(a, format="rgb24")):
                        c.mux(p)
                for p in s.encode():
                    c.mux(p)
            alt = MM.VIDEO_SPEICHER
            MM.VIDEO_SPEICHER = 30 * 12
            self.addCleanup(setattr, MM, "VIDEO_SPEICHER", alt)
            m = self._matrix(2, 2, media_path=name, media_fit="stretch")
            for t in (0.0, 6.0, 2.0, 9.5, 0.3):
                self.assertLessEqual(abs(self._render_bei(m, t)[0][0] - t * 25), 6, (name, t))
            self.assertLess(self._erg(m).video.spruenge, 20, name)
            MM.leeren()

    def test_sprung_weit_nach_vorn_und_zurueck(self):
        bilder = [_einfarbig((i, 0, 0)) for i in range(200)]
        rel = self._video("lang.mkv", bilder, fps=50, codec="ffv1")
        self._deckel(VIDEO_SPEICHER=30 * 12, VORLAUF_S=0.2, KOPF_S=0.1)
        m = self._matrix(2, 2, media_path=rel)
        for t in (0.0, 3.0, 1.0, 3.9, 0.5):
            self.assertLessEqual(abs(self._render_bei(m, t)[0][0] - round(t * 50)), 1, t)
        self.assertGreater(self._erg(m).video.spruenge, 0)


# ── Fehlerfaelle ─────────────────────────────────────────────────────────────

class VideoFehlerTest(_Basis):

    def test_defekte_datei(self):
        pfad = os.path.join(MM.media_dir(), "kaputt.mp4")
        with open(pfad, "wb") as f:
            f.write(b"\x00\x00\x00\x18ftypmp42" + os.urandom(2000))
        self.assertIn("Video nicht lesbar", MM.pruefen(pfad))
        m = self._matrix(2, 2, media_path="kaputt.mp4")
        self.assertTrue(_warte(lambda: (m._render(0.0), "nicht lesbar" in m.medien_meldung)[1]))
        self.assertEqual(m._render(0.0), [K] * 4)
        self.assertNotIn(os.sep + "kaputt", m.medien_meldung)   # kein voller Pfad

    def test_unbekanntes_format_nennt_den_ausweg(self):
        """Bildspur ohne Dekoder: verstaendliche Meldung samt Umwandeln-Tipp in
        beiden Import-Wegen, kein roher Programmfehler."""
        from src.core.vj import medien as VM
        pfad = os.path.join(self.ordner, "alt.avi")
        _schreibe(pfad, [_einfarbig(R, 32, 32)] * 3, codec="mpeg4")
        roh = open(pfad, "rb").read()
        self.assertIn(b"FMP4", roh)
        ziel = os.path.join(MM.media_dir(), "alt.avi")
        with open(ziel, "wb") as f:
            f.write(roh.replace(b"FMP4", b"QQ42"))
        text = MM.pruefen(ziel)
        self.assertIn("alt.avi", text)
        self.assertIn("H.264", text)
        self.assertNotIn("NoneType", text)
        m = self._matrix(2, 2, media_path="alt.avi")
        self.assertTrue(_warte(lambda: (m._render(0.0), "H.264" in m.medien_meldung)[1]),
                        m.medien_meldung)
        VM.set_media_dir_for_test(os.path.join(self.ordner, "vj"))
        self.addCleanup(VM.set_media_dir_for_test, None)
        with self.assertRaises(VM.ImportFehler) as f:
            VM.importieren(ziel)
        self.assertIn("H.264", str(f.exception))

    def test_abgeschnittene_datei_spielt_was_da_ist(self):
        bilder = [_einfarbig(c, 64, 48) for c in (R, G, B)] * 5
        pfad = _schreibe(os.path.join(self.ordner, "voll.mp4"), bilder, codec="mpeg4")
        daten = open(pfad, "rb").read()
        with open(os.path.join(MM.media_dir(), "halb.mp4"), "wb") as f:
            f.write(daten[: len(daten) // 2])
        m = self._matrix(2, 2, media_path="halb.mp4")
        ok = _warte(lambda: (m._render(0.0), m.medien_meldung != "Video wird geladen …")[1])
        self.assertTrue(ok)
        # Entweder ein Bild oder eine klare Meldung — nie ein Absturz.
        px = m._render(0.0)
        self.assertEqual(len(px), 4)
        self.assertTrue(m.medien_meldung == "" or "Video" in m.medien_meldung)

    def test_video_ohne_bilder(self):
        for name, codec, fmt in (("leer.mp4", "mpeg4", "yuv420p"),
                                 ("leer.mkv", "ffv1", "bgr0")):
            pfad = os.path.join(MM.media_dir(), name)
            with av.open(pfad, "w") as c:
                s = c.add_stream(codec, rate=10)
                s.width, s.height, s.pix_fmt = 16, 16, fmt
                c.start_encoding()
            self.assertNotEqual(MM.pruefen(pfad), "", name)
            m = self._matrix(2, 2, media_path=name)
            self.assertTrue(_warte(lambda: (m._render(0.0), "Video" in m.medien_meldung
                                            and "geladen" not in m.medien_meldung)[1]), name)
            self.assertEqual(m._render(0.0), [K] * 4)

    def test_pruefen_gutes_video(self):
        pfad = _schreibe(os.path.join(self.ordner, "gut.mp4"),
                         [_einfarbig(R, 32, 32)] * 3, codec="mpeg4")
        self.assertEqual(MM.pruefen(pfad), "")


class OhneAvTest(_Basis):
    """PyAV fehlt (Quelltext-Installation ohne Paket, Windows-Setup): Video
    meldet klar, Bild/GIF laufen weiter, kein Absturz."""

    def setUp(self):
        super().setUp()
        self.rel_v = self._video("clip.mov", [_einfarbig(R)])
        alt = sys.modules.get("av")
        sys.modules["av"] = None                 # import av -> ImportError
        self.addCleanup(sys.modules.__setitem__, "av", alt)

    def test_video_meldet_bild_geht_weiter(self):
        m = self._matrix(2, 2, media_path=self.rel_v)
        self.assertTrue(_warte(lambda: (m._render(0.0), "PyAV" in m.medien_meldung)[1]))
        self.assertEqual(m._render(0.0), [K] * 4)
        self.assertIn("PyAV", MM.pruefen(os.path.join(MM.media_dir(), self.rel_v)))
        img = QImage(2, 2, QImage.Format.Format_RGB32)
        img.fill(QColor(*G))
        self.assertTrue(img.save(os.path.join(MM.media_dir(), "g.png"), "PNG"))
        mb = self._matrix(2, 2, media_path="g.png")
        MM.vorbereiten("g.png", 2, 2, warten=5)
        self.assertEqual(mb._render(0.0), [G] * 4)

    def test_show_mit_video_laden(self):
        from src.core.app_state import get_state
        from src.core.show.show_file import load_show, reset_show, save_show
        reset_show()
        self.addCleanup(reset_show)
        state = get_state()
        state.function_manager.add(self._matrix(2, 2, media_path=self.rel_v,
                                                media_tempo=1.5))
        pfad = os.path.join(self.ordner, "video.lshow")
        save_show(pfad)
        reset_show()
        ok, msg = load_show(pfad)
        self.assertTrue(ok, msg)
        n = [f for f in state.function_manager.all() if f.name == "Video"][0]
        self.assertEqual(n.params["media_path"], self.rel_v)
        self.assertTrue(_warte(lambda: (n._render(0.0), "PyAV" in n.medien_meldung)[1]))
        self.assertEqual(n._render(0.0), [K] * 4)


# ── Render-Takt und Thread-Abbau ─────────────────────────────────────────────

def _video_threads():
    return [t for t in threading.enumerate() if t.name == "matrix-video" and t.is_alive()]


class VideoTaktTest(_Basis):

    def test_render_blockiert_nie_auch_bei_belegter_sperre(self):
        rel = self._video("rgb.mov", [_einfarbig(c) for c in (R, G, B)])
        m = self._matrix(2, 2, media_path=rel)
        self.assertEqual(self._render_bei(m, 0.0)[0], R)
        leser = self._erg(m).video
        with leser._lock:                         # Dekoder „haelt" die Sperre
            t0 = time.perf_counter()
            px = m._render(0.15)
            dauer = time.perf_counter() - t0
        self.assertLess(dauer, 0.05)
        self.assertEqual(px[0], R)                # zuletzt gezeigtes Bild
        self.assertEqual(self._render_bei(m, 0.15)[0], G)

    def test_threads_enden_bei_show_wechsel_und_leeren(self):
        from src.core.show.show_file import reset_show
        bilder = [_einfarbig((i, 0, 0)) for i in range(200)]
        rel = self._video("lang.mkv", bilder, fps=50, codec="ffv1")
        alt = MM.VIDEO_SPEICHER
        MM.VIDEO_SPEICHER = 20 * 12               # erzwingt Streamen (Thread bleibt)
        self.addCleanup(setattr, MM, "VIDEO_SPEICHER", alt)
        m = self._matrix(2, 2, media_path=rel)
        self._render_bei(m, 0.0)
        self.assertTrue(_video_threads())
        reset_show()
        self.assertTrue(_warte(lambda: not _video_threads(), 3.0))
        # Danach: neuer Leser, laeuft wieder
        self.assertLessEqual(abs(self._render_bei(m, 1.0)[0][0] - 50), 1)
        MM.leeren()
        self.assertTrue(_warte(lambda: not _video_threads(), 3.0))

    def test_leerlauf_beendet_thread_neustart_beim_naechsten_abruf(self):
        bilder = [_einfarbig((i, 0, 0)) for i in range(200)]
        rel = self._video("lang.mkv", bilder, fps=50, codec="ffv1")
        for k, v in (("VIDEO_SPEICHER", 20 * 12), ("LEERLAUF_S", 0.3)):
            alt = getattr(MM, k)
            setattr(MM, k, v)
            self.addCleanup(setattr, MM, k, alt)
        m = self._matrix(2, 2, media_path=rel)
        self._render_bei(m, 0.0)
        leser = self._erg(m).video
        self.assertTrue(_warte(lambda: not leser.laeuft(), 3.0))
        self.assertLessEqual(abs(self._render_bei(m, 2.0)[0][0] - 100), 1)
        self.assertIs(self._erg(m).video, leser)

    def test_hoechstens_max_video_leser(self):
        rel = self._video("rgb.mov", [_einfarbig(c) for c in (R, G, B)])
        leser = []
        for n in range(MM.MAX_VIDEO_LESER + 2):
            leser.append(MM.bilder(rel, 2 + n, 2).video)
        aktiv = [v for v in MM._cache.values() if isinstance(v, MM._VideoLeser)]
        self.assertEqual(len(aktiv), MM.MAX_VIDEO_LESER)
        self.assertTrue(leser[0]._stopp and leser[1]._stopp)
        self.assertTrue(_warte(lambda: not leser[0].laeuft(), 3.0))


class EditorTest(_Basis):
    """Editor: Video waehlen (Status nennt das Video), Dateifilter, ohne PyAV
    wird nichts kopiert."""

    def _ansicht(self):
        from src.ui.views.rgb_matrix_view import RgbMatrixView
        v = RgbMatrixView()
        self.addCleanup(v.deleteLater)
        m = RgbMatrixInstance("M", cols=4, rows=3)
        m.algorithm = RgbAlgorithm.MEDIA
        v._current = m
        v._load_ui(m)
        return v, m

    def test_video_waehlen_status_und_filter(self):
        from src.ui.views.rgb_matrix_view import _medien_filter
        for endung in (".mp4", ".mov", ".webm", ".mkv", ".avi", ".png", ".gif"):
            self.assertIn("*" + endung, _medien_filter())
        quelle = _schreibe(os.path.join(self.ordner, "clip.mov"),
                           [_einfarbig(c) for c in (R, G, B)])
        v, m = self._ansicht()
        self.assertEqual(v.medium_setzen(quelle), "clip.mov")
        self.assertEqual(m.params["media_path"], "clip.mov")
        self.assertTrue(_warte(lambda: (QApplication.processEvents(),
                                        "Video 8 x 6" in v._medien_status.text())[1]))

    def test_ohne_av_wird_nichts_uebernommen(self):
        quelle = _schreibe(os.path.join(self.ordner, "clip.mov"), [_einfarbig(R)])
        alt = sys.modules.get("av")
        sys.modules["av"] = None
        self.addCleanup(sys.modules.__setitem__, "av", alt)
        v, m = self._ansicht()
        self.assertEqual(v.medium_setzen(quelle), "")
        self.assertIn("PyAV", v._medien_status.text())
        self.assertEqual(os.listdir(MM.media_dir()), [])


class PaketTest(unittest.TestCase):
    """PyAV steht gepinnt in requirements.txt, ist aber bewusst NICHT im
    Windows-Setup (libx264/libx265 in den Wheels stehen unter der GPL)."""

    def test_gepinnt_und_aus_dem_setup_gehalten(self):
        wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(wurzel, "requirements.txt"), encoding="utf-8") as f:
            zeilen = [z.split("#", 1)[0].strip() for z in f]
        self.assertIn("av==18.1.1", zeilen)
        sys.path.insert(0, os.path.join(wurzel, "packaging", "windows"))
        try:
            import bundle_inhalt
            import fremdkomponenten
        finally:
            sys.path.pop(0)
        self.assertIn("av", fremdkomponenten.NICHT_IM_BUNDLE)
        self.assertNotIn("av", fremdkomponenten.PAKETE)
        self.assertIn("GPL", fremdkomponenten.NICHT_IM_BUNDLE["av"])
        # „nicht im Bundle" gilt nur, wenn PyInstaller es auch auslaesst —
        # matrix_media importiert av (im Thread), ohne EXCLUDES kaeme es mit.
        self.assertIn("av", bundle_inhalt.EXCLUDES)
        self.assertIn("av", __import__("src.core.selbsttest",
                                       fromlist=["x"]).OPTIONALE_MODULE)


class MessungTest(_Basis):
    """Bildzeit auf einem 20 x 40-Panel waehrend der Leser dekodiert.

    Gemessen wird ``_render`` (das, was der 44-Hz-Ausgabe-Thread je Frame fuer
    diese Matrix tut) in einem Takt-Lauf ueber ein 3-s-Video, dazu die Zeit des
    Lesers je dekodiertem Bild. Die Grenzen sind grosszuegig (CI-Rechner sind
    langsam); die Werte stehen mit ``-s`` in der Ausgabe."""

    def test_bildzeit_20x40(self):
        bilder = []
        for i in range(90):                         # 3 s bei 30 B/s, 320 x 240
            a = np.zeros((240, 320, 3), np.uint8)
            a[:, :, 0] = (np.arange(320) + i * 4) % 256
            a[:, :, 1] = (np.arange(240)[:, None] * 2 + i) % 256
            a[:, :, 2] = i * 2
            bilder.append(a)
        rel = self._video("mess.mp4", bilder, fps=30, codec="mpeg4")
        m = self._matrix(20, 40, media_path=rel, media_fit="fill")
        self._render_bei(m, 0.0)
        zeiten = []
        t_start = time.monotonic()
        while time.monotonic() - t_start < 1.5:      # Echtzeit-Takt ~44 Hz
            t = time.monotonic() - t_start
            t0 = time.perf_counter()
            px = m._render(t)
            zeiten.append(time.perf_counter() - t0)
            self.assertEqual(len(px), 800)
            time.sleep(1 / 44)
        leser = self._erg(m).video
        median = statistics.median(zeiten) * 1000
        hoechst = max(zeiten) * 1000
        je_bild = leser.dekodier_s / max(1, leser.dekodiert) * 1000
        print(f"\n[FM-81 Messung] 20x40, 320x240 mpeg4 30 B/s: Render median "
              f"{median:.3f} ms, max {hoechst:.3f} ms ({len(zeiten)} Takte); "
              f"Leser {je_bild:.2f} ms je Bild ({leser.dekodiert} Bilder)")
        self.assertLess(median, 2.0)
        self.assertLess(hoechst, 22.7)               # Budget eines 44-Hz-Frames
        self.assertLess(je_bild, 1000 / 30)          # schneller als Echtzeit


if __name__ == "__main__":
    unittest.main()
