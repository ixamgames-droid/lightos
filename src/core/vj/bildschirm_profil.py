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

**VJ-5 — Clip-Modi** (``"2x2 Clip"`` usw.): dieselben Kanaele wie der
VJ-1-Modus, danach ANGEHAENGT je Bereich ``vj_clip`` und ``vj_overlay``
(Platz der Clip-Bank, 0 = aus). Die VJ-1-Modi bleiben Kanal fuer Kanal
unveraendert: ein gepatchter Bildschirm haengt an Profil + Modusname, und
seine Kanalzahl steht im Patch. Wuerde ``"2x2"`` laenger, ragte er auf
einem anderen Rechner (frische Bibliothek) in das naechste Geraet hinein.
Die angehaengten Kanaele liegen hinter dem letzten ``color_r``-Anker; die
Kopf-Karte (FM-17) nimmt sie deshalb nicht auf, und ein Kopf adressiert sie
ueber die Vorkommens-Zaehlung — Bereich k = ``vj_clip``/``vj_clip#k``,
genau wie alle anderen Bereichs-Attribute.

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

#: VJ-5: je Bereich angehaengte Kanaele der Clip-Modi (hinter ALLEN
#: Bereichen, je Bereich in dieser Reihenfolge). NUR ANHAENGEN.
CLIP_ATTRS: tuple[str, ...] = ("vj_clip", "vj_overlay")
#: Namenszusatz der Clip-Modi (``"2x2 Clip"``).
CLIP_ZUSATZ = " Clip"
#: Hoechster Platz der Clip-Bank (Kanalwert = Platz, 0 = aus).
BANK_PLAETZE = 255

#: Textplaetze je Bildschirm.
TEXT_PLAETZE = 16

#: Darstellungen des Textes (Kanal ``vj_textart``, Stufen zu je 8).
#: NUR ANHAENGEN.
TEXTARTEN: tuple[tuple[str, str], ...] = (
    ("mitte", "Fest in der Mitte"),
    ("lauf", "Laufschrift"),
    ("puls", "Pulsierend im Takt"),
    ("blinken", "Blinken im Takt"),
    # VJ-20: Drehen (Voreinstellungen in ``drehung.VOREINSTELLUNGEN``).
    # Werte 32 … 191; das Tempo regelt zusaetzlich ``vj_tempo``.
    ("dreh_z", "Drehen Z: 1 U je 4 Beats"),
    ("dreh_z_rueck", "Drehen Z rückwärts: 1 U je 4 Beats"),
    ("dreh_z_bounce", "Drehen Z Bounce: ¼ U je Beat"),
    ("dreh_z_schritt", "Drehen Z ruckartig: ¼ U je Beat"),
    ("dreh_z_pendel", "Pendeln Z: ±30°, Umkehr je Beat"),
    ("dreh_x", "Kippen X: 1 U je 4 Beats"),
    ("dreh_x_bounce", "Kippen X Bounce: ½ U je Beat"),
    ("dreh_x_pendel", "Pendeln X: ±45°, Umkehr je Beat"),
    ("dreh_y", "Drehtür Y: 1 U je 4 Beats"),
    ("dreh_y_rueck", "Drehtür Y rückwärts: 1 U je 4 Beats"),
    ("dreh_y_bounce", "Drehtür Y Bounce: ½ U je Beat"),
    ("dreh_y_schritt", "Drehtür Y ruckartig: ½ U je Beat"),
    ("dreh_y_pendel", "Pendeln Y: ±45°, Umkehr je Beat"),
    ("dreh_xy", "Taumeln X+Y: 1 U je 8 Beats"),
    ("dreh_xy_bounce", "Taumeln X+Y Bounce: ¼ U je Beat"),
    ("dreh_xy_pendel", "Wackeln X+Y: ±25°, 4 Beats"),
    ("dreh_z_frei", "Drehen Z frei: 20 U/min"),
    ("dreh_y_frei", "Drehtür Y frei: 20 U/min"),
    ("dreh_xyz_frei", "Kreisel X+Y+Z frei: 12 U/min"),
    ("dreh_z_beat", "Drehen Z: 1 U je Beat"),
)

