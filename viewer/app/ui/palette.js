// Командная палитра (Ctrl+K): нечёткий поиск по людям, компаниям, страницам и действиям.
import { esc, fuzzyScore, ls, uahc, signed, nf, plural } from '../core/util.js';
import { view, checkView } from '../core/view.js';
import { R, bus } from '../core/store.js';
import { go, openResident, openCompany } from '../core/router.js';
import { cityName, profName, profOf, avatar } from '../core/dict.js';
import { icon } from './icons.js';
import { runWorld, setAuto, auto } from '../core/live.js';
import { openGod } from './god.js';
import { NAV, toggleSidebar } from './shell.js';
import { refreshAll } from '../core/store.js';
import { toast } from './toast.js';

// Названия и иконки берём из меню при открытии, а не из второго списка маршрутов.
const keywords = {
  overview: 'обзор главная дашборд', planet: 'карта глобус земля города',
  world: 'мир 3д модель города', people: 'люди население персонажи',
  rankings: 'топ богатые forbes', business: 'бизнесы компании предприятия',
  exchange: 'котировки акции индекс', news: 'лента события журнал',
  social: 'посты блогеры', chats: 'сообщения диалоги',
  stats: 'мир цифры', settings: 'сервер о программе интерфейс'
};

let el = null, state = null;

function actions() {
  return [
    { type: 'action', title: 'Режим Бога', sub: 'Вмешаться в мир: деньги, характер, работа, жизнь и смерть', icon: 'bolt', kw: 'бог god вмешательство', run: () => openGod({}) },
    { type: 'action', title: 'Прокрутить на 1 день', sub: 'Время мира +1 день', icon: 'clock', kw: 'время день дальше', run: () => runWorld('day') },
    { type: 'action', title: 'Прокрутить на неделю', sub: 'Время мира +7 дней', icon: 'clock', kw: 'время неделя дальше', run: () => runWorld('week') },
    { type: 'action', title: 'Прокрутить на месяц', sub: 'Время мира +1 месяц · обновит котировки', icon: 'clock', kw: 'время месяц дальше', run: () => runWorld('month') },
    { type: 'action', title: auto.on ? 'Остановить автопрокрутку' : 'Включить автопрокрутку', sub: 'Мир идёт сам, пока вы смотрите', icon: auto.on ? 'pause' : 'play', kw: 'авто play пауза', run: () => setAuto(!auto.on) },
    { type: 'action', title: 'Обновить данные', sub: 'Перечитать мир, новости, биржу и рейтинги', icon: 'refresh', kw: 'обновить reload refresh', run: () => { refreshAll(); toast.info('Обновляю данные…'); } },
    { type: 'action', title: 'Свернуть / развернуть боковую панель', sub: 'Больше места под данные', icon: 'sidebar', kw: 'панель меню sidebar', run: () => toggleSidebar() },
    { type: 'action', title: 'Старый просмотрщик', sub: 'Отладочный вид со сценой Three.js (classic.html)', icon: 'external', kw: 'classic старый отладочный', run: () => { location.href = 'classic.html'; } },
  ];
}

function build(q) {
  const out = [];
  const query = q.trim();
  const add = (list, limit) => { const sorted = list.sort((a, b) => b.score - a.score); out.push(...sorted.slice(0, limit)); };
  const recent = ls.get('recent', []);
  // страницы
  const pages = NAV.filter(entry => entry.id && !entry.url);
  add(pages.map(({id, label, icon}, i) => ({
    type: 'page', title: label, sub: 'Перейти на страницу', icon,
    score: query ? fuzzyScore(query, label + ' ' + (keywords[id] || '')) : 1 - i * 0.01,
    run: () => go(id)
  })).filter(x => x.score > 0), query ? 4 : pages.length);
  add(actions().map(a => ({ ...a, score: query ? fuzzyScore(query, a.title + ' ' + a.kw + ' ' + a.sub) : 0.5 })).filter(x => x.score > 0), query ? 4 : 5);
  const w = R.world.value;
  if (w) {
    let people = w.residents.map(r => ({ type: 'person', r, title: r.name, sub: `${profOf(r.profession, r.age)} · ${cityName(r.city)}${r.alive === false ? ' · умер' : ''}`, score: query ? fuzzyScore(query, `${r.name} ${profName(r.profession)} ${r.profession || ''} ${cityName(r.city)} ${r.id}`) : 0, run: () => openResident(r.id) }));
    if (!query) {
      const rec = recent.filter(x => x.t === 'r').map(x => people.find(p => p.r.id === x.id)).filter(Boolean).map(p => ({ ...p, score: 1, recent: true }));
      const top = [...people].sort((a, b) => (b.r.net_worth_uah || 0) - (a.r.net_worth_uah || 0)).slice(0, 5).map(p => ({ ...p, score: 0.5, sub: p.sub + ' · ' + uahc(p.r.net_worth_uah) }));
      out.push(...(rec.length ? rec.slice(0, 4) : top));
    } else add(people.filter(x => x.score > 0), 7);
  }
  const ex = R.exchange.value;
  if (ex) {
    const cs = ex.companies.map(c => ({ type: 'company', c, title: c.name, sub: `${c.ticker} · ${uahc(c.price, 2)} · ${signed(c.change_1m)}${c.status === 'delisted' ? ' · снята' : ''}`, score: query ? fuzzyScore(query, `${c.name} ${c.ticker}`) : 0, run: () => openCompany(c.id) }));
    if (query) add(cs.filter(x => x.score > 0), 5);
  }
  return out;
}

const TYPE_RU = { page: 'Страница', action: 'Действие', person: 'Человек', company: 'Компания' };

