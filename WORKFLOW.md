# LightOS - Entwicklungs-Prozesse

Verbindliche Arbeitsweise fuer KI-/Agent-gestuetzte Aenderungen am Projekt.

## Grundprinzipien

1. **Schrittweise und iterativ** vorgehen — keine grossen Komplettumbauten in einem Durchlauf
2. **Token-schonend** arbeiten — kompakte Antworten, nur relevante Codeausschnitte
3. **Eine klar abgegrenzte Aufgabe pro Schritt**
4. **Bestehende Systeme erweitern** statt neu schreiben
5. **Bei Unklarheit Rueckfrage** statt raten

## Standard-Ablauf fuer jede Aenderung

> **Voll autonom (seit 2026-07-01):** Claude treibt die Runden selbst durch, ohne auf eine Freigabe zu warten (siehe CLAUDE.md / Second-Brain-Memory `feedback_lightos_loop_autonomous`). Schritt 3/6 sind damit **keine harten Stopps** mehr — Claude postet Zusammenfassung + Diff nur zur Info und macht weiter. Pflicht bleibt: grünes Test-Gate vor jedem Merge.

1. **Analyse** — bestehende Codebasis verstehen, betroffene Dateien finden
2. **Plan** — kurze Etappen-Liste mit 3-5 Schritten
3. **Auswahl** — Claude pickt selbst die nächste Etappe (kein Warten auf Bestätigung)
4. **Umsetzung** genau einer Etappe
5. **Zusammenfassung** mit:
   - Was geaendert wurde
   - Betroffene Dateien
   - Offene Folgeaufgaben
6. **Weiter** — nach grünem Gate + Merge direkt die nächste Runde (kein harter Stopp)

## Priorisierung pro Aufgabe

1. **Architektur & State-Management** zuerst (`src/core/`)
2. **Synchronisation & Event-Bus** als naechstes (`src/core/sync.py`)
3. **Engine-Logik** (`src/core/engine/`)
4. **UI** zum Schluss (`src/ui/`)

## Git-Workflow

- **Feature-Arbeit:** eigener Branch `feature/<kurzname>`
- **Bugfixes:** `fix/<kurzname>`
- **Infrastruktur/Docs:** direkt auf `main`
- **Pull Request:** sobald Feature komplett, mit kurzer Beschreibung
- **Kein direkter Push auf main** fuer Code-Aenderungen

### Branch-Konvention

```
main                       Stable, deploybar
feature/live-view          Aktive Entwicklung
feature/snapshot-folders   Aktive Entwicklung
fix/midi-apc-detection     Bugfix
```

### Commit-Messages

- Format der ersten Zeile: `<typ>(<bereich>): <kurze Beschreibung> (<BACKLOG-ID>)` —
  Typ als englisches Kürzel (`feat`, `fix`, `docs`, `test`, `refactor`, `chore`),
  Beschreibung auf Deutsch. Tabelle und Einzelheiten:
  [CONTRIBUTING.md](CONTRIBUTING.md#commits).
- Kurz: 1 Zeile + optional Body
- Beispiel:
  ```
  feat(live): 2D-Draufsicht als Live View

  Neue Section als erste Anlaufstelle beim App-Start.
  Zeigt gepatchte Fixtures mit Live-DMX-Farben.
  ```

### CHANGELOG-Fragmente (PROC-09)

Ein PR schreibt seinen CHANGELOG-Eintrag **nicht** in `CHANGELOG.md`, sondern
als eigene Datei `changelog.d/JJJJ-MM-TT-<ID>.md` (fertiger `###`-Abschnitt,
Vorlage in [`changelog.d/README.md`](changelog.d/README.md); ob ueberhaupt ein
Eintrag noetig ist, regelt AGENTS.md Regel 3 / CDX-29). Grund: am Kopf unter
`## [Unreleased]` konfliktete jeder PR mit jedem parallelen (81 % der
Zweig-Merges in der Parallelphase), und ein konfliktbehafteter PR bekommt auf
GitHub keine CI.

- **Sammeln** nur im Release-/Sammel-Lauf, von EINER Sitzung:
  `./venv/bin/python tools/changelog_sammeln.py --pruefen`, dann ohne
  `--pruefen`; Commit-Betreff `changelog: sammeln`.
- **Waechter:** `tests/test_changelog_fragmente.py` (bzw.
  `tools/changelog_sammeln.py --waechter`) vergleicht `CHANGELOG.md` mit der
  Abzweigung von `origin/main` und meldet Zeilen, die nicht aus einem
  eingesammelten Fragment stammen. Ohne `origin/main` (CI-Checkout) gilt er als
  bestanden — er ist ein lokales Gate fuer den eigenen Zweig.
- **Bewusste Korrektur** alter Eintraege (umbenannte ID, Tippfehler): Commit-
  Betreff beginnt mit `changelog:`.
- **Release-Schritt** (`## [Unreleased]` in `## [x.y.z] — Datum` umbenennen,
  neuen leeren `## [Unreleased]`-Kopf setzen): erzeugt Zeilen ohne Fragment,
  daher Commit-Betreff `changelog: release x.y.z` — sonst meldet der Waechter.

### BACKLOG-Fragmente (PROC-20)

Ein PR schreibt seine Backlog-Zeile bzw. seinen Status **nicht** in
`BACKLOG.md`, sondern legt je Item eine Datei `backlog.d/<ID>.md` an (Vorlage
und alle Kopfzeilen in [`backlog.d/README.md`](backlog.d/README.md)). Grund:
bisher aenderte jeder Feature-PR dieselbe Datei — nach jedem Merge kollidierten
die naechsten PRs, und gemergte Items blieben auf `review` stehen.

Beispiel `backlog.d/UI-99.md` (neues Item, das dieser PR auch umsetzt):

```
ID: UI-99
Prioritaet: P2
Status: review
Titel: Kurzer Titel des Items

Was fehlt, woran man es merkt, wann es erledigt ist.
```

- **Statusaenderung an einem vorhandenen Item:** nur `ID:` und `Status:`
  (`todo`, `review`, `done`, `teils`, `blocked`), optional `Status-Notiz:`.
- **ID holen:** `./venv/bin/python tools/backlog_ids.py --gruppe <GRUPPE>` —
  sieht auch die Fragmente der offenen PR-Zweige.
- **Doppelt vergeben faellt beim Merge auf (PROC-06):** `tools/pr_bereit.py <PR>`
  meldet „ID-Konflikt" (Exit 1), wenn der PR eine NEUE ID einfuehrt (neue Zeile
  oder neues Fragment gegenueber dem Merge-Base mit `main`), die ein anderer
  offener PR — oder inzwischen `main` — mit anderem Titel fuehrt. Abhilfe: neue
  Nummer holen, Fragment umbenennen. Still bleiben eine geerbte, nur
  umformulierte ID und Status-Fragmente fuer vorhandene Items. Gelesen wird der
  lokale Ref-Stand; ohne `gh`/Netz oder bei fehlendem Ref nur ein Hinweis.
