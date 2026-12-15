// AI World viewer: real simulation data over REST + WebSocket, rendered with Three.js.
import * as THREE from './vendor/three.module.min.js';
import { LAND } from './land.js';
import { Social } from './social.js';
import { Stats } from './stats.js';

const $ = id => document.getElementById(id);
const API = location.origin;
const WS_URL = (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws';

/* ---------------- state ---------------- */
const S = {
  world: null,
  byId: new Map(),
  districts: [],
  dName: new Map(),
  feed: [],              // {seq,t,date,text,color,subject}
  thoughts: new Map(),   // id -> [{date,text}]
  lastSeq: 0,
  running: false,
  ws: null,
  selected: null,
  history: [],           // {date, cash, mood}
};
const fmt = n => Math.round(n).toLocaleString('ru-RU').replace(/ /g, ' ');
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const hash = n => { let x = (n * 2654435761) >>> 0; x ^= x >>> 15; x = Math.imul(x, 2246822519) >>> 0; x ^= x >>> 13; return (x >>> 0) / 4294967296; };
const median = a => { if (!a.length) return 0; const s = [...a].sort((x, y) => x - y); const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const ruDate = iso => { const [y, m, d] = iso.split('-').map(Number); return `${d} ${MONTHS[m - 1]} ${y}`; };
const moodColor = m => new THREE.Color().setHSL(clamp(m) * 0.36, 0.9, 0.58);

/* ---------------- Russian sentences from events ---------------- */
const isF = r => r && /^(f|ж|female)/i.test(String(r.sex || ''));
const g = (r, m, f) => (isF(r) ? f : m);
const nm = id => { const r = S.byId.get(id); return r ? r.name.split(' ')[0] : `№${id}`; };
const dn = id => S.dName.get(id) || id;
const grn = n => `${fmt(n)} грн`;
function describe(ev) {
  const p = ev.payload || {};
  const sid = p.id ?? ev.subject;
  const who = nm(sid), r = S.byId.get(sid);
  const out = [];
  switch (ev.kind) {
    case 'reflected':
      out.push({ text: p.thought ? `${who} размышляет: «${p.thought}»` : `${who} обдумывает своё положение${p.reason ? ` (${p.reason})` : ''}`, color: '#7aa7ff', subject: sid });
      break;
    case 'action_resolved':
      for (const a of p.actions || []) {
        const k = a.primitive || {}, ok = a.ok !== false;
        let t = '', c = '#ffb454';
        const soc = Social.describeAction(ev, a);   // messages, posts, follows, business effects
        if (soc.length) { out.push(...soc); continue; }
        if (k.kind === 'buy') {
          const item = k.item || k.name || k.what || k.good || 'покупку';
          t = ok ? `${who} ${g(r, 'купил', 'купила')} ${item}${a.price ? ' за ' + grn(a.price) : ''}` : `${who} ${g(r, 'не смог', 'не смогла')} купить ${item}${a.note ? ` (${a.note})` : ''}`;
        } else if (k.kind === 'move') {
          const to = k.to ?? k.district ?? k.destination;
          t = `${who} ${g(r, 'отправился', 'отправилась')} ${to ? 'в район ' + dn(to) : 'в другое место'}`; c = '#8fe3ff';
        } else if (k.kind === 'say') {
          const to = k.to ?? k.target; const txt = k.text || k.message || k.content || '…';
          const askMoney = /ден|займ|одолж|гроши|гривн/i.test(txt);
          t = `${who}${to != null ? ' → ' + nm(to) : ''}: «${txt}»${askMoney && !/просит/.test(txt) ? '' : ''}`; c = '#44e0b0';
        } else if (k.kind === 'transfer') {
          const to = k.to ?? k.target;
          t = `${who} ${g(r, 'перевёл', 'перевела')} ${grn(k.amount ?? a.price ?? 0)}${to != null ? ' → ' + nm(to) : ''}`; c = '#44e0b0';
        } else if (k.kind === 'spend_time') {
          const what = k.activity || k.what || k.kind_of || a.note || 'занимается делами';
          t = `${who}: ${what}${a.minutes ? ` (${a.minutes} мин)` : ''}`; c = '#5c6a9a';
        } else if (k.kind === 'noop') {
          t = `${who} ${g(r, 'ничего не стал делать', 'ничего не стала делать')}${a.note ? ` (${a.note})` : ''}`; c = '#5c6a9a';
        } else continue;
        out.push({ text: t, color: c, subject: sid });
      }
      break;
    case 'business_closed': case 'creator_income': out.push(...Social.describe(ev)); break;
    case 'god': {
      const tg = Array.isArray(p.targets) ? (p.targets.length > 2 ? `${p.targets.length} жителей` : p.targets.map(nm).join(', ')) : 'все жители';
      out.push({ text: `⚡ Бог вмешался: ${tg} · ${(p.ops || []).length} опер.${p.note ? ' — «' + p.note + '»' : ''}`, color: '#ff5470', subject: Array.isArray(p.targets) && p.targets.length === 1 ? p.targets[0] : undefined });
      break;
    }
    case 'payday': out.push({ text: 'День зарплаты: на счета пришли деньги', color: '#ffb454' }); break;
    case 'living_costs': out.push({ text: 'Списаны коммунальные и бытовые расходы', color: '#8d96b8' }); break;
    case 'effects': out.push({ text: `Эффекты дня: ${sid != null ? nm(sid) : 'жители'}`, color: '#8d96b8', subject: sid }); break;
    case 'distress': out.push({ text: `${who} в тяжёлом положении${p.reason ? ': ' + p.reason : ''}`, color: '#ff5470', subject: sid }); break;
    case 'died': out.push({ text: `${who} ${g(r, 'умер', 'умерла')}${p.cause ? ' — ' + p.cause : ''}`, color: '#ff5470', subject: sid }); break;
    case 'born': out.push({ text: `В городе ${g(r, 'родился', 'родилась')} ${p.name || who}`, color: '#44e0b0', subject: sid }); break;
    case 'world_created': out.push({ text: 'Мир создан', color: '#ffb454' }); break;
    case 'reseeded': out.push({ text: 'Мир пересоздан с новым зерном', color: '#ffb454' }); break;
    default: out.push({ text: `${ev.kind}`, color: '#8d96b8', subject: sid });
  }
  return out;
}

/* ---------------- Three.js scene ---------------- */
const canvas = $('gl');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x05070f);
scene.fog = new THREE.FogExp2(0x05070f, 0.0075);
const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 800);
const planet = new THREE.Group(), city = new THREE.Group();
scene.add(planet, city);

