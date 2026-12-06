"""VJ-1c: der Bildschirm als DMX-Geraet — Profil, Angaben, Patchen.

Ein Bildschirm (Monitor, Beamer, LED-Wand am HDMI) ist ein Geraet mit
``fixture_type='screen'`` in einem **Bildschirm-Universum**. Programmer,
Szenen, Cues, Effekte, Kopfgruppen, Grand-Master und BLACKOUT wirken dadurch
ohne eigene Steuerstrecke. Das Universum geht nie auf ein DMX-Kabel: der
``OutputManager`` sperrt es zentral (``setze_bildschirm_universen``).

Das Profil entsteht per Code (Muster FM-80, ``led_matrix.profil_payload``)
und liegt als eigenes Profil in der Bibliothek. ``matrix_angaben`` bleibt
leer — sonst behandelten Assistent, Import und Bibliotheksformat den
Bildschirm als LED-Matrix.

**Kanaele** (je Modus ein Raster ``Zeilen x Spalten``):

* Kanal 1: ``intensity`` = Master, Default 0 (startet dunkel wie eine Lampe).
* je Bereich, in dieser Reihenfolge: ``color_r``, ``color_g``, ``color_b``
  (Einfaerbung als Multiplikator, Default 255), ``intensity`` (Bereichs-
  Dimmer, Default 0), ``strobe``, ``vj_inhalt``, ``vj_text``,
  ``vj_textart``, ``vj_tempo`` (Default 128 = Takt).

★ Warum die Farbe VOR dem Bereichs-Dimmer steht: ``head_channel_map``
(FM-17) teilt die Kanaele an den ``color_r``-Ankern in Koepfe auf. Alles vor
dem ersten Anker ist geteilt (der Master), und der Dimmer eines Bereichs
muss hinter SEINEM Anker liegen — sonst gehoerte er zum vorigen Bereich.

Programmer-Schluessel (Vorkommens-Zaehlung, ``channel_occurrence_keys``):
Bereich k (0-basiert) traegt ``color_r`` bzw. ``color_r#k`` und
``intensity#(k+1)`` (``intensity`` ohne Nummer ist der Master).

Qt-frei; importiert ``app_state`` nicht auf Modulebene.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from .katalog import INHALTE, STUFE, dmx_bereich

#: Raster der Modi (Zeilen, Spalten). NUR ANHAENGEN — gepatchte Geraete
#: haengen am Modusnamen.
RASTER: tuple[tuple[int, int], ...] = (
    (1, 1), (1, 2), (2, 1), (2, 2), (2, 3), (3, 3), (4, 4))

#: Attribute je Bereich, in Kanalreihenfolge (siehe Modulkopf).
BEREICH_ATTRS: tuple[str, ...] = (
    "color_r", "color_g", "color_b", "intensity", "strobe",
    "vj_inhalt", "vj_text", "vj_textart", "vj_tempo")

#: Textplaetze je Bildschirm.
TEXT_PLAETZE = 16

#: Darstellungen des Textes (Kanal ``vj_textart``, Stufen zu je 8).
#: NUR ANHAENGEN.
TEXTARTEN: tuple[tuple[str, str], ...] = (
    ("mitte", "Fest in der Mitte"),
    ("lauf", "Laufschrift"),
    ("puls", "Pulsierend im Takt"),
    ("blinken", "Blinken im Takt"),
)

TYP = "screen"
VIZ_MODELL = "screen"
HERSTELLER = "LightOS"
MODELL = "Bildschirm (VJ)"
KURZNAME = "VJSCREEN"

#: Renderaufloesung: Standard und Deckel (Messung VJ-1a).
RENDER_STANDARD = (640, 360)
RENDER_MAX = (960, 540)

#: Kleinste und groesste Universumsnummer (wie ``patch_tabelle``).
UNIVERSUM_MIN, UNIVERSUM_MAX = 1, 32


def modus_name(zeilen: int, spalten: int) -> str:
    return f"{int(zeilen)}x{int(spalten)}"


def kanalzahl(zeilen: int, spalten: int) -> int:
    return 1 + int(zeilen) * int(spalten) * len(BEREICH_ATTRS)


def ist_bildschirm(fx) -> bool:
    """Ist dieses (gepatchte) Geraet ein Bildschirm?"""
    return (getattr(fx, "fixture_type", "") or "").strip().lower() == TYP


def _stufen(namen, kind: str = "") -> list[dict]:
    return [{"range_from": i * STUFE, "range_to": i * STUFE + STUFE - 1,
             "name": n, "kind": kind} for i, n in enumerate(namen)]


def kanaele(zeilen: int, spalten: int) -> list[dict]:
    """Kanalliste eines Modus als Generator-Payload (1-basiert nummeriert)."""
    ch: list[dict] = []

    def neu(name, attr, default=0, highlight=255, ranges=None):
        ch.append({"channel_number": len(ch) + 1, "name": name,
                   "attribute": attr, "default_value": default,
                   "highlight_value": highlight, "ranges": ranges or []})

    neu("Master-Dimmer", "intensity", 0, 255)
    inhalt_bereiche = [
        {"range_from": dmx_bereich(i.id)[0], "range_to": dmx_bereich(i.id)[1],
         "name": i.name, "kind": ""} for i in INHALTE]
    text_bereiche = _stufen(["Aus"] + [f"Text {n}" for n in
                                       range(1, TEXT_PLAETZE + 1)])
    text_bereiche.append({"range_from": (TEXT_PLAETZE + 1) * STUFE,
                          "range_to": 255, "name": "Aus", "kind": ""})
    for k in range(int(zeilen) * int(spalten)):
        b = f"B{k + 1}"
        neu(f"{b} Rot", "color_r", 255, 255)
        neu(f"{b} Grün", "color_g", 255, 255)
        neu(f"{b} Blau", "color_b", 255, 255)
        neu(f"{b} Dimmer", "intensity", 0, 255)
        neu(f"{b} Strobe", "strobe", 0, 0, [
            {"range_from": 0, "range_to": 9, "name": "Offen", "kind": "open"},
            {"range_from": 10, "range_to": 255,
             "name": "Strobe langsam → schnell", "kind": "strobe"}])
        neu(f"{b} Inhalt", "vj_inhalt", 0, 0, list(inhalt_bereiche))
        neu(f"{b} Text", "vj_text", 0, 0, list(text_bereiche))
        neu(f"{b} Textart", "vj_textart", 0, 0,
            _stufen([n for _s, n in TEXTARTEN]))
        neu(f"{b} Tempo", "vj_tempo", 128, 128, [
            {"range_from": 0, "range_to": 127, "name": "Langsamer (bis ¼)",
             "kind": ""},
            {"range_from": 128, "range_to": 128, "name": "Im Takt", "kind": ""},
            {"range_from": 129, "range_to": 255, "name": "Schneller (bis 4×)",
             "kind": ""}])
    return ch


def profil_payload() -> dict:
    """Generator-Payload (``fixture_db.create_user_profile``) des Bildschirms."""
    modi = []
    for z, s in RASTER:
        kan = kanaele(z, s)
        modi.append({"name": modus_name(z, s), "channel_count": len(kan),
                     "grid_rows": z, "grid_cols": s, "channels": kan})
    return {
        "manufacturer": HERSTELLER,
        "short_mfr": "LIGHTOS",
        "name": MODELL,
        "short_name": KURZNAME,
        "fixture_type": TYP,
        "viz_model": VIZ_MODELL,
        "power_w": 0,
        "notes": ("Bildschirm/Beamer als VJ-Ausgabe (VJ-1). Kanal 1 Master, "
                  "je Bereich Farbe (Multiplikator), Dimmer, Strobe, Inhalt, "
                  "Text, Textart, Tempo. Liegt in einem eigenen "
                  "Bildschirm-Universum, das nie auf ein DMX-Kabel geht."),
        "source": "user",
        "modes": modi,
    }


def profil_finden(engine=None) -> int | None:
    """ID des Bildschirm-Profils in der Bibliothek, falls schon angelegt."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from src.core.database import fixture_db as fdb
    from src.core.database.models import FixtureProfile

    eng = engine if engine is not None else fdb.engine()
    with Session(eng) as s:
        row = s.execute(
            select(FixtureProfile.id)
            .where(FixtureProfile.fixture_type == TYP,
                   FixtureProfile.short_name == KURZNAME)
            .order_by(FixtureProfile.id)).first()
    return int(row[0]) if row else None


