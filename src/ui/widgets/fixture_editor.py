"""Fixture Editor — Dialog zum Erstellen / Bearbeiten eigener Fixture-Profile.

Speichert direkt in der Fixture-DB (FixtureProfile + FixtureMode + FixtureChannel)
mit source="user". Eigene Profile koennen jederzeit bearbeitet oder geloescht werden.
"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QSpinBox,
    QComboBox, QPushButton, QLabel, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QMessageBox, QInputDialog, QGroupBox,
    QDialogButtonBox, QTabWidget, QWidget,
)
from PySide6.QtCore import Qt, QSize, Signal
from src.ui.widgets.dialog_groesse import (InhaltsRollbereich,
                                           beim_ersten_zeigen_anpassen,
                                           mindestzeilen_setzen)
# FM-83: Attribut/Weiß-Segment als gezeichnete Auswahlzellen.
from src.ui.widgets.auswahl_zellen import AUSWAHL_ROLLE, AuswahlDelegate
from PySide6.QtGui import QBrush, QColor
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select, delete
from src.core.database.fixture_db import (als_bearbeitet_markieren, engine,
                                          segment_wert)
from src.core.database.models import ABLOESBARE_QUELLEN
# LAS-33: Laser-Angaben eines Kanals reisen durch den Editor mit.
from src.core.laser.profilangaben import (als_text as laser_als_text,
                                           aus_text as laser_aus_text)
from src.core.database.models import (
    Manufacturer, FixtureProfile, FixtureMode, FixtureChannel, ChannelRange,
    GEO_MAX,
)
# FM-35: der Platzhalter-Modellname und die Frage "ist das Kopfformular
# ausgefuellt?" stehen an EINER Stelle — dieselbe, die der Generator
# benutzt. Begruendung im Modul.
from src.core.kopfformular import PLATZHALTER_MODELL, kopf_beanstandung
# FM-46: Zuordnung Dimmer -> Weiss-Segment — Vorschlag, Hinweis-Bedingung und
# Hinweistext stehen fuer BEIDE Dialoge an einer Stelle.
from src.core.dimmer_segmente import (HINWEIS_TEXT, SegmentZiele,
                                      hinweis_fuer, ist_dimmer,
                                      vorschlag_abweichungen,
                                      vorschlag_dimmer_segmente)


FIXTURE_TYPES = [
    "dimmer", "par", "led_bar", "moving_head", "scanner",
    "strobe", "laser", "matrix", "smoke", "hazer", "screen", "other",
]

CHANNEL_ATTRS = [
    "intensity", "color_r", "color_g", "color_b", "color_w", "color_a",
    "color_uv", "cmy_c", "cmy_m", "cmy_y", "color_wheel",
    "pan", "pan_fine", "tilt", "tilt_fine",
    "speed", "effect_speed", "duration", "shutter", "strobe",
    "gobo_wheel", "gobo_wheel2", "gobo_rotation", "gobo_fx", "fan",
    "prism", "prism_rotation", "frost", "iris", "zoom", "focus", "macro",
    "laser_boundary", "laser_bank", "laser_x", "laser_y", "laser_zoom_x",
    "laser_zoom_y", "laser_color", "laser_color_change", "laser_dots",
    "laser_draw", "laser_draw_mode", "laser_twist", "laser_twist_y",
    "laser_grating",
    "laser_scan_rate",
    # VJ-1: Bildschirm (fixture_type "screen").
    "vj_inhalt", "vj_text", "vj_textart", "vj_tempo", "vj_clip", "vj_overlay",
    "reset", "lamp", "raw",
]

CHANNEL_COLS = ["#", "Name", "Attribut", "Default", "Highlight", "Weiß-Segment"]
# FM-83: Spalte der Attribut-Auswahl.
ATTR_COL = 2
#: UI-100: Fenstertitel — so, wie die Anleitungen den Dialog nennen
#: („Fixture-Editor“; vorher englisch „Fixture Editor“).
TITEL = "Fixture-Editor"
# FM-46: Spalte der Zuordnung Dimmer -> Weiss-Segment.
SEGMENT_COL = 5
#: Anzeige fuer „keine Zuordnung" in der Segment-Auswahl.
KEIN_SEGMENT = "—"
#: Tooltip der Segment-Auswahl an einem Dimmer.
SEGMENT_TIPP = ("Welches Weiß-Segment dimmt dieser Dimmer? "
                "„—“ = keine Zuordnung.")
#: UI-74: Hintergrund der gesperrten (grauen) Segment-Zellen. Fest der
#: Fensterton des dunklen Themes (``bgMedium`` in assets/themes/dark.qss) —
#: NICHT ``palette().window()``: Zeilen, die gebaut werden, bevor das Widget
#: sichtbar und vom Stylesheet poliert ist, bekamen dort noch die helle
#: Standardpalette und leuchteten in der dunklen Tabelle weiss auf.
LEERZELLE_FARBE = "#333333"


def leerzelle_hintergrund() -> QBrush:
    """UI-74: Pinsel der gesperrten Segment-Zellen — fuer Editor UND Generator."""
    return QBrush(QColor(LEERZELLE_FARBE))


# ── UI-102: Ansehen-Modus SICHTBAR schreibgeschuetzt ─────────────────────────
#
# ★ Bis UI-102 sperrte der Ansehen-Modus nur die Knoepfe; dass nichts
#   gespeichert wird, stand allein im Fenstertitel. Felder, Kombis und
#   Tabellenzellen sahen aus wie im Bearbeiten-Modus — man tippte, und erst
#   der graue Speichern-Knopf verriet, dass alles umsonst war.
# ★ Die Felder werden schreibgeschuetzt (Text bleibt les- und markierbar),
#   Auswahlen gesperrt; alle tragen die Eigenschaft ``nurAnsehen`` und
#   bekommen darueber eine gedaempfte Optik. NICHT die ``:disabled``-Optik des
#   Themes (#555 auf #2a2a2a): die ist fuer ein Profil, das man LESEN will,
#   zu schwach.
NUR_ANSEHEN_EIGENSCHAFT = "nurAnsehen"
NUR_ANSEHEN_HINWEIS = (
    "Mitgeliefertes Profil — nur ansehen, Änderungen werden nicht "
    "gespeichert. Zum Ändern: Fenster schließen und „Als eigenes Profil "
    "kopieren…“ wählen.")
NUR_ANSEHEN_STIL = (
    'QLineEdit[nurAnsehen="true"], QAbstractSpinBox[nurAnsehen="true"], '
    'QComboBox[nurAnsehen="true"] {'
    " background-color: #2e2e2e; color: #c8c8c8; border: 1px solid #3a3a3a; }"
    ' QComboBox[nurAnsehen="true"]::drop-down {'
    " background: #2e2e2e; border-left: 1px solid #3a3a3a; }"
    ' QTableWidget[nurAnsehen="true"] { color: #c8c8c8; }')


def nur_ansehen_markieren(w) -> None:
    """UI-102: ein Eingabefeld schreibschuetzen und als solches kennzeichnen.

    Texte/Zahlen werden ``readOnly`` (lesbar, markierbar, Spin-Pfeile weg),
    Auswahlen (``QComboBox`` hat kein readOnly) gesperrt."""
    from PySide6.QtWidgets import QAbstractSpinBox
    if isinstance(w, QLineEdit):
        w.setReadOnly(True)
    elif isinstance(w, QAbstractSpinBox):
        w.setReadOnly(True)
        w.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    else:
        w.setEnabled(False)
    w.setProperty(NUR_ANSEHEN_EIGENSCHAFT, True)
    w.style().unpolish(w)
    w.style().polish(w)


def profil_patch_folgen(fixture_id, gepatchte, modi_neu, *,
                        name_alt: tuple[str, str] | None = None,
                        name_neu: tuple[str, str] | None = None) -> list[str]:
    """UI-74: Was das Speichern eines BEARBEITETEN Profils an den Geraeten der
    geladenen Show aendert — eine Zeile je Befund, leer = nichts betroffen.

    ★ Gepatchte Geraete haengen an **Profil-ID + Modusname** (dazu ihre
    gespeicherte Kanalzahl), nie an einer Modus-ID. Dass ``_save`` die Modi
    loescht und neu anlegt (FM-23) — neue Modus-IDs —, bricht sie also NICHT.
    Brechen kann, was der Mensch im Editor aendert:

    * ein Modus wird umbenannt oder geloescht -> ``_resolve_mode`` faellt still
      auf einen anderen Modus zurueck (gleiche Kanalzahl oder den ersten);
    * die Kanalzahl eines gepatchten Modus aendert sich -> der Patch belegt
      weiter die alte Zahl Adressen, die Kanaele dahinter laufen in das
      naechste Geraet oder fehlen;
    * Hersteller/Modell werden umbenannt -> die Show-Datei traegt die alten
      Namen und meldet beim naechsten Laden ein „anderes Geraet“ (FM-43).

    ``gepatchte``: PatchedFixtures (``fixture_profile_id``, ``mode_name``,
    ``channel_count``, ``label``); ``modi_neu``: ``[(name, kanalzahl), ...]``."""
    if fixture_id is None:
        return []
    betroffen = [f for f in (gepatchte or [])
                 if getattr(f, "fixture_profile_id", None) == fixture_id]
    if not betroffen:
        return []
    # UI-74 (Review): je Name ALLE Kanalzahlen — ein dict ``{name: zahl}``
    # fasste doppelte Modusnamen still zusammen (der letzte gewann), und die
    # Meldung beschrieb einen Modus, den es so nicht gab.
    neu: dict[str, list[int]] = {}
    for n, k in modi_neu:
        neu.setdefault(str(n), []).append(int(k))
    out: list[str] = []
    for f in betroffen:
        label = getattr(f, "label", "") or f"Gerät {getattr(f, 'fid', '?')}"
        modus = getattr(f, "mode_name", "") or ""
        if modus not in neu:
            out.append(f"„{label}“: Modus „{modus}“ gibt es nicht mehr — das "
                       f"Gerät liefe still mit einem anderen Modus.")
        elif len(neu[modus]) > 1:
            out.append(f"„{label}“: Modus „{modus}“ gibt es {len(neu[modus])}-mal "
                       f"— welcher gilt, wäre Zufall.")
        elif int(getattr(f, "channel_count", 0) or 0) != neu[modus][0]:
            out.append(f"„{label}“: Modus „{modus}“ hat jetzt {neu[modus][0]} statt "
                       f"{int(getattr(f, 'channel_count', 0) or 0)} Kanäle — "
                       f"Adressen und Überlappungen im Patch prüfen.")
    if name_alt and name_neu and tuple(name_alt) != tuple(name_neu):
        out.append(f"Hersteller/Modell geändert ({' / '.join(name_alt)} → "
                   f"{' / '.join(name_neu)}): {len(betroffen)} gepatchte(s) Gerät(e) "
                   f"tragen in der Show noch den alten Namen.")
    return out


def _gepatchte_geraete() -> list:
    """Gepatchte Geraete der geladenen Show — leer, wenn es keinen AppState gibt."""
    try:
        from src.core.app_state import get_state
        return list(get_state().get_patched_fixtures())
    except Exception:
        return []


def frage_vorschlag_ueberschreiben(parent, abweichend: list[int]) -> bool | None:
    """FM-46 (Review): Rueckfrage, wenn der Vorschlag Handzuordnungen aendern
    wuerde. ``True`` = ueberschreiben, ``False`` = nur leere Zellen fuellen,
    ``None`` = abbrechen. Gemeinsam fuer Editor und Generator."""
    kanaele = ", ".join(str(i + 1) for i in abweichend)
    antwort = QMessageBox.question(
        parent, "Weiß-Segment",
        f"Der Vorschlag weicht bei Kanal {kanaele} von deiner Eingabe ab.\n\n"
        "Ja: Vorschlag überall übernehmen\n"
        "Nein: nur leere Zellen füllen",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        | QMessageBox.StandardButton.Cancel,
        QMessageBox.StandardButton.No)
    if antwort == QMessageBox.StandardButton.Yes:
        return True
    if antwort == QMessageBox.StandardButton.No:
        return False
    return None


def segment_auswahl(n_weiss: int, segment) -> list[str]:
    """Eintraege der Segment-Auswahl: „—“ und 1..n (Anzeige 1-basiert,
    gespeichert 0-basiert). Ein gespeichertes Segment jenseits der aktuellen
    Weiss-Zahl bleibt waehlbar, statt beim Anzeigen still zu verschwinden."""
    n = max(int(n_weiss or 0), (segment + 1) if isinstance(segment, int) else 0)
    return [KEIN_SEGMENT] + [str(k) for k in range(1, n + 1)]

# FM-23: Obergrenze der Rastereingaben. Sie steht seit FM-26 bei den SPALTEN
# (``src.core.database.models.GEO_MAX``) und wird hier nur benutzt — die
# Begruendung fuer die 256 steht dort. Der Name bleibt aus diesem Modul
# erreichbar (``fixture_editor.GEO_MAX``), weil er hier entstand.


class _ModeTab(QWidget):
    """Eine Mode-Tab: Kanaltabelle + die Panel-Geometrie dieses Modus."""

    #: FM-64 (Review): Kanalliste geaendert (Attribut, hinzu, weg, Reihenfolge)
    #: — die 3D-Vorschau zieht Modell und Gobo-Liste nach.
    kanaele_geaendert = Signal()

    def __init__(self, name: str = "Default", description: str = "", parent=None,
                 grid: tuple = (0, 0), weiss: tuple = (0, 0)):
        super().__init__(parent)
        self.mode_name = name
        # Das einfache Editor-UI bearbeitet keine Beschreibung, muss sie beim
        # Save eines bestehenden Profils aber unbedingt erhalten.
        self.description = description
        self.channels: list[dict] = []   # [{name, attribute, default, highlight}]
        # FM-46 (Review): Zuordnungen haengen am Weiss-KANAL, nicht an seiner
        # Nummer — Loeschen/Verschieben eines `color_w` zieht sie mit.
        self._ziele = SegmentZiele()
        #: UI-102: Ansehen-Modus — auch neu gebaute Zellen-Kombis sperren.
        self._gesperrt = False
        layout = QVBoxLayout(self)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Modus-Name:"))
        self._edit_name = QLineEdit(name)
        self._edit_name.editingFinished.connect(self._on_name_changed)
        name_row.addWidget(self._edit_name, 1)
        layout.addLayout(name_row)

        # ── FM-23: physische Panel-Geometrie dieses MODUS ────────────────────
        #
        # ★ Warum es diese Eingabe geben muss: `grid_rows`/`grid_cols` (VIZ-50a)
        #   und `white_rows`/`white_cols` (CDX-52) wurden bis hierhin
        #   AUSSCHLIESSLICH von den mitgelieferten Builtin-Daten und dem
        #   Nachtrag `_ensure_panel_geometrie` gesetzt. Ein selbstgebautes Panel
        #   hatte gar keinen Weg, seine Form zu hinterlegen — der Renderer riet
        #   sie near-square aus der Pixelzahl (aus einem 4x12-Balken ein
        #   7x7-Quadrat), und seit CDX-52 bekam es auch kein Weiss-Band mehr,
        #   weil dessen Bedingung an der Geometrie haengt statt am
        #   Zahlenverhaeltnis der Kanaele.
        #
        # ★ Warum am Mode-Tab und nicht im Kopfformular: die Rasterform gehoert
        #   zum MODUS, weil die Pixelzahl modusabhaengig ist (ein Panel mit
        #   8ch = 1 Zone und 432ch = 144 Pixel hat zwei verschiedene Raster).
        #   Die ausfuehrliche Begruendung steht an `FixtureMode.grid_rows`.
        #
        # ★ Warum die Weiss-Leiste eine eigene FORM bekommt und keine Ja/Nein-
        #   Marke: sie hat eine. Die ZAHL der Segmente bleibt abgeleitet (die
        #   `color_w`-Kanaele des Modus) — hinterlegt wird nur, was die Kanaele
        #   nicht sagen koennen. Eine Reihe quer ueber die Mitte ist deshalb
        #   (1, 0) und NICHT (1, 8).
        geo_row = QHBoxLayout()
        geo_row.addWidget(QLabel("Pixel-Raster:"))
        self._spin_grid_rows = self._geo_spin(
            "Zeilen des Pixel-/Zonenrasters dieses Modus. 0 = nicht hinterlegt "
            "(der 3D-Renderer raet die Form near-square aus der Pixelzahl).")
        self._spin_grid_cols = self._geo_spin(
            "Spalten des Pixel-/Zonenrasters. Eine der beiden Zahlen genuegt — "
            "die andere folgt aus der Pixelzahl des Modus.")
        geo_row.addWidget(self._spin_grid_rows)
        geo_row.addWidget(QLabel("x"))
        geo_row.addWidget(self._spin_grid_cols)
        geo_row.addSpacing(18)
        geo_row.addWidget(QLabel("Weiß-Leiste:"))
        self._spin_white_rows = self._geo_spin(
            "Zeilen einer EIGENEN Weiß-Leiste, die NICHT auf dem Farbraster "
            "liegt. 0 = keine eigene Leiste — dann gibt es im 3D auch keine.")
        self._spin_white_cols = self._geo_spin(
            "Spalten der Weiß-Leiste. 0 lassen, wenn die Zahl der Segmente "
            "schon in den color_w-Kanaelen des Modus steht.")
        geo_row.addWidget(self._spin_white_rows)
        geo_row.addWidget(QLabel("x"))
        geo_row.addWidget(self._spin_white_cols)
        geo_row.addWidget(QLabel("(0 = nicht hinterlegt)"))
        geo_row.addStretch(1)
        layout.addLayout(geo_row)
        self.set_geometry(grid, weiss)

        # ── FM-46: Hinweis, wenn die Zuordnung Dimmer -> Weiss-Segment fehlt ──
        # Sichtbar genau dann, wenn der Modus eine eigene Weiss-Achse UND
        # mehrere Dimmer hat und keiner davon eine Zuordnung traegt
        # (``dimmer_segmente.zuordnung_fehlt``). Nicht blockierend — der
        # Nutzer kann trotzdem speichern; die Matrix treibt diese Dimmer dann
        # fuer die Weiss-Segmente nur nicht.
        self._lbl_segment_hinweis = QLabel(HINWEIS_TEXT)
        self._lbl_segment_hinweis.setWordWrap(True)
        self._lbl_segment_hinweis.setStyleSheet("color: #d08a00;")
        self._lbl_segment_hinweis.setHidden(True)
        layout.addWidget(self._lbl_segment_hinweis)

        self._tbl = QTableWidget(0, len(CHANNEL_COLS))
        self._tbl.setHorizontalHeaderLabels(CHANNEL_COLS)
        self._tbl.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch)
        self._tbl.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked |
                                  QAbstractItemView.EditTrigger.SelectedClicked)
        # FM-74: mindestens fuenf Kanaele sichtbar (vorher 40 px Tabelle).
        mindestzeilen_setzen(self._tbl)
        # FM-83: Attribut und Weiß-Segment sind gezeichnete Auswahlzellen
        # (auswahl_zellen.py) statt je Zeile ein QComboBox-Zellen-Widget —
        # 2400 Kanaele einer grossen Matrix kosteten sonst 12-15 s.
        self._auswahl = AuswahlDelegate(self._tbl, self)
        self._tbl.setItemDelegateForColumn(ATTR_COL, self._auswahl)
        self._tbl.setItemDelegateForColumn(SEGMENT_COL, self._auswahl)
        layout.addWidget(self._tbl, 1)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("+ Kanal")
        btn_add.clicked.connect(self._add_channel)
        btn_del = QPushButton("- Kanal")
        btn_del.clicked.connect(self._del_channel)
        btn_up = QPushButton("Hoch")
        btn_up.clicked.connect(lambda: self._move(-1))
        btn_down = QPushButton("Runter")
        btn_down.clicked.connect(lambda: self._move(1))
        # FM-46: Vorschlag fuer die Spalte „Weiß-Segment“ aus der Reihenfolge.
        self._btn_vorschlag = QPushButton("Vorschlag aus Reihenfolge")
        self._btn_vorschlag.setToolTip(
            "Füllt die Spalte „Weiß-Segment“ für die Dimmer — nur, wenn die "
            "Kanalreihenfolge es eindeutig hergibt (z. B. Dimmer direkt vor "
            "seinem Weiß). Bitte am Gerät oder im Handbuch prüfen.")
        self._btn_vorschlag.clicked.connect(self._on_vorschlag)
        #: UI-74: die Kanal-Knoepfe — im Ansehen-Modus gesperrt.
        self._kanal_knoepfe = (btn_add, btn_del, btn_up, btn_down, self._btn_vorschlag)
        for b in self._kanal_knoepfe:
            btn_row.addWidget(b)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

    def nur_ansehen(self) -> None:
        """UI-74: Kanal-Knoepfe sperren (Profil wird nur angesehen).
        UI-102: dazu Mode-Name, Geometrie und Tabelle sichtbar
        schreibgeschuetzt."""
        self._gesperrt = True
        for b in self._kanal_knoepfe:
            b.setEnabled(False)
        for w in (self._edit_name, self._spin_grid_rows, self._spin_grid_cols,
                  self._spin_white_rows, self._spin_white_cols):
            nur_ansehen_markieren(w)
        self._tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tbl.setProperty(NUR_ANSEHEN_EIGENSCHAFT, True)
        self._tbl.style().unpolish(self._tbl)
        self._tbl.style().polish(self._tbl)
        self._zellen_sperren()

    def ist_nur_ansehen(self) -> bool:
        return self._gesperrt

    def _zellen_sperren(self) -> None:
        """UI-102: Auswahlzellen (Attribut, Weiß-Segment) und Textzellen
        sperren. FM-83: die Auswahlzellen sind gezeichnet — gesperrt heisst
        ohne ``ItemIsEditable`` (grau, klappt nicht auf); die Stilvorlage
        bekommt die Ansehen-Optik."""
        if not self._gesperrt:
            return
        if not self._auswahl.vorlage.property(NUR_ANSEHEN_EIGENSCHAFT):
            nur_ansehen_markieren(self._auswahl.vorlage)
        for r in range(self._tbl.rowCount()):
            for c in range(self._tbl.columnCount()):
                it = self._tbl.item(r, c)
                if it is not None:
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)

    @staticmethod
    def _geo_spin(tooltip: str) -> QSpinBox:
        sp = QSpinBox()
        sp.setRange(0, GEO_MAX)
        sp.setToolTip(tooltip)
        return sp

    def set_geometry(self, grid: tuple = (0, 0), weiss: tuple = (0, 0)) -> None:
        """Traegt ein Paar ``(rows, cols)`` je Raster in die Eingaben.

        Geklemmt wird NICHT hier, sondern von den Spinboxen selbst
        (``setRange(0, GEO_MAX)``) — eine zweite Klemmformel waere genau die
        Drift-Quelle, gegen die `pixel_order.js` angetreten ist.
        """
        for spin, wert in ((self._spin_grid_rows, grid[0]),
                           (self._spin_grid_cols, grid[1]),
                           (self._spin_white_rows, weiss[0]),
                           (self._spin_white_cols, weiss[1])):
            spin.setValue(int(wert or 0))

    def get_geometry(self) -> tuple[tuple[int, int], tuple[int, int]]:
        """``((grid_rows, grid_cols), (white_rows, white_cols))``."""
        return ((self._spin_grid_rows.value(), self._spin_grid_cols.value()),
                (self._spin_white_rows.value(), self._spin_white_cols.value()))

    def _on_name_changed(self):
        self.mode_name = self._edit_name.text().strip() or "Default"

    def _add_channel(self):
        self._sync_from_table()   # Live-Edits sichern (Tabelle<->channels aligned)
        self.channels.append({
            "name": f"Kanal {len(self.channels) + 1}",
            "attribute": "raw",
            "default": 0,
            "highlight": 255,
        })
        self._rebuild_rows()

    def _del_channel(self):
        # WICHTIG: Tabelle ZUERST zuruecksynchronisieren (Alignment Tabelle<->channels
        # gilt noch), DANN loeschen, DANN NUR neu bauen. Frueher lief _refresh() ->
        # _sync_from_table() NACH dem del: die um eins verschobene, stale Tabelle wurde
        # per Index in die bereits verkuerzte channels-Liste geschrieben -> Name/Default/
        # Highlight des Folge-Channels korrumpiert.
        self._sync_from_table()
        rows = sorted({i.row() for i in self._tbl.selectedIndexes()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self.channels):
                del self.channels[r]
        self._ziele.nachziehen(self.channels)
        self._rebuild_rows()

    def _move(self, dir: int):
        rows = sorted({i.row() for i in self._tbl.selectedIndexes()})
        if not rows:
            return
        r = rows[0]
        nr = r + dir
        if 0 <= nr < len(self.channels):
            # Edits VOR dem Tausch sichern (sonst wird nur `attribute` getauscht,
            # Name/Default/Highlight aber aus der stale Tabelle rueckgesynct).
            self._sync_from_table()
            self.channels[r], self.channels[nr] = self.channels[nr], self.channels[r]
            self._ziele.nachziehen(self.channels)
            self._rebuild_rows()
            self._tbl.selectRow(nr)

    def _refresh(self):
        # Live-Edits zuruecklesen (Alignment vorausgesetzt), dann Tabelle neu bauen.
        self._sync_from_table()
        self._rebuild_rows()

    # ── FM-83: Auswahlzellen (Attribut, Weiß-Segment) ───────────────────
    #
    # ★ Gezeichnet statt Zellen-Widget (``auswahl_zellen.py``): die Zelle
    #   traegt den Text, der Delegate zeichnet sie als Auswahlliste und
    #   oeffnet erst beim Klick EINE Kombi. Wer von aussen (Tests, Doku-
    #   Bilder) eine Auswahl liest oder setzt, nimmt die Methoden hier —
    #   ``cellWidget`` ist an diesen Zellen leer.
    @staticmethod
    def _auswahl_item(text: str) -> QTableWidgetItem:
        it = QTableWidgetItem(text)
        it.setData(AUSWAHL_ROLLE, True)
        return it

    def auswahl_eintraege(self, row: int, col: int) -> list[str] | None:
        """Eintraege der Auswahlzelle ``(row, col)``; ``None``, wenn die
        Zelle keine Auswahl ist (Weiß-Segment an einem Nicht-Dimmer)."""
        if not 0 <= row < len(self.channels):
            return None
        ch = self.channels[row]
        if col == ATTR_COL:
            attr = str(ch.get("attribute", "raw") or "raw")
            # Ein Attribut ausserhalb der Liste (z. B. aus einem Import)
            # bleibt sichtbar und waehlbar, statt still als „intensity“ zu
            # erscheinen (so zeigte es die alte Kombi).
            return list(CHANNEL_ATTRS) + ([] if attr in CHANNEL_ATTRS else [attr])
        if col == SEGMENT_COL and ist_dimmer(ch.get("attribute")):
            n_weiss = sum(1 for c in self.channels
                          if (c.get("attribute") or "").lower() == "color_w")
            return segment_auswahl(n_weiss, ch.get("segment"))
        return None

    def auswahl_gewaehlt(self, row: int, col: int, index: int, text: str) -> None:
        """Der Mensch hat in der Auswahlzelle gewaehlt (Delegate oder
        :meth:`zelle_waehlen`)."""
        if col == ATTR_COL:
            self._set_attr(row, text)
        elif col == SEGMENT_COL:
            self._set_segment(row, index)

    def zelle_text(self, row: int, col: int) -> str:
        """Was die Zelle zeigt (bei Auswahlzellen der gewaehlte Eintrag)."""
        it = self._tbl.item(row, col)
        return it.text() if it is not None else ""

    def zelle_waehlen(self, row: int, col: int, wert: int | str) -> None:
        """Eintrag einer Auswahlzelle waehlen wie per Klick — ``wert`` als
        Position oder Text. Gesperrte Zellen (Ansehen) bleiben unveraendert."""
        eintraege = self.auswahl_eintraege(row, col)
        it = self._tbl.item(row, col)
        if not eintraege or it is None \
                or not it.flags() & Qt.ItemFlag.ItemIsEditable:
            return
        index = wert if isinstance(wert, int) else eintraege.index(wert)
        if not 0 <= index < len(eintraege) or eintraege[index] == it.text():
            return
        self.auswahl_gewaehlt(row, col, index, eintraege[index])

    def _rebuild_rows(self):
        self._tbl.blockSignals(True)
        self._tbl.setRowCount(len(self.channels))
        for i, ch in enumerate(self.channels):
            # Channel #
            it_num = QTableWidgetItem(str(i + 1))
            it_num.setFlags(it_num.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self._tbl.setItem(i, 0, it_num)
            # Name
            self._tbl.setItem(i, 1, QTableWidgetItem(ch["name"]))
            # Attribut: gezeichnete Auswahlzelle (FM-83, kein Zellen-Widget)
            self._tbl.setItem(i, ATTR_COL, self._auswahl_item(
                str(ch.get("attribute", "raw") or "raw")))
            # Default
            self._tbl.setItem(i, 3, QTableWidgetItem(str(ch.get("default", 0))))
            # Highlight
            self._tbl.setItem(i, 4, QTableWidgetItem(str(ch.get("highlight", 255))))
        self._tbl.blockSignals(False)
        self._refresh_segment_cells()
        self.kanaele_geaendert.emit()

    # ── FM-46: Spalte „Weiß-Segment“ ─────────────────────────────────────
    #
    # ★ Nur fuer Dimmer-Kanaele editierbar: die Zuordnung sagt „dieser Dimmer
    #   dimmt Weiss-Segment n", und gelesen wird sie ausschliesslich fuer
    #   Dimmer-Attribute (``channels_for_axis``). An jedem anderen Kanal waere
    #   ein Wert eine Angabe ohne Wirkung — darum dort leer und grau.
    # ★ Diese Zellen werden getrennt von `_rebuild_rows` erneuert: ein
    #   Attributwechsel aendert die Segmentzahl (neues `color_w`) und ob die
    #   Zeile ein Dimmer ist. `_rebuild_rows` von dort aus zu rufen, baute die
    #   ganze Tabelle neu, waehrend die Attribut-Auswahl gerade ihren Wert
    #   uebergibt (frueher: ersetzte die Combo, deren Signal gerade lief).
    def _refresh_segment_cells(self):
        n_weiss = sum(1 for c in self.channels
                      if (c.get("attribute") or "").lower() == "color_w")
        for i, ch in enumerate(self.channels):
            if i >= self._tbl.rowCount():
                break
            if ist_dimmer(ch.get("attribute")):
                seg = ch.get("segment")
                eintraege = segment_auswahl(n_weiss, seg)
                k = seg + 1 if isinstance(seg, int) and seg >= 0 else 0
                it = self._auswahl_item(eintraege[k] if k < len(eintraege)
                                        else KEIN_SEGMENT)
                it.setToolTip(SEGMENT_TIPP)
                self._tbl.setItem(i, SEGMENT_COL, it)
            else:
                it = QTableWidgetItem("")
                it.setFlags(Qt.ItemFlag.NoItemFlags)
                it.setBackground(leerzelle_hintergrund())
                self._tbl.setItem(i, SEGMENT_COL, it)
        self._zellen_sperren()
        self._update_segment_hinweis()

    def _set_segment(self, row: int, combo_index: int):
        if 0 <= row < len(self.channels):
            self.channels[row]["segment"] = (combo_index - 1
                                             if combo_index > 0 else None)
            self._ziele.setzen(self.channels, self.channels[row])
            it = self._tbl.item(row, SEGMENT_COL)
            eintraege = self.auswahl_eintraege(row, SEGMENT_COL) or []
            if it is not None and 0 <= combo_index < len(eintraege):
                it.setText(eintraege[combo_index])
            self._update_segment_hinweis()

    def _update_segment_hinweis(self):
        # FM-46: das Fehlen der Zuordnung ODER ihre Probleme (doppelt
        # vergeben, Segment gibt es nicht, Dimmer ohne Segment).
        text = hinweis_fuer(self.channels)
        self._lbl_segment_hinweis.setText(text)
        self._lbl_segment_hinweis.setHidden(not text)

    def segment_hinweis_text(self) -> str:
        return "" if self._lbl_segment_hinweis.isHidden() \
            else self._lbl_segment_hinweis.text()

    def segment_hinweis_sichtbar(self) -> bool:
        """Zeigt der Tab den FM-46-Hinweis (unabhaengig davon, ob das Fenster
        gerade auf dem Bildschirm ist)?"""
        return not self._lbl_segment_hinweis.isHidden()

    def vorschlag_uebernehmen(self, ueberschreiben: bool | None = None) -> bool | None:
        """Traegt den Vorschlag aus der Kanalreihenfolge ein. ``False``, wenn
        die Reihenfolge keinen EINDEUTIGEN Vorschlag hergibt — dann bleibt
        alles, wie es ist (nie raten).

        FM-46 (Review): eine abweichende HANDzuordnung wird nicht stumm
        ueberschrieben. ``ueberschreiben=None`` fragt nach (Ja = alles
        uebernehmen, Nein = nur leere Zellen fuellen, Abbrechen = nichts);
        ``True``/``False`` beantworten die Frage vorab. Rueckgabe ``None``
        = abgebrochen."""
        self._sync_from_table()
        vorschlag = vorschlag_dimmer_segmente(self.channels)
        if not vorschlag:
            return False
        abweichend = vorschlag_abweichungen(self.channels, vorschlag)
        if abweichend and ueberschreiben is None:
            ueberschreiben = frage_vorschlag_ueberschreiben(self, abweichend)
            if ueberschreiben is None:
                return None              # abgebrochen: nichts geaendert
        for idx, seg in vorschlag.items():
            if idx in abweichend and not ueberschreiben:
                continue
            self.channels[idx]["segment"] = seg
            self._ziele.setzen(self.channels, self.channels[idx])
        self._refresh_segment_cells()
        return True

    def _on_vorschlag(self):
        if self.vorschlag_uebernehmen() is False:
            QMessageBox.information(
                self, "Weiß-Segment",
                "Aus der Kanalreihenfolge ergibt sich kein eindeutiger "
                "Vorschlag. Bitte im Handbuch nachsehen, welcher Dimmer "
                "welches Weiß-Segment dimmt, und die Spalte „Weiß-Segment“ "
                "von Hand ausfüllen.")

    def _set_attr(self, row: int, value: str):
        if 0 <= row < len(self.channels):
            self.channels[row]["attribute"] = value
            it = self._tbl.item(row, ATTR_COL)
            if it is not None and it.text() != value:
                it.setText(value)
            # FM-46: eine Zuordnung gibt es nur an einem Dimmer.
            if not ist_dimmer(value):
                self.channels[row]["segment"] = None
                self._ziele.vergessen(self.channels[row])
            # ... und wird ein Weiss-Kanal zu etwas anderem (oder umgekehrt),
            # verschieben sich die Segmentnummern der uebrigen.
            self._ziele.nachziehen(self.channels)
            self._refresh_segment_cells()
            self.kanaele_geaendert.emit()

    def _sync_from_table(self):
        """Liest Texteingaben (Name, Default, Highlight) aus der Tabelle zurueck."""
        for i in range(min(self._tbl.rowCount(), len(self.channels))):
            ch = self.channels[i]
            name_item = self._tbl.item(i, 1)
            if name_item:
                ch["name"] = name_item.text() or ch.get("name", f"Kanal {i+1}")
            try:
                if self._tbl.item(i, 3):
                    ch["default"] = max(0, min(255, int(self._tbl.item(i, 3).text())))
            except (ValueError, AttributeError):
                pass
            try:
                if self._tbl.item(i, 4):
                    ch["highlight"] = max(0, min(255, int(self._tbl.item(i, 4).text())))
            except (ValueError, AttributeError):
                pass

    def load_mode_data(self, name: str, channels: list[dict], description: str = ""):
        # FM-23: die Rasterform steht bewusst NICHT hier — sie kommt ueber den
        # Konstruktor (`_add_mode` reicht sie dorthin) bzw. ueber
        # `set_geometry`. Sie hier ein zweites Mal zu setzen waere dieselbe
        # Zuweisung an zwei Stellen, und die zweite haette keinen Aufrufer, der
        # sie von der ersten unterscheidet. Wer diesen Tab je auf einen ANDEREN
        # Modus umhaengt, muss `set_geometry` mit aufrufen.
        self.mode_name = name
        self.description = description
        self._edit_name.setText(name)
        self.channels = [dict(c) for c in channels]
        self._ziele.merken(self.channels)
        # NUR neu bauen, NICHT syncen: channels sind frisch gesetzt, die Tabelle
        # zeigt noch den ALTEN Mode -> ein Sync wuerde alte Tabellenzeilen per Index
        # in die neuen channels schreiben (Korruption beim Mode-Wechsel).
        self._rebuild_rows()

    def get_data(self) -> tuple[str, list[dict], str, tuple, tuple]:
        self._sync_from_table()
        grid, weiss = self.get_geometry()
        return self.mode_name, list(self.channels), self.description, grid, weiss


class FixtureEditorDialog(QDialog):
    """Erstellt ein neues Fixture-Profil mit Modes/Channels in der DB."""

    def __init__(self, parent=None, fixture_id: int | None = None, *,
                 nur_ansehen: bool = False, als_kopie: bool = False):
        super().__init__(parent)
        self.setWindowTitle(TITEL)
        # FM-74: kleines Mindestmass — der Inhalt liegt in einem Rollbereich,
        # die Startgroesse setzt `showEvent` aus dem Bedarf des Inhalts.
        self.setMinimumSize(560, 400)
        self._fixture_id = fixture_id   # None = neu, sonst bearbeiten
        # UI-74: mitgelieferte Profile (builtin/lightos) werden NICHT an Ort
        # und Stelle bearbeitet — die naechste Bibliotheks-Aktualisierung
        # ueberschriebe die Aenderung. Sie lassen sich ansehen (Speichern
        # gesperrt) oder als eigenes Profil kopieren (gleicher Inhalt, neues
        # Profil mit source="user"). Eigene Profile und QLC+-Importe sind
        # direkt bearbeitbar (``profil_bearbeitbar``).
        self._nur_ansehen = bool(nur_ansehen)
        self._als_kopie = bool(als_kopie)
        #: UI-74: ``source`` des geladenen Profils (None = neues Profil).
        self._source_geladen: str | None = None
        #: UI-74 (Review): Original einer Kopie — Herkunft (Lizenz), Notizen
        #: und 3D-Modell reisen beim Speichern mit.
        self._kopie_von: int | None = None
        #: (Hersteller, Modell) wie geladen — fuer die Patch-Folgen beim Speichern.
        self._name_geladen: tuple[str, str] | None = None
        # ★ FM-36: das Ergebnisfeld existiert ab hier — vorher legte es
        # ausschliesslich `_save()` an, und jeder Zugriff nach einem
        # ABGEBROCHENEN Dialog warf einen AttributeError statt None zu geben.
        # BEIDE Namen, weil dieselbe Frage sonst zwei Antworten haette
        # (Hausregel 6): `saved_id` ist die Auskunft, die der Schwesterdialog
        # FixtureGeneratorDialog gibt und die `patch_view` liest; `_saved_id`
        # ist der eingefuehrte Name, an dem 16 bestehende Tests haengen.
        # Sie werden hier gemeinsam belegt und in `_save` gemeinsam gesetzt.
        self._saved_id: int | None = None
        self.saved_id: int | None = None
        self._setup_ui()
        # FM-63: Stand direkt nach dem Laden — `_save` setzt die Bearbeitet-
        # Marke nur, wenn sich daran wirklich etwas geaendert hat.
        self._geladener_stand: str | None = None
        if self._fixture_id is not None:
            self._load_existing()
            # FM-63: VOR der Kopie-Umbenennung — der Stand ist der des
            # geladenen Profils, nicht der des umbenannten Dialogs.
            self._geladener_stand = self._editor_stand()
            if self._als_kopie:
                # Die Kopie ist ein NEUES Profil: ohne ID speichert `_save`
                # ein eigenes daneben. Der Modellname bekommt einen Zusatz,
                # sonst stuende dasselbe Geraet zweimal in der Bibliothek
                # (FM-43: mehrdeutige Aufloesung beim Laden einer Show).
                self._kopie_von = self._fixture_id
                self._fixture_id = None
                self._name_geladen = None
                self._edit_name.setText(f"{self._edit_name.text()} (eigen)")
                self.setWindowTitle(f"{TITEL} — Kopie als eigenes Profil")
            else:
                # UI-74 (Review): der Editor prueft die Quelle SELBST — ein
                # Aufrufer ohne Flag ueberschrieb sonst ein mitgeliefertes
                # Profil, das die naechste Aktualisierung still zuruecksetzt.
                from src.ui.widgets.profil_auswahl_dialog import profil_bearbeitbar
                if (self._source_geladen is not None
                        and not profil_bearbeitbar(self._source_geladen)):
                    self._nur_ansehen = True
                if self._nur_ansehen:
                    self._sperren_zum_ansehen()
        else:
            # Mit einem Default-Mode starten
            self._add_mode(name="Default")

    def _sperren_zum_ansehen(self) -> None:
        """UI-74: Ansehen-Modus — Speichern, Import und alle Knoepfe, die Modi
        oder Kanaele aendern, sind gesperrt. Export bleibt offen."""
        self.setWindowTitle(f"{TITEL} — nur ansehen (mitgeliefertes Profil)")
        # UI-102: der Hinweis steht IM Dialog, nicht nur im Fenstertitel;
        # die Felder sind sichtbar schreibgeschuetzt.
        self._lbl_nur_ansehen.setHidden(False)
        self.setStyleSheet(NUR_ANSEHEN_STIL)
        for w in (self._cb_manufacturer, self._edit_name, self._edit_short,
                  self._cb_type, self._spin_power,
                  self._abstrahlwinkel.spin_eng, self._abstrahlwinkel.spin_weit,
                  self._abstrahlwinkel.cb_zoom_umgekehrt):
            nur_ansehen_markieren(w)
        self._btn_cancel.setText("Schließen")
        self._btn_save.setEnabled(False)
        self._btn_save.setToolTip(
            "Mitgelieferte Profile werden nicht überschrieben — "
            "„Als eigenes Profil kopieren“ nutzen.")
        for b in (self._btn_lightos_import, self._btn_add_mode,
                  self._btn_rename_mode, self._btn_del_mode):
            b.setEnabled(False)
        for i in range(self._tabs.count()):
            self._tabs.widget(i).nur_ansehen()

    def _setup_ui(self):
        # FM-74: Kopf und Modi liegen in einem Rollbereich (`root` = Layout
        # des Inhalts); Import/Export und Speichern bleiben darunter stehen.
        aussen = QVBoxLayout(self)
        # UI-102: Hinweis im Ansehen-Modus — ueber dem Rollbereich, damit er
        # beim Blaettern stehen bleibt. Stil wie der FM-46-Hinweis.
        self._lbl_nur_ansehen = QLabel(NUR_ANSEHEN_HINWEIS)
        self._lbl_nur_ansehen.setWordWrap(True)
        self._lbl_nur_ansehen.setStyleSheet("color: #d08a00; padding: 2px 0 4px 0;")
        self._lbl_nur_ansehen.setHidden(True)
        aussen.addWidget(self._lbl_nur_ansehen)
        inhalt = QWidget()
        root = QVBoxLayout(inhalt)
        root.setContentsMargins(0, 0, 0, 0)
        aussen.addWidget(InhaltsRollbereich(inhalt), 1)

        # Header form
        form = QFormLayout()
        self._cb_manufacturer = QComboBox()
        self._cb_manufacturer.setEditable(True)
        self._refresh_manufacturers()
        form.addRow("Hersteller:", self._cb_manufacturer)

        self._edit_name = QLineEdit(PLATZHALTER_MODELL)
        form.addRow("Modell:", self._edit_name)

        self._edit_short = QLineEdit("")
        self._edit_short.setMaxLength(20)
        form.addRow("Kurzname:", self._edit_short)

        self._cb_type = QComboBox()
        for t in FIXTURE_TYPES:
            self._cb_type.addItem(t)
        form.addRow("Typ:", self._cb_type)

        self._spin_power = QSpinBox()
        self._spin_power.setRange(0, 5000)
        self._spin_power.setSuffix(" W")
        form.addRow("Leistung:", self._spin_power)

        # FM-64: Abstrahlwinkel (fest bzw. eng..weit bei Zoom) — nutzt der
        # 3D-Visualizer fuer die Kegelbreite.
        from src.ui.widgets.abstrahlwinkel_feld import AbstrahlwinkelFeld
        self._abstrahlwinkel = AbstrahlwinkelFeld()
        form.addRow("Abstrahlwinkel:", self._abstrahlwinkel)

        root.addLayout(form)

        # FM-64 (Teil 2): kleine 3D-Vorschau mit Lichtkegel. Laedt QtWebEngine
        # erst beim Klick auf „Vorschau zeigen“ (das Oeffnen bleibt schnell),
        # ``done`` baut sie wieder ab.
        from src.ui.widgets.fixture_vorschau_3d import FixtureVorschau3D
        #: 3D-Modell-Override des geladenen Profils (der Editor zeigt es nicht).
        self._viz_model_geladen = ""
        self._vorschau = FixtureVorschau3D(self._vorschau_daten)
        root.addWidget(self._vorschau)
        self._abstrahlwinkel.geaendert.connect(self._vorschau.aktualisieren)
        self._cb_type.currentTextChanged.connect(
            lambda *_: self._vorschau.aktualisieren())

        # Modes tabs
        modes_box = QGroupBox("Modi && Kanäle")
        mb_layout = QVBoxLayout(modes_box)

        self._tabs = QTabWidget()
        mb_layout.addWidget(self._tabs)
        # FM-64: Gobo-Liste/3D-Modell der Vorschau folgen dem gezeigten Modus.
        self._tabs.currentChanged.connect(lambda *_: self._vorschau.aktualisieren())

        mode_btn_row = QHBoxLayout()
        self._btn_add_mode = QPushButton("+ Modus")
        self._btn_add_mode.clicked.connect(lambda: self._add_mode())
        self._btn_rename_mode = QPushButton("Modus umbenennen")
        self._btn_rename_mode.clicked.connect(self._rename_mode)
        self._btn_del_mode = QPushButton("- Modus")
        self._btn_del_mode.clicked.connect(self._del_mode)
        mode_btn_row.addWidget(self._btn_add_mode)
        mode_btn_row.addWidget(self._btn_rename_mode)
        mode_btn_row.addWidget(self._btn_del_mode)
        mode_btn_row.addStretch(1)
        mb_layout.addLayout(mode_btn_row)

        root.addWidget(modes_box, 1)

        # FM-56: eigenes Profil im eigenen Format (LightOS-Profil, JSON) —
        # Austausch zwischen Rechnern, Grundlage der Geraete-Bibliothek.
        lightos_row = QHBoxLayout()
        self._btn_lightos_import = btn_lightos_import = QPushButton(
            "LightOS-Profil importieren…")
        btn_lightos_import.setToolTip(
            "Eine LightOS-Profil-Datei (.json) als eigenes Profil anlegen")
        btn_lightos_import.clicked.connect(lambda: self._lightos_import())
        btn_lightos_export = QPushButton("Als LightOS-Profil exportieren…")
        btn_lightos_export.setToolTip(
            "Den Inhalt dieses Editors als LightOS-Profil-Datei (.json) speichern")
        btn_lightos_export.clicked.connect(lambda: self._lightos_export())
        lightos_row.addWidget(btn_lightos_import)
        lightos_row.addWidget(btn_lightos_export)
        lightos_row.addStretch(1)
        aussen.addLayout(lightos_row)

        # Save/Cancel
        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btn_box.accepted.connect(self._save)
        btn_box.rejected.connect(self.reject)
        self._btn_save = btn_box.button(QDialogButtonBox.StandardButton.Save)
        self._btn_cancel = btn_box.button(QDialogButtonBox.StandardButton.Cancel)
        aussen.addWidget(btn_box)

    # ── FM-64 (Teil 2): 3D-Vorschau ──────────────────────────────────────
    def _vorschau_daten(self):
        """Was die 3D-Vorschau zeigt: Typ, Winkel und der gezeigte Modus."""
        from src.ui.widgets.fixture_vorschau_3d import (
            VorschauDaten, kanaele_aus_dicts)
        tab = self._tabs.currentWidget() if hasattr(self, "_tabs") else None
        kanaele = list(getattr(tab, "channels", None) or [])
        return VorschauDaten(
            typ=self._cb_type.currentText(),
            viz_model=getattr(self, "_viz_model_geladen", "") or "",
            attribute=[(c.get("attribute", "") or "") for c in kanaele
                       if isinstance(c, dict)],
            kanaele=kanaele_aus_dicts(kanaele),
            abstrahlwinkel=self._abstrahlwinkel.werte(),
            zoom_umgekehrt=self._abstrahlwinkel.zoom_umgekehrt())

    def done(self, r):
        # FM-64: WebEngine der Vorschau abbauen — Speichern, Abbrechen und
        # Fenster-X laufen alle hier durch.
        vorschau = getattr(self, "_vorschau", None)
        if vorschau is not None:
            vorschau.abbauen()
        super().done(r)

    def showEvent(self, e):
        # FM-74: Startgroesse aus dem Bedarf des Inhalts, begrenzt auf den
        # Bildschirm — erst hier, weil erst jetzt das Profil geladen ist.
        beim_ersten_zeigen_anpassen(self, wunsch=QSize(760, 0),
                                    zugabe=QSize(0, 90))
        super().showEvent(e)

    # ── FM-30: `Return` speichert nicht mehr das ganze Profil ────────────
    #
    # `QDialogButtonBox` macht den ersten Knopf mit AcceptRole zum
    # Standardknopf des Dialogs. Ein `Return` in IRGENDEINEM Feld loeste
    # damit `_save()` aus: gemessen genuegte eine getippte Rasterzahl plus
    # Return, um ein halb eingegebenes Profil kommentarlos in der
    # Bibliothek anzulegen und den Dialog zu schliessen — ohne Warnung.
    #
    # ★ Warum NICHT der naheliegende `setAutoDefault(False)` /
    #   `setDefault(False)` am Speichern-Knopf: nachgemessen wirkungslos.
    #   Im Konstruktor gesetzt halten sie bis zum `show()` — danach steht
    #   der Knopf wieder auf Standard (`vor show: []`, `nach show:
    #   ['Save']`), weil `QDialogButtonBox` seinen ersten Accept-Knopf
    #   erneut zum Standard macht, sobald KEIN Knopf des Dialogs
    #   `isDefault()` ist; `autoDefault` fragt es dabei gar nicht. Auch
    #   danach gesetzt haelt es nicht: der naechste Klick auf einen anderen
    #   Knopf des Dialogs bringt den Standard zurueck (im Fixture-Editor an
    #   "+ Channel" gemessen). Die Knopf-Eigenschaft ist also kein Halt.
    #
    # ★ Der Halt liegt deshalb eine Ebene tiefer und haengt an keiner
    #   Qt-Interna: `QDialog::keyPressEvent` klickt den Standardknopf —
    #   und bekommt das Return hier gar nicht mehr zu sehen.
    #
    # Was ABSICHTLICH weiter geht: der Mausklick auf "Speichern" (der
    # eigentliche Bedienweg), `Escape` (eigener Zweig in
    # `QDialog::keyPressEvent`, laeuft ueber `super()`), Return in einem
    # Zellen-Editor der Kanaltabelle (der Delegate verbraucht die Taste
    # selbst) und Return auf einem FOKUSSIERTEN Knopf (`QPushButton`
    # behandelt die Taste selbst, sie erreicht den Dialog nicht).
    # Nachgemessen in tests/test_fixture_dialoge_return_speichert_nicht.py.
    def keyPressEvent(self, e):
        # ★ Die Bedingung bildet die von ``QDialog::keyPressEvent`` NACH, statt
        # sie zu raten — sonst haelt sie genau die Faelle nicht auf, die Qt
        # trotzdem weiterleitet. Qt fragt:
        #     !e->modifiers() || (e->modifiers() & Qt::KeypadModifier
        #                         && e->key() == Qt::Key_Enter)
        #
        # Die erste Fassung verglich `e.modifiers() in (NoModifier,
        # KeypadModifier)` — also das Flag-Objekt per GLEICHHEIT. Ein
        # Ziffernblock-Enter, bei dem Qt neben `KeypadModifier` noch ein
        # weiteres Flag meldet, faellt dort durch, landet in `super()` und
        # klickt den Standardknopf: der Fehler waere zurueck. Gefunden in der
        # Gegenpruefung.
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            mods = e.modifiers()
            if (not mods
                    or (bool(mods & Qt.KeyboardModifier.KeypadModifier)
                        and e.key() == Qt.Key.Key_Enter)):
                e.accept()
                return
        super().keyPressEvent(e)

    # ── FM-56: LightOS-Profil (JSON) ─────────────────────────────────────

    def _lightos_daten(self) -> dict:
        """Editor-Inhalt als LightOS-Profil. Ist ein Profil geladen, kommen
        Herkunft (Review FM-56: eine QLC+-Vorlage bleibt Apache-2.0), Notizen,
        3D-Modell und Herstellerkuerzel aus der DB — der Editor zeigt sie
        nicht, verlieren darf der Export sie trotzdem nicht. Wirft
        ``ProfilFehler``, wenn sich die Herkunft nicht belegen laesst."""
        from src.core.database import bibliothek_format as BF
        modi = []
        for i in range(self._tabs.count()):
            modi.append(self._tabs.widget(i).get_data())
        hersteller = self._cb_manufacturer.currentText()
        extra: dict = {}
        with Session(engine()) as s:
            mfr = s.execute(select(Manufacturer).where(
                Manufacturer.name == hersteller.strip())).scalar_one_or_none()
            if mfr is not None and mfr.short_name:
                extra["hersteller_kurz"] = mfr.short_name
            # UI-74 (Review): auch die noch ungespeicherte Kopie traegt die
            # Herkunft ihres Originals (eine QLC+-Vorlage bleibt Apache-2.0).
            quelle_id = (self._fixture_id if self._fixture_id is not None
                         else self._kopie_von)
            if quelle_id is not None:
                prof = BF._profil_laden(s, quelle_id)
                if prof is not None:
                    extra["herkunft"] = BF.herkunft_fuer(prof)
                    extra["notizen"] = prof.notes or ""
                    extra["viz_model"] = prof.viz_model or ""
        return BF.daten_aus_feldern(
            hersteller=hersteller,
            modell=self._edit_name.text(), kurzname=self._edit_short.text(),
            typ=self._cb_type.currentText(), leistung_w=self._spin_power.value(),
            modi=modi, abstrahlwinkel=self._abstrahlwinkel.werte(),
            zoom_umgekehrt=self._abstrahlwinkel.zoom_umgekehrt(), **extra)

    def _hat_inhalt(self) -> bool:
        """Steht im Editor etwas, das ein Import verwerfen wuerde?"""
        if self._fixture_id is not None:
            return False                   # gespeichertes Profil: nichts geht verloren
        name = self._edit_name.text().strip()
        if name and name != PLATZHALTER_MODELL:
            return True
        return any(self._tabs.widget(i).get_data()[1] for i in range(self._tabs.count()))

    def _lightos_export(self, pfad: str | None = None) -> str | None:
        """Editor-Inhalt als LightOS-Profil schreiben. ``pfad`` (Tests) spart
        den Dateidialog. Gibt den Pfad zurueck oder None."""
        from src.core.database import bibliothek_format as BF
        beanstandung = kopf_beanstandung(self._cb_manufacturer.currentText().strip(),
                                         self._edit_name.text().strip())
        if beanstandung:
            QMessageBox.warning(self, "LightOS-Profil", beanstandung)
            return None
        try:
            daten = self._lightos_daten()
        except BF.ProfilFehler as e:
            QMessageBox.warning(self, "LightOS-Profil",
                                "Export abgebrochen:\n\n" + "\n".join(e.befunde[:15]))
            return None
        if pfad is None:
            from PySide6.QtWidgets import QFileDialog
            vorschlag = BF.dateiname(daten["hersteller"], daten["modell"]).split("/")[-1]
            pfad, _ = QFileDialog.getSaveFileName(
                self, "Als LightOS-Profil exportieren", vorschlag,
                "LightOS-Profil (*.json)")
            if not pfad:
                return None
        try:
            BF.schreibe(daten, pfad)
        except BF.ProfilFehler as e:
            QMessageBox.warning(self, "LightOS-Profil",
                                "Das Profil ist so noch nicht gueltig:\n\n"
                                + "\n".join(e.befunde[:15]))
            return None
        except OSError as e:
            QMessageBox.warning(self, "LightOS-Profil", f"Schreiben fehlgeschlagen: {e}")
            return None
        return pfad

    def _lightos_import(self, pfad: str | None = None) -> int | None:
        """LightOS-Profil-Datei als eigenes Profil anlegen und den Dialog
        schliessen (wie Speichern: ``saved_id`` traegt die neue ID)."""
        from src.core.database import bibliothek_format as BF
        if self._nur_ansehen:
            return None            # UI-74: zweiter Riegel neben dem Knopf
        if self._hat_inhalt():
            antwort = QMessageBox.question(
                self, "LightOS-Profil importieren",
                "Der Import legt das Profil aus der Datei an und schliesst den "
                "Editor. Was hier eingetragen und nicht gespeichert ist, geht "
                "verloren.\n\nTrotzdem importieren?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if antwort != QMessageBox.StandardButton.Yes:
                return None
        if pfad is None:
            from PySide6.QtWidgets import QFileDialog
            pfad, _ = QFileDialog.getOpenFileName(
                self, "LightOS-Profil importieren", "", "LightOS-Profil (*.json)")
            if not pfad:
                return None
        try:
            pid = BF.importiere(pfad, engine=engine())
        except BF.ProfilFehler as e:
            QMessageBox.warning(self, "LightOS-Profil",
                                "Die Datei ist kein gueltiges LightOS-Profil:\n\n"
                                + "\n".join(e.befunde[:15]))
            return None
        except ValueError as e:
            QMessageBox.warning(self, "LightOS-Profil", str(e))
            return None
        self._saved_id = self.saved_id = pid
        try:
            daten = BF.lade_datei(pfad)
            was = f"„{daten['hersteller']} / {daten['modell']}“"
        except BF.ProfilFehler:
            was = "Das Profil"
        QMessageBox.information(self, "LightOS-Profil",
                                f"{was} ist als eigenes Profil angelegt (ID {pid}).")
        self.accept()
        return pid

    def _refresh_manufacturers(self):
        with Session(engine()) as s:
            mfrs = s.execute(select(Manufacturer).order_by(Manufacturer.name)).scalars().all()
            self._cb_manufacturer.clear()
            for m in mfrs:
                self._cb_manufacturer.addItem(m.name)

    def _add_mode(self, name: str | None = None, channels: list[dict] | None = None,
                  description: str = "", grid: tuple = (0, 0), weiss: tuple = (0, 0)):
        if name is None:
            existing = [self._tabs.tabText(i) for i in range(self._tabs.count())]
            i = 1
            while f"Modus {i}" in existing:
                i += 1
            name = f"Modus {i}"
        tab = _ModeTab(name, description=description, grid=grid, weiss=weiss)
        if channels:
            tab.load_mode_data(name, channels, description=description)
        # FM-64 (Review): Kanal-Aenderungen erreichen die 3D-Vorschau.
        vorschau = getattr(self, "_vorschau", None)
        if vorschau is not None:
            tab.kanaele_geaendert.connect(vorschau.aktualisieren)
        self._tabs.addTab(tab, name)
        self._tabs.setCurrentWidget(tab)
        return tab

    def _rename_mode(self):
        idx = self._tabs.currentIndex()
        if idx < 0:
            return
        tab = self._tabs.widget(idx)
        new_name, ok = QInputDialog.getText(
            self, "Modus umbenennen", "Neuer Name:", text=tab.mode_name)
        if ok and new_name.strip():
            tab.mode_name = new_name.strip()
            tab._edit_name.setText(tab.mode_name)
            self._tabs.setTabText(idx, tab.mode_name)

    def _del_mode(self):
        idx = self._tabs.currentIndex()
        if idx < 0 or self._tabs.count() <= 1:
            QMessageBox.information(self, "Modus löschen",
                                    "Mindestens ein Modus muss existieren.")
            return
        self._tabs.removeTab(idx)

    # ── Load / Save ──────────────────────────────────────────────────────────

    def _load_existing(self):
        with Session(engine()) as s:
            profile = s.execute(
                select(FixtureProfile).where(FixtureProfile.id == self._fixture_id)
            ).scalar_one_or_none()
            if not profile:
                return
            mfr = s.execute(
                select(Manufacturer).where(Manufacturer.id == profile.manufacturer_id)
            ).scalar_one_or_none()
            self._cb_manufacturer.setCurrentText(mfr.name if mfr else "")
            self._edit_name.setText(profile.name)
            self._name_geladen = (mfr.name if mfr else "", profile.name)
            self._source_geladen = profile.source or ""
            self._edit_short.setText(profile.short_name)
            self._cb_type.setCurrentText(profile.fixture_type)
            self._spin_power.setValue(profile.power_w)
            self._viz_model_geladen = getattr(profile, "viz_model", "") or ""
            # FM-64
            self._abstrahlwinkel.setze(profile.beam_angle_min or 0,
                                       profile.beam_angle_max or 0)
            # VIZ-111
            self._abstrahlwinkel.setze_zoom_umgekehrt(
                getattr(profile, "zoom_inverted", False))
            # Modes
            modes = s.execute(
                select(FixtureMode).where(FixtureMode.fixture_id == profile.id)
            ).scalars().all()
            # Clear default tab
            while self._tabs.count():
                self._tabs.removeTab(0)
            for m in modes:
                # FM-83: Bereiche in EINER Abfrage mitladen, nicht je Kanal
                # einzeln (2400 Abfragen bei einer 20x40-Matrix).
                chans = s.execute(
                    select(FixtureChannel)
                    .where(FixtureChannel.mode_id == m.id)
                    .order_by(FixtureChannel.channel_number)
                    .options(selectinload(FixtureChannel.ranges))
                ).scalars().all()
                ch_data = [{
                    "name": c.name, "attribute": c.attribute,
                    "default": c.default_value, "highlight": c.highlight_value,
                    "invert": c.invert, "resolution": c.resolution,
                    # FM-46: die Zuordnung Dimmer -> Weiss-Segment. `_save`
                    # loescht und baut die Modi neu — was hier nicht
                    # mitgelesen wird, ist nach dem naechsten Speichern weg.
                    "segment": c.segment,
                    # LAS-33: Laser-Angaben (Muster/Farben/Richtung). Der
                    # Editor zeigt sie nicht — aber aus demselben Grund wie
                    # beim Segment muessen sie hier mitgelesen werden, sonst
                    # loescht das naechste Speichern sie.
                    "laser": laser_aus_text(c.laser_angaben),
                    "ranges": [{
                        "range_from": r.range_from, "range_to": r.range_to,
                        "name": r.name, "kind": r.kind,
                    } for r in c.ranges],
                } for c in chans]
                # ★★ FM-23 / bekannter Nebenbefund: `_save` LOESCHT alle Modi
                # und baut sie neu. Alles, was hier nicht mitgelesen wird, ist
                # nach dem naechsten Speichern weg. Fuer Builtins stellt
                # `ensure_builtins` die Geometrie wieder her — ein Nutzerprofil
                # haette sie endgueltig verloren. Deshalb faehrt sie hier mit.
                self._add_mode(name=m.name, channels=ch_data,
                               description=m.description,
                               grid=(m.grid_rows, m.grid_cols),
                               weiss=(m.white_rows, m.white_cols))
            if self._tabs.count() == 0:
                self._add_mode()

    def _kopie_herkunft(self, s):
        """UI-82: ``(Original, Herkunft als JSON)`` der Vorlage einer Kopie.

        ``herkunft_fuer`` nimmt eine GUELTIGE gespeicherte Herkunft und leitet
        sonst aus der Quelle des Originals ab (aeltere Importe, oder nur die
        FM-63-Bearbeitet-Marke) — als „user“ ginge die Kopie sonst als „eigen“.
        ``_herkunft_json`` schreibt nur die Herkunftsschluessel: die
        Bearbeitet-Marke bleibt beim Original. Ein eigenes Profil
        (``source='user'``) ist immer ableitbar (Herkunft „eigen“).

        Wirft ``ProfilFehler``, wenn die Vorlage fehlt oder ihre Herkunft
        sich nicht belegen laesst — dann darf keine Kopie entstehen."""
        from src.core.database import bibliothek_format as BF
        orig = s.get(FixtureProfile, self._kopie_von)
        if orig is None:
            raise BF.ProfilFehler([
                "Die Vorlage der Kopie steht nicht mehr in der Bibliothek."])
        return orig, BF._herkunft_json(BF.herkunft_fuer(orig))

    def _kopie_abgelehnt(self, fehler) -> None:
        """UI-82: Hinweis, warum die Kopie nicht gespeichert wird."""
        QMessageBox.warning(
            self, "Kopie nicht möglich",
            "Die Herkunft der Vorlage lässt sich nicht belegen — eine Kopie "
            "würde ihre Lizenz- und Herkunftsangabe verlieren. Es wurde "
            "nichts gespeichert.\n\n" + str(fehler) + "\n\nAbhilfe: die "
            "Bibliothek aktualisieren oder das Profil neu importieren und "
            "dann erneut kopieren.")

    def _neues_profil(self, s, mfr, name: str) -> FixtureProfile:
        """Neues eigenes Profil (``source='user'``). Ist es die Kopie eines
        anderen Profils, uebernimmt es dessen Herkunft (Lizenz!), Notizen und
        3D-Modell — der Editor zeigt die Felder nicht, verlieren darf die
        Kopie sie trotzdem nicht (UI-74, Review)."""
        profile = FixtureProfile(
            manufacturer_id=mfr.id, name=name,
            short_name=self._edit_short.text().strip() or name[:8].upper(),
            fixture_type=self._cb_type.currentText(),
            power_w=self._spin_power.value(), source="user",
        )
        # FM-64: Abstrahlwinkel steht im Editor — kommt also aus dem Feld,
        # auch bei einer Kopie.
        profile.beam_angle_min, profile.beam_angle_max = self._abstrahlwinkel.werte()
        profile.zoom_inverted = self._abstrahlwinkel.zoom_umgekehrt()   # VIZ-111
        if self._kopie_von is not None:
            # UI-82: ohne belegbare Herkunft KEINE Kopie — ``_kopie_herkunft``
            # wirft ``ProfilFehler``; ``_save`` fragt vorher und schreibt dann
            # nichts. Frueher fiel die Herkunft hier still auf leer zurueck — die
            # Kopie galt als „eigen“ und verlor die Lizenz der Vorlage.
            orig, herkunft = self._kopie_herkunft(s)
            profile.herkunft = herkunft
            profile.notes = orig.notes or ""
            profile.viz_model = orig.viz_model or ""
        s.add(profile)
        s.flush()
        return profile

    def _editor_stand(self) -> str:
        """FM-63: Kopf + Modi + Kanaele, wie der Dialog sie gerade zeigt, als
        vergleichbarer Text. Beide Seiten des Vergleichs kommen aus derselben
        Quelle (den Widgets) — eine Normalisierung beim Laden kann also nicht
        als „geaendert“ durchschlagen."""
        import json as _json
        modi = []
        for i in range(self._tabs.count()):
            try:
                modi.append(self._tabs.widget(i).get_data())
            except Exception:
                modi.append(None)
        return _json.dumps([
            self._cb_manufacturer.currentText().strip(),
            self._edit_name.text().strip(), self._edit_short.text().strip(),
            self._cb_type.currentText(), self._spin_power.value(),
            list(self._abstrahlwinkel.werte()), modi,
            self._abstrahlwinkel.zoom_umgekehrt(),
        ], sort_keys=True, default=str, ensure_ascii=False)

    def _save(self):
        mfr_name = self._cb_manufacturer.currentText().strip()
        name = self._edit_name.text().strip()
        # FM-35: Hersteller, Modellname UND der unveraenderte Platzhalter in
        # EINER Frage — derselben, die der Generator stellt. Vorher pruefte
        # dieser Dialog nur auf LEER; der vorbelegte Modellname ist aber nie
        # leer, und "+ Channel" plus "Speichern" legte `ADB / <Platzhalter>
        # / NEUES FI` an. Die zwei Dialoge hatten zwei Massstaebe — jetzt
        # antwortet eine Funktion fuer beide.
        beanstandung = kopf_beanstandung(mfr_name, name)
        if beanstandung:
            QMessageBox.warning(self, "Speichern", beanstandung)
            return
        if self._tabs.count() == 0:
            QMessageBox.warning(self, "Speichern", "Mindestens ein Modus nötig.")
            return

        # Sync alle Modes
        modes_data = []
        for i in range(self._tabs.count()):
            tab = self._tabs.widget(i)
            mname, chans, description, grid, weiss = tab.get_data()
            if not chans:
                QMessageBox.warning(self, "Speichern",
                                    f"Modus '{mname}' hat keine Kanäle.")
                return
            modes_data.append((mname, chans, description, grid, weiss))

        # UI-74 (Review): zwei Modi gleichen Namens sind nicht aufloesbar —
        # gepatchte Geraete finden ihren Modus ueber Profil + Modusname.
        from src.core.database.modus_wahl import doppelte_modusnamen
        doppelt = doppelte_modusnamen(m[0] for m in modes_data)
        if doppelt:
            QMessageBox.warning(
                self, "Speichern",
                "Modusnamen müssen eindeutig sein — doppelt: "
                + ", ".join(f"„{n}“" for n in doppelt) + ".")
            return

        if self._nur_ansehen and self._fixture_id is not None:
            # UI-74: zweiter Riegel neben dem gesperrten Knopf.
            return

        # UI-82: eine Kopie ohne belegbare Herkunft wird abgelehnt, BEVOR
        # irgendetwas gefragt oder geschrieben wird.
        if self._kopie_von is not None:
            from src.core.database.bibliothek_format import ProfilFehler
            with Session(engine()) as s:
                try:
                    self._kopie_herkunft(s)
                except ProfilFehler as e:
                    self._kopie_abgelehnt(e)
                    return

        # UI-74: kein zweites Profil unter demselben Hersteller + Modell —
        # beim Laden einer Show waere die Aufloesung mehrdeutig (FM-43).
        # Hersteller per ``casefold`` in Python, nicht SQL ``lower()`` (das
        # faltet in SQLite nur ASCII, s. ``hersteller_ohne_gross_klein``).
        from src.core.database.bibliothek_format import hersteller_ohne_gross_klein
        # FM-63 (Merge): auch das MODELL ohne Gross/klein und Mehrfach-
        # Leerzeichen (``profil_schluessel``) — dieselbe Gleichheit, nach der
        # ein LightOS-Profil einen Import abloest.
        from src.core.database.fixture_db import profil_schluessel
        with Session(engine()) as s:
            gleich = [pid for pid, pname in s.execute(
                select(FixtureProfile.id, FixtureProfile.name)
                .where(FixtureProfile.manufacturer_id.in_(
                           [m.id for m in hersteller_ohne_gross_klein(s, mfr_name)])))
                if profil_schluessel("", pname)[1] == profil_schluessel("", name)[1]]
        # FM-63 (Merge mit UI-74): der Riegel verhindert nur NEUE Dubletten.
        # Behaelt ein geladenes Profil Hersteller + Modell (Vergleich wie
        # ``profil_schluessel``), entsteht durch das Speichern keine — so
        # bleibt ein von einem LightOS-Profil abgeloester QLC+-Import (beide
        # tragen denselben Namen) bearbeitbar und bekommt die Bearbeitet-Marke.
        name_bleibt = (self._fixture_id is not None
                       and self._name_geladen is not None
                       and profil_schluessel(*self._name_geladen)
                       == profil_schluessel(mfr_name, name))
        if not name_bleibt and any(pid != self._fixture_id for pid in gleich):
            QMessageBox.warning(
                self, "Speichern",
                f"„{mfr_name} / {name}“ steht schon in der Bibliothek. Bitte "
                f"einen anderen Modellnamen wählen.")
            return

        # UI-74: Folgen fuer gepatchte Geraete der geladenen Show — Warnung
        # mit Rueckfrage statt stiller Beschaedigung (s. profil_patch_folgen).
        folgen = profil_patch_folgen(
            self._fixture_id, _gepatchte_geraete(),
            [(m[0], len(m[1])) for m in modes_data],
            name_alt=self._name_geladen, name_neu=(mfr_name, name))
        if folgen:
            antwort = QMessageBox.question(
                self, "Profil ist gepatcht",
                "Dieses Profil ist in der geladenen Show gepatcht. Speichern "
                "ändert diese Geräte:\n\n• " + "\n• ".join(folgen[:12])
                + (f"\n… und {len(folgen) - 12} weitere" if len(folgen) > 12 else "")
                + "\n\nAndere Show-Dateien werden nicht geprüft.\n\n"
                "Trotzdem speichern?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if antwort != QMessageBox.StandardButton.Yes:
                return

        with Session(engine()) as s:
            # Manufacturer get-or-create
            mfr = s.execute(select(Manufacturer).where(
                Manufacturer.name == mfr_name)).scalar_one_or_none()
            if not mfr:
                # UI-74: „eurolite“ getippt -> der vorhandene „Eurolite“, kein
                # zweiter Hersteller nur wegen der Schreibweise.
                gleich_h = hersteller_ohne_gross_klein(s, mfr_name)
                mfr = gleich_h[0] if gleich_h else None
            if not mfr:
                mfr = Manufacturer(name=mfr_name, short_name=mfr_name[:8].upper())
                s.add(mfr)
                s.flush()

            if self._fixture_id is not None:
                # Update existing: delete modes/channels, recreate
                profile = s.execute(select(FixtureProfile).where(
                    FixtureProfile.id == self._fixture_id)).scalar_one_or_none()
                if profile:
                    # FM-63: ein an Ort und Stelle bearbeiteter QLC+-Import ist
                    # jetzt ein eigenes Profil und wird nie mehr von einem
                    # LightOS-Profil abgeloest. Marke in `herkunft`, NICHT
                    # `source` aendern (Spider-Dual-Tilt-Erkennung haengt daran).
                    if ((profile.source or "") in ABLOESBARE_QUELLEN
                            and self._editor_stand() != self._geladener_stand):
                        als_bearbeitet_markieren(profile)
                    profile.manufacturer_id = mfr.id
                    profile.name = name
                    profile.short_name = self._edit_short.text().strip() or name[:8].upper()
                    profile.fixture_type = self._cb_type.currentText()
                    profile.power_w = self._spin_power.value()
                    # FM-64
                    (profile.beam_angle_min,
                     profile.beam_angle_max) = self._abstrahlwinkel.werte()
                    # VIZ-111
                    profile.zoom_inverted = self._abstrahlwinkel.zoom_umgekehrt()
                    # Alte Modes samt Channels + Ranges loeschen. ★ Ein
                    # Core-Bulk-delete NUR auf FixtureMode umginge die
                    # ORM-Cascade (der FK channels.mode_id hat kein ON DELETE
                    # CASCADE) und liesse Waisen zurueck — `modi_loeschen`
                    # loescht deshalb Ranges, Channels und Modes ausdruecklich
                    # (FM-83: drei Abfragen statt einer je Kanal).
                    from src.core.database.fixture_db import modi_loeschen
                    modi_loeschen(s, profile)
                else:
                    profile = self._neues_profil(s, mfr, name)
            else:
                # UI-82: zweiter Riegel — verschwindet die Herkunft zwischen
                # Pruefung und Schreiben, bleibt die Sitzung ohne Commit.
                from src.core.database.bibliothek_format import ProfilFehler
                try:
                    profile = self._neues_profil(s, mfr, name)
                except ProfilFehler as e:
                    # Reine Absicherung: die Sitzung endet ohnehin ohne
                    # Commit und verwirft alles (auch einen schon geflushten
                    # neuen Hersteller). Der Test belegt „ohne Commit“.
                    s.rollback()
                    self._kopie_abgelehnt(e)
                    return

            for mname, chans, description, grid, weiss in modes_data:
                mode = FixtureMode(
                    fixture_id=profile.id, name=mname,
                    channel_count=len(chans), description=description,
                    # FM-23: Rasterform (VIZ-50a) und Form der eigenen
                    # Weiss-Leiste (CDX-52) mitschreiben — sonst blieben die
                    # Felder fuer jedes selbstgebaute Profil auf 0.
                    grid_rows=grid[0], grid_cols=grid[1],
                    white_rows=weiss[0], white_cols=weiss[1],
                )
                s.add(mode)
                s.flush()
                # ★★ FM-25: `s.add(fc)` und die Range-Schleife gehoeren IN die
                # Kanalschleife. Sie standen eine Einrueckungsebene zu weit
                # links und liefen damit erst NACH ihr — angelegt wurde genau
                # ein Kanal je Modus, der letzte, samt seiner Ranges.
                #
                # Verschleiert hat es die Fortsetzungs-Einrueckung der
                # `FixtureChannel(...)`-Zuweisung: ab `attribute=` sprang sie
                # zurueck auf die Ebene des `for`, sodass das Auge den
                # Schleifenkoerper dort enden sah. Deshalb stehen die
                # Argumente jetzt buendig.
                #
                # `channel_count` kam aus `len(chans)` und stimmte — die
                # Datenbank widersprach sich also selbst: gemessen ein ueber
                # den Dialog angelegtes Panel mit `channel_count` 152 und
                # genau EINEM gespeicherten Kanal. Beim BEARBEITEN ist das
                # zerstoerend, weil `_save` die alten Modi vorher loescht.
                for i, ch in enumerate(chans, 1):
                    fc = FixtureChannel(
                        mode_id=mode.id, channel_number=i,
                        name=ch.get("name", f"Ch {i}"),
                        attribute=ch.get("attribute", "raw"),
                        default_value=int(ch.get("default", 0)),
                        highlight_value=int(ch.get("highlight", 255)),
                        invert=bool(ch.get("invert", False)),
                        resolution=str(ch.get("resolution", "8bit") or "8bit"),
                        # FM-46: nur an Dimmern gespeichert (s. Spalte).
                        segment=(segment_wert(ch.get("segment"))
                                 if ist_dimmer(ch.get("attribute")) else None),
                        # LAS-33: unveraendert zurueckschreiben.
                        laser_angaben=laser_als_text(ch.get("laser")),
                    )
                    s.add(fc)
                    for r in ch.get("ranges", []) or []:
                        try:
                            fc.ranges.append(ChannelRange(
                                range_from=int(r.get("range_from", 0)),
                                range_to=int(r.get("range_to", 255)),
                                name=str(r.get("name", "") or ""),
                                kind=str(r.get("kind", "") or ""),
                            ))
                        except (AttributeError, TypeError, ValueError):
                            continue
            s.commit()
            # ★ FM-36: beide Namen GEMEINSAM — wer sie hier trennt, laesst den
            # oeffentlichen Namen fuer immer auf None stehen, und Editor und
            # Generator gaeben auf dieselbe Frage verschiedene Auskunft.
            self._saved_id = self.saved_id = profile.id

        # ★★ FM-23: den Kanal-/Geometrie-Cache verwerfen — sonst kommt die
        # eingetippte Rasterform im laufenden Programm NIE beim Renderer an.
        #
        # `panel_grid_for`/`white_grid_for` liegen hinter `_panel_grid_cache`
        # (Schluessel: Feld, Profil-ID, Modusname, Kanalzahl). Der Alltagsfall
        # dieses Items ist genau der schlechte: das Panel steht als geratenes
        # Quadrat im 3D — der Cache ist also mit (0,0) gefuellt —, der Nutzer
        # geht deshalb in den Editor und traegt 4x12 ein. Ohne diese Zeile
        # liefert `_fixture_to_dict` danach weiter (0,0), bis jemand den Patch
        # aendert oder das Programm neu startet.
        #
        # Der Schwesterdialog `fixture_generator._save` macht es laengst
        # (dort Zeile ~1264), und der Docstring von `clear_channel_cache`
        # behauptet ausdruecklich, Profil-Aenderungen aus „Generator/Editor"
        # reisten ueber denselben Weg — die Editor-Haelfte stimmte nicht.
        #
        # UI-81: Cache leeren allein reicht nicht — der Render-Plan haelt die
        # Kanaele gepatchter Geraete fest. ``profil_geaendert`` baut Patch-Cache
        # und Render-Plan neu auf und sendet ``patch_changed``.
        try:
            from src.core.app_state import profil_geaendert
            profil_geaendert(getattr(self, "_saved_id", None))
        except Exception as e:
            print(f"[UI-81] Profil-Aenderung nicht uebernommen: {e}")

        QMessageBox.information(self, "Gespeichert",
                                f"Fixture-Profil '{mfr_name} {name}' gespeichert.")
        # Sync UI
        try:
            from src.core.sync import get_sync, SyncEvent
            get_sync().emit(SyncEvent.REFRESH_ALL, None)
        except Exception:
            pass
        self.accept()
