// VJ-1g: Ziel des Bildschirm-Bilds (Python: visualizer/bildschirm_vorschau.py,
// per runJavaScript). Ein Batch: [{fid, w, h, seq, nr, schwarz, px}], `px` =
// base64 RGB, Zeile 0 oben; `schwarz` traegt keine Pixel.
//
// * `gen` = Show-Generation der Bildschirm-Ausgabe. Aeltere Generation ->
//   verwerfen (Rueckgabe 0 = angekommen, aber nichts zu tun). Neuere -> den
//   Merkzettel der alten Show leeren.
// * `seq` je fid: ein aelteres Bild als das zuletzt angewandte wird verworfen.
// * Das letzte Bild je fid bleibt gemerkt: wird das Geraet erst NACH dem Bild
//   gebaut (Seite laedt, Neubau der Geraeteliste), holt addFixture es sich hier
//   (`screenNachBau`) — sonst stuende ein schwarzes oder eingefrorenes Bild
//   bis zur naechsten Bildnummer nicht da.
// * Nach jedem Bild haelt eine Live-Animations-Probe den Render-Loop 500 ms
//   wach (app.js) — `requestRender` allein reicht fuer ein Bild, die Probe
//   deckt Bildfolgen ab, die zwischen zwei Frames ankommen.
"use strict";

import { fixtures } from '../state.js';
import { screenBildSetzen } from '../fixtures/screen.js';
import { requestRender } from '../scene/render_loop.js';

let _gen = null;
const _letzte = {};          // fid -> {seq, w, h, rgba}
let _letztesBildMs = -Infinity;
let _angewandt = 0;

function _rgba(e) {
  const w = e.w | 0, h = e.h | 0;
  const out = new Uint8Array(w * h * 4);
  if (e.schwarz || !e.px) {
    for (let i = 3; i < out.length; i += 4) out[i] = 255;
    return out;
  }
  const bin = atob(e.px);
  // Zeile 0 kommt OBEN an, WebGL legt Zeile 0 nach UNTEN -> Zeilen tauschen.
  for (let y = 0; y < h; y++) {
    const q = (h - 1 - y) * w * 3, z = y * w * 4;
    for (let x = 0; x < w; x++) {
      const s = q + x * 3, d = z + x * 4;
      out[d] = bin.charCodeAt(s);
      out[d + 1] = bin.charCodeAt(s + 1);
      out[d + 2] = bin.charCodeAt(s + 2);
      out[d + 3] = 255;
    }
  }
  return out;
}

export function applyScreens(arr, gen) {
  if (!Array.isArray(arr)) return 0;
  if (typeof gen === 'number') {
    if (_gen !== null && gen < _gen) return 0;          // alte Show
    if (_gen === null || gen > _gen) {
      for (const k of Object.keys(_letzte)) delete _letzte[k];
      _gen = gen;
    }
  }
  let n = 0;
  for (const e of arr) {
    if (!e || e.fid === undefined || e.fid === null || !(e.w > 0) || !(e.h > 0)) continue;
    const alt = _letzte[e.fid];
    if (alt && typeof e.seq === 'number' && e.seq < alt.seq) continue;   // ueberholt
    const rgba = _rgba(e);
    _letzte[e.fid] = { seq: e.seq ?? 0, w: e.w, h: e.h, rgba, nr: e.nr, schwarz: !!e.schwarz };
    const f = fixtures[e.fid];
    if (f && f.screen) {
      try { if (screenBildSetzen(f, e.w, e.h, rgba)) { n += 1; _angewandt += 1; } }
      catch (err) { /* ein Bildschirm bremst nie den Batch */ }
    }
  }
  _letztesBildMs = performance.now();
  requestRender();
  return n;
}

/** addFixture: zuletzt angekommenes Bild auf das neu gebaute Geraet. */
export function screenNachBau(fid) {
  const b = _letzte[fid];
  const f = fixtures[fid];
  if (b && f && f.screen) screenBildSetzen(f, b.w, b.h, b.rgba);
}

/** Probe fuer registerLiveAnimation: 500 ms nach jedem Bild wach. */
export function screenBildAktiv() {
  return performance.now() - _letztesBildMs < 500;
}

/** Test-/Diagnose-Seam. */
export function screenInfo(fid) {
  const f = fixtures[fid];
  const b = _letzte[fid];
  const sc = f && f.screen;
  let px = null;
  if (sc && sc.tex) {
    const d = sc.tex.image.data, w = sc.tex.image.width, h = sc.tex.image.height;
    // Mitte des oberen linken Viertels und Mitte, als [r,g,b]
    const lies = (x, y) => { const i = ((h - 1 - y) * w + x) * 4; return [d[i], d[i + 1], d[i + 2]]; };
    px = { obenLinks: lies(Math.floor(w / 4), Math.floor(h / 4)), mitte: lies(Math.floor(w / 2), Math.floor(h / 2)) };
  }
  return {
    gebaut: !!f, typ: f ? f.type : null, isScreen: !!(f && f.isScreen),
    hatBeam: !!(f && f.beam), mitBild: !!(sc && sc.tex && sc.bild.visible),
    w: sc && sc.tex ? sc.tex.image.width : 0, h: sc && sc.tex ? sc.tex.image.height : 0,
    felder: sc ? sc.felder.length : 0, rows: sc ? sc.rows : 0, cols: sc ? sc.cols : 0,
    feldFarben: sc ? sc.felder.map(m => [m.material.color.r, m.material.color.g, m.material.color.b]) : [],
    seq: b ? b.seq : null, schwarz: b ? b.schwarz : null, gen: _gen, angewandt: _angewandt,
    iconZellen: (f && f.icon && f.icon.userData.cells) ? f.icon.userData.cells.length : 0,
    px,
  };
}
