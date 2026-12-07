# Virtuelle Konsole — Widget-Liste & Referenz

> **English:** [Virtual Console — widget list & reference](README.en.md)

Die **Virtuelle Konsole (VC)** von LightOS ist eine frei gestaltbare Bedienoberfläche:
Du legst Tasten, Fader, Farb-Kacheln, Anzeigen usw. auf eine Fläche und steuerst damit
deine Show — per Maus/Touch, MIDI-Controller (z. B. APC mini) oder Tastatur.

**Was du danach kannst:** für jedes Bedien-Element nachschlagen, was es tut, wie du es
einstellst und wie du es im Betrieb bedienst.

Diese Referenz beschreibt **jedes Bedien-Element einzeln**: wozu es da ist, wie es im
Betrieb aussieht, **welcher Knopf was macht** und welche Einstellungen es hat — jeweils mit
echten Screenshots aus der App.

![Übersicht der VC-Widgets](img/uebersicht_alle_widgets.png)

> Diese Übersicht zeigt **19 der 20** Widget-Typen, jeweils beschriftet; das **Raum-Pad** ([24](24_raum_pad.md)) ist noch nicht im Bild. Sie stammt aus der
> Vorlage-Show `shows/VC_Widgets_Showcase.lshow` (Generator:
> `tools/build_vc_widgets_showcase.py`). **Tempo-Controller** und **Live-Edit-Panel** stehen
> unten rechts; beschrieben sind sie in [22](22_tempo_controller.md) und [23](23_live_edit.md).

---

## Grundlagen (gilt für alle Elemente)

**Bearbeiten vs. Betrieb.** Oben links schaltet der Knopf **„Bearbeiten"** zwischen zwei
Modi um:

- **Bearbeiten ✓** — Elemente **anlegen, verschieben, skalieren, einstellen**. Es
  erscheinen zusätzliche Toolbar-Knöpfe: **ein Knopf je Widget-Typ** (16 Stück),
  **⊞ Raster**, **Undo/Redo** (`↶ ↷`), **Ausrichten ▾** (für mehrere gewählte Elemente), am
  Touchscreen **Mehrfach**, **Alle löschen** und **⚙ Inspector**.

  ![Werkzeugleiste im Bearbeiten-Modus](img/toolbar_bearbeiten_modus.png)

  > Früher stand hier auch ein „Baukasten". Die grünen Baukasten-Blöcke wurden
  > **2026-07 entfernt** (siehe [21 · Smart-Drop & Baukasten](21_baukasten.md)); den
  > schnellen Weg übernimmt heute der Smart-Drop.
- **Betrieb** (Bearbeiten aus) — Elemente **steuern live** die Show. Klick/Touch/MIDI lösen
  ihre Funktion aus.

**Ein Element anlegen — zwei Wege:**

1. **Toolbar-Knopf** (nur im Bearbeiten-Modus): legt das Element in der Canvas-Mitte ab.
2. **Effekt aus der Bibliothek auf die Canvas ziehen** (*Smart-Drop*): LightOS baut das
   passende Bedien-Element praktisch von selbst → siehe **[Smart-Drop & Baukasten](21_baukasten.md)**.

> Drei der 19 Typen haben **keinen** eigenen Toolbar-Knopf und entstehen nur über
> Smart-Drop / die Widget-Galerie: **Stepper**, **Effekt-Anzeige** und
> **Effekt-Editor-Box**. Die übrigen 16 haben je einen Knopf.

**Einstellen & Kontextmenü.** **Doppelklick** auf ein Element öffnet seine **Einstellungen**
(Ausnahme Farb-Kachel: Doppelklick = Farb-Picker). **Rechtsklick** (im Bearbeiten-Modus)
öffnet das Kontextmenü:

- **Einstellungen…**, **🎹 MIDI Lernen…**, **⌨ Taste zuweisen…**
- **Bank** (Alle Banks / Bank 1…10), **Löschen**, **Vordergrund-/Hintergrund-Farbe**
- bei effektgebundenen Elementen zusätzlich **⚡ Live-Parameter…** und **↔ Widget ändern…**

**Bänke.** Jede VC-Bank entspricht einer **Playback-/Executor-Seite** (VC-Bank N = Seite N).
Ein Element auf „**Alle Banks**" ist immer sichtbar; sonst nur auf seiner Bank. Die
APC-Page-Tasten schalten dieselbe Bank.

**Effekt-Bindung.** Viele Elemente steuern einen **Effekt** (RGB-Matrix, EFX, Chaser …).
Das Element merkt sich nur die **Effekt-ID (`function_id`)**; die Live-Wirkung läuft über
eine gemeinsame Schnittstelle (`effect_live`). Dieselbe Bindung nutzt auch MIDI.

**Touch-Lock.** Sperrt im Betrieb Maus/Touch (reine Anzeige, schützt vor versehentlichem
Antippen) — **MIDI/APC steuert weiter**.

**Gesten am Touchscreen.** Mit `--touch` gibt es auf der Virtual Console drei Gesten, die du unter
**Ansicht → Touch-Gesten…** einzeln abschalten kannst:

- **Halten + Antippen:** Im Bearbeiten-Modus einen Finger auf einem Element liegen lassen und
  mit einem zweiten Finger weitere antippen — so wählst du mehrere aus (wie der Umschalter
  **Mehrfach**).
- **Bank wischen:** Auf freier Fläche mit zwei Fingern waagerecht wischen — nach links =
  nächste Bank, nach rechts = vorherige. Das gilt nie, wenn ein Finger auf einem Fader oder
  Knopf liegt.
