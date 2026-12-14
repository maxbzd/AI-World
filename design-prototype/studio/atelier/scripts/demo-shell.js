/* Disconnected sample. We don't call a game server, any model, or load account data. */
const params=new URLSearchParams(location.search);
const demoEntry=params.get('entry'),demoCount=params.get('people')==='125'?125:40;
const demoName='Мой мир', demoDate='2019-01-01';
const demoBackupFetch=globalThis.fetch.bind(globalThis);
let demoLocalPrepare=0;
const sampleUrl=(more={})=>{
 const url=new URL(location.href);url.search='';
 for(const [k,v] of Object.entries({id:params.get('id'),people:demoCount,...more}))if(v!==null)url.searchParams.set(k,v);
 return url.href
};
globalThis.fetch=async (input,options)=>{
 let u;try{u=new URL(String(input),location.href)}catch{return Response.json({error:'Внешний доступ в автономной пробе отключён.'},{status:403})}
 if(u.protocol==='data:')return demoBackupFetch(input,options);
 if(!u.pathname.startsWith('/app/api/studio/'))return Response.json({error:'Автономная проба. Сервер не подключён.'},{status:403});
 const part=u.pathname.split('/').at(-1),value=JSON.parse(options?.body||'{}');
 if(part==='prepare'){
    if(params.has('error')&&demoLocalPrepare++===0)return Response.json({error:'Список не загрузился. Нажмите «Повторить».'},{status:503});
    const out=makeDraft({name:demoName,date:demoDate,residents:demoCount},value.admit);
    out.revision='atelier-2052-'+demoCount;
    return Response.json(out)
 }
 if(part==='create-character'&&value.random!=null){
   const sample=person(value.id,1+value.random%34);
   return Response.json({reply:'Пример случайной карточки. Применяется только по вашей кнопке.',person:sample})
 }
 if(part==='start')return Response.json({error:'Это пробная Студия. Запуск игры доступен только в полной версии.'},{status:409});
 return Response.json({error:'Модели не подключены. Ручное редактирование и черновики доступны.'},{status:403})
};
const hotel=document.getElementById('studio');
if(demoEntry){
 const settings=demoEntry==='models';
 hotel.classList.add('atelier');
 const welcome=document.createElement('div');welcome.className='st-welcome';
 welcome.style.backgroundImage='linear-gradient(90deg,#151825f2 20%,#172535b4 64%),url("'+demoArt.title+'")';
 welcome.innerHTML=`<div><strong>AI WORLD · АВТОНОМНАЯ ПРОБА</strong><h1>${settings?'Модели не подключены':'Миры'}</h1><p>${settings?'В этом примере нет доступа к модели, ключам или вашим сохранениям. Черновик остался на этом устройстве.':'Рабочая библиотека миров в пробе не подключена. Можно открыть тот же локальный черновик или новый тестовый состав.'}</p><a class="gold" style="display:inline-block;margin:0 0 0 3px;padding:12px 17px;border-radius:9px;background:#f0c49c;color:#251a13;font-weight:700;" href="${sampleUrl()}">Вернуться в студию →</a></div>`;
 hotel.append(welcome)
}else{
 const sync=()=>{
   const bar=hotel.querySelector('.st-bar');
   if(!bar)return;
   for(const link of hotel.querySelectorAll('a[href^="/menu/"]')){
     const val=link.getAttribute('href');
     link.href=sampleUrl({entry:val.includes('#settings')?'models':'worlds'})
   }
   if(bar.querySelector('.atelier-demo-label'))return;
   const demo=document.createElement('a');
   demo.className='atelier-demo-label';demo.textContent='ПРОБА · '+demoCount;
   demo.setAttribute('aria-label','Автономный пример, '+demoCount+' жителей. Открыть пример на '+(demoCount===40?125:40)+'.');
   demo.title=demoCount===40?'Открыть пример на 125 жителей':'Открыть пример на 40 жителей';
   demo.href=sampleUrl({people:demoCount===40?125:40});
   const tag=bar.querySelector('strong');
   tag?.after(demo)
 };
 const demoObserver=new MutationObserver(sync);
 demoObserver.observe(hotel,{subtree:true,childList:true});sync()
}
