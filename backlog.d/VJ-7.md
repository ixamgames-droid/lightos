ID: VJ-7
Prioritaet: P1
Status: teils
Status-Notiz: Live-Ansicht (Raster, Fang mit Countdown, Spaltenstart, Toggle/Gate, ⚡ Jetzt, Master/Dimmer, Weiss/Schwarz/Stotter, Party, Look → Cue) und Programmer-Reiter geliefert, Tests gruen; offen: Vorschau-Bus, Autopilot, Legato, Reaktivitaet, Look → Palette, gespeicherte Decks, Xephyr-Klicktest 2x2, DMX-Jitter-Messung
Nach: VJ-5
Titel: Live-Raster (Visual Deck) und Programmer-Reiter

**Herkunft:** VJ-Editor-Endkonzept „Visual Deck“ (06.12.2026), vom Projektinhaber angenommen. Reihenfolge laut Entscheidung: Editor und Live-Raster zuerst (VJ-5 bis VJ-8), eigener Ausgabeprozess VJ-12 parallel und Pflicht vor dem ersten echten Einsatz.

**Ziel:** Ansicht Live mit Decks, Clip/Overlay × 6 Looks, Spaltenstart, Countdown-Ring, Toggle/Gate, Legato, ⚡ Jetzt, Party-Modus, Weiß/Schwarz/Stotter, Master, Reaktivität, Look → Cue/Palette, Vorschau-Bus 320×180, Autopilot 16 Schritte; Programmer-Reiter „Bildschirm“

**Erledigt wenn:** Jeder Klick erzeugt nur `set_programmer_value` (Test); Look → Cue ergibt einen abspielbaren Cue; 44-px-Ziele; Xephyr-Klicktest mit 2×2-Bildschirm; DMX-Jitter mit 12 sichtbaren Kacheln gemessen

**Geliefert (2026-12-07):**
- **Logik Qt-frei** `src/core/vj/live.py` (`LiveSteuerung`): Kachel-Tipp, Gate (halten, Loslassen holt den Vorwert), Toggle (zweiter Tipp = 0), Spaltenstart (leere Zelle laesst den Bereich, Gate-Overlay startet nie mit der Spalte, laufendes gesperrtes Overlay bleibt), Master (`intensity`), Bereichs-Dimmer (genauer Schluessel `intensity#(k+1)` OHNE `head` — sonst zoege FM-17 den geteilten Master mit), Weiss/Stotter halten (Vorwerte gemerkt, Loslassen stellt sie her; Show-Wechsel verwirft sie ohne Zurueckschreiben), Fang je Bildschirm (`bildschirm_angaben`), Look → Cue, Zustand fuer den Countdown-Ring. **Jeder Klick nur `set_programmer_value`** — ⚡ Jetzt und Schwarz schreiben gar nichts.
- **⚡ Jetzt** im Renderer: `Renderer.jetzt()` / `VjAusgabe.jetzt(fids)` setzt ein Zeitfenster (0,3 s, `JETZT_FENSTER`), in dem wartende und ankommende Clip-Wechsel ohne Fang schalten (der Programmer-Wert erreicht den Renderer erst ueber den Ausgabe-Thread). Aendert nur den Zeitpunkt; Blackout/Schwarz/GM bleiben vorne. `Renderer.clip_zustand(k)` liefert Spuren + Beat fuer die Anzeige.
- **Deck:** bis VJ-8 eigene Decks speichert, aus der Clip-Bank (Spur-Vorschlag clip/overlay, je Seite 6 in Platz-Reihenfolge, Blaettern). Deck-Wahl je Bildschirm oder „Alle Bildschirme (gemeinsam)“, Bereichskarte B1 … Bn mehrfach.
- **Oberflaeche** `src/ui/vj/live_deck.py`: `LiveDeckView` als Reiter **Playback → Visual Deck**; Kacheln selbst gezeichnet (16:9-Vorschaubild je Bank-Stand einmal gerechnet, Art-Etikett, Platz, gruener Rand = laeuft, gelber Ring mit Rest-Beats = wartet), Party-Modus (grosse Kacheln, nur Clip-Zeile), Hinweis „Master steht auf 0 %“. Anzeige-Takt 80 ms nur bei Sichtbarkeit; Zustand je Ziel einmal pro Takt. `BildschirmReiter` als Programmer-Reiter „Bildschirm“, nur sichtbar mit Bildschirm in der Auswahl (Muster Laser-Reiter). Touch: alle Ziele ≥ 44 px. `hideEvent` mit `@abbau_still`, laesst gehaltene Tasten los.
- Capability-Manifest (Live-Raster), Anleitung `docs/anleitung_ausgabe_einrichten/ANLEITUNG.md` („Live spielen: Visual Deck“).
- Bilder (offscreen gerendert, mit echtem Renderer und manueller Uhr): `berichte/vj7_2026_12_07/` (lokal, nicht im Repo).
- Tests `tests/test_vj7_live_raster.py` (19): Klick-Waechter (Universum nur aus Programmer-Flush/Render-Takt, ⚡ Jetzt/Schwarz ohne Werte), Bereichs-Dimmer zieht den Master nicht, Weiss/Stotter halten und zurueck, Countdown/Fang mit manueller Uhr (Ring 0,75 bei Beat 1, Wechsel auf Beat 4), ⚡ Jetzt sofort + Gegenprobe ohne, Blackout bleibt schwarz, Spaltenstart mit Dauer/Gate, Toggle/Gate, mehrere Bildschirme, Look → Cue abspielbar (GO setzt die Kanaele), Fang einstellen, 44 px, Party, Kachel-Vorschau/Ring, Programmer-Reiter, Show-Wechsel verwirft gehaltene Vorwerte, `@abbau_still`, Abbau ohne Warnungen.

