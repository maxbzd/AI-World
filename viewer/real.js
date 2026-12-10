// AI World — night-city viewer built from real OpenStreetMap geometry of central Kyiv (Podil)
import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import * as SH from './real-shaders.js';

const $ = id => document.getElementById(id);
const V3 = THREE.Vector3;
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
function rng(seed) { let s = seed >>> 0 || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
const hash = n => { let x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };

/* ============================================================ renderer */
const canvas = $('gl');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 0.95;
renderer.outputColorSpace = THREE.SRGBColorSpace;
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(46, 1, 2, 9000);

const rt = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 });
const composer = new EffectComposer(renderer, rt);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 0.55, 0.6, 0.85);
composer.addPass(bloom);
composer.addPass(new OutputPass());
const finalPass = new ShaderPass(SH.FinalShader);
composer.addPass(finalPass);

const glowMats = [];
function resize() {
  const w = innerWidth, h = innerHeight;
  renderer.setSize(w, h, false); composer.setSize(w, h); composer.setPixelRatio(renderer.getPixelRatio());
  camera.aspect = w / h; camera.updateProjectionMatrix();
  const px = h * renderer.getPixelRatio() / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
  for (const m of glowMats) m.uniforms.uPx.value = px;
}
addEventListener('resize', resize);

/* ============================================================ data + projection */
const LAT0 = 50.449, LON0 = 30.5225;
const KX = 111320 * Math.cos(LAT0 * Math.PI / 180), KZ = 110950;
const proj = g => ({ x: (g.lon - LON0) * KX, z: -(g.lat - LAT0) * KZ });

const osm = await (await fetch('./data/kyiv-center-osm.json')).json();
const ways = osm.elements.filter(e => e.type === 'way' && e.geometry);
const BOUNDS = [(30.510 - LON0) * KX, (30.535 - LON0) * KX, -(50.455 - LAT0) * KZ, -(50.443 - LAT0) * KZ]; // xmin,xmax,zmin,zmax

function cleanRing(g) {
  const p = g.map(proj), out = [];
  for (const q of p) { const l = out[out.length - 1]; if (!l || Math.hypot(q.x - l.x, q.z - l.z) > 0.2) out.push(q); }
  if (out.length > 1 && Math.hypot(out[0].x - out[out.length - 1].x, out[0].z - out[out.length - 1].z) < 0.2) out.pop();
  return out;
}

