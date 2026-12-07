"""Patch-Ansicht — Geräte patchen und verwalten."""
from __future__ import annotations
from contextlib import nullcontext
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QLabel, QMessageBox, QAbstractItemView,
    QDialog, QFormLayout, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox,
    QDialogButtonBox,
    QCheckBox
)
from PySide6.QtCore import Qt, QLocale
from PySide6.QtGui import QColor
from src.ui.widgets import mini_icons as _mini
from src.ui.widgets.select_all_spinbox import SelectAllSpinBox
from src.core.pixel_order import (ELEMENT_ROTATIONS, PIXEL_ORDERS,
                                  PIXEL_ORDER_LABELS,
                                  normalize_element_rotation,
                                  normalize_pixel_order)
from src.core.app_state import (get_state, AppState, _geraet_geaendert_text, color_head_count,
                                 get_channels_for_patched, viz_model_for)
from src.core.database import fixture_db as fdb
from src.core.database.models import PatchedFixture
from src.ui.widgets.fixture_browser import FixtureBrowserDialog, typ_anzeige
from src.ui import dialog_hilfe

TYPE_COLORS = {
    "moving_head": "#1a4a6e",
    "par":         "#1a5c1a",
    "led_bar":     "#4a3a00",
    "strobe":      "#5c2020",
    "dimmer":      "#2a2a2a",
    "scanner":     "#1a3a5c",
    "laser":       "#2a0a3a",
    "matrix":      "#3a2e0a",   # FM-13: Pixel-Panel (gold-orange, wie das Icon)
    "smoke":       "#2e2e2e",
    "hazer":       "#263030",
    "screen":      "#0a2e3a",   # VJ-1: Bildschirm / Beamer
    "other":       "#222233",
}

COLS = ["FID", "Label", "Hersteller", "Gerät", "Modus", "Univ.", "Adresse", "Kanäle", "Typ"]


# ── UI-03: Fixture-Kopieren mit Offset ──────────────────────────────────────
def plan_offset_copies(source, count: int, offset: int, base_fid: int,
                       univ_size: int = 512) -> tuple[list[dict], int]:
    """Plant ``count`` Kopien von ``source`` mit Adress-Abstand ``offset`` im
    selben Universum. Reine Logik (testbar, kein Qt/DB).

    Liefert ``(specs, skipped)``: ``specs`` = Liste ``{fid, universe, address}``;
    Kopien, deren Adressbereich ueber ``univ_size`` liefe (oder < 1), werden
    uebersprungen und in ``skipped`` gezaehlt. fids werden ab ``base_fid``
    LUECKENLOS nur fuer tatsaechlich geplante Kopien vergeben (kein Loch durch
    uebersprungene)."""
    ch = max(1, int(getattr(source, "channel_count", 1)))
    base_addr = int(source.address)
    universe = int(source.universe)
    specs: list[dict] = []
    skipped = 0
    for i in range(1, int(count) + 1):
        addr = base_addr + i * int(offset)
        if addr < 1 or addr + ch - 1 > univ_size:
            skipped += 1
            continue
        specs.append({"fid": base_fid + len(specs),
                      "universe": universe, "address": addr})
    return specs, skipped


def _copy_fixture(src: PatchedFixture, fid: int, universe: int,
                  address: int) -> PatchedFixture:
    """Vollstaendige Kopie von ``src`` mit neuer fid/Universe/Adresse (Profil,
    Modus, Typ und alle Pan/Tilt/Spider-Einstellungen werden uebernommen)."""
    return PatchedFixture(
        fid=fid,
        label=src.label,
        fixture_profile_id=src.fixture_profile_id,
        mode_name=src.mode_name,
        universe=universe,
        address=address,
        channel_count=src.channel_count,
        manufacturer_name=src.manufacturer_name,
        fixture_name=src.fixture_name,
        fixture_type=src.fixture_type,
        invert_pan=src.invert_pan,
        invert_tilt=src.invert_tilt,
        swap_pan_tilt=src.swap_pan_tilt,
        spider_mirrored=src.spider_mirrored,
        spider_dual_tilt=src.spider_dual_tilt,
        # FM-HEADLAYOUT: Mehrkopf-Programmiermodus mitkopieren (sonst faellt die
        # Kopie still auf den ORM-Default 'auto' zurueck).
        head_mode=getattr(src, "head_mode", "auto") or "auto",
        # Ohne dies faellt eine mit Offset kopierte Matrix auf `rowwise`
        # zurueck — man kopiert vier Panels und drei davon zaehlen anders als
        # das Original, ohne dass man etwas umgestellt haette.
        pixel_order=getattr(src, "pixel_order", "rowwise") or "rowwise",
        element_rotation=int(getattr(src, "element_rotation", 0) or 0),
        element_flip=bool(getattr(src, "element_flip", False)),
        # LAS-30: Laser-Montage gehoert wie invert_pan zum Geraetetyp/Aufbau.
        invert_laser_x=bool(getattr(src, "invert_laser_x", False)),
        invert_laser_y=bool(getattr(src, "invert_laser_y", False)),
        swap_laser_xy=bool(getattr(src, "swap_laser_xy", False)),
        pan_range_deg=src.pan_range_deg,
        tilt_range_deg=src.tilt_range_deg,
        pan_zero_dmx=src.pan_zero_dmx,
        tilt_zero_dmx=src.tilt_zero_dmx,
        # VIZ-55: der Einmess-Versatz gehoert zum KONKRETEN Geraet am konkreten
        # Standort — eine Kopie haengt woanders und startet uneingemessen.
        aim_offset_pan=0.0,
        aim_offset_tilt=0.0,
        # LAS-05: sonst wuerde die Kopie eines Netzwerk-Lasers still zum
        # DMX-Geraet (ORM-Default 'dmx') und verloere ihre Ziel-IP.
        protocol=getattr(src, "protocol", "dmx") or "dmx",
        net_host=getattr(src, "net_host", "") or "",
    )


