'use strict';
const $=id=>document.getElementById(id),world=new URLSearchParams(location.search).get('world'),path='/app/api/worlds/'+encodeURIComponent(world||'')+'/mail116';
let stamp=null,view=null,epoch=0,locked=false,pending=null,slot=null,timer=0,choices=null,before=null;
const label=a=>a.kind==='person'?'p'+a.id+'@gmail.sim':a.dept+'-'+a.company+'@outlook.sim';
function elt(tag,value,parent){const e=document.createElement(tag);if(value!==null)e.textContent=value;if(parent)parent.append(e);return e}
function btn(parent,title,run){const e=elt('button',title,parent);e.type='button';e.onclick=run;return e}
function opts(node,values){node.replaceChildren();for(const [v,label] of values){const o=elt('option',label,node);o.value=v}}
function say(msg){$('status').textContent=msg}
async function post(input){let r=await fetch(path,{method:'POST',headers:{'content-type':'application/json','X-AIWorld':'116'},body:JSON.stringify(input),cache:'no-store'});let j=await r.json();if(!r.ok)throw Object.assign(new Error(j.error||'Ошибка сервера'),{rejected:true});return j}
function clearPrivate(){view=null;$('firstPage').hidden=$('older').hidden=true;for(const id of ['rows','counts','drafts','docs','roles','to','from','attachment'])$(id).replaceChildren();$('auto').disabled=true}
function clearEditor(){slot=null;for(const id of ['subject','body','docname','doctext'])$(id).value='';$('invite').checked=false}
function resetActor(){before=null;choices=null;clearTimeout(timer);pending=null;$('retry').hidden=true;clearEditor();clearPrivate();void refresh()}
function pick(id){return JSON.parse($(id).value)}
function letter(){return {from:pick('from'),to:pick('to'),subject:$('subject').value.trim(),text:$('body').value.trim(),invitation:$('invite').checked,attachments:$('attachment').value?[Number($('attachment').value)]:[]}}
function render(v){
 const addr=x=>JSON.stringify(x);const people=new Map(v.directory.map(x=>[addr(x.address),x.label]));const fmt=x=>label(x)+' · '+(people.get(addr(x))||'');
 opts($('from'),v.boxes.map(x=>[addr(x),fmt(x)]));opts($('to'),v.directory.map(x=>[addr(x.address),fmt(x.address)]));opts($('attachment'),[['','Нет'],...v.documents.map(d=>[String(d.id),d.name])]);
 if(choices)for(const [id,val] of choices)if([...$(id).options].some(o=>o.value===val))$(id).value=val;choices=null;
 $('older').hidden=!v.next_before;$('firstPage').hidden=!before;
 $('counts').textContent='Подходит: '+v.matching+' · Непрочитанных: '+v.unread+(v.matching>v.messages.length?' · На странице '+v.messages.length:'');const list=$('rows');list.replaceChildren();if(!v.messages.length)elt('p','Здесь пока нет писем.',list);
 for(const m of v.messages){const c=elt('article',null,list);c.className='card';elt('strong',m.subject,c);elt('small',' · №'+m.id+' / тема №'+m.thread+(m.unread?' · новое':''),c);elt('p',fmt(m.from)+' → '+fmt(m.to),c);elt('p',m.text,c);
 if(m.forward)elt('p',m.forward.state==='open'?'Исходное письмо: '+m.forward.subject+' · '+m.forward.text:'Пересланная ссылка закрыта.',c);
 for(const d of m.attachments)elt('p',d.state==='open'?'Вложение: '+d.name+' · '+d.text:'Вложение закрыто.',c);
 if(m.received){if(m.unread)btn(c,'Прочитано',()=>act({kind:'read',message:m.id}));btn(c,'Отложить на сутки',()=>act({kind:'later',message:m.id,until:v.stamp.now+1440}));
 const senders=v.boxes.filter(b=>addr(b)===addr(m.to)||(b.kind==='desk'&&m.to.kind==='desk'&&b.company===m.to.company));const sender=elt('select',null,c);sender.setAttribute('aria-label','Адрес для ответа');opts(sender,senders.map(b=>[addr(b),fmt(b)]));sender.value=addr(m.to);
 btn(c,'Ответить',()=>{const text=prompt('Текст ответа');if(text)void act({kind:'reply',source:m.id,from:JSON.parse(sender.value),text})});
 if(m.invitation&&m.answer===null){btn(c,'Принять',()=>act({kind:'respond',message:m.id,accept:true}));btn(c,'Отказаться',()=>act({kind:'respond',message:m.id,accept:false}))}}
 if(m.invitation&&m.answer!==null)elt('small',m.answer?'Ответ: принято':'Ответ: отказ',c);
 btn(c,'Переслать выбранному адресату',()=>{const text=prompt('Комментарий к ссылке на письмо');if(text)void act({kind:'forward',source:m.id,from:pick('from'),to:pick('to'),text})});}
 const drafts=$('drafts');drafts.replaceChildren();for(const d of v.drafts){const box=elt('div',null,drafts);box.className='card';elt('p',d.subject,box);
 btn(box,'Редактировать',()=>{slot=d.slot;$('subject').value=d.subject;$('body').value=d.text;$('from').value=addr(d.from);$('to').value=addr(d.to);$('invite').checked=d.invitation;$('attachment').value=String(d.attachments.find(x=>x.state==='open')?.id||'');$('subject').focus()});
 btn(box,'Отправить черновик',()=>act({kind:'send_draft',slot:d.slot}));btn(box,'Удалить черновик',()=>act({kind:'discard',slot:d.slot}));}
 const docs=$('docs');docs.replaceChildren();for(const d of v.documents){const c=elt('div',null,docs);c.className='card';elt('p',d.name+' · предоставлено: '+d.grants.map(label).join(', '),c);for(const [allow,txt] of [[true,'Дать выбранному адресату'],[false,'Отозвать у адресата']])btn(c,txt,()=>act({kind:'share',document:d.id,with:pick('to'),allow}));}
 const roles=$('roles');roles.replaceChildren();if(!v.offices.length)elt('p','Назначает только владелец действующей фирмы.',roles);
 for(const o of v.offices){const c=elt('div',null,roles);c.className='card';elt('p','Фирма №'+o.company,c);const person=elt('select',null,c);person.setAttribute('aria-label','Сотрудник');opts(person,o.employees.map(n=>[n,'Сотрудник №'+n]));const dept=elt('select',null,c);dept.setAttribute('aria-label','Отдел');opts(dept,[['office','Приёмная'],['people','Кадры'],['orders','Заявки']]);for(const [allow,txt] of [[true,'Назначить'],[false,'Снять роль']])btn(c,txt,()=>{if(person.value)void act({kind:'delegate',company:o.company,dept:dept.value,person:+person.value,allow})});}
 $('auto').disabled=false;$('auto').textContent=v.auto?'Отключить самостоятельные ответы':'Разрешить жителю самостоятельно разбирать почту';$('auto').onclick=()=>act({kind:'auto',on:!v.auto});
}
async function refresh(msg){const gen=++epoch,actor=Number($('actor').value)||null;if(view)choices=['from','to','attachment'].map(id=>[id,$(id).value]);clearPrivate();try{const s=await post({type:'status'});if(gen!==epoch)return;stamp=s;opts($('actor'),s.people.map(p=>[String(p.id),'№'+p.id+' · '+p.name]));if(actor&&s.people.some(p=>p.id===actor))$('actor').value=String(actor);else if(actor){choices=null;clearEditor();pending=null;$('retry').hidden=true}
 $('power').textContent=s.enabled?'Отключить опыт':'Включить опыт';$('station').hidden=!s.enabled;
 if(s.enabled&&$('actor').value){const v=await post({type:'view',world_id:s.world_id,actor:+$('actor').value,filter:$('filter').value,query:$('query').value,before});if(gen!==epoch)return;if(slot&&!v.drafts.some(d=>d.slot===slot))clearEditor();view=v;stamp=v.stamp;render(v);}
 say(msg||(s.enabled?'Почта актуальна.':'Почта выключена. Обычный мир не изменён.'));}catch(e){if(gen===epoch){clearPrivate();say(e.message)}}}