/* ============================================================ buildings */
const wallPalette = [
  [0.078, 0.092, 0.135], [0.070, 0.085, 0.120], [0.095, 0.100, 0.135], [0.060, 0.090, 0.110],
  [0.115, 0.095, 0.092], [0.130, 0.085, 0.080], [0.140, 0.130, 0.115], [0.085, 0.075, 0.115], [0.100, 0.115, 0.150],
];
const beacons = [];
function buildBuildings() {
  const P = [], N = [], W = [], C = [], I = [];
  let bid = 0, vcount = 0;
  const tmpV = [];
  for (const way of ways) {
    const t = way.tags || {};
    if (!t.building) continue;
    const ring = cleanRing(way.geometry);
    if (ring.length < 3) continue;
    let area = 0; for (let i = 0; i < ring.length; i++) { const a = ring[i], b = ring[(i + 1) % ring.length]; area += a.x * b.z - b.x * a.z; }
    if (Math.abs(area) < 6) continue;
    const id = ++bid, r = hash(id);
    let H = parseFloat(String(t.height || '').replace(',', '.'));
    if (!(H > 0)) { const lv = parseFloat(t['building:levels']); H = lv > 0 ? lv * 3.2 + 1.2 : NaN; }
    if (!(H > 0)) H = t.building === 'roof' ? 4 : /garage/.test(t.building) ? 3.6 : 10 + r * 5 + (Math.abs(area) > 900 ? 5 : 0);
    H = clamp(H, 3.4, 140);
    const base = wallPalette[Math.floor(hash(id * 3.1) * wallPalette.length)], br = 0.8 + hash(id * 7.7) * 0.5;
    const col = [base[0] * br, base[1] * br, base[2] * br];
    const sgn = area > 0 ? 1 : -1;
    for (let i = 0; i < ring.length; i++) {
      const a = ring[i], b = ring[(i + 1) % ring.length];
      const dx = b.x - a.x, dz = b.z - a.z, len = Math.hypot(dx, dz);
      if (len < 0.4) continue;
      const nx = sgn * dz / len, nz = -sgn * dx / len;
      const cells = Math.max(1, Math.round(len / 3.1)), seed = id + (i % 97) * 0.01;
      const v0 = vcount;
      const q = [[a.x, 0, a.z, 0, 0], [b.x, 0, b.z, cells, 0], [b.x, H, b.z, cells, H], [a.x, H, a.z, 0, H]];
      for (const v of q) { P.push(v[0], v[1], v[2]); N.push(nx, 0, nz); W.push(v[3], v[4], seed, H); C.push(col[0], col[1], col[2]); }
      I.push(v0, v0 + 1, v0 + 2, v0, v0 + 2, v0 + 3); vcount += 4;
    }
    // roof
    const contour = ring.map(p => new THREE.Vector2(p.x, p.z));
    let tri; try { tri = THREE.ShapeUtils.triangulateShape(contour, []); } catch (e) { tri = []; }
    const v0 = vcount;
    for (const p of ring) { P.push(p.x, H, p.z); N.push(0, 1, 0); W.push(0, H, id, H); C.push(col[0], col[1], col[2]); vcount++; }
    for (const f of tri) I.push(v0 + f[0], v0 + f[1], v0 + f[2]);
    if (H > 45) { let cx = 0, cz = 0; for (const p of ring) { cx += p.x; cz += p.z; } beacons.push([cx / ring.length, H + 1.5, cz / ring.length, r]); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(N, 3));
  g.setAttribute('aWall', new THREE.Float32BufferAttribute(W, 4));
  g.setAttribute('aColor', new THREE.Float32BufferAttribute(C, 3));
  g.setIndex(I);
  g.computeBoundingSphere();
  const m = new THREE.Mesh(g, SH.buildingMaterial()); m.frustumCulled = false;
  scene.add(m);
  return bid;
}
const nBuildings = buildBuildings();

/* ============================================================ roads */
const ROAD = { primary: [14, 0.20], secondary: [11, 0.16], tertiary: [8.5, 0.12], residential: [6.4, 0.08], pedestrian: [3.4, 0.07] };
const roads = []; // {pts:[{x,z}], cum:[], len, cls, w}
for (const way of ways) {
  const hw = way.tags && way.tags.highway; if (!hw) continue;
  const spec = ROAD[hw] || ROAD.residential;
  const pts = []; for (const g of way.geometry) { const p = proj(g), l = pts[pts.length - 1]; if (!l || Math.hypot(p.x - l.x, p.z - l.z) > 0.3) pts.push(p); }
  if (pts.length < 2) continue;
  const cum = [0]; for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z));
  roads.push({ pts, cum, len: cum[cum.length - 1], cls: hw, w: spec[0], y: spec[1] + (roads.length % 24) * 0.0014, src: way });
}

function ribbonInto(A, pts, cum, width, frac, y) {
  const n = pts.length, v0 = A.vc, hw = width / 2;
  const dirs = []; for (let i = 0; i < n - 1; i++) { const dx = pts[i + 1].x - pts[i].x, dz = pts[i + 1].z - pts[i].z, l = Math.hypot(dx, dz) || 1; dirs.push([dx / l, dz / l]); }
  for (let i = 0; i < n; i++) {
    const a = dirs[Math.max(0, i - 1)], b = dirs[Math.min(n - 2, i)];
    let tx = a[0] + b[0], tz = a[1] + b[1]; const tl = Math.hypot(tx, tz) || 1; tx /= tl; tz /= tl;
    const nx = -tz, nz = tx; const cosh = Math.max(nx * -b[1] + nz * b[0], 0.5), m = Math.min(1 / cosh, 2) * hw;
    for (const sd of [-1, 1]) { A.P.push(pts[i].x + nx * m * sd, y, pts[i].z + nz * m * sd); A.R.push(cum[i], sd, frac, width * frac); }
    A.vc += 2;
  }
  for (let i = 0; i < n - 1; i++) { const k = v0 + i * 2; A.I.push(k, k + 1, k + 2, k + 1, k + 3, k + 2); }
}
function mkRibbonMesh(A, mat, order) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(A.P, 3));
  g.setAttribute('aRoad', new THREE.Float32BufferAttribute(A.R, 4));
  g.setIndex(A.I);
  const m = new THREE.Mesh(g, mat); m.frustumCulled = false; m.renderOrder = order; scene.add(m); return m;
}
{
  const side = { P: [], R: [], I: [], vc: 0 }, asph = { P: [], R: [], I: [], vc: 0 }, glow = { P: [], R: [], I: [], vc: 0 };
  for (const r of roads) {
    const ped = r.cls === 'pedestrian';
    const sw = ped ? 0 : 4.6;
    ribbonInto(side, r.pts, r.cum, r.w + sw, r.w / (r.w + sw), 0.04);
    if (!ped) ribbonInto(asph, r.pts, r.cum, r.w, 1, r.y);
    ribbonInto(glow, r.pts, r.cum, r.w + 26, r.w / (r.w + 26), 0.42);
  }
  mkRibbonMesh(side, SH.roadMaterial(0), 1);
  mkRibbonMesh(asph, SH.roadMaterial(1), 2);
  mkRibbonMesh(glow, SH.roadMaterial(2), 5);
}