export async function openPalette(initial = '') {
  // The switch may have happened before a scheduled poll. Do not present
  // stale commands as the player invokes Refresh from an inactive tab.
  await checkView();
  if (el) { el.querySelector('input').focus(); return; }
  const previous = document.activeElement;
  el = document.createElement('div'); el.className = 'modal-back palette-back';
  const mounted = el, owner = view;
  const off = bus.on('world-reset', close);
  el.innerHTML = `<div class="modal palette" role="dialog" aria-label="Поиск и команды" aria-modal="true">
    <div class="pal-in">${icon('search')}<input id="pal-q" role="combobox" aria-expanded="true" aria-controls="pal-list" aria-autocomplete="list" autocomplete="off" spellcheck="false" placeholder="Что найти? Имя, профессия, компания, страница, действие…" aria-label="Поиск"><span class="kbd">Esc</span></div>
    <div class="pal-list" id="pal-list" role="listbox"></div>
    <div class="pal-foot"><span><span class="kbd">↑</span> <span class="kbd">↓</span> выбрать</span><span><span class="kbd">Enter</span> открыть</span><span><span class="kbd">Esc</span> закрыть</span><span class="grow"></span><span class="dim" id="pal-cnt"></span></div>
  </div>`;
  document.body.appendChild(el);
  const inp = el.querySelector('#pal-q'), list = el.querySelector('#pal-list');
  state = { idx: 0, items: [] };
  const render = () => {
    state.items = build(inp.value);
    state.idx = Math.min(state.idx, Math.max(0, state.items.length - 1));
    let last = '', h = '';
    state.items.forEach((it, i) => {
      const grp = it.type === 'page' ? 'Страницы' : it.type === 'action' ? 'Действия' : it.type === 'person' ? (it.recent ? 'Недавние' : inp.value.trim() ? 'Люди' : 'Самые богатые') : 'Компании';
      if (grp !== last) { h += `<div class="pal-h">${grp}</div>`; last = grp; }
      const lead = it.type === 'person' ? avatar(it.r.name, 28, it.r.alive !== false) : it.type === 'company' ? `<span class="ticker">${esc(it.c.ticker)}</span>` : `<span class="pal-ico">${icon(it.icon)}</span>`;
      h += `<button class="pal-it${i === state.idx ? ' on' : ''}" role="option" id="pal-item-${i}" aria-selected="${i===state.idx}" tabindex="-1" data-i="${i}">${lead}<span class="pal-t"><b>${esc(it.title)}</b><small>${esc(it.sub)}</small></span><span class="pal-type">${TYPE_RU[it.type]}</span></button>`;
    });
    list.innerHTML = h || `<div class="empty" style="padding:32px"><h4>Ничего не найдено</h4><p>Попробуйте другое слово: имя, профессию, название компании или тикер.</p></div>`;
    el.querySelector('#pal-cnt').textContent = state.items.length ? `${nf(state.items.length)} ${plural(state.items.length, 'результат', 'результата', 'результатов')}` : '';
    if (state.items.length) inp.setAttribute('aria-activedescendant', 'pal-item-'+state.idx);
    else inp.removeAttribute('aria-activedescendant');
    list.querySelector('.pal-it.on')?.scrollIntoView({ block: 'nearest' });
  };
  const choose = i => {
    if (mounted !== el || view !== owner) return;
    const it = state.items[i]; if (!it) return;
    close();
    if (it.type === 'person') { const rec = ls.get('recent', []).filter(x => !(x.t === 'r' && x.id === it.r.id)); rec.unshift({ t: 'r', id: it.r.id }); ls.set('recent', rec.slice(0, 8)); }
    setTimeout(() => { if (view === owner) it.run(); }, 0);
  };
  function close() {
    off();
    el?.remove(); el = null; document.removeEventListener('keydown', key, true);
    if (previous?.isConnected) previous.focus({preventScroll:true});
  }
  function key(e) {
    if (e.isComposing) return;
    if (e.key === 'Tab') { e.preventDefault(); inp.focus(); return; }
    if (e.altKey) { e.stopPropagation(); return; }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); state.idx = (state.idx + 1) % Math.max(1, state.items.length); render(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); state.idx = (state.idx - 1 + state.items.length) % Math.max(1, state.items.length); render(); }
    else if (e.key === 'Enter') { e.preventDefault(); choose(state.idx); }
  }
  document.addEventListener('keydown', key, true);
  el.addEventListener('mousedown', e => { if (e.target === el) close(); });
  list.addEventListener('click', e => { const b = e.target.closest('[data-i]'); if (b) choose(Number(b.dataset.i)); });
  list.addEventListener('mousemove', e => { const b = e.target.closest('[data-i]'); if (b && Number(b.dataset.i) !== state.idx) { state.idx = Number(b.dataset.i); list.querySelectorAll('.pal-it').forEach((n, i) => {
    n.classList.toggle('on', i === state.idx);
    n.setAttribute('aria-selected', String(i === state.idx));
  }); inp.setAttribute('aria-activedescendant', 'pal-item-'+state.idx); } });
  inp.addEventListener('input', () => { state.idx = 0; render(); });
  inp.value = initial; render(); inp.focus();
  R.exchange.ensure().then(() => { if (el===mounted) render(); });
}

export function initPaletteHotkeys() {
  document.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && (e.code === 'KeyK' || e.key.toLowerCase() === 'k')) { e.preventDefault(); openPalette(); }
    else if (e.key === '/' && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName) && !document.activeElement?.isContentEditable) {
      const local = document.querySelector('[data-local-search]');
      if (local) { e.preventDefault(); local.focus(); } else { e.preventDefault(); openPalette(); }
    } else if (e.key === '[' && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName)) toggleSidebar();
  });
}
