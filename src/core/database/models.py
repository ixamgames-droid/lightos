"""SQLAlchemy ORM-Modelle für Fixture-DB und Show-Daten."""
from __future__ import annotations
from sqlalchemy import (
    String, Integer, Boolean, ForeignKey, Text, Float, create_engine
)
from sqlalchemy.orm import (
    DeclarativeBase, Mapped, mapped_column, relationship, Session
)


class Base(DeclarativeBase):
    pass


#: FM-56: ``FixtureProfile.source``-Werte, die als MITGELIEFERT gelten —
#: ``builtin`` (Python-Tupel in ``fixture_db.py``) und ``lightos`` (Dateien der
#: eigenen Bibliothek, ``fixtures/bibliothek/``). Ueberall, wo „mitgeliefert vor
#: importiert/eigen“ entschieden wird (FM-43, Showbuilder, ``tools/_profil.py``,
#: QA-68), zaehlen beide gleich.
MITGELIEFERT_QUELLEN: tuple[str, ...] = ("builtin", "lightos")

#: FM-63: ``FixtureProfile.source``-Werte, die ein mitgeliefertes LightOS-
#: Bibliotheksprofil (``source='lightos'``) gleichen Herstellers + Modells
#: ABLOEST — heute nur der QLC+-Import (``qxf_import``, auch der Bibliotheks-
#: Download). ``user``/``builtin`` stehen bewusst NICHT hier: eigene Profile
#: werden nie angetastet, Builtins haben ihre eigene Pflege (FM-50).
ABLOESBARE_QUELLEN: tuple[str, ...] = ("qlcplus",)


class Manufacturer(Base):
    __tablename__ = "manufacturers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    short_name: Mapped[str] = mapped_column(String(20), default="")

    fixtures: Mapped[list[FixtureProfile]] = relationship(back_populates="manufacturer")

    def __repr__(self) -> str:
        return f"<Manufacturer {self.name}>"


