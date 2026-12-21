const $=id=>document.getElementById(id);
const money=n=>new Intl.NumberFormat('ru-RU',{style:'currency',currency:'UAH'}).format(n/100);
const shop={books_purchase:'Книги',groceries_week:'Продукты на неделю',flowers_bouquet:'Букет цветов',food_delivery:'Доставка еды',clothing_outfit:'Одежда',shoes:'Обувь',hobby_supplies:'Материалы для хобби',headphones:'Наушники',smartphone:'Смартфон',laptop:'Ноутбук',concert_ticket:'Билет на концерт',cinema_ticket:'Билет в кино',sports_equipment:'Спортивный инвентарь'};
const success={enroll:'Герой создан',post:'Запись опубликована',message:'Сообщение доставлено. Ответ не гарантирован',order:'Заказ оплачен',publish_site:'Личная страница опубликована'};
function receiptText(v,req){
 if(v.accepted)return success[req.action.kind]||'Действие выполнено';
 const s=v.reason||'Действие отклонено';
 if(/afford|not enough money/.test(s))return 'Не хватает средств';
 if(/enough today|too many/.test(s))return 'Достигнут дневной лимит';
 if(/in prison|serving in the army/.test(s))return 'Житель сейчас недоступен';
 if(/waiting for a reply|almost the same/.test(s))return 'Подождите ответа или измените сообщение';
 return s;
}
const modes={observer:'Наблюдатель',player:'Герой',god:'Режим Бога · действия за героя недоступны'};
let mode='observer',token='',state=null,epoch=0,busy=false,pending=null;
// Persist only a random request reference, never a message, name, session token or world path.
const marker='aiworld.player.pending.v1';
const remember=id=>{try{id?sessionStorage.setItem(marker,id):sessionStorage.removeItem(marker)}catch{}};
const readMarker=()=>{try{return sessionStorage.getItem(marker)}catch{return null}};
const status=s=>{$('status').textContent=s};
function lines(id,items,empty,draw){const node=$(id);node.replaceChildren();for(const item of items){const li=document.createElement('li');draw(li,item);node.append(li)}if(!items.length){const li=document.createElement('li');li.textContent=empty;node.append(li)}}
async function api(path,body,auth=token){const r=await fetch('/api/player'+path,{method:body?'POST':'GET',cache:'no-store',credentials:'same-origin',headers:{...(body?{'Content-Type':'application/json'}:{}),...(auth?{'x-aiworld-player':auth}:{})},body:body?JSON.stringify(body):undefined});const data=await r.json().catch(()=>({}));if(!r.ok){const err=new Error(data.error||'Сервер недоступен ('+r.status+')');err.status=r.status;throw err}return data}
function controls(){for(const id of ['player','observer','god','enroll','refresh','submit','retry'])$(id).disabled=busy;for(const id of Object.keys(modes))$(id).setAttribute('aria-pressed',String(mode===id));$('mode').textContent=modes[mode];$('retry').hidden=!pending || mode!=='player'}
function hidePrivate(){state=null;$('panel').hidden=true;$('mail').replaceChildren();$('profile').textContent='';$('to').replaceChildren();$('text').value='';$('site').hidden=true;$('body').textContent=''}
function options(id,vals){const old=$(id).value;$(id).replaceChildren(...vals.map(([k,v])=>new Option(v,k)));if(vals.some(([k])=>String(k)===old))$(id).value=old}
function fields(){const k=$('kind').value;$('recipient').hidden=k!=='message';$('choice').hidden=k!=='order';$('content').hidden=k==='order';$('text').required=k!=='order';$('text').maxLength=k==='message'?400:500}
function render(s){state=s;const isPlayer=mode==='player' && s.mode==='player';$('panel').hidden=false;$('enroll').hidden=!!s.profile||!isPlayer;$('work').hidden=!s.profile?.alive||!isPlayer;
 const p=s.profile;$('profile').textContent=p?(p.name+' · №'+p.id+(p.alive?'':' · не жив')+(isPlayer?' · '+money(s.wallet_minor)+(s.busy_until>s.minute?' · занят ещё '+(s.busy_until-s.minute)+' мин.':''):'')):'Герой ещё не создан. Один вход в режим его не создаёт.';
 options('to',(s.contacts||[]).map(x=>[x.id,x.name]));options('category',[...Object.keys(shop).filter(x=>(s.catalog||[]).includes(x)),...(s.catalog||[]).filter(x=>!Object.hasOwn(shop,x))].map(x=>[x,shop[x]||x.replaceAll('_',' ')]));
 lines('mail',[...(s.inbox||[]).map(x=>({...x,dir:'От №',peer:x.from})),...(s.outbox||[]).map(x=>({...x,dir:'Для №',peer:x.to}))].sort((a,b)=>b.at-a.at),'Нет сообщений.',(li,m)=>li.textContent=m.dir+m.peer+': '+m.text);
 lines('feed',s.publications,'Пока нет публикаций.',(li,p)=>{li.textContent='№'+p.author+' · '+p.text;if(p.site){const b=document.createElement('button');b.textContent='Открыть страницу';b.onclick=()=>openSite(p.id);li.append(' ',b)}});
 fields();controls()}
