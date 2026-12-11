// AI World — city builder: packed OSM tiles (viewer/data/city/<id>/*.json, see scripts/fetch_osm_city.py)
// -> land cover rasters, terrain, water, buildings, roads, bridges, trees, lamps, landmarks. Tiles are built nearest-the-camera first.
import * as THREE from 'three';
import * as SH from './real-shaders.js';

// per-city projection (set by initCity before anything else is used): local metres, x east / z south, origin = cfg.origin
export let LAT0 = 50.446, LON0 = 30.541, KX = 111320 * Math.cos(LAT0 * Math.PI / 180), KZ = 110950;
export const toXZ = (lat, lon) => [(lon - LON0) * KX, -(lat - LAT0) * KZ];
export const fromXZ = (x, z) => [LAT0 - z / KZ, LON0 + x / KX];
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const sstep = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const hash = n => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
function rng(seed) { let s = seed >>> 0 || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
const h2 = (i, j) => { const x = Math.sin(i * 127.1 + j * 311.7) * 43758.5453; return x - Math.floor(x); };
function vnoise(x, z) { const i = Math.floor(x), j = Math.floor(z), fx = x - i, fz = z - j, u = fx * fx * (3 - 2 * fx), v = fz * fz * (3 - 2 * fz); return (h2(i, j) * (1 - u) + h2(i + 1, j) * u) * (1 - v) + (h2(i, j + 1) * (1 - u) + h2(i + 1, j + 1) * u) * v; }

// land-cover raster box (metres); set in initCity from the tile bounds (or cfg.lc_box)
export const LC = { x0: -6000, z0: -6000, w: 12000, h: 12000, px: 4, W: 0, H: 0 };

export const CITY = {
  id: 'kyiv', cfg: null, index: null, bounds: [-3600, 3600, -2800, 2800],
  roads: [], bsites: [], beacons: [], landmarks: [], pois: [], stats: { buildings: 0, tris: 0, trees: 0, lamps: 0 },
  water: null, lc: null, shadowList: [], lc2: null, tileMeshes: [], treeMeshes: [], ready: false, terrain: null,
  glowMats: [], rowW: null, built: 0, total: 0,
};
let TERR = { kyiv: true, hills: [] };
let STYLE = null;      // palette / roof preset
let HMAX = 200, HMUL = 1, DOMES = 'gold';

/* ---------------------------------------------------------------- city set-up (called once, before loadCity) */
const STYLES = {
  kyiv: { domeP: 1, pitched: 0.55 },
  central: { domeP: 0.6, pitched: 0.6, roofs: [[.42, .16, .11], [.36, .12, .09], [.46, .20, .13], [.22, .24, .26]] },
  london: { domeP: 0.3, pitched: 0.5, pal0: [[.55, .42, .30], [.62, .50, .34], [.46, .24, .17], [.58, .56, .50], [.50, .46, .42], [.60, .53, .38], [.40, .30, .24]], roofs: [[.22, .22, .24], [.30, .20, .16], [.18, .19, .21]] },
  newyork: { domeP: 0, pitched: 0.1, pal0: [[.42, .22, .16], [.50, .26, .18], [.36, .20, .15], [.55, .50, .42], [.60, .56, .50], [.34, .24, .20], [.46, .36, .28]], pal1: [[.45, .30, .22], [.52, .36, .28], [.40, .38, .36]], roofs: [[.16, .16, .17], [.22, .20, .18]] },
  istanbul: { domeP: 1, pitched: 0.7, pal0: [[.72, .62, .44], [.70, .50, .36], [.66, .58, .50], [.60, .40, .30], [.74, .68, .58], [.58, .52, .46]], roofs: [[.52, .20, .13], [.46, .18, .12], [.56, .26, .16]] },
  tbilisi: { domeP: 0.7, pitched: 0.6, pal0: [[.64, .48, .32], [.58, .40, .28], [.70, .60, .44], [.52, .44, .36], [.62, .54, .46]], roofs: [[.44, .17, .12], [.38, .30, .26], [.30, .32, .34]] },
};
export function initCity(entry, index) {
  CITY.id = entry.id; CITY.cfg = entry; CITY.index = index;
  [LAT0, LON0] = index.origin || entry.origin; [KX, KZ] = index.k;
  CITY.bounds = index.bounds || CITY.bounds;
  const b = CITY.bounds;
  if (entry.lc_box) { [LC.x0, LC.z0, LC.w, LC.h] = entry.lc_box; }
  else { const m = 700; LC.x0 = Math.floor((b[0] - m) / 100) * 100; LC.z0 = Math.floor((b[2] - m) / 100) * 100; LC.w = Math.ceil((b[1] + m) / 100) * 100 - LC.x0; LC.h = Math.ceil((b[3] + m) / 100) * 100 - LC.z0; }
  LC.px = LC.w * LC.h > 40e6 ? 5 : 4;
  LC.W = Math.ceil(LC.w / LC.px); LC.H = Math.ceil(LC.h / LC.px);
  TERR = entry.terrain === 'kyiv' ? { kyiv: true, hills: [] } : { kyiv: false, hills: (entry.hills || []).map(h => { const [x, z] = toXZ(h[0], h[1]); return { x, z, s: h[2] / 1.9, h: h[3] }; }) };
  STYLE = STYLES[entry.style] || STYLES.central; DOMES = entry.domes || 'gold'; HMAX = entry.hmax || 200; HMUL = entry.h_mul || 1;
  CITY.landmarks.length = 0;
  for (const l of entry.landmarks || []) { const [x, z] = toXZ(l.ll[0], l.ll[1]); CITY.landmarks.push({ ...l, l: l.ll, r: l.r || 0, x, z }); }
}

/* ---------------------------------------------------------------- decode helpers */
function decode(arr, s) { const out = []; let x = 0, z = 0; for (let i = s; i + 1 < arr.length; i += 2) { x += arr[i]; z += arr[i + 1]; out.push({ x: x / 10, z: z / 10 }); } return out; }

/* ---------------------------------------------------------------- land cover raster + terrain height field */
let LCD = null;          // {water,park,forest,sand,ind,res,occ}
let rowW = null;
const POD = { zP: -(50.4590 - 50.446) * 110950, xP: (30.5190 - 30.541) * 111320 * Math.cos(50.446 * Math.PI / 180) };

export function elev(x, z) {
  if (!TERR.kyiv) { // hand-placed gaussian hills (OSM has no elevation), flat otherwise
    let e = 0; for (const h of TERR.hills) { const dx = x - h.x, dz = z - h.z, d2 = dx * dx + dz * dz; if (d2 < 9 * h.s * h.s) e += h.h * Math.exp(-d2 / (2 * h.s * h.s)); }
    if (e > 0.5) e *= 0.82 + 0.3 * vnoise(x * 0.004 + 3, z * 0.004);
    return Math.max(e, 0) + 1.2 * (vnoise(x * 0.01, z * 0.01) - 0.5) * (e > 1 ? 1 : 0);
  }
  const j = clamp(Math.floor((z - LC.z0) / LC.px), 0, LC.H - 1);
  const xw = rowW ? rowW[j] : 800, d = xw - x;
  if (d < 12) return 0;
  let e = 84 * sstep(25, 420, d);
  e *= 0.70 + 0.30 * vnoise(x * 0.0016 + 3, z * 0.0016); e += 16 * sstep(450, 1500, d) * vnoise(x * 0.0009 + 9, z * 0.0009);
  e += 8 * (vnoise(x * 0.006, z * 0.006) - 0.5) * sstep(40, 300, d);
  const low = (1 - sstep(POD.zP - 260, POD.zP + 120, z)) * sstep(POD.xP - 150, POD.xP + 380, x);
  e *= 1 - 0.93 * low;
  return Math.max(e, 0);
}
export const landH = (x, z) => 0.8 + elev(x, z);
function lcAt(arr, x, z) { const i = Math.floor((x - LC.x0) / LC.px), j = Math.floor((z - LC.z0) / LC.px); if (i < 0 || j < 0 || i >= LC.W || j >= LC.H) return 0; return arr[j * LC.W + i]; }
export const waterAt = (x, z) => LCD ? lcAt(LCD.water, x, z) > 127 : false;

function buildLandcover(tiles, wat) {
  const { W, H } = LC;
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const g = cv.getContext('2d', { willReadFrequently: true });
  const X = x => (x - LC.x0) / LC.px, Z = z => (z - LC.z0) / LC.px;
  const ring = pts => { g.moveTo(X(pts[0].x), Z(pts[0].z)); for (let i = 1; i < pts.length; i++) g.lineTo(X(pts[i].x), Z(pts[i].z)); g.closePath(); };
  const grab = () => { const d = g.getImageData(0, 0, W, H).data, o = new Uint8Array(W * H); for (let i = 0; i < o.length; i++) o[i] = d[i * 4]; return o; };
  const grabCh = ch => { const d = g.getImageData(0, 0, W, H).data, o = new Uint8Array(W * H); for (let i = 0; i < o.length; i++) o[i] = d[i * 4 + ch]; return o; };
  const clear = () => { g.globalCompositeOperation = 'source-over'; g.fillStyle = '#000'; g.fillRect(0, 0, W, H); };
  const draw = (list, kinds) => { g.fillStyle = '#fff'; for (const t of tiles) for (const a of t.a) { if (!kinds.includes(a[0]) || a[1] !== 0) continue; const p = decode(a, 2); if (p.length < 3) continue; g.beginPath(); ring(p); g.fill(); } };
  // Dnipro (relation 66398) alone -> used for the right-bank hill model
  clear(); g.fillStyle = '#fff';
  for (const r of wat) if (r[0] === 0) { g.beginPath(); ring(decode(r, 2)); g.fill(); }
  g.fillStyle = '#000'; for (const r of wat) if (r[0] === 1) { g.beginPath(); ring(decode(r, 2)); g.fill(); }
  const dn = grab();
  if (TERR.kyiv) {
    rowW = new Float32Array(H);
    for (let j = 0; j < H; j++) { let xi = -1; for (let i = 0; i < W; i++) if (dn[j * W + i] > 127) { xi = i; break; } rowW[j] = xi < 0 ? (j > 0 ? rowW[j - 1] : 900) : LC.x0 + xi * LC.px; }
    const sm = new Float32Array(H); for (let j = 0; j < H; j++) { let s = 0, c = 0; for (let k = -30; k <= 30; k++) { const q = clamp(j + k, 0, H - 1); s += rowW[q]; c++; } sm[j] = s / c; } rowW = sm;
    CITY.rowW = rowW;
  }
  // all water
  g.fillStyle = '#fff'; g.beginPath(); for (let i = 0; i < 1; i++); g.closePath();
  const water = new Uint8Array(dn);
  clear(); draw(null, ['water']); const w2 = grab(); for (let i = 0; i < water.length; i++) if (w2[i] > 127) water[i] = 255;
  // green layers
  clear(); draw(null, ['park']); const park = grab();
  clear(); draw(null, ['forest']); const forest = grab();
  clear(); draw(null, ['sand', 'beach', 'pier', 'sport']); const sand = grab();
  clear(); draw(null, ['lu:industrial', 'lu:railway', 'lu:garages', 'lu:construction', 'lu:brownfield', 'parking']); const ind = grab();
  clear(); draw(null, ['lu:residential', 'lu:allotments', 'lu:religious', 'cemetery', 'wetland', 'grassland', 'scrub', 'lu:education']); const res = grab();
  // occupancy: R = buildings, G = roads
  clear(); g.globalCompositeOperation = 'lighter'; g.fillStyle = '#f00';
  for (const t of tiles) for (const b of t.b) { const p = decode(b, 10); if (p.length < 3) continue; g.beginPath(); ring(p); g.fill(); }
  g.strokeStyle = '#0f0'; g.lineJoin = 'round';
  for (const t of tiles) for (const h of t.h) { const sp = ROADW[h[0]]; if (!sp || sp[1] === 'r') continue; const p = decode(h, 9); if (p.length < 2) continue; g.lineWidth = Math.max(sp[0] + (sp[1] === 'v' ? 4 : 0), 3.6) / LC.px; g.beginPath(); g.moveTo(X(p[0].x), Z(p[0].z)); for (let i = 1; i < p.length; i++) g.lineTo(X(p[i].x), Z(p[i].z)); g.stroke(); }
  const dB = g.getImageData(0, 0, W, H).data, occ = new Uint8Array(W * H);
  for (let i = 0; i < occ.length; i++) occ[i] = (dB[i * 4] > 100 ? 1 : 0) | (dB[i * 4 + 1] > 100 ? 2 : 0);
  // textures (RGBA); soften the water mask one pixel so shorelines are smooth
  const mk = (a, b, c, al) => { const d = new Uint8Array(W * H * 4); for (let i = 0; i < W * H; i++) { d[i * 4] = a[i]; d[i * 4 + 1] = b[i]; d[i * 4 + 2] = c[i]; d[i * 4 + 3] = al ? al[i] : 255; }
    const t = new THREE.DataTexture(d, W, H, THREE.RGBAFormat); t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.anisotropy = 4; t.needsUpdate = true; return t; };
  // built-up density (box blur of the building raster) -> unbuilt land turns into lawn / scrub instead of bare paving
  const wild = new Uint8Array(W * H), tmp = new Uint16Array(W * H), R = 11;
  for (let j = 0; j < H; j++) { let sum = 0; const o = j * W; for (let i = -R; i <= R; i++) sum += (occ[o + clamp(i, 0, W - 1)] & 1); for (let i = 0; i < W; i++) { tmp[o + i] = sum; sum += (occ[o + Math.min(i + R + 1, W - 1)] & 1) - (occ[o + Math.max(i - R, 0)] & 1); } }
  for (let i = 0; i < W; i++) { let sum = 0; for (let j = -R; j <= R; j++) sum += tmp[clamp(j, 0, H - 1) * W + i]; for (let j = 0; j < H; j++) { const dens = sum / ((2 * R + 1) * (2 * R + 1)); const k = j * W + i; wild[k] = clamp((0.16 - dens) / 0.12, 0, 1) * 255; sum += tmp[Math.min(j + R + 1, H - 1) * W + i] - tmp[Math.max(j - R, 0) * W + i]; } }
  for (let k = 0; k < W * H; k++) { if (wild[k] > res[k]) res[k] = wild[k]; if (water[k] > 127 || (occ[k] & 3)) wild[k] = 0; }
  // contact darkening: blurred building mask (alpha of uLC1) darkens ground & asphalt next to walls
  const ao = new Uint8Array(W * H), tmp2 = new Uint16Array(W * H), RA = 3;
  for (let j = 0; j < H; j++) { const o = j * W; let sum = 0; for (let i = -RA; i <= RA; i++) sum += (occ[o + clamp(i, 0, W - 1)] & 1); for (let i = 0; i < W; i++) { tmp2[o + i] = sum; sum += (occ[o + Math.min(i + RA + 1, W - 1)] & 1) - (occ[o + Math.max(i - RA, 0)] & 1); } }
  for (let i = 0; i < W; i++) { let sum = 0; for (let j = -RA; j <= RA; j++) sum += tmp2[clamp(j, 0, H - 1) * W + i]; for (let j = 0; j < H; j++) { ao[j * W + i] = Math.min(255, sum * 255 / ((2 * RA + 1) * (2 * RA + 1)) * 1.3); sum += tmp2[Math.min(j + RA + 1, H - 1) * W + i] - tmp2[Math.max(j - RA, 0) * W + i]; } }
  LCD = { water, park, forest, sand, ind, res, occ, wild, ao };
  SH.MASK.uLC1.value = mk(water, park, forest, ao); SH.MASK.uLC2.value = mk(sand, ind, res); CITY.lc2 = SH.MASK.uLC2.value;
  SH.MASK.uLCBox.value.set(LC.x0, LC.z0, LC.w, LC.h);
  CITY.lc = LCD;
}

function bakeHeights() {
  const { W, H } = LC, cv = document.createElement('canvas'); cv.width = W; cv.height = H; const g = cv.getContext('2d', { willReadFrequently: true });
  g.fillStyle = '#000'; g.fillRect(0, 0, W, H); g.globalCompositeOperation = 'lighten';
  const X = x => (x - LC.x0) / LC.px, Z = z => (z - LC.z0) / LC.px;
  const list = CITY.shadowList.slice().sort((a, b) => a[1] - b[1]);
  for (const [ring, h] of list) { const v = Math.min(255, Math.round(h / 480 * 255)); g.fillStyle = `rgb(${v},0,0)`; g.beginPath(); g.moveTo(X(ring[0].x), Z(ring[0].z)); for (let i = 1; i < ring.length; i++) g.lineTo(X(ring[i].x), Z(ring[i].z)); g.closePath(); g.fill(); }
  const d = g.getImageData(0, 0, W, H).data, t = CITY.lc2, td = t.image.data;
  for (let i = 0; i < W * H; i++) td[i * 4 + 3] = d[i * 4];
  t.needsUpdate = true; CITY.shadowList = [];
}

/* ---------------------------------------------------------------- terrain mesh */
function buildTerrain(scene) {
  const mat = SH.terrainMaterial();
  const make = (x0, x1, z0, z1, nx, nz, skip) => {
    const P = [], Nn = [], I = [], idx = new Int32Array((nx + 1) * (nz + 1)).fill(-1);
    const hl = (i, j) => landH(x0 + (x1 - x0) * i / nx, z0 + (z1 - z0) * j / nz);
    let vc = 0;
    for (let j = 0; j <= nz; j++) for (let i = 0; i <= nx; i++) {
      const x = x0 + (x1 - x0) * i / nx, z = z0 + (z1 - z0) * j / nz;
      const inSkip = skip && x > skip[0] + 1 && x < skip[1] - 1 && z > skip[2] + 1 && z < skip[3] - 1;
      let h = landH(x, z);
      if (waterAt(x, z)) h = -2.4;
      P.push(x, h, z);
      const dx = (landH(x + 6, z) - landH(x - 6, z)) / 12, dz = (landH(x, z + 6) - landH(x, z - 6)) / 12, l = Math.hypot(dx, 1, dz);
      Nn.push(-dx / l, 1 / l, -dz / l);
      idx[j * (nx + 1) + i] = vc++;
    }
    for (let j = 0; j < nz; j++) for (let i = 0; i < nx; i++) {
      if (skip) { const cx = x0 + (x1 - x0) * (i + .5) / nx, cz = z0 + (z1 - z0) * (j + .5) / nz; if (cx > skip[0] && cx < skip[1] && cz > skip[2] && cz < skip[3]) continue; }
      const a = idx[j * (nx + 1) + i], b = a + 1, c = a + (nx + 1), d = c + 1;
      I.push(a, c, b, b, c, d);
    }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(Nn, 3)); g.setIndex(I);
    g.computeBoundingSphere(); const m = new THREE.Mesh(g, mat); m.frustumCulled = false; scene.add(m); return m;
  };
  const inner = make(LC.x0, LC.x0 + LC.w, LC.z0, LC.z0 + LC.h, Math.round(LC.w / 28), Math.round(LC.h / 28), null);
  const outer = make(-24000, 24000, -24000, 24000, 96, 96, [LC.x0 - 1, LC.x0 + LC.w + 1, LC.z0 - 1, LC.z0 + LC.h + 1]);
  outer.position.y = -0.4;
  return { inner, outer };
}