class FixtureProfile(Base):
    __tablename__ = "fixtures"

    id: Mapped[int] = mapped_column(primary_key=True)
    manufacturer_id: Mapped[int] = mapped_column(ForeignKey("manufacturers.id"))
    name: Mapped[str] = mapped_column(String(120))
    short_name: Mapped[str] = mapped_column(String(40), default="")
    fixture_type: Mapped[str] = mapped_column(String(40), default="other")
    power_w: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(20), default="builtin")
    # QA-72: was die QUELLDATEI ueber sich selbst sagt — der `<Creator>`-Block
    # einer `.qxf` (Werkzeug, Version, Autor). `source` sagt nur, durch welchen
    # KANAL ein Profil hereinkam; es stand bis 2026-09-03 auf `qlcplus` fuer
    # alles, was je durch den QXF-Import lief, unabhaengig davon, woher die
    # Datei stammte. Gemessen tragen 11 handgemachte Eigenbau-Profile dasselbe
    # Etikett wie die 1730 echten QLC+-Definitionen, und `source='user'` kommt
    # in der gewachsenen Bibliothek 0-mal vor — erkennbar waren sie nur an der
    # Rechtschreibung. Hier steht jetzt, was die Datei selbst behauptet.
    # Leer = keine Angabe (Builtins, handgetippte Dateien ohne `<Creator>`).
    provenance: Mapped[str] = mapped_column(String(200), default="")
    # FM-12: expliziter 3D-Modell-Override fuer den Visualizer ("" = Automatik:
    # Kanal-Heuristik viz_model_for bzw. fixture_type entscheidet).
    viz_model: Mapped[str] = mapped_column(String(40), default="")
    # FM-56: vollstaendige Herkunft eines LightOS-Profils als JSON —
    # ``{"quelle", "herkunft", "geprueft", "autor"}`` wie in der Datei. Steht an
    # Profilen, die aus einer Bibliotheksdatei eingespielt oder als Datei
    # importiert wurden. ★ Nicht nur in `provenance` (200 Zeichen, Kurzform):
    # beim Export darf die Herkunft — bei QLC+/OFL-Vorlagen die Lizenzangabe
    # nach Apache-2.0 §4 bzw. MIT — nie verloren gehen oder zu „eigen“ werden.
    # Leer = keine Angabe (Builtins, Editor-/Generator-Profile, QLC+-Importe).
    herkunft: Mapped[str] = mapped_column(Text, default="")
    # FM-64: Abstrahlwinkel laut Datenblatt, VOLLER Winkel in Grad. Fest =
    # beide gleich; mit Zoom = Spanne eng..weit. 0/0 = keine Angabe -> der
    # 3D-Kegel kommt wie bisher aus Geraetetyp/Zoom. Regeln:
    # ``src/core/abstrahlwinkel.py``.
    beam_angle_min: Mapped[float] = mapped_column(Float, default=0.0)
    beam_angle_max: Mapped[float] = mapped_column(Float, default=0.0)
    # VIZ-111: Zoom-Kanal laeuft umgekehrt („0 = weit, 255 = eng“). False =
    # wie bisher angenommen (0 = eng). Betrifft nur das 3D-Bild.
    zoom_inverted: Mapped[bool] = mapped_column(Boolean, default=False)
    # FM-80: Bauform einer LED-Matrix (panel/vorhang/leiste/ring/saeule) —
    # das 3D (VIZ-114) baut daraus sein Modell. "" = keine Angabe = "panel"
    # (jedes Profil vor FM-80). Lesen nur ueber ``led_matrix.bauform_von``.
    bauform: Mapped[str] = mapped_column(String(20), default="")
    # FM-80: Angaben des LED-Matrix-Assistenten als JSON (Pixel B x H, Flaeche
    # in cm, Kanalformat, Verdrahtung, Startecke, Zeilen je Universum), damit
    # das Profil spaeter wieder im Assistenten geoeffnet werden kann. Leer =
    # kein Assistenten-Profil. Aufbau: ``src/core/led_matrix.py``.
    matrix_angaben: Mapped[str] = mapped_column(Text, default="")

    manufacturer: Mapped[Manufacturer] = relationship(back_populates="fixtures")
    modes: Mapped[list[FixtureMode]] = relationship(
        back_populates="fixture", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Fixture {self.name}>"


# FM-23/FM-26: Obergrenze der Rasterangaben eines Modus (siehe
# ``FixtureMode.grid_rows``). 256 ist nicht gegriffen, sondern die Zahl, bei der
# ``panelGrid`` (``scene_src/fixtures/pixel_order.js``) die PIXELZAHL eines
# Panels kappt: ``Math.min(256, ...)``. Eine Zeilen- oder Spaltenzahl darueber
# koennte also nie ein Pixel mehr zeigen — sie stuende nur als stille
# Fehlangabe in der Bibliothek.
#
# ★ Warum die Zahl HIER steht und nicht im Fixture-Editor, wo sie mit FM-23
#   entstand: sie gehoert zu den SPALTEN, nicht zu einem der Dialoge. Inzwischen
#   klemmen drei Stellen dagegen — der einfache Editor, der Generator und
#   ``fixture_db.create_user_profile``, das JEDES Payload sieht (auch von Hand
#   gebaute, die nie durch einen Dialog liefen). Eine UI-Datei als Heimat haette
#   den Schreibweg der Bibliothek von einem Qt-Dialog abhaengig gemacht.
GEO_MAX = 256


class FixtureMode(Base):
    __tablename__ = "fixture_modes"

    id: Mapped[int] = mapped_column(primary_key=True)
    fixture_id: Mapped[int] = mapped_column(ForeignKey("fixtures.id"))
    name: Mapped[str] = mapped_column(String(80))
    channel_count: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text, default="")
    # VIZ-50a: PHYSISCHE Rasterform eines Pixel-Panels in DIESEM Modus —
    # Zeilen x Spalten der Zonen/Pixel. ``0`` (beide) = nicht hinterlegt; dann
    # raet der Renderer die Form wie bisher near-square aus der Pixelzahl
    # (`panelGrid`), und nichts aendert sich.
    #
    # ★ Warum am MODUS und nicht am gepatchten Geraet: die Rasterform ist eine
    #   Aussage ueber das MODELL. Jedes Exemplar eines ZQ06121 ist 4x12; was
    #   sich von Exemplar zu Exemplar unterscheidet, ist die Nummerierung
    #   (`pixel_order`, Geraetemenue) und die Montage (`element_rotation`) —
    #   beides sitzt deshalb zu Recht auf ``PatchedFixture``. Und am Modus statt
    #   am Profil, weil die Pixelzahl modusabhaengig ist (ZQ06121: 154ch/144ch;
    #   Stairville: 8ch = 1 Zone, 432ch = 144 Pixel).
    #
    # ★ Warum zwei Zahlen und kein ``layout_json``: rows/cols beantwortet genau
    #   die Frage, die `panelGrid` heute raet — nicht mehr. Ein Band-JSON muesste
    #   zusaetzlich beantworten, WO die Warmweiss-Segmente sitzen (VIZ-50b);
    #   dieser Verbraucher existiert noch nicht, und ein Format ohne Verbraucher
    #   ist ungeprueft. Sackgasse ist die Zahlenfassung nicht: ein spaeteres
    #   Bandformat hat ein Einheitsraster, aus dem rows/cols folgen.
    grid_rows: Mapped[int] = mapped_column(Integer, default=0)
    grid_cols: Mapped[int] = mapped_column(Integer, default=0)
    # ★ CDX-52: Rasterform der EIGENEN Weiss-Segmente desselben Modus — die
    # Warmweiss-Leiste, die NICHT auf dem Farbraster liegt (ZQ06121: eine Reihe
    # quer ueber die Mitte). ``0`` (beide) = keine eigene Leiste hinterlegt;
    # dann gibt es im 3D auch keine.
    #
    # ★ Warum das nicht abgeleitet werden kann — und warum es die Kanalzahl
    #   NICHT tut: ``0 < color_w < color_r`` war bis CDX-52 die Regel, und eine
    #   Kanalzahl traegt keine Ortsangabe. Dieselbe Signatur (48x ``color_r`` +
    #   8x ``color_w``) passt auf mindestens drei physisch verschiedene Geraete:
    #   auf eine eigene Leiste (ZQ06121), auf acht Weiss-LEDs, die IN den Zonen
    #   sitzen und je sechs davon teilen, und auf ein Geraet mit einem globalen
    #   Weiss, das in acht Dimmabschnitte zerfaellt. Welches davon vorliegt,
    #   entscheidet der Blick aufs Geraet — beim ZQ06121 Robins Messung vom
    #   2026-08-05. Die stand bis dahin nur in einem Quellkommentar.
    #
    # ★ Warum ZWEI Zahlen wie oben und nicht eine Ja/Nein-Marke: die Leiste hat
    #   eine Form. ``panelGrid`` fuellt die fehlende der beiden aus der Zahl der
    #   ``color_w``-Kanaele — der ZQ06121 traegt deshalb (1, 0) und NICHT (1, 8):
    #   die 8 stehen in den Kanaelen, und eine Kopie davon liefe still daneben
    #   (FM16E). Hinterlegt wird nur, was die Kanaele nicht sagen koennen.
    white_rows: Mapped[int] = mapped_column(Integer, default=0)
    white_cols: Mapped[int] = mapped_column(Integer, default=0)

    fixture: Mapped[FixtureProfile] = relationship(back_populates="modes")
    channels: Mapped[list[FixtureChannel]] = relationship(
        back_populates="mode", cascade="all, delete-orphan",
        order_by="FixtureChannel.channel_number"
    )


