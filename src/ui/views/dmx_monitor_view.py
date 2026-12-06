"""DMX Monitor View - displays all 512 DMX channels in a 32x16 grid."""
from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton,
    QSpinBox, QCheckBox, QLineEdit, QToolTip,
)
from PySide6.QtCore import Qt, QTimer, QRect, QSize, QEvent
from PySide6.QtGui import QPainter, QColor, QFont, QFontMetrics, QPen
from src.core.app_state import get_state
# U-4/SD-03: Kanal-Funktion (Kürzel + Farbe) — dieselben Helfer wie der Simple Desk.
from src.ui.views.simple_desk import channel_function_color, channel_function_abbrev
from src.ui import monitor_ausgang


COLS = 32
ROWS = 16
CELL_W = 36
CELL_H = 30


def kuerzel_zeile(text: str, fm: QFontMetrics, breite: int) -> str:
    """UI-101(6): Kuerzel-Zeile einer Zelle auf ``breite`` Pixel bringen.

    Passt der Text, bleibt er unveraendert (wird zentriert gezeichnet); sonst
    rechts mit „…" gekuerzt — der Anfang (Geraete-Kuerzel) bleibt lesbar."""
    return fm.elidedText(text, Qt.TextElideMode.ElideRight, max(0, int(breite)))


