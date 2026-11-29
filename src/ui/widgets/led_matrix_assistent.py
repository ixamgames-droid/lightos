"""FM-80: LED-Matrix-Assistent — eine eigene LED-Matrix als Geraet anlegen.

Fragt Pixel Breite x Hoehe, Flaeche in cm (-> Pixelabstand), Bauform,
Kanalformat je Pixel (optional Master-Dimmer/Strobe vorn), Verdrahtung und
Startecke sowie die Zeilen je Universum — und zeigt das Raster live mit
Nummerierung und Universums-Teilen. Ergebnis ist ein normales eigenes
Bibliotheks-Profil (``source='user'``); die Rechnung steht in
``src/core/led_matrix.py``, gespeichert wird ueber ``fixture_db``.

Einstiege: Patch -> „LED-Matrix…“ (dort auch gleich patchen), Menue
Datenbank -> „LED-Matrix-Assistent…“, „Fixture-Profil bearbeiten…“ ->
„Im Matrix-Assistenten…“ (nachtraeglich aendern).
"""
from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QVBoxLayout, QWidget,
)

from src.core import led_matrix as LM

TITEL = "LED-Matrix-Assistent"
#: Bis zu dieser Pixelzahl zeichnet die Vorschau jede Zelle mit Nummer.
VORSCHAU_ZELLEN_MAX = 4096
TEIL_FARBEN = ("#2f6f9f", "#7a4f9f", "#2f8f6f", "#9f6f2f", "#8f2f4f", "#4f6f2f")


#: FM-83: so viele Textzeilen hat der Meldungsbereich fest (die laengste
#: Meldung — Info mit Patch-Angabe — braucht bei Mindestbreite vier).
MELDUNG_ZEILEN = 5


def _touch() -> bool:
    try:
        from src.ui.touch_keyboard import is_touch_mode
        return bool(is_touch_mode())
    except Exception:
        return False


def _ueberschreiben_fragen(parent, pid, name, folgen) -> bool:
    from src.ui.widgets.fixture_generator import ueberschreiben_fragen
    return ueberschreiben_fragen(parent, pid, name, folgen)


def _state_oder_none():
    """Der AppState der geladenen Show — ``None``, wenn es keinen gibt."""
    try:
        from src.core.app_state import get_state
        return get_state()
    except Exception:
        return None


def ist_matrix_profil(profil_id, eng=None) -> bool:
    """True, wenn das Profil vom Assistenten stammt (Angaben gespeichert)."""
    from sqlalchemy.orm import Session
    from src.core.database import fixture_db as fdb
    from src.core.database.models import FixtureProfile
    try:
        with Session(eng if eng is not None else fdb.engine()) as s:
            p = s.get(FixtureProfile, int(profil_id))
            return p is not None and LM.angaben_von_profil(p) is not None
    except Exception:
        return False


