"""Fixture-Datenbank — CRUD und initiale Befüllung."""
from __future__ import annotations
import json
import os
from src.core.paths import app_data_dir
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, selectinload
from .models import (Manufacturer, FixtureProfile, FixtureMode,
                     FixtureChannel, ChannelRange, migrate_fixtures_db,
                     create_all_idempotent, GEO_MAX)

# XPLAT-04: standardmaessig im App-Datenordner (app_data_dir()). Override via
# LIGHTOS_FIXTURE_DB (analog LIGHTOS_SHOW_DB) — die Test-Suite zeigt darueber auf
# eine pro Prozess angelegte KOPIE der realen Bibliothek. Kopie statt Original,
# weil get_engine() unten migrate_fixtures_db() ruft und damit das SCHEMA der
# Datei aendert (QA-58); Kopie statt frischem Seed, damit die Suite denselben
# Bestand und dieselben fixture_profile_id sieht, auf die die committeten
# shows/*.lshow zeigen. Die Abwaegung steht mit Messwerten in tests/conftest.py.
DB_PATH = os.environ.get("LIGHTOS_FIXTURE_DB") or os.path.join(app_data_dir(), "fixtures.db")


def get_engine(path: str = DB_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    engine = create_engine(f"sqlite:///{path}", echo=False)
    create_all_idempotent(engine)   # QA-06: TOCTOU-toleranter create_all
    migrate_fixtures_db(engine)
    return engine


_engine = None


def engine():
    global _engine
    if _engine is None:
        _engine = get_engine()
        _seed_if_empty()
        ensure_builtins()   # fehlende Builtins (ZQ01424/ZQ02001) nachruesten
    return _engine


# ── Abfragen ─────────────────────────────────────────────────────────────────

def get_all_manufacturers() -> list[Manufacturer]:
    with Session(engine()) as s:
        result = s.execute(
            select(Manufacturer)
            .options(selectinload(Manufacturer.fixtures).selectinload(FixtureProfile.modes))
            .order_by(Manufacturer.name)
        ).scalars().all()
        s.expunge_all()
        return result


def get_fixtures_by_manufacturer(manufacturer_id: int) -> list[FixtureProfile]:
    with Session(engine()) as s:
        result = s.execute(
            select(FixtureProfile)
            .options(
                selectinload(FixtureProfile.manufacturer),
                selectinload(FixtureProfile.modes),
            )
            .where(FixtureProfile.manufacturer_id == manufacturer_id)
            .order_by(FixtureProfile.name)
        ).scalars().all()
        s.expunge_all()
        return result


def get_fixture(fixture_id: int) -> FixtureProfile | None:
    with Session(engine()) as s:
        result = s.execute(
            select(FixtureProfile)
            .options(
                selectinload(FixtureProfile.manufacturer),
                selectinload(FixtureProfile.modes).selectinload(FixtureMode.channels),
            )
            .where(FixtureProfile.id == fixture_id)
        ).scalar_one_or_none()
        if result:
            s.expunge_all()
        return result


def get_modes(fixture_id: int) -> list[FixtureMode]:
    with Session(engine()) as s:
        result = s.execute(
            select(FixtureMode)
            .options(selectinload(FixtureMode.channels))
            .where(FixtureMode.fixture_id == fixture_id)
        ).scalars().all()
        s.expunge_all()
        return result


def get_channels(mode_id: int) -> list[FixtureChannel]:
    with Session(engine()) as s:
        result = s.execute(
            select(FixtureChannel)
            .where(FixtureChannel.mode_id == mode_id)
            .order_by(FixtureChannel.channel_number)
        ).scalars().all()
        s.expunge_all()
        return result


_DUAL_TILT_SPIDER_NAME_HINTS = (
    "spider", "speider", "butterfly", "derby", "flower", "twinscan",
)


def should_auto_mark_dual_tilt(profile, channels) -> bool:
    """Erkennt fehlgemappte QLC+-Spider mit zwei Tilt-Bars.

    Manche QXF-Dateien beschreiben die beiden Bar-Motoren als ``pan`` und
    ``tilt``. Fuer echte Moving Heads ist dieses Layout korrekt und darf nicht
    pauschal umgedeutet werden. Die automatische Korrektur greift deshalb nur
    bei QLC+-Importen mit spider-typischem Namen und mindestens zwei getrennten
    Farbbanken. Manuelle/User-Profile bleiben beim expliziten Patch-Schalter.
    """
    try:
        if str(getattr(profile, "source", "") or "").lower() != "qlcplus":
            return False
        identity = " ".join((
            str(getattr(profile, "name", "") or ""),
            str(getattr(profile, "short_name", "") or ""),
        )).lower()
        if not any(hint in identity for hint in _DUAL_TILT_SPIDER_NAME_HINTS):
            return False
        attrs = [str(getattr(ch, "attribute", "") or "") for ch in channels]
        return (
            attrs.count("pan") == 1
            and attrs.count("tilt") >= 1
            and attrs.count("color_r") >= 2
        )
    except Exception:
        return False


def profil_schluessel(hersteller: str | None, modell: str | None) -> tuple[str, str]:
    """FM-63: Vergleichsform von Hersteller + Modell — Gross/Klein egal,
    Leerzeichen an den Raendern und mehrfache Leerzeichen innen zaehlen nicht
    (``"EuroLite "`` / ``"eurolite"``)."""
    return (" ".join((hersteller or "").split()).casefold(),
            " ".join((modell or "").split()).casefold())


#: FM-63: Schluessel in ``FixtureProfile.herkunft`` (JSON), mit dem der
#: Fixture-Editor einen an Ort und Stelle gespeicherten Import als BEARBEITET
#: markiert. ``source`` bleibt dabei ``qlcplus`` — davon haengt die Spider-
#: Dual-Tilt-Erkennung ab (``should_auto_mark_dual_tilt``).
BEARBEITET_SCHLUESSEL = "bearbeitet"


def ist_bearbeitet(herkunft: str | None) -> bool:
    """FM-63: traegt ``FixtureProfile.herkunft`` die Bearbeitet-Marke?"""
    try:
        d = json.loads(herkunft or "")
    except ValueError:
        return False
    return isinstance(d, dict) and bool(d.get(BEARBEITET_SCHLUESSEL))


def als_bearbeitet_markieren(prof, wo: str = "fixture-editor") -> None:
    """FM-63: Marke in ``prof.herkunft`` setzen, ohne Vorhandenes zu verlieren.

    ★ Warum ``herkunft`` und keine neue Spalte/Tabelle: die Spalte ist bei
    QLC+-Importen leer (die Herkunft wird dort aus ``source`` abgeleitet), und
    ``bibliothek_format.gespeicherte_herkunft`` liest nur die vier Herkunfts-
    schluessel — ein weiterer Schluessel aendert dort nichts. Die Marke sitzt
    damit an der Zeile selbst: wird das Profil geloescht, ist sie mit weg und
    kann nie an einer wiederverwendeten ID haengen bleiben. Kein Schema-Schritt."""
    roh = getattr(prof, "herkunft", "") or ""
    try:
        d = json.loads(roh) if roh else {}
    except ValueError:
        d = None
    if not isinstance(d, dict):
        d = {"frueher": roh}
    d[BEARBEITET_SCHLUESSEL] = {"wo": wo}
    prof.herkunft = json.dumps(d, ensure_ascii=False, sort_keys=True)


def abgeloeste_profile(session: Session | None = None) -> dict[int, tuple[int, str, str]]:
    """FM-63: ``{Import-ID: (LightOS-Profil-ID, Hersteller, Modell)}`` — die
    QLC+-Importe, die ein mitgeliefertes LightOS-Profil (``source='lightos'``,
    ``fixtures/bibliothek/``) mit gleichem Hersteller + Modell
    (:func:`profil_schluessel`) abloest, jeweils mit dem abloesenden Profil.

    ★ **Abgeloest heisst AUSGEBLENDET, nicht geloescht und nicht umgehaengt.**
    Gepatchte Geraete stehen in den Show-Dateien mit Profil-ID + Modusname;
    die Fixture-DB weiss nicht, welche Shows es gibt. Ein Loeschen oder
    Umhaengen haette jede Show auf einem anderen Rechner/Stick still dunkel
    gemacht oder auf ein Profil mit anderer Kanalbelegung gesetzt. So laedt
    eine bestehende Show weiter ueber die ID den alten Import (genau die
    Kanalbelegung, mit der sie gebaut wurde); die Suche bietet nur das
    LightOS-Profil an, der Fixture-Browser den Import nur noch unter einem
    eigenen, eingeklappten Knoten. Abgeleitet bei jedem Aufruf statt
    gespeichert: kein Zustand, der veralten kann, idempotent per Konstruktion.

    Nie dabei: eigene (``user``) und eingebaute Profile
    (``models.ABLOESBARE_QUELLEN``) und ein im Fixture-Editor BEARBEITETER
    Import (:func:`ist_bearbeitet`) — der ist inzwischen ein eigenes Profil."""
    from .models import ABLOESBARE_QUELLEN
    from .bibliothek_format import SOURCE_LIGHTOS

    def _lesen(s: Session) -> dict[int, tuple[int, str, str]]:
        rows = s.execute(
            select(FixtureProfile.id, FixtureProfile.source, Manufacturer.name,
                   FixtureProfile.name, FixtureProfile.herkunft)
            .join(Manufacturer, FixtureProfile.manufacturer_id == Manufacturer.id)
            .where(FixtureProfile.source.in_((SOURCE_LIGHTOS, *ABLOESBARE_QUELLEN)))
            .order_by(FixtureProfile.id)
        ).all()
        lightos: dict[tuple[str, str], tuple[int, str, str]] = {}
        for i, src, m, n, _h in rows:
            if src == SOURCE_LIGHTOS:
                lightos.setdefault(profil_schluessel(m, n), (int(i), m, n))
        if not lightos:
            return {}
        out = {}
        for i, src, m, n, h in rows:
            if src == SOURCE_LIGHTOS or ist_bearbeitet(h):
                continue
            ziel = lightos.get(profil_schluessel(m, n))
            if ziel is not None:
                out[int(i)] = ziel
        return out

    if session is not None:
        return _lesen(session)
    with Session(engine()) as s:
        return _lesen(s)


def abgeloeste_profil_ids(session: Session | None = None) -> set[int]:
    """FM-63: nur die IDs aus :func:`abgeloeste_profile`."""
    return set(abgeloeste_profile(session))


def search_fixtures(query: str) -> list[FixtureProfile]:
    """Suche ueber Modell, Hersteller und Typ. FM-63: von einem LightOS-Profil
    abgeloeste QLC+-Importe (:func:`abgeloeste_profil_ids`) fehlen."""
    q = f"%{query}%"
    with Session(engine()) as s:
        weg = abgeloeste_profil_ids(s)
        result = s.execute(
            select(FixtureProfile)
            .options(
                selectinload(FixtureProfile.manufacturer),
                selectinload(FixtureProfile.modes),
            )
            .join(Manufacturer)
            .where(
                FixtureProfile.name.ilike(q) |
                Manufacturer.name.ilike(q) |
                FixtureProfile.fixture_type.ilike(q)
            )
            .order_by(Manufacturer.name, FixtureProfile.name)
        ).scalars().all()
        s.expunge_all()
        return [f for f in result if f.id not in weg]


# ── Initiale Daten ────────────────────────────────────────────────────────────

def _seed_if_empty():
    global _FRISCH_GESEEDET
    with Session(engine()) as s:
        if s.execute(select(Manufacturer)).first():
            return
        _seed(s)
        s.commit()
        _FRISCH_GESEEDET = True        # FM-50: frisch = Code-Stand, kein Abgleich noetig


def _infer_range_kind(name: str) -> str:
    """Leitet die maschinen-lesbare Kategorie (M1.2) aus dem Range-Namen ab.
    Konservativ: nur eindeutige Schluesselwoerter, sonst "" (unbekannt)."""
    n = (name or "").lower()
    if any(w in n for w in ("offen", "open", "weiss", "weiß")):
        return "open"
    if any(w in n for w in ("geschlossen", "closed", "blackout", "zu ")):
        return "closed"
    if "strob" in n:
        return "strobe"
    if "rotation" in n or "rotat" in n:
        return "rotate"
    if "shake" in n:
        return "shake"
    if "sound" in n:
        return "sound"
    if "reset" in n:
        return "reset"
    if "gobo" in n:
        return "gobo"
    if "farb" in n or "color" in n or "colour" in n:
        return "color"
    return ""


# Standard-Shutter-Bereiche fuer Moving Heads (Open bei 0..9, danach Strobe).
# Dadurch erkennt open_value_for() den Open-Wert und der Default 0 = offen.
_MH_SHUTTER_RANGES = [
    (0, 9, "Offen (kein Strobe)"),
    (10, 250, "Strobe langsam → schnell"),
    (251, 255, "Offen"),
]

# X-3: Generische Farb-/Gobo-Rad-Slots fuer die Generic-Moving-Heads (MH8/MH16).
# Kein konkretes Geraet -> gleichmaessig aufgeteiltes Standard-Layout MIT kinds,
# damit die Schnellwahl (PresetTile) Farb-/Gobo-Kacheln maschinell ableiten kann
# (ohne kinds blieb nur ein nackter Fader). Fixfarben 0..127, Rotation 128..255.
_GEN_MH_COLOR = [
    (0,   15,  "Weiß / Offen", "open"),
    (16,  31,  "Rot",          "color"),
    (32,  47,  "Orange",       "color"),
    (48,  63,  "Gelb",         "color"),
    (64,  79,  "Grün",         "color"),
    (80,  95,  "Cyan",         "color"),
    (96,  111, "Blau",         "color"),
    (112, 127, "Magenta",      "color"),
    (128, 255, "Farbwechsel langsam → schnell", "rotate"),
]
_GEN_MH_GOBO = [
    (0,   15,  "Offen / kein Gobo", "open"),
    (16,  31,  "Gobo 1", "gobo"),
    (32,  47,  "Gobo 2", "gobo"),
    (48,  63,  "Gobo 3", "gobo"),
    (64,  79,  "Gobo 4", "gobo"),
    (80,  95,  "Gobo 5", "gobo"),
    (96,  111, "Gobo 6", "gobo"),
    (112, 127, "Gobo 7", "gobo"),
    (128, 255, "Gobo-Wechsel langsam → schnell", "rotate"),
]


def _mh8_modes_data():
    """Modi des generischen Moving Head Spot 8ch (X-3: Wheel-Slots mit kinds)."""
    return [
        ("8-Kanal", [
            ("Pan",      "pan",       128, 128),
            ("Tilt",     "tilt",      128, 128),
            ("Farbe",    "color_wheel", 0, 0, _GEN_MH_COLOR),
            ("Gobo",     "gobo_wheel",  0, 0, _GEN_MH_GOBO),
            ("Dimmer",   "intensity",   0, 255),
            ("Strobe",   "shutter",      0, 0, _MH_SHUTTER_RANGES),
            ("Speed",    "speed",        0, 0),
            ("Makro",    "macro",        0, 0),
        ]),
    ]


def _mh16_modes_data():
    """Modi des generischen Moving Head Spot 16ch (X-3: Wheel-Slots mit kinds)."""
    return [
        ("16-Kanal", [
            ("Pan",          "pan",          128, 128),
            ("Pan Fine",     "pan_fine",     0,   0),
            ("Tilt",         "tilt",         128, 128),
            ("Tilt Fine",    "tilt_fine",    0,   0),
            ("Speed",        "speed",        0,   0),
            ("Dimmer",       "intensity",    0,   255),
            ("Strobe",       "shutter",      0,   0, _MH_SHUTTER_RANGES),
            ("Farbe",        "color_wheel",  0,   0, _GEN_MH_COLOR),
            ("Gobo",         "gobo_wheel",   0,   0, _GEN_MH_GOBO),
            ("Gobo Rotation","gobo_rotation",0,   0),
            ("Prisma",       "prism",        0,   0),
            ("Prisma Rot.",  "prism_rotation",0,  0),
            ("Frost",        "frost",        0,   0),
            ("Zoom",         "zoom",         128, 128),
            ("Fokus",        "focus",        128, 128),
            ("Makro",        "macro",        0,   0),
        ]),
    ]


def _add_fixture(s, mfr, name, short, ftype, power, modes_data):
    f = FixtureProfile(
        manufacturer=mfr, name=name, short_name=short,
        fixture_type=ftype, power_w=power, source="builtin"
    )
    s.add(f)
    _add_modes(s, f, modes_data)


def _mode_eintrag(eintrag):
    """Ein Eintrag aus ``modes_data`` -> ``(name, channels, raster, weiss)``.

    VIZ-50a: die physische Rasterform ist ein OPTIONALES drittes Tupel-Element.
    Bewusst hier neben der Kanalliste und nicht in einer nach Modusnamen
    geschluesselten Extra-Tabelle: Modusnamen sind in diesem Projekt faktisch
    Schluessel und werden umbenannt (siehe `_ZQ06121_SIGNATURE`) — eine zweite,
    namensgeschluesselte Quelle waere beim naechsten Umbenennen still leer.
    ``(0, 0)`` = keine Geometrie hinterlegt (Bestand: der Renderer raet).

    CDX-52: das VIERTE Element ist die Rasterform der eigenen Weiss-Segmente
    (``(rows, cols)``, ``(0, 0)`` = keine eigene Leiste). Es steht aus demselben
    Grund hier wie die Rasterform und nicht woanders.
    """
    name, channels = eintrag[0], eintrag[1]

    def _paar(i):
        wert = tuple(eintrag[i]) if len(eintrag) > i else (0, 0)
        return (int(wert[0] or 0), int(wert[1] or 0))

    return name, channels, _paar(2), _paar(3)


def _add_modes(s, profile, modes_data):
    """Haengt Modi/Kanaele/Ranges an ein (neues oder bestehendes) Profil.
    Range-Tupel: ``(from, to, name)`` oder ``(from, to, name, kind)`` — ohne
    expliziten ``kind`` wird er aus dem Namen abgeleitet (_infer_range_kind)."""
    for eintrag in modes_data:
        (mode_name, channels, (grid_rows, grid_cols),
         (white_rows, white_cols)) = _mode_eintrag(eintrag)
        ch_count = len(channels)
        # QA-122: die Sammlungen leer VORBELEGEN. Ein Kanal ohne Bereiche
        # bekam sonst nach dem Flush beim ersten Zugriff auf ``.ranges`` je
        # Kanal ein eigenes SELECT (N+1) — in ``bibliothek_format._abgleichen``
        # rund 7500 Abfragen je Einspielen. Inhaltlich aendert sich nichts:
        # ein neues Objekt hat ohnehin keine Kinder in der DB.
        mode = FixtureMode(fixture=profile, name=mode_name, channel_count=ch_count,
                           grid_rows=grid_rows, grid_cols=grid_cols,
                           white_rows=white_rows, white_cols=white_cols,
                           channels=[])
        s.add(mode)
        for i, ch_data in enumerate(channels, 1):
            ch_name, attr, default, highlight = ch_data[:4]
            ranges = ch_data[4] if len(ch_data) > 4 else None
            ch = FixtureChannel(
                mode=mode, channel_number=i, name=ch_name,
                attribute=attr, default_value=default, highlight_value=highlight,
                ranges=[],
            )
            s.add(ch)
            for r in (ranges or ()):
                r_from, r_to, r_name = r[:3]
                r_kind = r[3] if len(r) > 3 else _infer_range_kind(r_name)
                s.add(ChannelRange(channel=ch, range_from=r_from, range_to=r_to,
                                   name=r_name, kind=r_kind))


def _geo_wert(v) -> int:
    """Eine Rasterzahl aus einem Payload (FM-26). Fehlt/kaputt -> ``0``,
    zu gross -> ``GEO_MAX``.

    ``0`` ist die Aussage "nicht hinterlegt" und damit der einzige sichere
    Ersatzwert: ein geratener waere von einer echten Angabe nicht mehr zu
    unterscheiden (siehe ``FixtureMode.grid_rows``). Negatives faellt hier
    ebenfalls auf 0 — nicht als zweite Klemmformel neben ``_clamp_geo`` des
    Generators, sondern weil diese Funktion JEDES Payload sieht, auch eines,
    das nie durch den Generator gelaufen ist.

    ★ **Und aus genau demselben Grund auch die OBERgrenze** (nachgetragen nach
    der Gegenpruefung von #659). Sie stand zuerst nur im Generator; ein von
    Hand gebautes Payload schrieb damit ``grid_cols=99999`` in die Bibliothek,
    und der Wert kam beim Renderer an. Das Argument des Absatzes darueber gilt
    Wort fuer Wort in beide Richtungen: wer hier nur die eine Haelfte klemmt,
    verlaesst sich darauf, dass jedes Payload durch den Generator lief. Ueber
    ``GEO_MAX`` koennte ohnehin nie ein Pixel mehr erscheinen — die Zahl waere
    eine stille Fehlangabe."""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return 0
    return 0 if n < 0 else GEO_MAX if n > GEO_MAX else n


def segment_wert(v) -> int | None:
    """Eine Segment-Zuordnung (FM-46) auf ``None`` oder ``0..``.

    ``None``, leere Zeichenkette, negative Zahlen und alles Unlesbare werden
    zu ``None`` = keine Zuordnung. Bewusst NICHT auf 0 geklemmt wie die
    Rasterzahlen (``_geo_wert``): 0 ist hier ein echtes Segment, das erste.
    Eine Fehlangabe stillschweigend zum ersten Segment zu machen waere genau
    das Raten, das die Zuordnung vermeiden soll. ``bool`` zaehlt nicht als
    Zahl (``True`` waere sonst Segment 1)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def _laser_text(laser) -> str:
    """LAS-33: ``laser``-Objekt eines Payload-Kanals als DB-Text (``""`` =
    keine Angaben). Aufbau: ``src/core/laser/profilangaben.py``."""
    if not laser:
        return ""
    from src.core.laser.profilangaben import als_text
    return als_text(laser)


def create_user_profile(payload: dict, *, engine=None,
                        herkunft: dict | None = None) -> int:
    """Speichert ein vom Fixture-Generator erzeugtes Payload als neues
    FixtureProfile (source="user") in der DB und gibt die neue Profil-ID zurueck.

    Nicht-brechend/idempotent gegenueber bestehenden Daten: legt nur NEUES an,
    veraendert keine vorhandenen Profile. ``engine`` erlaubt eine Test-DB
    (Default: globale Fixture-DB). Das Payload-Format entspricht
    ``fixture_generator.build_profile_payload`` (Modi → Kanaele → Ranges) und
    haelt sich an das gleiche Speicher-Muster wie ``_add_modes``: pro Kanal
    werden ``attribute``/``invert``/``resolution`` (seit FM-46 auch die
    Zuordnung ``segment`` eines Dimmers zu einem Weiss-Segment) und je Bereich
    ``range_from/to``/``name``/``kind`` uebernommen — und je MODUS seit FM-26
    die physische Rasterform (``grid_rows``/``grid_cols``/``white_rows``/
    ``white_cols``), damit ein ueber den Generator angelegtes Panel dieselbe
    Form traegt wie ein ueber den Fixture-Editor angelegtes.

    FM-76: ``herkunft`` = die vier Herkunftsfelder (``quelle``/``herkunft``/
    ``geprueft``/``autor``) der Vorlage, aus der das Profil entstand (geladene
    Bibliotheksdatei, QLC+-Datei). Sie werden in ``FixtureProfile.herkunft``
    geschrieben — sonst meldete ``bibliothek_format.herkunft_fuer`` fuer das
    neue Profil „eigen“ und die Lizenzangabe der Vorlage waere verloren.
    ``None`` (Default) = frei gebautes, eigenes Profil wie bisher. Eine
    ungueltige Angabe wird abgelehnt (``ValueError``), nicht still verworfen.
    """
    herkunft_text, provenance = "", ""
    if herkunft is not None:
        from . import bibliothek_format as BF
        h = BF.herkunft_aus_daten(herkunft)
        if h is None:
            raise ValueError(
                "Herkunftsangabe der Vorlage unvollständig oder ungültig — "
                "nichts gespeichert.")
        herkunft_text = BF._herkunft_json(h)
        provenance = BF._provenance({"format_version": BF.FORMAT_VERSION, **h})
    eng = engine if engine is not None else globals()["engine"]()
    with Session(eng) as s:
        mfr = _get_or_create_mfr(
            s,
            (payload.get("manufacturer") or "Generic").strip(),
            (payload.get("short_mfr") or payload.get("manufacturer", "GEN")[:8]).strip().upper(),
        )
        prof = FixtureProfile(
            manufacturer=mfr,
            name=(payload.get("name") or "Neues Fixture").strip(),
            short_name=(payload.get("short_name") or "FIXTURE")[:40],
            fixture_type=(payload.get("fixture_type") or "other").strip(),
            power_w=int(payload.get("power_w", 0) or 0),
            notes=payload.get("notes", "") or "",
            source=payload.get("source", "user") or "user",
            # FM-12: expliziter 3D-Modell-Override ("" = Automatik).
            viz_model=(payload.get("viz_model") or "").strip()[:40],
            herkunft=herkunft_text,
            provenance=provenance,
        )
        # FM-64: Abstrahlwinkel (voller Winkel, Grad; fehlt = keine Angabe).
        from src.core import abstrahlwinkel as _AW
        prof.beam_angle_min, prof.beam_angle_max = _AW.normalisiere(
            payload.get("beam_angle_min"), payload.get("beam_angle_max"))
        # VIZ-111: Laufrichtung des Zoom-Kanals (fehlt = normal, 0 = eng).
        prof.zoom_inverted = bool(payload.get("zoom_inverted", False))
        _matrix_felder(prof, payload)
        s.add(prof)
        s.flush()
        _modi_schreiben(s, prof, payload)
        s.commit()
        return prof.id


def _matrix_felder(prof, payload: dict) -> None:
    """FM-80: Bauform + Angaben des LED-Matrix-Assistenten aus dem Payload.
    Fehlen die Schluessel (jedes andere Payload), bleibt es leer = Bestand.

    ★ Beim Ueberschreiben ohne ``bauform`` (Generator/Editor) bleibt die
    Bauform stehen — sie beschreibt das Geraet, nicht die Kanaele. Die
    Assistenten-Angaben fallen dann weg: die Kanaele wurden von Hand
    geaendert, ein erneutes Oeffnen im Assistenten wuerde das still
    zuruecknehmen."""
    from src.core.led_matrix import BAUFORMEN, angaben_aus_json
    if "bauform" in payload or not getattr(prof, "bauform", None):
        bf = str(payload.get("bauform") or "").strip().lower()
        prof.bauform = bf if bf in BAUFORMEN else ""
    text = payload.get("matrix_angaben") or ""
    prof.matrix_angaben = text if angaben_aus_json(text) is not None else ""


class ProfilGeschuetzt(ValueError):
    """FM-71: ein Profil, das nicht dem Nutzer gehoert (mitgeliefert,
    QLC+-/OFL-Import), wird nicht ueberschrieben."""


def update_user_profile(profil_id: int, payload: dict, *, engine=None) -> int:
    """FM-71: ein EIGENES Profil (``source='user'``) an Ort und Stelle mit
    einem Generator-Payload ueberschreiben — Kopf, Modi, Kanaele, Bereiche.
    Die Profil-ID bleibt, gepatchte Geraete finden es also weiter (sie haengen
    an Profil-ID + Modusname, s. ``fixture_editor.profil_patch_folgen``).

    Geschuetzt (``ProfilGeschuetzt``): jedes Profil mit anderer Quelle —
    mitgelieferte (``builtin``/``lightos``) und Importe (``qlc``/``ofl``…)
    lassen sich nur als NEUES Profil speichern. ``source`` und die
    gespeicherte Herkunft (``herkunft``/``provenance``) bleiben unveraendert:
    Bearbeiten aendert nicht, woher das Profil stammt.

    Alte Modi werden ueber die ORM-Session geloescht (Cascade raeumt Kanaele
    und Bereiche mit ab, wie im Fixture-Editor). Gibt ``profil_id`` zurueck."""
    eng = engine if engine is not None else globals()["engine"]()
    with Session(eng) as s:
        prof = s.get(FixtureProfile, int(profil_id))
        if prof is None:
            raise ValueError(f"Profil {profil_id} steht nicht mehr in der "
                             "Bibliothek — nichts gespeichert.")
        if (prof.source or "").lower() != "user":
            raise ProfilGeschuetzt(
                f"„{prof.name}“ ist kein eigenes Profil (Quelle "
                f"„{prof.source or '?'}“) und wird nicht überschrieben — "
                "„Speichern“ legt ein neues eigenes Profil an.")
        mfr = _get_or_create_mfr(
            s,
            (payload.get("manufacturer") or "Generic").strip(),
            (payload.get("short_mfr") or payload.get("manufacturer", "GEN")[:8]).strip().upper(),
        )
        prof.manufacturer_id = mfr.id
        prof.name = (payload.get("name") or "Neues Fixture").strip()
        prof.short_name = (payload.get("short_name") or "FIXTURE")[:40]
        prof.fixture_type = (payload.get("fixture_type") or "other").strip()
        prof.power_w = int(payload.get("power_w", 0) or 0)
        prof.notes = payload.get("notes", "") or ""
        prof.viz_model = (payload.get("viz_model") or "").strip()[:40]
        from src.core import abstrahlwinkel as _AW
        prof.beam_angle_min, prof.beam_angle_max = _AW.normalisiere(
            payload.get("beam_angle_min"), payload.get("beam_angle_max"))
        prof.zoom_inverted = bool(payload.get("zoom_inverted", False))
        _matrix_felder(prof, payload)
        # FM-83: die alten Modi samt Kanaelen und Bereichen mit DREI
        # Mengen-Abfragen loeschen. Vorher lief das ueber ``s.delete`` je
        # Modus: die Cascade lud fuer jeden Kanal einzeln seine Bereiche nach
        # (bei einer 20x40-Matrix rund 2400 Abfragen, gemessen 1,4 s).
        modi_loeschen(s, prof)
        _modi_schreiben(s, prof, payload)
        s.commit()
        return int(prof.id)


def modi_loeschen(s, prof) -> None:
    """FM-83: alle Modi eines Profils mit Kanaelen und Bereichen loeschen —
    dieselbe Wirkung wie die ORM-Cascade, aber in drei Abfragen."""
    from sqlalchemy import delete
    s.flush()                   # Kopf-Aenderungen zuerst schreiben
    profil_id = prof.id
    modi = select(FixtureMode.id).where(FixtureMode.fixture_id == int(profil_id))
    kanaele = select(FixtureChannel.id).where(FixtureChannel.mode_id.in_(modi))
    s.execute(delete(ChannelRange).where(ChannelRange.channel_id.in_(kanaele))
              .execution_options(synchronize_session=False))
    s.execute(delete(FixtureChannel).where(FixtureChannel.mode_id.in_(modi))
              .execution_options(synchronize_session=False))
    s.execute(delete(FixtureMode).where(FixtureMode.fixture_id == int(profil_id))
              .execution_options(synchronize_session=False))
    # Ein schon geladenes ``prof.modes`` waere sonst veraltet.
    s.expire(prof, ["modes"])


def _modi_schreiben(s, prof, payload: dict) -> None:
    """Modi, Kanaele und Bereiche eines Generator-Payloads unter ``prof``
    anlegen — gemeinsam fuer :func:`create_user_profile` und
    :func:`update_user_profile` (FM-71), damit Anlegen und Ueberschreiben
    dasselbe schreiben."""
    # FM-73: keine zwei Modi gleichen Namens speichern — ein gepatchtes
    # Geraet findet seinen Modus ueber Profil + Modusname. Der Generator
    # meldet Doppelte schon im Dialog; hier steht der Riegel fuer JEDES
    # Payload (auch von Hand gebaut): der zweite heisst „Name (2)“.
    from .modus_wahl import eindeutiger_modusname
    vergeben: set[str] = set()
    for m in payload.get("modes", []):
        channels = m.get("channels", [])
        mode = FixtureMode(
            fixture_id=prof.id,
            name=eindeutiger_modusname(
                (m.get("name") or "Modus").strip(), vergeben),
            channel_count=int(m.get("channel_count", len(channels))),
            description="",
            # FM-26: die physische Rasterform des Modus mitschreiben —
            # Farbzonen (VIZ-50a) und eigene Weiss-Leiste (CDX-52). Ohne
            # diese vier Spalten endet die Eingabe des Generators an
            # dieser Stelle: der Modus entstuende mit den Default-Nullen
            # der Spalten, also "nicht hinterlegt", und `panel_grid_for`
            # gaebe dem Renderer weiter (0, 0). Fehlende Schluessel sind
            # ausdruecklich erlaubt (aeltere Payloads, Handbau) und
            # bedeuten dasselbe wie 0.
            grid_rows=_geo_wert(m.get("grid_rows")),
            grid_cols=_geo_wert(m.get("grid_cols")),
            white_rows=_geo_wert(m.get("white_rows")),
            white_cols=_geo_wert(m.get("white_cols")),
        )
        # FM-83: Kanaele und Bereiche haengen ueber die Beziehungen am Modus
        # und werden am Ende gemeinsam geschrieben (ein flush statt je Kanal
        # einer — bei 2400 Kanaelen der Unterschied zwischen Sekunden und
        # Sekundenbruchteilen).
        s.add(mode)
        for i, ch in enumerate(channels, 1):
            fc = FixtureChannel(
                channel_number=int(ch.get("channel_number", i)),
                name=ch.get("name", f"Kanal {i}"),
                attribute=ch.get("attribute", "raw") or "raw",
                default_value=int(ch.get("default_value", 0)),
                highlight_value=int(ch.get("highlight_value", 255)),
                invert=bool(ch.get("invert", False)),
                resolution=ch.get("resolution", "8bit") or "8bit",
                # FM-46: Zuordnung Dimmer -> Weiss-Segment (0-basiert).
                # Fehlt der Schluessel (aeltere Payloads, Handbau), ist
                # das „keine Zuordnung" — dasselbe wie NULL.
                segment=segment_wert(ch.get("segment")),
                # LAS-33: Laser-Angaben (Muster, Farben, Richtung,
                # Betriebsart) als JSON-Text; fehlt der Schluessel oder
                # ist er ungueltig, bleibt das Feld leer = keine Angaben.
                laser_angaben=_laser_text(ch.get("laser")),
            )
            mode.channels.append(fc)
            for r in ch.get("ranges", []):
                fc.ranges.append(ChannelRange(
                    range_from=int(r.get("range_from", 0)),
                    range_to=int(r.get("range_to", 255)),
                    name=r.get("name", ""),
                    kind=r.get("kind", "") or "",
                ))
    s.flush()


def _add_zq01424(s, mfr):
    """ZQ01424 RGBW PAR (8ch + 4ch) — echte Strahler des Nutzers (M1.1)."""
    _zq_funktion = [
        (0, 3, "DMX-Kanal-Steuerung"), (4, 127, "8 Festfarben"),
        (128, 169, "Sprung (Jump)"), (170, 210, "Übergang (Gradient)"),
        (211, 229, "Sound 1"), (230, 255, "Sound 2"),
    ]
    _add_fixture(s, mfr, "Stage Light ZQ01424", "ZQ01424", "par", 30, [
        ("8-Kanal RGBW", [
            ("Master Dimmer", "intensity", 0,   255),
            ("Rot",          "color_r",   0,   255),
            ("Grün",         "color_g",   0,   255),
            ("Blau",         "color_b",   0,   255),
            ("Weiß",         "color_w",   0,   255),
            ("Strobe",       "shutter",   0,   0,   _MH_SHUTTER_RANGES),
            ("Funktion",     "macro",     0,   0,   _zq_funktion),
            ("Funk.Speed",   "speed",     0,   0),
        ]),
        ("4-Kanal RGBW", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
            ("Weiß", "color_w", 0, 255),
        ]),
    ])


# ── ZQ02001: detaillierte Wertebereiche (reale Geraetedaten, 2026-06-09) ─────
# Explizite kinds, damit die generische Schnellwahl (PresetTile) Farb-/Gobo-
# Slots maschinell erkennen kann ("Rot" allein waere per Namens-Inferenz "").
_ZQ_MH_COLOR = [
    (0,   9,   "Weiß / Offen",     "open"),
    (10,  19,  "Rot",              "color"),
    (20,  29,  "Grün",             "color"),
    (30,  39,  "Blau",             "color"),
    (40,  49,  "Gelb",             "color"),
    (50,  59,  "Orange",           "color"),
    (60,  69,  "Hellblau",         "color"),
    (70,  79,  "Rosa",             "color"),
    (80,  89,  "Hellblau/Rosa",    "color"),
    (90,  99,  "Orange/Hellblau",  "color"),
    (100, 109, "Gelb/Orange",      "color"),
    (110, 119, "Blau/Gelb",        "color"),
    (120, 129, "Grün/Blau",        "color"),
    (130, 139, "Rot/Grün",         "color"),
    (140, 255, "Farbwechsel langsam → schnell", "rotate"),
]
_ZQ_MH_GOBO = [
    (0,   7,   "Kein Gobo",                   "open"),
    (8,   15,  "Gobo 1 (Ring, 3 Spalten)",    "gobo"),
    (16,  23,  "Gobo 2 (Ovale)",              "gobo"),
    (24,  31,  "Gobo 3 (Kreis aus Kreisen)",  "gobo"),
    (32,  39,  "Gobo 4 (Tetris)",             "gobo"),
    (40,  47,  "Gobo 5 (Punkte)",             "gobo"),
    (48,  55,  "Gobo 6 (Spirale)",            "gobo"),
    (56,  63,  "Gobo 7 (Zebra)",              "gobo"),
    (64,  71,  "Kein Gobo (Leerbereich)",     "open"),
    (72,  79,  "Gobo 1 Shake",                "shake"),
    (80,  87,  "Gobo 2 Shake",                "shake"),
    (88,  95,  "Gobo 3 Shake",                "shake"),
    (96,  103, "Gobo 4 Shake",                "shake"),
    (104, 111, "Gobo 5 Shake",                "shake"),
    (112, 119, "Gobo 6 Shake",                "shake"),
    (120, 127, "Gobo 7 Shake",                "shake"),
    (128, 255, "Gobo-Wechsel langsam → schnell", "rotate"),
]
_ZQ_MH_STROBE = [
    (0,   9,   "Kein Strobe (offen)",       "open"),
    (10,  249, "Strobe langsam → schnell",  "strobe"),
    (250, 255, "Strobe aus (offen)",        "open"),
]
_ZQ_MH_GOBO_FX = [
    # Genaue Funktion laut Geraetenotizen unklar ("Effekte des Gobos, Sound
    # usw.") — bewusst neutral als ein Bereich dokumentiert, nur Fader-UI.
    (0, 255, "Gobo-Effekte / Sound (geraeteabhaengig)", ""),
]
_ZQ_MH_RESET = [
    (0,   149, "Keine Funktion", ""),
    (150, 255, "Reset / Rekalibrierung", "reset"),
]


def _zq02001_modes_data():
    """Kanal-Layout des U King ZQ02001 (9ch + 11ch) — reale Geraetedaten des
    Nutzers (2026-06-09), siehe docs/MOVING_HEADS.md.

    Korrektur gegenueber dem alten Profil:
    - Strobe liegt VOR dem Dimmer (9ch: CH5/CH6, 11ch: CH7/CH8) — vorher
      vertauscht (Dimmer CH7, Strobe CH8).
    - 9-Kanal-Modus hat KEINE Fine-Kanaele, dafuer Gobo-FX (CH8) + Reset (CH9).
    - Farbrad/Gobo mit vollstaendigen Einzel-Slots statt grober Sammelbereiche.

    Dokumentierte Annahmen (nicht vom Geraet bestaetigt):
    - CH7 (9ch) / CH9 (11ch) = Pan/Tilt-Speed (analog aelterer Notizen).
    - Strobe 250–255 = "Strobe aus" wird als offen (kein Strobe) interpretiert.
    - Gobo-FX/Sound-Kanal: genaue Funktion geraeteabhaengig, neutral belassen.
    - Tippfehler der Original-Notizen interpretiert: "3–16" → 16–23 (Gobo 2),
      "46–71" → 64–71 (Leerbereich).
    """
    return [
        ("11-Kanal", [
            ("Pan",             "pan",         128, 128),
            ("Pan fein",        "pan_fine",    0,   0),
            ("Tilt",            "tilt",        128, 128),
            ("Tilt fein",       "tilt_fine",   0,   0),
            ("Farbrad",         "color_wheel", 0,   0,   _ZQ_MH_COLOR),
            ("Gobo",            "gobo_wheel",  0,   0,   _ZQ_MH_GOBO),
            ("Strobe",          "shutter",     0,   0,   _ZQ_MH_STROBE),
            ("Master Dimmer",   "intensity",   0,   255),
            ("Pan/Tilt-Speed",  "speed",       0,   0),
            ("Gobo FX / Sound", "gobo_fx",     0,   0,   _ZQ_MH_GOBO_FX),
            ("Reset",           "reset",       0,   0,   _ZQ_MH_RESET),
        ]),
        ("9-Kanal", [
            ("Pan",             "pan",         128, 128),
            ("Tilt",            "tilt",        128, 128),
            ("Farbrad",         "color_wheel", 0,   0,   _ZQ_MH_COLOR),
            ("Gobo",            "gobo_wheel",  0,   0,   _ZQ_MH_GOBO),
            ("Strobe",          "shutter",     0,   0,   _ZQ_MH_STROBE),
            ("Master Dimmer",   "intensity",   0,   255),
            ("Pan/Tilt-Speed",  "speed",       0,   0),
            ("Gobo FX / Sound", "gobo_fx",     0,   0,   _ZQ_MH_GOBO_FX),
            ("Reset",           "reset",       0,   0,   _ZQ_MH_RESET),
        ]),
    ]


def _add_zq02001(s, mfr):
    """U King ZQ02001 Mini Moving Head (11ch + 9ch) — Layout siehe
    _zq02001_modes_data() / docs/MOVING_HEADS.md."""
    _add_fixture(s, mfr, "ZQ02001 Mini Moving Head", "ZQ02001", "moving_head", 25,
                 _zq02001_modes_data())


# ── U King Spider 14ch (Flower/China-Strahler des Nutzers, 2026-06-14) ───────
# Reale QLC+-Definition (Desktop/Lichter/Dani/U-King-Speider.qxf). Zwei LED-
# Baenke teilen sich in LightOS die Standard-Farbattribute -> beide Koepfe zeigen
# dieselbe Programmer-/Effekt-Farbe (gleiche Konvention wie die LED-Bar-Segmente,
# da das Farbmodell eine Farbe pro Fixture kennt). Shutter-Default 8 = offen,
# damit das Licht ohne laufenden EFX leuchtet (EFX oeffnet ihn sonst via
# open_value_for). Fixture-Typ "moving_head", weil das Geraet echte Pan/Tilt-
# Motoren hat -> Pan/Tilt-Invert, EFX-Position und Beam-Vorschau funktionieren.
_SPIDER_SHUTTER = [
    (0,   7,   "Geschlossen",              "closed"),
    (8,   15,  "Offen",                    "open"),
    (16,  131, "Strobe langsam → schnell", "strobe"),
    (132, 139, "Offen",                    "open"),
    (140, 181, "Blinken 1",                "strobe"),
    (182, 189, "Offen",                    "open"),
    (190, 231, "Blinken 2",                "strobe"),
    (232, 239, "Offen",                    "open"),
    (240, 247, "Effekte",                  ""),
    (248, 255, "Offen",                    "open"),
]
_SPIDER_RESET = [
    (0, 255, "Neustart / Maintenance (0–100%)", "reset"),
]


def _spider_modes_data():
    """14-Kanal-Layout des U King Spider (Flower) — siehe U-King-Speider.qxf.

    CH1/CH2 = zwei SEPARATE Tilt-Motoren (Bar L = Kopf 0, Bar R = Kopf 1; die zwei
    Lichtleisten schwenken zu-/voneinander weg), CH3 Bewegungs-Speed, CH4 Master-
    Dimmer, CH5 Shutter/Strobe/Blinken/Effekte, CH6–9 RGBW Bank 1 (Bar L = Kopf 0),
    CH10–13 RGBW Bank 2 (Bar R = Kopf 1), CH14 Neustart/Maintenance.
    Mehrkopf (X-6): wiederholtes Attribut -> N-tes Vorkommen = Kopf N (head)."""
    return [
        ("14-Kanal", [
            ("Tilt Bar Links",  "tilt",      128, 128),   # Kopf 0 (Bar L) — zwei SEPARATE Tilts
            ("Tilt Bar Rechts", "tilt",      128, 128),   # Kopf 1 (Bar R)
            ("Speed",          "speed",     0,   0),
            ("Master Dimmer",  "intensity", 0,   255),
            ("Shutter/Strobe", "shutter",   8,   8,   _SPIDER_SHUTTER),
            ("Rot 1",          "color_r",   0,   255),
            ("Grün 1",         "color_g",   0,   255),
            ("Blau 1",         "color_b",   0,   255),
            ("Weiß 1",         "color_w",   0,   255),
            ("Rot 2",          "color_r",   0,   255),
            ("Grün 2",         "color_g",   0,   255),
            ("Blau 2",         "color_b",   0,   255),
            ("Weiß 2",         "color_w",   0,   255),
            ("Neustart",       "reset",     0,   0,   _SPIDER_RESET),
        ]),
    ]


def _add_spider(s, mfr):
    """U King Spider 14ch (Flower) — Layout siehe _spider_modes_data()."""
    _add_fixture(s, mfr, "Spider 14ch", "SPIDER14", "moving_head", 32,
                 _spider_modes_data())


# ── Weitere China-Strahler des Nutzers (Desktop/Lichter/Dani, 2026-06-14) ────
# Drei vollstaendige QLC+-Definitionen, fest als builtin uebernommen.

# Einfacher Strobe-Kanal (0 = kein Strobe/offen, 1..255 = Strobe schnell):
# Bei diesen Geraeten heisst "Aus" = Strobe aus = Dauerlicht -> kind "open",
# damit der Default 0 das Licht leuchten laesst (PAR/Laser haben sonst kein
# offenes Shutter -> waeren dunkel).
_SIMPLE_STROBE = [
    (0, 0,   "Aus (kein Strobe)",        "open"),
    (1, 255, "Strobe langsam → schnell", "strobe"),
]

# Conti Moving Head: Gobo-Rad (statisch / Shake / Auto) — faithful Geraetenamen.
_CONTI_GOBO = [
    (0,   7,   "Offen",            "open"),
    (8,   15,  "Ring",             "gobo"),
    (16,  23,  "Tunnel",           "gobo"),
    (24,  31,  "3 Kreise",         "gobo"),
    (32,  39,  "Tetris",           "gobo"),
    (40,  47,  "Punkte",           "gobo"),
    (48,  55,  "Spirale",          "gobo"),
    (56,  63,  "Zebra",            "gobo"),
    (64,  71,  "Offen",            "open"),
    (72,  79,  "Ring (Shake)",     "shake"),
    (80,  87,  "Tunnel (Shake)",   "shake"),
    (88,  95,  "3 Kreise (Shake)", "shake"),
    (96,  103, "Tetris (Shake)",   "shake"),
    (104, 111, "Punkte (Shake)",   "shake"),
    (112, 119, "Spirale (Shake)",  "shake"),
    (120, 127, "Zebra (Shake)",    "shake"),
    (128, 255, "Gobo-Wechsel langsam → schnell", "rotate"),
]
# Conti "Auto" (eingebaute Programme) bzw. Laser "Effekt": neutral, ein Bereich.
_AUTO_PROGRAM = [(0, 255, "Auto-Programm", "")]


def _conti_mh_modes_data():
    """Conti Moving Head 11ch — Conti-Moving-Head.qxf. Farbrad/Strobe sind
    identisch zum ZQ02001 (gleiches China-Rad), Gobo mit faithful Conti-Namen,
    plus Auto-Programm- und Reset-Kanal."""
    return [
        ("11-Kanal", [
            ("Pan",            "pan",         128, 128),
            ("Pan fein",       "pan_fine",    0,   0),
            ("Tilt",           "tilt",        128, 128),
            ("Tilt fein",      "tilt_fine",   0,   0),
            ("Farbrad",        "color_wheel", 0,   0,   _ZQ_MH_COLOR),
            ("Gobo",           "gobo_wheel",  0,   0,   _CONTI_GOBO),
            ("Strobe",         "shutter",     0,   0,   _ZQ_MH_STROBE),
            ("Master Dimmer",  "intensity",   0,   255),
            ("Pan/Tilt-Speed", "speed",       0,   0),
            ("Auto-Programm",  "macro",       0,   0,   _AUTO_PROGRAM),
            ("Reset",          "reset",       0,   0,   _SPIDER_RESET),
        ]),
    ]


# ── Clay Paky Sharpy (Beam Moving Head) ──────────────────────────────────────
# Verifizierter 16-Kanal-Standard-Chart: Open Fixture Library (clay-paky/sharpy)
# + Web-Gegencheck (2026-07-18). Beam-Mover -> fuellt die BEAM-Luecke der Library
# (alle bisherigen MHs sind Spot/Wash). KEIN Zoom (fixer ~0-3.8°-Beam); festes
# Gobo-Rad, 8-Facetten-Prisma, Frost, Focus. Ungewoehnliche Sharpy-Reihenfolge:
# Farbe/Strobe/Dimmer VOR Pan/Tilt (10-13), Control 14-16.
_SHARPY_COLOR = [
    (0,   6,   "Weiß / Offen", "open"),
    (7,   14,  "Rot",          "color"),
    (15,  22,  "Orange",       "color"),
    (23,  30,  "Aquamarin",    "color"),
    (31,  38,  "Grün",         "color"),
    (39,  46,  "Hellgrün",     "color"),
    (47,  54,  "Lavendel",     "color"),
    (55,  62,  "Pink",         "color"),
    (63,  70,  "Gelb",         "color"),
    (71,  78,  "Magenta",      "color"),
    (79,  86,  "Cyan",         "color"),
    (87,  94,  "CTO 2600 K",   "color"),
    (95,  102, "CTO 1900 K",   "color"),
    (103, 110, "CTB 8000 K",   "color"),
    (111, 127, "Blau",         "color"),
    (128, 255, "Farbrad-Rotation langsam → schnell", "rotate"),
]
_SHARPY_GOBO = [
    (0,   3,   "Offen / kein Gobo",       "open"),
    (4,   71,  "Statische Gobos 1–17",    "gobo"),
    (72,  159, "Gobo-Rotation ±5–60 rpm", "rotate"),
    (160, 255, "Gobo-Shake",              "rotate"),
]
# Sharpy-eigene Shutter-Ranges: 0-3 = GESCHLOSSEN (NICHT der generische
# _MH_SHUTTER_RANGES, wo 0 = offen ist!) -> Default 106 = offen (dunkel via Dimmer 0).
_SHARPY_SHUTTER = [
    (0,   3,   "Geschlossen"),
    (4,   103, "Strobe 1 → 12 Hz"),
    (104, 107, "Offen"),
    (108, 207, "Puls-Strobe"),
    (208, 212, "Offen"),
    (213, 251, "Zufalls-Strobe"),
    (252, 255, "Offen"),
]
_SHARPY_PRISM = [
    (0,   127, "Kein Prisma",     "open"),
    (128, 255, "Prisma (8-fach)", "prism"),
]
_SHARPY_PRISM_ROT = [
    (0,   127, "Feste Position 0° → 540°"),
    (128, 255, "Rotation ±43 rpm"),
]
_SHARPY_FUNCTION = [
    (0,   11,  "Standard"),
    (12,  24,  "Pan/Tilt schnell"),
    (25,  37,  "Pan/Tilt normal"),
    (38,  50,  "Dimmer konventionell"),
    (51,  62,  "Dimmer linear"),
    (63,  255, "Standard"),
]
# Safety: Reset/Lampe defaulten auf 0 = keine Funktion (kein versehentlicher Reset,
# keine Lampe-aus). 26-100 auf Lamp = Lampe AUS -> NIE als Default/Highlight.
_SHARPY_RESET = [
    (0,   25,  "Keine Funktion"),
    (26,  76,  "Effekt-Reset"),
    (77,  127, "Pan/Tilt-Reset"),
    (128, 255, "Kompletter Reset"),
]
_SHARPY_LAMP = [
    (0,   25,  "Keine Funktion"),
    (26,  100, "Lampe AUS"),
    (101, 255, "Lampe AN"),
]


def _sharpy_modes_data():
    """Clay Paky Sharpy — 16-Kanal-Standard (verifiziert OFL + Web). Reihenfolge
    exakt wie im Chart; jedes Attribut kommt GENAU EINMAL vor (Single-Head, keine
    attr#N-Mehrkopf-Deutung). Shutter-Default 106 = OFFEN (Sharpy 0-3 = zu)."""
    return [
        ("16-Kanal (Standard)", [
            ("Farbe",          "color_wheel",    0,   0,   _SHARPY_COLOR),
            ("Shutter/Strobe", "shutter",        106, 106, _SHARPY_SHUTTER),
            ("Dimmer",         "intensity",      0,   255),
            ("Gobo",           "gobo_wheel",     0,   0,   _SHARPY_GOBO),
            ("Prisma",         "prism",          0,   0,   _SHARPY_PRISM),
            ("Prisma Rot.",    "prism_rotation", 0,   0,   _SHARPY_PRISM_ROT),
            ("P/T-Speed",      "speed",          0,   0),
            ("Frost",          "frost",          0,   0),
            ("Fokus",          "focus",          128, 128),
            ("Pan",            "pan",            128, 128),
            ("Pan Fine",       "pan_fine",       0,   0),
            ("Tilt",           "tilt",           128, 128),
            ("Tilt Fine",      "tilt_fine",      0,   0),
            ("Funktion",       "macro",          0,   0,   _SHARPY_FUNCTION),
            ("Reset",          "reset",          0,   0,   _SHARPY_RESET),
            ("Lampe",          "lamp",           0,   0,   _SHARPY_LAMP),
        ]),
    ]


def _add_claypaky_sharpy(s, mfr):
    """Clay Paky Sharpy — Beam Moving Head (16ch Standard). fixture_type=moving_head
    -> buildMovingHead im 3D. Safety-Defaults: Shutter 106 = OFFEN (dunkel wird ueber
    Dimmer 0 erreicht, nicht ueber zu-Shutter), Dimmer 0; Funktion/Reset/Lampe 0 =
    keine Funktion. Fuellt die Beam-Luecke (alle bisherigen MHs Spot/Wash)."""
    _add_fixture(s, mfr, "Sharpy (Beam 16ch)", "SHARPY", "moving_head", 189,
                 _sharpy_modes_data())


def _add_conti_mh(s, mfr):
    """Conti Moving Head 11ch — Layout siehe _conti_mh_modes_data()."""
    _add_fixture(s, mfr, "Moving Head 11ch", "CONTIMH", "moving_head", 30,
                 _conti_mh_modes_data())


def _klein_conti_modes_data():
    """Klein Conti 7ch RGBW Color Changer — Klein-Conti.qxf. Shutter 0 = offen
    (Dauerlicht), Color-Wheel ohne Slot-Daten (nur Fader)."""
    return [
        ("7-Kanal RGBW", [
            ("Master Dimmer", "intensity",   0, 255),
            ("Rot",           "color_r",     0, 255),
            ("Grün",          "color_g",     0, 255),
            ("Blau",          "color_b",     0, 255),
            ("Weiß",          "color_w",     0, 255),
            ("Strobe",        "shutter",     0, 0,   _SIMPLE_STROBE),
            ("Farbrad",       "color_wheel", 0, 0),
        ]),
    ]


def _add_klein_conti(s, mfr):
    """Klein Conti 7ch RGBW — Layout siehe _klein_conti_modes_data()."""
    _add_fixture(s, mfr, "Conti 7ch RGBW", "KLEINCONTI", "par", 10,
                 _klein_conti_modes_data())


def _party_laser_modes_data():
    """Party Lights Laser 7ch — Party-Lights-Laser-Stage lighting.qxf. Zwei rote
    Dioden teilen color_r, Motor = Rotationsachse (pan), Effekt = Programme."""
    return [
        ("7-Kanal", [
            ("Effekt",  "macro",   0, 0,   _AUTO_PROGRAM),
            ("Rot 1",   "color_r", 0, 255),
            ("Rot 2",   "color_r", 0, 255),
            ("Grün",    "color_g", 0, 255),
            ("Blau",    "color_b", 0, 255),
            ("Strobe",  "shutter", 0, 0,   _SIMPLE_STROBE),
            ("Motor",   "pan",     0, 0),
        ]),
    ]


def _add_party_laser(s, mfr):
    """Party Lights Laser 7ch — Layout siehe _party_laser_modes_data()."""
    _add_fixture(s, mfr, "Laser Stage Lighting", "PARTYLASER", "laser", 30,
                 _party_laser_modes_data())


def _l2600_head_channels(p, third_channel, group_on_255):
    """Kopf-Kanäle (1-4 bzw. 18-21) einer L2600-Mustergruppe. ``p`` = Namens-
    Präfix ("A: "/"B: "), ``third_channel`` = Bank-Kanal (nur Gruppe A) bzw.
    Leerkanal (Gruppe B), ``group_on_255`` = Range-Name für Wert 255.
    Shutter-Default bewusst 0 (Laser AUS beim Patchen — Laser-Safety, anders
    als der Offen-Default bei Scheinwerfern)."""
    return [
        (p + "Laser An/Aus", "shutter", 0, 255 if p == "A: " else 0, [
            (0, 0,     "Aus",                 "closed"),
            (1, 99,    "Auto-Programm",       ""),
            (100, 199, "Sound-Modus",         "sound"),
            (200, 254, "Speichern",           ""),
            (255, 255, group_on_255,          "open"),
        ]),
        (p + "Grenzverhalten", "laser_boundary", 0, 0, [
            (0, 49,    "Rand: durchlaufen",           ""),
            (50, 99,   "Rand: wiedereintreten",       ""),
            (100, 149, "Rand: ausblenden",            ""),
            (150, 199, "Rand: Zoom-out + ausblenden", ""),
            (200, 255, "Speichern",                   ""),
        ]),
        third_channel,
        (p + "Musterauswahl", "gobo_wheel", 0, 0, [
            (0, 255, "Muster (1 Wert = 1 Muster)", "gobo"),
        ]),
    ]


def _l2600_pattern_block(p):
    """Muster-Steuerblock (Kanäle 5-17 bzw. 22-34) einer L2600-Mustergruppe —
    Gruppe B wiederholt exakt dieselben Attribute wie A (Mehrkopf X-6:
    2. Vorkommen = Kopf 1 = ``attr#1``). Handbuch-verifiziert (Davids Fotos
    S. 6/8): nur die Y-ZOOM-Verzerrung ist seitenvertauscht (rechts/links statt
    auf/ab), die Y-BEWEGUNG trägt dieselben Labels wie X."""
    return [
        (p + "Muster-Zoom", "zoom", 0, 0, [
            (0, 127,   "Größe statisch",          ""),
            (128, 159, "Dyn. Zoom out",           ""),
            (160, 191, "Dyn. Zoom in",            ""),
            (192, 223, "Dyn. Zoom in/out",        ""),
            (224, 255, "Dyn. Zoom + Rotation",    ""),
        ]),
        (p + "Muster-Rotation", "gobo_rotation", 0, 0, [
            (0, 127,   "Winkel statisch",              ""),
            (128, 159, "Dyn. 2 Kreise CW+CCW",         "rotate"),
            (160, 191, "Dyn. 1 Kreis CCW",             "rotate"),
            (192, 223, "Dyn. im Uhrzeigersinn",        "rotate"),
            (224, 255, "Dyn. gegen Uhrzeigersinn",     "rotate"),
        ]),
        (p + "X-Bewegung", "laser_x", 64, 64, [
            (0, 127,   "Position statisch", ""),
            (128, 159, "Welle aufwärts",    ""),
            (160, 191, "Welle abwärts",     ""),
            (192, 223, "Lauf links",        ""),
            (224, 255, "Lauf rechts",       ""),
        ]),
        (p + "Y-Bewegung", "laser_y", 64, 64, [
            # Handbuch (S. 6/8, Davids Fotos): CH8/CH25 tragen dieselben Labels
            # wie X — NICHT seitenvertauscht (nur die Zoom-Verzerrung ist es).
            (0, 127,   "Position statisch", ""),
            (128, 159, "Welle aufwärts",    ""),
            (160, 191, "Welle abwärts",     ""),
            (192, 223, "Lauf links",        ""),
            (224, 255, "Lauf rechts",       ""),
        ]),
        (p + "X-Zoom", "laser_zoom_x", 0, 0, [
            (0, 127,   "Größe statisch",        ""),
            (128, 159, "Verzerrung aufwärts",   ""),
            (160, 191, "Verzerrung abwärts",    ""),
            (192, 223, "Dyn. Zoom in/out",      ""),
            (224, 255, "Dyn. Rotation + Zoom",  ""),
        ]),
        (p + "Y-Zoom", "laser_zoom_y", 0, 0, [
            (0, 127,   "Größe statisch",        ""),
            (128, 159, "Verzerrung rechts",     ""),
            (160, 191, "Verzerrung links",      ""),
            (192, 223, "Dyn. Zoom in/out",      ""),
            (224, 255, "Dyn. Rotation + Zoom",  ""),
        ]),
        (p + "Punktfarbe", "laser_color", 0, 0, [
            (0, 0,   "Originalfarben",                            ""),
            (1, 255, "Farbwechsel je Punktgruppe (Wert = Tempo)", ""),
        ]),
        (p + "Muster-Farbwechsel", "laser_color_change", 0, 0, [
            (0, 7,     "Originalfarbe",          ""),
            (8, 15,    "Rot",                    "color"),
            (16, 23,   "Gelb",                   "color"),
            (24, 31,   "Grün",                   "color"),
            (32, 39,   "Cyan",                   "color"),
            (40, 47,   "Blau",                   "color"),
            (48, 55,   "Pink",                   "color"),
            (56, 63,   "Weiß",                   "color"),
            (64, 95,   "Muster RGB-Wechsel",     ""),
            (96, 127,  "Muster YCP-Wechsel",     ""),
            (128, 159, "Muster RGBYCPW-Wechsel", ""),
            (160, 191, "7-Farben-Wechsel",       ""),
            (192, 223, "Sinus-Chasing",          ""),
            (224, 255, "Cosinus-Chasing",        ""),
        ]),
        (p + "Punkte", "laser_dots", 0, 0, [
            (0, 63,    "Original-Punkte",           ""),
            (64, 127,  "Sweep-Linie mit Blanking",  ""),
            (128, 159, "Sweep-Linie ohne Blanking", ""),
            (160, 255, "Speichern",                 ""),
        ]),
        (p + "Zeichnen-Anteil", "laser_draw", 0, 0, [
            (0, 127,   "Muster komplett sichtbar",                     ""),
            (128, 255, "Anteil der gezeichneten Linie (m. Zeichenmodus)", ""),
        ]),
        (p + "Zeichenmodus", "laser_draw_mode", 0, 0, [
            (0, 63,    "Manuell: Sinus",   ""),
            (64, 127,  "Manuell: Cosinus", ""),
            (128, 159, "Dynamisch A",      ""),
            (160, 191, "Dynamisch B",      ""),
            (192, 223, "Dynamisch C",      ""),
            (224, 255, "Dynamisch D",      ""),
        ]),
        (p + "Verdrehung", "laser_twist", 255, 255, [
            (0, 255, "Twist (größer = weniger Verdrehung)", ""),
        ]),
        (p + "Raster", "laser_grating", 0, 0, [
            (0, 255, "Rastergruppen (größer = kleineres Muster)", ""),
        ]),
    ]


def _l2600_modes_data():
    """Ehaho L2600 („3D Partylight" / 3D Animation RGB Laser) — Charts aus dem
    offiziellen Manual (ManualsLib #3494357, S. 7-11; DMXControl-DDF als
    Gegenprobe). Nur 6ch (Simple) + 34ch (Professional) existieren am Gerät.
    ACHTUNG: der 6ch-Modus hat ein EIGENES Layout, NICHT die ersten 6 Kanäle
    des 34ch-Charts. 34ch: Ch1-17 = Mustergruppe A, Ch18-34 = Gruppe B
    (identische Attribute -> Kopf 0/1, Ch20 ist leer). VOLLSTÄNDIG am HANDBUCH
    gegengelesen (Davids Fotos S. 6/7/8/9, 2026-07-04): 34 Kanäle korrekt
    (Ehaho-Produktseite „32ch" falsch); Ch18=0 = „Alle AUS", 255 = „Gruppe A AUS,
    Gruppe B EIN" -> Shutter-Default 0 richtig (LAS-09 CH18 geklärt); Ch20 =
    „Keine Funktion"/leer bestätigt; laser_y-Bewegungs-Labels ans Handbuch
    angeglichen (= X, nicht mehr vertauscht). Offen nur: 6ch-Ch5 (nicht in den
    Fotos)."""
    return [
        ("6-Kanal (Simple DMX)", [
            ("Laser An/Aus", "shutter", 0, 255, [
                (0, 0,   "Aus", "closed"),
                (1, 255, "An",  "open"),
            ]),
            ("Programm", "macro", 0, 0, [
                (0, 31,    "Auto: Preset-Effekte",  ""),
                (32, 63,   "Auto: Preset seriell",  ""),
                (64, 95,   "Auto: Preset gemischt", ""),
                (96, 127,  "Speichern",             ""),
                (128, 159, "Sound: Preset-Effekte", "sound"),
                (160, 191, "Sound: Preset seriell", "sound"),
                (192, 223, "Sound: Preset gemischt", "sound"),
                (224, 255, "Speichern",             ""),
            ]),
            ("Musterbank", "laser_bank", 0, 0, [
                (0, 223,   "Bänke 1-14", ""),
                (224, 255, "Bank 0",     ""),
            ]),
            ("Farbe", "color_wheel", 0, 0, [
                (0, 31,    "Vollfarbe", "color"),
                (32, 63,   "Rot",       "color"),
                (64, 95,   "Gelb",      "color"),
                (96, 127,  "Grün",      "color"),
                (128, 159, "Cyan",      "color"),
                (160, 191, "Blau",      "color"),
                (192, 223, "Pink",      "color"),
                (224, 255, "Weiß",      "color"),
            ]),
            ("Auto/Sound-Feinwahl", "raw", 0, 0, [
                (0, 255, "Undokumentiert (Manual unvollständig)", ""),
            ]),
            ("Geschwindigkeit", "speed", 0, 0, [
                (0, 0,   "Keine Bewegung",   ""),
                (1, 255, "Langsam → schnell", ""),
            ]),
        ]),
        ("34-Kanal (Professional DMX)",
         _l2600_head_channels(
             "A: ",
             ("A: Musterbank", "laser_bank", 0, 0, [
                 (0, 223,   "Animations-Bänke 1-14",     ""),
                 (224, 243, "Übergang (undokumentiert)", ""),
                 (244, 255, "Beam-Bank 0",               ""),
             ]),
             "Muster-Modus (DMX-Steuerung)")
         + _l2600_pattern_block("A: ")
         + _l2600_head_channels(
             "B: ",
             ("B: Ohne Funktion", "raw", 0, 0),
             "Gruppe B an (A aus)")
         + _l2600_pattern_block("B: ")),
    ]


def _add_ehaho_l2600(s, mfr):
    """Ehaho L2600 3D-Animations-Laser — Layout siehe _l2600_modes_data()."""
    _add_fixture(s, mfr, "L2600 3D Animation RGB Laser", "L2600LASER", "laser",
                 30, _l2600_modes_data())


def _fb4_modes_data():
    """Pangolin FB4 (Profi-Laser-Interface) im DMX/Art-Net-Fernsteuermodus —
    offizielle Profile aus dem Pangolin-Wiki (hardware:fb4:dmx16 + dmx39,
    LAS-08). Kein Punkt-Streaming: die Kanäle triggern/formen auf dem FB4
    gespeicherte Cues (Seiten/Cues wie Bank/Muster beim China-Laser).
    16ch = "FB3"-Profil (auch von FB3/QuickShow genutzt), Kanal 1 wählt den
    aktiven Kanalumfang. 39ch = Setup-Block Ch2-13 (nur im Setup-Modus aktiv,
    16-bit-Paare; Fein-Bytes als raw) + Playback-Block Ch14-39; Setup/Playback-
    Duplikate (Größe/Winkel/Position) laufen als Mehrkopf (Kopf 0 = Setup,
    Kopf 1 = Playback). Safety-Defaults: Ch1 = 0 (Blackout/Safe), Dimmer = 0,
    kontinuierliche Z-Rotation = 128 (0 RPM)."""
    return [
        ("16-Kanal (FB3-Profil)", [
            ("DMX-Modus", "shutter", 0, 255, [
                (0, 32,    "Blackout",       "closed"),
                (33, 95,   "4-Kanal-Modus",  ""),
                (96, 159,  "8-Kanal-Modus",  ""),
                (160, 224, "12-Kanal-Modus", ""),
                (225, 255, "16-Kanal-Modus", "open"),
            ]),
            ("Seite", "laser_bank", 0, 0, [
                (0, 255, "Seite 1-9 (je ~16er-Schritt)", ""),
            ]),
            ("Cue", "gobo_wheel", 0, 0, [
                (0, 32,    "Kein Cue aktiv",     ""),
                (33, 223,  "Cue 1-48",           "gobo"),
                (224, 255, "Cue wiederholen",    ""),
            ]),
            ("Cue-Geschwindigkeit", "speed", 0, 0, [
                (0, 15,   "Volle Geschwindigkeit", ""),
                (16, 31,  "Pause",                 ""),
                (32, 255, "25-200 %",              ""),
            ]),
            ("Dimmer", "intensity", 0, 255, [
                (0, 255, "0-100 %", ""),
            ]),
            ("Zoom", "zoom", 255, 255, [
                (0, 255, "0-100 %", ""),
            ]),
            ("Größe X", "laser_zoom_x", 255, 255, [
                (0, 255, "-100 bis +100 %", ""),
            ]),
            ("Größe Y", "laser_zoom_y", 255, 255, [
                (0, 255, "-100 bis +100 %", ""),
            ]),
            ("Winkel Z", "gobo_rotation", 0, 0, [
                (0, 255, "0-360°", ""),
            ]),
            ("Position X", "laser_x", 128, 128, [
                (0, 255, "links → rechts (128 = Mitte)", ""),
            ]),
            ("Position Y", "laser_y", 128, 128, [
                (0, 255, "oben → unten (128 = Mitte)", ""),
            ]),
            ("Sichtbare Punkte", "laser_draw", 255, 255, [
                (0, 255, "0-100 % der Punkte", ""),
            ]),
            ("Scan-Rate", "laser_scan_rate", 0, 0, [
                (0, 32,    "Cue-Vorgabe",  ""),
                (33, 223,  "6K-29K pps",   ""),
                (224, 255, "30K pps",      ""),
            ]),
            ("Cue-Freigabe", "macro", 0, 0, [
                (0, 32,    "Standard", ""),
                (33, 95,   "Halten",   ""),
                (96, 159,  "Schleife", ""),
                (160, 224, "Nächster", ""),
                (225, 255, "Stopp",    ""),
            ]),
            ("Farbscrollen", "laser_color_change", 0, 0, [
                (0, 32,    "Original-Cue-Farbe", ""),
                (33, 224,  "Farb-Scroll",        ""),
                (225, 255, "Weiß",               "color"),
            ]),
            ("Reserviert", "raw", 0, 0),
        ]),
        ("39-Kanal", [
            ("Fixture-Modus", "shutter", 0, 251, [
                (0, 239,   "Blackout/Safe",  "closed"),
                (240, 250, "Setup-Modus",    ""),
                (251, 255, "Playback-Modus", "open"),
            ]),
            ("Max. Intensität (Setup)", "intensity", 255, 255, [
                (0, 255, "Helligkeits-Limit 0-100 %", ""),
            ]),
            ("Testframes (Setup)", "macro", 0, 0, [
                (0, 255, "Testframe-Auswahl", ""),
            ]),
            ("Größe X (Setup)", "laser_zoom_x", 255, 255, [
                (0, 255, "-100 bis +100 % (16 bit mit Feinkanal)", ""),
            ]),
            ("Größe X fein", "raw", 255, 255),
            ("Größe Y (Setup)", "laser_zoom_y", 255, 255, [
                (0, 255, "-100 bis +100 % (16 bit)", ""),
            ]),
            ("Größe Y fein", "raw", 255, 255),
            ("Position X (Setup)", "laser_x", 128, 128, [
                (0, 255, "-100 bis +100 % (128 = Mitte)", ""),
            ]),
            ("Position X fein", "raw", 0, 0),
            ("Position Y (Setup)", "laser_y", 128, 128, [
                (0, 255, "-100 bis +100 % (128 = Mitte)", ""),
            ]),
            ("Position Y fein", "raw", 0, 0),
            ("Rotation Z (Setup)", "gobo_rotation", 0, 0, [
                (0, 255, "0-360° (16 bit)", ""),
            ]),
            ("Rotation Z fein", "raw", 0, 0),
            ("Seite", "laser_bank", 0, 0, [
                (0, 255, "Seitenindex 1-255", ""),
            ]),
            ("Cue", "gobo_wheel", 0, 0, [
                (0, 255, "Cue-Index 1-255", "gobo"),
            ]),
            ("Cue-Geschwindigkeit", "speed", 0, 0, [
                (0, 0,   "0 %",       ""),
                (1, 255, "1-255 %",   ""),
            ]),
            ("Dimmer (Playback)", "intensity", 0, 255, [
                (0, 255, "0-100 %", ""),
            ]),
            ("Zoom", "zoom", 255, 255, [
                (0, 255, "0-100 % (16 bit)", ""),
            ]),
            ("Zoom fein", "raw", 255, 255),
            ("Größe X (Playback)", "laser_zoom_x", 255, 255, [
                (0, 255, "-100 bis +100 % (16 bit)", ""),
            ]),
            ("Größe X fein (Playback)", "raw", 255, 255),
            ("Größe Y (Playback)", "laser_zoom_y", 255, 255, [
                (0, 255, "-100 bis +100 % (16 bit)", ""),
            ]),
            ("Größe Y fein (Playback)", "raw", 255, 255),
            ("Winkel Z (Playback)", "gobo_rotation", 0, 0, [
                (0, 255, "0-359° (16 bit)", ""),
            ]),
            ("Winkel Z fein (Playback)", "raw", 0, 0),
            ("Z-Rotation kontinuierlich", "gobo_rotation", 128, 128, [
                (0, 127,   "gegen Uhrzeigersinn (bis -60 RPM)", "rotate"),
                (128, 128, "Stillstand (0 RPM)",                ""),
                (129, 255, "im Uhrzeigersinn (bis +60 RPM)",    "rotate"),
            ]),
            ("Z-Rotation fein", "raw", 0, 0),
            ("Position X (Playback)", "laser_x", 128, 128, [
                (0, 255, "-100 bis +100 % (128 = Mitte)", ""),
            ]),
            ("Position X fein (Playback)", "raw", 0, 0),
            ("Position Y (Playback)", "laser_y", 128, 128, [
                (0, 255, "-100 bis +100 % (128 = Mitte)", ""),
            ]),
            ("Position Y fein (Playback)", "raw", 0, 0),
            ("Scan-Rate", "laser_scan_rate", 0, 0, [
                (0, 255, "5K-30K pps", ""),
            ]),
            ("Rot", "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
            ("Farb-Blending (Alpha)", "laser_color", 0, 0, [
                (0, 0,   "Originalfarben",       ""),
                (1, 255, "Blending 0-100 %",     ""),
            ]),
            ("Punkte ab Anfang", "laser_draw", 0, 0, [
                (0, 255, "Punkte vom Anfang entfernen", ""),
            ]),
            ("Punkte ab Ende", "laser_draw", 0, 0, [
                (0, 255, "Punkte vom Ende entfernen", ""),
            ]),
            ("Strobe", "strobe", 0, 0, [
                (0, 0,   "Aus",       ""),
                (1, 255, "1-20 Hz",   "strobe"),
            ]),
        ]),
    ]


def _add_pangolin_fb4(s, mfr):
    """Pangolin FB4 (DMX/Art-Net-Fernsteuerung) — Layout siehe _fb4_modes_data()."""
    _add_fixture(s, mfr, "FB4 (DMX-Modus)", "PANGFB4", "laser", 0,
                 _fb4_modes_data())


def _eurolite_gross_modes_data():
    """Eurolite „Großer Straler" 5ch RGB Color Changer —
    Eurolite-Großer-Straler.qxf. Kanal-Reihenfolge laut Mode: R,G,B,Dimmer,
    Shutter (Shutter 0 = offen → leuchtet bei Default)."""
    return [
        ("5-Kanal RGB", [
            ("Rot",           "color_r",   0, 255),
            ("Grün",          "color_g",   0, 255),
            ("Blau",          "color_b",   0, 255),
            ("Master Dimmer", "intensity", 0, 255),
            ("Strobe",        "shutter",   0, 0,   _SIMPLE_STROBE),
        ]),
    ]


def _add_eurolite_gross(s, mfr):
    """Eurolite Großer Straler 5ch — Layout siehe _eurolite_gross_modes_data()."""
    _add_fixture(s, mfr, "Großer Strahler 5ch", "EUROGROSS", "par", 32,
                 _eurolite_gross_modes_data())


def _fog_hazer_modes_data():
    """Nebelmaschine/Hazer — Nebelausstoss (und optional Lüfter) per DMX.
    ``Nebel`` = ``dimmer`` (0 = aus, 255 = voll) -> Grand-Master/Blackout skalieren
    den Nebel wie ein Dimmer mit (Safety: Blackout stoppt den Ausstoss). ``Lüfter``
    hat ein EIGENES Attribut ``fan`` (CDX-07): sonst deduplizierte der Programmer
    beide ``dimmer``-Kanaele zu EINEM Regler und der Lüfter spiegelte still den
    Nebelwert (nicht getrennt steuerbar). ``fan`` liegt in der Effect-Gruppe ->
    eigener Regler, NICHT vom Grand-Master/Blackout skaliert (Lüfter laeuft weiter)."""
    return [
        ("1-Kanal (Nebel)", [
            ("Nebel", "dimmer", 0, 200),
        ]),
        ("2-Kanal (Nebel + Lüfter)", [
            ("Nebel",  "dimmer", 0, 200),
            ("Lüfter", "fan",    0, 0),
        ]),
    ]


def _add_fog_hazer(s, mfr):
    """Eurolite N-10 Nebelmaschine (Hazer) — schliesst die Library-Luecke, dass
    es KEIN eingebautes Fog-/Nebel-Profil gab (FIX-FOG, UXTEST-3-Audit). Patchbar
    ohne Custom-Profil; rendert als Hazer im 3D-Visualizer, Fog-Icon in der 2D-View."""
    _add_fixture(s, mfr, "N-10 Nebelmaschine", "EURON10", "hazer", 950,
                 _fog_hazer_modes_data())


# ── ADJ Flat Par QWH12X (12x5W RGBW, Art.-Nr. 1226100244, 2026-06-25) ────────
# Faithful aus dem ADJ-Handbuch der baugleichen QA12X-Serie (gleiche Platine,
# nur Amber→Weiß): 8 DMX-Modi (1–8 Kanal). Hier modelliert sind die für die
# Software-Farbmischung nutzbaren Direkt-RGBW-Modi 4/5/7/8 — die reinen
# Makro-Modi 1/2/3/6 mischen nur über Farb-Makros (kein freies RGBW) und sind
# als Makro-Range im color_wheel der Modi 7/8 bereits abgebildet.
# Strobe 0–15 = aus (Dauerlicht) → kind "open", damit Default 0 leuchtet.
_FLATPAR_STROBE = [
    (0,  15,  "Aus (kein Strobe)",        "open"),
    (16, 255, "Strobe langsam → schnell", "strobe"),
]
# Farb-Makros (Kanal-Werte aus dem 1-Kanal-Modus, Amber→Weiß für die RGBW-
# Variante). Bilden im Programmer Farbrad-Kacheln (kind "color"/"open").
_FLATPAR_MACROS = [
    (0,   15,  "Aus",                      "open"),
    (16,  31,  "Rot",                      "color"),
    (32,  47,  "Grün",                     "color"),
    (48,  63,  "Blau",                     "color"),
    (64,  79,  "Weiß",                     "color"),
    (80,  95,  "Rot + Grün",               "color"),
    (96,  111, "Rot + Blau",               "color"),
    (112, 127, "Rot + Weiß",               "color"),
    (128, 143, "Grün + Blau",              "color"),
    (144, 159, "Grün + Weiß",              "color"),
    (160, 175, "Blau + Weiß",              "color"),
    (176, 191, "Rot + Grün + Blau",        "color"),
    (192, 207, "Rot + Grün + Weiß",        "color"),
    (208, 223, "Rot + Blau + Weiß",        "color"),
    (224, 239, "Grün + Blau + Weiß",       "color"),
    (240, 255, "Rot + Grün + Blau + Weiß", "color"),
]
# 8-Kanal CH7: wählt aus, was CH1–4/CH6/CH8 tun (Default 0 = Dimmer-Modus →
# direktes RGBW + Strobe auf CH6 aktiv, wie in den kleineren Modi).
_FLATPAR_MODESEL = [
    (0,   51,  "Dimmer-Modus (RGBW direkt)", ""),
    (52,  102, "Farb-Makro-Modus",           ""),
    (103, 153, "Color-Change-Modus",         ""),
    (154, 204, "Color-Fade-Modus",           ""),
    (205, 255, "Sound-Active-Modus",         ""),
]


def _flatpar_qwh12x_modes_data():
    """ADJ Flat Par QWH12X — DMX-Traits aus dem ADJ-Handbuch (QA12X-Serie,
    baugleich, Amber→Weiß). Reihenfolge je Modus exakt laut Handbuch:
    4ch=RGBW · 5ch=RGBW+Dimmer · 7ch=RGBW+Dimmer+Strobe+Makros ·
    8ch=RGBW+Dimmer+Strobe/Speed/Sound+Modus-Wahl+Makros/Programme."""
    return [
        ("4-Kanal RGBW", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
            ("Weiß", "color_w", 0, 255),
        ]),
        ("5-Kanal RGBW + Dimmer", [
            ("Rot",           "color_r",   0, 255),
            ("Grün",          "color_g",   0, 255),
            ("Blau",          "color_b",   0, 255),
            ("Weiß",          "color_w",   0, 255),
            ("Master Dimmer", "intensity", 0, 255),
        ]),
        ("7-Kanal RGBW + Strobe", [
            ("Rot",           "color_r",     0, 255),
            ("Grün",          "color_g",     0, 255),
            ("Blau",          "color_b",     0, 255),
            ("Weiß",          "color_w",     0, 255),
            ("Master Dimmer", "intensity",   0, 255),
            ("Strobe",        "shutter",     0, 0,   _FLATPAR_STROBE),
            ("Farb-Makros",   "color_wheel", 0, 0,   _FLATPAR_MACROS),
        ]),
        ("8-Kanal Voll", [
            ("Rot",                 "color_r",     0, 255),
            ("Grün",                "color_g",     0, 255),
            ("Blau",                "color_b",     0, 255),
            ("Weiß",                "color_w",     0, 255),
            ("Master Dimmer",       "intensity",   0, 255),
            ("Strobe/Speed/Sound",  "shutter",     0, 0,   _FLATPAR_STROBE),
            ("Modus-Wahl",          "macro",       0, 0,   _FLATPAR_MODESEL),
            ("Farb-Makros/Prog.",   "color_wheel", 0, 0,   _FLATPAR_MACROS),
        ]),
    ]


def _add_adj_flatpar(s, mfr):
    """ADJ Flat Par QWH12X (12x5W RGBW) — Layout siehe _flatpar_qwh12x_modes_data()."""
    _add_fixture(s, mfr, "Flat Par QWH12X", "FPQWH12X", "par", 80,
                 _flatpar_qwh12x_modes_data())


# -- ADJ Dotz TPar System (4x 30W RGB COB, Manual Rev. 2/15) -----------------
# Official ADJ layout: 3/5/9/12/18 DMX channels. The 12/18-channel modes
# control the four PAR heads individually; repeated RGB attributes are handled
# by LightOS as multi-head channels (color_r, color_r#1, ...).
_DOTZ_TPAR_LIGHT = [
    (0, 127, "Aus", "closed"),
    (128, 255, "An", "open"),
]
_DOTZ_TPAR_MACROS = [
    (0, 15, "Manuelle RGB-Steuerung", "open"),
    (16, 23, "Rot", "color"),
    (24, 31, "Gruen", "color"),
    (32, 39, "Blau", "color"),
    (40, 47, "Rot + Gruen", "color"),
    (48, 55, "Gruen + Blau", "color"),
    (56, 63, "Rot + Blau", "color"),
    (64, 71, "Rot + Gruen + Blau", "color"),
    (72, 79, "Farbe 1", "color"),
    (80, 87, "Farbe 2", "color"),
    (88, 95, "Farbe 3", "color"),
    (96, 103, "Farbe 4", "color"),
    (104, 111, "Farbe 5", "color"),
    (112, 119, "Farbe 6", "color"),
    (120, 127, "Farbe 7", "color"),
    (128, 135, "Farbe 8", "color"),
    (136, 143, "Color Fade 1", ""),
    (144, 151, "Color Snake", ""),
    (152, 159, "Color Fade 2", ""),
    (160, 167, "Color Change", ""),
    (168, 175, "Color Flow 1", ""),
    (176, 183, "Color Flow 2", ""),
    (184, 191, "Color Flow 3", ""),
    (192, 199, "Color Flow 4", ""),
    (200, 207, "Color Flow 5", ""),
    (208, 215, "Color Flow 6", ""),
    (216, 223, "Color Flow 7", ""),
    (224, 231, "Color Flow 8", ""),
    (232, 239, "Color Flow 9", ""),
    (240, 255, "Sound Active", "sound"),
]
_DOTZ_TPAR_DIM_CURVES = [
    (0, 41, "Standard", ""),
    (42, 84, "Stage", ""),
    (85, 127, "TV", ""),
    (128, 170, "Architectural", ""),
    (171, 213, "Theater", ""),
    (214, 255, "Geraete-Einstellung", ""),
]


def _dotz_tpar_rgb_heads(count):
    channels = []
    for head in range(1, count + 1):
        channels.extend([
            (f"Kopf {head} Rot", "color_r", 0, 255),
            (f"Kopf {head} Gruen", "color_g", 0, 255),
            (f"Kopf {head} Blau", "color_b", 0, 255),
        ])
    return channels


def _dotz_tpar_modes_data():
    """ADJ Dotz TPar System, channel order and ranges per official manual."""
    rgb = _dotz_tpar_rgb_heads(1)
    rgb4 = _dotz_tpar_rgb_heads(4)
    controls = [
        ("Farb-Makros/Programme", "color_wheel", 0, 0, _DOTZ_TPAR_MACROS),
        ("Master Dimmer/Programm-Speed/Sound", "intensity", 0, 255),
        ("Strobe langsam-schnell", "shutter", 0, 0, _SIMPLE_STROBE),
        ("Dimmerkurve", "raw", 0, 0, _DOTZ_TPAR_DIM_CURVES),
        ("Zusatzlicht 1", "raw", 0, 255, _DOTZ_TPAR_LIGHT),
        ("Zusatzlicht 2", "raw", 0, 255, _DOTZ_TPAR_LIGHT),
    ]
    return [
        ("3-Kanal RGB", rgb),
        ("5-Kanal RGB + Zusatzlicht", rgb + [
            ("Zusatzlicht 1", "raw", 0, 255, _DOTZ_TPAR_LIGHT),
            ("Zusatzlicht 2", "raw", 0, 255, _DOTZ_TPAR_LIGHT),
        ]),
        ("9-Kanal Voll", rgb + controls),
        ("12-Kanal 4x RGB", rgb4),
        ("18-Kanal 4x RGB Voll", rgb4 + controls),
    ]


def _add_adj_dotz_tpar(s, mfr):
    """ADJ Dotz TPar System (4x 30W RGB COB), complete five-mode profile.

    FLA-5(b): der 3D-Visualizer waehlt das Modell MODUSABHAENGIG (``_viz_model_for``)
    — schmale Modi (3/5/9ch, 1 Bank) rendern als ``led_bar``, die grossen 4-Bank-Modi
    (12/18ch) als ``par_bar`` (4 einzeln ansteuerbare Koepfe). Das ist gewollt: der
    Fixture-Typ hier ist ``led_bar`` (Default/Fallback), die par_bar-Optik entsteht
    erst aus der gepatchten Modus-Kanalzahl. Kein Bug, nur nicht offensichtlich."""
    _add_fixture(s, mfr, "Dotz TPar System", "DOTZTPAR", "led_bar", 144,
                 _dotz_tpar_modes_data())


# ── FM-5: Generische Multi-Head-Bars (patchbar fuer FM-3/FM-4-3D-Modelle) ─────
# Zwei generische Builtins, damit die neuen 3D-Modelle (par_bar / mover_bar)
# ueberhaupt gepatcht werden koennen — bisher wurden sie nur aus dem Kanal-Layout
# ERKANNT (_viz_model_for), aber es gab kein passendes Profil in der Bibliothek.
# Mehrkopf-Konvention (X-6): wiederholtes Attribut -> N-tes Vorkommen = Kopf N,
# daraus baut der DMX-Pfad color_r#N / pan#N / tilt#N (FM-2). Namen bewusst
# GENERISCH ("LED Moving Bar 4×"), damit Nutzer sie unter "Generic" finden.

def _mover_bar_heads(count):
    """N Mini-Moving-Head-Bloecke (je Pan/Tilt/RGB). Pan zentriert (128),
    Tilt zentriert (128), Farbe aus. Ergibt pan#0..N-1 / tilt#0..N-1 /
    color_r#0..N-1 -> _viz_model_for: >=2 Pan -> 'mover_bar' (FM-4)."""
    channels = []
    for head in range(1, count + 1):
        channels.extend([
            (f"Kopf {head} Pan",  "pan",     128, 128),
            (f"Kopf {head} Tilt", "tilt",    128, 128),
            (f"Kopf {head} Rot",  "color_r", 0,   255),
            (f"Kopf {head} Grün", "color_g", 0,   255),
            (f"Kopf {head} Blau", "color_b", 0,   255),
        ])
    return channels


def _mover_bar_modes_data():
    """Generic 4-Kopf-Moving-Bar: 4×(Pan/Tilt/RGB) + Master-Dimmer + Shutter.
    22-Kanal. Shutter-Default 0 = offen (_SIMPLE_STROBE), damit die Bar bei
    aufgezogenem Dimmer/gesetzter Farbe leuchtet statt im Shutter zu haengen."""
    return [
        ("22-Kanal 4×Move RGB", _mover_bar_heads(4) + [
            ("Master Dimmer",  "intensity", 0, 255),
            ("Shutter/Strobe", "shutter",   0, 0, _SIMPLE_STROBE),
        ]),
    ]


def _add_mover_bar4(s, mfr):
    """Generic LED Moving Bar 4× — 4 einzeln pan/tilt/farbbare Moving-Heads (FM-5)."""
    _add_fixture(s, mfr, "LED Moving Bar 4×", "MOVBAR4", "moving_head", 80,
                 _mover_bar_modes_data())


def _par_bar_heads(count, white=False):
    """N PAR-Segment-Bloecke (je RGB, optional +W). Ergibt color_r#0..N-1 ohne
    Pan/Tilt -> _viz_model_for: keine Bewegung -> 'par_bar' (FM-3)."""
    channels = []
    for head in range(1, count + 1):
        block = [
            (f"Segment {head} Rot",  "color_r", 0, 255),
            (f"Segment {head} Grün", "color_g", 0, 255),
            (f"Segment {head} Blau", "color_b", 0, 255),
        ]
        if white:
            block.append((f"Segment {head} Weiß", "color_w", 0, 255))
        channels.extend(block)
    return channels


def _par_bar_modes_data():
    """Generic 4-Segment-PAR-Bar: 4×RGB (12ch) / 4×RGBW (16ch)."""
    return [
        ("12-Kanal 4×RGB",  _par_bar_heads(4)),
        ("16-Kanal 4×RGBW", _par_bar_heads(4, white=True)),
    ]


def _add_par_bar4(s, mfr):
    """Generic LED PAR Bar 4× — 4 einzeln farbbare PAR-Segmente (FM-5)."""
    _add_fixture(s, mfr, "LED PAR Bar 4×", "PARBAR4", "led_bar", 60,
                 _par_bar_modes_data())


# ── Katalog-Erweiterung Runde 2 (2026-07-17): gaengige Wash-/Matrix-Scheinwerfer +
#    LED-Bars, damit die Bibliothek ueber die Nutzer-Strahler hinaus verbreitete
#    Markengeraete abdeckt. Alle Kanal-Charts gegen Primaer-/Community-Quellen
#    verifiziert (Open Fixture Library / QLC+); NIE aus dem Gedaechtnis geraten.
#    NEUE Builtins -> keine Signatur-Migration noetig (wie MOVBAR4/PARBAR4, FM-5),
#    nur Backfill in ensure_builtins(). Mehrere RGB-Bloecke = N color_r-Banks ->
#    viz_model_for() routet automatisch auf 'par_bar' (Reihe aus N Pixeln).

def _rgb_pixel_channels(count, label):
    """N RGB-Bloecke (color_r/g/b je Segment/Pixel). Ergibt N color_r-Banks ohne
    Pan/Tilt -> viz_model_for(): 'par_bar' (statische Reihe aus N Pixeln, FM-3)."""
    channels = []
    for i in range(1, count + 1):
        channels.extend([
            (f"{label} {i} Rot",  "color_r", 0, 255),
            (f"{label} {i} Grün", "color_g", 0, 255),
            (f"{label} {i} Blau", "color_b", 0, 255),
        ])
    return channels


# -- Cameo FLAT PRO 7 (7x10W RGBWA 5in1 Flat-PAR-Wash) -----------------------
# Chart aus der Open Fixture Library (Cameo Flat Pro Serie, 7/12/18 teilen sich
# das DMX-Protokoll — nur die LED-Zahl unterscheidet sich). Modi 2/3/5/8ch.
# 8ch-Reihenfolge laut OFL: Dimmer, Strobe, R, G, B, W, A, Farb-Makro.
_CAMEO_MACRO = [                         # "Color Macro Advanced" (OFL)
    (0,   4,   "Aus",                    "open"),
    (5,   80,  "15 Farb-Presets",        "color"),
    (81,  150, "Farbsprung (Speed)",     ""),
    (151, 220, "Farb-Fade (Speed)",      ""),
    (221, 255, "Sound-Aktiv",            "sound"),
]
_CAMEO_MACRO_SIMPLE = [                  # "Color Macro Simple" (2ch-Modus, OFL)
    (0, 255, "15 Festfarben", "color"),
]


def _add_cameo_flatpro7(s, mfr):
    """Cameo FLAT PRO 7 (RGBWA Flat-PAR) — Chart: Open Fixture Library."""
    _add_fixture(s, mfr, "FLAT PRO 7", "FLATPRO7", "par", 70, [
        ("3-Kanal RGB", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
        ]),
        ("5-Kanal RGBWA", [
            ("Rot",   "color_r", 0, 255),
            ("Grün",  "color_g", 0, 255),
            ("Blau",  "color_b", 0, 255),
            ("Weiß",  "color_w", 0, 255),
            ("Amber", "color_a", 0, 255),
        ]),
        ("8-Kanal Voll", [
            ("Master Dimmer", "intensity",   0, 255),
            ("Strobe",        "shutter",     0, 0, _SIMPLE_STROBE),
            ("Rot",           "color_r",     0, 255),
            ("Grün",          "color_g",     0, 255),
            ("Blau",          "color_b",     0, 255),
            ("Weiß",          "color_w",     0, 255),
            ("Amber",         "color_a",     0, 255),
            ("Farb-Makro",    "color_wheel", 0, 0, _CAMEO_MACRO),
        ]),
        ("2-Kanal Dimmer+Makro", [
            ("Master Dimmer", "intensity",   0, 255),
            ("Farb-Makro",    "color_wheel", 0, 0, _CAMEO_MACRO_SIMPLE),
        ]),
    ])


# -- ADJ 5PX HEX (5x 6-in-1 RGBWA+UV HEX-PAR) --------------------------------
# Chart aus der QLC+ Fixture-Library (American_DJ/American-DJ-5PX-Hex.qxf).
# Modi 6/7/8/12ch. WICHTIG (Safety): der Strobe-Kanal ist ein echter Shutter —
# DMX 0..31 = "LED OFF" (ShutterClose). Default DARF NICHT 0 sein, sonst haengt
# das Geraet im geschlossenen Shutter (dunkel). Default 40 = "LED ON"-Band.
_HEX_STROBE = [
    (0,   31,  "LED aus",                   "closed"),
    (32,  63,  "LED an",                    "open"),
    (64,  95,  "Strobe langsam → schnell",  "strobe"),
    (96,  127, "LED an",                    "open"),
    (128, 159, "Puls-Strobe",               "strobe"),
    (160, 191, "LED an",                    "open"),
    (192, 223, "Zufalls-Strobe",            "strobe"),
    (224, 255, "LED an",                    "open"),
]
_HEX_PROGRAMS = [                        # QLC+ "Programs" — exakte Bänder aus der .qxf
    (0,   20,  "Aus",                   "open"),
    (21,  40,  "30-Farben-Wechsel",     ""),
    (41,  60,  "6-Farben-Wechsel",      ""),
    (61,  80,  "Farb-Fade",             ""),
    (81,  100, "Sound-Aktiv 30-Farben", "sound"),
    (101, 120, "Sound-Aktiv 6-Farben",  "sound"),
    (121, 140, "Sound-Aktiv 6-Fade",    "sound"),
    (141, 255, "Aus",                   "open"),
]
_HEX_DIMMODE = [                         # QLC+ "Dim Mode" — exakte Bänder aus der .qxf
    (0,   20,  "Standard",       ""),
    (21,  40,  "Bühne",          ""),
    (41,  60,  "TV",             ""),
    (61,  80,  "Architektur",    ""),
    (81,  100, "Theater",        ""),
    (101, 255, "Display-Vorgabe", ""),
]


def _add_adj_5px_hex(s, mfr):
    """ADJ 5PX HEX (RGBWA+UV HEX-PAR) — Chart: QLC+ Fixture-Library.
    Strobe-Kanal 0..31 = LED aus -> Default 40 (offen), Safety-Gate."""
    _add_fixture(s, mfr, "5PX HEX", "ADJ5PXHEX", "par", 60, [
        ("6-Kanal RGBWA+UV", [
            ("Rot",   "color_r",  0, 255),
            ("Grün",  "color_g",  0, 255),
            ("Blau",  "color_b",  0, 255),
            ("Weiß",  "color_w",  0, 255),
            ("Amber", "color_a",  0, 255),
            ("UV",    "color_uv", 0, 255),
        ]),
        ("7-Kanal + Dimmer", [
            ("Rot",           "color_r",   0, 255),
            ("Grün",          "color_g",   0, 255),
            ("Blau",          "color_b",   0, 255),
            ("Weiß",          "color_w",   0, 255),
            ("Amber",         "color_a",   0, 255),
            ("UV",            "color_uv",  0, 255),
            ("Master Dimmer", "intensity", 0, 255),
        ]),
        ("8-Kanal + Strobe", [
            ("Rot",           "color_r",   0,  255),
            ("Grün",          "color_g",   0,  255),
            ("Blau",          "color_b",   0,  255),
            ("Weiß",          "color_w",   0,  255),
            ("Amber",         "color_a",   0,  255),
            ("UV",            "color_uv",  0,  255),
            ("Master Dimmer", "intensity", 0,  255),
            ("Strobe",        "shutter",   40, 40, _HEX_STROBE),
        ]),
        ("12-Kanal Voll", [
            ("Rot",             "color_r",     0,  255),
            ("Grün",            "color_g",     0,  255),
            ("Blau",            "color_b",     0,  255),
            ("Weiß",            "color_w",     0,  255),
            ("Amber",           "color_a",     0,  255),
            ("UV",              "color_uv",    0,  255),
            ("Master Dimmer",   "intensity",   0,  255),
            ("Strobe",          "shutter",     40, 40, _HEX_STROBE),
            ("Farb-Makro",      "color_wheel", 0,  0),
            ("Programme",       "macro",       0,  0,  _HEX_PROGRAMS),
            ("Programm-Speed",  "speed",       0,  0),
            # Dimmer-Kurven-Wahl bewusst als 'raw' (NICHT 'macro'): ein Single-Head-
            # Geraet darf ein Attribut nicht wiederholen, sonst deutet die Mehrkopf-
            # Konvention (attr#N) den 2. „macro"-Kanal als Kopf 1 und er erbt den
            # Programm-Wert des 1. macro-Kanals (ENG-03/07/09-Falle: Auto-Programm
            # wuerde still die Dimmerkurve umschalten). 'raw' → Gruppe „Other", keine
            # Kopf-Kette.
            ("Dimmer-Modus",    "raw",         0,  0,  _HEX_DIMMODE),
        ]),
    ])


# -- Stairville LED Bar 240/8 RGB (8-Segment RGB LED-Bar) --------------------
# Chart aus der Open Fixture Library (stairville/led-bar-240-8). Modi 2/3/5/24ch;
# 24ch = 8 Segmente x RGB -> 8 color_r-Banks -> viz 'par_bar'.
_STAIR_PROGRAM = [
    (0,   7,   "Blackout",        "closed"),
    (8,   63,  "Festfarben",      "color"),
    (64,  231, "Programme",       ""),
    (232, 255, "Sound-Programme", "sound"),
]
_STAIR_SPEED = [
    (0,   231, "Geschwindigkeit langsam → schnell", ""),
    (232, 255, "Sound-Empfindlichkeit",             "sound"),
]
_STAIR_STROBE = [
    (0, 2,   "Offen (kein Strobe)",       "open"),
    (3, 255, "Strobe langsam → schnell",  "strobe"),
]


def _add_stairville_bar2408(s, mfr):
    """Stairville LED Bar 240/8 RGB (8-Segment-Bar) — Chart: Open Fixture Library."""
    _add_fixture(s, mfr, "LED Bar 240/8 RGB", "STAIRB2408", "led_bar", 45, [
        ("2-Kanal Automatik", [
            ("Programm", "macro", 0, 0, _STAIR_PROGRAM),
            ("Speed",    "speed", 0, 0, _STAIR_SPEED),
        ]),
        ("3-Kanal RGB", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
        ]),
        ("5-Kanal RGB+Dimmer", [
            ("Rot",           "color_r",   0, 255),
            ("Grün",          "color_g",   0, 255),
            ("Blau",          "color_b",   0, 255),
            ("Master Dimmer", "intensity", 0, 255),
            ("Strobe",        "shutter",   0, 0, _STAIR_STROBE),
        ]),
        ("24-Kanal 8×RGB", _rgb_pixel_channels(8, "Seg.")),
    ])


