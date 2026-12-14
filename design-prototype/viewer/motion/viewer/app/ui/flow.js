// Закладка показывает смену выбора, не двигая сам текст и область нажатия.
// ESM регистрирует обработчики один раз; правила действуют только внутри шести страниц.
import { bus, R } from '../core/store.js';

const rules=document.createElement('style');
rules.textContent=`
  #view .page:is(.rd,.ec) { animation:none }
  body.no-motion #view :is(.rd,.ec) *,body.no-motion #view :is(.rd,.ec) *::before,
  body.no-motion #view :is(.rd,.ec) *::after { animation:none!important; transition:none!important }
  @media (prefers-reduced-motion: reduce) {
    #view :is(.rd,.ec) *, #view :is(.rd,.ec) *::before, #view :is(.rd,.ec) *::after {
      animation:none!important;transition:none!important
    }
  }
`;
document.head.append(rules);
const reduce=window.matchMedia?.('(prefers-reduced-motion: reduce)');
const motion=()=>!reduce?.matches && !document.body.classList.contains('no-motion') && typeof window.Element?.prototype.animate==='function';
const easing='cubic-bezier(.23,.65,.24,1)';
let mark=null, wash=null, next=0;
function stop(){
  cancelAnimationFrame(next);
  mark?.cancel();mark=null;
  wash?.cancel();wash=null;
}
function hint(target){
  if(!target || !motion())return;
  wash?.cancel();
  wash=target.animate([{opacity:.74},{opacity:1}],{id:'aiw-ink',duration:180,easing});
  wash.onfinish=()=>{wash=null;};
}
function bookmark(from,to,vertical){
  if(!from || !to || !motion())return;
  const r=to.getBoundingClientRect();
  if(!r.width || !r.height || r.bottom>innerHeight || r.top<0)return;
  const dx=(from.x+from.width/2)-(r.x+r.width/2),dy=(from.y+from.height/2)-(r.y+r.height/2);
  if(Math.abs(dx)+Math.abs(dy)<2 || Math.abs(dx)>240 || Math.abs(dy)>112)return;
  const line=document.createElement('i');
  line.setAttribute('aria-hidden','true');
  line.className='aiw-bookmark';
  const w=vertical?2:Math.min(32,r.width-8),h=vertical?Math.min(22,r.height-6):2;
  const x=vertical?r.x+1:r.x+(r.width-w)/2,y=vertical?r.y+(r.height-h)/2:r.bottom-2;
  line.style.cssText=`position:fixed;pointer-events:none;z-index:10;left:${x}px;top:${y}px;width:${w}px;height:${h}px;border-radius:4px;background:#ffe5ae;box-shadow:0 0 7px #ffbf667d`;
  document.body.append(line);
  mark=line.animate([
    {transform:`translate(${dx}px,${dy}px)`,opacity:.12},
    {opacity:1,offset:.4},
    {transform:'translate(0,0)',opacity:1,offset:.72},
    {transform:'translate(0,0)',opacity:0}
  ],{id:'aiw-mark',duration:240,easing});
  mark.onfinish=mark.oncancel=()=>{line.remove();if(mark?.effect.target===line)mark=null;};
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
const changes=[
  ['#nw-imp button,#nw-mode button,.rd-kinds button,[data-nw-clear],#nw-think,[data-show-thoughts],[data-nw-live]','#nw-feed'],
  ['#sx-viral,[data-topic],[data-sx-reset],[data-author],.rd-social [data-clear]','.rd-social .rd-main'],
  ['.thread[data-k],[data-ch-reset]','.rd-chats .chat-pane'],
  ['#bz-status button,#bz-view button,#bz-reset,#bz-arch','#bz-body'],
  ['#ex-status button,#ex-reset','#ex-tbl'],
  ['#ex-range button,#ex-scale button','#ex-chart'],
  ['#rk-sec button,.rk-item[data-l],#rk-lim','.ec-rk-paper'],
  ['.ec-components summary',null],
];
function begin(e){
  const b=e.target.closest?.('button,summary,select');
  if(!b||!b.closest('#view .page:is(.rd,.ec)')||b.disabled||b.matches('select')!==(e.type==='change'))return;
  stop();
  const hit=changes.find(([s])=>b.matches(s));
  if(!hit)return;
  const group=b.closest('.seg[id]'),rail=b.closest('.ec-rk-list,.chat-list');
  const scope=group||rail;
  if(scope&&b.matches('[aria-pressed=true]'))return;
  const old=scope?.querySelector('button[aria-pressed=true]')?.getBoundingClientRect();
  const selected=group?'#'+group.id+' button.on':rail?'.'+rail.classList[0]+' button.on':null;
  const route=location.hash.split('?')[0];
  next=requestAnimationFrame(()=>{
    if(!motion()||location.hash.split('?')[0]!==route)return;
    const destination=hit[1]?document.querySelector('#view '+hit[1]):b.closest('details[open]')?.querySelector('.fb-chips');
    if(!destination)return;
    hint(destination);
    if(selected)bookmark(old,document.querySelector('#view '+selected),Boolean(rail));
  });
}
document.addEventListener('click',begin,true);
document.addEventListener('change',begin,true);
document.addEventListener('click',e=>{
  const b=e.target.closest?.('#view :is(.rd,.ec) button[data-retry]');
  if(b&&!b.disabled)retry(b);
});
document.addEventListener('keydown',e=>{if(e.key==='Escape')stop();},true);
document.addEventListener('scroll',()=>mark?.cancel(),true);
window.addEventListener('resize',stop);
reduce?.addEventListener?.('change',stop);
bus.on('route',stop);
