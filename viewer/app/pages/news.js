// Новости — отобранные записи. Живая лента — отдельный журнал без фильтра важности.
import { esc, nf, ls, debounce, dayKey, count, timeOf } from '../core/util.js';
import { R, eventsBuf, state, residentName, businessName } from '../core/store.js';
import { NEWS_KINDS, ruify, ruBody } from '../core/dict.js';
import { describe } from '../core/describe.js';
import { textMatch } from '../core/translit.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { createDigest, digestRail } from './digest.js';
import { newsItem } from '../ui/news-item.js';
import { markNewsSeen } from '../ui/shell.js';
import { capture, queryBox, dateLine } from '../ui/reading.js';

const LIVE_COL = {chat:'#9ecaf3',post:'#e696bd',social:'#e696bd',biz:'#ffcc79',work:'#9ecaf3',invest:'#92dec1',move:'#73dae1',money:'#ffcc79',bad:'#ff9689',good:'#92dec1',god:'#ff9689',think:'#b9b5ca',sys:'#b9b5ca'};
const defaults = {mode:'news', kinds:[], imp:1, q:'', hideThink:true};
export default function mount(host) {
  const page = createPage(host);
  const F = {...defaults,...ls.get('newsFilters',{})};
  if (!Array.isArray(F.kinds)) F.kinds=[];
  if (![1,2,3].includes(F.imp)) F.imp=1;
  if (typeof F.q!=='string') F.q='';
  if (![7,30].includes(F.days)) F.days=7;
  const edition=createDigest(page,host);
  const save=()=>ls.set('newsFilters',F);
  const known=new Set();
  let shown=80, first=true, last=-1;
  const $=s=>host.querySelector(s);

  function newsBody() {
    const n=R.news.value;
    if (!n) return R.news.error ? errorBox(R.news,'новости') : skeletonRows(8);
    const q=F.q.trim().toLowerCase();
    const items=n.items.filter(i=>{
      if (i.importance<F.imp || (F.kinds.length && !F.kinds.includes(i.kind))) return false;
      if (!q) return true;
      const hay=[i.headline,i.body,ruify(i.headline),ruBody(i.body||''),...(i.people||[]).map(residentName),...(i.businesses||[]).map(businessName)];
      return textMatch(q,hay.filter(Boolean).join(' '));
    });
    let out='', day=null;
    const filtered=Boolean(q || F.kinds.length || F.imp!==1);
    const stale=R.news.error ? '<div class="rd-warning" role="status">Не удалось обновить новости. Показаны последние данные. <button class="btn sm" data-retry="news">Повторить</button></div>' : '';
    const current=dayKey(n.date);
    if (n.items.length && !items.length) {
      out=emptyState('search','Нет совпадений','В загруженных новостях есть записи, но ни одна не подходит под выбранные условия.','<button class="btn" data-nw-clear>Сбросить фильтры</button>');
    } else if (!n.items.length) {
      out=emptyState('news','В выпуске пока нет новостей','В журнале можно посмотреть отдельные действия жителей.','<button class="btn" data-nw-live>К живой ленте</button>');
    } else if (current && !items.some(i=>dayKey(i.date)===current)) {
      out=`<p class="rd-quiet">${dateLine(current)} · ${filtered?'В этой выборке нет новых записей.':'Свежих новостей нет.'} Ниже более ранние записи.</p>`;
    }
    for (const i of items.slice(0,shown)) {
      const d=dayKey(i.date);
      if (day!==d) { day=d; out+=`<h2 class="rd-day">${dateLine(d)}</h2>`; }
      out+=newsItem(i,{fresh:!first && !known.has(i.id)});
    }
    for (const i of n.items) known.add(i.id);
    first=false;
    if (items.length>shown) out+=`<div class="load-more"><button class="btn" id="nw-more">Показать ещё ${nf(Math.min(80,items.length-shown))} из ${nf(items.length-shown)}</button></div>`;
    const summary=$('#nw-summary');
    if (summary) summary.textContent=filtered ? `Найдено ${nf(items.length)} из ${nf(n.items.length)}` : count(n.items.length,'новость','новости','новостей');
    const reset=$('#nw-clear'); if (reset) reset.hidden=!filtered;
    return stale+out;
  }

  function liveBody() {
    let out='',day=null,lines=0,hidden=0;
    for (const ev of [...eventsBuf.list].sort((a,b)=>b.seq-a.seq)) {
      if (lines>=160) break;
      for (const d of describe(ev)) {
        if (lines>=160) break;
        if (F.hideThink && ['think','sys'].includes(d.kind)) {hidden++;continue;}
        const key=dayKey(ev.date);
        if (day!==key) {day=key;out+=`<h2 class="rd-day">${dateLine(key)}</h2>`;}
        const content=d.subject==null ? `<span>${esc(d.text)}</span>` : `<button class="ent" data-r="${esc(d.subject)}">${esc(d.text)}</button>`;
        out+=`<div class="live-line"><time>${esc(timeOf(ev.date)||'')}</time><i class="dot" style="--c:${LIVE_COL[d.kind]||'#b9b5ca'}"></i>${content}</div>`;
        lines++;
      }
    }
    if (out) return out;
    if (hidden) return emptyState('news','Все записи скрыты','В загруженной части журнала остались только мысли и служебные записи.','<button class="btn" data-show-thoughts>Показать записи</button>');
    if (state.conn==='off') return emptyState('alert','Журнал недоступен','Ждём восстановления связи. Отсутствие данных не означает, что мир остановился.');
    return emptyState('news','В журнале пока нет записей','Здесь появятся действия жителей по мере развития мира.');
  }

  function fill() {
    const feed=$('#nw-feed');
    if (!feed) return;
    if (F.mode==='digest') return edition.show(feed,F.days);
    const active=feed.contains(document.activeElement) ? document.activeElement : null;
    const restore=capture(feed);
    feed.innerHTML=F.mode==='live'?liveBody():newsBody();
    if (active?.id==='nw-more' && !$('#nw-more')) feed.focus({preventScroll:true});
    else restore();
  }
  function shell() {
    const restore=capture(host);
    const n=R.news.value, live=F.mode==='live', digest=F.mode==='digest';
    edition.invalidate();
    const counts=new Map();
    for (const i of n?.items||[]) counts.set(i.kind,(counts.get(i.kind)||0)+1);
    const kinds=[...new Set([...Object.keys(NEWS_KINDS),...counts.keys(),...F.kinds])];
    const modes=[['news','Новости'],['digest','Сводка'],['live','Живая лента']];
    const when=digest ? 'Изменения в проектах и компаниях' : live ? 'Действия жителей в порядке поступления' : n ? 'Выпуск на '+dateLine(n.date) : R.news.error ? 'Нет ответа сервера' : 'Загружаем выпуск…';
    host.innerHTML=`<div class="page rd rd-news">
      ${pageHead('Новости',when,`<div class="seg" id="nw-mode" role="group" aria-label="Источники">${modes.map(([id,name])=>`<button data-v="${id}" id="nw-${id}" class="${F.mode===id?'on':''}" aria-pressed="${F.mode===id}">${name}</button>`).join('')}</div>`)}
      <div class="rd-layout">
        <aside class="rd-rail" aria-label="Фильтры">
          ${digest ? digestRail(F.days) : live ? `<div class="set-row"><div class="grow"><b>Скрыть мысли</b><small>И служебные записи</small></div><button class="sw${F.hideThink?' on':''}" id="nw-think" role="switch" aria-checked="${F.hideThink}" aria-label="Скрыть мысли"></button></div><p class="rd-note">До 160 последних строк из загруженного журнала.</p>` :
          `${queryBox('nw-q',F.q,'Событие, человек, компания')}
          <div class="seg" role="group" aria-label="Порог важности" id="nw-imp">${[[1,'Все'],[2,'Важные'],[3,'Главные']].map(([id,label])=>`<button data-v="${id}" class="${F.imp===id?'on':''}" aria-pressed="${F.imp===id}">${label}</button>`).join('')}</div>
          <div class="rd-found"><span id="nw-summary" role="status"></span><button class="ent" id="nw-clear" data-nw-clear hidden>Сбросить</button></div>
          <div class="rd-kinds" role="group" aria-label="Темы выпуска">${kinds.map(k=>{
            const m=Object.hasOwn(NEWS_KINDS,k)?NEWS_KINDS[k]:{ru:k,c:'#b9b5ca'};
            return `<button class="kind-btn${F.kinds.includes(k)?' on':''}" data-k="${esc(k)}" aria-pressed="${F.kinds.includes(k)}"><i class="dot" style="--c:${m.c}"></i>${esc(m.ru)}<span class="cnt">${counts.get(k)||0}</span></button>`;
          }).join('')}</div>`}
        </aside>
        <section class="rd-main" id="nw-feed" aria-label="${digest?'Сводка':live?'Живая лента':'Выпуск новостей'}" tabindex="-1"></section>
      </div></div>`;
    fill();restore();
  }
  const enterSearch=debounce(fill,120);
  page.on(host,'input',e=>{ if (e.target.id==='nw-q') {F.q=e.target.value;shown=80;save();enterSearch();} });
  page.on(host,'click',e=>{
    const b=e.target.closest('button'); if (!b) return;
    if (b.id==='nw-retry') {fill();return;}
    if (b.closest('#nw-period')) {
      F.days=Number(b.dataset.days);save();shell();$('#days-'+F.days)?.focus({preventScroll:true});return;
    }
    if (b.closest('#nw-mode') || b.hasAttribute('data-nw-live')) {
      enterSearch.cancel(); F.mode=b.dataset.v||'live'; save(); shell(); $('#nw-'+F.mode)?.focus({preventScroll:true}); return;
    }
    if (b.hasAttribute('data-nw-clear')) {
      enterSearch.cancel(); Object.assign(F,{kinds:[],imp:1,q:''}); shown=80;save();shell();$('#nw-q')?.focus();return;
    }
    if (b.id==='nw-more') {shown+=80;fill();return;}
    if (b.matches('.kind-btn')) {
      const k=b.dataset.k;
      F.kinds=F.kinds.includes(k)?F.kinds.filter(x=>x!==k):[...F.kinds,k];
      b.classList.toggle('on',F.kinds.includes(k));b.setAttribute('aria-pressed',String(F.kinds.includes(k)));
    } else if (b.closest('#nw-imp')) {
      F.imp=Number(b.dataset.v);
      for(const x of $('#nw-imp').children){x.classList.toggle('on',x===b);x.setAttribute('aria-pressed',String(x===b));}
    } else if (b.id==='nw-think'||b.hasAttribute('data-show-thoughts')) {
      F.hideThink=!F.hideThink;$('#nw-think').classList.toggle('on',F.hideThink);$('#nw-think').setAttribute('aria-checked',String(F.hideThink));
    } else return;
    shown=80;save();fill();
  });
  page.watch([R.news],()=>{
    if (F.mode==='digest' && $('#nw-feed')) return;
    if (last===R.news.version && !R.news.error && $('#nw-feed')) return;
    last=R.news.version;shell();
    if (R.news.value && F.mode==='news') markNewsSeen();
  });
  let worldVersion=R.world.version;
  page.watch([R.world],()=>{
    if (worldVersion===R.world.version) return;
    worldVersion=R.world.version;
    if (F.mode==='digest') fill();
  });
  const liveUpd=debounce(()=>{if(F.mode==='live') fill();},900);
  page.watch(['events','conn'],liveUpd);
  page.cleanup(()=>{enterSearch.cancel();liveUpd.cancel();});
  R.news.ensure();
  return page;
}
