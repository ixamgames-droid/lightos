# Clip-Launcher (`VCClipLauncher`)

> Das Visual Deck als Element der Virtuellen Konsole: ein Raster **Bereiche × Plätze** aus der Clip-Bank. Ein Druck startet einen Clip auf dem Bildschirm, genau wie im Visual Deck (Playback → Visual Deck).

## Wozu & was es steuert

Der Clip-Launcher bedient Bildschirme im **Clip-Modus** („2 × 2 Clip“ usw.). Jede **Zeile** ist ein Bereich (B1 … Bn) der gewählten Bildschirme, jede **Spalte** ein belegter Platz der Clip-Bank (Name, kleines Vorschaubild, Art, Platznummer).

- **Normaler Clip:** Druck startet ihn auf dem nächsten **Fang**-Punkt (am Bildschirm eingestellt, Standard: die nächste Eins). Bis dahin zeigt ein gelber **Countdown-Ring** die Rest-Beats, danach hat die Kachel einen grünen Rand.
- **Toggle-Clip:** ein zweiter Druck stoppt ihn (auch auf dem Fang).
- **Gate-Clip:** läuft sofort und **nur, solange du drückst**; Loslassen holt zurück, was vorher lief.
- **◀ ▶** blättern die Seiten der Clip-Bank, **⚡ Jetzt** führt alle wartenden Starts der gewählten Bildschirme sofort aus.

Jeder Druck setzt nur Programmer-Werte am Bildschirm (Kanäle „Clip“/„Overlay“ der Bereiche). **BLACKOUT**, Grand Master und **Bildschirm schwarz** gewinnen deshalb immer. Der Clip macht nichts hell von allein: Master und Bereichs-Dimmer bleiben eigene Regler (siehe unten).

Normale und Toggle-Kacheln starten beim **Loslassen** (Tipp), wie im Visual Deck. **Langes Drücken mit dem Finger** auf eine solche Kachel öffnet das Menü **Bearbeiten** (öffnet den Clip im VJ-Editor) – der Clip startet dabei nicht. Mit der Maus: Rechtsklick. Gate-Kacheln bleiben Halte-Tasten (kein Menü).

Im **Bearbeiten-Modus** startet nichts; Ziehen verschiebt und skaliert das Element. Mit **Touch-Lock** ist es gesperrt (auch kein Menü); im **Kiosk** gibt es ebenfalls kein Menü „Bearbeiten“ – Tippen startet weiter. Im Touch-Modus sind Kacheln und Knöpfe mindestens 44 px groß.

## Einstellungen

Doppelklick im Bearbeiten-Modus öffnet „Clip-Launcher“:

| Feld | Bedeutung |
| --- | --- |
| **Beschriftung** | Titel oben links |
| **Bildschirm** | „Alle Bildschirme“ (gemeinsam) oder ein bestimmter |
| **Bereiche** | z. B. `1, 3`; leer = alle Bereiche |
| **Spur** | Clip oder Overlay (welche Clips der Bank als Kacheln erscheinen) |
| **Plätze je Seite** | Spalten des Rasters (1–12) |
| **eine Zeile je Bereich** | aus: eine einzige Zeile startet in allen gewählten Bereichen gemeinsam |
| **Paletten-Zeile** | an: unter dem Raster eine Zeile **Paletten:** mit je einer Taste pro Bildschirm-Palette (Standard aus) |

**Paletten-Zeile:** Antippen einer Taste ruft die Bildschirm-Palette auf die Bildschirme und Bereiche dieses Launchers ab – Clip und Overlay wechseln auf dem nächsten Fang (**⚡ Jetzt** zieht vor), die übrigen Werte gelten sofort. Nur Programmer-Werte, nie der Master; Farbe zieht den Dimmer nicht mit. Neue oder umbenannte Paletten erscheinen von selbst. Im Bearbeiten-Modus und bei Touch-Sperre wirkt die Zeile nicht.

## VJ-Tasten, Fader, MIDI

Für einzelne Pads (z. B. am APC) gibt es VJ-Aktionen am **Button**: *Clip starten (VJ)* (Platz, Bildschirm, Bereiche, wahlweise *sofort*), *Look starten (VJ)* (Spalte und Seite wie ▶ im Visual Deck), *⚡ Jetzt (VJ)*, *Bildschirm weiß (gehalten, VJ)*, *Stotter (gehalten, VJ)* und *Bildschirm-Palette (VJ)* (eine gespeicherte Bildschirm-Palette auf Bildschirm/Bereiche). MIDI und Tastenkürzel lernt die Taste wie jede andere (Kontextmenü „MIDI lernen“ / „Taste zuweisen“).

**Master aller Bildschirme** als Fader: Modus *Bildschirm-Master (alle Bildschirme)* – keine Gruppe nötig, wirkt auf den Master-Dimmer jedes gepatchten Bildschirms; Farbe und Bereichs-Dimmer bleiben unberührt.

**Master eines einzelnen Bildschirms und Bereichs-Dimmer** als Fader: Modus *Programmer-Attribut*, Reichweite **Gruppe** (eine Gruppe mit dem Bildschirm), Attribut `intensity` für den Master bzw. `intensity#2` für Bereich B2. Ein Bereichs-Dimmer zieht den Master nicht mit.

Visual Deck, Programmer-Reiter „Bildschirm“ und die VJ-Tasten der Konsole teilen sich eine Halte-Liste: hältst du *Weiß* in der Konsole und ein Gate im Visual Deck, kommt nach dem Loslassen – egal in welcher Reihenfolge – genau der Stand von vorher zurück.

## Speichern

Bildschirm, Bereiche, Spur, Plätze, Seite und Zeilen-Art stehen im Layout der Show. Ältere Shows ohne Clip-Launcher laden unverändert.
