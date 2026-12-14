// ПЛАНЕТА: вращающийся глобус с городами мира. Точки городов растут с числом жителей,
// дуги показывают, кто живёт вдали от родины. Земля — из растра 2° (land.js).
import { esc, nf, plural, ls } from '../core/util.js';
import { bus, R } from '../core/store.js';
import { cityName, countryName, profName } from '../core/dict.js';
import { go, route, setParams } from '../core/router.js';
import { planetId, readModels, resolveModel } from '../core/city-route.js';
import { createPage } from '../ui/kit.js';
import { LAND } from '../../land.js';

// Широта, долгота городов (id как в migration.toml).
const GEO = {
  kyiv: [50.45, 30.52], lviv: [49.84, 24.03], odesa: [46.48, 30.73], kharkiv: [49.99, 36.23], dnipro: [48.46, 35.05],
  warsaw: [52.23, 21.01], krakow: [50.06, 19.94], berlin: [52.52, 13.4], munich: [48.14, 11.58], prague: [50.08, 14.44],
  london: [51.51, -0.13], new_york: [40.71, -74.0], san_francisco: [37.77, -122.42], toronto: [43.65, -79.38],
  istanbul: [41.01, 28.98], dubai: [25.2, 55.27], tbilisi: [41.72, 44.79], tel_aviv: [32.09, 34.78],
  barcelona: [41.39, 2.17], rome: [41.9, 12.5], paris: [48.86, 2.35], amsterdam: [52.37, 4.9],
  stockholm: [59.33, 18.07], vilnius: [54.69, 25.28], lisbon: [38.72, -9.14], hurghada: [27.26, 33.81],
  bangkok: [13.76, 100.5], tokyo: [35.68, 139.69], moscow: [55.75, 37.62], minsk: [53.9, 27.57],
  shanghai: [31.23, 121.47], mumbai: [19.08, 72.88], lagos: [6.52, 3.38], sao_paulo: [-23.55, -46.63],
};
const CAPITAL = { UA: 'kyiv', PL: 'warsaw', DE: 'berlin', GB: 'london', US: 'new_york', JP: 'tokyo', PT: 'lisbon', AE: 'dubai', CZ: 'prague', CA: 'toronto', TR: 'istanbul', GE: 'tbilisi', IL: 'tel_aviv', ES: 'barcelona', IT: 'rome', FR: 'paris', NL: 'amsterdam', SE: 'stockholm', LT: 'vilnius', EG: 'hurghada', TH: 'bangkok', RU: 'moscow', BY: 'minsk', CN: 'shanghai', IN: 'mumbai', NG: 'lagos', BR: 'sao_paulo' };
const CITY_COUNTRY = { kyiv: 'UA', lviv: 'UA', odesa: 'UA', kharkiv: 'UA', dnipro: 'UA', warsaw: 'PL', krakow: 'PL', berlin: 'DE', munich: 'DE', prague: 'CZ', london: 'GB', new_york: 'US', san_francisco: 'US', toronto: 'CA', istanbul: 'TR', dubai: 'AE', tbilisi: 'GE', tel_aviv: 'IL', barcelona: 'ES', rome: 'IT', paris: 'FR', amsterdam: 'NL', stockholm: 'SE', vilnius: 'LT', lisbon: 'PT', hurghada: 'EG', bangkok: 'TH', tokyo: 'JP', moscow: 'RU', minsk: 'BY', shanghai: 'CN', mumbai: 'IN', lagos: 'NG', sao_paulo: 'BR' };

