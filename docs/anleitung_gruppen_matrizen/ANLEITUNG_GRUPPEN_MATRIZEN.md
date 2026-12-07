# Anleitung: Gruppen und Matrizen anlegen (Mehrkopf-Geräte & Panels)

> **Worum es geht:** Ein LED-Balken, ein Spider oder eine Beam-Bar ist für LightOS
> nicht *eine* Lampe, sondern **N einzeln färbbare Köpfe**. Diese Anleitung geht den
> kompletten Weg: Gerät patchen → automatische Kopf-Gruppe → als Raster legen → zu
> **einer** Zelle zusammenfassen → neben andere Geräte setzen → wieder aufteilen.
>
> **Das alles geht heute schon.** Es ist nur schwer zu finden: die Aktionen stecken im
> **Rechtsklick-Menü** des Rasters und in zwei **Knopf-Menüs** links neben dem Raster.
> Beide Wege stehen hier — sie führen zum selben Ergebnis.
>
> **Was du danach kannst:** ein Mehrkopf-Gerät als Raster aus einzeln färbbaren Köpfen
> legen, es als **ein** Element neben andere Geräte setzen, es wieder in Köpfe zerlegen
> und mehrere Matrizen zu einer Fläche zusammenlegen. Ein **Raster** ist dabei das
> Zellengitter im Gruppen-Editor; jede Zelle steht für ein Gerät oder einen Kopf.

**Lesehilfe:** Beschriftungen, die du wirklich anklickst, stehen in deutschen
Anführungszeichen — wörtlich so, wie sie in der Oberfläche stehen. Enthält ein Menüpunkt
den Gerätenamen, steht hier nur der feste Teil. Sektions- und Tab-Namen stehen **fett**.
*(Ein Test misst das nach: jede so zitierte Beschriftung muss es in der laufenden
Oberfläche wirklich geben.)*

> 🖼 **Zu den Bildern:** Sie zeigen die **Doku-Demo-Show** (erzeugen mit
> `venv/bin/python tools/anleitungsbilder.py --demo-show Doku_Demo.lshow`). Deren
> **LED-Leiste** hat **vier** einzeln färbbare Köpfe statt der 48 Zonen des Balkens aus dem
> Beispiel — Menüs, Knöpfe und Abläufe sind dieselben, nur die Zahlen sind kleiner. Die
> Raster des Beispiels stehen als Textbilder im Text.

---

## Der Beispielaufbau

| Gerät | Modus | Was LightOS daraus macht |
|---|---|---|
| **LED-Balken ZQ06121** | `154-Kanal 48 Zonen RGB + 8x Weiss` | **48 einzeln färbbare Zonen** (= Köpfe) + 8 Warmweiß-Segmente |
| **2 × PAR** (z. B. `Stage Light ZQ01424`) | `8-Kanal RGBW` | je **ein** Kopf — eine Rasterzelle |

Der Balken hängt physisch als **12 Spalten × 4 Reihen**; die acht Warmweiß-Segmente
laufen mittig zwischen Reihe 2 und 3 durch.

**Das Ziel:** PAR / Balken / PAR nebeneinander in **einer** Gruppe — der Balken als
**ein** Element — und auf Knopfdruck wieder zerlegt in seine 48 Zonen.

---

## 1. Patchen — die Kopf-Gruppe entsteht von selbst

Gepatcht wird wie immer: Sektion **Patchen** → Tab **Patch** → **+ Gerät hinzufügen**
(Profil, Universum, DMX-Adresse). Der ausführliche Weg steht in
[Patchen & Fixture-Gruppen](../anleitung_patch_gruppen/ANLEITUNG_PATCH_GRUPPEN.md).

Sobald du ein Gerät mit **mehreren** färbbaren Köpfen patchst, legt LightOS automatisch
eine Gruppe an (beim Öffnen einer gespeicherten Show nicht — dort kommen die Gruppen aus
der Show-Datei):

* **Name:** *Geräte-Label* + ` · Köpfe` — im Beispiel `LED-Balken · Köpfe`
* **Ordner:** `Multi-Head`
* **Raster:** **4 Zeilen × 12 Zellen** — jede Zelle ist **ein Kopf**, nicht das Gerät.

```
Automatische Kopf-Gruppe des Balkens (12 Spalten × 4 Zeilen, zeilenweise gezählt):
┌────┬────┬────┬─────────────────────────────┬────┐
│ K1 │ K2 │ K3 │  …                          │K12 │
├────┼────┼────┼─────────────────────────────┼────┤
│K13 │K14 │K15 │  …                          │K24 │
├────┼────┼────┼─────────────────────────────┼────┤
│ …  │    │    │                             │    │
├────┼────┼────┼─────────────────────────────┼────┤
│K37 │K38 │K39 │  …                          │K48 │
└────┴────┴────┴─────────────────────────────┴────┘
```

