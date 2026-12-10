// AI World viewer: рейтинги, статистика мира, досье жителя и «Режим Бога».
// Подключение:  import { Stats } from './stats.js';
//   Stats.init({ rankBtn, godBtn, onLocate: id => ..., onOpenBusiness: id => ..., social: Social, onChange: () => ... });
// Всё общение с сервером — тот же origin: /api/rankings, /api/stats, /api/resident/{id}, /api/world, POST /api/god.

const API = location.origin;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const nf = n => Math.round(Number(n) || 0).toLocaleString('ru-RU').replace(/[  ]/g, ' ');
const nd = (n, d = 1) => (Number(n) || 0).toLocaleString('ru-RU', { minimumFractionDigits: 0, maximumFractionDigits: d }).replace(/[  ]/g, ' ');
const uah = n => `${nf(n)} грн`;
const usd = n => `${nf(n)} $`;
const pct = (x, d = 1) => `${nd((Number(x) || 0) * 100, d)}%`;

async function api(url, opt) {
  const r = await fetch(API + url, opt);
  let j = null; try { j = await r.json(); } catch { /* not json */ }
  if (!r.ok) { const e = new Error((j && j.error) || 'HTTP ' + r.status); e.status = r.status; throw e; }
  return j;
}

/* ------------------------------------------------------------------ справочники */
const CITIES = [
  ['kyiv', 'Киев', 'UA', 'Kyiv'], ['lviv', 'Львов', 'UA', 'Lviv'], ['odesa', 'Одесса', 'UA', 'Odesa'], ['kharkiv', 'Харьков', 'UA', 'Kharkiv'], ['dnipro', 'Днепр', 'UA', 'Dnipro'],
  ['warsaw', 'Варшава', 'PL', 'Warsaw'], ['krakow', 'Краков', 'PL', 'Krakow'], ['berlin', 'Берлин', 'DE', 'Berlin'], ['munich', 'Мюнхен', 'DE', 'Munich'], ['prague', 'Прага', 'CZ', 'Prague'],
  ['london', 'Лондон', 'GB', 'London'], ['new_york', 'Нью-Йорк', 'US', 'New York'], ['san_francisco', 'Сан-Франциско', 'US', 'San Francisco'], ['toronto', 'Торонто', 'CA', 'Toronto'],
  ['istanbul', 'Стамбул', 'TR', 'Istanbul'], ['dubai', 'Дубай', 'AE', 'Dubai'], ['tbilisi', 'Тбилиси', 'GE', 'Tbilisi'], ['tel_aviv', 'Тель-Авив', 'IL', 'Tel Aviv'],
  ['barcelona', 'Барселона', 'ES', 'Barcelona'], ['rome', 'Рим', 'IT', 'Rome'], ['paris', 'Париж', 'FR', 'Paris'], ['amsterdam', 'Амстердам', 'NL', 'Amsterdam'],
  ['stockholm', 'Стокгольм', 'SE', 'Stockholm'], ['vilnius', 'Вильнюс', 'LT', 'Vilnius'], ['lisbon', 'Лиссабон', 'PT', 'Lisbon'], ['hurghada', 'Хургада', 'EG', 'Hurghada'],
  ['bangkok', 'Бангкок', 'TH', 'Bangkok'], ['tokyo', 'Токио', 'JP', 'Tokyo'], ['moscow', 'Москва', 'RU', 'Moscow'], ['minsk', 'Минск', 'BY', 'Minsk'],
  ['shanghai', 'Шанхай', 'CN', 'Shanghai'], ['mumbai', 'Мумбаи', 'IN', 'Mumbai'], ['lagos', 'Лагос', 'NG', 'Lagos'], ['sao_paulo', 'Сан-Паулу', 'BR', 'Sao Paulo'],
];
const COUNTRIES = [['UA', 'Украина'], ['PL', 'Польша'], ['DE', 'Германия'], ['CZ', 'Чехия'], ['GB', 'Великобритания'], ['US', 'США'], ['CA', 'Канада'], ['TR', 'Турция'], ['AE', 'ОАЭ'], ['GE', 'Грузия'], ['IL', 'Израиль'], ['ES', 'Испания'], ['IT', 'Италия'], ['FR', 'Франция'], ['NL', 'Нидерланды'], ['SE', 'Швеция'], ['LT', 'Литва'], ['PT', 'Португалия'], ['EG', 'Египет'], ['TH', 'Таиланд'], ['JP', 'Япония'], ['RU', 'Россия'], ['BY', 'Беларусь'], ['CN', 'Китай'], ['IN', 'Индия'], ['NG', 'Нигерия'], ['BR', 'Бразилия']];
const DISTRICTS = [['pecherskyi', 'Печерский'], ['shevchenkivskyi', 'Шевченковский'], ['podilskyi', 'Подольский'], ['holosiivskyi', 'Голосеевский'], ['solomianskyi', 'Соломенский'], ['obolonskyi', 'Оболонский'], ['dniprovskyi', 'Днепровский'], ['darnytskyi', 'Дарницкий'], ['sviatoshynskyi', 'Святошинский'], ['desnianskyi', 'Деснянский']];
const LANGS = [['uk', 'украинский'], ['ru', 'русский'], ['en', 'английский'], ['de', 'немецкий'], ['pl', 'польский'], ['cs', 'чешский'], ['fr', 'французский'], ['es', 'испанский'], ['it', 'итальянский'], ['tr', 'турецкий'], ['ar', 'арабский'], ['he', 'иврит'], ['ka', 'грузинский'], ['nl', 'нидерландский'], ['sv', 'шведский'], ['lt', 'литовский'], ['pt', 'португальский'], ['ja', 'японский'], ['th', 'тайский'], ['zh', 'китайский'], ['hi', 'хинди'], ['be', 'белорусский']];
const ARCH = { consulting: 'Консалтинг', creative_studio: 'Креативная студия', education: 'Образование', food_venue: 'Общепит', local_service: 'Локальные услуги', online_store: 'Интернет-магазин' };
const TIER = { budget: 'эконом', standard: 'стандарт', premium: 'премиум' };
const LIFESTYLE = { budget: 'эконом', frugal: 'экономный', standard: 'стандарт', modest: 'скромный', comfortable: 'комфортный', premium: 'премиум', luxury: 'роскошный' };
const mapOf = arr => new Map(arr.map(x => [x[0], x[1]]));
const CITY_RU = mapOf(CITIES), COUNTRY_RU = mapOf(COUNTRIES), DIST_RU = mapOf(DISTRICTS);
const CITY_BY_EN = new Map(CITIES.map(c => [c[3], c[1]]));
DIST_RU.set('center', 'Центр');
const cityName = c => CITY_RU.get(c) || CITY_BY_EN.get(c) || c;
const distName = d => DIST_RU.get(d) || d;

const BODY = [['health', 'Здоровье', '#4de1a6'], ['energy', 'Энергия', '#ffcf6b'], ['fitness', 'Форма', '#7aa7ff'], ['appearance', 'Внешность', '#b48cff'], ['mood', 'Настроение', '#ff9ec4']];
const TRAITS = [['openness', 'Открытость'], ['conscientiousness', 'Добросовестность'], ['extraversion', 'Экстраверсия'], ['agreeableness', 'Доброжелательность'], ['neuroticism', 'Нейротизм']];
const STATS = [['health', 'Здоровье'], ['energy', 'Энергия'], ['fitness', 'Форма'], ['appearance', 'Внешность'], ['mood', 'Настроение'], ['skill', 'Навык']];

const GROUPS = [
  ['Люди — деньги', ['net_worth', 'cash', 'income_total', 'spent_total', 'wage', 'debt', 'investors', 'founders', 'job_creators']],
  ['Люди — соцсеть', ['followers', 'likes', 'posts', 'messages', 'popular', 'friends']],
  ['Люди — путешествия и язык', ['trips', 'polyglots', 'paperwork']],
  ['Люди — характер и здоровье', ['skill', 'health', 'fitness', 'appearance', 'mood_top', 'mood_low', 'oldest', 'youngest', 'openness', 'conscientiousness', 'extraversion', 'agreeableness', 'neuroticism']],
];
const hueOf = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h % 360; };
const av = (name, size = 30) => `<i class="st-av" style="--h:${hueOf(name)};--s:${size}px">${esc((String(name).trim()[0] || '?').toUpperCase())}</i>`;
const permitText = p => (typeof p === 'object' && p ? `${COUNTRY_RU.get(p.country) || p.country || ''}${p.allows_work === false ? ' · без права работы' : p.allows_work ? ' · можно работать' : ''}${p.years_to_citizenship ? ` · до гражданства ${nd(p.years_to_citizenship, 1)} л.` : ''}` : plain(p));
const plain = v => {
  if (v == null) return '';
  if (Array.isArray(v)) return v.map(plain).join(', ');
  if (typeof v === 'object') return Object.entries(v).filter(([, x]) => x != null && x !== '').map(([k, x]) => `${k}: ${plain(x)}`).join(' · ');
  return String(v);
};

