// ПЕРЕПИСКИ: список диалогов слева, переписка справа; отметки «разбудило адресата» (порт social.js).
import { esc, nf, count, plural, short, dayMonth, dayKey, ruDate, timeOf, debounce } from '../core/util.js';
import { R, residentName, resident, bus } from '../core/store.js';
import { route, setParams } from '../core/router.js';
import { SX, derive, loadHistory } from '../core/social.js';
import { avatar } from '../core/dict.js';
import { textMatch } from '../core/translit.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';

const delay = min => (min < 1 ? 'сразу' : min < 90 ? `через ${Math.round(min)} мин` : (min / 60) < 36 ? `через ${Math.round(min / 60)} ч` : `через ${Math.round(min / 1440)} дн`);
const first = id => residentName(id).split(' ')[0];
const sel = { key: null };

export default function mount(host) {
  const page = createPage(host, { fill: true });
  let q = '', shown = 120, lastA = route.params.a;

  function render() {
    const w = R.world.value;
    if (!w) { host.innerHTML = `<div class="page">${pageHead('Переписки', 'Загружаю…')}${R.world.error ? errorBox(R.world, 'мир') : skeletonRows(6)}</div>`; return; }
    derive();
    const author = route.params.a != null ? Number(route.params.a) : null;
    let threads = SX.threads;
    if (author != null) threads = threads.filter(t => t.a === author || t.b === author);
    const ql = q.trim().toLowerCase();
    if (ql) threads = threads.filter(t => textMatch(ql, residentName(t.a) + ' ' + residentName(t.b)));
    if (!sel.key || !SX.threadMap.has(sel.key) || !threads.some(t => t.key === sel.key)) sel.key = threads[0]?.key || null;
    const th = sel.key ? SX.threadMap.get(sel.key) : null;
    const woke = SX.msgs.filter(m => m.woke).length;
    const h = SX.history;
    const listScroll = host.querySelector('.chat-list')?.scrollTop || 0;
    const inList = host.querySelector('#ch-q') === document.activeElement;
    host.innerHTML = `<div class="page fit" style="max-width:1560px;margin:0 auto;width:100%">
      ${pageHead('Переписки', `${count(SX.threads.length, 'диалог', 'диалога', 'диалогов')} · ${SX.msgs.length ? Math.round(woke / SX.msgs.length * 100) : 0}% сообщений «будят» адресата`, h.state === 'loading' ? `<span class="hist-bar"><span class="spinner"></span>загружаю историю: ${nf(h.loaded)} из ${nf(h.total)} событий</span>` : '')}
      ${author != null ? `<div class="chips" style="margin-bottom:var(--s-3);flex:none"><span class="chip gold lg">Переписки: ${esc(residentName(author))}<button data-clear aria-label="Показать все" style="margin-left:6px;display:inline-flex">${icon('close')}</button></span></div>` : ''}
      <div class="chat-layout" style="flex:1;min-height:0">
        <div class="chat-list"><div class="search-box"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="m20 20-3.7-3.7"/></svg><input class="input" id="ch-q" data-local-search placeholder="Найти по имени  /" value="${esc(q)}" autocomplete="off"></div>
          ${threads.slice(0, shown).map(t => { const m = t.msgs[t.msgs.length - 1]; return `<button class="thread${t.key === sel.key ? ' on' : ''}" data-k="${t.key}"><span class="pair">${avatar(residentName(t.a), 32, resident(t.a)?.alive !== false)}${avatar(residentName(t.b), 26, resident(t.b)?.alive !== false)}</span><span class="tb"><span class="r1"><b class="ellipsis">${esc(first(t.a))} ↔ ${esc(first(t.b))}</b><time>${esc(dayMonth(m.date))}</time></span><span class="pv ellipsis" style="display:block"><i style="font-style:normal">${esc(first(m.from))}:</i> ${esc(short(m.text, 60))}</span></span><span class="tcnt">${t.msgs.length}</span></button>`; }).join('') || `<div style="padding:12px">${emptyState('chats', h.state === 'loading' ? 'Читаю историю…' : 'Переписок нет', h.state === 'loading' ? 'Сообщения подгружаются из журнала событий.' : 'Личные сообщения жителей появятся здесь, как только они начнут писать друг другу.')}</div>`}
          ${threads.length > shown ? `<div class="load-more"><button class="btn sm" id="ch-more">Ещё ${nf(threads.length - shown)}</button></div>` : ''}
        </div>
        <div class="chat-pane">${th ? thread(th) : `<div class="empty" style="flex:1"><div class="ico">${icon('chats')}</div><h4>Выберите диалог</h4><p>Слева — все переписки жителей. Откройте любую, чтобы прочитать.</p></div>`}</div>
      </div></div>`;
    host.querySelector('.chat-list').scrollTop = listScroll;
    const body = host.querySelector('.chat-body'); if (body) body.scrollTop = body.scrollHeight;
    const qi = host.querySelector('#ch-q');
    qi.oninput = debounce(e => { q = e.target.value; shown = 120; render(); host.querySelector('#ch-q').focus(); const v = host.querySelector('#ch-q'); v.setSelectionRange(v.value.length, v.value.length); }, 180);
    if (inList) qi.focus();
    host.querySelector('.chat-list').onclick = e => { const b = e.target.closest('[data-k]'); if (b) { sel.key = b.dataset.k; render(); } };
    host.querySelector('#ch-more')?.addEventListener('click', () => { shown += 120; render(); });
    host.querySelector('[data-clear]')?.addEventListener('click', () => setParams({}));
  }
  function thread(th) {
    let h = `<div class="chat-head">${avatar(residentName(th.a), 36)}${avatar(residentName(th.b), 36)}<div class="grow" style="margin-left:4px"><div><button class="ent" data-r="${th.a}" style="font-weight:600">${esc(residentName(th.a))}</button> <span class="dim">↔</span> <button class="ent" data-r="${th.b}" style="font-weight:600">${esc(residentName(th.b))}</button></div><small class="dim">${count(th.msgs.length, 'сообщение', 'сообщения', 'сообщений')}${th.wakes ? ` · ${icon('bolt').replace('class="ic "', 'class="ic" style="display:inline;width:11px;height:11px;vertical-align:-1px;color:var(--accent)"')} ${th.wakes} ${plural(th.wakes, 'разбудило', 'разбудили', 'разбудили')} получателя` : ''}</small></div></div><div class="chat-body">`;
    let lastDay = '';
    for (const m of th.msgs.slice(-150)) {
      const day = dayKey(m.date);
      if (day !== lastDay) { h += `<div class="chat-day">${ruDate(day)}</div>`; lastDay = day; }
      const left = m.from === th.a;
      h += `<div class="msg ${left ? 'l' : 'r'}"><div class="bub"><b>${esc(first(m.from))}</b>${esc(m.text)}<time>${esc(timeOf(m.date))}</time></div>`;
      if (m.woke) { const t = m.woke.thought && !/wrote to me/.test(m.woke.thought) ? ` — «${esc(short(m.woke.thought, 80))}»` : ''; h += `<div class="wake">${icon('bolt')}<span>разбудило ${esc(first(m.to))} · ${delay(m.woke.t - m.t)}${t}</span></div>`; }
      h += '</div>';
    }
    return h + '</div>';
  }
  page.watch([R.world, 'social'], render);
  page.cleanup(bus.on('route', () => { if (route.params.a !== lastA) { lastA = route.params.a; render(); } }));
  R.world.ensure(); loadHistory();
  return page;
}
void nf;
