ID: VJ-8
Prioritaet: P1
Status: teils
Status-Notiz: Vorlagen-Galerie (16 eingebaut, Filter, Live-Vorschau), Clip-Editor mit Ebenen-Stapel, Inspektor (used_fields) mit „+ Beat“, Stapeln, Remix mit Sperre/zurueck, Speichern in die Clip-Bank, „Meine“ benutzerweit, Kostenanzeige, 4 Makros im Editor geliefert; offen: Makros in der Galerie, Beat-Zeitleiste/Bloecke, Auto-Schnitt, Effekte/Keyframes, Text-Ebene, Undo der Show fuer Clip-Aenderungen
Nach: VJ-7
Titel: Editor: Vorlagen-Galerie, Stapel, „+ Beat“, Remix

**Herkunft:** VJ-Editor-Endkonzept „Visual Deck“ (06.12.2026), vom Projektinhaber angenommen. Reihenfolge laut Entscheidung: Editor und Live-Raster zuerst (VJ-5 bis VJ-8), eigener Ausgabeprozess VJ-12 parallel und Pflicht vor dem ersten echten Einsatz.

**Ziel:** Galerie mit Filtern und Live-Vorschau, Öffnen & anpassen, Stapeln mit …, 4 Makros (Dial-Range), Ebenen-Stapel mit Modulkette, Inspektor mit used_fields und Beat-Chips, Remix mit Sperre und Remix zurück (Undo-Gruppe), Kostenanzeige je Clip, „Meine“ benutzerweit mit Kopie in die Show

**Erledigt wenn:** Tests: Remix ändert keine gesperrte Ebene; Remix zurück stellt den Stand bitgleich her; Vorlage aus „Meine“ in einer zweiten Show nutzbar; Arbeitskopie mit Dirty-Hinweis

**Geliefert (2026-12-07):**
- **Logik Qt-frei:** `src/core/vj/vorlagen.py` — 16 eingebaute Vorlagen (Tunnel, Ringe, Partikel, Verlauf, Spektrum, Matrix, Bild/Video; alle im Beat bewegt), Filter-Arten, Inspektor-Felder je Erzeuger (`felder` = used_fields: Deckkraft, Helligkeit, Tempo, Schritte je Beat, Raster, Video-Tempo; Farben/Medium extra), „+ Beat“ (`beat_setzen`: Form, Rate in Beats, Tiefe), Stapeln (hoechstens 3 Ebenen), Remix (nur Ebenen ohne `gesperrt_remix`; Farbe aendert nur die Palette, nie die Helligkeit), Kostenschaetzung je Clip (ms je Full-HD-Bild aus einer Tabelle, Stufe leicht/mittel/schwer), „Meine“ als JSON je Vorlage unter `app_data_dir()/vj_vorlagen` (Tests: Wegwerf-Ordner). `src/core/vj/editor.py` — `Arbeitskopie` mit Dirty-Stand, eigenem Undo/Redo, Remix als Undo-Gruppe („Remix zurueck“ bitgleich, auch nach weiteren Aenderungen), Speichern als neuer `VjClip` auf waehlbarem Platz oder als neue Fassung des vorhandenen — danach immer `clipbank.melden` (offener Punkt aus VJ-5).
- **4 Makros (Dial-Range)** im Editor unter der Vorschau: Energie (Tempo aller Ebenen 0,5…2), Beat-Tiefe (alle Modulatoren), Deckkraft der obersten Ebene, Helligkeit (alle Ebenen 0,2…1) — ein Regler faehrt mehrere Parameter, Stellung wird aus dem Clip abgelesen, gespeichert als `makros` im Clip (Format laut Endkonzept, aeltere Versionen tragen es als unbekannten Schluessel mit). Kein Makro koppelt Farbe an Helligkeit.
- **Block-Parameter `tempo`** im Ebenen-Compositor (Beat-Faktor); Clips ohne den Schluessel rechnen bitgleich wie vorher.
- **Live-Raster ohne Bildschirm-Ausgabe** baute seinen gemerkten Bank-Stand nur beim Show-Wechsel neu — ein im Editor gespeicherter Clip erschien nicht. `clipbank.melden` zaehlt jetzt `_vj_bank_zaehler`, `LiveSteuerung.bank` baut daran neu.
- **Oberflaeche** `src/ui/vj/editor_view.py`: `VjEditorView` als Reiter **Playback → VJ-Editor** mit Seiten „Vorlagen“ (Filterknoepfe, Kacheln mit Live-Vorschau — je Takt nur 2 Kacheln reihum, nur sichtbar, grosse Vorschau, Öffnen & anpassen, Stapeln mit …, aus „Meine“ loeschen) und „Editor“ (Name, Laenge, ↶/↷, 🎲 Remix, Remix zurück, Platz, Speichern, Als Vorlage merken, „● ungespeichert“; Ebenen-Stapel mit Inhalt, Mischmodus, an/aus, 🔒, ✕; grosse Vorschau mit Takt/Beat und Kosten; Inspektor mit „+ Beat“-Chip, Form/Rate/Tiefe, Palette, Medium). Vorschau ohne DMX und ohne Programmer-Werte. Einstieg: Reiter, ✎ Editor im Visual Deck und im Programmer-Reiter „Bildschirm“, Kachel rechts klicken → „Bearbeiten“ (Maus; am Finger seit VJ-18 langes Druecken auf eine Tipp-Kachel, sonst „✎ Editor“). Theme-Farben aus der Palette, Touch ≥ 44 px, `@abbau_still` an allen Ereignis-Overrides.
- Capability-Manifest (VJ-Editor), Anleitung `docs/anleitung_ausgabe_einrichten/ANLEITUNG.md` („Effekte bauen: VJ-Editor“).
- Bilder (offscreen): `berichte/vj8_2026_12_07/` (Galerie, Editor, Stapel; lokal, nicht im Repo).
- Tests `tests/test_vj8_editor.py` (30): Remix aendert keine gesperrte Ebene, Remix zurueck bitgleich + Undo-Gruppe, Farbe aendert nie die Helligkeit, ≥ 12 Vorlagen alle im Beat, Filter, used_fields, Alt-Clip ohne `tempo` bitgleich, Kosten, Stapeln ≤ 3, „+ Beat“ per Finger-Tipp legt den Modulator an und das Bild aendert sich im Beat (manuelle Uhr), Dirty-Hinweis, Vorschau ohne Programmer-Werte, „Meine“ in einer zweiten Show (Kopie in der Show), gespeicherter Clip in der Bank und im Live-Raster startbar (auch belegter Platz -> nichts gespeichert), Aenderung meldet neuen Bank-Stand, Kachel „Bearbeiten“ oeffnet den Editor, Makros (ein Regler, mehrere Parameter; robust laden; Regler in der Ansicht), Alt-Show-Clip laedt, 44 px, `@abbau_still`, Abbau ohne Warnungen.

