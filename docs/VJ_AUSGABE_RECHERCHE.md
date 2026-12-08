# VJ-Ausgabe: Recherche und Messung (VJ-1a)

**Stand:** 06.12.2026 · gehoert zu VJ-1 (Bildschirme als Geraet) · Bauplan-Schritt 0

Dieses Dokument haelt fest, ueber welche Wege LightOS Bilder auf Bildschirme,
Beamer und LED-Waende bringen kann, was davon ohne schwere Abhaengigkeit geht
und ob der gewaehlte Weg (numpy-Bild im eigenen Thread, Anzeige mit QPainter)
schnell genug ist. Quellen stehen jeweils dabei; Haendler- und Forenquellen
sind als solche gekennzeichnet.

## Ergebnis in Kuerze

| Weg | VJ-1 | Begruendung |
|---|---|---|
| Zweiter Monitor/Beamer per HDMI (Vollbild-Fenster) | **ja** | nur Qt, laeuft auf Windows, Linux (X11) und macOS; Wayland mit Einschraenkung |
| LED-Wand ueber Video-Prozessor (NovaStar, Colorlight) | **ja, indirekt** | der Prozessor nimmt das HDMI-Signal des zweiten Ausgangs; LightOS braucht dafuer nichts Eigenes |
| NDI (Netzwerk-Video) | nein, VJ-2 | SDK lizenzpflichtig (Bedingungen), Windows-ARM64 nicht belegt, zusaetzliche Binaerdateien |
| Spout (Windows) / Syphon (macOS) | nein, VJ-2 | GPU-Textur-Austausch, braucht OpenGL/DirectX- bzw. Metal-Anbindung |
| Rendern per QRhi/Shader | nein, Plan B fuer VJ-2 | zwei Shader-Dialekte, qsb-Build, kein Software-Weg fuer Offscreen-Tests |

## 1. Monitor und Beamer am Rechner

* Qt zeigt ein Fenster auf einem bestimmten Bildschirm mit
  `QWidget.setScreen()` und dann `showFullScreen()`. Die verfuegbaren
  Bildschirme liefert `QGuiApplication.screens()`; jeder `QScreen` hat einen
  Anschlussnamen (`name()`, z. B. „HDMI-1“). Gespeichert wird nur dieser Name
  (keine Seriennummer, kein Hersteller).
  Quellen: <https://doc.qt.io/qt-6/qwidget.html#showFullScreen>,
  <https://doc.qt.io/qt-6/qscreen.html>,
  <https://doc.qt.io/qt-6/qguiapplication.html#screens>
* Ein Monitor kann zur Laufzeit verschwinden oder dazukommen
  (`QGuiApplication.screenRemoved/screenAdded`). Das Fenster wird dann
  ausgeblendet und springt nie auf den Bedienschirm.
  Quelle: <https://doc.qt.io/qt-6/qguiapplication.html#screenRemoved>
* **Wayland:** Ein Client darf Fenster nicht selbst positionieren; Vollbild
  auf einem bestimmten Ausgang ist eine Bitte an den Compositor
  (`xdg_toplevel.set_fullscreen(output)`), ob er ihr folgt, haengt vom
  Compositor ab. Unter X11 und Windows ist das Verhalten verlaesslich.
  Fuer Tests mit zwei Schirmen dient Xephyr bzw. echtes Geraet; offscreen
  gibt es nur einen `QScreen`.
  Quellen: <https://doc.qt.io/qt-6/wayland-and-qt.html>,
  <https://wayland.app/protocols/xdg-shell#xdg_toplevel:request:set_fullscreen>

## 2. LED-Waende ueber Video-Prozessoren

LED-Waende werden in der Praxis nicht pixelweise per DMX/Art-Net gespeist,
sondern ueber einen Sende-Prozessor, der ein normales Videosignal (HDMI, DVI,
DisplayPort) annimmt und auf die Empfangskarten der Kacheln verteilt. Fuer
LightOS heisst das: Der Prozessor ist ein „Monitor“ am zweiten Ausgang; Groesse
und Ausschnitt stellt man im Prozessor ein.

