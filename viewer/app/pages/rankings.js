// РЕЙТИНГИ: Forbes-список богатейших и 30+ рейтингов жителей и бизнесов (порт из stats.js).
import { esc, nf, nd, clamp, ls, ruDate, plural } from '../core/util.js';
import { R } from '../core/store.js';
import { avatar,profName,archName,cityName } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { api } from '../core/api.js';
import { openResident } from '../core/router.js';
import { textMatch } from '../core/translit.js';
import { search,remember,note } from '../ui/economy.js';

const GROUPS = [
  ['Деньги и капитал', ['net_worth', 'cash', 'income_total', 'spent_total', 'wage', 'investors', 'founders', 'job_creators']],
  ['Деньги и банк', ['deposits', 'loans', 'debt']],
  ['Соцсеть', ['followers', 'likes', 'posts', 'messages', 'popular', 'friends']],
  ['Путешествия и язык', ['trips', 'polyglots', 'paperwork']],
  ['Образование и характер', ['education', 'skill', 'appearance', 'mood_top', 'mood_low', 'openness', 'conscientiousness', 'extraversion', 'agreeableness', 'neuroticism']],
  ['Семья и здоровье', ['children', 'health', 'fitness', 'sick', 'oldest', 'youngest']],
  ['Закон', ['offenders']],
  ['Культура', ['creators']],
];
const LOVE_TITLE = 'Отношения и близость';
const SECTIONS = [['people', 'Люди', 'people'], ['love', 'Отношения', 'love'], ['biz', 'Бизнесы', 'business']];
const FB_COL = [['налич', '#6fa8e0', 'наличные'], ['бизнес', '#e7b552', 'бизнес'], ['доли', '#b58ce6', 'доли'], ['жиль', '#49c68f', 'жильё']];
const LOVE_HINT = {
  love_total: 'Только счётчик: движок не описывает ничего, кроме факта и даты.',
};
const MARITAL = /^(не в отношениях|в отношениях|в браке|в разводе|вдова\/вдовец)$/;
const STATUS_CLS = s => (s === 'в браке' ? 'gold' : s === 'в отношениях' ? 'love' : /разв|вдов/.test(s) ? 'neg' : '');
const statusChip = t => `<span class="chip ${STATUS_CLS(t)}">${esc(t)}</span>`;
let namesIdx = null, namesFor = null;
function byName(name) {
  const w = R.world.value;
  if (!w) return [];
  if (namesFor !== w) { namesIdx = new Map(); for (const r of w.residents) { const a = namesIdx.get(r.name); if (a) a.push(r.id); else namesIdx.set(r.name, [r.id]); } namesFor = w; }
  return namesIdx.get(name) || [];
}
/** кликабельное имя партнёра; при совпадении имён у нескольких жителей id уточняется по досье */
function personChip(name, { of = null, size = 22 } = {}) {
  if(!name||/^[–—-]$/.test(name.trim()))return '<span class="dim">—</span>';
  const ids = byName(name);
  const attr = ids.length === 1 ? `data-r="${ids[0]}"` : of != null ? `data-pof="${of}" data-pname="${esc(name)}"` : '';
  return `<button class="chip ent person" ${attr}>${avatar(name, size)}<span class="ellipsis">${esc(name)}</span></button>`;
}
const daysLabel = d => (d >= 365 ? `≈ ${nd(d / 365.25, 1)} ${plural(Math.round(d / 365.25 * 10) / 10, 'год', 'года', 'лет')}` : d >= 60 ? `≈ ${Math.round(d / 30.4)} мес.` : '');