function glowTex() {
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const x = c.getContext('2d'), gr = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(.25, 'rgba(255,255,255,.7)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = gr; x.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}
const GT = glowTex();
const glow = (color, size, op = 1) => {
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: GT, color, transparent: true, opacity: op, blending: THREE.AdditiveBlending, depthWrite: false }));
  s.scale.set(size, size, 1); return s;
};

/* --- Kyiv layout: x east, -z north. Dnipro flows between x=7..17 --- */
const LAYOUT = {
  sviatoshynskyi: [-38, -14], obolonskyi: [-9, -24], podilskyi: [-4, -10], shevchenkivskyi: [-23, -4],
  solomianskyi: [-33, 9], pecherskyi: [-6, 5], holosiivskyi: [-21, 21],
  desnianskyi: [31, -17], dniprovskyi: [31, 0], darnytskyi: [33, 18],
};
const BW = 17, BD = 12;
const centers = new Map();
function layoutFor(id, i) { return LAYOUT[id] || [-40 + (i % 5) * 20, -20 + Math.floor(i / 5) * 24]; }

const groundMat = new THREE.MeshBasicMaterial({ color: 0x0b1226, transparent: true, opacity: 0.9 });
const districtLabels = [];
function buildCity(districts) {
  while (city.children.length) city.remove(city.children[0]);
  centers.clear(); districtLabels.length = 0; $('labels').querySelectorAll('.tag.d').forEach(e => e.remove());
  // river
  const pts = [], N = 40;
  for (let i = 0; i <= N; i++) { const z = -34 + (i / N) * 74; pts.push([12 + Math.sin(z * 0.11) * 3.5, z]); }
  const pos = [];
  pts.forEach(([x, z]) => pos.push(x - 5, -0.3, z, x + 5, -0.3, z));
  const idx = [];
  for (let i = 0; i < N; i++) { const a = i * 2; idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
  const rg = new THREE.BufferGeometry(); rg.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); rg.setIndex(idx);
  const river = new THREE.Mesh(rg, new THREE.MeshBasicMaterial({ color: 0x143a8c, transparent: true, opacity: .55, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false }));
  city.add(river);
  const rl = glow(0x3b6bff, 1, 0); city.add(rl);
  const edgeMat = new THREE.LineBasicMaterial({ color: 0x3a4a8a, transparent: true, opacity: .7 });
  const bgeo = new THREE.BoxGeometry(1, 1, 1);
  districts.forEach((d, i) => {
    const [cx, cz] = layoutFor(d.id, i);
    centers.set(d.id, new THREE.Vector3(cx, 0, cz));
    const m = new THREE.Mesh(new THREE.PlaneGeometry(BW, BD).rotateX(-Math.PI / 2), groundMat); m.position.set(cx, 0, cz); city.add(m);
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(BW, BD).rotateX(-Math.PI / 2)), edgeMat); e.position.set(cx, 0.02, cz); city.add(e);
    // low-poly buildings with a few warm windows
    const n = 26, inst = new THREE.InstancedMesh(bgeo, new THREE.MeshBasicMaterial({ color: 0xffffff }), n);
    const dm = new THREE.Object3D(), col = new THREE.Color();
    const win = [];
    for (let k = 0; k < n; k++) {
      const h = 0.4 + hash(i * 100 + k) ** 2 * 2.2, w = 0.8 + hash(i * 100 + k + 50) * 0.9;
      const x = cx + (hash(i * 100 + k + 7) - .5) * (BW - 2), z = cz + (hash(i * 100 + k + 13) - .5) * (BD - 2);
      dm.position.set(x, h / 2, z); dm.scale.set(w, h, w); dm.updateMatrix(); inst.setMatrixAt(k, dm.matrix);
      inst.setColorAt(k, col.setHSL(0.62, 0.4, 0.025 + hash(k + i) * 0.025));
      if (hash(k * 3 + i) > 0.35) win.push(x, h * (0.3 + hash(k + 90) * 0.6), z + w / 2 + 0.01);
    }
    city.add(inst);
    const wg = new THREE.BufferGeometry(); wg.setAttribute('position', new THREE.Float32BufferAttribute(win, 3));
    city.add(new THREE.Points(wg, new THREE.PointsMaterial({ color: 0xffb454, size: 0.35, transparent: true, opacity: .75, fog: false })));
    const t = document.createElement('div'); t.className = 'tag d'; t.textContent = d.name; $('labels').appendChild(t);
    districtLabels.push({ el: t, pos: new THREE.Vector3(cx, 0.2, cz + BD / 2 + 1.2) });
  });
  city.add(dotsGroup, arcAll, arcSel);
}

