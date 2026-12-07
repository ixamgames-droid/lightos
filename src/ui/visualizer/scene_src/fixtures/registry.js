// VIZ-13 3c: FixtureType-REGISTRY (Design-Dokument Abschnitt (e)) — pro Typ
// ein deklarativer Eintrag mit `build(opts)` (Teil 1, PR #185) und
// `updateDmx(f, dmx)` (Teil 2: Split des ehemaligen updateFixture-Monolithen,
// verhaltens-identisch). Das Design-Feld `dispose` folgt in einer eigenen
// Runde. Neue Typen deklarativ hier eintragen statt Code-Verzweigung.
//
// updateDmx-Vertrag: f = fixtures[fid]-Instanz, dmx = {r,g,b,intensity,pan,
// tilt,heads,color,intNorm,skipBeam} (gebaut in fixtures.js#updateFixture;
// Payload byte-identisch zum dmxBatch des VisualizerService).
import {
  buildMovingHead, buildSpider, buildPar, buildLedBar, buildStrobe,
  buildDimmer, buildOther, buildScanner, buildSmoke, buildHazer, buildLaser, buildParBar, buildMoverBar,
  buildMatrixPanel, buildPixelHead,
  updateSpiderDmx, updateParBarDmx, updateMoverBarDmx, updateMovingHeadDmx, updateGenericDmx,
  updateMatrixPanelDmx, updatePixelHeadDmx,
} from './builders.js';
import { buildMatrixForm, matrixFormAktiv } from './matrix_formen.js';   // VIZ-114
import { buildScreen, updateScreenDmx } from './screen.js';             // VJ-1g

const REGISTRY = {
  moving_head: { build: ()  => buildMovingHead(),                   updateDmx: updateMovingHeadDmx },
  // FM-14: Pixel-Moving-Head — EIN Kopf, dessen Linsenflaeche aus einzeln
  // ansteuerbaren Ring-Segmenten besteht. `nHeads` ist die Zahl der Farb-BAENKE.
  // CDX-55: `pixelBase` sagt, wie viele davon KEIN Pixel sind (Grundfarben-Lage) —
  // aus dem Kanal-Layout abgeleitet, nicht angenommen (buildPixelHead).
  pixel_head:  { build: (o) => buildPixelHead(o.nHeads, o.pixelBase), updateDmx: updatePixelHeadDmx },
  spider:      { build: (o) => buildSpider(o.mirror),               updateDmx: updateSpiderDmx },
  par_bar:     { build: (o) => buildParBar(o.nHeads, o.pixelBar),   updateDmx: updateParBarDmx },   // FM-3 (+FM-8 Pixel-Variante)
  mover_bar:   { build: (o) => buildMoverBar(o.nHeads),             updateDmx: updateMoverBarDmx }, // FM-4
  // FM-13: Pixel-Panel (+ Reihenfolge). VIZ-52: + Montage-Orientierung.
  // VIZ-50a: + hinterlegte Rasterform. VIZ-50b: + Zahl der Weiss-Segmente.
  // CDX-52: + hinterlegte Form der Weiss-Leiste (ohne sie gibt es keine).
  // VIZ-114: mit Bauform/Massen aus dem Profil (`matrixForm`, FM-80) baut
  // matrix_formen.js das Modell (Vorhang, Leiste, Ring, Saeule, Panel in echter
  // Groesse); ohne diese Angabe bleibt es das Bestands-Panel, unveraendert.
  matrix:      { build: (o) => (matrixFormAktiv(o.matrixForm)
                   ? buildMatrixForm(o.nHeads, o.pixelOrder, o.elementRotation, o.elementFlip, o.gridCols, o.gridRows, o.matrixForm)
                   : buildMatrixPanel(o.nHeads, o.pixelOrder, o.elementRotation, o.elementFlip, o.gridCols, o.gridRows, o.nWhites, o.whiteCols, o.whiteRows)),
                 updateDmx: updateMatrixPanelDmx },
  par:         { build: ()  => buildPar(),                          updateDmx: updateGenericDmx },
  led_bar:     { build: ()  => buildLedBar(),                       updateDmx: updateGenericDmx },
  strobe:      { build: ()  => buildStrobe(),                       updateDmx: updateGenericDmx },
  dimmer:      { build: ()  => buildDimmer(),                       updateDmx: updateGenericDmx },
  other:       { build: ()  => buildOther(),                        updateDmx: updateGenericDmx },
  scanner:     { build: ()  => buildScanner(),                      updateDmx: updateMovingHeadDmx }, // FM-1: Spiegel folgt Pan/Tilt
  // smoke/hazer BEWUSST generisch statt No-Op: ihr Indikator-Lamp (f.lamp)
  // und ihr 2D-Icon folgen im Monolith der DMX-Farbe — das bleibt erhalten.
  smoke:       { build: ()  => buildSmoke(),                        updateDmx: updateGenericDmx },
  hazer:       { build: ()  => buildHazer(),                        updateDmx: updateGenericDmx },
  laser:       { build: ()  => buildLaser(),                        updateDmx: updateGenericDmx },
  // VJ-1g: Bildschirm/Beamer — Bildflaeche (DataTexture) mit N x M Bereichen.
  // Ohne diesen Eintrag fiele er still auf den PAR zurueck (Kegel, SpotLight).
  screen:      { build: (o) => buildScreen(o),                      updateDmx: updateScreenDmx },
};

// Unbekannter Typ -> PAR-Fallback (identisch zum alten switch-default).
export function buildFixtureModel(type, opts) {
  const entry = REGISTRY[type] || REGISTRY.par;
  return entry.build(opts || {});
}

// DMX-Dispatch pro Typ (ersetzt die if-Kette des updateFixture-Monolithen).
// Fallback wie beim build: unbekannter Typ -> PAR = generischer Single-Head-
// Pfad — exakt der Zweig, den der Monolith fuer solche Fixtures nahm.
export function updateFixtureDmx(f, dmx) {
  const entry = REGISTRY[f.type] || REGISTRY.par;
  _anwendungen += 1;
  entry.updateDmx(f, dmx);
}

// VIZ-104 Messbarkeit: wie oft wurde ein DMX-Stand VOLL angewandt? Der teure
// Aufruf der Szene (Gobo, Farbe, Optik, Prisma, Pan/Tilt, Zielrechnung) — der
// Strobe-Takt darf ihn nicht ausloesen (tests/test_viz104_strobe_im_3d_scene.py).
let _anwendungen = 0;
export function dmxAnwendungen() { return _anwendungen; }
