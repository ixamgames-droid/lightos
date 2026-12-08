"""VJ-6: Medienauswahl fuer Bildschirm-Ebenen (Video aus ``vj_media``).

Kacheln mit Vorschaubild (``thumb.jpg``); die gewaehlte Kachel spielt rechts
ihren Sprite (Kacheln 160 x 90 reihum) als Vorschau ab. „Importieren …“
holt ein Video im Hintergrund (Fortschritt, Abbrechen) in den Medien-Ordner.
Ohne PyAV steht oben ein Banner, Importieren ist aus — der Rest der App
bleibt unberuehrt. Die Logik steht Qt-frei in :mod:`src.core.vj.medien`.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QProgressBar, QPushButton, QVBoxLayout,
)

from src.core.vj import medien
from src.ui.abbau import abbau_still
from src.ui.vj.live_deck import touch_ziel
from src.ui.weak_slots import weak_slot

SPRITE_MS = 300
ABFRAGE_MS = 100


class MedienDialog(QDialog):
    """Ein Video waehlen (oder importieren). Ergebnis: :meth:`auswahl`
    (``"vj:<hash>"``) bzw. :meth:`info`."""

    def __init__(self, parent=None, state=None, gewaehlt: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Video wählen")
        self._state = state
        self._auftrag = None
        self._sprite: QPixmap | None = None
        self._sprite_k = 0
        lay = QVBoxLayout(self)
        self.banner = QLabel(medien.OHNE_AV)
        self.banner.setWordWrap(True)
        self.banner.setObjectName("vjMedienBanner")
        self.banner.setStyleSheet("padding: 6px; border: 1px solid palette(mid);")
        self.banner.setVisible(not medien.av_da())
        lay.addWidget(self.banner)

        mitte = QHBoxLayout()
        self.liste = QListWidget()
        self.liste.setViewMode(QListWidget.ViewMode.IconMode)
        self.liste.setIconSize(QSize(160, 90))
        self.liste.setGridSize(QSize(176, 124))
        self.liste.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.liste.setMinimumSize(380, 280)
        self.liste.setToolTip("Importierte Videos — antippen wählt, doppelt tippen übernimmt.")
        self.liste.currentItemChanged.connect(weak_slot(self._gewechselt))
        self.liste.itemDoubleClicked.connect(weak_slot(self._doppelt))
        mitte.addWidget(self.liste, 1)
        rechts = QVBoxLayout()
        self.vorschau = QLabel()
        self.vorschau.setFixedSize(240, 135)
        self.vorschau.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vorschau.setToolTip("Vorschau aus dem Sprite (Ausschnitte über die Länge).")
        rechts.addWidget(self.vorschau)
        self.info_lbl = QLabel("")
        self.info_lbl.setWordWrap(True)
        rechts.addWidget(self.info_lbl)
        rechts.addStretch(1)
        mitte.addLayout(rechts)
        lay.addLayout(mitte, 1)

        imp = QHBoxLayout()
        self.import_knopf = QPushButton("Importieren …")
        self.import_knopf.setToolTip("Video in den Medien-Ordner holen (einmal je Datei; "
                                     "Vorschau und 720p-Proxy werden dabei erzeugt).")
        self.import_knopf.clicked.connect(weak_slot(self._import_waehlen))
        self.import_knopf.setEnabled(medien.av_da())
        self.fortschritt = QProgressBar()
        self.fortschritt.setRange(0, 100)
        self.fortschritt.setVisible(False)
        self.abbrechen_knopf = QPushButton("Import abbrechen")
        self.abbrechen_knopf.setVisible(False)
        self.abbrechen_knopf.clicked.connect(weak_slot(self.import_abbrechen))
        self.meldung = QLabel("")
        self.meldung.setWordWrap(True)
        imp.addWidget(self.import_knopf)
        imp.addWidget(self.fortschritt, 1)
        imp.addWidget(self.abbrechen_knopf)
        lay.addLayout(imp)
        lay.addWidget(self.meldung)

        knoepfe = QHBoxLayout()
        knoepfe.addStretch(1)
        self.ok_knopf = QPushButton("Übernehmen")
        self.ok_knopf.setDefault(True)
        self.ok_knopf.clicked.connect(weak_slot(self.accept))
        self.abbr_knopf = QPushButton("Abbrechen")
        self.abbr_knopf.clicked.connect(weak_slot(self.reject))
        knoepfe.addWidget(self.ok_knopf)
        knoepfe.addWidget(self.abbr_knopf)
        lay.addLayout(knoepfe)
        for w in (self.import_knopf, self.abbrechen_knopf, self.ok_knopf, self.abbr_knopf):
            w.setMinimumHeight(30)
        touch_ziel(self.import_knopf, self.abbrechen_knopf, self.ok_knopf, self.abbr_knopf)

        self._sprite_takt = QTimer(self)
        self._sprite_takt.setInterval(SPRITE_MS)
        self._sprite_takt.timeout.connect(weak_slot(self._sprite_weiter))
        self._abfrage = QTimer(self)
        self._abfrage.setInterval(ABFRAGE_MS)
        self._abfrage.timeout.connect(weak_slot(self._import_pruefen))
        self.auffrischen(medien.hash_aus(gewaehlt))
        self.resize(720, 460)

    # ── Liste ───────────────────────────────────────────────────────────────
    def auffrischen(self, waehlen: str | None = None) -> None:
        self.liste.clear()
        for info in medien.alle():
            it = QListWidgetItem(info.name)
            thumb = medien.datei_pfad(info.hash, "thumb.jpg")
            if thumb:
                it.setIcon(QIcon(QPixmap(thumb)))
            it.setToolTip(f"{info.name}\n{info.text()}")
            it.setData(Qt.ItemDataRole.UserRole, info.hash)
            it.setSizeHint(QSize(170, 118))
            self.liste.addItem(it)
            if info.hash == waehlen:
                self.liste.setCurrentItem(it)
        if not self.liste.count():
            self.info_lbl.setText("Noch keine Videos importiert.")
        self.ok_knopf.setEnabled(self.auswahl() != "")

    def auswahl(self) -> str:
        it = self.liste.currentItem()
        h = it.data(Qt.ItemDataRole.UserRole) if it is not None else None
        return medien.PRAEFIX + h if h else ""

    def info(self):
        h = medien.hash_aus(self.auswahl())
        return medien.info_laden(h) if h else None

    def _gewechselt(self, *_a) -> None:
        info = self.info()
        self.ok_knopf.setEnabled(info is not None)
        self._sprite = None
        self._sprite_k = 0
        if info is None:
            self.vorschau.clear()
            self._sprite_takt.stop()
            return
        self.info_lbl.setText(f"<b>{info.name}</b><br>{info.text()}"
                              + ("<br>4K: live höchstens eines je Ausgabe" if info.ist_4k
                                 else ""))
        pfad = medien.datei_pfad(info.hash, "sprite.jpg")
        if pfad:
            self._sprite = QPixmap(pfad)
            self._sprite_weiter()
            self._sprite_takt.start()

    def _sprite_weiter(self) -> None:
        sp = self._sprite
        if sp is None or sp.isNull():
            return
        tw, th = medien.THUMB_GROESSE
        n = max(1, sp.width() // tw)
        teil = sp.copy((self._sprite_k % n) * tw, 0, tw, th)
        self.vorschau.setPixmap(teil.scaled(self.vorschau.size(),
                                            Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))
        self._sprite_k += 1

    def _doppelt(self, *_a) -> None:
        if self.auswahl():
            self.accept()

    # ── Import ──────────────────────────────────────────────────────────────
    def _import_waehlen(self) -> None:
        endungen = " ".join(f"*{e}" for e in sorted(medien.VIDEO_ENDUNGEN))
        pfad, _ = QFileDialog.getOpenFileName(self, "Video importieren", "",
                                              f"Videos ({endungen})")
        if pfad:
            self.importieren_datei(pfad)

    def importieren_datei(self, pfad: str) -> None:
        if self._auftrag is not None:
            return
        if not medien.av_da():
            self.meldung.setText(medien.OHNE_AV)
            return
        self.meldung.setText(f"Importiere {os.path.basename(pfad)} …")
        self.fortschritt.setValue(0)
        self.fortschritt.setVisible(True)
        self.abbrechen_knopf.setVisible(True)
        self.import_knopf.setEnabled(False)
        self._auftrag = medien.ImportAuftrag(pfad).starten()
        self._abfrage.start()

    def import_laeuft(self) -> bool:
        return self._auftrag is not None

    def import_abbrechen(self) -> None:
        if self._auftrag is not None:
            self._auftrag.abbrechen()

    def _import_pruefen(self) -> None:
        a = self._auftrag
        if a is None:
            self._abfrage.stop()
            return
        self.fortschritt.setValue(int(a.fortschritt * 100))
        if not a.fertig.is_set():
            return
        self._abfrage.stop()
        a.warten(1.0)
        self._auftrag = None
        self.fortschritt.setVisible(False)
        self.abbrechen_knopf.setVisible(False)
        self.import_knopf.setEnabled(medien.av_da())
        if a.info is not None:
            self.meldung.setText(f"Importiert: {a.info.name}")
            self.auffrischen(a.info.hash)
        else:
            self.meldung.setText(a.fehler)

    # ── Ende ────────────────────────────────────────────────────────────────
    def accept(self) -> None:
        info = self.info()
        if info is not None and self._state is not None \
                and getattr(self._state, "_session", None) is not None:
            try:
                medien.aufnehmen(self._state, info)
            except Exception as exc:
                self.meldung.setText(f"Medium nicht in die Show übernommen: {exc}")
                return
        self._aufraeumen()
        super().accept()

    def reject(self) -> None:
        self._aufraeumen()
        super().reject()

    def _aufraeumen(self) -> None:
        self._sprite_takt.stop()
        self._abfrage.stop()
        a, self._auftrag = self._auftrag, None
        if a is not None:
            a.abbrechen()
            a.warten(3.0)

    @abbau_still
    def closeEvent(self, ev):
        self._aufraeumen()
        super().closeEvent(ev)
