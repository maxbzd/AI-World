const fs=require('node:fs'),path=require('node:path'),http=require('node:http'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),{once}=require('node:events');
const F=require('./fixture.cjs');
const root=path.resolve(process.argv[2] || 'viewer');
const shots=process.argv[3] || 'shots';
fs.mkdirSync(shots,{recursive:true});
const types={html:'text/html',js:'text/javascript',css:'text/css',json:'application/json',jpg:'image/jpeg',png:'image/png'};
let sockets=new Set();
const server=http.createServer((req,res)=>{
 let p=new URL(req.url,'http://local').pathname;
 if(p==='/')p='/index.html';
 if(p==='/menu/hb.js'){res.writeHead(204);res.end();return}
 const file=path.resolve(root,'.'+p);
 if(!file.startsWith(root+'/')||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);res.end();return}
 res.setHeader('content-type',(types[file.split('.').at(-1)]||'application/octet-stream')+'; charset=utf-8');
 fs.createReadStream(file).pipe(res)
});
server.listen(0,'127.0.0.1');
(async()=>{
 await once(server,'listening');
 const origin='http://127.0.0.1:'+server.address().port;
 const browser=await chromium.launch({...(process.env.CHROMIUM_EXECUTABLE ? {executablePath:process.env.CHROMIUM_EXECUTABLE} : {}),headless:true,args:['--disable-gpu'],timeout:15000});
 const all=[];
 async function scene({quiet=false,zero=false,fail=false,skip=[],multi=false,reversed=false, worldFail=false,width=1440,height=900}={}){
  const context=await browser.newContext({viewport:{width,height},locale:'ru-RU',reducedMotion:'reduce'});
  const p=await context.newPage();p.setDefaultTimeout(3400); const errors=[],calls=[],unhandled=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('console',m=>{if(m.type()==='error' && /^\[/.test(m.text())) errors.push(m.text())});
  let date=F.start;
  const rs=(zero?[]:F.residents).map(r=>quiet?{...r,has_plans:false,has_promises:false,has_projects:false,observed:false}:r);
  const world=()=>({date,digest:'qa-fixture-'+date,now_minutes:F.dateMin(date)+1430,seed:40,residents:rs,businesses:[],districts:[],posts:[]});
  const items=quiet?[]:F.events;
  await p.routeWebSocket(origin.replace('http','ws')+'/ws',client=>{
    sockets.add(client);client.onClose(()=>sockets.delete(client));client.send(JSON.stringify({type:'hello',last_seq:items.length}));
  });
  const broadcast=o=>{for(const c of sockets)c.send(JSON.stringify(o))};
  await p.route('**/*',async r=>{
   const u=new URL(r.request().url());
   if(u.origin!==origin){unhandled.push(u.origin);return r.abort()}
   if(!u.pathname.startsWith('/api/'))return r.continue();
   const method=r.request().method(), url=u.pathname;
   calls.push([method,url,date]);
   let out, status=200;
   if(url==='/api/world'){out=worldFail?{error:'temporary world error'}:world();status=worldFail?503:200}
   else if(url==='/api/stats')out=F.aggregates;
   else if(url==='/api/news')out={date,items:quiet?[]:multi?[...F.news,{...F.news[0]},{...F.news[0],id:'different',headline:'Архив: другая запись о тех же людях'}]:F.news};
   else if(url==='/api/exchange')out={date,companies:[]};
   else if(url==='/api/photos')out={photos:[]};
   else if(url==='/api/events')out={last_seq:items.length,head_seq:items.length,events:items.filter(e=>e.seq>Number(u.searchParams.get('after')||0)).slice(0,Number(u.searchParams.get('limit')||500))};
   else if(url==='/api/run'&&method==='POST'){
    assert.deepEqual(r.request().postDataJSON(),{months:1});
    const from=date;date=F.next;out={from,to:date,stats:{events:0}};
    broadcast({type:'state',world:world()});broadcast({type:'run_finished',stats:out.stats});
   } else if(url.startsWith('/api/resident/')){
    const id=Number(url.split('/').at(-1)), person=rs.find(x=>x.id===id);
    if(fail||skip.includes(id)||!person){out={error:'no resident'};status=404}
    else out={...person, today:date,life:{},finance:{net_worth_uah:person.net_worth_uah},residence:{city:person.city,city_id:person.city},work:{profession:'designer'},legal:{},social:{},languages:[],relations:[],timeline:[],
      plans:!quiet&&F.promises[id]?[F.promises[id]]:[],projects:quiet?[]:[date===F.start?(reversed?{...F.active,entries:[...F.active.entries].reverse()}:F.active):{...F.active,status:'finished'},F.invited,F.stopped].filter(o=>o.team.includes(id))};
   } else {unhandled.push(method+' '+url);out={error:'No such API'};status=404}
   await r.fulfill({status,json:out});
  });
  await p.goto(origin);
  const print=async()=>console.log((await p.locator('.scene-curation').innerText()).replace(/\n/g,' | '));
  const shot=async n=>{await p.mouse.move(10,10);await p.screenshot({path:path.join(shots,n+'.png')});}
  const visible=async(sel,text)=>{await p.locator(sel).filter({hasText:text}).waitFor({state:'visible'});};
  const focus=async(sel,key)=>assert.equal(await p.locator(sel).evaluate(el=>document.activeElement===el),true,key);
  const verify=()=>{assert.deepEqual(errors,[]);assert.deepEqual(unhandled,[]);};
  return {context,p,calls,errors,unhandled,visible,verify,focus,shot,print}
 }
 try{
  const w=await scene(),p=w.p;
  await w.visible('[data-line="promise"]','Передать эскизы мастерской');
  await w.visible('[data-line="project"]','Добавила адреса в Варшаве');
  assert.equal(await p.locator('.scene-read').count(),2);
  assert.equal(await p.locator('.scene-curation').getByText('2 октября',{exact:false}).count(),0);
  assert.equal(await p.locator('.scene-curation').getByText(/Этот шаг отклонён|Снятое обещание|Старый закрытый|Невидимое обещание|Артём/).count(),0);
  assert.equal(await p.locator('#ov-god').isVisible(),false);
  await w.print(); await w.shot('01-real');
  const before=w.calls.filter(x=>x[1].startsWith('/api/resident/'));
  assert(before.length<=6);
  assert(w.calls.every(x=>x[0]==='GET'));
  for(const [kind,id,title] of [['promise',11,'Передать эскизы мастерской'],['project',41,'Каталог городских мастерских']]){
   const a=p.locator('[data-scene-key="'+kind+':'+id+'"]');
   await a.focus();await p.keyboard.press('Enter');
   await w.visible('.drawer.open [data-scene-'+kind+'="'+id+'"]',title);
   await p.waitForFunction(([k,i])=>document.activeElement?.matches('[data-scene-'+k+'="'+i+'"]'),[kind,id]);
   assert.equal(await p.locator('.dr-tabs [data-tab=observe]').getAttribute('aria-selected'),'true');
   if(kind==='project')await p.locator('[data-scene-project="41"] summary').click();
   await w.shot('02-'+kind);await p.keyboard.press('Escape');await p.locator('.drawer.open').waitFor({state:'hidden'});
   await w.focus('[data-scene-key="'+kind+':'+id+'"]','return same item');
  }
  await p.locator('[data-life=has_promises]').click();
  await p.locator('#pp-status').waitFor();
  assert.equal(await p.locator('#pp-status').inputValue(),'has_promises');
  await w.visible('#pp-count','Найдено 2 из 500');
  await p.goBack();await w.visible('.places','Города');
  await p.locator('[data-place=berlin]').click();await p.locator('#pp-city').waitFor();
  assert.equal(await p.locator('#pp-city').inputValue(),'berlin');
  await p.goBack();
  await p.locator('.scene-ledger > summary').click();
  await w.visible('.scene-ledger [id=ov-god]','Режим Бога');
  await p.locator('.scene-ledger > summary').click();
  await p.locator('[data-run=month]').click();
  await w.visible('#tb-date','27 октября 2019');await w.visible('.scene-calm','Свежих продолжений пока нет');await p.waitForFunction(()=>!document.querySelector('[data-run=month]').disabled);await p.locator('#view').evaluate(el=>el.scrollTop=0);await w.shot('03-month');
  assert.equal(await p.locator('.scene-read').count(),0);
  assert.equal(await p.locator('.scene-ledger[open]').count(),0);
  await p.locator('[data-scene-key=archive]').click();
  await w.visible('#page-host','Архив: закончен сентябрьский сборник');
  await w.shot('04-old-news');w.verify();console.log('active, scoped routes, archival ageing, real Chromium focus: PASS');
  await w.context.close();
  const q=await scene({quiet:true,width:1280,height:720});
  await q.visible('.scene-calm','Свежих продолжений пока нет');
  assert.equal(q.calls.some(x=>x[1].startsWith('/api/resident/')),false);
  await q.shot('05-quiet-clean');await q.p.locator('[data-scene-filter=alive]').click();await q.visible('#page-host','500 человек');
  q.verify();console.log('quiet/no selected or tracked: PASS');await q.context.close();
  const f=await scene({fail:true});
  await f.visible('.scene-calm','Не удалось сверить детали');assert(f.calls.filter(x=>x[1].startsWith('/api/resident/')).length<=6);
  assert.equal(await f.p.locator('.scene-read').count(),0);await f.shot('06-error'); console.log('no dossier evidence, no invented story: PASS');await f.context.close();
  const edge=await scene({skip:[2],reversed:true,multi:true});
  await edge.visible('[data-line="project"]','Добавила адреса в Варшаве');
  assert(!((await edge.p.locator('[data-line="project"]').textContent()).includes('Составила список мастерских')));
  const nextLink=edge.p.locator('[data-scene-key="project:41"]');
  assert.equal(await nextLink.getAttribute('data-scene-open'),'3');
  await nextLink.focus();await edge.p.keyboard.press('Enter');await edge.visible('.drawer.open [data-scene-project="41"]','Каталог городских мастерских');await edge.p.keyboard.press('Escape');
  await edge.p.locator('.drawer.open').waitFor({state:'hidden'});await edge.focus('[data-scene-key="project:41"]','return verified partner');
  await edge.p.locator('.scene-ledger > summary').click();
  assert.equal(await edge.p.locator('.scene-ledger .n-title').filter({hasText:'закончeн сентябрьский сборник'.replace('e','е')}).count(),1);
  assert.equal(await edge.p.locator('.scene-ledger .n-title').filter({hasText:'другая запись о тех же людях'}).count(),1);
  assert.equal(await edge.p.locator('.scene-ledger .n-title').count(),2);
  await edge.shot('07-deduplicated');edge.verify();console.log('fallback to verified partner, newest dated excerpt, deduplicated by ID not participants: PASS');await edge.context.close();
  const z=await scene({quiet:true,zero:true});
  await z.visible('.scene-calm','В мире пока нет жителей');
  assert.equal(await z.p.locator('.scene-curation [data-scene-filter],.scene-surface [data-r]').count(),0);
  assert(z.calls.every(x=>!x[1].startsWith('/api/resident/')));
  await z.shot('08-empty-world');z.verify();console.log('empty world has no ghost profile: PASS');await z.context.close();
  const noWorld=await scene({quiet:true,worldFail:true});
  await noWorld.visible('.errbox','Не удалось загрузить мир');assert.equal(await noWorld.p.locator('.scene-curation').count(),0);
  console.log('world bootstrap error is not a quiet world: PASS');await noWorld.context.close();
  const pop=await scene({quiet:true});
  await pop.visible('.avp','Жители мира');const first=pop.p.locator('.avp-node').first();const id=await first.getAttribute('data-r');
  await first.focus();await pop.p.keyboard.press('ArrowRight');const pick=await pop.p.locator(':focus').getAttribute('data-r');assert(pick&&pick!==id);
  await pop.p.keyboard.press('Enter');await pop.p.locator('.drawer.open .rh').waitFor();assert(new URL(pop.p.url()).hash.includes('r='+pick));
  await pop.p.keyboard.press('Escape');await pop.p.locator('.drawer.open').waitFor({state:'hidden'});await pop.focus('.avp-node[data-r="'+pick+'"]','same explorer selection');
  pop.verify();console.log('native keyboard discovery + exact fallback: PASS');await pop.context.close();

 }finally{await browser.close();server.closeAllConnections();server.close()}
})().catch(e=>{console.error(e.stack);server.closeAllConnections();server.close();process.exitCode=1});

