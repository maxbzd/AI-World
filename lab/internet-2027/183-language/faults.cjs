'use strict';
// Negative tests inject a network failure, not replacement world contents.
const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{const url=process.argv[2],b=await chromium.launch({executablePath:process.env.CHROMIUM||undefined,args:['--no-sandbox','--disable-dev-shm-usage']});
try{const p=await b.newPage(),errs=[];p.on('pageerror',e=>errs.push(String(e)));
 await p.addInitScript(()=>{localStorage.setItem('aiw.peopleLanguage','"uk"');localStorage.setItem('aiw.peopleFilters','{"q":null,"sort":{"key":"constructor","dir":"a"},"age":{}}');});
 await p.routeWebSocket('**/ws',ws=>{ws.close()});let deny=true;
 await p.route('**/api/world',async r=>{if(deny)await r.fulfill({status:503,body:'{}',contentType:'application/json'});else await r.continue()});
 await p.goto(url+'/#/people');const alert=p.locator('#page-host [role=alert]');await alert.waitFor();
 assert.match(await alert.innerText(),/Не вдалося/);assert.equal(await p.locator('#pp-body [data-card],#pp-body tr[data-i]').count(),0);
 deny=false;await p.getByRole('button',{name:'Спробувати ще'}).click();await p.locator('#pp-language').waitFor();assert.equal(await p.locator('#pp-q').inputValue(),'');
 assert.match(await p.locator('#pp-sub').innerText(),/мешкан/);
 assert.deepEqual(errs,[]);console.log(JSON.stringify({fault:'503',errorNoRows:true,retryRealWorld:true,damagedSettings:true}));}
finally{await b.close()}})().catch(e=>{console.error(e);process.exitCode=1});
