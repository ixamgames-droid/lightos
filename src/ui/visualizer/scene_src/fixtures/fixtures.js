// VIZ-13 Schritt 3a-4: Fixture-Registry + DMX-Apply
// (ehem. stage_scene.html:1013 rebuildFixtureMeshList, 1708-1741 Beam-Helper,
// 1742-2004 addFixture/removeFixture/updateFixture). Reines Verschieben.
// VIZ-13 3c Teil 2: updateFixture ist seither nur noch die dmxBatch-Fassade
// (Signatur unveraendert, siehe bridge.js + test_viz12_bridge_batch.py) und
// dispatcht per registry.js#updateFixtureDmx auf die pro-Typ-Handler in
// builders.js — belegt durch tests/test_viz13c_updatedmx_registry.py.
import * as THREE from '../three/three.js';
import { scene, renderer, isLowSpec, tierSettings } from '../scene/renderer.js';
import { disposeObj } from '../scene/grid_floor.js';
// VIZ-13 3c Teil 2: build UND DMX-Update dispatchen ueber die FixtureType-
// Registry; die pro-Typ-Handler leben bei ihren Buildern (builders.js), wo
// auch tintTopDownIcon konsumiert wird — nicht mehr hier.
import { buildFixtureModel, updateFixtureDmx, dmxAnwendungen } from './registry.js';
import { ohneZielrechnung } from './builders.js';   // VIZ-98
import { buildTopDownIcon } from './topdown_icons.js';
import { screenNachBau } from '../bridge/screen_apply.js';   // VJ-1g
import { applyPoolFalloff } from './floor_pool.js';   // VIZ-15
import { applyBeamGoboBase, neueKantenEbenen, neueKegelEbenen, entferneGoboUnterScheibe } from './gobo_textures.js';   // VIZ-83, VIZ-102
import { fixtures, topDownIcons, settings, view } from '../state.js';
import { deg2rad } from '../scene/renderer.js';
// VIZ-13 3c-2: On-Demand-Rendering — jede DMX-/Bestands-Aenderung an
// Fixtures muss einen Frame anfordern (render_loop.js ist import-frei,
// kein Zyklus-Risiko).
import { requestRender } from '../scene/render_loop.js';
import { makeFixtureLabel, disposeFixtureLabel } from './labels.js';  // VIZ-14
import { updateEmptyState } from '../empty_state.js';
import { cachedDmx } from './dmx_cache.js';   // VIZ-71
import { syncMountPose } from './mount_pose.js';   // VIZ-100
import { profilKegel } from './optics.js';   // FM-64
// VIZ-72: echte Lichter nur noch aus dem Spot-Pool (scene/spot_pool.js).
import { initSpotPool, resizeSpotPool, vergissSpotPoolGeraet } from '../scene/spot_pool.js';
import { goboProjektionInfo } from '../scene/gobo_projektion.js';   // VIZ-96
import { vergissLaserAnimation } from './laser.js';   // VIZ-110
import {
  FPS_VORGABE, strobeBilder, strobeModus, taktFaktor, taktMessen, taktZustand,
} from './strobe.js';   // VIZ-104
import { hellMerken, hellSchnell, hellSetzen } from './strobe_hell.js';   // VIZ-104
import { kegelDaempfen, fleckDaempfen, ausbrennMelden, ausbrennAbmelden } from './ausbrennen.js';   // VIZ-91
import { lichtfarbe, lichtMaterialienMarkieren } from './lichtfarbe.js';   // VIZ-93
import { strahlOptikEinstellen } from './strahl_optik.js';   // VIZ-15 Schritt 2

initSpotPool(fixtures);
// VIZ-15 Schritt 2 / VIZ-BEAM-OCCLUSION Teil 3: Stufe einmal vor dem ersten
// Kompilieren festlegen (strahl_optik.js; Niedrig = Kegel-Shader unveraendert).
strahlOptikEinstellen(tierSettings);

// fixtureMeshes: Raycast-Cache, kein geteilter Modul-State laut Design-
// Dokument "Kern-Gotcha" (ehem. stage_scene.html:1026).
export const fixtureMeshes = []; // for raycasting

// ── Shadow-Budget ────────────────────────────────────────────────────────────
// Jede schattenwerfende SpotLight belegt im Fragment-Shader JEDES beleuchteten
// Materials eine Texture-Unit (Shadow-Map). GPUs wie die Adreno in Davids
// Surface haben nur MAX_TEXTURE_IMAGE_UNITS=16 — bei grossen Rigs (48 Fixtures
// im Demo-Rig) kompilierte deshalb KEIN Lit-Shader mehr ("FRAGMENT shader
// texture image units count exceeds MAX_TEXTURE_IMAGE_UNITS(16)") und die
// gesamte Buehne blieb unsichtbar (nur MeshBasic-Beams zeichneten noch).
// Daher: nur die ersten N Spots werfen Schatten, der Rest leuchtet ohne.
// Reserve deckt Material-/Sonstige-Texturen (Boden-Canvas, Label-Sprites) ab.
const SHADOW_TEXTURE_RESERVE = 6;
// VIZ-96: die Gobo-Projektion belegt in jedem beleuchteten Material EINEN
// weiteren Sampler (den Motiv-Atlas, scene/gobo_projektion.js) — er wird von
// den Units abgezogen, bevor Shadow-Maps verteilt werden. Auf einer
// 16-Unit-GPU bleiben auf der Stufe Maximal damit 9 statt 10 Schatten-Lichter;
// Hoch (Dach 8) und Niedrig (keine Projektion) aendern sich nicht.
function texturReserve() {
  return SHADOW_TEXTURE_RESERVE + goboProjektionInfo().slots;
}

