// Маленькая библиотека SVG-диаграмм без зависимостей: линия/область с перекрестием, спарклайн, колонки, пончик, стек, радар.
import { esc, clamp, nf, nd } from '../core/util.js';

export const PALETTE = ['#e7b552', '#6fa8e0', '#49c68f', '#b58ce6', '#ee8aa8', '#62cfd6', '#ee9a62', '#a9c46a'];
export const POS = '#49c68f', NEG = '#ef6a5e', GOLD = '#e7b552';
let uid = 0;
const num = v => (Number.isFinite(v) ? +v.toFixed(2) : 0);

/* ---------- шкалы ---------- */
function niceStep(range, n) {
  const raw = range / Math.max(1, n), p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
}
export function niceTicks(lo, hi, n = 4) {
  if (!(hi > lo)) { hi = lo + 1; }
  const step = niceStep(hi - lo, n), a = Math.floor(lo / step) * step, out = [];
  for (let v = a; v <= hi + step * 0.001; v += step) out.push(+v.toFixed(10));
  return out;
}
function logTicks(lo, hi) {
  const out = [], k0 = Math.floor(Math.log10(Math.max(lo, 1e-9))), k1 = Math.ceil(Math.log10(Math.max(hi, 1e-9)));
  for (let k = k0; k <= k1; k++) for (const m of [1]) out.push(m * Math.pow(10, k));
  return out;
}

