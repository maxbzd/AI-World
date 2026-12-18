'use strict';
// The positive tests use the real viewer and the real /api/world; no routed fake responses.
// DEBUG_FAULT=1 enables a separate deliberately intercepted world request for failure/retry.
const { chromium }=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const origin=process.argv[2]||'http://127.0.0.1:8787',out=process.argv[3]||'/tmp/language183';
const sizes=(process.env.WIDTHS||'390,768,1440').split(',').map(Number),sha=s=>crypto.createHash('sha256').update(s).digest('hex');
(async()=>{fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM||undefined,args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
 const world=await (await fetch(origin+'/api/world')).json(), row=world.residents.find(r=>r.city==='kyiv'&&r.profession), name=row.name;
 const journal=async()=>sha(await (await fetch(origin+'/api/events?after=0&limit=5000')).text());
 const before=await journal(),rows=[],checksums={};
 for(const width of sizes){
  const ctx=await browser.newContext({viewport:{width,height:width===390?844:900},locale:'uk-UA',timezoneId:'America/Los_Angeles',reducedMotion:'reduce'});
  const page=await ctx.newPage(),errors=[],mutating=[];page.on('pageerror',e=>errors.push(String(e)));
  page.on('request',r=>{if(!['GET','HEAD','OPTIONS'].includes(r.method())&&!r.url().endsWith('/app/api/heartbeat'))mutating.push([r.method(),new URL(r.url()).pathname])});
  await page.goto(origin+'/#/people');const loc=x=>page.locator(x);await loc('#pp-q').waitFor({timeout:20000});
  assert.equal(await loc('#pp-language').inputValue(),'off');
  const snap=async(tag)=>{const f=path.join(out,world.seed+'-'+width+'-'+tag+'.jpg');await page.screenshot({path:f,type:'jpeg',quality:72});checksums[path.basename(f)]=sha(fs.readFileSync(f));};
  const wait=()=>page.waitForTimeout(190);const counts=async()=>await loc('#pp-sub').textContent();const fill=async q=>{await loc('#pp-q').fill(q);await wait();};
  await loc('#pp-city').selectOption('kyiv');await loc('#pp-prof').selectOption(row.profession);
  const raw='  '+name+'  ';await fill(raw);const base=await counts();assert.match(base,/Найдено [1-9]/);
  if(process.env.SHOTS==='1')await snap('off');
  const t0=performance.now();await loc('#pp-language').selectOption('uk');await page.waitForFunction(()=>document.querySelector('#pp-body')&&document.querySelector('#pp-language')?.value==='uk');const elapsed=performance.now()-t0;
  for(const [key,val] of [['#pp-city','kyiv'],['#pp-prof',row.profession],['#pp-q',raw]])assert.equal(await loc(key).inputValue(),val);
  assert.equal(await loc('[lang=uk] h1').textContent(),'Мешканці');assert.equal(await loc('#play-tabs [data-page=people] span').textContent(),'Мешканці');assert.match(await loc('#tb-date').textContent(),/січня/);assert.equal(await loc('[data-run=week]').textContent(),'+1 тиждень');assert.match(await counts(),/Знайдено [1-9]/);assert.match(await counts(),/січня/);
  assert.ok((await loc('#pp-body').innerText()).includes(name));await loc('#pp-view [data-v=cards]').click();
  const card=loc('#pp-body [data-card="'+row.id+'"]');assert.ok((await card.innerText()).includes(name));assert.ok((await card.innerText()).includes('Готівка'));assert.ok((await card.innerText()).includes('Київ'));
  if(process.env.SHOTS==='1')await snap('uk');
  await card.focus();await page.keyboard.press('Enter');await page.waitForFunction(()=>location.hash.includes('r='));assert.ok(page.url().includes('r='+row.id));
  await page.goBack();await loc('#pp-q').waitFor();assert.equal(await loc('#pp-q').inputValue(),raw);
  await loc('#play-reset').click();const aliases={};
  for (const q of ['Киев','Київ','Kyiv']) {await fill(q);aliases[q]=(await counts()).match(/Знайдено (\d+)/)?.[1];assert.equal(Number(aliases[q]),world.residents.filter(r=>r.city==='kyiv').length);}
  await fill('НемаєЗбігу_Test_183!');assert.equal(await loc('#pp-body .empty h4').textContent(),'Нікого не знайдено');
  if(process.env.SHOTS==='1')await snap('empty');
  await page.reload();await loc('#pp-q').waitFor();assert.equal(await loc('#pp-q').inputValue(),'НемаєЗбігу_Test_183!');assert.equal(await loc('#pp-language').inputValue(),'uk');await loc('#pp-reset').click();assert.equal(await loc('#pp-q').inputValue(),'');
  await loc('#pp-language').selectOption('ru');await loc('#pp-view [data-v=table]').click();assert.match(await counts(),/21 житель/);assert.match(await loc('#pp-body').innerText(),/Наличные/);
  const layout=await page.evaluate(()=>({doc:document.documentElement.scrollWidth,viewport:innerWidth,form:document.querySelector('#pp-language').getBoundingClientRect().right}));
  assert.ok(layout.doc<=width+1,JSON.stringify(layout));assert.ok(layout.form<=width+1,JSON.stringify(layout));
  await loc('#pp-language').selectOption('off');assert.ok(!(await loc('#pp-body').innerText()).includes('Наличные'));
  assert.deepEqual(errors,[]);assert.deepEqual(mutating,[]);rows.push({width,id:row.id,aliases,switchMs:+elapsed.toFixed(1),layout,base,mutating});await ctx.close();
 }
 const after=await journal();assert.equal(before,after);
 const current=await(await fetch(origin+'/api/world')).json();assert.equal(current.digest,world.digest);
 const cash=w=>sha(JSON.stringify(w.residents.map(r=>[r.id,r.cash_uah,r.wage_uah,r.name])));
 assert.equal(cash(current),cash(world));const head=await(await fetch(origin+'/api/events?after=0&limit=1')).json();
 console.log(JSON.stringify({engine:browser.version(),seed:world.seed,digest:world.digest,eventJournalSha256:after,eventHead:head.head_seq,ownerFactsSha256:cash(current),rows,checksums}));
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exitCode=1});
