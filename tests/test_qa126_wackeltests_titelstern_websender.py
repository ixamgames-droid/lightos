"""QA-126: zwei Wackeltests an der Ursache behoben.

1. STAB-32 ``test_menuepunkt_oeffnet_die_auswahl`` (Gate 08.12., unter Last
   rot): Nach dem Oeffnen einer Sicherung stand der Titel ohne Stern (UI-145),
   obwohl die Show ungespeichert ist; den Stern setzte erst der 300-ms-Timer
   bzw. die 3-s-Abfrage. Unter Last feuerte der Timer vor der Pruefung.
   Behoben in der App: ``_open_show_path`` gleicht den Stern sofort an — der
   Titel springt nicht mehr nachtraeglich um.

2. VJ-17 ``test_langsamer_client_blockiert_den_renderer_nicht`` (CI-Lauf
   48173274175, ``'NoneType' object has no attribute 'nummer'``): Der
   Web-Sender legt schon VOR dem ersten Renderer-Bild ein Schwarzbild ab
   (gewollt: der Browser zeigt Schwarz statt nichts). Der Test schloss aus
   „Sender hat ein Bild“ auf „Renderer hat ein Bild“. Behoben im Test (wartet
   auf beides); hier festgehalten, dass das Schwarzbild Absicht ist.

Alles offscreen, Wegwerf-Ordner, keine echten App-Daten, kein DMX.
"""
import datetime
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("LIGHTOS_PREFS_DIR", tempfile.mkdtemp(prefix="lightos_prefs_qa126_"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from src.core.show import show_file as SF  # noqa: E402
from src.core.show import sicherungen as S  # noqa: E402

from _qt_lifecycle import destroy_all_top_level_widgets  # noqa: E402

_APP = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True, scope="module")
def _keine_fenster_uebrig():
    yield
    destroy_all_top_level_widgets(QApplication.instance())


class TitelSternNachSicherungTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from src.core.app_state import get_state
        from src.ui import main_window as mw
        cls.mw = mw
        cls.state = get_state()
        SF.reset_show()
        cls.win = mw.MainWindow()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.win.deleteLater()
        except Exception:
            pass
        _APP.processEvents()
        destroy_all_top_level_widgets(_APP)
        SF.reset_show()
        _APP.processEvents()

    def setUp(self):
        from src.core.engine.cue_stack import CueStack
        self._tmp = tempfile.TemporaryDirectory(prefix="qa126_")
        self.addCleanup(self._tmp.cleanup)
        ordner = os.path.join(self._tmp.name, "LightOS")
        os.makedirs(ordner)
        for ziel, name, wert in ((S, "app_data_dir", lambda: ordner),
                                 (self.mw, "_add_recent_file", lambda *a: None),
                                 (self.mw, "_load_recent_files", lambda: []),
                                 (self.mw.QMessageBox, "warning", lambda *a, **k: None)):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(S.warte_bis_fertig)
        SF.reset_show()
        self.state.cue_stacks.append(CueStack("Erster Stand"))
        self.pfad = os.path.join(self._tmp.name, "Sommerfest.lshow")
        SF.save_show(self.pfad)
        self.win._open_show_path(self.pfad)
        self.assertFalse(self.win._has_unsaved_changes(), "Vorbedingung")
        self.assertFalse(self.win.windowTitle().startswith(self.mw.TITEL_GEAENDERT))

    def test_sicherung_traegt_den_stern_sofort(self):
        S.sichere_datei(self.pfad, "Sommerfest", S.ANLASS_VOR_SPEICHERN,
                        datetime.datetime(2026, 10, 10, 8, 30, 0))
        S.warte_bis_fertig()
        e = S.liste_sicherungen("Sommerfest")[0]
        # Ohne Ereignisschleife: kein Timer hat eine Chance gehabt.
        self.win._oeffne_sicherung(e)
        erwartet = (self.mw.TITEL_GEAENDERT
                    + f"LightOS  -  Sommerfest (Sicherung vom {e.zeit_text})")
        self.assertEqual(erwartet, self.win.windowTitle())
        self.assertTrue(self.win.property("ungespeichert"))
        # Der spaeter feuernde Timer aendert nichts mehr.
        self.win._titel_markierung_pruefen()
        self.assertEqual(erwartet, self.win.windowTitle())

    def test_normal_geladene_show_bleibt_ohne_stern(self):
        self.win._open_show_path(self.pfad)
        self.win._titel_markierung_pruefen()
        self.assertFalse(self.win.windowTitle().startswith(self.mw.TITEL_GEAENDERT))


class WebSenderSchwarzbildVorDemRendererTest(unittest.TestCase):
    """Ursache des VJ-17-Wackeltests: das Schwarzbild vor dem ersten
    Renderer-Bild ist Absicht und bleibt es."""

    def test_sender_liefert_schwarz_bevor_der_renderer_ein_bild_hat(self):
        from src.web import bildschirm as web_bs
        quelle_leer = [None]
        s = web_bs.WebSender(1, lambda: quelle_leer[0], fps=25)
        self.addCleanup(s.stoppen)
        b = s.takt()
        self.assertIsNotNone(b, "Browser bekommt sofort ein (schwarzes) Bild")
        self.assertTrue(b.schwarz)
        self.assertIs(s.neuestes(), b)
        # Sobald der Renderer ein Bild hat, kommt das echte Bild.
        import numpy as np
        px = np.full((9, 16, 3), 200, np.uint8)
        quelle_leer[0] = SimpleNamespace(pixel=px, schwarz=False, nummer=1,
                                         generation=0)
        b2 = s.takt()
        self.assertIsNotNone(b2)
        self.assertFalse(b2.schwarz)
        self.assertGreater(b2.nummer, b.nummer)


if __name__ == "__main__":
    unittest.main()
