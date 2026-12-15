// AI World — night/day city viewer built from real OpenStreetMap geometry (current OSM data, not a historical snapshot).
// Cities: viewer/data/cities.json + viewer/data/city/<id>/ (see scripts/fetch_osm_city.py); ?city=<id> picks one, default Kyiv.
import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import * as SH from './real-shaders.js';
import { Social, kindOf } from './social.js';
import { planetId } from './app/core/city-route.js';
import { CITY, initCity, loadCity, landH, toXZ, fromXZ, waterAt, updateTreeLOD, LC } from './real-city.js';

const $ = id => document.getElementById(id);
const V3 = THREE.Vector3;
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
function rng(seed) { let s = seed >>> 0 || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
const hash = n => { let x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
const q = new URLSearchParams(location.search);

/* ============================================================ which city */
const CITIES = await fetch('./data/cities.json').then(r => r.json()).catch(() => ({ default: 'kyiv', cities: [] }));
const CITY_ID = CITIES.cities.some(c => c.id === q.get('city')) ? q.get('city') : (CITIES.default || 'kyiv');
const CFG = CITIES.cities.find(c => c.id === CITY_ID);
if (!CFG) throw new Error('data/cities.json has no city ' + CITY_ID + ' — run scripts/fetch_osm_city.py');
const CINDEX = await fetch('./' + CFG.index).then(r => r.json());
initCity(CFG, CINDEX);
const IS_KYIV = CITY_ID === 'kyiv';
document.title = `AI World — ${CFG.name} по данным OSM`;

/* ============================================================ renderer */
const canvas = $('gl');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 0.95;
renderer.outputColorSpace = THREE.SRGBColorSpace;
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(46, 1, 2, 60000);

const rt = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 });
const composer = new EffectComposer(renderer, rt);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 0.55, 0.6, 0.85);
composer.addPass(bloom);
composer.addPass(new OutputPass());
const finalPass = new ShaderPass(SH.FinalShader);
composer.addPass(finalPass);
const reflRT = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType });
reflRT.texture.minFilter = THREE.LinearFilter; reflRT.texture.generateMipmaps = false;
SH.REFL.uRefl.value = reflRT.texture;
const reflCam = new THREE.PerspectiveCamera(46, 1, 2, 60000);

const glowMats = [];
function resize() {
  const w = innerWidth, h = innerHeight;
  renderer.setSize(w, h, false); composer.setSize(w, h); composer.setPixelRatio(renderer.getPixelRatio());
  reflRT.setSize(Math.max(2, Math.round(w * renderer.getPixelRatio() * 0.5)), Math.max(2, Math.round(h * renderer.getPixelRatio() * 0.5)));
  camera.aspect = w / h; camera.updateProjectionMatrix(); reflCam.aspect = camera.aspect; reflCam.updateProjectionMatrix();
  const px = h * renderer.getPixelRatio() / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
  for (const m of glowMats) m.uniforms.uPx.value = px;
}
addEventListener('resize', resize);

/* ============================================================ time of day (1 June 2019, Kyiv) */
const TOD = {
  night: { fog: [.062, .088, .185], dens: .00034, sun: [-.45, .62, -.64], sunCol: [.30, .38, .60], ambT: [.105, .150, .300], ambB: [.105, .072, .060], zen: [.003, .006, .022], mid: [.030, .055, .140], tsun: [0, -1, 0], night: 1, day: 0, stars: 1, exp: 1.12, bloomS: .55, bloomT: .85, glow: 1.25 },
  dusk: { fog: [.30, .17, .15], dens: .00040, sun: [-.82, .09, -.57], sunCol: [1.5, .62, .32], ambT: [.09, .11, .21], ambB: [.12, .075, .06], zen: [.018, .04, .13], mid: [.14, .13, .26], tsun: [-.82, .035, -.57], night: .9, day: .3, stars: .2, exp: 1.0, bloomS: .5, bloomT: .8, glow: .8 },
  day: { fog: [.36, .52, .76], dens: .00011, sun: [-.395, .829, .395], sunCol: [1.9, 1.74, 1.5], ambT: [.50, .62, .86], ambB: [.30, .28, .24], zen: [.05, .17, .52], mid: [.16, .34, .70], tsun: [-.395, .829, .395], night: 0, day: 1, stars: 0, exp: .9, bloomS: .14, bloomT: 1.05, glow: 0 },
};
// sun direction (x east, y up, z south) for latitude, declination (1 June = +22 deg) and hour angle (deg, + = afternoon)
function sunAt(latDeg, hourDeg, declDeg = 22) {
  const r = Math.PI / 180, f = latDeg * r, d = declDeg * r, H = hourDeg * r;
  const se = Math.sin(f) * Math.sin(d) + Math.cos(f) * Math.cos(d) * Math.cos(H), el = Math.asin(clamp(se, -1, 1));
  let ca = (Math.sin(d) - se * Math.sin(f)) / (Math.cos(el) * Math.cos(f) || 1e-6); ca = clamp(ca, -1, 1);
  let az = Math.acos(ca); if (Math.sin(H) > 0) az = 2 * Math.PI - az;      // from north, clockwise: afternoon sun is in the west
  return { el, az, v: [Math.cos(el) * Math.sin(az), se, -Math.cos(el) * Math.cos(az)] };
}
function elevationDir(az, elDeg) { const e = elDeg * Math.PI / 180; return [Math.cos(e) * Math.sin(az), Math.sin(e), -Math.cos(e) * Math.cos(az)]; }
function applySunLatitude(lat) {
  const day = sunAt(lat, 32);                                   // early afternoon
  // dusk: hour angle where the sun stands ~4 deg above the horizon
  const f = lat * Math.PI / 180, d = 22 * Math.PI / 180, ch = (Math.sin(4 * Math.PI / 180) - Math.sin(f) * Math.sin(d)) / (Math.cos(f) * Math.cos(d));
  const dusk = sunAt(lat, Math.acos(clamp(ch, -1, 1)) / Math.PI * 180);
  TOD.day.sun = TOD.day.tsun = day.v; TOD.dusk.sun = elevationDir(dusk.az, 5); TOD.dusk.tsun = elevationDir(dusk.az, 2);
  TOD.sunInfo = { dayEl: day.el * 180 / Math.PI, duskAz: dusk.az * 180 / Math.PI };
}
applySunLatitude(CFG.sun_lat);
SH.U.uSkyline.value = CFG.skyline ?? (IS_KYIV ? 1 : 0.3);
let todName = 'night';
const todCur = JSON.parse(JSON.stringify(TOD.night)); delete todCur.sunInfo;
function applyTod() {
  const c = todCur, U = SH.U;
  U.uFogColor.value.set(...c.fog); U.uFogDensity.value = c.dens;
  U.uSunDir.value.set(...c.sun).normalize(); U.uSunCol.value.set(...c.sunCol); U.uAmbTop.value.set(...c.ambT); U.uAmbBot.value.set(...c.ambB);
  U.uSkyZen.value.set(...c.zen); U.uSkyMid.value.set(...c.mid); U.uTrueSun.value.set(...c.tsun).normalize();
  U.uNight.value = c.night; U.uDay.value = c.day; U.uStars.value = c.stars; U.uGlow.value = c.glow;
  renderer.toneMappingExposure = c.exp; bloom.strength = c.bloomS; bloom.threshold = c.bloomT; finalPass.uniforms.uDay.value = c.day;
}
function tweenTod(dt, snap) {
  const t = TOD[todName], k = snap ? 1 : 1 - Math.exp(-dt * 2.4);
  for (const key of Object.keys(todCur)) { if (Array.isArray(t[key])) for (let i = 0; i < t[key].length; i++) todCur[key][i] += (t[key][i] - todCur[key][i]) * k; else todCur[key] += (t[key] - todCur[key]) * k; }
  applyTod();
}
function markChoice(button, active) {
  button.classList.toggle('on', active);
  button.setAttribute('aria-pressed', String(active));
}
function setTod(n) { todName = n; document.querySelectorAll('#tod button').forEach(b => markChoice(b, b.dataset.t === n)); document.body.classList.toggle('daymode', n === 'day'); }
document.querySelectorAll('#tod button').forEach(b => b.onclick = () => setTod(b.dataset.t));