# -- Chauvet DJ COLORband PiX (12-Pixel RGB LED-Bar) -------------------------
# Chart aus der Open Fixture Library (chauvet-dj/colorband-pix). 12 RGB-Pixel;
# Modi 3/4/7/36ch; 36ch = 12 Pixel x RGB -> 12 color_r-Banks -> viz 'par_bar'.
_COLORBAND_MACRO = [
    (0,  15,  "Aus",           "open"),
    (16, 255, "Farb-Presets",  "color"),
]
_COLORBAND_PROG = [
    (0,   31,  "Aus",              "open"),
    (32,  63,  "Ramp-up",          ""),
    (64,  95,  "Ramp-down",        ""),
    (96,  127, "Puls",             ""),
    (128, 159, "Farb-Fade",        ""),
    (160, 191, "3-Farben-Sprung",  ""),
    (192, 223, "7-Farben-Sprung",  ""),
    (224, 255, "Sound-Aktiv",      "sound"),
]


def _add_chauvet_colorband_pix(s, mfr):
    """Chauvet DJ COLORband PiX (12-Pixel-Bar) — Chart: Open Fixture Library."""
    _add_fixture(s, mfr, "COLORband PiX", "CBANDPIX", "led_bar", 86, [
        ("3-Kanal RGB", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
        ]),
        ("4-Kanal RGB+Dimmer", [
            ("Rot",           "color_r",   0, 255),
            ("Grün",          "color_g",   0, 255),
            ("Blau",          "color_b",   0, 255),
            ("Master Dimmer", "intensity", 0, 255),
        ]),
        ("7-Kanal Voll", [
            ("Rot",          "color_r",     0, 255),
            ("Grün",         "color_g",     0, 255),
            ("Blau",         "color_b",     0, 255),
            ("Farb-Makro",   "color_wheel", 0, 0, _COLORBAND_MACRO),
            ("Strobe/Speed", "shutter",     0, 0, _SIMPLE_STROBE),
            ("Auto-Programm","macro",       0, 0, _COLORBAND_PROG),
            ("Master Dimmer","intensity",   0, 255),
        ]),
        ("36-Kanal 12×RGB", _rgb_pixel_channels(12, "Pixel")),
    ])


