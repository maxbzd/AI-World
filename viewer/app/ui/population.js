// Population lens for Overview. Reads the already loaded world only; no event inference,
// position, rank, fictitious names or simulation mutations. data-r uses the standard drawer.
import { esc, nf, count, ls, hueOf } from '../core/util.js';
import { avatar, cityName, profOf } from '../core/dict.js';
import { go, route } from '../core/router.js';
import { bus } from '../core/store.js';
import { societyFilters } from './resident-society.js';

const GROUPS = [
  ['has_plans', 'Планы'], ['has_promises', 'Обещания'], ['has_projects', 'Проекты'],
  ['has_drafts', 'Черновики'], ...societyFilters
];
const CITY_PAGE = 3, PEOPLE_PAGE = 8;
const counter = n => count(n,'житель','жителя','жителей');
const safeId = id => (typeof id === 'number' || (typeof id === 'string' && /^\d+$/.test(id)))
  && Number.isSafeInteger(Number(id)) && Number(id) >= 0;
const listName = r => r.name || 'Житель №' + r.id;
const place = key => key ? cityName(key) : 'Город не указан';
const occupation = r => r.profession != null || (Number.isFinite(r.age) && r.age < 18) ? profOf(r.profession, r.age) : 'Занятие не указано';
const locationKey = r => r.city == null ? '' : String(r.city).trim();
const details = r => GROUPS.filter(([flag]) => !!r[flag]).map(([,text]) => text);
const personLabel = r => [listName(r), occupation(r), place(locationKey(r)), '№' + r.id, r.observed === true ? 'Есть подписка' : '', ...details(r)].filter(Boolean).join(' · ');
const selected = yes => yes ? ' selected' : '';
const range = (start,end,total) => start < end ? nf(start + 1) + (end === start + 1 ? '' : '–' + nf(end)) + ' из ' + nf(total) : '0';
const catalog = () => {
  ls.set('peopleFilters',{...ls.get('peopleFilters',{}),city:'',status:'alive',q:'',age:'',prof:'',view:'cards'});
  go('people');
};
const pages = (page,n,size) => Math.max(0, Math.min(page, Math.ceil(n/size)-1));

