'use strict';
const el=id=>document.getElementById(id),world=new URLSearchParams(location.search).get('world'),endpoint='/app/api/worlds/'+encodeURIComponent(world||'')+'/vacancies';
let scope,rev,snapshot,epoch=0,writing=false,last,enabled=false;
const stage={applied:'Отклик',interviewed:'Собеседование',offered:'Оффер',signed:'Подписан',rejected:'Компания отказала',declined:'Житель отказался',withdrawn:'Вакансия отозвана',lapsed:'Другой договор'};
function msg(s,bad=false){el('msg').textContent=s;el('msg').classList.toggle('warn',bad)}
async function api(intent){const r=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json','X-AIWorld':'local'},body:JSON.stringify(intent),cache:'no-store'});const v=await r.json();if(!r.ok)throw new Error(v.error||String(r.status));return v}
function options(node,arr){node.replaceChildren(...arr.map(([v,s])=>new Option(s,String(v))))}
function row(parent,s){const d=document.createElement('div');d.className='row';const p=document.createElement('p');p.textContent=s;d.append(p);el(parent).append(d);return d}
function btn(d,s,op){const b=document.createElement('button');b.textContent=s;b.onclick=()=>submit(op);d.append(b)}
// Unsent employer fields belong to the current local actor/site. Keep the draft in this
// tab only: no localStorage, no API call, no view by a different character.
const postDrafts=new Map(),postFields=['title','duties','mode','wage'];
let postContext='';
function keepPostDraft(){
 if(!postContext||!snapshot||el('posting').disabled)return;
 postDrafts.set(postContext,Object.fromEntries(['firm',...postFields].map(k=>[k,el(k).value])));
}
function displayPostDraft(v){
 postContext=JSON.stringify([world,v.scope,v.actor,el('site').value]);
 const draft=v.companies.length?postDrafts.get(postContext):null;
 for(const k of postFields)el(k).value=draft?.[k]??(k==='mode'?'onsite':'');
 if(draft&&v.companies.some(c=>String(c.id)===draft.firm))el('firm').value=draft.firm;
}
for(const k of ['firm',...postFields]){el(k).addEventListener('input',keepPostDraft);el(k).addEventListener('change',keepPostDraft)}
function show(v){
 snapshot=v;rev=v.revision;const actor=v.actor;el('personal').textContent='Город: '+v.city+' · работодатель: '+(v.employer?'№'+v.employer:'нет игровой компании')+' · ставка '+v.wage_minor+' коп. · кошелёк '+v.wallet_minor+' коп.';
 el('cv').value=v.resume?.[0]||'';el('auto').checked=v.resume?.[1]||false;
 options(el('firm'),v.companies.map(b=>[b.id,b.name+' · '+b.city]));el('posting').disabled=!v.companies.length;displayPostDraft(v);
 el('companynote').textContent=v.companies.length?'Доступен штат собственных открытых компаний: '+v.companies.map(c=>c.name+' ('+Object.keys(c.staff).length+')').join(', '):'У этого жителя нет собственной открытой компании.';
 el('jobs').replaceChildren();if(!v.jobs.length)row('jobs','Подходящих вакансий пока нет.');
 for(const j of v.jobs){const t=j.terms,d=row('jobs','#'+j.id+' '+t.title+' · '+t.duties+' · '+t.city+' · '+(t.mode==='remote'?'удалённо':'очно')+' · '+t.wage_minor+' коп.'+(j.open?'':' · закрыта'));if(j.open){if(j.owner===actor)btn(d,'Отозвать вакансию',{type:'withdraw',vacancy:j.id});else if(!v.applications.some(a=>a.vacancy===j.id&&a.candidate===actor)&&v.employer!==t.company&&(t.mode==='remote'||t.city===v.city))btn(d,'Откликнуться',{type:'apply',vacancy:j.id})}}
 el('apps').replaceChildren();if(!v.applications.length)row('apps','У этого жителя здесь нет доступных откликов.');
 for(const a of v.applications){const d=row('apps','#'+a.id+' → вакансия #'+a.vacancy+' · кандидат №'+a.candidate+' · '+stage[a.stage]+' · '+(a.cv||'Резюме закрыто')+(a.interview_until!=null?' · собеседование до минуты '+a.interview_until:''));const candidate=a.candidate===actor;if(['applied','interviewed','offered'].includes(a.stage)){if(!candidate&&a.stage==='applied')btn(d,'Собеседование',{type:'interview',application:a.id});if(!candidate&&a.stage==='interviewed'&&v.now>=a.interview_until)btn(d,'Предложить договор',{type:'offer',application:a.id});if(candidate&&a.stage==='offered')btn(d,'Подписать договор',{type:'sign',application:a.id});btn(d,candidate?'Отказаться':'Отклонить',{type:candidate?'decline':'reject',application:a.id})}}
}
async function refresh(full=true,note=''){const tag=++epoch; snapshot=null;el('desk').hidden=true;msg('Загрузка…');
 try{if(full){const s=await api({type:'status'});if(tag!==epoch)return;enabled=s.enabled;scope=s.scope;rev=s.revision;const prev=el('actor').value;options(el('actor'),s.people.map(p=>[p.id,p.name+' · №'+p.id]));if(s.people.some(p=>String(p.id)===prev))el('actor').value=prev;el('toggle').textContent=enabled?'Отключить опыт':'Включить опыт';if(!enabled){msg('Опыт выключен. История уже подписанных договоров сохраняется.');return}}
 if(!enabled||!el('actor').value){msg('Нет доступных совершеннолетних вымышленных жителей.');return}
 const v=await api({type:'view',scope,actor:Number(el('actor').value),site:el('site').value,query:el('query').value});if(tag!==epoch)return;show(v);el('desk').hidden=false;msg(last?'Ожидается подтверждение прежней команды. Повторите её до других изменений.':note||('Просмотр · минута '+v.now+' · ревизия '+v.revision),!!last);}catch(e){if(tag===epoch)msg(e.message,true)}
}
async function transact(intent){if(writing)return;writing=true;++epoch;el('desk').inert=true;el('toggle').disabled=true;
 try{const v=await api(intent);if(intent.type==='act'&&intent.request.op.type==='post')postDrafts.delete(postContext);if(intent.type==='disable'){postDrafts.clear();postContext=''}last=null;el('retry').hidden=true;await refresh(true,v.repeated?'Уже выполнено, повторных изменений нет.':v.event?'Записано событие №'+v.event:'Настройки изменены.');}
 catch(e){if(e instanceof TypeError&&intent.type==='act'){last=intent;el('retry').hidden=false;msg('Ответ не получен. Повторите прежний запрос, не создавая новую заявку.',true)}else{last=null;el('retry').hidden=true;await refresh(true);msg(e.message,true)}}
 finally{writing=false;el('desk').inert=!!last;el('toggle').disabled=!!last}}
function submit(op){if(!snapshot||writing||last)return;return transact({type:'act',request:{scope,revision:rev,id:crypto.randomUUID(),actor:snapshot.actor,op}})}
el('toggle').onclick=()=>{if(!last)transact({type:enabled?'disable':'enable'})};el('retry').onclick=()=>last&&transact(last);el('refresh').onclick=()=>refresh();
el('actor').onchange=el('site').onchange=()=>refresh(false);el('query').onchange=()=>refresh(false);
el('save').onclick=()=>submit({type:'resume',summary:el('cv').value.trim(),automatic:el('auto').checked});
el('post').onclick=()=>{const f=snapshot?.companies.find(c=>String(c.id)===el('firm').value);if(!f)return;submit({type:'post',terms:{site:el('site').value,company:f.id,city:f.city,title:el('title').value.trim(),duties:el('duties').value.trim(),mode:el('mode').value,wage_minor:Number(el('wage').value)}})};
refresh();