/* ---------------------------------------------------------------- geometry buffers for "building-material" meshes */
class BBuf {
  constructor() { this.P = []; this.W = []; this.C = []; this.F = []; this.I = []; this.vc = 0; }
  vert(x, y, z, u, v, seed, H, c, kind, fh, lit) { this.P.push(x, y, z); this.W.push(u, v, seed, H); this.C.push(c[0], c[1], c[2]); this.F.push(kind, fh, lit); return this.vc++; }
  wall(ax, az, bx, bz, ya, yb, top, vmin, cells, seed, c, kind, fh, lit) {
    const H = top - vmin, v0 = this.vc;
    this.vert(ax, ya, az, 0, ya - vmin, seed, H, c, kind, fh, lit); this.vert(bx, yb, bz, cells, yb - vmin, seed, H, c, kind, fh, lit);
    this.vert(bx, top, bz, cells, top - vmin, seed, H, c, kind, fh, lit); this.vert(ax, top, az, 0, top - vmin, seed, H, c, kind, fh, lit);
    this.I.push(v0, v0 + 1, v0 + 2, v0, v0 + 2, v0 + 3);
  }
  tri(a, b, c3, seed, H, c, kind, fh, lit) { const v0 = this.vc; for (const p of [a, b, c3]) this.vert(p[0], p[1], p[2], 0, H, seed, H, c, kind, fh, lit); this.I.push(v0, v0 + 1, v0 + 2); }
  box(cx, cz, w, d, y0, y1, yaw, seed, c, kind, lit = 0, fh = 3, cw = 3) {
    const co = Math.cos(yaw), si = Math.sin(yaw), hw = w / 2, hd = d / 2;
    const q = [[-hw, -hd], [hw, -hd], [hw, hd], [-hw, hd]].map(p => [cx + p[0] * co - p[1] * si, cz + p[0] * si + p[1] * co]);
    for (let i = 0; i < 4; i++) { const a = q[i], b = q[(i + 1) % 4]; this.wall(a[0], a[1], b[0], b[1], y0, y0, y1, y0, Math.max(1, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) / cw)), seed, c, kind, fh, lit); }
    const v0 = this.vc; for (const p of q) this.vert(p[0], y1, p[1], 0, y1 - y0, seed, y1 - y0, c, kind, fh, lit); this.I.push(v0, v0 + 1, v0 + 2, v0, v0 + 2, v0 + 3);
  }
  mesh() {
    if (!this.vc) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.P, 3)); g.setAttribute('aWall', new THREE.Float32BufferAttribute(this.W, 4));
    g.setAttribute('aColor', new THREE.Float32BufferAttribute(this.C, 3)); g.setAttribute('aInfo', new THREE.Float32BufferAttribute(this.F, 3));
    g.setIndex(this.vc > 65000 ? new THREE.Uint32BufferAttribute(this.I, 1) : new THREE.Uint16BufferAttribute(this.I, 1));
    g.computeBoundingSphere(); CITY.stats.tris += this.I.length / 3;
    return new THREE.Mesh(g, BMAT);
  }
}
let BMAT = null;

