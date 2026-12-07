"""Output Manager — koordiniert alle DMX-Ausgabegeräte bei 44 Hz."""
from contextlib import contextmanager
import contextvars
import os
import threading
import time
from .universe import Universe
from .enttec_pro import EnttecPro, _port_key
from .artnet import ArtNetSender
from .sacn import SACNSender
from .ddp import DDPStrom, DDPTeil


def _gleicher_enttec_port(a, b) -> bool:
    """OUT-81: derselbe Anschluss — exakt gleich oder gleicher ``_port_key``
    (Symlink ``/dev/serial/by-id/…`` aufgeloest, Windows ``com3``/``COM3``)."""
    if not isinstance(a, str) or not isinstance(b, str) or not a or not b:
        return False
    if a == b:
        return True
    try:
        return _port_key(a) == _port_key(b)
    except Exception:
        return False


TARGET_HZ = 44
FRAME_INTERVAL = 1.0 / TARGET_HZ

# OUT-66 (Review 2): Seriennummern der ANDEREN Enttec-Ausgaben, die ein gerade
# entstehendes Enttec-Geraet schon beim Anlegen kennen muss — der Worker des
# Proxys oeffnet sonst evtl., bevor der Manager sie nachreichen kann.
# ``add_enttec`` setzt sie um den Aufruf von ``_make_enttec_device`` herum.
_ANLEGE_FREMDE: contextvars.ContextVar = contextvars.ContextVar(
    "lightos_enttec_fremde_seriennr", default=frozenset())
# OUT-80: die in ``universes.json`` gespeicherte Seriennummer des Dongles, den
# das gerade entstehende Enttec-Geraet suchen soll (``add_enttec`` setzt sie
# wie ``_ANLEGE_FREMDE`` um den Aufruf herum). Leer = keine bekannt.
_ANLEGE_SERIENNR: contextvars.ContextVar = contextvars.ContextVar(
    "lightos_enttec_eigene_seriennr", default=None)
# Wie oft der Ausgabe-Thread die fremden Seriennummern nachfuehrt (Sekunden):
# ein Worker lernt seine Nummer erst nach dem Oeffnen.
ENTTEC_FREMDE_NACHFUEHREN_S = 1.0


def _ausgabe_erlaubt(was: str) -> bool:
    """STAB-39: echte Ausgabe nur fuer die echte App (``src/core/paths.py``)."""
    from src.core.paths import echte_ausgabe_pruefen
    return echte_ausgabe_pruefen(was)


class GesperrteAusgabe:
    """STAB-39: Platzhalter fuer einen Hardware-Ausgang (Enttec/uDMX) in einem
    Prozess, der nicht die echte App ist. Oeffnet nichts, startet keinen
    Sendeprozess, verwirft jedes Bild und meldet sich als nicht verbunden —
    der Manager behandelt ihn wie einen abgezogenen Adapter."""

    gesperrt = True
    seriennr = None

    def __init__(self, port: str):
        self.port = port
        self.konfig_port = port

    def send_dmx(self, *_a, **_k) -> None:
        return None

    def is_connected(self) -> bool:
        return False

    def grund_kurz(self) -> str:
        return "Probelauf: echte Ausgabe gesperrt (STAB-39)"

    def close(self) -> None:
        return None


def _make_enttec_device(port: str):
    """Erzeugt das Enttec-Ausgabegeraet.

    STAB-08: Standardmaessig ein PROZESS-ISOLIERTER Proxy — eine native Access
    Violation im USB-/FTDI-Treiber (Kabel mitten im WriteFile abgezogen) killt dann
    nur den Worker-Prozess, nicht LightOS; der Parent respawnt ihn. Mit
    ``LIGHTOS_SERIAL_INPROC=1`` (Tests/Debug/Fallback) wird stattdessen der direkte
    In-Prozess-:class:`EnttecPro` benutzt. Schlaegt der Proxy-Start fehl, faellt es
    ebenfalls auf In-Prozess zurueck — die Isolation darf die Ausgabe nie ganz
    verhindern."""
    # OUT-54: fremde Halter des Ports melden, BEVOR wir selbst oeffnen. Nur
    # warnen, nicht blockieren — ein Ausgang, der sich wegen einer Vermutung
    # abschaltet, ist im Live-Betrieb schlimmer als einer, der sich die Leitung
    # teilt. Die Meldung nennt PID und Kommandozeile; genau die fehlten am
    # 26.08.2026, als fuenf Sender gleichzeitig auf /dev/ttyUSB0 schrieben.
    try:
        from .port_check import warne_wenn_belegt
        warne_wenn_belegt(port)
    except Exception:                                    # noqa: BLE001
        pass                                             # Diagnose darf nie stoeren
    # OUT-66 (Review 2): Seriennummern der anderen Enttec-Ausgaben schon beim
    # Anlegen; nur wenn es welche gibt (der Aufruf bleibt sonst wie vorher).
    fremde = _ANLEGE_FREMDE.get()
    kw = {"fremde": fremde} if fremde else {}
    # OUT-80: die gespeicherte Seriennummer — das erste Oeffnen sucht dann
    # SEINEN Dongle, auch wenn die Portnummern beim Booten vertauscht sind.
    seriennr = _ANLEGE_SERIENNR.get()
    if seriennr:
        kw["seriennr"] = seriennr
    if not _ausgabe_erlaubt("Enttec"):
        return GesperrteAusgabe(port)        # STAB-39: kein Prozess, kein Port
    if os.environ.get("LIGHTOS_SERIAL_INPROC"):
        return EnttecPro(port, **kw)
    try:
        from .serial_process import EnttecProcessProxy
        pkw = {"fremde_seriennr": fremde} if fremde else {}
        if seriennr:
            pkw["seriennr"] = seriennr
        return EnttecProcessProxy(port, **pkw)
    except Exception as e:
        import sys
        print(f"[OutputManager] Serial-Prozess-Isolation nicht verfuegbar ({e}) "
              f"-> In-Prozess-Fallback.", file=sys.stderr)
        return EnttecPro(port, **kw)


def _make_udmx_device(schluessel: str, streng: bool = False):
    """OUT-68: erzeugt das uDMX-Ausgabegeraet — nie eines, das den
    Ausgabe-Thread blockieren kann.

    Standard ist der PROZESS-Proxy (libusb ist nativer Code, Begruendung wie
    STAB-08). Mit ``LIGHTOS_SERIAL_INPROC=1`` oder wenn sich kein Prozess
    starten laesst, sendet ein eigener THREAD — auch dann legt ``send_dmx`` nur
    das neueste Bild ab. pyusb wird erst im Sender geladen; fehlt es, bleibt
    der Adapter „tot" mit erklaerendem Grund, die App laeuft weiter.

    ``streng``: es gibt schon einen anderen uDMX-Ausgang — der Sender nimmt
    dann von Anfang an nur genau seinen Adapter (``udmx.waehle``)."""
    if not _ausgabe_erlaubt("uDMX"):
        return GesperrteAusgabe(schluessel)  # STAB-39: kein Prozess, kein USB
    from .udmx_process import UdmxProcessProxy, UdmxThreadProxy
    if os.environ.get("LIGHTOS_SERIAL_INPROC"):
        return UdmxThreadProxy(schluessel, streng=streng)
    try:
        return UdmxProcessProxy(schluessel, streng=streng)
    except Exception as e:
        import sys
        print(f"[OutputManager] uDMX-Prozess-Isolation nicht verfuegbar ({e}) "
              f"-> Sende-Thread.", file=sys.stderr)
        return UdmxThreadProxy(schluessel, streng=streng)


# ── OUT-51: Sendefehler zaehlen statt schlucken ──────────────────────────────
#
# Vorher lagen um jeden ``send_dmx()`` drei blanke ``except Exception: pass``.
# Ein Geraet konnte mitten in der Show ausfallen, ohne dass IRGENDWO etwas
# erschien — kein Zaehler, kein Log, kein Signal an die UI.
#
# ★ Warum nicht einfach loggen? Weil dieser Pfad 44 Mal pro Sekunde laeuft.
# Ein ``print`` je Fehlversuch waere bei abgezogenem Adapter eine Log-Flut, die
# genau das begraebt, was sie zeigen soll. Deshalb: zaehlen (billig, im
# Output-Thread), und die MELDUNG an eine Schwelle plus eine Drossel haengen.
# Was die UI zeigt, holt sie sich gelesen — der Output-Thread ruft nie in die UI.

# So viele Fehler IN FOLGE gelten als "anhaltender Ausfall" (bei 44 Hz gut eine
# halbe Sekunde). Bewusst derselbe Wert wie ``EnttecPro.FAIL_LIMIT``: ein
# einzelner Hickup — ein verpasstes UDP-Paket, ein Frame Timeout — ist kein
# Ausfall und darf nichts melden.
SENDE_FEHLER_SCHWELLE = 20
# Wiederholte Meldung desselben, weiter bestehenden Ausfalls (Sekunden).
SENDE_MELDE_INTERVALL_S = 30.0


class _Sendezaehler:
    """Fehlerzustand EINES Ausgabewegs (z. B. Enttec auf Universum 3).

    ``fehler`` zaehlt AUFEINANDERFOLGENDE Fehlversuche und wird bei jedem
    erfolgreichen Frame auf 0 gesetzt — nur ein anhaltender Abriss ueberschreitet
    damit die Schwelle. ``gesamt`` zaehlt weiter und bleibt stehen: daran ist
    hinterher zu sehen, dass es geruckelt hat, auch wenn gerade alles laeuft.
    """
    __slots__ = ("fehler", "gesamt", "text", "seit", "gemeldet_um")

    def __init__(self):
        self.fehler = 0            # Fehler in Folge (0 = laeuft)
        self.gesamt = 0            # alle Fehler, seit der Manager laeuft
        self.text = ""             # letzte Fehlermeldung (fuer Tooltip/Log)
        self.seit = 0.0            # monotone Zeit des ersten Fehlers der Serie
        self.gemeldet_um = 0.0     # wann zuletzt gemeldet (Drossel)

    @property
    def anhaltend(self) -> bool:
        return self.fehler >= SENDE_FEHLER_SCHWELLE


# Zustaende eines Ausgabegeraets. VERBINDET und UNBEKANNT sind BEIDE "nicht
# gewiss", muessen aber getrennt bleiben: "verbindet gerade" ist ein bekannter
# Uebergang und darf gelb angezeigt werden, "keine Auskunft moeglich" ist gar
# kein Befund und darf deshalb WEDER Alarm ausloesen NOCH Erfolg behaupten.
ZUSTAND_SENDET = "sendet"
ZUSTAND_TOT = "tot"
ZUSTAND_VERBINDET = "verbindet"
ZUSTAND_UNBEKANNT = "unbekannt"
#: VJ-1: Bildschirm-Universum — eingetragen, aber nie gesendet (virtuell).
ZUSTAND_BILDSCHIRM = "virtuell (Bildschirm)"


def geraet_zustand(dev) -> str:
    """Was macht dieses Ausgabegeraet gerade? — einer der vier ``ZUSTAND_*``.

    ★ Der Unterschied, um den es in OUT-51 geht: *registriert* ist nicht
    *verbunden*. ``EnttecProcessProxy.is_open()`` meldet nur, dass der
    Worker-PROZESS lebt — bei totem COM-Port laeuft der munter weiter und
    versucht gedrosselt neu zu oeffnen. Nur ``is_connected()`` (SERIAL-01) sagt,
    ob Frames rausgehen; es stand bis hierhin dokumentiert im Code und hatte
    **keinen einzigen Konsumenten** in der UI.

    ``ZUSTAND_UNBEKANNT`` ist Absicht und kein Bequemlichkeitswert: ein
    Art-Net-Socket KANN nicht wissen, ob am anderen Ende jemand zuhoert (UDP).
    Daraus "tot" zu machen hiesse, eine funktionierende Ausgabe als kaputt zu
    melden — und daraus "sendet" zu machen waere genau die Luege, die dieses
    Item abstellt.

    ``ZUSTAND_VERBINDET`` haelt keinen Ausfall verborgen, sondern verzoegert das
    Urteil um die Anlaufzeit: bleibt der Port zu, setzt der Worker von selbst
    ``ST_DISABLED``. Ohne diesen Zustand faerbte die Statusleiste in den ersten
    Sekunden nach jedem „Verbinden" rot.
    """
    f = getattr(dev, "status", None)
    if callable(f):
        try:
            from .serial_process import ST_CONNECTING
            if f() == ST_CONNECTING:
                return ZUSTAND_VERBINDET
        except Exception:
            pass
    for name in ("is_connected", "is_disabled", "is_open"):
        f = getattr(dev, name, None)
        if not callable(f):
            continue
        try:
            wert = bool(f())
        except Exception:
            return ZUSTAND_UNBEKANNT
        if name == "is_disabled":
            # Ein als tot markierter Port ist sicher NICHT verbunden; ein nicht
            # markierter kann trotzdem geschlossen sein -> weiter zu is_open().
            if wert:
                return ZUSTAND_TOT
            continue
        return ZUSTAND_SENDET if wert else ZUSTAND_TOT
    return ZUSTAND_UNBEKANNT


def geraet_verbunden(dev) -> bool | None:
    """Sendet dieses Geraet WIRKLICH? ``None`` = nicht gewiss (s.
    :func:`geraet_zustand`, dessen zwei ungewisse Faelle hier zusammenfallen)."""
    z = geraet_zustand(dev)
    if z == ZUSTAND_SENDET:
        return True
    if z == ZUSTAND_TOT:
        return False
    return None


def _kopf_schluessel(h):
    """Kopf-Schluessel eines Submaster-Slots: ``int`` fuer Farbkoepfe,
    ``"wN"`` fuer Weiss-Segmente (FM-41); Unbrauchbares -> ``None``."""
    if isinstance(h, str) and h.startswith("w") and h[1:].isdigit():
        return h
    try:
        return int(h)
    except (TypeError, ValueError):
        return None