* **NovaStar MCTRL4K:** Eingaenge 1 x HDMI 2.0, 2 x Dual-Link-DVI,
  1 x DisplayPort 1.2; bis 3840 x 2160 bei 60 Hz; 16 Gigabit-Ethernet- und
  4 Glasfaser-Ausgaenge.
  Quellen (Datenblatt ueber Haendler): <https://www.fullcompass.com/common/files/62199-MCTRL4KSpecSheet.pdf>,
  <https://www.bhphotovideo.com/c/product/1865454-REG/novastar_mctrl4k_controller_sending_box.html/specs>,
  Hersteller: <https://www.novastar.tech/>
* **Colorlight X4s:** HDMI-1.4-Eingang (bis 1920 x 1200 bei 60 Hz) und DVI;
  4 Gigabit-Ausgaenge. Die Portzahlen unterscheiden sich je Haendler — vor
  einem Kauf das Hersteller-Handbuch pruefen.
  Quellen (Haendler/Handbuch): <https://www.yipinglink.com/colorlight-x4s-video-processor-full-color-led-display-controller-product/>,
  <https://manuals.online/colorlight/controllers/x4/user-manual/1g4t5>,
  Hersteller: <https://www.colorlightinc.com/>

## 3. NDI (Netzwerk-Video)

* Das NDI-SDK ist lizenzfrei nutzbar, aber nur unter den SDK-Bedingungen:
  Header duerfen unter MIT in Open-Source-Projekte, die Weitergabe der
  Laufzeit-Bibliotheken verlangt die Einhaltung der Lizenz, „NDI“ im
  Produktnamen braucht eine Absprache.
  Quellen: <https://docs.ndi.video/all/developing-with-ndi/sdk/licensing>,
  <https://docs.ndi.video/all/developing-with-ndi/sdk/software-distribution>
* **ARM64:** Auf ARM braucht die NDI-Bibliothek NEON; eine native
  Windows-ARM64-Ausgabe des SDK ist in der Doku nicht ausdruecklich genannt
  (offen, auf dem Windows-ARM-Rechner pruefen).
  Quellen: <https://docs.ndi.video/all/developing-with-ndi/sdk/platform-considerations>,
  <https://docs.ndi.video/all/developing-with-ndi/sdk/cpu-requirements>
* **Python:** `cyndilib` (Cython, MIT) kapselt das SDK; unter Windows muss das
  SDK vorher installiert sein.
  Quellen: <https://github.com/nocarryr/cyndilib>,
  <https://cyndilib.readthedocs.io/en/latest/libndi_licenses.html>
* Entscheidung: NDI als Folgepunkt in VJ-2, optional (wie PyAV), nie Pflicht.

## 4. Spout und Syphon

* **Spout** (Windows) teilt GPU-Texturen zwischen Programmen (DirectX/OpenGL),
  Quelltext unter BSD-Lizenz. Quellen: <https://spout.zeal.co/>,
  <https://github.com/leadedge/Spout2>
* **Syphon** (macOS) tut dasselbe ueber OpenGL/Metal.
  Quellen: <https://syphon.github.io/>, <https://github.com/Syphon/Syphon-Framework>
* Beide setzen eine GPU-Textur voraus; der numpy-Weg muesste das Bild erst
  hochladen. Deshalb VJ-2, zusammen mit einem moeglichen GPU-Renderer.

## 5. QPainter gegen QRhi

* **QPainter** (Rasterweg): `drawImage` eines `QImage` aus dem numpy-Puffer,
  auf die Monitorgroesse skaliert. Kein GPU-Risiko, laeuft offscreen in den
  Tests, gleich auf Windows ARM64. Quelle: <https://doc.qt.io/qt-6/qpainter.html>
* **QRhi** (Vulkan/Metal/D3D/OpenGL hinter einer Schnittstelle) waere schneller
  fuer Vollbild-Shader, braucht aber vorkompilierte Shader (`qsb`) und hat nur
  eine eingeschraenkte API-Zusage. Quellen: <https://doc.qt.io/qt-6/qrhi.html>,
  <https://doc.qt.io/qt-6/qtshadertools-qsb.html>
* Entscheidung (Bauplan): VJ-1 rendert mit numpy (Deckel 960 x 540, 30 fps)
  und zeigt per QPainter; QRhi ist Plan B fuer VJ-2.

## 6. Shader und Effekt-Vorlagen: Lizenzen