/* ============================================================ shared glow-point helpers */
function glowPoints(arr, minPx, maxPx, mat) {
  // arr: [x,y,z, r,g,b, blinkHz, size]
  const n = arr.length, P = new Float32Array(n * 3), C = new Float32Array(n * 4), S = new Float32Array(n);
  arr.forEach((a, i) => { P.set([a[0], a[1], a[2]], i * 3); C.set([a[3], a[4], a[5], a[6]], i * 4); S[i] = a[7]; });
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(P, 3)); g.setAttribute('aCol', new THREE.BufferAttribute(C, 4)); g.setAttribute('aSize', new THREE.BufferAttribute(S, 1));
  if (!mat) { mat = SH.glowPointsMaterial(minPx, maxPx); glowMats.push(mat); }
  const pts = new THREE.Points(g, mat); pts.frustumCulled = false; pts.renderOrder = 8; scene.add(pts); return pts;
}
const lampMat = SH.glowPointsMaterial(2.4, 30); glowMats.push(lampMat);
const bsites = CITY.bsites;

/* ============================================================ sky + the Dnipro (water plane masked by the OSM water raster) */
const sky = new THREE.Mesh(new THREE.SphereGeometry(20000, 40, 20), SH.skyMaterial());
sky.frustumCulled = false; sky.renderOrder = -100; scene.add(sky);
const waterMat = SH.waterMaterial();
const waterMesh = new THREE.Mesh(new THREE.PlaneGeometry(LC.w, LC.h).rotateX(-Math.PI / 2).translate(LC.x0 + LC.w / 2, 0, LC.z0 + LC.h / 2), waterMat);
waterMesh.frustumCulled = false; waterMesh.renderOrder = 3; scene.add(waterMesh);

/* ============================================================ city load (progressive) */
const loadEl = $('loading');
let cityPromise = null;
function startCityLoad() {
  cityPromise = loadCity(scene, {
  focus: () => [goal.tgt.x, goal.tgt.z],            // tiles are fetched / built nearest to where the camera looks first, re-evaluated for every tile
  glowPoints: (arr, a, b) => { const p = glowPoints(arr, a, b, lampMat); scene.remove(p); return p; },
  status: s => { if (loadEl) loadEl.textContent = s; },
  terrain: () => { console.log('terrain ready at', Math.round(performance.now()), 'ms'); if (loadEl) loadEl.textContent = 'рельеф и вода готовы · строю кварталы…'; },
  progress: (i, n) => { if (loadEl) loadEl.textContent = `кварталы ${i}/${n}`; },
  firstTiles: () => { console.log('first tiles at', Math.round(performance.now()), 'ms'); if (loadEl) loadEl.style.display = 'none'; const t = $('loadbar'); if (t) t.style.opacity = '1'; },
});
}
const roads = CITY.roads;   // filled while tiles stream in; traffic / presets are initialised when the last tile is done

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
    const vi = w.dir > 0 ? w.k + 1 : w.k;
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
  const x = a.x + (b.x - a.x) * t, z = a.z + (b.z - a.z) * t, y = a.y + (b.y - a.y) * t;
  return { x: x - dz * lane, y, z: z + dx * lane, dx, dz };
}
function newWalker(G, ri, d, speed) { const r = G.list[ri]; d = clamp(d, 0, r.len); return { ri, d, k: segOf(r, d), dir: Math.random() < .5 ? 1 : -1, speed }; }

let carG = null, allG = null;
const cars = [], people = [];
let carMesh = null, carLights = null, peopleMesh = null;
function initTraffic() {
  const carRoads = roads.filter(r => r.kind === 'v' && r.len > 20);
  const walkRoads = roads.filter(r => r.kind !== 'r' && r.len > 8);
  carG = buildGraph(carRoads); allG = buildGraph(walkRoads);
  const carRnd = rng(7), NC = 520;
  for (let i = 0; i < NC && carRoads.length; i++) {
    const ri = Math.floor(carRnd() * carRoads.length);
    cars.push({ w: newWalker(carG, ri, carRnd() * carRoads[ri].len, 5 + carRnd() * 8), col: carRnd() });
  }
  // car bodies
  const body = new THREE.BoxGeometry(1.8, 0.7, 4.2).translate(0, 0.75, 0), cab = new THREE.BoxGeometry(1.6, 0.6, 2.2).translate(0, 1.4, -0.2);
  const merge = (list) => { const P = [], A = []; for (const { g, part } of list) { const ng = g.toNonIndexed(), pos = ng.attributes.position.array; for (let i = 0; i < pos.length; i += 3) { P.push(pos[i], pos[i + 1], pos[i + 2]); A.push(part, .5, 0); } } const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('aPart', new THREE.Float32BufferAttribute(A, 3)); return g; };
  const cg = merge([{ g: body, part: 0 }, { g: cab, part: 1 }]);
  carMesh = mkInst(cg, cars.length, SH.instMaterial('car'));
  const pal = [[.55, .55, .57], [.08, .08, .09], [.75, .75, .76], [.45, .08, .07], [.1, .16, .35], [.58, .5, .3], [.2, .24, .22]];
  const A = carMesh.geometry.attributes; cars.forEach((c, i) => { const p = pal[Math.floor(c.col * pal.length)]; A.aCol.setXYZ(i, p[0], p[1], p[2]); A.aSc.setXYZW(i, 1, 1, 1, c.col); });
  carLights = glowPoints(cars.flatMap(() => [0, 0, 0, 0].map(() => [0, 0, 0, 0, 0, 0, 0, 0.8])), 2.4, 10);
  { const C = carLights.geometry.attributes.aCol; cars.forEach((c, i) => { for (let j = 0; j < 4; j++) C.setXYZW(i * 4 + j, ...(j < 2 ? [2.3, 2.0, 1.5] : [2.2, .18, .08]), 0); }); C.needsUpdate = true; }
  // pedestrians
  const pr = rng(11), NP = 420;
  for (let i = 0; i < NP && walkRoads.length; i++) { const ri = Math.floor(pr() * walkRoads.length); people.push({ w: newWalker(allG, ri, pr() * walkRoads[ri].len, 1.1 + pr() * .6), lane: (pr() < .5 ? 1 : -1) * (walkRoads[ri].kind === 'p' ? .4 * pr() : walkRoads[ri].w / 2 + 1.4), c: pr() }); }
  const pg = merge([{ g: new THREE.CylinderGeometry(.2, .24, 1.25, 6).translate(0, .85, 0), part: 0 }, { g: new THREE.SphereGeometry(.15, 6, 4).translate(0, 1.62, 0), part: 1 }]);
  peopleMesh = mkInst(pg, people.length, SH.instMaterial('person'));
  { const A2 = peopleMesh.geometry.attributes; const jac = [[.8, .2, .15], [.15, .3, .7], [.1, .1, .12], [.75, .75, .7], [.2, .5, .25], [.7, .5, .1]]; people.forEach((p, i) => { const c = jac[Math.floor(p.c * jac.length)]; A2.aCol.setXYZ(i, ...c); A2.aSc.setXYZW(i, 1, 1, 1, p.c); }); }
}
function mkInst(base, N, mat) {
  const g = new THREE.InstancedBufferGeometry(); g.index = base.index; g.attributes.position = base.attributes.position; g.attributes.aPart = base.attributes.aPart;
  g.setAttribute('aPos', new THREE.InstancedBufferAttribute(new Float32Array(N * 4), 4)); g.setAttribute('aSc', new THREE.InstancedBufferAttribute(new Float32Array(N * 4), 4)); g.setAttribute('aCol', new THREE.InstancedBufferAttribute(new Float32Array(N * 3), 3));
  g.instanceCount = N; const m = new THREE.Mesh(g, mat); m.frustumCulled = false; scene.add(m); return m;
}
function updateTraffic(dt) {
  if (!carMesh) return;
  const P = carLights.geometry.attributes.position, A = carMesh.geometry.attributes.aPos;
  cars.forEach((c, i) => {
    stepWalker(carG, c.w, dt);
    const r = carG.list[c.w.ri], lane = r.w * 0.2, p = walkerPos(carG, c.w, lane), nx = -p.dz, nz = p.dx, f = 1.6;
    A.setXYZW(i, p.x, p.y + 0.1, p.z, Math.atan2(p.dx, p.dz));
    const set = (j, fx, side, y) => P.setXYZ(i * 4 + j, p.x + p.dx * fx + nx * side, p.y + y, p.z + p.dz * fx + nz * side);
    set(0, f, .65, .75); set(1, f, -.65, .75); set(2, -f, .65, .85); set(3, -f, -.65, .85);
  });
  P.needsUpdate = true; A.needsUpdate = true;
  const B = peopleMesh.geometry.attributes.aPos;
  people.forEach((c, i) => { stepWalker(allG, c.w, dt); const p = walkerPos(allG, c.w, c.lane); B.setXYZW(i, p.x, p.y + 0.15, p.z, Math.atan2(p.dx, p.dz)); });
  B.needsUpdate = true;
}