**Offen:**
- Makros in der Galerie (bisher nur im Editor), Makro-Ziele frei waehlen (bisher vier feste Makros), Makros live per DMX/VC fahren.
- Beat-Zeitleiste mit ziehbaren Bloecken, Lied-Raster, Auto-Schnitt, Uebergaenge, Effekte (Kaleido/Glitch …) und Keyframes je Block (Modell kennt Bloecke, der Editor bearbeitet nur den ersten Block je Ebene).
- Text-Ebene/Text-Vorlagen (Filter „Text“ zeigt bis dahin einen Hinweis), Medium-Auswahl aus dem Medien-Ordner (bisher Name eintippen), Quelle `build_up`.
- Speichern in die Show ist nicht Teil des App-Undo (nur das Editor-Undo); „Auf Clip-Platz legen“ direkt aus der Galerie, „→ Vorschau-Bus“, ⤢ grosses Fenster.
- Kostenanzeige ist eine Tabellen-Schaetzung, keine Messung auf dem Zielrechner.
- Xephyr-Klicktest der echten App mit dem Editor.
- ~~Am Finger kein Lang-Druck-Menue „Bearbeiten“ auf Kacheln~~ — abgeloest durch VJ-18 (07.12.2026): langes Druecken auf eine Tipp-Kachel oeffnet jetzt das Menue „Bearbeiten“ ohne Start; Gate-Kacheln und Party-Modus ohne Menue.
- Nachbesserung nach Pruefung (2026-12-07): Feld „Helligkeit“ wirkte im Bild nicht (Renderer las den Block-Parameter nie), Grundwert nach „+ Beat“ wirkungslos (Modulator-Obergrenze blieb stehen), „Remix zurueck“ verwarf nach ↶ des Remix spaetere Aenderungen, „Meine“-Vorlagen mit Umlaut-Namen ueberschrieben fremde Dateien — behoben, je ein Test.