# ── Katalog-Erweiterung Runde 3 (2026-07-18): reale Nutzer-Geraete ────────────
#   (A) Cameo HYDRABEAM 4000 RGBW — 4-Kopf-Moving-Beam-Bar (echtes Moving-Head je
#       Kopf), (B) Varytec Event PAR IP65 4in1 — IP65-Outdoor-RGBW-PAR.
#   Beide Kanal-Charts gegen PRIMAERQUELLE verifiziert (Adam Hall/Cameo bzw.
#   Varytec/Thomann Hersteller-Manual-PDF) + Zweitquelle (QLC+ .qxf bzw. Thomann),
#   NICHT geraten. NEUE Builtins -> keine Signatur-Migration noetig (wie Runde 2),
#   nur _seed + idempotenter ensure_builtins-Backfill. Attribute alle im
#   bestehenden Vokabular (CHANNEL_ATTRS/ATTR_GROUPS) — keine neuen Attribute.

# -- (A) Cameo HYDRABEAM 4000 RGBW (4x 32W RGBW Quad-LED, Beam 2,5°) -----------
# Chart verifiziert gegen offizielles Adam Hall/Cameo CLHB4000RGBW-Manual (DMX-
# Tabelle) UND QLC+ Cameo-HydraBeam-4000.qxf (kanal-/wertebereichsweise 1:1).
# 5 Modi: 6/10/19/32/56 Kanaele. Jeder der 4 Koepfe hat EINZELN Pan 540° / Tilt
# 270° (16-bit, Fine-Kanaele in 10/32/56) + eigene RGBW-LED. Mehrkopf-Konvention:
# wiederholtes Attribut = Kopf N (attr#N).
#   Routing (viz_model_for): NUR der 56-Kanal-Modus hat pro Kopf EIGENE RGBW-
#   Kanaele (>=2 color_r-Banks + >=2 pan) -> 'mover_bar' mit pro-Kopf-Farbe. Die
#   Modi 19/32 (4x pan, aber nur 1 gemeinsame RGBW-/Makro-Bank) fallen bewusst auf
#   den Einzel-'moving_head' (alle Koepfe bewegen sich gemeinsam) statt auf eine
#   Mover-Bar mit dunklen Koepfen (der Payload faerbt Kopf N aus color_r#N, das es
#   dort nicht gibt). 6/10 sind Auto-Show-/Master-Bewegungs-Modi.
# Safety: alle Strobe/Shutter-Kanaele DMX 0..10 = offen (kind 'open'), Default 0
# sicher (Manual verbatim "000-010 no strobe"). Reset-Baender im Default gemieden.
_HYDRA_STROBE = [
    (0,  10,  "Offen (kein Strobe)",       "open"),
    (11, 255, "Strobe langsam → schnell",  "strobe"),
]
# Show-/Auto-Programm (16 Shows + Sound-Modus). Default 0 = keine Bewegung.
_HYDRA_SHOW = [
    (0,   7,   "Keine Bewegung",   "open"),
    (8,   247, "Show 1 → 16",      ""),
    (248, 255, "Sound-Steuerung",  "sound"),
]
# Farb-Makro (Light Control): 0..30 Auto-Farbwechsel, 31..255 Fest-/Kombifarben.
_HYDRA_COLOR = [
    (0,   30,  "Auto-Farbwechsel", ""),
    (31,  45,  "Rot",              "color"),
    (46,  60,  "Grün",             "color"),
    (61,  75,  "Blau",             "color"),
    (76,  90,  "Weiß",             "color"),
    (91,  105, "Rot+Grün",         "color"),
    (106, 120, "Rot+Blau",         "color"),
    (121, 135, "Rot+Weiß",         "color"),
    (136, 150, "Grün+Blau",        "color"),
    (151, 165, "Grün+Weiß",        "color"),
    (166, 180, "Blau+Weiß",        "color"),
    (181, 195, "Rot+Grün+Blau",    "color"),
    (196, 210, "Rot+Grün+Weiß",    "color"),
    (211, 225, "Rot+Blau+Weiß",    "color"),
    (226, 240, "Grün+Blau+Weiß",   "color"),
    (241, 255, "RGBW",             "color"),
]
# Pro-Kopf-Farbwahl (32/56ch): 0..30 = die RGBW-Kanaele des Kopfes steuern die
# Farbe, 31..255 = Farb-Makro (identisch _HYDRA_COLOR ab 31).
_HYDRA_HEAD_COLORSEL = [(0, 30, "RGBW-Kanäle steuern Farbe", "")] + _HYDRA_COLOR[1:]
# Sound/Reset (32ch CH27): Reset-Band 200..209 im Default (0) meiden.
_HYDRA_SOUND_RESET = [
    (0,   199, "Keine Funktion",  "open"),
    (200, 209, "Reset",           "reset"),
    (210, 240, "Keine Funktion",  "open"),
    (241, 255, "Sound-Steuerung", "sound"),
]
# Auto/Sound/Reset pro Kopf (56ch): 0 = keine Funktion, Reset 200..224 meiden.
_HYDRA_HEAD_AUTO = [
    (0,   7,   "Keine Funktion",  "open"),
    (8,   99,  "Show 1 → 4",      ""),
    (100, 122, "Sound-Steuerung", "sound"),
    (123, 199, "Keine Funktion",  "open"),
    (200, 224, "Reset",           "reset"),
    (225, 255, "Keine Funktion",  "open"),
]