function pointAt(r, d) { // position + tangent on road polyline at distance d
  d = clamp(d, 0, r.len); let k = 0; const c = r.cum;
  while (k < c.length - 2 && c[k + 1] < d) k++;
  const a = r.pts[k], b = r.pts[k + 1], l = (c[k + 1] - c[k]) || 1, t = (d - c[k]) / l;
  return { x: a.x + (b.x - a.x) * t, z: a.z + (b.z - a.z) * t, dx: (b.x - a.x) / l, dz: (b.z - a.z) / l, k };
}

/* ---- lamps */
function glowPoints(arr, minPx, maxPx) {
  // arr: [x,y,z, r,g,b, blinkHz, size]
  const n = arr.length, P = new Float32Array(n * 3), C = new Float32Array(n * 4), S = new Float32Array(n);
  arr.forEach((a, i) => { P.set([a[0], a[1], a[2]], i * 3); C.set([a[3], a[4], a[5], a[6]], i * 4); S[i] = a[7]; });
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(P, 3)); g.setAttribute('aCol', new THREE.BufferAttribute(C, 4)); g.setAttribute('aSize', new THREE.BufferAttribute(S, 1));
  const m = SH.glowPointsMaterial(minPx, maxPx); glowMats.push(m);
  const pts = new THREE.Points(g, m); pts.frustumCulled = false; pts.renderOrder = 8; scene.add(pts); return pts;
}
{
  const L = [], spacing = 34;
  for (const r of roads) {
    const ped = r.cls === 'pedestrian';
    for (let k = 0, s = spacing / 2; s < r.len; s += spacing, k++) {
      const p = pointAt(r, s), side = (k % 2 ? 1 : -1) * (ped ? 0 : r.w / 2 + 0.9);
      const x = p.x + -p.dz * side, z = p.z + p.dx * side;
      if (ped) L.push([x, 4.2, z, 1.9, 1.35, 0.8, 0, 1.3]); else L.push([x, 7.4, z, 3.4, 1.55, 0.50, 0, 1.55]);
    }
  }
  glowPoints(L, 1.8, 26);
  const poles = []; for (const l of L) if (l[1] > 6) poles.push(l[0], 0, l[2], l[0], l[1] - 0.2, l[2]);
  const pg = new THREE.BufferGeometry(); pg.setAttribute('position', new THREE.Float32BufferAttribute(poles, 3));
  const pl = new THREE.LineSegments(pg, new THREE.LineBasicMaterial({ color: 0x0b0f1a, fog: false })); pl.frustumCulled = false; scene.add(pl);
  if (beacons.length) {
    beacons.sort((a, b) => b[1] - a[1]);
    glowPoints(beacons.slice(0, 40).map(b => [b[0], b[1], b[2], 5.0, .15, .1, .35 + b[3] * .3, 3.2]), 3, 30);
  }
}

/* ============================================================ ground, sky, water */
const ground = new THREE.Mesh(new THREE.PlaneGeometry(16000, 16000).rotateX(-Math.PI / 2), SH.groundMaterial(BOUNDS));
ground.frustumCulled = false; scene.add(ground);
const sky = new THREE.Mesh(new THREE.SphereGeometry(4000, 40, 20), SH.skyMaterial());
sky.frustumCulled = false; sky.renderOrder = -100; scene.add(sky);

const waterMat = SH.waterMaterial(); waterMat.side = THREE.DoubleSide;
{ // fountains from OSM (natural=water)
  const P = [], I = []; let vc = 0;
  for (const w of ways) {
    if (!(w.tags && w.tags.natural === 'water')) continue;
    const ring = cleanRing(w.geometry); if (ring.length < 3) continue;
    const tri = THREE.ShapeUtils.triangulateShape(ring.map(p => new THREE.Vector2(p.x, p.z)), []);
    for (const p of ring) P.push(p.x, 0.28, p.z);
    for (const f of tri) I.push(vc + f[0], vc + f[1], vc + f[2]); vc += ring.length;
  }
  if (vc) { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setIndex(I); const m = new THREE.Mesh(g, waterMat); m.frustumCulled = false; m.renderOrder = 3; scene.add(m); }
  // stylised Dnipro beyond the east edge of the slice (NOT from OSM data)
  const sh = new THREE.Shape(); const bank = z => 1020 + 70 * Math.sin(z / 300) + 40 * Math.sin(z / 110 + 1);
  sh.moveTo(bank(-6000), -6000); for (let z = -6000; z <= 6000; z += 100) sh.lineTo(bank(z), z); sh.lineTo(9000, 6000); sh.lineTo(9000, -6000); sh.closePath();
  const rg = new THREE.ShapeGeometry(sh, 1).rotateX(Math.PI / 2); rg.translate(0, 0.15, 0);
  const river = new THREE.Mesh(rg, waterMat); river.frustumCulled = false; river.renderOrder = 3; scene.add(river);
}