**Nachbesserung nach Pruefung (2026-12-07):**
- Ueberlappend gehaltene Tasten klemmten: Stotter halten, Weiss dazu, Stotter zuerst los -> nach Weiss-Loslassen blieb der Stotter-Strobe stehen (gleich bei Gate unter Weiss, und bei `alles_loslassen`). `_zurueck` reicht den Vorwert jetzt an die spaeter gedrueckte Taste weiter statt zu schreiben; `alles_loslassen` rueckwaerts.
- Gate klemmte, wenn die Kachel waehrend des Haltens neu gebaut wurde (Programmer-Reiter loescht die Knoepfe bei Bank-/Auswahl-Aenderung, kein `released` mehr) oder eine andere Kachel zeigte: die Ansicht merkt sich die gedrueckte Kachel je Knopf, laesst sie beim Neubau los.
- `Compositor.clip_zustand` las `fang_bei` zweimal ohne Sperre — der Render-Thread konnte dazwischen auf None stellen, dann `float(None)` im Anzeige-Takt. Jetzt einmal gelesen, `zustand` prueft zusaetzlich.
- Ohne Bildschirm-Ausgabe baute die Ansicht in JEDEM Takt neu (jeder `stand_bauen` traegt eine neue Version -> Vorschaubilder 12,5x/s im GUI-Thread). Bank wird ohne Ausgabe bis zum Show-Wechsel gemerkt.
- Look → Cue mit Rueckgaengig (Cue weg, eine dafuer neu angelegte leere Liste „Visual Deck“ auch).
- Tests `NachbesserungTest` (8, ohne Fix rot).
- Waechter `test_backlog_fragment_zugriff` war rot: die Docstrings von `test_vj5_clip_modell`/`test_vj7_live_raster` nannten den Fragment-Pfad — umformuliert.

**Offen:**
- Vorschau-Bus 320×180 mit „GO auf Fang“, Autopilot 16 Schritte, Legato, Reaktivitaet, Look → Palette (PaletteType VJ), Programmbild in der Ansicht.
- Decks als eigene Objekte speichern (Spaltennamen, Zellen frei belegen) — mit dem Editor VJ-8.
- Xephyr-Klicktest der echten App mit 2×2-Bildschirm und die DMX-Jitter-Messung mit 12 sichtbaren Kacheln (Ausgabe-Thread laeuft im Probelauf ohne Geraet; Messung am PC ohne uDMX-Ausgabe noch aufzusetzen).
- ⚡ Jetzt wirkt je Bildschirm auf alle wartenden Wechsel (auch ein Gate-Druck zieht andere wartende Starts dieses Bildschirms vor).
- Weiss/Gate halten: ein Tipp oder Clear WAEHREND des Haltens wird beim Loslassen von den gemerkten Vorwerten ueberschrieben; der Clip startet nach Weiss/Gate neu bei Beat 0 (kein Weiterlaufen im Hintergrund wie bei „Alles Weiss“).
- Kachel-Ansicht liest den Compositor-Zustand ohne Sperre aus dem GUI-Thread (nur Zahlen/Tupel, schlimmstenfalls ein Takt alt).
