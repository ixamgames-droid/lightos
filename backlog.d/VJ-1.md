ID: VJ-1
Prioritaet: P2
Status: teils
Status-Notiz: Teil 1 (Recherche, Messung, Qt-freier Kern) geliefert; Geraet, Sperre, Renderer, Fenster, VC und Vorschau offen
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

**Bauplan und Teil 1 (2026-12-06):** Bauplan aus drei Entwuerfen: Der Bildschirm wird ein DMX-Geraet (fixture_type screen) in einem gesperrten Bildschirm-Universum, damit Programmer, Szenen, Cues, VC, Gruppen, GM und BLACKOUT ohne neue Steuerstrecke wirken; Bild per numpy im eigenen Thread, Anzeige per QPainter im Vollbild, 3D-Vorschau mit demselben Bild. Schritte: 1a Recherche/Messung, 1b Qt-freier Kern, 1c Geraet plus Sperre, 1d Compositor/Renderer, 1e Ausgabefenster, 1f VC „Bildschirm schwarz", 1g Vorschau, 1h Abnahme. Geliefert (1a+1b): docs/VJ_AUSGABE_RECHERCHE.md (Monitor/Beamer/Wayland, NovaStar/Colorlight, NDI-Lizenz und ARM64, Spout/Syphon, QPainter gegen QRhi, Shader-Lizenzen, mit Quellen) und Messwerte Linux (Tunnel 640x360 rund 7 ms, 2x2 rund 5 ms, 44-Hz-Takt ohne messbaren Versatz); tools/vj_messung.py (Vollbild nur mit LIGHTOS_ECHTE_AUSGABE=1); src/core/vj mit Katalog (IDs nur angehaengt, Stufen zu je 8, 0 = schwarz), Inhalten (Vollfarbe, Verlauf, Tunnel, Ringe, Partikel, Spektrum, 17 Matrix-Algorithmen grob 32x18 hochskaliert, Bild/GIF/Video ueber den FM-81-Leser, ohne PyAV klare Meldung) und Takt (Tempo-Bus mit Hochrechnung ueber den neuen Vorschub-Zeitstempel, Freilauf, Halt bei Freeze). Tests tests/test_vj1_messwerkzeug.py, tests/test_vj1_inhalte.py, tests/test_vj1_takt.py.

**Offen:** Messung auf Windows ARM64 und x64 (Rechner B/D), Schritte 1c bis 1h.
