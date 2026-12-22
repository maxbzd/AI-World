// In-page motion only. All navigation, business logic, form ownership,
// keyboard commands and final content remain with the existing renderers.
import { bus, R } from '../core/store.js';

const sheet = document.createElement('link');
sheet.rel='stylesheet';
sheet.href=new URL('../css/act-motion.css',import.meta.url).href;
document.head.append(sheet);

const media=matchMedia('(prefers-reduced-motion: reduce)');
const allowed=()=>!media.matches && !document.hidden && !document.body.classList.contains('no-motion')
  && !!Element.prototype.animate;
const ease='cubic-bezier(.18,.78,.24,1)';
const glide='cubic-bezier(.65,0,.2,1)';
const pending=new Set();
let frame=0, line=null, watch=null, timer=0;
function endTrack() {
  if(!line)return;
  const current=line;
  line=null;
  current.node.remove();
  current.fx.cancel();
}
function stop(){
  cancelAnimationFrame(frame);
  clearTimeout(timer);
  watch?.disconnect();
  watch=null;
  endTrack();
  for(const fx of pending)fx.cancel();
  pending.clear();
}
// A finished animation has no retained fill. Repeated input never queues
// another copy, and motion is cosmetic: it cannot block a user action.
function ink(el,id,frames,duration=235,delay=0,easing=ease) {
  if(!el?.isConnected||!allowed())return;
  const fx=el.animate(frames,{duration,delay,easing,fill:'backwards',id:'flow-'+id});
  pending.add(fx);
  const done=()=>pending.delete(fx);
  fx.finished.then(done,done);
  return fx;
}
function light(el,tone='255,205,126') {
  if(!el?.isConnected||!allowed())return;
  const old=getComputedStyle(el).boxShadow;
  const shadow=old==='none'?'':old+',';
  ink(el,'confirm',[0,.19,0].map(a=>({boxShadow:shadow+`inset 0 0 20px rgba(${tone},${a})`})),255);
}
function lift(el,x,y,index=0,delay=0) {
  ink(el,'detail',[{translate:`${x}px ${y}px`,opacity:.57},{translate:'0px 0px',opacity:1}],
    245,Math.min(108,delay+index*26));
}
function hint(el) {
  ink(el,'ink',[{opacity:.72},{opacity:1}],185);
}
function few(parent,selector,limit=4,fromEnd=false){
  if(!parent)return [];
  const box=parent.getBoundingClientRect();
  const all=parent.querySelectorAll(selector), result=[];
  // Keep costs independent of the length of a full ledger or chat history.
  for(let i=0;i<Math.min(all.length,22)&&result.length<limit;i++){
    const el=all[fromEnd?all.length-1-i:i], b=el.getBoundingClientRect();
    if(b.width&&b.height&&b.bottom>Math.max(0,box.top)&&b.top<Math.min(innerHeight,box.bottom))result.push(el);
  }
  return fromEnd?result.reverse():result;
}
function engrave(el,delay){
  if(!el?.getTotalLength)return;
  const span=Math.ceil(el.getTotalLength());
  if(!span)return;
  ink(el,'engrave',[
    {strokeDasharray:span+' '+span,strokeDashoffset:String(span)},
    {strokeDasharray:span+' '+span,strokeDashoffset:'0'}
  ],342,delay);
}
function unveil(page,scope) {
  if(!scope?.isConnected||!allowed())return;
  if(page==='chats'){
    const room=scope.querySelector('.chat-body');
    const bubbles=few(room,'.msg .bub',4,true);
    if(bubbles.length){
      few(scope,'.chat-head .avatar',2).forEach((el,i)=>lift(el,i?9:-9,0,i));
      bubbles.forEach((el,i)=>lift(el,el.parentElement.classList.contains('r')?11:-11,4,i));
      return;
    }
  }
  if(page==='stats'){
    const seal=scope.querySelector('.cs-seal svg');
    ink(seal,'seal',[{rotate:'-17deg',scale:'.88'},{rotate:'0deg',scale:'1'}],410);
    // Only engrave the topic insignia. Keep true bar lengths, amounts and
    // axis locations legible from the first frame, even on a 500-person day.
    engrave(seal?.querySelector('circle'),0);
    engrave(seal?.querySelector('path'),58);
    few(scope,'.cs-bar-bg i,.cs-age li i,.cs-strip i',5).forEach((el,i)=>{
      ink(el,'measure',[{opacity:.5},{opacity:getComputedStyle(el).opacity}],220,i*24);
    });
    lift(scope.querySelector('.cs-main-value>b'),0,8);
    lift(scope.querySelector('.cs-context h2'),9,0,2);
    return;
  }
  if(page==='dossier'){
    scope=scope.closest('.dr-body')||scope;
    // The portrait's flight belongs to world-motion. Only the ink follows.
    lift(scope.querySelector('.rh-main h2,.ch h2'),10,0,0,50);
    few(scope,'.rh-kpis b,.ch-price>b').forEach((el,i)=>lift(el,0,5,i,27));
    return;
  }
  const selectors={
    news:'.news .n-ico,.live-line .dot',
    social:'.sx-post .avatar',
    rankings:'.rk-row .rk-pl',
    people:'.name-cell .avatar,.pcard .top .avatar',
    business:'.name-cell .dot,.ec-team .avatar,.bcard .ticker,.bcard .meta .avatar,.tbl .ticker',
    exchange:'.tbl .ticker,.ec-index h2,.ec-market-head b',
    editor:'.gw-tile:not([hidden]) .gw-glyph',
    tab:'.rs>h4,.turn-head h4,.turn-line>h4,.soc-top>b',
    settings:'.pr [data-panel]:not([hidden]) h2,.pr [data-panel]:not([hidden]) h3',
    phone:'article small',
  };
  const hits=few(scope,selectors[page]||'.empty h4',5);
  if(!hits.length) {
    const fallback=scope.querySelector('.empty h4,.gw-validation:not(:empty),.turn-line h4');
    if(fallback)lift(fallback,0,5);
    else hint(scope);
    return;
  }
  hits.forEach((el,i)=>{
    if(page==='rankings'&&i<3){
      const medal=el.closest('.rk-row:is(.p1,.p2,.p3)')?.querySelector('.bg');
      if(medal)ink(medal,'podium',[{opacity:.2},{opacity:1,offset:.62},{opacity:getComputedStyle(medal).opacity}],325,i*31);
    }
    if(el.matches('h2,h3,h4,small'))lift(el,9,0,i);
    else ink(el,'cadence',[{scale:'.74',opacity:.42},{scale:'1.04',opacity:1,offset:.7},{scale:'1',opacity:1}],250,24*i);
  });
}
const surfaces={
  news:'#nw-feed',social:'.rd-social .rd-main',chats:'.chat-pane',business:'#bz-body',
  exchange:'#ex-tbl',rankings:'.ec-rk-paper',stats:'#cs-panel',settings:'.pr',people:'#pp-body'
};
// Only for a successful page hand-off, not every live snapshot. Observe the
// first usable render for a short time; never keep subscriptions to a page.
function ready(root,selector,page) {
  if(!root||!allowed())return;
  const tryOnce=()=>{
    const node=root.querySelector(selector);
    if(!node||node.hidden||node.querySelector('.skel'))return false;
    watch?.disconnect();watch=null;
    clearTimeout(timer);
    unveil(page,node);
    return true;
  };
  if(tryOnce())return;
  const observer=watch=new MutationObserver(tryOnce);
  observer.observe(root,{subtree:true,childList:true});
  timer=setTimeout(()=>{observer.disconnect();if(watch===observer)watch=null;},520);
}
export function landContent(host,page) {
  // Overview, city, planet and catalogue portraits already have their own
  // route choreography; never apply a second entrance to the same actor.
  if(!allowed()||host.hidden||!surfaces[page]||page==='people'||document.querySelector('.drawer.open'))return;
  stop();
  frame=requestAnimationFrame(()=>{
    if(!allowed()||host.hidden)return;
    const target=surfaces[page]+',.page.ec>.empty,.page.rd>.empty';
    ready(host,target,page);
  });
}