// ⚠️ VIZ-PERF (2026-08-03): Texture-Units sind NICHT die einzige Grenze.
//
// Auf einer GPU mit vielen Units (Intel UHD 630, maxTextures=32) ergibt die
// Rechnung oben ein Budget von 26 — und genau dort **stuerzt der Grafiktreiber
// ab**, sobald die Szene mehr als einen Frame zeichnet. Nicht Kontextverlust,
// sondern ein UEBERSETZUNGS-Fehler des Shaders:
//
//     Failed to compile fragment shader:
//     SIMD8 FS compile failed: no register to spill
//
// Jede Shadow-Map kostet den Fragment-Shader nicht nur eine Texture-Unit,
// sondern auch Register (Matrizen, Bias, Radius je Licht). Ab einer gewissen
// Zahl findet der Intel-Compiler nichts mehr zum Auslagern und bricht ab; der
// Prozess endet mit SIGSEGV.
//
// Gemessen mit `tools/viz_render_benchmark.py` bzw. der Diagnose-Sonde, jeweils
// leuchtende Moving Heads im rAF-Betrieb (20 s):
//
//     20 Fixtures / 20 Schatten   laeuft (438 Frames)
//     22 Fixtures / 22 Schatten   laeuft (305 Frames)
//     24 Fixtures / 24 Schatten   laeuft (148 Frames)
//     26 Fixtures / 26 Schatten   ABSTURZ      <- Budget ausgeschoepft
//     32 Fixtures / 26 Schatten   ABSTURZ
//     32 Fixtures / 22 Schatten   laeuft       (Reserve testweise auf 10)
//     32 Fixtures / 18 Schatten   laeuft (386 Frames, Reserve auf 14)
//
// Ausgeschlossen wurde dabei einzeln: die Kegel (abgeschaltet -> stuerzt
// weiter ab), die SpotLight-Sichtbarkeit (dito), `gl.finish()` und die
// Rundenzahl der Messschleife. Es bleibt die Zahl der SHADOW-MAPS.
//
// ★★ WARUM DIE RESERVE OBEN DAS NICHT ABFANGEN KONNTE — sie zielt auf die
// falsche Grenze. Gemessen auf diesem Rig: MAX_TEXTURE_IMAGE_UNITS = 32, und
// bei 26 Shadow-Maps sind 26 davon belegt, also 6 frei. Die Units waren nie
// knapp. Was reisst, ist der Registerdruck: `PCFSoftShadowMap` macht **16
// `texture2DCompare`-Aufrufe je Schatten**, und `#pragma unroll_loop_start`
// rollt die Lichtschleife aus — bei 26 Schatten stehen also rund **416
// Textur-Zugriffe inline** im Fragment-Shader, dazu 32-48 ausgerollte
// BRDF-Bloecke. Die 6er-Reserve deckt ausserdem Texturen ab, die im selben
// Shader gar nicht vorkommen: kein beleuchtetes Material der Szene traegt eine
// Map (Boden, Buehnenobjekte, Raumhuelle sind alle map-los), Label-Sprites und
// Bodenflecken sind eigene Programme.
//
// ★★★ UND DER GRUND, WARUM ES SO LANGE UNBEMERKT BLIEB: der Fehler ist fuer
// die Anwendung UNSICHTBAR. `gl.getProgramParameter(prog, LINK_STATUS)` liefert
// weiterhin `true`, `getProgramInfoLog()` ist leer, three.js wirft nichts und
// warnt nichts — nur Mesa schreibt auf stderr. Anders als beim Adreno-Fall von
// 2026-07-11, wo das Linken echt fehlschlug und die Meldung im Log stand.
// **Wer hier eine Selbstauskunft der WebGL-API abfragt, bekommt "alles gut".**
//
// Vor dem Absturz degradiert es ausserdem schon sichtbar: 24 Schatten
// uebersetzen in 193 ms, bei **25 kostet der erste gezeichnete Frame 17,3 s**
// (zweimal gemessen), bei 26 stirbt der Prozess. Ein Nutzer haette bei 25
// Geraeten eine sekundenlange Blockade gesehen, ohne dass irgendwo ein Fehler
// auftaucht.
//
// Deshalb zusaetzlich ein ABSOLUTES Dach. Es war zuerst 16 (seit VIZ-69: 8, s. unten) — der Wert, den
// Davids Surface ohnehin als `maxTextures` meldet: damit verhaelt sich die
// Szene auf beiden Geraeten gleich, statt auf der staerkeren GPU in einen
// Fehler zu laufen, den die schwaechere nie sieht. Der Abstand zur gemessenen
// Kippgrenze (24 gut / 26 kaputt) ist Absicht — sie wurde auf EINER GPU
// ermittelt, und ein Dach, das erst kurz vor dem Abgrund greift, ist keins.
//
// Grosse Rigs verlieren dadurch Schlagschatten jenseits des N. Geraets. Das
// ist der Preis; die Alternative war ein Absturz. Wer das Dach anhebt, misst
// vorher mit dem Benchmark nach — und zwar auf beiden Geraeten.
//
// VIZ-69 (2026-10-04): Dach von 16 auf 8. Der Schatten-Durchlauf war in der
// Messung der groesste Einzelposten (rund 30 % eines Frames, s. Docstring von
// tools/viz_render_benchmark.py), und er waechst linear mit der Zahl der
// Schatten-Spots: jeder zeichnet die ganze Szene noch einmal aus seiner Sicht,
// und jeder kostet im Lit-Shader 16 PCF-Abtastungen pro Pixel. Acht
// schattenwerfende Lichter reichen fuer den Raumeindruck; die uebrigen leuchten
// voll, nur ohne Schlagschatten.
const SHADOW_SPOT_HARD_CAP = 8;
// VIZ-71: die Qualitaetsstufe 'Maximal' (nur von Hand waehlbar) hebt das Dach
// auf den Wert vor VIZ-69 — 16, mit Abstand unter der gemessenen Kippgrenze
// (24 gut / 26 Absturz). Hoeher geht es auf keiner Stufe; die Reserve
// darunter gilt weiter (auf einer 16-Unit-GPU bleiben es 10).
const SHADOW_SPOT_HARD_CAP_MAX = 16;
let _shadowSpotBudget = null;

function schattenDach() {
  // Dach der Stufe aus scene/quality_tiers.js, nie ueber das Maximal-Dach.
  return Math.min(SHADOW_SPOT_HARD_CAP_MAX,
                  (tierSettings && tierSettings.shadowCap) || SHADOW_SPOT_HARD_CAP);
}

function shadowSpotBudget() {
  if (_shadowSpotBudget === null) {
    const maxTex = (renderer && renderer.capabilities
      && renderer.capabilities.maxTextures) || 16;
    _shadowSpotBudget = Math.min(
      schattenDach(),   // SHADOW_SPOT_HARD_CAP je Stufe
      Math.max(2, maxTex - texturReserve()));
  }
  return _shadowSpotBudget;
}

/** Nur fuer Tests: die beiden Grenzen und das Ergebnis sichtbar machen. */
export function shadowBudgetInfo() {
  const maxTex = (renderer && renderer.capabilities
    && renderer.capabilities.maxTextures) || 16;
  return {
    maxTextures: maxTex,
    reserve: texturReserve(),
    goboSlots: goboProjektionInfo().slots,
    hardCap: schattenDach(),
    budget: shadowSpotBudget(),
  };
}

// Idempotent. VIZ-72: Schatten werfen nur noch die Lichter des Spot-Pools
// (scene/spot_pool.js) — die ersten min(Budget, Poolgroesse) davon. Der Pool
// waechst mit der Zahl der Strahl-Geraete bis zum Dach der Stufe
// (quality_tiers.js `realLights`); die Geraete-Spots selbst sind nur noch
// Parameter-Traeger ausserhalb der Szene und werfen nie Schatten.
// ⚠️ VIZ-69: NUR beim Patchen (addFixture/removeFixture) rufen, nie pro Frame
// oder pro DMX-Wert — Lichter- und Schattenzahl gehoeren zum
// Programmschluessel, jede Aenderung kostet eine Neukompilierung aller
// Lit-Shader (Sekunden, nicht Millisekunden).
export function syncSpotShadowBudget() {
  const budget = shadowSpotBudget();
  let strahlen = 0;
  for (const fid in fixtures) {
    const spot = fixtures[fid] && fixtures[fid].spot;
    if (!spot) continue;
    strahlen += 1;
    spot.castShadow = false;
  }
  if (resizeSpotPool(strahlen, budget)) requestRender();
}

export function rebuildFixtureMeshList() {
  fixtureMeshes.length = 0;
  for (const fid in fixtures) {
    const f = fixtures[fid];
    f.group.traverse(o => {
      if (o.isMesh) {
        o.userData.fid = Number(fid);
        fixtureMeshes.push(o);
      }
    });
  }
}

// ── Beam helpers ─────────────────────────────────────────────────────────────

