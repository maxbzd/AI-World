// The server is the authority. Presentation preferences never select or mutate a saved world.
const $=id=>document.getElementById(id), root=$('content'), notice=$('notice');
const choices=['worker','service','from_zero'];
const words={
ru:{title:'Первые 15 минут',eyebrow:'AI WORLD · ЛОКАЛЬНАЯ СИМУЛЯЦИЯ',intro:'Три способа познакомиться с миром. Каждый старт создаёт отдельное вымышленное сохранение. Миры обычной игры не меняются.',
worker:['После работы','Обычный работник делает городские зарисовки в свободное время.'],service:['Молодой сервис','У местной службы «Лист» уже есть владелец и начальный капитал. Клиентов и прибыль никто не обещает.'],from_zero:['Мир без крупных сетей','Начните без крупных площадок и готовых сервисов. Обычные жители и базовая публичная лента движка остаются.'],
new:'Создать демомир',normal:'Обычная новая игра',hints:'Показывать подсказки',again:'Продолжить незаконченный старт',cancel:'Отменить выбор',waiting:'Подготовка локального мира…',loading:'Загрузка…',broken:'Не удалось завершить действие.',retry:'Повторить',open:'Открыть это сохранение',switch:'Мир не открыт. Открытие переключит активный мир.',worlds:'Мои миры',full:'Открыть полный мир R6',demo:'Демонстрационный мир · не входит в выборку разнообразия',preset:'Демонстрационный персонаж',generated:'Житель, созданный движком',first:'Первое действие: посмотрите досье жителя. Или сразу рассчитайте первый день.',
profile:'Открыть досье',search:'Найти жителя',placeholder:'Имя или номер',nothing:'Ничего не найдено',date:'Дата мира',run:'Рассчитать первый день',done:'Первый день уже рассчитан',day:'Симуляция дошла до следующего дня.',scope:'Действие меняет только это демосохранение. Движок рассчитывает день по обычным правилам.',back:'Назад',jobs:'Занятие',hobby:'Хобби',age:'Возраст',city:'Город',unknown:'Не указано',firms:'Компании мира',quiet:'Подсказки отключены',hide:'Отключить подсказки',show:'Вернуть подсказки',from_zero_note:'На старте нет заранее добавленных крупных сетей.',disabled:'Демонстрационные миры выключены.',mode:'Для старта и расчёта выберите встроенные правила в Настройках. Внешние модели не вызываются.'},
en:{title:'Your first 15 minutes',eyebrow:'AI WORLD · LOCAL SIMULATION',intro:'Three ways into the world. Each creates a separate fictional save; your ordinary worlds are unchanged.',
worker:['After work','An ordinary worker makes urban sketches in their spare time.'],service:['A young service','Leaf opens with a local owner and starting capital. Customers and profit are not guaranteed.'],from_zero:['Without big networks','Start without large platforms or preinstalled services. Ordinary residents and the engine’s basic public feed remain.'],
new:'Create demo world',normal:'Ordinary new game',hints:'Show hints',again:'Resume unfinished start',cancel:'Cancel selection',waiting:'Preparing a local world…',loading:'Loading…',broken:'Could not complete the action.',retry:'Retry',open:'Open this save',switch:'This world is not open. Opening it will switch the active world.',worlds:'Saved worlds',full:'Enter the full R6 world',demo:'Demonstration world · excluded from diversity samples',preset:'Demonstration character',generated:'Engine-generated resident',first:'First action: open a resident profile. Or calculate the first day now.',
profile:'Open resident profile',search:'Find a resident',placeholder:'Name or number',nothing:'No residents found',date:'World date',run:'Calculate the first day',done:'First day already calculated',day:'The simulation reached the next day.',scope:'This action changes only this demo save. Its future is computed by the regular engine.',back:'Back',jobs:'Occupation',hobby:'Hobby',age:'Age',city:'City',unknown:'Not specified',firms:'Businesses in this world',quiet:'Hints are off',hide:'Turn hints off',show:'Restore hints',from_zero_note:'No large platforms were installed at the start.',disabled:'Demonstration worlds are disabled.',mode:'Choose offline rules in Settings to create or advance a demo. No external model calls are made.'}
};
const save=(key,val)=>{try{localStorage.setItem('aiw.firstday.'+key,val)}catch{}};
const get=key=>{try{return localStorage.getItem('aiw.firstday.'+key)}catch{return null}};
let url=new URL(location.href), lang=get('lang')|| (navigator.language?.startsWith('ru')?'ru':'en');
if(!Object.hasOwn(words,lang))lang='ru';
let hints=get('hints')!=='off',generation=0, busy=false,world=null,query='', state=null, screen=null;
const t=()=>words[lang], tr=k=>t()[k];
function element(tag,text,cls=''){const el=document.createElement(tag);if(text!=null)el.textContent=text;if(cls)el.className=cls;return el}
function button(label,fn,cls=''){const b=element('button',label,cls);b.type='button';b.onclick=fn;return b}
function link(label,href){const a=element('a',label,'go');a.href=href;return a}
function notes(message='',bad=false){notice.textContent=message;notice.classList.toggle('bad',bad)}
async function api(path,post){
 const reply=await fetch('/app/api'+path,{cache:'no-store',headers:{'X-AIWorld':'1',...(post===undefined?{}:{'Content-Type':'application/json'})}, ...(post===undefined?{}:{method:'POST',body:JSON.stringify(post)})});
 const data=await reply.json(); if(!reply.ok){const e=new Error(data.error||String(reply.status));e.status=reply.status;throw e}return data
}
function locationTo(params,replace=true){
 url=new URL(location.pathname,location.origin);for(const [key,val] of Object.entries(params))if(val!=null)url.searchParams.set(key,val);
 history[replace?'replaceState':'pushState'](null,'',url);
}
function plain(){return link(tr('normal'),'/menu/#new')}
function heading(title,sub){const h=element('h1',title);h.tabIndex=-1;root.append(element('div',tr('eyebrow'),'kicker'),h);if(sub)root.append(element('p',sub,'subtle'))}
function setHints(){hints=!hints;save('hints',hints?'on':'off');render();root.querySelector('[data-hints]')?.focus()}
function hintsButton(){const b=button(hints?tr('hide'):tr('show'),setHints);b.dataset.hints='1';b.setAttribute('aria-pressed',String(hints));return b}
function chooser(){
 heading(tr('title'),tr('intro'));
 root.append(hintsButton());const deck=element('section',null,'deck');
 for(const kind of choices){const card=element('article');card.append(element('h2',tr(kind)[0]),element('p',tr(kind)[1]));
 const b=button(tr('new'),()=>choose(kind),'primary');b.dataset.start=kind;
 if(state?.mode!=='mock')b.disabled=true;
 card.append(b);deck.append(card)}root.append(deck,plain());
 if(state?.mode!=='mock')root.append(element('p',tr('mode')),link('Settings / Настройки','/menu/#settings'))
}
function pending(){
 const kind=url.searchParams.get('kind');heading(tr('again'),choices.includes(kind)?tr(kind)[0]:'');
 root.append(button(tr('again'),()=>create(),'primary'),button(tr('cancel'),()=>{locationTo({});reload()}))
}
function choose(kind){
 const arr=new Uint8Array(16);crypto.getRandomValues(arr);const token=Array.from(arr,v=>v.toString(16).padStart(2,'0')).join('');
 locationTo({kind,token});create()
}
function panel(){
 const origin=world.origin; const id=url.searchParams.get('world'); const selected=url.searchParams.get('person');
 if(selected){
   const p=world.residents.find(x=>String(x.id)===selected);
   heading(p?.name||tr('nothing'),tr('demo'));
   if(p){const box=element('article');box.dataset.profile=p.id;
     box.append(element('b',p.demonstration?tr('preset'):tr('generated')),element('p',tr('jobs')+': '+(p.profession||tr('unknown'))),element('p',tr('age')+': '+p.age+' · '+tr('city')+': '+p.city));
     if(p.hobbies?.length)box.append(element('p',tr('hobby')+': '+p.hobbies.join(' · ')));root.append(box)}
   root.append(button(tr('back'),()=>{locationTo({world:id});render()}));return;
 }
 heading(tr(origin.kind)[0],tr('demo'));
 if(hints)root.append(element('p',tr('first')));root.append(hintsButton());
 const block=element('div',null,'actions');const focus=world.residents.find(p=>p.id===origin.focus);
 if(focus){const b=button(tr('profile')+' · '+focus.name,()=>profile(focus.id),'primary');b.id='focus';block.append(b)}
 const day=button(world.day_done?tr('done'):tr('run'),()=>advance());day.id='advance';day.disabled=world.day_done||state?.mode!=='mock';block.append(day);root.append(block);
 root.append(element('p',tr('date')+': '+world.date,'clock'),element('p',tr('scope'),'subtle'));
 if(origin.kind==='from_zero')root.append(element('p',tr('from_zero_note')));
 if(world.companies.length)root.append(element('p',tr('firms')+': '+world.companies.map(b=>b.name).join(' · ')));
 const search=element('section',null,'pane'), label=element('label',tr('search'));label.htmlFor='search';const input=element('input');input.id='search';input.type='search';input.placeholder=tr('placeholder');input.value=query;
 const results=element('ul');results.id='results';results.setAttribute('aria-live','polite'); const show=()=>{results.replaceChildren();
 const q=input.value.trim().toLocaleLowerCase(lang); const rows=world.residents.filter(p=>!q||p.name.toLocaleLowerCase(lang).includes(q)||String(p.id)===q);
 for(const p of rows){const li=element('li');li.append(button(p.name+(p.demonstration?' · '+tr('preset'):''),()=>profile(p.id)));results.append(li)}
 if(!rows.length)results.append(element('li',tr('nothing')));};input.oninput=()=>{query=input.value;show()};
 search.append(label,document.createElement('br'),input,results);root.append(search);show();
 const nav=element('div',null,'actions');nav.append(button(tr('full'),async()=>{await run(async()=>{await readWorld(id);location.assign('/')})}),link(tr('worlds'),'/menu/#worlds'));root.append(nav)
}
function profile(person){locationTo({world:url.searchParams.get('world'),person},false);render();root.querySelector('h1')?.focus()}
function render(){
 root.replaceChildren();document.documentElement.lang=lang;$('lang').value=lang;document.title='AI World · '+tr('title');
 if(busy){root.append(element('p',tr('loading')));return}
 if(screen==='disabled'){heading(tr('disabled'));root.append(plain());return}
 if(screen==='open'){heading(tr('title'),tr('switch'));root.append(button(tr('open'),()=>openSave(url.searchParams.get('world')),'primary'),link(tr('worlds'),'/menu/#worlds'));return}
 if(screen==='error'){heading(tr('broken'));root.append(button(tr('retry'),reload),link(tr('worlds'),'/menu/#worlds'));return}
 if(world){panel();return}
 if(url.searchParams.has('token'))pending();else chooser()
}
async function readWorld(id){
 const result=await api('/firstday/'+encodeURIComponent(id));
 if(result.world_id!==id||!choices.includes(result.origin?.kind)||result.origin?.natural_sample!==false||!Array.isArray(result.residents))throw Error('Invalid world response');return result
}
async function run(fn){
 if(busy)return;busy=true;notes();const seq=++generation;render();
 try{await fn(seq)}catch(e){if(seq===generation){world=null;screen='error';notes(tr('broken')+' '+e.message,true)}}finally{if(seq===generation){busy=false;render()}}
}
async function create(){await run(async seq=>{
 const kind=url.searchParams.get('kind'), token=url.searchParams.get('token');if(!choices.includes(kind)||!/^[a-f0-9]{32}$/.test(token))throw Error('Invalid selection');
 const r=await api('/firstday',{kind,token});if(seq!==generation)return;
 if(r.id!=='demo-'+token)throw Error('Unexpected save');locationTo({world:r.id});
 await api('/worlds/'+r.id+'/open',{});const w=await readWorld(r.id);if(seq===generation){world=w;screen=null;query=''}
})}
async function openSave(id){await run(async seq=>{await api('/worlds/'+encodeURIComponent(id)+'/open',{});const w=await readWorld(id);if(seq===generation){world=w;screen=null}})}
async function advance(){const id=url.searchParams.get('world');await run(async seq=>{const w=await api('/firstday/'+encodeURIComponent(id)+'/advance',{});
 if(w.world_id!==id||!w.day_done)throw Error('Unconfirmed day');if(seq===generation){world=w;notes(tr('day'))}})}
async function reload(){
 const seq=++generation;busy=true;world=null;screen=null;url=new URL(location.href);query='';notes();render();
 try{const app=await api('/state');if(seq!==generation)return;state=app;
 if(!state.firstday_enabled){screen='disabled';return}
 const id=url.searchParams.get('world');if(id){if(!/^[A-Za-z0-9_-]{1,60}$/.test(id))throw Error('Invalid world');
 if(app.world?.id!==id){
 const saved=await api('/worlds');if(seq!==generation)return;
 if(!saved.worlds.some(w=>w.id===id && w.demonstration===true))throw Error(lang==='en'?'Not a demonstration save':'Это не демонстрационное сохранение');
 screen='open';return}const w=await readWorld(id);if(seq!==generation)return;world=w}
 }catch(e){if(seq===generation){screen='error';notes(tr('broken')+' '+e.message,true)}}finally{if(seq===generation){busy=false;render()}}
}
$('lang').onchange=e=>{lang=e.target.value;save('lang',lang);render()};
addEventListener('popstate',reload);addEventListener('pageshow',e=>{if(e.persisted)reload()});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!busy)reload()});reload();
