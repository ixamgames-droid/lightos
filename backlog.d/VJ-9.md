ID: VJ-9
Prioritaet: P2
Status: teils
Status-Notiz: Kern geliefert: Zeitleiste je Ebene (Ziehen/Laenge/Einrasten/Teilen/Duplizieren/Loeschen, Undo je Geste), Uebergaenge Weiss-Blitz/Blende/Wischen im Renderer, Lied-Raster aus BpmTimeline mit ✂ Auf Abschnitte, liedgebundene Clips gekennzeichnet, ⤢ Grossansicht; offen: Keyframes, ⤢ als eigenes Fenster, Wellenform, Inhalt je Block, Zoom
Nach: VJ-8
Titel: Beat-Zeitleiste mit Übergängen und Lied-Raster

**Herkunft:** VJ-Editor-Endkonzept „Visual Deck“ (06.12.2026), vom Projektinhaber angenommen. Reihenfolge laut Entscheidung: Editor und Live-Raster zuerst (VJ-5 bis VJ-8), eigener Ausgabeprozess VJ-12 parallel und Pflicht vor dem ersten echten Einsatz.

**Ziel:** Spuren mit ziehbaren, einrastenden Blöcken (1/16…Takt), Teilen, Längen-Griff, Übergänge als Objekte (Weiß-Blitz, Blende, Wischen), Lied-Raster aus `BpmTimeline`, ✂ Auf Abschnitte, Keyframes für Feinarbeit, ⤢ großes Fenster

**Erledigt wenn:** Tests: Einrasten, Undo/Redo, Rundreise; liedgebundener Clip wird als solcher angezeigt; ohne Analyse 4/4-Raster

