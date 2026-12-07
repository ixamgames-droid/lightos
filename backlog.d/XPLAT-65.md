ID: XPLAT-65
Prioritaet: P2
Status: todo
Titel: Windows-Gate: Text-Test der Bildschirm-Ausgabe, Nur-Skip-Modul als rot, Zeitbomben-Test ohne Abschluss

**Herkunft:** Windows-ARM64-Gate von Sitzung B (07.12.2026).

**Befunde:**
- `test_vj1_bild` Text-Test (Text steht mittig): im Voll-Lauf Schwerpunkt 76,7 statt 78,8; einzeln TypeError (None statt Zahl, vermutlich keine Textpixel) — Schrift-Darstellung unter Windows weicht ab; reproduzierbar rot.
- `test_fm81_video`: ganzes Modul uebersprungen (PyAV fehlt in der venv dort), das Gate wertet Exit 5 (nur uebersprungen) als rot.
- `test_zeitbomben_gate`: im Voll-Lauf Protokoll ohne Abschluss, einzeln gruen.

**Erledigt wenn:** Text-Test robust gegen Schrift-Unterschiede (Toleranz bzw. Pruefung, dass ueberhaupt Textpixel da sind, mit klarer Meldung) und unter Windows gruen; das Gate wertet ein Modul, das nur aus begruendeten Uebersprungen besteht, nicht als rot (oder die Abhaengigkeit ist dokumentiert); Ursache beim Zeitbomben-Test geklaert. Windows-Gate von B/D gruen.