// VIZ-15 (Phase 5, Optik): LAENGS-FALLOFF im Lichtkegel.
//
// Der Kegel war bis hierhin ein `MeshBasicMaterial` mit ueber die ganze Laenge
// GLEICHER Deckkraft — er endete deshalb an seiner Spitze mit einer sichtbaren
// Kante, statt wie echtes Licht im Dunst auszulaufen. Dieselbe Loesung wie beim
// Bodenfleck (floor_pool.js): EINE gemeinsame Textur als `alphaMap`, einmal
// gezeichnet, kein Aufwand je Geraet und keiner je Frame — und ohne eine Zeile
// GLSL, also ohne einen neuen `THREE.`-Namen (das three-Shim-Gate
// tests/test_viz_three_shim_complete.py bleibt unberuehrt).
//
// ⚠️ DIESELBE FALLE WIE BEIM BODENFLECK: `alphaMap` liest in three.js den
// **GRUENKANAL**, nicht den Alphakanal. Ein Verlauf „weiss mit fallendem Alpha"
// ergaebe einen konstanten Gruenwert und damit gar keinen Verlauf. Gezeichnet
// wird deshalb ein GRAUVERLAUF bei voller Deckkraft.
//
// ⚠️ UND DIE ORIENTIERUNG IST GEMESSEN, NICHT GERATEN (2026-08-05): bei
// `ConeGeometry` liegt die SPITZE bei +y und traegt **v = 1**, die weite Basis
// bei -y traegt **v = 0**. `createBeamCone` schiebt den Kegel um `-length/2`,
// die Spitze sitzt damit AM GERAET und die Basis am fernen Ende. Zusammen mit
// `CanvasTexture.flipY = true` (Default, ebenfalls nachgemessen) heisst das:
// **Canvas-Oberkante = Spitze = am Geraet**. Oben also voll, unten ausgeduennt.
// `tests/test_viz15_beam_falloff_scene.py` nagelt genau diese Beziehung fest —
// dreht three.js die UVs einmal um, faellt der Verlauf sonst still herum, und
// der Kegel waere am Geraet blass und am Ende hell.
let _beamFalloff = null;

/** Die gemeinsame Laengs-Falloff-Textur des Lichtkegels (Grauverlauf, s. o.). */
export function beamFalloffTexture() {
  if (_beamFalloff) return _beamFalloff;
  try {
    const B = 4, H = 128;          // nur die Hoehe traegt Information (v-Achse)
    const cv = document.createElement('canvas');
    cv.width = B; cv.height = H;
    const ctx = cv.getContext('2d');
    const g = ctx.createLinearGradient(0, 0, 0, H);   // 0 = oben = Spitze
    // Am Austritt voll und ein Stueck flach halten — genau wie beim Bodenfleck
    // sieht ein von der ersten Zeile an fallender Verlauf nach Farbverlauf aus
    // und nicht nach Licht. Das ferne Ende laeuft BEWUSST NICHT auf null:
    // trifft der Strahl den Boden, ist genau dort der Auftreffpunkt, und ein
    // dort unsichtbarer Kegel haette keinen Bodenkontakt mehr.
    g.addColorStop(0.00, '#ffffff');
    g.addColorStop(0.30, '#f2f2f2');
    g.addColorStop(0.65, '#a8a8a8');
    g.addColorStop(1.00, '#3c3c3c');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, B, H);
    _beamFalloff = new THREE.CanvasTexture(cv);
  } catch (e) {
    _beamFalloff = null;   // ohne Canvas (Testumgebung) bleibt der Kegel flach
  }
  return _beamFalloff;
}

/** Laengs-Falloff auf einen frisch gebauten Kegel legen.
 *
 *  Prisma-Faecher teilen sich Geometrie UND Material des Hauptstrahls
 *  (prism.js) — sie erben den Verlauf damit von selbst, ohne eigenen Aufruf.
 */
export function applyBeamFalloff(cone) {
  if (!cone || !cone.material) return;
  const tex = beamFalloffTexture();
  if (!tex) return;
  cone.material.alphaMap = tex;
  cone.material.needsUpdate = true;
}

export function createBeamCone(color, intensity, angle, length) {
  const radius = Math.tan(angle) * length;
  // Low-Spec: 48 additive Doppelseiten-Kegel sind Fill-Rate-Fresser — halbe
  // Segmentzahl ist optisch kaum unterscheidbar, halbiert aber die Kegel-Tris.
  const geo = new THREE.ConeGeometry(radius, length, isLowSpec ? 12 : 24, 1, true);
  const mat = new THREE.MeshBasicMaterial({
    color: color,
    transparent: true,
    // Ein Fixture mit Dimmer = 0 darf auch beim allerersten Build keinen
    // Restkegel hinterlassen. Bei großen Rigs überlagerten sich die zuvor
    // erzwungenen 2 % zu einem scheinbaren Flackern, bis der erste DMX-Batch
    // die Materialien nachträglich korrigierte.
    opacity: Math.max(0.0, intensity * settings.beamOpacity),
    side: THREE.DoubleSide,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    // VIZ-102: fuenf Clipping-Ebenen ab dem Bau (Grundstellung: schneiden
    // nichts) — der Kegel wird im Schattenraum unter einer getroffenen
    // Oberseite nicht gezeichnet (gobo_textures.js#kegelSchnittAbgleichen).
    clippingPlanes: neueKegelEbenen(), clipIntersection: true,
  });
  kegelDaempfen(mat);              // VIZ-91: gemeinsamer Ausbrenn-Faktor (ausbrennen.js)
  const cone = new THREE.Mesh(geo, mat);
  applyBeamFalloff(cone);          // VIZ-15: Laengs-Falloff (s. o.)
  // VIZ-83: offene Gobo-Maske (weiss) ab dem Bau — ein Gobo tauscht spaeter
  // nur die Textur, ohne Shader-Neubau (gobo_textures.js, Modulkopf).
  applyBeamGoboBase(cone);
  cone.position.y = -length / 2;
  cone.visible = settings.showCones;
  // Aus Fit/Fit-Auswahl-Bounds ausschliessen: der Kegel ist bis zu 8 m lang und
  // wuerde die Bounding-Box sonst dominieren -> Fit zoomt viel zu weit raus
  // (camera/presets.js#_boundsFromMeshes ueberspringt Meshes mit diesem Flag).
  cone.userData.excludeFromFit = true;
  return cone;
}

export function createFloorSpot(color, intensity, radius) {
  const geo = new THREE.CircleGeometry(radius, 32);
  const mat = new THREE.MeshBasicMaterial({
    color: color,
    transparent: true,
    opacity: Math.max(0.0, intensity * 0.55),
    side: THREE.DoubleSide,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    // VIZ-102: vier Clipping-Ebenen ab dem Bau (Grundstellung: schneiden
    // nichts) — der Fleck wird an der Kante der getroffenen Oberseite
    // beschnitten, ohne dass sich das Programm je aendert.
    clippingPlanes: neueKantenEbenen(),
  });
  fleckDaempfen(mat);              // VIZ-91: gemeinsamer Ausbrenn-Faktor (ausbrennen.js)
  const disc = new THREE.Mesh(geo, mat);
  disc.rotation.x = -Math.PI / 2;
  disc.position.y = 0.01;
  disc.visible = settings.showFloorSpots;
  // VIZ-15: weicher Rand statt harter Scheibenkante. Eine gemeinsame Textur
  // fuer alle Fixtures — kostet einmal, nicht pro Geraet (s. floor_pool.js,
  // dort auch die alphaMap-Gruenkanal-Falle).
  applyPoolFalloff(disc);
  return disc;
}