/* ---------------------------------------------------------------- buildings */
const FH = [3.7, 2.8, 3.6, 4.6, 3.0, 5.0, 3, 3], CW = [3.1, 2.7, 1.6, 5.0, 3.3, 4.2, 3, 3];
const PAL = {
  0: [[.62, .52, .34], [.62, .44, .24], [.58, .30, .22], [.66, .64, .56], [.47, .54, .42], [.50, .22, .16], [.68, .58, .40], [.55, .50, .44]],
  1: [[.50, .48, .44], [.58, .57, .54], [.46, .50, .55], [.52, .36, .30], [.60, .56, .46], [.42, .44, .46], [.55, .60, .60]],
  2: [[.10, .15, .22], [.13, .19, .26], [.18, .22, .27], [.08, .12, .16]],
  3: [[.38, .36, .34], [.30, .32, .35], [.40, .30, .24], [.45, .45, .42]],
  4: [[.62, .58, .48], [.60, .52, .30], [.52, .46, .40], [.64, .62, .60], [.50, .56, .46]],
  5: [[.70, .68, .60], [.62, .62, .66], [.64, .58, .44]],
};
const NAMED = { white: [.8, .8, .78], yellow: [.7, .6, .28], red: [.5, .2, .15], brown: [.4, .27, .18], grey: [.5, .5, .5], gray: [.5, .5, .5], beige: [.65, .58, .42], green: [.4, .5, .38], blue: [.4, .5, .65], pink: [.65, .45, .45], orange: [.65, .4, .2] };
function parseCol(s) { if (!s) return null; s = s.toLowerCase(); if (NAMED[s]) return NAMED[s]; if (/^#[0-9a-f]{6}$/.test(s)) { const c = new THREE.Color(s); return [c.r * 1, c.g * 1, c.b * 1]; } return null; }
function lmLit(cx, cz) { for (const l of CITY.landmarks) if (l.r > 0 && Math.hypot(cx - l.x, cz - l.z) < l.r) return l; return null; }

function ringArea(r) { let a = 0; for (let i = 0; i < r.length; i++) { const p = r[i], q = r[(i + 1) % r.length]; a += p.x * q.z - q.x * p.z; } return a / 2; }

function buildBuildings(tile, domes) {
  const B = new BBuf();
  for (const b of tile.b) {
    let ring = decode(b, 10); const cl = []; for (const q of ring) { const l = cl[cl.length - 1]; if (!l || Math.hypot(q.x - l.x, q.z - l.z) > 0.25) cl.push(q); } ring = cl;
    if (ring.length < 3) continue;
    const area0 = ringArea(ring), area = Math.abs(area0); if (area < 8) continue;
    const bt = b[2], amen = b[3], sy = b[4], rs = b[5];
    const id = ++CITY.stats.buildings, r = hash(id);
    let H = b[0] / 10; const lv = b[1] / 10;
    if (!(H > 0)) H = lv > 0 ? lv * 3.1 + 1.2 : NaN;
    let cx = 0, cz = 0; for (const p of ring) { cx += p.x; cz += p.z; } cx /= ring.length; cz /= ring.length;
    // kind
    let kind = 0;
    if (/^(church|cathedral|chapel|monastery|temple|synagogue|mosque)/.test(bt) || amen === 'place_of_worship') kind = 5;
    else if (/^(industrial|warehouse|factory|garage|garages|shed|hangar|service|roof|carport|parking|storage_tank|greenhouse|barn|stable|transformer_tower|kiosk|retail_shed|container)/.test(bt)) kind = 3;
    else if (/^(house|detached|semidetached_house|bungalow|cabin|farm|hut|terrace|villa)/.test(bt)) kind = 4;
    if (!(H > 0)) {
      if (kind === 3) H = 4 + r * 5; else if (kind === 4) H = 5 + r * 3; else if (kind === 5) H = 14 + r * 8;
      else H = (area < 90 ? 4 + r * 3 : area < 220 ? 8 + r * 6 : area < 600 ? 13 + r * 12 : area < 1500 ? 18 + r * 14 : 20 + r * 18) * HMUL;  // no height tag at all: a guess from the footprint
    }
    H = clamp(H, 3, HMAX);
    if (kind === 0) {
      const apt = /^(apartments|residential|dormitory)/.test(bt);
      if ((H >= 48 && !(sy && sy < 1950)) || (/^(office|commercial|hotel|retail|skyscraper)/.test(bt) && H >= 28 && !(sy && sy < 1950)) || (sy >= 1985 && H >= 30 && !apt)) kind = 2;
      else if (apt && (lv >= 5 || H >= 15) && (!sy || sy >= 1955 || r < .6)) kind = 1;
      else if (sy && sy < 1945) kind = 0;
      else if (H >= 14 && area > 500 && r < 0.40 && !/^(public|civic|school|university|hospital|government)/.test(bt)) kind = 1;
      else if (H < 7 && area < 260) kind = 4;
    }
    const lm = lmLit(cx, cz);
    const pal = (kind === 0 && STYLE.pal0) || (kind === 1 && STYLE.pal1) || PAL[kind] || PAL[0];
    let col = parseCol(b[8]) || pal[Math.floor(hash(id * 3.1) * pal.length)];
    const br = 0.85 + hash(id * 7.7) * 0.3; col = [col[0] * br, col[1] * br, col[2] * br];
    // roof colour + shape
    let roofCol = [.14, .135, .13].map(v => v * (.7 + .7 * hash(id * 1.9)));
    let pitched = false;
    const rc = parseCol(b[9]);
    if (kind === 4 || (kind === 0 && H < 22 && area < 1100 && ring.length <= 12 && hash(id * 2.3) < STYLE.pitched) || /^(gabled|hipped|pitched|dome|pyramidal)/.test(rs)) pitched = true;
    if (kind === 2 || kind === 1 || kind === 3 && area > 700) pitched = false;
    if (pitched) { const pr = hash(id * 4.4); roofCol = rc || (STYLE.roofs ? STYLE.roofs[Math.floor(pr * STYLE.roofs.length)] : pr < .4 ? [.36, .12, .09] : pr < .7 ? [.20, .22, .24] : pr < .85 ? [.30, .38, .30] : [.45, .35, .28]); }
    else roofCol = rc || (kind === 1 ? [.10, .10, .11] : kind === 2 ? [.17, .18, .2] : hash(id * 8.1) < .22 ? [.30, .11, .08] : hash(id * 8.1) < .4 ? [.14, .22, .16] : roofCol);
    const withDome = kind === 5 && DOMES !== 'none' && (lm ? true : hash(id * 5.9) < STYLE.domeP);
    if (kind === 5) { roofCol = rc || (hash(id) < .55 ? [.12, .30, .22] : [.34, .34, .38]); if (!withDome && area < 900 && ring.length <= 12) pitched = true; }
    // terrain
    let gmin = 1e9, gmax = -1e9; const gy = ring.map(p => { const h = landH(p.x, p.z); gmin = Math.min(gmin, h); gmax = Math.max(gmax, h); return h; });
    const mh = b[7] / 10 || 0;
    const top = gmax + H, vmin = gmin;
    const lit = lm && (kind === 5 || area > 500 || lm.big) ? 1 : 0;
    const sgn = area0 > 0 ? 1 : -1;
    if (area > 25) CITY.shadowList.push([ring, top - gmin]);
    const fh = FH[kind], cw = CW[kind];
    for (let i = 0; i < ring.length; i++) {
      const a = ring[i], c2 = ring[(i + 1) % ring.length], len = Math.hypot(c2.x - a.x, c2.z - a.z); if (len < 0.4) continue;
      B.wall(a.x, a.z, c2.x, c2.z, Math.max(gy[i] - 1.4, mh > 0 ? gmin + mh : -99), Math.max(gy[(i + 1) % ring.length] - 1.4, mh > 0 ? gmin + mh : -99), top, vmin, Math.max(1, Math.round(len / cw)), id + (i % 97) * 0.01, col, kind, fh, lit);
    }
    // roof
    if (pitched && area < 1800) {
      // oriented bounding box via principal axis
      let sxx = 0, szz = 0, sxz = 0; for (const p of ring) { const dx = p.x - cx, dz = p.z - cz; sxx += dx * dx; szz += dz * dz; sxz += dx * dz; }
      const ang = 0.5 * Math.atan2(2 * sxz, sxx - szz), ca = Math.cos(ang), sa = Math.sin(ang);
      let u0 = 1e9, u1 = -1e9, v0 = 1e9, v1 = -1e9; for (const p of ring) { const u = (p.x - cx) * ca + (p.z - cz) * sa, v = -(p.x - cx) * sa + (p.z - cz) * ca; u0 = Math.min(u0, u); u1 = Math.max(u1, u); v0 = Math.min(v0, v); v1 = Math.max(v1, v); }
      const Lu = u1 - u0, Lv = v1 - v0;
      if (area / (Lu * Lv) > 0.72) {
        const rh = clamp(Math.min(Lu, Lv) * 0.28, 1.2, 5.5), halfRidge = Math.max(0, Math.abs(Lu - Lv) / 2 - Math.min(Lu, Lv) * .1);
        const along = Lu >= Lv, mu = (u0 + u1) / 2, mv = (v0 + v1) / 2;
        const wp = (u, v) => [cx + u * ca - v * sa, cz + u * sa + v * ca];
        const r1 = along ? wp(mu - halfRidge, mv) : wp(mu, mv - halfRidge), r2 = along ? wp(mu + halfRidge, mv) : wp(mu, mv + halfRidge);
        for (let i = 0; i < ring.length; i++) {
          const a = ring[i], c2 = ring[(i + 1) % ring.length];
          const mx = (a.x + c2.x) / 2, mz = (a.z + c2.z) / 2;
          const ex = r2[0] - r1[0], ez = r2[1] - r1[1], el = ex * ex + ez * ez || 1, t = clamp(((mx - r1[0]) * ex + (mz - r1[1]) * ez) / el, 0, 1);
          B.tri([a.x, top, a.z], [c2.x, top, c2.z], [r1[0] + ex * t, top + rh, r1[1] + ez * t], id, H, roofCol, kind, fh, 0);
        }
      } else pitched = false;
    }
    if (!pitched) {
      let tri; try { tri = THREE.ShapeUtils.triangulateShape(ring.map(p => new THREE.Vector2(p.x, p.z)), []); } catch (e) { tri = []; }
      const v0 = B.vc; for (const p of ring) B.vert(p.x, top, p.z, 0, H, id, H, roofCol, kind, fh, lit);
      for (const f of tri) B.I.push(v0 + f[0], v0 + f[1], v0 + f[2]);
      // roof furniture: lift machine room / water tank on larger flat roofs
      if (area > 380 && kind !== 5 && hash(id * 9.3) < .5) {
        const bx = cx, bz = cz; let inside = false; { let c = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const a = ring[i], b2 = ring[j]; if ((a.z > bz) !== (b2.z > bz) && bx < (b2.x - a.x) * (bz - a.z) / (b2.z - a.z) + a.x) c = !c; } inside = c; }
        if (inside) B.box(bx, bz, 3 + hash(id) * 4, 3 + hash(id * 1.7) * 3, top, top + 2.2 + hash(id * 2.2) * 1.6, ang0(id), id, [.30, .30, .31], 6);
      }
    }
    if (area > 70 && H >= 6) CITY.bsites.push([cx, top, cz]);
    if (H > 50 && area > 150) CITY.beacons.push([cx, top + 1.5, cz, r]);
    if (kind === 5 && withDome) { // domes: gold/blue (orthodox), green copper, grey lead (mosques, cathedrals)
      let ci;
      if (DOMES === 'gold') { const gold = lm ? lm.dome !== 'blue' : hash(id * 5.5) < .7; ci = gold ? 0 : (hash(id) < .5 ? 1 : 2); }
      else if (DOMES === 'copper') ci = lm && lm.dome === 'lead' ? 3 : hash(id) < .75 ? 2 : 3;
      else ci = 3;
      const rr = clamp(Math.sqrt(area) * 0.16, 2.2, 8.5);
      domes.push([cx, top + (pitched ? 3 : 0.3), cz, rr, ci]);
      if (area > 330) for (let q = 0; q < 4; q++) { const sx = q & 1 ? 1 : -1, sz = q & 2 ? 1 : -1; const p = ring.reduce((best, pp) => (pp.x - cx) * sx + (pp.z - cz) * sz > (best.x - cx) * sx + (best.z - cz) * sz ? pp : best, ring[0]); domes.push([cx + (p.x - cx) * .7, top + 0.3, cz + (p.z - cz) * .7, rr * .45, ci === 0 ? 0 : ci === 2 ? 2 : ci === 3 ? 3 : 1]); }
    }
  }
  return B;
}
const ang0 = id => hash(id * 6.1) * 3;

/* ---------------------------------------------------------------- roads, bridges, lamps */
const ROADW = {
  motorway: [18, 'v'], motorway_link: [8, 'v'], trunk: [16, 'v'], trunk_link: [8, 'v'], primary: [14, 'v'], primary_link: [7, 'v'], secondary: [11.5, 'v'], secondary_link: [6.5, 'v'],
  tertiary: [9, 'v'], tertiary_link: [6, 'v'], unclassified: [6.5, 'v'], residential: [6.4, 'v'], living_street: [5.2, 'v'], road: [6, 'v'],
  service: [3.8, 's'], pedestrian: [5, 'p'], footway: [2, 'p'], path: [1.5, 'p'], cycleway: [2.4, 'p'], steps: [2, 'p'], track: [3.2, 'p'],
  'rw:tram': [3.2, 'r'], 'rw:rail': [3.4, 'r'], 'rw:light_rail': [3.2, 'r'], 'rw:subway': [3.2, 'r'], 'rw:funicular': [2.6, 'r'],
};
function densify(pts, maxLen) {
  const out = [pts[0]]; const cum = [0];
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1], b = pts[i], l = Math.hypot(b.x - a.x, b.z - a.z), n = Math.max(1, Math.ceil(l / maxLen));
    for (let k = 1; k <= n; k++) { const t = k / n; out.push({ x: a.x + (b.x - a.x) * t, z: a.z + (b.z - a.z) * t }); cum.push(cum[cum.length - 1] + l / n); }
  }
  return { pts: out, cum };
}
function ribbon(A, pts, cum, width, frac, off) {
  const n = pts.length, v0 = A.vc, hw = width / 2;
  const dirs = []; for (let i = 0; i < n - 1; i++) { const dx = pts[i + 1].x - pts[i].x, dz = pts[i + 1].z - pts[i].z, l = Math.hypot(dx, dz) || 1; dirs.push([dx / l, dz / l]); }
  for (let i = 0; i < n; i++) {
    const a = dirs[Math.max(0, i - 1)], b = dirs[Math.min(n - 2, i)];
    let tx = a[0] + b[0], tz = a[1] + b[1]; const tl = Math.hypot(tx, tz) || 1; tx /= tl; tz /= tl;
    const nx = -tz, nz = tx; const cosh = Math.max(nx * -b[1] + nz * b[0], 0.5), m = Math.min(1 / cosh, 2) * hw;
    for (const sd of [-1, 1]) { A.P.push(pts[i].x + nx * m * sd, pts[i].y + off, pts[i].z + nz * m * sd); A.R.push(cum[i], sd, frac, width * frac); }
    A.vc += 2;
  }
  for (let i = 0; i < n - 1; i++) { const k = v0 + i * 2; A.I.push(k, k + 1, k + 2, k + 1, k + 3, k + 2); }
}
const newA = () => ({ P: [], R: [], I: [], vc: 0 });
function ribMesh(A, mat, order) {
  if (!A.vc) return null;
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(A.P, 3)); g.setAttribute('aRoad', new THREE.Float32BufferAttribute(A.R, 4));
  g.setIndex(A.vc > 65000 ? new THREE.Uint32BufferAttribute(A.I, 1) : new THREE.Uint16BufferAttribute(A.I, 1)); g.computeBoundingSphere();
  const m = new THREE.Mesh(g, mat); m.renderOrder = order; CITY.stats.tris += A.I.length / 3; return m;
}
let RMAT = null;
function glowArr(L) { return L; }

