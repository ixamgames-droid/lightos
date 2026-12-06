"""FM-83: Auswahl-Zellen einer Tabelle — gezeichnet statt je Zeile ein Widget.

★ Warum es das gibt: der Fixture-Editor legte je Kanalzeile ein eigenes
  ``QComboBox`` als Zellen-Widget an (Attribut, dazu Weiß-Segment an Dimmern).
  Bei einer großen LED-Matrix (20x40 RGB, 5 Teile = 2400 Kanäle) waren das
  2400 echte Widgets: jedes wird angelegt, vom App-Stylesheet poliert, beim
  Einhängen in den Dialog neu poliert und schickt rund 200 Ereignisse durch
  die Python-Ereignisfilter der Anwendung. Gemessen im echten Fenster-Server
  (Xephyr, Hauptfenster mit Theme): „Profil bearbeiten“ 12-15 s bis zum
  ersten Bild — fast alles davon diese Widgets (cProfile: ``setModel``,
  ``setCellWidget``, 500 000 Filter-Aufrufe).

★ Was stattdessen passiert: die Zelle traegt nur Text (``QTableWidgetItem``)
  und die Marke :data:`AUSWAHL_ROLLE`. :class:`AuswahlDelegate` zeichnet sie
  wie eine Auswahlliste (mit dem Stil einer unsichtbaren Vorlage-Kombi, damit
  das Theme/QSS gilt) und oeffnet erst beim Bedienen EINE echte
  :class:`AuswahlKombi` mit aufgeklappter Liste. Klappt die Liste zu, ist die
  Kombi wieder weg.

★ Bedienung wie vorher: ein Klick (Maus oder Finger) klappt die Liste sofort
  auf und laesst Auswahl und aktuelle Zelle der Tabelle stehen (das
  Zellen-Widget fing den Klick frueher genauso ab); Tastatur: Leertaste
  oder F2 klappt die Liste der aktuellen Zelle auf, Pfeile/Return/Esc
  bedienen sie. Eine gesperrte
  Zelle (``ItemIsEditable`` fehlt, z. B. Ansehen-Modus UI-102) wird grau
  gezeichnet und klappt nicht auf.

Der Besitzer (z. B. ``fixture_editor._ModeTab``) liefert ueber zwei Methoden
die Eintraege und nimmt die Wahl entgegen::

    auswahl_eintraege(row, col) -> list[str] | None
    auswahl_gewaehlt(row, col, index, text) -> None   # nur bei Aenderung
"""
from __future__ import annotations

import weakref

from PySide6.QtCore import QEvent, QPersistentModelIndex, Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemDelegate, QAbstractItemView,
                               QApplication, QComboBox, QStyle,
                               QStyledItemDelegate, QStyleOptionComboBox,
                               QStyleOptionViewItem)

from src.ui.abbau import abbau_still, abbau_still_filter

#: Datenrolle: ``True`` = die Zelle ist eine Auswahl (wird als Liste gezeichnet).
AUSWAHL_ROLLE = int(Qt.ItemDataRole.UserRole) + 83

#: Tasten, die die Liste der aktuellen Zelle aufklappen. (Nur Tasten, die die
#: Tabelle ueberhaupt an den Delegate weiterreicht — Pfeile und F4 behandelt
#: sie selbst.)
_TASTEN_AUF = (Qt.Key.Key_Space, Qt.Key.Key_F2, Qt.Key.Key_Select)


