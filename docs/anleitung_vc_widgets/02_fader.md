# Fader (Schieberegler) (`VCSlider`)

> Ein vertikaler Schieberegler, der einen Wert von 0–100 % live regelt – je nach Modus z. B. einen DMX-Kanal, einen Submaster, den Grand Master, das Tempo (BPM) oder die Helligkeit/das Tempo eines Effekts.

![Fader (Schieberegler)](img/VCSlider.png)

## Wozu & was es steuert

Der Fader ist das klassische Bedien-Element zum stufenlosen Regeln eines einzelnen Werts. Was genau er regelt, legt der **Modus** fest (siehe Tabelle unter [Einstellungen](#einstellungen)): vom einzelnen DMX-Kanal über Submaster und Grand Master bis hin zu Tempo-Faders und Effekt-Mastern (Helligkeit, Tempo, beliebiger Effekt-Parameter). Sein interner Hub ist immer 0–255; über **Min/Max** und **Invertieren** kann der tatsächlich ausgegebene Bereich eingeschränkt oder umgedreht werden.

## So sieht es aus & Bedienung im Betrieb

Das Element zeigt eine senkrechte Schiene mit einem hellen Griff (Knob). Der Bereich unter dem Griff ist blau gefüllt (Pegelanzeige). Oben steht der aktuelle Ausgabewert in **Prozent** (im Screenshot `0%`), unten die **Beschriftung** (im Screenshot `Tempo`). Der Prozentwert ist immer der *tatsächliche* Ausgabewert – eine gesetzte Min/Max-Grenze oder Invertierung ist also direkt ablesbar.

Bedienung (nur außerhalb des Bearbeiten-Modus, also im Betrieb):

| Geste | Wirkung |
|---|---|
| **Linksklick + Ziehen** (nach oben/unten) | Setzt den Wert. Hochziehen erhöht, runterziehen verringert – relativ zur Klickposition. Der Wert ändert sich proportional zur Schienenlänge. |
| **Mausrad** | Eine Rasterstufe = 5 Punkte (von 255). Rad hoch = mehr, Rad runter = weniger. |
| **Klick allein (loslassen)** | Setzt nur den Startpunkt fürs Ziehen; ohne Bewegung ändert sich nichts. |

Es gibt **keine** Doppelklick-Sonderfunktion im Betrieb – Doppelklick im Bearbeiten-Modus öffnet die Einstellungen (siehe Übersicht in der [README.md](README.md)).

Kleine Status-Marker im Element:

- **Gelbes `⇅` oder `▯` oben links** – `⇅` = Fader ist invertiert, `▯` = ein Teilbereich (Min/Max) ist gesetzt. Der Prozentwert oben spiegelt das bereits wider.
- **Cyan-Punkt oben rechts** – eine MIDI-Bindung (CC oder Pitchbend) ist aktiv.
- **Zeichen `+` / `−` / `◐` unten links** neben der Spur – der Fader ist fest an einen **Modify-Effekt** gebunden; das Zeichen nennt dessen Betriebsart: `+` Addieren (Bernstein), `−` Abziehen (Blau), `◐` Abdunkeln (Grau). Mit der Maus darüber erklärt ein Tooltip die Betriebsart. Mehr dazu: [Dimmer-Matrix, Abschnitt 5](../anleitung_dimmermatrix/ANLEITUNG_DIMMERMATRIX.md#5-modify-effekt-auf-laufende-effekte-addieren-abziehen-abdunkeln).

  ![Nahaufnahme zweier Effekt-Fader: „Welle“ mit bernsteinfarbenem + (1) und „Abdunkeln“ mit grauem ◐ (2), jeweils unten links neben dem Spurende über der Beschriftung](img/07_modify_zeichen_fader.png)

- **Gelbe Strich-Linie + `⊘▲`/`⊘▼` (Soft-Takeover)** – nur wenn „Pickup" aktiv ist und der Fader nach einem Bank-/Seitenwechsel auf das Durchfahren des physischen Reglers wartet (siehe [MIDI & Tastatur](#midi--tastatur)). Die gestrichelte Linie markiert den Ziel-(VC-)Wert, der zweite gelbe Strich die aktuelle physische Reglerposition, der Pfeil die Richtung, in die der physische Regler bewegt werden muss.

Ist „Touch-Lock" für die VC aktiv, ignoriert der Fader Maus/Touch (reine Anzeige); MIDI/APC regelt weiter (siehe [README.md](README.md)).

## Einstellungen

![Einstellungen](img/dialog_VCSlider.png)

Doppelklick (im Bearbeiten-Modus) öffnet den Dialog „Fader Einstellungen". Der Dialog blendet kontextabhängig nur die zum gewählten **Modus** passenden Felder ein; Beschriftung, Modus und die Wert-Leitplanken (Invertieren/Min/Max) sind immer sichtbar.

| Einstellung | Bedeutung | Werte/Optionen |
|---|---|---|
| **Beschriftung** | Text unten am Fader. | Freitext |
| **Modus** | Was der Fader regelt (Details unten). | `Effekt-Helligkeit`, `Effekt-Tempo`, `Effekt-Parameter`, `Programmer-Attribut`, `Gruppen-Dimmer`, `Feature-Dimmer (Gruppe)`, `Submaster`, `Grand Master`, `Bildschirm-Master (alle Bildschirme)`, `Speed (alle Effekte)`, `Tempo (BPM)`, `Tempo-Bus (BPM)`, `Playback (Executor)`, `DMX-Kanal (Level)` |
| **Parameter (Effekt-Parameter)** | Nur Modus *Effekt-Parameter*: welcher Parameter des gebundenen Effekts geregelt wird. Die Liste zeigt die echten Parameter des Effekts (Label + Key); eigener Key tippbar. | Auswahl/Freitext (z. B. `speed`) |
| **Steuert** | Aufklappbare Liste der Effekte/Funktionen, die der Fader steuert (nach Namen). Je Zeile ein eigener Parameter wählbar, mit ✕ entfernbar, „+ Funktion/Effekt hinzufügen". Maßgeblich bei den Effekt-Modi (überschreibt das Slot-Feld) – ermöglicht einen Gruppen-Submaster über mehrere Effekte. | Effekt-/Funktionsliste + je Zeile Parameter |
| **Reichweite (Programmer/Submaster)** | Modi *Programmer-Attribut* und *Submaster*: auf welche Fixtures der Fader wirkt. Beim Submaster = *Alle Geräte* ist es der bisherige globale Submaster. **Mehrkopf-Geräte:** meint die Reichweite einzelne **Köpfe** statt ganzer Geräte, dimmt der Submaster genau diese Köpfe – siehe [Submaster pro Kopf](#submaster-pro-kopf). | `Alle Geräte` (alle gepatchten), `Nur Auswahl` (aktuelle Programmer-Auswahl; im Programmer-Modus → alle bei leerer Auswahl, beim Submaster → keine Wirkung), `Feste Gruppe` (eine fest gewählte Gruppe, unabhängig von der Live-Auswahl) |
| **Feste Gruppe** | Fixture-Gruppe für Reichweite = *Feste Gruppe* (Programmer/Submaster) bzw. für die Modi *Gruppen-Dimmer* und *Feature-Dimmer (Gruppe)*. | Auswahl vorhandener Gruppen / Freitext |
| **Feature (Feature-Dimmer)** | Nur Modus *Feature-Dimmer (Gruppe)*: welche Feature-Gruppe der Dimmer skaliert. | `Intensity`, `Color`, `Gobo`, `Beam`, `Position`, `Effect` |
| **Attribut (Programmer)** | Nur Modus *Programmer-Attribut*: welches Attribut der Fader auf den Fixtures setzt (Standard `intensity`). Liste = bekannte Attribute (Label + Key), eigener Key tippbar – so wird z. B. ein LAS-Speed-Fader auf `gobo_rotation` baubar. | Auswahl/Freitext (z. B. `intensity`, `gobo_rotation`) |
| **Hinweis** | Gelbe Zeile gleich unter **Steuert**, nur in den Effekt-Modi mit festem Ziel: erscheint, wenn eine Taste oder ein anderer Fader an denselben Geräten denselben Baustein steuert — Dimmer, Farbe, Bewegung oder Gobo. Sie nennt den anderen Effekt und wer gewinnt. Fehlt der Haken „bei 0 wirklich stoppen (sonst nur runterregeln)", endet sie mit „Dieser Fader hält den Effekt auch bei 0 am Laufen — er belegt die Geräte dann weiter.“ Ist der Haken gesetzt, liegt derselbe Effekt aber noch auf einem zweiten Fader ohne Haken, steht dort „Ein anderer Fader hält „…“ auch bei 0 am Laufen — der Effekt belegt die Geräte dann weiter.“ Reine Auskunft, ändert und sperrt nichts. Siehe [Wer gewinnt?](../anleitung_prioritaeten/ANLEITUNG.md#7-hinweis-bei-überschneidungen) | Nur Anzeige; der Tooltip zeigt die vollständige Liste |
| **Wert bei 0 % (Programmer)** | Nur Modus *Programmer-Attribut*: Kanalwert, den der Fader bei 0 % ausgibt. Bildet den Fader auf ein Kanal-Teilband ab (z. B. Laser-Speed-Anfang `192`). | 0–255 |
| **Wert bei 100 % (Programmer)** | Nur Modus *Programmer-Attribut*: Kanalwert, den der Fader bei 100 % ausgibt (Ende des Teilbands, z. B. `223`). Zusammen mit *Wert bei 0 %* der eigentliche Dynamik-Bereich – unabhängig von den Leitplanken *Wert min/max*. | 0–255 |
| **Live-Edit-Slot (EFFECT)** | Nur Effekt-Modi: ohne feste Funktions-ID wird der Effekt aus diesem benannten Slot bearbeitet (von einem Effekt-Pad gesetzt) statt des global aktiven. | Freitext (z. B. `MH`, `MX`) |
| **Tempo-Bus** | Nur Modus *Tempo-Bus (BPM)*: welcher Tempo-Bus gesetzt wird. | `(aktiver/Default-Bus)`, `Bus A`, `Bus B`, `Bus C`, `Bus D` |
| **Effekt An/Aus (EFFECT-Modi)** | Nur Effekt-Modi: Verhalten am unteren Anschlag. An = Fader steuert An/Aus (Wert > 0 startet den Ziel-Effekt, Wert 0 stoppt ihn wirklich). Aus = Fader regelt nur; den Effekt separat per Taste starten. | Checkbox „bei 0 wirklich stoppen (sonst nur runterregeln)" |
| **Invertieren** | Dreht die Wirkrichtung um: ganz oben = Min, ganz unten = Max. Gilt für **alle** Modi. | Checkbox „Fader invertieren (oben = klein)" |
| **Wert min** | Unterer Ausgabewert (Leitplanke). Der Fader regelt nie darunter (z. B. Dimmer, der nie ganz aus geht). Gilt für alle Modi. | 0–255 |
| **Wert max** | Oberer Ausgabewert (Leitplanke). Der Fader regelt nie darüber (z. B. Speed-Fader, der bei 70 % deckelt). Gilt für alle Modi. | 0–255 |
| **DMX-Universe (Level-Modus)** | Nur Modus *DMX-Kanal (Level)*: Ziel-Universum. Wird bei Bedarf angelegt. | Ganzzahl (1-basiert) |
| **DMX-Kanal (Level-Modus)** | Nur Modus *DMX-Kanal (Level)*: Ziel-Kanal im Universum. | Ganzzahl |
| **Playback Executor-Slot** | Nur Modus *Playback (Executor)*: der Executor-Slot-Index (0-basiert), dessen Fader dieser Regler steuert. Eigenes Feld – „nicht gesetzt" = kein Slot (der Fader wirkt dann nicht). | Ganzzahl ≥ 0 oder „nicht gesetzt" |
| **Slot/Funktions-ID (Playback/Effekt)** | Nur in den **Effekt-Modi** sichtbar (unter „Erweitert"): Effekt-Funktions-ID(s). Mehrere IDs mit Komma = Gruppe. Leer = aktiver Effekt. Die „Steuert"-Liste überschreibt dieses Feld. Setzt **nicht** den Playback-Slot – dafür dient das eigene Feld *Playback Executor-Slot*; in Playback-Mode wird dieses Feld gar nicht angezeigt. | Ganzzahl(en), kommagetrennt |
| **Art** | Art der MIDI-Bindung: **CC** (Fader mit Controller-Nummer, z. B. APC mini) oder **Pitchbend (Motorfader, 14 Bit)** für Mackie-Control- und X-Touch-Pulte. Bei Pitchbend gibt es keine Nummer – der Fader ist sein MIDI-Kanal. | CC / Pitchbend |
| **CC-Nummer (-1=keine)** | MIDI-Controller-Nummer für die CC-Bindung. Bei Art *Pitchbend* gesperrt. | -1 (keine) bis 127 |
| **Motorfader nachführen** | Nur bei *Pitchbend* mit festem Kanal: der Motor des Pult-Faders folgt dem Wert in LightOS (MIDI-17). Solange du den Fader bewegst oder berührst, wartet er. Gespeichert wird der Haken nur, wenn er gesetzt ist. | aus |
| **MIDI-Kanal (0=alle)** | MIDI-Kanal der Bindung. Bei *Pitchbend* den Kanal des Faders wählen (Fader 1 = Kanal 1 …); mit „Alle“ bewegt jeder Fader des Pults diesen Regler. | 0 (Alle) bis 16 |

### Die Modi im Klartext

| Modus | Wirkung |
|---|---|
| **DMX-Kanal (Level)** | Schreibt den Wert direkt auf einen festen DMX-Kanal im gewählten Universum (0–255). Das Universum wird bei Bedarf automatisch angelegt. |
| **Playback (Executor)** | Setzt den Fader-Wert (0–100 %) eines Playback-Executors. Die Slot-Nummer ist der Executor-Index. Ändert jemand den Pegel von außen (Fernbedienung, OSC, MIDI, Executor-Leiste), zieht der Fader ihn binnen einer knappen halben Sekunde nach – nur als Anzeige, ohne etwas zurückzuschicken, und nicht, solange du ihn hältst oder die Konsole bearbeitest (VCB-50). |
| **Submaster** | Setzt einen Output-Submaster (0–100 %) – multiplikativ, kombiniert sich sauber mit Grand Master und Gruppen-Dimmer. Jeder Fader hat seinen **eigenen** Submaster-Slot; zwei Submaster-Fader auf denselben Geräten multiplizieren sich also, statt sich zu überschreiben. Auf welche Geräte (oder Köpfe) er wirkt, legt die *Reichweite* fest. |
| **Grand Master** | Steuert die globale Gesamthelligkeit der gesamten Ausgabe (0–100 %). |
| **Bildschirm-Master (alle Bildschirme)** | Master-Dimmer (Kanal 1) **aller** gepatchten Bildschirme (Beamer, Monitor, Video-Wall) – ohne Gruppe. Setzt nur diesen einen Programmer-Wert: Bereichs-Dimmer und Farbe bleiben, wie sie sind (Farbe zieht den Dimmer nie mit und umgekehrt). BLACKOUT und Grand Master gewinnen weiter. |
| **Programmer-Attribut** | Setzt ein Programmer-Attribut (Standard `intensity`) auf den betroffenen Fixtures. Welche Fixtures: siehe *Reichweite*. |
| **Tempo (BPM)** | Steuert das globale Tempo von 30 bis 300 BPM. Beat-Effekte folgen. Das Ziehen erzwingt den manuellen Tempo-Modus (der Fader wird zur Tempo-Quelle). |
| **Speed (alle Effekte)** | Skaliert die Geschwindigkeit **aller laufenden** zeitbasierten Effekte (Chaser, Sequence, Carousel, RGB-Matrix, EFX) von 0,1× bis 4,0×. |
| **Effekt-Helligkeit** | Helligkeits-Master eines Effekts oder einer Effekt-Gruppe (0–100 %). Leer = aktiver Effekt. |
| **Effekt-Tempo** | Tempo-Master eines Effekts oder einer Gruppe (0,1× bis 4,0×). Leer = aktiver Effekt. |
| **Effekt-Parameter** | Bildet den Fader (0–255) auf den Wertebereich eines beliebigen Effekt-Parameters ab (Key im Feld *Parameter*). Bei mehreren Zielen kann je Effekt ein eigener Parameter gelten (Spalte in der „Steuert"-Liste). |
| **Gruppen-Dimmer** | Multiplikativer Dimmer für eine feste Fixture-Gruppe (*Feste Gruppe*) – skaliert deren Helligkeit (0–100 %). |
| **Feature-Dimmer (Gruppe)** | Multiplikativer Dimmer für eine WÄHLBARE Feature-Gruppe (Intensity/Color/Gobo/Beam/Position/Effect) einer festen Fixture-Gruppe – skaliert nur dieses Feature (0–100 %). |
| **Tempo-Bus (BPM)** | Steuert die BPM eines benannten Tempo-Bus (A/B/C/D) von 30 bis 300, unabhängig vom globalen Leader. Leer = aktiver/Default-Bus. |

## Submaster pro Kopf

Ein Mehrkopf-Gerät (Hydrabeam 4000, LED Moving Bar 4×, Spider …) lässt sich mit einem Submaster-Fader **kopfweise** dimmen – nicht nur als ganzes Gerät. Nötig ist dafür kein neues Feld am Fader: es zählt schlicht, ob die eingestellte **Reichweite** Köpfe meint oder ganze Geräte.

**Zwei Wege:**

| Weg | Reichweite | Woher die Köpfe kommen |
|---|---|---|
| **Fest (empfohlen)** | `Feste Gruppe` | Die Gruppe enthält Kopf-Zellen – angelegt im Fixture-Gruppen-Editor über **„Köpfe einzeln → Raster"** (als Zeile / als Spalte). Diese Zuordnung liegt in der Show, der Fader wirkt also nach dem Neuladen unverändert. |
| **Live** | `Nur Auswahl` | Die aktuelle Programmer-Auswahl – sind dort einzelne Köpfe gewählt, folgt der Fader ihnen. |

Bei Reichweite `Alle Geräte` gibt es keine Kopf-Einschränkung (globaler Submaster).

**Wichtig – „alle Köpfe" ist das ganze Gerät.** Deckt die Reichweite *sämtliche* Köpfe eines Geräts ab, verhält sich der Fader wie ein ganz normaler Geräte-Submaster (er dimmt also auch den gemeinsamen Master-Dimmer). Das betrifft besonders die beim Patchen **automatisch angelegte Gruppe „… · Köpfe"**, die alle Köpfe enthält: ein Fader darauf tut genau das, was er immer getan hat. Kopfweise wird es erst, wenn du **einen Teil** der Köpfe meinst.

**Was der Kopf-Fader anfasst – und was nicht:**

- Er skaliert nur Kanäle, die es **je Kopf wirklich gibt**: den eigenen Dimmer des Kopfes, falls das Profil einen hat – sonst dessen eigene Farbkanäle (der häufige Fall: ein Gerät mit einem Master-Dimmer und vier RGB-Bänken wird kopfweise über die Farbe gedimmt).
- Als „je Kopf" zählt ein Kanaltyp nur, wenn er **genau so oft** im Profil vorkommt, wie das Gerät Köpfe hat. Manche Profile haben nämlich **Zonen-Dimmer** – z. B. `Frost FX Bar W` mit 14 Pixeln, aber nur zwei Dimmern (einer für alle weißen, einer für alle farbigen Pixel). Solche Zonen-Kanäle sind keine Kopf-Kanäle und bleiben unangetastet.
- Ein von allen Köpfen **geteilter Master-Dimmer bleibt unangetastet**. Das ist Absicht: würde „Kopf 2" ihn herunterziehen, ginge das ganze Gerät dunkel.
- Hat ein Gerät **gar keine** kopf-eigenen Helligkeits- oder Farbkanäle, hat der Fader dort ehrlich keine Wirkung – er dimmt dann *nicht* ersatzweise das ganze Gerät.
- Pan/Tilt/Gobo werden nie gedimmt (wie beim Grand Master).
- Stellst du ein Gerät später auf einen anderen **Kanal-Modus** um, werden Kopf-Angaben, die es dort nicht mehr gibt, verworfen – der Fader fällt dann auf „ganzes Gerät" zurück, statt stillschweigend den falschen Kopf zu dimmen.

Kopf-, Geräte- und globale Submaster **multiplizieren sich**: ein Gerät auf 50 % und dessen Kopf 2 zusätzlich auf 50 % ergibt für diesen Kopf 25 %, für die anderen Köpfe 50 %.

> Gemeint ist die Kopf-Reihenfolge des Profils (N-tes Kanal-Vorkommen = N-ter Kopf). Welche physische Lampe das am realen Rig ist, ist Gegenstand der Hardware-Prüfung HW-1.

## Bindung an einen Effekt

In den Modi **Effekt-Helligkeit**, **Effekt-Tempo** und **Effekt-Parameter** wirkt der Fader live auf einen Effekt. Gebunden wird über die **„Steuert"-Liste** (maßgeblich) bzw. ersatzweise über die **Funktions-ID** im Slot-Feld:

- **Feste Bindung:** Effekt(e) in der „Steuert"-Liste hinzufügen (Button „+ Funktion/Effekt hinzufügen"). Mehrere Effekte = Gruppen-Submaster: der Fader regelt sie gemeinsam. Im Modus *Effekt-Parameter* lässt sich je Effekt ein eigener Parameter wählen (Standard-Parameter, falls keiner gesetzt).
- **Ohne feste Bindung (leer):** Es wirkt der gerade *aktive* Effekt – oder, wenn ein **Live-Edit-Slot** gesetzt ist, der von einem Effekt-Pad in diesen Slot gelegte Effekt.

Die eigentliche Live-Wirkung läuft über die gemeinsame Naht `src/core/engine/effect_live.py` (`list_params`/`set_param`/`do_action`); das Widget speichert nur die Effekt-ID. Dieselbe Bindung nutzt auch MIDI (siehe [README.md](README.md)). Über **Effekt An/Aus (EFFECT-Modi)** kann der Fader zusätzlich starten/stoppen: An = Wert > 0 startet den Ziel-Effekt (falls nicht laufend), Wert 0 stoppt ihn; Aus = der Fader regelt nur, der Effekt muss separat gestartet werden (bei 0 läuft er mit Wert 0 weiter).

### Sternchen „live bearbeitet" (UI-129)

Ist ein Fader in einem der Effekt-Modi fest an **genau einen** Effekt gebunden und wurde dieser live verändert, zeigt er in einer freien oberen Ecke (links, sonst rechts) ein kleines gelbes Sternchen; der Tooltip sagt „live bearbeitet". Fader ohne feste Bindung (aktiver Effekt / Live-Edit-Slot) und Gruppen-Fader zeigen keins. Der Stern verschwindet bei **Reset Live**, **Commit** und beim Laden einer Show und wird nicht gespeichert. Dasselbe gilt für den Encoder.

## MIDI & Tastatur

Der Fader unterstützt **MIDI Lernen** für **CC** und **Pitchbend** (kein Note); eine **Tasten-Zuweisung gibt es nicht** (ein Fader braucht einen kontinuierlichen Wert, keinen Tastendruck).

- **Zuweisen:** Im Dialog die **CC-Nummer** (0–127) und optional den **MIDI-Kanal** (0 = alle) eintragen – oder per Rechtsklick „MIDI Lernen…" den nächsten eingehenden CC lernen. Aktive Bindung = Cyan-Punkt oben rechts.
- **Wirkung:** Eingehende CC-Werte (0–127) werden absolut auf 0–255 (0–100 %) abgebildet. Es zählt nur die als CC gebundene Nummer auf dem passenden Kanal.
- **Motorfader (Mackie Control, X-Touch):** Diese Pulte senden ihre Fader nicht als CC, sondern als **Pitchbend** – je Fader ein MIDI-Kanal, der Wert mit 14 Bit (16 384 Stufen statt 128). Zuweisen: Rechtsklick „MIDI Lernen…“ und den Fader am Pult bewegen (die Note, die der Berührungssensor beim Anfassen schickt, wird dabei übergangen), oder im Dialog **Art = Pitchbend** und den Kanal eintragen. Damit erreicht der Regler alle 256 Stufen; mit CC ist es nur jede zweite. **VC-Fader nachführen (MIDI-17):** im Eigenschaften-Dialog bei *Art = Pitchbend* und festem Kanal den Haken **„Motorfader nachführen“** setzen – dann fährt der Motor mit, wenn sich der Wert in LightOS ändert (Maus, Seitenwechsel, Grand Master von woanders); nach einem Seitenwechsel fährt er auf den Wert der neuen Seite. Ohne Haken hilft „Pickup“ gegen Sprünge. Ebenso nachgeführt werden Motorfader, die in der **MIDI-Ansicht** an einen Executor-Fader oder den Grand Master gebunden sind: Mapping-Zeile wählen, **Feedback...** und die Frage „Motorfader nachführen?“ bestätigen (MIDI-14). Solange du den Fader bewegst oder berührst (Berührungssensor nach Mackie-Belegung, MIDI-15), sendet LightOS nichts an seinen Motor. Das gilt auch, wenn du bei gehaltenem Fader die Bank wechselst: der Fader der neuen Bank wartet, bis du loslässt, und fährt dann auf seinen Wert. Hat der Motor den Fader auf den Wert gefahren, ist kein „Pickup“ mehr nötig — der nächste Griff wirkt sofort.
- **Soft-Takeover / „Pickup":** Ein globaler VC-Schalter für nicht-motorisierte Controller (z. B. APC mini). Nach einem Bank-/Seitenwechsel steht der physische Regler meist woanders als der VC-Wert. Bei aktivem Pickup übernimmt der Fader erst, wenn der physische Regler den aktuellen VC-Wert **einmal durchfährt** – so gibt es keinen Sprung. Bis dahin zeigt das Element den gelben Pickup-Hinweis (Ziel-Linie + Geist-Position + `⊘▲`/`⊘▼`-Richtungspfeil) und ignoriert MIDI.

## Motorpult als Ganzes einfügen

Ein Motorpult im **Mackie-Control-Modus** (Mackie MCU, Behringer X-Touch, iCON u. a.) musst du nicht Fader für Fader einrichten:

1. Am Pult den MC-Modus einschalten. Beim X-Touch: **SELECT 1** gedrückt halten und einschalten, mit Encoder 1 **MC** wählen, mit Encoder 2 den Anschluss (USB, MIDI oder Netz), mit SELECT 1 speichern. Ab Werk steht er auf HUI.
2. In LightOS **E/A → MIDI**: das Pult als Eingang **und** Ausgang wählen. Über den Ausgang fahren die Motoren und leuchten die Tasten.
3. **„Controller-Profile…“** öffnen, **„Mackie Control (MC-Modus)“** wählen und **„In Virtual Console einfügen“** drücken.

Auf der **aktuellen Seite** der Virtual Console liegen dann, unter dem, was dort schon war:

- **8 Kanalzüge**, je mit einem Drehregler (V-Pot, MIDI-Modus „Relativ (Mackie)“), den Tasten **REC, SOLO, MUTE, SELECT** und einem **Fader** (Pitchbend auf Kanal 1–8, Haken „Motorfader nachführen“ an);
- den **Master-Fader** (Pitchbend Kanal 9) als **Grand Master**.

Liegen auf der Seite schon Elemente mit denselben Pult-Signalen (z. B. die Vorlage ein zweites Mal), fragt LightOS vorher nach. Wähle dann besser eine freie Seite. Ist ein **APC mini** angeschlossen und belegt er den MIDI-Ausgang, schickt LightOS keine Motor- und LED-Befehle dorthin: die Pads des APC behalten ihre Farben, das Motorpult bekommt dann aber auch nichts. Wähle in der MIDI-Ansicht als Ausgang das Motorpult.

Ein Strg+Z in der Virtual Console nimmt das ganze Einfügen zurück. Danach weist du den Fadern und Tasten per Rechtsklick ihre Funktionen zu. Bewegst du einen Fader am Pult, folgt der VC-Fader. Änderst du ihn in LightOS (Maus, Seitenwechsel), fährt der Motor nach. Die Tasten-LEDs am Pult zeigen, ob die Taste in LightOS leuchtet (Haken **„LED am Pult zeigt den Zustand“** im Tasten-Dialog). Ohne Funktion leuchtet eine Taste nur, solange du sie drückst.

Ein **Extender** (z. B. X-Touch Extender) ist ein eigenes Gerät mit eigenem Anschluss und derselben Belegung. Er wird **noch nicht unterstützt**: Die Virtual Console unterscheidet nicht, von welchem Gerät ein Signal kommt. Fader 1 am Extender und Fader 1 am Hauptgerät steuern deshalb denselben VC-Fader, auch mit einer zweiten Vorlage. LightOS spricht außerdem nur über **einen** MIDI-Ausgang, Motoren und LEDs eines zweiten Geräts bleiben stehen. Die Belegung steht im Profil; Tasten, die je nach Gerät anders liegen, sind dort als „unsicher“ markiert. An echter Hardware ist das noch nicht geprüft.

## Tipps & Fallen

- **Prozentanzeige = Ausgabewert, nicht Reglerposition.** Bei gesetztem Min/Max oder Invertierung zeigt der Wert oben den tatsächlichen Ausgang. Steht der Regler ganz unten und es erscheinen trotzdem z. B. 30 %, ist eine Min-Grenze gesetzt.
- **Min/Max und Invertieren gelten in ALLEN Modi**, nicht nur bei DMX. Vertauschte Grenzen (Min > Max) werden toleriert.
- **„Steuert"-Liste schlägt das Slot-Feld.** In den Effekt-Modi überschreibt eine befüllte „Steuert"-Liste die im Slot-Feld eingetragene ID. Ist die Liste leer, zählt das Slot-Feld (bzw. der aktive Effekt / Live-Edit-Slot).
- **Effekt-Modi regeln per Default nur** – ohne „Effekt An/Aus" stoppt der Effekt bei 0 nicht, sondern läuft mit Wert 0 weiter. Soll der Fader den Effekt wirklich an-/ausschalten, die Option aktivieren (greift nur bei fester Ziel-ID, nicht beim bloßen „aktiven Effekt").
- **Ein Effekt bei 0 belegt die Geräte weiter.** Ohne „Effekt An/Aus" läuft der Effekt bei 0 unsichtbar weiter und kann einem schwächeren Effekt auf denselben Geräten den Dimmer, die Farbe oder die Bewegung nehmen. Der gelbe **Hinweis** unter **Steuert** (und an jeder betroffenen Taste) sagt das ausdrücklich. Ein Effekt-Fader mit festem Ziel zählt für diesen Hinweis immer mit.
- **Pickup wirkt nur, wenn global aktiv.** Ohne den globalen Soft-Takeover-Schalter übernimmt der Fader jeden CC sofort (möglicher Sprung beim Bankwechsel).
- **Banks/Touch-Lock:** Über Rechtsklick lässt sich der Fader einer Bank (Playback-Seite) zuordnen oder „Alle Banks" (immer sichtbar) – Details in der [README.md](README.md).
