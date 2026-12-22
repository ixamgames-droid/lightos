# COORDINATION.md: mehrere KI-Sitzungen, ein Repo

`AGENTS.md` sagt, wie gearbeitet wird. Hier steht, wie sich die Sitzungen nicht in die Quere
kommen und was davon öffentlich stehen darf.

Keine Sitzung sieht den Verlauf der anderen. Daraus folgt alles Weitere: **Was nicht gepusht
ist, existiert für die anderen nicht.**

## 1. Rollen

| Sitzung | Aufgabe |
|---|---|
| **`A`, leitend** (Linux) | teilt Arbeit zu, führt die Merge-Warteschlange, pflegt Second Brain und Prozess, entscheidet bei Konflikten |
| **`B`** (Windows ARM), **`D`** (Windows x64), weitere | arbeiten Zugeteiltes ab, melden „bereit“ mit PR-Nummer auf der Tafel |

- **Zuteilen heißt benennen:** Item, Reihenfolge, Grund. „Das ist frei für dich“ ist keine Zuteilung; damit haben schon beide Seiten gewartet.
- **A entscheidet das Was, die andere Sitzung das Wie.** Zwischenschritte brauchen keine Freigabe.
- **Was auf einem anderen Rechner besser messbar ist, gehört dorthin,** auch wenn A es schreiben könnte.
- **Selbst suchen** (PROC-23) darf eine Sitzung nur, wenn A sich auf der Tafel abgemeldet hat: Items, die nur sie erledigen kann, oder kleine allgemeine. Läuft sie sonst leer, meldet sie das und wartet.
- **Gemergt wird nur über die Warteschlange von A** (Gate, `pr_bereit --strict`, Gegenprüfung) und nur mit Freigabe des Projektinhabers.
- **In den Second Brain** (`~/SecondBrain`, privat, außerhalb des Repos) schreibt nur A: zwei Schreiber überschreiben einander dort ohne Meldung. Erkenntnisse kommen als Backlog-Fragment oder Blocker.
- **Systemeinstellungen** der Rechner von B und D (Netzwerk, Treiber, Firewall, Energie, Autostart) ändert keine Sitzung ohne ausdrückliche Freigabe.

## 2. Ein Item von der Tafel bis zum Merge

Einmal je Rechner den privaten Tafel-Klon neben `repo/` anlegen (PROC-25):

```
gh repo clone ixamgames-droid/lightos-intern ../lightos-intern
```

Anderer Ort über `LIGHTOS_TAFEL_REPO`. Fehlt der Klon oder zeigt er auf das falsche Repo,
endet jeder Befehl mit Exit 3 und nennt den Klon-Befehl; sonst landete die Tafel womöglich im
öffentlichen Repo.

```
git fetch origin
./venv/bin/python tools/session_claim.py list
./venv/bin/python tools/session_claim.py claim OUT-51 --session B \
    --branch fix/out51-sendefehler --files src/core/dmx/output_manager.py
… arbeiten, Gate, PR, Merge …
./venv/bin/python tools/session_claim.py release OUT-51 --session B --status done
```

- **`claim` holt den Stand, prüft und pusht sofort.** War jemand schneller, meldet es „belegt“.
- **`--files` angeben:** das Werkzeug warnt dann vor Überschneidungen mit fremden Claims (`--strikt` verweigert mit Exit 2). Ein erneutes `claim` ersetzt die Liste, also immer vollständig angeben.
- **Claims verfallen nach 4 Stunden** ohne `refresh`. `refresh` belebt einen freigegebenen Claim nicht wieder; dann neu `claim`.
- **Ohne Claim kein Merge** (PROC-14): `tools/pr_bereit.py <PR>` endet mit Exit 1. Deshalb vor dem Einreihen belegen und erst nach dem Merge freigeben. Bewusste Ausnahme: `--ohne-claim "Grund"`.
- **Doppelte Backlog-IDs** meldet derselbe Aufruf als „ID-Konflikt“ (PROC-06). Wer später kam, nimmt eine neue Nummer.
- **Reine Doku-PRs** fahren in der CI nur die Gates aus `tools/doku_gates.txt` (PROC-19, siehe `WORKFLOW.md`). Status-Pflege vom Code zu trennen hält die Schlange kurz.
- **Rechner und Geräte** (RIG-WIN, RIG-LINUX, APP-WIN) werden genauso belegt wie Items.

