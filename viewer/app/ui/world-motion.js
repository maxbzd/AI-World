// "След света": one-shot, decorative cues. No control relocation, model writes, timers or route transitions.
import { bus, R, resident } from '../core/store.js';
import { route } from '../core/router.js';
import { cityName } from '../core/dict.js';
import { planetId } from '../core/city-route.js';
import { ruDate } from '../core/util.js';

const ease = 'cubic-bezier(.18,.78,.24,1)';
const travel = 'cubic-bezier(.65,0,.2,1)';
const xy = (x,y) => 'translate3d('+x.toFixed(1)+'px,'+y.toFixed(1)+'px,0)';
const find = (selector, root=document) => root.querySelector(selector);
const active = new Set(), jobs = new WeakMap();
const media = matchMedia('(prefers-reduced-motion: reduce)');
let photoTrail, pre, swipe, lastDate, seq=0, installed=false, styled=false;
const allow = () => styled && !media.matches && !document.body.classList.contains('no-motion') &&
  !document.hidden && !!Element.prototype.animate;

function cancelEffects() {
  seq++;
  for (const job of [...active]) job.finish();
}
function passive(el, name, frames, duration, finallyDo, delay=0, easing=ease) {
  if (!allow() || !el) { finallyDo?.(false); return; }
  jobs.get(el)?.finish();
  let a;
  try { a = el.animate(frames, {id:'wm-'+name, duration, delay, easing, fill:'both'}); }
  catch { finallyDo?.(false); return; }
  const job = {
    el, name,
    finish(completed=false) {
      if (!active.delete(job)) return;
      jobs.delete(el);
      el.removeAttribute('data-wm-anim');
      a.cancel();
      finallyDo?.(completed);
    }
  };
  active.add(job);
  jobs.set(el,job);
  el.dataset.wmAnim=name;
  a.finished.then(()=>job.finish(true),()=>job.finish());
  return a;
}
function during(id,fn,limit=240) {
  const start=performance.now();
  function poll() {
    if (id!==seq || !allow() || performance.now()-start>limit) return;
    if (!fn()) requestAnimationFrame(poll);
  }
  requestAnimationFrame(poll);
}
function stamp(node,final=false) {
  if (!node?.isConnected || node.hidden || !node.clientWidth || !node.clientHeight) return null;
  const r=node.getBoundingClientRect();
  let dx=0,dy=0;
  if (final) {
    const drawer=node.closest('.drawer.open');
    if (drawer) {
      const t=getComputedStyle(drawer).transform;
      if (t && t!=='none') try {
        const m=new DOMMatrixReadOnly(t);
        dx=-m.e; dy=-m.f;
      } catch { return null; }
    }
  }
  const p={x:r.left+dx,y:r.top+dy,w:r.width,h:r.height};
  if (p.x+p.w<0 || p.x>innerWidth || p.y+p.h<0 || p.y>innerHeight || p.w<3 || p.h<3) return null;
  return p;
}
const cx=b=>b.x+b.w/2, cy=b=>b.y+b.h/2;
function ornament(kind, pos) {
  const node=document.createElement('span');
  node.className='wm-token wm-'+kind;
  node.setAttribute('aria-hidden','true');
  node.dataset.wmOrnament=kind;
  Object.assign(node.style,{
    left:pos.x+'px',top:pos.y+'px',width:pos.w+'px',height:pos.h+'px',
  });
  document.body.append(node);
  return node;
}
function rim(el, warm=false) {
  if (!el?.isConnected || !allow()) return;
  if (el.matches('#pl-card .pc-h b')) {
    const color=getComputedStyle(el).color;
    const shadow=getComputedStyle(el).textShadow;
    passive(el,'waypoint',[
      {color:'#ffcc78',textShadow:'0 0 16px #ffa553',translate:'-8px 0'},
      {color,textShadow:shadow,translate:'0px 0'}
    ],288);
    return;
  }
  const old=getComputedStyle(el).boxShadow;
  const under=old && old!=='none' ? old+', ' : '';
  const color=warm ? '255,212,153' : '144,232,208';
  const glow=(r,a)=>under+'0 0 0 '+r+'px rgba('+color+','+a+')';
  passive(el,'arrival',[
    {boxShadow:glow(0,.16)}, {boxShadow:glow(2,.8),offset:.33}, {boxShadow:glow(8,0)}
  ],280);
}

