// VIZ-13 Schritt 3a-4: Entry-Modul - ersetzt den EINEN <script>-Block in
// stage_scene.html. Importiert alle Teilmodule (das loest ihre Top-Level-
// Effekte aus - Scene/Renderer/Kameras/Grid/Lichter werden beim Import
// instanziiert, exakt wie vorher beim sequentiellen Durchlauf des einen
// Skripts), verdrahtet die Spaet-Bindungen fuer zirkulaere Abhaengigkeiten
// (Design-Dokument Abschnitt (a) "Kern-Gotcha"), haengt die globalen
// onclick/oninput-Handler-Namen aus stage_scene.html an `window` (die HTML
// blieb unveraendert - Buttons rufen weiterhin z.B. `setEditTool(...)` als
// globale Funktion auf) und startet den Render-Loop + Bridge-Poll wie im
// Original.
import { scene, renderer, gpuTier, gpuProbeInfo, dynamicResolution, basePixelRatio,
         PIXEL_RATIO_CAP, tierSettings, setDeviceRatio,
         noteCameraMotion } from './scene/renderer.js';
import { applyBrightness } from './scene/lights.js';
import { prepareShadowMap, requestShadowUpdate, shadowUpdateStats } from './scene/shadow_update.js';  // VIZ-69
import { syncUmgebung, umgebungInfo } from './stage/umgebung_merge.js';  // VIZ-72
import { syncSpotPool, noteShadowPass, spotPoolInfo, spotPoolLights, vergeben as spotPoolVergeben,
  lichtUrsprung, SCHATTEN_NEAR,   // VIZ-92
         setSpotPoolUhr } from './scene/spot_pool.js';  // VIZ-72
import { disposeObj } from './scene/grid_floor.js';
import { view, fixtures, stageObjects, settings } from './state.js';

import { camTarget, updateCamera } from './camera/cameras.js';   // FM-64: Vorschau-Kamera
import { setViewMode } from './stage/view_mode.js';
import {
  setCameraPreset, fitAll, fitSelected, setFpsVisible, fpsTick,
  wirePresetsLateBindings, saveNamedCamera, applyNamedCamera, getNamedCameras,
} from './camera/presets.js';

import {
  updateResizeHandles, resizeHandles, getStageJson, loadStageJson,
  clearStageObjects, wireStageObjectsLateBindings,
} from './stage/stage_objects.js';
import { dockHighlight, wireDockingLateBindings, findDockTarget } from './stage/docking.js';

import {
  setEditMode, setEditTool, setTraceShape, onTraceRadius, onTraceSpeed,
  saveTraceSeq, setBrightnessManual, resetBrightnessAuto, updateOutlines,
  applyStageEmissive, wireToolsLateBindings,
  applySelectionPulse, selectionPulseActive,   // VIZ-14 Slice 1c: Identify-Flash
  expireSelectionPulseForTest,                 // VIZ-14 Slice 1c: Test-Seam (Flash beenden)
  holdSelectionPulseForTest,                   // XPLAT-37: Test-Seam (Flash offen halten)
} from './interaction/tools.js';
import {
  wirePointerLateBindings, resolveDockOnGestureEnd,
  pointerState, handlePointerMove,   // A3D-41: Test-Seams fuer den Pan-Pfad
  handlePointerDown, handlePointerUp,  // VIZ-14: Seams fuer den Marquee-Pfad
} from './interaction/pointer.js';
import { attachGizmoToSelection, axisParamUnderPointer } from './interaction/gizmo.js';  // VIZ-13 3b-G
// A3D-41: Test-Seams fuer die NaN-Guards. Ueber echte Pointer-Events sind sie
// nicht erreichbar — der Fehlerfall braucht ein Canvas MIT Pointer-Event und
// OHNE Layout-Groesse, was sich in einem Test nicht per Maus herstellen laesst.
import { setMouseFromCoords, intersectGround, mouse, pickFixture } from './interaction/picking.js';
import { fabDelete, fabRotate, fabPlace, wireTouchLateBindings } from './interaction/touch.js';

