# Anleitung: Matrix-Effekte (Feuer · Regen · Radar · Spirale · Wisch · Welle)

> **Was du danach kannst:** Die ausgefallenen **Matrix-Effekte** über die ganze Lichtreihe
> (8 PAR + 2 Spider) einsetzen — animierte Farb-Looks, die sich übers Raster bewegen.
>
> Show: `shows/Event_Demo_2026.lshow`, **Bank 3 „Matrix-Effekte"** (SCENE-Taste 3). Die Datei
> liegt nicht im Repo — sie entsteht mit `./venv/bin/python tools/build_event_demo_2026.py`
> (Windows: `venv\Scripts\python.exe tools\build_event_demo_2026.py`).

![Bank 3 Übersicht](img/01_bank3_uebersicht.png)

---

## Was sind Matrix-Effekte?

Eine RGB-Matrix legt die Geräte als **Raster** an und spielt einen Algorithmus darüber ab.
Diese Bank nutzt die „fancy" Algorithmen (im Gegensatz zu den ruhigen Farbverläufen in Bank 1).
Sie schreiben **nur Farbe** (`drive_intensity=False`) — die Grundhelligkeit kommt aus den
PAR-/Spider-Grundwerten, sodass die Effekte sofort sichtbar sind. Wirken auf **PAR + Spider**
(die Moving Heads haben kein RGB und bleiben hier unberührt).

## 1. Die sechs Effekte (Reihe 0, exklusiv)

| Taste | Look |
|---|---|
| **Effekt Feuer** | flackernder Flammen-Look (Rot→Gelb) |
| **Effekt Regen** | Cyan-Puls — auf der einreihigen Lichtreihe pulsen alle Geräte gleichzeitig; fallende Tropfen je Spalte gibt es erst bei mehreren Reihen |
| **Effekt Radar** | grüner Strahl — auf der einreihigen Lichtreihe überstreicht er abwechselnd linke und rechte Hälfte |
| **Effekt Spirale** | rotierende Spirale (Magenta) |
| **Effekt Wisch** | Wisch-Balken hin und her (Weiß über Blau) |
| **Effekt Welle** | radiale Welle (Blau↔Weiß) |

**Exklusiv:** Eine Effekt-Taste stoppt beim Einschalten **alle** laufenden Funktionen (auch
Farb- und Dimmer-Matrizen aus Bank 1/2, Bewegungen) und leert den Programmer — es läuft also
immer nur ein Effekt, die vorige Taste wird abgelöst.
„Effekt Feuer" z. B. färbt die PAR-Reihe live in rot-orangem Flackern:

![Effekt Feuer live in der Bühne](img/02_feuer_live.png)

## 2. Gruppen wählen (Reihe 1)

**Alle PAR · Spider · Alles** — wählt die Gruppe im Programmer aus (für manuelles
Programmieren, z. B. mit den Programmer-Fadern). Die Effekte dieser Bank wirken davon
unabhängig immer auf alle PAR + Spider.

## 3. Die Fader