class MatrixVorschau(QWidget):
    """Live-Vorschau: Raster in Anzeige-Lage, Zellen nach Universums-Teil
    gefaerbt, Pixelnummer (1-basiert, Verdrahtungsreihenfolge) in der Zelle,
    das erste Pixel markiert."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(220, 220)
        self._angaben: LM.MatrixAngaben | None = None
        self._zellen: dict[tuple[int, int], tuple[int, int]] = {}

    def setze(self, a: LM.MatrixAngaben | None) -> None:
        self._angaben = a
        self._zellen = {}
        if a is not None and not a.fehler():
            n = int(a.breite_px) * int(a.hoehe_px)
            if n <= VORSCHAU_ZELLEN_MAX:
                b = int(a.breite_px)
                for t in LM.teile(a):
                    for lokal in range(t.zeilen * b):
                        p = t.erstes_pixel + lokal
                        self._zellen[LM.pixel_platz(a, p)] = (p, t.index)
        self.update()

    def zelle(self, zeile: int, spalte: int):
        """``(pixelnummer_0basiert, teil)`` an einer Anzeige-Zelle (Tests)."""
        return self._zellen.get((zeile, spalte))

    def paintEvent(self, _ev):
        a = self._angaben
        p = QPainter(self)
        try:
            p.fillRect(self.rect(), QColor("#11151a"))
            if a is None or a.fehler():
                p.setPen(QColor("#8b949e"))
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                           "Keine gültige Matrix")
                return
            b, h = int(a.breite_px), int(a.hoehe_px)
            if a.bauform == "ring" and self._zellen:
                self._male_ring(p, b, h)
                return
            # Seitenverhaeltnis aus der Flaeche, sonst quadratische Pixel.
            pb, ph = a.pixelabstand_mm()
            vb = (pb / ph) if pb > 0 and ph > 0 else 1.0
            breite, hoehe = self.width() - 8, self.height() - 8
            zh = min(hoehe / h, breite / (b * vb))
            zb = zh * vb
            x0 = (self.width() - zb * b) / 2
            y0 = (self.height() - zh * h) / 2
            if not self._zellen:
                # Grosse Matrix: nur die Teile als Baender.
                for t in LM.teile(a):
                    z = LM.teil_anzeige_zeile(a, t)
                    p.fillRect(QRectF(x0, y0 + z * zh, zb * b, zh * t.zeilen),
                               QColor(TEIL_FARBEN[t.index % len(TEIL_FARBEN)]))
                return
            schrift = QFont(self.font())
            schrift.setPixelSize(max(6, int(min(zb, zh) * 0.38)))
            p.setFont(schrift)
            mit_zahl = min(zb, zh) >= 14
            for (r, c), (nr, teil) in self._zellen.items():
                rect = QRectF(x0 + c * zb, y0 + r * zh, zb, zh)
                farbe = QColor(TEIL_FARBEN[teil % len(TEIL_FARBEN)])
                if nr == 0:
                    farbe = QColor("#d29922")
                p.fillRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), farbe)
                if mit_zahl:
                    p.setPen(QColor("#ffffff"))
                    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(nr + 1))
            p.setPen(QPen(QColor("#e6edf3"), 1))
            p.drawRect(QRectF(x0, y0, zb * b, zh * h))
        finally:
            p.end()


    def ring_platz(self, zeile: int, spalte: int, b: int, h: int):
        """VIZ-116: Mitte und Radius einer Zelle in der Ring-Vorschau —
        Spalte = Winkel (oben beginnend, im Uhrzeigersinn), Zeile = Kranz
        (Zeile 0 aussen). ``(x, y, r)``."""
        cx, cy = self.width() / 2.0, self.height() / 2.0
        aussen = min(self.width(), self.height()) / 2.0 - 6
        band = aussen * 0.45
        schritt = band / max(1, h)
        rad = aussen - schritt * (zeile + 0.5)
        w = -math.pi / 2 + 2 * math.pi * (spalte + 0.5) / max(1, b)
        r = max(2.0, min(schritt * 0.45, math.pi * rad / max(1, b) * 0.9))
        return cx + math.cos(w) * rad, cy + math.sin(w) * rad, r

    def _male_ring(self, p: QPainter, b: int, h: int) -> None:
        """VIZ-116: Ring-Bauform als Kranz statt b bildhoher Streifen."""
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        schrift = QFont(self.font())
        _x, _y, r0 = self.ring_platz(0, 0, b, h)
        schrift.setPixelSize(max(6, int(r0 * 0.9)))
        p.setFont(schrift)
        mit_zahl = r0 >= 7
        for (zeile, spalte), (nr, teil) in self._zellen.items():
            x, y, r = self.ring_platz(zeile, spalte, b, h)
            farbe = QColor(TEIL_FARBEN[teil % len(TEIL_FARBEN)])
            if nr == 0:
                farbe = QColor("#d29922")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(farbe)
            p.drawEllipse(QRectF(x - r, y - r, 2 * r, 2 * r))
            if mit_zahl:
                p.setPen(QColor("#ffffff"))
                p.drawText(QRectF(x - r, y - r, 2 * r, 2 * r),
                           Qt.AlignmentFlag.AlignCenter, str(nr + 1))


class LedMatrixAssistent(QDialog):
    """Der Dialog. ``profil_id`` = vorhandenes Assistenten-Profil bearbeiten;
    ``state`` = AppState, dann wird „gleich patchen“ angeboten."""

    def __init__(self, parent=None, *, profil_id: int | None = None, state=None):
        super().__init__(parent)
        self.setWindowTitle(TITEL)
        self.saved_id: int | None = None
        self.gepatchte_fids: list[int] = []
        self.gespeichert_meldung = ""
        self._profil_id = profil_id
        self._name_alt: tuple[str, str] | None = None
        self._state = state
        a = LM.MatrixAngaben()
        if profil_id is not None:
            geladen = self._laden(profil_id)
            if geladen is not None:
                a = geladen
                self._name_alt = (a.hersteller, a.modell)
            else:
                self._profil_id = None
        self._baue(a)
        self._aktualisieren()

    # ── Laden ───────────────────────────────────────────────────────────
    def _laden(self, profil_id):
        from sqlalchemy.orm import Session
        from src.core.database import fixture_db as fdb
        from src.core.database.models import FixtureProfile
        with Session(fdb.engine()) as s:
            p = s.get(FixtureProfile, int(profil_id))
            if p is None or (p.source or "").lower() != "user":
                return None
            return LM.angaben_von_profil(p)

    # ── Aufbau ──────────────────────────────────────────────────────────
    def _baue(self, a: LM.MatrixAngaben) -> None:
        touch = _touch()
        haupt = QHBoxLayout(self)
        links = QVBoxLayout()
        haupt.addLayout(links, 0)

        def spin(lo, hi, wert, suffix=""):
            w = QSpinBox()
            w.setRange(lo, hi)
            w.setValue(int(wert))
            if suffix:
                w.setSuffix(suffix)
            w.valueChanged.connect(lambda *_: self._aktualisieren())
            return w

        def dspin(wert):
            w = QDoubleSpinBox()
            w.setRange(0.0, LM.FLAECHE_MAX_CM)
            w.setDecimals(1)
            w.setSuffix(" cm")
            w.setValue(float(wert))
            w.valueChanged.connect(lambda *_: self._aktualisieren())
            return w

        def combo(werte: dict, aktuell):
            w = QComboBox()
            for k, text in werte.items():
                w.addItem(text, k)
            w.setCurrentIndex(max(0, w.findData(aktuell)))
            w.currentIndexChanged.connect(lambda *_: self._aktualisieren())
            return w

        g_name = QGroupBox("Gerät")
        f = QFormLayout(g_name)
        self.ed_hersteller = QLineEdit(a.hersteller)
        self.ed_modell = QLineEdit(a.modell)
        for e in (self.ed_hersteller, self.ed_modell):
            e.textChanged.connect(lambda *_: self._aktualisieren())
        f.addRow("Hersteller:", self.ed_hersteller)
        f.addRow("Modell:", self.ed_modell)
        self.cb_bauform = combo(LM.BAUFORM_TEXT, a.bauform)
        self.cb_bauform.setToolTip(
            "Bauform für das 3D-Bild (Panel, Vorhang, Leiste, Ring, Säule).")
        f.addRow("Bauform:", self.cb_bauform)
        links.addWidget(g_name)

        g_gr = QGroupBox("Größe")
        f = QFormLayout(g_gr)
        self.sp_breite = spin(1, LM.PIXEL_MAX, a.breite_px, " Pixel")
        self.sp_hoehe = spin(1, LM.PIXEL_MAX, a.hoehe_px, " Pixel")
        f.addRow("Breite:", self.sp_breite)
        f.addRow("Höhe:", self.sp_hoehe)
        self.sp_breite_cm = dspin(a.breite_cm)
        self.sp_hoehe_cm = dspin(a.hoehe_cm)
        f.addRow("Fläche breit:", self.sp_breite_cm)
        f.addRow("Fläche hoch:", self.sp_hoehe_cm)
        self.lbl_abstand = QLabel("")
        f.addRow("Pixelabstand:", self.lbl_abstand)
        self._f_groesse = f                     # VIZ-116: Ring-Beschriftung
        links.addWidget(g_gr)

        g_k = QGroupBox("Kanäle und Verdrahtung")
        f = QFormLayout(g_k)
        self.cb_format = combo({k: k for k in LM.FORMATE}, a.format)
        self.cb_format.setToolTip("Reihenfolge der Farbkanäle je Pixel, "
                                  "wie der Controller sie erwartet.")
        f.addRow("Kanalformat je Pixel:", self.cb_format)
        self.chk_master = QCheckBox("Master-Dimmer vorn")
        self.chk_master.setChecked(bool(a.master))
        self.chk_strobe = QCheckBox("Strobe vorn")
        self.chk_strobe.setChecked(bool(a.strobe))
        for c in (self.chk_master, self.chk_strobe):
            c.setToolTip("Steht am Anfang jedes Universums-Teils.")
            c.toggled.connect(lambda *_: self._aktualisieren())
        f.addRow("", self.chk_master)
        f.addRow("", self.chk_strobe)
        self.cb_verdrahtung = combo(LM.VERDRAHTUNG_TEXT, a.verdrahtung)
        f.addRow("Verdrahtung:", self.cb_verdrahtung)
        self.cb_startecke = combo(LM.STARTECKE_TEXT, a.startecke)
        f.addRow("Erstes Pixel:", self.cb_startecke)
        self.sp_zeilen = spin(0, LM.PIXEL_MAX, a.zeilen_je_teil)
        self.sp_zeilen.setSpecialValueText("so viele wie passen")
        self.sp_zeilen.setToolTip(
            "Ganze Zeilen je Universum. Ein Pixel wird nie über eine "
            "Universumsgrenze geteilt; jeder Teil wird ein eigenes Gerät.")
        f.addRow("Zeilen je Universum:", self.sp_zeilen)
        links.addWidget(g_k)

        # FM-83: Info und Fehler stehen in einem Bereich FESTER Hoehe. Vorher
        # wuchs/schrumpfte er mit der Meldung (1 bis 4 Zeilen), und die
        # Felder darueber rutschten um 10-20 px — ein Klick auf
        # „Verdrahtung“ traf dann „Erstes Pixel“.
        self.meldungsbereich = QWidget()
        mb = QVBoxLayout(self.meldungsbereich)
        mb.setContentsMargins(0, 0, 0, 0)
        mb.setSpacing(0)
        self.lbl_info = QLabel("")
        self.lbl_info.setWordWrap(True)
        mb.addWidget(self.lbl_info)
        self.lbl_fehler = QLabel("")
        self.lbl_fehler.setWordWrap(True)
        self.lbl_fehler.setStyleSheet("color: #ff7b72;")
        mb.addWidget(self.lbl_fehler)
        mb.addStretch(1)
        self.meldungsbereich.setFixedHeight(
            self.lbl_info.fontMetrics().lineSpacing() * MELDUNG_ZEILEN + 4)
        links.addWidget(self.meldungsbereich)

        zeile = QHBoxLayout()
        self.chk_patchen = QCheckBox("Gleich patchen ab Universum")
        self.sp_universum = QSpinBox()
        self.sp_universum.setRange(1, LM.UNIVERSUM_MAX)
        self.sp_universum.setValue(self._freies_universum())
        self.chk_patchen.setChecked(self._state is not None and self._profil_id is None)
        self.chk_patchen.toggled.connect(lambda *_: self._aktualisieren())
        self.sp_universum.valueChanged.connect(lambda *_: self._aktualisieren())
        zeile.addWidget(self.chk_patchen)
        zeile.addWidget(self.sp_universum)
        zeile.addStretch(1)
        self.chk_patchen.setVisible(self._state is not None)
        self.sp_universum.setVisible(self._state is not None)
        links.addLayout(zeile)
        links.addStretch(1)

        knoepfe = QHBoxLayout()
        knoepfe.addStretch(1)
        self.btn_abbrechen = QPushButton("Abbrechen")
        self.btn_abbrechen.clicked.connect(self.reject)
        self.btn_speichern = QPushButton(
            "Profil aktualisieren" if self._profil_id is not None
            else "In Bibliothek speichern")
        self.btn_speichern.setDefault(True)
        self.btn_speichern.clicked.connect(self.speichern)
        for b in (self.btn_abbrechen, self.btn_speichern):
            if touch:
                b.setMinimumHeight(44)
            knoepfe.addWidget(b)
        links.addLayout(knoepfe)

        rechts = QVBoxLayout()
        rechts.addWidget(QLabel("Vorschau (Nummer = Reihenfolge am Controller, "
                                "Farbe = Universum):"))
        self.vorschau = MatrixVorschau()
        rechts.addWidget(self.vorschau, 1)
        haupt.addLayout(rechts, 1)
        if touch:
            for w in self.findChildren(QWidget):
                if isinstance(w, (QSpinBox, QDoubleSpinBox, QComboBox, QLineEdit,
                                  QCheckBox)):
                    w.setMinimumHeight(44)
        self.resize(900, 640)

    def _freies_universum(self) -> int:
        try:
            belegt = {int(f.universe) for f in self._state.get_patched_fixtures()}
        except Exception:
            return 1
        return min(LM.UNIVERSUM_MAX, (max(belegt) + 1) if belegt else 1)

    # ── Zustand ─────────────────────────────────────────────────────────
    def angaben(self) -> LM.MatrixAngaben:
        return LM.MatrixAngaben(
            hersteller=self.ed_hersteller.text().strip(),
            modell=self.ed_modell.text().strip(),
            breite_px=int(self.sp_breite.value()),
            hoehe_px=int(self.sp_hoehe.value()),
            breite_cm=float(self.sp_breite_cm.value()),
            hoehe_cm=float(self.sp_hoehe_cm.value()),
            bauform=self.cb_bauform.currentData(),
            format=self.cb_format.currentData(),
            master=self.chk_master.isChecked(),
            strobe=self.chk_strobe.isChecked(),
            verdrahtung=self.cb_verdrahtung.currentData(),
            startecke=self.cb_startecke.currentData(),
            zeilen_je_teil=int(self.sp_zeilen.value()),
        )

    def _aktualisieren(self) -> None:
        a = self.angaben()
        pb, ph = a.pixelabstand_mm()
        self.lbl_abstand.setText(f"{pb:g} × {ph:g} mm" if pb and ph else "—")
        # VIZ-116: beim Ring ist „Breite“ der Aussendurchmesser (wie im 3D,
        # matrix_formen.js) und „Höhe“ die Breite des Pixel-Bands — so heissen
        # die Felder dann auch, und der Abstand gilt entlang des Rings.
        ring = a.bauform == "ring"
        for feld, normal, beim_ring in (
                (self.sp_breite_cm, "Fläche breit:", "Durchmesser:"),
                (self.sp_hoehe_cm, "Fläche hoch:", "Bandbreite:")):
            fl = getattr(self, "_f_groesse", None)
            lbl = fl.labelForField(feld) if fl is not None else None
            if lbl is not None:
                lbl.setText(beim_ring if ring else normal)
        if ring and a.breite_px > 0 and a.breite_cm > 0:
            # Wie matrix_formen.js: Band = min(Radius, Hoehe), die aeussere
            # Pixelreihe liegt eine halbe Reihenbreite innerhalb des Rands.
            d = float(a.breite_cm)
            band = min(d / 2.0, float(a.hoehe_cm) if a.hoehe_cm > 0 else d / 2.0)
            rad = max(0.0, d / 2.0 - 0.5 * band / max(1, int(a.hoehe_px)))
            umfang = 2.0 * math.pi * rad
            entlang = umfang * 10.0 / int(a.breite_px)
            self.lbl_abstand.setText(
                f"{entlang:.1f} mm entlang des Rings "
                f"(Pixelkreis {umfang:.0f} cm)")
        fehler = a.fehler()
        if (not fehler and self._state is not None
                and self.chk_patchen.isChecked()):
            n, u = len(LM.teile(a)), int(self.sp_universum.value())
            if u + n - 1 > LM.UNIVERSUM_MAX:
                fehler.append(
                    f"{n} Universen ab Universum {u} gehen über Universum "
                    f"{LM.UNIVERSUM_MAX} hinaus — höchstens ab Universum "
                    f"{max(1, LM.UNIVERSUM_MAX - n + 1)} patchen.")
        self.lbl_fehler.setText("\n".join(fehler))
        self.btn_speichern.setEnabled(not fehler)
        if fehler:
            self.lbl_info.setText("")
        else:
            tl = LM.teile(a)
            kan = sum(t.kanaele for t in tl)
            text = (f"{a.breite_px * a.hoehe_px} Pixel, {kan} Kanäle, "
                    f"{len(tl)} Universum" + ("" if len(tl) == 1 else "/Universen")
                    + f" à {a.zeilen_teil()} Zeilen "
                    f"({a.zeilen_teil() * a.breite_px} Pixel je Universum — "
                    "so am Pixel-Controller einstellen).")
            if len(tl) > 1:
                text += (f" Jeder Teil wird ein eigenes Gerät; dazu eine "
                         f"Gruppe über die ganze Matrix.")
            if self._state is not None and self.chk_patchen.isChecked():
                u = int(self.sp_universum.value())
                text += (f" Patch: Universum {u}" +
                         (f"–{u + len(tl) - 1}" if len(tl) > 1 else "") + ", Adresse 1.")
            self.lbl_info.setText(text)
        self.vorschau.setze(a)

    # ── Speichern ───────────────────────────────────────────────────────
    def speichern(self) -> bool:
        from src.core.database import fixture_db as fdb
        a = self.angaben()
        try:
            payload = LM.profil_payload(a)
        except ValueError as e:
            QMessageBox.warning(self, TITEL, str(e))
            return False
        from src.core.kopfformular import kopf_beanstandung
        beanstandung = kopf_beanstandung(a.hersteller, a.modell)
        if beanstandung:
            QMessageBox.warning(self, TITEL, beanstandung)
            return False
        from src.ui.widgets.fixture_generator import profil_dubletten
        name_bleibt = (self._name_alt is not None and
                       fdb.profil_schluessel(*self._name_alt)
                       == fdb.profil_schluessel(a.hersteller, a.modell))
        try:
            andere = [] if name_bleibt else profil_dubletten(
                a.hersteller, a.modell, ohne=self._profil_id)
        except Exception as e:
            QMessageBox.warning(self, TITEL, f"Bibliothek nicht lesbar:\n{e}")
            return False
        if andere:
            QMessageBox.warning(
                self, TITEL,
                f"„{a.hersteller} / {a.modell}“ steht schon in der Bibliothek. "
                "Bitte einen anderen Modellnamen wählen.")
            return False
        try:
            if self._profil_id is not None:
                from src.ui.widgets.fixture_editor import (_gepatchte_geraete,
                                                            profil_patch_folgen)
                folgen = profil_patch_folgen(
                    self._profil_id, _gepatchte_geraete(),
                    [(m["name"], m["channel_count"]) for m in payload["modes"]],
                    name_alt=self._name_alt, name_neu=(a.hersteller, a.modell))
                # FM-82: geaenderte Verdrahtung/Startecke erreicht auch die
                # schon gepatchten Teile — das sagt dieselbe Rueckfrage.
                state = self._state if self._state is not None else _state_oder_none()
                folgen = folgen + LM.teile_nachziehen_folgen(
                    state, self._profil_id, a)
                if not _ueberschreiben_fragen(
                        self, self._profil_id, f"{a.hersteller} {a.modell}", folgen):
                    return False
                from src.ui.dialog_hilfe import sanduhr
                with sanduhr():       # FM-83: grosse Matrix = 2400 Kanaele
                    pid = fdb.update_user_profile(self._profil_id, payload)
                    try:
                        from src.core.app_state import profil_geaendert
                        profil_geaendert(pid)
                    except Exception:
                        pass
                self.gespeichert_meldung = f"LED-Matrix „{a.modell}“ aktualisiert."
                if state is not None:
                    try:
                        with sanduhr():
                            n = LM.teile_nachziehen(state, int(pid), a)
                    except Exception as e:
                        n = 0
                        QMessageBox.warning(
                            self, TITEL, "Profil gespeichert, aber die gepatchten "
                            f"Teile nicht nachgezogen:\n{e}")
                    if n:
                        self.gespeichert_meldung += f" {n} gepatchte(r) Teil(e) nachgezogen."
            else:
                pid = fdb.create_user_profile(payload)
                self.gespeichert_meldung = f"LED-Matrix „{a.modell}“ gespeichert."
        except Exception as e:
            QMessageBox.warning(self, TITEL, f"Fehlgeschlagen:\n{e}")
            return False
        self.saved_id = int(pid)
        try:
            from src.core.app_state import clear_channel_cache
            clear_channel_cache()
        except Exception:
            pass
        if self._state is not None and self.chk_patchen.isChecked():
            try:
                self.gepatchte_fids = LM.matrix_patchen(
                    self._state, self.saved_id, int(self.sp_universum.value()))
                self.gespeichert_meldung += (
                    f" {len(self.gepatchte_fids)} Gerät(e) gepatcht.")
            except Exception as e:
                QMessageBox.warning(
                    self, TITEL,
                    f"Profil gespeichert, aber nicht gepatcht:\n{e}")
        elif self._profil_id is None:
            # OUT-85 (5e): sagen, wie es weitergeht, statt still zu schliessen.
            self.gespeichert_meldung += (
                " Noch nicht gepatcht — im Patch-Reiter hinzufügen.")
        try:
            from src.core.sync import SyncEvent, get_sync
            from src.ui.dialog_hilfe import sanduhr
            with sanduhr():
                get_sync().emit(SyncEvent.REFRESH_ALL, None)
        except Exception:
            pass
        self.accept()
        return True


def assistent_oeffnen(parent, *, state=None, patchen_vorgabe: bool | None = None,
                      nach_speichern=None) -> int | None:
    """OUT-85 (5e): Assistent fuer ein NEUES Profil oeffnen, danach Rueckmeldung.

    Aus Datenbank > LED-Matrix-Assistent schloss „In Bibliothek speichern“
    ohne ein Wort und ohne „gleich patchen“, weil kein AppState mitkam. Jetzt
    kommt er mit (``state``, sonst der geladene), ``patchen_vorgabe`` setzt den
    Haken vor, und die Meldung (gespeichert, ggf. „n Gerät(e) gepatcht“) steht
    in der Statusleiste des Fensters. Gibt die Profil-ID zurueck oder ``None``.
    """
    from src.ui import dialog_hilfe
    if state is None:
        state = _state_oder_none()
    dlg = LedMatrixAssistent(parent, state=state)
    if patchen_vorgabe is not None and state is not None:
        dlg.chk_patchen.setChecked(bool(patchen_vorgabe))
    with dialog_hilfe.offen(dlg):
        if not dlg.exec() or dlg.saved_id is None:
            return None
        pid, meldung = int(dlg.saved_id), dlg.gespeichert_meldung
    if nach_speichern is not None:
        try:
            nach_speichern(pid)
        except Exception:
            pass
    meldung_zeigen(parent, meldung)
    return pid


def meldung_zeigen(parent, text: str, ms: int = 8000) -> bool:
    """Meldung in der Statusleiste des Fensters von ``parent``; ohne
    Statusleiste ein kurzer Hinweis-Dialog. ``True`` = gezeigt."""
    if not text:
        return False
    fenster = parent.window() if parent is not None else None
    leiste = getattr(fenster, "statusBar", None)
    if callable(leiste):
        try:
            leiste().showMessage(text, ms)
            return True
        except Exception:
            pass
    QMessageBox.information(parent, TITEL, text)
    return True