import { getBridge, tryChannel, jsAddStageObject, applySettings } from './bridge/bridge.js';
import { addFixture } from './fixtures/fixtures.js';             // FM-64: Vorschau
import { applyDmx } from './bridge/dmx_apply.js';                  // VIZ-71
import { applyScreens, screenBildAktiv, screenInfo } from './bridge/screen_apply.js';   // VJ-1g
import { dmxCacheInfo, resetDmxCache } from './fixtures/dmx_cache.js';           // VIZ-71
import { removeFixture as _removeFixtureForTouch, syncSpotShadowBudget,
         beamFalloffTexture, shadowBudgetInfo } from './fixtures/fixtures.js';  // VIZ-15
import { tickStrobe, strobeInfo, strobeStats, setStrobeUhr, setStrobeMessUhr } from './fixtures/fixtures.js';   // VIZ-104
import { updateLabelZoomVisibility } from './fixtures/labels.js';  // VIZ-14: Fixture-Label Zoom-Gate
import {
  startRenderLoop, requestRender, registerLiveAnimation, renderStats, renderTick,
} from './scene/render_loop.js';
import { roomShellInfo } from './scene/room_shell.js';   // VIZ-14
import { placeGhostInfo, setPlaceableCount } from './interaction/place_ghost.js';  // VIZ-14
import { dropAllowed, pendingDragFid } from './interaction/drag_drop.js';  // VIZ-14 Drag
import { opticsSoftness, applyOptics } from './fixtures/optics.js';   // VIZ-MH-OPTICS
import { prismFacetCount, applyPrism } from './fixtures/prism.js';    // VIZ-PRISMA-3D
import { goboTexture, beamGoboTexture } from './fixtures/gobo_textures.js';   // VIZ-80/VIZ-83 (Test-Seam)
import { goboProjektionInfo } from './scene/gobo_projektion.js';   // VIZ-96 (Test-Seam)
import { beamLengthScale } from './fixtures/builders.js';             // VIZ-15
import { resyncFloorSpot } from './fixtures/builders.js';             // VIZ-100
import { syncMountPoses } from './fixtures/mount_pose.js';            // VIZ-100
import { tickBewegungGlaettung, bewegungGlaettungAktiv, setGlattUhr } from './fixtures/builders.js';   // VIZ-92
import { laserAnimationAktiv, tickLaserAnimation, laserInfo } from './fixtures/laser.js';   // VIZ-79
import { floorPoolScale, poolFalloffTexture } from './fixtures/floor_pool.js';  // VIZ-15
import { ausbrennInfo, ausbrennDaempfung, ausbrennSchutz, patchAusbrennShader } from './fixtures/ausbrennen.js';  // VIZ-91
import { syncStrahlSchatten, strahlOptikInfo, strahlOptikSchalter, patchStrahlOptik } from './fixtures/strahl_optik.js';  // VIZ-15 Schritt 2
import { patchLichtTon } from './fixtures/lichtfarbe.js';          // VIZ-93
import { updateParBarDmx } from './fixtures/builders.js';           // VIZ-93 (Test-Seam)
import { strahlHelligkeit } from './scene/spot_pool.js';           // VIZ-93 (Test-Seam)

// ── Spaet-Bindungen verdrahten (Design-Dokument "Kern-Gotcha") ─────────────
// interaction/tools.js hat wireFixturesLateBindings({updateOutlines}) bereits
// selbst beim eigenen Modul-Load aufgerufen (siehe Ende von
// interaction/tools.js), weil das ohne Zyklus direkt dort verdrahtbar ist -
// hier nur noch die Bindungen, die `bridge` bzw. `removeFixture` betreffen
// (die erst nach dem Import ALLER beteiligten Module verdrahtet werden
// koennen, da ein direkter Import sonst einen echten ES-Modul-Zyklus waere).
wireToolsLateBindings({ getBridge });
wirePointerLateBindings({ getBridge });
wireTouchLateBindings({ getBridge, removeFixture: _removeFixtureForTouch });
wireDockingLateBindings({ getBridge });
wireStageObjectsLateBindings({ getBridge, updateOutlines, dockHighlight });
wirePresetsLateBindings({ getBridge });