Die Form kommt aus dem Fixture-Profil (Feld *Pixel-Raster:*, beim ZQ06121 4×12). Wie die
Köpfe darin liegen, bestimmen die Angaben **„Pixel-Reihenfolge:"** und
**„Montage-Drehung:"** aus dem Dialog *Gerät bearbeiten* (siehe unten) — dieselbe Rechnung
wie bei „als Block…". Ein Panel, das in Schlangenlinien zählt oder hochkant hängt, liegt
damit schon in der Auto-Gruppe richtig.

★ **Ohne hinterlegte Form** (Spider, Mover-Bar, Hydrabeam oder ein Panel, dessen Profil
keine Rasterform trägt) bleibt es bei **einer Zeile** mit einer Zelle je Kopf in
DMX-Reihenfolge. Matrix-Effekte lesen das Raster als *Fläche* — auf einem Streifen läuft
jeder Flächeneffekt als Lauflicht in einer Reihe. Ein Rechteck legst du dann selbst, wie
in den Abschnitten 3 und 4 beschrieben.

★ **Ältere Shows** behalten ihre Gruppen, wie sie gespeichert sind — auch eine
Auto-Gruppe, die noch als eine Zeile entstanden ist. Beim Öffnen wird nichts umgebaut
und nichts gefragt.

### Ausnahme: Pixel-Köpfe (LED-Ring) bekommen gleich ein Ring-Raster

Ein **Pixel-Moving-Head** — ein Kopf, dessen Lichtaustritt in einzeln ansteuerbare
Pixel zerlegt ist (z. B. *Robe Robin Spiider* im Pixel-Modus) — zählt seine Pixel nicht
in Zeilen, sondern in **Ringen** um die Mitte. Eine 1×N-Reihe wäre dort keine Hilfe: ein
Lauflicht darüber liefe am Ring vorbei. Deshalb legt LightOS für solche Geräte gleich
das richtige Raster an:

* **Name:** *Geräte-Label* + ` · Pixel` (nicht ` · Köpfe` — in den Zellen stehen Pixel)
* **Raster:** **eine Zeile je Ring**, **eine Spalte je Winkelposition**

```
Ring-Raster eines 19-Pixel-Kopfes (3 × 12):
        Spalte →   0    1    2    3    4    5    6    7    8    9   10   11
Zeile 0 (Mitte)   P1    ·    ·    ·    ·    ·    ·    ·    ·    ·    ·    ·
Zeile 1 (Ring 2)   ·   P2    ·   P3    ·   P4    ·   P5    ·   P6    ·   P7
Zeile 2 (Ring 3)  P8   P9  P10  P11  P12  P13  P14  P15  P16  P17  P18  P19
```

Damit ist ein **waagerechtes** Lauflicht eine Drehung um den Kopf (alle Ringe drehen
gleichzeitig mit), ein **senkrechtes** eine Welle von der Mitte nach außen.

★ **Die Grundfarbe steht bewusst nicht im Raster.** Bank 0 eines Pixel-Kopfes ist die
Farbe des *ganzen* Geräts (Linse, Kegel, Bodenfleck) — als Matrix-Zelle würde jeder
Effekt sie mitziehen und den Ring, den er gerade zeichnet, sofort überstrahlen. In der
Geräteliste des **Programmers** trägt sie deshalb ihren Funktionsnamen statt einer
Kopfnummer, und die Zeilen darunter ihre **Pixelnummer** aus dem Geräte-Handbuch — sonst
griffe man beim ersten Pixel versehentlich ins ganze Gerät.

### Wie ein Segment überall heißt

Ein Segment hat **einen** Namen, und den zeigt jede Fläche, die es benennt — die
Geräteliste und die Kopfzeile des Programmers, die Farbregler, die Rasterzelle im
Gruppen-Editor, der Zell-Tooltip der Matrix-Vorschau, die EFX-Zielliste, das
Fan-Werkzeug, die Statuszeile der Command-Line sowie die beiden Kanal-Dialoge rund um
Snaps (beim Speichern und beim nachträglichen Ergänzen im Snap-Editor).

| | gewöhnliches Mehrkopf-Gerät | Pixel-Kopf |
|---|---|---|
| Bank 0 | `Kopf 1` / kurz `K1` | `Grundfarbe` / kurz `GR` |
| Bank 3 | `Kopf 4` / kurz `K4` | `Pixel 3` / kurz `P3` |

Die **Kurzform** ist dieselbe Beschriftung, nur abgekürzt (Anfangsbuchstabe + Nummer);
sie steht dort, wo nur wenige Zeichen Platz haben. Die Rasterzelle im Gruppen-Editor ist
die engste dieser Flächen — **fährst du mit der Maus darüber, nennt der Tooltip den
vollen Namen** (`Spiider · Pixel 3`).