export function addFixture(data) {
  const fid = data.fid;
  if (fixtures[fid]) removeFixture(fid);
  // 'model' ist das Render-Modell (von Python bestimmt, z.B. 'spider' fuer
  // Doppel-Bar-Geraete); faellt auf den fixture_type zurueck.
  const rtype = data.model || data.type || 'par';
  // FM-8: echte PIXEL-Bars (fixture_type 'led_bar' mit vielen Farb-Banks) als
  // schlanke Bar mit N Einzelsegmenten rendern statt als N PAR-Dosen. Schwelle
  // >=6: 4er-Bars ("vier einzelne PAR-Lichter", PARBAR4/Dotz TPar) behalten
  // bewusst den PAR-Dosen-Look; 6/8/12+-Segment-Bars sind Pixel-Bars.
  const pixelBar = data.type === 'led_bar' && (data.nHeads || 0) >= 6;
  // ★ VIZ-51: `pixelOrder` MUSS mit. Die Registry ruft
  // `buildMatrixPanel(o.nHeads, o.pixelOrder)` — dieses Objekt hier trug das
  // Feld aber nicht, also kam beim 3D-Panel immer `undefined` an und der
  // Renderer nahm „DMX-Index == Rasterposition" an. Das 2D-Icon bekam es
  // gleichzeitig sehr wohl (`buildTopDownIcon(..., data.pixelOrder)`):
  // **dasselbe Geraet stand in den beiden Ansichten unterschiedlich da**, und
  // bei einem Panel im Werkszustand (Schlangenlinien) lief eine horizontale
  // Figur im 3D im Zickzack. Eine Zeile, ein fehlendes Feld — und der ganze
  // FM-13-Fix erreichte die 3D-Seite nie.
  // ★ VIZ-52: `elementRotation`/`elementFlip` sagen, WIE das Panel haengt —
  // unabhaengig davon, wie es nummeriert. Ohne die zwei Felder erreichte die
  // Montage-Orientierung den Renderer nie (die JS-Helfer `placeElement`/
  // `rotateCell` hatten gar keinen Aufrufer), und ein gedreht montiertes Panel
  // sah aus wie ein normal montiertes.
  // ★ VIZ-50a: `gridRows`/`gridCols` sind die HINTERLEGTE physische Rasterform
  // aus dem Fixture-Modus. Ohne sie musste `buildMatrixPanel` die Form aus der
  // Pixelzahl raten (near-square) — Robins 4x12-Balken stand als 7x7-Quadrat da.
  // Fehlt das Feld (Alt-Payload, Geraet ohne Angabe), bleibt der Ratepfad.
  // ★ VIZ-50b: `nWhites` ist die Zahl der EIGENEN Weiss-Segmente (Robins
  // ZQ06121: acht, quer ueber die Panelmitte). 0 heisst „dieses Geraet hat
  // keine" — dann entsteht kein Band, und das Panel sieht aus wie bisher.
  // ★ CDX-55: `pixelBase` MUSS mit — es ist die aus dem Profil abgeleitete
  // Antwort auf „ist Bank 0 die Grundfarben-Lage oder schon Pixel 0?". Fehlt
  // das Feld hier, faellt der Renderer auf 0 zurueck und ein Spiider zeigte
  // seine Grundfarbe ein zweites Mal als Ring-Segment (genau die Klasse Fehler,
  // an der VIZ-51 mit `pixelOrder` schon einmal gescheitert ist).
  // ★ CDX-52: `whiteRows`/`whiteCols` ist die hinterlegte FORM dieser Leiste.
  // Sie entscheidet auf der Python-Seite auch darueber, OB es eine gibt — die
  // Zahl der Weiss-Kanaele tat das frueher und konnte es nie.
  const model = buildFixtureModel(rtype, { mirror: data.mirror, nHeads: data.nHeads,
                                           pixelBase: data.pixelBase,
                                           pixelBar, pixelOrder: data.pixelOrder,
                                           elementRotation: data.elementRotation,
                                           elementFlip: data.elementFlip,
                                           gridRows: data.gridRows,
                                           gridCols: data.gridCols,
                                           nWhites: data.nWhites,
                                           whiteRows: data.whiteRows,
                                           whiteCols: data.whiteCols,
                                           // VIZ-114: Bauform + Masse aus dem Profil
                                           matrixForm: data.matrixForm || null,
                                           // VJ-1g: Masse/Raster des Bildschirms
                                           screen: data.screen || null });
  const root = new THREE.Group();
  root.position.set(data.x || 0, data.y == null ? 6.5 : data.y, data.z || 0);
  // Multi-Achsen-Ausrichtung (Grad aus Python) gleich beim Erzeugen setzen.
  root.rotation.set(deg2rad(data.rotX), deg2rad(data.rotY), deg2rad(data.rotZ));
  root.add(model.group);

  const color = new THREE.Color((data.r||0)/255, (data.g||0)/255, (data.b||0)/255);
  // VIZ-93: Materialien/Lichter bekommen die Farbe linear (DMX ist sRGB);
  // `color` bleibt fuer die Helligkeits-Schwellen im sRGB-Mass.
  const licht = lichtfarbe(data.r, data.g, data.b);
  const intensity = (data.intensity||0) / 255;

  let beam = null, spot = null, spotTarget = null, floorSpot = null;

  if (model.isSpider) {
    // Spider: pro Bar 4 schmale Beams in der FIXFARBE der jeweiligen LED, die
    // dem Tilt der Bar folgen. Kein Yoke/Pan, kein zentraler Spotlight/Floor-
    // Spot — jede LED strahlt einzeln (Scheren-Look ueber die zwei Bars).
    const beamLength = 6.5;
    const beamAngle = Math.PI / 20;
    model.bars.forEach(bar => {
      bar.beams = [];
      bar.lenses.forEach(lens => {
        const host = new THREE.Group();
        host.position.copy(lens.position);
        const bcone = createBeamCone(lens.userData.ledColor.clone(), 0, beamAngle, beamLength);
        host.add(bcone);
        bar.pivot.add(host);
        bar.beams.push(bcone);
      });
    });
  } else if (model.isParBar) {
    // FM-3: PAR-Bar — pro PAR ein nach unten gerichteter Beam in der PAR-Farbe.
    // Kein zentraler Spot/Floor-Spot; jeder PAR strahlt einzeln (wie beim Spider).
    const beamAngle = Math.PI / 12;
    model.parHeads.forEach(ph => {
      const host = new THREE.Group();
      host.position.copy(ph.lens.position);
      const bcone = createBeamCone(new THREE.Color(0, 0, 0), 0, beamAngle, 7.0);
      host.add(bcone);
      model.group.add(host);
      ph.beam = bcone;
    });
  } else if (model.isMoverBar) {
    // FM-4: Mover-Bar — pro Kopf ein Beam am Tilt-Pivot (pant/kippt mit dem Kopf).
    const beamAngle = Math.PI / 13;
    model.moverHeads.forEach(mh => {
      const host = new THREE.Group();
      host.position.copy(mh.lens.position);   // an der Linse im Kopf-Frame
      mh.head.add(host);
      const bcone = createBeamCone(new THREE.Color(0, 0, 0), 0, beamAngle, 7.5);
      host.add(bcone);
      mh.beam = bcone;
    });
  } else if (model.isMatrix) {
    // FM-13: Matrix-Panel = Direkt-Emitter (die Pixel-Quads leuchten selbst) —
    // KEIN Beam/SpotLight/Floor-Spot (wie Nebel/Hazer, aber mit faerbbaren
    // Pixeln). Per-Pixel-Farbe setzt updateMatrixPanelDmx aus f.lastHeads.
  } else if (model.isScreen) {
    // VJ-1g: Bildschirm = Direkt-Strahler wie die Matrix — kein Kegel, kein
    // SpotLight, kein Bodenfleck. Farbe kommt aus dem Bild bzw. den Bereichen.
  } else if (rtype === 'smoke' || rtype === 'hazer') {
    // Nebel/Hazer sind KEINE Licht-Fixtures -> kein Beam/SpotLight/Floor-Spot
    // (nur der emissive Indikator-Lamp aus dem build); vorher bekamen sie
    // faelschlich einen Lichtkegel + schattenwerfenden SpotLight.
  } else if (rtype === 'laser') {
    // VIZ-79: Laser strahlen ueber ihren eigenen Faecher (model.laserBeams aus
    // buildLaser) — KEIN Lichtkegel, kein SpotLight, kein Bodenfleck. Bis VIZ-79
    // bekam jeder Laser zusaetzlich den senkrecht nach unten zeigenden PAR-Kegel;
    // der war das einzig Grosse, was man sah, und hing an Beam Opacity und
    // Max. Strahllaenge — Laserstrahlen sah man dagegen praktisch nicht.
  } else {
    const headHost = model.head || model.group;
    const beamLength = rtype === 'led_bar' ? 6.0 : 8.0;
    // FM-64: ein Abstrahlwinkel im Profil bestimmt den Kegel (halber Winkel
    // der Mitte, s. optics.js#profilKegel); ohne Angabe wie bisher aus dem Typ.
    const _pk = profilKegel(data);
    const beamAngle = _pk ? _pk.basisHalb
      : (rtype === 'led_bar' ? Math.PI/14 : Math.PI/10);
    beam = createBeamCone(licht, intensity, beamAngle, beamLength);
    headHost.add(beam);

    spot = new THREE.SpotLight(licht, intensity * 3.0, 25, beamAngle * 1.2, 0.6, 1.0);
    // VIZ-72: der Geraete-Spot ist nur noch PARAMETER-Traeger (Farbe,
    // Intensitaet, Winkel, Halbschatten, Ziel) und haengt NICHT in der Szene.
    // Echtes Licht geben die Lichter des Spot-Pools (scene/spot_pool.js), die
    // vor jedem Bild an die hellsten Strahlen vergeben werden. Schatten werfen
    // nur Pool-Lichter.
    spot.castShadow = false;
    // VIZ-69: der Spot bleibt IMMER sichtbar — dunkel heisst intensity 0
    // (Begruendung in builders.js#applyGenericColor: visible gehoert in r128
    // zum Shader-Programmschluessel, jedes Umschalten kompilierte neu).
    // Gleiches Mass wie dort schon beim Anlegen (A3D-25/A3D-28): Dimmer offen
    // + Farbe schwarz ist dunkel.
    if (intensity * Math.max(color.r, color.g, color.b) <= 0.01) spot.intensity = 0;
    // VIZ-72: bewusst KEIN root.add(spot) — s. o. Das Pool-Licht sitzt dort,
    // wo dieser Spot frueher hing: spot.position (r128-Vorgabe 0,1,0) im
    // Koordinatensystem von root.

    spotTarget = new THREE.Object3D();
    spotTarget.position.set(0, -root.position.y, 0);
    scene.add(spotTarget);
    spot.target = spotTarget;

    floorSpot = createFloorSpot(licht, intensity, 1.2);
    // Wie beim SpotLight: dunkle Boden-Discs gar nicht erst zeichnen.
    floorSpot.visible = settings.showFloorSpots && intensity > 0.01;
    scene.add(floorSpot);
  }

  scene.add(root);

  // VIZ-14: persistentes Fixture-Label (Sprite) als Kind von root -> folgt
  // Position/Rotation und versteckt sich in 2D (root.visible) ohne Extra-Draht.
  // Text "#<fid> <Kurzname>". Sichtbarkeit unten via initFixtureLabelVisibility.
  const _labelText = "#" + fid + (data.label ? " " + data.label : "");
  const label = makeFixtureLabel(_labelText);
  label.position.set(0, 1.6, 0);   // lokal ueber dem Geraet
  root.add(label);

  // 2D top-down icon (3c-1: nHeads fuer die Einzel-Zellen der Bar-Icons)
  // VIZ-52: die Orientierung MUSS auch hier mit — sonst zeigte das 2D-Icon
  // dasselbe Panel ungedreht, waehrend das 3D-Modell gedreht steht (genau die
  // 2D/3D-Abweichung, die VIZ-51 fuer die Reihenfolge beseitigt hat).
  // VIZ-50a: aus demselben Grund auch die Rasterform — ein Icon, das 7x7
  // schneidet, waehrend das Modell daneben 12x4 zeigt, waere derselbe Bruch.
  // CDX-55/56: `pixelBase` auch hier — 2D-Icon und 3D-Modell muessen dieselbe
  // Segmentzahl und denselben Versatz haben, sonst faerbt Zelle i einen anderen
  // Pixel als Segment i (Lehre VIZ-51).
  // VJ-1g: beim Bildschirm traegt `data.screen` das Raster (Zeilen x Spalten).
  const _scr = model.isScreen ? model.screen : null;
  const icon = buildTopDownIcon(rtype, data.nHeads, data.pixelOrder,
                                data.elementRotation, data.elementFlip,
                                _scr ? _scr.cols : data.gridCols,
                                _scr ? _scr.rows : data.gridRows, data.pixelBase);
  icon.position.set(root.position.x, 0.05, root.position.z);
  // Yaw uebernehmen: laengliche Icons (Bars/Spider) lagen sonst nach dem
  // Show-Reload quer, bis die erste Rotations-Geste sie synct (die Update-
  // Pfade in bridge.js/pointer.js/touch.js laufen nur bei Transform-Edits).
  icon.rotation.y = root.rotation.y;
  icon.userData.fid = Number(fid);
  // Force pickable: tag children
  icon.traverse(o => { if (o.isMesh) o.userData.fid = Number(fid); });
  icon.visible = (view.mode === '2D');
  scene.add(icon);
  topDownIcons[fid] = icon;

  // Hide 3D model in 2D mode
  root.visible = (view.mode === '3D');

  fixtures[fid] = {
    group: root,
    yoke: model.yoke || null,
    head: model.head || null,
    lens: model.lens || null,
    lamp: model.lamp || null,
    laserBeams: model.laserBeams || null,
    laserRig: model.laserRig || null,   // VIZ-79: Strahlen-Rig (fixtures/laser.js)
    bars: model.bars || null,
    isSpider: !!model.isSpider,
    parHeads: model.parHeads || null,   // FM-3: PAR-Bar-Koepfe (je {lens, beam})
    isParBar: !!model.isParBar,
    moverHeads: model.moverHeads || null,   // FM-4: Mover-Bar-Koepfe (je {yoke, head, lens, beam})
    isMoverBar: !!model.isMoverBar,
    pixels: model.pixels || null,       // FM-13: Matrix-Panel-Pixel (je {mesh,r,c})
    // FM-14: Ring-Segmente eines Pixel-Moving-Heads (je {mesh, ring}).
    // `updatePixelHeadDmx` faerbt Segment i aus heads[i + pixelBase].
    ringPixels: model.ringPixels || null,
    // CDX-55: der geklammerte Versatz, wie ihn `buildPixelHead` aus dem Profil
    // uebernommen hat — NICHT `data.pixelBase` roh: der Builder klemmt ihn auf
    // die Bankzahl, und beide Seiten muessen dieselbe Zahl benutzen.
    pixelBase: model.pixelBase || 0,
    isPixelHead: !!model.isPixelHead,
    // VIZ-50b: Warmweiss-Band (je {mesh}) — leer/null bei Panels ohne eigene
    // Weiss-Segmente. `updateMatrixPanelDmx` faerbt es aus `heads[j].cw`.
    whites: (model.whites && model.whites.length) ? model.whites : null,
    isMatrix: !!model.isMatrix,
    // VIZ-114: Bauform-Modell — alle Pixel als EIN InstancedMesh
    // (matrix_formen.js); null beim Bestands-Panel.
    matrixInstanz: model.matrixInstanz || null,
    // VJ-1g: Bildschirm (Bildflaeche, Bereichsfelder, Textur) — null sonst.
    screen: model.screen || null,
    isScreen: !!model.isScreen,
    // VIZ-15: die eigene fid am Objekt — beamsSichtbar() braucht sie, und die
    // DMX-Handler bekommen sonst nur `f` ohne Bezug zum Schluessel.
    fid: Number(fid),
    beam, spot, spotTarget, floorSpot,
    // VIZ-MH-OPTICS: Grundwinkel des SpotLights merken. applyOptics skaliert
    // relativ dazu — ohne Referenz waere jede Zoom-Aenderung kumulativ und der
    // Kegel liefe nach ein paar Zuegen weg.
    baseSpotAngle: spot ? spot.angle : null,
    // FM-64: Profil-Abstrahlwinkel (null = keine Angabe) — applyOptics fuehrt
    // den Zoom dann zwischen eng und weit statt ueber die Typ-Faktoren.
    profilKegel: beam ? profilKegel(data) : null,
    // VIZ-111: Zoom-Kanal laeuft laut Profil umgekehrt (0 = weit) —
    // applyOptics dreht die Laufrichtung, mit und ohne Profilwinkel.
    zoomUmgekehrt: !!(data && data.zoomInverted === true),
    // VIZ-BEAM-OCCLUSION: Grundlaenge des Kegels merken. Die Laenge wird
    // relativ dazu skaliert — ohne Referenz waere jede Anpassung kumulativ.
    baseBeamLength: (beam && beam.geometry && beam.geometry.parameters)
      ? beam.geometry.parameters.height : null,
    icon,
    label,   // VIZ-14: persistentes 3D-Label (Sprite, Kind von root)
    type: rtype,
    dockedTo: data.dockedTo || null,
    // Pan/Tilt physischer Bereich (Grad) + Nullpunkt -> Beam-Abbildung = Hardware.
    panRange: (data.panRange != null) ? data.panRange : 360,
    tiltRange: (data.tiltRange != null) ? data.tiltRange : 180,
    panZero: (data.panZero != null) ? data.panZero : 128,
    tiltZero: (data.tiltZero != null) ? data.tiltZero : 128,
    data: { ...data },
  };
  // VIZ-93: Laserstrahlen bekommen das farbtonerhaltende Tone-Mapping
  // (vor dem ersten Kompilieren — onBeforeCompile; Kegel/Flecken s. ausbrennen.js).
  lichtMaterialienMarkieren(fixtures[fid]);

  // (Label-Sichtbarkeit setzt der Per-Frame-Zoom-Gate in app.js#perFrameUpdate im
  // ersten gerenderten Frame — updateFixture unten dirtyt, perFrame laeuft davor.)
  syncSpotShadowBudget();
  rebuildFixtureMeshList();
  updateEmptyState();   // VIZ-14: erstes Geraet da -> Hinweis weg
  // VIZ-71 (N1/N2): mit dem zuletzt angekommenen DMX-Stand bauen, nicht mit
  // den festen Nullen aus der Geraeteliste — sonst blieb ein neu gebautes
  // Geraet dunkel bzw. in Mittelstellung, bis sich sein DMX wieder aenderte.
  // VIZ-100: haengende Haltung VOR dem ersten Zielen — Kegel und Bodenfleck
  // gehen vom Kopf aus. Steht die Buehne noch nicht (Geraete vor der Buehne
  // geladen), zieht app.js#perFrameUpdate die Haltung im naechsten Bild nach.
  syncMountPose(fixtures[fid]);
  const src = cachedDmx(fid) || data;
  updateFixture(fid, src.r ?? 0, src.g ?? 0, src.b ?? 0, src.intensity ?? 0,
                src.pan ?? 128, src.tilt ?? 128, src.heads || null, src);
  // VJ-1g: das zuletzt angekommene Bildschirm-Bild (kam evtl. vor dem Bau).
  if (fixtures[fid].isScreen) screenNachBau(fid);
}

