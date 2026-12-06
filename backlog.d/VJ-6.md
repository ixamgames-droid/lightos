ID: VJ-6
Prioritaet: P1
Status: todo
Nach: VJ-5
Titel: Medien-Import vj_media und Video im Takt

**Herkunft:** VJ-Editor-Endkonzept „Visual Deck“ (06.12.2026), vom Projektinhaber angenommen. Reihenfolge laut Entscheidung: Editor und Live-Raster zuerst (VJ-5 bis VJ-8), eigener Ausgabeprozess VJ-12 parallel und Pflicht vor dem ersten echten Einsatz.

**Ziel:** Import mit Hash, Intra-Proxy 720p, Sprite 160×90, Thumbnail; eigener Bildschirm-Leser (Puffer in Bildern, A/B-Slot, Vorladen vor dem Fang); Zeitmodi Echtzeit/Strecken/Neustart je Takt/Halten über `ktx.beat`; fehlende Datei = schwarz + Meldung

**Erledigt wenn:** Tests mit Testvideo im Wegwerf-Ordner: Strecken auf 16 Beats trifft bei 120 und 140 BPM das Ende auf der Eins; Wechsel auf Fang ohne schwarzen Frame (vorgepuffert); ohne PyAV sauberer Banner