- **Drei Finger tippen:** führt die Aktion aus, die du im selben Dialog wählst (Vorgabe:
  nichts; zur Wahl stehen „Programmer leeren“, „Nächste Page“ und „Vorherige Page“).
  BLACKOUT oder STOP ALL gibt es dort bewusst nicht.

---

## Die 19 Bedien-Elemente

| # | Element | Kurz | Seite |
|---|---|---|---|
| 01 | **Button** (`VCButton`) | Steuertaste: Funktion an/aus, Flash, Aktion, Snapshot … | [01_button.md](01_button.md) |
| 02 | **Fader** (`VCSlider`) | Schieberegler: Level, Master, Tempo, Effekt-Parameter … | [02_fader.md](02_fader.md) |
| 03 | **Farbe** (`VCColor`) | Farb-Kachel: setzt eine Farbe auf Geräte/Effekt | [03_farbe.md](03_farbe.md) |
| 04 | **XY-Pad** (`VCXYPad`) | 2D-Feld für Pan/Tilt bzw. Bewegungs-Feld/Pfad | [04_xy_pad.md](04_xy_pad.md) |
| 05 | **Speed-Dial** (`VCSpeedDial`) | Tempo-Rad: BPM, Tap, Faktor, Tempo-Bus | [05_speed_dial.md](05_speed_dial.md) |
| 06 | **Encoder** (`VCEncoder`) | Relativ-Drehgeber für einen Effekt-Parameter | [06_encoder.md](06_encoder.md) |
| 07 | **Stepper** (`VCStepper`) | +/− Schrittzähler für ganzzahlige Parameter | [07_stepper.md](07_stepper.md) |
| 08 | **Cue-Liste** (`VCCueList`) | GO / BACK / STOP-Transport für eine Cueliste | [08_cue_liste.md](08_cue_liste.md) |
| 09 | **Chase-Liste** (`VCColorList`) | Farb-Sequenz eines Effekts an/aus schalten | [09_chase_liste.md](09_chase_liste.md) |
| 11 | **Effekt-Farben** (`VCEffectColors`) | Farb-Sequenz eines Effekts editieren | [11_effekt_farben.md](11_effekt_farben.md) |
| 12 | **BPM-Anzeige** (`VCBpmDisplay`) | Live-Anzeige von Tempo + Quelle | [12_bpm_anzeige.md](12_bpm_anzeige.md) |
| 13 | **Tempo-Bus** (`VCBusSelector`) | Aktiven Tempo-Bus (A/B/C/D) wählen | [13_tempo_bus.md](13_tempo_bus.md) |
| 14 | **Musik-Info** (`VCSongInfo`) | Anzeige aktuelles/nächstes Lied | [14_musik_info.md](14_musik_info.md) |
| 15 | **Text-Label** (`VCLabel`) | Beschriftung / Titel | [15_text_label.md](15_text_label.md) |
| 16 | **Effekt-Anzeige** (`VCEffectDisplay`) | Live-Vorschau des gebundenen Effekts | [16_effekt_anzeige.md](16_effekt_anzeige.md) |
| 17 | **Container** (`VCFrame`) | Rahmen/Gruppe, nimmt Elemente auf (Seiten/Tabs) | [17_container.md](17_container.md) |
| 18 | **Effekt-Editor-Box** (`VCEffectEditor`) | Bewegliche Box: Vorschau + passende Regler eines Effekts | [18_effekt_editor.md](18_effekt_editor.md) |
| 22 | **Tempo-Controller** (`VCTempoBusController`) | Bus, Quelle, Faktor, Effekt-Zuordnung und Sync auf einer Kachel | [22_tempo_controller.md](22_tempo_controller.md) |
| 23 | **Live-Edit-Panel** (`VCMultiLiveEditor`) | Regler-Arbeitsplatz für MEHRERE Effekte, mit Haken-Auswahl | [23_live_edit.md](23_live_edit.md) |
| 24 | **Raum-Pad** (`VCRaumPad`) | Draufsicht oder aufgeklappter Raum (Boden + Wände): Punkt antippen, alle zugeordneten Moving Heads zielen darauf; AN/AUS und Position Lock | [24_raum_pad.md](24_raum_pad.md) |
| 25 | **Pixelraster** (`VCPixelraster`) | Auf eine LED-Matrix/Kopf-Gruppe live malen: Pinsel, Radierer, Füllen, Löschen, Auflösung 1×1/2×2/4×4, Bilder merken/abrufen; eigene Ebene mit Pegel über laufenden Effekten | [25_pixelraster.md](25_pixelraster.md) |
| 26 | **Clip-Launcher** (`VCClipLauncher`) | Clips der Clip-Bank auf Bildschirmen starten: Raster Bereiche × Plätze, Countdown-Ring bis zum Fang, Toggle/Gate, Seiten, ⚡ Jetzt | [26_clip_launcher.md](26_clip_launcher.md) |

## Große Editoren (aus der VC erreichbar)

| Editor | Kurz | Seite |
|---|---|---|
| **RGB-Matrix-Editor** | Algorithmen, Style, Farben, Geräte-Grid, Live-Vorschau | [19_matrix_editor.md](19_matrix_editor.md) |
| **BPM-Manager** | Tempo-Erkennung & -Verwaltung, Tempo-Buses, Grand-Master | [20_bpm_manager.md](20_bpm_manager.md) |

## Komfort

| Thema | Kurz | Seite |
|---|---|---|
| **Smart-Drop & Baukasten** | Effekt einrichten, Widget-Galerie, Konflikt-Karte (die früheren Baukasten-Blöcke sind entfallen) | [21_baukasten.md](21_baukasten.md) |

---

*Screenshots aus der laufenden LightOS-App. Vorlage-Show:
`shows/VC_Widgets_Showcase.lshow` · Generator: `tools/build_vc_widgets_showcase.py`.*
