// AI World — единый интерфейс. Точка входа: каркас, маршрутизация, ящики, глобальные горячие клавиши.
import { $, ls } from './core/util.js';
import { bus, R, state } from './core/store.js';
import { route, initRouter, go, openResident, openCompany, PAGES } from './core/router.js';
import { boot } from './core/live.js';
import { initTooltips } from './ui/tooltip.js';
import { mountShell, PAGE_TITLES, markNewsSeen, toggleSidebar } from './ui/shell.js';
import { initPaletteHotkeys } from './ui/palette.js';
import { mountDrawers } from './ui/drawers.js';
import { icon } from './ui/icons.js';
import { applySettings } from './core/settings.js';
import './core/social.js';
import { toast } from './ui/toast.js';

let watched = new Map();
R.world.subscribe(() => {
  const snapshot = R.world.value;
  if (!snapshot) return;
  const next = new Map(), updates = [];
  for (const r of snapshot.residents) {
    if (!r.observed) continue;
    const before = watched.get(r.id);
    const latest = r.diary?.at(-1);
    if (before && before.name === r.name) {
      const change = before.alive && !r.alive ? 'Умер' : before.city !== r.city ? 'Переезд' :
        before.profession !== r.profession ? 'Смена работы' :
        before.unread_messages < r.unread_messages ? 'Новое сообщение' :
        latest && latest !== before.diary?.at(-1) ? latest : '';
      if (change) updates.push(r.name+' · '+change);
    }
    next.set(r.id,r);
  }
  watched = next;
  if (updates.length) toast.info('Подписки · '+updates.length,updates.slice(0,3).join(' / '),7000);
});

const loaders = {
  overview: () => import('./pages/overview.js'),
  planet: () => import('./pages/planet.js'),
  world: () => import('./pages/world.js'),
  people: () => import('./pages/people.js'),
  rankings: () => import('./pages/rankings.js'),
  business: () => import('./pages/business.js'),
  exchange: () => import('./pages/exchange.js'),
  news: () => import('./pages/news.js'),
  social: () => import('./pages/social.js'),
  chats: () => import('./pages/chats.js'),
  stats: () => import('./pages/stats.js'),
  settings: () => import('./pages/settings.js'),
};

let current = null, token = 0, host;

async function showPage() {
  const id = route.page;
  if (current && current.id === id) return;
  const t = ++token;
  if (current) { try { current.inst?.destroy?.(); } catch (e) { console.error(e); } current = null; }
  const view = $('#view');
  const isWorld = id === 'world';
  document.querySelector('.world-host')?.classList.toggle('on', isWorld);
  host.hidden = isWorld;
  host.innerHTML = '';
  view.scrollTop = 0;
  document.title = `${PAGE_TITLES[id] || 'AI World'} — AI World`;
  try {
    const mod = await loaders[id]();
    if (t !== token) return;
    const inst = mod.default(host, { route });
    current = { id, inst };
    if (id === 'news') markNewsSeen();
  } catch (e) {
    console.error('[page]', id, e);
    if (t !== token) return;
    host.innerHTML = `<div class="page"><div class="errbox">${icon('alert')}<div class="grow"><b>Не удалось открыть страницу.</b><div style="font-size:12px">${String(e.message || e)}</div></div><button class="btn sm" onclick="location.reload()">Перезагрузить</button></div></div>`;
  }
}

function init() {
  applySettings();
  if (ls.get('sbCollapsed', false)) document.body.classList.add('sb-collapsed');
  host = $('#page-host');
  initTooltips();
  mountShell();
  mountDrawers();
  initPaletteHotkeys();

  // глобальные ссылки на сущности
  document.addEventListener('click', e => {
    if (e.defaultPrevented) return;
    const r = e.target.closest('[data-r]');
    if (r && r.dataset.r !== '') { e.preventDefault(); openResident(Number(r.dataset.r)); return; }
    const c = e.target.closest('[data-c]');
    if (c && c.dataset.c !== '') { e.preventDefault(); openCompany(Number(c.dataset.c)); return; }
    const g = e.target.closest('[data-go]');
    if (g) { e.preventDefault(); go(g.dataset.go, g.dataset.gp ? Object.fromEntries(new URLSearchParams(g.dataset.gp)) : {}); }
  });

  // баннер «нет связи»
  const off = document.getElementById('offline');
  const syncOff = () => { off.hidden = !(state.conn === 'off' && R.world.value == null) && state.conn !== 'off'; off.innerHTML = state.conn === 'off' ? `${icon('alert')}<span>Нет связи с сервером. Повторное подключение выполняется автоматически${R.world.value ? ' — показаны последние полученные данные' : ''}.</span>` : ''; };
  bus.on('conn', syncOff); syncOff();

  bus.on('route', ({ route: r, prev }) => { if (!prev || prev.page !== r.page) showPage(); });
  initRouter();
  showPage();
  boot().catch(e => console.warn('[boot]', e));
  // подгрузка остальных ресурсов в фоне, чтобы палитра и счётчики были готовы
  setTimeout(() => { R.exchange.ensure(); R.news.ensure(); }, 400);
  window.__aiw = { R, state, route, go, openResident, openCompany, toggleSidebar, PAGES };
}
init();