// ============================================================================
// Render loop (3c-2: On-Demand — Loop-Mechanik lebt in scene/render_loop.js)
// ============================================================================
// perFrameUpdate laeuft bei JEDEM rAF-Tick, auch wenn NICHT gerendert wird:
// (a) der Selektions-Puls mutiert Emissive/Handle-Skala zeitbasiert (die
//     zugehoerige Live-Animation-Probe unten haelt den Loop solange am
//     Rendern, wie ein Stage-Element selektiert ist),
// (b) attachGizmoToSelection() MUSS vor jedem Render die Gizmo-Transform
//     aktuell halten (folgt dem Auswahl-Schwerpunkt live, auch im Drag),
// (c) fpsTick() misst die Frame-Zeiten (No-Op solange Overlay aus).
function perFrameUpdate() {
  _rafTick += 1;   // VIZ-71: Tick-Zaehler fuer die Frame-Zeit (s. renderFrame)
  // Pulsierende Emissive-Farbe fuer das selektierte Stage-Element (sehr sichtbar)
  if (view.selectedStageId && stageObjects[view.selectedStageId]) {
    const so = stageObjects[view.selectedStageId];
    const t = Date.now() * 0.005;
    const pulse = 0.5 + 0.5 * Math.sin(t);
    applyStageEmissive(so.mesh, pulse * 0.7, pulse * 0.45, 0.0);
    // Resize-Handles pulsen ebenfalls (Skala leicht moduliert)
    const handleScale = 1.0 + 0.15 * Math.sin(t * 1.4);
    for (const h of resizeHandles) {
      h.scale.set(handleScale, handleScale, handleScale);
    }
    if (so._helper) so._helper.update();
  }
  // VIZ-14 (Slice 1c): Identify-Flash der ausgewaehlten Fixtures (zeitbegrenzt,
  // s. tools.js). Reine In-Place-Opacity-Mutation der Auswahl-Ringe — kein
  // requestRender hier (Endlos-Render-Falle, s. render_loop.js): die
  // selectionPulseActive-Live-Probe unten haelt das Gate waehrend des Fensters offen.
  applySelectionPulse();
  // VIZ-14: Fixture-Label Zoom-/Distanz-Gate. O(1)-Early-Out bei unbewegter Kamera
  // (kostet im Idle ~nichts); KEIN requestRender hier — piggybackt den Kamera-Dirty-
  // Pfad (cameras.js#updateCamera dirtyt bereits bei jeder Kamerabewegung).
  updateLabelZoomVisibility(fixtures, view.activeCam, view.mode);
  // VIZ-13 3b-G: Move/Rotate-Gizmo an die aktuelle Auswahl heften (Sichtbarkeit/
  // Position/Skala pro Frame — folgt so live dem Schwerpunkt, auch waehrend des
  // Drags, und haelt konstante Bildschirmgroesse).
  attachGizmoToSelection();
  // VIZ-79: Laser mit Eigenbewegung (dynamische Kanalbereiche, Auto-Programm)
  // zeitgesteuert weiterdrehen — reine Transformation, keine neuen Objekte.
  tickLaserAnimation();
  // VIZ-104: Strobe im Bildtakt an/aus schalten (fixtures/strobe.js) — zaehlt
  // die Bilder und setzt bei einem Wechsel nur Helligkeiten. Fordert sein Bild
  // selbst an, nur bei einem Wechsel — keine Live-Probe.
  tickStrobe();
  // VIZ-92: Pan/Tilt/Gobo-Drehung zwischen zwei DMX-Updates weiterziehen
  // (Kegel, Bodenmuster und Pool-Ziel folgen dem angezeigten Kopf). Fordert
  // sein Bild selbst an (requestRender), nur wenn es weitergerueckt ist —
  // bewusst keine Live-Probe (die rendert jeden rAF-Tick).
  tickBewegungGlaettung();
  // VIZ-100: haengende Haltung an die Andock-Bindung angleichen. EINE Stelle
  // fuer alle Wege, auf denen sich `f.dockedTo` oder das Buehnen-Element
  // aendert (Ziehen, Undo/Redo, Element entfernt, Buehne geladen) — im
  // Ruhezustand ein Vergleich je Geraet, sonst nichts.
  if (syncMountPoses(resyncFloorSpot)) requestRender();
  fpsTick();
}

// Kontinuierliche Animation (Design (e) Punkt 7): solange ein Stage-Element
// selektiert ist, pulsiert seine Emissive -> der Loop muss jeden Frame
// rendern. Nach dem Deselektieren faellt der Loop automatisch in Idle zurueck.
// (Wirkung erst mit dem Dirty-Gate in render_loop.js Schritt 2.)
registerLiveAnimation(() => !!(view.selectedStageId && stageObjects[view.selectedStageId]));
// VIZ-14 (Slice 1c): Identify-Flash haelt den Loop NUR waehrend seines kurzen
// Fensters live (nach Auswahl-Aenderung), danach faellt er in Idle zurueck —
// obwohl die Auswahl (seit 1b persistent) bestehen bleibt. So kein Dauer-rAF.
registerLiveAnimation(selectionPulseActive);
// VIZ-79: nur solange ein bewegter Laser sichtbar leuchtet.
registerLiveAnimation(laserAnimationAktiv);
// VJ-1g: nach jedem Bildschirm-Bild 500 ms wach (Bildfolgen der Vorschau).
registerLiveAnimation(screenBildAktiv);

