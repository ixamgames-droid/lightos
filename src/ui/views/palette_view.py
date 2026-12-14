"""Palette View — Color, Position, Beam preset manager."""
from __future__ import annotations
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTabWidget,
                                QScrollArea, QGridLayout, QPushButton, QLabel,
                                QLineEdit, QInputDialog, QMessageBox, QSizePolicy)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QPainter, QFont, QFontMetrics
from src.core.engine.palette import PaletteManager, Palette, PaletteType, get_palette_manager
from src.ui.layout_leeren import layout_leeren
from src.ui.weak_slots import weak_slot


#: UI-139 (Klick-Test 16.11.2026, Fund 16): Leerzustand eines Paletten-Reiters.
LEER_TEXT = ("Noch keine Paletten.\n"
             "Gerät wählen, Wert einstellen, dann „+ Neu aufzeichnen“.")
#: VJ-19: Leerzustand des Reiters „Bildschirm“ (Bildschirm-Paletten).
LEER_TEXT_BILDSCHIRM = (
    "Noch keine Bildschirm-Paletten.\n"
    "Bildschirm wählen, im Programmer Clip/Farbe/Text einstellen, dann "
    "„+ Neu aufzeichnen“ – oder im Programmer-Reiter „Bildschirm“ "
    "„Als Palette speichern“.")
#: UI-139: „+ Neu aufzeichnen“ am Finger.
NEU_KNOPF_TOUCH = 44


def eindeutiger_name(name: str, vorhandene, ausser=None) -> str:
    """UI-146 (7): ``name`` eindeutig machen — bei Gleichstand ``Name (2)``,
    ``Name (3)`` … ``vorhandene`` sind Paletten desselben Typs; ``ausser`` ist
    die Palette, die gerade umbenannt wird (zaehlt nicht als Doppel)."""
    name = (name or "").strip()
    belegt = {(getattr(p, "name", "") or "").strip().casefold()
              for p in vorhandene if p is not ausser}
    if name.casefold() not in belegt:
        return name
    n = 2
    while f"{name} ({n})".casefold() in belegt:
        n += 1
    return f"{name} ({n})"


def _touch() -> bool:
    try:
        from src.ui.touch_keyboard import is_touch_mode
        return bool(is_touch_mode())
    except Exception:
        return False


class PaletteButton(QPushButton):
    """Button showing a palette swatch."""
    SIZE = 72

    def __init__(self, palette: Palette, parent=None):
        super().__init__(parent)
        self.palette = palette
        self.setFixedSize(self.SIZE, self.SIZE)
        self._update_style()
        self.setToolTip(palette.name)

    def _update_style(self):
        p = self.palette
        if p.type == PaletteType.COLOR:
            r = p.values.get("color_r", 200)
            g = p.values.get("color_g", 200)
            b = p.values.get("color_b", 200)
            bg = f"rgb({r},{g},{b})"
            text_color = "#000" if (r + g + b) > 380 else "#fff"
        elif p.type == PaletteType.POSITION:
            bg = "#1a3a5c"
            text_color = "#58a6ff"
        elif p.type == PaletteType.BEAM:
            bg = "#1a4a2a"
            text_color = "#3fb950"
        elif p.type == PaletteType.LASER:
            bg = "#2a0a3a"
            text_color = "#e879f9"
        elif p.type == PaletteType.SCREEN:
            bg = "#0f2f3a"
            text_color = "#5fd4e8"
        else:
            bg = "#2a1a4a"
            text_color = "#bc8cff"

        self.setStyleSheet(f"""
            QPushButton {{
                background: {bg}; color: {text_color};
                border: 1px solid #30363d; border-radius: 4px;
                font-size: 9px; font-weight: bold;
                padding: 4px;
            }}
            QPushButton:hover {{ border: 2px solid #58a6ff; }}
            QPushButton:pressed {{ border: 2px solid #1f6feb; background: #4d8dff; }}
        """)
        # UI-146 (8): lange Namen sauber mit „…" kuerzen (vorher zeigte die
        # Kachel ein abgeschnittenes Mittelstueck); voller Name im Tooltip.
        f = QFont(self.font())
        f.setPixelSize(9)
        f.setBold(True)
        self.setText(QFontMetrics(f).elidedText(
            p.name or "", Qt.TextElideMode.ElideRight, self.SIZE - 12))
        self.setToolTip(p.name)

    def apply(self, fids: list[int] | None = None):
        self.palette.apply_to_programmer(fids)


