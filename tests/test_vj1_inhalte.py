"""VJ-1b: Bildschirm-Inhalte (``src/core/vj/inhalte``, ``katalog``).

Form HxWx3 uint8, ID 0 ganz schwarz, deterministisch, Tunnel und Ringe
bewegen sich mit der Beat-Position, IDs nur angehaengt (Snapshot), Matrix-
Adapter liefert die Bereichsgroesse, Medien ueber den FM-81-Leser (Bild
immer, Video mit PyAV, ohne PyAV eine klare Meldung), kein Qt-Import.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np                                               # noqa: E402
import pytest                                                    # noqa: E402

from src.core.vj import inhalte, katalog                         # noqa: E402
from src.core.vj.inhalte import Kontext                          # noqa: E402

_WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Festgeschriebene Reihenfolge. NUR ANHAENGEN — Szenen speichern DMX-Werte.
SNAPSHOT = [
    (0, "schwarz"), (1, "vollfarbe"), (2, "verlauf"), (3, "tunnel"), (4, "ringe"),
    (5, "partikel"), (6, "spektrum"), (7, "medien"), (8, "matrix_chase"),
    (9, "matrix_wipe"), (10, "matrix_wave"), (11, "matrix_gradient"),
    (12, "matrix_rainbow"), (13, "matrix_fill"), (14, "matrix_random"),
    (15, "matrix_colorfade"), (16, "matrix_strobe"), (17, "matrix_schachbrett"),
    (18, "matrix_radar"), (19, "matrix_spirale"), (20, "matrix_plasma"),
    (21, "matrix_windrad"), (22, "matrix_atmen"), (23, "matrix_feuer"),
    (24, "matrix_regen"),
]
#: Reine Formeln (ohne Zufall/Datei) — muessen deterministisch sein.
FORMELN = ("schwarz", "vollfarbe", "verlauf", "tunnel", "ringe", "partikel", "spektrum")


def _id(schluessel):
    return katalog.nach_schluessel(schluessel).id


def _warte(bedingung, timeout=10.0):
    ende = time.monotonic() + timeout
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.02)
    return bedingung()


# ── Katalog ────────────────────────────────────────────────────────────────

def test_ids_nur_angehaengt():
    ist = [(e.id, e.schluessel) for e in katalog.INHALTE]
    assert ist[:len(SNAPSHOT)] == SNAPSHOT, "Inhalts-IDs nie verschieben, nur anhaengen"
    assert len(katalog.INHALTE) <= katalog.MAX_INHALTE
    assert len({e.schluessel for e in katalog.INHALTE}) == len(katalog.INHALTE)


def test_dmx_stufen_zu_je_acht():
    assert katalog.id_aus_dmx(0) == 0 and katalog.id_aus_dmx(7) == 0
    assert katalog.id_aus_dmx(8) == 1 and katalog.id_aus_dmx(31) == 3
    assert katalog.dmx_bereich(3) == (24, 31)
    for e in katalog.INHALTE:
        von, bis = katalog.dmx_bereich(e.id)
        assert katalog.id_aus_dmx(von) == e.id == katalog.id_aus_dmx(bis)
    # Hinter dem letzten Eintrag und Unsinn: schwarz.
    assert katalog.id_aus_dmx(255) == 0
    assert katalog.id_aus_dmx(None) == 0 and katalog.id_aus_dmx(-5) == 0


def test_matrix_eintraege_kennen_ihren_algorithmus():
    from src.core.engine.rgb_matrix import RgbAlgorithm
    for e in katalog.INHALTE:
        if e.art == "matrix":
            RgbAlgorithm(e.matrix_algorithmus)          # wirft bei Tippfehler


# ── Form und Schwarz ───────────────────────────────────────────────────────

@pytest.mark.parametrize("eintrag", katalog.INHALTE, ids=lambda e: e.schluessel)
@pytest.mark.parametrize("groesse", [(64, 36), (37, 23), (1, 1)])
def test_form_hxwx3_uint8(eintrag, groesse):
    b, h = groesse
    bild = inhalte.erzeuger_fuer(eintrag.id).bild(b, h, Kontext(beat=1.37, zeit=0.5))
    assert bild.shape == (h, b, 3)
    assert bild.dtype == np.uint8
    assert bild.flags["C_CONTIGUOUS"]


def test_id_null_ist_ganz_schwarz():
    for beat in (0.0, 0.5, 7.25):
        bild = inhalte.rendern(0, 640, 360, Kontext(beat=beat, pegel=1.0))
        assert not bild.any()
    assert not inhalte.rendern(999, 32, 18).any()       # unbekannt -> schwarz


def test_formel_inhalte_zeigen_etwas():
    for k in FORMELN[1:]:
        assert inhalte.rendern(_id(k), 160, 90, Kontext(beat=0.3)).any(), k


@pytest.mark.parametrize("schluessel", FORMELN)
def test_deterministisch(schluessel):
    ktx = Kontext(beat=3.71, zeit=1.2, saat=7)
    a = inhalte.rendern(_id(schluessel), 120, 68, ktx)
    b = inhalte.erzeuger_fuer(_id(schluessel)).bild(120, 68, Kontext(beat=3.71, zeit=1.2, saat=7))
    assert np.array_equal(a, b)


@pytest.mark.parametrize("schluessel", ("tunnel", "ringe", "partikel", "verlauf"))
def test_bewegt_sich_mit_beat(schluessel):
    a = inhalte.rendern(_id(schluessel), 160, 90, Kontext(beat=2.0))
    b = inhalte.rendern(_id(schluessel), 160, 90, Kontext(beat=2.37))
    assert not np.array_equal(a, b)


def test_tunnel_laeuft_einen_ring_je_beat():
    """Ein ganzer Beat spaeter steht das Ringmuster wieder gleich (nur die
    Segmentdrehung laeuft weiter) — der Tunnel ist an den Takt gebunden."""
    pal = ((255, 255, 255), (0, 0, 0))
    ring = lambda beat: inhalte.rendern(_id("tunnel"), 96, 54, Kontext(beat=beat, farben=pal))
    assert np.array_equal(ring(1.0), ring(9.0))          # 8 Beats = volle Segmentdrehung
    assert not np.array_equal(ring(1.0), ring(1.5))


def test_farbe_nur_farbton_kein_dimmer():
    """Andere Palette aendert die Farbe, nie die Helligkeit des Bereichs
    (Dimmer/Master wirken erst im Compositor)."""
    rot = inhalte.rendern(_id("vollfarbe"), 8, 8, Kontext(farben=((255, 0, 0),)))
    assert tuple(rot[0, 0]) == (255, 0, 0)
    dunkel = inhalte.rendern(_id("vollfarbe"), 8, 8, Kontext(farben=((0, 0, 0),)))
    assert not dunkel.any()


def test_spektrum_folgt_echten_baendern():
    voll = inhalte.rendern(_id("spektrum"), 160, 90, Kontext(spektrum=np.ones(8)))
    leer = inhalte.rendern(_id("spektrum"), 160, 90, Kontext(spektrum=np.zeros(8)))
    assert voll.sum() > 10 * max(1, leer.sum())


# ── Matrix-Adapter ─────────────────────────────────────────────────────────

def test_matrix_adapter_liefert_bereichsgroesse():
    gen = inhalte.erzeuger_fuer(_id("matrix_chase"))
    assert isinstance(gen, inhalte.MatrixErzeuger)
    bild = gen.bild(320, 180, Kontext(beat=1.2))
    assert bild.shape == (180, 320, 3) and bild.any()
    assert gen._raster == (32, 18)                      # grob 32x18 je Bereich
    # Nearest: jede Grobzelle ist ein einfarbiger 10x10-Block.
    block = bild[0:10, 0:10].reshape(-1, 3)
    assert (block == block[0]).all()
    # Anderes Seitenverhaeltnis -> passendes Raster, Groesse stimmt trotzdem.
    hoch = gen.bild(90, 160, Kontext(beat=1.2))
    assert hoch.shape == (160, 90, 3)
    assert gen._raster == (32, 57)


def test_matrix_adapter_nimmt_palette():
    gen = inhalte.erzeuger_fuer(_id("matrix_gradient"))
    bild = gen.bild(64, 36, Kontext(beat=0.0, farben=((0, 255, 0),)))
    assert bild[..., 1].any() and not bild[..., 0].any() and not bild[..., 2].any()


# ── Medien (FM-81) ─────────────────────────────────────────────────────────

@pytest.fixture
def medien_ordner(tmp_path):
    from src.core.engine import matrix_media as MM
    MM.set_media_dir_for_test(str(tmp_path / "medien"))
    yield MM
    MM.set_media_dir_for_test(None)


def _qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _bild_bis_da(gen, b, h, ktx, timeout=10.0):
    erg = {}

    def da():
        erg["bild"] = gen.bild(b, h, ktx)
        return erg["bild"].any() or (gen.meldung and "geladen" not in gen.meldung)
    _warte(da, timeout)
    return erg["bild"]


def test_medien_ohne_datei_meldet_und_bleibt_schwarz(medien_ordner):
    gen = inhalte.erzeuger_fuer(_id("medien"))
    assert not gen.bild(32, 18, Kontext()).any()
    assert gen.meldung == "Kein Medium gewählt."
    assert not gen.bild(32, 18, Kontext(parameter={"medien": "fehlt.png"})).any()
    assert "Medium fehlt" in gen.meldung


def test_medien_bild_wird_gezeigt(medien_ordner):
    _qapp()
    from PySide6.QtGui import QColor, QImage
    img = QImage(16, 9, QImage.Format.Format_RGB888)
    img.fill(QColor(255, 0, 0))
    assert img.save(os.path.join(medien_ordner.media_dir(), "rot.png"), "PNG")
    gen = inhalte.erzeuger_fuer(_id("medien"))
    bild = _bild_bis_da(gen, 64, 36, Kontext(parameter={"medien": "rot.png"}))
    assert gen.meldung == ""
    assert bild.shape == (36, 64, 3)
    assert tuple(bild[18, 32]) == (255, 0, 0)


def test_video_ohne_pyav_klare_meldung(medien_ordner, monkeypatch):
    monkeypatch.setattr(medien_ordner, "_av_laden", lambda: None)
    pfad = os.path.join(medien_ordner.media_dir(), "clip.mp4")
    with open(pfad, "wb") as fh:
        fh.write(b"\x00" * 64)
    gen = inhalte.erzeuger_fuer(_id("medien"))
    bild = _bild_bis_da(gen, 32, 18, Kontext(parameter={"medien": "clip.mp4"}))
    assert not bild.any()
    assert gen.meldung == medien_ordner.VIDEO_OHNE_AV
    assert "PyAV" in gen.meldung


def test_video_mit_pyav(medien_ordner):
    av = pytest.importorskip("av")
    pfad = os.path.join(medien_ordner.media_dir(), "blau.mov")
    with av.open(pfad, "w") as c:
        s = c.add_stream("png", rate=10)
        s.width, s.height, s.pix_fmt = 16, 8, "rgb24"
        feld = np.zeros((8, 16, 3), np.uint8)
        feld[:] = (0, 0, 255)
        for _ in range(3):
            for p in s.encode(av.VideoFrame.from_ndarray(feld, format="rgb24")):
                c.mux(p)
        for p in s.encode():
            c.mux(p)
    gen = inhalte.erzeuger_fuer(_id("medien"))
    bild = _bild_bis_da(gen, 64, 32, Kontext(zeit=0.05, parameter={"medien": "blau.mov"}))
    assert gen.meldung == ""
    assert tuple(bild[16, 32]) == (0, 0, 255)


# ── Kein Qt im Kern ────────────────────────────────────────────────────────

def test_kern_importiert_kein_qt():
    code = ("import sys; import src.core.vj, src.core.vj.katalog, src.core.vj.inhalte, "
            "src.core.vj.takt; from src.core.vj import inhalte; "
            "inhalte.rendern(3, 32, 18); inhalte.rendern(8, 32, 18); "
            "print([n for n in sys.modules if n.startswith(('PySide6', 'shiboken6', 'src.ui'))])")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=_WURZEL, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"