/* ------------------------------------------------------------------ состояние */
const opts = { rankBtn: null, godBtn: null, onLocate: null, onOpenBusiness: null, social: null, onChange: null };
const ST = {
  view: 'rank', listId: 'net_worth', limit: 30, rank: null, stats: null, loading: false, open: false,
  dz: { id: null, data: null, hist: [], more: { tl: false }, err: null },
  god: { open: false, mode: 'one', sel: new Set(), residents: [], q: '' },
};
let el = {};

/* ------------------------------------------------------------------ DOM */
function build() {
  if (!document.querySelector('link[href$="stats.css"]')) { const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = new URL('./stats.css', import.meta.url).href; document.head.appendChild(css); }
  const root = document.createElement('div'); root.className = 'st-root';
  root.innerHTML = `
  <section class="st-panel" id="st-panel" role="dialog" aria-label="Рейтинги и статистика">
    <div class="st-head">
      <div class="st-title"><span class="k">AI World</span><h2 id="st-h">Рейтинги</h2></div>
      <div class="st-tabs" role="tablist"><button data-v="rank" class="on">Рейтинги</button><button data-v="stats">Статистика мира</button></div>
      <button class="st-x" id="st-x" aria-label="Закрыть">✕</button>
    </div>
    <div class="st-meta" id="st-meta"></div>
    <div class="st-body" id="st-body"></div>
  </section>
  <div class="dz-back" id="dz-back"></div>
  <aside class="dz" id="dz" role="dialog" aria-label="Досье"></aside>
  <div class="gd-back" id="gd-back"><div class="gd" id="gd" role="dialog" aria-label="Режим Бога"></div></div>
  <div class="cf-back" id="cf-back"><div class="cf" id="cf"></div></div>
  <div class="toasts" id="toasts" aria-live="polite"></div>`;
  document.body.appendChild(root);
  el = { panel: $('#st-panel'), body: $('#st-body'), meta: $('#st-meta'), h: $('#st-h'), dz: $('#dz'), dzBack: $('#dz-back'), gdBack: $('#gd-back'), gd: $('#gd'), cfBack: $('#cf-back'), cf: $('#cf'), toasts: $('#toasts') };
  $('#st-x').onclick = closePanel;
  $('.st-tabs', el.panel).onclick = e => { const b = e.target.closest('[data-v]'); if (b) setView(b.dataset.v); };
  el.dzBack.onclick = closeDossier;
  el.gdBack.addEventListener('mousedown', e => { if (e.target === el.gdBack) closeGod(); });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (el.cfBack.classList.contains('open')) closeConfirm(false);
    else if (ST.god.open) closeGod();
    else if (el.dz.classList.contains('open')) closeDossier();
    else if (ST.open) closePanel();
  });
  // любое имя жителя в наших панелях
  root.addEventListener('click', e => {
    const t = e.target.closest('[data-rid]'); if (!t) return;
    e.preventDefault(); openDossier(Number(t.dataset.rid), { push: el.dz.classList.contains('open') });
  });
  // имена в панели «Соцсеть/Переписки/Бизнес» тоже открывают досье
  document.addEventListener('click', e => {
    const t = e.target.closest('.sx-panel .sx-body [data-act^="res:"], .sx-panel .sx-body [data-act^="bizres:"]'); if (!t) return;
    e.stopPropagation(); e.preventDefault(); openDossier(Number(t.dataset.act.split(':')[1]));
  }, true);
}

/* ------------------------------------------------------------------ панель: рейтинги / статистика */
function setView(v, noload) {
  ST.view = v; $$('.st-tabs button', el.panel).forEach(b => b.classList.toggle('on', b.dataset.v === v));
  el.h.textContent = v === 'rank' ? 'Рейтинги' : 'Статистика мира';
  render();
  if (noload) return;
  if (v === 'stats' && !ST.stats) loadStats(); if (v === 'rank' && !ST.rank) loadRank();
}
export function openPanel(view) {
  ST.open = true; el.panel.classList.add('open'); opts.rankBtn?.setAttribute('aria-pressed', 'true');
  if (view) ST.view = view;
  setView(ST.view, true); refreshPanel();
}
export function closePanel() { ST.open = false; el.panel.classList.remove('open'); opts.rankBtn?.setAttribute('aria-pressed', 'false'); }
const togglePanel = () => (ST.open ? closePanel() : openPanel());
async function loadRank() {
  try { ST.rank = await api(`/api/rankings?limit=${ST.limit}`); ST.err = null; } catch (e) { ST.err = e.message; }
  if (ST.open && ST.view === 'rank') render();
}
async function loadStats() {
  try { ST.stats = await api('/api/stats'); ST.err = null; } catch (e) { ST.err = e.message; }
  if (ST.open && ST.view === 'stats') render();
}
function refreshPanel() { if (ST.view === 'rank') return loadRank(); return loadStats(); }
function render() {
  if (ST.view === 'rank') renderRank(); else renderStats();
  const d = (ST.rank || ST.stats);
  el.meta.innerHTML = d ? `<span>Дата мира: <b>${esc(d.date)}</b></span><span>Курс: <b>${nd(d.usd_rate, 2)} грн/$</b></span>` : '';
}

function listById(id) { const r = ST.rank; if (!r) return null; return r.residents.find(l => l.id === id) || r.businesses.find(l => l.id === id) || null; }
function fmtVal(v, unit, id) {
  unit = unit || '';
  if (unit.startsWith('грн')) return `${nf(v)}<small>${esc(unit)}</small>`;
  let s;
  if (unit.includes('0–1')) s = nd(v, 2);
  else if (unit.includes('0–100')) s = nd(v, 1);
  else s = Number.isInteger(v) ? nf(v) : nd(v, 1);
  return `${s}<small>${esc(unit)}</small>`;
}
function renderRank() {
  const r = ST.rank;
  if (!r) { el.body.innerHTML = `<div class="rk-empty" style="flex:1">${ST.err ? 'Не удалось загрузить рейтинги: ' + esc(ST.err) : 'Загрузка рейтингов…'}</div>`; return; }
  const known = new Set(GROUPS.flatMap(g => g[1]));
  const groups = GROUPS.map(([t, ids]) => [t, ids.filter(id => r.residents.some(l => l.id === id))]);
  const rest = r.residents.filter(l => !known.has(l.id)).map(l => l.id);
  if (rest.length) groups.push(['Люди — прочее', rest]);
  groups.push(['Бизнесы', r.businesses.map(l => l.id)]);
  const titleOf = id => listById(id)?.title || id;
  if (!listById(ST.listId)) ST.listId = 'net_worth';
  const side = groups.filter(g => g[1].length).map(([t, ids]) => `<div class="rk-grp">${esc(t)}</div>` + ids.map(id => `<button class="rk-item${id === 'net_worth' ? ' gold' : ''}${id === ST.listId ? ' on' : ''}" data-l="${esc(id)}">${esc(titleOf(id))}</button>`).join('')).join('');
  const L = listById(ST.listId);
  const isBiz = r.businesses.includes(L);
  const forbes = L && L.id === 'net_worth';
  const rows = (L?.rows || []);
  const top = Math.max(...rows.map(x => Math.abs(x.value)), 1e-9);
  const main = !L ? '' : `
    <div class="rk-top"><div><h3>${esc(L.title)}</h3>${L.note ? `<p>${esc(L.note)}</p>` : ''}</div>
      <label class="lim">Показать <select id="rk-lim">${[10, 30, 50].map(n => `<option${n === ST.limit ? ' selected' : ''}>${n}</option>`).join('')}</select></label></div>
    ${rows.length ? rows.map(x => rankRow(x, L, top, forbes, isBiz)).join('') : '<div class="rk-empty">В этом рейтинге пока никого нет</div>'}`;
  const prev = $('.rk-main', el.body)?.scrollTop || 0, prevSide = $('.rk-side', el.body)?.scrollTop || 0;
  el.body.innerHTML = `<div class="rk-side st-scroll">${side}</div><div class="rk-main st-scroll">${main}</div>`;
  const m = $('.rk-main', el.body); if (m) m.scrollTop = prev; const s = $('.rk-side', el.body); if (s) s.scrollTop = prevSide;
  $('.rk-side', el.body).onclick = e => { const b = e.target.closest('[data-l]'); if (b) { ST.listId = b.dataset.l; renderRank(); const mm = $('.rk-main', el.body); if (mm) mm.scrollTop = 0; } };
  const lim = $('#rk-lim', el.body); if (lim) lim.onchange = () => { ST.limit = Number(lim.value); loadRank(); };
  $$('[data-biz]', el.body).forEach(b => b.onclick = () => opts.onOpenBusiness?.(Number(b.dataset.biz)));
}
const FB_COL = [['налич', '#7aa7ff'], ['бизнес', '#ffb347'], ['доли', '#b48cff'], ['жиль', '#4de1a6']];
function rankRow(x, L, top, forbes, isBiz) {
  const w = clamp(Math.abs(x.value) / top, 0, 1) * 100;
  const cls = `rk-row${x.place <= 3 ? ' p' + x.place : ''}${forbes ? ' fb' : ''}`;
  const name = isBiz
    ? (opts.onOpenBusiness ? `<button class="rk-name" data-biz="${x.id}">${av(x.name, forbes ? 38 : 28)}<span>${esc(x.name)}</span></button>` : `<span class="rk-name">${av(x.name, 28)}<span>${esc(x.name)}</span></span>`)
    : `<button class="rk-name" data-rid="${x.id}">${av(x.name, forbes ? 38 : 28)}<span>${esc(x.name)}</span></button>`;
  if (forbes) {
    const parts = String(x.detail || '').split(' · ');
    const um = /≈\s*([\d\s.,-]+)\s*\$/.exec(parts[0] || '');
    const chips = parts.slice(1).map(p => { const m = /^(.*?)\s+(-?[\d.]+)$/.exec(p); return m ? { l: m[1], v: Number(m[2]) } : { l: p, v: NaN }; });
    const tot = chips.reduce((a, c) => a + (c.v > 0 ? c.v : 0), 0) || 1;
    const stack = chips.map(c => { const col = (FB_COL.find(f => c.l.startsWith(f[0])) || [0, '#888'])[1]; return c.v > 0 ? `<i style="width:${c.v / tot * 100}%;background:${col}" title="${esc(c.l)}"></i>` : ''; }).join('');
    return `<div class="${cls}"><div class="bg" style="--w:${w}"></div><div class="rk-pl">${x.place}</div>${name}
      <div><div class="fb-chips">${chips.map(c => `<span>${esc(c.l)}<b>${isNaN(c.v) ? '' : nf(c.v)}</b></span>`).join('')}</div><div class="fb-stack">${stack}</div></div>
      <div class="rk-val">${nf(x.value)}<small>грн</small>${um ? `<span class="usd">≈ ${esc(um[1].trim().replace(/\s+/g, ' '))} $</span>` : ''}</div></div>`;
  }
  return `<div class="${cls}"><div class="bg" style="--w:${w}"></div><div class="rk-pl">${x.place}</div>${name}<div class="rk-val">${fmtVal(x.value, L.unit)}</div><div class="rk-det">${esc(x.detail || '')}</div></div>`;
}