// Travel on the actual rail. A local, pointer-transparent underline stays
// attached to a scrolling menu even during zoom, toasts or cold rerenders.
// No cloned labels, duplicate IDs or fixed overlays in the document body.
const rails=['.dr-tabs','.cs-tabs','.turn-cats','.soc-nav','.gw-domains','.resident-phone nav',
  '.ec-rk-list','.chat-list','#st-sections','#st-density'];
const active='button:is([aria-pressed=true],[aria-selected=true],.on,.primary)';
function before(b) {
  const seg=b.closest('.seg[id]');
  const rail=seg?'#'+CSS.escape(seg.id):rails.find(k=>b.closest(k));
  const selected=rail&&b.closest(rail)?.querySelector(active);
  if(!selected)return null;
  return {rail,old:selected.getBoundingClientRect(),same:selected===b};
}
function travel(track) {
  if(!track||!allowed())return;
  const {rail,old}=track;
  const row=document.querySelector(rail), target=row?.querySelector(active);
  if(!target||!sheet.sheet||getComputedStyle(row).position==='static')return;
  const box=row.getBoundingClientRect(), now=target.getBoundingClientRect();
  if(!now.width||!now.height||now.top<0||now.bottom>innerHeight)return;
  const vertical=rail==='.chat-list'||rail==='.ec-rk-list';
  const center=b=>vertical?b.top+b.height/2:b.left+b.width/2;
  const delta=center(old)-center(now);
  if(Math.abs(delta)<2||Math.abs(delta)>(vertical?box.height:box.width))return;
  if(!vertical&&Math.abs(old.top-now.top)>12)return;
  const w=vertical?2:Math.max(6,Math.min(40,now.width-12));
  const h=vertical?Math.min(30,now.height-5):2;
  const x=now.left-box.left-row.clientLeft+row.scrollLeft+(vertical?1:(now.width-w)/2);
  const y=now.top-box.top-row.clientTop+row.scrollTop+(vertical?(now.height-h)/2:now.height-3);
  const node=document.createElement('i');
  node.className='flow-trace';
  node.setAttribute('aria-hidden','true');
  Object.assign(node.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'});
  row.append(node);
  const move=(d,scale)=>vertical?`translateY(${d}px) scaleY(${scale})`:`translateX(${d}px) scaleX(${scale})`;
  const fx=ink(node,'trace',[
    {transform:move(delta,.7),opacity:.45},
    {transform:move(delta*.52,1.45),opacity:1,offset:.40},
    {transform:move(0,1),opacity:1,offset:.76},
    {transform:move(0,.52),opacity:0}
  ],276,0,glide);
  if(!fx){node.remove();return;}
  line={node,fx};
  const done=()=>{node.remove();if(line?.node===node)line=null;};
  fx.finished.then(done,done);
}

function retry(btn){
  const res=R[btn.dataset.retry];
  if (!res?.subscribe)return;
  const route=location.hash;
  // Действие слушаем после createPage: импорт загрузчика может завершиться
  // позднее первого animationFrame. Этот индикатор — только состояние запроса.
  const text=btn.textContent,width=btn.style.inlineSize,busy=btn.getAttribute('aria-busy');
  btn.style.inlineSize=btn.getBoundingClientRect().width+'px';
  btn.disabled=true;btn.setAttribute('aria-busy','true');btn.textContent='Запрос…';
  const clean=()=>{
    off();leave();
    btn.style.inlineSize=width;btn.disabled=false;btn.textContent=text;
    if(busy===null)btn.removeAttribute('aria-busy');else btn.setAttribute('aria-busy',busy);
  };
  const leave=bus.on('route',clean);
  const off=res.subscribe(()=>{
    if(res.loading)return;
    clean();
    requestAnimationFrame(()=>{
      if(location.hash!==route)return;
      if(res.error)return;
      const result=document.querySelector('#view :is(#nw-feed,.rd-social .rd-main,.chat-pane,#bz-body,#ex-tbl,.ec-rk-paper)');
      if(result)hint(result);
    });
  });
}

// A committed control change is the only trigger. Text input, automatic
// refreshes and network activity cannot keep replaying a full list animation.
const changes=[
  ['#nw-imp button,#nw-mode button,.rd-kinds button,[data-nw-clear],#nw-think,[data-show-thoughts],[data-nw-live]','news'],
  ['#sx-viral,[data-topic],[data-sx-reset],[data-author],.rd-social [data-clear]','social'],
  ['.thread[data-k],[data-ch-reset],#ch-older','chats'],
  ['#bz-status button,#bz-view button,#bz-reset,#bz-arch,[data-reset-bz],#bz-body th.sortable','business'],
  ['#ex-status button,#ex-reset,[data-reset-ex],#ex-tbl th.sortable','exchange'],
  ['#ex-range button,#ex-scale button','chart'],
  ['#rk-sec button,.rk-item[data-l],#rk-lim','rankings'],
  ['#pp-quick button,#pp-view button,#pp-body th.sortable,#pp-reset,#play-reset,.filters select[id^=pp-]','people'],
  ['.dr-tabs button[data-tab]','tab'],
  ['[data-soc]','society'],
  ['.turn-cats button,[data-turn=skill],[data-turn=resume],[data-turn=format],select[data-pick]','turn'],
  ['.cs-tabs [data-cs-tab]','stats'],
  ['#st-sections button,#st-density button','settings'],
  ['.resident-phone [data-mode]','phone'],
  ['.gw-domains button,[data-gact=ops-back]','editor'],
  ['[data-gact=op]','open-op'],
  ['.gw-back [data-pre],.gw-back select,.gw-back input[type=checkbox],.gw-back input[type=radio],[data-gact=selall],[data-gact=selnone]','draft'],
  ['.gw-review [data-confirm=no]','review-back'],
  ['.gw-back [data-gact=close]','god-back'],
  ['.resident-phone [data-exit]','phone-back'],
  ['#page-host summary,.drawer summary','detail'],
];
function response(mode,control) {
  const get=selector=>document.querySelector(selector);
  const target=surfaces[mode]||({
    chart:'#ex-chart',tab:'.drawer.open .dr-content',society:'.drawer.open .society',
    phone:'.resident-phone[open] .phone-scroll',editor:'.gw-back[open] .gw-card-grid',
    turn:'.drawer.open .turn-fields'
  })[mode];
  if(target){
    const pane=get(target);
    if(!pane)return;
    if(mode==='turn'||mode==='society'){
      light(pane);
      lift(pane.querySelector('.soc-amount b,.soc-top>b,.turn-line>b'),0,5);
    }else unveil(mode,pane);
    return;
  }
  if(mode==='detail'){
    const group=control.closest('details[open]');
    if(group)for(const node of [...group.children].filter(n=>!n.matches('summary,[hidden]')).slice(0,4))hint(node);
  }else if(mode==='open-op'){
    const op=get('.gw-back[open] .op:not([hidden])');
    if(op?.dataset.op===control.dataset.key)lift(op.querySelector('.op-h>span'),8,0);
  }else if(mode==='draft'){
    const ledger=get('.gw-back[open] .gw-plan');
    if(!ledger)return;
    if(control.matches('input[data-sel]:checked')){
      const portrait=control.nextElementSibling;
      ink(portrait,'enrol',[{scale:'.87',boxShadow:'0 0 0 0 #92dec180'},
        {scale:'1.06',offset:.65},{scale:'1',boxShadow:'0 0 0 7px #92dec100'}],230);
    }
    light(ledger.querySelector('.gw-extent'));
    few(ledger,'.gw-extent b',2).forEach((el,i)=>lift(el,0,4,i));
    few(ledger,'li button b',3).forEach((el,i)=>lift(el,8,0,i,37));
  }else if(mode==='review-back'&&!get('.gw-review[open]')){
    light(get('.gw-back[open] #gd-go'));
    hint(get('.gw-back[open] .gw-plan'));
  }else if(mode==='god-back'&&!get('.gw-back[open]')){
    light(get('.drawer.open .god-btn')||get('#pp-god')||get('#god'));
  }else if(mode==='phone-back'&&!get('.resident-phone[open]')){
    light(get('.drawer.open [data-act=phone]'),'146,222,193');
  }
}
function begin(e) {
  const b=e.target.closest?.('button,summary,select,input,th.sortable');
  if(!b||b.disabled||!allowed()||b.closest('[inert]'))return;
  const field=b.matches('select,input');
  if(field!==(e.type==='change'))return;
  const hit=changes.find(([sel])=>b.matches(sel));
  if(!hit)return;
  const track=before(b);
  if(track?.same)return;
  stop();
  frame=requestAnimationFrame(()=>{
    if(!allowed())return;
    response(hit[1],b);
    travel(track);
  });
}
function keys(e){
  if(e.key==='Escape'){
    const mode=document.querySelector('.gw-review[open]')?'review-back':
      document.querySelector('.gw-back[open]')?'god-back':
      document.querySelector('.resident-phone[open]')?'phone-back':null;
    stop();
    if(mode&&allowed())frame=requestAnimationFrame(()=>response(mode));
    return;
  }
  if(e.ctrlKey||e.altKey||e.metaKey||!allowed())return;
  if(e.target.closest?.('#st-sections button')&&['Home','End','ArrowLeft','ArrowRight'].includes(e.key)){
    const track=before(e.target);
    stop();
    frame=requestAnimationFrame(()=>{if(allowed()){travel(track);response('settings');}});
  }
}
// Re-rendering the roster while typing recreates its header and potentially
// hundreds of checked inputs. Mark the opening artwork once per actual dialog.
document.addEventListener('animationstart',e=>{
  if(e.animationName!=='ac-wake'||!e.target.matches('.gd-workbench')||!allowed())return;
  for(const el of e.target.querySelectorAll('.gw-head,.gw-seal,.gw-step,.gw-heading h2'))el.classList.add('ac-first');
});
document.addEventListener('click',begin,true);
document.addEventListener('change',begin,true);
document.addEventListener('click',e=>{
  const b=e.target.closest?.('#view :is(.rd,.ec) button[data-retry]');
  if(b&&!b.disabled)retry(b);
});
document.addEventListener('keydown',keys,true);
document.addEventListener('scroll',endTrack,true);
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});
document.addEventListener('aiw:settings',()=>{if(!allowed())stop();});
window.addEventListener('resize',stop);
window.addEventListener('pagehide',stop);
media.addEventListener?.('change',stop);
new MutationObserver(()=>{if(!allowed())stop();}).observe(document.body,{attributes:true,attributeFilter:['class']});
bus.on('route',({route,prev})=>{
  if(prev?.page===route.page&&prev.r===route.r&&prev.c===route.c)return;
  stop();
  if((route.r!=null||route.c!=null)&&allowed()){
    frame=requestAnimationFrame(()=>{
      const drawer=document.querySelector('.drawer.open');
      if(drawer&&allowed())ready(drawer,'.dr-content','dossier');
    });
  }
});
