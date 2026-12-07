"""VJ-1h: Funde der Abnahme (Xephyr-Durchlauf 07.12.2026).

* Der Bildschirm hatte in Listen (Live-Ansicht „Fixtures“, Patch, Bibliothek)
  das Fragezeichen-Symbol „unbekanntes Geraet“ (``fx_other``), weil es fuer
  den Typ ``screen`` kein eigenes Mini-Icon gab. Jetzt: ein Monitor mit
  2 x 2 Bereichen (``fx_screen``).
* Die Abnahme-Show ``tools/build_vj1_abnahme_show.py`` baut sich headless in
  einen Wegwerf-Ordner; ihre Cues legen die Inhalte in die richtigen Bereiche.

Gegenprobe (ohne Fix rot): ohne ``fx_screen`` in ``_PAINTERS`` liefert
``fixture_icon("screen")`` dasselbe Bild wie ``fixture_icon("other")``.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication                          # noqa: E402

from src.ui.widgets import mini_icons as mi                         # noqa: E402

_app = QApplication.instance() or QApplication([])

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pixel(icon) -> bytes:
    img = icon.pixmap(32, 32).toImage()
    return bytes(img.constBits())


class BildschirmIconTest(unittest.TestCase):

    def test_screen_hat_eigenes_icon(self):
        self.assertIn("fx_screen", mi._PAINTERS)
        self.assertNotEqual(_pixel(mi.fixture_icon("screen")),
                            _pixel(mi.fixture_icon("other")),
                            "Bildschirm zeigt das Fragezeichen-Symbol")

    def test_gepatchter_bildschirm_nutzt_es(self):
        class _Fx:
            fixture_type = "screen"
            viz_model = "screen"
        self.assertEqual(_pixel(mi.fixture_icon_for(_Fx())),
                         _pixel(mi.fixture_icon("screen")))


class AbnahmeShowTest(unittest.TestCase):

    def test_show_baut_sich_und_cues_treffen_bereiche(self):
        with tempfile.TemporaryDirectory() as tmp:
            ziel = os.path.join(tmp, "VJ1_Abnahme.lshow")
            env = dict(os.environ, LIGHTOS_GEN_OUT=ziel)
            r = subprocess.run(
                [sys.executable, os.path.join(_REPO, "tools",
                                              "build_vj1_abnahme_show.py")],
                cwd=_REPO, env=env, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                timeout=240)
            self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
            self.assertTrue(os.path.exists(ziel))
            self.assertIn("Universum 32", r.stdout)
            with zipfile.ZipFile(ziel) as z:
                daten = json.loads(z.read("show.json").decode("utf-8"))
        self.assertIn("Happy Birthday", json.dumps(daten, ensure_ascii=False))
        stack = next(c for c in daten["cue_stacks"] if c["name"] == "VJ Cues")
        mix = stack["cues"][0]["values"]
        werte = next(iter(mix.values()))
        from src.core.vj import katalog

        def stufe(k):
            return katalog.dmx_bereich(katalog.nach_schluessel(k).id)[0] + 2
        # B1 Tunnel (Schluessel ohne #), B2 Ringe, B3 Partikel, B4 Verlauf
        self.assertEqual(werte["vj_inhalt"], stufe("tunnel"))
        self.assertEqual(werte["vj_inhalt#1"], stufe("ringe"))
        self.assertEqual(werte["vj_inhalt#2"], stufe("partikel"))
        self.assertEqual(werte["vj_inhalt#3"], stufe("verlauf"))
        # Master + vier Bereichs-Dimmer voll
        for k in ("intensity", "intensity#1", "intensity#2", "intensity#3",
                  "intensity#4"):
            self.assertEqual(werte[k], 255, k)
        seite1 = daten["executors"]["pages"][0]
        self.assertTrue(any(e.get("label") == "VJ Cues" for e in seite1),
                        "Cueliste haengt an keinem Executor")


if __name__ == "__main__":
    unittest.main()