/* --- residents (dots) --- */
const dotsGroup = new THREE.Group();
const dots = new Map(); // id -> {sprite, pos, from, to, t0, moving}
function homeOf(r) {
  const c = centers.get(r.district) || new THREE.Vector3();
  return new THREE.Vector3(c.x + (hash(r.id * 3 + 1) - .5) * (BW - 3), 1.6, c.z + (hash(r.id * 3 + 2) - .5) * (BD - 3));
}
const sizeOf = r => 1.5 + Math.log10(Math.max(r.cash_uah, 0) + 10) * 0.75;
function syncDots(animate) {
  const seen = new Set();
  for (const r of S.world.residents) {
    seen.add(r.id);
    let d = dots.get(r.id);
    const home = homeOf(r);
    if (!d) {
      const sp = glow(0xffffff, 2, 1); dotsGroup.add(sp);
      d = { sprite: sp, pos: home.clone(), from: home.clone(), to: home.clone(), t0: 0, moving: false, district: r.district };
      sp.position.copy(home); dots.set(r.id, d);
    } else if (d.district !== r.district) {
      d.from.copy(d.pos); d.to.copy(home); d.t0 = performance.now(); d.moving = animate !== false;
      if (!d.moving) d.pos.copy(home);
    } else if (!d.moving) { d.to.copy(home); d.pos.copy(home); }
    d.district = r.district;
    const dead = r.alive === false;
    d.sprite.material.color.copy(dead ? new THREE.Color(0x555a6a) : moodColor(r.body ? r.body.mood : .5));
    d.sprite.material.opacity = dead ? .35 : 1;
    d.base = dead ? 1.2 : sizeOf(r);
  }
  for (const [id, d] of dots) if (!seen.has(id)) { dotsGroup.remove(d.sprite); dots.delete(id); }
  rebuildArcs();
}
// relation arcs: dynamic line segments (curves re-evaluated per frame so they follow moving dots)
const SEG = 10;
let pairs = [];
const arcMat = new THREE.LineBasicMaterial({ color: 0x44e0b0, transparent: true, opacity: .16, blending: THREE.AdditiveBlending, depthWrite: false });
const arcSelMat = new THREE.LineBasicMaterial({ color: 0xffb454, transparent: true, opacity: .9, blending: THREE.AdditiveBlending, depthWrite: false });
const arcAll = new THREE.LineSegments(new THREE.BufferGeometry(), arcMat);
const arcSel = new THREE.LineSegments(new THREE.BufferGeometry(), arcSelMat);
arcAll.frustumCulled = arcSel.frustumCulled = false;
function rebuildArcs() {
  const seen = new Set(); pairs = [];
  for (const r of S.world.residents) for (const rel of r.relations || []) {
    if (rel.closeness <= 0.3 || !S.byId.has(rel.with)) continue;
    const key = r.id < rel.with ? r.id + '-' + rel.with : rel.with + '-' + r.id;
    if (seen.has(key)) continue; seen.add(key); pairs.push([r.id, rel.with, rel.closeness]);
    if (pairs.length >= 1500) break;
  }
  arcAll.geometry.dispose(); arcAll.geometry = new THREE.BufferGeometry();
  arcAll.geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pairs.length * SEG * 6), 3));
  updateSelArcs();
}
let selPairs = [];
function updateSelArcs() {
  selPairs = S.selected == null ? [] : (S.byId.get(S.selected)?.relations || []).filter(x => dots.has(x.with)).map(x => [S.selected, x.with]);
  arcSel.geometry.dispose(); arcSel.geometry = new THREE.BufferGeometry();
  arcSel.geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(Math.max(1, selPairs.length) * SEG * 6), 3));
}
const _a = new THREE.Vector3(), _b = new THREE.Vector3(), _p = new THREE.Vector3(), _q = new THREE.Vector3();
function fillArcs(geo, list) {
  if (!geo.attributes.position) return;
  const arr = geo.attributes.position.array; let o = 0;
  for (const [i, j] of list) {
    const A = dots.get(i), B = dots.get(j); if (!A || !B) { for (let k = 0; k < SEG * 6; k++) arr[o++] = 0; continue; }
    const h = 2 + A.pos.distanceTo(B.pos) * 0.18;
    let prev = null;
    for (let k = 0; k <= SEG; k++) {
      const t = k / SEG;
      _p.lerpVectors(A.pos, B.pos, t); _p.y += Math.sin(Math.PI * t) * h;
      if (prev && k > 0) { arr[o++] = prev.x; arr[o++] = prev.y; arr[o++] = prev.z; arr[o++] = _p.x; arr[o++] = _p.y; arr[o++] = _p.z; }
      prev = (prev || new THREE.Vector3()).copy(_p);
    }
  }
  geo.attributes.position.needsUpdate = true;
}

