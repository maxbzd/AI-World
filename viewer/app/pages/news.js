// НОВОСТИ: лента с фильтрами по виду и важности, группировка по датам, живое обновление; вкладка «Живая лента» (поток событий).
import { esc, nf, ls, debounce, ruDate, dayKey, plural, count, timeOf, shortDate } from '../core/util.js';
import { R, eventsBuf, state } from '../core/store.js';
import { NEWS_KINDS, ruify } from '../core/dict.js';
import { describe } from '../core/describe.js';
import { textMatch } from '../core/translit.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { newsItem, kindMeta } from '../ui/news-item.js';
import { markNewsSeen } from '../ui/shell.js';

const F = ls.get('newsFilters', { mode: 'news', kinds: [], imp: 1, q: '', hideThink: true });
const LIVE_COL = { chat: '#6fa8e0', post: '#ee8aa8', social: '#ee8aa8', biz: '#e7b552', work: '#6fa8e0', invest: '#49c68f', move: '#62cfd6', money: '#e7b552', bad: '#ef6a5e', good: '#49c68f', god: '#ef6a5e', think: '#6f7789', sys: '#6f7789' };

export default function mount(host) {
  const page = createPage(host);
  const known = new Set();
  let shown = 80, first = true, built = false;
  const save = () => ls.set('newsFilters', F);

  function filteredNews() {
    const items = R.news.value?.items || [];
    const q = F.q.trim().toLowerCase();
    return items.filter(i => i.importance >= F.imp && (!F.kinds.length || F.kinds.includes(i.kind)) && (!q || textMatch(q, i.headline + ' ' + (i.body || '') + ' ' + ruify(i.headline))));
  }

  function newsBody() {
    const n = R.news.value;
    const items = filteredNews();
    const fresh = new Set(); if (!first) for (const i of items) if (!known.has(i.id)) fresh.add(i.id);
    for (const i of R.news.value.items) known.add(i.id);
    first = false;
    let out = '', last = '', n_ = 0;
    for (const i of items.slice(0, shown)) {
      if (i.date !== last) { out += `<div class="day-h">${ruDate(i.date)}</div>`; last = i.date; }
      out += newsItem(i, { fresh: fresh.has(i.id) }); n_++;
    }
    if (items.length > shown) out += `<div class="load-more"><button class="btn" id="nw-more">Показать ещё ${Math.min(80, items.length - shown)} из ${nf(items.length - shown)}</button></div>`;
    if (!items.length) out = emptyState('news', n.items.length ? 'Под фильтры ничего не попало' : 'Новостей пока нет', n.items.length ? 'Снимите часть фильтров или понизьте порог важности.' : 'Новости появляются, когда в мире что-то происходит: компании открываются и закрываются, люди переезжают, меняется рынок. Прокрутите время вперёд.');
    return out;
  }

  function liveBody() {
    const evs = [...eventsBuf.list].sort((a, b) => b.seq - a.seq);
    let out = '', last = '', n = 0;
    for (const ev of evs) {
      if (n >= 160) break;
      for (const d of describe(ev)) {
        if (F.hideThink && (d.kind === 'think' || d.kind === 'sys')) continue;
        const day = dayKey(ev.date);
        if (day !== last) { out += `<div class="day-h">${ruDate(day)}</div>`; last = day; }
        out += `<div class="live-line"><time>${esc(timeOf(ev.date) || '')}</time><i class="dot" style="--c:${LIVE_COL[d.kind] || '#6f7789'}"></i><span class="${d.subject != null ? 'ent' : ''}" ${d.subject != null ? `data-r="${d.subject}"` : ''}>${esc(d.text)}</span></div>`;
        n++;
      }
    }
    return out || emptyState('news', 'Событий пока нет', 'Живая лента наполняется, когда мир считается. Нажмите «+1 день» в верхней панели.');
  }

  function shell() {
    const n = R.news.value;
    const counts = {}; for (const i of n.items) counts[i.kind] = (counts[i.kind] || 0) + 1;
    const live = F.mode === 'live';
    host.innerHTML = `<div class="page">
      ${pageHead('Новости', live ? 'Поток событий мира в реальном времени' : `Что происходит в мире · данные на <b>${ruDate(n.date)}</b>`, `<div class="seg" id="nw-mode"><button data-v="news" class="${!live ? 'on' : ''}">Новости</button><button data-v="live" class="${live ? 'on' : ''}">Живая лента</button></div>`)}
      <div class="news-layout">
        <aside class="news-side card" style="padding:var(--s-3)">
          <div class="search-box">${icon('search')}<input class="input" data-local-search id="nw-q" placeholder="Поиск по новостям  /" value="${esc(F.q)}" autocomplete="off"${live ? ' disabled' : ''}></div>
          ${live ? `<div class="set-row" style="margin-top:8px"><div class="grow"><b>Скрыть мысли</b><small>размышления жителей и служебные события</small></div><button class="sw${F.hideThink ? ' on' : ''}" id="nw-think" role="switch" aria-checked="${F.hideThink}" aria-label="Скрыть мысли"></button></div>` : `
          <div class="lbl" style="margin:12px 4px 6px">Вид</div>
          ${Object.entries(NEWS_KINDS).map(([k, m]) => `<button class="kind-btn${F.kinds.includes(k) ? ' on' : ''}" data-k="${k}"><i class="dot" style="--c:${m.c}"></i>${m.ru}<span class="cnt">${counts[k] || 0}</span></button>`).join('')}
          <div class="lbl" style="margin:12px 4px 6px">Важность</div>
          <div class="seg" id="nw-imp" style="width:100%">${[[1, 'Все'], [2, 'Важные'], [3, 'Главные']].map(([v, l]) => `<button data-v="${v}" class="${F.imp === v ? 'on' : ''}" style="flex:1;justify-content:center">${l}</button>`).join('')}</div>`}
        </aside>
        <div class="news-feed" id="nw-feed"></div>
      </div></div>`;
    const $ = s => host.querySelector(s);
    $('#nw-mode').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; F.mode = b.dataset.v; save(); shell(); fill(); };
    if (!live) {
      $('#nw-q').oninput = debounce(e => { F.q = e.target.value; shown = 80; save(); fill(); }, 140);
      $('.news-side').onclick = e => { const b = e.target.closest('[data-k]'); if (!b) return; const k = b.dataset.k; F.kinds = F.kinds.includes(k) ? F.kinds.filter(x => x !== k) : [...F.kinds, k]; shown = 80; save(); b.classList.toggle('on'); fill(); };
      $('#nw-imp').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; F.imp = Number(b.dataset.v); shown = 80; save(); $('#nw-imp').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); fill(); };
    } else {
      $('#nw-think').onclick = e => { F.hideThink = !F.hideThink; save(); e.currentTarget.classList.toggle('on', F.hideThink); e.currentTarget.setAttribute('aria-checked', F.hideThink); fill(); };
    }
    $('#nw-feed').onclick = e => { if (e.target.closest('#nw-more')) { shown += 80; fill(); } };
  }
  function fill() {
    const el = host.querySelector('#nw-feed'); if (!el) return;
    el.innerHTML = F.mode === 'live' ? liveBody() : newsBody();
  }

  let ver = -1;
  page.watch([R.news], () => {
    const n = R.news.value;
    if (!n) { built = false; host.innerHTML = `<div class="page">${pageHead('Новости', 'Загружаю…')}${R.news.error ? errorBox(R.news, 'новости') : skeletonRows(8)}</div>`; return; }
    if (!built) { shell(); built = true; ver = R.news.version; fill(); return; }
    if (ver !== R.news.version) { ver = R.news.version; if (F.mode === 'news') { shell(); } fill(); markNewsSeen(); }
  });
  // поток событий: обновляем «Живую ленту» не чаще раза в секунду
  const liveUpd = debounce(() => { if (F.mode === 'live' && built) fill(); }, 900);
  page.watch(['events'], liveUpd);
  R.news.ensure();
  return page;
}
void state; void count; void plural; void shortDate; void kindMeta;
