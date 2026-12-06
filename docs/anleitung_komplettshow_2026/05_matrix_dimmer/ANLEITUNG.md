# Matrix- und Dimmereffekte: Farbe und Dimmer sauber mischen

In dieser Anleitung lernst du, wie du in der Show `shows/Komplettshow_2026.lshow` einen Dimmer-Effekt und einen Farb-Effekt als zwei getrennte Matrix-Ebenen kombinierst – das Ergebnis ist ein rotes Lauflicht (alle PAR rot, wandernde Helligkeit). Der Trick: Farbe und Dimmer werden als zwei separate Matrizen über die gleichen Geräte gelegt.

## Schritte

1. Öffne den **Programmer** und wähle die Gruppe **"PAR"** aus. Wechsle in den Tab **"Matrix"**. Klicke auf **"+ Neu"** – es entsteht **"Matrix 1"** (an die gewählte Gruppe gebunden); für jede weitere Matrix wieder **"+ Neu"**.

![Programmer mit Matrix-Tab: Grundeinstellungen für Name, Algorithmus, Style, Spalten und Reihen, Vorschau sowie die Schaltflächen +Neu, ▶ Start und ■ Stop](img/01_matrix_tab.png)

2. Lege zuerst den **Dimmer-Effekt** an. Stelle ein:
   - **Style** = `Dimmer`
   - **Algorithmus** = `Chase`
   - **Spalten** = `8`
   - **Reihen** = `1`
   - **Name** = `PAR Dimmer Chase`

   Diese Matrix moduliert nur die Helligkeit der 8 PARs in einer Reihe.

![Großes Editor-Fenster der Matrix "PAR Dimmer Chase": Style Dimmer, Algorithmus Chase, Spalten 8, Reihen 1](img/02_dimmer_matrix_editor.png)

3. Lege nun die **Farbe als eigene Ebene** an. Klicke erneut auf **"+ Neu"** und stelle ein:
   - **Style** = `RGB`
   - **Algorithmus** = **Einfarbig** (Vollfläche; in der Show-Datei `Plain`)
   - **Farbe** = `Rot`
   - **Spalten** = `8`
   - **Reihen** = `1`
   - **Name** = `PAR Farbe Rot`

   Diese Matrix schreibt nur die Farbkanäle und liefert die durchgehend rote Vollfläche.

4. Starte **beide** Matrizen mit **"▶ Start"**. Die rote Farb-Matrix liefert die Farbe, die Dimmer-Matrix moduliert die Helligkeit darüber – das Ergebnis ist ein rotes Lauflicht. Das Badge **"FX2"** in der Bühne zeigt an, dass je Gerät zwei Effekte aktiv sind.

![Bühne: 8 PAR in Rot mit "FX2"-Badge und wandernder Helligkeit](img/03_mix_farbe_plus_dimmer_live.png)

![Animiertes rotes Lauflicht: rote Farbe mit durchwandernder Helligkeit](gif/mix_farbe_dimmer_chase.gif)

## So funktioniert das Mischen (Kern-Architektur)

- Die **Farb-Matrix** (Style `RGB`) schreibt **nur die Farbkanäle**, die **Dimmer-Matrix** (Style `Dimmer`) schreibt **nur den Dimmer-Kanal**. Weil beide unterschiedliche Kanäle ansteuern, überlagern sie sich sauber und stören sich nicht.
- Das ist **besser, als die Farbe live im Programmer** zu setzen: Eine eigene RGB-Matrix läuft mit der Show und ist per Virtueller Konsole schaltbar. (Seit 2026-06-24 gilt strikte Trennung: eine Farbe im Programmer zieht den Dimmer nicht mehr hoch — „Farbe macht automatisch hell" ist aus. Selbst eingeschaltet lässt es Geräte in Ruhe, deren Dimmer eine Funktion treibt.)

## Tipps und Fallen

- **Fixture-Bindung – richtige Gruppe wählen:** Im Programmer-Reiter **Matrix** nimmt eine mit **+ Neu** angelegte Matrix die Programmer-Auswahl als ihre Geräte und folgt ihr, bis du sie speicherst, eine andere Matrix anklickst oder den Reiter verlässt. Lass beim Bauen also die richtige Gruppe (hier "PAR") ausgewählt. Eine schon gespeicherte Matrix ändert ihr Geräte-Raster nie von selbst — nicht beim Öffnen des Reiters und nicht beim Auswahlwechsel —, sondern nur über den Knopf **Auswahl übernehmen**. Auch beim Laden einer Show folgt die Matrix der Auswahl nicht, das gespeicherte Geräte-Raster kommt unverändert aus der Datei. Es wird auch beim Auslösen über die Virtuelle Konsole genutzt.
- **Farbe als eigene Ebene:** Setze Farbe über eine eigene RGB-Matrix statt live im Programmer — so bleibt sie Teil der Show und lässt den Dimmer-Effekt unberührt.
- **Style "Dimmer" – früherer Absturz-Bug:** Beim Umstellen auf Style `Dimmer` gab es einen Absturz wegen eines fehlenden UI-Labels. Dieser Fehler wurde behoben.
