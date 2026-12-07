"""Show-Linter: prüft ein ``show.json``-Dict (oder eine ``.lshow``) gegen die
reflektierten echten Bauteil-Sätze und macht jeden SILENT-SWALLOW-Punkt LAUT,
BEVOR ``save_show`` eine inerte/kaputte Show schreibt.

Bewusst rein über die DICTS (nicht über einen Headless-Roundtrip): ``load_show``
legt ``virtual_console`` roh ab und instanziiert die Widgets nie -> der
Widget-Skip-Pfad würde in einem Roundtrip nie getroffen. Jedes Finding zitiert
die echte ``file:line``, die den Fehler sonst still geschluckt hätte.

Verwendung:
    from src.core.capability.validate import assert_lshow, validate_show_dict
    save_show(OUT)
    assert_lshow(OUT)        # wirft, falls ein ERROR-Finding existiert
"""
from __future__ import annotations

import difflib
import json
import os
import zipfile
from dataclasses import dataclass

from .reflect import Capabilities, get_capabilities

ERROR = "error"
WARNING = "warning"
# TOOL-25: reiner Hinweis — zaehlt weder als Fehler noch als Warnung (auch nicht
# unter ``lint_show --strict``), steht aber in der Ausgabe.
INFO = "info"


@dataclass(frozen=True)
class Finding:
    severity: str            # "error" | "warning"
    code: str                # kurzer Code, z. B. "VC-TYPE", "MX-ALGO"
    where: str               # Pfad in der Show, z. B. "functions[3] 'MH Kreis'"
    message: str
    swallow_site: str = ""   # echte file:line, die das sonst still schluckt

    def __str__(self) -> str:
        tag = {ERROR: "ERROR", INFO: "info "}.get(self.severity, "warn ")
        loc = f"   ({self.swallow_site})" if self.swallow_site else ""
        return f"{tag} [{self.code}] {self.where}: {self.message}{loc}"


class ShowValidationError(Exception):
    """Wird von ``assert_*`` geworfen, wenn ein ERROR-Finding existiert."""

    def __init__(self, findings: list[Finding]):
        self.findings = findings
        errs = [f for f in findings if f.severity == ERROR]
        super().__init__(
            f"{len(errs)} Fehler in der Show:\n" + format_findings(errs))


def _suggest(value, valid) -> str:
    """`` (meintest du 'X'?)`` per difflib, sonst leer."""
    try:
        m = difflib.get_close_matches(str(value), [str(v) for v in valid], n=1, cutoff=0.7)
        return f" (meintest du '{m[0]}'?)" if m else ""
    except Exception:
        return ""


def _normalize_color_target(value):
    """Spiegelt die ASCII->Umlaut-Normalisierung des Loaders (vc_color), damit der
    statische Lint Alt-Shows nicht falsch meldet. Fällt auf Identität zurück, wenn
    das UI-Modul nicht importierbar ist."""
    try:
        from src.ui.virtualconsole.vc_color import normalize_color_target
        return normalize_color_target(value)
    except Exception:
        return value


def _functions_list(show: dict) -> list:
    block = show.get("functions")
    if isinstance(block, dict):
        return block.get("functions", []) or []
    if isinstance(block, list):
        return block
    return []


