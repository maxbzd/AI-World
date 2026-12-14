const {chromium}=require('playwright'),fs=require('fs'),p=require('node:path'),{pathToFileURL}=require('node:url'),vm=require('node:vm'),A=require('node:assert/strict');
const target=p.resolve(process.argv[2]||'AI-World-Studio-Atelier.html');
const file=pathToFileURL(target).href,testMode=process.argv[3]||'normal',movie=testMode==='record';
const motion=testMode==='reduced'?'reduce':'no-preference',out=p.resolve('shots','motion-'+testMode);
const id='film-review',url=file+'?id='+id;
fs.mkdirSync(out,{recursive:true});
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME||chromium.executablePath(),headless:true,args:['--disable-gpu']});
 const page=await browser.newPage({viewport:{width:1280,height:720},offline:true,reducedMotion:motion});
 page.setDefaultTimeout(4500);
 const faults=[],network=[],pressDelay=()=>page.waitForTimeout(300);
 page.on('pageerror',e=>faults.push(e.message));
 page.on('request',r=>{if(/^https?:/.test(r.url()))network.push(r.url())});
 // Observe and delay the canned response, never connect to a server. Capture server-side start payloads in the page only.
 await page.addInitScript(()=>{
   window.__mockOriginal=window.fetch.bind(window);
   Object.defineProperty(window,'fetch',{
     configurable:true,
     get(){return window.__mockWrapped||window.__mockOriginal},
     set(fn){
       window.__calls=[];
       const body=async (path,opt)=>{
         if(String(path).endsWith('/start')){
           window.__calls.push(JSON.parse(opt?.body||'{}'));await new Promise(r=>setTimeout(r,850));
         }
         return fn(path,opt)
       };
       window.__mockWrapped=body
     }
   });
 });
 const $=s=>page.locator(s),press=k=>page.keyboard.press(k),shot=async key=>page.screenshot({path:p.join(out,key+'.png')});
 const count=()=>page.evaluate(()=>window.__calls?.length||0);
 const where=()=>page.evaluate(()=>({mod:document.querySelector('.atelier-gate')?.dataset.phase,body:document.body.innerText.slice(-123),inert:document.getElementById('studio').inert,active:document.activeElement.getAttribute('data-do')||document.activeElement.getAttribute('data-gate')||document.activeElement.id||document.activeElement.tagName}));
 const act=(v)=>$('[data-do="'+v+'"]');
 const noMotion=async()=>A.deepEqual(await page.evaluate(()=>document.getAnimations().filter(a=>a.id.startsWith('atelier-')).map(a=>a.id)),[]);
 let cdp,captures=[],frameCount=0;
 async function freeze(label,at){
   let pick=await page.evaluate(t=>{
     const candidates=document.getAnimations().filter(a=>a.id.startsWith('atelier-'));
     const result=[];
     for(const a of candidates){
       a.pause();a.currentTime=Math.max(0,Math.min(t,a.effect.getTiming().duration-1));
       const e=a.effect.target;
       result.push({id:a.id,ms:a.currentTime,opacity:getComputedStyle(e).opacity,transform:getComputedStyle(e).transform})
     }return result
   },at);
   if(motion==='reduce')A.deepEqual(pick,[]);
   else A(pick.length>0,JSON.stringify({label,pick}));
   console.log('phase',label,pick);
   await shot(label)
 }
 const pause=ms=>page.waitForTimeout(ms);
 const timeline=async(slot)=>{
    await $('.atelier-mode [data-atelier=expand]').click();
    await $('.atelier-board').waitFor();
    if(movie)await pause(1150);
    else {
      await freeze('01-catalogue-start',0);await freeze('02-catalogue-mid',118);
      await page.evaluate(()=>{for(const a of document.getAnimations())if(a.id.startsWith('atelier-'))a.finish()});
      await shot('03-catalogue-end');
    }
    const search=$('.st-sidebar input[type=search]');
    await search.fill('№ 3');
    if(movie)await pause(900);
    await $('.st-list [data-pick="3"]').click();
    await $('.atelier-board').waitFor({state:'detached'});
    if(movie)await pause(1250);
    else {await freeze('04-sheet-return-start',0);await freeze('05-sheet-return-mid',123);}
    const tab=$('.st-tabs [data-do="Характер"]');
    await tab.click();
    if(movie)await pause(1200);
    await act('chat').click();await $('.st-chat').waitFor();
    if(movie)await pause(1300);
    else {await freeze('06-coauthor-open',92);}
    await press('Escape');await press('Escape');A.equal(await $('.st-chat').isVisible(),false);
    if(movie)await pause(900);
    else await shot('07-coauthor-interrupted');
    if(motion==='reduce')await noMotion();
    await $('.st-tabs [data-do="Профиль"]').press('Enter');
    await $('[data-k=name]').fill('Вероника Фишер · проба');
    await page.locator('.st-bar small:text-is("✓ Черновик на устройстве")').waitFor();
    if(movie)await pause(1150);
 };
 try{
   await page.goto(url);
   await $('.st-tabs [role=tab]').first().waitFor();
   if(movie){
    cdp=await page.context().newCDPSession(page);
    cdp.on('Page.screencastFrame',evt=>{
       cdp.send('Page.screencastFrameAck',{sessionId:evt.sessionId}).catch(()=>{});
       if(!evt.metadata.timestamp)return;
       const name='frame-'+String(frameCount++).padStart(5,'0')+'.jpg';
       fs.writeFileSync(p.join(out,name),Buffer.from(evt.data,'base64'));
       captures.push([name,evt.metadata.timestamp]);
    });
    await cdp.send('Page.startScreencast',{format:'jpeg',quality:85,maxWidth:1280,maxHeight:720,everyNthFrame:1});
    await pause(1500)
   }
   await timeline();
   const start=act('start');
   if(!movie){
     await start.evaluate(el=>{el.click();el.click()});
     A.equal(await $('.atelier-gate[open]').count(),1);A.equal(await count(),0);
     await shot('08-confirm');
     await press('Escape');A.equal(await $('.atelier-gate[open]').count(),0);
     A.equal((await where()).active,'start');A.equal(await count(),0);
   }
   await start.press('Enter');await $('.atelier-gate[data-phase=confirm][open]').waitFor();if(movie)await pause(1300);
   await $('.atelier-gate [data-gate=yes]').click();
   await $('.atelier-gate[data-phase=sending][open]').waitFor();
   if(!movie){
     await page.evaluate(()=>{const b=document.querySelector('[data-do=start]');const root=document.getElementById('studio');
       root.onclick({target:b});root.onclick({target:b});b.click();b.click()});
     await press('Escape');await pause(130);
     A.equal(await count(),1);A.equal((await where()).mod,'sending');A.equal((await where()).inert,true);
     console.log('SENDING',await where(),'POST count',await count());await shot('09-pending');
   }
   await $('.atelier-gate[data-phase=error][open]').waitFor();
   A.equal(await count(),1);A.equal((await where()).inert,false);
   A.match(await $('.gate-message').innerText(),/Черновик сохранён/);
   A.match(await $('.gate-message').innerText(),/полной версии/);
   if(movie)await pause(1600);else await shot('10-503-or-offline');
   await $('.atelier-gate [data-gate=back]').click();
   A.equal((await where()).active,'start');
   A.equal(await $('[data-k=name]').inputValue(),'Вероника Фишер · проба');
   if(movie)await pause(1450);
   if(!movie){
     await start.press('Enter');await $('.atelier-gate [data-gate=yes]').click();
     await $('.atelier-gate[data-phase=error][open]').waitFor();A.equal(await count(),2);
     await $('.atelier-gate [data-gate=retry]').click();await $('.atelier-gate[data-phase=confirm][open]').waitFor();
     await press('Escape');A.equal(await count(),2);
     await page.reload();await $('.st-tabs [role=tab]').first().waitFor();
     A.equal(await $('[data-k=name]').inputValue(),'Вероника Фишер · проба');
     if(motion==='reduce')await noMotion();
     await shot('11-draft-after-reload')
   }
   A.deepEqual(faults,[]);A.deepEqual(network,[]);
   console.log('PASS',testMode,'zero external requests')
 }catch(e){await shot('failure');console.log('FAIL',testMode,e.message,await where(),faults,network);process.exitCode=1}
 finally{
  if(cdp){await cdp.send('Page.stopScreencast');await pause(150);fs.writeFileSync(p.join(out,'capture.json'),JSON.stringify(captures));console.log('Capture frames',captures.length)}
  await browser.close()
 }
})();