class DmxGrid(QWidget):
    """Custom widget that paints all 512 channels as a colored grid."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._values = [0] * 512
        self._patched_addrs: set[int] = set()  # DMX addresses occupied by patched fixtures
        self._highlighted: set[int] = set()    # filter highlights
        # U-4/SD-03: addr -> (Geräte-Kürzel, Attribut, voller Tooltip-Text)
        self._cell_info: dict[int, tuple[str, str, str]] = {}
        # OUT-75: Text ueber dem Raster, wenn es nichts zu zeigen gibt
        # (Universum nicht angelegt). Leer = normales Raster.
        self._leer_text = ""
        self.setMinimumSize(COLS * CELL_W, ROWS * CELL_H)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(),
                           self.sizePolicy().verticalPolicy())

    def set_values(self, values: list[int]):
        if len(values) >= 512:
            self._values = list(values[:512])
        else:
            self._values = list(values) + [0] * (512 - len(values))
        self.update()

    def set_leer(self, text: str = ""):
        """OUT-75: das Raster als leer kennzeichnen (``text`` quer darueber) —
        oder mit ``""`` wieder normal zeigen. Die Werte setzt der Aufrufer
        selbst auf 0; hier geht es nur darum, dass ein leeres Raster nicht wie
        eines aussieht, in dem alle Kanaele auf 0 STEHEN."""
        text = str(text or "")
        if text != self._leer_text:
            self._leer_text = text
            self.update()

    def leer_text(self) -> str:
        return self._leer_text

    def set_patched_addrs(self, addrs):
        self._patched_addrs = set(addrs)
        self.update()

    def set_highlighted(self, addrs):
        self._highlighted = set(addrs)
        self.update()

    def set_cell_info(self, info: dict[int, tuple[str, str, str]]):
        """U-4/SD-03: Patch-Kontext je Adresse (Geräte-Kürzel, Attribut, Tooltip)."""
        self._cell_info = dict(info)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(COLS * CELL_W, ROWS * CELL_H)

    def event(self, e):
        # U-4/SD-03: voller Kanalname (Gerät + Kanal) als Tooltip pro Zelle.
        if e.type() == QEvent.Type.ToolTip:
            cw = self.width() / COLS
            chh = self.height() / ROWS
            pos = e.pos()
            col = int(pos.x() // cw) if cw else -1
            row = int(pos.y() // chh) if chh else -1
            if 0 <= col < COLS and 0 <= row < ROWS:
                chan_no = row * COLS + col + 1
                val = self._values[chan_no - 1] if chan_no - 1 < len(self._values) else 0
                info = self._cell_info.get(chan_no)
                if info:
                    QToolTip.showText(e.globalPos(), f"CH {chan_no}: {info[2]}  =  {val}", self)
                else:
                    QToolTip.showText(e.globalPos(), f"CH {chan_no}  =  {val}", self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        cw = self.width() / COLS
        ch = self.height() / ROWS
        small_font = QFont("Segoe UI", 7)
        big_font = QFont("Courier New", 10)
        big_font.setBold(True)
        small_fm = QFontMetrics(small_font)

        for ch_idx in range(512):
            row = ch_idx // COLS
            col = ch_idx % COLS
            x = col * cw
            y = row * ch
            val = self._values[ch_idx]
            chan_no = ch_idx + 1
            info = self._cell_info.get(chan_no)   # (Kürzel, Attribut, Tooltip) o. None
            # Background
            shade = int(val * 0.85)
            if val == 0:
                bg = QColor(22, 22, 28)
            elif val < 128:
                bg = QColor(shade // 3, shade // 3, shade)
            else:
                bg = QColor(shade, shade, shade)
            p.fillRect(int(x), int(y), int(cw) + 1, int(ch) + 1, bg)

            # U-4/SD-03: gepatchte Zelle dezent in der Kanal-Funktionsfarbe tönen.
            if info:
                tint = QColor(channel_function_color(info[1]))
                tint.setAlpha(40)
                p.fillRect(int(x), int(y), int(cw) + 1, int(ch) + 1, tint)

            # Border (patched/normal)
            if chan_no in self._highlighted:
                p.setPen(QPen(QColor("#FFD700"), 2))
            elif chan_no in self._patched_addrs:
                p.setPen(QPen(QColor("#0978FF"), 1))
            else:
                p.setPen(QPen(QColor(40, 40, 50), 1))
            p.drawRect(int(x), int(y), int(cw), int(ch))

            # Channel number (top, small)
            p.setFont(small_font)
            p.setPen(QColor("#888888") if val < 100 else QColor("#dddddd"))
            p.drawText(int(x) + 2, int(y) + 2, int(cw) - 4, 12,
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                       str(chan_no))

            # Value (center, big) — bei Patch-Kontext unten Platz für die Kürzel-Zeile.
            label_h = 11 if info else 0
            p.setFont(big_font)
            p.setPen(QColor("#ffffff") if val > 80 else QColor("#aaaaaa"))
            p.drawText(int(x), int(y), int(cw), int(ch) - label_h,
                       Qt.AlignmentFlag.AlignCenter, str(val))

            # U-4/SD-03: Geräte-Kürzel + Kanal-Funktion (z. B. 'PAR 1 R') unten,
            # in der Funktionsfarbe; voller Name steckt im Tooltip.
            if info:
                short, attr = info[0], info[1]
                abbrev = channel_function_abbrev(attr)
                text = f"{short} {abbrev}".strip()
                p.setFont(small_font)
                p.setPen(QColor(channel_function_color(attr)))
                # UI-101(6): zu lange Kuerzel rechts mit „…" kuerzen — zentriert
                # gezeichnet fehlten sonst Anfang UND Ende („AR 10 Din").
                p.drawText(int(x) + 1, int(y) + int(ch) - 11, int(cw) - 2, 10,
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                           kuerzel_zeile(text, small_fm, int(cw) - 2))
        if self._leer_text:
            # OUT-75: abdunkeln und sagen, warum hier nichts steht.
            p.fillRect(self.rect(), QColor(12, 12, 16, 200))
            hinweis = QFont("Segoe UI", 13)
            hinweis.setBold(True)
            p.setFont(hinweis)
            p.setPen(QColor("#b0b6c0"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._leer_text)
        p.end()


class DmxMonitorView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = get_state()
        self._setup_ui()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(33)  # ~30 Hz

        # Zentraler StateSync
        try:
            from src.core.sync import get_sync, SyncEvent
            sync = get_sync()
            sync.subscribe(SyncEvent.REFRESH_ALL, lambda *_: self._sync_refresh())
            sync.subscribe(SyncEvent.PATCH_CHANGED, lambda *_: self._sync_refresh())
        except Exception as e:
            print(f"[dmx_monitor_view] sync subscribe error: {e}")

    def _sync_refresh(self):
        try:
            self._refresh_patched()
            self._refresh()
        except Exception as e:
            print(f"[dmx_monitor_view] sync_refresh error: {e}")

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)

        # Top toolbar
        top = QHBoxLayout()
        top.addWidget(QLabel("Universum:"))
        self._combo_univ = QComboBox()
        # OUT-52: 1–32 wie Patch und Ausgabe-Konfiguration. Das 1–16-Limit
        # machte gepatchte Geraete auf U17–U32 im Monitor unsichtbar — im
        # Output-Tab war genau das schon korrigiert (`output_view.py:73`),
        # hier nicht.
        for u in range(1, 33):
            self._combo_univ.addItem(f"Universum {u}", u)
        self._combo_univ.currentIndexChanged.connect(self._refresh_patched)
        top.addWidget(self._combo_univ)

        top.addSpacing(20)
        top.addWidget(QLabel("Hervorgehobene Kanäle:"))
        self._edit_filter = QLineEdit()
        self._edit_filter.setPlaceholderText("z.B. 1,5,10-20")
        self._edit_filter.setFixedWidth(160)
        self._edit_filter.textChanged.connect(self._on_filter_changed)
        top.addWidget(self._edit_filter)

        # ★ OUT-52: Sagt, ob das gezeigte Bild ueberhaupt irgendwo hingeht.
        # Der Monitor zeigt `get_display_frame`, und das ist der GERECHNETE
        # Frame — er entsteht, bevor nachgesehen wird, ob es einen Adapter
        # gibt. Ohne diesen Hinweis sieht ein Universum ohne Ausgang exakt so
        # aus wie eines, das sendet; genau diese Verwechslung hat am
        # 2026-08-05 die Fehlersuche verlaengert.
        # OUT-75 (c): hat das Universum mehrere Ausgabewege, zeigt der Monitor
        # EINEN davon — den hier gewaehlten. Sie senden nur dann Verschiedenes,
        # wenn die NOT-AUS-Sperre eines Wegs greift (OUT-64); die Auswahl
        # erscheint deshalb erst bei mehr als einem Weg.
        self._lbl_weg = QLabel("Ausgang:")
        self._combo_weg = QComboBox()
        self._combo_weg.setToolTip(
            "Welcher Ausgabeweg dieses Universums gezeigt wird. Die Wege senden\n"
            "nur dann Verschiedenes, wenn der Laser-NOT-AUS einen von ihnen sperrt.")
        self._lbl_weg.setVisible(False)
        self._combo_weg.setVisible(False)
        top.addSpacing(12)
        top.addWidget(self._lbl_weg)
        top.addWidget(self._combo_weg)

        self._lbl_ausgang = QLabel("")
        self._lbl_ausgang.setStyleSheet("font-size: 11px;")
        top.addWidget(self._lbl_ausgang)

        top.addStretch(1)
        root.addLayout(top)

        # UI-64(f): Legende in eigener Zeile und umbrechend. Neben der
        # OUT-52-Warnung („⚠ Universe 1 hat keinen Ausgang — nur gerechnet")
        # passte sie bei 1600 px nicht mehr in die Werkzeugzeile und wurde
        # rechts abgeschnitten („…Blau/Positic").
        self._lbl_legend = QLabel(
            'Blauer Rahmen = gepatcht  |  Gelber Rahmen = hervorgehoben  |  '
            'Farbige Kürzel = Kanalfunktion (z. B. Rot = Rot-Farbkanal, '
            'Gelb = Dimmer, Blau = Blau/Position)'
        )
        # UI-24a: kräftigeres Grau für besseren Kontrast auf dunklem Grund.
        self._lbl_legend.setStyleSheet("color: #b0b6c0; font-size: 11px;")
        self._lbl_legend.setWordWrap(True)
        root.addWidget(self._lbl_legend)

        # Grid
        self._grid = DmxGrid()
        root.addWidget(self._grid, 1)

        self._refresh_patched()

    def _refresh_patched(self):
        univ = self._combo_univ.currentData() or 1
        addrs = set()
        info: dict[int, tuple[str, str, str]] = {}
        # Lazy-Import (analog Simple Desk), damit Tests get_channels_for_patched mocken können.
        from src.core.app_state import get_channels_for_patched
        try:
            for f in self._state.get_patched_fixtures():
                if f.universe != univ:
                    continue
                for off in range(getattr(f, "channel_count", 0) or 0):
                    a = f.address + off
                    if 1 <= a <= 512:
                        addrs.add(a)
                # U-4/SD-03: pro Kanal Kürzel + Attribut + voller Name (Tooltip).
                label = (getattr(f, "label", "") or "").strip() or f"Fixture {getattr(f, 'fid', '?')}"
                short = label[:6]
                try:
                    for cobj in get_channels_for_patched(f):
                        a = f.address + cobj.channel_number - 1
                        if not (1 <= a <= 512):
                            continue
                        attr = (getattr(cobj, "attribute", "") or "")
                        cname = cobj.name if (getattr(cobj, "name", None) and cobj.name.strip()) else attr
                        info[a] = (short, attr, f"{label} — {cname}")
                except Exception:
                    pass
        except Exception:
            pass
        self._grid.set_patched_addrs(addrs)
        self._grid.set_cell_info(info)

    def _on_filter_changed(self, txt: str):
        addrs = set()
        for part in txt.split(','):
            part = part.strip()
            if not part:
                continue
            try:
                if '-' in part:
                    a, b = part.split('-', 1)
                    a = int(a.strip())
                    b = int(b.strip())
                    if a > b: a, b = b, a
                    for v in range(a, b + 1):
                        if 1 <= v <= 512:
                            addrs.add(v)
                else:
                    v = int(part)
                    if 1 <= v <= 512:
                        addrs.add(v)
            except ValueError:
                continue
        self._grid.set_highlighted(addrs)

    def _refresh(self):
        # VIZ-70: unsichtbar (anderer Reiter, Fenster minimiert) nichts tun —
        # der Dauer-Takt lief sonst im UI-Thread weiter; der naechste Takt nach
        # dem Einblenden holt den Stand nach.
        if not self.isVisible() or self.window().isMinimized():
            return
        self._zeige_stand()

    def _zeige_stand(self):
        """Raster und Ausgangs-Zeile fuer das gewaehlte Universum fuellen."""
        univ = self._combo_univ.currentData() or 1
        om = getattr(self._state, "output_manager", None)
        if univ not in self._state.universes:
            # ★ OUT-75 (b): hier stand ein nacktes ``return`` — das Raster
            # zeigte dann die Werte des VORHER gewaehlten Universums weiter,
            # unter der Ueberschrift des neuen. Leeren und sagen, warum.
            self._grid.set_values([0] * 512)
            self._grid.set_leer(f"Universum {univ} ist nicht angelegt")
            self._wege_zeigen([])
            self._update_ausgang_label(om, univ, False, angelegt=False)
            return
        self._grid.set_leer("")
        try:
            # WYSIWYG: den GESENDETEN Output zeigen (POST Grand-Master/Blackout).
            # Fallback auf den Rohpuffer, solange noch kein Frame gesendet wurde.
            data = None
            if om is not None:
                data = om.get_display_frame(univ)
            gesendet = data is not None
            if data is None:
                data = self._state.universes[univ].get_all()
            # OUT-75 (c): was an den gewaehlten Ausgabeweg WIRKLICH ging. Das
            # Bild des Universums stimmt damit ueberein, solange keine
            # NOT-AUS-Sperre des Wegs greift.
            gesperrt = 0
            wege = []
            holen = getattr(om, "gesendete_wege", None)
            if gesendet and callable(holen):
                wege = list(holen(univ) or [])
            weg = self._wege_zeigen(wege)
            if weg is not None:
                bild = weg.get("daten")
                if bild is not None and bild != data:
                    gesperrt = sum(1 for a, b in zip(bild, data) if a != b)
                    data = bild
            self._grid.set_values(data)
            self._update_ausgang_label(om, univ, gesendet, gesperrt=gesperrt)
        except Exception:
            pass

    def _wege_zeigen(self, wege: list) -> dict | None:
        """Die Auswahl „Ausgang“ nachfuehren; liefert den gewaehlten Weg.

        Die Liste wird nur neu aufgebaut, wenn sich die Wege geaendert haben —
        sie laeuft im 30-Hz-Takt, und ein Neuaufbau klappte eine offene
        Auswahl sonst jedes Mal zu.
        """
        combo = getattr(self, "_combo_weg", None)
        if combo is None:
            return wege[0] if wege else None
        texte = [monitor_ausgang.weg_text(w) for w in wege]
        if texte != [combo.itemText(i) for i in range(combo.count())]:
            vorher = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(texte)
            if vorher in texte:
                combo.setCurrentIndex(texte.index(vorher))
            combo.blockSignals(False)
        mehrere = len(wege) > 1
        combo.setVisible(mehrere)
        self._lbl_weg.setVisible(mehrere)
        if not wege:
            return None
        i = combo.currentIndex()
        return wege[i] if 0 <= i < len(wege) else wege[0]

    @staticmethod
    def _wege_status(om, univ: int) -> list:
        """Zustand der Ausgabewege dieses Universums — ``ausgabe_status()``,
        dieselbe Quelle wie Statusleiste und Banner.

        Kennt der Manager sie nicht (aeltere Attrappe mit nur der
        OUT-52-Auskunft), bleibt die Fehlerserie des Sendens: eine laufende
        Serie heisst „sendet nicht“, sonst ist es ungewiss.
        """
        status = getattr(om, "ausgabe_status", None)
        if callable(status):
            return list(status() or [])
        wege = [{"universum": univ, "weg": p.get("weg", ""), "ziel": "",
                 "verbunden": False, "problem": p.get("text", "")}
                for p in (om.sende_probleme() or [])
                if p.get("universum") == univ]
        return wege or [{"universum": univ, "weg": "", "ziel": "",
                         "verbunden": None, "problem": ""}]

    def _update_ausgang_label(self, om, univ: int, gesendet: bool,
                              angelegt: bool = True, gesperrt: int = 0):
        """OUT-52/OUT-75: kennzeichnet, ob das gezeigte Bild wirklich rausgeht.

        Die Regel steht in ``monitor_ausgang.aussage`` und liest dieselbe
        Quelle wie Statusleiste und Banner (``ausgabe_status``). Bis OUT-75
        fragte diese Methode nur „ist ein Adapter registriert?“ und die
        Fehlerserie des Sendens — ein Enttec auf einem toten Anschluss stand
        hier gruen als „geht raus“, waehrend das Banner „sendet NICHT“ zeigte.
        """
        lbl = getattr(self, "_lbl_ausgang", None)
        if lbl is None:
            return
        if not angelegt:
            a = monitor_ausgang.aussage(univ, [], gesendet, angelegt=False)
        elif om is None or not getattr(om, "sendet_wirklich", None):
            a = monitor_ausgang.KEINE
        elif (callable(getattr(om, "ist_bildschirm_universum", None))
              and om.ist_bildschirm_universum(univ)):
            a = monitor_ausgang.bildschirm_aussage(univ)      # VJ-1
        elif not om.sendet_wirklich(univ):
            # ★ OUT-56: „hat dieses Universum einen Ausgang?“ beantwortet
            # weiter genau EINE Funktion — dieselbe wie in der Statusleiste.
            a = monitor_ausgang.aussage(univ, [], gesendet)
        else:
            a = monitor_ausgang.aussage(univ, DmxMonitorView._wege_status(om, univ), gesendet)
        text = a.text
        if a.art == monitor_ausgang.ART_GEHT_RAUS or (
                a.art == monitor_ausgang.ART_SENDET_NICHT and gesperrt):
            text += monitor_ausgang.sperre_text(gesperrt)
        lbl.setText(text)
        lbl.setStyleSheet(a.stil)
        lbl.setToolTip(a.tooltip)
