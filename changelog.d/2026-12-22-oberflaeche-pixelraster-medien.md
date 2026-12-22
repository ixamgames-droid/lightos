### 2026-12-22 — Pixelraster und Medien auf der Matrix ausgebaut (VCB-51, FM-81)

#### Neu
- **Pixelraster:** Schnelles Wischen malt einen lückenlosen Strich. Neuer Knopf **Mischart**: Die Zeichnung kann das Laufende überdecken (wie bisher), addieren, filtern, nur aufhellen, nur abdunkeln oder die Differenz zeigen.
- **Bild/Video auf der Matrix:** Farbkorrektur (Kontrast, Sättigung, Gamma), Abspielart **Ping-Pong** und **Kamerafahrt** über Standbilder (hinein-/herauszoomen, in vier Richtungen fahren, Dauer einstellbar).

#### Geändert
- Kennt LightOS das Format eines Videos nicht, sagt die Meldung das jetzt klar und nennt den Weg zum Umwandeln (Matrix und VJ).

#### Tests
- Rechenkern `fahrt_pruefen` (Cue-Zeit gegen Fahrzeit einer Hubachse, RIG-2), noch ohne Oberfläche.
- `tests/test_vcb51_pixelraster.py`, `tests/test_fm81_medien_erweitert.py`, `tests/test_fm81_video.py`, `tests/test_rig2_cue_fahrcheck*.py`.