// VIZ-69: Shadow-Maps nur bei geaenderter Licht-/Objektlage neu zeichnen
// (scene/shadow_update.js). prepareShadowMap() aktualisiert die Weltmatrizen
// bereits selbst — scene.autoUpdate fuer den render() direkt danach aus, sonst
// traversiert three.js die ganze Szene ein zweites Mal. Nur HIER, nicht global:
// fremde render()-Aufrufer (Galerie, Mess-Sonden) behalten das Standardverhalten.
// VIZ-71 (S6): Frame-Zeit fuer die dynamische Aufloesung (Stufe 'Hoch' senkt
// nur ab, wenn die Grafikkarte Frames gegen den Bildschirmtakt verpasst — s.
// scene/dynamic_resolution.js, Review B1). Gemessen wird der Abstand
// zweier Renders in UNMITTELBAR aufeinanderfolgenden rAF-Ticks — also nur bei
// Dauer-Rendern (Kamerafahrt, Animation), wo der rAF-Takt die GPU-Last zeigt.
// Ein Render je DMX-Push (30/s) laege 33 ms auseinander und sagte nur etwas
// ueber den Push-Takt, nicht ueber die Grafikkarte — er zaehlt deshalb nicht.
let _rafTick = 0;
let _letzterRenderTick = -2;
let _letzterRenderT = 0;
function renderFrame() {
  const _t = performance.now();
  if (_letzterRenderTick === _rafTick - 1) {
    dynamicResolution.noteFrameInterval(_t - _letzterRenderT);
  }
  _letzterRenderTick = _rafTick;
  _letzterRenderT = _t;
  // VIZ-72: echte Lichter an die hellsten Strahlen — VOR der Schatten-Signatur,
  // damit ein Besitzerwechsel (neue Lichtlage) die Shadow-Map erneuert.
  syncSpotPool();
  // VIZ-72: im Ansehen-Modus feste Umgebung je Material als ein Koerper.
  syncUmgebung();
  noteShadowPass(prepareShadowMap());
  // VIZ-BEAM-OCCLUSION Teil 3: Koerper je Kegel fuer den Volumen-Schatten —
  // NACH prepareShadowMap (Weltmatrizen aktuell). Auf Niedrig/Hoch ein No-Op.
  syncStrahlSchatten(fixtures, stageObjects);
  scene.autoUpdate = false;
  try {
    renderer.render(scene, view.activeCam);
  } finally {
    scene.autoUpdate = true;
  }
}

startRenderLoop({
  render: renderFrame,
  perFrame: perFrameUpdate,
});

// VCG-02: Momentaufnahme fuer das Bild einer VC-Taste. Der Renderer laeuft
// ohne preserveDrawingBuffer — nach dem Compositing ist der Puffer leer.
// Deshalb hier EIN Frame direkt davor im selben JS-Durchlauf rendern und die
// Pixel per readPixels holen, solange der Puffer garantiert gefuellt ist.
// Bewusst NICHT renderer.domElement.toDataURL: das geht bei Chromium ueber den
// Compositor und lieferte im Test (offscreen) ein leeres, transparentes Bild,
// obwohl readPixels die Szene zeigte. Der Umweg ueber eine 2D-Leinwand
// liefert dieselbe PNG-Data-URL. Aendert nichts an der Szene (keine neue
// Mutationsquelle, also kein requestRender). '' = nicht moeglich.
function momentaufnahme() {
  try {
    renderFrame();
    renderer.setRenderTarget(null);
    const gl = renderer.getContext();
    const w = gl.drawingBufferWidth, h = gl.drawingBufferHeight;
    if (!w || !h) return '';
    const px = new Uint8Array(w * h * 4);
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
    const leinwand = document.createElement('canvas');
    leinwand.width = w;
    leinwand.height = h;
    const ctx = leinwand.getContext('2d');
    const bild = ctx.createImageData(w, h);
    const zeile = w * 4;
    // GL zaehlt Zeilen von unten, die 2D-Leinwand von oben.
    for (let y = 0; y < h; y++) {
      bild.data.set(px.subarray((h - 1 - y) * zeile, (h - y) * zeile), y * zeile);
    }
    ctx.putImageData(bild, 0, 0);
    return leinwand.toDataURL('image/png');
  } catch (e) {
    console.error('VCG-02 Momentaufnahme fehlgeschlagen:', e);
    return '';
  }
}

