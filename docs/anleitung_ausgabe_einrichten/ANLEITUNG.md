# Ausgabe einrichten: ENTTEC USB Pro, uDMX, Art-Net und sACN

> **English:** [Setting up output: ENTTEC USB Pro, Art-Net and sACN](ANLEITUNG.en.md)

> LightOS rechnet für jedes Universum 512 DMX-Kanäle. Damit sie bei deinen Geräten
> ankommen, braucht jedes Universum einen **Ausgang**: einen **ENTTEC DMX USB Pro** am
> USB-Anschluss, einen **uDMX-Adapter** (USB ohne COM-Port) oder einen **Art-Net**- bzw.
> **sACN (E1.31)**-Empfänger im Netzwerk.
> Der Ausgang gilt **je Universum** — du kannst die vier Wege frei mischen, bis zu 32
> Universen. Diese Anleitung zeigt den Dialog *Ausgabe konfigurieren*, die beiden
> Monitore zur Kontrolle und die Warnungen in der Statusleiste. Die roten Zahlen in den
> Bildern gehören zu den gleich nummerierten Punkten im Text.
>
> **Was du danach kannst:** einem Universum einen Ausgang geben, prüfen, ob DMX wirklich
> hinausgeht, und eine Warnung in der Statusleiste richtig lesen.

## Was du brauchst

- Eine Show mit mindestens einem gepatchten Gerät. Wie das geht, zeigt
  [Erste Schritte](../anleitung_erste_schritte/ANLEITUNG.md).
