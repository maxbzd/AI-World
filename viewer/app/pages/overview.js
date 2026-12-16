import { archiveNews } from './overview/stories.js';
import mountChronicle from './chronicle.js';
import { mountPopulation } from '../ui/population.js';
import { mountSceneLines } from './scene-lines.js';
// ОБЗОР: сводка мира — ключевые показатели, индекс, активность, богатые, новости, быстрые переходы.
import { esc, nf, nd, uahc, compact, signed, cls, count, plural, ruDate, monthYear, shortDate, dayMonth, dayKey, addDays } from '../core/util.js';
import { R, resident, state, eventsBuf, watch, bus } from '../core/store.js';
import { pageHead, kpi, skeletonCards, skeletonBlock, errorBox, emptyState, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { sparkline, mountLine, mountColumns, GOLD } from '../charts/svg.js';
import { go, openResident } from '../core/router.js';
import { ls } from '../core/util.js';
import { avatar, profName, profOf, cityName } from '../core/dict.js';
import { newsItem } from '../ui/news-item.js';
import { openGod } from '../ui/god.js';
import { runWorld } from '../core/live.js';

const NOISE = new Set(['payday', 'living_costs', 'effects', 'consumption', 'quotes', 'business_monthly', 'world_created']);
const SHORTCUTS = [
  ['people', 'people', 'Люди', 'Каталог жителей: поиск, фильтры, досье'],
  ['rankings', 'rankings', 'Рейтинги', 'Forbes-список и 30+ рейтингов мира'],
  ['exchange', 'exchange', 'Биржа', 'Котировки компаний и индекс AIW'],
  ['news', 'news', 'Новости', 'Что происходит в мире прямо сейчас'],
  ['social', 'social', 'Соцсеть', 'Посты, блогеры, вирусные записи'],
  ['stats', 'stats', 'Статистика', 'Население, богатство, миграция'],
];

function activityData() {
  const w = R.world.value, last = w?.date; if (!last) return [];
  const days = 30, from = addDays(last.slice(0, 10), -(days - 1));
  const m = new Map();
  for (const e of eventsBuf.list) { if (NOISE.has(e.kind) || e.kind === 'reflected') continue; const k = dayKey(e.date); if (k >= from && k <= last.slice(0, 10)) m.set(k, (m.get(k) || 0) + 1); }
  const out = [];
  for (let i = 0; i < days; i++) { const k = addDays(from, i); out.push({ label: dayMonth(k), full: shortDate(k), value: m.get(k) || 0 }); }
  return out;
}

function places(residents){
  const cities=new Map();
  for(const r of residents)if(r.alive!==false){
    const group=cities.get(r.city)||{id:r.city,n:0,mood:0,samples:0};
    group.n++;
    if (Number.isFinite(r.body?.mood)) { group.mood+=r.body.mood; group.samples++; }
    cities.set(r.city,group);
  }
  const favourites=residents.filter(r=>r.observed);
  const tiles=[...cities.values()].sort((a,b)=>b.n-a.n).map(c=>{
    const mood=c.samples?Math.round(c.mood/c.samples):null;
    return `<button data-place="${esc(c.id)}" class="place-tile">
    <span>${esc(cityName(c.id))}</span><small>${count(c.n,'житель','жителя','жителей')}</small>
    ${mood==null?'':`<small class="place-mood">Настроение <b>${mood}</b></small>`}</button>`;
  }).join('');
  return `${favourites.length?`<div class="follow-strip"><button data-favourites>★ Подписки · ${favourites.length}</button>${favourites.slice(0,12).map(r=>`<button data-r="${r.id}">${avatar(r.name,28,r.alive,true)}${esc(r.name)}<small>${r.alive===false?'Умер':esc(cityName(r.city))}</small></button>`).join('')}</div>`:''}
    ${tiles?`<section class="places"><div><h2>Города</h2><small>Выберите город, чтобы увидеть жителей</small><button class="btn sm" data-go="planet">На карте →</button></div><div class="place-strip">${tiles}</div></section>`:''}`;
}

export default function mount(host) {
  const page = createPage(host);
  const brief = document.createElement('div');
  brief.className = 'page scene-brief';
  brief.innerHTML = '<div data-scene-head></div><div class="scene-surface"><div id="overview-population"></div><div data-scene-lines></div><div class="scene-locations"></div></div><section data-chronicle aria-label="Хроника событий"></section>';
  const head = brief.querySelector('[data-scene-head]');
  const stage = mountSceneLines(brief.querySelector('[data-scene-lines]'));
  const rest = document.createElement('div');
  host.replaceChildren(brief, rest);
  // Keep the reading position and expanded sources independent of the live scene.
  const chronicle = mountChronicle(brief.querySelector('[data-chronicle]'));
  page.cleanup(() => chronicle.destroy());
  let idx = null, act = null, openLedger = false;
  function peopleFilter({status='alive',city=''}) {
    ls.set('peopleFilters',{...ls.get('peopleFilters',{}),q:'',age:'',prof:'',city,status,view:'cards'});
    go('people');
  }
  const population=mountPopulation(brief.querySelector('#overview-population'),{goPeople:peopleFilter});
  page.cleanup(()=>population.destroy());
  page.on(brief, 'click', e=>{
    const a=e.target.closest('[data-scene-open]');
    if (a && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey && e.button===0) {
      e.preventDefault();
      const id=Number(a.dataset.sceneOpen);
      if (!resident(id) || resident(id).alive===false) { stage.refresh(); return; }
      openResident(id,{params:{scene:a.dataset.sceneWhere,line:a.dataset.sceneLine,owner:id}});
      return;
    }
    const feed=e.target.closest('[data-scene-feed]');
    if (feed) {
      ls.set('newsFilters',{...ls.get('newsFilters',{}), mode:feed.dataset.sceneFeed});
      go('news');
      return;
    }
    const b=e.target.closest('[data-scene-filter]');
    if (b) peopleFilter({status:b.dataset.sceneFilter});
  });
  page.cleanup(bus.on('route', ({route,prev})=>{
    const from = prev?.params;
    if (prev?.page === 'overview' && route.page === 'overview' && prev.r != null && route.r == null &&
         ['promise','project'].includes(from?.scene)) stage.focus(from.scene+':'+from.line);
  }));
  page.cleanup(()=>stage.destroy());
  const destroyCharts = () => { idx?.destroy(); idx = null; act?.destroy(); act = null; };
  page.cleanup(destroyCharts);
  page.watch([R.world, R.stats, R.exchange, R.news], render);
  page.watch(['events'], () => { if (act) act.update({ data: activityData() }); stage.refresh(); });
  page.cleanup(bus.on('run', ()=>stage.refresh()));
  R.stats.ensure(); R.exchange.ensure();

  function render() {
    destroyCharts();
    const w = R.world.value, st = R.stats.value, ex = R.exchange.value, nw = R.news.value;
    if (!w) {
      brief.hidden = true;
      rest.innerHTML = `<div class="page">${pageHead('Сцена', R.world.error ? 'Нет связи с миром' : 'Загружаю мир…')}${R.world.error ? errorBox(R.world, 'мир') : skeletonCards(4) + '<div style="height:16px"></div>' + skeletonBlock(260)}</div>`;
      return;
    }
    const alive = w.residents.filter(r => r.alive !== false).length, dead = w.residents.length - alive;
    const openB = w.businesses.filter(b => b.open).length, closedB = w.businesses.length - openB;
    const idxS = ex?.index?.series || [];
    const cities = new Set(w.residents.filter(r => r.alive !== false && r.city).map(r => r.city)).size;
    const rich = [...w.residents].filter(r => r.alive !== false).sort((a, b) => b.net_worth_uah - a.net_worth_uah).slice(0, 5);
    const topV = rich[0]?.net_worth_uah || 1;
    const seenIds = new Set();
    const items = archiveNews(w,nw).filter(i=>{
      if (i.id == null) return true;
      const key=String(i.id);
      if (seenIds.has(key)) return false;
      seenIds.add(key); return true;
    });
    const latest = items.filter(i => i.importance >= 2).slice(0, 6);
    const prefix = new Set(latest);
    const notable = items.filter(i => i.importance >= 3 && !prefix.has(i)).slice(0, 5);
    const mood = st?.wellbeing?.mood;

    brief.hidden = false;
    let label = esc(ruDate(w.date))+' · '+count(alive,'житель','жителя','жителей')+' · '+count(cities,'город','города','городов');
    if (w.transit) {
      const { terms, start, stopped } = w.transit;
      const end = start + terms.days * 1440;
      const status = stopped == null ? 'билет и время ' + (terms.percent > 0 ? '+' : '') + terms.percent + '% · ещё ' +
        Math.ceil((end - w.now_minutes) / 1440) + ' дн.' : (stopped < end ? 'отменено' : 'срок истёк');
      label += ' · Ветка Б · ' + esc(cityName(terms.city)) + ' · ' + esc(status);
    }
    if (head.dataset.label!==label) { head.dataset.label=label; head.innerHTML=pageHead('Сцена',label); }
    population.set(w);
    stage.set(w,{error:R.world.error});
    const summary = rest.querySelector('.scene-ledger>summary:focus');
    openLedger = rest.querySelector('.scene-ledger')?.open ?? openLedger;
    const locations = brief.querySelector('.scene-locations');
    locations.innerHTML = places(w.residents);
    rest.innerHTML = `<div class="page scene-rest">
      <details class="scene-ledger"${openLedger?' open':''}>
      <summary>Сводки мира и архив новостей</summary>
      <div class="row" style="margin-bottom:var(--s-4)">
        <button class="btn" id="ledger-god">${icon('bolt')}Режим Бога</button>
        <button class="btn" id="ledger-month">${icon('clock')}Прокрутить месяц</button>
      </div>
      <div class="grid g5" style="margin-bottom:var(--s-4)">
        ${kpi({ label: 'Население', ic: 'people', value: nf(alive), foot: `<span class="${dead ? 'neg' : 'dim'}">${nf(dead)} ${plural(dead, 'умер', 'умерло', 'умерло')}</span><span class="dim">·</span><span>ср. возраст ${st ? nd(st.population.mean_age, 0) : '—'}</span>` })}
        ${kpi({ label: 'Капитал жителей', ic: 'coin', value: st ? compact(st.wealth.total_uah) : '—', unit: '₴', foot: st ? `<span>медиана ${uahc(st.wealth.median_uah)}</span><span class="dim">·</span><span>Джини ${nd(st.wealth.gini, 2)}</span>` : '' })}
        ${kpi({ label: 'Бизнесы', ic: 'business', value: nf(openB), unit: 'работают', foot: `<span class="${closedB ? 'neg' : 'dim'}">${nf(closedB)} закрыто</span><span class="dim">·</span><span>${st ? nf(st.business.staff) : '—'} ${plural(st?.business.staff || 0, 'работник', 'работника', 'работников')}</span>` })}
        ${kpi({ label: 'Индекс AIW', ic: 'exchange', value: ex?.index ? compact(ex.index.level, 1) : '—', foot: ex?.index ? `<span class="delta ${cls(ex.index.change_1m)}">${signed(ex.index.change_1m)}</span><span class="dim">за месяц</span>` : '<span class="dim">появится после первого месяца</span>', spark: idxS.length > 1 ? sparkline(idxS.map(p => Math.log10(Math.max(p[1], 1))), { w: 84, h: 30 }) : '' })}
        ${kpi({ label: 'Настроение', ic: 'heart', value: mood != null ? nd(mood, 0) : '—', unit: '/ 100', foot: st ? `<span>безработица ${nd(st.income.jobless_share * 100, 1)}%</span>` : '' })}
      </div>
      <div class="grid g-main">
        <div class="stack">
          <div class="card"><div class="card-h"><h3>Индекс AIW</h3><span class="sub">${idxS.length ? `${monthYear(idxS[0][0])} — ${monthYear(idxS[idxS.length - 1][0])}` : ''}</span><span class="grow"></span><button class="btn sm ghost" data-go="exchange">Открыть биржу ${icon('chevR')}</button></div>
            <div class="card-b" style="padding-top:8px">${idxS.length > 1 ? '<div id="ov-idx"></div>' : emptyState('exchange', 'Котировки появятся после первого месяца', 'Биржа обновляется раз в месяц мира. Нажмите «Прокрутить месяц» — компании получат цены и появится индекс.')}</div></div>
          <div class="card"><div class="card-h"><h3>Активность по дням</h3><span class="sub">значимых событий в мире за последние 30 дней</span></div>
            <div class="card-b" style="padding-top:8px"><div id="ov-act"></div></div></div>
          <div class="card"><div class="card-h"><h3>Последние новости</h3><span class="grow"></span><button class="btn sm ghost" data-go="news">Все новости ${icon('chevR')}</button></div>
            <div class="card-b news-list compact">${nw ? (latest.length ? latest.map(i => newsItem(i, { compact: true })).join('') : emptyState('news', 'Пока тихо', 'Важных новостей нет. Прокрутите время вперёд — в мире начнут происходить события.')) : (R.news.error ? errorBox(R.news, 'новости') : '<span class="skel block"></span>')}</div></div>
        </div>
        <div class="stack">
          <div class="card"><div class="card-h"><h3>Самые богатые</h3><span class="grow"></span><button class="btn sm ghost" data-go="rankings">Рейтинги ${icon('chevR')}</button></div>
            <div class="card-b" style="padding-top:8px">${rich.map((r, i) => `<button class="rich" data-r="${r.id}"><span class="place">${i + 1}</span>${avatar(r.name, 32, true)}<span class="grow"><b class="ellipsis" style="display:block">${esc(r.name)}</b><small class="dim">${esc(profOf(r.profession, r.age))}</small></span><span class="right"><b class="num gold">${uahc(r.net_worth_uah)}</b><i class="rbar"><em style="width:${(r.net_worth_uah / topV * 100).toFixed(0)}%"></em></i></span></button>`).join('') || emptyState('people', 'Жителей пока нет')}</div></div>
          ${notable.length?`<div class="card"><div class="card-h"><h3>Другие заметные события</h3></div>
            <div class="card-b news-list compact">${notable.map(i=>newsItem(i,{compact:true})).join('')}</div></div>`:''}
          <div class="card"><div class="card-h"><h3>Быстрые переходы</h3></div>
            <div class="card-b short-grid">${SHORTCUTS.map(([id, ic, t, d]) => `<button class="shortcut" data-go="${id}">${icon(ic)}<span><b>${t}</b><small>${d}</small></span></button>`).join('')}</div></div>
        </div>
      </div>
    </details></div>`;
    if (summary) rest.querySelector('.scene-ledger>summary').focus({preventScroll:true});
    locations.querySelectorAll('[data-place],[data-favourites]').forEach(b=>b.onclick=()=>{
      peopleFilter({city:b.dataset.place||'', status:b.hasAttribute('data-favourites')?'watch':'alive'});
    });
    host.querySelector('#ledger-god').onclick = () => openGod({});
    host.querySelector('#ledger-month').onclick = () => runWorld('month');
    const ie = host.querySelector('#ov-idx');
    if (ie) idx = mountLine(ie, { points: idxS.map(p => ({ label: monthYear(p[0]), full: shortDate(p[0]), value: p[1] })), height: 190, color: GOLD, log: idxS.length > 3 && idxS[idxS.length - 1][1] / idxS[0][1] > 40, fmtY: v => compact(v, 0), fmtTip: v => nd(v, 0) });
    act = mountColumns(host.querySelector('#ov-act'), { data: activityData(), height: 130, color: GOLD, fmt: v => nf(v) + ' событий' });
  }
  return page;
}
void watch; void bus; void state;
