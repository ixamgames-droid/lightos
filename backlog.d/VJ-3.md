ID: VJ-3
Prioritaet: P2
Status: teils
Status-Notiz: Rechenkern Kippwinkel <-> 16-Bit-DMX mit Endlagen-Rand und Umkehr geliefert; Konzept (mit RIG-2) liegt zur Entscheidung vor; offen: Modell, 3D, Ausgabe nur nach Ja
Nach: VJ-2
Titel: Bewegliche Bildschirme: per DMX heben, senken und kippen, im 3D-Visualisierer mitbewegt

**Herkunft:** Wunsch des Projektinhabers vom 02.12.2026: Bildschirme, die man ueber DMX rauf und runter fahren und kippen (tilten) kann, sollen unterstuetzt werden.

**Ziel:**
1. **Recherche mit Beleg:** Wie solche Systeme angesteuert werden (Bildschirm/LED-Panel an DMX-Winden bzw. kinetischen Hubsystemen, Kipp-Halterungen mit eigenem Antrieb). Welche DMX-Kanaele sind ueblich (Position 8/16 Bit, Geschwindigkeit, Freigabe/Enable, Referenzfahrt, Status), welche Steuerungen nehmen DMX entgegen. Herstellerquellen nennen.
2. **Fixture-Modell:** Der Bildschirm aus VJ-1 (eigenes Fixture mit Groesse/Aufloesung) bekommt optionale Bewegungsachsen: Hub (Weg in m, Min/Max), Kippen (Winkel, Min/Max), ggf. Drehen. Die Achsen sind normale DMX-Kanaele im Profil (Position + Geschwindigkeit + Freigabe), damit Programmer, Szenen/Cues, VC und EFX sie wie Pan/Tilt bedienen.
3. **3D-Visualisierer:** Die Bildschirmflaeche faehrt und kippt live mit dem DMX-Wert, mit begrenzter Fahrgeschwindigkeit wie das echte Geraet (nicht springen); Inhalt (VJ-1/VJ-2) bleibt auf der bewegten Flaeche. Fahrbereich als Huelle sichtbar.
4. **Sicherheit:** LightOS sendet nur Zielwerte an eine zugelassene Steuerung; Not-Halt, Endlagen und Lastsicherung liegen in der Steuerung des Geraets, nicht in LightOS. In LightOS: Freigabe-Kanal wie „Laser scharf/unscharf“ (nur bewusst scharf geschaltet bewegt sich etwas), „Alles Weiss“, Matrix-Effekte und Zufalls-Effekte fassen Bewegungsachsen nie an (vgl. LAS-21), BLACKOUT stoppt keine Fahrt ungewollt mitten im Weg — Verhalten bei BLACKOUT/Not-Aus festlegen und dokumentieren. Hinweis: Bewegte Lasten ueber Personen nur nach den Regeln fuer Veranstaltungstechnik (siehe RIG-2), keine Freigabe durch die Software.

**Erledigt, wenn:** ein bewegbarer Bildschirm als Fixture gepatcht werden kann, Hub und Kippen ueber Programmer/Cue/VC gesteuert werden, die 3D-Ansicht der DMX-Position mit begrenzter Geschwindigkeit folgt (Test mit festen Werten), ohne Freigabe keine Bewegungswerte ausgegeben werden (Test), „Alles Weiss“ und Matrix-Effekte die Achsen nicht veraendern (Test), Recherche und Sicherheits-Hinweis in docs/.

**Sicherheitskonzept (22.12.2026):** gemeinsam mit RIG-2 in `docs/KONZEPT_BEWEGTE_LASTEN.md`; Ausgabe an Antriebe erst nach ausdruecklichem Ja. Regeln speziell fuer Kipp-Halterungen sind noch nicht recherchiert.