/* --- статистика мира --- */
const BCOL = ['#7aa7ff', '#4de1a6', '#ffb347', '#b48cff', '#ff9ec4', '#8fe3ff', '#ff8a6b', '#c6e86b'];
function hbars(map, o = {}) {
  let e = Object.entries(map || {}); if (!e.length) return '<div class="mut">нет данных</div>';
  if (o.order) e.sort((a, b) => o.order.indexOf(a[0]) - o.order.indexOf(b[0])); else e.sort((a, b) => b[1] - a[1]);
  if (o.max && e.length > o.max) e = e.slice(0, o.max);
  const mx = Math.max(...e.map(x => x[1]), 1);
  return e.map(([k, v], i) => `<div class="hb"><span title="${esc(o.label ? o.label(k) : k)}">${esc(o.label ? o.label(k) : k)}</span><i><em style="--w:${v / mx * 100};--c:${o.color || BCOL[i % BCOL.length]}"></em></i><b>${nf(v)}</b></div>`).join('');
}
const kpi = (v, l, c = '') => `<div class="kpi"><b class="${c}">${v}</b><small>${l}</small></div>`;
function renderStats() {
  const s = ST.stats;
  if (!s) { el.body.innerHTML = `<div class="rk-empty" style="flex:1">${ST.err ? 'Не удалось загрузить статистику: ' + esc(ST.err) : 'Загрузка статистики…'}</div>`; return; }
  const p = s.population, w = s.wealth, inc = s.income, b = s.business, m = s.migration, so = s.social, wb = s.wellbeing;
  const sexTot = Object.values(p.by_sex || {}).reduce((a, c) => a + c, 0) || 1;
  const SEXC = { Female: '#ff9ec4', female: '#ff9ec4', Male: '#7aa7ff', male: '#7aa7ff' }, SEXR = { Female: 'Женщины', female: 'Женщины', Male: 'Мужчины', male: 'Мужчины' };
  const sexE = Object.entries(p.by_sex || {});
  const ageOrder = Object.keys(p.by_age || {});
  const maxW = Math.max(w.p90_uah, w.mean_uah, w.median_uah, 1) * 1.05, minW = Math.min(0, w.p10_uah);
  const pos = v => clamp((v - minW) / (maxW - minW)) * 100;
  const langs = Object.entries(s.languages || {});
  el.body.innerHTML = `<div class="ws st-scroll"><div class="ws-grid">
  <div class="ws-card"><h4>Население <small>${nf(p.alive + p.dead)} всего</small></h4>
    <div class="kpis">${kpi(nf(p.alive), 'живых', 'mt')}${kpi(nf(p.dead), 'умерших', 'wr')}${kpi(nd(p.mean_age, 1), 'средний возраст')}</div>
    <div class="seg">${sexE.map(([k, v]) => `<i style="width:${v / sexTot * 100}%;background:${SEXC[k] || '#8d96b8'}"></i>`).join('')}</div>
    <div class="seg-l">${sexE.map(([k, v]) => `<span style="--c:${SEXC[k] || '#8d96b8'}">${SEXR[k] || esc(k)}<b>${nf(v)}</b></span>`).join('')}</div>
    <h4 style="margin-top:16px">По возрасту</h4>${hbars(p.by_age, { order: ageOrder, color: '#7aa7ff' })}</div>
  <div class="ws-card"><h4>По городам</h4>${hbars(p.by_city, { label: cityName, color: '#4de1a6' })}
    <h4 style="margin-top:16px">По странам проживания</h4>${hbars(p.by_country, { label: c => COUNTRY_RU.get(c) || c, color: '#8fe3ff' })}
    <h4 style="margin-top:16px">Гражданство</h4>${hbars(p.by_citizenship, { label: c => COUNTRY_RU.get(c) || c, color: '#b48cff' })}</div>
  <div class="ws-card"><h4>По районам</h4>${hbars(p.by_district, { label: distName, color: '#ffb347' })}</div>
  <div class="ws-card wide"><h4>Богатство <small>чистый капитал жителей</small></h4>
    <div class="kpis">${kpi(nd(w.gini, 2), 'индекс Джини', w.gini > .5 ? 'wr' : 'am')}${kpi(uah(w.median_uah), 'медиана', 'am')}${kpi(uah(w.mean_uah), 'среднее')}${kpi(pct(w.top1_share, 0), 'доля топ-1%', 'wr')}${kpi(pct(w.top10pct_share, 0), 'доля топ-10%', 'wr')}${kpi(nf(w.in_debt), 'в долгах', 'wr')}</div>
    <div class="rangebar"><div class="tr"></div><div class="rg" style="left:${pos(w.p10_uah)}%;width:${pos(w.p90_uah) - pos(w.p10_uah)}%"></div>
      <div class="pt" style="left:${pos(w.p10_uah)}%"><u>p10</u><s>${nf(w.p10_uah)}</s></div>
      <div class="pt" style="left:${pos(w.median_uah)}%"><u>медиана</u><s>${nf(w.median_uah)}</s></div>
      <div class="pt" style="left:${pos(w.mean_uah)}%;background:#ffcf6b"><u>среднее</u><s style="top:-26px"></s></div>
      <div class="pt" style="left:${pos(w.p90_uah)}%"><u>p90</u><s>${nf(w.p90_uah)}</s></div></div>
    <div class="ws-note">Всего в мире: <b>${uah(w.total_uah)}</b> · шкала от p10 до p90 (грн), золотая метка — среднее.</div></div>
  <div class="ws-card"><h4>Работа</h4><div class="kpis">${kpi(uah(inc.median_wage_uah), 'медианная зарплата', 'am')}${kpi(uah(inc.p90_wage_uah), 'зарплата p90')}${kpi(nf(inc.workers), 'работают')}${kpi(pct(inc.jobless_share, 0), 'безработица', inc.jobless_share > .1 ? 'wr' : 'mt')}</div></div>
  <div class="ws-card"><h4>Бизнес</h4><div class="kpis">${kpi(nf(b.open), 'открыто', 'mt')}${kpi(nf(b.closed), 'закрыто', 'wr')}${kpi(nf(b.staff), 'сотрудников')}${kpi(uah(b.total_value_uah), 'стоимость всего', 'am')}</div>
    <h4>По типам</h4>${hbars(b.by_archetype, { label: k => ARCH[k] || k, color: '#ffb347' })}</div>
  <div class="ws-card"><h4>Миграция</h4><div class="kpis">${kpi(nf(m.abroad), 'за границей', 'bl')}${kpi(nf(m.with_permit), 'с ВНЖ')}${kpi(nf(m.foreign_citizens), 'иностранцев')}${kpi(nf(m.trips_total), 'поездок')}${kpi(nf(m.moves_total), 'переездов')}${kpi(nf(m.deportations), 'депортаций', m.deportations ? 'wr' : '')}</div></div>
  <div class="ws-card"><h4>Соцсеть</h4><div class="kpis">${kpi(nf(so.followers_total), 'подписчиков', 'bl')}${kpi(nf(so.posts_total), 'постов')}${kpi(nf(so.likes_total), 'лайков', 'am')}${kpi(nf(so.messages_total), 'сообщений', 'mt')}</div></div>
  <div class="ws-card"><h4>Самочувствие <small>среднее по живым</small></h4>${BODY.filter(x => wb[x[0]] != null).map(([k, l, c]) => `<div class="bar2"><span>${l}</span><i><em style="--w:${clamp(wb[k], 0, 100)};--c:${c}"></em></i><b>${nd(wb[k], 0)}</b></div>`).join('')}</div>
  <div class="ws-card"><h4>Языки <small>носителей и знающих</small></h4>${hbars(Object.fromEntries(langs), { label: c => LANG_RU(c), color: '#8fe3ff', max: 12 })}</div>
  </div></div>`;
}
const LANG_RU = c => LANGS.find(l => l[0] === c)?.[1] || c;

