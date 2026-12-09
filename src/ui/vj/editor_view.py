"""VJ-8: VJ-Editor — Vorlagen-Galerie und Clip-Editor.

Bedienvorlage: Reiter „Vorlagen“ und „Editor“ des Endkonzept-Mockups
(06.12.2026). Die Logik steht Qt-frei in :mod:`src.core.vj.vorlagen` und
:mod:`src.core.vj.editor` — hier nur Anzeige und Eingabe.

* **Vorlagen:** Filter (Art, „Meine“), Kacheln mit kleiner Live-Vorschau im
  Beat, rechts grosse Vorschau, „Öffnen & anpassen“, „Stapeln mit …“,
  „Meine“ loeschen.
* **Editor:** links der Ebenen-Stapel (bis 3; Inhalt, Mischmodus, an/aus,
  🔒 Remix-Sperre, ✕), Mitte die grosse Vorschau mit Beat-Anzeige und
  Kosten, rechts der Inspektor nur mit den Feldern, die der Inhalt nutzt —
  an jedem Zahlenfeld ein „+ Beat“-Chip (Form, Rate in Beats, Tiefe).
  Werkzeugleiste: Name, Laenge, ↶/↷, 🎲 Remix, Remix zurück, Platz,
  Speichern (mit „● ungespeichert“), Als Vorlage merken. Unter der Vorschau
  vier Makros (Dial-Range: ein Regler faehrt mehrere Parameter).

**Vorschau ohne DMX:** die Bilder rechnet der Editor selbst
(``ebenen.clip_bild``) in kleinen Groessen; er schreibt nie Programmer-
Werte und nie ein Universum. Die Vorschau laeuft gedrosselt und nur,
solange die Ansicht sichtbar ist (die Galerie rechnet je Takt nur wenige
Kacheln reihum) — der DMX-Takt laeuft im Ausgabe-Thread unberuehrt.

**Einstieg:** Reiter Playback → „VJ-Editor“; aus dem Live-Raster (Kachel
rechts klicken bzw. lange druecken → „Bearbeiten“); aus dem Programmer-
Reiter „Bildschirm“ (✎ Editor). :func:`oeffnen` fuehrt dorthin.
"""
from __future__ import annotations

import weakref

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QImage, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QButtonGroup, QComboBox, QDoubleSpinBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QSlider,
    QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from src.core.vj import katalog
from src.core.vj import vorlagen as V
from src.core.vj import zeitleiste as Z
from src.core.vj.clip import MAX_EBENEN, MISCHMODI
from src.core.vj.editor import Arbeitskopie
from src.ui.abbau import abbau_still
from src.ui.layout_leeren import layout_leeren
from src.ui.vj.live_deck import TOUCH_PX, touch_ziel
from src.ui.vj.zeitleiste_view import UEB_NAMEN, ZeitleisteFlaeche
from src.ui.weak_slots import weak_slot, weak_slot_fwd

#: Galerie-Kachel und ihr Vorschaubild.
KACHEL = QSize(150, 120)
KLEIN = (96, 54)
#: Grosse Vorschau (Editor/Galerie), gerechnet; angezeigt skaliert.
GROSS = (256, 144)
#: Anzeige-Takt (ms) und wie viele Galerie-Kacheln je Takt neu gerechnet werden.
TAKT_MS = 100
KACHELN_JE_TAKT = 2

MISCH_NAMEN = {"normal": "Normal", "addieren": "Addieren",
               "multiplizieren": "Multiplizieren", "bildschirm": "Aufhellen"}

_offen: list = []      # weakref auf die registrierte Ansicht + Zeige-Hook


def registrieren(ansicht, zeigen=None) -> None:
    """Main-Window: diese Ansicht ist das Ziel von :func:`oeffnen`;
    ``zeigen()`` holt sie nach vorn (Sektion/Reiter)."""
    _offen[:] = [weakref.ref(ansicht), zeigen]


def oeffnen(clip_id: int | None = None, state=None):
    """Editor zeigen, optional mit einem Clip der Show. Ohne registrierte
    Ansicht (Tests, Programmer-Reiter allein) ein eigenes Fenster."""
    ansicht = _offen[0]() if _offen else None
    if ansicht is None:
        ansicht = VjEditorView(state)
        ansicht.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        ansicht.setWindowTitle("VJ-Editor")
        ansicht.resize(1100, 680)
        registrieren(ansicht)
        ansicht.show()
    elif len(_offen) > 1 and _offen[1] is not None:
        _offen[1]()
    if clip_id is not None:
        ansicht.clip_oeffnen(int(clip_id))
    return ansicht


def _touch() -> bool:
    try:
        from src.ui.touch_keyboard import is_touch_mode
        return bool(is_touch_mode())
    except Exception:
        return False


def bild_aus(px) -> QImage:
    h, b = px.shape[0], px.shape[1]
    px = px.copy(order="C")
    return QImage(px.data, b, h, 3 * b, QImage.Format.Format_RGB888).copy()


def _rechnen(daten, groesse, beat, cache):
    from src.core.vj import ebenen
    try:
        return bild_aus(ebenen.clip_bild(daten, groesse[0], groesse[1], beat,
                                         cache=cache, zeit=beat * 0.5))
    except Exception as e:
        from src.core.diagnose_log import melde_still
        melde_still("vj.editor.vorschau", e)
        return None


