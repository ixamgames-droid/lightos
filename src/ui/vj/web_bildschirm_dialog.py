"""VJ-17: „Web-Bildschirm koppeln“ — QR-Code und Adresse, Bildrate,
Qualitaet und Takt-Vorlauf eines Web-Bildschirms, verbundene Browser.

Die Kopplung nutzt dieselbe Mechanik wie die Handy-Fernbedienung (WEB-11):
QR-Code aus ``src/web/qr_code.py``, Adresswahl und Zustand aus
``handy_verbindung`` (Server laeuft, im Netz erreichbar). Der Link traegt den
**Bildschirm-Schluessel** — eine eigene Schluesselart, die nur die
Anzeige-Seite oeffnet und nichts steuern kann. Wie bei der Handy-Konsole steht
der Link nie im Fenstertitel, Tooltip oder Protokoll; sichtbar wird er nur auf
Knopfdruck (fuer Geraete ohne Kamera, z. B. einen Smart-TV).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from src.ui.vj.bildschirm_dialog import TOUCH_MIN, _touch

QR_KANTE = 260


class WebBildschirmDialog(QDialog):
    def __init__(self, state, steuerung, fid: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Web-Bildschirm koppeln")
        self._state = state
        self._steuerung = steuerung
        self._fid = int(fid)
        self._url = ""
        lay = QVBoxLayout(self)
        info = QLabel(
            "Ein Gerät mit Browser (Tablet, Handy, Smart-TV, Laptop am Beamer) "
            "im selben Netz wird zu diesem Bildschirm: Code scannen oder Adresse "
            "öffnen, dann auf die Seite tippen für Vollbild. Die Seite zeigt nur "
            "das Bild und steuert nichts. Bricht die Verbindung ab, wird sie "
            "nach einer Sekunde schwarz.")
        info.setWordWrap(True)
        lay.addWidget(info)

        self._qr = QLabel()
        self._qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._qr.setMinimumSize(QR_KANTE, QR_KANTE)
        lay.addWidget(self._qr)
        self._schritt = QLabel("")
        self._schritt.setWordWrap(True)
        lay.addWidget(self._schritt)
        self._adresse = QLabel("")
        self._adresse.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._adresse.setWordWrap(True)
        lay.addWidget(self._adresse)
        zeile = QHBoxLayout()
        self._btn_link = QPushButton("Link mit Schlüssel zeigen")
        self._btn_link.setToolTip(
            "Für Geräte ohne Kamera: den ganzen Link zum Abtippen zeigen. "
            "Nur im eigenen Netz zeigen.")
        self._btn_link.setCheckable(True)
        self._btn_link.toggled.connect(lambda _a: self.auffrischen())
        zeile.addWidget(self._btn_link)
        zeile.addStretch(1)
        lay.addLayout(zeile)

        a = steuerung.angaben_von(self._fid) if steuerung is not None else None
        form = QFormLayout()
        self.fps = QSpinBox()
        self.fps.setRange(1, 30)
        self.fps.setSuffix(" Bilder/s")
        self.fps.setToolTip("Höchste Bildrate zum Browser. Weniger schont WLAN "
                            "und Rechner; der Renderer bleibt davon unberührt.")
        self.qualitaet = QSpinBox()
        self.qualitaet.setRange(20, 95)
        self.qualitaet.setSuffix(" %")
        self.qualitaet.setToolTip("JPEG-Qualität. Weniger = kleinere Bilder im WLAN.")
        self.vorlauf = QSpinBox()
        self.vorlauf.setRange(0, 1000)
        self.vorlauf.setSingleStep(10)
        self.vorlauf.setSuffix(" ms")
        self.vorlauf.setToolTip(
            "Takt-Vorlauf: der Inhalt rechnet um so viel voraus, damit er trotz "
            "Netz- und Browser-Verzögerung auf dem Beat sitzt. Ändert nur die "
            "Phase, nie Helligkeit oder Farbe.")
        if a is not None:
            self.fps.setValue(int(a.web_fps))
            self.qualitaet.setValue(int(a.web_qualitaet))
            self.vorlauf.setValue(int(a.web_vorlauf_ms))
        self.fps.editingFinished.connect(self._speichern)
        self.qualitaet.editingFinished.connect(self._speichern)
        self.vorlauf.editingFinished.connect(self._speichern)
        form.addRow("Bildrate", self.fps)
        form.addRow("Qualität", self.qualitaet)
        form.addRow("Takt-Vorlauf", self.vorlauf)
        self.clients = QLabel("")
        form.addRow("Verbunden", self.clients)
        lay.addLayout(form)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        if _touch():
            for w in self.findChildren(QWidget):
                if isinstance(w, (QPushButton, QSpinBox)):
                    w.setMinimumHeight(TOUCH_MIN)

        self._uhr = QTimer(self)
        self._uhr.setInterval(1000)
        self._uhr.timeout.connect(self._clients_auffrischen)
        self._uhr.start()
        self._schnittstellen = None
        self.auffrischen()

    # ── Anzeige ──────────────────────────────────────────────────────────────
    def lage(self):
        from src.web import handy_verbindung as hv
        return hv.bildschirm_lage(self._fid, schnittstellen=self._schnittstellen)

    def auffrischen(self) -> None:
        try:
            lage = self.lage()
        except Exception as e:
            from src.core.diagnose_log import melde_still
            melde_still("vj.web.kopplung", e)
            lage = None
        if lage is not None and lage.bereit:
            self._url = lage.url
            from src.ui.widgets.handy_qr import qr_pixmap
            self._qr.setPixmap(qr_pixmap(lage.url, QR_KANTE,
                                         self.devicePixelRatioF()))
            self._schritt.setText("Mit der Kamera des Geräts scannen.")
            ohne = lage.url.split("?", 1)[0]
            self._adresse.setText(lage.url if self._btn_link.isChecked() else
                                  f"Adresse: {ohne}  (Schlüssel steckt im Code)")
            self._btn_link.setEnabled(True)
        else:
            self._url = ""
            self._qr.clear()
            self._qr.setText("—")
            schritt = lage.schritt if lage is not None else ""
            self._schritt.setText(
                (schritt + " " if schritt else "")
                + "Das Web-Interface einschalten: Ausgabe → Web-Remote: "
                  "Verbindung & Token → „Handy verbinden“.")
            self._adresse.setText("")
            self._btn_link.setEnabled(False)
        self._clients_auffrischen()

    def url(self) -> str:
        return self._url

    def _clients_auffrischen(self) -> None:
        st = self._steuerung
        if st is None:
            self.clients.setText("")
            return
        if not st.ist_an(self._fid):
            self.clients.setText("Ausgabe aus — im Dialog „Bildschirme“ "
                                 "einschalten")
            return
        self.clients.setText(st.status(self._fid))

    # ── Speichern ────────────────────────────────────────────────────────────
    def _speichern(self) -> None:
        st = self._steuerung
        a = st.angaben_von(self._fid) if st is not None else None
        if a is None:
            return
        a.web_fps = int(self.fps.value())
        a.web_qualitaet = int(self.qualitaet.value())
        a.web_vorlauf_ms = int(self.vorlauf.value())
        self._state.update_fixture(self._fid, bildschirm_angaben=a.als_json())
        if st is not None:
            st.patch_abgleichen()

    def aufraeumen(self) -> None:
        self._uhr.stop()
