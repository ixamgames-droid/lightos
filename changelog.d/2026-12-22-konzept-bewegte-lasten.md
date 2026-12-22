### 2026-12-22 — Konzept für fahrbare Traversen und bewegte Bildschirme (RIG-2, VJ-3)

#### Dokumentation / Tests
- `docs/KONZEPT_BEWEGTE_LASTEN.md`: geltende Regeln mit Quellen, was die Windensteuerung selbst können muss, was LightOS beitragen darf, Verhalten bei Ausfällen, Stufenplan.
- LightOS gibt weiterhin **keine** Werte an Antriebe aus; `tests/test_rig2_keine_ausgabe.py` schlägt an, falls die Umrechnung in DMX-Werte irgendwo eingebunden wird.
