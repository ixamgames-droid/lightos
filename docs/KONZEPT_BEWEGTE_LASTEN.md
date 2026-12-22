# Konzept: Fahrbare Traversen und bewegte Bildschirme (RIG-2, VJ-3)

**Stand:** 22.12.2026 · **Status: Entwurf, wartet auf die Entscheidung des Projektinhabers.**
Bis dahin gibt LightOS keine Werte an Antriebe aus. Dieses Dokument ist eine
Arbeitsgrundlage, keine Rechtsberatung und kein Ersatz für die Beurteilung durch
sachkundige Personen.

## Das Wichtigste in Kürze

1. **DMX ist für gefährliche Anwendungen ausdrücklich nicht gedacht.** Das steht so im DMX-Standard selbst [1]. LightOS kann deshalb nie der Teil sein, auf dessen Funktionieren sich jemand verlässt.
2. **Alles, was Menschen schützt, liegt in der Windensteuerung:** Not-Halt, Endlagen, Überlast, Gleichlauf, Bremsen, Totmann. Es muss auch dann wirken, wenn LightOS abstürzt oder Unsinn sendet.
3. **LightOS darf planen, anzeigen und später höchstens Wünsche senden** (Zielposition, Höchsttempo) an eine Steuerung, die selbst entscheidet, ob sie fährt.
4. **Bewegen über Personen** ist nach den gelesenen Regeln nur mit Zügen und Steuerungen der höchsten Klasse zulässig (C1). Dafür soll LightOS nicht als Bedienstelle dienen.

## 1. Welche Regeln gelten

Gelesen am 22.12.2026. „Nicht im Original gelesen“ ist jeweils dazugeschrieben.

| Regel | Was sie für uns bedeutet |
|---|---|
| **DGUV Regel 115-002** (Mai 2024) zu DGUV Vorschrift 17/18 [2] | Zum Bewegen und Halten von Lasten über Personen nur dafür ausdrücklich geeignete Arbeitsmittel. Nennt als Maßnahmen u. a. redundante Bremsen oder selbsthemmende Getriebe, Schutz gegen Überlast, Übergeschwindigkeit und Wiederanlauf, Totmannprinzip, Beherrschung von Steuerungsausfällen, Not-Halt und Sichtverbindung zwischen Steuerstelle und Gefahrstelle. |
| **DGUV Information 215-313** „Lasten über Personen“ (Juli 2020) [3] | Können Personen im Gefahrenbereich sein, muss die Befehlseinrichtung beim Loslassen von selbst zurückgehen und die Bewegung sofort enden (Tippen/Totmann). Hängende Lasten ständig beobachten, sonst Einweiser. Last muss bei Energieausfall sicher gehalten werden. |
| **IGVW SQ P2** „Elektrokettenzüge“ [4] | Teilt Züge in Klassen (siehe unten). Gelesen wurde die Ausgabe 2010; Hersteller zitieren inzwischen eine Ausgabe 2024, die **vor jeder Umsetzung beschafft und abgeglichen werden muss**. |
| **DIN EN 17206** Maschinen für Bühnen (deutsche Fassung 2022-02) [5] | Einfehlersicherheit durch doppelte Auslegung oder Redundanz; das nötige Sicherheitsniveau ergibt sich aus einer Risikobeurteilung, nicht aus einer festen Zahl. Kostenpflichtig, **nicht im Original gelesen**, hier nach einem Fachaufsatz. |
| **DGUV Vorschrift 54/55** Winden, Hub- und Zuggeräte | Gilt für Hebezeuge allgemein. **Nicht im Original gelesen.** |
| **EU-Maschinenverordnung 2023/1230** | Löst nach Sekundärquellen ab dem 20.01.2027 die Maschinenrichtlinie ab. Ob und wie sie eine reine Software wie LightOS betrifft, ist **offen** und vor einer Ausgabe an Antriebe zu klären. |

**Klassen der Kettenzüge** (SQ P2, Ausgabe 2010):

| Klasse | Halten über Personen | Bewegen |
|---|---|---|
| **D8** | nein (nur mit zusätzlicher Sicherung) | nur beim Auf- und Abbau, niemand darunter |
| **D8 Plus** | ja, nach dem Stillsetzen | nur, wenn niemand unter der Last ist |
| **C1** | ja | auch über Personen, mit passender Steuerung |