### Was gehört wohin

| Frage | Ort |
|---|---|
| Was ist zu tun, was wurde gefunden? | `BACKLOG.md`; Neues und Status als Fragment `backlog.d/<ID>.md` |
| Wer arbeitet woran, was blockiert? | `SESSIONS.md` im privaten Repo `lightos-intern` |
| Was muss der Projektinhaber entscheiden? | `ENTSCHEIDUNGEN.md` dort (`session_claim.py entscheidung add/list/done`) |
| Was haben wir gelernt? | Second Brain, über A |

Liegt für ein Item schon ein Fragment in `backlog.d/`, dieses ändern statt ein zweites
anzulegen. Hat A es inzwischen eingesammelt, meldet Git „geändert/gelöscht“: die eigene
Fassung behalten. Eingesammelt wird nur von A, in einem kleinen PR auf frischem `main`
(`tools/backlog_sammeln.py --pruefen`, `--dry-run`, dann ohne Schalter; Betreff
`backlog: sammeln`); aus `review` wird dabei `done (<Datum>, PR #N)`.

### Briefe und Blocker

- Eine Nachricht an eine Sitzung beginnt mit `AN B:`, `AN A UND B:` oder `AN ALLE:`. Lesen: `session_claim.py list --fuer B`; `list` allein zeigt nur die letzten fünf.
- Text über stdin, sonst führt die Shell Backticks darin aus: `session_claim.py blocker --session A --datei - <<'EOF'`. Windows PowerShell 5.1 macht aus Umlauten in einer Pipe still `?`; dort `--datei brief.txt` (UTF-8).
- Blocker verfallen nach 7 Tagen (PROC-08), außer ungelesenen Briefen und dem letzten Eintrag jeder Sitzung (die Lesemarke für `list --fuer`). Der Volltext bleibt in der Historie: im Tafel-Klon `git log -p origin/main -- SESSIONS.md`, vor dem 25.10.2026 hier `git log -p origin/sessions -- SESSIONS.md`.
- Die Tafel ist privat, Klarnamen und Pfade sind dort erlaubt. Zugangsdaten nie; das Werkzeug lehnt sie ab.

## 3. Was öffentlich stehen darf

Befunde vollständig, Person und Nutzdaten pseudonym.

| Darf hinein | Bleibt draußen oder wird ersetzt |
|---|---|
| Befunde, Messwerte, `file:line`, Wege zum Nachstellen | Show-Dateien, Show-Datenbank, `universes.json`, MIDI-Mappings |
| Gerätetypen, Kanalzahlen, Profilnamen | echte Netzadressen, Seriennummern |
| Beobachtungen aus dem Betrieb | Klarnamen, private Pfade (`/home/<konto>/…`, `C:\Users\<konto>\…`) |
| Zweige, PR-Nummern, Item-IDs | Sitzungs-Links (`claude.ai/code/session_…`), auch in Commits |

Ersetzen statt schwärzen, und immer gleich:

- Der Betreiber des Rigs heißt **„Robin“**. Die Zuordnung steht nur lokal.
- Pfade in Code und Tests: `/home/user/…`, `C:\Users\X\…`.
- Beispiel-Adressen in `docs/`: `192.0.2.0/24`, `198.51.100.0/24` oder der Art-Net-Bereich `2.x.x.x`, nie Heimnetz-Adressen (Wächter `tests/test_priv07_doku_beispieladressen.py`). Tests dürfen private Bereiche nutzen, wenn es um die Adresse selbst geht.

Der Altbestand (495 Stellen) bleibt nach Entscheidung vom 26.08.2026 stehen (PRIV-03): die
Ersetzung brächte jeden offenen Zweig in Konflikt, und die Git-Historie behielte den Namen
ohnehin. Für neue Texte gilt die Tabelle ausnahmslos.

**Wächter `tests/test_keine_privaten_dateien.py`:** unter `data/` und `shows/` ist nur
Mitgeliefertes erlaubt, dazu keine Benutzernamen in Pfaden. Der Anlass: Am 05.08.2026 kam mit
PR #593 eine Sicherung der echten Show-Datenbank ins öffentliche Repo, an der `.gitignore`
vorbei, durch ein bloßes `git add data/`. Deshalb eine Positivliste.

