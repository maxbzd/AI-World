// Каркас: боковая панель, верхняя панель (дата, поиск, время, соединение, «Режим Бога»).
import { esc, ruDate, nf, count, ls, plural } from '../core/util.js';
import { bus, R, state, watch } from '../core/store.js';
import { route, href } from '../core/router.js';
import { icon } from './icons.js';
import { openMenu } from './menu.js';
import { runWorld, setAuto, setSpeed, auto, SPEEDS } from '../core/live.js';
import { openPalette } from './palette.js';
import { openGod } from './god.js';

import { message,worldDate,hasMessage } from '../language/locale.js';
export const chromeLanguage=()=>route.page==='people' && ls.get('peopleLanguage','off')==='uk'?'uk':'ru';
export const navLabel=id=>{
  const native=NAV.find(n=>n.id===id)?.label??id;
  const key='nav'+id[0].toUpperCase()+id.slice(1);
  // Future experiment routes are allowed to keep their own label while awaiting a translation.
  return chromeLanguage()==='uk'&&hasMessage(key)?message('uk',key):native;
};
export const NAV = [
  { group: 'Главное', groupKey:'navMain' },
  { id: 'overview', label: 'Сцена', icon: 'overview' },
  { id: 'planet', label: 'Планета', icon: 'world' },
  { id: 'world', label: 'Город 3D', icon: 'pin' },
  { group: 'Данные', groupKey:'navData' },
  { id: 'people', label: 'Жители', icon: 'people', badge: () => R.world.value ? R.world.value.residents.filter(r => r.alive !== false).length : null },
  { id: 'rankings', label: 'Рейтинги', icon: 'rankings' },
  { id: 'business', label: 'Бизнес', icon: 'business', badge: () => R.world.value ? R.world.value.businesses.filter(b => b.open).length : null },
  { id: 'exchange', label: 'Биржа', icon: 'exchange' },
  { group: 'Лента', groupKey:'navFeed' },
  { id: 'news', label: 'Новости', icon: 'news', badge: () => newsBadge() },
  { id: 'social', label: 'Соцсеть', icon: 'social' },
  { id: 'chats', label: 'Переписки', icon: 'chats' },
  { id: 'stats', label: 'Статистика', icon: 'stats' },
  { spacer: true },
  { id: 'gamemenu', label: 'Меню игры', icon: 'menu', url: '/menu/', local: true },
  { id: 'settings', label: 'Настройки', icon: 'settings' },
];
export const PAGE_TITLES = Object.fromEntries(NAV.filter(n => n.id).map(n => [n.id, n.label]));

/* число свежих важных новостей с момента последнего захода на страницу */
function newsBadge() {
  const n = R.news.value; if (!n) return null;
  const seen = ls.get('newsSeen', '');
  const c = n.items.filter(i => i.importance >= 2 && i.date > seen).length;
  return c || null;
}
export function markNewsSeen() { const n = R.news.value; if (n?.date) { ls.set('newsSeen', n.date); renderNav(); } }

let navEl, topEl;
export function renderNav() {
  if (!navEl) return;
  navEl.innerHTML = NAV.map(n => {
    if (n.group) return `<div class="nav-group">${esc(n.groupKey&&hasMessage(n.groupKey)?message(chromeLanguage(),n.groupKey):n.group)}</div>`;
    if (n.spacer) return '<div class="grow"></div>';
    const b = n.badge?.();
    return `<a href="${n.url || href(n.id)}" data-nav="${n.id}" class="${route.page === n.id ? 'on' : ''}" data-tip="${esc(navLabel(n.id))}" aria-label="${esc(navLabel(n.id))}"${route.page === n.id ? ' aria-current="page"' : ''}>${icon(n.icon)}<span class="nl">${esc(navLabel(n.id))}</span>${b ? `<span class="badge">${nf(b)}</span>` : ''}</a>`;
  }).join('');
}

