ID: DOC-82
Prioritaet: P3
Status: todo
Nach: DOC-81
Titel: Zwei Handaufnahmen zeigen noch den alten Effektnamen „Color Fade“ in der Klappliste

**Herkunft:** Rest aus DOC-81 (06.12.2026). Die Bilder `docs/anleitung_vc_widgets/img/editor_matrix.png` und `docs/anleitung_colorfade_vc/img/01_algorithmus_color_fade.png` sind von Hand aufgenommen und zeigen noch die englische Klappliste von vor FM-85; fuer sie gibt es keine Renderer-Szene.

**Ziel:** Beide Bilder als Szene in `tools/anleitungsbilder.py` anlegen (offscreen, Wegwerf-Daten) und neu rendern, damit sie kuenftig automatisch aktuell bleiben.

**Erledigt wenn:** beide Bilder zeigen „Farbüberblendung“, die Szenen laufen in `test_anleitungsbilder` mit.