class OutputManager:
    #: LAS-24: unterhalb dieses Grand-Master-Werts gelten Laser ohne Dimmer als
    #: „aus“ (Betriebsart auf den Aus-Wert). Darueber sind sie unveraendert an —
    #: eine Betriebsart laesst sich nicht stufenlos skalieren.
    GM_LASER_AUS_SCHWELLE = 0.01
    #: OUT-71: so lange darf das Schlussbild beim Beenden brauchen (Senden und
    #: Ausschreiben ALLER Ausgaenge). Danach geht das Beenden ohne es weiter —
    #: ein abgezogener oder haengender Adapter haelt das Programm nicht fest.
    SCHLUSSBILD_FRIST_S = 1.0
    #: OUT-71: so lange wird je seriellem Ausgang gewartet, bis das Schlussbild
    #: wirklich auf der Leitung ist (518 Bytes bei 57600 Baud sind rund 90 ms).
    SCHLUSSBILD_AUSSCHREIBEN_S = 0.3

    def __init__(self):
        self.universes: dict[int, Universe] = {}
        self._enttec_outputs: dict[int, EnttecPro] = {}   # universe → device
        self._artnet_outputs: dict[int, ArtNetSender] = {}  # universe → sender
        # OUT-68: uDMX-Adapter (rohes USB). Eigene Tabelle neben Enttec, damit
        # bestehende Ausgaben und alle Stellen, die ``_enttec_outputs`` lesen,
        # unveraendert bleiben. universe → Proxy (udmx_process).
        self._udmx_outputs: dict = {}
        self._thread: threading.Thread | None = None
        self._running = False
        # Schuetzt den Zugriff auf die Ausgabe-Geraete (Enttec/ArtNet/sACN) gegen
        # gleichzeitiges Senden (Output-Thread) und Verbinden/Trennen (UI-Thread).
        # OHNE diesen Lock fuehrte close()/Reconnect aus dem UI-Thread, waehrend
        # der Output-Thread mitten im send_dmx() steckt, unter Windows (pyserial)
        # zum Deadlock und damit zum kompletten Einfrieren der App.
        self._io_lock = threading.RLock()
        # Wartezeit beim Stop auf das saubere Ende des Output-Threads, bevor Geraete
        # geschlossen werden (testbar ueberschreibbar).
        self._stop_join_s = 2.0
        self._blackout = False
        # VCB-43: Quellen, die den Blackout gerade HALTEN (gedrueckte VC-Taste,
        # auch per MIDI/Tastatur) — je Quelle ein Platz. Dunkel ist es, solange
        # der Schalter oben steht ODER irgendein Platz belegt ist; wer loslaesst,
        # nimmt nur seinen Platz weg. Immer als Ganzes ersetzt (frozenset), damit
        # der Sende-Thread nie eine halb geaenderte Menge sieht.
        self._blackout_halter: frozenset = frozenset()
        # Druecken/Loslassen kann aus mehreren Threads kommen (Oberflaeche,
        # MIDI, Fernbedienung): Lesen-Aendern-Schreiben der Menge unter Lock,
        # sonst ginge ein Loslassen verloren und es bliebe dunkel.
        self._blackout_halter_lock = threading.Lock()
        # BUG-FBW Slice 3: eingefrorene Frames (None = laeuft normal), s. set_freeze.
        self._freeze_frames: dict[int, bytes] | None = None
        # OUT-60 (+Folgen): Zustand der Lade-Sperre als EIN Tupel
        # ``(frames, (gm, keep, ziel, estop))`` oder None. Ein Tupel, damit der
        # Sende-Thread Frame und Masken atomar sieht — getrennte Attribute
        # konnten am Sperr-Ende auseinanderlaufen (Review A zu #927).
        self._lade: tuple | None = None
        self._lade_tiefe = 0
        # OUT-61b: Laser-Adressen unabhaengig vom Latch + ausdruecklicher Latch.
        self._laser_adressen: dict = {}
        self._laser_estop_aktiv = False
        # OUT-64: bei aktivem Latch die AUSGABEWEGE der gesperrten Universen
        # ({weg: {adresse: aus_wert}}); s. _estop_wege_nachfuehren. Der Wert ist
        # der bekannte Aus-Wert des Lasers (LAS-25), sonst 0.
        self._laser_estop_wege: dict[tuple, dict] = {}
        # OUT-65: bei aktivem Latch KLEBRIGE Laser-Aus-Werte je internem
        # Universum ({universum: {adresse: aus_wert}}) — wie die Adressen
        # (OUT-63): faellt ein Laser aus dem Patch, bleibt sein Aus-Wert stehen.
        self._laser_estop_aus: dict[int, dict] = {}
        # OUT-64 (Restluecke a): Wege eines Universums beim letzten
        # ``remove_output`` — ueberbrueckt das Fenster zwischen ``remove_output``
        # und dem folgenden ``add_*`` (apply_output_config, Dialog).
        self._entfernte_wege: dict[int, list] = {}
        # Eigene kleine Sperre fuer das Fortschreiben der Wege (NOT-AUS aus
        # MIDI/OSC/Web-Thread vs. Umrouten im UI-Thread) — bewusst NICHT
        # _io_lock: den haelt _send_all waehrend der seriellen Writes.
        # Reentrant: set_gm_laser_aus_mask merkt unter ihr und fuehrt nach.
        self._estop_wege_lock = threading.RLock()
        # slot → (level 0.0–1.0, target_fids | None). target_fids None = GLOBALER
        # Submaster (wirkt auf ALLE Fixtures, bisheriges Verhalten); ein
        # frozenset[int] beschraenkt den Submaster auf genau diese Fixture-fids
        # (zuweisbarer Submaster). Jeder VC-Submaster-Fader belegt einen eigenen
        # Slot (Widget-ID), damit sich mehrere Submaster nicht ueberschreiben.
        self._submasters: dict = {}
        self._sacn_outputs: dict[int, SACNSender] = {}  # universe → sender
        # OUT-82: DDP (z. B. WLED). universe → DDPTeil; Universen mit derselben
        # Ziel-IP teilen sich EINEN DDPStrom (ein Bild, ein Push).
        self._ddp_outputs: dict[int, DDPTeil] = {}
        # OUT-03: pro internem Universum eine optionale, explizit konfigurierte
        # EXTERNE Universe-Nummer fuer Art-Net/sACN. Fehlt ein Eintrag, gilt der
        # abwaertskompatible Default (Art-Net = num-1, sACN = num). {internal:int
        # -> external:int}
        self._out_universe: dict[int, int] = {}
        self._tick_callbacks: list = []   # callables(dt: float)
        self.grand_master: float = 1.0  # 0.0–1.0 — globale Helligkeit
        self._gm_callbacks: list = []   # callables(value: float)
        self._blackout_callbacks: list = []   # callables(enabled: bool), UI-58
        # Adressen je Universum, die der Grand-Master skalieren darf (Intensitaet/
        # Farbe — NICHT Pan/Tilt/Gobo). Wird vom AppState aus dem Patch gesetzt
        # (_rebuild_render_plan). Universen OHNE Eintrag (rein roh/ungepatcht)
        # fallen auf "alle Kanaele" zurueck, damit reine Roh-DMX-Setups weiter
        # global dimmen. {universe:int -> frozenset[addr 1..512]}
        self._gm_address_mask: dict[int, frozenset] = {}
        # LAS-24: DMX-Laser ohne Dimmer/Farbe erreicht die GM-Skalierung nicht.
        # {universe -> {addr: aus_wert}} — bei GM unter GM_LASER_AUS_SCHWELLE
        # wird jede Adresse auf ihren „aus“-Wert (Betriebsart „Laser off“)
        # gezogen. Vom AppState aus dem Patch gepflegt.
        self._gm_laser_aus_mask: dict[int, dict] = {}
        # OUT-72: Aus-Werte von Lasern, die NICHT MEHR gepatcht sind (entfernt,
        # umadressiert, andere Show). {universe -> {addr: aus_wert}} — steht
        # bei jedem Frame auf der Leitung, bis die Adresse wieder gepatcht ist
        # oder die Ausgabe endet. Vom AppState gepflegt (set_laser_aus_verwaist).
        self._laser_aus_verwaist: dict[int, dict] = {}
        # OUT-72: fuer das naechste remove_output(universe) angesagter
        # Nachfolger {universe -> (typ, ziel, externes Universum)}.
        self._nachfolger: dict[int, tuple] = {}
        # OUT-57: Adressen je Universum, die der BLACKOUT STEHEN LAESST (Erhalten-
        # Maske) — nur Pan/Tilt/Gobo/Prisma/Optik gepatchter Lampen mit echtem
        # Dimmer (s. AppState._build_blackout_keep_mask), damit Moving Heads beim
        # Blackout nicht in die Grundstellung fahren und beim Loesen zurueck. ALLES
        # andere geht auf 0 — auch ungepatchte Roh-Adressen im selben Universum
        # (Simple Desk, Kanal-Fader, Engine-Extra): eine Liste der Licht-Kanaele
        # waere nie vollstaendig. Universen OHNE Eintrag (ungepatcht/roh) nullt der
        # Blackout KOMPLETT. {universe:int -> frozenset[addr 1..512]}
        self._blackout_keep_mask: dict[int, frozenset] = {}
        # OUT-57: zaehlt jede echte Blackout-Aenderung hoch. Ein Skript merkt sich
        # den Stand nach seinem eigenen „blackout on" und nimmt den Blackout nur
        # zurueck, solange niemand sonst ihn seitdem angefasst hat.
        self._blackout_epoch = 0
        # VCB-11: GEZIELTE Blackouts (VC-Blackout-Taste mit Ziel). slot -> {universe:
        # frozenset[addr]} der Adressen, die DIESE Taste auf 0 zieht (Licht-Kanaele
        # ihrer Ziel-Geraete, s. AppState.set_target_blackout). Jede Taste belegt
        # einen eigenen Slot, damit sich mehrere Tasten sauber ueberlagern: das
        # Loesen der einen laesst die andere dunkel. ``_ziel_blackout_union`` ist
        # die Vereinigung aller Slots je Universum; sie wird bei jeder Aenderung
        # NEU gebunden (immutable), der Output-Thread liest sie ohne Sperre.
        self._ziel_blackouts: dict = {}
        self._ziel_blackout_union: dict[int, frozenset] = {}
        # A3D-01: Adressen je Universum, die bei aktivem Laser-NOT-AUS FINAL (nach
        # Channel-Modifier + Grand-Master + Blackout) hart auf 0 gezwungen werden.
        # Leeres Dict = kein NOT-AUS aktiv. Vom AppState gepflegt (set_laser_estop /
        # _rebuild_render_plan). Noetig, weil ein auf einer Laser-Adresse liegender
        # Channel-Modifier (INVERSE -> 255, Range-Lock -> range_min) das im Renderer
        # erzwungene Dunkel sonst nach dem Modifier-Pass wieder aufhebt.
        # {universe:int -> frozenset[addr 1..512]}
        self._laser_estop_mask: dict[int, frozenset] = {}
        # ANZEIGE-Snapshot (WYSIWYG): pro Universum die zuletzt GESENDETEN Bytes
        # NACH Grand-Master/Blackout/Channel-Modifier. Output-facing Anzeigen
        # (DMX-Monitor, Output-Monitor, 3D-Visualizer) lesen diesen Snapshot statt
        # des Roh-Universe-Puffers, damit sie den echten Output zeigen — bei
        # Blackout also alles 0, bei GM<100% skaliert. NUR-LESEN fuer die Anzeige:
        # wird NIE zurueck in den Puffer/Render geschrieben (keine Feedback-Schleife).
        # Zuweisung erfolgt GIL-atomar mit immutable ``bytes`` je Universum.
        # {universe:int -> bytes(512)}. Leer, solange noch kein Frame gesendet wurde
        # -> Konsumenten fallen dann sauber auf den Rohpuffer zurueck.
        self._display_frame: dict[int, bytes] = {}
        # OUT-75: was im letzten Frame an JEDEN Ausgabeweg ging —
        # {universe -> ((weg, ziel, bytes), ...)}. Unterscheidet sich vom
        # Anzeige-Snapshot nur, wenn die NOT-AUS-Sperre eines Ausgabewegs
        # (OUT-64) greift. Nur fuer die Anzeige, nie zurueckgeschrieben.
        self._weg_gesendet: dict[int, tuple] = {}
        # OUT-51: Fehlerregister je Ausgabeweg. Schluessel (weg, universum), z. B.
        # ("Enttec", 3); ("Tick", 0) und ("Modifier", u) fuer die beiden anderen
        # Stellen, an denen der Frame-Pfad bisher still schluckte. Geschrieben
        # NUR vom Output-Thread, gelesen von der UI: dict-Zuweisung und
        # int-Inkrement auf einem bestehenden Objekt sind unter dem GIL atomar,
        # ein Leser sieht also nie ein halbes Ergebnis. Kein Lock, weil dieser
        # Pfad 44 Mal pro Sekunde laeuft und ein Lock hier den Frame-Takt
        # belasten wuerde, ohne dass ein Leser mehr davon haette.
        self._sende_fehler: dict[tuple[str, int], _Sendezaehler] = {}
        # VJ-1: Bildschirm-Universen (ein ``screen`` ist darin gepatcht). Sie
        # gehen auf KEINEM Ausgabeweg hinaus — die Bildschirm-Steuerwerte
        # wuerden sonst als DMX/Art-Net-Broadcast ein echtes Rig treffen. Vom
        # AppState aus dem Patch gesetzt (_rebuild_render_plan); immer als
        # Ganzes ersetzt (frozenset), der Ausgabe-Thread liest ohne Sperre.
        self._bildschirm_universen: frozenset = frozenset()

    # ── Grand Master ─────────────────────────────────────────────────────────

    def set_grand_master(self, val: float):
        """Setzt Grand Master 0.0–1.0."""
        self.grand_master = max(0.0, min(1.0, float(val)))
        for cb in list(self._gm_callbacks):
            try:
                cb(self.grand_master)
            except Exception as e:
                from src.core.diagnose_log import melde_still   # STAB-31
                melde_still("dmx.gm_callback", e)

    def subscribe_grand_master(self, cb):
        if cb not in self._gm_callbacks:
            self._gm_callbacks.append(cb)

    def unsubscribe_grand_master(self, cb):
        """Callback wieder abmelden (z. B. wenn ein VC-Grandmaster-Fader geloescht
        wird) — sonst feuert set_grand_master() weiter auf ein totes Widget."""
        try:
            self._gm_callbacks.remove(cb)
        except ValueError:
            pass

    def set_gm_address_mask(self, mask: dict[int, frozenset]):
        """Setzt je Universum die Adressen, die der Grand-Master skalieren darf
        (Intensitaet/Farbe). Pan/Tilt/Gobo etc. bleiben unberuehrt. Vom AppState
        aus dem Patch gepflegt."""
        self._gm_address_mask = mask or {}

    def set_gm_laser_aus_mask(self, mask: dict[int, dict]):
        """LAS-24: je Universum ``{adresse: aus_wert}`` der Laser ohne Dimmer-/
        Farbkanal. Bei Grand Master < ``GM_LASER_AUS_SCHWELLE`` setzt der
        Sende-Pfad diese Adressen NACH Channel-Modifier und GM-Skalierung auf
        ihren Aus-Wert (ein INVERSE-Modifier kann den Laser so nicht wieder
        einschalten). Vom AppState aus dem Patch gepflegt.

        OUT-65: bei aktivem NOT-AUS-Latch bleiben die bisherigen Aus-Werte in
        ``_laser_estop_aus`` stehen (klebrig wie die Adressen, OUT-63)."""
        neu = {u: dict(m) for u, m in (mask or {}).items()}
        with self._wege_lock():
            if getattr(self, "_laser_estop_aktiv", False):
                self._aus_werte_merken(getattr(self, "_gm_laser_aus_mask", {}) or {})
                self._aus_werte_merken(neu)
            self._gm_laser_aus_mask = neu
            self._estop_wege_nachfuehren()

    def merke_laser_aus_werte(self, mask: dict[int, dict]):
        """OUT-65: Aus-Werte NUR fuer den NOT-AUS vormerken (bei aktivem Latch),
        ohne die GM-/Blackout-Maske anzufassen. Der Plan-Rebuild ruft das VOR
        dem Push der neuen Laser-Adressen — sonst stuende eine neu adressierte
        Laser-Adresse fuer ein paar Frames ohne Aus-Wert (= 0) in der Maske."""
        with self._wege_lock():
            if getattr(self, "_laser_estop_aktiv", False):
                self._aus_werte_merken(mask or {})
                self._estop_wege_nachfuehren()

    def set_laser_aus_verwaist(self, mask: dict[int, dict]):
        """OUT-72: je Universum ``{adresse: aus_wert}`` von Lasern, die aus dem
        Patch gefallen sind (entpatcht, umadressiert, Show gewechselt).

        Eine frei gewordene Adresse faellt sonst auf 0 — und 0 heisst bei
        vielen Lasern „Auto run“, also AN, waehrend niemand das Geraet mehr
        steuern kann. Der Sende-Pfad schreibt diese Werte deshalb bei JEDEM
        Frame (auch im Blackout und im Schlussbild) auf die Leitung, bis der
        AppState die Adresse wieder herausnimmt (neu gepatcht). Der NOT-AUS
        liegt weiter obenauf. Eine Zuweisung = atomar fuer den Ausgabe-Thread.
        """
        self._laser_aus_verwaist = {
            int(u): {int(a): int(w) for a, w in dict(m).items()}
            for u, m in (mask or {}).items() if m}

    def laser_aus_verwaist(self) -> dict[int, dict]:
        """Kopie der gehaltenen Aus-Werte (Anzeige, Tests)."""
        return {u: dict(m) for u, m in
                (getattr(self, "_laser_aus_verwaist", None) or {}).items()}

    def _aus_werte_merken(self, mask: dict):
        """Unter ``_wege_lock``: Aus-Werte in die klebrige Maske uebernehmen
        (neuer Wert gewinnt; nie entfernen). Eine Zuweisung = atomar."""
        if not mask:
            return
        aus = {u: dict(m) for u, m in (getattr(self, "_laser_estop_aus", {}) or {}).items()}
        for u, m in mask.items():
            if m:
                aus[u] = {**aus.get(u, {}), **m}
        self._laser_estop_aus = aus

    def set_blackout_keep_mask(self, mask: dict[int, frozenset]):
        """OUT-57: Setzt je Universum die Adressen, die der Blackout STEHEN LAESST
        (Position/Gobo/Prisma/Optik gepatchter Lampen mit echtem Dimmer); alle
        anderen Adressen zieht er auf 0. Universen ohne Eintrag nullt der Blackout
        komplett. Vom AppState aus dem Patch gepflegt."""
        self._blackout_keep_mask = mask or {}

    def set_laser_estop_mask(self, mask: dict[int, frozenset], aktiv: bool | None = None):
        """A3D-01: Setzt je Universum die Laser-Adressen, die bei aktivem NOT-AUS
        FINAL (nach Channel-Modifier/Grand-Master/Blackout) auf 0 gezwungen werden.
        Leeres Dict = keine Adressen. Vom AppState gepflegt (spiegelt
        ``_laser_estop_addrs`` solange ``laser_estop_active``).

        OUT-61b: ``aktiv`` = Zustand des NOT-AUS-Latches, AUSDRUECKLICH — eine
        leere Maske heisst nicht „aus“: im Lade-Fenster ist der Plan leer, die
        Maske also leer, obwohl der Latch gerade ausgeloest wurde. ``None`` =
        wie bisher aus der Maske ableiten."""
        with self._wege_lock():
            self._laser_estop_mask = mask or {}
            self._laser_estop_aktiv = bool(mask) if aktiv is None else bool(aktiv)
            self._estop_wege_nachfuehren()

    # ── OUT-64: NOT-AUS je Ausgabeweg ────────────────────────────────────────
    # Die NOT-AUS-Maske arbeitet in INTERNEN Universen. Der Laser haengt aber
    # physisch an einem AUSGABEWEG (Enttec-Port, Art-Net-/sACN-Universum). Wird
    # bei aktivem Latch umgeroutet — ein anderes internes Universum geht jetzt
    # auf diesen Weg —, sendete es ungesperrt an den Laser (ein Rig-Modifier
    # INVERSE macht aus 0 dann 255). Darum merkt sich der Manager zusaetzlich die
    # Wege der gesperrten Universen und nullt die Laser-Adressen in JEDEM Frame,
    # der ueber einen davon hinausgeht. Solange der Latch steht, wachsen die
    # Wege nur (wie die klebrige Maske, OUT-63); das Loesen leert sie.

    @staticmethod
    def _weg_enttec(dev):
        """OUT-66: Schluessel ist der KONFIGURIERTE Port (``konfig_port``),
        nicht der aktuelle. Der In-Proc-:class:`EnttecPro` folgt nach einem
        Replug seinem Dongle an eine neue Nummer (SERIAL-02) und aendert dabei
        ``port`` — mit ``port`` als Schluessel fiele die beim Latch gemerkte
        Sperre genau dann weg. Der Prozess-Proxy meldet als ``port`` immer den
        konfigurierten Port; dass dahinter derselbe Dongle steckt, sichert
        ``EnttecPro._reconnect_ziel``."""
        port = getattr(dev, "konfig_port", None)
        if not isinstance(port, str) or not port:
            port = getattr(dev, "port", None)
        return ("enttec", port)

    @staticmethod
    def _enttec_ports_jetzt(dev) -> list:
        """OUT-66: die Portnamen, an denen der Ausgang GERADE schreibt: ``port``
        (In-Proc-Enttec folgt dem Dongle) und ``port_aktuell`` (Prozess-Proxy:
        vom Worker zurueckgemeldet, waehrend ``port`` der konfigurierte bleibt)."""
        out = []
        # Review 2: ``port_zuletzt`` bleibt nach einem Ausfall stehen — fuer
        # die NOT-AUS-Sperre lieber eine Nummer zu viel als eine zu wenig.
        for name in ("port", "port_aktuell", "port_zuletzt"):
            try:
                p = getattr(dev, name, None)
            except Exception:
                p = None
            if isinstance(p, str) and p and p not in out:
                out.append(p)
        return out

    @classmethod
    def _enttec_belegt_port(cls, dev, port: str) -> bool:
        """OUT-66 (Review 2): Haengt dieser Ausgang GERADE an ``port``? Der
        konfigurierte Port immer; eine Nummer, an die er seinem Dongle gefolgt
        ist, nur solange er dort verbunden ist (``port_aktuell``). Ein toter
        Ausgang wird so nicht verdraengt, wenn ein anderes Universum auf die
        laengst wieder freie Nummer gelegt wird."""
        # OUT-81: by-id-Name und tty-Name desselben Anschlusses sind EIN Port.
        if _gleicher_enttec_port(cls._weg_enttec(dev)[1], port):
            return True
        try:
            akt = getattr(dev, "port_aktuell", None)
        except Exception:
            akt = None
        if not isinstance(akt, str) or not akt:
            akt = getattr(dev, "port", None)        # Attrappen ohne Rueckmeldung
        return _gleicher_enttec_port(akt, port)

    # ── OUT-80: Seriennummer dauerhaft in der Konfiguration ─────────────────

    def _enttec_sn_tabelle(self) -> dict:
        """OUT-80: Universum -> gespeicherte bzw. zuletzt gelernte Seriennummer
        (lazy: Bestandstests bauen den Manager teils ohne ``__init__``)."""
        t = getattr(self, "_enttec_sn_konfig", None)
        if t is None:
            t = self._enttec_sn_konfig = {}
        return t

    def enttec_seriennr_vormerken(self, zuordnung) -> None:
        """OUT-80: die in ``universes.json`` gespeicherten Seriennummern ALLER
        Enttec-Zeilen, bevor die Ausgaben (neu) angelegt werden
        (``AppState.apply_output_config``). Sie gelten fuer jede Ausgabe als
        fremd, die sie nicht selbst traegt — auch fuer eine, die VOR dem
        Universum angelegt wird, dem der Dongle gehoert. Sonst nahme beim Start
        das erste Universum den Dongle des zweiten als „Ersatz“."""
        t = self._enttec_sn_tabelle()
        t.clear()
        # Gegenpruefung: eine Nummer bei zwei Universen ist mehrdeutig —
        # keinem zuordnen (der Aufrufer meldet es), statt eines sich selbst
        # sperren zu lassen.
        from . import enttec_konfig
        doppelt = enttec_konfig.doppelte(zuordnung)
        if doppelt:
            print(f"[OutputManager] Enttec-Seriennummer mehrfach konfiguriert, "
                  f"nicht verwendet: {len(doppelt)} (OUT-80)")
        for u, sn in dict(zuordnung or {}).items():
            sn = str(sn or "").strip()
            if sn and sn not in doppelt:
                try:
                    t[int(u)] = sn
                except (TypeError, ValueError):
                    continue

    def enttec_seriennr(self, universe: int) -> str | None:
        """OUT-80: die Seriennummer des Dongles von ``universe`` — gelernt vom
        laufenden Geraet, sonst die gespeicherte (``None`` = keine bekannt)."""
        dev = dict(getattr(self, "_enttec_outputs", None) or {}).get(universe)
        sn = self._enttec_sn(dev) if dev is not None else None
        return sn or self._enttec_sn_tabelle().get(universe)

    def enttec_seriennr_gespeichert(self, universe: int, seriennr) -> None:
        """OUT-80 (Gegenpruefung 2): ``universes.json`` traegt fuer ``universe``
        jetzt ``seriennr`` (leer = keine). Die Tabelle zieht nach — weicht die
        Nummer des laufenden Geraets davon ab (z. B. gelernt, waehrend der
        Dialog seine Zeile mit ``""`` schrieb), meldet der naechste Abgleich
        sie erneut und sie wird nachgetragen, statt bis zum Neustart nur hier
        zu stehen."""
        sn = str(seriennr or "").strip()
        t = self._enttec_sn_tabelle()
        try:
            u = int(universe)
        except (TypeError, ValueError):
            return
        if sn:
            t[u] = sn
        else:
            t.pop(u, None)

    def _enttec_seriennr_abgleichen(self, geraete) -> None:
        """OUT-80: hat ein Geraet eine (andere) Seriennummer gelernt als die
        gespeicherte, die Tabelle nachziehen und ``bei_enttec_seriennr(u, sn)``
        rufen — der Aufrufer (``AppState``) schreibt sie in ``universes.json``.
        Nur bei Aenderung, also nicht je Frame; der Rueckruf darf nicht
        blockieren (er laeuft im Ausgabe-Thread)."""
        t = self._enttec_sn_tabelle()
        for u, dev in geraete:
            sn = self._enttec_sn(dev)
            if not sn or t.get(u) == sn:
                continue
            # Gegenpruefung: ein Dongle gehoert genau einem Universum.
            for anderes in [k for k, v in t.items() if v == sn and k != u]:
                t.pop(anderes, None)
            t[u] = sn
            cb = getattr(self, "bei_enttec_seriennr", None)
            if callable(cb):
                try:
                    cb(u, sn)
                except Exception as e:
                    print(f"[OutputManager] ERROR: Seriennummer U{u} nicht "
                          f"gespeichert: {e}")

    def _enttec_fremde_nachfuehren(self):
        """OUT-66 (Review 2): jeder Enttec-Ausgabe die Seriennummern der
        ANDEREN konfigurierten Enttec-Ausgaben mitgeben. Einen Dongle mit
        einer dieser Nummern nimmt sie nie; einen anderen Dongle am eigenen
        Port (Ersatzgeraet) darf sie uebernehmen. Meldet dabei neue Hinweise
        der Geraete (Uebernahme) einmal ins Log."""
        geraete = list(dict(getattr(self, "_enttec_outputs", None) or {}).items())
        self._enttec_seriennr_abgleichen(geraete)     # OUT-80
        self._enttec_frueher_merken()
        gemeldet = getattr(self, "_enttec_hinweise", None)
        if gemeldet is None:
            gemeldet = self._enttec_hinweise = {}
        for u, dev in geraete:
            f = getattr(dev, "setze_fremde_seriennr", None)
            if callable(f):
                try:
                    f(self._fremde_fuer(u, merken=False))
                except Exception:
                    pass
            text = self._enttec_hinweis(dev)
            if text and gemeldet.get(u) != text:
                gemeldet[u] = text
                import sys
                print(f"[OutputManager] Enttec Universum {u}: {text}",
                      file=sys.stderr)

    @staticmethod
    def _enttec_hinweis(dev) -> str:
        f = getattr(dev, "hinweis", None)
        if not callable(f):
            return ""
        try:
            return str(f() or "")
        except Exception:
            return ""

    @staticmethod
    def _enttec_sn(dev):
        try:
            sn = getattr(dev, "seriennr", None)
        except Exception:
            sn = None
        return sn if isinstance(sn, str) and sn else None

    def _enttec_frueher_merken(self):
        """OUT-66 (Runde 3): „frueher eigene“ Seriennummern je Universum
        sammeln — die das Geraet selbst nennt (``frueher_seriennr``) und jede,
        die der Manager das Geraet vorher melden sah. Sie bleiben fuer die
        ANDEREN Ausgaben fremd, bis die App neu startet oder das Universum neu
        zugewiesen wird (anderes Geraet-Objekt -> vergessen)."""
        frueher = getattr(self, "_enttec_frueher", None)
        if frueher is None:
            frueher = self._enttec_frueher = {}
        zuletzt = getattr(self, "_enttec_sn_zuletzt", None)
        if zuletzt is None:
            zuletzt = self._enttec_sn_zuletzt = {}
        geraete = dict(getattr(self, "_enttec_outputs", None) or {})
        for u in [u for u in list(zuletzt) if u not in geraete]:
            zuletzt.pop(u, None)
            frueher.pop(u, None)
        for u, dev in geraete.items():
            sn = self._enttec_sn(dev)
            vorher = zuletzt.get(u)
            if vorher is None or vorher[0] != id(dev):
                frueher.pop(u, None)              # neu zugewiesen
                vorher = None
            menge = frueher.setdefault(u, set())
            if vorher and vorher[1] and sn and vorher[1] != sn:
                menge.add(vorher[1])
            try:
                menge.update(str(x) for x in (getattr(dev, "frueher_seriennr", None)
                                              or ()) if x)
            except Exception:
                pass
            menge.discard(sn)
            zuletzt[u] = (id(dev), sn or (vorher[1] if vorher else None))

    def _enttec_nachweislich_eigen(self, dev) -> bool:
        """Runde 3: True, wenn der Ausgang GERADE an seinem konfigurierten Port
        mit einem Dongle verbunden ist — sein Dongle ist dann nachweislich
        dort (und nicht der Ersatz am Port eines anderen)."""
        if geraet_verbunden(dev) is not True:
            return False
        konfig = self._weg_enttec(dev)[1]
        try:
            akt = getattr(dev, "port_aktuell", None)
        except Exception:
            akt = None
        if not isinstance(akt, str) or not akt:
            akt = getattr(dev, "port", None)
        # OUT-81: konfiguriert als by-id-Name, zurueckgemeldet als ttyUSB…
        # (oder umgekehrt) ist derselbe Anschluss.
        return bool(konfig) and _gleicher_enttec_port(akt, konfig)

    def _fremde_fuer(self, universe: int, merken: bool = True) -> frozenset:
        """Seriennummern der Enttec-Ausgaben ausser ``universe`` — gelernte
        und (Runde 3) „frueher eigene“ — plus je eine Kennung
        ``?U<n> (<port>)`` fuer jede andere Ausgabe ohne gelernte Nummer, deren
        Dongle nicht nachweislich an ihrem eigenen Port steckt. Solange es so
        eine gibt, uebernimmt ``universe`` keinen Ersatz-Dongle."""
        from .enttec_pro import OHNE_NUMMER
        if merken:
            self._enttec_frueher_merken()
        frueher = dict(getattr(self, "_enttec_frueher", None) or {})
        raus = set()
        # OUT-80: gespeicherte Nummern der anderen Universen — auch solcher,
        # deren Ausgabe (noch) nicht angelegt ist (Start, „Übernehmen“).
        raus.update(sn for u, sn in self._enttec_sn_tabelle().items()
                    if u != universe and sn)
        for u, dev in dict(getattr(self, "_enttec_outputs", None) or {}).items():
            if u == universe:
                continue
            raus.update(frueher.get(u, ()))
            sn = self._enttec_sn(dev)
            if sn:
                raus.add(sn)
            elif not self._enttec_nachweislich_eigen(dev):
                raus.add(f"{OHNE_NUMMER}U{u} ({self._weg_enttec(dev)[1]})")
        return frozenset(raus)

    @classmethod
    def _wege_enttec(cls, dev) -> list:
        """OUT-66: ALLE Weg-Schluessel eines Enttec-Ausgangs — der konfigurierte
        Port und, wenn der Reconnect den Dongle an einer neuen Nummer gefunden
        hat, auch diese. Geht danach ein anderes Universum auf die NEUE Nummer,
        trifft es so dieselbe Sperre."""
        wege = [cls._weg_enttec(dev)]
        for p in cls._enttec_ports_jetzt(dev):
            if ("enttec", p) not in wege:
                wege.append(("enttec", p))
        # OUT-80 (Gegenpruefung 2): derselbe Anschluss unter einem anderen
        # Namen — von Hand eingetippt ``/dev/serial/by-id/…`` (Symlink auf
        # ``ttyUSB1``) oder unter Windows ``com3`` statt ``COM3``. Zusaetzlich
        # (nie statt) der normalisierte Schluessel: die Sperre wird so nur
        # breiter, und beide Schreibweisen treffen dieselbe.
        for _, p in list(wege):
            if not isinstance(p, str) or not p:
                continue
            try:
                k = _port_key(p)
            except Exception:
                continue
            if k and ("enttec", k) not in wege:
                wege.append(("enttec", k))
        return wege

    @staticmethod
    def _werte_fuer(wege, schluessel):
        """OUT-66: gesperrte Adressen ueber einen oder mehrere Weg-Schluessel
        (``{adresse: aus_wert}``); der erste Schluessel gewinnt bei Gleichstand."""
        if not wege:
            return None
        if not isinstance(schluessel, list):
            return wege.get(schluessel)
        werte = None
        for k in reversed(schluessel):
            w = wege.get(k)
            if w:
                werte = {**werte, **w} if werte else w
        return werte

    @staticmethod
    def _weg_udmx(dev=None):
        """OUT-68: ALLE uDMX-Ausgaenge teilen sich einen Weg-Schluessel.

        uDMX-Adapter sind nicht sicher unterscheidbar (viele ohne Seriennummer;
        der Schluessel „Kennung" und „Kennung@Anschluss" koennen denselben
        Adapter meinen, und nach dem Umstecken ist es ein anderer Anschluss).
        Ein Schluessel je Adapter haette deshalb genau die Luecke, die OUT-64
        schliesst. Wie beim Netz gilt: lieber eine Adresse zu viel gesperrt
        als ein Laser offen."""
        return ("udmx", None)

    def _udmx_tabelle(self) -> dict:
        """``_udmx_outputs`` — auch fuer Test-Manager per ``__new__``."""
        reg = getattr(self, "_udmx_outputs", None)
        if reg is None:
            reg = self._udmx_outputs = {}
        return reg

    def _ddp_tabelle(self) -> dict:
        """OUT-82: DDP-Tabelle (Lazy-Init fuer per ``__new__`` gebaute Manager)."""
        reg = getattr(self, "_ddp_outputs", None)
        if reg is None:
            reg = self._ddp_outputs = {}
        return reg

    @staticmethod
    def _weg_ddp(dev):
        """OUT-82: ein DDP-Teil ist ein eigener Weg — Ziel-IP plus Offset."""
        return ("ddp", str(getattr(dev, "target_ip", "") or ""),
                int(getattr(dev, "offset", 0) or 0))

    @staticmethod
    def _weg_netz(protokoll: str, univ_num: int, ext):
        """Art-Net ``n-1`` und sACN ``n`` sind fuer LightOS dasselbe Universum
        (Default-Zuordnung in _send_all) — ein Knoten kann beide hoeren. Der
        Schluessel ist deshalb das Netz-Universum, nicht Protokoll oder Ziel-IP
        (Broadcast und Unicast erreichen denselben Knoten): lieber eine Adresse
        zu viel gesperrt als ein Laser offen."""
        if protokoll == "artnet":
            return ("netz", (ext if ext is not None else univ_num - 1) + 1)
        return ("netz", ext if ext is not None else univ_num)

    def _wege_lock(self):
        lock = getattr(self, "_estop_wege_lock", None)
        if lock is None:          # Test-Manager per __new__ ohne __init__
            lock = self._estop_wege_lock = threading.RLock()
        return lock

    def _wege_von(self, univ_num: int) -> list:
        """Aktuelle Ausgabewege eines internen Universums.

        Bewusst OHNE ``_io_lock`` (Review zu OUT-64): den haelt ``_send_all``
        waehrend der seriellen Writes (In-Proc-Enttec bis 0,5 s
        ``write_timeout``) — ``set_laser_estop`` stuende sonst so lange.
        Gelesen wird aus Dict-Kopien (wie ``ausgabe_status``)."""
        wege = []
        ext = dict(getattr(self, "_out_universe", None) or {}).get(univ_num)
        dev = dict(getattr(self, "_enttec_outputs", None) or {}).get(univ_num)
        if dev is not None:
            wege.extend(self._wege_enttec(dev))     # OUT-66: alt + neu
        if dict(getattr(self, "_udmx_outputs", None) or {}).get(univ_num) is not None:
            wege.append(self._weg_udmx())
        if dict(getattr(self, "_artnet_outputs", None) or {}).get(univ_num) is not None:
            wege.append(self._weg_netz("artnet", univ_num, ext))
        if dict(getattr(self, "_sacn_outputs", None) or {}).get(univ_num) is not None:
            wege.append(self._weg_netz("sacn", univ_num, ext))
        ddp = dict(getattr(self, "_ddp_outputs", None) or {}).get(univ_num)
        if ddp is not None:
            wege.append(self._weg_ddp(ddp))          # OUT-82
        return wege

    def _estop_wege_nachfuehren(self):
        """Bei aktivem Latch: die Wege der gesperrten Universen dazunehmen (nie
        einengen); ohne Latch: leeren. Nach jeder Masken- und Routing-Aenderung.

        Je Weg ``{adresse: aus_wert}``: der bekannte Aus-Wert des Lasers
        (LAS-25 — 0 heisst bei vielen Lasern „Auto run“ = AN), sonst 0. Klebrig
        wie die Adressen: ein einmal bekannter Aus-Wert wird nie durch 0
        ersetzt, solange der Latch steht (OUT-65)."""
        with self._wege_lock():
            if not getattr(self, "_laser_estop_aktiv", False):
                self._laser_estop_wege = {}
                self._laser_estop_aus = {}
                return
            # OUT-65: aktuelle und (im Lade-Fenster) Lade-Start-Aus-Werte
            # mitnehmen — der Latch kann WAEHREND des Ladens fallen, dann ist
            # die Live-Maske schon leer.
            lade = getattr(self, "_lade", None)
            if lade is not None and len(lade[1]) > 5:
                self._aus_werte_merken(lade[1][5] or {})
            self._aus_werte_merken(getattr(self, "_gm_laser_aus_mask", {}) or {})
            aus_alle = getattr(self, "_laser_estop_aus", {}) or {}
            wege = {w: dict(m) for w, m in
                    (getattr(self, "_laser_estop_wege", {}) or {}).items()}
            entfernt = getattr(self, "_entfernte_wege", None) or {}
            for u, addrs in dict(getattr(self, "_laser_estop_mask", {}) or {}).items():
                if not addrs:
                    continue
                aus_u = aus_alle.get(u, {})
                for weg in self._wege_von(u) + list(entfernt.get(u, ())):
                    werte = wege.setdefault(weg, {})
                    for a in addrs:
                        if a in aus_u:
                            werte[a] = aus_u[a]
                        elif a not in werte:
                            werte[a] = 0
            self._laser_estop_wege = wege   # eine Zuweisung = atomar fuer _send_all

    @staticmethod
    def _weg_nullen(data: bytes, werte) -> bytes:
        """OUT-64: die gesperrten Adressen eines Ausgabewegs auf ihren Aus-Wert
        (``{adresse: aus_wert}``; ohne bekannten Aus-Wert steht dort 0)."""
        if not werte:
            return data
        buf = bytearray(data)
        n = len(buf)
        for addr, wert in werte.items():
            if 1 <= addr <= n:
                buf[addr - 1] = wert
        return bytes(buf)

    def set_laser_adressen(self, mask: dict[int, frozenset]):
        """OUT-61b: ALLE Laser-Adressen des aktuellen Patches, unabhaengig vom
        NOT-AUS-Latch. Die Lade-Sperre haelt sie beim Ladebeginn fest und nullt
        sie, sobald der Latch WAEHREND des Ladens aktiv wird — dann ist der Plan
        (und damit die Live-Maske) leer, und ohne diese Adressen sendete der
        eingefrorene Frame die Laserwerte weiter. Vom AppState beim Plan-Rebuild
        gepflegt."""
        self._laser_adressen = mask or {}

    def lade_laser_adressen(self) -> dict:
        """OUT-63: Laser-Adressen vom Beginn einer laufenden Lade-Sperre, sonst
        ``{}``. Wird der NOT-AUS erst WAEHREND des Ladens ausgeloest (Plan nach
        dem reset-first leer), nimmt der AppState sie in die klebrige Maske auf
        — sonst faellt der Schutz mit dem Ende der Sperre weg, obwohl der Laser
        physisch weiter an diesen Adressen haengt. Liest ``_lade`` EINMAL."""
        lade = self._lade
        if lade is None:
            return {}
        return lade[1][4] or {}

    # ── Anzeige-Snapshot (WYSIWYG) ───────────────────────────────────────────

    def get_display_frame(self, universe: int) -> bytes | None:
        """Zuletzt GESENDETE Bytes (512) fuer ``universe`` NACH Grand-Master/
        Blackout/Channel-Modifier — der echte Output fuer output-facing Anzeigen
        (DMX-Monitor, Output-Monitor, 3D-Visualizer). ``None``, solange noch kein
        Frame gesendet wurde (Output-Thread aus / kein Tick) -> der Aufrufer faellt
        dann auf den Rohpuffer (``universe.get_all()``) zurueck. NUR LESEN: der
        Snapshot wird nie zurueck in den Puffer/Render geschrieben.

        ⚠️ OUT-52: Dieser Snapshot entsteht, BEVOR nachgesehen wird, ob das
        Universum ueberhaupt einen Adapter hat (``_send_all`` setzt ihn eine
        Zeile vor dem Geraete-Block). Er zeigt also, was LightOS **gerechnet**
        hat — nicht zwingend, was ein Geraet bekommen hat. Wer ihn anzeigt,
        muss :meth:`sendet_wirklich` dazu befragen; sonst entsteht genau die
        Verwechslung, die am 2026-08-05 die Fehlersuche verlaengert hat: der
        Monitor sah richtig aus, waehrend ein leeres Universum gesendet wurde.
        """
        return self._display_frame.get(universe)

    # ── VJ-1: Bildschirm-Universen ───────────────────────────────────────────

    def setze_bildschirm_universen(self, universen) -> None:
        """VJ-1: diese Universen gehen auf KEINEN Ausgabeweg (Enttec, uDMX,
        Art-Net, sACN, DDP), auch nicht im Schlussbild. Ihr Display-Frame
        wird weiter gerechnet — daraus liest der Bildschirm."""
        neu = set()
        for u in universen or ():
            try:
                neu.add(int(u))
            except (TypeError, ValueError):
                continue
        self._bildschirm_universen = frozenset(neu)

    def bildschirm_universen(self) -> frozenset:
        return getattr(self, "_bildschirm_universen", frozenset())

    def ist_bildschirm_universum(self, universe: int) -> bool:
        """Gesperrt — live ODER (im Lade-Fenster) vom Ladebeginn. Waehrend
        des Ladens ist der Patch kurz leer; die Sperre darf dann nicht fallen,
        das eingefrorene Bild traegt noch die Bildschirm-Werte."""
        if universe in getattr(self, "_bildschirm_universen", ()):
            return True
        lade = getattr(self, "_lade", None)
        if lade is not None and len(lade[1]) > 6:
            return universe in lade[1][6]
        return False

    def _bildschirm_abgelehnt(self, universe: int, weg: str) -> None:
        """VJ-1, zweite Schicht: ``add_*`` auf einem Bildschirm-Universum
        lehnt ab (die erste Schicht sitzt in ``_send_all``)."""
        if self.ist_bildschirm_universum(int(universe)):
            raise ValueError(
                f"Universum {universe} ist ein Bildschirm-Universum — dort wird "
                f"kein {weg}-Ausgang eingerichtet (es geht nie auf ein Kabel).")

    def sendet_wirklich(self, universe: int) -> bool:
        """OUT-52: Geht der Frame dieses Universums an IRGENDEIN Geraet?

        ``False`` heisst: was :meth:`get_display_frame` liefert, ist eine reine
        Rechnung — kein Adapter ist dafuer registriert. Die Frage, ob ein
        registrierter Adapter auch wirklich sendet, beantwortet
        :meth:`ausgabe_status` (OUT-51); hier geht es nur um „gibt es
        ueberhaupt einen Ausgang".

        VJ-1: ein Bildschirm-Universum sendet nie (``False``), auch wenn ein
        Adapter dafuer eingetragen ist.
        """
        if self.ist_bildschirm_universum(universe):
            return False
        return any(universe in reg for reg in
                   (self._enttec_outputs, self._artnet_outputs,
                    self._sacn_outputs, self._udmx_tabelle(),
                    self._ddp_tabelle()))

    # ── OUT-51: Sendefehler buchen und auslesen ──────────────────────────────

    def _buche_fehler(self, weg: str, universum: int, exc: BaseException,
                      quelle: str = ""):
        """Einen Fehlversuch buchen und bei anhaltendem Ausfall EINMAL melden.

        Laeuft im Output-Thread (44 Hz) — deshalb passiert hier im Normalfall
        nichts ausser einem dict-Lookup und zwei Inkrementen. Die Ausgabe auf
        stderr haengt an Schwelle UND Drossel: sie kommt beim Kippen des
        Zustands und danach hoechstens alle ``SENDE_MELDE_INTERVALL_S``.
        """
        z = self._sende_fehler.get((weg, universum))
        if z is None:
            z = _Sendezaehler()
            self._sende_fehler[(weg, universum)] = z
        if z.fehler == 0:
            z.seit = time.monotonic()
        z.fehler += 1
        z.gesamt += 1
        z.text = f"{type(exc).__name__}: {exc}"
        if quelle:
            z.text = f"{quelle} -> {z.text}"
        if not z.anhaltend:
            return
        jetzt = time.monotonic()
        # gemeldet_um == 0.0 -> erste Meldung dieser Serie, sofort raus.
        if z.gemeldet_um and (jetzt - z.gemeldet_um) < SENDE_MELDE_INTERVALL_S:
            return
        z.gemeldet_um = jetzt
        import sys
        print(f"[OutputManager] {weg} Universum {universum}: {z.fehler} Frames "
              f"in Folge nicht gesendet ({z.text})", file=sys.stderr)

    def _buche_erfolg(self, weg: str, universum: int):
        """Erfolgreiches Frame — Fehlerserie beenden (und eine Erholung melden).

        Die Abfrage ``if z is None or z.fehler == 0: return`` steht bewusst
        zuerst: im Normalbetrieb ist das der einzige Aufwand, den ein
        erfolgreiches Frame verursacht.
        """
        z = self._sende_fehler.get((weg, universum))
        if z is None or z.fehler == 0:
            return
        war_anhaltend = z.anhaltend
        z.fehler = 0
        z.gemeldet_um = 0.0
        if war_anhaltend:
            import sys
            print(f"[OutputManager] {weg} Universum {universum}: sendet wieder.",
                  file=sys.stderr)

    def _vergiss_fehler(self, universum: int):
        """Fehlerzaehler eines Universums verwerfen (Adapter entfernt/getauscht).

        Ohne das meldete :meth:`sende_probleme` weiter einen Ausfall fuer einen
        Adapter, den es gar nicht mehr gibt — und ein neu angelegter startete
        mit der Fehlerserie seines Vorgaengers, waere also sofort "kaputt", ohne
        je gesendet zu haben. Die Tick-Callbacks (Schluessel-Universum 0) haengen
        an keinem Adapter und bleiben deshalb ausgenommen.
        """
        for schluessel in [k for k in list(self._sende_fehler)
                           if k[1] == universum and k[0] != "Tick"]:
            self._sende_fehler.pop(schluessel, None)

    def sende_probleme(self) -> list[dict]:
        """Ausgabewege, die GERADE anhaltend scheitern (fuer UI/Status/Log).

        Liefert je Weg ``{"weg", "universum", "fehler", "gesamt", "seit_s",
        "text"}``. Leere Liste = alles, was registriert ist, sendet auch.
        Kurze Aussetzer unterhalb der Schwelle erscheinen hier NICHT — sie
        stehen nur in ``gesamt`` (s. :meth:`sende_statistik`).
        """
        jetzt = time.monotonic()
        raus = []
        for (weg, universum), z in list(self._sende_fehler.items()):
            if not z.anhaltend:
                continue
            raus.append({
                "weg": weg, "universum": universum,
                "fehler": z.fehler, "gesamt": z.gesamt,
                "seit_s": max(0.0, jetzt - z.seit), "text": z.text,
            })
        raus.sort(key=lambda d: (d["weg"], d["universum"]))
        return raus

    def sende_statistik(self) -> dict[tuple[str, int], dict]:
        """Vollstaendiges Fehlerregister — auch erholte Wege (``gesamt`` > 0,
        ``fehler`` == 0). Fuer Diagnose und Tests; die UI nimmt
        :meth:`sende_probleme`."""
        return {k: {"fehler": z.fehler, "gesamt": z.gesamt, "text": z.text}
                for k, z in list(self._sende_fehler.items())}

    def ausgabe_status(self) -> list[dict]:
        """Was gerade WIRKLICH sendet — pro Universum und Ausgabeweg.

        Je Eintrag ``{"universum", "weg", "ziel", "verbunden", "problem",
        "zustand", "hinweis", "seriennr"}``. ``hinweis`` (OUT-66) ist eine Auskunft ohne
        Ausfall, z. B. dass ein Enttec ein Ersatzgeraet am eigenen Port
        uebernommen hat — leer, wenn es nichts zu sagen gibt. ``zustand`` (OUT-75) ist die Selbstauskunft des Geraets
        (``ZUSTAND_*``) — damit laesst sich „verbindet gerade“ von „weiss es
        nicht“ unterscheiden, die in ``verbunden`` beide ``None`` sind.
        ``verbunden`` ist dreiwertig: ``True`` sendet, ``False`` sendet nicht,
        ``None`` = das Geraet kann darueber keine Auskunft geben (UDP-Ausgaenge
        ohne Fehlerserie). Wer daraus eine gruene Anzeige baut, muss ``None``
        anders behandeln als ``True`` — sonst entsteht wieder die Anzeige, die
        Erfolg meldet, weil sie nichts weiss.
        """
        # ★ BEWUSST OHNE ``_io_lock``. Diese Methode laeuft im UI-Thread im
        # Sekundentakt, und der Output-Thread haelt den Lock waehrend des
        # Sendens — ein blockierender Serial-Write (write_timeout 0,5 s) wuerde
        # die Oberflaeche also regelmaessig anhalten. Genau dieses Warten des
        # UI-Threads auf den Output-Thread ist die Falle, gegen die es den Lock
        # ueberhaupt gibt; ihn fuer eine ANZEIGE zu nehmen kehrte sie um.
        # Sicher ist das, weil hier nur GELESEN wird: ``dict(...)`` ist unter
        # dem GIL ein atomarer Schnappschuss, und ein Geraet, das inzwischen
        # geschlossen wurde, beantwortet ``is_connected()`` weiterhin
        # fehlerfrei (und `geraet_zustand` faengt ohnehin ab).
        raus = []
        gruppen = (("Enttec", dict(self._enttec_outputs)),
                   ("Art-Net", dict(self._artnet_outputs)),
                   ("sACN", dict(self._sacn_outputs)),
                   ("uDMX", dict(self._udmx_tabelle())),
                   ("DDP", dict(self._ddp_tabelle())))
        paare = [(weg, u, dev) for weg, reg in gruppen
                 for u, dev in sorted(reg.items())]
        anhaltend = {(p["weg"], p["universum"]): p for p in self.sende_probleme()}
        for weg, universum, dev in paare:
            if self.ist_bildschirm_universum(universum):
                # VJ-1: eingetragen, aber gesperrt — ehrlich sagen, dass
                # hier nichts hinausgeht (kein gruener Haken).
                raus.append({
                    "universum": universum, "weg": weg,
                    "ziel": str(getattr(dev, "port", "") or
                                getattr(dev, "target_ip", "") or
                                getattr(dev, "_target_ip", "") or ""),
                    # None = keine Erfolgs- und keine Ausfallmeldung: hier
                    # geht bewusst nichts hinaus (kein Alarm, kein Haken).
                    "verbunden": None, "problem": "",
                    "zustand": ZUSTAND_BILDSCHIRM,
                    "hinweis": "virtuell (Bildschirm) — wird nicht gesendet",
                    "seriennr": ""})
                continue
            problem = anhaltend.get((weg, universum))
            verbunden = geraet_verbunden(dev)
            if problem is not None:
                # Eine laufende Fehlerserie schlaegt die Selbstauskunft des
                # Geraets: ein UDP-Socket meldet sich nie als kaputt, aber wenn
                # 20 sendto() hintereinander geworfen haben, geht nichts raus.
                verbunden = False
            problem_text = problem["text"] if problem else ""
            if not problem_text and verbunden is False:
                # OUT-68: ein Geraet, das den GRUND seines Ausfalls kennt
                # (uDMX: Berechtigung, Treiber, abgezogen), nennt ihn selbst —
                # Banner und Statusleiste zeigen dann, was zu tun ist.
                f = getattr(dev, "grund_kurz", None)
                if callable(f):
                    try:
                        problem_text = str(f() or "")
                    except Exception:
                        problem_text = ""
            if weg == "Enttec":
                # OUT-83: hat die Port-Pruefung beim Anlegen den Port als
                # belegt gemeldet (Windows, exklusiv), nennt das Banner DAS
                # statt „Adapter nicht verbunden“ — sonst sucht der Bediener
                # am USB-Kabel. Sendet der Ausgang wieder, ist der Befund alt.
                try:
                    from . import port_check as _pc
                    # Schluessel ist der KONFIGURIERTE Port — mit ihm hat
                    # ``_make_enttec_device`` die Pruefung gerufen. ``port``
                    # kann beim In-Prozess-EnttecPro einem Dongle an eine
                    # andere Nummer gefolgt sein (OUT-80/SERIAL-02).
                    port = str(getattr(dev, "konfig_port", "") or
                               getattr(dev, "port", "") or "")
                    if verbunden is True:
                        _pc.vergiss_belegt(port)
                    elif not problem_text and verbunden is False:
                        problem_text = _pc.belegt_grund(port)
                except Exception:                        # noqa: BLE001
                    pass                                 # Anzeige stoert nie
            # OUT-66 (Review 2): Hinweis ohne Ausfall (z. B. „anderer Enttec
            # uebernommen“) — informativ, kein Problem und kein Alarm.
            hinweis = self._enttec_hinweis(dev) if weg == "Enttec" else ""
            # OUT-80: Seriennummer des Dongles (gelernt oder gespeichert) —
            # Dialog und Diagnose zeigen sie nur gekuerzt (OUT-77).
            seriennr = (self.enttec_seriennr(universum) or ""
                        if weg == "Enttec" else "")
            raus.append({
                "universum": universum, "weg": weg,
                # Jeder Sendertyp nennt sein Ziel anders: Enttec den `port`,
                # Art-Net `target_ip`, sACN `_target_ip` (dort leer = Multicast).
                "ziel": str(getattr(dev, "port", "") or
                            getattr(dev, "target_ip", "") or
                            getattr(dev, "_target_ip", "") or ""),
                "verbunden": verbunden,
                "problem": problem_text,
                "zustand": geraet_zustand(dev),
                "hinweis": hinweis,
                "seriennr": seriennr,
            })
        raus.sort(key=lambda d: (d["universum"], d["weg"]))
        return raus

    def gesendete_wege(self, universe: int) -> list[dict]:
        """OUT-75: was im letzten Frame an jeden Ausgabeweg dieses Universums
        ging — ``[{"weg", "ziel", "daten"}]``, leer ohne Ausgang oder ohne
        gesendeten Frame.

        :meth:`get_display_frame` ist das Bild des UNIVERSUMS. Greift die
        NOT-AUS-Sperre eines Ausgabewegs (OUT-64: ein anderes Universum teilt
        sich den Weg mit einem gesperrten Laser), sendet dieser Weg auf den
        gesperrten Adressen deren Aus-Werte — also etwas anderes, als der
        Monitor bisher zeigte. Nur lesen.
        """
        return [{"weg": weg, "ziel": ziel, "daten": daten}
                for weg, ziel, daten in
                (getattr(self, "_weg_gesendet", None) or {}).get(universe, ())]

    def display_snapshot(self) -> dict[int, bytes]:
        """Flache Kopie des Anzeige-Snapshots {universe -> bytes(512)} (POST-
        Master). Kopie des dicts, damit der Aufrufer nicht ueber eine mutierende
        Struktur iteriert; die ``bytes``-Werte selbst sind immutable."""
        return dict(self._display_frame)

    def add_tick_callback(self, cb):
        """Register a callable(dt) that is called each output frame."""
        if cb not in self._tick_callbacks:
            self._tick_callbacks.append(cb)

    def remove_tick_callback(self, cb):
        self._tick_callbacks = [c for c in self._tick_callbacks if c is not cb]

    def set_freeze(self, enabled: bool):
        """BUG-FBW Slice 3: den gesendeten Frame einfrieren.

        Der Renderer steigt im Freeze schon aus (``AppState._render_frame``) —
        das allein reicht aber NICHT: mehrere Wege schreiben **direkt** in die
        Universen, am Renderer vorbei (``_flush_programmer_to_dmx`` bei jedem
        Programmer-Wert, der Input-Merge, Web/OSC-Rohkanaele, Simple Desk). Ohne
        diesen Schnappschuss leckte ein gehaltener Fader durch den Freeze.

        Hier liegt der Schnappschuss VOR Channel-Modifier, Grand-Master,
        Blackout und Laser-NOT-AUS — die vier bleiben also auch eingefroren
        wirksam. Das ist die Eigenschaft, die den Freeze ueberhaupt vertretbar
        macht: er haelt das Bild, aber nie den Notaus.
        """
        if not enabled:
            self._freeze_frames = None
            return
        self._freeze_frames = {u: universe.get_all()
                               for u, universe in list(self.universes.items())}

    @contextmanager
    def lade_sperre(self):
        """OUT-60: waehrend eines Live-Show-Loads den zuletzt gerenderten Stand
        weitersenden.

        Gemessen am echten Enttec (Windows-Rig-PC, 03.10.2026): beim Neu-Laden
        derselben Show fiel in 3 von 8 Laeufen fuer GENAU einen Frame (~23 ms)
        jeder PAR-Dimmer von 255 auf 0 — der 44-Hz-Renderer rechnete mitten im
        reset-first einen Zustand ohne laufende Wiedergabe. CDX-22 hatte nur die
        Adress-Freigabe des Patch-Tauschs gebuendelt, nicht diesen Frame.

        Getrennt vom Bediener-Freeze (``_freeze_frames``): den setzt der
        reset-first selbst zurueck — ein Freeze des Bedieners UEBERSTEHT einen
        Load also NICHT (nach dem Laden laeuft die Ausgabe wieder live). Die
        Sperre darf deshalb nicht am Freeze haengen, sonst fiele sie mitten im
        Load weg. Der Schnappschuss liegt wie beim Freeze VOR Channel-Modifier,
        Grand-Master, Blackout und Laser-NOT-AUS — die greifen also auch
        waehrend des Ladens. Verschachtelt aufrufbar; erst das aeusserste Ende
        gibt frei.

        ★ OUT-60-Folge (Review A): mit eingefroren werden auch die
        PATCH-ABHAENGIGEN Masken — GM-Adressen, Blackout-Erhalten (Pan/Tilt …)
        und gezielter Blackout (VCB-11). Der reset-first baut sie fuer den
        leeren Patch neu; ohne GM-Maske skalierte der Grand-Master dann ALLE
        Kanaele, bei GM < 100 % ruckten Pan/Tilt im Lade-Fenster, und im
        Blackout fielen sie auf 0. GM-Wert und Blackout-Schalter bleiben live.
        Ein Ziel-Blackout (VCB-11), der ERST waehrend des Ladens gedrueckt
        wird, wirkt im Lade-Fenster noch NICHT — es gilt die Ziel-Maske vom
        Start; er greift mit dem ersten Frame nach dem Laden.

        ★ OUT-61 (Review A, Sicherheit): auch die Laser-NOT-AUS-Maske wird
        festgehalten. Der reset-first schob bei aktivem Latch eine LEERE Maske
        (leerer Patch); Ebene 2 des NOT-AUS fiel weg, und ein INVERSE- oder
        Range-Lock-Modifier auf der Laser-Adresse machte aus der 0 im Frame
        eine 255 — Laser AN waehrend des Ladens. Genullt wird die VEREINIGUNG
        aus Start- und Live-Maske: ein waehrend des Ladens ausgeloester NOT-AUS
        wirkt sofort, einer vom Start bleibt bis zum Ende stehen."""
        if self._lade_tiefe == 0:
            frames = {u: universe.get_all()
                      for u, universe in list(self.universes.items())}
            # Die Masken werden immer als Ganzes ersetzt, nie veraendert —
            # die Referenzen festzuhalten genuegt.
            masken = (self._gm_address_mask, self._blackout_keep_mask,
                      getattr(self, "_ziel_blackout_union", None),
                      self._laser_estop_mask,
                      getattr(self, "_laser_adressen", {}) or {},   # OUT-61b
                      getattr(self, "_gm_laser_aus_mask", {}) or {},  # LAS-24
                      getattr(self, "_bildschirm_universen", frozenset()))  # VJ-1
            self._lade = (frames, masken)        # eine Zuweisung = atomar
        self._lade_tiefe += 1
        try:
            yield
        finally:
            self._lade_tiefe -= 1
            if self._lade_tiefe == 0:
                self._lade = None

    @property
    def _lade_frames(self):
        """Lesesicht fuer Tests/Diagnose: eingefrorene Frames der Lade-Sperre."""
        lade = self._lade
        return lade[0] if lade is not None else None

    @property
    def _lade_masken(self):
        """Lesesicht fuer Tests/Diagnose: Masken vom Start der Lade-Sperre."""
        lade = self._lade
        return lade[1] if lade is not None else None

    def _blackout_wirksam(self) -> bool:
        """VCB-43: ist es dunkel — durch den Schalter ODER eine haltende Quelle?
        ``getattr``: Tests bauen den Manager teils per ``__new__`` ohne ``__init__``."""
        return bool(self._blackout) or bool(getattr(self, "_blackout_halter", None))

    def _blackout_melden(self, vorher: bool, erzwingen: bool = False):
        """Abonnenten den WIRKSAMEN Zustand melden — bei jeder Aenderung, und
        (``erzwingen``) wenn ein Wunsch nicht wirksam wurde: wer den Schalter bei
        gehaltener Taste ausschaltet, soll sehen, dass es dunkel bleibt."""
        jetzt = self._blackout_wirksam()
        if jetzt == vorher and not erzwingen:
            return
        for cb in list(self._blackout_callbacks):
            try:
                cb(jetzt)
            except Exception as e:
                from src.core.diagnose_log import melde_still   # STAB-31
                melde_still("dmx.blackout_callback", e)

    def set_blackout(self, enabled: bool):
        """Der Blackout-SCHALTER an/aus (Kopfzeile, Web, OSC, Kommandozeile,
        Skript). UI-58: jede Aenderung wird gemeldet — egal woher sie kommt.
        Ohne das zeigte der Kopfzeilen-Knopf nach einer fremden Aenderung den
        alten Stand, und sein naechster Druck machte das Gegenteil (Blackout
        „an" gedrueckt -> nichts wurde dunkel).

        VCB-43: gemeldet wird, ob es WIRKLICH dunkel ist. Haelt gerade eine
        Taste den Blackout (``halte_blackout``), macht „aus“ hier nicht hell —
        die Abonnenten bekommen dann „dunkel“ zurueck."""
        enabled = bool(enabled)
        vorher = self._blackout_wirksam()
        geaendert = enabled != self._blackout
        self._blackout = enabled
        if geaendert:
            # getattr: Tests bauen den Manager teils per __new__ ohne __init__.
            # Die Epoche zaehlt NUR den Schalter (OUT-57, Schutz der Skripte).
            self._blackout_epoch = getattr(self, "_blackout_epoch", 0) + 1
        self._blackout_melden(vorher, erzwingen=enabled != self._blackout_wirksam())

    def halte_blackout(self, slot, an: bool) -> bool:
        """VCB-43: Blackout HALTEN bzw. loslassen — fuer Quellen, die nur so
        lange dunkel wollen, wie sie gedrueckt sind (VC-Blackout-Taste ohne Ziel;
        Maus, MIDI und Tastatur loesen dieselbe Taste aus).

        ``slot`` kennzeichnet die Quelle. Loslassen nimmt nur DIESEN Platz weg:
        steht der Schalter oder haelt eine andere Quelle, bleibt es dunkel.
        Doppeltes Druecken/Loslassen ist unschaedlich. Liefert den wirksamen
        Zustand."""
        lock = getattr(self, "_blackout_halter_lock", None)
        if lock is None:                    # Manager per __new__ (Tests)
            lock = self._blackout_halter_lock = threading.Lock()
        with lock:
            vorher = self._blackout_wirksam()
            halter = getattr(self, "_blackout_halter", None) or frozenset()
            self._blackout_halter = (halter | {slot}) if an else (halter - {slot})
        self._blackout_melden(vorher)       # Abonnenten ausserhalb des Locks
        return self._blackout_wirksam()

    def loese_alle_halte_blackouts(self):
        """VCB-43: alle gehaltenen Blackouts freigeben (Show-Wechsel) — der
        Schalter bleibt, wie er ist."""
        vorher = self._blackout_wirksam()
        self._blackout_halter = frozenset()
        self._blackout_melden(vorher)

    @property
    def blackout(self) -> bool:
        """Ist es dunkel? (Schalter ODER gehaltene Quelle, VCB-43.)"""
        return self._blackout_wirksam()

    @property
    def blackout_schalter(self) -> bool:
        """Nur der Schalter — ohne gehaltene Quellen."""
        return bool(self._blackout)

    @property
    def blackout_epoch(self) -> int:
        """OUT-57: Zaehler der echten Blackout-Aenderungen (s. ``set_blackout``)."""
        return getattr(self, "_blackout_epoch", 0)

    def subscribe_blackout(self, cb):
        if cb not in self._blackout_callbacks:
            self._blackout_callbacks.append(cb)

    def unsubscribe_blackout(self, cb):
        try:
            self._blackout_callbacks.remove(cb)
        except ValueError:
            pass

    # ── VCB-11: gezielter Blackout ──────────────────────────────────────────

    def set_target_blackout(self, slot, mask: dict[int, frozenset]):
        """VCB-11: Setzt den gezielten Blackout eines Slots (z. B. einer VC-Taste).
        ``mask`` = {universe: Adressen}, die auf 0 gehen. Der Rest des Universums
        laeuft normal weiter. Leere Maske = Slot belegt, wirkt aber auf nichts
        (Ziel ohne gepatchte Geraete — bewusst KEIN globaler Fallback)."""
        clean: dict[int, frozenset] = {}
        for u, addrs in dict(mask or {}).items():
            try:
                fs = frozenset(int(a) for a in addrs if 1 <= int(a) <= 512)
            except (TypeError, ValueError):
                continue
            if fs:
                clean[int(u)] = fs
        self._ziel_blackouts[slot] = clean
        self._ziel_blackout_neu_vereinigen()

    def clear_target_blackout(self, slot):
        """VCB-11: Gibt den gezielten Blackout eines Slots frei (Taste losgelassen,
        geloescht, Show/Seite gewechselt). Unbekannter Slot = no-op."""
        if self._ziel_blackouts.pop(slot, None) is not None:
            self._ziel_blackout_neu_vereinigen()

    def clear_all_target_blackouts(self):
        """VCB-11: Alle gezielten Blackouts freigeben (Show-Wechsel/Reset)."""
        self._ziel_blackouts.clear()
        self._ziel_blackout_neu_vereinigen()

    def target_blackout_slots(self) -> list:
        """VCB-11: Aktuell belegte Slots (fuer Tests/Diagnose)."""
        return list(self._ziel_blackouts.keys())

    def _ziel_blackout_neu_vereinigen(self):
        union: dict[int, set] = {}
        for mask in list(self._ziel_blackouts.values()):
            for u, addrs in mask.items():
                union.setdefault(u, set()).update(addrs)
        # Ein Rutsch, immutable — der Output-Thread sieht alt ODER neu, nie halb.
        self._ziel_blackout_union = {u: frozenset(a) for u, a in union.items() if a}

    def set_submaster(self, slot, level: float, fids=None, heads=None):
        """Setzt einen Submaster-Slot (multiplikativer Dimmer-Faktor 0.0–1.0).
        ``fids=None`` -> GLOBALER Submaster (wirkt auf alle Fixtures, bisheriges
        Verhalten). Ein iterierbares von Fixture-fids beschraenkt den Submaster auf
        genau diese Geraete (zuweisbarer Submaster).

        FM-HEADLAYOUT A4: ``heads={fid: {head, ...}}`` schraenkt den Slot fuer
        DIESE Geraete zusaetzlich auf einzelne Koepfe ein (VC-Submaster pro Kopf).
        Ein Geraet mit Kopf-Einschraenkung zaehlt bewusst NICHT mehr in
        ``submaster_factor_for`` (sonst dimmte ein Kopf-Fader das ganze Geraet) —
        seinen Faktor liefert ``submaster_head_factors_for``. ``heads=None``/leer
        ist exakt das Bestandsverhalten."""
        lvl = max(0.0, min(1.0, float(level)))
        tgt = None if fids is None else frozenset(int(f) for f in fids)
        hd = None
        if heads:
            hd = {}
            for f, hs in dict(heads).items():
                try:
                    fi = int(f)
                except (TypeError, ValueError):
                    continue
                # FM-41: Farbkoepfe als Zahl, Weiss-Segmente als "wN".
                s = frozenset(_kopf_schluessel(h) for h in (hs or ())) - {None}
                if s:
                    hd[fi] = s
            hd = hd or None
        self._submasters[slot] = (lvl, tgt, hd)

    def clear_submaster(self, slot):
        """Entfernt einen Submaster-Slot — z. B. wenn der zugehoerige VC-Fader
        geloescht wird oder den Modus wechselt. Sonst dimmt sein letzter Wert als
        Geist weiter."""
        self._submasters.pop(slot, None)

    def effective_submaster(self) -> float:
        """GLOBALER Submaster-Faktor = Produkt aller GLOBALEN Submaster-Slots
        (target_fids is None), 0.0–1.0. Ohne globalen Submaster: 1.0. Wird vom
        Renderer als multiplikativer Dimmer-Master ueber ALLE Fixtures gelegt
        (EE-02). Zugewiesene (gezielte) Submaster zaehlen hier NICHT mit — die
        liefert ``submaster_factor_for(fid)`` pro Fixture."""
        f = 1.0
        for lvl, tgt, hd in list(self._submasters.values()):
            # Ein kopf-beschraenkter Slot ist NIE global — sonst wuerde ein
            # Kopf-Fader ohne fids-Ziel das gesamte Rig dimmen.
            if tgt is None and not hd:
                f *= max(0.0, min(1.0, lvl))
        return f

    def submaster_factor_for(self, fid) -> float:
        """Produkt aller ZUGEWIESENEN Submaster, deren Ziel-fids ``fid`` enthalten
        (1.0 wenn keiner zutrifft). Multipliziert sich im Renderer mit dem globalen
        Faktor (effective_submaster): ein zugewiesener Submaster dimmt nur seine
        Geraete, kombiniert aber sauber mit Grand-Master und globalem Submaster."""
        try:
            fid = int(fid)
        except (TypeError, ValueError):
            return 1.0
        f = 1.0
        for lvl, tgt, hd in list(self._submasters.values()):
            if tgt is not None and fid in tgt and not (hd and fid in hd):
                f *= max(0.0, min(1.0, lvl))
        return f

    def has_head_submasters(self) -> bool:
        """Gibt es ueberhaupt einen KOPF-beschraenkten Submaster-Slot? Der Renderer
        fragt das EINMAL pro Frame — sonst muesste er ``submaster_head_factors_for``
        fuer jedes Fixture jedes Frames rufen, obwohl der Normalfall „gar keine
        Kopf-Faktoren" ist."""
        for _lvl, _tgt, hd in list(self._submasters.values()):
            if hd:
                return True
        return False

    def submaster_head_factors_for(self, fid) -> dict:
        """FM-HEADLAYOUT A4: ``{head: faktor}`` der KOPF-beschraenkten Submaster-
        Slots fuer dieses Geraet (leeres Dict = keiner, Bestandsfall). Multipliziert
        sich im Renderer auf die kopf-exklusiven Intensitaets-/Farbadressen dieses
        Kopfes — zusaetzlich zu Grand-Master, globalem und geraeteweitem Submaster.

        Geraete OHNE Kopf-Eintrag in einem Slot bleiben unberuehrt; ein Slot mit
        ``fids``-Ziel wirkt nur auf seine Ziel-Geraete (Kopf-Eintraege fremder
        Geraete werden ignoriert)."""
        try:
            fid = int(fid)
        except (TypeError, ValueError):
            return {}
        out: dict = {}
        for lvl, tgt, hd in list(self._submasters.values()):
            if not hd:
                continue
            hs = hd.get(fid)
            if not hs:
                continue
            if tgt is not None and fid not in tgt:
                continue
            v = max(0.0, min(1.0, lvl))
            for h in hs:
                out[h] = out.get(h, 1.0) * v
        return out

    def add_universe(self, number: int) -> Universe:
        u = Universe(number)
        self.universes[number] = u
        return u

    @staticmethod
    def _ziel_von(name: str, dev) -> str:
        """OUT-72: wohin ein Adapter sendet — Anschluss bzw. Adresse. sACN
        ohne Adresse (Multicast) ist ``""``. uDMX: der Adapter-Schluessel
        (``""`` = der einzige vorhandene)."""
        if name in ("enttec", "udmx"):
            return str(getattr(dev, "port", "") or "")
        if name in ("artnet", "ddp"):
            return str(getattr(dev, "target_ip", "") or "")
        return str(getattr(dev, "_target_ip", None) or "")

    @staticmethod
    def _ziel_wie_gesendet(name: str, ziel: str) -> str:
        """Ein angesagtes Ziel so, wie der Sender es fuehren wird.

        Codex-Review #1056: ``ArtNetSender`` rechnet den Limited Broadcast
        ``255.255.255.255`` bei gewaehlter NIC in deren gerichteten Broadcast um
        (NET-04); ``_ziel_von`` liefert dieses umgerechnete Ziel, die Ansage
        aber die konfigurierte Adresse. Woertlich verglichen galt ein
        unveraendertes Uebernehmen als Adapterwechsel — und der Knoten bekam
        sein Schlussbild (der Dunkel-Blitzer, den OUT-72 vermeiden will)."""
        ziel = str(ziel or "")
        if name == "artnet" and ziel == "255.255.255.255":
            try:
                from src.core.dmx.output_iface import artnet_broadcast_target
                return str(artnet_broadcast_target(ziel))
            except Exception:
                return ziel
        return ziel

    @staticmethod
    def _netz_universum(name: str, universe: int, ext):
        """Die Nummer, unter der ein Netz-Adapter sendet (wie in ``_send_all``:
        Art-Net ab 0, sACN ab 1); Enttec und uDMX haben keine."""
        if name in ("enttec", "udmx"):
            return None
        if ext is not None:
            return int(ext)
        return universe - 1 if name == "artnet" else universe

    def nachfolger_ansagen(self, universe: int, name: str, ziel: str = "",
                           out_universe=None) -> None:
        """OUT-72: sagt an, welcher Adapter GLEICH nach dem naechsten
        ``remove_output(universe)`` fuer dieses Universum kommt.

        ``remove_output`` weiss damit, was wirklich GEHT: jeder entfernte
        Adapter, der nicht genau dieser ist — anderer Typ (Enttec -> Art-Net),
        anderer Anschluss, andere Adresse, anderes Netz-Universum —, bekommt
        vor dem Schliessen sein Schlussbild. Der gleiche Adapter (Neuaufbau
        durch „Uebernehmen“ ohne Aenderung) bekommt keines; das waere ein
        Dunkel-Blitzer auf der Buehne.

        Bewusst eine Ansage und kein Parameter von ``remove_output``: die
        Aufrufer fragen ``getattr(om, "nachfolger_ansagen", None)``, eine
        Attrappe ohne die Methode bleibt beim bisherigen Verhalten. Die Ansage
        gilt fuer genau EIN ``remove_output`` dieses Universums.
        """
        if name not in ("enttec", "udmx", "artnet", "sacn", "ddp"):
            raise ValueError(f"unbekannter Adaptertyp: {name!r}")
        ansagen = dict(getattr(self, "_nachfolger", None) or {})
        ansagen[int(universe)] = (name, str(ziel or ""), out_universe)
        self._nachfolger = ansagen

    def _nachfolger_nehmen(self, universe: int):
        ansagen = dict(getattr(self, "_nachfolger", None) or {})
        ansage = ansagen.pop(universe, None)
        self._nachfolger = ansagen
        return ansage

    def _ist_derselbe_adapter(self, name: str, dev, universe: int, ext,
                              nachfolger) -> bool:
        """Kommt ``dev`` als ``nachfolger`` unveraendert wieder?"""
        if nachfolger is None:
            return False
        n_name, n_ziel, n_ext = nachfolger
        if name != n_name or self._ziel_von(name, dev) != self._ziel_wie_gesendet(
                name, n_ziel):
            return False
        if name == "ddp":
            # OUT-82: Offset statt Netz-Universum; ohne angesagten Offset
            # (automatisch) gilt der Teil als derselbe.
            return n_ext is None or int(n_ext) == int(getattr(dev, "offset", 0) or 0)
        return (self._netz_universum(name, universe, ext)
                == self._netz_universum(name, universe, n_ext))

    def _swap_device(self, registry: dict, universe: int, new_dev,
                     name: str | None = None, out_universe=None):
        """Tauscht ein Ausgabe-Geraet fuer ein Universe thread-sicher aus und
        schliesst das vorherige. Das (potenziell langsame/blockierende) OEFFNEN
        des neuen Geraets passiert BEWUSST ausserhalb des Locks, damit der
        Output-Thread nicht waehrend eines Serial-/Socket-Open haengt.

        OUT-72: mit ``name`` bekommt der Vorgaenger sein Schlussbild, wenn der
        Neue ein ANDERES Ziel hat (anderer Anschluss, andere Adresse, anderes
        Netz-Universum ``out_universe``) — der alte Adapter bzw. Knoten hielte
        sonst das letzte Bild. Gleiches Ziel: kein Bild (Neuaufbau)."""
        ext_alt = self._out_universe.get(universe) if name else None
        with self._io_lock:
            old = registry.get(universe)
            registry[universe] = new_dev
        if old is not None:
            if name and not self._ist_derselbe_adapter(
                    name, old, universe, ext_alt,
                    (name, self._ziel_von(name, new_dev), out_universe)):
                self._schlussbild_an(universe, ext_alt, [(name, old)])
                # ★ NET-12: bei sACN heisst Senden auch „Besitz uebernehmen“ —
                # das Schlussbild hat den Besitz des Universums also an den
                # ALTEN Sender zurueckgegeben, und sein ``close`` schickte
                # gleich eine Stream-Termination. Sendet der Neue auf DERSELBEN
                # Netz-Nummer weiter (nur die Adresse ist anders), laeuft das
                # Universum fuer die Quelle weiter: der Neue holt den Besitz
                # zurueck, es wird nicht terminiert. Aendert sich die Nummer,
                # endet die alte wirklich — dann ist die Termination richtig.
                uebernimm = getattr(new_dev, "uebernimm", None)
                nummer = self._netz_universum(name, universe, ext_alt)
                if (callable(uebernimm) and nummer is not None and nummer
                        == self._netz_universum(name, universe, out_universe)):
                    uebernimm(nummer)
            try:
                old.close()
            except Exception:
                pass

    def add_enttec(self, universe: int, port: str, seriennr: str | None = None):
        """Enttec an ``port`` fuer ``universe`` einrichten.

        ``seriennr`` (OUT-80): die in ``universes.json`` gespeicherte
        Seriennummer des Dongles dieses Universums. Das erste Oeffnen sucht
        dann diesen Dongle — auch an einer anderen Portnummer —, statt den zu
        lernen, der gerade am konfigurierten Port steckt. ``None`` = keine
        bekannt (alte Zeile, „vergessen“): Verhalten wie vor OUT-80."""
        # Falls derselbe COM-Port bereits auf einem ANDEREN Universe offen ist,
        # zuerst thread-sicher schliessen (ein Port kann nur einmal geoeffnet
        # sein -> sonst "Access denied" beim erneuten Verbinden).
        # OUT-64: VOR dem Schliessen nachfuehren — haengt der Laser an diesem
        # Port (auch unter neuer COM-Nummer nach einem Reconnect), steht der
        # Weg danach in der Liste, bevor ein anderes Universum ihn bekommt.
        self._bildschirm_abgelehnt(universe, "Enttec")          # VJ-1
        seriennr = str(seriennr or "").strip() or None
        self._estop_wege_nachfuehren()
        self.close_enttec_on_port(port, fuer_seriennr=seriennr)
        # OUT-80: die Nummer gehoert ab jetzt diesem Universum (keine = keine).
        if seriennr:
            self._enttec_sn_tabelle()[universe] = seriennr
        else:
            self._enttec_sn_tabelle().pop(universe, None)
        # OUT-66 (Review 2): das neue Geraet kennt die Seriennummern der
        # anderen Enttec-Ausgaben schon beim Anlegen (erstes Oeffnen).
        token = _ANLEGE_FREMDE.set(self._fremde_fuer(universe))
        token_sn = _ANLEGE_SERIENNR.set(seriennr)
        try:
            neu = _make_enttec_device(port)
        finally:
            _ANLEGE_SERIENNR.reset(token_sn)
            _ANLEGE_FREMDE.reset(token)
        self._swap_device(self._enttec_outputs, universe, neu, name="enttec")
        self._estop_wege_nachfuehren()       # OUT-64
        self._entfernte_wege_vergessen(universe)
        self._enttec_fremde_nachfuehren()

    def close_enttec_on_port(self, port: str, fuer_seriennr: str | None = None):
        """Schliesst eine evtl. offene Enttec-Verbindung auf diesem COM-Port
        (thread-sicher), egal auf welchem Universe sie haengt.

        ``fuer_seriennr`` (OUT-80): die gespeicherte Seriennummer der Ausgabe,
        die gleich an ``port`` angelegt wird. Haengt dort nur ein ANDERER
        Ausgang, der seinem Dongle (mit anderer bekannter Nummer) an diese
        Portnummer gefolgt ist, bleibt er stehen: die neue Ausgabe sucht ihren
        eigenen Dongle und nimmt den fremden nie. Sonst verdraengte jedes
        „Übernehmen“ nach vertauschtem Einstecken das andere Universum."""
        fuer_seriennr = str(fuer_seriennr or "").strip() or None

        def _trifft(d) -> bool:
            if not self._enttec_belegt_port(d, port):
                return False
            if not fuer_seriennr or _gleicher_enttec_port(
                    self._weg_enttec(d)[1], port):
                return True
            andere = self._enttec_sn(d)
            return not (andere and andere != fuer_seriennr)

        with self._io_lock:
            # OUT-66: auch der Port, an den der Worker dem Dongle gefolgt ist
            # (``port_aktuell``) — ein Dongle hat genau einen Ausgang.
            # Review 2: die gefolgte Nummer nur, solange er dort verbunden ist.
            victims = [(u, d) for u, d in self._enttec_outputs.items()
                       if _trifft(d)]
            for u, _ in victims:
                self._enttec_outputs.pop(u, None)
                self._vergiss_fehler(u)   # OUT-51, s. _vergiss_fehler
                self._enttec_sn_tabelle().pop(u, None)          # OUT-80
        for _, dev in victims:
            try:
                dev.close()
            except Exception:
                pass
        if victims:
            self._enttec_fremde_nachfuehren()

    def add_udmx(self, universe: int, schluessel: str = ""):
        """OUT-68: uDMX-Adapter fuer ein Universum einrichten. ``schluessel`` =
        ``udmx.UdmxGeraet.schluessel`` (leer = der einzige vorhandene Adapter).

        Wie ``add_enttec``: haengt derselbe Schluessel schon an einem anderen
        Universum, wird er dort zuerst geschlossen — ein Adapter hat einen
        Ausgang. Oeffnen und Senden passieren im Sender (Prozess/Thread), nie
        hier und nie im Ausgabe-Thread."""
        self._bildschirm_abgelehnt(universe, "uDMX")            # VJ-1
        schluessel = str(schluessel or "").strip()
        self._estop_wege_nachfuehren()       # OUT-64, vor dem Schliessen
        self.close_udmx_on_device(schluessel)
        reg = self._udmx_tabelle()
        # Gibt es schon einen ANDEREN uDMX-Ausgang, startet der neue Sender
        # gleich streng — sonst griffe er, wenn sein Adapter gerade fehlt, den
        # des anderen Universums (und hielte ihn).
        streng = any(u != universe for u in list(reg))
        # OUT-72: haengt an diesem Universum bisher ein ANDERER uDMX-Adapter
        # (anderer Schluessel), geht der wirklich — er bekommt sein Schlussbild.
        # Derselbe Schluessel ist oben schon geschlossen worden (Neuaufbau bzw.
        # Umzug von einem anderen Universum): kein Bild, er sendet gleich weiter.
        self._swap_device(reg, universe,
                          _make_udmx_device(schluessel, streng=streng),
                          name="udmx")
        self._udmx_streng_nachfuehren()
        self._estop_wege_nachfuehren()
        self._entfernte_wege_vergessen(universe)

    def _udmx_streng_nachfuehren(self):
        """Sagt jedem uDMX-Sender, ob er der einzige ist. Bei mehreren darf
        keiner „den einzigen vorhandenen Adapter" nehmen: das waere, sobald ein
        Adapter abgezogen ist, der eines anderen Universums — zwei Universen
        sendeten abwechselnd auf denselben Ausgang."""
        geraete = list(self._udmx_tabelle().values())
        streng = len(geraete) > 1
        for dev in geraete:
            f = getattr(dev, "setze_streng", None)
            if callable(f):
                try:
                    f(streng)
                except Exception:
                    pass

    def close_udmx_on_device(self, schluessel: str):
        """Schliesst einen evtl. offenen uDMX-Adapter mit diesem Schluessel
        (thread-sicher), egal auf welchem Universum er haengt."""
        reg = self._udmx_tabelle()
        with self._io_lock:
            victims = [(u, d) for u, d in reg.items()
                       if getattr(d, "port", None) == schluessel]
            for u, _ in victims:
                reg.pop(u, None)
                self._vergiss_fehler(u)
        for _, dev in victims:
            try:
                dev.close()
            except Exception:
                pass
        if victims:
            self._udmx_streng_nachfuehren()

    def _set_out_universe(self, universe: int, out_universe):
        """OUT-03: merkt/loescht die konfigurierte externe Universe-Nummer fuer
        ein internes Universum. ``None`` (oder unparsbar) -> Default-Verhalten in
        _send_all (Art-Net num-1, sACN num). Unter Lock, damit _send_all nicht
        mitten im Umschalten liest."""
        with self._io_lock:
            if out_universe is None:
                self._out_universe.pop(universe, None)
                return
            try:
                self._out_universe[universe] = int(out_universe)
            except (TypeError, ValueError):
                self._out_universe.pop(universe, None)

    def add_artnet(self, universe: int, target_ip: str = "255.255.255.255",
                   out_universe=None):
        self._bildschirm_abgelehnt(universe, "Art-Net")         # VJ-1
        self._swap_device(self._artnet_outputs, universe, ArtNetSender(target_ip),
                          name="artnet", out_universe=out_universe)
        self._set_out_universe(universe, out_universe)
        self._estop_wege_nachfuehren()       # OUT-64
        self._entfernte_wege_vergessen(universe)

    def add_sacn(self, universe: int, target_ip: str | None = None,
                 out_universe=None):
        self._bildschirm_abgelehnt(universe, "sACN")            # VJ-1
        neu = SACNSender(target_ip)
        # ★★★ NET-12: den Besitz VOR dem Einhaengen uebernehmen. `_swap_device`
        # schliesst den Vorgaenger unmittelbar danach, und dessen `close()`
        # fragt die QUELLE, ob es einen Nachfolger gibt — nicht die Registry.
        # Ohne diese Zeile wechselt der Besitz erst beim ersten gesendeten
        # Frame des Neuen, und dazwischen schickt der Alte eine
        # Stream-Termination fuer ein weiterlaufendes Universum.
        # Optional aufgerufen, und das ist kein Nachlassen: Art-Net kennt gar
        # keinen Besitz, und die Test-Attrappen ersetzen BEIDE Sender-Klassen
        # durch dieselbe — ein harter Aufruf haette dort einen AttributeError
        # geworfen. Fehlt die Methode, gilt das bisherige Verhalten (eine
        # ueberfluessige Termination), nicht ein Absturz.
        # ⚠️ Damit das keine stille Luecke wird, sichert
        # `test_net12_kein_abbruch_beim_uebernehmen` zu, dass der ECHTE
        # `SACNSender` die Methode hat.
        uebernimm = getattr(neu, "uebernimm", None)
        if uebernimm is not None:
            uebernimm(universe)
        self._swap_device(self._sacn_outputs, universe, neu,
                          name="sacn", out_universe=out_universe)
        self._set_out_universe(universe, out_universe)
        self._estop_wege_nachfuehren()       # OUT-64
        self._entfernte_wege_vergessen(universe)

    def add_ddp(self, universe: int, target_ip: str, offset=None):
        """OUT-82: Universum als Teil eines DDP-Stroms an ``target_ip``.

        Alle Universen mit derselben Ziel-IP teilen sich EINEN Strom; jedes
        legt sein Bild ab ``offset`` (Byte im Empfaenger-Puffer) ab. Ohne
        Offset: hinter dem letzten schon eingerichteten Teil derselben IP
        (Universum-Laenge 512). Fuer eine Matrix mit ganzen Zeilen je
        Universum den Offset aus ``wled.ddp_verteilung`` eintragen."""
        self._bildschirm_abgelehnt(universe, "DDP")             # VJ-1
        ip = str(target_ip or "").strip()
        if not ip:
            raise ValueError("DDP braucht eine Ziel-IP")
        reg = self._ddp_tabelle()
        strom = None
        ende = 0
        for u, teil in reg.items():
            if u != universe and teil.target_ip == ip and not teil._zu:
                strom = teil.strom
                ende = max(ende, teil.offset + 512)
        if offset is None:
            offset = ende
        offset = int(offset)
        if offset < 0:
            raise ValueError(f"DDP-Offset negativ: {offset}")
        if strom is None:
            strom = DDPStrom(ip)
        self._swap_device(reg, universe, DDPTeil(strom, offset), name="ddp",
                          out_universe=offset)
        # Der DDP-Offset ist KEINE externe Universe-Nummer — nichts merken.
        self._set_out_universe(universe, None)
        self._estop_wege_nachfuehren()       # OUT-64
        self._entfernte_wege_vergessen(universe)

    #: NET-12: Registry-Name -> Registry-Attribut, fuer ``remove_output(ausser=…)``.
    _REGISTRY_NAMEN = ("enttec", "artnet", "sacn", "udmx", "ddp")

    def remove_output(self, universe: int, ausser: str | None = None,
                      schlussbild: bool = False):
        """OUT-05: entfernt ALLE Ausgabe-Adapter (Enttec/ArtNet/sACN) fuer ein
        Universe thread-sicher und schliesst sie. Noetig fuer Output-Typ-Wechsel und
        "Disabled": frueher schrieben add_enttec/add_artnet/add_sacn nur in ihre
        EIGENE Registry und es gab kein Remove -> nach einem Typ-Wechsel sendete
        _send_all ueber BEIDE Adapter (Doppel-Output), ein "deaktiviertes" Universe
        gab weiter Licht aus, und das Alt-Handle wurde nie geschlossen (Leak).
        pop unter Lock, close ausserhalb (Muster wie _swap_device).

        ★★★ NET-12: ``ausser`` laesst GENAU EINEN Adaptertyp stehen. Das ist kein
        Bequemlichkeits-Schalter, sondern die Voraussetzung dafuer, dass die
        sACN-Uebergabe ueberhaupt greifen kann.

        Hintergrund: ``SACNSender.close`` schickt eine E1.31-Stream-Termination
        (Options-Bit ``0x40``), damit Empfaenger die Quelle sofort verwerfen statt
        2,5 s auf den Network-Data-Loss-Timeout zu warten (OUT-06). Genau
        deswegen fragt sie vorher ``_source.release(...)``: gibt es einen
        Nachfolger, wird NICHT terminiert — ``_swap_device`` haengt den Neuen
        naemlich ein, BEVOR es den Alten schliesst.

        ⚠️ Der Dialog rief bis 2026-09-06 aber ``remove_output(univ)`` UND
        danach ``add_sacn(univ, …)``. Das Entfernen laeuft ueber ``pop`` — im
        Moment des ``close`` steht also KEIN Nachfolger in der Registry, die
        Uebergabe-Sperre kann nicht greifen, und jedes „Uebernehmen" schickt eine
        Termination fuer ein **weiterlaufendes** Universum. Gemessen: 5 von 5
        Uebernahmen mit unveraenderter Konfiguration, 15 von 20 Paketen mit
        gesetztem Termination-Bit. Empfaenger duerfen daraufhin auf ihren
        Fallback gehen — mitten in der Show.

        Mit ``ausser="sacn"`` bleibt der Sender stehen, und das nachfolgende
        ``add_sacn`` tauscht ihn ueber ``_swap_device`` MIT Uebergabe aus. Der
        Grund fuer den Aufruf (MU-01: bei einem Typ-Wechsel muessen die FREMDEN
        Adapter weg, sonst Doppel-Output) bleibt dabei vollstaendig erhalten.

        ``schlussbild`` (OUT-71): der Ausgang geht WIRKLICH (Universum
        geloescht, auf „Disabled“ gestellt, Art-Net/sACN abgewaehlt) — die
        entfernten Adapter bekommen vorher EIN Blackout-Bild, sonst hielte
        ein Adapter mit eigenem Prozessor das letzte Bild. NICHT setzen, wenn
        gleich ein Nachfolger fuer dasselbe Universum kommt: das Bild waere
        bei jedem „Uebernehmen“ ein Dunkel-Blitzer auf der Buehne.

        OUT-72: kommt ein Nachfolger, der ein ANDERER Adapter ist (Typwechsel
        Enttec -> Art-Net, anderer Anschluss, andere Adresse), geht der alte
        ebenfalls wirklich. Dafuer sagt der Aufrufer den Nachfolger vorher an
        (``nachfolger_ansagen``); jeder entfernte Adapter, der nicht genau
        dieser ist, bekommt sein Schlussbild.
        """
        nachfolger = self._nachfolger_nehmen(universe)
        registries = {"enttec": self._enttec_outputs,
                      "artnet": self._artnet_outputs,
                      "sacn": self._sacn_outputs,
                      "udmx": self._udmx_tabelle(),
                      "ddp": self._ddp_tabelle()}
        if ausser is not None and ausser not in registries:
            raise ValueError(f"unbekannter Adaptertyp: {ausser!r}")
        # OUT-64 (Restluecke a): die Wege VOR dem Entfernen merken. Faellt der
        # NOT-AUS zwischen diesem Aufruf und dem folgenden ``add_*``, saehe
        # ``_estop_wege_nachfuehren`` den alten Weg sonst nicht mehr — und ein
        # anderes Universum duerfte ihn danach ungesperrt bekommen.
        with self._wege_lock():
            alt = self._wege_von(universe)
            if alt:
                ew = dict(getattr(self, "_entfernte_wege", None) or {})
                ew[universe] = alt
                self._entfernte_wege = ew
            self._estop_wege_nachfuehren()
        victims = []
        # OUT-71: die externe Universe-Nummer VOR dem Entfernen lesen (unten
        # wird sie geloescht) — das Schlussbild geht an dieselbe Nummer.
        ext = self._out_universe.get(universe)
        with self._io_lock:
            for name, registry in registries.items():
                if name == ausser:
                    continue
                dev = registry.pop(universe, None)
                if dev is not None:
                    victims.append((name, dev))
            # OUT-03: eine evtl. konfigurierte externe Universe-Nummer mit
            # entfernen, damit ein spaeter neu angelegter Adapter nicht die alte
            # Nummer erbt.
            #
            # NET-12: bei `ausser` bleibt sie stehen — der ueberlebende Adapter
            # BENUTZT sie, und `add_*` setzt sie unmittelbar danach ohnehin neu.
            # Sie hier zu loeschen waere ein kurzer Zustand, in dem der laufende
            # Sender seine externe Nummer verloren haette.
            if ausser is None:
                self._out_universe.pop(universe, None)
            self._vergiss_fehler(universe)
        if schlussbild:
            geht = list(victims)
        elif nachfolger is not None:
            geht = [(name, dev) for name, dev in victims
                    if not self._ist_derselbe_adapter(name, dev, universe, ext,
                                                      nachfolger)]
        else:
            geht = []
        if geht:
            self._schlussbild_an(universe, ext, geht)
        for _name, dev in victims:
            try:
                dev.close()
            except Exception:
                pass
        self._udmx_streng_nachfuehren()
        if any(name == "enttec" for name, _ in victims):
            # OUT-80: wie die gelernte gibt auch die gespeicherte Nummer frei —
            # ``apply_output_config`` legt sie mit ``add_enttec`` gleich wieder an.
            self._enttec_sn_tabelle().pop(universe, None)
            self._enttec_fremde_nachfuehren()     # OUT-66 (Review 2)

    def _schlussbild_an(self, universe: int, ext, victims) -> None:
        """OUT-71: den schon aus der Registry genommenen Adaptern EINES
        Universums ein Blackout-Bild senden. Sie gehoeren jetzt nur noch dem
        Aufrufer (der Ausgabe-Thread sieht sie nicht mehr; das Herausnehmen
        lief unter ``_io_lock``, ein laufendes Senden war also fertig).
        Begrenzt durch den Schreib-Timeout des Geraets und
        ``SCHLUSSBILD_AUSSCHREIBEN_S``.

        VJ-1: ein Bildschirm-Universum bekommt auch kein Schlussbild."""
        if self.ist_bildschirm_universum(universe):
            return
        bilder: dict = {}
        try:
            self._send_all(schlussbild=True, _nur_rechnen=bilder)
        except Exception as exc:
            print(f"[OutputManager] Schlussbild U{universe}: {exc}")
        data = bilder.get(universe)
        if data is None:
            data = bytes(512)       # Universum schon weg: dunkel ist dunkel
        for name, dev in victims:
            try:
                if name == "enttec":
                    dev.send_dmx(self._bild_fuer_weg(data, self._wege_enttec(dev)))
                    self._ausschreiben(dev)
                elif name == "udmx":
                    # OUT-68: der Sender legt das Bild nur ab und schickt beim
                    # Schliessen (gleich danach) das zuletzt abgelegte noch einmal.
                    dev.send_dmx(self._bild_fuer_weg(data, self._weg_udmx()))
                elif name == "ddp":
                    # OUT-82: Teil in den Strom legen und sofort schicken —
                    # der Ausgabe-Thread sieht diesen Teil nicht mehr.
                    dev.send_dmx(self._bild_fuer_weg(data, self._weg_ddp(dev)))
                    dev.strom.senden()
                elif name == "artnet":
                    dev.send_dmx(
                        ext if ext is not None else universe - 1,
                        self._bild_fuer_weg(
                            data, self._weg_netz("artnet", universe, ext)))
                else:
                    dev.send_dmx(
                        ext if ext is not None else universe,
                        self._bild_fuer_weg(
                            data, self._weg_netz("sacn", universe, ext)))
            except Exception as exc:
                print(f"[OutputManager] Schlussbild U{universe} ({name}): {exc}")

    def _bild_fuer_weg(self, data: bytes, weg) -> bytes:
        """OUT-71: ein Schlussbild, das an ``_send_all`` vorbei an EIN Geraet
        geht, bekommt wie dort die je Ausgabeweg gesperrten Laser-Adressen
        (OUT-64) obenauf — ein umgeroutetes Universum darf den verriegelten
        Laser auch mit seinem letzten Bild nicht oeffnen."""
        wege = getattr(self, "_laser_estop_wege", None)
        return self._weg_nullen(data, self._werte_fuer(wege, weg))

    def _entfernte_wege_vergessen(self, universe: int | None = None):
        """OUT-64: gemerkte Wege aus ``remove_output`` verwerfen — fuer ein
        Universum (nach seinem ``add_*``) oder alle (Ende von
        ``apply_output_config``). Bei aktivem Latch sind sie dann schon in
        ``_laser_estop_wege`` uebernommen."""
        with self._wege_lock():
            ew = getattr(self, "_entfernte_wege", None) or {}
            if universe is None:
                self._entfernte_wege = {}
            elif universe in ew:
                ew = dict(ew)
                ew.pop(universe, None)
                self._entfernte_wege = ew

    def vergiss_entfernte_wege(self):
        """OUT-64: oeffentlich fuer ``AppState.apply_output_config``."""
        self._entfernte_wege_vergessen(None)

    def start(self):
        if self._running and self._thread and self._thread.is_alive():
            return  # bereits laufend -> kein zweiter Thread
        # STAB-04: Ein FRUEHERER Output-Thread kann den stop()-Join-Timeout
        # ueberlebt haben (blockierender Treiber) und noch laufen. Dann KEINEN
        # zweiten Thread daneben starten — zwei Threads wuerden gleichzeitig
        # seriell schreiben (konkurrierende Writes -> Access Violation, Folgebug
        # aus STAB-02). Stattdessen _running reaktivieren: der noch lebende Thread
        # nimmt seine Schleife wieder auf, sobald sein haengendes write()
        # zurueckkommt (Selbstheilung statt Thread-Verdopplung).
        reactivate = self._thread is not None and self._thread.is_alive()
        self._running = True
        if reactivate and self._thread is not None and self._thread.is_alive():
            # Race-Absicherung: _running ist hier BEREITS True gesetzt, bevor wir
            # erneut pruefen. Lebt der Zombie noch, nimmt er seine Schleife wieder
            # auf (kein zweiter Thread). Ist er im engen Fenster doch gerade
            # beendet, fallen wir durch und starten frisch -> nie _running=True
            # ohne laufenden Loop.
            import sys
            print("[OutputManager] frueherer DMX-Output-Thread laeuft noch — "
                  "reaktiviert statt zweiten Thread zu starten (STAB-04).",
                  file=sys.stderr)
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="DMX-Output")
        self._thread.start()

    def stop(self, schlussbild: bool = False):
        """Ausgabe anhalten und alle Ausgaenge schliessen.

        ``schlussbild`` (OUT-71, vom Hauptfenster beim Beenden): vor dem
        Schliessen geht je Ausgang EIN Bild hinaus, gerechnet wie ein Blackout im
        laufenden Betrieb — alles ausser der Erhalten-Maske auf 0, Laser auf ihre
        Aus-Werte, NOT-AUS obenauf. Adapter mit eigenem Prozessor (Enttec Pro,
        uDMX) und viele Art-Net-/sACN-Nodes halten sonst das letzte Bild: ein
        Laser, der beim Beenden lief, bliebe an. Mit Zeitlimit
        (``SCHLUSSBILD_FRIST_S``)."""
        self._running = False
        t = self._thread
        if t is not None:
            # Auf das saubere Thread-Ende WARTEN, bevor wir Geraete schliessen.
            # Ein evtl. haengendes write() loest sich nach spaetestens write_timeout
            # (0.5 s); die 2 s sind reichlich Reserve.
            t.join(timeout=self._stop_join_s)
            if t.is_alive():
                self._haengend_abbauen(schlussbild)
                # STAB-04: Referenz auf den noch lebenden Thread BEHALTEN (nicht
                # auf None setzen). Sonst startet ein folgender start() einen
                # zweiten DMX-Thread daneben, der gleichzeitig seriell schreibt
                # (konkurrierende Writes / Access Violation). So erkennt start()
                # den Zombie ueber is_alive() und das naechste stop() joint ihn
                # erneut, sobald sein write() zurueckkommt.
                return
        self._thread = None
        if schlussbild:
            haenger = self._sende_schlussbild()
            if haenger is not None:
                # Das Schlussbild selbst haengt in einem Schreiben: wie ein
                # haengender Ausgabe-Thread behandeln (direkte Geraete NICHT
                # schliessen) und als Zombie merken.
                self._thread = haenger
                self._haengend_abbauen(schlussbild)
                return
        # Thread ist sicher beendet -> kein gleichzeitiges write() mehr moeglich.
        with self._io_lock:
            for registry in (self._enttec_outputs, self._artnet_outputs,
                             self._sacn_outputs, self._udmx_tabelle(),
                             self._ddp_tabelle()):
                for dev in registry.values():
                    try:
                        dev.close()
                    except Exception:
                        pass
                registry.clear()   # zweites stop() -> kein Doppel-Close
            # OUT-51: Mit den Adaptern gehen ihre Fehlerzaehler. Sonst meldete
            # die Statusleiste nach dem Stoppen weiter Ausfaelle von Geraeten,
            # die es nicht mehr gibt.
            self._sende_fehler.clear()

    def _hat_ausgaenge(self) -> bool:
        return bool(self._enttec_outputs or self._artnet_outputs
                    or self._sacn_outputs or self._udmx_tabelle()
                    or self._ddp_tabelle())

    def _sende_schlussbild(self):
        """OUT-71: EIN Blackout-Bild an alle Ausgaenge, dann die seriellen
        ausschreiben lassen. Laeuft in einem Hilfs-Thread mit Zeitlimit; liefert
        ``None``, wenn er fertig wurde, sonst den noch laufenden Thread (ein
        Ausgang haengt im Schreiben).

        Nur aufrufen, wenn der Ausgabe-Thread sicher beendet ist."""
        if not self._hat_ausgaenge():
            return None

        def lauf():
            try:
                self._send_all(schlussbild=True)
            except Exception as exc:
                print(f"[OutputManager] Schlussbild: {exc}")
            # Bei seriellen Ausgaengen steht das Bild jetzt erst im Puffer des
            # Treibers — und close() verwirft den Puffer (Schutz vor einer
            # Zugriffsverletzung). Also warten, bis es auf der Leitung ist.
            for dev in list(self._enttec_outputs.values()):
                self._ausschreiben(dev)

        th = threading.Thread(target=lauf, name="DMX-Schlussbild", daemon=True)
        th.start()
        th.join(timeout=self.SCHLUSSBILD_FRIST_S)
        if th.is_alive():
            import sys
            print("[OutputManager] Schlussbild beim Beenden nicht fertig geworden "
                  f"(>{self.SCHLUSSBILD_FRIST_S:.1f} s) — ein Ausgang reagiert nicht.",
                  file=sys.stderr)
            return th
        return None

    def _ausschreiben(self, dev) -> None:
        """OUT-71: einen seriellen Ausgang sein letztes Bild fertig senden
        lassen (Geraete ohne diese Faehigkeit: nichts zu tun)."""
        fn = getattr(dev, "ausschreiben", None)
        if callable(fn):
            try:
                fn(self.SCHLUSSBILD_AUSSCHREIBEN_S)
            except Exception:
                pass

    def _haengend_abbauen(self, schlussbild: bool = False):
        """Ein Thread haengt weiterhin in einem Schreiben (blockierender Treiber
        / totes Geraet). Direkte Geraete dann BEWUSST NICHT schliessen: ein
        CloseHandle() neben einem noch laufenden WriteFile loest unter Windows
        eine Access Violation aus (crash.log 21.+22.06.). Der Prozess endet
        ohnehin gleich -> das OS gibt den Port frei. Lieber "lecken" als crashen."""
        import sys
        print("[OutputManager] DMX-Output-Thread reagiert nicht — direkte "
              "Geraete bleiben offen (Schutz vor Access Violation beim "
              "Beenden); prozessisolierte Serial-Worker werden beendet.",
              file=sys.stderr)
        # STAB-09: Ein EnttecProcessProxy darf hier trotzdem geschlossen
        # werden. Sein send_dmx() blockiert nie im Treiber, sondern
        # schreibt nur in Shared Memory. Ohne diesen expliziten Close
        # ueberlebt der per ``spawn`` gestartete Worker den anschliessenden
        # os._exit()-Pfad als Waise und haelt den USB-Port weiter offen.
        #
        # Bewusst OHNE _io_lock: genau dieser kann vom haengenden Thread
        # gehalten werden. Snapshot/Identity-Pop sind unter dem GIL
        # konsistent; ein bereits gelesener Proxy ignoriert nach close()
        # weitere send_dmx()-Aufrufe. Direkte Serial-/Socket-Geraete
        # bleiben fuer den bisherigen Windows-AV-Schutz unangetastet.
        bilder: dict = {}
        if schlussbild:
            # OUT-71: auch hier soll der Prozess-Ausgang dunkel enden. Das Bild
            # nur AUSRECHNEN (kein Geraet, kein Lock) — sein Worker sendet das
            # zuletzt veroeffentlichte Bild beim Stoppen noch einmal.
            try:
                self._send_all(schlussbild=True, _nur_rechnen=bilder)
            except Exception as exc:
                print(f"[OutputManager] Schlussbild (Prozess-Ausgaenge): {exc}")
        if bilder:
            # OUT-71: Art-Net/sACN senden per UDP und blockieren nicht — auch sie
            # bekommen ihr Schlussbild, obwohl ein anderer Ausgang haengt. Nur
            # senden, NICHT schliessen (der haengende Thread haelt evtl. den Lock).
            for registry, artnet in ((self._artnet_outputs, True),
                                     (self._sacn_outputs, False)):
                for universe, dev in list(registry.items()):
                    data = bilder.get(universe)
                    if data is None:
                        continue
                    ext = self._out_universe.get(universe)
                    weg = self._weg_netz("artnet" if artnet else "sacn",
                                         universe, ext)
                    if ext is None:
                        ext = universe - 1 if artnet else universe
                    try:
                        dev.send_dmx(ext, self._bild_fuer_weg(data, weg))
                    except Exception:
                        pass
        isolated = []
        # OUT-68: gilt genauso fuer uDMX — beide Sender-Bauarten (Prozess und
        # Thread) legen in send_dmx() nur ein Bild ab.
        for registry in (self._enttec_outputs, self._udmx_tabelle()):
            ist_enttec = registry is self._enttec_outputs
            for universe, dev in list(registry.items()):
                if getattr(dev, "process_isolated", False) or not ist_enttec:
                    if registry.get(universe) is dev:
                        registry.pop(universe, None)
                        isolated.append((universe, dev, ist_enttec))
        for universe, dev, ist_enttec in isolated:
            if universe in bilder:
                weg = self._wege_enttec(dev) if ist_enttec else self._weg_udmx()
                try:
                    dev.send_dmx(self._bild_fuer_weg(bilder[universe], weg))
                except Exception:
                    pass
            try:
                dev.close()
            except Exception:
                pass

    def _loop(self):
        naechstes_nachfuehren = 0.0
        while self._running:
            t0 = time.perf_counter()
            try:
                self._send_all()
            except Exception as exc:
                # Eine Exception darf den Output-Thread NIE beenden, sonst steht
                # die Ausgabe danach still ohne sichtbaren Grund.
                print(f"[OutputManager] frame error: {exc}")
            # OUT-66 (Review 2): ein Worker lernt seine Seriennummer erst nach
            # dem Oeffnen — die anderen Ausgaben erfahren sie hier (gedrosselt).
            if t0 >= naechstes_nachfuehren:
                naechstes_nachfuehren = t0 + ENTTEC_FREMDE_NACHFUEHREN_S
                try:
                    self._enttec_fremde_nachfuehren()
                except Exception as exc:
                    print(f"[OutputManager] Enttec-Seriennummern: {exc}")
            elapsed = time.perf_counter() - t0
            sleep = max(0.0, FRAME_INTERVAL - elapsed)
            time.sleep(sleep)

    def _send_all(self, schlussbild: bool = False, _nur_rechnen: dict | None = None):
        """Ein Ausgabe-Frame. Reihenfolge je Universum (verbindlich):

        1. Channel-Modifier (INVERSE, Range-Lock, Kanaltausch);
        2. globaler Blackout (alles ausser Erhalten-Maske auf 0) ODER
           Grand Master (Intensitaets-/Farbadressen skalieren);
        3. Ziel-Blackouts (VCB-11, Licht-Kanaele der Ziel-Geraete auf 0);
        4. Laser-Aus-Werte (LAS-24/LAS-25) bei Blackout, GM < Schwelle oder
           fuer die Adressen eines Ziel-Blackouts — der Aus-Wert ist nicht
           immer 0, deshalb NACH den nullenden Paessen;
        4b. verwaiste Laser-Aus-Werte (OUT-72): Aus-Werte nicht mehr gepatchter
           Laser, IMMER — die Adresse gehoert keinem Geraet mehr, 0 hiesse
           bei manchem Laser „an“. Nicht im Lade-Fenster (dort steht das
           eingefrorene Bild), wohl aber im Schlussbild;
        5. Laser-NOT-AUS (A3D-01) als allerletzte Ebene, gewinnt immer:
           verriegelte Adressen auf ihren bekannten Aus-Wert, sonst 0.

        Blackout und Grand Master werden EINMAL je Frame gelesen (B2), alle
        Paesse sehen denselben Stand.

        Im Lade-Fenster (OUT-60/61) stammen alle Masken aus EINEM gelesenen
        ``_lade``-Tupel."""
        # Drive all registered tick callbacks first (function_manager, etc.).
        # Ueber eine Kopie iterieren: add_/remove_tick_callback laufen im UI-Thread
        # und koennen die Liste waehrenddessen mutieren (list changed size).
        # OUT-51: Ein dauerhaft werfender Tick-Callback heisst, dass Funktionen/
        # Chaser nicht mehr weiterlaufen — die Show steht, ohne dass etwas dunkel
        # wird. Genau der Fall, den man am schwersten erkennt, wenn er still ist.
        #
        # ★ Ueber das FRAME aggregiert, nicht je Callback gebucht: alle Ticks
        # teilen sich einen Zaehler, und mit Buchung je Callback wuerde ein
        # gesunder Nachbar die Serie des kranken bei jedem Frame wieder auf 0
        # setzen — der Zaehler pendelte zwischen 0 und 1 und erreichte die
        # Meldeschwelle nie. Ein Fehler in diesem Frame ist ein Fehler.
        #
        # OUT-71: ein Nur-Rechnen-Lauf (Schlussbild fuer EINEN Ausgang, der
        # gerade geht) kommt aus dem UI-Thread, WAEHREND der Ausgabe-Thread
        # laeuft. Die Tick-Callbacks (Function-Manager, Renderer) sind nicht
        # fuer zwei Threads gebaut, und ein zusaetzlicher Tick liesse jede
        # laufende Funktion einen Schritt springen. Das Bild wird deshalb aus
        # dem zuletzt gerenderten Stand gerechnet, ohne zu ticken.
        tick_exc = None
        tick_name = ""
        for cb in (list(self._tick_callbacks) if _nur_rechnen is None else ()):
            try:
                cb(FRAME_INTERVAL)
            except Exception as exc:
                tick_exc = exc
                # Namen nur im Fehlerfall bestimmen — im Normalbetrieb kostet
                # dieser Block nichts.
                tick_name = getattr(cb, "__qualname__", None) or type(cb).__name__
        if _nur_rechnen is not None:
            pass                    # nicht getickt -> nichts zu buchen
        elif tick_exc is None:
            self._buche_erfolg("Tick", 0)
        else:
            # Derselbe Schluessel wie beim Erfolg — der Name des Callbacks
            # gehoert in den TEXT, nicht in den Schluessel, sonst wuerde die
            # Serie nie zurueckgesetzt.
            self._buche_fehler("Tick", 0, tick_exc, quelle=tick_name)

        # OUT-60: die Lade-Sperre hat Vorrang vor dem Bediener-Freeze.
        lade = self._lade                        # EINMAL lesen (Review A zu #927)
        gefroren = lade[0] if lade is not None else self._freeze_frames
        if lade is not None:
            gm_masken, keep_masken, ziel, estop_start, laser_start = lade[1][:5]
            # LAS-24: Laser-Aus-Maske vom Ladebeginn (im Lade-Fenster ist der
            # Plan leer, die Live-Maske also auch) — vereinigt mit der Live-Maske.
            laser_aus_masken = dict(lade[1][5]) if len(lade[1]) > 5 else {}
            for _u, _m in (getattr(self, "_gm_laser_aus_mask", {}) or {}).items():
                laser_aus_masken[_u] = {**laser_aus_masken.get(_u, {}), **_m}
        else:
            gm_masken, keep_masken = self._gm_address_mask, self._blackout_keep_mask
            laser_aus_masken = getattr(self, "_gm_laser_aus_mask", {}) or {}
            estop_start = None
            laser_start = None
            ziel = getattr(self, "_ziel_blackout_union", None)
        # B2 (Review LAS-25): Blackout und Grand Master EINMAL je Frame lesen.
        # Der UI-Thread darf beide jederzeit setzen; liest jeder Pass selbst,
        # sehen Blackout-, GM-, Laser-Aus- und Ziel-Pass womoeglich
        # verschiedene Staende (z. B. Blackout an im ersten, aus im
        # Laser-Aus-Pass -> Betriebsart 0 statt Aus-Wert).
        # OUT-71: das Schlussbild beim Beenden ist ein Blackout-Bild — dieselbe
        # Rechnung, ohne den Schalter anzufassen. VCB-43: Schalter ODER gehalten.
        blackout = self._blackout_wirksam() or schlussbild
        gm = self.grand_master
        # OUT-65: klebrige NOT-AUS-Aus-Werte EINMAL je Frame lesen.
        estop_aus = getattr(self, "_laser_estop_aus", None)
        # OUT-72: verwaiste Aus-Werte EINMAL je Frame lesen. Im Lade-Fenster
        # steht das eingefrorene Bild (OUT-60) — der Plan ist dort leer, alle
        # Laser der alten Show waeren „verwaist“ und gingen fuer die Dauer des
        # Ladens aus. Das Schlussbild traegt sie immer.
        verwaist_masken = ((getattr(self, "_laser_aus_verwaist", None) or {})
                           if (lade is None or schlussbild) else {})
        ddp_faellig: dict = {}       # OUT-82: id(strom) -> (strom, Universum)
        # VJ-1: Bildschirm-Universen EINMAL je Frame lesen (live + Ladebeginn).
        bild_sperre = getattr(self, "_bildschirm_universen", None) or frozenset()
        if lade is not None and len(lade[1]) > 6 and lade[1][6]:
            bild_sperre = bild_sperre | lade[1][6]
        for univ_num, universe in list(self.universes.items()):
            # Im Freeze den festgehaltenen Stand senden statt des (u. U. direkt
            # beschriebenen) Live-Universums. Ein Universum, das es beim
            # Einfrieren noch gar nicht gab, laeuft normal weiter — sonst waere
            # ein frisch hinzugekommener Ausgang dauerhaft stumm.
            data = universe.get_all() if gefroren is None else gefroren.get(
                univ_num, universe.get_all())
            # Channel-Modifier zuerst (vor Grand-Master und Blackout)
            try:
                from src.core.engine.channel_modifier import get_modifier_manager
                data = get_modifier_manager().apply_to_universe(univ_num, data)
            except Exception as exc:
                # OUT-51: Scheitert der Modifier-Pass dauerhaft, gehen INVERSE,
                # Range-Lock und Kanaltausch verloren — das Licht bleibt an,
                # sieht aber falsch aus. Ohne Meldung ist das nicht von einer
                # falsch programmierten Szene zu unterscheiden.
                self._buche_fehler("Modifier", univ_num, exc)
            else:
                self._buche_erfolg("Modifier", univ_num)
            if blackout:
                # OUT-57: Blackout nullt ALLES ausser der Erhalten-Maske (Pan/Tilt/
                # Gobo/Prisma/Optik gepatchter Lampen mit echtem Dimmer) — sonst
                # fuhren Moving Heads bei jedem Blackout in die Grundstellung und
                # beim Loesen sichtbar zurueck. Invertiert, damit ungepatchte Roh-
                # Adressen, raw-/Fine-Kanaele und unbekannte Attribute sicher dunkel
                # werden. Der Grand-Master braucht hier nicht mehr zu laufen: seine
                # Adressen sind nie in der Erhalten-Maske (dort steht ohnehin 0).
                keep = keep_masken.get(univ_num)
                buf = bytearray(512)
                if keep:
                    for addr in keep:
                        if 1 <= addr <= len(data) and addr <= 512:
                            buf[addr - 1] = data[addr - 1]
                data = bytes(buf)
            elif gm < 0.999:
                mask = gm_masken.get(univ_num)
                if mask is None:
                    # Ungepatchtes/rohes Universum: kein Adresswissen -> global
                    # dimmen wie bisher (Roh-DMX-Setups behalten ihren GM).
                    data = bytes(min(255, int(b * gm + 0.5)) for b in data)
                else:
                    # Nur Intensitaets-/Farbadressen skalieren; Pan/Tilt/Gobo/
                    # Prism/Shutter bleiben unangetastet (sonst fahren Moving Heads
                    # bei GM<100% auf falsche Positionen — Audit B4).
                    buf = bytearray(data)
                    for addr in mask:
                        if 1 <= addr <= 512:
                            buf[addr - 1] = min(255, int(buf[addr - 1] * gm + 0.5))
                    data = bytes(buf)
            # VCB-11: gezielte Blackouts (VC-Tasten mit Ziel) NACH dem Grand-Master
            # — nur die Licht-Kanaele ihrer Ziel-Geraete auf 0, der Rest laeuft
            # weiter. Beim globalen Blackout ist ohnehin alles ausser der
            # Erhalten-Maske 0; die Ziel-Masken enthalten nie Erhalten-Adressen.
            # getattr: Tests bauen den Manager teils per __new__ ohne __init__.
            ziel_mask = ziel.get(univ_num) if ziel else None
            if ziel_mask and not blackout:
                buf = bytearray(data)
                n = len(buf)
                for addr in ziel_mask:
                    if addr <= n:
                        buf[addr - 1] = 0
                data = bytes(buf)
            # LAS-24/LAS-25: Laser-Aus-Werte NACH Blackout und Ziel-Blackout,
            # VOR dem NOT-AUS. Ein Laser ohne Dimmer/Farbe kennt keine
            # Zwischenstufe — Betriebsart/Shutter muessen auf ihren „aus“-Wert,
            # und der ist nicht immer 0 (``range_from`` eines „Laser off“-
            # Bereichs). Bedeutet DMX 0 an diesem Kanal „an/Auto“, wuerde ein
            # Blackout, der hier nur nullt, den Laser EINschalten. Deshalb:
            #   * globaler Blackout oder GM < Schwelle -> alle Aus-Werte;
            #   * Ziel-Blackout -> nur die Aus-Adressen, die der Ziel-Pass
            #     gerade genullt hat (also die Geraete dieses Ziels).
            # Laeuft NACH dem Channel-Modifier (ein INVERSE darf den Laser nicht
            # oeffnen); der NOT-AUS danach zwingt verriegelte Adressen trotzdem
            # auf Aus-Wert bzw. 0 — der gewinnt immer.
            aus = laser_aus_masken.get(univ_num)
            if aus:
                if blackout or gm < self.GM_LASER_AUS_SCHWELLE:
                    ziel_aus = aus
                elif ziel_mask:
                    ziel_aus = {a: w for a, w in aus.items() if a in ziel_mask}
                else:
                    ziel_aus = None
                if ziel_aus:
                    buf = bytearray(data)
                    n = len(buf)
                    for addr, wert in ziel_aus.items():
                        if 1 <= addr <= n:
                            buf[addr - 1] = wert
                    data = bytes(buf)
            # OUT-72: Aus-Werte nicht mehr gepatchter Laser — immer, nach allen
            # nullenden und skalierenden Paessen, vor dem NOT-AUS.
            verwaist = verwaist_masken.get(univ_num) if verwaist_masken else None
            if verwaist:
                buf = bytearray(data)
                n = len(buf)
                for addr, wert in verwaist.items():
                    if 1 <= addr <= n:
                        buf[addr - 1] = wert
                data = bytes(buf)
            # A3D-01: Laser-NOT-AUS als ALLERLETZTE Ebene — nach Channel-Modifier,
            # Grand-Master UND Blackout die verriegelten Laser-Adressen hart auf 0
            # zwingen. Der Modifier-Pass oben laeuft VOR diesem Schritt und wuerde
            # aus dem im Renderer erzwungenen 0 sonst wieder 255 (INVERSE) bzw.
            # range_min (Range-Lock) machen -> der DMX-Laser bliebe trotz NOT-AUS an.
            # Muss die letzte Transformation vor Anzeige/Senden sein (auch nach GM).
            estop_mask = self._laser_estop_mask.get(univ_num)
            if estop_start:
                # OUT-61: im Lade-Fenster Start- UND Live-Maske (Vereinigung).
                vorher = estop_start.get(univ_num)
                if vorher:
                    estop_mask = set(vorher) | set(estop_mask or ())
            if laser_start and self._laser_estop_aktiv:
                # OUT-61b: Latch erst WAEHREND des Ladens ausgeloest — der Plan ist
                # leer, die Live-Maske also auch. Die Laser-Adressen vom
                # Ladebeginn nullen; der eingefrorene Frame traegt deren Werte.
                vorher = laser_start.get(univ_num)
                if vorher:
                    estop_mask = set(vorher) | set(estop_mask or ())
            if estop_mask:
                # B1 (Review LAS-25): Adressen mit bekanntem Aus-Wert bekommen
                # DEN statt 0 — bei einem Laser mit 0 = „Auto run“ schaltete
                # ein NOT-AUS mit 0 ihn sonst EIN. Alle anderen Adressen: 0.
                # OUT-65: auch die klebrigen Aus-Werte seit dem Latch (Laser,
                # der inzwischen aus dem Patch gefallen ist); live gewinnt.
                kl = estop_aus.get(univ_num) if estop_aus else None
                aus_e = {**kl, **aus} if (kl and aus) else (kl or aus)
                buf = bytearray(data)
                for addr in estop_mask:
                    if 1 <= addr <= 512:
                        buf[addr - 1] = aus_e.get(addr, 0) if aus_e else 0
                data = bytes(buf)
            # ANZEIGE-Snapshot: exakt die Bytes, die gleich gesendet werden (POST
            # GM/Blackout/Channel-Modifier). GIL-atomare dict-Zuweisung mit
            # immutable ``bytes`` — keine Sperre noetig, Anzeige-Leser sehen immer
            # einen vollstaendigen Frame. NUR fuer die Anzeige, nie zurueckgeschrieben.
            if _nur_rechnen is not None:
                # OUT-71: nur das Bild ausrechnen, nichts senden und die Anzeige
                # nicht anfassen (fuer einen einzelnen Ausgang, der gleich geht).
                # VJ-1 (Pruefung): ein Bildschirm-Universum bekommt KEIN
                # Schlussbild — die Aufrufer (``_haengend_abbauen``) senden
                # jedes ausgerechnete Bild an ihre Geraete.
                if bild_sperre and univ_num in bild_sperre:
                    continue
                _nur_rechnen[univ_num] = data
                continue
            self._display_frame[univ_num] = data
            # Geraete-Zugriff unter Lock: verhindert, dass der UI-Thread ein
            # Geraet schliesst/austauscht, waehrend wir hier senden (Deadlock).
            with self._io_lock:
                enttec = self._enttec_outputs.get(univ_num)
                udmx = (getattr(self, "_udmx_outputs", None) or {}).get(univ_num)
                artnet = self._artnet_outputs.get(univ_num)
                sacn = self._sacn_outputs.get(univ_num)
                ddp = self._ddp_tabelle().get(univ_num)       # OUT-82
                # ★ VJ-1: Bildschirm-Universum -> auf KEINEM der fuenf Wege
                # senden, auch nicht im Schlussbild. Zentral HIER, weil die
                # Ausgangs-Konfiguration einer Show beim Laden Adapter auf
                # jedem Universum anlegen kann (Art-Net-Broadcast); die
                # Ablehnung in add_* ist nur die zweite Schicht. Der
                # Display-Frame oben ist schon gesetzt — daraus liest der
                # Bildschirm.
                if bild_sperre and univ_num in bild_sperre:
                    # VJ-1 (Pruefung b): haengt das Universum als TEIL an einem
                    # DDP-Strom mit weiteren Universen, geht der Strom fuer die
                    # anderen trotzdem hinaus — dieser Teil traegt dann Nullen
                    # statt des alten Inhalts. Faellig wird der Strom dadurch
                    # nicht (besteht er nur aus Bildschirm-Teilen, geht nichts).
                    if ddp is not None and len(
                            getattr(ddp.strom, "_teile", None) or ()) > 1:
                        try:
                            ddp.send_dmx(bytes(len(data)))
                        except Exception as exc:
                            self._buche_fehler("DDP", univ_num, exc)
                    enttec = udmx = artnet = sacn = ddp = None
                # OUT-03: konfigurierte externe Universe-Nummer (falls gesetzt),
                # sonst abwaertskompatibler Default (Art-Net num-1, sACN num).
                ext = self._out_universe.get(univ_num)
                # OUT-64: Laser-NOT-AUS je AUSGABEWEG — auch ein umgeroutetes
                # Universum sendet auf dem Weg des Lasers dessen Adressen mit
                # ihrem Aus-Wert (LAS-25; unbekannt -> 0). Laeuft NACH allen
                # Paessen oben, also auch nach dem NOT-AUS des Universums —
                # darum MUSS hier derselbe Aus-Wert stehen, nie pauschal 0.
                wege = getattr(self, "_laser_estop_wege", None)
                # OUT-51: Die drei Sendeaufrufe fangen weiterhin ALLES — eine
                # Exception darf den Output-Thread nie beenden, sonst steht die
                # ganze Ausgabe. Neu ist nur, dass der Fehler jetzt gezaehlt und
                # bei anhaltendem Ausfall gemeldet wird, statt spurlos zu sein.
                # OUT-75: je Weg festhalten, was wirklich hinausgeht (Anzeige).
                gesendet = []
                if enttec is not None:
                    try:
                        bild = self._weg_nullen(
                            data, self._werte_fuer(wege, self._wege_enttec(enttec)))
                        gesendet.append(
                            ("Enttec", str(getattr(enttec, "port", "") or ""), bild))
                        enttec.send_dmx(bild)
                    except Exception as exc:
                        self._buche_fehler("Enttec", univ_num, exc)
                    else:
                        self._buche_erfolg("Enttec", univ_num)
                if udmx is not None:
                    # OUT-68: gleiche Stelle, gleiche Reihenfolge wie Enttec —
                    # ``data`` hat Blackout, Grand Master, Ziel-Blackout,
                    # Laser-Aus-Werte und NOT-AUS bereits hinter sich; der
                    # Treiber bekommt das fertige Bild und veraendert es nicht.
                    try:
                        bild = self._weg_nullen(
                            data, wege.get(self._weg_udmx()) if wege else None)
                        gesendet.append(
                            ("uDMX", str(getattr(udmx, "port", "") or ""), bild))
                        udmx.send_dmx(bild)
                    except Exception as exc:
                        self._buche_fehler("uDMX", univ_num, exc)
                    else:
                        self._buche_erfolg("uDMX", univ_num)
                if artnet is not None:
                    try:
                        bild = self._weg_nullen(data, wege.get(self._weg_netz(
                            "artnet", univ_num, ext)) if wege else None)
                        gesendet.append(
                            ("Art-Net", str(getattr(artnet, "target_ip", "") or ""), bild))
                        artnet.send_dmx(ext if ext is not None else univ_num - 1, bild)
                    except Exception as exc:
                        self._buche_fehler("Art-Net", univ_num, exc)
                    else:
                        self._buche_erfolg("Art-Net", univ_num)
                if sacn is not None:
                    try:
                        bild = self._weg_nullen(data, wege.get(self._weg_netz(
                            "sacn", univ_num, ext)) if wege else None)
                        gesendet.append(
                            ("sACN", str(getattr(sacn, "_target_ip", "") or ""), bild))
                        sacn.send_dmx(ext if ext is not None else univ_num, bild)
                    except Exception as exc:
                        self._buche_fehler("sACN", univ_num, exc)
                    else:
                        self._buche_erfolg("sACN", univ_num)
                if ddp is not None:
                    # OUT-82: nur in den Strom legen — gesendet wird nach der
                    # Schleife EINMAL je Ziel, Push im letzten Paket.
                    try:
                        bild = self._weg_nullen(data, wege.get(
                            self._weg_ddp(ddp)) if wege else None)
                        gesendet.append(("DDP", str(ddp.target_ip), bild))
                        ddp.send_dmx(bild)
                        ddp_faellig[id(ddp.strom)] = (ddp.strom, univ_num)
                    except Exception as exc:
                        self._buche_fehler("DDP", univ_num, exc)
                merk = getattr(self, "_weg_gesendet", None)
                if merk is None:                 # Manager per __new__ gebaut
                    merk = self._weg_gesendet = {}
                merk[univ_num] = tuple(gesendet)
        # OUT-82: jeder DDP-Strom geht als EIN Bild hinaus (alle Universen
        # derselben Ziel-IP, Push im letzten Paket).
        for strom, univ_num in ddp_faellig.values():
            try:
                with self._io_lock:
                    strom.senden()
            except Exception as exc:
                self._buche_fehler("DDP", univ_num, exc)
            else:
                self._buche_erfolg("DDP", univ_num)
