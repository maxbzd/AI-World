// Маршрутизация по хэшу: #/people, #/exchange?c=5 (карточка компании), #/people?r=12 (досье).
// Короткие ссылки #/people/12 и #/company/5 разворачиваются в страницу + ящик.
import { view } from './view.js';
import { bus } from './store.js';

export const PAGES = ['overview', 'planet', 'world', 'people', 'rankings', 'business', 'exchange', 'news', 'social', 'chats', 'stats', 'settings'];
export const route = { page: 'overview', r: null, c: null, params: {} };

export function parse(hash = location.hash) {
  let h = hash.replace(/^#\/?/, '');
  const [path, qs = ''] = h.split('?');
  const parts = path.split('/').filter(Boolean);
  const q = new URLSearchParams(qs);
  let page = parts[0] || 'overview', r = null, c = null;
  if (page === 'company') { c = Number(parts[1]); page = 'exchange'; }
  else if (page === 'resident') { r = Number(parts[1]); page = 'people'; }
  else if (page === 'people' && parts[1]) { r = Number(parts[1]); }
  else if (page === 'exchange' && parts[1]) { c = Number(parts[1]); }
  if (!PAGES.includes(page)) page = 'overview';
  if (q.has('r')) r = Number(q.get('r'));
  if (q.has('c')) c = Number(q.get('c'));
  if (r != null && !Number.isFinite(r)) r = null;
  if (c != null && !Number.isFinite(c)) c = null;
  const params = {};
  for (const [k, v] of q) if (k !== 'r' && k !== 'c') params[k] = v;
  return { page, r, c, params };
}

export function href(page, { r = null, c = null, params = {} } = {}) {
  const q = new URLSearchParams(params);
  if (r != null) q.set('r', r);
  if (c != null) q.set('c', c);
  const s = q.toString();
  return `#/${page}${s ? '?' + s : ''}`;
}

const depth = () => history.state?.d || 0;
let applying = false, last = null;

function apply() {
  if (applying || !view) return;
  // Tag raw hash links too. Old Back/Forward entries can restore a page but
  // not its drawer, author filter, company or scroll checkpoint.
  const owner = history.state?.aiwView;
  if (owner != null && owner !== view.token) {
    history.replaceState({ d: 0, aiwView: view.token }, '', href(parse().page));
  } else if (owner == null) {
    history.replaceState({ d: depth(), aiwView: view.token }, '', location.href);
  }
  if (location.hash === last) return;
  last = location.hash;
  applying = true;
  const next = parse();
  const prev = { ...route };
  Object.assign(route, next);
  bus.emit('route', { route, prev });
  applying = false;
}

function push(url, d, replace) {
  if (!view) return;
  const state = { d, aiwView: view.token };
  if (replace) history.replaceState(state, '', url); else history.pushState(state, '', url);
  apply();
}

/** Перейти на страницу (ящики закрываются). */
export function go(page, params = {}) { push(href(page, { params }), 0, false); }
export function openResident(id, options) {
  if (id == null || Number.isNaN(Number(id))) return;
  if (route.r === Number(id) && route.c == null) return;
  push(href(route.page, { r: Number(id), params: options?.params ?? route.params }), depth() + 1, false);
}
export function openCompany(id) {
  if (id == null || Number.isNaN(Number(id))) return;
  if (route.c === Number(id) && route.r == null) return;
  push(href(route.page, { c: Number(id), params: route.params }), depth() + 1, false);
}
/** Закрыть ящик: возвращаемся на столько шагов, сколько ящиков открыли подряд. */
export function closeDrawer() {
  if (route.r == null && route.c == null) return;
  const d = depth();
  if (d > 0) { history.go(-d); }
  else push(href(route.page, { params: route.params }), 0, true);
}
export const drawerDepth = depth;
export function drawerBack() { if (depth() > 0) history.back(); else closeDrawer(); }
export function setParams(params, replace = true) {
  push(href(route.page, { r: route.r, c: route.c, params }), depth(), replace);
}

export function initRouter() {
  addEventListener('popstate', apply);
  addEventListener('hashchange', apply);
  const first = parse();
  if (history.state?.aiwView != null && history.state.aiwView !== view.token) {
    resetRoute();
    return;
  }
  // нормализуем короткие ссылки
  const norm = href(first.page, { r: first.r, c: first.c, params: first.params });
  if (location.hash !== norm) history.replaceState({ d: 0, aiwView: view.token }, '', norm);
  apply();
}

export function resetRoute() {
  last = null;
  const page = parse().page;
  history.replaceState({ d: 0, aiwView: view?.token ?? null }, '', href(page));
  Object.assign(route, { page, r: null, c: null, params: {} });
  if (view) apply();
}
