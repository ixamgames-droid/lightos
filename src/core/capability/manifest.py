"""Manifest-Emitter: serialisiert die reflektierten Capabilities zu einem
maschinenlesbaren ``capability_manifest.json`` + einem menschenlesbaren
``CAPABILITIES.md`` (dem Agenten-Vertrag, den man VOR dem Show-Bau liest).

Beides wird aus dem Code generiert (``reflect`` + ``ALGO_META`` + die echten
``list_params()``), nie von Hand editiert. Ein Test (test_capability_manifest)
regeneriert + difft → schlägt fehl, sobald Code und committetes Manifest
auseinanderlaufen (neue/umbenannte Capability).

BEWUSST NICHT enthalten: die Fixture-Bibliothek (maschinenabhängig, 1764+ via
QXF-Import) — die wird zur Laufzeit über ``fixture_db.get_all_manufacturers()``
abgefragt, nicht ins reproduzierbare Manifest geschrieben.
"""
from __future__ import annotations

import os

from ..qt_plattform import offscreen_fuer_werkzeuge

offscreen_fuer_werkzeuge()      # STAB-34: nie in eine laufende App hinein

from .reflect import get_capabilities

MANIFEST_JSON = "capability_manifest.json"
MANIFEST_MD = "CAPABILITIES.md"


def _spec_to_dict(spec) -> dict:
    """Serialisiert eine ParamSpec kompakt (key/label/kind/range/options)."""
    d: dict = {
        "key": getattr(spec, "key", None),
        "label": getattr(spec, "label", ""),
        "kind": getattr(spec, "kind", ""),
    }
    kind = d["kind"]
    if kind in ("int", "float"):
        lo, hi = getattr(spec, "min", 0.0), getattr(spec, "max", 0.0)
        if lo or hi:
            d["range"] = [lo, hi]
    opts = getattr(spec, "options", ()) or ()
    if opts:
        # options können (wert,) oder (wert,label) sein -> nur die Werte.
        d["options"] = [o[0] if isinstance(o, (list, tuple)) else o for o in opts]
    return d


def _matrix_algorithms() -> dict:
    """Pro Matrix-Algorithmus alle gueltigen rich ParamSpecs.

    ``RgbMatrixInstance.list_params()`` ist bewusst UI-dynamisch (Style + when).
    Das Manifest ist dagegen ein Bauvertrag und muss die UNION aller Styles und
    bedingten Parameter enthalten, damit legitime Show-Dateien nicht abgelehnt
    werden."""
    out: dict = {}
    try:
        from src.core.engine.rgb_matrix import (
            RgbAlgorithm, RgbMatrixInstance, MatrixStyle,
        )
        from src.core.engine.rgb_matrix_meta import ALGO_META
    except Exception:
        return out
    try:
        m = RgbMatrixInstance()
    except Exception:
        m = None
    for algo in RgbAlgorithm:
        entry: dict = {}
        meta = ALGO_META.get(algo)
        if meta is not None:
            entry["colors"] = int(getattr(meta, "colors", 0))
            entry["has_direction"] = bool(getattr(meta, "direction", False))
        if m is not None:
            try:
                m.algorithm = algo
                by_key = {}
                for style in MatrixStyle:
                    m.style = style
                    m.params = {}
                    for spec in m.list_params():
                        by_key.setdefault(spec.key, spec)
                ordered_keys = (
                    "speed", "intensity", "offset",
                    "intensity_min", "intensity_max",
                    "shutter_min", "shutter_max",
                    "tempo_bus_id", "tempo_multiplier", "phase_offset",
                    "env_fade_in", "env_fade_out", "env_fade",
                    "direction", "colors",
                )
                specs = [by_key[key] for key in ordered_keys if key in by_key]
                if meta is not None:
                    specs.extend(meta.params)
                entry["params"] = [_spec_to_dict(spec) for spec in specs]
            except Exception:
                entry["params"] = []
        out[algo.value] = entry
    return out


def _efx_params() -> list:
    try:
        from src.core.engine.efx import EfxInstance
        return [_spec_to_dict(s) for s in EfxInstance().list_params()]
    except Exception:
        return []