async function openSite(id){const mine=epoch,world=state?.world_id;try{const v=await api('/site/'+id+'?world_id='+encodeURIComponent(world));if(mine!==epoch||world!==state?.world_id)return;$('body').textContent=v.text;$('site').hidden=false;$('close').focus()}catch(e){if(mine===epoch)status(e.message)}}
async function refresh(label='Данные мира обновлены.'){const mine=++epoch;try{const s=await api('');if(mine!==epoch)return;
 if(mode==='player' && (s.mode!=='player'||(state&&state.world_id!==s.world_id))){token='';mode='observer';pending=null;hidePrivate();label='Мир или сеанс сменился. Войдите в режим героя снова.'}
 if(mode==='player' && !pending && readMarker()){
   const k=readMarker(),x=await api('/receipt/'+encodeURIComponent(k)+'?world_id='+encodeURIComponent(s.world_id));
   if(mine!==epoch)return;
   label=x.receipt?(x.receipt.accepted?'Предыдущее действие уже выполнено; повтор не нужен.':'Предыдущее действие было отклонено.'):'В этом мире предыдущей квитанции нет. Ничего не отправлено повторно.';
   remember('');
 }
 render(s);status(label)}catch(e){if(mine===epoch){hidePrivate();status(e.message)}}}
async function switchTo(next){if(busy)return;busy=true;controls();const prior=token,world=state?.world_id;++epoch;hidePrivate();mode='observer';token='';pending=null;controls();
 try{const id=world||(await api('',null,'')).world_id;const m=await api('/mode',{mode:next,world_id:id},prior);token=m.token||'';mode=next;await refresh(next==='god'?'Вмешательства выполняются отдельно на Сцене. Переход сюда ничего не записал.':'Режим изменён. Игровое действие не выполнялось.')}catch(e){status(e.message)}finally{busy=false;controls()}}
async function execute(action,retry=false){if(busy||mode!=='player'||!state)return;
 if(!retry&&pending){status('Есть действие без подтверждённого ответа. Сначала повторите тот же запрос.');return}
 busy=true;controls();const req=retry?pending:{world_id:state.world_id,request_id:crypto.randomUUID(),expected_revision:state.revision,minute:state.minute,action};pending=req;remember(req.request_id);
 try{const v=await api('/act',req);pending=null;remember('');$('text').value='';await refresh((v.accepted?'Выполнено':'Отказ')+' · '+receiptText(v,req)+(v.cost_minutes?' · '+v.cost_minutes+' мин.':'')+(v.delta_minor?' · '+money(v.delta_minor):''))}
 catch(e){if(e.status && e.status<500){pending=null;remember('');await refresh(e.message)}else status('Ответ не получен. Повторите тот же запрос, чтобы проверить результат.')}finally{busy=false;controls()}}
for(const k of Object.keys(modes))$(k).onclick=()=>switchTo(k);
$('refresh').onclick=()=>refresh();$('enroll').onclick=()=>execute({kind:'enroll'});$('retry').onclick=()=>execute(null,true);
$('kind').onchange=fields;$('write').onsubmit=e=>{e.preventDefault();const kind=$('kind').value,text=$('text').value.trim();const a=kind==='order'?{kind,category:$('category').value,tier:'standard'}:kind==='message'?{kind,to:Number($('to').value),text}:{kind,text};execute(a)};
$('close').onclick=()=>{$('site').hidden=true;$('body').textContent='';$('refresh').focus()};
addEventListener('pagehide',()=>{++epoch;token='';mode='observer';pending=null;hidePrivate();controls()});addEventListener('pageshow',e=>{if(e.persisted)refresh()});
controls();refresh();
