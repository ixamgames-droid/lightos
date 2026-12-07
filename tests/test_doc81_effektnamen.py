"""DOC-81: Bedien-Anleitungen nennen Matrix-Effekte so, wie der Editor sie zeigt.

Seit FM-85 zeigt der Matrix-Editor deutsche Namen („Welle“, „Einfarbig“ …);
gespeichert wird weiter der englische Enum-Wert. Massgeblich ist die Liste
``ALGO_ANZEIGE`` in ``src/ui/views/rgb_matrix_view.py`` — dieser Test pflegt
keine eigene Namensliste, sondern liest sie (und ``RgbAlgorithm``) per ``ast``
aus dem Quelltext. Er importiert nichts aus ``src`` und startet kein Qt.

Geprueft werden die Bedien-Anleitungen: alles unter ``docs/anleitung_*/``,
``docs/ANLEITUNG*.md``, ``docs/tutorial_*/`` und jede Datei, die
``docs/ANLEITUNGEN.md`` verlinkt. Gemeldet wird ein alter englischer Name
(Enum-Wert, Enum-Name oder Schreibvariante wie „ColorFade“), wenn er in einem
Absatz/einer Tabelle steht, der von Algorithmen spricht. Text in Backticks
gilt als gespeicherter Schluessel (``Wave``) und ist erlaubt.
"""
import ast
import os
import re

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(REPO, "docs")
VIEW = os.path.join(REPO, "src", "ui", "views", "rgb_matrix_view.py")
ENGINE = os.path.join(REPO, "src", "core", "engine", "rgb_matrix.py")

# Ein Absatz zaehlt als Algorithmus-Kontext, wenn er so ein Wort enthaelt.
KONTEXT = re.compile(r"algorithm", re.I)

# Bewusste Ausnahmen (Datei relativ zu docs/ -> Namen, leer = alle), je mit Grund.
AUSNAHMEN: dict[str, tuple[set[str], str]] = {
    "anleitung_efx/ANLEITUNG_EFX.md": (
        {"Random"}, "EFX-Form „Random“, kein Matrix-Effekt"),
    "FEATURE_SHOWCASE.md": (
        set(), "nennt Pad-Beschriftungen der generierten Demo-Show "
               "(tools/build_feature_showcase.py), nicht die Editor-Liste"),
    "KOMPLETT_DEMO.md": (
        set(), "Pad-Beschriftungen aus tools/build_komplett_demo_show.py"),
    "NEUE_DEMO.md": (
        set(), "Pad-Beschriftungen aus tools/build_neue_demo_show.py"),
}


def _lies(pfad: str) -> str:
    with open(pfad, encoding="utf-8") as f:
        return f.read()


def _enum_werte() -> dict[str, str]:
    """``RgbAlgorithm``: Mitgliedsname -> gespeicherter Wert."""
    baum = ast.parse(_lies(ENGINE))
    for knoten in baum.body:
        if isinstance(knoten, ast.ClassDef) and knoten.name == "RgbAlgorithm":
            werte = {}
            for z in knoten.body:
                if (isinstance(z, ast.Assign) and len(z.targets) == 1
                        and isinstance(z.targets[0], ast.Name)
                        and isinstance(z.value, ast.Constant)):
                    werte[z.targets[0].id] = z.value.value
            return werte
    raise AssertionError("RgbAlgorithm nicht gefunden")


def _anzeige() -> dict[str, str]:
    """``ALGO_ANZEIGE`` (FM-85): Mitgliedsname -> Anzeigename."""
    baum = ast.parse(_lies(VIEW))
    for knoten in baum.body:
        if (isinstance(knoten, ast.Assign) and len(knoten.targets) == 1
                and isinstance(knoten.targets[0], ast.Name)
                and knoten.targets[0].id == "ALGO_ANZEIGE"):
            assert isinstance(knoten.value, ast.Dict)
            return {k.attr: v.value for k, v in zip(knoten.value.keys, knoten.value.values)}
    raise AssertionError("ALGO_ANZEIGE nicht gefunden")


def namen() -> tuple[dict[str, str], set[str]]:
    """(alter Name -> Oberflaechenname, alle Oberflaechennamen)."""
    werte, anzeige = _enum_werte(), _anzeige()
    alt: dict[str, str] = {}
    oberflaeche = set()
    for mitglied, wert in werte.items():
        zeigt = anzeige.get(mitglied, wert)
        oberflaeche.add(zeigt)
        kandidaten = {wert, mitglied.capitalize()}
        if wert.isascii() and " " in wert and "(" not in wert:
            # auch mit geschuetztem Bindestrich (U+2011), wie in den APC-Texten
            kandidaten |= {wert.replace(" ", ""), wert.replace(" ", "-"),
                           wert.replace(" ", "\u2011")}
            # „Color Fade“ -> auch „ColorFade“, „Colorfade“
            kandidaten.add(wert.replace(" ", "").capitalize())
        for k in kandidaten:
            if k != zeigt and k not in oberflaeche:
                alt[k] = zeigt
    for zeigt in oberflaeche:
        alt.pop(zeigt, None)
    return alt, oberflaeche


