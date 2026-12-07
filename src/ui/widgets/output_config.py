"""Output-Konfigurations-Dialog (Enttec / uDMX / Art-Net / sACN / Universe-Manager)."""
from __future__ import annotations
import json
import os
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QPushButton, QGroupBox, QFormLayout, QCheckBox, QLineEdit,
    QSpinBox, QTabWidget, QWidget, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QMessageBox,
)
from PySide6.QtCore import Qt, QTimer
import serial.tools.list_ports
from src.core.dmx import adapter_zeilen
from src.core.dmx.enttec_pro import diagnose_port as _diagnose_enttec_port
from src.core.app_state import get_state
from src.core.paths import user_data_file
from src.core.dmx.enttec_pro import EnttecPro, ENTTEC_VID, ENTTEC_PID
from src.core.dmx import anschluss_auswahl
from src.core.dmx import enttec_konfig

# ⚠️ Umlenkbar — und das ist keine Test-Bequemlichkeit, sondern Datenschutz.
#
# Der Pfad war bis XPLAT-44 RELATIV zum Arbeitsverzeichnis (heute: App-
# Datenordner, `paths.user_data_file`), und `_persist_output` schreibt
# ihn bei jedem „Übernehmen"/„Verbinden" neu. Wer die Suite im Repo-Ordner
# fährt — also der Normalfall —, schrieb damit in **genau die Datei, ohne die
# kein DMX rausgeht**: gemessen legte `tests/test_output_config_lifecycle.py`
# eine vollständige 5-Zeilen-Konfiguration an (Enttec `COM_FAKE`, zwei
# Art-Net-Broadcasts, zwei sACN). Auf einem Rechner, wo der Arbeitsbaum
# zugleich der Betriebsordner ist, ersetzt ein Testlauf so die echte
# Ausgangs-Konfiguration durch eine erfundene — ohne Meldung, und `git status`
# schweigt, weil `data/*.json` gitignored ist.
#
# Die Umlenkung folgt demselben Muster wie `LIGHTOS_SHOW_DB` /
# `LIGHTOS_FIXTURE_DB` / `LIGHTOS_CRASH_LOG` (s. `tests/conftest.py`): Default
# unverändert, im Test ein Wegwerf-Pfad. Der Wächter dazu ist
# `tests/test_universes_json_isolation.py`.
_UNIV_CONFIG_PATH = user_data_file("universes.json")

# A3D-33: gueltiger interner Universe-Bereich — identisch zu den 1..32-Spinboxen der
# Tabs und der 32-Zeilen-Grenze in _univ_add. Die freie '#'-Spalte des Universe-Tables
# hatte KEINEN Range-Guard -> -1/70000 landeten in universes.json und liessen
# apply_output_config Art-Net werfen bzw. sACN still auf ein falsches Universum wrappen.
_UNIVERSE_MIN, _UNIVERSE_MAX = 1, 32

#: OUT-85: Statustext, wenn „Übernehmen“ wegen ungespeicherter Universen-
#: Aenderungen abgebrochen wurde („Zurück“ in der Rueckfrage).
_UNIV_ABGEBROCHEN = ("Nicht übernommen — erst die Änderungen im Reiter "
                     "„Universen“ speichern oder verwerfen")

#: OUT-85: Ausgabetypen, deren Spalte „Patch“ eine Ziel-IP ist (leer erlaubt:
#: Art-Net = Broadcast, sACN = Multicast, DDP = kein Ausgang).
_IP_TYPEN = ("ArtNet", "sACN", "DDP")

# NET-13: gueltiger Bereich der EXTERNEN Universe-Nummer (`out_universe`) — je
# AUSGABETYP verschieden, deshalb eine Tabelle und keine einzelne Konstante.
#
# ⚠️ Das Backlog-Item verlangte pauschal „1..63999 abweisen". Das ist NUR die
# sACN-Grenze. `out_universe` gilt fuer Art-Net UND sACN
# (`output_manager._set_out_universe`), und Art-Net traegt die Port-Address in
# 15 Bit — 0..32767, ab Werk 0-basiert (`_send_all`: Art-Net num-1, sACN num).
# Ein pauschales 1..63999 liesse fuer eine Art-Net-Zeile 40000 durch: gemessen
# an `artnet._build_artdmx` steht dann 40000 im 16-Bit-Feld, und der Empfaenger
# liest die unteren 15 Bit = Port-Address **7232** — ein anderes Rig.
#
# ★ Die Zahlen sind NICHT neu erfunden, sondern genau die der Spinboxen im
# selben Dialog; jene setzen ihre Range unten aus DIESER Tabelle
# (`_spin_artnet_start_univ` = externe Art-Net-Nummer, `_spin_sacn_in_univ` =
# sACN-Universum). Eine Frage, eine Stelle — sonst driftet die Tabellenspalte
# gegen die Eingabefelder daneben.
#
# ⚠️ `_spin_artnet_in_univ` (Art-Net INPUT) steht bewusst NICHT hier: es laeuft
# heute ab 1, nicht ab 0. Es hier anzuschliessen wuerde seine Untergrenze
# nebenbei verschieben — eine andere Frage (was hoere ich AB?) und eine eigene
# Entscheidung, die nicht in diesen Guard gehoert.
_EXT_UNIVERSE_BEREICHE: dict[str, tuple[int, int]] = {
    "ArtNet": (0, 32767),    # Art-Net Port-Address, 15 bit
    "sACN": (1, 63999),      # E1.31, 64000..65535 sind reserviert
    # OUT-82: bei DDP steht in der Spalte der BYTE-OFFSET im DDP-Strom
    # (32 Bit laut Spezifikation; praktisch begrenzt durch die LED-Zahl).
    "DDP": (0, 2_000_000),
}


def _ext_universe_bereich(typ) -> tuple[int, int] | None:
    """NET-13: welcher Bereich gilt fuer die externe Universe-Nummer dieses Typs?

    ``None`` = dieser Ausgabetyp hat **gar keine** externe Universe-Nummer
    (``Enttec`` sendet ohne Universum, ``Disabled``/leer sendet nicht) — das ist
    ausdruecklich etwas anderes als „Bereich unbekannt": der Aufrufer darf einen
    dort eingetragenen Wert dann weder klemmen noch melden, s. `_coerce_ext_universe`.
    """
    return _EXT_UNIVERSE_BEREICHE.get((typ or "").strip())


#: Ausgabetypen der Universen-Tabelle — genau die Texte, die in
#: ``universes.json`` stehen und die ``apply_output_config`` vergleicht.
#: OUT-68: ``uDMX`` ergaenzt; alle anderen unveraendert an ihrer Stelle.
#: OUT-82: ``DDP`` (z. B. WLED) hinten angehaengt.
AUSGABE_TYPEN = ("Disabled", "Enttec", "uDMX", "sACN", "ArtNet", "DDP")

#: UI-100: ANZEIGE-Texte der Ausgabetypen. Gespeichert und verglichen wird
#: weiter der Wert aus ``AUSGABE_TYPEN`` (steht als ``userData`` im Combo);
#: nur „Disabled“ bekommt einen deutschen Text, die anderen sind Eigennamen.
AUSGABE_TYP_TEXTE = {"Disabled": "Aus", "DDP": "DDP (WLED)"}


def ausgabe_typ_text(typ: str) -> str:
    """UI-100: Anzeige-Text eines Ausgabetyps (``"Disabled"`` -> ``"Aus"``)."""
    return AUSGABE_TYP_TEXTE.get(typ, typ)


def ausgabe_typ_wert(combo) -> str:
    """UI-100: gespeicherter Wert (``AUSGABE_TYPEN``) des Typ-Combos einer Zeile —
    NIE ``currentText()``, das ist seit UI-100 nur noch der Anzeige-Text."""
    wert = combo.currentData()
    return str(wert) if wert else combo.currentText()


def _ausgabe_typ_combo(wert: str = "Disabled"):
    """UI-100: Typ-Combo der Universen-Tabelle — Anzeige deutsch, Daten = Wert
    aus ``universes.json``. Ein unbekannter Wert faellt wie bisher (nicht
    editierbares Combo, ``setCurrentText`` ohne Treffer) auf den ersten Eintrag."""
    combo = QComboBox()
    for opt in AUSGABE_TYPEN:
        combo.addItem(ausgabe_typ_text(opt), opt)
    i = combo.findData(str(wert or "").strip())
    if i >= 0:
        combo.setCurrentIndex(i)
    return combo


def _port_kennzeichnung(p) -> str:
    """OUT-70: Zusatz in der Portliste — „[Enttec DMX USB Pro]“ nur, wenn sich
    das Geraet so ausweist; sonst „[FTDI-Adapter, Typ unklar]“. Die Regel
    steht in :func:`anschluss_auswahl.kennzeichnung` (dieselbe Liste)."""
    text = anschluss_auswahl.kennzeichnung(p)
    return f"  [{text}]" if text else ""


def _udmx_suchen() -> dict:
    """OUT-68: uDMX-Adapter aufzaehlen — laeuft in einem HILFS-THREAD.

    Das Aufzaehlen liest USB-Beschreibungen (mit Zeitlimit) und gehoert deshalb
    nicht in den UI-Thread. Zurueck kommen nur einfache Daten, kein
    Geraete-Objekt: ``{"geraete": [(beschriftung, schluessel)], "unklar": n,
    "code": G_*, "text": str, "treiber": [...]}``.

    OUT-76: ``treiber`` = was WINDOWS ueber die angesteckten bekannten Adapter
    sagt (``udmx_treiber_text.befund_daten``; leer ausserhalb von Windows).
    Die Frage braucht kein pyusb und oeffnet kein Geraet — ein Adapter ohne
    Treiber wird so auch dann gefunden und erklaert, wenn die Suche ueber
    pyusb gar nicht moeglich ist.
    """
    from src.core.dmx import udmx
    from src.core.dmx.udmx_treiber_text import befund_daten
    try:
        befunde = udmx.windows_treiber()
    except Exception:                                    # noqa: BLE001
        befunde = None
    treiber = [befund_daten(b) for b in befunde or []]
    try:
        geraete = udmx.liste_geraete(treiber=befunde)
    except udmx.UdmxFehler as e:
        return {"geraete": [], "unklar": 0, "code": e.code, "text": str(e),
                "treiber": treiber}
    except Exception as e:                               # noqa: BLE001
        return {"geraete": [], "unklar": 0, "code": udmx.G_ANTWORTET_NICHT,
                "text": f"Adapter-Suche gescheitert: {type(e).__name__}: {e}",
                "treiber": treiber}
    return {"geraete": [(g.beschriftung(), g.schluessel)
                        for g in geraete if g.bestaetigt],
            "unklar": sum(1 for g in geraete if not g.bestaetigt),
            "code": udmx.G_OK, "text": "", "treiber": treiber}


def _list_ifaces() -> list:
    """NET-04: NICs fuer die Auswahl — Fehler kosten hoechstens die Liste."""
    try:
        from src.core.dmx.output_iface import list_output_interfaces
        return list_output_interfaces()
    except Exception:
        return []


def _iface_pref() -> str:
    try:
        from src.ui.views.programmer_view import _load_prefs
        return (_load_prefs().get("output_iface_ip") or "").strip()
    except Exception:
        return ""


def _effektives_ziel(typ: str, patch: str, extern: int | None = None) -> str:
    """Wohin geht diese Zeile WIRKLICH? — so, wie ``apply_output_config`` es aufloest.

    Der rohe ``patch``-Text taugt nicht als Schluessel: ``apply_output_config``
    (``app_state.py``) setzt fuer Art-Net ``patch or "255.255.255.255"`` und fuer
    sACN ``patch or None`` (= Multicast). Ein leeres Feld und die ausgeschriebene
    Broadcast-Adresse sind also DASSELBE Ziel — verglichen man die Rohtexte,
    blieben genau diese beiden unentdeckt.

    ⚠️ **Bei sACN reicht ein Platzhalter fuer „Multicast" NICHT** (CDX-47, Codex
    zu PR #574). Die erste Fassung setzte hier ``"<Multicast>"`` — ein fester
    Text fuer eine Adresse, die in Wahrheit **vom Universum abhaengt**:
    ``SACNSender._dest()`` rechnet ``239.255.<hi>.<lo>``. Eine leere Zeile auf
    Universum 3 geht damit auf ``239.255.0.3``, und eine Zeile, die genau das
    ausschreibt, auf dieselbe Adresse — der Platzhalter verglich aber
    ``"<Multicast>"`` gegen ``"239.255.0.3"`` und meldete nichts.

    *Das ist exakt die Fehlerklasse, gegen die diese Funktion gebaut wurde,
    eine Ebene tiefer:* der Default wurde nicht ausgerechnet, sondern benannt.
    Ein Name kann nicht kollidieren, eine Adresse schon. Schlimmer noch, ein
    Test hielt die falsche Aussage ausdruecklich fest
    (``test_sacn_leer_ist_multicast_und_nicht_gleich_einer_unicast_ip``) — die
    Behauptung stand damit im Code UND im Gate.
    """
    if typ == "ArtNet":
        return patch or "255.255.255.255"
    if typ == "sACN":
        if patch:
            return patch
        # Multicast-Ziel ausrechnen statt benennen — dieselbe Formel wie
        # SACNSender._dest(). Ohne bekanntes Universum bleibt nur ein
        # Platzhalter; er kollidiert dann nur mit seinesgleichen.
        if extern is None:
            return "<Multicast ohne Universum>"
        return f"239.255.{(extern >> 8) & 0xFF}.{extern & 0xFF}"
    return patch                      # Enttec: der Port selbst ist das Ziel


def _effektives_universum(typ: str, num: int, extern) -> int | None:
    """Welche externe Universe-Nummer geht raus? — Defaults je Protokoll.

    ⚠️ **Die Defaults sind NICHT gleich**, und genau daran ist die erste Fassung
    gescheitert: sie rechnete fuer alle Typen ``num - 1``. ``_send_all``
    (``output_manager.py``) macht aber

        artnet.send_dmx(ext if ext is not None else univ_num - 1, data)
        sacn.send_dmx(  ext if ext is not None else univ_num,     data)

    — Art-Net zaehlt ab 0, sACN ab 1. Folge der falschen Annahme: sACN-Zeile 1
    ohne Angabe (geht real auf 1) und sACN-Zeile 2 mit ausdruecklicher 1 (geht
    real auf 1) bekamen die Schluessel 0 und 1 — **eine echte Kollision ohne
    Warnung**. Und umgekehrt lieferte sACN-Zeile 2 ohne Angabe (real 2) mit
    Zeile 3 auf ausdruecklich 1 (real 1) beide Male den Schluessel 1 — ein
    **Fehlalarm**. Der Dialog meldete also mal nichts, mal das Falsche.

    ``None`` fuer Enttec: dort gibt es gar keine externe Nummer
    (``enttec.send_dmx(data)`` ohne Universum). Zwei Zeilen auf demselben Port
    kollidieren deshalb IMMER — ihre internen Nummern sind dafuer bedeutungslos.
    """
    if typ in ("Enttec", "uDMX"):     # OUT-68: uDMX sendet wie Enttec ohne Nummer
        return None
    if extern is not None:
        return int(extern)
    return num if typ == "sACN" else num - 1


def _doppelte_ziele(rows: list[dict]) -> list[tuple[str, str]]:
    """OUT-07: findet Universen, die auf dasselbe Ziel senden.

    Zwei Zeilen kollidieren, wenn sie denselben **Adaptertyp**, dasselbe
    **effektive Ziel** (Port bzw. IP nach Default-Aufloesung) und dieselbe
    **effektive externe Universe-Nummer** haben — beides so gerechnet, wie der
    Sende-Pfad es tut, nicht wie das Eingabefeld es zeigt (s.
    ``_effektives_ziel`` / ``_effektives_universum``).

    **Warum nur melden und nicht korrigieren:** welches der beiden Universen
    gemeint war, weiss nur der Bediener. Automatisch umzunummerieren hiesse zu
    raten — und im schlechtesten Fall schaltet man damit das falsche Rig dunkel.
    Reine Diagnose also, dieselbe Haltung wie bei `enttec_pro.diagnose_port()`.

    Rueckgabe: je Kollision ein Paar (Zeilenliste, Beschreibung) — leer, wenn
    alles eindeutig ist.
    """
    gesehen: dict[tuple, list[int]] = {}
    for i, e in enumerate(rows, start=1):
        typ = (e.get("output") or "Disabled").strip()
        if typ in ("", "Disabled"):
            continue                       # abgeschaltet kollidiert mit nichts
        # Reihenfolge: erst das Universum, dann das Ziel — bei sACN haengt die
        # Multicast-Adresse vom Universum ab (s. `_effektives_ziel`).
        extern = _effektives_universum(
            typ, int(e.get("num", 1)), e.get("out_universe"))
        ziel = _effektives_ziel(typ, (e.get("patch") or "").strip(), extern)
        gesehen.setdefault((typ, ziel, extern), []).append(i)

    treffer = []
    for (typ, ziel, extern), zeilen in gesehen.items():
        if len(zeilen) < 2:
            continue
        wohin = ziel or "Standard-Ziel"
        # Enttec hat keine externe Nummer — sie in der Meldung zu erfinden waere
        # irrefuehrend ("externes Universum None" erst recht).
        was = (f"{typ} → {wohin}" if extern is None
               else f"{typ} → {wohin}, externes Universum {extern}")
        treffer.append((", ".join(f"Zeile {z}" for z in zeilen), was))
    return treffer


def _coerce_universe_num(text, fallback: int) -> tuple[int, bool]:
    """Universe-Nummer aus einem freien Tabellenfeld robust in den gueltigen
    Bereich [``_UNIVERSE_MIN``..``_UNIVERSE_MAX``] zwingen.

    Rueckgabe ``(nummer, angepasst?)``:
    - Nicht parsebar (leer/Muell) -> ``(fallback, False)``: unveraendertes Verhalten,
      der Aufrufer setzt still den Zeilen-Default (Zeilenindex+1).
    - Parsebar aber ausserhalb -> auf die naechste Grenze geklemmt, ``angepasst=True``.
    - Innerhalb -> ``(nummer, False)``.
    """
    try:
        n = int(str(text).strip())
    except (ValueError, TypeError, AttributeError):
        return fallback, False
    clamped = max(_UNIVERSE_MIN, min(_UNIVERSE_MAX, n))
    return clamped, clamped != n


