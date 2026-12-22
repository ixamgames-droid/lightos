# 3D-Visualizer: Bühne bauen & Fixtures hängen

Diese Anleitung zeigt **Schritt für Schritt**, wie im LightOS-3D-Visualizer eine Bühne
gebaut wird (Traversen, Stützen, Plattform, Rückwand), wie Geräte daran gehängt werden,
wie du die Kamera führst und wie du die Darstellung der Lichtstrahlen einstellst.

Die Bilder zeigen die Doku-Demo des Bild-Werkzeugs: acht PARs an einer Front-Traverse,
zwei Wash- und zwei Spot-Moving-Heads an einer Back-Traverse, eine LED-Leiste vorn auf
der Bühnenkante. Die Schritte gelten für jede Show mit gepatchten Geräten. Die Bilder
entstehen aus dem Code am echten Bildschirm
(`tools/anleitungsbilder/szenen_3d_buehne.py`, siehe
[Anleitungsbilder](../ANLEITUNGSBILDER.md)).

![3D-Visualizer mit Doku-Bühne: Traversen, Stützen, PARs und Moving Heads im Nebel](img/01_uebersicht.png)

1. **Ansicht** — „3D Perspective" oder „2D Top-Down" (Taste `V`).
2. **Modus** — „Ansehen" oder „Bauen" (Taste `E`).
3. **Bühne** — welche gespeicherte Bühne geladen ist; daneben **Speichern**, **Neu**,
   **Löschen**.
4. **Reiter** — **Fixtures** (Geräte), **Bühne** (Bühnen-Elemente), **Einstellungen**
   (Darstellung). Im Bild ist PAR 1 gewählt (oben in der Ansicht „Selektion: FIXTURE
   x1“); darunter zeigt **Position & Ausrichtung** seine Werte: Er hängt mit `Y=5.6`
   an der Front-Traverse.

## Vorbereitung

1. Show mit gepatchten Geräten öffnen.
2. Menü **Visualizer → 3D Visualizer öffnen**. Das Fenster öffnet sich neben dem
   Hauptfenster; beim ersten Öffnen dauert es einige Sekunden, bis die 3D-Szene steht.
   Alle gepatchten Geräte stehen im Reiter **Fixtures** in der Liste, z. B.
   `[X] [001] PAR 1 (par)`. Geräte, die in der 2D-Bühne (Sektion **Bühne**) schon
   eine Lage haben, erscheinen sofort im Raum. Die Statuszeile unten zählt mit:
   „13 Fixture(s) in Szene | 8 Bühnen-Elemente".

> **Rechner ohne Grafikbeschleunigung (VIZ-115):** Beim Start prüft LightOS unter Linux
> in einem kurzen Testprozess, ob die Grafik WebGL kann. Geht es nur ohne Beschleunigung,
> öffnet sich die 3D-Ansicht mit Software-Grafik (langsamer, Qualitätsstufe automatisch
> niedrig) und die Statuszeile sagt das. Geht es gar nicht, bleibt die 2D-Bühne stehen und
> eine Meldung erklärt den Grund — die App läuft weiter. Schalter für Fachleute:
> `LIGHTOS_3D_PROBE=0` (keine Prüfung), `LIGHTOS_3D_ERZWINGEN=1` (3D trotzdem laden).

## Ansehen und Bauen

Der Visualizer hat **zwei Modi**:

- **Ansehen** — nichts ist anfassbar; Ziehen mit der Maus dreht die Kamera. Rechts
  oben in der 3D-Ansicht steht „ANSEHEN".
- **Bauen** — erst jetzt lassen sich Geräte und Bühnen-Elemente anfassen. *Welche*,
  entscheidet der Reiter rechts: **Fixtures** oder **Bühne**. Der orange Rahmen um die
  Ansicht zeigt beides an: „BAUEN · Fixtures" bzw. „BAUEN · Bühne".