def _bildschirm() -> dict:
    """VJ-1: Bildschirm als Fixture — Modi, Kanaele je Bereich, Inhalte."""
    try:
        from src.core.vj import bildschirm_profil as BP
        from src.core.vj import clip as VC
        from src.core.vj import vorlagen as VV
        from src.core.vj import paletten as _VJP
        from src.core.vj import drehung as _VJD
        from src.core.vj import zeitleiste as _ZL
        from src.core.vj.katalog import INHALTE, dmx_bereich
        from src.core.vj.takt import FANG_RASTER
    except Exception:
        return {}
    return {
        "fixture_type": BP.TYP,
        "patch": ("src.core.vj.bildschirm_profil.bildschirm_patchen(state, zeilen, "
                  "spalten, clip=False)"),
        "modes": [BP.modus_name(z, sp) for z, sp in BP.RASTER],
        # VJ-5: Clip-Modi = VJ-1-Kanaele + je Bereich angehaengt vj_clip/vj_overlay.
        "clip_modes": [BP.modus_name(z, sp, True) for z, sp in BP.RASTER],
        "kanaele_je_bereich_angehaengt": list(BP.CLIP_ATTRS),
        "clip_bank": {"plaetze": [1, BP.BANK_PLAETZE], "aus": 0,
                      "tabelle": "vj_clipbank",
                      "api": "src.core.vj.clipbank (belegen, leeren, verschieben)"},
        "clip": {"funktion": "EFX + is_vj_clip (src.core.engine.vj_clip.VjClip)",
                 "max_ebenen": VC.MAX_EBENEN, "mischmodi": list(VC.MISCHMODI),
                 "modulator_quellen": list(VC.QUELLEN),
                 "max_laenge_beats": VC.MAX_LAENGE_BEATS},
        "fang": {k: v for k, v in FANG_RASTER.items()},
        # VJ-7: Live-Raster — jeder Klick nur set_programmer_value.
        "live": {"api": "src.core.vj.live.LiveSteuerung (starten, gate, "
                        "spalte_starten, jetzt, master_setzen, dimmer_setzen, "
                        "weiss, stotter, schwarz, look_als_cue, fang_setzen, "
                        "legato_setzen, autopilot_starten, autopilot_ticken)",
                 "spalten": 6, "zeilen": ["clip", "overlay"],
                 "autopilot": {"schritte": 16, "schritt_beats": [4, 8, 16, 32],
                               "saat": "gleiche Folge = gleiche Reihenfolge",
                               "stopp": "Tipp, Gate, Spaltenstart, Clear"},
                 "legato": "bildschirm_angaben.legato (Abspielposition bleibt)",
                 "ansicht": "Playback → Visual Deck; Programmer-Reiter Bildschirm"},
        # VJ-11: dieselbe Logik aus der Virtuellen Konsole.
        "vc": {"api": "src.core.vj.vc_anbindung (clip_taste, look_taste, "
                      "jetzt_taste, weiss_taste, stotter_taste, loslassen)",
               "widget": "VCClipLauncher (Bereiche × Plaetze, Countdown-Ring, "
                         "Toggle/Gate, Seiten, Paletten-Zeile VJ-19)",
               "tasten": ["VjClip", "VjLook", "VjJetzt", "VjWeiss", "VjStotter",
                          "VjPalette"],
               "fader": "VCSlider Programmer + Gruppe: intensity (Master), "
                        "intensity#k (Bereichs-Dimmer)"},
        # VJ-8: VJ-Editor (Vorlagen, Ebenen-Stapel, „+ Beat“, Remix).
        "editor": {"api": "src.core.vj.editor.Arbeitskopie (stapeln, beat_setzen, "
                          "remix, remix_zurueck, makro_setzen, speichern, als_vorlage)",
                   "vorlagen_eingebaut": len(VV.EINGEBAUT),
                   "arten": [a for a, _n in VV.ARTEN],
                   "meine": "app_data_dir()/" + VV.ORDNER_NAME,
                   "ansicht": "Playback → VJ-Editor; Visual Deck ✎/Kachel "
                              "„Bearbeiten“; Programmer-Reiter Bildschirm ✎",
                   # VJ-9: Beat-Zeitleiste mit Uebergaengen und Lied-Raster.
                   "zeitleiste": {
                       "api": "src.core.vj.editor.Arbeitskopie (block_verschieben, "
                              "block_laenge, block_teilen, block_loeschen, "
                              "block_duplizieren, uebergang_setzen, lied_setzen, "
                              "auf_abschnitte_schneiden); src.core.vj.zeitleiste "
                              "(einrasten, lied_raster)",
                       "raster": [k for k, _n, _b in _ZL.RASTER],
                       "uebergaenge": list(VC.UEBERGANG_ARTEN),
                       "lied_raster": "BpmTimeline (beats_ms, downbeats_ms, "
                                      "sections); ohne Analyse 4/4"}},
        # VJ-6: importierte Videos (Hash, Proxy, Sprite) und Zeitmodi.
        "medien": {"api": "src.core.vj.medien (importieren, ImportAuftrag, aufnehmen, "
                          "fehlende); src.core.vj.video (VideoErzeuger, medienzeit)",
                   "tabelle": "vj_media", "show_block": "vj_media",
                   "ordner": "app_data_dir()/vj_media/<sha256> "
                             "(LIGHTOS_VJ_MEDIA_DIR)",
                   "block_param": "medien = \"vj:<sha256>\"",
                   "zeitmodi": ["echtzeit", "strecken", "neustart", "halten"],
                   "proxy": "MJPEG 720p, alle Bilder Schluesselbilder",
                   "grenze_4k_je_ausgabe": 1,
                   "ansicht": "VJ-Editor Inspektor „Video wählen …“ "
                              "(src.ui.vj.medien_dialog.MedienDialog)"},
        # VJ-17: Web-Bildschirm — Browser-Geraet zeigt das Renderer-Bild.
        "web": {"ausgaben": [BP.AUSGABE_MONITOR, BP.AUSGABE_WEB],
                "angaben": "bildschirm_angaben.ausgabe/web_fps/web_qualitaet/"
                           "web_vorlauf_ms",
                "fps": [1, BP.WEB_FPS_MAX], "fps_standard": BP.WEB_FPS_STANDARD,
                "seite": "/bildschirm/<fid>?k=<Bildschirm-Schluessel>",
                "bild": "GET /bildschirm/<fid>/bild?nach=<nr> (JPEG, Long-Poll)",
                "api": "src.web.bildschirm.WebSender",
                "ansicht": "Ausgabe → Bildschirme (VJ) → Monitor „Web-Bildschirm "
                           "(Browser)“, „Web…“"},
        # VJ-12: eigener Ausgabeprozess je Bildschirm (umschaltbar).
        "ausgabeprozess": {
            "api": "src.core.vj.ausgabe.VjAusgabe (prozess_starten, prozess_stoppen, "
                   "prozess_status)",
            "einstellung": "BildschirmAngaben.prozess (\"\" = Standard, \"an\", \"aus\")",
            "standard_an": bool(BP.PROZESS_STANDARD),
            "status": ["antwortet", "startet", "antwortet nicht", "fehlgeschlagen"],
            "rueckfall": "Render-Thread im App-Prozess (VJ-1)",
            "ansicht": "Ausgabe → Bildschirme (VJ)… → „eigener Prozess“"},
        # VJ-19: Bildschirm-Paletten = PaletteType.SCREEN im PaletteManager.
        "paletten": {"api": "src.core.vj.paletten (aus_programmer, anwenden, "
                            "look_als_palette, speichern, ziele)",
                     "typ": "Screen",
                     "gruppen": list(_VJP.GRUPPEN),
                     "standard": list(_VJP.STANDARD),
                     "nie": "intensity (Master)",
                     "ansicht": "Programmer-Reiter Bildschirm; Visual Deck "
                                "„Als Palette“/„Look → Palette“; VC-Taste VjPalette"},
        "kanal_1": "intensity (Master, Default 0)",
        "kanaele_je_bereich": list(BP.BEREICH_ATTRS),
        "textarten": [n for n, _t in BP.TEXTARTEN],
        # VJ-20: Schrift drehen — Textarten „dreh_*“ (Voreinstellungen).
        "schrift_drehen": {"api": "src.core.vj.drehung (Drehung, winkel, abbilden)",
                           "achsen": list(_VJD.ACHSEN),
                           "modi": list(_VJD.MODI),
                           "textarten": list(_VJD.VOREINSTELLUNGEN),
                           "tempo": "vj_tempo (128 = Takt, 192 = 2x, 64 = ½x); "
                                    "frei = U/min x vj_tempo"},
        "inhalte": [{"id": i.id, "key": i.schluessel, "name": i.name,
                     "dmx": list(dmx_bereich(i.id))} for i in INHALTE],
    }