/* ============================================================ walkers on the road graph */
function buildGraph(list) {
  const g = new Map();
  list.forEach((r, ri) => r.pts.forEach((p, i) => { const k = Math.round(p.x * 2) + ',' + Math.round(p.z * 2); (g.get(k) || g.set(k, []).get(k)).push([ri, i]); }));
  return { list, g };
}
const keyOf = p => Math.round(p.x * 2) + ',' + Math.round(p.z * 2);
function segOf(r, d) { let k = 0; while (k < r.cum.length - 2 && r.cum[k + 1] < d) k++; return k; }
function stepWalker(G, w, dt) {
  let dist = w.speed * dt;
  while (dist > 0) {
    const r = G.list[w.ri]; const target = w.dir > 0 ? r.cum[w.k + 1] : r.cum[w.k];
    const rem = Math.abs(target - w.d);
    if (dist < rem) { w.d += w.dir * dist; return; }
    dist -= rem; w.d = target;
    const vi = w.dir > 0 ? w.k + 1 : w.k; // vertex reached
    const last = vi === r.pts.length - 1, first = vi === 0;
    const opts = (G.g.get(keyOf(r.pts[vi])) || []).filter(o => o[0] !== w.ri);
    let sw = null;
    if (opts.length && (last || first || Math.random() < 0.4)) sw = opts[Math.floor(Math.random() * opts.length)];
    if (sw) {
      const nr = G.list[sw[0]], j = sw[1];
      const canF = j < nr.pts.length - 1, canB = j > 0;
      w.ri = sw[0]; w.dir = canF && canB ? (Math.random() < .5 ? 1 : -1) : (canF ? 1 : -1);
      w.d = nr.cum[j]; w.k = w.dir > 0 ? j : j - 1;
    } else if (last || first) { w.dir = -w.dir; w.k = w.dir > 0 ? 0 : r.pts.length - 2; if (last) w.k = r.pts.length - 2; w.k = clamp(w.k, 0, r.pts.length - 2); }
    else w.k += w.dir;
    w.k = clamp(w.k, 0, G.list[w.ri].pts.length - 2);
  }
}
function walkerPos(G, w, lane) {
  const r = G.list[w.ri], k = clamp(w.k, 0, r.pts.length - 2), a = r.pts[k], b = r.pts[k + 1];
  const l = (r.cum[k + 1] - r.cum[k]) || 1, t = clamp((w.d - r.cum[k]) / l, 0, 1);
  let dx = (b.x - a.x) / l * w.dir, dz = (b.z - a.z) / l * w.dir;
  const x = a.x + (b.x - a.x) * t, z = a.z + (b.z - a.z) * t;
  return { x: x - dz * lane, z: z + dx * lane, dx, dz };
}
function newWalker(G, ri, d, speed) { const r = G.list[ri]; d = clamp(d, 0, r.len); return { ri, d, k: segOf(r, d), dir: Math.random() < .5 ? 1 : -1, speed }; }

const carRoads = roads.filter(r => r.cls !== 'pedestrian' && r.len > 20);
const carG = buildGraph(carRoads), allG = buildGraph(roads.filter(r => r.len > 8));
const cars = []; const carRnd = rng(7);
for (let i = 0; i < 300 && carRoads.length; i++) {
  const ri = Math.floor(carRnd() * carRoads.length);
  cars.push({ w: newWalker(carG, ri, carRnd() * carRoads[ri].len, 5 + carRnd() * 8), warm: carRnd() });
}
const carPts = glowPoints(cars.flatMap(() => [0, 0, 0, 0].map(() => [0, 0, 0, 0, 0, 0, 0, 0.8])), 2.4, 10);
{ const C = carPts.geometry.attributes.aCol; cars.forEach((c, i) => { for (let j = 0; j < 4; j++) { const head = j < 2; C.setXYZW(i * 4 + j, ...(head ? [2.3, 2.0, 1.5] : [2.2, .18, .08]), 0); } }); C.needsUpdate = true; }
function updateCars(dt) {
  const P = carPts.geometry.attributes.position;
  cars.forEach((c, i) => {
    stepWalker(carG, c.w, dt);
    const r = carG.list[c.w.ri], lane = r.w * 0.2, p = walkerPos(carG, c.w, lane), nx = -p.dz, nz = p.dx;
    const f = 1.6;
    const set = (j, fx, side, y) => P.setXYZ(i * 4 + j, p.x + p.dx * fx + nx * side, y, p.z + p.dz * fx + nz * side);
    set(0, f, .65, .7); set(1, f, -.65, .7); set(2, -f, .65, .8); set(3, -f, -.65, .8);
  });
  P.needsUpdate = true;
}

