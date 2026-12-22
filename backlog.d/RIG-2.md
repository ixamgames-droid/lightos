ID: RIG-2
Prioritaet: P2
Status: teils
Status-Notiz: Rechenkerne Fahrprofil (fahrzeit/position), Hoehe <-> 16-Bit-DMX und Gleichlauf mehrerer Hubpunkte, Pruefung Cue-Zeit gegen Fahrzeit geliefert; Konzept liegt zur Entscheidung vor; offen: Modell und 3D (Stufen A/B), Ausgabe nur nach Ja (Stufe C)
Nach: RIG-1
Titel: Fahrbare Traversen: Kettenzuege/Winden per DMX rauf und runter, im 3D-Visualisierer mitbewegt

**Herkunft:** Wunsch des Projektinhabers vom 02.12.2026: Traversen sollen rauf und runter fahren koennen, z. B. mit Motoren (Kettenzuege), und das soll in LightOS gesteuert und im 3D-Visualisierer gezeigt werden.

**Ziel:**
1. **Recherche mit Beleg:** Wie bewegte Traversen in der Praxis gesteuert werden — Elektrokettenzuege mit Motorsteuerung (Direktsteuerung vs. Niederspannungssteuerung), kinetische Winden mit DMX-Eingang, Positionsrueckmeldung (Encoder), Gruppenfahrt mehrerer Zuege mit Gleichlauf. Welche Steuerungen DMX oder Art-Net/sACN annehmen und welche Kanaele sie erwarten (Position, Geschwindigkeit, Freigabe, Status). Regeln: IGVW SQ P2 (Elektrokettenzuege), DGUV Vorschrift 17/18, DGUV Information 215-313, D8/D8+/C1-Einstufung, DIN EN 17115. Herstellerquellen nennen.
2. **Modell:** Eine Traverse aus RIG-1 kann an Hubpunkte (Zug/Winde) gehaengt werden; jeder Hubpunkt ist ein Fixture mit Position (m, 8/16 Bit), Geschwindigkeit und Freigabe. Mehrere Hubpunkte einer Traverse fahren als Gruppe; Schraeglage nur innerhalb einstellbarer Grenzen.
3. **3D-Visualisierer:** Traverse samt angehaengter Geraete faehrt mit begrenzter Geschwindigkeit wie die echte Mechanik; Lichtkegel und Positionen der Lampen folgen; Fahrbereich und Endlagen sichtbar; Kollisionswarnung mit anderen Objekten optional.
4. **Steuerung:** Programmer, Cues (Fahrt als Cue mit Ueberblendzeit = Fahrzeit), VC-Fader; RIG-1-Stueckliste fuehrt Zuege, Anschlagmittel und Gewicht je Hubpunkt mit.
5. **Sicherheit:** LightOS treibt nie selbst Motoren an und sendet nur Zielwerte an eine zugelassene Motorsteuerung mit eigenem Not-Halt, Endschaltern und Lastueberwachung. In LightOS: Freigabe nur bewusst (scharf/unscharf wie bei Lasern), nach Show-Laden und Neustart unscharf; „Alles Weiss“, Matrix-, EFX- und Zufalls-Effekte fassen Hubachsen nie an; BLACKOUT laesst die Position unveraendert (kein ungewollter Sprung), NOT-AUS-Verhalten festlegen und dokumentieren. Hinweis: Lasten ueber Personen nur nach den genannten Regeln und mit befaehigter Person; die Software ersetzt keine Abnahme oder Freigabe.

**Erledigt, wenn:** eine Traverse an zwei Hubpunkten in LightOS als fahrbar angelegt, per Cue mit Fahrzeit bewegt und im 3D-Visualisierer mit begrenzter Geschwindigkeit samt Lampen mitbewegt wird (Test mit festen Werten), ohne Freigabe keine Positionswerte ausgegeben werden (Test), Effekte/„Alles Weiss“ die Hubachsen nicht veraendern (Test), BLACKOUT die Position haelt (Test), Recherche und Sicherheits-Hinweis in docs/.

**Recherche und Sicherheitskonzept (22.12.2026):** `docs/KONZEPT_BEWEGTE_LASTEN.md` (Regeln mit Quellen, Aufgabenteilung Windensteuerung/LightOS, Verhalten bei Ausfall, Stufen A–C). Entscheidung des Projektinhabers vom selben Tag: Steuerung mit einplanen, aber kein Code, der Werte an Antriebe ausgibt, bevor er das Konzept gesehen und ausdruecklich zugestimmt hat. Waechter: `tests/test_rig2_keine_ausgabe.py`.