// Initial Brightness anwenden (Default = dunkel fuer Beam-Wiedergabe)
applyBrightness(settings.brightness);

// ============================================================================
// Globale onclick/oninput-Handler (stage_scene.html-Buttons rufen diese als
// freistehende globale Funktionen auf, z.B. onclick="setEditTool('move_xz')")
// ============================================================================
window.setEditTool = setEditTool;
window.setTraceShape = setTraceShape;
window.onTraceRadius = onTraceRadius;
window.onTraceSpeed = onTraceSpeed;
window.saveTraceSeq = saveTraceSeq;
window.fabRotate = fabRotate;
window.fabDelete = fabDelete;
window.fabPlace = fabPlace;

// ============================================================================
// Qt WebChannel starten (ehem. stage_scene.html:3513 `setTimeout(tryChannel, 200)`)
// ============================================================================
// FM-64 (Teil 2): Mini-Vorschau im Fixture-Editor/-Generator (?vorschau=1).
// Dieselbe Szene, derselbe Bau-Weg (addFixture/applyDmx) — nur ohne Buehne,
// Werkzeugleisten und WebChannel: die Vorschau schiebt Geraet und Licht per
// runJavaScript herein (wie der DMX-Push seit VIZ-71), eine Bridge gibt es
// dort nicht. Die Bedien-Overlays blendet die Klasse `vorschau` am <html>
// aus (stage_scene.html), die Kamera steht fest schraeg von vorn.
const VORSCHAU = new URLSearchParams(window.location.search).get('vorschau') === '1';

function vorschauKamera(hoehe) {
  const h = (typeof hoehe === 'number' && isFinite(hoehe) && hoehe > 0) ? hoehe : 4;
  camTarget.set(0, h * 0.4, 0);
  view.theta = 0.55; view.phi = 1.22; view.radius = Math.max(6, h * 2.4);
  updateCamera();
  requestRender();
}

/** FM-64: das EINE Vorschau-Geraet (neu) bauen. `data` = derselbe Payload wie
 *  `VisualizerBridge._fixture_to_dict`; ein vorhandenes Geraet gleicher fid
 *  ersetzt addFixture selbst. Rueckgabe 1 = gebaut (Zahl, s. VIZ-65). */
function vorschauGeraet(data) {
  addFixture(data);
  vorschauKamera(data && data.y);
  requestRender();
  return fixtures[data.fid] ? 1 : 0;
}

if (VORSCHAU) {
  document.documentElement.classList.add('vorschau');
  applySettings({ showLabels: false });
  vorschauKamera();
} else {
  setTimeout(tryChannel, 200);
}

// VIZ-96 (Test-Seam): GL-Typkonstante eines aktiven Uniforms -> Name.
function typName(gl, typ) {
  for (const k of ['SAMPLER_2D', 'SAMPLER_CUBE', 'SAMPLER_3D', 'SAMPLER_2D_SHADOW',
                   'SAMPLER_2D_ARRAY', 'SAMPLER_2D_ARRAY_SHADOW', 'SAMPLER_CUBE_SHADOW']) {
    if (gl[k] !== undefined && gl[k] === typ) return k;
  }
  return '';
}