// A short signal, not a copy of a portrait or a duplicate clickable city label.
// Sample the same quadratic for the moving head and the tapered tail.
function signal(origin, target, destination, warm=false) {
  if (!origin || !target || !destination?.isConnected || !allow()) return;
  const dx=cx(target)-cx(origin), dy=cy(target)-cy(origin);
  const length=Math.hypot(dx,dy);
  if (length<44) return rim(destination,warm);
  const lift=Math.min(84,Math.max(0,Math.min(cy(origin),cy(target))-30),length*.16);
  const duration=Math.min(430,225+length*.18);
  const token=ornament('signal',{x:cx(origin)-4,y:cy(origin)-4,w:8,h:8});
  if (warm) token.classList.add('wm-gold');
  const traces=Array.from({length:6}, (_,i)=>{
    const bead=document.createElement('i');
    token.append(bead);
    const frames=Array.from({length:17}, (_,step)=>{
      const f=step/16;
      return {transform:xy(dx*f,dy*f-4*lift*f*(1-f))+' scale('+(1-.125*i)+')',
        opacity:(1-i*.13)*Math.min(1,f*9,(1-f)*7)};
    });
    passive(bead,'trail',frames,duration-52,null,i*10,travel);
    return bead;
  });
  passive(token,'signal',[{opacity:1},{opacity:1}],duration,completed=>{
    for (const bead of traces) jobs.get(bead)?.finish();
    token.remove();
    if (completed) rim(destination,warm);
  });
}
function residentIntent(el) {
  if (el.closest('.drawer')) return null;
  const ctl=el.closest('[data-r],[data-scene-open],#pp-body [data-card],#pp-body tr.clickable');
  if (!ctl) return null;
  const raw=ctl.dataset.r || ctl.dataset.sceneOpen || ctl.dataset.card;
  const row=ctl.closest('tr.clickable');
  const id=raw ? Number(raw) : null;
  if (id===null ? !row : !Number.isSafeInteger(id) || !resident(id)) return null;
  const avatar=find('.avatar',ctl) || (row && find('.avatar',row));
  const node=avatar || ctl;
  return {tag:'person',id,node,origin:stamp(node),rowName:row && find('.name-cell b',row)?.textContent};
}
function remember(e) {
  pre=null;
  if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey ||
      e.button!==0 || !(e.target instanceof Element) || !allow()) return;
  pre=residentIntent(e.target);
  const source=e.target.closest('#pl-card [data-go=world],#wd-planet');
  if (!pre && source) {
    const city=planetId(route.params?.city);
    const node=source.id==='wd-planet' ? find('#wd-cities [aria-pressed=true]') : find('#pl-card .pc-h b');
    if (node && city && (!node.dataset.id || planetId(node.dataset.id)===city)) {
      pre={tag:'city',city,origin:stamp(node)};
    }
  }
  if (pre) pre.at=performance.now();
}
function residentCue(r,prev,epoch,seed) {
  if (r.r!=null && r.r!==prev.r && r.c==null) {
    const fromRow=seed?.id===null && r.page==='people' && seed.rowName?.replace(/^★ /,'')===resident(r.r)?.name;
    const src=seed?.tag==='person' && (seed.id===r.r || fromRow) ? seed : null;
    const trail=photoTrail={id:r.r,node:src?.node,page:r.page,origin:src?.origin};
    during(epoch,()=>{
      const avatar=find('.drawer.open .rh-av .avatar');
      const target=stamp(avatar,true);
      if (!target) return false;
      trail.end=target;
      if (trail.origin) signal(trail.origin,target,avatar);
      else rim(avatar);
      return true;
    });
    return;
  }
  if (prev.r!=null && r.r==null && r.c==null && r.page===prev.page && photoTrail?.id===prev.r) {
    const trail=photoTrail;
    photoTrail=null;
    during(epoch,()=>{
      const recovered=find('#overview-population [data-r="'+trail.id+'"] .avatar');
      const node=trail.node?.isConnected ? trail.node : recovered;
      const origin=stamp(node);
      if (origin && trail.end) signal(trail.end,origin,node);
      else if (origin) rim(node);
      return true;
    },130);
  } else if (r.page!==prev.page || r.c!=null) photoTrail=null;
}
function cityCue(r,prev,epoch,seed) {
  if (!['world','planet'].includes(r.page)) return;
  const city=planetId(r.params.city);
  if (!city || (r.page===prev.page && city===planetId(prev.params.city))) return;
  during(epoch,()=>{
    const item=r.page==='planet' ? find('#pl-card:not([hidden]) .pc-h b') : find('#wd-cities [aria-pressed=true]');
    if (!item) return false;
    if (r.page==='world') {
      if (planetId(item.dataset.id)!==city || !find('#wd-frame:not([hidden])')) return false;
    } else if (item.textContent.trim()!==cityName(city)) return false;
    const dest=stamp(item);
    if (!dest) return false;
    if (r.page==='planet') {
      const ink=item.closest('#pl-card').querySelectorAll('.pc-h span,.pc-k b,.pc-p');
      for (const [i,line] of [...ink].entries()) {
        passive(line,'latitude',[
          {opacity:.37,translate:'0 8px',color:'#ffe099'},
          {opacity:1,translate:'0 0',color:getComputedStyle(line).color}
        ],257,null,i*18);
      }
    }
    if (seed?.tag==='city' && seed.city===city && r.page!==prev.page) signal(seed.origin,dest,item,true);
    else rim(item,true);
    return true;
  },460);
}

