ID: DOC-81
Prioritaet: P3
Status: review
Nach: DOC-80
Titel: Anleitungen nennen noch englische Matrix-Effektnamen von vor FM-85 (Wave, Plain …)

**Herkunft:** DOC-10-Aufraeumen (02.12.2026). Seit FM-85 zeigt der Matrix-Editor deutsche Effektnamen („Welle“, „Einfarbig“ …); zwei Renderer-Szenen fanden deshalb ihre Effekte nicht mehr (in DOC-10 repariert). Mehrere Anleitungstexte nennen weiter die alten englischen Namen, u. a. `docs/anleitung_buehnen_show/ANLEITUNG.md` („Wave“), `docs/EFFEKTE.md` („Plain“), `anleitung_testshow_liveedit`, `19_matrix_editor.md` sowie aeltere Plan-/Demo-Texte (Suche nach den Woertern „Wave“ und „Plain“ in docs/).

**Ziel:** In allen Bedien-Anleitungen die Namen so schreiben, wie die Oberflaeche sie zeigt (Quelle: die Namensliste aus FM-85 im Code, nicht von Hand); historische Audit-/Plan-Dateien nur, wo sie als Anleitung verlinkt sind. Ein Waechter-Test vergleicht die in Anleitungen genannten Matrix-Effektnamen mit der Liste im Code.

**Erledigt, wenn:** keine Bedien-Anleitung einen alten englischen Effektnamen nennt (Test), die Bilder dazu passen.

**Geliefert:** Massgebliche Liste ist `ALGO_ANZEIGE` in `src/ui/views/rgb_matrix_view.py` (FM-85) zusammen mit `RgbAlgorithm`. Umgestellt: `19_matrix_editor.md`/`.en.md`, `EFFEKTE.md`, `MATRIX_LIVE.md` (Tabellen mit Schluessel in Code-Schrift), `anleitung_buehnen_show/ANLEITUNG.md`, `anleitung_colorfade_vc`, `anleitung_farbmatrix`, `anleitung_testshow_liveedit`, `tutorial_matrix`, `anleitung_ablaeufe`, `anleitung_komplettshow_2026/05_matrix_dimmer`, `APC_TEST_SHOW.md`, `APC_SCHRITT_FUER_SCHRITT.md` (Nachpruefung: „Color‑Fade“ mit geschuetztem Bindestrich U+2011, das erkennt der Waechter jetzt auch). Waechter `tests/test_doc81_effektnamen.py` (liest die Liste per ast, ohne Qt; Umfang: `docs/anleitung_*/`, `docs/tutorial_*/`, `docs/ANLEITUNG*.md` ohne Audit/Plan und alles, was `docs/ANLEITUNGEN.md` verlinkt).

**Bewusst unveraendert:** Audit-, Plan- und Roadmap-Dateien (`ANLEITUNGEN_AUDIT_*`, `*_PLAN.md`, `UMBAU_*`, `_archiv/`, `components/`) sind nicht als Anleitung verlinkt und dokumentieren einen alten Stand. `FEATURE_SHOWCASE.md`, `KOMPLETT_DEMO.md`, `NEUE_DEMO.md`, `ANLEITUNG_LASER_GOBO_TEST_2026.md`, `anleitung_grosse_demo_2026` und der Live-Demo-Abschnitt in `MATRIX_LIVE.md` nennen Pad-/Effekt-Beschriftungen, die die Generatoren in `tools/build_*.py` so erzeugen (dort jetzt in Code-Schrift bzw. als Ausnahme im Test). „Random“ in `anleitung_efx` ist eine EFX-Form, „Pulse/Wave“ in den APC-Texten sind Dimmer-Carousels. Die Effekt-Anzeige der VC haengt weiter den gespeicherten Schluessel an (`Demo-Chase · Color Fade`) — die Anleitung `16_effekt_anzeige` beschreibt das richtig.

**Offen:** Renderer-Bilder (`tools/anleitungsbilder.py`) zeigen schon die neuen Namen (DOC-10). Zwei Handaufnahmen von vor FM-85 zeigen noch „Color Fade“ in der Klappliste: `docs/anleitung_vc_widgets/img/editor_matrix.png` und `docs/anleitung_colorfade_vc/img/01_algorithmus_color_fade.png`; dafuer gibt es keine Renderer-Szene — neu aufnehmen oder als Szene anlegen (Folge-Item).

**Rest:** die zwei Handaufnahmen sind als DOC-82 eigener Punkt.