def _check_patch(show: dict) -> list[Finding]:
    """★★ QA-51: Der ``patch``-Block war komplett ungeprüft.

    Der Lint griff auf genau ZWEI der 27 Show-Blöcke zu (``functions`` und
    ``virtual_console``) — ausgerechnet der Block, der bestimmt, **wo das Licht
    physisch hingeht**, kam nicht vor. Am 2026-08-05 waren alle Gates grün,
    während das Gerät dunkel blieb.

    Geprüft wird, was ohne Hardware und ohne Fixture-Bibliothek entscheidbar
    ist. Die drei Befunde sind bewusst gewählt:

    * **Adressüberlauf** (``address + channel_count - 1 > 512``) — die letzten
      Kanäle des Geräts existieren dann gar nicht; ein 154-Kanal-Panel auf
      Adresse 400 ist zu 60 % stumm, und nichts sagt es.
    * **Überlappung** zweier Geräte im selben Universum — beide schreiben auf
      dieselben Kanäle, das zweite gewinnt. Der häufigste Patch-Fehler
      überhaupt, und er sieht im Programm völlig normal aus.
    * **Fehlender Modusname** — der Loader füllt ihn mit ``""`` auf; die
      Kanalzahl stammt dann aus einer Annahme statt aus dem Profil.

    Nicht geprüft wird, ob Profil und Modus in der Bibliothek existieren: das
    hängt an ``fixtures.db`` und wäre auf einem anderen Rechner ein Fehlalarm.
    Diese Grenze ist Absicht, nicht Vergesslichkeit.
    """
    findings: list[Finding] = []
    patch = show.get("patch")
    if not isinstance(patch, list):
        return findings
    belegt: dict[int, list[tuple[int, int, str]]] = {}
    for i, pf in enumerate(patch):
        if not isinstance(pf, dict):
            continue
        label = str(pf.get("label") or pf.get("name") or f"fid {pf.get('fid')}")
        where = f"patch[{i}] '{label}'"
        try:
            universe = int(pf.get("universe", 1))
            address = int(pf.get("address", 1))
            count = int(pf.get("channel_count", 1))
        except (TypeError, ValueError):
            findings.append(Finding(
                ERROR, "PATCH-ZAHL", where,
                "Universum/Adresse/Kanalzahl ist keine Zahl",
                "show_file.py:196-199 (_to_int schluckt es still)"))
            continue
        if address < 1 or address > 512:
            findings.append(Finding(
                ERROR, "PATCH-ADR", where,
                f"Adresse {address} liegt ausserhalb 1..512",
                "show_file.py:198 (wird still auf 1..512 geklemmt)"))
        if count < 1:
            findings.append(Finding(
                ERROR, "PATCH-KANALZAHL", where,
                f"Kanalzahl {count} ist kleiner als 1",
                "show_file.py:199"))
        ende = address + max(1, count) - 1
        if ende > 512:
            findings.append(Finding(
                ERROR, "PATCH-UEBERLAUF", where,
                f"belegt {address}..{ende} — die Kanaele ueber 512 gibt es "
                f"nicht, das Geraet ist ab dort stumm",
                "show_file.py:198-199"))
        if not str(pf.get("mode_name") or pf.get("mode") or "").strip():
            findings.append(Finding(
                WARNING, "PATCH-MODUS", where,
                "kein Modusname — die Kanalzahl stammt dann aus einer Annahme",
                "show_file.py:196"))
        belegt.setdefault(universe, []).append(
            (address, min(512, ende), label))
    # QA-67: jedes ueberlappende Paar, nicht nur Nachbarn — dieselbe Regel
    # wie die Reparatur beim Laden (sync.validate_and_repair, STAB-26).
    from src.core.patch_ueberlappung import ueberlappende_paare
    for universe, eintraege in sorted(belegt.items()):
        for (a1, e1, l1), (a2, e2, l2) in ueberlappende_paare(eintraege):
            if a2 <= e1:
                findings.append(Finding(
                    ERROR, "PATCH-UEBERLAPPUNG", f"patch (Universum {universe})",
                    f"'{l1}' ({a1}..{e1}) und '{l2}' ({a2}..{e2}) ueberlappen "
                    f"sich — beide schreiben auf dieselben Kanaele",
                    "app_state.add_fixture (prueft die Belegung nicht)"))
    return findings


def validate_show_dict(show: dict, caps: Capabilities | None = None) -> list[Finding]:
    """Validiert ein vollständiges ``show.json``-Dict. Liefert alle Findings
    (Errors + Warnings), nie eine Exception."""
    caps = caps or get_capabilities()
    findings: list[Finding] = []
    known_fids: set[int] = set()
    fid_to_fn: dict[int, dict] = {}

    # ── Funktionen ──────────────────────────────────────────────────────────────
    funcs = _functions_list(show)
    seen_ids: set[int] = set()
    for i, fd in enumerate(funcs):
        if not isinstance(fd, dict):
            continue
        name = fd.get("name", "")
        where = f"functions[{i}] '{name}'"
        fid = fd.get("id")
        if isinstance(fid, int):
            if fid in seen_ids:
                findings.append(Finding(
                    WARNING, "FN-DUP-ID", where,
                    f"doppelte Funktions-ID {fid} (überschreibt still die vorige)",
                    "function_manager.py:528"))
            seen_ids.add(fid)
            known_fids.add(fid)
            fid_to_fn[fid] = fd

        ftype = fd.get("type")
        if caps.function_types and ftype not in caps.function_types:
            findings.append(Finding(
                ERROR, "FN-TYPE", where,
                f"unbekannter Funktionstyp '{ftype}'"
                + _suggest(ftype, caps.function_types)
                + " — wird beim Laden still übersprungen",
                "function_manager.py:477-478"))
            continue

        if ftype == "RGBMatrix":
            findings += _check_matrix(fd, where, caps)
        elif ftype == "EFX":
            findings += _check_efx(fd, where, caps)

    # ── Patch ───────────────────────────────────────────────────────────────────
    findings += _check_patch(show)

    # ── Virtuelle Konsole ───────────────────────────────────────────────────────
    vc = show.get("virtual_console") or {}
    widgets = vc.get("widgets", []) if isinstance(vc, dict) else []
    # CDX-58: ein LEERER Katalog ist ein bekannter Katalog — jeder Verweis
    # haengt dann (letzte Funktion geloescht). Nur wenn der ``functions``-Block
    # ganz fehlt (Teil-Dict), ist unbekannt, welche Funktionen es gibt.
    katalog = known_fids if isinstance(
        show.get("functions"), (dict, list)) else None
    for j, w in enumerate(widgets):
        if isinstance(w, dict):
            findings += _check_widget(
                w, f"virtual_console.widgets[{j}]", caps, katalog, fid_to_fn)

    # TOOL-25: Snap-Verweise der Knoepfe gegen die Snap-Bibliothek der Show.
    # Nur mit ``library``-Block: Alt-Shows ohne ihn erben beim Laden die
    # globalen Snap-Dateien (show_file.py, migrate_from_disk) — welche das
    # sind, weiss der Lint nicht, also kein Fehlalarm.
    if "library" in show:
        findings += snap_verweis_befunde(widgets, show.get("library"))

    return findings