def _hydra_head_19(head):
    """19-Kanal-Block eines Kopfes: Pan/Tilt/Dimmer (Farbe global RGBW)."""
    return [
        (f"Kopf {head} Pan",    "pan",       128, 128),
        (f"Kopf {head} Tilt",   "tilt",      128, 128),
        (f"Kopf {head} Dimmer", "intensity", 0,   255),
    ]


def _hydra_head_32(head):
    """32-Kanal-Block eines Kopfes: Pan/PanFine/Tilt/TiltFine/Speed/Farb-Makro
    (16-bit Pan/Tilt; Farbe entweder global RGBW oder pro-Kopf-Makro)."""
    return [
        (f"Kopf {head} Pan",       "pan",         128, 128),
        (f"Kopf {head} Pan fein",  "pan_fine",    0,   0),
        (f"Kopf {head} Tilt",      "tilt",        128, 128),
        (f"Kopf {head} Tilt fein", "tilt_fine",   0,   0),
        (f"Kopf {head} Speed",     "speed",       0,   0),
        (f"Kopf {head} Farbwahl",  "color_wheel", 0,   0, _HYDRA_HEAD_COLORSEL),
    ]


def _hydra_head_full(head):
    """56-Kanal-Block eines Kopfes (14 Kanaele): Pan/PanFine/Tilt/TiltFine/Speed/
    Dimmer/Strobe/Farbwahl/Auto/Sound-Empf./R/G/B/W. Pro-Kopf-RGBW -> dieser Modus
    routet auf 'mover_bar' mit eigener Kopf-Farbe (color_r#N + color_w#N)."""
    return [
        (f"Kopf {head} Pan",        "pan",          128, 128),
        (f"Kopf {head} Pan fein",   "pan_fine",     0,   0),
        (f"Kopf {head} Tilt",       "tilt",         128, 128),
        (f"Kopf {head} Tilt fein",  "tilt_fine",    0,   0),
        (f"Kopf {head} Speed",      "speed",        0,   0),
        (f"Kopf {head} Dimmer",     "intensity",    0,   255),
        (f"Kopf {head} Strobe",     "shutter",      0,   0, _HYDRA_STROBE),
        (f"Kopf {head} Farbwahl",   "color_wheel",  0,   0, _HYDRA_HEAD_COLORSEL),
        (f"Kopf {head} Auto/Sound", "macro",        0,   0, _HYDRA_HEAD_AUTO),
        (f"Kopf {head} Sound-Empf.", "effect_speed", 0,  0),
        (f"Kopf {head} Rot",        "color_r",      0,   255),
        (f"Kopf {head} Grün",       "color_g",      0,   255),
        (f"Kopf {head} Blau",       "color_b",      0,   255),
        (f"Kopf {head} Weiß",       "color_w",      0,   255),
    ]


def _add_cameo_hydrabeam(s, mfr):
    """Cameo HYDRABEAM 4000 RGBW (4-Kopf-Moving-Beam) — Chart: Adam Hall/Cameo
    Manual + QLC+ Cameo-HydraBeam-4000.qxf. Modi 6/10/19/32/56."""
    _add_fixture(s, mfr, "HYDRABEAM 4000 RGBW", "HYDRA4000", "moving_head", 220, [
        ("6-Kanal Kompakt", [
            ("Master Dimmer", "intensity",    0, 255),
            ("Strobe",        "shutter",      0, 0, _HYDRA_STROBE),
            ("Show-Programm", "macro",        0, 0, _HYDRA_SHOW),
            ("Show-Speed",    "speed",        0, 0),
            ("Farb-Makro",    "color_wheel",  0, 0, _HYDRA_COLOR),
            ("Farb-Speed",    "effect_speed", 0, 0),
        ]),
        ("10-Kanal Move", [
            ("Pan",           "pan",          128, 128),
            ("Tilt",          "tilt",         128, 128),
            ("Master Dimmer", "intensity",    0,   255),
            ("Strobe",        "shutter",      0,   0, _HYDRA_STROBE),
            ("Show-Programm", "macro",        0,   0, _HYDRA_SHOW),
            ("Show-Speed",    "speed",        0,   0),
            ("Farb-Makro",    "color_wheel",  0,   0, _HYDRA_COLOR),
            ("Farb-Speed",    "effect_speed", 0,   0),
            ("Pan fein",      "pan_fine",     0,   0),
            ("Tilt fein",     "tilt_fine",    0,   0),
        ]),
        ("19-Kanal 4×Move + RGBW", [
            ("Master Dimmer", "intensity", 0, 255),
            ("Strobe",        "shutter",   0, 0, _HYDRA_STROBE),
            ("Rot",           "color_r",   0, 255),
            ("Grün",          "color_g",   0, 255),
            ("Blau",          "color_b",   0, 255),
            ("Weiß",          "color_w",   0, 255),
        ] + _hydra_head_19(1) + _hydra_head_19(2)
          + _hydra_head_19(3) + _hydra_head_19(4) + [
            ("Head Speed",    "speed",     0, 0),
        ]),
        ("32-Kanal 4×Move + Makro", [
            ("Master Dimmer", "intensity", 0, 255),
            ("Strobe",        "shutter",   0, 0, _HYDRA_STROBE),
        ] + _hydra_head_32(1) + _hydra_head_32(2)
          + _hydra_head_32(3) + _hydra_head_32(4) + [
            ("Sound/Reset",   "macro",        0, 0, _HYDRA_SOUND_RESET),
            ("Sound-Empf.",   "effect_speed", 0, 0),
            ("Master Rot",    "color_r",   0, 255),
            ("Master Grün",   "color_g",   0, 255),
            ("Master Blau",   "color_b",   0, 255),
            ("Master Weiß",   "color_w",   0, 255),
        ]),
        ("56-Kanal Voll (pro Kopf RGBW)",
            _hydra_head_full(1) + _hydra_head_full(2)
          + _hydra_head_full(3) + _hydra_head_full(4)),
    ])


# -- (B) Varytec Event PAR IP65 4in1 14x8W 25° (IP65-Outdoor-RGBW-PAR) ---------
# Chart verifiziert gegen Varytec/Thomann Hersteller-Manual-PDF (EN/DE, Art.-Nr.
# 435626 / WDMX 452127) + Thomann-Produktseite. 3 Modi: 4/7/9 Kanaele.
# Safety: der Strobe/Shutter-Kanal (Ch6 in 7/9ch) ist bei DMX 0..10 = OFFEN
# (Dauerlicht) -> Default 0 sicher (kein Stuck-Dark). Der eigentliche Blackout ist
# der Master-Dimmer (Ch5). Der 4-Kanal-Modus hat WEDER Dimmer NOCH Shutter (reine
# RGBW-Direktintensitaet). Statischer PAR -> viz 'par'.
_VARYTEC_STROBE = [
    (0,  10,  "Offen (kein Strobe)",       "open"),
    (11, 255, "Strobe langsam → schnell",  "strobe"),
]
# 7-Kanal Farbprogramm (Ch7): 0..10 manuell, 11..200 Programme, 201..255 Sound.
_VARYTEC_MACRO7 = [
    (0,   10,  "Ohne Funktion (manuell)",       ""),
    (11,  100, "Farbwechsel (Speed)",           ""),
    (101, 200, "Farbwechsel Cross-Fade (Speed)", ""),
    (201, 255, "Sound-Steuerung",               "sound"),
]
# 9-Kanal Farbmakro (Ch7): feiner aufgeschluesselte Programm-Baender.
_VARYTEC_MACRO9 = [
    (0,   10,  "Ohne Funktion (manuell)",       ""),
    (11,  32,  "7-Farben-Wechsel",              ""),
    (33,  50,  "Farbwechsel Rot/Orange",        ""),
    (51,  68,  "15-Farben-Wechsel",             ""),
    (69,  86,  "4 Farben mit Blackout",         ""),
    (87,  100, "15-Farben-Wechsel",             ""),
    (101, 200, "Farbwechsel Cross-Fade (Speed)", ""),
    (201, 255, "Sound-Steuerung",               "sound"),
]
# 9-Kanal Sound-Empfindlichkeit (Ch9).
_VARYTEC_SOUND = [
    (0,  14,  "Ohne Funktion",                        ""),
    (15, 255, "Sound-Steuerung (Empfindlichkeit)",    "sound"),
]


def _add_varytec_event_par(s, mfr):
    """Varytec Event PAR IP65 4in1 14x8W 25° — Chart: Varytec/Thomann Manual.
    Modi 4/7/9. Strobe 0..10 offen (Safety); Blackout via Master-Dimmer."""
    _add_fixture(s, mfr, "Event PAR IP65 4in1", "EVENTPARIP65", "par", 150, [
        ("4-Kanal RGBW", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
            ("Weiß", "color_w", 0, 255),
        ]),
        ("7-Kanal RGBW+Dimmer", [
            ("Rot",           "color_r",   0, 255),
            ("Grün",          "color_g",   0, 255),
            ("Blau",          "color_b",   0, 255),
            ("Weiß",          "color_w",   0, 255),
            ("Master Dimmer", "intensity", 0, 255),
            ("Strobe",        "shutter",   0, 0, _VARYTEC_STROBE),
            ("Farbprogramm",  "macro",     0, 0, _VARYTEC_MACRO7),
        ]),
        ("9-Kanal Voll", [
            ("Rot",            "color_r",      0, 255),
            ("Grün",           "color_g",      0, 255),
            ("Blau",           "color_b",      0, 255),
            ("Weiß",           "color_w",      0, 255),
            ("Master Dimmer",  "intensity",    0, 255),
            ("Strobe",         "shutter",      0, 0, _VARYTEC_STROBE),
            ("Farbmakro",      "macro",        0, 0, _VARYTEC_MACRO9),
            ("Programm-Speed", "speed",        0, 0),
            ("Sound-Empf.",    "effect_speed", 0, 0, _VARYTEC_SOUND),
        ]),
    ])


# ── Katalog-Erweiterung Runde 4 (2026-07-19): namhafte reale Profi-Geraete ────
# (FM-15 / David-Wunsch "reale Fixtures aus dem Netz laden"). Drei Flaggschiffe,
# jeder Kanal-Chart gegen die QLC+-Primaerquelle (.qxf) UND einen unabhaengigen
# Zweitquellen-Gegencheck (Hersteller-DMX-Protokoll / OFL / Rental-Sheet)
# verifiziert — NICHT geraten:
#   (A) Martin Atomic 3000 DMX — Xenon-Strobe/Blinder (fixture_type 'strobe';
#       fuellt die letzte grosse Luecke "kein Strobe/Blinder"-Builtin).
#   (B) Robe Pointe            — Beam/Spot-Hybrid Moving Head (16-Kanal-Modus).
#   (C) Martin MAC Aura        — RGBW-LED-Wash Moving Head (Standard 14ch).
# Alle routen ueber viz_model_for auf BESTEHENDE 3D-Modelle (buildStrobe /
# buildMovingHead) + 2D-Icons — kein neues Modell noetig (Reuse). NEUE Builtins
# -> nur _seed + idempotenter ensure_builtins-Backfill, KEINE Signatur-Migration.
# Zwei NEUE Attribute (attr_groups + fixture_editor.CHANNEL_ATTRS, exact-match):
#   'duration' (Effect-Gruppe, Atomic Blitzdauer) + 'gobo_wheel2' (Gobo-Gruppe,
#   Robe 2. Gobo-Rad) — sonst dedupliziert der Programmer wiederholte Attribute
#   zu EINEM Regler (EURON10-Falle). 'effect_speed'/'fan' sind bereits klassifiziert.

# -- (A) Martin Atomic 3000 DMX (Xenon-Strobe / Blinder) ----------------------
# Chart: QLC+ Martin-Atomic-3000.qxf + Martin "Atomic 3000 DMX Protocol V1" +
# OFL + Rental-Sheet (3 unabhaengige Quellen, exakt gleich). NATIVE Modi NUR
# 1/3/4 Kanal — Farbe/Luefter gehoeren zum SEPARATEN "Atomic Colors"-Zubehoer
# (kein Kanal des Strobes selbst) und sind darum bewusst NICHT enthalten.
# Safety: Xenon-Flashtube ohne mech. Shutter -> DMX 0 = Blackout in ALLEN Modi
# (Simple + Intensity Default 0 = kein Blitz beim Patchen). 4ch nur mit Mode-
# DIP #4 an (sonst = 3ch). Effekt-Edges laut Manual p.24 exakt (verifiziert).
_ATOMIC_SIMPLE = [
    (0,   5,   "Blackout",                    "closed"),
    (6,   249, "Blitzrate langsam → schnell", "strobe"),
    (250, 255, "Blinder (Dauerlicht)",        "open"),
]
_ATOMIC_RATE = [
    (0,   5,   "Kein Blitz / Einzelblitz",    ""),
    (6,   255, "0,5 → 25 Hz",                 "strobe"),
]
_ATOMIC_EFFECTS = [
    (0,   5,   "Kein Effekt",   ""),
    (6,   42,  "Ramp up",       ""),
    (43,  85,  "Ramp down",     ""),
    (86,  128, "Ramp up/down",  ""),
    (129, 171, "Zufall",        ""),
    (172, 214, "Lightning",     ""),
    (215, 255, "Spikes",        ""),
]


def _add_martin_atomic3000(s, mfr):
    """Martin Atomic 3000 DMX — Xenon-Strobe/Blinder. fixture_type='strobe' ->
    buildStrobe im 3D. Native Modi NUR 1/3/4 Kanal (Farbe/Luefter = separates
    'Atomic Colors'-Zubehoer). Safety: DMX 0 = Blackout in allen Modi -> Default 0
    = kein Blitz beim Patchen. 'duration' (Blitzdauer) = neues Attribut."""
    _add_fixture(s, mfr, "Atomic 3000 DMX", "ATOMIC3000", "strobe", 1000, [
        ("1-Kanal", [
            ("Blitz (Rate/Blinder)", "shutter", 0, 0, _ATOMIC_SIMPLE),
        ]),
        ("3-Kanal", [
            ("Intensität", "intensity", 0, 255),
            ("Blitzdauer", "duration",  0, 0),
            ("Blitzrate",  "strobe",    0, 0, _ATOMIC_RATE),
        ]),
        ("4-Kanal (+ Effekte)", [
            ("Intensität", "intensity", 0, 255),
            ("Blitzdauer", "duration",  0, 0),
            ("Blitzrate",  "strobe",    0, 0, _ATOMIC_RATE),
            ("Effekte",    "macro",     0, 0, _ATOMIC_EFFECTS),
        ]),
    ])


