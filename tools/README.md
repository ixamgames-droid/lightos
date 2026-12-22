# tools/ — Werkzeug-Index

> **Generiert** von `tools/gen_tools_index.py` — nicht von Hand pflegen;
> nach neuem/umbenanntem Tool den Generator laufen lassen
> (`tests/test_tools_index.py` erinnert daran). Zweck-Zeile = erste
> Docstring-/Synopsis-Zeile des Skripts.

Die meisten Aufgaben brauchen nur die erste Gruppe.

## Alltag: Tests, Tafel, Merge, Bilder

| Werkzeug | Zweck |
|---|---|
| `anleitungsbilder.py` | DOC-16: Anleitungsbilder reproduzierbar aus dem Code erzeugen. |
| `app.ps1` | LightOS App-Treiber — App starten/stoppen/warten/screenshotten aus EINEM Skript. |
| `app.sh` | tools/app.sh — Linux-Pendant zu tools/app.ps1 (App-Steuerung fuer UI-Verifikation). |
| `backlog_ids.py` | Naechste freie Backlog-ID — ueber ALLE Zweige, nicht nur den eigenen. |
| `gen_capabilities.py` | Erzeugt den Agenten-Vertrag aus dem Code: docs/CAPABILITIES.md + |
| `pr_bereit.py` | PROC-03 — ist ein offener PR wirklich pruefbar gruen, oder sieht er nur so aus? |
| `pr_ci_status.py` | PROC-10: unterscheidet "alle Checks gruen" von "es gibt gar keine Checks". |
| `session_claim.py` | session_claim.py — Belegzettel fuer parallel arbeitende Claude-Sitzungen. |
| `verify_loop.ps1` | tools/verify_loop.ps1 - Test-Gate fuer den LightOS Loop-Modus |
| `verify_loop.sh` | tools/verify_loop.sh — Test-Gate fuer Linux/macOS (Pendant zu verify_loop.ps1). |
| `verify_segmented.ps1` | tools/verify_segmented.ps1 - Test-Gate in Segmenten (Windows-Pendant zu tools/verify_segmented.sh). |
| `verify_segmented.sh` | tools/verify_segmented.sh — Test-Gate in Segmenten (Linux-Pendant zu run_tests.ps1 -Isolate). |

## Demo- und Test-Shows bauen

