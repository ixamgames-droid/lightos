"""VJ-1e: Ausgabefenster je Bildschirm-Fixture und ihre Steuerung.

:class:`BildschirmFenster` zeigt das Bild EINES Bildschirms
(``VjAusgabe.anzeige_bild``) randlos — im Vollbild auf dem gewaehlten Monitor
oder, im Probelauf, als kleines Fenster. Es rendert keine Pixel selbst: es
holt nur das neueste Bild aus dem Ein-Platz-Puffer und skaliert es per
QPainter auf die Fenstergroesse.

**Schwarz ohne Umweg ueber den Renderer** (Bauplan „Render-Weg“): das
``paintEvent`` fragt ``VjAusgabe.ist_schwarz`` (BLACKOUT direkt ueber
``_blackout_wirksam``, Schwarz-Flag je Bildschirm/global) bei JEDEM Zeichnen
selbst ab — ein bunter Puffer kommt bei BLACKOUT nie auf den Schirm, auch
wenn der Renderer haengt. Die Blackout-Meldung des OutputManagers kommt aus
beliebigen Threads und wird per Signal mit ``QueuedConnection`` in den
GUI-Thread geholt; beim Schliessen meldet sich das Fenster ab.

**STAB-39:** ins Vollbild nur mit ``paths.vollbild_ausgabe_erlaubt()``
(echte App oder ``LIGHTOS_ECHTE_AUSGABE=1``, nie unter pytest). Sonst ein
640x360-Fenster mit Probelauf-Titelzusatz. Unter pytest zeigt sich kein
Fenster, solange der Test es nicht ausdruecklich erlaubt
(``LIGHTOS_TEST_FENSTER_ZEIGEN=1``).

:class:`BildschirmSteuerung` haelt je Bildschirm-Fixture hoechstens ein
Fenster (einzeln an/aus, mehrere gleichzeitig), startet Renderer und
:class:`~src.ui.vj.text_maske.MaskenVersorger` mit dem ersten offenen Fenster
und haelt sie mit dem letzten wieder an. ``screenRemoved`` versteckt die
Fenster dieses Monitors (nie auf den Bedienschirm springen),
``screenAdded`` mit gleichem Namen zeigt sie wieder. Der Primaerschirm ist
nie Ziel (``bildschirm_wahl``).

**VJ-12:** Steht beim Bildschirm „eigener Prozess“
(``BildschirmAngaben.eigener_prozess``), oeffnet :meth:`einschalten` kein
Fenster in der App, sondern startet einen Ausgabeprozess
(``VjAusgabe.prozess_starten``); dessen Kind zeigt dasselbe
``BildschirmFenster`` mit derselben Monitor-Wahl. Scheitert der Start,
faellt die Steuerung auf das Fenster in der App zurueck (Thread-Weg) und
meldet das (:attr:`BildschirmSteuerung.meldung`). Ein Zeitgeber prueft
jede Sekunde „Ausgabeprozess antwortet“ und meldet Aenderungen.

Abbau-Reihenfolge beim Beenden (``MainWindow.closeEvent``):
:meth:`BildschirmSteuerung.schliessen` (Fenster zu, Versorger aus) ->
``AppState.vj_beenden`` (Renderer stoppen/join, Abo ab) ->
``OutputManager.stop``.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QObject, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtWidgets import QWidget

from src.ui.abbau import abbau_still
from src.ui.vj import bildschirm_wahl as wahl

#: Groesse des Probelauf-Fensters (Bauplan: 640x360 auf dem Bedienschirm).
PROBELAUF_GROESSE = (640, 360)
#: Abfrage des Ein-Platz-Puffers (ms). Das Fenster zeichnet nur bei neuer
#: Bildnummer oder geaendertem Schwarz neu.
ABFRAGE_MS = 15
#: Test-Schalter: unter pytest darf ein Fenster nur damit sichtbar werden.
TEST_ZEIGEN_VAR = "LIGHTOS_TEST_FENSTER_ZEIGEN"


def zeigen_erlaubt() -> bool:
    """Darf ein Ausgabefenster ``show()`` rufen? Unter pytest nur mit
    ausdruecklicher Erlaubnis des Tests (Fixture)."""
    from src.core.paths import unter_pytest
    return not unter_pytest() or os.environ.get(TEST_ZEIGEN_VAR) == "1"


def vollbild_erlaubt() -> bool:
    from src.core.paths import vollbild_ausgabe_erlaubt
    return vollbild_ausgabe_erlaubt()


def titel_zusatz() -> str:
    """Probelauf-Zusatz fuer den Fenstertitel. Auch im Sandkasten (wo
    ``probelauf_titelzusatz`` leer ist) steht ein Hinweis, dass hier kein
    Vollbild laeuft."""
    from src.core.paths import probelauf_titelzusatz
    return probelauf_titelzusatz() or " — PROBELAUF (kein Vollbild)"


class BildschirmFenster(QWidget):
    """Randloses Ausgabefenster eines Bildschirm-Fixtures."""

    #: Blackout-Meldung aus beliebigem Thread -> GUI-Thread (queued).
    _blackout_gemeldet = Signal(bool)
    #: Das Fenster wurde geschlossen (fid).
    geschlossen = Signal(int)

    def __init__(self, ausgabe, fid: int, label: str = "", om=None, parent=None):
        super().__init__(parent, Qt.WindowType.Window
                         | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._ausgabe = ausgabe
        self.fid = int(fid)
        self.label = str(label or f"Bildschirm {fid}")
        self._om = om
        #: "aus" | "vollbild" | "probelauf" | "wartet" (Monitor fehlt)
        self.modus = "aus"
        #: Anschlussname des Zielmonitors (leer = keiner gewaehlt).
        self.ziel_name = ""
        #: Kennung des tatsaechlich getroffenen Monitors (VJ-16) — Alt-Angabe
        #: „HDMI-1“ und neue „HDMI-1@1920,0“ zaehlen so als derselbe.
        self.ziel_kennung = ""
        #: fid des Bildschirms, der denselben Monitor schon belegt (dann
        #: wartet dieses Fenster), sonst None.
        self.belegt_von: int | None = None
        self._letzte_nummer = -1
        self._letzt_schwarz: bool | None = None
        self._abo = None
        self._zu = False
        self.setWindowTitle(self.label)
        self._blackout_gemeldet.connect(
            self._auf_blackout, Qt.ConnectionType.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setInterval(ABFRAGE_MS)
        self._timer.timeout.connect(self._pruefen)
        self._abonnieren()

    # ── Blackout-Abo ─────────────────────────────────────────────────────────
    def _abonnieren(self) -> None:
        om = self._om
        if om is None or not hasattr(om, "subscribe_blackout"):
            return
        self._abo = self._blackout_rueckruf
        om.subscribe_blackout(self._abo)

    def _abmelden(self) -> None:
        om, abo = self._om, self._abo
        self._abo = None
        if om is not None and abo is not None:
            try:
                om.unsubscribe_blackout(abo)
            except Exception:
                pass

    def abo_aktiv(self) -> bool:
        om = self._om
        cbs = getattr(om, "_blackout_callbacks", None) if om is not None else None
        return self._abo is not None and cbs is not None and self._abo in cbs

    def _blackout_rueckruf(self, dunkel) -> None:
        """Aus dem Thread, der den Blackout setzt (Web, OSC, MIDI, GUI)."""
        try:
            self._blackout_gemeldet.emit(bool(dunkel))
        except RuntimeError:            # C++-Objekt schon weg
            pass

    def _auf_blackout(self, _dunkel: bool) -> None:
        if not self._zu:
            self._letzt_schwarz = None
            self.update()

    # ── Anzeige ──────────────────────────────────────────────────────────────
    def ist_schwarz(self) -> bool:
        try:
            return bool(self._ausgabe.ist_schwarz(self.fid))
        except Exception:
            return True                   # im Zweifel dunkel

    def _pruefen(self) -> None:
        schwarz = self.ist_schwarz()
        bild = None if schwarz else self._ausgabe.anzeige_bild(self.fid)
        nummer = -1 if bild is None else int(bild.nummer)
        schwarz = schwarz or bild is None or bild.schwarz
        if schwarz != self._letzt_schwarz or (not schwarz and nummer != self._letzte_nummer):
            self._letzt_schwarz = schwarz
            self._letzte_nummer = nummer
            self.update()

    @abbau_still
    def paintEvent(self, _ev):
        p = QPainter(self)
        try:
            ziel = self.rect()
            if self.ist_schwarz():
                p.fillRect(ziel, QColor(0, 0, 0))
                return
            bild = self._ausgabe.anzeige_bild(self.fid)
            if bild is None or bild.schwarz:
                p.fillRect(ziel, QColor(0, 0, 0))
                return
            pix = bild.pixel
            h, w = int(pix.shape[0]), int(pix.shape[1])
            daten = pix.tobytes()          # Puffer ist nur lesbar
            img = QImage(daten, w, h, w * 3, QImage.Format.Format_RGB888)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawImage(QRect(ziel), img)
        finally:
            p.end()

    # ── Zeigen / Verstecken ──────────────────────────────────────────────────
    def zeigen_vollbild(self, screen) -> None:
        """Auf ``screen`` (QScreen) ins Vollbild — nur mit Freigabe."""
        if not vollbild_erlaubt():
            self.zeigen_probelauf()
            return
        self.modus = "vollbild"
        self.setWindowTitle(self.label)
        if not (self.windowFlags() & Qt.WindowType.FramelessWindowHint):
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setScreen(screen)             # VOR showFullScreen (Bauplan)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CursorShape.BlankCursor)
        self._timer.start()
        if zeigen_erlaubt():
            self.showFullScreen()

    def zeigen_probelauf(self) -> None:
        """Kleines Fenster (640x360) mit Probelauf-Titel, nie Vollbild."""
        self.modus = "probelauf"
        self.setWindowTitle(self.label + titel_zusatz())
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, False)
        if self.isFullScreen():
            self.showNormal()
        self.resize(*PROBELAUF_GROESSE)
        self.unsetCursor()
        self._timer.start()
        if zeigen_erlaubt():
            self.show()

    def warten(self) -> None:
        """Monitor fehlt: verstecken, NIE auf einen anderen Schirm."""
        self.modus = "wartet"
        self._timer.stop()
        self.hide()

    def schliessen(self) -> None:
        """Fenster zu, Abo ab, ``deleteLater``. Idempotent."""
        if self._zu:
            return
        self.close()
        self.deleteLater()

    @abbau_still
    def closeEvent(self, ev):
        if not self._zu:
            self._zu = True
            self._timer.stop()
            self._abmelden()
            self.modus = "aus"
            self.geschlossen.emit(self.fid)
            self.deleteLater()          # auch beim Schliessen ueber den Fenstermanager
        super().closeEvent(ev)


class BildschirmSteuerung(QObject):
    """Alle Ausgabefenster einer App: je Bildschirm-Fixture einzeln an/aus."""

    #: Ein Fenster ging auf/zu oder wechselte den Zustand.
    geaendert = Signal()
    #: VJ-12: Hinweis fuer die Statusleiste (Ausgabeprozess antwortet nicht,
    #: Rueckfall auf das Fenster in der App).
    meldung = Signal(str)
    #: VJ-12: Start eines Ausgabeprozesses endgueltig gescheitert (aus dem
    #: Waechter-Thread, queued in den GUI-Thread).
    _prozess_fehlgeschlagen = Signal(int)

    #: VJ-12: Abfrage „Ausgabeprozess antwortet“ (ms).
    PROZESS_PRUEF_MS = 1000

    def __init__(self, state, parent=None, *, schirme_quelle=None):
        super().__init__(parent)
        self._state = state
        self._fenster: dict[int, BildschirmFenster] = {}
        #: VJ-12: fid -> Monitorname der Bildschirme im eigenen Prozess.
        self._prozesse: dict[int, str] = {}
        self._prozess_stand: dict[int, str] = {}
        #: VJ-12: fids, deren Prozess endgueltig scheiterte (bis zum
        #: naechsten Ausschalten bleibt es beim Fenster in der App).
        self._rueckfall: set[int] = set()
        self._prozess_timer = QTimer(self)
        self._prozess_timer.setInterval(self.PROZESS_PRUEF_MS)
        self._prozess_timer.timeout.connect(self.prozesse_pruefen)
        self._prozess_fehlgeschlagen.connect(
            self._auf_prozess_fehlschlag, Qt.ConnectionType.QueuedConnection)
        #: VJ-17: Web-Bildschirme, die gerade senden (fid -> WebSender).
        self._web: dict = {}
        self._versorger = None
        self._versorger_masken = None
        #: () -> [(SchirmInfo, QScreen)] — Tests geben Attrappen-Namen vor.
        self._schirme_quelle = schirme_quelle
        app = QGuiApplication.instance()
        self._app = app
        if app is not None:
            app.screenRemoved.connect(self._schirm_weg)
            app.screenAdded.connect(self._schirm_da)
            # Wird der Ausgabe-Monitor zum Primaerschirm (Bedienschirm
            # abgezogen, Anzeige-Einstellungen geaendert), darf dort kein
            # Vollbild bleiben — es verdeckte BLACKOUT.
            app.primaryScreenChanged.connect(self._primaer_gewechselt)
        self._state_cb = self._auf_state
        try:
            state.subscribe(self._state_cb)
        except Exception:
            self._state_cb = None

    # ── Schirme ──────────────────────────────────────────────────────────────
    def schirme_qt(self) -> list[tuple]:
        if self._schirme_quelle is not None:
            return list(self._schirme_quelle())
        app = QGuiApplication.instance()
        if app is None:
            return []
        prim = QGuiApplication.primaryScreen()
        out = []
        for s in QGuiApplication.screens():
            g = s.geometry()
            try:
                modell = str(s.model() or "").strip()
            except Exception:
                modell = ""
            # VJ-16: Lage und Modell unterscheiden gleichnamige Monitore
            # (Modell nur zur Anzeige, nie gespeichert).
            out.append((wahl.SchirmInfo(s.name(), s is prim, g.width(), g.height(),
                                        g.x(), g.y(), modell[:40]), s))
        return out

    def schirme(self) -> list[wahl.SchirmInfo]:
        return [info for info, _s in self.schirme_qt()]

    def _qscreen(self, info):
        for i, s in self.schirme_qt():
            if i == info:
                return s
        return None

    # ── Daten ────────────────────────────────────────────────────────────────
    def _ausgabe(self):
        return getattr(self._state, "vj_ausgabe", None)

    def _om(self):
        return getattr(self._state, "output_manager", None)

    def _fixture(self, fid: int):
        for f in self._state.get_patched_fixtures():
            if int(f.fid) == int(fid):
                return f
        return None

    def bildschirme(self) -> list:
        from src.core.vj.bildschirm_profil import ist_bildschirm
        return [f for f in self._state.get_patched_fixtures() if ist_bildschirm(f)]

    def monitor_von(self, fid: int) -> str:
        from src.core.vj.bildschirm_profil import angaben_aus_json
        f = self._fixture(fid)
        if f is None:
            return ""
        return angaben_aus_json(getattr(f, "bildschirm_angaben", "") or "").monitor

    # ── Fenster ──────────────────────────────────────────────────────────────
    def fenster(self, fid: int) -> BildschirmFenster | None:
        return self._fenster.get(int(fid))

    def fenster_liste(self) -> list[BildschirmFenster]:
        return list(self._fenster.values())

    def ist_an(self, fid: int) -> bool:
        return int(fid) in self._fenster or int(fid) in self._prozesse \
            or int(fid) in self._web

    # ── VJ-17: Web-Bildschirm ────────────────────────────────────────────────
    def angaben_von(self, fid: int):
        from src.core.vj.bildschirm_profil import angaben_aus_json
        f = self._fixture(fid)
        if f is None:
            return None
        return angaben_aus_json(getattr(f, "bildschirm_angaben", "") or "")

    def ist_web(self, fid: int) -> bool:
        a = self.angaben_von(fid)
        return a is not None and a.ist_web

    def web_sender(self, fid: int):
        return self._web.get(int(fid))

    def web_clients(self, fid: int) -> int:
        s = self._web.get(int(fid))
        return s.clients() if s is not None else 0

    def _web_ein(self, fid: int):
        """Web-Ausgabe starten: kein Fenster, ein Sender, der das Bild des
        vorhandenen Renderers als JPEG an die Browser gibt."""
        s = self._web.get(fid)
        a = self.angaben_von(fid)
        if s is not None:
            if a is not None:
                s.einstellen(a.web_fps, a.web_qualitaet)
            return s
        ausgabe = self._ausgabe()
        if a is None or ausgabe is None or ausgabe.renderer(fid) is None:
            return None
        from src.web import bildschirm as web_bs
        s = web_bs.WebSender(fid, lambda f=fid, aus=ausgabe: aus.anzeige_bild(f),
                             fps=a.web_fps, qualitaet=a.web_qualitaet)
        s.vj_ausgabe = ausgabe
        web_bs.anmelden(s)
        s.starten()
        self._web[fid] = s
        self._laufen_lassen(True)
        self.geaendert.emit()
        return s

    def _web_aus(self, fid: int) -> None:
        s = self._web.pop(int(fid), None)
        if s is None:
            return
        from src.web import bildschirm as web_bs
        web_bs.abmelden(int(fid), s)
        s.stoppen()
        if not self._fenster and not self._web:
            self._laufen_lassen(False)
        self.geaendert.emit()

    def prozess_gewuenscht(self, fid: int) -> bool:
        """VJ-12: soll ``fid`` im eigenen Ausgabeprozess laufen?"""
        from src.core.vj.bildschirm_profil import angaben_aus_json
        f = self._fixture(fid)
        if f is None:
            return False
        return angaben_aus_json(getattr(f, "bildschirm_angaben", "") or "").eigener_prozess()

    def ist_prozess(self, fid: int) -> bool:
        return int(fid) in self._prozesse

    def einschalten(self, fid: int, *, nur_fenster: bool = False):
        """Ausgabe fuer ``fid`` einschalten (falls noch nicht an): Fenster in
        der App, (VJ-12) eigener Ausgabeprozess oder (VJ-17) bei einem
        Web-Bildschirm der Sender. ``nur_fenster`` bzw. ein frueherer
        Rueckfall erzwingt das Fenster in der App (nie fuer Web)."""
        fid = int(fid)
        if self.ist_web(fid):
            return self._web_ein(fid)
        if fid in self._prozesse:
            ausgabe = self._ausgabe()
            return ausgabe.prozess(fid) if ausgabe is not None else None
        if (not nur_fenster and fid not in self._fenster and fid not in self._rueckfall
                and self.prozess_gewuenscht(fid)):
            p = self._prozess_einschalten(fid)
            if p is not None:
                return p
        if fid in self._fenster:
            self._platzieren(self._fenster[fid])
            return self._fenster[fid]
        fx = self._fixture(fid)
        ausgabe = self._ausgabe()
        if fx is None or ausgabe is None or ausgabe.renderer(fid) is None:
            return None
        f = BildschirmFenster(ausgabe, fid, label=getattr(fx, "label", ""),
                              om=self._om())
        f.geschlossen.connect(self._fenster_zu)
        self._fenster[fid] = f
        self._laufen_lassen(True)
        self._platzieren(f)
        self.geaendert.emit()
        return f

    def _prozess_einschalten(self, fid: int):
        fx = self._fixture(fid)
        ausgabe = self._ausgabe()
        if fx is None or ausgabe is None or ausgabe.renderer(fid) is None:
            return None
        name = self.monitor_von(fid)
        # Zwei Bildschirme auf demselben Monitor: der zweite nimmt den Weg
        # ueber das App-Fenster, das dann wartet (nie uebereinander).
        if name and vollbild_erlaubt() and any(
                m == name for f2, m in self._prozesse.items() if f2 != fid):
            return None
        try:
            p = ausgabe.prozess_starten(
                fid, monitor=name, label=getattr(fx, "label", ""),
                bei_fehlschlag=lambda _p, f=fid: self._fehlschlag_melden(f))
        except Exception as e:                     # noqa: BLE001
            self.meldung.emit(f"Ausgabeprozess für {getattr(fx, 'label', fid)} "
                              f"startet nicht ({e}) — Fenster in der App.")
            return None
        if p is None:
            self.meldung.emit(f"Ausgabeprozess für {getattr(fx, 'label', fid)} "
                              "startet nicht — Fenster in der App.")
            return None
        self._prozesse[fid] = name
        self._prozess_timer.start()
        self.geaendert.emit()
        return p

    def _fehlschlag_melden(self, fid: int) -> None:
        """Aus dem Waechter-Thread."""
        try:
            self._prozess_fehlgeschlagen.emit(int(fid))
        except RuntimeError:
            pass

    def _auf_prozess_fehlschlag(self, fid: int) -> None:
        """Rueckfall: Prozess weg, Fenster in der App (Thread-Weg)."""
        if fid not in self._prozesse:
            return
        self._prozess_aus(fid)
        fx = self._fixture(fid)
        self.meldung.emit(f"Ausgabeprozess für {getattr(fx, 'label', fid)} "
                          "fällt aus — Ausgabe läuft im Fenster der App weiter.")
        self._rueckfall.add(int(fid))
        self.einschalten(fid, nur_fenster=True)

    def _prozess_aus(self, fid: int) -> None:
        self._prozesse.pop(int(fid), None)
        self._prozess_stand.pop(int(fid), None)
        ausgabe = self._ausgabe()
        if ausgabe is not None:
            ausgabe.prozess_stoppen(int(fid))
        if not self._prozesse:
            self._prozess_timer.stop()

    def prozess_status(self, fid: int) -> str:
        ausgabe = self._ausgabe()
        if ausgabe is None or int(fid) not in self._prozesse:
            return ""
        return ausgabe.prozess_status(int(fid))

    def prozesse_pruefen(self) -> dict[int, str]:
        """„Ausgabeprozess antwortet“ je Bildschirm; Aenderungen melden."""
        neu = {fid: self.prozess_status(fid) for fid in list(self._prozesse)}
        if neu != self._prozess_stand:
            for fid, z in neu.items():
                if z == "antwortet nicht" and self._prozess_stand.get(fid) != z:
                    fx = self._fixture(fid)
                    self.meldung.emit(
                        f"Ausgabeprozess {getattr(fx, 'label', fid)} antwortet "
                        "nicht — wird neu gestartet. Licht läuft weiter.")
            self._prozess_stand = neu
            self.geaendert.emit()
        return neu

    def ausschalten(self, fid: int) -> None:
        self._rueckfall.discard(int(fid))
        if int(fid) in self._prozesse:
            self._prozess_aus(int(fid))
            self.geaendert.emit()
            return
        if int(fid) in self._web:
            self._web_aus(int(fid))
            return
        f = self._fenster.get(int(fid))
        if f is not None:
            f.schliessen()               # -> _fenster_zu

    def umschalten(self, fid: int) -> bool:
        if self.ist_an(fid):
            self.ausschalten(fid)
            return False
        return self.einschalten(fid) is not None

    def alle_ein(self) -> int:
        return sum(1 for f in self.bildschirme() if self.einschalten(f.fid) is not None)

    def alle_aus(self) -> None:
        for fid in list(self._fenster) + list(self._prozesse) + list(self._web):
            self.ausschalten(fid)

    def _fenster_zu(self, fid: int) -> None:
        self._fenster.pop(int(fid), None)
        if not self._fenster and not self._web:
            self._laufen_lassen(False)
        self._belegte_nachruecken()
        self.geaendert.emit()

    def _belegte_nachruecken(self) -> None:
        """Fenster, die auf einen belegten Monitor warten, neu platzieren —
        ist der Monitor inzwischen frei, ruecken sie nach."""
        for g in self.fenster_liste():
            if g.modus == "wartet" and getattr(g, "belegt_von", None) is not None:
                g.modus = "aus"
                self._platzieren(g)

    def _platzieren(self, f: BildschirmFenster) -> None:
        name = self.monitor_von(f.fid)
        f.ziel_name = name
        f.belegt_von = None
        schirme = self.schirme()
        info = wahl.ziel(name, schirme)
        f.ziel_kennung = wahl.kennung_von(info, schirme) if info is not None else name
        if vollbild_erlaubt():
            if info is None:
                f.warten()               # fehlt/Bedienschirm: verstecken
                return
            # Zwei Bildschirme auf demselben Monitor: das zweite Fenster legt
            # sich nie ueber das erste, es wartet, bis der Monitor frei ist.
            andere = wahl.belegt_von(f.ziel_kennung, f.fid, [
                (g.fid, getattr(g, "ziel_kennung", "") or g.ziel_name)
                for g in self._fenster.values()
                if g is not f and g.modus == "vollbild"])
            if andere is not None:
                f.belegt_von = andere
                f.warten()
                return
            screen = self._qscreen(info)
            if screen is None:
                f.warten()
                return
            f.zeigen_vollbild(screen)
        else:
            # Probelauf: kleines Fenster auf dem Bedienschirm — auch ohne
            # zweiten Monitor zum Ansehen. Fehlt der gewaehlte Monitor nach
            # dem Abziehen, bleibt es trotzdem versteckt (wie echt).
            if f.modus == "wartet" and name and info is None:
                return
            f.zeigen_probelauf()

    def status(self, fid: int) -> str:
        if int(fid) in self._prozesse:
            z = self.prozess_status(fid)
            return {"antwortet": "Eigener Prozess — antwortet",
                    "startet": "Eigener Prozess — startet",
                    "fehlgeschlagen": "Eigener Prozess — fehlgeschlagen",
                    }.get(z, "Eigener Prozess — antwortet NICHT (Neustart)")
        s = self._web.get(int(fid))
        if s is not None:
            n = s.clients()
            try:
                from src.web import app as web_app
                server = web_app.is_running()
            except Exception:
                server = False
            if not server:
                return "Web: Web-Interface aus"
            if n == 0:
                return "Web: wartet auf Browser"
            return f"Web: {n} Browser verbunden"
        f = self._fenster.get(int(fid))
        if f is None:
            return "aus"
        andere = getattr(f, "belegt_von", None)
        if f.modus == "wartet" and andere is not None:
            fx = self._fixture(andere)
            wer = getattr(fx, "label", "") or f"Gerät {andere}"
            return f"Monitor belegt von {wer} — wartet"
        return {"vollbild": "Vollbild", "probelauf": "Probelauf-Fenster",
                "wartet": "wartet auf Monitor"}.get(f.modus, f.modus)

    # ── Renderer und Textmasken ──────────────────────────────────────────────
    def _laufen_lassen(self, an: bool) -> None:
        ausgabe = self._ausgabe()
        if an:
            if ausgabe is None:
                return
            if self._versorger is None or self._versorger_masken is not ausgabe.text_masken:
                self._versorger_aus()
                from src.ui.vj.text_maske import MaskenVersorger
                self._versorger = MaskenVersorger(ausgabe.text_masken, self)
                self._versorger_masken = ausgabe.text_masken
            self._versorger.starten()
            # VJ-1g: immer als Halter "fenster" anmelden — laeuft die Ausgabe
            # schon fuer die 3D-Vorschau, gehoert sie danach beiden.
            ausgabe.starten()
        else:
            self._versorger_aus()
            if ausgabe is not None:
                ausgabe.stoppen()

    def _versorger_aus(self) -> None:
        v = self._versorger
        self._versorger = None
        self._versorger_masken = None
        if v is not None:
            v.stoppen()
            v.deleteLater()

    # ── Monitore kommen und gehen ────────────────────────────────────────────
    def _schirm_weg(self, screen) -> None:
        try:
            name = screen.name()
        except Exception:
            name = ""
        self.schirm_weg(name, screen)

    def schirm_weg(self, name: str, screen=None) -> None:
        """Monitor ``name`` ist weg: seine Fenster verstecken (``hide``).

        VJ-16: gibt es mehrere Monitore dieses Namens, versteckt sich nur
        das Fenster, dessen Monitor nicht mehr gefunden wird."""
        rest = [i for i, s in self.schirme_qt() if screen is None or s is not screen]
        for f in self.fenster_liste():
            if f.ziel_name and wahl.zerlegen(f.ziel_name)[0] == name \
                    and wahl.ziel(f.ziel_name, rest) is None:
                f.warten()
        self.geaendert.emit()

    def _schirm_da(self, screen) -> None:
        try:
            name = screen.name()
        except Exception:
            name = ""
        self.schirm_da(name)

    def schirm_da(self, name: str) -> None:
        """Monitor ``name`` ist (wieder) da: wartende Fenster dorthin."""
        for f in self.fenster_liste():
            if f.ziel_name and wahl.zerlegen(f.ziel_name)[0] == name \
                    and f.modus == "wartet":
                f.modus = "aus"
                self._platzieren(f)
        self.geaendert.emit()

    def _primaer_gewechselt(self, *_a) -> None:
        self.primaer_gewechselt()

    def primaer_gewechselt(self) -> None:
        """Der Primaerschirm hat gewechselt: jedes Fenster neu platzieren —
        steht eins auf dem neuen Bedienschirm, versteckt es sich (``warten``);
        ein wartendes kommt zurueck, wenn sein Monitor wieder frei ist."""
        for f in self.fenster_liste():
            if f.modus == "wartet":
                f.modus = "aus"
            self._platzieren(f)
        self.geaendert.emit()

    # ── Patch / Show ─────────────────────────────────────────────────────────
    def _auf_state(self, event: str, _data=None) -> None:
        if event in ("patch_changed", "show_loaded"):
            self.patch_abgleichen()

    def patch_abgleichen(self) -> None:
        """Fenster entfernter Bildschirme schliessen, Monitorwechsel umsetzen."""
        ausgabe = self._ausgabe()
        for fid, name in list(self._prozesse.items()):
            if self._fixture(fid) is None or ausgabe is None or \
                    ausgabe.renderer(fid) is None:
                self._prozess_aus(fid)
            elif ausgabe.prozess(fid) is None:
                self._prozess_aus(fid)          # Show-Wechsel: neu starten
                self.einschalten(fid)
            elif self.monitor_von(fid) != name or not self.prozess_gewuenscht(fid):
                self._prozess_aus(fid)          # neu: anderer Monitor/Weg
                self.einschalten(fid)
        for fid, f in list(self._fenster.items()):
            if self._fixture(fid) is None or ausgabe is None or \
                    ausgabe.renderer(fid) is None or f._ausgabe is not ausgabe:
                f.schliessen()
            elif self.ist_web(fid):
                # VJ-17: Ausgabeart auf Web umgestellt: Fenster zu, Sender an.
                f.schliessen()
                self._web_ein(fid)
            elif (self.prozess_gewuenscht(fid) and fid not in self._rueckfall
                  and fid not in self._prozesse):
                f.schliessen()                  # VJ-12: Weg gewechselt
                self.einschalten(fid)
            elif self.monitor_von(fid) != f.ziel_name:
                self._platzieren(f)
        for fid in list(self._web):
            if self._fixture(fid) is None or ausgabe is None or \
                    ausgabe.renderer(fid) is None or \
                    getattr(self._web[fid], "vj_ausgabe", None) is not ausgabe:
                self._web_aus(fid)
            elif not self.ist_web(fid):
                self._web_aus(fid)
                self.einschalten(fid)
            else:
                self._web_ein(fid)          # Bildrate/Qualitaet nachziehen
        self._belegte_nachruecken()

    # ── Abbau ────────────────────────────────────────────────────────────────
    def schliessen(self) -> None:
        """Beim Beenden ZUERST: alle Fenster zu, Versorger aus, Abos ab.
        Danach ``AppState.vj_beenden`` und ``OutputManager.stop``."""
        for f in self.fenster_liste():
            f.schliessen()
        self._fenster.clear()
        for fid in list(self._prozesse):
            self._prozess_aus(fid)
        self._prozess_timer.stop()
        for fid in list(self._web):
            self._web_aus(fid)
        self._versorger_aus()
        cb, self._state_cb = self._state_cb, None
        if cb is not None:
            try:
                self._state.unsubscribe(cb)
            except Exception:
                pass
        app = self._app
        self._app = None
        if app is not None:
            for sig, slot in ((app.screenRemoved, self._schirm_weg),
                              (app.screenAdded, self._schirm_da),
                              (app.primaryScreenChanged, self._primaer_gewechselt)):
                try:
                    sig.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