Die Kurzform ist keine Erfindung dieser Ansicht: die Gerätebibliothek nennt die
Pixelkanäle des Spiiders selbst `P3 Rot`, `P3 Grün`, `P3 Blau` und die des ganzen Geräts
`Grundfarbe Rot`. Wer im Programmer `Pixel 3` wählt, findet also im Kanalnamen dasselbe
`P3` wieder.

> **Ein Regler über gemischte Geräte** — etwa ein Pixel-Kopf und eine Mover-Bar,
> beide auf Kopf 4 eingeschränkt — trägt weiter die Kopfnummer (`K4`). Er benennt
> dort kein einzelnes Segment mehr, sondern den Kopf-Index, den beide gemeinsam
> haben; `Pixel 3` wäre für die Mover-Bar schlicht falsch. Dasselbe gilt beim
> Speichern eines Snaps, wenn **mehrere** Geräte denselben Kanal liefern.

### Warum nicht jeder Regler einen Pixelnamen trägt

Die Kopfnummer gehört dem **Kanal-Typ**, nicht dem Gerät: der zweite Rot-Kanal ist Pixel 1,
der zweite Roh-Kanal ist einfach der zweite Roh-Kanal. Am Spiider sind das 20 Farb-Bänke,
aber 21 Roh-Kanäle — die zählen völlig unabhängig voneinander.

Deshalb steht ein Pixelname nur dort, wo er auch stimmt. Wählst du `Pixel 3` und öffnest
den Tab *Weitere*, heißt der Regler dort nach dem Kanal, den er wirklich bewegt
(`Grundfarbe Blau Fein`) — **nicht** `… · P3`. Der Kanal gehört zur Grundfarbe, und
genau das sagt sein Name. Bei einem gewöhnlichen Mehrkopf-Gerät ändert sich nichts:
dort heißt der Regler unverändert `Kopf 1 Pan · K4`.

Trägt **ein** solcher Regler mehrere Pixel-Köpfe, an denen der Kanal verschieden heißt,
gibt es keinen gemeinsamen Kanalnamen mehr. Dann steht dort die Kopfnummer (`· K2`) —
und kein Pixelname: unbekannt ist der Kanal, nicht der Kopf-Index.

Die Fehlermeldungen der Command-Line nennen die vorhandenen Köpfe ebenfalls beim Namen
(`Gerät 1 hat für 'color_r' 20 Köpfe (GR–P19)`). Die zu groß **getippte** Nummer bleibt
dagegen eine Nummer (`K21`) — sie beschreibt deine Eingabe und kein vorhandenes Segment.

Dieselbe Regel gilt für die **Statuszeile** darunter und für jede andere Fläche, die nur
eine Gerätenummer in der Hand hält (EFX-Zielliste, Fan-Werkzeug): ein Segmentname steht
dort nur, wenn es das Segment am Gerät wirklich gibt. `1:20` meldet also `1·P19` (das
letzte Pixel des Spiiders), `1:21` dagegen `1·K21` — deine Eingabe, unverändert
zurückgegeben. Ein `Pixel 20` gibt es an diesem Gerät nicht, und die Statuszeile erfindet
es auch nicht.

### Was im Dialog *Gerät bearbeiten* dazugehört

Doppelklick auf die Patch-Zeile öffnet den Dialog. Für Mehrkopf-Geräte gibt es dort:

* **„Mehrkopf-Programmierung:"** — „Automatisch (beim Patchen anlegen)",
  „Köpfe einzeln — Kopf-Matrix (48 Köpfe)" oder „Als EINE Lampe (keine Kopf-Matrix)".
  „Als EINE Lampe" legt keine Kopf-Gruppe an und führt das Gerät auch im **Programmer** als
  eine Lampe (keine Kopf- oder Weiß-Zeilen, ein gemeinsamer Farbregler). „Köpfe einzeln"
  legt die fehlende Kopf-Gruppe beim Speichern an und schaltet die Farbregler auf je Kopf.
  Keine der drei **löscht** je eine vorhandene Gruppe — eine von Hand
  angeordnete oder zusammengelegte Matrix bleibt also unangetastet.
* **„Kopf-Matrix-Gruppe:"** — Status („vorhanden" / über andere Gruppe abgedeckt /
  fehlt) und der Knopf **„Wiederherstellen"**. Der hilft, wenn die Auto-Gruppe einmal
  gelöscht wurde: er legt sie neu an, ohne das Gerät neu patchen zu müssen, und erzeugt
  kein Duplikat, wenn sie schon existiert.

