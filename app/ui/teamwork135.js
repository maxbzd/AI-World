const q = new URLSearchParams(location.search), world=q.get('world');
const $=s=>document.querySelector(s), body=$('#body'), status=$('#status'), actor=$('#actor'), toggle=$('#toggle'), retry=$('#retry');
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e;};
const txt=(parent,tag,s)=>parent.appendChild(node(tag,s));
const opts=(values)=>values.map(([v,l])=>{const o=node('option',l);o.value=v;return o});
let state=null,generation=0,busy=false,pending=null,conflict=null;
async function api(r){let res=await fetch('/app/api/worlds/'+encodeURIComponent(world)+'/teamwork',{method:'POST',headers:{'content-type':'application/json','X-AIWorld':'1'},body:JSON.stringify(r),cache:'no-store'});let j=await res.json();if(!res.ok){const e=Error(j.error||'Запрос отклонён');e.known=true;throw e}return j}
const fail=e=>status.textContent=e.message||String(e);
function markBusy(v){busy=v;actor.disabled=v||Boolean(pending);toggle.disabled=v;$('#refresh').disabled=v||Boolean(pending);body.inert=v;}
async function load(note=''){
 const n=++generation,id=Number(actor.value);state=null;body.replaceChildren();retry.hidden=true;toggle.hidden=true;status.textContent='Загрузка…';
 try{
 if(q.has('link')){$('#tools').hidden=true;const v=await api({method:'link',scope:q.get('scope'),id:Number(q.get('link'))});if(n!==generation)return;const a=node('article');txt(a,'h2',v.title);txt(a,'small','Открытая редакция №'+v.version);txt(a,'pre',v.text);body.append(a);status.textContent='Только опубликованная редакция';return}
 const v=await api({method:'view',actor:id});if(n!==generation)return;state=v;actor.replaceChildren(...opts([[0,'Владелец игры'],...v.residents.map(r=>[r.id,r.name+' · №'+r.id])]));actor.value=String(id);toggle.hidden=id!==0;toggle.textContent=v.enabled?'Выключить эксперимент':'Включить эксперимент';status.textContent=note||('Минута '+v.minute+' · редакция области '+v.rev);render();
 }catch(e){if(n===generation)fail(e)}
}
async function post(bodyReq){markBusy(true);retry.hidden=true;try{const r=await api(bodyReq);pending=null;if(bodyReq.op.type==="edit")conflict=null;await load((r.replayed?'Повтор: запись уже существовала':'Сохранено')+' · №'+r.seq)}catch(e){if(e.known){pending=null;if(bodyReq.op.type==="edit"&&/изменилось|Конфликт версий/.test(e.message)){conflict=bodyReq;await load(e.message+" · Если доступ сохранён, ваш черновик остался в редакторе.")}else{await load(e.message)}}else{pending=bodyReq;state=null;body.replaceChildren();status.textContent='Ответ не получен. Проверьте результат тем же запросом.';retry.hidden=false}}finally{markBusy(false)}}
function act(op){if(!state||busy||pending)return;const req={method:'act',scope:state.scope,actor:Number(actor.value),key:crypto.randomUUID(),world_rev:state.world_rev,rev:state.rev,op};post(req)}
actor.onchange=()=>{pending=null;conflict=null;load()};$('#refresh').onclick=()=>{pending=null;load()};toggle.onclick=()=>act({type:state.enabled?'disable':'enable'});retry.onclick=()=>pending&&post(pending);
function btn(p,label,command){let b=node('button',label);b.type='button';b.onclick=command;p.append(b);return b}
function form(p,label,fields,command){const f=node('form');const refs={};for(const [name,caption,kind,options] of fields){const l=node('label',caption);const e=node(kind==='area'?'textarea':kind==='select'?'select':'input');if(kind==='select')e.append(...opts(options));else{e.required=kind!=='optional';if(kind==='num'){e.type='number';e.min='1';}if(kind==='area')l.className='wide';}refs[name]=e;l.append(e);f.append(l)}const b=node('button',label);b.type='submit';f.append(b);f.onsubmit=e=>{e.preventDefault();command(Object.fromEntries(Object.entries(refs).map(([k,v])=>[k,v.value])))};p.append(f)}
function group(p,title,open=false){const el=node('details');el.open=open;el.append(node('summary',title));p.append(el);return el}
function render(){const v=state,who=Number(actor.value);if(!v.enabled){txt(body,'p','Эксперимент выключен. Старые игры не меняются при просмотре.');return}if(!who){txt(body,'p','Выберите жителя, чтобы увидеть разрешённые ему рабочие области.');return}
 const people=v.residents.map(r=>[r.id,r.name+' №'+r.id]);const make=node('div',null,'panel');txt(make,'h2','Новая область');form(make,'Создать',[['title','Название','text'],['firm','Фирма № (необязательно)','optional'],['project','Действующий проект № (необязательно)','optional']],x=>act({type:'create',title:x.title,firm:x.firm?Number(x.firm):null,project:x.project?Number(x.project):null}));body.append(make);
 for(const inv of v.invitations){const p=node('article');txt(p,'h2','Приглашение: '+inv.title);btn(p,'Вступить',()=>act({type:'respond',space:inv.id,accept:true}));btn(p,'Отказаться',()=>act({type:'respond',space:inv.id,accept:false}));body.append(p)}
 if(!v.spaces.length)txt(body,'p','У этого жителя пока нет доступных рабочих областей.');
 for(const s of v.spaces){const p=node('article');body.append(p);txt(p,'h2',s.title);txt(p,'small','№'+s.id+' · участники '+s.members.join(', ')+' · руководитель №'+s.owner);
 const send=(type,extra={})=>act({type,space:s.id,...extra});let a=group(p,'Участники и роли');
 if(who===s.owner){form(a,'Пригласить',[['who','Житель','select',people]],x=>send('invite',{who:Number(x.who)}));const other=[...new Set([...s.members,...s.invites])].filter(x=>x!==who);if(other.length)form(a,'Отозвать доступ',[['id','Участник / приглашённый','select',other.map(x=>[x,'№'+x])]],x=>send('remove',{who:Number(x.id)}))}
 btn(a,'Выйти из проекта',()=>send('leave'));
 const ne=group(p,'Новый документ',!Object.keys(s.docs).length);form(ne,'Сохранить документ',[['title','Название','text'],['text','Текст первой редакции','area']],x=>send('document',x));
 for(const [ds,d] of Object.entries(s.docs)){const doc=Number(ds),cur=d.versions.at(-1),w=group(p,d.title+' · редакция '+cur.id,true);txt(w,'pre',cur.text);txt(w,'small','Автор №'+cur.author+' · игровая минута '+cur.minute);
 const ed=group(w,'Редактировать');form(ed,'Сохранить новую редакцию',[['text','Новый текст','area']],x=>send('edit',{doc,base:cur.id,...x}));const mine=conflict && conflict.scope===v.scope && conflict.actor===who && conflict.op.space===s.id && conflict.op.doc===doc;
 ed.querySelector('textarea').value=mine?conflict.op.text:cur.text;
 if(mine){ed.open=true;txt(ed,'p','Выше показан текущий текст. В поле редактора ваш несохранённый черновик. Сверьте изменения перед сохранением.');}
 const vers=d.versions.map(x=>[x.id,'№'+x.id+' · автор '+x.author]);let hist=group(w,'История и обсуждение');for(const x of d.versions)txt(hist,'p','№'+x.id+' · '+x.author+': '+x.text);for(const c of d.comments)txt(hist,'p','#'+c.id+' → редакция '+c.version+' · '+c.author+': '+c.text);form(hist,'Добавить комментарий',[['version','Редакция','select',vers],['text','О документе','text']],x=>send('comment',{doc,version:Number(x.version),text:x.text}));
 if(who===s.owner)form(hist,'Опубликовать точную редакцию',[['version','Редакция','select',vers]],x=>send('share',{doc,version:Number(x.version)}));
 const m=group(w,'Предложить решение');form(m,'Предложить',[['text','Решение или задача','text'],['assignee','Исполнитель','select',s.members.map(x=>[x,'№'+x])]],x=>send('propose',{doc,version:cur.id,text:x.text,assignee:Number(x.assignee)}))}
 for(const [ls,l] of Object.entries(s.links)){if(!l.open)continue;const row=node('p'),url=new URL(location.href);url.searchParams.set('scope',v.scope);url.searchParams.set('link',ls);let link=node('a','Открытая ссылка на редакцию №'+l.version);link.href=url;row.append(link);if(who===s.owner)btn(row,'Отозвать ссылку',()=>send('unshare',{link:Number(ls)}));p.append(row)}
 for(const [ms,m] of Object.entries(s.motions)){const motion=Number(ms),el=group(p,'Решение №'+ms+': '+m.text,true);txt(el,'p','Редакция '+m.version+' · исполнитель №'+m.assignee+' · '+(m.decision===null?'обсуждается':m.decision?'принято':'не принято')+' · '+m.task);
 if(m.decision===null){btn(el,'Согласен',()=>send('vote',{motion,agree:true}));btn(el,'Не согласен',()=>send('vote',{motion,agree:false}));if(who===s.owner)btn(el,'Зафиксировать решение',()=>send('decide',{motion}))}
 if(m.assignee===who){for(const [old,step,label] of [['offered','accept','Взять задачу'],['offered','decline','Отклонить задачу'],['accepted','finish','Отметить выполненной']])if(m.task===old)btn(el,label,()=>send('task',{motion,action:step}))}}
 const audit=group(p,'Журнал вкладов');for(const x of s.audit)txt(audit,'p',(x.source==='native'?'Мир #':'Область #')+x.seq+' · №'+x.actor+' · '+x.kind+' · минута '+x.minute);
 if(s.native_entries?.length){const path=group(p,'Реальные вклады исходного проекта');for(const e of s.native_entries)txt(path,'p',e.date+' · №'+e.author+' · '+e.minutes+' мин: '+e.text)}
 }}
load();