async function submit(req){if(locked)return;locked=true;const gen=epoch;$('retry').hidden=true;say('Сохраняем…');try{const r=await post({type:'act',request:req});if(gen!==epoch)return;pending=null;clearEditor();await refresh((r.status==='replayed'?'Ранее сохранено':'Сохранено')+' · №'+r.event);}
 catch(e){if(gen!==epoch)return;pending=e.rejected?null:req;$('retry').hidden=!pending;await refresh(e.message+(pending?' · можно повторить тот же запрос':''));}finally{locked=false;if(gen!==epoch&&!document.hidden&&!view)void refresh()}}
function act(op){if(!view||locked)return;const req={world_id:stamp.world_id,actor:+$('actor').value,revision:stamp.revision,key:crypto.randomUUID(),op};pending=null;return submit(req)}
$('retry').onclick=()=>{if(pending&&pending.actor===+$('actor').value)void submit(pending)};$('power').onclick=async()=>{if(!stamp||locked)return;locked=true;++epoch;clearPrivate();clearEditor();pending=null;$('retry').hidden=true;try{await post({type:'switch',on:!stamp.enabled});await refresh()}catch(e){await refresh(e.message)}finally{locked=false}};
$('firstPage').onclick=()=>{before=null;void refresh()};$('older').onclick=()=>{if(view&&view.next_before){before=view.next_before;void refresh()}};
$('actor').onchange=resetActor;$('filter').onchange=()=>{before=null;void refresh()};$('refresh').onclick=()=>refresh();$('query').oninput=()=>{before=null;clearTimeout(timer);timer=setTimeout(()=>refresh(),220)};
$('compose').onsubmit=e=>{e.preventDefault();if(view)void act(slot?{kind:'send_edited_draft',slot,letter:letter()}:{kind:'send',letter:letter()})};$('draft').onclick=()=>{if(view&&$('compose').reportValidity())void act({kind:'draft',slot:slot||crypto.randomUUID(),letter:letter()})};
$('newdoc').onclick=()=>act({kind:'document',name:$('docname').value,text:$('doctext').value});document.addEventListener('visibilitychange',()=>{if(document.hidden){++epoch;clearPrivate()}else if(!locked)void refresh()});void refresh();
