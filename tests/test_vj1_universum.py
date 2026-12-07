"""VJ-1c: das Bildschirm-Universum geht auf KEINEN Ausgabeweg.

Die Bildschirm-Steuerwerte (Master, Bereichs-Dimmer, Inhalt, Text …) wuerden
sonst als DMX/Art-Net-Broadcast ein echtes Rig treffen. Die Sperre sitzt
zentral im Adapter-Block von ``OutputManager._send_all`` (alle fuenf Wege:
Enttec, uDMX, Art-Net, sACN, DDP — auch im Schlussbild), weil die
Ausgangs-Konfiguration (``universes.json``) beim Laden Adapter auf jedem
Universum anlegen kann. ``add_*`` lehnt zusaetzlich ab (zweite Schicht).

Es wird an kein Geraet gesendet — alle Ausgaenge sind Attrappen.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from _fixture_quelle import frische_library                        # noqa: E402

from src.core.dmx import output_manager as om_mod                  # noqa: E402
from src.core.dmx.output_manager import OutputManager              # noqa: E402
from src.core.vj import bildschirm_profil as BP                    # noqa: E402

BU = 32          # Bildschirm-Universum
LAMPE = 1        # Kontrolle: ein normales Universum sendet weiter


# ── Attrappen ────────────────────────────────────────────────────────────────

class _Enttec:
    process_isolated = False

    def __init__(self, port="", *a, **k):
        self.port = port
        self.bilder: list = []
        self.zu = False

    def send_dmx(self, *args):
        self.bilder.append(args)

    def ausschreiben(self, frist_s=0.3):
        return True

    def is_open(self):
        return not self.zu

    def is_connected(self):
        return not self.zu

    def close(self):
        self.zu = True


class _Udmx(_Enttec):
    ausschreiben = None

    def __init__(self, schluessel="", streng=False):
        super().__init__(schluessel)

    def setze_streng(self, an):
        pass


class _Netz(_Enttec):
    def __init__(self, target_ip=None, *a, **k):
        super().__init__("")
        self.target_ip = target_ip or ""
        self._target_ip = target_ip


class _Strom:
    """DDP-Strom-Attrappe: zaehlt gesetzte Teile und gesendete Bilder."""

    def __init__(self, target_ip, port=None):
        self.target_ip = target_ip
        self._nutzer = 0
        self._teile: list = []
        self.gesetzt: list = []
        self.gesendet = 0

    def setze(self, offset, daten):
        self.gesetzt.append((offset, bytes(daten)))

    def senden(self):
        self.gesendet += 1
        return 1

    def close(self):
        pass


class _MitAttrappen(unittest.TestCase):

    def setUp(self):
        self.gebaut: list = []
        orig = (om_mod.ArtNetSender, om_mod.SACNSender, om_mod._make_enttec_device,
                om_mod._make_udmx_device, om_mod.DDPStrom)

        def merke(klasse):
            def bauen(*a, **k):
                dev = klasse(*a, **k)
                self.gebaut.append(dev)
                return dev
            return bauen

        om_mod.ArtNetSender = merke(_Netz)
        om_mod.SACNSender = merke(_Netz)
        om_mod._make_enttec_device = merke(_Enttec)
        om_mod._make_udmx_device = merke(_Udmx)
        om_mod.DDPStrom = merke(_Strom)

        def zurueck():
            (om_mod.ArtNetSender, om_mod.SACNSender, om_mod._make_enttec_device,
             om_mod._make_udmx_device, om_mod.DDPStrom) = orig
        self.addCleanup(zurueck)

    @staticmethod
    def pakete(dev) -> int:
        if isinstance(dev, _Strom):
            return len(dev.gesetzt) + dev.gesendet
        return len(dev.bilder)


# Je Weg: (Zeile in universes.json, Registry-Name)
WEGE = {
    "Enttec": {"output": "Enttec", "patch": "/dev/ttyUSB-VJ1-TEST"},
    "uDMX": {"output": "uDMX", "patch": "16c0:05dc@9-9"},
    "ArtNet": {"output": "ArtNet", "patch": "255.255.255.255"},
    "sACN": {"output": "sACN", "patch": ""},
    "DDP": {"output": "DDP", "patch": "192.0.2.77"},
}


class ManagerTest(_MitAttrappen):
    """Am OutputManager allein: alle fuenf Wege gleichzeitig eingetragen."""

    def _manager(self):
        om = OutputManager()
        for u in (LAMPE, BU):
            om.add_universe(u)
            for a in range(1, 40):
                om.universes[u].set_channel(a, 200)
        for u in (LAMPE, BU):
            om.add_enttec(u, f"/dev/ttyUSB-T{u}")
            om.add_udmx(u, f"16c0:05dc@{u}")
            om.add_artnet(u, "255.255.255.255")
            om.add_sacn(u, None)
            om.add_ddp(u, f"192.0.2.{u}")
        return om

    def _je_universum(self, om):
        reg = {u: [om._enttec_outputs[u], om._udmx_tabelle()[u], om._artnet_outputs[u],
                   om._sacn_outputs[u], om._ddp_tabelle()[u].strom] for u in (LAMPE, BU)}
        return reg

    def test_alle_fuenf_wege_null_pakete_display_frame_gefuellt(self):
        om = self._manager()
        reg = self._je_universum(om)
        om.setze_bildschirm_universen({BU})
        om._send_all()
        om._send_all()
        for dev in reg[BU]:
            self.assertEqual(self.pakete(dev), 0, type(dev).__name__)
        for dev in reg[LAMPE]:
            self.assertGreater(self.pakete(dev), 0, "Kontrolle: Lampen-Universum sendet")
        self.assertEqual(om.get_display_frame(BU)[0], 200, "der Bildschirm liest daraus")
        self.assertFalse(om.sendet_wirklich(BU))
        self.assertTrue(om.sendet_wirklich(LAMPE))
        status = [e for e in om.ausgabe_status() if e["universum"] == BU]
        self.assertEqual(len(status), 5)
        for e in status:
            self.assertEqual(e["zustand"], "virtuell (Bildschirm)")
            self.assertIsNone(e["verbunden"], "kein Alarm und kein Haken")

    def test_ohne_sperre_gingen_pakete_raus(self):
        """Positivkontrolle: ohne Meldung des Universums sendet es."""
        om = self._manager()
        reg = self._je_universum(om)
        om._send_all()
        for dev in reg[BU]:
            self.assertGreater(self.pakete(dev), 0, type(dev).__name__)

    def test_schlussbild_sendet_nichts(self):
        om = self._manager()
        reg = self._je_universum(om)
        om.setze_bildschirm_universen({BU})
        om._send_all(schlussbild=True)
        om.remove_output(BU, schlussbild=True)
        for dev in reg[BU]:
            self.assertEqual(self.pakete(dev), 0, type(dev).__name__)
        self.assertGreater(self.pakete(reg[LAMPE][0]), 0)

    def test_add_lehnt_ab(self):
        om = OutputManager()
        om.add_universe(BU)
        om.setze_bildschirm_universen({BU})
        for aufruf in (lambda: om.add_enttec(BU, "/dev/ttyUSB-X"),
                       lambda: om.add_udmx(BU, "16c0:05dc@1"),
                       lambda: om.add_artnet(BU, "255.255.255.255"),
                       lambda: om.add_sacn(BU, None),
                       lambda: om.add_ddp(BU, "192.0.2.5")):
            with self.assertRaisesRegex(ValueError, "Bildschirm-Universum"):
                aufruf()
        self.assertFalse(om.sendet_wirklich(BU))
        self.assertEqual(om.ausgabe_status(), [])

    def test_schlussbild_bei_haengendem_thread_sendet_nichts(self):
        """Pruefung: auch der Notweg ``_haengend_abbauen`` (Ausgabe-Thread
        haengt beim Beenden) rechnet ein Schlussbild und sendet es an
        Art-Net/sACN und prozessisolierte Enttec/uDMX — nie aufs
        Bildschirm-Universum."""
        om = self._manager()
        reg = self._je_universum(om)
        for u in (LAMPE, BU):
            om._enttec_outputs[u].process_isolated = True
        om.setze_bildschirm_universen({BU})
        om._haengend_abbauen(schlussbild=True)
        for dev in reg[BU]:
            self.assertEqual(self.pakete(dev), 0, type(dev).__name__)
        self.assertGreater(self.pakete(reg[LAMPE][2]), 0, "Kontrolle Art-Net")
        self.assertGreater(self.pakete(reg[LAMPE][0]), 0, "Kontrolle Enttec")

    def test_lade_fenster_haelt_die_sperre(self):
        """Beim Show-Laden ist der Patch kurz leer — die Sperre vom
        Ladebeginn gilt weiter, das eingefrorene Bild traegt Bildschirmwerte."""
        om = self._manager()
        reg = self._je_universum(om)
        om.setze_bildschirm_universen({BU})
        with om.lade_sperre():
            om.setze_bildschirm_universen(())        # leerer Zwischen-Patch
            om._send_all()
            self.assertFalse(om.sendet_wirklich(BU))
        for dev in reg[BU]:
            self.assertEqual(self.pakete(dev), 0, type(dev).__name__)


class ShowKonfigTest(_MitAttrappen):
    """Mit dem echten AppState: die Ausgangs-Konfiguration legt beim Laden
    einen Ausgang auf dem Universum an, DANACH wird dort ein Bildschirm
    gepatcht. Gesendet werden darf trotzdem nichts."""

    def setUp(self):
        super().setUp()
        from src.core.app_state import clear_channel_cache, get_state
        from src.core.show.show_file import reset_show
        self.eng = frische_library(self)
        clear_channel_cache()
        self.addCleanup(clear_channel_cache)
        reset_show()
        self.addCleanup(reset_show)
        self.state = get_state()
        self.addCleanup(self.state.clear_programmer)
        self.tmp = tempfile.mkdtemp(prefix="lightos_vj1_univ_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        om = self.state.output_manager
        self.addCleanup(lambda: [om.remove_output(u) for u in (LAMPE, BU)])

    def _konfig(self, zeile):
        pfad = os.path.join(self.tmp, "universes.json")
        rows = [dict(num=BU, name="VJ", **zeile),
                dict(num=LAMPE, name="Rig", output="ArtNet", patch="192.0.2.10")]
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump(rows, f)
        return pfad

    def test_alle_wege_aus_der_show_konfiguration(self):
        for name, zeile in WEGE.items():
            with self.subTest(weg=name):
                self.gebaut.clear()
                from src.core.show.show_file import reset_show
                reset_show()
                om = self.state.output_manager
                self.state.apply_output_config(self._konfig(zeile))
                angelegt = [d for d in self.gebaut]
                self.assertEqual(len(angelegt), 2, "Vorbedingung: beide Ausgaenge angelegt")
                vj, lampe = angelegt[0], angelegt[1]
                fid = BP.bildschirm_patchen(self.state, 2, 2, universum=BU,
                                            engine=self.eng)
                self.assertIn(BU, om.bildschirm_universen())
                for k in ("intensity", "intensity#1", "vj_inhalt"):
                    self.state.programmer.setdefault(fid, {})[k] = 200
                self.state._render_frame(0.02)
                om._send_all()
                frame = om.get_display_frame(BU)
                self.assertEqual(frame[0], 200, "Display-Frame gefuellt (Master)")
                om._send_all(schlussbild=True)
                self.assertEqual(self.pakete(vj), 0, name)
                self.assertGreater(self.pakete(lampe), 0, "Kontrolle")
                self.assertFalse(om.sendet_wirklich(BU))
                # Erneutes Anwenden: add_* lehnt jetzt ab (zweite Schicht) —
                # der Lampen-Ausgang wird trotzdem eingerichtet.
                self.gebaut.clear()
                self.state.apply_output_config(self._konfig(zeile))
                self.assertEqual(len(self.gebaut), 1, name)
                om.remove_output(BU)
                om.remove_output(LAMPE)

    def test_sperre_steht_schon_beim_veroeffentlichen_des_plans(self):
        """Pruefung: zwischen Plan-Tausch und Sperre darf kein Frame mit
        Bildschirmwerten an einen Ausgang gehen — beim Patchen (neu) wie
        beim Entfernen (alter Bildschirm-Frame)."""
        om = self.state.output_manager
        self.state.apply_output_config(self._konfig(WEGE["ArtNet"]))
        gesehen: list = []
        orig = self.state._get_plan_lock

        class _Spion:
            def __init__(s, lock):
                s.lock = lock

            def __enter__(s):
                return s.lock.__enter__()

            def __exit__(s, *a):
                r = s.lock.__exit__(*a)
                patch = getattr(self.state, "_plan_patch", None) or ()
                hat = any(BP.ist_bildschirm(f) for f in patch)
                gesehen.append((hat, BU in om.bildschirm_universen()))
                return r

        self.state._get_plan_lock = lambda: _Spion(orig())
        self.addCleanup(lambda: setattr(self.state, "_get_plan_lock", orig))
        fid = BP.bildschirm_patchen(self.state, 2, 2, universum=BU, engine=self.eng)
        self.assertIn((True, True), gesehen)
        self.assertNotIn((True, False), gesehen, "Plan mit Bildschirm ohne Sperre")
        gesehen.clear()
        self.state.remove_fixture(fid)
        self.assertTrue(gesehen, "Vorbedingung: Plan neu gebaut")
        self.assertEqual(gesehen[0], (False, True),
                         "Sperre faellt erst nach dem Plan-Tausch")
        self.assertNotIn(BU, om.bildschirm_universen())


if __name__ == "__main__":
    unittest.main()
