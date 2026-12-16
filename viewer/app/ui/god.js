// R6 · God mode. A draft belongs to a single immutable choice of targets and revision.
import { esc, nf, $, $$ } from '../core/util.js';
import { textMatch } from '../core/translit.js';
import { post, errText } from '../core/api.js';
import { R, bus, invalidate, state as appState } from '../core/store.js';
import { auto, setAuto } from '../core/live.js';
import { cityName } from '../core/dict.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { openHistory } from './god-history.js';

if (!document.getElementById('aiw-god-workbench')) {
  const css = document.createElement('link');
  css.id = 'aiw-god-workbench';
  css.rel = 'stylesheet';
  css.href = new URL('god-workbench.css',import.meta.url).href;
  const history = css.cloneNode();
  history.id = 'aiw-god-history';
  history.href = new URL('god-history.css',import.meta.url).href;
  document.head.append(css,history);
}

let G, back, box, review, triggerFocus, ticket = 0;
const edit = payload => post('/api/god/editor', payload);
const byKey = key => G.snapshot?.fields.find(f => f.key === key);
const active = () => auto.on || appState.run.active;
// Match the engine's storage precision, never reduce money to float32.
const unchanged = (f,v) => !f.mixed && (
  JSON.stringify(v)===JSON.stringify(f.value) ||
  (f.kind==='number' && Number.isFinite(f.value) && Number.isFinite(v) && Math.fround(f.value)===Math.fround(v))
);
const message = e => e.status === 409 ? 'Конфликт: мир изменился или идёт расчёт. Перечитайте данные.' : errText(e);
const targets = () => [...G.sel].sort((a,b) => a-b);
const display = (f,v,mixed) => {
  if (mixed) return 'У всех по-разному';
  if (v === null || v === undefined) return f?.kind === 'action' ? 'Действие' : 'Нет';
  if (typeof v === 'number' && !Number.isFinite(v)) return 'Нужно число';
  if (typeof v === 'boolean') return v ? 'Да' : 'Нет';
  if (Array.isArray(v)) return v.join(' · ') || 'Пусто';
  if (f?.choices) return f.choices.find(([key])=>key === v)?.[1] || v || 'Пусто';
  return String(v) || 'Пусто';
};
const line = (f,v,mixed) => esc(display(f,v,mixed));
const show = r => `<label class="gw-target" ${r.alive?'':'data-dead'}>
  <input type="checkbox" data-sel="${r.id}" ${G.sel.has(r.id)?'checked':''}>
  <span class="gw-portrait" style="--tint:${(r.id*137)%360}">${esc(r.name.split(/\s+/).slice(0,2).map(w=>w[0]||'').join('').toUpperCase())}</span>
  <span class="gw-who"><b>${esc(r.name)}</b><small>${esc(cityName(r.city))} · № ${r.id}${r.alive?'':' · умер'}</small></span></label>`;