export function removeFixture(fid) {
  const f = fixtures[fid];
  if (!f) return;
  scene.remove(f.group);
  if (f.spotTarget) scene.remove(f.spotTarget);
  entferneGoboUnterScheibe(f);      // VIZ-102 (vor der ersten: geteilte Geometrie)
  ausbrennAbmelden(f);              // VIZ-91: Licht-Last dieses Geraets heraus
  if (f.floorSpot) { scene.remove(f.floorSpot); disposeObj(f.floorSpot); }
  if (f.icon) { scene.remove(f.icon); f.icon.traverse(disposeObj); }
  // VIZ-14: Label-Sprite explizit freigeben (Textur-Map; disposeObj disposed nur
  // Geometry+Material, NICHT material.map -> sonst Leck pro Entfernung/Resync).
  // MUSS VOR dem f.group.traverse bleiben: disposeFixtureLabel loest das Sprite
  // aus root; three r128 teilt EINE Modul-globale Sprite-Geometrie -> liefe der
  // traverse ueber das noch angehaengte Sprite, disposete disposeObj die GETEILTE
  // Geometrie und leerte damit die Labels ALLER Fixtures.
  disposeFixtureLabel(f.label);
  if (f.screen && f.screen.tex) { f.screen.tex.dispose(); f.screen.tex = null; }   // VJ-1g
  f.group.traverse(disposeObj);
  delete fixtures[fid];
  delete topDownIcons[fid];
  vergissSpotPoolGeraet(fid);       // VIZ-90: kein Erbe fuer ein neues Geraet gleicher fid
  vergissLaserAnimation(fid);       // VIZ-110: bewegter Laser haelt den Loop nicht wach
  // Frei gewordenes Shadow-Budget an verbleibende Spots weiterreichen.
  syncSpotShadowBudget();
  // Clean selection
  const idx = view.selectedFids.indexOf(Number(fid));
  if (idx >= 0) view.selectedFids.splice(idx, 1);
  rebuildFixtureMeshList();
  updateOutlinesRef.get()();
  updateEmptyState();   // VIZ-14: letztes Geraet weg -> Hinweis wieder zeigen
  requestRender();  // 3c-2: Objekt aus der Szene entfernt
}