- **Sammeln** regelmaessig durch die leitende Sitzung, als kleiner eigener PR
  auf frischem `main`: `./venv/bin/python tools/backlog_sammeln.py --pruefen`,
  dann `--dry-run`, dann ohne Schalter; Commit-Betreff `backlog: sammeln`. Neue
  Items bekommen eine Zeile hinter der hoechsten Nummer ihrer Gruppe, bei
  vorhandenen wird nur die Statusspalte ersetzt, `review` wird zu
  `done (<Datum>, PR #N)` (Nummer aus dem Merge-Betreff oder `--pr N`). Ein
  `review`-Fragment ohne PR-Nummer bleibt liegen; ein zweiter Lauf aendert
  nichts.
- **Testdatei nach der Item-ID benennen = Spur (QA-64):** `tests/test_<id klein,
  ohne Bindestrich>_*.py`, z. B. `UI-137` -> `test_ui137_*.py`, `FM-14b` ->
  `test_fm14b_*.py`. Steht so eine Datei im Baum, gilt die Arbeit als gelandet:
  `tests/test_qa64_implizite_spur.py` wird rot, wenn das Item (Zeile plus
  Fragment) dann noch auf `todo` steht — sonst wuerde es erneut angeboten.
  Ein Befund, der nur als `todo` abgelegt wird, bekommt deshalb **keine**
  ID-Testdatei; ist sie Absicht (z. B. ein vorbereitender Test), traegt das
  Item `<!-- spur: keine -->` in der Zeile bzw. im Fragment-Freitext. Bericht:
  `./venv/bin/python tools/backlog_status_drift.py --nur-implizit`.
- **Das Dashboard** liest weiter nur `BACKLOG.md` — sein Stand ist so frisch
  wie der letzte Sammel-Lauf.
- **Uebergang:** offene PRs, die `BACKLOG.md` noch direkt aendern, bleiben
  gueltig. `tests/test_backlog_fragmente.py` (bzw.
  `tools/backlog_sammeln.py --waechter`) meldet das als Hinweis, nie als Fehler.

## Tests vor jedem Commit

Ein Befehl, ueberall derselbe (auch in `CONTRIBUTING.md` und `INSTALL.md`):
die betroffenen Testdateien ueber das Test-Gate laufen lassen — ein Prozess je
Testdatei, headless.

```
./tools/verify_loop.sh tests/test_x.py          # Linux
.\tools\verify_segmented.ps1 tests\test_x.py    # Windows
```

- Vor dem Merge laeuft dasselbe Gate OHNE Dateiangabe (volle Suite), s. naechster
  Abschnitt.
- Kein Sammellauf ueber den ganzen Testordner in EINEM pytest-Prozess — der stirbt
  an angesammeltem nativem Qt-Zustand (Begruendung in `AGENTS.md`).
- Bei UI-Aenderungen zusaetzlich: die App einmal starten und die betroffene
  Ansicht oeffnen.

## Test-Gate (Loop-Modus)

Das verbindliche Test-Gate des Loop-Modus laeuft ueber `tools/verify_loop.ps1`:

```
./tools/verify_loop.ps1                        # Syntax-Check (compileall src) + VOLLE Suite
./tools/verify_loop.ps1 tests/test_efx_path.py # Syntax-Check + nur diese Tests
```

- **Voll-Suite immer ueber den sitzungsuebergreifenden Lock-Runner.** `verify_loop.ps1` ruft
  fuer die volle Suite `../run_tests.ps1 -Isolate` auf. Dieser Runner liegt im **aeusseren**
  Projektordner (NICHT im Repo, daher von allen Worktrees/Sessions erreichbar) und serialisiert
  pytest-Laeufe ueber **alle** parallelen Claude-/Cowork-Sessions per Sperrdatei
  `.pytest_lock.json`. Direktes `pytest tests/` NIE parallel starten — auf diesem Setup
  (Python 3.14 + PySide6 offscreen) fuehren mehrere gleichzeitige Suiten zu Speicher-Stau,
  minutenlangen Haengern und nativen Qt-Segfaults (Exit 139).
