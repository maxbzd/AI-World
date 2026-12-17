// Режим наблюдения: список переписок и чтение сообщений, без ввода за жителя.
import { esc,nf,count,plural,short,dayKey,timeOf,shortDate,debounce } from '../core/util.js';
import { R,residentName,resident,bus } from '../core/store.js';
import { route,setParams } from '../core/router.js';
import { SX,derive,loadHistory } from '../core/social.js';
import { avatar } from '../core/dict.js';
import { reader } from '../accessibility/conversation.js';
import { textMatch } from '../core/translit.js';
import { pageHead,emptyState,errorBox,skeletonRows,createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { currentAuthor,capture,queryBox,historyNotice,retryHistory,dateLine } from '../ui/reading.js';

const delay=min=>min<1?'сразу':min<90?`через ${Math.round(min)} мин`:min<2160?`через ${Math.round(min/60)} ч`:`через ${Math.round(min/1440)} дн`;
const first=id=>residentName(id).split(' ')[0];
let previousKey=null;
export default function mount(host) {
  const page=createPage(host,{fill:true});
  const access=reader(page,host);
  let q='',shown=120,lastA=route.params.a,visible=150,current=previousKey;
  const $=s=>host.querySelector(s);

  function thread(th) {
    const person=id=>`<button class="ent" data-r="${id}" data-rdkey="person-${id}">${esc(residentName(id))}</button>`;
    const left=th.msgs.length-visible;
    const label=count(th.msgs.length,'сообщение','сообщения','сообщений');
    let out=`<div class="chat-head">${avatar(residentName(th.a),36)}${avatar(residentName(th.b),36)}<div class="grow">
      <div>${person(th.a)} <span class="dim">↔</span> ${person(th.b)}</div>
      <small class="dim">${label}${th.wakes?` · ${nf(th.wakes)} ${plural(th.wakes,'разбудило','разбудили','разбудили')} получателя`:''}</small></div></div>
      <div class="chat-body" tabindex="0" aria-label="Сообщения">
       ${left>0?`<button class="btn sm" id="ch-older">Ранее · ещё ${nf(Math.min(150,left))}</button>`:''}`;
    let last=null;
    for (const m of th.msgs.slice(-visible)) {
      const day=dayKey(m.date);
      if (last!==day) { out+=`<div class="chat-day">${dateLine(day)}</div>`;last=day; }
      out+=`<div class="msg ${m.from===th.a?'l':'r'}" data-seq="${m.seq}"><div class="bub"><b>${esc(first(m.from))}</b>${esc(m.text)}<time>${esc(timeOf(m.date))}</time></div>`;
      if(m.woke) {
        const thought=m.woke.thought&&!/wrote to me/.test(m.woke.thought)?' · «'+esc(short(m.woke.thought,80))+'»':'';
        out+=`<div class="wake">${icon('bolt')}<span>Разбудило ${esc(first(m.to))} · ${delay(m.woke.t-m.t)}${thought}</span></div>`;
      }
      out+='</div>';
    }
    return out+'</div>';
  }

  function render({older=false}={}) {
    const w=R.world.value;
    if(!w) {host.innerHTML=`<div class="page">${pageHead('Переписки','Загружаем…')}${R.world.error?errorBox(R.world,'мир'):skeletonRows(6)}</div>`;return;}
    derive();
    const author=currentAuthor(route), query=q.trim(), h=SX.history;
    const filtered=Boolean(query||author!=null);
    let threads=SX.threads;
    if(author!=null) threads=threads.filter(t=>t.a===author||t.b===author);
    if(query) threads=threads.filter(t=>textMatch(query,residentName(t.a)+' '+residentName(t.b)));
    const th=threads.find(t=>t.key===current)||threads[0];
    const oldKey=$('.thread.on')?.dataset.k;
    const same=th && oldKey===th.key;
    current=th?.key||null;
    if(current) previousKey=current;
    if(!same) visible=150;
    const snapshot=capture(host);
    const oldBody=$('.chat-body');
    const top=oldBody?.scrollTop||0,height=oldBody?.scrollHeight||0;
    const follow=!oldBody||height-oldBody.clientHeight-top<16;
    const listY=$('.chat-list')?.scrollTop||0,listX=$('.chat-list')?.scrollLeft||0;
    const woke=SX.msgs.filter(m=>m.woke).length;
    const total=count(SX.threads.length,'диалог','диалога','диалогов');
    const info=SX.msgs.length?` · ${Math.round(woke/SX.msgs.length*100)}% сообщений разбудили адресата`:'';
    const reset='<button class="btn" data-ch-reset>Все диалоги</button>';
    let empty;
    if(h.state==='loading') empty=emptyState('chats','Загружаем переписки','Сообщения поступают из истории событий.');
    else if(h.state==='error') empty=emptyState('alert','История недоступна','Не удалось проверить, есть ли сообщения.','<button class="btn" data-retry-history>Повторить</button>');
    else if(filtered) empty=emptyState('search','Нет совпадений','Снимите фильтр участника или измените имя в поиске.',reset);
    else empty=emptyState('chats','В истории пока нет переписок','Здесь можно будет прочитать разговоры жителей, когда они начнут общаться.','<button class="btn" data-go="people">К жителям</button>');
    host.innerHTML=`<div class="page rd rd-chats fit">
      ${pageHead('Переписки',total+info,historyNotice())}
      ${author!=null?`<div class="rd-selected"><button class="chip gold lg" data-clear aria-label="Снять фильтр участника">${esc(residentName(author))}${icon('close')}</button></div>`:''}
      <div class="chat-layout">
        <aside class="rd-contacts">
          ${queryBox('ch-q',q,'Поиск по имени')}
          ${filtered?`<div class="rd-found"><span role="status">Найдено ${nf(threads.length)} из ${nf(SX.threads.length)}</span><button class="ent" data-ch-reset>Сбросить</button></div>`:''}
          <div class="chat-list" aria-label="Диалоги">
          ${threads.slice(0,shown).map(t=>{
            const m=t.msgs.at(-1);
            return `<button class="thread${t.key===current?' on':''}" data-k="${t.key}" data-rdkey="thread-${t.key}" aria-pressed="${t.key===current}">
              <span class="pair">${avatar(residentName(t.a),32,resident(t.a)?.alive!==false)}${avatar(residentName(t.b),26,resident(t.b)?.alive!==false)}</span>
              <span class="tb"><span class="r1"><b class="ellipsis">${esc(first(t.a))} ↔ ${esc(first(t.b))}</b><time>${esc(shortDate(m.date))}</time></span>
              <span class="pv">${esc(first(m.from))}: ${esc(short(m.text,70))}</span></span><span class="tcnt">${nf(t.msgs.length)}</span></button>`;
          }).join('')}
          ${threads.length>shown?`<div class="load-more"><button class="btn sm" id="ch-more">Ещё ${nf(Math.min(120,threads.length-shown))} из ${nf(threads.length-shown)}</button></div>`:''}
          </div>
        </aside>
        <section class="chat-pane" aria-label="Разговор">${th?thread(th):empty}</section>
      </div></div>`;
    access?.decorate(threads,th);
    $('.chat-list').scrollTop=listY;$('.chat-list').scrollLeft=listX;
    const body=$('.chat-body');
    if(body) body.scrollTop=older?top+body.scrollHeight-height:!same||follow?body.scrollHeight:top;
    snapshot();
    if(older && !$('#ch-older')) body?.focus({preventScroll:true});
  }
  function clearAuthor(){
    const params={...route.params};delete params.a;
    if (route.params.a!=null) setParams(params); else render();
  }
  const refresh=debounce(render,125);
  page.on(host,'input',e=>{if(e.target.id==='ch-q'){q=e.target.value;shown=120;refresh();}});
  page.on(host,'click',e=>{
    const b=e.target.closest('button'); if(!b)return;
    if(b.dataset.k){current=b.dataset.k;render();access?.selected();return;}
    if(b.id==='ch-more'){shown+=120;render();return;}
    if(b.id==='ch-older'){visible+=150;render({older:true});return;}
    if(b.hasAttribute('data-clear')){clearAuthor();return;}
    if(b.hasAttribute('data-ch-reset')){q='';shown=120;clearAuthor();$('#ch-q')?.focus();}
  });
  retryHistory(page,host);
  page.watch([R.world,'social'],render);
  page.cleanup(bus.on('route',()=>{if(route.page==='chats' && route.params.a!==lastA){lastA=route.params.a;shown=120;render();}}));
  page.cleanup(()=>refresh.cancel());
  R.world.ensure();loadHistory();
  return page;
}