class FixtureChannel(Base):
    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    mode_id: Mapped[int] = mapped_column(ForeignKey("fixture_modes.id"))
    channel_number: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(80))
    attribute: Mapped[str] = mapped_column(String(40), default="raw")
    default_value: Mapped[int] = mapped_column(Integer, default=0)
    highlight_value: Mapped[int] = mapped_column(Integer, default=255)
    invert: Mapped[bool] = mapped_column(Boolean, default=False)
    resolution: Mapped[str] = mapped_column(String(20), default="8bit")
    # FM-46: welches EIGENE Weiss-Segment dieser Dimmer-Kanal dimmt — Index
    # des ``color_w``-Vorkommens, 0-basiert (in den Editoren als 1..n
    # angezeigt). ``NULL`` = keine Zuordnung, und das ist der Normalfall.
    #
    # ★ Warum es das Feld braucht: hat ein Geraet mit eigener Weiss-Achse
    #   MEHRERE Dimmer, steht in der Kanalliste nicht, welcher davon welches
    #   Segment dimmt (Acme Ginamp [36 Channel]: ``intensity`` auf CH25 UND
    #   CH32). Zur Laufzeit wird das NIE geraten — einen von zwei Dimmern zu
    #   waehlen waere in der Haelfte der Faelle der falsche, und zwar stumm.
    #   Wirksam ist nur, was ein Mensch im Fixture-Editor/-Generator gesetzt
    #   hat (Vorschlag aus der Kanalreihenfolge: ``core.dimmer_segmente``).
    #   Gelesen wird es in ``app_state.channels_for_axis`` (der zugeordnete
    #   Dimmer) und im Rueckfall daneben, ``weiss_rueckfall_dimmer`` (FM-46
    #   Etappe 2: ohne Zuordnung fahren die freien Dimmer gemeinsam; ein
    #   anderem Segment zugeordneter bleibt diesem).
    #
    # Nullable und ohne Default-Wert, damit eine Alt-DB nach der Migration
    # (``migrate_fixtures_db``) fuer jeden Kanal „keine Zuordnung" traegt.
    segment: Mapped[int | None] = mapped_column(Integer, nullable=True,
                                                default=None)
    # LAS-33: Laser-Angaben dieses Kanals als JSON-Text — Musterliste,
    # Farbtabelle, Richtung (umgekehrt / sprechende Enden / Mittelbereich) und
    # Bedeutung der Betriebsart-Bereiche. Aufbau, Pruefung und die Lese-Schicht
    # stehen in ``src/core/laser/profilangaben.py``; das JSON traegt seine
    # eigene ``version``. Leer/NULL = keine Angaben, und das ist der Normalfall
    # (jedes Nicht-Laser-Profil, jedes Alt-Profil).
    #
    # ★ Warum EIN Textfeld am Kanal und keine eigenen Tabellen: die Angaben
    #   werden nie abgefragt, nur als Ganzes gelesen und geschrieben — und sie
    #   muessen jeden Weg mitgehen, der einen Kanal kopiert (Bibliotheksdatei,
    #   Export/Import, Editor, Generator). Ein Feld am Kanal reist dort mit;
    #   drei Tabellen muesste jeder dieser Wege einzeln kennen.
    laser_angaben: Mapped[str | None] = mapped_column(Text, nullable=True,
                                                      default="")

    mode: Mapped[FixtureMode] = relationship(back_populates="channels")
    ranges: Mapped[list[ChannelRange]] = relationship(
        back_populates="channel", cascade="all, delete-orphan"
    )


class ChannelRange(Base):
    __tablename__ = "channel_ranges"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"))
    range_from: Mapped[int] = mapped_column(Integer)
    range_to: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(80))
    # Maschinen-lesbare Kategorie (M1.2): "open" / "closed" / "strobe" / "color" /
    # "gobo" / "rotate" / "shake" / "sound" / "reset" / "" (unbekannt). Erlaubt
    # generische Schnellwahl (Shutter-Open erkennen, Gobo-/Farb-Slots auflisten).
    kind: Mapped[str] = mapped_column(String(20), default="")

    channel: Mapped[FixtureChannel] = relationship(back_populates="ranges")


# ── Show-Daten (in Show-Datei gespeichert, nicht in Fixture-DB) ──────────────

