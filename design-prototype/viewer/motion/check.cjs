// Node 22+, Playwright. Тестовый загрузчик читает локальные файлы и подставляет
// изолированные наборы авторов. Ни один запрос не уходит в реальную игру.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require('playwright');
const [game,reading,economy,destination,scope]=process.argv.slice(2);
if(!destination)throw Error('node check.cjs VIEWER READING_FIXTURE ECONOMY_FIXTURE OUT [quick]');
const root=path.resolve(game),out=path.resolve(destination);
const url='http://127.0.0.1:8842/';
fs.mkdirSync(out,{recursive:true});
const bad=[],report=[],pictures=[];
async function run(browser,kind,policy){
 const regular=policy==='on',label=policy+'-'+kind;
 const ctx=await browser.newContext({viewport:{width:1280,height:720},reducedMotion:policy==='reduce'?'reduce':'no-preference',locale:'ru',serviceWorkers:'block'});
 const routes=kind==='reading'?require(path.resolve(reading)):require(path.resolve(economy))('normal');
 // Фикстура чтения содержит сообщения и список жителей, но не отдельное досье.
 // Добавляем только нужного собеседника в отдельный браузерный контекст.
 if(kind==='reading'){
   const r=routes['/api/world'].residents.find(x=>x.id===1);
   routes['/api/resident/1']={...r,sex:'female',residence:{city:r.city,city_id:r.city,district:'center'},
    work:{profession:r.profession},social:{followers:r.followers,posts:3,messages_sent:1,messages_received:3},
    finance:{net_worth_uah:r.net_worth_uah},portrait:{headline:'Дизайнер, организует выставку работ шести авторов',
      essence:'Лина нашла для мастерской помещение в Берлине. В субботу она впервые покажет посетителям тираж и печатный станок.',
      appearance:{style:'Тёмный фартук и светлая рубашка',attractiveness:63},mind:{intelligence:72}}};
 }
 let fail=false,hold=false,release,gate,dossierError=false;
 await ctx.routeWebSocket('ws://127.0.0.1:8842/ws',s=>s.send(JSON.stringify({type:'hello',last_seq:0})));
 await ctx.route('**/*',async r=>{
  const u=new URL(r.request().url());
  if(!u.href.startsWith(url)||r.request().method()!=='GET'){bad.push(r.request().method()+' '+u.pathname);return r.abort();}
  if(u.pathname==='/api/exchange'&&hold)await new Promise(done=>{release=done;gate.resolve();});
  if(u.pathname==='/api/exchange'&&fail)return r.fulfill({status:503,json:{error:'Нет ответа тестового сервера'}});
  if(u.pathname==='/api/resident/1'&&dossierError)return r.fulfill({status:503,json:{error:'Нет ответа тестового сервера'}});
  if(routes[u.pathname])return r.fulfill({json:routes[u.pathname]});
  if(u.pathname==='/menu/hb.js')return r.fulfill({contentType:'text/javascript',body:''});
  const file=path.resolve(root,'.'+(u.pathname==='/'?'/index.html':u.pathname));
  if(file.startsWith(root+path.sep)&&fs.existsSync(file)&&fs.statSync(file).isFile())return r.fulfill({path:file});
  return r.fulfill({status:404,json:{error:'Нет карточки в тестовой выборке'}});
 });
 const p=await ctx.newPage();p.setDefaultTimeout(6000);
 p.on('pageerror',e=>bad.push(label+': '+e.message));
 await p.addInitScript(()=>{
   // Останавливаем только фактические эффекты страницы. Не подменяем ни кадры, ни стили игры.
   window.freeze=true;
   window.live=()=>document.getAnimations().filter(a=>a.id.startsWith('aiw-')||(a.effect?.target?.classList.contains('drawer')&&a.transitionProperty==='transform'));
   const animate=Element.prototype.animate;
   Element.prototype.animate=function(...args){
     const a=animate.apply(this,args);
     if(window.freeze&&a.id.startsWith('aiw-')){a.pause();a.currentTime=0;}
     return a;
   };
   document.addEventListener('transitionrun',e=>{
     if(window.freeze&&e.target.matches('.drawer.open')&&e.propertyName==='transform'){
       for(const a of window.live())if(a.transitionProperty==='transform'){a.pause();a.currentTime=0;}
     }
   },true);
   window.seek=f=>window.live().map(a=>{
     a.currentTime=f*a.effect.getComputedTiming().duration;
     return {id:a.id||a.transitionProperty,time:a.currentTime,duration:a.effect.getComputedTiming().duration,opacity:getComputedStyle(a.effect.target).opacity,transform:getComputedStyle(a.effect.target).transform,shadow:getComputedStyle(a.effect.target).boxShadow};
   });
 });
 const first=s=>p.locator(s).first(),click=s=>first(s).click(),wait=s=>first(s).waitFor({state:'visible'}),raf=()=>p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
 async function goto(id,verify){
  if(p.url()==='about:blank')await p.goto(url+'#/'+id);else await click('#play-tabs [data-page='+id+']');
  await wait(verify);await p.evaluate(()=>document.fonts.ready);
  if(policy==='off')await p.evaluate(()=>document.body.classList.add('no-motion'));
  await raf();
 }
 const snap=async name=>{
  const filename=label+'-'+name+'.jpg';
  pictures.push(filename);
  await p.screenshot({path:path.join(out,filename),type:'jpeg',quality:91});
 };
 async function sample(id,btn,after,{flow='aiw-ink',anchor=btn,mark=false,allowMove=false}={}){
   await wait(btn);await raf();const before=await first(anchor).boundingBox();
   if(regular)await snap(id+'-1-before');
   await click(btn);
   if(after)await wait(after);
   await raf();
   if(regular)await p.waitForFunction(id=>window.live().some(a=>a.id===id||a.transitionProperty===id),flow,{timeout:1900});
   const mid=await p.evaluate(()=>window.seek(.5));
   if(!regular)assert.deepEqual(mid,[],label+' '+id+' unexpected motion');
   if(mark&&regular)assert(mid.some(a=>a.id==='aiw-mark'),id+' selection not marked');
   const here=await first(anchor).boundingBox();
   if(regular)await snap(id+'-2-mid');
   await p.evaluate(()=>window.live().forEach(a=>a.finish()));await raf();
   if(policy!=='off')await snap(id+'-3-after');
   const last=await first(anchor).boundingBox();
   const dist=(a,b)=>Math.max(...['x','y','width','height'].map(k=>Math.abs(a[k]-b[k])));
   const jump=dist(before,here),drift=dist(here,last);
   report.push({case:label+'-'+id,jump,drift,mid});
   console.log(label,id,jump,drift,mid.map(x=>x.id).join(','));
   if(!allowMove)assert(jump<=1.5,id+' anchor displacement '+jump);
   assert(drift<=.3,id+' animation moved hit target '+drift);
   assert.equal(await p.locator('.aiw-bookmark').count(),0);
 }
 try{
  if(kind==='reading'){
   await goto('news','#nw-imp');
   await sample('01-news','#nw-imp [data-v="2"]','#nw-imp [aria-pressed=true][data-v="2"]',{mark:true});
   await sample('02-live','#nw-live','#nw-think',{mark:true});
   await goto('social','.sx-post');
   // core/social.js publishes the initial snapshot and schedules another render
   // 400 ms later. Let that initial batch settle before inspecting this click.
   await p.waitForFunction(async()=>(await import('/app/core/social.js')).SX.history.state==='done');
   await p.waitForTimeout(440);await raf();
   await sample('03-topic','.rd-rail [data-topic]','.rd-selected');
   await goto('chats','.chat-head');
   await sample('04-thread','.chat-list .thread:nth-child(2)','.chat-list .thread.on:nth-child(2)',{mark:true});
   const person='.chat-head [data-r="1"]',drawer='.drawer.open .dr-content';
   const close=async()=>{
     await p.keyboard.press('Escape');
     await first('.drawer.open').waitFor({state:'detached'});
     await first('.drawer').waitFor({state:'hidden'});
   };
   await sample('05-dossier',person,drawer,{flow:'transform'});
   assert.equal((await first('.drawer .rh-main h2').textContent()).trim(),'Лина Зорина');
   await close();
   await p.evaluate(()=>{window.freeze=false;});
   await click(person);await close();
   assert(await first('.thread.on:nth-child(2)').count());
   if(regular)await snap('06-rapidEsc');
   dossierError=true;
   await click(person);await wait('.drawer.open [data-act=retry]');
   await p.evaluate(()=>Promise.allSettled(window.live().map(a=>a.finished)));
   if(regular)await snap('07-dossier-retry-1-error');
   dossierError=false;
   await click('.drawer.open [data-act=retry]');await wait(drawer);
   assert.equal((await first('.drawer .rh-main h2').textContent()).trim(),'Лина Зорина');
   if(regular)await snap('07-dossier-retry-2-ready');
   await close();
  }else{
   await goto('business','#bz-tbl tr[data-i]');
   await sample('01-funding','#bz-status [data-v=seek]','#bz-status .on[data-v=seek]',{mark:true});
   await sample('02-view','#bz-view [data-v=cards]','.bcard',{mark:true});
   await click('.ec [data-go=exchange]');await wait('#ex-chart svg');await raf();
   await sample('03-index','#ex-range [data-v="6"]','#ex-range [data-v="6"].on',{mark:true});
   await sample('04-delisted','#ex-status [data-v=delisted]','.ec-issue',{mark:true});
   fail=true;await p.evaluate(()=>window.__aiw.R.exchange.load());await wait('.ec-warning');
   const retry='.ec-warning [data-retry=exchange]';
   await snap('05-stale-1-error');const original=await first(retry).boundingBox();
   for(const second of [false,true]){
     hold=true;release=null;gate=Promise.withResolvers();await click(retry);await wait(retry+'[aria-busy=true]:disabled');
     const pending=await first(retry).boundingBox();
     assert(Math.abs(original.width-pending.width)<.5&&Math.abs(original.y-pending.y)<.5,'retry changed size');
     assert.equal(await p.evaluate(()=>window.live().length),0);
     if(!second)await snap('05-stale-2-busy');
     const deadline=setTimeout(()=>gate.reject(Error('request missing')),2200);try{await gate.promise;}finally{clearTimeout(deadline);}assert.equal(typeof release,'function');hold=false;fail=!second;release();
     if(second)await first(retry).waitFor({state:'detached'});
     else{await wait(retry+':enabled');await snap('05-stale-3-failed');}
   }
   await raf();const restored=await p.evaluate(()=>window.seek(.5));
   assert.equal(restored.some(a=>a.id==='aiw-ink'),regular);
   await snap('05-stale-4-confirmed');await p.evaluate(()=>window.live().forEach(a=>a.finish()));
   await goto('rankings','.ec-components');
   await sample('06-details','.ec-components summary','.ec-components[open] .fb-chips');
   await sample('07-metric','.rk-item[data-l=cash]','.rk-item.on[data-l=cash]',{mark:true});
   await sample('08-section','#rk-sec [data-sec=love]','#rk-sec .on[data-sec=love]',{mark:true});
   await p.evaluate(()=>{
     window.freeze=false;
     for(let i=0;i<12;i++)document.querySelector('#rk-sec [data-sec='+(i%2?'people':'love')+']').click();
   });await p.keyboard.press('Escape');await raf();
   assert.equal(await p.locator('.aiw-bookmark').count(),0);
   assert.equal(await p.evaluate(()=>window.live().length),0);
   assert.equal(await first('#rk-sec button.on').getAttribute('data-sec'),'people');
   if(regular)await snap('09-burst');
  }
 }catch(e){
   bad.push(label+' '+e.message);await snap('failed');
   console.log('FAILED',label,e.message,await p.evaluate(()=>[location.hash,window.live().map(a=>a.id),document.activeElement.outerHTML.slice(0,120)]));
 }finally{if(release)release();await ctx.close();}
}
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--disable-gpu','--disable-dev-shm-usage']});
 try{
   for(const policy of (scope==='quick'?['on']:['on','reduce','off']))for(const group of ['reading','economy'])await run(b,group,policy);
 }finally{await b.close();}
 fs.writeFileSync(path.join(out,'motion.json'),JSON.stringify({report,pictures,bad},null,2));
 console.log(report.length+' checks, '+pictures.length+' pictures, '+bad.length+' failures',bad);
 if(bad.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1;});