// VIZ-80: Optik-, Gobo- und Prisma-Felder des Payloads, je mit dem Merker, den
// ihr Handler am Fixture fuehrt (optics.js, gobo_textures.js, prism.js).
//
// Bis VIZ-80 kam KEINES dieser Felder im Betrieb an: `applyDmxEntry` und der
// Cache-Neubau in `addFixture` reichen die Werte einzeln weiter, und
// `updateFixture` baute den Handler-Kontext nur aus r/g/b/intensity/pan/tilt/
// heads (+ seit VIZ-79 dem Laser-Block). Die Handler waren gebaut und getestet
// — aber nur ueber Direktaufrufe, die genau diese Strecke ueberspringen.
//
// Fehlendes Feld: der Payload eines Geraets ist immer VOLLSTAENDIG (der Service
// schickt je geaendertem Geraet den ganzen Eintrag, `_build_fixture_payload`),
// und ein Feld fehlt darin nur, wenn das Profil den Kanal nicht hat. Innerhalb
// eines Profils heisst "fehlt" also "unveraendert" — die Handler behalten ihren
// `last*`-Stand. Hatte das Geraet den Kanal aber VORHER (Profilwechsel ohne
// Neubau, oder Neubau aus einem Cache-Eintrag des alten Profils), bliebe ein
// alter Zoom/Gobo/Prisma-Stand fuer immer stehen. Dafuer geht in genau diesem
// Fall `null` an den Handler = "Kanal entfaellt, auf Grundstellung zurueck".
const OPTIK_FELDER = [
  ['zoom', 'lastZoom'], ['iris', 'lastIris'], ['focus', 'lastFocus'],
  ['frost', 'lastFrost'], ['gobo', 'lastGobo'], ['gobo_rotation', 'lastGoboRot'],
  ['prism', 'lastPrism'], ['prism_rotation', 'lastPrismRot'],
];

// Ein Payload-Eintrag aus `_build_fixture_payload` traegt immer Helligkeit und
// Pan/Tilt; nur dann ist ein fehlendes Optik-Feld eine Aussage ueber das Profil.
function istVollerEintrag(e) {
  return e.intensity !== undefined && e.pan !== undefined && e.tilt !== undefined;
}