function buildRoads(tile, grp, bridges) {
  const pave = newA(), asph = newA(), rail = newA(), glow = newA(); const lamps = [], poles = [];
  const trees = [];
  for (const h of tile.h) {
    const cls = h[0], spec = ROADW[cls]; if (!spec) continue;
    if (h[3]) continue;                          // tunnels are underground
    const lay = h[1], br = h[2]; if (lay < 0 && !br) continue;
    const raw = decode(h, 9); if (raw.length < 2) continue;
    let w = spec[0]; const kindR = spec[1];
    if (h[4] && kindR === 'v') w = Math.max(w, h[4] * 3.1);
    if (h[5] && kindR !== 'r') w = Math.max(w, h[5] / 10);
    const { pts, cum } = densify(raw, kindR === 'r' ? 40 : 24); const L = cum[cum.length - 1]; if (L < 3) continue;
    // height profile
    for (const p of pts) p.y = landH(p.x, p.z);
    let overWater = false;
    if (br) {
      const g0 = pts[0].y, g1 = pts[pts.length - 1].y; overWater = waterAt(pts[pts.length >> 1].x, pts[pts.length >> 1].z) || waterAt(pts[pts.length >> 2].x, pts[pts.length >> 2].z);
      const deck = Math.max(g0, g1) + (overWater ? 8.5 : 5.2) + 1.6 * Math.max(lay - 1, 0), ramp = Math.min(L * 0.32, 130);
      for (let i = 0; i < pts.length; i++) { const f = sstep(0, ramp, Math.min(cum[i], L - cum[i])); pts[i].y = pts[i].y + (deck - pts[i].y) * f; }
    }
    const rec = { cls, w, kind: kindR, pts, cum, len: L, br: !!br, name: h[6] };
    CITY.roads.push(rec);
    const yo = 0.14 + (CITY.roads.length % 16) * 0.004;
    if (kindR === 'r') { ribbon(rail, pts, cum, w + 1.4, 1, yo + .02); continue; }
    if (kindR === 'p') { ribbon(pave, pts, cum, w, 1, yo); }
    else {
      const sw = kindR === 's' ? 0 : (w >= 8 ? 4.6 : 3.2);
      if (sw) ribbon(pave, pts, cum, w + sw, w / (w + sw), yo - .04);
      ribbon(asph, pts, cum, w, 1, yo + .03);
      if (w >= 6) ribbon(glow, pts, cum, w + 22, w / (w + 22), yo + .3);
    }
    // lamps
    if (kindR === 'v' || cls === 'pedestrian') {
      const ped = cls === 'pedestrian', spacing = 34;
      for (let k = 0, s = spacing / 2; s < L; s += spacing, k++) {
        let i = 1; while (i < cum.length - 1 && cum[i] < s) i++;
        const a = pts[i - 1], b = pts[i], l = (cum[i] - cum[i - 1]) || 1, t = (s - cum[i - 1]) / l, dx = (b.x - a.x) / l, dz = (b.z - a.z) / l;
        const px = a.x + (b.x - a.x) * t, pz = a.z + (b.z - a.z) * t, py = a.y + (b.y - a.y) * t;
        const side = (k % 2 ? 1 : -1) * (ped ? 0 : w / 2 + 0.9);
        const x = px - dz * side, z = pz + dx * side;
        if (ped) lamps.push([x, py + 4.2, z, 1.9, 1.35, .8, 0, 1.3]); else { lamps.push([x, py + 7.4, z, 3.8, 1.75, .56, 0, 2.1]); poles.push(x, py, z, x, py + 7.2, z); }
        // street trees between lamps
        if (!ped && kindR === 'v' && w >= 6 && k % 1 === 0 && hash(x * .13 + z * .71) < .62) { const off = -Math.sign(side) * (w / 2 + 1.7), tx = px - dz * off + dx * 11, tz = pz + dx * off + dz * 11; trees.push([tx, tz, 0.8]); }
      }
    }
    if (br) bridges.push(rec);
  }
  const mk = (A, mat, order) => { const m = ribMesh(A, mat, order); if (m) grp.add(m); };
  mk(pave, RMAT[0], 1); mk(asph, RMAT[1], 2); mk(rail, RMAT[3], 3); mk(glow, RMAT[2], 5);
  return { lamps, poles, trees };
}

