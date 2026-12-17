// БИЗНЕСЫ: сводка, таблица и карточки; клик открывает карточку компании.
import { esc, nf, uahc, ls, debounce, fuzzyScore, shortDate, ruDate, signedMoney, cls } from '../core/util.js';
import { R } from '../core/store.js';
import { archName, archRu, archColor, distName, cityName, avatar } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { mountVTable } from '../ui/vtable.js';
import { openCompany } from '../core/router.js';
import { sparkline } from '../charts/svg.js';
import { SX, loadHistory } from '../core/social.js';
import { search,segment,pick,remember,note } from '../ui/economy.js';

const initial = () => ({ q:'',status:'open',arch:'',view:innerWidth<=720?'cards':'table' });

export default function mount(host) {
  const F = {...initial(),...ls.get('bizFilters',{})};
  if(typeof F.q!=='string')F.q='';
  if(!['open','closed','seek','all'].includes(F.status))F.status='open';
  if(!['table','cards'].includes(F.view))F.view='table';
  const page = createPage(host, { fill: true });
  let vt = null, rows = [], shown=48, sort={key:"rev",dir:-1}, version=-1;
  const save = () => ls.set('bizFilters', F);

  function rowsOf() {
    const w = R.world.value, ex = R.exchange.value;
    return w.businesses.map(b => {
      const c = ex?._by.get(b.id);
      return { b, id: b.id, name: b.name, open: b.open, arch: b.archetype, archRu: archRu(b), owner: b.owner_name || '', staff: (b.employees || []).length, target: b.target_staff, cash: b.cash_uah, rev: b.revenue_last_uah, profit: b.profit_last_uah, rep: b.reputation, seeking: !!b.seeking_funding, ticker: c?.ticker || '', price: c?.price ?? null, ch: c?.change_1m ?? null, spark: c?.spark || [], district: b.district, founded: b.founded, closed: b.closed, hay: `${b.name} ${b.owner_name || ''} ${archName(b.archetype)} ${cityName(b.city)} ${c?.ticker || ''}` };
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
    { key: 'name', label: 'Компания', width: '21%', sort: x => x.name, render: x => `<div class="name-cell"><span class="dot" style="--c:${archColor(x.arch)}"></span><div><b title="${esc(x.name)}">${esc(x.name)}</b><small title="${esc(distName(x.district))}">${esc(cityName(x.b.city))} · ${esc(x.archRu)}</small></div></div>` },
    { key: 'ticker', label: 'Тикер', width: 74, sort: x => x.ticker, render: x => (x.ticker ? `<span class="ticker">${esc(x.ticker)}</span>` : '<span class="dim">—</span>') },
    { key: 'owner', label: 'Владелец', width: '15%', sort: x => x.owner, render: x => (x.b.owner != null ? `<button class="ent" title="${esc(x.owner)}" data-r="${x.b.owner}">${esc(x.owner)}</button>` : '—') },
    { key: 'staff', label: 'Штат', width: 72, align: 'r', sort: x => x.staff, render: x => `<span class="num">${x.staff}<span class="dim"> / ${x.target ?? '—'}</span></span>` },
    { key: 'rev', label: 'Выручка', width: 112, align: 'r', sort: x => x.rev, render: x => `<span class="num">${uahc(x.rev)}</span>` },
    { key: 'profit', label: 'Прибыль', width: 112, align: 'r', sort: x => x.profit, render: x => `<span class="num ${cls(x.profit)}">${signedMoney(x.profit)}</span>` },
    { key: 'cash', label: 'Касса', width: 96, align: 'r', sort: x => x.cash, render: x => `<span class="num">${uahc(x.cash)}</span>` },
    { key: 'rep', label: 'Репутация', width: 112, sort: x => x.rep, render: x => `<span class="mood-cell" style="width:82px"><span class="meter" style="--v:${x.rep};--c:${archColor(x.arch)}"><i></i></span><b class="num">${Math.round(x.rep)}</b></span>` },
    { key: 'status', label: 'Статус', width: 132, align: 'c', sort: x => (x.open ? 1 : 0), render: x => (x.open ? (x.seeking ? '<span class="chip gold">Ищет инвестора</span>' : '<span class="chip pos">работает</span>') : '<span class="chip neg">закрыт</span>') },
  ];

  const $=s=>host.querySelector(s);
  const query=debounce(()=>{shown=48;body();},120);
  function render(){
    const w=R.world.value;
    if(!w){
      host.innerHTML=`<div class="page ec">${pageHead('Бизнес',R.world.error?'Нет ответа о компаниях':'Загружаем компании…')}${R.world.error?errorBox(R.world,'компании'):skeletonRows(6)}</div>`;
      return;
    }
    const maps = w.maps_available && w.world_id ? `<a class="btn" href="./maps.html?world=${encodeURIComponent(w.world_id)}">Карта мест</a>` : '';
    if(!w.businesses.length){
      vt?.destroy();vt=null;version=-1;
      host.innerHTML=`<div class="page ec">${pageHead('Бизнес',ruDate(w.date),maps)}${note(R.world,'Мир не обновился. Показан последний снимок.') }${emptyState('business','В мире пока нет компаний','Здесь появятся компании, когда жители откроют своё дело.','<button class="btn" data-go="people">К жителям</button>')}</div>`;
      return;
    }
    const old=$('#bz-body');
    if(old && version===R.world.version){notices();body();return;}
    const restore=remember(host);
    const taken=w.businesses.filter(b=>b.open),closed=w.businesses.length-taken.length;
    const archs=[...new Set(w.businesses.map(b=>b.archetype))].sort((a,b)=>archName(a).localeCompare(archName(b),'ru'));
    if(F.arch&&!archs.includes(F.arch)) F.arch='';
    const staff=taken.reduce((s,b)=>s+(b.employees||[]).length,0);
    const planned=taken.reduce((s,b)=>s+(b.target_staff||0),0);
    const rev=taken.reduce((s,b)=>s+b.revenue_last_uah,0);
    const profit=taken.reduce((s,b)=>s+b.profit_last_uah,0);
    const seeking=taken.filter(b=>b.seeking_funding).length;
    const position=$('.tbl-wrap,.cards-scroll')?.scrollTop||0;
    const act=`${maps}<button class="btn" data-go="exchange">${icon('exchange')} Биржа</button>`;
    host.innerHTML=`<div class="page fit ec ec-business">
      ${pageHead('Бизнес',ruDate(w.date)+' · Сводка по действующим компаниям',act)}
      <div id="bz-notices"></div>
      <div class="ec-totals">
        <div><small>Работают</small><b>${nf(taken.length)}</b><em>Закрыто: ${nf(closed)}</em></div>
        <div><small>Занятые места</small><b>${nf(staff)} <i>из ${nf(planned)}</i></b></div>
        <div><small>Выручка за месяц</small><b>${uahc(rev)}</b></div>
        <div><small>Прибыль за месяц</small><b class="${cls(profit)}">${signedMoney(profit)}</b></div>
      </div>
      <div class="filters">
       ${search('bz-q',F.q,'Компания, город, владелец, тикер','Компания или город')}
       <select class="select" id="bz-arch" aria-label="Отрасль">
        <option value="">Все отрасли</option>${archs.map(a=>`<option value="${esc(a)}" ${F.arch===a?'selected':''}>${esc(archName(a))}</option>`).join('')}
       </select>
       ${segment('bz-status','Статус компании',[['open','Работают'],['seek','Ищут инвестора · '+nf(seeking)],['closed','Закрытые'],['all','Все']],F.status)}
       <button class="ent ec-reset" id="bz-reset">Сбросить</button>
       <span class="grow"></span><span class="count-line" id="bz-count" role="status"></span>
       <div class="seg" id="bz-view" role="group" aria-label="Вид компаний">${[['table','Таблица','list'],['cards','Карточки','grid']].map(([v,l,ic])=>`<button data-v="${v}" class="${v===F.view?'on':''}" aria-pressed="${v===F.view}" aria-label="${l}" data-tip="${l}">${icon(ic)}</button>`).join('')}</div>
      </div>
      <div id="bz-body"></div></div>`;
    version=R.world.version;
    notices();body(true);restore();
    const scroller=$('.tbl-wrap,.cards-scroll');if(scroller)scroller.scrollTop=position;
  }
  function notices(){
    $('#bz-notices').innerHTML=note(R.world,'Данные компаний устарели.')+note(R.exchange,R.exchange.value?'Котировки не обновились.':'Биржа недоступна. Цены и тикеры не получены.');
  }
  // Один результат не оставляет пол-экрана пустой таблицы. Только реальные связи.
  function team(x) {
    const b=x.b,w=R.world.value;
    const employees=(b.employees||[]).map(item=>w._by.get(item?.id??item)).filter(Boolean);
    const name=x.owner||w._by.get(b.owner)?.name;
    const person=(id,label)=>`<button data-r="${id}" class="ec-person">${avatar(label,36)}<b>${esc(label)}</b></button>`;
    const more=x.staff-Math.min(2,employees.length);
    const vacancy=x.open?Math.max(0,(x.target??0)-x.staff):0;
    return `<section class="ec-team" aria-label="Команда">
      <div><small>Владелец</small>${b.owner!=null&&name?person(b.owner,name):'<span>Нет сведений</span>'}</div>
      <div class="ec-link"><span></span></div>
      <div class="ec-origin"><small>${esc(cityName(b.city))} · ${esc(distName(b.district))}</small>
       <h3><button data-c="${b.id}" class="ent">${esc(b.name)}</button></h3>
       <span>${b.founded?'Основана '+esc(shortDate(b.founded)):esc(x.archRu)}${b.closed?' · закрыта '+esc(shortDate(b.closed)):''}</span>
      </div>
      <div class="ec-link"><span></span></div>
      <div><small>Команда · ${nf(x.staff)}${x.target!=null?' из '+nf(x.target):''}</small>
       <div class="ec-members">${employees.slice(0,2).map(e=>person(e.id,e.name)).join('')}
       ${more?`<button class="ent" data-c="${b.id}">Ещё ${nf(more)} в карточке</button>`:!x.staff?'<b>Сотрудников нет</b>':''}</div>
       ${vacancy?`<span>Незаполненных мест по плану: ${nf(vacancy)}</span>`:''}</div>
    </section>`;
  }
  function body(rebuild=false) {
    const el=$('#bz-body');if(!el)return;
    rows=rowsOf();
    const list=filtered();
    $('#bz-count').textContent=`${nf(list.length)} из ${nf(rows.length)}`;
    const empty=emptyState('business','Нет совпадений','Компании есть, но ни одна не подходит под выбранные условия.','<button class="btn" data-reset-bz>Показать все</button>');
    const reset=$('#bz-reset');
    reset.disabled=!F.q&&!F.arch&&F.status==='open';
    const detail=list.length===1;
    if(detail!==el.classList.contains('single'))rebuild=true;
    el.classList.toggle('single',detail);
    if(F.view==='table'){
      if(rebuild||!vt){
        vt?.destroy();
        el.innerHTML='<div id="bz-tbl"></div>';
        vt=mountVTable($('#bz-tbl'),{columns,rows:list,sort,empty,onRow:x=>openCompany(x.id),onSort:v=>{sort=v;}});
      }else vt.setRows(list);
      el.querySelector('.ec-team')?.remove();
      if(detail)el.insertAdjacentHTML('beforeend',team(list[0]));
      return;
    }
    vt?.destroy();vt=null;
    const top=$('.cards-scroll')?.scrollTop||0;
    const sorted=[...list].sort((a,b)=>b.rev-a.rev);
    el.innerHTML=`<div class="cards-scroll">${detail?team(list[0]):''}${sorted.length?`<div class="bcards">${sorted.slice(0,shown).map(card).join('')}</div>`:empty}
      ${sorted.length>shown?`<button class="btn ec-more" id="bz-more">Ещё ${nf(Math.min(48,sorted.length-shown))} из ${nf(sorted.length-shown)}</button>`:''}</div>`;
    $('.cards-scroll').scrollTop=top;
  }
  function card(x) {
    const quote=x.spark.length>1;
    const portion=x.target>0?Math.max(0,Math.min(1,x.staff/x.target)):0;
    const series=quote?x.spark:(SX.monthly.get(x.id)||[]).map(m=>m.rev);
    return `<article class="card bcard${x.open?'':' closed'}" style="--industry:${archColor(x.arch)}">
      <div class="bh"><span class="dot" style="--c:${archColor(x.arch)}"></span>${esc(x.archRu)}
        ${x.ticker?`<span class="ticker">${esc(x.ticker)}</span>`:''}
        ${!x.open?'<span class="chip neg">Закрыта</span>':x.seeking?'<span class="chip gold">Ищет инвестора</span>':''}
      </div>
      <h4><button class="ent" title="${esc(x.name)}" data-c="${x.id}" data-card="${x.id}">${esc(x.name)}</button></h4>
      <div class="meta">${x.b.owner!=null?`<button class="ent" data-r="${x.b.owner}">${avatar(x.owner,24)}${esc(x.owner)}</button>`:'Владелец неизвестен'} · <span title="${esc(distName(x.district))}">${esc(cityName(x.b.city))}</span> · с ${esc(shortDate(x.founded))}</div>
      <div class="grid4"><div><small>Штат</small><b>${x.staff} / ${x.target??'—'}</b>${x.target>0?`<span class="ec-staff"><i style="width:${100*portion}%"></i></span>`:''}</div><div><small>Касса</small><b>${uahc(x.cash)}</b></div><div><small>Выручка</small><b>${uahc(x.rev)}</b></div><div><small>Прибыль</small><b class="${cls(x.profit)}">${signedMoney(x.profit)}</b></div></div>
      <div class="row ec-series">${series.length>1?`<span>${quote?'Цена':'Выручка'}</span>${sparkline(series,{w:106,h:30})}`:'<span>Динамики пока нет</span>'}
        ${x.price!=null?`<b class="num">${x.price.toFixed(2).replace('.',',')} ₴</b>`:''}
        ${x.ch!=null?`<span class="${cls(x.ch)}">${x.ch>0?'+':''}${x.ch.toFixed(1).replace('.',',')}%</span>`:''}
      </div></article>`;
  }
  page.on(host,'input',e=>{if(e.target.id==='bz-q'){F.q=e.target.value;save();query();}});
  page.on(host,'change',e=>{if(e.target.id==='bz-arch'){F.arch=e.target.value;shown=48;save();body();}});
  page.on(host,'click',e=>{
    const b=e.target.closest('button');
    if(!b){
      const card=e.target.closest('.bcard');
      if(card)openCompany(Number(card.querySelector('[data-card]').dataset.card));
      return;
    }
    if(b.closest('#bz-status')){F.status=b.dataset.v;shown=48;pick($('#bz-status'),b);save();body();}
    if(b.closest('#bz-view')){F.view=b.dataset.v;pick($('#bz-view'),b);save();body(true);}
    if(b.id==='bz-more'){const next=shown;shown+=48;body();host.querySelectorAll('[data-card]')[next]?.focus();}
    if(b.id==='bz-reset'||b.hasAttribute('data-reset-bz')){
      query.cancel();F.arch=F.q='';F.status=b.id==='bz-reset'?'open':'all';shown=48;
      $('#bz-arch').value=$('#bz-q').value='';pick($('#bz-status'),$('#bz-status [data-v="'+F.status+'"]'));save();body();$('#bz-q').focus();
    }
  });
  page.cleanup(()=>{query.cancel();vt?.destroy();});
  page.watch([R.world,R.exchange],render);
  R.world.ensure();R.exchange.ensure();loadHistory();
  return page;
}
