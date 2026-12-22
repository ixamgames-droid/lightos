"""FM-81 — Abspielart, Farbkorrektur und Kamerafahrt der Matrix-Medien.

Echte Dateien im Wegwerf-Ordner; geprueft wird, was der Matrix-Effekt rendert.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                    # noqa: E402
from PySide6.QtGui import QColor, QImage                         # noqa: E402

from src.core.engine import matrix_media as MM                    # noqa: E402
from src.core.engine import rgb_matrix as RM                      # noqa: E402
from src.core.engine.farbkorrektur import (korrigieren,             # noqa: E402
                                           korrigieren_schnell)
from src.core.engine.rgb_matrix_meta import ALGO_META, visible_specs  # noqa: E402
from src.ui.virtualconsole.vc_effect_meta import OPTION_LABELS_BY_KEY  # noqa: E402
import test_fm81_medien_matrix as basis                           # noqa: E402

MEDIA = RM.RgbAlgorithm.MEDIA


class _Fall(basis._Basis):

    def _render(self, m, t):
        """Bild zur Zeit ``t`` (Schritte/s = 1, also Phase = Sekunden)."""
        erg = MM.aus_params(m.params, m.cols, m.rows, warten=10.0)
        assert not erg.laedt and not erg.meldung, erg.meldung
        return m._render_media(t, m.cols, m.rows)

    def _verlauf(self, name="verlauf.png", w=400, h=400):
        """Rot steigt nach rechts, Gruen nach unten."""
        img = QImage(w, h, QImage.Format.Format_RGB32)
        for y in range(h):
            for x in range(w):
                img.setPixelColor(x, y, QColor(x * 255 // (w - 1), y * 255 // (h - 1), 0))
        assert img.save(os.path.join(MM.media_dir(), name), "PNG")
        return name


class AbspielartTest(_Fall):

    def test_pingpong_laeuft_hin_und_her_und_nur_mit_schleife(self):
        folge = MM.Bildfolge(bilder=["a", "b", "c"], zeiten=[0.1, 0.2, 0.1], gesamt=0.4)
        erg = MM.Ergebnis(folge=folge)
        zeiten = (0.05, 0.2, 0.35, 0.45, 0.6, 0.75, 0.85)
        assert [erg.bild_bei(t, True, "pingpong") for t in zeiten] == list("abccbaa")
        assert [erg.bild_bei(t, True) for t in zeiten] == list("abcabca")
        assert [erg.bild_bei(t, False, "pingpong") for t in zeiten] == list("abccccc")
        # Richtung Rueckwaerts (negative Medienzeit) bleibt hin und her
        assert [erg.bild_bei(-t, True, "pingpong") for t in zeiten] == list("abccbaa")

    def test_video_zeit(self):
        z = MM._video_zeit
        assert z(3.0, 2.0, "durchlaufend") == 3.0
        assert z(0.5, 2.0, "pingpong") == 0.5
        assert z(3.5, 2.0, "pingpong") == pytest.approx(0.5)
        assert 1.99 < z(2.0, 2.0, "pingpong") < 2.0, "nie genau das Ende (gaebe das erste Bild)"
        assert z(3.5, None, "pingpong") == 3.5, "Laenge noch unbekannt"


class FarbeTest(_Fall):

    def test_neutral_bleibt_unveraendert(self):
        rel = self._png("f.png", [[(200, 50, 100), (10, 20, 30)]])
        m = self._matrix(2, 1, media_path=rel, media_kontrast=1.0, media_saettigung=1,
                         media_gamma=1.0)
        assert self._render(m, 0) == [(200, 50, 100), (10, 20, 30)]

    def test_farbkorrektur_wirkt_und_folgt_dem_regler(self):
        px = [(200, 50, 100), (10, 20, 30)]
        rel = self._png("f.png", [px])
        m = self._matrix(2, 1, media_path=rel, media_saettigung=0.0)
        assert self._render(m, 0) == [(101, 101, 101), (18, 18, 18)]
        m.params.update(media_kontrast=1.5, media_saettigung=1.2, media_gamma=0.8,
                        media_brightness=0.5)
        assert self._render(m, 0) == korrigieren(px, helligkeit=0.5, kontrast=1.5,
                                                 saettigung=1.2, gamma=0.8)

    def test_gleiches_bild_wird_nur_einmal_gerechnet(self):
        rel = self._png("f.png", [[(200, 50, 100)]])
        m = self._matrix(1, 1, media_path=rel, media_gamma=0.5)
        rufe = []
        alt = RM.korrigieren_schnell
        RM.korrigieren_schnell = lambda *a, **k: rufe.append(1) or alt(*a, **k)
        try:
            for i in range(5):
                erstes = self._render(m, i)
            erstes[0] = (0, 0, 0)            # Aufrufer darf seine Liste aendern
            assert self._render(m, 9) != [(0, 0, 0)]
            assert len(rufe) == 1
            m.params["media_gamma"] = 0.6
            self._render(m, 9)
            assert len(rufe) == 2
        finally:
            RM.korrigieren_schnell = alt

    def test_schnelle_rechnung_gleicht_der_geprueften(self):
        import random
        r = random.Random(81)
        for _ in range(300):
            px = [tuple(r.randrange(256) for _ in range(3)) for _ in range(40)]
            kw = dict(helligkeit=r.uniform(0, 4), kontrast=r.uniform(0, 4),
                      saettigung=r.uniform(0, 4), gamma=r.uniform(0.1, 10))
            ergebnis = korrigieren_schnell(px, **kw)
            soll = korrigieren(px, **kw)
            # Potenz kann je Plattform in der letzten Stelle abweichen: hoechstens eine Stufe
            assert max(abs(a - b) for p, q in zip(ergebnis, soll) for a, b in zip(p, q)) <= 1, kw
        assert all(type(v) is int for p in ergebnis for v in p)
        assert korrigieren_schnell([]) == []

    def test_unendliches_tempo_bricht_den_takt_nicht_ab(self):
        rel = self._verlauf()
        m = self._matrix(3, 3, media_path=rel, media_fahrt="hinein", media_abspielart="pingpong")
        for tempo in (float("inf"), float("nan"), 1e308, "x", None, -3):
            m.params["media_tempo"] = tempo
            for t in (0.0, 5.0, -5.0):
                assert len(self._render(m, t)) == 9
        m.params["media_brightness"] = "hell"
        assert len(self._render(m, 1.0)) == 9

    def test_umstellen_im_betrieb_wird_nicht_schwarz(self):
        rel = self._png("f.png", [[(200, 50, 100), (200, 50, 100)]])
        m = self._matrix(2, 1, media_path=rel)
        assert self._render(m, 0) == [(200, 50, 100)] * 2
        m.params["media_fahrt"] = "hinein"
        sofort = m._render_media(0.0, 2, 1)          # Folge ist noch nicht fertig
        assert sofort == [(200, 50, 100)] * 2
        m.params["media_path"] = "fehlt.png"         # anderes Medium: nichts Altes zeigen
        assert m._render_media(0.0, 2, 1) == [(0, 0, 0)] * 2

    def test_unsinn_aus_der_show_datei_stuerzt_nicht_ab(self):
        rel = self._png("f.png", [[(200, 50, 100)]])
        m = self._matrix(1, 1, media_path=rel, media_gamma="kaputt", media_kontrast=None,
                         media_saettigung=float("nan"), media_abspielart=7,
                         media_fahrt="quatsch", media_fahrt_dauer="x")
        assert self._render(m, 3) == [(200, 50, 100)]
        m.params["media_gamma"] = -5
        assert len(self._render(m, 3)) == 1


class FahrtTest(_Fall):

    def test_fahrt_nach_rechts(self):
        rel = self._verlauf()
        m = self._matrix(5, 5, media_path=rel, media_fahrt="nach_rechts", media_fahrt_dauer=10)
        rot = [self._render(m, t)[12][0] for t in (0, 2.5, 5, 7.5, 9.99)]
        assert rot == sorted(rot) and rot[-1] - rot[0] > 60, rot
        gruen = {self._render(m, t)[12][1] for t in (0, 5, 9.99)}
        assert max(gruen) - min(gruen) <= 2, "senkrecht bleibt es stehen"
        # doppelte Dauer = halbe Strecke zur selben Zeit
        m.params["media_fahrt_dauer"] = 20
        assert abs(self._render(m, 10)[12][0] - rot[2]) <= 2

    def test_zoom_hinein_pingpong_und_ohne_schleife(self):
        rel = self._verlauf()
        m = self._matrix(5, 5, media_path=rel, media_fahrt="hinein", media_fahrt_dauer=10)
        weit = lambda t: self._render(m, t)[14][0] - self._render(m, t)[10][0]  # noqa: E731
        assert weit(0) > weit(5) > weit(9.99) > 0
        assert weit(10.01) == weit(0), "durchlaufend: von vorn"
        m.params["media_abspielart"] = "pingpong"
        assert weit(10.01) == weit(9.99) and weit(19.99) == weit(0)
        m.params["media_loop"] = False
        assert weit(500) == weit(9.99), "ohne Schleife bleibt das Ende stehen"

    def test_richtung_gilt_nach_der_drehung(self):
        rel = self._verlauf()
        m = self._matrix(5, 5, media_path=rel, media_fahrt="nach_rechts", media_rotation="90")
        a, b = self._render(m, 0)[12], self._render(m, 9.99)[12]
        assert abs(a[0] - b[0]) <= 2 and abs(a[1] - b[1]) > 60

    def test_grosses_hochkant_bild(self):
        """Hochkant ueber 4320 Pixel: die Grenze von pixel_rechteck darf nicht
        dazu fuehren, dass die Matrix dunkel bleibt."""
        img = QImage(3000, 6000, QImage.Format.Format_RGB32)
        img.fill(QColor(9, 200, 9))
        assert img.save(os.path.join(MM.media_dir(), "gross.jpg"), "JPG")
        m = self._matrix(2, 2, media_path="gross.jpg", media_fit="stretch", media_fahrt="heraus")
        assert self._render(m, 0)[0][1] > 180

    def test_gif_und_video_ignorieren_die_fahrt(self):
        gif = basis.GifTest._folge_von_hand(self, "a.gif", [basis.R, basis.G, basis.B])
        m = self._matrix(2, 2, media_path=gif, media_fahrt="hinein")
        assert [self._render(m, t)[0] for t in (0.05, 0.15, 0.25)] == [basis.R, basis.G, basis.B]
        pfad = os.path.join(MM.media_dir(), "v.mp4")
        open(pfad, "wb").close()
        assert MM._key("v.mp4", 1, 1, "fit", 0, "hinein")[0][-1] == "aus"

    def test_dauer_loest_kein_neues_dekodieren_aus(self):
        rel = self._verlauf()
        m = self._matrix(3, 3, media_path=rel, media_fahrt="hinein")
        self._render(m, 0)
        n = len(MM._cache)
        for d in (5, 7.5, 30):
            m.params["media_fahrt_dauer"] = d
            assert not MM.aus_params(m.params, 3, 3).laedt
        assert len(MM._cache) == n


class EditorTest(_Fall):

    def test_felder_schreiben_und_blenden_sich_aus(self):
        from PySide6.QtWidgets import QApplication
        from src.core.show.show_file import reset_show
        from src.ui.views.rgb_matrix_view import RgbMatrixView
        reset_show()
        self.addCleanup(reset_show)
        v = RgbMatrixView()
        self.addCleanup(v.deleteLater)
        m = self._matrix(4, 3, media_path=self._verlauf(), media_fahrt="hinein")
        v._current = m
        v._load_ui(m)

        def fertig():
            QApplication.processEvents()
            return "Kamerafahrt" in v._medien_status.text()
        assert basis._warte(fertig), v._medien_status.text()
        f = v._param_widgets
        assert f["media_fahrt"].currentText() == "Hinein zoomen"
        f["media_gamma"].setValue(0.6)
        f["media_abspielart"].setCurrentIndex(f["media_abspielart"].findData("pingpong"))
        assert (m.params["media_gamma"], m.params["media_abspielart"]) == (0.6, "pingpong")
        assert m.params["media_fahrt_dauer"] == 10.0
        f["media_fahrt"].setCurrentIndex(f["media_fahrt"].findData("aus"))
        assert m.params["media_fahrt"] == "aus"
        assert "media_fahrt_dauer" not in v._param_widgets
        v._param_widgets["media_loop"].setChecked(False)
        assert "media_abspielart" not in v._param_widgets
        assert basis._warte(lambda: (QApplication.processEvents(),
                                     "1 Bild" in v._medien_status.text())[1])


def test_felder_erscheinen_nur_wenn_sie_wirken():
    def keys(**p):
        return {s.key for s in visible_specs(MEDIA, "RGB", p)}
    assert "media_abspielart" in keys() and "media_fahrt_dauer" not in keys()
    assert "media_abspielart" not in keys(media_loop=False)
    assert "media_fahrt_dauer" in keys(media_fahrt="hinein")


def test_auswahl_passt_zu_rechenkern_und_beschriftung():
    specs = {s.key: s for s in ALGO_META[MEDIA].params}
    assert specs["media_fahrt"].options == MM.FAHRT_OPTIONS
    assert specs["media_abspielart"].options == MM.ABSPIEL_OPTIONS
    assert specs["media_fahrt_dauer"].when[0][1] == tuple(MM.FAHRTEN)
    for k in ("media_fahrt", "media_abspielart"):
        assert set(OPTION_LABELS_BY_KEY[k]) == set(specs[k].options)
