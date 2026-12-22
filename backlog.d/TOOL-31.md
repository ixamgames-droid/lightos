ID: TOOL-31
Prioritaet: P3
Status: review
Titel: Werkzeuge ohne Schalter zeigen bei --help Hilfe, statt loszulaufen

**Herkunft:** Werkzeug-Durchsicht vom 22.12.2026. `capture_test123_tempo_guide.py`, `gen_vc_gallery.py`, `render_apc_pages.py` und `render_neue_demo_pages.py` lasen ihre Kommandozeile nicht; `--help` oder ein Tippfehler startete den vollen Lauf und schrieb Bilder ins Repo. Jetzt endet beides vor den Qt-Importen (`tools/_hilfe.py`).

**Erledigt, wenn:** Hilfe und Tippfehler nichts starten (Test) und neue Skripte derselben Art auffallen.