const RAD = Math.PI / 180;
const BITS = Uint8Array.from(atob(LAND), c => c.charCodeAt(0));
const isLand = (r, c) => { const i = r * 180 + c; return (BITS[i >> 3] >> (i & 7)) & 1; };
// Точки суши (широта, долгота, вектор на единичной сфере) один раз.
const DOTS = [];
for (let r = 0; r < 90; r++) {
  const lat = 89 - 2 * r;
  if (lat < -62) continue; // Антарктиду не рисуем: шумит
  const step = Math.abs(lat) >= 78 ? 4 : Math.abs(lat) >= 64 ? 2 : 1; // у полюсов клетки теснятся
  for (let c = 0; c < 180; c += step) {
    if (!isLand(r, c)) continue;
    const lon = -179 + 2 * c, la = lat * RAD, lo = lon * RAD;
    DOTS.push([Math.cos(la) * Math.sin(lo), Math.sin(la), Math.cos(la) * Math.cos(lo)]);
  }
}
const vec = (lat, lon) => { const la = lat * RAD, lo = lon * RAD; return [Math.cos(la) * Math.sin(lo), Math.sin(la), Math.cos(la) * Math.cos(lo)]; };
const slerp = (a, b, t) => {
  const d = Math.min(1, Math.max(-1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2])), w = Math.acos(d), s = Math.sin(w) || 1;
  const k1 = Math.sin((1 - t) * w) / s, k2 = Math.sin(t * w) / s;
  return [a[0] * k1 + b[0] * k2, a[1] * k1 + b[1] * k2, a[2] * k1 + b[2] * k2];
};

function stats(w) {
  const by = new Map(), flows = new Map();
  for (const r of w?.residents || []) {
    if (r.alive === false) continue;
    const id = r.city; if (!GEO[id]) continue;
    let s = by.get(id); if (!s) by.set(id, s = { id, n: 0, wealth: [], foreign: 0, ages: 0, prof: new Map() });
    s.n++; s.wealth.push(r.net_worth_uah || 0); s.ages += r.age || 0;
    if (r.citizenship && CITY_COUNTRY[id] !== r.citizenship) {
      s.foreign++;
      const from = CAPITAL[r.citizenship];
      if (from && from !== id) { const k = from + '>' + id; flows.set(k, (flows.get(k) || 0) + 1); }
    }
    if (r.profession) s.prof.set(r.profession, (s.prof.get(r.profession) || 0) + 1);
  }
  return { cities: [...by.values()].sort((a, b) => b.n - a.n), flows: [...flows].sort((a, b) => b[1] - a[1]).slice(0, 60) };
}
const median = a => { if (!a.length) return 0; const s = [...a].sort((x, y) => x - y); return s[s.length >> 1]; };
const money = n => Math.abs(n) >= 1e6 ? (n / 1e6).toFixed(1).replace('.0', '') + ' млн' : Math.abs(n) >= 1e3 ? Math.round(n / 1e3) + ' тыс' : Math.round(n) + '';

let priorCamera;