const UNIT_PLURAL = {
  'лет':['год','года','лет'], 'подписчиков':['подписчик','подписчика','подписчиков'],
  'лайков':['лайк','лайка','лайков'], 'постов':['пост','поста','постов'],
  'сообщений':['сообщение','сообщения','сообщений'], 'человек':['человек','человека','человек'],
  'поездок':['поездка','поездки','поездок'], 'языков':['язык','языка','языков'],
  'бизнесов':['бизнес','бизнеса','бизнесов'], 'сотрудников':['сотрудник','сотрудника','сотрудников'],
  'одобрений':['одобрение','одобрения','одобрений'], 'раз':['раз','раза','раз'],
  'детей': ['ребёнок', 'ребёнка', 'детей'], 'приговоров': ['приговор', 'приговора', 'приговоров'], 'кредитов': ['кредит', 'кредита', 'кредитов'] };
function fmtVal(v, unit) {
  unit = unit || '';
  if (UNIT_PLURAL[unit] && Number.isInteger(v)) return `${nf(v)}<small>${plural(v, ...UNIT_PLURAL[unit])}</small>`;
  if (unit.startsWith('грн')) return `${nf(v)}<small>${esc(unit.replace('грн', '₴'))}</small>`;
  const s = unit==='0–1' ? nd(v, 2) : unit.includes('0–100') ? nd(v, 1) : Number.isInteger(v) ? nf(v) : nd(v, 1);
  return `${s}<small>${esc(unit)}</small>`;
}

