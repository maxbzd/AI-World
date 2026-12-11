// Набор мелких компонентов для страниц: шапка, пустые состояния, ошибки, KPI, скелетоны, жизненный цикл страницы.
import { esc } from '../core/util.js';
import { icon } from './icons.js';
import { watch } from '../core/store.js';

export const pageHead = (title, sub = '', actions = '') =>
  `<div class="page-h"><div class="grow"><h1>${esc(title)}</h1>${sub ? `<div class="sub">${sub}</div>` : ''}</div>${actions ? `<div class="actions">${actions}</div>` : ''}</div>`;

export const emptyState = (ic, title, text = '', action = '') =>
  `<div class="empty"><div class="ico">${icon(ic)}</div><h4>${esc(title)}</h4>${text ? `<p>${text}</p>` : ''}${action}</div>`;

export const errorBox = (res, what = 'данные') =>
  `<div class="errbox">${icon('alert')}<div class="grow"><b>Не удалось загрузить ${esc(what)}.</b><div style="font-size:12px;opacity:.9">${esc(res.errorText || 'Неизвестная ошибка')}</div></div><button class="btn sm" data-retry="${esc(res.name)}">Повторить</button></div>`;

export const skeletonCards = (n = 4, h = 96) => `<div class="grid g4">${Array.from({ length: n }, () => `<div class="card" style="padding:16px"><span class="skel line" style="width:50%"></span><span class="skel" style="height:${h - 56}px;width:70%;margin-top:12px"></span></div>`).join('')}</div>`;
export const skeletonBlock = (h = 220) => `<div class="card" style="padding:16px"><span class="skel line" style="width:30%"></span><span class="skel block" style="height:${h}px;margin-top:12px"></span></div>`;
export const skeletonRows = (n = 8) => `<div class="card" style="padding:8px 16px">${Array.from({ length: n }, () => `<div class="row" style="height:44px;gap:12px"><span class="skel circle" style="width:28px;height:28px"></span><span class="skel" style="flex:1;height:12px"></span><span class="skel" style="width:90px;height:12px"></span></div>`).join('')}</div>`;

export function kpi({ label, ic, value, unit = '', foot = '', spark = '', tip = '' }) {
  return `<div class="card kpi"${tip ? ` data-tip="${esc(tip)}"` : ''}><div class="lbl">${ic ? icon(ic) : ''}${esc(label)}</div><div class="val">${value}${unit ? `<small>${unit}</small>` : ''}</div><div class="foot">${foot}</div>${spark ? `<div class="spark">${spark}</div>` : ''}</div>`;
}

/**
 * Жизненный цикл страницы. Возвращает объект с методами:
 *   watch(sources, fn) — подписка (ресурсы/темы), отписывается при выходе
 *   on(el, evt, fn)    — обработчик события, снимается при выходе
 *   cleanup(fn)        — произвольная очистка
 *   destroy()          — вызывает роутер
 */
export function createPage(host, { fill = false } = {}) {
  const offs = [];
  const view = host.closest('#view');
  if (view) view.classList.toggle('fill', fill);
  const api = {
    host,
    watch(sources, fn) { const off = watch(sources, fn); offs.push(off); fn(); return off; },
    on(el, evt, fn, opt) { el.addEventListener(evt, fn, opt); offs.push(() => el.removeEventListener(evt, fn, opt)); },
    cleanup(fn) { offs.push(fn); },
    destroy() { for (const o of offs.splice(0)) { try { o(); } catch (e) { console.error(e); } } view?.classList.remove('fill'); },
  };
  // «Повторить» для ресурсов
  api.on(host, 'click', e => {
    const b = e.target.closest('[data-retry]'); if (!b) return;
    import('../core/store.js').then(({ R }) => R[b.dataset.retry]?.load());
  });
  return api;
}