* Shader von Shadertoy stehen, wenn der Autor nichts anderes angibt, nach
  verbreiteter Lesart unter **CC BY-NC-SA 3.0** (nicht kommerziell, gleiche
  Lizenz). Das passt nicht zu LightOS. Die Nutzungsbedingungen selbst waren
  bei der Recherche nicht abrufbar — im Zweifel nichts uebernehmen.
  Quellen: <https://www.shadertoy.com/terms>,
  <https://creativecommons.org/licenses/by-nc-sa/3.0/>
* Daher gilt: **alle Inhalte sind eigene Formeln** (Tunnel, Ringe, Partikel,
  Spektrum, Verlauf) bzw. die vorhandenen Matrix-Algorithmen; kein kopierter
  Shader-Code.

## 7. Messung (Linux)

Gemessen mit `tools/vj_messung.py` (numpy 2.5.1, PySide6 6.11.1,
Intel Core i3-8100T, 4 Kerne, X11, `QT_QPA_PLATFORM=offscreen`). Waehrend der
Messung lief parallel ein Testlauf — die Werte sind eher zu hoch.

    QT_QPA_PLATFORM=offscreen ./venv/bin/python tools/vj_messung.py --dauer 4 --bilder 40 --anzeigen

**Renderzeit je Bild** (ein Inhalt ueber die ganze Flaeche; „2x2“ = vier
Inhalte je ein Viertel):

| Inhalt | Groesse | Median ms | p95 ms |
|---|---|---|---|
| Tunnel | 640x360 | 7,0 | 8,6 |
| Ringe | 640x360 | 3,9 | 4,2 |
| Partikel | 640x360 | 6,5 | 8,0 |
| Spektrum | 640x360 | 7,5 | 14,3 |
| Verlauf | 640x360 | 4,3 | 4,5 |
| Matrix: Lauflicht (32x18, hochskaliert) | 640x360 | 4,1 | 4,3 |
| 2x2 (4 Inhalte) | 640x360 | 5,0 | 5,5 |
| Tunnel | 960x540 | 16,3 | 23,3 |
| Ringe | 960x540 | 8,6 | 9,2 |
| Spektrum | 960x540 | 12,8 | 19,1 |
| Matrix: Lauflicht | 960x540 | 8,4 | 8,7 |
| 2x2 (4 Inhalte) | 960x540 | 10,2 | 10,9 |

**44-Hz-Takt** (Schleife mit Schlaf bis zur Deadline wie der Ausgabe-Thread),
Verspaetung je Takt:

| Last | Median ms | p99 ms | max ms | Render-fps |
|---|---|---|---|---|
| ohne Renderer | 0,07 | 1,06 | 1,07 | – |
| Tunnel 640x360 mit 30 fps | 0,10 | 2,49 | 2,94 | 30,2 |
| Tunnel 960x540 mit 30 fps | 0,10 | 1,52 | 1,90 | 30,2 |

**Anzeige:** `drawImage` 640x360 im Fenster (offscreen): Median 0,35 ms.

**Bewertung:** Bei 640 x 360 bleibt jeder Inhalt unter 10 ms (Budget bei
30 fps: 33 ms), auch 960 x 540 passt. Der 44-Hz-Takt verspaetet sich mit
laufendem Renderer im Median nicht messbar, Ausreisser bleiben unter 3 ms
(ein DMX-Frame dauert 22,7 ms). Die Skalierung auf 1080p/4K beim echten
Vollbild ist offscreen nicht messbar — das folgt mit Xephyr bzw. am Geraet
(VJ-1e/VJ-1h).

**Compositor (VJ-1d, `src/core/vj/bild.py`):** 2x2 bei 640 x 360 mit Tunnel,
Ringe, Partikel und Verlauf, je Bereich Einfaerbung, Dimmer, Master und
Strobe-Gatter — Median 9,8 ms (p95 11,7 ms); mit Laufschrift in allen vier
Bereichen Median 11,8 ms (p95 13,8 ms). Gemessen unter Last (Load ~4 auf
4 Kernen); Budget bei 30 fps 33 ms. Den Unterschied zu den 5 ms oben machen
die vier verschiedenen Inhalte (Partikel und Tunnel sind die teuersten) und
die Einfaerbung je Bereich.

