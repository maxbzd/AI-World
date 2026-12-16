// R6 public-only center. Never use the mixed event stream for this screen.
import { R, state, residentName } from '../core/store.js';
import { defaults, decode, storageKey, sections, topicLabel } from '../core/inbox.js';
import { createPage, pageHead, emptyState, skeletonRows } from '../ui/kit.js';
import { esc, count } from '../core/util.js';

const clock = t => [Math.floor(t / 60) % 24,t % 60].map(x=>String(x).padStart(2,'0')).join(':');
const date = t => {
  const d = new Date(Date.UTC(2019,0,1,0,t));
  return d.toLocaleDateString('ru-RU',{timeZone:'UTC',day:'numeric',month:'short'})+' · '+clock(t);
};
const button = (act,label,id='',cls='') =>
  `<button class="btn ${cls}" data-ib="${act}" data-id="${id}">${esc(label)}</button>`;
const heading = pageHead('Входящие','Симуляция · наблюдатель. Только публичные записи за 30 игровых дней.');
const tabs = {now:'Сейчас', later:'Отложено', muted:'Без звука'};

export default function mount(host) {
  const page=createPage(host);
  let epoch=0, key='', prefs, raw, active='now', manual=false, controller, disposed=false;
  let lists, shown=15, backTo=0, frame, identity;
  const root = text => {
    lists=null;
    host.innerHTML=`<section class="page ib">${heading}${text}</section>`;
  };
  const focus = selector => {
    const target=host.querySelector(selector), detail=target?.closest('details');
    if (detail) detail.open=true;
    target?.focus();
  };
  const status = (title,msg,control='') =>
    root(emptyState('inbox',title,esc(msg),control));
  function invalidate() {
    epoch++;
    controller?.abort();
    frame=null;
  }
  function stale() {
    invalidate();
    status('Мир изменился','Перезагрузите страницу, чтобы не открыть запись из другого сохранения.',
      button('reload','Перезагрузить'));
  }
  function storageError() {
    invalidate();
    status('Настройки недоступны','Проверьте хранилище браузера. Мир не изменён.',
      button('retry','Повторить')+button('reset','Сбросить настройки входящих'));
  }
  function save(next) {
    try {
      if (localStorage.getItem(key)!==raw) {load();return false;}
      localStorage.setItem(key,JSON.stringify(next));
      return true;
    } catch {storageError();return false;}
  }
  function card(g,i) {
    const a=g.key.author, first=g.sources[0], total=g.sources.length;
    const label = active==='later' ? 'До '+date(prefs.later[first.ticket]) : date(first.at);
    const info = g.key.priority==='important' ? 'Из подписок' : 'Публикация';
    const options = total>1 ? `<details><summary>Все источники · ${total}</summary>
      ${g.sources.map(s=>button('open',date(s.at)+' · №'+s.ticket,s.ticket,'sm')).join('')}</details>` : '';
    return `<article class="ib-row">
      <div class="ib-who"><span>${info}</span><strong>${esc(residentName(a))}</strong>
      <small>${esc(label)}</small></div>
      <div class="ib-topic"><h2>${esc(topicLabel(g.key.topic.id))}</h2>${options}</div>
      <div class="ib-actions">
      ${button('open',total>1?'Открыть последнюю':'Открыть',first.ticket,'gold')}
      ${active==='muted' ? button('sound','Вернуть автора',i) :
        (active==='later'?button('now','Вернуть сейчас',i):button('later','На сутки',i))+
        button('mute','Выключить автора',i)}
      </div></article>`;
  }
  function render(result) {
    const all=sections(result.groups,prefs,result.now_minutes);
    const quiet=result.quiet && !manual;
    const list=all[active];
    const nav=Object.entries(tabs).map(([id,label])=>
      `<button class="btn sm" data-ib="tab" data-id="${id}" aria-pressed="${id===active}">${label} · ${all[id].length}</button>`).join('');
    const limit=result.limited?' · Сохранено до 400 последних публикаций':'';
    const bar=`<div class="ib-bar card">
      <form><strong>Тихие часы</strong>
      <label>с <input name="start" required type="time" value="${clock(prefs.start)}"></label>
      <label>до <input name="end" required type="time" value="${clock(prefs.end)}"></label>
      <button class="btn sm" type="submit">Применить</button></form>
      ${button('off','Выключить входящие','','sm')}
      <small>По времени мира. Одинаковые значения отменяют тишину.${limit}</small>
    </div>`;
    if (quiet) {
      root(bar+emptyState('clock','Тихие часы до '+clock(prefs.end),
        'Напоминаний нет. Можно просмотреть записи вручную.',button('show','Посмотреть сейчас')));
    } else {
      const title = list.length ? '' : emptyState('inbox',active==='now'?'Сейчас пусто':'Здесь пока пусто',
        active==='now'?'Активных публичных уведомлений нет.':'Откройте «Сейчас», чтобы настроить входящие.');
      const summary=`<div class="ib-tabs">${nav}
        ${active==='muted' && prefs.muted.length ? button('unmute','Вернуть всех ('+prefs.muted.length+')','','sm') : ''}</div>
        <div class="ib-sub" role="status">${count(list.length,'группа','группы','групп')} ·
        ${count(list.reduce((n,g)=>n+g.sources.length,0),'запись','записи','записей')} · Сначала подписки</div>`;
      root(bar+summary+title+list.slice(0,shown).map(card).join('')+
        (list.length>shown?button('more','Показать ещё'):''));
      lists=all;
    }
  }
  function source(post) {
    root(`<article class="card ib-source">${button('back','← К входящим')}
      <div class="ib-sub">Публичная запись №${post.id} · ${esc(post.date)}</div>
      <h2>${esc(topicLabel(post.topic))}</h2><strong>${esc(residentName(post.author))}</strong>
      <p>${esc(post.text)}</p></article>`);
    focus('[data-ib=back]');
  }
  function same(a,b) {
    return !!a && !!b && a.world_id===b.world_id && a.digest===b.digest && a.now_minutes===b.now_minutes;
  }
  async function fetchFrame(req,signal) {
    const response=await fetch('/api/inbox',{method:'POST',cache:'no-store',signal,
      headers:{'Content-Type':'application/json','X-AIWorld':'1'},body:JSON.stringify(req)});
    if (response.status===409) return null;
    if (!response.ok) throw Error('status');
    return response.json();
  }
  async function load(id=null, focusAfter='') {
    invalidate();
    if (disposed) return;
    if (document.hidden) {host.replaceChildren();return;}
    const w=R.world.value, rev=epoch;
    if (R.world.error || state.conn==='off') {
      status('Нет связи с миром','Входящие скрыты до обновления.',button('retry','Повторить'));return;
    }
    if (!w || state.run.active) {root(skeletonRows(3));return;}
    if (!w.world_id) {status('Нужно сохранение','Откройте мир в настольном приложении.');return;}
    const box=storageKey(w.world_id,w.seed);
    if (identity && identity!==box) return stale();
    identity=box;
    key=box;
    try { raw=localStorage.getItem(key);prefs=decode(raw); } catch {storageError();return;}
    if (!prefs.enabled) {
      status('Собрать сводку?','Личные сообщения не попадут сюда. Открытие записей не считается действием жителя.',
        button('on','Включить входящие','','gold'));return;
    }
    const req={world_id:w.world_id,digest:w.digest,now_minutes:w.now_minutes,
      source:id,start:prefs.start,end:prefs.end};
    root('<div role="status">Проверяем доступ…</div>'+skeletonRows(3));
    controller=new AbortController();
    const ctl=controller, timeout=setTimeout(()=>ctl.abort(),12000);
    try {
      const result=await fetchFrame(req,ctl.signal);
      if (rev!==epoch) return;
      if (!same(result,req)) return stale();
      // A save can change while the first response is in flight.
      const proof=await fetchFrame({...req,verify:true},ctl.signal);
      if (rev!==epoch) return;
      if (!same(proof,req) || !same(R.world.value,req) || state.run.active) return stale();
      if (localStorage.getItem(key)!==raw) return load();
      frame=req;
      if (id!==null) {
        if (result.post?.id!==id) return stale();
        source(result.post);
      } else {
        render(result);
        if (focusAfter) focus(focusAfter);
      }
    } catch {
      if (rev===epoch) status('Нет ответа','Записи скрыты. Проверьте соединение и повторите.',
        button('retry','Повторить')+button('off','Выключить входящие'));
    } finally {clearTimeout(timeout);}
  }
  page.on(host,'submit',e=>{
    e.preventDefault();
    const data=new FormData(e.target);
    const minutes=k=>{const [h,m]=data.get(k).split(':').map(Number);return h*60+m;};
    manual=false;
    if (save({...prefs,start:minutes('start'),end:minutes('end')})) load(null,'[name=start]');
  });
  page.on(host,'click',e=>{
    const b=e.target.closest('[data-ib]');
    if (!b) return;
    const {ib:action,id}=b.dataset;
    if (action==='reload') return location.reload();
    if (action==='retry') {if (R.world.error) R.world.load();else load();return;}
    if (action==='reset') {
      try {localStorage.removeItem(key);load();}catch {storageError();}
      return;
    }
    if (action==='unmute') {
      if (save({...prefs,muted:[]})) load();
      return;
    }
    if (action==='show') {manual=true;return load();}
    if (action==='tab') {active=id;shown=15;return load(null,`[data-ib=tab][data-id=${CSS.escape(active)}]`);}
    if (action==='more') {shown+=15;return load();}
    if (action==='open') {backTo=+id;return load(backTo);}
    if (action==='back') return load(null,`[data-ib=open][data-id="${backTo}"]`);
    const next=structuredClone(prefs);
    if (action==='on' || action==='off') {
      next.enabled=action==='on';
      active='now';manual=false;
    } else {
      if (!same(frame,R.world.value)) return stale();
      const g=lists?.[active]?.[+id];
      if (!g) return;
      const author=g.key.author;
      if (action==='mute') next.muted.push(author);
      if (action==='sound') next.muted=next.muted.filter(a=>a!==author);
      for (const [k,t] of Object.entries(next.later)) if(t<=frame.now_minutes) delete next.later[k];
      for (const s of g.sources) {
        if (action==='later') next.later[s.ticket]=frame.now_minutes+1440;
        if (action==='now') delete next.later[s.ticket];
      }
    }
    if (save(next)) load(null,`[data-ib=tab][data-id="${active}"]`);
  });
  page.on(host,'keydown',e=>{
    if (e.key==='Escape' && host.querySelector('[data-ib=back]')) {
      e.preventDefault();load(null,`[data-ib=open][data-id="${backTo}"]`);
    }
  });
  page.on(window,'storage',e=>{if (e.key===key || e.key===null) load();});
  // Recheck even if the old tab kept its WebSocket when Desktop changed worlds.
  page.on(window,'focus',async ()=>{
    if (!frame || document.hidden) return;
    const req=frame,rev=epoch;
    try {
      const proof=await fetchFrame({...req,verify:true},AbortSignal.timeout(5000));
      if (epoch===rev && !same(req,proof)) stale();
    } catch { if (epoch===rev) stale(); }
  });
  page.on(document,'visibilitychange',()=>{manual=false;load();});
  page.on(window,'pagehide',()=>{invalidate();host.replaceChildren();});
  page.on(window,'pageshow',e=>{if(e.persisted)load();});
  page.watch([R.world,'run','conn'],()=>{
    if (same(frame,R.world.value) && !state.run.active && state.conn!=='off' && !R.world.error) return;
    manual=false;
    load();
  });
  page.cleanup(()=>{disposed=true;invalidate();});
  return page;
}
