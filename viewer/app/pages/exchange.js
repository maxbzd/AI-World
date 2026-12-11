// БИРЖА: индекс AIW, статистика рынка, лидеры/аутсайдеры, таблица котировок со спарклайнами.
import { esc, nf, nd, compact, uahc, signed, cls, ls, debounce, fuzzyScore, monthYear, shortDate, ruDate, signedMoney, plural } from '../core/util.js';
import { R } from '../core/store.js';
import { archName, archColor, cityName } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonBlock, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { mountVTable } from '../ui/vtable.js';
import { mountLine, sparkline, GOLD, POS, NEG } from '../charts/svg.js';
import { openCompany } from '../core/router.js';

const F = ls.get('exFilters', { q: '', status: 'open', scale: 'auto', range: 0 });
const delta = (v, d = 1) => (v == null ? '<span class="dim">—</span>' : `<span class="delta ${cls(v)}">${v > 0 ? icon('up') : v < 0 ? icon('down') : ''}${signed(v, d)}</span>`);

export default function mount(host) {
  const page = createPage(host);
  let vt = null, chart = null, built = false, ver = -1;
  const save = () => ls.set('exFilters', F);

  const columns = [
    { key: 'ticker', label: 'Тикер', width: 96, sort: c => c.ticker, render: c => `<span class="ticker">${esc(c.ticker)}</span>` },
    { key: 'name', label: 'Компания', width: '22%', sort: c => c.name, render: c => `<div class="name-cell"><span class="dot" style="--c:${archColor(c.archetype)}"></span><div><b>${esc(c.name)}</b><small>${esc(archName(c.archetype))} · ${esc(cityName(c.city))}</small></div></div>` },
    { key: 'price', label: 'Цена', width: 100, align: 'r', sort: c => c.price, render: c => `<b class="num" style="font-weight:600">${nd(c.price, 2)}</b>` },
    { key: 'change_1m', label: 'Δ месяц', width: 104, align: 'r', sort: c => c.change_1m, render: c => delta(c.change_1m) },
    { key: 'change_total', label: 'Δ всего', width: 104, align: 'r', sort: c => c.change_total, render: c => delta(c.change_total, 0) },
    { key: 'spark', label: 'Динамика', width: 130, sortable: false, render: c => sparkline(c.spark, { w: 104, h: 28, area: false, stroke: 1.5 }) },
    { key: 'market_cap', label: 'Капитализация', width: 130, align: 'r', sort: c => c.market_cap, render: c => `<span class="num">${uahc(c.market_cap)}</span>` },
    { key: 'pe', label: 'P/E', width: 70, align: 'r', sort: c => c.pe, tip: 'Цена / годовая прибыль', render: c => `<span class="num">${c.pe ? nd(c.pe, 1) : '—'}</span>` },
    { key: 'revenue_month', label: 'Выручка / мес', width: 124, align: 'r', sort: c => c.revenue_month, render: c => `<span class="num">${uahc(c.revenue_month)}</span>` },
    { key: 'profit_month', label: 'Прибыль / мес', width: 124, align: 'r', sort: c => c.profit_month, render: c => `<span class="num ${cls(c.profit_month)}">${signedMoney(c.profit_month)}</span>` },
    { key: 'status', label: 'Статус', width: 112, align: 'c', sort: c => (c.status === 'open' ? 1 : 0), render: c => (c.status === 'open' ? '<span class="chip pos">торгуется</span>' : `<span class="chip neg" data-tip="снята ${esc(c.delisted || '')}">снята</span>`) },
  ];

  const filtered = ex => {
    let l = ex.companies;
    if (F.status === 'open') l = l.filter(c => c.status === 'open'); else if (F.status === 'delisted') l = l.filter(c => c.status !== 'open');
    if (F.q.trim()) l = l.map(c => ({ c, s: fuzzyScore(F.q, `${c.name} ${c.ticker} ${archName(c.archetype)}`) })).filter(o => o.s > 0).sort((a, b) => b.s - a.s).map(o => o.c);
    return l;
  };

  const seriesOf = ex => {
    let s = ex.index.series || [];
    if (F.range > 0) s = s.slice(-F.range);
    return s;
  };
  const drawChart = ex => {
    const el = host.querySelector('#ex-chart'); if (!el) return;
    chart?.destroy(); chart = null;
    const s = seriesOf(ex);
    if (s.length < 2) { el.innerHTML = '<div class="empty" style="padding:32px"><p>История индекса появится после второго месячного закрытия.</p></div>'; return; }
    const ratio = s[s.length - 1][1] / Math.max(1e-9, Math.min(...s.map(p => p[1])));
    const log = F.scale === 'log' || (F.scale === 'auto' && ratio > 40);
    host.querySelector('#ex-scale-note').textContent = log ? 'логарифмическая шкала' : 'линейная шкала';
    chart = mountLine(el, { points: s.map(p => ({ label: monthYear(p[0]), full: shortDate(p[0]), value: p[1] })), height: 270, color: s[s.length - 1][1] >= s[0][1] ? POS : NEG, log, fmtY: v => compact(v, 0), fmtTip: v => nd(v, 1) });
  };

  function shell(ex) {
    const idx = ex.index, mk = ex.market;
    const open = ex.companies.filter(c => c.status === 'open');
    const up = open.filter(c => (c.change_1m || 0) > 0).length, dn = open.filter(c => (c.change_1m || 0) < 0).length;
    const pes = open.map(c => c.pe).filter(Boolean).sort((a, b) => a - b), pe = pes.length ? pes[pes.length >> 1] : null;
    const mover = c => `<button class="mover" data-c="${c.id}"><span class="ticker">${esc(c.ticker)}</span><span class="nm ellipsis">${esc(c.name)}</span><b class="num">${nd(c.price, 2)}</b>${delta(c.change_1m)}</button>`;
    host.innerHTML = `<div class="page">
      ${pageHead('Биржа', `Компании листингуются автоматически, цены обновляются в конце каждого месяца · данные на <b>${ruDate(ex.date)}</b>`)}
      <div class="ex-hero">
        <div class="card ex-idx">
          <div class="ex-level"><span class="name">${esc(idx.name || 'AIW')}</span><b class="num">${nd(idx.level, 0)}</b>${delta(idx.change_1m)}<span class="dim">за месяц</span><span class="grow"></span>
            <div class="seg" id="ex-range"><button data-v="0" class="${F.range === 0 ? 'on' : ''}">Всё</button><button data-v="12" class="${F.range === 12 ? 'on' : ''}">12 мес</button><button data-v="6" class="${F.range === 6 ? 'on' : ''}">6 мес</button></div>
            <div class="seg" id="ex-scale"><button data-v="auto" class="${F.scale === 'auto' ? 'on' : ''}">Авто</button><button data-v="lin" class="${F.scale === 'lin' ? 'on' : ''}">Лин.</button><button data-v="log" class="${F.scale === 'log' ? 'on' : ''}">Лог.</button></div></div>
          <div class="dim" style="font-size:12px;margin:4px 0 8px" id="ex-scale-note"></div>
          <div id="ex-chart" style="min-height:270px"></div></div>
        <div class="card"><div class="card-h"><h3>Рынок</h3></div><div class="ex-mstats">
          <div class="tile"><small>Торгуются</small><b class="num">${nf(mk.listed)}</b></div><div class="tile"><small>Сняты с торгов</small><b class="num ${mk.delisted ? 'neg' : ''}">${nf(mk.delisted)}</b></div>
          <div class="tile" style="grid-column:1/-1"><small>Капитализация рынка</small><b class="num gold">${uahc(mk.market_cap)}</b></div>
          <div class="tile"><small>Растут</small><b class="num pos">${nf(up)}</b></div><div class="tile"><small>Падают</small><b class="num neg">${nf(dn)}</b></div>
          <div class="tile" style="grid-column:1/-1"><small>Медианный P/E</small><b class="num">${pe ? nd(pe, 1) : '—'}</b><em>цена / годовая прибыль</em></div></div></div>
      </div>
      <div class="grid g2" style="margin-bottom:var(--s-4)">
        <div class="card"><div class="mv-h"><span class="pos">${icon('up')}</span>Лидеры роста</div><div class="movers">${(ex.gainers || []).slice(0, 5).map(mover).join('') || '<div class="dim" style="padding:8px">нет данных</div>'}</div></div>
        <div class="card"><div class="mv-h"><span class="neg">${icon('down')}</span>Аутсайдеры</div><div class="movers">${(ex.losers || []).slice(0, 5).map(mover).join('') || '<div class="dim" style="padding:8px">нет данных</div>'}</div></div>
      </div>
      <div class="filters">
        <div class="search-box" style="width:260px">${icon('search')}<input class="input" data-local-search id="ex-q" placeholder="Название или тикер…  /" value="${esc(F.q)}" autocomplete="off"></div>
        <div class="seg" id="ex-status">${[['open', 'Торгуются'], ['delisted', 'Сняты'], ['all', 'Все']].map(([v, l]) => `<button data-v="${v}" class="${F.status === v ? 'on' : ''}">${l}</button>`).join('')}</div>
        <span class="grow"></span><span class="count-line" id="ex-count"></span></div>
      <div id="ex-tbl" style="height:min(620px,70vh);min-height:300px"></div></div>`;
    const $ = s => host.querySelector(s);
    $('#ex-q').oninput = debounce(e => { F.q = e.target.value; save(); table(R.exchange.value); }, 140);
    $('#ex-status').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; F.status = b.dataset.v; save(); $('#ex-status').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); table(R.exchange.value); };
    $('#ex-range').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; F.range = Number(b.dataset.v); save(); $('#ex-range').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); drawChart(R.exchange.value); };
    $('#ex-scale').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; F.scale = b.dataset.v; save(); $('#ex-scale').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); drawChart(R.exchange.value); };
    vt?.destroy(); vt = null;
    drawChart(ex); table(ex);
  }

  function table(ex) {
    const list = filtered(ex), el = host.querySelector('#ex-tbl'); if (!el) return;
    host.querySelector('#ex-count').textContent = `${nf(list.length)} ${plural(list.length, 'компания', 'компании', 'компаний')}`;
    if (!vt) vt = mountVTable(el, { columns, rows: list, sort: { key: 'market_cap', dir: -1 }, empty: emptyState('exchange', 'Ничего не найдено', 'Измените фильтр или строку поиска.'), onRow: c => openCompany(c.id) });
    else vt.setRows(list);
  }

  page.cleanup(() => { chart?.destroy(); vt?.destroy(); });
  page.watch([R.exchange], () => {
    const ex = R.exchange.value;
    if (!ex) {
      chart?.destroy(); chart = null; vt?.destroy(); vt = null; built = false;
      host.innerHTML = `<div class="page">${pageHead('Биржа', 'Загружаю котировки…')}${R.exchange.error ? errorBox(R.exchange, 'котировки') : skeletonBlock(300)}</div>`;
      return;
    }
    if (!ex.companies.length) {
      built = false; chart?.destroy(); chart = null; vt?.destroy(); vt = null;
      host.innerHTML = `<div class="page">${pageHead('Биржа', 'Котировки компаний и индекс AIW')}<div class="card">${emptyState('exchange', 'Котировки появятся после первого месяца', 'Компании выходят на биржу автоматически, а цены обновляются раз в месяц мира. Нажмите «+1 месяц» в верхней панели — и здесь появятся тикеры, индекс и графики.', '<button class="btn primary" data-go="overview">На обзор</button>')}</div></div>`;
      return;
    }
    if (!built || ver !== R.exchange.version) { shell(ex); built = true; ver = R.exchange.version; }
  });
  R.exchange.ensure();
  return page;
}
void GOLD; void esc;
