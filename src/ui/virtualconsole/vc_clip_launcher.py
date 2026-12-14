"""VJ-11: Clip-Launcher — das Visual Deck als VC-Widget.

Ein Raster **Bereiche × Plaetze** aus der Clip-Bank: je Zeile ein Bereich
(B1 …) der gewaehlten Bildschirme (oder eine gemeinsame Zeile fuer alle
gewaehlten Bereiche), je Spalte ein belegter Platz der gewaehlten Spur
(Clip/Overlay) mit Name und kleinem Vorschaubild. Seiten blaettern mit ◀ ▶,
„⚡ Jetzt“ zieht wartende Wechsel vor.

Bedienung wie im Visual Deck (VJ-7), Logik ausschliesslich ueber
:mod:`src.core.vj.vc_anbindung` (``LiveSteuerung``):

* normaler Clip: Druck startet auf dem naechsten Fangpunkt, der gelbe
  Countdown-Ring zeigt die Rest-Beats;
* Toggle-Clip: nochmal druecken stoppt;
* Gate-Clip: laeuft sofort und nur, solange gedrueckt.

VJ-18-Folgearbeit (VJ-19): Normal-/Toggle-Kacheln starten mit dem Tipp
(``clicked``, beim Loslassen) wie im Visual Deck; langes Druecken mit dem
Finger oeffnet im Spielbetrieb das Menue „Bearbeiten“ (VJ-Editor fuer den
Clip) und startet nichts. Gate-Kacheln bleiben Halte-Tasten (kein Menue).
Bei Touch-Sperre kein Menue (Finger und Rechtsklick), im Bearbeiten-Modus
unveraendert: das Widget wird gezogen.

VJ-19: optional eine **Paletten-Zeile** unter dem Raster (Eigenschaft
„Paletten-Zeile“, Standard aus): je Bildschirm-Palette eine Taste; Tipp ruft
sie ueber ``vc_anbindung.paletten_taste`` auf die Bildschirme/Bereiche des
Launchers ab (Clip/Overlay auf dem Fangpunkt, „⚡ Jetzt“ zieht vor). Nie der
Master, Farbe zieht nie den Dimmer mit. Alte Layouts ohne den Schluessel
laden ohne Zeile.

**Nur Programmer-Werte** (``vj_clip#k``/``vj_overlay#k``) — Blackout, Grand-
Master und Bildschirm-Schwarz gewinnen immer. Die Kacheln sind die
``KachelKnopf`` des Visual Deck (gleiche Zeichnung, Ring, Tooltips); im
Bearbeiten-Modus sind sie fuer die Maus durchlaessig, damit das Widget wie
jedes andere gezogen und skaliert wird. Touch: Ziele ≥ 44 px.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout,
)

from src.core.vj import vc_anbindung as VA
from src.ui.abbau import abbau_still
from src.ui.vj.live_deck import KachelKnopf, touch_ziel, vorschau_bild
from src.ui.weak_slots import weak_slot, weak_slot_fwd

from .vc_widget import VCWidget

#: Anzeige-Takt (ms), nur sichtbar und im Spielbetrieb.
TAKT_MS = 80
#: Kleinste Kachel in der VC (Maus); im Touch-Modus mindestens 44 px.
KACHEL_MIN = (64, 56)
SPUREN = [("clip", "Clip"), ("overlay", "Overlay")]
_KNOPF_QSS = ("QPushButton { background:#21262d; color:#e6edf3; border:1px solid #30363d;"
              " border-radius:4px; padding:2px 8px; }"
              " QPushButton:pressed { background:#30363d; }"
              " QPushButton:disabled { color:#484f58; }")


def _halter_loslassen(halter: set) -> None:
    try:
        from src.core.app_state import get_state
        for h in list(halter):
            VA.loslassen(get_state(), h)
        halter.clear()
    except Exception:
        pass


class VCClipLauncher(VCWidget):
    """Raster Bereiche × Plaetze der Clip-Bank (siehe Modulkopf)."""

    MIN_SIZE = (160, 110)

    def __init__(self, caption: str = "Clip-Launcher", parent=None):
        super().__init__(caption, parent)
        self.vj_fids: list[int] = []        # leer = alle Bildschirme
        self.vj_bereiche: list[int] = []    # leer = alle Bereiche (0-basiert)
        self.spur: str = "clip"
        self.plaetze: int = 4               # Spalten je Seite
        self.seite: int = 0
        self.je_bereich: bool = True        # eine Zeile je Bereich
        self.paletten_zeile: bool = False   # VJ-19: Zeile „Paletten:“
        self._pal_knoepfe: list[QPushButton] = []
        self._knoepfe: list[tuple[KachelKnopf, int]] = []   # (Kachel, Zeile)
        self._zeilen: list[list[int]] = []  # Bereiche je Zeile
        self._halter: set[str] = set()
        self._stand = None
        self._bilder: dict = {}
        self.setStyleSheet("")
        self.resize(420, 220)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 6)
        lay.setSpacing(4)
        kopf = QHBoxLayout()
        self._titel = QLabel(caption)
        self._titel.setStyleSheet("color:#7fb0ff; font-weight:bold;")
        self._zurueck = QPushButton("◀")
        self._seite_lbl = QLabel("1/1")
        self._vor = QPushButton("▶")
        self._jetzt = QPushButton("⚡ Jetzt")
        self._zurueck.setToolTip("Vorige Seite der Clip-Bank")
        self._vor.setToolTip("Nächste Seite der Clip-Bank")
        self._jetzt.setToolTip("Wartende Wechsel sofort statt auf dem Fangpunkt.")
        for b in (self._zurueck, self._vor, self._jetzt):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setStyleSheet(_KNOPF_QSS)
        self._seite_lbl.setStyleSheet("color:#9aa4ad;")
        self._zurueck.clicked.connect(weak_slot(self.blaettern, -1))
        self._vor.clicked.connect(weak_slot(self.blaettern, 1))
        self._jetzt.clicked.connect(weak_slot(self.jetzt))
        kopf.addWidget(self._titel, 1)
        kopf.addWidget(self._zurueck)
        kopf.addWidget(self._seite_lbl)
        kopf.addWidget(self._vor)
        kopf.addWidget(self._jetzt)
        lay.addLayout(kopf)
        self._raster = QGridLayout()
        self._raster.setSpacing(4)
        lay.addLayout(self._raster, 1)
        # VJ-19: Paletten-Zeile (nur wenn eingeschaltet sichtbar).
        self._pal_lay = QHBoxLayout()
        self._pal_lay.setSpacing(4)
        self._pal_titel = QLabel("Paletten:")
        self._pal_titel.setStyleSheet("color:#9aa4ad;")
        self._pal_titel.setToolTip(
            "Bildschirm-Paletten: Tippen ruft den gespeicherten Look auf die "
            "Bildschirme/Bereiche dieses Launchers ab (nie den Master).")
        self._pal_leer = QLabel("keine Bildschirm-Paletten")
        self._pal_leer.setStyleSheet("color:#6e7681;")
        self._pal_lay.addWidget(self._pal_titel)
        self._pal_lay.addWidget(self._pal_leer)
        self._pal_kacheln = QHBoxLayout()
        self._pal_kacheln.setSpacing(4)
        self._pal_lay.addLayout(self._pal_kacheln)
        self._pal_lay.addStretch(1)
        lay.addLayout(self._pal_lay)
        self._leer = QLabel("Kein Bildschirm im Clip-Modus — erst einen "
                            "Bildschirm mit „Clip“-Modus patchen.")
        self._leer.setWordWrap(True)
        self._leer.setStyleSheet("color:#8b949e;")
        lay.addWidget(self._leer)
        touch_ziel(self._zurueck, self._vor, self._jetzt)

        self._takt = QTimer(self)
        self._takt.setInterval(TAKT_MS)
        self._takt.timeout.connect(weak_slot(self._ticken))
        # Abbau ohne hideEvent: gehaltene Gates trotzdem zuruecknehmen.
        self.destroyed.connect(lambda *_, h=self._halter: _halter_loslassen(h))
        self.neu_aufbauen()

    # ── Zustand ─────────────────────────────────────────────────────────────
    def _state(self):
        from src.core.app_state import get_state
        return get_state()

    def _bildschirme(self):
        st = VA.steuerung(self._state())
        alle = st.bildschirme()
        if self.vj_fids:
            alle = [f for f in alle if int(f.fid) in self.vj_fids]
        return alle

    def zeilen(self) -> list[list[int]]:
        """Bereiche je Zeile (``[[0], [1], …]`` oder ``[[gewaehlt…]]``)."""
        st = VA.steuerung(self._state())
        n = 0
        for fx in self._bildschirme():
            z, s = st.raster(fx)
            n = max(n, z * s)
        alle = [k for k in (self.vj_bereiche or range(n)) if k < n]
        if not alle:
            return []
        return [[k] for k in alle] if self.je_bereich else [list(alle)]

    def seiten(self) -> int:
        n = len(VA.kacheln(self._state(), self.spur))
        return max(1, -(-n // max(1, self.plaetze)))

    def _seiten_kacheln(self):
        alle = VA.kacheln(self._state(), self.spur)
        a = self.seite * self.plaetze
        teil = alle[a:a + self.plaetze]
        return teil + [None] * (self.plaetze - len(teil))

    def _stand_jetzt(self):
        st = VA.steuerung(self._state())
        try:
            version = st.bank().version
        except Exception:
            version = None
        return (version, tuple((int(f.fid), str(getattr(f, "mode_name", "")))
                               for f in self._bildschirme()),
                tuple(self.vj_fids), tuple(self.vj_bereiche), self.spur,
                self.plaetze, self.seite, self.je_bereich,
                self.paletten_zeile, self._paletten_namen())

    def _paletten_namen(self) -> tuple:
        if not self.paletten_zeile:
            return ()
        try:
            from src.core.vj import paletten as P
            return tuple(p.name for p in P.liste())
        except Exception:
            return ()

    # ── Aufbau ──────────────────────────────────────────────────────────────
    def _alles_loslassen(self) -> None:
        state = self._state()
        for h in list(self._halter):
            VA.loslassen(state, h)
        self._halter.clear()

    def neu_aufbauen(self) -> None:
        self._alles_loslassen()
        for knopf, _z in self._knoepfe:
            self._raster.removeWidget(knopf)
            knopf.setParent(None)
            knopf.deleteLater()
        while self._raster.count():
            it = self._raster.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._knoepfe = []
        self.seite = max(0, min(self.seite, self.seiten() - 1))
        self._zeilen = self.zeilen()
        self._stand = self._stand_jetzt()
        self._titel.setText(self.caption)
        self._seite_lbl.setText(f"{self.seite + 1}/{self.seiten()}")
        self._leer.setVisible(not self._zeilen)
        kacheln = self._seiten_kacheln() if self._zeilen else []
        bank = None
        try:
            bank = VA.steuerung(self._state()).bank()
        except Exception:
            pass
        if bank is not None and getattr(bank, "version", None) != self._bilder.get("_v"):
            self._bilder = {"_v": getattr(bank, "version", None)}
        for z, bereiche in enumerate(self._zeilen):
            text = ("B" + ", B".join(str(k + 1) for k in bereiche)
                    if len(bereiche) <= 3 else f"{len(bereiche)} Bereiche")
            lbl = QLabel(text)
            lbl.setStyleSheet("color:#9aa4ad;")
            self._raster.addWidget(lbl, z, 0)
            for sp, k in enumerate(kacheln):
                knopf = KachelKnopf(self.spur, sp, self)
                knopf.setMinimumSize(*KACHEL_MIN)
                touch_ziel(knopf)
                bild = None
                if k is not None and bank is not None:
                    if k.platz not in self._bilder:
                        self._bilder[k.platz] = vorschau_bild(bank.clip(k.platz))
                    bild = self._bilder[k.platz]
                knopf.setzen(k, bild)
                # VJ-18-Folgearbeit (VJ-19): Gate haengt an pressed/released,
                # Tipp-Kacheln starten erst mit ``clicked`` — langes Druecken
                # am Finger oeffnet dort das Menue „Bearbeiten“ ohne Start.
                knopf.pressed.connect(weak_slot(self._druck, knopf, z, True))
                knopf.released.connect(weak_slot(self._druck, knopf, z, False))
                knopf.clicked.connect(weak_slot(self._tipp, knopf, z))
                knopf.bearbeiten.connect(weak_slot_fwd(self.clip_bearbeiten))
                knopf.menue_gesperrt = self._menue_gesperrt
                knopf.menue_vor_eltern = True
                knopf.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                                   bool(self._edit_mode))
                self._raster.addWidget(knopf, z, sp + 1)
                self._knoepfe.append((knopf, z))
        self._paletten_aufbauen()
        for w in (self._zurueck, self._vor, self._jetzt):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                           bool(self._edit_mode))
        self._zurueck.setEnabled(self.seite > 0)
        self._vor.setEnabled(self.seite < self.seiten() - 1)
        self.anzeige_auffrischen()

    def _paletten_aufbauen(self) -> None:
        """VJ-19: Tasten der Paletten-Zeile neu (je Bildschirm-Palette eine)."""
        for b in self._pal_knoepfe:
            self._pal_kacheln.removeWidget(b)
            b.setParent(None)
            b.deleteLater()
        self._pal_knoepfe = []
        namen = self._paletten_namen()
        for name in namen:
            b = QPushButton(name)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setStyleSheet(_KNOPF_QSS)
            b.setToolTip(f"Bildschirm-Palette „{name}“ auf die Bereiche dieses "
                         "Launchers abrufen (Clip/Overlay auf dem Fangpunkt).")
            b.setAccessibleName(f"Bildschirm-Palette {name}")
            b.clicked.connect(weak_slot(self.palette_abrufen, name))
            b.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                           bool(self._edit_mode))
            touch_ziel(b)
            self._pal_kacheln.addWidget(b)
            self._pal_knoepfe.append(b)
        self._pal_titel.setVisible(self.paletten_zeile)
        self._pal_leer.setVisible(self.paletten_zeile and not namen)

    def paletten_knoepfe(self) -> list[QPushButton]:
        return list(self._pal_knoepfe)

    def palette_abrufen(self, name: str):
        """Tipp in der Paletten-Zeile: Palette ``name`` auf die Bildschirme/
        Bereiche des Launchers (``vc_anbindung.paletten_taste``). Gesperrt im
        Bearbeiten-Modus und bei Touch-Sperre. Gibt den Bericht zurueck."""
        if self._edit_mode or self._run_input_blocked():
            return None
        b = VA.paletten_taste(self._state(), name, self.vj_fids, self.vj_bereiche)
        self.anzeige_auffrischen()
        return b

    def kacheln(self) -> list[KachelKnopf]:
        return [k for k, _z in self._knoepfe]

    # ── Bedienung ───────────────────────────────────────────────────────────
    def _halter_name(self, zeile: int, spalte: int) -> str:
        return f"launcher:{id(self)}:{zeile}:{spalte}"

    def _druck(self, knopf: KachelKnopf, zeile: int, an: bool) -> None:
        # Touch-Lock sperrt nur das Druecken: ein vorher gehaltenes Gate muss
        # beim Loslassen frei werden, sonst klemmt es (Pruefung VJ-11).
        if self._edit_mode or (an and self._run_input_blocked()):
            return
        k = knopf.kachel
        halter = self._halter_name(zeile, knopf.spalte)
        if k is None and not an:
            VA.loslassen(self._state(), halter)
            return
        if k is None or zeile >= len(self._zeilen):
            return
        if an and k.trigger != "gate":
            return              # Tipp-Kachel: Start erst mit clicked (_tipp)
        state = self._state()
        if an:
            self._halter.add(halter)
        VA.clip_taste(state, k.platz, an, halter, self.vj_fids, self._zeilen[zeile])
        if not an:
            self._halter.discard(halter)
        self.anzeige_auffrischen()

    def _tipp(self, knopf: KachelKnopf, zeile: int) -> None:
        """Tipp auf eine Normal-/Toggle-Kachel: Start auf dem Fangpunkt (bzw.
        Toggle-Stopp). Gate-Kacheln laufen ueber :meth:`_druck`."""
        if self._edit_mode or self._run_input_blocked():
            return
        k = knopf.kachel
        if k is None or k.trigger == "gate" or zeile >= len(self._zeilen):
            return
        VA.clip_taste(self._state(), k.platz, True, self._halter_name(zeile, knopf.spalte),
                      self.vj_fids, self._zeilen[zeile])
        self.anzeige_auffrischen()

    def _menue_gesperrt(self) -> bool:
        """Kein Kachel-Menue im Bearbeiten-Modus (dort zieht man das Widget),
        bei Touch-Sperre (Display-only) und im Kiosk (UI-96: kein Weg in
        Eigenschaften/Editor)."""
        return (bool(self._edit_mode) or bool(VCWidget.input_locked)
                or self._kiosk_active())

    def clip_bearbeiten(self, platz: int | None = None) -> None:
        """Menue „Bearbeiten“: den Clip des Platzes im VJ-Editor oeffnen."""
        if self._menue_gesperrt():
            return
        from src.ui.vj import editor_view
        cid = None
        if platz is not None:
            try:
                from src.core.vj.clipbank import plaetze
                cid = plaetze(self._state()).get(int(platz))
            except Exception as e:
                from src.core.diagnose_log import melde_still
                melde_still("vc.clip_launcher.bearbeiten", e)
        editor_view.oeffnen(cid, self._state())

    def blaettern(self, schritt: int) -> None:
        if self._run_input_blocked():       # Display-only: nichts bedienen
            return
        neu = max(0, min(self.seiten() - 1, self.seite + int(schritt)))
        if neu != self.seite:
            self.seite = neu
            self.neu_aufbauen()

    def jetzt(self) -> int:
        if self._edit_mode or self._run_input_blocked():
            return 0
        return VA.jetzt_taste(self._state(), self.vj_fids)

    def release_if_held(self) -> bool:
        los = bool(self._halter)
        self._alles_loslassen()
        for k in self.kacheln():
            k.setDown(False)
        return los

    # ── Anzeige ─────────────────────────────────────────────────────────────
    def _ziele(self, zeile: int):
        return VA.ziele(self._state(), self.vj_fids, self._zeilen[zeile])

    def anzeige_auffrischen(self) -> None:
        state = self._state()
        cache: dict = {}
        ziele_je_zeile = [self._ziele(z) for z in range(len(self._zeilen))]
        for knopf, z in self._knoepfe:
            k = knopf.kachel
            ziele = ziele_je_zeile[z] if z < len(ziele_je_zeile) else []
            if k is None or not ziele:
                knopf.anzeige(False, None, None)
                continue
            laeuft, anteil, rest = True, None, None
            for fid, b in ziele:
                schl = (fid, b, knopf.spur)
                if schl not in cache:
                    cache[schl] = VA.zustand(state, fid, b, knopf.spur)
                zs = cache[schl]
                if zs["wartet"] == k.platz:
                    anteil, rest = zs["anteil"], zs["rest"]
                if zs["aktiv"] != k.platz:
                    laeuft = False
            knopf.anzeige(laeuft, anteil, rest)

    def _ticken(self) -> None:
        try:
            if not self.isVisible() or self._edit_mode:
                self._takt.stop()
                return
            stand = self._stand_jetzt()
            if (stand != self._stand and self._stand is not None
                    and stand[:-1] == self._stand[:-1]):
                # Nur die Paletten-Namen anders (neu/umbenannt/geloescht):
                # nur die Paletten-Zeile neu — ein gehaltenes Gate im Raster
                # bleibt gehalten (Pruefung VJ-19).
                self._stand = stand
                self._paletten_aufbauen()
                self.anzeige_auffrischen()
            elif stand != self._stand:
                self.neu_aufbauen()
            else:
                self.anzeige_auffrischen()
        except RuntimeError:
            self._takt.stop()

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        if not self._edit_mode:
            self._takt.start()

    @abbau_still
    def hideEvent(self, ev):  # noqa: N802
        super().hideEvent(ev)
        self._takt.stop()
        self._alles_loslassen()

    def set_edit_mode(self, enabled: bool):
        super().set_edit_mode(enabled)
        if enabled:
            self._alles_loslassen()
            self._takt.stop()
        elif self.isVisible():
            self._takt.start()
        for w in (self.kacheln() + self._pal_knoepfe
                  + [self._zurueck, self._vor, self._jetzt]):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, bool(enabled))

    # ── Maus: Ziehen im Bearbeiten-Modus (VCWidget) ─────────────────────────
    # Eigene Overrides: das Widget ist ein Bedienelement (``finger_
    # bedienelement`` — kein Zwei-Finger-Bildlauf ueber den Kacheln).
    def mousePressEvent(self, event):  # noqa: N802
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        super().mouseReleaseEvent(event)

    # ── Eigenschaften ───────────────────────────────────────────────────────
    def _open_properties(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Clip-Launcher")
        form = QFormLayout(dlg)
        cap = QLineEdit(self.caption)
        ziel = QComboBox()
        ziel.addItem("Alle Bildschirme", -1)
        try:
            for fx in VA.steuerung(self._state()).bildschirme():
                ziel.addItem(f"{getattr(fx, 'label', '') or 'Bildschirm'} (#{fx.fid})",
                             int(fx.fid))
        except Exception:
            pass
        ist = self.vj_fids[0] if self.vj_fids else -1
        if ist != -1 and ziel.findData(ist) < 0:
            ziel.addItem(f"(Bildschirm #{ist} nicht gepatcht)", ist)
        ziel.setCurrentIndex(max(0, ziel.findData(ist)))
        bereiche = QLineEdit(VA.bereiche_als_text(self.vj_bereiche))
        bereiche.setPlaceholderText("leer = alle Bereiche, z. B. 1, 2")
        spur = QComboBox()
        for k, t in SPUREN:
            spur.addItem(t, k)
        spur.setCurrentIndex(max(0, spur.findData(self.spur)))
        plaetze = QSpinBox()
        plaetze.setRange(1, 12)
        plaetze.setValue(self.plaetze)
        je = QCheckBox("eine Zeile je Bereich")
        je.setChecked(self.je_bereich)
        je.setToolTip("Aus: eine Zeile startet in allen gewählten Bereichen gemeinsam.")
        pal = QCheckBox("Paletten-Zeile (Bildschirm-Paletten)")
        pal.setChecked(self.paletten_zeile)
        pal.setToolTip("Unter dem Raster je Bildschirm-Palette eine Taste; "
                       "Tippen ruft sie auf diese Bildschirme/Bereiche ab.")
        form.addRow("Beschriftung:", cap)
        form.addRow("Bildschirm:", ziel)
        form.addRow("Bereiche:", bereiche)
        form.addRow("Spur:", spur)
        form.addRow("Plätze je Seite:", plaetze)
        form.addRow("", je)
        form.addRow("", pal)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        self._dialog = {"dlg": dlg, "caption": cap, "ziel": ziel, "bereiche": bereiche,
                        "spur": spur, "plaetze": plaetze, "je_bereich": je,
                        "paletten_zeile": pal}
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._dialog_uebernehmen()
        self._dialog = None

    def _dialog_uebernehmen(self) -> None:
        d = self._dialog
        self.caption = d["caption"].text() or self.caption
        z = d["ziel"].currentData()
        self.vj_fids = [int(z)] if z not in (None, -1) else []
        self.vj_bereiche = VA.bereiche_aus_text(d["bereiche"].text())
        self.spur = d["spur"].currentData() or "clip"
        self.plaetze = int(d["plaetze"].value())
        self.je_bereich = bool(d["je_bereich"].isChecked())
        self.paletten_zeile = bool(d["paletten_zeile"].isChecked())
        self.seite = 0
        self.neu_aufbauen()

    # ── Serialisierung ──────────────────────────────────────────────────────
    def to_dict(self) -> dict:
        d = super().to_dict()
        d.update({"vj_fids": list(self.vj_fids), "vj_bereiche": list(self.vj_bereiche),
                  "spur": self.spur, "plaetze": int(self.plaetze),
                  "seite": int(self.seite), "je_bereich": bool(self.je_bereich)})
        if self.paletten_zeile:
            # VJ-19: nur wenn an — Layouts ohne Zeile bleiben byte-gleich.
            d["paletten_zeile"] = True
        return d

    def apply_dict(self, d: dict):
        super().apply_dict(d)
        self.vj_fids = VA.zahlen(d.get("vj_fids"))
        self.vj_bereiche = VA.zahlen(d.get("vj_bereiche"))
        sp = d.get("spur", "clip")
        self.spur = sp if sp in dict(SPUREN) else "clip"

        def _int(schl, std, lo, hi):
            try:
                return max(lo, min(hi, int(d.get(schl, std))))
            except (TypeError, ValueError):
                return std
        self.plaetze = _int("plaetze", 4, 1, 12)
        self.seite = _int("seite", 0, 0, 999)
        self.je_bereich = d.get("je_bereich", True) is not False
        self.paletten_zeile = d.get("paletten_zeile", False) is True
        self.neu_aufbauen()
