"""VJ-8: VJ-Editor — Vorlagen-Galerie, Ebenen-Stapel, „+ Beat“, Remix.

Geprueft (Erledigt-Kriterium aus Backlog VJ-8):

* **Remix aendert keine gesperrte Ebene**, „Remix zurueck“ stellt den Stand
  bitgleich her (auch nach einer Aenderung hinter dem Remix).
* **„+ Beat“** legt einen Modulator an, und das Vorschaubild aendert sich im
  Beat (manuelle Uhr) — ohne den Chip bleibt es stehen.
* **Vorlage aus „Meine“** (Wegwerf-Ordner) in einer zweiten Show nutzbar.
* **Gespeicherter Clip** steht in der Clip-Bank und ist im Live-Raster
  startbar — auch ohne Bildschirm-Ausgabe (gemerkter Bank-Stand).
* **Makros** (Dial-Range): ein Regler faehrt mehrere Parameter.
* **Dirty-Hinweis**, 44-px-Ziele (mit Finger-Tipp), Abbau ohne Warnungen,
  Alt-Clips ohne ``tempo`` bitgleich, Vorschau ohne Programmer-Werte.

Alles in einer frischen Test-Bibliothek und der Wegwerf-Show-DB.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from _fixture_quelle import frische_library                           # noqa: E402

from src.core.vj import bildschirm_profil as BP                       # noqa: E402
from src.core.vj import clipbank                                      # noqa: E402
from src.core.vj import live as L                                     # noqa: E402
from src.core.vj import vorlagen as V                                 # noqa: E402
from src.core.vj.clip import ClipDaten, einfacher_clip                # noqa: E402
from src.core.vj.editor import Arbeitskopie                           # noqa: E402


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class _Uhr:
    def __init__(self):
        self.beat = 0.0

    def __call__(self):
        return self.beat


class _Basis(unittest.TestCase):

    def setUp(self):
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        from src.core.undo import get_undo_stack
        self.app = _app()
        self.eng = frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        get_undo_stack().clear()
        self.addCleanup(get_undo_stack().clear)
        self.state = get_state()
        self.addCleanup(self.state.clear_programmer)
        self.addCleanup(self.state.vj_beenden)
        self._ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self._ordner.cleanup)
        alt = V.ordner_vorgabe
        V.ordner_vorgabe = self._ordner.name
        self.addCleanup(setattr, V, "ordner_vorgabe", alt)
        from src.ui.vj import editor_view
        alt_offen = list(editor_view._offen)
        self.addCleanup(editor_view._offen.__setitem__, slice(None), alt_offen)
        editor_view._offen[:] = []

    def _ansicht(self, uhr=None):
        from src.ui.vj.editor_view import VjEditorView
        v = VjEditorView(self.state, uhr=uhr or _Uhr())
        v.resize(1200, 700)
        self.addCleanup(v.deleteLater)
        return v


class RemixTest(unittest.TestCase):

    def _arbeit(self):
        return Arbeitskopie.aus_vorlage(V.eingebaut("tunnel_ringe"))

    def test_remix_aendert_keine_gesperrte_ebene(self):
        a = self._arbeit()
        a.ebene_setzen(0, gesperrt_remix=True)
        vorher = a.daten.ebenen[0].als_dict()
        oben = a.daten.ebenen[1].als_dict()
        geaendert = False
        for saat in range(12):
            self.assertEqual(a.remix(saat), 1)
            self.assertEqual(a.daten.ebenen[0].als_dict(), vorher)
            geaendert |= a.daten.ebenen[1].als_dict() != oben
        self.assertTrue(geaendert, "die freie Ebene muss sich aendern")

    def test_alle_gesperrt_nichts_zu_wuerfeln(self):
        a = self._arbeit()
        for i in range(2):
            a.ebene_setzen(i, gesperrt_remix=True)
        vorher = a.daten.als_dict()
        self.assertEqual(a.remix(3), 0)
        self.assertEqual(a.daten.als_dict(), vorher)
        self.assertFalse(a.kann_remix_zurueck())

    def test_remix_zurueck_bitgleich(self):
        a = self._arbeit()
        a.wert_setzen(1, "deckkraft", 0.55)
        vorher = a.daten.als_dict()
        a.remix(7)
        self.assertNotEqual(a.daten.als_dict(), vorher)
        a.wert_setzen(0, "tempo", 3.0)          # Aenderung hinter dem Remix
        self.assertTrue(a.remix_zurueck())
        self.assertEqual(a.daten.als_dict(), vorher)
        # Undo-Gruppe: ↶ holt den Remix-Stand (mit Aenderung) wieder.
        self.assertTrue(a.rueckgaengig())
        self.assertEqual(a.daten.ebenen[0].bloecke[0].param["tempo"], 3.0)

    def test_remix_zurueck_veraltet_nach_undo_des_remix(self):
        """Pruefung VJ-8: holt ↶ den Remix selbst zurueck, darf „Remix
        zurueck“ spaetere Aenderungen nicht mehr verwerfen; ↷ holt es."""
        a = self._arbeit()
        vorher = a.daten.als_dict()
        a.remix(4)
        self.assertTrue(a.rueckgaengig())               # Remix weg
        self.assertFalse(a.kann_remix_zurueck())
        self.assertTrue(a.wiederholen())                # Remix wieder da
        self.assertTrue(a.kann_remix_zurueck())
        self.assertTrue(a.remix_zurueck())
        self.assertEqual(a.daten.als_dict(), vorher)
        # Remix, ↶, danach eine eigene Aenderung: nichts mehr zurueckzuholen.
        a.remix(5)
        a.rueckgaengig()
        a.wert_setzen(0, "deckkraft", 0.4)
        self.assertFalse(a.kann_remix_zurueck())
        self.assertFalse(a.remix_zurueck())
        self.assertAlmostEqual(a.daten.ebenen[0].deckkraft, 0.4)

    def test_helligkeit_feld_wirkt_im_bild(self):
        """Pruefung VJ-8: das Feld „Helligkeit“ (Inspektor, Makro) wurde vom
        Renderer nie gelesen — das Bild blieb gleich hell."""
        from src.core.vj import ebenen
        a = Arbeitskopie(einfacher_clip("tunnel"), "T")
        voll = float(ebenen.clip_bild(a.daten, 48, 27, 0.5,
                                      cache=ebenen.ErzeugerCache()).mean())
        a.wert_setzen(0, "helligkeit", 0.2)
        dunkel = float(ebenen.clip_bild(a.daten, 48, 27, 0.5,
                                        cache=ebenen.ErzeugerCache()).mean())
        self.assertLess(dunkel, voll * 0.3)

    def test_grundwert_wirkt_auch_mit_beat(self):
        """Pruefung VJ-8: nach „+ Beat“ (Tiefe 1) muss das Zahlenfeld den
        Wert noch aendern — der Modulator faehrt bis zum Grundwert."""
        from src.core.vj import ebenen
        a = Arbeitskopie(einfacher_clip("tunnel"), "T")
        a.beat_setzen(0, "helligkeit", "sinus", 1.0, 1.0)

        def mittel():
            return sum(float(ebenen.clip_bild(a.daten, 48, 27, b / 4,
                                              cache=ebenen.ErzeugerCache()).mean())
                       for b in range(8))
        hell = mittel()
        a.wert_setzen(0, "helligkeit", 0.2)
        self.assertLess(mittel(), hell * 0.5)
        self.assertAlmostEqual(V.beat_lesen(a.daten.ebenen[0], "helligkeit").bis, 0.2)

    def test_farbe_aendert_nie_helligkeit(self):
        a = self._arbeit()
        hell = [V.wert_lesen(e, "helligkeit") for e in a.daten.ebenen]
        a.farben_setzen(0, V._pal("Feuer"))
        a.remix(5)
        self.assertEqual([V.wert_lesen(e, "helligkeit") for e in a.daten.ebenen], hell)


class VorlagenTest(unittest.TestCase):

    def test_mindestens_zwoelf_eingebaut_alle_im_beat(self):
        from src.core.vj import ebenen
        self.assertGreaterEqual(len(V.EINGEBAUT), 12)
        self.assertEqual(len({v.schluessel for v in V.EINGEBAUT}), len(V.EINGEBAUT))
        for v in V.EINGEBAUT:
            if v.art == "medien":
                continue                     # ohne Medium schwarz (Hinweis)
            a = ebenen.clip_bild(v.daten, 48, 27, 0.0, cache=ebenen.ErzeugerCache())
            b = ebenen.clip_bild(v.daten, 48, 27, 0.5, cache=ebenen.ErzeugerCache())
            self.assertTrue((a != b).any(), f"{v.name} bewegt sich nicht im Beat")

    def test_filter_arten(self):
        arten = {v.art for v in V.EINGEBAUT}
        for a in ("tunnel", "ringe", "partikel", "verlauf", "spektrum", "medien",
                  "matrix"):
            self.assertIn(a, arten)
            self.assertTrue(all(v.art == a for v in V.alle(a)))

    def test_used_fields(self):
        self.assertNotIn("schritte_je_beat", [f.name for f in V.felder("tunnel")])
        self.assertIn("schritte_je_beat", [f.name for f in V.felder("matrix_plasma")])
        self.assertIn("medien_tempo", [f.name for f in V.felder("medien")])
        self.assertFalse(V.nutzt_farben("medien"))

    def test_alt_clip_ohne_tempo_bitgleich(self):
        from src.core.vj import ebenen
        alt = einfacher_clip("tunnel")
        neu = einfacher_clip("tunnel")
        neu.ebenen[0].bloecke[0].param["tempo"] = 1.0
        for beat in (0.0, 1.3, 7.75):
            a = ebenen.clip_bild(alt, 64, 36, beat, cache=ebenen.ErzeugerCache())
            b = ebenen.clip_bild(neu, 64, 36, beat, cache=ebenen.ErzeugerCache())
            self.assertTrue((a == b).all())

    def test_kosten(self):
        leicht = V.kosten(einfacher_clip("vollfarbe"))
        schwer = V.kosten(V.eingebaut("spektrum_tunnel").daten)
        self.assertLess(leicht.ms, schwer.ms)
        self.assertEqual(leicht.stufe, "leicht")

    def test_stapeln_hoechstens_drei(self):
        a = Arbeitskopie(einfacher_clip("tunnel"))
        self.assertTrue(a.stapeln(V.eingebaut("funkenregen")))
        self.assertTrue(a.stapeln(V.eingebaut("plasma")))
        self.assertFalse(a.stapeln(V.eingebaut("feuer")))
        self.assertEqual([e.bloecke[0].erzeuger for e in a.daten.ebenen],
                         ["tunnel", "partikel", "matrix_plasma"])
        self.assertEqual(a.daten.ebenen[1].mischmodus, "addieren")


class MakroTest(unittest.TestCase):

    def test_ein_regler_faehrt_mehrere_parameter(self):
        a = Arbeitskopie.aus_vorlage(V.eingebaut("tunnel_ringe"))
        ms = V.makros(a.daten)
        self.assertEqual(len(ms), V.MAKRO_ANZAHL)
        energie = next(i for i, m in enumerate(ms) if m.name == "Energie")
        self.assertEqual(len(ms[energie].ziele), 2)
        a.makro_setzen(energie, 1.0)
        self.assertEqual([V.wert_lesen(e, "tempo") for e in a.daten.ebenen], [2.0, 2.0])
        a.makro_setzen(energie, 0.0)
        self.assertEqual([V.wert_lesen(e, "tempo") for e in a.daten.ebenen], [0.5, 0.5])
        self.assertTrue(a.rueckgaengig())
        self.assertEqual([V.wert_lesen(e, "tempo") for e in a.daten.ebenen], [2.0, 2.0])

    def test_makros_bleiben_im_clip_und_laden_robust(self):
        a = Arbeitskopie.aus_vorlage(V.eingebaut("neon_tunnel"))
        tiefe = next(i for i, m in enumerate(V.makros(a.daten)) if m.name == "Beat-Tiefe")
        a.makro_setzen(tiefe, 0.25)
        d = ClipDaten.aus_dict(a.daten.als_dict())
        self.assertAlmostEqual(V.makros(d)[tiefe].wert, 0.25)
        self.assertAlmostEqual(d.ebenen[0].bloecke[0].modulatoren[0].tiefe, 0.25)
        d.rest["makros"] = ["kaputt", {"ziele": "x"}]
        self.assertEqual([m.name for m in V.makros(d)],
                         [m.name for m in V.standard_makros(d)])

    def test_regler_in_der_ansicht(self):
        from src.ui.vj.editor_view import VjEditorView
        _app()
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        with mock.patch.object(V, "ordner_vorgabe", ordner.name):
            v = VjEditorView(object(), uhr=_Uhr())
        self.addCleanup(v.deleteLater)
        v.galerie._oeffnen()
        hell = next(i for i, n in enumerate(v.makro_namen) if n.text() == "Helligkeit")
        v.makro_regler[hell].setValue(0)
        v._makro_bewegt(hell)
        _app().processEvents()
        self.assertAlmostEqual(V.wert_lesen(v.arbeit.daten.ebenen[0], "helligkeit"), 0.2)
        self.assertTrue(v.arbeit.dirty)


class EditorTest(_Basis):

    def test_beat_chip_legt_modulator_an_und_bild_bewegt_sich(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest
        uhr = _Uhr()
        v = self._ansicht(uhr)
        v.arbeit = Arbeitskopie(einfacher_clip("vollfarbe"), "Weiss")
        v.auffrischen()
        v.seite(1)
        v.show()
        self.app.processEvents()

        def bilder():
            out = []
            for b in (0.0, 0.5):
                uhr.beat = b
                v.vorschau_rechnen()
                out.append(v.vorschau.bild.copy())
            return out
        a, b = bilder()
        self.assertEqual(a, b, "ohne Modulator steht das Bild")
        zeile = next(z for z in v.feld_zeilen if z.feld.name == "helligkeit")
        # Finger-Tipp auf den Chip.
        dev = QTest.createTouchDevice()
        win = v.window().windowHandle()
        p = zeile.chip.mapTo(v.window(), QPoint(zeile.chip.width() // 2,
                                                zeile.chip.height() // 2))
        QTest.touchEvent(win, dev).press(0, p, win).commit()
        QTest.touchEvent(win, dev).release(0, p, win).commit()
        self.app.processEvents()
        if V.beat_lesen(v.arbeit.daten.ebenen[0], "helligkeit") is None:
            raise AssertionError("Touch kam nicht an")
            self.app.processEvents()
        mod = V.beat_lesen(v.arbeit.daten.ebenen[0], "helligkeit")
        self.assertIsNotNone(mod)
        self.assertEqual((mod.quelle, mod.teiler), ("puls", 1.0))
        a, b = bilder()
        self.assertNotEqual(a, b, "mit „+ Beat“ aendert sich das Bild im Beat")
        # Form/Rate/Tiefe aendern -> Modulator folgt.
        zeile = next(z for z in v.feld_zeilen if z.feld.name == "helligkeit")
        zeile.form.setCurrentIndex(zeile.form.findData("sinus"))
        zeile.rate.setCurrentIndex(zeile.rate.findData(4.0))
        zeile.tiefe.setValue(50)
        v._beat_geaendert(zeile)
        self.app.processEvents()
        mod = V.beat_lesen(v.arbeit.daten.ebenen[0], "helligkeit")
        self.assertEqual((mod.quelle, mod.teiler, mod.tiefe), ("sinus", 4.0, 0.5))

    def test_dirty_hinweis(self):
        v = self._ansicht()
        v.show()
        self.app.processEvents()
        v.galerie.filter_setzen("tunnel")
        v.galerie._oeffnen()
        self.assertEqual(v.stapel.currentIndex(), 1)
        self.assertTrue(v.dirty_lbl.isVisible(), "neue Kopie ist ungespeichert")
        self.assertTrue(v.speichern())
        self.assertFalse(v.dirty_lbl.isVisible())
        zeile = next(z for z in v.feld_zeilen if z.feld.name == "tempo")
        zeile.wert.setValue(2.0)
        zeile.wert.editingFinished.emit()
        self.assertTrue(v.dirty_lbl.isVisible())
        v.rueckgaengig()
        self.assertFalse(v.dirty_lbl.isVisible())

    def test_vorschau_ohne_programmer_werte(self):
        v = self._ansicht()
        v.show()
        with mock.patch.object(self.state, "set_programmer_value") as setz:
            v.galerie._oeffnen()
            for i in range(3):
                v.vorschau_rechnen(i * 0.5)
            v.remix(1)
            v.seite(0)
            v.vorschau_rechnen(1.0)
        setz.assert_not_called()

    def test_meine_andere_namen_ueberschreiben_sich_nie(self):
        """Pruefung VJ-8: „Größe“ und „Gr_e“ landeten in derselben Datei."""
        o = self._ordner.name
        for name, erz in (("Größe", "ringe"), ("Gr_e", "tunnel"), ("Gr_e", "verlauf"),
                          ("Ölwelle", "tunnel"), ("lwelle", "ringe")):
            V.meine_speichern(name, einfacher_clip(erz), ordner=o)
        meine = {v.name: v for v in V.meine(o)}
        self.assertEqual(sorted(meine), sorted(["Größe", "Gr_e", "Ölwelle", "lwelle"]))
        self.assertEqual(meine["Gr_e"].daten.ebenen[0].bloecke[0].erzeuger, "verlauf")
        self.assertEqual(meine["Größe"].daten.ebenen[0].bloecke[0].erzeuger, "ringe")

    def test_meine_vorlage_in_zweiter_show(self):
        from src.core.show.show_file import reset_show
        a = Arbeitskopie.aus_vorlage(V.eingebaut("sterne_verlauf"))
        a.beat_setzen(1, "deckkraft", "dreieck", 2.0, 0.7)
        a.umbenennen("Meine Sterne")
        a.als_vorlage()
        erwartet = a.daten.als_dict()
        erwartet.pop("vorlage_herkunft", None)
        reset_show()                                 # zweite Show
        self.assertEqual(clipbank.plaetze(self.state), {})
        v = self._ansicht()
        v.show()
        v.galerie.filter_setzen("meine")
        self.assertEqual([k.vorlage.name for k in v.galerie.kacheln], ["Meine Sterne"])
        v.galerie._oeffnen()
        self.assertTrue(v.speichern())
        cid = v.arbeit.clip_id
        f = self.state.function_manager.get(cid)
        got = f.daten.als_dict()
        self.assertTrue(got.pop("vorlage_herkunft").startswith("meine:"))
        self.assertEqual(got, erwartet)
        # Kopie in der Show: Vorlage loeschen aendert den Clip nicht.
        V.meine_loeschen(V.meine()[0])
        self.assertEqual(V.meine(), [])
        self.assertEqual(self.state.function_manager.get(cid).daten.als_dict()
                         ["ebenen"], erwartet["ebenen"])

    def test_gespeicherter_clip_in_bank_und_live_startbar(self):
        fid = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng, clip=True)
        st = L.LiveSteuerung(self.state)
        vorher = st.bank()                           # gemerkter Stand
        v = self._ansicht()
        v.galerie._oeffnen()
        v.platz.setValue(7)
        self.assertTrue(v.speichern())
        self.assertEqual(v.arbeit.platz, 7)
        bank = st.bank()
        self.assertNotEqual(bank.version, vorher.version)
        self.assertIsNotNone(bank.clip(7))
        deck = L.deck_aus_bank(bank)
        self.assertIn(7, deck.clip)
        k = deck.kacheln[7]
        st.starten(k, [(fid, 0)], "clip")
        self.assertEqual(self.state.get_programmer_value(fid, "vj_clip", head=1), 7)
        # Belegter Platz: nicht gespeichert, Show unveraendert.
        v2 = self._ansicht()
        v2.galerie._oeffnen()
        v2.platz.setValue(7)
        n = len(self.state.function_manager.all())
        self.assertFalse(v2.speichern())
        self.assertIn("belegt", v2.meldung.text())
        self.assertEqual(len(self.state.function_manager.all()), n)

    def test_aenderung_meldet_neuen_bank_stand(self):
        v = self._ansicht()
        v.galerie._oeffnen()
        v.speichern()
        st = L.LiveSteuerung(self.state)
        alt = st.bank().clip(v.arbeit.platz).als_dict()
        v.arbeit.wert_setzen(0, "tempo", 2.5)
        with mock.patch.object(clipbank, "melden", wraps=clipbank.melden) as m:
            self.assertTrue(v.speichern())
        m.assert_called()
        neu = st.bank().clip(v.arbeit.platz).als_dict()
        self.assertNotEqual(alt, neu)
        self.assertEqual(neu["ebenen"][0]["bloecke"][0]["param"]["tempo"], 2.5)

    def test_kachel_bearbeiten_oeffnet_editor(self):
        from PySide6.QtWidgets import QMenu
        from src.ui.vj import editor_view
        from src.ui.vj.live_deck import LiveDeckView
        BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng, clip=True)
        a = Arbeitskopie(einfacher_clip("ringe"), "Ringe")
        cid, platz = a.speichern(self.state)
        ed = self._ansicht()
        editor_view.registrieren(ed)
        live = LiveDeckView(self.state)
        self.addCleanup(live.deleteLater)
        live.neu_aufbauen()
        k = next(x for x in live._kacheln if x.kachel and x.kachel.platz == platz)
        self.assertTrue(k.lang_druck_menue_erlaubt())
        menue = QMenu()
        self.addCleanup(menue.deleteLater)
        k.menue_aktionen(menue)
        menue.actions()[0].trigger()
        self.assertEqual(ed.arbeit.clip_id, cid)
        self.assertEqual(ed.stapel.currentIndex(), 1)
        self.assertFalse(ed.arbeit.dirty)

    # ── VJ-18: langes Druecken am Finger = Menue „Bearbeiten“ ──────────────

    def _finger_deck(self, trigger: str):
        """Live-Deck mit einem Clip (``trigger``) im Fenster; echter Finger
        ueber ``ziehen_scrollen``. Gibt (deck, kachel, fid, menues, starts)."""
        from PySide6.QtWidgets import QMenu
        from src.ui import ziehen_scrollen as zs
        from src.ui.vj import live_deck
        from src.ui.vj.live_deck import LiveDeckView
        f = zs.einrichten(self.app)
        alt_aktiv = f.aktiv
        f.aktiv = True
        self.addCleanup(setattr, f, "aktiv", alt_aktiv)
        self.addCleanup(f._abbrechen)
        self.addCleanup(f._menue_aus)
        self.addCleanup(setattr, f, "_menue_schlucken", False)
        fid = BP.bildschirm_patchen(self.state, 1, 1, engine=self.eng, clip=True)
        daten = einfacher_clip("ringe")
        daten.trigger = trigger
        _cid, platz = Arbeitskopie(daten, "Ringe").speichern(self.state)
        live = LiveDeckView(self.state)
        self.addCleanup(live.deleteLater)
        live.resize(1200, 800)
        live.show()
        from PySide6.QtTest import QTest
        QTest.qWaitForWindowExposed(live)
        live.neu_aufbauen()
        self.app.processEvents()
        k = next(x for x in live._kacheln if x.kachel and x.kachel.platz == platz)
        self.assertEqual(k.kachel.trigger, trigger)
        menues = []

        class _Menue(QMenu):
            def exec(self, *a, **kw):          # nie blockierend
                menues.append([x.text() for x in self.actions()])

        p = mock.patch.object(live_deck, "QMenu", _Menue)
        p.start()
        self.addCleanup(p.stop)
        starts = []
        echt = live.steuerung.starten
        live.steuerung.starten = lambda *a, **kw: (starts.append(a), echt(*a, **kw))[1]
        return live, k, fid, menues, starts

    def _finger(self, k, halten_s: float):
        import time
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        win = k.window()
        geraet = getattr(type(self), "_geraet", None)
        if geraet is None:
            geraet = type(self)._geraet = QTest.createTouchDevice()
        p = k.mapTo(win, QPoint(k.width() // 2, k.height() // 2))
        QTest.touchEvent(win, geraet).press(0, p, win).commit()
        QApplication.processEvents()
        ende = time.monotonic() + halten_s
        unten = []
        while time.monotonic() < ende:
            QApplication.processEvents()
            unten.append(k.isDown())
            time.sleep(0.01)
        QTest.touchEvent(win, geraet).release(0, p, win).commit()
        QApplication.processEvents()
        return unten

    def _wert(self, fid):
        return self.state.get_programmer_value(fid, "vj_clip", head=1)

    def test_langdruck_auf_tipp_kachel_oeffnet_bearbeiten_ohne_start(self):
        """VJ-18: langes Druecken auf eine Toggle-/Normal-Kachel oeffnet das
        Menue mit „Bearbeiten“; der Clip startet NICHT."""
        from src.ui import ziehen_scrollen as zs
        for trigger in ("toggle", "normal"):
            with self.subTest(trigger=trigger):
                self.state.clear_programmer()
                live, k, fid, menues, starts = self._finger_deck(trigger)
                self.assertTrue(zs.lang_druck_menue_moeglich(k))
                self._finger(k, zs.LANG_MENUE_S + 0.4)
                self.assertEqual(len(menues), 1, "genau ein Menue")
                self.assertTrue(any("Bearbeiten" in t for t in menues[0]), menues)
                self.assertEqual(starts, [], "Langdruck startet keinen Clip")
                self.assertIn(self._wert(fid), (None, 0))
                self.assertFalse(k.isDown())
                live.close()

    def test_kurzer_tipp_startet_wie_bisher(self):
        live, k, fid, menues, starts = self._finger_deck("toggle")
        self._finger(k, 0.05)
        self.assertEqual(menues, [])
        self.assertEqual(len(starts), 1)
        self.assertEqual(self._wert(fid), k.kachel.platz)

    def test_gate_kachel_halten_bleibt_gate_ohne_menue(self):
        from src.ui import ziehen_scrollen as zs
        live, k, fid, menues, starts = self._finger_deck("gate")
        self.assertFalse(zs.lang_druck_menue_moeglich(k))
        gates = []
        echt = live.steuerung.gate
        live.steuerung.gate = lambda kachel, ziele, an, spur=None, name=None: (
            gates.append(an), echt(kachel, ziele, an, spur, name=name))[1]
        # Die Steuerung ist je AppState geteilt (VJ-11): Attrappe wieder weg.
        self.addCleanup(vars(live.steuerung).pop, "gate", None)
        unten = self._finger(k, zs.LANG_MENUE_S + 0.4)
        self.assertEqual(menues, [], "Gate: Halten ist Bedienung, kein Menue")
        self.assertTrue(all(unten), "Gate bleibt die ganze Zeit gedrueckt")
        self.assertEqual(gates, [True, False])
        self.assertEqual(starts, [])

    def test_party_modus_kein_menue(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QContextMenuEvent
        from src.ui import ziehen_scrollen as zs
        live, k, fid, menues, starts = self._finger_deck("toggle")
        live.party_setzen(True)
        self.app.processEvents()
        self.assertFalse(zs.lang_druck_menue_moeglich(k))
        self._finger(k, zs.LANG_MENUE_S + 0.4)
        self.assertEqual(menues, [], "Party: kein Menue am Finger")
        # Rechtsklick im Party-Modus ebenfalls ohne Menue (Live-Schutz).
        ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5),
                               k.mapToGlobal(QPoint(5, 5)))
        self.app.sendEvent(k, ev)
        self.assertEqual(menues, [])
        live.party_setzen(False)
        self.app.sendEvent(k, QContextMenuEvent(QContextMenuEvent.Reason.Mouse,
                                                QPoint(5, 5), k.mapToGlobal(QPoint(5, 5))))
        self.assertEqual(len(menues), 1)

    def test_stapeln_aus_galerie(self):
        v = self._ansicht()
        v.galerie._oeffnen()
        n = len(v.arbeit.daten.ebenen)
        v.seite(0)
        v.galerie.filter_setzen("partikel")
        v.galerie._stapeln()
        self.assertEqual(len(v.arbeit.daten.ebenen), n + 1)
        self.assertEqual(v.arbeit.daten.ebenen[-1].bloecke[0].erzeuger, "partikel")
        self.assertEqual(len(v.ebenen_zeilen()), n + 1)

    def test_alt_show_clip_laedt(self):
        """Clip aus einer Show vor VJ-8 (ohne tempo/vorlage_herkunft)."""
        from src.core.engine.vj_clip import VjClip
        alt = {"type": "efx", "name": "Alt", "id": 4711, "is_vj_clip": True,
               "vj_clip": {"version": 1, "laenge_beats": 8, "ebenen": [
                   {"id": 1, "bloecke": [{"id": 1, "erzeuger": "tunnel",
                                          "laenge_beats": 8}]}]}}
        c = VjClip.from_dict(alt)
        self.state.function_manager.add(c)
        clipbank.belegen(self.state, c.id)
        v = self._ansicht()
        self.assertTrue(v.clip_oeffnen(c.id))
        self.assertEqual(V.wert_lesen(v.arbeit.daten.ebenen[0], "tempo"), 1.0)
        self.assertFalse(v.arbeit.dirty)
        self.assertIsInstance(v.arbeit.daten, ClipDaten)

    def test_touch_44px_ziele(self):
        from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox,
                                       QLineEdit, QSlider)
        from src.ui import touch_keyboard
        alt = touch_keyboard.is_touch_mode()
        touch_keyboard.setze_touch_modus(True)
        self.addCleanup(touch_keyboard.setze_touch_modus, alt)
        v = self._ansicht()
        v.galerie._oeffnen()
        v.arbeit.beat_setzen(0, "helligkeit", "puls")
        v.auffrischen()
        ziele = (v.findChildren(QAbstractButton) + v.findChildren(QComboBox)
                 + v.findChildren(QSlider) + v.findChildren(QAbstractSpinBox)
                 + v.findChildren(QLineEdit))
        self.assertGreater(len(ziele), 30)
        for w in ziele:
            if w.inherits("QScrollBar") or isinstance(w.parentWidget(),
                                                      (QAbstractSpinBox, QComboBox)):
                continue
            self.assertGreaterEqual(w.minimumHeight(), 44, str(w))
            self.assertGreaterEqual(w.minimumWidth(), 44, str(w))

    def test_abbau_still_an_ereignis_overrides(self):
        from src.ui.vj import editor_view
        for cls in vars(editor_view).values():
            if isinstance(cls, type) and cls.__module__ == editor_view.__name__:
                for name, f in vars(cls).items():
                    if name.endswith("Event"):
                        self.assertTrue(getattr(f, "__abbau_still__", False),
                                        f"{cls.__name__}.{name} ohne @abbau_still")
        from src.ui.vj.live_deck import KachelKnopf
        self.assertTrue(KachelKnopf.contextMenuEvent.__abbau_still__)

    def test_abbau_ohne_warnungen(self):
        import gc
        import warnings
        v = self._ansicht()
        v.show()
        self.app.processEvents()
        v.galerie._oeffnen()
        v._takt.timeout.emit()
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            v.hide()
            v.deleteLater()
            self.app.processEvents()
            del v
            gc.collect()
            self.app.processEvents()
        self.assertEqual([str(x.message) for x in w], [])


if __name__ == "__main__":
    unittest.main()
