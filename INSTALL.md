# LightOS - Installation

LightOS laeuft auf **Linux und Windows**. Beide Wege stehen hier:
Windows direkt unten, **[Linux weiter unten](#linux-x86_64)**.

## Schnellstart (Windows)

> **Ohne Python:** es gibt auch ein fertiges Setup (`LightOS-Setup.exe`), siehe
> [Windows-Setup](#windows-setup-lightos-setupexe--ohne-python). Der Weg hier unten
> ist die Installation aus dem Quellcode.

```cmd
python install.py
```

> **Mehrere Python-Versionen installiert?** `python` startet die Version, die im
> PATH zuerst steht — nicht unbedingt die gewuenschte (gesehen: 3.12 installiert,
> `python` war trotzdem 3.14). Der Python-Launcher `py` (kommt mit dem Installer
> von python.org) waehlt die Version ausdruecklich. `py -0p` zeigt, was
> installiert ist; dann zum Beispiel:
>
> ```cmd
> py -3.12 install.py
> ```
>
> Das `venv/` uebernimmt diese Version — danach immer `venv\Scripts\python …`
> benutzen, nicht `python`.

Das war's. Das Script:
- Prueft Python-Version (>= 3.11)
- Prueft Python-Architektur vs. OS-Architektur (auf Windows-ARM: x64-Python nehmen, natives ARM64-Python ist nicht unterstuetzt, siehe unten)
- Erstellt `venv/`
- Installiert Kern-Abhaengigkeiten + optionale Pakete separat
- Legt App-Verzeichnisse an
- Legt auf dem Desktop die Verknuepfung `LightOS.lnk` an — ohne Rueckfrage;
  `--no-shortcut` laesst sie weg (eine Startmenue-Verknuepfung gibt es nicht)
- Speichert Manifest fuer sauberes Deinstallieren

Die Test-Abhaengigkeiten (pytest & Co.) installiert das Script **nicht** — wer
die Testsuite fahren will, siehe [Entwickeln und Tests](#entwickeln-und-tests).

## Lizenz und Testzugang

LightOS ist in der Testphase und startet nur mit einer gueltigen **Lizenzdatei**
(Urheber: [ixamgames-droid](https://github.com/ixamgames-droid/lightos), alle
Rechte vorbehalten - siehe [LICENSE](LICENSE)). Beim ersten Start fragt LightOS
danach: **Lizenzdatei auswaehlen…** anklicken und die erhaltene Datei waehlen.
Von Hand gehoert sie als `lightos-lizenz.lic` in den App-Datenordner
(`%APPDATA%\LightOS` bzw. `~/.local/share/LightOS`). Geprueft wird nur beim
Start, ohne Internet; eine laufende Show wird nie unterbrochen. Testzugang und
Einzelheiten: [docs/LIZENZ_UND_TESTZUGANG.md](docs/LIZENZ_UND_TESTZUGANG.md).

## Voraussetzungen

| | x64 (AMD64) | ARM64 (Snapdragon) |
|---|---|---|
| **Windows** | 10/11 | 11 (ARM-Version) |
| **Linux** | X11 (getestet: Mint 22.3) | nicht getestet |
| **Python** | 3.11+ (3.12/3.13/3.14 OK) | 3.11+ **x64-Build** (laeuft per Emulation) |
| **VS Build Tools** | nicht noetig | nicht noetig (nur bei nativem ARM64-Python fuer `python-rtmidi`) |

### Python auf Windows-ARM (Snapdragon): x64-Python nehmen

**Empfehlung: das normale x64-Python**, auch auf einem ARM-Geraet. Windows
fuehrt es per Emulation aus, und damit geht alles - auch der 3D-Visualizer.

- `winget install Python.Python.3.12 --architecture x64`
- oder von https://www.python.org/downloads/windows/ den "Windows installer (64-bit)"
- danach install.py mit genau diesem x64-Python starten:
  `"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" install.py --neu-venv`
  (PowerShell: `& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" install.py --neu-venv`).
  `py -0p` zeigt alle installierten Pythons mit Pfad - das x64-Python ist der
  Eintrag **ohne** `-arm64`. `py -3.12-64` ist nicht eindeutig: seit Python 3.11
  heisst `-64` nur "nicht 32-bit" und kann auch das ARM64-Python treffen.
- `--neu-venv` loescht ein vorhandenes `venv` und legt es mit dem laufenden
  Python neu an. Ohne den Schalter bliebe ein frueher mit ARM64-Python gebautes
  `venv` bestehen (und damit weiter kein 3D). Erkennt der Installer selbst, dass
  das `venv` eine andere Architektur hat, fragt er nach.

**Natives ARM64-Python ist nicht unterstuetzt (instabil, kein 3D) - x64-Python
nehmen.** Instabil: mit einem venv aus nativem ARM64-Python stuerzte LightOS in
6 von 12 Starts nach rund 9 s mit Access Violation ab, an wechselnden Stellen
(XPLAT-51); mit x64-Python und derselben PySide6-Version nie. Kein 3D: die
ARM64-Pakete von PySide6-Addons enthalten kein QtWebEngine (gemessen an 6.11,
XPLAT-45); das Menue "3D-Visualizer" meldet dann "Visualizer nicht verfuegbar".
Der Installer bricht in diesem Fall ab (Exit-Code 3, XPLAT-56) und nennt den
winget-Befehl und den Aufruf mit `--neu-venv`; die Startskripte warnen nur und
starten trotzdem. Massgeblich ist das Python, mit dem LightOS danach laeuft:
bleibt ein vorhandenes x64-`venv` stehen, laeuft install.py auch mit
ARM64-Python durch (das `venv` wird dann nicht neu angelegt); ein x64-Installer
bricht ab, wenn ein vorhandenes ARM64-`venv` nicht neu angelegt werden darf
(Rueckfrage mit Nein). `--no-venv` mit ARM64-Python bricht ab (ausser mit dem
Test-Schalter `--arm64-trotzdem`, s. u.).
`python-rtmidi` baut dort nur mit den MSVC Build Tools
(https://visualstudio.microsoft.com/visual-cpp-build-tools/, "Desktop
Development with C++") - ohne sie laeuft MIDI ueber den eingebauten WinMM-Weg.
Welche Qt-Module ein Python mitbringt, zeigt `python tools/qt_module_befund.py`.
Der Installer meldet beide Faelle.

## Installer-Optionen

```cmd
python install.py                # Standard (venv + shortcut)
python install.py --no-venv      # In aktuelles Python installieren
python install.py --no-shortcut  # Keine Desktop-Verknuepfung
python install.py --dev          # Mit pyinstaller fuer Builds (KEINE Test-Pakete)
python install.py --neu-venv     # Vorhandenes venv mit diesem Python neu anlegen
```

`--arm64-trotzdem` ist nur fuer Tests und Entwicklung: damit installiert
install.py auf Windows-ARM auch mit nativem ARM64-Python weiter, statt
abzubrechen - das Ergebnis bleibt nicht unterstuetzt (instabil, kein 3D).

Statt `python` geht ueberall auch `py -3.12` (bzw. die gewuenschte Version), s. o.

## Entwickeln und Tests

Fuer die App selbst reicht `install.py`. Die Testsuite braucht zusaetzlich
pytest, pytest-timeout (Pflicht, `pytest.ini` setzt ein Zeitlimit je Test),
hypothesis und Pillow — sie stehen bewusst **nicht** in `requirements.txt`:

```cmd
venv\Scripts\python -m pip install -r requirements-dev.txt
```

Danach das Test-Gate (ein Prozess je Testdatei, headless — kein Fenster):

```powershell
.\tools\verify_segmented.ps1              # Windows, alle Testdateien
.\tools\verify_segmented.ps1 tests\test_x.py   # nur diese Datei
```

```bash
./tools/verify_loop.sh                    # Linux
```

Fehlt pytest, endet jedes Segment sofort mit `No module named pytest`, und das
Gate meldet „0/… Segmente gruen" — dann die `pip install`-Zeile oben nachholen.
`pytest tests/` direkt aufzurufen ist kein Ersatz fuer das Gate (Begruendung in
[AGENTS.md](AGENTS.md)).

## Deinstallation

```cmd
python uninstall.py              # Interaktiv (fragt pro Bereich)
python uninstall.py --yes        # Installation ohne Rueckfrage entfernen - eigene Daten bleiben
python uninstall.py --dry-run    # Nur anzeigen was entfernt wuerde
python uninstall.py --purge      # Zusaetzlich ALLE eigenen Daten loeschen (fragt nach)
```

**Eigene Daten bleiben, solange `--purge` nicht dabei steht.** Im
App-Datenordner (`%APPDATA%\LightOS`, unter Linux `~/.local/share/LightOS`)
liegen eigene Shows (`shows/`), Show-DB, Universen, MIDI-Mappings, Gruppen,
Modifier, Fixture-Bibliothek, Snaps, Buehnen, Profile, Auto-Save und Logs.

Welche Option loescht was:

| Option | venv, Verknuepfung, Manifest, `__pycache__` | Nutzerdateien in `data/` | `shows/` im Programmordner | App-Datenordner | eigene Shows im App-Datenordner |
|---|---|---|---|---|---|
| *(keine)* | je Rueckfrage | Rueckfrage | Rueckfrage (Vorgabe: Nein) | bleibt | bleiben |
| `--yes` | ja | ja | bleibt | bleibt | bleiben |
| `--purge` | je Rueckfrage | Rueckfrage | Rueckfrage (Vorgabe: Nein) | Sicherheitsfrage (Vorgabe: Nein) | wie App-Datenordner |
| `--purge --yes` | ja | ja | bleibt | **ja, ohne Rueckfrage** | **ja** |
| `--purge --keep-shows` | wie `--purge` | wie `--purge` | bleibt | wie `--purge`, ausser `shows/` | bleiben |
| `--keep-shows` | unveraendert | unveraendert | bleibt | unveraendert | bleiben |
| `--keep-appdata` | venv/`__pycache__` unveraendert; Manifest bleibt | unveraendert | unveraendert | bleibt, auch mit `--purge` | bleiben |
| `--keep-venv` | venv und `__pycache__` bleiben | unveraendert | unveraendert | unveraendert | unveraendert |
| `--dry-run` | nichts - listet nur auf | nichts | nichts | nichts | nichts |

- `data/controller_library` (mitgelieferte Controller-Vorlagen) gehoert zum
  Programm und bleibt immer stehen.
- Eine Nutzerdatei in `data/` (z. B. `current_show.db`), von der es im
  App-Datenordner noch keine Kopie gibt, bleibt ebenfalls immer stehen - das
  ist der Fall, wenn LightOS seit dem Update auf den App-Datenordner nie
  gestartet wurde. Sie ist dann der einzige Stand; der Lauf nennt sie.
  Als Kopie zaehlt nur ein Stand mit Inhalt: eine im App-Datenordner frisch
  und leer angelegte Datei (Show-DB ohne Patch, `[]`, `{}`) oder eine
  unlesbare schuetzt den Stand in `data/` genauso. Dasselbe gilt, wenn im
  App-Datenordner ein ANDERER Stand liegt, ueber den LightOS fuer diesen
  Programmordner noch nie entschieden hat (etwa von einer zweiten
  Installation): der naechste Start wuerde die Uebernahme anbieten.
- Die Desktop-Verknuepfung `LightOS.lnk` wird nur entfernt, wenn das
  Installations-Manifest sie nennt oder ihr Ziel in diesem Programmordner
  liegt. Die Verknuepfung einer zweiten Installation bleibt - auch wenn das
  Manifest den Pfad nennt, die Datei aber inzwischen nachweislich in einen
  anderen Programmordner zeigt.
- Gross-/Kleinschreibung spielt beim Schutz keine Rolle: ein von Hand angelegtes
  `Shows` im App-Datenordner bleibt mit `--keep-shows` genauso stehen.
- `--purge --keep-shows` laesst die Shows an ihrem Ort
  (`<App-Datenordner>/shows`) liegen und loescht nur den Rest - es wird nichts
  umkopiert.
- `--dry-run` laesst sich mit jeder Option kombinieren und nennt genau die
  Pfade, die der echte Lauf entfernen wuerde (`WUERDE LOESCHEN: ...`).
- Im Programmordner liegende `shows/` loescht nur der interaktive Lauf nach
  ausdruecklichem Ja.

## ARM64-Kompatibilitaet (Snapdragon-Geraete)

Gilt nur fuer **natives** ARM64-Python - das ist nicht unterstuetzt (instabil,
kein 3D) - x64-Python nehmen (siehe oben); damit gibt es diese Einschraenkungen
nicht.

| Paket | ARM64 Status |
|---|---|
| PySide6 | ARM64-Wheel vorhanden - Abstuerze ungeklaert (XPLAT-51) |
| PySide6-Addons | ARM64-Wheel **ohne QtWebEngine** - kein 3D-Visualizer |
| numpy | ARM64-Wheel vorhanden - Abstuerze ungeklaert (XPLAT-51) |
| soundcard | OK (pure-Python) |
| flask-socketio | OK (pure-Python) |
| Flask | OK (pure-Python) |
| python-osc | OK (pure-Python) |
| pyserial | OK (pure-Python) |
| SQLAlchemy | OK (pure-Python) |
| av (PyAV, Video auf der Matrix) | ARM64-Wheel vorhanden (18.1.1, win_arm64) |
| **python-rtmidi** | optional, Build noetig (MSVC Build Tools) |

Stand: 2026-05-25 (PyPI Latest Stable), QtWebEngine-Befund 2026-10 (XPLAT-45)

## Linux (x86_64)

**Linux ist eine vollwertig unterstuetzte Plattform** — LightOS wird darauf
taeglich entwickelt und die komplette Testsuite laeuft dort gruen. Der Source ist
plattformneutral (keine `sys.platform`-Verzweigung im Kern) — es fehlen auf Linux
nur ein paar **Systempakete** und eine **Audio-Monitor-Quelle**, sonst schlaegt
`pip install` fehl oder einzelne Funktionen bleiben still.

> Die GitHub-CI faehrt die Suite auf Linux (`ubuntu-latest`) und Windows
> (`windows-latest`, dazu `windows-11-arm`). Was Windows (noch) voraus hat:
> das ARM64-Geraet ist das schaerfere Pruefgeraet fuer Qt-Teardown-Races.
> Umgekehrt ist auf Linux `python-rtmidi` echt installiert — dort laeuft also ein
> **anderer MIDI-Codepfad** als der WinMM-Fallback auf ARM-Windows.

### 1) Systempakete (Debian/Ubuntu — analog fuer andere Distros)

```bash
sudo apt-get update
sudo apt-get install -y \
    python3 python3-venv python3-pip \
    build-essential libasound2-dev \
    libpulse0 libxcb-cursor0 \
    fonts-noto fonts-dejavu
```

Wozu die Pakete:
- `build-essential` + `libasound2-dev` → `python-rtmidi` (MIDI, C-Extension)
- `libpulse0` → `soundcard`-Loopback (BPM aus Audio)
- `libxcb-cursor0` → Qt 6 braucht es fuer das X11-Plugin `xcb`; fehlt es, bricht der Start mit
  „Could not load the Qt platform plugin "xcb"“ ab
- `fonts-noto` + `fonts-dejavu` → saubere UI-Fonts (s. Font-Hinweis unten)

- **`build-essential` + `libasound2-dev` sind fuer MIDI Pflicht.** `python-rtmidi` ist
  eine C-Extension; fehlt ein manylinux-Wheel, wird es aus dem Quellcode gebaut und
  braucht dann Compiler + ALSA-Header. **Ohne `python-rtmidi` gibt es auf Linux GAR
  KEIN MIDI** — der WinMM-Fallback existiert nur auf Windows. `requirements.txt` fuehrt
  `python-rtmidi` weiterhin als optionales Paket.
- **`libpulse0` (PulseAudio/PipeWire) fuer Loopback-BPM.** Die Beat-Erkennung aus dem
  Loopback (`soundcard`) nutzt WASAPI-Semantik (Windows). Auf Linux braucht sie eine
  **PulseAudio-Monitor-Quelle** (z. B. `Monitor of <Ausgabegeraet>`); fehlt sie, bleibt
  die Loopback-BPM stumm (degradiert weich, kein Absturz). Mikrofon-/Line-In-Beat geht
  unabhaengig davon.

### 2) Installieren

```bash
python3 -m venv venv
venv/bin/python -m pip install --upgrade pip
venv/bin/python -m pip install -r requirements.txt
venv/bin/python main.py
```

`install.py` funktioniert grundsaetzlich auch unter Linux (venv + Pakete), erstellt
aber Windows-spezifische Desktop-Verknuepfungen — auf Linux ist der manuelle venv-Weg
oben der verlaessliche.

### 2b) .deb-Paket (Vorabversion, Mint/Ubuntu/Debian x64)

Fuer Linux Mint, Ubuntu und Debian (x86_64) entsteht im Aufbau ein **.deb-Paket**
`lightos_<Version>_amd64.deb`, das LightOS samt eigener Python-Laufzeit, Qt und
3D-Visualizer installiert — ohne venv und ohne die Systempakete aus Schritt 1.

- **Noch kein Release.** Das Paket baut der GitHub-Workflow
  [„Linux-Paket“](.github/workflows/linux-paket.yml) (von Hand oder bei einem
  Versions-Tag); es liegt nur als **Artefakt** an einem Workflow-Lauf (30 Tage). Ein
  Test auf einem frischen Mint steht noch aus.
- **Installieren:** `sudo apt install ./lightos_<Version>_amd64.deb` (oder Doppelklick
  im Dateimanager). Danach steht **LightOS** im Startmenue, auf der Kommandozeile
  heisst der Befehl `lightos`.
- **Was das Paket ablegt:** das Programm unter `/opt/lightos`, den Starter
  `/usr/bin/lightos`, den Startmenue-Eintrag mit Symbol, die udev-Regel fuer
  uDMX-Adapter (`/usr/lib/udev/rules.d/60-lightos-udmx.rules`, wird beim Installieren
  neu geladen) und die Lizenztexte unter `/usr/share/doc/lightos`.
- **Einmalig von Hand:** Benutzerkonten aendert das Paket nicht. Fuer Interfaces mit
  seriellem Port (Enttec/FTDI) die Gruppe `dialout`, fuer uDMX `plugdev`:
  `sudo usermod -aG dialout,plugdev "$USER"`, danach ab- und wieder anmelden.
- **Entfernen:** `sudo apt remove lightos`. Shows und Einstellungen in
  `~/.local/share/LightOS` bleiben erhalten.

Selbst bauen (Linux x64, im Repo mit installierten `requirements.txt` und
`pyinstaller`): `python packaging/demo_shows.py`, `python packaging/windows/build_info.py`,
`python -m PyInstaller --noconfirm --clean packaging/linux/LightOS.spec`, dann
`python packaging/linux/baue_deb.py` → `dist/deb/`.

### 3) Plattform-Hinweise (bereits im Code beruecksichtigt)

| Thema | Verhalten auf Linux |
|---|---|
| **3D-Visualizer** (QtWebEngine) | Der Chromium-Renderprozess laeuft ohne setuid-`chrome-sandbox` (pip-PySide6, Container, root) sonst nicht → LightOS haengt auf Linux automatisch `--no-sandbox --disable-gpu-sandbox` an (XPLAT-01). Korrekt aufgesetzte Distros koennen die Sandbox behalten: `LIGHTOS_WEBENGINE_NO_SANDBOX=0`. |
| **Art-Net-Input** (Port 6454) | Setzt `SO_REUSEPORT` (XPLAT-03) → teilt sich den Port mit einer 2. Art-Net-App (z. B. QLC+); ohne das schluegen parallele Listener fehl. |
| **UI-Fonts** | Die hart gesetzten Windows-Fonts (Segoe UI/Consolas/…) werden auf Noto Sans/DejaVu (Sans + Mono) gemappt (XPLAT-05). `fonts-noto`/`fonts-dejavu` installieren, damit enge Labels/Ziffern nicht clippen. |
| **App-Datenordner** | XDG-konform unter `$XDG_DATA_HOME/LightOS` bzw. `~/.local/share/LightOS` (XPLAT-04). Aufgeloest wird das an EINER Stelle: `src/core/paths.py:app_data_dir()` — kein Modul baut den Pfad selbst (XPLAT-10, per Test abgesichert). Wer von einer aelteren Version kommt, findet ein Rest-`~/LightOS/` mit alter `crash.log`; es wird nicht automatisch migriert. **Seit XPLAT-44** liegen dort auch Show-DB, Universen, MIDI-Zuordnungen, Kanalgruppen und -Modifier (vorher `data/` ab Arbeitsverzeichnis); vorhandene `data/`-Dateien werden beim ersten Start einmalig KOPIERT, der alte `data/`-Ordner bleibt unveraendert liegen (Details: `docs/CONFIG_REFERENCE.md`). |
| **Headless/QtWebEngine im Test** | `QT_QPA_PLATFORM=offscreen` setzen (die Test-/Capture-Tools tun das bereits). |

### 4) Bekannte Grenzen

- Kein MIDI ohne `python-rtmidi` (s. o.); Enttec/FTDI und Art-Net/sACN/OSC funktionieren.
- Loopback-BPM braucht eine Pulse/PipeWire-Monitor-Quelle.
- Der Windows-/ARM64-Installer-Komfort (Desktop-Shortcut, VS Build Tools) ist Windows-spezifisch.

## Externe Treiber

LightOS selbst installiert keine Treiber. Falls Hardware nicht erkannt wird:

Welche Interfaces LightOS kennt und welchen Treiber jedes braucht, steht in
[Unterstützte DMX-Interfaces](docs/anleitung_ausgabe_einrichten/INTERFACES.md). Der
Assistent **Ausgabe → Interface einrichten…** zeigt dasselbe für die Geräte, die gerade
angeschlossen sind.

### Enttec DMX USB Pro
- Treiber kommt mit Windows (FTDI). Sollte automatisch funktionieren.
- Falls nicht: https://ftdichip.com/drivers/vcp-drivers/ (Windows VCP Driver)

### uDMX-Adapter (USB)

Gemeint sind Adapter ohne COM-Port, die direkt ueber USB angesprochen werden: der
*Anyma uDMX* samt Nachbauten (USB-Kennung `16c0:05dc`) und der *CYL-6602 „USB-DMX512“*
(meldet sich als „Sun-light USBDMX512“, Kennung `2008:1066`). In LightOS ist das die
Ausgabe-Art **uDMX (USB)**. Drei Dinge sind noetig; die Treiber-Zuweisung (Windows)
und das Zugriffsrecht (Linux) richtet LightOS nicht selbst ein (kein sudo, keine
Treiber-Installation):

**1. Das Zusatzpaket `pyusb`** (im Windows-Installationspaket enthalten, sonst
optional — ohne es fehlt nur diese Ausgabe-Art):

```bash
# Linux
./venv/bin/python -m pip install pyusb
sudo apt-get install libusb-1.0-0        # meist schon vorhanden
```

```powershell
# Windows: libusb-package bringt die libusb-DLL mit
venv\Scripts\python -m pip install pyusb libusb-package
```

Ob beides gefunden wird, zeigt der Selbsttest (Zeile `optional uDMX: …`) und das
Diagnosepaket (Abschnitt „uDMX (USB)“).

**Windows-Installationspaket (x64):** das LightOS aus `LightOS-Setup.exe` bringt
`pyusb` und die Bibliothek libusb **mit** — dort ist fuer diesen Punkt nichts zu tun.
uDMX laeuft nach der Installation, sobald dem Adapter der Windows-Treiber zugewiesen
ist (Punkt 3). Beides sind Bibliotheken, keine Treiber; ihre Lizenzen stehen in
`THIRD_PARTY_NOTICES.md`, das Setup installiert die Datei mit.
- Installationspakete, die vor dem 12.10.2026 gebaut wurden, enthalten sie noch
  nicht. Der Reiter **uDMX (USB)** sagt das dann und raet zum Aktualisieren;
  nachinstallieren laesst sich in einem installierten LightOS nichts.
- Windows auf ARM64: fuer libusb gibt es dort kein fertiges Python-Paket; uDMX ist
  auf ARM64 nicht enthalten.
- LightOS aus dem Quelltext unter Windows x64: `pip install -r requirements.txt`
  installiert beides mit.

**2. Linux: Zugriffsrecht per udev-Regel.** Ohne sie darf nur root den Adapter
ansprechen; LightOS meldet dann „Kein Zugriffsrecht“. Das .deb-Paket (Vorabversion,
Abschnitt 2b) installiert die Regel selbst; sonst liegt die Regeldatei im Repo:

```bash
sudo cp packaging/linux/60-lightos-udmx.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
sudo usermod -aG plugdev "$USER"         # danach ab- und wieder anmelden
```

Danach den Adapter einmal neu einstecken. Die Regel gibt die beiden Kennungen fuer die
Gruppe `plugdev` und das gerade angemeldete Konto frei — die geteilte Kennung
`16c0:05dc` nur zusammen mit dem Produktnamen „uDMX“.

**3. Windows: WinUSB-Treiber zuweisen.** Windows hat fuer diese Adapter keinen eigenen
Treiber, und LightOS liefert und installiert keine Treiber. Dem Geraet muss einmalig
von Hand der allgemeine Treiber „WinUSB“ zugewiesen werden. Ob er fehlt, sagt LightOS
selbst: im Reiter **uDMX (USB)** steht nach **Adapter suchen** hinter dem Adapter
`— Treiber fehlt (WinUSB zuweisen)`, darunter stehen dieselben Schritte wie hier; das
Diagnosepaket nennt die Lage im Abschnitt „uDMX (USB)“.

1. Das Programm Zadig laden: https://zadig.akeo.ie — ein freies Programm eines anderen
   Anbieters.
2. Den Adapter einstecken und Zadig starten (Windows fragt nach Administratorrechten).
3. In Zadig im Menue „Options“ den Punkt „List All Devices“ einschalten und in der
   Liste den Adapter waehlen — zu erkennen an der USB ID `2008 1066` (CYL-6602) oder
   `16C0 05DC` (Anyma uDMX).
4. Als Treiber „WinUSB“ einstellen und auf „Install Driver“ (oder „Replace Driver“)
   klicken; das dauert bis zu einer Minute.
5. Zurueck in LightOS: im Reiter **uDMX (USB)** auf **Adapter suchen** und dann auf
   **Verbinden** klicken.

**Achtung:** in Zadig genau den Adapter waehlen. Zadig ersetzt den Treiber des
gewaehlten Geraets — eine Maus, eine Tastatur oder ein anderes Geraet funktioniert
danach nicht mehr, bis man es im Geraete-Manager von Windows deinstalliert (mit
„Treiber loeschen“) und neu einsteckt. Die Kennung `16C0 05DC` tragen auch andere
Bastelgeraete: nur zuweisen, wenn es sicher der uDMX-Adapter ist.

Hintergrund bei Microsoft:
https://learn.microsoft.com/windows-hardware/drivers/usbcon/winusb-installation

**Noch nicht am Geraet erprobt** — weder unter Windows x64 noch auf Windows-ARM. Wenn
es nicht gelingt: einen Art-Net-Node verwenden.

**Stand der Pruefung:** am Geraet CYL-6602 getestet: Kommunikation ja; Ausgang mit
angeschlossenem Geraet noch nicht bestaetigt; OUT2 ungeprueft.

### Akai APC mini mk2
- Standard-Class-Compliant (kein Extra-Treiber noetig in den meisten Faellen)
- Falls Windows das Geraet nicht als MIDI sieht:
  - **Akai APC mini mk2 Editor** von https://www.akaipro.com/apc-mini-mk2 (Downloads-Tab) installieren
  - Beim Anschliessen **Pad unten links gedrueckt halten** = Class-Compliant-Mode erzwingen
  - Anderes USB-Kabel/Port probieren

### Behringer X-Touch, Novation Launchpad, etc.
- Meist class compliant - sollten automatisch erkannt werden
- Spezial-Treiber bei jeweiligem Hersteller

## Verzeichnisstruktur (nach Install)

```
LightOS/
├── venv/                  (Virtual Environment, ~250 MB)
├── data/controller_library/ (mitgelieferte Controller-Vorlagen)
├── shows/                 (mitgelieferte Demo-Shows)
├── fixtures/custom/       (eigene Fixture-Profile)
├── install_manifest.json
└── src/, assets/, docs/   (Source, mitgeliefert)

App-Datenordner  (Windows %APPDATA%/LightOS · Linux ~/.local/share/LightOS ·
                  macOS ~/Library/Application Support/LightOS)
├── shows/                 (deine .lshow Dateien — Standardordner von Oeffnen/Speichern)
├── current_show.db        (Show-DB)
├── universes.json         (Ausgabe-Konfiguration)
├── midi_mappings.json     (globale MIDI-Zuordnungen)
├── channel_groups.json, channel_modifiers.json
├── auto_save.lshow        (alle 5 min)
├── recent.json
├── snapshots.json
├── input_profiles/        (MIDI-Profile)
├── stages/                (3D-Buehnen)
├── ui_prefs.json          (Einstellungen, u. a. Zugangsschluessel der Handy-Konsole)
├── lightos-lizenz.lic     (deine Lizenzdatei)
├── logs/, crash.log       (Sitzungs-Logs, Absturzprotokoll)
└── osc_zuordnungen.json, dmx_fernsteuerung.json
```

**Privat:** Shows, `current_show.db`, `universes.json`, `midi_mappings.json`,
`ui_prefs.json` (Zugangsschluessel), die Lizenzdatei und Diagnosepakete gehoeren
nie in ein oeffentliches Issue, einen PR oder Screenshot — siehe
[README → Datenschutz](README.md#datenschutz-was-privat-bleibt).

## Windows-Setup (LightOS-Setup.exe) — ohne Python

Seit XPLAT-47 gibt es ein echtes Windows-Setup: `LightOS-Setup.exe` installiert
LightOS samt eigenem Python, Qt und QtWebEngine. Beim Nutzer braucht es **kein
Python, kein venv und kein `install.py`**.

**Woher:** Das Setup baut der GitHub-Workflow **„Windows-Setup“**
(`.github/workflows/windows-setup.yml`) — von Hand gestartet (Actions → Windows-Setup →
*Run workflow*) oder automatisch bei einem Versions-Tag `v*`. Das Ergebnis liegt als
**Artefakt** `LightOS-Setup-<Version>` am Workflow-Lauf (zip mit der `LightOS-Setup.exe`,
30 Tage aufbewahrt). Veröffentlicht als Release wird es (noch) nicht.

**Was das Setup tut:**

- installiert nach `C:\Program Files\LightOS` (für alle Benutzer; im Dialog lässt
  sich „nur für mich“ wählen),
- legt eine Startmenü-Verknüpfung an, auf Wunsch auch eine auf dem Desktop,
- trägt einen Deinstaller ein (Einstellungen → Apps, oder Startmenü „LightOS
  deinstallieren“),
- legt die Lizenzen der mitgelieferten Bibliotheken bei: `THIRD_PARTY_NOTICES.md` und der
  Ordner `licenses\` neben `LightOS.exe` – darin die Lizenztexte und
  `BUNDLE-KOMPONENTEN.txt` mit Name, Version, Lizenz und Bezugsquelle jeder Bibliothek
  dieses Setups (Python, Qt/PySide6 unter LGPL, die Python-Pakete),
- bringt fünf **Demo-Shows** mit: **Datei → Demo-Show öffnen**. Eine Demo öffnet sich als
  neue, ungespeicherte Show; **Speichern** fragt nach einem Namen und legt deine Kopie in
  `%APPDATA%\LightOS\shows` an. Das Original im Programmordner bleibt unverändert.

**Deine Daten** (Shows, Show-DB, Geräte-Bibliothek, Snaps, Bühnen, Einstellungen)
liegen wie bei der Python-Installation in `%APPDATA%\LightOS` — der Programmordner
ist schreibgeschützt, LightOS schreibt dort nichts hin. Deinstallieren lässt die
Daten deshalb stehen; ein späteres Setup findet sie wieder.

**Firewall-Abfrage beim ersten Empfang:** Das Setup legt **keine** Firewall-Regel an.
Schaltest du in LightOS zum ersten Mal einen Eingang ein, der aus dem Netzwerk empfängt
(Art-Net-/sACN-Eingang, DMX-Fernsteuerung, Web-Remote), fragt Windows mit
„Windows-Sicherheitswarnung“, ob `LightOS.exe` Daten aus dem Netzwerk empfangen darf.
Beim DMX-Eingang kündigt LightOS das vorher an. Für ein Pult oder Handy im selben Netz: **Zulassen**
(privates Netzwerk); ohne Freigabe kommt nur an, was auf diesem Rechner gesendet wird.
Nachsehen und ändern: Windows-Sicherheit → Firewall- & Netzwerkschutz → „Zugriff von App
durch Firewall zulassen“ → `LightOS.exe`. Details:
[Ausgabe einrichten](docs/anleitung_ausgabe_einrichten/ANLEITUNG.md#dmx-empfangen-die-firewall-abfrage)
und [Netzwerk vorbereiten (Windows)](docs/anleitung_netzwerk_windows/ANLEITUNG.md).

**Windows auf ARM (Snapdragon):** Das Setup ist ein **x64-Paket**. Windows 11 auf ARM
führt es in der x64-Emulation aus — **inklusive 3D-Visualizer** (QtWebEngine gibt es
nur für x64, nicht in den nativen ARM64-Wheels, siehe XPLAT-45/46). Ein eigenes
ARM64-Setup gibt es nicht.

**Selbsttest ohne Fenster:** `"C:\Program Files\LightOS\LightOS.exe" --selbsttest bericht.txt`
prüft, ob alle Module (inkl. QtWebEngine) und mitgelieferten Dateien da sind, schreibt
den Bericht in die Datei und endet mit 0 (ok) bzw. 1. Funktioniert genauso im
Quellbetrieb: `python main.py --selbsttest`.

**Selbst bauen (Windows, x64-Python 3.12):**

```cmd
python -m pip install -r requirements.txt "pyinstaller>=6.10"
python packaging\demo_shows.py
python packaging\windows\build_info.py
python -m PyInstaller --noconfirm --clean packaging\windows\LightOS.spec
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=1.0.0 packaging\windows\LightOS.iss
```

Ergebnis: `dist\LightOS\` (onedir-Build) und `dist\setup\LightOS-Setup.exe`. Was
außer dem Code mitkommt, steht in `packaging/windows/bundle_inhalt.py` — nur
Dateien, die Git kennt, damit keine privaten Laufzeitdaten aus `data/`/`shows/` in
ein Setup geraten. Einzige Ausnahme sind die Demo-Shows: `packaging/demo_shows.py`
erzeugt sie aus den Generatoren nach `demo_shows/` (eigener Wegwerf-Datenordner, Show-Lint,
unter einer Minute); ohne diesen Schritt meldet der Selbsttest der gepackten exe sie als
fehlend. Im Quellbetrieb reicht derselbe Aufruf (`python packaging/demo_shows.py`), danach
steht **Datei → Demo-Show öffnen** auch dort bereit. `build_info.py` schreibt außerdem vorher `build_info.json` (Commit und
Datum des Builds) — sie kommt ins Bundle, damit ein Diagnosepaket aus dem Setup
den Stand nennt, aus dem es gebaut ist; fehlt sie, schlägt `--selbsttest` der
gepackten exe fehl.

## LightOS aktualisieren

Deine Daten (Shows, Show-DB, Geraete-Bibliothek, Einstellungen) liegen im
**App-Datenordner** (s. [Verzeichnisstruktur](#verzeichnisstruktur-nach-install))
und nicht im Programmordner — ein Update fasst sie nicht an. Vor einem groesseren
Sprung schadet eine Kopie dieses Ordners trotzdem nicht.

**Aus dem Quellcode (git):** LightOS beenden, dann im Programmordner

```bash
git pull
python install.py
```

`install.py` darf beliebig oft laufen: es zieht geaenderte Abhaengigkeiten aus
`requirements.txt` in das vorhandene `venv/` nach und laesst alles andere stehen
(Windows mit mehreren Pythons: `py -3.12 install.py`, Linux: `python3 install.py`).
Danach wie gewohnt starten. Wer die Tests faehrt, holt anschliessend
`requirements-dev.txt` nach (s. [Entwickeln und Tests](#entwickeln-und-tests)).

**Mit dem Windows-Setup:** LightOS beenden und das neue `LightOS-Setup.exe`
einfach **drueber installieren** — vorher deinstallieren ist nicht noetig. Das
Setup ersetzt nur den Programmordner; der App-Datenordner `%APPDATA%\LightOS`
bleibt, wie er ist.

**Nach dem Update:** Zeigt eine Anleitung einen Schalter, den du im Programm
nicht findest, laeuft meist noch die alte Instanz — LightOS ganz beenden und neu
starten.

## Fehler melden / Diagnosepaket

Wenn LightOS auf deinem Rechner etwas nicht tut (kein DMX, MIDI-Geraet stumm,
3D-Ansicht schwarz, Absturz …), reicht **eine Datei**, damit wir aus der Ferne
sehen, was im Hintergrund passiert ist:

1. LightOS nach dem Problem **nicht neu installieren**, nur ggf. neu starten.
2. **Hilfe → „Diagnosepaket speichern…“** — speichert `LightOS-Diagnose-<Datum>.zip`
   (Vorschlag: Desktop).
   Startet LightOS gar nicht mehr, geht es auch ohne Fenster:
   - Windows (Installer): in der Eingabeaufforderung `LightOS.exe --diagnose` im
     Installationsordner von LightOS aufrufen
   - aus dem Quellordner: `python main.py --diagnose` (bzw. `venv\Scripts\python main.py --diagnose`)
   - optional mit Ziel: `--diagnose D:\lightos-fehler.zip`
3. Die zip-Datei per E-Mail/Messenger schicken, dazu ein Satz, was du gemacht hast
   und was passiert ist (ungefaehre Uhrzeit hilft). **Nicht** an ein oeffentliches
   GitHub-Issue haengen: Logs und Datei-Namen erzaehlen etwas ueber dein Rig. Im
   Issue reicht „Diagnosepaket liegt bereit".

**Im Paket:** die Sitzungs-Logs (aktuelle + vorige Sitzungen), `crash.log`,
Systeminfo (LightOS-Version, Betriebssystem, Python/Qt, Bildschirme, GPU-Stufe,
DMX-Ausgaenge, MIDI-Geraete), eine Liste der Einstellungen (nur Zahlen/Schalter —
Texte, Pfade und Geheimnisse wie das Remote-Token nur als Platzhalter) und die
Datei-Namen im Datenordner. **Nicht im Paket:** Show-Dateien, Datenbanken,
Snaps, Buehnen. Dein Benutzername in Pfaden wird durch `~` bzw. `%USERNAME%`
ersetzt; die Seriennummer eines uDMX-Adapters wird gekuerzt (`16c0:05dc#…8isP`).

**`Windows fatal exception: code 0x8001010d` in `crash.log` ist kein Absturz.**
Windows meldet damit intern einen abgelehnten COM-Aufruf (typisch, wenn ein
Bildschirmleser oder ein Automatisierungs-Werkzeug mitliest); LightOS laeuft
weiter. Das Paket kennzeichnet solche bekannten Codes in der Kopie von
`crash.log` und in `LIESMICH.txt` mit „kein Absturz: COM-Hinweis …“. Alle
anderen „fatal“-Eintraege bleiben unveraendert.

**Wo die Logs liegen** (falls du sie lieber selbst anhaengst):

| System | Ordner |
|---|---|
| Windows (x64/ARM64) | `%APPDATA%\LightOS\logs\lightos.log` (+ `%APPDATA%\LightOS\crash.log`) |
| Linux | `~/.local/share/LightOS/logs/lightos.log` (bzw. `$XDG_DATA_HOME/LightOS/…`) |
| macOS | `~/Library/Application Support/LightOS/logs/lightos.log` |

`lightos.log` ist die laufende bzw. letzte Sitzung, `lightos.log.1` die davor
(bis `.5`); jede Datei ist auf 5 MB begrenzt. Jede Zeile traegt eine Uhrzeit,
`!` markiert Fehlerausgaben, `[still:…]` Fehler, die LightOS frueher
kommentarlos geschluckt hat, `[diagnose]` die erkannte Umgebung.

## Troubleshooting

| Problem | Loesung |
|---|---|
| `ModuleNotFoundError: PySide6` | venv nicht aktiv - `venv\Scripts\activate` oder direkt `venv\Scripts\python main.py` |
| `install.py` nimmt die falsche Python-Version | Mit dem Launcher waehlen: `py -0p` zeigt die installierten, `py -3.12 install.py` installiert mit 3.12 (s. Schnellstart) |
| Test-Gate meldet „0/… Segmente gruen", im Segment-Log `No module named pytest` | Test-Abhaengigkeiten fehlen: `venv\Scripts\python -m pip install -r requirements-dev.txt` (s. [Entwickeln und Tests](#entwickeln-und-tests)) |
| Installer meldet "Natives ARM64-Python ist nicht unterstuetzt (instabil, kein 3D)" | x64-Python installieren (`winget install Python.Python.3.12 --architecture x64`) und install.py damit mit `--neu-venv` erneut ausfuehren (siehe "Python auf Windows-ARM") |
| `python-rtmidi` Build-Fehler auf ARM64 | x64-Python nehmen (siehe oben) oder MSVC Build Tools installieren; MIDI geht auch ohne (WinMM-Weg) |
| "Visualizer nicht verfuegbar" | `PySide6` + `PySide6-Addons` erneut installieren (`python -m pip install --upgrade PySide6 PySide6-Addons`) |
| "Visualizer nicht verfuegbar" auf Windows-ARM | Natives ARM64-Python ist nicht unterstuetzt (instabil, kein 3D) - x64-Python nehmen (siehe "Python auf Windows-ARM") |
| LightOS stuerzt auf Windows-ARM beim Start ab (Access Violation) | Natives ARM64-Python ist nicht unterstuetzt (instabil, kein 3D) - x64-Python nehmen und install.py damit mit `--neu-venv` erneut ausfuehren (siehe "Python auf Windows-ARM") |
| Art-Net-/sACN-Eingang: „Seit 5 s ist nichts angekommen … Firewall“ | Windows: Windows-Sicherheit → Firewall- & Netzwerkschutz → „Zugriff von App durch Firewall zulassen“ → bei `LightOS.exe` (aus den Quellen: `python.exe`) „Privat“ anhaken. Linux: `sudo ufw status`. Oder im Reiter **DMX-Eingang** unter **Empfangen auf:** die richtige Karte wählen |
| Enttec nicht erkannt | `pip install pyserial` neu, FTDI-Treiber pruefen |
| uDMX-Adapter „Kein Zugriffsrecht“ / „pyusb fehlt“ / „laesst sich nicht oeffnen“ | siehe [uDMX-Adapter (USB)](#udmx-adapter-usb): udev-Regel (Linux), `pip install pyusb`, WinUSB-Treiber von Hand zuweisen (Windows; LightOS liefert und installiert keine Treiber) |
| APC mini mk2 in MIDI-View leer | Class-Compliant-Mode (Pad UL beim Anschluss halten), oder Akai APC Editor installieren |
| **Linux:** `pip install` bricht bei `python-rtmidi` ab | `sudo apt-get install build-essential libasound2-dev`, dann erneut installieren |
| **Linux:** kein MIDI trotz angeschlossenem Geraet | `python-rtmidi` fehlt (kein WinMM-Fallback auf Linux) → wie oben nachinstallieren |
| **Linux:** 3D-Visualizer bleibt schwarz | QtWebEngine-Sandbox — LightOS setzt automatisch `--no-sandbox`; falls doch: sicherstellen, dass `LIGHTOS_WEBENGINE_NO_SANDBOX` nicht auf `0` steht; ggf. `QT_QPA_PLATFORM` pruefen |
| **Linux:** Loopback-BPM reagiert nicht | PulseAudio/PipeWire-**Monitor-Quelle** als Audio-Eingang waehlen (`Monitor of …`); `libpulse0` installiert? |
| **Linux:** Labels/Ziffern abgeschnitten | `sudo apt-get install fonts-noto fonts-dejavu` (Font-Fallbacks) |