## 2. Was DMX leisten kann und was nicht

Der Standard ANSI E1.11-2024 schreibt in Abschnitt 1.5 [1]:

> „Since this Standard does not mandate error checking or other elements of reliable data transport, DMX512 is not an appropriate control protocol for hazardous applications.“

Dazu kommt, was wir aus dem eigenen Betrieb kennen: Ein Netzwerkknoten kann beim Ausfall
des Signals den **letzten Wert festhalten**. Eine Winde mit Zielposition fährt dann
einfach weiter bis zum Ziel. Ein Absturz von LightOS stoppt also keine Fahrt.

**Wie echte Geräte es lösen:** Die Winden von Wahlberg (10 und 25 kg) nehmen DMX an, mit
Position in 16 Bit, Tempo und teils einem Freigabekanal, der nur in einem schmalen Bereich
(50–55 %) gilt. Das Handbuch der Winch 10 verbietet den Einsatz über Köpfen und nennt
keinen eigenen Not-Halt; bei der Winch 25 ist er ab Werk ausgeschaltet [6][7]. Die größeren
Winden von Kinetic Lights führen Not-Halt und Sicherheitsüberwachung getrennt von der
Showsteuerung [8]. **„Nimmt DMX an“ heißt also nicht „ist sicher“.**

## 3. Wer macht was

| Aufgabe | Windensteuerung | LightOS |
|---|---|---|
| Not-Halt | **ja**, eigene Verdrahtung | nie als Not-Halt bezeichnen |
| Endlagen, Referenzfahrt | **ja** | zeigt Grenzen, begrenzt Eingaben |
| Überlast, Schlaffseil | **ja** | warnt bei der Planung (Ampel je Zug) |
| Gleichlauf, Gruppe bei Fehler stoppen | **ja** | rechnet passende Tempi vor |
| Haltebremse, Halten bei Stromausfall | **ja** | – |
| Totmann/Zustimmtaster | **ja**, an der Steuerung verdrahtet | kann ihn nicht ersetzen: eine Maus oder ein Touchscreen ist kein Totmannschalter |
| Freigabe | prüft sie selbst | sendet höchstens einen zusätzlichen Wunsch |
| Zielposition und Tempo | führt aus oder verweigert | schlägt vor |

**Wer fahren darf:** eine vom Betreiber beauftragte, unterwiesene Person mit freier Sicht
auf die ganze Last, sonst mit Einweiser. Beurteilung und Abnahme gehören Sachkundigen für
Veranstaltungsrigging. LightOS fragt nach dieser Bestätigung, prüfen kann es sie nicht.

## 4. Verhalten von LightOS (falls es je Zielwerte sendet)

| Ereignis | Verhalten |
|---|---|
| Programmstart, Show laden, Absturz und Neustart | unscharf; es wird nichts gesendet, bis jemand neu scharf schaltet und die gemeldete Ist-Position bestätigt |
| BLACKOUT, Grand Master, „Alles Weiß“, Effekte, Zufall | fassen Bewegungsachsen **nie** an; ein Blackout auf 0 wäre sonst ein Fahrbefehl |
| Cue mit Fahrt | fährt nur scharf und nur, wenn Fahrzeit und Grenzen passen; keine Fahrt durch Timecode, Musik oder Automatik |
| Knopf „Fahrt anhalten“ in LightOS | Komfort, ausdrücklich **kein** Not-Halt |
| Signalausfall | LightOS kann ihn nicht beherrschen; Voraussetzung ist eine Steuerung, die dann nachweislich anhält |
| Fernbedienung über Handy oder Web | gesperrt |

## 5. Umsetzung in Stufen

| Stufe | Inhalt | Ausgabe an Antriebe |
|---|---|---|
| **A Planung** | Hubachse als Teil der Traverse bzw. des Bildschirms: Weg, Grenzen, Tempo, Klasse des Zugs, Last; Stückliste und Ampel | keine |
| **B 3D-Anzeige** | Traverse fährt im Visualisierer mit begrenztem Tempo, Lampen und Bild fahren mit; Cue-Zeit wird gegen die Fahrzeit geprüft | keine |
| **C Ausgabe** | nur nach eigenem, ausdrücklichem Ja; davor Prüfung durch eine sachkundige Person, festgelegte Steuerung, Test ohne Last | erst hier |

