// AI World — единый интерфейс. Точка входа: каркас, маршрутизация, ящики, глобальные горячие клавиши.
import { $, ls, esc } from './core/util.js';
import { bus, R, state, resetStore } from './core/store.js';
import { route, initRouter, resetRoute, go, openResident, openCompany, PAGES } from './core/router.js';
import { view as activeView, watchView } from './core/view.js';
import { closeMenu } from './ui/menu.js';
import { boot, stopLive } from './core/live.js';
import { initTooltips } from './ui/tooltip.js';
import { mountShell, PAGE_TITLES, markNewsSeen, toggleSidebar } from './ui/shell.js';
import { initPaletteHotkeys } from './ui/palette.js';
import { mountDrawers } from './ui/drawers.js';
import { mountWorldMotion, landChapter } from './ui/world-motion.js';
import { landContent } from './ui/flow.js';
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

let current = null, pending = null, host;

// Do not discard the live frame while the next chapter's module is in flight.
// Only the outgoing pane is inert. The dock, menu and time controls remain live.
function waitForPage(id, view, outgoing) {
  const label = document.createElement('div');
  label.className = 'wm-wait';
  label.setAttribute('role', 'status');
  label.textContent = 'Открываем: ' + PAGE_TITLES[id] + '…';
  const show = () => view.append(label);
  let timer;
  if (outgoing.childElementCount) timer = setTimeout(show, 300);
  else show();
  view.setAttribute('aria-busy', 'true');
  outgoing.inert = true;
  return { id, finish() {
    clearTimeout(timer);
    label.remove();
    view.removeAttribute('aria-busy');
    outgoing.inert = false;
  } };
}

async function showPage() {
  if (!activeView) return;
  const id = route.page;
  if (pending?.id === id) return;
  pending?.finish();
  pending = null;
  document.title = `${PAGE_TITLES[id] || 'AI World'} — AI World`;
  if (current?.id === id) return; // Back during import; the original pane is still mounted.
  const view = $('#view'), city = $('#world-host');
  const before = current?.id;
  const ticket = pending = waitForPage(id, view, host.hidden ? city : host);
  function replace(isWorld) {
    ticket.finish();
    if (current) { try { current.inst?.destroy?.(); } catch (e) { console.error(e); } current = null; }
    city.classList.toggle('on', isWorld);
    host.hidden = isWorld;
    host.replaceChildren();
    view.scrollTop = 0;
  }
  try {
    const mod = await loaders[id]();
    if (pending !== ticket) return;
    // One synchronous handoff. Mount into the live host so tables can measure it.
    replace(id === 'world');
    const inst = mod.default(host, { route });
    current = { id, inst };
    if (id === 'news') markNewsSeen();
  } catch (e) {
    if (pending !== ticket) return;
    console.error('[page]', id, e);
    replace(false); // A failed 3D import must not leave the error under a hidden host.
    host.innerHTML = `<div class="page"><div class="errbox" role="alert">${icon('alert')}<div class="grow"><b>Не удалось открыть страницу.</b><div style="font-size:12px">${esc(String(e.message || e))}</div></div><button class="btn sm" onclick="location.reload()">Перезагрузить</button></div></div>`;
    return;
  } finally {
    if (pending === ticket) pending = null;
  }
  if (before && current?.id === id) {
    landChapter(host, id, before);
    landContent(host, id);
  }
}

let routed = false;
function changeWorld(next, previous) {
  if (previous !== undefined) {
    pending?.finish();
    pending = null;
    current?.inst?.destroy?.();
    current = null;
    // Disconnect outgoing handlers, including ones already queued for a frame.
    const fresh = document.createElement('div');
    fresh.id = 'page-host';
    host.replaceWith(fresh);
    host = fresh;
    $('#world-host').classList.remove('on');
    $('#view').scrollTop = 0;
    watched.clear();
    closeMenu();
    for (const dialog of document.querySelectorAll('dialog.resident-phone,dialog.sx-source')) {
      dialog.close();
      dialog.remove();
    }
    stopLive();
    resetStore();
    $('#toasts')?.replaceChildren();
  }
  if (routed) resetRoute();
  if (!next) {
    host.innerHTML = '<div class="empty" role="status">Мир закрыт или недоступен. Откройте сохранение в <a href="/menu/">меню</a>. Связь восстановится автоматически.</div>';
    return;
  }
  if (!routed) { initRouter(); routed = true; }
  showPage();
  boot().catch(e => console.warn('[boot]', e));
  setTimeout(() => {
    if (activeView !== next) return;
    R.exchange.ensure();
    if (!R.news.error) R.news.ensure();
  }, 400);
}

function init() {
  applySettings();
  if (ls.get('sbCollapsed', false)) document.body.classList.add('sb-collapsed');
  host = $('#page-host');
  initTooltips();
  mountShell();
  mountDrawers();
  mountWorldMotion();
  initPaletteHotkeys();

  // глобальные ссылки на сущности
  document.addEventListener('click', e => {
    if (!activeView || e.defaultPrevented) return;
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
  watchView(changeWorld);
  window.__aiw = { R, state, route, go, openResident, openCompany, toggleSidebar, PAGES };
}
init();