| Fader | Funktion |
|---|---|
| **FX-Master** | Helligkeit/Intensität des zuletzt gestarteten Effekts |
| **FX-Speed** | Tempo des zuletzt gestarteten Effekts — wirkt nur, solange **keine BPM** läuft (Top-Bar „BPM: --"); „Effekt Feuer" flackert ohnehin unabhängig vom Tempo |
| **PAR-Dim** | Gruppen-Dimmer der PAR-Reihe |

---

## 4. Bild, GIF oder Video auf die Matrix (Art „Bild/Video")

Statt eines berechneten Musters kann ein Matrix-Effekt ein **Bild** (PNG/JPG), ein
**animiertes GIF** oder ein **Video** (MP4, MOV, WebM, MKV, AVI, MPG, TS, WMV und weitere)
auf das Raster der Gruppe legen — z. B. ein Logo oder einen Clip auf eine LED-Wand.

1. Im **Matrix-Editor** den Effekt wählen und als Art **„Bild/Video"** einstellen.
2. Unter den Parametern **„Medium wählen …"** antippen und die Datei aussuchen. LightOS
   kopiert sie in den **Medien-Ordner** neben den Show-Daten (`matrix_media` im
   Datenordner); die Show merkt sich nur den Dateinamen, das Bild steckt **nicht** in der
   Show-Datei. Wer die Show auf einen anderen Rechner mitnimmt, kopiert den Ordner mit.
3. Einstellen:
   - **Einpassung:** *Einpassen* zeigt das ganze Bild (Rest schwarz), *Füllen* macht das
     Raster voll und schneidet den Rand ab, *Strecken* verzerrt auf das Raster.
   - **Drehung:** 0°/90°/180°/270° im Uhrzeigersinn — für hochkant montierte Panels.
     Hochkant gefilmte Handy-Videos richtet LightOS vorher selbst auf (wie bei Fotos).
   - **Bild-Helligkeit:** dunkelt nur die Farbe ab. Der Dimmer läuft wie bei jedem
     Farb-Effekt **nicht** automatisch mit.
   - **Bild-Kontrast, Bild-Sättigung, Bild-Gamma:** Farbkorrektur, 1 = unverändert.
     Sättigung 0 ergibt Schwarz-Weiß; Gamma unter 1 macht die Mitteltöne dunkler, das
     hilft gegen flaue Bilder auf LED.
   - **Bild-Tempo:** 1 = Originaltempo des GIFs bzw. Videos, 2 = doppelt so schnell. Der
     Schritte-Regler ändert das Abspieltempo nicht. **Rückwärts** spielt GIF und Video
     rückwärts.
   - **Schleife:** aus = das letzte Bild bleibt stehen.
   - **Abspielart** (mit Schleife): *Durchlaufend* beginnt nach dem Ende von vorn,
     *Ping-Pong* läuft hin und her.
   - **Kamerafahrt** (nur Standbilder): hinein- oder herauszoomen oder nach rechts,
     links, unten, oben über das Bild fahren; **Fahrt-Dauer** in Sekunden. Für hin und
     zurück die Abspielart *Ping-Pong* nehmen.

Das Bild wird beim Zuweisen **im Hintergrund** auf die Rastergröße umgerechnet; die
DMX-Ausgabe liest danach nur noch fertige Pixel und ruckelt nicht. Bis dahin bleibt die
Matrix kurz dunkel. Fehlt die Datei, zeigt der Editor **„Medium fehlt: …"** und die Matrix
bleibt dunkel — nichts stürzt ab. Mischen mit anderen Ebenen geht wie bei jedem
Matrix-Effekt (Priorität, Modify, Dimmer-Matrix darüber).

**Video:** wird im Hintergrund gelesen und gleich auf die Rastergröße verkleinert; die
Ausgabe holt sich nur fertige Pixel (gemessen auf einem 20 x 40-Panel: rund 0,3 ms je
Ausgabe-Bild). Kurze Clips liegen nach dem ersten Durchlauf ganz im Speicher, lange Videos
werden gestreamt — gehalten werden nur der Anfang und ein Fenster um die Abspielstelle
(höchstens 32 MB je Video). Bildraten über 50 B/s werden ausgedünnt (die Ausgabe läuft mit
44 Hz), Quellen über 8K abgelehnt. Video braucht das Zusatzpaket **PyAV** (FFmpeg). Bei
einer Installation aus dem Quelltext kommt es mit `requirements.txt`; im **Windows-Setup
fehlt es derzeit** (es kommt, sobald es eine Fassung nur mit LGPL-Bausteinen gibt, s.
`THIRD_PARTY_NOTICES.md`) — dann meldet der Editor **„Video braucht das Zusatzpaket PyAV
…"**, die Matrix bleibt dunkel, Bilder und GIFs laufen weiter. Kennt LightOS das Format
eines Videos nicht, steht das in der Meldung, zusammen mit dem Weg: die Datei z. B. mit
dem kostenlosen HandBrake als MP4 mit H.264 speichern und noch einmal wählen.

**Noch nicht:** einen festen Bildausschnitt wählen; ein langes (gestreamtes) Video,
das gleichzeitig in der Editor-Vorschau und live an einer anderen Stelle läuft, springt.

---

## Tipps

- **Layern:** Lege über den Farb-Effekt zusätzlich eine **Dimmer-Matrix** aus Bank 2
  (Atmen/Welle/Blitz) — die wirkt nur auf die Helligkeit und mischt sauber dazu. Reihenfolge:
  **erst** den Effekt (Bank 3), **dann** die Dimmer-Matrix starten — umgekehrt stoppt die
  exklusive Effekt-Taste die Dimmer-Matrix wieder. FX-Master/FX-Speed wirken danach auf die
  zuletzt gestartete Funktion, also die Dimmer-Matrix.
- **Tempo zur Musik:** Die Effekte hängen am Tempo-Bus **Global**: Sobald eine BPM läuft,
  folgen sie ihr, und **FX-Speed** ist wirkungslos. Ohne BPM stellst du das Tempo über
  **FX-Speed** von Hand ein. Das globale Tempo steht in der
  Sektion **„BPM"** (`Strg+8`). In der Top-Bar gibt es dafür ein klickbares
  **BPM**-Feld (Klick = Wert eingeben) und daneben einen separaten **TAP**-Knopf
  (4× antippen). Für taktgenaue Synchronität siehe [Speed/BPM-Anleitung](../anleitung_speed_bpm/ANLEITUNG_SPEED_BPM.md).
- **Touch:** Am Touchscreen (Start mit `--touch`) tippst du die Effekt-Tasten an und ziehst
  die Fader mit dem Finger. Zwei Finger waagerecht auf freier Fläche blättern die Bank;
  die Gesten stellst du unter **Ansicht → Touch-Gesten…** ein.
- **Reset:** „Effekt" nochmal drücken schaltet ihn aus; **Stop All** stoppt alles.
