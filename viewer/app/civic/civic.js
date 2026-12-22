const $=id=>document.getElementById(id), names={tool_library:'Прокат инструментов',repair_desk:'Консультация мастерской'},
 points={more_hours:'Нужны дополнительные часы',accessible_venue:'Важен доступный вход',keep_budget:'Сберечь бюджет'},
 statuses={booked:'место подтверждено',waiting:'лист ожидания',cancelled:'отменено',in_service:'житель на приёме',attended:'услуга оказана',expired:'время истекло без оказания услуги'};
let v,mode=false,epoch=0,pending=null,sending=false;
function option(parent,value,label){parent.add(new Option(label,value))}
function button(parent,label,fn){let e=document.createElement('button');e.textContent=label;e.onclick=fn;parent.append(e);return e}
function note(s){$('notice').textContent=s}
function select(el,rows){const old=el.value;el.replaceChildren();for(const x of rows)option(el,...x);if(rows.some(([k])=>String(k)===old))el.value=old}
function actor(){return Number($('actor').value)}
function service(){return v.services.find(x=>x.service===$('service').value)||v.services[0]}
function forget(){pending=null;$('confirmBox').hidden=true}
function slotInfo(){const x=service().slots.find(x=>x.minute===Number($('slot').value));$('slotInfo').textContent=x?'Свободных мест: '+x.free+'. В листе ожидания: '+x.waiting+'.':''}
function time(t){return String(Math.floor(t%1440/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0')}
function headers(a){return {'Content-Type':'application/json','X-AIWorld':'1','X-Civic-Actor':String(a),'X-Civic-Role':a===0?'institution':'resident'}}
async function api(path,opts){let r=await fetch(path,{cache:'no-store',...opts});let b=await r.json();if(!r.ok)throw Object.assign(new Error(b.error||'Запрос отклонён'),{definite:true});return b}
function choose(action,label){if(!mode||sending)return;const s=service();pending={world_id:v.world_id,request_id:crypto.randomUUID(),actor:actor(),expected_minute:v.now_minute,expected_revision:v.revision,service:s.service,action};$('terms').textContent=label+' · '+names[s.service]+'. Это изменит только открытый игровой мир.';$('confirmBox').hidden=false;$('confirm').focus()}
function draw(){
 $('portal').hidden=false;select($('service'),v.services.map(s=>[s.service,names[s.service]]));
 const s=service();select($('slot'),s.slots.map(x=>[x.minute,x.date+' · '+time(x.minute)]));
 slotInfo();$('summary').textContent='Целевой бюджет: '+v.budget_minor+' коп. · Приём: '+v.duration_minutes+' мин. · Мест в интервале: '+s.capacity;
 $('project').textContent=s.decision?'Проект профинансирован. Решение №'+s.decision+'.':s.project?'Проект №'+s.project+' опубликован. Публикация не увеличивает число мест.':'Открытого проекта нет.';
 $('discussion').replaceChildren(...s.discussion.map(x=>{let li=document.createElement('li');li.textContent=points[x];return li}));
 $('mode').textContent=mode?'Выйти из режима Бога':'Войти в режим Бога';$('desk').hidden=!mode;
 $('roleInfo').textContent=mode?'Режим Бога: выберите участника или учреждение. Каждое действие требует подтверждения.':'Вы наблюдаете. Просмотр ничего не записывает.';
 if(!mode)return;const c=$('controls');c.replaceChildren();const a=actor();
 if(a===0){button(c,'Решение о финансировании',()=>choose({kind:'fund'},'Выделить '+v.cost_minor+' коп. на дополнительное место в каждом приёме'));}else{
 for(const [ch,title] of [['portal','Через сайт'],['in_person','Лично в учреждении']])button(c,title,()=>choose({kind:'apply',slot:Number($('slot').value),channel:ch},title+' · '+$('slot').selectedOptions[0].text+' · '+$('slotInfo').textContent+' · 30 минут, без оплаты. Ожидание тоже оставляет 30 мин. в календаре, но не гарантирует место'));
 button(c,'Предложить дополнительные места',()=>choose({kind:'propose'},'Открыть обсуждение; деньги не выделяются'));
 if(s.project&&!s.decision)for(const [point,label] of Object.entries(points))button(c,label,()=>choose({kind:'discuss',point},'Опубликовать мнение: '+label));}
 const list=$('tickets');list.replaceChildren();for(const row of (v.desk||[]).filter(x=>x.service===s.service)){
 let li=document.createElement('li');li.textContent='#'+row.ticket+' · '+row.date+' '+time(row.slot)+' · '+statuses[row.status]+' ';
 if(['booked','waiting'].includes(row.status)&&v.now_minute<row.slot)button(li,'Отменить запись',()=>choose({kind:'cancel',ticket:row.ticket},'Отменить личную запись #'+row.ticket));
 if(row.status==='booked'&&v.now_minute<row.slot)button(li,'Перейти ко времени приёма',()=>{
 choose({kind:'advance',ticket:row.ticket},'Прокрутить весь игровой мир локально до '+time(row.slot)+' без внешних моделей. Это изменит день всех жителей, но НЕ отметит явку');});
 if(row.status==='booked'&&v.now_minute>=row.slot&&v.now_minute<row.slot+v.duration_minutes)button(li,'Получить услугу лично',()=>choose({kind:'attend',ticket:row.ticket},'Начать 30-минутный приём по записи #'+row.ticket));list.append(li)}
 if(!list.childElementCount)list.textContent='Здесь пока нет ваших обращений.';
}
async function refresh(message=''){let e=++epoch;forget();$('portal').hidden=true;note('Загружаем условия…');
 try{let next=await api('/api/civic');if(e!==epoch)return;
 if(v&&next.world_id!==v.world_id){mode=false;message='Открыт другой мир. Возвращён режим наблюдения.';sessionStorage.removeItem('civic162.pending')}
 select($('actor'),[...next.actors.map(a=>[a.id,a.name+' · №'+a.id]),[0,'Городское учреждение']]);
 if(mode){const a=actor();next=await api('/api/civic/desk',{method:'POST',headers:headers(a),body:JSON.stringify({world_id:next.world_id,actor:a})});if(e!==epoch)return}
 v=next;draw();note(message);
 const saved=sessionStorage.getItem('civic162.pending');if(saved&&mode){const q=JSON.parse(saved);if(q.world_id===v.world_id&&q.actor===actor()){
 pending=q;$('confirmBox').hidden=false;$('terms').textContent='Ответ на прошлую команду не получен. Повтор использует исходные условия и не дублирует действие.';}}
 }catch(err){if(e===epoch){$('portal').hidden=true;note(err.message)}}}
$('reload').onclick=()=>refresh();$('service').onchange=()=>{forget();draw()};$('slot').onchange=()=>{forget();slotInfo()};
$('mode').onclick=()=>{if(!sending){mode=!mode;refresh()}};$('actor').onchange=()=>refresh();
$('dismiss').onclick=()=>{forget();sessionStorage.removeItem('civic162.pending');note('Подтверждение закрыто. Спорный результат проверьте в статусе.')};
$('confirm').onclick=async()=>{if(!pending||sending)return;const q=pending;sending=true;document.querySelectorAll('button,select').forEach(x=>x.disabled=true);
 try{sessionStorage.setItem('civic162.pending',JSON.stringify(q));const body=q.action.kind==='advance'?{clock:'to_appointment_offline',world_id:q.world_id,actor:q.actor,ticket:q.action.ticket,expected_revision:q.expected_revision,expected_minute:q.expected_minute}:q;
 let r=await api('/api/civic',{method:'POST',headers:headers(q.actor),body:JSON.stringify(body)});
 sessionStorage.removeItem('civic162.pending');await refresh(r.arrived_at!==undefined?'Наступило время приёма. Оказание услуги ещё не подтверждено.':(r.replayed?'Повтор подтверждён':'Запись в журнале')+' · №'+r.revision+(r.ticket?' · обращение #'+r.ticket:'')+'.');}
 catch(err){if(err.definite){sessionStorage.removeItem('civic162.pending');await refresh('Отказ: '+err.message)}else note('Ответ не получен. Повторите подтверждение, не создавая новую заявку.')}
 finally{sending=false;document.querySelectorAll('button,select').forEach(x=>x.disabled=false)}};
refresh();