class PatchedFixture(Base):
    __tablename__ = "patched_fixtures"

    id: Mapped[int] = mapped_column(primary_key=True)
    fid: Mapped[int] = mapped_column(Integer, unique=True)
    label: Mapped[str] = mapped_column(String(80))
    fixture_profile_id: Mapped[int] = mapped_column(Integer)
    mode_name: Mapped[str] = mapped_column(String(80))
    universe: Mapped[int] = mapped_column(Integer, default=1)
    address: Mapped[int] = mapped_column(Integer)
    channel_count: Mapped[int] = mapped_column(Integer)
    invert_pan: Mapped[bool] = mapped_column(Boolean, default=False)
    invert_tilt: Mapped[bool] = mapped_column(Boolean, default=False)
    swap_pan_tilt: Mapped[bool] = mapped_column(Boolean, default=False)
    dimmer_curve: Mapped[str] = mapped_column(String(20), default="linear")
    # Spider-Doppelbar: ist die 2. Farbreihe gespiegelt (W,B,G,R) statt parallel
    # (R,G,B,W)? Rein visuell (3D-Visualizer) — DMX unveraendert. Default gespiegelt.
    spider_mirrored: Mapped[bool] = mapped_column(Boolean, default=True)
    # Spider/Dual-Tilt: dieses Geraet explizit als Doppel-Tilt-Spider behandeln
    # (zwei Tilt-Bars, KEIN echtes Pan). Wenn True, deutet get_channels_for_patched
    # den Pan-Motor als zweiten Tilt-Kopf um -> Position-/EFX-Tab schalten auf die
    # Spider-Bedienung (Motoren-Regler statt XY-Pad, Bewegungsmuster statt Kreise).
    # Fuer fehl-importierte QXF-Spider, deren zwei Motoren als pan/tilt statt
    # tilt/tilt gemappt wurden. Auto-Erkennung ist unmoeglich (echte Pan+Tilt-Mover
    # sehen strukturell identisch aus), daher setzt der Nutzer es bewusst im Patch.
    spider_dual_tilt: Mapped[bool] = mapped_column(Boolean, default=False)
    # FM-HEADLAYOUT: WIE ein Mehrkopf-Geraet (Spider/Mover-Bar/Hydrabeam) programmiert
    # werden soll. Steuert, ob beim Patchen automatisch die Pro-Kopf-Matrix-Gruppe
    # ("… · Köpfe", create_head_matrix_group) angelegt wird:
    #   "auto"   = Bestandsverhalten (Gruppe wird automatisch angelegt) — DEFAULT,
    #              damit Alt-Shows sich exakt wie bisher verhalten.
    #   "heads"  = Koepfe einzeln: die Kopf-Matrix-Gruppe SOLL existieren (wird beim
    #              Speichern idempotent angelegt/wiederhergestellt).
    #   "single" = als EINE Lampe: keine automatische Kopf-Matrix-Gruppe.
    # WICHTIG: der Modus loescht NIE eine bestehende Gruppe (zusammengelegte/
    # bearbeitete Matrizen bleiben unangetastet) — "single" verhindert nur das
    # automatische Neuanlegen.
    head_mode: Mapped[str] = mapped_column(String(16), default="auto")
    # FM-13: In WELCHER raeumlichen Reihenfolge legt DIESES Panel seine Pixel auf
    # DMX? Das Profil sagt es nicht — die ADJ Dotz Matrix nummeriert im
    # Werkszustand in Schlangenlinien, am Geraet umstellbar ("Pixel Flip").
    # Darum eine Eigenschaft des gepatchten Geraets, nicht des Profils.
    # Werte/Umrechnung im Leaf-Modul core.pixel_order; "rowwise" = Bestand.
    pixel_order: Mapped[str] = mapped_column(String(16), default="rowwise")
    # ORIENT: wie das Panel HAENGT — unabhaengig davon, wie es NUMMERIERT.
    # Ein Panel kann in Schlangenlinien zaehlen UND hochkant montiert sein;
    # `pixel_order` kann das nicht ausdruecken, weil es ausschliesslich die
    # Spalte aendert (nie die Zeile) und das Raster nie umformt.
    # 0/90/180/270 im Uhrzeigersinn, danach optional waagerecht gespiegelt.
    element_rotation: Mapped[int] = mapped_column(Integer, default=0)
    element_flip: Mapped[bool] = mapped_column(Boolean, default=False)
    # LAS-30: Laser-Achsen je Montage (haengend/stehend) — Gegenstueck zu
    # invert_pan/invert_tilt/swap_pan_tilt fuer ``laser_x``/``laser_y``.
    # Wirkt in derselben Ausgabestufe (``apply_pan_tilt_orientation``).
    invert_laser_x: Mapped[bool] = mapped_column(Boolean, default=False)
    invert_laser_y: Mapped[bool] = mapped_column(Boolean, default=False)
    swap_laser_xy: Mapped[bool] = mapped_column(Boolean, default=False)
    # Moving-Head physische Pan/Tilt-Bereiche (Grad) + DMX-Nullpunkt (Mitte) —
    # fuer hardware-genaues Auto-Aim UND den 3D-Visualizer (gleiche Abbildung).
    # Default: typische Moving-Head-Werte 540/270, Mitte bei DMX 128.
    pan_range_deg: Mapped[int] = mapped_column(Integer, default=540)
    tilt_range_deg: Mapped[int] = mapped_column(Integer, default=270)
    # UI-77: DMX-Mitte als Kommazahl (am Rig gemessen z. B. 167,5). Alt-DBs mit
    # INTEGER-Spalte brauchen keine Migration — SQLite speichert 167.5 dort
    # verlustfrei als REAL (Typ-Affinitaet), alte Ganzzahlen lesen zahlengleich.
    pan_zero_dmx: Mapped[float] = mapped_column(Float, default=128.0)
    tilt_zero_dmx: Mapped[float] = mapped_column(Float, default=128.0)
    # VIZ-55 Stufe A: Einmess-Versatz (DMX, Kommazahl = 16-Bit-genau), wirkt als
    # Verschiebung des Nullpunkts — gelesen NUR ueber einmessen.effektive_nullpunkte.
    aim_offset_pan: Mapped[float] = mapped_column(Float, default=0.0)
    aim_offset_tilt: Mapped[float] = mapped_column(Float, default=0.0)

    # LAS-04: Ausgabe-Protokoll des Geraets. "dmx" (Default) = klassischer
    # DMX-Adressraum (universe/address gelten). Netzwerk-Laser ("etherdream",
    # "idn") haben KEINEN DMX-Adressraum: universe/address sind bedeutungslos,
    # die Render-/Flush-Pfade ueberspringen sie (fixture_uses_dmx) — ihre
    # Programmer-Werte liest spaeter ein eigener LaserOutputManager (LAS-05).
    protocol: Mapped[str] = mapped_column(String(20), default="dmx")
    # LAS-05: Zieladresse (IP/Hostname) fuer Netzwerk-Laser; leer bei DMX.
    net_host: Mapped[str] = mapped_column(String(120), default="")
    # VJ-1: Angaben eines Bildschirms (``fixture_type='screen'``) als JSON —
    # Anschlussname des Monitors, Groesse in Metern, Renderaufloesung,
    # 16 Textplaetze, Schrift, Textfarbe. Aufbau und Pruefung:
    # ``src/core/vj/bildschirm_profil.py``. Leer = kein Bildschirm (jedes
    # andere Geraet, jede Alt-Show). Bewusst NICHT ``matrix_angaben`` am Profil:
    # das machte den Bildschirm zur LED-Matrix (FM-80-Wege).
    bildschirm_angaben: Mapped[str] = mapped_column(Text, default="")

    # Denormalisiert für schnellen Zugriff ohne JOIN
    manufacturer_name: Mapped[str] = mapped_column(String(120), default="")
    fixture_name: Mapped[str] = mapped_column(String(120), default="")
    fixture_type: Mapped[str] = mapped_column(String(40), default="other")


