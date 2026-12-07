ID: XPLAT-64
Prioritaet: P2
Status: todo
Titel: DMX-Takt unter Windows: Ausreisser bis 40 ms auch ohne Last (Zeitgeber-Aufloesung)

**Herkunft:** VJ-1-Messung von Sitzung B auf Windows ARM64 (07.12.2026, Messwerte in docs/VJ_AUSGABE_RECHERCHE.md): Der 44-Hz-Takt hat einen Median unter 0,6 ms Verspaetung, aber p99 5–25 ms und max bis 40 ms — auch OHNE Bildschirm-Renderer. Einzelne Takte kommen damit mehr als einen DMX-Frame (22,7 ms) zu spaet. Python lief dort als x64 unter Emulation.

**Ziel:** Ursache klaeren (Schlaf-Aufloesung von Windows, timeBeginPeriod bzw. hochaufloesende Wartezeit, Prioritaet des Ausgabe-Threads, Emulation) und den Ausgabe-Takt unter Windows stabilisieren, ohne Linux zu verschlechtern.

**Erledigt wenn:** Messung auf Windows ARM64 und Windows x64 vorher/nachher mit tools/vj_messung.py (Takt ohne Renderer): p99 deutlich unter einem DMX-Frame; Linux-Werte unveraendert.
