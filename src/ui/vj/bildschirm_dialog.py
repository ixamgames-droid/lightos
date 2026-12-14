"""VJ-1e: Dialog „Bildschirme (VJ)“ — Monitor, Ausgabe an/aus, Weiss-Grenze,
Texte je Bildschirm-Fixture; neuen Bildschirm patchen.

Eine Zeile je Bildschirm-Fixture. Jeder Bildschirm ist einzeln an/aus
(mehrere gleichzeitig oder nur einer, Entscheidung 06.12.2026). Der
Primaerschirm steht nicht in der Monitor-Auswahl (``bildschirm_wahl``); ein
gespeicherter, gerade fehlender Monitor bleibt als „fehlt“ waehlbar, damit
die Zuordnung beim Abziehen nicht verloren geht.

Aenderungen gehen ueber ``AppState.update_fixture(bildschirm_angaben=…)``
(Undo, Show-Datei). Im Touch-Modus sind alle Bedienelemente mindestens
44 px hoch.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from src.ui.vj import bildschirm_wahl as wahl

#: Mindesthoehe der Bedienelemente im Touch-Modus.
TOUCH_MIN = 44

#: VJ-17: Eintrag der Monitor-Auswahl fuer „Web-Bildschirm (Browser)“.
WEB_WAHL = "\x00web"


def _touch() -> bool:
    try:
        from src.ui.touch_keyboard import is_touch_mode
        return bool(is_touch_mode())
    except Exception:
        return False


class BildschirmDialog(QDialog):
    def __init__(self, state, steuerung, parent=None, fid: int | None = None):
        super().__init__(parent)
        self.setWindowTitle("Bildschirme (VJ)")
        self._state = state
        self._steuerung = steuerung
        self._fokus_fid = fid
        self._zeilen: dict[int, dict] = {}
        lay = QVBoxLayout(self)
        info = QLabel(
            "Jeder Bildschirm ist ein Gerät im Patch und zeigt seine Ausgabe "
            "im Vollbild auf dem gewählten Monitor. Der Bedienschirm ist nie "
            "Ziel. Fehlt ein Monitor, bleibt seine Ausgabe versteckt. "
            "„Web-Bildschirm (Browser)“ schickt das Bild stattdessen an ein "
            "Gerät mit Browser im eigenen Netz (koppeln mit „Web…“).")
        info.setWordWrap(True)
        lay.addWidget(info)
        self._raster = QGridLayout()
        lay.addLayout(self._raster)
        self._leer = QLabel("Noch kein Bildschirm gepatcht.")
        lay.addWidget(self._leer)
        #: Warnung, wenn zwei Bildschirme demselben Monitor zugewiesen sind.
        self._warnung = QLabel("")
        self._warnung.setWordWrap(True)
        self._warnung.setStyleSheet("color: #e0a000; font-weight: bold;")
        self._warnung.setVisible(False)
        lay.addWidget(self._warnung)

        neu = QHBoxLayout()
        neu.addWidget(QLabel("Neuer Bildschirm, Bereiche:"))
        self._combo_raster = QComboBox()
        from src.core.vj.bildschirm_profil import RASTER, modus_name
        for z, s in RASTER:
            self._combo_raster.addItem(f"{z} × {s}", (z, s))
        self._combo_raster.setCurrentIndex(max(0, self._combo_raster.findData((2, 2))))
        neu.addWidget(self._combo_raster)
        self._btn_neu = QPushButton("Bildschirm hinzufügen")
        self._btn_neu.setToolTip(
            "Patcht einen Bildschirm in ein eigenes Bildschirm-Universum "
            "(das höchste freie). Master und Bereiche starten dunkel.")
        self._btn_neu.clicked.connect(self._neu)
        neu.addWidget(self._btn_neu)
        neu.addStretch(1)
        lay.addLayout(neu)

        knoepfe = QHBoxLayout()
        self._btn_alle_an = QPushButton("Alle Ausgaben an")
        self._btn_alle_an.clicked.connect(self._alle_an)
        self._btn_alle_aus = QPushButton("Alle Ausgaben aus")
        self._btn_alle_aus.clicked.connect(self._alle_aus)
        knoepfe.addWidget(self._btn_alle_an)
        knoepfe.addWidget(self._btn_alle_aus)
        knoepfe.addStretch(1)
        lay.addLayout(knoepfe)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)
        self._touch_groessen(self)
        self.neu_aufbauen()
        if steuerung is not None:
            steuerung.geaendert.connect(self._status_auffrischen)
        # VJ-17: Zahl der verbundenen Browser je Web-Bildschirm nachfuehren.
        self._web_uhr = QTimer(self)
        self._web_uhr.setInterval(1000)
        self._web_uhr.timeout.connect(self._status_auffrischen)
        self._web_uhr.start()

    # ── Aufbau ───────────────────────────────────────────────────────────────
    def _touch_groessen(self, wurzel: QWidget) -> None:
        if not _touch():
            return
        for w in wurzel.findChildren(QWidget):
            if isinstance(w, (QPushButton, QComboBox, QLineEdit, QSpinBox, QCheckBox)):
                w.setMinimumHeight(TOUCH_MIN)

    def _schirme(self) -> list[wahl.SchirmInfo]:
        if self._steuerung is not None:
            return self._steuerung.schirme()
        return []

    def neu_aufbauen(self) -> None:
        while self._raster.count():
            it = self._raster.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._zeilen.clear()
        from src.core.vj.bildschirm_profil import angaben_aus_json, ist_bildschirm
        fixtures = [f for f in self._state.get_patched_fixtures() if ist_bildschirm(f)]
        self._leer.setVisible(not fixtures)
        if fixtures:
            for spalte, kopf in enumerate(("Bildschirm", "Monitor", "Ausgabe",
                                           "Weiß-Grenze", "Zustand")):
                self._raster.addWidget(QLabel(f"<b>{kopf}</b>"), 0, spalte)
        schirme = self._schirme()
        for zeile, fx in enumerate(fixtures, start=1):
            fid = int(fx.fid)
            a = angaben_aus_json(getattr(fx, "bildschirm_angaben", "") or "")
            name = QLabel(f"{fx.label}  (U{fx.universe}, {fx.mode_name})")
            combo = QComboBox()
            combo.addItem("(kein Monitor)", "")
            for s in wahl.waehlbare(schirme):
                combo.addItem(wahl.beschriftung(s, schirme), wahl.kennung_von(s, schirme))
            # VJ-16: auch Alt-Angaben (nur Name) auf den getroffenen Eintrag.
            idx = combo.findData(a.monitor) if a.monitor else 0
            if a.monitor and idx < 0:
                t = wahl.ziel(a.monitor, schirme)
                if t is not None:
                    idx = combo.findData(wahl.kennung_von(t, schirme))
            if a.monitor and idx < 0:
                was = "neu wählen" if wahl.mehrdeutig(a.monitor, schirme) else "fehlt"
                combo.addItem(f"{a.monitor} ({was})", a.monitor)
                idx = combo.count() - 1
            # VJ-17: Ausgabeart Web-Bildschirm steht immer am Ende.
            combo.addItem("Web-Bildschirm (Browser)", WEB_WAHL)
            if a.ist_web:
                idx = combo.findData(WEB_WAHL)
            combo.setCurrentIndex(max(0, idx))
            combo.setToolTip(wahl.status_text(a.monitor, schirme))
            combo.currentIndexChanged.connect(
                lambda _i, f=fid, c=combo: self._monitor_gewaehlt(f, c.currentData()))
            an = QCheckBox("an")
            an.setChecked(self._steuerung is not None and self._steuerung.ist_an(fid))
            an.setToolTip("Ausgabefenster dieses Bildschirms ein- oder ausschalten.")
            an.toggled.connect(lambda ein, f=fid: self._schalten(f, ein))
            grenze = QSpinBox()
            grenze.setRange(0, 100)
            grenze.setSuffix(" %")
            grenze.setValue(int(a.weiss_grenze))
            grenze.setToolTip(
                "„Alles Weiß“ zieht diesen Bildschirm höchstens bis hierhin "
                "auf (Master). 100 % = voll weiß, 0 % = bleibt dunkel.")
            grenze.editingFinished.connect(
                lambda f=fid, g=grenze: self._grenze_gesetzt(f, g.value()))
            zustand = QLabel(self._zustand_text(fid, a.monitor, schirme))
            texte = QPushButton("Texte…")
            texte.setToolTip("Die 16 Textplätze dieses Bildschirms bearbeiten.")
            texte.clicked.connect(lambda _=False, f=fid: self._texte(f))
            prozess = QCheckBox("eigener Prozess")
            prozess.setChecked(a.eigener_prozess())
            prozess.setToolTip(
                "Rendern und Vollbild dieses Bildschirms in einem eigenen "
                "Programmteil (Prozess): hängt oder stürzt er ab, läuft das "
                "Licht ungestört weiter und das Bild ist nach unter 2 s "
                "zurück. Aus = wie bisher im Fenster der App.")
            # VJ-17: ein Web-Bildschirm laeuft nie im eigenen Prozess.
            prozess.setEnabled(not a.ist_web)
            prozess.toggled.connect(lambda ein, f=fid: self._prozess_gesetzt(f, ein))
            web = QPushButton("Web…")
            web.setToolTip("Web-Bildschirm koppeln (QR-Code, Adresse), Bildrate, "
                           "Qualität und Takt-Vorlauf einstellen.")
            web.setEnabled(a.ist_web)
            web.clicked.connect(lambda _=False, f=fid: self._web(f))
            for spalte, w in enumerate((name, combo, an, grenze, zustand, texte, prozess, web)):
                self._raster.addWidget(w, zeile, spalte)
            self._zeilen[fid] = {"combo": combo, "an": an, "grenze": grenze,
                                 "zustand": zustand, "texte": texte,
                                 "prozess": prozess, "web": web}
        self._warnung_auffrischen()
        self._touch_groessen(self)
        if self._fokus_fid in self._zeilen:
            self._zeilen[self._fokus_fid]["combo"].setFocus()

    def warnung(self) -> str:
        """Text der Doppelt-Warnung (leer = keine)."""
        return self._warnung.text() if self._warnung.isVisibleTo(self) else ""

    def _warnung_auffrischen(self) -> None:
        from src.core.vj.bildschirm_profil import angaben_aus_json, ist_bildschirm
        schirme = self._schirme()

        def _kennung(monitor: str) -> str:
            t = wahl.treffer(monitor, schirme)
            return wahl.kennung_von(t, schirme) if t is not None else monitor

        paare = []
        for f in self._state.get_patched_fixtures():
            if not ist_bildschirm(f):
                continue
            a = angaben_aus_json(getattr(f, "bildschirm_angaben", "") or "")
            # VJ-17: Web-Bildschirme belegen keinen Monitor.
            paare.append((f.label, "" if a.ist_web else _kennung(a.monitor)))
        text = wahl.doppelt_warnung(paare)
        self._warnung.setText(text)
        self._warnung.setVisible(bool(text))

    def zeile(self, fid: int) -> dict | None:
        return self._zeilen.get(int(fid))

    def _zustand_text(self, fid: int, monitor: str, schirme) -> str:
        if self._steuerung is None:
            return ""
        z = self._steuerung.status(fid)
        if z == "aus":
            return wahl.status_text(monitor, schirme) if monitor else "aus"
        return z

    def _status_auffrischen(self) -> None:
        if self._steuerung is None:
            return
        schirme = self._schirme()
        for fid, z in self._zeilen.items():
            an = z["an"]
            an.blockSignals(True)
            an.setChecked(self._steuerung.ist_an(fid))
            an.blockSignals(False)
            daten = z["combo"].currentData() or ""
            z["zustand"].setText(self._zustand_text(
                fid, "" if daten == WEB_WAHL else daten, schirme))
        self._warnung_auffrischen()

    # ── Aenderungen ──────────────────────────────────────────────────────────
    def _angaben(self, fid: int):
        from src.core.vj.bildschirm_profil import angaben_aus_json
        for f in self._state.get_patched_fixtures():
            if int(f.fid) == int(fid):
                return angaben_aus_json(getattr(f, "bildschirm_angaben", "") or "")
        return None

    def _speichern(self, fid: int, **werte) -> None:
        a = self._angaben(fid)
        if a is None:
            return
        for k, v in werte.items():
            setattr(a, k, v)
        self._state.update_fixture(int(fid), bildschirm_angaben=a.als_json())

    def _monitor_gewaehlt(self, fid: int, name) -> None:
        from src.core.vj.bildschirm_profil import AUSGABE_MONITOR, AUSGABE_WEB
        if name == WEB_WAHL:
            # VJ-17: der gemerkte Monitor bleibt, falls es zurueck geht.
            self._speichern(fid, ausgabe=AUSGABE_WEB)
        else:
            self._speichern(fid, monitor=str(name or ""), ausgabe=AUSGABE_MONITOR)
        z = self._zeilen.get(int(fid))
        if z is not None:
            z["web"].setEnabled(name == WEB_WAHL)
            # VJ-12/VJ-17: der eigene Prozess gilt nur fuer Monitor-Ausgaben.
            z["prozess"].setEnabled(name != WEB_WAHL)
        if self._steuerung is not None:
            self._steuerung.patch_abgleichen()
        self._status_auffrischen()
        self._warnung_auffrischen()

    def _prozess_gesetzt(self, fid: int, ein: bool) -> None:
        """VJ-12: eigener Ausgabeprozess an/aus; eine laufende Ausgabe
        wechselt sofort den Weg."""
        self._speichern(fid, prozess="an" if ein else "aus")
        if self._steuerung is not None:
            self._steuerung.patch_abgleichen()
        self._status_auffrischen()

    def _grenze_gesetzt(self, fid: int, wert: int) -> None:
        self._speichern(fid, weiss_grenze=int(wert))

    def _schalten(self, fid: int, ein: bool) -> None:
        if self._steuerung is None:
            return
        if ein:
            if self._steuerung.einschalten(fid) is None:
                QMessageBox.information(
                    self, "Bildschirm", "Die Ausgabe dieses Bildschirms lässt "
                    "sich gerade nicht öffnen.")
        else:
            self._steuerung.ausschalten(fid)
        self._status_auffrischen()

    def _alle_an(self) -> None:
        if self._steuerung is not None:
            self._steuerung.alle_ein()
        self._status_auffrischen()

    def _alle_aus(self) -> None:
        if self._steuerung is not None:
            self._steuerung.alle_aus()
        self._status_auffrischen()

    def _neu(self) -> int | None:
        from src.core.vj.bildschirm_profil import BildschirmAngaben, bildschirm_patchen
        z, s = self._combo_raster.currentData() or (2, 2)
        belegt = [self._angaben(f.fid).monitor for f in self._state.get_patched_fixtures()
                  if (getattr(f, "fixture_type", "") or "") == "screen"]
        angaben = BildschirmAngaben(monitor=wahl.vorschlag(self._schirme(), belegt))
        try:
            # VJ-5: neue Bildschirme bekommen den Clip-Modus (je Bereich
            # zusaetzlich Clip- und Overlay-Platz der Clip-Bank).
            fid = bildschirm_patchen(self._state, z, s, angaben=angaben, clip=True)
        except ValueError as e:
            QMessageBox.warning(self, "Bildschirm hinzufügen", str(e))
            return None
        self.neu_aufbauen()
        return fid

    def _web(self, fid: int) -> None:
        """VJ-17: Kopplung und Einstellungen eines Web-Bildschirms."""
        from src.ui import dialog_hilfe
        from src.ui.vj.web_bildschirm_dialog import WebBildschirmDialog
        dlg = WebBildschirmDialog(self._state, self._steuerung, int(fid), self)
        with dialog_hilfe.offen(dlg):
            dlg.exec()
        dlg.aufraeumen()
        self._status_auffrischen()

    def _texte(self, fid: int) -> None:
        a = self._angaben(fid)
        if a is None:
            return
        from src.ui import dialog_hilfe
        dlg = TexteDialog(a.texte, self)
        with dialog_hilfe.offen(dlg):
            if dlg.exec():
                self._speichern(fid, texte=dlg.texte())


class TexteDialog(QDialog):
    """Die 16 Textplaetze eines Bildschirms (Kanal ``vj_text`` waehlt sie)."""

    def __init__(self, texte, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Texte des Bildschirms")
        lay = QVBoxLayout(self)
        hinweis = QLabel("Platz 1–16 wählt der Kanal „Text“ eines Bereichs. "
                         "Texte stehen in der Show-Datei.")
        hinweis.setWordWrap(True)
        lay.addWidget(hinweis)
        raster = QGridLayout()
        self._felder: list[QLineEdit] = []
        from src.core.vj.bildschirm_profil import TEXT_PLAETZE
        liste = list(texte or [])
        for i in range(TEXT_PLAETZE):
            feld = QLineEdit(liste[i] if i < len(liste) else "")
            feld.setMaxLength(200)
            if _touch():
                feld.setMinimumHeight(TOUCH_MIN)
            raster.addWidget(QLabel(f"Text {i + 1}"), i % 8, (i // 8) * 2)
            raster.addWidget(feld, i % 8, (i // 8) * 2 + 1)
            self._felder.append(feld)
        lay.addLayout(raster)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        if _touch():
            for b in bb.buttons():
                b.setMinimumHeight(TOUCH_MIN)
        lay.addWidget(bb)

    def texte(self) -> list[str]:
        return [f.text() for f in self._felder]


def oeffnen(parent, state, steuerung, fid: int | None = None) -> None:
    """Dialog modal zeigen (Menue „Ausgabe“, Kontextmenue im Patch)."""
    from src.ui import dialog_hilfe
    dlg = BildschirmDialog(state, steuerung, parent, fid=fid)
    with dialog_hilfe.offen(dlg):
        try:
            dlg.exec()
        finally:
            if steuerung is not None:
                try:
                    steuerung.geaendert.disconnect(dlg._status_auffrischen)
                except (RuntimeError, TypeError):
                    pass
