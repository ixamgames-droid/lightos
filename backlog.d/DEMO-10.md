ID: DEMO-10
Prioritaet: P3
Status: review
Titel: Demo-Shows ohne Cueliste und VC-Cueliste

**Herkunft:** Finger-Probe von Sitzung B (07.12.2026): Fuer die Pruefung von UI-144 (VC-Cueliste, GO) musste erst eine Cueliste angelegt werden — die mitgelieferten Demo-Shows haben keine.

**Erledigt wenn:** mindestens die Haupt-Demo-Show bringt eine kleine Cueliste (3–4 Cues) und eine VC-Cueliste mit; Demo-Show-Pruefung (Selbsttest, Setup-Bau) bleibt gruen.

**Geliefert (2026-12-08):** Die Haupt-Demo `shows/Demo_Show_Full.lshow` (Generator `tools/build_demo_show_full.py`) bringt jetzt die Cueliste „Demo-Ablauf“ mit vier Cues (Einlass, Warm, Farbwechsel, Ende) fuer PARs und Moving Heads auf Executor 1 / Seite 5 „Übersicht/Master“. Farbe und Helligkeit stehen getrennt in jeder Cue: Cue 3 wechselt nur die Farbe, Cue 4 nimmt nur die Helligkeit weg. Auf VC-Bank 4 (Übersicht) steht eine VC-Cueliste (GO / BACK / STOP, 440 × 300 px) mit fester Seite 5 und Executor 1. Die Selbstpruefung des Generators verlangt Cueliste (mindestens 3 Cues), Executor-Bindung und VC-Cueliste und prueft sie mit auf Ueberlappung. Die Show ist ueber den Generator im Sandkasten neu erzeugt (Wegwerf-Daten); gegenueber dem alten Stand unterscheiden sich sonst nur Zufalls-IDs und Seeds. Die Setup-Demos (Showcase Club/Theater) hatten schon Cuelisten und bleiben unveraendert. Test `tests/test_demo10_demo_cueliste.py` (rot mit der alten Show).