| Werkzeug | Zweck |
|---|---|
| `build_apc_test_show.py` | KOMPLETTE Test-/Demo-Show fuer Davids reale Hardware: |
| `build_buehnen_show_2026.py` | DOC-60: Grosse Buehnen-Show 2026 — Laser, Nebel, PARs, Moving Heads, Strobes. |
| `build_demo_rgb_par.py` | Demo-Show "Demo RGB PAR" — 4x RGB-PAR mit einer 4-Cue-Cueliste. |
| `build_demo_show_full.py` | DEMO SHOW FULL — komplette, nach ZWECK organisierte Show auf Davids realem Rig. |
| `build_demo_zq_show.py` | Demo-/Bühnen-Show fuer Davids reale Hardware (DMO-01, Masterplan 2026-06-08): |
| `build_dimmer_farbe_combo.py` | Dimmer + Farbe frei kombinieren — EINE VC-Bank fuer Davids 8 PAR (ZQ01424 RGBW). |
| `build_event_demo_2026.py` | EVENT-DEMO 2026 — grosse, vollstaendige Demo-Show fuer ein Event. |
| `build_farb_fx_vc_show.py` | FARB-/EFFEKT-VC-SHOW — 4-Seiten Virtual Console fuer Davids Rig. |
| `build_farbprobe_3d.py` | Probe-Show „Farbprobe 3D" — Geraete OHNE RGB-Kanaele im 3D-Visualizer. |
| `build_feature_showcase.py` | FEATURE-SHOWCASE — die "alles drin"-Test-/Demo-Show. |
| `build_feature_test_show.py` | FEATURE-TEST-SHOW — spielt ALLE neuen Funktionen vom 2026-06-12 durch. |
| `build_full_show.py` | Komplette Demo-Lightshow fuer 3 RGBW-PARs + APC mini mk2 (v4). |
| `build_grosse_demo_show_2026.py` | Grosse Demo-/Testshow 2026 — ~30 Fixtures, mehrere VC-Bank-Seiten, animierte |
| `build_grosses_rig.py` | Grosses Rig 2026 — komplette Show mit Trassen-Rig (Davids Auftrag 2026-07-08). |
| `build_hochzeit_komplett.py` | HOCHZEIT KOMPLETT 2026 — Feature-Demo auf Davids Hochzeits-Rig. |
| `build_komplett_demo_show.py` | KOMPLETT-DEMO-SHOW: alle Features der Software auf Davids realer Hardware. |
| `build_laser_gobo_test.py` | „Laser Gobo Test 2026" — Test-Show mit Laser + Gobo-Moving-Heads + PARs + Nebel |
| `build_live_demo_show.py` | Demo-Show fuer das LIVE-PROGRAMMING der RGB-Matrix (Phase 7 der Matrix-Initiative). |
| `build_live_edit_show.py` | LIVE-EDIT-SHOW — vordefinierte Effekte live einmappen & bearbeiten (Quadranten). |
| `build_mega_arena_2026.py` | MEGA ARENA SHOW 2026 — die grosse Hardstyle-Arena-Demo auf einem 4-Trassen-Rig. |
| `build_movinghead_show.py` | LEIT-DEMO-SHOW: Moving Heads + PARs + APC mini (Moving-Head-Initiative). |
| `build_musik_show_2026.py` | MUSIK SHOW 2026 — Auto-Lichtshow, die zur Musik im BPM-Takt mitläuft. |
| `build_neue_demo_show.py` | NEUE DEMO 2026 — Quadranten-Layout + echtes PLAYBACK, alles auf einer Show. |
| `build_neuheiten_demo.py` | Vorfuehr-Show fuer die Neuerungen aus dem Lauf vom 19.-24.08.2026. |
| `build_party_demo_show.py` | PARTY DEMO 2026 — BPM-getaktete Party-Show + Musik-Playlist. |
| `build_showcase_club.py` | DEMO-07: Showcase „Club-Nacht" — Playback taktsynchron zum Tempo-Bus. |
| `build_showcase_theater.py` | DEMO-07: Showcase „Theater/Event" — ruhige Cue-Liste mit Follow-Cues. |
| `build_spot90_testshow.py` | Test-Show fuer ZWEI Varytec Hero Spot 90 (David, 26.08.2026). |
| `build_test_show.py` | Erzeugt eine KOMPLETT vorprogrammierte Test-Show (.lshow) zum Anschauen aller |
| `build_testshow_2026.py` | TESTSHOW 2026 — komplette musik-synchrone Show für Davids reales Rig. |
| `build_tutorial_matrix_show.py` | TUTORIAL_MATRIX — Begleit-Show zur bebilderten Schritt-fuer-Schritt-Anleitung. |
| `build_vc_elements_showcase.py` | VC-Elemente-Schaukasten: legt JEDEN der 15 VC-Widget-Typen einmal beschriftet |
| `build_vc_widgets_showcase.py` | VC-Widgets-Schaukasten (Doku) — legt JEDEN der 19 VC-Widget-Typen einmal |
| `build_vj1_abnahme_show.py` | VJ-1h Abnahme-Show — ein Bildschirm 2x2 mit Tunnel, Text, Ringen, Partikeln. |
| `build_zq06121_demo.py` | Demo-/Testshow fuer Davids U-King ZQ06121 LED-Balken (2026-08-05). |
| `lint_show.py` | CLI: prüft eine oder mehrere .lshow (oder show.json) gegen die echten |
| `upgrade_shows.py` | Alt-Shows auf das aktuelle Show-Format (``show_file.SHOW_VERSION``) heben. |

## Backlog, Changelog, Doku und Listen