function found() {
  const q = $('#gd-q',box).value.trim(), id = /^(?:[№#]\s*)?(\d+)$/.exec(q)?.[1];
  return G.residents.filter(r => !q || (id !== undefined ? r.id===Number(id) : textMatch(q,r.name+' '+cityName(r.city))));
}
function roster(){
  const list = found();
  $('#gw-roster',box).innerHTML = list.map(show).join('') || '<p>Никого не найдено</p>';
  $('[data-gact=selall]',box).disabled = !list.length;
  $('#gd-cnt',box).textContent = 'Выбрано: '+nf(G.sel.size);
}
function status() {
  const go = $('#gd-go',box);
  const msg = $('#gw-status',box);
  let s = G.info;
  go.textContent = 'К подтверждению';
  go.disabled = !G.snapshot || !G.draft.size || G.pending || G.loading || !!G.error || G.stale || !!G.invalid.size;
  if (G.pending) s = 'Проверяем…';
  else if (auto.on) {
    s='Остановите «Авто» для проверки состояния.';
    go.disabled=false; go.textContent='Пауза · Alt+A';
  } else if (appState.run.active) { s='Идёт расчёт. Черновик сохранён.'; go.disabled=true; }
  else if (G.loading) s='Загружаем состояние…';
  else if (G.error) s=G.error;
  else if (G.stale) s='Мир изменился. Перечитайте данные, затем сверьте черновик.';
  else if (G.invalid.size) s='Заполните или отмените неверные поля: '+[...G.invalid].map(k=>byKey(k)?.label).join(', ');
  else if (!s && G.snapshot) s=G.draft.size?'Изменений: '+G.draft.size:'Выберите свойство. Сохранится только разница.';
  const history=$('[data-gact=history]',box);
  if(history)history.disabled=G.pending || G.loading || G.stale || active();
  msg.textContent=s || 'Выберите жителя или группу';
  msg.dataset.tone = G.invalid.size || G.stale || G.error ? 'error' : 'normal';
  $('[data-gact=retry]',box).hidden=!(G.error || G.stale) || G.pending || G.loading;
  $('[data-gact=clear]',box).disabled=!G.draft.size && !G.invalid.size && !$('#gd-note',box).value;
}
function ledger(){
  const html = [...G.draft].map(([key,v])=>{
    const f=byKey(key);
    return `<li><button data-jump="${esc(key)}"><span>↗</span><span><b>${esc(f?.label||key)}</b><small>${line(f,f?.value,f?.mixed)} → ${line(f,v)}</small></span></button></li>`;
  });
  $('.gw-plan',box).innerHTML = html.length ? '<ol>'+html.join('')+'</ol>' : '<p class="gw-plan-empty">Здесь появятся изменения.</p>';
  status();
}
function field(f) {
  const key=esc(f.key), draft=G.draft.has(f.key), value=draft?G.draft.get(f.key):f.value;
  const mixed=!draft && f.mixed;
  const attrs=`data-f="${key}" id="gf-${key}" class="input"${G.invalid.has(f.key)?' aria-invalid="true"':''}`;
  const prompt=mixed?'У всех по-разному':f.kind==='action'?'Новое действие':value==null?'Нет значения':'Пусто';
  let control;
  if (f.kind==='read') {
    control=`<output id="gf-${key}" tabindex="-1">${line(f,value,mixed)}</output>${f.cause?`<button class="btn sm" data-jump="${esc(f.cause)}">Что влияет ↗</button>`:''}`;
  } else if (f.kind==='select'||f.kind==='bool'){
    let opts = f.kind==='bool' ? [[true,'Да'],[false,'Нет']] : (f.choices||[]);
    if (f.key==='district') {
      const allowed=G.snapshot.districts[G.draft.get('city')??byKey('city')?.value];
      if (allowed?.length) opts=opts.filter(([k])=>allowed.includes(k));
    }
    const match=!mixed && opts.some(([k])=>k===value);
    const current=!match && value!=null && !mixed ? display(f,value,false)+' · проверьте' : prompt;
    control=`<select ${attrs}><option value="__none" disabled ${match?'':'selected'}>${esc(current)}</option>${opts.map(([k,l])=>`<option value="${esc(String(k))}" ${!mixed&&value===k?'selected':''}>${esc(l)}</option>`).join('')}</select>`;
  } else if (['integer','money','number'].includes(f.kind)){
    control=`<input ${attrs} type="number" step="${f.kind==='integer'?1:f.kind==='money'?0.01:'any'}" min="${f.min}" max="${f.max}" placeholder="${esc(prompt)}" value="${esc(value??'')}">`;
  } else if (f.kind==='lines'||f.max>220){
    control=`<textarea ${attrs} rows="3" placeholder="${esc(prompt)}" maxlength="${f.kind==='lines'?100000:f.max}">${esc(Array.isArray(value)?value.join('\n'):value??'')}</textarea>`;
  } else control=`<input ${attrs} type="text" placeholder="${esc(prompt)}" maxlength="${f.max}" value="${esc(value??'')}">`;
  const hint=f.key.startsWith('practice.')?'Ввод: 0…100. Без рабочего опыта предел тренировки 40. Следующее занятие может снизить значение выше предела.':f.hint||(['integer','number','money'].includes(f.kind)?`${f.min} … ${f.max}`:'');
  return `<div class="gf-row" data-row="${key}">
    <label for="gf-${key}">${esc(f.label)}</label>
    <button class="gf-undo" data-undo="${key}" ${draft||G.invalid.has(f.key)?'':'hidden'}>Вернуть</button>
    ${control}${hint?`<small>${esc(hint)}</small>`:''}</div>`;
}
function paint(){
  const q=$('#gf-find',box).value.trim();
  const list=G.snapshot.fields.filter(f=>q ? textMatch(q,[f.label,f.section,f.key].join(' ')) : f.section===G.section);
  $('#gf-list',box).innerHTML=list.map(field).join('') || '<p>Совпадений нет</p>';
  $$('[data-section]',box).forEach(b=>b.setAttribute('aria-pressed',String(!q && b.dataset.section===G.section)));
}
function sections(){
  const snap=G.snapshot, opts=[...new Set(snap.fields.map(f=>f.section))];
  if(!opts.includes(G.section)) G.section=opts[0];
  const title=snap.names.length===1?`${esc(snap.names[0])} · №${snap.targets[0]}`:'Группа · '+snap.names.length;
  $('#gf-content',box).innerHTML=`<div class="gh-heading"><h3 id="gw-actions-title">${title}</h3>
    <button class="btn sm" data-gact="history">История правок ${icon('external')}</button></div>
    <p class="gf-meta">${esc(snap.date)} · ${snap.names.length>1?'Разные значения не изменятся без ввода. Личные связи и активы доступны по одному.':'Состояние действующего мира'}</p>
    <label class="gw-search">${icon('search')}<input id="gf-find" class="input" aria-label="Поиск свойств" placeholder="Найти свойство…" value="${esc(G.query)}"></label>
    <div class="gw-domains" role="group" aria-label="Разделы">${opts.map(s=>`<button data-section="${esc(s)}">${esc(s)}</button>`).join('')}</div>
    <div id="gf-list"></div>`;
  paint();
}
function updateField(el){
  const k=el.dataset.f, f=byKey(k);
  const raw=el.value;
  const numeric=el.type==='number';
  const v=numeric?el.valueAsNumber:f.kind==='bool'?raw==='true':f.kind==='lines'?raw.split('\n').map(s=>s.trim()).filter(Boolean):raw.trim();
  const valid=el.validity.valid && (!numeric || Number.isFinite(v)) && (!['required','action'].includes(f.kind)||v);
  if (!valid) G.invalid.add(k); else G.invalid.delete(k);
  if (unchanged(f,v)) G.draft.delete(k);
  else G.draft.set(k,v);
  el.setAttribute('aria-invalid',String(!valid));
  $('.gf-undo',el.closest('.gf-row')).hidden=!G.draft.has(k)&&valid;
  if(k==='city'){
    const district=document.getElementById('gf-district');
    if(district) district.closest('.gf-row').outerHTML=field(byKey('district'));
  }
  G.info='';
  ledger();
}
async function snapshot(keep=false){
  const seq=++ticket, ids=targets();
  G.loading=true; G.error=''; G.stale=false;
  if(!keep) {
    G.draft.clear(); G.invalid.clear(); G.query=''; G.info='';
    $('#gd-note',box).value='';
  }
  back.querySelector('.gh-dialog')?.close();
  G.snapshot=null;
  $('#gf-content',box).textContent=ids.length?'Загрузка…':'Выберите жителя слева. Откроются его текущие данные.';
  $('.gw-plan',box).replaceChildren();
  $('#gd-cnt',box).textContent='Выбрано: '+ids.length;
  status();
  try{
    if(!ids.length)return;
    const data=await edit({targets:ids});
    if(seq!==ticket || !G)return;
    if(!data?.revision || !data.fields?.length || JSON.stringify(data.targets)!==JSON.stringify(ids))throw new Error('Неполный снимок');
    G.snapshot=data;
    if(keep) {
      for(const [key,v] of G.draft){
        const f=byKey(key);
        if(!f)G.invalid.add(key);
        else if(unchanged(f,v))G.draft.delete(key);
      }
    }
    sections(); ledger();
  }catch(e){
    if(seq!==ticket||!G)return;
    G.error=message(e);
    $('#gf-content',box).textContent='Состояние недоступно. До успешной загрузки запись закрыта.';
  }finally{
    if(seq===ticket && G){G.loading=false;status();}
  }
}
function closeReview(){
  if(review){review.close();review.remove();review=null;}
}
async function preview(){
  if(auto.on){setAuto(false);return;}
  if(!G.snapshot || G.pending || G.stale || G.invalid.size || !G.draft.size || active())return;
  const seq=ticket;
  const body={targets:targets(),revision:G.snapshot.revision,changes:Object.fromEntries(G.draft),note:$('#gd-note',box).value.trim()};
  G.pending=true;box.inert=true;status();
  try{
    const result=await edit(body);
    if(!G||seq!==ticket || G.stale || active())return;
    if(!result.rows?.length||result.revision!==body.revision)throw new Error('Не удалось проверить изменения');
    const rows=result.rows.map(r=>{
      const f=byKey(r.key);
      return `<li class="${r.dependency?'risk':''}"><b>${r.dependency?'Следствие · ':''}${esc(r.label)}</b>
        <div>${line(f,r.before,r.mixed)} → ${line(f,r.after,r.mixed_after)}</div>
        ${r.hint && !r.dependency && !(result.contracts && ['wage','field'].includes(r.key))?`<div>${esc(r.hint)}</div>`:''}</li>`;
    }).join('');
    review=document.createElement('dialog');review.className='gw-review';
    review.setAttribute('aria-labelledby','gf-review-title');
    review.innerHTML=`<div class="gw-review-content"><h2 id="gf-review-title">Проверка изменений</h2>
      <p>${esc(G.snapshot.names.slice(0,8).join(' · '))}${body.targets.length>8?' и ещё '+(body.targets.length-8):''}</p>
      ${result.contracts?`<p class="gw-review-warning">Прекращение договора или текущей работы: ${result.contracts}. Прежний оклад больше не начисляется.</p>`:''}
      <ol class="gw-review-ops">${rows}</ol>
      ${body.note?`<p class="gw-review-note">Заметка: ${esc(body.note)}</p>`:''}
      <p class="gw-review-hint">Перед записью появится отдельная копия мира «до правки» ${G.snapshot.world_id?'в меню миров':'рядом с файлом базы'}. Для отката откройте её вместо изменённого мира.</p>
      <p role="status"></p>
      <div class="gw-review-actions"><button class="btn" data-cancel>Назад</button>
      <button class="btn primary" data-confirm>Применить</button></div></div>`;
    document.body.append(review);
    review.addEventListener('cancel',e=>{e.preventDefault();if(!G.pending)closeReview();});
    $('[data-cancel]',review).onclick=closeReview;
    $('[data-confirm]',review).onclick=()=>apply(body);
    review.showModal();
  }catch(e){
    if(!G||seq!==ticket)return;
    G.info=message(e);
    G.stale=e.status===409;
  }finally{if(G&&seq===ticket){G.pending=false;box.inert=false;status();}}
}

async function apply(body){
  if(G.pending||G.stale||active()||!review)return;
  G.pending=true;
  $$('button',review).forEach(el=>el.disabled=true);
  $('[role=status]',review).textContent='Сохраняем копию и применяем…';
  let saving=false;
  let committed=false;
  let backup='';
  try{
    const world=G.snapshot.world_id;
    if(world) {
      backup='До правки · '+G.snapshot.date+' · '+new Date().toLocaleTimeString('ru-RU');
      const copy=await post('/app/api/worlds/'+encodeURIComponent(world)+'/duplicate',
        {name:backup,reseed:false},{headers:{'X-AIWorld':'1'}});
      if(!copy?.id||copy.id===world)throw new Error('Копия не подтверждена');
      body.backup_id=copy.id;
    }
    saving=true;
    const out=await edit({...body,apply:true});
    if(!out?.ok)throw new Error('Нет подтверждения');
    committed=true;
    backup=backup||out.backup;
    invalidate('world','news','stats','rankings','exchange');
    if(R.world.loading)await R.world.load();
    if(!(await R.world.load()))throw new Error('Не удалось обновить мир');
    document.dispatchEvent(new CustomEvent('aiw:god-applied',{detail:{targets:body.targets,ops:[{op:'edit',changes:body.changes}]}}));
    toast.success('Применено · '+body.targets.length,'Копия: '+backup);
  }catch(e){
    if(committed)toast.error('Изменения записаны. Обновите экран.','Копия: '+backup);
    else if(!saving) G.info='Не удалось создать копию. Мир не изменён. '+message(e);
    else if(e.status===409){G.stale=true;G.info=message(e);}
    else if(!e.status||e.status>=500){
      G.error='Ответ не подтверждён. Проверьте мир и копию перед новой правкой.';
      G.draft.clear();G.invalid.clear();G.snapshot=null;
      $('#gf-content',box).textContent=G.error;
      $('.gw-plan',box).replaceChildren();
    }else G.info=message(e);
  }finally{
    closeReview();
    G.pending=false;
    if(committed)closeGod();else status();
  }
}
function jump(key){
  const f=byKey(key);
  if(!f)return;
  G.section=f.section; G.query='';$('#gf-find',box).value='';
  paint();
  document.getElementById('gf-'+key)?.focus();
}
async function reload(){
  if(G.pending||G.loading||active())return;
  const current=G;
  G.loading=true; status();
  if(R.world.loading)await R.world.load();
  const world=await R.world.load();
  if(current!==G)return;
  if(!world){G.error='Мир недоступен. Повторите загрузку.';G.loading=false;status();return;}
  G.residents=world.residents;
  roster();
  G.info=G.draft.size?'Проверьте черновик по новым данным.':'';
  await snapshot(true);
}
function choose(update){
  if((G.draft.size||G.invalid.size||$('#gd-note',box).value) && !window.confirm('Сменить выбор и отменить текущий черновик?')){roster();return;}
  update();
  $$('[data-sel]',box).forEach(el=>el.checked=G.sel.has(Number(el.dataset.sel)));
  snapshot();
}
function click(e){
  const b=e.target.closest('button');
  if(!b||G.pending)return;
  const d=b.dataset;
  if(d.section){
    G.section=d.section; G.query='';$('#gf-find',box).value='';paint();
    $('#gf-list',box).querySelector('[data-f]')?.focus();
  }else if(d.undo){
    G.draft.delete(d.undo);G.invalid.delete(d.undo);paint();ledger();
    document.getElementById('gf-'+d.undo)?.focus();
  }else if(d.jump)jump(d.jump);
  else switch(d.gact){
    case 'history':
      if(G.snapshot && !G.stale && !active())openHistory(back, G.snapshot, jump, display, ()=>{G.stale=true;status();});
      break;
    case 'close':closeGod();break;
    case 'apply':preview();break;
    case 'retry':reload();break;
    case 'clear':
      G.draft.clear();G.invalid.clear();G.info='';$('#gd-note',box).value='';
      if(G.snapshot)paint();
      ledger();break;
    case 'selnone':choose(()=>G.sel.clear());break;
    case 'selall':choose(()=>found().forEach(r=>G.sel.add(r.id)));break;
    case 'alive':choose(()=>G.sel=new Set(G.residents.filter(r=>r.alive!==false).map(r=>r.id)));break;
    case 'one':choose(()=>G.sel=new Set([G.one]));break;
  }
}
function input(e){
  const el=e.target;
  if(el.id==='gd-q')roster();
  else if(el.id==='gd-note')status();
  else if(el.dataset.sel)choose(()=>el.checked?G.sel.add(Number(el.dataset.sel)):G.sel.delete(Number(el.dataset.sel)));
  else if(el.id==='gf-find'){G.query=el.value;paint();}
  else if(el.dataset.f)updateField(el);
}
export async function openGod(o={}){
  if(G)return;
  triggerFocus=document.activeElement;
  G={one:o.id,sel:new Set(o.id==null?[]:[o.id]),residents:R.world.value?.residents||[],draft:new Map(),
     invalid:new Set(),section:'Профиль',query:'',pending:false,loading:false,stale:false,info:'',error:''};
  if(o.all)G.sel=new Set(G.residents.filter(r=>r.alive!==false).map(r=>r.id));
  const current=G;
  back=document.createElement('dialog');
  back.className='gw-back';back.setAttribute('aria-labelledby','gw-title');
  box=document.createElement('div');box.className='god gd-workbench';
  box.innerHTML=`
    <header class="gw-head">
      <span class="gw-seal" aria-hidden="true">${icon('bolt')}</span>
      <div class="gw-heading"><span class="gw-kicker">AI WORLD　/　РЕЖИМ БОГА</span><h2 id="gw-title">Вмешательство</h2></div>
      <div class="gw-head-note">Изменить условия жизни.<br>Не выбирать поступки за жителя.</div>
      <button class="gw-icon-close" data-gact="close" aria-label="Закрыть редактор">${icon('close')}</button>
    </header>
    <div class="gw-body">
      <section class="gd-tg" aria-labelledby="gw-people">
        <div class="gw-step">01　 ЦЕЛЬ</div><h3 id="gw-people">Кого затронет</h3>
        <label class="gw-search">${icon('search')}<input class="input" id="gd-q" aria-label="Поиск жителей" placeholder="Имя, город или №"></label>
        <div class="gd-tl">
          ${o.id!=null?'<button class="btn sm" data-gact="one">Из досье</button>':''}
          <button class="btn sm" data-gact="alive">Все живые</button>
          <button class="btn sm" data-gact="selall">Найденные</button>
          <button class="btn sm" data-gact="selnone">Снять</button>
        </div>
        <div class="gd-list" id="gw-roster"></div><div class="gd-cnt" id="gd-cnt"></div>
      </section>
      <section class="gd-ops" aria-label="Свойства">
        <div class="gw-step">02　 УСЛОВИЯ</div><div id="gf-content" aria-live="polite"></div>
      </section>
      <section class="gw-ledger" aria-labelledby="gw-preview">
        <div class="gw-step">03　 ПОСЛЕДСТВИЯ</div><h3 id="gw-preview">Черновик</h3>
        <div class="gw-plan"></div>
        <label class="gw-editor-note">Заметка в историю<textarea id="gd-note" maxlength="300" placeholder="Необязательно"></textarea></label>
        <button class="btn sm" data-gact="clear">Отменить черновик</button>
        <p class="gw-ledger-foot">Применённые изменения попадут в историю. Перед записью создадим копию мира.</p>
      </section>
    </div>
    <footer class="gw-footer">
      <div class="gw-status" id="gw-status" role="status"></div>
      <button class="btn" data-gact="retry" hidden>Перечитать</button>
      <button class="btn" data-gact="close">Отмена</button>
      <button class="btn primary" id="gd-go" data-gact="apply" aria-describedby="gw-status">К подтверждению</button>
    </footer>`;
  back.append(box);document.body.append(back);
  box.addEventListener('click',click);
  box.addEventListener('input',input);
  back.addEventListener('cancel',e=>{e.preventDefault();closeGod();});
  back.addEventListener('keydown',e=>{
    e.stopPropagation();
    if(e.altKey && e.code==='KeyA' && !G.pending){e.preventDefault();setAuto(false);}
  });
  const changed=()=>{
    if(current!==G || G.pending)return;
    if(active() || R.world.error){G.stale=true;back.querySelector('.gh-dialog')?.close();closeReview();}
    if(!active() && G.stale && !G.loading && !G.draft.size && !R.world.error) {reload();return;}
    status();
  };
  G.off=[bus.on('run',changed),bus.on('auto',changed),R.world.subscribe(changed)];
  roster();
  back.showModal();
  $('#gd-q',box).focus({preventScroll:true});
  if(!R.world.value || R.world.error)await reload();
  else await snapshot();
}
export function closeGod(){
  if(!G||G.pending)return;
  ++ticket;
  closeReview();
  G.off.forEach(f=>f()); G=null;
  back.close();back.remove();back=box=null;
  (triggerFocus?.isConnected&&triggerFocus!==document.body?triggerFocus:document.getElementById('god'))?.focus({preventScroll:true});
  triggerFocus=null;
}
export const godOpen=()=>!!G;