// `extra` (VIZ-79, optional): der ganze Payload-Eintrag. Daraus wandert nur,
// was ein Handler ausdruecklich braucht — der Laser-Block (VIZ-79) und die
// Optik-/Gobo-/Prisma-Felder (VIZ-80, s. OPTIK_FELDER).
export function updateFixture(fid, r, g, b, intensity, pan, tilt, heads, extra) {
  const f = fixtures[fid];
  if (!f) return;
  const color = new THREE.Color(r/255, g/255, b/255);
  // VIZ-93: `color` = sRGB-Mass (Schwellen, Icon, Strobe-Merker), `licht` =
  // dieselbe Farbe linear fuer Materialien und Lichter (lichtfarbe.js).
  const licht = lichtfarbe(r, g, b);
  const intNorm = intensity / 255;
  const skipBeam = ohneZielrechnung();
  // VIZ-13 3c Teil 2: gebuendelter DMX-Kontext fuer die updateDmx-Handler —
  // traegt den byte-identischen dmxBatch-Vertrag (r,g,b,intensity,pan,tilt,
  // heads) plus die abgeleiteten Werte, damit kein Handler sie neu rechnet.
  // WICHTIG: `color` ist EINE geteilte THREE.Color-Instanz pro Update-Aufruf;
  // die Handler WEISEN sie den Materialien ZU (kein .copy()) — exakt die
  // Instanz-Sharing-Semantik des Monolithen.
  const dmx = { r, g, b, intensity, pan, tilt, heads, color, licht, intNorm, skipBeam };
  if (extra) {
    if (extra.laser) dmx.laser = extra.laser;   // VIZ-79
    // VIZ-80: ohne Allokation — nur Schluessel auf das ohnehin gebaute Objekt.
    const voll = istVollerEintrag(extra);
    for (let i = 0; i < OPTIK_FELDER.length; i++) {
      const feld = OPTIK_FELDER[i][0];
      const v = extra[feld];
      if (v !== undefined) dmx[feld] = v;
      else if (voll && f[OPTIK_FELDER[i][1]] !== undefined
               && f[OPTIK_FELDER[i][1]] !== null) dmx[feld] = null;
    }
  }

  if (heads) f.lastHeads = heads;

  // VIZ-104: Blitzfrequenz des Shutters (0 = Dauerlicht). Ein voller Eintrag
  // ohne das Feld heisst „kein Strobe"; ein Teil-Aufruf (Alt-Aufrufer, Tests)
  // laesst den Stand stehen.
  if (extra && (typeof extra.strobe_hz === 'number' || istVollerEintrag(extra))) {
    f.strobeHz = (extra.strobe_hz > 0) ? extra.strobe_hz : 0;
    // Eigener Shutter je Kopf: Python haengt dann an JEDEN Kopf-Eintrag ein
    // `strobe_hz` (visualizer_service.py). Nur dann blitzen die Koepfe einzeln
    // — und nur, wenn das Modell seine Koepfe auch einzeln zeichnet; sonst
    // blitzt das Geraet als Ganzes mit `strobe_hz` (der hoechsten Frequenz).
    f.kopfHz = (heads && heads.length && typeof heads[0].strobe_hz === 'number'
                && _zeichnetKoepfeEinzeln(f))
      ? heads.map(h => (h && h.strobe_hz > 0) ? h.strobe_hz : 0) : null;
  }
  f._dmx = dmx;

  // Dispatch ueber die FixtureType-Registry (Design (e)) — ersetzt die alte
  // if-Kette (Spider/ParBar/MoverBar -> Rest) verhaltens-identisch:
  // f.type ist das Render-Modell aus addFixture (data.model || data.type),
  // die Multihead-Handler tragen die alten Flag-Guards selbst (Durchfall auf
  // den generischen Pfad), unbekannte Typen fallen wie beim build auf den
  // PAR-Eintrag zurueck. Belegt durch tests/test_viz13c_updatedmx_registry.py
  // (Golden-Parity gegen den eingefrorenen Monolith-Zustand).
  // VIZ-104: angewandt wird IMMER der Stand OHNE Strobe. Blitzt das Geraet,
  // legt `_strobeZeigen` danach nur die Helligkeit des laufenden Bildes
  // darueber (fixtures/strobe_hell.js) — der Takt selbst wendet nie wieder an.
  updateFixtureDmx(f, dmx);
  // VIZ-91: Licht-Last melden — Stand OHNE Strobe (vor _strobeZeigen), sonst
  // pumpte jede Blitzflanke die Helligkeit aller anderen Kegel.
  ausbrennMelden(f, settings.beamOpacity);
  f._hellOk = false;      // gemerkte Helligkeiten gelten fuer den alten Stand
  f._gezeigt = 1;
  _strobeEinordnen(f);
  if (f._strobeFaktor !== 1 || f._kopfFak) _strobeZeigen(f);
  // 3c-2 Dirty-Quelle 1 (dmxBatch): der Batch-Handler in bridge.js ruft pro
  // Element dieses updateFixture — der Aufruf HIER deckt damit den ganzen
  // Batch UND den addFixture-Initialaufruf ab (reiner Flag-Setter, N-fach
  // billig; rAF coalesced auf einen Frame).
  requestRender();
}

// ── VIZ-104: Strobe im Bildtakt ─────────────────────────────────────────────
// Regeln und Rechnung: fixtures/strobe.js. Hier nur der Zustand: welche
// Geraete gerade blitzen, der BILDZAEHLER (einer fuer alle — gleiche Frequenz
// heisst gleiche Phase), die gemessene Bildrate und das Schalten.
//
// Kosten (Sichtprobe 2026-10-12, Intel UHD 630): geschaltet wird NUR bei einem
// Wechsel des Faktors — zweimal je Blitz, achtmal je weicher Welle — und dann
// allein die Helligkeit (fixtures/strobe_hell.js): keine Neuanwendung des
// DMX-Stands, keine Zielrechnung, kein Material, keine Textur. Eine Shadow-Map
// kostet das nicht: sie haengt an der Lage der Lichter, nicht an ihrer
// Helligkeit (scene/shadow_update.js), und der Spot-Pool haelt Platz und
// Schatten eines kurz dunklen Strobes (scene/spot_pool.js). Was bleibt, ist
// das Bild selbst: Bilder entstehen nur auf Anforderung, eine ruhende Szene
// zeichnet nichts — ein Strobe fordert je Wechsel eines an.
const _strobeAktiv = new Set();
let _strobeBild = 0;              // laufender Bildzaehler (ein rAF-Tick = ein Bild)
// Takt: gemessene Bildrate (robust), traege uebernommener Takt, Phase je
// Frequenz beim Wechsel (strobe.js#taktZustand/taktMessen/taktBild).
let _takt = taktZustand(FPS_VORGABE);
let _strobeLetzt = -1;
let _strobeUhr = null;
let _strobeMessUhr = null;
let _strobeFest = false;
const _strobeStat = { billig: 0, voll: 0, bilder: 0 };
/**
 * Test-Seam. `fn` = eigene Uhr (ms): der Bildzaehler folgt dann dieser Uhr
 * (Bild = Zeit * fps), unabhaengig davon, wie oft getickt wird. Ohne `fn`,
 * aber mit `fps`: echter Zaehler bei fester Bildrate. Beides leer: Betrieb
 * (Zaehler je Tick, Bildrate gemessen).
 */
export function setStrobeUhr(fn, fps) {
  _strobeUhr = (typeof fn === 'function') ? fn : null;
  _strobeMessUhr = null;
  _strobeFest = fps > 0;
  _strobeLetzt = -1;
  _strobeBild = 0;
  _takt = taktZustand((fps > 0) ? fps : FPS_VORGABE);
}
/**
 * Test-Seam (zweite Sichtprobe): der BETRIEBSWEG — Zaehler je Tick, Bildrate
 * gemessen —, nur dass die Zeit je Tick aus `fn` (ms) kommt statt aus der
 * Bildschirm-Uhr. So laesst sich eine Bildfolge mit einzelnen langen Bildern
 * nachstellen. `fps` = Takt zu Beginn (sonst FPS_VORGABE). `fn` leer: Betrieb.
 */
