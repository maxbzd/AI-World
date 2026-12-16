'use strict';
// This window belongs to one local operator and one world copy. It never
// trusts the display state as a receipt; every action returns to R6.
const el=id=>document.getElementById(id);
const put=(id,s)=>{el(id).textContent=s};
const box=id=>{el(id).replaceChildren();return el(id)};
function button(parent,label,fn,primary=false,disabled=false){
  const b=document.createElement('button');b.type='button';b.textContent=label;
  if(primary)b.className='primary';b.disabled=disabled;b.onclick=fn;parent.append(b);return b;
}
const verdict={dawn:'Все огни зажглись',dusk:'Рассвет не наступил',jammed:'Переключатель заедает'};
const topics={jam:'Переключатель заедает',hint:'Попробуйте зажечь огни слева направо',
  thanks:'Спасибо за игру',investigating:'Автор: проверяю замечание'};
const errors={busy:'Не нашлось свободного времени.',price_changed:'Цена уже другая.',
  insufficient_funds:'Не хватает игровых денег.',play_current_version_first:'Сначала закончи партию этой версии.',
  unavailable:'Выпуск недоступен.',stale_or_invalid:'Мир изменился. Перечитай условия.',
  unchanged:'Такая оценка уже есть.',not_allowed:'Действие недоступно.'};