/* --- planet --- */
const R = 30;
const ll = (lat, lon, r) => { const a = lat * Math.PI / 180, o = lon * Math.PI / 180; return new THREE.Vector3(r * Math.cos(a) * Math.sin(o), r * Math.sin(a), r * Math.cos(a) * Math.cos(o)); };
const globe = new THREE.Group(); planet.add(globe);
{
  const bits = atob(LAND), pp = [], cc = [];
  for (let y = 0; y < 90; y++) for (let x = 0; x < 180; x++) {
    const i = y * 180 + x;
    if (bits.charCodeAt(i >> 3) >> (i & 7) & 1) { const v = ll(89 - 2 * y, -179 + 2 * x, R); pp.push(v.x, v.y, v.z); cc.push(.34, .46, .9); }
  }
  const pg = new THREE.BufferGeometry(); pg.setAttribute('position', new THREE.Float32BufferAttribute(pp, 3)); pg.setAttribute('color', new THREE.Float32BufferAttribute(cc, 3));
  globe.add(new THREE.Mesh(new THREE.SphereGeometry(R - .5, 64, 48), new THREE.MeshBasicMaterial({ color: 0x080d20 })), new THREE.Points(pg, new THREE.PointsMaterial({ size: .62, vertexColors: true, fog: false })));
  const atm = glow(0x3558ff, 92, .32); atm.material.fog = false; planet.add(atm);
  const kyiv = ll(50.45, 30.52, R + .4);
  const k = glow(0xffb454, 6, 1); k.material.fog = false; k.position.copy(kyiv); globe.add(k);
  const k2 = glow(0xffffff, 1.6, 1); k2.material.fog = false; k2.position.copy(kyiv); globe.add(k2);
  globe.userData.kyiv = kyiv;
  // spin the globe so Kyiv faces +Z (camera) when selected
  globe.rotation.set(0, -30.52 * Math.PI / 180 + 0.0, 0); globe.rotation.x = 0;
}
const kyivTag = document.createElement('button'); kyivTag.className = 'tag planet'; kyivTag.style.cssText = 'pointer-events:auto;cursor:pointer;background:none;border:0;'; kyivTag.textContent = 'Киев ›'; kyivTag.onclick = () => setView('city'); $('labels').appendChild(kyivTag);

