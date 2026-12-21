// Local owner console only. A changed perspective clears the old projection before fetching.
const $=id=>document.getElementById(id), world=new URLSearchParams(location.search).get('world');
const url='/app/api/worlds/'+encodeURIComponent(world||'')+'/messenger117';
let epoch=0, stamp=null, busy=false, pending=null, mailbox=null, player=null;
const number=id=>{const n=Number($(id).value);if(!Number.isSafeInteger(n)||n<1||n>4294967295)throw Error('Нужен положительный номер.');return n;};
const service=()=>$('service').value;
function status(s,err=false){$('notice').textContent=s;$('notice').className=err?'error':'';}
async function api(body){
 const res=await fetch(url,{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json','X-AIWorld':'1'},body:JSON.stringify(body)});
 let data;try{data=await res.json();}catch{throw Error('Нет ответа приложения.');}
 if(!res.ok){const err=new Error(data.error||'Не удалось выполнить действие.');err.confirmed=true;throw err;}return data;
}
function node(tag,t,parent){const e=document.createElement(tag);if(t!=null)e.textContent=t;if(parent)parent.append(e);return e;}
function button(parent,t,fn){const b=node('button',t,parent);b.type='button';b.onclick=()=>Promise.resolve(fn()).catch(e=>status(e.message,true));return b;}
function clear(){mailbox=null;$('mail').replaceChildren();if(player){player.close().catch(()=>{});player=null;}}
function controls(){
 const op=$('op').value,send=op==='send', group=send&&$('room').value==='group',kind=$('kind').value;
 for(const [key,on] of Object.entries({person:['request_contact','refuse','unblock','invite','remove'].includes(op)||send&&!group,group:['invite','remove'].includes(op)||group,name:op==='create_group',room:send,kind:send,text:send&&kind==='text',voice:send&&kind==='voice',forward:send&&kind==='forward',ttl:send}))$(key+'-wrap').hidden=!on;
}
async function refresh(note=''){
 const e=++epoch;clear();stamp=null;$('controls').hidden=true;$('mode').disabled=true;status('Читаем мир…');
 try{
  if(!world)throw Error('Откройте переписку из карточки мира.');
  const st=await api({type:'status'});if(e!==epoch)return;stamp=st;$('mode').disabled=busy;$('mode').textContent=st.enabled?'Выключить опыт':'Включить опыт';
  if(!st.enabled){status(note||'Опыт выключен. Исходный мир не меняется от просмотра.');return;}
  $('controls').hidden=false;
  const actor=number('actor'), svc=service();const v=await api({type:'view',world_id:st.world_id,actor,service:svc});if(e!==epoch)return;
  stamp.revision=v.revision;mailbox=v.view;render();status(note||('Игровая минута '+v.now_minute+' · просмотр без отметки прочтения.'));
 }catch(err){if(e===epoch)status(err.message,true);}
}
const policy={whatsapp:'Личные диалоги и группы по взаимному согласию.',signal:'Явное согласие. Квитанции изначально выключены, сообщения по умолчанию видны один игровой день.',viber:'Приглашения в местное сообщество без привязки к личным контактам. Объявления публикует владелец.'};
function render(){
 const m=mailbox, host=$('mail');host.replaceChildren();$('policy').textContent=policy[service()];if(!m)return;
 if(!m.enrolled){node('p','Житель ещё не подключён к этой площадке.',host);return;}
 node('p','Контакты: '+(m.contacts.join(', ')||'пока нет'),host);
 button(host,m.receipts?'Выключить отметки прочтения':'Включить отметки прочтения',()=>act({type:'receipts',enabled:!m.receipts}));
 for(const i of m.invitations){const line=node('article',null,host);node('h3','Приглашение №'+i.id+' от жителя №'+i.from+(i.group?' в группу №'+i.group:' в контакты'),line);button(line,'Принять',()=>act({type:'reply',invitation:i.id,accept:true}));button(line,'Отказаться',()=>act({type:'reply',invitation:i.id,accept:false}));}
 for(const i of m.sent_invitations||[]){const line=node('article','Ожидает ответа: приглашение №'+i.id+' для жителя №'+i.to+' ',host);button(line,'Отозвать',()=>act({type:'cancel',invitation:i.id}));}
 for(const g of m.groups){const line=node('article','Группа №'+g.id+' · '+g.name+' ',host);if(g.owner!==number('actor'))button(line,'Выйти',()=>act({type:'leave',group:g.id}));}
 node('h2','Переписка',host);if(!m.messages.length)node('p','Доступных сообщений пока нет.',host);
 for(const n of m.messages){const line=node('article',null,host);node('h3','№'+n.id+' · от жителя №'+n.from+(n.forwarded?' · пересылка':''),line);
 if(typeof n.body.text==='string')node('p',n.body.text,line);else if(n.body.voice)button(line,'Воспроизвести заметку',()=>playVisible(n.id));
 node('span',n.status==='read'?'Прочитано':n.status==='delivered'?'Доставлено':n.opened?'Открыто жителем':'Доставлено жителю',line);
 if(n.expires!=null)node('small',' · до игровой минуты '+n.expires,line);
 if(n.opened===false)button(line,'Отметить прочитанным',()=>act({type:'read',message:n.id}));
 }
}
async function playVisible(id){
 if(!stamp||busy||pending)return;
 const generation=epoch, worldId=stamp.world_id, actor=number('actor'), platform=service();
 const fresh=await api({type:'view',world_id:worldId,actor,service:platform});
 if(generation!==epoch || worldId!==stamp?.world_id || actor!==number('actor') || platform!==service())return;
 mailbox=fresh.view;stamp.revision=fresh.revision;stamp.now_minute=fresh.now_minute;render();
 const item=mailbox.messages?.find(line=>line.id===id);
 if(!item?.body.voice){status('Заметка больше не доступна.',true);return;}
 await play(item.body.voice.pcm_u8);
}
async function play(bytes){if(player)await player.close();player=new AudioContext();const b=player.createBuffer(1,bytes.length,8000),v=b.getChannelData(0);for(let i=0;i<bytes.length;i++)v[i]=(bytes[i]-128)/128;const src=player.createBufferSource();src.buffer=b;src.connect(player.destination);await player.resume();src.start();}
function lock(on){busy=on;const held=on||Boolean(pending);$('mode').disabled=held||!stamp;for(const el of [$('actor'),$('service'),$('apply'),$('refresh')])el.disabled=held;for(const el of $('mail').querySelectorAll('button'))el.disabled=on||(held&&!el.dataset.recovery);}
async function transmit(){
 if(!pending||busy)return;const req=pending;lock(true);status('Записываем действие…');
 try{const ok=await api({type:'act',request:req});pending=null;await refresh('Принято · событие №'+ok.event_id+(ok.repeated?' (повтор без нового действия)':''));}
 catch(err){if(err.confirmed){pending=null;await refresh();status(err.message,true);}
 else{clear();status('Ответ потерян. Повторите ту же команду, не создавая нового действия.',true);button($('mail'),'Повторить ту же команду',transmit).dataset.recovery='1';button($('mail'),'Не повторять и перечитать мир',async()=>{pending=null;lock(false);await refresh();}).dataset.recovery='1';}}
 finally{lock(false);}
}
async function act(op){if(busy)return;if(pending)throw Error('Сначала разрешите предыдущий запрос.');if(!mailbox||!stamp?.enabled)throw Error('Сначала обновите выбранный мир.');
 pending={world_id:stamp.world_id,request_id:crypto.randomUUID(),expected_revision:stamp.revision,actor:number('actor'),service:service(),op};await transmit();}
async function wave(file){if(!file||file.size>18000)throw Error('Выберите короткий синтетический WAV.');
 const buf=await file.arrayBuffer(),d=new DataView(buf),u=new Uint8Array(buf),str=(p,n)=>String.fromCharCode(...u.slice(p,p+n));
 if(u.length<44||str(0,4)!=='RIFF'||str(8,4)!=='WAVE')throw Error('Нужен WAV PCM8 mono 8 кГц.');
 let good=false,pcm=null;for(let p=12;p+8<=u.length;){const n=d.getUint32(p+4,true),a=p+8;if(a+n>u.length)throw Error('Повреждён WAV.');
 if(str(p,4)==='fmt '&&n>=16)good=d.getUint16(a,true)===1&&d.getUint16(a+2,true)===1&&d.getUint32(a+4,true)===8000&&d.getUint16(a+14,true)===8;
 if(str(p,4)==='data')pcm=u.slice(a,a+n);p=a+n+(n%2);}
 if(!good||!pcm||pcm.length<80||pcm.length>16000)throw Error('Требуется PCM8 mono 8 кГц, 10 мс–2 с.');return Array.from(pcm);
}
$('compose').onsubmit=async ev=>{ev.preventDefault();try{if(pending)throw Error('Сначала разрешите предыдущий запрос.');if(!mailbox)return;const e=epoch,type=$('op').value;let op={type};
 if(type==='create_group')op.name=$('name').value;if(['request_contact','invite'].includes(type))op.to=number('person');if(['invite','remove'].includes(type))op.group=number('group');if(type==='remove')op.member=number('person');if(['refuse','unblock'].includes(type))op.person=number('person');
 if(type==='send'){op.room=$('room').value==='direct'?{direct:number('person')}:{group:number('group')};op.ttl=$('ttl').value?number('ttl'):null;
 op.body=$('kind').value==='text'?{text:$('text').value}:$('kind').value==='forward'?{forward:number('forward')}:{voice:{pcm_u8:await wave($('voice').files[0])}};}
 if(e===epoch)await act(op);
 }catch(err){status(err.message,true);}};
$('mode').onclick=async()=>{if(!stamp||busy)return;lock(true);try{await api({type:stamp.enabled?'disable':'enable'});pending=null;await refresh();}catch(e){status(e.message,true);}finally{lock(false);}};
$('refresh').onclick=()=>refresh();
for(const id of ['op','room','kind'])$(id).onchange=controls;
$('actor').oninput=()=>{++epoch;clear();status('Выберите жителя и подтвердите номер.');};
for(const id of ['actor','service'])$(id).onchange=()=>refresh();
let checking=false;
async function watch(){
 if(checking||busy||pending||!stamp||document.hidden)return;
 const seen=epoch, old=stamp;checking=true;
 try{const live=await api({type:'status'});
     if(seen===epoch && !busy && !pending && (live.enabled!==old.enabled || live.world_id!==old.world_id || live.revision!==old.revision || live.now_minute!==old.now_minute))await refresh();
 }catch{if(seen===epoch){clear();status('Не удалось проверить актуальность. Обновите мир.',true);}}
 finally{checking=false;}
}
document.addEventListener('visibilitychange',()=>{if(document.hidden){++epoch;clear();}else if(!pending&&!busy)refresh();});
window.addEventListener('pagehide',()=>{++epoch;clear();});
window.addEventListener('pageshow',e=>{if(e.persisted&&!pending&&!busy)refresh();});
setInterval(watch,3000);
controls();refresh();

