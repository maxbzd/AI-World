'use strict';
const $=id=>document.getElementById(id),world=new URLSearchParams(location.search).get('world'),key='calendar120:actor:'+world;
let view,actor=Number(sessionStorage.getItem(key))||0,generation=0,pending=new Map(),saving=false;
const epoch=Date.UTC(2019,0,1),date=n=>new Date(epoch+n*60000).toISOString().slice(0,16);
const stamp=s=>s?Math.round((Date.parse(s+'Z')-epoch)/60000):NaN;
const labels={invited:'Приглашение без ответа',accepted:'Принято',declined:'Отказ',alternative:'Предложено другое время'};
function el(tag,text){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n}
function button(box,label,fn){const b=el('button',label);b.type='button';b.onclick=fn;box.append(b);return b}
function field(box,name,input){const l=el('label',name);l.append(input);box.append(l);return input}
function personSelect(box,people,name){const s=field(box,name,el('select'));for(const p of people){const o=el('option',p.name+' · №'+p.id);o.value=p.id;s.append(o)}return s}
async function api(x){const r=await fetch('/app/api/worlds/'+encodeURIComponent(world)+'/calendar120',{method:'POST',headers:{'Content-Type':'application/json','X-AIWorld':'1'},body:JSON.stringify(x)});let j;try{j=await r.json()}catch{throw Error('Сервер не вернул представление календаря')}if(!r.ok)throw Error(j.error||('HTTP '+r.status));return j}
function clear(){view=null;$('private').hidden=true;$('new').reset();$('rooms').replaceChildren();$('now').textContent='';$('switch').disabled=true}
async function reload(msg=''){const token=++generation;clear();try{
 let v=await api({type:'view',actor});if(token!==generation)return;
 if(!v.people.some(p=>p.id===actor)&&v.people.length){actor=v.people[0].id;v=await api({type:'view',actor});if(token!==generation)return}
 view=v;$('actor').replaceChildren();for(const p of v.people){const o=el('option',p.name+' · №'+p.id);o.value=p.id;$('actor').append(o)}$('actor').value=String(actor);
 $('now').textContent='Часы мира: '+date(v.now).replace('T',' ')+' · Местные: '+date(v.now+v.zone).replace('T',' ');
 $('switch').disabled=false;$('switch').textContent=v.enabled?'Выключить календарь мира':'Включить календарь мира';$('private').hidden=!v.enabled||!v.people.length;
 $('status').textContent=msg|| (v.enabled?'Данные актуальны.':'Календарь выключен.');if(!v.enabled)return;
 $('zone').value=v.zone;$('auto').textContent=v.auto?'Выключить самостоятельные ответы':'Разрешить жителю отвечать самостоятельно';$('start').value=date(v.now+v.zone+60);
 const rooms=$('rooms');rooms.replaceChildren();if(!v.rooms.length)rooms.append(el('p','Нет доступных встреч.'));for(const m of v.rooms)renderRoom(m,rooms);
}catch(e){if(token===generation)$('status').textContent=e.message}}
async function act(op,as=actor){if(!view||saving)return;saving=true;const sig=JSON.stringify([view.world_id,as,op]);let req=pending.get(sig);
 if(!req){req={type:'act',actor:as,world_id:view.world_id,expected_revision:view.revision,expected_now:view.now,request_id:crypto.randomUUID(),op};pending.set(sig,req)}
 try{const res=await api(req);pending.delete(sig);await reload(res.changed===false?'Без изменений.':'Действие сохранено.')}
 catch(e){if(e.message.includes('перечитайте')||e.message.includes('Другой мир'))pending.delete(sig);await reload(e.message)}finally{saving=false}}