export default function mount(host) {
  const page = createPage(host, { fill: true });
  host.innerHTML = `<div class="planet">
    <canvas class="planet-cv"></canvas>
    <div class="planet-hud">
      <div class="planet-title"><b>Планета</b><span id="pl-sub"></span></div>
      <div class="planet-list" id="pl-list"></div>
    </div>
    <div class="planet-card" id="pl-card" hidden></div>
    <div class="planet-tip" id="pl-tip" hidden></div>
    <div class="planet-hint">Тяни, чтобы вращать · колесо — масштаб · клик по городу — подробности</div>
  </div>`;
  const root = host.querySelector('.planet'), cv = host.querySelector('.planet-cv'), ctx = cv.getContext('2d');
  const listEl = host.querySelector('#pl-list'), cardEl = host.querySelector('#pl-card'), tipEl = host.querySelector('#pl-tip'), subEl = host.querySelector('#pl-sub');

  let W = 0, H = 0, dpr = 1, S = { cities: [], flows: [] }, sel = null, hover = null;
  let rotLon = 30 * RAD, rotLat = 25 * RAD, vLon = 0.0016, zoom = 1, dragging = false, last = null, idle = 0, target = null;
  let catalogue, catalogError = false, alive = true;
  let returnFocus, focusGoal;
  // proj() вычитает rotLon из долготы точки; противоположный знак скрыл бы западное полушарие.
  const centreOn = id => [GEO[id][1] * RAD, GEO[id][0] * RAD];
  const media = window.matchMedia?.('(prefers-reduced-motion: reduce)');
  const still = () => media?.matches || document.body.classList.contains('no-motion');
  function focusAction() {
    if (!focusGoal || !sel || route.r != null || route.c != null) return;
    const current = document.activeElement;
    if (current !== document.body && !listEl.contains(current) && !cardEl.contains(current)) {
      focusGoal = null; // Пользователь уже перешёл к другому элементу.
      return;
    }
    const pending = !catalogue && !catalogError && focusGoal === 'world';
    const destination = cardEl.hidden || pending ? listEl.querySelector('.pl-row.on') :
      cardEl.querySelector('[data-go="' + focusGoal + '"]') || cardEl.querySelector('[data-go=people]');
    if (destination) {
      destination.focus({preventScroll:true});
      if (!pending) focusGoal = null;
    }
  }
  function restore() {
    if (route.page !== 'planet') return;
    const city = planetId(route.params.city);
    const next = Object.hasOwn(GEO, city) ? city : null;
    if (sel === next) return;
    sel = next;
    target = null;
    if (sel && priorCamera?.city === sel) {
      ({ rotLon, rotLat, zoom } = priorCamera);
      target = priorCamera.target;
      focusGoal = priorCamera.returnFocus;
    } else if (sel) {
      [rotLon,rotLat] = centreOn(sel);
    }
    renderCard(); renderList();
  }
  page.cleanup(bus.on('route', restore));
  page.cleanup(() => {
    alive = false;
    priorCamera = sel ? {city:sel, rotLon, rotLat, zoom, target, returnFocus} : null;
  });
  async function loadCatalogue() {
    catalogError = false;
    try { catalogue = await readModels(); } catch { catalogError = true; }
    if (!alive) return;
    // Ответ каталога может прийти ПОСЛЕ восстановления карточки при «Назад».
    const current = document.activeElement;
    if (cardEl.contains(current)) {
      if (current.dataset.go) focusGoal = current.dataset.go;
      else if (current.hasAttribute('data-check-city')) focusGoal = 'world';
    }
    renderCard();
    focusAction();
  }
  const stars = Array.from({ length: 160 }, (_, i) => [((i * 7919) % 1000) / 1000, ((i * 104729) % 1000) / 1000, 0.3 + ((i * 31) % 10) / 14]);

  function size() {
    dpr = Math.min(2, window.devicePixelRatio || 1);
    W = root.clientWidth; H = root.clientHeight;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
  }
  const ro = new ResizeObserver(size); ro.observe(root); size();

  const radius = () => Math.min(W - 360 > 300 ? W - 360 : W, H) * 0.42 * zoom;
  const centre = () => [W > 900 ? (W - 330) / 2 : W / 2, H / 2];
  // поворот: сначала вокруг вертикали (долгота), потом наклон (широта)
  function proj(v) {
    const cl = Math.cos(rotLon), sl = Math.sin(rotLon), ca = Math.cos(rotLat), sa = Math.sin(rotLat);
    const x1 = v[0] * cl - v[2] * sl, z1 = v[0] * sl + v[2] * cl;
    const y2 = v[1] * ca - z1 * sa, z2 = v[1] * sa + z1 * ca;
    return [x1, y2, z2];
  }
  const sunDir = () => {
    const w = R.world.value, base = w?.date ? Date.parse(String(w.date).slice(0, 10) + 'T00:00:00Z') : NaN;
    const d = new Date(Number.isFinite(base) ? base + ((w.now_minutes % 1440 + 1440) % 1440) * 60000 : Date.UTC(2019, 0, 1, 10));
    const hours = d.getUTCHours() + d.getUTCMinutes() / 60, doy = (Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) - Date.UTC(d.getUTCFullYear(), 0, 0)) / 864e5;
    const decl = -23.44 * Math.cos((doy + 10) / 365 * 2 * Math.PI), lon = -(hours - 12) * 15;
    return vec(decl, lon);
  };

  function draw(now) {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const bg = ctx.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, Math.max(W, H) * 0.7);
    bg.addColorStop(0, '#0d1424'); bg.addColorStop(1, '#04060b'); ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    for (const [x, y, a] of stars) { ctx.fillStyle = `rgba(255,255,255,${0.25 + 0.35 * a * (0.6 + 0.4 * Math.sin(now / 900 + x * 40))})`; ctx.fillRect(x * W, y * H, a > 0.9 ? 1.6 : 1, a > 0.9 ? 1.6 : 1); }

    const [cx, cy] = centre(), Rr = radius();
    // атмосфера и океан
    const halo = ctx.createRadialGradient(cx, cy, Rr * 0.96, cx, cy, Rr * 1.28);
    halo.addColorStop(0, 'rgba(110,170,255,.38)'); halo.addColorStop(1, 'rgba(110,170,255,0)');
    ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(cx, cy, Rr * 1.28, 0, 7); ctx.fill();
    const sea = ctx.createRadialGradient(cx - Rr * 0.35, cy - Rr * 0.4, Rr * 0.1, cx, cy, Rr);
    sea.addColorStop(0, '#16335c'); sea.addColorStop(0.6, '#0b1d38'); sea.addColorStop(1, '#060f20');
    ctx.fillStyle = sea; ctx.beginPath(); ctx.arc(cx, cy, Rr, 0, 7); ctx.fill();

    // сетка меридианов (едва видная)
    ctx.strokeStyle = 'rgba(120,160,230,.07)'; ctx.lineWidth = 1;
    for (let lat = -60; lat <= 60; lat += 30) { ctx.beginPath(); let pen = false; for (let lon = -180; lon <= 180; lon += 6) { const p = proj(vec(lat, lon)); if (p[2] > 0) { const x = cx + p[0] * Rr, y = cy - p[1] * Rr; pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; } else pen = false; } ctx.stroke(); }
    for (let lon = -180; lon < 180; lon += 30) { ctx.beginPath(); let pen = false; for (let lat = -88; lat <= 88; lat += 6) { const p = proj(vec(lat, lon)); if (p[2] > 0) { const x = cx + p[0] * Rr, y = cy - p[1] * Rr; pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; } else pen = false; } ctx.stroke(); }

    // суша: точки, освещённые солнцем (ночная сторона темнее)
    const sun = sunDir(), cell = Rr * 2 * RAD; // размер клетки 2° в пикселях
    for (const v of DOTS) {
      const p = proj(v); if (p[2] <= 0.03) continue;
      const lit = Math.max(0, v[0] * sun[0] + v[1] * sun[1] + v[2] * sun[2]);
      const l = Math.min(1, lit * 1.5), edge = Math.min(1, p[2] * 2.5), r = Math.max(0.9, cell * 0.46 * (0.55 + 0.45 * p[2]));
      ctx.fillStyle = `rgba(${Math.round(70 + 130 * l)},${Math.round(118 + 112 * l)},${Math.round(112 + 60 * l)},${(0.7 + 0.3 * l) * edge})`;
      ctx.beginPath(); ctx.arc(cx + p[0] * Rr, cy - p[1] * Rr, r, 0, 7); ctx.fill();
    }

    // дуги переездов
    const pos = id => { const g = GEO[id]; return g && vec(g[0], g[1]); };
    for (const [k, n] of S.flows) {
      const [a, b] = k.split('>'), va = pos(a), vb = pos(b); if (!va || !vb) continue;
      const hot = sel && (sel === a || sel === b);
      ctx.strokeStyle = hot ? 'rgba(243,201,122,.9)' : 'rgba(231,181,82,.32)'; ctx.lineWidth = hot ? 1.8 : 0.6 + Math.min(1.6, Math.log2(n + 1) * 0.5);
      ctx.setLineDash([5, 6]); ctx.lineDashOffset = -now / 60; ctx.beginPath();
      let pen = false;
      for (let i = 0; i <= 40; i++) {
        const t = i / 40, v = slerp(va, vb, t), lift = 1 + 0.16 * Math.sin(Math.PI * t), p = proj(v);
        if (p[2] > -0.05) { const x = cx + p[0] * Rr * lift, y = cy - p[1] * Rr * lift; pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; } else pen = false;
      }
      ctx.stroke();
    }
    ctx.setLineDash([]);

    // города
    const max = Math.max(1, ...S.cities.map(c => c.n));
    hover = null; const hits = [], placed = [];
    for (const c of S.cities) {
      const v = pos(c.id); if (!v) continue; const p = proj(v); if (p[2] <= 0.05) continue;
      const x = cx + p[0] * Rr, y = cy - p[1] * Rr, r = 3.5 + 11 * Math.sqrt(c.n / max), pulse = 0.5 + 0.5 * Math.sin(now / 500 + c.n);
      const home = c.id === 'kyiv', on = sel === c.id, col = home ? '231,181,82' : '122,167,232';
      const glow = ctx.createRadialGradient(x, y, 0, x, y, r * 3.2);
      glow.addColorStop(0, `rgba(${col},${0.5 + 0.2 * pulse})`); glow.addColorStop(1, `rgba(${col},0)`);
      ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(x, y, r * 3.2, 0, 7); ctx.fill();
      ctx.fillStyle = `rgb(${col})`; ctx.beginPath(); ctx.arc(x, y, r * 0.55, 0, 7); ctx.fill();
      ctx.strokeStyle = on ? '#fff' : `rgba(${col},.9)`; ctx.lineWidth = on ? 2 : 1; ctx.beginPath(); ctx.arc(x, y, r * 0.55 + 2 + pulse * 2, 0, 7); ctx.stroke();
      if (p[2] > 0.25 && (on || !placed.some(q => Math.abs(q[0] - x) < 70 && Math.abs(q[1] - y) < 16))) { placed.push([x, y]); ctx.font = '600 12px system-ui,sans-serif'; ctx.fillStyle = 'rgba(233,235,241,.95)'; ctx.textAlign = 'left'; ctx.fillText(cityName(c.id), x + r * 0.55 + 6, y + 4); }
      hits.push([c, x, y, Math.max(12, r)]);
    }
    S.hits = hits;
  }

  function loop(now) {
    if (!dragging) {
      if (still()) {
        if (target) [rotLon,rotLat] = target;
        target = null;
      } else if (target) {
        let dl = target[0] - rotLon; dl = Math.atan2(Math.sin(dl), Math.cos(dl));
        rotLon += dl * 0.07; rotLat += (target[1] - rotLat) * 0.07;
        if (Math.abs(dl) < 0.002 && Math.abs(target[1] - rotLat) < 0.002) { [rotLon,rotLat] = target; target = null; }
      } else if (!sel && performance.now() - idle > 2500) rotLon -= vLon * 3;
      else rotLon += vLon * 0.0;
    }
    draw(still() ? 0 : now);
    raf = requestAnimationFrame(loop);
  }
  let raf = requestAnimationFrame(loop);
  page.cleanup(() => { cancelAnimationFrame(raf); ro.disconnect(); });

  /* взаимодействие */
  const pt = e => { const b = cv.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  const pick = (x, y) => (S.hits || []).map(h => [h, Math.hypot(h[1] - x, h[2] - y)]).filter(([h, d]) => d < h[3] + 6).sort((a, b) => a[1] - b[1])[0]?.[0][0];
  let moved = 0;
  page.on(cv, 'pointerdown', e => { dragging = true; moved = 0; last = pt(e); idle = performance.now(); target = null; cv.setPointerCapture(e.pointerId); });
  page.on(cv, 'pointermove', e => {
    const p = pt(e);
    if (dragging && last) {
      const dx = p[0] - last[0], dy = p[1] - last[1]; moved += Math.abs(dx) + Math.abs(dy);
      rotLon -= dx / radius() * 1.0; rotLat = Math.max(-1.2, Math.min(1.2, rotLat + dy / radius() * 1.0)); last = p; idle = performance.now();
    } else {
      const c = pick(p[0], p[1]); cv.style.cursor = c ? 'pointer' : 'grab';
      if (c) { tipEl.hidden = false; tipEl.style.left = p[0] + 14 + 'px'; tipEl.style.top = p[1] + 10 + 'px'; tipEl.innerHTML = `<b>${esc(cityName(c.id))}</b> · ${nf(c.n)} ${plural(c.n, 'житель', 'жителя', 'жителей')}`; } else tipEl.hidden = true;
    }
  });
  page.on(cv, 'pointerup', e => { dragging = false; if (moved < 5) { const p = pt(e), c = pick(p[0], p[1]); select(c ? c.id : null, !!c); } });
  page.on(cv, 'pointerleave', () => { tipEl.hidden = true; });
  page.on(cv, 'wheel', e => { e.preventDefault(); zoom = Math.max(0.6, Math.min(2.4, zoom * (e.deltaY < 0 ? 1.08 : 0.92))); idle = performance.now(); }, { passive: false });

  function select(id, fly = true) {
    sel = id; idle = performance.now();
    const params = { ...route.params };
    if (sel) params.city = sel; else delete params.city;
    setParams(params);
    target = id && fly ? centreOn(id) : null;
    renderCard(); renderList();
  }

  function renderList() {
    listEl.innerHTML = S.cities.length ? S.cities.map(c => `<button class="pl-row${sel === c.id ? ' on' : ''}" data-id="${c.id}"><span class="pl-dot${c.id === 'kyiv' ? ' home' : ''}"></span><span class="pl-nm">${esc(cityName(c.id))}<small>${esc(countryName(CITY_COUNTRY[c.id]))}</small></span><b>${nf(c.n)}</b></button>`).join('') : '<div class="dim" style="padding:12px">Жителей пока нет</div>';
  }
  page.on(listEl, 'focusin', e => {
    // Пока подгружался каталог, игрок уже мог перейти Tab на соседний город.
    const id = e.target.closest('[data-id]')?.dataset.id;
    if (id && id !== sel) focusGoal = null;
  });
  page.on(listEl, 'click', e => {
    const b = e.target.closest('[data-id]'); if (!b) return;
    const id = b.dataset.id, closing = sel === id;
    focusGoal = !closing && e.detail === 0 ? 'world' : null;
    select(closing ? null : id, true);
    if (closing && e.detail === 0) listEl.querySelector('[data-id="' + id + '"]')?.focus({preventScroll:true});
    else focusAction();
  });

  function renderCard() {
    const c = S.cities.find(x => x.id === sel);
    if (!c) { cardEl.hidden = true; return; }
    const profs = [...c.prof].sort((a, b) => b[1] - a[1]).slice(0, 3).map(([k, n]) => `${esc(profName(k))} ${n}`).join(' · ');
    cardEl.hidden = false;
    const available = catalogue && resolveModel(catalogue, c.id);
    const model = available ? '<button class="btn" data-go="world">3D-город</button>'
      : catalogError ? '<button class="btn" data-check-city>Проверить 3D снова</button>'
      : '<button class="btn" disabled>' + (catalogue ? 'Нет 3D-модели' : 'Проверка 3D…') + '</button>';
    cardEl.innerHTML = `<div class="pc-h"><b>${esc(cityName(c.id))}</b><span>${esc(countryName(CITY_COUNTRY[c.id]))}</span><button class="pc-x" aria-label="Закрыть">×</button></div>
      <div class="pc-k"><div><b>${nf(c.n)}</b><small>жителей</small></div><div><b>${Math.round(c.ages / c.n)}</b><small>средний возраст</small></div><div><b>${Math.round(100 * c.foreign / c.n)}%</b><small>иностранцы</small></div><div><b>${money(median(c.wealth))}</b><small>медиана капитала, ₴</small></div></div>
      ${profs ? `<div class="pc-p">${profs}</div>` : ''}
      <div class="pc-b"><button class="btn" data-go="people">Люди</button>${model}</div>`;
  }
  page.on(cardEl, 'click', e => {
    if (e.target.closest('[data-check-city]')) { loadCatalogue(); return; }
    if (e.target.closest('.pc-x')) return select(null, false);
    const b = e.target.closest('[data-go]'); if (!b) return;
    if (b.dataset.go === 'people') ls.set('peopleFilters', { ...ls.get('peopleFilters', {}), city: sel, q: '', prof: '', age: '', status: 'all' });
    returnFocus = e.detail === 0 ? b.dataset.go : null;
    e.preventDefault(); // main.js также обслуживает data-go — не создавать второй маршрут.
    go(b.dataset.go, b.dataset.go === 'world' ? { city: sel } : {});
  });

  function refresh() {
    const w = R.world.value;
    S = { ...stats(w), hits: S.hits };
    const total = S.cities.reduce((a, c) => a + c.n, 0);
    subEl.textContent = w ? `${nf(total)} ${plural(total, 'житель', 'жителя', 'жителей')} · ${S.cities.length} ${plural(S.cities.length, 'город', 'города', 'городов')}` : 'загрузка…';
    const previous = document.activeElement;
    const focusedCity = listEl.contains(previous) && previous.dataset.id;
    if (cardEl.contains(previous) && previous.dataset.go) focusGoal = previous.dataset.go;
    renderList(); renderCard();
    if (focusedCity && !focusGoal) listEl.querySelector('[data-id="' + focusedCity + '"]')?.focus({preventScroll:true});
    focusAction();
  }
  restore();
  loadCatalogue();
  page.watch([R.world], refresh);
  R.world.ensure();
  return page;
}
