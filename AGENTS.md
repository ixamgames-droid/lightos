# AGENTS.md: Einstieg für KI-Agenten in LightOS

LightOS ist eine DMX-Lichtsteuerung in Python und PySide6. Dieses Verzeichnis ist der
Git-Root, der Code liegt unter `src/` (`src/core/` Zustand und Engine, `src/ui/` Oberfläche).

Diese Datei reicht für eine einzelne Aufgabe. Weiter geht es hier:

| Frage | Datei |
|---|---|
| Tests, Gate, Fragmente, Fallen im Code | [`WORKFLOW.md`](WORKFLOW.md) |
| Mehrere Sitzungen, Tafel, was öffentlich stehen darf | [`COORDINATION.md`](COORDINATION.md) |
| Aufbau der Software | [`ARCHITECTURE.md`](ARCHITECTURE.md) |

**Mehrere Sitzungen arbeiten gleichzeitig an diesem Repo.** Sie sehen voneinander nur, was
gepusht ist. Deshalb vor einem Item: `git fetch`, dann `python tools/session_claim.py list`
und das Item mit `claim` belegen; nach dem Merge `release`.

**Das Repo ist öffentlich.** Private Laufzeitdaten (`data/`, `shows/`), Klarnamen,
Heimadressen und Sitzungs-Links gehören nicht hinein.

## Eine Aufgabe

1. **Zweig:** `feature/<kurz>` oder `fix/<kurz>` von `origin/main`, ein Worktree je Aufgabe. Auf `main` wird nie direkt gepusht.
2. **Umsetzen:** bestehende Systeme erweitern statt neu schreiben; erst `src/core/`, dann Event-Bus, dann `src/ui/`. Neue oder geänderte Logik bekommt einen Test, der ohne die Änderung rot ist.
3. **Fragmente** (siehe unten) und bei geänderter Bedienung oder neuem Default die Anleitung unter `docs/`.
4. **Test-Gate** grün:
   ```bash
   ./tools/verify_loop.sh                     # Linux, volle Suite
   ./tools/verify_loop.sh tests/test_x.py     # nur diese Datei
   ```
   ```powershell
   .\tools\verify_segmented.ps1               # Windows, volle Suite
   .\tools\verify_segmented.ps1 tests\test_x.py
   ```
   Nicht `pytest tests/` in einem Prozess: er stirbt an angesammeltem nativem Qt-Zustand. Die Runner starten deshalb einen Prozess je Testdatei.
5. **Commit und PR**, danach die Zusammenfassung (Vorlage unten). Gemergt wird nur über die Warteschlange der leitenden Sitzung.

Ist die Aufgabe unklar oder greift sie in die Architektur ein: fragen statt raten.

## Fragmente statt gemeinsamer Dateien

`CHANGELOG.md` und `BACKLOG.md` ändert ein normaler PR nicht. Alle PRs schrieben früher an
dieselben Stellen, kollidierten nach jedem Merge, und ein PR mit Konflikt bekommt keine CI.

**`changelog.d/JJJJ-MM-TT-<ID>.md`** ([Vorlage](changelog.d/README.md)): der fertige Abschnitt,
`### Datum — Titel (ID)` mit `#### Neu / …` oder `#### Behoben`. Nötig, wenn Nutzer die
Änderung beim Bedienen merken oder etwas Neues bekommen (auch eine neue Anleitung oder
Demo-Show). Kein Eintrag für reine Doku-Genauigkeit: korrigierte Beschreibungen, neue
Bildschirmfotos, tote Links, Kommentare.

**`backlog.d/<ID>.md`** ([Vorlage](backlog.d/README.md)): je Item eine Datei.

```
ID: UI-99
Prioritaet: P2
Status: review
Titel: Kurzer Titel des Items

Was fehlt, woran man es merkt, wann es erledigt ist.
```

Bei einem vorhandenen Item genügen `ID:` und `Status:` (`todo`, `review`, `teils`, `done`,
`blocked`), dazu optional `Status-Notiz:`. Die Nummer für ein neues Item holt
`python tools/backlog_ids.py --gruppe UI`; das Werkzeug sieht auch offene PR-Zweige. Von Hand
geraten wurde `FM-30` dreimal am selben Tag vergeben.

Einsammeln macht nur die leitende Sitzung (`tools/changelog_sammeln.py`,
`tools/backlog_sammeln.py`). Bewusste Korrekturen am `CHANGELOG.md` brauchen einen
Commit-Betreff mit `changelog:`, der Release-Schritt `changelog: release x.y.z`.

## Regeln im Code

- **Plattformen:** Linux, Windows x64 und Windows ARM64 mit demselben Quelltext; Unterschiede über `sys.platform`/`os.name` mit Rückfall. Auf ARM gibt es kein `python-rtmidi`, dort läuft der WinMM-Weg: MIDI-Änderungen für beide Wege durchdenken.
- **Ausgaben:** `print(f"[modul] …")`, Fehler `print(f"[modul] ERROR: …")`, kein `logging`. Je Abonnent ein `try/except`, damit ein Fehler die anderen nicht aufhält.
- **Neue Abhängigkeit:** `requirements.txt` und Lizenzhinweise mitziehen.
- **Nie:** Force-Push; `data/`, `shows/` oder `fixtures/custom/` löschen; `venv/`, `__pycache__/`, `.claude/`, `*.db`, `*.log` oder Zugangsdaten committen.

## Zusammenfassung am Ende

```
## Zusammenfassung
- Was geändert: …
- Dateien, Zweig, PR: …
- Tests: … (Gate grün? welche neu?)
- Offen: …

### Memory-/Doku-Updates
- Teilsystem: …
- Geänderte Defaults oder Bedienung: …
- Neue Kopplungen (was muss zusammen geändert werden): …
```

Der zweite Block ist nötig, weil die Wissenssammlung außerhalb des Repos liegt und nur die
leitende Sitzung sie pflegt.