# -- (B) Robe Pointe (Beam/Spot-Hybrid Moving Head, 16-Kanal) -----------------
# Chart: QLC+ Robe/Robe-Pointe.qxf (16ch = Robe-Modus 2 "Reduced") + offizielles
# Robe-DMX-Protokoll (v1.3/v1.4) — Kanalreihenfolge + Werte verifiziert. Drei
# SEPARATE Rad-Kanaele (Farbrad + statisches + rotierendes Gobo-Rad) und zwei
# Speed-Kanaele (P/T-Speed + Effekt-Speed) -> bewusst DISTINKTE Attribute, sonst
# dedupliziert der Programmer sie zu EINEM Regler. Shutter 0-31 = zu (Lampe 230W)
# -> Default 40 = offen (32-63, volle Lampe); dunkel via Dimmer 0. Alle 16 distinkt.
_POINTE_COLOUR = [
    (0,   0,   "Weiß / Offen",                       "open"),
    (1,   64,  "Vollfarben (Rot/Blau/Gelb/Grün/…)",  "color"),
    (65,  127, "Split-Farben + CTO/UV",              "color"),
    (128, 189, "Vollfarben (indexiert)",             "color"),
    (190, 215, "Regenbogen vorwärts",                "rotate"),
    (216, 217, "Keine Rotation",                     "open"),
    (218, 243, "Regenbogen rückwärts",               "rotate"),
    (244, 249, "Audio-Steuerung",                    "sound"),
    (250, 255, "Zufallsfarbe",                       "rotate"),
]
_POINTE_STATIC_GOBO = [
    (0,   3,   "Offen",                     "open"),
    (4,   63,  "Statische Gobos 1–10",      "gobo"),
    (64,  87,  "Beam-Reducer 1–4",          "gobo"),
    (88,  167, "Gobo-Shake 1–10",           "shake"),
    (168, 199, "Beam-Reducer 1–4",          "gobo"),
    (200, 201, "Offen",                     "open"),
    (202, 243, "Rad-Rotation vor/zurück",   "rotate"),
    (244, 255, "Zufall / Auto (Audio)",     "rotate"),
]
_POINTE_ROT_GOBO = [
    (0,   4,   "Offen",                     "open"),
    (5,   59,  "Rotier-Gobos 1–9",          "gobo"),
    (60,  199, "Gobo-Shake (indexiert)",    "shake"),
    (200, 201, "Offen",                     "open"),
    (202, 243, "Rad-Rotation vor/zurück",   "rotate"),
    (244, 255, "Zufall / Auto (Audio)",     "rotate"),
]
_POINTE_PRISM = [
    (0,   19,  "Kein Prisma",               "open"),
    (20,  75,  "6-fach Prisma (Index/Rot)", "prism"),
    (76,  127, "8-fach Prisma (Index/Rot)", "prism"),
    (128, 255, "Prisma-Makros 1–16",        "prism"),
]
_POINTE_SPECIAL = [
    (0,   19,  "Keine Funktion / DMX-Eingang", ""),
    (20,  24,  "Eco-Modus (230W)",             ""),
    (25,  29,  "Standard-Modus (280W)",        ""),
    (50,  129, "Bewegungs-/Blackout-Modi",     ""),
    (130, 139, "Lampe an",                     ""),
    (140, 209, "Reset-Funktionen",             "reset"),
    (230, 239, "Lampe AUS",                    ""),
]
_POINTE_SHUTTER = [
    (0,   31,  "Geschlossen (Lampe 230W)",  "closed"),
    (32,  63,  "Offen (volle Lampe)",       "open"),
    (64,  95,  "Strobe langsam → schnell",  "strobe"),
    (96,  127, "Offen",                     "open"),
    (128, 159, "Puls-Strobe (auf/zu)",      "strobe"),
    (160, 191, "Offen",                     "open"),
    (192, 223, "Zufalls-Strobe",            "strobe"),
    (224, 255, "Offen, volle Lampe",        "open"),
]


def _add_robe_pointe(s, mfr):
    """Robe Pointe — Beam/Spot-Hybrid Moving Head (16-Kanal-Modus). fixture_type=
    'moving_head' -> buildMovingHead. Zwei Gobo-Raeder (gobo_wheel + gobo_wheel2)
    und zwei Speed-Kanaele (speed + effect_speed) DISTINKT gemappt. Shutter-Default
    40 = offen (0-31 = Lampe reduziert/zu). Alle 16 Attribute verschieden."""
    _add_fixture(s, mfr, "Pointe (Beam/Spot 16ch)", "POINTE", "moving_head", 470, [
        ("16-Kanal", [
            ("Pan",             "pan",            128, 128),
            ("Tilt",            "tilt",           128, 128),
            ("P/T-Speed",       "speed",          0,   0),
            ("Spezialfunktion", "macro",          0,   0, _POINTE_SPECIAL),
            ("Farbrad",         "color_wheel",    0,   0, _POINTE_COLOUR),
            ("Effekt-Speed",    "effect_speed",   0,   0),
            ("Statisches Gobo", "gobo_wheel",     0,   0, _POINTE_STATIC_GOBO),
            ("Rotier-Gobo",     "gobo_wheel2",    0,   0, _POINTE_ROT_GOBO),
            ("Gobo-Rotation",   "gobo_rotation",  0,   0),
            ("Prisma",          "prism",          0,   0, _POINTE_PRISM),
            ("Prisma-Rotation", "prism_rotation", 0,   0),
            ("Frost",           "frost",          0,   0),
            ("Zoom",            "zoom",           128, 128),
            ("Fokus",           "focus",          128, 128),
            ("Shutter/Strobe",  "shutter",        40,  40, _POINTE_SHUTTER),
            ("Dimmer",          "intensity",      0,   255),
        ]),
    ])


# -- (B2) Robe MegaPointe (FM-15) — Beam/Spot/Wash-Hybrid, Standard 16-bit 39ch -
# Chart DOPPELT verifiziert: offizielles Robe-DMX-Protokoll v1.5 + Blizzard-Lighting-
# Fixture-Library (.fix, Brand Robe, 2017) — kanal-fuer-kanal deckungsgleich
# (Mode1 39ch / Mode2 34ch). QLC+ UND OFL enthalten die MegaPointe NICHT (nur die
# aeltere, andere Pointe) -> Robe-Protokoll + unabhaengige Blizzard-Lib als Doppel-
# quelle. fixture_type 'moving_head' -> buildMovingHead. Single-Head: 0 color_r ->
# kein is_spider_fixture, 1 pan / 1 tilt -> kein Mehrkopf; Farbe ueber echtes CMY
# (cmy_c/m/y, Ch7-9) + Farbrad (Ch10). NUR der volle 39ch-Standard-16bit-Modus als
# Builtin; der reduzierte 34ch-8bit-Modus (ohne die 5 Fine-Kanaele) ist eine
# triviale spaetere Ergaenzung. **KEINE Iris** (die MegaPointe hat keinen Iris-Kanal
# — Beam-Verkleinerung via Zoom + Beam-Reducer im statischen Gobo-Rad). Viele
# Spezial-/Fine-Kanaele OHNE kanonisches Attribut -> 'raw' (etablierte Konvention,
# vgl. L2600-Fines): Virtuelles Farbrad, Effektrad, Pattern, Beam-Shaper, Hotspot,
# 2. Prisma, alle Fine-Kanaele. Safety-Defaults: Shutter 32 = offen (0-31 zu; dunkel
# via Dimmer 0), Dimmer 0, Power/Special 0 = keine Funktion (kein versehentl. Reset/
# Lampe-aus), Rotationen 0 = keine Rotation.
_MEGAPNT_POWER = [
    (0,   9,   "Keine Funktion",           ""),
    (80,  89,  "Autofokus an/aus",         ""),
    (130, 139, "Lampe an",                 ""),
    (140, 199, "Reset-Funktionen",         "reset"),
    (200, 209, "Total-Reset",              "reset"),
    (230, 239, "Lampe AUS",                ""),
    (240, 255, "RoboSpot-Modus",           ""),
]
_MEGAPNT_COLOUR = [
    (0,   0,   "Offen / Weiß",             "open"),
    (1,   81,  "Vollfarben (indexiert)",   "color"),
    (82,  110, "CTO 2700K → 3200K",        "color"),
    (111, 129, "Weiß / UV",                "color"),
    (190, 215, "Regenbogen vorwärts",      "rotate"),
    (216, 217, "Keine Rotation",           "open"),
    (218, 243, "Regenbogen rückwärts",     "rotate"),
    (250, 255, "Auto-Zufallsfarbe",        "rotate"),
]
_MEGAPNT_STATIC_GOBO = [
    (0,   3,   "Offen",                    "open"),
    (4,   63,  "Statische Gobos 1–10",     "gobo"),
    (64,  87,  "Beam-Reducer 1–4",         "gobo"),
    (88,  199, "Gobo-Shake",               "shake"),
    (200, 201, "Offen",                    "open"),
    (202, 243, "Rad-Rotation vor/zurück",  "rotate"),
    (250, 255, "Auto (Audio)",             "rotate"),
]
_MEGAPNT_ROT_GOBO = [
    (0,   0,   "Offen",                    "open"),
    (5,   31,  "Rotier-Gobos 1–9 (Index)", "gobo"),
    (32,  59,  "Rotier-Gobos 1–9 (rot.)",  "gobo"),
    (200, 201, "Offen",                    "open"),
    (202, 243, "Rad-Rotation vor/zurück",  "rotate"),
]
_MEGAPNT_PRISM = [
    (0,   3,   "Kein Prisma",              "open"),
    (4,   15,  "Prisma 1–3 (Index)",       "prism"),
    (16,  27,  "Prisma 1–3 (rotierend)",   "prism"),
]
_MEGAPNT_ANIM = [
    (0,   19,  "Keine Funktion",           ""),
    (20,  127, "Effektrad indexiert",      ""),
    (128, 255, "Effektrad Ramping",        ""),
]
_MEGAPNT_FROST = [
    (0,   0,   "Offen (kein Frost)",       "open"),
    (1,   86,  "Light Frost",              "frost"),
    (87,  172, "Medium Frost",             "frost"),
    (173, 255, "Combined Frost",           "frost"),
]
_MEGAPNT_SHUTTER = [
    (0,   31,  "Geschlossen",              "closed"),
    (32,  63,  "Offen",                    "open"),
    (64,  95,  "Strobe langsam → schnell", "strobe"),
    (96,  127, "Offen",                    "open"),
    (128, 159, "Puls-Strobe",              "strobe"),
    (160, 191, "Offen",                    "open"),
    (192, 223, "Zufalls-Strobe",           "strobe"),
    (224, 255, "Offen, volle Lampe",       "open"),
]


def _add_robe_megapointe(s, mfr):
    """Robe MegaPointe — Beam/Spot/Wash-Hybrid Moving Head (Standard 16-bit, 39ch).
    fixture_type 'moving_head' -> buildMovingHead. Single-Head (0 color_r, 1 pan/
    1 tilt). Farbe: echtes CMY (cmy_c/m/y) + Farbrad + (virtuelles Farbrad -> raw).
    KEINE Iris. Spezial-/Fine-Kanaele ohne kanonisches Attribut -> 'raw'. Safety:
    Shutter 32 = offen, Dimmer 0, Power 0 = keine Funktion. Chart doppelt verifiziert
    (Robe-Protokoll v1.5 + Blizzard-Lib)."""
    _add_fixture(s, mfr, "MegaPointe (Beam/Spot 39ch)", "MEGAPNT", "moving_head", 470, [
        ("39-Kanal (Standard 16-bit)", [
            ("Pan",                  "pan",            128, 128),
            ("Pan Fein",             "pan_fine",       0,   0),
            ("Tilt",                 "tilt",           128, 128),
            ("Tilt Fein",            "tilt_fine",      0,   0),
            ("P/T-Speed",            "speed",          0,   0),
            ("Power/Spezialfunkt.",  "macro",          0,   0, _MEGAPNT_POWER),
            ("Cyan",                 "cmy_c",          0,   0),
            ("Magenta",              "cmy_m",          0,   0),
            ("Gelb",                 "cmy_y",          0,   0),
            ("Farbrad",              "color_wheel",    0,   0, _MEGAPNT_COLOUR),
            ("Farbrad Fein",         "raw",            0,   0),
            ("Virtuelles Farbrad",   "raw",            0,   0),
            ("Effekt-Speed (CMY)",   "effect_speed",   0,   0),
            ("CMY/Farbrad-Zeit",     "raw",            0,   0),
            ("Effekt-Zeit",          "raw",            0,   0),
            ("Effektrad-Position",   "animation",      0,   0, _MEGAPNT_ANIM),
            ("Effektrad-Rotation",   "raw",            0,   0),
            ("Effektrad-Animation",  "raw",            0,   0),
            ("Statisches Gobo",      "gobo_wheel",     0,   0, _MEGAPNT_STATIC_GOBO),
            ("Rotier-Gobo",          "gobo_wheel2",    0,   0, _MEGAPNT_ROT_GOBO),
            ("Gobo-Rotation",        "gobo_rotation",  0,   0),
            ("Gobo-Rotation Fein",   "raw",            0,   0),
            ("Prisma 1",             "prism",          0,   0, _MEGAPNT_PRISM),
            ("Prisma-1-Rotation",    "prism_rotation", 0,   0),
            ("Prisma 2",             "raw",            0,   0),
            ("Prisma-2-Rotation",    "raw",            0,   0),
            ("Pattern-Wahl",         "raw",            0,   0),
            ("Pattern-Rotation",     "raw",            0,   0),
            ("Beam-Shaper-Wahl",     "raw",            0,   0),
            ("Beam-Shaper-Rotation", "raw",            0,   0),
            ("Frost",                "frost",          0,   0, _MEGAPNT_FROST),
            ("Zoom",                 "zoom",           128, 128),
            ("Zoom Fein",            "raw",            0,   0),
            ("Fokus",                "focus",          128, 128),
            ("Fokus Fein",           "raw",            0,   0),
            ("Hotspot",              "raw",            0,   0),
            ("Shutter/Strobe",       "shutter",        32,  32, _MEGAPNT_SHUTTER),
            ("Dimmer",               "intensity",      0,   255),
            ("Dimmer Fein",          "raw",            0,   0),
        ]),
    ])


# -- Clay Paky Mythos (Beam/Spot-Hybrid, Standard 30-Kanal) -------------------
# Chart DOPPELT verifiziert: Clay-Paky-Handbuch „MYTHOS C61391" (Kanaltabelle
# Standard/Vector + Wertebereiche je Kanal) UND die QLC+-Definition
# `Clay_Paky/Clay-Paky-Mythos.qxf` — beide Quellen stimmen Kanal fuer Kanal
# ueberein (30/30, maschinell gegenuebergestellt).
#
# ★ Was das Geraet von den bestehenden Hybriden unterscheidet: DREI getrennte
#   Farbraeder (COLOUR 1/2/3) zusaetzlich zu CMY. Die Library kannte bisher nur
#   je EIN Farbrad pro Geraet. Kanonisch bekommt das erste `color_wheel` (dort
#   liegen die Weiss-/CTO-Filter, also die „Farb"-Entscheidung, die Programmer
#   und Visualizer lesen); Rad 2 und 3 sind zusaetzliche Filterebenen und laufen
#   als `raw` — sie als zweites `color_wheel` zu fuehren waere eine stille
#   Zweitquelle fuer „welche Farbe hat das Geraet".
#
# ★ KEINE Iris — das Geraet hat physisch keine (Handbuch-Kanaltabelle
#   vollstaendig geprueft). Damit bleibt `iris` weiterhin das einzige
#   Feature-Attribut des Vokabulars ohne Builtin; das gehoert in ein eigenes
#   Item statt in einen erfundenen Kanal.
#
# Nur der 30ch-Standard-Modus. Der Vector-Modus (34ch) ergaenzt vier reine
# ZEIT-Kanaele (Pan-Tilt/Colour/Beam/Gobo Time) — die steuern kein Licht,
# sondern die Ueberblendzeit im Geraet; als Builtin waeren sie vier Regler ohne
# sichtbare Wirkung.
_MYTHOS_COLOUR1 = [
    (0,   0,   "Offen",                     "open"),
    (28,  49,  "Offen + Soft Filter",       "color"),
    (50,  79,  "Soft Filter",               "color"),
    (80,  99,  "Soft + Lavendel",           "color"),
    (100, 128, "Lavendel",                  "color"),
    (129, 149, "Lavendel + CTO 3200K",      "color"),
    (150, 180, "CTO 3200K",                 "color"),
    (181, 203, "CTO 3200K + CTO 2500K",     "color"),
    (204, 234, "CTO 2500K",                 "color"),
    (235, 254, "CTO 2500K + Blue Wood",     "color"),
    (255, 255, "Blue Wood (UV-Filter)",     "color"),
]
_MYTHOS_COLOUR2 = [
    (0,   0,   "Offen",                     "open"),
    (28,  49,  "Offen + Dunkelgrün",        "color"),
    (50,  74,  "Dunkelgrün",                "color"),
    (75,  99,  "Dunkelgrün + CTB",          "color"),
    (100, 128, "CTB",                       "color"),
    (129, 149, "CTB + Dunkelblau",          "color"),
    (150, 177, "Dunkelblau",                "color"),
    (178, 199, "Dunkelblau + H.M.Grün",     "color"),
    (200, 234, "H.M.Grün",                  "color"),
    (235, 254, "H.M.Grün + Dunkelrot",      "color"),
    (255, 255, "Dunkelrot",                 "color"),
]
_MYTHOS_COLOUR3 = [
    (0,   0,   "Offen",                     "open"),
    (28,  49,  "Offen + Hellgrün",          "color"),
    (50,  76,  "Hellgrün",                  "color"),
    (77,  99,  "Hellgrün + Pink",           "color"),
    (100, 128, "Pink",                      "color"),
    (129, 149, "Pink + Aquamarin",          "color"),
    (150, 180, "Aquamarin",                 "color"),
    (181, 199, "Aquamarin + Dunkelorange",  "color"),
    (200, 230, "Dunkelorange",              "color"),
    (231, 254, "Dunkelorange + Hellorange", "color"),
    (255, 255, "Hellorange",                "color"),
]
# „STOPPER / STROBE": Licht AUS liegt bei 0-3, offen bei 104-107 / 208-212 /
# 252-255. Der Default 104 ist bewusst das ERSTE offene Band (Hausregel: offener
# Shutter, Helligkeit macht der Dimmer).
_MYTHOS_SHUTTER = [
    (0,   3,   "Licht AUS",                     "closed"),
    (4,   103, "Strobe langsam → schnell",      "strobe"),
    (104, 107, "Licht AN",                      "open"),
    (108, 207, "Puls langsam → schnell",        "strobe"),
    (208, 212, "Licht AN",                      "open"),
    (213, 225, "Zufalls-Strobe langsam",        "strobe"),
    (226, 238, "Zufalls-Strobe mittel",         "strobe"),
    (239, 251, "Zufalls-Strobe schnell",        "strobe"),
    (252, 255, "Licht AN",                      "open"),
]
_MYTHOS_STATIC_GOBO = [
    (0,   3,   "Offen",                     "open"),
    (4,   65,  "Statische Gobos 1–17",      "gobo"),
    (66,  255, "Weitere Gobos / Shake",     "gobo"),
]
_MYTHOS_PRISM = [
    (0,   10,  "Kein Prisma",               "open"),
    (11,  132, "Prisma 1 im Strahl",        "prism"),
    (133, 255, "Prisma 2 im Strahl",        "prism"),
]
_MYTHOS_BEAM_MODE = [
    (0,   127, "Zoom / Autofokus",          ""),
    (128, 255, "Beam-Modus (Zoom aus)",     ""),
]
_MYTHOS_FUNCTION = [
    (0,   11,  "Keine Funktion",            ""),
    (12,  24,  "Pan/Tilt schnell",          ""),
    (25,  37,  "Pan/Tilt normal",           ""),
    (38,  50,  "Dimmerkurve konventionell", ""),
    (51,  62,  "Dimmerkurve linear",        ""),
    (63,  75,  "CMY voller Bereich",        ""),
    (76,  87,  "CMY begrenzt",              ""),
    (88,  101, "CMY-Shortcut AN",           ""),
    (102, 114, "CMY-Shortcut AUS",          ""),
    (115, 255, "Keine Funktion",            ""),
]
_MYTHOS_RESET = [
    (0,   25,  "Keine Funktion",            ""),
    (26,  76,  "Zoom-Reset",                "reset"),
    (77,  127, "Pan/Tilt-Reset",            "reset"),
    (128, 255, "Kompletter Reset",          "reset"),
]
_MYTHOS_LAMP = [
    (0,   25,  "Keine Funktion",            ""),
    (26,  100, "Lampe AUS",                 ""),
    (101, 255, "Lampe AN",                  ""),
]
_MYTHOS_MACRO = [
    (0,   7,   "Makro AUS",                 ""),
    (8,   11,  "Standby",                   ""),
    (12,  15,  "Standby schwarz",           ""),
    (16,  45,  "Zoom IN weich",             ""),
    (46,  75,  "Zoom OUT weich",            ""),
    (76,  105, "Zoom IN/OUT",               ""),
    (106, 135, "Standby schwarz 1",         ""),
    (136, 165, "Zoom IN weich zufällig",    ""),
    (166, 195, "Zoom OUT weich zufällig",   ""),
    (196, 225, "Zoom IN/OUT zufällig",      ""),
    (226, 255, "Standby schwarz 2",         ""),
]


def _add_claypaky_mythos(s, mfr):
    """Clay Paky Mythos — Beam/Spot-Hybrid Moving Head (Standard, 30ch).

    fixture_type 'moving_head' -> buildMovingHead. Single-Head (kein color_r,
    1 Pan / 1 Tilt). Safety-Defaults: Dimmer 0, Shutter 104 = offenes Band,
    Funktion/Reset/Lampe je 0 = keine Funktion (0 schaltet die Lampe NICHT aus —
    „Lampe AUS" beginnt erst bei 26). Fine-Kanaele und die beiden zusaetzlichen
    Farbraeder -> 'raw'.
    """
    _add_fixture(s, mfr, "Mythos (Beam/Spot 30ch)", "MYTHOS", "moving_head", 470, [
        ("30-Kanal (Standard)", [
            ("Cyan",                 "cmy_c",          0,   0),
            ("Magenta",              "cmy_m",          0,   0),
            ("Gelb",                 "cmy_y",          0,   0),
            ("Farbrad 1",            "color_wheel",    0,   0, _MYTHOS_COLOUR1),
            ("Farbrad 2",            "raw",            0,   0, _MYTHOS_COLOUR2),
            ("Farbrad 3",            "raw",            0,   0, _MYTHOS_COLOUR3),
            ("Shutter/Strobe",       "shutter",        104, 104, _MYTHOS_SHUTTER),
            ("Dimmer",               "intensity",      0,   255),
            ("Dimmer Fein",          "raw",            0,   0),
            ("Statisches Gobo",      "gobo_wheel",     0,   0, _MYTHOS_STATIC_GOBO),
            ("Effektrad-Einschub",   "animation",      0,   0),
            ("Effektrad-Rotation",   "raw",            0,   0),
            ("Rotier-Gobo",          "gobo_wheel2",    0,   0),
            ("Gobo-Rotation",        "gobo_rotation",  0,   0),
            ("Gobo-Rotation Fein",   "raw",            0,   0),
            ("Prisma",               "prism",          0,   0, _MYTHOS_PRISM),
            ("Prisma-Rotation",      "prism_rotation", 0,   0),
            ("Frost",                "frost",          0,   0),
            ("Zoom",                 "zoom",           128, 128),
            ("Fokus",                "focus",          128, 128),
            ("Fokus Fein",           "raw",            0,   0),
            ("Beam-Modus",           "macro",          0,   0, _MYTHOS_BEAM_MODE),
            ("Pan",                  "pan",            128, 128),
            ("Pan Fein",             "pan_fine",       0,   0),
            ("Tilt",                 "tilt",           128, 128),
            ("Tilt Fein",            "tilt_fine",      0,   0),
            ("Funktion",             "raw",            0,   0, _MYTHOS_FUNCTION),
            ("Reset",                "reset",          0,   0, _MYTHOS_RESET),
            ("Lampensteuerung",      "lamp",           0,   0, _MYTHOS_LAMP),
            ("Makro-Effekte",        "raw",            0,   0, _MYTHOS_MACRO),
        ]),
    ])


# -- (C) Martin MAC Aura (RGBW-LED-Wash Moving Head, Standard 14-Kanal) --------
# Chart: QLC+ Martin-MAC-Aura.qxf (Standard-Modus) + offizielles Martin-Manual
# (Gegencheck: identisch, Werksdefault Shutter 22 = offen). NUR der Standard-14ch-
# Modus als Builtin -> genau EINE RGBW-Bank -> Single-'moving_head'. Der Extended-
# 25ch-Modus hat eine ZWEITE Aura-RGB-Bank -> wuerde ueber is_spider_fixture (>=2
# color_r-Banks) faelschlich als Spider gerendert; darum bewusst weggelassen.
# Farbrad + RGBW koexistieren (wie ADJ FlatPar): color_wheel-Default 0 = "offen,
# RGBW-Mischung aktiv". CTC (Farbtemperatur) -> 'raw' (Konvention wie QXF-CTO/Fine).
_AURA_SHUTTER = [
    (0,   19,  "Geschlossen",         "closed"),
    (20,  24,  "Offen",               "open"),
    (25,  255, "Strobe/Puls-Effekte", "strobe"),
]
_AURA_CONTROL = [
    (0,   9,   "Keine Funktion",          ""),
    (10,  14,  "Reset",                   "reset"),
    (40,  54,  "Pan/Tilt-Speed-Modus",    ""),
    (60,  74,  "Lüfter-Modus",            ""),
    (90,  104, "Farbkalibrierung an/aus", ""),
    (110, 124, "Dimmkurve",               ""),
    (250, 255, "Display beleuchten",      ""),
]
_AURA_COLOUR = [
    (0,   9,   "Offen (RGBW-Mischung aktiv)", "open"),
    (10,  174, "Farb-Presets (LEE-Gele)",     "color"),
    (175, 179, "Offen",                       "open"),
    (180, 229, "Farbrad-Rotation CW/CCW",     "rotate"),
    (230, 234, "Offen",                       "open"),
    (235, 249, "Zufallsfarbe",                "rotate"),
    (250, 255, "Offen",                       "open"),
]


# -- (B4) Martin MAC 700 Profile (FM-15) — CMY-Spot mit MOTORISIERTER IRIS ----
# Chart DOPPELT verifiziert und maschinell gegenuebergestellt: Martin-Handbuch
# "MAC 700 Profile" (DMX-Protokoll-Anhang, 16-bit Basic) + QLC+
# Martin/Martin-MAC-700-Profile.qxf (Mode "16-bit Basic") — beide nennen
# dieselben 23 Kanaele in derselben Reihenfolge, 23/23.
#
# ★ Warum GERADE dieses Geraet: `iris` war das letzte Attribut aus der
#   FM-15-Liste, das KEIN Builtin benutzte (ueber alle Builtins ausgezaehlt,
#   0 Nennungen) — der Regler existierte im Programmer, konnte aber an keinem
#   eingebauten Geraet etwas bewirken. Der MAC 700 Profile hat laut Datenblatt
#   eine "Motorized iris" und traegt sie auf Kanal 15 (Basic).
# ★ Bewusst OHNE Framing-Shutter-Geraet: das braeuchte neues Vokabular
#   (4 Blenden x Position/Winkel) und gehoert damit in eine eigene Runde.
#
# Gewaehlt ist der 16-bit-BASIC-Modus (23ch). Der Extended-Modus (31ch) fuegt
# ausschliesslich Fine-Kanaele hinzu — als Builtin waeren das acht weitere
# 'raw'-Regler ohne eigene Wirkung.
_MAC700_SHUTTER = [
    (0,   19,  "Geschlossen (Lampe 400 W)",      "closed"),
    (20,  49,  "Offen",                          "open"),
    (50,  72,  "Strobe schnell → langsam",       "strobe"),
    (73,  79,  "Offen",                          "open"),
    (80,  99,  "Oeffnungs-Puls schnell → langsam", "strobe"),
    (100, 119, "Schliess-Puls schnell → langsam", "strobe"),
    (120, 127, "Offen",                          "open"),
    (128, 147, "Zufalls-Strobe schnell",         "strobe"),
    (148, 167, "Zufalls-Strobe mittel",          "strobe"),
    (168, 187, "Zufalls-Strobe langsam",         "strobe"),
    (188, 190, "Offen",                          "open"),
    (191, 202, "Zufalls-Puls",                   "strobe"),
    (203, 207, "Offen",                          "open"),
    (208, 217, "Reset",                          "reset"),
    (218, 227, "Offen",                          "open"),
    (228, 237, "Lampe an",                       ""),
    (238, 242, "400-W-Modus",                    ""),
    (243, 247, "700-W-Modus",                    ""),
    (248, 255, "Lampe AUS",                      ""),
]
# 8 dichroitische Filter + offen. Namen aus der Handbuch-Tabelle (Rosco-/Lee-
# Bezeichnungen), Rasterpunkte des CONTINUOUS-SCROLL-Bereichs.
_MAC700_COLOUR = [
    (0,   16,  "Offen",                          "open"),
    (17,  33,  "Blau 110",                       "color"),
    (34,  50,  "Gruen 206 IAD",                  "color"),
    (51,  67,  "Pink 312",                       "color"),
    (68,  84,  "Orange 306M",                    "color"),
    (85,  101, "Half Minus Green",               "color"),
    (102, 118, "CTC 3200–4100 K",                "color"),
    (119, 135, "CTC 5500–2800 K",                "color"),
    (136, 152, "Rot 308",                        "color"),
    (153, 198, "Offen / Stufen-Scroll",          "open"),
    (199, 240, "Rad-Dauerrotation",              ""),
    (241, 255, "Zufallsfarbe",                   ""),
]
# Rad 1 = die SECHS rotierenden Gobos (indizierbar).
_MAC700_ROT_GOBO = [
    (0,   11,  "Offen",                          "open"),
    (12,  15,  "Spiral",                         "gobo"),
    (16,  19,  "Radial Circles",                 "gobo"),
    (20,  23,  "Fused Dichro Rot/Gelb",          "gobo"),
    (24,  27,  "Milky Way",                      "gobo"),
    (28,  31,  "Water",                          "gobo"),
    (32,  35,  "Flames",                         "gobo"),
    (36,  59,  "Gobo + Dauerrotation",           "gobo"),
    (60,  131, "Gobo indiziert + Shake",         "gobo"),
    (132, 203, "Gobo rotierend + Shake",         "gobo"),
    (204, 255, "Rad-Scroll",                     ""),
]
# Rad 2 = die NEUN statischen Gobos.
_MAC700_STATIC_GOBO = [
    (0,   10,  "Offen",                          "open"),
    (11,  21,  "Crackle",                        "gobo"),
    (22,  32,  "Triangles Small",                "gobo"),
    (33,  43,  "Tye Dye",                        "gobo"),
    (44,  54,  "Globo",                          "gobo"),
    (55,  65,  "Worms",                          "gobo"),
    (66,  76,  "Bio",                            "gobo"),
    (77,  87,  "Leaf Breakup",                   "gobo"),
    (88,  98,  "Les-Mis-Whirl-Pool",             "gobo"),
    (99,  109, "Two Tone",                       "gobo"),
    (110, 202, "Offen / Stufen-Scroll",          "open"),
    (203, 240, "Rad-Dauerrotation",              ""),
    (241, 255, "Zufalls-Gobo",                   ""),
]
_MAC700_PRISM = [
    (0,   19,  "Kein Prisma",                    "open"),
    (20,  79,  "Prisma, CCW-Rotation",           "prism"),
    (80,  89,  "Prisma ohne Rotation",           "prism"),
    (90,  149, "Prisma, CW-Rotation",            "prism"),
    (150, 255, "Kein Prisma",                    "open"),
]
# ★ Die Iris — der Grund fuer dieses Geraet.
_MAC700_IRIS = [
    (0,   199, "Offen → geschlossen",            "open"),
    (200, 215, "Geschlossen",                    "closed"),
    (216, 229, "Oeffnungs-Puls schnell → langsam", "strobe"),
    (230, 243, "Schliess-Puls schnell → langsam", "strobe"),
    (244, 249, "Zufalls-Oeffnungs-Puls",         "strobe"),
    (250, 255, "Zufalls-Schliess-Puls",          "strobe"),
]
_MAC700_MACRO = [
    (0,   15,  "Kein Makro",                     ""),
    (16,  55,  "Statisches Gobo-Rad Shake",      ""),
    (56,  95,  "Farbrad Shake",                  ""),
    (96,  135, "Gobo- + Farbrad Shake",          ""),
    (136, 255, "Zufalls-CMY",                    ""),
]


