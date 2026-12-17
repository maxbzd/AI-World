import { area, cities, byFilter, clock, hoursLabel, linked } from './areas.mjs';

const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search), world_id = params.get('world');
const city = $('city'), near = $('near'), form = $('form'), dialog = $('edit');
const actor = $('actor'), action = $('action'), submit = $('submit'), fields = $('fields');
const txt = (tag, value, className='') => Object.assign(document.createElement(tag),{ textContent:value, className });
const option = (value,label) => new Option(label,String(value));
const button = (label,func,css='') => Object.assign(txt('button',label,css),{ type:'button', onclick:func });
const message = text => $('message').textContent=text;
let generation=0, snapshot=null, areas=new Map(), visible=20, editing=null, command=null, busy=false;
if (cities.has(params.get('city'))) city.value=params.get('city');

async function api(call) {
  const res=await fetch('/app/api/maps',{method:'POST',headers:{'content-type':'application/json','x-aiworld':'1'},
    body:JSON.stringify(call),cache:'no-store',signal:AbortSignal.timeout(12000)});
  const v=await res.json();
  if (!res.ok) throw Object.assign(new Error(v.error || 'Карта недоступна'),{status:res.status});
  if (v.world_id!==world_id) throw new Error('Открыт другой мир');
  return v;
}
async function fresh(view) {
  const current=await api({op:'check',world_id});
  return linked(view,current);
}
function forgetEditor() {
  editing=null; command=null;
  if(dialog.open)dialog.close();
  actor.replaceChildren(); action.replaceChildren(); fields.replaceChildren();
  $('company').textContent=''; $('summary').textContent='';
}
function reset(text) {
  generation++; snapshot=null; busy=false; forgetEditor();
  $('areaTitle').textContent=''; $('total').textContent='';
  $('view').hidden=true; $('date').textContent=''; $('places').replaceChildren();
  $('atlas').replaceChildren(); near.disabled=true; message(text);
}
const stale=()=>reset('Мир или карточка изменились. Обновите карту.');
async function load(note='') {
  const old=near.value;
  reset('Загружаем места…');
  const gen=generation, id=city.value;
  if(!world_id || !cities.has(id))return reset('Откройте карту из раздела «Бизнес».');
  const file=id==='kyiv'?'kyiv2019':'atlas/warsaw';
  try {
    const [view,atlas]=await Promise.all([
      api({op:'view',world_id,city:id}),
      fetch('./data/'+file+'/index.json').then(r=>r.json()).catch(()=>null)
    ]);
    if(gen!==generation)return;
    const valid=view.city===id && await fresh(view);
    if(gen!==generation)return;
    if(!valid)return stale();
    areas=new Map(view.districts.map(d=>[d,area(id,d,atlas)]));
    snapshot=view;
    near.replaceChildren(option('','Все районы'));
    for(const [d] of areas)near.add(option(d,areaName(d)));
    if(areas.has(old))near.value=old;
    near.disabled=false;
    $('date').textContent=view.date+' · '+clock(((view.now_minute%1440)+1440)%1440)+' · время мира';
    $('view').hidden=false; visible=20;
    message(note || (atlas?'':'Нет геометрии. Доступен только список.'));
    render();
  } catch(error) { if(gen===generation)reset(error.message || 'Ошибка карты'); }
}
const areaName=d=>areas.get(d)?.name || (d==='other'?'Другие районы':d || 'Район не указан');
function draw(points) {
  const svg=$('atlas'), ns='http://www.w3.org/2000/svg';
  svg.replaceChildren();
  const counts=new Map();
  for(const p of points)counts.set(p.district,1+(counts.get(p.district) || 0));
  let minX=Infinity,minZ=Infinity,maxX=-Infinity,maxZ=-Infinity;
  for(const [key,a] of areas) {
    if(!a)continue;
    const path=document.createElementNS(ns,'path');
    const n=counts.get(key)||0;
    const title=document.createElementNS(ns,'title');title.textContent=a.name+' · '+n;
    path.append(title); path.dataset.district=key;
    path.setAttribute('fill', n ? 'hsl(164 42% '+(42+Math.min(30,8*Math.log2(n)))+'%)' : '#32495f');
    path.setAttribute('d',a.parts.map(poly=>{
      for(let i=0;i<poly.length;i+=2){
        minX=Math.min(poly[i],minX); minZ=Math.min(poly[i+1],minZ);
        maxX=Math.max(poly[i],maxX); maxZ=Math.max(poly[i+1],maxZ);
      }
      return 'M'+poly.join(' ')+'Z';
    }).join(' '));
    path.classList.toggle('selected',near.value===key);
    path.onclick=()=>{near.value=near.value===key?'':key; visible=20; render();};
    svg.append(path);
  }
  svg.style.display=svg.childElementCount?'block':'none';
  if(svg.childElementCount)svg.setAttribute('viewBox',[minX-100,minZ-100,maxX-minX+200,maxZ-minZ+200].join(' '));
}
function render() {
  if(!snapshot)return;
  const filtered=byFilter(snapshot.points,{query:$('q').value,open:$('open').checked});
  const points=near.value ? filtered.filter(p=>p.district===near.value) : filtered;
  $('areaTitle').textContent=near.value?areaName(near.value):cities.get(city.value);
  $('total').textContent='Мест: '+points.length;
  draw(filtered);
  const list=$('places'); list.replaceChildren();
  if(!points.length)list.append(txt('p','Здесь пока нет подходящих мест. Попробуйте другой район или снимите фильтр.','empty'));
  for(const p of points.slice(0,visible)) {
    const card=document.createElement('article');card.dataset.business=p.business;
    const review=p.reviews.count ? (p.reviews.sum/p.reviews.count).toFixed(1)+' из 5 · оценок: '+p.reviews.count : 'Оценок ещё нет';
    card.append(txt('span',p.category+' · №'+p.business,'chip'),txt('h3',p.name),
      txt('p',areaName(p.district)+(p.source_seq?' · событие владельца №'+p.source_seq:' · реестр')),
      txt('p',(p.open_now==null?'':p.open_now?'Открыто · ':'Закрыто · ')+hoursLabel(p.hours),'meta'),
      txt('p',review+' · мнения о месте, не покупки','meta'));
    const links=txt('div','','actions');
    if(areas.get(p.district))links.append(button('Район в 3D',()=>visit(p),'primary'));
    links.append(button('Правка или отзыв',()=>begin(p)));
    card.append(links); list.append(card);
  }
  if(points.length>visible)list.append(button('Ещё места',()=>{visible+=20;render();}));
}
async function visit(p){
  const old=snapshot;
  if(!old)return;
  try{
    const valid=await fresh(old);
    if(old!==snapshot)return;
    if(!valid || !areas.get(p.district))return stale();
    const url=new URL('./kyiv.html',location.href);
    url.search=new URLSearchParams({city:old.city,area:p.district});
    location.assign(url);
  } catch(e){ if(snapshot===old)reset(e.message); }
}

