ID: VJ-6
Prioritaet: P1
Status: teils
Status-Notiz: Import mit Hash/Proxy/Sprite/Thumbnail, Tabelle vj_media, Bildschirm-Leser mit Vorladen vor dem Fang und A/B-Slot, 4 Zeitmodi, fehlende Datei/ohne PyAV sauber, Medienauswahl im Editor geliefert; offen: Einbau in den Ausgabeprozess (VJ-12 noch nicht auf main), Bilder/GIFs ueber vj_media, Messung unter Windows/4K
Nach: VJ-5
Titel: Medien-Import vj_media und Video im Takt

**Herkunft:** VJ-Editor-Endkonzept „Visual Deck“ (06.12.2026), vom Projektinhaber angenommen. Reihenfolge laut Entscheidung: Editor und Live-Raster zuerst (VJ-5 bis VJ-8), eigener Ausgabeprozess VJ-12 parallel und Pflicht vor dem ersten echten Einsatz.

**Ziel:** Import mit Hash, Intra-Proxy 720p, Sprite 160×90, Thumbnail; eigener Bildschirm-Leser (Puffer in Bildern, A/B-Slot, Vorladen vor dem Fang); Zeitmodi Echtzeit/Strecken/Neustart je Takt/Halten über `ktx.beat`; fehlende Datei = schwarz + Meldung

**Erledigt wenn:** Tests mit Testvideo im Wegwerf-Ordner: Strecken auf 16 Beats trifft bei 120 und 140 BPM das Ende auf der Eins; Wechsel auf Fang ohne schwarzen Frame (vorgepuffert); ohne PyAV sauberer Banner

