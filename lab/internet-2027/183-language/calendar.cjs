// Real civil-month boundary in a disposable R6 database. Date formatting must not shift west of UTC.
const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{assert.equal(process.env.LANG183_DISPOSABLE,'1');const origin=process.argv[2];
 const w=await(await fetch(origin+'/api/world')).json();assert.equal(w.seed,183001);assert.equal(w.date,'2019-01-31');
 const b=await chromium.launch({executablePath:process.env.CHROMIUM||undefined,args:['--no-sandbox','--disable-dev-shm-usage']});
 try{const p=await b.newPage({timezoneId:'America/Los_Angeles'});await p.goto(origin+'/#/people');await p.locator('#pp-language').selectOption('uk');
 const original='  '+w.residents[0].name+'  ';await p.locator('#pp-q').fill(original);await p.waitForTimeout(180);
 assert.match(await p.locator('#pp-sub').innerText(),/31 січня 2019/);
 const run=await fetch(origin+'/api/run',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({days:1})});assert.equal(run.status,200);
 await p.waitForFunction(()=>document.querySelector('#pp-sub')?.textContent.includes('1 лютого 2019'));
 assert.equal(await p.locator('#pp-q').inputValue(),original);await p.locator('#pp-language').selectOption('ru');
 assert.match(await p.locator('#pp-sub').innerText(),/1 февраля 2019/);assert.equal(await p.locator('#pp-q').inputValue(),original);
 console.log(JSON.stringify({before:'2019-01-31',after:'2019-02-01',queryPreserved:true,zone:'America/Los_Angeles',manualSteps:1}));
 }finally{await b.close()}})().catch(e=>{console.error(e);process.exitCode=1});
