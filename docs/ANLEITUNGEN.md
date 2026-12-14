# LightOS — Anleitungen

Deutsche Schritt-für-Schritt-Anleitungen mit Bildern, nach Themen sortiert. Wer neu ist,
fängt bei **[Einstieg](#einstieg)** an und arbeitet die ersten vier Anleitungen der Reihe
nach durch. **Installiert** wird LightOS laut [INSTALL.md](../INSTALL.md) — auf Windows auch
über das Setup `LightOS-Setup.exe` (Vorabversion, siehe [README](../README.md#installation-und-start)),
auf Mint/Ubuntu/Debian über das .deb-Paket (Vorabversion, siehe [INSTALL.md](../INSTALL.md#2b-deb-paket-vorabversion-mintubuntudebian-x64)).

**Zur Show jeder Anleitung** steht in der Zeile darunter, woher du sie bekommst:

- **Generator** — ein Skript baut die Beispiel-Show nach `shows/`, danach
  **Datei → Öffnen...**:
  `venv/bin/python tools/<generator>.py` (Linux) bzw.
  `venv\Scripts\python tools\<generator>.py` (Windows).
- **Demo-Show** — die Show ist im Windows-Setup dabei: **Datei → Demo-Show öffnen**. Das gilt
  für `Showcase_Club_Nacht`, `Showcase_Theater_Event`, `Buehnen_Show_2026`, `Mega_Arena_2026`
  und den Laser- und Gobo-Test. Sie öffnet sich als neue, ungespeicherte Show; **Speichern**
  legt deine eigene Kopie an. Aus dem Quellcode baut `python packaging/demo_shows.py` alle
  fünf auf einmal; der einzelne Generator geht weiterhin.
- **Doku-Demo** — die kleine Show, die die Bilder dieser Anleitungen zeigt (acht PAR, zwei
  Wash, zwei Spot, eine LED-Leiste, Farb-Szenen, Lauflicht, Regenbogen, Kreis, eine Cue-Liste,
  eine VC-Bank). Aus dem Quellcode:
  `venv/bin/python tools/anleitungsbilder.py --demo-show Doku_Demo.lshow` (Linux) bzw.
  `venv\Scripts\python tools\anleitungsbilder.py --demo-show Doku_Demo.lshow` (Windows),
  danach **Datei → Öffnen...**.
- **Keine Show nötig** — die Anleitung beginnt mit einer leeren oder deiner eigenen Show.
- **Beispiel-Show nicht im Repo** — die Bilder stammen aus einer privaten Show. Die Schritte
  gelten trotzdem für jedes Rig; Namen von Tasten und Gruppen weichen dann ab.

Die neuen Anleitungen (Erste Schritte, Ausgabe, Programmer-Grundlagen, Szenen & Cues,
Geräte-Bibliothek, 3D-Bühne, Große Bühnen-Show, Virtual Console, Gruppen und Matrizen,
Musik-Sync) zeigen
die aktuelle Oberfläche; ihre Bilder entstehen aus dem Code ([so geht das](ANLEITUNGSBILDER.md)).
Die [Schritt-für-Schritt-Reihe mit GIF](#schritt-für-schritt-mit-gif) zeigt ebenfalls die
Oberfläche vom November 2026. Ältere Anleitungen zeigen teils eine frühere Oberfläche — etwa „Live View“ statt **Bühne** in
der Sektionsleiste. Die Abläufe gelten weiter.

**Am Touchscreen oder vom Handy?** Die Bedienung am Finger (Start mit `--touch`, Gesten unter
**Ansicht → Touch-Gesten…**) fasst die [README](../README.md#touchscreen-und-handy) zusammen;
fürs Handy gibt es die Anleitung [Web-Remote — das Handy als Konsole](anleitung_web_remote/ANLEITUNG.md).
**Datenschutz:** eigene Shows, Diagnosepakete und den Handy-Schlüssel nie in ein öffentliches
Issue stellen ([README → Datenschutz](../README.md#datenschutz-was-privat-bleibt)).

---

## Einstieg

| Anleitung | Worum geht's | Show |
|---|---|---|
| [Erste Schritte](anleitung_erste_schritte/ANLEITUNG.md) · [English](anleitung_erste_schritte/ANLEITUNG.en.md) | Hauptfenster und die acht Sektionen, neue Show anlegen, ein Gerät patchen, erster Wert im Programmer, speichern und öffnen. | Keine Show nötig |
| [Ausgabe einrichten: ENTTEC, uDMX, Art-Net, sACN](anleitung_ausgabe_einrichten/ANLEITUNG.md) · [English](anleitung_ausgabe_einrichten/ANLEITUNG.en.md) | Dialog **Ausgabe → Konfigurieren...**: ENTTEC USB Pro, uDMX, Art-Net, sACN, Assistent „Interface einrichten…“ mit Testsignal, Universen verwalten, Kontrolle im Output- und DMX-Monitor, Warnungen verstehen. | Keine Show nötig |
| [Unterstützte DMX-Interfaces](anleitung_ausgabe_einrichten/INTERFACES.md) | Kompatibilitätsliste: welche USB- und Netzwerk-Interfaces LightOS kennt, Treiber-Links, Zugriffsrechte unter Linux, Ethernet→DMX per LAN-Kabel direkt am PC, Testsignal. | Keine Show nötig |
| [Programmer-Grundlagen](anleitung_programmer_grundlagen/ANLEITUNG.md) · [English](anleitung_programmer_grundlagen/ANLEITUNG.en.md) | Geräte und Gruppen wählen, Reiter Intensity/Color/Position/Paletten, Hervorheben/Abdunkeln, Farb-, Positions- und Fächer-Werkzeug, Löschen und Rückgängig. | Übungs-Rig aus Generic-Profilen, Tabelle zum Nachbauen in der Anleitung |
| [Szenen, Snaps & Cue-Listen](anleitung_szenen_cues/ANLEITUNG.md) · [English](anleitung_szenen_cues/ANLEITUNG.en.md) | Programmer-Stand als Snap, Snapshot oder Szene speichern und abrufen, Preset-Browser, Cue-Liste aufnehmen, auf einen Executor legen, mit GO abfahren und aus der Virtual Console auslösen. | Eigene Show mit Geräten und Gruppen; die Bilder zeigen das Übungs-Rig der Programmer-Grundlagen |
| [Komplettshow von Grund auf](anleitung_komplettshow_2026/ANLEITUNGEN.md) | Acht Kapitel von der neuen Show über Geräte, 3D-Positionen, Gruppen, Farbe, Matrix, Bewegung bis zur Virtual Console. | Die Anleitung baut die Show selbst auf; die fertige Show liegt nicht im Repo |
| [Lichtshow-Tutorial: Matrix, Chase, Moving-Head-EFX, VC](tutorial_matrix/TUTORIAL_LICHTSHOW.md) | Ein kompletter Durchlauf mit vielen Bildern und GIFs. | Generator `build_tutorial_matrix_show.py` → `Tutorial_Matrix.lshow` |

## Schritt für Schritt mit GIF

Kurze Anleitungen aus einem Klicktest in der echten App (Stand November 2026): je Ablauf ein GIF
für den Überblick und ein Bild je Schritt mit roter Markierung. Sie eignen sich auch als
Drehbuch für eigene Erklärvideos. Die Bilder sind im Probelauf entstanden (es geht kein DMX
hinaus); vertiefende Anleitungen zum selben Thema sind in jeder Anleitung verlinkt.

| Anleitung | Worum geht's | Show |
|---|---|---|
| [Patch und Gerätebibliothek](anleitung_patch_bibliothek_schritte/ANLEITUNG.md) | Gerät suchen und patchen, Adresskonflikte finden und lösen, LED-Matrix mit dem Assistenten anlegen und nachträglich ändern (3 Anleitungen). | Keine Show nötig |
| [Gruppen](anleitung_gruppen_schritte/ANLEITUNG.md) | Gruppe aus der Auswahl auf der Bühne, Mehrkopf-Gerät als Block aufteilen, Gruppe in Gruppe (einsetzen, drehen, aufteilen), Auto-Kopf-Gruppe nach Montage-Drehung (4 Anleitungen). | Eigene Show mit Geräten |
| [Matrix-Effekte](anleitung_matrix_effekte_schritte/ANLEITUNG.md) | Matrix-Effekt für eine Gruppe anlegen, Bild oder GIF auf die Matrix legen, Meldungen unter „Medium“ verstehen (3 Anleitungen). | Generator `build_hochzeit_komplett.py` → `Hochzeit_Komplett_2026.lshow` |
| [2D-Bühne und LED-Matrizen](anleitung_buehne_2d_schritte/ANLEITUNG.md) | 2D-Bühne bedienen (Zoom, Auswahl, Verschieben, Einpassen), LED-Matrix als Vorhang oder Ring, Ansicht anpassen (3 Anleitungen). | Eigene Show mit Geräten |
| [Show-Dateien, Auto-Save, Rückgängig](anleitung_show_dateien_schritte/ANLEITUNG.md) | Speichern unter, Auto-Save und Wiederherstellen, Rückgängig über mehrere Bereiche, fehlende oder kaputte Datei (4 Anleitungen). | Generator `build_hochzeit_komplett.py` |
| [Programmer, Paletten, Befehlszeile](anleitung_programmer_schritte/ANLEITUNG.md) | Farbe und Helligkeit setzen, Farbpalette aufzeichnen und abrufen, Befehlszeile und Clear-Menü (3 Anleitungen). | Eigene Show mit Geräten |
| [Virtual Console: Pixelraster, Bank lösen, Pop-up](anleitung_vc_schritte/ANLEITUNG.md) | Pixelraster anlegen und an Lampen binden, darauf malen, Bank als eigenes Fenster, Pop-up-Feld mit eigener Taste (3 Anleitungen). | Generator `build_hochzeit_komplett.py` |
| [Cuelisten, Playback, Executoren](anleitung_playback_schritte/ANLEITUNG.md) | Cueliste anlegen und Cues aufnehmen, Fade-Zeiten, GO/BACK/STOP, Executor-Leiste, Seiten und Cueliste in der VC (3 Anleitungen). | Generator `build_hochzeit_komplett.py` |
| [Universen, WLED und Matrix verteilen](anleitung_ausgabe_schritte/ANLEITUNG.md) | Universum für ein WLED-Gerät (DDP), LED-Matrix auf ein WLED verteilen, WLED suchen (3 Anleitungen). | Keine Show nötig |
| [Web-Fernbedienung und Handy-Konsole](anleitung_web_handy_schritte/ANLEITUNG.md) | Web-Fernbedienung einschalten, Handy-Konsole aus Seiten und Kacheln bauen, Handy-Gruppe anlegen und am Handy bedienen (3 Anleitungen). | Generator `build_hochzeit_komplett.py` |

## Geräte & Patch

| Anleitung | Worum geht's | Show |
|---|---|---|
| [Patchen & Gruppen](anleitung_patch_gruppen/ANLEITUNG_PATCH_GRUPPEN.md) | Geräte auf DMX-Adressen legen, Fixture-Gruppen und ihr Raster anlegen. | Beispiel-Show nicht im Repo |
| [Gruppen und Matrizen anlegen](anleitung_gruppen_matrizen/ANLEITUNG_GRUPPEN_MATRIZEN.md) | Mehrkopf-Geräte und Panels: Kopf-Gruppe beim Patchen, Köpfe als Raster oder Block, zu einer Zelle zusammenfassen, Matrizen zusammenlegen. | Keine Show nötig |
| [Geräte-Bibliothek & eigene Profile](anleitung_geraete_bibliothek/ANLEITUNG.md) | Mitgelieferte Profile und LightOS-Bibliothek (Herkunft, „geprüft“), Gerät aus der Bibliothek patchen, freie Bibliothek herunterladen, eigenes Profil im Fixture-Editor, LightOS-Profil exportieren/importieren, Zuordnung Dimmer → Weiß-Segment, die neuen 3D-Modelle. | Keine Show nötig |
| [Eigenes Gerät mit dem Fixture Generator anlegen](anleitung_fixture_generator/ANLEITUNG_FIXTURE_GENERATOR.md) | Am Beispiel des Show-Lasers Laserworld EL-400RGB MK2: Angaben von Typenschild und Handbuch-DMX-Tabelle, DIP-Schalter, Generator (Kopf, Kanäle, Attribute, Bereiche), Laser-Sicherheit über den Aus-Wert, Laser-Seiten (Muster mit Schemabild, Farben, Richtungen), Prüfen/Speichern, patchen, Reiter Laser, Laser-NOT-AUS, EFX auf den Laser-Achsen, 3D, sicherer Abgleich am echten Gerät. | Keine Show nötig |
| [Rig mit MVR-Dateien austauschen](anleitung_mvr/ANLEITUNG.md) | Geräte samt Position und Ausrichtung aus grandMA, Vectorworks, Capture & Co. übernehmen (Vorschau, Zuordnung zur Bibliothek, unbekannte Typen neu aus GDTF, Adresskonflikte, ein Rückgängig-Schritt) und den eigenen Patch als MVR exportieren, eigene Profile als GDTF dabei. Noch ohne Bilder. | Keine Show nötig |
| [Geräte klonen](anleitung_klonen/ANLEITUNG_KLONEN.md) | Was ein Gerät in der Show tut (Gruppen, Effekte, Snaps, Szenen, Cues, Paletten), auf andere übertragen — mit Vorschau, Sicherung und einem Rückgängig-Schritt; Dimmer und Farbe auch zwischen verschiedenen Gerätetypen. Noch ohne Bilder. | Keine Show nötig |
| [Programmer: jedes Gerät richtig bedienen](anleitung_geraete_bedienen/ANLEITUNG_GERAETE_BEDIENEN.md) | Was der Programmer je Gerät zeigt: Shutter-/Strobe-Knöpfe, Programm-Kacheln, zweite gleiche Kanäle, Mehrkopf-Umschalter, Nebel und Laser. | Keine Show nötig |
| [Moving Heads steuern](anleitung_moving_heads/ANLEITUNG_MOVING_HEADS.md) | Farbrad, Gobo, Bewegung und gezieltes Pan/Tilt über die Virtual Console. | Generator `build_event_demo_2026.py` → `Event_Demo_2026.lshow` |
| [Spider steuern](anleitung_spider/ANLEITUNG_SPIDER.md) | Farb-Themes je Bar und Tilt-Bewegung (Schere, Wippe). | Generator `build_event_demo_2026.py` |

## Programmer

| Anleitung | Worum geht's | Show |
|---|---|---|
| [Programmer-Grundlagen](anleitung_programmer_grundlagen/ANLEITUNG.md) | Siehe [Einstieg](#einstieg) — die Sektion Programmer von Grund auf. | Tabelle zum Nachbauen in der Anleitung |
| [Programmer: jedes Gerät richtig bedienen](anleitung_geraete_bedienen/ANLEITUNG_GERAETE_BEDIENEN.md) | Vertiefung: Bedienelemente je Gerätetyp. | Keine Show nötig |
| [Manuell mischen über die VC (RGBW, Gruppen, Pan)](anleitung_programmer/ANLEITUNG_PROGRAMMER.md) | Programmer-Bank der Event-Demo: RGBW-Fader und Gruppen direkt aus der Virtual Console. | Generator `build_event_demo_2026.py` |
| [Szenen, Snaps & Cue-Listen](anleitung_szenen_cues/ANLEITUNG.md) | Siehe [Einstieg](#einstieg) — Looks speichern und als Cue-Liste abfahren. | Eigene Show mit Geräten und Gruppen |

## Effekte

| Anleitung | Worum geht's | Show |
|---|---|---|
| [Farb-Matrix](anleitung_farbmatrix/ANLEITUNG_FARBMATRIX.md) | RGB/RGBW-Farbeffekte über eine Gruppe: Algorithmen, Raster. | Beispiel-Show nicht im Repo |
| [Farbchase frei zusammenstellen](anleitung_farbchase/ANLEITUNG_FARBCHASE.md) | Chase mit frei wählbarer Farbfolge, z. B. Blau-Weiß, auch beat-synchron. | Beispiel-Show nicht im Repo |
| [Dimmer-Matrix & relative Geschwindigkeit](anleitung_dimmermatrix/ANLEITUNG_DIMMERMATRIX.md) | Helligkeits-Lauflicht als eigene Ebene, phasengekoppelt zur Farbe. | Beispiel-Show nicht im Repo |
| [Wer gewinnt? Prioritäten für Effekte](anleitung_prioritaeten/ANLEITUNG.md) | Die Schichten von den Grundwerten bis zum NOT-AUS, die fünf Stufen für Effekte, die Ansicht **Prioritäten** und das Feld **Stufe** in jedem Editor. | Keine Show nötig |
| [EFX — Moving-Head-Bewegung](anleitung_efx/ANLEITUNG_EFX.md) | Pan/Tilt-Bahnen (Kreis, Acht …), „Dimmer/Shutter mit öffnen“, Geräte-Verhältnis. | Beispiel-Show nicht im Repo |
| [Matrix-Effekte](anleitung_matrix_effekte/ANLEITUNG_MATRIX_EFFEKTE.md) | Feuer, Regen, Radar, Spirale, Wisch und Welle. | Generator `build_event_demo_2026.py` |
| [Abläufe & Mischen](anleitung_ablaeufe/ANLEITUNG_ABLAEUFE_MISCHEN.md) | Collections, Chaser, Cue-Listen und Live-Chase: Farbe × Bewegung × Strobo kombinieren. | Generator `build_event_demo_2026.py` |
| [Große Bühnen-Show: Effekte selbst bauen](anleitung_buehnen_show/ANLEITUNG.md) | Lauflicht Mitte → außen und Welle (Matrix), Pan-Welle und Schwenker im Wechsel (EFX mit Versatz), Strobe, langsame Laser-Bewegung (Szenen + Chaser), eigene VC-Knöpfe, Nebel und Beam Opacity im 3D — Klick für Klick, jeder Effekt per DMX geprüft. | Generator `build_buehnen_show_2026.py` → `Buehnen_Show_2026.lshow` |
| [Weiche Farbwechsel in der VC](anleitung_colorfade_vc/ANLEITUNG_COLORFADE_VC.md) | Eine RGB/RGBW-Matrix überblendet weich zwischen Farben, ohne den Tempo-Sync zu verlieren. | Beispiel-Show nicht im Repo |

**So greifen die Ebenen ineinander:** Farbe (Farb-Matrix, Farbchase), Helligkeit
(Dimmer-Matrix) und Bewegung (EFX) sind getrennte Ebenen über denselben Geräten und lassen sich
frei kombinieren; das Tempo aller Ebenen hängt an Tempo-Buses (siehe
[Musik & BPM](#musik--bpm)). Hintergrund: [Effekte bauen & mit Tempo steuern](EFFEKTE.md).

## Virtual Console

| Anleitung | Worum geht's | Show |
|---|---|---|
| [Virtual Console bauen & designen](anleitung_vc/ANLEITUNG_VC.md) | Eigene Bedienoberfläche: Bänke, Tasten, Fader, Labels, Strobe. | Doku-Demo |
| [VC-Widget-Referenz](anleitung_vc_widgets/README.md) · [English](anleitung_vc_widgets/README.en.md) | Eine Seite je Element (Taste, Fader, XY-Pad, Encoder, Matrix-Editor …): Einstellungen, Dialogfelder, Fallstricke. | Generator `build_vc_widgets_showcase.py` → `VC_Widgets_Showcase.lshow` |
| [Alle VC-Elemente im Überblick](anleitung_vc_elemente/ANLEITUNG_VC_ELEMENTE.md) | Kurzreferenz aller Bau-Elemente und der Baukasten-Knöpfe. | Generator `build_vc_elements_showcase.py` → `VC_Elemente_Showcase.lshow` |
| [Effekte einfach aufbauen](anleitung_vc_smartbuild/ANLEITUNG.md) | Effekte per Drag & Drop auf die VC legen und einrichten. | Generator `build_farb_fx_vc_show.py` → `Farb_FX_VC_Show.lshow` |
| [VC live bearbeiten](anleitung_vc_workflow/ANLEITUNG_VC_WORKFLOW.md) | Elemente löschen und hinzufügen, Effekt an einen Schalter binden, Geschwindigkeit, Submaster, speichern. | Generator `build_event_demo_2026.py` |
| [Testshow mit Live-Edit-Widget](anleitung_testshow_liveedit/ANLEITUNG_TESTSHOW_LIVEEDIT.md) | Eine Test-Show mit drei Seiten aufbauen und Effekte im Live-Edit-Widget feintunen. | Die Anleitung baut die Show selbst auf; die fertige Show liegt nicht im Repo |
| [Bilder und GIFs auf VC-Tasten](anleitung_grosse_demo_2026/ANLEITUNG_GROSSE_DEMO_2026.md) | Rundgang durch eine große Demo-Show und Tasten-Hintergründe über das Rechtsklick-Menü. | Generator `build_grosse_demo_show_2026.py` → `Grosse Demo Show 2026.lshow` |
| [APC mini mappen](anleitung_apc_mapping/ANLEITUNG_APC.md) | VC-Elemente auf Pads und Fader legen (MIDI-Lernen), LED-Feedback. | Keine Show nötig |
| [Web-Remote — das Handy als Konsole](anleitung_web_remote/ANLEITUNG.md) | „Handy verbinden“ in einem Schritt, Handy-Konsole mit eigenen Tasten, Fadern und Cuelisten aus der virtuellen Konsole, QR-Code und Startbildschirm, Sicherheit; feste Fernbedienung und Roh-DMX unter „Erweitert“. Dazu: [Laser vom Handy erlauben — die Bedingungen](anleitung_web_remote/LASER_VOM_HANDY.md). | Keine Show nötig |

## Musik & BPM

| Anleitung | Worum geht's | Show |
|---|---|---|
| [BPM-Manager](anleitung_bpm_manager/ANLEITUNG_BPM_MANAGER.md) · [English](anleitung_bpm_manager/ANLEITUNG_BPM_MANAGER.en.md) | Quelle wählen, Zustandswort, Pegel und Statuszeile lesen, TAP, Auto/Manuell, „Erweitert“, Hilfe wenn nichts erkannt wird, „Eingang 30 s aufnehmen“. | Keine Show nötig |
| [BPM-Generator — ganzes Lied analysieren](anleitung_bpm_generator/ANLEITUNG_BPM_GENERATOR.md) | Lied analysieren, BPM-Verlauf und Beatgrid prüfen, im Player als BPM-Quelle nutzen. | Keine Show nötig |
| [Tempo & Synchronisierung — Gesamtüberblick](ANLEITUNG_TEMPO_SYNC.md) | BPM, Tempo-Buses, Multiplikatoren, „Taktgleich“, Auto-Sync — das Gedankenmodell mit Rezepten. | Keine Show nötig |
| [Tempo-Controller](anleitung_tempo_controller/ANLEITUNG_TEMPO_CONTROLLER.md) | Das All-in-One-Tempo-Element der VC: Bus, Quelle, Faktor und mitlaufende Effekte. | Keine Show nötig |
| [Speed-Dial, Master/Sub & Grand-Master](anleitung_speed/ANLEITUNG_SPEED.md) | Tempo aus der VC regeln, mehrere Tempi koppeln, Grand-Master. | Keine Show nötig |
| [Tempo steuern: Speed, BPM, Master/Sub, Tempo-Buses](anleitung_speed_bpm/ANLEITUNG_SPEED_BPM.md) | Die Tempo-Bank der Event-Demo. | Generator `build_event_demo_2026.py` |
| [Musik-Sync & Auto-Show](anleitung_musik_sync/ANLEITUNG_MUSIK_SYNC.md) | Playlist abspielen, die Show startet automatisch, das Tempo folgt der Musik. | Doku-Demo + eigene Musik |
| [Hochzeit: Farbwechsel und Dimmer taktgleich](anleitung_hochzeit_tempo/ANLEITUNG_HOCHZEIT_TEMPO.md) | Drei Tempo-Controller auf eigenen Bussen, unterschiedlich schnell, gemeinsamer Taktstart. | Beispiel-Show nicht im Repo |
| [Drei Geschwindigkeiten aus einer Master-BPM](anleitung_test123_tempo/ANLEITUNG_TEST123_TEMPO.md) | Farbwechsel, Dimmer und Bewegung mit je eigener relativer Geschwindigkeit. | Beispiel-Show nicht im Repo |

## Bühne & 3D

| Anleitung | Worum geht's | Show |
|---|---|---|
| [3D-Bühne bauen & Geräte hängen](anleitung_3d_visualizer_2026/ANLEITUNG_3D_BUEHNE.md) | Ansehen/Bauen, Traversen, Stützen, Plattform bauen, Geräte platzieren und andocken, Kamera-Presets, Strahl- und Qualitäts-Einstellungen, 2D-Draufsicht. | Eigene Show mit gepatchten Geräten; die Bilder zeigen die Doku-Demo des Bild-Werkzeugs |
| [Moving Heads einmessen](anleitung_einmessen/ANLEITUNG_EINMESSEN.md) | Zielen im 3D-Visualizer an den echten Aufbau angleichen; ab vier Punkten rechnet LightOS die echte Position. | Keine Show nötig |
| [Woher der 3D-Visualizer seine Farbe nimmt](anleitung_3d_geraete_ohne_rgb/ANLEITUNG_3D_GERAETE_OHNE_RGB.md) | Geräte ohne RGB — Blinder, Farbrad-Mover, Dimmer-PAR: welche Farbe und Helligkeit der Visualizer ableitet. | Generator `build_farbprobe_3d.py` → `Farbprobe_3D.lshow` |
| [Laser bedienen](anleitung_laser/ANLEITUNG_LASER.md) | Muster wählen und speichern, Werksmuster-Kacheln, VC-Knopf und Tempo-Fader; Netzwerk-Laser mit Zeichen-Studio und Sicherheit. | Keine Show nötig |
| [Test-Show „Laser Gobo Test 2026“](ANLEITUNG_LASER_GOBO_TEST_2026.md) | Laser, Gobo-Moving-Heads, PARs und Nebel an einem Rig prüfen. | Demo-Show „Laser- und Gobo-Test“ · Generator `build_laser_gobo_test.py` |

## Ausgabe

| Anleitung | Worum geht's | Show |
|---|---|---|
| [Ausgabe einrichten: ENTTEC, uDMX, Art-Net, sACN](anleitung_ausgabe_einrichten/ANLEITUNG.md) | Siehe [Einstieg](#einstieg) — der aktuelle Weg mit Bildern. | Keine Show nötig |
| [Zwei Universen über zwei Adapter](anleitung_zwei_universen/ANLEITUNG.md) | Universum 1 über ENTTEC USB Pro, Universum 2 über Art-Net, patchen und im Output-Monitor prüfen. | Keine Show nötig |
| [ENTTEC und Art-Net gleichzeitig](anleitung_enttec_artnet/ANLEITUNG_ENTTEC_ARTNET.md) | Jedes Universum mit eigenem Ausgabe-Backend; ENTTEC, Art-Net und sACN frei mischen. | Keine Show nötig |
| [Netzwerk vorbereiten (Windows)](anleitung_netzwerk_windows/ANLEITUNG.md) | Welche Funktion welchen Port braucht (Art-Net 6454, sACN 5568, Web-Remote 5000, MSC 6004), Netzwerkprofil, feste Adresse im Lichtnetz, Firewall-Freigaben anlegen und entfernen, typische Fehlerbilder. | Keine Show nötig |
| [Externe Pulte über Netzwerk und MIDI](anleitung_externe_pulte/ANLEITUNG_EXTERNE_PULTE.md) | LightOS neben einem externen Lichtpult: DMX per Art-Net/sACN an das Pult senden, DMX vom Pult empfangen und einmischen (HTP/LTP), Cues per MIDI Show Control auslösen lassen; was nicht geht, Netzwerk und Ports (6454, 5568, 6004), Sicherheit, Fehlersuche, Stand der Erprobung. | Keine Show nötig |
| [OSC: freie Adressen, Lernen und Rückmeldung](anleitung_osc/ANLEITUNG.md) | Beliebige OSC-Adressen mit Mustern und `{n}` auf Executor, Grand Master, Blackout, Funktionen und Tap-Tempo legen, Adressen per „Lernen“ übernehmen, Zustände an Pult oder TouchOSC zurückmelden; Beispiele für TouchOSC, grandMA3, MagicQ, Eos, Hog. | Keine Show nötig |

## Shows & Beispiele

| Anleitung | Worum geht's | Show |
|---|---|---|
| [Event-Demo 2026](ANLEITUNGEN_EVENT_DEMO.md) | Bank-Übersicht einer kompletten Show mit PARs, Moving Heads und Spidern; führt zu den Einzelanleitungen. | Generator `build_event_demo_2026.py` → `Event_Demo_2026.lshow` |
| [Hochzeits-Show von Anfang bis Ende](anleitung_hochzeit_komplett/00_INDEX.md) | Zehnteiliger Durchlauf einer ruhigeren Show: Patch, Farben, Tempo-Controller, Live-Edit, Ablauf. | Generator `build_hochzeit_komplett.py` → `Hochzeit_Komplett_2026.lshow` |
| [Große Bühnen-Show 2026](anleitung_buehnen_show/ANLEITUNG_BUEHNEN_SHOW.md) | 20-m-Bühne mit drei Traversen-Ebenen, 40 PARs, 20 Moving Heads, Strobes, 10 Lasern und Nebel; Wellen, Lauflichter, Show-Looks und Kamerafahrten im 3D. | Demo-Show „Große Bühnen-Show“ · Generator `build_buehnen_show_2026.py` → `Buehnen_Show_2026.lshow` |
| [Showcase „Club-Nacht“](showcase/club_nacht.md) | Mittelgroßer Club: eine Nacht auf der Cue-Liste, Bewegungen und Chaser im Takt (Tap oder Musik-BPM), FLASH-Tasten und Laser-NOT-AUS. | Demo-Show „Showcase: Club-Nacht“ · Generator `build_showcase_club.py` → `Showcase_Club_Nacht.lshow` |
| [Showcase „Theater/Event“](showcase/theater_event.md) | Kleiner Saal: ruhige Cue-Liste mit weichen Fades, Wartezeiten und Follow-Cues, Spots auf festen Positionen. | Demo-Show „Showcase: Theater / Event“ · Generator `build_showcase_theater.py` → `Showcase_Theater_Event.lshow` |
| [Feature-Showcase](FEATURE_SHOWCASE.md) | Eine Test-Show, die möglichst jede Funktion einmal zeigt. | Generator `build_feature_showcase.py` → `Feature_Showcase.lshow` |
| [APC mini + vier RGBW-Strahler](APC_SCHRITT_FUER_SCHRITT.md) | Schritt für Schritt mit der APC-Test-Show; dazu die [Seiten-Übersicht](APC_SEITEN_UEBERSICHT.md). | Generator `build_apc_test_show.py` → `APC_Test_Komplett.lshow` |
| [Farb-/Effekt-VC-Show](FARB_FX_VC_SHOW.md) | Bedienung der Show, aus der „Effekte einfach aufbauen“ stammt. | Generator `build_farb_fx_vc_show.py` |
| [Live-Edit-Show](LIVE_EDIT.md) | Vordefinierte Effekte live einmappen und bearbeiten. | Generator `build_live_edit_show.py` → `Live_Edit.lshow` |

**Weitere Show-Beschreibungen** (Patch, Bänke und Bedienung einer Generator-Show; keine
Schritt-für-Schritt-Anleitungen; auf ein kleines Rig aus RGBW-PARs, teils mit Moving Heads und
APC mini, zugeschnitten):
[APC-Test-Show — Handbuch](APC_TEST_SHOW.md) (`build_apc_test_show.py`) ·
[Moving-Head-Demo](MOVING_HEAD_SHOW.md) (`build_movinghead_show.py`) ·
[Musik-Show 2026 — Auto-Lichtshow zur Musik](MUSIK_SHOW_2026.md) (`build_musik_show_2026.py`) ·
[Neue Demo 2026 — Quadranten + Playback](NEUE_DEMO.md) (`build_neue_demo_show.py`) ·
[Komplett-Demo](KOMPLETT_DEMO.md) (`build_komplett_demo_show.py`).

Direkt im Repo liegen außerdem einige kleine Demo-Shows in `shows/`: `Demo_Show_Full.lshow`,
`Demo_ZQ_Buehne.lshow`, `APC_Demo_Show.lshow`, `demo_apc_mk2.lshow` und `demo_rgb_par.lshow`.
`Demo_Show_Full.lshow` bringt eine kleine Cueliste „Demo-Ablauf“ mit (4 Cues: Einlass,
Warm, Farbwechsel, Ende — Farbe und Helligkeit getrennt) auf Executor 1 der Seite 5
„Übersicht/Master“. Auf Bank 5 der Virtuellen Konsole steht dazu eine VC-Cueliste mit
GO, Zurück (◄◄) und Stop, die fest auf diese Cueliste zeigt — zum Ausprobieren
ohne erst selbst eine Cueliste anzulegen.

## Nachschlagen

- [Komplette Oberflächen-Anleitung](ANLEITUNG.md) — Oberfläche, Patchen, Gruppen und Programmer in Textform
- [Praxis-Workflows](WORKFLOWS.md) — typische Aufgaben Schritt für Schritt
- [Effekte bauen & mit Tempo steuern](EFFEKTE.md)
- [RGB-Matrix live programmieren](MATRIX_LIVE.md)
- [Multiplikator-Fenster in der VC bauen](MULTIPLIKATOR_DIAL_ANLEITUNG.md)
- [Live-Edit-Panel](LIVE_EDIT_FENSTER.md)
- [Moving Heads: Gobo, Farbrad, Strobe, Reset](MOVING_HEADS.md)
- [Tastatur-Belegung in der VC](KEYBOARD_MAPPING.md)
- [3D-Modell-Galerie](FIXTURE_3D_GALLERY.md)
- [Fixture-Bibliothek](FIXTURE_LIBRARY.md) · [Show-Dateiformat](SHOW_FILE_FORMAT.md) ·
  [Env-Flags und Config-Dateien](CONFIG_REFERENCE.md)