export function mountShell() {
  const sb = document.getElementById('sidebar');
  sb.innerHTML = `
    <div class="brand"><div class="brand-mark">${icon('logo')}</div><div class="brand-name">AI World<small>жизнь в городах</small></div></div>
    <nav class="nav" id="nav" aria-label="Разделы"></nav>
    <div class="sb-foot"><button class="btn ghost icon" id="sb-toggle" data-tip="Свернуть панель  [" aria-label="Свернуть панель">${icon('sidebar')}</button><span class="ver" id="sb-ver"></span></div>`;
  navEl = sb.querySelector('#nav');
  sb.querySelector('#sb-toggle').onclick = toggleSidebar;

  topEl = document.getElementById('topbar');
  topEl.innerHTML = `
    <div class="tb-date"><div class="d" id="tb-date">—</div><div class="s" id="tb-sub"><span class="skel" style="width:140px;height:10px"></span></div></div>
    <button class="tb-search" id="tb-search" aria-label="Поиск и команды">${icon('search')}<span>Поиск людей, компаний, действий…</span><span class="kbd">Ctrl K</span></button>
    <div class="tb-spacer"></div>
    <div class="timebox" id="timebox" role="group" aria-label="Время мира">
      <span class="run-state" id="run-state"><i class="spinner"></i><span id="rs-text">расчёт…</span></span>
      <button class="btn t" data-run="day" data-tip="Прокрутить мир на 1 день  <b>Alt 1</b>">+1 день</button>
      <button class="btn t" data-run="week" data-tip="Прокрутить мир на неделю  <b>Alt 2</b>">+1 неделя</button>
      <button class="btn t" data-run="month" data-tip="Прокрутить мир на месяц  <b>Alt 3</b>">+1 месяц</button>
      <span class="vsep"></span>
      <button class="btn auto" id="auto" data-tip="Автопрокрутка: сразу запускает следующий шаг  <b>Alt A</b>">${icon('play')}<span>Авто</span></button>
      <button class="speed" id="speed" aria-haspopup="menu" data-tip="Скорость автопрокрутки"><span id="speed-l">1 день</span>${icon('chevD')}</button>
    </div>
    <span class="conn" id="conn" data-tip="Состояние соединения с сервером"><i></i><b>подключение…</b></span>
    <button class="btn god-btn danger" id="god" data-tip="Вмешательство в мир — записывается в историю  <b>Alt G</b>">${icon('bolt')}<span>Режим Бога</span></button>
    <div class="topbar-progress" id="tb-progress" hidden><div class="progress"><i></i></div></div>`;

  topEl.querySelector('#tb-search').onclick = () => openPalette();
  topEl.querySelector('#god').onclick = () => openGod({});
  topEl.querySelector('#timebox').addEventListener('click', e => {
    const b = e.target.closest('[data-run]'); if (b) runWorld(b.dataset.run);
  });
  topEl.querySelector('#auto').onclick = () => setAuto(!auto.on);
  topEl.querySelector('#speed').onclick = e => {
    const l=chromeLanguage();openMenu(e.currentTarget, [{ header: message(l,'step') }, ...SPEEDS.map(s => ({ id: s.id, label: l==='uk'?timeStep(l,s.run)+' · '+message(l,s.wait<500?'fast':'slow'):s.label, on: s.id === auto.speed }))], it => { setSpeed(it.id); ls.set('speed', it.id); });
  };
  const sp = ls.get('speed', null); if (sp && SPEEDS.some(s => s.id === sp)) setSpeed(sp);

  document.addEventListener('keydown', e => {
    if (e.altKey && !e.ctrlKey && !e.metaKey) {
      const k = e.key.toLowerCase();
      if (k === '1' || e.code === 'Digit1') { e.preventDefault(); runWorld('day'); }
      else if (k === '2' || e.code === 'Digit2') { e.preventDefault(); runWorld('week'); }
      else if (k === '3' || e.code === 'Digit3') { e.preventDefault(); runWorld('month'); }
      else if (e.code === 'KeyA') { e.preventDefault(); setAuto(!auto.on); }
      else if (e.code === 'KeyG') { e.preventDefault(); openGod({}); }
    }
  });

  renderNav(); renderTop(); renderTime(); renderConn();
  bus.on('route', () => {renderNav();renderTop();renderTime();});
  bus.on('people-language',()=>{renderNav();renderTop();renderTime();});
  watch([R.world, R.news], () => { renderNav(); renderTop(); });
  bus.on('conn', renderConn);
  bus.on('run', renderTime); bus.on('auto', renderTime);
  setInterval(() => { if (state.run.active) renderRunText(); }, 250);
}