def _function_param_keys(fd: dict, caps: Capabilities) -> frozenset | None:
    """Statisch aufgelöste Param-Key-Menge des KONKRETEN gebundenen Funktionstyps
    (spiegelt ``list_params`` der jeweiligen Function). ``None`` = Typ trägt keine
    reflektierten Param-Keys (dann greift nur der Union-Check). RGBMatrix nutzt die
    Union über alle Algorithmen (``params``/Bindungen akkumulieren über
    Algo-Wechsel — Typ-Präzision reicht, um die QA-05-Bugklasse zu fangen)."""
    ftype = fd.get("type")
    if ftype == "RGBMatrix":
        return caps.matrix_all_param_keys or None
    if ftype == "EFX":
        # FunctionType.EFX ist mehrdeutig (gleicher Typ-Tag): nur die echte Pan/Tilt-
        # ``EfxInstance`` (Diskriminator ``motion``/``speed_hz``, wie in _check_efx)
        # trägt reflektierte ``efx_param_keys``. ``LayeredEffect`` (``layers``) und
        # ``Carousel`` (``pattern``) teilen sich das EFX-Tag, exponieren aber KEINE
        # ``list_params`` -> der maßgebliche Live-Check (``effect_live.list_params``)
        # liefert für sie ``[]`` und flaggt nichts. ``None`` hält den statischen Check
        # konsistent (nur der Union-Check greift) und verhindert die QA-19-Regression,
        # eine gültige Carousel-/Layer-Bindung fälschlich als Fehler zu blocken.
        if bool(fd.get("motion")) or ("speed_hz" in fd):
            return caps.efx_param_keys or None
        return None
    return None


def _check_matrix(fd: dict, where: str, caps: Capabilities) -> list[Finding]:
    out: list[Finding] = []
    algo = fd.get("algorithm")
    if caps.matrix_algorithms and algo not in caps.matrix_algorithms \
            and algo not in caps.matrix_legacy_algorithms:
        out.append(Finding(
            ERROR, "MX-ALGO", where,
            f"unbekannter Matrix-Algorithmus '{algo}'"
            + _suggest(algo, caps.matrix_algorithms)
            + " — lädt still als flaches PLAIN",
            "rgb_matrix.py:1569-1572"))
    style = fd.get("style")
    if style is not None and caps.matrix_styles and style not in caps.matrix_styles:
        out.append(Finding(
            ERROR, "MX-STYLE", where,
            f"unbekannter Matrix-Style '{style}'"
            + _suggest(style, caps.matrix_styles)
            + " — wirft beim Laden, die ganze Matrix fällt weg",
            "rgb_matrix.py:1612"))
    params = fd.get("params") or {}
    # Gegen die globale Matrix-Param-Union prüfen (nicht pro Algo): `params`
    # akkumuliert über Algo-Wechsel, der Renderer liest pro Algo nur die
    # relevanten. So fangen wir echte Tippfehler/Halluzinationen, ohne inaktive
    # Cross-Algo-Keys fälschlich zu melden.
    valid = caps.matrix_all_param_keys
    if isinstance(params, dict) and valid:
        for key in params:
            if key not in valid:
                sugg = _suggest(key, valid)
                out.append(Finding(
                    ERROR if sugg else WARNING, "MX-PARAM", where,
                    f"Param-Key '{key}' ist kein bekannter Matrix-Parameter"
                    + sugg + " — der Renderer liest ihn nie (inert)",
                    "rgb_matrix.py:1405-1407"))
    return out