def profil_sicherstellen(engine=None) -> int:
    """Bildschirm-Profil finden oder anlegen; gibt die Profil-ID zurueck.
    Idempotent: ein vorhandenes Profil wird nicht veraendert."""
    pid = profil_finden(engine)
    if pid is not None:
        return pid
    from src.core.database import fixture_db as fdb
    return int(fdb.create_user_profile(profil_payload(), engine=engine))


# ── Angaben am gepatchten Geraet (PatchedFixture.bildschirm_angaben) ────────

@dataclass
class BildschirmAngaben:
    #: Anschlussname des Monitors (QScreen.name(), z. B. "HDMI-1"). Bewusst
    #: kein Hersteller und keine Seriennummer (oeffentliche Show-Dateien).
    monitor: str = ""
    breite_m: float = 2.0
    hoehe_m: float = 1.125
    render_b: int = RENDER_STANDARD[0]
    render_h: int = RENDER_STANDARD[1]
    texte: list[str] = field(default_factory=lambda: [""] * TEXT_PLAETZE)
    schrift: str = ""
    textfarbe: str = "#ffffff"
    #: VJ-1e (Entscheidung 06.12.2026): „Alles Weiss“ zieht den Master
    #: hoechstens auf diesen Anteil (Prozent, Standard 100). Ein Beamer im
    #: Gesicht des Publikums darf so gedrosselt weiss werden.
    weiss_grenze: int = 100

    def normalisiert(self) -> BildschirmAngaben:
        def zahl(v, d, lo, hi):
            try:
                f = float(v)
            except (TypeError, ValueError):
                return d
            return d if f != f else max(lo, min(hi, f))

        texte = [str(t or "")[:200] for t in list(self.texte or [])[:TEXT_PLAETZE]]
        texte += [""] * (TEXT_PLAETZE - len(texte))
        rb = int(zahl(self.render_b, RENDER_STANDARD[0], 64, RENDER_MAX[0]))
        rh = int(zahl(self.render_h, RENDER_STANDARD[1], 36, RENDER_MAX[1]))
        farbe = str(self.textfarbe or "#ffffff")
        if not (len(farbe) == 7 and farbe.startswith("#")):
            farbe = "#ffffff"
        return BildschirmAngaben(
            monitor=str(self.monitor or "")[:80],
            breite_m=zahl(self.breite_m, 2.0, 0.05, 100.0),
            hoehe_m=zahl(self.hoehe_m, 1.125, 0.05, 100.0),
            render_b=rb, render_h=rh, texte=texte,
            schrift=str(self.schrift or "")[:80], textfarbe=farbe,
            weiss_grenze=int(round(zahl(self.weiss_grenze, 100, 0, 100))))

    def als_json(self) -> str:
        n = self.normalisiert()
        return json.dumps({
            "version": 1, "monitor": n.monitor, "breite_m": n.breite_m,
            "hoehe_m": n.hoehe_m, "render_b": n.render_b,
            "render_h": n.render_h, "texte": n.texte, "schrift": n.schrift,
            "textfarbe": n.textfarbe, "weiss_grenze": n.weiss_grenze},
            ensure_ascii=False, sort_keys=True)