def _add_martin_mac700_profile(s, mfr):
    """Martin MAC 700 Profile — CMY-Spot Moving Head (16-bit Basic, 23ch).

    fixture_type 'moving_head' -> buildMovingHead. Single-Head (kein color_r,
    1 Pan / 1 Tilt). Farbe ueber echtes CMY + EIN Farbrad (kanonisch
    `color_wheel`).

    ★ Traegt als ERSTES Builtin ueberhaupt eine `iris` (Kanal 15).

    Safety-Defaults: Dimmer 0 (dunkel), Shutter 30 = mitten im offenen Band
    20-49 — bewusst NICHT 0, denn 0-19 faehrt die Lampe nach 10 s in den
    400-W-Modus. Iris-Default 0 = ganz offen. Zoom/Fokus 128 = Mitte.
    Fine-Kanaele (Pan/Tilt haben eigene Attribute, Gobo-Fine nicht) und die
    zweite Animationsrad-Achse -> 'raw'.
    """
    _add_fixture(s, mfr, "MAC 700 Profile (Spot 23ch)", "MAC700P", "moving_head",
                 470, [
        ("23-Kanal (16-bit Basic)", [
            ("Shutter/Strobe",     "shutter",        30,  30, _MAC700_SHUTTER),
            ("Dimmer",             "intensity",      0,   255),
            ("Cyan",               "cmy_c",          0,   0),
            ("Magenta",            "cmy_m",          0,   0),
            ("Gelb",               "cmy_y",          0,   0),
            ("Farbrad",            "color_wheel",    0,   0, _MAC700_COLOUR),
            ("Rotier-Gobo",        "gobo_wheel",     0,   0, _MAC700_ROT_GOBO),
            ("Gobo-Rotation",      "gobo_rotation",  0,   0),
            ("Gobo-Rot. Fein",     "raw",            0,   0),
            ("Statisches Gobo",    "gobo_wheel2",    0,   0, _MAC700_STATIC_GOBO),
            ("Gobo-/Farb-Makros",  "macro",          0,   0, _MAC700_MACRO),
            ("Animationsrad",      "animation",      0,   0),
            ("Animationsrad-Rot.", "raw",            0,   0),
            ("Prisma",             "prism",          0,   0, _MAC700_PRISM),
            ("Iris",               "iris",           0,   0, _MAC700_IRIS),
            ("Fokus",              "focus",          128, 128),
            ("Zoom",               "zoom",           128, 128),
            ("Pan",                "pan",            128, 128),
            ("Pan Fein",           "pan_fine",       0,   0),
            ("Tilt",               "tilt",           128, 128),
            ("Tilt Fein",          "tilt_fine",      0,   0),
            ("P/T-Speed",          "speed",          0,   0),
            ("Effekt-Speed",       "effect_speed",   0,   0),
        ]),
    ])


def _add_martin_mac_aura(s, mfr):
    """Martin MAC Aura — RGBW-LED-Wash Moving Head (Standard 14ch). fixture_type=
    'moving_head'. Shutter-Default 22 = offen (0-19 = zu) — Werksdefault; dunkel
    via Dimmer 0. EINE RGBW-Bank -> Single-MH (Extended-25ch mit 2. Aura-Bank
    bewusst weggelassen). CTC (Farbtemperatur) als 'raw' (Konvention)."""
    _add_fixture(s, mfr, "MAC Aura (Wash 14ch)", "MACAURA", "moving_head", 245, [
        ("14-Kanal (Standard)", [
            ("Shutter/Strobe",  "shutter",     22,  22, _AURA_SHUTTER),
            ("Dimmer",          "intensity",   0,   255),
            ("Zoom",            "zoom",        128, 128),
            ("Pan",             "pan",         128, 128),
            ("Pan Fine",        "pan_fine",    0,   0),
            ("Tilt",            "tilt",        128, 128),
            ("Tilt Fine",       "tilt_fine",   0,   0),
            ("Steuerung",       "macro",       0,   0, _AURA_CONTROL),
            ("Farbrad",         "color_wheel", 0,   0, _AURA_COLOUR),
            ("Rot",             "color_r",     0,   255),
            ("Grün",            "color_g",     0,   255),
            ("Blau",            "color_b",     0,   255),
            ("Weiß",            "color_w",     0,   255),
            ("CTC (Farbtemp.)", "raw",         0,   0),
        ]),
    ])


# ── FM-14: Pixel-/Segment-Moving-Head (LED-Ring) ─────────────────────────────
#
# Robe Robin Spiider — Wash/Beam-Moving-Head, dessen Lichtquelle aus 19 EINZELN
# ansteuerbaren RGBW-Multichips besteht (1x 60 W Mitte + 18x 40 W aussen). Er ist
# das erste Geraet der Bibliothek mit Per-Pixel-Adressierung auf EINEM
# beweglichen Kopf; bis hierher gab es Per-Segment-Steuerung nur auf Bars
# (par_bar/pixelBar), Doppelbars (spider) und flachen Panels (matrix).
#
# ★ Chart aus der PRIMAERQUELLE, kanalweise abgeschrieben — nichts geraten:
#   „Robin SPIIDER - DMX protocol", Version 2.3 (10 Modi),
#   https://www.robe.cz/res/downloads/dmx_charts/Robin_SPIIDER_DMX_charts.pdf
#   Gegengelesen im User Manual Rev. 3.3 (robe.cz), das dieselben Kanaele und
#   zusaetzlich die Pixel-Anordnung zeigt (S. 15 „Pixel order").
#   Modus-Kanalzahlen laut Datenblatt: 49, 27, 33, 90, 27, 47, 91, 110, 104, 123.
#
# ★ Aufgenommen sind ZWEI Modi, und der zweite ist mit Absicht dabei:
#   * „Mode 5 - Wash" (27ch): EINE Farb-Bank -> ein ganz normaler Moving Head.
#   * „Mode 7 - Pixel RGB" (91ch): dieselbe Mechanik, dazu Kanal 35-91 =
#     Rot/Gruen/Blau je Pixel 1..19 -> `suggest_viz_model` liefert 'pixel_head'.
#   DASSELBE Geraet, einmal mit und einmal ohne Ring — das ist die Probe, dass
#   der Ring an den KANAELEN haengt und nicht am Geraetenamen (dieselbe Bauart
#   wie beim ZQ06121 mit/ohne Weissband, VIZ-50b).
#
# ★ Was NICHT als Farb-Bank durchgeht, obwohl es Rot/Gruen/Blau heisst: die vier
#   „Flower Effect"-Farbkanaele. Das Geraet mischt drei LAGEN uebereinander
#   (Background, Flower Effect, Pixel; Kanal „Colour Mix control" sagt wie) —
#   die Blumeneffekt-Lage ist keine zweite Lampe. Als `color_r` gefuehrt haette
#   sie eine 21. Bank ergeben und JEDES Segment um eins verschoben.
#
# ★ Zwei Dimmer, zwei Shutter — LightOS kennt je EINEN. Der MASTER bekommt
#   `intensity`/`shutter` (er dunkelt und schliesst ALLES, also das, was Grand
#   Master, Blackout und der 3D-Kegel meinen); die Background-Lage laeuft als
#   `raw` und steht per Default OFFEN (Dimmer 255, Shutter 32 — beides der
#   Werksdefault des Charts). Andersherum haette der Dimmer-Fader nur die
#   Grundfarbe gedimmt, waehrend die Pixel weiterleuchten.
_SPIIDER_SHUTTER = [
    (0,   31,  "Shutter geschlossen",              "closed"),
    (32,  63,  "Shutter offen",                    "open"),
    (64,  95,  "Strobe langsam→schnell",           "strobe"),
    (96,  127, "Shutter offen",                    "open"),
    (128, 143, "Öffnungs-Puls langsam→schnell",    "strobe"),
    (144, 159, "Schließ-Puls schnell→langsam",     "strobe"),
    (160, 191, "Shutter offen",                    "open"),
    (192, 223, "Zufalls-Strobe langsam→schnell",   "strobe"),
    (224, 255, "Shutter offen",                    "open"),
]
# Kanal 1-6: in ALLEN Modi identisch (Chart-Spalten 5 und 7 stimmen ueberein).
_SPIIDER_KOPF = [
    ("Pan",                  "pan",       128, 128),
    ("Pan Fein",             "pan_fine",  0,   0),
    ("Tilt",                 "tilt",      128, 128),
    ("Tilt Fein",            "tilt_fine", 0,   0),
    ("P/T-Speed",            "speed",     0,   0),
    ("Power/Spezialfunkt.",  "macro",     0,   0),
]


def _spiider_modes_data():
    """Die zwei aufgenommenen Modi als reine Daten (wie ZQ06121/Panels getrennt
    gefuehrt, damit `ensure_builtins` sie nachziehen kann)."""
    wash = _SPIIDER_KOPF + [
        ("Grundfarbe Virt. Farbrad",  "raw",       0,   0),
        ("Grundfarbe Rot",            "color_r",   255, 255),
        ("Grundfarbe Grün",           "color_g",   255, 255),
        ("Grundfarbe Blau",           "color_b",   255, 255),
        ("Grundfarbe Weiß",           "color_w",   255, 255),
        ("Grundfarbe CTC",            "raw",       0,   0),
        ("Grundfarbe Shutter",        "raw",       32,  32, _SPIIDER_SHUTTER),
        ("Grundfarbe Dimmer",         "raw",       255, 255),
        ("Grundfarbe Zone",           "raw",       0,   0),
        ("Farbmisch-Modus",           "raw",       45,  45),
        ("Blumeneffekt",              "raw",       0,   0),
        ("Blumeneffekt Rot",          "raw",       255, 255),
        ("Blumeneffekt Grün",         "raw",       255, 255),
        ("Blumeneffekt Blau",         "raw",       255, 255),
        ("Blumeneffekt Weiß",         "raw",       255, 255),
        ("Blumeneffekt Farbmakros",   "raw",       0,   0),
        ("Blumeneffekt Shutter",      "raw",       32,  32, _SPIIDER_SHUTTER),
        ("Blumeneffekt Dimmer",       "raw",       255, 255),
        ("Zoom",                      "zoom",      128, 128),
        ("Master Shutter/Strobe",     "shutter",   32,  32, _SPIIDER_SHUTTER),
        ("Master Dimmer",             "intensity", 0,   255),
    ]
    pixel = _SPIIDER_KOPF + [
        ("Grundfarbe Virt. Farbrad",  "raw",       0,   0),
        ("Grundfarbe Rot",            "color_r",   255, 255),
        ("Grundfarbe Rot Fein",       "raw",       255, 255),
        ("Grundfarbe Grün",           "color_g",   255, 255),
        ("Grundfarbe Grün Fein",      "raw",       255, 255),
        ("Grundfarbe Blau",           "color_b",   255, 255),
        ("Grundfarbe Blau Fein",      "raw",       255, 255),
        ("Grundfarbe Weiß",           "color_w",   255, 255),
        ("Grundfarbe Weiß Fein",      "raw",       255, 255),
        ("Grundfarbe CTC",            "raw",       0,   0),
        ("Grundfarbe Shutter",        "raw",       32,  32, _SPIIDER_SHUTTER),
        ("Grundfarbe Dimmer",         "raw",       255, 255),
        ("Grundfarbe Dimmer Fein",    "raw",       255, 255),
        ("Grundfarbe Zone",           "raw",       0,   0),
        ("Farbmisch-Modus",           "raw",       45,  45),
        ("Blumeneffekt",              "raw",       0,   0),
        ("Blumeneffekt Rot",          "raw",       255, 255),
        ("Blumeneffekt Grün",         "raw",       255, 255),
        ("Blumeneffekt Blau",         "raw",       255, 255),
        ("Blumeneffekt Weiß",         "raw",       255, 255),
        ("Blumeneffekt Farbmakros",   "raw",       0,   0),
        ("Blumeneffekt Shutter",      "raw",       32,  32, _SPIIDER_SHUTTER),
        ("Blumeneffekt Dimmer",       "raw",       255, 255),
        ("Zoom",                      "zoom",      128, 128),
        ("Zoom Fein",                 "raw",       0,   0),
        ("Master Shutter/Strobe",     "shutter",   32,  32, _SPIIDER_SHUTTER),
        ("Master Dimmer",             "intensity", 0,   255),
        ("Master Dimmer Fein",        "raw",       0,   0),
        # Kanal 35-91: Pixel 1..19 je R,G,B NACHEINANDER — genau die
        # attr#N-Konvention, auf der das heads[]-Array steht. Derselbe Helfer
        # wie bei den realen Pixel-Panels, weil es dieselbe Kanalordnung ist.
    ] + _pixel_rgb_channels(19)
    return [
        ("27-Kanal Wash (Mode 5)", wash),
        ("91-Kanal Pixel RGB (Mode 7)", pixel),
    ]


def _add_robe_spiider(s, mfr):
    """Robe Robin Spiider — Pixel-Wash-Moving-Head, 19 einzeln ansteuerbare
    RGBW-Multichips (FM-14). fixture_type 'moving_head'; das Render-Modell
    entscheidet der Modus: 27ch (eine Bank) -> normaler Moving Head, 91ch
    (20 Baenke, 1 Pan, 1 Tilt) -> 'pixel_head' mit Ring-Segmenten.
    Leistung 660 W laut Datenblatt (max. Aufnahme)."""
    _add_fixture(s, mfr, "Robin Spiider (Pixel-Wash)", "SPIIDER",
                 "moving_head", 660, _spiider_modes_data())


# ── FM-13: LED-Matrix-/Pixel-Panel als EIGENER Fixture-Typ ('matrix') ─────────
# Neuer Geraetetyp mit Per-Pixel-Adressierung EINES Fixtures. Kanal-Layout:
# 1 Master-Dimmer + rows*cols Pixel je [R,G,B] in Zeilen-Haupt-Reihenfolge. Die
# N-te Wiederholung von color_r/g/b wird per attr#N-Mehrkopf-Konvention Pixel N
# (Kopf N) -> `visualizer_service._build_fixture_payload` baut daraus das heads[]-
# Array (per-Pixel-Farbe) -> 3D `buildMatrixPanel` (Grid emissiver Quads) faerbt
# jeden Pixel einzeln. Routing: `is_spider_fixture`/`suggest_viz_model` gaten
# 'matrix' (sonst wuerden die vielen color_r-Banks es faelschlich auf par_bar
# routen) -> `viz_model_for` liefert None -> Renderer nutzt fixture_type 'matrix'.
def _matrix_panel_mode(rows: int, cols: int):
    """Kanalliste eines RGB-Pixel-Panels (Master-Dimmer + rows*cols * RGB)."""
    channels = [("Master-Dimmer", "intensity", 255, 255)]
    for i in range(rows * cols):
        r, c = divmod(i, cols)
        channels.append((f"P{i} (Z{r}/S{c}) Rot",  "color_r", 0, 255))
        channels.append((f"P{i} (Z{r}/S{c}) Grün", "color_g", 0, 255))
        channels.append((f"P{i} (Z{r}/S{c}) Blau", "color_b", 0, 255))
    return channels


def _add_generic_matrix_panel(s, mfr):
    """Generisches RGB-Pixel-Panel (FM-13, fixture_type 'matrix'). Modi 4×4 (16px,
    49ch) + 8×8 (64px, 193ch). Master-Default 255 = voll (Pixel sind per Default
    schwarz -> keine Blend-Gefahr; per-Pixel-Farbe sofort sichtbar sobald RGB
    gesetzt). Per-Pixel-Farbe reist ueber attr#N -> heads[] -> buildMatrixPanel.

    VIZ-50a: die Rasterform steht als drittes Tupel-Element mit dabei. Bei diesen
    zwei Modi ist sie mit dem Ratewert der Pixelzahl IDENTISCH (16 -> 4x4,
    64 -> 8x8) — sie aendert also nichts am Bild und ist genau deshalb der
    Beleg, dass eine hinterlegte Geometrie kein Selbstzweck-Umbau ist."""
    _add_fixture(s, mfr, "LED Matrix Panel", "MATRIXPANEL", "matrix", 100,
                 _matrix_panel_modes_data())


def _matrix_panel_modes_data():
    """Modi des generischen Panels als reine Daten — wie bei ZQ02001/ZQ06121
    getrennt gefuehrt, damit `ensure_builtins` sie in einer bereits befuellten
    DB nachziehen kann (VIZ-50a: Rasterform)."""
    return [
        ("4×4 (16 Pixel RGB)", _matrix_panel_mode(4, 4), (4, 4)),
        ("8×8 (64 Pixel RGB)", _matrix_panel_mode(8, 8), (8, 8)),
    ]


# ── FM-13 Slice 2: BENANNTE REALE Pixel-Panels ('matrix') ────────────────────
# Bis hier gab es nur das generische MATRIXPANEL. Diese zwei Geraete sind echte,
# am Markt verbreitete Panels — Charts DOPPELT verifiziert: Hersteller-Manual
# (primaer) + QLC+ `.qxf` (unabhaengig), kanalweise deckungsgleich.
#
# ★ Der Punkt, an dem ein geratenes Chart teuer geworden waere: BEIDE Geraete
#   adressieren im Pixel-Modus je Pixel R,G,B NACHEINANDER (Rot 1, Gruen 1,
#   Blau 1, Rot 2, …) — NICHT blockweise (alle Rot, dann alle Gruen). Genau das
#   erwartet die attr#N-Konvention, auf der `buildMatrixPanel` steht. Belegt aus
#   dem ADJ-Manual (S. 16-17, „RED 1 / GREEN 1 / BLUE 1 / RED 2 …") bzw. dem
#   Thomann-Manual (Abschn. 6.3) UND den <Head>-Bloecken der QLC+-Dateien.
#
# ★ Nicht wiederverwendet: die Makro-Baender des Schwestergeraets Dotz TPar
#   enden anders (dort 240-255 „Sound Active", hier 240-247 „Color Flow 10" +
#   248-255 ohne Funktion) — eigene Konstante statt „sieht gleich aus".
#   Die Dimmerkurven-Baender sind dagegen nachweislich identisch → geteilt.

def _pixel_rgb_channels(count: int, white: bool = False):
    """``count`` Pixel als je [Rot, Gruen, Blau], in der Kanalreihenfolge des
    Geraets (Pixel 1 R/G/B, Pixel 2 R/G/B, …).

    1-basiert benannt, weil beide Hersteller-Charts ihre Pixel 1-basiert zaehlen
    („RED 1" / „Intensity red LED 1") — das generische MATRIXPANEL zaehlt
    0-basiert. Reine Anzeigenamen; getragen wird die Zuordnung von der
    attr#N-Wiederholung (N-tes ``color_r`` = Pixel N).

    ★ BEWUSST OHNE Zeile/Spalte im Namen: welche PHYSISCHE Position Pixel N hat,
    steht nicht fest. Die ADJ Dotz Matrix nummeriert im Werkszustand
    („Pixel Flip: Standard") in SCHLANGENLINIEN — Manual S. 12:

        Standard          Flip 4
         1  2  3  4       1  2  3  4
         8  7  6  5       5  6  7  8
         9 10 11 12       9 10 11 12
        16 15 14 13      13 14 15 16

    Erst „Flip 4" ist zeilenweise und deckt sich damit mit dem Raster, das
    `buildMatrixPanel` im 3D aufbaut. Fuer das Stairville-Panel dokumentiert das
    Manual ueberhaupt keine Anordnung. Ein „Z2/S1" im Kanalnamen waere also eine
    Behauptung, die im Werkszustand schlicht falsch ist — die Kanalzuordnung
    (Kanal 13-15 = Pixel 5) bleibt davon unberuehrt und ist korrekt.

    ``white=True`` haengt je Pixel einen vierten Kanal ``color_w`` an (RGBW-
    Panels wie der Stairville Matrix Blinder 5x5). Die attr#N-Konvention zaehlt
    jedes Attribut fuer sich, das N-te ``color_w`` gehoert also zum N-ten
    ``color_r`` — die beiden Raster fallen zusammen, anders als beim ZQ06121,
    dessen Weiss-Segmente auf einer EIGENEN Leiste sitzen (CDX-52). Default
    ``False``: alle Bestandsaufrufer bleiben byte-identisch."""
    channels = []
    for i in range(count):
        channels.append((f"P{i + 1} Rot",  "color_r", 0, 255))
        channels.append((f"P{i + 1} Grün", "color_g", 0, 255))
        channels.append((f"P{i + 1} Blau", "color_b", 0, 255))
        if white:
            channels.append((f"P{i + 1} Weiß", "color_w", 0, 255))
    return channels


# ADJ Dotz Matrix, Kanal 4 (7ch) bzw. 49 (52ch) — Manual S. 15/18.
_DOTZM_MACROS = [
    (0, 15, "Manuelle RGB-Steuerung", "open"),
    (16, 23, "Rot", "color"),
    (24, 31, "Gruen", "color"),
    (32, 39, "Blau", "color"),
    (40, 47, "Rot + Gruen", "color"),
    (48, 55, "Gruen + Blau", "color"),
    (56, 63, "Rot + Blau", "color"),
    (64, 71, "Rot + Gruen + Blau", "color"),
    (72, 79, "Farbe 1", "color"),
    (80, 87, "Farbe 2", "color"),
    (88, 95, "Farbe 3", "color"),
    (96, 103, "Farbe 4", "color"),
    (104, 111, "Farbe 5", "color"),
    (112, 119, "Farbe 6", "color"),
    (120, 127, "Farbe 7", "color"),
    (128, 135, "Farbe 8", "color"),
    (136, 143, "Color Fade 1", ""),
    (144, 151, "Color Snake", ""),
    (152, 159, "Color Fade 2", ""),
    (160, 167, "Color Change", ""),
    (168, 175, "Color Flow 1", ""),
    (176, 183, "Color Flow 2", ""),
    (184, 191, "Color Flow 3", ""),
    (192, 199, "Color Flow 4", ""),
    (200, 207, "Color Flow 5", ""),
    (208, 215, "Color Flow 6", ""),
    (216, 223, "Color Flow 7", ""),
    (224, 231, "Color Flow 8", ""),
    (232, 239, "Color Flow 9", ""),
    (240, 247, "Color Flow 10", ""),
    (248, 255, "Ohne Funktion", ""),
]


def _dotz_matrix_modes_data():
    """ADJ Dotz Matrix — 5 Modi laut Manual (S. 13-19), 16 COB-Pixel im 4×4-Raster.

    Steuerkanaele sind in 6/7/52ch dieselben wie beim Schwestergeraet Dotz TPar:
    Farb-Makros → ``color_wheel``, Master Dimmer/Programm-Speed → ``intensity``,
    Strobing → ``shutter``, Dimmerkurve → ``raw``.

    ``raw`` fuer die Dimmerkurve ist KEIN Schoenheitsfehler, sondern Pflicht: ein
    zweiter ``macro``-Kanal auf einem Geraet ohne echte Koepfe wuerde von der
    attr#N-Konvention als Kopf 1 gelesen und erbte den Programm-Wert des ersten
    (ENG-03/07/09-Falle, wie bei ADJ 5PX HEX).

    Strobe-Default 0: das Manual schreibt fuer „STROBING" durchgehend
    „0-255 SLOW - FAST" und dokumentiert KEIN Aus-Band. `_SIMPLE_STROBE` liest
    0 als „kein Strobe" — dieselbe Hausauslegung wie beim Dotz TPar, dessen
    Manual identisch formuliert ist. 0 ist zugleich der kleinstmoegliche Wert,
    also die sicherste dokumentierte Wahl.

    Master-Dimmer-Default 255 (statt 0 wie beim TPar): fuer den Typ ``matrix``
    gilt die MATRIXPANEL-Konvention — die Pixel sind per Default schwarz, also
    droht kein Blenden, und eine gesetzte Pixel-Farbe wird sofort sichtbar,
    ohne dass man erst einen Master suchen muss. So verhalten sich der 48ch-
    Modus (hat gar keinen Master) und der 52ch-Modus gleich."""
    pixels = _pixel_rgb_channels(16)
    controls = [
        ("Farb-Makros/Programme", "color_wheel", 0, 0, _DOTZM_MACROS),
        ("Master Dimmer/Programm-Speed", "intensity", 255, 255),
        ("Strobing langsam→schnell", "shutter", 0, 0, _SIMPLE_STROBE),
        # Baender nachweislich identisch zum Dotz TPar -> geteilte Konstante.
        ("Dimmerkurve", "raw", 0, 0, _DOTZ_TPAR_DIM_CURVES),
    ]
    rgb = [
        ("Rot",  "color_r", 0, 255),
        ("Grün", "color_g", 0, 255),
        ("Blau", "color_b", 0, 255),
    ]
    return [
        ("3-Kanal RGB", rgb),
        ("6-Kanal RGB + Dimmer", rgb + [
            ("Master Dimmer", "intensity", 255, 255),
            ("Strobing langsam→schnell", "shutter", 0, 0, _SIMPLE_STROBE),
            ("Dimmerkurve", "raw", 0, 0, _DOTZ_TPAR_DIM_CURVES),
        ]),
        ("7-Kanal RGB Voll", rgb + controls),
        # VIZ-50a: 16 COB-Pixel im 4×4-Raster (Manual S. 12) — deckungsgleich
        # mit dem Ratewert, das Bild aendert sich dadurch nicht.
        ("48-Kanal 16 Pixel RGB", pixels, (4, 4)),
        ("52-Kanal 16 Pixel RGB Voll", pixels + controls, (4, 4)),
    ]


def _add_adj_dotz_matrix(s, mfr):
    """ADJ Dotz Matrix (4×4 = 16× 30 W TRI-COB, 480 W Wash/Blinder).

    Quellen: ADJ „DOTZ MATRIX User Instructions 9/13" (DMX-Charts S. 13-19) +
    QLC+ `American-DJ-Dotz-Matrix.qxf` — kanalweise deckungsgleich.

    ``fixture_type='matrix'``: in 48/52ch traegt jeder der 16 Pixel eigene RGB-
    Kanaele → 16 ``color_r``-Baenke → `_fixture_to_dict` meldet nHeads=16 →
    3D `buildMatrixPanel(16)` rendert das 4×4-Raster pixelgenau. Die schmalen
    Modi (3/6/7ch) haben EINE Bank → nHeads=1 → das Panel rendert als ein
    einzelnes Feld, was den realen Modi entspricht (dort faerbt man das ganze
    Geraet auf einmal).

    ⚠️ Geraete-Einstellung fuer deckungsgleiches Mapping: das Geraetemenue hat
    „Pixel Flip" (Standard / Flip 1-4). Im WERKSZUSTAND („Standard") laeuft die
    Pixelnummerierung in Schlangenlinien (1-2-3-4 / 8-7-6-5 / …), waehrend
    `buildMatrixPanel` zeilenweise aufbaut — eine horizontale Lauflicht-Figur
    liefe auf dem realen Geraet also im Zickzack. **„Flip 4" am Geraet stellt die
    zeilenweise Reihenfolge her** und deckt sich dann mit der 3D-Ansicht.
    Bewusst NICHT im Profil umsortiert: die Kanalzuordnung des Manuals bleibt
    autoritativ (Kanal 13-15 = Pixel 5), und ein Umsortieren waere fuer die vier
    anderen Flip-Einstellungen wieder falsch."""
    _add_fixture(s, mfr, "Dotz Matrix", "DOTZMATRIX", "matrix", 480,
                 _dotz_matrix_modes_data())


# Stairville Pixel Panel 144 RGB, Kanal 6/7 (8ch-Modus) — Manual Abschn. 6.2.
# 15 Programme je Kanal in 16er-Schritten; Kanal 7 endet auf „Programm-Mix".
def _stair_pp144_programs(first: int, last_label: str):
    ranges = [(0, 15, "Ohne Funktion", "open")]
    for i in range(15):
        lo = 16 + i * 16
        hi = lo + 15
        label = last_label if i == 14 else f"Show-Programm {first + i:02d}"
        ranges.append((lo, hi, label, ""))
    return ranges



# VIZ-50a: physische Rasterform des ZQ06121 (Zeilen, Spalten) — am Geraet
# nachgesehen (Robin, 2026-08-05). Beide Pixel-Modi teilen dieselben 48 Zonen.
_ZQ06121_RASTER = (4, 12)

# ★ CDX-52: die Warmweiss-Leiste ist EINE Reihe — dieselbe Messung, derselbe
# Tag. Die Spaltenzahl bleibt bewusst 0: sie steht als acht ``color_w``-Kanaele
# in diesem Modus, und `panelGrid` fuellt sie daraus. Eine 8 hier waere eine
# Kopie, die beim naechsten Modus-Umbau still danebenliefe (FM16E).
#
# ★★ Warum diese Zeile ueberhaupt noetig ist: bis CDX-52 schloss der Renderer
# aus „weniger Weiss-Kanaele als Farbzonen" auf eine eigene Leiste. Eine
# Kanalzahl traegt aber keine Ortsangabe — dieselbe Signatur haette auch ein
# Geraet, dessen acht Weiss-LEDs IN den Zonen sitzen. Nur der Modus, der die
# Leiste wirklich hat, sagt es jetzt auch.
_ZQ06121_WEISS = (1, 0)


def _zq06121_zonen(count: int, praefix: str):
    """``count`` Zonen als je [Rot, Gruen, Blau], 1-basiert benannt."""
    kanaele = []
    for i in range(1, count + 1):
        kanaele.append((f"{praefix}{i} Rot", "color_r", 0, 255))
        kanaele.append((f"{praefix}{i} Gruen", "color_g", 0, 255))
        kanaele.append((f"{praefix}{i} Blau", "color_b", 0, 255))
    return kanaele