def _check_efx(fd: dict, where: str, caps: Capabilities) -> list[Finding]:
    out: list[Finding] = []
    # Diskriminator: nur motion/speed_hz -> EfxInstance; layers -> LayeredEffect;
    # pattern -> Carousel; nichts davon -> still übersprungen.
    # VJ-5: der Bildschirm-Clip (``is_vj_clip``) ist ein eigener Untertyp.
    if fd.get("is_vj_clip"):
        return out
    has_disc = bool(fd.get("motion")) or ("speed_hz" in fd) \
        or ("layers" in fd) or ("pattern" in fd)
    if not has_disc:
        out.append(Finding(
            ERROR, "EFX-DISC", where,
            "EFX-Dict ohne Diskriminator (motion/speed_hz/layers/pattern) — "
            "wird beim Laden still übersprungen",
            "function_manager.py:473-474"))
        return out
    # Nur die echte Pan/Tilt-EFX (motion/speed_hz) hat einen EfxAlgorithm; ein
    # falscher Wert wirft hart -> die ganze Funktion fällt weg.
    if bool(fd.get("motion")) or ("speed_hz" in fd):
        algo = fd.get("algorithm")
        if algo is not None and caps.efx_algorithms and algo not in caps.efx_algorithms:
            out.append(Finding(
                ERROR, "EFX-ALGO", where,
                f"unbekannter EFX-Algorithmus '{algo}'"
                + _suggest(algo, caps.efx_algorithms)
                + " — wirft beim Laden, die ganze EFX-Funktion fällt weg",
                "efx.py:882"))
    elif "pattern" in fd:
        pat = fd.get("pattern")
        if caps.carousel_patterns and pat not in caps.carousel_patterns:
            out.append(Finding(
                ERROR, "CAR-PATTERN", where,
                f"unbekanntes Carousel-Pattern '{pat}'"
                + _suggest(pat, caps.carousel_patterns),
                "carousel.py:189-192"))
    return out


# Map: Widget-Typ -> (Dict-Key des Enum-Felds, Capabilities-Attribut, Code,
#                     Default-bei-Unbekannt-Swallow-Site)
_WIDGET_ENUM_FIELDS = {
    "VCButton":   ("action",      "button_actions", "VC-ACTION",      "vc_button.py:1399-1404"),
    "VCSlider":   ("mode",        "slider_modes",   "VC-SLIDERMODE",  "vc_slider.py:816"),
    "VCColor":    ("target",      "color_targets",  "VC-COLORTARGET", "vc_color.py:537"),
    "VCSpeedDial":("target_mode", "speed_targets",  "VC-SPEEDTARGET", "vc_speedial.py:1009"),
}


# Mehrfach-Aktionen, die ``actions[n].function_id`` auswerten
# (``VCButton._execute_extra``).
_AKTIONEN_MIT_FUNKTION = ("function", "effect_action")