def angaben_aus_json(text) -> BildschirmAngaben:
    """``PatchedFixture.bildschirm_angaben`` lesen. Leer/kaputt -> Standard.
    Unbekannte Schluessel (neuere Version) werden ignoriert. Nie werfen."""
    try:
        d = json.loads(text) if text else {}
    except (TypeError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    a = BildschirmAngaben()
    for k in ("monitor", "breite_m", "hoehe_m", "render_b", "render_h",
              "texte", "schrift", "textfarbe", "weiss_grenze"):
        if k in d:
            setattr(a, k, d[k])
    if not isinstance(a.texte, list):
        a.texte = []
    return a.normalisiert()


# ── Bildschirm-Universen ─────────────────────────────────────────────────────

def bildschirm_universen(fixtures) -> set[int]:
    """Universen, in denen ein Bildschirm gepatcht ist (nur DMX-Geraete)."""
    out: set[int] = set()
    for f in fixtures or ():
        if ist_bildschirm(f) and (getattr(f, "protocol", "dmx") or "dmx") == "dmx":
            try:
                out.add(int(f.universe))
            except (TypeError, ValueError):
                continue
    return out


def mischung_grund(fixtures, universum: int, neu_ist_bildschirm: bool,
                   exclude_fid: int = -1) -> str:
    """Leerer Text = erlaubt. Sonst der Satz, warum nicht: Bildschirme und
    Lampen teilen sich nie ein Universum (das Bildschirm-Universum geht nie
    auf ein Kabel — eine Lampe darin bliebe stumm dunkel)."""
    try:
        u = int(universum)
    except (TypeError, ValueError):
        return ""
    for f in fixtures or ():
        if getattr(f, "fid", None) == exclude_fid:
            continue
        if (getattr(f, "protocol", "dmx") or "dmx") != "dmx":
            continue
        try:
            if int(f.universe) != u:
                continue
        except (TypeError, ValueError):
            continue
        if ist_bildschirm(f) != bool(neu_ist_bildschirm):
            if neu_ist_bildschirm:
                return (f"Universum {u} hat schon Lampen („{f.label}“) — ein "
                        "Bildschirm braucht ein eigenes Universum.")
            return (f"Universum {u} ist ein Bildschirm-Universum („{f.label}“) "
                    "— dort kann keine Lampe liegen, es geht nie auf ein Kabel.")
    return ""


def universum_vorschlag(state, kanaele_noetig: int) -> int | None:
    """Universum fuer einen neuen Bildschirm: zuerst ein vorhandenes
    Bildschirm-Universum mit Platz, sonst das hoechste freie Universum von
    32 abwaerts (keine Geraete, kein eingerichteter Ausgang). ``None`` = keins."""
    fixtures = list(state.get_patched_fixtures())
    bu = bildschirm_universen(fixtures)
    for u in sorted(bu):
        if _freie_adresse(fixtures, u, kanaele_noetig) is not None:
            return u
    belegt = {int(f.universe) for f in fixtures
              if (getattr(f, "protocol", "dmx") or "dmx") == "dmx"}
    om = getattr(state, "output_manager", None)
    for u in range(UNIVERSUM_MAX, UNIVERSUM_MIN - 1, -1):
        if u in belegt:
            continue
        try:
            if om is not None and om.sendet_wirklich(u):
                continue
        except Exception:
            pass
        return u
    return None


def _freie_adresse(fixtures, universum: int, n: int) -> int | None:
    belegt = sorted((int(f.address), int(f.address) + int(f.channel_count) - 1)
                    for f in fixtures if int(f.universe) == int(universum)
                    and (getattr(f, "protocol", "dmx") or "dmx") == "dmx")
    adr = 1
    for a, e in belegt:
        if adr + n - 1 < a:
            return adr
        adr = max(adr, e + 1)
    return adr if adr + n - 1 <= 512 else None


def bildschirm_patchen(state, zeilen: int = 2, spalten: int = 2, *,
                       universum: int | None = None, adresse: int | None = None,
                       label: str = "", angaben: BildschirmAngaben | None = None,
                       engine=None) -> int:
    """Einen Bildschirm patchen (Profil bei Bedarf anlegen). Gibt die fid
    zurueck. ``ValueError`` mit Begruendung, wenn es nicht geht (Raster
    unbekannt, Universum gemischt/voll, Adresse belegt). Ab 2 Bereichen
    entsteht die Kopfgruppe (``create_head_matrix_group``)."""
    from src.core.database.models import PatchedFixture

    if (int(zeilen), int(spalten)) not in RASTER:
        raise ValueError(f"Raster {zeilen}x{spalten} gibt es nicht — "
                         "möglich: " + ", ".join(modus_name(*r) for r in RASTER))
    n = kanalzahl(zeilen, spalten)
    if universum is None:
        universum = universum_vorschlag(state, n)
        if universum is None:
            raise ValueError("Kein freies Universum für den Bildschirm.")
    u = int(universum)
    if not UNIVERSUM_MIN <= u <= UNIVERSUM_MAX:
        raise ValueError(f"Universum {u} gibt es nicht ({UNIVERSUM_MIN} bis "
                         f"{UNIVERSUM_MAX}).")
    fixtures = list(state.get_patched_fixtures())
    grund = mischung_grund(fixtures, u, True)
    if grund:
        raise ValueError(grund)
    if adresse is None:
        adresse = _freie_adresse(fixtures, u, n)
        if adresse is None:
            raise ValueError(f"Universum {u} hat keinen Platz für {n} Kanäle.")
    adr = int(adresse)
    if adr < 1 or adr + n - 1 > 512:
        raise ValueError(f"{n} Kanäle passen ab Adresse {adr} nicht ins Universum.")
    if state.check_address_conflict(u, adr, n):
        raise ValueError(f"Universum {u}, Adressen {adr}–{adr + n - 1} sind "
                         "schon belegt.")
    pid = profil_sicherstellen(engine)
    fid = int(state.next_fid())
    state.add_fixture(PatchedFixture(
        fid=fid, label=(label or f"Bildschirm {fid}").strip(),
        fixture_profile_id=pid, mode_name=modus_name(zeilen, spalten),
        universe=u, address=adr, channel_count=n,
        manufacturer_name=HERSTELLER, fixture_name=MODELL, fixture_type=TYP,
        bildschirm_angaben=(angaben or BildschirmAngaben()).als_json()))
    fx = next((f for f in state.get_patched_fixtures() if f.fid == fid), None)
    if fx is not None and int(zeilen) * int(spalten) >= 2:
        try:
            state.create_head_matrix_group(fx)
        except Exception:
            pass
    return fid


def weiss_attrs(grenze_prozent: float = 100) -> dict[str, int]:
    """„Alles Weiss“ fuer einen Bildschirm (Entscheidung 06.12.2026: ein
    Beamer ist auch Lichtquelle): Master auf die Weiss-Grenze (Standard
    100 %), Bereichs-Dimmer voll, Farbe weiss, Inhalt Vollfarbe, Strobe offen,
    kein Text. Basis-Schluessel spiegeln auf alle Bereiche
    (``_apply_fixture_map``, X-6) — die Bereichs-Dimmer stehen deshalb
    ausdruecklich als ``intensity#1..#16`` drin, sonst wirkte die Grenze
    doppelt (Master x Bereich)."""
    from .katalog import nach_schluessel
    voll = nach_schluessel("vollfarbe")
    try:
        g = float(grenze_prozent)
    except (TypeError, ValueError):
        g = 100.0
    g = 100.0 if g != g else max(0.0, min(100.0, g))
    attrs = {"intensity": int(round(255 * g / 100.0)),
             "color_r": 255, "color_g": 255, "color_b": 255,
             "strobe": 0, "vj_text": 0,
             "vj_inhalt": dmx_bereich(voll.id)[0] if voll else STUFE}
    groesst = max(z * s for z, s in RASTER)
    for k in range(1, groesst + 1):
        attrs[f"intensity#{k}"] = 255
    return attrs


def weiss_attrs_fuer(fx) -> dict[str, int]:
    """:func:`weiss_attrs` mit der Weiss-Grenze aus den Angaben des Geraets."""
    a = angaben_aus_json(getattr(fx, "bildschirm_angaben", "") or "")
    return weiss_attrs(a.weiss_grenze)