// A turn of the wheel always belongs to the city that changed. The controls stay
// in their final positions; only the portrait ink moves along the tangent.
const tracks=new WeakMap();
function wheel(orbit, from, to, duration, delay=0, cool=false) {
  tracks.get(orbit)?.finish();
  const ring=document.createElement('span');
  ring.className='wm-orbit'+(cool?' wm-person':'')+(to<from?' wm-reverse':'');
  ring.setAttribute('aria-hidden','true');
  orbit.append(ring);
  passive(ring,'orbit',[
    {opacity:0,transform:'rotate('+from+'deg)'},
    {opacity:1,offset:.18},
    {opacity:.88,offset:.64},
    {opacity:0,transform:'rotate('+to+'deg)'}
  ],duration,()=>ring.remove(),delay,'cubic-bezier(.25,.41,.22,1)');
  const job=jobs.get(ring);
  if (job) tracks.set(orbit,job);
}
function resolveCity(orbit, direction, delay, single=false) {
  if (!stamp(orbit)) return;
  wheel(orbit,-direction*65,direction*270,single?350:435,delay);
  const portraits=orbit.querySelectorAll('.avp-node .avatar');
  portraits.forEach((el,i)=>{
    const a=i*2*Math.PI/portraits.length;
    const q=direction*(single?19:13);
    const x=-q*Math.cos(a)-8*Math.sin(a), y=-q*Math.sin(a)+8*Math.cos(a);
    const order=direction>0?i:portraits.length-1-i;
    passive(el,'portrait',[
      {opacity:.46,translate:x+'px '+y+'px',scale:'.71'},
      {opacity:1,translate:'0px 0px',scale:'1'}
    ],single?230:276,null,delay+order*8);
  });
  for (const el of orbit.querySelectorAll('.avp-city strong,.avp-city span')) {
    passive(el,'city-ink',[{opacity:.55,transform:xy(0,7)},{opacity:1,transform:xy(0,0)}],245,null,delay);
  }
}
const focusAngles=new WeakMap();
function focusOrbit(e) {
  if (e.pointerType==='touch' || route.page!=='overview' || route.r!=null || !allow()) return;
  const button=e.target.closest?.('.avp-node');
  const orbit=button?.closest('.avp-orbit');
  if (!orbit || (e.relatedTarget instanceof Node && button.contains(e.relatedTarget))) return;
  const angle=Math.atan2(parseFloat(button.style.left)-50,50-parseFloat(button.style.top))*180/Math.PI;
  if (!Number.isFinite(angle)) return;
  const from=focusAngles.get(orbit) ?? angle-64;
  const delta=((angle-from+540)%360)-180;
  if (Math.abs(delta)<1) return;
  focusAngles.set(orbit,angle);
  wheel(orbit,from,from+delta,162+Math.abs(delta)*.65,0,true);
}
function fieldChanged(e) {
  if (!allow() || route.page!=='overview' || route.r!=null) return;
  const node=e.target.closest?.('#overview-population [data-pop-key]');
  if (!node || node.disabled) return;
  const code=node.dataset.popKey;
  if (e.type==='change' ? !['town','flag'].includes(code) :
      !/^(?:outside|clear|next|prev|(?:[lr]p|zoom)\d+)$/.test(code)) return;
  const slot=/^[lr]p/.test(code) ? Number(node.dataset.slot) : null;
  const direction=Number(node.dataset.popStep)<0 ? -1 : 1;
  during(seq,()=>{
    if (node.isConnected) return false;
    const groups=document.querySelectorAll('#overview-population .avp-orbit');
    groups.forEach((orbit,i)=>{
      if (slot===null || i===slot) resolveCity(orbit,direction,slot===null ? i*25 : 0,slot!==null);
    });
    return true;
  },145);
}

