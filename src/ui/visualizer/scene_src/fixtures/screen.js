// VJ-1g: Bildschirm (fixture_type 'screen', viz_model 'screen') in der 3D-Szene.
//
// Aufbau: dunkles Gehaeuse, davor die Bildflaeche in Breite x Hoehe aus dem
// Patch (`data.screen.breiteM/hoeheM`), darueber feine Linien fuer die N x M
// Bereiche. Die Flaeche steht senkrecht (XY-Ebene, Vorderseite +Z).
//
// Zwei Wege zur Farbe:
//  * Mit Bild (bridge/screen_apply.js -> `screenBildSetzen`): eine DataTexture
//    mit dem verkleinerten Bild des Bildschirm-Renderers — dasselbe Bild wie
//    im Ausgabefenster (schwarz bei BLACKOUT / „Bildschirm schwarz").
//  * Ohne Bild (offscreen, Kanal aus, Seite gerade neu): die Bereiche werden
//    aus `heads` eingefaerbt (`updateScreenDmx`) — Farbe mal Bereichs-Dimmer
//    mal Master, wie Python sie schickt (`heads[k].i`).
//
// Die Bildflaeche ist ein Direkt-Strahler wie die Pixel einer Matrix: kein
// Kegel, kein SpotLight, kein Bodenfleck; `toneMapped: false`, damit das Bild
// nicht durch das ACES-Tone-Mapping der Szene verfaerbt.
"use strict";

import * as THREE from '../three/three.js';
import { lichtfarbe } from './lichtfarbe.js';
import { tintTopDownIcon } from './topdown_icons.js';

const RAHMEN = 0.04;          // m, Gehaeuserand um die Bildflaeche
const TIEFE = 0.06;           // m, Gehaeusetiefe

function zahl(v, d, lo, hi) {
  const n = Number(v);
  return (Number.isFinite(n) && n > 0) ? Math.max(lo, Math.min(hi, n)) : d;
}

/** Masse/Raster aus dem Payload, geklammert (nie NaN, nie 0). */
export function screenMasse(o) {
  const s = (o && o.screen) || {};
  return {
    breite: zahl(s.breiteM, 2.0, 0.05, 100),
    hoehe: zahl(s.hoeheM, 1.125, 0.05, 100),
    rows: Math.round(zahl(s.rows, 1, 1, 16)),
    cols: Math.round(zahl(s.cols, 1, 1, 16)),
  };
}

export function buildScreen(o) {
  const { breite, hoehe, rows, cols } = screenMasse(o);
  const group = new THREE.Group();
  const gehaeuse = new THREE.Mesh(
    new THREE.BoxGeometry(breite + 2 * RAHMEN, hoehe + 2 * RAHMEN, TIEFE),
    new THREE.MeshStandardMaterial({ color: 0x15161a, roughness: 0.6, metalness: 0.2 }));
  gehaeuse.userData.isFixtureMesh = true;
  group.add(gehaeuse);

  const z = TIEFE / 2 + 0.002;
  // Bildflaeche mit Textur (erst sichtbar, wenn ein Bild da ist).
  const bildMat = new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false });
  const bild = new THREE.Mesh(new THREE.PlaneGeometry(breite, hoehe), bildMat);
  bild.position.z = z;
  bild.visible = false;
  bild.userData.isFixtureMesh = true;
  group.add(bild);

  // Rueckfall: ein Feld je Bereich, Zeile 0 oben, Bereich k = zeile*cols + spalte.
  const felder = [];
  const fb = breite / cols, fh = hoehe / rows;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(fb, fh),
        new THREE.MeshBasicMaterial({ color: 0x000000, toneMapped: false }));
      m.position.set(-breite / 2 + fb * (c + 0.5), hoehe / 2 - fh * (r + 0.5), z);
      m.userData.isFixtureMesh = true;
      group.add(m);
      felder.push(m);
    }
  }

  // N x M-Linien (nur die inneren Kanten) plus Rand.
  const p = [];
  const zl = z + 0.002, x0 = -breite / 2, y0 = -hoehe / 2;
  for (let c = 0; c <= cols; c++) {
    const x = x0 + fb * c;
    p.push(x, y0, zl, x, -y0, zl);
  }
  for (let r = 0; r <= rows; r++) {
    const y = y0 + fh * r;
    p.push(x0, y, zl, -x0, y, zl);
  }
  const lg = new THREE.BufferGeometry();
  lg.setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
  const linien = new THREE.LineSegments(lg, new THREE.LineBasicMaterial({
    color: 0x9aa0b0, transparent: true, opacity: 0.35, toneMapped: false }));
  group.add(linien);

  return { group, isScreen: true,
           screen: { breite, hoehe, rows, cols, bild, felder, linien, tex: null, bilder: 0 } };
}

/** Bild anwenden: `rgba` = Uint8Array w*h*4, Zeile 0 = UNTEN (WebGL). */
export function screenBildSetzen(f, w, h, rgba) {
  const sc = f && f.screen;
  if (!sc) return false;
  let tex = sc.tex;
  if (!tex || tex.image.width !== w || tex.image.height !== h) {
    if (tex) tex.dispose();
    tex = new THREE.DataTexture(rgba, w, h, THREE.RGBAFormat);
    tex.magFilter = THREE.LinearFilter;
    tex.minFilter = THREE.LinearFilter;
    tex.generateMipmaps = false;
    tex.encoding = THREE.sRGBEncoding;
    sc.tex = tex;
    sc.bild.material.map = tex;
    sc.bild.material.needsUpdate = true;
  } else {
    tex.image.data.set(rgba);
  }
  tex.needsUpdate = true;
  sc.bild.visible = true;
  for (const m of sc.felder) m.visible = false;
  sc.bilder += 1;
  return true;
}

/** Textur weg (Seite/Show neu): zurueck auf die Bereichsfarben. */
export function screenBildLoesen(f) {
  const sc = f && f.screen;
  if (!sc) return;
  if (sc.tex) { sc.tex.dispose(); sc.tex = null; }
  sc.bild.material.map = null;
  sc.bild.material.needsUpdate = true;
  sc.bild.visible = false;
  for (const m of sc.felder) m.visible = true;
}

export function updateScreenDmx(f, dmx) {
  const sc = f.screen;
  if (!sc) return;
  const hs = dmx.heads || f.lastHeads || [];
  const getoent = [];
  let hell = 0;
  for (let k = 0; k < sc.felder.length; k++) {
    const h = hs[k] || (k === 0 ? { r: dmx.r, g: dmx.g, b: dmx.b, i: dmx.intensity } : null);
    const stufe = h ? Math.max(0, Math.min(1, (h.i ?? 0) / 255)) : 0;
    const r = h ? (h.r || 0) * stufe : 0, g = h ? (h.g || 0) * stufe : 0, b = h ? (h.b || 0) * stufe : 0;
    lichtfarbe(r, g, b, sc.felder[k].material.color);
    getoent.push({ r, g, b });
    if (stufe > hell) hell = stufe;
  }
  // 2D-Grundriss: dieselben Bereichsfarben (Zellen des Icons).
  tintTopDownIcon(f.icon, getoent[0] || { r: 0, g: 0, b: 0 }, hell, getoent);
  if (f.icon && f.group) f.icon.position.set(f.group.position.x, 0.05, f.group.position.z);
}