TYP = "screen"
VIZ_MODELL = "screen"
HERSTELLER = "LightOS"
MODELL = "Bildschirm (VJ)"
KURZNAME = "VJSCREEN"

#: Renderaufloesung: Standard und Deckel (Messung VJ-1a).
RENDER_STANDARD = (640, 360)
RENDER_MAX = (960, 540)

# VJ-17: Ausgabearten eines Bildschirms und Grenzen der Web-Ausgabe.
AUSGABE_MONITOR = "monitor"
AUSGABE_WEB = "web"
WEB_FPS_STANDARD = 25
WEB_FPS_MAX = 30          # der Renderer rechnet hoechstens 30 Bilder/s
WEB_QUALITAET_STANDARD = 70
WEB_QUALITAET_MIN = 20
WEB_QUALITAET_MAX = 95
WEB_VORLAUF_MAX = 1000    # ms

#: Kleinste und groesste Universumsnummer (wie ``patch_tabelle``).
UNIVERSUM_MIN, UNIVERSUM_MAX = 1, 32


def modus_name(zeilen: int, spalten: int, clip: bool = False) -> str:
    return f"{int(zeilen)}x{int(spalten)}" + (CLIP_ZUSATZ if clip else "")


def kanalzahl(zeilen: int, spalten: int, clip: bool = False) -> int:
    n = int(zeilen) * int(spalten)
    return 1 + n * len(BEREICH_ATTRS) + (n * len(CLIP_ATTRS) if clip else 0)


def modus_aus_name(mode_name, channel_count=None) -> tuple[int, int, bool]:
    """``"2x3"`` -> (2, 3, False), ``"2x3 Clip"`` -> (2, 3, True).
    Unbekannt: aus der Kanalzahl (VJ-1- und Clip-Modi), sonst 1x1 ohne Clip."""
    name = str(mode_name or "").strip().lower()
    clip = name.endswith(CLIP_ZUSATZ.strip().lower())
    if clip:
        name = name[:-len(CLIP_ZUSATZ.strip())].strip()
    try:
        z, s = (int(v) for v in name.split("x", 1))
        if (z, s) in RASTER:
            return z, s, clip
    except (TypeError, ValueError):
        pass
    if channel_count is not None:
        try:
            n = int(channel_count)
        except (TypeError, ValueError):
            n = -1
        for c in (False, True):
            for z, s in RASTER:
                if kanalzahl(z, s, c) == n:
                    return z, s, c
    return 1, 1, False


def ist_bildschirm(fx) -> bool:
    """Ist dieses (gepatchte) Geraet ein Bildschirm?"""
    return (getattr(fx, "fixture_type", "") or "").strip().lower() == TYP


def _stufen(namen, kind: str = "") -> list[dict]:
    return [{"range_from": i * STUFE, "range_to": i * STUFE + STUFE - 1,
             "name": n, "kind": kind} for i, n in enumerate(namen)]


def kanaele(zeilen: int, spalten: int, clip: bool = False) -> list[dict]:
    """Kanalliste eines Modus als Generator-Payload (1-basiert nummeriert).
    ``clip=True``: VJ-5-Modus — die VJ-1-Liste plus je Bereich ``vj_clip``
    und ``vj_overlay`` am Ende."""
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
    if clip:
        platz = [{"range_from": 0, "range_to": 0, "name": "Aus", "kind": ""},
                 {"range_from": 1, "range_to": BANK_PLAETZE,
                  "name": "Platz 1 … 255 der Clip-Bank", "kind": ""}]
        for k in range(int(zeilen) * int(spalten)):
            b = f"B{k + 1}"
            neu(f"{b} Clip", "vj_clip", 0, 0, list(platz))
            neu(f"{b} Overlay", "vj_overlay", 0, 0, list(platz))
    return ch