/* ---------- спарклайн ---------- */
export function sparkline(values, { w = 96, h = 28, color, area = true, stroke = 1.6, dot = true } = {}) {
  const v = (values || []).filter(Number.isFinite);
  if (v.length < 2) return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><line x1="2" x2="${w - 2}" y1="${h / 2}" y2="${h / 2}" stroke="#3a4253" stroke-dasharray="2 3"/></svg>`;
  const up = v[v.length - 1] >= v[0];
  const c = color || (up ? POS : NEG);
  const lo = Math.min(...v), hi = Math.max(...v), sp = hi - lo || 1, pad = 3;
  const X = i => pad + i * (w - pad * 2) / (v.length - 1), Y = x => h - pad - (x - lo) / sp * (h - pad * 2);
  const d = v.map((x, i) => `${i ? 'L' : 'M'}${num(X(i))} ${num(Y(x))}`).join('');
  const id = 'sg' + (++uid);
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">${area ? `<defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${c}" stop-opacity=".28"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></linearGradient></defs><path d="${d}L${num(X(v.length - 1))} ${h}L${num(X(0))} ${h}Z" fill="url(#${id})"/>` : ''}<path d="${d}" fill="none" stroke="${c}" stroke-width="${stroke}" stroke-linejoin="round" stroke-linecap="round"/>${dot ? `<circle cx="${num(X(v.length - 1))}" cy="${num(Y(v[v.length - 1]))}" r="2.2" fill="${c}"/>` : ''}</svg>`;
}

/* ---------- линия / область с перекрестием ---------- */
/**
 * mountLine(host, { points:[{label, value, sub?}], color, height, log, area, fmtY, fmtTip, xTicks })
 * Возвращает {update(opts), destroy()}.
 */
export function mountLine(host, opts) {
  let o = { height: 220, area: true, color: GOLD, xTicks: 6, ...opts };
  host.classList.add('chart'); host.style.position = 'relative';
  const tip = document.createElement('div'); tip.className = 'chart-tip'; tip.hidden = true;
  let svgEl, geom = null;
  const draw = () => {
    const w = Math.max(200, host.clientWidth), h = o.height;
    const pts = (o.points || []).filter(p => Number.isFinite(p.value));
    host.querySelectorAll('svg.chart-svg').forEach(n => n.remove());
    if (pts.length < 2) { geom = null; return; }
    const m = { l: 8, r: 10, t: 12, b: 24 };
    const log = o.log && pts.every(p => p.value > 0);
    const T = v => (log ? Math.log10(v) : v);
    const vals = pts.map(p => T(p.value));
    let lo = Math.min(...vals), hi = Math.max(...vals);
    let yt;
    if (log) { const t = logTicks(Math.pow(10, lo), Math.pow(10, hi)); yt = t.map(T); lo = Math.min(lo, yt[0]); hi = Math.max(hi, yt[yt.length - 1]); }
    else { if (o.zero !== false && lo > 0 && lo < hi * 0.5) lo = 0; yt = niceTicks(lo, hi, 4); lo = Math.min(lo, yt[0]); hi = Math.max(hi, yt[yt.length - 1]); }
    // ширина подписей оси Y
    const fy = o.fmtY || (v => nf(v));
    const labels = yt.map(t => (log ? fy(Math.pow(10, t)) : fy(t)));
    m.l = Math.max(36, Math.max(...labels.map(s => s.length)) * 6.4 + 12);
    const X = i => m.l + (i / (pts.length - 1)) * (w - m.l - m.r), Y = v => m.t + (1 - (T(v) - lo) / (hi - lo || 1)) * (h - m.t - m.b);
    const id = 'lc' + (++uid);
    let s = `<svg class="chart-svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img"><defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${o.color}" stop-opacity=".30"/><stop offset="1" stop-color="${o.color}" stop-opacity="0"/></linearGradient></defs>`;
    yt.forEach((t, i) => { const y = m.t + (1 - (t - lo) / (hi - lo || 1)) * (h - m.t - m.b); s += `<line x1="${m.l}" x2="${w - m.r}" y1="${num(y)}" y2="${num(y)}" stroke="rgba(255,255,255,.06)"/><text x="${m.l - 8}" y="${num(y + 3.5)}" text-anchor="end" fill="#6f7789" font-size="10.5">${esc(labels[i])}</text>`; });
    const nT = Math.min(o.xTicks, pts.length);
    const used = new Set();
    for (let k = 0; k < nT; k++) {
      const i = Math.round(k * (pts.length - 1) / Math.max(1, nT - 1)); if (used.has(i)) continue; used.add(i);
      s += `<text x="${num(X(i))}" y="${h - 6}" text-anchor="${k === 0 ? 'start' : k === nT - 1 ? 'end' : 'middle'}" fill="#6f7789" font-size="10.5">${esc(pts[i].label)}</text>`;
    }
    const d = pts.map((p, i) => `${i ? 'L' : 'M'}${num(X(i))} ${num(Y(p.value))}`).join('');
    if (o.area) s += `<path d="${d}L${num(X(pts.length - 1))} ${h - m.b}L${num(X(0))} ${h - m.b}Z" fill="url(#${id})"/>`;
    s += `<path d="${d}" fill="none" stroke="${o.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
    s += `<circle cx="${num(X(pts.length - 1))}" cy="${num(Y(pts[pts.length - 1].value))}" r="3.5" fill="${o.color}" stroke="#131720" stroke-width="2"/>`;
    s += `<g class="xh" style="display:none"><line class="xh-l" y1="${m.t}" y2="${h - m.b}" stroke="rgba(255,255,255,.28)" stroke-dasharray="3 3"/><circle class="xh-c" r="4.5" fill="${o.color}" stroke="#131720" stroke-width="2"/></g></svg>`;
    host.insertAdjacentHTML('afterbegin', s);
    svgEl = host.querySelector('svg.chart-svg');
    geom = { w, h, m, pts, X, Y };
  };
  const move = e => {
    if (!geom) return;
    const r = svgEl.getBoundingClientRect(), x = e.clientX - r.left;
    const { m, pts, X, Y, w } = geom;
    const i = clamp(Math.round((x - m.l) / (w - m.l - m.r) * (pts.length - 1)), 0, pts.length - 1);
    const p = pts[i], g = svgEl.querySelector('.xh');
    g.style.display = '';
    g.querySelector('.xh-l').setAttribute('x1', X(i)); g.querySelector('.xh-l').setAttribute('x2', X(i));
    g.querySelector('.xh-c').setAttribute('cx', X(i)); g.querySelector('.xh-c').setAttribute('cy', Y(p.value));
    const prev = pts[i - 1];
    const ch = prev && prev.value ? (p.value / prev.value - 1) * 100 : null;
    tip.innerHTML = `<div class="ct-d">${esc(p.full || p.label)}</div><div class="ct-v">${esc((o.fmtTip || o.fmtY || nf)(p.value))}</div>${ch != null ? `<div class="ct-c ${ch >= 0 ? 'pos' : 'neg'}">${ch >= 0 ? '+' : '−'}${nd(Math.abs(ch), 1)}% к пред.</div>` : ''}${p.sub ? `<div class="ct-s">${esc(p.sub)}</div>` : ''}`;
    tip.hidden = false;
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    let tx = X(i) + 14; if (tx + tw > w - 4) tx = X(i) - tw - 14;
    tip.style.left = Math.max(4, tx) + 'px'; tip.style.top = Math.max(4, Math.min(geom.h - th - 28, Y(p.value) - th / 2)) + 'px';
  };
  const leave = () => { tip.hidden = true; const g = svgEl?.querySelector('.xh'); if (g) g.style.display = 'none'; };
  host.addEventListener('pointermove', move); host.addEventListener('pointerleave', leave);
  host.appendChild(tip);
  const ro = new ResizeObserver(() => { if (host.clientWidth) draw(); });
  ro.observe(host);
  draw();
  return { update(next) { o = { ...o, ...next }; draw(); }, destroy() { ro.disconnect(); host.removeEventListener('pointermove', move); host.removeEventListener('pointerleave', leave); } };
}

/* ---------- колонки ---------- */
/** columns(host,{data:[{label,value,tip?}], height, color, fmt}) */
export function mountColumns(host, opts) {
  const o = { height: 140, color: GOLD, ...opts };
  host.classList.add('chart'); host.style.position = 'relative';
  const tip = document.createElement('div'); tip.className = 'chart-tip'; tip.hidden = true;
  const draw = () => {
    host.querySelectorAll('svg.chart-svg').forEach(n => n.remove());
    const w = Math.max(160, host.clientWidth), h = o.height, d = o.data || [];
    if (!d.length) return;
    const m = { l: 6, r: 6, t: 8, b: 20 }, mx = Math.max(...d.map(x => x.value), 1);
    const bw = (w - m.l - m.r) / d.length, gap = Math.min(4, bw * 0.25);
    let s = `<svg class="chart-svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">`;
    s += `<line x1="${m.l}" x2="${w - m.r}" y1="${h - m.b}" y2="${h - m.b}" stroke="rgba(255,255,255,.1)"/>`;
    d.forEach((x, i) => {
      const bh = Math.max(x.value > 0 ? 2 : 0, x.value / mx * (h - m.t - m.b)), bx = m.l + i * bw + gap / 2;
      s += `<rect class="col" data-i="${i}" x="${num(bx)}" y="${num(h - m.b - bh)}" width="${num(Math.max(1, bw - gap))}" height="${num(bh)}" rx="2" fill="${x.color || o.color}" opacity=".85"/>`;
      s += `<rect data-i="${i}" x="${num(m.l + i * bw)}" y="0" width="${num(bw)}" height="${h - m.b}" fill="transparent"/>`;
    });
    const every = Math.ceil(d.length / Math.max(2, Math.floor(w / 70)));
    d.forEach((x, i) => { if (i % every === 0 && x.label) s += `<text x="${num(m.l + i * bw + bw / 2)}" y="${h - 5}" text-anchor="middle" fill="#6f7789" font-size="10.5">${esc(x.label)}</text>`; });
    s += '</svg>';
    host.insertAdjacentHTML('afterbegin', s);
  };
  host.onpointermove = e => {
    const el = e.target.closest?.('[data-i]'); if (!el) return;
    const i = Number(el.dataset.i), x = o.data[i]; if (!x) return;
    host.querySelectorAll('.col').forEach(c => { c.style.opacity = c.dataset.i == i ? 1 : .5; });
    tip.innerHTML = `<div class="ct-d">${esc(x.full || x.label)}</div><div class="ct-v">${esc((o.fmt || nf)(x.value))}</div>${x.tip ? `<div class="ct-s">${esc(x.tip)}</div>` : ''}`;
    tip.hidden = false;
    const r = host.getBoundingClientRect(), bx = el.getBoundingClientRect();
    let tx = bx.left - r.left + bx.width / 2 + 10; if (tx + tip.offsetWidth > r.width - 4) tx = bx.left - r.left - tip.offsetWidth - 10;
    tip.style.left = Math.max(4, tx) + 'px'; tip.style.top = '6px';
  };
  host.onpointerleave = () => { tip.hidden = true; host.querySelectorAll('.col').forEach(c => { c.style.opacity = .85; }); };
  host.appendChild(tip);
  const ro = new ResizeObserver(() => { if (host.clientWidth) draw(); });
  ro.observe(host); draw();
  return { update(next) { Object.assign(o, next); draw(); }, destroy() { ro.disconnect(); } };
}

/* ---------- горизонтальные полосы (HTML) ---------- */
export function hbars(items, { color, fmt = nf, max = 0, empty = 'нет данных', onClickAttr } = {}) {
  let list = (items || []).filter(i => i.value != null);
  if (!list.length) return `<div class="dim" style="padding:8px 0">${esc(empty)}</div>`;
  if (max && list.length > max) list = list.slice(0, max);
  const mx = Math.max(...list.map(i => Math.abs(i.value)), 1e-9);
  return `<div class="hbars">${list.map((i, k) => `<div class="hb"${onClickAttr ? ` ${onClickAttr(i)}` : ''}><span class="hb-l" title="${esc(i.label)}">${esc(i.label)}</span><i class="hb-t"><em style="width:${(Math.abs(i.value) / mx * 100).toFixed(1)}%;background:${i.color || color || PALETTE[k % PALETTE.length]}"></em></i><b class="num">${esc(i.fmt ? i.fmt : fmt(i.value))}</b></div>`).join('')}</div>`;
}

/* ---------- стек-полоса ---------- */
export function stackbar(items, { height = 10 } = {}) {
  const pos = items.filter(i => i.value > 0), tot = pos.reduce((s, i) => s + i.value, 0) || 1;
  return `<div class="stackbar" style="height:${height}px">${pos.map(i => `<i style="flex:${i.value / tot};--c:${i.color}" data-tip="${esc(i.label)}: ${esc(i.fmt || nf(i.value))}"></i>`).join('')}</div>`;
}
export const legend = (items, fmt = nf) => `<div class="legend">${items.map(i => `<span style="--c:${i.color}">${esc(i.label)} <b class="num">${esc(i.fmt || fmt(i.value))}</b></span>`).join('')}</div>`;

/* ---------- пончик ---------- */
export function donut(items, { size = 140, thick = 18, center } = {}) {
  const data = items.filter(i => i.value > 0), tot = data.reduce((s, i) => s + i.value, 0);
  const r = (size - thick) / 2, c = size / 2, C = 2 * Math.PI * r;
  if (!tot) return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}"><circle cx="${c}" cy="${c}" r="${r}" fill="none" stroke="#232a37" stroke-width="${thick}"/></svg>`;
  let off = 0, s = `<svg class="donut" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img"><g transform="rotate(-90 ${c} ${c})"><circle cx="${c}" cy="${c}" r="${r}" fill="none" stroke="#232a37" stroke-width="${thick}"/>`;
  data.forEach((i, k) => {
    const len = i.value / tot * C, gap = data.length > 1 ? Math.min(3, len * 0.3) : 0;
    s += `<circle cx="${c}" cy="${c}" r="${r}" fill="none" stroke="${i.color || PALETTE[k % PALETTE.length]}" stroke-width="${thick}" stroke-dasharray="${num(Math.max(0, len - gap))} ${num(C)}" stroke-dashoffset="${num(-off)}" data-tip="${esc(i.label)}: ${esc(i.fmt || nf(i.value))} (${nd(i.value / tot * 100, 1)}%)"/>`;
    off += len;
  });
  s += '</g>';
  if (center) s += `<text x="${c}" y="${c + 1}" text-anchor="middle" fill="#e9ebf1" font-size="${size * 0.17}" font-weight="650">${esc(center.value)}</text><text x="${c}" y="${c + size * 0.13}" text-anchor="middle" fill="#6f7789" font-size="${size * 0.085}">${esc(center.label || '')}</text>`;
  return s + '</svg>';
}

/* ---------- радар (Big Five) ---------- */
export function radar(items, { size = 200 } = {}) {
  const n = items.length, c = size / 2, R = size / 2 - 34;
  const pt = (i, f) => { const a = -Math.PI / 2 + i * 2 * Math.PI / n; return [c + Math.cos(a) * R * f, c + Math.sin(a) * R * f]; };
  let s = `<svg class="radar" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img">`;
  for (const f of [0.25, 0.5, 0.75, 1]) s += `<polygon points="${items.map((_, i) => pt(i, f).map(num).join(',')).join(' ')}" fill="none" stroke="rgba(255,255,255,${f === 1 ? .14 : .06})"/>`;
  items.forEach((_, i) => { const [x, y] = pt(i, 1); s += `<line x1="${c}" y1="${c}" x2="${num(x)}" y2="${num(y)}" stroke="rgba(255,255,255,.06)"/>`; });
  s += `<polygon points="${items.map((it, i) => pt(i, clamp(it.value)).map(num).join(',')).join(' ')}" fill="rgba(231,181,82,.22)" stroke="${GOLD}" stroke-width="1.8" stroke-linejoin="round"/>`;
  items.forEach((it, i) => {
    const [x, y] = pt(i, clamp(it.value)); s += `<circle cx="${num(x)}" cy="${num(y)}" r="3" fill="${GOLD}" data-tip="${esc(it.label)}: ${nd(it.value, 2)}"/>`;
    const [lx, ly] = pt(i, 1.2); const anchor = Math.abs(lx - c) < 6 ? 'middle' : lx > c ? 'start' : 'end';
    s += `<text x="${num(lx)}" y="${num(ly + 3)}" text-anchor="${anchor}" fill="#a7aebe" font-size="10.5">${esc(it.label)}</text>`;
  });
  return s + '</svg>';
}
