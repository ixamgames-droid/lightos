# 2D-Bühne und LED-Matrizen — Schritt für Schritt

> Nach diesen drei kurzen Anleitungen kannst du die 2D-Bühne bedienen (zoomen, auswählen,
> verschieben), eine LED-Matrix als Vorhang oder Ring anlegen und auf die Bühne stellen und die
> Ansicht an deinen Platz anpassen. Jede Anleitung beginnt mit einem GIF vom ganzen Ablauf,
> danach kommt ein Bild je Schritt.

Die Bilder stammen aus einer Übungs-Show im Probelauf (es geht kein DMX hinaus). Die 3D-Ansicht
(Traversen, Kamera, Strahlen) beschreibt die Anleitung
[3D-Bühne bauen & Geräte hängen](../anleitung_3d_visualizer_2026/ANLEITUNG_3D_BUEHNE.md).
Alle Anleitungen: [Übersicht](../ANLEITUNGEN.md).

---

## Anleitung 1: Die 2D-Bühne bedienen

![Ablauf: 2D-Bühne](img/a1_ablauf_2d_buehne.gif)

1. Öffne oben den Reiter **Bühne**. Tippe auf **2D**.
   ![Reiter Bühne, Ansicht 2D](img/a1_01_buehne.png)
2. Unten rechts ist die Zoom-Leiste. **+** vergrößert, **–** verkleinert. Der Knopf mit den
   zwei Pfeilen passt alles ins Bild.
   ![Zoom-Leiste](img/a1_02_zoom.png)
   Zoomen als GIF:
   ![Zoomen](img/a1_zoom_folge.gif)
3. Tippe ein Gerät an. Es bekommt einen gelben Ring. Daneben siehst du Typ, Farbe und
   Helligkeit.
   ![Gerät auswählen](img/a1_03_auswahl.png)
4. Halte das Gerät fest und zieh es an eine neue Stelle.
   ![Gerät verschieben](img/a1_04_ziehen.png)
5. Aus Versehen verschoben? Drück **Strg+Z**. Mit **Strg+Y** kommt die Änderung zurück.
   ![Rückgängig](img/a1_05_rueckgaengig.png)
6. Mehrere Geräte auf einmal: Zieh auf freier Fläche einen Rahmen. Alles darin ist ausgewählt,
   in der Reihenfolge der Gerätenummern (für Effekte und Fächer, die der Reihe nach laufen).
   ![Rahmen aufziehen](img/a1_06_rahmen.png)
7. Du findest nichts mehr? Tippe auf **Einpassen** (zwei Pfeile). Dann siehst du alle Geräte.
   Liegt der Rahmen „BÜHNE“ halb im Bild, passt LightOS ihn ganz mit ein.
   ![Einpassen](img/a1_07_einpassen.png)

---

## Anleitung 2: Eine LED-Matrix als Vorhang oder Ring anlegen

![Ablauf: LED-Matrix anlegen](img/a2_ablauf_led_matrix.gif)

1. Öffne den Reiter **Patchen**. Tippe auf **LED-Matrix…**.
   ![Knopf LED-Matrix](img/a2_01_patch.png)
2. Wähle bei **Bauform**, was du hast: Panel, Vorhang, Leiste, Ring oder Säule.
   ![Bauform](img/a2_02_bauform.png)
3. Gib einen Namen ein. Trag ein, wie viele Pixel breit und hoch die Matrix ist. Rechts siehst
   du sofort die Vorschau.
   ![Vorhang mit Vorschau](img/a2_03_vorhang.png)
   Ohne Namen geht es nicht. Dann steht unten rot „Modellname fehlt.“
   ![Meldung Modellname fehlt](img/a2_04_name_fehlt.png)
4. Lass **Gleich patchen ab Universum** an. Tippe auf **In Bibliothek speichern**.
   ![In Bibliothek speichern](img/a2_05_speichern.png)
5. Die Matrix steht jetzt als neue Zeile im Patch.
   ![Matrix im Patch](img/a2_06_gepatcht.png)
6. Wechsle zu **Bühne**. Die neue Matrix steht unter deinen anderen Geräten. Ihr Symbol zeigt
   die Bauform: ein Raster für Vorhang und Panel, einen Kranz für den Ring. Siehst du sie nicht,
   tippe auf **Einpassen**.
   ![Neue Matrix auf der Bühne](img/a2_07_buehne.png)
7. Zieh sie an ihren Platz, zum Beispiel an die Bühnenkante.
   ![Matrix platziert](img/a2_08_platziert.png)

Für einen **Ring** machst du das Gleiche. Wähle „Ring“ und z. B. 24 × 1 Pixel:

![Ring im Assistenten](img/a2_09_ring.png)
![Ring auf der Bühne](img/a2_10_ring_buehne.png)

Beim Ring heißen die Felder **Durchmesser** und **Bandbreite**. Die Vorschau zeigt die Pixel im Kreis,
der Pixelabstand gilt entlang des Rings.

**Gut zu wissen:** Der Assistent speichert die Matrix als Profil in deiner Gerätebibliothek.
Beim Speichern der Show kommt dieses Profil mit in die Show-Datei. Öffnest du die Show auf einem
Rechner, der das Profil nicht hat, legt LightOS es dort als eigenes Profil an und sagt dir das
beim Laden. Die Matrix bleibt also nicht dunkel.

---

## Anleitung 3: Die Ansicht anpassen und speichern

![Ablauf: Ansicht anpassen](img/a3_ablauf_ansicht.gif)

1. Oben findest du **Liste**, **Editor** und **Karte**. Damit blendest du Teile ein und aus.
   ![Knöpfe Liste, Editor, Karte](img/a3_01_knoepfe.png)
2. **Liste** aus: Die Geräteliste links verschwindet. Die Bühne wird breiter.
   ![Liste ausgeblendet](img/a3_02_liste_aus.png)
3. **Karte** aus: Die kleine Übersicht unten rechts verschwindet.
   ![Karte ausgeblendet](img/a3_03_karte_aus.png)
4. **Editor** aus: Die Einstellungen rechts (Breite, Höhe, Raster) verschwinden.
   ![Editor ausgeblendet](img/a3_04_editor_aus.png)
5. Drück **Strg+S**. Die Lage aller Geräte wird mit der Show gespeichert.
   ![Show speichern](img/a3_05_speichern.png)

**Tipp:** Ist das Fenster klein, blende **Karte** und **Liste** aus. Dann bleibt mehr Platz für
die Bühne. Ist die Bühnenfläche sehr klein, blendet sich die Karte von selbst aus und die
Zoom-Leiste wird schmaler. Wird das Fenster wieder größer, ist die Karte wieder da.
