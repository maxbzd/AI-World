// ПЛАНЕТА: вращающийся глобус с городами мира. Точки городов растут с числом жителей,
// дуги связывают гражданство и город проживания. Земля — из растра 2° (land.js).
import { esc, nf, plural, ls } from '../core/util.js';
import { bus, R } from '../core/store.js';
import { cityName, countryName, profName } from '../core/dict.js';
import { go, route, setParams } from '../core/router.js';
import { planetId, readModels, resolveModel } from '../core/city-route.js';
import { cityPlate } from '../ui/city-plate.js';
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
    <canvas class="planet-cv" role="img" aria-label="Глобус. Чем крупнее точка, тем больше жителей. Все города доступны в списке."></canvas>
    <div class="planet-title">
      <h1>Планета</h1><span id="pl-sub"></span>
      <div class="planet-key">
        <div><i aria-hidden="true"></i>Число жителей</div>
        <div id="pl-has-3d" hidden><b>3D</b>Есть модель города</div>
      </div>
      <div class="planet-hint">Тяните, чтобы повернуть<br>Масштаб — колёсиком мыши</div>
    </div>
    <div class="planet-hud">
      <div class="pl-head"><b>Города</b><small>Жители</small></div>
      <div class="planet-list" id="pl-list" role="group" aria-label="Города мира"></div>
    </div>
    <div class="planet-card" id="pl-card" hidden></div>
    <div class="planet-tip" id="pl-tip" hidden></div>
  </div>`;
  const root = host.querySelector('.planet'), cv = host.querySelector('.planet-cv'), ctx = cv.getContext('2d');
  const listEl = host.querySelector('#pl-list'), cardEl = host.querySelector('#pl-card'), tipEl = host.querySelector('#pl-tip'), subEl = host.querySelector('#pl-sub');

  let W = 0, H = 0, dpr = 1, S = { cities: [], flows: [] }, sel = null, hover = null;
  let rotLon = 30 * RAD, rotLat = 25 * RAD, zoom = 1, dragging = false, last = null, idle = performance.now(), target = null;
  let raf = 0, previousTime = 0, flight = null, echoUntil = 0;
  let catalogue, catalogError = false, alive = true;
  let returnFocus, focusGoal;
  // proj() вычитает rotLon из долготы точки; противоположный знак скрыл бы западное полушарие.
  const centreOn = id => [GEO[id][1] * RAD, GEO[id][0] * RAD];
  const media = window.matchMedia?.('(prefers-reduced-motion: reduce)');
  const still = () => media?.matches || document.body.classList.contains('no-motion');
  function rememberCardFocus() {
    const active = document.activeElement;
    if (!cardEl.contains(active)) return;
    if (active.matches('.pc-x')) focusGoal = 'close';
    else if (active.hasAttribute('data-check-city')) focusGoal = 'world';
    else if (active.dataset.go) focusGoal = active.dataset.go;
  }
  function focusAction() {
    if (!focusGoal || !sel || route.r != null || route.c != null) return;
    const current = document.activeElement;
    if (current !== document.body && !listEl.contains(current) && !cardEl.contains(current)) {
      focusGoal = null; // Пользователь уже перешёл к другому элементу.
      return;
    }
    const pending = !catalogue && !catalogError && focusGoal === 'world';
    const selector = focusGoal === 'close' ? '.pc-x' : '[data-go="' + focusGoal + '"]';
    const destination = cardEl.hidden || pending ? listEl.querySelector('.pl-row.on') :
      cardEl.querySelector(selector) || cardEl.querySelector('[data-check-city]') || cardEl.querySelector('[data-go=people]');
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
    slots.clear();
    target = flight = null;
    echoUntil = 0;
    requestPaint();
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
    rememberCardFocus();
    renderModels();
    renderCard();
    focusAction();
  }
  const stars = Array.from({ length: 160 }, (_, i) => [((i * 7919) % 1000) / 1000, ((i * 104729) % 1000) / 1000, 0.3 + ((i * 31) % 10) / 14]);

  // Reserve the real HUD and every projected dot before placing any names.
  // Only labels move. Drop a secondary name if it cannot fit; its dot and row stay active.
  let blocked = [], mapRoom = 0;
  const clamp = (x,lo,hi) => Math.min(hi,Math.max(lo,x));
  const panels = [...root.querySelectorAll('.planet-title,.planet-hud,.planet-card')];
  const slots = new Map(), widths = new Map();
  function measurePanels() {
    const base = root.getBoundingClientRect();
    blocked = panels.filter(el => !el.hidden).map(el => {
      const r = el.getBoundingClientRect();
      return {x:r.left-base.left, y:r.top-base.top, w:r.width, h:r.height};
    });
    // The hemispheres get equal margins, with the right directory and left
    // card kept clear at the default zoom, even before a city is chosen.
    const sidebar = root.querySelector('.planet-hud').getBoundingClientRect();
    mapRoom = Math.max(180, sidebar.left-base.left-W/2-34);
    slots.clear();
    requestPaint();
  }
  const panelSize = new ResizeObserver(measurePanels);
  for (const panel of panels) panelSize.observe(panel);
  page.cleanup(() => panelSize.disconnect());
  const overlaps = (a,b,gap=4) => a.x < b.x+b.w+gap && b.x < a.x+a.w+gap &&
    a.y < b.y+b.h+gap && b.y < a.y+a.h+gap;
  const contains = (r,x,y) => x>=r.x && y>=r.y && x<=r.x+r.w && y<=r.y+r.h;
  // Clip the leader itself, not its bounding box. A diagonal can pass beside
  // another label even if their bounding boxes intersect in a crowded region.
  function cuts(line,box) {
    const {x,y,u,v}=line;
    let lo=0,hi=1;
    for(const [start,delta,min,max] of [
      [x,u-x,box.x-2,box.x+box.w+2],
      [y,v-y,box.y-2,box.y+box.h+2],
    ]){
      if(!delta){if(start<min || start>max)return false;continue;}
      const a=(min-start)/delta, b=(max-start)/delta;
      lo=Math.max(lo,Math.min(a,b));hi=Math.min(hi,Math.max(a,b));
      if(hi<lo)return false;
    }
    return true;
  }
  const directions = [[0,-1],[1,0],[-1,0],[0,1],[1,-1],[-1,-1],[1,1],[-1,1]];

  function labels(points) {
    const occupied = blocked.concat(points.map(p => {
      const d=p.r+5;
      return {x:p.x-d,y:p.y-d,w:d*2,h:d*2};
    }));
    const result = [];
    for (const point of points) {
      const {c,x,y,r,on} = point;
      if (blocked.some(b=>contains(b,x,y))) continue;
      const name = cityName(c.id);
      const font = on ? '700 14px system-ui,sans-serif' : '600 12px system-ui,sans-serif';
      const key = name+font;
      if (!widths.has(key)) {
        ctx.font=font;
        widths.set(key,Math.ceil(ctx.measureText(name).width));
      }
      const h=on?30:22, w=widths.get(key)+(on?24:14);
      const preferred = on ? [0,3,1,2,4,5,6,7] : [1,2,0,3,4,5,6,7];
      const previous = slots.get(c.id);
      const trySlots = previous===undefined ? preferred : [previous,...preferred.filter(k=>k!==previous)];
      let done=false;
      for (const extra of [0,22,46,68]) {
        for (const slot of trySlots) {
          const [dx,dy]=directions[slot];
          const d=(on?28:17)+r+extra;
          const a=Math.round(x+dx*(d+w/2)-w/2);
          const b=Math.round(y+dy*(d+h/2)-h/2);
          const box={x:a,y:b,w,h};
          if (a<8 || b<8 || a+w>W-8 || b+h>H-8 || occupied.some(q=>overlaps(q,box))) continue;
          const tx=clamp(x,a+h/2,a+w-h/2), ty=b+h/2;
          const k=h*.5/Math.hypot(tx-x,ty-y);
          const u=tx+(x-tx)*k, v=ty+(y-ty)*k;
          const trace={x,y,u,v};
          if (result.some(q=>cuts(trace,q)||cuts(q.trace,box))) continue;
          if (!on && points.some(p=>{
            if(p===point)return false;
            const ax=u-x, ay=v-y;
            const t=clamp(((p.x-x)*ax+(p.y-y)*ay)/(ax*ax+ay*ay),0,1);
            return Math.hypot(p.x-x-t*ax,p.y-y-t*ay)<p.r+3;
          })) continue;
          result.push({...box,point,u,v,font,name,trace});
          occupied.push(box);
          slots.set(c.id,slot);
          done=true;
          break;
        }
        if (done) break;
      }
    }
    return result;
  }

  function placeTip(x,y) {
    const w=tipEl.offsetWidth, h=tipEl.offsetHeight;
    const clear=({x,y})=>x>4 && y>4 && x+w<W-4 && y+h<H-4;
    const bodies=(S.hits||[]).map(p=>({x:p.x-p.r,y:p.y-p.r,w:p.r*2,h:p.r*2}));
    const busy=[...blocked,...S.labels||[],...bodies];
    const options=[[14,-h-12],[-w-14,-h-12],[14,14],[-w-14,14],[-w*.5,-h-76],[-w*.5,76]];
    const slot=options.map(([u,v])=>({x:x+u,y:y+v,w,h})).find(b=>clear(b)&&!busy.some(a=>overlaps(a,b)));
    tipEl.style.left = (slot?.x??clamp(x+14,4,W-w-4))+'px';
    tipEl.style.top = (slot?.y??clamp(y+14,4,H-h-4))+'px';
  }

  function drawCities(now,cx,cy,Rr) {
    const max=Math.max(1,...S.cities.map(c=>c.n)), points=[];
    for(const c of S.cities) {
      const p=proj(vec(...GEO[c.id]));
      if(p[2]<=.05)continue;
      const x=cx+p[0]*Rr,y=cy-p[1]*Rr;
      if(x<0||y<0||x>W||y>H)continue;
      const on=c.id===sel, r=(3.5+11*Math.sqrt(c.n/max))*.55;
      const point={c,x,y,r,on};
      if(on)points.unshift(point);else points.push(point);
    }
    S.hits=points;
    S.labels=labels(points);
    ctx.save();
    for(const box of S.labels){
      const {point,u,v}=box;
      ctx.beginPath();
      ctx.moveTo(point.x,point.y);ctx.lineTo(u,v);
      ctx.lineWidth=point.on?1.4:1;
      ctx.strokeStyle=point.on?'#ffcf89':'#9ae8d3be';
      ctx.stroke();
    }
    // Paint the selected point last; its coordinates are identical to picking.
    for(const {x,y,r,on,c} of [...points].reverse()) {
      const pulse=.5+.5*Math.sin(now/620+c.n);
      if (on && now && now < echoUntil) {
        const t=1-(echoUntil-now)/450;
        ctx.beginPath();ctx.arc(x,y,r+3+19*t,0,2*Math.PI);
        ctx.lineWidth=2-t;ctx.strokeStyle='rgba(255,217,147,'+(.92*(1-t))+')';ctx.stroke();
      }
      const col=on?'255,202,112':'140,230,202';
      const glow=ctx.createRadialGradient(x,y,0,x,y,5*r);
      glow.addColorStop(0,'rgba('+col+','+(on ? .74 : .43)+')');
      glow.addColorStop(1,'rgba('+col+',0)');
      ctx.fillStyle=glow;ctx.beginPath();ctx.arc(x,y,5*r,0,2*Math.PI);ctx.fill();
      ctx.beginPath();ctx.arc(x,y,r+2.2+pulse*1.1,0,2*Math.PI);
      ctx.lineWidth=on?2:1;ctx.strokeStyle=on?'#ffe3ac':'#99e6d3af';ctx.stroke();
      ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);ctx.fillStyle=on?'#ffd187':'#92dec1';ctx.fill();
      ctx.strokeStyle='#20172d';ctx.lineWidth=1.5;ctx.stroke();
    }
    ctx.textAlign='center';ctx.textBaseline='middle';
    for(const {x,y,w,h,point,font,name} of S.labels){
      ctx.beginPath();
      if(ctx.roundRect)ctx.roundRect(x,y,w,h,h/2);else ctx.rect(x,y,w,h);
      ctx.fillStyle=point.on?'#ffd38b':'#1d162de8';ctx.fill();
      ctx.lineWidth=1;ctx.strokeStyle=point.on?'#ffe6c2':'#99ebd959';ctx.stroke();
      ctx.font=font;
      ctx.fillStyle=point.on?'#21192c':'#fff5eb';
      ctx.fillText(name,x+w/2,y+h/2+.5);
    }
    ctx.restore();
  }

  function size() {
    dpr = Math.min(2, window.devicePixelRatio || 1);
    W = root.clientWidth; H = root.clientHeight;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    measurePanels();
  }
  const ro = new ResizeObserver(size); ro.observe(root); size();

  const radius = () => Math.min(mapRoom,H * .42) * zoom;
  const centre = () => [W / 2, H / 2];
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
    bg.addColorStop(0, '#38273f'); bg.addColorStop(1, '#151327'); ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    for (const [x, y, a] of stars) { ctx.fillStyle = `rgba(255,255,255,${0.25 + 0.35 * a * (0.6 + 0.4 * Math.sin(now / 900 + x * 40))})`; ctx.fillRect(x * W, y * H, a > 0.9 ? 1.6 : 1, a > 0.9 ? 1.6 : 1); }

    const [cx, cy] = centre(), Rr = radius();
    // атмосфера и океан
    const halo = ctx.createRadialGradient(cx, cy, Rr * 0.96, cx, cy, Rr * 1.28);
    halo.addColorStop(0, 'rgba(241,161,113,.28)'); halo.addColorStop(1, 'rgba(225,160,142,0)');
    ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(cx, cy, Rr * 1.28, 0, 7); ctx.fill();
    const sea = ctx.createRadialGradient(cx - Rr * 0.35, cy - Rr * 0.4, Rr * 0.1, cx, cy, Rr);
    sea.addColorStop(0, '#35405c'); sea.addColorStop(0.6, '#1d213c'); sea.addColorStop(1, '#100f24');
    ctx.fillStyle = sea; ctx.beginPath(); ctx.arc(cx, cy, Rr, 0, 7); ctx.fill();

    // сетка меридианов (едва видная)
    ctx.strokeStyle = 'rgba(230,192,149,.09)'; ctx.lineWidth = 1;
    for (let lat = -60; lat <= 60; lat += 30) { ctx.beginPath(); let pen = false; for (let lon = -180; lon <= 180; lon += 6) { const p = proj(vec(lat, lon)); if (p[2] > 0) { const x = cx + p[0] * Rr, y = cy - p[1] * Rr; pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; } else pen = false; } ctx.stroke(); }
    for (let lon = -180; lon < 180; lon += 30) { ctx.beginPath(); let pen = false; for (let lat = -88; lat <= 88; lat += 6) { const p = proj(vec(lat, lon)); if (p[2] > 0) { const x = cx + p[0] * Rr, y = cy - p[1] * Rr; pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; } else pen = false; } ctx.stroke(); }

    // суша: точки, освещённые солнцем (ночная сторона темнее)
    const sun = sunDir(), cell = Rr * 2 * RAD; // размер клетки 2° в пикселях
    for (const v of DOTS) {
      const p = proj(v); if (p[2] <= 0.03) continue;
      const lit = Math.max(0, v[0] * sun[0] + v[1] * sun[1] + v[2] * sun[2]);
      const l = Math.min(1, lit * 1.5), edge = Math.min(1, p[2] * 2.5), r = Math.max(0.9, cell * 0.43 * (0.55 + 0.45 * p[2]));
      ctx.fillStyle = `rgba(${Math.round(96 + 153 * l)},${Math.round(111 + 99 * l)},${Math.round(149 + 11 * l)},${(0.66 + 0.25 * l) * edge})`;
      ctx.beginPath(); ctx.arc(cx + p[0] * Rr, cy - p[1] * Rr, r, 0, 7); ctx.fill();
    }

    // Тихая шкала по краю сферы, вне географического слоя.
    ctx.save(); ctx.translate(cx,cy); ctx.beginPath();
    for(let i=0;i<120;i++){
      const a=i*Math.PI/60, u=Math.cos(a),v=Math.sin(a), edge=Rr+(i%10?10:15);
      ctx.moveTo(u*(Rr+6),v*(Rr+6));ctx.lineTo(u*edge,v*edge);
    }
    ctx.lineWidth=1;ctx.strokeStyle='#ffd79e69';ctx.stroke();ctx.restore();

    // Связи гражданства и места жительства, без новых данных о переездах.
    const pos = id => { const g = GEO[id]; return g && vec(g[0], g[1]); };
    for (const [k, n] of S.flows) {
      const [a, b] = k.split('>'), va = pos(a), vb = pos(b); if (!va || !vb) continue;
      const hot = sel && (sel === a || sel === b);
      ctx.strokeStyle = hot ? 'rgba(243,201,122,.9)' : 'rgba(172,217,250,.38)'; ctx.lineWidth = hot ? 1.8 : 0.6 + Math.min(1.6, Math.log2(n + 1) * 0.5);
      ctx.setLineDash([5, 6]); ctx.lineDashOffset = -now / 60; ctx.beginPath();
      let pen = false;
      for (let i = 0; i <= 40; i++) {
        const t = i / 40, v = slerp(va, vb, t), lift = 1 + 0.16 * Math.sin(Math.PI * t), p = proj(v);
        if (p[2] > -0.05) { const x = cx + p[0] * Rr * lift, y = cy - p[1] * Rr * lift; pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; } else pen = false;
      }
      ctx.stroke();
    }
    ctx.setLineDash([]);

    drawCities(now,cx,cy,Rr);
  }

  // Keep projection, labels and picking in lockstep. No polling the canvas in
  // still mode: a resize, drag, selection, camera change or resource can wake it.
  function requestPaint() {
    if (alive && !document.hidden && !raf) raf = requestAnimationFrame(loop);
  }
  function resetClock() {
    cancelAnimationFrame(raf);
    raf = previousTime = echoUntil = 0;
    flight = null;
    requestPaint();
  }
  function loop(now) {
    raf = 0;
    if (!alive || document.hidden) return;
    const step = previousTime ? clamp(now - previousTime, 0, 80) : 0;
    previousTime = now;
    const quiet = still();
    if (!dragging) {
      if (quiet) {
        if (target) [rotLon,rotLat] = target;
        flight = target = null;
        echoUntil = 0;
      } else if (target) {
        // A new destination starts at the actual last displayed pose. Take the
        // short arc across the date line; settle independently of refresh rate.
        if (flight?.to !== target) {
          const gap = target[0] - rotLon;
          const dl = Math.atan2(Math.sin(gap),Math.cos(gap));
          const da = target[1] - rotLat;
          const ms = 295 + Math.min(405,Math.hypot(dl,da)*159);
          flight = {to:target, lon:rotLon, lat:rotLat, dl, da, start:now, ms};
        }
        const t = clamp((now-flight.start)/flight.ms,0,1);
        const p = t*t*(3-2*t);
        rotLon = flight.lon + flight.dl*p;
        rotLat = flight.lat + flight.da*p;
        if (t >= 1) {
          [rotLon,rotLat] = target;
          target = flight = null;
          echoUntil = now+450;
        }
      } else if (!sel && !hover && now-idle > 2500) rotLon -= step*.000056;
    }
    draw(quiet ? 0 : now);
    if (!quiet) requestPaint();
  }
  page.on(document,'visibilitychange',resetClock);
  page.on(document,'aiw:settings',resetClock);
  if (media?.addEventListener) page.on(media,'change',resetClock);
  page.cleanup(() => { cancelAnimationFrame(raf); ro.disconnect(); });

  /* взаимодействие */
  const pt = e => { const b = cv.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  const pick = (x,y) => {
    const box=S.labels?.find(b=>contains(b,x,y));
    if(box)return box.point.c;
    return (S.hits||[]).map(p=>[p,Math.hypot(x-p.x,y-p.y)])
      .filter(([p,d])=>d<Math.max(12,p.r/.55)+6).sort((a,b)=>a[1]-b[1])[0]?.[0].c;
  };
  function hideTip() { requestPaint(); hover=null; tipEl.hidden=true; cv.style.cursor=''; }
  let moved = 0;
  page.on(cv, 'pointerdown', e => { hideTip(); dragging = true; moved = 0; last = pt(e); idle = performance.now(); target = flight = null; echoUntil = 0; cv.setPointerCapture(e.pointerId); });
  page.on(cv, 'pointermove', e => {
    const p = pt(e);
    if (dragging && last) {
      requestPaint();
      const dx = p[0] - last[0], dy = p[1] - last[1]; moved += Math.abs(dx) + Math.abs(dy);
      rotLon -= dx / radius() * 1.0; rotLat = Math.max(-1.2, Math.min(1.2, rotLat + dy / radius() * 1.0)); last = p; idle = performance.now();
    } else {
      const c = pick(p[0], p[1]); hover=c?.id; cv.style.cursor = c ? 'pointer' : 'grab';
      if (c) { tipEl.hidden = false; tipEl.innerHTML = `<b>${esc(cityName(c.id))}</b> · ${nf(c.n)} ${plural(c.n, 'житель', 'жителя', 'жителей')}`;
        placeTip(...p);
      } else tipEl.hidden = true;
    }
  });
  page.on(cv, 'pointerup', e => { dragging = false; if (moved < 5) { const p = pt(e), c = pick(p[0], p[1]); select(c ? c.id : null, !!c); } });
  page.on(cv, 'pointerleave', hideTip);
  page.on(cv, 'pointercancel', () => { dragging=false; hideTip(); });
  page.on(cv, 'wheel', e => { e.preventDefault(); hideTip(); zoom = Math.max(0.6, Math.min(2.4, zoom * (e.deltaY < 0 ? 1.08 : 0.92))); idle = performance.now(); }, { passive: false });

  function select(id, fly = true) {
    hideTip(); slots.clear(); sel = id; idle = performance.now();
    const params = { ...route.params };
    if (sel) params.city = sel; else delete params.city;
    setParams(params);
    flight = null; echoUntil = 0;
    target = id && fly ? centreOn(id) : null;
    renderCard(); renderList();
  }

  function renderList() {
    listEl.innerHTML = S.cities.length ? S.cities.map(c => `<button class="pl-row${sel === c.id ? ' on' : ''}" data-id="${c.id}" aria-pressed="${sel===c.id}"><span class="pl-dot"></span><span class="pl-nm">${esc(cityName(c.id))}<small>${esc(countryName(CITY_COUNTRY[c.id]))}</small></span><span class="pl-model" title="Есть 3D-модель" hidden>3D</span><b>${nf(c.n)}</b></button>`).join('') : '<div class="dim" style="padding:12px">Жителей пока нет</div>';
    renderModels();
    const selected=listEl.querySelector('.pl-row.on');
    if (selected && !listEl.matches(':focus-within')) {
      const rect=selected.getBoundingClientRect(), pane=listEl.getBoundingClientRect();
      if (rect.top<pane.top) listEl.scrollTop+=rect.top-pane.top-6;
      else if (rect.bottom>pane.bottom) listEl.scrollTop+=rect.bottom-pane.bottom+6;
    }
  }
  // Late catalogue responses must not replace focused buttons or advertise fallback models.
  function renderModels() {
    host.querySelector('#pl-has-3d').hidden = !catalogue || !S.cities.some(c => resolveModel(catalogue,c.id));
    for(const tag of listEl.querySelectorAll('.pl-model')) {
      tag.hidden = !catalogue || !resolveModel(catalogue,tag.closest('[data-id]').dataset.id);
    }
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
    cardEl.innerHTML = `<div class="pc-h" style="${cityPlate(c.id)}"><b>${esc(cityName(c.id))}</b><span>${esc(countryName(CITY_COUNTRY[c.id]))}</span><button class="pc-x" aria-label="Закрыть">×</button></div>
      <div class="pc-k"><div><b>${nf(c.n)}</b><small>${plural(c.n,'житель','жителя','жителей')}</small></div><div><b>${Math.round(c.ages / c.n)}</b><small>средний возраст</small></div><div><b>${Math.round(100 * c.foreign / c.n)}%</b><small>иностранцы</small></div><div><b>${money(median(c.wealth))}</b><small>медиана капитала, ₴</small></div></div>
      ${profs ? `<div class="pc-p">${profs}</div>` : ''}
      <div class="pc-b"><button class="btn" data-go="people">Люди</button>${model}</div>`;
  }
  page.on(cardEl, 'click', e => {
    if (e.target.closest('[data-check-city]')) { loadCatalogue(); return; }
    if (e.target.closest('.pc-x')) {
      const id=sel;
      focusGoal=null;
      select(null,false);
      if (e.detail===0 && id) listEl.querySelector('[data-id="' + id + '"]')?.focus();
      return;
    }
    const b = e.target.closest('[data-go]'); if (!b) return;
    if (b.dataset.go === 'people') ls.set('peopleFilters', { ...ls.get('peopleFilters', {}), city: sel, q: '', prof: '', age: '', status: 'all' });
    returnFocus = e.detail === 0 ? b.dataset.go : null;
    e.preventDefault(); // main.js также обслуживает data-go — не создавать второй маршрут.
    go(b.dataset.go, b.dataset.go === 'world' ? { city: sel } : {});
  });

  function refresh() {
    const w = R.world.value;
    hideTip();
    S = stats(w);
    const total = S.cities.reduce((a, c) => a + c.n, 0);
    subEl.textContent = w ? `${nf(total)} ${plural(total, 'житель', 'жителя', 'жителей')} · ${S.cities.length} ${plural(S.cities.length, 'город', 'города', 'городов')}` : 'загрузка…';
    const previous = document.activeElement;
    const focusedCity = listEl.contains(previous) && previous.dataset.id;
    rememberCardFocus();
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