**So bleibt C heute sicher ausgeschlossen, ohne es zu verbauen:**

- Eine Hubachse ist im Datenmodell **kein Gerät** und hat **keine DMX-Adresse**. Es gibt also keinen Schalter, den man versehentlich umlegen könnte.
- Die fertigen Rechenkerne für Höhe bzw. Winkel ↔ DMX-Wert liegen bereit, werden aber nirgends benutzt. Ein Test (`tests/test_rig2_keine_ausgabe.py`) schlägt an, sobald sie außerhalb der Planung eingebunden werden.
- Stufe C käme als eigener Ausgabeweg dazu, nicht als Kanaltyp im normalen Patch, wo Effekte und Master wirken.

**Eine Lücke, die es heute schon gibt:** Wer eine Winde mit einem allgemeinen Profil als
gewöhnliches Gerät patcht, kann sie jetzt schon über LightOS ansteuern, und BLACKOUT oder
ein Effekt würde sie bewegen. Vorschlag: Warnung in der Anleitung und beim Patchen von
Profilen, deren Name oder Kanäle nach Winde, Hub oder Motor aussehen.

## 6. Entscheidungen für den Projektinhaber

1. **Stufen A und B jetzt bauen?** Empfehlung: ja. Keine Ausgabe, großer Nutzen für Planung und Vorführung.
2. **Stufe C überhaupt verfolgen?** Empfehlung: erst entscheiden, wenn es eine konkrete Winde gibt. Ihr Handbuch bestimmt fast alles Weitere.
3. **Bewegen über Personen durch LightOS ausschließen?** Empfehlung: ja, dauerhaft und sichtbar im Programm.
4. **Warnung beim Patchen einer Winde als normales Gerät?** Empfehlung: ja, unabhängig vom Rest.
5. **Vor Stufe C nötig:** SQ P2 in der aktuellen Ausgabe und DIN EN 17206 beschaffen (die Norm kostet ab rund 230 €) und eine sachkundige Person für Veranstaltungsrigging hinzuziehen.

## Quellen

1. ANSI E1.11-2024, Abschnitte 1.3–1.5: <https://tsp.esta.org/tsp/documents/docs/ANSI%20E1.11%20-%202024.pdf>
2. DGUV Regel 115-002, Mai 2024: <https://cdn.vbg.de/media/3584104c80a14bd389a0fe7c27afad8b/dld:attachment/115-002%20VBG%20web.pdf>
3. DGUV Information 215-313, Juli 2020: <https://publikationen.dguv.de/widgets/pdf/download/article/597>
4. IGVW SQ P2, Ausgabe März 2010 (Kopie einer Vorlesungsseite): <https://stackingdwarves.net/public_stuff/guest_lectures+workshops/2016-06-18_Veranstaltungsplanung_ETI_Detmold/Material/IGVW-SQP2-Elektrokettenz%C3%BCge.pdf>; aktuelle Standards: <https://www.igvw.org/standards>
5. DIN EN 17206:2022-02 (Katalogseite): <https://www.din.de/en/getting-involved/standards-committees/nvbf/publications/wdc-beuth:din21:347804636>; Fachaufsatz, Protocol Winter 2021: <https://tsp.esta.org/tsp/news/documents/PWinter2021_CENEUStandard.pdf>
6. Wahlberg Winch 10, Handbuch 2022: <https://www.rosebrand.com/downloads/manual_winch10.pdf>
7. Wahlberg Winch 25, Handbuch 2017: <https://www.rosebrand.com/downloads/WAHL0006_Winch25_UserManual_805.220.007.pdf>
8. Kinetic Lights Winch XL (Produktseite, Handbuch nicht gefunden): <https://www.kinetic-lights.com/winch-xl>

**Nicht geklärt:** aktuelle Ausgabe von SQ P2 und der Normtext von EN 17206; DMX-Belegung und Ausfallverhalten anderer Hersteller; Regeln speziell für Kipp-Halterungen von Bildschirmen; genaues Verhalten der Wahlberg-Winden beim Ausfall des Signals (im Handbuch nicht beschrieben).
