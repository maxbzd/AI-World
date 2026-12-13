import { societyFilters } from '../ui/resident-society.js';
// ОБЗОР: сводка мира — ключевые показатели, индекс, активность, богатые, новости, быстрые переходы.
import { esc, nf, nd, uahc, compact, signed, cls, count, plural, ruDate, monthYear, shortDate, dayMonth, dayKey, addDays } from '../core/util.js';
import { R, state, eventsBuf, watch, bus } from '../core/store.js';
import { pageHead, kpi, skeletonCards, skeletonBlock, errorBox, emptyState, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { sparkline, mountLine, mountColumns, GOLD } from '../charts/svg.js';
import { go } from '../core/router.js';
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

const photos = {kyiv:'kyiv',new_york:'newyork',san_francisco:'sanfrancisco',warsaw:'warsaw',berlin:'berlin',tokyo:'tokyo',london:'london',lisbon:'lisbon'};
function activityLinks(residents) {
  const groups = [
    ['has_plans','Строят планы'],
    ['has_promises','Дали обещание'],
    ['has_projects','Работают вместе'],
    ['has_drafts','Закончили черновик'],
    ...societyFilters
  ];
  const links = groups.map(([key,label]) => {
    const matching = residents.filter(r => r[key] && (r.alive !== false || key === 'has_drafts'));
    if (!matching.length) return '';
    return `<button data-life="${key}"><span>${label}</span>
      <b>${count(matching.length,'житель','жителя','жителей')}</b>
      ${icon('chevR')}</button>`;
  }).join('');
  return links ? `<section class="life-strip" aria-label="Дела жителей">${links}</section>` : '';
}

function places(residents){
  const cities=new Map();
  for(const r of residents)if(r.alive!==false){
    const group=cities.get(r.city)||{id:r.city,n:0,mood:0};
    group.n++;group.mood+=r.body?.mood||0;
    cities.set(r.city,group);
  }
  const favourites=residents.filter(r=>r.observed);
  const tiles=[...cities.values()].sort((a,b)=>b.n-a.n).map(c=>{
    const art=Object.hasOwn(photos,c.id)?'city-'+photos[c.id]:'title';
    return `<button data-place="${esc(c.id)}" class="place-tile" style="--art:url('/menu/art/${art}.jpg')">
    <span>${esc(cityName(c.id))}</span><small>${count(c.n,'житель','жителя','жителей')} · настроение ${Math.round(c.mood/c.n)}</small></button>`;
  }).join('');
  return `${favourites.length?`<div class="follow-strip"><button data-favourites>★ Подписки · ${favourites.length}</button>${favourites.slice(0,12).map(r=>`<button data-r="${r.id}">${avatar(r.name,28,r.alive,true)}${esc(r.name)}<small>${r.alive===false?'Умер':esc(cityName(r.city))}</small></button>`).join('')}</div>`:''}
    ${tiles?`<section class="places"><div><h2>Города</h2><small>Выберите город, чтобы увидеть жителей</small><button class="btn sm" data-go="planet">На карте →</button></div><div class="place-strip">${tiles}</div></section>`:''}`;
}

export default function mount(host) {
  const page = createPage(host);
  let idx = null, act = null;
  const destroyCharts = () => { idx?.destroy(); idx = null; act?.destroy(); act = null; };
  page.cleanup(destroyCharts);
  page.watch([R.world, R.stats, R.exchange, R.news], render);
  page.watch(['events'], () => { if (act) act.update({ data: activityData() }); });
  R.world.ensure(); R.stats.ensure(); R.exchange.ensure(); R.news.ensure();

  function render() {
    destroyCharts();
    const w = R.world.value, st = R.stats.value, ex = R.exchange.value, nw = R.news.value;
    if (!w) {
      host.innerHTML = `<div class="page">${pageHead('Обзор', 'Загружаю мир…')}${R.world.error ? errorBox(R.world, 'мир') : skeletonCards(4) + '<div style="height:16px"></div>' + skeletonBlock(260)}</div>`;
      return;
    }
    const alive = w.residents.filter(r => r.alive !== false).length, dead = w.residents.length - alive;
    const openB = w.businesses.filter(b => b.open).length, closedB = w.businesses.length - openB;
    const idxS = ex?.index?.series || [];
    const cities = new Set(w.residents.map(r => r.city)).size;
    const rich = [...w.residents].filter(r => r.alive !== false).sort((a, b) => b.net_worth_uah - a.net_worth_uah).slice(0, 5);
    const topV = rich[0]?.net_worth_uah || 1;
    const items = nw?.items || [];
    const latest = items.filter(i => i.importance >= 2).slice(0, 6);
    const notable = items.filter(i => i.importance >= 3).slice(0, 5);
    const mood = st?.wellbeing?.mood;

    host.innerHTML = `<div class="page">
      ${pageHead('Обзор', `Мир на <b>${ruDate(w.date)}</b> · ${count(w.residents.length, 'житель', 'жителя', 'жителей')} в ${count(cities, 'городе', 'городах', 'городах')}`, `<button class="btn" id="ov-god">${icon('bolt')}Режим Бога</button><button class="btn primary" id="ov-month">${icon('clock')}Прокрутить месяц</button>`)}
      <div class="grid g5" style="margin-bottom:var(--s-4)">
        ${kpi({ label: 'Население', ic: 'people', value: nf(alive), foot: `<span class="${dead ? 'neg' : 'dim'}">${nf(dead)} ${plural(dead, 'умер', 'умерло', 'умерло')}</span><span class="dim">·</span><span>ср. возраст ${st ? nd(st.population.mean_age, 0) : '—'}</span>` })}
        ${kpi({ label: 'Капитал жителей', ic: 'coin', value: st ? compact(st.wealth.total_uah) : '—', unit: '₴', foot: st ? `<span>медиана ${uahc(st.wealth.median_uah)}</span><span class="dim">·</span><span>Джини ${nd(st.wealth.gini, 2)}</span>` : '' })}
        ${kpi({ label: 'Бизнесы', ic: 'business', value: nf(openB), unit: 'работают', foot: `<span class="${closedB ? 'neg' : 'dim'}">${nf(closedB)} закрыто</span><span class="dim">·</span><span>${st ? nf(st.business.staff) : '—'} ${plural(st?.business.staff || 0, 'работник', 'работника', 'работников')}</span>` })}
        ${kpi({ label: 'Индекс AIW', ic: 'exchange', value: ex?.index ? compact(ex.index.level, 1) : '—', foot: ex?.index ? `<span class="delta ${cls(ex.index.change_1m)}">${signed(ex.index.change_1m)}</span><span class="dim">за месяц</span>` : '<span class="dim">появится после первого месяца</span>', spark: idxS.length > 1 ? sparkline(idxS.map(p => Math.log10(Math.max(p[1], 1))), { w: 84, h: 30 }) : '' })}
        ${kpi({ label: 'Настроение', ic: 'heart', value: mood != null ? nd(mood, 0) : '—', unit: '/ 100', foot: st ? `<span>безработица ${nd(st.income.jobless_share * 100, 1)}%</span>` : '' })}
      </div>
      ${activityLinks(w.residents)}
      ${places(w.residents)}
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
          <div class="card"><div class="card-h"><h3>Самые заметные события</h3></div>
            <div class="card-b news-list compact">${nw ? (notable.length ? notable.map(i => newsItem(i, { compact: true })).join('') : '<div class="dim" style="padding:8px 0">Событий высшей важности пока не было.</div>') : '<span class="skel block"></span>'}</div></div>
          <div class="card"><div class="card-h"><h3>Быстрые переходы</h3></div>
            <div class="card-b short-grid">${SHORTCUTS.map(([id, ic, t, d]) => `<button class="shortcut" data-go="${id}">${icon(ic)}<span><b>${t}</b><small>${d}</small></span></button>`).join('')}</div></div>
        </div>
      </div>
    </div>`;
    host.querySelectorAll('[data-place],[data-favourites],[data-life]').forEach(b=>b.onclick=()=>{
      ls.set('peopleFilters',{...ls.get('peopleFilters',{}),q:'',age:'',prof:'',city:b.dataset.place||'',status:b.dataset.life||(b.hasAttribute('data-favourites')?'watch':'alive'),view:'cards'});
      go('people');
    });
    host.querySelector('#ov-god').onclick = () => openGod({});
    host.querySelector('#ov-month').onclick = () => runWorld('month');
    const ie = host.querySelector('#ov-idx');
    if (ie) idx = mountLine(ie, { points: idxS.map(p => ({ label: monthYear(p[0]), full: shortDate(p[0]), value: p[1] })), height: 190, color: GOLD, log: idxS.length > 3 && idxS[idxS.length - 1][1] / idxS[0][1] > 40, fmtY: v => compact(v, 0), fmtTip: v => nd(v, 0) });
    act = mountColumns(host.querySelector('#ov-act'), { data: activityData(), height: 130, color: GOLD, fmt: v => nf(v) + ' событий' });
  }
  return page;
}
void watch; void bus; void state;
