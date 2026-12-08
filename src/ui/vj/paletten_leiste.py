"""VJ-19: Bildschirm-Paletten im Programmer-Reiter „Bildschirm“ und im
Visual Deck — Kacheln zum Abrufen, „Als Palette speichern“.

Logik Qt-frei in :mod:`src.core.vj.paletten`. Eine Bildschirm-Palette ist
eine normale Palette (``PaletteType.SCREEN``) im ``PaletteManager``: sie
reist mit der Show, erscheint im Preset-Browser und in der VC-Taste
„Bildschirm-Palette“.

* **Kachel tippen:** Palette auf die gewaehlten Bildschirme/Bereiche
  (``ziele``-Rueckruf). Nur Programmer-Werte, nie der Master.
* **Als Palette speichern:** Name und Attribut-Gruppen waehlen (Standard
  ohne Strobe und Bereichs-Dimmer — Farbe zieht nie den Dimmer mit), dann
  aus dem aktuellen Programmer-Stand der gewaehlten Bereiche.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QWidget,
)

from src.core.vj import paletten as P
from src.ui.weak_slots import weak_slot

#: Kachel-Hoehe (Maus); im Touch-Modus mindestens 44 px (``touch_ziel``).
KACHEL_H = 30


def speichern_dialog(parent, vorschlag: str = "",
                     gruppen=P.STANDARD) -> tuple[str, list[str]] | None:
    """Name + Attribut-Gruppen abfragen. ``None`` = abgebrochen."""
    dlg = QDialog(parent)
    dlg.setWindowTitle("Als Bildschirm-Palette speichern")
    form = QFormLayout(dlg)
    name = QLineEdit(vorschlag)
    name.setPlaceholderText("z. B. Logo blau")
    form.addRow("Name:", name)
    kaesten = {}
    for g, text in P.GRUPPEN_NAMEN.items():
        cb = QCheckBox(text)
        cb.setChecked(g in gruppen)
        if g == "dimmer":
            cb.setToolTip("Bereichs-Dimmer mitspeichern (Standard aus). Der "
                          "Master-Dimmer kommt nie in eine Palette.")
        kaesten[g] = cb
        form.addRow("Enthält:" if len(kaesten) == 1 else "", cb)
    knoepfe = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
    knoepfe.accepted.connect(dlg.accept)
    knoepfe.rejected.connect(dlg.reject)
    form.addRow(knoepfe)
    try:
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        n = name.text().strip()
        if not n:
            return None
        return n, [g for g, cb in kaesten.items() if cb.isChecked()]
    finally:
        dlg.deleteLater()


class PalettenLeiste(QWidget):
    """Zeile „Paletten:“ + Kacheln + „Als Palette speichern“.

    ``ziele`` liefert die ``[(fid, k)]``, auf die getippt bzw. aus denen
    gespeichert wird; ``kacheln=False`` zeigt nur den Speichern-Knopf."""

    def __init__(self, state, ziele, *, kacheln: bool = True, parent=None):
        super().__init__(parent)
        self._state = state
        self._ziele = ziele
        self._mit_kacheln = bool(kacheln)
        self._knoepfe: list[QPushButton] = []
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(4)
        self._titel = QLabel("Paletten:")
        self._titel.setStyleSheet("color:#9aa4ad;")
        self._titel.setToolTip("Bildschirm-Paletten: gespeicherte Bildschirm-Looks "
                               "(Clip, Overlay, Inhalt, Farbe, Text, Tempo je "
                               "Bereich). Tippen ruft sie auf die gewählten "
                               "Bereiche ab — nie den Master.")
        self._lay.addWidget(self._titel)
        self._leer = QLabel("noch keine")
        self._leer.setStyleSheet("color:#6e7681;")
        self._lay.addWidget(self._leer)
        self._kacheln_lay = QHBoxLayout()
        self._kacheln_lay.setSpacing(4)
        self._lay.addLayout(self._kacheln_lay)
        if self._mit_kacheln:
            self._lay.addStretch(1)
        self.speichern_knopf = QPushButton("Als Palette speichern")
        self.speichern_knopf.setToolTip(
            "Den aktuellen Programmer-Stand der gewählten Bereiche als "
            "Bildschirm-Palette speichern (Attribute wählbar, Standard ohne "
            "Dimmer).")
        self.speichern_knopf.setMinimumHeight(KACHEL_H)
        self.speichern_knopf.clicked.connect(weak_slot(self.speichern_fragen))
        self._lay.addWidget(self.speichern_knopf)
        self.meldung = QLabel()
        self.meldung.setStyleSheet("color:#9aa4ad;")
        self._lay.addWidget(self.meldung)
        self._titel.setVisible(self._mit_kacheln)
        self._leer.setVisible(self._mit_kacheln)
        from .live_deck import touch_ziel
        touch_ziel(self.speichern_knopf)
        try:
            from src.core.sync import SyncEvent, get_sync
            get_sync().subscribe_widget(SyncEvent.PALETTE_CHANGED, self,
                                        weak_slot(self.neu_aufbauen))
            get_sync().subscribe_widget(SyncEvent.SHOW_LOADED, self,
                                        weak_slot(self.neu_aufbauen))
        except Exception as e:
            print(f"[paletten_leiste] sync subscribe error: {e}")
        self.neu_aufbauen()

    # ── Kacheln ─────────────────────────────────────────────────────────────
    def kacheln(self) -> list[QPushButton]:
        return list(self._knoepfe)

    def neu_aufbauen(self, *_a) -> None:
        for b in self._knoepfe:
            self._kacheln_lay.removeWidget(b)
            b.setParent(None)
            b.deleteLater()
        self._knoepfe = []
        if not self._mit_kacheln:
            return
        from .live_deck import touch_ziel
        for p in P.liste():
            b = QPushButton(p.name)
            b.setMinimumHeight(KACHEL_H)
            b.setToolTip(f"Bildschirm-Palette „{p.name}“ auf die gewählten "
                         "Bereiche abrufen (Clip/Overlay auf dem Fangpunkt).")
            b.setAccessibleName(f"Bildschirm-Palette {p.name}")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(weak_slot(self.abrufen, p.name))
            touch_ziel(b)
            self._kacheln_lay.addWidget(b)
            self._knoepfe.append(b)
        self._leer.setVisible(not self._knoepfe)

    def abrufen(self, name: str):
        p = P.finden(name)
        if p is None:
            return None
        ziele = list(self._ziele() or [])
        if not ziele:
            self.meldung.setText("Erst einen Bildschirm wählen.")
            return None
        b = P.anwenden(self._state, p, ziele)
        self.meldung.setText(f"„{p.name}“: {b.text()}")
        return b

    # ── Speichern ───────────────────────────────────────────────────────────
    def speichern(self, name: str, gruppen=P.STANDARD):
        """Ohne Dialog (auch fuer Tests): Palette aus dem Programmer."""
        ziele = list(self._ziele() or [])
        p = P.aus_programmer(self._state, name, ziele, gruppen)
        if p is None:
            self.meldung.setText("Nichts zu speichern — die gewählten Bereiche "
                                 "haben keine Programmer-Werte dieser Art.")
            return None
        p = P.speichern(p)
        self.meldung.setText(f"Palette „{p.name}“ gespeichert.")
        self.neu_aufbauen()
        return p

    def speichern_fragen(self):
        if not list(self._ziele() or []):
            self.meldung.setText("Erst einen Bildschirm wählen.")
            return None
        antwort = speichern_dialog(self, f"Bildschirm {len(P.liste()) + 1}")
        if antwort is None:
            return None
        return self.speichern(*antwort)
