'use strict';
const $ = id => document.getElementById(id);
const desk = document.querySelector('.desk');
const states = { scheduled:'В расписании', ready:'Ожидаем ведущего', live:'В эфире', missed:'Не состоялся', ended:'Завершён', cancelled:'Отменён' };
const reasons = {
  scheduled:'Запланировано. Ведущий должен начать эфир вручную.', cancelled:'Эфир отменён.', on_air:'Выход в эфир подтверждён.',
  ended:'Эфир завершён.', reserved:'Время занято. Просмотр засчитывается по мере хода мира.', left:'Просмотр остановлен.',
  switched:'Переход подтверждён. Используется остаток времени.', posted:'Опубликовано.', removed:'Сообщение убрано. Автор больше не может писать в этот чат.',
  clipped:'Клип сохранён.', withdrawn:'Доступ к записи и клипам закрыт.', duplicate:'Команда уже выполнена.',
  request_conflict:'Номер команды занят.', wrong_world:'Проверьте мир.', stale:'Мир изменился. Проверьте обновлённое состояние.',
  invalid:'Проверьте текст, длительность и оставшееся время.', no_access:'Нет доступа. Проверьте роль и подключение к эфиру.',
  shift:'В это время рабочая смена.', study:'В это время занятия.', asleep:'Вне времени бодрствования (07:00–23:00).',
  busy:'Это время уже занято.', offline:'Эфир недоступен.', no_recording:'Запись недоступна.',
  unseen:'Для ввода нужна минута участия, для клипа ещё и просмотр начала сцены.', slow_mode:'Подождите одну игровую минуту.', advanced:'Время мира изменилось.'
};
let snapshot, version=0, posting=false, before=null;
function el(tag, text, cls) {
  const n=document.createElement(tag);
  if(text!==undefined)n.textContent=text;
  if(cls)n.className=cls;
  return n;
}
function say(text,bad=false){$('status').textContent=text;$('status').classList.toggle('bad',bad)}
function at(m){return new Date(Date.UTC(2019,0,1,0,m)).toISOString().slice(0,16).replace('T',' ')}
function clock(m){return at(m).slice(-5)}
function person(id){return (snapshot.actors.find(a=>a.id===id)?.name||'Канал')+' · №'+id}
function link(text,hash){const n=el('a',text,'focus');n.href='#'+hash;return n}
function button(text,fn,cls){
  const b=el('button',text,cls); b.type='button';b.onclick=fn;return b;
}
function options(id,items){
  const select=$(id),old=select.value;
  select.replaceChildren(...items.map(([v,text])=>new Option(text,String(v))));
  if([...select.options].some(o=>o.value===old))select.value=old;
}
function draw(){
  const p=snapshot.program;
  $('clock').textContent=at(p.now_minute);
  const people=snapshot.actors.map(a=>[a.id,person(a.id)]);
  options('actor',people);
  options('moderator',[['','Только ведущий'],...people.filter(([id])=>id!==+$('actor').value)]);
  $('connection').textContent=snapshot.connection?'Канал №'+snapshot.connection[0]+' · занят до '+clock(snapshot.connection[1]):'Нет подключения к эфиру';
  $('role').hidden=false;
  $('role').textContent=people.length?'Режим Бога · действия за '+person(+$('actor').value):'Нет доступных участников';
  $('announce').hidden=!people.length;
  const guide=$('guide'), focus=Number(location.hash.slice(1));
  guide.replaceChildren();
  if(focus)guide.append(link('← К программе',''));
  if(!p.shows.length)guide.append(el('article','Пока нет эфиров. Назначьте первый в режиме Бога.'));
  if(focus&&!p.shows.some(s=>s.show===focus))guide.append(el('article','Эфир не найден на этой странице.'));
  for(const s of p.shows)if(!focus||s.show===focus)guide.append(card(s,!!focus));
  if(!focus&&p.shows.length===20)guide.append(button('Более ранние',()=>{before=p.shows.at(-1).show;refresh()}));
  if(!focus&&before)guide.append(button('К новым',()=>{before=null;refresh()}));
}
function card(s,detail){
  const n=el('article',undefined,s.phase), actor=+$('actor').value, host=s.host===actor;
  const send=(kind,options={})=>submit({kind,show:s.show,...options});
  n.dataset.show=s.show;
  n.append(el('p',states[s.phase].toUpperCase()+' · №'+s.show,'tag'),el('h2',s.title),
    el('div',person(s.host)),el('small',at(s.start)+' – '+at(s.end)+(s.moderator?' · Модератор: '+person(s.moderator):'')));
  if(s.opened!==null){
    const stats=el('div',undefined,'stats');
    for(const [title,value] of [['Сейчас',s.audience.online],['Пик',s.audience.peak],['Уникальные',s.audience.unique]]){
      const d=el('div',title);d.prepend(el('b',value));stats.append(d)
    }
    n.append(stats,el('small','Пик и уникальные после полной минуты · '+s.audience.live_minutes+' зрительских минут'));
  }
  if(!detail){n.append(link('Открыть канал →',s.show));return n}
  const joined=snapshot.connection?.[0]===s.show;
  const row=el('div',undefined,'row');n.append(row);
  if(host&&s.phase==='ready')row.append(button('Начать эфир',()=>send('start'),'accent'));
  if(host&&['ready','scheduled'].includes(s.phase))row.append(button('Отменить эфир',()=>send('cancel')));
  if(host&&s.phase==='live')row.append(button('Завершить эфир',()=>send('stop')));
  if(s.available){
    n.append(el('small','Запись · '+s.audience.replay_unique+' зрителей · '+s.audience.replay_minutes+' минут'));
    if(host)row.append(button('Закрыть запись и клипы',()=>send('withdraw')));
  } else if(s.phase==='ended')n.append(el('small','Запись недоступна'));
  if(!host&&(s.phase==='live'||s.available)){
    const live=s.phase==='live', max=s.end-(live?snapshot.program.now_minute:s.opened);
    const minutes=el('input');minutes.type='number';minutes.min=1;minutes.max=max;minutes.value=Math.min(10,max);minutes.required=true;
    minutes.setAttribute('aria-label','Минут просмотра');
    if(!joined)row.append(minutes,button(live?'Смотреть эфир':'Смотреть запись',()=>{
      if(minutes.reportValidity())send(live?'watch':'replay',{minutes:+minutes.value})
    },'accent'));
    if(joined)row.append(button('Выйти',()=>send('leave')));
    if(live&&joined)for(const dest of snapshot.program.shows.filter(x=>x.phase==='live'&&x.host!==actor&&x.host!==s.host))
      row.append(button('Перейти: '+dest.title,()=>send('transfer',{to:dest.show})));
  }
  if(s.scenes.length)n.append(el('h3','На сцене'));
  for(const scene of s.scenes){
    const d=el('div',clock(scene.minute)+' · '+scene.text,'line');
    if(s.phase==='live'&&s.record&&joined)d.append(' ',button('Клип №'+scene.seq,()=>send('clip',{scene:scene.seq})));
    n.append(d);
  }
  if(s.clips.length)n.append(el('h3','Клипы'));
  for(const clip of s.clips){
    const src=s.scenes.find(x=>x.seq===clip.scene);
    if(src)n.append(el('div','№'+clip.seq+' · '+person(clip.editor)+' · '+clock(src.minute)+' «'+src.text+'»','line'));
  }
  if(s.chat.length)n.append(el('h3','Чат'));
  for(const msg of s.chat){
    const d=el('div',clock(msg.minute)+' · '+person(msg.author)+': '+msg.text,'line');
    if(s.phase==='live'&&joined&&(host||s.moderator===actor)&&msg.author!==actor)
      d.append(' ',button('Убрать и запретить писать',()=>send('moderate',{message:msg.seq})));
    n.append(d);
  }
  if(s.phase==='live'&&joined){
    const form=el('form'), text=el('input'), label=el('label',host?'Сцена ведущего · после минуты эфира':'Чат · после минуты просмотра');
    text.id='message';label.htmlFor=text.id;text.required=true;text.maxLength=160;
    form.append(label,text,el('button','Отправить'));form.onsubmit=e=>{e.preventDefault();send('chat',{text:text.value})};n.append(form);
  }
  return n;
}
async function request(payload){
  const r=await fetch('/control',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  if(!r.ok)throw Error('http');
  return r.json();
}
async function refresh(receipt=null){
  if(posting)return;
  const stamp=++version;
  desk.hidden=true;$('role').hidden=true; say('Загрузка программы…');
  try{
    const data=await request({op:'view',before,actor:+$('actor').value||null});
    if(stamp!==version)return;
    if(snapshot&&data.epoch!==snapshot.epoch){before=null;location.hash='';$('announce').reset()}
    snapshot=data;draw();desk.hidden=false;
    let msg=receipt?(reasons[receipt.reason]||'Ответ не распознан.'):'Наблюдение · действия за жителей только в режиме Бога.';
    if(receipt?.event_refs?.length)msg+=' Событие №'+receipt.event_refs[0]+'.';
    say(msg,receipt&&!receipt.accepted);
  }catch{if(stamp===version)say('Не удалось прочитать мир. Обновите программу.',true)}
}
async function apply(body){
  if(posting||desk.hidden)return;
  posting=true;++version;desk.hidden=true;$('role').hidden=true;say('Ждём подтверждения…');
  let receipt;
  try{receipt=await request({...body,epoch:snapshot.epoch})}
  catch{say('Результат неизвестен. Сначала обновите программу, не повторяйте действие.',true)}
  finally{posting=false}
  if(receipt?.accepted && receipt.reason==='switched')history.pushState(null,'','#'+body.intent.command.to);
  if(receipt)await refresh(receipt);
}
function submit(command){
  const {program,scope}=snapshot;
  return apply({op:'submit',intent:{...scope,actor:+$('actor').value,request_id:crypto.randomUUID(),
    expected_revision:program.revision,expected_minute:program.now_minute,command}});
}
$('announce').onsubmit=e=>{
  e.preventDefault();
  submit({kind:'schedule',title:$('title').value,moderator:+$('moderator').value||null,
    start:snapshot.program.now_minute+ +$('delay').value,minutes:+$('duration').value,record:$('save').checked});
};
$('actor').onchange=()=>refresh();
$('tick').onsubmit=e=>{
  e.preventDefault();
  apply({op:'advance',world_id:snapshot.scope.world_id,revision:snapshot.program.revision,at:snapshot.program.now_minute,minutes:+$('step').value});
};
$('refresh').onclick=()=>refresh();
window.onhashchange=()=>refresh();
refresh();