def _add_uking_zq06121(s, mfr):
    """U King / FODEXAZY ZQ06121 — 200-W-LED-Balken, 768 RGB + 96 weisse LEDs.

    Davids Geraet (2026-08-05, am Enttec auf Universe 3). Auf dem Typenschild
    steht als Modellname nur „stage light", die Typnummer ist ZQ06121; dieselbe
    Nummernfamilie wie das bereits vorhandene ZQ02001.

    ⚠️ HERLEITUNG STATT CHART — und das gehoert hierher, nicht in eine Fussnote.
    Die Kanaltabelle des Herstellers war nicht zu beschaffen: die Handbuchseiten
    liefern 404/403, der GDTF-Eintrag ist verschwunden. BELEGT sind aus
    Produktbeschreibung und Datenblatt nur: 200 W, 768 RGB-SMD + 96 weisse LEDs,
    und die Modi 4/6/12/144/154 Kanaele.

    Daraus ergibt sich genau EINE Zerlegung, die aufgeht:

        48 Zonen x RGB           = 144   (= der 144-Kanal-Modus)
        +  8 Weiss-Zonen         =   8
        +  Dimmer + Strobe       =   2
        ---------------------------------
                                   154

    Was daraus NICHT folgte, war die REIHENFOLGE — ob Dimmer/Strobe vorn oder
    hinten sitzen und wo die acht Weiss-Zonen liegen. Diese Fassung nahm die
    branchenuebliche Anordnung an (Dimmer, Strobe, dann die Zonen, Weiss
    zuletzt); die Modusnamen trugen deshalb den Vorbehalt „(ungeprueft)".

    ✅ AM GERAET BESTAETIGT (2026-08-05, David am echten Balken): die Anordnung
    stimmt. Der Vorbehalt faellt damit aus BEIDEN Modusnamen, nicht nur aus dem
    getesteten — es gab nur EINE Herleitung, und die 144 sind deren Zonen-Haelfte.

    ★ WEIL DER VORBEHALT IM NAMEN STAND, ist sein Entfernen eine Umbenennung —
    und Modusnamen sind in diesem Projekt faktisch Schluessel: vier Stellen
    loesen den Modus ueber `FixtureMode.name` auf (app_state, sync, patch_view,
    channel_range_lock_dialog). Zwei Dinge gehoeren deshalb dazu, sonst kommt
    die Korrektur in einer bereits befuellten DB nie an:
      (1) der Signatur-Block in `ensure_builtins` — `_mode_attr_signature` fuehrt
          den Modusnamen als Dict-SCHLUESSEL, eine Umbenennung aendert die
          Signatur also und wird dadurch ueberhaupt erst sichtbar;
      (2) die symmetrische Umbenennungs-Erkennung in `sync.py` — UXT-08 prueft
          nur `alt in neu`, also nur ANGEHAENGTE Zusaetze. Ein ENTFERNTER
          Vorbehalt ist der umgekehrte Fall und galt faelschlich als „Mode
          fehlt". Das trifft jeden Reifegrad-Zusatz, nicht nur diesen.

    Geometrie (David, 2026-08-05): 4 Reihen x 12 RGB-Zonen, die Warmweiss-Leiste
    laeuft MITTIG zwischen Reihe 2 und 3 durch und ihre Segmente sind nur halb
    so hoch wie eine RGB-Zone. 8 Weiss-Segmente auf 12 Spalten Breite — jedes
    deckt also anderthalb RGB-Spalten ab, weshalb sich beide Raster erst in
    einem gemeinsamen Einheitsraster sauber ausdruecken lassen (FM-ORIENT
    Folgerunde, `FixtureMode.layout_json`).

    Sicherheits-Defaults wie bei den uebrigen Panels: Dimmer 0 und Strobe 0.
    Beim ERSTEN Patchen soll nichts von selbst hell werden oder blitzen — bei
    einem 200-W-Balken mit 768 LEDs ist das kein theoretischer Komfortpunkt.
    """
    _add_fixture(s, mfr, "ZQ06121 LED-Balken 768 (stage light)", "ZQ06121",
                 "matrix", 200, _zq06121_modes_data())


def _zq06121_modes_data():
    """Die Modi als reine Daten — EINE Quelle fuer das Anlegen UND fuer
    `_ZQ06121_SIGNATURE`. Getrennt gefuehrt koennten beide auseinanderlaufen,
    und dann migrierte `ensure_builtins` in einer Endlosschleife gegen ein Soll,
    das es selbst nie herstellt.

    VIZ-50a: drittes Tupel-Element = die physische Rasterform (Zeilen, Spalten).
    Am echten Balken nachgesehen (Robin, 2026-08-05): **4 Reihen x 12 RGB-Zonen**
    — bis dahin hat der 3D-Renderer daraus ein 7x7-Quadrat geraten (48 Zonen ->
    ceil(sqrt(48)) = 7), also einen Klotz mit 49 Feldern anstelle einer Leiste.
    Beide Modi haben dieselben 48 Zonen und damit dieselbe Form; der 154er hat
    nur zusaetzlich die acht Weiss-Segmente, die auf EIGENEN Koepfen liegen und
    das RGB-Raster nicht veraendern."""
    return [
        ("154-Kanal 48 Zonen RGB + 8x Weiss", [
            ("Dimmer", "intensity", 0, 255),
            ("Strobe langsam->schnell", "shutter", 0, 0, _SIMPLE_STROBE),
        ] + _zq06121_zonen(48, "Zone ") + [
            # Acht Weiss-Segmente. Bewusst ALLE als `color_w`: die attr#N-
            # Konvention macht daraus color_w, color_w#1 … color_w#7 — dieselbe
            # Mechanik, mit der die 48 RGB-Zonen zu Koepfen werden.
            #
            # Die Kopfzahl leitet sich aus `color_r` ab, also 48; die acht
            # Weiss-Segmente landen damit auf den Koepfen 1-8. Physisch decken
            # sie je anderthalb RGB-Spalten ab (8 Segmente auf 12 Spalten) und
            # sitzen mittig zwischen Reihe 2 und 3 — die beiden Raster fallen
            # also NICHT zusammen. WO sie sitzen, sagt seit CDX-52 das vierte
            # Tupel-Element (`_ZQ06121_WEISS` = eine Reihe); die ZAHL steht
            # weiterhin nur hier, in den Kanaelen.
            (f"Weiss-Zone {i}", "color_w", 0, 255) for i in range(1, 9)
        ], _ZQ06121_RASTER, _ZQ06121_WEISS),
        # Kein viertes Element: dieser Modus hat keine Weiss-Kanaele und damit
        # auch keine Leiste — dasselbe Geraet, dieselbe Rasterform.
        ("144-Kanal 48 Zonen RGB", _zq06121_zonen(48, "Zone "), _ZQ06121_RASTER),
    ]

def _add_stairville_pp144(s, mfr):
    """Stairville Pixel Panel 144 RGB (12×12 = 144 SMD-RGB-Pixel, 65 W).

    Quellen: Thomann/Stairville „Pixel Panel 144 RGB" Manual (Abschn. 6.2/6.3,
    Technische Daten S. 34) + QLC+ `Stairville-Pixel-Panel-144-RGB.qxf` —
    kanalweise deckungsgleich (144 <Head>-Bloecke je [R,G,B]).

    Der 432-Kanal-Modus hat BEWUSST keinen Master-Dimmer — das Geraet bietet in
    diesem Modus keinen; Helligkeit kommt rein aus den Pixelwerten. Der 8-Kanal-
    Modus faerbt das ganze Panel auf einmal (1 Bank → nHeads=1).

    „Show-Programm"-Kanal 7 als ``raw`` statt eines zweiten ``macro``: sonst
    liest die attr#N-Konvention ihn als Kopf 1 des ersten Makro-Kanals
    (ENG-03/07/09-Falle) und der Programmer dedupliziert beide zu EINEM Regler.

    Strobe-Default 0 wie beim Dotz Matrix: das Manual schreibt „0 … 255 Strobe
    effect (slow … fast)" ohne dokumentiertes Aus-Band; 0 ist der kleinste und
    damit sicherste Wert (`_SIMPLE_STROBE` liest ihn als „kein Strobe")."""
    _add_fixture(s, mfr, "Pixel Panel 144 RGB", "STAIRPP144", "matrix", 65,
                 _stairville_pp144_modes_data())


def _stairville_pp144_modes_data():
    """Modi als reine Daten (siehe `_add_stairville_pp144`) — getrennt gefuehrt,
    damit `ensure_builtins` die Rasterform in einer bereits befuellten DB
    nachziehen kann (VIZ-50a)."""
    return [
        ("8-Kanal Panel gesamt", [
            ("Dimmer", "intensity", 255, 255),
            ("Strobe langsam→schnell", "shutter", 0, 0, _SIMPLE_STROBE),
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
            ("Show-Programme 01-15", "macro", 0, 0,
             _stair_pp144_programs(1, "Show-Programm 15")),
            ("Show-Programme 16-29 + Mix", "raw", 0, 0,
             _stair_pp144_programs(16, "Show-Programm-Mix")),
            ("Programm-Speed", "speed", 0, 0),
        ]),
        # VIZ-50a: 12×12 laut Manual (Technische Daten S. 34) — wieder identisch
        # mit dem Ratewert aus 144 Pixeln.
        ("432-Kanal 144 Pixel RGB", _pixel_rgb_channels(144), (12, 12)),
    ]


# ── Stairville Matrix Blinder 5x5 RGBWW (Thomann Art. 494410) ────────────────
# Die drei Effekt-Kanaele des 9-Kanal-Modus tragen 37, 7 und 27 Baender. Als
# Generatoren und nicht als handgeschriebene Tabellen: die Raster sind im Manual
# gleichmaessig (6er-, 40er-, 9er-Schritte), und 71 von Hand getippte Grenzwerte
# waeren eine Fehlerquelle ohne jeden Gegenwert.

_STAIRMB_STROBE = [
    (0,  10,  "Aus (kein Strobe)",        "open"),
    (11, 255, "Strobe langsam → schnell", "strobe"),
]


def _stairmb_zeichen():
    """Kanal 6 (9-Kanal-Modus): Ziffern 0-9 und Buchstaben A-Z — Manual 7.5.

    Gleichmaessiges 6er-Raster ab 16: erst die zehn Ziffern (16-75), dann die
    26 Buchstaben (76-255). Das letzte Band ist laut Chart breiter (226…255) —
    76 + 26*6 = 232 liesse sonst 23 Werte unbelegt.
    """
    ranges = [(0, 15, "Ohne Funktion", "open")]
    for i in range(10):
        lo = 16 + i * 6
        ranges.append((lo, lo + 5, f"Ziffer {i}", ""))
    for i in range(26):
        lo = 76 + i * 6
        ranges.append((lo, 255 if i == 25 else lo + 5,
                       f"Buchstabe {chr(ord('A') + i)}", ""))
    return ranges


# Kanal 8: EIN Band ueber den ganzen Bereich. Das Manual fuehrt es ausdruecklich
# auf, und es traegt die Bedingung, die man sonst nirgends sieht — der Regler
# tut nichts, solange Kanal 7 unter 16 steht. Aufgefallen ist die Luecke beim
# maschinellen Abgleich Profil gegen Manual: 73 Baender hier, 74 dort.
_STAIRMB_SHOWSPEED = [
    (0, 255, "Geschwindigkeit steigend (wirkt nur bei Kanal 7 ab 16)", ""),
]


def _stairmb_shows():
    """Kanal 7 (9-Kanal-Modus): sechs Show-Programme in 40er-Schritten (Manual 7.5)."""
    ranges = [(0, 15, "Ohne Funktion", "open")]
    for i in range(6):
        lo = 16 + i * 40
        ranges.append((lo, lo + 39, f"Show-Programm {i + 1}", ""))
    return ranges


def _stairmb_sound():
    """Kanal 9 (9-Kanal-Modus): 26 Sound-Modi in 9er-Schritten (Manual 7.5).

    Auch hier ist das letzte Band breiter (241…255) als das Raster hergaebe.
    """
    ranges = [(0, 15, "Ohne Funktion", "open")]
    for i in range(26):
        lo = 16 + i * 9
        ranges.append((lo, 255 if i == 25 else lo + 8,
                       f"Sound-Modus {i + 1}", "sound"))
    return ranges


# VIZ-50a: die Rasterform steht im Manual (Abschn. 7.6) ALS BILD — 5x5,
# zeilenweise von links oben. Siehe `_add_stairville_mb5x5`.
_STAIRMB5X5_RASTER = (5, 5)


def _stairville_mb5x5_modes_data():
    """Modi als reine Daten (Beschreibung: `_add_stairville_mb5x5`) — getrennt
    gefuehrt, damit `ensure_builtins` die Rasterform in einer bereits befuellten
    DB nachziehen kann (VIZ-50a)."""
    return [
        # 7.4 — das ganze Panel auf einmal, ohne Effekte.
        ("4-Kanal Panel gesamt", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
            ("Weiß", "color_w", 0, 255),
        ]),
        # 7.5 — dasselbe plus Strobe, Zeichen, Show, Speed, Sound.
        ("9-Kanal Panel gesamt + Effekte", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
            ("Weiß", "color_w", 0, 255),
            ("Strobe langsam → schnell", "shutter", 0, 0, _STAIRMB_STROBE),
            ("Zeichen (Ziffer/Buchstabe)", "macro", 0, 0, _stairmb_zeichen()),
            ("Show-Programm 1-6", "effect", 0, 0, _stairmb_shows()),
            ("Show-Geschwindigkeit", "effect_speed", 0, 0, _STAIRMB_SHOWSPEED),
            ("Sound-Modus 1-26", "raw", 0, 0, _stairmb_sound()),
        ]),
        # 7.6 — 25 Pixel zu je R/G/B/W.
        ("100-Kanal 25 Pixel RGBW", _pixel_rgb_channels(25, white=True),
         _STAIRMB5X5_RASTER),
        # Steht in KEINEM Manual, ist aber am Geraet vorhanden (siehe
        # Docstring von `_add_stairville_mb5x5`). Belegung aus den Symptomen
        # am Rig abgeleitet, noch nicht am Geraet nachgemessen — deshalb
        # „(ungeprueft)" im Namen, wie beim ZQ06121 bis zur Bestaetigung.
        ("102-Kanal Dimmer + Strobe + 25 Pixel RGBW (ungeprueft)", [
            ("Master-Dimmer", "intensity", 255, 255),
            ("Strobe langsam → schnell", "shutter", 0, 0, _STAIRMB_STROBE),
        ] + _pixel_rgb_channels(25, white=True), _STAIRMB5X5_RASTER),
    ]


def _add_stairville_mb5x5(s, mfr):
    """Stairville Matrix Blinder 5x5 RGBWW (Thomann Art. 494410).

    25 × RGBWW-LED zu 10 W in einem 5×5-Raster, 38° Abstrahlwinkel,
    Linsendurchmesser 6,3 cm, 450 × 450 × 115 mm, 10,2 kg.

    Quellen: Hersteller-Manual „Matrix Blinder 5x5 RGBWW", Abschn. 7.4 (4-Kanal),
    7.5 (9-Kanal), 7.6 (100-Kanal), 8 (Technische Daten) — in ZWEI unabhaengigen
    Revisionen: `494410_c_494410_v3_fr` (52 Seiten) und `..._v4_de` (60 Seiten).
    Ein QLC+-Gegenstueck gibt es fuer dieses Geraet nicht; als Ersatz wurden die
    beiden Revisionen MASCHINELL gegeneinander und gegen dieses Profil gehalten:
    alle 74 Bandgrenzen-Paare des 9-Kanal-Modus stimmen ueberein. Der Abgleich
    war die Muehe wert — er hat gefunden, dass Kanal 8 hier zunaechst ganz ohne
    Band stand (73 statt 74).

    ★★ **Der 102-Kanal-Modus existiert — am Geraet, nicht im Manual.** Beide
    Manual-Revisionen (v3 fr, v4 de) kennen nur 4/9/100, das Geraetemenue in
    Abschn. 7.2.2 ebenso, die Tabelle der hoechsten DMX-Adresse (509/504/413)
    auch. Ich hatte daraus geschlossen, dass der Thomann-Text („four, nine, 100
    or 102 channels") ein anderes Geraet beschreibt — **das war falsch.** Das
    Geraet am Rig (Art. 494410, Typenschild bestaetigt) bietet im Menue
    „102-CH" an; die Firmware ist offenbar neuer als beide Manuals. Die Lehre:
    zwei uebereinstimmende Manuals beweisen, was dokumentiert ist — nicht, was
    das Geraet kann. **Das Geraet ist die Wahrheit, das Manual der Stand.**

    Die Belegung des 102-Kanal-Modus stand nirgends; sie ist aus den Symptomen
    am Rig abgeleitet (02.09.2026): Geraet auf 102-CH, LightOS auf 100-Kanal
    gepatcht — **Orange blinkte, Rot wurde Blau, Rot blinkte NICHT.** Das
    passt auf genau eine Belegung: Kanal 1 Dimmer (Orange/Rot schrieben dort
    255 → sichtbar), Kanal 2 Strobe (Orange schrieb dort G=105 → blitzt ab 11;
    Rot schrieb 0 → kein Blitz), danach die 100 Pixelkanaele um zwei versetzt
    (LightOS' P2.R=255 landete auf P1.B → Blau). Zwei ANGEHAENGTE Kanaele
    (101/102) haetten weder geblinkt noch verschoben. Der Strobe-Chart ist von
    Kanal 5 des 9-Kanal-Modus uebernommen (dieselbe Firmware, dieselbe
    Funktion) — auch das ist Annahme, keine Messung.

    **Deshalb „(ungeprueft)" im Modusnamen**, wie beim ZQ06121 bis zur
    Bestaetigung. Nachmessen am Geraet: 102-CH einstellen, diesen Modus auf
    derselben Adresse patchen, Orange waehlen → alle 25 Pixel orange, Master-
    Dimmer dimmt das ganze Panel, Strobe blitzt erst ab 11. Stimmt das, faellt
    „(ungeprueft)" per Signatur-Umbenennung (Muster ZQ06121 in
    `ensure_builtins`).

    **Dritte Quelle: das Typenschild am echten Geraet** (Foto vom Rig, 02.09.2026)
    — „LED Matrix Blinder 5x5 RGB WW", „Item no:494410", „Watt:115W",
    „LED:5x5 RGB WW". Damit sind Modell, Artikelnummer, Leistungsaufnahme und
    Bestueckung am Geraet selbst bestaetigt. Das Geraet hat ausserdem ArtNet 1/2
    (RJ45) neben DMX In/Out — ob LightOS' ArtNet-Ausgabe damit zusammenspielt,
    ist NICHT geprueft.

    ``power_w=115`` ist die im Manual gemessene Leistungsaufnahme (Abschn. 8).
    25 × 10 W waeren 250 W nominal, und die Produktseite nennt diese Zahl als
    Maximum — fuer die Verbrauchsanzeige ist der Manual-Wert der ehrlichere.

    ★ **Die Pixelnummerierung ist ZEILENWEISE und im Manual ABGEBILDET**
    (Abschn. 7.6): 1-5 obere Reihe, 6-10 die zweite, … 21-25 die untere. Damit
    ist dieses Panel der erste Fall, in dem die Geraetereihenfolge OHNE
    Geraete-Einstellung mit dem Raster zusammenfaellt, das `buildMatrixPanel`
    zeilenweise aufbaut: eine waagerechte Lauflicht-Figur laeuft am echten
    Geraet auch waagerecht. Zum Vergleich — die ADJ Dotz Matrix nummeriert im
    Werkszustand in Schlangenlinien (erst „Flip 4" richtet sie zeilenweise aus),
    und beim Pixel Panel 144 sagt das Manual ueberhaupt nichts dazu.

    ⚠️ **Das Geraet hat in KEINEM Modus einen Master-Dimmer.** Helligkeit kommt
    ausschliesslich aus den Farbwerten. Ein Effekt, der nur den Dimmer treibt,
    laesst dieses Panel dunkel — dieselbe Klasse wie RIG-DUNKEL, nur hier von
    vornherein dokumentiert statt am Rig entdeckt.

    Die Kanaele 6/7/9 tragen bewusst DREI VERSCHIEDENE Attribute (`macro`,
    `effect`, `raw`) statt dreimal `macro`: die attr#N-Konvention liest ein
    wiederholtes Attribut als Kopf 1..n (ENG-03/07/09-Falle), der Programmer
    deduplizierte die drei sonst zu EINEM Regler. Kanal 8 ist `effect_speed`
    und nicht `speed`, weil die Geschwindigkeit zum Show-Kanal 7 gehoert und
    nicht zum Geraet.
    """
    _add_fixture(s, mfr, "Matrix Blinder 5x5 RGBWW", "STAIRMB5X5", "matrix", 115,
                 _stairville_mb5x5_modes_data())


def _get_or_create_mfr(s, name, short):
    m = s.execute(
        select(Manufacturer).where(Manufacturer.short_name == short)
    ).scalar_one_or_none()
    if m is None:
        m = s.execute(
            select(Manufacturer).where(Manufacturer.name == name)
        ).scalar_one_or_none()
    if m is None:
        m = Manufacturer(name=name, short_name=short)
        s.add(m)
        s.flush()
    return m


def _mode_attr_signature(profile) -> dict[str, list[str]]:
    """Mode-Name → Attribut-Liste (in Kanalreihenfolge) eines Profils."""
    sig: dict[str, list[str]] = {}
    for mode in profile.modes:
        chans = sorted(mode.channels, key=lambda c: c.channel_number)
        sig[mode.name] = [c.attribute for c in chans]
    return sig


def _soll_signatur(modes_data) -> dict[str, list[str]]:
    """Dieselbe Signatur aus den reinen Modus-DATEN (Gegenstueck zu
    ``_mode_attr_signature``, das sie aus der DB liest).

    Geht ueber ``_mode_eintrag``, damit ein Eintrag MIT Rasterform (VIZ-50a,
    drittes Tupel-Element) hier nicht am Auspacken scheitert. Die Geometrie geht
    bewusst NICHT in die Signatur ein: sie sagt nichts ueber das Kanal-Layout,
    und ein Signatur-Treffer wuerde alle Modi/Kanaele/Ranges neu aufbauen — eine
    reine Anzeige-Korrektur darf das nicht ausloesen (den Nachtrag erledigt
    ``_ensure_panel_geometrie`` in-place)."""
    return {name: [ch[1] for ch in channels]
            for name, channels, _grid, _weiss in map(_mode_eintrag, modes_data)}


# Soll-Signatur des korrigierten ZQ02001 (2026-06-09). Weicht ein vorhandenes
# builtin-Profil davon ab (z. B. alte DB mit vertauschtem Dimmer/Strobe),
# werden seine Modi in-place neu aufgebaut.
_ZQ02001_SIGNATURE = _soll_signatur(_zq02001_modes_data())

# Soll-Signatur des ZQ06121 (2026-08-05). Hier geht es NICHT um vertauschte
# Attribute wie beim ZQ02001, sondern um eine reine UMBENENNUNG: der Vorbehalt
# „(ungeprueft)" faellt weg, nachdem David die Kanalreihenfolge am Geraet
# nachgesehen hat. Dass die Signatur das ueberhaupt bemerkt, liegt daran, dass
# `_mode_attr_signature` den Modusnamen als Dict-SCHLUESSEL fuehrt — waere sie
# nur eine Attribut-Liste, bliebe der alte Name in jeder befuellten DB stehen.
_ZQ06121_SIGNATURE = _soll_signatur(_zq06121_modes_data())

# Soll-Signatur des Spider (2026-06-16): zwei separate Tilts (Bar L/R) statt
# Pan/Tilt. Aeltere DBs (CH1=pan) werden in-place migriert.
_EURON10_SIGNATURE = _soll_signatur(_fog_hazer_modes_data())

_SPIDER14_SIGNATURE = _soll_signatur(_spider_modes_data())


def _ensure_panel_geometrie(s, short_name: str, modes_data) -> bool:
    """VIZ-50a: traegt die hinterlegte Rasterform in eine BEREITS BEFUELLTE
    Bibliothek nach. Liefert True, wenn etwas geaendert wurde.

    ★ Ohne diesen Nachtrag kaeme die Geometrie ausschliesslich in einer frisch
    angelegten fixtures.db an. `ensure_builtins` baut ein vorhandenes Profil naemlich
    nur dann neu, wenn die ATTRIBUT-Signatur abweicht (`_mode_attr_signature`) —
    und eine Rasterform steht in keinem Attribut. Auf einem gewachsenen Rechner
    (gemessen: 1789 Profile, 5120 Modi) waere das Feld also dauerhaft 0 geblieben
    und der ZQ06121 im 3D weiter ein 7x7-Quadrat statt einer 12x4-Leiste.

    ★★ Nur ERGAENZEND, nie ueberschreibend: ein Modus, der bereits eine Form
    traegt, bleibt unangetastet. Sonst wuerde eine spaetere Korrektur des Nutzers
    bei jedem Programmstart still zurueckgesetzt. Kanaele/Ranges fasst die
    Funktion nicht an — im Gegensatz zum Signatur-Weg, der die Modi verwirft.

    ★★★ CDX-52: dasselbe gilt fuer die Rasterform der eigenen Weiss-Segmente
    (``white_rows``/``white_cols``). Sie kommt SPAETER dazu als die Pixelform,
    also gibt es befuellte Bibliotheken, in denen die eine Angabe schon steht
    und die andere noch fehlt — beide werden deshalb EINZELN geprueft. Waeren
    sie an einer gemeinsamen Bedingung gehaengt, bekaeme genau der Rechner, auf
    dem VIZ-50a schon gelaufen ist, die Weiss-Leiste nie: sein ZQ06121 traegt
    seit damals 4x12 und waere als „hat schon Geometrie" uebersprungen worden.
    """
    soll = {name: (grid, weiss)
            for name, _ch, grid, weiss in map(_mode_eintrag, modes_data)
            if grid != (0, 0) or weiss != (0, 0)}
    if not soll:
        return False
    prof = s.execute(
        select(FixtureProfile)
        .options(selectinload(FixtureProfile.modes))
        .where(FixtureProfile.short_name == short_name,
               FixtureProfile.source == "builtin")
    ).scalars().first()
    if prof is None:
        return False
    geaendert = False
    for mode in prof.modes:
        eintrag = soll.get(mode.name)
        if eintrag is None:
            continue
        for (f_rows, f_cols), wert in zip(
                (("grid_rows", "grid_cols"), ("white_rows", "white_cols")),
                eintrag):
            if wert == (0, 0):
                continue
            if int(getattr(mode, f_rows) or 0) or int(getattr(mode, f_cols) or 0):
                continue                       # Nutzer-/Bestandswert bleibt
            setattr(mode, f_rows, wert[0])
            setattr(mode, f_cols, wert[1])
            geaendert = True
    return geaendert


def _ensure_wheel_ranges(s, short_name: str, modes_data) -> bool:
    """X-3: Ruestet die Farb-/Gobo-Rad-Slots eines generischen MH-Profils nach,
    falls eine aeltere DB die Wheels noch ohne Ranges hat (vorher kein Slot-Tile,
    nur ein nackter Fader). Baut die Modi in-place neu (Profil-ID bleibt stabil)."""
    prof = s.execute(
        select(FixtureProfile)
        .options(selectinload(FixtureProfile.modes)
                 .selectinload(FixtureMode.channels)
                 .selectinload(FixtureChannel.ranges))
        .where(FixtureProfile.short_name == short_name,
               FixtureProfile.source == "builtin")
    ).scalars().first()
    if prof is None:
        return False
    needs = any(
        ch.attribute in ("color_wheel", "gobo_wheel") and not ch.ranges
        for mode in prof.modes for ch in mode.channels
    )
    if not needs:
        return False
    prof.modes.clear()          # cascade loescht Kanaele + Ranges
    s.flush()
    _add_modes(s, prof, modes_data)
    return True


def ensure_builtins():
    """Ruestet einzelne mitgelieferte Profile nach, falls eine bereits befuellte
    (aeltere) DB sie noch nicht hat (M1.1), und aktualisiert veraltete builtin-
    Profile in-place. Idempotent — erzeugt keine Duplikate, die Profil-ID bleibt
    stabil (gepatchte Fixtures referenzieren fixture_profile_id).
    Wird bei jedem engine()-Aufbau aufgerufen."""
    with Session(engine()) as s:
        changed = _ensure_builtins_in(s)
        if _abgleich_faellig():
            # FM-50: nur wenn der gestempelte Code-Stand nicht der aktuelle ist —
            # sonst kostete jeder Start (und jeder Testprozess) ~0,7 s.
            soll = _code_stand()
            if _FRISCH_GESEEDET or _stand_lesen(s) != soll:
                if not _FRISCH_GESEEDET:
                    _builtins_abgleichen(s)
                _stand_schreiben(s, soll)
                changed = True
            if _qlc_korrektur(s):
                changed = True
        if _bibliothek_faellig():
            # FM-56: die eigene Bibliothek (fixtures/bibliothek/*.json) als
            # source='lightos'. Einmal je Engine, und auch dann nur, wenn sich
            # eine Datei seit dem letzten Lauf in dieser DB geaendert hat.
            # Review FM-56: eine kaputte Datei darf den Start nie abbrechen —
            # `einspielen` verbucht Fehler je Datei; das hier ist das Netz
            # fuer alles darueber (Stempel-Tabelle, Dateisystem).
            from .bibliothek_format import einspielen_wenn_noetig
            try:
                with s.begin_nested():
                    if einspielen_wenn_noetig(s):
                        changed = True
            except Exception as e:
                print(f"[fixture_db] Geraete-Bibliothek nicht eingespielt: "
                      f"{type(e).__name__}: {e}")
        if changed:
            s.commit()


_BIBLIOTHEK_FUER: object = None


def _bibliothek_faellig() -> bool:
    """Wie ``_abgleich_faellig``, aber eigener Merker: der FM-50-Gate hat ihn
    in diesem Aufruf schon verbraucht."""
    global _BIBLIOTHEK_FUER
    aktuell = _engine
    if aktuell is None or aktuell is _BIBLIOTHEK_FUER:
        return False
    _BIBLIOTHEK_FUER = aktuell
    return True


# ── FM-49: Attribut-Korrektur der schon importierten QLC+-Profile ─────────────
#: Hochzaehlen, wenn ``qxf_import.attribut_korrigieren`` neue Regeln bekommt.
QLC_KORREKTUR_VERSION = 1
#: Was die letzte Korrektur geaendert hat (Log/Tests).
LETZTE_QLC_KORREKTUR: list[str] = []


def _qlc_korrektur(s) -> bool:
    """Einmal je Regel-Version: importierte Profile mit der Import-Regel
    nachziehen. Nur Attribute, nie Kanalzahl/-folge (gepatchte Geraete bleiben)."""
    from sqlalchemy import text
    global LETZTE_QLC_KORREKTUR
    s.execute(text("CREATE TABLE IF NOT EXISTS qlc_korrektur (version INTEGER)"))
    row = s.execute(text("SELECT version FROM qlc_korrektur LIMIT 1")).first()
    if row and (row[0] or 0) >= QLC_KORREKTUR_VERSION:
        return False
    from src.core.database.qxf_import import bibliothek_reparieren
    LETZTE_QLC_KORREKTUR = bibliothek_reparieren(s)
    if LETZTE_QLC_KORREKTUR:
        print(f"[fixture_db] FM-49: {len(LETZTE_QLC_KORREKTUR)} Kanaele importierter "
              f"Profile neu zugeordnet (z. B. {LETZTE_QLC_KORREKTUR[0]})")
    s.execute(text("DELETE FROM qlc_korrektur"))
    s.execute(text("INSERT INTO qlc_korrektur (version) VALUES (:v)"),
              {"v": QLC_KORREKTUR_VERSION})
    return True


# ── FM-50: installierte Builtins an die Code-Fassung angleichen ──────────────
#
# ``_ensure_builtins_in`` traegt nur FEHLENDE Profile nach und kennt fuer eine
# Handvoll Profile handgepflegte Signatur-Migrationen. Reine Bereichsaenderungen
# (Strobe-/Farbrad-Werte) und neue Modi erreichten bestehende Installationen nie:
# gemessen am 2026-09-28 lagen 7 Modi hinter dem Code, darunter der ZQ01424 ohne
# Strobe-Bereiche (dort schrieb „Auf" 255 = Strobe schnell), der L2600 und die
# Dotz TPar; der 102-Kanal-Modus der Stairville MB5x5 fehlte ganz.