class PalettePage(QWidget):
    """Scrollable grid of palette buttons for one type."""

    def __init__(self, ptype: PaletteType, manager: PaletteManager, parent=None):
        super().__init__(parent)
        self.ptype = ptype
        self.manager = manager
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Toolbar
        tbar = QHBoxLayout()
        btn_new = QPushButton("+ Neu aufzeichnen")
        qss = """
            QPushButton { background:#21262d; color:#3fb950; border:1px solid #30363d;
                          border-radius:3px; font-size:10px; }
            QPushButton:hover { background:#30363d; }
        """
        if _touch():
            # UI-139 (Klick-Test 16.11.2026, Fund 16): am Finger 44 px hoch
            # (Hoehe im eigenen Stil, sonst schlaegt sie das Fenster-Stylesheet).
            btn_new.setFixedHeight(NEU_KNOPF_TOUCH)
            qss += ("QPushButton { font-size:13px; padding:0 12px; "
                    f"min-height:{NEU_KNOPF_TOUCH - 2}px; }}")
        else:
            btn_new.setFixedHeight(26)
        btn_new.setStyleSheet(qss)
        self._btn_new = btn_new
        btn_new.clicked.connect(self._record_new)
        tbar.addWidget(btn_new)
        # UI-146 (7): ruhiger Hinweis, wenn ein Name schon vergeben war.
        self._hinweis = QLabel("")
        self._hinweis.setObjectName("paletteHinweis")
        self._hinweis.setTextFormat(Qt.TextFormat.PlainText)
        self._hinweis.setStyleSheet("color:#d29922; font-size:10px; padding:0 6px;")
        tbar.addWidget(self._hinweis)
        tbar.addStretch()
        # F-1: Such-/Filterfeld (filtert nach Paletten-Name und Ordner).
        self._search = QLineEdit()
        self._search.setPlaceholderText("Suchen…")
        self._search.setClearButtonEnabled(True)
        self._search.setFixedWidth(160)
        self._search.setStyleSheet(
            "QLineEdit { background:#0d1117; color:#e6edf3; border:1px solid #30363d;"
            " border-radius:3px; font-size:10px; padding:2px 6px; }")
        self._search.textChanged.connect(self._refresh)
        tbar.addWidget(self._search)
        layout.addLayout(tbar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border:none; background:#0d1117; }")
        self._grid_widget = QWidget()
        self._grid_widget.setStyleSheet("background:#0d1117;")
        self._grid = QGridLayout(self._grid_widget)
        self._grid.setContentsMargins(4, 4, 4, 4)
        self._grid.setSpacing(6)
        # UI-146 (8): Kacheln oben links statt unter einem grossen Leerraum.
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        scroll.setWidget(self._grid_widget)
        layout.addWidget(scroll)

        self._refresh()

    def _refresh(self, _=None):
        # Clear grid. STAB-36: die Eintraege wirklich aus dem Raster NEHMEN —
        # ``itemAt(i).widget().deleteLater()`` liess je Kachel einen toten
        # Layout-Eintrag in PySide zurueck (siehe ``layout_leeren``); bei jedem
        # Auswahlwechsel und jedem Show-Laden kamen neue dazu.
        layout_leeren(self._grid)
        # FLD-01c: nach Ordner + Name sortieren und je Ordner eine Überschrift zeigen.
        palettes = list(self.manager.get_by_type(self.ptype))
        palettes.sort(key=lambda p: ((getattr(p, "folder", "") or "").lower(),
                                     (p.name or "").lower()))
        # F-1: Filter nach Suchtext (Name oder Ordner).
        q = self._search.text().strip().lower() if hasattr(self, "_search") else ""
        if q:
            palettes = [p for p in palettes
                        if q in (p.name or "").lower()
                        or q in (getattr(p, "folder", "") or "").lower()]
        col_count = 6
        row = 0
        col = 0
        cur_folder = None
        for pal in palettes:
            folder = getattr(pal, "folder", "") or ""
            if folder != cur_folder:
                if col != 0:
                    row += 1
                    col = 0
                cur_folder = folder
                hdr = QLabel(f"📁 {folder}" if folder else "● (kein Ordner)")
                hdr.setStyleSheet("color:#8b949e; font-size:10px; font-weight:bold; padding-top:4px;")
                self._grid.addWidget(hdr, row, 0, 1, col_count)
                row += 1
                col = 0
            btn = PaletteButton(pal)
            btn.clicked.connect(weak_slot(self._apply, pal))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            # Palette als Python-Attribut am Button (setProperty kann keine
            # beliebigen Python-Objekte) — Aufloesung im sender()-Adapter.
            btn._pal = pal
            btn.customContextMenuRequested.connect(self._on_tile_context_menu)
            self._grid.addWidget(btn, row, col)
            col += 1
            if col >= col_count:
                col = 0
                row += 1
        # UI-139 (Fund 16): ohne Kacheln ein Hinweis statt leerer schwarzer
        # Flaeche — sonst sieht man nicht, ob noch geladen wird.
        self._leer_hinweis = None
        if not palettes:
            if q:
                text = (f"Keine Palette passt zu „{self._search.text().strip()}“.")
            elif self.ptype == PaletteType.SCREEN:
                text = LEER_TEXT_BILDSCHIRM
            else:
                text = LEER_TEXT
            lbl = QLabel(text)
            lbl.setObjectName("paletteLeer")
            # Suchtext steht im Hinweis -> nie als Rich Text deuten.
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setWordWrap(True)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color:#8b949e; font-size:13px; padding:24px;")
            self._grid.addWidget(lbl, 0, 0, 1, col_count)
            self._leer_hinweis = lbl

    def _on_tile_context_menu(self, pos):
        # sender()-Adapter statt Lambda (STAB-09): Palette haengt als Attribut am Button.
        b = self.sender()
        if b is not None:
            self._context(b._pal, b)

    def _target_fids(self) -> list[int] | None:
        """Aktuelle Programmer-Auswahl; None = keine Auswahl.
        Anwenden (_apply) bricht bei None bewusst ab (sonst wuerde apply_to_programmer(None)
        die Palette auf das GANZE Rig schreiben); Aufzeichnen nimmt bei None den
        gesamten Programmer."""
        try:
            from src.core.app_state import get_state
            fids = get_state().get_selected_fids()
            return list(fids) if fids else None
        except Exception:
            return None

    def _apply(self, pal: Palette):
        fids = self._target_fids()
        if not fids:
            # Sicherheitsnetz: leere Auswahl wuerde sonst per apply_to_programmer(None)
            # die Palette auf ALLE gepatchten Geraete schreiben (ganzes Rig).
            # FM-51: bei reiner Weiss-Auswahl ist etwas gewaehlt — eigene Meldung.
            try:
                from src.core.app_state import get_state
                leer = get_state().auswahl_ist_leer()
            except Exception:
                leer = True
            QMessageBox.information(
                self, "Palette",
                "Keine Geräte ausgewählt — bitte zuerst die Fixtures auswählen, "
                "auf die die Palette wirken soll." if leer else
                "Nur Weiß-Segmente gewählt – Paletten wirken auf ganze Geräte.")
            return
        pal.apply_to_programmer(fids)

    def _nur_weiss(self) -> bool:
        """FM-51: Auswahl nicht leer, aber keine ganzen Geraete (nur Weiss-Segmente).
        Aufzeichnen/Ueberschreiben wuerde sonst per record_from_programmer(None)
        den GANZEN Programmer in die Palette schreiben."""
        try:
            from src.core.app_state import get_state
            st = get_state()
            return not st.auswahl_ist_leer() and not st.get_selected_fids()
        except Exception:
            return False

    def _weiss_hinweis(self):
        QMessageBox.information(
            self, "Palette",
            "Nur Weiß-Segmente gewählt – Paletten zeichnen ganze Geräte auf.")

    def _overwrite(self, pal: Palette):
        if self._nur_weiss():
            self._weiss_hinweis()
            return
        pal.record_from_programmer(self._target_fids())
        self._refresh()

    def _record_new(self):
        if self._nur_weiss():
            self._weiss_hinweis()
            return
        name, ok = QInputDialog.getText(self, "Palette aufzeichnen", "Name:")
        name = (name or "").strip()
        if not ok or not name:
            return
        name = self._name_pruefen(name)
        pal = Palette(name=name, type=self.ptype)
        if self.ptype == PaletteType.SCREEN:
            # VJ-19: gleicher Ordner wie aus Programmer-Reiter/Visual Deck.
            from src.core.vj.paletten import ORDNER
            pal.folder = ORDNER
            pal.tags = ["bildschirm"]
        # aus der Auswahl aufzeichnen (None = gesamter Programmer, falls nichts gewaehlt)
        pal.record_from_programmer(self._target_fids())
        self.manager.add(pal)
        self._refresh()

    def _context(self, pal: Palette, btn: PaletteButton):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.addAction("Anwenden").triggered.connect(lambda: self._apply(pal))
        menu.addAction("Überschreiben (Programmer)").triggered.connect(
            lambda: self._overwrite(pal)
        )
        menu.addAction("Umbenennen…").triggered.connect(
            lambda: self._rename(pal)
        )
        menu.addAction("In Ordner verschieben…").triggered.connect(
            lambda: self._set_folder(pal)
        )
        menu.addSeparator()
        menu.addAction("Löschen").triggered.connect(
            lambda: self._loeschen(pal)
        )
        menu.exec(btn.mapToGlobal(btn.rect().center()))

    def _loeschen(self, pal: Palette):
        """Palette aus dem Manager nehmen (Kontextmenue „Löschen“). VC-Tasten,
        die per Namen auf sie zeigen, tun danach nichts mehr (VJ-19)."""
        if pal in self.manager.get_by_type(PaletteType.ALL):
            self.manager.remove(pal)      # meldet PALETTE_CHANGED selbst
        self._refresh()

    def _name_pruefen(self, name: str, ausser=None) -> str:
        """UI-146 (7): doppelten Namen mit Zusatz eindeutig machen und das
        sichtbar sagen (kein modaler Dialog)."""
        frei = eindeutiger_name(name, self.manager.get_by_type(self.ptype), ausser)
        if frei != name:
            self._hinweis.setText(
                f"„{name}“ gab es schon – gespeichert als „{frei}“.")
        else:
            self._hinweis.setText("")
        return frei

    def _rename(self, pal: Palette):
        """UI-146 (7): Palette umbenennen (Kontextmenue)."""
        alt = pal.name or ""
        name, ok = QInputDialog.getText(self, "Palette umbenennen", "Name:",
                                        text=alt)
        name = (name or "").strip()
        if not ok or not name or name == alt:
            return
        pal.name = self._name_pruefen(name, ausser=pal)
        if pal.type == PaletteType.LASER:
            # VC-Tasten verweisen per Namen auf Laser-Paletten — mitziehen.
            _laser_bezug_umbenennen(alt, pal.name)
        elif pal.type == PaletteType.SCREEN:
            # VJ-19: Tasten „Bildschirm-Palette“ ebenso (``vj_palette``).
            _laser_bezug_umbenennen(alt, pal.name, feld="vj_palette")
        self._refresh()
        self.manager._notify_palettes_changed()

    def _set_folder(self, pal: Palette):
        """FLD-01c: Palette einem (verschachtelten) Ordner zuordnen (Pfad mit /)."""
        cur = getattr(pal, "folder", "") or ""
        path, ok = QInputDialog.getText(
            self, "Ordner setzen",
            "Ordnerpfad (verschachtelt mit /, leer = Wurzel):", text=cur)
        if not ok:
            return
        pal.folder = "/".join(p.strip() for p in path.split("/") if p.strip())
        self._refresh()
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.PALETTE_CHANGED, None)
        except Exception:
            pass