def _neue_gruppen_uid() -> str:
    from ..group_ref import neue_uid
    return neue_uid()


class FixtureGroup(Base):
    """Spatial grouping of fixtures on a 2D grid (used by RGB Matrix)."""
    __tablename__ = "fixture_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), default="Neue Gruppe")
    cols: Mapped[int] = mapped_column(Integer, default=8)
    rows: Mapped[int] = mapped_column(Integer, default=8)
    # JSON serialized dict {"<col>,<row>": fid, ...}
    positions_json: Mapped[str] = mapped_column(Text, default="{}")
    # FLD-01b: "/"-getrennter Ordnerpfad (z. B. "Front/Wash"); "" = Wurzel.
    folder: Mapped[str] = mapped_column(String(200), default="")
    # VCB-42: Kennung DIESER Gruppe. Die id sagt nicht, welche Gruppe gemeint
    # ist — SQLite vergibt die Nummer einer geloeschten neu, und in einer anderen
    # Show gehoert sie einer anderen. Die Kennung bleibt beim Umbenennen und
    # Verschieben; jede neu angelegte Zeile bekommt von selbst eine neue (auch
    # die, die eine Ansicht direkt anlegt). Regel: ``group_ref.ziel_gilt``.
    #
    # Bewusst KEINE Pflichtspalte, mit '' als Datenbank-Vorgabe — so sieht sie
    # auch in einer per ``migrate_show_db`` nachgezogenen DB aus. Wer eine Zeile
    # ohne sie schreibt (eine aeltere Programmversion auf derselben Show-DB,
    # rohes SQL), scheitert sonst an „NOT NULL“ und kann keine Gruppe mehr
    # anlegen. Eine leere Kennung fuellt ``migrate_show_db`` beim naechsten
    # Start; bis dahin erkennt ``ziel_gilt`` die Gruppe an Name und Ordner.
    uid: Mapped[str | None] = mapped_column(
        String(64), default=_neue_gruppen_uid, server_default="", nullable=True)


class VjClipBankPlatz(Base):
    """VJ-5: ein Platz der Clip-Bank der Show (``src/core/vj/clipbank.py``).

    Der Kanal ``vj_clip#k`` eines Bildschirms traegt den Platz (1..255), die
    Zeile sagt, welcher Clip (Funktions-ID eines ``VjClip``) dort liegt.
    ``clip_id`` leer = Platz geleert, aber schon einmal vergeben — er wird
    nie automatisch wiederverwendet (gespeicherte Cues zeigen sonst still auf
    einen fremden Clip). Kam als ganze Tabelle dazu: ``create_all`` legt sie
    in einer Alt-DB von selbst an."""
    __tablename__ = "vj_clipbank"

    platz: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    clip_id: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)


class VjMedium(Base):
    """VJ-6: ein importiertes Video der Show (``src/core/vj/medien.py``).

    Die Datei selbst liegt per Hash im Medien-Ordner der App
    (``vj_media/<hash>/``), hier nur Hash, Name und Metadaten (JSON). Kam als
    ganze Tabelle dazu: ``create_all`` legt sie in einer Alt-DB von selbst an."""
    __tablename__ = "vj_media"

    hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    meta_json: Mapped[str] = mapped_column(Text, default="{}")


class QuarantinedFixture(Base):
    """STAB-DEDUP-OPT: Ablage fuer verwaiste Patch-Zeilen — verschoben, NICHT
    geloescht.

    ``daten_json`` haelt die VOLLSTAENDIGE Ursprungszeile. Bewusst ein
    JSON-Feld statt gespiegelter Spalten: eine gespiegelte Tabelle driftet,
    sobald ``patched_fixtures`` eine Spalte dazubekommt — und gemerkt wird das
    erst beim Zurueckholen, also genau dann, wenn der Nutzer seine Daten
    zurueck WILL. Die vier ausgeschriebenen Felder sind nur fuer die Anzeige
    da (Liste ohne JSON-Parsen).
    """
    __tablename__ = "quarantined_fixtures"

    id: Mapped[int] = mapped_column(primary_key=True)
    fid: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(80), default="")
    universe: Mapped[int] = mapped_column(Integer, default=1)
    address: Mapped[int] = mapped_column(Integer, default=1)
    grund: Mapped[str] = mapped_column(String(200), default="")
    verschoben_am: Mapped[str] = mapped_column(String(40), default="")
    daten_json: Mapped[str] = mapped_column(Text, default="{}")


# FM-HEADLAYOUT: gueltige Werte + Normalisierer von PatchedFixture.head_mode
# liegen im Leaf-Modul `src/core/head_mode.py` (HEAD_MODES /
# normalize_head_mode) — dort zyklenfrei UND auch dann importierbar, wenn Tests
# dieses models-Modul ausstubben.