_CODE_BUILTINS: dict | None = None
_ABGLEICH_FUER: object = None
_FRISCH_GESEEDET = False


def _code_stand() -> str:
    """Fingerabdruck der Builtin-Definitionen: der Quelltext DIESES Moduls (hier
    stehen ``_seed`` und alle ``_add_*``). Aendert sich eine Definition, aendert
    sich der Stand — dann (und nur dann) laeuft der Abgleich einmal."""
    import hashlib
    datei = __file__ or ""
    kandidaten = [datei[:-1]] if datei.endswith(".pyc") else []
    kandidaten.append(datei)
    for pfad in kandidaten:
        try:
            with open(pfad, "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()[:16]
        except OSError:
            continue
    # XPLAT-47: im gefrorenen Windows-Build (PyInstaller) liegt kein Quelltext
    # neben dem Modul — ``__file__`` zeigt ins Leere. Frueher hiess das Stand
    # "" fuer immer: nach einem Update mit geaenderten Builtins lief der
    # Abgleich nie wieder. Rueckfall: der Bytecode des Moduls ueber seinen
    # Loader (aendert sich mit jeder Definitionsaenderung genauso).
    try:
        import marshal
        code = __loader__.get_code(__name__)  # type: ignore[name-defined]
        if code is not None:
            return "c" + hashlib.sha256(marshal.dumps(code)).hexdigest()[:15]
    except Exception:
        pass
    return ""


def _stand_lesen(s) -> str:
    from sqlalchemy import text
    s.execute(text("CREATE TABLE IF NOT EXISTS builtin_stand (stand TEXT)"))
    row = s.execute(text("SELECT stand FROM builtin_stand LIMIT 1")).first()
    return row[0] if row else ""


def _stand_schreiben(s, stand: str) -> None:
    from sqlalchemy import text
    s.execute(text("CREATE TABLE IF NOT EXISTS builtin_stand (stand TEXT)"))
    s.execute(text("DELETE FROM builtin_stand"))
    s.execute(text("INSERT INTO builtin_stand (stand) VALUES (:s)"), {"s": stand})
#: Was der letzte Abgleich getan bzw. bewusst NICHT getan hat (fuer Log/Tests).
LETZTER_ABGLEICH: dict = {"ergaenzt": [], "angeglichen": [], "strukturell": []}


def _profil_als_daten(prof) -> dict:
    out = {}
    for m in prof.modes:
        out[m.name] = {
            "kopf": (m.channel_count, m.description or "", m.grid_rows or 0, m.grid_cols or 0),
            "kanaele": [
                (c.channel_number, c.name, c.attribute, c.default_value, c.highlight_value,
                 bool(c.invert), c.resolution,
                 tuple(sorted((r.range_from, r.range_to, r.name, r.kind or "")
                              for r in c.ranges)))
                for c in sorted(m.channels, key=lambda c: c.channel_number)],
        }
    return out


def _code_builtins() -> dict:
    """Die eingebauten Profile, wie der CODE sie heute definiert —
    ``{kurzname: {modus: {"kopf": …, "kanaele": [...]}}}``. Einmal je Prozess in
    einer Speicher-DB gebaut (``_seed`` + ``_ensure_builtins_in``) und gemerkt."""
    global _CODE_BUILTINS
    if _CODE_BUILTINS is None:
        eng = create_engine("sqlite://")
        create_all_idempotent(eng)
        with Session(eng) as s:
            _seed(s)
            s.flush()
            _ensure_builtins_in(s)
            s.commit()
            profs = s.execute(
                select(FixtureProfile)
                .options(selectinload(FixtureProfile.modes)
                         .selectinload(FixtureMode.channels)
                         .selectinload(FixtureChannel.ranges))
                .where(FixtureProfile.source == "builtin")).scalars().all()
            _CODE_BUILTINS = {p.short_name: _profil_als_daten(p) for p in profs}
        eng.dispose()
    return _CODE_BUILTINS


def _abgleich_faellig() -> bool:
    """Einmal je Engine (Testsuiten rufen ``ensure_builtins`` hundertfach)."""
    global _ABGLEICH_FUER
    aktuell = _engine
    if aktuell is None or aktuell is _ABGLEICH_FUER:
        return False
    _ABGLEICH_FUER = aktuell
    return True


def _builtins_abgleichen(s) -> bool:
    """Installierte eingebaute Profile vorsichtig an die Code-Fassung angleichen.

    * **Modus fehlt** -> ergaenzen (beruehrt keine gepatchten Geraete).
    * **Gleiche Kanalliste** (Nummer + Attribut) -> Namen, Default/Highlight,
      Invert/Aufloesung und die Wertebereiche angleichen. Die DMX-Belegung
      gepatchter Geraete bleibt dabei unveraendert.
    * **Strukturell anders** -> NICHT still aendern (wuerde die DMX-Belegung
      gepatchter Geraete verschieben), nur melden (``LETZTER_ABGLEICH``, Log).

    Nur Profile mit ``source == 'builtin'``; eigene und importierte bleiben
    unberuehrt. Gibt zurueck, ob etwas geaendert wurde."""
    code = _code_builtins()
    bericht = {"ergaenzt": [], "angeglichen": [], "strukturell": []}
    profs = s.execute(
        select(FixtureProfile)
        .options(selectinload(FixtureProfile.modes)
                 .selectinload(FixtureMode.channels)
                 .selectinload(FixtureChannel.ranges))
        .where(FixtureProfile.source == "builtin")).scalars().all()
    changed = False
    for prof in profs:
        soll = code.get(prof.short_name)
        if not soll:
            continue
        ist = {m.name: m for m in prof.modes}
        for modus, d in soll.items():
            m = ist.get(modus)
            if m is None:
                cc, desc, gr, gc = d["kopf"]
                m = FixtureMode(name=modus, channel_count=cc, description=desc,
                                grid_rows=gr, grid_cols=gc)
                prof.modes.append(m)
                for (num, name, attr, dv, hv, inv, res, ranges) in d["kanaele"]:
                    ch = FixtureChannel(channel_number=num, name=name, attribute=attr,
                                        default_value=dv, highlight_value=hv,
                                        invert=inv, resolution=res)
                    for (a, b, rn, k) in ranges:
                        ch.ranges.append(ChannelRange(range_from=a, range_to=b,
                                                      name=rn, kind=k))
                    m.channels.append(ch)
                bericht["ergaenzt"].append(f"{prof.short_name} [{modus}]")
                changed = True
                continue
            kanaele = sorted(m.channels, key=lambda c: c.channel_number)
            if ([(c.channel_number, c.attribute) for c in kanaele]
                    != [(k[0], k[2]) for k in d["kanaele"]]):
                bericht["strukturell"].append(f"{prof.short_name} [{modus}]")
                continue
            geaendert = False
            for c, (num, name, attr, dv, hv, inv, res, ranges) in zip(kanaele, d["kanaele"]):
                if (c.name, c.default_value, c.highlight_value, bool(c.invert), c.resolution) != \
                        (name, dv, hv, inv, res):
                    c.name, c.default_value, c.highlight_value = name, dv, hv
                    c.invert, c.resolution = inv, res
                    geaendert = True
                ist_r = tuple(sorted((r.range_from, r.range_to, r.name, r.kind or "")
                                     for r in c.ranges))
                if ist_r != ranges:
                    c.ranges.clear()
                    for (a, b, rn, k) in ranges:
                        c.ranges.append(ChannelRange(range_from=a, range_to=b, name=rn, kind=k))
                    geaendert = True
            if geaendert:
                bericht["angeglichen"].append(f"{prof.short_name} [{modus}]")
                changed = True
    LETZTER_ABGLEICH.clear()
    LETZTER_ABGLEICH.update(bericht)
    if any(bericht.values()):
        print(f"[fixture_db] Builtin-Abgleich (FM-50): ergaenzt {bericht['ergaenzt']}, "
              f"angeglichen {bericht['angeglichen']}, strukturell nur gemeldet "
              f"{bericht['strukturell']}")
    return changed


def _ensure_builtins_in(s) -> bool:
    """Der Koerper von :func:`ensure_builtins` auf einer beliebigen Session —
    fehlende Builtins nachruesten + die handgepflegten Signatur-Migrationen.
    Herausgeloest (FM-50), damit dieselbe Logik auch die FRISCHE Code-Fassung in
    einer Speicher-DB aufbauen kann (:func:`_code_builtins`)."""
    changed = False
    have = {row[0] for row in s.execute(select(FixtureProfile.short_name))}
    if "ZQ01424" not in have:
        _add_zq01424(s, _get_or_create_mfr(s, "Generic", "GEN"))
        changed = True
    if "ZQ02001" not in have:
        _add_zq02001(s, _get_or_create_mfr(s, "U King", "UKING"))
        changed = True
    if "SPIDER14" not in have:
        _add_spider(s, _get_or_create_mfr(s, "U King", "UKING"))
        changed = True
    if "CONTIMH" not in have:
        _add_conti_mh(s, _get_or_create_mfr(s, "Conti", "CONTI"))
        changed = True
    if "SHARPY" not in have:                         # Clay Paky Sharpy (Beam)
        _add_claypaky_sharpy(s, _get_or_create_mfr(s, "Clay Paky", "CLAYPAKY"))
        changed = True
    if "KLEINCONTI" not in have:
        _add_klein_conti(s, _get_or_create_mfr(s, "Klein", "KLEIN"))
        changed = True
    if "PARTYLASER" not in have:
        _add_party_laser(s, _get_or_create_mfr(s, "Party Lights", "PARTYLT"))
        changed = True
    if "EUROGROSS" not in have:
        _add_eurolite_gross(s, _get_or_create_mfr(s, "Eurolite", "EURO"))
        changed = True
    if "EURON10" not in have:                       # FIX-FOG: Nebelmaschine
        _add_fog_hazer(s, _get_or_create_mfr(s, "Eurolite", "EURO"))
        changed = True
    if "FPQWH12X" not in have:
        _add_adj_flatpar(s, _get_or_create_mfr(s, "ADJ", "ADJ"))
        changed = True
    if "DOTZTPAR" not in have:
        _add_adj_dotz_tpar(s, _get_or_create_mfr(s, "ADJ", "ADJ"))
        changed = True
    if "L2600LASER" not in have:
        _add_ehaho_l2600(s, _get_or_create_mfr(s, "Ehaho", "EHAHO"))
        changed = True
    if "PANGFB4" not in have:
        _add_pangolin_fb4(s, _get_or_create_mfr(s, "Pangolin", "PANG"))
        changed = True
    if "MOVBAR4" not in have:                       # FM-5
        _add_mover_bar4(s, _get_or_create_mfr(s, "Generic", "GEN"))
        changed = True
    if "PARBAR4" not in have:                       # FM-5
        _add_par_bar4(s, _get_or_create_mfr(s, "Generic", "GEN"))
        changed = True
    if "ADJ5PXHEX" not in have:                      # Katalog Runde 2
        _add_adj_5px_hex(s, _get_or_create_mfr(s, "ADJ", "ADJ"))
        changed = True
    if "CBANDPIX" not in have:                       # Katalog Runde 2
        _add_chauvet_colorband_pix(s, _get_or_create_mfr(s, "Chauvet DJ", "CHAUVET"))
        changed = True
    if "FLATPRO7" not in have:                       # Katalog Runde 2
        _add_cameo_flatpro7(s, _get_or_create_mfr(s, "Cameo", "CAMEO"))
        changed = True
    if "STAIRB2408" not in have:                     # Katalog Runde 2
        _add_stairville_bar2408(s, _get_or_create_mfr(s, "Stairville", "STAIR"))
        changed = True
    if "HYDRA4000" not in have:                       # Katalog Runde 3
        _add_cameo_hydrabeam(s, _get_or_create_mfr(s, "Cameo", "CAMEO"))
        changed = True
    if "EVENTPARIP65" not in have:                    # Katalog Runde 3
        _add_varytec_event_par(s, _get_or_create_mfr(s, "Varytec", "VARYTEC"))
        changed = True
    if "ATOMIC3000" not in have:                      # Katalog Runde 4
        _add_martin_atomic3000(s, _get_or_create_mfr(s, "Martin", "MARTIN"))
        changed = True
    if "MACAURA" not in have:                         # Katalog Runde 4
        _add_martin_mac_aura(s, _get_or_create_mfr(s, "Martin", "MARTIN"))
        changed = True
    if "POINTE" not in have:                          # Katalog Runde 4
        _add_robe_pointe(s, _get_or_create_mfr(s, "Robe", "ROBE"))
        changed = True
    if "MEGAPNT" not in have:                         # FM-15: Robe MegaPointe
        _add_robe_megapointe(s, _get_or_create_mfr(s, "Robe", "ROBE"))
        changed = True
    if "MYTHOS" not in have:                          # FM-15: Clay Paky Mythos
        _add_claypaky_mythos(s, _get_or_create_mfr(s, "Clay Paky", "CLAYPAKY"))
    if "MAC700P" not in have:                         # FM-15: Martin MAC 700 Profile
        _add_martin_mac700_profile(s, _get_or_create_mfr(s, "Martin", "MARTIN"))
        changed = True
    if "SPIIDER" not in have:                         # FM-14: Pixel-Moving-Head
        _add_robe_spiider(s, _get_or_create_mfr(s, "Robe", "ROBE"))
        changed = True
    if "MATRIXPANEL" not in have:                     # FM-13: Pixel-Panel-Typ
        _add_generic_matrix_panel(s, _get_or_create_mfr(s, "Generic", "GEN"))
        changed = True
    if "DOTZMATRIX" not in have:                      # FM-13 Slice 2: reale Panels
        _add_adj_dotz_matrix(s, _get_or_create_mfr(s, "ADJ", "ADJ"))
        changed = True
    if "STAIRPP144" not in have:                      # FM-13 Slice 2: reale Panels
        _add_stairville_pp144(s, _get_or_create_mfr(s, "Stairville", "STAIR"))
        changed = True
    if "STAIRMB5X5" not in have:                      # Robins Blinder (2026-09-02)
        _add_stairville_mb5x5(s, _get_or_create_mfr(s, "Stairville", "STAIR"))
        changed = True
    if "ZQ06121" not in have:                         # Davids LED-Balken (2026-08-05)
        _add_uking_zq06121(s, _get_or_create_mfr(s, "U King", "UKING"))
        changed = True
    if "ZQ06121" in have:
        # Profil-Bestaetigung 2026-08-05: die Kanalreihenfolge ist am echten
        # Geraet nachgesehen, „(ungeprueft)" faellt aus beiden Modusnamen.
        # Reine Umbenennung — die Kanaele bleiben identisch; erkannt wird sie
        # nur, weil der Modusname der Schluessel der Signatur ist.
        prof = s.execute(
            select(FixtureProfile)
            .options(selectinload(FixtureProfile.modes)
                     .selectinload(FixtureMode.channels))
            .where(FixtureProfile.short_name == "ZQ06121",
                   FixtureProfile.source == "builtin")
        ).scalars().first()
        if prof is not None and _mode_attr_signature(prof) != _ZQ06121_SIGNATURE:
            prof.modes.clear()          # cascade loescht Kanaele + Ranges
            s.flush()
            _add_modes(s, prof, _zq06121_modes_data())
            changed = True
    if "ZQ02001" in have:
        # Profil-Korrektur 2026-06-09: Dimmer/Strobe waren vertauscht,
        # 9-Kanal-Modus hatte faelschlich Fine-Kanaele statt FX/Reset.
        prof = s.execute(
            select(FixtureProfile)
            .options(selectinload(FixtureProfile.modes)
                     .selectinload(FixtureMode.channels))
            .where(FixtureProfile.short_name == "ZQ02001",
                   FixtureProfile.source == "builtin")
        ).scalars().first()
        if prof is not None and _mode_attr_signature(prof) != _ZQ02001_SIGNATURE:
            prof.modes.clear()          # cascade loescht Kanaele + Ranges
            s.flush()
            _add_modes(s, prof, _zq02001_modes_data())
            changed = True
    if "SPIDER14" in have:
        # Profil-Umstellung 2026-06-16: CH1/CH2 = zwei separate Tilts (Bar L/R)
        # statt Pan/Tilt (Mehrkopf, X-6). Aeltere DB (CH1=pan) in-place migrieren.
        prof = s.execute(
            select(FixtureProfile)
            .options(selectinload(FixtureProfile.modes)
                     .selectinload(FixtureMode.channels))
            .where(FixtureProfile.short_name == "SPIDER14",
                   FixtureProfile.source == "builtin")
        ).scalars().first()
        if prof is not None and _mode_attr_signature(prof) != _SPIDER14_SIGNATURE:
            prof.modes.clear()
            s.flush()
            _add_modes(s, prof, _spider_modes_data())
            changed = True
    if "EURON10" in have:
        # CDX-07: alte DBs (seit FIX-FOG) haben den Lüfter-Kanal des 2-Kanal-
        # Modus faelschlich als `dimmer` -> der Programmer dedupliziert beide
        # `dimmer`-Kanaele zu EINEM Regler, der Lüfter ist nicht getrennt
        # steuerbar. In-place auf `fan` migrieren (Signatur-Abgleich).
        prof = s.execute(
            select(FixtureProfile)
            .options(selectinload(FixtureProfile.modes)
                     .selectinload(FixtureMode.channels))
            .where(FixtureProfile.short_name == "EURON10",
                   FixtureProfile.source == "builtin")
        ).scalars().first()
        if prof is not None and _mode_attr_signature(prof) != _EURON10_SIGNATURE:
            prof.modes.clear()
            s.flush()
            _add_modes(s, prof, _fog_hazer_modes_data())
            changed = True
    # VIZ-50a: Rasterform der Pixel-Panels in bestehende DBs nachtragen.
    # NACH den Signatur-Bloecken oben: hat einer davon die Modi neu gebaut,
    # tragen sie die Form schon und der Nachtrag findet nichts mehr zu tun.
    for _kurz, _daten in (("MATRIXPANEL", _matrix_panel_modes_data()),
                          ("DOTZMATRIX", _dotz_matrix_modes_data()),
                          ("STAIRPP144", _stairville_pp144_modes_data()),
                          ("STAIRMB5X5", _stairville_mb5x5_modes_data()),
                          ("ZQ06121", _zq06121_modes_data())):
        if _ensure_panel_geometrie(s, _kurz, _daten):
            changed = True
    # X-3: generische MH-Spots mit Farb-/Gobo-Rad-Slots nachruesten
    if _ensure_wheel_ranges(s, "MH8", _mh8_modes_data()):
        changed = True
    if _ensure_wheel_ranges(s, "MH16", _mh16_modes_data()):
        changed = True
    return changed


def _seed(s: Session):
    # ── Generic ──────────────────────────────────────────────────────────────
    generic = Manufacturer(name="Generic", short_name="GEN")
    s.add(generic)

    _add_fixture(s, generic, "Dimmer 1ch", "DIM1", "dimmer", 0, [
        ("1-Kanal", [
            ("Dimmer", "intensity", 0, 255),
        ]),
    ])
    _add_fixture(s, generic, "Dimmer 4ch", "DIM4", "dimmer", 0, [
        ("4-Kanal", [
            ("Dimmer 1", "intensity", 0, 255),
            ("Dimmer 2", "intensity", 0, 255),
            ("Dimmer 3", "intensity", 0, 255),
            ("Dimmer 4", "intensity", 0, 255),
        ]),
    ])
    _add_fixture(s, generic, "LED PAR RGB 3ch", "PAR3", "par", 40, [
        ("3-Kanal RGB", [
            ("Rot",   "color_r", 0, 255),
            ("Grün",  "color_g", 0, 255),
            ("Blau",  "color_b", 0, 255),
        ]),
    ])
    _add_fixture(s, generic, "LED PAR RGBA 4ch", "PAR4", "par", 50, [
        ("4-Kanal RGBA", [
            ("Rot",   "color_r", 0, 255),
            ("Grün",  "color_g", 0, 255),
            ("Blau",  "color_b", 0, 255),
            ("Amber", "color_a", 0, 255),
        ]),
    ])
    _add_fixture(s, generic, "LED PAR RGBW 4ch", "PARW", "par", 50, [
        ("4-Kanal RGBW", [
            ("Rot",   "color_r", 0, 255),
            ("Grün",  "color_g", 0, 255),
            ("Blau",  "color_b", 0, 255),
            ("Weiß",  "color_w", 0, 255),
        ]),
    ])
    _add_fixture(s, generic, "LED PAR RGBWA 5ch", "PAR5", "par", 60, [
        ("5-Kanal RGBWA", [
            ("Rot",   "color_r", 0, 255),
            ("Grün",  "color_g", 0, 255),
            ("Blau",  "color_b", 0, 255),
            ("Weiß",  "color_w", 0, 255),
            ("Amber", "color_a", 0, 255),
        ]),
    ])
    _add_fixture(s, generic, "LED PAR Dimmer+RGB 4ch", "PARD", "par", 50, [
        ("4-Kanal Dimmer+RGB", [
            ("Dimmer", "intensity", 0, 255),
            ("Rot",    "color_r",  0, 255),
            ("Grün",   "color_g",  0, 255),
            ("Blau",   "color_b",  0, 255),
        ]),
    ])
    _add_fixture(s, generic, "Moving Head Spot 8ch", "MH8", "moving_head", 150,
                 _mh8_modes_data())
    _add_fixture(s, generic, "Moving Head Spot 16ch", "MH16", "moving_head", 150,
                 _mh16_modes_data())
    _add_fixture(s, generic, "Moving Head Wash RGB 7ch", "MHW7", "moving_head", 120, [
        ("7-Kanal", [
            ("Pan",    "pan",      128, 128),
            ("Tilt",   "tilt",     128, 128),
            ("Dimmer", "intensity", 0,  255),
            ("Rot",    "color_r",   0,  255),
            ("Grün",   "color_g",   0,  255),
            ("Blau",   "color_b",   0,  255),
            ("Strobe", "shutter",   0,  0, _MH_SHUTTER_RANGES),
        ]),
    ])
    _add_fixture(s, generic, "Strobe 2ch", "STR2", "strobe", 300, [
        ("2-Kanal", [
            ("Dimmer",    "intensity", 0, 255),
            ("Frequenz",  "shutter",   0, 0),
        ]),
    ])
    _add_fixture(s, generic, "LED Bar 12ch", "BAR12", "led_bar", 80, [
        ("12-Kanal (4x RGB)", [
            ("Seg.1 Rot",  "color_r", 0, 255),
            ("Seg.1 Grün", "color_g", 0, 255),
            ("Seg.1 Blau", "color_b", 0, 255),
            ("Seg.2 Rot",  "color_r", 0, 255),
            ("Seg.2 Grün", "color_g", 0, 255),
            ("Seg.2 Blau", "color_b", 0, 255),
            ("Seg.3 Rot",  "color_r", 0, 255),
            ("Seg.3 Grün", "color_g", 0, 255),
            ("Seg.3 Blau", "color_b", 0, 255),
            ("Seg.4 Rot",  "color_r", 0, 255),
            ("Seg.4 Grün", "color_g", 0, 255),
            ("Seg.4 Blau", "color_b", 0, 255),
        ]),
    ])

    # ── Chauvet ───────────────────────────────────────────────────────────────
    chauvet = Manufacturer(name="Chauvet DJ", short_name="CHAUVET")
    s.add(chauvet)

    _add_fixture(s, chauvet, "SlimPAR 64", "SLIM64", "par", 18, [
        ("3-Kanal RGB", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
        ]),
        ("6-Kanal", [
            ("Dimmer", "intensity", 0, 255),
            ("Rot",    "color_r",   0, 255),
            ("Grün",   "color_g",   0, 255),
            ("Blau",   "color_b",   0, 255),
            ("Strobe", "shutter",   0, 0),
            ("Makro",  "macro",     0, 0),
        ]),
    ])

    # ── Eurolite ──────────────────────────────────────────────────────────────
    eurolite = Manufacturer(name="Eurolite", short_name="EURO")
    s.add(eurolite)

    _add_fixture(s, eurolite, "LED PAR-64 COB RGB", "PAR64C", "par", 60, [
        ("3-Kanal RGB", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
        ]),
        ("4-Kanal D+RGB", [
            ("Dimmer", "intensity", 0, 255),
            ("Rot",    "color_r",   0, 255),
            ("Grün",   "color_g",   0, 255),
            ("Blau",   "color_b",   0, 255),
        ]),
    ])
    _add_eurolite_gross(s, eurolite)
    _add_fog_hazer(s, eurolite)

    # ── ADJ (American DJ) ─────────────────────────────────────────────────────
    adj = Manufacturer(name="ADJ", short_name="ADJ")
    s.add(adj)

    _add_fixture(s, adj, "Mega Par Profile Plus", "MEGAPAR+", "par", 24, [
        ("6-Kanal RGBWA+UV", [
            ("Rot",   "color_r",  0, 255),
            ("Grün",  "color_g",  0, 255),
            ("Blau",  "color_b",  0, 255),
            ("Weiß",  "color_w",  0, 255),
            ("Amber", "color_a",  0, 255),
            ("UV",    "color_uv", 0, 255),
        ]),
    ])
    _add_adj_flatpar(s, adj)
    _add_adj_dotz_tpar(s, adj)

    # ── Generic Stage Light CQ6136 ────────────────────────────────────────────
    # Tested and confirmed working via Enttec Pro DMX
    _add_fixture(s, generic, "Stage Light CQ6136", "CQ6136", "par", 36, [
        ("6-Kanal RGBWAUV", [
            ("Rot",   "color_r",  0, 255),
            ("Grün",  "color_g",  0, 255),
            ("Blau",  "color_b",  0, 255),
            ("Weiß",  "color_w",  0, 255),
            ("Amber", "color_a",  0, 255),
            ("UV",    "color_uv", 0, 255),
        ]),
        ("7-Kanal D+RGBWAUV", [
            ("Dimmer", "intensity", 0, 255),
            ("Rot",    "color_r",   0, 255),
            ("Grün",   "color_g",   0, 255),
            ("Blau",   "color_b",   0, 255),
            ("Weiß",   "color_w",   0, 255),
            ("Amber",  "color_a",   0, 255),
            ("UV",     "color_uv",  0, 255),
        ]),
        ("3-Kanal RGB", [
            ("Rot",  "color_r", 0, 255),
            ("Grün", "color_g", 0, 255),
            ("Blau", "color_b", 0, 255),
        ]),
    ])

    # ── FM-5: Generische Multi-Head-Bars (par_bar / mover_bar patchbar) ───────
    _add_mover_bar4(s, generic)
    _add_par_bar4(s, generic)

    # ── Echte Strahler des Nutzers: ZQ01424 (PAR) + ZQ02001 (Moving Head) ─────
    _add_zq01424(s, generic)
    uking = Manufacturer(name="U King", short_name="UKING")
    s.add(uking)
    _add_zq02001(s, uking)
    _add_spider(s, uking)

    # ── Weitere Strahler des Nutzers (Dani-Sammlung) ──────────────────────────
    conti = Manufacturer(name="Conti", short_name="CONTI")
    s.add(conti)
    _add_conti_mh(s, conti)
    claypaky = Manufacturer(name="Clay Paky", short_name="CLAYPAKY")
    s.add(claypaky)
    _add_claypaky_sharpy(s, claypaky)
    klein = Manufacturer(name="Klein", short_name="KLEIN")
    s.add(klein)
    _add_klein_conti(s, klein)
    party = Manufacturer(name="Party Lights", short_name="PARTYLT")
    s.add(party)
    _add_party_laser(s, party)

    # ── Ehaho ────────────────────────────────────────────────────────────────
    ehaho = Manufacturer(name="Ehaho", short_name="EHAHO")
    s.add(ehaho)
    _add_ehaho_l2600(s, ehaho)

    # ── Pangolin ─────────────────────────────────────────────────────────────
    pangolin = Manufacturer(name="Pangolin", short_name="PANG")
    s.add(pangolin)
    _add_pangolin_fb4(s, pangolin)

    # ── Katalog-Erweiterung Runde 2: gaengige Wash-/Matrix-Scheinwerfer + Bars ─
    # (adj/chauvet-Variablen von oben wiederverwenden; Cameo/Stairville neu.)
    _add_adj_5px_hex(s, adj)
    _add_chauvet_colorband_pix(s, chauvet)
    cameo = Manufacturer(name="Cameo", short_name="CAMEO")
    s.add(cameo)
    _add_cameo_flatpro7(s, cameo)
    stairville = Manufacturer(name="Stairville", short_name="STAIR")
    s.add(stairville)
    _add_stairville_bar2408(s, stairville)

    # ── Katalog-Erweiterung Runde 3 (2026-07-18): reale Nutzer-Geraete ────────
    # Cameo HYDRABEAM 4000 RGBW (4-Kopf-Moving-Beam) + Varytec Event PAR IP65
    # 4in1 (IP65-RGBW-PAR). Charts gegen Hersteller-Manual verifiziert.
    _add_cameo_hydrabeam(s, cameo)          # 'cameo'-Manufacturer von oben wiederverwenden
    varytec = Manufacturer(name="Varytec", short_name="VARYTEC")
    s.add(varytec)
    _add_varytec_event_par(s, varytec)

    # ── Katalog-Erweiterung Runde 4 (2026-07-19): namhafte Profi-Flaggschiffe ──
    # Martin Atomic 3000 DMX (Strobe/Blinder) + Robe Pointe (Beam/Spot 16ch) +
    # Martin MAC Aura (RGBW-Wash 14ch). Charts gegen QLC+ .qxf + Hersteller-
    # Protokoll/OFL verifiziert; alle nutzen bestehende 3D-Modelle (Reuse).
    martin = Manufacturer(name="Martin", short_name="MARTIN")
    s.add(martin)
    _add_martin_atomic3000(s, martin)
    _add_martin_mac_aura(s, martin)
    _add_martin_mac700_profile(s, martin)                # FM-15 (erste Iris)
    robe = Manufacturer(name="Robe", short_name="ROBE")
    s.add(robe)
    _add_robe_pointe(s, robe)
    _add_robe_megapointe(s, robe)                        # FM-15
    _add_robe_spiider(s, robe)                           # FM-14 (Pixel-Kopf)
    _add_claypaky_mythos(s, claypaky)                    # FM-15

    # ── FM-13: LED-Matrix/Pixel-Panel als eigener Fixture-Typ ─────────────────
    _add_generic_matrix_panel(s, generic)
    # FM-13 Slice 2: benannte reale Panels (Hersteller sind oben schon angelegt).
    _add_adj_dotz_matrix(s, adj)
    _add_stairville_pp144(s, stairville)
    # Robins Matrix-Blinder (2026-09-02) — 5x5 RGBWW, Thomann Art. 494410.
    _add_stairville_mb5x5(s, stairville)
    # ★ Davids LED-Balken stand zunaechst NUR im Backfill von `ensure_builtins`
    # und fehlte hier. Sichtbar geworden ist das erst durch den Profil-Test:
    # `frische_library` seedet ueber genau diese Funktion, das Profil war dort
    # also gar nicht vorhanden. Jedes Builtin gehoert an BEIDE Stellen — hier
    # fuer die Erstbefuellung, oben im Backfill fuer bestehende Datenbanken.
    _add_uking_zq06121(s, uking)
