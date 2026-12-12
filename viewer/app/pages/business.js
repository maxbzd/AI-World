// БИЗНЕСЫ: сводка, таблица и карточки; клик открывает карточку компании.
import { esc, nf, uahc, compact, ls, debounce, fuzzyScore, count, shortDate, signedMoney, cls } from '../core/util.js';
import { R } from '../core/store.js';
import { archName, archRu, archColor, distName } from '../core/dict.js';
import { pageHead, kpi, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { mountVTable } from '../ui/vtable.js';
import { openCompany } from '../core/router.js';
import { sparkline } from '../charts/svg.js';
import { SX, loadHistory } from '../core/social.js';

const F = ls.get('bizFilters', { q: '', status: 'open', arch: '', view: innerWidth<=720?'cards':'table' });

export default function mount(host) {
  const page = createPage(host, { fill: true });
  let vt = null, rows = [], built = false, wv = -1;
  const save = () => ls.set('bizFilters', F);

  function rowsOf() {
    const w = R.world.value, ex = R.exchange.value;
    return w.businesses.map(b => {
      const c = ex?._by.get(b.id);
      return { b, id: b.id, name: b.name, open: b.open, arch: b.archetype, archRu: archRu(b), owner: b.owner_name || '', staff: (b.employees || []).length, target: b.target_staff, cash: b.cash_uah, rev: b.revenue_last_uah, profit: b.profit_last_uah, rep: b.reputation, seeking: !!b.seeking_funding, ticker: c?.ticker || '', price: c?.price ?? null, ch: c?.change_1m ?? null, spark: c?.spark || [], district: b.district, founded: b.founded, closed: b.closed, hay: `${b.name} ${b.owner_name || ''} ${archName(b.archetype)} ${c?.ticker || ''}` };
    });
  }
  const filtered = () => {
    let l = rows;
    if (F.status === 'open') l = l.filter(x => x.open); else if (F.status === 'closed') l = l.filter(x => !x.open); else if (F.status === 'seek') l = l.filter(x => x.open && x.seeking);
    if (F.arch) l = l.filter(x => x.arch === F.arch);
    if (F.q.trim()) l = l.map(x => ({ x, s: fuzzyScore(F.q, x.hay) })).filter(o => o.s > 0).sort((a, b) => b.s - a.s).map(o => o.x);
    return l;
  };
  const columns = [
    { key: 'name', label: 'Компания', width: '26%', sort: x => x.name, render: x => `<div class="name-cell"><span class="dot" style="--c:${archColor(x.arch)}"></span><div><b>${esc(x.name)}</b><small>${esc(x.archRu)} · ${esc(distName(x.district))}</small></div></div>` },
    { key: 'ticker', label: 'Тикер', width: 90, sort: x => x.ticker, render: x => (x.ticker ? `<span class="ticker">${esc(x.ticker)}</span>` : '<span class="dim">—</span>') },
    { key: 'owner', label: 'Владелец', width: '16%', sort: x => x.owner, render: x => (x.b.owner != null ? `<button class="ent" data-r="${x.b.owner}">${esc(x.owner)}</button>` : '—') },
    { key: 'staff', label: 'Штат', width: 84, align: 'r', sort: x => x.staff, render: x => `<span class="num">${x.staff}<span class="dim"> / ${x.target ?? '—'}</span></span>` },
    { key: 'rev', label: 'Выручка / мес', width: 130, align: 'r', sort: x => x.rev, render: x => `<span class="num">${uahc(x.rev)}</span>` },
    { key: 'profit', label: 'Прибыль / мес', width: 130, align: 'r', sort: x => x.profit, render: x => `<span class="num ${cls(x.profit)}">${signedMoney(x.profit)}</span>` },
    { key: 'cash', label: 'Касса', width: 110, align: 'r', sort: x => x.cash, render: x => `<span class="num">${uahc(x.cash)}</span>` },
    { key: 'rep', label: 'Репутация', width: 130, sort: x => x.rep, render: x => `<span class="mood-cell" style="width:100px"><span class="meter" style="--v:${x.rep};--c:${archColor(x.arch)}"><i></i></span><b class="num">${Math.round(x.rep)}</b></span>` },
    { key: 'status', label: 'Статус', width: 130, align: 'c', sort: x => (x.open ? 1 : 0), render: x => (x.open ? (x.seeking ? '<span class="chip gold">ищет инвестора</span>' : '<span class="chip pos">работает</span>') : '<span class="chip neg">закрыт</span>') },
  ];

  function shell() {
    const w = R.world.value;
    const archs = [...new Set(w.businesses.map(b => b.archetype))].sort((a, b) => archName(a).localeCompare(archName(b), 'ru'));
    const open = w.businesses.filter(b => b.open);
    host.innerHTML = `<div class="page fit" style="max-width:1560px;margin:0 auto;width:100%">
      ${pageHead('Бизнесы', 'Компании мира: выручка, прибыль, штат. Клик по строке открывает карточку компании.')}
      <div class="grid g4" style="margin-bottom:var(--s-4);flex:none">
        ${kpi({ label: 'Работают', ic: 'business', value: nf(open.length), foot: `<span class="${w.businesses.length - open.length ? 'neg' : 'dim'}">${nf(w.businesses.length - open.length)} закрыто</span>` })}
        ${kpi({ label: 'Рабочих мест', ic: 'people', value: nf(open.reduce((s, b) => s + (b.employees || []).length, 0)), foot: `из ${nf(open.reduce((s, b) => s + (b.target_staff || 0), 0))} запланированных` })}
        ${kpi({ label: 'Выручка в месяц', ic: 'coin', value: compact(open.reduce((s, b) => s + b.revenue_last_uah, 0)), unit: '₴' })}
        ${kpi({ label: 'Прибыль в месяц', ic: 'exchange', value: `<span class="${cls(open.reduce((s, b) => s + b.profit_last_uah, 0))}">${signedMoney(open.reduce((s, b) => s + b.profit_last_uah, 0))}</span>`, foot: `${nf(open.filter(b => b.seeking_funding).length)} ищут инвестора` })}
      </div>
      <div class="filters">
        <div class="search-box" style="width:260px">${icon('search')}<input class="input" data-local-search id="bz-q" placeholder="Название, владелец, тикер…  /" value="${esc(F.q)}" autocomplete="off"></div>
        <select class="select" id="bz-arch" aria-label="Отрасль"><option value="">Все отрасли</option>${archs.map(a => `<option value="${esc(a)}"${F.arch === a ? ' selected' : ''}>${esc(archName(a))}</option>`).join('')}</select>
        <div class="seg" id="bz-status">${[['open', 'Работают'], ['seek', 'Ищут инвестора'], ['closed', 'Закрытые'], ['all', 'Все']].map(([v, l]) => `<button data-v="${v}" class="${F.status === v ? 'on' : ''}">${l}</button>`).join('')}</div>
        <span class="grow"></span><span class="count-line" id="bz-count"></span>
        <div class="seg" id="bz-view"><button data-v="table" class="${F.view === 'table' ? 'on' : ''}" aria-label="Таблица" data-tip="Таблица">${icon('list')}</button><button data-v="cards" class="${F.view === 'cards' ? 'on' : ''}" aria-label="Карточки" data-tip="Карточки">${icon('grid')}</button></div>
      </div>
      <div id="bz-body" style="flex:1;min-height:0;display:flex;flex-direction:column"></div></div>`;
    const $ = s => host.querySelector(s);
    $('#bz-q').oninput = debounce(e => { F.q = e.target.value; save(); body(); }, 140);
    $('#bz-arch').onchange = e => { F.arch = e.target.value; save(); body(); };
    $('#bz-status').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; F.status = b.dataset.v; save(); $('#bz-status').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); body(); };
    $('#bz-view').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; F.view = b.dataset.v; save(); $('#bz-view').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); body(true); };
  }

  function body(viewChanged) {
    const el = host.querySelector('#bz-body'); if (!el) return;
    rows = rowsOf(); const list = filtered();
    host.querySelector('#bz-count').textContent = `${nf(list.length)} из ${nf(rows.length)}`;
    const emptyHtml = emptyState('business', rows.length ? 'Ничего не найдено' : 'Бизнесов пока нет', rows.length ? 'Измените фильтры.' : 'Первый стартап появится, когда кто-то из жителей решит открыть своё дело. Прокрутите время вперёд.');
    if (F.view === 'table') {
      if (viewChanged || !vt) { vt?.destroy(); el.innerHTML = '<div id="bz-tbl" style="flex:1;min-height:0"></div>'; vt = mountVTable(el.querySelector('#bz-tbl'), { columns, rows: list, sort: { key: 'rev', dir: -1 }, empty: emptyHtml, onRow: x => openCompany(x.id) }); }
      else vt.setRows(list);
    } else {
      vt?.destroy(); vt = null;
      const sorted = [...list].sort((a, b) => b.rev - a.rev);
      el.innerHTML = `<div class="cards-scroll"><div class="bcards">${sorted.slice(0, 120).map(card).join('') || emptyHtml}</div></div>`;
      el.querySelector('.cards-scroll').onclick = e => { const c = e.target.closest('[data-card]'); if (c && !e.target.closest('[data-r],[data-c]')) openCompany(Number(c.dataset.card)); };
    }
  }
  const card = x => `<button class="card hover bcard${x.open ? '' : ' closed'}" data-card="${x.id}">
      <div class="bh"><span class="dot" style="--c:${archColor(x.arch)}"></span><span class="dim" style="font-size:12px">${esc(x.archRu)}</span>${x.ticker ? `<span class="ticker" style="margin-left:auto">${esc(x.ticker)}</span>` : ''}${x.seeking ? '<span class="chip gold">ищет инвестора</span>' : ''}${x.open ? '' : '<span class="chip neg">закрыт</span>'}</div>
      <h4>${esc(x.name)}</h4>
      <div class="meta"><span>${icon('user')} ${esc(x.owner)}</span><span>${icon('pin')} ${esc(distName(x.district))}</span><span>с ${shortDate(x.founded)}</span></div>
      <div class="grid4"><div><small>Штат</small><b>${x.staff}<span class="dim"> / ${x.target ?? '—'}</span></b></div><div><small>Касса</small><b>${uahc(x.cash)}</b></div><div><small>Выручка</small><b>${uahc(x.rev)}</b></div><div><small>Прибыль</small><b class="${cls(x.profit)}">${signedMoney(x.profit)}</b></div></div>
      <div class="row" style="justify-content:space-between">${sparkline(x.spark.length > 1 ? x.spark : (SX.monthly.get(x.id) || []).map(m => m.rev), { w: 150, h: 32 })}${x.price != null ? `<span class="right"><b class="num">${x.price.toFixed(2).replace('.', ',')} ₴</b><small class="num ${cls(x.ch)}" style="display:block">${x.ch != null ? (x.ch > 0 ? '+' : '') + x.ch.toFixed(1).replace('.', ',') + '%' : ''}</small></span>` : ''}</div></button>`;

  page.watch([R.world, R.exchange], () => {
    const w = R.world.value;
    if (!w) { host.innerHTML = `<div class="page">${pageHead('Бизнесы', 'Загружаю…')}${R.world.error ? errorBox(R.world, 'бизнесы') : skeletonRows(8)}</div>`; built = false; return; }
    if (!built || wv !== R.world.version) { shell(); built = true; wv = R.world.version; body(true); } else body();
  });
  R.world.ensure(); R.exchange.ensure(); loadHistory();
  return page;
}
void count; void compact;