export function toggleSidebar(force) {
  const c = typeof force === 'boolean' ? force : !document.body.classList.contains('sb-collapsed');
  document.body.classList.toggle('sb-collapsed', c); ls.set('sbCollapsed', c);
}

function renderTop() {
  const w = R.world.value;
  const d = document.getElementById('tb-date'), s = document.getElementById('tb-sub');
  if (!d) return;
  if (!w) { d.textContent = R.world.error ? 'нет данных' : '—'; return; }
  const lang=chromeLanguage();
  d.textContent=lang==='uk'?worldDate(lang,w.date):ruDate(w.date);
  const search=document.querySelector('#tb-search span:not(.kbd)');
  if(search)search.textContent=message(lang,'searchCommand');
  if(route.page==='people')document.title=navLabel('people')+' — AI World';
  const alive = w.residents.filter(r => r.alive !== false).length, dead = w.residents.length - alive;
  s.innerHTML = `<span><b class="pos">${nf(alive)}</b> ${plural(alive, 'живой', 'живых', 'живых')}</span><span class="dim">·</span><span><b class="${dead ? 'neg' : 'dim'}">${nf(dead)}</b> ${plural(dead, 'умерший', 'умерших', 'умерших')}</span>`;
  const v = document.getElementById('sb-ver'); if (v) v.textContent = w.digest ? `мир ${String(w.digest).slice(0, 6)}` : '';
}

function renderRunText() {
  const el = document.getElementById('rs-text'); if (!el) return;
  const sec = (Date.now() - state.run.startedAt) / 1000;
  el.textContent = `${state.run.label || 'расчёт'} · ${sec.toFixed(1).replace('.', ',')} с${state.run.events ? ' · ' + count(state.run.events, 'событие', 'события', 'событий') : ''}`;
}
const timeStep=(l,id)=>message(l,{day:'timeDay',week:'timeWeek',month:'timeMonth'}[id]);
function renderTime() {
  const tb = document.getElementById('timebox'); if (!tb) return;
  const busy = state.run.active;
  tb.classList.toggle('busy', busy);
  const l=chromeLanguage();
  tb.setAttribute('aria-label',message(l,'worldTime'));
  tb.querySelectorAll('[data-run]').forEach((b,i) => { b.disabled=busy;const step=timeStep(l,b.dataset.run);b.textContent='+'+step;b.dataset.tip=message(l,'advance',{step})+'  <b>Alt '+(i+1)+'</b>'; });
  const a = tb.querySelector('#auto');
  a.classList.toggle('on', auto.on);
  a.querySelector('span').textContent = message(l,auto.on?'pause':'autoPlay');
  a.querySelector('svg').outerHTML = icon(auto.on ? 'pause' : 'play');
  a.dataset.tip=message(l,'autoHint')+'  <b>Alt A</b>';
  a.setAttribute('aria-pressed', String(auto.on));
  const sp = SPEEDS.find(s => s.id === auto.speed) || SPEEDS[0];
  document.getElementById('speed-l').textContent = timeStep(l,sp.run) + (sp.wait < 500 ? ' ⏩' : '');
  document.getElementById('tb-progress').hidden = !busy;
  const speed=document.getElementById('speed');speed.setAttribute('aria-label',message(l,'step'));speed.dataset.tip=message(l,'step');
  if (busy) renderRunText();
  renderConn();
}
function renderConn() {
  const c = document.getElementById('conn'); if (!c) return;
  const busy = state.run.active;
  c.className = 'conn' + (state.conn === 'off' ? ' off' : busy ? ' busy' : '');
  c.querySelector('b').textContent = message(chromeLanguage(),state.conn==='off'?'noConnection':state.conn==='connecting'?'connecting':busy?'running':'online');
}