/* ============================================================ residents */
const DIST_RU = { pecherskyi: 'Печерский', shevchenkivskyi: 'Шевченковский', podilskyi: 'Подольский', holosiivskyi: 'Голосеевский', solomianskyi: 'Соломенский', obolonskyi: 'Оболонский', dniprovskyi: 'Днепровский', darnytskyi: 'Дарницкий', sviatoshynskyi: 'Святошинский', desnianskyi: 'Деснянский' };
// conditional anchors INSIDE the slice (metres from the centre, x east, z south)
const ANCHOR = { podilskyi: [10, 0], pecherskyi: [260, 400], shevchenkivskyi: [-420, 150], holosiivskyi: [-90, 590], solomianskyi: [-600, 430], obolonskyi: [-120, -430], dniprovskyi: [700, 260], darnytskyi: [780, 500], sviatoshynskyi: [-780, -300], desnianskyi: [520, -380] };

const DEMO = (() => {
  const names = [['Олена Коваль', 'teacher', 'podilskyi'], ['Андрій Мельник', 'engineer', 'pecherskyi'], ['Марія Шевчук', 'designer', 'shevchenkivskyi'], ['Богдан Ткачук', 'barista', 'podilskyi'],
    ['Ірина Бондар', 'doctor', 'holosiivskyi'], ['Тарас Кравець', 'courier', 'solomianskyi'], ['Софія Лисенко', 'student', 'obolonskyi'], ['Дмитро Гончар', 'architect', 'dniprovskyi'],
    ['Катерина Руденко', 'accountant', 'darnytskyi'], ['Віктор Павленко', 'driver', 'sviatoshynskyi'], ['Надія Мороз', 'chef', 'desnianskyi'], ['Максим Яценко', 'programmer', 'pecherskyi']];
  const r = rng(42);
  return {
    demo: true, date: '2019-01-01', districts: Object.keys(DIST_RU).map(id => ({ id })),
    residents: names.map((n, i) => ({
      id: 1000 + i, name: n[0], profession: n[1], district: n[2], alive: true, age: 22 + Math.floor(r() * 40), cash_uah: Math.round(8000 + r() * 90000),
      body: { mood: 15 + r() * 80 },
      diary: ['2019-01-01: I thought: I should take a walk through Podil and think about the week ahead.'],
    })),
  };
})();