**Abnahme VJ-1h (07.12.2026): echter DMX-Takt mit offenem Bildschirm.**
Gemessen in der echten App (Hauptfenster, Show `tools/build_vj1_abnahme_show.py`
mit 2x2-Bildschirm, Xephyr unter X11, gleicher Rechner, Probelauf ohne
Geraete-Ausgabe): ein Tick-Rueckruf am laufenden 44-Hz-Ausgabe-Thread
(`OutputManager.add_tick_callback`, derselbe Takt, der rendert und sendet)
nimmt je Frame die Zeit; je Phase rund 10 s, rund 420 Frames. „Abw.“ =
Abstand zum Soll von 22,7 ms. Mit Bildschirm: Ausgabefenster 640 x 360 offen,
Renderer mit 30 fps, Szene bzw. Cue mit Tunnel, Text „Happy Birthday“
pulsierend, Ringe, Partikel, Verlauf.

| Phase | Frame-Abstand Median ms | p95 ms | max ms | Abw. Median ms | Abw. p99 ms |
|---|---|---|---|---|---|
| ohne Bildschirm-Fenster | 22,90 | 23,26 | 26,41 | 0,18 | 0,75 |
| mit Bildschirm (VJ Mix) | 22,88 | 23,57 | 24,77 | 0,19 | 1,87 |
| mit Bildschirm (Cues, Tap, BLACKOUT, Weiss) | 22,82 | 23,52 | 24,68 | 0,17 | 1,17 |
| nach dem Schliessen | 22,87 | 23,44 | 25,76 | 0,15 | 1,02 |

**Bewertung:** kein messbarer Jitter durch den offenen Bildschirm — Median
gleich, Ausreisser unter 2 ms im p99 und unter 4 ms im Maximum, in allen
Phasen in derselben Groesse wie ohne Fenster. Nicht gemessen: mit offenem
3D-Visualizer (in Xephyr gibt es kein WebGL, Software-WebGL stuerzt dort
ab, s. VIZ-115) und echtes Vollbild auf einem zweiten Monitor (nur mit
`LIGHTOS_ECHTE_AUSGABE=1` am Geraet).

### Messwerte

Vergleich je Rechner, alle Werte in ms als Median / p95 (Takt: Median / p99 /
max der Verspaetung). Gemessen im Probelauf (`QT_QPA_PLATFORM=offscreen`,
ohne `LIGHTOS_ECHTE_AUSGABE`).

| Rechner | Tunnel 640x360 | Tunnel 960x540 | 2x2 640x360 | 2x2 960x540 | Clip 3 Ebenen | 44-Hz-Takt ohne Renderer | 44-Hz-Takt mit Tunnel 960x540 | drawImage 640x360 |
|---|---|---|---|---|---|---|---|---|
| Linux x64 (A) | 7,0 / 8,6 | 16,3 / 23,3 | 5,0 / 5,5 | 10,2 / 10,9 | – | 0,07 / 1,06 / 1,07 | 0,10 / 1,52 / 1,90 | 0,35 |
| Windows ARM64 (B) | 6,2 / 7,7 | 14,9 / 15,9 | 5,0 / 5,9 | 11,9 / 13,9 | nicht gemessen | 0,5 / 5–25 / 7–32 | 0,4–0,5 / 4–15 / 4–40 | 0,23 |

**Windows ARM64 (B), 07.12.2026:** Snapdragon X Elite (X1E80100, 12 Kerne),
Windows 11, am Netz. Python 3.14.5 **x64 unter Emulation** (Prism; die venv
ist kein natives ARM64-Python), numpy 2.4.6, PySide6 6.11.1.

    QT_QPA_PLATFORM=offscreen venv/Scripts/python.exe tools/vj_messung.py --dauer 4 --bilder 40 --anzeigen

* **Render:** trotz Emulation etwa so schnell wie der Linux-Rechner; bei
  640 x 360 bleibt jeder Inhalt unter 8 ms (p95), bei 960 x 540 der teuerste
  (Tunnel) bei 15 ms Median. In einem von zwei Laeufen hatte „Ringe“ bei
  960 x 540 einen Ausreisser (p95 21,5 ms, max 34,9 ms), im zweiten nicht
  (p95 9,9 ms).
* **44-Hz-Takt:** der Median bleibt unter 0,6 ms, die Ausreisser streuen aber
  stark zwischen den Laeufen (vier Laeufe, 4 s und 10 s): p99 5–25 ms, max bis
  40 ms — **auch ohne Renderer**. Die Spitzen kommen also vom Schlaf-Takt des
  Systems, nicht vom Rendern; einzelne Takte koennen damit um mehr als einen
  DMX-Frame (22,7 ms) spaet kommen. Der Rechner war waehrenddessen nicht leer
  (andere Programme offen).
