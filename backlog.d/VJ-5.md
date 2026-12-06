ID: VJ-5
Prioritaet: P1
Status: todo
Nach: VJ-1
Titel: Clip-Modell, Clip-Bank und Fang im Renderer

**Herkunft:** VJ-Editor-Endkonzept „Visual Deck“ (06.12.2026), vom Projektinhaber angenommen. Reihenfolge laut Entscheidung: Editor und Live-Raster zuerst (VJ-5 bis VJ-8), eigener Ausgabeprozess VJ-12 parallel und Pflicht vor dem ersten echten Einsatz.

**Ziel:** VjClip (EFX + is_vj_clip) mit Ebenen, Blöcken und Modulatoren; Tabelle vj_clipbank; Kanäle `vj_clip#k`/`vj_overlay#k` angehängt; numpy-Compositor (≤ 3 Ebenen, 4 Mischmodi); Inhaltswechsel auf Fang über `takt.py`; Überblendung in Beats

**Erledigt wenn:** Tests: Show-Rundreise, Cue mit vj_clip=7 schaltet auf der nächsten Eins (manuelle Uhr), Farbe ändert den Dimmer nicht, Blackout schwarz, Platz verschieben zieht Cue-Werte mit; Renderzeit 3 Ebenen 640×360 protokolliert
