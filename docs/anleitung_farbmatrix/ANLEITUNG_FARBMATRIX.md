# Anleitung: Farb-Matrix (RGB/RGBW-Effekte über eine Gerätegruppe)

> Die **Farb-Matrix** legt einen **Farbeffekt** über eine ganze Gerätegruppe — Lauflicht,
> Verlauf, Atmen, Feuer u. v. m. Das **Raster folgt der Gruppe** (jedes Gerät ist eine
> Zelle). Sie schreibt nur **Farbe** (kombinierbar mit einer Dimmer-Matrix als Helligkeits-Ebene).
> Für den konkreten *Blau-Weiß-Chase* siehe die Anleitung **Farbchase** — hier das allgemeine Prinzip.

> **Was du danach kannst:** eine Farb-Matrix für eine Gruppe anlegen, speichern und starten
> und dafür sorgen, dass die Geräte auch wirklich leuchten.

> **Wichtig – Helligkeit:** Eine **neu angelegte** Farb-Matrix schreibt nur R/G/B(/W) und
> lässt den **Dimmer-Kanal** in Ruhe. Geräte mit eigenem Dimmer, der standardmäßig auf 0 steht (z. B.
> Generic „LED PAR Dimmer+RGB 4ch"), bleiben deshalb **dunkel**, bis etwas den Dimmer öffnet:
> der Menüschalter **Programmer → „Farbe macht automatisch hell"** (bei neuen Shows aus), eine
> **Dimmer-Matrix** (Stil *Dimmer*) oder ein Wert im Programmer-Reiter **Intensity**. Geräte
> ohne Dimmer-Kanal leuchten sofort. Matrizen aus **älteren Shows** ziehen den Dimmer dagegen
> selbst auf; umschalten lässt sich das in der Oberfläche nicht (mehr dazu in Abschnitt 3).

---

## 1. Anlegen

1. In der Gruppen-Liste die **Gruppe** wählen (z. B. *Farb-Matrix (10)* = alle PAR + Spider).
2. Im Programmer den Reiter **Matrix** öffnen und **+ Neu** drücken.
3. In **Grundeinstellungen** den **Stil** wählen: **RGB** (reine Farbe) oder **RGBW**
   (mit Weiß-Kanal — z. B. Spider/RGBW-PAR).
4. Den **Algorithmus** wählen (siehe unten).
5. **💾 Speichern** drücken, dann in der Liste links **▶ Start**. Gestartet wird immer die
   **gespeicherte** Fassung — ungespeicherte Änderungen (Hinweis „● ungespeicherte Änderungen")
   wirken nicht auf den laufenden Effekt.

**Spalten/Zeilen** stellst du nicht von Hand ein: die **neue Matrix nimmt das Raster der
Programmer-Auswahl** — bei einer Gruppe deren Raster (auch 2D), bei loser Auswahl eine Zeile mit
allen Geräten. Die
neue Matrix gehört zu der Gruppe, die beim **+ Neu** aktiv war, und erscheint nur unter ihr in der
Liste. Steht „0 Fixtures", die Gruppe in der Gruppen-Liste **neu anklicken** und **Auswahl übernehmen**
drücken.

Die Liste zeigt neben den Matrizen der Gruppe auch solche **ohne Gruppenbindung** (mit
„· ohne Gruppe" markiert, die Kopfzeile nennt dann beide Anzahlen) — sie gehen so nie verloren.
Wer mit ungespeicherten Änderungen einen **anderen Effekt** in der Liste anklickt, wird gefragt:
**Speichern**, **Verwerfen** oder **Zurück** (bleibt beim bisherigen Effekt, Entwurf bleibt).
Bei der Art **Bild/Video** prüft der Editor die gewählte Datei vorher: unlesbare Bilder oder
Videos (und Videos, wenn das Zusatzpaket PyAV fehlt) werden abgelehnt („Nicht übernommen: …"),
nicht in den Medien-Ordner kopiert, und das bisherige Medium bleibt.

![Farb-Matrix im Editor (Stil RGB, Chase)](img/01_matrix_rgb.png)

## 2. Algorithmen (Auswahl)

Im Auswahlfeld (Klappliste) **Algorithmus** stehen u. a.: **Einfarbig** (volle Fläche), **Chase** (Lauflicht),
**Wischen**, **Welle**, **Farbverlauf**, **Regenbogen**,
**Füllen** (Schritt für Schritt), **Zufall**, **Farbüberblendung** (Crossfade),
**Strobe**, **Schachbrett**, **Radar**, **Spirale**, **Plasma (Sinus)**, **Windrad**,
**Atmen (Puls)**, **Feuer**, **Regen** und **Bild/Video**. (Seit FM-85 deutsch beschriftet; in
der Show-Datei stehen weiter die alten Schlüssel wie `Plain` oder `Sine Plasma`, ältere Shows
laden unverändert.) Die meisten Algorithmen nutzen 1–3 Farben (C1/C2/C3)
bzw. eine **Color Sequence**; manche (z. B. **Regenbogen**) nutzen **keine** Farbfelder und erzeugen
ihre Farben selbst — dort blendet der Editor die Farbauswahl aus.

> **Hinweis:** „Komet" und „Ripple" sind **keine eigenen Algorithmen mehr** — ein Komet ist
> jetzt ein **Chase** mit Schweif (Regler „Schweif (%)"), ein Ripple ist eine **Welle** mit
> Ursprung *radial*. Alte Shows mit diesen Namen laden weiterhin (Legacy-Migration).

- **„Farbe pro Runde wechseln" (color_cycle)** — nur bei Algorithmus **Chase**, in der Gruppe
  **Farben**: schaltet von Einzelfarbe auf eine ganze **Farbfolge** (Color Sequence) um — dann
  läuft der Chase z. B. Blau→Weiß→Grün.
- **Läufer-Anzahl / Schweif (%):** mehr/dichtere Läufer bzw. weicher Übergang hinter dem
  Läufer (0 % = harter Wechsel, 100 % = langer weicher Übergang). Beides nur bei Chase mit
  Bewegung *normal*.

## 3. Stil RGBW (Weiß-Kanal)

Mit **Stil RGBW** legt die Matrix den **gemeinsamen Weißanteil** einer Farbe auf die weiße LED
(Spider/RGBW-PAR): Reines Weiß kommt nur aus dem W-Kanal, Pastelltöne werden sauberer, reine
Farben (Rot, Grün, Blau …) bleiben unverändert. Ein eigener Weißanteil ist **nicht**
einstellbar.

**Ausnahme — eigene Weiß-Achse:** Gehören die Weiß-Emitter eines Geräts nicht 1:1 zu den
Farbzellen (z. B. die Warmweiß-Leiste des ZQ06121), schreiben die **Farbzellen** den
Weiß-Kanal nicht — auch nicht bei Stil RGBW; Weiß entsteht dort aus RGB. Die Weiß-Leiste fährt
eine Matrix nur über **eigene Weiß-Zellen** im Raster (Gruppen-Editor: „Weiß-Segmente einzeln →
Raster ▾“). Das geht mit Stil RGB und RGBW, nicht mit den Stilen Dimmer und Shutter; eine
Weiß-Zelle leuchtet so hell, wie der Effekt die Zelle berechnet. Ohne Weiß-Zellen im Raster
bleibt die Leiste dem Programmer oder einer Szene überlassen.

**Geräte mit eigener Weiß-Leiste und mehreren Dimmern.** Liegen Weiß-Segmente eines solchen
Geräts im Raster (Weiß-Felder aus dem Fixture-Gruppen-Editor), muss LightOS wissen, welcher
Dimmer welches Segment dimmt — das trägt man im Fixture-Editor ein (Spalte „Weiß-Segment“,
siehe `docs/FIXTURE_LIBRARY.md`, Abschnitt „Mehrere Dimmer und Weiß-Segmente“). Fehlt die
Angabe, steht unter der Vorschau ein gelber Hinweis. Was die Matrix dann tut, hängt davon ab,
ob sie die Dimmer selbst fährt („Dimmer mit treiben“; heute ohne eigenes Bedienelement —
**neue Matrizen fahren die Dimmer nicht**, Matrizen aus älteren Shows schon):

- **Matrix fährt die Dimmer** (ältere Shows): mit Zuordnung zieht sie genau den zugeordneten
  Dimmer auf, ohne Zuordnung **alle freien Dimmer des Geräts gemeinsam** — frei heißt:
  keinem anderen Weiß-Segment und keinem Farbteil zugeordnet (ein Dimmer direkt neben einem
  reinen RGB-Abschnitt fährt nie). Die Intensität der Matrix wirkt über diese Dimmer. Gibt es
  keinen freien Dimmer, bleibt das Segment hinter seinem Dimmer so hell, wie dieser steht.
- **Matrix fährt keine Dimmer** (neue Matrizen): die Dimmer gehören dir. Die Weiß-Segmente
  leuchten nur, wenn die Dimmer anderweitig offen sind (Programmer, Szene, Dimmer-Matrix) oder
  der Schalter **Programmer → „Farbe macht automatisch hell“** an ist — der öffnet dann **alle**
  Dimmer des Geräts, sobald eine Farbe oder ein Weiß leuchtet und nichts anderes einen Dimmer
  des Geräts fährt. Die Intensität der Matrix dimmt in diesem Fall das Weiß selbst. Die
  Zuordnung sorgt hier dafür, dass Weiß-Regler und Kommandozeile den richtigen Dimmer
  mitziehen.

## 4. Kombinieren

Farbe (diese Matrix) + Helligkeit (Dimmer-Matrix) + Bewegung (EFX) sind **getrennte Ebenen** über
denselben Geräten — siehe *Dimmer-Matrix* (relative Geschwindigkeit) und *EFX*. Stehen im
Programmer noch Farbwerte für diese Geräte, überdecken sie die Matrix — vorher **Programmer
leeren**. So sieht eine laufende Farb-Matrix aus:

![Farb-Matrix](../tutorial_matrix/gif/farb_matrix.gif)

→ **Schritt-für-Schritt-Beispiel** (Blau-Weiß-Chase mit Color Sequence): [Farbchase](../anleitung_farbchase/ANLEITUNG_FARBCHASE.md).

---

**Kurz:** Gruppe wählen → Matrix-Tab → **+ Neu** → **Stil RGB/RGBW** + Algorithmus (Raster folgt
der Gruppe) → optional „Farbe pro Runde wechseln" + Color Sequence → **💾 Speichern** →
**▶ Start**. Bleiben Geräte dunkel: Dimmer öffnen (siehe Kasten oben). Kombinierbar mit
Dimmer-Matrix (Helligkeit) und EFX (Bewegung).