/* ---------------- camera / views ---------------- */
let mode = 'city';
const cam = { yaw: 0.35, pitch: 0.95, dist: 78, tYaw: 0.35, tPitch: 0.95, tDist: 78, look: new THREE.Vector3(0, 0, 0), tLook: new THREE.Vector3(0, 0, 0) };
let planetScale = 6, cityScale = 1;
function setView(v) {
  mode = v;
  document.querySelectorAll('nav button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === v)));
  $('livepanel').classList.toggle('open', v === 'live');
  if (v === 'planet') { cam.tDist = 125; cam.tPitch = 0.3; cam.tLook.set(0, 0, 0); closeCard(true); }
  else if (v === 'city') { cam.tDist = 78; cam.tPitch = 0.95; cam.tLook.set(0, 0, 0); if (S.selected != null) closeCard(); }
  else if (v === 'person') {
    const id = S.selected ?? (S.world?.residents.find(r => r.alive !== false)?.id);
    if (id != null) select(id, true);
  } else if (v === 'live') { cam.tDist = 78; cam.tPitch = 0.95; cam.tLook.set(0, 0, 0); closeCard(true); renderLive(); }
}
document.querySelectorAll('nav button').forEach(b => b.onclick = () => setView(b.dataset.v));

let drag = null;
canvas.addEventListener('pointerdown', e => { drag = { x: e.clientX, y: e.clientY, moved: 0 }; canvas.setPointerCapture(e.pointerId); });
canvas.addEventListener('pointermove', e => {
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.moved += Math.abs(dx) + Math.abs(dy); drag.x = e.clientX; drag.y = e.clientY;
    cam.tYaw -= dx * 0.005; cam.tPitch = clamp(cam.tPitch + dy * 0.004, 0.12, 1.5);
  } else hover(e.clientX, e.clientY);
});
canvas.addEventListener('pointerup', e => { if (drag && drag.moved < 6) pick(e.clientX, e.clientY); drag = null; });
canvas.addEventListener('wheel', e => { e.preventDefault(); cam.tDist = clamp(cam.tDist * (1 + Math.sign(e.deltaY) * 0.1), mode === 'planet' ? 55 : 8, mode === 'planet' ? 200 : 140); }, { passive: false });

const _v = new THREE.Vector3();
function screenOf(p) { _v.copy(p).project(camera); return { x: (_v.x + 1) / 2 * innerWidth, y: (1 - _v.y) / 2 * innerHeight, z: _v.z }; }
function nearest(mx, my, max) {
  let best = null, bd = max;
  for (const [id, d] of dots) {
    const s = screenOf(d.pos); if (s.z > 1) continue;
    const dd = Math.hypot(s.x - mx, s.y - my); if (dd < bd) { bd = dd; best = id; }
  }
  return best;
}
function pick(x, y) { if (mode === 'planet' || cityScale < .9) return; const id = nearest(x, y, 18); if (id != null) select(id); }
function hover(x, y) {
  const tip = $('tip');
  if (mode === 'planet' || cityScale < .9) { tip.hidden = true; return; }
  const id = nearest(x, y, 16);
  if (id == null) { tip.hidden = true; return; }
  const r = S.byId.get(id); tip.hidden = false; tip.textContent = `${r.name} · ${grn(r.cash_uah)}`; tip.style.left = x + 14 + 'px'; tip.style.top = y + 10 + 'px';
}

