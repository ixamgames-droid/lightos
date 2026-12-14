# Clip launcher (`VCClipLauncher`)

> The Visual Deck as a Virtual Console element: a grid of **areas × slots** from the clip bank. A press starts a clip on the screen, exactly as in the Visual Deck (Playback → Visual Deck).

## What it controls

The clip launcher works with screens in **clip mode** ("2 × 2 Clip" etc.). Each **row** is an area (B1 … Bn) of the chosen screens, each **column** an occupied slot of the clip bank (name, small preview, kind, slot number).

- **Normal clip:** a press starts it on the next **catch** point (set on the screen, default: the next downbeat). Until then a yellow **countdown ring** shows the remaining beats, afterwards the tile has a green border.
- **Toggle clip:** a second press stops it.
- **Gate clip:** runs immediately and **only while pressed**; releasing restores what ran before.
- **◀ ▶** page through the clip bank, **⚡ Now** executes all waiting starts of the chosen screens at once.

Every press only sets programmer values on the screen ("Clip"/"Overlay" channels of the areas). **BLACKOUT**, grand master and **screen black** therefore always win. Master and area dimmers stay separate controls.

Normal and toggle tiles start on **release** (tap), like in the Visual Deck. A **long finger press** on such a tile opens the menu **Bearbeiten** (edit: opens the clip in the VJ editor) without starting the clip; with the mouse, right-click. Gate tiles stay hold buttons (no menu); with touch lock or in kiosk mode there is no menu (tapping still starts clips).

In **edit mode** nothing starts; dragging moves and resizes the element. **Touch lock** blocks it. In touch mode tiles and buttons are at least 44 px.

## Settings

Double-click in edit mode: caption, **screen** (all or one), **areas** (e.g. `1, 3`, empty = all), **track** (clip or overlay), **slots per page** (1–12), **one row per area** (off: one shared row for all chosen areas), **Paletten-Zeile** (palette row, default off).

**Palette row:** below the grid a row **Paletten:** with one button per screen palette. Tapping recalls the palette on this launcher's screens and areas – clip and overlay change on the next snap point (**⚡ Now** pulls it forward), the other values apply immediately. Programmer values only, never the master; colour never pulls the dimmer. New or renamed palettes appear by themselves. In edit mode and with touch lock the row does nothing.

## VJ buttons, faders, MIDI

Button actions: *Start clip (VJ)*, *Start look (VJ)*, *⚡ Now (VJ)*, *Screen white (held, VJ)*, *Stutter (held, VJ)*, *Bildschirm-Palette (VJ)* (screen palette: recalls a stored screen look on screens/areas, never the master). MIDI and keyboard shortcuts are learned like for any other button. Master of all screens: fader mode *Bildschirm-Master (alle Bildschirme)* – no group needed, colour and area dimmers stay untouched. Master of one screen and area dimmer faders: mode *Programmer attribute*, scope **group** (a group containing the screen), attribute `intensity` (master) or `intensity#2` (area B2). Visual Deck, the programmer tab and the console's VJ buttons share one hold list: holding *white* on the console and a gate in the Visual Deck restores exactly the previous state on release, in any order.

## Saving

Screen, areas, track, slots, page, row mode and the palette row are stored in the show layout. Older shows without a clip launcher load unchanged.