class CopyWithOffsetDialog(QDialog):
    """Fragt Anzahl der Kopien + Adress-Abstand (Offset) ab (UI-03)."""

    def __init__(self, default_offset: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Mit Offset kopieren")
        form = QFormLayout(self)
        self._spin_count = SelectAllSpinBox()   # UXT-11a
        self._spin_count.setRange(1, 512)
        self._spin_count.setValue(1)
        self._spin_offset = SelectAllSpinBox()   # UXT-11a
        self._spin_offset.setRange(1, 512)
        self._spin_offset.setValue(max(1, int(default_offset)))
        form.addRow("Anzahl Kopien:", self._spin_count)
        form.addRow("Adress-Abstand:", self._spin_offset)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def count(self) -> int:
        return self._spin_count.value()

    def offset(self) -> int:
        return self._spin_offset.value()


class _DmxMitteSpin(QDoubleSpinBox):
    """UI-77 (Review): Punkt wird wie Komma gelesen. Ohne dies verwarf das
    deutsche Feld den getippten Punkt still — „167.5“ wurde 167,00, genau die
    stille Abrundung, die UI-77 beheben soll."""

    def _komma(self, text: str) -> str:
        return text.replace(".", self.locale().decimalPoint())

    def validate(self, text, pos):
        return super().validate(self._komma(text), pos)

    def valueFromText(self, text):
        return super().valueFromText(self._komma(text))


def _dmx_mitte_spin() -> QDoubleSpinBox:
    """UI-77: Eingabefeld fuer Pan-/Tilt-Mitte (DMX 0..255, zwei Nachkommastellen,
    deutsches Komma unabhaengig von der System-Sprache; Punkt geht auch)."""
    sp = _DmxMitteSpin()
    loc = QLocale(QLocale.Language.German, QLocale.Country.Germany)
    loc.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
    sp.setLocale(loc)
    sp.setDecimals(2)
    sp.setRange(0.0, 255.0)
    sp.setSingleStep(0.5)
    return sp


class _AdressSpin(QSpinBox):
    """FM-83 Nr. 3: DMX-Startadresse, die beim Tippen nichts verschluckt.

    Vorher stand das Maximum direkt auf der hoechsten Startadresse
    (``512 - Kanaele + 1``): bei 506 verwarf der Validator die dritte Ziffer
    von „510“ still, aus 510 wurde 51 — und daraus ein Adresskonflikt. Jetzt
    nimmt das Feld bis 999 an; die echte Grenze (``obergrenze``) meldet der
    Dialog und klemmt beim Verlassen des Feldes bzw. beim Speichern sichtbar.
    Die Pfeile gehen nie ueber die Grenze."""

    EINGABE_MAX = 999

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ober = 512
        self.setRange(1, self.EINGABE_MAX)
        self.editingFinished.connect(self.klemmen)

    def setze_obergrenze(self, n: int) -> None:
        self._ober = max(1, min(512, int(n)))

    def obergrenze(self) -> int:
        return self._ober

    def maximum(self) -> int:
        """Fuer Python-Aufrufer (Ziffernblock im Touch-Modus: „Bereich 1 …
        N“, Taste „Max“) die ECHTE Grenze — nicht die Tipp-Grenze 999. Der
        Qt-Validator liest das C++-Maximum und laesst weiter bis 999 zu."""
        return self._ober

    def zu_gross(self) -> bool:
        return self.value() > self._ober

    def klemmen(self) -> None:
        if self.zu_gross():
            self._geklemmt = True
            self.setValue(self._ober)

    def geklemmt_abholen(self) -> bool:
        """Wurde seit der letzten Abfrage auf die Grenze geklemmt?"""
        war = getattr(self, "_geklemmt", False)
        self._geklemmt = False
        return war

    def stepBy(self, steps: int) -> None:
        super().stepBy(steps)
        self.klemmen()


class PatchFixtureEditDialog(QDialog):
    """Dialog zum Bearbeiten eines gepatchten Geraets."""

    def __init__(self, state: AppState, fixture: PatchedFixture, parent=None):
        super().__init__(parent)
        self._state = state
        self._fixture = fixture
        self.result_updates: dict | None = None
        # FM-HEADLAYOUT: Wunsch „Kopf-Matrix soll existieren" (Modus „Köpfe
        # einzeln"). Der Aufrufer stellt sie NACH dem Persistieren her — im
        # _on_accept waere der Zustand (Modus/Label/Modus-Kanalzahl) noch stale.
        self.wants_head_group: bool = False
        self._modes = fdb.get_modes(fixture.fixture_profile_id) if fixture.fixture_profile_id else []
        self.setWindowTitle("Gerät bearbeiten")
        self.setMinimumWidth(440)
        self._setup_ui()
        self._validate()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        form = QFormLayout()

        form.addRow("FID:", QLabel(str(self._fixture.fid)))
        form.addRow("Hersteller:", QLabel(self._fixture.manufacturer_name or "-"))
        form.addRow("Gerät:", QLabel(self._fixture.fixture_name or "-"))

        self._edit_label = QLineEdit(self._fixture.label)
        form.addRow("Label:", self._edit_label)

        self._combo_mode = QComboBox()
        current_mode_idx = -1
        # FM-73: der Modus des Geraets nach der gemeinsamen Regel, aber NUR
        # Stufe 1 (Name; bei gleichnamigen die Kanalzahl) — vorher gewann
        # unter gleichnamigen Modi der letzte Eintrag. Fehlt der Name, bleibt
        # es wie bisher beim ersten Eintrag der Liste.
        from src.core.database.modus_wahl import gleichnamiger_modus
        aktuell = gleichnamiger_modus(self._modes, self._fixture.mode_name,
                                      self._fixture.channel_count)
        for i, m in enumerate(self._modes):
            self._combo_mode.addItem(f"{m.name} ({m.channel_count}ch)", (m.name, m.channel_count))
            if m is aktuell:
                current_mode_idx = i
        if current_mode_idx >= 0:
            self._combo_mode.setCurrentIndex(current_mode_idx)
        elif self._modes:
            self._combo_mode.setCurrentIndex(0)
        self._combo_mode.currentIndexChanged.connect(self._on_mode_changed)
        form.addRow("Modus:", self._combo_mode)

        self._spin_universe = QSpinBox()
        self._spin_universe.setRange(1, 32)
        self._spin_universe.setValue(max(1, min(32, int(self._fixture.universe))))
        self._spin_universe.valueChanged.connect(self._validate)
        form.addRow("Universum:", self._spin_universe)

        self._spin_address = _AdressSpin()
        self._spin_address.setValue(max(1, min(512, int(self._fixture.address))))
        self._spin_address.valueChanged.connect(self._validate)
        form.addRow("DMX-Adresse:", self._spin_address)

        # LAS-05/06: Laser koennen statt DMX ueber ein Netzwerk-Protokoll
        # laufen (Punkt-Streaming: Ether Dream oder IDN). Universe/Adresse sind
        # dann bedeutungslos und werden deaktiviert; stattdessen zaehlt die IP.
        self._combo_protocol = None
        self._edit_net_host = None
        if (self._fixture.fixture_type or "").lower() == "laser":
            self._combo_protocol = QComboBox()
            self._combo_protocol.addItem("DMX (Universum/Adresse)", "dmx")
            self._combo_protocol.addItem("Ether Dream (Netzwerk)", "etherdream")
            self._combo_protocol.addItem("IDN / ILDA Digital Network", "idn")
            current_proto = (getattr(self._fixture, "protocol", "dmx")
                             or "dmx").lower()
            idx = self._combo_protocol.findData(current_proto)
            self._combo_protocol.setCurrentIndex(idx if idx >= 0 else 0)
            self._combo_protocol.currentIndexChanged.connect(
                self._on_protocol_changed)
            self._combo_protocol.setToolTip(
                "Wie wird dieser Laser angesteuert?\n"
                "DMX: klassisch über Universum/Adresse.\n"
                "Ether Dream / IDN: Punkt-Streaming über das Netzwerk an eine\n"
                "Laser-DAC (IP unten angeben). Not-Aus/BLACKOUT wirken\n"
                "auch auf den Netzwerk-Pfad.")
            form.addRow("Protokoll:", self._combo_protocol)
            self._edit_net_host = QLineEdit(
                getattr(self._fixture, "net_host", "") or "")
            self._edit_net_host.setPlaceholderText("z. B. 192.0.2.50")
            form.addRow("Netzwerk-Adresse:", self._edit_net_host)
            # NUR Enabled-Zustaende syncen — _on_protocol_changed() wuerde
            # _validate() rufen, aber _lbl_channels/_lbl_warn existieren an
            # dieser Stelle des Aufbaus noch nicht (kommen weiter unten).
            network = (self._combo_protocol.currentData() or "dmx") != "dmx"
            self._spin_universe.setEnabled(not network)
            self._spin_address.setEnabled(not network)
            self._edit_net_host.setEnabled(network)

        self._lbl_channels = QLabel("")
        form.addRow("Kanäle:", self._lbl_channels)

        # LAS-30: Laser-Ausrichtung je Montage (haengend/stehend) — nur Laser.
        self._chk_inv_lx = self._chk_inv_ly = self._chk_swap_lxy = None
        self._lbl_laser_achsen = None
        if (self._fixture.fixture_type or "").lower() == "laser":
            from src.core.laser.achsen import profil_beschreibung
            self._chk_inv_lx = QCheckBox("X-Achse umkehren")
            self._chk_inv_lx.setChecked(
                bool(getattr(self._fixture, "invert_laser_x", False)))
            self._chk_inv_ly = QCheckBox("Y-Achse umkehren")
            self._chk_inv_ly.setChecked(
                bool(getattr(self._fixture, "invert_laser_y", False)))
            self._chk_swap_lxy = QCheckBox("X/Y tauschen")
            self._chk_swap_lxy.setChecked(
                bool(getattr(self._fixture, "swap_laser_xy", False)))
            try:
                _beschr = profil_beschreibung(
                    get_channels_for_patched(self._fixture))
            except Exception:
                _beschr = ""
            _tip = ("Je nach Montage (hängend/stehend) die Laser-Position "
                    "spiegeln oder X/Y tauschen — wirkt auf Programmer, Cues, "
                    "EFX und Netzwerk-Laser. Das 3D-Bild zeigt weiter die "
                    "programmierte Richtung. Abschalt-/NOT-AUS-Werte bleiben "
                    "unberührt.")
            for _c in (self._chk_inv_lx, self._chk_inv_ly, self._chk_swap_lxy):
                _c.setToolTip(_tip)
            form.addRow("Laser-Ausrichtung:", self._chk_inv_lx)
            form.addRow("", self._chk_inv_ly)
            form.addRow("", self._chk_swap_lxy)
            if _beschr:
                self._lbl_laser_achsen = QLabel(_beschr)
                self._lbl_laser_achsen.setWordWrap(True)
                form.addRow("", self._lbl_laser_achsen)

        # Moving-Head-Ausrichtung (M3.4): Pan/Tilt invertieren/tauschen.
        self._chk_inv_pan = self._chk_inv_tilt = self._chk_swap = None
        if (self._fixture.fixture_type or "") in ("moving_head", "scanner"):
            self._chk_inv_pan = QCheckBox("Pan invertieren")
            self._chk_inv_pan.setChecked(bool(self._fixture.invert_pan))
            self._chk_inv_tilt = QCheckBox("Tilt invertieren")
            self._chk_inv_tilt.setChecked(bool(self._fixture.invert_tilt))
            self._chk_swap = QCheckBox("Pan/Tilt tauschen")
            self._chk_swap.setChecked(bool(self._fixture.swap_pan_tilt))
            form.addRow("Ausrichtung:", self._chk_inv_pan)
            form.addRow("", self._chk_inv_tilt)
            form.addRow("", self._chk_swap)
            # Physischer Pan/Tilt-Bereich (Grad) + DMX-Mitte — fuers Auto-Aim
            # ("Auf Punkt zielen") UND den 3D-Beam. Typisch 540/270, Mitte 128.
            self._spin_pan_range = QSpinBox(); self._spin_pan_range.setRange(1, 1080)
            self._spin_pan_range.setSuffix(" °")
            self._spin_pan_range.setValue(int(getattr(self._fixture, "pan_range_deg", 540) or 540))
            self._spin_pan_range.setToolTip("Physischer Pan-Schwenkbereich des Geräts (z.B. 540°).")
            self._spin_tilt_range = QSpinBox(); self._spin_tilt_range.setRange(1, 540)
            self._spin_tilt_range.setSuffix(" °")
            self._spin_tilt_range.setValue(int(getattr(self._fixture, "tilt_range_deg", 270) or 270))
            self._spin_tilt_range.setToolTip("Physischer Tilt-Bereich des Geräts (z.B. 270°).")
            # UI-77: DMX-Mitte mit Kommastelle (am Rig gemessen z. B. 167,5) —
            # die Rechnung (aim/einmessen/3D) war schon immer Kommazahl.
            self._spin_pan_zero = _dmx_mitte_spin()
            # VIZ-55 (Review B7): nur ein FEHLENDER Wert ist 128 — eine echte 0 blieb
            # sonst beim Oeffnen+OK still als 128 zurueckgeschrieben.
            _pz = getattr(self._fixture, "pan_zero_dmx", 128)
            _tz = getattr(self._fixture, "tilt_zero_dmx", 128)
            self._spin_pan_zero.setValue(float(128 if _pz is None else _pz))
            self._spin_pan_zero.setToolTip("DMX-Wert, bei dem der Pan in der Mitte steht (meist 128).")
            self._spin_tilt_zero = _dmx_mitte_spin()
            self._spin_tilt_zero.setValue(float(128 if _tz is None else _tz))
            self._spin_tilt_zero.setToolTip("DMX-Wert, bei dem der Tilt in der Mitte steht (meist 128).")
            form.addRow("Pan-Bereich:", self._spin_pan_range)
            form.addRow("Tilt-Bereich:", self._spin_tilt_range)
            form.addRow("Pan-Mitte (DMX):", self._spin_pan_zero)
            form.addRow("Tilt-Mitte (DMX):", self._spin_tilt_zero)

        # Spider-Doppelbar (NUR fuer echte Spider, nicht par_bar/mover_bar): ist
        # die 2. Farbreihe gespiegelt (W,B,G,R) oder parallel (R,G,B,W)? Rein
        # visuell (3D). Gating ueber die zentrale viz_model_for (FM-7) — die
        # neuen Bar-Archetypen sind zwar is_spider_fixture (>=2 Banks), haben
        # aber keine gespiegelte 2. Bar, also keine Spiegel-Option.
        self._combo_spider = None
        if viz_model_for(self._fixture) == "spider":
            self._combo_spider = QComboBox()
            self._combo_spider.addItem("Gespiegelt (W, B, G, R)", True)
            self._combo_spider.addItem("Parallel (R, G, B, W)", False)
            self._combo_spider.setCurrentIndex(
                0 if bool(getattr(self._fixture, "spider_mirrored", True)) else 1)
            self._combo_spider.setToolTip(
                "Anordnung der 2. LED-Bar im 3D-Visualizer (gleicher Controller,\n"
                "leicht andere Bauweise).\n"
                "Gespiegelt: 2. Bar = W, B, G, R (Standard).\n"
                "Parallel:   2. Bar = R, G, B, W (wie die erste)."
            )
            form.addRow("Spider-Anordnung:", self._combo_spider)

        # Spider/Dual-Tilt-Marker: fuer Butterfly-/Derby-Spider, deren zwei
        # Motoren in Wahrheit zwei Tilt-Bars sind (kein echtes Pan) — beim QXF-
        # Import oft faelschlich als pan/tilt gemappt. Auto-Erkennung unmoeglich
        # (echte Pan+Tilt-Mover sehen strukturell gleich aus), daher hier bewusst
        # setzbar, wenn das Geraet Pan UND Tilt hat. Aktiviert die Spider-Bedienung
        # (Position-Tab: Motoren statt XY-Pad, EFX-Tab: Bewegungsmuster statt Kreise).
        self._chk_spider_dual = None
        try:
            _attrs = {(ch.attribute or "") for ch in get_channels_for_patched(self._fixture)}
        except Exception:
            _attrs = set()
        _already = bool(getattr(self._fixture, "spider_dual_tilt", False))
        if ("pan" in _attrs and "tilt" in _attrs) or _already:
            self._chk_spider_dual = QCheckBox("Spider: zwei Tilt-Bars (kein Pan)")
            self._chk_spider_dual.setChecked(_already)
            self._chk_spider_dual.setToolTip(
                "Für Butterfly-/Derby-Spider, deren zwei Motoren in Wahrheit zwei\n"
                "Tilt-Bars sind (kein echtes Pan). Aktiviert die Spider-Bedienung:\n"
                "Position-Tab zeigt die Motoren-Regler statt XY-Pad, EFX-Tab zeigt\n"
                "Spider-Bewegungsmuster statt Kreis/Acht/Lissajous. Der als Pan\n"
                "importierte Motor wird dabei als zweiter Tilt-Bar angesteuert.")
            form.addRow("Spider-Steuerung:", self._chk_spider_dual)

        # FM-HEADLAYOUT: WIE soll dieses MEHRKOPF-Geraet programmiert werden?
        # Bewusst an derselben Stelle wie Invert/Swap (Davids Wunsch 2026-07-22) —
        # nur bei echten Mehrkopf-Geraeten (>=2 pro-Kopf faerbbare Baenke), denn nur
        # dort legt create_head_matrix_group ueberhaupt eine Kopf-Matrix an.
        self._combo_head_mode = None
        self._lbl_head_group = None
        try:
            _heads = color_head_count(self._fixture)
        except Exception:
            _heads = 1
        if _heads >= 2:
            self._combo_head_mode = QComboBox()
            for _key, _label in (
                ("auto",   "Automatisch (beim Patchen anlegen)"),
                ("heads",  f"Köpfe einzeln — Kopf-Matrix ({_heads} Köpfe)"),
                ("single", "Als EINE Lampe (keine Kopf-Matrix)"),
            ):
                self._combo_head_mode.addItem(_label, _key)
            _cur = str(getattr(self._fixture, "head_mode", "auto") or "auto")
            _i = self._combo_head_mode.findData(_cur)
            self._combo_head_mode.setCurrentIndex(_i if _i >= 0 else 0)
            self._combo_head_mode.setToolTip(
                "Wie dieses Mehrkopf-Gerät (Spider/Mover-Bar/Hydrabeam) programmiert\n"
                "werden soll:\n"
                "• Automatisch – wie bisher: beim Patchen wird die Pro-Kopf-Matrix-\n"
                "  Gruppe („… · Köpfe\") angelegt.\n"
                "• Köpfe einzeln – die Kopf-Matrix soll existieren; beim Speichern\n"
                "  wird sie angelegt bzw. wiederhergestellt (idempotent).\n"
                "• Als EINE Lampe – keine automatische Kopf-Matrix; das Gerät wird\n"
                "  als ein einzelnes Fixture programmiert.\n\n"
                "Der Modus LÖSCHT NIE eine bestehende Gruppe — zusammengelegte oder\n"
                "bearbeitete Matrizen bleiben unangetastet.")
            form.addRow("Mehrkopf-Programmierung:", self._combo_head_mode)

        # FM-13: In WELCHER raeumlichen Reihenfolge legt dieses Panel seine Pixel
        # auf DMX? Das Profil sagt es nicht — die ADJ Dotz Matrix nummeriert im
        # Werkszustand in Schlangenlinien und ist am Geraet umstellbar
        # ("Pixel Flip"). Nur fuer Matrix-Panels: bei allem anderen gibt es keine
        # Pixel-Reihenfolge, ein Feld dort waere eine Behauptung.
        self._combo_pixel_order = None
        # FM-21 (a): kennt das Profil die Rasterform (passend zur Kopfzahl),
        # legt LightOS die Auto-Gruppe gleich als Rechteck mit Nummerierung und
        # Montage an — dann sagen Hinweis und Tooltip das statt „bleibt 1xN“.
        try:
            from src.core.app_state import kopf_rasterform
            _form = kopf_rasterform(self._fixture, _heads)
        except Exception:
            _form = None
        _form_bekannt = _form is not None
        _hat_auto = str(getattr(self._fixture, "head_mode", "auto")
                        or "auto") != "single"
        if (getattr(self._fixture, "fixture_type", "") or "") == "matrix":
            self._combo_pixel_order = QComboBox()
            for _key in PIXEL_ORDERS:
                self._combo_pixel_order.addItem(PIXEL_ORDER_LABELS[_key], _key)
            _cur_po = normalize_pixel_order(
                getattr(self._fixture, "pixel_order", "rowwise"))
            _ipo = self._combo_pixel_order.findData(_cur_po)
            self._combo_pixel_order.setCurrentIndex(_ipo if _ipo >= 0 else 0)
            _tip = (
                "Wie das Panel seine Pixel raeumlich anordnet — die DMX-Kanaele\n"
                "sagen nur die REIHENFOLGE, nicht die Position:\n"
                "• Zeilenweise – Pixel 1 oben links, dann nach rechts (Default).\n"
                "• Schlangenlinien – jede zweite Zeile laeuft rueckwaerts. Das ist\n"
                "  der Werkszustand der ADJ Dotz Matrix („Pixel Flip: Standard“).\n"
                "• Gespiegelt – jede Zeile rechts→links (Panel gedreht verbaut).\n\n"
                "Aendert NUR die Zuordnung, nie die DMX-Adressen.")
            if _heads >= 2:
                # FM-21 (Nachbesserung): „als Block…" bietet das Rechtsklick-Menue
                # nur an einer Zelle an, in der das Geraet als GANZES steht — und
                # erst ab zwei faerbbaren Koepfen. Deshalb steht der Zwischen-
                # schritt hier drin und der ganze Absatz nur bei >= 2 Koepfen: bei
                # einem Kopf gaebe es weder das Menue noch das Raster, der Satz
                # waere eine Behauptung ueber etwas, das dieses Geraet nicht hat.
                if _form_bekannt:
                    # FM-21 (a): mit hinterlegter Rasterform baut LightOS die
                    # Auto-Gruppe selbst mit dieser Wahl — und fragt beim
                    # Speichern, ob eine vorhandene neu aufgebaut werden soll.
                    _tip += (
                        "\n\nAm GERAET wirkt die Wahl ueber das Raster der Gruppe,\n"
                        "die der Matrix-Effekt benutzt. Die automatische Gruppe\n"
                        "„… · Köpfe“ wird damit gebaut; nach einer Aenderung fragt\n"
                        "LightOS beim Speichern, ob sie neu aufgebaut werden soll.\n"
                        "Fuer eigene Gruppen: das Geraet als GANZES in eine\n"
                        "Rasterzelle, dann Rechtsklick → „aufteilen …“ → „als Block…“.")
                else:
                    _tip += (
                        "\n\nAm GERAET wirkt die Wahl erst ueber ein Raster, das mit\n"
                        "ihr gebaut wurde: das Geraet als GANZES in eine Rasterzelle,\n"
                        "dann Rechtsklick → „aufteilen …“ → „als Block…“. Sonst laeuft\n"
                        "ein horizontales Lauflicht dort weiter im Zickzack, obwohl die\n"
                        "3D-Vorschau bereits umspringt.")
            self._combo_pixel_order.setToolTip(_tip)
            form.addRow("Pixel-Reihenfolge:", self._combo_pixel_order)

            # ORIENT: wie das Panel HAENGT. Bewusst ein ZWEITES Feld neben der
            # Pixel-Reihenfolge und nicht mit ihr verschmolzen: die Reihenfolge
            # ist eine Aussage ueber das GERAET (Werkszustand/Flip-Schalter),
            # die Orientierung eine ueber die MONTAGE. Ein Panel kann in
            # Schlangenlinien zaehlen UND hochkant haengen — beides in ein Feld
            # zu pressen hiesse, eine der beiden Aussagen zu verlieren.
            self._combo_rotation = QComboBox()
            for _g in ELEMENT_ROTATIONS:
                self._combo_rotation.addItem(f"{_g}°", _g)
            _cur_rot = normalize_element_rotation(
                getattr(self._fixture, "element_rotation", 0))
            _ir = self._combo_rotation.findData(_cur_rot)
            self._combo_rotation.setCurrentIndex(_ir if _ir >= 0 else 0)
            # ★ VIZ-52-TOOLTIP: Hier stand „im 3D sieht es richtig aus, am Rig
            # nicht". Das war richtig, solange die Montage-Drehung den Renderer
            # gar nicht erreichte — seit VIZ-52 kippt das Pixelraster in der
            # Vorschau mit. Eine veraltete Erklaerung ist schlimmer als keine:
            # sie schickt die Fehlersuche in die falsche Richtung („die
            # Vorschau luegt sowieso"), obwohl die Vorschau seither genau die
            # Stelle ist, an der man eine falsche Angabe sieht.
            # Nachgemessen wird die Aussage am gebauten 3D-Modell, nicht am
            # Wortlaut: tests/test_viz52_tooltip_montage_drehung.py.
            self._combo_rotation.setToolTip(
                "Wie das Panel MONTIERT ist — unabhaengig davon, wie es NUMMERIERT\n"
                "(das sagt die Zeile darueber).\n\n"
                "Dasselbe Panel haengt mal waagerecht, mal hochkant. Ohne diese\n"
                "Angabe laeuft ein waagerechtes Lauflicht am hochkant montierten\n"
                "Geraet senkrecht.\n\n"
                "Die 3D-Vorschau zeigt die Montage mit: auf 90 Grad gestellt,\n"
                "kippt dort das Pixelraster mit und das Lauflicht laeuft quer.\n"
                "Eine falsche Angabe sieht man damit schon in der Vorschau.\n\n"
                "180 Grad ist der Fall „kopfueber montiert\" und war mit der\n"
                "Pixel-Reihenfolge allein gar nicht ausdrueckbar: die spiegelt\n"
                "nur Spalten, nie Zeilen.\n\n"
                "Aendert NUR die Zuordnung, nie die DMX-Adressen.")
            form.addRow("Montage-Drehung:", self._combo_rotation)

            self._chk_flip = QCheckBox("Waagerecht gespiegelt montiert")
            self._chk_flip.setChecked(
                bool(getattr(self._fixture, "element_flip", False)))
            self._chk_flip.setToolTip(
                "Panel um die Hochachse gedreht verbaut (Vorderseite zeigt\n"
                "in die andere Richtung). Wirkt NACH der Drehung.")
            form.addRow("", self._chk_flip)

            # FM-21: WO die drei Felder darueber wirken — sichtbar, nicht im
            # Tooltip. Der Tooltip erreicht nur, wer ihn sucht; die Falle trifft
            # aber genau den, der nicht sucht: die 3D-Vorschau springt beim
            # Umstellen sofort um, also haelt man die Sache fuer erledigt — am
            # Rig laeuft das Lauflicht unveraendert im Zickzack, weil das Raster,
            # das die Matrix-Effekte benutzen, aus der Gruppe kommt und beim
            # Patchen als EINE Reihe entsteht. Eine Einstellung, die sichtbar
            # reagiert, ohne zu wirken, ist irrefuehrender als eine, die nichts
            # tut — deshalb steht der Weg dorthin hier im Klartext.
            #
            # ★ Nachbesserung: Der Hinweis nannte einen Weg, den es an der
            # genannten Stelle NICHT gibt. Das Rechtsklick-Menue bietet
            # „als Block…" nur an einer Zelle an, in der das Geraet als GANZES
            # steht (`_build_cell_menu`: `head is None and n >= 2`). In der beim
            # Patchen angelegten Gruppe „… · Köpfe" steht dort aber je EIN Kopf —
            # gemessen bietet das Menue dort nur „Zelle entfernen",
            # „… zu einer Zelle zusammenfassen", „Alle Zellen … entfernen". Wer
            # dem alten Hinweis folgte, suchte einen Menuepunkt, der da nicht ist.
            # Der Zwischenschritt steht so auch in der Anleitung
            # (docs/anleitung_gruppen_matrizen, Abschnitt 3 Schritt 1 und
            # Abschnitt 5): Geraet als GANZES in eine Zelle ziehen bzw. die
            # Kopf-Zellen vorher zusammenfassen.
            #
            # ★ Und er erschien ueberall, wo `fixture_type == "matrix"` steht —
            # auch bei Ein-Kopf-Modi (nachgemessen: DOTZMATRIX „3-Kanal RGB",
            # STAIRPP144 „8-Kanal Panel gesamt": color_head_count == 1, keine
            # Kopf-Gruppe, kein „als Block…" im Menue). Dort behauptete er zwei
            # Dinge, die es nicht gibt. Darum `_heads >= 2`: das ist genau die
            # Schwelle, ab der `_build_cell_menu` das Aufteilen anbietet.
            if _heads >= 2:
                # FM-21 (a): drei ehrliche Fassungen. Mit hinterlegter
                # Rasterform folgt die Auto-Gruppe der Wahl selbst; ohne Form
                # bleibt sie EINE Reihe; bei „Als EINE Lampe“ gibt es keine
                # Auto-Gruppe — dann wird sie auch nicht erwaehnt.
                _weg = ("Tab „Fixture-Gruppen“, das Gerät als GANZES auf eine "
                        "Rasterzelle ziehen{zwischen}, dann Rechtsklick auf "
                        "diese Zelle → „aufteilen …“ → „als Block…“.")
                _zwischen = (" (in der beim Patchen angelegten Gruppe „… · Köpfe“ "
                             "steht in jeder Zelle nur EIN Kopf — dort erst "
                             "Rechtsklick → „… zu einer Zelle zusammenfassen“)")
                if not _hat_auto:
                    _text = ("Wirkt in der 3D-Vorschau — und am Gerät erst über "
                             "ein Raster, das damit gebaut wurde: "
                             + _weg.format(zwischen=""))
                elif _form_bekannt:
                    _text = (
                        "Wirkt in der 3D-Vorschau und in der beim Patchen "
                        f"angelegten Gruppe „… · Köpfe“: LightOS legt sie als "
                        f"{_form[0]} × {_form[1]}-Raster nach Pixel-Reihenfolge "
                        "und Montage an und fragt nach einer Änderung beim "
                        "Speichern, ob sie neu aufgebaut werden soll. Für ein "
                        "eigenes Raster: " + _weg.format(zwischen=_zwischen))
                else:
                    _text = ("Wirkt in der 3D-Vorschau — und am Gerät erst über "
                             "ein Raster, das damit gebaut wurde: "
                             + _weg.format(zwischen=_zwischen)
                             + " Die Gruppe „… · Köpfe“ selbst bleibt EINE Reihe "
                             "(für dieses Gerät ist keine Rasterform hinterlegt) "
                             "und ändert sich dadurch nicht.")
                _hinweis = QLabel(_text)
                _hinweis.setWordWrap(True)
                _hinweis.setStyleSheet("color:#8b949e;")
                form.addRow("", _hinweis)

        # Status + Wiederherstellen: schliesst die „Kopf-Gruppe versehentlich
        # geloescht"-Falle, OHNE das Geraet neu patchen zu muessen.
        #
        # ★ FM-HEADLAYOUT-B: Dieser Block stand eine Ebene ZU TIEF — im
        # `fixture_type == "matrix"`-Zweig darueber. Damit sah ihn nur ein
        # Pixel-Panel; ein Spider/Mover-Bar/Hydrabeam (fixture_type
        # „moving_head", aber >= 2 faerbbare Koepfe) bekam die Mehrkopf-Combo
        # und trotzdem kein Status-/Wiederherstellen-Feld. Ausgerechnet die
        # Geraete, fuer die FM-HEADLAYOUT die Falle „Kopf-Gruppe versehentlich
        # geloescht" schliessen wollte, sahen den Ausweg nicht.
        #
        # Die richtige Grenze ist `_heads >= 2` — und zwar dieselbe, an der die
        # Gruppe ueberhaupt entsteht: `create_head_matrix_group` liefert bei
        # `color_head_count < 2` `None`. Darunter waere „Wiederherstellen" ein
        # stiller No-Op und „fehlt" eine Behauptung ueber eine Gruppe, die es
        # fuer dieses Geraet gar nicht geben kann.
        if _heads >= 2:
            _row = QHBoxLayout()
            _row.setContentsMargins(0, 0, 0, 0)
            self._lbl_head_group = QLabel("")
            _btn_restore = QPushButton("Wiederherstellen")
            _btn_restore.setToolTip(
                "Legt die Pro-Kopf-Matrix-Gruppe für dieses Gerät (wieder) an.\n"
                "Wirkt SOFORT (unabhängig von „Speichern\"/„Abbrechen\" unten).\n"
                "Idempotent: existiert bereits eine Gruppe, die diese Köpfe\n"
                "adressiert, entsteht kein Duplikat. Weicht die automatische\n"
                "Gruppe vom Raster ab, das LightOS heute anlegen würde (gespeicherte\n"
                "Pixel-Reihenfolge/Montage/Rasterform), fragt LightOS, ob sie neu\n"
                "aufgebaut werden soll — „Nein\" lässt sie unverändert.")
            _btn_restore.clicked.connect(self._restore_head_group)
            _row.addWidget(self._lbl_head_group, 1)
            _row.addWidget(_btn_restore)
            _wrap = QWidget()
            _wrap.setLayout(_row)
            form.addRow("Kopf-Matrix-Gruppe:", _wrap)
            self._update_head_group_status()

        layout.addLayout(form)

        self._lbl_warn = QLabel("")
        self._lbl_warn.setStyleSheet("color: #ff6666;")
        layout.addWidget(self._lbl_warn)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _selected_mode_and_channels(self) -> tuple[str, int]:
        data = self._combo_mode.currentData()
        if isinstance(data, tuple) and len(data) == 2:
            return str(data[0]), int(data[1])
        return self._fixture.mode_name, int(self._fixture.channel_count)

    def _on_mode_changed(self, _idx):
        self._validate()

    def _network_protocol_selected(self) -> bool:
        combo = getattr(self, "_combo_protocol", None)
        return combo is not None and (combo.currentData() or "dmx") != "dmx"

    def _on_protocol_changed(self, *_):
        network = self._network_protocol_selected()
        self._spin_universe.setEnabled(not network)
        self._spin_address.setEnabled(not network)
        if self._edit_net_host is not None:
            self._edit_net_host.setEnabled(network)
        self._validate()

    def _validate(self):
        _mode_name, ch_count = self._selected_mode_and_channels()
        ch_count = max(1, ch_count)
        self._lbl_channels.setText(str(ch_count))

        max_start = max(1, 512 - ch_count + 1)
        self._spin_address.setze_obergrenze(max_start)
        hinweis = ""
        if self._spin_address.zu_gross():
            # FM-83: beim Tippen nicht klemmen (sonst verschwindet die
            # Ziffer), sondern sagen, wo die Grenze liegt; ausserhalb des
            # Feldes (Moduswechsel, Feld verlassen) sichtbar klemmen.
            if not self._spin_address.hasFocus():
                self._spin_address.blockSignals(True)
                self._spin_address.klemmen()
                self._spin_address.blockSignals(False)
            else:
                self._lbl_warn.setText(
                    f"DMX-Adresse höchstens {max_start} ({ch_count} Kanäle, das "
                    f"Universum endet bei 512) — wird beim Verlassen des Feldes "
                    f"begrenzt.")
                return
        if self._spin_address.geklemmt_abholen():
            hinweis = (f"DMX-Adresse auf höchstens {max_start} begrenzt "
                       f"({ch_count} Kanäle, das Universum endet bei 512). ")

        # Netzwerk-Laser belegen keinen DMX-Adressraum -> kein Konflikt.
        if self._network_protocol_selected():
            self._lbl_warn.setText("")
            return

        conflicts = self._state.check_address_conflict(
            self._spin_universe.value(),
            self._spin_address.value(),
            ch_count,
            exclude_fid=self._fixture.fid,
        )
        mischung = self._mischung_grund(self._spin_universe.value())
        if mischung:
            # VJ-1e: Bildschirm und Lampen nie im selben Universum.
            self._lbl_warn.setText(hinweis + mischung)
        elif conflicts:
            self._lbl_warn.setText(
                hinweis + "Adresskonflikt mit FID: "
                + ", ".join(str(fid) for fid in sorted(conflicts))
            )
        else:
            self._lbl_warn.setText(hinweis.strip())

    def _mischung_grund(self, universe: int) -> str:
        """VJ-1e: leer = erlaubt, sonst warum dieses Universum nicht geht."""
        from src.core.vj.bildschirm_profil import ist_bildschirm, mischung_grund
        return mischung_grund(self._state.get_patched_fixtures(), universe,
                              ist_bildschirm(self._fixture),
                              exclude_fid=self._fixture.fid)

    def _on_accept(self):
        mode_name, ch_count = self._selected_mode_and_channels()
        label = (self._edit_label.text() or "").strip() or self._fixture.label
        universe = self._spin_universe.value()
        self._spin_address.klemmen()            # FM-83: nie ueber 512 hinaus
        address = self._spin_address.value()

        network = self._network_protocol_selected()
        mischung = "" if network else self._mischung_grund(universe)
        if mischung:
            # VJ-1e: harte Sperre (kein „trotzdem“) — eine Lampe im
            # Bildschirm-Universum bliebe stumm dunkel.
            QMessageBox.warning(self, "Universum nicht möglich", mischung)
            return
        conflicts = [] if network else self._state.check_address_conflict(
            universe, address, ch_count, exclude_fid=self._fixture.fid
        )
        if conflicts:
            reply = QMessageBox.question(
                self,
                "Adresskonflikt",
                "Es gibt Adresskonflikte mit FID "
                + ", ".join(str(fid) for fid in sorted(conflicts))
                + ".\nTrotzdem speichern?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self.result_updates = {
            "label": label,
            "mode_name": mode_name,
            "universe": universe,
            "address": address,
            "channel_count": ch_count,
        }
        if self._combo_protocol is not None:
            self.result_updates["protocol"] = str(
                self._combo_protocol.currentData() or "dmx")
            self.result_updates["net_host"] = (
                self._edit_net_host.text() or "").strip()
        if self._chk_inv_lx is not None:
            self.result_updates.update({
                "invert_laser_x": self._chk_inv_lx.isChecked(),
                "invert_laser_y": self._chk_inv_ly.isChecked(),
                "swap_laser_xy": self._chk_swap_lxy.isChecked(),
            })
        if self._chk_inv_pan is not None:
            self.result_updates.update({
                "invert_pan": self._chk_inv_pan.isChecked(),
                "invert_tilt": self._chk_inv_tilt.isChecked(),
                "swap_pan_tilt": self._chk_swap.isChecked(),
                "pan_range_deg": self._spin_pan_range.value(),
                "tilt_range_deg": self._spin_tilt_range.value(),
                "pan_zero_dmx": self._spin_pan_zero.value(),
                "tilt_zero_dmx": self._spin_tilt_zero.value(),
            })
        if self._combo_spider is not None:
            self.result_updates["spider_mirrored"] = bool(self._combo_spider.currentData())
        if self._chk_spider_dual is not None:
            self.result_updates["spider_dual_tilt"] = self._chk_spider_dual.isChecked()
        if self._combo_head_mode is not None:
            _hm = str(self._combo_head_mode.currentData() or "auto")
            self.result_updates["head_mode"] = _hm
            # ★ PIXELORDER-CRASH (2026-08-05): diese Zeile und ihr Kommentar
            # standen bis hierhin im `pixel_order`-Zweig darunter — eine
            # Einrueckungs-Verschiebung aus PR #514. Zwei Folgen, beide still:
            #
            #  (a) Ein Mehrkopf-Geraet, das KEIN Matrix-Panel ist (Spider,
            #      Hydrabeam), hat keine Pixel-Reihenfolge-Combo. `wants_head_group`
            #      blieb damit False, und „Koepfe einzeln" legte die Kopf-Matrix
            #      GAR NICHT MEHR an — die Kernfunktion von FM-HEADLAYOUT.
            #  (b) Ein Matrix-Panel mit nur EINEM `color_r` hat umgekehrt keine
            #      Kopf-Modus-Combo: `_hm` war dann nie gesetzt, und das Speichern
            #      starb mit UnboundLocalError. Das Geraet liess sich nicht
            #      editieren. Betroffen sind vier reale Modi der eingebauten
            #      Library (Dotz Matrix 3ch/6ch/7ch, Pixel Panel 144 „8-Kanal").
            #
            # „Koepfe einzeln" heisst: die Kopf-Matrix SOLL existieren. NUR den
            # Wunsch markieren — der Aufrufer legt sie NACH dem Persistieren aus
            # dem frischen Patch-Objekt an (sonst stale Label/Kanalzahl, und ein
            # spaeter abgebrochener Speichervorgang haette schon geschrieben).
            # Nicht-destruktiv: „Als EINE Lampe" loescht NICHTS.
            self.wants_head_group = (_hm == "heads")
        if getattr(self, "_combo_pixel_order", None) is not None:
            self.result_updates["pixel_order"] = normalize_pixel_order(
                self._combo_pixel_order.currentData())
        if getattr(self, "_combo_rotation", None) is not None:
            self.result_updates["element_rotation"] = normalize_element_rotation(
                self._combo_rotation.currentData())
        if getattr(self, "_chk_flip", None) is not None:
            self.result_updates["element_flip"] = self._chk_flip.isChecked()
        self.accept()

    def _update_head_group_status(self):
        """Status-Label mit DREI ehrlichen Zustaenden — die dedizierte Auto-Gruppe
        („Multi-Head", nur Koepfe dieses fid) wird eng geprueft, damit nicht
        „vorhanden" gemeldet wird, obwohl nur eine vom Nutzer ZUSAMMENGELEGTE
        Fremd-Matrix die Koepfe abdeckt (dann waere „Wiederherstellen" ein stiller
        No-Op, weil die Idempotenz breit prueft)."""
        lbl = getattr(self, "_lbl_head_group", None)
        if lbl is None:
            return
        fid = getattr(self._fixture, "fid", None)
        try:
            state = get_state()
            dedicated = state.find_head_matrix_group(fid, dedicated=True)
            covered = state.find_head_matrix_group(fid)
        except Exception:
            dedicated = covered = None
        if dedicated is not None:
            lbl.setText("vorhanden")
            lbl.setStyleSheet("color:#3fb950;")
            lbl.setToolTip("Die automatisch erzeugte Kopf-Matrix-Gruppe existiert.")
        elif covered is not None:
            lbl.setText("über andere Gruppe abgedeckt")
            lbl.setStyleSheet("color:#79c0ff;")
            lbl.setToolTip(
                "Die Köpfe dieses Geräts sind bereits in einer anderen (z. B.\n"
                "zusammengelegten) Matrix-Gruppe enthalten. „Wiederherstellen\"\n"
                "legt deshalb keine zweite Gruppe an.")
        else:
            lbl.setText("fehlt")
            lbl.setStyleSheet("color:#ffa657;")
            lbl.setToolTip(
                "Es gibt keine Gruppe, die die Köpfe dieses Geräts einzeln\n"
                "adressiert — „Wiederherstellen\" legt sie neu an.")

    def _restore_head_group(self):
        """Legt die Pro-Kopf-Matrix-Gruppe fuer dieses Geraet (wieder) an —
        idempotent und NIE destruktiv (eine bestehende Gruppe bleibt unveraendert).
        Arbeitet auf dem LIVE-Patch-Objekt (der Dialog haelt ggf. eine Kopie, deren
        Spalten fuer color_head_count nicht gebunden waeren)."""
        state = get_state()
        fid = getattr(self._fixture, "fid", None)
        bound = next((f for f in state.get_patched_fixtures()
                      if getattr(f, "fid", None) == fid), None)
        try:
            state.create_head_matrix_group(bound if bound is not None else self._fixture)
        except Exception as e:
            print(f"[patch] Kopf-Matrix-Gruppe wiederherstellen: {e}")
        # FM-21: steht die Auto-Gruppe schon da, aber in einem anderen Raster
        # als die Automatik heute baute (alte 1xN-Gruppe, Rasterform erst im
        # Profil nachgetragen), hier dieselbe Rueckfrage wie nach dem Speichern.
        if fid is not None:
            auto_kopfgruppe_nachfragen(self, state, fid)
        self._update_head_group_status()


def auto_kopfgruppe_frage(name: str, unveraendert: bool) -> str:
    """FM-21: Text der Rueckfrage. Wurde die Gruppe nicht umgebaut, reicht die
    kurze Fassung; sonst wird gesagt, was verloren geht."""
    text = f"Die automatische Gruppe „{name}“ neu aufbauen?"
    if unveraendert:
        return (text + "\n\nSie wird nach der neuen Pixel-Reihenfolge, "
                "Montage bzw. Rasterform angeordnet.")
    return text + " Eigene Änderungen an dieser Gruppe gehen dabei verloren."


def auto_kopfgruppe_nachfragen(parent, state, fid, alt_soll=None) -> bool:
    """FM-21 (Entscheidung 17.11.2026): weicht die Auto-Gruppe „… · Köpfe“
    nach einer Aenderung von Nummerierung, Montage oder Rasterform vom neu
    berechneten Raster ab, FRAGEN — „Nein“ ist vorgewaehlt und laesst alles,
    wie es ist. Bei „Ja“ baut der Kern das Raster neu (eigener
    Rueckgaengig-Schritt; der Aufrufer fasst ihn mit der Feldaenderung
    zusammen). Rueckgabe: ob neu aufgebaut wurde."""
    try:
        befund = state.auto_kopfgruppe_abweichung(fid, alt_soll)
    except Exception as e:
        print(f"[patch] Auto-Gruppe pruefen: {e}")
        return False
    if not befund:
        return False
    antwort = QMessageBox.question(
        parent, "Automatische Gruppe neu aufbauen?",
        auto_kopfgruppe_frage(befund.get("name", ""), befund.get("unveraendert", False)),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No)
    if antwort != QMessageBox.StandardButton.Yes:
        return False
    try:
        return bool(state.auto_kopfgruppe_neu_aufbauen(fid))
    except Exception as e:
        print(f"[patch] Auto-Gruppe neu aufbauen: {e}")
        return False


class PatchView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._state: AppState = get_state()
        self._state.subscribe(self._on_state_change)
        self._setup_ui()
        self._refresh_table()
        # Zentraler StateSync
        try:
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            sync.subscribe(SyncEvent.REFRESH_ALL, lambda *_: self._refresh_table())
            sync.subscribe(SyncEvent.PATCH_CHANGED, lambda *_: self._refresh_table())
        except Exception as e:
            print(f"[patch_view] sync subscribe error: {e}")

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        # Toolbar
        toolbar = QHBoxLayout()
        btn_add = QPushButton("+ Gerät hinzufügen")
        btn_add.clicked.connect(self._add_fixture)
        btn_delete = QPushButton("Löschen")
        btn_delete.setObjectName("btn_danger")
        btn_delete.clicked.connect(self._delete_selected)
        # UI-123 (Touch-Audit A-09): „Gerät bearbeiten“ ging nur per
        # Doppelklick/Doppeltipp auf die Zeile — jetzt auch sichtbar als Knopf
        # (und als erster Eintrag im Kontextmenue/Lang-Druck-Menue).
        self._btn_bearbeiten = QPushButton("Bearbeiten…")
        self._btn_bearbeiten.setToolTip(
            "Markiertes Gerät bearbeiten (Name, Adresse, Modus …) — "
            "wie ein Doppelklick auf die Zeile.")
        self._btn_bearbeiten.clicked.connect(self._bearbeiten_markiert)
        btn_copy = QPushButton("Mit Offset kopieren…")
        btn_copy.setToolTip(
            "Ausgewählte(s) Gerät(e) mehrfach mit festem Adress-Abstand patchen "
            "(Anzahl + Offset).")
        btn_copy.clicked.connect(self._copy_with_offset)
        # ENG-36: was ein Geraet in der Show tut, auf andere uebertragen.
        self._btn_klonen = QPushButton("Klonen…")
        self._btn_klonen.setToolTip(
            "Was die ausgewählten Geräte in der Show tun (Gruppen, Effekte, "
            "Snaps, Cues …), auf andere Geräte übertragen — mit Vorschau.")
        self._btn_klonen.clicked.connect(lambda: self._klonen())
        btn_autopatch = QPushButton("Auto-Patch")
        btn_autopatch.clicked.connect(self._auto_patch)
        btn_generator = QPushButton("Gerät erstellen…")
        btn_generator.setToolTip(
            "Fixture Generator: eigenes Geräte-Profil grafisch anlegen "
            "(Modi, Kanäle, Bereiche, Live-Test) und in die Bibliothek speichern.")
        btn_generator.clicked.connect(self._open_generator)
        # FM-80: eigene LED-Matrix gefuehrt anlegen (und gleich patchen).
        btn_matrix = QPushButton("LED-Matrix…")
        btn_matrix.setToolTip(
            "LED-Matrix-Assistent: Pixel, Fläche, Bauform, Kanalformat und "
            "Verdrahtung angeben — legt das Profil an und patcht es auf Wunsch.")
        btn_matrix.clicked.connect(self._open_matrix_assistent)

        # UI-ADDRCONFLICT: aus dem Hinweis wird ein Weg. Vorher war die Meldung
        # eine Sackgasse — sie sagte DASS es klemmt, aber nicht welche Geraete
        # und wohin damit.
        self._lbl_conflict = QPushButton("")
        self._lbl_conflict.setFlat(True)
        self._lbl_conflict.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lbl_conflict.setStyleSheet(
            "QPushButton { color: #ff4444; font-weight: bold; border: none; "
            "text-align: right; } QPushButton:hover { text-decoration: underline; }")
        self._lbl_conflict.setToolTip("Adresskonflikte anzeigen und aufloesen")
        self._lbl_conflict.clicked.connect(self._open_conflict_dialog)
        self._lbl_conflict.setVisible(False)

        toolbar.addWidget(btn_add)
        toolbar.addWidget(btn_delete)
        toolbar.addWidget(self._btn_bearbeiten)
        toolbar.addWidget(btn_copy)
        toolbar.addWidget(self._btn_klonen)
        toolbar.addWidget(self._import_knopf())   # IMP-1
        toolbar.addWidget(btn_autopatch)
        toolbar.addWidget(btn_generator)
        toolbar.addWidget(btn_matrix)
        toolbar.addStretch()
        toolbar.addWidget(self._lbl_conflict)
        layout.addLayout(toolbar)

        # Tabelle
        self._table = QTableWidget(0, len(COLS))
        self._table.setHorizontalHeaderLabels(COLS)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.verticalHeader().hide()
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        for col in [0, 5, 6, 7, 8]:
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self._table.doubleClicked.connect(self._on_double_click)
        # UI-74: Rechtsklick -> „Profil bearbeiten" fuer das Geraet der Zeile.
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._kontextmenue)
        layout.addWidget(self._table)

        # Universe-Leiste mit Universe-Umschalter (zeigt nicht mehr nur Univ 1)
        bar_head = QHBoxLayout()
        bar_head.addWidget(QLabel("Belegte DMX-Kanäle — Universum:"))
        self._univ_select = QComboBox()
        self._univ_select.setMinimumWidth(120)
        self._univ_select.currentIndexChanged.connect(self._on_univ_select)
        bar_head.addWidget(self._univ_select)
        bar_head.addStretch()
        layout.addLayout(bar_head)
        self._univ_bar = UniverseBar(self)
        layout.addWidget(self._univ_bar)

    def _refresh_table(self):
        fixtures = self._state.get_patched_fixtures()
        self._table.setRowCount(len(fixtures))
        conflicts = self._find_conflicts(fixtures)

        for row, f in enumerate(fixtures):
            vals = [
                str(f.fid),
                f.label,
                f.manufacturer_name,
                f.fixture_name,
                f.mode_name,
                str(f.universe),
                str(f.address),
                str(f.channel_count),
                # UI-101(1): lesbarer Typname („PAR", „LED-Bar") statt des
                # internen Schluessels — dieselbe Tabelle wie im Geraete-Browser.
                typ_anzeige(f.fixture_type),
            ]
            bg = QColor(TYPE_COLORS.get(f.fixture_type, "#222233"))
            is_conflict = f.fid in conflicts

            for col, val in enumerate(vals):
                # FID-Spalte bei Konflikt mit ⚠ markieren — eindeutig auch dort,
                # wo die Typ-Farbe (z. B. Strobe-Rot) der Konflikt-Farbe aehnelt.
                if col == 0 and is_conflict:
                    val = f"⚠ {val}"
                item = QTableWidgetItem(val)
                item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                if is_conflict:
                    # Deutlich helleres Rot als jede Typ-Farbe (Strobe = #5c2020),
                    # damit eine Konflikt-Zeile nicht mit einem Strobe verwechselt wird.
                    item.setBackground(QColor("#b11d1d"))
                    item.setForeground(QColor("#fff0f0"))
                else:
                    item.setBackground(bg)
                # FID an jeder Zelle hinterlegen → Zeilen-Zuordnung unabhaengig
                # von der Sortier-/Anzeigereihenfolge (robust gegen kuenftige
                # Spalten-Sortierung).
                item.setData(Qt.ItemDataRole.UserRole, f.fid)
                # Geraetetyp-Icon links neben das Label (Spalte 1) setzen.
                if col == 1:
                    item.setIcon(_mini.fixture_icon_for(f))
                self._table.setItem(row, col, item)

        self._refresh_univ_bar(fixtures)
        conflict_count = len(conflicts)
        if conflict_count:
            self._lbl_conflict.setText(
                f"⚠ {conflict_count} Adresskonflikt(e) — auflösen…")
            self._lbl_conflict.setVisible(True)
        else:
            self._lbl_conflict.setText("")
            self._lbl_conflict.setVisible(False)

    def _open_conflict_dialog(self):
        """UI-ADDRCONFLICT: Konflikte auflisten + auf die naechste freie
        Adresse verschieben lassen. Nach dem Schliessen die Tabelle neu
        aufbauen — die Adressen koennen sich geaendert haben."""
        try:
            from src.ui.widgets.address_conflict_dialog import AddressConflictDialog
            dialog_hilfe.ausfuehren(AddressConflictDialog(self._state, self))
        except Exception as e:
            print(f"[patch_view] Konflikt-Dialog fehlgeschlagen: {e}")
        self._refresh_table()

    def _find_conflicts(self, fixtures: list[PatchedFixture]) -> set[int]:
        conflicts = set()
        for i, a in enumerate(fixtures):
            for b in fixtures[i + 1:]:
                if a.universe != b.universe:
                    continue
                a_end = a.address + a.channel_count - 1
                b_end = b.address + b.channel_count - 1
                if a.address <= b_end and a_end >= b.address:
                    conflicts.add(a.fid)
                    conflicts.add(b.fid)
        return conflicts

    def _add_fixture(self):
        dlg = FixtureBrowserDialog(self._state.next_fid(), self)
        with dialog_hilfe.offen(dlg):
            if not dlg.exec():
                return
            # FM-39: Meldung VOR dem Patchen bauen — nach add_fixture sind die
            # Objekte von der Sitzung geloest, ein Lesen von ``label`` wirft dann.
            gerollt = getattr(dlg, "gerollt", [])
            zeilen = []
            if gerollt and dlg.result_fixture:
                alle = [dlg.result_fixture] + list(getattr(dlg, "extra_fixtures", []))
                zeilen = [f"• {alle[i].label}: Universum {alle[i].universe}, Adresse 1"
                          for i in gerollt if i < len(alle)]
            if dlg.result_fixture:
                neu = [dlg.result_fixture] + list(getattr(dlg, "extra_fixtures", []))
                grund = self._mischung_neuer(neu)
                if grund:
                    QMessageBox.warning(self, "Universum nicht möglich", grund)
                    return
                self._state.add_fixture(dlg.result_fixture)
                for extra in getattr(dlg, "extra_fixtures", []):
                    self._state.add_fixture(extra)
            skipped = getattr(dlg, "skipped_count", 0)
            if skipped:
                QMessageBox.warning(
                    self, "Nicht alle Geräte gepatcht",
                    f"{skipped} Gerät(e) konnten nicht gepatcht werden — "
                    "ab Universum 32 war kein Platz mehr.")
            # FM-39: ein Ausweichen ins naechste Universe nicht still passieren lassen.
            if zeilen:
                QMessageBox.information(
                    self, "Ins nächste Universum verschoben",
                    "Diese Geräte hätten über Kanal 512 hinausgereicht und liegen "
                    "deshalb im nächsten Universum:\n\n" + "\n".join(zeilen[:12])
                    + (f"\n… und {len(zeilen) - 12} weitere" if len(zeilen) > 12 else ""))

    def _mischung_neuer(self, neu) -> str:
        """VJ-1e: Mischpruefung fuer neu zu patchende Geraete (auch
        untereinander). Leer = erlaubt."""
        from src.core.vj.bildschirm_profil import ist_bildschirm, mischung_grund
        bisher = list(self._state.get_patched_fixtures())
        for f in neu:
            if (getattr(f, "protocol", "dmx") or "dmx") != "dmx":
                continue
            grund = mischung_grund(bisher, f.universe, ist_bildschirm(f),
                                   exclude_fid=-10**9)
            if grund:
                return grund
            bisher.append(f)
        return ""

    # ── IMP-1: Patch aus einer Tabelle ──────────────────────────────────────
    def _import_knopf(self) -> QPushButton:
        """Knopf „Tabellen-Import“ mit zwei Eintraegen: Tabelle einlesen und
        Vorlage speichern. Die Vorlage haengt am selben Knopf, weil man sie
        braucht, BEVOR man eine Tabelle hat.

        STAB-33: ``MenueKnopf`` statt ``QPushButton.setMenu`` — der eingebaute
        Menue-Pfeil loest unter Windows „QFont::setPointSize: Point size <= 0“
        aus (s. widgets/menue_knopf.py). Der Pfeil steht als „▾“ im Text; das
        Menue klappt beim Klick und per Tastatur mit der EINGABETASTE auf dem
        Knopf auf und laesst sich danach mit den Pfeiltasten bedienen.

        IMP-3: NICHT die Leertaste — die gehoert im Hauptfenster dem
        globalen Kuerzel GO und kommt beim Knopf nie an. Sie wird dafuer
        nicht umbelegt; ``MenueKnopf.keyPressEvent`` nimmt die Eingabetaste
        selbst an, weil ein QPushButton ausserhalb eines Dialogs auf sie
        sonst nicht reagiert."""
        from PySide6.QtWidgets import QMenu
        from src.ui.widgets.menue_knopf import MenueKnopf
        self._btn_import = MenueKnopf("Tabellen-Import ▾")
        self._btn_import.setToolTip(
            "Geräteliste aus einer Tabelle (CSV) übernehmen — für den Umstieg "
            "von einem anderen Lichtprogramm. Mit Vorschau; vorhandene Geräte "
            "bleiben unverändert. Mit der Tastatur öffnet die Eingabetaste "
            "das Menü.")
        menu = QMenu(self._btn_import)
        menu.setToolTipsVisible(True)
        self._act_import = menu.addAction("Aus Tabelle importieren …")
        self._act_import.setToolTip(
            "CSV-Tabelle wählen (Name; Profil; Universum; Adresse). Es folgt "
            "eine Vorschau — angelegt wird erst mit „Anwenden“.")
        self._act_import.triggered.connect(lambda: self._aus_tabelle_importieren())
        self._act_vorlage = menu.addAction("Vorlage speichern …")
        self._act_vorlage.setToolTip(
            "Beispiel-Tabelle mit Kopfzeile und zwei Zeilen zum Ausfüllen "
            "im Tabellenprogramm.")
        self._act_vorlage.triggered.connect(lambda: self._import_vorlage_speichern())
        self._btn_import.setMenu(menu)
        return self._btn_import

    def _aus_tabelle_importieren(self, pfad: str | None = None):
        from src.ui.widgets.patch_import_dialog import importieren_starten
        return importieren_starten(self, self._state, pfad)

    def _import_vorlage_speichern(self):
        from src.ui.widgets.patch_import_dialog import vorlage_speichern
        return vorlage_speichern(self)

    def _open_generator(self):
        """Oeffnet den Fixture Generator. Nach erfolgreichem Speichern
        refresht REFRESH_ALL Patch/Bibliothek (vom Dialog emittiert)."""
        try:
            from src.ui.widgets.fixture_generator import FixtureGeneratorDialog
        except Exception as e:
            QMessageBox.warning(self, "Fixture Generator",
                                f"Generator konnte nicht geladen werden:\n{e}")
            return
        dlg = FixtureGeneratorDialog(self)
        with dialog_hilfe.offen(dlg):
            if dlg.exec() and dlg.saved_id is not None:
                self._refresh_table()
                # FM-71: Erfolg nicht-modal in der Statuszeile (statt Meldungsbox).
                meldung = getattr(dlg, "gespeichert_meldung", "")
                if meldung:
                    try:
                        self.window().statusBar().showMessage(meldung, 6000)
                    except Exception:
                        pass

    def _open_matrix_assistent(self):
        """FM-80: LED-Matrix-Assistent mit „gleich patchen“."""
        from src.ui.widgets.led_matrix_assistent import assistent_oeffnen
        assistent_oeffnen(self, state=self._state,
                          nach_speichern=lambda _pid: self._refresh_table())

    def _fid_at_row(self, row: int) -> int | None:
        """FID der angezeigten Zeile (aus den Item-Daten, nicht positionsbasiert)."""
        item = self._table.item(row, 0)
        if item is None:
            return None
        fid = item.data(Qt.ItemDataRole.UserRole)
        return int(fid) if fid is not None else None

    def _delete_selected(self):
        rows = {idx.row() for idx in self._table.selectedIndexes()}
        if not rows:
            return
        by_fid = {f.fid: f for f in self._state.get_patched_fixtures()}
        to_delete = [by_fid[fid] for r in sorted(rows)
                     if (fid := self._fid_at_row(r)) in by_fid]
        if not to_delete:
            return
        names = ", ".join(f.label for f in to_delete)
        reply = QMessageBox.question(
            self, "Löschen bestätigen",
            f"Folgende Geräte löschen?\n{names}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            # ENG-45: viele Geraete -> EIN Neuaufbau und EIN patch_changed am
            # Ende statt je Geraet (die Patch-Tabelle baute sich N-mal neu
            # auf). Jedes Loeschen bleibt ein eigener Rueckgaengig-Schritt.
            sammeln = getattr(self._state, "patch_sammeln", None) or nullcontext
            with sammeln():
                for f in to_delete:
                    self._state.remove_fixture(f.fid)

    def _copy_with_offset(self):
        """UI-03: ausgewaehlte Geraete mehrfach mit festem Adress-Abstand patchen.
        Jede Kopie ist (wie add_fixture) einzeln per Ctrl+Z ruecknehmbar."""
        rows = {idx.row() for idx in self._table.selectedIndexes()}
        by_fid = {f.fid: f for f in self._state.get_patched_fixtures()}
        sources = [by_fid[fid] for r in sorted(rows)
                   if (fid := self._fid_at_row(r)) in by_fid]
        if not sources:
            QMessageBox.information(self, "Mit Offset kopieren",
                                    "Bitte zuerst mind. ein Gerät auswählen.")
            return
        default_offset = max((s.channel_count for s in sources), default=1)
        dlg = CopyWithOffsetDialog(default_offset, self)
        with dialog_hilfe.offen(dlg):
            if not dlg.exec():
                return
            count, offset = dlg.count(), dlg.offset()
            made = skipped = 0
            for src in sources:
                # next_fid() je Quelle frisch lesen: nach den Kopien der vorigen Quelle
                # ist die naechste freie fid bereits weitergewandert.
                specs, sk = plan_offset_copies(src, count, offset, self._state.next_fid())
                skipped += sk
                for spec in specs:
                    self._state.add_fixture(
                        _copy_fixture(src, spec["fid"], spec["universe"], spec["address"]))
                    made += 1
            if skipped:
                QMessageBox.warning(
                    self, "Mit Offset kopieren",
                    f"{made} Kopie(n) angelegt, {skipped} übersprungen "
                    "(Adresse läge außerhalb 1–512).")

    def _auto_patch(self):
        fixtures = self._state.get_patched_fixtures()
        if not fixtures:
            return
        # Auto-Patch schreibt ALLE Adressen/Universen neu — vorher bestaetigen,
        # damit ein versehentlicher Klick kein abgestimmtes Patch zerstoert.
        reply = QMessageBox.question(
            self, "Auto-Patch bestätigen",
            f"Auto-Patch weist allen {len(fixtures)} Geräten neue, "
            "fortlaufende Adressen zu (überschreibt Universum und Adresse).\n"
            "Fortfahren? (rückgängig mit Strg+Z möglich)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._state.auto_patch_fixtures()

    def _bearbeiten_markiert(self):
        """UI-123 (A-09): Knopf „Bearbeiten…“ — das markierte Geraet (bei
        Mehrfachauswahl das der aktuellen Zeile) im Bearbeiten-Dialog."""
        row = self._table.currentRow()
        rows = sorted({idx.row() for idx in self._table.selectedIndexes()})
        if rows and row not in rows:
            row = rows[0]
        if row < 0:
            QMessageBox.information(
                self, "Gerät bearbeiten",
                "Bitte zuerst ein Gerät in der Liste antippen.")
            return
        self._geraet_bearbeiten(row)

    def _on_double_click(self, index):
        self._geraet_bearbeiten(index.row())

    def _geraet_bearbeiten(self, row: int):
        fid = self._fid_at_row(row)
        if fid is None:
            return
        fixture = next((f for f in self._state.get_patched_fixtures()
                        if f.fid == fid), None)
        if fixture is None:
            return
        dlg = PatchFixtureEditDialog(self._state, fixture, self)
        with dialog_hilfe.offen(dlg):
            if dlg.exec() and dlg.result_updates:
                # FM-21: das Soll-Raster der Auto-Gruppe VOR der Aenderung —
                # nur so laesst sich danach sagen, ob die Aenderung es
                # verschoben hat und ob die Gruppe noch die alte Automatik ist.
                try:
                    alt_soll = self._state.kopfgruppe_soll(fixture)
                except Exception:
                    alt_soll = None
                # Feldaenderung und ggf. Neuaufbau = EIN Rueckgaengig-Schritt.
                try:
                    from src.core.undo import get_undo_stack
                    schritt = get_undo_stack().gruppe(_geraet_geaendert_text(
                        getattr(fixture, 'label', '')))
                except Exception:
                    schritt = nullcontext()
                with schritt:
                    self._state.update_fixture(fixture.fid, **dlg.result_updates)
                    # FM-HEADLAYOUT: Modus „Köpfe einzeln" -> Kopf-Matrix-Gruppe NACH dem
                    # Persistieren aus dem FRISCHEN Patch-Objekt anlegen (Label/Modus/
                    # Kanalzahl sind dann aktuell; idempotent, nicht-destruktiv).
                    if getattr(dlg, "wants_head_group", False):
                        fresh = next((f for f in self._state.get_patched_fixtures()
                                      if f.fid == fid), None)
                        if fresh is not None:
                            try:
                                self._state.create_head_matrix_group(fresh)
                            except Exception as e:
                                print(f"[patch] Kopf-Matrix-Gruppe anlegen: {e}")
                    if alt_soll is not None:
                        auto_kopfgruppe_nachfragen(self, self._state, fid, alt_soll)

    def _profil_id_an_zeile(self, row: int) -> int | None:
        """UI-74: Profil-ID des gepatchten Geraets in Zeile ``row``."""
        fid = self._fid_at_row(row)
        fixture = next((f for f in self._state.get_patched_fixtures()
                        if f.fid == fid), None)
        pid = getattr(fixture, "fixture_profile_id", None)
        return int(pid) if pid else None

    def _ausgewaehlte_fids(self) -> list[int]:
        """fids der markierten Zeilen, in Tabellen-Reihenfolge."""
        rows = sorted({idx.row() for idx in self._table.selectedIndexes()})
        return [fid for r in rows if (fid := self._fid_at_row(r)) is not None]

    def _kontextmenue_eintraege(self, row: int) -> list[tuple]:
        """``[(text, aufruf)]`` fuer die Zeile ``row`` — getrennt vom Anzeigen,
        damit sich der Inhalt ohne offenes Menue pruefen laesst."""
        eintraege: list[tuple] = []
        # UI-123 (A-09): Bearbeiten auch hier (lang druecken am Finger)
        if self._fid_at_row(row) is not None:
            eintraege.append(("Gerät bearbeiten…",
                              lambda: self._geraet_bearbeiten(row)))
        pid = self._profil_id_an_zeile(row)
        if pid is not None:
            eintraege.append(("Profil bearbeiten…",
                              lambda: self._profil_bearbeiten(pid)))
        # ENG-36: Quelle ist die Auswahl; liegt die angeklickte Zeile nicht
        # darin, zaehlt nur sie.
        fid = self._fid_at_row(row)
        if fid is not None:
            auswahl = self._ausgewaehlte_fids()
            quellen = auswahl if fid in auswahl else [fid]
            text = ("Klonen auf …" if len(quellen) == 1
                    else f"{len(quellen)} Geräte klonen auf …")
            eintraege.append((text, lambda: self._klonen(quellen)))
            # VJ-1e: Bildschirm-Fixture -> Ausgabe an/aus und Einstellungen.
            eintraege.extend(self._bildschirm_eintraege(fid))
        return eintraege

    def _bildschirm_eintraege(self, fid: int) -> list[tuple]:
        from src.core.vj.bildschirm_profil import ist_bildschirm
        fx = next((f for f in self._state.get_patched_fixtures()
                   if f.fid == fid), None)
        fenster = self.window()
        if fx is None or not ist_bildschirm(fx) or not hasattr(fenster, "vj_steuerung"):
            return []
        st = fenster.vj_steuerung()
        an = st.ist_an(fid)
        return [
            ("Bildschirm-Ausgabe aus" if an else "Bildschirm-Ausgabe an",
             lambda: st.umschalten(fid)),
            ("Bildschirm einstellen…",
             lambda: fenster.vj_bildschirme_oeffnen(fid)),
        ]

    def _kontextmenue(self, pos):
        row = self._table.rowAt(pos.y())
        if row < 0:
            return
        eintraege = self._kontextmenue_eintraege(row)
        if not eintraege:
            return
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        aktionen = {menu.addAction(text): aufruf for text, aufruf in eintraege}
        gewaehlt = menu.exec(self._table.viewport().mapToGlobal(pos))
        if gewaehlt in aktionen:
            aktionen[gewaehlt]()

    def _klonen(self, quellen=None):
        """ENG-36: Dialog „Klonen" fuer ``quellen`` (sonst die Auswahl)."""
        from src.ui.widgets.klonen_dialog import klonen_starten
        if quellen is None:
            quellen = self._ausgewaehlte_fids()
        anzahl = klonen_starten(self, self._state, quellen, fenster=self.window())
        if anzahl:
            try:
                self.window().statusBar().showMessage(
                    f"{anzahl} Stellen geklont — Rückgängig mit Strg+Z", 6000)
            except Exception:
                pass

    def _profil_bearbeiten(self, profil_id: int):
        from src.ui.widgets.profil_auswahl_dialog import profil_bearbeiten_fuer
        if profil_bearbeiten_fuer(self, profil_id) is not None:
            self._refresh_table()

    def _on_univ_select(self, _idx):
        sel = self._univ_select.currentData()
        self._univ_bar.update_fixtures(
            self._state.get_patched_fixtures(), int(sel) if sel is not None else 1)

    def _refresh_univ_bar(self, fixtures: list[PatchedFixture]):
        """Universe-Auswahl mit den im Patch vorhandenen Universen fuellen und
        die Belegungsleiste fuer das ausgewaehlte Universe zeichnen."""
        univs = sorted({f.universe for f in fixtures}) or [1]
        prev = self._univ_select.currentData()
        self._univ_select.blockSignals(True)
        self._univ_select.clear()
        for u in univs:
            self._univ_select.addItem(f"Universum {u}", u)
        target = prev if prev in univs else univs[0]
        idx = self._univ_select.findData(target)
        self._univ_select.setCurrentIndex(max(0, idx))
        self._univ_select.blockSignals(False)
        self._univ_bar.update_fixtures(fixtures, int(target))

    def _on_state_change(self, event: str, _data):
        if event == "patch_changed":
            self._refresh_table()


class UniverseBar(QWidget):
    """Zeigt belegte DMX-Kanäle eines Universe als farbige Blöcke."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self._fixtures: list[PatchedFixture] = []
        self._universe = 1

    def update_fixtures(self, fixtures: list[PatchedFixture], universe: int = 1):
        self._universe = universe
        self._fixtures = [f for f in fixtures if f.universe == universe]
        self.update()

    def paintEvent(self, _event):
        from PySide6.QtGui import QPainter, QBrush
        p = QPainter(self)
        w = self.width()
        h = self.height()
        block_w = w / 512

        # Hintergrund
        p.fillRect(0, 0, w, h, QColor("#111"))

        for f in self._fixtures:
            x = int((f.address - 1) * block_w)
            bw = max(1, int(f.channel_count * block_w))
            color = QColor(TYPE_COLORS.get(f.fixture_type, "#333"))
            color = color.lighter(160)
            p.fillRect(x, 2, bw, h - 4, color)

            # FID-Label wenn breit genug
            if bw > 20:
                p.setPen(QColor("#fff"))
                p.drawText(x + 2, 2, bw - 4, h - 4,
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           str(f.fid))
        p.end()
