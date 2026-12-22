# WORKFLOW.md: Tests, Gate, CI und Fallen im Code

Der Ablauf einer Aufgabe steht in [`AGENTS.md`](AGENTS.md), die Zusammenarbeit der Sitzungen
in [`COORDINATION.md`](COORDINATION.md). Hier steht, was man beim Prüfen und Mergen wissen muss.

## Git

- `feature/<kurz>` und `fix/<kurz>` von `origin/main`. Kein direkter Push auf `main`, kein Force-Push. Vor dem ersten Push rebasen, danach `origin/main` in den Zweig mergen.
- Aufräumen und Formatieren getrennt von Logik committen.

### Commit-Messages

`<typ>(<bereich>): <kurze Beschreibung> (<BACKLOG-ID>)`, Typ englisch (`feat`, `fix`, `docs`,
`test`, `refactor`, `chore`), Beschreibung auf Deutsch. Einzelheiten:
[CONTRIBUTING.md](CONTRIBUTING.md#commits).

### Fragmente

Wann ein Eintrag nötig ist und wie er aussieht, steht in `AGENTS.md`. Für die Sitzung, die
einsammelt, und bei roten Wächtern:

- **Changelog:** `./venv/bin/python tools/changelog_sammeln.py --pruefen`, dann ohne Schalter; Betreff `changelog: sammeln`. Der Wächter `tests/test_changelog_fragmente.py` meldet jede andere Änderung an `CHANGELOG.md`. Bewusste Korrekturen beginnen mit `changelog:`, der Release-Schritt (Kopf `## [Unreleased]` umbenennen, neuen anlegen) heißt `changelog: release x.y.z`. Fragmente liegen in `changelog.d/`.
- **Backlog:** `./venv/bin/python tools/backlog_sammeln.py --pruefen`, `--dry-run`, dann ohne Schalter; Betreff `backlog: sammeln`. Ein `review`-Fragment ohne gefundene PR-Nummer bleibt liegen (`--pr N` hilft).
- **Testdatei mit Item-ID im Namen = Spur (QA-64):** gibt es `tests/test_ui137_*.py`, gilt UI-137 als begonnen, und `tests/test_qa64_implizite_spur.py` wird rot, solange das Item auf `todo` steht. Dann den Status nachziehen. Ist die Datei Absicht ohne Umsetzung: `<!-- spur: keine -->` ins Fragment.

## Tests vor jedem Commit

Die betroffenen Testdateien, headless und ein Prozess je Datei:

```
./tools/verify_loop.sh tests/test_x.py          # Linux
.\tools\verify_segmented.ps1 tests\test_x.py    # Windows
```

Den Rückgabewert nicht durch eine Pipe verlieren: `… | tail` meldet auch bei roten Tests
Erfolg. Bei Änderungen an der Oberfläche die Ansicht zusätzlich einmal ansehen.

## Test-Gate vor dem Merge

```
./tools/verify_loop.sh            # Linux: Syntax-Check und volle Suite
./tools/verify_loop.ps1           # Windows, mit Sperre über ../run_tests.ps1 -Isolate
./tools/verify_segmented.ps1      # Windows ohne ../run_tests.ps1 (ohne Sperre)
```

- **Exit 0 heißt grün.** Rot selbst beheben, nicht mit kaputtem Stand weiterreichen.
- **Dauer** auf Linux rund 40 Minuten mit drei Spuren (12/2026), abgekoppelt starten. Spuren über `LIGHTOS_VERIFY_JOBS`. Logs je Datei in `.pytest_segments/`.
- **Ein Prozess je Testdatei** (XPLAT-11): in einem Sammelprozess stirbt die Suite an angesammeltem Qt-Zustand, an wechselnden Dateien, die einzeln grün sind. `LIGHTOS_VERIFY_SINGLE=1` erzwingt ihn trotzdem.
- **Sperre:** ohne Dateiangabe wartet das Linux-Gate auf `.git/.pytest_lock` im gemeinsamen Git-Verzeichnis, also über alle Worktrees. Auf Windows sperrt `../run_tests.ps1` (Exit 98: Warten abgelaufen, 99: übersprungen).
- **WebEngine-Tests** laufen in einer eigenen Spur, nie zwei gleichzeitig; die übrigen Dateien holen sich ihre Spur aus einer Warteschlange (PROC-28). `LIGHTOS_SEG_LAENGSTE_ZUERST=1` sortiert nach gemerkter Laufzeit, ist aber aus: es legte die schwersten Dateien gleichzeitig an den Anfang und ließ `test_anleitungsbilder` ins Zeitlimit laufen.
- **Alle vier Runner setzen dieselbe Umgebung;** das hält `tests/test_gate_runner_parity.py` fest. Als einer außerhalb des Repos lag, meldete er zwölf rote Dateien, die der andere grün sah.

### Das Gate prüft den Stand, den es bekommt (PROC-13)

Zwei Messfehler sehen aus wie wacklige Tests und haben je Stunden gekostet:

1. **Der Baum ändert sich waehrend des Laufs.** Dann testet jede Datei einen anderen Stand.
2. **Er war von vornherein der falsche:** ein Zweig von vor einem Merge testet den Fehler, den der Merge schon behoben hat.

Abhilfe ist ein eigener, auf den Commit festgepinnter Worktree; vorher `git log -1` mit
`origin/main` vergleichen:

```
git worktree add --detach ../wt-gate <commit>
cd ../wt-gate && ./tools/verify_loop.sh      # bzw. verify_loop.ps1
```

- Das venv: `verify_loop.ps1` findet auch das des Haupt-Checkouts, `verify_loop.sh` sucht **nur im Repo** (ein Symlink genügt).
- Nicht in den Temp-Bereich legen: `conftest.py` übernimmt sonst einen dort liegenden Datenordner (QA-73).
- Warteschleifen: `pgrep -f verify_segmented` findet die **eigene** Kommandozeile und endet nie, `pkill -f` beendet die eigene Shell. Über die PID oder die Schlusszeile im Log warten.
- Leere Ausgabe ist kein Erfolg: `[ -z "$(git status --porcelain)" ]` ist auch wahr, wenn der Befehl scheitert. Den Rückgabewert prüfen.

### Ein rotes Segment deuten

| Beobachtung | Bedeutung |
|---|---|
| keine `FAILED`-Zeile | nativer Absturz beim Abbau (QA-24). Das sagt etwas über die Dringlichkeit, es ist keine Entwarnung: hinter dieser Lesart steckte XPLAT-09 neun Testdateien lang |
| wechselnde Dateien, einzeln grün | Last. Mit `LIGHTOS_VERIFY_JOBS=2` wiederholen, bevor man den eigenen Diff verdächtigt |
| Fenster- oder MIDI-Tests rot | läuft eine LightOS-Instanz? (8 von 8 statt 2 von 6 rot, XPLAT-14) |
| „Zeitbudget beim Seitenladen gerissen“ oder eine Render-Zusicherung zu früh | Last auf der WebEngine; die Datei einzeln gegenprüfen |
| Segfault aus der Speicherbereinigung | die Stack-Angaben sind verfälscht; nicht ihnen nachgehen, sondern die Absturzrate über mehrere Läufe messen |

Die Runner wiederholen nichts von selbst, denn das würde echte Fehler mitheilen. Unterschied:
Linux zählt jeden Rückgabewert ungleich 0 als rot, Windows wertet native Abstürze (große
negative Codes) als Umgebungsrauschen, sonst wäre das Gate dort dauerhaft rot.

## CI vor dem Merge

- **„Nichts rot“ reicht nicht** (PROC-10, PROC-03). `./venv/bin/python tools/pr_ci_status.py <PR>` ist nur grün, wenn mindestens ein Check fertig ist und alle erfolgreich sind. `gh pr checks --watch` endet auch mit 0, wenn es gar keine Checks gibt; so rutschte am 03.09.2026 ein ungeprüfter PR durch.
- `tools/pr_bereit.py <PR> --strict` prüft zusätzlich Aktualität gegen `main`, Entwurf, Claim und doppelte Backlog-IDs.
- **GitHub legt keinen Lauf an** („no checks reported“): ein paar Minuten warten, dann `origin/main` in den Zweig mergen und pushen. PR schließen und wieder öffnen hilft nicht.
- **Kurzweg für reine Doku** (PROC-19): ändert ein PR nur `*.md` im Wurzelverzeichnis, `changelog.d/*.md`, `backlog.d/*.md` oder Markdown und Bilder unter `docs/`, laufen statt der vollen Suite nur die Gates aus `tools/doku_gates.txt`. Eine einzige andere Datei genügt für die volle Suite. Das entscheidet `tools/geaenderte_dateien_klasse.py`; lokal: `./tools/verify_loop.sh --doku`. Ein neuer Test, der Anleitung, Backlog oder Changelog liest, gehört in diese Liste (`tests/test_proc19_doku_schnellweg.py`).

## Keine Zeitbomben (QA-62, QA-63)

Ein Test darf ein festes Datum nicht mit einer Schwelle vergleichen, die an heute hängt. Am
22.08.2026 wurde `main` so ohne jede Änderung rot. Das Datum stattdessen ausrechnen:

```python
stempel = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S")
```

Feste Daten ohne gleitende Schwelle sind in Ordnung. Der Wächter `tests/test_zeitbomben_gate.py`
fährt verdächtige Dateien mit um zehn Jahre vorgestellter Uhr. Die ganze Suite so prüfen, über
`verify_loop.sh` wegen der Sperre:

```bash
PYTHONPATH=tools/_zeitsprung LIGHTOS_ZEITSPRUNG_TAGE=3653 ./tools/verify_loop.sh
```

## Werkzeuge, die die App bauen (TOOL-27)

Skripte unter `tools/`, die `QApplication`, `AppState` oder Ansichten bauen, laden als erste
Zeile die gemeinsame Sandbox, vor jedem `src`-Import, weil viele Module ihre Pfade beim Import
festhalten:

```python
import _werkzeug_sandbox  # noqa: F401  (TOOL-27: eigene Sandbox, vor jedem src-Import)
```

`_gen_env` und `_builder` bringen sie mit. Sie lenkt Datenordner, Show-Datenbank,
Ausgabe-Konfiguration und Absturzprotokoll in einen Wegwerf-Ordner, gibt der App eine Kopie
der Gerätebibliothek und schaltet Ausgabe, USB, Audio und MIDI ab. Der Anlass: Am 13.10.2026
arbeitete ein direkt gestartetes Inventar-Werkzeug auf der echten Show-Datenbank.

- **Echte Daten** bekommen nur `tools/patch_quarantaene.py` und `tools/build_full_show.py` mit `--echte-daten`, die Ausgänge bleiben auch dann zu.
- **`tools/hw5_longrun.py` und `tools/mh_einmessen.py` senden mit Absicht an echte Geräte.** Nie nebenbei starten: `hw5_longrun.py` sucht sich ohne `--port` selbst den Enttec und sendet Blackout.
- **Jedes Skript, das `src` lädt,** ist geschützt oder steht mit Grund in der Liste `AM_BESTAND` des Wächters `tests/test_tool27_werkzeug_sandbox.py`.
- Inventar-Listen ohne Schreiben ins Repo: `tools/audit_tooltip_coverage.py --ausgabe DATEI`, `tools/ui_verification_checklist.py --ausgabe DATEI`.

## Qt-Fallen in `src/ui`

- **Dialoge freigeben (STAB-41):** nie `SomeDialog(self).exec()`; der Dialog bleibt sonst als Kind des Fensters liegen, und beim n-ten stürzt die App nativ ab. `dialog_hilfe.ausfuehren(dlg)`, oder `with dialog_hilfe.offen(dlg):`, wenn danach noch Werte gelesen werden (`src/ui/dialog_hilfe.py`, Wächter `tests/test_stab41_dialoge_freigeben.py`). Die statischen Aufrufe von `QMessageBox`, `QInputDialog` und `QFileDialog` brauchen das nicht.
- **Ereignisse im Abbau (STAB-42):** `hideEvent`, `closeEvent`, `changeEvent`, `leaveEvent` und `focusOutEvent` bekommen `@abbau_still`, jedes `eventFilter` `@abbau_still_filter` (`src/ui/abbau.py`). Räumt Python ein Widget ab, sind seine Attribute schon weg, wenn Qt diese Ereignisse noch schickt; der Fehler schlägt dann in fremdem Code auf. Ausnahmen mit Grund stehen im Wächter `tests/test_stab42_abbau_ereignisse.py`.

## Immer mitziehen

- Neue Abhängigkeit: `requirements.txt` und Lizenzhinweise.
- Neue Build-Reste: `.gitignore`.
- Geänderte Architektur oder Installation: `README.md` bzw. `INSTALL.md`.
