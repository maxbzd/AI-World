'use strict';
const E=id=>document.getElementById(id), id=new URL(location.href).searchParams.get('id');
let generation=0, state=null, pending=null, busy=false;
const rpc=async what=>{const r=await fetch('/app/api/worlds/'+encodeURIComponent(id)+'/connections161',{method:'POST',headers:{'Content-Type':'application/json','X-AIWorld':'1'},body:JSON.stringify(what)});const data=await r.json();if(!r.ok)throw Error(data.error||r.status);return data};
const el=(tag,label)=>{const e=document.createElement(tag);e.textContent=label;return e};
function button(parent,txt,kind,other={}){const b=el('button',txt);b.onclick=()=>action({kind,...other});parent.append(b)}
function note(s){E('msg').textContent=s}
async function read(text=''){const gen=++generation;state=null;E('desk').hidden=true;E('switch').disabled=true;E('retry').hidden=E('refresh').hidden=true;E('retry').textContent='Повторить';note('Загрузка…');
 try{const h=await rpc({kind:'status'});if(gen!==generation)return;const a=E('actor'),old=a.value;a.replaceChildren(...h.actors.map(x=>{const o=el('option',x.name);o.value=x.id;return o}));if([...a.options].some(o=>o.value===old))a.value=old;
 let v=a.value?await rpc({kind:'view',actor:+a.value,service:E('service').value}):h;if(gen!==generation)return;state=v;E('switch').disabled=false;E('switch').textContent=v.on?'Выключить и отозвать все согласия':'Включить эксперимент';E('rule').textContent=E('service').value==='bumble'?'Bumble: первым пригласить может получатель завершающего сигнала интереса.':'Tinder: после взаимного интереса предложить встречу может любой.';note(v.warning||text||(!v.on?'Знакомства выключены.':a.value?'Запись только по вашему выбору.':'Нет подходящих жителей.'));if(!v.on||!a.value)return;
 E('desk').hidden=false;const profile=E('profile');profile.replaceChildren();
 if(v.view.profile){profile.append(el('p',v.view.profile.mode==='dating'?'Открыт для знакомства':'Только дружба'));button(profile,'Покинуть площадку','leave')}
 else{for(const [mode,label] of [['friends','Искать друзей'],['dating','Открыться знакомствам']]){button(profile,label,'join',{mode,autonomous:false});button(profile,label+' · решения самого жителя','join',{mode,autonomous:true})}}
 const cards=E('cards');cards.replaceChildren();if(!v.view.cards.length)cards.append(el('p','Нет доступных карточек. Никому не отправлено приглашение.'));
 for(const c of v.view.cards){const d=el('article','');d.className='card';d.append(el('h3',c.name));const q=c.connection,o={peer:c.id};
 d.append(el('p',q.mutual?'Взаимный интерес':q.interested?'Интерес отмечен лично':'Новая карточка'));
 if(q.last)d.append(el('small',q.last==='met'?'Предыдущая встреча состоялась':'Предыдущая встреча сорвалась'));
 if(!q.interested)button(d,'Отметить интерес','interest',o);if(q.can_invite)button(d,'Пригласить','invite',o);if(q.asked===false)button(d,'Принять приглашение и пойти','attend',o);button(d,'Не продолжать','decline',o);button(d,'Заблокировать везде','block',o);cards.append(d)}
 }catch(e){if(gen===generation){note(e.message);E('retry').hidden=false}}}
async function action(act,again=false){if(busy||(!again&&!state))return;const req=again?pending:{scope:state.scope,head:state.head,rev:state.rev,minute:state.minute,id:crypto.randomUUID(),actor:act.kind==='switch'?0:+E('actor').value,service:E('service').value,act};if(!req)return;pending=req;busy=true;const gen=++generation;E('desk').hidden=true;E('switch').disabled=true;E('actor').disabled=E('service').disabled=true;E('retry').hidden=true;note('Сохраняем выбор…');
 try{const r=await rpc({kind:'apply',request:req});pending=null;await read(r.replayed?'Выбор уже был сохранён.':r.meeting?(r.meeting.attended?'Встреча состоялась.':'Встреча сорвалась.')+' Потрачено минут: '+r.meeting.minutes:'Выбор сохранён.')}
 catch(e){if(gen===generation){state=null;note(e.message);E('retry').hidden=E('refresh').hidden=false;E('retry').textContent='Повторить тот же запрос';}}
 finally{busy=false;E('actor').disabled=E('service').disabled=false}}
E('refresh').onclick=()=>{pending=null;read()};E('retry').onclick=()=>pending?action(null,true):read();E('switch').onclick=()=>action({kind:'switch',on:!state.on});
for(const key of ['actor','service'])E(key).onchange=()=>{pending=null;read()};
read();