def anleitungen() -> list[str]:
    dateien = set()
    for eintrag in os.listdir(DOCS):
        voll = os.path.join(DOCS, eintrag)
        if os.path.isdir(voll) and (eintrag.startswith("anleitung_")
                                    or eintrag.startswith("tutorial_")):
            for wurzel, _o, namen_ in os.walk(voll):
                dateien.update(os.path.join(wurzel, n) for n in namen_ if n.endswith(".md"))
        elif eintrag.startswith("ANLEITUNG") and eintrag.endswith(".md") \
                and "AUDIT" not in eintrag and "PLAN" not in eintrag:
            dateien.add(voll)
    index = _lies(os.path.join(DOCS, "ANLEITUNGEN.md"))
    for ziel in re.findall(r"\]\(([^)#\s]+\.md)", index):
        pfad = os.path.normpath(os.path.join(DOCS, ziel))
        if pfad.startswith(DOCS + os.sep) and os.path.isfile(pfad):
            dateien.add(pfad)
    return sorted(dateien)


def _bloecke(text: str):
    """Absaetze (Tabellen/Listen am Stueck) mit Startzeile; Code-Bloecke raus."""
    text = re.sub(r"```.*?```", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    zeile = 1
    for block in re.split(r"(\n[ \t]*\n)", text):
        if block.strip() and not block.startswith("\n"):
            yield zeile, block
        zeile += block.count("\n")


def funde(text: str, alt: dict[str, str]) -> list[tuple[int, str, str]]:
    muster = re.compile(r"(?<![\w`/.-])(" + "|".join(
        re.escape(n) for n in sorted(alt, key=len, reverse=True)) + r")(?![\w`-])")
    treffer = []
    for start, block in _bloecke(text):
        if not KONTEXT.search(block):
            continue
        ohne_code = re.sub(r"`[^`]*`", lambda m: " " * len(m.group(0)), block)
        for m in muster.finditer(ohne_code):
            nr = start + ohne_code.count("\n", 0, m.start())
            treffer.append((nr, m.group(1), alt[m.group(1)]))
    return treffer


def test_namensliste_kommt_aus_dem_code():
    alt, oberflaeche = namen()
    # FM-85: genau diese Paare muessen aus dem Code kommen
    for englisch, deutsch in (("Plain", "Einfarbig"), ("Wave", "Welle"),
                              ("Color Fade", "Farbüberblendung"),
                              ("Sine Plasma", "Plasma (Sinus)"), ("Random", "Zufall")):
        assert alt.get(englisch) == deutsch, englisch
    # Namen, die die Oberflaeche selbst so zeigt, sind nie „alt“.
    for gleich in ("Chase", "Strobe", "Radar", "Schachbrett"):
        assert gleich in oberflaeche and gleich not in alt


def test_waechter_erkennt_alten_namen():
    alt, _ = namen()
    probe = "Text.\n\nStelle **Algorithmus** auf **Wave** und `Plain` bleibt.\n\nWave ohne Kontext.\n"
    assert [(n, w) for n, w, _ in funde(probe, alt)] == [(3, "Wave")]
    assert not funde("Algorithmus **Welle**, gespeichert als `Wave`.", alt)
    # geschuetzter Bindestrich (U+2011) wird ebenfalls erkannt
    assert [w for _, w, _ in funde("Algorithmus **Color\u2011Fade**.", alt)] == ["Color\u2011Fade"]


def test_anleitungen_nennen_keine_alten_matrix_effektnamen():
    alt, _ = namen()
    dateien = anleitungen()
    assert len(dateien) > 50
    fehler = []
    for pfad in dateien:
        erlaubt, _grund = AUSNAHMEN.get(os.path.relpath(pfad, DOCS).replace(os.sep, "/"), (None, ""))
        for nr, name, neu in funde(_lies(pfad), alt):
            if erlaubt is not None and (not erlaubt or name in erlaubt):
                continue
            fehler.append(f"{os.path.relpath(pfad, REPO)}:{nr}: „{name}“ -> „{neu}“")
    assert not fehler, "Alte Matrix-Effektnamen (vor FM-85):\n" + "\n".join(fehler)


def test_ausnahmen_gibt_es_noch():
    """Eine Ausnahme fuer eine verschwundene Datei faellt auf, statt still zu bleiben."""
    for datei, (_namen, grund) in AUSNAHMEN.items():
        assert os.path.isfile(os.path.join(DOCS, datei)), datei
        assert grund


def test_anleitungen_nennen_die_neuen_namen():
    """Nicht leer pruefen: die zentralen Anleitungen nennen die Oberflaechennamen."""
    editor = _lies(os.path.join(DOCS, "anleitung_vc_widgets", "19_matrix_editor.md"))
    _, oberflaeche = namen()
    for name in ("Einfarbig", "Welle", "Farbverlauf", "Farbüberblendung", "Plasma (Sinus)"):
        assert name in oberflaeche
        assert f"**{name}**" in editor, name
    assert "**Welle**" in _lies(os.path.join(DOCS, "anleitung_buehnen_show", "ANLEITUNG.md"))
