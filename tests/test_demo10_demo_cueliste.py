"""DEMO-10: die Haupt-Demo-Show bringt eine Cueliste und eine VC-Cueliste mit.

Finger-Probe von Sitzung B (07.12.2026): fuer die Pruefung der VC-Cueliste
musste erst eine Cueliste angelegt werden — die mitgelieferte
``shows/Demo_Show_Full.lshow`` hatte keine. Jetzt baut
``tools/build_demo_show_full.py`` die Cueliste „Demo-Ablauf" (4 Cues) auf
Executor 1 / Seite 5 und eine VC-Cueliste (GO / BACK) auf Bank 4, die fest
darauf zeigt.

Geprueft wird die mitgelieferte Datei (roh und geladen), nicht der Generator
(der laeuft in ``test_tool5_demo_global_bus`` / ``test_priv8_...`` bis FERTIG
und prueft dieselben Punkte in seiner Selbstpruefung).
"""
from __future__ import annotations

import json
import os
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOW = os.path.join(REPO, "shows", "Demo_Show_Full.lshow")
GENERATOR = os.path.join(REPO, "tools", "build_demo_show_full.py")
SEITE, SLOT = 4, 1          # 0-basierte Seite 4 = „Übersicht/Master", Executor 1


def _show_json() -> dict:
    with zipfile.ZipFile(SHOW) as z:
        return json.loads(z.read("show.json").decode("utf-8"))


class DemoCuelisteRoh(unittest.TestCase):

    def setUp(self):
        self.show = _show_json()

    def test_cueliste_mit_mindestens_drei_cues(self):
        stacks = self.show.get("cue_stacks") or []
        namen = {s.get("name"): s for s in stacks}
        self.assertIn("Demo-Ablauf", namen, "Haupt-Demo hat keine Cueliste")
        self.assertGreaterEqual(len(namen["Demo-Ablauf"]["cues"]), 3)

    def test_executor_und_vc_cueliste_zeigen_darauf(self):
        stacks = self.show["cue_stacks"]
        idx = next(i for i, s in enumerate(stacks) if s.get("name") == "Demo-Ablauf")
        seite = self.show["executors"]["pages"][SEITE]
        ex = [e for e in seite if e.get("slot") == SLOT]
        self.assertEqual(len(ex), 1, "Executor 1 auf Seite 5 fehlt")
        self.assertEqual(ex[0].get("stack_index"), idx)
        vc = self.show["virtual_console"]["widgets"]
        cl = [w for w in vc if w.get("type") == "VCCueList"]
        self.assertTrue(cl, "keine VC-Cueliste im VC-Layout")
        self.assertTrue(any(w.get("fixed_page") == SEITE and w.get("stack_slot") == SLOT - 1
                            for w in cl), cl)

    def test_vc_cueliste_im_touch_modus_gross_genug(self):
        w = next(w for w in self.show["virtual_console"]["widgets"]
                 if w.get("type") == "VCCueList")
        self.assertGreaterEqual(w["w"], 300)
        self.assertGreaterEqual(w["h"], 200)

    def test_farbe_und_dimmer_getrennt(self):
        """Cue 3 wechselt nur die Farbe (Helligkeit gleich), Cue 4 nimmt nur
        die Helligkeit weg (Farbe bleibt) — keine Kopplung Farbe -> Dimmer."""
        stack = next(s for s in self.show["cue_stacks"] if s.get("name") == "Demo-Ablauf")
        cues = {int(c["number"]): c["values"] for c in stack["cues"]}
        for fid, w2 in cues[2].items():
            w3, w4 = cues[3][fid], cues[4][fid]
            self.assertEqual(w2.get("intensity"), w3.get("intensity"), fid)
            self.assertEqual(w4.get("intensity"), 0, fid)
            for attr, v in w3.items():
                if attr != "intensity":
                    self.assertEqual(w4.get(attr), v, (fid, attr))
        self.assertTrue(any(cues[2][f] != cues[3][f] for f in cues[2]),
                        "Cue 3 aendert keine Farbe")

    def test_generator_traegt_den_bau(self):
        with open(GENERATOR, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('new_cue_stack("Demo-Ablauf")', text)
        self.assertIn("VCCueList(", text)


class DemoCuelisteGeladen(unittest.TestCase):
    """Die Show geladen (isolierter Datenordner der Testumgebung): GO an der
    VC-Cueliste startet „Demo-Ablauf", BACK geht zurueck."""

    def test_go_der_vc_cueliste_startet_die_cueliste(self):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])  # noqa: F841
        from src.core.app_state import get_state
        from src.core.show.show_file import load_show
        from src.ui.virtualconsole.vc_cuelist import VCCueList

        ok, msg = load_show(SHOW)
        self.assertTrue(ok, msg)
        st = get_state()
        ex = st.playback_engine.get_executor(SLOT, page=SEITE)
        self.assertIsNotNone(ex.stack)
        self.assertEqual(ex.stack.name, "Demo-Ablauf")
        self.assertGreaterEqual(len(ex.stack.cues), 3)

        daten = next(w for w in st._vc_layout["widgets"] if w["type"] == "VCCueList")
        w = VCCueList()
        try:
            w.apply_dict(daten)
            self.assertIs(w._executor(), ex)
            w._do_go()
            self.assertEqual(ex.stack.current_index, 0)
            w._do_go()
            self.assertEqual(ex.stack.current_index, 1)
            w._do_back()
            self.assertEqual(ex.stack.current_index, 0)
            w._do_stop()
        finally:
            w.deleteLater()


if __name__ == "__main__":
    unittest.main()