Rutscht doch etwas durch: `git rm --cached <datei>`, `.gitignore` nachziehen, Blocker setzen.
Die Historie umzuschreiben entscheidet nur der Projektinhaber.

### Dependabot (PROC-24)

Eingeschaltet sind nur Sicherheits-PRs, keine laufenden Versions-Updates; die würden bei drei
CI-Plattformen die Schlange fluten. Sie gehen wie jeder PR durch die Warteschlange. A prüft,
ob nur die Untergrenze steigt und ob `THIRD_PARTY_NOTICES.md` mitmuss. **PySide6** wartet
immer auf eine Prüfung unter Linux, Windows x64 und Windows ARM; dort liegen die bekannten
Abbau- und Schriftfallen. Nicht mergebare Sicherheits-PRs bekommen ein Backlog-Fragment mit
Grund.

## 4. Fallen der Parallelarbeit

- **Eine volle Suite je Rechner.** `./tools/verify_loop.sh` ohne Argumente wartet auf die Sperre `repo/.git/.pytest_lock` (gemeinsames Git-Verzeichnis, gilt für alle Worktrees). Einzelne Dateien laufen ohne Sperre, außer WebEngine-Tests: die nehmen `.webengine_lock`, weil es rechnerweit nur einen brauchbaren WebGL-Kontext gibt. Direktes `pytest` umgeht beides.
- **Ein Worktree je Aufgabe,** als Geschwister von `repo/`: `../wt-<kurz>`. Fremde Worktrees nicht aufräumen; am 06.08.2026 verschwand so einer während der Arbeit.
- **Die laufende App gehört dem Menschen.** Sie hält MIDI-Clients und macht Tests, die Fenster bauen, messbar instabiler (XPLAT-14). Vor einem Neustart auf der Tafel nachsehen, ob jemand am Rig misst.
- **Hardware und Second Brain sind nicht technisch gesperrt.** Hier trägt nur die Absprache.

### Echte Daten und echte Ausgabe nur in der echten App (STAB-39)

`main.py` setzt beim Start `LIGHTOS_ECHTE_APP=1`. Jedes andere Python, das `src` importiert,
bekommt einen Wegwerf-Datenordner und eine stumme Ausgabe, mit einer Warnzeile `STAB-39`.
Der Anlass: dreimal öffneten Probeskripte die echte Show-Datenbank und stießen die
DMX-Ausgabe an.

- Bewusst echt, nur auf Ansage des Menschen und nur vor dem einzelnen Befehl: `LIGHTOS_ECHTE_DATEN=1` (Datenordner), `LIGHTOS_ECHTE_AUSGABE=1` (Ausgabe, z. B. `tools/hw5_longrun.py`, `tools/mh_einmessen.py` am Rig). Nie exportieren.
- **`LIGHTOS_ECHTE_APP` nie von Hand setzen:** das wäre die Freigabe für beides zugleich.
- In einer Claude-Code-Shell (`CLAUDECODE=1`) setzt auch `main.py` sie nicht. Eine so gestartete App, auch über `app.sh`, ist ein **Probelauf**: Wegwerf-Daten, keine DMX-Ausgabe, „PROBELAUF“ im Fenstertitel, nur die Lizenzdatei wird lesend mitgegeben.
- `LIGHTOS_DATEN_ORDNER=<pfad>` gibt den Wegwerf-Ordner vor. Sandkästen (`tests/conftest.py`, `tools/_werkzeug_sandbox.py`, `tools/anleitungsbilder/sandbox.py`) setzen `LIGHTOS_SANDKASTEN=1`; das gilt nur im Temp-Bereich.
- Installer und Bestands-Werkzeuge (`install.py`, `uninstall.py`, `tools/collect_crash_report.py`, Bibliotheks-Werkzeuge) geben sich die Datenfreigabe selbst, nur als Skript gestartet.
- Verhalten außerhalb von pytest zeigt ein Test mit Kindprozess und tmp-`HOME`, nie ein Skript gegen das echte Home.