Bei **Panels** (Gerätetyp Matrix) kommen drei Angaben zur Geometrie dazu:

* **„Pixel-Reihenfolge:"** — „Zeilenweise (links→rechts)",
  „Schlangenlinien (jede 2. Zeile rückwärts)" oder „Gespiegelt (rechts→links)".
  Das ist eine Aussage über das **Gerät** (wie es ab Werk zählt).
* **„Montage-Drehung:"** — 0° / 90° / 180° / 270°, und
  **„Waagerecht gespiegelt montiert"**. Das ist eine Aussage über die **Montage**.

Diese drei Angaben wirken in der 3D-Vorschau, überall dort, wo die Köpfe als
**Rechteck** ins Raster gelegt werden — über „als Block…" oder „wie im Gerät
hinterlegt", per Rechtsklick wie per Knopf (Abschnitte 3 und 4) — und in der
automatischen Kopf-Gruppe, sofern das Profil eine Rasterform kennt.

**Nachträglich geändert?** Stellst du Pixel-Reihenfolge oder Montage um, nachdem das Gerät
gepatcht ist, fragt LightOS beim Speichern: *Die automatische Gruppe „Balken · Köpfe“ neu
aufbauen?* — **Nein ist vorgewählt**.

* **Nein:** Die Gruppe bleibt genau, wie sie ist; nur die Angabe am Gerät ändert sich.
* **Ja:** Die Gruppe wird nach der neuen Angabe neu angeordnet (Name, Ordner und
  Mitglieder bleiben). Hast du die Gruppe selbst umgebaut, sagt die Frage dazu, dass
  diese eigenen Änderungen dabei verloren gehen.
* **Strg+Z** nimmt beides in **einem** Schritt zurück — die Angabe am Gerät und das
  Raster der Gruppe.

Dieselbe Frage stellt der Knopf „Wiederherstellen", wenn die vorhandene Auto-Gruppe vom
heutigen Raster abweicht — etwa bei einer älteren Show mit einzeiliger Auto-Gruppe oder
wenn die Rasterform erst später im Profil eingetragen wurde.

---

## 2. Der Gruppen-Editor in 60 Sekunden

Sektion **Patchen** → Tab **Fixture-Gruppen**.

* **Links oben:** die Auswahl „Gruppe:" und die Knöpfe „+ Neu", „Umbenennen",
  „Bearbeiten…", „Löschen", „Speichern", „Ordner…" sowie
  **„⧉ Matrizen zusammenlegen…"** (Abschnitt 6).
* **Links unten:** der Gerätebaum „Fixtures (drag auf Raster):" und darunter
  **„Köpfe einzeln → Raster ▾"** (Abschnitt 4), **„Weiß-Segmente einzeln → Raster ▾"**
  (nur bei Geräten mit eigener Weiß-Leiste, z. B. dem ZQ06121), „Alle → Raster",
  „Fixtures neu laden".
* **Rechts:** das Raster. Darüber steht
  „Raster (Drag&Drop für Platzierung, Rechtsklick zum Entfernen):" — die Beschriftung
  stammt aus der Zeit vor dem Kontextmenü; Rechtsklick öffnet heute das Menü aus
  Abschnitt 3.
* **Oben rechts:** das schwebende Panel „Rastergröße" mit „Spalten:" und „Zeilen:"
  (verschiebbar, zuklappbar über ▾).

![Gruppen-Editor mit der Gruppe Leiste](img/01_gruppen_editor.png)

1. „Gruppe:" — die Auswahl der Gruppe.
2. „⧉ Matrizen zusammenlegen…" (Abschnitt 6).
3. Der Gerätebaum „Fixtures (drag auf Raster):".
4. „Köpfe einzeln → Raster ▾" (Abschnitt 4).
5. Das Raster — hier steht die LED-Leiste als **ganzes Gerät** in der ersten Zelle.
6. Das Panel „Rastergröße".

> ⚠️ **Speichern nicht vergessen.**
> Platzierungen und Rastergröße stehen zunächst nur im Editor; erst „Speichern" schreibt sie
> in die Gruppe. Wählst du mit ungespeicherten Änderungen eine andere Gruppe, einen anderen
> Reiter oder eine andere Sektion, benutzt „+ Neu", „⧉ Matrizen zusammenlegen…" oder
> „Bearbeiten…" oder schließt du die Show oder LightOS, fragt LightOS nach:
> Speichern, Verwerfen oder Zurück (Voreinstellung, auch Esc). „Umbenennen" und
> „Ordner…" gelten sofort und lassen das Raster stehen, ebenso eine Änderung am Patch.
> Das Speichern der Show nimmt den ungespeicherten Stand im Editor **nicht** mit.