/* ---------------- resident card ---------------- */
const BODY = [['health', 'Здоровье'], ['energy', 'Энергия'], ['fitness', 'Форма'], ['appearance', 'Внешность'], ['mood', 'Настроение']];
const TRAITS = [['openness', 'Открытость'], ['conscientiousness', 'Добросовестность'], ['extraversion', 'Экстраверсия'], ['agreeableness', 'Доброжелательность'], ['neuroticism', 'Нейротизм']];
const bar = (label, v, col) => `<div>${label}<b>${Math.round(clamp(v) * 100)}</b></div><span><em style="width:${clamp(v) * 100}%;${col ? '--c:' + col : ''}"></em></span>`;
const esc = s => String(s).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
function select(id, personView) {
  S.selected = id; const d = dots.get(id);
  if (d) { cam.tLook.copy(d.to); cam.tDist = 22; cam.tPitch = 0.85; }
  if (!personView && mode === 'person') mode = 'person';
  if (personView || mode !== 'person') { mode = 'person'; document.querySelectorAll('nav button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === 'person'))); $('livepanel').classList.remove('open'); }
  updateSelArcs(); renderCard();
}
function closeCard(keepMode) { S.selected = null; $('card').classList.remove('open'); updateSelArcs(); if (!keepMode && mode === 'person') setView('city'); }
$('cx').onclick = () => closeCard(); $('lx').onclick = () => setView('city');
function renderCard() {
  const r = S.byId.get(S.selected); if (!r) return;
  $('card').classList.add('open');
  const c = moodColor(r.body?.mood ?? .5); $('dot').style.setProperty('--c', '#' + c.getHexString());
  $('nm').textContent = r.name;
  $('role').textContent = `${r.age} · ${r.profession || '—'} · ${dn(r.district)}${r.alive === false ? ' · умер' : ''}`;
  $('money').textContent = grn(r.cash_uah);
  $('wage').textContent = `зарплата ${grn(r.wage_uah || 0)} · стиль жизни: ${r.lifestyle || '—'} · навык ${Math.round((r.skill || 0) * 100)}`;
  $('body').innerHTML = BODY.map(([k, l]) => bar(l, r.body?.[k] ?? 0, k === 'mood' ? '#' + c.getHexString() : '')).join('');
  $('traits').innerHTML = TRAITS.map(([k, l]) => bar(l, r.traits?.[k] ?? 0, '#7aa7ff')).join('');
  const th = (S.thoughts.get(r.id) || []).slice(-5).reverse();
  $('thoughts').innerHTML = th.length ? th.map(t => `<li>${esc(t.text)}<small>${esc(t.date)}</small></li>`).join('') : '<li class="dim">пока нет</li>';
  const dr = (r.diary || []).slice(-5).reverse();
  $('diary').innerHTML = dr.length ? dr.map(t => `<li>${esc(t)}</li>`).join('') : '<li class="dim">пусто</li>';
  const rels = [...(r.relations || [])].sort((a, b) => b.closeness - a.closeness);
  $('rel').innerHTML = rels.length ? rels.map(x => `<button data-id="${x.with}" style="--o:${.3 + x.closeness * .7}">${esc(nm(x.with))} · ${x.closeness.toFixed(2)}</button>`).join('') : '<span class="dim">нет</span>';
  $('rel').querySelectorAll('button').forEach(b => b.onclick = () => select(Number(b.dataset.id)));
  $('socx').innerHTML = Social.cardExtras(r.id); Social.bindCard($('socx'));
}

/* ---------------- feed ---------------- */
function addEvents(events, live) {
  for (const ev of events) {
    if (ev.seq <= S.lastSeq && S.lastSeq) continue;
    S.lastSeq = Math.max(S.lastSeq, ev.seq);
    const p = ev.payload || {};
    Social.ingest([ev], live);
    if (ev.kind === 'reflected' && p.thought) { const id = p.id ?? ev.subject; const a = S.thoughts.get(id) || []; a.push({ date: ev.date, text: p.thought }); if (a.length > 20) a.shift(); S.thoughts.set(id, a); }
    if (live && ev.kind === 'action_resolved') for (const a of p.actions || []) if (a.primitive?.kind === 'move' && a.ok !== false) {
      const r = S.byId.get(p.id ?? ev.subject), to = a.primitive.to ?? a.primitive.district;
      if (r && to && centers.has(to)) { r.district = to; syncDots(true); }
    }
    for (const line of describe(ev)) { S.feed.push({ seq: ev.seq, date: ev.date || '', ...line }); }
  }
  if (S.feed.length > 400) S.feed.splice(0, S.feed.length - 400);
  renderFeed(); if (mode === 'live') renderLive();
  if (S.selected != null) renderCard();
}
function renderFeed() {
  const last = S.feed.slice(-4).reverse();
  $('feedl').innerHTML = last.length ? last.map((f, i) => `<div class="fl" style="--i:${i};--c:${f.color}"><i></i><time>${esc((f.date || '').slice(5))}</time><span>${esc(f.text)}</span></div>`).join('') : '<div class="fl dim">Событий пока нет. Запустите симуляцию кнопкой сверху.</div>';
}
function renderLive() {
  $('livelist').innerHTML = S.feed.slice(-150).reverse().map(f => `<li style="--c:${f.color}"><small>${esc(f.date)}</small>${esc(f.text)}</li>`).join('');
}

/* ---------------- sparkline ---------------- */
function recordHistory() {
  const w = S.world; if (!w) return;
  const alive = w.residents.filter(r => r.alive !== false);
  const pt = { date: w.date, cash: median(alive.map(r => r.cash_uah)), mood: median(alive.map(r => r.body?.mood ?? 0)) };
  const i = S.history.findIndex(h => h.date === pt.date);
  if (i >= 0) S.history[i] = pt; else S.history.push(pt);
  S.history.sort((a, b) => a.date < b.date ? -1 : 1);
  drawSpark();
}
function drawSpark() {
  const c = $('sparkc'), x = c.getContext('2d'), W = c.width, H = c.height; x.clearRect(0, 0, W, H);
  x.strokeStyle = 'rgba(160,180,255,.15)'; x.beginPath(); x.moveTo(0, H - .5); x.lineTo(W, H - .5); x.stroke();
  const h = S.history; if (!h.length) return;
  const line = (key, col) => {
    const v = h.map(p => p[key]), lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
    x.strokeStyle = col; x.fillStyle = col; x.lineWidth = 1.6; x.beginPath();
    v.forEach((y, i) => { const px = h.length === 1 ? W / 2 : 4 + i / (h.length - 1) * (W - 8), py = H - 6 - (y - lo) / span * (H - 14); i ? x.lineTo(px, py) : x.moveTo(px, py); });
    x.stroke();
    const y = v[v.length - 1], px = h.length === 1 ? W / 2 : W - 4; x.beginPath(); x.arc(px, H - 6 - (y - lo) / span * (H - 14), 2.5, 0, 7); x.fill();
  };
  line('cash', '#ffb454'); line('mood', '#44e0b0');
}

/* ---------------- data / network ---------------- */
// The server reports body stats and skill on a 0-100 scale (the viewer works in 0-1).
function normalizeWorld(w) {
  for (const r of w.residents) {
    if (r._norm) continue;
    r._norm = true;
    if (r.body) for (const k of Object.keys(r.body)) r.body[k] = r.body[k] / 100;
    r.skill = (r.skill || 0) / 100;
  }
  return w;
}
function applyWorld(w, animate) {
  normalizeWorld(w);
  S.world = w; S.byId = new Map(w.residents.map(r => [r.id, r]));
  const same = S.districts.length === w.districts.length && S.districts.every((d, i) => d.id === w.districts[i].id);
  S.districts = w.districts; S.dName = new Map(w.districts.map(d => [d.id, d.name]));
  if (!same) { for (const d of dots.values()) dotsGroup.remove(d.sprite); dots.clear(); buildCity(w.districts); }
  syncDots(animate);
  const alive = w.residents.filter(r => r.alive !== false).length;
  $('date').textContent = ruDate(w.date); $('alive').textContent = alive; $('dead').textContent = w.residents.length - alive;
  $('digest').textContent = w.digest ? `дайджест ${String(w.digest).slice(0, 8)}` : '';
  Social.setWorld(w);
  recordHistory(); if (S.selected != null) renderCard();
  Stats.refresh();
}
async function getJSON(url, opt) { const r = await fetch(API + url, opt); if (!r.ok) { const e = new Error('HTTP ' + r.status); e.status = r.status; throw e; } return r.json(); }
async function loadWorld(animate) { applyWorld(await getJSON('/api/world'), animate); }
async function loadRecentEvents() {
  const head = await getJSON('/api/events?after=0&limit=1');
  const after = Math.max(0, (head.head_seq ?? head.last_seq) - 60);
  const ev = await getJSON(`/api/events?after=${after}&limit=100`);
  S.lastSeq = after; addEvents(ev.events, false);
}
function setConn(ok, text) { $('conn').className = 'conn' + (ok ? '' : ' off'); $('conn').querySelector('b').textContent = text; }
function setBusy(b, label) {
  S.running = b; document.querySelectorAll('.run').forEach(x => { x.disabled = b; x.classList.toggle('busy', false); });
  if (b && label) $('conn').querySelector('b').textContent = 'идёт расчёт…'; else if (!b) setConn(S.ws?.readyState === 1, S.ws?.readyState === 1 ? 'онлайн' : 'REST');
}
async function run(body, btn) {
  if (S.running) return;
  setBusy(true, true); btn.classList.add('busy');
  try {
    await getJSON('/api/run', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
    await loadWorld(true);
    if (!S.ws || S.ws.readyState !== 1) { const ev = await getJSON(`/api/events?after=${S.lastSeq}&limit=200`); addEvents(ev.events, false); }
  } catch (e) {
    if (e.status === 409) flash('Сервер занят расчётом, подождите'); else showBanner('Не удалось выполнить запуск: ' + e.message);
  } finally { setBusy(false); btn.classList.remove('busy'); }
}
$('r7').onclick = e => run({ days: 7 }, e.currentTarget);
$('r30').onclick = e => run({ months: 1 }, e.currentTarget);
$('r90').onclick = e => run({ months: 3 }, e.currentTarget);
let flashT; function flash(t) { const b = $('banner'); b.hidden = false; b.textContent = t; clearTimeout(flashT); flashT = setTimeout(() => { b.hidden = true; }, 3000); }
function showBanner(t) { const b = $('banner'); b.hidden = false; b.textContent = t; }

let retry = 0;
function connectWS() {
  let ws; try { ws = new WebSocket(WS_URL); } catch { return scheduleRetry(); }
  S.ws = ws;
  ws.onopen = () => { setConn(true, 'онлайн'); };
  ws.onmessage = m => {
    let d; try { d = JSON.parse(m.data); } catch { return; }
    if (d.type === 'hello') { retry = 0; $('banner').hidden = true; setConn(true, 'онлайн'); }
    else if (d.type === 'run_started') { if (!S.running) setBusy(true, true); }
    else if (d.type === 'events') addEvents(d.events, true);
    else if (d.type === 'state') applyWorld(d.world, true);
    else if (d.type === 'run_finished') { if (S.running && !runInFlight()) setBusy(false); loadWorld(true).catch(() => {}); }
  };
  ws.onclose = () => { setConn(false, 'нет связи'); scheduleRetry(); };
  ws.onerror = () => { try { ws.close(); } catch {} };
}
const runInFlight = () => document.querySelector('.run.busy') != null;
function scheduleRetry() {
  retry++; let s = Math.min(3 + retry, 10);
  const tick = () => { showBanner(`Сервер недоступен. Повторное подключение через ${s} с…`); if (s-- <= 0) { clearInterval(iv); boot(); } };
  const iv = setInterval(tick, 1000); tick();
}
let booted = false;
async function boot() {
  try {
    await loadWorld(false); if (!booted) { await loadRecentEvents(); booted = true; }
    $('banner').hidden = true; connectWS();
  } catch (e) { setConn(false, 'нет связи'); scheduleRetry(); }
}
$('banner').hidden = true;

/* ---------------- render loop ---------------- */
function resize() { renderer.setSize(innerWidth, innerHeight, false); camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); }
addEventListener('resize', resize); resize();
let last = performance.now(), frame = 0;
function loop(now) {
  const dt = Math.min(0.05, (now - last) / 1000); last = now; frame++;
  const k = 1 - Math.pow(0.001, dt);
  const still = document.documentElement.classList.contains('still');
  const scaleEase = still ? 1 : k * 0.9, lensEase = still ? 1 : k * 0.8;
  // zoom transition between planet and city: scale one down while the other grows
  planetScale += ((mode === 'planet' ? 1 : 7) - planetScale) * scaleEase;
  cityScale += ((mode === 'planet' ? 0.12 : 1) - cityScale) * scaleEase;
  planet.scale.setScalar(planetScale); planet.visible = planetScale < 6.3;
  city.scale.setScalar(cityScale); city.visible = cityScale > 0.2;
  if (mode === 'planet') cam.tYaw = 0;
  if (mode === 'planet' && !still) {
    globe.rotation.y += dt * 0.05;
    // slowly spin but hold near Kyiv marker; recenter so label stays visible
    const ky = globe.userData.kyiv; const ang = Math.atan2(ky.x, ky.z); const target = -ang; let diff = (target - globe.rotation.y) % (2 * Math.PI); if (diff > Math.PI) diff -= 2 * Math.PI; if (diff < -Math.PI) diff += 2 * Math.PI;
    globe.rotation.y += diff * k * 0.4 - dt * 0.05; globe.rotation.x += (0.0 - globe.rotation.x) * k;
  }
  if (mode === 'person' && S.selected != null && dots.has(S.selected)) cam.tLook.copy(dots.get(S.selected).pos);
  for (const key of ['yaw', 'pitch', 'dist']) cam[key] += (cam['t' + (key[0].toUpperCase() + key.slice(1))] - cam[key]) * lensEase;
  cam.look.lerp(cam.tLook, lensEase);
  const cp = Math.cos(cam.pitch), baseDist = mode === 'planet' ? cam.dist : cam.dist * cityScale ** 0.0;
  camera.position.set(cam.look.x + Math.sin(cam.yaw) * cp * baseDist, cam.look.y + Math.sin(cam.pitch) * baseDist, cam.look.z + Math.cos(cam.yaw) * cp * baseDist);
  camera.lookAt(cam.look);
  // animate dots
  const t = now / 1000;
  for (const [id, d] of dots) {
    if (d.moving) {
      const u = clamp((now - d.t0) / 1800); const e = u * u * (3 - 2 * u);
      d.pos.lerpVectors(d.from, d.to, e); d.pos.y = 1.6 + Math.sin(Math.PI * u) * 4;
      if (u >= 1) { d.moving = false; d.pos.copy(d.to); }
    }
    d.sprite.position.copy(d.pos);
    const pulse = 1 + Math.sin(t * 2 + id) * 0.08 + (d.moving ? 0.5 : 0) + (id === S.selected ? 0.5 : 0);
    d.sprite.scale.setScalar((d.base || 2) * 0.95 * pulse);
  }
  if (cityScale > 0.5) { if (pairs.length) fillArcs(arcAll.geometry, pairs); fillArcs(arcSel.geometry, selPairs); }
  renderer.render(scene, camera);
  // labels
  const showCity = cityScale > 0.8 && mode !== 'planet';
  for (const l of districtLabels) {
    const s = screenOf(l.pos.clone().multiplyScalar(cityScale)); l.el.style.display = showCity && s.z < 1 ? '' : 'none';
    l.el.style.transform = `translate(${s.x}px,${s.y}px) translate(-50%,0)`;
  }
  const ks = screenOf(globe.userData.kyiv.clone().applyMatrix4(globe.matrixWorld)); kyivTag.style.display = mode === 'planet' && planetScale < 1.5 ? '' : 'none';
  kyivTag.style.transform = `translate(${ks.x + 16}px,${ks.y - 26}px)`;
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
// debug hook for tests
window.__aiworld = { S, setView, select, Social, Stats };
Social.init({ onOpenResident: id => select(Number(id)), button: $('socbtn'), moodMax: 1, onChange: () => { if (S.selected != null) renderCard(); } });
Stats.init({ rankBtn: $('rkbtn'), godBtn: $('godbtn'), social: Social, onChange: () => Stats.refresh(true),
  onLocate: id => { Social.close(); select(Number(id)); }, onOpenBusiness: id => Social.openBusiness(id) });
$('dzbtn').onclick = () => { if (S.selected != null) Stats.openDossier(S.selected); };
$('dzgod').onclick = () => { if (S.selected != null) Stats.openGod({ id: S.selected }); };
boot();