def migrate_show_db(engine) -> None:
    """Idempotente Light-Migrationen fuer bestehende Show-DBs (current_show.db).
    create_all() legt fehlende TABELLEN an, aber keine fehlenden SPALTEN — daher
    hier per ALTER TABLE nachziehen, ohne bestehende Daten zu verlieren."""
    from sqlalchemy import text
    try:
        with engine.begin() as conn:
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(fixture_groups)"))}
            # Tabelle existiert (cols nicht leer), aber noch ohne 'folder' -> ergaenzen.
            if cols and "folder" not in cols:
                conn.execute(text(
                    "ALTER TABLE fixture_groups ADD COLUMN folder VARCHAR DEFAULT ''"))
            # VCB-42: Kennung je Gruppe. Bestehende Zeilen bekommen jetzt eine —
            # bei JEDEM Lauf auch die ohne (eine aeltere Programmversion kennt
            # die Spalte nicht und schreibt ''). randomblob() wird je Zeile
            # ausgewertet: 32 Hex-Zeichen wie ``group_ref.neue_uid``.
            if cols and "uid" not in cols:
                conn.execute(text(
                    "ALTER TABLE fixture_groups ADD COLUMN uid VARCHAR DEFAULT ''"))
            if cols:
                conn.execute(text(
                    "UPDATE fixture_groups SET uid = lower(hex(randomblob(16))) "
                    "WHERE uid IS NULL OR uid = ''"))
            # Spider-Doppelbar: Spalte spider_mirrored (Default gespiegelt = 1).
            pcols = {row[1] for row in conn.execute(text("PRAGMA table_info(patched_fixtures)"))}
            if pcols and "spider_mirrored" not in pcols:
                conn.execute(text(
                    "ALTER TABLE patched_fixtures ADD COLUMN spider_mirrored BOOLEAN DEFAULT 1"))
            # Spider/Dual-Tilt-Marker (Pan-Motor als zweiter Tilt umdeuten).
            if pcols and "spider_dual_tilt" not in pcols:
                conn.execute(text(
                    "ALTER TABLE patched_fixtures ADD COLUMN spider_dual_tilt BOOLEAN DEFAULT 0"))
            # FM-HEADLAYOUT: Mehrkopf-Programmiermodus (auto|heads|single). Default
            # 'auto' = Bestandsverhalten -> Alt-Shows verhalten sich unveraendert.
            if pcols and "head_mode" not in pcols:
                conn.execute(text(
                    "ALTER TABLE patched_fixtures ADD COLUMN head_mode "
                    "VARCHAR(16) DEFAULT 'auto'"))
            # Pan/Tilt physische Bereiche + Nullpunkt (Moving-Head-Aim/Visualizer).
            for _col, _typ, _def in (("pan_range_deg", "INTEGER", 540),
                                     ("tilt_range_deg", "INTEGER", 270),
                                     ("pan_zero_dmx", "REAL", 128),     # UI-77: Komma
                                     ("tilt_zero_dmx", "REAL", 128)):
                if pcols and _col not in pcols:
                    conn.execute(text(
                        f"ALTER TABLE patched_fixtures ADD COLUMN {_col} {_typ} DEFAULT {_def}"))
            # VIZ-55 Stufe A: Einmess-Versatz (Kommazahl, Default 0 = nie eingemessen).
            for _col in ("aim_offset_pan", "aim_offset_tilt"):
                if pcols and _col not in pcols:
                    conn.execute(text(
                        f"ALTER TABLE patched_fixtures ADD COLUMN {_col} REAL DEFAULT 0"))
            # LAS-04: Ausgabe-Protokoll (dmx | etherdream | idn).
            if pcols and "protocol" not in pcols:
                conn.execute(text(
                    "ALTER TABLE patched_fixtures ADD COLUMN protocol "
                    "VARCHAR(20) DEFAULT 'dmx'"))
            # LAS-05: Netzwerk-Zieladresse fuer Streaming-Laser.
            if pcols and "net_host" not in pcols:
                conn.execute(text(
                    "ALTER TABLE patched_fixtures ADD COLUMN net_host "
                    "VARCHAR(120) DEFAULT ''"))
            # FM-13: Pixel-Reihenfolge eines Matrix-Panels. Kam mit PR #514 ins
            # Modell, aber NICHT hierher — jede vorher angelegte Show-DB war damit
            # gar nicht mehr ladbar (`_reload_patch_cache` fragt alle Modell-
            # Spalten ab und stirbt an "no such column"). Default 'rowwise' =
            # Bestandsverhalten.
            if pcols and "pixel_order" not in pcols:
                conn.execute(text(
                    "ALTER TABLE patched_fixtures ADD COLUMN pixel_order "
                    "VARCHAR(16) DEFAULT 'rowwise'"))
            # ORIENT: Montage-Orientierung. GLEICHZEITIG mit der Modell-Spalte
            # hier eingetragen — genau das wurde bei `pixel_order` (PR #514)
            # versaeumt, und jede vorher angelegte Show-DB war danach gar nicht
            # mehr ladbar. Der Fehler steht drei Zeilen weiter oben als Notiz;
            # eine Notiz allein hat ihn nicht verhindert, ein Test tut es
            # (tests/test_show_db_migration_coverage.py prueft strukturell,
            # dass JEDE Modell-Spalte migriert wird).
            if pcols and "element_rotation" not in pcols:
                conn.execute(text(
                    "ALTER TABLE patched_fixtures ADD COLUMN element_rotation "
                    "INTEGER DEFAULT 0"))
            if pcols and "element_flip" not in pcols:
                conn.execute(text(
                    "ALTER TABLE patched_fixtures ADD COLUMN element_flip "
                    "BOOLEAN DEFAULT 0"))
            # LAS-30: Laser-Achsen-Orientierung (Default aus).
            for _lcol in ("invert_laser_x", "invert_laser_y", "swap_laser_xy"):
                if pcols and _lcol not in pcols:
                    conn.execute(text(
                        f"ALTER TABLE patched_fixtures ADD COLUMN {_lcol} "
                        "BOOLEAN DEFAULT 0"))
            # VJ-1: Bildschirm-Angaben (JSON, leer = kein Bildschirm).
            if pcols and "bildschirm_angaben" not in pcols:
                conn.execute(text(
                    "ALTER TABLE patched_fixtures ADD COLUMN bildschirm_angaben "
                    "TEXT DEFAULT ''"))
            # VJ-5: Clip-Bank als ganze Tabelle. ``create_all`` legt sie beim
            # Oeffnen ohnehin an; hier zusaetzlich, damit auch ein Aufrufer,
            # der NUR migriert (Werkzeuge, Tests), eine vollstaendige DB hat.
            if pcols:
                VjClipBankPlatz.__table__.create(conn, checkfirst=True)
                VjMedium.__table__.create(conn, checkfirst=True)     # VJ-6
    except Exception as e:
        print(f"[models] migrate_show_db error: {e}")