const R = { list: [], byId: new Map(), date: '', demo: false, selected: null, follow: null };
const beamGeo = new THREE.CylinderGeometry(0.35, 1.0, 100, 14, 1, true).translate(0, 50, 0);
const discGeo = new THREE.PlaneGeometry(26, 26).rotateX(-Math.PI / 2);
const capGeo = new THREE.CapsuleGeometry(0.55, 1.3, 4, 10).translate(0, 1.2, 0);
const resRoot = new THREE.Group(); scene.add(resRoot);
const haloMat = SH.glowPointsMaterial(14, 40); glowMats.push(haloMat);
function moodColor(m) {
  const a = new THREE.Color('#ff5470'), b = new THREE.Color('#ffb347'), c = new THREE.Color('#4de1a6');
  return m < 50 ? a.clone().lerp(b, m / 50) : b.clone().lerp(c, (m - 50) / 50);
}
function makeVisual(res) {
  const col = moodColor(res.body.mood);
  const g = new THREE.Group();
  const cap = new THREE.Mesh(capGeo, new THREE.MeshBasicMaterial({ color: col.clone().multiplyScalar(2.6), toneMapped: false })); g.add(cap);
  const bm = SH.beamMaterial(); bm.uniforms.uColor.value.copy(col); bm.uniforms.uH.value = 100; bm.uniforms.uPhase.value = Math.random() * 6;
  const beam = new THREE.Mesh(beamGeo, bm); beam.frustumCulled = false; beam.renderOrder = 9; g.add(beam);
  const dm = SH.discMaterial(); dm.uniforms.uColor.value.copy(col); const disc = new THREE.Mesh(discGeo, dm); disc.position.y = 0.4; disc.renderOrder = 7; g.add(disc);
  const hg = new THREE.BufferGeometry(); hg.setAttribute('position', new THREE.Float32BufferAttribute([0, 2.3, 0], 3));
  hg.setAttribute('aCol', new THREE.Float32BufferAttribute([col.r * 2.2, col.g * 2.2, col.b * 2.2, 0], 4)); hg.setAttribute('aSize', new THREE.Float32BufferAttribute([6], 1));
  const halo = new THREE.Points(hg, haloMat); halo.frustumCulled = false; halo.renderOrder = 10; g.add(halo);
  resRoot.add(g);
  const el = document.createElement('div'); el.className = 'tag'; $('labels').appendChild(el);
  return { g, cap, bm, dm, halo, el };
}
function placeResident(res, i) {
  const a = ANCHOR[res.district] || [0, 0];
  const rnd = rng(res.id * 31 + 5), ax = a[0] + (rnd() - .5) * 220, az = a[1] + (rnd() - .5) * 220;
  let best = 0, bd = 1e12;
  allG.list.forEach((r, ri) => { for (let k = 0; k < r.pts.length; k += 1) { const d = (r.pts[k].x - ax) ** 2 + (r.pts[k].z - az) ** 2; if (d < bd) { bd = d; best = ri; } } });
  const r = allG.list[best]; let kk = 0, b2 = 1e12; r.pts.forEach((p, k) => { const d = (p.x - ax) ** 2 + (p.z - az) ** 2; if (d < b2) { b2 = d; kk = k; } });
  res.w = newWalker(allG, best, r.cum[kk], 2.2 + rnd() * 0.8); res.lane = (rnd() < .5 ? 1 : -1) * (allG.list[best].w / 2 + 1.4);
  res.pos = new V3(); const p = walkerPos(allG, res.w, res.lane); res.pos.set(p.x, 0, p.z);
}
function applyWorld(d, demo) {
  R.demo = !!demo; R.date = d.date || R.date;
  const seen = new Set();
  for (const r of d.residents) {
    seen.add(r.id);
    let cur = R.byId.get(r.id);
    if (!cur) { cur = { ...r }; placeResident(cur); cur.vis = makeVisual(cur); R.byId.set(r.id, cur); R.list.push(cur); }
    else { const { w, pos, vis, lane } = cur; Object.assign(cur, r); Object.assign(cur, { w, pos, vis, lane }); }
    const col = moodColor(cur.body.mood);
    cur.vis.bm.uniforms.uColor.value.copy(col); cur.vis.dm.uniforms.uColor.value.copy(col); cur.vis.cap.material.color.copy(col).multiplyScalar(2.6);
    const C = cur.vis.halo.geometry.attributes.aCol; C.setXYZW(0, col.r * 2.2, col.g * 2.2, col.b * 2.2, 0); C.needsUpdate = true;
    cur.vis.el.innerHTML = `<b style="--c:#${col.getHexString()}"></b>${esc(cur.name)}${demo ? '<span class="demo">DEMO</span>' : ''}`;
  }
  const alive = d.residents.filter(r => r.alive !== false).length;
  $('alive').textContent = alive;
  $('sub').classList.toggle('isdemo', !!demo);
  if (R.date) { const [y, m, dd] = R.date.slice(0, 10).split('-').map(Number); $('date').textContent = new Date(y, m - 1, dd).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' }); }
  if (R.selected) renderCard();
}
async function loadWorld() {
  try { const r = await fetch('/api/world'); if (!r.ok) throw 0; const d = await r.json(); if (!d.residents || !d.residents.length) throw 0; applyWorld(d, false); return true; }
  catch (e) { if (!R.list.length) applyWorld(DEMO, true); return false; }
}
const live = await loadWorld();
if (live) {
  setInterval(loadWorld, 20000);
  try {
    const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
    ws.onmessage = ev => { try { const d = JSON.parse(ev.data); if (d.type === 'state' && d.world) applyWorld(d.world, false); else if (d.type === 'events') feed(d.events || []); } catch (e) { } };
  } catch (e) { }
}
function feed(events) {
  for (const e of events) {
    const p = e.payload || {}; if (!(e.kind === 'reflected' && p.thought)) continue;
    const r = R.byId.get(p.id ?? e.subject); const div = document.createElement('div');
    div.innerHTML = `<b>${esc(r ? r.name : '')}</b> — ${esc(String(p.thought).slice(0, 110))}`; $('feed').appendChild(div);
    while ($('feed').children.length > 3) $('feed').firstChild.remove(); setTimeout(() => div.remove(), 15000);
  }
}

function thoughtOf(r) {
  const d = r.diary || []; let t = null;
  for (let i = d.length - 1; i >= 0; i--) { const m = /^(\S+):\s*I thought:\s*(.*)$/.exec(d[i]); if (m) { t = [m[1], m[2]]; break; } }
  if (!t && d.length) { const m = /^(\S+):\s*(.*)$/.exec(d[d.length - 1]); if (m) t = [m[1], m[2]]; }
  return t;
}
function renderCard() {
  const r = R.selected, card = $('card'); if (!r) { card.classList.remove('open'); return; }
  const col = '#' + moodColor(r.body.mood).getHexString(), th = thoughtOf(r);
  card.style.setProperty('--c', col); card.classList.toggle('isdemo', R.demo);
  card.innerHTML = `<button class="x" aria-label="закрыть">✕</button>
  <div class="who"><span class="orb"></span><div><h2>${esc(r.name)}</h2><div class="dim">${esc(r.age)} лет · ${esc(r.profession)} · ${esc(DIST_RU[r.district] || r.district)}</div><div class="demo">DEMO · ВЫМЫШЛЕННЫЙ</div></div></div>
  <div class="row"><span>Деньги</span><b>${Math.round(r.cash_uah).toLocaleString('ru-RU')} ₴</b></div>
  <div class="row"><span>Настроение</span><b>${Math.round(r.body.mood)}</b></div><div class="bar"><em style="width:${clamp(r.body.mood, 0, 100)}%"></em></div>
  ${th ? `<div class="th"><small>${esc(th[0])} · последняя мысль</small>${esc(th[1])}</div>` : ''}`;
  card.querySelector('.x').onclick = () => select(null);
  card.classList.add('open');
}
function select(r) { R.selected = r; renderCard(); if (r) { setMode(3, r); } }

/* ============================================================ camera */
const cam = { tgt: new V3(0, 0, 0), r: 900, th: -1.05, ph: 0.43 };
const goal = { tgt: new V3(0, 0, 0), r: 900, th: -1.05, ph: 0.43 };
let mode = 1, lastInput = -99;
const streetSpot = (() => {
  let best = null, bd = 1e12;
  for (const r of roads) if ((r.cls === 'primary' || r.cls === 'secondary' || r.cls === 'tertiary') && r.len > 60)
    for (let k = 0; k < r.pts.length - 1; k++) {
      const a = r.pts[k], b = r.pts[k + 1], l = r.cum[k + 1] - r.cum[k]; if (l < 50) continue;
      const d = Math.hypot((a.x + b.x) / 2 - 20, (a.z + b.z) / 2 - 40); if (d < bd) { bd = d; best = { a, b, l }; }
    }
  return best || { a: { x: 0, z: 0 }, b: { x: 40, z: 0 }, l: 40 };
})();
function setMode(m, resident) {
  mode = m; R.follow = null;
  document.querySelectorAll('#views button').forEach(b => b.classList.toggle('on', +b.dataset.v === m));
  if (m === 1) { goal.tgt.set(140, 0, 20); goal.r = 900; goal.ph = 0.43; goal.th = -1.05; }
  if (m === 2) {
    const s = streetSpot, dx = s.b.x - s.a.x, dz = s.b.z - s.a.z, l = Math.hypot(dx, dz);
    const ux = dx / l, uz = dz / l, side = (s.l > 0 ? 1.6 : 0);
    goal.tgt.set(s.a.x + ux * 55 - uz * side, 4.5, s.a.z + uz * 55 + ux * side); goal.r = 52; goal.ph = 0.05; goal.th = Math.atan2(-ux, -uz);
  }
  if (m === 3) { R.follow = resident || R.selected || R.list[0]; goal.r = 150; goal.ph = 0.5; if (R.follow) { goal.tgt.set(R.follow.pos.x, 4, R.follow.pos.z); cam.tgt.lerp(goal.tgt, 0); } }
}
function updateCamera(dt) {
  if (R.follow) goal.tgt.set(R.follow.pos.x, 4, R.follow.pos.z);
  if (mode === 1 && performance.now() / 1000 - lastInput > 4) goal.th += dt * 0.5 * 0.05 * Math.cos(tAcc * 0.05);
  const k = 1 - Math.exp(-dt * (mode === 3 ? 3.2 : 2.6));
  cam.tgt.lerp(goal.tgt, R.follow ? Math.max(k, 0.1) : k);
  cam.r += (goal.r - cam.r) * k; cam.ph += (goal.ph - cam.ph) * k;
  cam.th += Math.atan2(Math.sin(goal.th - cam.th), Math.cos(goal.th - cam.th)) * k;
  const cp = Math.cos(cam.ph);
  camera.position.set(cam.tgt.x + cam.r * cp * Math.sin(cam.th), Math.max(cam.tgt.y + cam.r * Math.sin(cam.ph), 1.7), cam.tgt.z + cam.r * cp * Math.cos(cam.th));
  camera.lookAt(cam.tgt);
  const near = clamp(cam.r * 0.006, 0.6, 5);
  if (Math.abs(near - camera.near) > near * 0.1) { camera.near = near; camera.updateProjectionMatrix(); }
  sky.position.copy(camera.position);
}
// input
const ptrs = new Map(); let downAt = null, moved = 0, pinch = 0;
canvas.addEventListener('contextmenu', e => e.preventDefault());
canvas.addEventListener('pointerdown', e => { canvas.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY, b: e.button }); downAt = { x: e.clientX, y: e.clientY, t: performance.now() }; moved = 0; canvas.classList.add('drag'); lastInput = performance.now() / 1000; });
canvas.addEventListener('pointermove', e => {
  const p = ptrs.get(e.pointerId); if (!p) return;
  const dx = e.clientX - p.x, dy = e.clientY - p.y; moved += Math.abs(dx) + Math.abs(dy); lastInput = performance.now() / 1000;
  if (ptrs.size === 2) {
    p.x = e.clientX; p.y = e.clientY; const [a, b] = [...ptrs.values()], d = Math.hypot(a.x - b.x, a.y - b.y);
    if (pinch) goal.r = clamp(goal.r * pinch / d, 25, 2600); pinch = d; return;
  }
  p.x = e.clientX; p.y = e.clientY;
  if (p.b === 2 || e.shiftKey) { // pan
    if (R.follow) return; const f = cam.r * 0.0016, sx = Math.sin(cam.th), cz = Math.cos(cam.th);
    goal.tgt.x += (-cz * dx + sx * dy) * f * -1 * -1; goal.tgt.z += (sx * dx + cz * dy) * f * -1 * -1;
    goal.tgt.x = clamp(goal.tgt.x, -1400, 1400); goal.tgt.z = clamp(goal.tgt.z, -1200, 1200);
  } else { goal.th -= dx * 0.0055; goal.ph = clamp(goal.ph + dy * 0.004, 0.02, 1.45); cam.th = goal.th; cam.ph = goal.ph; }
});
const up = e => {
  ptrs.delete(e.pointerId); pinch = 0; canvas.classList.remove('drag');
  if (downAt && moved < 6 && performance.now() - downAt.t < 500 && e.type === 'pointerup') pick(e.clientX, e.clientY);
};
canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up);
canvas.addEventListener('wheel', e => { e.preventDefault(); goal.r = clamp(goal.r * Math.exp(e.deltaY * 0.0011), 25, 2600); lastInput = performance.now() / 1000; }, { passive: false });
addEventListener('keydown', e => { if (e.key === '1') setMode(1); if (e.key === '2') setMode(2); if (e.key === '3') setMode(3); if (e.key === 'Escape') select(null); });
document.querySelectorAll('#views button').forEach(b => b.onclick = () => setMode(+b.dataset.v));
const _v = new V3();
function screenOf(p, y = 2) { _v.set(p.x, y, p.z).project(camera); return { x: (_v.x * .5 + .5) * innerWidth, y: (-_v.y * .5 + .5) * innerHeight, z: _v.z }; }
function pick(x, y) {
  let best = null, bd = 34 * 34;
  for (const r of R.list) { const s = screenOf(r.pos, 8); if (s.z > 1) continue; const d = (s.x - x) ** 2 + (s.y - y) ** 2; if (d < bd) { bd = d; best = r; } }
  if (best) select(best);
}