**Geliefert (2026-12-08):**
- **Modell** (`src/core/vj/clip.py`): `Ebene.uebergaenge` (`{an_beat, art, dauer_beats}`, Arten `weiss_blitz`, `blende`, `wischen_links`, `wischen_rechts`; mittig auf der Blockgrenze), `Block.versatz` (Datei `versatz_beats`: hinterer Teil eines geteilten Blocks laeuft ohne Sprung weiter), `ClipDaten.lied` (`{titel, bpm_timeline}` = liedgebunden). Alle drei stehen nur in der Datei, wenn sie gesetzt sind — aeltere Clips laden und speichern bitgleich; robust gegen kaputte Werte.
- **Renderer** (`ebenen.clip_bild`): Block-Bild in `_block_bild` ausgelagert; im Fenster eines Uebergangs rechnet `_uebergang` — Blende mischt alt/neu, Wischen schiebt die Grenze ueber die Breite, Weiss-Blitz zieht das Ebenen-Bild Richtung Weiss (Spitze auf der Grenze). Der Blitz ist Teil des Bilds: Master, Dimmer, Grand Master und „Bildschirm schwarz“ halten ihn dunkel (Test). Ebenen ohne Uebergaenge rechnen bitgleich wie vorher (einmalig gegen den alten Renderer von `origin/main` an allen deterministischen eingebauten Vorlagen geprueft: 80 Bilder gleich).
- **Logik** (`src/core/vj/zeitleiste.py`, Qt-frei): Raster 1/16, 1/8, 1/4 (= 1 Beat), 1/2 Takt, 1 Takt; `einrasten` (Takt-Raster mit Lied auf die Taktmarken des Lieds); `lied_raster` aus `BpmTimeline` (Beatgrid = Clip-Beats, Taktmarken aus `downbeats_ms`, Abschnitte aus `sections`; ohne Beatgrid ueber den Median-BPM; ohne Analyse 4/4 aus dem aktuellen BPM); `lied_quellen` = analysierte Lieder der Player-Playlist (legt keinen Player an).
- **Arbeitskopie** (`editor.py`): `block_verschieben/-laenge/-teilen/-loeschen/-duplizieren`, `uebergang_setzen/-entfernen`, `lied_setzen`, `auf_abschnitte_schneiden` — je ein Undo-Schritt; `geste_beginnen/-beenden` macht eine Zieh-Geste zu EINEM Schritt (ohne Aenderung keiner). „Laenge“ des Clips zieht nur noch Ebenen mit einem einzigen Block mit. Inspektor-Funktionen (`wert_setzen`, `beat_setzen`, Farben, Medium; `vorlagen.wert_lesen/-setzen`, `beat_lesen/-setzen`) nehmen einen Block-Index.
- **Oberflaeche** (`src/ui/vj/zeitleiste_view.py`, `editor_view.py`): Zeitleiste unter Vorschau/Inspektor — Lineal in Takten mit Lied-Marken und Abschnittsnamen, Uebergangszeile, je Ebene eine 44-px-Spur, roter Abspielkopf im Takt der Vorschau. Block antippen waehlt ihn fuer den Inspektor (mehrere Bloecke: nur dieser Block; ein Block: wie VJ-8 die ganze Ebene), ziehen verschiebt, rechter Rand = Laengen-Griff (Maus ±6 px, Finger ±22 px = 44 px), alles rastet ein. Rechtsklick/langes Druecken: Teilen am Abspielkopf, Duplizieren, Loeschen, Uebergang. Werkzeugleiste: Raster, ✂ Teilen, ⧉ Duplizieren, 🗑 Block, Lied-Auswahl („Ohne Lied (4/4)“ / Lied des Clips / analysierte Lieder), ✂ Auf Abschnitte, Uebergangs-Art und -Laenge, + Übergang, ✕ Übergang, Raster-Info, ⤢. Zeitleiste wertet die Maus selbst aus — `ziehen_scrollen` scrollt dort nicht (Test in einer Scroll-Flaeche mit Finger). `@abbau_still` an allen Event-Overrides, Theme-Farben aus der Palette.
- **Liedgebunden sichtbar:** Zeitleiste („♪ Lied“, Info „liedgebunden: …“), Kachel im Visual Deck/VC-Clip-Launcher (♪ oben rechts, Tooltip), Galerie-Kachel („♪ Lied“).
- **⤢ Grossansicht** (einfach): blendet Ebenen-Stapel und Makros aus, Vorschau und Zeitleiste bekommen den Platz.
- Capability-Manifest (VJ-Zeitleiste), Anleitung `docs/anleitung_ausgabe_einrichten/ANLEITUNG.md` (Schritte 8–11 im Abschnitt VJ-Editor).
- Bilder (offscreen): `berichte/vj9_2026_12_08/` (Editor mit Zeitleiste, Grossansicht; lokal, nicht im Repo).
- Tests `tests/test_vj9_zeitleiste.py` (34): Einrasten je Raster und auf Lied-Takte, Verschieben/Laenge/Teilen/Loeschen/Duplizieren mit ↶/↷ bitgleich, Zieh-Geste = ein Schritt, Teilen ohne Bildsprung, Blende Mitte = Mischung, Wischen in beide Richtungen, Weiss-Blitz-Spitze, Blitz unter Master 0/Schwarz dunkel, Show-Rundreise mit Uebergaengen/Versatz/Lied, alter Clip bitgleich (Datei), Alt-Show laedt, kaputte Werte robust, Lied-Raster aus erzeugter `BpmTimeline` (mit Auftakt), ohne Beatgrid, ohne Analyse 4/4, ✂ Auf Abschnitte ein Schritt, liedgebundene Kachel, Klick waehlt Block fuer den Inspektor (Wert und „+ Beat“ nur am Block), Maus-Ziehen rastet auf den Takt, Finger-Ziehen per `QTest.touchEvent`, Finger-Griff 44 px, Finger in Scroll-Flaeche scrollt nicht, Knoepfe mit Undo zurueck, Lied waehlen/loesen, ⤢, `@abbau_still`, Abbau ohne Warnungen.

**Offen:**
- Keyframes je Block (Feinarbeit) — nicht gebaut.
- ⤢ als eigenes Fenster wie das Laser-Studio (heute nur Grossansicht im selben Fenster).
- Wellenform des Lieds im Lineal; Akzent-Onsets (gehoert zu VJ-10 Auto-Schnitt).
- Inhalt je Block waehlen (die Inhalts-Auswahl der Ebene setzt weiter alle Bloecke), Zoom/Scrollen der Zeitleiste bei langen Clips, Bloecke zwischen Spuren ziehen, Ueberlappung verhindern (heute erlaubt: der spaeter beginnende Block liegt oben).
- Liedgebundener Clip startet noch nicht automatisch lied-synchron (Abspielen folgt weiter dem Tempo-Bus); das Lied-Raster ist Schnitthilfe.
- Xephyr-Klicktest der echten App mit der Zeitleiste.