def build_manifest() -> dict:
    """Baut das deterministische Manifest-Dict (alles sortiert → diff-stabil)."""
    c = get_capabilities()

    def S(fs):
        return sorted(fs)

    return {
        "_about": "GENERATED — nicht von Hand editieren. Neu erzeugen mit "
                  "tools/gen_capabilities.py. Quelle: src/core/capability/reflect.py.",
        "show_version": c.show_version,
        "asymmetry_warnings": [
            "Falscher RGB-Matrix-Algorithmus -> laedt STILL als flaches PLAIN "
            "(rgb_matrix.py:1569). Falscher EFX-Algorithmus (efx.py:882) ODER "
            "Matrix-Style (rgb_matrix.py:1612) -> wirft beim Laden, die GANZE "
            "Funktion faellt weg. Gegensaetzlich, beide unsichtbar.",
            "Daher beim Bauen IMMER das echte Enum-Member konstruieren "
            "(RgbAlgorithm.FIRE, EfxAlgorithm.CIRCLE, MatrixStyle.RGBW) — ein "
            "falscher Enum-NAME wirft sofort AttributeError, bevor der stille "
            "Loader den Wert je sieht.",
        ],
        "widget_types": S(c.widget_types),
        "button_actions": S(c.button_actions),
        "slider_modes": S(c.slider_modes),
        "speed_targets": S(c.speed_targets),
        "color_targets": S(c.color_targets),
        "color_targets_note": "ColorTarget-Werte sind deutsche Anzeige-Strings "
                              "(z. B. 'Effekt Farbe 1'), NICHT die Attribut-Namen.",
        "encoder_modes": S(c.encoder_modes),
        "matrix_styles": S(c.matrix_styles),
        "matrix_algorithms": _matrix_algorithms(),
        "matrix_legacy_algorithms": S(c.matrix_legacy_algorithms),
        "efx_algorithms": S(c.efx_algorithms),
        "efx_params": _efx_params(),
        "carousel_patterns": S(c.carousel_patterns),
        "function_types": S(c.function_types),
        "run_orders": S(c.run_orders),
        "directions": S(c.directions),
        "cue_stack_modes": S(c.cue_stack_modes),
        "tempo_buses_always_valid": S(c.tempo_bus_always_valid),
        "curve_names": S(c.curve_names),
        "bildschirm": _bildschirm(),
        "fixtures_note": "Die Fixture-Bibliothek ist maschinenabhaengig und NICHT "
                         "Teil dieses Manifests. Zur Laufzeit abfragen: "
                         "fixture_db.get_all_manufacturers() -> FixtureProfile."
                         "short_name/.modes[].channels[]. Patch via "
                         "state.add_fixture(PatchedFixture(...)).",
    }