| Werkzeug | Zweck |
|---|---|
| `audit_bilder_stand.py` | Welche Punkte eines Bilder-Audits sind noch offen? |
| `audit_tooltip_coverage.py` | QA-13 Tooltip-/Label-Coverage-Audit fuer interaktive Steuerelemente. |
| `backlog_compact.py` | Backlog-Verdichter + Queue-View fuer BACKLOG.md (Loop-Werkzeug). |
| `backlog_sammeln.py` | BACKLOG-Fragmente sammeln — und direkte BACKLOG-Aenderungen melden (PROC-20). |
| `backlog_status_drift.py` | QA-64 — misst, ob der Status im BACKLOG.md noch zum CODE auf `main` passt. |
| `capture_test123_tempo_guide.py` | Reproduzierbare Screenshots fuer die Test123-Tempo-Anleitung. |
| `capture_vc_widgets.py` | Vollbild der VC-Widget-Showcase aufnehmen — OHNE Desktop, ohne Fotoapparat. |
| `changelog_sammeln.py` | CHANGELOG-Fragmente sammeln — und direkte CHANGELOG-Aenderungen melden (PROC-09). |
| `check_doc_images.py` | DOC-10 Anleitungs-/Bild-Audit: findet TOTE Bild-Links in der Doku. |
| `check_doc_links.py` | QA-17 Doc-Link-Checker: findet TOTE relative Markdown-Querverweise. |
| `crop_vc_widgets.py` | Cropper fuer die VC-Widget-Doku: schneidet aus EINEM Vollbild-Screenshot |
| `gallery_server.py` | DOC-11 Galerie-Render-Server (Dev-/Doku-Werkzeug). |
| `gen_tools_index.py` | Generiert tools/README.md — Index aller Werkzeuge mit Zweck-Zeile. |
| `gen_vc_gallery.py` | Erzeugt die eingebaute VC-Button-Grafik-Galerie (Bilder + animierte GIFs mit |
| `pseudonymisieren.py` | pseudonymisieren.py — Klarnamen im OEFFENTLICHEN Repo durch ein Pseudonym ersetzen. |
| `render_apc_pages.py` | Rendert jede Seite (VC-Bank) der APC-Test-Show als PNG — fuer die Anleitung. |
| `render_neue_demo_pages.py` | Rendert die 5 Banks der Neue_Demo_2026-Show als PNG (für die Doku/Vorschau). |
| `ui_verification_checklist.py` | QA-12 UI-Verifikations-Checklisten-Generator/-Checker. |
| `web11_symbole.py` | WEB-11: Symbole der Handy-Konsole fuer den Startbildschirm zeichnen. |

## Messen am Programm oder am Geraet

| Werkzeug | Zweck |
|---|---|
| `app_messung.py` | TOOL-26: Die ECHTE App in einer Sandbox messen — 3D-fps, Push-Takt, Blackout, Buehnen-Elemente. |
| `benchmark_universes.py` | T-8 / RM-Benchmark — Render-Performance fuer mehrere Universen. |
| `engine_frame_zeit.py` | ENG-30 — Engine-Zeit je DMX-Frame an der Buehnen-Show messen (Verteilung je Funktionsart). |
| `hw5_longrun.py` | HW-5 — Enttec-Ausgang im Langzeitbetrieb (>8 h) messen. |
| `mh_einmessen.py` | VIZ-60 (VERALTET — nimm das Einmessen in der App) — zwei Moving Heads am Rig vergleichen. |
| `qt_module_befund.py` | XPLAT-45: welche Qt-Module bringt das installierte PySide6 mit? |
| `verify_stage_reload.py` | VIZ-STAGE-RELOAD-PACING — ueberlebt das volle Rig einen Renderer-Neustart? |
| `viz_dmx_latency_bench.py` | VIZ-71 — wie schnell und wie schlank kommen die Lichtdaten im 3D-Viewer an? |
| `viz_render_benchmark.py` | Render-Kosten der 3D-Szene messen — die Zahl, die bis 2026-08-03 fehlte. |
| `vj_messung.py` | VJ-1a: Leistungsmessung fuer die Bildschirm-Ausgabe (numpy-Renderer). |

## Bibliothek, Patch, Diagnose, Pflege

| Werkzeug | Zweck |
|---|---|
| `bibliothek_profil.py` | FM-56: Werkzeug fuer die eigene Geraete-Bibliothek (LightOS-Profile). |
| `collect_crash_report.py` | Crash-/Session-Log ernten und als Loop-Bug-Intake ausgeben (TOOLS-CRASHINTAKE). |
| `fixture_herkunft.py` | QA-72 — was weiss die Bibliothek ueber die HERKUNFT ihrer Profile? |
| `geaenderte_dateien_klasse.py` | PROC-19 — aendert ein Zweig NUR Doku-/Verwaltungsdateien? Gibt ``doku`` oder ``voll`` aus. |
| `import_qlc_input_profile.py` | CLI-Wrapper: QLC+-Inputprofil (.qxi) → LightOS-Controller-Profil (JSON). |
| `janitor.py` | Worktree-, Branch- und Artefakt-Hygiene fuer den LightOS-Loop (report-first). |
| `library_testreste.py` | Findet (und entfernt auf Wunsch) Test-Rueckstaende in der Fixture-Bibliothek. |
| `linux_audio_input_guard.sh` | Haelt auf Linux-Systemen mit zwei Realtek-Mikrofonbuchsen den Capture-MUX auf |
| `patch_quarantaene.py` | STAB-DEDUP-OPT: verwaiste Patch-Zeilen anzeigen und (nur auf Ansage) in |
| `zeitbomben_gate.py` | Waechter gegen Zeitbomben — Tests, die von selbst rot werden (QA-63). |

## Bausteine (nicht direkt aufrufen)

| Werkzeug | Zweck |
|---|---|
| `_builder.py` | Gemeinsame Build-Boilerplate für tools/build_*.py — ersetzt das ~95% copy- |
| `_ci_beobachtend.py` | XPLAT-41: CI-Checks, die nur beobachten — die EINE Liste fuer die Merge-Werkzeuge. |
| `_gate_job.ps1` | tools/_gate_job.ps1 - XPLAT-29 (b): Job-Objekt je Segment im Windows-Gate. |
| `_gate_summary.py` | XPLAT-43: maschinenlesbare Bilanz eines Segment-Gate-Laufs (summary.json). |
| `_gate_webengine.ps1` | tools/_gate_webengine.ps1 - rechnerweite WebEngine-Absicherung des Windows-Gates. |
| `_gate_webengine.sh` | tools/_gate_webengine.sh — gemeinsame WebEngine-Absicherung der Linux-Gate-Runner. |
| `_gen_env.py` | Spawn-sichere Bootstrap-Schicht fuer alle ``tools/build_*.py``-Generatoren (DEMO-02). |
| `_hilfe.py` | TOOL-31: ``--help`` fuer Werkzeuge ohne eigene Schalter — zeigt Hilfe, statt loszulaufen. |
| `_profil.py` | TOOL-3: Geraeteprofil ueber Hersteller + Modell aufloesen — nie ueber eine rohe ID. |
| `_run_showcase_app.py` | Wegwerf-Launcher fuer die Doku-Captures: startet LightOS UND laedt direkt die |
| `_showcase.py` | DEMO-07: gemeinsame Bausteine der Showcase-Generatoren (``build_showcase_*.py``). |
| `_showpath.py` | Show-Datei-Aufloesung fuer tools/-Skripte: shows/ mit Fallback shows/_archiv/. |
| `_shutter.py` | ENG-28: Shutter in Generatoren nur mit Beleg oeffnen — nie mit dem Vorgabewert 255. |
| `_werkzeug_sandbox.py` | TOOL-27: Eigene Sandbox fuer jedes Werkzeug, das die App oder Teile davon baut. |

## _archiv/ — ausgemustert

Begruendungen: [tools/_archiv/README.md](_archiv/README.md).

- `_archiv/_bootstrap.py`
- `_archiv/_shot_matrix_group_scope.py`
- `_archiv/_shot_matrix_group_scope_live.py`
- `_archiv/build_apc_probier_show.py`
- `_archiv/build_custom_path_demo.py`
- `_archiv/build_demo_show.py`
- `_archiv/build_hardstyle_vc.py`
- `_archiv/build_komplette_animierte_show.py`
- `_archiv/build_master_demo_show.py`
- `_archiv/build_practice_show.py`
- `_archiv/build_profi_show.py`
- `_archiv/build_snaps_show.py`
- `_archiv/build_stage_show.py`
- `_archiv/build_uxtest3_full.py`
- `_archiv/build_validated_demo.py`
- `_archiv/build_vc_test_2026.py`
- `_archiv/capture_hochzeit_tempo_guide.py`
- `_archiv/check_demo_show_full.py`
- `_archiv/diag_hardstyle.py`
- `_archiv/diag_movers.py`
- `_archiv/patch_stage_show_pages.py`
- `_archiv/vc_click_targets.py`
- `_archiv/verify_color_dimmer_separation.py`
- `_archiv/verify_efx_group_scope.py`
- `_archiv/verify_komplett_demo.py`
- `_archiv/verify_matrix_group_scope.py`