/* ------------------------------------------------------------------ досье */
export async function openDossier(id, o = {}) {
  if (id == null || isNaN(id)) return;
  const D = ST.dz;
  if (o.push && D.id != null && D.id !== id) D.hist.push(D.id); else if (!o.push && !o.back) D.hist = [];
  D.id = id; D.err = null; D.more.tl = false;
  el.dz.classList.add('open'); el.dzBack.classList.add('open');
  if (!D.data || D.data.id !== id) { D.data = null; renderDossier(); el.dz.querySelector('.dz-body')?.scrollTo(0, 0); }
  await loadDossier();
}
async function loadDossier(keepScroll) {
  const D = ST.dz, id = D.id; if (id == null) return;
  try { const d = await api(`/api/resident/${id}`); if (D.id !== id) return; D.data = d; D.err = null; }
  catch (e) { if (D.id !== id) return; D.err = e.status === 404 ? 'Житель не найден' : e.message; D.data = null; }
  const sc = el.dz.querySelector('.dz-body')?.scrollTop || 0;
  renderDossier(); if (keepScroll) { const b = el.dz.querySelector('.dz-body'); if (b) b.scrollTop = sc; }
}
export function closeDossier() { el.dz.classList.remove('open'); el.dzBack.classList.remove('open'); ST.dz.id = null; ST.dz.hist = []; }
const barRow = (l, v, max, c, fmt) => `<div class="bar2"><span>${l}</span><i><em style="--w:${clamp(v / max) * 100};--c:${c}"></em></i><b>${fmt ? fmt(v) : nd(v, max === 1 ? 2 : 0)}</b></div>`;
function renderDossier() {
  const D = ST.dz, d = D.data;
  if (D.err) { el.dz.innerHTML = `<div class="dz-top"><div class="dz-row1"><h2>Досье</h2><button class="dz-close" data-act="close" aria-label="Закрыть">✕</button></div></div><div class="dz-err">${esc(D.err)}</div>`; bindDossier(); return; }
  if (!d) { el.dz.innerHTML = `<div class="dz-top"><div class="dz-row1"><h2>Досье</h2><button class="dz-close" data-act="close" aria-label="Закрыть">✕</button></div></div><div class="dz-load">Загрузка досье…</div>`; bindDossier(); return; }
  const f = d.finance, res = d.residence, lg = d.legal, so = d.social, wk = d.work;
  const female = /^f/i.test(d.sex || '');
  const where = `${cityName(res.city_id || res.city)}${res.district && res.district !== res.city_id ? ' · ' + distName(res.district) : ''}`;
  const away = res.away ? ` <span class="chip away">в поездке: ${esc(cityName(res.away))}</span>` : '';
  // капитал
  const comps = [['Наличные', f.cash_uah, '#7aa7ff'], ['Свои бизнесы', f.own_businesses_uah, '#ffb347'], ['Доли в чужих', f.stakes_uah, '#b48cff'], ['Жильё', f.home_uah, '#4de1a6']];
  const posSum = comps.reduce((a, c) => a + Math.max(0, c[1]), 0) || 1;
  const stack = comps.map(c => c[1] > 0 ? `<i style="width:${c[1] / posSum * 100}%;background:${c[2]}" title="${c[0]}: ${uah(c[1])}"></i>` : '').join('');
  const earned = [['Зарплата', f.earned_wages_uah, '#4de1a6'], ['Дивиденды', f.earned_dividends_uah, '#ffcf6b'], ['Блог', f.earned_creator_uah, '#b48cff'], ['Выплаты бизнеса', f.earned_business_payout_uah, '#7aa7ff']];
  const earnedSum = earned.reduce((a, c) => a + c[1], 0), spentSum = f.spent_living_uah + f.spent_consumption_uah;
  const rels = [...(d.relations || [])].sort((a, b) => b.closeness - a.closeness);
  const friends = rels.filter(r => r.closeness > 0.15).slice(0, 10), foes = rels.filter(r => r.closeness < -0.1).sort((a, b) => a.closeness - b.closeness).slice(0, 8);
  const rest = rels.filter(r => !friends.includes(r) && !foes.includes(r)).slice(0, 8);
  const relBtn = (r, cls) => `<button class="${cls}" data-rid="${r.id}">${av(r.name, 22)}<span>${esc(r.name)}</span><small>${r.closeness > 0 ? '+' : ''}${nd(r.closeness, 2)}</small></button>`;
  const tl = d.timeline || [], tlShow = D.more.tl ? tl : tl.slice(0, 18);
  const diary = [...(d.diary || [])].slice(-14).reverse();
  const nPosts = so.posts || 0;
  el.dz.innerHTML = `
  <div class="dz-top"><div class="dz-row1">${av(d.name, 54)}<div style="min-width:0"><h2>${esc(d.name)}<span class="chip ${d.alive ? 'alive' : 'dead'}">${d.alive ? 'жив' : 'умер' + (female ? 'ла' : '') + (d.died ? ' ' + esc(d.died) : '')}</span></h2>
      <div class="dz-sub">№${d.id} · ${female ? 'женщина' : 'мужчина'}, ${d.age} · родил${female ? 'ась' : 'ся'} ${esc(d.born)} · ${esc(where)}${res.owns_home ? ' · своё жильё' : ''}${away}</div></div>
      <button class="dz-close" data-act="close" aria-label="Закрыть">✕</button></div>
    <div class="dz-btns">${D.hist.length ? '<button class="dz-btn" data-act="back">← назад</button>' : ''}<button class="dz-btn god" data-act="god">⚡ Режим Бога</button>${opts.onLocate ? '<button class="dz-btn" data-act="locate">На карте</button>' : ''}${opts.social ? `<button class="dz-btn" data-act="feed"${nPosts ? '' : ' disabled'}>Посты · ${nPosts}</button><button class="dz-btn" data-act="chats"${(so.messages_sent || so.messages_received) ? '' : ' disabled'}>Переписки</button>` : ''}</div></div>
  <div class="dz-body st-scroll">
    <section class="dz-sec"><h3>Биография</h3><div class="dz-bio">${esc(d.biography || '—')}</div></section>

    <section class="dz-sec"><h3>Финансы <small>курс ${nd(f.usd_rate, 2)} грн/$</small></h3>
      <div class="dz-nw"><b>${uah(f.net_worth_uah)}</b><span>≈ ${usd(f.net_worth_usd)}</span></div>
      <div class="fb-stack" style="height:10px;border-radius:6px">${stack}</div>
      <div class="seg-l" style="margin-top:9px">${comps.map(c => `<span style="--c:${c[2]}">${c[0]}<b>${uah(c[1])}</b></span>`).join('')}</div>
      <div class="dz-two" style="margin-top:12px">
        <div class="dz-mini"><h5>Доход за всё время · ${uah(earnedSum)}</h5>${earned.map(c => `<div class="kv"><span>${c[0]}</span><b class="${c[1] > 0 ? 'pos' : ''}">${uah(c[1])}</b></div>`).join('')}</div>
        <div class="dz-mini"><h5>Расходы · ${uah(spentSum)}</h5><div class="kv"><span>Жильё и еда</span><b>${uah(f.spent_living_uah)}</b></div><div class="kv"><span>Покупки</span><b>${uah(f.spent_consumption_uah)}</b></div><div class="kv"><span>Пик наличных</span><b>${uah(f.peak_cash_uah)}</b></div><div class="kv"><span>Баланс</span><b class="${earnedSum - spentSum >= 0 ? 'pos' : 'neg'}">${uah(earnedSum - spentSum)}</b></div></div></div></section>

    <section class="dz-sec"><h3>Работа и бизнес</h3>
      <div class="dz-two"><div class="dz-mini"><h5>Занятость</h5><div class="kv"><span>Профессия</span><b>${esc(wk.profession_title || wk.profession || 'безработный')}</b></div><div class="kv"><span>Зарплата</span><b>${wk.wage_uah ? uah(wk.wage_uah) + '/мес' : '—'}</b></div><div class="kv"><span>Работодатель</span><b>${wk.employer ? `<button class="mut" style="text-decoration:underline;text-align:right" data-biz="${wk.employer.id}">${esc(wk.employer.name)}</button>` : '—'}</b></div></div>
      <div class="dz-mini"><h5>Образ жизни</h5><div class="kv"><span>Стиль</span><b>${esc(LIFESTYLE[d.lifestyle] || d.lifestyle || '—')}</b></div><div class="kv"><span>Навык</span><b>${nd(d.skill, 0)} / 100</b></div></div></div>
      ${(d.businesses || []).length ? `<h3 style="margin-top:14px">Свои бизнесы</h3>` + d.businesses.map(b => `<button class="bx${b.open ? '' : ' closed'}" data-biz="${b.id}"><div><b>${esc(b.name)}</b><small>${esc(ARCH[b.archetype] || b.archetype)} · основан ${esc(b.founded || '—')}${b.open ? '' : ' · закрыт ' + esc(b.closed || '')} · сотрудников ${b.staff}</small></div><div class="r"><b>${uah(b.value_uah)}</b><small>выручка ${uah(b.revenue_last_uah)} · прибыль ${uah(b.profit_last_uah)}</small></div></button>`).join('') : ''}
      ${(d.stakes || []).length ? `<h3 style="margin-top:14px">Доли в чужих бизнесах</h3>` + d.stakes.map(s => `<button class="bx${s.open ? '' : ' closed'}" data-biz="${s.id}"><div><b>${esc(s.name)}</b><small>доля ${nd(s.pct, 1)}%${s.open ? '' : ' · закрыт'}</small></div><div class="r"><b>${uah(s.value_uah)}</b></div></button>`).join('') : ''}</section>

    <section class="dz-sec"><h3>Соцсеть <small>${nf(so.followers)} подписчиков · ${nf(so.following)} подписок · ${nf(so.likes)} лайков</small></h3>
      <div class="kpis"><div class="kpi"><b>${nf(so.posts)}</b><small>постов</small></div><div class="kpi"><b>${nf(so.messages_sent)}/${nf(so.messages_received)}</b><small>сообщений отправлено/получено</small></div><div class="kpi"><b>${nf(so.peak_followers)}</b><small>пик подписчиков</small></div><div class="kpi"><b class="${so.unread ? 'am' : ''}">${nf(so.unread)}</b><small>непрочитанных</small></div></div>
      ${(so.recent_posts || []).length ? so.recent_posts.map(p => `<div class="post"><p>${esc(p.text)}</p><small>${esc(p.date)} · ♥ ${p.likes} · 💬 ${p.comments}</small></div>`).join('') : '<div class="mut">Постов пока нет.</div>'}</section>

    <section class="dz-sec"><div class="dz-two"><div><h3>Характер <small>Big Five</small></h3>${TRAITS.map(([k, l]) => barRow(l, d.traits?.[k] ?? 0, 1, '#7aa7ff', v => nd(v, 2))).join('')}</div>
      <div><h3>Тело</h3>${BODY.map(([k, l, c]) => barRow(l, d.body?.[k] ?? 0, 100, c)).join('')}</div></div></section>

    <section class="dz-sec"><h3>Отношения <small>${rels.length} связей</small></h3><div class="rels">
      ${friends.length ? `<h6>Друзья</h6>` + friends.map(r => relBtn(r, 'fri')).join('') : ''}
      ${foes.length ? `<h6>Недруги</h6>` + foes.map(r => relBtn(r, 'foe')).join('') : ''}
      ${rest.length ? `<h6>Знакомые</h6>` + rest.map(r => relBtn(r, '')).join('') : ''}${rels.length ? '' : '<span class="mut">Связей пока нет.</span>'}</div></section>

    <section class="dz-sec"><h3>Право и гражданство</h3><div class="dz-two">
      <div class="dz-mini"><h5>Статус</h5><div class="kv"><span>Гражданство</span><b>${esc(COUNTRY_RU.get(lg.citizenship) || lg.citizenship_name || lg.citizenship || '—')}</b></div>
        <div class="kv"><span>ВНЖ</span><b>${lg.permit ? esc(permitText(lg.permit)) : 'нет'}</b></div>
        <div class="kv"><span>Визитёр до</span><b>${esc(lg.visitor_until || '—')}</b></div>
        <div class="kv"><span>Предложение работы</span><b>${lg.offer ? esc(plain(lg.offer)) : '—'}</b></div></div>
      <div class="dz-mini"><h5>Дела</h5><div class="kv"><span>Одобрено</span><b class="pos">${lg.cases_approved}</b></div><div class="kv"><span>Отказано</span><b class="${lg.cases_refused ? 'neg' : ''}">${lg.cases_refused}</b></div><div class="kv"><span>Депортаций</span><b class="${lg.deportations ? 'neg' : ''}">${lg.deportations}</b></div><div class="kv"><span>Поездок / переездов</span><b>${d.mobility?.trips ?? 0} / ${d.mobility?.moves ?? 0}</b></div></div></div>
      ${(lg.visas || []).length ? `<div class="tags" style="margin-top:10px">${lg.visas.map(v => `<span>визa: ${esc(plain(v))}</span>`).join('')}</div>` : ''}
      ${(lg.open_cases || []).length ? `<div class="tags" style="margin-top:10px">${lg.open_cases.map(v => `<span class="warn">дело: ${esc(plain(v))}</span>`).join('')}</div>` : ''}</section>

    <section class="dz-sec"><h3>Языки</h3>${(d.languages || []).length ? (d.languages).map(l => barRow(esc(l.name || LANG_RU(l.code)), l.level, 1, '#8fe3ff', v => Math.round(v * 100) + '%')).join('') : '<span class="mut">нет данных</span>'}</section>

    <section class="dz-sec"><h3>Имущество</h3>${(d.possessions || []).length ? `<div class="tags">${d.possessions.map(p => `<span>${esc(p.category.replace(/_/g, ' '))}<small>${esc(TIER[p.tier] || p.tier)} · с ${esc(p.since)}</small></span>`).join('')}</div>` : '<span class="mut">ничего не куплено</span>'}</section>

    <section class="dz-sec"><h3>Знания <small>${(d.knowledge || []).length}</small></h3>${(d.knowledge || []).length ? d.knowledge.slice(0, 12).map(k => `<div class="know">${esc(k)}</div>`).join('') : '<span class="mut">нет</span>'}</section>

    <section class="dz-sec"><h3>Таймлайн жизни <small>${tl.length} записей</small></h3><ul class="tl">${tlShow.map(t => `<li><i>${esc(t.icon || '•')}</i><time>${esc(t.date)}</time><span>${esc(t.text)}</span></li>`).join('') || '<li><span class="mut">пока пусто</span></li>'}</ul>${tl.length > 18 ? `<button class="dz-more" data-act="tl">${D.more.tl ? 'свернуть' : `показать все · ${tl.length}`}</button>` : ''}</section>

    <section class="dz-sec"><h3>Дневник</h3><ul class="diary">${diary.length ? diary.map(t => `<li>${esc(t)}</li>`).join('') : '<li class="mut">пусто</li>'}</ul></section>
  </div>`;
  bindDossier();
}
function bindDossier() {
  el.dz.onclick = e => {
    const biz = e.target.closest('[data-biz]'); if (biz && opts.onOpenBusiness) { closeDossier(); opts.onOpenBusiness(Number(biz.dataset.biz)); return; }
    const b = e.target.closest('[data-act]'); if (!b) return;
    const a = b.dataset.act, id = ST.dz.id;
    if (a === 'close') closeDossier();
    else if (a === 'back') { const p = ST.dz.hist.pop(); if (p != null) openDossier(p, { back: true }); }
    else if (a === 'god') openGod({ id });
    else if (a === 'locate') { opts.onLocate?.(id); closeDossier(); }
    else if (a === 'feed') { closeDossier(); opts.social?.open('feed', id); }
    else if (a === 'chats') { closeDossier(); opts.social?.open('chats', id); }
    else if (a === 'tl') { ST.dz.more.tl = !ST.dz.more.tl; renderDossier(); }
  };
}