def migrate_fixtures_db(engine) -> None:
    """Idempotente Migration fuer die Fixture-DB (fixtures.db): ergaenzt die
    Spalte ``channel_ranges.kind`` (M1.2), falls eine aeltere DB sie noch nicht
    hat. create_all() legt nur fehlende Tabellen an, keine fehlenden Spalten."""
    from sqlalchemy import text
    try:
        with engine.begin() as conn:
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(channel_ranges)"))}
            if cols and "kind" not in cols:
                conn.execute(text(
                    "ALTER TABLE channel_ranges ADD COLUMN kind VARCHAR DEFAULT ''"))
            # FM-12: expliziter 3D-Modell-Override am Profil ("" = Automatik).
            fcols = {row[1] for row in conn.execute(text("PRAGMA table_info(fixtures)"))}
            if fcols and "viz_model" not in fcols:
                conn.execute(text(
                    "ALTER TABLE fixtures ADD COLUMN viz_model VARCHAR(40) DEFAULT ''"))
            # QA-72: Herkunftsangabe der Quelldatei. Dieselbe Falle wie bei
            # `viz_model` — ohne ALTER TABLE waere jede bestehende fixtures.db
            # unbrauchbar, weil das ORM alle Modell-Spalten abfragt.
            if fcols and "provenance" not in fcols:
                conn.execute(text(
                    "ALTER TABLE fixtures ADD COLUMN provenance VARCHAR(200) DEFAULT ''"))
            # FM-56: vollstaendige Herkunft eines LightOS-Profils (JSON).
            if fcols and "herkunft" not in fcols:
                conn.execute(text(
                    "ALTER TABLE fixtures ADD COLUMN herkunft TEXT DEFAULT ''"))
            # FM-64: Abstrahlwinkel (0 = keine Angabe). Dieselbe Falle: das
            # ORM fragt alle Modell-Spalten ab.
            for _wcol in ("beam_angle_min", "beam_angle_max"):
                if fcols and _wcol not in fcols:
                    conn.execute(text(
                        f"ALTER TABLE fixtures ADD COLUMN {_wcol} FLOAT DEFAULT 0"))
            # VIZ-111: Laufrichtung des Zoom-Kanals (0 = normal). Dieselbe Falle.
            if fcols and "zoom_inverted" not in fcols:
                conn.execute(text(
                    "ALTER TABLE fixtures ADD COLUMN zoom_inverted BOOLEAN DEFAULT 0"))
            # FM-80: Bauform + Angaben des LED-Matrix-Assistenten. Dieselbe Falle.
            if fcols and "bauform" not in fcols:
                conn.execute(text(
                    "ALTER TABLE fixtures ADD COLUMN bauform VARCHAR(20) DEFAULT ''"))
            if fcols and "matrix_angaben" not in fcols:
                conn.execute(text(
                    "ALTER TABLE fixtures ADD COLUMN matrix_angaben TEXT DEFAULT ''"))
            # VIZ-50a: physische Rasterform eines Pixel-Panels (0 = nicht
            # hinterlegt -> der Renderer raet wie bisher). Dieselbe Falle wie bei
            # `pixel_order` (PR #514): ohne ALTER TABLE waere jede bestehende
            # fixtures.db unbrauchbar, weil das ORM alle Modell-Spalten abfragt
            # ("no such column: fixture_modes.grid_rows") — und die Bibliothek
            # ist die eine Datei, die der Nutzer nicht mal eben neu anlegt.
            # CDX-52: dazu die Rasterform der eigenen Weiss-Segmente
            # (white_rows/white_cols) — dieselbe Falle, dieselbe Behandlung.
            mcols = {row[1] for row in conn.execute(text("PRAGMA table_info(fixture_modes)"))}
            for _gcol in ("grid_rows", "grid_cols", "white_rows", "white_cols"):
                if mcols and _gcol not in mcols:
                    conn.execute(text(
                        f"ALTER TABLE fixture_modes ADD COLUMN {_gcol} INTEGER DEFAULT 0"))
            # FM-46: Zuordnung Dimmer -> Weiss-Segment. Dieselbe Falle wie oben:
            # das ORM fragt ALLE Modell-Spalten ab, eine fixtures.db ohne
            # `channels.segment` waere sonst unladbar. Bewusst OHNE Default —
            # NULL heisst „keine Zuordnung", also exakt das Verhalten vorher.
            ccols = {row[1] for row in conn.execute(text("PRAGMA table_info(channels)"))}
            if ccols and "segment" not in ccols:
                conn.execute(text("ALTER TABLE channels ADD COLUMN segment INTEGER"))
            # LAS-33: Laser-Angaben je Kanal (JSON-Text). Dieselbe Falle wie
            # oben — ohne die Spalte waere jede bestehende fixtures.db unladbar.
            if ccols and "laser_angaben" not in ccols:
                conn.execute(text(
                    "ALTER TABLE channels ADD COLUMN laser_angaben TEXT DEFAULT ''"))
    except Exception as e:
        print(f"[models] migrate_fixtures_db error: {e}")