function renderRoom(m,box){const host=m.host===actor,node=el('article');node.className='room';box.append(node);
 node.append(el('h3',m.agenda),el('p',(m.service==='zoom'?'Zoom':'Google Meet')+' · '+date(m.local_start).replace('T',' ')+' · '+m.duration+' мин · версия '+m.version));
 const badge=el('p',(m.finished?'Завершена · ':'')+labels[m.answer]+(m.waiting?' · ожидание':'')+' · участие: '+m.attended_minutes+' мин');badge.className='badge';node.append(badge);
 if(m.work_conflict)node.append(el('p','Пересекается с рабочей сменой. Можно предложить другое время.'));
 const send=(kind,extra={})=>act({kind,room:m.id,...extra});
 if(!m.finished){if(!host){button(node,'Принять',()=>send('reply',{answer:'accepted',local_alternative:null}));button(node,'Отказаться',()=>send('reply',{answer:'declined',local_alternative:null}));
 const alt=field(node,'Альтернатива по местным часам',el('input'));alt.type='datetime-local';alt.value=date(m.local_start+m.duration+60);button(node,'Предложить перенос',()=>{if(alt.value)send('reply',{answer:'alternative',local_alternative:stamp(alt.value)})});}
 if(m.answer==='accepted'&&m.arrival===null){const d=field(node,'Опоздание, мин',el('input'));d.type='number';d.min=0;d.max=m.duration-1;d.value=0;button(node,'Выбрать явку',()=>send('attend',{delay:Number(d.value)}));}
 if(m.arrival!==null)node.append(el('p','Явка выбрана на '+date(m.arrival+view.zone).replace('T',' ')+'. Это ещё не подтверждение участия.'));
 if(host){const people=view.people.filter(p=>p.id!==actor);const sel=personSelect(node,people,'Житель для приглашения');if(people.length)button(node,'Пригласить',()=>send('invite',{person:Number(sel.value)}));}}
 if(host){const list=el('details'),sum=el('summary','Ответы и доступ участников');list.append(sum);node.append(list);
 for(const p of m.participants.filter(p=>p.id!==actor)){const row=el('div');list.append(row);row.append(el('span','№'+p.id+' · '+labels[p.answer]+' · '+p.minutes+' мин'+(p.withdrawn?' · доступ отозван':'')));
 if(p.withdrawn)continue;if(!m.finished&&p.proposal!==null)button(row,'Перенести на '+date(p.proposal+view.zone).replace('T',' '),()=>send('reschedule',{proposer:p.id}));
 if(!m.finished&&m.service==='zoom'&&!p.admitted)button(row,'Допустить в Zoom',()=>send('admit',{person:p.id}));
 if(m.recording&&p.minutes>0)button(row,p.recording?'Закрыть запись':'Открыть запись',()=>send('recording',{person:p.id,on:!p.recording}));button(row,'Отозвать доступ',()=>send('revoke',{person:p.id}));}
 if(m.finished&&m.attended_minutes>0){const notes=field(node,'Текст протокола',el('textarea'));notes.maxLength=2000;notes.value=m.recording?.minutes||'';button(node,'Сохранить протокол',()=>send('minutes',{text:notes.value}));}}
 if(m.recording){const n=el('p','Закрытая запись · протокол: '+m.recording.minutes);n.className='private-note';node.append(n)}
 if(!host||!m.finished)button(node,host?'Прекратить встречу':'Прекратить участие',()=>send('leave'));
}
$('actor').onchange=()=>{actor=Number($('actor').value);sessionStorage.setItem(key,String(actor));reload()};
$('refresh').onclick=()=>reload();$('switch').onclick=()=>{if(view&&(!view.enabled||confirm('Завершить все текущие встречи и выключить календарь?')))act({kind:'switch',on:!view.enabled},0)};
$('setzone').onclick=()=>act({kind:'zone',offset:Number($('zone').value)});$('auto').onclick=()=>act({kind:'auto',on:!view.auto});
$('new').onsubmit=e=>{e.preventDefault();act({kind:'create',service:$('service').value,agenda:$('agenda').value,local_start:stamp($('start').value),duration:Number($('duration').value)})};reload();
