"""VJ-7: Live-Ansicht „Visual Deck“ und Programmer-Reiter „Bildschirm“.

Bedienvorlage: Reiter „Live“ des Endkonzept-Mockups (06.12.2026). Die Logik
steht Qt-frei in :mod:`src.core.vj.live` — hier nur Anzeige und Eingabe.

★ **Jeder Klick erzeugt nur Programmer-Werte** (``vj_clip#k``,
``vj_overlay#k``, Master, Bereichs-Dimmer, Farbe/Strobe beim Halten von
Weiss/Stotter). „⚡ Jetzt“ aendert nur den Zeitpunkt, „Schwarz“ haelt die
Bildschirm-Schwarz-Schicht (VJ-1f) — beide schreiben nichts und koennen
Blackout/Grand-Master nicht aushebeln.

Aufbau (Live-Ansicht):

* Leiste: Deck (je Bildschirm oder alle gemeinsam), Seite, Fang, Legato,
  ⚡ Jetzt, Party-Modus.
* Bereichskarte: welche Bereiche (B1 … Bn) ein Tipp trifft, mehrfach.
* Raster: Zeilen *Clip* und *Overlay* × sechs Look-Spalten mit
  ▶-Spaltenknopf. Kachel: Vorschaubild, Name, Art, Platz, Laenge,
  Countdown-Ring bis zum Fangpunkt.
* Rechts: Master, Bereichs-Dimmer, Weiss/Schwarz/Stotter, Autopilot
  (16 Schritte im Beat-Raster, Folge = Saat, haelt bei jedem Eingriff an),
  Look → Cue, Look → Palette und „Als Palette speichern“ (VJ-19).

Die Anzeige laeuft ueber einen Takt (~12 Hz), nur solange die Ansicht zu
sehen ist (VIZ-70).
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget,
)

from src.core.vj import live as L
from src.ui.abbau import abbau_still
from src.ui.weak_slots import weak_slot, weak_slot_fwd

#: Mindestgroesse eines Bedienziels im Touch-Modus.
TOUCH_PX = 44
#: Kachelgroessen (normal / Party).
KACHEL = QSize(150, 130)
KACHEL_PARTY = QSize(180, 160)
#: Vorschaubild (klein, einmal je Bank-Stand gerechnet).
VORSCHAU = (96, 54)
#: Anzeige-Takt in ms.
TAKT_MS = 80


def _touch() -> bool:
    try:
        from src.ui.touch_keyboard import is_touch_mode
        return bool(is_touch_mode())
    except Exception:
        return False


def touch_ziel(*widgets) -> None:
    """Im Touch-Modus mindestens 44 × 44 px (Maus bleibt wie sie ist)."""
    if not _touch():
        return
    for w in widgets:
        if w is not None:
            w.setMinimumSize(max(TOUCH_PX, w.minimumWidth()),
                             max(TOUCH_PX, w.minimumHeight()))


def vorschau_bild(clip, beat: float = 2.0) -> QImage | None:
    """Kleines Standbild eines Clips (numpy -> QImage, eigene Kopie)."""
    if clip is None:
        return None
    try:
        from src.core.vj import ebenen
        b, h = VORSCHAU
        px = ebenen.clip_bild(clip, b, h, beat, cache=ebenen.ErzeugerCache())
        px = px.copy(order="C")
        return QImage(px.data, b, h, 3 * b, QImage.Format.Format_RGB888).copy()
    except Exception as e:
        from src.core.diagnose_log import melde_still
        melde_still("vj.live.vorschau", e)
        return None


class KachelKnopf(QAbstractButton):
    """Eine Kachel des Rasters (selbst gezeichnet). ``gedrueckt``/
    ``losgelassen`` fuer Gate-Kacheln, ``clicked`` fuer den Tipp.

    VJ-8: Rechtsklick -> Menue „Bearbeiten“ (Signal ``bearbeiten`` mit dem
    Platz). VJ-18: am Finger oeffnet langes Druecken dasselbe Menue — nur
    bei Tipp-Kacheln (normal/toggle). Ihr Start haengt an ``clicked``; nach
    dem Menue loest ``ziehen_scrollen`` den Druck ohne ``clicked``, der Clip
    startet also NICHT. Ein kurzer Tipp startet wie bisher. Gate-Kacheln
    reagieren schon auf ``pressed`` und bleiben Halte-Tasten
    (:meth:`halte_taste`): Halten ist dort das Gate, kein Menue — Bearbeiten
    per Rechtsklick oder „✎ Editor“. Im Party-Modus gibt es kein Menue,
    weder am Finger noch per Rechtsklick (Live-Schutz: grosse Kacheln, nur
    spielen; ein versehentliches Menue mitten in der Show soll nicht
    aufgehen). Bearbeiten: Party-Modus aus, dann Rechtsklick/„✎ Editor“."""

    bearbeiten = Signal(int)

    def __init__(self, spur: str, spalte: int, parent=None):
        super().__init__(parent)
        self.spur = spur
        self.spalte = spalte
        self.kachel: L.Kachel | None = None
        self.bild: QImage | None = None
        self.laeuft = False
        self.anteil: float | None = None      # Countdown 0..1 (None = keiner)
        self.rest: float | None = None
        self.party = False
        #: VJ-18/VJ-19: Rueckruf ``() -> bool`` — True = gerade kein Menue
        #: (VC-Clip-Launcher: Bearbeiten-Modus, Touch-Sperre).
        self.menue_gesperrt = None
        #: VJ-19: True = die Kachel entscheidet selbst ueber ihr Langdruck-
        #: Menue, auch wenn ein Vorfahr (VC-Flaeche im Spielbetrieb) keins
        #: erlaubt (``ziehen_scrollen.lang_druck_menue_moeglich``).
        self.menue_vor_eltern = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.groesse(False)

    def groesse(self, party: bool) -> None:
        self.party = bool(party)
        g = KACHEL_PARTY if party else KACHEL
        self.setMinimumSize(g)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        touch_ziel(self)
        self.updateGeometry()

    def setzen(self, kachel: L.Kachel | None, bild: QImage | None) -> None:
        self.kachel, self.bild = kachel, bild
        self.setEnabled(kachel is not None)
        if kachel is None:
            self.setToolTip("Leerer Platz — Clips kommen aus der Clip-Bank "
                            "(✎ Editor: Vorlage öffnen und speichern).")
            self.setAccessibleName(f"{self.spur} {self.spalte + 1}: leer")
        else:
            tipp = {"gate": "Halten: läuft sofort, solange gedrückt.",
                    "toggle": "Tippen: startet auf dem nächsten Fangpunkt; "
                              "nochmal tippen stoppt."}.get(
                kachel.trigger, "Tippen: startet auf dem nächsten Fangpunkt "
                                "(Countdown-Ring).")
            lied = (f"\n♪ Liedgebunden: „{kachel.lied}“ (Raster aus der Lied-Analyse)."
                    if kachel.lied else "")
            self.setToolTip(f"Platz {kachel.platz}: {kachel.name} — "
                            f"{kachel.art}, {kachel.laenge_beats:g} Beats.{lied}\n{tipp}")
            self.setAccessibleName(f"{self.spur} {self.spalte + 1}: {kachel.name}")
        self.update()

    def anzeige(self, laeuft: bool, anteil, rest) -> bool:
        neu = (bool(laeuft), None if anteil is None else round(anteil, 2),
               None if rest is None else round(rest, 1))
        if neu == (self.laeuft, self.anteil, self.rest):
            return False
        self.laeuft, self.anteil, self.rest = neu
        self.update()
        return True

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def _menue_aus(self) -> bool:
        if self.party:
            return True
        fn = self.menue_gesperrt
        if fn is None:
            return False
        try:
            return bool(fn())
        except Exception:
            return True             # im Zweifel kein Menue (Live-Schutz)

    def lang_druck_menue_erlaubt(self) -> bool:
        k = self.kachel
        return k is not None and k.trigger != "gate" and not self._menue_aus()

    def lang_druck_menue_vor_eltern(self) -> bool:
        return bool(self.menue_vor_eltern)

    def halte_taste(self) -> bool:
        """Fuer ``ziehen_scrollen``: nur eine Gate-Kachel ist eine Halte-Taste
        (``pressed`` startet dort sofort). Tipp-Kacheln starten erst mit
        ``clicked`` — langes Druecken darf dort das Menue oeffnen (VJ-18)."""
        k = self.kachel
        return k is not None and k.trigger == "gate"

    def menue_aktionen(self, menue: QMenu) -> None:
        k = self.kachel
        if k is None:
            return
        a = menue.addAction(f"✎ Bearbeiten (Platz {k.platz})")
        a.setToolTip("Clip im VJ-Editor öffnen.")
        a.triggered.connect(weak_slot(self._bearbeiten_melden, k.platz))

    def _bearbeiten_melden(self, platz: int) -> None:
        self.bearbeiten.emit(int(platz))

    @abbau_still
    def contextMenuEvent(self, ev):  # noqa: N802
        if self.kachel is None:
            return
        if self._menue_aus():
            ev.accept()         # VJ-18: Party-Modus = nur spielen, kein Menue
            return
        menue = QMenu(self)
        self.menue_aktionen(menue)
        menue.exec(ev.globalPos())
        menue.deleteLater()

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
            k = self.kachel
            rand = QColor("#3a3a3a")
            if self.laeuft:
                rand = QColor("#4caf50")
            elif self.anteil is not None:
                rand = QColor("#f0c674")
            if self.isDown():
                rand = QColor("#6ab0ff")
            p.setPen(QPen(rand, 3 if (self.laeuft or self.anteil is not None) else 1))
            p.setBrush(QColor("#1e1e1e" if k else "#151515"))
            p.drawRoundedRect(r, 6, 6)
            if k is None:
                p.setPen(QColor("#555"))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, "leer")
                return
            bild_r = r.adjusted(5, 5, -5, -26)
            # 16:9 einpassen (nicht verzerren), oben mittig.
            b = min(bild_r.width(), bild_r.height() * 16 / 9)
            bild_r = QRectF(bild_r.center().x() - b / 2, bild_r.top(), b, b * 9 / 16)
            if self.bild is not None:
                p.drawImage(bild_r, self.bild)
            p.setPen(QColor("#ddd"))
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.drawText(r.adjusted(6, 0, -6, -6), Qt.AlignmentFlag.AlignBottom
                       | Qt.AlignmentFlag.AlignLeft,
                       p.fontMetrics().elidedText(k.name, Qt.TextElideMode.ElideRight,
                                                  int(r.width()) - 40))
            f.setBold(False)
            f.setPointSizeF(max(6.0, f.pointSizeF() - 2))
            p.setFont(f)
            p.setPen(QColor("#aaa"))
            p.drawText(r.adjusted(6, 0, -6, -6), Qt.AlignmentFlag.AlignBottom
                       | Qt.AlignmentFlag.AlignRight, str(k.platz))
            p.setPen(QColor("#ffffff"))
            p.fillRect(QRectF(bild_r.left(), bild_r.top(), 4 + 6.2 * len(k.art), 14),
                       QColor(0, 0, 0, 150))
            p.drawText(bild_r.adjusted(3, 0, 0, 0), Qt.AlignmentFlag.AlignTop
                       | Qt.AlignmentFlag.AlignLeft, k.art)
            if k.lied:
                # VJ-9: liedgebundener Clip — Kennzeichen oben rechts.
                p.fillRect(QRectF(bild_r.right() - 18, bild_r.top(), 18, 16),
                           QColor(0, 0, 0, 150))
                p.drawText(bild_r.adjusted(0, 0, -3, 0), Qt.AlignmentFlag.AlignTop
                           | Qt.AlignmentFlag.AlignRight, "♪")
            if self.anteil is not None:
                self._ring(p, bild_r)
        finally:
            p.end()

    def _ring(self, p: QPainter, bild_r: QRectF) -> None:
        d = min(bild_r.width(), bild_r.height()) * 0.7
        c = bild_r.center()
        kreis = QRectF(c.x() - d / 2, c.y() - d / 2, d, d)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawEllipse(kreis.adjusted(-4, -4, 4, 4))
        p.setPen(QPen(QColor("#f0c674"), 4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(kreis, 90 * 16, int(-360 * 16 * max(0.0, min(1.0, self.anteil))))
        if self.rest is not None:
            p.setPen(QColor("#f0c674"))
            p.drawText(kreis, Qt.AlignmentFlag.AlignCenter, f"{self.rest:.1f}")


class Bereichskarte(QWidget):
    """Mehrfachwahl der Bereiche B1 … Bn (Raster des Bildschirms)."""

    geaendert = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lay = QGridLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(3)
        self._knoepfe: list[QPushButton] = []
        self._raster = (0, 0)

    def raster_setzen(self, zeilen: int, spalten: int) -> None:
        if (zeilen, spalten) == self._raster:
            return
        self._raster = (zeilen, spalten)
        for b in self._knoepfe:
            b.setParent(None)
            b.deleteLater()
        self._knoepfe = []
        for k in range(zeilen * spalten):
            b = QPushButton(f"B{k + 1}")
            b.setCheckable(True)
            b.setChecked(True)
            b.setToolTip(f"Bereich {k + 1}: an = ein Tipp im Raster trifft ihn.")
            b.setMinimumWidth(38)
            touch_ziel(b)
            b.toggled.connect(self.geaendert)
            r, c = divmod(k, spalten)
            self._lay.addWidget(b, r, c)
            self._knoepfe.append(b)

    def gewaehlt(self) -> list[int]:
        return [k for k, b in enumerate(self._knoepfe) if b.isChecked()]

    def knoepfe(self) -> list[QPushButton]:
        return list(self._knoepfe)


def _knopf(text: str, tipp: str, *, checkbar: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setToolTip(tipp)
    b.setCheckable(checkbar)
    b.setMinimumHeight(30)
    touch_ziel(b)
    return b


class _Basis(QWidget):
    """Gemeinsames von Live-Ansicht und Programmer-Reiter: Steuerung, Bank,
    Vorschaubilder, Anzeige-Takt."""

    _halter_zaehler = 0

    def __init__(self, state=None, parent=None):
        super().__init__(parent)
        if state is None:
            from src.core.app_state import get_state
            state = get_state()
        self._state = state
        # VJ-11: EINE Steuerung je AppState (mit der VC geteilt) — sonst
        # haelt jede Flaeche eine eigene Halte-Liste und schreibt beim
        # Loslassen den Halte-Wert der anderen zurueck. Eigene Tasten halten
        # unter eigenem Halter (``deckN``), Schliessen laesst nur diese los.
        self.steuerung = L.steuerung_fuer(state)
        _Basis._halter_zaehler += 1
        self._halter = f"deck{_Basis._halter_zaehler}"
        self._bank_version = None
        self._bilder: dict[int, QImage | None] = {}
        self._patch_stand = None
        self._kacheln: list[KachelKnopf] = []
        # Gedrueckte Gate-Kacheln: id(knopf) -> (Kachel, Spur) beim Druecken.
        # Loslassen nimmt GENAU diese zurueck, auch wenn der Knopf inzwischen
        # eine andere Kachel zeigt oder neu gebaut wird (sonst klemmt Gate).
        self._gates: dict[int, tuple] = {}
        self._takt = QTimer(self)
        self._takt.setInterval(TAKT_MS)
        self._takt.timeout.connect(weak_slot(self._ticken))
        try:
            from src.core.sync import SyncEvent, get_sync
            # Show-Wechsel: gehaltene Tasten gehoeren zur alten Show — nie
            # deren Werte in die neue zurueckschreiben (gleiche fid, anderes
            # Geraet).
            get_sync().subscribe_widget(SyncEvent.SHOW_LOADED, self,
                                        weak_slot(self._show_geladen))
        except Exception as e:
            print(f"[live_deck] sync subscribe error: {e}")

    def _show_geladen(self) -> None:
        self.steuerung.vergessen()
        self._bank_version = None

    # ── Bank ────────────────────────────────────────────────────────────────
    def _bank(self):
        try:
            return self.steuerung.bank()
        except Exception as e:
            from src.core.diagnose_log import melde_still
            melde_still("vj.live.bank", e)
            from src.core.vj.clipbank import LEER
            return LEER

    def _bild(self, bank, platz: int):
        if platz not in self._bilder:
            self._bilder[platz] = vorschau_bild(bank.clip(platz))
        return self._bilder[platz]

    def _patch_schluessel(self):
        return tuple((int(f.fid), str(getattr(f, "mode_name", "")))
                     for f in self.steuerung.bildschirme())

    # ── Takt ────────────────────────────────────────────────────────────────
    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        self.neu_aufbauen()
        self._takt.start()

    @abbau_still
    def hideEvent(self, ev):  # noqa: N802
        super().hideEvent(ev)
        self._takt.stop()
        self._gates.clear()
        self.steuerung.alles_loslassen(self._halter)

    def _ticken(self) -> None:
        try:
            if not self.isVisible():
                self._takt.stop()
                return
            bank = self._bank()
            stand = self._patch_schluessel()
            if bank.version != self._bank_version or stand != self._patch_stand:
                self.neu_aufbauen()
            self.anzeige_auffrischen()
        except RuntimeError:
            self._takt.stop()

    def neu_aufbauen(self) -> None:
        raise NotImplementedError

    def anzeige_auffrischen(self) -> None:
        raise NotImplementedError

    def ziele(self) -> list[tuple[int, int]]:
        raise NotImplementedError

    def _zustaende(self, ziele) -> dict:
        """Je Ziel und Spur EIN Zustand pro Anzeige-Takt (nicht je Kachel)."""
        return {(fid, b, spur): self.steuerung.zustand(fid, b, spur)
                for fid, b in ziele for spur in ("clip", "overlay")}

    def _kachel_anzeige(self, knopf: KachelKnopf, ziele, zustaende=None) -> None:
        k = knopf.kachel
        if k is None or not ziele:
            knopf.anzeige(False, None, None)
            return
        laeuft, anteil, rest = True, None, None
        for fid, b in ziele:
            z = (zustaende.get((fid, b, knopf.spur)) if zustaende is not None
                 else None) or self.steuerung.zustand(fid, b, knopf.spur)
            if z["wartet"] == k.platz:
                anteil, rest = z["anteil"], z["rest"]
            if z["aktiv"] != k.platz:
                laeuft = False
        knopf.anzeige(laeuft, anteil, rest)

    def clip_bearbeiten(self, platz: int | None = None) -> None:
        """VJ-8: den Clip auf ``platz`` (ohne: leeren Editor) im VJ-Editor
        oeffnen."""
        from src.ui.vj import editor_view
        cid = None
        if platz is not None:
            try:
                from src.core.vj.clipbank import plaetze
                cid = plaetze(self._state).get(int(platz))
            except Exception as e:
                from src.core.diagnose_log import melde_still
                melde_still("vj.live.bearbeiten", e)
        editor_view.oeffnen(cid, self._state)

    def _gate_name(self, k) -> str:
        return f"gate:{self._halter}:{int(k.platz)}"

    def _kachel_druck(self, knopf: KachelKnopf) -> None:
        k = knopf.kachel
        if k is not None and k.trigger == "gate":
            self._gates[id(knopf)] = (k, knopf.spur)
            self.steuerung.gate(k, self.ziele(), True, knopf.spur,
                                name=self._gate_name(k))

    def _kachel_los(self, knopf: KachelKnopf) -> None:
        gehalten = self._gates.pop(id(knopf), None)
        if gehalten is not None:
            k, spur = gehalten
            self.steuerung.gate(k, self.ziele(), False, spur,
                                name=self._gate_name(k))

    def _gates_loslassen(self) -> None:
        """Alle gedrueckten Gate-Kacheln zuruecknehmen (Knoepfe werden neu
        gebaut — ein geloeschter Knopf meldet kein ``released`` mehr)."""
        for k, spur in list(self._gates.values()):
            self.steuerung.gate(k, self.ziele(), False, spur,
                                name=self._gate_name(k))
        self._gates.clear()

    def _kachel_tipp(self, knopf: KachelKnopf) -> None:
        k = knopf.kachel
        if k is None or k.trigger == "gate":
            return
        self.steuerung.starten(k, self.ziele(), knopf.spur)
        self.anzeige_auffrischen()

    def _kachel_verbinden(self, knopf: KachelKnopf) -> None:
        knopf.bearbeiten.connect(weak_slot_fwd(self.clip_bearbeiten))
        knopf.pressed.connect(weak_slot(self._kachel_druck, knopf))
        knopf.released.connect(weak_slot(self._kachel_los, knopf))
        knopf.clicked.connect(weak_slot(self._kachel_tipp, knopf))


class LiveDeckView(_Basis):
    """Die Live-Ansicht „Visual Deck“."""

    ALLE = -1

    def __init__(self, state=None, parent=None):
        super().__init__(state, parent)
        self._seite = 0
        self._party = False
        self._letzte_spalte: int | None = None
        self._still = False
        self._deck = L.Deck()
        self._bauen()

    # ── Aufbau ──────────────────────────────────────────────────────────────
    def _bauen(self) -> None:
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(6, 6, 6, 6)
        leiste = QHBoxLayout()
        self._deck_wahl = QComboBox()
        self._deck_wahl.setToolTip("Deck: welcher Bildschirm gespielt wird — "
                                   "einzeln oder alle gemeinsam.")
        self._deck_wahl.setMinimumWidth(170)
        self._deck_wahl.currentIndexChanged.connect(weak_slot(self._deck_gewechselt))
        self._zurueck = _knopf("◀", "Vorige Seite der Clip-Bank")
        self._vor = _knopf("▶", "Nächste Seite der Clip-Bank")
        self._seite_lbl = QLabel("Seite 1/1")
        self._zurueck.clicked.connect(weak_slot(self._blaettern, -1))
        self._vor.clicked.connect(weak_slot(self._blaettern, 1))
        self._fang = QComboBox()
        from src.core.vj.takt import FANG_NAMEN
        for schl, name in FANG_NAMEN.items():
            self._fang.addItem(name, schl)
        self._fang.setToolTip("Fang: auf welchen Punkt im Takt ein Clip-Wechsel "
                              "wartet (Einstellung der Bildschirme).")
        self._fang.activated.connect(weak_slot(self._fang_gewaehlt))
        self._legato = _knopf("Legato", "Ein: ein Clip-Wechsel übernimmt die "
                              "Abspielposition des laufenden Clips (statt bei "
                              "Beat 0 zu beginnen). Einstellung der Bildschirme.",
                              checkbar=True)
        self._legato.clicked.connect(weak_slot(self._legato_gewaehlt))
        self._jetzt = _knopf("⚡ Jetzt", "Alle wartenden Starts der Bildschirme "
                             "dieses Decks sofort ausführen (ohne auf den "
                             "Fangpunkt zu warten).")
        self._jetzt.setStyleSheet("QPushButton{color:#f0c674;font-weight:bold;}")
        self._jetzt.clicked.connect(weak_slot(self._jetzt_tipp))
        self._party_knopf = _knopf("Party-Modus", "Große Kacheln, nur Clips und "
                                   "Spaltenstart — für die Feier.", checkbar=True)
        self._party_knopf.toggled.connect(weak_slot_fwd(self.party_setzen))
        self._editor_knopf = _knopf("✎ Editor", "VJ-Editor öffnen: Vorlagen, "
                                    "Clips bauen und kombinieren.")
        self._editor_knopf.clicked.connect(weak_slot(self.clip_bearbeiten))
        for w in (QLabel("Deck"), self._deck_wahl, self._zurueck, self._seite_lbl,
                  self._vor, QLabel("Fang"), self._fang, self._legato, self._jetzt):
            leiste.addWidget(w)
        leiste.addStretch(1)
        leiste.addWidget(self._editor_knopf)
        leiste.addWidget(self._party_knopf)
        touch_ziel(self._deck_wahl, self._fang)
        aussen.addLayout(leiste)

        self._banner = QLabel()
        self._banner.setWordWrap(True)
        self._banner.setStyleSheet("color:#f0c674;")
        aussen.addWidget(self._banner)

        mitte = QHBoxLayout()
        aussen.addLayout(mitte, 1)
        links = QVBoxLayout()
        mitte.addLayout(links, 1)
        karte = QHBoxLayout()
        self._karte_lbl = QLabel("Bereiche")
        self._karte = Bereichskarte()
        self._karte.geaendert.connect(weak_slot(self.anzeige_auffrischen))
        karte.addWidget(self._karte_lbl)
        karte.addWidget(self._karte)
        karte.addStretch(1)
        links.addLayout(karte)

        raster_w = QWidget()
        self._raster = QGridLayout(raster_w)
        self._raster.setSpacing(6)
        self._zeilen_lbl = {}
        for r, (spur, text) in enumerate((("clip", "Clip"), ("overlay", "Overlay"))):
            lbl = QLabel(text)
            lbl.setStyleSheet("font-weight:bold;")
            self._raster.addWidget(lbl, r, 0)
            self._zeilen_lbl[spur] = lbl
            for s in range(L.SPALTEN):
                k = KachelKnopf(spur, s)
                self._kachel_verbinden(k)
                self._raster.addWidget(k, r, s + 1)
                self._kacheln.append(k)
        self._spalten_knoepfe = []
        for s in range(L.SPALTEN):
            b = _knopf(f"▶ Look {s + 1}", "Spalte starten: Clip und Overlay "
                       "dieser Spalte auf dem nächsten Fangpunkt.")
            b.setMinimumHeight(max(40, b.minimumHeight()))
            b.clicked.connect(weak_slot(self.spalte_starten, s))
            self._raster.addWidget(b, 2, s + 1)
            self._spalten_knoepfe.append(b)
        self._raster.setRowStretch(3, 1)       # Kacheln nicht in die Hoehe ziehen
        rolle = QScrollArea()
        rolle.setWidgetResizable(True)
        rolle.setWidget(raster_w)
        links.addWidget(rolle, 1)

        rechts_w = QWidget()
        rechts_w.setFixedWidth(250)
        rechts = QVBoxLayout(rechts_w)
        rechts.setContentsMargins(0, 0, 0, 0)
        self._rechts = rechts_w
        self._master, self._master_lbl = self._regler(
            rechts, "Master", "Master-Dimmer der Bildschirme (startet bei 0 %).",
            self._master_bewegt)
        self._dimmer, self._dimmer_lbl = self._regler(
            rechts, "Bereiche", "Dimmer der gewählten Bereiche.", self._dimmer_bewegt)
        tasten = QGridLayout()
        self._weiss = _knopf("Weiß", "Halten: gewählte Bereiche weiß (Bereichs-"
                             "Dimmer voll, Clip aus). Loslassen = wie vorher. "
                             "Der Master bleibt, wie er ist.")
        self._weiss.pressed.connect(weak_slot(self._weiss_halten, True))
        self._weiss.released.connect(weak_slot(self._weiss_halten, False))
        self._schwarz = _knopf("Bildschirm schwarz", "Umschalten: die Bildschirme "
                               "des Decks schwarz (nur Ausgabe, kann nie heller "
                               "machen).", checkbar=True)
        self._schwarz.toggled.connect(weak_slot_fwd(self._schwarz_umschalten))
        self._stotter = _knopf("Stotter 1/8", "Halten: Strobe der gewählten "
                               "Bereiche im 1/8-Takt.")
        self._stotter.pressed.connect(weak_slot(self._stotter_halten, True))
        self._stotter.released.connect(weak_slot(self._stotter_halten, False))
        for b in (self._weiss, self._schwarz, self._stotter):
            b.setMinimumHeight(max(44, b.minimumHeight()))
        tasten.addWidget(self._weiss, 0, 0)
        tasten.addWidget(self._stotter, 0, 1)
        tasten.addWidget(self._schwarz, 1, 0, 1, 2)
        rechts.addLayout(tasten)
        self._autopilot_bauen(rechts)
        self._cue = _knopf("Look → Cue", "Die zuletzt gestartete Spalte als Cue "
                           "speichern (vj_clip/vj_overlay der Bereiche) — in die "
                           "Aufnahme-Cueliste, sonst neue Liste „Visual Deck“.")
        self._cue.clicked.connect(weak_slot(self.look_als_cue))
        rechts.addWidget(self._cue)
        # VJ-19: Bildschirm-Paletten — Look → Palette und „Als Palette
        # speichern“ (aus dem Programmer-Stand der gewaehlten Bereiche).
        self._look_palette = _knopf(
            "Look → Palette", "Die zuletzt gestartete Spalte (Clip + Overlay) als "
            "Bildschirm-Palette speichern — abrufbar im Programmer-Reiter "
            "„Bildschirm“ und über die VC-Taste „Bildschirm-Palette“.")
        self._look_palette.clicked.connect(weak_slot(self.look_als_palette_fragen))
        rechts.addWidget(self._look_palette)
        from .paletten_leiste import PalettenLeiste
        self._paletten = PalettenLeiste(self._state, self.ziele, kacheln=False)
        self._paletten.meldung.setVisible(False)
        rechts.addWidget(self._paletten)
        self._meldung = QLabel()
        self._meldung.setWordWrap(True)
        rechts.addWidget(self._meldung)
        rechts.addStretch(1)
        mitte.addWidget(rechts_w)

    def _autopilot_bauen(self, lay) -> None:
        """Autopilot: Ein/Aus, Schrittlaenge, Folge (Saat), Anzeige."""
        self._ap: L.Autopilot | None = None
        self._ap_knopf = _knopf(
            "Autopilot", f"Spielt {L.AUTOPILOT_SCHRITTE} Looks (Spalten dieser "
            "Seite) im Beat-Raster, dann wieder von vorn. Jeder Tipp, Gate oder "
            "Spaltenstart hält ihn an.", checkbar=True)
        self._ap_knopf.setMinimumHeight(max(44, self._ap_knopf.minimumHeight()))
        self._ap_knopf.clicked.connect(weak_slot(self._ap_geklickt))
        self._ap_beats = QComboBox()
        for b in L.AUTOPILOT_BEATS:
            self._ap_beats.addItem(f"je {int(b)} Beats", float(b))
        self._ap_beats.setCurrentIndex(L.AUTOPILOT_BEATS.index(8.0))
        self._ap_beats.setToolTip("Schrittlänge: alle wie viele Beats der "
                                  "nächste Look kommt (auf der Rastergrenze).")
        self._ap_saat = QComboBox()
        for i in range(1, 10):
            self._ap_saat.addItem(f"Folge {i}", i)
        self._ap_saat.setToolTip("Gleiche Folge = gleiche Reihenfolge der Looks.")
        touch_ziel(self._ap_beats, self._ap_saat)
        zeile = QHBoxLayout()
        zeile.addWidget(self._ap_beats, 1)
        zeile.addWidget(self._ap_saat, 1)
        self._ap_lbl = QLabel("Autopilot aus")
        self._ap_lbl.setWordWrap(True)
        lay.addWidget(self._ap_knopf)
        lay.addLayout(zeile)
        lay.addWidget(self._ap_lbl)

    def _ap_geklickt(self) -> None:
        self.autopilot_setzen(self._ap_knopf.isChecked())

    def autopilot_setzen(self, an: bool, beat: float | None = None):
        """Autopilot ein/aus. ``beat`` nur fuer Tests (sonst Takt der Ausgabe)."""
        if not an:
            if self._ap is not None and self.steuerung.autopilot is self._ap:
                self.steuerung.autopilot_stoppen("ausgeschaltet")
            self._ap = None
            self._autopilot_anzeige()
            return None
        if beat is None:
            beat = self.steuerung.beat()
        if beat is None:
            self._ap = None
            self._ap_lbl.setText("Autopilot braucht eine laufende Bildschirm-Ausgabe.")
            self._autopilot_anzeige(text=False)
            return None
        self._ap = self.steuerung.autopilot_starten(
            self._deck, self.ziele(), beat, saat=int(self._ap_saat.currentData()),
            schritt_beats=float(self._ap_beats.currentData()))
        if self._ap is None:
            self._ap_lbl.setText("Nichts zu spielen — Bereiche wählen und Clips "
                                 "ins Deck legen.")
            self._autopilot_anzeige(text=False)
            return None
        self._letzte_spalte = self._ap.spalte
        self._autopilot_anzeige()
        return self._ap

    def autopilot_ticken(self, beat: float | None = None):
        if self._ap is None or self.steuerung.autopilot is not self._ap:
            self._autopilot_anzeige()
            return None
        spalte = self.steuerung.autopilot_ticken(beat)
        if spalte is not None:
            self._letzte_spalte = spalte
        self._autopilot_anzeige()
        return spalte

    def _autopilot_anzeige(self, text: bool = True) -> None:
        ap = self._ap
        laeuft = ap is not None and ap.laeuft and self.steuerung.autopilot is ap
        if self._ap_knopf.isChecked() != laeuft:
            geblockt = self._ap_knopf.blockSignals(True)
            self._ap_knopf.setChecked(laeuft)
            self._ap_knopf.blockSignals(geblockt)
        if text and ap is not None:
            self._ap_lbl.setText(ap.anzeige())
        self._ap_beats.setEnabled(not laeuft)
        self._ap_saat.setEnabled(not laeuft)

    def _ticken(self) -> None:
        super()._ticken()
        if self._ap is not None and self.isVisible():
            self.autopilot_ticken()

    @abbau_still
    def hideEvent(self, ev):  # noqa: N802
        # Der Anzeige-Takt laeuft nur sichtbar — ohne Takt keine Schritte:
        # ehrlich anhalten statt still stehen zu bleiben.
        if getattr(self, "_ap", None) is not None \
                and self.steuerung.autopilot is self._ap:
            self.steuerung.autopilot_stoppen("Ansicht geschlossen")
        super().hideEvent(ev)

    def _regler(self, lay, name, tipp, slot):
        z = QHBoxLayout()
        lbl = QLabel(name)
        lbl.setFixedWidth(62)
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(0, 255)
        s.setToolTip(tipp)
        s.setMinimumHeight(28)
        touch_ziel(s)
        wert = QLabel("0 %")
        wert.setFixedWidth(42)
        s.valueChanged.connect(weak_slot_fwd(slot))
        z.addWidget(lbl)
        z.addWidget(s, 1)
        z.addWidget(wert)
        lay.addLayout(z)
        self._regler_namen = getattr(self, "_regler_namen", {})
        self._regler_namen[id(s)] = lbl
        return s, wert

    # ── Deck und Ziele ──────────────────────────────────────────────────────
    def fids(self) -> list[int]:
        d = self._deck_wahl.currentData()
        alle = [int(f.fid) for f in self.steuerung.bildschirme()]
        if d is None or d == self.ALLE:
            return alle
        return [int(d)] if int(d) in alle else []

    def ziele(self) -> list[tuple[int, int]]:
        bereiche = set(self._karte.gewaehlt())
        fids = set(self.fids())
        return [(f, k) for f, k in self.steuerung.alle_ziele(fids) if k in bereiche]

    def neu_aufbauen(self) -> None:
        bank = self._bank()
        if bank.version != self._bank_version:
            self._bilder = {}
        self._bank_version = bank.version
        self._patch_stand = self._patch_schluessel()
        # Deck-Wahl
        alt = self._deck_wahl.currentData()
        schirme = self.steuerung.bildschirme()
        geblockt = self._deck_wahl.blockSignals(True)
        try:
            self._deck_wahl.clear()
            for fx in schirme:
                z, s = self.steuerung.raster(fx)
                self._deck_wahl.addItem(f"{fx.label or 'Bildschirm'} ({z}×{s})", int(fx.fid))
            if len(schirme) > 1:
                self._deck_wahl.addItem("Alle Bildschirme (gemeinsam)", self.ALLE)
            i = self._deck_wahl.findData(alt) if alt is not None else -1
            self._deck_wahl.setCurrentIndex(max(0, i))
        finally:
            self._deck_wahl.blockSignals(geblockt)
        self._deck_gewechselt(neu_bauen=False)
        # Raster
        n = L.seiten(bank)
        self._seite = max(0, min(self._seite, n - 1))
        self._seite_lbl.setText(f"Seite {self._seite + 1}/{n}")
        self._zurueck.setEnabled(self._seite > 0)
        self._vor.setEnabled(self._seite < n - 1)
        self._deck = L.deck_aus_bank(bank, self._seite)
        for k in self._kacheln:
            z = self._deck.zelle(k.spur, k.spalte)
            k.setzen(z, self._bild(bank, z.platz) if z else None)
        if not schirme:
            self._banner.setText("Kein Bildschirm im Clip-Modus gepatcht — im Patch "
                                 "„Bildschirm hinzufügen“ (Modus „… Clip“).")
        elif not bank.clips:
            self._banner.setText("Die Clip-Bank ist leer — Clips kommen mit dem "
                                 "Editor (VJ-8) oder aus einer Show.")
        else:
            self._banner.setText("")
        self.anzeige_auffrischen()

    def _deck_gewechselt(self, neu_bauen: bool = True) -> None:
        fids = self.fids()
        z = s = 0
        for fx in self.steuerung.bildschirme():
            if int(fx.fid) in fids:
                zz, ss = self.steuerung.raster(fx)
                if zz * ss > z * s:
                    z, s = zz, ss
        self._karte.raster_setzen(z, s)
        if fids:
            schl = self.steuerung.fang(fids[0])
            i = self._fang.findData(schl)
            if i >= 0:
                self._fang.setCurrentIndex(i)
            self._legato.setChecked(self.steuerung.legato(fids[0]))
        if neu_bauen:
            self.anzeige_auffrischen()

    def _blaettern(self, schritt: int) -> None:
        self._seite = max(0, self._seite + schritt)
        self.neu_aufbauen()

    def party_setzen(self, an: bool) -> None:
        self._party = bool(an)
        if self._party_knopf.isChecked() != self._party:
            self._party_knopf.setChecked(self._party)
        for k in self._kacheln:
            k.groesse(self._party)
            if k.spur == "overlay":
                k.setVisible(not self._party)
        self._zeilen_lbl["overlay"].setVisible(not self._party)
        for w in (self._dimmer, self._dimmer_lbl, self._regler_namen[id(self._dimmer)]):
            w.setVisible(not self._party)

    def ist_party(self) -> bool:
        return self._party

    # ── Aktionen ────────────────────────────────────────────────────────────
    def spalte_starten(self, spalte: int) -> int:
        self._letzte_spalte = int(spalte)
        n = self.steuerung.spalte_starten(self._deck, int(spalte), self.ziele())
        self.anzeige_auffrischen()
        return n

    def _jetzt_tipp(self) -> None:
        self.steuerung.jetzt(self.fids())
        self._meldung.setText("Wartende Starts sofort ausgeführt.")

    def _fang_gewaehlt(self) -> None:
        self.steuerung.fang_setzen(self.fids(), self._fang.currentData())

    def _legato_gewaehlt(self) -> None:
        self.steuerung.legato_setzen(self.fids(), self._legato.isChecked())

    def _master_bewegt(self, wert: int) -> None:
        self._master_lbl.setText(f"{round(wert * 100 / 255)} %")
        if getattr(self, "_still", False):
            return
        self.steuerung.master_setzen(self.fids(), wert)

    def _dimmer_bewegt(self, wert: int) -> None:
        self._dimmer_lbl.setText(f"{round(wert * 100 / 255)} %")
        if getattr(self, "_still", False):
            return
        self.steuerung.dimmer_setzen(self.ziele(), wert)

    def _weiss_halten(self, an: bool) -> None:
        self.steuerung.weiss(self.ziele(), an, name=f"weiss:{self._halter}")

    def _stotter_halten(self, an: bool) -> None:
        self.steuerung.stotter(self.ziele(), an, name=f"stotter:{self._halter}")

    def _schwarz_umschalten(self, an: bool) -> None:
        self.steuerung.schwarz(self.fids(), an)
        self._schwarz.setText("Schwarz AKTIV" if an else "Bildschirm schwarz")

    def look_als_cue(self):
        if self._letzte_spalte is None:
            self._meldung.setText("Erst eine Spalte (▶ Look) starten.")
            return None, None
        stack, cue = self.steuerung.look_als_cue(self._deck, self._letzte_spalte,
                                                 self.ziele())
        if cue is None:
            self._meldung.setText("Die Spalte ist leer — nichts zu speichern.")
        else:
            self._meldung.setText(f"Cue {cue.number:g} „{cue.label}“ in "
                                  f"„{stack.name}“ angelegt.")
        return stack, cue

    def look_als_palette(self, name: str):
        """VJ-19 „Look → Palette“: Clip/Overlay der zuletzt gestarteten Spalte
        als Bildschirm-Palette (ohne Gate-Overlay, wie Look → Cue)."""
        from src.core.vj import paletten as P
        if self._letzte_spalte is None:
            self._meldung.setText("Erst eine Spalte (▶ Look) starten.")
            return None
        c = self._deck.zelle("clip", self._letzte_spalte)
        o = self._deck.zelle("overlay", self._letzte_spalte)
        if o is not None and o.trigger == "gate":
            o = None
        p = P.look_als_palette(name, c.platz if c else None, o.platz if o else None)
        if p is None:
            self._meldung.setText("Die Spalte ist leer — nichts zu speichern.")
            return None
        p = P.speichern(p)
        self._meldung.setText(f"Palette „{p.name}“ gespeichert.")
        return p

    def look_als_palette_fragen(self):
        from PySide6.QtWidgets import QInputDialog
        if self._letzte_spalte is None:
            self._meldung.setText("Erst eine Spalte (▶ Look) starten.")
            return None
        name, ok = QInputDialog.getText(self, "Look → Palette", "Name:",
                                        text=f"Look {self._letzte_spalte + 1}")
        name = (name or "").strip()
        if not ok or not name:
            return None
        return self.look_als_palette(name)

    # ── Anzeige ─────────────────────────────────────────────────────────────
    def anzeige_auffrischen(self) -> None:
        ziele = self.ziele()
        zustaende = self._zustaende(ziele)
        for k in self._kacheln:
            self._kachel_anzeige(k, ziele, zustaende)
        fids = self.fids()
        self._still = True
        try:
            m = self.steuerung.master(fids[0]) if fids else 0
            if not self._master.isSliderDown():
                self._master.setValue(m)
            if ziele and not self._dimmer.isSliderDown():
                self._dimmer.setValue(self.steuerung.dimmer(*ziele[0]))
        finally:
            self._still = False
        if self._schwarz.isChecked() != self.steuerung.schwarz_aktiv():
            geblockt = self._schwarz.blockSignals(True)
            self._schwarz.setChecked(self.steuerung.schwarz_aktiv())
            self._schwarz.setText("Schwarz AKTIV" if self._schwarz.isChecked()
                                  else "Bildschirm schwarz")
            self._schwarz.blockSignals(geblockt)
        hinweis = ""
        if fids and m == 0:
            hinweis = "Master steht auf 0 % – aufziehen."
        elif ziele and self._dimmer.value() == 0:
            hinweis = "Bereichs-Dimmer steht auf 0 % – aufziehen."
        if hasattr(self, "_ap_knopf"):
            self._autopilot_anzeige()
        self._cue.setEnabled(self._letzte_spalte is not None and bool(ziele))
        self._look_palette.setEnabled(self._letzte_spalte is not None)
        if hinweis or not self._meldung.text().startswith(("Cue", "Wartende",
                                                            "Palette")):
            self._meldung.setText(hinweis)


class BildschirmReiter(_Basis):
    """Programmer-Reiter „Bildschirm“: kompakte Galerie der Clip-Bank fuer
    die gewaehlten Bildschirme (folgt der Programmer-Auswahl, Muster
    ``LaserView(follow_selection=True)``)."""

    SPALTEN = 5

    def __init__(self, state=None, parent=None):
        super().__init__(state, parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        kopf = QHBoxLayout()
        self._info = QLabel()
        self._karte = Bereichskarte()
        self._karte.geaendert.connect(weak_slot(self.anzeige_auffrischen))
        self._jetzt = _knopf("⚡ Jetzt", "Wartende Starts sofort ausführen.")
        self._jetzt.clicked.connect(weak_slot(self._jetzt_tipp))
        kopf.addWidget(self._info)
        kopf.addWidget(self._karte)
        kopf.addStretch(1)
        self._editor_knopf = _knopf("✎ Editor", "VJ-Editor öffnen: Vorlagen, "
                                    "Clips bauen und kombinieren.")
        self._editor_knopf.clicked.connect(weak_slot(self.clip_bearbeiten))
        kopf.addWidget(self._editor_knopf)
        kopf.addWidget(self._jetzt)
        lay.addLayout(kopf)
        # VJ-19: Bildschirm-Paletten abrufen und speichern.
        from .paletten_leiste import PalettenLeiste
        self.paletten = PalettenLeiste(self._state, self.paletten_ziele)
        lay.addWidget(self.paletten)
        w = QWidget()
        self._galerie = QGridLayout(w)
        self._galerie.setSpacing(5)
        self._galerie_w = w
        rolle = QScrollArea()
        rolle.setWidgetResizable(True)
        rolle.setWidget(w)
        lay.addWidget(rolle, 1)

    def fids(self) -> list[int]:
        try:
            gew = {int(f) for f in self._state.get_selected_fids()}
        except Exception:
            gew = set()
        return [int(f.fid) for f in self.steuerung.bildschirme() if int(f.fid) in gew]

    def ziele(self):
        bereiche = set(self._karte.gewaehlt())
        return [(f, k) for f, k in self.steuerung.alle_ziele(set(self.fids()))
                if k in bereiche]

    def _patch_schluessel(self):
        return super()._patch_schluessel() + (tuple(self.fids()),)

    def paletten_ziele(self) -> list[tuple[int, int]]:
        """VJ-19: gewaehlte Bildschirme JEDES Modus (Paletten passen auch auf
        Bildschirme ohne Clip-Modus; fehlende Kanaele bleiben aus). Bereiche
        aus der Karte, solange sie welche zeigt."""
        from src.core.vj import paletten as P
        try:
            gew = {int(f) for f in self._state.get_selected_fids()}
        except Exception:
            gew = set()
        fids = [int(f.fid) for f in P.bildschirme(self._state) if int(f.fid) in gew]
        if not fids:
            return []
        bereiche = self._karte.gewaehlt() if self._karte.knoepfe() else ()
        if self._karte.knoepfe() and not bereiche:
            return []
        return P.ziele(self._state, fids, bereiche)

    def neu_aufbauen(self) -> None:
        bank = self._bank()
        if bank.version != self._bank_version:
            self._bilder = {}
        self._bank_version = bank.version
        self._patch_stand = self._patch_schluessel()
        fids = self.fids()
        z = s = 0
        for fx in self.steuerung.bildschirme():
            if int(fx.fid) in fids:
                zz, ss = self.steuerung.raster(fx)
                if zz * ss > z * s:
                    z, s = zz, ss
        self._karte.raster_setzen(z, s)
        self._gates_loslassen()
        self._info.setText(f"{len(fids)} Bildschirm(e)" if fids else
                           "Kein Bildschirm im Clip-Modus gewählt.")
        for k in self._kacheln:
            k.setParent(None)
            k.deleteLater()
        self._kacheln = []
        for i, kachel in enumerate(L.kacheln_aus_bank(bank)):
            k = KachelKnopf(kachel.spur, i)
            k.setzen(kachel, self._bild(bank, kachel.platz))
            self._kachel_verbinden(k)
            r, c = divmod(i, self.SPALTEN)
            self._galerie.addWidget(k, r, c)
            self._kacheln.append(k)
        self._galerie.setRowStretch(self._galerie.rowCount(), 1)
        self.anzeige_auffrischen()

    def _jetzt_tipp(self) -> None:
        self.steuerung.jetzt(self.fids())

    def anzeige_auffrischen(self) -> None:
        ziele = self.ziele()
        zustaende = self._zustaende(ziele)
        for k in self._kacheln:
            self._kachel_anzeige(k, ziele, zustaende)