// Route commits own the dock. Retarget an interrupted sweep from the line the
// player can actually see, not the last link's final position.
function moveDock(from,to,prior) {
  const dock=find('#play-tabs');
  if (!dock || from===to) return;
  const link=page=>[...dock.children].find(el=>el.dataset.page===page);
  const current=link(to);
  const old=stamp(link(from)), next=stamp(current), bounds=stamp(dock);
  const inside=b=>b && b.x>=bounds.x-1 && b.x+b.w<=bounds.x+bounds.w+1;
  if (!bounds || !inside(next)) return;
  const icon=find('.ic',current);
  passive(icon,'dock-icon',[
    {scale:'.83',translate:'0 2px'},
    {scale:'1.09',translate:'0 -3px',offset:.54},
    {scale:'1',translate:'0 0px'}
  ],270);
  if (!prior && !inside(old)) return;
  const a=prior || {x:old.x+3,w:old.w-6}, b={x:next.x+3,w:next.w-6};
  const dx=a.x-b.x, reach=Math.min(67,Math.abs(dx)*.2);
  const ms=Math.min(330,212+Math.abs(dx)*.11);
  const token=ornament('tab',{x:b.x,y:next.y,w:b.w,h:3});
  token.classList.toggle('wm-reverse',dx>0);
  swipe=token;
  dock.dataset.wmActive='true';
  const width=(x,w)=>xy(x,0)+' scaleX('+w/b.w+')';
  passive(token,'tab',[
    {transform:width(dx,a.w)},
    {transform:width(dx*.51-reach/2,(a.w+b.w)/2+reach),offset:.48},
    {transform:width(0,b.w)}
  ],ms,()=>{
    token.remove();
    if (swipe===token) {
      swipe=null;
      dock.removeAttribute('data-wm-active');
    }
  },0,'cubic-bezier(.47,.03,.16,1)');
}

export function landChapter(host,id,before) {
  if (!allow() || host.hidden || route.r!=null || route.c!=null) return;
  const order=Array.from(find('#play-tabs')?.children || [],el=>el.dataset.page);
  const direction=order.indexOf(id)<order.indexOf(before)?-1:1;
  const epoch=seq;
  if (id==='overview') {
    host.querySelectorAll('#overview-population .avp-orbit').forEach((el,i)=>resolveCity(el,direction,i*25));
  }
  // Resolve after any synchronous mount or cached resource refresh. Never move
  // a toolbar button or fade an already-interactive page in from nothing.
  during(epoch,()=>{
    if (host.hidden || route.page!==id) return true;
    const title=find('h1',host);
    if (!title || find('.skel',host) && (id==='stats' || id==='rankings')) return false;
    passive(title,'chapter',[
      {opacity:.47,transform:xy(23*direction,2),color:'#ffcc79'},
      {opacity:1,transform:xy(0,0),color:getComputedStyle(title).color}
    ],295);
    if (id==='people') {
      for (const [i,el] of [...host.querySelectorAll('#pp-body .avatar')].slice(0,10).entries()) {
        if (stamp(el)) passive(el,'roster',[
          {opacity:.57,translate:(-10*direction)+'px 0',scale:'.81'},
          {opacity:1,translate:'0px 0',scale:'1'}
        ],217,null,i*11);
      }
    }
    if (id==='planet') {
      host.querySelectorAll('#pl-list .pl-dot').forEach((el,i)=>{
        if (i<10) passive(el,'place-dot',[{opacity:.34,scale:'.35'},{opacity:1,scale:'1'}],215,null,i*12);
      });
    }
    return true;
  },460);
}

