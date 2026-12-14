// Node 22+, Playwright. No real account, web requests, saves, third-party scripts or server writes.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const build=require('./fixture.cjs');
const root=path.resolve(process.argv[2]||'viewer'),out=path.resolve(process.argv[3]||'economy-checks');
fs.mkdirSync(out,{recursive:true});
const errors=[],shots=[],sizes=process.argv[4]==='quick'?[[1280,720]]:[[1280,720],[1440,900],[1920,1080]];
const url='http://127.0.0.1:8842/';
async function run(browser,mode,[width,height],motion='reduce'){
 const ctx=await browser.newContext({viewport:{width,height},reducedMotion:motion,locale:'ru',serviceWorkers:'block'});
 const routes=build(mode),failed=new Set(),bad=[];
 let allow='';
 let p;
 const label=mode+'-'+width;
 if(mode==='retry') for(const k of ['rankings','exchange','world'])failed.add('/api/'+k);
 await ctx.routeWebSocket('ws://127.0.0.1:8842/ws',s=>s.send(JSON.stringify({type:'hello',last_seq:0})));
 await ctx.route('**/*',async r=>{
  const u=new URL(r.request().url());
  if(!u.href.startsWith(url)||r.request().method()!=='GET'){bad.push(r.request().method()+' '+u.pathname);return r.abort();}
  // The app may refresh an expired resource itself. Don't restore a 503
  // until the real UI retry control was clicked, not while it is still in flight.
  if(failed.has(u.pathname)&&allow===u.pathname&&await p.evaluate(name=>window.testRetry===name,allow)){
    failed.delete(allow);allow='';await p.evaluate(()=>{window.testRetry='';});
  }
  if(failed.has(u.pathname))return r.fulfill({status:503,json:{error:'Нет ответа тестового сервера'}});
  if(routes[u.pathname])return r.fulfill({json:routes[u.pathname]});
  if(u.pathname==='/menu/hb.js')return r.fulfill({contentType:'text/javascript',body:''});
  const file=path.resolve(root,'.'+(u.pathname==='/'?'/index.html':u.pathname));
  if(file.startsWith(root+'/')&&fs.existsSync(file)&&fs.statSync(file).isFile()) return r.fulfill({path:file});
  return r.fulfill({status:404,json:{error:'Нет карточки в тестовой выборке'}});
 });
 p=await ctx.newPage();
 if(mode==='retry')await p.addInitScript(()=>{
    document.addEventListener('click',e=>{const btn=e.target.closest('[data-retry]');if(btn)window.testRetry='/api/'+btn.dataset.retry;},true);
 });
 p.setDefaultTimeout(6000);
 p.on('pageerror',e=>bad.push(e.message));
 const L=s=>p.locator(s).first(),wait=s=>L(s).waitFor({state:'visible'}),click=s=>L(s).click(),key=k=>p.keyboard.press(k);
 async function page(id,sel){
  if(p.url()==='about:blank')await p.goto(url+'#/'+id);
  else await click('#play-tabs [data-page='+id+']');
  await wait(sel);
  await p.waitForFunction(()=>[...document.styleSheets].some(e=>e.href?.includes('economy.css')&&e.cssRules.length));
  await p.evaluate(()=>document.fonts.ready);
 }
 async function snap(id){
  const k=label+'-'+id;
  const geom=await p.evaluate(()=>{
    const x=document.querySelector('#view'),nav=document.querySelector('#play-tabs').getBoundingClientRect();
    const qa=s=>[...document.querySelectorAll(s)].filter(el=>el.getBoundingClientRect().width>0);
    const cut=qa('.ec .tbl th,.ec .tbl td:not([colspan]),.ec .filters button,.ec .rk-val,.ec .ec-moves b,.ec .ec-issue button,.ec .ec-totals>div,.ec .grid4 b').filter(el=>el.scrollWidth>el.clientWidth+3).map(el=>el.dataset.k||el.textContent.trim().slice(0,22));
    const controls=qa('.ec .filters button,.ec .filters .search-box,.ec #rk-sec button,.ec .filters .select,.ec .ec-rk-h label');
    const outside=controls.filter(el=>{const r=el.getBoundingClientRect();return r.x<0||r.right>innerWidth+1;});
    const leaks=qa('.ec .tbl-wrap').map(el=>el.scrollWidth-el.clientWidth);
    const isOpen=qa('.ec select:open').map(el=>el.id);
    return {x:x.scrollWidth-x.clientWidth,cut:[...new Set(cut)].slice(0,10),outside:outside.length,leaks,isOpen,navY:Math.round(nav.top),first:qa('.ec .filters')[0]?.offsetTop};
  });
  if(geom.x>1||geom.outside||geom.cut.length||geom.leaks.some(v=>v>1))console.warn(k,JSON.stringify(geom));
  assert(!geom.outside&&geom.x<=1,k+' page overflow');
  if(id.endsWith('-open'))assert(geom.isOpen.length>0,k+' select not rendered');
  await p.screenshot({path:path.join(out,k+'.jpg'),type:'jpeg',quality:93});
  shots.push({id:k,width,height,...geom});
 }
 async function sorts(id){
   const head='#'+id+'-tbl th.sortable';
   const ks=await p.locator(head).evaluateAll(els=>els.map(el=>el.dataset.k));
   for(const k of ks){
    const sel=head+'[data-k='+k+']';
    await click(sel);
    const prev=await L(sel).getAttribute('aria-sort');
    assert(['ascending','descending'].includes(prev));
    await L(sel).focus();await key('Enter');
    assert.notEqual(prev,await L(sel).getAttribute('aria-sort'));
    assert(await L(sel).evaluate(el=>el===document.activeElement));
   }
   return ks.length;
 }
 try{
   if(mode==='empty'){
     for(const name of ['business','exchange','rankings']){
      if(name==='exchange'){await click('.ec [data-go=people]');await wait('#pp-q');await click('#play-open');await click('#nav [data-nav=exchange]');await wait('.ec .empty');}
      else await page(name,'.ec .empty');
      await snap(name+'-empty');
     }
   }else if(mode==='retry'){
    await page('business','.ec [data-retry=world]');await snap('business-error');
    allow='/api/world';await click('.ec [data-retry=world]');await wait('#bz-tbl');
    await wait('#bz-notices [data-retry=exchange]');await snap('business-partial');
    await click('.ec [data-go=exchange]');await wait('.ec [data-retry=exchange]');await snap('exchange-error');
    allow='/api/exchange';await click('.ec [data-retry=exchange]');await wait('#ex-tbl');
    failed.add('/api/exchange');await p.evaluate(()=>window.__aiw.R.exchange.load());await wait('.ec-warning');
    await snap('exchange-stale');
    allow='/api/exchange';await click('.ec [data-retry=exchange]');await L('.ec-warning').waitFor({state:'detached'});
    await page('rankings','.ec [data-retry=rankings]');await snap('rankings-error');
    allow='/api/rankings';await click('.ec [data-retry=rankings]');await wait('#rk-q');await snap('rankings-recovered');
   }else{
    await page('business','#bz-tbl tr[data-i]');
    await snap('business');
    if(mode==='normal'&&width===1280){
      assert(await L('#bz-reset').isDisabled());
      await L('#bz-status [data-v=seek]').hover();await snap('business-hover');
      await key('Tab');await L('#bz-q').focus();await snap('business-focus');
      const start=await L('#bz-status').boundingBox();
      await click('#bz-arch');await snap('business-open');await key('Escape');
      await L('#bz-arch').selectOption('media');assert.equal(await p.locator('#bz-tbl tr[data-i]').count(),2);
      await snap('business-sector');
      const after=await L('#bz-status').boundingBox();
      assert(Math.abs(after.x-start.x)<1&&Math.abs(after.y-start.y)<1,'sector moved the status filter');
      await click('#bz-reset');await click('#bz-status [data-v=seek]');
      assert.equal(await p.locator('#bz-tbl tr[data-i]').count(),2);await snap('business-funding');
      await click('#bz-status [data-v=closed]');await wait('.ec-team');await snap('business-closed');
      await click('#bz-status [data-v=all]');
      const n=await sorts('bz');assert.equal(n,9);await snap('business-sort');
      await L('#bz-q').fill('928401654');await wait('[data-reset-bz]');await snap('business-no-match');await click('[data-reset-bz]');
    }
    await click('#bz-view [data-v=cards]');await wait('.bcard');
    await snap('business-cards');
    if(mode==='long'){
      assert.equal(await p.locator('.bcard').count(),48);await click('#bz-more');await click('#bz-more');
      assert((await p.locator('.bcard').count())>120);await snap('business-older');
    }
    await click('.ec [data-go=exchange]');await wait('#ex-tbl tr[data-i]');await snap('exchange');
    if(mode==='early'){
      assert(await L('#ex-range button').isDisabled());assert.equal(await p.locator('.mover').count(),0);
      assert(await L('.ec-level-note').isVisible());
    }else if(mode==='normal'&&width===1280){
      await L('#ex-chart svg').hover();await wait('#ex-chart .chart-tip');await snap('exchange-point');
      for(const value of [12,6,0])await click('#ex-range [data-v="'+value+'"]');
      for(const value of ['log','lin','auto']){
       await click('#ex-scale [data-v="'+value+'"]');
       assert((await L('#ex-scale-note').innerText()).startsWith(value==='log'?'лог':'лин'));
       if(value==='log')await snap('exchange-log');
      }
      await click('#ex-status [data-v=delisted]');await wait('.ec-issue');await snap('exchange-delisted');
      await click('#ex-status [data-v=all]');const n=await sorts('ex');assert.equal(n,10);await snap('exchange-sort');
      await L('#ex-q').fill('928401654');await wait('[data-reset-ex]');assert(await L('[data-reset-ex]').evaluate(e=>e.getBoundingClientRect().bottom<=document.querySelector('#play-tabs').getBoundingClientRect().top));await snap('exchange-no-match');await click('[data-reset-ex]');
    }
    await page('rankings','#rk-lim');await snap('rankings');
    if(mode==='normal'&&width===1280){
     const first=L('.ec-components summary');
     const baseline=await first.boundingBox();
     await first.focus();await key('Enter');await wait('.ec-components[open] .fb-chips');
     const after=await first.boundingBox();
     assert(Math.abs(baseline.y-after.y)<1,'breakdown trigger shifted');
     await snap('rankings-breakdown');await key('Enter');
     await click('#rk-lim');await snap('rankings-open');await key('Escape');
     for(const value of ['10','30','50']){
      await L('#rk-lim').selectOption(value);
      assert.equal(await p.locator('.rk-row').count(),Number(value));
     }
     await L('#rk-q').fill('928401654');await wait('#rk-clear');await snap('rankings-no-match');await click('#rk-clear');
     await click('.rk-item[data-l=children]');await wait('.ec-rk-paper .empty');await snap('rankings-none');
     await click('.rk-item[data-l=youngest]');
     assert.equal(await L('.rk-val').evaluate(e=>e.textContent.replace(/\s/g,'')),'25лет');await snap('rankings-age');
     await click('.rk-item[data-l=children]');
     await click('#rk-sec [data-sec=love]');await snap('rankings-love');
     await click('.rk-item[data-l=love_total]');await wait('.ec-tied');
     assert.equal(await p.locator('.rk-row.p1,.rk-row.p2,.rk-row .person').count(),0);
     await snap('rankings-equal');
     await click('#rk-sec [data-sec=biz]');await wait('.rk-name[data-c]');await snap('rankings-companies');
     await click('#rk-sec [data-sec=people]');assert(await L('[data-l=children]').getAttribute('aria-pressed')==='true');
     await L('#rk-q').fill('налич');await click('[data-l=cash]');await snap('rankings-choice');
    }
   }
   assert.deepEqual(bad,[]);console.log('PASS',label);
 }catch(e){await p.screenshot({path:path.join(out,'failed-'+label+'.jpg')});errors.push({label,error:e.message,bad});console.error(label,e.stack?.slice(0,500),bad);}
 finally{await ctx.close();}
}
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--disable-gpu','--disable-dev-shm-usage']});
 try{
  for(const size of sizes)await run(b,'normal',size);
  for(const mode of ['early','long','empty','retry'])await run(b,mode,sizes[0]);
  fs.writeFileSync(path.join(out,'checks.json'),JSON.stringify({shots,errors},null,2));
  if(errors.length)process.exitCode=1;
  console.log(shots.length,'screens,',errors.length,'failures');
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