def _knopf(text: str, tipp: str, *, checkbar: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setToolTip(tipp)
    b.setCheckable(checkbar)
    b.setMinimumHeight(30)
    touch_ziel(b)
    return b


def _combo(tipp: str) -> QComboBox:
    c = QComboBox()
    c.setToolTip(tipp)
    c.setMinimumHeight(30)
    touch_ziel(c)
    return c


class Bildflaeche(QWidget):
    """Zeigt ein QImage 16:9 eingepasst, darunter eine Zeile Text."""

    def __init__(self, minimum: QSize, parent=None):
        super().__init__(parent)
        self.bild: QImage | None = None
        self.text = ""
        self.setMinimumSize(minimum)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def setzen(self, bild: QImage | None, text: str = "") -> None:
        self.bild, self.text = bild, text
        self.update()

    @abbau_still
    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        try:
            pal = self.palette()
            r = QRectF(self.rect())
            p.fillRect(r, pal.color(QPalette.ColorRole.Base))
            r = r.adjusted(4, 4, -4, -22)
            b = min(r.width(), r.height() * 16 / 9)
            br = QRectF(r.center().x() - b / 2, r.top(), b, b * 9 / 16)
            p.fillRect(br, Qt.GlobalColor.black)
            if self.bild is not None:
                p.drawImage(br, self.bild)
            p.setPen(pal.color(QPalette.ColorRole.Text))
            p.drawText(QRectF(self.rect()).adjusted(6, 0, -6, -3),
                       Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
                       self.text)
        finally:
            p.end()


class VorlagenKachel(QAbstractButton):
    """Eine Vorlage der Galerie (selbst gezeichnet, waehlbar)."""

    def __init__(self, vorlage: V.Vorlage, parent=None):
        super().__init__(parent)
        from src.core.vj import ebenen
        self.vorlage = vorlage
        self.bild: QImage | None = None
        self.cache = ebenen.ErzeugerCache()
        self.setCheckable(True)
        self.setMinimumSize(KACHEL)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        touch_ziel(self)
        art = dict(V.ARTEN).get(vorlage.art, vorlage.art)
        herkunft = "eingebaut" if vorlage.eingebaut else "Meine"
        self.setToolTip(f"{vorlage.name} — {art} ({herkunft})\n{vorlage.beschreibung}\n"
                        "Tippen: auswählen; Doppeltippen: Öffnen & anpassen.")
        self.setAccessibleName(f"Vorlage {vorlage.name}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def rechnen(self, beat: float) -> None:
        self.bild = _rechnen(self.vorlage.daten, KLEIN, beat, self.cache)
        self.update()

    @abbau_still
    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        try:
            pal = self.palette()
            r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
            rand = pal.color(QPalette.ColorRole.Highlight) if self.isChecked() \
                else pal.color(QPalette.ColorRole.Mid)
            p.setPen(QPen(rand, 3 if self.isChecked() else 1))
            p.setBrush(pal.color(QPalette.ColorRole.Base))
            p.drawRoundedRect(r, 6, 6)
            br = r.adjusted(5, 5, -5, -24)
            b = min(br.width(), br.height() * 16 / 9)
            br = QRectF(br.center().x() - b / 2, br.top(), b, b * 9 / 16)
            p.fillRect(br, Qt.GlobalColor.black)
            if self.bild is not None:
                p.drawImage(br, self.bild)
            p.setPen(pal.color(QPalette.ColorRole.Text))
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.drawText(r.adjusted(6, 0, -6, -5), Qt.AlignmentFlag.AlignBottom
                       | Qt.AlignmentFlag.AlignLeft,
                       p.fontMetrics().elidedText(self.vorlage.name,
                                                  Qt.TextElideMode.ElideRight,
                                                  int(r.width()) - 12))
            if not self.vorlage.eingebaut:
                p.drawText(br.adjusted(3, 2, -3, 0), Qt.AlignmentFlag.AlignTop
                           | Qt.AlignmentFlag.AlignRight, "★")
            if self.vorlage.daten.liedgebunden:
                # VJ-9: liedgebundene Vorlage/Clip — Kennzeichen oben links.
                p.drawText(br.adjusted(3, 2, -3, 0), Qt.AlignmentFlag.AlignTop
                           | Qt.AlignmentFlag.AlignLeft, "♪ Lied")
        finally:
            p.end()

    @abbau_still
    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        super().mouseDoubleClickEvent(ev)
        ansicht = _vorfahre(self)
        if ansicht is not None:
            ansicht.auswahl_oeffnen(self.vorlage)


def _vorfahre(w):
    x = w.parentWidget()
    while x is not None and not isinstance(x, VjEditorView):
        x = x.parentWidget()
    return x


# ── Galerie ────────────────────────────────────────────────────────────────

class Galerie(QWidget):
    def __init__(self, editor: VjEditorView, parent=None):
        super().__init__(parent)
        self._editor = weakref.ref(editor)
        self.filter = "alle"
        self.kacheln: list[VorlagenKachel] = []
        self.gewaehlt: V.Vorlage | None = None
        self._reihum = 0
        self._gruppe = QButtonGroup(self)
        self._gruppe.setExclusive(True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        links = QVBoxLayout()
        filter_lay = QHBoxLayout()
        self.filter_knoepfe: dict[str, QPushButton] = {}
        fg = QButtonGroup(self)
        for sch, name in V.ARTEN:
            k = _knopf(name, f"Nur Vorlagen der Art „{name}“ zeigen."
                       if sch not in ("alle", "meine") else
                       ("Alle Vorlagen." if sch == "alle" else
                        "Eigene Vorlagen (für alle Shows auf diesem Rechner)."),
                       checkbar=True)
            k.setChecked(sch == "alle")
            fg.addButton(k)
            k.clicked.connect(weak_slot(self.filter_setzen, sch))
            filter_lay.addWidget(k)
            self.filter_knoepfe[sch] = k
        filter_lay.addStretch(1)
        links.addLayout(filter_lay)
        self._flaeche = QWidget()
        self._raster = QGridLayout(self._flaeche)
        self._raster.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._flaeche)
        links.addWidget(scroll, 1)
        self.hinweis = QLabel("")
        self.hinweis.setWordWrap(True)
        links.addWidget(self.hinweis)
        lay.addLayout(links, 3)

        rechts = QVBoxLayout()
        self.vorschau = Bildflaeche(QSize(260, 170))
        rechts.addWidget(self.vorschau, 1)
        self.beschreibung = QLabel("Vorlage antippen.")
        self.beschreibung.setWordWrap(True)
        rechts.addWidget(self.beschreibung)
        self.oeffnen_knopf = _knopf("Öffnen && anpassen",
                                    "Kopie der Vorlage im Editor öffnen — die Vorlage "
                                    "selbst bleibt unverändert.")
        self.stapeln_knopf = _knopf("Stapeln mit …",
                                    "Diese Vorlage als weitere Ebene auf den Clip im "
                                    "Editor legen (Mischmodus Addieren, höchstens 3).")
        self.loeschen_knopf = _knopf("Aus „Meine“ löschen",
                                     "Eigene Vorlage entfernen (Clips in Shows bleiben, "
                                     "sie tragen eine Kopie).")
        self.oeffnen_knopf.clicked.connect(weak_slot(self._oeffnen))
        self.stapeln_knopf.clicked.connect(weak_slot(self._stapeln))
        self.loeschen_knopf.clicked.connect(weak_slot(self._loeschen))
        for k in (self.oeffnen_knopf, self.stapeln_knopf, self.loeschen_knopf):
            rechts.addWidget(k)
        rechts.addStretch(1)
        lay.addLayout(rechts, 2)
        self.neu_laden()

    def filter_setzen(self, art: str) -> None:
        self.filter = art
        k = self.filter_knoepfe.get(art)
        if k is not None:
            k.setChecked(True)
        self.neu_laden()

    def neu_laden(self) -> None:
        for k in self.kacheln:
            self._gruppe.removeButton(k)
            k.setParent(None)
            k.deleteLater()
        self.kacheln = []
        liste = V.alle(self.filter)
        spalten = 4
        for i, v in enumerate(liste):
            k = VorlagenKachel(v)
            self._gruppe.addButton(k)
            k.clicked.connect(weak_slot(self.waehlen, k))
            self._raster.addWidget(k, i // spalten, i % spalten)
            self.kacheln.append(k)
        if not liste:
            self.hinweis.setText(
                {"text": "Noch keine Text-Vorlagen — die Text-Ebene kommt mit "
                         "VJ-9. Bis dahin: Text-Plätze des Bildschirms (Bildschirm-"
                         "Dialog).",
                 "meine": "Noch keine eigenen Vorlagen — im Editor „Als Vorlage "
                          "merken“."}.get(self.filter, "Keine Vorlagen dieser Art."))
        else:
            self.hinweis.setText("")
        gew = next((k for k in self.kacheln if self.gewaehlt is not None
                    and k.vorlage.schluessel == self.gewaehlt.schluessel
                    and k.vorlage.eingebaut == self.gewaehlt.eingebaut), None)
        if gew is None and self.kacheln:
            gew = self.kacheln[0]
        if gew is not None:
            self.waehlen(gew)
        else:
            self.gewaehlt = None
            self._knoepfe()
        if self.isVisible():
            beat = self._beat()
            for k in self.kacheln:
                k.rechnen(beat)

    def waehlen(self, kachel: VorlagenKachel) -> None:
        kachel.setChecked(True)
        self.gewaehlt = kachel.vorlage
        v = kachel.vorlage
        self.beschreibung.setText(f"<b>{v.name}</b><br>{v.beschreibung}<br>"
                                  f"{V.kosten(v.daten).text}")
        self._gross_cache = None
        self._knoepfe()

    def _knoepfe(self) -> None:
        da = self.gewaehlt is not None
        self.oeffnen_knopf.setEnabled(da)
        self.stapeln_knopf.setEnabled(da)
        self.loeschen_knopf.setEnabled(da and not self.gewaehlt.eingebaut)

    def _beat(self) -> float:
        ed = self._editor()
        return ed.beat() if ed is not None else 0.0

    def ticken(self, beat: float) -> None:
        """Reihum wenige Kacheln + die grosse Vorschau (gedrosselt)."""
        leer = [k for k in self.kacheln if k.bild is None]
        if leer:                         # erstes Zeigen: alle einmal
            for k in leer:
                k.rechnen(beat)
        elif self.kacheln:
            for _ in range(min(KACHELN_JE_TAKT, len(self.kacheln))):
                self._reihum = (self._reihum + 1) % len(self.kacheln)
                self.kacheln[self._reihum].rechnen(beat)
        if self.gewaehlt is not None:
            if getattr(self, "_gross_cache", None) is None:
                from src.core.vj import ebenen
                self._gross_cache = ebenen.ErzeugerCache()
            self.vorschau.setzen(_rechnen(self.gewaehlt.daten, GROSS, beat,
                                          self._gross_cache),
                                 f"Beat {beat % 16 + 1:4.1f}")

    def _oeffnen(self) -> None:
        ed = self._editor()
        if ed is not None and self.gewaehlt is not None:
            ed.auswahl_oeffnen(self.gewaehlt)

    def _stapeln(self) -> None:
        ed = self._editor()
        if ed is not None and self.gewaehlt is not None:
            ed.stapeln_mit(self.gewaehlt)

    def _loeschen(self) -> None:
        if self.gewaehlt is not None and V.meine_loeschen(self.gewaehlt):
            self.gewaehlt = None
            self.neu_laden()


# ── Editor ─────────────────────────────────────────────────────────────────

class EbenenZeile(QFrame):
    """Eine Zeile des Ebenen-Stapels."""

    def __init__(self, ansicht: VjEditorView, i: int, parent=None):
        super().__init__(parent)
        self.i = i
        a = ansicht.arbeit
        e = a.daten.ebenen[i]
        self.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QGridLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.waehlen = _knopf(f"{i + 1}", "Diese Ebene im Inspektor bearbeiten.",
                              checkbar=True)
        self.waehlen.setChecked(ansicht.ebene_i == i)
        self.waehlen.setMaximumWidth(max(TOUCH_PX if _touch() else 34, 34))
        self.inhalt = _combo("Inhalt der Ebene (Katalog).")
        for k in katalog.INHALTE:
            if k.schluessel != "schwarz":
                self.inhalt.addItem(k.name, k.schluessel)
        blk = e.bloecke[0] if e.bloecke else None
        self.inhalt.setCurrentIndex(max(0, self.inhalt.findData(
            blk.erzeuger if blk else "tunnel")))
        self.misch = _combo("Mischmodus: wie die Ebene auf den unteren liegt.")
        for m in MISCHMODI:
            self.misch.addItem(MISCH_NAMEN.get(m, m), m)
        self.misch.setCurrentIndex(max(0, self.misch.findData(e.mischmodus)))
        self.misch.setEnabled(i > 0)
        self.misch.setMinimumWidth(120)
        self.an = _knopf("an" if not e.aus else "aus", "Ebene ein-/ausblenden.",
                         checkbar=True)
        self.an.setChecked(not e.aus)
        self.sperre = _knopf("🔒", "Remix-Sperre: Remix lässt diese Ebene unverändert.",
                             checkbar=True)
        self.sperre.setChecked(e.gesperrt_remix)
        self.weg = _knopf("✕", "Ebene entfernen (Rückgängig mit ↶).")
        self.weg.setEnabled(len(a.daten.ebenen) > 1)
        lay.addWidget(self.waehlen, 0, 0, 2, 1)
        lay.addWidget(self.inhalt, 0, 1, 1, 3)
        lay.addWidget(self.misch, 1, 1)
        lay.addWidget(self.an, 1, 2)
        lay.addWidget(self.sperre, 1, 3)
        lay.addWidget(self.weg, 0, 4, 2, 1)
        self.waehlen.clicked.connect(weak_slot(ansicht.ebene_waehlen, i))
        self.inhalt.activated.connect(weak_slot(ansicht._inhalt_gewaehlt, i))
        self.misch.activated.connect(weak_slot(ansicht._misch_gewaehlt, i))
        self.an.toggled.connect(weak_slot_fwd(ansicht._an_gewaehlt, i))
        self.sperre.toggled.connect(weak_slot_fwd(ansicht._sperre_gewaehlt, i))
        self.weg.clicked.connect(weak_slot(ansicht.ebene_entfernen, i))


class FeldZeile(QWidget):
    """Inspektor-Zeile: Wert + „+ Beat“-Chip (Form, Rate, Tiefe)."""

    def __init__(self, ansicht: VjEditorView, f: V.Feld, parent=None):
        super().__init__(parent)
        self.feld = f
        e = ansicht.arbeit.ebene(ansicht.ebene_i)
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        titel = QLabel(f.titel)
        titel.setToolTip(f.tipp)
        self.wert = QDoubleSpinBox()
        self.wert.setRange(f.von, f.bis)
        self.wert.setSingleStep(f.schritt)
        self.wert.setDecimals(0 if f.schritt >= 1 else 2)
        self.wert.setValue(V.wert_lesen(e, f.name, ansicht.block_k))
        self.wert.setToolTip(f.tipp)
        self.wert.setMinimumHeight(30)
        touch_ziel(self.wert)
        self.wert.editingFinished.connect(weak_slot(ansicht._wert_gesetzt, self))
        lay.addWidget(titel, 0, 0)
        lay.addWidget(self.wert, 0, 1)
        self.chip = None
        self.form = self.rate = self.tiefe = None
        if not f.beat:
            return
        mod = V.beat_lesen(e, f.name, ansicht.block_k)
        self.chip = _knopf("+ Beat", f"„{f.titel}“ im Beat bewegen (Modulator): "
                           "Form, Rate in Beats, Tiefe.", checkbar=True)
        self.chip.setChecked(mod is not None)
        lay.addWidget(self.chip, 0, 2)
        self.chip.toggled.connect(weak_slot(ansicht._beat_geaendert, self))
        if mod is None:
            return
        self.form = _combo("Form des Beat-Modulators.")
        for q in V.BEAT_FORMEN:
            self.form.addItem(V.FORM_NAMEN[q], q)
        if self.form.findData(mod.quelle) < 0:
            self.form.addItem(V.FORM_NAMEN.get(mod.quelle, mod.quelle), mod.quelle)
        self.form.setCurrentIndex(self.form.findData(mod.quelle))
        self.rate = _combo("Ein Zyklus dauert so viele Beats.")
        for r in V.BEAT_RATEN:
            self.rate.addItem(f"{r:g} Beat" if r <= 1 else f"{r:g} Beats", r)
        ri = self.rate.findData(mod.teiler)
        if ri < 0:
            self.rate.addItem(f"{mod.teiler:g} Beats", mod.teiler)
            ri = self.rate.count() - 1
        self.rate.setCurrentIndex(ri)
        self.tiefe = QSlider(Qt.Orientation.Horizontal)
        self.tiefe.setRange(0, 100)
        self.tiefe.setValue(int(round(mod.tiefe * 100)))
        self.tiefe.setToolTip("Tiefe der Modulation (0 = aus, 100 % = ganz).")
        self.tiefe.setMinimumHeight(30)
        touch_ziel(self.tiefe)
        lay.addWidget(self.form, 1, 0)
        lay.addWidget(self.rate, 1, 1)
        lay.addWidget(self.tiefe, 1, 2)
        self.form.activated.connect(weak_slot(ansicht._beat_geaendert, self))
        self.rate.activated.connect(weak_slot(ansicht._beat_geaendert, self))
        self.tiefe.sliderReleased.connect(weak_slot(ansicht._beat_geaendert, self))


class VjEditorView(QWidget):
    """Der VJ-Editor: Vorlagen und Clip-Editor in einer Ansicht."""

    def __init__(self, state=None, parent=None, *, uhr=None):
        super().__init__(parent)
        if state is None:
            from src.core.app_state import get_state
            state = get_state()
        self._state = state
        self._uhr = uhr
        self._takt_quelle = None
        self.arbeit = Arbeitskopie(V.EINGEBAUT[0].kopie(), V.EINGEBAUT[0].name)
        self.arbeit._gespeichert = ""
        self.ebene_i = 0
        #: VJ-9: gewaehlter Block (Index in der Ebene ``ebene_i``) und
        #: gewaehlter Uebergang ``(ebene, an_beat)``.
        self.block_k = 0
        self.uebergang_wahl: tuple | None = None
        self._lied_liste: list = []
        self._vorschau_cache = None
        self._zeilen: list[EbenenZeile] = []
        self.feld_zeilen: list[FeldZeile] = []
        self._bauen()
        self._takt = QTimer(self)
        self._takt.setInterval(TAKT_MS)
        self._takt.timeout.connect(weak_slot(self._ticken))
        try:
            from src.core.sync import SyncEvent, get_sync
            get_sync().subscribe_widget(SyncEvent.SHOW_LOADED, self,
                                        weak_slot(self._show_geladen))
        except Exception as e:
            print(f"[vj_editor] sync subscribe error: {e}")
        self.auffrischen()

    # ── Aufbau ──────────────────────────────────────────────────────────────
    def _bauen(self) -> None:
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(6, 6, 6, 6)
        kopf = QHBoxLayout()
        self.reiter_vorlagen = _knopf("Vorlagen", "Vorlagen-Galerie.", checkbar=True)
        self.reiter_editor = _knopf("Editor", "Den Clip bearbeiten.", checkbar=True)
        g = QButtonGroup(self)
        g.addButton(self.reiter_vorlagen)
        g.addButton(self.reiter_editor)
        self.reiter_vorlagen.setChecked(True)
        self.reiter_vorlagen.clicked.connect(weak_slot(self.seite, 0))
        self.reiter_editor.clicked.connect(weak_slot(self.seite, 1))
        kopf.addWidget(self.reiter_vorlagen)
        kopf.addWidget(self.reiter_editor)
        self.titel = QLabel("")
        kopf.addWidget(self.titel, 1)
        self.dirty_lbl = QLabel("● ungespeichert")
        self.dirty_lbl.setToolTip("Die Arbeitskopie weicht vom gespeicherten Clip ab.")
        kopf.addWidget(self.dirty_lbl)
        aussen.addLayout(kopf)
        self.stapel = QStackedWidget()
        self.galerie = Galerie(self)
        self.stapel.addWidget(self.galerie)
        self.stapel.addWidget(self._editor_seite())
        aussen.addWidget(self.stapel, 1)
        self.meldung = QLabel("")
        self.meldung.setWordWrap(True)
        aussen.addWidget(self.meldung)

    def _editor_seite(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        leiste = QHBoxLayout()
        self.name_feld = QLineEdit()
        self.name_feld.setToolTip("Name des Clips (erscheint auf der Kachel).")
        self.name_feld.setMinimumHeight(30)
        touch_ziel(self.name_feld)
        self.name_feld.editingFinished.connect(weak_slot(self._name_gesetzt))
        self.laenge = _combo("Länge des Clips (Schleife).")
        for beats in (4, 8, 16, 32, 64):
            self.laenge.addItem(f"{beats // 4} Takt" + ("e" if beats > 4 else ""),
                                float(beats))
        self.laenge.activated.connect(weak_slot(self._laenge_gewaehlt))
        self.undo_knopf = _knopf("↶", "Rückgängig (im Editor).")
        self.redo_knopf = _knopf("↷", "Wiederholen (im Editor).")
        self.remix_knopf = _knopf("🎲 Remix", "Nicht gesperrte Ebenen neu würfeln "
                                  "(Farben, Tempo, Mischung, Beat-Formen).")
        self.remix_zurueck_knopf = _knopf("Remix zurück",
                                          "Den Stand vor dem letzten Remix genau "
                                          "wiederherstellen.")
        self.platz = QSpinBox()
        self.platz.setRange(0, 255)
        self.platz.setSpecialValueText("Platz: frei")
        self.platz.setPrefix("Platz ")
        self.platz.setToolTip("Clip-Bank-Platz zum Speichern (frei = der nächste "
                              "neue Platz).")
        self.platz.setMinimumHeight(30)
        touch_ziel(self.platz)
        self.speichern_knopf = _knopf("Speichern", "Clip in die Show (Clip-Bank) "
                                      "speichern — danach im Live-Raster startbar.")
        self.vorlage_knopf = _knopf("Als Vorlage merken",
                                    "Als eigene Vorlage („Meine“) für alle Shows "
                                    "auf diesem Rechner ablegen.")
        self.undo_knopf.clicked.connect(weak_slot(self.rueckgaengig))
        self.redo_knopf.clicked.connect(weak_slot(self.wiederholen))
        self.remix_knopf.clicked.connect(weak_slot(self.remix))
        self.remix_zurueck_knopf.clicked.connect(weak_slot(self.remix_zurueck))
        self.speichern_knopf.clicked.connect(weak_slot(self.speichern))
        self.vorlage_knopf.clicked.connect(weak_slot(self.als_vorlage))
        for x in (self.name_feld, self.laenge, self.undo_knopf, self.redo_knopf,
                  self.remix_knopf, self.remix_zurueck_knopf, self.platz,
                  self.speichern_knopf, self.vorlage_knopf):
            leiste.addWidget(x)
        lay.addLayout(leiste)
        mitte = QHBoxLayout()
        links = QVBoxLayout()
        links.addWidget(QLabel("<b>Ebenen</b> (oben liegt oben)"))
        self.ebenen_box = QVBoxLayout()
        links.addLayout(self.ebenen_box)
        self.ebene_neu_knopf = _knopf("+ Ebene", "Weitere Ebene (höchstens 3).")
        self.ebene_neu_knopf.clicked.connect(weak_slot(self.ebene_neu))
        self.stapeln_knopf = _knopf("Stapeln mit …", "Eine Vorlage als weitere "
                                    "Ebene wählen (Galerie).")
        self.stapeln_knopf.clicked.connect(weak_slot(self.seite, 0))
        links.addWidget(self.ebene_neu_knopf)
        links.addWidget(self.stapeln_knopf)
        links.addStretch(1)
        lw = QWidget()
        lw.setLayout(links)
        lw.setMinimumWidth(300)
        mitte.addWidget(lw, 2)
        self.vorschau = Bildflaeche(QSize(320, 200))
        self.vorschau.setToolTip("Vorschau im Beat — ohne DMX, ohne Ausgabe.")
        self.vorschau.setMaximumHeight(380)
        mv = QVBoxLayout()
        mv.addWidget(self.vorschau, 1)
        self.kosten_lbl = QLabel("")
        self.kosten_lbl.setToolTip("Geschätzte Renderzeit je Bild bei Full-HD "
                                   "(Budget 40 ms bei 25 Bildern/s).")
        mv.addWidget(self.kosten_lbl)
        makro_lay = QGridLayout()
        self.makro_regler: list[QSlider] = []
        self.makro_namen: list[QLabel] = []
        for i in range(V.MAKRO_ANZAHL):
            name = QLabel("")
            r = QSlider(Qt.Orientation.Horizontal)
            r.setRange(0, 100)
            r.setMinimumHeight(30)
            r.setToolTip("Makro: ein Regler fährt mehrere Parameter zugleich "
                         "(Dial-Range).")
            touch_ziel(r)
            r.sliderReleased.connect(weak_slot(self._makro_bewegt, i))
            makro_lay.addWidget(name, i // 2, (i % 2) * 2)
            makro_lay.addWidget(r, i // 2, (i % 2) * 2 + 1)
            self.makro_regler.append(r)
            self.makro_namen.append(name)
        mv.addLayout(makro_lay)
        mv.addStretch(1)
        self._mitte_v = mv
        mitte.addLayout(mv, 3)
        rechts = QVBoxLayout()
        self.inspektor_titel = QLabel("")
        rechts.addWidget(self.inspektor_titel)
        self.inspektor = QVBoxLayout()
        rechts.addLayout(self.inspektor)
        rechts.addStretch(1)
        rw = QWidget()
        rw.setLayout(rechts)
        rw.setMinimumWidth(300)
        mitte.addWidget(rw, 2)
        self._links, self._rechts = lw, rw
        lay.addLayout(mitte, 1)
        lay.addLayout(self._zeitleiste_leiste())
        self.zeitleiste = ZeitleisteFlaeche(self)
        lay.addWidget(self.zeitleiste)
        return w

    def _zeitleiste_leiste(self) -> QGridLayout:
        """VJ-9: Werkzeuge der Zeitleiste (zwei Zeilen)."""
        g = QGridLayout()
        self.raster_wahl = _combo("Raster: Blöcke rasten beim Ziehen hier ein "
                                  "(„1 Takt“ folgt mit Lied den Taktmarken des Lieds).")
        for k, name, _b in Z.RASTER:
            self.raster_wahl.addItem(f"Raster {name}", k)
        self.raster_wahl.setCurrentIndex(self.raster_wahl.findData(Z.RASTER_STANDARD))
        self.raster_wahl.activated.connect(weak_slot(self._raster_gewaehlt))
        self.teilen_knopf = _knopf("✂ Teilen", "Gewählten Block am Abspielkopf teilen "
                                   "(auf das Raster gerundet).")
        self.dupl_knopf = _knopf("⧉ Duplizieren", "Kopie direkt hinter den Block.")
        self.block_weg_knopf = _knopf("🗑 Block", "Gewählten Block löschen "
                                      "(Rückgängig mit ↶).")
        self.ueb_art = _combo("Art des Übergangs am Anfang des gewählten Blocks.")
        for k, name in UEB_NAMEN.items():
            self.ueb_art.addItem(name, k)
        self.ueb_dauer = _combo("Länge des Übergangs (mittig auf der Blockgrenze).")
        for d in (0.5, 1.0, 2.0, 4.0):
            self.ueb_dauer.addItem(f"{d:g} Beat" + ("s" if d > 1 else ""), d)
        self.ueb_dauer.setCurrentIndex(1)
        self.ueb_knopf = _knopf("+ Übergang", "Übergang an den Anfang des gewählten "
                                "Blocks legen (zwischen ihm und dem Block davor).")
        self.ueb_weg_knopf = _knopf("✕ Übergang", "Gewählten Übergang entfernen.")
        self.lied_wahl = _combo("Lied-Raster: Takt- und Abschnittsmarken aus der "
                                "Lied-Analyse (BPM-Generator). Ohne Lied: 4/4.")
        self.lied_wahl.activated.connect(weak_slot(self._lied_gewaehlt))
        self.abschnitte_knopf = _knopf("✂ Auf Abschnitte", "Alle Blöcke an den "
                                       "Abschnittsgrenzen des Lieds teilen "
                                       "(ein Rückgängig-Schritt).")
        self.gross_knopf = _knopf("⤢", "Großansicht: Ebenen-Stapel und Makros "
                                  "ausblenden, Vorschau und Zeitleiste groß.",
                                  checkbar=True)
        self.teilen_knopf.clicked.connect(weak_slot(self.block_teilen))
        self.dupl_knopf.clicked.connect(weak_slot(self.block_duplizieren))
        self.block_weg_knopf.clicked.connect(weak_slot(self.block_loeschen))
        self.ueb_knopf.clicked.connect(weak_slot(self.uebergang_setzen))
        self.ueb_weg_knopf.clicked.connect(weak_slot(self.uebergang_entfernen))
        self.abschnitte_knopf.clicked.connect(weak_slot(self.auf_abschnitte))
        self.gross_knopf.toggled.connect(weak_slot_fwd(self.gross))
        self.zeitleiste_info = QLabel("")
        for spalte, x in enumerate((self.raster_wahl, self.teilen_knopf, self.dupl_knopf,
                                    self.block_weg_knopf, self.lied_wahl,
                                    self.abschnitte_knopf)):
            g.addWidget(x, 0, spalte)
        for spalte, x in enumerate((self.ueb_art, self.ueb_dauer, self.ueb_knopf,
                                    self.ueb_weg_knopf)):
            g.addWidget(x, 1, spalte)
        g.addWidget(self.zeitleiste_info, 1, 4)
        g.addWidget(self.gross_knopf, 1, 5)
        return g

    # ── Uhr / Takt ──────────────────────────────────────────────────────────
    def beat(self) -> float:
        if self._uhr is not None:
            return float(self._uhr())
        if self._takt_quelle is None:
            from src.core.vj.takt import Takt
            self._takt_quelle = Takt()
        try:
            return float(self._takt_quelle.position())
        except Exception:
            return 0.0

    @abbau_still
    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        self._takt.start()

    @abbau_still
    def hideEvent(self, ev):  # noqa: N802
        super().hideEvent(ev)
        self._takt.stop()

    def _ticken(self) -> None:
        try:
            if not self.isVisible():
                self._takt.stop()
                return
            self.vorschau_rechnen()
        except RuntimeError:
            self._takt.stop()

    def vorschau_rechnen(self, beat: float | None = None) -> None:
        b = self.beat() if beat is None else beat
        if self.stapel.currentIndex() == 0:
            self.galerie.ticken(b)
            return
        if self._vorschau_cache is None:
            from src.core.vj import ebenen
            self._vorschau_cache = ebenen.ErzeugerCache()
        lokal = self.arbeit.daten.lokal(b)
        self.zeitleiste.kopf_setzen(lokal)
        self.vorschau.setzen(_rechnen(self.arbeit.daten, GROSS, b, self._vorschau_cache),
                             f"Takt {int(lokal // 4) + 1} · Beat {lokal % 4 + 1:3.1f}")

    def _show_geladen(self) -> None:
        # Der Clip gehoerte zur alten Show: als neuer Clip weiterbearbeiten.
        self.arbeit.clip_id = None
        self.arbeit.platz = None
        self.arbeit._gespeichert = ""
        self.auffrischen()

    # ── Navigation ──────────────────────────────────────────────────────────
    def seite(self, i: int) -> None:
        self.stapel.setCurrentIndex(i)
        (self.reiter_vorlagen if i == 0 else self.reiter_editor).setChecked(True)
        self.vorschau_rechnen()

    def _darf_verwerfen(self) -> bool:
        if not self.arbeit.dirty or self.arbeit.clip_id is None and \
                not self.arbeit.kann_rueckgaengig():
            return True
        from PySide6.QtWidgets import QMessageBox

        from src.ui.dialog_hilfe import ausfuehren
        box = QMessageBox(QMessageBox.Icon.Question, "VJ-Editor",
                          f"„{self.arbeit.name}“ ist nicht gespeichert. Verwerfen?",
                          QMessageBox.StandardButton.Discard
                          | QMessageBox.StandardButton.Cancel, self)
        return ausfuehren(box) == QMessageBox.StandardButton.Discard

    def auswahl_oeffnen(self, vorlage: V.Vorlage) -> None:
        """„Öffnen & anpassen“: Kopie der Vorlage als neue Arbeitskopie."""
        if not self._darf_verwerfen():
            return
        self.arbeit = Arbeitskopie.aus_vorlage(vorlage)
        self.ebene_i = self.block_k = 0
        self.uebergang_wahl = None
        self._vorschau_cache = None
        self.meldung.setText(f"Kopie von „{vorlage.name}“ — Speichern legt sie "
                             "in die Clip-Bank der Show.")
        self.auffrischen()
        self.seite(1)

    def clip_oeffnen(self, clip_id: int) -> bool:
        if self.arbeit.clip_id == clip_id:
            self.seite(1)
            return True
        if not self._darf_verwerfen():
            return False
        a = Arbeitskopie.aus_clip(self._state, clip_id)
        if a is None:
            self.meldung.setText(f"Clip {clip_id} gibt es in dieser Show nicht.")
            return False
        self.arbeit = a
        self.ebene_i = self.block_k = 0
        self.uebergang_wahl = None
        self._vorschau_cache = None
        self.meldung.setText("")
        self.auffrischen()
        self.seite(1)
        return True

    def stapeln_mit(self, vorlage: V.Vorlage) -> bool:
        if not self.arbeit.stapeln(vorlage):
            self.meldung.setText(f"Höchstens {MAX_EBENEN} Ebenen — erst eine "
                                 "entfernen.")
            return False
        self.ebene_i = len(self.arbeit.daten.ebenen) - 1
        self.meldung.setText(f"„{vorlage.name}“ als Ebene {self.ebene_i + 1} "
                             "gestapelt (Addieren).")
        self._geaendert()
        self.seite(1)
        return True

    # ── Anzeige ─────────────────────────────────────────────────────────────
    def auffrischen(self) -> None:
        a = self.arbeit
        self.ebene_i = max(0, min(self.ebene_i, len(a.daten.ebenen) - 1))
        self.titel.setText(f"<b>{a.name}</b>" + (f" · Platz {a.platz}" if a.platz
                                                  else " · noch nicht in der Show"))
        self.dirty_lbl.setVisible(a.dirty)
        if self.name_feld.text() != a.name:
            self.name_feld.setText(a.name)
        self.laenge.setCurrentIndex(max(0, self.laenge.findData(a.daten.laenge_beats)))
        self.undo_knopf.setEnabled(a.kann_rueckgaengig())
        self.redo_knopf.setEnabled(a.kann_wiederholen())
        self.remix_zurueck_knopf.setEnabled(a.kann_remix_zurueck())
        self.platz.setValue(a.platz or 0)
        self.platz.setEnabled(a.clip_id is None)
        self.ebene_neu_knopf.setEnabled(len(a.daten.ebenen) < MAX_EBENEN)
        self.stapeln_knopf.setEnabled(len(a.daten.ebenen) < MAX_EBENEN)
        self.galerie.stapeln_knopf.setEnabled(
            self.galerie.gewaehlt is not None and len(a.daten.ebenen) < MAX_EBENEN)
        self.kosten_lbl.setText("Kosten: " + a.kosten().text)
        for m, r, n in zip(V.makros(a.daten), self.makro_regler, self.makro_namen):
            n.setText(m.name)
            r.setEnabled(bool(m.ziele))
            r.blockSignals(True)
            r.setValue(int(round(m.wert * 100)))
            r.blockSignals(False)
        self._zeitleiste_auffrischen()
        layout_leeren(self.ebenen_box)
        self._zeilen = [EbenenZeile(self, i) for i in reversed(range(len(a.daten.ebenen)))]
        for z in self._zeilen:
            self.ebenen_box.addWidget(z)
        self._inspektor_bauen()

    def _inspektor_bauen(self) -> None:
        layout_leeren(self.inspektor)
        e = self.arbeit.ebene(self.ebene_i)
        if e is None:
            return
        blk = e.bloecke[self.block_k] if 0 <= self.block_k < len(e.bloecke) else None
        erz = blk.erzeuger if blk else "schwarz"
        k = katalog.nach_schluessel(erz)
        wo = (f" · Block {self.block_k + 1}/{len(e.bloecke)} "
              f"(Beat {blk.start_beat:g}–{blk.ende_beat:g})"
              if blk is not None and len(e.bloecke) > 1 else "")
        self.inspektor_titel.setText(f"<b>Inspektor</b> — Ebene {self.ebene_i + 1}: "
                                     f"{k.name if k else erz}{wo}")
        self.feld_zeilen: list[FeldZeile] = []
        for f in V.felder(erz):
            z = FeldZeile(self, f)
            self.feld_zeilen.append(z)
            self.inspektor.addWidget(z)
        if V.nutzt_farben(erz):
            self.palette_wahl = _combo("Farbpalette der Ebene — nur der Farbton; "
                                       "die Helligkeit bleibt bei Dimmer und Master.")
            self.palette_wahl.addItem("Palette …", None)
            for name, _ in V.PALETTEN:
                self.palette_wahl.addItem(name, name)
            self.palette_wahl.activated.connect(weak_slot(self._palette_gewaehlt))
            self.inspektor.addWidget(self.palette_wahl)
        if V.nutzt_medium(erz):
            self._medium_inspektor(blk)

    def _medium_inspektor(self, blk) -> None:
        """VJ-6: Video aus den importierten Medien waehlen + Zeitmodus."""
        from src.core.vj import medien, video
        wert = str(blk.param.get("medien", ""))
        h = medien.hash_aus(wert)
        info = medien.info_laden(h) if h else None
        self.medium_knopf = _knopf("🎞 Video wählen …",
                                   "Video aus den importierten Medien wählen oder "
                                   "neu importieren (Vorschau, 720p-Proxy).")
        self.medium_knopf.clicked.connect(weak_slot(self.medium_waehlen))
        self.inspektor.addWidget(self.medium_knopf)
        self.medium_feld = QLineEdit("" if h else wert)
        self.medium_feld.setPlaceholderText(
            f"Video: {info.name}" if info else
            ("Video fehlt im Medien-Ordner" if h else "oder Bild/GIF: Name im Medien-Ordner"))
        self.medium_feld.setToolTip("Bild/GIF aus dem Medien-Ordner (Name). Fehlt die "
                                    "Datei, bleibt die Ebene schwarz.")
        self.medium_feld.setMinimumHeight(30)
        touch_ziel(self.medium_feld)
        self.medium_feld.editingFinished.connect(weak_slot(self._medium_gesetzt))
        self.inspektor.addWidget(self.medium_feld)
        self.zeitmodus_wahl = _combo("Wie das Video zur Musik läuft: Echtzeit, Länge auf "
                                     "N Beats strecken (Ende auf der Eins), Neustart je "
                                     "N Beats, Standbild. Gilt für importierte Videos.")
        for k in video.ZEITMODI:
            self.zeitmodus_wahl.addItem(video.ZEITMODUS_NAMEN[k], k)
        modus = blk.param.get("zeitmodus")
        self.zeitmodus_wahl.setCurrentIndex(max(0, self.zeitmodus_wahl.findData(
            modus if modus in video.ZEITMODI else "echtzeit")))
        self.zeitmodus_wahl.activated.connect(weak_slot(self._zeitmodus_gewaehlt))
        self.inspektor.addWidget(self.zeitmodus_wahl)
        self.zeit_beats_wahl = _combo("N Beats für Strecken bzw. Neustart (4 = ein Takt).")
        for n in (1, 2, 4, 8, 16, 32, 64):
            self.zeit_beats_wahl.addItem(f"{n} Beats", float(n))
        aktuell = blk.param.get("zeit_beats",
                                video.STANDARD_BEATS.get(modus or "", 16.0))
        i = self.zeit_beats_wahl.findData(float(aktuell)) \
            if isinstance(aktuell, (int, float)) else -1
        self.zeit_beats_wahl.setCurrentIndex(i if i >= 0 else 4)
        self.zeit_beats_wahl.setVisible(modus in ("strecken", "neustart"))
        self.zeit_beats_wahl.activated.connect(weak_slot(self._zeitmodus_gewaehlt))
        self.inspektor.addWidget(self.zeit_beats_wahl)
        self.halten_wahl = QSpinBox()
        self.halten_wahl.setRange(0, 100)
        self.halten_wahl.setSuffix(" % der Länge")
        self.halten_wahl.setToolTip("Standbild an dieser Stelle des Videos.")
        hb = blk.param.get("halten_bei", 0.0)
        self.halten_wahl.setValue(int(round(100 * hb)) if isinstance(hb, (int, float)) else 0)
        self.halten_wahl.setMinimumHeight(30)
        touch_ziel(self.halten_wahl)
        self.halten_wahl.setVisible(modus == "halten")
        self.halten_wahl.editingFinished.connect(weak_slot(self._zeitmodus_gewaehlt))
        self.inspektor.addWidget(self.halten_wahl)

    def medium_waehlen(self, dialog=None) -> None:
        """Medienauswahl oeffnen (``dialog``: Testhaken, sonst modal)."""
        from src.ui.vj.medien_dialog import MedienDialog
        e = self.arbeit.ebene(self.ebene_i)
        blk = e.bloecke[0] if e is not None and e.bloecke else None
        d = dialog or MedienDialog(self, self._state,
                                   str(blk.param.get("medien", "")) if blk else "")
        if dialog is None and d.exec() != MedienDialog.DialogCode.Accepted:
            d.deleteLater()
            return
        wahl = d.auswahl()
        if dialog is None:
            d.deleteLater()
        if wahl:
            self.arbeit.medium_setzen(self.ebene_i, wahl)
            if blk is not None and "zeitmodus" not in blk.param:
                self.arbeit.medium_param_setzen(self.ebene_i, zeitmodus="strecken",
                                                zeit_beats=16.0)
            self._vorschau_cache = None
            self._geaendert()

    def _zeitmodus_gewaehlt(self, *_a) -> None:
        modus = self.zeitmodus_wahl.currentData()
        werte = {"zeitmodus": modus}
        if modus in ("strecken", "neustart"):
            werte["zeit_beats"] = self.zeit_beats_wahl.currentData()
        if modus == "halten":
            werte["halten_bei"] = self.halten_wahl.value() / 100.0
        self.arbeit.medium_param_setzen(self.ebene_i, **werte)
        self._vorschau_cache = None
        QTimer.singleShot(0, weak_slot(self._geaendert))

    # ── Aenderungen ─────────────────────────────────────────────────────────
    def _geaendert(self) -> None:
        self.auffrischen()
        self.vorschau_rechnen()

    def ebene_waehlen(self, i: int) -> None:
        if i != self.ebene_i:
            self.block_k = 0
        self.ebene_i = i
        self.auffrischen()

    def _inhalt_gewaehlt(self, i: int) -> None:
        zeile = self._zeile(i)
        if zeile is not None:
            self.arbeit.erzeuger_setzen(i, zeile.inhalt.currentData())
            self.ebene_i = i
            self._vorschau_cache = None
            self._geaendert()

    def _misch_gewaehlt(self, i: int) -> None:
        zeile = self._zeile(i)
        if zeile is not None:
            self.arbeit.ebene_setzen(i, mischmodus=zeile.misch.currentData())
            self._geaendert()

    def _an_gewaehlt(self, i: int, an: bool) -> None:
        self.arbeit.ebene_setzen(i, aus=not an)
        self._geaendert()

    def _sperre_gewaehlt(self, i: int, an: bool) -> None:
        self.arbeit.ebene_setzen(i, gesperrt_remix=bool(an))
        self._geaendert()

    def _zeile(self, i: int) -> EbenenZeile | None:
        return next((z for z in self._zeilen if z.i == i), None)

    def ebenen_zeilen(self) -> list[EbenenZeile]:
        return list(self._zeilen)

    def ebene_neu(self) -> None:
        if self.arbeit.ebene_neu():
            self.ebene_i = len(self.arbeit.daten.ebenen) - 1
            self._geaendert()

    def ebene_entfernen(self, i: int) -> None:
        if self.arbeit.ebene_entfernen(i):
            self._vorschau_cache = None
            self._geaendert()

    def _wert_gesetzt(self, zeile: FeldZeile) -> None:
        self.arbeit.wert_setzen(self.ebene_i, zeile.feld.name, zeile.wert.value(),
                                self._block_arg())
        self.dirty_lbl.setVisible(self.arbeit.dirty)
        self.undo_knopf.setEnabled(self.arbeit.kann_rueckgaengig())
        self.kosten_lbl.setText("Kosten: " + self.arbeit.kosten().text)

    def _beat_geaendert(self, zeile: FeldZeile) -> None:
        if zeile.chip is None:
            return
        if not zeile.chip.isChecked():
            self.arbeit.beat_setzen(self.ebene_i, zeile.feld.name, None,
                                    block=self._block_arg())
        elif zeile.form is None:
            self.arbeit.beat_setzen(self.ebene_i, zeile.feld.name, "puls", 1.0, 1.0,
                                    block=self._block_arg())
        else:
            self.arbeit.beat_setzen(self.ebene_i, zeile.feld.name,
                                    zeile.form.currentData(), zeile.rate.currentData(),
                                    zeile.tiefe.value() / 100.0, block=self._block_arg())
        # Neu bauen erst nach dem Signal (die Zeile loest es gerade aus).
        QTimer.singleShot(0, weak_slot(self._geaendert))

    def _makro_bewegt(self, i: int) -> None:
        self.makro_setzen(i, self.makro_regler[i].value() / 100.0)

    def makro_setzen(self, i: int, wert: float) -> None:
        self.arbeit.makro_setzen(i, wert)
        QTimer.singleShot(0, weak_slot(self._geaendert))

    def _palette_gewaehlt(self) -> None:
        name = self.palette_wahl.currentData()
        if name:
            self.arbeit.farben_setzen(self.ebene_i, V._pal(name), self._block_arg())
            self._geaendert()

    def _medium_gesetzt(self) -> None:
        text = self.medium_feld.text().strip()
        e = self.arbeit.ebene(self.ebene_i)
        k = self._block_arg()
        ziele = [] if e is None else (e.bloecke if k is None else e.bloecke[k:k + 1])
        if not text and any(str(b.param.get("medien", "")).startswith("vj:") for b in ziele):
            return               # VJ-6: leeres Namensfeld loescht kein gewaehltes Video
        self.arbeit.medium_setzen(self.ebene_i, text, k)
        self._vorschau_cache = None
        self._geaendert()

    def _name_gesetzt(self) -> None:
        self.arbeit.umbenennen(self.name_feld.text())
        self.auffrischen()

    def _laenge_gewaehlt(self) -> None:
        self.arbeit.laenge_setzen(self.laenge.currentData())
        self._geaendert()

    def rueckgaengig(self) -> None:
        if self.arbeit.rueckgaengig():
            self._vorschau_cache = None
            self._geaendert()

    def wiederholen(self) -> None:
        if self.arbeit.wiederholen():
            self._vorschau_cache = None
            self._geaendert()

    def remix(self, saat: int | None = None) -> None:
        n = self.arbeit.remix(saat)
        self.meldung.setText(f"Remix: {n} Ebene(n) neu gewürfelt." if n else
                             "Alle Ebenen sind gesperrt — nichts zu würfeln.")
        self._geaendert()

    def remix_zurueck(self) -> None:
        if self.arbeit.remix_zurueck():
            self.meldung.setText("Stand vor dem Remix wiederhergestellt.")
            self._vorschau_cache = None
            self._geaendert()

    def speichern(self) -> bool:
        platz = (self.platz.value() or None) if self.arbeit.clip_id is None else None
        self.arbeit.umbenennen(self.name_feld.text())
        try:
            cid, p = self.arbeit.speichern(self._state, platz)
        except ValueError as e:
            self.meldung.setText(f"Nicht gespeichert: {e}")
            return False
        self.meldung.setText(f"Gespeichert auf Platz {p} — im Visual Deck startbar.")
        self.auffrischen()
        return True

    def als_vorlage(self) -> None:
        v = self.arbeit.als_vorlage()
        self.meldung.setText(f"„{v.name}“ unter „Meine“ abgelegt (für alle Shows).")
        if self.galerie.filter == "meine":
            self.galerie.neu_laden()

    # ── Zeitleiste (VJ-9) ───────────────────────────────────────────────────
    def _block_arg(self) -> int | None:
        """Block fuer den Inspektor: mit nur einem Block alle (wie VJ-8),
        sonst genau der gewaehlte."""
        e = self.arbeit.ebene(self.ebene_i)
        if e is None or len(e.bloecke) <= 1:
            return None
        return self.block_k

    def block_wahl(self) -> tuple | None:
        e = self.arbeit.ebene(self.ebene_i)
        if e is None or not 0 <= self.block_k < len(e.bloecke):
            return None
        return (self.ebene_i, self.block_k)

    def block_waehlen(self, i: int, k: int) -> None:
        """Block fuer den Inspektor waehlen (Tipp in der Zeitleiste)."""
        self.ebene_i, self.block_k = int(i), int(k)
        self.uebergang_wahl = None
        self.auffrischen()

    def uebergang_waehlen(self, i: int, an_beat: float) -> None:
        self.uebergang_wahl = (int(i), float(an_beat))
        self.ebene_i = int(i)
        e = self.arbeit.ebene(i)
        u = next((x for x in (e.uebergaenge if e else []) if x.an_beat == an_beat), None)
        if u is not None:
            self.ueb_art.setCurrentIndex(max(0, self.ueb_art.findData(u.art)))
            di = self.ueb_dauer.findData(u.dauer_beats)
            if di >= 0:
                self.ueb_dauer.setCurrentIndex(di)
        self.auffrischen()

    def _bpm(self) -> float:
        try:
            from src.core.engine.tempo_bus import get_tempo_bus_manager
            bus = get_tempo_bus_manager().get("default")
            return float(getattr(bus, "bpm", 0.0) or 0.0)
        except Exception:
            return 0.0

    def _zeitleiste_auffrischen(self) -> None:
        a = self.arbeit
        e = a.ebene(self.ebene_i)
        self.block_k = max(0, min(self.block_k, len(e.bloecke) - 1 if e else 0))
        if self.uebergang_wahl is not None:
            i, an = self.uebergang_wahl
            ee = a.ebene(i)
            if ee is None or not any(u.an_beat == an for u in ee.uebergaenge):
                self.uebergang_wahl = None
        zl = self.zeitleiste
        zl.lied = Z.lied_raster(a.daten.lied, a.daten.laenge_beats, self._bpm(),
                                a.daten.takt_art)
        zl.passend()
        zl.update()
        hat_block = self.block_wahl() is not None
        for k in (self.teilen_knopf, self.dupl_knopf, self.block_weg_knopf,
                  self.ueb_knopf):
            k.setEnabled(hat_block)
        self.ueb_weg_knopf.setEnabled(self.uebergang_wahl is not None)
        self.abschnitte_knopf.setEnabled(bool(zl.lied.abschnitte))
        # Lied-Auswahl: ohne Lied / das Lied des Clips / analysierte Lieder.
        self._lied_liste = [None]
        self.lied_wahl.clear()
        self.lied_wahl.addItem("Ohne Lied (4/4)", 0)
        if a.daten.lied:
            self._lied_liste.append(dict(a.daten.lied))
            self.lied_wahl.addItem(f"♪ {a.daten.lied.get('titel', 'Lied')}",
                                   len(self._lied_liste) - 1)
        for titel, tl in Z.lied_quellen():
            if a.daten.lied and a.daten.lied.get("bpm_timeline") == tl:
                continue
            self._lied_liste.append(Z.lied_aus_timeline(titel, tl))
            self.lied_wahl.addItem(f"Lied: {titel}", len(self._lied_liste) - 1)
        self.lied_wahl.setCurrentIndex(1 if a.daten.lied else 0)
        lr = zl.lied
        if lr.liedgebunden:
            info = (f"♪ liedgebunden: {lr.titel} · {len(lr.takte)} Takte, "
                    f"{len(lr.abschnitte)} Abschnitte")
        else:
            info = "4/4-Raster" + (f" bei {lr.bpm:.0f} BPM" if lr.bpm > 0 else "")
        self.zeitleiste_info.setText(info)

    def _raster_gewaehlt(self) -> None:
        self.zeitleiste.raster = self.raster_wahl.currentData() or Z.RASTER_STANDARD
        self.zeitleiste.update()

    def raster_setzen(self, schluessel: str) -> None:
        i = self.raster_wahl.findData(schluessel)
        if i >= 0:
            self.raster_wahl.setCurrentIndex(i)
            self._raster_gewaehlt()

    def _lied_gewaehlt(self) -> None:
        i = self.lied_wahl.currentData()
        lied = self._lied_liste[i] if isinstance(i, int) and 0 <= i < len(
            self._lied_liste) else None
        self.lied_setzen(lied)

    def lied_setzen(self, lied: dict | None) -> None:
        self.arbeit.lied_setzen(lied)
        self.meldung.setText(f"Clip ist an „{lied.get('titel', 'Lied')}“ gebunden "
                             "(Lied-Raster)." if lied else "Ohne Lied: 4/4-Raster.")
        self._geaendert()

    def block_teilen(self) -> None:
        w = self.block_wahl()
        if w is None:
            return
        beat = self.zeitleiste.einrasten(self.zeitleiste.kopf)
        k = self.arbeit.block_teilen(w[0], w[1], beat)
        if k is None:
            self.meldung.setText("Der Abspielkopf steht nicht im gewählten Block — "
                                 "nichts geteilt.")
            return
        self.block_k = k
        self._vorschau_cache = None
        self._geaendert()

    def block_duplizieren(self) -> None:
        w = self.block_wahl()
        if w is None:
            return
        k = self.arbeit.block_duplizieren(*w)
        if k is None:
            self.meldung.setText("Kein Platz hinter dem Block (Clip-Ende).")
            return
        self.block_k = k
        self._geaendert()

    def block_loeschen(self) -> None:
        w = self.block_wahl()
        if w is not None and self.arbeit.block_loeschen(*w):
            self.block_k = max(0, self.block_k - 1)
            self._vorschau_cache = None
            self._geaendert()

    def uebergang_setzen(self) -> None:
        w = self.block_wahl()
        if w is None:
            return
        b = self.arbeit.block(*w)
        if b.start_beat <= 0.0:
            self.meldung.setText("Ein Übergang braucht einen Block davor — den Block "
                                 "erst verschieben oder teilen.")
            return
        if self.arbeit.uebergang_setzen(w[0], b.start_beat, self.ueb_art.currentData(),
                                        self.ueb_dauer.currentData()):
            self.uebergang_wahl = (w[0], b.start_beat)
            self._geaendert()

    def uebergang_entfernen(self) -> None:
        if self.uebergang_wahl is not None and self.arbeit.uebergang_entfernen(
                *self.uebergang_wahl):
            self.uebergang_wahl = None
            self._geaendert()

    def auf_abschnitte(self) -> None:
        grenzen = [b for b, _ in self.zeitleiste.lied.abschnitte]
        n = self.arbeit.auf_abschnitte_schneiden(grenzen)
        self.meldung.setText(f"✂ {n} Schnitt(e) an Abschnittsgrenzen." if n else
                             "Keine Schnitte nötig.")
        self._vorschau_cache = None
        self._geaendert()

    def gross(self, an: bool) -> None:
        """⤢ Grossansicht: Ebenen-Stapel und Makros aus, Vorschau groesser."""
        self._links.setVisible(not an)
        for w in self.makro_regler + self.makro_namen:
            w.setVisible(not an)
        self.vorschau.setMaximumHeight(16777215 if an else 380)
        self._mitte_v.setStretch(self._mitte_v.count() - 1, 0 if an else 1)
