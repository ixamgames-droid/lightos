ID: VJ-4
Prioritaet: P3
Status: todo
Status-Notiz: Idee aus einem Video; Inhalt noch vom Projektinhaber zu bestaetigen
Nach: VJ-3
Titel: Licht folgt dem Finger: Hand-/Fingerbewegung per Kamera (auch NDI-Videoquelle) steuert Moving Heads und Effekte

**Herkunft:** Wunsch des Projektinhabers vom 02.12.2026 („vielleicht koennen wir sowas auch noch einbauen“) mit einem Instagram-Video aus dem Lichtdesign. Das Video selbst war fuer die Sitzung nicht abspielbar; lesbar waren nur Beschreibung und Schlagworte („fingerlight“, „grandMA3“, „NDI“). **Annahme, vom Projektinhaber zu bestaetigen:** eine Kamera erkennt Hand bzw. Finger, und das Licht (Moving Heads, Strahlen, Matrix) folgt der Bewegung live; das Kamerabild kommt ggf. als NDI-Videostrom.

**Ziel (nach Bestaetigung):**
1. **Recherche mit Beleg:** wie solche Aufbauten gemacht werden (Kamera + Hand-Erkennung, z. B. Landmarken-Modelle, Ausgabe als OSC/Art-Net an das Pult; NDI als Videoquelle), Latenz, Rechenlast, was ohne schwere Abhaengigkeit geht.
2. **Eingang:** Kamera (USB oder NDI-Quelle) -> Hand-/Fingerposition (x/y, ggf. Abstand, Geste wie Faust/offen) -> neue Steuerquelle in LightOS, ansprechbar wie ein XY-Pad (Raum-Pad/Positionsziel im 3D, vgl. vorhandenes Raum-Pad) bzw. als Fader-Wert.
3. **Abbildung:** Fingerposition auf Buehnenpunkt -> Moving Heads zielen dorthin (vorhandene Positions-/Raumziel-Logik nutzen); Gesten loesen Cues/Flash aus; Glaettung gegen Zittern; Bereich begrenzbar (nie ins Publikum blenden).
4. **Vorschau:** Kamerabild mit erkannter Hand in der App, Live-Folgen im 3D-Visualisierer.
5. **Sicherheit:** Ein Schalter aktiviert die Steuerung; verliert die Kamera die Hand, bleibt das Licht stehen (kein Springen); Laser nie per Kamera.

**Erledigt, wenn:** (nach Bestaetigung des Inhalts) eine Kamera-Handposition ein Moving-Head-Ziel im 3D-Visualisierer live bewegt (Test mit aufgezeichneten Positionsdaten statt Kamera), Glaettung und Bereichsgrenze wirken (Test), Verlust der Hand das Licht stehen laesst (Test), Recherche in docs/.