def create_all_idempotent(engine) -> None:
    """``Base.metadata.create_all``, aber tolerant gegen ein bereits vorhandenes
    Schema (QA-06).

    ``create_all(checkfirst=True)`` reflektiert vor jedem ``CREATE`` das
    ``sqlite_master``. Greifen zwei Verbindungen/Laeufe auf dieselbe SQLite-Datei
    zu (z. B. eine frisch neu aufgebaute Engine, waehrend eine alte ihre
    Verbindung noch haelt, oder ein paralleler Lauf), liegt zwischen Reflexion
    und ``CREATE`` ein Zeitfenster (TOCTOU): die Reflexion sieht die Tabelle noch
    nicht, der eigene ``CREATE`` kollidiert dann mit ``table ... already exists``.
    Die Tabellen sind in diesem Fall bereits da -> der Fehler ist harmlos und
    wird geschluckt. Jeder andere ``OperationalError`` (z. B. ``disk I/O``)
    fliegt unveraendert weiter."""
    from sqlalchemy.exc import OperationalError
    try:
        Base.metadata.create_all(engine)
    except OperationalError as e:
        if "already exists" not in str(e).lower():
            raise


def create_db(path: str):
    engine = create_engine(f"sqlite:///{path}", echo=False)
    create_all_idempotent(engine)
    migrate_show_db(engine)
    return engine


# ── FM-20: Gruppe in Gruppe — die EINE Aufloesung fuer ORM-Gruppen ───────────
def gruppen_lader(session):
    """``lade(uid) -> (cols, rows, positions)`` fuer ``group_cells.aufloesen``;
    je Lader zwischengespeichert (eine Aufloesung fragt jede uid hoechstens
    einmal ab)."""
    import json as _json
    from sqlalchemy import select as _select
    cache: dict = {}

    def lade(uid):
        if uid in cache:
            return cache[uid]
        g = session.execute(_select(FixtureGroup).where(
            FixtureGroup.uid == uid)).scalars().first()
        wert = None
        if g is not None:
            try:
                pos = _json.loads(g.positions_json or "{}")
            except (TypeError, ValueError):
                pos = {}
            wert = (g.cols, g.rows, pos if isinstance(pos, dict) else {})
        cache[uid] = wert
        return wert
    return lade


def aufgeloeste_positionen(group, session=None) -> dict:
    """``positions_json`` einer Gruppe mit aufgeloesten Untergruppen-Bloecken.

    Jeder LESER, der wissen will, welche Geraete/Koepfe eine Gruppe faehrt,
    nimmt diese Funktion statt ``json.loads(g.positions_json)``. Editoren, die
    das Raster zurueckschreiben, lesen weiter roh (sonst wuerde der Verweis beim
    Speichern zu Einzelzellen plattgedrueckt). Ohne Verweise identisch zu
    ``json.loads`` (Bestand unveraendert); ohne Session bleiben Verweise
    unaufgeloest und fallen bei den Parsern still weg."""
    import json as _json
    from sqlalchemy.orm import object_session
    from ..group_cells import aufloesen, hat_gruppen_verweise
    try:
        pos = _json.loads(getattr(group, "positions_json", None) or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(pos, dict):
        return {}
    if not hat_gruppen_verweise(pos):
        return pos
    s = session if session is not None else object_session(group)
    if s is None:
        return pos
    return aufloesen(pos, gruppen_lader(s), eigene_uid=getattr(group, "uid", None))


def aufgeloestes_raster(group, session=None) -> tuple:
    """``(cols, rows, positions)`` einer Gruppe in aufgeloester Form.

    Das gespeicherte ``cols``/``rows`` der Obergruppe kennt nur die Ankerzellen.
    Waechst eine Untergruppe spaeter (oder dreht man den Block), ragt ihr Block
    ueber das Raster hinaus — die Matrix-Engine verwirft Zellen ausserhalb von
    ``cols x rows`` still, Programmer/VC zaehlen sie aber mit. Hier waechst das
    Raster deshalb auf die aufgeloesten Zellen mit (nie kleiner als gespeichert).
    Ohne Verweise identisch zu ``(g.cols, g.rows, json.loads(...))``."""
    from ..group_cells import GRUPPEN_PRAEFIX as GRUPPEN_PRAEFIX_TEXT
    cols = max(1, int(getattr(group, "cols", 1) or 1))
    rows = max(1, int(getattr(group, "rows", 1) or 1))
    pos = aufgeloeste_positionen(group, session)
    if GRUPPEN_PRAEFIX_TEXT not in str(getattr(group, "positions_json", "") or ""):
        return cols, rows, pos              # Bestand: byte-gleich wie bisher
    for key in pos:
        try:
            c_s, r_s = str(key).split(",")
            c, r = int(c_s), int(r_s)
        except (TypeError, ValueError):
            continue
        if c >= 0 and r >= 0:
            cols, rows = max(cols, c + 1), max(rows, r + 1)
    return cols, rows, pos


def verweise_einbetten(session, uid) -> int:
    """Vor dem Loeschen der Gruppe ``uid``: jede Obergruppe, die sie als Block
    traegt, bekommt deren Zellen als Einzelzellen (andere Verweise bleiben).
    Rueckgabe: Zahl der geaenderten Obergruppen. Kein Commit."""
    import json as _json
    from sqlalchemy import select as _select
    from ..group_cells import GRUPPEN_PRAEFIX, aufloesen
    if not uid:
        return 0
    lade = gruppen_lader(session)
    n = 0
    for g in session.execute(_select(FixtureGroup).where(
            FixtureGroup.positions_json.contains(GRUPPEN_PRAEFIX + str(uid)))
    ).scalars().all():
        if g.uid == uid:
            continue
        try:
            pos = _json.loads(g.positions_json or "{}")
        except (TypeError, ValueError):
            continue
        neu = aufloesen(pos, lade, eigene_uid=g.uid, nur_uid=str(uid))
        if neu != pos:
            g.positions_json = _json.dumps(neu)
            n += 1
    return n
