// Изолированное приложение с тестовыми жителями, без сохранений и запросов к сети.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),{chromium}=require('playwright');
const [viewer,shots]=process.argv.slice(2);
if(!shots)throw Error('node check.cjs VIEWER OUT');
const root=path.resolve(viewer),out=path.resolve(shots),url='http://127.0.0.1:8842/';
fs.mkdirSync(out,{recursive:true});
const residents=[
 ['Саша Климко','female',true,'жива'],['Саша Романюк','male',true,'жив'],
 ['Женя Грин','female',false,'умерла'],['Женя Мельник','male',false,'умер'],
 ['Рен Грин',undefined,true,'в живых'],['Саша Юн','future',false,'нет в живых']
].map(([name,sex,alive,word],i)=>({name,sex,alive,word,id:1+i,age:33+i,
  born:'1985-02-01',died:alive?null:'2019-03-12',city:'berlin',profession:'teacher',
  followers:4,net_worth_uah:60000-1000*i,relations:[],body:{mood:60}}));
const date='2019-04-18';
const copy=({word,...person})=>person;
const routes={
 '/api/world':{seed:37,date,residents:residents.map(copy),businesses:[],districts:[],posts:[]},
 '/api/news':{date,items:[]},'/api/exchange':{date,companies:[]},'/api/events':{events:[],head_seq:0,last_seq:0},'/api/photos':{photos:[]}
};
for(const r of residents)routes['/api/resident/'+r.id]={...copy(r),residence:{city:r.city,city_id:r.city},
  work:{profession:r.profession},social:{followers:r.followers},finance:{net_worth_uah:r.net_worth_uah},
  portrait:{essence:'Преподаватель иностранных языков.'}};
const errors=[];
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined,args:['--disable-gpu','--disable-dev-shm-usage']});
 try{
  const ctx=await b.newContext({viewport:{width:1366,height:768},reducedMotion:'reduce',locale:'ru',serviceWorkers:'block'});
  await ctx.routeWebSocket('ws://127.0.0.1:8842/ws',s=>s.send(JSON.stringify({type:'hello',last_seq:0})));
  await ctx.route('**/*',r=>{
   const u=new URL(r.request().url());
   if(!u.href.startsWith(url)||r.request().method()!=='GET'){errors.push(u.pathname);return r.abort();}
   if(routes[u.pathname])return r.fulfill({json:routes[u.pathname]});
   if(u.pathname==='/menu/hb.js')return r.fulfill({contentType:'text/javascript',body:''});
   const file=path.resolve(root,'.'+(u.pathname==='/'?'/index.html':u.pathname));
   return file.startsWith(root+path.sep)&&fs.existsSync(file)&&fs.statSync(file).isFile()?r.fulfill({path:file}):r.fulfill({status:404,json:{error:'Нет записи'}});
  });
  const p=await ctx.newPage();p.setDefaultTimeout(4500);
  p.on('pageerror',e=>errors.push(e.message));
  const snap=id=>p.screenshot({path:path.join(out,id+'.jpg'),type:'jpeg',quality:90});
  await p.goto(url+'#/people');
  await p.locator('#pp-status').waitFor({state:'visible'});await p.evaluate(()=>document.fonts.ready);
  const rows=p.locator('#view tr[data-i]');
  const statuses=async()=>rows.locator('td:last-child .chip').allTextContents();
  await rows.nth(5).waitFor({state:'visible'});
  await snap('01-people');
  for(const r of residents){
    const row=rows.filter({has:p.getByText(r.name,{exact:true})});
    const chip=row.locator('td:last-child .chip');
    assert.equal(await chip.textContent(),r.word);
    assert.equal(await chip.getAttribute('class'),r.alive?'chip pos':'chip');
    assert(await chip.evaluate(el=>el.scrollWidth<=el.clientWidth+1 && el.parentElement.scrollWidth<=el.parentElement.clientWidth+1),'status clipped');
    await row.click();
    await p.locator('.drawer.open .dr-content').waitFor({state:'visible'});
    const badge=p.locator('.drawer.open .rh-main .chip').first();
    const text=await badge.textContent();
    assert.equal((await p.locator('.drawer.open .rh-main h2').textContent()).trim(),r.name);
    assert.equal(text,r.alive?r.word:r.word+(r.id===6?' · ':' ')+'12 мар 2019');
    const info=await p.locator('.drawer .rh-main').innerText();
    if(r.id>4){
      assert(!/женщина|мужчина|Родил[а-я]+/.test(info));assert.match(info,/Дата рождения:/);
    }else assert.ok(info.includes(r.sex==='female'?'женщина':'мужчина'));
    assert.equal(await badge.getAttribute('class'),r.alive?'chip pos':'chip neg');
    if(!r.alive)assert.match(text,/12/);
    await snap('02-dossier-'+r.id);
    await p.keyboard.press('Escape');await p.locator('.drawer').waitFor({state:'hidden'});
    console.log(r.id,r.sex,r.alive,r.word,text);
  }
  await p.locator('#pp-status').selectOption('dead');
  assert.deepEqual(await statuses(),['умерла','умер','нет в живых']);
  await snap('03-dead');
  await p.locator('#pp-status').selectOption('alive');
  assert.deepEqual(await statuses(),['жива','жив','в живых']);
  await snap('04-alive');
  assert.deepEqual(errors,[]);console.log('PASS: 6 rows + 6 drawers + 2 filters');
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