def _check_widget(w: dict, where: str, caps: Capabilities,
                  known_fids: set[int] | None,
                  fid_to_fn: dict[int, dict] | None = None) -> list[Finding]:
    """``known_fids``: IDs aller Funktionen der Show. ``None`` = Katalog
    unbekannt (keine Verweis-Pruefung); eine LEERE Menge = es gibt keine
    Funktion, jeder Verweis haengt (CDX-58)."""
    fid_to_fn = fid_to_fn or {}
    out: list[Finding] = []
    wtype = w.get("type")
    if caps.widget_types and wtype not in caps.widget_types:
        out.append(Finding(
            ERROR, "VC-TYPE", where,
            f"unbekannter Widget-Typ '{wtype}'"
            + _suggest(wtype, caps.widget_types)
            + " — verschwindet beim Laden ohne jede Meldung",
            "vc_canvas.py:1285-1287"))
        return out  # Typ unbekannt -> Felder nicht weiter prüfen

    label = f"{where} ({wtype})"

    # VC-IMG: bg_image MUSS ein wohlgeformter Asset-Key sein (<sha1>.<ext>). Ein
    # roher Galerie-Name oder Pfad, der in eine hand-editierte Show geriet, wuerde
    # still kein Bild zeigen (der Loader findet dafuer kein eingebettetes Asset).
    _bgi = w.get("bg_image")
    if isinstance(_bgi, str) and _bgi:
        from src.core.show import vc_assets
        if not vc_assets.is_valid_key(_bgi):
            out.append(Finding(
                WARNING, "VC-BGIMAGE", label,
                f"bg_image '{_bgi}' ist kein gültiger Asset-Key (<sha1>.<ext>) — "
                "der Button zeigt kein Bild (roher Galerie-Name/Pfad statt Key?)",
                "vc_assets.py"))

    # Enum-Feld des Widget-Typs prüfen
    spec = _WIDGET_ENUM_FIELDS.get(wtype)
    if spec:
        key, attr, code, site = spec
        valid = getattr(caps, attr)
        val = w.get(key)
        # ColorTarget: der Loader normalisiert ASCII-Alt-Werte (ue->ü) auf den
        # kanonischen Wert -> Validator spiegelt das, sonst falscher Alarm bei
        # Alt-Shows (siehe vc_color.normalize_color_target).
        check_val = _normalize_color_target(val) if wtype == "VCColor" else val
        if check_val is not None and valid and check_val not in valid:
            out.append(Finding(
                ERROR, code, label,
                f"ungültiger Wert '{val}' für '{key}'"
                + _suggest(val, valid)
                + " — fällt beim Laden still auf den Default zurück",
                site))

    # param_key (Slider/Encoder/Stepper): zuerst gegen die Union aller echten
    # Param-Keys (fängt Tippfehler/Halluzinationen). Ist er global gültig, aber die
    # Bindung (function_id) zeigt auf eine konkrete Funktion, deren Typ diesen Key
    # NICHT trägt -> QA-05-Bugklasse (global gültig, für DIESE Funktion inert):
    # statisch gegen die Param-Keys des gebundenen Funktionstyps prüfen.
    if wtype in ("VCSlider", "VCEncoder", "VCStepper"):
        # CDX-04: Ein VCSlider liest ``param_key`` NUR im ``EffectParam``-Modus
        # (vc_slider.py:268-277). In allen anderen Modi (Level/EffectSpeed/
        # EffectIntensity/GrandMaster/…) ist der serialisierte ``param_key`` inert —
        # ihn dort gegen die gebundene Funktion zu prüfen ist selbst ein Falsch-
        # Positiv, das eine gültige Show über ``assert_show_dict`` am Speichern
        # hindern kann. VCEncoder/VCStepper binden dagegen IMMER einen Effekt-
        # parameter über ``param_key`` (vc_encoder.py:110 / vc_stepper.py) → dort
        # bleibt der Check unbedingt.
        _uses_pk = wtype != "VCSlider" or w.get("mode") == "EffectParam"
        pk = w.get("param_key") if _uses_pk else None
        if pk and caps.all_param_keys and pk not in caps.all_param_keys:
            sugg = _suggest(pk, caps.all_param_keys)
            out.append(Finding(
                ERROR if sugg else WARNING, "VC-PARAMKEY", label,
                f"param_key '{pk}' ist kein bekannter Effekt-Parameter" + sugg
                + " — der Regler bleibt wirkungslos",
                "effect_live.py:100-102"))
        elif pk:
            fid = w.get("function_id")
            fd = fid_to_fn.get(fid) if isinstance(fid, int) else None
            fn_keys = _function_param_keys(fd, caps) if fd is not None else None
            if fn_keys is not None and pk not in fn_keys:
                out.append(Finding(
                    ERROR, "VC-PARAMKEY-FN", label,
                    f"param_key '{pk}' existiert nicht an der gebundenen Funktion "
                    f"{fid} ({fd.get('type')})" + _suggest(pk, fn_keys)
                    + " — global gültig, für DIESE Funktion aber wirkungslos",
                    "effect_live.py:100-102"))

    # tempo_bus_id (offener Satz) -> nur Warnung
    tb = w.get("tempo_bus_id")
    if tb and caps.tempo_bus_always_valid and tb not in caps.tempo_bus_always_valid:
        out.append(Finding(
            WARNING, "VC-TEMPOBUS", label,
            f"tempo_bus_id '{tb}' ist kein fest definierter Bus — "
            "wirkt nur, wenn die Show diesen Bus anlegt",
            "tempo_bus.py:573-576"))

    # Cross-Ref: gebundene Funktions-IDs müssen existieren
    for ref_key in ("function_id", "function_ids"):
        ref = w.get(ref_key)
        refs = ref if isinstance(ref, list) else ([ref] if ref is not None else [])
        for r in refs:
            if (isinstance(r, int) and r > 0 and known_fids is not None
                    and r not in known_fids):
                out.append(Finding(
                    WARNING, "VC-DANGLING", label,
                    f"{ref_key} {r} zeigt auf keine existierende Funktion",
                    "vc_widget.py (function_id-Bindung)"))
    # TOOL-25: Mehrfach-Aktionen tragen je Eintrag eine eigene function_id
    # (vc_button.py, _run_actions) — die blieben bisher ungeprueft.
    # CDX-58: nur die Aktionstypen, die das Feld LESEN (_execute_extra) — ein
    # uebrig gebliebener Wert an ``library_snap``/``snapshot``/… ist inert.
    acts = w.get("actions")
    if isinstance(acts, list):
        for n, entry in enumerate(acts):
            if not isinstance(entry, dict) \
                    or entry.get("type") not in _AKTIONEN_MIT_FUNKTION:
                continue
            r = entry.get("function_id")
            if (isinstance(r, int) and r > 0 and known_fids is not None
                    and r not in known_fids):
                out.append(Finding(
                    WARNING, "VC-DANGLING", label,
                    f"actions[{n}].function_id {r} zeigt auf keine existierende "
                    "Funktion",
                    "vc_button.py (Mehrfach-Aktion)"))

    # Container-Kinder rekursiv prüfen (VCFrame/VCEffectEditor serialisieren ihre
    # Kinder unter "children" — vc_frame.py:271; nur diesen Key rekursieren, NICHT
    # jede beliebige Dict-Liste, sonst werden Nicht-Widget-Einträge wie
    # Cuelist-/Chaser-Schritte fälschlich als Widget-Typen gemeldet).
    children = w.get("children")
    if isinstance(children, list):
        for k, child in enumerate(children):
            if isinstance(child, dict):
                out += _check_widget(
                    child, f"{where}.children[{k}]", caps, known_fids, fid_to_fn)
    return out