def _laser_bezug_umbenennen(alt: str, neu: str, feld: str = "laser_palette") -> int:
    """UI-146 (7): VC-Tasten mit ``laser_palette == alt`` auf ``neu`` setzen
    (VJ-19: mit ``feld="vj_palette"`` fuer Bildschirm-Paletten)."""
    n = 0
    try:
        from PySide6.QtWidgets import QApplication
        for w in QApplication.allWidgets():
            if getattr(w, feld, None) == alt and alt:
                setattr(w, feld, neu)
                n += 1
    except Exception:
        pass
    return n


class PaletteView(QWidget):
    """Multi-tab palette manager: Color, Position, Beam, Effect."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._manager = get_palette_manager()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        tabs = QTabWidget()
        tabs.setStyleSheet("""
            QTabWidget::pane { border:none; }
            QTabBar::tab { background:#161b22; color:#8b949e; padding:6px 14px;
                           border:1px solid #30363d; font-size:11px; }
            QTabBar::tab:selected { background:#1f6feb; color:#fff; }
        """)

        self._pages: list = []
        for ptype, label in [
            (PaletteType.COLOR,    "Farben"),
            (PaletteType.POSITION, "Position"),
            (PaletteType.BEAM,     "Beam"),
            (PaletteType.EFFECT,   "Effekte"),
            (PaletteType.LASER,    "Laser"),
            # VJ-19: Bildschirm-Paletten (Umbenennen/Loeschen/Anwenden).
            (PaletteType.SCREEN,   "Bildschirm"),
        ]:
            page = PalettePage(ptype, self._manager)
            tabs.addTab(page, label)
            self._pages.append(page)

        layout.addWidget(tabs)

        # Zentraler StateSync: alle PalettePages refreshen
        try:
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            sync.subscribe_widget(SyncEvent.REFRESH_ALL, self, lambda *_: self._sync_refresh())
            sync.subscribe_widget(SyncEvent.PALETTE_CHANGED, self, lambda *_: self._sync_refresh())
            sync.subscribe_widget(SyncEvent.PATCH_CHANGED, self, lambda *_: self._sync_refresh())
        except Exception as e:
            print(f"[palette_view] sync subscribe error: {e}")

    def _sync_refresh(self):
        for page in getattr(self, "_pages", []):
            try:
                page._refresh()
            except Exception as e:
                print(f"[palette_view] page refresh error: {e}")