class AuswahlKombi(QComboBox):
    """Editor einer Auswahlzelle. Meldet ``zugeklappt``, sobald die Liste
    zugeht — gewaehlt, mit Esc abgebrochen oder daneben geklickt (die
    letzten beiden laufen in Qt NICHT ueber ``hidePopup``, darum das
    Verstecken der Liste selbst beobachten). Dann schliesst der Delegate
    den Editor."""

    zugeklappt = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        #: schon uebernommen und geschlossen? Haelt nebenbei das Woerterbuch
        #: nicht-leer (STAB-42: ein leeres gilt als „im Abbau“).
        self.erledigt = False
        self._liste_beobachtet = False

    def showPopup(self):  # noqa: N802 (Qt-Name)
        super().showPopup()
        fenster = self.view().window()
        if fenster is not self and not self._liste_beobachtet:
            fenster.installEventFilter(self)
            self._liste_beobachtet = True

    @abbau_still_filter
    def eventFilter(self, obj, ev):  # noqa: N802 (Qt-Name)
        if ev.type() == QEvent.Type.Hide and obj is self.view().window():
            # Erst nach ``activated`` melden (Qt sendet es nach dem Zuklappen).
            QTimer.singleShot(0, self, self.zugeklappt.emit)
        return False


class AuswahlDelegate(QStyledItemDelegate):
    """Zeichnet Zellen mit :data:`AUSWAHL_ROLLE` als Auswahlliste und oeffnet
    beim Bedienen eine :class:`AuswahlKombi`. Andere Zellen der Spalte
    (z. B. leere graue Segment-Zellen) zeichnet er wie der Standard."""

    def __init__(self, tabelle: QAbstractItemView, besitzer):
        super().__init__(tabelle)
        self._tbl = tabelle
        self._besitzer = weakref.ref(besitzer)
        # Stilvorlage: Stylesheet-Regeln fuer ``QComboBox`` greifen nur, wenn
        # beim Zeichnen ein QComboBox-Widget mitgegeben wird. Eine einzige,
        # nie gezeigte Kombi je Tabelle.
        self.vorlage = QComboBox(tabelle)
        self.vorlage.setObjectName("auswahlZellenVorlage")
        self.vorlage.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.vorlage.hide()

    # ── Abfragen ─────────────────────────────────────────────────────────
    @staticmethod
    def ist_auswahl(index) -> bool:
        return bool(index.isValid() and index.data(AUSWAHL_ROLLE))

    def bedienbar(self, index) -> bool:
        """Klappt die Zelle auf? Nur eine Auswahlzelle mit ``ItemIsEditable``
        in einer Tabelle, die ueberhaupt bearbeiten laesst."""
        if not self.ist_auswahl(index):
            return False
        f = index.flags()
        return bool(f & Qt.ItemFlag.ItemIsEditable
                    and f & Qt.ItemFlag.ItemIsEnabled
                    and self._tbl.isEnabled()
                    and self._tbl.editTriggers()
                    != QAbstractItemView.EditTrigger.NoEditTriggers)

    def eintraege(self, index) -> list[str]:
        b = self._besitzer()
        if b is None or not index.isValid():
            return []
        return list(b.auswahl_eintraege(index.row(), index.column()) or [])

    # ── Zeichnen ─────────────────────────────────────────────────────────
    @abbau_still
    def paint(self, painter, option, index):
        if not self.ist_auswahl(index):
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        ansicht = opt.widget
        stil = ansicht.style() if ansicht is not None else QApplication.style()
        # Hintergrund und Markierung der Zeile wie jede andere Zelle ...
        stil.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter,
                         ansicht)
        # ... darauf die Auswahlliste im Stil der Vorlage (Theme/QSS).
        v = self.vorlage
        v.ensurePolished()
        k = QStyleOptionComboBox()
        k.initFrom(v)
        k.rect = option.rect.adjusted(1, 1, -1, -1)
        k.currentText = text
        k.editable = False
        k.frame = True
        zustand = k.state & ~(QStyle.StateFlag.State_HasFocus
                              | QStyle.StateFlag.State_MouseOver)
        if self.bedienbar(index):
            zustand |= QStyle.StateFlag.State_Enabled
            if option.state & QStyle.StateFlag.State_MouseOver:
                zustand |= QStyle.StateFlag.State_MouseOver
        else:
            zustand &= ~QStyle.StateFlag.State_Enabled
        k.state = zustand
        vs = v.style()
        painter.save()
        try:
            painter.setFont(v.font())
            vs.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, k,
                                  painter, v)
            vs.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, k,
                           painter, v)
        finally:
            painter.restore()

    # ── Bedienen ─────────────────────────────────────────────────────────
    @abbau_still_filter
    def editorEvent(self, event, model, option, index):  # noqa: N802
        if not self.bedienbar(index):
            return super().editorEvent(event, model, option, index)
        typ = event.type()
        if typ == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return super().editorEvent(event, model, option, index)
            # Wie das fruehere Zellen-Widget: der Klick klappt auf und
            # aendert Auswahl/aktuelle Zelle der Tabelle nicht.
            self.aufklappen(index)
            return True
        if typ in (QEvent.Type.MouseButtonRelease,
                   QEvent.Type.MouseButtonDblClick):
            return event.button() == Qt.MouseButton.LeftButton
        if typ == QEvent.Type.KeyPress and event.key() in _TASTEN_AUF:
            self.aufklappen(index)
            return True
        return super().editorEvent(event, model, option, index)

    def aufklappen(self, index) -> None:
        """Editor fuer ``index`` oeffnen und die Liste aufklappen — nach dem
        laufenden Ereignis (die Tabelle steckt gerade in ihrem Maus-/
        Tastenereignis)."""
        ziel = QPersistentModelIndex(index)
        QTimer.singleShot(0, self, lambda: self._aufklappen_jetzt(ziel))

    def _aufklappen_jetzt(self, ziel) -> None:
        if not ziel.isValid():
            return
        idx = self._tbl.model().index(ziel.row(), ziel.column())
        if not self.bedienbar(idx):
            return
        self._tbl.edit(idx)
        ed = self._tbl.indexWidget(idx)
        if isinstance(ed, AuswahlKombi) and ed.isVisible():
            ed.showPopup()

    @abbau_still
    def createEditor(self, parent, option, index):  # noqa: N802
        if not self.ist_auswahl(index):
            return super().createEditor(parent, option, index)
        ed = AuswahlKombi(parent)
        ed.addItems(self.eintraege(index))
        tip = index.data(Qt.ItemDataRole.ToolTipRole)
        if tip:
            ed.setToolTip(str(tip))
        ed.activated.connect(lambda _i, e=ed: self._uebernehmen(e))
        ed.zugeklappt.connect(lambda e=ed: self._fertig(e))
        return ed

    @abbau_still
    def setEditorData(self, editor, index):  # noqa: N802
        if not isinstance(editor, AuswahlKombi):
            super().setEditorData(editor, index)
            return
        i = editor.findText(str(index.data(Qt.ItemDataRole.DisplayRole) or ""))
        editor.setCurrentIndex(max(0, i))

    @abbau_still
    def setModelData(self, editor, model, index):  # noqa: N802
        if not isinstance(editor, AuswahlKombi):
            super().setModelData(editor, model, index)
            return
        text = editor.currentText()
        if text == (index.data(Qt.ItemDataRole.DisplayRole) or ""):
            return
        b = self._besitzer()
        if b is not None:
            b.auswahl_gewaehlt(index.row(), index.column(),
                               editor.currentIndex(), text)

    @abbau_still
    def updateEditorGeometry(self, editor, option, index):  # noqa: N802
        if isinstance(editor, AuswahlKombi):
            # genau ueber der gezeichneten Liste (siehe ``paint``)
            editor.setGeometry(option.rect.adjusted(1, 1, -1, -1))
            return
        super().updateEditorGeometry(editor, option, index)

    def _uebernehmen(self, editor) -> None:
        self.commitData.emit(editor)

    def _fertig(self, editor) -> None:
        if editor.erledigt:
            return
        editor.erledigt = True
        self.commitData.emit(editor)
        self.closeEditor.emit(editor,
                              QAbstractItemDelegate.EndEditHint.NoHint)