# ── TOOL-25: Snap-Verweise der VC-Knoepfe ───────────────────────────────────────
def _als_int(x):
    if isinstance(x, bool):
        return None
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _snap_tabelle(library) -> dict[int, dict]:
    """``library``-Block (SnapLibrary.to_dict) -> {snap_id: snap_dict}."""
    out: dict[int, dict] = {}
    snaps = library.get("snaps") if isinstance(library, dict) else None
    for sd in snaps or []:
        if isinstance(sd, dict):
            sid = _als_int(sd.get("id"))
            if sid is not None:
                out[sid] = sd
    return out


def _knopf_name(w: dict, ort: str) -> str:
    """Lesbarer Ort: Widget-Typ, Beschriftung, Rahmen und Seite."""
    name = f"{w.get('type')} '{w.get('caption', '')}'"
    return f"{name} ({ort})" if ort else name


def _snap_verweise(w: dict) -> list[tuple[str, int]]:
    """(Feld, Snap-ID) aller Snaps, die dieses Widget beim Ausloesen liest.

    VCButton liest ``snap_id``/``snap_ids`` nur in der Aktion ``LibrarySnap``
    (``_snap_binding_for_action``); in jeder anderen Aktion sind sie inert.
    Mehrfach-Aktionen lesen ``actions[n].snap_id`` bei ``type == library_snap``.
    Andere Widget-Arten mit diesen Feldern werden ohne Aktions-Filter geprueft.
    """
    refs: list[tuple[str, int]] = []
    liest_snaps = w.get("type") != "VCButton" or w.get("action") == "LibrarySnap"
    if liest_snaps:
        sid = _als_int(w.get("snap_id"))
        if sid is not None:
            refs.append(("snap_id", sid))
        ids = w.get("snap_ids")
        for x in ids if isinstance(ids, list) else []:
            sid = _als_int(x)
            if sid is not None and ("snap_id", sid) not in refs \
                    and ("snap_ids", sid) not in refs:
                refs.append(("snap_ids", sid))
    acts = w.get("actions")
    for n, entry in enumerate(acts if isinstance(acts, list) else []):
        if isinstance(entry, dict) and entry.get("type") == "library_snap":
            sid = _als_int(entry.get("snap_id"))
            if sid is not None:
                refs.append((f"actions[{n}].snap_id", sid))
    return refs


def _snap_konflikte(ids: list[int], tabelle: dict[int, dict]) -> list[str]:
    """Je Paar (frueher, spaeter) die Kanaele, auf denen der spaetere Snap
    einen ANDEREN Wert setzt — er ueberschreibt den frueheren (Reihenfolge
    wie ``VCButton._all_snap_ids``: snap_id zuerst)."""
    teile: list[str] = []
    for a_i, a in enumerate(ids):
        va = (tabelle.get(a) or {}).get("values") or {}
        for b in ids[a_i + 1:]:
            vb = (tabelle.get(b) or {}).get("values") or {}
            kanaele = []
            for fid, attrs_b in vb.items():
                attrs_a = va.get(fid) if isinstance(va, dict) else None
                if not isinstance(attrs_a, dict) or not isinstance(attrs_b, dict):
                    continue
                for attr, wert_b in attrs_b.items():
                    if attr in attrs_a and attrs_a[attr] != wert_b:
                        kanaele.append(
                            f"Gerät {fid} {attr} {attrs_a[attr]}→{wert_b}")
            if kanaele:
                teile.append(f"Snap {b} überschreibt Snap {a} auf "
                             + ", ".join(sorted(kanaele)))
    return teile