function menuMotion(menu) {
  for (const job of [...active]) {
    if (menu.contains(job.el) || job.name==='menu' || (menu.open && job.el.classList.contains('wm-token'))) job.finish();
  }
  if (!allow()) return;
  const open=menu.open;
  const mark=find(open?'#play-close svg':'#play-open svg');
  passive(mark,'menu',[
    {transform:'rotate('+(open?-50:40)+'deg) scale(.7)',opacity:.49},
    {transform:'rotate(0deg) scale(1)',opacity:1}
  ],232);
  if (!open) { rim(find('#play-open'),true); return; }
  const items=menu.querySelectorAll('.brand-name,#nav .nav-group,#nav a .nl,#nav a svg');
  for (const [i,item] of [...items].entries()) {
    const label=item.classList.contains('nl');
    passive(item,'menu',[
      {opacity:label ? .48 : .69,translate:(label?-15:-8)+'px 0'},
      {opacity:1,translate:'0px 0'}
    ],label?255:225,null,Math.min(110,Math.floor(i/2)*9));
  }
}
function installMenu() {
  const menu=find('#play-menu');
  if (!menu) return;
  new MutationObserver(()=>menuMotion(menu)).observe(menu,{attributes:true,attributeFilter:['open']});
}
const key=r=>[r.page,r.r,r.c,planetId(r.params?.city)].join('|');
function changed({route:r,prev}) {
  if (!prev) return;
  const seed=pre && performance.now()-pre.at<520 ? pre : null;
  pre=null;
  if (key(r)===key(prev)) return;
  const prior=stamp(swipe);
  cancelEffects();
  if (!allow()) { photoTrail=null; return; }
  residentCue(r,prev,seq,seed);
  cityCue(r,prev,seq,seed);
  moveDock(prev.page,r.page,prior);
}
function newDate() {
  const day=R.world.value?.date;
  const before=lastDate;
  lastDate=day || lastDate;
  if (!day || !before || day===before || !allow()) return;
  during(seq,()=>{
    if (R.world.value?.date!==day) return true;
    const date=find('#tb-date');
    if (!date || date.textContent.trim()!==ruDate(day)) return false;
    passive(date,'date',[
      {opacity:.6,translate:'0 6px',color:'#ffcb81'},
      {opacity:1,translate:'0 0',color:'#ffdb9d',offset:.52},
      {opacity:1,translate:'0 0',color:getComputedStyle(date).color}
    ],340);
    return true;
  });
}
function interrupt() {
  cancelEffects();
  pre=null;
  photoTrail=null;
}
export function mountWorldMotion() {
  if (installed) return;
  installed=true;
  const sheet=document.createElement('link');
  sheet.rel='stylesheet';
  sheet.href=new URL('../css/world-motion.css',import.meta.url);
  sheet.addEventListener('load',()=>{ styled=true; document.body.dataset.wmReady='hybrid'; },{once:true});
  document.head.append(sheet);
  if (document.readyState==='complete') installMenu();
  else document.addEventListener('DOMContentLoaded',installMenu,{once:true});
  document.addEventListener('click',remember,true);
  document.addEventListener('click',fieldChanged,true);
  document.addEventListener('change',fieldChanged,true);
  document.addEventListener('pointerover',focusOrbit,true);
  document.addEventListener('focusin',focusOrbit,true);
  document.addEventListener('scroll',e=>{
    if (e.target.id==='play-tabs') jobs.get(swipe)?.finish();
    if (e.target.id==='view' || e.target.id==='dr-body' || e.target.closest?.('#pp-body,#pl-list')) {
      if (photoTrail) { photoTrail.end=null; photoTrail.origin=null; }
      for (const job of [...active]) if (job.name==='signal') job.finish();
    }
  },{capture:true,passive:true});
  document.addEventListener('visibilitychange',()=>{ if (document.hidden) interrupt(); });
  window.addEventListener('resize',interrupt,{passive:true});
  media.addEventListener?.('change',interrupt);
  new MutationObserver(()=>{ if (document.body.classList.contains('no-motion')) interrupt(); })
    .observe(document.body,{attributes:true,attributeFilter:['class']});
  bus.on('world-reset', () => { interrupt(); lastDate = null; });
  bus.on('route',changed);
  R.world.subscribe(newDate);
}