**Rückgängig im Editor:** „↶ Rückgängig" und „↷ Wiederholen" über dem Raster, oder Strg+Z und
Strg+Y (auch Strg+Umschalt+Z), solange du im Editor arbeitest (ein Klick ins Raster genügt).
Das gilt für Zellen und Rastergröße, bis zu 50 Schritte je Gruppe, auch über „Speichern"
hinaus. Mehrere schnelle Änderungen am selben Größenfeld zählen als ein Schritt. Beim
Gruppenwechsel beginnt der Verlauf neu. Das Rückgängig der Show bleibt davon getrennt: im
Editor nimmt Strg+Z nie etwas am Patch zurück.

---

## 3. Weg A — Rechtsklick im Raster (der kurze Weg)

1. Gruppe wählen (oder „+ Neu"). Das Gerät aus dem Baum **auf eine Rasterzelle ziehen** —
   so steht es als **ganzes Gerät** in einer Zelle.
2. **Rechtsklick auf genau diese Zelle.** Für ein Mehrkopf-Gerät bietet das Menü:
   * „Zelle entfernen"
   * **„aufteilen (48 Elemente)"** mit den Unterpunkten
     **„wie im Gerät hinterlegt (4×12)"**, „als Zeile", „als Spalte", **„als Block…"**
   * „Alle Zellen von" *…Gerätename…* „entfernen"
![Rechtsklick auf die Zelle der LED-Leiste](img/02_rechtsklick_aufteilen.png)

*Im Bild: (1) die Zelle der LED-Leiste, (2) `aufteilen (4 Elemente)`, (3) „als Zeile",
(4) „als Block…". Die Leiste hat keine hinterlegte Form — „wie im Gerät hinterlegt" fehlt
deshalb im Untermenü.*

3. **„wie im Gerät hinterlegt (4×12)"** ist der kurze Weg — ein Klick, fertig. Die
   Form kommt aus dem Fixture-Profil (Feld *Pixel-Raster:* im Fixture-Generator); der
   Menüpunkt zeigt sie in Klammern und erscheint nur, wenn sie zur Kopfzahl passt.
   Fehlt er, ist für das Gerät keine Form hinterlegt — dann hilft **„als Block…"**:
   der Dialog „Als Block aufteilen" fragt nach den Spalten und ist, wenn das Gerät eine
   Form kennt, damit **vorbelegt** — beim ZQ06121 lautet die Frage
   *Spalten (bei 48 Elementen) — im Gerät hinterlegt: 4×12:* mit 12. Kennt das Gerät
   keine Form, lautet sie „Spalten (bei 48 Elementen):" mit einem Teiler nahe der
   Quadratwurzel (bei 48 also 6).
   Für den Balken **12** eintragen.

Ergebnis: **12 Spalten × 4 Zeilen** — auf beiden Wegen. Mit „als Zeile" liegen die Köpfe
nebeneinander in einer Reihe; bei der LED-Leiste der Doku-Demo sieht das so aus:

![Die vier Köpfe der LED-Leiste nach „als Zeile"](img/03_koepfe_als_zeile.png)

1. Vier Kopf-Zellen (`K1`–`K4`), je eine Rasterzelle.
2. „Speichern" — erst damit steht die Anordnung in der Gruppe.

```
Nach „als Block…" mit 12 Spalten (K1 = Kopf 1):
┌────┬────┬────┬────┬────┬────┬────┬────┬────┬────┬────┬────┐
│ K1 │ K2 │ K3 │ K4 │ K5 │ K6 │ K7 │ K8 │ K9 │K10 │K11 │K12 │
├────┼────┼────┼────┼────┼────┼────┼────┼────┼────┼────┼────┤
│K13 │K14 │K15 │K16 │K17 │K18 │K19 │K20 │K21 │K22 │K23 │K24 │
├────┼────┼────┼────┼────┼────┼────┼────┼────┼────┼────┼────┤
│K25 │K26 │K27 │K28 │K29 │K30 │K31 │K32 │K33 │K34 │K35 │K36 │
├────┼────┼────┼────┼────┼────┼────┼────┼────┼────┼────┼────┤
│K37 │K38 │K39 │K40 │K41 │K42 │K43 │K44 │K45 │K46 │K47 │K48 │
└────┴────┴────┴────┴────┴────┴────┴────┴────┴────┴────┴────┘
```

Dabei gilt:

* Das **Raster wächst selbst** auf die nötige Größe — es wird nie kleiner gemacht.
  Es wächst auch über 64 Spalten bzw. Zeilen hinaus, die Felder **„Spalten:"** und
  **„Zeilen:"** reichen aber nur bis 64 und zeigen dann 64.
  **Achtung:** Änderst du danach eines der beiden Felder von Hand, wird das Raster auf
  höchstens 64 × 64 zurückgesetzt, und Zellen außerhalb fallen weg. Auch
  **„Speichern"** merkt sich die Größe aus den beiden Feldern. Bleib darum bei
  Blöcken bis 64 Spalten bzw. Zeilen.
* Beim Rechteck — „als Block…" oder „wie im Gerät hinterlegt", per Rechtsklick wie per
  Knopf — wirken **„Pixel-Reihenfolge:"** und **„Montage-Drehung:"** aus Abschnitt 1: ein
  Panel, das ab Werk in Schlangenlinien zählt oder hochkant hängt, landet ohne Handarbeit
  richtig im Raster. Für die Auto-Gruppe gilt dasselbe, sobald das Profil eine
  Rasterform kennt (Abschnitt 1); „als Zeile" und „als Spalte" ignorieren sie.
* Eine Zelle, in der schon ein **anderes** Gerät steht, wird **nicht** überschrieben —
  der betroffene Kopf weicht auf die nächste freie Zelle aus. Ist das Raster voll,
  bleibt der Rest ungesetzt und LightOS sagt, wie viele Elemente untergekommen sind.
* Dasselbe Gerät steht **nie doppelt** im Raster: eine frühere Platzierung wird
  freigegeben, nicht verdoppelt.

**Eines kann nur dieser Weg:** Er nimmt das Zielgerät aus der Zelle **unter dem
Mauszeiger** (kein Suchen im Baum). Das Rechteck gibt es seit FM-40 auch links am
Knopf — dort allerdings nur in der hinterlegten Form, die freie Spaltenwahl
(„als Block…") bleibt dem Rechtsklick vorbehalten.

---

## 4. Weg B — die Knöpfe links (über die Baum-Auswahl)

*Am Touchscreen (Start mit `--touch`) ist das der bequemere Weg: Er braucht kein Ziehen.
Auch **„Bearbeiten…"** ändert Mitglieder und Reihenfolge ohne Drag&Drop.*

Links im Baum das Gerät **anklicken**, dann **„Köpfe einzeln → Raster ▾"**:

* **„wie im Gerät hinterlegt (4×12)"** — die Form aus dem Fixture-Profil, mit den
  echten Zahlen in Klammern. Ganz oben, weil sie die einzige Anordnung ist, die nicht
  geraten ist. Ausgegraut, wenn für das Gerät keine Form hinterlegt ist oder sie nicht
  zur Kopfzahl passt.
* „als Zeile (waagerecht)" — ein waagerechter Streifen
* „als Spalte (hochkant)" — ein senkrechter Streifen
* **„Köpfe zusammenfassen (eine Zelle)"** — der Rückweg (siehe Abschnitt 5)

Auch hier wächst das Raster vorher so weit, dass Streifen oder Rechteck in der
gewünschten Form überhaupt Platz haben — sonst würde die Ausweichregel die Köpfe
umbiegen und die Orientierung wäre genau falsch herum.

> **Fallstrick:** Die **blaue Markierung** im Baum zeigt nur, welche Geräte schon in
> dieser Gruppe liegen — sie ist **keine Auswahl**. Wenn LightOS nach dem Gerät fragt,
> obwohl doch etwas markiert aussieht, ist genau das der Grund: einmal auf die
> Gerätezeile klicken.

---

## 5. Panel als EIN Element neben die PARs — und wieder auseinander

**Zusammenfassen:**

* Rechtsklick auf **eine der Kopf-Zellen** → „zu einer Zelle zusammenfassen"
* oder links über „Köpfe einzeln → Raster ▾" → „Köpfe zusammenfassen (eine Zelle)"

Die 48 Kopf-Zellen werden durch **eine** Zelle ersetzt, und zwar an der Stelle des
**ersten** bisherigen Kopfes (Raster-Reihenfolge: Zeile, dann Spalte). Alle **anderen**
Geräte im Raster bleiben unangetastet.

**Danebenlegen:** Die Balken-Zelle steht nach dem Zusammenfassen dort, wo K1 lag — also
ganz links. Zieh sie zuerst in die **oberste Zeile, zweite Spalte**. Stell dann „Spalten:"
auf 3 und „Zeilen:" auf 1, zieh die beiden PAR aus dem Baum in die freien Zellen links und
rechts und klick „Speichern".

> ⚠️ **Erst die Rastergröße, dann die Geräte** — und zwar aus einem handfesten Grund:
> **Verkleinern entfernt Zellen außerhalb des neuen Rasters** — ohne Nachfrage. Wer erst
> auf Spalte 8 legt und danach auf 3 Spalten verkleinert, hat das Gerät aus der Gruppe
> geworfen, ohne es zu merken.

![PAR / LED-Leiste / PAR in einer Gruppe](img/04_leiste_zwischen_par.png)

*Im Bild: (1) die LED-Leiste als **eine** Zelle zwischen PAR 1 und PAR 8, (2) „Spalten:" 3 und
„Zeilen:" 1, (3) „Speichern".*

```
PAR / Balken / PAR — der Balken als EIN Element:
┌──────────┬──────────┬──────────┐
│ PAR links│ LED-Balk.│ PAR rechts│
└──────────┴──────────┴──────────┘
```

**Wieder auseinander:** Das 12 × 4-Rechteck braucht 48 freie Zellen ab der linken oberen
Ecke — in der Zeile PAR / Balken / PAR liegen die PAR genau dort. Stell deshalb zuerst
„Zeilen:" auf 5 und zieh die beiden PAR in die unterste Zeile; dann Rechtsklick auf die
Balken-Zelle → „aufteilen (48 Elemente)" → „wie im Gerät hinterlegt (4×12)" bzw.
„als Block…". Sonst weichen Köpfe aus, und zwei bleiben ungesetzt. Die PAR überleben den
Rundweg in jedem Fall.

---

## 6. Mehrere Matrizen zu einer zusammenlegen

Der Knopf **„⧉ Matrizen zusammenlegen…"** öffnet den Dialog „Matrizen zusammenlegen"
mit der Liste „Gruppen wählen (von oben nach unten gestapelt):".

![Dialog „Matrizen zusammenlegen"](img/05_matrizen_zusammenlegen.png)

*Im Bild: (1) die Liste mit zwei gewählten Gruppen (`PAR links`, `PAR rechts`), (2) OK.*

* Mindestens **zwei** Gruppen auswählen.
* Gestapelt wird in **Listenreihenfolge** (nicht in der Reihenfolge deiner Klicks):
  Raster untereinander, Spaltenzahl auf die breiteste Gruppe.
* Die Zellen behalten ihre Bedeutung — Kopf-Zellen bleiben **pro Kopf** ansprechbar.
* Ergebnis ist eine **neue** Gruppe im Ordner `Matrizen`. Die **Quellgruppen bleiben
  erhalten** (nichts wird ersetzt oder gelöscht).
* **Kommt dasselbe Gerät aus zwei Gruppen, gewinnen die Kopf-Zellen.** Liegt eine Bar
  in der einen Gruppe als **ganzes Gerät** und in der anderen **kopfweise**, steht sie im
  Ergebnis nur noch kopfweise; die Ganz-Zelle bleibt leer. Sonst führen zwei Zellen
  dasselbe Gerät, und welche davon am Ende auf DMX steht, entscheidet allein die
  Stapelreihenfolge. Die feinere Form kann alles, was die gröbere kann — vier gleiche
  Farben sind auch vier Farben. In den **Quellgruppen** ändert sich nichts.
* **Gleiche Form zweimal:** Liegt dasselbe Gerät in beiden Gruppen in der **gleichen**
  Form (zweimal als ganzes Gerät oder zweimal kopfweise), behält nur die weiter oben
  gestapelte Gruppe die Zelle; im späteren Raster bleibt dort eine Lücke. Doppelt steht es
  im Ergebnis nicht.

Typischer Fall: zwei Mehrkopf-Geräte mit je 1×4 Köpfen ergeben eine 4×2-Matrix, über die
ein Effekt dann als Fläche läuft.

* **„als Blöcke einsetzen (Herkunft bleibt, Änderungen wirken nach)"** (Haken unter der
  Liste): Statt die Zellen zu kopieren, steht jede gewählte Gruppe als **Block** im
  Ergebnis (siehe Abschnitt 6a). Damit bleibt sichtbar, woher jede Zeile kommt, und
  „Block in Einzelzellen aufteilen" führt jederzeit zurück. Ohne Haken wird wie bisher
  kopiert. Die Regel, dass ein Gerät nur einmal im Raster steht, gilt bei Blöcken nicht über Blockgrenzen.

> **Grenze, damit du sie nicht erst am Rig entdeckst:** Eine *ohne* Haken zusammengelegte
> Gruppe merkt sich nicht, woher welche Zeile stammt. Rückrechenbar ist dort nur das
> Aufteilen/Zusammenfassen **pro Gerät** aus den Abschnitten 3–5. Die Quellgruppen stehen
> aber noch da; im Zweifel arbeitest du weiter mit ihnen.

## 6a. Eine Gruppe als Block in eine andere Gruppe setzen

Für den Fall, dass ein fertig angeordnetes Panel-Raster als **ein** Element neben die PARs soll — auch
wenn das Panel aus **mehreren** Geräten besteht:

1. Die größere Gruppe öffnen, **Rechtsklick auf eine freie Zelle** → **„Gruppe als Block
   einsetzen"** → die gewünschte Gruppe wählen. Die Zelle ist die **linke obere Ecke**
   des Blocks; das Raster wächst bei Bedarf mit.
2. Der Block erscheint als gestrichelt umrandete Fläche mit dem Zeichen ▣ vor dem Gruppennamen. Ziehen an der
   Ecke verschiebt ihn als Einheit; Rechtsklick darauf bietet **„Block drehen (90° im
   Uhrzeigersinn)"**, **„Block in Einzelzellen aufteilen"** und **„Block entfernen"**.
3. **Speichern** nicht vergessen.

Gut zu wissen:

* Gespeichert wird nur der **Verweis**. Änderst du später die eingesetzte Gruppe, wirkt
  das sofort in der großen Gruppe nach — in Programmer, Matrix, EFX, virtueller Konsole
  und Bühnenansicht. **Umbenennen** bricht den Verweis nicht.
* **Löschst** du die eingesetzte Gruppe, werden ihre Zellen vorher als Einzelzellen in jede
  große Gruppe übernommen — dort verschwindet kein Gerät.
* Eine Gruppe kann sich nicht selbst enthalten, auch nicht über Umwege; solche Gruppen
  stehen gar nicht erst im Menü.
* Steht an einer Stelle des Blocks schon eine eigene Zelle, gewinnt die eigene Zelle.

---

## 7. Fallstricke in einem Absatz

* **„Speichern"** — ohne den Klick ist die schönste Anordnung nur Bildschirminhalt.
* **Rechtsklick löscht nicht mehr sofort.** Früher verschwand die Zelle beim Rechtsklick
  ohne Nachfrage; heute öffnet er das Menü, „Zelle entfernen" ist der erste Eintrag.
* **Volles Raster zerstört nichts** — es bleibt nur der Rest ungesetzt. Erst „Spalten:" /
  „Zeilen:" erhöhen, dann erneut aufteilen.
* **Die Warmweiß-Segmente des Balkens sind eine eigene Achse.** Farbeffekte über die 48
  Zonen lassen sie in Ruhe. Als eigene Zellen legst du sie über „Weiß-Segmente einzeln →
  Raster ▾" (hinterlegt: 1×8) — neben die Zonen oder in eine eigene Weiß-Gruppe; ein
  Matrix-Effekt (Stil RGB/RGBW) fährt sie dann mit der Helligkeit der Zelle.
  „zu einer Zelle zusammenfassen" räumt auch diese Weiß-Zellen mit ab.
* **Ein Gerät, das nur kopfweise im Raster steht**, gilt trotzdem als Mitglied der
  Gruppe — „Alle → Raster" legt es kein zweites Mal als ganzes Gerät ab.

---

## 8. Was heute (noch) nicht geht

* **Eine ganze Gruppe als ein Element in einer anderen Gruppe.** Das Zusammenfassen geht
  **pro Gerät**, nicht pro Gruppe. Solange das Panel *ein* gepatchtes Gerät ist — also im
  Beispielaufbau — reicht das vollständig aus; echte Gruppe-in-Gruppe steht als `FM-20`
  im Backlog.
* **Ohne hinterlegte Form wird geraten.** „wie im Gerät hinterlegt" und die Vorbelegung
  von „als Block…" gibt es nur, wenn das Profil eine Rasterform trägt (ZQ06121: 4×12).
  Fehlt sie, trag sie im Fixture-Generator unter *Pixel-Raster:* nach.
* **Bilder am Balken mit 48 Zonen** — die Bilder zeigen die LED-Leiste der Doku-Demo mit vier
  Köpfen (siehe Kasten ganz oben); ein GIF des ganzen Ablaufs fehlt noch.

---

**Kurz:** Gerät patchen → LightOS legt *Label* ` · Köpfe` an (mit hinterlegter Form
gleich als Rechteck, z. B. 12 × 4, sonst als eine Zeile) → für eine eigene Gruppe Tab
**Fixture-Gruppen** → Gerät als **eine** Zelle ins Raster ziehen → **Rechtsklick** →
„aufteilen (48 Elemente)" → „als Block…" → 12 Spalten → **12 × 4** → „Speichern".
Zurück per Rechtsklick → „zu einer Zelle zusammenfassen". Beides geht auch links über
„Köpfe einzeln → Raster ▾" (dort nur in der hinterlegten Form, ohne freie Spaltenwahl).

→ Weiter mit: [Farb-Matrix](../anleitung_farbmatrix/ANLEITUNG_FARBMATRIX.md) ·
[Matrix-Effekte](../anleitung_matrix_effekte/ANLEITUNG_MATRIX_EFFEKTE.md) ·
[Patchen & Fixture-Gruppen](../anleitung_patch_gruppen/ANLEITUNG_PATCH_GRUPPEN.md)