/* ------------------------------------------------------------------ Режим Бога */
const opt = (v, l, sel) => `<option value="${esc(v)}"${sel ? ' selected' : ''}>${esc(l)}</option>`;
export async function openGod(o = {}) {
  const G = ST.god;
  const one = o.id ?? ST.dz.id;
  G.one = one ?? null; G.mode = one != null ? 'one' : (G.sel.size ? 'sel' : 'sel'); if (o.all) G.mode = 'all';
  if (one != null) G.sel = new Set([one]);
  G.open = true; G.q = ''; renderGod();
  el.gdBack.classList.add('open');
  try { const w = await api('/api/world'); G.residents = (w.residents || []).map(r => ({ id: r.id, name: r.name, city: r.city, alive: r.alive !== false, nw: r.net_worth_uah })); } catch { /* список останется пустым */ }
  if (G.open) { renderGod(true); }
  opts.godBtn?.setAttribute('aria-pressed', 'true');
}
export function closeGod() { ST.god.open = false; el.gdBack.classList.remove('open'); opts.godBtn?.setAttribute('aria-pressed', 'false'); }
const fr = inner => `<div class="fr">${inner}</div>`;
const range = (key, min, max, step, val) => `<input type="range" min="${min}" max="${max}" step="${step}" value="${val}" data-rg="${key}"><output data-out="${key}">${max <= 1 ? nd(val, 2) : Math.round(val)}</output>`;
function opsHtml(cur) {
  const D = cur;
  const mrow = (kind, k, l, min, max, step, val) => fr(`<label><input type="checkbox" data-ck="${kind}:${k}">${l}</label>${range(kind + ':' + k, min, max, step, val)}`);
  const sel = (cls, items, dflt) => items.map(([v, l]) => opt(v, l, v === dflt)).join('');
  return `
  <section class="op off" data-op="money"><div class="op-h"><input type="checkbox" class="en"><span>Деньги</span><small>set_cash / add_cash</small></div><div class="op-b">
    ${fr(`<select data-f="mode"><option value="add">Добавить / снять</option><option value="set">Установить сумму</option></select><input type="number" data-f="uah" value="1000000" step="1000"><span class="mut">грн</span>`)}
    <div class="pre"><button data-pre="add:10000">+10 тыс</button><button data-pre="add:1000000">+1 млн</button><button data-pre="add:10000000">+10 млн</button><button class="neg" data-pre="add:-10000">−10 тыс</button><button class="neg" data-pre="add:-1000000">−1 млн</button><button class="neg" data-pre="set:0">−всё (обнулить)</button></div></div></section>
  <section class="op off" data-op="stats" data-multi><div class="op-h"><span>Показатели тела и навык</span><small>set_stat · 0–100</small></div><div class="op-b">
    ${STATS.map(([k, l]) => mrow('stat', k, l, 0, 100, 1, D ? (k === 'skill' ? D.skill : D.body?.[k]) ?? 50 : 50)).join('')}</div></section>
  <section class="op off" data-op="traits" data-multi><div class="op-h"><span>Черты характера</span><small>set_trait · 0–1</small></div><div class="op-b">
    ${TRAITS.map(([k, l]) => mrow('trait', k, l, 0, 1, 0.01, D ? D.traits?.[k] ?? 0.5 : 0.5)).join('')}</div></section>
  <section class="op off" data-op="job"><div class="op-h"><input type="checkbox" class="en"><span>Работа</span><small>set_job</small></div><div class="op-b">
    ${fr(`<label>Профессия</label><input type="text" data-f="prof" placeholder="например: software_developer" value="${esc(D?.work?.profession || '')}">`)}
    ${fr(`<label>Зарплата</label><input type="number" data-f="wage" value="${Math.round(D?.work?.wage_uah || 30000)}" step="1000"><span class="mut">грн/мес</span><label><input type="checkbox" data-f="nojob">уволить (без работы)</label>`)}</div></section>
  <section class="op off" data-op="move"><div class="op-h"><input type="checkbox" class="en"><span>Переезд</span><small>move_city</small></div><div class="op-b">
    ${fr(`<label>Город</label><select data-f="city">${sel('', CITIES.map(c => [c[0], `${c[1]} · ${COUNTRY_RU.get(c[2])}`]), 'berlin')}</select><select data-f="district">${sel('', DISTRICTS, 'pecherskyi')}</select>`)}</div></section>
  <section class="op off" data-op="citizen"><div class="op-h"><input type="checkbox" class="en"><span>Гражданство</span><small>set_citizenship</small></div><div class="op-b">
    ${fr(`<label>Страна</label><select data-f="country">${sel('', COUNTRIES, D?.legal?.citizenship || 'DE')}</select>`)}</div></section>
  <section class="op off" data-op="permit"><div class="op-h"><input type="checkbox" class="en"><span>Вид на жительство</span><small>grant_permit / clear_permit</small></div><div class="op-b">
    ${fr(`<select data-f="pmode"><option value="grant">Выдать ВНЖ</option><option value="clear">Отозвать ВНЖ</option></select><select data-f="country">${sel('', COUNTRIES, 'DE')}</select>`)}
    ${fr(`<label>Срок, лет</label><input type="number" data-f="years" value="5" min="1" max="50"><label><input type="checkbox" data-f="work" checked>разрешена работа</label>`)}</div></section>
  <section class="op off" data-op="relation"><div class="op-h"><input type="checkbox" class="en"><span>Отношения</span><small>set_relation</small></div><div class="op-b">
    ${fr(`<label>С кем</label><select data-f="with"><option value="">— выберите —</option>${ST.god.residents.filter(r => r.id !== D?.id).map(r => opt(r.id, r.name)).join('')}</select>`)}
    ${fr(`<label>Близость</label>${range('rel', -1, 1, 0.01, 0.5)}`)}</div></section>
  <section class="op off" data-op="item"><div class="op-h"><input type="checkbox" class="en"><span>Подарить вещь</span><small>give_item</small></div><div class="op-b">
    ${fr(`<label>Категория</label><input type="text" data-f="cat" placeholder="smartphone, laptop, car…" value="smartphone"><select data-f="tier"><option value="budget">эконом</option><option value="standard" selected>стандарт</option><option value="premium">премиум</option></select>`)}</div></section>
  <section class="op off" data-op="misc"><div class="op-h"><span>Прочее</span><small>подписчики · язык · возраст · жильё · имя</small></div><div class="op-b">
    ${fr(`<label><input type="checkbox" data-ck="followers">Подписчики</label><input type="number" data-f="followers" value="10000" min="0" step="100">`)}
    ${fr(`<label><input type="checkbox" data-ck="lang">Язык</label><select data-f="lang">${sel('', LANGS, 'en')}</select>${range('lang', 0, 1, 0.01, 0.8)}`)}
    ${fr(`<label><input type="checkbox" data-ck="age">Возраст</label><input type="number" data-f="age" value="${D?.age ?? 30}" min="0" max="120"><span class="mut">лет</span>`)}
    ${fr(`<label><input type="checkbox" data-ck="home">Жильё</label><select data-f="home"><option value="true">есть своё</option><option value="false">нет своего</option></select>`)}
    ${fr(`<label><input type="checkbox" data-ck="rename">Переименовать</label><input type="text" data-f="rename" value="${esc(D?.name || '')}" placeholder="новое имя">`)}</div></section>
  <section class="op off" data-op="life"><div class="op-h"><input type="checkbox" class="en"><span>Жизнь и смерть</span><small>kill / revive</small></div><div class="op-b">
    ${fr(`<select data-f="life"><option value="kill">Убить</option><option value="revive">Воскресить</option></select><span class="mut">потребуется подтверждение</span>`)}</div></section>
  <section class="op off" data-op="whisper"><div class="op-h"><input type="checkbox" class="en"><span>Внутренний голос</span><small>whisper</small></div><div class="op-b">
    ${fr(`<textarea data-f="whisper" placeholder="Сообщение, которое человек услышит в голове. Он отреагирует на ближайшей мысли."></textarea>`)}</div></section>`;
}
function renderGod(keepState) {
  const G = ST.god;
  let snapshot = null;
  if (keepState && $('.gd-ops', el.gd)) snapshot = captureOps();
  const cur = G.one != null && ST.dz.data && ST.dz.data.id === G.one ? ST.dz.data : null;
  const aliveN = G.residents.filter(r => r.alive).length;
  const q = G.q.trim().toLowerCase();
  const list = G.residents.filter(r => !q || r.name.toLowerCase().includes(q) || String(r.id) === q);
  const oneName = G.one != null ? (G.residents.find(r => r.id === G.one)?.name || ST.dz.data?.name || '№' + G.one) : null;
  el.gd.innerHTML = `
  <div class="gd-head"><h2><span>⚡</span> Режим Бога</h2><button class="st-x" data-gact="close" style="margin-left:auto" aria-label="Закрыть">✕</button></div>
  <div class="gd-warn"><span>⚠</span><div><b>Действия Бога записываются в историю мира</b> как события и воспроизводятся при реплее. Это не «отмена» и не черновик: вмешательство станет частью биографии. Хронику можно будет пересчитать только с этим вмешательством.</div></div>
  <div class="gd-main">
    <div class="gd-tg"><h3>Кого затронуть</h3>
      <div class="gd-mode">
        <label class="${G.one == null ? 'dis' : ''}"><input type="radio" name="gm" value="one" ${G.one == null ? 'disabled' : ''} ${G.mode === 'one' ? 'checked' : ''}>${G.one == null ? 'Текущий человек (откройте досье)' : `Этот человек: <b>${esc(oneName)}</b>`}</label>
        <label><input type="radio" name="gm" value="sel" ${G.mode === 'sel' ? 'checked' : ''}>Выбранные жители</label>
        <label><input type="radio" name="gm" value="all" ${G.mode === 'all' ? 'checked' : ''}>Все жители${aliveN ? ` · ${aliveN}` : ''}</label></div>
      ${G.mode === 'sel' ? `<input class="gd-search" id="gd-q" placeholder="Поиск по имени…" value="${esc(G.q)}"><div class="gd-tl"><button data-gact="selall">выбрать видимых</button><button data-gact="selnone">снять всех</button></div>
        <div class="gd-list st-scroll">${list.map(r => `<label><input type="checkbox" data-sel="${r.id}" ${G.sel.has(r.id) ? 'checked' : ''}>${esc(r.name)}${r.alive ? '' : ' †'}<small>${esc(cityName(r.city))} · ${nf((r.nw || 0) / 1000)}k</small></label>`).join('') || '<div class="mut" style="padding:10px">никого не найдено</div>'}</div>` : ''}
      <div class="gd-cnt" id="gd-cnt"></div></div>
    <div class="gd-ops st-scroll"><h3>Что сделать</h3>${opsHtml(cur)}</div>
  </div>
  <div class="gd-foot"><div class="note"><input type="text" id="gd-note" placeholder="Заметка к вмешательству (необязательно) — попадёт в историю" maxlength="300"></div><button class="gd-cancel" data-gact="close">Отмена</button><button class="gd-go" id="gd-go" data-gact="apply">Применить</button></div>`;
  if (snapshot) restoreOps(snapshot);
  bindGod(); updateGodState();
}
function captureOps() {
  const o = { ops: {}, note: $('#gd-note', el.gd)?.value || '' };
  $$('.op', el.gd).forEach(s => {
    o.ops[s.dataset.op] = { on: s.classList.contains('on'), f: Object.fromEntries($$('[data-f],[data-rg],[data-ck],.en', s).map(x => [x.dataset.f ? 'f:' + x.dataset.f : x.dataset.rg ? 'r:' + x.dataset.rg : x.dataset.ck ? 'c:' + x.dataset.ck : 'en', x.type === 'checkbox' ? x.checked : x.value])) };
  });
  return o;
}
function restoreOps(o) {
  if ($('#gd-note', el.gd)) $('#gd-note', el.gd).value = o.note || '';
  $$('.op', el.gd).forEach(s => {
    const v = o.ops[s.dataset.op]; if (!v) return;
    s.classList.toggle('on', v.on); s.classList.toggle('off', !v.on);
    $$('[data-f],[data-rg],[data-ck],.en', s).forEach(x => {
      const k = x.dataset.f ? 'f:' + x.dataset.f : x.dataset.rg ? 'r:' + x.dataset.rg : x.dataset.ck ? 'c:' + x.dataset.ck : 'en';
      if (!(k in v.f)) return;
      if (x.type === 'checkbox') x.checked = v.f[k]; else { if (x.tagName === 'SELECT' && ![...x.options].some(op => op.value === v.f[k])) return; x.value = v.f[k]; }
      if (x.dataset.rg) { const out = $(`[data-out="${x.dataset.rg}"]`, s); if (out) out.value = out.textContent = Number(x.max) <= 1 ? nd(x.value, 2) : Math.round(x.value); }
    });
  });
}
function targetCount() { const G = ST.god; return G.mode === 'all' ? G.residents.length : G.mode === 'one' ? (G.one != null ? 1 : 0) : G.sel.size; }
function updateGodState() {
  const G = ST.god, n = targetCount();
  const cnt = $('#gd-cnt', el.gd); if (cnt) cnt.innerHTML = G.mode === 'all' ? `Будут затронуты <b>все ${n}</b> жителей` : `Выбрано: <b>${n}</b>`;
  $$('.op', el.gd).forEach(s => { if (s.hasAttribute('data-multi')) { const any = $$('[data-ck]', s).some(c => c.checked); s.classList.toggle('on', any); s.classList.toggle('off', !any); } else if (s.dataset.op === 'misc') { const any = $$('[data-ck]', s).some(c => c.checked); s.classList.toggle('on', any); s.classList.toggle('off', !any); } });
  let ops = 0; try { ops = collectOps(true).length; } catch { ops = 0; }
  const go = $('#gd-go', el.gd); go.disabled = !n || !ops; go.textContent = ops ? `Применить · ${ops} ${ops === 1 ? 'операция' : ops < 5 ? 'операции' : 'операций'}` : 'Применить';
}
function bindGod() {
  const G = ST.god;
  el.gd.onclick = e => {
    const pre = e.target.closest('[data-pre]');
    if (pre) { const s = pre.closest('.op'), [m, v] = pre.dataset.pre.split(':'); $('[data-f=mode]', s).value = m; $('[data-f=uah]', s).value = v; setOn(s, true); updateGodState(); return; }
    const hd = e.target.closest('.op > .op-h');
    if (hd && !e.target.matches('input') && !hd.parentElement.hasAttribute('data-multi') && hd.querySelector('.en')) { const en = hd.querySelector('.en'); en.checked = !en.checked; setOn(hd.parentElement, en.checked); updateGodState(); return; }
    const a = e.target.closest('[data-gact]'); if (!a) return;
    const act = a.dataset.gact;
    if (act === 'close') closeGod();
    else if (act === 'apply') applyGod();
    else if (act === 'selall') { const q = G.q.trim().toLowerCase(); G.residents.filter(r => !q || r.name.toLowerCase().includes(q)).forEach(r => G.sel.add(r.id)); renderGod(true); }
    else if (act === 'selnone') { G.sel.clear(); renderGod(true); }
  };
  el.gd.onchange = e => {
    const t = e.target;
    if (t.name === 'gm') { G.mode = t.value; renderGod(true); return; }
    if (t.dataset.sel) { const id = Number(t.dataset.sel); t.checked ? G.sel.add(id) : G.sel.delete(id); updateGodState(); return; }
    const s = t.closest('.op'); if (!s) return;
    if (t.classList.contains('en')) { setOn(s, t.checked); }
    else if (t.dataset.ck) { /* multi */ }
    else if (!s.hasAttribute('data-multi') && s.dataset.op !== 'misc' && s.querySelector('.en')) setOn(s, true);
    if (t.dataset.f === 'city') syncDistrict(s);
    updateGodState();
  };
  el.gd.oninput = e => {
    const t = e.target;
    if (t.id === 'gd-q') { G.q = t.value; const pos = t.selectionStart; renderGod(true); const n = $('#gd-q', el.gd); n.focus(); n.setSelectionRange(pos, pos); return; }
    if (t.dataset.rg) {
      const out = $(`[data-out="${t.dataset.rg}"]`, el.gd); if (out) out.textContent = Number(t.max) <= 1 ? nd(t.value, 2) : Math.round(t.value);
      const s = t.closest('.op');
      if (s.hasAttribute('data-multi')) { const c = $(`[data-ck="${t.dataset.rg}"]`, s); if (c && !c.checked) c.checked = true; }
      else if (s.dataset.op === 'misc') { const c = $(`[data-ck="${t.dataset.rg}"]`, s); if (c) c.checked = true; }
      else setOn(s, true);
    } else if (t.dataset.f) {
      const s = t.closest('.op');
      if (s.dataset.op === 'misc') { const c = $(`[data-ck="${t.dataset.f}"]`, s); if (c) c.checked = true; } else if (s.querySelector('.en')) setOn(s, true);
    }
    updateGodState();
  };
  syncDistrict($('.op[data-op=move]', el.gd));
}
function setOn(s, on) { s.classList.toggle('on', on); s.classList.toggle('off', !on); const en = $('.en', s); if (en) en.checked = on; }
function syncDistrict(s) {
  const city = $('[data-f=city]', s), dist = $('[data-f=district]', s); if (!city || !dist) return;
  const kyiv = city.value === 'kyiv'; dist.style.display = kyiv ? '' : 'none';
}
function collectOps(soft) {
  const ops = [], root = el.gd, on = k => $(`.op[data-op=${k}]`, root)?.classList.contains('on');
  const S = k => $(`.op[data-op=${k}]`, root);
  const need = (cond, msg) => { if (!cond) { if (soft) throw new Error(msg); throw new Error(msg); } };
  if (on('money')) { const s = S('money'), v = Number($('[data-f=uah]', s).value); need(isFinite(v), 'Деньги: введите сумму'); ops.push($('[data-f=mode]', s).value === 'set' ? { op: 'set_cash', uah: v } : { op: 'add_cash', uah: v }); }
  const sS = S('stats'); $$('[data-ck^="stat:"]', sS).forEach(c => { if (c.checked) ops.push({ op: 'set_stat', stat: c.dataset.ck.slice(5), value: Number($(`[data-rg="${c.dataset.ck}"]`, sS).value) }); });
  const tS = S('traits'); $$('[data-ck^="trait:"]', tS).forEach(c => { if (c.checked) ops.push({ op: 'set_trait', name: c.dataset.ck.slice(6), value: Number($(`[data-rg="${c.dataset.ck}"]`, tS).value) }); });
  if (on('job')) { const s = S('job'), nojob = $('[data-f=nojob]', s).checked, p = $('[data-f=prof]', s).value.trim(); need(nojob || p, 'Работа: укажите профессию или «уволить»'); ops.push({ op: 'set_job', profession: nojob ? null : p, wage_uah: nojob ? 0 : Number($('[data-f=wage]', s).value) || 0 }); }
  if (on('move')) { const s = S('move'), c = $('[data-f=city]', s).value; ops.push({ op: 'move_city', city: c, district: c === 'kyiv' ? $('[data-f=district]', s).value : c }); }
  if (on('citizen')) ops.push({ op: 'set_citizenship', country: $('[data-f=country]', S('citizen')).value });
  if (on('permit')) { const s = S('permit'); if ($('[data-f=pmode]', s).value === 'clear') ops.push({ op: 'clear_permit' }); else ops.push({ op: 'grant_permit', country: $('[data-f=country]', s).value, years: Math.max(1, Number($('[data-f=years]', s).value) || 1), allows_work: $('[data-f=work]', s).checked }); }
  if (on('relation')) { const s = S('relation'), w = $('[data-f=with]', s).value; need(w !== '', 'Отношения: выберите, с кем'); ops.push({ op: 'set_relation', with: Number(w), value: Number($('[data-rg=rel]', s).value) }); }
  if (on('item')) { const s = S('item'), c = $('[data-f=cat]', s).value.trim(); need(c, 'Вещь: укажите категорию'); ops.push({ op: 'give_item', category: c, tier: $('[data-f=tier]', s).value }); }
  const m = S('misc'), ck = k => $(`[data-ck=${k}]`, m)?.checked;
  if (ck('followers')) ops.push({ op: 'set_followers', n: Math.max(0, Math.round(Number($('[data-f=followers]', m).value) || 0)) });
  if (ck('lang')) ops.push({ op: 'set_language', lang: $('[data-f=lang]', m).value, value: Number($('[data-rg=lang]', m).value) });
  if (ck('age')) ops.push({ op: 'set_age', years: Math.max(0, Math.round(Number($('[data-f=age]', m).value) || 0)) });
  if (ck('home')) ops.push({ op: 'set_owns_home', value: $('[data-f=home]', m).value === 'true' });
  if (ck('rename')) { const n = $('[data-f=rename]', m).value.trim(); need(n, 'Имя не может быть пустым'); ops.push({ op: 'rename', name: n }); }
  if (on('life')) ops.push({ op: $('[data-f=life]', S('life')).value });
  if (on('whisper')) { const t = $('[data-f=whisper]', S('whisper')).value.trim(); need(t, 'Внутренний голос: введите текст'); ops.push({ op: 'whisper', text: t }); }
  return ops;
}
async function applyGod() {
  const G = ST.god; let ops;
  try { ops = collectOps(); } catch (e) { toast(e.message, true); return; }
  if (!ops.length) { toast('Выберите хотя бы одну операцию', true); return; }
  const n = targetCount(); if (!n) { toast('Не выбрано ни одного жителя', true); return; }
  const targets = G.mode === 'all' ? 'all' : G.mode === 'one' ? [G.one] : [...G.sel];
  const risky = [];
  if (G.mode === 'all') risky.push(`Операции будут применены ко <b>всем ${n}</b> жителям мира.`);
  if (ops.some(o => o.op === 'kill')) risky.push('Среди операций — <b>убийство</b>.');
  if (ops.some(o => o.op === 'revive')) risky.push('Среди операций — <b>воскрешение</b>.');
  if (ops.some(o => o.op === 'set_cash' && o.uah === 0)) risky.push('Наличные будут <b>обнулены</b>.');
  if (risky.length && !(await confirmDlg('Подтвердите вмешательство', risky.map(r => `<p>${r}</p>`).join('') + '<p class="mut">Это будет записано в историю мира и повторится при реплее.</p>'))) return;
  const body = { targets, ops }; const note = $('#gd-note', el.gd)?.value.trim(); if (note) body.note = note;
  const go = $('#gd-go', el.gd); go.disabled = true; go.textContent = 'Применяю…';
  try {
    const r = await api('/api/god', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
    toast(`Готово: затронуто ${r.touched} ${r.touched === 1 ? 'житель' : 'жителей'} · ${ops.length} опер. · ${r.date || ''}`);
    closeGod(); refreshOpen(true); opts.onChange?.();
  } catch (e) {
    toast(e.status === 409 ? 'Идёт расчёт мира — подождите и повторите' : `Ошибка: ${e.message}`, true);
    go.disabled = false; updateGodState();
  }
}
/* ------------------------------------------------------------------ confirm / toast / refresh */
let cfResolve = null;
function confirmDlg(title, html) {
  return new Promise(res => {
    cfResolve = res;
    el.cf.innerHTML = `<h3>${esc(title)}</h3>${html}<div class="btns"><button class="gd-cancel" data-c="0">Отмена</button><button class="gd-go" data-c="1">Подтверждаю</button></div>`;
    el.cfBack.classList.add('open');
    el.cf.onclick = e => { const b = e.target.closest('[data-c]'); if (b) closeConfirm(b.dataset.c === '1'); };
    $('[data-c="0"]', el.cf).focus();
  });
}
function closeConfirm(v) { el.cfBack.classList.remove('open'); const r = cfResolve; cfResolve = null; r?.(v); }
function toast(msg, err) {
  const t = document.createElement('div'); t.className = 'toast' + (err ? ' err' : ''); t.textContent = msg; el.toasts.appendChild(t);
  setTimeout(() => { t.style.transition = 'opacity .4s'; t.style.opacity = '0'; setTimeout(() => t.remove(), 450); }, err ? 5200 : 3600);
}
export function refreshOpen(now) {
  const run = () => {
    if (el.dz.classList.contains('open') && ST.dz.id != null) loadDossier(true);
    if (ST.open) { if (ST.view === 'rank') loadRank(); else loadStats(); }
    if (ST.rank && !ST.open) ST.rank = null; // устареет — перезагрузим при открытии
    if (ST.stats && !ST.open) ST.stats = null;
  };
  clearTimeout(refreshOpen.t);
  if (now) run(); else refreshOpen.t = setTimeout(run, 900);
}

/* ------------------------------------------------------------------ init */
export function init(o = {}) {
  Object.assign(opts, o);
  build();
  if (opts.rankBtn) { opts.rankBtn.onclick = togglePanel; opts.rankBtn.setAttribute('aria-pressed', 'false'); }
  if (opts.godBtn) { opts.godBtn.onclick = () => (ST.god.open ? closeGod() : openGod({})); opts.godBtn.setAttribute('aria-pressed', 'false'); }
}
export const Stats = { init, openPanel, closePanel, openDossier, closeDossier, openGod, closeGod, refresh: refreshOpen, state: ST };
export default Stats;