def _coerce_ext_universe(text, typ) -> tuple[int | None, bool]:
    """NET-13: externe Universe-Nummer aus dem freien Feld in den Bereich zwingen,
    der zum in DERSELBEN ZEILE gewaehlten Ausgabetyp gehoert.

    Rueckgabe ``(wert, angepasst?)``:
    - Nicht parsebar (leer/Muell) -> ``(None, False)``: der Aufrufer laesst das
      Feld weg = abwaertskompatibler Default. Unveraendertes Verhalten, und
      bewusst ohne Meldung — genau wie `_coerce_universe_num` fuer ein leeres
      Feld schweigt.
    - Typ ohne externes Universum (Enttec/Disabled) -> ``(n, False)``: **wird
      durchgereicht, nicht geloescht**. Zu diesem Typ gibt es keinen Bereich,
      an dem man messen koennte, und der Wert wirkt nirgends: `add_enttec`
      nimmt gar kein ``out_universe``, eine ``Disabled``-Zeile bekommt ueberhaupt
      keinen Adapter (`apply_output_config`). Eine getippte Nummer stillschweigend
      zu entfernen, weil die Zeile gerade abgeschaltet ist, waere teurer als sie
      stehen zu lassen — beim Zurueckschalten auf sACN greift der Guard, und zwar
      auf JEDEM Weg: ``_persist_output`` misst die Zeile beim Schreiben gegen den
      Typ, den sie DANN hat (s. dort). ⚠️ Ein erster Entwurf hat das nur fuer den
      Universe-Manager behauptet; der Skeptiker hat gemessen, dass der sACN-Tab
      („Uebernehmen") dieselbe Datei ohne Guard schrieb.
    - Ausserhalb -> auf die naechste Grenze geklemmt, ``angepasst=True``.
    - Innerhalb -> ``(n, False)``.

    Geklemmt statt verworfen, und das ist dieselbe Haltung wie in der
    '#'-Spalte nebenan (A3D-33): der Bediener sieht in Meldung UND Zelle, was
    stattdessen gilt. Ein verworfener Wert fiele auf den stillen Default zurueck
    (Art-Net num-1, sACN num) — auch ein anderes Universum, aber eines, das
    nirgends geschrieben steht.
    """
    try:
        n = int(str(text).strip())
    except (ValueError, TypeError, AttributeError):
        return None, False
    bereich = _ext_universe_bereich(typ)
    if bereich is None:
        return n, False
    lo, hi = bereich
    clamped = max(lo, min(hi, n))
    return clamped, clamped != n