def blackout_ziel_befunde(widgets, gruppen) -> list[Finding]:
    """VCB-44: Blackout-Tasten, deren Ziel nicht (mehr) gilt.

    ``gruppen`` — ``{id: (Name, Ordner, Kennung)}`` der Fixture-Gruppen der Show
    (``AppState.gruppen_steckbriefe``). Geprueft wird mit derselben Regel, mit
    der die Taste ihr Ziel beim Druecken aufloest (``group_ref.ziel_gilt``):

    * ``VC-BLACKOUT-ZIEL`` (Warnung): ein Gruppen-Ziel ist verloren — die Gruppe
      gibt es nicht mehr, oder ihre Nummer gehoert jetzt einer anderen. Die
      Taste schaltet dafuer nichts (und wird dadurch NICHT zum globalen
      Blackout).
    * dito fuer einen Gruppen-NAMEN aus einem alten Layout, den es nicht mehr
      oder mehrfach gibt.

    Nur melden: welche Gruppe gemeint war, weiss nur der Bediener. Rein ueber
    Dicts, ohne Qt und ohne App-Zustand.
    """
    from src.core.group_ref import uid_lesbar, ziel_gilt
    gruppen = gruppen or {}
    je_name: dict[str, int] = {}
    for _gid, (g_name, _ordner, _uid) in gruppen.items():
        je_name[g_name] = je_name.get(g_name, 0) + 1
    out: list[Finding] = []
    hinweis = "vc_button.py (_blackout_pruefen: verlorenes Ziel schaltet nichts)"

    def _pruefe(w: dict, name: str):
        ids = [i for i in (w.get("blackout_group_ids") or [])
               if isinstance(i, int) and not isinstance(i, bool) and i > 0]
        refs = {}
        for r in (w.get("blackout_group_refs") or []):
            if isinstance(r, dict) and isinstance(r.get("id"), int) and "name" in r:
                refs.setdefault(r["id"], r)
        for gid in ids:
            ref = refs.get(gid)
            gemerkt = None if ref is None else (
                ref.get("name"), ref.get("folder") or "", uid_lesbar(ref.get("uid")))
            if ziel_gilt(gemerkt, gruppen.get(gid)):
                continue
            wie = (ref or {}).get("name") or f"#{gid}"
            ordner = (ref or {}).get("folder") or ""
            out.append(Finding(
                WARNING, "VC-BLACKOUT-ZIEL", name,
                f"Blackout-Ziel verloren: Gruppe „{wie}“"
                + (f" ({ordner})" if ordner else "")
                + " gibt es nicht mehr (gelöscht oder aus einer anderen Show) — "
                  "die Taste schaltet dafür nichts. Ziel im Dialog der Taste neu wählen",
                hinweis))
        namen = w.get("blackout_groups_nur_name" if ids else "blackout_groups") or []
        for g_name in namen:
            if not isinstance(g_name, str) or not g_name.strip():
                continue
            anzahl = je_name.get(g_name, 0)
            if anzahl == 1:
                continue
            grund = ("gibt es nicht" if anzahl == 0
                     else f"ist mehrdeutig — {anzahl} Gruppen heißen so")
            out.append(Finding(
                WARNING, "VC-BLACKOUT-ZIEL", name,
                f"Blackout-Ziel: Gruppe „{g_name}“ {grund} — die Taste schaltet "
                "dafür nichts. Ziel im Dialog der Taste neu wählen",
                hinweis))

    def _gehe(liste, ort: str, rahmen: str):
        for j, w in enumerate(liste if isinstance(liste, list) else []):
            if not isinstance(w, dict):
                continue
            pfad = f"{ort}[{j}]"
            seite = w.get("vc_page")
            wo_teile = [t for t in (
                f"in '{rahmen}'" if rahmen else "",
                f"Seite {int(seite) + 1}" if _als_int(seite) is not None and rahmen else "",
                pfad) if t]
            if w.get("action") == "Blackout":
                _pruefe(w, _knopf_name(w, ", ".join(wo_teile)))
            kinder = w.get("children")
            if isinstance(kinder, list):
                _gehe(kinder, f"{pfad}.children",
                      str(w.get("caption", "") or w.get("type", "")))

    _gehe(widgets, "widgets", "")
    return out


def snap_verweis_befunde(widgets, library) -> list[Finding]:
    """Prueft die Snap-Verweise aller VC-Widgets (rekursiv in Rahmen) gegen
    die Snap-Bibliothek (``library``-Block der Show bzw.
    ``get_snap_library().to_dict()``).

    * ``VC-SNAP-DANGLING`` (Warnung): Verweis auf einen Snap, den es nicht gibt.
      ``VCButton._library_snaps`` ueberspringt ihn still — der Knopf tut nichts.
    * ``VC-SNAP-KONFLIKT`` (Hinweis): mehrere Snaps eines Knopfs setzen auf
      demselben Kanal verschiedene Werte. Kann gewollt sein, daher nur Hinweis.

    Rein ueber Dicts, ohne Qt und ohne App-Zustand — damit nutzbar fuer den
    Show-Lint und das „Issues"-Banner (``sync.validate_and_repair``).
    """
    tabelle = _snap_tabelle(library)
    out: list[Finding] = []

    def _gehe(liste, ort: str, rahmen: str):
        for j, w in enumerate(liste if isinstance(liste, list) else []):
            if not isinstance(w, dict):
                continue
            pfad = f"{ort}[{j}]"
            seite = w.get("vc_page")
            wo_teile = [t for t in (
                f"in '{rahmen}'" if rahmen else "",
                f"Seite {int(seite) + 1}" if _als_int(seite) is not None and rahmen else "",
                pfad) if t]
            name = _knopf_name(w, ", ".join(wo_teile))
            refs = _snap_verweise(w)
            for feld, sid in refs:
                if sid not in tabelle:
                    out.append(Finding(
                        WARNING, "VC-SNAP-DANGLING", name,
                        f"{feld} {sid} zeigt auf keinen Snap der Bibliothek "
                        "(gelöscht?) — der Knopf schaltet ihn still nicht",
                        "vc_button.py (_library_snaps überspringt fehlende IDs)"))
            haupt = [sid for feld, sid in refs
                     if feld in ("snap_id", "snap_ids") and sid in tabelle]
            konflikte = _snap_konflikte(haupt, tabelle) if len(haupt) > 1 else []
            if konflikte:
                out.append(Finding(
                    INFO, "VC-SNAP-KONFLIKT", name,
                    "; ".join(konflikte)
                    + " — der spätere Snap gewinnt (nur Hinweis)",
                    "vc_button.py (_apply_library_snap, Reihenfolge)"))
            kinder = w.get("children")
            if isinstance(kinder, list):
                _gehe(kinder, f"{pfad}.children",
                      str(w.get("caption", "") or w.get("type", "")))

    _gehe(widgets, "virtual_console.widgets", "")
    return out