def profil_payload() -> dict:
    """Generator-Payload (``fixture_db.create_user_profile``) des Bildschirms."""
    return _payload(_modi())


def _modi() -> list[dict]:
    """Alle Modi: erst die VJ-1-Modi, dann die Clip-Modi (VJ-5)."""
    modi = []
    for clip in (False, True):
        for z, s in RASTER:
            kan = kanaele(z, s, clip)
            modi.append({"name": modus_name(z, s, clip), "channel_count": len(kan),
                         "grid_rows": z, "grid_cols": s, "channels": kan})
    return modi


def _payload(modi: list[dict]) -> dict:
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
                  "Text, Textart, Tempo; Modi „… Clip“ zusaetzlich je Bereich "
                  "Clip- und Overlay-Platz der Clip-Bank (VJ-5). Liegt in "
                  "einem eigenen Bildschirm-Universum, das nie auf ein "
                  "DMX-Kabel geht."),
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
    Idempotent. Einem vorhandenen Profil (angelegt vor VJ-5) werden nur die
    FEHLENDEN Modi angehaengt — vorhandene Modi, ihre Kanaele und eigene
    Aenderungen daran bleiben unberuehrt."""
    pid = profil_finden(engine)
    if pid is None:
        from src.core.database import fixture_db as fdb
        return int(fdb.create_user_profile(profil_payload(), engine=engine))
    _fehlende_modi_anhaengen(pid, engine)
    _textarten_nachziehen(pid, engine)
    return pid


def _textarten_nachziehen(pid: int, engine=None) -> int:
    """VJ-20: einem vorhandenen Profil die neuen Textart-Stufen (Drehen)
    an den ``vj_textart``-Kanaelen ANHAENGEN — nur dort, wo die Bereiche
    noch genau der Anfang der erzeugten Liste sind (eigene Aenderungen
    bleiben unberuehrt). Kanaele, Nummern und Kanalzahl aendern sich nie.
    Gibt die Zahl der ergaenzten Kanaele zurueck."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from src.core.database import fixture_db as fdb
    from src.core.database.models import ChannelRange, FixtureChannel, FixtureMode

    soll = [(r["range_from"], r["range_to"], r["name"])
            for r in _stufen([n for _s, n in TEXTARTEN])]
    eng = engine if engine is not None else fdb.engine()
    n = 0
    with Session(eng) as s:
        kanaele_ = s.execute(
            select(FixtureChannel).join(FixtureMode)
            .where(FixtureMode.fixture_id == int(pid),
                   FixtureChannel.attribute == "vj_textart")).scalars().all()
        for ch in kanaele_:
            ist = sorted((int(r.range_from), int(r.range_to), r.name or "")
                         for r in ch.ranges)
            if not ist or len(ist) >= len(soll) or ist != soll[:len(ist)]:
                continue
            for a, b, name in soll[len(ist):]:
                ch.ranges.append(ChannelRange(range_from=a, range_to=b,
                                              name=name, kind=""))
            n += 1
        if n:
            s.commit()
    if n:
        try:
            from src.core.app_state import clear_channel_cache
            clear_channel_cache()
        except Exception:
            pass
    return n