export function setStrobeMessUhr(fn, fps) {
  _strobeUhr = null;
  _strobeMessUhr = (typeof fn === 'function') ? fn : null;
  _strobeFest = false;
  _strobeLetzt = -1;
  _strobeBild = 0;
  _takt = taktZustand((fps > 0) ? fps : FPS_VORGABE);
}
function _bildJetzt() {
  return _strobeUhr ? Math.round(_strobeUhr() * _takt.takt / 1000) : _strobeBild;
}

function _mitStrobe(dmx, fak) {
  // Nur die Helligkeit: Farbe, Kopf-Farben, Pan/Tilt, Optik bleiben wie gemeldet.
  return Object.assign({}, dmx, { intNorm: dmx.intNorm * fak, intensity: dmx.intensity * fak });
}

// Modelle, deren Koepfe einzeln gezeichnet werden (und in strobe_hell.js je
// Kopf eine eigene Stelle haben).
function _zeichnetKoepfeEinzeln(f) {
  return !!((f.isSpider && f.bars) || (f.isParBar && f.parHeads)
            || (f.isMoverBar && f.moverHeads) || (f.isMatrix && f.pixels));
}

// Blitzt das Geraet gerade? Fuehrt die Menge nach, setzt `f._strobeFaktor`
// (das GANZE Geraet) und bei eigenem Shutter je Kopf `f._kopfFak[i]` (dann
// bleibt der Faktor des Ganzen 1). Liefert true, wenn sich etwas geaendert hat.
function _strobeEinordnen(f) {
  const modus = strobeModus(settings.strobeMode);
  const hell = modus !== 'off' && f._dmx && f._dmx.intNorm > 0;
  const vorFak = (f._strobeFaktor === undefined) ? 1 : f._strobeFaktor;
  const vorKopf = f._kopfFak || null;
  const bild = _bildJetzt();
  if (hell && f.kopfHz && f.kopfHz.some(h => h > 0)) {
    _strobeAktiv.add(f);
    let geaendert = !vorKopf || vorKopf.length !== f.kopfHz.length || vorFak !== 1;
    const kf = geaendert ? new Array(f.kopfHz.length) : vorKopf;
    for (let i = 0; i < f.kopfHz.length; i++) {
      const v = taktFaktor(_takt, bild, f.kopfHz[i], modus);
      if (kf[i] !== v) { kf[i] = v; geaendert = true; }
    }
    f._kopfFak = kf;
    f._strobeFaktor = 1;
    return geaendert;
  }
  f._kopfFak = null;
  let fak = 1;
  if (hell && f.strobeHz > 0 && !f.kopfHz) {
    _strobeAktiv.add(f);
    fak = taktFaktor(_takt, bild, f.strobeHz, modus);
  } else {
    _strobeAktiv.delete(f);
  }
  f._strobeFaktor = fak;
  return fak !== vorFak || !!vorKopf;
}

// Den laufenden Faktor zeigen. Vertrag: wer hier ankommt, dessen Stand OHNE
// Strobe ist voll angewandt (updateFixture) — `f._hellOk === false` heisst
// „seither nichts darueber gelegt", die Helligkeiten lassen sich also direkt
// vom Geraet ablesen.
function _strobeZeigen(f) {
  const fak = f._strobeFaktor;
  if (hellSchnell(f)) {
    if (!f._hellOk) { hellMerken(f, f._dmx); f._hellOk = true; }
    hellSetzen(f, fak, f._kopfFak);
    _strobeStat.billig += 1;
  } else if (fak !== f._gezeigt) {
    // Laser: volle Anwendung mit skalierter Helligkeit (strobe_hell.js, Kopf).
    updateFixtureDmx(f, fak === 1 ? f._dmx : _mitStrobe(f._dmx, fak));
    _strobeStat.voll += 1;
  }
  f._gezeigt = fak;
}

/** Vor jedem Bild (app.js#perFrameUpdate). Kostet ohne Strobe eine Messung. */
export function tickStrobe() {
  if (!_strobeUhr) {
    _strobeBild += 1;
    if (!_strobeFest) {
      // Ein verlorenes Bild zaehlt als EIN Bild (Blitz kommt etwas spaeter
      // statt auszufallen) — Begruendung im Kopf von strobe.js.
      const jetzt = _strobeMessUhr ? _strobeMessUhr() : performance.now();
      if (_strobeLetzt >= 0) taktMessen(_takt, jetzt - _strobeLetzt, _strobeBild);
      _strobeLetzt = jetzt;
    }
  }
  if (!_strobeAktiv.size) return false;
  let geaendert = false;
  for (const f of _strobeAktiv) {
    if (fixtures[f.fid] !== f) { _strobeAktiv.delete(f); continue; }   // entfernt/neu gebaut
    if (!_strobeEinordnen(f)) continue;
    _strobeZeigen(f);
    geaendert = true;
  }
  if (geaendert) { _strobeStat.bilder += 1; requestRender(); }
  return geaendert;
}

/** Einstellung geaendert (bridge.js#applySettings): alle Geraete neu bewerten. */
export function strobeNeuBewerten() {
  for (const fid in fixtures) {
    const f = fixtures[fid];
    if (!f || !f._dmx || !(f.strobeHz > 0 || f.kopfHz)) continue;
    if (_strobeEinordnen(f)) _strobeZeigen(f);
  }
  requestRender();
}

/** Test-/Diagnose-Seam: Strobe-Zustand eines Geraets als reine Zahlen. */
export function strobeInfo(fid) {
  const f = fixtures[fid];
  if (!f) return null;
  const modus = strobeModus(settings.strobeMode);
  const b = strobeBilder(f.strobeHz || 0, _takt.takt);
  return {
    hz: f.strobeHz || 0,
    anzeigeHz: b.periode ? _takt.fps / b.periode : 0,
    periode: b.periode, an: b.an,
    faktor: (f._strobeFaktor === undefined) ? 1 : f._strobeFaktor,
    modus, fps: _takt.fps, taktFps: _takt.takt, bild: _bildJetzt(),
    taktWechsel: _takt.wechsel,
    aktiv: _strobeAktiv.has(f), blitzend: _strobeAktiv.size,
    kopfHz: f.kopfHz || null, kopfFaktor: f._kopfFak ? f._kopfFak.slice() : null,
  };
}

/**
 * Messbarkeit (Tests/Abnahme): was hat der Strobe seit Start gekostet?
 * billig = Helligkeits-Schaltungen (strobe_hell.js), voll = volle Anwendungen
 * aus dem Takt (nur Laser), bilder = vom Takt angeforderte Bilder,
 * anwendungen = ALLE vollen Anwendungen eines DMX-Stands (registry.js).
 */
export function strobeStats() {
  return { billig: _strobeStat.billig, voll: _strobeStat.voll,
           bilder: _strobeStat.bilder, anwendungen: dmxAnwendungen() };
}

// ── Spaet-Bindung (zirkulaere Abhaengigkeit: removeFixture() ruft im
// Original updateOutlines() auf, das aber selbst Fixtures/Selektion kennt
// und in interaction/tools.js liegt, welches wiederum fixtures.js fuer
// Fixture-Operationen braucht - siehe Design-Dokument "Kern-Gotcha") ────────
export const updateOutlinesRef = { get: () => () => {} };
export function wireFixturesLateBindings({ updateOutlines }) {
  updateOutlinesRef.get = () => updateOutlines;
}