# ── .lshow / Datei-Ebene ────────────────────────────────────────────────────────
def _load_show_json(path: str) -> dict:
    path = os.fspath(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            with zf.open("show.json") as fh:
                return json.load(fh)
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def validate_lshow(path: str, caps: Capabilities | None = None) -> list[Finding]:
    """Validiert eine ``.lshow`` (ZIP mit show.json) oder eine rohe show.json."""
    return validate_show_dict(_load_show_json(path), caps)


def format_findings(findings) -> str:
    return "\n".join(str(f) for f in findings) if findings else "(keine Findings)"


def assert_show_dict(show: dict, caps: Capabilities | None = None) -> None:
    """Wirft ``ShowValidationError``, falls ein ERROR-Finding existiert."""
    findings = validate_show_dict(show, caps)
    if any(f.severity == ERROR for f in findings):
        raise ShowValidationError(findings)


def assert_lshow(path: str, caps: Capabilities | None = None) -> None:
    """Wie ``assert_show_dict``, aber für eine ``.lshow``-Datei."""
    findings = validate_lshow(path, caps)
    if any(f.severity == ERROR for f in findings):
        raise ShowValidationError(findings)


# ── Bindungs-BEWUSSTE Live-Checks (gegen die laufende Engine, nach load_show) ────
# Ergänzen die statischen Dict-Checks: prüfen param_key / effect_action_key gegen
# die ECHTEN list_params/list_actions der GEBUNDENEN Funktion (#5/#16). Braucht
# einen geladenen FunctionManager (effect_live), daher getrennt vom statischen Teil.
def _live_check_widgets(widgets, effect_live) -> list[Finding]:
    out: list[Finding] = []
    for j, w in enumerate(widgets):
        if not isinstance(w, dict):
            continue
        where = f"vc.widget[{j}] ({w.get('type')})"
        fid = w.get("function_id")
        if isinstance(fid, int) and fid > 0:
            if w.get("type") in ("VCSlider", "VCEncoder", "VCStepper"):
                pk = w.get("param_key")
                if pk:
                    keys = {getattr(s, "key", None) for s in effect_live.list_params(fid)}
                    keys.discard(None)
                    if keys and pk not in keys:
                        out.append(Finding(
                            ERROR, "VC-PARAMKEY-LIVE", where,
                            f"param_key '{pk}' existiert NICHT an der gebundenen "
                            f"Funktion {fid}" + _suggest(pk, keys)
                            + " — der Regler bleibt wirkungslos",
                            "effect_live.py:100-102"))
            if w.get("type") == "VCButton" and w.get("action") == "EffectAction":
                ak = w.get("effect_action_key")
                if ak:
                    actions = {k for k, _ in effect_live.list_actions(fid)}
                    if actions and ak not in actions:
                        out.append(Finding(
                            ERROR, "VC-ACTION-LIVE", where,
                            f"effect_action_key '{ak}' ist an Funktion {fid} keine "
                            f"gültige Aktion" + _suggest(ak, actions)
                            + " — der Button löst nichts aus",
                            "vc_button.py:723-734"))
        children = w.get("children")
        if isinstance(children, list):
            out += _live_check_widgets(children, effect_live)
    return out


def validate_show_live(state=None) -> list[Finding]:
    """Bindungs-bewusste Checks gegen die LAUFENDE Engine (nach ``load_show`` bzw.
    in einem Build-Skript mit geladenem ``FunctionManager``): prüft param_key /
    effect_action_key der VC-Widgets gegen die ECHTEN ``effect_live.list_params`` /
    ``list_actions`` der gebundenen Funktion. Liefert Findings, nie eine Exception.

    Anders als ``validate_show_dict`` (statisch über die Union aller Param-Keys)
    ist das hier BINDUNGS-präzise: ein für die gebundene Funktion/Algo inerter,
    aber global existierender Param-Key wird hier gefangen (#5), ebenso eine an den
    falschen Funktionstyp gebundene Effekt-Aktion (#16)."""
    findings: list[Finding] = []
    try:
        from src.core.engine import effect_live
    except Exception:
        return findings
    if state is None:
        try:
            from src.core.app_state import get_state
            state = get_state()
        except Exception:
            return findings
    vc = getattr(state, "_vc_layout", {}) or {}
    widgets = vc.get("widgets", []) if isinstance(vc, dict) else []
    return _live_check_widgets(widgets, effect_live)