def _fehlende_modi_anhaengen(pid: int, engine=None) -> int:
    """Modi aus :func:`_modi`, die dem Profil ``pid`` fehlen, anhaengen.
    Gibt die Zahl der neuen Modi zurueck."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from src.core.database import fixture_db as fdb
    from src.core.database.models import FixtureMode, FixtureProfile

    eng = engine if engine is not None else fdb.engine()
    with Session(eng) as s:
        da = set(s.execute(select(FixtureMode.name)
                           .where(FixtureMode.fixture_id == int(pid))).scalars())
        fehlen = [m for m in _modi() if m["name"] not in da]
        if not fehlen:
            return 0
        prof = s.get(FixtureProfile, int(pid))
        if prof is None:
            return 0
        fdb._modi_schreiben(s, prof, {"modes": fehlen})
        s.commit()
    try:
        from src.core.app_state import clear_channel_cache
        clear_channel_cache()
    except Exception:
        pass
    return len(fehlen)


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
    #: VJ-5: Fang fuer Clip-Wechsel (Schluessel aus ``takt.FANG_RASTER``,
    #: Standard „Takt“ = naechste Eins) und Ueberblendung in Beats (0 = hart).
    fang: str = "takt"
    ueberblend_beats: float = 0.0
    #: VJ-12: eigener Ausgabeprozess — "" = Standard
    #: (:data:`PROZESS_STANDARD`), "an" oder "aus". Leer wird nicht
    #: gespeichert (alte Shows und alte Versionen sehen keinen Unterschied).
    prozess: str = ""
    #: VJ-17: Ausgabeart — "monitor" (Vollbildfenster, VJ-1e) oder "web"
    #: (Browser-Geraet ueber den Webserver, Seite /bildschirm/<fid>).
    ausgabe: str = AUSGABE_MONITOR
    #: VJ-17: hoechste Bildrate (fps) und JPEG-Qualitaet (%) der Web-Ausgabe.
    web_fps: int = WEB_FPS_STANDARD
    web_qualitaet: int = WEB_QUALITAET_STANDARD
    #: VJ-17: Takt-Vorlauf (ms) gegen die Latenz des Browser-Geraets — der
    #: Inhalt rechnet um so viel voraus (aendert nie Werte, nur die Phase).
    web_vorlauf_ms: int = 0
    #: VJ-7: Legato — ein Clip-Wechsel uebernimmt die Abspielposition des
    #: laufenden Clips (statt bei Beat 0 zu beginnen). Standard aus.
    legato: bool = False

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
        aus = BildschirmAngaben(
            monitor=str(self.monitor or "")[:80],
            breite_m=zahl(self.breite_m, 2.0, 0.05, 100.0),
            hoehe_m=zahl(self.hoehe_m, 1.125, 0.05, 100.0),
            render_b=rb, render_h=rh, texte=texte,
            schrift=str(self.schrift or "")[:80], textfarbe=farbe,
            weiss_grenze=int(round(zahl(self.weiss_grenze, 100, 0, 100))),
            fang=fang_schluessel(self.fang),
            ueberblend_beats=zahl(self.ueberblend_beats, 0.0, 0.0, 32.0),
            prozess=prozess_schluessel(self.prozess),
            ausgabe=(AUSGABE_WEB if str(self.ausgabe or "").strip().lower()
                     == AUSGABE_WEB else AUSGABE_MONITOR),
            web_fps=int(round(zahl(self.web_fps, WEB_FPS_STANDARD, 1, WEB_FPS_MAX))),
            web_qualitaet=int(round(zahl(self.web_qualitaet, WEB_QUALITAET_STANDARD,
                                         WEB_QUALITAET_MIN, WEB_QUALITAET_MAX))),
            web_vorlauf_ms=int(round(zahl(self.web_vorlauf_ms, 0, 0, WEB_VORLAUF_MAX))))
        aus.legato = self.legato is True or str(self.legato).strip().lower() in (
            "1", "true", "ja")
        return aus

    @property
    def ist_web(self) -> bool:
        return self.ausgabe == AUSGABE_WEB

    def als_json(self) -> str:
        n = self.normalisiert()
        d = {
            "version": 1, "monitor": n.monitor, "breite_m": n.breite_m,
            "hoehe_m": n.hoehe_m, "render_b": n.render_b,
            "render_h": n.render_h, "texte": n.texte, "schrift": n.schrift,
            "textfarbe": n.textfarbe, "weiss_grenze": n.weiss_grenze,
            "fang": n.fang, "ueberblend_beats": n.ueberblend_beats}
        if n.prozess:
            d["prozess"] = n.prozess
        # VJ-17: die Web-Angaben nur, wenn sie vom Standard abweichen — ein
        # Monitor-Bildschirm einer alten Show schreibt sich byte-gleich zurueck.
        if n.ausgabe != AUSGABE_MONITOR:
            d["ausgabe"] = n.ausgabe
        if n.web_fps != WEB_FPS_STANDARD:
            d["web_fps"] = n.web_fps
        if n.web_qualitaet != WEB_QUALITAET_STANDARD:
            d["web_qualitaet"] = n.web_qualitaet
        if n.web_vorlauf_ms:
            d["web_vorlauf_ms"] = n.web_vorlauf_ms
        # VJ-7: Legato nur, wenn an (alte Shows bleiben byte-gleich).
        if n.legato:
            d["legato"] = True
        return json.dumps(d, ensure_ascii=False, sort_keys=True)

    def eigener_prozess(self) -> bool:
        """VJ-12: laeuft dieser Bildschirm im eigenen Ausgabeprozess?
        Ein Web-Bildschirm (VJ-17) nie — er hat kein Fenster, sein Bild
        rendert der Sender in der App."""
        if self.ist_web:
            return False
        p = prozess_schluessel(self.prozess)
        return PROZESS_STANDARD if not p else p == "an"


#: VJ-12: Standard fuer „eigener Ausgabeprozess“ (Angabe leer). Bewusst AUS,
#: bis das Vollbild im Kindprozess an einem echten Beamer und unter Windows
#: geprueft ist (Backlog VJ-12, „Offen“). Je Bildschirm umschaltbar.
PROZESS_STANDARD = False


def prozess_schluessel(wert) -> str:
    """"an" | "aus" | "" (Standard)."""
    s = str(wert or "").strip().lower()
    return s if s in ("an", "aus") else ""


def fang_schluessel(wert) -> str:
    """Gueltiger Fang-Schluessel (``takt.FANG_RASTER``), sonst „takt“."""
    from .takt import FANG_RASTER
    s = str(wert or "").strip().lower()
    return s if s in FANG_RASTER else "takt"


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
              "texte", "schrift", "textfarbe", "weiss_grenze",
              "fang", "ueberblend_beats", "prozess", "ausgabe", "web_fps",
              "web_qualitaet", "web_vorlauf_ms", "legato"):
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
                       engine=None, clip: bool = False) -> int:
    """Einen Bildschirm patchen (Profil bei Bedarf anlegen). Gibt die fid
    zurueck. ``ValueError`` mit Begruendung, wenn es nicht geht (Raster
    unbekannt, Universum gemischt/voll, Adresse belegt). Ab 2 Bereichen
    entsteht die Kopfgruppe (``create_head_matrix_group``).

    ``clip=True`` (VJ-5, Standard im Bildschirm-Dialog): der Clip-Modus mit
    den angehaengten Kanaelen ``vj_clip``/``vj_overlay`` je Bereich."""
    from src.core.database.models import PatchedFixture

    if (int(zeilen), int(spalten)) not in RASTER:
        raise ValueError(f"Raster {zeilen}x{spalten} gibt es nicht — "
                         "möglich: " + ", ".join(modus_name(*r) for r in RASTER))
    n = kanalzahl(zeilen, spalten, clip)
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
        fixture_profile_id=pid, mode_name=modus_name(zeilen, spalten, clip),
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
             "vj_inhalt": dmx_bereich(voll.id)[0] if voll else STUFE,
             # VJ-5: kein Clip, sonst laege er ueber dem Weiss. Der Renderer
             # zeigt Weiss trotzdem sofort (ohne Fang) und behaelt den Clip.
             "vj_clip": 0, "vj_overlay": 0}
    groesst = max(z * s for z, s in RASTER)
    for k in range(1, groesst + 1):
        attrs[f"intensity#{k}"] = 255
    return attrs


def weiss_attrs_fuer(fx) -> dict[str, int]:
    """:func:`weiss_attrs` mit der Weiss-Grenze aus den Angaben des Geraets."""
    a = angaben_aus_json(getattr(fx, "bildschirm_angaben", "") or "")
    return weiss_attrs(a.weiss_grenze)