export default function mount(host) {
  const S = { list:'net_worth', limit:30, ...ls.get('rankState', {}) };
  const page = createPage(host);
  const $=s=>host.querySelector(s);
  let q='',active=true,requested=0;
  const view=document.getElementById('view');
  const sections={people:'Жители',love:'Отношения',biz:'Компании'};
  if(![10,30,50].includes(S.limit))S.limit=30;
  page.cleanup(()=>{active=false;requested++;});

  // Номера и порядок остаются серверными. Повтор одного значения не заслуживает разных медалей.
  const award=(x,L)=>{
    if(x.place>3||!L.rows||L.rows.length<2||x.value===0)return '';
    return L.rows.some(y=>y!==x&&y.value===x.value)?'':' p'+x.place;
  };
  function loveRow(x, L, top) {
    const w = clamp(Math.abs(x.value) / top, 0, 1) * 100;
    const cls = `rk-row love${award(x,L)}`;
    const det = String(x.detail || '');
    let who, extra = '', val;
    if (L.id === 'love_couples') {
      const [a, b] = String(x.name).split(' + ');
      who = `<div class="couple">${personChip(a, { of: x.id })}<i class="heart">${icon('heart')}</i>${personChip(b, { of: x.id })}</div>`;
      extra = det.split(' · ').map((t, i) => (i === 0 ? statusChip(t) : `<span>${esc(t)}</span>`)).join('');
      val = `${nd(x.value, 0)}<small>/ 100</small>`;
    } else {
      who = `<button class="rk-name" title="${esc(x.name)}" data-r="${x.id}">${avatar(x.name, 30)}<span class="ellipsis">${esc(x.name)}</span></button>`;
      const never = /ни разу/.test(det);
      const parts = det.split(' · ').filter(Boolean);
      extra = parts.map((t, i) => {
        if(/^партнёр: [—–-]$/.test(t)) return '';
        let m;
        if (/ни разу/.test(t)) return '';
        if (i === 0 && MARITAL.test(t)) return statusChip(t);
        if ((m = /^партнёр: (.+)$/.exec(t))) return `<span class="dim">партнёр</span>${personChip(m[1], { of: x.id, size: 18 })}`;
        if ((m = /^(не в отношениях|в отношениях|в браке|в разводе|вдова\/вдовец) с (.+)$/.exec(t))) return `${statusChip(m[1])}<span class="dim">с</span>${personChip(m[2], { of: x.id, size: 18 })}`;
        return `<span>${esc(t)}</span>`;
      }).join('');
      if (never) extra = `${MARITAL.test(parts[0] || '') ? statusChip(parts[0]) : ''}<span class="chip never">никогда за время наблюдения</span>`;
      if (L.id === 'love_dry') val = `${nf(x.value)}<small>дн.</small>${never ? '<span class="usd">с начала наблюдения</span>' : daysLabel(x.value) ? `<span class="usd">${daysLabel(x.value)}</span>` : ''}`;
      else if (L.id === 'love_longest') val = `${nf(x.value)}<small>дн.</small>${daysLabel(x.value) ? `<span class="usd">${daysLabel(x.value)}</span>` : ''}`;
      else if (L.id === 'love_rate') val = `${nd(x.value, 1)}<small>раз/мес</small>`;
      else val = fmtVal(x.value, L.unit);
    }
    return `<div class="${cls}"><div class="bg" style="--w:${w}"></div><div class="rk-pl">${x.place}</div>${who}<div class="rk-det love-det">${extra}</div><div class="rk-val">${val}</div></div>`;
  }

  function rowHtml(x, L, top, forbes, isBiz) {
    const w = clamp(Math.abs(x.value) / top, 0, 1) * 100;
    const cls = `rk-row${award(x,L)}${forbes ? ' fb' : ''}`;
    const name = isBiz
      ? `<button class="rk-name" title="${esc(x.name)}" data-c="${x.id}"><span class="avatar" style="--h:${(x.id * 47) % 360};--s:${forbes ? 38 : 30}px;border-radius:9px">${esc((x.name || '?')[0].toUpperCase())}</span><span class="ellipsis">${esc(x.name)}</span></button>`
      : `<button class="rk-name" title="${esc(x.name)}" data-r="${x.id}">${avatar(x.name, forbes ? 40 : 30)}<span class="ellipsis">${esc(x.name)}</span></button>`;
    if (forbes) {
      const parts = String(x.detail || '').split(' · ');
      const um = /≈\s*([\d\s.,-]+)\s*\$/.exec(parts[0] || '');
      const chips = parts.slice(1).map(p => { const m = /^(.*?)\s+(-?[\d.]+)$/.exec(p); return m ? { l: m[1], v: Number(m[2]) } : { l: p, v: NaN }; });
      const tot = chips.reduce((a, c) => a + (c.v > 0 ? c.v : 0), 0) || 1;
      const stack = chips.map(c => { const col = (FB_COL.find(f => c.l.startsWith(f[0])) || [0, '#888'])[1]; return c.v > 0 ? `<i style="flex:${c.v / tot};--c:${col}" data-tip="${esc(c.l)}: ${nf(c.v)} ₴"></i>` : ''; }).join('');
      const primary=chips.filter(c=>c.v>0).sort((a,b)=>b.v-a.v)[0];
      const summary=primary?`${esc(primary.l)} · ${nf(primary.v)} ₴`:'Состав капитала';
      const breakdown=chips.length?`<details data-components="${x.id}" class="ec-components">
       <summary id="rk-parts-${x.id}"><span>${summary}<small>Состав</small></span><div class="stackbar" style="height:5px">${stack}</div></summary>
       <div class="fb-chips">${chips.map(c=>{
         const col=(FB_COL.find(f=>c.l.startsWith(f[0]))||[0,'#888'])[1];
         return `<span><i class="dot" style="--c:${col}"></i>${esc(c.l)}<b>${isNaN(c.v)?'':nf(c.v)+' ₴'}</b></span>`;
       }).join('')}</div></details>`:'<span class="dim">Нет разбивки</span>';
      return `<div class="${cls}"><div class="bg" style="--w:${w}"></div><div class="rk-pl">${x.place}</div>${name}
        <div>${breakdown}</div>
        <div class="rk-val">${nf(x.value)}<small>₴</small>${um ? `<span class="usd">≈ ${esc(um[1].trim().replace(/\s+/g, ' '))} $</span>` : ''}</div></div>`;
    }
    let detail=x.detail||'',value=fmtVal(x.value,L.unit);
    if(L.id==='youngest'){
      // У этого списка value — ключ сортировки, а возраст уже записан сервером в detail.
      const match=/^(\d+)\s+(?:год|года|лет)$/.exec(detail.trim());
      if(match){value=fmtVal(Number(match[1]),'лет');detail='';}
      else value=fmtVal(Math.abs(x.value),'лет');
    }else if((L.id==='wage'||L.id==='skill')&&/^[a-z_]+$/.test(detail)){
      detail=profName(detail);
    }else if(isBiz&&detail){
      const parts=detail.split(' · ');
      if(/^[a-z_]+$/.test(parts[0]))parts[0]=archName(parts[0]);
      if(parts.length>1)parts[parts.length-1]=cityName(parts[parts.length-1]);
      detail=parts.join(' · ');
    }
    return `<div class="${cls}"><div class="bg" style="--w:${w}"></div><div class="rk-pl">${x.place}</div>${name}<div class="rk-det">${esc(detail)}</div><div class="rk-val">${value}</div></div>`;
  }

  function render({reset=false}={}){
    const r=R.rankings.value;
    if(!r){
      host.innerHTML=`<div class="page ec">${pageHead('Рейтинги',R.rankings.error?'Нет ответа':'Собираем рейтинги…')}${R.rankings.error?errorBox(R.rankings,'рейтинги'):skeletonRows(8)}</div>`;
      return;
    }
    const residents=r.residents||[],loves=r.love||[],biz=r.businesses||[];
    const all=[...residents,...loves,...biz];
    if(!all.length){
      host.innerHTML=`<div class="page ec">${pageHead('Рейтинги',ruDate(r.date))}${note(R.rankings,'Показан последний снимок.') }${emptyState('rankings','Рейтингов пока нет','В игре ещё не сформированы списки.','<button class="btn" data-go="people">К жителям</button>')}</div>`;
      return;
    }
    const byId=id=>all.find(l=>l.id===id);
    const secOf=id=>loves.some(l=>l.id===id)?'love':biz.some(l=>l.id===id)?'biz':'people';
    const known=new Set(GROUPS.flatMap(g=>g[1]));
    const groups=GROUPS.map(([t,ids])=>[t,ids.filter(id=>residents.some(l=>l.id===id))]);
    const extra=residents.filter(l=>!known.has(l.id)).map(l=>l.id);
    if(extra.length)groups.push(['Прочее',extra]);
    const secGroups={people:groups,love:[[LOVE_TITLE,loves.map(l=>l.id)]],biz:[['Компании',biz.map(l=>l.id)]]};
    const idsFor=k=>secGroups[k].flatMap(g=>g[1]);
    if(!byId(S.list)) S.list=byId('net_worth')?'net_worth':all[0].id;
    const sec=secOf(S.list),L=byId(S.list),isBiz=sec==='biz',isLove=sec==='love',forbes=L.id==='net_worth';
    const rows=(L.rows||[]).filter(x=>L.id!=='children'||x.value>0).slice(0,S.limit);
    const tied=rows.length>1&&rows.every(x=>x.value===rows[0].value);
    const top=Math.max(...rows.map(x=>Math.abs(x.value)),1e-9);
    const opened=new Set([...host.querySelectorAll('[data-components][open]')].map(e=>e.dataset.components));
    const restore=remember(host),keep=reset?0:$('.ec-rk-list')?.scrollTop||0,position=reset?0:view.scrollTop;
    function links(){
      let n=0;
      const side=secGroups[sec].map(([title,ids])=>{
        const hits=ids.filter(id=>!q.trim()||textMatch(q,[title,byId(id).title,byId(id).unit].filter(Boolean).join(' ')));
        n+=hits.length;
        if(!hits.length)return '';
        return `<div class="rk-grp">${esc(title)}</div>${hits.map(id=>`<button class="rk-item${id===S.list?' on':''}" aria-pressed="${id===S.list}" data-l="${esc(id)}">${esc(byId(id).title||id)}</button>`).join('')}`;
      }).join('');
      const area=$('.ec-rk-list');
      area.innerHTML=side||`<div class="ec-rk-empty">В разделе «${sections[sec]}» совпадений нет.<button class="ent" id="rk-clear">Очистить</button></div>`;
      $('#rk-found').textContent=n+' из '+idsFor(sec).length;
    }
    const actions=`<div class="seg rk-sec" id="rk-sec" role="group" aria-label="Разделы рейтингов">${SECTIONS.filter(([k])=>idsFor(k).length).map(([k,,ic])=>`<button data-sec="${k}" class="${k===sec?'on':''}" aria-pressed="${k===sec}">${icon(ic)}${sections[k]}</button>`).join('')}</div>`;
    const currency=Number.isFinite(r.usd_rate)?' · курс '+nd(r.usd_rate,2)+' ₴/$':'';
    host.innerHTML=`<div class="page ec ec-rank">
      ${pageHead('Рейтинги',ruDate(r.date)+currency,actions)}
      ${note(R.rankings,'Рейтинги не обновились. Показан последний снимок.')}
      <div class="rk-layout">
       <aside class="rk-side" aria-label="Показатели">
        ${search('rk-q',q,'Поиск по показателям')}
        <div class="ec-rk-meta"><span>${sections[sec]}</span><span role="status" id="rk-found"></span></div>
        <div class="ec-rk-list"></div>
       </aside>
       <section class="ec-rk-paper${isLove?' love-card':''}">
        <div class="ec-rk-h"><div><h2>${esc(L.title||L.id)}</h2>
         ${L.note?`<p>${esc(L.note)}</p>`:''}
         ${tied?'<p class="ec-tied">У всех показанных участников одинаковый результат.</p>':''}
         ${isLove&&LOVE_HINT[L.id]?`<p>${esc(LOVE_HINT[L.id])}</p>`:''}</div>
         <label>Показать <select class="select" id="rk-lim" aria-label="Число мест">${[10,30,50].map(n=>`<option${n===S.limit?' selected':''}>${n}</option>`).join('')}</select></label>
        </div>
        <div id="rk-note" role="status"></div>
        ${rows.length?rows.map(x=>isLove?loveRow(x,L,top):rowHtml(x,L,top,forbes,isBiz)).join(''):emptyState('rankings','Пока нет участников','По этому показателю ещё нет подходящих данных. Остальные рейтинги доступны слева.')}
       </section>
      </div></div>`;
    links();
    for(const row of host.querySelectorAll('[data-components]'))row.open=opened.has(row.dataset.components);
    const side=$('.ec-rk-list');
    side.scrollTop=keep;
    $('#rk-q').oninput=e=>{q=e.target.value;links();side.scrollTop=0;};
    side.onclick=e=>{
      if(e.target.closest('#rk-clear')){q='';$('#rk-q').value='';links();$('#rk-q').focus();return;}
      const b=e.target.closest('[data-l]');if(!b)return;
      S.list=b.dataset.l;ls.set('rankState',S);render();view.scrollTop=0;
    };
    $('#rk-sec').onclick=e=>{
      const b=e.target.closest('[data-sec]');if(!b||b.dataset.sec===sec)return;
      const next=b.dataset.sec,lists=idsFor(next);
      S.last={...(S.last||{}),[sec]:S.list};q='';
      S.list=lists.includes(S.last[next])?S.last[next]:lists[0];
      ls.set('rankState',S);render({reset:true});
    };
    $('#rk-lim').onchange=e=>{S.limit=Number(e.target.value);ls.set('rankState',S);render();};
    restore();view.scrollTop=position;
  }
  page.on(host,'click',async e=>{
    const b=e.target.closest('[data-pof]');if(!b)return;
    e.preventDefault();e.stopPropagation();
    const token=++requested;
    try{
      const d=await api.resident(Number(b.dataset.pof));
      if(!active||token!==requested||!b.isConnected)return;
      const id=d?.love?.partner?.id;
      if(id==null)throw new Error();
      openResident(id);
    }catch{
      if(active&&token===requested&&b.isConnected&&$('#rk-note'))$('#rk-note').textContent='Не удалось уточнить, чей это профиль. Попробуйте нажать на имя ещё раз.';
    }
  });
  page.watch([R.rankings],render);
  R.rankings.ensure();
  return page;
}