/* ============================================================ loop */
resize();
$('err').style.display = 'none';
setMode(1); cam.tgt.copy(goal.tgt); cam.r = goal.r; cam.th = goal.th; cam.ph = goal.ph;
const clock = new THREE.Clock(); let tAcc = 0;
function frame() {
  const dt = Math.min(clock.getDelta(), 0.08); tAcc += dt;
  SH.U.uTime.value = tAcc; finalPass.uniforms.uTime.value = tAcc;
  updateCars(dt);
  for (const r of R.list) {
    stepWalker(allG, r.w, dt); const p = walkerPos(allG, r.w, r.lane); r.pos.set(p.x, 0, p.z);
    r.vis.g.position.copy(r.pos);
    const sel = R.selected === r; r.vis.bm.uniforms.uAmt.value = sel ? 1.5 : 1; r.vis.dm.uniforms.uAmt.value = sel ? 1.4 : 0.9;
    const s = screenOf(r.pos, 6), dist = camera.position.distanceTo(r.pos);
    r.vis.el.style.opacity = s.z > 1 || s.x < -50 || s.x > innerWidth + 50 ? 0 : (sel || dist < 1400 ? 1 : .6);
    r.vis.el.classList.toggle('sel', sel);
    r.vis.el.style.transform = `translate(${(s.x + 14).toFixed(1)}px,${(s.y - 8).toFixed(1)}px)`;
  }
  updateCamera(dt);
  composer.render();
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
window.__aiw = { screen: i => screenOf(R.list[i].pos, 8), goal, cam, nBuildings, roads: roads.length, cars: cars.length, residents: () => R.list.length, demo: () => R.demo, select: i => select(R.list[i]), setMode };
console.log('real.js ready: buildings', nBuildings, 'roads', roads.length, 'beacons', beacons.length, 'live', live);