**Geliefert (2026-12-08):**
- **Import** `src/core/vj/medien.py`: Datei per sha256 nach `app_data_dir()/vj_media/<hash>/` (Umgebungsvariable `LIGHTOS_VJ_MEDIA_DIR`, Tests Wegwerf-Ordner) — gleiche Datei nur einmal; Metadaten (Dauer, B/s, Bilder, Groesse, Codec) als `meta.json`, `thumb.jpg` 160x90, `sprite.jpg` (10 Kacheln 160x90), Proxy `proxy.avi` MJPEG 720p (jedes Bild ein Schluesselbild). `ImportAuftrag` im Hintergrund-Thread mit Fortschritt und Abbruch; abgebrochen/fehlgeschlagen bleibt nichts liegen. Ohne PyAV `ImportFehler(OHNE_AV)`.
- **Show:** Tabelle `vj_media` (Modell `VjMedium`, Hash + Name + Metadaten; `create_all`/Migration legen sie an), Block `vj_media` in der Show-Datei nur wenn Medien da sind — Alt-Shows laden unveraendert. Beim Laden meldet ein Ladehinweis (Statuszeile) Videos, deren Datei auf diesem Rechner fehlt (`medien.fehlende`).
- **Bildschirm-Leser** `src/core/vj/video.py`: ein Decoder-Thread je Video-Ebene, dekodiert direkt in die Bereichsgroesse (fuellend), Puffer 12 Bilder + Kopf 6 Bilder, Render-Takt blockiert nie (sonst das zuletzt gezeigte Bild). A/B-Slot: bei Medienwechsel zeigt der alte Leser weiter, bis der neue sein erstes Bild hat. **Vorladen vor dem Fang:** der Compositor dekodiert Videos eines wartenden Clips schon vor der Eins (gleiche Cache-Schluessel) — kein schwarzes Bild beim Wechsel. Ausgabe bis 720p Hoehe vom Proxy, groesser vom Original; **hoechstens ein 4K-Original je Ausgabe** (Render-Thread), weitere auf dem Proxy mit Hinweis „backen“ (VJ-15). Leser werden beim Plan-/Show-Wechsel und Stoppen des Renderers geschlossen, unbenutzte nach 10 s beendet.
- **Zeitmodi** je Video-Block (`zeitmodus`, `zeit_beats`, `halten_bei`): Echtzeit, Strecken (Laenge auf N Beats, Ende auf der Eins), Neustart je N Beats, Halten — ueber den Beat im Block gerechnet (`video.medienzeit`), Clips ohne `zeitmodus`/ohne `vj:`-Medium laufen bitgleich auf dem alten FM-81-Weg.
- **Fehlende Datei** = schwarz + Meldung im Bereich (`Compositor.meldungen`, jetzt auch auf dem Clip-Weg); **ohne PyAV** Banner in der Medienauswahl, Importieren aus, Video-Ebenen schwarz mit Meldung, Rest unberuehrt.
- **Editor:** `src/ui/vj/medien_dialog.py` — Kacheln mit Thumbnail, Sprite-Vorschau der gewaehlten Kachel, „Importieren …“ mit Fortschritt/Abbrechen, „Übernehmen“ nimmt das Medium in die Show. Inspektor bei Bild/Video: „🎞 Video wählen …“, Zeitmodus, N Beats, Standbild-Stelle; Vorlage „Bild/Video“ startet mit Strecken auf 16 Beats. Touch ≥ 44 px.
- **Messung** Dekodierzeit 1080p/720p-Proxy in `docs/VJ_AUSGABE_RECHERCHE.md` (Linux x64 (A)); Anleitung `docs/anleitung_ausgabe_einrichten/ANLEITUNG.md` Abschnitt „Videos“; Capability-Manifest (`medien`).
- Tests `tests/test_vj6_medien.py` (25): Import mit Hash nur einmal, alle Dateien, Proxy intra mit allen Bildern, Import im Hintergrund mit Fortschritt und Abbruch, Show-Rundreise + Alt-Show ohne Block, Show-Check meldet fehlende Datei, Strecken 16 Beats bei 120 und 140 BPM (Ende auf der Eins), Wechsel auf Fang ohne schwarzen Frame (Gegenprobe ohne Vorladen schwarz), Neustart je Takt, Halten, Bereichsgroesse, 4K-Grenze, fehlende Datei schwarz + Meldung, ohne PyAV (gemockt) Banner/Meldung, Leser in einem Kindprozess mit `LIGHTOS_VJ_MEDIA_DIR`, Abbau ohne haengende Decoder-Threads, Medienauswahl per Finger-Tipp, Inspektor/Zeitmodus.
- **Nachbesserung nach Pruefung (2026-12-08):** Halten bei 100 % zeigt das letzte statt des ersten Bildes; Puffer je Leser nach Speicherbudget (4K-Bereich ~200 MB statt ~520 MB, 1080p unveraendert); 4K-Platz als schwache Referenz und mit Quelle im Leser-Schluessel — nach dem Fang von einem 4K-Clip auf den naechsten wechselt der zweite ohne Luecke vom Proxy aufs Original, statt dauerhaft Proxy zu bleiben; Show-/Plan-Wechsel waehrend der Renderer rechnet laesst keine Leser (und keinen belegten 4K-Platz) mehr liegen; Original-Kopie beim Import in Stuecken (Abbrechen greift auch bei grossen Dateien sofort); kaputte Stelle im Video startet den Leser nicht endlos neu. Tests +8.

**Offen:**
- Einbau in den eigenen Ausgabeprozess (VJ-12 ist noch nicht auf main): der Leser laeuft nachweislich in einem Kindprozess, der den Medien-Ordner ueber `LIGHTOS_VJ_MEDIA_DIR` kennt — die Umgebungsvariable muss VJ-12 beim Start des Prozesses setzen.
- Bilder/GIFs ueber `vj_media` (bisher nur Videos; Bilder weiter ueber den Namen im FM-81-Medien-Ordner), Medien aus der Show entfernen/aufraeumen, Medien mit der Show weitergeben (Paket).
- Echtzeit/Neustart rechnen die Sekunden je Beat aus dem Bildtakt (geschaetzt); Tempo-Spruenge glaetten sich ueber einige Bilder.
- Messung unter Windows (B/D) und mit echter 4K-Quelle; Hardware-Dekodieren (VJ-14); Backen (VJ-15).
- Xephyr-Klicktest der echten App mit Medienauswahl.
- Vorschauen im Editor/Live-Deck: jede Inspektor-Aenderung verwirft den Vorschau-Cache (neuer Leser, kurz schwarz, alter endet erst nach 10 s Leerlauf); die Live-Deck-Kachel eines Video-Clips bleibt schwarz (Einzelbild ohne Vorlauf) — besser `thumb.jpg` zeigen.