- **Für USB:** einen ENTTEC DMX USB Pro. Den Treiber bringt Windows mit, Hinweise
  stehen in [INSTALL.md](../../INSTALL.md#enttec-dmx-usb-pro).
- **Für USB ohne COM-Port:** einen uDMX-Adapter, siehe
  [uDMX-Adapter (USB)](#2b-udmx-adapter-usb). Er braucht das Zusatzpaket `pyusb` (im
  Windows-Installationspaket enthalten) und unter Linux einmalig ein Zugriffsrecht.
  **Unter Windows braucht er einen Treiber, den weder Windows noch LightOS mitbringt** –
  du weist ihn einmalig von Hand zu; danach läuft der Adapter.
- **Für Netzwerk:** einen Art-Net- oder sACN-Node (oder ein Gerät mit eingebautem
  Netzwerkeingang) und einen Rechner **im selben Netz**, siehe
  [Netzwerk-Falle](#netzwerk-falle-bei-art-net-und-sacn).

Die Bilder zeigen eine **Beispiel-Konfiguration**: Universum 1 über einen ENTTEC an
`/dev/ttyUSB0`, Universum 2 über Art-Net an einen Node mit der Adresse `192.0.2.50`.
Port und Adressen sind Beispiele — bei dir stehen dort deine eigenen. Unter Windows
heißt der Port zum Beispiel `COM3`, unter Linux meist `/dev/ttyUSB0`.
Die **Statusleiste** unten in den Bildern gehört nicht zu dieser Beispiel-Konfiguration: Die Bilder
entstehen auf einem Rechner ohne angeschlossenen ENTTEC, deshalb steht dort „Enttec: nicht gefunden“.

---

## 1. Den Dialog öffnen

![Menü Ausgabe](img/01_menue_ausgabe.png)

1. Menü **Ausgabe** → **Konfigurieren...**
2. Oder: Klick auf die Enttec-Anzeige unten links in der Statusleiste
   (`Enttec: …`). Sie öffnet denselben Dialog.

Der Dialog **Ausgabe konfigurieren** hat sechs Reiter: **Enttec Pro USB**, **uDMX (USB)**, **Art-Net**,
**sACN (E1.31)**, **DMX-Eingang** und **Universen**. Es gibt zwei Wege:

- **Einzel-Reiter** (Schritte 2–4): ein Universum auf einen Ausgang legen und sofort
  verbinden.
- **Reiter Universen** (Schritt 5): alle Universen in einer Tabelle, mit einem Klick
  speichern und anwenden.

Über den Reitern steht der Knopf **Interface einrichten…** — er öffnet den
[Assistenten](#assistent-interface-einrichten), der zeigt, welche DMX-Interfaces am
Rechner hängen, und sie einrichtet und testet.

Beide schreiben in dieselbe Datei `universes.json` im LightOS-Datenordner
(Windows `%APPDATA%\LightOS`, Linux `~/.local/share/LightOS`), du kannst sie also mischen. Beim nächsten Start richtet LightOS die dort gespeicherten Ausgänge
automatisch wieder ein. **Schließen** beendet den Dialog; danach aktualisiert LightOS
die Statusleiste.

Der Reiter **DMX-Eingang** gehört nicht zur Ausgabe: dort empfängt LightOS DMX von
außen (Art-Net auf Port 6454, sACN auf Port 5568) und mischt es in ein eigenes
Universum. Empfangen löst unter Windows einmal eine Firewall-Abfrage aus — siehe
[DMX empfangen: die Firewall-Abfrage](#dmx-empfangen-die-firewall-abfrage).

## Assistent „Interface einrichten…“

Der Knopf **Interface einrichten…** über den Reitern (oder **Ausgabe → Interface
einrichten…**) öffnet einen Assistenten mit drei Reitern. Was LightOS kennt und welchen
Treiber jedes Interface braucht, steht in [Unterstützte DMX-Interfaces](INTERFACES.md).

![Assistent: Reiter USB-Geräte](img/10_assistent.png)

1. **Kopfzeile** — LightOS liest nur, was das Betriebssystem über die angeschlossenen
   Geräte weiß. Beim Suchen wird nichts gesendet, nichts installiert und nichts von
   selbst eingerichtet. **Nur der Reiter Testsignal sendet — nach Rückfrage.**
2. **Reiter USB-Geräte** — je Adapter eine Karte mit Ampel und Klartext: `bereit`,
   `eingerichtet`, `Typ unklar`, `Treiber fehlt`, `keine Berechtigung`, `belegt`,
   `geplant`, `nicht unterstützt`. Darunter, was zu tun ist (unter Linux ein Befehl zum
   Kopieren — LightOS führt ihn nicht aus; unter Windows die Treiber-Seite des
   Herstellers).
3. **Jetzt testen** — erscheint nach dem Einrichten in der Karte. Es führt in den Reiter
   **Testsignal** und fragt dort vor dem Senden nach.
4. **Als Ausgang für Universum … einrichten** — richtet den Adapter über denselben Weg
   ein wie **Verbinden** im passenden Reiter (inklusive der Rückfrage **Laufende Ausgabe
   ersetzen?**, wenn auf dem Universum schon etwas anderes läuft).

Der Reiter **Netzwerk (Art-Net / sACN)** zeigt die Adressen dieses Rechners (nur
Anzeige) und führt in den Reiter Art-Net.

Steckt kein (erkanntes) Interface, bleibt die Liste leer:

![Assistent ohne Gerät: Reiter USB-Geräte meldet „Nichts gefunden“ und erklärt, woran es liegen kann](img/12_assistent_nichts_gefunden.png)

1. **Nichts gefunden** — das Betriebssystem meldet keinen bekannten DMX-Adapter.
2. Die **Erklärung** darunter: Kabel oder anderen USB-Anschluss prüfen — oder es ist ein
   Netzwerk-Adapter (Art-Net/sACN-Node), dann weiter im Reiter **Netzwerk**.
3. **Neu suchen** — nach dem Einstecken noch einmal nachsehen.

![Assistent: Testsignal läuft, Laser-Ausgang gesperrt](img/11_testsignal.png)

Reiter **Testsignal** — eine Zeile je Universum mit Ausgang:

1. **Testsignal senden** fährt Kanal 1 des Ausgangs fünf Sekunden langsam auf und ab,
   danach steht Kanal 1 wieder auf dem Wert von vorher. Vorher fragt LightOS nach und
   nennt dabei, was laut Patch auf Adresse 1 liegt; ist **BLACKOUT** aktiv oder steht der
   **Grand Master** auf 0 %, sagt die Rückfrage, dass das Signal nicht zu sehen wäre.
   Während des Laufs heißt der Knopf **Stopp**; **Stopp** oder **Schließen** beendet
   das Signal sofort.
2. **Gesperrt** ist das Testsignal mit Begründung,
   - solange der **LASER NOT-AUS** ausgelöst ist,
   - an jedem Ausgang, über den ein **Laser** erreichbar ist — auch wenn der Laser in
     einem anderen Universum steht, das über denselben Ausgang sendet (z. B. zwei
     Universen auf dasselbe Art-Net-Universum). Als Laser gilt dasselbe wie beim NOT-AUS
     und beim Blackout, siehe [Was als Laser gilt](../anleitung_laser/ANLEITUNG_LASER.md),
   - wenn auf **Adresse 1** ein Gerät ohne Licht liegt, das ein Kanalwert auslösen
     könnte (Nebel, Haze, Funken, CO2, Flammen, Konfetti, Seifenblasen). Liegt so ein
     Gerät auf einer anderen Adresse, sperrt es nicht — das Signal bewegt nur Kanal 1.

   Kommt während des Laufs ein Laser dazu oder wird der NOT-AUS ausgelöst, endet das
   Signal sofort. Ein Gerät, das LightOS nicht kennt (nicht gepatcht), kann trotzdem
   reagieren — darum die Rückfrage.

Der ganze Ablauf als Animation — **Testsignal senden** (1), die Rückfrage mit
**Abbrechen** als Vorgabe (3; erst **Testsignal senden** in der Rückfrage (4) startet),
der laufende Test mit **Stopp** (5, 6) und danach **Gestoppt** (7). Der Ausgang mit
Laser bleibt die ganze Zeit **gesperrt** (2):

![Animation: Reiter Testsignal, Rückfrage mit Vorgabe Abbrechen, Testsignal läuft mit Knopf Stopp, danach gestoppt; Universum 2 mit Laser bleibt gesperrt](img/13_testsignal_ablauf.gif)

## 2. ENTTEC DMX USB Pro

Reiter **Enttec Pro USB**:

![Reiter Enttec Pro USB](img/02_enttec.png)

1. **COM-Port:** — die seriellen Anschlüsse, an denen ein **USB-Gerät** hängt. Ein
   erkannter ENTTEC trägt den Zusatz `[Enttec DMX USB Pro]`, steht **oben** und ist auf einem
   frischen Rechner **vorgewählt**. Anschlüsse ohne USB-Gerät (die eingebaute
   Schnittstelle `COM1`, Bluetooth, leere `/dev/ttyS…`) sind ausgeblendet; der Haken
   **Alle Anschlüsse zeigen** darunter holt sie in die Liste. Ein Adapter mit dem
   FTDI-Chip des ENTTEC, der sich nicht als ENTTEC ausweist (viele Pro-kompatible
   Adapter, aber auch „Open DMX“-Kabel), trägt `[FTDI-Adapter, Typ unklar]` — er wird
   wie bisher vorgewählt; ob er wirklich ein Pro-kompatibler ist, zeigt das Testsignal
   im [Assistenten](#assistent-interface-einrichten). Wird kein ENTTEC
   erkannt, bleibt die Auswahl leer — LightOS wählt dann keinen Anschluss von selbst.
   Ist der gespeicherte Port gerade nicht da, steht er mit `— derzeit nicht gefunden`
   in der Liste, statt still auf einen anderen Port umzuspringen; hängt an ihm kein
   Gerät, steht `(kein USB-Gerät erkannt)` dabei. In beiden Fällen nennt die Zeile
   unter der Liste den erkannten Adapter. Ohne jeden Port steht dort
   `Kein Port gefunden`.
2. **Ports aktualisieren** — nach dem Einstecken die Liste neu einlesen. Die Auswahl
   bleibt dabei erhalten; war noch nichts gewählt, wird der eben eingesteckte ENTTEC
   vorgewählt.
3. **Universum:** — welches LightOS-Universum über diesen Adapter hinausgeht. Das Feld
   ist mit dem gespeicherten Wert vorbelegt; stell es **vor** dem Klick auf
   **Verbinden** bewusst ein.
4. **Verbinden** — entfernt einen anderen Ausgang dieses Universums, öffnet den Adapter
   und speichert die Zuordnung. **Ein Adapter trägt genau ein Universum:** lag derselbe
   Adapter bisher auf einem anderen Universum, verliert jene Zeile ihn (sie bleibt als
   `Aus` stehen), und der Status sagt es dazu, zum Beispiel
   `… · war Universum 2 — jetzt Universum 1`. Danach meldet der Status erst
   `Eingerichtet: … (gespeichert), verbinde …` und wenig später das Ergebnis:
   `Verbunden: … (gespeichert)`, oder `Port lässt sich nicht öffnen — gespeichert, aber
   es geht kein DMX raus`, oder `antwortet nicht — Port/Kabel prüfen`.
5. **Status:** — beim Öffnen steht hier, was **gespeichert** ist
   (`Gespeichert: /dev/ttyUSB0 → Universum 1`). Ob der Adapter wirklich sendet, zeigt
   erst die Statusleiste (Schritt 8).

**Rückfrage vor dem Ersetzen.** Läuft auf dem gewählten Universum schon eine **andere**
Ausgabe (anderer Weg, anderer Port, andere Ziel-IP), fragt LightOS vor dem Einrichten
**Laufende Ausgabe ersetzen?** – mit **Nein** bleibt alles, wie es ist. Das gilt für
**Verbinden** hier und im Reiter uDMX (USB) und für **Übernehmen** in den Reitern
Art-Net und sACN, und genauso, wenn du im Assistenten **Als Ausgang … einrichten**
klickst — es ist dieselbe Frage. Dieselbe Ausgabe noch einmal einzurichten löst keine
Frage aus.

## 2b. uDMX-Adapter (USB)

Reiter **uDMX (USB)** — für Adapter, die direkt am USB hängen und **keinen COM-Port**
haben: den *Anyma uDMX* und baugleiche Nachbauten sowie den *CYL-6602 „USB-DMX512“*
(meldet sich als „Sun-light USBDMX512“). Ein Adapter trägt **ein** Universum. Dieser
Reiter hat noch kein Bild.

- **Adapter:** — die gefundenen Adapter mit Name, USB-Kennung und Seriennummer bzw.
  Anschluss. Gesucht wird beim ersten Öffnen des Reiters und mit **Adapter suchen**.
  Der gespeicherte Adapter bleibt in der Liste, auch wenn er gerade fehlt
  (`— derzeit nicht gefunden`).
- **Universum:** und **Verbinden** — wie beim ENTTEC. Der Status meldet erst
  `Eingerichtet: … (gespeichert), verbinde …` und danach `Verbunden: …` oder
  `sendet nicht — gespeichert, aber es geht kein DMX raus`.
- Unter dem Status steht dann der **Grund** und was zu tun ist. Die häufigsten:
  - *Kein Zugriffsrecht* (Linux): einmalig eine udev-Regel einrichten.
  - *Treiber fehlt* (Windows): dem Adapter den WinUSB-Treiber zuweisen, siehe unten.
  - *pyusb fehlt*: läuft LightOS aus dem Quelltext, das Zusatzpaket nachinstallieren;
    ein älteres Installationspaket aktualisieren (neuere bringen es mit).

  Alle drei Wege stehen in [INSTALL.md](../../INSTALL.md#udmx-adapter-usb). LightOS
  installiert selbst keine Treiber und ändert keine Systemeinstellungen.

**Unter Windows: „Treiber fehlt“.** Windows bringt für uDMX-Adapter keinen Treiber mit,
und LightOS liefert und installiert keinen. Steckt ein Adapter ohne Treiber, sagt der
Reiter das schon nach **Adapter suchen**: in der Liste steht hinter dem Adapter
`— Treiber fehlt (WinUSB zuweisen)`, und darunter stehen die Schritte mit anklickbaren
Links. LightOS öffnet dabei kein Gerät und ändert nichts – es fragt nur Windows.

1. Das Programm Zadig laden: https://zadig.akeo.ie – ein freies Programm eines anderen
   Anbieters.
2. Den Adapter einstecken und Zadig starten (Windows fragt nach Administratorrechten).
3. In Zadig im Menü *Options* den Punkt *List All Devices* einschalten und in der
   Liste den Adapter wählen – zu erkennen an der USB ID `2008 1066` (CYL-6602) oder
   `16C0 05DC` (Anyma uDMX).
4. Als Treiber *WinUSB* einstellen und auf *Install Driver* (oder *Replace Driver*)
   klicken.
5. Zurück in LightOS: **Adapter suchen**, dann **Verbinden**.

> **Achtung:** Wähle in Zadig genau den Adapter. Zadig ersetzt den Treiber des
> gewählten Geräts – eine Maus oder Tastatur funktioniert danach nicht mehr, bis du
> sie im Geräte-Manager von Windows deinstallierst (mit „Treiber löschen“) und neu
> einsteckst.

Das **Windows-Installationspaket** (x64) bringt die nötigen Programmteile mit (`pyusb`
und die Bibliothek libusb – Bibliotheken, keine Treiber): nach der Installation läuft
uDMX, sobald der Treiber wie oben zugewiesen ist. Ein Installationspaket von vor dem
12.10.2026 enthält sie noch nicht; der Reiter sagt das dann und rät zum Aktualisieren.
Auf Windows-ARM64 ist uDMX nicht enthalten.

Haben zwei gleiche Adapter keine Seriennummer, unterscheidet LightOS sie am
USB-Anschluss. Steckst du einen davon um, wähle ihn im Reiter neu aus.

> **Stand der Prüfung.** Am Gerät CYL-6602 getestet: Kommunikation ja; Ausgang mit
> angeschlossenem Gerät noch nicht bestätigt; OUT2 ungeprüft. Der Anyma uDMX ist nach
> Spezifikation gebaut und nur mit einer Attrappe getestet. Unter Windows ist der Weg
> über WinUSB noch nicht am Gerät erprobt.

> **Wichtig für Laser und Blackout.** Blackout, Grand Master und der Laser-NOT-AUS
> wirken, bevor LightOS das Bild an den Adapter gibt — wie bei jedem anderen Ausgang.
> Ein uDMX-Adapter hat aber einen eigenen kleinen Rechner und sendet vermutlich sein
> **letztes Bild weiter**, wenn das USB-Kabel gezogen wird oder der PC abstürzt (nicht
> gemessen). Der NOT-AUS in LightOS wirkt nur, solange Rechner, Kabel und Adapter
> arbeiten. Schlüsselschalter und Interlock am Laser bleiben die eigentliche Sicherung.

## 3. Art-Net

Reiter **Art-Net**:

![Reiter Art-Net](img/03_artnet.png)

1. **Art-Net aktivieren** — Haken setzen. Ohne Haken entfernt **Übernehmen** den
   Art-Net-Ausgang des Universums, das zuletzt über diesen Reiter belegt wurde.
2. **Netzwerkkarte:** — über welche Karte Art-Net **und** sACN hinausgehen.
   `Automatisch (Betriebssystem entscheidet)` nimmt die Standardroute. Die übrigen
   Einträge zeigen je Karte Name, Adresse und Broadcast, zum Beispiel
   `eth0 — 192.0.2.10  (Broadcast 192.0.2.255)`. Mit einer gewählten Karte geht
   Art-Net an deren Broadcast statt an `255.255.255.255` — den reichen Router nicht
   weiter. Die Wahl gilt für **diesen Rechner**, nicht für die Show; neue Verbindungen
   nutzen sie sofort, bestehende ab dem nächsten Start.
3. **Universum:** — das LightOS-Universum, auf das **Übernehmen** wirkt. Nur dieses eine;
   andere Universen bleiben unverändert.
4. **Ziel-IP / Broadcast:** — die Adresse des Nodes (hier `192.0.2.50`) oder
   `255.255.255.255` für alle im Netz. Leer bedeutet ebenfalls `255.255.255.255`.
   Eine unvollständige oder falsche Adresse (`abc`, `999.1.1`) nimmt **Übernehmen** nicht
   an; der Status sagt dann *Nicht übernommen: … keine gültige IP-Adresse*.
5. **Art-Net Startuniversum:** — die Art-Net-Universumsnummer, die der Node erwartet.
   Vorbelegt ist LightOS-Universum minus 1: Universum 2 sendet also auf Art-Net-Universum
   `1`, Universum 1 auf `0`.
6. **Übernehmen** — richtet den Ausgang ein und speichert ihn. Der Status zeigt dann
   `Aktiv → <Adresse> · Universum <n> (gespeichert)`; beim Öffnen des Dialogs steht dort
   der gespeicherte Stand (`Gespeichert: 192.0.2.50 · Universum 2`).

## 4. sACN (E1.31)

Reiter **sACN (E1.31)**:

![Reiter sACN](img/04_sacn.png)

1. **sACN (E1.31) aktivieren** — Haken setzen (ohne Haken entfernt **Übernehmen** den
   sACN-Ausgang wieder).
2. **Universum:** — das LightOS-Universum. Es sendet auf die sACN-Universumsnummer
   mit derselben Zahl.
3. **Multicast (239.255.0.x)** — Standard. Jeder sACN-Empfänger im Netz, der dieses
   Universum hört, bekommt die Daten.
4. **Unicast Ziel-IP:** — nur wenn der Haken bei Multicast **aus** ist: die Adresse eines
   einzelnen Empfängers. Leer bleibt es Multicast. Eine unvollständige oder falsche
   Adresse (`abc`, `999.1.1`) nimmt **Übernehmen** nicht an und sagt es im Status.
5. **Übernehmen** — richtet den Ausgang ein und speichert ihn; Status zum Beispiel
   `Aktiv · Multicast (239.255.0.x) · Universum 1 (gespeichert)`.

## 4b. DDP (WLED) und Pixel-Controller

Für LED-Matrizen und Pixel-Streifen an einem **WLED**-Controller (WLAN) gibt es
die Ausgabe-Art **„DDP (WLED)“**. DDP kennt keine 512-Kanal-Grenze: alle
Universen mit derselben Ziel-IP gehen als **ein** Datenstrom hinaus, und der
Controller zeigt das Bild erst, wenn das letzte Paket da ist — die Teile einer
großen Matrix wechseln gleichzeitig.

1. Im Reiter **Universen** für jedes Universum der Matrix die Art
   **DDP (WLED)** wählen und als Ziel die IP des Controllers eintragen
   (z. B. `192.0.2.50`).
2. In die Spalte **Ext. Universum** kommt bei DDP der **Offset in Byte**, ab dem
   das Universum im Strom liegt. Leer = direkt hinter dem vorigen Universum
   derselben IP (512 Byte weiter).
3. Eine Matrix aus dem **LED-Matrix-Assistenten** belegt ganze Zeilen je
   Universum (z. B. 20 Pixel × 8 Zeilen = 480 Kanäle). Damit die Pixel
   lückenlos ankommen, ist der Offset eines Teils die Summe der Kanäle aller
   Teile davor: 0, 480, 960 … Master- oder Strobe-Kanäle für WLED weglassen —
   sie lägen sonst mit im Strom und verschöben die Pixel.
4. In WLED unter *Sync Interfaces* nichts weiter einstellen: DDP läuft dort
   immer im Modus „Multi RGB“ auf UDP-Port 4048.

**Schneller mit den Knöpfen unter der Tabelle:**

- **WLED suchen** fragt das Netz nach WLED-Geräten (mDNS) und zeigt jedes mit
  Name, IP und LED-Zahl. Die gewählte IP kommt in die markierte Zeile, die
  Ausgabe-Art wird „DDP (WLED)“; ohne markierte Zeile entsteht eine neue. Die
  Suche läuft im Hintergrund und gibt nach höchstens 10 Sekunden auf. Findet
  sie nichts (Netz ohne Multicast), die IP von Hand in „Patch“ eintragen —
  beim nächsten „WLED suchen“ wird sie mitgefragt.
- **Matrix verteilen…** wählt eine gepatchte Matrix aus dem
  LED-Matrix-Assistenten und eine WLED-IP und trägt je Teil Universum,
  „DDP (WLED)“, IP und Offset ein (Vorschau im Fenster).

Beides ändert nur die Tabelle — übernommen wird erst mit **Speichern**.

Pixel-Controller mit vielen Universen (Advatek PixLite, ENTTEC Octo, Falcon)
bekommen ihre Universen wie gewohnt per **Art-Net** oder **sACN**, je
Universum eine Zeile. Welche Protokolle die Geräte sprechen und woher die
Angaben stammen, steht in [PIXEL_CONTROLLER.md](../PIXEL_CONTROLLER.md).

Im Probelauf (App nicht über `main.py` gestartet) geht auch über DDP nichts ins
Netz.

## 5. Alle Universen auf einmal: Reiter Universen

Reiter **Universen** — hier siehst und bearbeitest du alle Ausgänge in einer Tabelle:

![Reiter Universen](img/05_universen.png)

Jede Zeile ist ein Universum: **#** (1–32), **Name** (frei wählbar) und:

1. **Ausgang** — `Aus`, `Enttec`, `uDMX`, `sACN` oder `ArtNet`.
2. **Patch (Port/IP)** — je nach Ausgang: bei `Enttec` der Port (`COM3`,
   `/dev/ttyUSB0`), bei `ArtNet` die Ziel-IP (leer = `255.255.255.255`), bei `sACN` eine
   Unicast-IP (leer = Multicast), bei `uDMX` der Adapter-Schlüssel (zum Beispiel
   `2008:1066@1-2`; am einfachsten über den Reiter **uDMX (USB)** eintragen lassen).
3. **Ext. Universum** — optional die Universumsnummer im Netzwerk. Leer gilt der Standard:
   Art-Net `#` minus 1, sACN `#`.
   **Dongle** (nur lesbar) — bei `Enttec` die Seriennummer des Adapters, den das
   Universum sucht, gekürzt (`Seriennr. …5123`). LightOS merkt sie sich, sobald der
   Adapter einmal gesendet hat, und findet ihn darüber auch nach einem Neustart an einem
   anderen Port wieder — zwei ENTTEC tauschen ihre Universen also nicht, wenn Linux die
   Portnummern vertauscht. Wählst du für die Zeile **ausdrücklich einen anderen Port**
   (hier oder mit **Verbinden** im Reiter Enttec), gilt die alte Nummer nicht mehr: das
   Universum lernt den Adapter am neuen Port. Soll das Universum einen **anderen**
   Adapter nehmen: Zeile markieren, **Dongle neu zuordnen** (oder Rechtsklick auf die
   Zeile) und **Speichern** — danach lernt es den Adapter, der an seinem Port steckt.
   **Nach dem Update einmal prüfen:** eine ältere Konfiguration merkt sich beim ersten
   Start den Adapter, der gerade an ihrem Port steckt. Waren die Ports genau dann
   vertauscht, steht in der Spalte **Dongle** die Nummer des anderen Adapters — dann
   **Dongle neu zuordnen** und **Speichern**.
4. **+ Universum hinzufügen** — neue Zeile (höchstens 32) mit der kleinsten noch freien
   Nummer: Nach dem Löschen von U1 bekommt die neue Zeile also wieder die 1, nicht eine
   zweite 2. **Löschen** entfernt die markierten Zeilen aus der Tabelle; wirksam wird das
   erst mit **Speichern**. Sind auf dem Universum noch Geräte gepatcht, fragt LightOS
   vorher nach und nennt die Anzahl (Voreinstellung *Nein*).
5. **Speichern** — schreibt `universes.json` (im LightOS-Datenordner) und wendet die Konfiguration
   **sofort** an, ohne Neustart. Zur Bestätigung nennt LightOS die Zahl der Universen und den
   Pfad der Datei.

Wer den Dialog mit ungespeicherten Änderungen in diesem Reiter schließt (**Schließen**,
Esc oder das Fenster-X), wird gefragt: **Speichern**, **Verwerfen** oder **Zurück**
(Voreinstellung, auch mit Esc). Dieselbe Frage kommt vor **Übernehmen** bzw.
**Verbinden** in den Reitern Enttec, uDMX, Art-Net und sACN, denn danach lädt die Tabelle
neu aus der Datei: **Zurück** übernimmt dann nichts, **Verwerfen** übernimmt und lässt die
ungespeicherten Zeilen fallen, **Speichern** speichert erst die Tabelle.

Beim Speichern prüft LightOS die Tabelle und meldet sich, wenn

- in einer Zeile **Art-Net**, **sACN** oder **DDP (WLED)** unter **Patch** keine gültige
  IP-Adresse steht (*Ungültige IP-Adresse — nicht gespeichert*, mit Zeilennummer). Leer ist
  erlaubt (Art-Net = an alle, sACN = Multicast).
- **eine Nummer doppelt** vorkommt (*Doppelte Universumsnummer — nicht gespeichert*). Dann
  wird **nichts** gespeichert, sonst überschriebe eine Zeile die andere und ein Ausgang
  ginge verloren. Eine **#** ändern und erneut speichern.
- eine **#** außerhalb von 1–32 liegt (*Universumsnummer angepasst*),
- eine Zahl unter **Ext. Universum** nicht zum Ausgabetyp passt (*Externe Universumsnummer angepasst*),
- **zwei Zeilen am selben Ziel** landen (*Zwei Universen auf demselben Ziel*). Das führt
  am Empfänger zu Flackern; gespeichert wird trotzdem. Was dabei als „dasselbe Ziel"
  zählt, erklärt
  [Zwei Universen über zwei Adapter](../anleitung_zwei_universen/ANLEITUNG.md#hinweis-zwei-universen-auf-demselben-ziel).
- **derselbe Adapter in mehreren Zeilen** steht (*Ein Adapter auf mehreren Universen*) —
  also zweimal `Enttec` mit demselben Port oder zweimal `uDMX` mit demselben Adapter. Ein
  Adapter sendet nur ein Universum.
  Gespeichert wird trotzdem, eingerichtet wird der Adapter so aber für **keines** davon,
  bis nur noch eine Zeile ihn nennt. Am schnellsten behebt es der Reiter
  **Enttec Pro USB**: Universum wählen und **Verbinden** (Schritt 2).

## 6. Kontrolle: der Output-Monitor

Sektion **E/A**, Reiter **Output**. Im Bild stehen PAR 1–4 der Doku-Demo-Show auf Rot
und PAR 5–8 auf Blau, jeweils mit vollem Dimmer:

![Output-Monitor](img/06_output_monitor.png)

1. **Universum:** — welches Universum angezeigt wird (1–32).
2. Je Kanal eine Kachel: oben der Wert (0–255), unten klein die Kanalnummer. Kanäle über
   0 sind blau hinterlegt. PAR 1 belegt hier die Kanäle 1–4 (Dimmer, Rot, Grün, Blau):
   `255 255 0 0`.

Gezeigt wird, was gesendet wird — also schon mit Grand Master und Blackout verrechnet.

## 7. Kontrolle: der DMX Monitor

Reiter **DMX Monitor** daneben — dieselben Werte, aber mit Gerätenamen:

![DMX Monitor](img/07_dmx_monitor.png)

1. **Universum:** — Auswahl `Universum 1` bis `Universum 32`.
2. **Hervorgehobene Kanäle:** — zum Beispiel `1,5,10-20`; diese Kanäle bekommen einen
   gelben Rahmen.
3. Die Ausgangs-Anzeige sagt dasselbe wie Statusleiste und Banner (Schritt 8):

   | Anzeige | Bedeutung |
   |---|---|
   | `Universum 1 geht raus` (grün) | Das Universum hat einen Ausgang, und er sendet. |
   | `⚠ Universum <n>: <Weg> sendet NICHT` (rot) | Der Ausgang ist eingerichtet, sendet aber nicht – zum Beispiel ein ENTTEC, dessen Port sich nicht öffnen lässt. Der Tooltip nennt den Grund. |
   | `Universum <n>: <Weg> verbindet …` (orange) | Der Port wird gerade geöffnet. |
   | `⚠ Universum <n> hat keinen Ausgang — nur gerechnet` (orange) | Die Werte werden berechnet, aber kein Adapter gibt sie aus. |
   | `Universum <n> ist nicht angelegt — keine Werte` (grau) | In diesem Universum ist nichts gepatcht und kein Ausgang eingerichtet. Das Raster ist dann abgedunkelt und leer. |

   Hat ein Universum **mehrere Ausgänge** (zum Beispiel ENTTEC und Art-Net), erscheint
   daneben die Auswahl **Ausgang:** – der Monitor zeigt, was an den gewählten Ausgang
   geht. Die Ausgänge senden nur dann Verschiedenes, wenn der Laser-NOT-AUS einen von
   ihnen sperrt; die Anzeige ergänzt dann
   `· NOT-AUS-Sperre auf diesem Ausgang: <n> Adressen`.
4. Die Legende: blauer Rahmen = gepatcht, gelber Rahmen = hervorgehoben. Jede
   gepatchte Kachel trägt ein Kürzel aus Gerät und Kanal, zum Beispiel `PAR 1 R`.

**Monitor zeigt Werte, aber das Gerät bleibt dunkel?** Dann liegt es am Weg nach
draußen, nicht am Patch: falscher Port, falsche Ziel-IP, falsches Netz (unten) oder eine
andere DMX-Adresse am Gerät.

**So sieht BLACKOUT im Monitor aus.** Im Bild sind die PARs wie oben eingestellt, die
Moving Heads leuchten und stehen auf Pan 200 / Tilt 60. Dann wurde **BLACKOUT** in der
Kopfleiste gedrückt:

![BLACKOUT im DMX Monitor](img/09_blackout_dmx_monitor.png)

1. **BLACKOUT** ist eingerastet (rot).
2. Alle PAR-Kanäle stehen auf 0 — Dimmer und Farbe.
3. Unter **Hervorgehobene Kanäle:** stehen hier die Pan-/Tilt-Kanäle der vier Moving
   Heads. Sie behalten ihre Werte (200 und 60), nur deren Dimmer geht auf 0. Die Köpfe
   bleiben also stehen und fahren beim Lösen nicht erst zurück.

Geräte ohne Dimmerkanal und Nebelmaschinen gehen beim Blackout ganz auf 0.
**Laser** bekommen den **Aus-Wert aus ihrem Geräteprofil** (z. B. Betriebsart
„Laser aus“), alle übrigen Laser-Kanäle gehen auf 0. Der Aus-Wert ist nicht immer 0 —
im DMX-Monitor steht bei einem Laser nach dem Blackout also nicht unbedingt überall
0. Kennt das Profil keinen Aus-Wert, strahlt ein Laser womöglich weiter (Einzelheiten,
auch zum **Laser-NOT-AUS**: [Laser-Anleitung](../anleitung_laser/ANLEITUNG_LASER.md#blackout-ziel-blackout-und-not-aus)).

## 8. Warnungen in der Statusleiste lesen

Die Statusleiste meldet dauerhaft, ob etwas nicht hinausgeht. Im Bild wurde Universum 1
der Ausgang genommen, während dort Geräte gepatcht sind:

![Warnungen: Universum ohne Ausgang](img/08_warnungen.png)

1. Der DMX Monitor meldet `⚠ Universum 1 hat keinen Ausgang — nur gerechnet`.
2. **Enttec-Anzeige** unten links:

   | Anzeige | Bedeutung |
   |---|---|
   | `Enttec: nicht gefunden` (rot) | Kein ENTTEC eingerichtet und keiner angesteckt. Ohne ENTTEC (reines Art-Net/sACN) ist das normal. |
   | `Enttec: <Port> erkannt, kein Universum` (orange) | Der Adapter steckt, aber kein Universum gibt über ihn aus → in Schritt 2 oder 5 zuweisen. |
   | `FTDI-Adapter <Port> erkannt (Typ unklar), kein Universum` (orange) | Ein Adapter mit FTDI-Chip steckt, der sich nicht als ENTTEC ausweist, und kein Universum gibt über ihn aus. Ist er Pro-kompatibel, wie einen ENTTEC einrichten (Schritt 2) und mit dem Testsignal prüfen; reine „Open DMX“-Kabel werden noch nicht unterstützt. |
   | `Enttec: <Port> verbindet …` (orange) | Der Port wird gerade geöffnet. Bleibt es dabei, ist der Adapter nicht erreichbar. |
   | `Enttec: <Port> aktiv (1 Universum)` (grün) | Eingerichtet, und der Adapter sendet. |
   | `Enttec: <Port> sendet NICHT (Universum <n>)` (rot) | Eingerichtet, aber der Port ist nicht offen — es geht kein DMX raus. USB-Kabel und Port prüfen. |
   | `Enttec: falsch konfiguriert` (orange) | Der eingetragene Port kann auf diesem Rechner nicht stimmen (z. B. ein Windows-`COM`-Port unter Linux), oder derselbe Adapter steht auf mehreren Universen und ist deshalb für keines eingerichtet. Der Tooltip nennt den Grund. |

3. **Ausgabe-Anzeige** unten rechts: normal eine Liste wie `Ausgabe: U1 Art-Net`
   (höchstens drei Einträge, der Rest als `+n`). Mit `⚠` und orange:
   `U<n> ohne Ausgang` — dort sind Geräte gepatcht, aber kein Ausgang ist eingerichtet.
   Rot, wenn ein eingerichteter Ausgang nicht sendet. `Ausgabe: —` heißt, kein Universum
   gibt überhaupt etwas aus. Der Tooltip der Anzeige nennt jeweils die Einzelheiten.

Ein Klick auf die Enttec-Anzeige öffnet direkt den Dialog aus Schritt 1.

**Banner oben im Fenster.** Fällt ein eingerichteter Ausgang aus (ENTTEC abgezogen,
Netzwerk weg), erscheint zusätzlich oben im Hauptfenster ein roter Balken
`Ausgabe gestört: U<n> <Weg> — <Grund>` — auch im Kiosk-Modus, in dem die Statusleiste
ausgeblendet ist. Er verschwindet von selbst, sobald der Ausgang einige Sekunden wieder
sendet; ein Klick auf den Text öffnet den Dialog aus Schritt 1 (nicht im Kiosk-Modus). Ist
**gar kein** Ausgang eingerichtet, steht dort dezent `Probenmodus — es wird kein DMX
gesendet`.

Unter Windows vergibt das System einen COM-Port nur an ein Programm. Hält ihn schon ein
anderes (ein zweites LightOS, QLC+, ein Rest eines früheren Laufs), lautet der Grund
`Port von einem anderen Programm belegt` — mit den ersten verdächtigen Prozessen (PID).
Die vollständige Verdachtsliste steht im Sitzungs-Log. Dann nicht am USB-Kabel suchen,
sondern das andere Programm beenden; die Ausgabe läuft danach von selbst an.

Der Balken liegt **über** dem oberen Rand der gerade gezeigten Ansicht, direkt unter der
Leiste mit STOP ALL, BLACKOUT und Grand Master (im Kiosk-Modus unter dem Streifen mit
Grand Master, STOP ALL, BLACKOUT und Laser-NOT-AUS). Er schiebt nichts nach unten: Erscheint oder verschwindet er, bleiben alle
Tasten der Virtual Console und alle anderen Bedienelemente an ihrem Platz. Dafür verdeckt
er eine schmale Zeile am oberen Rand der Ansicht. Ein Klick auf den Balken löst nichts aus,
was darunter liegt. Der Balken ist immer nur eine Zeile hoch; ein zu langer Text wird mit
„…“ gekürzt, der volle Text steht im Tooltip. Die Störungsmeldung lässt sich
einklappen (nächster Absatz), aber nicht wegklicken, solange die Störung anliegt. Im
ausgelagerten Fenster der Virtual Console
(Popout) und im 3D-Fenster gibt es den Balken nicht.

**Balken einklappen.** Der Balken verdeckt die oberste Zeile der Ansicht. Damit du während
einer Störung weiterarbeiten kannst, lässt er sich verkleinern – ganz entfernen lässt sich
die Störungsmeldung nicht, solange die Störung anliegt:

- Klicke rechts im Balken auf `▴ einklappen`. Im Kiosk-Modus und beim Probenhinweis genügt
  ein Klick irgendwo auf den Balken. Per Tastatur: mit der Tabulatortaste auf den Balken
  gehen und die Eingabetaste drücken.
- Statt des Balkens steht dann ein kleines Schild: rot `⚠ Ausgabe gestört ▾`, beim
  Probenhinweis gedeckt `Probenmodus ▾`. In der Virtual Console sitzt es rechts in der Zeile
  „Aktiver Effekt“ zwischen Werkzeugleiste und Tasten und verdeckt dort weder einen Knopf
  noch eine Taste; in den übrigen Ansichten liegt es in der oberen rechten Ecke. Der Tooltip
  nennt den vollen Text der Störung.
- Ein Klick auf das Schild (oder die Eingabetaste) klappt den Balken wieder auf.
- Bei einer **neuen** Störung klappt der Balken von selbst wieder auf: wenn ein anderer oder
  ein weiterer Ausgang ausfällt, wenn sich der Grund ändert oder wenn dieselbe Störung länger
  als 10 Sekunden weg war und wiederkommt. Ein Wackelkontakt, der innerhalb von 10 Sekunden
  wiederkehrt, gilt als dieselbe Störung – das Schild bleibt dann klein, damit der Balken
  nicht ständig über die Tasten springt.
- Endet die Störung, verschwinden Balken und Schild von selbst.
- Der eingeklappte Zustand wird nicht gespeichert: Nach einem Neustart steht wieder der volle
  Balken. Statusleiste und DMX-Monitor zeigen die Störung unverändert an.

Derselbe rote Balken erscheint, wenn in der gespeicherten Konfiguration **ein Adapter auf
mehreren Universen** steht (`… — steht auf Universum 1 und 2, für keines eingerichtet`).
LightOS rät dann nicht, welches gemeint war, und richtet den Adapter für keines ein —
sonst bekäme ein Rig womöglich die Werte eines anderen Universums. Beheben: im Reiter
**Enttec Pro USB** das richtige Universum wählen und **Verbinden**.

## 9. Was beim Beenden und beim Entfernen einer Ausgabe hinausgeht

Viele Adapter halten das zuletzt empfangene Bild, auch wenn kein Programm mehr
sendet – ein ENTTEC DMX USB Pro oder ein uDMX-Adapter ebenso wie die meisten
Art-Net- und sACN-Nodes.
Damit nach dem Schließen von LightOS nichts weiterleuchtet, sendet LightOS
vorher **ein letztes Bild**:

- **Beim Beenden:** jede Ausgabe bekommt ein Bild wie bei einem Blackout – alle
  Lichtkanäle auf 0, Laser auf ihre **Aus-Werte** (nicht einfach 0, siehe
  Laser-Anleitung). Pan/Tilt, Gobo und Optik von Moving Heads mit Dimmer bleiben
  stehen; die Köpfe fahren also nicht in die Grundstellung.
- **Beim Entfernen einer Ausgabe** (Universum gelöscht, Ausgabe auf „Aus“
  gestellt, Art-Net oder sACN abgewählt): dasselbe Bild an genau diese Ausgabe.
- **Beim Wechsel auf einen anderen Adapter:** stellst du ein Universum von
  ENTTEC auf Art-Net um, auf einen anderen Port, einen anderen uDMX-Adapter,
  eine andere Ziel-IP oder eine andere Universumsnummer im Netzwerk, bekommt der
  **bisherige** Adapter bzw. Node dasselbe letzte Bild – er hielte sonst, was er
  zuletzt bekam.
- **Nicht beim „Übernehmen“ ohne Änderung:** dort folgt sofort dieselbe Ausgabe,
  ein dunkles Bild wäre ein Blitzer auf der Bühne.

Reagiert ein Adapter nicht (abgezogen, Treiber hängt), wartet LightOS höchstens
rund eine Sekunde und beendet sich dann trotzdem. Dieser eine Adapter bekommt
dann kein letztes Bild – alle anderen schon.

**Laser, die aus dem Patch genommen werden.** Entfernst du einen Laser aus dem
Patch, gibst ihm eine andere Adresse oder lädst eine Show ohne ihn, hört das
Gerät weiter auf seine bisherige Adresse. Fiele sie auf 0, schaltete das manchen
Laser **ein** (bei vielen heißt DMX 0 „Auto run“) – und LightOS könnte ihn nicht
mehr steuern. Deshalb bleibt der **Aus-Wert** des Lasers auf seiner bisherigen
Adresse stehen, auch im Blackout und im letzten Bild beim Beenden, bis

- die Adresse wieder gepatcht ist (dann bestimmt das neue Gerät), oder
- LightOS beendet wird.

Das gilt nur für Adressen, deren Aus-Wert nicht 0 ist. Solange so ein Wert
gehalten wird, kommt auf dieser Adresse nichts anderes hinaus – auch kein Wert
aus einem Skript oder vom Simple Desk. Der DMX Monitor zeigt den gehaltenen
Wert.

**So bekommst du die Adresse wieder frei:** Patche ein Gerät auf diese Adresse –
ab dann bestimmt es, was dort hinausgeht (nimmst du es wieder aus dem Patch,
ist die Adresse frei und steht auf 0). Oder beende LightOS und starte es neu:
nach dem Neustart wird nichts mehr gehalten. Einen eigenen Knopf zum Freigeben
gibt es mit Absicht nicht. Schalte den Laser vorher am Gerät aus oder gib ihm
dort eine andere Adresse – er hört sonst weiter auf die alte.

> **Wichtig:** Das letzte Bild ersetzt keinen Hauptschalter. Stürzt der Rechner
> ab oder fällt der Strom aus, sendet niemand mehr etwas, und ein Adapter hält,
> was er zuletzt bekam. Laser gehören deshalb an einen eigenen, erreichbaren
> Schalter am Gerät.

## 10. Bildschirm-Universen gehen nie hinaus

Ein Bildschirm oder Beamer (Gerätetyp „Bildschirm“) liegt in einem eigenen
**Bildschirm-Universum**. Seine Kanäle steuern das Bild auf dem Monitor, nicht
ein DMX-Gerät. Deshalb sendet LightOS ein Universum mit einem Bildschirm darin
auf **keinem** Ausgang – weder über ENTTEC, uDMX, Art-Net, sACN noch DDP, auch
nicht im letzten Bild beim Beenden.

- Steht für dieses Universum trotzdem ein Ausgang im Reiter **Universen**
  (etwa aus einer älteren Einstellung), wird er nicht benutzt. Ein neuer Ausgang
  lässt sich dort gar nicht erst einrichten.
- Statusleiste und **DMX Monitor** zeigen für dieses Universum
  „virtuell (Bildschirm)“. Das ist keine Störung.
- Lampen und Bildschirme teilen sich nie ein Universum. Beim Patchen eines
  Bildschirms schlägt LightOS das höchste freie Universum vor (von 32 abwärts).
- **BLACKOUT** und **Grand Master** machen auch den Bildschirm dunkel – auch
  dann, wenn noch kein Ausgang läuft. Nach dem BLACKOUT zeigt jeder Bereich
  wieder denselben Inhalt, er läuft im Takt weiter statt neu zu starten.
- Die Farbe eines Bereichs färbt das Bild nur ein. Hell wird ein Bereich nur
  über seinen Dimmer und den Master-Dimmer.

### Bildschirm anlegen und Ausgabe einschalten

Menü **Ausgabe → Bildschirme (VJ)…** zeigt je Bildschirm eine Zeile:

- **Bildschirm hinzufügen** patcht einen neuen Bildschirm mit dem gewählten
  Raster (1 × 1 bis 4 × 4 Bereiche) ins nächste freie Bildschirm-Universum.
- **Monitor** wählt den Ausgang nach seinem Anschlussnamen, etwa `HDMI-1`.
  Der Bedienschirm steht nicht in der Liste – dort läuft nie eine Ausgabe.
  Die Liste nennt Anschluss, Modell, Auflösung und Lage, etwa
  `HDMI-1 · Beamer A · 1920×1080 · rechts`. Melden zwei Monitore denselben
  Anschlussnamen (zwei gleiche Geräte oder ein X-Server, der beide „default“
  nennt), unterscheidet die Liste sie über ihre Lage (`@ 1920,0`, bei gleicher
  Lage zusätzlich `Nr. 2`). Wechselt danach die Lage eines solchen Monitors,
  steht „neu wählen“ in der Liste, und die Ausgabe bleibt versteckt. Sie
  springt nicht auf den gleichnamigen Nachbarn. Ausnahme: Rückt nach dem
  Abziehen ein gleichnamiger Monitor genau an die alte Stelle, gilt er als
  derselbe – dann im Dialog prüfen.
  Wählst du für zwei Bildschirme denselben Monitor, zeigt der Dialog eine
  Warnung. Auf dem Monitor erscheint dann nur der zuerst eingeschaltete
  Bildschirm. Der zweite wartet („Monitor belegt“) und erscheint, sobald der
  erste aus ist.
- **Ausgabe an** öffnet das Ausgabefenster dieses Bildschirms randlos im
  Vollbild auf seinem Monitor. Jeder Bildschirm hat sein eigenes Fenster;
  mehrere können gleichzeitig laufen, jeder lässt sich einzeln ausschalten.
  **Alle Ausgaben an/aus** schaltet alle auf einmal.
- **Weiß-Grenze** legt fest, wie hell **Alles Weiß** diesen Bildschirm
  höchstens macht (Standard 100 %). Ein Beamer, der ins Publikum strahlt,
  kann so gedrosselt mitleuchten. Eine geänderte Grenze wirkt sofort, auch
  während **Alles Weiß** gerade an ist.
- **Texte…** bearbeitet die 16 Textplätze, die der Kanal „Text“ eines
  Bereichs auswählt (Darstellung und Drehen: siehe
  [Bildschirm-Texte](#bildschirm-texte-textart-und-drehen)).

Im **Patch** hat ein Bildschirm im Kontextmenü (Rechtsklick, am Finger lange
drücken) **Bildschirm-Ausgabe an/aus** und **Bildschirm einstellen…**.

Wird der Monitor abgezogen oder ausgeschaltet, verschwindet seine Ausgabe und
springt **nie** auf den Bedienschirm. Ist er wieder da, erscheint sie wieder.
Fehlt der gewählte Monitor schon beim Einschalten, bleibt die Ausgabe
versteckt, bis er angeschlossen wird. Wird der Monitor zum Hauptbildschirm
(zum Beispiel, weil der Bedienschirm abgezogen wurde), verschwindet seine
Ausgabe ebenfalls, damit sie die Bedienung nicht verdeckt.

Das Bild jedes Bildschirms ist auch in der 3D-Ansicht zu sehen, verkleinert
und auch bei ausgeschalteter Ausgabe (siehe
[3D-Visualizer → Bildschirme und Beamer im 3D](../anleitung_3d_visualizer_2026/ANLEITUNG_3D_BUEHNE.md#bildschirme-und-beamer-im-3d)).

> Ohne echte Ausgabe (Probelauf, z. B. aus einer Entwickler-Shell gestartet)
> geht kein Fenster ins Vollbild. Es erscheint ein kleines Fenster mit
> „PROBELAUF“ im Titel auf dem Bedienschirm.

#### Eigener Prozess je Bildschirm

Rechts in der Zeile schaltet **eigener Prozess** die Ausgabe dieses
Bildschirms in einen eigenen Programmteil (Prozess). Dort wird das Bild
gerechnet und im Vollbild gezeigt. Hängt dieser Teil oder stürzt er ab, läuft
das Licht ungestört weiter. LightOS startet ihn von selbst neu, und das Bild
ist nach unter 2 Sekunden wieder da. Eine laufende Ausgabe wechselt sofort.

- **Zustand** zeigt „Eigener Prozess – antwortet“. Antwortet er nicht, steht
  dort „antwortet NICHT (Neustart)“, und die Statusleiste meldet es.
- Startet der Prozess dreimal hintereinander nicht, zeigt LightOS die Ausgabe
  wie bisher im Fenster der App und meldet das in der Statusleiste.
- Schwarz, **BLACKOUT**, Master und Weiß-Grenze wirken genauso wie ohne
  eigenen Prozess.
- Ab Werk ist der Schalter **aus**. Er wird erst eingeschaltet, wenn der Weg an
  einem echten Beamer und unter Windows geprüft ist. Vor dem ersten echten
  Einsatz am Beamer einschalten und einmal ausprobieren.

### Bildschirm-Texte: Textart und Drehen

Je Bereich wählt der Kanal **Text** einen der 16 Textplätze (0 = aus), der
Kanal **Textart** die Darstellung. Bisher: *Fest in der Mitte*,
*Laufschrift*, *Pulsierend im Takt*, *Blinken im Takt*. Dazu kommen die
**Drehungen** – im Programmer als benannte Stufen, in Szenen, Cues,
Bildschirm-Paletten und der VC wie jeder andere Wert:

| Achse | Wirkung | Stufen |
|---|---|---|
| **Z** | dreht in der Bildebene | 1 U je 4 Beats (auch rückwärts), 1 U je Beat, Bounce ¼ U je Beat, ruckartig ¼ U je Beat, Pendeln ±30°, frei 20 U/min |
| **X** | kippt nach vorn/hinten (mit Perspektive) | 1 U je 4 Beats, Bounce ½ U je Beat, Pendeln ±45° |
| **Y** | dreht wie eine Drehtür (mit Perspektive) | 1 U je 4 Beats (auch rückwärts), Bounce ½ U je Beat, ruckartig ½ U je Beat, Pendeln ±45°, frei 20 U/min |
| **X+Y** | taumelt bzw. wackelt im Kreis | 1 U je 8 Beats, Bounce ¼ U je Beat, Wackeln ±25° |
| **X+Y+Z** | Kreisel | frei 12 U/min |

- **Bounce:** Jeder Drehschritt beginnt genau auf dem Beat, schwingt etwas
  über und rastet vor dem nächsten Beat ein.
- **Ruckartig:** Der Text springt auf jedem Beat ein Stück weiter.
- **Pendeln:** hin und her; die Umkehrpunkte liegen auf den Beats.
- **Tempo:** Die Drehungen im Takt folgen dem BPM. Der Kanal **Tempo** des
  Bereichs (128 = im Takt) macht sie mit 192 doppelt, mit 64 halb so schnell –
  aus „1 U je 4 Beats“ wird so 1 U je 2 bzw. 8 Beats. Bei *frei* rechnet die
  Drehung in Umdrehungen pro Minute, unabhängig vom BPM; Tempo skaliert sie.
- Der Text bleibt in jeder Stellung ganz im Bereich; er wird dafür etwas
  kleiner gezeichnet als bei *Fest in der Mitte*. Die Rückseite erscheint
  gespiegelt wie bei einem echten Schild.
- Master, Bereichs-Dimmer, Weiß-Grenze, **BLACKOUT** und **Bildschirm
  schwarz** wirken wie bei jedem anderen Text.

### Bildschirm schwarz

- **BLACKOUT** macht auch alle Bildschirme schwarz.
- **Strg+Umschalt+B** (Menü **Ausgabe → Bildschirme schwarz (alle)**) macht
  alle Bildschirme schwarz, ein zweites Mal wieder an. Lampen bleiben dabei
  unberührt.
- In der Virtuellen Konsole gibt es dafür die Tasten-Aktion
  **Bildschirm schwarz (VJ)**: für alle Bildschirme oder einen, einrastend
  oder nur gehalten (siehe [Button](../anleitung_vc_widgets/01_button.md)).

Bei **BLACKOUT** zeichnet jedes Ausgabefenster sofort Schwarz – unabhängig
davon, was der Bildschirm gerade zeigen würde.

### Web-Bildschirm: ein Gerät mit Browser als Bildschirm

Statt eines Monitors am Rechner kann auch ein **Gerät mit Browser** den
Bildschirm zeigen – ein Tablet, ein Handy, ein Smart-TV oder ein Laptop am
Beamer. LightOS rechnet das Bild wie für einen Monitor und schickt es über das
Web-Interface ins eigene Netz. Alles, was beim Beamer wirkt, wirkt hier
genauso: Clips, Farben, Master, Weiß-Grenze, **Bildschirm schwarz**,
**BLACKOUT**, Cues und Virtuelle Konsole.

1. Menü **Ausgabe → Bildschirme (VJ)…**: in der Spalte **Monitor** des
   Bildschirms **Web-Bildschirm (Browser)** wählen.
2. **Web…** öffnet „Web-Bildschirm koppeln“ mit QR-Code und Adresse. Läuft
   das Web-Interface noch nicht oder nur „auf diesem PC“, steht dort der
   nötige Schritt (**Ausgabe → Web-Remote: Verbindung & Token → Handy
   verbinden**).
3. Am Gerät den Code scannen (oder bei einem Gerät ohne Kamera **Link mit
   Schlüssel zeigen** und die Adresse abtippen). Auf die Seite tippen: sie geht
   ins Vollbild.
4. Im Dialog **Bildschirme (VJ)** den Haken **an** setzen. In der Spalte
   **Zustand** steht, wie viele Browser verbunden sind.

Im Dialog „Web-Bildschirm koppeln“ lassen sich einstellen:

- **Bildrate** (1–30 Bilder/s, Standard 25) und **Qualität** (JPEG,
  Standard 70 %). Weniger schont WLAN und Rechner. Der Renderer und der
  DMX-Takt laufen davon unberührt weiter: ein langsames Gerät verpasst Bilder,
  es bekommt immer nur das neueste.
- **Takt-Vorlauf** (0–1000 ms): das Bild kommt über das Netz etwas später an.
  Der Vorlauf rechnet den Inhalt um so viel voraus, dass er wieder auf dem Beat
  sitzt. Er ändert nur die Phase, nie Helligkeit oder Farbe. Gespeichert wird
  er mit dem Bildschirm in der Show.

Sicherheit:

- Die Seite **zeigt nur an**. Sie kann nichts steuern und öffnet keine
  Verbindung zur Handy-Konsole.
- Der Link trägt einen eigenen **Bildschirm-Schlüssel**. Er öffnet nur die
  Anzeige-Seiten, nicht die Handy-Konsole oder die feste Fernbedienung.
  **Schlüssel erneuern** im Web-Remote-Dialog macht auch ihn ungültig.
- Wie die Fernbedienung nur im eigenen Netz; „nur dieser PC“ gibt keinen Code.
- **Bricht die Verbindung ab** (WLAN weg, Web-Interface aus, Ausgabe aus),
  wird die Seite nach spätestens einer Sekunde **schwarz** – nie ein stehendes
  weißes Bild.

> Messwerte am Linux-Rechner über die Loopback-Schnittstelle (ohne WLAN) stehen
> in `docs/VJ_AUSGABE_RECHERCHE.md`, Abschnitt „Web-Bildschirm“. Für 640 × 360
> reichen rund 3,3 Mbit/s bei 25 Bildern/s. Eine Messung im echten WLAN steht
> noch aus.

### Live spielen: Visual Deck

**Playback → Visual Deck** ist das Live-Raster für Bildschirme im Clip-Modus
(„2 × 2 Clip“ usw.). Die Kacheln kommen aus der Clip-Bank der Show.

- **Deck** wählt den Bildschirm – oder **Alle Bildschirme (gemeinsam)**. Die
  **Bereiche** B1 … Bn legen fest, welche Bereiche ein Tipp trifft.
- Zeile **Clip** und Zeile **Overlay** (darüber gemischt) × sechs Looks.
  **Tippen** startet den Clip auf dem nächsten **Fang**-Punkt (Standard: die
  nächste Eins); bis dahin läuft auf der Kachel ein gelber **Countdown-Ring**,
  danach hat sie einen grünen Rand. **▶ Look n** startet Clip und Overlay der
  Spalte zusammen. Toggle-Clips stoppen beim zweiten Tipp, Gate-Clips laufen
  nur, solange du sie hältst (sofort). Ein 🔒-Dauer-Overlay bleibt bei einem
  Spaltenwechsel stehen. Ein Gate schaltet sofort, ohne andere wartende
  Starts mitzuziehen.
- **⚡ Jetzt** führt alle wartenden Starts der Bildschirme dieses Decks sofort
  aus – andere Bildschirme warten weiter auf ihren Fang.
- **Legato** (neben Fang, gilt für die Bildschirme des Decks): Ein Clip-Wechsel
  übernimmt die Abspielposition des laufenden Clips, statt bei Beat 0 zu
  beginnen. Damit läuft ein Clip nach Gate oder Weiß auch an derselben Stelle
  weiter.
- **Autopilot** (rechts): spielt 16 Looks der aktuellen Seite nacheinander,
  jeder Wechsel auf der Rastergrenze (**je 4/8/16/32 Beats**, mindestens der
  Fang), danach wieder von vorn. **Folge 1 … 9** legt die Reihenfolge fest –
  dieselbe Folge spielt immer dieselbe Reihenfolge. Jeder Tipp, jedes Gate,
  jeder ▶ Look und ein Clear halten den Autopilot an; Weiß, Stotter, Master
  und Dimmer nicht. Schließt du das Visual Deck, hält er ebenfalls an.
- **Master** (startet bei 0 %) und **Bereiche** (Dimmer der gewählten
  Bereiche) sind getrennt – ein Clip macht nichts hell von allein.
- **Weiß** und **Stotter 1/8** wirken, solange du sie hältst; danach steht alles
  wie vorher. Tippst du währenddessen einen Clip oder ziehst den Dimmer, gilt
  das nach dem Loslassen; ein **Clear** währenddessen bleibt bestehen.
  **Bildschirm schwarz** rastet ein.
- **Look → Cue** speichert die zuletzt gestartete Spalte als Cue (in die
  Aufnahme-Cueliste, sonst in eine neue Liste „Visual Deck“).
- **Look → Palette** speichert dieselbe Spalte (Clip + Overlay) als
  **Bildschirm-Palette**, **Als Palette speichern** den aktuellen
  Programmer-Stand der gewählten Bereiche (siehe unten).
- **Party-Modus**: große Kacheln, nur die Clip-Zeile.

Jeder Tipp setzt nur Programmer-Werte am Bildschirm (Kanäle „Clip“/„Overlay“).
**BLACKOUT**, Grand Master und Bildschirm-Schwarz gewinnen deshalb immer. Im
**Programmer** erscheint bei gewähltem Bildschirm der Reiter **Bildschirm** mit
derselben Clip-Galerie.

#### Bildschirm-Paletten: Looks vorgeben, später abrufen

Eine **Bildschirm-Palette** ist ein gespeicherter Bildschirm-Look: je Bereich
Clip, Overlay, Inhalt, Farbe, Text und Tempo (wahlweise auch Strobe und
Bereichs-Dimmer). Sie liegt wie Farb- und Positions-Paletten in der Show und
erscheint auch im Preset-Browser.

- **Anlegen:** im Programmer-Reiter **Bildschirm** oder im Visual Deck
  **Als Palette speichern** – Name eingeben und ankreuzen, was hinein soll.
  Standard ist **ohne Dimmer**: Farbe zieht den Dimmer nie mit, der
  **Master** kommt nie in eine Palette. Gespeichert wird, was für die
  gewählten Bereiche im Programmer steht. Haben die Bereiche verschiedene
  Werte, merkt sich die Palette jeden Bereich einzeln – auch Bereiche ohne
  Werte: ein solcher Bereich bleibt beim Abrufen unverändert (er wird nicht
  auf 0 gesetzt). Haben alle belegten Bereiche dieselben Werte, ist es ein
  einfacher Look, der auf jeden Bereich passt.
- **Abrufen:** im Reiter **Bildschirm** die Kacheln hinter **Paletten:**
  antippen – sie wirken auf die gewählten Bildschirme und Bereiche (auch auf
  einen anderen Bildschirm als beim Speichern). In der Virtuellen Konsole die
  Tasten-Aktion **Bildschirm-Palette (VJ)** oder die **Paletten-Zeile** des
  Clip-Launchers.
- **Umbenennen und Löschen:** in der Paletten-Ansicht (Programmer → Reiter
  **Paletten**) im Unterreiter **Bildschirm** – Rechtsklick (am Finger lange
  drücken) auf die Kachel. Umbenennen zieht die VC-Tasten mit, nach dem
  Löschen tun sie nichts mehr.
- Clip und Overlay wechseln wie beim Clip-Start auf dem nächsten **Fang**
  (oder *sofort*), Farbe, Text und Tempo gelten sofort. Hat ein Bildschirm
  einen Kanal nicht (z. B. kein Clip-Modus), bleibt dieser Wert aus – die
  Meldung zählt, wie viele.
- Eine Palette setzt nur Programmer-Werte: **BLACKOUT**, Grand Master und
  Bildschirm schwarz gewinnen. Eine Cue merkt sich die Werte, nicht die
  Palette – ändert man die Palette später, bleibt die Cue, wie sie war.

**In der Virtuellen Konsole:** das Element **Clip-Launcher** (Raster Bereiche ×
Plätze mit Countdown-Ring, Toggle/Gate, Seiten, ⚡ Jetzt) und die Tasten-Aktionen
*Clip starten*, *Look starten*, *⚡ Jetzt*, *Bildschirm weiß*, *Stotter* und
*Bildschirm-Palette* legen
dieselbe Bedienung auf eigene Pads, MIDI und Tastenkürzel – siehe
[Clip-Launcher](../anleitung_vc_widgets/26_clip_launcher.md).

### Effekte bauen: VJ-Editor

**Playback → VJ-Editor** (oder **✎ Editor** im Visual Deck und im
Programmer-Reiter **Bildschirm**; eine Kachel im Visual Deck rechts klicken
→ **Bearbeiten**) baut die Clips, die das Visual Deck spielt. Am Finger öffnet
langes Drücken auf eine Kachel dasselbe Menü – der Clip startet dabei nicht, ein
kurzer Tipp startet ihn wie gewohnt. Ausnahmen: Gate-Kacheln (Halten ist dort
das Gate) und der Party-Modus (kein Menü, auch nicht per Rechtsklick) – dort
führt **✎ Editor** hin bzw. erst den Party-Modus ausschalten.

1. **Vorlagen:** Filter (Tunnel, Ringe, Partikel, Verlauf, Spektrum, Text,
   Video/Bild, Matrix, Meine) und Kacheln mit kleiner Live-Vorschau im Beat.
   Vorlage antippen, rechts erscheint die große Vorschau mit der geschätzten
   Renderzeit. **Öffnen & anpassen** öffnet eine Kopie im Editor – die Vorlage
   selbst bleibt unverändert.
2. **Editor – Ebenen:** bis zu drei Ebenen übereinander. Je Ebene Inhalt,
   **Mischmodus** (Normal, Addieren, Multiplizieren, Aufhellen), **an**,
   **🔒** (Remix lässt sie in Ruhe) und **✕**. **+ Ebene** oder **Stapeln mit
   …** legt eine weitere Vorlage als Ebene darüber.
3. **Inspektor** (rechts): nur die Felder, die der Inhalt nutzt – z. B.
   Deckkraft, Helligkeit, Tempo, bei Matrix-Effekten Schritte je Beat, bei
   Video das Medium. **+ Beat** an einem Feld bewegt es im Takt: Form (Puls,
   Sinus, Dreieck, Säge, Zufall, Bass), Rate in Beats und Tiefe. Die
   **Palette** ändert nur den Farbton – die Helligkeit bleibt bei Dimmer und
   Master.
4. **Makros** unter der Vorschau: **Energie** (Tempo aller Ebenen),
   **Beat-Tiefe** (alle „+ Beat“), **Deckkraft oben** und **Helligkeit** –
   ein Regler fährt mehrere Werte zugleich.
5. **🎲 Remix** würfelt alle nicht gesperrten Ebenen neu; **Remix zurück**
   holt den Stand davor genau zurück. **↶/↷** gehen Schritt für Schritt.
6. **Speichern** legt den Clip in die Clip-Bank der Show (Platz wählen oder
   „frei“ = nächster neuer Platz). Danach steht er im Visual Deck und lässt
   sich starten. Solange etwas nicht gespeichert ist, steht oben
   **● ungespeichert**.
7. **Als Vorlage merken** legt den Clip unter **Meine** ab – für alle Shows
   auf diesem Rechner. Jede Show bekommt beim Speichern eine eigene Kopie und
   bleibt so auch ohne die Vorlage vollständig.
8. **Zeitleiste** (unter der Vorschau): je Ebene eine Spur mit ihren
   Blöcken, oben das Lineal in Takten, ein roter **Abspielkopf** läuft mit der
   Vorschau. Block **antippen** – der Inspektor bearbeitet genau diesen Block
   (bei nur einem Block wie bisher die ganze Ebene). Block **ziehen**
   verschiebt ihn, am **rechten Rand** ziehen ändert die Länge; beides rastet
   auf das **Raster** ein (1/16, 1/8, 1/4 = 1 Beat, 1/2 Takt, 1 Takt). Am
   Finger ist der Längengriff 44 px breit, die Zeitleiste scrollt beim Wischen
   nicht. Ein Zug ist ein Rückgängig-Schritt. **✂ Teilen** teilt den
   gewählten Block am Abspielkopf (auf das Raster gerundet; der hintere Teil
   läuft ohne Sprung weiter), **⧉ Duplizieren** legt eine Kopie dahinter,
   **🗑 Block** löscht. Rechtsklick bzw. langes Drücken auf einen Block bietet
   dasselbe.
9. **Übergänge:** Art (**Weiß-Blitz**, **Blende**, **Wischen ←/→**) und
   Länge wählen, dann **+ Übergang** – er liegt mittig auf dem Anfang des
   gewählten Blocks (zwischen ihm und dem Block davor) und erscheint als
   Zeichen in der Zeile „Überg.“. Antippen wählt ihn, **✕ Übergang**
   entfernt ihn. Der Weiß-Blitz gehört zum Bild: Master, Dimmer und
   **Bildschirm schwarz** halten ihn wie jedes andere Bild dunkel.
10. **Lied-Raster:** in der Lied-Auswahl ein im BPM-Generator analysiertes
   Lied der Playlist wählen – der Clip ist dann **liedgebunden** (♪ auf der
   Kachel im Visual Deck und in der Galerie). Taktmarken und Abschnitte
   kommen aus der Analyse, „1 Takt“ rastet auf die Takte des Lieds ein, und
   **✂ Auf Abschnitte** teilt alle Blöcke an den Abschnittsgrenzen (ein
   Rückgängig-Schritt). Ohne Lied gilt das 4/4-Raster.
11. **⤢** blendet Ebenen-Stapel und Makros aus und gibt Vorschau und
   Zeitleiste mehr Platz.

Die Vorschau im Editor schreibt keine DMX-Werte und rechnet nur, solange der
Editor zu sehen ist.

### Videos

Videos laufen auf Bildschirmen in voller Bereichsgröße und im Takt.

1. **Importieren:** im VJ-Editor die Vorlage **Bild/Video** öffnen (oder eine
   Ebene mit dem Inhalt „Bild/GIF/Video“), im Inspektor **🎞 Video wählen …**
   → **Importieren …**. Der Import läuft im Hintergrund mit Fortschritt und
   lässt sich abbrechen. Dabei entstehen ein Vorschaubild, ein Sprite (zehn
   Ausschnitte über die Länge, in der Auswahl als kleine Vorschau) und ein
   720p-Proxy, in dem jedes Bild für sich steht – damit springt das Video ohne
   Ruckeln. Dieselbe Datei wird nur einmal abgelegt, auch unter anderem Namen.
2. **Wählen:** Kachel antippen (rechts läuft die Vorschau), **Übernehmen**. Das
   Video gehört damit zur Show; die Datei selbst bleibt im Medien-Ordner des
   Rechners (`vj_media` im Datenordner).
3. **Zeitmodus** im Inspektor:
   * **Echtzeit** – das Video läuft in seiner eigenen Geschwindigkeit.
   * **Strecken** – die Videolänge liegt genau auf N Beats (Standard 16); das
     Ende trifft auf die Eins, bei jedem Tempo.
   * **Neustart je N Beats** – Echtzeit, aber alle N Beats (4 = je Takt) von
     vorn.
   * **Halten** – Standbild an der gewählten Stelle.
4. **Live:** Ein Clip mit Video, der auf den Fang wartet, wird schon vor der
   Eins geladen – der Wechsel kommt ohne schwarzes Zwischenbild.

**Grenzen und Meldungen:**

* Je Bildschirm-Ausgabe läuft höchstens **ein 4K-Video** in voller Auflösung;
  weitere laufen als 720p-Proxy und melden „backen“ (fertig gerechnete Clips
  kommen später).
* Fehlt die Datei (Show auf einem anderen Rechner geöffnet), bleibt die Ebene
  **schwarz** und meldet „Video fehlt“; beim Laden der Show steht der Hinweis
  in der Statuszeile. Die Datei dann auf diesem Rechner erneut importieren.
* Ohne das Zusatzpaket **PyAV** (FFmpeg) zeigt die Auswahl oben einen Hinweis
  und Importieren ist aus; alles andere läuft normal.

## Netzwerk-Falle bei Art-Net und sACN

Der Rechner muss **im selben Netz** wie der Node liegen. Hat der Node `192.0.2.50`,
braucht die Netzwerkkarte des Rechners eine Adresse `192.0.2.x` (Maske
`255.255.255.0`). Häufiger Fehler: ein USB-Netzwerkadapter ohne DHCP bekommt nur eine
Adresse `169.254.x.x` — dann erreicht Art-Net den Node nicht, obwohl der Dialog
„Aktiv" meldet. Abhilfe: dem Adapter eine feste Adresse im Netz des Nodes geben und mit
`ping 192.0.2.50` prüfen. Hat der Rechner mehrere Karten (WLAN und Lichtnetz), wähle
in Schritt 3 die richtige **Netzwerkkarte:**.

Mehr zu Art-Net (Port 6454, Universumsnummern): [ARTNET.md](../ARTNET.md). Grundlagen zu
DMX und Universen: [DMX_PROTOCOL.md](../DMX_PROTOCOL.md).

## DMX empfangen: die Firewall-Abfrage

Senden braucht keine Freigabe, **Empfangen** schon. Sobald du im Reiter **DMX-Eingang**
den Art-Net- oder sACN-Eingang (oder die **Fernsteuerung**) einschaltest, lauscht LightOS
auf UDP 6454 (Art-Net) bzw. 5568 (sACN).

- **Windows** fragt dann beim ersten Mal mit „Windows-Sicherheitswarnung“, ob
  `LightOS.exe` Daten aus dem Netzwerk empfangen darf. LightOS sagt das vorher an: oben
  im Reiter steht ein Hinweis, und beim ersten Haken erscheint einmal ein kurzes
  Fenster. Für ein Pult im selben Netz: **Zulassen** (privates Netzwerk). Ohne
  Freigabe kommt nur an, was auf diesem Rechner selbst gesendet wird. Jede Antwort legt
  in Windows eine Regel an — ändern lässt sie sich unter Windows-Sicherheit →
  Firewall- & Netzwerkschutz → „Zugriff von App durch Firewall zulassen“.
- **Linux** fragt nicht. Ist eine Firewall aktiv (z. B. `ufw`), blockiert sie still;
  `sudo ufw status` zeigt, ob sie läuft.
- **macOS** fragt beim ersten Empfang, sofern die Firewall eingeschaltet ist.

LightOS ändert selbst nichts an der Firewall.

**Empfangen auf:** (oben im Reiter **DMX-Eingang**) legt fest, worauf LightOS lauscht. Die
Wahl gilt für Art-Net- und sACN-Eingang und die Fernsteuerung gemeinsam, wird sofort
wirksam und bleibt auf diesem Rechner gespeichert:

| Wahl | Was ankommt | Windows-Abfrage |
|---|---|---|
| **Alle Netzwerkkarten (Vorgabe)** | alles, wie bisher | ja |
| eine Netzwerkkarte, z. B. `eth1 — 192.0.2.10` | nur, was über diese Karte kommt; sACN tritt dort den Multicast-Gruppen bei | ja |
| **Nur dieser Rechner (127.0.0.1)** | nur ein zweites Programm auf demselben Rechner; sACN nur als Unicast an `127.0.0.1` | nein |

Kommt nach dem Einschalten **5 Sekunden lang gar nichts** an, ergänzt die Statuszeile des
Eingangs (und der Mitschnitt-Assistent) die Firewall als mögliche Ursache und sagt, wo du
die Freigabe nachsiehst. Kam vorher schon etwas an, ist es nicht die Firewall.
Ausführlich für Windows: [Netzwerk vorbereiten (Windows)](../anleitung_netzwerk_windows/ANLEITUNG.md).

## Weiterlesen

- [Unterstützte DMX-Interfaces](INTERFACES.md) — Kompatibilitätsliste, Treiber-Links und
  „Ethernet→DMX per LAN-Kabel direkt am PC“ Schritt für Schritt.
- [Zwei Universen über zwei Adapter](../anleitung_zwei_universen/ANLEITUNG.md) — ENTTEC
  auf Universum 1 und Art-Net auf Universum 2 Schritt für Schritt, mit den Regeln für
  doppelte Ziele.
- [Enttec und Art-Net gleichzeitig](../anleitung_enttec_artnet/ANLEITUNG_ENTTEC_ARTNET.md)
  — dasselbe Prinzip an einem zweiten Beispiel.
- [Erste Schritte](../anleitung_erste_schritte/ANLEITUNG.md) — Show anlegen, Gerät
  patchen, erster Wert im Programmer.

<!-- Bilder: venv/bin/python tools/anleitungsbilder.py ausgabe_einrichten (docs/ANLEITUNGSBILDER.md) -->