* **Clip mit 3 Ebenen:** nicht messbar — auf `main` gibt es weder ein
  Clip-Modell mit Ebenen noch eine Messung dafuer in `tools/vj_messung.py`.
  Nachholen, sobald das Clip-Modell (VJ-5) auf `main` ist.

**Offen fuer Windows:** Windows x64 (Rechner D), ein Lauf mit nativem
ARM64-Python, und ein Lauf mit Vollbild auf einem zweiten Monitor
(`LIGHTOS_ECHTE_AUSGABE=1 ... --anzeigen --vollbild`).

### VJ-12: eigener Ausgabeprozess je Bildschirm

**Linux x64 (A), 08.12.2026**, Probelauf offscreen, 44-Hz-Schleife wie der
Ausgabe-Thread (Deadline-Schlaf), je Phase 10 s, Tunnel 640 x 360 mit
30 fps je Bildschirm. Der Rechner war nicht leer (ein zweiter Agent baute
parallel, Load ~2,8 auf 4 Kernen). Werte: Verspaetung je Takt, Median / p99 /
max in ms, zwei Laeufe.

    QT_QPA_PLATFORM=offscreen ./venv/bin/python tools/vj_messung.py --nur prozess --prozesse 1,3 --dauer 10

| Last | Lauf 1 | Lauf 2 |
|---|---|---|
| ohne Renderer | 0,10 / 0,27 / 2,83 | 0,09 / 1,80 / 4,35 |
| Thread-Weg, 1 Bildschirm | 0,10 / 2,52 / 4,19 | 0,10 / 2,98 / 22,98 |
| Prozess-Weg, 1 Bildschirm | 0,09 / 2,60 / 5,05 | 0,09 / 2,99 / 11,00 |
| Thread-Weg, 3 Bildschirme | 0,10 / 5,38 / 6,49 | 0,10 / 5,37 / 6,85 |
| Prozess-Weg, 3 Bildschirme | 0,08 / 3,78 / 4,88 | 0,07 / 3,04 / 4,03 |

**Bewertung:** Der Median bleibt in allen Faellen bei 0,1 ms. Mit 3
Bildschirmen ist der Prozess-Weg ruhiger als der Thread-Weg (p99 3–4 ms
statt 5,4 ms), weil im Hauptprozess nur noch kleine Pakete gebaut werden und
das Rechnen nicht mehr um den GIL kaempft. Die einzelnen Spitzen bis 23 ms
(Thread-Weg) bzw. 11 ms (Prozess-Weg) bei 1 Bildschirm kommen in je einem
von zwei Laeufen vor, auch „ohne Renderer“ gibt es 4 ms — Last des anderen
Agenten. Alle Bildschirme rendern in beiden Wegen volle 30 fps.

**Ausfall:** Prozess abgeschossen (`SIGKILL`) -> Neustart, Bild nach rund
0,4 s zurueck (Start eines Kindes 0,3 s); haengender Prozess (`SIGSTOP`) ->
nach `HERZSCHLAG_S` = 0,6 s erkannt und neu gestartet. Der 44-Hz-Takt laeuft
dabei ohne Luecke weiter (Test: keine Verspaetung > 2 Frames).
`tests/test_vj12_ausgabeprozess.py`.

**Offen:** Windows-Messung (B/D) mit demselben Befehl
(`venv/Scripts/python.exe`); unter Windows ist `perf_counter` die
gemeinsame Uhr fuer den Beat-Anker — der Drift-Test laeuft dort mit
simulierter Uhr, eine Messung gegen die echte Uhr fehlt. Echtes Vollbild im
Kindprozess an einem zweiten Monitor bzw. Beamer
(`LIGHTOS_ECHTE_AUSGABE=1` am Geraet) ist noch nicht geprueft.

## Werkzeug und Sicherheitsregel

`tools/vj_messung.py` liest und schreibt keine App-Daten und oeffnet keine
DMX-Ausgabe. **Vollbild nur mit `LIGHTOS_ECHTE_AUSGABE=1`** und `--vollbild`;
sonst ein normales Fenster mit „PROBELAUF“ im Titel. Test:
`tests/test_vj1_messwerkzeug.py`.