/* ============================================================ residents */
const DIST_RU = { pecherskyi: 'Печерский', shevchenkivskyi: 'Шевченковский', podilskyi: 'Подольский', holosiivskyi: 'Голосеевский', solomianskyi: 'Соломенский', obolonskyi: 'Оболонский', dniprovskyi: 'Днепровский', darnytskyi: 'Дарницкий', sviatoshynskyi: 'Святошинский', desnianskyi: 'Деснянский' };
// district anchors in real Kyiv coordinates. REAL = the district really lies here; APPROX = the district is outside the mapped area, anchor is a labelled approximation on its side of the map
const ANCH_LL = { podilskyi: [50.4640, 30.5170], pecherskyi: [50.4415, 30.5470], shevchenkivskyi: [50.4505, 30.5105], dniprovskyi: [50.4415, 30.5840],      // REAL
  holosiivskyi: [50.4260, 30.5260], solomianskyi: [50.4380, 30.4960], obolonskyi: [50.4680, 30.5400], darnytskyi: [50.4290, 30.5870], sviatoshynskyi: [50.4590, 30.4950], desnianskyi: [50.4690, 30.5880] }; // APPROX
const ANCHOR = IS_KYIV ? Object.fromEntries(Object.entries(ANCH_LL).map(([k, v]) => [k, toXZ(v[0], v[1])]))
  // other cities: the sim only has Kyiv residents, so every district anchor is a deterministic spot 150-750 m around the city centre
  : new Proxy({}, { get: (o, k) => { if (typeof k !== 'string') return undefined; if (!o[k]) { let h = 7; for (const ch of k) h = (h * 31 + ch.charCodeAt(0)) >>> 0; const a = (h % 1000) / 1000 * 6.283, rr = 150 + ((h >>> 10) % 600); o[k] = [Math.cos(a) * rr, Math.sin(a) * rr]; } return o[k]; } });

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
const haloMat = SH.glowPointsMaterial(14, 40, false); glowMats.push(haloMat);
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
  res.pos = new V3(); const p = walkerPos(allG, res.w, res.lane); res.pos.set(p.x, p.y, p.z);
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
  if (!demo) Social.setWorld(d);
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
function feed(events) {
  for (const e of events) {
    Social.ingest([e], true);
    const p = e.payload || {}; const div = document.createElement('div');
    const lines = Social.describe(e);
    if (lines.length) { const l = lines[0]; div.style.borderLeftColor = l.color; div.textContent = l.text; $('feed').appendChild(div); }
    else if (e.kind === 'reflected' && p.thought) { const r = R.byId.get(p.id ?? e.subject); div.innerHTML = `<b>${esc(r ? r.name : '')}</b> — ${esc(String(p.thought).slice(0, 110))}`; $('feed').appendChild(div); }
    else continue;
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
  ${th ? `<div class="th"><small>${esc(th[0])} · последняя мысль</small>${esc(th[1])}</div>` : ''}${R.demo ? '' : Social.cardExtras(r.id)}`;
  card.querySelector('.x').onclick = () => select(null);
  Social.bindCard(card);
  card.classList.add('open');
}
function select(r) { R.selected = r; renderCard(); if (r) { setMode(RES_MODE, r); } }
Social.init({ onOpenResident: id => { const r = R.byId.get(Number(id)); if (r) select(r); }, button: $('socbtn'), moodMax: 100, onChange: () => { if (R.selected) renderCard(); } });


/* ============================================================ business signs + conversation arcs (social layer) */
const SOC = { rects: [], sorted: [], signs: new Map(), sig: '', root: new THREE.Group(), arcs: [], arcGeo: null, arcLines: null, packets: null, nextPairs: 0, usedSites: new Set(), wasDim: false };
SOC.root.renderOrder = 12; scene.add(SOC.root);
const MAX_ARCS = 28, ARC_SEG = 28, STRANDS = 3;

function signTexture(b) {
  const k = kindOf(b.archetype), W = 512, H = 176, c = document.createElement('canvas'); c.width = W; c.height = H;
  const x = c.getContext('2d'), col = b.open ? k.c : '#5d6580';
  const rr = (px, py, w, h, rad) => { x.beginPath(); x.moveTo(px + rad, py); x.arcTo(px + w, py, px + w, py + h, rad); x.arcTo(px + w, py + h, px, py + h, rad); x.arcTo(px, py + h, px, py, rad); x.arcTo(px, py, px + w, py, rad); x.closePath(); };
  x.fillStyle = b.open ? 'rgba(5,8,20,.82)' : 'rgba(8,10,20,.6)'; rr(14, 14, W - 28, H - 28, 26); x.fill();
  x.shadowColor = col; x.shadowBlur = b.open ? 26 : 0; x.lineWidth = 7; x.strokeStyle = col; rr(14, 14, W - 28, H - 28, 26); x.stroke();
  x.shadowBlur = 0; x.lineWidth = 2; x.strokeStyle = 'rgba(255,255,255,.55)'; if (b.open) { rr(20, 20, W - 40, H - 40, 21); x.stroke(); }
  x.textAlign = 'center'; x.textBaseline = 'middle';
  let size = 66; const fam = "'Unbounded','Onest',system-ui,sans-serif";
  const name = b.name.length > 30 ? b.name.slice(0, 29) + '…' : b.name;
  do { x.font = `600 ${size}px ${fam}`; size -= 3; } while (x.measureText(name).width > W - 90 && size > 24);
  x.shadowColor = col; x.shadowBlur = b.open ? 22 : 0; x.fillStyle = b.open ? '#fff' : '#9aa1b8'; x.fillText(name, W / 2, 80);
  x.shadowBlur = 0; x.font = `500 25px ${fam}`; x.fillStyle = col; x.fillText((b.open ? k.ru : 'закрыт · ' + k.ru).toUpperCase().split('').join(' '), W / 2, 134);
  if (!b.open) { x.strokeStyle = 'rgba(255,84,112,.8)'; x.lineWidth = 5; x.beginPath(); x.moveTo(60, 30); x.lineTo(W - 60, H - 30); x.stroke(); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
function placeSign(b) {
  const a = ANCHOR[b.district] || [0, 0], rnd = rng(b.id * 19 + 7);
  const tx = a[0] + (rnd() - .5) * 360, tz = a[1] + (rnd() - .5) * 360;
  let best = -1, bd = 1e12;
  for (let i = 0; i < bsites.length; i++) { if (SOC.usedSites.has(i)) continue; const s = bsites[i], d = (s[0] - tx) ** 2 + (s[2] - tz) ** 2; if (d < bd) { bd = d; best = i; } }
  if (best < 0) return new V3(tx, 30, tz);
  SOC.usedSites.add(best); const s = bsites[best]; return new V3(s[0], s[1], s[2]);
}
function syncSigns() {
  const list = Social.businesses();
  const sig = list.map(b => b.id + (b.open ? 'o' : 'c')).join(',');
  if (sig === SOC.sig || !bsites.length || !CITY.ready) return; SOC.sig = sig;
  for (const s of SOC.signs.values()) { SOC.root.remove(s.sprite); s.sprite.material.map.dispose(); s.sprite.material.dispose(); }
  SOC.signs.clear(); SOC.usedSites.clear();
  if (SOC.poles) { SOC.root.remove(SOC.poles); SOC.poles.geometry.dispose(); }
  if (SOC.bases) { SOC.root.remove(SOC.bases); SOC.bases.geometry.dispose(); }
  const P = [], BP = [], BC = [], BS = [];
  for (const b of [...list].sort((p, q) => (q.open - p.open) || (q.revenue_last_uah - p.revenue_last_uah))) {
    const roof = placeSign(b), k = kindOf(b.archetype), tc = new THREE.Color(b.open ? k.c : '#4a5068');
    const mat = new THREE.SpriteMaterial({ map: signTexture(b), transparent: true, depthWrite: false, toneMapped: false, fog: false, opacity: b.open ? 1 : 0.5 });
    const sprite = new THREE.Sprite(mat); sprite.center.set(0.5, 0); sprite.renderOrder = 13;
    const pos = new V3(roof.x, roof.y + 16, roof.z); sprite.position.copy(pos);
    SOC.root.add(sprite); SOC.signs.set(b.id, { b, sprite, pos, k, fade: 0 });
    P.push(roof.x, roof.y, roof.z, pos.x, pos.y, pos.z);
    BP.push(roof.x, roof.y + 0.5, roof.z); const m = b.open ? 2.4 : 0.35; BC.push(tc.r * m, tc.g * m, tc.b * m, b.open ? 0.5 + hash(b.id) * 0.6 : 0); BS.push(b.open ? 5 : 3);
  }
  const pg = new THREE.BufferGeometry(); pg.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
  SOC.poles = new THREE.LineSegments(pg, new THREE.LineBasicMaterial({ color: 0x7f8cc0, transparent: true, opacity: .55, fog: false })); SOC.poles.frustumCulled = false; SOC.root.add(SOC.poles);
  const bg = new THREE.BufferGeometry(); bg.setAttribute('position', new THREE.Float32BufferAttribute(BP, 3)); bg.setAttribute('aCol', new THREE.Float32BufferAttribute(BC, 4)); bg.setAttribute('aSize', new THREE.Float32BufferAttribute(BS, 1));
  if (!SOC.baseMat) { SOC.baseMat = SH.glowPointsMaterial(5, 26, false); glowMats.push(SOC.baseMat); }
  SOC.bases = new THREE.Points(bg, SOC.baseMat); SOC.bases.frustumCulled = false; SOC.bases.renderOrder = 11; SOC.root.add(SOC.bases);
  SOC.sorted = [...SOC.signs.values()]; // already inserted in priority order (open first, by revenue)
  const open = list.filter(b => b.open).length;
  $('lg-biz').innerHTML = `<i style="background:#ffb347"></i>бизнесов открыто <b>${open}</b> · закрыто <b>${list.length - open}</b>`;
}
function initArcs() {
  SOC.arcGeo = new THREE.BufferGeometry();
  SOC.arcGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(MAX_ARCS * ARC_SEG * 6 * STRANDS), 3));
  SOC.arcGeo.setAttribute('color', new THREE.BufferAttribute(new Float32Array(MAX_ARCS * ARC_SEG * 6 * STRANDS), 3));
  SOC.arcLines = new THREE.LineSegments(SOC.arcGeo, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false, fog: false }));
  SOC.arcLines.frustumCulled = false; SOC.arcLines.renderOrder = 12; SOC.root.add(SOC.arcLines);
  const pg = new THREE.BufferGeometry();
  pg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(MAX_ARCS * 3), 3));
  pg.setAttribute('aCol', new THREE.BufferAttribute(new Float32Array(MAX_ARCS * 4), 4));
  pg.setAttribute('aSize', new THREE.BufferAttribute(new Float32Array(MAX_ARCS).fill(5), 1));
  const pm = SH.glowPointsMaterial(7, 30, false); glowMats.push(pm);
  SOC.packets = new THREE.Points(pg, pm); SOC.packets.frustumCulled = false; SOC.packets.renderOrder = 14; SOC.root.add(SOC.packets);
}
initArcs();
function refreshPairs() {
  let list = Social.activePairs(360, MAX_ARCS).map(p => ({ ...p, dim: false }));
  let dim = false;
  if (list.length < 4) { list = Social.recentPairs(8).map(p => ({ ...p, dim: true })); dim = true; }
  SOC.arcs = list.filter(p => R.byId.has(p.a) && R.byId.has(p.b));
  $('lg-arc').innerHTML = SOC.arcs.length ? `<i style="background:#4de1a6"></i>${dim ? 'последние переписки' : 'идут переписки'} <b>${SOC.arcs.length}</b>` : '';
}
const _ca = new V3(), _cb = new V3(), _cp = new V3(), AMB = new THREE.Color('#ffb347'), MIN = new THREE.Color('#4de1a6');
function updateSocial3D(dt) {
  if (tAcc > SOC.nextPairs) { SOC.nextPairs = tAcc + 2; syncSigns(); refreshPairs(); }
  // signs keep a roughly constant on-screen size
  // and are de-cluttered greedily: busiest businesses claim screen space first, the rest fade to just a glow
  const vh = innerHeight, k = 2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)), rects = SOC.rects; rects.length = 0;
  const fadeK = Math.min(1, dt * 7);
  for (const s of SOC.sorted) {
    const d = camera.position.distanceTo(s.pos), wpx = s.b.open ? 132 : 96;
    const w = clamp(wpx * d * k / vh, 14, 170), hpx = wpx * 176 / 512;
    s.sprite.scale.set(w, w * 176 / 512, 1);
    const sc = screenOf(s.pos, s.pos.y);
    const r0 = [sc.x - wpx / 2 - 4, sc.y - hpx - 4, sc.x + wpx / 2 + 4, sc.y + 4];
    let ok = sc.z < 1 && r0[2] > 0 && r0[0] < innerWidth && r0[3] > 0 && r0[1] < vh;
    if (ok) for (const q of rects) if (r0[0] < q[2] && r0[2] > q[0] && r0[1] < q[3] && r0[3] > q[1]) { ok = false; break; }
    if (ok) rects.push(r0);
    s.fade += ((ok ? 1 : 0) - s.fade) * fadeK;
    s.sprite.visible = s.fade > 0.03;
    s.sprite.material.opacity = s.fade * (s.b.open ? 1 : 0.5) * (d < 60 ? clamp((d - 20) / 40, 0, 1) : 1);
  }
  // arcs between residents who are in a message conversation
  const G = SOC.arcGeo, Pa = G.attributes.position.array, Ca = G.attributes.color.array, PK = SOC.packets.geometry;
  let o = 0, n = 0;
  SOC.arcs.forEach((p, i) => {
    const A = R.byId.get(p.a), B = R.byId.get(p.b); if (!A || !B) return;
    _ca.set(A.pos.x, A.pos.y + 9, A.pos.z); _cb.set(B.pos.x, B.pos.y + 9, B.pos.z);
    const dist = _ca.distanceTo(_cb), h = 22 + dist * 0.22, phase = (tAcc * 0.32 + i * 0.173) % 1;
    const fresh = p.dim ? 0.45 : clamp(1.1 - p.age / 420, 0.45, 1.1);
    for (let st = 0; st < STRANDS; st++) {
      const dy = (st - 1) * 0.55, dx = (st - 1) * 0.35, br = st === 1 ? 1 : 0.55; let px = 0, py = 0, pz = 0;
      for (let s = 0; s <= ARC_SEG; s++) {
        const u = s / ARC_SEG; _cp.lerpVectors(_ca, _cb, u); _cp.y += Math.sin(Math.PI * u) * h + dy; _cp.x += dx;
        if (s > 0) { // colour: amber at sender -> mint at recipient, with a travelling comet pulse
          Pa[o] = px; Pa[o + 1] = py; Pa[o + 2] = pz; Pa[o + 3] = _cp.x; Pa[o + 4] = _cp.y; Pa[o + 5] = _cp.z;
          const dd = (phase - u + 1) % 1, g = Math.exp(-dd * dd / 0.014), e = (0.9 + 3.2 * g) * fresh * br;
          const cr = AMB.r + (MIN.r - AMB.r) * u, cg = AMB.g + (MIN.g - AMB.g) * u, cb = AMB.b + (MIN.b - AMB.b) * u;
          Ca[o] = Ca[o + 3] = cr * e; Ca[o + 1] = Ca[o + 4] = cg * e; Ca[o + 2] = Ca[o + 5] = cb * e; o += 6;
        }
        px = _cp.x; py = _cp.y; pz = _cp.z;
      }
    }
    // travelling packet (glow point)
    _cp.lerpVectors(_ca, _cb, phase); _cp.y += Math.sin(Math.PI * phase) * h;
    PK.attributes.position.setXYZ(n, _cp.x, _cp.y, _cp.z);
    const m = 4.5 * fresh; PK.attributes.aCol.setXYZW(n, (AMB.r + (MIN.r - AMB.r) * phase) * m, (AMB.g + (MIN.g - AMB.g) * phase) * m, (AMB.b + (MIN.b - AMB.b) * phase) * m, 0);
    n++;
  });
  for (; o < Pa.length; o++) { Pa[o] = 0; Ca[o] = 0; }
  for (let i = n; i < MAX_ARCS; i++) { PK.attributes.aCol.setXYZW(i, 0, 0, 0, 0); PK.attributes.position.setXYZ(i, 0, -50, 0); }
  G.attributes.position.needsUpdate = true; G.attributes.color.needsUpdate = true; PK.attributes.position.needsUpdate = true; PK.attributes.aCol.needsUpdate = true;
}
function pickSign(x, y) {
  let best = null, bd = 1e9;
  for (const s of SOC.signs.values()) {
    const sc = screenOf(s.pos, s.pos.y); if (sc.z > 1) continue;
    const d = camera.position.distanceTo(s.pos), wpx = s.sprite.scale.x * innerHeight / (d * 2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2))), hpx = wpx * 176 / 512;
    if (Math.abs(x - sc.x) < wpx / 2 && y < sc.y + 4 && y > sc.y - hpx - 4) { const dd = Math.abs(x - sc.x) + Math.abs(y - sc.y + hpx / 2); if (dd < bd) { bd = dd; best = s; } }
  }
  return best;
}

/* ============================================================ camera */
const cam = { tgt: new V3(0, 0, 0), r: 2200, th: 1.25, ph: 0.3 };
const goal = { tgt: new V3(0, 0, 0), r: 2200, th: 1.25, ph: 0.3 };
let mode = 1, lastInput = -99;
const PRESETS = {};
// view presets come from data/cities.json (type: at | street | resident | bridge | river | statue | kyivbank); missing ones are generated
const PRESET_LIST = (() => {
  const list = (CFG.presets && CFG.presets.length ? CFG.presets : [
    { k: '1', t: 'Обзор', type: 'at', ll: CFG.centre, r: 2200, ph: 0.4, th: 0.8, dy: 10 }, { k: '2', t: 'Улица', type: 'street', near: CFG.centre },
    { k: '3', t: 'Житель', type: 'resident' }, { k: '4', t: 'Река', type: 'river' }, { k: '5', t: 'Мост', type: 'bridge' }]).slice(0, 9);
  if (!list.some(p => p.type === 'resident')) list.splice(Math.min(2, list.length), 0, { t: 'Житель', type: 'resident' });
  return list.slice(0, 9).map((p, i) => ({ ...p, k: String(i + 1) }));
})();
const RES_MODE = PRESET_LIST.findIndex(p => p.type === 'resident') + 1;

/* ============================================================ UI: title, city chips, view buttons, note */
$('kicker').textContent = `AI World · ${CFG.name}`;
document.querySelector('.place-back').href = './#/planet?city=' + encodeURIComponent(planetId(CITY_ID));
$('country').textContent = [CFG.country, `${CFG.extent_km[0]} × ${CFG.extent_km[1]} км`].filter(Boolean).join(' · ');
$('note').innerHTML = `<i>${esc(CFG.note || CFG.name)}</i><span class="ico">i</span><div class="more">геометрия — OpenStreetMap, <b>текущие данные</b> (не снимок 2019 года): здания, улицы, вода, парки, мосты. Высоты зданий — из тегов <code>height</code> / <code>building:levels</code>, где их нет — оценка по площади; рельеф ${CFG.terrain === 'kyiv' ? 'правого берега приблизителен' : CFG.hills && CFG.hills.length ? 'холмы заданы вручную (в OSM нет высот)' : 'плоский'}.${IS_KYIV ? ' Районы жителей: реальные — Подольский, Шевченковский, Печерский, Днепровский; остальные — условные якоря у края карты.' : ' Жители симуляции пока только киевские — здесь они показаны рядом с центром (условно).'}</div>`;
$('views').innerHTML = PRESET_LIST.map(p => `<button data-v="${p.k}"${p.k === '1' ? ' class="on"' : ''}><kbd>${p.k}</kbd>${esc(p.t)}</button>`).join('');
$('cities').innerHTML = CITIES.cities.map(c => `<a href="?city=${c.id}" data-id="${c.id}" class="${c.id === CITY_ID ? 'on' : ''}" title="${esc(c.name_en)} · ${esc(c.country)}">${esc(c.name)}</a>`).join('');
$('cities').querySelector('.on')?.setAttribute('aria-current', 'page');
$('cities').addEventListener('click', e => { const a = e.target.closest('a'); if (!a) return; e.preventDefault(); if (a.dataset.id === CITY_ID) return; const u = new URLSearchParams(location.search); u.set('city', a.dataset.id); location.search = u.toString(); });
function lmByName(re) { return CITY.landmarks.find(l => re.test(l.n)); }
function bridgeSpot(re, over) { // a real bridge from the OSM road data: name regexp, or the longest bridge over water
  let best = null;
  for (const r of roads) { if (!r.br || r.kind !== 'v' && r.kind !== 'r' && r.kind !== 'p') continue; if (re && !re.test(r.name || '')) continue; if (!re && !waterAt(r.pts[r.pts.length >> 1].x, r.pts[r.pts.length >> 1].z)) continue; if (!best || r.len > best.len) best = r; }
  return best;
}
function streetSpot(near) { // a primary / secondary street near the given lat/lon
  const mm = near ? toXZ(near[0], near[1]) : [0, 0];
  let best = null, bd = 1e12;
  for (const r of roads) if ((r.cls === 'primary' || r.cls === 'secondary' || r.cls === 'tertiary') && r.len > 60 && !r.br)
    for (let k = 0; k < r.pts.length - 2; k++) { const a = r.pts[k], b = r.pts[k + 2], d = Math.hypot((a.x + b.x) / 2 - mm[0], (a.z + b.z) / 2 - mm[1]) + (r.cls === 'tertiary' ? 80 : 0); if (d < bd && r.cum[k + 2] - r.cum[k] > 30) { bd = d; best = { a, b }; } }
  return best;
}
function riverSpot() { // a camera over the water, looking along the river: the water point nearest the centre that belongs to a real river (water runs >= 450 m along some axis)
  if (!CITY.lc) return null;
  const bcell = new Set(); for (const r of roads) if (r.br) for (const p of r.pts) bcell.add(Math.round(p.x / 90) + ',' + Math.round(p.z / 90));
  const nearBridge = (x, z) => { const cx = Math.round(x / 90), cz = Math.round(z / 90); for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) if (bcell.has((cx + i) + ',' + (cz + j))) return true; return false; };
  const cand = [];
  for (let x = LC.x0; x < LC.x0 + LC.w; x += 40) for (let z = LC.z0; z < LC.z0 + LC.h; z += 40) if (waterAt(x, z)) cand.push([x, z, Math.hypot(x, z)]);
  cand.sort((p, q) => p[2] - q[2]);
  const axisOf = (x, z) => { let ax = 0, ext = 0; for (let a = 0; a < 12; a++) { const th = a * Math.PI / 12; let e = 0; for (const sgn of [1, -1]) for (let d = 20; d < 1200; d += 20) { if (!waterAt(x + Math.sin(th) * d * sgn, z + Math.cos(th) * d * sgn)) break; e += 20; } if (e > ext) { ext = e; ax = th; } } return { ax, ext }; };
  let best = null, bext = 0;
  for (let i = 0; i < cand.length && i < 6000; i += 1) {
    const c = cand[i]; if (nearBridge(c[0], c[1])) continue;
    const r = axisOf(c[0], c[1]); if (r.ext > bext) { bext = r.ext; best = { c, ax: r.ax, ext: r.ext }; }
    if (r.ext >= 450) { best = { c, ax: r.ax, ext: r.ext }; break; }
  }
  if (!best) return null;
  const dir = [Math.sin(best.ax), Math.cos(best.ax)], bx = best.c[0], bz = best.c[1];
  let sgn = 1; if (!waterAt(bx + dir[0] * 300, bz + dir[1] * 300) && waterAt(bx - dir[0] * 300, bz - dir[1] * 300)) sgn = -1;
  return { x: bx - dir[0] * sgn * 120, z: bz - dir[1] * sgn * 120, th: Math.atan2(dir[0] * sgn, dir[1] * sgn), len: best.ext };
}
function computePresets() {
  PRESET_LIST.forEach((p, i) => {
    if (p.type === 'street') PRESETS[i] = streetSpot(p.near);
    else if (p.type === 'bridge') PRESETS[i] = (p.re && bridgeSpot(new RegExp(p.re, 'i'))) || bridgeSpot(null);
    else if (p.type === 'river') PRESETS[i] = riverSpot();
  });
  for (const l of CITY.landmarks) if (l.pend) { const r = l.pend === 'metro' ? bridgeSpot(/метро|metro/i) : l.pend === 'paton' ? bridgeSpot(/патон|paton/i) : l.pend === 'podil' ? bridgeSpot(/Подільськ|Подольск/i) : bridgeSpot(/пішох|пешех|pedestrian|парков/i); if (r) { const p = r.pts[r.pts.length >> 1]; l.x = p.x; l.z = p.z; l.y = p.y; l.found = true; } }
}
function groundAt(x, z) { return waterAt(x, z) ? 0 : landH(x, z); }
function setMode(m, resident) {
  const P = PRESET_LIST[m - 1]; if (!P) return;
  mode = m; R.follow = null;
  document.querySelectorAll('#views button').forEach(b => markChoice(b, +b.dataset.v === m));
  const at = (lat, lon, r, ph, th, dy = 0) => { const [x, z] = toXZ(lat, lon); goal.tgt.set(x, groundAt(x, z) + dy, z); goal.r = r; goal.ph = ph; goal.th = th; };
  const spot = PRESETS[m - 1];
  if (P.type === 'at') at(P.ll[0], P.ll[1], P.r, P.ph, P.th, P.dy || 0);
  else if (P.type === 'street') {
    if (spot) { const s = spot, dx = s.b.x - s.a.x, dz = s.b.z - s.a.z, l = Math.hypot(dx, dz), ux = dx / l, uz = dz / l; goal.tgt.set(s.a.x + ux * 40 - uz * 2, s.a.y + 4.5, s.a.z + uz * 40 + ux * 2); goal.r = 52; goal.ph = 0.05; goal.th = Math.atan2(-ux, -uz); }
    else at(CFG.centre[0], CFG.centre[1], 300, 0.2, 0.5, 4);
  }
  else if (P.type === 'resident') { R.follow = resident || R.selected || R.list[0]; goal.r = 150; goal.ph = 0.5; if (R.follow) { goal.tgt.set(R.follow.pos.x, R.follow.pos.y + 4, R.follow.pos.z); } }
  else if (P.type === 'kyivbank') { const [, z] = toXZ(50.4497, 30.54), j = clamp(Math.floor((z - LC.z0) / LC.px), 0, LC.H - 1), xw = CITY.rowW ? CITY.rowW[j] : -100; goal.tgt.set(xw + 220, 6, z); goal.r = 360; goal.ph = 0.16; goal.th = -1.25; }
  else if (P.type === 'bridge') { const b = spot; if (b) { const i0 = Math.floor(b.pts.length * .30), a = b.pts[i0], c = b.pts[Math.min(i0 + 4, b.pts.length - 1)], dx = c.x - a.x, dz = c.z - a.z, l = Math.hypot(dx, dz) || 1, ux = dx / l, uz = dz / l; goal.tgt.set(a.x, a.y + 6, a.z); goal.r = 130; goal.ph = 0.16; goal.th = Math.atan2(-ux, -uz); } }
  else if (P.type === 'river') { if (spot) { goal.tgt.set(spot.x, 6, spot.z); goal.r = 420; goal.ph = 0.15; goal.th = spot.th; } }
  else if (P.type === 'statue') { const l = lmByName(/Родина/); const x = l ? l.x : 700, z = l ? l.z : 2000; goal.tgt.set(x, (l ? l.y : 80) + 60, z); goal.r = 520; goal.ph = 0.08; goal.th = 1.25; }
}
function updateCamera(dt) {
  if (R.follow) goal.tgt.set(R.follow.pos.x, R.follow.pos.y + 4, R.follow.pos.z);
  const still = document.documentElement.classList.contains('still');
  if (!still && mode === 1 && performance.now() / 1000 - lastInput > 4) goal.th += dt * 0.5 * 0.05 * Math.cos(tAcc * 0.05);
  const k = still ? 1 : 1 - Math.exp(-dt * (R.follow ? 3.2 : 2.6));
  cam.tgt.lerp(goal.tgt, R.follow ? Math.max(k, 0.1) : k);
  cam.r += (goal.r - cam.r) * k; cam.ph += (goal.ph - cam.ph) * k;
  cam.th += Math.atan2(Math.sin(goal.th - cam.th), Math.cos(goal.th - cam.th)) * k;
  const cp = Math.cos(cam.ph);
  const px = cam.tgt.x + cam.r * cp * Math.sin(cam.th), pz = cam.tgt.z + cam.r * cp * Math.cos(cam.th);
  camera.position.set(px, Math.max(cam.tgt.y + cam.r * Math.sin(cam.ph), groundAt(px, pz) + 1.7, 1.7), pz);
  camera.lookAt(cam.tgt);
  const near = clamp(cam.r * 0.006, 0.6, 8);
  if (Math.abs(near - camera.near) > near * 0.1) { camera.near = near; camera.updateProjectionMatrix(); reflCam.near = near; reflCam.updateProjectionMatrix(); }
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
    if (pinch) goal.r = clamp(goal.r * pinch / d, 25, 7000); pinch = d; return;
  }
  p.x = e.clientX; p.y = e.clientY;
  if (p.b === 2 || e.shiftKey) { // pan
    if (R.follow) return; const f = cam.r * 0.0016, sx = Math.sin(cam.th), cz = Math.cos(cam.th);
    goal.tgt.x += (-cz * dx + sx * dy) * f; goal.tgt.z += (sx * dx + cz * dy) * f;
    goal.tgt.x = clamp(goal.tgt.x, CITY.bounds[0] - 100, CITY.bounds[1] + 100); goal.tgt.z = clamp(goal.tgt.z, CITY.bounds[2] - 100, CITY.bounds[3] + 100); goal.tgt.y = groundAt(goal.tgt.x, goal.tgt.z);
  } else { goal.th -= dx * 0.0055; goal.ph = clamp(goal.ph + dy * 0.004, 0.02, 1.45); cam.th = goal.th; cam.ph = goal.ph; }
});
const up = e => {
  ptrs.delete(e.pointerId); pinch = 0; canvas.classList.remove('drag');
  if (downAt && moved < 6 && performance.now() - downAt.t < 500 && e.type === 'pointerup') pick(e.clientX, e.clientY);
};
canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up);
canvas.addEventListener('wheel', e => { e.preventDefault(); goal.r = clamp(goal.r * Math.exp(e.deltaY * 0.0011), 25, 7000); lastInput = performance.now() / 1000; }, { passive: false });
addEventListener('keydown', e => {
  if (e.target && /input|textarea/i.test(e.target.tagName)) return;
  if (/^[1-9]$/.test(e.key)) setMode(+e.key);
  if (e.key === 'Escape') select(null);
  if (e.key === 't' || e.key === 'T') setTod({ night: 'dusk', dusk: 'day', day: 'night' }[todName]);
});
document.querySelectorAll('#views button').forEach(b => b.onclick = () => setMode(+b.dataset.v));
const _v = new V3();
function screenOf(p, y = 2) { _v.set(p.x, y, p.z).project(camera); return { x: (_v.x * .5 + .5) * innerWidth, y: (-_v.y * .5 + .5) * innerHeight, z: _v.z }; }
function pick(x, y) {
  const sg = pickSign(x, y); if (sg) { Social.openBusiness(sg.b.id); return; }
  let best = null, bd = 34 * 34;
  for (const r of R.list) { const s = screenOf(r.pos, r.pos.y + 8); if (s.z > 1) continue; const d = (s.x - x) ** 2 + (s.y - y) ** 2; if (d < bd) { bd = d; best = r; } }
  if (best) select(best);
}

/* ============================================================ landmark labels */
const LMEL = [];
function initLandmarkLabels() {
  for (const l of CITY.landmarks) {
    const el = document.createElement('div'); el.className = 'lm' + (l.big ? ' big' : ''); el.innerHTML = `<i></i>${esc(l.n)}`; $('labels').appendChild(el);
    LMEL.push({ l, el, y: (l.y || 0) + (l.h || (l.statue ? 112 : l.dome ? 50 : 22)) });
  }
}
function updateLandmarks(rects = []) {
  for (const m of LMEL) {
    const d = camera.position.distanceTo(_v.set(m.l.x, m.l.y || 0, m.l.z));
    const far = m.l.big ? 7000 : 2600, near = 60;
    const sc = screenOf({ x: m.l.x, z: m.l.z }, m.y);
    let ok = d < far && d > near && sc.z < 1 && sc.x > -20 && sc.x < innerWidth + 20 && sc.y > -10 && sc.y < innerHeight + 10;
    const r0 = [sc.x - 8, sc.y - 10, sc.x + 18 + m.l.n.length * 8.2, sc.y + 14];
    if (ok) for (const q of rects) if (r0[0] < q[2] && r0[2] > q[0] && r0[1] < q[3] && r0[3] > q[1]) { ok = false; break; }
    if (ok) rects.push(r0);
    m.el.style.opacity = ok ? (d < 160 ? 0.5 : 1) : 0;
    m.el.style.transform = `translate(${sc.x.toFixed(1)}px,${(sc.y - 6).toFixed(1)}px)`;
  }
  return rects;
}

// Keep the selected label, then landmarks, then as many names as fit. The other
// residents keep their dots and original 3D picking; zooming in reveals more names.
// Never measure DOM inside the render loop.
function placeNames(labels) {
  const selected = labels.find(label => label.selected);
  const taken = updateLandmarks(selected ? [selected.box] : []);
  for (const { el, box, selected } of labels) {
    if (selected) { el.classList.remove('pin-only'); continue; }
    const [left, top, right, bottom] = box;
    const crowded = left < 0 || right > innerWidth || top < 0 || bottom > innerHeight ||
      taken.some(q => left < q[2] && right > q[0] && top < q[3] && bottom > q[1]);
    el.classList.toggle('pin-only', crowded);
    if (!crowded) taken.push(box);
  }
}

/* ============================================================ reflection pass for the Dnipro */
const _d = new V3();
function renderReflection() {
  if (!CITY.ready && !CITY.terrain) return;
  camera.getWorldDirection(_d);
  const c = camera.position;
  reflCam.position.set(c.x, -c.y, c.z); reflCam.up.set(0, 1, 0);
  reflCam.lookAt(c.x + _d.x, -(c.y + _d.y), c.z + _d.z);
  reflCam.updateMatrixWorld(); reflCam.projectionMatrix.copy(camera.projectionMatrix); reflCam.projectionMatrixInverse.copy(camera.projectionMatrixInverse);
  SH.REFL.uReflVP.value.multiplyMatrices(reflCam.projectionMatrix, reflCam.matrixWorldInverse);
  const was = [waterMesh.visible, resRoot.visible, SOC.root.visible]; waterMesh.visible = resRoot.visible = SOC.root.visible = false;
  sky.position.set(c.x, -c.y, c.z);
  renderer.setRenderTarget(reflRT); renderer.clear(); renderer.render(scene, reflCam); renderer.setRenderTarget(null);
  sky.position.copy(camera.position);
  [waterMesh.visible, resRoot.visible, SOC.root.visible] = was; SH.REFL.uHasRefl.value = 1;
}

/* ============================================================ loop */
resize();
$('err').style.display = 'none';
setMode(1); cam.tgt.copy(goal.tgt); cam.r = goal.r; cam.th = goal.th; cam.ph = goal.ph;
setTod(q.get('tod') || 'night'); tweenTod(1, true);
const clock = new THREE.Clock(); let tAcc = 0, frameN = 0, cityDone = false;
startCityLoad();
cityPromise.then(async () => {
  computePresets(); if (['street', 'bridge', 'river', 'resident', 'statue'].includes(PRESET_LIST[mode - 1] && PRESET_LIST[mode - 1].type)) setMode(mode); initLandmarkLabels(); initTraffic();
  // aviation lights on the tallest buildings
  if (CITY.beacons.length) { CITY.beacons.sort((a, b) => b[1] - a[1]); glowPoints(CITY.beacons.slice(0, 60).map(b => [b[0], b[1], b[2], 5.0, .15, .1, .35 + b[3] * .3, 3.2]), 3, 30); }
  const live = await loadWorld();
  if (live) {
    setInterval(loadWorld, 20000);
    try {
      const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
      ws.onmessage = ev => { try { const d = JSON.parse(ev.data); if (d.type === 'state' && d.world) applyWorld(d.world, false); else if (d.type === 'events') feed(d.events || []); } catch (e) { } };
    } catch (e) { }
  }
  cityDone = true; if (loadEl) loadEl.style.display = 'none';
  console.log('real.js ready: buildings', CITY.stats.buildings, 'tris', Math.round(CITY.stats.tris), 'trees', CITY.stats.trees, 'lamps', CITY.stats.lamps, 'roads', roads.length, 'cars', cars.length, 'live', live);
  if (window.__aiw) window.__aiw.ready = true;
  window.dispatchEvent(new Event('aiw:place-ready'));
}).catch(e => { console.error(e); if (loadEl) loadEl.textContent = 'ошибка загрузки города: ' + e.message; });
function frame() {
  const dt = Math.min(clock.getDelta(), 0.08); tAcc += dt; frameN++;
  SH.U.uTime.value = tAcc; finalPass.uniforms.uTime.value = tAcc;
  tweenTod(dt);
  if (cityDone) {
    updateTraffic(dt);
    updateSocial3D(dt);
    const labels = [];
    for (const r of R.list) {
      stepWalker(allG, r.w, dt); const p = walkerPos(allG, r.w, r.lane); r.pos.set(p.x, p.y, p.z);
      r.vis.g.position.copy(r.pos);
      const sel = R.selected === r; r.vis.bm.uniforms.uAmt.value = sel ? 1.5 : 1; r.vis.dm.uniforms.uAmt.value = sel ? 1.4 : 0.9;
      const s = screenOf(r.pos, r.pos.y + 6), dist = camera.position.distanceTo(r.pos);
      let hidden = false; if (!sel) for (const q of SOC.rects) if (s.x + 14 < q[2] && s.x + 124 > q[0] && s.y - 8 < q[3] && s.y + 14 > q[1]) { hidden = true; break; }
      const visible = s.z <= 1 && s.x >= -50 && s.x <= innerWidth + 50 && !hidden;
      r.vis.el.style.opacity = visible ? (sel || dist < 1800 ? 1 : .85) : 0;
      if (visible) labels.push({ el: r.vis.el, selected: sel,
        box: [s.x + 7, s.y - 14, s.x + 50 + r.name.length * 8 + (R.demo ? 38 : 0), s.y + 18] });
      r.vis.el.classList.toggle('sel', sel);
      r.vis.el.style.transform = `translate(${(s.x + 14).toFixed(1)}px,${(s.y - 8).toFixed(1)}px)`;
    }
    placeNames(labels);
  }
  updateCamera(dt);
  if (frameN % 20 === 1) updateTreeLOD(camera.position);
  renderReflection();
  composer.render();
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
window.__aiw = {
  signAt: () => { for (const s of SOC.sorted) if (s.fade > .9) { const c = screenOf(s.pos, s.pos.y + 3); return { x: c.x, y: c.y - 6, id: s.b.id }; } return null; },
  pairInfo: () => { const p = SOC.arcs[0]; if (!p) return null; const A = R.byId.get(p.a).pos, B = R.byId.get(p.b).pos; return { x: (A.x + B.x) / 2, z: (A.z + B.z) / 2, r: Math.max(160, A.distanceTo(B) * 1.3) }; },
  screen: i => screenOf(R.list[i].pos, R.list[i].pos.y + 8), goal, cam, camera, CITY, setTod, setMode, tod: () => todName, TOD,
  nBuildings: () => CITY.stats.buildings, roads: () => roads.length, cars: () => cars.length, residents: () => R.list.length, demo: () => R.demo, select: i => select(R.list[i]),
  go: (x, y, z, tx, ty, tz) => { cam.tgt.set(tx, ty, tz); goal.tgt.set(tx, ty, tz); const dx = x - tx, dy = y - ty, dz = z - tz; const r = Math.hypot(dx, dy, dz); cam.r = goal.r = r; cam.ph = goal.ph = Math.asin(dy / r); cam.th = goal.th = Math.atan2(dx, dz); },
  groundAt, ready: false, snap: () => { tweenTod(1, true); cam.tgt.copy(goal.tgt); cam.r = goal.r; cam.th = goal.th; cam.ph = goal.ph; },
};
