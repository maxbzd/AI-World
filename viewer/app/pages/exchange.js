// БИРЖА: индекс AIW, статистика рынка, лидеры/аутсайдеры, таблица котировок со спарклайнами.
import { esc, nf, nd, compact, uahc, signed, cls, ls, debounce, fuzzyScore, monthYear, shortDate, ruDate, signedMoney, plural } from '../core/util.js';
import { R } from '../core/store.js';
import { archRu, archColor, cityName } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonBlock, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { mountVTable } from '../ui/vtable.js';
import { mountLine, sparkline, POS, NEG } from '../charts/svg.js';
import { openCompany } from '../core/router.js';
import { search,segment,pick,remember,note } from '../ui/economy.js';

const delta = (v, d = 1) => (v == null ? '<span class="dim">—</span>' : `<span class="delta ${cls(v)}">${v > 0 ? icon('up') : v < 0 ? icon('down') : ''}${signed(v, d)}</span>`);

export default function mount(host) {
  const F={q:'',status:'open',scale:'auto',range:0,...ls.get('exFilters',{})};
  if(typeof F.q!=='string')F.q='';
  if(!['open','delisted','all'].includes(F.status))F.status='open';
  if(![0,6,12].includes(F.range)) F.range=0;
  if(!['auto','lin','log'].includes(F.scale)) F.scale='auto';
  const page = createPage(host);
  let vt=null,chart=null,sort={key:'market_cap',dir:-1};
  const $=s=>host.querySelector(s);
  const save = () => ls.set('exFilters', F);

  const columns = [
    { key: 'ticker', label: 'Тикер', width: 78, sort: c => c.ticker, render: c => `<span class="ticker">${esc(c.ticker)}</span>` },
    { key: 'name', label: 'Компания', width: '19%', sort: c => c.name, render: c => `<div class="name-cell"><span class="dot" style="--c:${archColor(c.archetype)}"></span><div><b title="${esc(c.name)}">${esc(c.name)}</b><small>${esc(archRu(c))} · ${esc(cityName(c.city))}</small></div></div>` },
    { key: 'price', label: 'Цена', width: 84, align: 'r', sort: c => c.price, render: c => `<b class="num" style="font-weight:600">${nd(c.price, 2)}</b>` },
    { key: 'change_1m', label: 'Месяц', width: 95, align: 'r', sort: c => c.change_1m, render: c => delta(c.change_1m) },
    { key: 'change_total', label: 'Всего', width: 95, align: 'r', sort: c => c.change_total, render: c => delta(c.change_total, 0) },
    { key: 'spark', label: 'Динамика', width: 110, sortable: false, render: c => !c.spark?.length || c.spark.length<2 ? '<span class="dim">—</span>' : sparkline(c.spark, { w: 88, h: 28, area: false, stroke: 1.5 }) },
    { key: 'market_cap', label: 'Капитализация', width: 142, align: 'r', sort: c => c.market_cap, render: c => `<span class="num">${uahc(c.market_cap)}</span>` },
    { key: 'pe', label: 'P/E', width: 70, align: 'r', sort: c => c.pe, tip: 'Цена / годовая прибыль', render: c => `<span class="num">${c.pe ? nd(c.pe, 1) : '—'}</span>` },
    { key: 'revenue_month', label: 'Выручка', width: 100, align: 'r', sort: c => c.revenue_month, render: c => `<span class="num">${uahc(c.revenue_month)}</span>` },
    { key: 'profit_month', label: 'Прибыль', width: 100, align: 'r', sort: c => c.profit_month, render: c => `<span class="num ${cls(c.profit_month)}">${signedMoney(c.profit_month)}</span>` },
    { key: 'status', label: 'Статус', width: 104, align: 'c', sort: c => (c.status === 'open' ? 1 : 0), render: c => (c.status === 'open' ? '<span class="chip pos">торгуется</span>' : `<span class="chip neg" data-tip="снята ${esc(c.delisted || '')}">снята</span>`) },
  ];

  const filtered = ex => {
    let l = ex.companies;
    if (F.status === 'open') l = l.filter(c => c.status === 'open'); else if (F.status === 'delisted') l = l.filter(c => c.status !== 'open');
    if (F.q.trim()) l = l.map(c => ({ c, s: fuzzyScore(F.q, `${c.name} ${c.ticker} ${archRu(c)}`) })).filter(o => o.s > 0).sort((a, b) => b.s - a.s).map(o => o.c);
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
    if (s.length < 2) { el.innerHTML = '<div class="empty" style="padding:32px"><p>Для графика нужны два месячных значения индекса.</p></div>'; return; }
    const ratio = s[s.length - 1][1] / Math.max(1e-9, Math.min(...s.map(p => p[1])));
    const log = F.scale === 'log' || (F.scale === 'auto' && ratio > 40);
    host.querySelector('#ex-scale-note').textContent = log ? 'логарифмическая шкала' : 'линейная шкала';
    chart = mountLine(el, { points: s.map(p => ({ label: monthYear(p[0]), full: shortDate(p[0]), value: p[1] })), height: innerHeight<800?146:184, color: s[s.length - 1][1] >= s[0][1] ? POS : NEG, log, fmtY: v => compact(v, 0), fmtTip: v => nd(v, 1) });
  };

  const query=debounce(()=>table(R.exchange.value),120);
  function shell(ex){
    const idx=ex.index,mk=ex.market,open=ex.companies.filter(c=>c.status==='open');
    const up=open.filter(c=>c.change_1m>0).length,dn=open.filter(c=>c.change_1m<0).length;
    const flat=open.filter(c=>c.change_1m===0).length;
    const pes=open.map(c=>c.pe).filter(Boolean).sort((a,b)=>a-b),pe=pes.length?pes[pes.length>>1]:null;
    const ready=idx.series?.length>1;
    // Одна и та же строка с нулевым изменением может быть в обоих списках API.
    const gains=(ex.gainers||[]).filter(c=>c.change_1m>0).slice(0,5);
    const losses=(ex.losers||[]).filter(c=>c.change_1m<0).slice(0,5);
    const mover=c=>`<button class="mover" data-c="${c.id}"><span class="ticker">${esc(c.ticker)}</span><span class="nm ellipsis" title="${esc(c.name)}">${esc(c.name)}</span><b class="num">${nd(c.price,2)}</b>${delta(c.change_1m)}</button>`;
    const moves=`<div class="ec-moves">
       <div><h3>Выросли <small class="pos">${nf(up)}</small></h3>${gains.map(mover).join('')||'<p>Нет прироста за месяц</p>'}</div>
       <div><h3>Снизились <small class="neg">${nf(dn)}</small></h3>${losses.map(mover).join('')||'<p>Нет снижения за месяц</p>'}</div>
      </div>`;
    const neutral=flat===open.length&&open.length>0;
    const insight=neutral?'Цена не изменилась ни у одной компании.':!open.length?'Все компании сняты с торгов.':'Пока нет данных о движении цен.';
    const restore=remember(host);
    const oldTop=$('#ex-tbl')?.scrollTop||0;
    host.innerHTML=`<div class="page ec ec-market">
      ${pageHead('Биржа',ruDate(ex.date)+' · Котировки в гривнах обновляются в конце каждого месяца.',`<button class="btn" data-go="business">${icon('business')} Бизнес</button>`)}
      ${note(R.exchange,'Не удалось обновить биржу. Показаны последние котировки.')}
      <div class="ec-board ${ready?'':'ec-young'}">
        <div class="ec-index">
          <div class="ex-level"><span class="name">${esc(idx.name||'AIW')}</span><b class="num">${nd(idx.level,0)}</b>${delta(idx.change_1m)}
            <span class="grow"></span>
            ${segment('ex-range','Период',[[0,'Всё'],[12,'12 мес'],[6,'6 мес']],F.range,!ready)}
            ${segment('ex-scale','Шкала',[['auto','Авто'],['lin','Лин.'],['log','Лог.']],F.scale,!ready)}
          </div>
          <div class="ec-scale"><span>Изменение за месяц</span><span id="ex-scale-note"></span></div>
          <div id="ex-chart" aria-label="Динамика индекса"></div>
        </div>
        <section class="ec-market-info" aria-label="Сводка рынка">
         <div class="ec-market-head"><h3>Капитализация</h3><b>${uahc(mk.market_cap)}</b></div>
         <dl>
           <div><dt>Торгуются</dt><dd>${nf(mk.listed)}</dd></div>
           <div><dt>Сняты с торгов</dt><dd>${nf(mk.delisted)}</dd></div>
           <div><dt>Без изменений</dt><dd>${nf(flat)}</dd></div>
           <div><dt data-tip="Цена / годовая прибыль">Медианный P/E</dt><dd>${pe?nd(pe,1):'—'}</dd></div>
         </dl>
         ${gains.length||losses.length?moves:`<p class="ec-level-note">${insight}</p>`}
        </section>
      </div>
      <div class="filters">
        <h2>Котировки</h2>
        ${search('ex-q',F.q,'Компания, отрасль, тикер','Компания или тикер')}
        ${segment('ex-status','Статус торгов',[['open','Торгуются'],['delisted','Сняты'],['all','Все']],F.status)}
        <button class="ent ec-reset" id="ex-reset">Сбросить</button><span class="grow"></span>
        <span class="count-line" role="status" id="ex-count"></span>
      </div>
      <div id="ex-tbl"></div><div id="ex-sole"></div></div>`;
    vt?.destroy();vt=null;
    drawChart(ex);table(ex);
    $('#ex-tbl').scrollTop=oldTop;
    restore();
  }
  function table(ex){
    const el=$('#ex-tbl');if(!el||!ex)return;
    const list=filtered(ex);
    el.classList.toggle('ec-none',list.length===0);
    $('#ex-count').textContent=`${nf(list.length)} из ${nf(ex.companies.length)}`;
    $('#ex-reset').disabled=!F.q&&F.status==='open';
    const c=list.length===1?list[0]:null;
    el.classList.toggle('single',!!c);
    $('#ex-sole').innerHTML=c?`<div class="ec-issue">
      <div><small>${esc(cityName(c.city))} · ${esc(archRu(c))}</small><h3><button class="ent" data-c="${c.id}">${esc(c.name)}</button></h3></div>
      <div><small>Начало торгов</small><b>${c.listed?esc(shortDate(c.listed)):'—'}</b></div>
      <div><small>Выпуск акций</small><b>${Number.isFinite(c.shares)?nf(c.shares):'—'}</b></div>
      <button class="btn" data-c="${c.id}">О компании</button></div>`:'';
    if(!vt)vt=mountVTable(el,{columns,rows:list,sort,empty:emptyState('exchange','Нет совпадений','Проверьте запрос и статус торгов.','<button class="btn" data-reset-ex>Все компании</button>'),onRow:c=>openCompany(c.id),onSort:v=>{sort=v;}});
    else vt.setRows(list);
  }
  page.on(host,'input',e=>{if(e.target.id==='ex-q'){F.q=e.target.value;save();query();}});
  page.on(host,'click',e=>{
    const b=e.target.closest('button');if(!b||b.disabled)return;
    if(b.id==='ex-reset'||b.hasAttribute('data-reset-ex')){
      query.cancel();F.q='';F.status=b.id==='ex-reset'?'open':'all';save();
      $('#ex-q').value='';pick($('#ex-status'),$('#ex-status [data-v="'+F.status+'"]'));
      table(R.exchange.value);$('#ex-q').focus();return;
    }
    if(!b.dataset.v)return;
    if(b.closest('#ex-status')){F.status=b.dataset.v;pick($('#ex-status'),b);save();table(R.exchange.value);}
    if(b.closest('#ex-range')){F.range=Number(b.dataset.v);pick($('#ex-range'),b);save();drawChart(R.exchange.value);}
    if(b.closest('#ex-scale')){F.scale=b.dataset.v;pick($('#ex-scale'),b);save();drawChart(R.exchange.value);}
  });
  page.cleanup(()=>{query.cancel();chart?.destroy();vt?.destroy();});
  page.watch([R.exchange],()=>{
    const ex=R.exchange.value;
    if(!ex||!ex.companies.length){
      chart?.destroy();chart=null;vt?.destroy();vt=null;
      host.innerHTML=`<div class="page ec">${pageHead('Биржа',ex?ruDate(ex.date):R.exchange.error?'Нет ответа от биржи':'Загружаем котировки…')}
        ${!ex?(R.exchange.error?errorBox(R.exchange,'котировки'):skeletonBlock(260)):
          note(R.exchange,'Показан последний снимок.')+emptyState('exchange','На бирже пока нет компаний','Когда в игре появятся котировки, здесь можно будет сравнить цены и открыть компанию.','<button class="btn" data-go="business">К компаниям</button>')}</div>`;
      return;
    }
    shell(ex);
  });
  R.exchange.ensure();
  return page;
}
