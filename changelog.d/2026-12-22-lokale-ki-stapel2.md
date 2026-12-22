### 2026-12-22 — Rechenkerne aus der lokalen Coding-KI (Stapel 2)

#### Neu / Tests

Alle Qt-frei, noch nicht in der Oberfläche verdrahtet; jeweils von der lokalen Coding-KI erstellt und mit verdeckten Gegentests gegen eine Referenzlösung geprüft.

- **Medien auf der Matrix (FM-81):** Farbkorrektur (`farbkorrektur.py`), Ausschnitt als Pixel-Rechteck (`medien_ausschnitt.py`), Abspielmodus vorwärts/rückwärts/Pingpong/einmal mit Tempo (`medien_abspiel.py`), Kamerafahrt/Zoom über ein Bild (`medien_kamerafahrt.py`).
- **Pixel-Panel (FM-80):** Pixelabstand und Pixelmitten für die maßstabsgetreue 3D-Darstellung (`pixel_geometrie.py`).
- **Pixelraster (VCB-51):** Pinselstrich ohne Lücken beim schnellen Wischen (`zeichen_linie.py`), Mischarten der Zeichen-Ebene (`zeichen_misch.py`).
- **Traversen (RIG-1):** Zerlegung in Normstücke, Stückliste, Abgleich mit der Hersteller-Belastungstabelle, Ampel je Kettenzug. Planungshilfe, keine Statik.
- **Fahrbare Traversen (RIG-2):** Fahrprofil einer Hubachse, Höhe ↔ 16-Bit-DMX, Gleichlauf mehrerer Hubpunkte (`hubprofil.py`, `gleichlauf.py`). Nur Anzeige/Planung.
- **Kipp-Halterung (VJ-3):** Kippwinkel ↔ 16-Bit-DMX mit Sicherheitsrand und Umkehr (`kippachse.py`).
- **VJ:** Akzent-Onsets aus Audio für den Auto-Schnitt (`audio/onsets.py`, VJ-10), Videobild je Beat für gebackene Clips (`vj/beat_bild.py`, VJ-15).