export function mountPopulation(root,{goPeople = catalog} = {}) {
  let rows = [], worldKey, city = null, flag = '', outside = false;
  let cityPage = 0, focusId = null, returnId = null, host = null, ctrl = null;
  let cities = [], groups = [], shown = [], total = 0;
  const byId = new Map(), cursors = new Map(), starts = new Map();
  const focusKey = () => host?.contains(document.activeElement) ? document.activeElement.dataset.popKey : '';
  const refocus = key => {
    if (!key || !host?.isConnected || route.r != null || route.c != null) return;
    const target = [...host.querySelectorAll('[data-pop-key]')].find(b => b.dataset.popKey === key && !b.disabled);
    (target || host.querySelector('[data-pop-key=town]'))?.focus({preventScroll:true});
  };
  const stop = bus.on('route', () => {
    if (returnId == null || route.page !== 'overview' || route.r != null || route.c != null) return;
    const id = returnId; returnId = null;
    queueMicrotask(() => {
      // If a world refresh replaced the opener, the normal drawer restoration has no live node.
      if (!host || (document.activeElement !== document.body && !document.activeElement?.closest('.drawer'))) return;
      refocus('r' + id);
    });
  });
  function arrange() {
    const matches = new Map();
    for (const r of rows) {
      if (outside && r.observed !== false && r.observed !== null) continue;
      if (flag && !r[flag]) continue;
      const k = locationKey(r);
      if (!matches.has(k)) matches.set(k, []);
      matches.get(k).push(r);
    }
    groups = cities.filter(k => (city == null || k === city) && matches.has(k))
      .map(k => ({ k, rows:matches.get(k) }));
    total = groups.reduce((sum,g) => sum + g.rows.length,0);
    cityPage = pages(cityPage,groups.length,CITY_PAGE);
    shown = groups.slice(cityPage * CITY_PAGE, (cityPage+1) * CITY_PAGE);
    for (const g of shown) {
      const first = pages(starts.get(g.k)||0, g.rows.length, PEOPLE_PAGE);
      starts.set(g.k, first); g.offset = first * PEOPLE_PAGE;
      g.visible = g.rows.slice(g.offset,g.offset+PEOPLE_PAGE);
      if (!g.visible.some(r=>+r.id===cursors.get(g.k))) cursors.set(g.k,+g.visible[0].id);
    }
    if (!shown.some(g=>g.visible.some(r=>+r.id===focusId))) focusId = null;
  }
  function nextPrev(key,delta,label,blocked,slot='') {
    return '<button type="button" class="avp-step" data-pop-step="'+delta+'" data-slot="'+slot+'" data-pop-key="'+key+'" aria-label="'+esc(label)+'"'+(blocked?' disabled':'')+'>'+(delta<0?'‹':'›')+'</button>';
  }
  function orbit(g,i) {
    const n = g.rows.length, title = place(g.k);
    const person = (r,j) => {
      const a = j * 2 * Math.PI / g.visible.length;
      const at = 'left:'+(50+38*Math.sin(a)).toFixed(3)+'%;top:'+(50-38*Math.cos(a)).toFixed(3)+'%';
      const id = Number(r.id);
      return '<button type="button" class="avp-node'+(id===focusId?' avp-selected':'')+'" data-pop-key="r'+id+'" data-r="'+id+'" tabindex="'+(id===cursors.get(g.k)?0:-1)+'" style="'+at+'" aria-label="'+esc(personLabel(r))+'">'
        +avatar(listName(r),34,true)+(r.observed===true?'<span class="avp-watch" aria-hidden="true">★</span>':'')+'</button>';
    };
    return '<div class="avp-group" role="group" aria-label="'+esc(title)+' · '+counter(n)+'" style="--city-h:'+hueOf(String(title))+'">'
      +'<div class="avp-orbit"><button type="button" class="avp-city" data-pop-key="zoom'+i+'" data-zoom="'+i+'" aria-pressed="'+(city===g.k)+'"'
      +' aria-label="'+esc((city===g.k?'Вернуться ко всем городам':'Показать только этот город')+': '+title)+'"><strong>'+esc(title)+'</strong>'
      +'<span>'+(flag||outside?'В отборе: '+nf(n):counter(n))+'</span></button>'
      +g.visible.map(person).join('')+'</div>'
      +(n>PEOPLE_PAGE?'<div class="avp-turn">'+nextPrev('lp'+i,-1,'Предыдущие жители: '+title,g.offset===0,i)
      +'<span>'+range(g.offset,g.offset+g.visible.length,n)+'</span>'+nextPrev('rp'+i,1,'Следующие жители: '+title,g.offset+g.visible.length>=n,i)+'</div>':'')
      +'</div>';
  }
  function profile() {
    const r = byId.get(focusId);
    if (!r) {
      return '<strong>Кого узнать ближе?</strong><p>Инициалы открывают досье. Нажмите на город, чтобы включить или снять фильтр.</p>';
    }
    const info = details(r);
    return '<div class="avp-who">'+avatar(listName(r),44,true)+'<span><strong>'+esc(listName(r))+'</strong>'
      +'<small>'+esc(place(locationKey(r)))+' · №'+Number(r.id)+'</small></span></div>'
      +'<p>'+esc(occupation(r))+(Number.isFinite(r.age)?' · '+count(r.age,'год','года','лет'):'')+(r.observed===true?' · ★ Есть подписка':'')+'</p>'
      +(info.length?'<div class="avp-traits">'+info.map(v=>'<span>'+esc(v)+'</span>').join('')+'</div>':'')
      +'<button type="button" data-pop-profile data-pop-key="profile" data-r="'+Number(r.id)+'">Открыть досье →</button>';
  }
  function paint(focus='',focusCity=null) {
    if (!host) return;
    arrange();
    if (focusCity!==null) focus='zoom'+shown.findIndex(g=>g.k===focusCity);
    const known = rows.some(r=>r.observed===null || typeof r.observed==='boolean');
    const canFilter = outside || city != null || !!flag;
    const filterOptions = GROUPS.filter(([k])=>flag===k||rows.some(r=>r[k])).map(([k,l])=>
      '<option value="'+k+'"'+selected(flag===k)+'>'+esc(l)+'</option>').join('');
    const townOptions = cities.map((c,i)=>'<option value="'+i+'"'+selected(c===city)+'>'+esc(place(c))+'</option>').join('');
    const empty = rows.length?'Такого сочетания сейчас нет.':'Нет живых жителей с доступным досье.';
    const body = shown.length?'<div class="avp-body" data-cities="'+shown.length+'">'+shown.map(orbit).join('')
      +'<aside class="avp-context" aria-live="polite" aria-atomic="true">'+profile()+'</aside></div>'
      :'<div class="avp-empty">'+empty+'</div>';
    const pager = groups.length>CITY_PAGE?'<div class="avp-turn avp-towns">'
      +nextPrev('prev',-1,'Предыдущие города',cityPage===0)
      +'<span>Города '+range(cityPage*CITY_PAGE,cityPage*CITY_PAGE+shown.length,groups.length)+'</span>'
      +nextPrev('next',1,'Следующие города',cityPage*CITY_PAGE+shown.length>=groups.length)+'</div>':'';
    host.innerHTML = '<section class="avp" aria-label="Жители по городам">'
      +'<div class="avp-head"><div><h2>Жители мира</h2><small aria-live="polite">'+(canFilter?'В отборе: '+nf(total)+' из '+nf(rows.length):'')+'</small></div>'
      +'<div class="avp-controls"><select data-pop-key="town" aria-label="Город проживания"><option value="-1">Все города</option>'+townOptions+'</select>'
      +(filterOptions?'<select data-pop-key="flag" aria-label="Дела жителей"><option value="">Все дела</option>'+filterOptions+'</select>':'')
      +(known||outside?'<button type="button" data-pop-key="outside" aria-pressed="'+outside+'">Без подписки</button>':'')
      +(canFilter?'<button type="button" data-pop-key="clear">Сбросить</button>':'')+'</div></div>'
      +body+'<div class="avp-foot">'+pager+'<button type="button" data-pop-key="all">Весь каталог жителей →</button></div></section>';
    refocus(focus);
  }
  function preview(b) {
    if (!b || !host?.contains(b)) return;
    const id = Number(b.dataset.r), row = byId.get(id);
    if (!row) return;
    const old = b.closest('.avp-group')?.querySelector('.avp-node[tabindex="0"]');
    if (old && old !== b) old.tabIndex = -1;
    b.tabIndex = 0; cursors.set(locationKey(row),id);
    if (focusId === id) return;
    host.querySelector('.avp-selected')?.classList.remove('avp-selected');
    b.classList.add('avp-selected');
    focusId = id;
    host.querySelector('.avp-context').innerHTML = profile();
  }
  function filtersChanged(key) {
    cityPage=0; starts.clear(); focusId=null;
    paint(key);
  }
  function clear() { city=null; flag=''; outside=false; filtersChanged('town'); }
  function click(e) {
    const b = e.target.closest('button[data-pop-key]');
    if (!b || b.disabled || e.defaultPrevented) return;
    const key = b.dataset.popKey;
    if (b.hasAttribute('data-r')) {
      returnId = Number(b.dataset.r);
      if (b.classList.contains('avp-node')) preview(b);
      return; // The document's data-r handler owns navigation.
    }
    if (b.hasAttribute('data-zoom')) {
      const town=shown[Number(b.dataset.zoom)];
      if (!town) return;
      // Return to the page that contained the selected city, also under filters.
      const zoomingOut = city === town.k;
      city=zoomingOut?null:town.k;
      focusId=null; cityPage=0;
      if (zoomingOut) {
        arrange();
        cityPage=Math.max(0,Math.floor(groups.findIndex(g=>g.k===town.k)/CITY_PAGE));
      }
      return paint('',town.k);
    }
    if (key==='all') return goPeople({city:'',status:'alive'});
    if (key==='outside') { outside=!outside; return filtersChanged(key); }
    if (key==='clear') return clear();
    if (b.dataset.popStep) {
      const step=+b.dataset.popStep, n=b.dataset.slot;
      if(n==='') cityPage+=step;
      else {
        const k=shown[+n]?.k;
        if(k==null) return;
        starts.set(k,(starts.get(k)||0)+step);
      }
      paint();
      const next=host.querySelector('[data-pop-key="'+key+'"]');
      refocus(next?.disabled?(n===''?(step===1?'prev':'next'):(step===1?'lp':'rp')+n):key);
    }
  }
  function bind(next) {
    ctrl?.abort(); ctrl = new AbortController(); host=next;
    const on=(type,fn)=>host.addEventListener(type,fn,{signal:ctrl.signal});
    on('pointerover',e=>{if(e.pointerType!=='touch')preview(e.target.closest('.avp-node'))});
    on('focusin',e=>preview(e.target.closest('.avp-node')));
    on('change',e=>{
      const key=e.target.dataset.popKey;
      if (key==='town') city=cities[Number(e.target.value)] ?? null;
      else if(key==='flag') flag=e.target.value;
      else return;
      filtersChanged(key);
    });
    on('click',click);
    on('keydown',e=>{
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.isComposing || e.shiftKey || route.r!=null || route.c!=null) return;
      const current=e.target.closest('.avp-node');
      if(!current)return;
      const nodes=[...current.closest('.avp-group').querySelectorAll('.avp-node')];
      const i=nodes.indexOf(current), offset={ArrowLeft:-1,ArrowUp:-1,ArrowDown:1,ArrowRight:1}[e.key];
      const j=e.key==='Home'?0:e.key==='End'?nodes.length-1:offset?(i+offset+nodes.length)%nodes.length:-1;
      if(j>=0){e.preventDefault();nodes[j].focus()}
    });
  }
  return {
    set(world,newRoot=host || root) {
      if (!newRoot) return;
      const prev=focusKey();
      if (host !== newRoot) bind(newRoot);
      if (worldKey!==world?.seed) {
        worldKey=world?.seed; city=null; flag=''; outside=false; focusId=returnId=null; cityPage=0;
        cursors.clear(); starts.clear();
      }
      byId.clear();
      for(const r of world?.residents || []){
        if(!r || r.alive===false || !safeId(r.id) || byId.has(+r.id)) continue;
        byId.set(+r.id,r);
      }
      rows=[...byId.values()].sort((a,b)=>Number(a.id)-Number(b.id));
      cities=[...new Set(rows.map(locationKey))].sort((a,b)=>a&&b?String(place(a)).localeCompare(place(b),'ru'):(a?-1:b?1:0));
      if(city!=null&&!cities.includes(city))cities.push(city); // never silently broaden a disappeared filter
      paint(prev);
    },
    destroy(){ stop();ctrl?.abort();host=null;byId.clear();starts.clear();cursors.clear(); }
  };
}

