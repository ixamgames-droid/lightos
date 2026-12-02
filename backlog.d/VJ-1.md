ID: VJ-1
Prioritaet: P2
Status: todo
Nach: VIZ-53
Titel: Visuals auf Bildschirmen: Musik-Effekte, Laufschrift und Tunnel ueber HDMI und mehrere Monitore (VJ-Ausgabe)

**Herkunft:** Wunsch des Projektinhabers vom 29.11.2026: neben Licht auch Bildschirme/Monitore ansteuern — ueber einen HDMI-Ausgang des Rechners oder weitere Bildschirme, ggf. ueber passende Geraete, mit vorgefertigten Effekten, die zur Musik pulsieren.

**Ziel (erste Recherche, dann Schritte):**
1. **Ausgabewege pruefen und belegen:** zusaetzliche Monitore/Beamer am Rechner (Vollbild-Fenster je Bildschirm, ohne Fensterrahmen), Video-Wall-Controller und LED-Wand-Prozessoren (nehmen ein HDMI-Signal), Netzwerk-Video (NDI) und Austausch mit VJ-Programmen (Spout unter Windows, Syphon unter macOS) — was davon ohne schwere Abhaengigkeit geht, mit Herstellerquellen.
2. **Effekt-Bibliothek fuer Bildschirme:** fertige, waehlbare Effekte (Tunnel, Pulse/Kreise, Balken/Spektrum, Partikel, Farbverlaeufe, Strobe-Flash), die dem Takt der MASTER-BPM bzw. der Musik folgen (vorhandenes BPM-/Audio-System nutzen) und deren Farben aus der Lichtshow uebernommen werden koennen.
3. **Text-Effekte:** eigener Text (z. B. ein Name, „Happy Birthday“), der mitpulsiert, als Laufschrift laeuft oder im Tunnel erscheint; Schrift/Farbe waehlbar.
4. **Mehrere Bildschirme kombinieren:** jeder Bildschirm eigener Effekt oder ein Bild ueber mehrere Bildschirme gespannt (Leinwand-Aufteilung wie bei LED-Matrizen, Anschluss an FM-80/VIZ-114-Ideen).
5. **Bedienung:** Effekte in Cues/Szenen und als VC-Tasten abrufbar, Vorschau in der App, Notfall „Bildschirm schwarz“ (wie BLACKOUT).

**Erledigt, wenn:** mindestens ein zweiter Bildschirm per HDMI im Vollbild einen Musik-Effekt und einen pulsierenden Text zeigt, waehlbar ueber VC/Cue, mit Recherche-Ergebnis zu Video-Wall/NDI in docs/; weitere Wege als eigene Folgepunkte.

**Ergaenzung des Projektinhabers (29.11.2026):** Der Bildschirm bzw. die Video-Wall soll ein **eigenes Fixture** sein — gepatcht wie ein Geraet (Bildschirm-/Video-Wall-Profil mit Groesse/Aufloesung/Anordnung), im **3D-Visualisierer** als Flaeche platzierbar und dort mit Vorschau des Inhalts sichtbar. Darauf lassen sich wie bei Lampen Funktionen „schicken“: Dimmer/Helligkeit, Farbe, **Stroboskop**, Effekt-Auswahl und Text — ueber Programmer, Szenen/Cues, VC und die Matrix-/Effekt-Engine (Video-Wall als Pixel-Raster wie eine LED-Matrix). Die Ausgabe an den echten Bildschirm laeuft ueber den HDMI-Ausgang (Vollbild auf dem gewaehlten Monitor) statt ueber DMX.

**Entscheidung des Projektinhabers vom 29.11.2026:** VJ-1 ist das naechste grosse Vorhaben.

**Ergaenzung des Projektinhabers (02.12.2026):** Beim Funktionsumfang an gaengigen VJ-Programmen orientieren; als Vorbild ist Resolume genannt: was es dort an Effekten und Funktionen gibt, soll LightOS auch unterstuetzen, und zwar moeglichst vollstaendig („alle“ solche Funktionen; eigene Umsetzung, keine Abhaengigkeit von Resolume). Ausserdem soll sich ein Bildschirm oder Beamer in mehrere Bereiche aufteilen lassen (z. B. 4 kleinere Bereiche oder beliebig viele Elemente), und jeder Bereich zeigt einen eigenen Inhalt. Fuer VJ-1 heisst das: Schritt 4 umfasst auch die Aufteilung EINES Ausgangs in Bereiche (mindestens Raster 2 x 2 mit je eigenem Effekt). Die vollstaendige Ziel-Liste (Ebenen, Mischmodi, Effekte, Quellen, Takt/Audio, Masken/Warping/Soft-Edge, Steuerung, NDI/Spout/Syphon) mit der Einteilung erster Meilenstein/spaeter steht in VJ-2.