let epoch=0,state=null,token=null,pending=null,sending=false;
const notice=s=>put('notice',s);
function hide(message){
  el('page').hidden=true;put('title','Игры жителей');put('context','');put('mode','Симуляция · AI World');
  el('confirm').close();pending=null;state=null;notice(message);
}
async function load(message=''){
  const id=++epoch;hide('Открываем мир…');
  try{
    const response=await fetch('/game',{cache:'no-store'});
    if(!response.ok)throw Error('world unavailable');
    const now=await response.json();
    if(id!==epoch)return;
    token=response.headers.get('X-Local-Form');
    state=now;
    put('mode',now.actor?'Симуляция · Режим Бога · житель №'+now.actor:'Симуляция · наблюдение');
    if(!now.page){notice('Выпуск пока не опубликован или уже отозван.');return}
    render(now);notice(message||'Просмотр ничего не покупает и не отнимает игровое время.');
  }catch(e){if(id===epoch)hide('Не удалось прочитать мир. Нажми «Обновить».')}
}
el('refresh').onclick=()=>{if(!sending)load()};
el('confirm').oncancel=()=>{pending=null};
el('cancel').onclick=()=>{pending=null;el('confirm').close()};
function ask(command,terms){
  if(!state?.actor||sending||pending)return;
  pending={world_id:state.world_id,actor:state.actor,request_id:crypto.randomUUID(),
    expected_revision:state.revision,expected_minute:state.now_minute,author:state.author,
    work:state.work,version:state.page.version,command};
  put('terms','За жителя №'+state.actor+' · версия '+state.page.version+'. '+terms);
  el('confirm').showModal();
}
el('accept').onclick=async()=>{
  if(!pending||sending)return;
  const q=pending;pending=null;sending=true;const id=++epoch;
  el('confirm').close();el('refresh').disabled=true;el('page').inert=true;notice('Проверяем условия…');
  try{
    const response=await fetch('/game',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Form':token},body:JSON.stringify(q)});
    if(!response.ok)throw Error('no receipt');
    const r=await response.json(); if(id!==epoch)return;
    const msg=r.accepted?(r.reason==='replayed'?'Квитанция уже есть':verdict[r.verdict]||'Подтверждено')+
        ' · запись №'+r.event_refs[0]+' · '+r.cost_minutes+' мин · '+(r.amount_minor/100).toFixed(2)+' ₴':
        'Отказ. '+(errors[r.reason]||'Состояние не изменено.');
    await load(msg);
  }catch(e){
    if(id===epoch)hide('Подтверждение не получено. Обнови страницу и сверь квитанции перед повтором.');
  }finally{sending=false;el('page').inert=false;el('refresh').disabled=false}
};
function board(p,full){
  const me=p.me;
  const initial=full?me.board:p.trial.board;
  const minutes=full?30:10,can=full?me?.can_play:me?.can_trial;
  const history=full?me?.last_play:me?.last_trial;
  put('platform',full?'Steam · полная версия':'itch.io · пробная версия');
  put('heading','Огни отлива · '+minutes+' мин');
  const lamps=box('lamps'), controls=box('controls');
  let moves=[], lights=initial.slice();
  const btns=lights.map((_,i)=>{
    const b=button(lamps,'',()=>{
      if(moves.length===9)return;
      moves.push(i);for(let k=i;k<Math.min(i+2,3);k++)lights[k]=(lights[k]+1)%4;
      draw();
    });
    b.className='lamp';return b;
  });
  button(controls,'Сбросить',()=>{moves=[];lights=initial.slice();draw()});
  const play=button(controls,full?'Сыграть':'Испытать',()=>ask({kind:full?'play':'trial',moves},
    'Партия займёт '+minutes+' минут и личный слот дня. Стоимость 0 ₴. Даже если переключатель заест, время будет потрачено.'),true);
  if(me?.owns)button(controls,full?'К пробной':'К полной',()=>board(p,!full));
  function draw(){
    btns.forEach((b,i)=>{
      b.textContent=lights[i];b.classList.toggle('lit',lights[i]===0);
      b.setAttribute('aria-label','Огонь '+(i+1)+', значение '+lights[i]);
      b.disabled=!can||moves.length>=9;
    });
    put('steps','План · '+moves.length+'/9: '+(moves.map(i=>i+1).join(' → ')||'выбери огонь'));
    play.disabled=!can||!moves.length;
  }
  put('slot',(can?'План не тратит время до подтверждения.':me?'Сейчас партия недоступна.':'Только просмотр.')+
   (history?' Последняя: '+verdict[history.verdict]+' · версия '+history.version+' · запись №'+history.seq+'.':''));
  draw();
}
function render(s){
  const p=s.page,me=p.me,owner=s.actor===p.author,price=(p.store.price_minor/100).toFixed(2)+' ₴';
  put('title',p.title);put('context','Автор №'+p.author+' · работа №'+p.work+' · версия '+p.version+
      ' · минута мира '+s.now_minute+(p.repair_seq?' · исправление №'+p.repair_seq:''));
  put('cost',price);
  const nums=box('numbers');
  for(const [count,label] of [[p.store.buyers,'купили'],[p.store.active_7d,'играли за 7 дн.'],[p.trial.active_7d,'проба за 7 дн.']]){
    const cell=document.createElement('div'),n=document.createElement('strong'),l=document.createElement('small');
    n.textContent=count;l.textContent=label;cell.append(n,l);nums.append(cell);
  }
  const shop=box('shop');
  if(me&&!owner&&!me.owns){
    button(shop,'Купить за '+price,()=>ask({kind:'buy',quoted_minor:p.store.price_minor},'Одна лицензия за '+price+'. Вся сумма перейдёт автору. Партия не начнётся.'),true);
    button(shop,me.wished?'Убрать из желаемого':'В желаемое',()=>ask({kind:'wish',enabled:!me.wished},'Изменить личный список без оплаты.'));
  }
  put('ownership',owner?'Ваша публикация':me?.owns?'Лицензия куплена. Игра учитывается отдельно.':me?.wished?'В списке желаемого.':'Один покупатель может играть много раз.');
  board(p,!!me?.owns);
  const rating=x=>x.count?x.positive+' из '+x.count+' рекомендуют':'нет оценок';
  put('ratings','В этом выпуске: '+rating(p.current_reviews)+'.');
  put('review','По последнему отзыву каждого: '+rating(p.reviews)+'. '+
       (me?.review?'Твоя оценка: '+(me.review.recommend?'да':'нет')+' · версия '+me.review.version+'. ':
         '')+(me&&!owner&&!me.can_review?'Оцени после завершения партии новой версии.':''));
  const votes=box('votes');
  if(me?.can_review)for(const r of [true,false])button(votes,r?'Рекомендую':'Не рекомендую',
        ()=>ask({kind:'review',recommend:r},'Обновить публичную оценку без показа имени. Бесплатно.'));
  const messages=box('messages'),forum=box('forum');put('count',String(p.community_total));
  if(!p.community.length)messages.textContent='Обсуждений ещё нет.';
  for(const m of p.community){
    const row=document.createElement('p');row.className='note';row.textContent=topics[m.message]+' · №'+m.seq+
      (m.parent?' в ответ №'+m.parent:'')+' · версия '+m.version;messages.append(row);
  }
  const discuss=(label,message,parent=null)=>button(forum,label,()=>ask({kind:'discuss',message,parent},
    'Добавить в открытый клуб: «'+topics[message]+'». Бесплатно.'));
  if(me?.can_review){
    if(me.last_play.verdict==='jammed')discuss('Сообщить о сбое','jam');
    discuss('Поделиться советом','hint');discuss('Поблагодарить','thanks');
  }
  if(owner&&me?.repair_report){
    discuss('Ответить','investigating',me.repair_report);
    button(forum,'Выпустить патч',()=>ask({kind:'repair',report:me.repair_report},
      'Починить переключатель по сообщению №'+me.repair_report+'. Старые оценки не изменятся.'),true);
  }
  el('page').hidden=false;
}
window.addEventListener('pagehide',()=>{++epoch;hide('Страница закрыта')});
window.addEventListener('pageshow',ev=>{if(ev.persisted)load()});
load();
