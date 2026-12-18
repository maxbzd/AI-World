import { languageMode, message, counted, integer, worth, worldDate, cashDisplay, city, district, job, searchFields, score } from '../language/locale.js';
import { societyFilters } from '../ui/resident-society.js';
// ЛЮДИ: поиск, фильтры, сортировка; таблица (виртуализированная) и карточки.
import { esc, nf, uahc, ls, debounce, fuzzyScore } from '../core/util.js';
import { R, bus } from '../core/store.js';
import { lifeTerms } from '../ui/resident-terms.js';
import { cityName, distName, profName, profOf, avatar } from '../core/dict.js';
import { pageHead, emptyState, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { mountVTable } from '../ui/vtable.js';
import { openResident } from '../core/router.js';
import { openGod } from '../ui/god.js';

const AGES = [['','anyAge'],['0-17','childAge'],['18-200','adultAge'],['0-24','under25'],['25-39',null],['40-59',null],['60-200','over60']];
const SORTS = ['nw','name','age','followers','mood','ties'];
const moodColor = m => `hsl(${Math.round(Math.max(0, Math.min(100, m)) * 1.54)} 58% 68%)`;

function rowsOf(w, mode) {
  const on=mode!=='off';
  return w.residents.map(r => ({
    r, id: r.id, name: r.name, age: r.age, alive: r.alive !== false, city: r.city, cityRu: on?city(mode,r.city):cityName(r.city), prof: r.profession || '', profRu: on?job(mode,r.profession,r.age):profOf(r.profession, r.age),
    nw: Number.isFinite(r.net_worth_uah)?r.net_worth_uah:null, mood: Number.isFinite(r.body?.mood)?r.body.mood:null, followers: Number.isSafeInteger(r.followers)?r.followers:null, ties: Array.isArray(r.relations)?r.relations.length:null, district: r.district,
    fields: on?searchFields(r):null,
    hay: `${r.name} ${profOf(r.profession, r.age)} ${r.profession || ''} ${cityName(r.city)} ${r.id}`,
  }));
}

export default function mount(host) {
  let mode = languageMode(ls.get('peopleLanguage', 'off'));
  const on=()=>mode!=='off', lang=()=>mode==='uk'?'uk':'ru', t=(key,args)=>message(lang(),key,args);
  const n=x=>integer(lang(),x), cityLabel=id=>on()?city(lang(),id):cityName(id), jobLabel=id=>on()?job(lang(),id):profName(id), distLabel=id=>on()?district(lang(),id):distName(id);
  const F = { q: '', city: '', prof: '', status: 'all', age: '', view: innerWidth<=720?'cards':'table', sort: { key: 'nw', dir: -1 } };
  const page = createPage(host, { fill: true });
  const cached=ls.get('peopleFilters',{}); // Ignore damaged settings rather than persisting them.
  for(const key of ['q','city','prof','age','status']) if(typeof cached?.[key]==='string') F[key]=cached[key];
  if(['table','cards'].includes(cached?.view))F.view=cached.view;
  if(cached?.sort&&[1,-1].includes(cached.sort.dir)) F.sort={key:cached.sort.key,dir:cached.sort.dir};
  if (!F.sort || !SORTS.includes(F.sort.key)) F.sort={key:'nw',dir:-1};
  let vt = null, all = [], shown = [], max = 1, cardsN = 60;
  const save = () => ls.set('peopleFilters', F);

  function apply() {
    let list = all;
    if (F.status === 'watch') list = list.filter(x=>x.r.observed); else if (F.status === 'alive') list = list.filter(x => x.alive); else if (F.status === 'dead') list = list.filter(x => !x.alive);
    if (['has_plans','has_promises','has_projects','has_drafts'].includes(F.status) || societyFilters.some(([key]) => key === F.status)) {
      list = list.filter(x => x.r[F.status] && (x.alive || F.status === 'has_drafts'));
    }
    if (F.city) list = list.filter(x => x.city === F.city);
    if (F.prof) list = list.filter(x => x.prof === F.prof);
    if (F.age) { const [a, b] = F.age.split('-').map(Number); list = list.filter(x => x.age >= a && x.age <= b); }
    if (F.q.trim()) { const q = F.q.trim(); list = list.map(x => ({ x, s: on()?score(q,x.fields):fuzzyScore(q,x.hay) })).filter(o => o.s > 0).sort((a, b) => b.s - a.s).map(o => o.x); }
    shown = list;
  }
  const columns = () => [
    { key: 'name', label: t('person'), width: '28%', sort: x => x.name, render: x => `<div class="name-cell">${avatar(x.name, 32, x.alive, true)}<div><b title="${esc(x.cityRu)} · ${esc(x.profRu)} · ${x.age}">${x.r.observed?'★ ':''}${esc(x.name)}</b><small>${esc(x.profRu)}</small></div></div>` },
    { key: 'age', label: t('age'), width: 84, align: 'r', sort: x => x.age, render: x => `<span class="num">${x.age}</span>` },
    { key: 'city', label: t('city'), width: '13%', sort: x => x.cityRu, render: x => `<span>${esc(x.cityRu)}</span>${x.city === 'kyiv' && x.district ? `<small class="dim" style="display:block;font-size:11px">${esc(distLabel(x.district))}</small>` : ''}` },
    { key: 'nw', label: t('nw'), width: 150, align: 'r', sort: x => x.nw, render: x => `<span class="nw-cell"><b class="num" style="font-weight:550">${on()?worth(lang(),x.nw):uahc(x.nw)}</b><i><em style="width:${Math.max(1.5, x.nw / max * 100).toFixed(1)}%"></em></i></span>${cash(x)}` },
    { key: 'mood', label: t('mood'), width: 150, sort: x => x.mood, render: x => `<span class="mood-cell"><span class="meter" style="--v:${x.mood};--c:${moodColor(x.mood)}"><i></i></span><b class="num">${x.mood==null?'—':Math.round(x.mood)}</b></span>` },
    { key: 'followers', label: t('followers'), width: 120, align: 'r', sort: x => x.followers, render: x => `<span class="num">${on()?n(x.followers):nf(x.followers)}</span>` },
    { key: 'ties', label: t('ties'), width: 84, align: 'r', sort: x => x.ties, render: x => `<span class="num">${n(x.ties)}</span>` },
    { key: 'status', label: t('status'), width: 104, align: 'c', sort: x => (x.alive ? 1 : 0), render: x => x.alive ? `<span class="chip pos">${life(x)}</span>` : `<span class="chip">${life(x)}</span>` },
  ];

  function life(x) {
    const terms=lifeTerms(x.r);
    if(lang()==='ru')return x.alive?terms.alive:terms.dead;
    const which=lifeTerms({sex:'f'})===terms?'F':lifeTerms({sex:'m'})===terms?'M':'N';
    return t((x.alive?'live':'dead')+which);
  }
  const cash=x=>on()?'<small class="pp-cash">'+t('cash')+': '+cashDisplay(lang(),x.r.cash_uah)+'</small>':'';
  const upd=debounce(()=>body(),140);
  page.cleanup(()=>{upd.cancel();vt?.destroy();});
  function optionLists(w) {
  const cities = [...new Set(w.residents.map(r => r.city))].sort((a, b) => cityLabel(a).localeCompare(cityLabel(b), lang()));
  const profs = [...new Set(w.residents.map(r => r.profession || ''))].filter(Boolean).sort((a, b) => jobLabel(a).localeCompare(jobLabel(b), lang()));
    return {cities,profs};
  }
  function reconcileLists(w) {
    const {cities,profs}=optionLists(w);
    for(const [field,ids,label,allKey] of [['city',cities,cityLabel,'allCities'],['prof',profs,jobLabel,'allJobs']]){
      const sel=host.querySelector('#pp-'+field); if(!sel)continue;
      if(F[field]&&!ids.includes(F[field]))F[field]='';
      if(sel.options.length!==ids.length+1||ids.some((id,i)=>sel.options[i+1].value!==id)){
        sel.replaceChildren(new Option(t(allKey),''));
        for(const id of ids)sel.add(new Option(label(id),id));
      }
      sel.value=F[field];
    }
  }
  function shell() {
    const w = R.world.value;
    const {cities,profs}=optionLists(w);
    host.innerHTML = `<div class="page fit wide" lang="${lang()}" style="max-width:1560px;margin:0 auto;width:100%">
      ${pageHead(t('title'), `<span id="pp-sub" aria-live="polite"></span><button type="button" id="play-reset" aria-label="${t('reset')}" hidden>${t('reset')}</button>`, `<label class="pp-lang">${t('listLanguage')} <select class="select" id="pp-language">${[['off','standard'],['ru','ru'],['uk','uk']].map(([v,k])=>`<option value="${v}"${mode===v?' selected':''}>${t(k)}</option>`).join('')}</select></label><div id="pp-quick" role="group" aria-label="${t('quick')}">
        <button class="btn" data-status="watch">${icon('star')}${t('watch')}</button>
        <button class="btn" data-status="has_promises">${t('has_promises')}</button>
        <button class="btn" data-status="has_projects">${t('has_projects')}</button>
        <button class="btn" data-status="has_plans">${t('has_plans')}</button>
      </div><button class="btn" id="pp-god">${icon('bolt')}${t('god')}</button>`)}
      <div class="filters">
        <div class="search-box" style="width:280px">${icon('search')}<input class="input" data-local-search id="pp-q" placeholder="${t('query')}  /" aria-label="${t('query')}" value="${esc(F.q)}" autocomplete="off"></div>
        <select class="select" id="pp-city" aria-label="${t('city')}"><option value="">${t('allCities')}</option>${cities.map(c => `<option value="${esc(c)}"${F.city === c ? ' selected' : ''}>${esc(cityLabel(c))}</option>`).join('')}</select>
        <select class="select" id="pp-prof" aria-label="${t('profession')}"><option value="">${t('allJobs')}</option>${profs.map(p => `<option value="${esc(p)}"${F.prof === p ? ' selected' : ''}>${esc(jobLabel(p))}</option>`).join('')}</select>
        <select class="select" id="pp-age" aria-label="${t('age')}">${AGES.map(([v, l]) => `<option value="${v}"${F.age === v ? ' selected' : ''}>${l?t(l):v.replace('-','–')}</option>`).join('')}</select>
        <select class="select" id="pp-status" aria-label="${t('statusWork')}">${['all','alive','dead','watch','has_plans','has_promises','has_projects','has_drafts',...societyFilters.map(([k])=>k)].map(v => `<option value="${v}"${F.status === v ? ' selected' : ''}>${v==='watch'?'★ ':''}${t(v)}</option>`).join('')}</select>
        <span class="grow"></span>
        <select class="select" id="pp-sort" aria-label="${t('sort')}" style="display:none">${SORTS.map(k => `<option value="${k}"${F.sort.key === k ? ' selected' : ''}>↓ ${t(k)}</option>`).join('')}</select>
        <div class="seg" id="pp-view"><button data-v="table" class="${F.view === 'table' ? 'on' : ''}" data-tip="${t('table')}" aria-label="${t('table')}">${icon('list')}</button><button data-v="cards" class="${F.view === 'cards' ? 'on' : ''}" data-tip="${t('cards')}" aria-label="${t('cards')}">${icon('grid')}</button></div>
      </div>
      <div id="pp-body" style="flex:1;min-height:0;display:flex;flex-direction:column"></div>
    </div>`;
    const $ = s => host.querySelector(s);
    // Запрос нужен при следующем открытии, даже если список уже закрыт.
    $('#pp-language').onchange=e=>{mode=languageMode(e.target.value);ls.set('peopleLanguage',mode);bus.emit('people-language',mode);upd.cancel();vt?.destroy();vt=null;shell();body(true);$('#pp-language').focus({preventScroll:true});};
    $('#pp-q').oninput = e => { F.q = e.currentTarget.value; save(); upd(); };

    $('#pp-quick').onclick = e => {
      const b = e.target.closest('[data-status]'); if (!b) return;
      const el = $('#pp-status');
      el.value = F.status === b.dataset.status ? 'all' : b.dataset.status;
      el.dispatchEvent(new Event('change'));
    };
    $('#play-reset').onclick = () => {
      Object.assign(F, { q:'', city:'', prof:'', status:'all', age:'' });
      for (const k of ['city','prof','status','age','q']) $('#pp-'+k).value = F[k];
      save(); body(); $('#pp-q').focus();
    };
    $('#pp-city').onchange = e => { F.city = e.target.value; save(); body(); };
    $('#pp-prof').onchange = e => { F.prof = e.target.value; save(); body(); };
    $('#pp-age').onchange = e => { F.age = e.target.value; save(); body(); };
    $('#pp-status').onchange = e => { F.status = e.target.value; save(); body(); };
    $('#pp-view').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; F.view = b.dataset.v; save(); $('#pp-view').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); body(true); };
    $('#pp-sort').onchange = e => { F.sort = { key: e.target.value, dir: e.target.value === 'name' ? 1 : -1 }; save(); body(); };
    $('#pp-god').onclick = () => openGod({});
  }

  function body(viewChanged) {
    const w = R.world.value; if (!w) return;
    if(lastRows!==w||lastMode!==mode){all=rowsOf(w,mode);max=all.reduce((v,x)=>Math.max(v,x.nw??0),1);lastRows=w;lastMode=mode;}
    apply();
    const el = host.querySelector('#pp-body'); if (!el) return;
    const alive = shown.filter(x => x.alive).length;
    const filtered = Boolean(F.q || F.city || F.prof || F.age || F.status!=='all');
    host.querySelector('#play-reset').hidden = !filtered;
    for (const button of host.querySelectorAll('#pp-quick [data-status]')) {
      const k = button.dataset.status;
      const active = k===F.status;
      button.hidden = !active && k!=='watch' && !all.some(({r,alive})=>alive && r[k]);
      button.classList.toggle('on',active);
      button.setAttribute('aria-pressed',String(active));
    }
    const summary = filtered
      ? t('found',{found:n(shown.length),all:n(all.length),alive:n(alive)})
      : t('inWorld',{count:counted(lang(),'resident',all.length)});
    host.querySelector('#pp-sub').textContent = summary+(on()?' · '+worldDate(lang(),w.date):'');
    const sortSel = host.querySelector('#pp-sort'); sortSel.style.display = F.view === 'cards' ? '' : 'none'; sortSel.value = F.sort.key;
    const emptyHtml = F.status==='watch' && all.length && !all.some(x=>x.r.observed)
      ? emptyState('star',t('noWatch'),t('watchHelp'),`<button class="btn" id="pp-reset">${t('allPeople')}</button>`)
      : emptyState('people',all.length?t('noMatch'):t('empty'),all.length?t('change'):t('create'),all.length?`<button class="btn" id="pp-reset">${t('reset')}</button>`:'');
    if (F.view === 'table') {
      if (viewChanged || !vt || !el.querySelector('.vt')) {
        vt?.destroy(); el.innerHTML = '<div class="vt-host" style="flex:1;min-height:0;display:flex;flex-direction:column"><div id="pp-tbl" style="flex:1;min-height:0"></div></div>';
        vt = mountVTable(el.querySelector('#pp-tbl'), { columns:columns(), locale:lang(), rows: shown, sort: F.sort, empty: emptyHtml, onRow: x => openResident(x.id), onSort: s => { F.sort = s; save(); } });
        // сортировка таблицы: порядок хранится внутри vtable; для консистентности подхватываем F.sort
      } else vt.setRows(shown);
      vt.setSort(F.sort);
    } else {
      vt?.destroy(); vt = null;
      const key = F.sort.key, dir = F.sort.dir;
      const sorted = [...shown].sort((a, b) => { const x=a[key],y=b[key]; if(x==null||y==null)return x==null?(y==null?0:1):-1; return (typeof x === 'string' ? x.localeCompare(y,lang()) : x - y) * dir; });
      if (viewChanged) cardsN = 60;
      const part = sorted.slice(0, cardsN);
      el.innerHTML = `<div class="cards-scroll"><div class="pcards">${part.map(cardHtml).join('')}</div>${sorted.length > cardsN ? `<div class="load-more"><button class="btn" id="pp-more">${t('more',{next:n(Math.min(60, sorted.length-cardsN)),left:n(sorted.length-cardsN)})}</button></div>` : ''}${sorted.length ? '' : emptyHtml}</div>`;
      el.querySelector('#pp-more')?.addEventListener('click', () => { cardsN += 60; body(); });
      el.querySelector('.cards-scroll').onclick = e => { const c = e.target.closest('[data-card]'); if (c && !e.target.closest('[data-r],[data-c]')) openResident(Number(c.dataset.card)); };
    }
    if (!shown.length && F.view==='table') {
      const cell=el.querySelector('.vt tbody td');
      if (cell) cell.innerHTML=emptyHtml;
    }
    el.querySelector('#pp-reset')?.addEventListener('click', () => host.querySelector('#play-reset').click());
  }
  const cardHtml = x => `<button class="card hover pcard${x.alive ? '' : ' dead'}" data-card="${x.id}">
      <div class="top">${avatar(x.name, 44, x.alive, true)}<div class="grow" style="min-width:0"><b class="ellipsis">${esc(x.name)}</b><small>${esc(x.profRu)} · ${x.age}</small></div></div>
      <div class="nums"><div><small>${t('nw')}</small><b class="num gold">${on()?worth(lang(),x.nw):uahc(x.nw)}</b></div><div class="right"><small>${t('followers')}</small><b class="num">${on()?n(x.followers):nf(x.followers)}</b></div></div>
      ${cash(x)}<div class="mood-cell" style="width:100%"><span class="meter" style="--v:${x.mood};--c:${moodColor(x.mood)}"><i></i></span><b class="num">${x.mood==null?'—':Math.round(x.mood)}</b></div>
      <div class="dim" style="font-size:12px">${icon('pin')} ${esc(x.cityRu)}${x.city === 'kyiv' && x.district ? ' · ' + esc(distLabel(x.district)) : ''}</div></button>`;

  let built=false,lastRows=null,lastMode=null,boundWorld=null;
  page.watch([R.world], () => {
    const w = R.world.value;
    if (!w || R.world.error) { vt?.destroy();vt=null;lastRows=null;host.innerHTML = `<div class="page">${pageHead(t('title'), R.world.error?'':t('loading'))}${R.world.error ? `<div class="errbox" role="alert">${t('failure')} <button class="btn sm" data-retry="world">${t('retry')}</button></div>` : skeletonRows(10)}</div>`; built = false; return; }
    const next=w.world_id??w.seed;
    if(boundWorld!=null&&boundWorld!==next){
      Object.assign(F,{q:'',city:'',prof:'',status:'all',age:''});save();vt?.destroy();vt=null;built=false;
    }
    boundWorld=next;
    if (!built) { shell(); built = true; body(true); } else {if(w!==lastRows)reconcileLists(w);body();}
  });
  R.world.ensure();
  return page;
}