# ── Markdown-Rendering (der menschenlesbare Agenten-Vertrag) ─────────────────────
def _md_list(values) -> str:
    return ", ".join(f"`{v}`" for v in values) if values else "_(keine)_"


def render_markdown(man: dict | None = None) -> str:
    man = man or build_manifest()
    L: list[str] = []
    L.append("# LightOS — Capability-Manifest (Agenten-Vertrag)")
    L.append("")
    L.append("> **GENERIERT — nicht von Hand editieren.** Neu erzeugen mit "
             "`tools/gen_capabilities.py`. Diese Datei listet, welche Bausteine in "
             "LightOS WIRKLICH existieren. Beim Bauen einer Show NUR diese nutzen — "
             "alles andere wird beim Laden still verschluckt (inert) oder droppt die "
             "ganze Funktion.")
    L.append(f"> Show-Version: `{man.get('show_version', '?')}`")
    L.append("")
    L.append("## ⚠️ Zuerst lesen — die zwei Asymmetrien")
    for w in man.get("asymmetry_warnings", []):
        L.append(f"- {w}")
    L.append("")
    L.append("## Virtuelle Konsole")
    L.append(f"- **Widget-Typen** ({len(man['widget_types'])}): {_md_list(man['widget_types'])}")
    L.append(f"- **ButtonAction** ({len(man['button_actions'])}): {_md_list(man['button_actions'])}")
    L.append(f"- **SliderMode** ({len(man['slider_modes'])}): {_md_list(man['slider_modes'])}")
    L.append(f"- **SpeedTarget** ({len(man['speed_targets'])}): {_md_list(man['speed_targets'])}")
    L.append(f"- **ColorTarget** ({len(man['color_targets'])}): {_md_list(man['color_targets'])}")
    L.append(f"  - _{man.get('color_targets_note', '')}_")
    L.append(f"- **EncoderMidiMode**: {_md_list(man['encoder_modes'])}")
    L.append("")
    L.append("## Funktionen")
    L.append(f"- **FunctionType** ({len(man['function_types'])}): {_md_list(man['function_types'])}")
    L.append(f"- **RunOrder**: {_md_list(man['run_orders'])} · **Direction**: {_md_list(man['directions'])}")
    L.append(f"- **CarouselPattern**: {_md_list(man['carousel_patterns'])}")
    L.append(f"- **CueStack-Modi**: {_md_list(man['cue_stack_modes'])}")
    L.append("")
    L.append("## RGB-Matrix")
    L.append(f"- **Styles**: {_md_list(man['matrix_styles'])}")
    L.append(f"- **Legacy-Algo-Aliase** (werden migriert): {_md_list(man['matrix_legacy_algorithms'])}")
    L.append("- **Algorithmen + gültige Parameter** (`params`-Keys; pro Algo gilt "
             "universell + algo-spezifisch):")
    L.append("")
    for algo, info in (man.get("matrix_algorithms") or {}).items():
        params = info.get("params", [])
        # nur die algo-spezifischen + select/range-tragenden Keys kompakt zeigen
        parts = []
        for p in params:
            seg = p["key"]
            if p.get("options"):
                seg += "(" + "/".join(str(o) for o in p["options"]) + ")"
            elif p.get("range"):
                seg += f"({p['range'][0]}–{p['range'][1]})"
            parts.append(seg)
        cflag = f" · Farben: {info.get('colors', 0)}" if "colors" in info else ""
        L.append(f"  - **{algo}**{cflag}: {_md_list_keys(parts)}")
    L.append("")
    L.append("## EFX (Pan/Tilt-Bewegung)")
    L.append(f"- **Algorithmen**: {_md_list(man['efx_algorithms'])}")
    efx_keys = [p["key"] for p in man.get("efx_params", [])]
    L.append(f"- **Live-Parameter** ({len(efx_keys)}): {_md_list(efx_keys)}")
    L.append("")
    L.append("## Tempo / Kurven")
    L.append(f"- **Tempo-Buses (immer gültig)**: {_md_list(man['tempo_buses_always_valid'])} "
             "(weitere via `ensure_bus` möglich — offener Satz)")
    L.append(f"- **Kurven (env_curve)**: {_md_list(man['curve_names'])}")
    L.append("")
    bs = man.get("bildschirm") or {}
    if bs:
        L.append("## Bildschirm (VJ)")
        L.append(f"- **fixture_type** `{bs.get('fixture_type')}` · Patchen: "
                 f"`{bs.get('patch')}`")
        L.append(f"- **Modi**: {_md_list(bs.get('modes', []))} · Kanal 1: "
                 f"{bs.get('kanal_1', '')}")
        L.append(f"- **Kanäle je Bereich**: {_md_list(bs.get('kanaele_je_bereich', []))}")
        L.append(f"- **Textarten** (`vj_textart`, je 8): {_md_list(bs.get('textarten', []))}")
        if bs.get("schrift_drehen"):
            dr = bs["schrift_drehen"]
            L.append(f"- **Schrift drehen** (VJ-20, `{dr.get('api', '')}`): Achsen "
                     f"{_md_list(dr.get('achsen', []))}, Kurven {_md_list(dr.get('modi', []))}; "
                     f"Tempo {dr.get('tempo', '')}")
        if bs.get("clip_modes"):
            cl = bs.get("clip") or {}
            L.append(f"- **Clip-Modi** (VJ-5, `clip=True`): {_md_list(bs['clip_modes'])} · "
                     f"je Bereich angehängt: "
                     f"{_md_list(bs.get('kanaele_je_bereich_angehaengt', []))} "
                     f"(Wert = Platz der Clip-Bank, 0 = aus)")
            L.append(f"- **Clip** ({cl.get('funktion', '')}): bis {cl.get('max_ebenen')} "
                     f"Ebenen, Mischmodi {_md_list(cl.get('mischmodi', []))}, "
                     f"Modulator-Quellen {_md_list(cl.get('modulator_quellen', []))}")
            L.append("- **Fang** (Beats): " + ", ".join(
                f"`{k}` {v:g}" for k, v in (bs.get("fang") or {}).items()))
        if bs.get("live"):
            lv = bs["live"]
            L.append(f"- **Live-Raster** (VJ-7, {lv.get('ansicht', '')}): "
                     f"{_md_list(lv.get('zeilen', []))} × {lv.get('spalten')} Looks · "
                     f"`{lv.get('api', '')}` · jeder Klick nur "
                     f"`set_programmer_value` (⚡ Jetzt/Schwarz schreiben nichts)")
        if bs.get("vc"):
            vc = bs["vc"]
            L.append(f"- **Virtuelle Konsole** (VJ-11): Widget {vc.get('widget', '')} · "
                     f"Tasten {_md_list(vc.get('tasten', []))} · Fader: "
                     f"{vc.get('fader', '')} · `{vc.get('api', '')}`")
        if bs.get("editor"):
            ed = bs["editor"]
            L.append(f"- **VJ-Editor** (VJ-8, {ed.get('ansicht', '')}): "
                     f"{ed.get('vorlagen_eingebaut')} eingebaute Vorlagen, Filter "
                     f"{_md_list(ed.get('arten', []))} · „Meine“ in "
                     f"`{ed.get('meine', '')}` · `{ed.get('api', '')}`")
            zl = ed.get("zeitleiste") or {}
            if zl:
                L.append(f"- **VJ-Zeitleiste** (VJ-9): Raster "
                         f"{_md_list(zl.get('raster', []))}, Übergänge "
                         f"{_md_list(zl.get('uebergaenge', []))}, Lied-Raster "
                         f"{zl.get('lied_raster', '')} · `{zl.get('api', '')}`")
        if bs.get("web"):
            wb = bs["web"]
            L.append(f"- **Web-Bildschirm** (VJ-17, {wb.get('ansicht', '')}): "
                     f"Seite `{wb.get('seite', '')}`, Bild `{wb.get('bild', '')}`, "
                     f"bis {wb.get('fps', [0, 0])[1]} Bilder/s · nur anzeigen · "
                     f"`{wb.get('api', '')}`")
        if bs.get("paletten"):
            pa = bs["paletten"]
            L.append(f"- **Bildschirm-Paletten** (VJ-19, {pa.get('ansicht', '')}): "
                     f"PaletteType `{pa.get('typ', '')}`, Gruppen "
                     f"{_md_list(pa.get('gruppen', []))}, Standard "
                     f"{_md_list(pa.get('standard', []))}, nie {pa.get('nie', '')} · "
                     f"`{pa.get('api', '')}`")
        L.append("- **Inhalte** (`vj_inhalt`, DMX-Bereich): " + ", ".join(
            f"`{i['key']}` {i['dmx'][0]}–{i['dmx'][1]}" for i in bs.get("inhalte", [])))
        L.append("")
    L.append("## Fixtures")
    L.append(f"- _{man.get('fixtures_note', '')}_")
    L.append("")
    return "\n".join(L)


def _md_list_keys(values) -> str:
    return ", ".join(f"`{v}`" for v in values) if values else "_(keine Extra-Params)_"


def write_manifest(out_dir: str) -> tuple[str, str]:
    """Schreibt JSON + MD nach ``out_dir``. Liefert (json_path, md_path)."""
    import json
    man = build_manifest()
    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, MANIFEST_JSON)
    md_path = os.path.join(out_dir, MANIFEST_MD)
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(man, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(render_markdown(man))
    return json_path, md_path