// ============================================================================
// Expose for debug (ehem. stage_scene.html:3555-3559 `window.__lightos`)
// ============================================================================
window.__lightos = {
  fixtures, stageObjects, settings,
  // VIZ-14 (Slice 1b): view (u.a. selectedFids) als Test/Debug-Hook — der
  // QWebEngine-Smoke-Test prueft darueber die globale Auswahl -> 3D-Outlines.
  view,
  setViewMode, setEditMode, getStageJson, loadStageJson,
  addStageObject: jsAddStageObject,
  clearStageObjects, updateResizeHandles, resizeHandles: () => resizeHandles,
  setBrightnessManual, resetBrightnessAuto, applyBrightness,
  // VIZ-13 Schritt 3b-K-1: Kamera-Presets + Fit/Fit-Selected + FPS-Overlay
  setCameraPreset, fitAll, fitSelected, setFpsVisible,
  // VIZ-13 Schritt 3b-K-2: benannte Kameras (Speichern/Anwenden/Auflisten)
  saveNamedCamera, applyNamedCamera, getNamedCameras,
  // VIZ-13 Schritt 3c-2: On-Demand-Render-API. requestRender = reiner
  // Flag-Setter (Parity-Kernannahme); renderStats + __renderTick sind die
  // deterministischen Test-Hooks (offscreen drosselt rAF + Post-Load-Signale,
  // s. render_loop.js — Tests treiben die Ticks selbst per runJavaScript).
  requestRender, renderStats, __renderTick: renderTick,
  // VIZ-14 Slice 1c: Test-Seam — Identify-Flash-Fenster deterministisch beenden.
  __expireSelectionPulse: expireSelectionPulseForTest,
  // XPLAT-37: Gegenstueck — Fenster offen halten, bis __expireSelectionPulse es schliesst.
  __holdSelectionPulse: holdSelectionPulseForTest,
  // VIZ-LABELS: Test-Seam — das Label-Zoom/Toggle-Gate deterministisch treiben
  // (offscreen drosselt Post-Load-Signale, daher direkter Aufruf statt push).
  updateLabelZoomVisibility,
  // VIZ-MH-OPTICS: Test-Seam fuer die Optik-Kennlinie. Beide Funktionen sind
  // rein (kein Szenen-Zustand, keine three.js-Abhaengigkeit), deshalb kann der
  // Test sie mit einem GESTELLTEN Fixture-Objekt aufrufen und ZAHLEN
  // zurueckrechnen — statt den JS-Quelltext nach Konstanten zu greppen, wie es
  // die erste Fassung der Optik-Tests noch tat.
  opticsSoftness, applyOptics,
  // VIZ-PRISMA-3D: derselbe Seam-Gedanke. prismFacetCount ist rein (Zahl rein,
  // Zahl raus, inkl. Low-Spec-Deckel), applyPrism laesst sich mit einem
  // gestellten Fixture-Objekt fahren und legt die Kegel wirklich an — der Test
  // zaehlt danach Kinder und prueft die geteilte Geometrie.
  prismFacetCount, applyPrism,
  // VIZ-80: die gecachte Gobo-Textur je Stil — der Szenen-Test prueft damit,
  // dass im Bodenfleck GENAU das Muster des Payloads liegt (Identitaet, kein
  // Pixelvergleich). Reine Leseoperation, legt hoechstens den Cache-Eintrag an.
  __goboTexture: goboTexture,
  __glattUhr: setGlattUhr, bewegungGlaettungAktiv,   // VIZ-92 (Test-Seam)
  // VIZ-83: dasselbe fuer die Teilstrahl-Maske des Kegels ('' = offen/weiss).
  __beamGoboTexture: beamGoboTexture,
  // VIZ-15: rein — drei Grenzen (Grundlaenge, Bodenauftreffpunkt, globale
  // Obergrenze) treffen aufeinander, und welche gewinnt IST die Aussage.
  beamLengthScale,
  // VIZ-79: Laser-Zustand/Pose als Zahlen; optional zu einer festen Zeit t (s).
  laserInfo,
  // VIZ-104: Strobe-Zustand je Geraet, Kosten-Zaehler, Takt von Hand, Test-Uhr.
  strobeInfo, strobeStats, __strobeTick: tickStrobe, __strobeUhr: setStrobeUhr,
  __strobeMessUhr: setStrobeMessUhr,   // VIZ-104 3D-Takt: Bildfolgen mit langen Bildern
  // VIZ-79 (Review H1): derselbe Fixture-Pick wie Klick/Hover/Zug.
  __pickFixture: pickFixture,
  // VIZ-15 Boden-Pools: die Groessen-Rechnung ist rein (Abstand + Zoom-Winkel
  // rein, Skalierung raus), die Textur-Funktion belegt den Grauverlauf —
  // ein 'weiss mit fallendem Alpha' waere im Gruenkanal konstant und der
  // Rand bliebe hart, ohne dass man es dem Code ansieht.
  floorPoolScale, poolFalloffTexture,
  // VIZ-91: Ausbrennschutz — Lasten/Faktoren, reine Kurve, Shader-Patch.
  ausbrennInfo, ausbrennDaempfung, __ausbrennSchutz: ausbrennSchutz,
  __patchAusbrennShader: patchAusbrennShader,
  // VIZ-93: Farbtonerhaltendes Tone-Mapping der Lichtmaterialien + Seams.
  __patchLichtTon: patchLichtTon, __updateParBarDmx: updateParBarDmx,
  __strahlHelligkeit: strahlHelligkeit,
  // VIZ-15 Laengs-Falloff im Kegel: derselbe Gruenkanal-Fallstrick, und
  // zusaetzlich haengt die RICHTUNG an der UV-Orientierung von ConeGeometry
  // (Spitze = v 1) und an CanvasTexture.flipY. Beides gemessen, beides im
  // Test festgenagelt — sonst waere der Kegel still falschherum verlaufen.
  beamFalloffTexture,
  // VIZ-15 Schritt 2 / VIZ-BEAM-OCCLUSION Teil 3: Kegelrand + Volumen-Schatten.
  strahlOptikInfo, __strahlOptikSchalter: strahlOptikSchalter,
  __patchStrahlOptik: patchStrahlOptik,
  // A3D-07: Test-Seam — belegt, dass disposeObj die Light-Shadow-Map freigibt.
  disposeObj,
  // A3D-08 / Klick-Entdock-Guard: Test-Seam fuer die Dock-Entscheidung am
  // Gestik-Ende. Der Commit lag vorher inline in handlePointerUp und war nur ueber
  // echte Pointer-Events erreichbar — pointer.js hatte deshalb null
  // Verhaltensabdeckung, obwohl hier Nutzerdaten (Andockungen) geloescht werden.
  __resolveDockOnGestureEnd: resolveDockOnGestureEnd,
  // VIZ-68 (Review A2): Test-Seam — Andock-Hoehe ueber der Podest-Treppe
  // (Ray-Treffer statt Podestkante) gegen StageElement.top_y_at() pruefen.
  __findDockTarget: findDockTarget,
  // Shadow-Budget (Fix 2026-07-11): Test-Hook fuer die Texture-Unit-Kappung.
  syncSpotShadowBudget,
  // VIZ-69: Shadow-Map-Neubau nur bei Lage-Aenderung — Test-/Benchmark-Seams.
  requestShadowUpdate, shadowUpdateStats,
  // Low-Spec-Erkennung (2026-07-11): 'low' | 'high' — Test-/Debug-Hook,
  // Override per ?gputier=low|high in der Page-URL.
  gpuTier,
  // VIZ-84: warum die Probe so entschied (Renderer-Name, Frame-Zeit, ...).
  gpuProbeInfo: () => Object.assign({}, gpuProbeInfo),
  // VIZ-71: Qualitaetsstufe und Pixeldichte — Test-/Diagnose-Seams.
  tierSettings, pixelRatioCap: PIXEL_RATIO_CAP, basePixelRatio, setDeviceRatio,
  pixelRatio: () => renderer.getPixelRatio(),
  shadowMapType: () => renderer.shadowMap.type,
  shadowBudgetInfo,
  // VIZ-72: Spot-Pool (echte Lichter) und Render-Kennzahlen des letzten Bildes.
  spotPoolInfo, spotPoolLights, __spotPoolVergeben: spotPoolVergeben, __spotPoolUhr: setSpotPoolUhr, umgebungInfo,
  __lichtUrsprung: lichtUrsprung, SCHATTEN_NEAR,   // VIZ-92
  // VIZ-96: Zustand der Gobo-Projektion (Uniform-Werte je Schatten-Licht).
  goboProjektionInfo,
  // VIZ-96: uebersetzter Fragment-Quelltext und belegte Sampler je Programm —
  // nur mit lebendem GL-Kontext (sonst leere Liste). Reine Leseoperation.
  __programmInfo: () => {
    const gl = renderer.getContext();
    if (!gl || gl.isContextLost()) return [];
    return (renderer.info.programs || []).map(p => {
      let sampler = 0;
      const n = gl.getProgramParameter(p.program, gl.ACTIVE_UNIFORMS) || 0;
      for (let i = 0; i < n; i++) {
        const u = gl.getActiveUniform(p.program, i);
        if (u && /^sampler/i.test(typName(gl, u.type))) sampler += u.size;
      }
      // VIZ-15: `ok` = Programm gelinkt (Shader-Fehler sonst nur im Konsolen-Log).
      return { name: p.name, sampler, quelle: gl.getShaderSource(p.fragmentShader) || '',
               ok: gl.getProgramParameter(p.program, gl.LINK_STATUS) === true };
    });
  },
  renderInfo: () => {
    let lichter = 0, spots = 0, schatten = 0;
    scene.traverseVisible(o => {
      if (!o.isLight) return;
      lichter += 1;
      if (o.isSpotLight) { spots += 1; if (o.castShadow) schatten += 1; }
    });
    return { calls: renderer.info.render.calls, dreiecke: renderer.info.render.triangles,
             programme: renderer.info.programs ? renderer.info.programs.length : 0,
             lichter, spots, schatten };
  },
  dynamicResolutionInfo: () => dynamicResolution.info(),
  // Codex #966: neue Bildwiederholrate nach einem Bildschirmwechsel (Python).
  setDisplayHz: (hz) => dynamicResolution.setDisplayHz(hz),
  __noteCameraMotion: noteCameraMotion,
  // A3D-41: Test-Seams fuer die NaN-Guards der Zeiger-Mathematik. `mouse` ist
  // absichtlich das GETEILTE Vector2 selbst (nicht eine Kopie) — der Test muss
  // pruefen koennen, dass ein verworfener Aufruf es unangetastet laesst, und
  // den vergifteten Zustand von damals nachstellen koennen.
  __setMouseFromCoords: setMouseFromCoords,
  __intersectGround: intersectGround,
  __axisParamUnderPointer: axisParamUnderPointer,
  __mouse: mouse,
  // A3D-41: der 2D-Pan mutiert orthoCam.position direkt (kein Kamera-Helfer,
  // s. Kommentar in cameras.js) — nur ueber diese beiden Seams laesst sich der
  // echte Pfad treiben statt nur die Formel nachzurechnen.
  __pointerState: pointerState,
  __handlePointerMove: handlePointerMove,
  // VIZ-14: dieselbe Sorte Seam fuer Down/Up — nur ueber den ECHTEN Zeigerpfad
  // laesst sich ein leer gezogenes Marquee pruefen (der Deselect-Intent
  // entsteht genau dort, nicht in einer nachgerechneten Formel).
  // VIZ-14: Raum-Huelle fuer Test/Diagnose sichtbar machen.
  roomShellInfo,
  placeGhostInfo, setPlaceableCount,
  // VIZ-14 Drag-Haelfte: Test-Seam fuer den Zustand eines laufenden Drags.
  // Der Drag selbst kommt von aussen (Qt) — pruefbar ist er nur ueber die
  // echten dragover/drop-Ereignisse, nicht ueber eine Selbstauskunft.
  dragDropAllowed: dropAllowed, pendingDragFid,
  __handlePointerDown: handlePointerDown,
  __handlePointerUp: handlePointerUp,
  // VIZ-71: Ziel des DMX-Pushs (Python ruft das per runJavaScript; Rueckgabe
  // ist eine ZAHL — Arrays kommen in PySide 6.11 als '' an) und Test-Seam.
  applyDmx, dmxCacheInfo,
  // VJ-1g: Ziel des Bildschirm-Bilds (bildschirm_vorschau.py) und Test-Seam.
  applyScreens, screenInfo,
  // Test-Seam: Szenen-Tests, die eine geteilte Seite zwischen Tests neu
  // aufbauen (XPLAT-33), leeren den DMX-Cache, damit der Vortest nicht
  // nachwirkt — im Betrieb behaelt ein Neubau seinen Stand bewusst (VIZ-71).
  __dmxCacheLeeren: () => { resetDmxCache(); return true; },
  // VCG-02: Bild der aktuellen Ansicht als PNG-Data-URL (VC-Tastenbild).
  momentaufnahme,
  // FM-64 (Teil 2): Mini-Vorschau im Fixture-Editor/-Generator.
  vorschau: VORSCHAU, vorschauGeraet, vorschauKamera,
};

// Init-Flag fuer den Smoke-Test (VIZ-13 3a-4): belegt, dass app.js komplett
// durchgelaufen ist (alle Module importiert, Bridge-Poll gestartet, Render-
// Loop laeuft). Zusaetzlich zum bereits bestehenden window.__lightos-Vertrag
// (der unveraendert bleibt, siehe Design-Dokument Leitprinzip Punkt 3).
window.__lightosAppReady = true;