def _load_universe_config() -> list[dict]:
    if not os.path.exists(_UNIV_CONFIG_PATH):
        return []
    try:
        with open(_UNIV_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save_universe_config(rows: list[dict]) -> bool:
    """Schreibt ``universes.json``. ``True`` = geschrieben, ``False`` = nicht.

    QA-50: Der Rueckgabewert ist der ganze Punkt. Vorher verschwand ein
    Schreibfehler in einem ``print``, und der Dialog meldete anschliessend
    „Gespeichert" — bei vollem Datentraeger, fehlenden Rechten oder einem
    schreibgeschuetzten Ordner also eine Erfolgsmeldung fuer etwas, das nie
    passiert ist. Beim naechsten Start stand dann die alte Konfiguration da
    und niemand wusste, warum.

    Vorbild ist ``channel_groups_view.py``, das schon so gebaut ist: bool
    zurueckgeben, der Aufrufer prueft und meldet.
    """
    # OUT-80: atomar (Hilfsdatei + os.replace) und unter derselben Sperre wie
    # der Hintergrund-Speicher der gelernten Enttec-Seriennummern.
    if enttec_konfig.atomar_schreiben(_UNIV_CONFIG_PATH, rows):
        return True
    print("[output_config] save universes error: nicht geschrieben")
    return False


def _kurz(seriennr) -> str:
    """OUT-80: Seriennummer fuer die Anzeige gekuerzt wie im Diagnosepaket
    (OUT-77) — genug, um zwei Dongles auseinanderzuhalten."""
    from src.core.diagnose_log import kuerze_seriennummer
    return kuerze_seriennummer(str(seriennr or ""))


def _gleicher_port(a, b) -> bool:
    """OUT-80: derselbe Anschluss — Gross-/Kleinschreibung eines Windows-Namens
    (``com3``/``COM3``) gleichgesetzt. OUT-81: unter Linux/macOS auch ein
    Symlink (``/dev/serial/by-id/…``) und das ``ttyUSB…``, auf das er zeigt —
    der Dialog bietet beide Namen an."""
    a, b = str(a or "").strip(), str(b or "").strip()
    if not a or not b:
        return False
    if a.upper().startswith("COM") and b.upper().startswith("COM"):
        return a.upper() == b.upper()
    if a == b:
        return True
    if os.name != "nt" and a.startswith("/") and b.startswith("/"):
        try:
            return os.path.realpath(a) == os.path.realpath(b)
        except (OSError, ValueError):
            return False
    return False


def _laufende_seriennr(om, univ) -> str | None:
    f = getattr(om, "enttec_seriennr", None)
    if not callable(f):
        return None
    try:
        return f(int(univ)) or None
    except Exception:
        return None


def _enttec_seriennr_fuer(univ: int, port: str, om=None) -> str | None:
    """OUT-80: die Seriennummer, mit der „Verbinden“ den Enttec von ``univ``
    an ``port`` anlegt (``None`` = keine).

    * Gleicher Anschluss wie in der Zeile von ``univ``: deren Nummer
      (``""`` = bewusst vergessen -> keine; fehlt sie, die des laufenden
      Geraets).
    * Anderer Anschluss (Gegenpruefung): der Bediener hat ausdruecklich einen
      anderen Port gewaehlt — die alte Nummer gilt NICHT mehr, sonst sendete
      das Universum still weiter auf dem alten Dongle. Gemeint ist der Dongle
      dieses Ports: die Nummer einer ANDEREN Enttec-Zeile mit diesem
      Anschluss (der Adapter zieht um, OUT-74; sonst deren laufende), oder
      keine — dann lernt das Universum den Dongle an ``port``.
    """
    rows = [r for r in _load_universe_config() if isinstance(r, dict)]

    def _num(r):
        try:
            return int(r.get("num", -1))
        except (TypeError, ValueError):
            return None

    eigene = next((r for r in rows if _num(r) == int(univ)), None)
    if (eigene is not None
            and str(eigene.get("output") or "").strip() == "Enttec"
            and _gleicher_port(eigene.get("patch"), port)):
        sn = enttec_konfig.aus_zeile(eigene)
        if sn is not None:
            return sn or None
        return _laufende_seriennr(om, univ)
    for r in rows:
        if (r is not eigene and str(r.get("output") or "").strip() == "Enttec"
                and _gleicher_port(r.get("patch"), port)):
            sn = enttec_konfig.aus_zeile(r)
            if sn is not None:
                return sn or None
            return _laufende_seriennr(om, _num(r))
    return None


def _gespeicherte_ausgabe_zeile(typ: str) -> dict | None:
    """OUT-50: die gespeicherte ``universes.json``-Zeile fuer einen Ausgabetyp
    (``"Enttec"`` / ``"ArtNet"`` / ``"sACN"``) — oder ``None``.

    Der **gemeinsame Ladepfad** aller drei Tabs. Bis OUT-50 gab es ihn nur fuer
    das Enttec-Universum (OUT-ENTTECUNIV); Art-Net, sACN und der COM-Port lasen
    ihren gespeicherten Wert nie und starteten jedes Mal auf dem Widget-Default.

    **Mehrere Zeilen -> die KLEINSTE Universumsnummer gewinnt** — willkuerlich,
    aber vorhersehbar. Bei Enttec ist mehr als eine Zeile ohnehin schon ein
    Konfigurationsfehler (ein Enttec Pro hat einen Ausgang). Bei Art-Net/sACN
    ist es dagegen ein voellig normales Mehr-Universen-Setup: der Tab kann nur
    EINES zeigen, und dann ist die kleinste Nummer die harmloseste Wahl. Wer
    mehrere Universen pflegt, tut das im Universen-Tab — der zeigt alle.

    ``num`` ausserhalb [1..32] und unparsbare Zeilen werden uebergangen: eine
    kaputte Zeile darf den Dialog nicht aufhalten.

    Der Typ-Vergleich ist bewusst **exakt und case-sensitiv** — genau wie in
    ``AppState.apply_output_config``. Beide muessen dieselbe Zeile meinen, sonst
    zeigt der Dialog etwas anderes an, als die App tatsaechlich eingerichtet hat.
    """
    treffer: list[tuple[int, dict]] = []
    for r in _load_universe_config():
        if not isinstance(r, dict):
            continue
        try:
            if (r.get("output") or "").strip() != typ:
                continue
            num = int(r.get("num", 0))
        except (TypeError, ValueError, AttributeError):
            continue
        if _UNIVERSE_MIN <= num <= _UNIVERSE_MAX:
            treffer.append((num, r))
    if not treffer:
        return None
    return min(treffer, key=lambda t: t[0])[1]


def _patch_text(zeile: dict) -> str:
    """Das ``patch``-Feld einer Zeile als getrimmter Text.

    ``universes.json`` ist eine von Hand editierbare Datei. Steht dort etwas
    anderes als ein String (``"patch": 3``), wuerde ``.strip()`` mit einem
    ``AttributeError`` aus dem Konstruktor fliegen — und der Ausgabe-Dialog
    liesse sich **gar nicht mehr oeffnen**, also ausgerechnet das Werkzeug,
    mit dem man den Fehler beheben wuerde. Eine kaputte Zeile darf hoechstens
    ihren eigenen Wert kosten.
    """
    wert = zeile.get("patch")
    return "" if wert is None else str(wert).strip()


def _gespeichertes_enttec_universum(vorgabe: int = 1) -> int:
    """Universumsnummer der gespeicherten Enttec-Zeile (OUT-ENTTECUNIV).

    Liefert die Nummer des Universums, das zuletzt auf Enttec stand. Gibt es
    mehrere, gewinnt die KLEINSTE — willkuerlich, aber vorhersehbar; ein Enttec
    Pro hat ohnehin nur einen Ausgang, mehrere Zeilen sind bereits ein
    Konfigurationsfehler.

    Ohne gespeicherte Enttec-Zeile bleibt es bei ``vorgabe`` (1) — das ist der
    Zustand einer frischen Installation und dort auch richtig.
    """
    zeile = _gespeicherte_ausgabe_zeile("Enttec")
    if zeile is None:
        return int(vorgabe)
    return int(zeile.get("num", vorgabe))


def _gespeicherter_enttec_port() -> str:
    """OUT-50 (a): der zuletzt benutzte COM-Port der Enttec-Zeile — oder ``""``.

    Die zweite Haelfte von HW-5c: ``_refresh_ports`` fuellte die Liste, waehlte
    aber nie den gespeicherten Port vor. „Verbinden" nahm damit den **ersten
    Port der Liste** — auf einem Rechner mit mehreren FTDI-Geraeten also ein
    beliebiges anderes — und schrieb ihn ueber ``_persist_output`` auch noch
    nach ``universes.json`` zurueck. Genau dasselbe Muster wie beim Universum.
    """
    zeile = _gespeicherte_ausgabe_zeile("Enttec")
    return _patch_text(zeile) if zeile else ""


_UNSET = object()   # A3D-15: "Argument nicht uebergeben" vs. explizit None unterscheiden.


def _ext_zeile_pruefen(r: dict) -> bool:
    """NET-13: zwingt ``r["out_universe"]`` in den Bereich des Typs von ``r``.

    Arbeitet auf der ZEILE, nicht auf einer Eingabe — deshalb greift sie auch
    dann, wenn nur der TYP wechselt und die Nummer unberuehrt bleibt. Liefert
    ``True``, wenn etwas geklemmt wurde.

    Ohne externes Universum (Enttec/Disabled) passiert nichts: dort gibt es
    keinen Bereich zum Messen, und der Wert wirkt nirgends. Er bleibt stehen,
    bis die Zeile wieder einen Typ bekommt, der ihn benutzt.
    """
    if "out_universe" not in r:
        return False
    wert, angepasst = _coerce_ext_universe(r.get("out_universe"), r.get("output"))
    if wert is None:
        r.pop("out_universe", None)
        return False
    r["out_universe"] = wert
    return angepasst


def _persist_output(num: int, output: str, patch: str, out_universe=_UNSET,
                    abgeraeumt: list | None = None,
                    enttec_seriennr=_UNSET) -> bool:
    """Lesen-Aendern-Schreiben von ``universes.json`` unter
    ``enttec_konfig.DATEI_LOCK`` (OUT-80, Gegenpruefung 2) — sonst konnte der
    Hintergrund-Speicher der gelernten Seriennummern dazwischen schreiben und
    wurde mit dem alten Stand ueberschrieben. Beschreibung s.
    :func:`_persist_output_ungesperrt`."""
    with enttec_konfig.DATEI_LOCK:
        return _persist_output_ungesperrt(
            num, output, patch, out_universe=out_universe,
            abgeraeumt=abgeraeumt, enttec_seriennr=enttec_seriennr)


def _persist_output_ungesperrt(num: int, output: str, patch: str,
                               out_universe=_UNSET,
                               abgeraeumt: list | None = None,
                               enttec_seriennr=_UNSET) -> bool:
    """Schreibt/aktualisiert eine Zeile in universes.json, damit eine zur
    Laufzeit hergestellte Ausgabe-Verbindung beim naechsten Start automatisch
    wieder eingerichtet wird (apply_output_config). Ohne das war jede Verbindung
    nach einem Neustart weg -> 'es kommt kein Output'.

    A3D-15: ``out_universe`` = externe Art-Net-/sACN-Universe-Nummer.
    - ``_UNSET`` (Default) = das Feld NICHT anfassen. Wichtig: Enttec-/sACN-
      „Übernehmen" rufen ohne Wert und duerfen eine per Universe-Tabelle (OUT-03)
      gesetzte externe Universe NICHT loeschen (Review-Fund: sonst stiller
      Datenverlust + falscher Output ueber Neustarts).
    - ``None`` = explizit entfernen (Art-Net-Default univ-1, leer = Default wie die
      Tabellen-Spalte).
    - Wert = setzen. So ueberlebt die im Art-Net-Tab gewaehlte externe Universe
      einen Neustart (apply_output_config liest sie).

    QA-50: Gibt jetzt zurueck, ob die Datei wirklich geschrieben wurde. Die
    Aufrufer haengen ihre „(gespeichert)"-Meldung daran — sonst steht dort
    Erfolg, waehrend die Einstellung den naechsten Start nicht ueberlebt.

    OUT-80: ``enttec_seriennr`` — ``_UNSET`` = Feld nicht anfassen (nur beim
    Umzug wandert die Nummer mit), sonst der Wert, der in der Zeile steht
    (``""`` = keine bekannt, das Universum lernt den Dongle an ``patch``).
    Dieselbe Nummer verschwindet aus jeder anderen Zeile.

    OUT-74: ``abgeraeumt`` — eine Liste, die der Aufrufer mitgibt, wenn die
    Zeile einen ADAPTER meint (Enttec, uDMX). Dann verliert jede ANDERE Zeile
    denselben Adapter, im selben Schreibvorgang, und ihre Universumsnummern
    stehen danach in der Liste. Ohne das blieb beim Umziehen eines Adapters die
    alte Zeile stehen, und nach dem Neustart sendete er auf dem Universum, das
    zufaellig weiter hinten in der Datei stand.
    """
    rows = _load_universe_config()
    found = False
    for r in rows:
        if int(r.get("num", -1)) == int(num):
            r["output"] = output
            r["patch"] = patch
            if out_universe is None:
                r.pop("out_universe", None)
            elif out_universe is not _UNSET:
                r["out_universe"] = int(out_universe)
            # ★★★ NET-13: die Zeile MISST SICH AN DEM TYP, DEN SIE JETZT HAT —
            # unabhaengig davon, ob dieser Aufruf ueberhaupt eine externe Nummer
            # mitbringt. Das ist der Unterschied zwischen „der Dialog prueft die
            # Eingabe" und „die Datei enthaelt nie einen ungueltigen Wert".
            #
            # ⚠️ Ohne das gab es einen ZWEITEN SCHREIBWEG ohne Guard, vom
            # Skeptiker gemessen: eine Zeile stand als `Disabled` mit
            # `out_universe: 70000` in der Datei (ein Wert, den die Klemmung dort
            # bewusst stehen laesst, weil Enttec/Disabled kein externes Universum
            # kennen). Schaltet der Bediener sie ueber den sACN-Tab scharf, ruft
            # `_apply_sacn` hier mit ``_UNSET`` an — der Wert wurde also gar nicht
            # neu geschrieben und blieb ungeprueft stehen. Ergebnis: `sACN` mit
            # `out_universe: 70000`, keine Meldung, Statuszeile meldet „Aktiv".
            # Im Paket landet dann 70000 & 0xFFFF = 4464, ein fremdes Universum.
            #
            # Hier ist die einzige Stelle, durch die JEDER Schreiber muss — der
            # Universe-Manager wie jedes „Uebernehmen" der drei Tabs (Hausregel 5).
            _ext_zeile_pruefen(r)
            found = True
            break
    if not found:
        entry = {"num": int(num), "name": f"Universe {num}",
                 "output": output, "patch": patch}
        if out_universe is not None and out_universe is not _UNSET:
            entry["out_universe"] = int(out_universe)
        _ext_zeile_pruefen(entry)          # NET-13, auch fuer neue Zeilen
        rows.append(entry)
    if abgeraeumt is not None:
        # OUT-80: zieht der Adapter um, zieht seine Seriennummer mit — die
        # alte Zeile verliert sie, die neue bekommt sie (falls sie keine hat).
        key = adapter_zeilen.schluessel(output, patch)
        ziel = next((r for r in rows if isinstance(r, dict)
                     and str(r.get("num")) == str(int(num))), None)
        mitnehmen = None
        for r in rows:
            if (r is not ziel and isinstance(r, dict) and key is not None
                    and adapter_zeilen.schluessel(r.get("output"),
                                                  r.get("patch")) == key):
                mitnehmen = mitnehmen or enttec_konfig.aus_zeile(r)
        geraeumt = adapter_zeilen.andere_abraeumen(rows, output, patch, num)
        for r in rows:
            if isinstance(r, dict) and r is not ziel:
                try:
                    if int(r.get("num", -1)) in geraeumt:
                        r.pop(enttec_konfig.FELD, None)
                except (TypeError, ValueError):
                    pass
        # Gegenpruefung: die mitgenommene Nummer ERSETZT die alte der Zielzeile
        # (der Adapter dieses Ports ist jetzt ihrer), statt sie nur zu ergaenzen.
        if output == "Enttec" and mitnehmen and ziel is not None:
            ziel[enttec_konfig.FELD] = mitnehmen
        abgeraeumt.extend(geraeumt)
    if enttec_seriennr is not _UNSET:
        ziel = next((r for r in rows if isinstance(r, dict)
                     and str(r.get("num")) == str(int(num))), None)
        sn = str(enttec_seriennr or "").strip()
        if ziel is not None:
            ziel[enttec_konfig.FELD] = sn
        if sn:
            for r in rows:
                if (isinstance(r, dict) and r is not ziel
                        and enttec_konfig.aus_zeile(r) == sn):
                    r.pop(enttec_konfig.FELD, None)
    return _save_universe_config(rows)


def _nachfolger_ansagen(om, universe: int, name: str, ziel: str = "",
                        out_universe=None) -> None:
    """OUT-72: dem Ausgabe-Manager sagen, welcher Adapter GLEICH nach dem
    folgenden ``remove_output`` fuer dieses Universum kommt. Jeder entfernte
    Adapter, der nicht genau dieser ist (anderer Typ, Anschluss, Adresse),
    bekommt dann sein Schlussbild — ein Enttec, der auf Art-Net umgestellt
    wird, hielte sonst sein letztes Bild. Attrappen ohne die Methode bleiben
    beim bisherigen Verhalten."""
    ansagen = getattr(om, "nachfolger_ansagen", None)
    if callable(ansagen):
        ansagen(universe, name, ziel, out_universe)


def _mit_umzug(dialog, text: str, feld: str = "_enttec_umzug") -> str:
    """OUT-74: haengt „war Universum 2 — jetzt Universum 1" an eine Statusmeldung.

    Der Satz muss auch die spaeteren Meldungen ueberleben
    (`_enttec_status_nachtragen` ersetzt den Text nach knapp einer Sekunde) —
    sonst stuende er nur einen Augenblick da. Bewusst eine Funktion und keine
    Methode: Bestandstests rufen `_enttec_status_nachtragen` auf einem Stub, der
    nur die Felder des Dialogs mitbringt.
    """
    umzug = getattr(dialog, feld, "")
    return f"{text} · {umzug}" if umzug else text


def _andere_ausgaben(om, universum: int, weg: str, ziel: str) -> list[dict]:
    """OUT-75 (d): die Ausgaben dieses Universums, die ein „Verbinden“/
    „Uebernehmen“ auf ``weg`` → ``ziel`` ERSETZEN wuerde — also alles, was dort
    gerade laeuft und nicht genau dieser Weg mit genau diesem Ziel ist.

    Gelesen aus ``ausgabe_status()``, derselben Quelle wie Statusleiste, Banner
    und DMX-Monitor. Kann der Manager das nicht beantworten, gilt „nichts“ —
    eine Rueckfrage ohne Grundlage waere schlimmer als keine.
    """
    status = getattr(om, "ausgabe_status", None)
    if not callable(status):
        return []
    try:
        eintraege = list(status() or [])
    except Exception:
        return []
    soll = _ziel_wie_gesendet(weg, ziel)
    return [e for e in eintraege
            if e.get("universum") == universum
            and not (e.get("weg") == weg
                     and _ziel_wie_gesendet(weg, e.get("ziel")) == soll)]


def _ziel_wie_gesendet(weg: str, ziel) -> str:
    """Das Ziel so, wie der Sender es fuehrt.

    Codex-Review #1057: ``ArtNetSender`` rechnet den Limited Broadcast
    ``255.255.255.255`` bei gewaehlter NIC in deren gerichteten Broadcast um
    (NET-04), und ``ausgabe_status()`` meldet dieses umgerechnete Ziel. Der
    Dialog kennt die konfigurierte Adresse — woertlich verglichen galt das
    unveraenderte Uebernehmen als „andere Ausgabe“, und es kam eine
    Rueckfrage ohne Grund."""
    text = str(ziel or "")
    if weg == "Art-Net" and text == "255.255.255.255":
        try:
            from src.core.dmx.output_iface import artnet_broadcast_target
            return str(artnet_broadcast_target(text))
        except Exception:
            return text
    return text


def _ausgabe_text(weg: str, ziel: str) -> str:
    return f"{weg} → {ziel}" if ziel else weg


class OutputConfigDialog(QDialog):
    # OUT-51: So oft wird nach „Verbinden" hoechstens nachgefragt, ob der Port
    # wirklich offen ist (je ~0,9 s). Der Serial-Worker wird als eigener Prozess
    # gestartet — bis der den Port offen hat, vergeht ein Moment, und in dieser
    # Zeit waeren „Verbunden" und „geht nicht" beide gelogen.
    _MAX_PRUEF_VERSUCHE = 6

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ausgabe konfigurieren")
        self.setMinimumWidth(500)
        # MU-02 (Review): das je Tab TATSAECHLICH belegte Universum merken, damit
        # das Abwaehlen genau dieses raeumt und nicht den aktuellen Spin-Wert (der
        # inzwischen auf ein fremdes Universum zeigen kann).
        self._artnet_active_univ: int | None = None
        self._sacn_active_univ: int | None = None
        self._setup_ui()
        self._reiter_eingepasst = False

    # UI-122 (Touch-Audit C-07): Kurznamen der Reiter fuer schmale Bildschirme.
    _REITER_KURZ = {"Enttec Pro USB": "Enttec", "uDMX (USB)": "uDMX",
                    "sACN (E1.31)": "sACN"}

    def _verfuegbare_breite(self) -> int:
        try:
            p = self.parentWidget()
            scr = (p.screen() if p is not None else None) or self.screen()
            if scr is None:
                from PySide6.QtGui import QGuiApplication
                scr = QGuiApplication.primaryScreen()
            return int(scr.availableGeometry().width())
        except Exception:
            return 100000

    def _reiter_bedarf(self) -> int:
        """Breite, die der Dialog braucht, damit ALLE Reiter nebeneinander passen."""
        bar = self._tabs.tabBar()
        breite = sum(bar.tabSizeHint(i).width() for i in range(bar.count()))
        m = self.layout().contentsMargins()
        # Rahmen des Reiter-Felds + etwas Luft gegen Rundung/Stil-Rahmen.
        return breite + m.left() + m.right() + 8

    def _reiter_einpassen(self) -> None:
        """UI-122 (Touch-Audit C-07): alle sechs Reiter sichtbar, keine Pfeile.

        Der Dialog oeffnete 500 px breit; „Universen“ und „DMX-Eingang“ lagen
        hinter 16 px kleinen Bildlaufpfeilen. Jetzt oeffnet er so breit, dass
        alle Reiter nebeneinander passen. Reicht der Bildschirm dafuer nicht
        (hohe Skalierung: 250 % = 640–770 px logisch), stehen Kurznamen auf den
        langen Reitern (voller Name im Tooltip). Erst wenn auch das nicht
        passt, bleiben die Pfeile — im Touch-Modus 44 px gross (UI-119)."""
        self._reiter_eingepasst = True
        self.ensurePolished()           # Touch-QSS (groessere Reiter) mitmessen
        tabs = self._tabs
        bar = tabs.tabBar()
        platz = self._verfuegbare_breite() - 24
        if self._reiter_bedarf() > platz:
            for i in range(tabs.count()):
                lang = tabs.tabText(i)
                kurz = self._REITER_KURZ.get(lang)
                if kurz:
                    tabs.setTabText(i, kurz)
                    tabs.setTabToolTip(i, lang)
        bedarf = self._reiter_bedarf()
        if bedarf <= platz:
            tabs.setUsesScrollButtons(False)
            bar.setElideMode(Qt.TextElideMode.ElideNone)
            if self.width() < bedarf:
                self.resize(bedarf, max(self.height(), self.sizeHint().height()))
                self._im_bildschirm_halten()

    def _im_bildschirm_halten(self) -> None:
        """Nach dem Verbreitern nicht rechts aus dem Bildschirm ragen."""
        try:
            scr = self.screen()
            if scr is None:
                return
            frei = scr.availableGeometry()
            g = self.frameGeometry()
            x = min(g.x(), frei.right() + 1 - g.width())
            x = max(frei.x(), x)
            if x != g.x():
                self.move(x, self.y())
        except Exception:
            pass

    def showEvent(self, event):  # noqa: N802
        # Erst beim Zeigen: dann stehen Bildschirm und Stylesheet fest.
        if not self._reiter_eingepasst:
            self._reiter_einpassen()
        super().showEvent(event)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        self._tabs = tabs

        # ── OUT-70: Assistent ────────────────────────────────────────────────
        kopf = QHBoxLayout()
        hinweis = QLabel("Neues Interface? Der Assistent zeigt, was "
                         "angeschlossen ist und was es braucht.")
        hinweis.setWordWrap(True)
        kopf.addWidget(hinweis, 1)
        self._btn_assistent = QPushButton("Interface einrichten…")
        self._btn_assistent.setAutoDefault(False)
        self._btn_assistent.clicked.connect(self._assistent_oeffnen)
        kopf.addWidget(self._btn_assistent)
        layout.addLayout(kopf)

        # ── Enttec Tab ────────────────────────────────────────────────────────
        enttec_tab = QWidget()
        ef = QFormLayout(enttec_tab)

        self._combo_port = QComboBox()
        # OUT-73: Anschluesse ohne USB-Geraet (leere ttyS…, COM1, Bluetooth)
        # stehen nur auf Wunsch in der Liste — der Haken und die Hinweiszeile
        # muessen VOR dem ersten `_refresh_ports` existieren.
        self._check_alle_ports = QCheckBox("Alle Anschlüsse zeigen")
        self._check_alle_ports.setToolTip(
            "Zeigt auch serielle Anschlüsse, hinter denen kein USB-Gerät\n"
            "erkannt wird (eingebaute Schnittstelle, Bluetooth, leere\n"
            "Anschlüsse). Ein Enttec Pro ist ein USB-Gerät und steht auch\n"
            "ohne diesen Haken in der Liste.")
        self._lbl_port_hinweis = QLabel("")
        self._lbl_port_hinweis.setWordWrap(True)
        self._refresh_ports()
        ef.addRow("COM-Port:", self._combo_port)
        ef.addRow("", self._check_alle_ports)
        ef.addRow("", self._lbl_port_hinweis)
        # Parameterlose Bound-Methods, s. Begruendung beim Knopf darunter.
        self._check_alle_ports.toggled.connect(self._ports_neu_einlesen)
        self._combo_port.currentIndexChanged.connect(self._port_hinweis_nachziehen)

        refresh_btn = QPushButton("Ports aktualisieren")
        # ★ Bewusst eine parameterlose Bound-Method statt eines Lambdas — aus
        # ZWEI Gruenden, und beide sind schon einmal teuer geworden:
        #  * `clicked` liefert ein `checked`-Bool als erstes Argument. Direkt an
        #    `_refresh_ports` gehaengt landete das in `bevorzugt` und der
        #    Parameter meinte etwas anderes als sein Name sagt.
        #  * Ein `self` fangendes Lambda pinnt den Dialog GC-unsichtbar
        #    (Dialog -> Button -> Lambda -> Dialog), Fallenklasse STAB-09/10.
        #    Bound-Methods haelt PySide dagegen nur schwach.
        refresh_btn.clicked.connect(self._ports_neu_einlesen)
        ef.addRow("", refresh_btn)

        self._spin_enttec_univ = QSpinBox()
        self._spin_enttec_univ.setRange(1, 32)
        # ★ OUT-ENTTECUNIV: die gespeicherte Universumsnummer VORBELEGEN.
        # (Belegt wird sie jetzt im gemeinsamen `_lade_gespeicherte_ausgaben`
        # am Ende von `_setup_ui` — zusammen mit Port, Art-Net und sACN, die
        # nach OUT-50 an genau demselben fehlenden Ladeschritt litten.)
        #
        # Ohne das stand die Spinbox bei jedem Oeffnen des Ausgabe-Tabs auf dem
        # Minimum der Range, also auf 1 — der gespeicherte Wert wurde nie
        # gelesen (vier Fundstellen fuer dieses Widget, davon KEINE ladend).
        # Ein Klick auf „Verbinden" nahm dann diese 1, oeffnete den Enttec auf
        # Universum 1 und schrieb das ueber `_persist_output` auch noch zurueck
        # in universes.json.
        #
        # Folgen, die genau so bei David auftraten (2026-08-05, echtes Geraet):
        #  * Sein Balken haengt auf Universum 3. Nach jedem Besuch des
        #    Ausgabe-Tabs sendete LightOS Universum 1 auf die Leitung — einen
        #    LEEREN Puffer. Gemessen: Puffer U3 = 145 Kanaele > 0, gesendet
        #    wurden 0 Bytes > 0. Die Software rechnete richtig und schickte das
        #    falsche Universum.
        #  * Die Auswahl „hielt nicht": Tab zu, Tab auf, wieder Universum 1.
        #  * Und es erklaert HW-5c — den seit Wochen offenen „Rueckfall in
        #    universes.json, Ursache offen". Die Ursache war dieses Widget.
        ef.addRow("Universum:", self._spin_enttec_univ)

        connect_btn = QPushButton("Verbinden")
        connect_btn.clicked.connect(self._connect_enttec)
        self._lbl_enttec_status = QLabel("Nicht verbunden")
        self._lbl_enttec_status.setWordWrap(True)   # OUT-74: lange Hinweise
        ef.addRow("", connect_btn)
        ef.addRow("Status:", self._lbl_enttec_status)

        tabs.addTab(enttec_tab, "Enttec Pro USB")

        # ── uDMX Tab (OUT-68) ─────────────────────────────────────────────────
        udmx_tab = QWidget()
        xf = QFormLayout(udmx_tab)
        self._combo_udmx = QComboBox()
        self._combo_udmx.addItem("Noch nicht gesucht", "")
        xf.addRow("Adapter:", self._combo_udmx)
        udmx_such_btn = QPushButton("Adapter suchen")
        udmx_such_btn.clicked.connect(self._udmx_suche_knopf)
        xf.addRow("", udmx_such_btn)
        self._spin_udmx_univ = QSpinBox()
        self._spin_udmx_univ.setRange(1, 32)
        xf.addRow("Universum:", self._spin_udmx_univ)
        udmx_btn = QPushButton("Verbinden")
        udmx_btn.clicked.connect(self._connect_udmx)
        self._lbl_udmx_status = QLabel("Nicht verbunden")
        self._lbl_udmx_status.setWordWrap(True)
        xf.addRow("", udmx_btn)
        xf.addRow("Status:", self._lbl_udmx_status)
        # Erklaerender Hinweis bei fehlender Berechtigung / fehlendem Treiber /
        # fehlendem pyusb — der Satz kommt aus `udmx.grund_text`, damit Dialog,
        # Diagnosepaket und Anleitung dasselbe sagen.
        self._lbl_udmx_hinweis = QLabel(
            "uDMX-Adapter (z. B. Anyma uDMX, CYL-6602 „USB-DMX512“) hängen "
            "direkt am USB, ohne COM-Port. Ein Adapter trägt ein Universum.")
        self._lbl_udmx_hinweis.setWordWrap(True)
        # OUT-76: die Schritte zum Windows-Treiber tragen Links (Zadig,
        # Microsoft). Sie oeffnen sich nur auf einen Klick, nie von selbst.
        self._lbl_udmx_hinweis.setOpenExternalLinks(True)
        self._lbl_udmx_hinweis.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        # Die Schritte sind laenger, als der Reiter hoch ist: rollen statt
        # unten abschneiden (das Fenster soll dafuer nicht wachsen).
        from PySide6.QtWidgets import QFrame, QScrollArea
        self._lbl_udmx_hinweis.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._udmx_hinweis_rollen = QScrollArea()
        self._udmx_hinweis_rollen.setWidgetResizable(True)
        self._udmx_hinweis_rollen.setFrameShape(QFrame.Shape.NoFrame)
        self._udmx_hinweis_rollen.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Kein eigener Hintergrund: der Bereich sieht aus wie der Reiter.
        self._udmx_hinweis_rollen.setStyleSheet(
            "QScrollArea { background: transparent; }")
        self._udmx_hinweis_rollen.viewport().setStyleSheet(
            "background: transparent;")
        self._udmx_hinweis_rollen.setWidget(self._lbl_udmx_hinweis)
        xf.addRow(self._udmx_hinweis_rollen)
        tabs.addTab(udmx_tab, "uDMX (USB)")
        self._udmx_tab_index = tabs.indexOf(udmx_tab)
        self._udmx_gesucht = False
        self._udmx_such_thread = None
        tabs.currentChanged.connect(self._tab_gewechselt)

        # ── Art-Net Tab ───────────────────────────────────────────────────────
        artnet_tab = QWidget()
        af = QFormLayout(artnet_tab)

        self._check_artnet = QCheckBox("Art-Net aktivieren")
        af.addRow(self._check_artnet)

        # ── NET-04: Ausgangs-Netzwerkkarte ───────────────────────────────────
        # Bis hierhin ging das nur ueber die Env-Variable LIGHTOS_OUTPUT_IFACE,
        # im Betrieb also gar nicht. Auf einem Venue-PC mit WLAN UND Lichtnetz
        # sendet Linux den Broadcast nur ueber die Default-Route — die Fixtures
        # bleiben schwarz, waehrend die Oberflaeche „Aktiv" meldet.
        #
        # Geraetegebunden gespeichert (ui_prefs.json), NICHT in der Show: die
        # Netzwerkkarte ist eine Eigenschaft des RECHNERS, die Show wandert
        # zwischen Rechnern. Dieselbe Ueberlegung wie bei viz_quality_tier.
        self._combo_iface = QComboBox()
        self._combo_iface.addItem("Automatisch (Betriebssystem entscheidet)", "")
        for eintrag in _list_ifaces():
            bcast = eintrag.get("broadcast")
            text = f"{eintrag['name']} — {eintrag['ip']}"
            if bcast:
                text += f"  (Broadcast {bcast})"
            else:
                text += "  (kein Subnetz erkannt)"
            self._combo_iface.addItem(text, eintrag["ip"])
        gewaehlt = _iface_pref()
        if gewaehlt:
            i = self._combo_iface.findData(gewaehlt)
            if i >= 0:
                self._combo_iface.setCurrentIndex(i)
            else:
                # Die gespeicherte Karte gibt es nicht mehr (anderes Netz,
                # USB-Adapter abgezogen). NICHT stillschweigend auf Automatik
                # zuruecksetzen — dann suchte der Nutzer den Fehler im Rig.
                self._combo_iface.addItem(
                    f"{gewaehlt} — derzeit nicht gefunden", gewaehlt)
                self._combo_iface.setCurrentIndex(self._combo_iface.count() - 1)
        self._combo_iface.setToolTip(
            "Ueber welche Netzwerkkarte Art-Net und sACN hinausgehen.\n"
            "Automatisch = wie bisher ueber die Standardroute des Systems.\n"
            "Mit gewaehlter Karte geht Art-Net an deren gerichteten\n"
            "Broadcast (z. B. 192.0.2.255) statt an 255.255.255.255 —\n"
            "der wird von Routern nicht weitergereicht.\n"
            "Gilt fuer diesen Rechner, nicht fuer die Show. Neue Verbindungen\n"
            "nutzen die Karte sofort, bestehende ab dem naechsten Start.")
        self._combo_iface.currentIndexChanged.connect(self._apply_iface_choice)
        af.addRow("Netzwerkkarte:", self._combo_iface)

        # OUT-04: Ziel-Universum, auf das „Übernehmen" wirkt (analog Enttec) — nicht
        # mehr pauschal ALLE Universen. (Das separate „Startuniversum"-Feld unten ist
        # die EXTERNE Universe-Nummer und gehört zu OUT-03.)
        self._spin_artnet_univ = QSpinBox()
        self._spin_artnet_univ.setRange(1, 32)
        af.addRow("Universum:", self._spin_artnet_univ)

        self._edit_artnet_ip = QLineEdit("255.255.255.255")
        af.addRow("Ziel-IP / Broadcast:", self._edit_artnet_ip)

        self._spin_artnet_start_univ = QSpinBox()
        # NET-13: dieselbe Quelle wie der Guard der Ext-Spalte (eine Frage, eine
        # Stelle) — dieses Feld IST die externe Art-Net-Universe-Nummer.
        self._spin_artnet_start_univ.setRange(*_ext_universe_bereich("ArtNet"))
        self._spin_artnet_start_univ.setToolTip(
            'Externe Art-Net-Universumsnummer für „Übernehmen“. Standard = '
            'internes Universum − 1 (abwärtskompatibel).')
        af.addRow("Art-Net Startuniversum:", self._spin_artnet_start_univ)
        # A3D-15: die externe Universe folgt standardmaessig dem internen Universum
        # (univ-1 = Alt-Verhalten) bzw. einer bereits gespeicherten Wahl — so setzt
        # ein unbeabsichtigtes „Übernehmen" nicht still auf Universe 0/eine falsche
        # Nummer und eine gespeicherte externe Universe wird beim Neuwahl gezeigt.
        self._spin_artnet_univ.valueChanged.connect(self._sync_artnet_start_univ_default)
        self._sync_artnet_start_univ_default()

        apply_artnet_btn = QPushButton("Übernehmen")
        apply_artnet_btn.clicked.connect(self._apply_artnet)
        self._lbl_artnet_status = QLabel("Inaktiv")
        af.addRow("", apply_artnet_btn)
        af.addRow("Status:", self._lbl_artnet_status)

        tabs.addTab(artnet_tab, "Art-Net")
        self._artnet_tab_index = tabs.indexOf(artnet_tab)

        # ── sACN Tab ──────────────────────────────────────────────────────────
        sacn_tab = QWidget()
        sf = QFormLayout(sacn_tab)

        self._check_sacn = QCheckBox("sACN (E1.31) aktivieren")
        sf.addRow(self._check_sacn)

        # OUT-04: Ziel-Universum, auf das „Übernehmen" wirkt (nicht mehr alle).
        self._spin_sacn_univ = QSpinBox()
        self._spin_sacn_univ.setRange(1, 32)
        sf.addRow("Universum:", self._spin_sacn_univ)

        self._check_sacn_multicast = QCheckBox("Multicast (239.255.0.x)")
        self._check_sacn_multicast.setChecked(True)
        sf.addRow(self._check_sacn_multicast)

        self._edit_sacn_ip = QLineEdit("")
        self._edit_sacn_ip.setPlaceholderText("Leer = Multicast")
        sf.addRow("Unicast Ziel-IP:", self._edit_sacn_ip)

        apply_sacn_btn = QPushButton("Übernehmen")
        apply_sacn_btn.clicked.connect(self._apply_sacn)
        self._lbl_sacn_status = QLabel("Inaktiv")
        sf.addRow("", apply_sacn_btn)
        sf.addRow("Status:", self._lbl_sacn_status)

        tabs.addTab(sacn_tab, "sACN (E1.31)")

        # ── DMX Input Tab ──────────────────────────────────────────────────────
        input_tab = QWidget()
        if_l = QVBoxLayout(input_tab)
        if_l.addWidget(QLabel(
            "Empfängt DMX-Daten via Art-Net (Port 6454) oder sACN (Port 5568)\n"
            "und mischt sie in lokale Universen (HTP / LTP / REPLACE)."
        ))
        # OUT-79: Empfangsadresse (gilt auch fuer die Fernsteuerung) und der
        # Firewall-Hinweis VOR dem Einschalten.
        from src.ui.widgets.dmx_empfang_box import EmpfangsBox
        self._empfang_box = EmpfangsBox()
        if_l.addWidget(self._empfang_box)

        # Art-Net Input
        ain_box = QGroupBox("Art-Net-Eingang")
        ain_l = QFormLayout(ain_box)
        self._check_artnet_in = QCheckBox("Art-Net-Eingang aktivieren")
        ain_l.addRow(self._check_artnet_in)

        self._spin_artnet_in_univ = QSpinBox()
        self._spin_artnet_in_univ.setRange(1, 32767)
        self._spin_artnet_in_univ.setValue(1)
        ain_l.addRow("Eingehendes Universum:", self._spin_artnet_in_univ)

        self._spin_artnet_in_out = QSpinBox()
        self._spin_artnet_in_out.setRange(1, 32)
        self._spin_artnet_in_out.setValue(1)
        ain_l.addRow("Mischen in Universum:", self._spin_artnet_in_out)

        self._combo_artnet_in_mode = QComboBox()
        self._combo_artnet_in_mode.addItems(["HTP", "LTP", "REPLACE"])
        ain_l.addRow("Merge-Modus:", self._combo_artnet_in_mode)

        ain_btn = QPushButton("Übernehmen")
        ain_btn.clicked.connect(self._apply_artnet_input)
        self._lbl_artnet_in_status = QLabel("Inaktiv")
        ain_l.addRow("", ain_btn)
        ain_l.addRow("Status:", self._lbl_artnet_in_status)
        if_l.addWidget(ain_box)

        # sACN Input
        sin_box = QGroupBox("sACN-Eingang")
        sin_l = QFormLayout(sin_box)
        self._check_sacn_in = QCheckBox("sACN-Eingang aktivieren")
        sin_l.addRow(self._check_sacn_in)

        self._spin_sacn_in_univ = QSpinBox()
        # NET-13: 1..63999 ist die E1.31-Universumsnummer und gilt fuer sACN in
        # BEIDE Richtungen; dieselbe Quelle wie der Guard der Ext-Spalte.
        self._spin_sacn_in_univ.setRange(*_ext_universe_bereich("sACN"))
        self._spin_sacn_in_univ.setValue(1)
        sin_l.addRow("Eingehendes Universum:", self._spin_sacn_in_univ)

        self._spin_sacn_in_out = QSpinBox()
        self._spin_sacn_in_out.setRange(1, 32)
        self._spin_sacn_in_out.setValue(1)
        sin_l.addRow("Mischen in Universum:", self._spin_sacn_in_out)

        self._combo_sacn_in_mode = QComboBox()
        self._combo_sacn_in_mode.addItems(["HTP", "LTP", "REPLACE"])
        sin_l.addRow("Merge-Modus:", self._combo_sacn_in_mode)

        sin_btn = QPushButton("Übernehmen")
        sin_btn.clicked.connect(self._apply_sacn_input)
        self._lbl_sacn_in_status = QLabel("Inaktiv")
        sin_l.addRow("", sin_btn)
        sin_l.addRow("Status:", self._lbl_sacn_in_status)
        if_l.addWidget(sin_box)

        # NET-15: Fernsteuerung (Kanal -> Executor-Fader / Grand Master / GO)
        from src.ui.widgets.dmx_fernsteuerung_box import FernsteuerungBox
        self._fernsteuerung_box = FernsteuerungBox()
        if_l.addWidget(self._fernsteuerung_box)

        # OUT-79: erster Haken -> Vorwarnung (Windows, einmal); Statuszeilen
        # nennen die Firewall, wenn nach dem Einschalten nichts ankommt.
        for _check in (self._check_artnet_in, self._check_sacn_in,
                       self._fernsteuerung_box.check_aktiv):
            _check.toggled.connect(self._empfang_box.beim_haken)
        self._empfang_box.ueberwache(
            self._lbl_artnet_in_status, self._check_artnet_in, ("artnet",))
        self._empfang_box.ueberwache(
            self._lbl_sacn_in_status, self._check_sacn_in, ("sacn",))
        self._empfang_box.ueberwache(
            self._fernsteuerung_box.lbl_status,
            self._fernsteuerung_box.check_aktiv)

        if_l.addStretch(1)
        # NET-15: mit der Fernsteuerungs-Tabelle passt der Reiter nicht mehr in
        # die Standardhoehe — rollbar statt zusammengequetscht (sonst ueberlappten
        # Tabelle und Knoepfe).
        from PySide6.QtWidgets import QScrollArea as _QScrollArea
        input_rollen = _QScrollArea()
        input_rollen.setWidgetResizable(True)
        input_rollen.setFrameShape(_QScrollArea.Shape.NoFrame)
        input_rollen.setWidget(input_tab)
        # Die Dialog-Standardgroesse bleibt wie vor NET-15: so hoch wie der
        # Reiter OHNE die neue Gruppe; die Fernsteuerung erreicht man per Rollen.
        input_rollen.setMinimumHeight(
            input_tab.minimumSizeHint().height()
            - self._fernsteuerung_box.minimumSizeHint().height()
            - self._empfang_box.minimumSizeHint().height()   # OUT-79
            - 2 * if_l.spacing())
        tabs.addTab(input_rollen, "DMX-Eingang")

        # ── Universe Manager Tab ───────────────────────────────────────────────
        univ_tab = QWidget()
        uf = QVBoxLayout(univ_tab)
        # UI-100: deutsch und mit Zeilenumbruch — bei schmalem Dialog wurde die
        # Zeile vorher hart abgeschnitten.
        self._lbl_univ_hinweis = QLabel(
            "Universen verwalten – bis zu 32 Universen. "
            "Pro Universum: Name, Ausgang ("
            + " / ".join(ausgabe_typ_text(t) for t in AUSGABE_TYPEN)
            + "), Patch-Adresse, optionale externe Universumsnummer.")
        self._lbl_univ_hinweis.setWordWrap(True)
        uf.addWidget(self._lbl_univ_hinweis)
        self._univ_table = QTableWidget(0, 6)
        self._univ_table.setHorizontalHeaderLabels(
            ["#", "Name", "Ausgang", "Patch (Port/IP)", "Ext. Universum", "Dongle"]
        )
        # OUT-80: gespeicherte Enttec-Seriennummer, gekuerzt (OUT-77).
        self._univ_table.horizontalHeaderItem(5).setToolTip(
            "Enttec: Seriennummer des Dongles, den dieses Universum sucht — "
            "auch wenn er nach einem Neustart an einem anderen Port hängt. "
            "Rechtsklick → „Dongle neu zuordnen“ vergisst sie beim Speichern.")
        self._univ_table.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self._univ_table.customContextMenuRequested.connect(
            self._univ_kontextmenue)
        # OUT-03: "Ext. Universum" = optionale externe Art-Net/sACN-Universe-Nummer.
        # Leer = Default (Art-Net num-1, sACN num).
        self._univ_table.horizontalHeaderItem(4).setToolTip(
            "Optionale externe Art-Net/sACN-Universumsnummer. "
            "Leer = Standard (Art-Net #-1, sACN #)."
        )
        self._univ_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._univ_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._univ_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._univ_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._univ_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._univ_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._univ_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        uf.addWidget(self._univ_table, 1)

        uf_btns = QHBoxLayout()
        b_add = QPushButton("+ Universum hinzufügen")
        b_add.clicked.connect(self._univ_add)
        b_del = QPushButton("Löschen")
        b_del.setObjectName("btn_danger")
        b_del.clicked.connect(self._univ_delete)
        b_save = QPushButton("Speichern")
        b_save.clicked.connect(self._univ_save)
        # OUT-80: gespeicherte Dongle-Seriennummer der gewaehlten Zeile vergessen.
        self._btn_dongle_neu = QPushButton("Dongle neu zuordnen")
        self._btn_dongle_neu.setToolTip(
            "Vergisst die gespeicherte Enttec-Seriennummer der gewählten Zeile "
            "(beim Speichern). Danach lernt das Universum den Dongle, der an "
            "seinem Port steckt.")
        self._btn_dongle_neu.clicked.connect(self._univ_dongle_vergessen)
        uf_btns.addWidget(b_add); uf_btns.addWidget(b_del); uf_btns.addWidget(b_save)
        uf_btns.addWidget(self._btn_dongle_neu)
        uf_btns.addStretch(1)
        uf.addLayout(uf_btns)
        # OUT-82: WLED im Netz suchen (Hintergrund, Zeitgrenze) und eine
        # Assistenten-Matrix auf DDP-Offsets verteilen. Beides traegt nur in
        # die Tabelle ein — gespeichert wird wie immer mit „Speichern“.
        wled_btns = QHBoxLayout()
        self._btn_wled_suchen = QPushButton("WLED suchen")
        self._btn_wled_suchen.setToolTip(
            "Sucht WLED-Geräte im Netz (mDNS) und fragt Name und LED-Zahl ab. "
            "Die gewählte IP kommt in die markierte Zeile, Ausgang „DDP (WLED)“. "
            "Steht in der Zeile schon eine IP, wird sie mitgefragt.")
        self._btn_wled_suchen.clicked.connect(self._wled_suche_starten)
        self._btn_matrix_verteilen = QPushButton("Matrix verteilen…")
        self._btn_matrix_verteilen.setToolTip(
            "Für eine Matrix aus dem LED-Matrix-Assistenten: je Teil Universum, "
            "Ausgang „DDP (WLED)“, Ziel-IP und Offset eintragen.")
        self._btn_matrix_verteilen.clicked.connect(self._matrix_verteilen)
        self._lbl_wled_status = QLabel("")
        self._lbl_wled_status.setWordWrap(True)
        # OUT-85 (5b): Platz fuer zwei Zeilen von Anfang an — sonst wuchs die
        # Reihe mit einer zweizeiligen Meldung und die Knoepfe sprangen 2 px.
        _fm = self._lbl_wled_status.fontMetrics()
        self._lbl_wled_status.setMinimumHeight(
            _fm.lineSpacing() * 2 + _fm.leading() + 2)
        from src.ui.widgets import wled_auswahl
        wled_auswahl.touch_groesse(self._btn_wled_suchen,
                                   self._btn_matrix_verteilen)
        wled_btns.addWidget(self._btn_wled_suchen)
        wled_btns.addWidget(self._btn_matrix_verteilen)
        wled_btns.addWidget(self._lbl_wled_status, 1)
        uf.addLayout(wled_btns)
        self._wled_such_thread = None
        tabs.addTab(univ_tab, "Universen")
        self._univ_load_table()

        # ★ OUT-50: ALLE Ausgabe-Tabs aus universes.json vorbelegen — der eine
        # Schritt, den es bis hierhin nur fuer das Enttec-Universum gab.
        self._lade_gespeicherte_ausgaben()

        layout.addWidget(tabs)

        btn_close = QPushButton("Schließen")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)

    def _lade_gespeicherte_ausgaben(self):
        """★ OUT-50 — der gemeinsame Ladeschritt fuer Enttec, Art-Net und sACN.

        **Warum es diesen Schritt braucht.** Am 2026-08-05 blieb Davids
        LED-Balken dunkel, weil die Enttec-Universumsspinbox ihren gespeicherten
        Wert nie las (OUT-ENTTECUNIV). Der Audit danach fand denselben Fehler
        noch **dreimal im selben Dialog**: der COM-Port, der komplette
        Art-Net-Tab und der komplette sACN-Tab wurden ebenfalls nie geladen.
        Jedes Oeffnen des Dialogs zeigte also Widget-Defaults statt der
        Wirklichkeit — und weil „Verbinden"/„Uebernehmen" den angezeigten Wert
        **zurueckschreiben**, war das nicht nur eine falsche Anzeige, sondern
        ein Ueberschreiben der echten Konfiguration:

        * Art-Net: Universum 1 und ``255.255.255.255`` statt der gespeicherten
          Zeile -> „Uebernehmen" legte eine **Phantom-Zeile auf Universum 1** an.
        * sACN: der Multicast-Haken stand **hart auf True** -> „Uebernehmen"
          ersetzte eine gespeicherte Unicast-IP durch einen Leerstring.
        * COM-Port: siehe ``_gespeicherter_enttec_port``.

        **Die Datei ist hier die richtige Quelle**, nicht der laufende
        ``OutputManager``: genau diese Zeilen wendet ``apply_output_config``
        beim Start an. Was hier steht, ist also das, was eingerichtet wurde.

        **Und deshalb steht in den Status-Labels „Gespeichert", nicht „Aktiv".**
        Ob der Adapter wirklich sendet, weiss dieser Dialog nicht — der Port
        kann seit dem Start weg sein. Eine gruene „Aktiv"-Meldung aus einer
        Datei zu bauen waere exakt die Fehlerklasse, die OUT-51 aufarbeitet
        (Anzeige meldet Anwesenheit statt Zustand). Hier wird nur behauptet,
        was belegt ist: was in ``universes.json`` steht.

        Fehlt eine Zeile, bleibt der Tab bei seinen Defaults — der Zustand einer
        frischen Installation, und dort sind sie richtig.
        """
        # ── Enttec ────────────────────────────────────────────────────────────
        enttec = _gespeicherte_ausgabe_zeile("Enttec")
        if enttec is not None:
            num = int(enttec.get("num", 1))
            port = _patch_text(enttec)
            self._spin_enttec_univ.setValue(num)
            if port:
                self._enttec_port_waehlen(port)
                self._lbl_enttec_status.setText(
                    f"Gespeichert: {port} → Universum {num}")
        # ★ OUT-74: derselbe Adapter in mehr als einer Zeile. Der Reiter kann
        # nur EINE Zeile zeigen (die mit der kleinsten Nummer) — still eine
        # davon als „Gespeichert" auszugeben hiesse, den Fehler zu verstecken:
        # eingerichtet ist der Adapter in diesem Zustand fuer keine (s.
        # `apply_output_config`). Also sagen, und sagen, was ihn behebt.
        for d in adapter_zeilen.doppelte(_load_universe_config()):
            if d.typ == "Enttec":
                self._lbl_enttec_status.setText(
                    f"⚠ {d.patch} steht auf Universum "
                    f"{adapter_zeilen.aufzaehlung(d.universen)} — ein Adapter "
                    f"sendet nur ein Universum, eingerichtet ist er für keines. "
                    f"Universum wählen und „Verbinden“: die anderen Zeilen "
                    f"werden abgeräumt.")
                break

        # ── uDMX (OUT-68) ─────────────────────────────────────────────────────
        udmx_zeile = _gespeicherte_ausgabe_zeile("uDMX")
        if udmx_zeile is not None:
            num = int(udmx_zeile.get("num", 1))
            schluessel = _patch_text(udmx_zeile)
            self._spin_udmx_univ.setValue(num)
            self._udmx_adapter_waehlen(schluessel, "gespeichert")
            self._lbl_udmx_status.setText(
                f"Gespeichert: {schluessel or 'einziger Adapter'} → Universum {num}")
        # OUT-74: derselbe uDMX-Adapter in mehr als einer Zeile (s. Enttec oben).
        for d in adapter_zeilen.doppelte(_load_universe_config()):
            if d.typ == "uDMX":
                self._lbl_udmx_status.setText(
                    f"⚠ {d.patch or 'Der uDMX-Adapter'} steht auf Universum "
                    f"{adapter_zeilen.aufzaehlung(d.universen)} — ein Adapter "
                    f"sendet nur ein Universum, eingerichtet ist er für keines. "
                    f"Universum wählen und „Verbinden“: die anderen Zeilen "
                    f"werden abgeräumt.")
                break

        # ── Art-Net ───────────────────────────────────────────────────────────
        artnet = _gespeicherte_ausgabe_zeile("ArtNet")
        if artnet is not None:
            num = int(artnet.get("num", 1))
            ip = _patch_text(artnet)
            self._spin_artnet_univ.setValue(num)
            if ip:
                self._edit_artnet_ip.setText(ip)
            self._check_artnet.setChecked(True)
            # MU-02: das belegte Universum merken, sonst raeumt ein Abwaehlen
            # („Art-Net aktivieren" aus + „Uebernehmen") gar nichts — der Haken
            # waere zwar erstmals ehrlich gesetzt, aber wirkungslos abwaehlbar.
            self._artnet_active_univ = num
            self._lbl_artnet_status.setText(
                f"Gespeichert: {ip or 'Broadcast'} · Universum {num}")
        # Erst NACH dem Setzen des Universums: die externe Art-Net-Universe
        # (A3D-15) haengt am gewaehlten internen Universum. Explizit gerufen,
        # weil `setValue` bei unveraendertem Wert kein `valueChanged` sendet.
        self._sync_artnet_start_univ_default()

        # ── sACN ──────────────────────────────────────────────────────────────
        sacn = _gespeicherte_ausgabe_zeile("sACN")
        if sacn is not None:
            num = int(sacn.get("num", 1))
            ip = _patch_text(sacn)
            self._spin_sacn_univ.setValue(num)
            self._edit_sacn_ip.setText(ip)
            # Leerer patch = Multicast (so liest es apply_output_config und so
            # schreibt es `_apply_sacn`). Der Haken folgt der Datei, statt
            # unabhaengig von ihr auf True zu stehen.
            self._check_sacn_multicast.setChecked(not ip)
            self._check_sacn.setChecked(True)
            self._sacn_active_univ = num
            self._lbl_sacn_status.setText(
                f"Gespeichert: {('Unicast → ' + ip) if ip else 'Multicast'}"
                f" · Universum {num}")

    def _apply_iface_choice(self):
        """NET-04: Auswahl geraetegebunden sichern.

        Bewusst OHNE Neustart der laufenden Sender: die greifen die NIC beim
        naechsten Aufbau ab (`ArtNetSender.__init__`, `bind_to_output_iface`).
        Sie hier mitten im Betrieb neu zu bauen hiesse, den DMX-Strom fuer einen
        Moment abreissen zu lassen — waehrend Licht auf der Buehne steht.
        Der Hinweistext sagt genau das.
        """
        ip = self._combo_iface.currentData() or ""
        try:
            from src.ui.views.programmer_view import _save_prefs
            _save_prefs({"output_iface_ip": ip})
        except Exception as e:
            print(f"[output_config] iface-Pref nicht gespeichert: {e}")

    def _ports_neu_einlesen(self):
        """Slot des „Ports aktualisieren"-Knopfes (s. Begruendung dort)."""
        self._refresh_ports()

    def _refresh_ports(self, bevorzugt: str | None = None):
        """Portliste neu aufbauen — **ohne die Auswahl zu verlieren**.

        OUT-50 (a): vorher fuellte diese Methode nur die Liste. Damit stand nach
        jedem Aufbau (und nach jedem Klick auf „Ports aktualisieren") der ERSTE
        Port da, und „Verbinden" nahm ihn. Jetzt gewinnt in dieser Reihenfolge:
        ein ausdruecklich uebergebener Port, sonst die aktuelle Auswahl, sonst
        der in ``universes.json`` gespeicherte.

        OUT-73: und wenn es keinen davon gibt — frischer Datenordner — NICHT
        mehr der erste Eintrag des Betriebssystems. Das war auf einem
        Linux-Rechner ein ``/dev/ttyS…`` ohne Geraet, unter Windows ``COM1``:
        „Verbinden" richtete einen toten Anschluss ein und speicherte ihn, der
        eingesteckte Enttec blieb ohne Universum. Jetzt steht der erkannte
        Adapter oben und ist vorgewaehlt; Anschluesse ohne USB-Geraet stehen nur
        mit „Alle Anschlüsse zeigen" in der Liste. Ohne erkannten Adapter bleibt
        die Auswahl leer (Regeln in ``anschluss_auswahl``).
        """
        aktuell = (bevorzugt or self._combo_port.currentData()
                   or _gespeicherter_enttec_port())
        alle_zeigen = self._check_alle_ports.isChecked()
        # OUT-81: unter Linux zusaetzlich die stabilen Namen aus
        # /dev/serial/by-id, je direkt unter ihrem Anschluss.
        anschluesse = anschluss_auswahl.mit_stabilen_namen(
            anschluss_auswahl.ordnen(serial.tools.list_ports.comports()))
        self._anschluesse = anschluesse
        # Der Neuaufbau meldet jede Zwischenauswahl — die Hinweiszeile wird
        # einmal am Ende gesetzt, nicht je Eintrag.
        war_blockiert = self._combo_port.blockSignals(True)
        try:
            self._combo_port.clear()
            for a in anschluss_auswahl.sichtbare(
                    anschluesse, alle_zeigen, immer=(aktuell,)):
                self._combo_port.addItem(a.text, a.device)
            if aktuell:
                self._enttec_port_waehlen(aktuell)
            else:
                vorschlag = anschluss_auswahl.vorschlag(anschluesse)
                if vorschlag:
                    self._enttec_port_waehlen(vorschlag)
                elif self._combo_port.count():
                    # Nur fremde USB-Geraete (oder, mit Haken, Anschluesse ohne
                    # Geraet): keinen davon von selbst waehlen.
                    self._combo_port.insertItem(0, "— Anschluss wählen —", "")
                    self._combo_port.setCurrentIndex(0)
            if self._combo_port.count() == 0:
                self._combo_port.addItem("Kein Port gefunden", "")
        finally:
            self._combo_port.blockSignals(war_blockiert)
        self._port_hinweis_nachziehen()

    def _port_hinweis_nachziehen(self):
        """OUT-73: die Zeile unter der Portliste (leer = unsichtbar).

        Rechnet mit der zuletzt eingelesenen Liste — ein Wechsel der Auswahl
        fragt das Betriebssystem nicht neu ab.
        """
        text = anschluss_auswahl.hinweis(
            getattr(self, "_anschluesse", ()),
            self._combo_port.currentData() or "",
            self._check_alle_ports.isChecked())
        self._lbl_port_hinweis.setText(text)
        self._lbl_port_hinweis.setVisible(bool(text))

    def _enttec_port_waehlen(self, port: str | None):
        """Einen Port in der Liste auswaehlen; fehlt er, ihn sichtbar machen.

        ★ Der fehlende Port darf NICHT still auf den ersten zurueckfallen —
        genau das ist der Fehler, den OUT-50 behebt. Ein Enttec-Kabel steckt mal
        woanders, ein Portname kann von einer anderen Plattform stammen
        (``COM3`` auf Linux, HW-5b). Faellt die Auswahl dann stumm auf ein
        fremdes FTDI-Geraet, oeffnet „Verbinden" das falsche Geraet **und
        speichert es**. Deshalb dasselbe Vorgehen wie bei der Netzwerkkarte
        (NET-04): als „derzeit nicht gefunden" anhaengen und auswaehlen. Ein
        Klick auf „Verbinden" scheitert dann sichtbar im Status-Label — das ist
        die ehrlichere von zwei Fehlermeldungen.
        """
        if not port:
            return
        i = self._combo_port.findData(port)
        if i >= 0:
            self._combo_port.setCurrentIndex(i)
            return
        self._combo_port.addItem(f"{port} — derzeit nicht gefunden", port)
        self._combo_port.setCurrentIndex(self._combo_port.count() - 1)

    def _connect_enttec(self):
        port = self._combo_port.currentData()
        if not port:
            self._lbl_enttec_status.setText("Kein Port gewählt")
            return
        univ = self._spin_enttec_univ.value()
        state = get_state()
        om = state.output_manager

        # OUT-75 (d): laeuft auf diesem Universum schon eine ANDERE Ausgabe,
        # ersetzt „Verbinden“ sie. Bisher ohne ein Wort — vorher fragen.
        if not self._ersetzen_bestaetigt(om, univ, "Enttec", port):
            self._lbl_enttec_status.setText(
                "Abgebrochen — die bisherige Ausgabe läuft weiter")
            return
        if not self._univ_vor_nachladen():                 # OUT-85
            self._lbl_enttec_status.setText(_UNIV_ABGEBROCHEN)
            return

        # Sicherstellen dass das Universe existiert
        if univ not in state.universes:
            state.universes[univ] = om.add_universe(univ)

        # add_enttec() ist thread-sicher: es schliesst eine evtl. offene
        # Verbindung auf demselben Port/Universe selbst (unter dem Output-Lock),
        # bevor es die neue oeffnet. KEIN direkter Zugriff auf om._enttec_outputs
        # aus dem UI-Thread mehr -> verhindert den Deadlock mit dem Output-Thread.
        try:
            # MU-01: erst ALLE Alt-Adapter dieses Universums entfernen/schliessen
            # (auch ArtNet/sACN), sonst bleibt bei einem Cross-Typ-Wechsel der alte
            # Adapter aktiv -> Doppel-Output/Leak. Analog apply_output_config (OUT-05).
            # OUT-80: die gespeicherte Seriennummer kommt mit, solange der Port
            # derselbe ist. Ein ausdruecklich anderer Port meint einen anderen
            # Dongle (Gegenpruefung) — dann die Nummer des Dongles dort oder
            # keine, s. ``_enttec_seriennr_fuer``.
            sn = _enttec_seriennr_fuer(univ, port, om)
            _nachfolger_ansagen(om, univ, "enttec", port)      # OUT-72
            om.remove_output(univ)
            if sn:
                om.add_enttec(univ, port, seriennr=sn)
            else:
                om.add_enttec(univ, port)
            # QA-50: „(gespeichert)" nur sagen, wenn es auch gespeichert ist.
            # ★ OUT-74: der Adapter gehoert jetzt DIESEM Universum — jede
            # andere Zeile mit demselben Anschluss wird im selben
            # Schreibvorgang abgeraeumt. `add_enttec` hat den Anschluss auf dem
            # anderen Universum schon geschlossen; ohne das Abraeumen stand er
            # dort weiter in der Datei und kam beim naechsten Start zurueck.
            geraeumt: list[int] = []
            # OUT-80 (Gegenpruefung 2): ``add_enttec`` kann den Dongle schon
            # geoeffnet und seine Nummer gelernt haben (In-Prozess-Pfad) — die
            # gilt, nicht ``""``. Danach erfaehrt der Manager, was in der Datei
            # steht; eine erst spaeter gelernte meldet er so erneut.
            sn = _laufende_seriennr(om, univ) or sn or ""
            gespeichert = _persist_output(univ, "Enttec", port,
                                          abgeraeumt=geraeumt,
                                          enttec_seriennr=sn)
            gemerkt = getattr(om, "enttec_seriennr_gespeichert", None)
            if gespeichert and callable(gemerkt):
                gemerkt(univ, sn)
            self._enttec_umzug = adapter_zeilen.umzug_text(geraeumt, univ)
            self._enttec_hinweise_nachfuehren(state, univ, port, geraeumt)
            self._univ_tabelle_nachladen()   # OUT-58, wie A3D-15 beim Art-Net
            # ★ OUT-51: NICHT „Verbunden" melden. `add_enttec` startet den
            # Serial-Worker, mehr weiss es in diesem Moment nicht — der Port
            # kann tot sein, und dann stand hier trotzdem gruen „Verbunden".
            # Der Erfolg, den dieser Zweig sicher kennt, ist „eingerichtet und
            # gespeichert"; ob DMX rausgeht, sagt erst der Adapter selbst,
            # gleich, und dann traegt es `_enttec_status_nachtragen` nach.
            self._lbl_enttec_status.setText(_mit_umzug(self,
                f"Eingerichtet: {port} → Universum {univ} "
                f"{'(gespeichert)' if gespeichert else '(NICHT gespeichert!)'}, "
                f"verbinde …"))
            self._enttec_pruef_univ = univ
            self._enttec_pruef_versuche = 0
            self._enttec_status_pruefen_spaeter()
        except Exception as e:
            self._lbl_enttec_status.setText(f"Fehler: {e}")

    # ── OUT-74: ein Adapter, ein Universum ───────────────────────────────────

    @staticmethod
    def _enttec_hinweise_nachfuehren(state, univ: int, port: str, geraeumt):
        """Die Hinweise der Statusleiste auf den Stand nach „Verbinden" bringen.

        ``enttec_port_notes`` fuellt sonst nur ``apply_output_config`` (beim
        Start). Stand dort „Adapter auf zwei Universen" oder ein falscher
        Anschluss, blieb „Enttec: falsch konfiguriert" bis zum Neustart
        stehen, obwohl der Bediener es eben behoben hat.
        """
        OutputConfigDialog._adapter_hinweise_nachfuehren(state, univ, geraeumt)
        notes = getattr(state, "enttec_port_notes", None)
        if not isinstance(notes, dict):
            return
        try:
            notes[univ] = _diagnose_enttec_port(port)
        except Exception:
            notes.pop(univ, None)

    @staticmethod
    def _adapter_hinweise_nachfuehren(state, univ: int, geraeumt):
        """Was fuer JEDEN Adaptertyp gilt (Enttec, uDMX): die Liste der
        doppelten Adapter neu lesen (Banner) und die Hinweise der beteiligten
        Universen verwerfen — sie stammen aus dem Stand vor „Verbinden“."""
        if hasattr(state, "adapter_konflikte"):
            try:
                state.adapter_konflikte = adapter_zeilen.doppelte(
                    _load_universe_config())
            except Exception as e:
                print(f"[output_config] Adapter-Pruefung: {e}")
        notes = getattr(state, "enttec_port_notes", None)
        if not isinstance(notes, dict):
            return
        for nummer in list(geraeumt) + [univ]:
            notes.pop(nummer, None)

    # ── OUT-75: Rueckfrage vor dem Ersetzen einer laufenden Ausgabe ──────────

    def _ersetzen_bestaetigt(self, om, univ: int, weg: str, ziel: str) -> bool:
        """``True`` = es darf eingerichtet werden.

        Gefragt wird nur, wenn auf diesem Universum gerade eine ANDERE Ausgabe
        laeuft (anderer Weg oder anderes Ziel). Dieselbe Ausgabe noch einmal
        einzurichten ist kein Ersetzen. Vorgabe ist „Nein“: ein versehentliches
        Enter darf eine laufende Ausgabe nicht beenden.
        """
        andere = _andere_ausgaben(om, univ, weg, ziel)
        if not andere:
            return True
        liste = "\n".join(
            "  •  " + _ausgabe_text(str(e.get("weg") or ""), str(e.get("ziel") or ""))
            for e in andere)
        antwort = QMessageBox.question(
            self, "Laufende Ausgabe ersetzen?",
            f"Universum {univ} gibt gerade aus über:\n{liste}\n\n"
            f"Soll das durch {_ausgabe_text(weg, ziel)} ersetzt werden? "
            f"Die bisherige Ausgabe endet dann.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        return antwort == QMessageBox.StandardButton.Yes

    # ── OUT-51: den echten Verbindungsstatus nachtragen ──────────────────────

    def _enttec_status_pruefen_spaeter(self, ms: int = 900):
        """Den Adapter gleich noch einmal fragen — der Timer haengt am Dialog.

        ``QTimer(self)`` statt ``QTimer.singleShot``: so stirbt der Timer mit
        dem Dialog. Ein freier SingleShot dagegen feuerte auch dann noch, wenn
        der Nutzer den Dialog laengst geschlossen hat — der Slot liefe auf ein
        zerstoertes C++-Objekt (``RuntimeError``).
        """
        t = getattr(self, "_enttec_pruef_timer", None)
        if t is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._enttec_status_nachtragen)
            self._enttec_pruef_timer = t
        t.start(ms)

    def _enttec_status_nachtragen(self):
        """Meldet, ob der eben eingerichtete Adapter WIRKLICH sendet.

        Solange der Worker noch im Verbindungsaufbau steckt, fragt die Methode
        gedrosselt weiter (bis ``_MAX_PRUEF_VERSUCHE``) — der Spawn des
        Serial-Prozesses und das Oeffnen des Ports brauchen ein paar hundert
        Millisekunden, und in dieser Zeit waere jede der beiden Endaussagen
        falsch.
        """
        from src.core.dmx.output_manager import (
            geraet_zustand, ZUSTAND_SENDET, ZUSTAND_TOT, ZUSTAND_VERBINDET)
        univ = getattr(self, "_enttec_pruef_univ", None)
        if univ is None:
            return
        try:
            dev = get_state().output_manager._enttec_outputs.get(univ)
        except Exception:
            dev = None
        if dev is None:
            # Adapter ist inzwischen wieder weg (anderer Tab, Universe-Wechsel)
            # -> keine Meldung ueber etwas, das es nicht mehr gibt.
            return
        zustand = geraet_zustand(dev)
        port = getattr(dev, "port", "?")
        if zustand == ZUSTAND_VERBINDET:
            self._enttec_pruef_versuche += 1
            if self._enttec_pruef_versuche < self._MAX_PRUEF_VERSUCHE:
                self._enttec_status_pruefen_spaeter()
                return
            # Nach der Anlaufzeit immer noch „verbindet": das ist keine
            # Erfolgsmeldung mehr, aber auch kein bewiesener Ausfall.
            self._lbl_enttec_status.setText(_mit_umzug(self,
                f"{port} → Universum {univ}: antwortet nicht — Port/Kabel prüfen"))
            return
        if zustand == ZUSTAND_SENDET:
            self._lbl_enttec_status.setText(_mit_umzug(self,
                f"Verbunden: {port} → Universum {univ} (gespeichert)"))
        elif zustand == ZUSTAND_TOT:
            self._lbl_enttec_status.setText(_mit_umzug(self,
                f"{port} → Universum {univ}: Port lässt sich nicht öffnen — "
                f"gespeichert, aber es geht kein DMX raus"))
        else:
            # Der Adapter kann keine Auskunft geben (In-Prozess-Fallback ohne
            # Statusfeld). Dann bleibt die ehrliche Teilaussage stehen.
            self._lbl_enttec_status.setText(_mit_umzug(self,
                f"Eingerichtet: {port} → Universum {univ} (gespeichert)"))

    # ── OUT-68: uDMX-Adapter ─────────────────────────────────────────────────

    def _tab_gewechselt(self, index: int):
        """Beim ERSTEN Oeffnen des uDMX-Reiters von selbst suchen — nicht schon
        beim Dialogbau: wer nur Art-Net einstellt, soll keinen USB-Zugriff
        ausloesen."""
        if index == getattr(self, "_udmx_tab_index", -1) and not self._udmx_gesucht:
            self._udmx_suche_starten()

    def _udmx_suche_knopf(self):
        self._udmx_suche_starten()

    def _udmx_suche_starten(self):
        """Adapter im Hilfs-Thread aufzaehlen; das Ergebnis holt ein Timer ab.

        Der Thread bekommt nur ein Ergebnis-Dict, nie ``self`` — er darf den
        Dialog ueberleben, ohne ein Qt-Objekt anzufassen."""
        import threading
        t = self._udmx_such_thread
        if t is not None and t.is_alive():
            return
        self._udmx_gesucht = True
        self._lbl_udmx_status.setText("Suche Adapter …")
        ergebnis: dict = {}
        self._udmx_such_ergebnis = ergebnis

        def lauf(ziel=ergebnis):
            ziel.update(_udmx_suchen())

        self._udmx_such_thread = threading.Thread(
            target=lauf, name="UdmxSuche", daemon=True)
        self._udmx_such_thread.start()
        timer = getattr(self, "_udmx_such_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setInterval(100)
            timer.timeout.connect(self._udmx_suche_abholen)
            self._udmx_such_timer = timer
        timer.start()

    def _udmx_suche_abholen(self):
        t = self._udmx_such_thread
        if t is not None and t.is_alive():
            return
        timer = getattr(self, "_udmx_such_timer", None)
        if timer is not None:
            timer.stop()
        self._udmx_liste_zeigen(getattr(self, "_udmx_such_ergebnis", None) or {})

    def _udmx_liste_zeigen(self, ergebnis: dict):
        """Suchergebnis in die Auswahl uebernehmen — ohne die Auswahl zu
        verlieren (gleiche Regel wie ``_refresh_ports``)."""
        from src.core.dmx import udmx
        aktuell = self._combo_udmx.currentData() or _patch_text(
            _gespeicherte_ausgabe_zeile("uDMX") or {})
        geraete = list(ergebnis.get("geraete") or [])
        self._combo_udmx.clear()
        for beschriftung, schluessel in geraete:
            self._combo_udmx.addItem(beschriftung, schluessel)
        if aktuell:
            self._udmx_adapter_waehlen(aktuell, "derzeit nicht gefunden")
        code = int(ergebnis.get("code") or udmx.G_OK)
        # OUT-76: steckt ein Adapter, dem unter Windows der Treiber fehlt, ist
        # DAS die Auskunft — mit dem Weg dorthin, statt „eingesteckt?“ oder
        # einer Liste, die aussieht, als waere alles in Ordnung.
        from src.ui import udmx_treiber_hinweis
        treiber = udmx_treiber_hinweis.nach_suche(ergebnis)
        if treiber is not None:
            if self._combo_udmx.count() == 0:
                self._combo_udmx.addItem("Adapter ohne Treiber — siehe unten", "")
            self._lbl_udmx_status.setText(treiber[0])
            self._lbl_udmx_hinweis.setText(treiber[1])
            return
        if code != udmx.G_OK:
            if self._combo_udmx.count() == 0:
                self._combo_udmx.addItem("Keine Adapter-Suche möglich", "")
            self._lbl_udmx_status.setText("Adapter-Suche nicht möglich")
            self._lbl_udmx_hinweis.setText(str(ergebnis.get("text") or
                                               udmx.grund_text(code)))
            return
        if not geraete:
            if self._combo_udmx.count() == 0:
                self._combo_udmx.addItem("Kein Adapter gefunden", "")
            self._lbl_udmx_status.setText("Kein uDMX-Adapter gefunden")
            hinweis = "Kein uDMX-Adapter gefunden — eingesteckt?"
            if ergebnis.get("unklar"):
                hinweis = udmx.grund_text(udmx.G_NAME_UNKLAR)
            elif os.name == "nt":
                hinweis += " " + udmx.rechte_hinweis()
            self._lbl_udmx_hinweis.setText(hinweis)
            return
        self._lbl_udmx_status.setText(
            f"{len(geraete)} Adapter gefunden — „Verbinden“ richtet ihn ein")
        self._lbl_udmx_hinweis.setText(
            udmx.grund_text(udmx.G_NAME_UNKLAR) if ergebnis.get("unklar") else "")

    def _udmx_adapter_waehlen(self, schluessel: str, zusatz: str):
        """Einen Adapter auswaehlen; fehlt er in der Liste, sichtbar anhaengen
        statt still auf den ersten zu fallen (wie ``_enttec_port_waehlen``)."""
        if not schluessel:
            return
        i = self._combo_udmx.findData(schluessel)
        if i < 0:
            self._combo_udmx.addItem(f"{schluessel} — {zusatz}", schluessel)
            i = self._combo_udmx.count() - 1
        self._combo_udmx.setCurrentIndex(i)

    def _connect_udmx(self):
        schluessel = self._combo_udmx.currentData()
        if not schluessel:
            self._lbl_udmx_status.setText(
                "Kein Adapter gewählt — erst „Adapter suchen“")
            return
        univ = self._spin_udmx_univ.value()
        state = get_state()
        om = state.output_manager
        # OUT-75 (d): eine andere laufende Ausgabe dieses Universums wird ersetzt.
        if not self._ersetzen_bestaetigt(om, univ, "uDMX", schluessel):
            self._lbl_udmx_status.setText(
                "Abgebrochen — die bisherige Ausgabe läuft weiter")
            return
        if not self._univ_vor_nachladen():                 # OUT-85
            self._lbl_udmx_status.setText(_UNIV_ABGEBROCHEN)
            return

        if univ not in state.universes:
            state.universes[univ] = om.add_universe(univ)
        try:
            # MU-01: erst ALLE Alt-Adapter dieses Universums entfernen.
            _nachfolger_ansagen(om, univ, "udmx", schluessel)   # OUT-72
            om.remove_output(univ)
            # Oeffnet nichts im UI-Thread: add_udmx startet nur den Sender.
            om.add_udmx(univ, schluessel)
            # OUT-74: ein Adapter, ein Universum — wie beim Enttec verliert
            # jede andere Zeile denselben Adapter im selben Schreibvorgang.
            geraeumt: list[int] = []
            gespeichert = _persist_output(univ, "uDMX", schluessel,
                                          abgeraeumt=geraeumt)
            self._udmx_umzug = adapter_zeilen.umzug_text(geraeumt, univ)
            self._adapter_hinweise_nachfuehren(state, univ, geraeumt)
            self._univ_tabelle_nachladen()
            self._lbl_udmx_status.setText(_mit_umzug(
                self,
                f"Eingerichtet: {schluessel} → Universum {univ} "
                f"{'(gespeichert)' if gespeichert else '(NICHT gespeichert!)'}, "
                f"verbinde …", "_udmx_umzug"))
            self._udmx_pruef_univ = univ
            self._udmx_pruef_versuche = 0
            self._udmx_status_pruefen_spaeter()
        except Exception as e:
            self._lbl_udmx_status.setText(f"Fehler: {e}")

    def _udmx_status_pruefen_spaeter(self, ms: int = 900):
        t = getattr(self, "_udmx_pruef_timer", None)
        if t is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._udmx_status_nachtragen)
            self._udmx_pruef_timer = t
        t.start(ms)

    def _udmx_status_nachtragen(self):
        """Meldet, ob der eben eingerichtete Adapter WIRKLICH sendet — und wenn
        nicht, warum (Berechtigung, Treiber, pyusb, abgezogen)."""
        from src.core.dmx.output_manager import (
            geraet_zustand, ZUSTAND_SENDET, ZUSTAND_VERBINDET)
        univ = getattr(self, "_udmx_pruef_univ", None)
        if univ is None:
            return
        try:
            dev = get_state().output_manager._udmx_outputs.get(univ)
        except Exception:
            dev = None
        if dev is None:
            return
        zustand = geraet_zustand(dev)
        wer = getattr(dev, "port", "") or "Adapter"
        if zustand == ZUSTAND_VERBINDET:
            self._udmx_pruef_versuche += 1
            if self._udmx_pruef_versuche < self._MAX_PRUEF_VERSUCHE:
                self._udmx_status_pruefen_spaeter()
                return
            self._lbl_udmx_status.setText(_mit_umzug(
                self,
                f"{wer} → Universum {univ}: antwortet nicht — Adapter/Kabel prüfen",
                "_udmx_umzug"))
            return
        if zustand == ZUSTAND_SENDET:
            self._lbl_udmx_status.setText(_mit_umzug(
                self, f"Verbunden: {wer} → Universum {univ} (gespeichert)",
                "_udmx_umzug"))
            self._lbl_udmx_hinweis.setText("")
            return
        grund = ""
        f = getattr(dev, "grund_text", None)
        if callable(f):
            try:
                grund = str(f() or "")
            except Exception:
                grund = ""
        self._lbl_udmx_status.setText(_mit_umzug(
            self,
            f"{wer} → Universum {univ}: sendet nicht — gespeichert, aber es "
            f"geht kein DMX raus", "_udmx_umzug"))
        self._lbl_udmx_hinweis.setText(grund or "Adapter prüfen und neu einstecken.")
        self._udmx_treiber_schritte_zeigen(dev, grund)

    def _udmx_treiber_schritte_zeigen(self, dev, grund: str):
        """OUT-76: scheitert der eingerichtete Adapter unter Windows am
        Treiber, stehen unter dem Status die Schritte mit Links — nicht nur
        der eine Satz aus ``grund_text``."""
        from src.core.dmx import udmx, usb_treiber_windows
        from src.ui import udmx_treiber_hinweis
        try:
            code = int(dev.grund())
        except Exception:
            return
        if code != udmx.G_TREIBER_FEHLT or not usb_treiber_windows.ist_windows():
            return
        vid, pid, _serie, _ort = udmx.schluessel_lesen(getattr(dev, "port", ""))
        kennung = f"{vid:04x}:{pid:04x}" if vid is not None else ""
        self._lbl_udmx_hinweis.setText(udmx_treiber_hinweis.schritte_html(
            kennung, "Der Adapter ist da, lässt sich aber nicht öffnen — unter "
                     "Windows fehlt ihm der Treiber."))

    # ── OUT-70: Assistent „Interface einrichten…“ ────────────────────────────

    def _assistent_oeffnen(self):
        """Den Assistenten zeigen. Er richtet ueber :meth:`_assistent_einrichten`
        ein — also ueber dieselben Wege wie die Reiter, nicht ueber einen
        zweiten. Danach ggf. in den Art-Net-Reiter wechseln."""
        from src.ui.widgets.interface_assistent import InterfaceAssistent
        dlg = InterfaceAssistent(self, state=get_state(),
                                 einrichten=self._assistent_einrichten)
        dlg.exec()
        if dlg.artnet_gewuenscht:
            self._tabs.setCurrentIndex(self._artnet_tab_index)
        return dlg

    def _assistent_einrichten(self, art: str, ziel: str, universum: int) -> str:
        """Eine vom Assistenten gewaehlte Ausgabe anlegen — exakt der Weg des
        jeweiligen Reiters (Auswahl setzen, „Verbinden“). Liefert den Satz aus
        dem Status-Label des Reiters."""
        if art == "Enttec":
            self._refresh_ports(bevorzugt=ziel)
            self._spin_enttec_univ.setValue(int(universum))
            self._connect_enttec()
            return self._lbl_enttec_status.text()
        if art == "uDMX":
            self._udmx_gesucht = True       # Reiter soll die Wahl nicht ersetzen
            self._udmx_adapter_waehlen(ziel, "vom Assistenten gewählt")
            self._spin_udmx_univ.setValue(int(universum))
            self._connect_udmx()
            return self._lbl_udmx_status.text()
        return f"Die Ausgabe-Art „{art}“ lässt sich hier nicht einrichten."

    def _sync_artnet_start_univ_default(self):
        """A3D-15: die Startuniversum-Spinbox auf einen sinnvollen Wert fuer das
        aktuell gewaehlte interne Universum stellen — eine bereits gespeicherte
        externe Art-Net-Universe, sonst den abwaertskompatiblen Default (univ-1).
        Verhindert, dass ein „Übernehmen" ohne bewusste Eingabe auf Universe 0
        (Spinbox-Minimum) setzt, und zeigt eine gespeicherte Wahl nach Reload/
        Universumswechsel wieder an."""
        univ = self._spin_artnet_univ.value()
        persisted = None
        try:
            for r in _load_universe_config():
                if int(r.get("num", -1)) == univ and (r.get("output") or "") == "ArtNet":
                    v = r.get("out_universe")
                    if v is not None and str(v).strip() != "":
                        persisted = int(v)
                    break
        except (ValueError, TypeError):
            persisted = None
        target = persisted if persisted is not None else max(0, univ - 1)
        self._spin_artnet_start_univ.blockSignals(True)
        self._spin_artnet_start_univ.setValue(target)
        self._spin_artnet_start_univ.blockSignals(False)

    def _apply_artnet(self):
        univ = self._spin_artnet_univ.value()
        state = get_state()
        if not self._check_artnet.isChecked():
            # MU-02 (+Review): Abwaehlen raeumt das beim Apply belegte Universum
            # (nicht den aktuellen Spin-Wert — der koennte inzwischen auf ein fremdes
            # Universum zeigen und dessen Adapter faelschlich killen).
            if self._artnet_active_univ is not None:
                # OUT-71: abgewaehlt = der Ausgang geht wirklich -> dunkel enden.
                state.output_manager.remove_output(self._artnet_active_univ,
                                                   schlussbild=True)
                self._artnet_active_univ = None
            self._lbl_artnet_status.setText("Inaktiv")
            return
        ip = self._edit_artnet_ip.text().strip() or "255.255.255.255"
        # OUT-85 (1): eine ungueltige Ziel-IP („abc“, „999.1.1“) wurde
        # angenommen, gespeichert und als „Aktiv (gespeichert)“ gemeldet.
        # Jetzt abgelehnt, BEVOR eine laufende Ausgabe ersetzt wird.
        from src.ui.widgets.wled_auswahl import ipv4_gueltig
        if not ipv4_gueltig(ip):
            self._lbl_artnet_status.setText(
                f"Nicht übernommen: „{ip}“ ist keine gültige IP-Adresse. "
                f"Bitte z. B. 192.0.2.10 eingeben (leer = an alle im Netz).")
            return
        # OUT-75 (d): eine andere laufende Ausgabe dieses Universums wird ersetzt.
        if not self._ersetzen_bestaetigt(state.output_manager, univ, "Art-Net", ip):
            self._lbl_artnet_status.setText(
                "Abgebrochen — die bisherige Ausgabe läuft weiter")
            return
        if not self._univ_vor_nachladen():                 # OUT-85
            self._lbl_artnet_status.setText(_UNIV_ABGEBROCHEN)
            return
        # OUT-04: NUR das gewählte Universum belegen. Die frühere Schleife über ALLE
        # Universen überschrieb jede andere Adapter-Zuweisung — live UND in
        # universes.json (`_persist_output` je Universum) → Mixed-Setups zerstört.
        # `_persist_output` aktualisiert jetzt nur diese eine Zeile, andere bleiben.
        if univ not in state.universes:
            state.universes[univ] = state.output_manager.add_universe(univ)
        # MU-01: erst ALLE Alt-Adapter dieses Universums entfernen/schliessen, sonst
        # bleibt bei einem Cross-Typ-Wechsel (z. B. Enttec->ArtNet) der alte Adapter
        # aktiv -> Doppel-Output/Leak. Analog apply_output_config (OUT-05).
        # A3D-15: externe Art-Net-Universe aus der (bisher toten) Startuniversum-
        # Spinbox durchreichen. Weicht sie NICHT vom Default (univ-1) ab -> None,
        # damit der Send-Pfad den abwaertskompatiblen Default (univ_num-1) nutzt und
        # universes.json sauber bleibt (Konvention "leer = Default", wie die Tabelle).
        start = self._spin_artnet_start_univ.value()
        out_u = start if start != univ - 1 else None
        _nachfolger_ansagen(state.output_manager, univ, "artnet", ip, out_u)  # OUT-72
        state.output_manager.remove_output(univ)
        state.output_manager.add_artnet(univ, ip, out_universe=out_u)
        self._artnet_active_univ = univ   # MU-02: fuer korrektes Abwaehlen merken
        gespeichert = _persist_output(univ, "ArtNet", ip, out_universe=out_u)
        # A3D-15 (Review-Fund #2): die Universe-Tabelle wurde nur beim Setup gefuellt
        # und kennt die eben persistierte externe Universe nicht -> ein spaeteres
        # „Speichern" im Universen-Tab wuerde sie aus der (stalen, leeren) Ext-Zelle
        # ueberschreiben. Tabelle neu laden, damit die Ext-Zelle den aktuellen Stand
        # zeigt und Tab und Datei konsistent bleiben.
        self._univ_tabelle_nachladen()
        _ext_txt = f" → Art-Net-Universum {start}" if out_u is not None else ""
        # QA-50: „(gespeichert)" nur, wenn die Datei wirklich geschrieben wurde.
        self._lbl_artnet_status.setText(
            f"Aktiv → {ip} · Universum {univ}{_ext_txt} "
            f"{'(gespeichert)' if gespeichert else '(NICHT gespeichert!)'}")

    # ── Universe Manager ─────────────────────────────────────────────────────

    def _univ_tabelle_nachladen(self):
        """Universen-Tab nach einem „Übernehmen"/„Verbinden" neu aus der Datei
        laden. Die Tabelle wird sonst nur beim Dialogbau gefuellt; ein spaeteres
        „Speichern" dort schrieb die alte Zeile zurueck und loeschte damit, was
        der Ausgabe-Tab eben gespeichert hatte. A3D-15 tat das nur fuer Art-Net;
        Enttec-„Verbinden" und sACN-„Übernehmen" liessen die Tabelle stehen (OUT-58)."""
        try:
            self._univ_load_table()
        except Exception as e:
            print(f"[output_config] ERROR: Universen-Tabelle nicht neu geladen: {e}")

    def _univ_load_table(self):
        rows = _load_universe_config()
        # OUT-50 (Review-Fund am eigenen Diff): dieselbe Haertung wie in
        # `_patch_text` — steht in der von Hand editierbaren Datei eine Zahl
        # oder eine Liste, wo ein Text erwartet wird, warf der
        # QTableWidgetItem-Konstruktor beim Dialog-Bau. Der Ausgabe-Dialog liess
        # sich dann gar nicht mehr oeffnen, also ausgerechnet das Werkzeug zum
        # Reparieren. Nicht-Zeilen fliegen raus, Werte werden zu Text gemacht.
        rows = [r for r in rows if isinstance(r, dict)]
        if not rows:
            # Provide an initial example row
            rows = [{"num": 1, "name": "Main", "output": "Disabled", "patch": ""}]
        self._univ_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            num_item = QTableWidgetItem(str(r.get("num", i + 1)))
            num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._univ_table.setItem(i, 0, num_item)
            self._univ_table.setItem(i, 1, QTableWidgetItem(str(r.get("name", "Universe"))))
            combo = _ausgabe_typ_combo(str(r.get("output", "Disabled")))
            self._univ_table.setCellWidget(i, 2, combo)
            self._univ_table.setItem(i, 3, QTableWidgetItem(_patch_text(r)))
            # OUT-03: externe Universe-Nummer (leer = Default). None/fehlt -> "".
            ext = r.get("out_universe")
            ext_item = QTableWidgetItem("" if ext is None else str(ext))
            ext_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._univ_table.setItem(i, 4, ext_item)
            # OUT-80: gespeicherte Seriennummer mitfuehren (die Tabelle baut
            # die Zeilen beim Speichern neu) und gekuerzt zeigen.
            try:
                num0 = int(r.get("num", i + 1))
            except (TypeError, ValueError):
                num0 = None
            num_item.setData(Qt.ItemDataRole.UserRole, {
                "num0": num0, "sn": enttec_konfig.aus_zeile(r),
                "patch0": str(r.get("patch") or ""), "vergessen": False})
            self._univ_dongle_zelle(i)
        self._univ_stand_merken()                          # OUT-85 (2)

    # ── OUT-80: Dongle-Seriennummer je Zeile ─────────────────────────────────

    def _univ_meta(self, zeile: int) -> dict:
        item = self._univ_table.item(zeile, 0)
        meta = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        return dict(meta) if isinstance(meta, dict) else {}

    def _univ_dongle_zelle(self, zeile: int):
        """Spalte „Dongle“: gekuerzte Seriennummer, „—“ ohne, oder der Hinweis,
        dass sie beim Speichern vergessen wird. Nur lesbar."""
        meta = self._univ_meta(zeile)
        if meta.get("vergessen"):
            text, tip = "wird neu zugeordnet", (
                "Beim Speichern wird die Seriennummer vergessen; das Universum "
                "lernt danach den Dongle an seinem Port.")
        elif meta.get("sn"):
            text = f"Seriennr. {_kurz(meta['sn'])}"
            tip = ("Dieses Universum sucht seinen Enttec an dieser "
                   "Seriennummer, auch an einem anderen Port.")
        else:
            text, tip = "—", "Keine Enttec-Seriennummer gespeichert."
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item.setToolTip(tip)
        self._univ_table.setItem(zeile, 5, item)

    def _univ_kontextmenue(self, pos):
        from PySide6.QtWidgets import QMenu
        zeile = self._univ_table.rowAt(pos.y())
        if zeile < 0:
            return
        self._univ_table.selectRow(zeile)
        menue = QMenu(self)
        akt = menue.addAction("Dongle neu zuordnen (Seriennummer vergessen)")
        akt.setEnabled(bool(self._univ_meta(zeile).get("sn")))
        # Kein selbst fangendes lambda (OUT-50: haelt den Dialog fest).
        from functools import partial
        akt.triggered.connect(partial(self._univ_dongle_vergessen, zeile))
        menue.exec(self._univ_table.viewport().mapToGlobal(pos))

    def _univ_dongle_vergessen(self, zeile=None, *_signal):
        """„Dongle neu zuordnen“: die gespeicherte Seriennummer der Zeile wird
        beim naechsten Speichern geloescht (Feld leer = vergessen)."""
        if not isinstance(zeile, int) or isinstance(zeile, bool):
            zeilen = sorted({i.row() for i in self._univ_table.selectedIndexes()})
        else:
            zeilen = [zeile]
        for z in zeilen:
            item = self._univ_table.item(z, 0)
            if item is None:
                continue
            meta = self._univ_meta(z)
            meta["vergessen"] = True
            item.setData(Qt.ItemDataRole.UserRole, meta)
            self._univ_dongle_zelle(z)

    def _univ_seriennr_fuer_speichern(self, zeile: int, entry: dict,
                                      frisch) -> str | None:
        """Was beim Speichern im Feld steht: ``""`` nach „neu zuordnen“; sonst
        die AKTUELLE Nummer der Datei (sie kann seit dem Laden der Tabelle im
        Hintergrund gelernt worden sein), sonst die geladene; ``None`` = Feld
        weglassen.

        Gegenpruefung: eine NEUE Zeile erbt nie eine Nummer aus der Datei —
        auch nicht die einer Zeile, die frueher dieselbe Universumsnummer
        hatte (sonst standen nach dem Umnummerieren zwei Zeilen auf einem
        Dongle). Eine Enttec-Zeile mit ausdruecklich geaendertem Port meint
        einen anderen Dongle: ``""``, das Universum lernt den am neuen Port."""
        meta = self._univ_meta(zeile)
        enttec = entry.get("output") == "Enttec"
        if meta.get("vergessen"):
            return ""
        alt = meta.get("num0")
        if alt is None:
            return "" if enttec else None
        if enttec and "patch0" in meta and not _gleicher_port(
                meta.get("patch0"), entry.get("patch")):
            return ""
        for r in frisch:
            try:
                if int(r.get("num", -1)) == int(alt):
                    sn = enttec_konfig.aus_zeile(r)
                    if sn is not None:
                        return sn
            except (TypeError, ValueError):
                continue
        return meta.get("sn")

    # ── OUT-82: WLED suchen / Matrix verteilen ───────────────────────────────

    #: Gesamt-Zeitgrenze der Suche (mDNS 1,5 s + je Treffer /json/info 1,5 s).
    WLED_ZEITGRENZE_S = 10.0

    def _univ_markierte_zeile(self) -> int:
        zeilen = sorted({i.row() for i in self._univ_table.selectedIndexes()})
        if zeilen:
            return zeilen[0]
        z = self._univ_table.currentRow()
        return z if z >= 0 else -1

    def _univ_zelle_text(self, zeile: int, spalte: int) -> str:
        item = self._univ_table.item(zeile, spalte)
        return item.text().strip() if item is not None else ""

    def _wled_suche_starten(self):
        """Suche im Hilfs-Thread (wie die uDMX-Suche): der Thread bekommt nur
        ein Ergebnis-Dict, nie ``self``; ein Timer holt ab. Die Oberflaeche
        bleibt bedienbar; nach ``WLED_ZEITGRENZE_S`` wird nicht mehr gewartet."""
        import threading
        import time
        from src.core.dmx import wled
        t = self._wled_such_thread
        if t is not None and t.is_alive():
            return
        manuell = []
        z = self._univ_markierte_zeile()
        if z >= 0:
            ip = self._univ_zelle_text(z, 3)
            if ip and all(c.isdigit() or c == "." for c in ip):
                manuell.append(ip)
        ergebnis: dict = {}
        self._wled_such_ergebnis = ergebnis
        self._wled_such_ende = time.monotonic() + self.WLED_ZEITGRENZE_S
        self._btn_wled_suchen.setEnabled(False)
        self._lbl_wled_status.setText("Suche WLED-Geräte …")

        def lauf(ziel=ergebnis, manuell=manuell):
            try:
                ziel["geraete"] = wled.wled_suchen(manuell=manuell)
            except Exception as e:          # Netz weg o. ae. — nie den Dialog
                ziel["fehler"] = str(e)
                ziel["geraete"] = []

        self._wled_such_thread = threading.Thread(
            target=lauf, name="WledSuche", daemon=True)
        self._wled_such_thread.start()
        timer = getattr(self, "_wled_such_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setInterval(100)
            timer.timeout.connect(self._wled_suche_abholen)
            self._wled_such_timer = timer
        timer.start()

    def _wled_suche_abholen(self):
        import time
        t = self._wled_such_thread
        laeuft = t is not None and t.is_alive()
        if laeuft and time.monotonic() < getattr(self, "_wled_such_ende", 0):
            return
        self._wled_such_timer.stop()
        self._btn_wled_suchen.setEnabled(True)
        if laeuft:
            # Der Thread laeuft als Daemon aus; sein spaetes Ergebnis landet
            # nur im eigenen Dict und wird nicht mehr gezeigt.
            self._wled_such_thread = None
            self._lbl_wled_status.setText(
                "Zeitgrenze erreicht — kein WLED gemeldet. IP von Hand in "
                "„Patch“ eintragen.")
            return
        self._wled_ergebnis_zeigen(
            list((getattr(self, "_wled_such_ergebnis", None) or {}).get("geraete") or []))

    def _wled_ergebnis_zeigen(self, geraete: list[dict]):
        if not geraete:
            self._lbl_wled_status.setText(
                "Kein WLED gefunden (Multicast gesperrt?) — IP von Hand in "
                "„Patch“ eintragen und erneut suchen.")
            return
        from src.ui.dialog_hilfe import offen
        from src.ui.widgets.wled_auswahl import WledAuswahlDialog
        with offen(WledAuswahlDialog(geraete, self)) as dlg:
            if not dlg.exec():
                self._lbl_wled_status.setText(f"{len(geraete)} WLED gefunden.")
                return
            g = dlg.gewaehlt()
        if g:
            self._wled_eintragen(str(g.get("ip") or ""), g)

    def _wled_eintragen(self, ip: str, geraet: dict | None = None):
        """IP in die markierte Zeile (ohne Markierung: neue Zeile), Ausgang DDP."""
        if not ip:
            return
        z = self._univ_markierte_zeile()
        if z < 0:
            vorher = self._univ_table.rowCount()
            self._univ_add()
            if self._univ_table.rowCount() == vorher:
                return
            z = vorher
            if geraet and geraet.get("name"):
                self._univ_table.item(z, 1).setText(str(geraet["name"]))
        war_ddp = self._univ_typ(z) == "DDP"
        combo = self._univ_table.cellWidget(z, 2)
        if combo is not None:
            i = combo.findData("DDP")
            if i >= 0:
                combo.setCurrentIndex(i)
        self._univ_table.setItem(z, 3, QTableWidgetItem(ip))
        if not war_ddp:
            # Pruef-Fund: die Spalte hiess vorher z. B. Art-Net-Universum 3 —
            # bei DDP ist sie der BYTE-Offset; ein stehengebliebenes „3“
            # verschoebe jedes Pixel um eine Farbe. Ein einzelnes WLED
            # beginnt bei 0 (mehrere Teile: „Matrix verteilen…“).
            ext = QTableWidgetItem("0")
            ext.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._univ_table.setItem(z, 4, ext)
        self._lbl_wled_status.setText(
            f"{ip} in Zeile {z + 1} eingetragen — „Speichern“ übernimmt.")

    def _univ_zeile_fuer(self, num: int) -> int:
        for z in range(self._univ_table.rowCount()):
            try:
                if int(self._univ_zelle_text(z, 0)) == int(num):
                    return z
            except ValueError:
                continue
        vorher = self._univ_table.rowCount()
        self._univ_add()
        if self._univ_table.rowCount() == vorher:
            return -1
        self._univ_table.item(vorher, 0).setText(str(num))
        self._univ_table.item(vorher, 1).setText(f"Universe {num}")
        return vorher

    def _matrix_verteilen(self):
        from src.ui.dialog_hilfe import offen
        from src.ui.widgets import wled_auswahl
        try:
            geraete = wled_auswahl.matrix_geraete(get_state())
        except Exception as e:
            print(f"[output_config] Matrix-Geraete nicht lesbar: {e}")
            geraete = []
        if not geraete:
            self._lbl_wled_status.setText(
                "Keine Matrix aus dem LED-Matrix-Assistenten gepatcht.")
            return
        z = self._univ_markierte_zeile()
        ip = self._univ_zelle_text(z, 3) if z >= 0 else ""
        if not ip:
            ip = next((self._univ_zelle_text(r, 3)
                       for r in range(self._univ_table.rowCount())
                       if self._univ_typ(r) == "DDP"
                       and self._univ_zelle_text(r, 3)), "")
        with offen(wled_auswahl.MatrixVerteilenDialog(geraete, ip, self)) as dlg:
            if not dlg.exec():
                return
            g, ip = dlg.gewaehlt(), dlg.ip()
        if g and ip:
            self._matrix_eintragen(g, ip)

    def _univ_typ(self, zeile: int) -> str:
        combo = self._univ_table.cellWidget(zeile, 2)
        return ausgabe_typ_wert(combo) if combo is not None else ""

    def _matrix_eintragen(self, geraet: dict, ip: str):
        from src.core.dmx import wled
        verteilung = wled.ddp_verteilung(geraet["angaben"], int(geraet["start"]))
        fertig = 0
        for v in verteilung:
            z = self._univ_zeile_fuer(int(v["universum"]))
            if z < 0:
                break
            combo = self._univ_table.cellWidget(z, 2)
            if combo is not None:
                combo.setCurrentIndex(max(0, combo.findData("DDP")))
            self._univ_table.setItem(z, 3, QTableWidgetItem(ip))
            ext = QTableWidgetItem(str(int(v["offset"])))
            ext.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._univ_table.setItem(z, 4, ext)
            fertig += 1
        self._lbl_wled_status.setText(
            f"{fertig} von {len(verteilung)} Teil(en) von „{geraet['name']}“ "
            f"auf {ip} eingetragen — „Speichern“ übernimmt.")

    def _univ_belegte_nummern(self) -> set[int]:
        belegt: set[int] = set()
        for z in range(self._univ_table.rowCount()):
            try:
                belegt.add(int(self._univ_zelle_text(z, 0)))
            except ValueError:
                continue
        return belegt

    def _univ_add(self):
        row = self._univ_table.rowCount()
        # ★ OUT-84: vorher `row + 1` — nach dem Loeschen von U1 (U2 bleibt)
        # bekam die neue Zeile wieder die 2, und „Speichern“ ueberschrieb damit
        # still den DDP-Ausgang auf U2. Jetzt die kleinste freie Nummer.
        belegt = self._univ_belegte_nummern()
        frei = next((n for n in range(_UNIVERSE_MIN, _UNIVERSE_MAX + 1)
                     if n not in belegt), None)
        if row >= 32 or frei is None:
            QMessageBox.information(self, "Limit", "Maximal 32 Universen.")
            return
        self._univ_table.insertRow(row)
        num_item = QTableWidgetItem(str(frei))
        num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)  # OUT-85 (5a)
        self._univ_table.setItem(row, 0, num_item)
        self._univ_table.setItem(row, 1, QTableWidgetItem(f"Universe {frei}"))
        self._univ_table.setCellWidget(row, 2, _ausgabe_typ_combo())
        self._univ_table.setItem(row, 3, QTableWidgetItem(""))
        self._univ_table.setItem(row, 4, QTableWidgetItem(""))
        self._univ_dongle_zelle(row)                       # OUT-80

    @staticmethod
    def _geraete_je_universum() -> dict[int, int]:
        """OUT-85 (3): wie viele Geraete auf welchem Universum gepatcht sind."""
        anzahl: dict[int, int] = {}
        try:
            for f in get_state().get_patched_fixtures():
                try:
                    u = int(getattr(f, "universe", 0) or 0)
                except (TypeError, ValueError):
                    continue
                anzahl[u] = anzahl.get(u, 0) + 1
        except Exception as e:
            print(f"[output_config] Patch nicht lesbar: {e}")
        return anzahl

    def _univ_delete(self):
        rows = sorted({i.row() for i in self._univ_table.selectedIndexes()}, reverse=True)
        if not rows:
            return
        # OUT-85 (3): stehen auf einem der Universen noch Geraete, erst fragen —
        # vorher war die Zeile sofort weg, und nur die Statusleiste meldete
        # spaeter „ohne Ausgang“. Voreinstellung „Nein“.
        anzahl = self._geraete_je_universum()
        betroffen = []
        for r in sorted(rows):
            try:
                n = int(self._univ_zelle_text(r, 0))
            except ValueError:
                continue
            if anzahl.get(n):
                betroffen.append(f"U{n}: {anzahl[n]} Gerät(e)")
        if betroffen:
            antwort = QMessageBox.question(
                self, "Universum mit gepatchten Geräten löschen?",
                "Auf diesem Universum sind noch Geräte gepatcht:\n"
                + "\n".join(betroffen)
                + "\n\nNach dem Speichern haben sie keinen Ausgang mehr. "
                  "Trotzdem löschen?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if antwort != QMessageBox.StandardButton.Yes:
                return
        for r in rows:
            self._univ_table.removeRow(r)

    def _univ_save(self):
        rows = []
        adjusted: list[tuple[int, int]] = []   # A3D-33: (Zeilennr, geklemmte Nummer)
        # NET-13: (Zeilennr, Ausgabetyp, Eingabe, geklemmter Wert)
        ext_adjusted: list[tuple[int, str, str, int]] = []
        for r in range(self._univ_table.rowCount()):
            num_item = self._univ_table.item(r, 0)
            name_item = self._univ_table.item(r, 1)
            patch_item = self._univ_table.item(r, 3)
            ext_item = self._univ_table.item(r, 4)
            combo = self._univ_table.cellWidget(r, 2)
            # A3D-33: die freie '#'-Spalte auf [1..32] klemmen, BEVOR sie persistiert
            # und via apply_output_config als Universe-Key/Adapter angewandt wird
            # (sonst Art-Net-Wurf bzw. stiller sACN-Wrap auf ein falsches Universum).
            num, was_adjusted = _coerce_universe_num(
                num_item.text() if num_item else "", r + 1)
            if was_adjusted:
                adjusted.append((r + 1, num))
                if num_item is not None:
                    num_item.setText(str(num))   # UI spiegelt den gespeicherten Wert
            entry = {
                "num": num,
                "name": name_item.text() if name_item else f"Universe {num}",
                "output": ausgabe_typ_wert(combo) if combo else "Disabled",
                "patch": patch_item.text() if patch_item else "",
            }
            # OUT-03: externe Universe-Nummer nur speichern, wenn gesetzt & gueltig
            # (leer/ungueltig -> Feld weglassen = abwaertskompatibler Default).
            ext_text = ext_item.text().strip() if ext_item else ""
            if ext_text:
                # ★ NET-13: BEVOR die Nummer in die Datei geht. Vorher stand hier
                # ein nacktes `int(ext_text)` ohne jede Grenze — ein Tippfehler
                # (70000) landete still in universes.json, und der Sendepfad
                # machte daraus wortlos etwas anderes: sACN sendet auf
                # 70000 & 0xFFFF = Universum 4464, Art-Net 40000 erreicht
                # Port-Address 7232, und 70000/-5 sprengen bei Art-Net das
                # 16-Bit-Feld (struct.error je Frame, gefangen im Sende-Thread).
                # Die Grenze folgt dem Typ DIESER ZEILE, nicht einer pauschalen.
                wert, ext_ang = _coerce_ext_universe(ext_text, entry["output"])
                if wert is not None:
                    entry["out_universe"] = wert
                if ext_ang:
                    ext_adjusted.append((r + 1, entry["output"], ext_text, wert))
                    if ext_item is not None:
                        ext_item.setText(str(wert))   # UI spiegelt den Wert in der Datei
            rows.append(entry)
        # ★ OUT-84: zwei Zeilen mit derselben Nummer. `apply_output_config`
        # richtet je Nummer nur EINE Zeile ein — die spaetere ueberschrieb still
        # die fruehere (gesehen: eine Zeile „Aus“ loeschte den DDP-Ausgang).
        # Welche gemeint ist, weiss nur der Bediener: nicht speichern, melden.
        zeilen_je_num: dict[int, list[int]] = {}
        for z, entry in enumerate(rows):
            zeilen_je_num.setdefault(entry["num"], []).append(z + 1)
        doppelt = {n: z for n, z in zeilen_je_num.items() if len(z) > 1}
        if doppelt:
            _lst = "; ".join(
                f"Nummer {n} in Zeile {', '.join(str(x) for x in z)}"
                for n, z in sorted(doppelt.items()))
            QMessageBox.warning(
                self, "Doppelte Universumsnummer — nicht gespeichert",
                f"Jede Universumsnummer darf nur einmal vorkommen ({_lst}).\n\n"
                f"Sonst überschreibt eine Zeile die andere, und ein Ausgang "
                f"geht verloren. Bitte eine Nummer in der Spalte „#“ ändern "
                f"und erneut speichern. Es wurde nichts geändert.")
            return False
        # OUT-85: eine ungueltige Ziel-IP („abc“) in einer Art-Net-/sACN-/
        # DDP-Zeile wurde gespeichert, obwohl der Reiter Art-Net sie ablehnt.
        from src.ui.widgets.wled_auswahl import ipv4_gueltig
        falsche_ip = [(z + 1, e["patch"].strip()) for z, e in enumerate(rows)
                      if e["output"] in _IP_TYPEN and e["patch"].strip()
                      and not ipv4_gueltig(e["patch"])]
        if falsche_ip:
            _lst = "; ".join(f"Zeile {z}: „{ip}“" for z, ip in falsche_ip)
            QMessageBox.warning(
                self, "Ungültige IP-Adresse — nicht gespeichert",
                f"In der Spalte „Patch“ steht keine gültige IP-Adresse ({_lst}).\n\n"
                f"Bitte z. B. 192.0.2.10 eintragen oder das Feld leeren "
                f"und erneut speichern. Es wurde nichts geändert.")
            return False
        if adjusted:
            _lst = ", ".join(f"Zeile {r}: → {n}" for r, n in adjusted)
            QMessageBox.warning(
                self, "Universumsnummer angepasst",
                f"Universumsnummern müssen zwischen {_UNIVERSE_MIN} und "
                f"{_UNIVERSE_MAX} liegen. Angepasst: {_lst}.")
        # NET-13: dieselbe Meldungsform wie darueber — sichtbar statt still.
        # Der Typ steht mit in der Zeile, weil die Grenze von ihm abhaengt und
        # eine Meldung ohne ihn nach Willkuer aussaehe.
        if ext_adjusted:
            _ext_lst = ", ".join(f"Zeile {z} ({typ}): {alt} → {neu}"
                                 for z, typ, alt, neu in ext_adjusted)
            _grenzen = " · ".join(f"{t} {lo}..{hi}"
                                  for t, (lo, hi) in _EXT_UNIVERSE_BEREICHE.items())
            QMessageBox.warning(
                self, "Externe Universumsnummer angepasst",
                f"Die externe Universumsnummer muss zum Ausgabetyp der Zeile "
                f"passen ({_grenzen}). Angepasst: {_ext_lst}.")

        # OUT-07: zwei Universen auf DASSELBE Ziel sind ein Bedienfehler, den die
        # Software bisher still mitgemacht hat. Beide senden dann auf dieselbe
        # externe Nummer, der Empfänger bekommt abwechselnd zwei verschiedene
        # Inhalte und zeigt Flackern — ohne dass irgendwo etwas gemeldet wird.
        # Nur WARNEN, nicht korrigieren: welches der beiden Universen gemeint
        # war, weiß nur der Bediener. Eine automatische Umnummerierung würde
        # raten und dabei möglicherweise das falsche Rig dunkel schalten.
        # ★ OUT-74: fuer einen ADAPTER (Enttec, uDMX) stimmt der Satz darunter
        # nicht — dort senden nicht beide, sondern keiner: `apply_output_config`
        # richtet einen Adapter, der in zwei Zeilen steht, fuer keine ein. Das
        # bekommt seine eigene Meldung; die allgemeine gilt fuer Netz-Ziele.
        for d in adapter_zeilen.doppelte(rows):
            QMessageBox.warning(
                self, "Ein Adapter auf mehreren Universen",
                f"{d.name} steht auf Universum "
                f"{adapter_zeilen.aufzaehlung(d.universen)}.\n\n"
                f"Ein Adapter sendet nur ein Universum. Gespeichert wird "
                f"trotzdem — eingerichtet wird er so aber für KEINES davon, "
                f"bis nur noch eine Zeile ihn nennt.")
        for zeilen, was in _doppelte_ziele(rows):
            if was.split(" → ", 1)[0] in adapter_zeilen.ADAPTER_TYPEN:
                continue                   # oben schon gemeldet
            QMessageBox.warning(
                self, "Zwei Universen auf demselben Ziel",
                f"{was}\n\nBetroffen: {zeilen}.\n\nBeide senden dorthin — der "
                f"Empfänger bekommt abwechselnd zwei verschiedene Inhalte. "
                f"Gespeichert wird trotzdem; wenn das Absicht ist, ignorieren "
                f"Sie diesen Hinweis.")

        # ★ QA-50: Hier stand ein „Gespeichert"-Dialog, der NICHTS geprueft hat
        # — weder ob die Datei geschrieben wurde noch ob das Anwenden geklappt
        # hat. Beide Fehler waren nur im Terminal zu sehen, das im Betrieb
        # niemand offen hat. Ein Dialog, der Erfolg behauptet, ist schlimmer als
        # gar keine Rueckmeldung: er beendet die Suche nach dem Fehler.
        # OUT-80: die Seriennummern erst JETZT aus der Datei nachlesen, unter
        # derselben Sperre wie der Hintergrund-Speicher und ohne Dialog
        # dazwischen (Gegenpruefung) — die Warnungen oben laufen in eigenen
        # Ereignisschleifen; eine dort gelernte Nummer ginge sonst verloren.
        with enttec_konfig.DATEI_LOCK:
            frisch = [r for r in _load_universe_config() if isinstance(r, dict)]
            seriennr_je_zeile: list[str | None] = []
            for z, entry in enumerate(rows):
                sn = self._univ_seriennr_fuer_speichern(z, entry, frisch)
                if sn is not None:
                    entry[enttec_konfig.FELD] = sn
                seriennr_je_zeile.append(sn)
            # Ein Dongle, ein Universum: steht eine Nummer jetzt in mehreren
            # Zeilen (z. B. im Hintergrund fuer eine andere gelernt), behaelt
            # sie keine — die Universen lernen neu, statt sich zu sperren.
            doppelt = enttec_konfig.doppelte(
                {z: e.get(enttec_konfig.FELD) for z, e in enumerate(rows)
                 if e.get("output") == "Enttec"})
            for z, entry in enumerate(rows):
                if entry.get(enttec_konfig.FELD) in doppelt:
                    entry[enttec_konfig.FELD] = ""
                    seriennr_je_zeile[z] = ""
            gespeichert = _save_universe_config(rows)
        if not gespeichert:
            QMessageBox.critical(
                self, "Nicht gespeichert",
                f"Die Universen-Konfiguration konnte nicht geschrieben werden:\n"
                f"{_UNIV_CONFIG_PATH}\n\nDie Aenderungen gelten nur bis zum "
                f"Beenden. Schreibrechte und freien Speicherplatz pruefen.")
            return False
        # OUT-80: gespeichert — „neu zuordnen“ ist erledigt, die Zeilen merken
        # sich ihren jetzigen Stand.
        for z, sn in enumerate(seriennr_je_zeile):
            item = self._univ_table.item(z, 0)
            if item is None:
                continue
            item.setData(Qt.ItemDataRole.UserRole, {
                "num0": rows[z]["num"], "sn": sn,
                "patch0": rows[z]["patch"], "vergessen": False})
            self._univ_dongle_zelle(z)
        self._univ_stand_merken()                          # OUT-85 (2)
        self._lbl_wled_status.setText("")                  # OUT-85 (5d)
        # Sofort anwenden, damit Änderungen ohne Neustart greifen.
        angewandt, fehler = True, ""
        try:
            get_state().apply_output_config()
        except Exception as e:
            angewandt, fehler = False, str(e)
            print(f"[output_config] apply after save error: {e}")
        if angewandt:
            # OUT-85 (5c): ein Satz statt nur des rohen Dateipfads.
            QMessageBox.information(
                self, "Gespeichert",
                f"{len(rows)} Universum/Universen gespeichert und angewendet."
                f"\n\nDatei: {_UNIV_CONFIG_PATH}")
        else:
            QMessageBox.warning(
                self, "Gespeichert, aber nicht angewendet",
                f"Die Datei wurde geschrieben ({_UNIV_CONFIG_PATH}), das "
                f"Einrichten der Ausgaenge ist aber gescheitert:\n\n{fehler}\n\n"
                f"Nach einem Neustart wird es erneut versucht.")
        return True

    # ── OUT-85 (2): ungespeicherte Universen-Aenderungen beim Schliessen ──────

    def _univ_stand(self) -> tuple:
        """Was „Speichern“ schreiben wuerde, als vergleichbarer Stand."""
        stand = []
        for z in range(self._univ_table.rowCount()):
            stand.append((self._univ_zelle_text(z, 0), self._univ_zelle_text(z, 1),
                          self._univ_typ(z), self._univ_zelle_text(z, 3),
                          self._univ_zelle_text(z, 4),
                          bool(self._univ_meta(z).get("vergessen"))))
        return tuple(stand)

    def _univ_stand_merken(self) -> None:
        self._univ_gespeicherter_stand = self._univ_stand()

    def univ_ungespeichert(self) -> bool:
        stand = getattr(self, "_univ_gespeicherter_stand", None)
        return stand is not None and self._univ_stand() != stand

    def _univ_rueckfrage(self, anlass: str = "schliessen") -> str:
        """``"speichern"``, ``"verwerfen"`` oder ``"zurueck"``. Voreinstellung
        und Esc = „Zurück“ — ein versehentliches Enter verwirft nichts.
        ``anlass="uebernehmen"``: vor einem „Übernehmen“/„Verbinden“, das die
        Universen-Tabelle neu aus der Datei laedt."""
        from src.ui.dialog_hilfe import offen
        from src.ui.widgets.wled_auswahl import touch_groesse
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Universen-Änderungen speichern?")
        box.setText("Im Reiter „Universen“ gibt es ungespeicherte Änderungen.")
        if anlass == "uebernehmen":
            box.setInformativeText(
                "„Übernehmen“ lädt die Tabelle danach neu aus der Datei. "
                "Erst speichern, verwerfen oder zurück (nichts übernehmen)?")
        else:
            box.setInformativeText("Speichern, verwerfen oder zurück zum Dialog?")
        b_sp = box.addButton("Speichern", QMessageBox.ButtonRole.AcceptRole)
        b_vw = box.addButton("Verwerfen", QMessageBox.ButtonRole.DestructiveRole)
        b_zu = box.addButton("Zurück", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_zu)
        box.setEscapeButton(b_zu)
        touch_groesse(b_sp, b_vw, b_zu)
        with offen(box):
            box.exec()
            geklickt = box.clickedButton()
        if geklickt is b_sp:
            return "speichern"
        if geklickt is b_vw:
            return "verwerfen"
        return "zurueck"

    def _univ_vor_nachladen(self) -> bool:
        """OUT-85: ``True`` = das „Übernehmen“/„Verbinden“ darf weiter.

        Danach laedt ``_univ_tabelle_nachladen`` die Tabelle aus der Datei —
        ungespeicherte Zeilen (z. B. eine neue DDP-Zeile) waren dann ohne ein
        Wort weg. Jetzt dieselbe Rueckfrage wie beim Schliessen."""
        if not self.univ_ungespeichert():
            return True
        wahl = self._univ_rueckfrage(anlass="uebernehmen")
        if wahl == "zurueck":
            return False
        if wahl == "speichern":
            return bool(self._univ_save())
        return True

    def done(self, r):  # noqa: N802 — Qt-Name
        # OUT-85 (2): „Schließen“, Esc und das Fenster-X liefen hier durch und
        # verwarfen eine neue Zeile samt DDP-IP ohne ein Wort.
        if self.isVisible() and self.univ_ungespeichert():
            wahl = self._univ_rueckfrage()
            if wahl == "zurueck":
                return
            if wahl == "speichern" and not self._univ_save():
                return                  # nicht gespeichert -> offen bleiben
        super().done(r)

    def _apply_sacn(self):
        univ = self._spin_sacn_univ.value()
        state = get_state()
        if not self._check_sacn.isChecked():
            # MU-02 (+Review): das beim Apply belegte Universum raeumen, nicht den
            # aktuellen Spin-Wert (koennte auf ein fremdes Universum zeigen).
            if self._sacn_active_univ is not None:
                # OUT-71: abgewaehlt = der Ausgang geht wirklich -> dunkel enden.
                state.output_manager.remove_output(self._sacn_active_univ,
                                                   schlussbild=True)
                self._sacn_active_univ = None
            self._lbl_sacn_status.setText("Inaktiv")
            return
        ip_text = self._edit_sacn_ip.text().strip()
        target_ip = None if (self._check_sacn_multicast.isChecked() or not ip_text) else ip_text
        # OUT-85: eine ungueltige Unicast-IP wurde wie frueher beim Art-Net
        # angenommen und gespeichert. Jetzt abgelehnt, bevor etwas ersetzt wird.
        from src.ui.widgets.wled_auswahl import ipv4_gueltig
        if target_ip is not None and not ipv4_gueltig(target_ip):
            self._lbl_sacn_status.setText(
                f"Nicht übernommen: „{target_ip}“ ist keine gültige IP-Adresse. "
                f"Bitte z. B. 192.0.2.10 eingeben (leer = Multicast).")
            return
        # OUT-75 (d): eine andere laufende Ausgabe dieses Universums wird ersetzt.
        if not self._ersetzen_bestaetigt(state.output_manager, univ, "sACN",
                                         target_ip or ""):
            self._lbl_sacn_status.setText(
                "Abgebrochen — die bisherige Ausgabe läuft weiter")
            return
        if not self._univ_vor_nachladen():                 # OUT-85
            self._lbl_sacn_status.setText(_UNIV_ABGEBROCHEN)
            return
        try:
            # OUT-04: NUR das gewählte Universum belegen (nicht mehr alle über eine
            # Schleife überschreiben); andere universes.json-Zeilen bleiben erhalten.
            if univ not in state.universes:
                state.universes[univ] = state.output_manager.add_universe(univ)
            # MU-01: erst ALLE Alt-Adapter dieses Universums entfernen/schliessen, sonst
            # bleibt bei einem Cross-Typ-Wechsel der alte Adapter aktiv -> Doppel-Output/
            # Leak. Analog apply_output_config (OUT-05).
            # ★★★ NET-12: `ausser="sacn"` — der laufende sACN-Sender bleibt
            # stehen, damit `add_sacn` ihn ueber `_swap_device` MIT Uebergabe
            # austauscht. Vorher wurde er hier per `pop` entfernt und
            # geschlossen; ohne Nachfolger in der Registry greift die
            # Uebergabe-Sperre nicht, und `close()` schickte eine
            # E1.31-Stream-Termination fuer ein WEITERLAUFENDES Universum.
            # Gemessen: 5 von 5 Uebernahmen mit unveraenderter Konfiguration.
            # Der MU-01-Grund fuer diesen Aufruf bleibt erhalten — die FREMDEN
            # Adaptertypen werden weiterhin entfernt.
            # OUT-72: die FREMDEN Adapter gehen wirklich -> Schlussbild.
            _nachfolger_ansagen(state.output_manager, univ, "sacn", target_ip or "")
            state.output_manager.remove_output(univ, ausser="sacn")
            state.output_manager.add_sacn(univ, target_ip)
            self._sacn_active_univ = univ   # MU-02: fuer korrektes Abwaehlen merken
            gespeichert = _persist_output(univ, "sACN", target_ip or "")
            self._univ_tabelle_nachladen()   # OUT-58, wie A3D-15 beim Art-Net
            mode = "Multicast (239.255.0.x)" if target_ip is None else f"Unicast → {target_ip}"
            # QA-50: Der Adapter laeuft — aber ob die Zeile auf der Platte steht,
            # ist eine zweite Frage. Vorher stand „(gespeichert)" auch dann da,
            # wenn das Schreiben scheiterte, und die Ausgabe war nach dem
            # naechsten Start wieder weg.
            self._lbl_sacn_status.setText(
                f"Aktiv · {mode} · Universum {univ} "
                f"{'(gespeichert)' if gespeichert else '(NICHT gespeichert!)'}")
        except Exception as e:
            self._lbl_sacn_status.setText(f"Fehler: {e}")

    # ── DMX Input ────────────────────────────────────────────────────────────

    @staticmethod
    def _clear_stale_input_merges(rx, new_in_u: int, new_out_u: int):
        """NET-08: Vor dem Einrichten einer neuen Input-Merge-Konfiguration die
        zuvor gesetzte(n) raeumen. Sonst mischt eine auf ein anderes eingehendes
        Universe umgestellte Quelle (z. B. U5 -> U7) ueber die alte Merge-Config +
        den weiterhin aktiven Empfangs-Handler in dasselbe out-Universe weiter.
        Nutzt die vorhandenen ``remove_merge``/``clear_input_merge``-Lifecycles
        (NET-05/NET-07)."""
        merges = getattr(rx, "_merges", None)
        if not merges:
            return
        new_in = int(new_in_u)
        new_out = int(new_out_u)
        stale = [in_u for in_u in list(merges.keys()) if int(in_u) != new_in]
        # Alte out-Universen merken, um eingefrorene Eingangs-Schichten zu leeren.
        stale_outs = {int(merges[in_u][0]) for in_u in stale}
        # NET-08b (Review): Bleibt das EINGANGS-Universum gleich, wechselt aber nur das
        # AUSGANGS-Universum, so bleibt der Merge-Eintrag (in==new_in) erhalten und
        # set_merge remappt ihn — die ALTE out-Schicht würde sonst nie geleert und hinge
        # bis zum NET-05-Timeout (~2,5s) als eingefrorener DMX. Sein altes out mitnehmen.
        for k in list(merges.keys()):
            if int(k) == new_in:
                stale_outs.add(int(merges[k][0]))
                break
        # Nichts zu räumen: keine anderen in_u UND kein abweichendes altes out
        # (Erst-Konfiguration oder unveränderte in/out).
        if not stale and stale_outs <= {new_out}:
            return
        for in_u in stale:
            rx.remove_merge(in_u)
        try:
            st = get_state()
            for out_u in stale_outs:
                if out_u != new_out:
                    st.clear_input_merge(out_u)
        except Exception:
            pass

    def _input_status_text(self, in_u, out_u, mode):
        """NET-07/CDX-02: Baut das Eingangs-Status-Label. Ist out_u NICHT als Output
        gepatcht, verwirft ``_render_frame`` die gemergten Kanaele -> statt "Aktiv"
        "wirkungslos" melden.

        CDX-02b (Review): Maszgeblich ist der AKTUELLE Patch-Stand ``state.universes``
        (genau was ``_render_frame`` zum Verwerfen prueft, app_state.py) — NICHT der
        ``input_unconfigured``-Zaehler. Der Zaehler wird erst vom RX-Thread NACH dem
        ersten empfangenen+gerenderten Frame hochgezaehlt: beim Klick auf "Uebernehmen"
        stuende er sonst noch auf 0 (Warnung verpasst, obwohl gerade der zu warnende
        Fall) bzw. bliebe nach nachtraeglichem Patchen stehen (falsche Warnung). Der
        direkte ``universes``-Check stimmt sofort beim Klick und verschwindet nach dem
        Patchen ohne Frame-Abhaengigkeit."""
        base = f"Aktiv: U{in_u} -> U{out_u} ({mode})"
        try:
            universes = getattr(get_state(), "universes", None)
            if universes is not None and int(out_u) not in universes:
                return (
                    f"Aktiv, aber wirkungslos (U{out_u} nicht als Output "
                    f"gepatcht): U{in_u} -> U{out_u} ({mode})"
                )
        except Exception:
            pass
        return base

    def _apply_artnet_input(self):
        try:
            from src.core.dmx.artnet_input import get_artnet_receiver
            rx = get_artnet_receiver()
            if not self._check_artnet_in.isChecked():
                rx.stop()
                self._lbl_artnet_in_status.setText("Gestoppt")
                return
            if not rx.is_running():
                rx.start()
            in_u = self._spin_artnet_in_univ.value()
            out_u = self._spin_artnet_in_out.value()
            mode = self._combo_artnet_in_mode.currentText()
            self._clear_stale_input_merges(rx, in_u, out_u)
            rx.set_merge(in_u, out_u, mode)
            self._lbl_artnet_in_status.setText(
                self._input_status_text(in_u, out_u, mode)
            )
        except Exception as e:
            self._lbl_artnet_in_status.setText(f"Fehler: {e}")

    def _apply_sacn_input(self):
        try:
            from src.core.dmx.sacn_input import get_sacn_receiver
            rx = get_sacn_receiver()
            if not self._check_sacn_in.isChecked():
                rx.stop()
                self._lbl_sacn_in_status.setText("Gestoppt")
                return
            in_u = self._spin_sacn_in_univ.value()
            out_u = self._spin_sacn_in_out.value()
            mode = self._combo_sacn_in_mode.currentText()
            if not rx.is_running():
                rx.start(universes=[in_u])
            else:
                rx.join_universe(in_u)
            self._clear_stale_input_merges(rx, in_u, out_u)
            rx.set_merge(in_u, out_u, mode)
            self._lbl_sacn_in_status.setText(
                self._input_status_text(in_u, out_u, mode)
            )
        except Exception as e:
            self._lbl_sacn_in_status.setText(f"Fehler: {e}")