function buildBridgeStructures(bridges, B) {
  const col = [.34, .34, .35];
  for (const r of bridges) {
    const { pts, cum, w } = r; const L = r.len, hw = w / 2 + 1.0;
    for (let i = 0; i < pts.length - 1; i++) {
      const a = pts[i], b = pts[i + 1], dx = b.x - a.x, dz = b.z - a.z, l = Math.hypot(dx, dz) || 1, nx = -dz / l, nz = dx / l;
      const gA = landH(a.x, a.z), gB = landH(b.x, b.z);
      for (const sd of [-1, 1]) { // girder fascia on each side
        const ax = a.x + nx * hw * sd, az = a.z + nz * hw * sd, bx = b.x + nx * hw * sd, bz = b.z + nz * hw * sd;
        B.wall(ax, az, bx, bz, a.y - 1.6 + 0.1, b.y - 1.6 + 0.1, Math.max(a.y, b.y) + 0.9, a.y - 1.6, 1, 77, col, 6, 3, 0);
      }
      // piers over water or high spans
      if (cum[i] % 48 < cum[i + 1] - cum[i] && a.y - gA > 3.5) {
        const hP = a.y - 1.0 - (waterAt(a.x, a.z) ? -2 : gA);
        B.box(a.x, a.z, 2.2, hw * 2 * .55, waterAt(a.x, a.z) ? -2.4 : gA - 0.3, a.y - 1.4, Math.atan2(dz, dx) * -1 + Math.PI / 2 * 0, 78, [.30, .30, .31], 6);
      }
    }
  }
}