Ein Klick auf einen Reiter schaltet den Modus **nicht** um. Wer im Ansehen-Modus nur
die Liste ansehen will, macht damit nichts versehentlich anfassbar. Im Bauen-Modus
hellt **Auto-Helligkeit** die Szene auf (siehe [Teil D](#teil-d--darstellung-reiter-einstellungen)).

### Rechte Spalte ein- und ausklappen

Zwischen der 3D-Ansicht und der Spalte mit den Reitern sitzt ein schmaler Knopf
über die ganze Höhe. Der Pfeil zeigt, was der Klick tut:

- **›** — „Rechte Spalte einklappen": die Spalte verschwindet, die 3D-Ansicht
  bekommt die volle Fensterbreite.
- **‹** — „Rechte Spalte ausklappen": die Spalte kommt in ihrer vorherigen Breite
  zurück.

Dasselbe macht die Taste `F9`. Wer die Trennleiste von Hand ganz nach rechts
zieht, klappt die Spalte genauso ein — der Knopf zeigt dann „‹". Zustand und
Breite merkt sich LightOS auf diesem Rechner, auch über einen Neustart. Die
3D-Ansicht läuft beim Umschalten weiter, Kamera und Auswahl bleiben.

Springt eine Taste auf einen Reiter der Spalte, während sie eingeklappt ist,
klappt die Spalte von selbst in der gemerkten Breite aus — sonst wechselte der
Reiter unsichtbar. `S` (Reiter „Bühne") tut das immer. `F` (Reiter „Fixtures")
tut es nur, solange der Fokus **nicht** in der 3D-Ansicht liegt: Dort heißt `F`
„Fit Auswahl" und rückt die Kamera auf die gewählten Geräte. Die Statuszeile
unten sagt dann, dass `F9` oder `S` die Spalte ausklappt.

## Teil A — Bühne bauen (Reiter „Bühne")

![Modus Bauen, Reiter Bühne: die Front-Traverse ist gewählt und gelb hervorgehoben](img/02_buehne_bauen.png)

1. **Modus → Bauen** stellen.
2. Reiter **Bühne** wählen (Taste `S`). Oben in der Ansicht erscheint das gelbe Banner
   „BÜHNE BEARBEITEN – Tippen=Auswählen | Ziehen=Verschieben | ↻ / 🗑 unten rechts";
   die runden Knöpfe unten rechts drehen bzw. löschen das gewählte Element.
3. **Element hinzufügen:** Boden / Floor · Plattform · Truss (horizontal) ·
   Truss/Stütze (vertikal) · Wand / Backdrop · LED-Wand · Lautsprecher ·
   Publikumsfläche · DJ-Booth, dazu die **Objekt-Bibliothek** (Biertischgarnitur · Stehtisch ·
   Bar / Theke · Podest mit Treppe · Mischpult-Tisch, s. unten). Ein neues Element erscheint sofort in der Szene und in
   der Liste „Bühnen-Elemente" darüber und ist gleich gewählt.
4. **Eigenschaften (Selektion):** Name, Position `X`/`Y`/`Z` (Mittelpunkt des
   Elements, in Metern), Größe `Breite (W)`/`Höhe (H)`/`Tiefe (D)`, Rotation und Farbe.
   Das gewählte Element leuchtet in der Szene gelb, oben steht z. B.
   „Selektion: TRASSE (horizontal) - Front-Traverse".

So entsteht die Bühne im Bild:

1. **Plattform (Bühnenboden):** „**+ Plattform**" legt eine Fläche von 6 × 0,4 × 4 m an.
   Im Bild: `Breite=11`, `Höhe=1`, `Tiefe=7`, `Y=0.5` (Mittelpunkt auf halber Höhe —
   die Oberkante liegt damit bei 1 m).
2. **Traverse:** „**+ Truss (horizontal)**" legt eine 4 m lange Traverse auf 8 m Höhe
   an. Im Bild die Front-Traverse: `X=0`, `Y=6`, `Z=2.5`, `Breite=12`; die
   Back-Traverse genauso mit `Z=-2.5`. Positiv `Z` ist vorn (zum Publikum).
3. **Werte eingeben:** Feld anklicken → `Strg+A` → Wert tippen. Der Wert gilt **schon
   beim Tippen**, das Element wandert sofort mit; ENTER oder TAB sind nicht nötig.
   Punkt und Komma gehen beide („5.7" und „5,7").
4. **Verschieben per Maus:** Element in der Szene anfassen und ziehen — es bewegt sich
   in der Bodenebene (`X`/`Z` ändern sich, die Felder ziehen mit). Die Höhe (`Y`)
   stellst du über das Feld ein.
5. **Stützen:** „**+ Truss/Stütze (vertikal)**" (4 m hoch). Über `X`/`Z` an die Enden
   der Traversen setzen — im Bild `X=±6`, `Z=±2.5`, `Höhe=6`, `Y=3` — ergibt zwei
   „Goalposts".
6. **Rückwand:** „**+ Wand / Backdrop**" hinter die Back-Traverse (`Z=-3.6`).

> **„Größe anpassen"** schaltet nur die Ziehgriffe am Element in der Szene ein (der Knopf
> wird gelb); die Größen-Felder bleiben dabei frei. **Element LÖSCHEN** entfernt das
> gewählte Element.

### Objekt-Bibliothek: Halle mit Biertischen, Bar, Podest (VIZ-68)

Unter „Element hinzufügen" gibt es je Möbel einen Knopf. Die Objekte haben reale
Standardmaße und lassen sich wie jedes Bühnenelement verschieben, drehen, in der Größe
ändern und einfärben (nur der Korpus — Beine und Gestelle bleiben metallfarben):

| Knopf | Standardmaß (B × H × T) | Hinweis |
|---|---|---|
| **+ Biertischgarnitur** | 2,20 × 0,76 × 1,30 m | Tisch 220 × 50 cm, zwei Bänke |
| **+ Stehtisch** | 0,80 × 1,10 × 0,80 m | runde Platte, Säule, Fußteller |
| **+ Bar / Theke** | 3,00 × 1,10 × 0,80 m | Gästeseite vorn (+Z) mit Fußreling; Strahler lassen sich draufstellen |
| **+ Podest mit Treppe** | 2,00 × 0,60 × 2,80 m | Treppe vorn mittig; Strahler lassen sich draufstellen |
| **+ Mischpult-Tisch** | 1,80 × 0,90 × 0,90 m | Tisch mit Pult-Aufsatz (FOH) |

**Mehrere auf einmal:** In den Zeilen **„Anzahl:" (Reihen × Spalten)** und **„Abstand:"**
darunter z. B. `2 × 3`, Abstand `1,00 m` einstellen, dann **„+ Biertischgarnitur"** → sechs Garnituren
im Raster, um den Standardplatz zentriert. Die ganze Reihe ist **ein** Undo-Schritt
(`Strg+Z` nimmt alle zurück). Danach springt die Anzahl von selbst auf `1 × 1` zurück.
Das Raster gilt nur für die Möbel oben — Böden, Trassen, Wände usw. entstehen immer einzeln.
Bei mehr als 200 Objekten auf einmal fragt LightOS nach (große Mengen machen die 3D-Ansicht langsamer).
Der Abstand geht bis 10 m; ein Raster, das über ±200 m hinausreichen würde, legt LightOS nicht an, sondern meldet es.
Gespeichert wird mit der Bühne ([Teil F](#teil-f--speichern)) — Typ, Lage, Größe und Farbe bleiben erhalten.

![Objekt-Bibliothek: 2 × 3 Biertischgarnituren, Bar, Podest mit Treppe, Stehtische](viz68_objekt_bibliothek.png)

### Eigene 3D-Datei importieren (STL, OBJ, DXF) (VIZ-67)

Unter „Element hinzufügen" öffnet **„Datei importieren…"** eine eigene 3D-Datei —
z. B. ein Möbel, eine Säule oder ein Hallen-Element aus einem CAD- oder 3D-Programm.

1. Datei wählen: **STL** (binär oder Text), **OBJ** oder **DXF** (siehe unten).
2. **Einheit** angeben, in der das Modell gezeichnet ist: Millimeter, Zentimeter, Meter, Zoll oder Fuß.
   CAD- und 3D-Druck-Dateien sind fast immer in Millimetern.
3. **Ausrichtung:** „Zeigt die Z-Achse nach oben?" — bei STL/CAD meist **Ja**, bei OBJ meist **Nein**
   (dann gilt Y als oben). Steht das Modell danach auf der Seite, einfach löschen und mit der
   anderen Antwort neu importieren.

Das Modell erscheint als **3D-Modell** in der Elementliste, steht auf dem Boden in der Mitte und
ist neutral grau. Es lässt sich wie jedes Bühnenelement verschieben, drehen, in der Größe ändern
(es wird dabei gestreckt), umbenennen und einfärben; `Strg+Z` nimmt den Import zurück.

**Eingebettet:** Die Form wird in die Bühne und in die `.lshow` gespeichert, nicht nur ein Pfad.
Die Show öffnet auch auf einem anderen Rechner vollständig, ohne die Originaldatei.

**Grenzen:** höchstens **20 MB** Dateigröße und **200.000 Dreiecke**; das Modell darf höchstens
120 m breit/tief und 30 m hoch werden. Ist ein Modell größer (zum Beispiel der Grundriss einer
großen Halle), nennt LightOS seine Größe und bietet an, es passend **zu verkleinern** — prüfen Sie
vorher, ob die Einheit stimmt. Ist eine Datei zu groß oder kaputt, meldet LightOS das und legt
nichts an. Materialien, Farben und Texturen
aus der Datei werden nicht übernommen. Strahler docken an importierten Modellen nicht an.

#### DXF-Zeichnungen (Hallenpläne aus dem CAD)

DXF-Dateien müssen im **Textformat (ASCII-DXF)** gespeichert sein; eine binäre DXF lehnt LightOS
mit einem Hinweis ab. Ablauf wie oben, mit drei Unterschieden:

- **Einheit:** Steht in der Datei eine Einheit (`$INSUNITS`), ist sie in der Abfrage schon
  vorgewählt („Die Datei gibt an: …"). Ohne Angabe ist Millimeter vorgewählt.
- **Keine Ausrichtungs-Frage:** In DXF zeigt die Z-Achse immer nach oben.
- **Linien als Wände?** Enthält die Zeichnung Linien (typisch für einen Hallenplan), fragt LightOS
  „Sollen die Linien als Wände hochgezogen werden?". **Nein** zeigt sie als flache Linien auf dem
  Boden — gut zum Ausrichten der Bühne auf dem Grundriss. **Ja** fragt die Wandhöhe in Metern ab und
  macht aus jeder Linie einen dünnen Wandstreifen. **Abbrechen** importiert nichts.

Übernommen werden Flächen (`3DFACE`, Polyface- und Polygon-Netze, `MESH`), Linien (`LINE`,
`LWPOLYLINE`, `POLYLINE`, Kreise und Bögen als kurze Strecken) und Blöcke über `INSERT`.
Texte, Bemaßungen, Schraffuren, Volumenkörper (`3DSOLID`) und Ähnliches werden weggelassen;
LightOS sagt nach dem Import, was nicht übernommen wurde. Für Linien gilt zusätzlich eine
Grenze von **200.000 Strecken**. Auch die Linien werden in die Show eingebettet.
glTF-Import ist nicht vorgesehen.

## Teil B — Geräte platzieren und hängen (Reiter „Fixtures")

![Modus Bauen, Reiter Fixtures: Spot 1 ist gewählt, Andocken ist an](img/03_geraet_platzieren.png)

1. **Gerät wählen** — in der Liste (`[X]` = im Raum, `[ ]` = noch nicht platziert) oder
   in der Szene antippen. Mehrere Geräte wählst du in der Liste mit `Strg`/`Umschalt`
   oder in der Szene mit einem Rahmen (mit der Maus; am Finger wählst du mehrere in
   der Liste). Am Touchscreen zeigt ein Tipp auf ein Gerät kurz dessen Namen und
   Position.
2. **Im Raum platzieren** setzt das gewählte Gerät in die Szene; **Entfernen** nimmt
   es wieder heraus. Schneller geht es per **Ziehen**: Gerät aus der Liste in die
   3D-Ansicht ziehen. Ein halbtransparenter Geist zeigt, wo es landet; färbt er sich
   **grün**, dockt es beim Loslassen an die Traverse darunter an. Ziehen wirkt nur im
   Bauen-Modus — im Ansehen-Modus zeigt der Mauszeiger, dass hier nichts abgelegt werden
   kann. Am Touchscreen setzt **langes Drücken** auf freie Fläche (nur im Bauen-Modus)
   das Gerät dorthin, so wie der Rechtsklick mit der Maus; auf einer Traverse dockt es an.
3. **Andocken** (Taste `D`): Ist es an, rasten Geräte beim Platzieren und Ziehen an Traversen
   ein (sie hängen darunter) bzw. stehen oben auf Plattform, Boden, Lautsprecher,
   Publikumsfläche oder DJ-Booth — und wandern mit, wenn du das Element verschiebst.
   Ist es aus, platzierst du frei auf fester Höhe. Die Statuszeile meldet den Zustand.
   **Moving Heads hängen kopfüber:** Ist ein Moving Head an eine horizontale Traverse
   angedockt, sitzt sein Sockel oben an der Unterkante der Traverse, Bügel und Kopf
   hängen frei darunter — der Strahl beginnt unter der Traverse, nicht in ihr. Pan und
   Tilt zeigen dabei in dieselbe Richtung wie vorher. Lösen (frei ziehen bei „Andocken
   aus", oder die Traverse löschen) stellt das Gerät wieder auf den Sockel. An Stützen
   und bei PARs, Leisten und anderen Geräten ohne Bügel ändert sich nichts.
   Der Sockel sitzt auch dann an der Unterkante, wenn die Höhe des Geräts nicht genau
   vom Andocken stammt (von Hand eingetragen, aus einer älteren Show, Traverse
   nachträglich dicker oder höher gemacht): bis 0,5 m unter der Unterkante rückt das
   Bild an die Kante, die gespeicherte Höhe bleibt, wie sie ist. Liegt das Gerät weiter
   weg, wird es bei seiner gespeicherten Position gezeichnet.
4. **Position & Ausrichtung** — die Felder des gewählten Geräts. Ist in der Liste kein
   Gerät gewählt, ist der Bereich gesperrt und heißt **„Position & Ausrichtung — kein Gerät
   gewählt“**. Ist das gewählte Gerät noch nicht im Raum, heißt er **„Position & Ausrichtung —
   Platzierungswerte“**: die Felder zeigen dann nicht die Lage eines Geräts, sondern die Werte,
   an die **Im Raum platzieren** es setzt.
   - **Unten an die Traverse:** `Y` = Unterkante der Traverse minus 0,25 m. Im Bild hängt
     Spot 1 an der Back-Traverse (`Y=6`, 0,3 m hoch): `Y=5.6`, `Z=-2.5`, `X` entlang
     der Traverse verteilen. Genau diese Höhe setzt auch das Andocken. Die Höhe allein
     macht ein Gerät aber nicht „hängend": nur ein **angedockter** Moving Head wird
     kopfüber gezeichnet. Wer `Y` von Hand einträgt, dockt danach einmal an (Andocken
     an, Gerät kurz auf die Traverse ziehen).
   - **Oben auf die Traverse:** `Y` knapp über die Traverse (z. B. `Y=6.5`).
   - **Seitlich:** an eine Stütze setzen (deren `X`/`Z`, mittlere `Y`) und mit **Drehen
     (Hochachse Y)** zur Seite ausrichten.
   - **Ausrichten:** **Drehen (Hochachse Y)**, **Kippen (auf/ab X)**, **Roll (seitlich
     Z)**. Moving Heads folgen zusätzlich live ihren Pan/Tilt-Werten.

Ist ein Gerät gewählt, zeigt die Szene oben die Werkzeugleiste **Bewegen · Zielen ·
Nachfahren** und am Gerät ein Gizmo: am Boden ziehen verschiebt in `X`/`Z`, die Pfeile
verschieben je Achse bzw. in der Höhe, die Ringe drehen (mit `Strg` frei, ohne Raster).
**Zielen** richtet gewählte Strahler auf einen angetippten Punkt aus — wie du das an den
echten Aufbau angleichst, steht in [Moving Heads einmessen](../anleitung_einmessen/ANLEITUNG_EINMESSEN.md).
Mehrere gewählte Geräte lassen sich über **⬄ Ausrichten** auf eine Linie legen,
gleichmäßig verteilen oder als Reihe, Raster oder Kreis anordnen.

### LED-Matrizen in ihrer Bauform

Eine Matrix aus dem **LED-Matrix-Assistenten** (Patch → **LED-Matrix…**) steht im 3D in
der Bauform und Größe aus ihrem Profil — Pixel Breite × Höhe, Fläche in cm, Bauform:

| Bauform | So sieht sie aus | Maße |
|---|---|---|
| **Panel / Kachel** | Gehäuse mit quadratischen Pixeln | Breite × Höhe = Fläche, 5 cm tief |
| **Pixel-Leiste / Stab** | flaches Profil ohne Rand | Breite × Höhe = Fläche, 2,5 cm tief |
| **LED-Vorhang** | je Pixel-Spalte eine Bahn, Pixel als Punkte, oben eine Schiene | Breite × Höhe = Fläche |
| **Ring** | Pixel rundum im Uhrzeigersinn ab oben, Zeile 1 außen | Breite = Außendurchmesser, Höhe = Breite des Pixel-Bands |
| **Säule / Zylinder** | Pixel rundum ab vorne nach rechts, Zeile 1 oben | Breite = Durchmesser, Höhe = Höhe |

- **Nummerierung wie in 2D:** Jedes Pixel sitzt im 3D an derselben Stelle wie in der
  Vorschau des Assistenten und in der Gruppe **„… · Matrix“** — mit Verdrahtung
  (Schlangenlinie) und Startecke.
- **Große Matrizen (mehrere Universen):** Jeder Teil („T1“, „T2“ …) ist ein eigenes
  Gerät, zeichnet seine Zeilen aber an ihrer Stelle in der **ganzen** Matrix. Setze
  alle Teile einer Matrix auf **dieselbe Position** (gleiche `X`/`Y`/`Z` und Drehung),
  dann setzt sich die Matrix von selbst zusammen.
- **Geräte ohne Assistenten-Angaben** (alle Panels aus der Bibliothek) sehen aus wie
  bisher. Ein Profil mit Bauform, aber ohne Fläche, bekommt 3 cm Pixelabstand.
- **Viele Pixel:** Alle Pixel eines Teils werden in einem Rutsch gezeichnet. Ein
  LED-Vorhang mit 40 × 80 Pixeln (20 Universen) braucht auf **Niedrig** gemessen etwa
  13 ms je Bild (leere Bühne 8 ms; vorher mit Einzel-Pixeln 57 ms). Auf Niedrig haben
  runde Pixel weniger Ecken, die Pixelzahl bleibt.

## Teil C — Kamera

![Kamera-Menü geöffnet, Ansicht von vorn](img/04_kamera.png)

Das Menü **⌖ Kamera** hält alles zur Kamera an einer Stelle:

- **Presets:** Top (von oben) · Front · Seite · Perspektive · Frei. Das Bild zeigt die
  Bühne nach **Front**.
- **Fit (alle)** rückt alle Geräte ins Bild, **Fit Auswahl (F)** nur die gewählten
  (`F` wirkt so, wenn die 3D-Ansicht den Fokus hat; sonst springt `F` auf den Reiter
  Fixtures).
- **Zurücksetzen** — Startansicht (auch: Doppel-Tipp in die Ansicht).
- **Kamera speichern…** fragt nach einem Namen. Gespeicherte Kameras gehören zur Show
  und stehen danach unten im Menü (`↦ Name`) zum Abruf.

Mit der Maus: Ziehen dreht, Mausrad zoomt; am Touchscreen drehst du mit einem Finger
und schwenkst/zoomst mit zwei.

## Teil D — Darstellung (Reiter „Einstellungen")

![Reiter Einstellungen: Render-Qualität, Szenen-Helligkeit und Strahl-Optionen](img/05_einstellungen.png)

1. **Render-Qualität — Stufe:** „Automatisch (empfohlen)" prüft beim Start die
   Grafikkarte (Name, sonst eine kurze Start-Messung) und wählt passend; „Hoch (Desktop-GPU)", „Niedrig (schwache/mobile
   GPU)" bzw. „Maximal (starke Desktop-GPU)" überschreiben das — Details und Tabelle in
   [Qualitätsstufe](#qualitätsstufe-tab-einstellungen--render-qualität). Niedrig rechnet ohne Kantenglättung, mit weniger Auflösung,
   Schatten und Kegeldetail — flüssiger auf schwachen Chips. Die Wahl gilt für diesen
   Rechner, nicht für die Show; die Szene lädt danach neu.
2. **Szenen-Helligkeit:** Grundlicht der Szene. Niedrig = dunkel, Strahlen gut sichtbar;
   hoch = Bühne gut sichtbar zum Bauen. Schnellwahl Konzert (10 %) · Standard (20 %) ·
   Probe (50 %) · Bearbeiten (75 %) · Vollhell (100 %). **Auto-Helligkeit im
   Bauen-Modus** springt beim Wechsel auf Bauen auf 65 % und zurück auf 20 % im
   Ansehen-Modus. Der ☀-Regler in der Werkzeugleiste ist derselbe Regler.
3. **Strahlen:**
   - **Beam Opacity** — wie deckend die Lichtkegel sind (im Bild 35 %).
   - **Max. Strahllänge** — deckelt die sichtbare Länge der Kegel (0 = aus). Hilft bei
     waagerecht oder nach oben zeigenden Köpfen, deren Strahl nie auf den Boden trifft.
     Ändert nichts an der DMX-Ausgabe.
   - **Verlauf entlang des Strahls:** Jeder Lichtkegel ist an der Linse am hellsten und
     wird zum Boden hin schwächer, wie Licht im Dunst. Ganz verschwindet er nicht: Am
     Ende bleibt etwa ein Viertel, damit du siehst, wo der Strahl auftrifft. Das gilt auf
     jeder Qualitätsstufe.

     ![Ein einzelner Spot von schräg vorn: an der Linse hell, zum Boden hin schwächer, darunter der Lichtfleck](img/08_strahl_falloff.png)

   - **Laser** zeichnen keinen Kegel, sondern einen Fächer aus fünf dünnen Strahlen,
     die 25 m weit nach vorn über die Bühne ins Publikum reichen. Sie folgen Farbe und
     Helligkeit aus dem DMX, hängen aber bewusst **nicht** an Beam Opacity und Max.
     Strahllänge — ein Laserstrahl fächert nicht auf und läuft bis zur Wand. Ist der
     Laser-NOT-AUS gedrückt oder der Shutter zu, bleiben die Strahlen dunkel.
   - **Laser-Kanäle im Bild:** X/Y-Bewegung (oder Pan/Tilt) schwenkt und neigt den
     Fächer, X/Y-Zoom (oder Zoom) macht ihn breiter oder schmaler, die Muster-Rotation
     dreht ihn um die Strahlachse. Musterbank bzw. Musterauswahl wählen **grob** eine
     von vier Formen: Fächer, Einzelstrahl, Strahlenkranz oder Lichtfläche. Die echten
     Muster des Geräts zeichnet die Ansicht nicht nach. Steht ein Kanal in einem
     Bereich, in dem das Gerät selbst fährt (beim L2600 z. B. „Welle“ oder „Lauf“), oder
     läuft im 6-Kanal-Modus das Programm mit Geschwindigkeit über 0, schwenkt der
     Fächer langsam von selbst.
   - **Optik, Gobo und Prisma** (Moving Heads und feste Scheinwerfer, sofern das
     Profil die Kanäle hat): **Zoom** macht Kegel und Bodenfleck weiter oder enger
     (0 = eng, 255 = weit), die **Iris** schließt ihn bis auf rund ein Drittel.
     **Fokus** ist bei 128 scharf und wird zu beiden Enden weicher, **Frost** macht die
     Kante weich und den Kegel etwas breiter. Ein **Gobo** formt den Strahl: statt des
     vollen Kegels siehst du einzelne Teilstrahlen (bei der Spirale eine Wendel um die
     Strahlachse), und im Bodenfleck erscheint das Muster mit dunklen Lücken
     dazwischen. Der volle runde Lichtkreis am Boden tritt dabei stark zurück. Das
     Motiv kommt aus dem Namen des Gobo-Bereichs (etwa „Spirale“, „Punkte“, „Ring“);
     heißt ein Bereich nur „Gobo 3“, bekommt er ein festes Ersatzmotiv je Nummer, damit
     verschiedene Gobos verschieden aussehen. Das Ersatzmotiv ist eine Annäherung,
     nicht das echte Glas des Geräts. „Offen“ = voller Kegel wie ohne Gobo. Die
     **Gobo-Rotation** dreht Teilstrahlen und Bodenmuster auf einen festen Winkel
     (0–255 = eine Umdrehung). Auf den Stufen **Hoch** und **Maximal** wirft ein
     Gerät, das gerade eines der echten Lichter hält, sein Gobo wirklich in den
     Raum: Das Muster liegt auf allem, was der Strahl trifft (Boden, Podest,
     Traverse, andere Geräte), und hinter einem Hindernis bleibt der Schatten
     dunkel. Gobo-Geräte ohne echtes Licht und alle Geräte auf **Niedrig** zeigen
     das Muster als flachen Fleck auf der Fläche, die die Strahlmitte trifft (siehe
     [Was bei großen Rigs anders aussieht](#was-bei-großen-rigs-anders-aussieht)).
     Ein **Prisma** teilt den Strahl in mehrere Kegel um den
     Hauptstrahl (Facettenzahl aus dem Bereichsnamen, z. B. „6-fach Prisma“; ohne
     Zahl drei); die **Prisma-Rotation** dreht den Fächer ebenfalls auf einen festen
     Winkel. Ein Dauerdrehen, wie es echte Geräte im oberen Bereich dieser Kanäle
     machen, zeigt die Ansicht nicht. Auf der Qualitätsstufe für schwache Grafik
     zeichnet ein Prisma höchstens drei Strahlen. Geräte ohne diese Kanäle behalten
     ihren festen Kegel.
   - **Lichtkegel**, **Bodenpunkte** und **Nebel/Haze** einzeln ein- und ausschalten.
     Einzelne Geräte nimmst du über das Rechtsklick-Menü der Fixture-Liste aus der
     Kegel-Anzeige.

Darunter: **Fixture-Namen (Labels)** an den Geräten, **Snap to Grid** mit
**Grid-Schritt**, **Raum-Hülle** (eine neutrale Wand-/Deckenfläche als
Größen-Orientierung, aus in der 2D-Draufsicht) und **FPS anzeigen** zur Fehlersuche.

Die Szene zeigt live, was die Ausgabe sendet — Farbe, Dimmer, Pan/Tilt, Farbrad:

![GIF: Moving Heads fahren auseinander und kreuzen sich, PARs und Washes wechseln die Farbe](img/07_moving_heads.gif)

## Teil E — Draufsicht (2D Top-Down)

![Ansicht 2D Top-Down: Traversen, Geräte als Kreise, Lichtflecken am Boden](img/06_top_down.png)

**Ansicht → 2D Top-Down** (Taste `V` schaltet hin und zurück) zeigt den Plan von oben:
Traversen und Bühnen-Elemente als Umrisse, Geräte als farbige Kreise, die Lichtflecken am
Boden. Im Plan zoomt das Mausrad, ein Doppel-Tipp setzt die Ansicht zurück; im
Ansehen-Modus schwenkt Ziehen den Plan, im Bauen-Modus verschiebt es Geräte. Das Feld
`Y (Höhe)` ist hier ausgeblendet — von oben gibt es keine Höhe. Ist das Bild zu klein,
hilft **Kamera → Fit (alle)**.

## Teil F — Speichern

- **Bühne** (Elemente aus Teil A) über **💾 Speichern** in der Visualizer-Werkzeugleiste
  unter einem Namen. Sie steht danach in der Auswahl **Bühne:**; beim Schließen mit
  ungespeicherten Änderungen fragt der Visualizer nach. **✚ Neu** beginnt eine leere
  Bühne, **🗑 Löschen** entfernt die gewählte.
- **Show** (Geräte, Positionen, gespeicherte Kameras, Gruppen, Effekte, VC) im
  Hauptfenster über **Datei → Speichern** bzw. **Speichern unter…**.

Rückgängig/Wiederholen (`Strg+Z` / `Strg+Y` oder `Strg+Umschalt+Z`) wirkt auch im Visualizer-Fenster.
Löschst du ein Bühnen-Element (über **Element LÖSCHEN** oder im Bild mit `Entf` bzw.
dem runden Löschen-Knopf), bringt das Rückgängig es zurück und hängt die Geräte
wieder an, die daran angedockt waren.

**2D und 3D zeigen dieselbe Position.** Ein Gerät, das du in der 2D-Ansicht der
Live View verschiebst, steht sofort auch im offenen 3D-Fenster am neuen Platz — und
umgekehrt. Die 2D-Ansicht bestimmt nur links/rechts und vorne/hinten; Höhe, Drehung
und Andockung bleiben, wie sie im 3D gesetzt sind. Auch das Verschieben in der
2D-Ansicht ist ein Rückgängig-Schritt (mehrere gewählte Geräte zusammen: einer).

## Was bei großen Rigs anders aussieht

Ab dem **9. Gerät im Raum** (Stufe Hoch) beleuchten nicht mehr alle Scheinwerfer
die Umgebung selbst.

**Echte Lichter:** Jeder Scheinwerfer zeigt immer seinen Lichtkegel, seinen
Bodenfleck und die leuchtende Linse. Die Umgebung (Bühne, Wände, Traversen,
andere Geräte) **beleuchten** aber nur die hellsten Strahlen: auf **Hoch** die
8 hellsten, auf **Niedrig** die 4, auf **Maximal** die 16 hellsten (Tabelle
unten). Ein Rig mit höchstens so vielen Scheinwerfern sieht deshalb genau aus wie
bisher. Bei mehr Geräten wandern die echten Lichter mit dem Geschehen, aber
gebremst. Ein anderer Strahl übernimmt ein Licht erst, wenn er mindestens ein
Viertel heller ist als der bisherige Halter **in dessen letztem Höhepunkt**. Ein
leuchtendes Licht bleibt mindestens 0,4 s beim selben Gerät, und gewechselt wird
höchstens fünfmal pro Sekunde. Bei einer schnellen Dimmer-Welle (bis etwa 2 s je
Durchgang) bleiben die Lichter deshalb stehen. Bei langsameren Wellen und
Lauflichtern ziehen sie mit. Geht ein Gerät schlagartig aus (Lauflicht, Blackout),
ist sein Licht sofort frei. Sind viele Strahlen gleich hell, verteilen sich die
Lichter über die Bühne. Der Unterschied im Bild ist klein: an einer
80-Geräte-Bühne wichen rund 2 % der Bildpunkte merklich ab, vor allem die von
vielen Scheinwerfern zugleich angestrahlte Bühnenfront und die Gehäuse.

**Gobo-Muster:** Auf **Hoch** und **Maximal** projizieren die Geräte mit echtem
Licht ihr Gobo in den Raum (Muster auf Hindernissen, Schatten dahinter). Alle
übrigen Gobo-Geräte zeigen das Muster als flachen Fleck am Boden. Wechselt ein
echtes Licht zu einem anderen Strahl, wechselt das Gerät zwischen beiden
Darstellungen; Größe und Lage des Musters bleiben dabei gleich.

#### Gobo-Projektion im Einzelnen

- **Wechsel ohne Sprung:** Wandert ein echtes Licht zu einem helleren Gerät,
  blendet das alte Gerät in knapp 0,2 Sekunden auf sein flaches Muster über;
  danach blendet das neue Gerät seine Projektion ein. Ein Gerät, das gerade
  projiziert, behält sein Licht etwas länger, damit der Wechsel nicht an einem
  knappen Helligkeitsunterschied hängt. Ein Blackout ist sofort dunkel.
- **Traverse, Stütze, kleines Podest im Strahl:** Trifft die Strahlmitte ein
  Element, das schmaler ist als das Muster, laufen Muster und Kegel bis zur
  Fläche dahinter. Die Projektion legt ihr Motiv zusätzlich auf das Element,
  dahinter bleibt sein Schatten.
- **Bühnenkante:** Ragt ein Muster über die Kante einer Bühnenplatte oder eines
  Podests, liegt der Teil dahinter auf dem Boden darunter. Direkt vor der Kante
  bleibt der Schatten der Platte frei, und der Lichtkegel reicht bis zum Boden.
  Der Kegel selbst endet auf der Platte, wo er auftrifft; nur der Teil, der an
  der Kante vorbeigeht, läuft weiter. An der Schattengrenze läuft das Muster
  weich aus.
  Nichts schwebt in Höhe der Bühne in der Luft; das gilt auch für den flachen
  Fleck und auf der Stufe Niedrig.
  Schwenkt der Kopf über die Kante hinaus, bleibt der Teil des Musters auf der
  Platte liegen, solange der Kegel sie noch trifft. Er wird dabei kleiner, der
  Teil am Boden größer und heller; nichts springt. Das gilt auch, wenn vor der
  Bühne eine Publikumsfläche liegt, und für ein Gerät, das vor der Bühne hängt
  und ihre Vorderseite anstrahlt.
- **Das Gobo-Bild liegt im Strahl:** Das Motiv füllt den Lichtkegel bis zu
  seinem Rand und endet dort mit weicher Kante; außerhalb des Kegels (Zoom)
  liegt kein Muster. Hinter einer Bühnenkante reicht die Projektion so weit wie
  der Kegel und wird mit dem Abstand dunkler. Ein schräg nach vorn gerichteter
  Kopf zieht die Teile am Hallenboden länger als auf der Bühne; das ist die
  echte Geometrie des Strahls.
- **Helligkeit:** Flacher Fleck und Projektion sind bei gleichem Dimmer etwa
  gleich hell. Die Projektion nimmt die Farbe der beleuchteten Fläche an, der
  flache Fleck bleibt etwas weißer.
- **Bildrate:** Eine Gobo-Projektion kostet so viel wie ein offener Strahl mit
  echtem Licht. Gobo-Wechsel und Gobo-Drehung lösen keine Neuberechnung der
  Schatten aus; eine Kopfbewegung schon.

**Warum das so ist:** jedes echte Licht rechnet die Grafikkarte für **jeden
Bildpunkt jeder beleuchteten Fläche** einmal durch. Mit 68 Lichtern brauchte ein
Bild der 80-Geräte-Bühne gemessen rund 55 ms (unter 20 Bilder pro Sekunde), mit 8
echten Lichtern rund 20–25 ms.

**Schlagschatten** werfen nur die echten Lichter: auf Hoch höchstens **8 Schlagschatten**,
auf Niedrig 4, auf Maximal 16 — und zwar die der gerade hellsten Strahlen. Auf
sehr schwachen Grafikchips (weniger als 14 Textur-Einheiten) werfen noch weniger
Lichter Schatten. Jeder schattenwerfende Scheinwerfer zeichnet die ganze Szene
noch einmal aus seiner Sicht, und jeder kostet Platz im Beleuchtungs-Programm —
ohne Grenze scheiterte auf Rechnern mit stärkerer Grafik ab 26 Schatten das
Übersetzen dieses Programms, die Ansicht stürzte ohne Meldung ab. Neu berechnet
werden die Schatten nur, wenn sich etwas bewegt (Pan/Tilt, verschobene Geräte
oder Bühnenteile, ein Licht wechselt zu einem anderen Strahl) — Kamerafahrten und
reine Farb- oder Dimmerwechsel kosten keinen Schattendurchlauf.

**Die Bühne als ein Körper:** im Modus **Ansehen** zeichnet die Ansicht alle
Bühnenelemente mit gleichem Aussehen (zum Beispiel alle grauen Traversen) in
einem Zug. Sichtbar ändert sich nichts. Sobald du auf **Bauen** wechselst, ein
Element auswählst oder in die 2D-Draufsicht gehst, sind es wieder einzelne,
bearbeitbare Elemente; Andocken und Anklicken funktionieren in beiden Modi gleich.

**Viele Lichtkegel werden gedämpft:** Leuchten viele Kegel und Bodenflecken
zugleich, würde das Bild weiß ausbrennen. Leuchten die sichtbaren Kegel zusammen
heller als 8 voll aufgezogene Kegel (Bodenflecken: 10), macht die Ansicht darum alle
Kegel bzw. Flecken gemeinsam etwas durchsichtiger — je mehr leuchten, desto stärker;
ein einzelner Kegel bleibt dabei immer sichtbar. Darunter sieht alles aus wie bisher.
Laser sind davon ausgenommen. Die DMX-Ausgabe ändert sich nicht.

Wie lange die Ansicht je Bild braucht, lässt sich messen:
`./venv/bin/python tools/viz_render_benchmark.py 12 32 48` (echtes Fenster
nötig, misst auf der echten Grafikkarte).

## Qualitätsstufe (Tab „Einstellungen" → „Render-Qualität")

Die Stufe gilt für **dieses Gerät**, nicht für die Show — sie hängt an der
Grafikkarte des Rechners. Sie wirkt auf das Vollfenster und die 3D-Ansicht in
der Live View gleichermaßen; nach dem Umstellen lädt die Szene einmal neu.
Unter der Auswahl steht, welche Stufe gerade **aktiv** ist (bei „Automatisch" das
Ergebnis der Erkennung).

| Stufe | Lichtupdates | Bildschärfe (Pixeldichte) | Echte Lichter | Schlagschatten | Gobo-Muster | Lichtkegel | Beim Drehen der Kamera |
|---|---|---|---|---|---|---|---|
| **Niedrig** | 15 pro Sekunde | höchstens 1,25-fach | 4 hellste | 4, einfach | flacher Fleck | wie bisher (harter Rand) | immer kurz gröber |
| **Hoch** (Standard) | 30 pro Sekunde | höchstens 2-fach | 8 hellste | 8, weich | projiziert (echte Lichter) | weicher Rand | gröber nur, wenn die Grafikkarte nicht nachkommt (sie verpasst regelmäßig Bilder gegenüber dem Bildschirmtakt) |
| **Maximal** | 44 pro Sekunde | volle Bildschirmdichte | 16 hellste | 16, weich | projiziert (echte Lichter) | weicher Rand + Schatten im Strahl (8 hellste Kegel) | nie gröber |

**Echte Lichter** heißt: so viele Strahlen beleuchten höchstens gleichzeitig die
Umgebung (siehe [Was bei großen Rigs anders aussieht](#was-bei-großen-rigs-anders-aussieht)).
Kegel, Bodenflecken und Linsen zeigen alle Geräte auf jeder Stufe.

- **Automatisch (empfohlen)** prüft beim Start die Grafikkarte und wählt
  **Niedrig** oder **Hoch**. **Maximal** wählt die Automatik nie — nur von Hand.
  Entschieden wird zuerst am **Namen der Grafikkarte**, den der Browser meldet:
  eine eigene Grafikkarte (GeForce, Radeon RX, Arc, Apple M …) ergibt **Hoch**,
  ebenso die Grafik des Snapdragon X Elite (Adreno X1-85, am Gerät gemessen);
  Software-Darstellung, Handy-Grafik, Intel HD/UHD und Einstiegskarten ergeben
  **Niedrig**. Sagt der Name nichts Eindeutiges (z. B. Grafik im Prozessor,
  andere Snapdragon-X-Chips oder ein verborgener Name), misst die Ansicht beim Start kurz,
  wie schnell die Grafik zeichnet (**Start-Messung**), und stuft danach ein.
  Erst wenn auch das nicht geht, zählt die alte Faustregel (Anzahl der
  Textur-Einheiten). Passt die Wahl nicht, die Stufe von Hand einstellen.
- **Bildschirmtakt:** ob die Grafikkarte „nicht nachkommt“, misst die Ansicht
  gegen die Bildwiederholrate des Bildschirms, auf dem das Fenster gerade
  liegt. Wird das 3D-Fenster auf einen anderen Bildschirm geschoben (etwa einen
  Fernseher mit 30 Hz), übernimmt es dessen Takt sofort.
- **Lichtupdates** heißt: so oft pro Sekunde kommen Farbe, Dimmer und Pan/Tilt
  in der 3D-Ansicht an. 44 entspricht der DMX-Ausgabe selbst; schneller gibt es
  nichts Neues. Ein Blackout ist auch auf Niedrig sofort dunkel — es kommen nur
  weniger Zwischenschritte eines Effekts an.
- **Gröber beim Drehen:** während die Kamera fährt, rechnet die Ansicht mit
  etwas weniger Bildpunkten und wird dadurch flüssiger. Etwa 0,2 Sekunden nach
  dem Loslassen ist das Bild wieder voll scharf. Ein Sprung auf eine
  Kamera-Ansicht (Oben, Vorne, …) zählt nicht als Fahrt.
- **Maximal** nur auf einer starken Desktop-Grafikkarte wählen. Ruckelt die
  Ansicht, zurück auf **Hoch**.
- **Weicher Kegelrand (ab Hoch):** ein Lichtkegel ist in der Mitte am
  hellsten und läuft zu seinem Rand hin weich aus, wie ein Strahl im Dunst.
  Schaut man von unten oder oben längs in den Strahl, bleibt er hell. Auf
  **Niedrig** sieht der Kegel genau aus wie bisher.
- **Schatten im Strahl (nur Maximal):** steht ein Bühnenkörper (Podest, Box,
  Traverse, Wand) nur teilweise im Kegel, ist der Strahl dahinter dunkel —
  der Körper schneidet einen Schatten in den sichtbaren Lichtkegel. Das gilt
  für die **8 hellsten** Kegel und je Kegel für die **4 nächsten** Körper;
  Mehrkopf-Geräte (Bars, Spider) bleiben ohne. Trifft die Strahl-Mitte einen
  Körper, endet der Kegel wie bisher dort. Nur Darstellung — an der
  DMX-Ausgabe ändert sich nichts.

## Bildschirme und Beamer im 3D

Ein gepatchter Bildschirm (siehe
[Ausgabe einrichten → Bildschirm anlegen](../anleitung_ausgabe_einrichten/ANLEITUNG.md#bildschirm-anlegen-und-ausgabe-einschalten))
steht in der 3D-Ansicht als **senkrechte Bildfläche** in seiner Größe (Breite
und Höhe aus „Bildschirm einstellen…“). Feine Linien zeigen seine Bereiche
(z. B. 2 × 2). Die Fläche zeigt **dasselbe Bild wie das Ausgabefenster**,
verkleinert:

| Stufe | Bildgröße in der Vorschau | Bilder pro Sekunde |
|---|---|---|
| **Niedrig** | 64 × 36 | 6 |
| **Hoch** | 128 × 72 | 10 |
| **Maximal** | 160 × 90 | 15 |

- Ist die 3D-Ansicht sichtbar, rechnet LightOS das Bild auch dann, wenn die
  Ausgabe des Bildschirms aus ist — so lässt sich ein Inhalt vorher ansehen.
  **Texte** erscheinen in der Vorschau erst, wenn die Ausgabe des Bildschirms
  an ist.
- **BLACKOUT** und **Bildschirm schwarz** machen auch die Vorschau schwarz.
- Steht das Bild (Freeze), wird nichts neu übertragen.
- Kommt (noch) kein Bild an, färbt die Ansicht die Bereiche in ihrer Farbe
  und Helligkeit (Farbe × Bereichs-Dimmer × Master).
- In der **Draufsicht (2D)** und in der **Live View** ist ein Bildschirm ein
  Rechteck mit seinen Bereichen als Zellen.

## Strobe im 3D (Tab „Einstellungen" → „Render-Qualität")

Steht der Shutter eines Geräts im Strobe-Bereich, **blitzt** es in der
3D-Ansicht: Lichtkegel, Bodenfleck, Linse und das echte Licht gehen kurz an und
bleiben den größeren Teil der Zeit dunkel (an für etwa ein Viertel der Zeit) —
so wirkt ein Strobe, im Unterschied zu einem Blinker. Geräte mit derselben
Frequenz blitzen gemeinsam.

- **Wie schnell:** Die Frequenz kommt aus dem Geräteprofil. Nennt der
  Strobe-Bereich eine Frequenz („Strobe 1–25 Hz"), gilt sie; sonst steigt sie
  innerhalb des Bereichs von 0,5 auf 20 Blitze je Sekunde. Dieselbe Rechnung
  nutzt die 2D-Ansicht der Live View. Shutter „offen" und „zu" blitzen nicht —
  auch nicht „offen" am oberen Ende (bei vielen Geräten 251–255).
- **Profile ohne Bereichsangaben:** Nennt das Profil für den Kanal keine
  Bereiche, blitzt nur ein Kanal, der ausdrücklich ein Strobe-Kanal ist (Typ
  oder Name „Strobe"): 0 bis 10 = aus, darüber langsam bis schnell. Ein reiner
  „Shutter"-Kanal ohne Bereichsangaben blitzt nicht — dort heißt 255 meist
  „offen". Soll so ein Gerät blitzen, im Geräteprofil die Bereiche eintragen
  (zu / Strobe / offen). Das gilt genauso für die 2D-Ansicht.
- **Geräte mit mehreren Köpfen:** Hat das Gerät einen eigenen Shutter je Kopf,
  blitzt jeder Kopf für sich mit seiner eigenen Frequenz — nur Kopf 1, nur
  Kopf 2 oder beide verschieden schnell. Ein einziger Strobe-Kanal für alle
  Köpfe lässt das ganze Gerät gemeinsam blitzen. Die 2D-Ansicht zeichnet ein
  Gerät als ein Symbol und blinkt deshalb als Ganzes (mit der schnellsten
  Frequenz seiner Köpfe).
- **Begrenzung:** Gezeigt werden höchstens rund 10 Blitze je Sekunde. Ein Blitz
  braucht mindestens drei Bilder (eins an, zwei aus) — bei 30 Bildern je Sekunde
  sind das genau 10. Läuft die Ansicht langsamer, sind es entsprechend weniger
  (bei 15 Bildern höchstens 5). Ein schnellerer Strobe sieht damit „schnell"
  aus, aber nicht exakt so schnell wie am Gerät.
- **Gleichmäßiger Takt:** Geschaltet wird in ganzen Bildern, nicht nach der
  Uhr — jeder Blitz ist gleich lang, jede Pause auch. Die gezeigte Frequenz
  ist deshalb auf ganze Bilder gerundet: 10 Blitze je Sekunde stimmen bei 30
  und 60 Bildern genau, dazwischen können es 9 bis 11 sein.
- **Rechenlast:** Eine ruhende Szene zeichnet nichts. Solange etwas blitzt,
  entsteht bei jedem Wechsel ein neues Bild; auf schwacher Grafik sinkt die
  Bildrate dabei spürbar. „Gedämpft" ändert die Helligkeit achtmal je Welle.
- **2D-Ansicht der Live View:** Sie blinkt nach derselben Regel, gleichmäßig
  in ganzen Bildern. Wie viele Bilder sie zeichnet, hängt davon ab, wie lange
  ein Bild dauert: Normal belegt sie höchstens ein Viertel der Rechenzeit der
  Oberfläche. Bei hoher Bildschirmskalierung und vielen Geräten sind das etwa
  7–8 Bilder je Sekunde, also höchstens gut zwei Blitze. Solange ein Gerät
  sichtbar blinkt — es muss dabei auch leuchten — und kein 3D-Fenster offen
  ist, zeichnet sie schneller und in festem Abstand (höchstens ein Drittel der
  Rechenzeit, frühestens alle 50 ms) — so kommen die Blitze gleichmäßig.
  Gemessen bei 250 % und 68 blinkenden Geräten waren das rund 11
  statt 8 Bilder je Sekunde; die Bedienung reagierte dabei gleich schnell. Bei
  Blackout oder Dimmer auf null bleibt sie beim ruhigeren Takt. Ebenso bei
  offenem 3D-Fenster — das zeigt den Strobe dann selbst.
- **Nur die Helligkeit** wird getaktet. Farbe und Dimmerwert bleiben, wie sie
  sind; ein Dimmer-Effekt, der selbst an- und ausschaltet, sieht aus wie bisher.
- **Einstellung „Strobe im 3D zeigen":**
  - **Blitzen** (Vorgabe) — wie oben beschrieben.
  - **Gedämpft (weiches Pulsieren)** — statt An/Aus ein langsames, flaches
    Pulsieren (höchstens zweimal je Sekunde, nie dunkler als gut die Hälfte).
  - **Aus (Dauerlicht wie bisher)** — das Gerät leuchtet durchgehend.

  Die Wahl gilt für **dieses Gerät**, nicht für die Show, und wirkt sofort —
  im Vollfenster und in der 3D-Ansicht der Live View. An der DMX-Ausgabe ändert
  sie nichts.

> **Achtung:** Schnelle Lichtblitze können bei photosensitiver Epilepsie
> Anfälle auslösen. Im Zweifel **Gedämpft** oder **Aus** wählen — auch für
> Zuschauer und für Bildschirmaufnahmen.

## Tastenkürzel im Visualizer

| Taste | Wirkung |
|---|---|
| `V` | 3D ↔ 2D Top-Down |
| `E` | Ansehen ↔ Bauen |
| `F` | Fokus in der 3D-Ansicht: Fit Auswahl; sonst Reiter Fixtures (klappt die Spalte aus) |
| `S` | Reiter Bühne (klappt die Spalte aus) |
| `D` | Andocken an/aus |
| `F9` | Rechte Spalte ein-/ausklappen |
| `Strg+Z` / `Strg+Y` oder `Strg+Umschalt+Z` | Rückgängig / Wiederholen |

## Früher bekannte Macken (alle erledigt)

Ältere Fassungen dieser Anleitung nannten hier offene Punkte. Sie sind behoben bzw. ließen
sich nicht mehr nachstellen (Details im BACKLOG-Archiv):
- **3D-Bearbeiten reagierte nicht** (bis 2026-07-07): Hinzufügen, Verschieben, Drehen und
  Kamera-Reset blieben ohne Wirkung, Geräte erschienen erst nach einem Neustart. Die
  3D-Seite holt sich Zustand und Ereignisse seither selbst ab.
- **VIZ-TRUSS-ADD:** „+ Truss (horizontal)" legt die Traverse auch bei geladenen Geräten
  zuverlässig an.
- **VIZ-STAGE-PANEL:** Felder übernehmen den Wert beim Tippen, „Größe anpassen" sperrt
  keine Felder, Auswahl in Tabelle und Szene bleibt gleich.
- **VIZ-FIX-DECIMAL:** Positionsfelder nehmen Punkt und Komma.
- **VC-WIDGET-DRAG:** VC-Widgets lassen sich im Bearbeiten-Modus per Ziehen umplatzieren.

Die Grundschritte davor (Patch, Gruppen, Effekte, Virtuelle Konsole) zeigen
[Erste Schritte](../anleitung_erste_schritte/ANLEITUNG.md) und
[Programmer-Grundlagen](../anleitung_programmer_grundlagen/ANLEITUNG.md).
