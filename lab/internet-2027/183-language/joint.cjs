// Both backing APIs are the pinned Rust modules. No fake rows and no API for opening third-party services.
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs');
(async()=>{const origin=process.argv[2],b=await chromium.launch({executablePath:process.env.CHROMIUM||undefined,args:['--no-sandbox','--disable-dev-shm-usage']});
try{
 const world=await(await fetch(origin+'/api/world')).json();assert.equal(world.world_id,'lang183');const posts=world.posts;
 const cat=(id,l,q)=>fetch(origin+'/api/internet/catalog?'+new URLSearchParams({world_id:id,lang:l,query:q}));
 const catRU=await(await cat('lang183','ru','Твиттер')).json(),catUK=await(await cat('lang183','uk','Твіттер')).json();
 assert.deepEqual(catRU.apps,[]);assert.deepEqual(catUK.apps,[]);assert.equal((await cat('another','uk','Твіттер')).status,409);
 const before=await(await fetch(origin+'/api/events?after=0&limit=5000')).text();
 const page=await b.newPage({viewport:{width:768,height:900}});await page.goto(origin+'/#/people');await page.locator('#pp-language').selectOption('uk');
 assert.equal(await page.locator('#play-tabs [data-page=people] span').textContent(),'Мешканці');await page.locator('#play-tabs [data-page=social]').click();
 await page.locator('[data-localization]').click();const panel=page.locator('.loc114');await panel.locator('[data-row]').first().waitFor();
 const originals=await panel.locator('.loc-original').allTextContents();
 const fields=panel.locator('input[name=query]');await fields.fill('Київ');await panel.locator('[name=interface]').selectOption('uk');
 await panel.locator('[data-row]').first().waitFor();assert.equal(await fields.inputValue(),'Київ');assert.equal(await panel.getAttribute('lang'),'uk');
 const original=posts.find(p=>p.text.includes('Севріна')).text;const row=panel.locator('[data-row]').filter({hasText:original});assert.equal(await row.count(),1);
 assert.equal((await panel.innerText()).includes('777 ₴'),false);
 await row.locator('[data-tr]').click();await row.locator('[data-dismiss]').waitFor();assert.ok((await row.innerText()).includes(original));assert.ok((await row.innerText()).includes('12,45 ₴'));
 await panel.locator('[data-close]').click();await page.locator('#play-tabs [data-page=people]').click();assert.equal(await page.locator('#pp-language').inputValue(),'uk');
 const after=await(await fetch(origin+'/api/events?after=0&limit=5000')).text();assert.equal(before,after);
 console.log(JSON.stringify({seed:world.seed,catalogAliases:true,noUnverifiedApps:true,wrongWorld409:true,original,originalPreserved:true,privateMessageExcluded:true,noNewEvents:true,returnedToUK:true,postCount:posts.length}));
}finally{await b.close()}})().catch(e=>{console.error(e);process.exitCode=1});
