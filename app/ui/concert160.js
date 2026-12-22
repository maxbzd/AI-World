const $=s=>document.querySelector(s),world=new URLSearchParams(location.search).get('world');
const endpoint='/app/api/worlds/'+encodeURIComponent(world||'')+'/concert160';
let row=null,loading=false,serial=0;
const actor=()=>Number($('#actor').value||0),god=()=>$('#god').checked;
function node(type,text){const x=document.createElement(type);if(text!==undefined)x.textContent=text;return x}
function people(sel,who,choices=row.people){sel.replaceChildren(...choices.map(p=>{const x=node('option',p.name+' · '+p.city+'/'+p.district+' (#'+p.id+')');x.value=p.id;return x}));sel.value=String(who)}
async function api(body){
  const resp=await fetch(endpoint,{method:'POST',headers:{'content-type':'application/json','X-AIWorld':'1'},body:JSON.stringify(body)});
  const o=await resp.json();if(!resp.ok)throw Error(o.error||'Мир недоступен');return o;
}
async function load(status=''){const n=++serial;const a=actor();row=null;draw();$('#status').textContent='Загружаем афишу…';
  try{const fresh=await api({type:'view',actor:a});if(n!==serial)return;row=fresh;people($('#actor'),a);const observer=node('option','Открытая афиша · наблюдатель');observer.value='0';$('#actor').prepend(observer);$('#actor').value=String(a);draw();$('#status').textContent=status||'Афиша обновлена.'}catch(e){if(n===serial)$('#status').textContent=e.message}
}
function clearDraft(){ const f=$('#create');f.reset();f.elements.artist.selectedIndex=-1;$('#publish details').open=false; }
function artistsFor(a){
  const owner=row?.people.find(p=>p.id===a);if(!owner)return [];
  return row.people.filter(p=>p.id!==a&&p.city===owner.city).sort((x,y)=>
    Number(y.district===owner.district)-Number(x.district===owner.district)||x.id-y.id);
}
async function act(op){if(!row||loading||!god())return;const a=actor();const q={type:'act',actor:a,world_id:row.world_id,expected_revision:row.revision,expected_now:row.now,request_id:crypto.randomUUID(),op};loading=true;draw();let result;
  try{await api(q);if(op.kind==='publish')clearDraft();result='Изменение сохранено.'}catch(e){result=e.message}finally{loading=false;await load(result)}
}
const states={sale:'Продажа',live:'Идёт',finished:'Завершён',cancelled:'Отменён',registered:'Куплен',planned:'Запланировано',inside:'В зале',attended:'Посещён',absent:'Не пришёл',returned:'Возвращён'};
function action(parent,label,fn){let b=node('button',label);b.type='button';b.disabled=!god()||loading;b.onclick=fn;parent.append(b);return b}
function draw(){const sw=$('#switch'),board=$('#board');sw.replaceChildren();board.replaceChildren();$('#publish').hidden=true;$('#summary').textContent='';$('#actor').disabled=loading;$('#refresh').disabled=loading;$('#god').disabled=loading||!actor()||!row;if(!row)return;
  const a=actor();$('#summary').textContent='Минута мира: '+row.now+(a?' · Баланс: '+(row.cash_minor??'неизвестно')+' коп.':' · Открытый просмотр');
  action(sw,row.enabled?'Выключить афишу':'Включить афишу',()=>act({kind:row.enabled?'disable':'enable'}));
  if(!row.enabled){board.append(node('p','Афиша выключена. Просмотр ничего не меняет.'));return;}
  $('#publish').hidden=!god();const form=$('#create');const list=artistsFor(a),sel=form.elements.artist,old=Number(sel.value);people(sel,list.some(p=>p.id===old)?old:list[0]?.id,list);
  if(!list.length){const blank=node('option','Нет другого исполнителя в этом городе');blank.value='';sel.append(blank);sel.value='';}
  sel.disabled=!list.length;form.querySelector('button').disabled=loading||!list.length;
  if(!form.elements.start.value)form.elements.start.value=row.now+120;
  if(!row.concerts.length)board.append(node('p','Пока нет концертов.'));
  for(const c of row.concerts){let card=node('article');card.append(node('small',c.service+' · '+states[c.phase]),node('h2',c.title),node('p',c.venue+' · '+c.city+'/'+c.district+' · начало '+c.start+', '+c.minutes+' мин.'),node('p','Билеты: '+c.sold+'/'+c.capacity+' · '+c.price_minor+' коп. · посетили: '+c.attended),node('p','Организатор #'+c.host+' · исполнитель #'+c.artist+(c.confirmed?' подтвердил':' не подтвердил')));
    if(c.own)card.append(node('p','Мой билет: '+states[c.own.seat]+' · возвращено '+c.own.refund+' коп.'));
    if(c.invited_by?.length)card.append(node('p','Меня пригласили: '+c.invited_by.join(', ')));
    if(c.income_minor!==undefined)card.append(node('p','Мой доход: '+c.income_minor+' коп.'+(c.reserve_minor===undefined?'':' · в резерве '+c.reserve_minor)));
    if(c.phase==='sale'&&row.now<c.start){const call=(kind,rest={})=>act({kind,concert:c.id,...rest});
      if(a===c.artist&&!c.confirmed)action(card,'Подтвердить выступление',()=>call('confirm_set'));
      if(a!==c.host&&a!==c.artist&&!c.own&&c.confirmed&&c.sold<c.capacity)action(card,'Купить билет',()=>call('buy'));
      if(c.own?.seat==='registered'&&c.confirmed)action(card,'Запланировать посещение',()=>call('plan'));
      if(['registered','planned'].includes(c.own?.seat))action(card,'Вернуть билет',()=>call('return'));
      if((a===c.host||(c.own&&c.own.seat!=='returned'))&&god()){const lbl=node('label','Пригласить жителя'),sel=node('select');people(sel,row.people.find(p=>p.id!==a)?.id);lbl.append(sel);card.append(lbl);action(card,'Пригласить',()=>call('invite',{friend:Number(sel.value)}));}
      if(a===c.host&&god()){const lbl=node('label','Новое время, минута мира'),inp=node('input');inp.type='number';inp.min=c.start+1;inp.value=c.start+1440;lbl.append(inp);card.append(lbl);action(card,'Перенести концерт',()=>call('postpone',{start:Number(inp.value)}));action(card,'Отменить концерт',()=>call('cancel'));}
    }
    board.append(card);
  }
}
$('#create').onsubmit=e=>{e.preventDefault();const chosen=Number(e.target.elements.artist.value);if(!artistsFor(actor()).some(p=>p.id===chosen)){ $('#status').textContent='Для публикации нужен другой житель из города организатора.';return; }const f=new FormData(e.target),op={kind:'publish'};for(const [k,v] of f)op[k]=['title','venue','service'].includes(k)?v:k==='work'&&!v?null:Number(v);act(op)};
$('#actor').onchange=()=>{$('#god').checked=false;clearDraft();load()};$('#god').onchange=draw;$('#refresh').onclick=()=>load();if(world)load();else $('#status').textContent='Откройте афишу из списка миров.';
