"""UI-149: das VC-Layout der Mega-Arena-Demo haelt jede Schriftmetrik aus.

Befund (02.12.2026): Der GitHub-Workflow „Windows-Setup“ brach in
``packaging/demo_shows.py`` an der Selbstpruefung des Generators ab
(„Label-Ueberlappung“). ``offscreen`` kennt unter Windows ohne
``QT_QPA_FONTDIR`` keine einzige Schrift; ``_label_hoehe`` mass Kaestchen
(~13 px je Zeichen). Das Banner wurde dreizeilig, „MH-Farbe“ brach in 90 px am
Bindestrich um — die festen Positionen (Banner bei y=108, Y0 = 172, eine Zeile
Beschriftungsspur) passten nicht mehr.

Der Test baut die Show mit einem LEEREN Schriftordner (dieselbe Kaestchen-
Metrik wie auf dem Runner) — die Selbstpruefung muss durchlaufen, ohne
abgeschwaecht zu sein. Unter Windows muss das Layout dabei tiefer beginnen als
mit Segoe UI (Beleg, dass wirklich gemessen und nicht fest gesetzt wird).
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENERATOR = os.path.join(REPO, "tools", "build_mega_arena_2026.py")


def _quelle() -> str:
    with open(GENERATOR, encoding="utf-8") as f:
        return f.read()


class MegaArenaLayoutAusSchriftmass(unittest.TestCase):

    def test_keine_festen_positionen_mehr(self):
        src = _quelle()
        self.assertIsNone(re.search(r"^\s*(PAD, GAP, X0, )?Y0\s*=\s*\d", src, re.M),
                          "Y0 wieder als feste Zahl")
        self.assertNotIn("X0, 108,", src, "Banner wieder an fester Position")
        self.assertIn("LBL_SPUR = max(", src)
        # Selbstpruefung unveraendert scharf
        self.assertIn('assert not _ueberlappt, "Label-Ueberlappung', src)
        self.assertIn('assert not _zu_flach', src)

    def test_baut_mit_kaestchen_metrik(self):
        with tempfile.TemporaryDirectory(prefix="lightos_ui149_") as tmp:
            leer = os.path.join(tmp, "keine_schriften")
            os.mkdir(leer)
            ziel = os.path.join(tmp, "Mega_Arena_2026.lshow")
            musik = os.path.join(tmp, "musik")
            os.mkdir(musik)
            env = dict(os.environ)
            env.pop("LIGHTOS_SHOW_DB", None)
            env.update({
                "TMPDIR": tmp, "TEMP": tmp, "TMP": tmp,
                "LIGHTOS_GEN_OUT": ziel,
                "LIGHTOS_MEGA_MUSIC_DIR": musik,
                "QT_QPA_PLATFORM": "offscreen",
                "QT_QPA_FONTDIR": leer,          # Vorgabe gewinnt: keine Schrift
                "PYTHONIOENCODING": "utf-8",
            })
            r = subprocess.run([sys.executable, GENERATOR], cwd=REPO, env=env,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=300)
            ausgabe = r.stdout + r.stderr
            self.assertEqual(r.returncode, 0, ausgabe[-3000:])
            self.assertIn("FERTIG", ausgabe)
            m = re.search(r"erste Pad-Reihe y=(\d+)", ausgabe)
            self.assertIsNotNone(m, ausgabe[-2000:])
            if sys.platform == "win32":
                # Segoe UI ergibt 172; Kaestchen sind breiter -> mehr Zeilen.
                self.assertGreater(int(m.group(1)), 172, ausgabe[-2000:])


if __name__ == "__main__":
    unittest.main()