async function begin(p) {
  const v=snapshot;
  if(!v||busy)return;
  busy=true;
  try{
    const desk=await api({op:'desk',world_id,business:p.business});
    if(snapshot!==v)return;
    const valid=desk.business===p.business && desk.version===p.version && linked(desk,v) && await fresh(v);
    if(snapshot!==v)return;
    if(!valid)return stale();
    editing={p,desk};
    $('company').textContent=p.name+' · №'+p.business;
    actor.replaceChildren(option('','Выберите жителя'),option(desk.owner,'№'+desk.owner+' · владелец'));
    for(const id of desk.residents)actor.add(option(id,'№'+id+' · житель'));
    unlock(); choices(); dialog.showModal(); actor.focus();
  }catch(e){if(snapshot===v)reset(e.message);}
  finally{if(snapshot===v)busy=false;}
}
function choices() {
  const owner=+actor.value===editing.desk.owner;
  action.replaceChildren();
  if(!actor.value){fields.replaceChildren();submit.disabled=true;return;}
  if(owner)action.add(option('publish','Опубликовать данные филиала'));
  else {
    action.add(option('suggest','Предложить исправление'));
    action.add(option('rate','Оценить место или убрать оценку'));
  }
  for(const {seq,actor:id} of editing.desk.pending){
    if(owner) {
      action.add(option('accept:'+seq,'Подтвердить поправку №'+seq));
      action.add(option('reject:'+seq,'Отклонить поправку №'+seq));
    } else if(id===+actor.value)action.add(option('withdraw:'+seq,'Отозвать поправку №'+seq));
  }
  details();
}
function field(label,id,values) {
  const el=document.createElement('select');el.id=id;
  for(const [k,v] of values)el.add(option(k,v));
  const holder=txt('label',label);holder.append(el);fields.append(holder);return el;
}
function details() {
  const {p,desk}=editing;
  $('summary').textContent=''; fields.replaceChildren();submit.disabled=false;
  const [kind,seq]=action.value.split(':');
  if(kind==='publish'||kind==='suggest') {
    const area=field('Район филиала','district',Array.from(areas.keys(),d=>[d,areaName(d)]));
    if(p.district)area.value=p.district;
    else {
      area.add(option('','Выберите район'),0); area.value='';
    }
    const mode=field('График по времени мира','mode',[['unknown','Часы неизвестны'],['daily','Ежедневно'],['all','Круглосуточно']]);
    const row=txt('div','','hours');
    for(const [id,label,val] of [['start','С',p.hours?.start??540],['end','До',p.hours?.end??1080]]) {
      const holder=txt('label',label);
      const input=Object.assign(document.createElement('input'),{type:'time',id,value:clock(val%1440)});
      holder.append(input); row.append(holder);
    }
    fields.append(row);
    mode.value=p.hours?(p.hours.start===0&&p.hours.end===1440?'all':'daily'):'unknown';
    mode.onchange=()=>{row.hidden=mode.value!=='daily';};
    mode.onchange();
    fields.append(txt('p',kind==='suggest'?'До решения владельца публичная карточка не изменится.':'Обновление закрывает прежние предложения. При переезде оценки старого места не переносятся.','hint'));
  } else if(kind==='rate'){
    field('Моя оценка','stars',[['','Выберите оценку'],[1,'1 из 5'],[2,'2 из 5'],[3,'3 из 5'],[4,'4 из 5'],[5,'5 из 5'],[0,'Убрать оценку']]);
  } else {
    const item=desk.pending.find(r=>r.seq===Number(seq));
    fields.append(txt('p',areaName(item.listing.district)+' · '+hoursLabel(item.listing.hours)));
  }
}
function compose(){
  const [kind,s]=action.value.split(':'), proposal=Number(s);
  if(kind==='accept'||kind==='reject')return {kind:'decide',proposal,accept:kind==='accept'};
  if(kind==='withdraw')return {kind,proposal};
  if(kind==='rate'){
    if(!$('stars').value)throw new Error('Выберите оценку.');
    return {kind,stars:+$('stars').value};
  }
  if(!$('district').value)throw new Error('Выберите район.');
  const minutes=id=>{const v=$(id).value;if(!v)throw new Error('Укажите время.');return +v.slice(0,2)*60 + +v.slice(3);};
  let hours=null;
  if($('mode').value==='daily'){
    const start=minutes('start'), end=minutes('end');
    if(start===end)throw new Error('Для суток выберите «Круглосуточно».');
    hours={start,end};
  }
  if($('mode').value==='all')hours={start:0,end:1440};
  return {kind,listing:{district:$('district').value,hours}};
}
function unlock(){
  command=null;
  for(const el of form.elements)el.disabled=false;
  submit.textContent='Проверить';$('summary').textContent='';
}
form.onsubmit=async e=>{
  e.preventDefault();
  if(busy||!editing||!snapshot||!actor.value)return;
  const v=snapshot;
  if(!command){
    try{
      const body=compose();
      command={world_id,request_id:crypto.randomUUID(),expected_revision:v.revision,expected_minute:v.now_minute,
        business:editing.p.business,version:editing.p.version,actor:+actor.value,action:body};
      $('summary').textContent='№'+actor.value+' · '+action.selectedOptions[0].textContent+
        (body.listing?' · '+areaName(body.listing.district)+' · '+hoursLabel(body.listing.hours):'')+
        (body.kind==='rate'?' · '+$('stars').selectedOptions[0].textContent:'')+'. Записать в мир?';
      for(const el of form.elements)if(el!==submit && el!==$('cancel'))el.disabled=true;
      submit.textContent='Подтвердить';
    }catch(err){$('summary').textContent=err.message;}
    return;
  }
  const sent=command;
  busy=true;submit.disabled=true;
  try{
    const ans=await api({op:'apply',request:sent});
    if(snapshot!==v || sent!==command)return;
    if(!ans.accepted||!['applied','replayed'].includes(ans.reason)||ans.revision!==sent.expected_revision+1 ||
      ans.event_refs?.[0]!==ans.revision||ans.amount_minor!==0||ans.cost_minutes!==0)throw new Error('Нет точной квитанции.');
    const valid=await fresh({...v,revision:ans.revision});
    if(snapshot!==v||sent!==command)return;
    if(!valid)return stale();
    await load((ans.reason==='replayed'?'Уже записано':'Записано')+' · событие №'+ans.revision);
  }catch(err){if(snapshot===v && command===sent){
    if(err.status===409 || err.status===404)return reset(err.message+'. Обновите карту.');
    $('view').hidden=true;
    $('summary').textContent=err.message+'. Подтверждения нет. Повторите тот же запрос.';
    submit.textContent='Повторить запрос';
  }}finally{if(snapshot===v){busy=false;submit.disabled=false;}}
};
function close(){
  if(busy)return;
  if($('view').hidden)return load();
  forgetEditor();
}
dialog.oncancel=e=>{e.preventDefault();close();};
$('cancel').onclick=$('close').onclick=close;
actor.onchange=choices; action.onchange=details;
$('q').oninput=near.onchange=$('open').onchange=()=>{visible=20;render();};
$('reload').onclick=()=>load();
city.onchange=()=>{
  const url=new URL(location.href);url.searchParams.set('city',city.value);history.replaceState(null,'',url);
  near.value='';load();
};
window.addEventListener('pagehide',()=>reset('Обновление…'));
window.addEventListener('pageshow',e=>{if(e.persisted)load();});
async function monitor(){
  const v=snapshot;
  if(!v||busy||document.hidden)return;
  try{
    const now=await api({op:'check',world_id});
    if(snapshot!==v||busy||linked(v,now))return;
    // A lost ACK can leave exactly one new event. Preserve the unchanged
    // request, not the stale public cards; only a matching receipt proves it.
    if(command && $('view').hidden && linked({...v,revision:v.revision+1},now))return;
    stale();
  }
  catch{if(snapshot===v&&!busy)stale();}
}
setInterval(monitor,4000);
window.addEventListener('focus',monitor);
load();