- **Linux: dieselbe Sperre, anderer Mechanismus (PROC-02, 2026-08-06).** Der Lock-Runner oben
  ist PowerShell-spezifisch; auf Linux gab es **gar keine** Sperre — der Kopf von
  `verify_loop.sh` ging ausdruecklich davon aus, dass es dort keine parallelen Sitzungen gibt.
  Seit dem 2026-08-06 arbeiten aber zwei Claude-Sitzungen auf demselben Linux-Rechner
  (s. [`COORDINATION.md`](COORDINATION.md)). `./tools/verify_loop.sh` **ohne Argumente** nimmt
  deshalb jetzt eine `flock`-Sperre auf `.pytest_lock` im **gemeinsamen Git-Verzeichnis**
  (`git rev-parse --git-common-dir`, praktisch `repo/.git/.pytest_lock`) und wartet, statt
  loszulaufen. ★ Bis PROC-02b (#625) lag sie im aeusseren Projektordner — das stimmte nur,
  solange alle Worktrees GESCHWISTER von `repo/` sind. Agenten-Worktrees liegen verschachtelt
  unter `repo/.claude/worktrees/` und bekamen so ihre eigene Datei; die Serialisierung griff
  genau dort nicht, wo parallel gearbeitet wird. Wer eine haengende Sperre inspizieren oder
  loesen will, sucht sie also am Git-Verzeichnis. Gezielte Einzellaeufe
  (`verify_loop.sh tests/test_x.py`) sind bewusst **nicht** gesperrt. Ohne `flock` (macOS) laeuft
  alles wie bisher, mit Hinweis — eine fehlende Sperre darf das Gate nicht blockieren.
- **Eine ZWEITE, schmale Sperre nur fuer WebEngine (PROC-02c, 2026-08-19).** Von WebGL-Kontexten
  gibt es rechnerweit nur einen brauchbaren Satz — bei Rechenzeit sind Einzellaeufe billig, hier
  nicht. Und Agenten fahren fast ausschliesslich Einzellaeufe. Deshalb nimmt **jeder** Lauf, der
  eine WebEngine-Testdatei beruehrt, die Sperre `.webengine_lock` (ebenfalls am
  `--git-common-dir`): die WebEngine-Spur der vollen Suite je Segment, und
  `verify_loop.sh tests/test_viz*.py` fuer seine Dauer. Alles andere laeuft unveraendert
  ungebremst. Der frueher davorstehende 3-Sekunden-Deckel ist weg: er fragte rechnerweit nach
  `QtWebEngineProc` und wartete damit nur auf FREMDE Prozesse — gemessen liefen unter Parallellast
  41 von 41 WebEngine-Segmenten hinein (123 s je Lauf, Wirkung keine), waehrend die eigenen
  Chromium-Kinder nach spaetestens 0,037 s weg sind. Gate: `tests/test_proc02c_webengine_sperre.py`.
  **Was als „beruehrt eine WebEngine-Datei" zaehlt:** eine genannte Datei, ein genanntes
  **Verzeichnis** mit einer solchen Datei darin, und ein Lauf **ohne Pfadangabe** (`-k viz`) —
  der sammelt die ganze Suite. Die ersten Fassung sah nur auf Dateien und liess damit
  ausgerechnet `verify_loop.sh tests/` ungesperrt durch (41 WebEngine-Dateien in EINEM Prozess).
  **Nicht gedeckt und ausdruecklich so gemeint:** direktes `pytest` und `LIGHTOS_VERIFY_SINGLE=1`.
  Die vollstaendige Liste steht im Kopf von `tools/_gate_webengine.sh`.
  **Warum das mehr ist als Bequemlichkeit:** XPLAT-17 hat gemessen, dass schon EIN
  rechenintensives Nachbar-Segment die WebEngine-Spur in 3 von 3 Laeufen reissen liess. Eine
  zweite komplette Suite ist ein weit groesserer Nachbar — beide Sitzungen saehen rote
  Segmente, die nichts mit ihrem Code zu tun haben. Gate: `tests/test_verify_loop_sperre.py`.
- **Warum `-Isolate`:** jede Testdatei laeuft in einem eigenen Prozess. So bricht ein einzelner
  Qt-Segfault nicht die ganze Suite ab; der Runner zaehlt Crashes (Exit 139) als
  Umgebungs-Flakiness, NICHT als Test-Fail, und liefert einen echten Pass/Fail-Zaehler.
- **Belegt?** Laeuft bereits eine andere Session, wartet der Runner (Default, alle 15 s) bzw.
  meldet das. Exit 98 = Timeout beim Warten auf die Sperre, Exit 99 = uebersprungen (`-NoWait`).
- **Fallback (XPLAT-WIN, 2026-08-04):** Fehlt `../run_tests.ps1`, faellt `verify_loop.ps1` mit
  deutlicher Warnung auf den **eingecheckten Segment-Runner** `tools/verify_segmented.ps1`
  zurueck — nicht mehr auf ein einzelnes `pytest tests/`. Weiterhin OHNE Sperre (nicht bei
  parallelen Sessions nutzen), aber wenigstens segmentiert.

  ```
  ./tools/verify_segmented.ps1 -j 6          # Segment-Runner direkt, 6 parallel
  ./tools/verify_segmented.ps1 tests/test_x.py
  ```

  **Warum es das gibt:** die Segmentierung lag auf Windows ausschliesslich im
  maschinenspezifischen `../run_tests.ps1`. Ein frischer Windows-Checkout hatte damit gar kein
  belastbares Gate fuer die volle Suite (der alte Fallback war ausgerechnet der Sammellauf, der
  an akkumulierendem Qt-Zustand stirbt), und die Gate-Umgebung war ausserhalb des Repos
  definiert. Das ist dieselbe Drift, die Linux mit XPLAT-11 beseitigt hat. Arbeitsteilung jetzt:
  **Sperre** bleibt maschinenspezifisch in `run_tests.ps1`, **Segmentierung** ist versioniert im
  Repo und laeuft parallel (Default 4, per `LIGHTOS_VERIFY_JOBS` steuerbar) mit eigener
  serieller WebEngine-Spur. `tests/test_gate_runner_parity.py` nagelt fest, dass die vier Runner
  (2x Linux, 2x Windows) dieselbe Gate-Umgebung setzen.

  **Preis der Parallelitaet (gemessen, nicht geschaetzt):** zeitkritische Visualizer-Tests
  koennen unter Last rot werden, obwohl an der Szene nichts kaputt ist. Zwei Auspraegungen
  beobachtet:
  1. **Seitenladen reisst sein Budget** (40 s) — der Runner benennt den Fall
     („Zeitbudget beim Seitenladen gerissen").
  2. **Render-Zusicherung misst zu frueh**, z. B.
     `test_viz14_selection_scene::test_identify_pulse_renders_settle_frame_on_expiry`
     („Settle-Frame wurde nicht gerendert"). Gemessen: **ohne** Last 0 von 6 rot, **mit**
     `-j 4`-Last 1 von 6. Der Test ist also lastempfindlich, nicht kaputt.

  ⚠️ Es wird **nichts gruen gerechnet und nichts wiederholt** — Wiederholungslogik wuerde echte
  Fehler mitheilen (dieselbe Begruendung wie auf Linux). Und die Namensgebung bleibt bewusst
  ENG auf Auspraegung 1: „Fehler in einer WebEngine-Datei = wohl nur Last" waere genau die
  Gewoehnung, hinter der sich XPLAT-09 neun Testdateien lang versteckt hat.

  **Gegenprobe bei einem roten Viz-Segment:** `./tools/verify_loop.ps1 <datei>`. Bleibt sie
  isoliert gruen, war es die Last. Wer haeufiger darueber stolpert, senkt
  `LIGHTOS_VERIFY_JOBS` (Default 4) — der Default ist die gemessene Konfiguration, kein
  Erfahrungswert.

  ⚠️ **Bewusster Unterschied zu Linux:** `verify_segmented.sh` zaehlt jeden `rc != 0` als rot,
  `verify_segmented.ps1` NICHT — native Abstuerze (NTSTATUS, grosse negative Codes wie
  `0xC0000005`) gelten als Umgebungs-Flakiness, echte pytest-Failures (kleine positive Codes)
  bleiben rot. Das ist die Regel, die `run_tests.ps1 -Isolate` seit jeher anwendet; ohne sie
  waere das Windows-Gate wegen des bekannten sporadischen Teardown-Crashes dauerrot.
- **Gate-Kriterium:** Exit 0 = gruen. Keine neuen Fehler ggue. Baseline; rot → selbst fixen,
  nicht mit kaputtem Stand committen/reporten.
- **Vor dem Merge: CI-Status pruefen, nicht nur „nichts rot" (PROC-10).**
  `venv/Scripts/python.exe tools/pr_ci_status.py <PR-Nummer>`
  (Windows: `venv/Scripts/python.exe`, Linux/macOS: `./venv/bin/python`) —
  Exit 0 heisst **mindestens ein abgeschlossener Check UND alle erfolgreich**.
  `gh pr checks --watch` taugt dafuer NICHT: es endet auch mit Exit 0, wenn es
  **gar keine** Checks gibt. Genau so ist am 2026-09-03 ein PR ungeprueft
  durchgerutscht — der Lauf war zehn Sekunden alt und stand in der
  Warteschlange. An demselben Tag hat GitHub **dreimal** fuer einen frischen PR
  verzoegert oder gar keinen Lauf angelegt; der Zustand ist der Normalfall,
  nicht die Ausnahme.
  Legt GitHub gar keinen Lauf an: `main` **in** den Zweig mergen. Das erzeugt
  frische SHAs, laesst sich ohne Force-Push pushen, und der Lauf entsteht.
- **Linux/macOS (XPLAT-02):** `verify_loop.ps1` findet jetzt auch ein `venv/bin/python`
  (Windows-Pfade zuerst → auf Windows unveraendert). Der PowerShell-Lock-Runner
  `run_tests.ps1` ist aber Windows-spezifisch; auf Linux/macOS gibt es Robins
  Multi-Session-Parallelitaet nicht → dort den eingecheckten, plattformneutralen
  Runner nutzen: `./tools/verify_loop.sh`. Voraussetzung:
  `python3 -m venv venv && venv/bin/pip install -r requirements.txt` (Linux-Systempakete
  s. `INSTALL.md`).

  ```bash
  ./tools/verify_loop.sh                     # compileall src + VOLLE Suite (segmentiert)
  ./tools/verify_loop.sh tests/test_x.py     # compileall src + nur diese Dateien (ein Prozess)
  ./tools/verify_segmented.sh -j 4           # Segment-Runner direkt, 4 parallel
  ```

- **Volle Suite auf Linux laeuft SEGMENTIERT (XPLAT-11), ein Prozess pro Testdatei.**
  Das ist die exakte Entsprechung zu `run_tests.ps1 -Isolate` auf Windows und passiert
  automatisch — `verify_loop.sh` delegiert ohne Argumente an
  `tools/verify_segmented.sh`. **Grund:** die volle Suite in EINEM Prozess stirbt auf
  Linux reproduzierbar mit `Fatal Python error: Segmentation fault`, an **wechselnden**
  Dateien, die isoliert gruen laufen — akkumulierender nativer Qt-Zustand, kein
  einzelner Test. Der Ein-Prozess-Lauf ist weiterhin erzwingbar
  (`LIGHTOS_VERIFY_SINGLE=1`), Parallelitaet ueber `LIGHTOS_VERIFY_JOBS` (Default 3).
  Segment-Logs landen in `.pytest_segments/`.

  **Verteilung (PROC-28):** die WebEngine-Dateien laufen weiter in EINER eigenen Spur
  (nie zwei gleichzeitig, rechnerweite Sperre), alle anderen Dateien holen sich die
  `JOBS` Spuren aus einer gemeinsamen Warteschlange. Ist die WebEngine-Spur durch,
  reiht sie sich dort ein — es laufen also nie mehr als `JOBS`+1 Segmente. Vorher
  stand ihr Kern nach ~20 von ~54 min leer (CI-Lauf 48185484090). Die Laufzeiten
  eines vollen Laufs merkt sich der Runner in `<git-common-dir>/lightos_seg_zeiten.tsv`
  und verteilt die laengsten Dateien zuerst — aber nur mit
  `LIGHTOS_SEG_LAENGSTE_ZUERST=1`. Standard ist die alphabetische Liste: am
  14.12. legte die Sortierung die schwersten Dateien gleichzeitig an den Anfang,
  und `test_anleitungsbilder` lief in sein Zeitlimit. Gemessen (14.12.): CI ~54
  -> ~43 min, lokal ~45 -> ~40 min, allein durch die Warteschlange.

  > **Gemessen 2026-07-29, nach dem XPLAT-09-Fix:** der Ein-Prozess-Lauf stirbt
  > weiterhin — jetzt bei **83 %** in `test_vc_multi_live_editor.py` statt bei ~69 % in
  > `test_snapshot_teardown_gc`. Der Kipppunkt ist also nur gewandert, weil elf
  > geleakte QtWebEngine-Views als Zustandsquelle wegfielen. Das ist der empirische
  > Beleg, dass die Segmentierung kein Ueberbleibsel ist: **der Crash haengt an der
  > Menge des angesammelten Zustands, nicht an einer reparierbaren Datei.** Kosten
  > sind ausserdem kein Argument dagegen — der abgestuerzte Sammellauf brauchte
  > 26 min bis 83 %, das vollstaendige segmentierte Gate liegt in derselben
  > Groessenordnung und laeuft dafuer durch. **Nachgemessen ohne konkurrierende Last:
  > das volle segmentierte Gate brauchte damals mit `-j 3` rund 6,5 Minuten; mit der
  > gewachsenen Suite sind es inzwischen rund 12 Minuten mit `LIGHTOS_VERIFY_JOBS=3`
  > (Stand 2026-09/10; Stand 12/2026 rund 45 Minuten lokal, ~54 Minuten in der CI vor
  > PROC-28)** — es ist also nicht nur robuster, sondern deutlich schneller
  > als der Sammellauf. Im Hintergrund starten und weiterarbeiten.
  >
  > **Zwei Fallen beim Deuten eines roten Segments:**
  >
  > 1. **Laeuft eine LightOS-Instanz?** (`pgrep -fa "python main.py"`) Sie haelt
  >    ALSA-MIDI-Clients; Testdateien, die echte Views bauen, wurden dadurch messbar
  >    instabiler (XPLAT-14: 2/6 ohne laufende App, 8/8 mit). Sonst misst man die
  >    Nachbarschaft statt die eigene Aenderung.
  > 2. **Ein GC-Segfault liefert verfaelschte Stack-Frames** — im Beleg zu XPLAT-14
  >    ein Modul mit einem Pfad aus einem alten Checkout, der in `sys.path` gar nicht
  >    vorkommt. Dem nicht nachjagen; stattdessen die Crash-RATE messen
  >    (dieselbe Datei mehrfach laufen lassen).

  > **Beide Runner muessen dieselbe Umgebung setzen** — `tests/test_gate_runner_parity.py`
  > nagelt das fest. Der Segment-Runner lag bis 2026-07-29 ausserhalb des Repos und
  > bekam die Exit-Haertung aus PR #470 nie; dadurch meldete ausgerechnet das real
  > benutzte Gate 12 rote Segmente, die `verify_loop.sh` gruen sah.

- **Ein rotes Segment heisst nicht automatisch „Test kaputt":** steht im Segment-Log
  keine `FAILED`-Zeile, war es ein nativer Abbau-Crash nach dem Ergebnis (QA-24).
  Das ist eine **Dringlichkeits-Einstufung, keine Entwarnung** — hinter genau dieser
  Lesart versteckte sich XPLAT-09 neun Testdateien lang.

  > Diese Regel war bis 2026-07-29 sogar **unzuverlässig**: die Exit-Härtung beendete
  > den Prozess, bevor pytest seinen Bericht schrieb, sodass auch echte Fehlschläge
  > ohne `FAILED`-Zeile ankamen (QA-REPORTLOSS, behoben — der Exit sitzt jetzt in
  > `pytest_unconfigure`). Wer eine ältere Log-Sammlung auswertet: dort kann hinter
  > „keine `FAILED`-Zeile" ein echter Fehlschlag stecken.

Details zur Sperre: `SecondBrain/reference_pytest_lock.md`.

### CI-Lauf fehlt: „no checks reported" (PROC-03)

Manchmal legt GitHub fuer den Kopf-Commit eines PR **gar keinen** Check-Run an
(gemessen am 24.08.2026 an #653/#659): `gh pr checks <PR>` meldet woertlich
„no checks reported", `gh api repos/:owner/:repo/commits/<sha>/check-runs -q
.total_count` ergibt `0`. Das sieht aus wie „nichts rot" und ist **nie
geprueft**. `tools/pr_bereit.py` meldet es als „nie geprueft" (in den ersten
Minuten nach einem Push als „gerade gepusht" — dann nur abwarten).

**Abhilfe:** `origin/main` in den Zweig mergen und pushen
(`git fetch origin && git merge origin/main && git push`) — der neue Commit
holt den Lauf zurueck. Close/Reopen des PR hilft nicht. Danach erneut
`pr_bereit.py <PR>`.

### CI-Schnellweg fuer reine Doku-/Backlog-PRs (PROC-19)

Aendert ein PR **ausschliesslich** Doku, faehrt die CI in denselben Jobs (gleiche
Namen — daran erkennt `tools/pr_bereit.py` die Checks) statt der vollen Suite nur
die Doku-/Backlog-/Privatsphaere-Gates. Das dauert Minuten statt einer halben
Stunde und haelt die Merge-Warteschlange nicht auf.

* **Was als Doku zaehlt:** `*.md` im Wurzelverzeichnis, `changelog.d/*.md`,
  `backlog.d/*.md` (Backlog-Fragmente, PROC-20) und unter `docs/` Markdown und Bilder. Alles andere ist „voll" — auch
  `tools/README.md`, JSON und Skripte unter `docs/`, `tests/`, `tools/`, `.github/`.
  Eine einzige solche Datei im PR genuegt fuer die volle Suite.
* **Wer entscheidet:** `tools/geaenderte_dateien_klasse.py` gibt `doku` oder `voll`
  aus. Gerechnet wird gegen den Merge-Base mit `main`, nicht gegen den letzten
  Commit. Im Zweifel `voll` (unbekannte Datei, Git-Fehler, keine Aenderung).
* **Push nach `main` faehrt immer die volle Suite.** Der Schnellweg gilt nur im
  Pull-Request.
* **Welche Gates laufen:** die Liste steht in `tools/doku_gates.txt`. Ein neuer
  Test, der eine Anleitung, den Backlog oder ein Changelog-Fragment liest, wird
  dort eingetragen — `tests/test_proc19_doku_schnellweg.py` meldet ihn sonst.
* **Windows-Legs:** im Doku-Fall laufen dort keine Tests; die Jobs enden gruen
  mit dem Schritt „Doku-PR: Kurzweg". Die Gates faehrt die Linux-Leg.

Lokal:

```
./venv/bin/python tools/geaenderte_dateien_klasse.py   # doku oder voll (gegen origin/main)
./tools/verify_loop.sh --doku                          # Syntax-Check + nur die Doku-Gates
```

`verify_loop.sh --doku` ersetzt das volle Gate nur, wenn der Zweig wirklich nur
Doku aendert; sonst sagt der Lauf das in einer Warnzeile.

### Kein Flake, ein Messfehler: das Gate misst den Baum, den es bekommt (PROC-13)

Ein roter Gate-Lauf ist nicht automatisch ein roter Code. Zwei Messfehler haben
beide Sitzungen am 05./06.09. je **Stunden** gekostet, und beide sehen aus wie
ein Flake:

1. **Der Baum aendert sich WAEHREND des Laufs.** Wer weiterarbeitet, waehrend das
   Gate laeuft, laesst jedes Segment einen anderen Stand testen. Das Ergebnis ist
   kein Signal, egal wie es ausfaellt.
2. **Der Baum war von vornherein der falsche.** Ein Zweig, der vor einem Merge
   abgezweigt wurde, testet den Fehler, den dieser Merge schon behoben hat.
   Beide Sitzungen sind das an einem Tag getreten — einmal an einem
   Szenen-Test, einmal an `test_qa58`.

**Die Abhilfe ist mechanisch, nicht diszipliniert:**

```
git worktree add --detach ../wt-gate <commit>     # auf den Commit festgepinnt
cd ../wt-gate && ./tools/verify_loop.ps1          # bzw. verify_loop.sh
```

Danach kann man im Arbeits-Worktree weiterarbeiten, ohne das Ergebnis zu
zerstoeren. Vor dem Lauf **einmal `git log -1` gegen `origin/main` halten** —
das ist die ganze Vorsorge gegen Fall 2.

- **Das venv verhaelt sich je Plattform ANDERS — nachgesehen, nicht angenommen.**
  `verify_loop.ps1` sucht auch im Haupt-Checkout des aeusseren Ordners
  (`../lightos-main/venv/...`), ein frischer Worktree braucht dort also keins.
  `verify_loop.sh` sucht **nur im Repo** und bricht sonst ab — auf Linux/macOS
  muss das venv also hinein (Symlink genuegt).
- ⚠️ **Den Gate-Worktree nicht in den Temp-Bereich legen.** `conftest.py`
  uebernimmt einen Datenordner, der dort liegt (QA-73), und
  `test_qa73_datenordner_erben` kann seine eigene Praemisse dann nicht mehr
  pruefen — es ueberspringt dann mit benanntem Grund statt rot zu werden.

**Zwei Fallen beim Bauen solcher Warteschleifen, beide selbst getreten:**

- `pgrep -f verify_segmented` findet die **eigene** Kommandozeile und dreht
  endlos; `pkill -f` killt entsprechend die eigene Shell. Ueber die PID warten
  oder das Suchmuster aus Teilen zusammensetzen.
- `sauber: $([ -z "$(git -C "$W" status --porcelain)" ] && echo ja)` meldet
  **ja**, wenn der Befehl FEHLSCHLAEGT. Leere Ausgabe ist nicht dasselbe wie
  „nichts zu melden" — den Exit-Code pruefen, nicht die Ausgabe.

**Und beim LESEN des Ergebnisses:** wandernde Ausfaelle sind Last, kein Regress.
Gemessen am 05.09. auf demselben Baum: mit dem Default (`-j 4`) zweimal rot mit
**verschiedenen** Dateien, jede isoliert gruen; mit `LIGHTOS_VERIFY_JOBS=2`
sauber durch. Wer bei `-j 4` Rot sieht, prueft das zuerst — und erst dann den
eigenen Diff.

### Keine Zeitbomben: festes Datum + gleitende Schwelle (QA-62/QA-63)

**Die Regel:** ein Test darf ein festes Kalenderdatum nicht gegen eine Schwelle
halten, die an HEUTE haengt. Er wird sonst irgendwann rot, **ohne dass jemand
etwas aendert** — und der Fehlschlag gehoert zu keinem Commit. Genau das hat am
22.08.2026 `main` rot gemacht: `test_crash_intake.py::RecencyTest` verglich
`2026-07-20` („neu") mit der Kaeltegrenze `30 Tage vor heute`; am 22.08. war das
33 Tage her. Ein reiner BACKLOG-PR fiel damit durch wie ein Feature-PR, und
niemand konnte den Fehler seinen eigenen Aenderungen zuordnen, weil er dort
nicht war.

**Was stattdessen:** das Datum am Lauftag ausrechnen, damit der Test die REGEL
misst statt eines Kalenderstands — Vorbild `RecencyTest` heute:

```python
ALT_TAGE, NEU_TAGE = 200, 3          # statt "2026-01-01" / "2026-07-20"
stempel = (datetime.now() - timedelta(days=NEU_TAGE)).strftime("%Y-%m-%dT%H:%M:%S")
```

Feste Daten sind ansonsten **erlaubt** und ueblich (neun Testdateien tragen
welche, alle gesund): gefaehrlich ist erst die Verbindung mit der gleitenden
Schwelle.

**Der Waechter:** `tests/test_zeitbomben_gate.py` (Werkzeug:
`tools/zeitbomben_gate.py`) waehlt statisch die Testdateien mit festem Datum aus
und **faehrt** sie mit einer um zehn Jahre vorgerueckten Uhr
(`tools/_zeitsprung/`). Wer dann rot wird und heute gruen ist, ist eine
Zeitbombe; wer schon heute rot ist, gehoert einem anderen Gate.

```bash
./venv/bin/python tools/zeitbomben_gate.py                 # Befund + Reparaturhinweis
./venv/bin/python tools/zeitbomben_gate.py --nur-kandidaten # nur die Vorauswahl

# Streifzug ueber die GANZE Suite (langsam, dafuer ohne Vorauswahl).
# Ueber verify_loop.sh, NICHT ueber verify_segmented.sh: nur das erste nimmt
# die PROC-02-Sperre. Direkt gestartet laeuft der Streifzug neben einer fremden
# vollen Suite — gemessen 21 rote Segmente, davon 18 einzeln kerngesund.
PYTHONPATH=tools/_zeitsprung LIGHTOS_ZEITSPRUNG_TAGE=3653 \
    ./tools/verify_loop.sh
```

⚠️ `LIGHTOS_ZEITSPRUNG_UHR=alle` zieht zusaetzlich `time.time` mit. Das ist fuer
einen bewussten Streifzug da, **nicht** fuer das Gate: Datei-Zeitstempel
(`st_mtime`) kommen aus der echten Uhr und lassen sich nicht mitverschieben —
gemessen werden dadurch drei kerngesunde Dateien rot (`test_vc_asset_gc`,
`test_janitor`, `test_qa58_bibliothek_schema_unberuehrt`), bei null
zusaetzlichen Funden.

## Werkzeuge starten gefahrlos (TOOL-27)

Viele Skripte unter `tools/` bauen die App oder Teile davon (`QApplication`,
`AppState`, Ansichten, das Hauptfenster). Ohne Schutz arbeiten sie dabei auf dem
Bestand des Rechners: der Show-Datenbank, den Einstellungen, der
Geraete-Bibliothek — und sie richten die gespeicherten DMX-Ausgaenge ein. Am
13.10.2026 hat ein direkt gestartetes Inventar-Werkzeug genau das getan.

Deshalb gilt:

- **Jedes Werkzeug, das die App baut, laedt als erste Import-Zeile die gemeinsame
  Sandbox** — vor jedem `src`-Import, weil viele Module ihre Pfade beim Import
  einfrieren:

  ```python
  import _werkzeug_sandbox  # noqa: F401  (TOOL-27: eigene Sandbox, vor jedem src-Import)
  ```

  Generatoren, die `_gen_env` oder `_builder` laden, haben sie damit schon.
- **Was die Sandbox tut** (`tools/_werkzeug_sandbox.py`): Sie lenkt den
  Datenordner der App (`XDG_DATA_HOME` bzw. `APPDATA`), die Show-Datenbank, die
  Ausgabe-Konfiguration und das Absturzprotokoll in einen Wegwerf-Ordner, der am
  Ende des Laufs verschwindet. Die Geraete-Bibliothek bekommt das Werkzeug als
  Kopie — gleicher Bestand, gleiche Profil-IDs, aber kein Schreiben ins Original.
  Ausgabe-Thread, serieller Kindprozess, rohes USB, Audio-Aufnahme und
  Datenumzug sind aus; ein Hauptfenster oeffnet die MIDI-Eingaenge des Rechners
  nicht von selbst (`LIGHTOS_NO_MIDI_AUTOCONNECT`).
- **Bewusste Vorgaben bleiben stehen.** Wer eine der Variablen selbst setzt
  (Testlauf, Bild-Sandbox, Sichtproben-Sandkasten), behaelt seinen Wert. Fuer den
  Datenordner, die Show-Datenbank, die Ausgabe-Konfiguration, das
  Absturzprotokoll und die Bibliothek zaehlt dabei nur eine Vorgabe im
  Temp-Bereich als bewusst — `APPDATA` ist unter Windows immer gesetzt, und eine
  Vorgabe auf die echte `universes.json` oder `current_show.db` wird umgelenkt
  (eine gesetzte Bibliothek ausserhalb des Temp-Bereichs wird kopiert).
- **Echte Daten nur auf Ansage.** Zwei Werkzeuge sollen am Bestand des Bedieners
  arbeiten und bekommen ihn nur mit `--echte-daten` (mit Warnzeile, App vorher
  schliessen, Ausgaenge bleiben auch dann zu): `tools/patch_quarantaene.py`
  (verwaiste Patch-Zeilen der eigenen Show) und `tools/build_full_show.py`
  (Alt-Generator auf dem vorhandenen Patch). Die Liste steht in
  `_werkzeug_sandbox.ECHTE_DATEN_ERLAUBT`; jedes andere Werkzeug bricht bei dem
  Schalter ab.
- **Nur lesen geht weiter:** `_werkzeug_sandbox.ECHTER_DATENORDNER` und
  `_gen_env.echte_universes_json()` nennen, was ohne Umlenkung gaelte
  (`build_spot90_testshow.py` waehlt so das Universum mit Ausgang).
- **Eigene Sandbox statt der gemeinsamen** haben `tools/app_messung.py`,
  `tools/verify_stage_reload.py` und das Bild-Werkzeug (`tools/anleitungsbilder/`)
  — sie setzen hart und pruefen sich selbst.
- **Nicht gemeint** sind Werkzeuge, die die App nicht bauen und deren Zweck der
  Bestand ist: `library_testreste.py`, `bibliothek_profil.py`,
  `fixture_herkunft.py` (Geraete-Bibliothek), `collect_crash_report.py`
  (Absturzprotokoll), `import_qlc_input_profile.py` (Controller-Profil ablegen),
  `hw5_longrun.py` und `mh_einmessen.py` (senden mit Absicht an den echten
  Port — **nie nebenbei starten**: `hw5_longrun.py` sucht sich ohne `--port`
  selbst den Enttec und sendet Blackout). Die Liste steht mit Begruendung im
  Waechter (`AM_BESTAND`); **jedes** Skript, das `src` laedt, muss geschuetzt
  sein oder dort stehen — und ein Bestands-Werkzeug darf weder den `AppState`
  noch die Show noch die Oberflaeche laden.
- **Inventar-Listen nachziehen**, ohne ins Repo zu schreiben:
  `tools/audit_tooltip_coverage.py --ausgabe DATEI` und
  `tools/ui_verification_checklist.py --ausgabe DATEI`.

Waechter: `tests/test_tool27_werkzeug_sandbox.py` (statisch ueber alle Skripte,
dazu beide Inventar-Werkzeuge nackt gestartet — `python tools/<name>.py` aus
einem fremden Arbeitsordner — gegen einen nachgestellten Datenordner samt
Gegenprobe; serielle Ports, USB, MIDI, Netz-Sockets und Kindprozesse werden
dabei mitgeschrieben) und `tests/test_tool19_werkzeuge_ohne_ausgang.py`.

## Token-schonende Regeln fuer Agents

- Bei groesseren Implementierungen **Sub-Tasks parallelisieren**
- Keine vollstaendigen Datei-Inhalte ausgeben wenn nur 5 Zeilen geaendert
- Bei Bug-Hunting erst grep/find statt vollstaendiger File-Reads
- Cleanup-/Format-Aenderungen separat von Logik-Aenderungen

## Was NIE passiert

- Force-Push auf main (`git push --force origin main`)
- Loeschen von User-Daten (`data/`, `shows/`, `fixtures/custom/`) ohne explizite Anweisung
- Installation von Dependencies ohne Hinweis im Manifest
- Commit von `__pycache__/`, `venv/`, `.claude/`, `*.db`, `*.log`
- Commit von API-Keys, Tokens, Passwoertern

## Was IMMER passiert

- `.gitignore` halten — neue Build-Artefakte ergaenzen
- Bei neuen Dependencies: `requirements.txt` aktualisieren
- Bei Architektur-Aenderungen: `README.md` oder `INSTALL.md` synchron halten
- Nutzer-sichtbare Aenderung: CHANGELOG-Fragment unter `changelog.d/` (nicht `CHANGELOG.md` direkt)
- Neues Item oder neuer Status: BACKLOG-Fragment unter `backlog.d/` (nicht `BACKLOG.md` direkt)
- Modale Dialoge (STAB-41): nie `SomeDialog(self).exec()` bzw. `dlg.exec()` ohne
  Freigabe — sonst bleibt der Dialog als Kind des Fensters liegen (nativer Absturz
  beim n-ten Dialog). Stattdessen `dialog_hilfe.ausfuehren(dlg)`; wenn danach noch
  Werte aus dem Dialog gelesen werden, `with dialog_hilfe.offen(dlg):` um `exec()`
  und das Lesen (`src/ui/dialog_hilfe.py`). Der Waechter
  `tests/test_stab41_dialoge_freigeben.py` prueft `main_window.py` und `views/`.
  `QMessageBox`/`QInputDialog`/`QFileDialog`-Statics brauchen das nicht.
- Ereignisse im Abbau (STAB-42): jedes Override von `hideEvent`, `closeEvent`,
  `changeEvent`, `leaveEvent` oder `focusOutEvent` in `src/ui` bekommt
  `@abbau_still` (`src/ui/abbau.py`). Raeumt Pythons Speicherbereinigung ein
  Widget ab, ist sein Instanz-Woerterbuch schon leer, wenn Qt beim Zerstoeren
  noch diese Ereignisse schickt — ein `self.<attribut>` wirft dann im gerade
  laufenden fremden Code (z. B. einem `paintEvent`). Der Dekorator uebergeht das
  Ereignis nur in diesem Zustand; echte Fehler bleiben laut. Eine Klasse, die
  auch GESUND ohne Instanz-Attribute auskommt, gehoert stattdessen mit Grund in
  die Ausnahmeliste des Waechters `tests/test_stab42_abbau_ereignisse.py`.
  Jedes `eventFilter` in `src/ui` bekommt `@abbau_still_filter` (Ausnahmen mit
  Grund in `FILTER_AUSNAHMEN` desselben Waechters).

## Plattform-Kompatibilitaet

- **Primaer:** Windows 10/11 x64
- **Sekundaer:** Windows 11 ARM64 (Snapdragon)
- **Code muss laufen auf beiden** ohne Verzweigung im Source
- Plattform-spezifisches via `sys.platform` oder `os.name` mit Fallback

## Logging

- Alle Module nutzen `print(f"[modul_name] info ...")` (kein logging-Modul)
- Fehler: `print(f"[modul_name] ERROR: ...")` mit Kontext
- Pro Subscriber try/except — ein Fehler darf andere nicht blocken