/* ---------------------------------------------------------------- instanced helpers */
function mergeParts(parts) { // parts: [{g, m:Matrix4, part, shade}] -> merged non-indexed geometry with aPart
  const P = [], Pa = [];
  for (const { g, m, part, shade } of parts) {
    const ng = g.index ? g.toNonIndexed() : g.clone(); ng.applyMatrix4(m); const pos = ng.attributes.position.array;
    for (let i = 0; i < pos.length; i += 3) { P.push(pos[i], pos[i + 1], pos[i + 2]); Pa.push(part, shade ? shade(pos[i + 1]) : 0.5, 0); }
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('aPart', new THREE.Float32BufferAttribute(Pa, 3)); return g;
}
function instanced(base, N, mat, center, radius) {
  const g = new THREE.InstancedBufferGeometry(); g.index = base.index; g.attributes.position = base.attributes.position; g.attributes.aPart = base.attributes.aPart;
  g.setAttribute('aPos', new THREE.InstancedBufferAttribute(new Float32Array(N * 4), 4)); g.setAttribute('aSc', new THREE.InstancedBufferAttribute(new Float32Array(N * 4), 4)); g.setAttribute('aCol', new THREE.InstancedBufferAttribute(new Float32Array(N * 3), 3));
  g.instanceCount = N; g.boundingSphere = new THREE.Sphere(center || new THREE.Vector3(), radius || 1e5);
  const m = new THREE.Mesh(g, mat); m.frustumCulled = true; return m;
}
let TREE_GEOS = null, DOME_GEO = null, TMAT = null, DMAT = null;
function initInst() {
  const I4 = new THREE.Matrix4(), mat = (sx, sy, sz, tx, ty, tz) => new THREE.Matrix4().compose(new THREE.Vector3(tx, ty, tz), new THREE.Quaternion(), new THREE.Vector3(sx, sy, sz));
  const trunk = (h, r0, r1) => new THREE.CylinderGeometry(r0, r1, h, 5, 1, true).translate(0, h / 2, 0);
  const ico = r => new THREE.IcosahedronGeometry(r, 0), cone = (r, h, seg = 7) => new THREE.ConeGeometry(r, h, seg, 1, true);
  const sh = (y0, y1) => y => clamp((y - y0) / (y1 - y0), 0, 1);
  TREE_GEOS = [
    // 0: round broadleaf, three lumps
    mergeParts([{ g: trunk(.42, .035, .06), m: I4, part: 0, shade: () => .5 }, { g: ico(.5), m: mat(1, .85, 1, 0, .66, 0), part: 1, shade: sh(.25, 1.05) },
      { g: ico(.34), m: mat(1, .9, 1, .26, .52, .12), part: 1, shade: sh(.25, 1.05) }, { g: ico(.3), m: mat(1, .9, 1, -.2, .84, -.12), part: 1, shade: sh(.25, 1.05) }]),
    // 1: conifer, three stacked cones
    mergeParts([{ g: trunk(.2, .03, .045), m: I4, part: 0, shade: () => .5 }, { g: cone(.5, .46), m: mat(1, 1, 1, 0, .35, 0), part: 2, shade: sh(.1, .6) },
      { g: cone(.37, .42), m: mat(1, 1, 1, 0, .57, 0), part: 2, shade: sh(.35, .8) }, { g: cone(.24, .38), m: mat(1, 1, 1, 0, .81, 0), part: 2, shade: sh(.6, 1.0) }]),
    // 2: tall oval (poplar / linden)
    mergeParts([{ g: trunk(.3, .03, .05), m: I4, part: 0, shade: () => .5 }, { g: ico(.5), m: mat(.62, 1.0, .62, 0, .62, 0), part: 1, shade: sh(.1, 1.1) }, { g: ico(.3), m: mat(.7, .8, .7, .06, .96, -.04), part: 1, shade: sh(.1, 1.1) }]),
    // 3: broad umbrella (plane / maple street tree)
    mergeParts([{ g: trunk(.5, .04, .07), m: I4, part: 0, shade: () => .5 }, { g: ico(.5), m: mat(1.2, .5, 1.2, 0, .68, 0), part: 1, shade: sh(.4, .95) }, { g: ico(.32), m: mat(1, .6, 1, .32, .6, -.2), part: 1, shade: sh(.4, .95) }]),
  ];
  const sph = new THREE.SphereGeometry(1, 10, 6, 0, Math.PI * 2, 0, Math.PI * .62).translate(0, 1.4, 0);
  const drum = new THREE.CylinderGeometry(.78, .85, 1.5, 8, 1, true).translate(0, .75, 0);
  const spire = new THREE.ConeGeometry(.09, 1.6, 4).translate(0, 3.4, 0);
  DOME_GEO = mergeParts([{ g: sph, m: new THREE.Matrix4(), part: 1 }, { g: drum, m: new THREE.Matrix4(), part: 0 }, { g: spire, m: new THREE.Matrix4(), part: 2 }]);
  TMAT = SH.instMaterial('tree'); DMAT = SH.instMaterial('dome');
}
// per-shape size ranges: [height lo, hi, width lo, hi]
const TREE_SZ = [[6, 11, 3.2, 5.2], [8, 14, 2.6, 4.2], [9, 15, 2.4, 3.8], [5, 8.5, 4.6, 7]];

function buildTrees(tile, extraTrees, bounds) {
  const out = []; // [x, z, scale, conifer probability]
  for (let i = 0, x = 0, z = 0; i + 1 < tile.t.length; i += 2) { x += tile.t[i]; z += tile.t[i + 1]; out.push([x / 10, z / 10, 1, 0.08]); }
  for (const t of extraTrees) out.push([t[0], t[1], t[2], 0]);
  const [bx0, bx1, bz0, bz1] = bounds, rnd = rng(Math.floor(bx0 * 7 + bz0 * 13) + 5);
  const scat = (arr, step, prob, sc, con) => {
    for (let x = bx0; x < bx1; x += step) for (let z = bz0; z < bz1; z += step) {
      const px = x + rnd() * step, pz = z + rnd() * step; if (rnd() > prob) continue;
      const i = Math.floor((px - LC.x0) / LC.px), j = Math.floor((pz - LC.z0) / LC.px); if (i < 0 || j < 0 || i >= LC.W || j >= LC.H) continue;
      const k = j * LC.W + i; if (LCD.water[k] > 60 || LCD.occ[k]) continue;
      if (arr[k] > 127 && (arr !== LCD.wild || !(LCD.ind[k] > 127 || LCD.sand[k] > 127))) out.push([px, pz, sc * (0.8 + rnd() * 0.5), con]);
    }
  };
  scat(LCD.forest, 9, 0.9, 1.15, .42); scat(LCD.park, 17, 0.8, 1.0, .12); scat(LCD.wild, 16, 0.5, 1.0, .2); scat(LCD.res, 28, 0.25, 0.85, .1);
  return out;
}
function treeMeshes(trees, bd, grp) {
  const groups = [[], [], [], []];
  trees.forEach((q, i) => {
    const u = hash(i * 2.17 + q[0] * .031 + q[1] * .017); let k;
    if (u < q[3]) k = 1; else { const v = hash(i * 5.1 + q[1] * .077 + 3.3); k = v < .46 ? 0 : v < .72 ? 2 : 3; }
    groups[k].push(q);
  });
  let n = 0;
  groups.forEach((G, k) => {
    if (!G.length) return;
    const ctr = new THREE.Vector3((bd[0] + bd[1]) / 2, 40, (bd[2] + bd[3]) / 2);
    const m = instanced(TREE_GEOS[k], G.length, TMAT, ctr, Math.hypot(bd[1] - bd[0], bd[3] - bd[2]) / 2 + 100);
    const A = m.geometry.attributes, S = TREE_SZ[k];
    G.forEach((q, i) => {
      const sc = q[2], y = landH(q[0], q[1]), a = hash(i * 3.1 + q[0]), b = hash(i * 5.3 + q[1]), c = hash(i * 7.7 + q[0] * .1 + q[1] * .13);
      const hh = (S[0] + a * (S[1] - S[0])) * sc, ww = (S[2] + b * (S[3] - S[2])) * sc * (0.9 + 0.2 * hash(i * 1.3 + q[1]));
      A.aPos.setXYZW(i, q[0], y - 0.1, q[1], hash(i) * 6.28); A.aSc.setXYZW(i, ww, hh, ww, c);
      // colour variation per tree: slightly warmer / cooler / paler; a few already turning
      const warm = hash(i * 9.1 + q[0]) , aut = k !== 1 && warm > .955;
      if (aut) A.aCol.setXYZ(i, 1.9 + warm * .3, .95 + b * .2, .35); else A.aCol.setXYZ(i, .82 + a * .34 + (warm - .5) * .2, .88 + c * .24, .78 + b * .3 - (warm - .5) * .2);
    });
    m.userData.n = G.length; m.userData.c = new THREE.Vector3((bd[0] + bd[1]) / 2, 0, (bd[2] + bd[3]) / 2); grp.add(m); CITY.treeMeshes.push(m); n += G.length;
  });
  return n;
}

/* ---------------------------------------------------------------- main loader (data -> rasters + terrain -> tiles built nearest-first) */
const tick = ms => new Promise(r => setTimeout(r, ms));
export async function loadCity(scene, cb = {}) {
  initInst(); BMAT = SH.buildingMaterial(); RMAT = [SH.roadMaterial(0), SH.roadMaterial(1), SH.roadMaterial(2), SH.roadMaterial(3)];
  const idx = CITY.index, base = `./data/city/${CITY.id}/`;
  const f0 = cb.focus ? cb.focus() : [0, 0];
  const dRect = (b, f) => Math.hypot(clamp(f[0], b[0], b[1]) - f[0], clamp(f[1], b[2], b[3]) - f[1]);
  const ordered = idx.tiles.slice().sort((a, b) => dRect(a.bounds, f0) - dRect(b.bounds, f0));
  const [wat, ...tiles] = await Promise.all([fetch(base + 'water.json').then(r => r.json()), ...ordered.map(t => fetch(`${base}${t.c}_${t.r}.json`).then(r => r.json()))]);
  cb.status && cb.status(`данные загружены: ${tiles.length} тайлов`);
  CITY.tiles = tiles; CITY.total = tiles.length;
  await tick(0);
  buildLandcover(tiles, wat);
  for (const l of CITY.landmarks) l.y = landH(l.x, l.z);
  const terr = buildTerrain(scene); CITY.terrain = terr;
  cb.terrain && cb.terrain();
  buildMonument(scene);
  await tick(0);
  const queue = tiles.slice();
  let nTrees = 0, nLamps = 0;
  while (queue.length) {
    const f = cb.focus ? cb.focus() : f0; let bi = 0, bd = 1e18;
    queue.forEach((t, i) => { const d = dRect(t.bounds, f); if (d < bd) { bd = d; bi = i; } });
    const t = queue.splice(bi, 1)[0];
    const grp = new THREE.Group(); const bridges = [], domes = [];
    const B = buildBuildings(t, domes);
    const { lamps, poles, trees: st } = buildRoads(t, grp, bridges);
    const BB = new BBuf(); buildBridgeStructures(bridges, BB);
    for (const bm of [B.mesh(), BB.mesh()]) if (bm) { bm.frustumCulled = true; grp.add(bm); }
    if (lamps.length) { const gp = cb.glowPoints(lamps, 1.8, 26); gp.frustumCulled = true; gp.geometry.computeBoundingSphere(); grp.add(gp); nLamps += lamps.length;
      const pg = new THREE.BufferGeometry(); pg.setAttribute('position', new THREE.Float32BufferAttribute(poles, 3)); pg.computeBoundingSphere();
      grp.add(new THREE.LineSegments(pg, new THREE.LineBasicMaterial({ color: 0x0b0f1a, fog: false }))); }
    let trees = buildTrees(t, st, t.bounds); const bd2 = t.bounds;
    for (let i = trees.length - 1; i > 0; i--) { const j = Math.floor(hash(i * 1.37 + bd2[0]) * (i + 1)); const tmp = trees[i]; trees[i] = trees[j]; trees[j] = tmp; }
    trees = trees.slice(0, 7500);
    if (trees.length) nTrees += treeMeshes(trees, bd2, grp);
    if (domes.length) {
      const m = instanced(DOME_GEO, domes.length, DMAT, new THREE.Vector3((bd2[0] + bd2[1]) / 2, 40, (bd2[2] + bd2[3]) / 2), Math.hypot(bd2[1] - bd2[0], bd2[3] - bd2[2]) / 2 + 100); const A = m.geometry.attributes;
      domes.forEach((d, i) => { A.aPos.setXYZW(i, d[0], d[1], d[2], hash(i) * 6); A.aSc.setXYZW(i, d[3], d[3], d[3], hash(i)); const c = d[4] === 0 ? [1.0, .72, .2] : d[4] === 1 ? [.2, .45, .9] : d[4] === 2 ? [.15, .7, .5] : [.62, .66, .74]; A.aCol.setXYZ(i, c[0], c[1], c[2]); });
      grp.add(m);
    }
    scene.add(grp); CITY.tileMeshes.push(grp); CITY.built = CITY.tileMeshes.length;
    CITY.stats.trees = nTrees; CITY.stats.lamps = nLamps;
    cb.progress && cb.progress(CITY.built, tiles.length);
    if (CITY.built === Math.min(3, tiles.length) && cb.firstTiles) cb.firstTiles();
    await tick(10);
  }
  bakeHeights();
  CITY.ready = true; cb.done && cb.done();
  return CITY;
}

function buildMonument(scene) {   // Motherland monument (Kyiv) built from simple solids
  const mon = CITY.landmarks.find(l => l.statue);
  if (!mon) return;
  const B = new BBuf(), c = [.55, .58, .62], y0 = mon.y - 2;
  B.box(mon.x, mon.z, 38, 26, y0, y0 + 38, 0.3, 91, [.5, .5, .52], 7, 1);
  B.box(mon.x, mon.z, 24, 16, y0 + 38, y0 + 72, 0.3, 92, c, 7, 1);   // robe
  B.box(mon.x, mon.z, 15, 10, y0 + 72, y0 + 88, 0.3, 93, c, 7, 1);     // torso
  B.box(mon.x + 1.5, mon.z + .5, 5, 5, y0 + 86, y0 + 93, 0.3, 94, c, 7, 1); // head
  const sx = mon.x + Math.cos(.3) * 3.5, sz = mon.z + Math.sin(.3) * 3.5;
  B.box(sx - 7, sz - 1, 2.2, 2.2, y0 + 82, y0 + 112, 0.3, 95, [.7, .72, .76], 7, 1);   // raised sword arm / blade
  B.box(sx + 12, sz + 3, 2.5, 14, y0 + 58, y0 + 90, 0.3, 96, [.6, .62, .66], 7, 1);   // shield
  const mm = B.mesh(); if (mm) { scene.add(mm); mon.h = 112; }
}

export function updateTreeLOD(camPos) {
  for (const m of CITY.treeMeshes) { const d = Math.hypot(camPos.x - m.userData.c.x, camPos.z - m.userData.c.z); const f = d < 1300 ? 1 : d < 2600 ? .5 : .22; m.geometry.instanceCount = Math.max(1, Math.floor(m.userData.n * f)); }
}
