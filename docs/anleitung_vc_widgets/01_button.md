# Button (`VCButton`)

> Ein Drucktaster für die Virtuelle Konsole: löst beim Drücken eine Aktion aus — von „Effekt an/aus" über Blackout und Snapshot bis Tap-Tempo und Musik-Steuerung.

![Button](img/VCButton.png)

## Wozu & was es steuert

Der Button ist das universelle Auslöse-Element der VC. Je nach eingestellter **Aktion** schaltet er eine Funktion/einen Effekt, blitzt eine Szene, leert den Programmer, ruft einen Snapshot ab, steuert Tempo/BPM und Tempo-Buses, wählt eine Fixture-Gruppe, löst eine Live-Effekt-Aktion aus oder steuert den Musik-Player. Mehrere Buttons bilden so eine Pad-Wand (auch APC-tauglich). Ein Button kann zusätzlich an einen Effekt gebunden werden und per MIDI oder Tastatur ferngesteuert werden.

Die VC-Grundlagen (Bearbeiten-Modus, Anlegen, Banks, Touch-Lock) sind in der Übersicht beschrieben — siehe Übersicht (README.md).

## So sieht es aus & Bedienung im Betrieb

Das sichtbare Element ist eine rechteckige Kachel mit zentrierter, mehrzeiliger **Beschriftung** (im Bild „Effekt an/aus"). Standardgröße 120 × 60 px, Hintergrund dunkelblau (`#1a3a5c`), Schrift weiß. Vorder- und Hintergrundfarbe lassen sich per Rechtsklick-Menü ändern. Passt die Beschriftung nicht in die Taste, wird die Schrift kleiner (bis 7 pt). Ein zu langes Wort wird mit Bindestrich getrennt. Reicht auch das nicht, endet der Text mit „…“, und der Tooltip zeigt ihn vollständig. Der gespeicherte Text bleibt dabei unverändert.

Optische Hinweise auf der Kachel:

- **Farbbalken unten (4 px)** je nach Aktion: orange = Flash · grün = Funktion an/aus / Funktion (nur gehalten) · rot = Blackout · blau = Bildschirm schwarz · gold = Snapshot · Snap-Farbe = Bibliothek-Farbe/Snap · cyan = Musik-BPM · pink = Musik-Player. Im Beispielbild ist der grüne Balken einer „Funktion an/aus"-Aktion zu sehen.
- **Snapshot-Nummer**: bei Snapshot-Aktion erscheint unter der Beschriftung `[Snap N]`.
- **Gobo-Icon** oben rechts, wenn der Button (über Snap oder Szene) ein Gobo setzt.
- **Blaues Quadrat** oben rechts = eine MIDI-Note/CC ist zugewiesen.
- **`⌨`-Text** oben links = ein Tastatur-Hotkey ist zugewiesen.
- **Lila `+N`-Badge** oben links = N Zusatz-Aktionen sind hinterlegt.
- **Zeichen `+` / `−` / `◐` unten links** = die Taste schaltet einen **Modify-Effekt**; das Zeichen nennt seine Betriebsart: `+` Addieren (Bernstein), `−` Abziehen (Blau), `◐` Abdunkeln (Grau). Schaltet die Taste mehrere Modify-Effekte verschiedener Art, stehen mehrere Zeichen nebeneinander. Mit der Maus darüber erklärt ein Tooltip die Betriebsart. Mehr dazu: [Dimmer-Matrix, Abschnitt 5](../anleitung_dimmermatrix/ANLEITUNG_DIMMERMATRIX.md#5-modify-effekt-auf-laufende-effekte-addieren-abziehen-abdunkeln).

  ![Nahaufnahme dreier VC-Tasten: „Welle“ mit bernsteinfarbenem + (1), „Lücke + Dunkel“ mit blauem − und grauem ◐ nebeneinander (2), „Abdunkeln“ mit ◐ (3), jeweils unten links über dem grünen Aktions-Streifen](img/06_modify_zeichen_tasten.png)

Zustands-Rückmeldung beim Drücken/Laufen:

- **Gedrückt** (Maus oder MIDI/Taste): Kachel wird heller, dazu ein heller gelber Rahmen.
- **Funktion läuft** (Toggle-Pad): grüner Rahmen — bleibt an, solange der Effekt läuft, nicht nur während des Drucks.
- **Snap-Toggle aktiv**: dezent grüner Rahmen.
- **Musik-BPM aktiv**: cyaner Rahmen.
- **MIDI-Learn scharf**: orange Rahmen.

Bedienung (nur im Betrieb, d. h. „Bearbeiten" AUS):

- **Linke Maustaste drücken (halten)** = Aktion auslösen mit `press = True`. Bei Halte-Aktionen (Flash, „nur gehalten", Snap-Modus „Halten", „Alles Weiß") wirkt es nur, solange gedrückt.
- **Linke Maustaste loslassen** = `press = False` (beendet Flash/Hold; bei Toggle ohne Wirkung).
- **Lang gedrückt halten (ca. 500 ms)** = öffnet bei Aktion „Funktion an/aus" oder „Effekt-Aktion (Live)" mit gebundenem Effekt den **Live-Mini-Editor** (Werte werden erst beim Klick auf „Anwenden" gesendet). Nur aktiv, wenn die Option **Long-Press** gesetzt ist; kurzer Tap bricht den Timer ab. Bei „Flash" bewusst nicht verfügbar (kollidiert mit dem Halten).
- Ist **Touch-Lock** aktiv, ignoriert der Button Maus/Touch (reine Anzeige); MIDI/APC steuert weiter.

Im **Bearbeiten-Modus** dient die linke Maustaste zum Verschieben/Skalieren; Doppelklick öffnet die Einstellungen; Rechtsklick öffnet das Kontextmenü (Einstellungen, MIDI Lernen, Taste zuweisen, Bank, Löschen, Farben).

## Einstellungen

![Einstellungen](img/dialog_VCButton.png)

Der Dialog blendet je nach gewählter **Aktion** nur die passenden Felder ein. Beschriftung, Aktion, MIDI-Bindung und APC-Pad-Anzeige sind immer sichtbar.

| Einstellung | Bedeutung | Werte/Optionen |
| --- | --- | --- |
| Beschriftung | Text auf der Kachel | Freitext |
| Aktion | Was der Button beim Drücken tut | siehe Aktions-Tabelle unten |
| Executor-Slot / Function-ID | Ziel-ID: Funktions-ID (Effekt/Chase/Szene) bzw. bei den Executor-Aktionen der **0-basierte Executor-Index der aktiven Playback-Page** (0 = Ex 1, 9 = Ex 10 – nicht die Playback-Seite) | Zahl, leer = keins |
| Funktion/Chase (Name) | Funktion per Name wählen; füllt das ID-Feld automatisch | Dropdown aller Funktionen `Name [Typ #ID]`; `(nach ID/Slot oben)` = manuell |
| Weitere Ziel-IDs | Zusätzliche Funktions-IDs, die mit umgeschaltet/geflasht werden (als Gruppe) | Komma-getrennte IDs (nur Funktion an/aus & nur gehalten) |
| Steuert | Lesbare Liste der gesteuerten Funktionen nach Namen; hat beim Speichern Vorrang. Erste Zeile → Haupt-ID, Rest → weitere IDs | Zeilen per Dropdown wählen, mit `✕` entfernen, `+ Funktion/Effekt hinzufügen` |
| Hinweis | Gelbe Zeile gleich unter **Aktion**, nur bei **Funktion an/aus** und **Funktion (nur gehalten)**: erscheint, wenn eine andere Taste oder ein Effekt-Fader an denselben Geräten denselben Baustein steuert — Dimmer, Farbe, Bewegung oder Gobo. Sie nennt den anderen Effekt und wer gewinnt (höhere Stufe; bei gleicher Stufe der zuletzt gestartete). Ein Fader zählt immer mit; fehlt bei ihm der Haken „bei 0 wirklich stoppen“, steht dabei: „Ein Fader hält „…“ auch bei 0 am Laufen — der Effekt belegt die Geräte dann weiter.“ Tasten, die direkt im selben Solo-Frame liegen, schalten sich gegenseitig aus und melden sich untereinander nicht — gegen Tasten und Fader außerhalb weiterhin. Farbe gegen Dimmer ist keine Überschneidung. Reine Auskunft, ändert und sperrt nichts. Siehe [Wer gewinnt?](../anleitung_prioritaeten/ANLEITUNG.md#7-hinweis-bei-überschneidungen) | Nur Anzeige. Zuerst die Effekte, gegen die die Taste verliert (immer ausgeschrieben), dann gleiche Stufe, dann die, gegen die sie gewinnt; nach drei Treffern eine Restzeile `… und n weitere Überschneidungen: …`. Der Tooltip zeigt die vollständige Liste |
| Snapshot | Welcher gespeicherte Snapshot abgerufen wird | Dropdown `N: Name`, `(keiner)` |
| Bibliothek-Farbe/Snap | Welcher Snap (Farbe/Look) aus der Show-Bibliothek gesetzt wird | Dropdown `Ordner/Name`, `(keiner)` |
| Tasten-Modus (Snap) | Verhalten des Bibliothek-Snaps | `Umschalten (an/aus)` · `Setzen (bleibt)` · `Halten (nur gedrückt)` |
| Dimmer (Snap) | Haken **übersteuert laufende Dimmer-Effekte**. Aus (Vorgabe): Treibt ein laufender Effekt den Dimmer einer Lampe, behält er ihn — der Dimmer-Wert des Snaps wird dort übergangen. An: Solange die Taste aktiv ist, gewinnt der Dimmer-Wert des Snaps an seinen Lampen (Blinder, Strobe Weiß); danach läuft der Effekt weiter. Nur der Dimmer von Lampen mit eigenem Dimmer-Kanal, die Farbe bleibt unberührt. Siehe [Wer gewinnt?](../anleitung_prioritaeten/ANLEITUNG.md) | Haken an/aus |
| Effekt-Aktion (EffectAction) | Welche Live-Aktion der gebundene Effekt ausführt | siehe Effekt-Aktionen unten; bei gebundenem Effekt zusätzlich dessen eigene Aktionen |
| Gruppe (SelectGroup) | Fixture-Gruppe, die in den Programmer gewählt wird | Dropdown vorhandener Gruppen, editierbar |
| Laser-Muster (Palette) | **Pflichtfeld für die Aktion `Laser-Muster abrufen`** — welches gespeicherte Muster der Button abruft. Ohne Auswahl tut der Button beim Drücken **nichts** (stilles No-Op). Muster legst du im Programmer-Tab „Laser" per *Muster speichern* an, siehe [Laser-Anleitung](../anleitung_laser/ANLEITUNG_LASER.md) | Dropdown der gespeicherten Laser-Muster, editierbar (Name tippbar) |
| Tempo-Bus | Auf welchen benannten Tempo-Bus Tap/Sync/Scharfschalten wirkt | `(aktiver/Default-Bus)` · `Bus A` · `Bus B` · `Bus C` · `Bus D` |
| Live-Edit-Slot | Freitext-Name; der gestartete Effekt wird zum Bearbeitungsziel dieses Slots. Fader/Farb-Kacheln mit gleichem Slot bearbeiten ihn (quadrantenweise exklusiv) | Freitext (z. B. `MH`, `MX`) |
| Exklusiv | Beim Start alle anderen laufenden Funktionen stoppen (Solo) | Checkbox (nur Funktions-Aktionen) |
| Geräte-Solo | Beim Start nur Effekte stoppen, die DIESELBEN Geräte benutzen (auch aus anderer Bank); andere Geräte laufen weiter | Checkbox (nur Funktions-Aktionen) |
| Programmer leeren | Vor dem Start den Programmer leeren (manuelle Farben/Snaps haben sonst Vorrang und überdecken den Effekt) | Checkbox (nur Funktions-Aktionen) |
| MIDI-Typ | Art der MIDI-Nachricht | `note_on` · `cc` |
| MIDI-Kanal (0=alle) | MIDI-Kanal | 0–16 (0 = `Alle`) |
| Note / CC (-1=keine) | Note- bzw. CC-Nummer | -1–127 (-1 = `keine`) |
| Pad-Stil | Darstellung auf einer APC-Pad-Matte | `Spiegel (Effekt-Farbe)` · `Feste Farbe` · `Pulsieren` · `Zwei Farben im Wechsel` · `Dauer-Welle` |
| 2. Pad-Farbe (Wechsel) | Zweite Farbe für Pad-Stil „Zwei Farben im Wechsel" | Farb-Picker (RGB) |
| Zusatz-Aktionen | Weitere Aktionen, die beim Druck nach der Primär-Aktion ausgeführt werden (mit optionaler Verzögerung) | `Mehrfach-Aktionen… (N)` öffnet den Editor |
| Long-Press | Lang drücken öffnet im Live-Modus den Effekt-Editor (deferred apply) | Checkbox (nur Funktion an/aus & Effekt-Aktion) |

### Alle Aktionen (Klartext)

| Aktion (Dropdown) | Was passiert |
| --- | --- |
| Funktion an/aus | Schaltet die gebundene(n) Funktion(en) um: läuft irgendeine, werden alle gestoppt, sonst alle gestartet. Beachtet Exklusiv / Geräte-Solo / Programmer leeren / Live-Edit-Slot |
| Funktion (nur gehalten) | Startet die Funktion(en) beim Drücken, stoppt sie beim Loslassen (Flash auf Effekt-Ebene) |
| Effekt-Aktion (Live) | Löst eine Live-Aktion auf dem gebundenen bzw. aktiven Effekt aus (siehe Effekt-Aktionen) |
| Gruppe auswählen | Wählt die Fixtures der angegebenen Gruppe in den Programmer (Live-Auswahl per Pad/MIDI) |
| Pop-up-Feld öffnen/schließen | Öffnet das gewählte Pop-up-Feld über der Konsole; derselbe Druck schließt es wieder. Die Taste leuchtet, solange das Feld offen ist — siehe [Container → Pop-up-Tasten](17_container.md#pop-up-tasten) |
| Bibliothek-Farbe/Snap | Setzt einen Snap (Farbe/Look) aus der Show-Bibliothek in den Programmer; Verhalten je nach Tasten-Modus (Umschalten/Setzen/Halten) |
| Snapshot abrufen | Schreibt die Werte des gewählten Snapshots in den Programmer |
| Programmer leeren (Clear) | Leert den Programmer (gibt manuelle Farben/Snaps frei) |
| Alles stoppen | Stoppt alle Executors/Playbacks (`stop_all`) |
| Effekte stoppen (Tempo bleibt) | Stoppt alle laufenden Effekt-Funktionen; Tempo/BPM bleiben unverändert (Pause/Effekt-Stop) |
| Blackout | Schaltet Blackout an, solange gedrückt (Moment-Override) — alles auf 0, nur Position/Gobo/Optik von Moving Heads mit Dimmer bleiben stehen; Nebel ganz auf 0, Laser auf den Aus-Wert ihres Profils (nicht immer 0, s. u.). Steht der Blackout schon (Knopf oben rechts oder eine andere gehaltene Taste), bleibt es beim Loslassen dunkel: die Taste nimmt nur zurück, was sie selbst gesetzt hat. Mit **Blackout-Ziel** nur die gewählten Geräte/Gruppen (s. u.) |
| Bildschirm schwarz (VJ) | Macht Bildschirme und Beamer schwarz, Lampen bleiben unberührt. **Bildschirm:** alle (auch später angelegte) oder ein bestimmter. **Tasten-Modus:** *Einrasten* (Druck = schwarz, nächster Druck = wieder an) oder *Nur gehalten* (schwarz, solange gedrückt). Jede Taste nimmt nur ihr eigenes Schwarz zurück; Taste löschen oder Show laden gibt es frei. Blauer Balken, leuchtet, solange sie schwarz hält. Alle auf einmal auch per **Strg+Umschalt+B** |
| Clip starten / Look starten / ⚡ Jetzt / Bildschirm weiß / Stotter (VJ) | Bedienung des Visual Deck aus der Konsole. **Clip starten:** Platz der Clip-Bank auf Bildschirm/Bereichen (leer = alle), startet auf dem nächsten Fang (Gate-Clip nur solange gedrückt, Toggle stoppt beim zweiten Druck); *sofort* = ⚡ Jetzt. **Look starten:** Spalte und Seite wie ▶ im Visual Deck. **Weiß/Stotter** wirken nur gehalten, Loslassen stellt den Vorzustand her. Nur Programmer-Werte am Bildschirm; BLACKOUT und Bildschirm schwarz gewinnen. Mehr: [Clip-Launcher](26_clip_launcher.md) |
| Bildschirm-Palette (VJ) | Ruft eine gespeicherte **Bildschirm-Palette** ab (angelegt im Programmer-Reiter „Bildschirm“ oder im Visual Deck). **Bildschirm** und **Bereiche** (leer = alle, auch Bildschirme ohne Clip-Modus — fehlende Kanäle bleiben aus), *sofort* = Clip-Wechsel ohne Fang. Schreibt nur Programmer-Werte der Bereiche, nie den Master; BLACKOUT und Bildschirm schwarz gewinnen. Antippen, kein Halten |
| Laser scharf/unscharf | Schaltet den Netzwerk-Laser-Ausgang scharf/unscharf (unscharf = Ausgabe geblankt) — LAS-10 |
| Laser NOT-AUS | Laser-Not-Aus: sofort dunkel + entwaffnen. Die Taste löst nur aus — gelöst wird mit dem Knopf **LASER NOT-AUS** oben rechts im Hauptfenster (Rückfrage) |
| Laser-Muster abrufen | Ruft ein gespeichertes Laser-Muster (Muster-Palette) ab — LAS-18 |
| Alles Weiß (gehalten) | Blitzt die gebundene (hochpriore) Weiß-Szene, solange gedrückt; beim Loslassen zurück |
| Freeze (BPM einfrieren) | Friert das Tempo ein — alle Buses + globaler Leader auf 0 (Toggle); bus-gekoppelte Effekte halten ihre Position |
| Auto-Sync an/aus | Schaltet Auto-Sync um: neu startende bus-gekoppelte Effekte starten phasengleich am gemeinsamen Beat-Raster |
| Tap-Tempo | Tippt das globale Tempo (Tap-Tempo); beat-basierte Effekte folgen der so gesetzten BPM |
| Musik-BPM | Schaltet das Mithören an/aus — genau wie eine Auswahl in der **Quelle**-Liste des BPM-Managers, die Liste springt mit. **An:** die zuletzt gewählte Audio-Quelle (PC-Audio oder Eingang, sonst PC-Audio Systemstandard) und **Auto**, ein laufender OS2L-Server geht aus. **Aus:** zurück zur zuletzt gewählten anderen Quelle (OS2L, Lied-Analyse oder Aus) |
| BPM +1 (Nudge) | Zieht das Tempo um +1 BPM nach (wechselt zu MANUAL) |
| BPM -1 (Nudge) | Zieht das Tempo um -1 BPM nach (wechselt zu MANUAL) |
| BPM-Modus AUTO/MANUAL | Schaltet die Betriebsart zwischen AUTO und MANUAL um |
| Tap-Tempo (Bus) | Tap-Tempo auf den gewählten benannten Tempo-Bus |
| Sync (Bus) | Re-ankert den Bus und setzt den Downbeat („jetzt ist die Eins") |
| Bus scharf schalten | Schaltet den gewählten Bus scharf (`armed_bus_id`) für Pads/MIDI |
| Musik: Play/Pause | Wiedergabe des Musik-Players umschalten |
| Musik: Nächstes Lied | Nächster Titel im Musik-Player |
| Musik: Voriges Lied | Vorheriger Titel im Musik-Player |
| Executor: Umschalten (Go) | Drückt „Go" auf dem Executor im angegebenen Slot der aktiven Page (Slot 0 = Ex 1) |
| Executor: Flash | Hält „Flash" auf dem Executor-Slot, solange gedrückt |

### Effekt-Aktionen (für „Effekt-Aktion (Live)")

| Aktion | Bedeutung |
| --- | --- |
| Nächste Farbe | Zur nächsten Farbe der Effekt-Palette |
| Vorherige Farbe | Zur vorherigen Farbe |
| Farbe hinzufügen | Eine Farbe zur Palette hinzufügen |
| Farbe entfernen | Eine Farbe aus der Palette entfernen |
| Farbe an/aus | Aktuelle Farbe ein-/ausschalten |
| Richtung umkehren | Laufrichtung umkehren |
| Bounce an/aus | Bounce-Modus umschalten |
| Einfrieren an/aus | Effekt einfrieren/freigeben |
| Zufall neu würfeln (Random/EFX) | Zufallswerte neu seeden |
| Live-Overrides löschen | Manuelle Live-Übersteuerungen zurücksetzen |
| Live-Werte übernehmen | Live-Werte fest übernehmen |
| Tap-Tempo | Effekt-internes Tap-Tempo |

> Mehrfach-Aktionen, Pad-Stile (APC), Exklusiv/Geräte-Solo und Long-Press lassen sich beliebig kombinieren — so wird ein Button zum Pad mit mehreren Wirkungen.

## Blackout mit Ziel (VCB-11)

Bei der Aktion **Blackout** zeigt der Dialog die Liste **Blackout-Ziel**. Bleibt sie leer, ist die Taste der globale Blackout wie bisher. Steht dort nur eine **leere Zeile** – angelegt, aber kein Gerät und keine Gruppe gewählt –, fragt LightOS beim **OK** nach (**Blackout ohne Ziel?**), statt die Taste still zum globalen Blackout zu machen; mit **Nein** bleibt der Dialog offen. Mit **+ Gerät/Gruppe hinzufügen** lassen sich einzelne Geräte und/oder Fixture-Gruppen eintragen — dann schaltet die Taste, solange sie gedrückt ist, **nur diese** dunkel; alles andere läuft weiter. Es gilt dieselbe Regel wie beim globalen Blackout: Dimmer, Farbe und Intensität gehen auf 0, Pan/Tilt/Gobo/Optik von Lampen mit Dimmer bleiben stehen, Lampen ohne Dimmer und Nebel gehen ganz auf 0. **Laser** bekommen den **Aus-Wert aus ihrem Geräteprofil** (nicht immer 0), ihre übrigen Kanäle gehen auf 0; kennt das Profil keinen Aus-Wert, strahlt ein Laser womöglich weiter (Einzelheiten, auch zum Laser-NOT-AUS: [Laser-Anleitung](../anleitung_laser/ANLEITUNG_LASER.md#blackout-ziel-blackout-und-not-aus)).

**So richtest du sie ein** (die Bilder zeigen die Doku-Demo-Show aus [Anleitungsbilder aus dem Code erzeugen](../ANLEITUNGSBILDER.md) mit der Gruppe „PAR links“ = PAR 1–4): **Bearbeiten** einschalten, eine Taste anlegen und doppelt anklicken.

![Button-Einstellungen mit Blackout-Ziel](img/01_blackout_ziel_dialog.png)

1. **Aktion:** auf **Blackout** stellen. Erst dann erscheint die Liste **Blackout-Ziel**.
2. Die Liste **Blackout-Ziel** — hier mit der Gruppe „PAR links“ und dem einzelnen Gerät „Wash 1“ (dahinter die Geräte-Nummer `[#9]`). Mit **×** nimmst du einen Eintrag wieder heraus.
3. **+ Gerät/Gruppe hinzufügen** hängt eine Zeile an; im Auswahlfeld stehen erst alle Gruppen („Gruppe: …“), dann alle gepatchten Geräte („Gerät: …“). Gruppen und einzelne Geräte lassen sich mischen. Liegt eine Gruppe in einem Ordner, steht er in Klammern dahinter („Gruppe: PARs  (Front)“) — so bleiben zwei gleichnamige Gruppen unterscheidbar.
4. **OK** übernimmt die Einstellung.

Zwei Tasten nebeneinander — eine mit Ziel, eine ohne:

![Zwei Blackout-Tasten in der Virtual Console](img/02_blackout_tasten.png)

1. **Blackout Links** — Ziel „PAR links“ + „Wash 1“: nur PAR 1–4 und Wash 1 gehen dunkel, solange du drückst.
2. **Blackout alles** — Ziel leer: der globale Blackout, wie der Knopf **BLACKOUT** oben rechts, aber nur solange gedrückt.

Beide tragen unten den roten Balken der Blackout-Aktion. Was „Blackout Links“ bewirkt, zeigt der DMX-Monitor (Sektion **E/A**, Reiter **DMX Monitor**), während die Taste gedrückt ist — PAR 1–4 standen vorher auf Rot, PAR 5–8 auf Blau, alle voll:

![DMX-Monitor, während „Blackout Links“ gedrückt ist](img/03_blackout_links_monitor.png)

1. PAR 1–4 (Kanäle 1–16): Dimmer und Farbe auf 0.
2. PAR 5–8 (Kanäle 17–32): leuchten unverändert weiter.

Wash 1 (ab Kanal 41) war im Bild ohnehin aus; bei ihm ginge nur der Dimmer auf 0, Pan und Tilt (128) bleiben stehen.

Als Ablauf — vorher, gedrückt, losgelassen; hier ist auch der Dimmer beider Washes voll, rechts oben der Ausschnitt der Virtual Console:

![Ablauf: „Blackout Links“ drücken und loslassen, DMX-Monitor](img/04_blackout_links_ablauf.gif)

1. Die Taste **Blackout Links** — im mittleren Bild gedrückt.
2. PAR 1–4 (Kanäle 1–16) gehen auf 0, solange die Taste gehalten wird, und sind nach dem Loslassen sofort wieder hell.
3. Der Dimmer von Wash 1 (Kanal 43) ebenso; Wash 2 (Kanal 50) leuchtet durchgehend weiter.

Derselbe Ablauf im 3D-Visualizer, von vorn auf die Bühne gesehen — PAR 1–4 links rot, PAR 5–8 rechts blau, darüber die beiden Washes:

![Ablauf: „Blackout Links“ im 3D-Visualizer](img/05_blackout_links_3d.gif)

1. Die Taste **Blackout Links** — im mittleren Bild gedrückt: PAR 1–4 und Wash 1 werden dunkel, PAR 5–8 und Wash 2 leuchten weiter. Wash 1 bleibt dabei in seiner Position stehen, nur das Licht geht aus.

- **Gruppen** werden zur Laufzeit aufgelöst: wird die Gruppe geändert (Gruppen-Ansicht oder Live View), folgt auch eine gerade gehaltene Taste. Enthält die Gruppe nur einzelne **Köpfe** eines Mehrkopf-Geräts (z. B. Kopf 2 und 3 einer Pixelbar), gehen nur diese Köpfe dunkel; gemeinsame Kanäle wie ein Master-Dimmer bleiben — wie beim Submaster pro Kopf. Alle Köpfe zusammen zählen als ganzes Gerät.
- **Mehrere Tasten** überlagern sich: lässt man eine los, bleiben die Geräte der anderen dunkel.
- **Loslassen, Taste löschen, Bank wechseln, Show laden** geben den Teil-Blackout frei — es bleibt nichts hängen. Wechselt nur die Hauptansicht oder wird das Fenster minimiert, während ein MIDI-Pad gehalten ist, bleibt es dunkel (wie beim globalen Blackout).
- DMX-Monitor und Visualizer zeigen den Teil-Blackout wie den globalen. Der Laser-NOT-AUS bleibt unabhängig davon die letzte Ebene.
- Eine Gruppe ist über ihre **Nummer** gemerkt, nicht über ihren Namen: Umbenennen ändert das Ziel nicht, und zwei gleichnamige Gruppen (etwa „PARs“ in den Ordnern „Front“ und „Back“) sind zwei verschiedene Ziele.
- Die Taste merkt sich dazu, **welche** Gruppe gemeint ist — ihre Kennung, ihren Namen und ihren Ordner. Gibt es diese Gruppe nicht mehr (gelöscht, oder das VC-Layout wurde in eine andere Show geladen, in der dieselbe Nummer einer anderen Gruppe gehört), ist das Ziel **verloren**: die Taste schaltet dafür nichts dunkel und wird nicht zum globalen Blackout. Sie trägt dann einen rot gestrichelten Rahmen mit ⚠ (der Tooltip nennt die Gruppe), beim Drücken steht ein Hinweis in der Statusleiste, und in der Liste **Blackout-Ziel** steht „Gruppe: … — verloren (gelöscht oder aus einer anderen Show), bitte neu wählen“. Eine neu angelegte Gruppe übernimmt das Ziel **nie** — auch nicht, wenn sie dieselbe Nummer bekommt, genauso heißt und im selben Ordner liegt: gelöscht und neu angelegt ist eine andere Gruppe. Nur bei Zielen aus sehr alten Layouts, die noch keine Kennung tragen, entscheiden Name und Ordner. **Datei → Show prüfen & reparieren…** listet Tasten mit verlorenem Ziel auf.
- Gespeichert wird das Ziel in der Show (`blackout_fids`, `blackout_group_ids`, je Gruppe dazu Kennung, Name und Ordner in `blackout_group_refs`); ältere Layouts ohne diese Felder laden als globaler Blackout. Layouts aus früheren Versionen trugen Gruppen-**Namen** (`blackout_groups`) und wirken unverändert weiter. Beim Öffnen der Einstellungen wird ein solcher Name zur Nummer, wenn genau eine Gruppe so heißt; heißen mehrere so, steht „mehrdeutig — bitte neu wählen“ dabei.

## Bild auf der Taste (Galerie und Momentaufnahme aus 3D)

Im **Bearbeiten-Modus** Rechtsklick auf die Taste → **„Hintergrundbild wählen…"**. Der Dialog zeigt die eingebauten Grafiken nach Reitern geordnet; ein Klick übernimmt sie. **„Eigene Datei…"** nimmt ein eigenes Bild (PNG, JPG, GIF, WebP, BMP). **„Hintergrundbild entfernen"** im selben Menü nimmt es wieder weg.

**„Aus 3D-Ansicht aufnehmen"** (VCG-02) macht ein Bild der Lichtkegel, so wie sie gerade im 3D-Visualizer zu sehen sind — die Taste zeigt dann, was ihre Funktion auf der Bühne tut:

1. Den **3D-Visualizer** öffnen und die **Funktion der Taste starten** (Taste drücken, Snap aufrufen …), bis die Kegel so stehen, wie die Taste es zeigen soll.
2. Im Bearbeiten-Modus an der Taste **„Hintergrundbild wählen…" → „Aus 3D-Ansicht aufnehmen"**.
3. Aus der Mitte des 3D-Bildes wird ein Ausschnitt im Format der Taste geschnitten, verkleinert (höchstens 256 px) und als Tastenbild gesetzt.

Ist kein 3D-Fenster offen, kommt die Meldung „Erst den 3D-Visualizer öffnen und die Funktion der Taste starten". Das Bild ist eine **Momentaufnahme**: es ändert sich nicht von selbst, wenn du die Funktion der Taste oder das Rig später änderst — dann einfach neu aufnehmen. Es wird wie jede Galerie-Grafik in der Show-Datei (`.lshow`) mitgespeichert und ist auf einem anderen Rechner wieder da.

## Bindung an einen Effekt

Bei den Aktionen **Funktion an/aus**, **Funktion (nur gehalten)** und **Effekt-Aktion (Live)** gilt der Button als effektgebunden. Gebunden wird über das Feld **Executor-Slot / Function-ID**, das Dropdown **Funktion/Chase (Name)** oder die **Steuert**-Liste (die bei Befüllung Vorrang hat). Gespeichert wird nur die `function_id` (plus optional weitere IDs); die eigentliche Live-Wirkung läuft über die gemeinsame Naht `src/core/engine/effect_live.py` (`do_action` für „Effekt-Aktion", `start`/`stop` für die Toggle-/Flash-Aktionen). Dieselbe Bindung nutzt auch MIDI.

Ohne gültige Bindung passiert nichts: Bei „Funktion an/aus"/„nur gehalten" ohne Ziel-ID bleibt der Druck wirkungslos; „Effekt-Aktion (Live)" ohne `function_id` greift auf den Effekt des **Live-Edit-Slots** zurück, sofern einer gesetzt ist.

Über **Live-Edit-Slot** wird der gestartete Effekt zum aktiven Bearbeitungsziel dieses Slots — Fader und Farb-Kacheln mit demselben Slot bearbeiten dann genau diesen Effekt (pro Quadrant exklusiv, ohne globales Stop-All).

### Sternchen „live bearbeitet" (UI-129)

Wurde der gebundene Effekt live verändert (Fader, Effekt-Aktion, Farb-Kachel, Live-Edit-Panel, MIDI …), zeigt der Button oben links ein kleines **gelbes Sternchen** mit dunklem Rand; der Tooltip bekommt den Zusatz „live bearbeitet". Das gilt nur für Buttons mit **genau einer** eigenen Funktion (Funktion an/aus, nur gehalten, Effekt-Aktion mit fester ID). Gruppen-Buttons und reine Bearbeitungs-Tasten über einen Live-Edit-Slot (ohne eigene Funktion) zeigen keins. Liegen dort schon das Tastenkürzel oder „+n", rutscht der Stern darunter; reicht die Beschriftung in die Ecke, weicht er nach unten rechts aus. Er verschwindet bei **Reset Live**, bei **Commit** (Übernahme als neuer Stand) und beim Laden einer Show. Gespeichert wird nichts davon. Mehr dazu in [LIVE_EDIT.md](../LIVE_EDIT.md).

## MIDI & Tastatur

Der Button unterstützt sowohl MIDI- als auch Tastatur-Zuweisung (beide Teach-Funktionen liefern `True`).

**MIDI** (Kontextmenü „MIDI Lernen…" oder die Felder im Dialog):

- **Typ** `note_on`: Note gedrückt (`data2 > 0`) = Druck, Note los (`note_off` oder `data2 = 0`) = Loslassen — so funktionieren Toggle UND Flash exakt wie an der Maus.
- **Typ** `cc`: absolut ausgewertet — Wert > 63 = gedrückt, sonst losgelassen.
- **Kanal** 0 = alle Kanäle. **Note/CC** -1 = keine Bindung.
- APC-Tasten werden als `note_on`, Fader als `cc` interpretiert.
- **„LED am Pult zeigt den Zustand“** (MIDI-18, nur `note_on` mit festem Kanal): Leuchtet die Taste in LightOS, schickt LightOS dieselbe Note mit Wert 127 an das Pult, sonst 0 — so zeigen die Tasten-LEDs eines Mackie-Control-Pults (X-Touch, MCU) den Zustand. Gesendet wird über den MIDI-Ausgang aus E/A → MIDI. Beim Beenden von LightOS gehen die LEDs aus, bevor der Ausgang geschlossen wird.

**Tastatur** (Kontextmenü „Taste zuweisen…"): Ein Hotkey (z. B. `Ctrl+F5`) wird wie eine MIDI-Note behandelt — Tastendruck = `note_on`, Loslassen = `note_off`. Damit arbeiten Toggle und Flash identisch zur MIDI-Steuerung.

## Tipps & Fallen

- **Effekt unsichtbar?** Manuelle Farben/Snaps im Programmer haben Vorrang und überdecken den Effekt. Setze **Programmer leeren**, damit der Effekt durchkommt.
- **Effekt aus einer anderen Bank überschreibt mit:** Nutze **Geräte-Solo** statt **Exklusiv** — dann wird nur der alte Effekt auf denselben Strahlern abgelöst, andere Geräte laufen weiter.
- **„Funktion (nur gehalten)" vs. „Effekt-Aktion (Live)":** Bei Flash entfällt Long-Press bewusst, weil Halten mit dem Flash kollidiert. Für den Live-Editor „Funktion an/aus" oder „Effekt-Aktion" verwenden und **Long-Press** aktivieren.
- **Toggle-Rückmeldung:** Ein „Funktion an/aus"-Pad bleibt grün umrandet, solange sein Effekt läuft — auch ohne Druck. So erkennst du den echten Laufzustand.
- **Bibliothek-Snap-Modus** bestimmt das Tastenverhalten: „Setzen" bleibt aktiv (kein Zurücknehmen), „Halten" wirkt nur gedrückt, „Umschalten" merkt sich die vorherigen Programmer-Werte und stellt sie beim Aus wieder her.
- **Unbekannte gespeicherte Aktion** (z. B. aus einer neueren Version) fällt beim Laden sicher auf „Toggle" zurück, statt das Widget zu verlieren.
- **Tap-Tempo/Musik-BPM** wirken global; **Tap-Tempo (Bus)/Sync (Bus)/Bus scharf** wirken nur auf den gewählten benannten Bus.
