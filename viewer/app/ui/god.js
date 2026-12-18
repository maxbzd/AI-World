// «Режим Бога»: вмешательство в мир (POST /api/god). Порт из stats.js в новую дизайн-систему.
import { esc, nf, nd, $, $$, count, plural, ruDate } from '../core/util.js';
import { textMatch } from '../core/translit.js';
import { api, errText } from '../core/api.js';
import { R, bus, invalidate, state as appState } from '../core/store.js';
import { auto, setAuto } from '../core/live.js';
import { CITIES, COUNTRIES, DISTRICTS, LANGS, cityName, countryName, distName, possName, profName } from '../core/dict.js';
import { icon } from './icons.js';
import { toast } from './toast.js';
import { prepareConfirmation } from './god-confirmation.js';

const STATS = [['health', 'Здоровье'], ['energy', 'Энергия'], ['fitness', 'Форма'], ['appearance', 'Внешность'], ['mood', 'Настроение'], ['skill', 'Навык']];
const TRAITS = [['openness', 'Открытость'], ['conscientiousness', 'Добросовестность'], ['extraversion', 'Экстраверсия'], ['agreeableness', 'Доброжелательность'], ['neuroticism', 'Нейротизм']];

const G = { open: false, mode: 'one', one: null, sel: new Set(), residents: [], q: '', cur: null };
let back, box;

const opt = (v, l, sel) => `<option value="${esc(v)}"${sel ? ' selected' : ''}>${esc(l)}</option>`;
const fr = inner => `<div class="fr">${inner}</div>`;
const range = (key, min, max, step, val) => `<input type="range" min="${min}" max="${max}" step="${step}" value="${val}" data-rg="${key}"><output data-out="${key}">${max <= 1 ? nd(val, 2) : Math.round(val)}</output>`;

function opsHtml(D) {
  const mrow = (kind, k, l, min, max, step, val) => fr(`<label><input type="checkbox" data-ck="${kind}:${k}">${l}</label>${range(kind + ':' + k, min, max, step, val)}`);
  const sel = (items, dflt) => (dflt != null && !items.some(([v]) => v === dflt) ? opt(dflt,dflt,true) : '') +
    items.map(([v,l])=>opt(v,l,v===dflt)).join('');
  const lang = D && Object.keys(D.languages || {}).sort()[0] || 'en';
  return `
  <section class="op off" data-op="money"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Наличные</span><small>set_cash / add_cash</small></div><div class="op-b">
    ${fr(`<select class="select" data-f="mode"><option value="add">Добавить / снять</option><option value="set">Установить сумму</option></select><input class="input" type="number" data-f="uah" placeholder="Сумма" step="any"><span class="dim">грн</span>`)}
    <div class="pre"><button class="btn sm" data-pre="add:10000">+10 тыс</button><button class="btn sm" data-pre="add:1000000">+1 млн</button><button class="btn sm" data-pre="add:10000000">+10 млн</button><button class="btn sm danger" data-pre="add:-10000">−10 тыс</button><button class="btn sm danger" data-pre="add:-1000000">−1 млн</button><button class="btn sm danger" data-pre="set:0">обнулить</button></div></div></section>
  <section class="op off" data-op="stats" data-multi><div class="op-h"><span>Показатели тела и навык</span><small>set_stat · 0–100</small></div><div class="op-b">
    ${STATS.map(([k, l]) => mrow('stat', k, l, 0, 100, 1, D ? Math.round((k === 'skill' ? D.skill : D.body?.[k]) ?? 50) : 50)).join('')}</div></section>
  <section class="op off" data-op="traits" data-multi><div class="op-h"><span>Черты характера</span><small>set_trait · 0–1</small></div><div class="op-b">
    ${TRAITS.map(([k, l]) => mrow('trait', k, l, 0, 1, 0.01, D ? D.traits?.[k] ?? 0.5 : 0.5)).join('')}</div></section>
  <section class="op off" data-op="job"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Работа</span><small>set_job</small></div><div class="op-b">
    ${fr(`<label>Профессия</label><input class="input" type="text" data-f="prof" placeholder="например: software_developer" value="${esc(D?.profession || '')}">`)}
    ${fr(`<label>Зарплата</label><input class="input" type="number" data-f="wage" value="${esc(D?.wage_uah ?? 30000)}" min="0" step="0.01"><span class="dim">грн/мес</span><label><input type="checkbox" data-f="nojob">уволить</label>`)}</div></section>
  <section class="op off" data-op="move"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Переезд</span><small>move_city</small></div><div class="op-b">
    ${fr(`<label>Город</label><select class="select" data-f="city">${sel(CITIES.map(c => [c[0], `${c[1]} · ${countryName(c[2])}`]), D?.city ?? 'berlin')}</select><select class="select" data-f="district">${sel(DISTRICTS, D?.district ?? 'pecherskyi')}</select>`)}</div></section>
  <section class="op off" data-op="citizen"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Гражданство</span><small>set_citizenship</small></div><div class="op-b">
    ${fr(`<label>Страна</label><select class="select" data-f="country">${sel(COUNTRIES.map(c => [c[0], c[1]]), D?.citizenship || 'DE')}</select>`)}</div></section>
  <section class="op off" data-op="permit"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Вид на жительство</span><small>grant_permit / clear_permit</small></div><div class="op-b">
    ${fr(`<select class="select" data-f="pmode"><option value="grant">Выдать ВНЖ</option><option value="clear">Отозвать ВНЖ</option></select><select class="select" data-f="country">${sel(COUNTRIES.map(c => [c[0], c[1]]), 'DE')}</select>`)}
    ${fr(`<label>Срок, лет</label><input class="input" type="number" data-f="years" value="5" min="1" max="50" step="any" style="width:90px"><label><input type="checkbox" data-f="work" checked>можно работать</label>`)}</div></section>
  <section class="op off" data-op="relation"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Отношения</span><small>set_relation</small></div><div class="op-b">
    ${fr(`<label>С кем</label><select class="select" data-f="with"><option value="">— выберите —</option>${G.residents.filter(r => r.id !== D?.id).map(r => opt(r.id, r.name)).join('')}</select>`)}
    ${fr(`<label>Близость</label>${range('rel', -1, 1, 0.01, 0.5)}`)}</div></section>
  <section class="op off" data-op="item"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Подарить вещь</span><small>give_item</small></div><div class="op-b">
    ${fr(`<label>Категория</label><input class="input" type="text" data-f="cat" placeholder="smartphone, laptop, car…" value="smartphone"><select class="select" data-f="tier" style="width:auto"><option value="budget">эконом</option><option value="standard" selected>стандарт</option><option value="premium">премиум</option></select>`)}</div></section>
  <section class="op off" data-op="misc"><div class="op-h"><span>Прочее</span><small>подписчики · язык · возраст · жильё · имя</small></div><div class="op-b">
    ${fr(`<label><input type="checkbox" data-ck="followers">Подписчики</label><input class="input" type="number" data-f="followers" value="${esc(D?.followers ?? 10000)}" min="0" max="4294967295" step="1">`)}
    ${fr(`<label><input type="checkbox" data-ck="lang">Язык</label><select class="select" data-f="lang">${sel(LANGS, lang)}</select>${range('lang', 0, 1, 0.01, D ? D.languages?.[lang] ?? 0 : 0.8)}`)}
    ${fr(`<label><input type="checkbox" data-ck="age">Возраст, лет</label><input class="input" type="number" data-f="age" value="${D?.age ?? 30}" min="0" max="120" style="width:90px">`)}
    ${fr(`<label><input type="checkbox" data-ck="home">Жильё</label><select class="select" data-f="home">${sel([['true','есть своё'],['false','нет своего']],String(D?.owns_home ?? true))}</select>`)}
    ${fr(`<label><input type="checkbox" data-ck="rename">Переименовать</label><input class="input" type="text" data-f="rename" value="${esc(D?.name || '')}" placeholder="новое имя">`)}</div></section>
  <section class="op off" data-op="life"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Жизнь и смерть</span><small>kill / revive</small></div><div class="op-b">
    ${fr(`<select class="select" data-f="life"><option value="kill">Убить</option><option value="revive">Воскресить</option></select><span class="dim">Влияет на жителя симуляции</span>`)}</div></section>
  <section class="op off" data-op="meeting"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Устроить встречу</span><small>2–12 человек</small></div><div class="op-b">
    ${fr(`<textarea class="input" data-f="meeting" maxlength="900" placeholder="Выберите группу и опишите общее событие…"></textarea>`)}</div></section>
  <section class="op off" data-op="stipend"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Ежемесячная выплата</span><small>₴ на человека</small></div><div class="op-b">
    ${fr(`<input type="number" class="input" data-f="stipend" min="0" max="1000000" value="${esc(D ? D.stipend ?? 0 : 2000)}"><small>0 — отменить выплату</small>`)}</div></section>
  <section class="op off" data-op="shock"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Финансовый кризис</span><small>Потеря наличных, %</small></div><div class="op-b">
    ${fr(range('shock',1,100,1,15))}</div></section>
  <section class="op off" data-op="memory"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Долгая память</span><small>Личный опыт</small></div><div class="op-b">
    ${fr(`<textarea class="input" data-f="memory" maxlength="1400" placeholder="Что запомнит каждый выбранный житель? Например, встречу в кафе или чужой секрет."></textarea>`)}</div></section>
  <section class="op off" data-op="attention"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Частота плановых решений ИИ</span></div><div class="op-b">
    ${fr(`<select class="select" data-f="attention">${D && D.attention==null ? '<option value="" selected disabled>По правилам мира</option>':''}${sel([['1','Каждую неделю'],['2','Раз в две недели'],['4','Раз в четыре недели'],['0','Местная логика решений']],D?.attention==null ? null : String(D.attention))}</select>`)}</div></section>
  <section class="op off" data-op="whisper"><div class="op-h"><input type="checkbox" class="en" aria-label="Включить"><span>Внутренний голос</span><small>whisper</small></div><div class="op-b">
    ${fr(`<textarea class="input" data-f="whisper" placeholder="Сообщение, которое человек услышит в голове. Как ответить, решит житель."></textarea>`)}</div></section>`;
}

function capture() {
  const o = { ops: {}, note: $('#gd-note', box)?.value || '' };
  $$('.op', box).forEach(s => {
    o.ops[s.dataset.op] = { on: s.classList.contains('on'), f: Object.fromEntries($$('[data-f],[data-rg],[data-ck],.en', s).map(x => [x.dataset.f ? 'f:' + x.dataset.f : x.dataset.rg ? 'r:' + x.dataset.rg : x.dataset.ck ? 'c:' + x.dataset.ck : 'en', x.type === 'checkbox' ? x.checked : x.value])) };
  });
  return o;
}
function restore(o) {
  if ($('#gd-note', box)) $('#gd-note', box).value = o.note || '';
  $$('.op', box).forEach(s => {
    const v = o.ops[s.dataset.op]; if (!v || !v.on) return;
    s.classList.toggle('on', v.on); s.classList.toggle('off', !v.on);
    $$('[data-f],[data-rg],[data-ck],.en', s).forEach(x => {
      const k = x.dataset.f ? 'f:' + x.dataset.f : x.dataset.rg ? 'r:' + x.dataset.rg : x.dataset.ck ? 'c:' + x.dataset.ck : 'en';
      if (!(k in v.f)) return;
      if (x.type === 'checkbox') x.checked = v.f[k]; else { if (x.tagName === 'SELECT' && ![...x.options].some(op => op.value === v.f[k])) return; x.value = v.f[k]; }
      if (x.dataset.rg) { const out = $(`[data-out="${x.dataset.rg}"]`, s); if (out) out.value = out.textContent = Number(x.max) <= 1 ? nd(x.value, 2) : Math.round(x.value); }
    });
  });
}
const CATALOG = [
 ['money','Кошелёк','Ресурсы','Наличные, не банковский вклад','coin'],
 ['job','Работа','Ресурсы','Профессия и оплата','business'],
 ['item','Подарок','Ресурсы','Новая вещь в имуществе','star'],
 ['stipend','Выплата','Ресурсы','Регулярная поддержка','refresh'],
 ['stats','Тело и навык','Человек','Запас сил, здоровье и мастерство','heart'],
 ['traits','Характер','Человек','Черты личности','mind'],
 ['misc','Личные данные','Человек','Возраст, жильё, язык, имя','user'],
 ['relation','Отношение','Связи','Близость к конкретному человеку','link'],
 ['meeting','Встреча','Связи','Воспоминание для группы','people'],
 ['memory','Воспоминание','Связи','Запись в личной памяти','book'],
 ['whisper','Внутренний голос','Связи','Сообщение, не приказ','comment'],
 ['move','Переезд','Город','Город проживания и район','pin'],
 ['citizen','Гражданство','Город','Страна гражданства','world'],
 ['permit','Вид на жительство','Город','Разрешение и право на работу','shield'],
 ['attention','Частота решений ИИ','Мир','Когда идут плановые запросы','clock'],
 ['shock','Финансовый кризис','Мир','Потеря части наличных','alert'],
 ['life','Жизнь и смерть','Мир','Жизненный статус симуляции','skull'],
];
const DOMAINS=['Все',...new Set(CATALOG.map(c=>c[2]))];
const readyPreview = { active:false, request:null, error:'', hint:'', uncertain:false };
let triggerFocus, review, sourceVersion, generation=0;
const entities=()=>G.mode==='all'?G.residents.filter(r=>r.alive):
 G.mode==='one'?G.residents.filter(r=>r.id===G.one):G.residents.filter(r=>G.sel.has(r.id));
const targetCount=()=>entities().length;
const searchList=()=>{
 const q=G.q.trim();
 const id=/^(?:[№#]\s*)?(\d+)$/.exec(q)?.[1]?.replace(/^0+(?=\d)/,'');
 return G.residents.filter(r=>!q || (id!==undefined ? String(r.id)===id : textMatch(q,r.name+' '+cityName(r.city))))
};
const targetKey=()=>G.mode==='all'?'all':entities().map(r=>r.id);
const rsContent=r=>`<span class="gw-portrait" style="--tint:${(r.id*137)%360}">${esc(r.name.split(/\s+/).slice(0,2).map(w=>w[0]||'').join('').toUpperCase())}</span><span class="gw-who"><b>${esc(r.name)}</b><small>${esc(cityName(r.city))} · № ${r.id}${r.alive?'':' · умер'}</small></span>`;

function renderGod(keep) {
  const chosen=entities(), current=chosen.length===1?chosen[0]:null;
  // One atomic /world response provides both values and god_context. No late
  // dossier response can paint another person's fields onto this draft.
  const nextTargets=JSON.stringify([G.mode,chosen.map(r=>r.id)]);
  if(nextTargets!==G.targets)keep=false;
  G.targets=nextTargets;G.cur=current;
  const snap=keep&&$('.gd-ops',box)?capture():null,old=keep&&box.contains(document.activeElement)?captureFocus():null;
  const panes=['.gd-list','.gd-ops','.gw-ledger'],scrolls=snap&&panes.map(q=>$(q,box)?.scrollTop||0);
  const aliveN=G.residents.filter(r=>r.alive).length;
  const q=G.q, one=G.residents.find(r=>r.id===G.one);
  const list=searchList();
  box.innerHTML=`
   <header class="gw-head">
      <span class="gw-seal" aria-hidden="true">${icon('bolt')}</span>
      <div class="gw-heading"><span class="gw-kicker">AI WORLD　/　РЕЖИМ БОГА</span><h2 id="gw-title">Вмешательство</h2></div>
      <div class="gw-head-note">Изменить условия жизни.<br>Не выбирать поступки за жителя.</div>
      <div class="gw-clock" hidden><b></b><span></span></div>
      <button type="button" class="gw-icon-close" data-gact="close" aria-label="Закрыть редактор">${icon('close')}</button>
   </header>
   <div class="gw-body">
    <section class="gd-tg" aria-labelledby="gw-people">
     <div class="gw-step">01　 ЦЕЛЬ</div><h3 id="gw-people">Кого затронет</h3>
     <fieldset class="gd-mode"><legend class="gw-vis">Режим выборки</legend>
       <label class="${!one?'dis':''}"><input type="radio" name="gm" value="one" ${!one?'disabled':''} ${G.mode==='one'?'checked':''}><span>${one?'Этот житель':'Один житель'}</span></label>
       <label><input type="radio" name="gm" value="sel" ${G.mode==='sel'?'checked':''}><span>Выборочно</span></label>
       <label><input type="radio" name="gm" value="all" ${G.mode==='all'?'checked':''}><span>Все живые <b>${nf(aliveN)}</b></span></label>
     </fieldset>
     ${G.mode==='sel'?`<label class="gw-search">${icon('search')}<input class="input" id="gd-q" placeholder="Имя, город или №" aria-label="Поиск жителей" value="${esc(q)}"></label>
       <div class="gd-tl"><button class="btn sm" data-gact="selall" ${list.length?'':'disabled'}>Выбрать найденных</button><button class="btn sm" data-gact="selnone">Снять выбор</button></div>
       <div class="gd-list" id="gw-roster">${list.map(r=>`<label class="gw-target" ${r.alive?'':'data-dead'}><input type="checkbox" data-sel="${r.id}" ${G.sel.has(r.id)?'checked':''}>${rsContent(r)}</label>`).join('')||'<div class="gw-empty-list">Нет совпадений. Измените запрос.</div>'}</div>`:
       G.mode==='one'?`<div class="gw-one"><span>ВЫБРАНО ИЗ ДОСЬЕ</span><div>${one?rsContent(one):''}</div></div>`:
       `<div class="gw-all"><span class="gw-all-mark" aria-hidden="true">${icon('world')}</span><b>${nf(aliveN)}</b><small>живых в мире</small><p>Умершие не входят в группу. Для воскрешения выберите жителей поимённо.</p></div>`}
     <div class="gd-cnt" id="gd-cnt"></div>
    </section>
    <section class="gd-ops" aria-labelledby="gw-actions-title">
      <div class="gw-actions-head"><div class="gw-step">02　 УСЛОВИЯ</div><h3 id="gw-actions-title">Что изменить</h3></div>
      <div class="gw-palette">
       <div class="gw-domains" role="group" aria-label="Группы изменений">${DOMAINS.map((d,i)=>`<button data-gact="domain" data-domain="${i}" aria-pressed="${G.domain===i}">${esc(d)}</button>`).join('')}</div>
       <div class="gw-card-grid">${CATALOG.map(([k,label,domain,sub,m])=>`<button class="gw-tile" data-gact="op" data-key="${k}" aria-describedby="gw-help-${k}" ${(G.domain&&DOMAINS[G.domain]!==domain)?'hidden':''}>
        <span aria-hidden="true" class="gw-glyph">${icon(m)}</span><span><b>${esc(label)}</b><small id="gw-help-${k}">${esc(sub)}</small></span><i aria-hidden="true"></i></button>`).join('')}</div>
      </div>
      <div class="gw-editor"><button class="gw-backlink" data-gact="ops-back">‹　Все изменения</button>${opsHtml(G.cur)}</div>
    </section>
    <section class="gw-ledger" aria-labelledby="gw-preview">
      <div class="gw-step">03　 ПОСЛЕДСТВИЯ</div><h3 id="gw-preview">Черновик</h3>
      <div class="gw-plan"></div><div class="gw-validation" aria-live="polite"></div>
      <label class="gw-editor-note">Заметка в историю<textarea id="gd-note" maxlength="300" placeholder="Необязательно"></textarea></label>
      <small class="gw-ledger-foot">До подтверждения это черновик. Применённые изменения попадут в историю.</small>
    </section>
   </div>
   <footer class="gw-footer"><div class="gw-status" id="gw-status" role="status"></div>
    <button class="btn" data-gact="close">Отмена</button><button class="btn primary" aria-describedby="gw-status" id="gd-go" data-gact="apply">К подтверждению</button></footer>`;
  const panel=$('.gw-editor',box);
  panel.inert=!chosen.length;
  if(current){
    const detail=document.createElement('p');
    detail.className='gw-current';detail.dataset.resident=String(current.id);
    detail.textContent=current.name+' · наличные сейчас: '+uah(current.cash_uah);
    panel.prepend(detail);
  }
  if(snap)restore(snap);
  decorateForm();bind();paintSkill(false,false);update();
  if(scrolls)panes.forEach((q,i)=>{const el=$(q,box);if(el)el.scrollTop=scrolls[i]});
  if(old)restoreFocus(old);
}
function captureFocus(){
 const e=document.activeElement;
 if(e.id)return { id:e.id, pos:e.selectionStart };
 const sel=e.dataset.sel, act=e.dataset.gact, mode=e.name==='gm'?e.value:null;
 if(sel||mode||act)return {sel,mode,act,domain:e.dataset.domain,key:e.dataset.key};
 const op=e.closest('[data-op]')?.dataset.op;
 if(op)return {op,f:e.dataset.f,rg:e.dataset.rg,c:e.dataset.ck,en:e.classList.contains('en')};
 return null
}
function restoreFocus(old){
 if(!old||!box)return;
 let el;
 if(old.id)el=$('#'+CSS.escape(old.id),box);
 else if(old.sel)el=$('[data-sel="'+old.sel+'"]',box);
 else if(old.mode)el=$('[name=gm][value="'+old.mode+'"]',box);
 else if(old.act)el=$('[data-gact="'+old.act+'"]'+(old.domain?'[data-domain="'+old.domain+'"]':old.key?'[data-key="'+old.key+'"]':''),box);
 else if(old.op) {
   const p=$('[data-op="'+old.op+'"]',box);
   el=p&&$(old.f?'[data-f="'+old.f+'"]':old.rg?'[data-rg="'+old.rg+'"]':old.c?'[data-ck="'+old.c+'"]':old.en?'.en':'.op-h button',p);
 }
 if(el?.isConnected&&!el.disabled&&!el.closest('[hidden]')){el.focus({preventScroll:true});if(typeof old.pos==='number')el.setSelectionRange?.(old.pos,old.pos)}
}
function decorateForm(){
 const common={
   mode:'Как изменить наличные',uah:'Сумма в гривнах',prof:'Профессия',wage:'Зарплата в месяц',nojob:'Оставить без работы',
   city:'Новый город',district:'Новый район',country:'Страна',pmode:'Действие с ВНЖ',years:'Срок в годах',work:'ВНЖ даёт право работать',
   with:'К кому изменить отношение',cat:'Категория вещи',tier:'Качество вещи',followers:'Количество подписчиков',lang:'Язык',age:'Возраст в годах',
   home:'Собственное жильё',rename:'Новое имя',life:'Изменение жизненного статуса',meeting:'Что произошло на встрече',
   stipend:'Ежемесячная выплата в гривнах',memory:'Текст воспоминания',attention:'Интервал запросов',whisper:'Текст внутреннего голоса'
 };
 for(const [key,label,group,sub] of CATALOG){
   const s=$('[data-op="'+key+'"]',box),hd=$('.op-h',s),mark=$('small',hd);
   if(mark)mark.textContent=sub;
   hd.querySelector('span').textContent=label;
   const enable=$('.en',s);
   if(enable){
      const arm=document.createElement('label');arm.className='gw-arm';
      enable.setAttribute('aria-label','Добавить в черновик: '+label);
      arm.append(enable);
      arm.insertAdjacentHTML('beforeend','<span aria-hidden="true" class="gw-arm-off">Добавить в черновик</span><span aria-hidden="true" class="gw-arm-on">В черновике</span>');
      hd.append(arm)
   }
   for(const e of $$('[data-f],[data-rg]',s)){
     const code=e.dataset.rg?.split(':').at(-1);
     const caption=common[e.dataset.f]||Object.fromEntries([...STATS,...TRAITS])[code]||
       (code==='rel'?'Близость':code==='shock'?'Процент потери наличных':code==='lang'?'Владение языком':label);
     if(!e.closest('label')||e.type==='range')e.setAttribute('aria-label',caption);
   }
   const note=document.createElement('p');note.className='gw-op-note';
   note.textContent=({money:'Ввод суммы или быстрый выбор добавляет операцию в черновик. Вклады не меняются.',
     life:'Это жизненный статус жителя симуляции. Без подтверждения он не изменится.',
     relation:'Меняется отношение выбранных жителей к указанному человеку, не обратное.',
     meeting:'Нужны от двух до двенадцати живых участников.',
     whisper:'Сообщение попадёт к жителю. Его реакция не задана.',
     move:'Переезд прекращает прежнее трудоустройство.',
     attention:'Настройка плановых запросов, не обещание цены или расхода.'})[key]||'Измените значение. Перед отправкой проверьте, что включено в черновик.';
   s.append(note);
 }
}
function paintSkill(focus,unfold=true){
 const key=G.focusOp;
 $('.gw-palette',box).hidden=Boolean(key);
 $('.gw-editor',box).hidden=!key;
 for(const s of $$('[data-op]',box)){
    const open=s.dataset.op===key;s.hidden=!open;
    if(open&&unfold){
      s.classList.remove('gw-in');void s.offsetWidth;s.classList.add('gw-in')
    }
 }
 if(focus){
   const pane=$('.gd-ops',box);
   if(key){
      pane.scrollTop=0;
      $('.gw-backlink',box).focus({preventScroll:true});
   }else {
      pane.scrollTop=G.paletteScroll||0;
      const target=$('.gw-tile[data-key="'+(G.lastOp||CATALOG[0][0])+'"]:not([hidden])',box)||
                   $('.gw-domains [aria-pressed=true]',box);
      target?.focus({preventScroll:true});
   }
 }
}
function patchTargets(){
 const list=searchList(),n=targetCount(),seen=list.reduce((sum,r)=>sum+Number(G.sel.has(r.id)),0);
 const cnt=$('#gd-cnt',box),all=G.mode==='all',outside=G.mode==='sel'?Math.max(0,n-seen):0;
 cnt.innerHTML=`<b>${nf(n)}</b> ${plural(n,'житель','жителя','жителей')}${all?' · только живые':''}${outside?`<small>${nf(outside)} выбрано вне текущего поиска</small>`:''}`;
 const remove=$('[data-gact=selnone]',box),add=$('[data-gact=selall]',box);
 if(remove)remove.disabled=!G.sel.size;
 if(add)add.disabled=!list.some(r=>!G.sel.has(r.id));
}
function showDomain(index){
 G.domain=index;
 $$('.gw-domains [data-domain]',box).forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.domain)===index)));
 $$('.gw-tile',box).forEach((b,i)=>b.hidden=index!==0&&CATALOG[i][2]!==DOMAINS[index]);
}
function opState(){
 const mapped=new Set($$('.op.on',box).map(e=>e.dataset.op));
 $$('.gw-tile',box).forEach(t=>{
   const on=mapped.has(t.dataset.key);t.classList.toggle('gw-armed',on);
   const label=CATALOG.find(x=>x[0]===t.dataset.key)[1];t.setAttribute('aria-label',label+(on?' · в черновике':''))
 });
 return mapped
}
function cashMinor(amount){
 const n=Number(amount),m=Math.round(Math.abs(n)*100);
 if(!Number.isFinite(n)||!Number.isSafeInteger(m))return null;
 return BigInt(m)*(n<0?-1n:1n)
}
const units=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2});
const uah=v=>units.format(v)+' ₴';
function signed(v){return (v>0?'+':v<0?'−':'')+uah(Math.abs(v))}
function minorText(m){
 const x=m<0n?-m:m,rest=x%100n;
 return (m<0n?'−':m>0n?'+':'')+new Intl.NumberFormat('ru-RU').format(x/100n)+(rest?','+String(rest).padStart(2,'0'):'')+' ₴'
}
function describe(ops,people){
 const known=new Map(people.map(r=>[r.id,r.cash_uah==null?null:cashMinor(r.cash_uah)]));
 const stats=Object.fromEntries(STATS),traits=Object.fromEntries(TRAITS),lang=l=>LANGS.find(([k])=>k===l)?.[1]||l,
        terms=n=>({0:'Только местная логика решений',1:'Раз в неделю',2:'Раз в две недели',4:'Раз в четыре недели'})[n]||String(n);
 const advise=(key,title,sub,cl='')=>({key,title,sub,cl});
 const name=id=>G.residents.find(p=>p.id===id)?.name||'№ '+id;
 return ops.map(o=>{
   switch(o.op){
    case 'add_cash':case 'set_cash':case 'shock':{
      let change=0n, complete=known.size>0;
      const input=cashMinor(o.uah||0);
      for(const [id,before] of known){
        const after=o.op==='set_cash'?input:before==null||input==null?null:
          o.op==='add_cash'?before+input:before-(before>0n?before*BigInt(o.percent)/100n:0n);
        known.set(id,after);if(before!=null&&after!=null)change+=after-before;else complete=false;
      }
      const hint=complete?'По загруженному миру · '+minorText(change)+' наличных суммарно':'Итог зависит от остатков наличных.';
      if(o.op==='shock')return advise('shock','Кризис · −'+o.percent+'% положительных наличных',hint+' Вклады не затронуты.','risk');
      if(o.op==='set_cash')return advise('money','Наличные · '+uah(o.uah)+' каждому',hint,o.uah===0?'risk':'');
      return advise('money','Наличные · '+signed(o.uah)+' каждому',hint,o.uah<0?'risk':'');
    }
    case 'set_stat':return advise('stats',(stats[o.stat]||o.stat)+' · '+o.value+' / 100','Установить показатель');
    case 'set_trait':return advise('traits',(traits[o.name]||o.name)+' · '+units.format(o.value*100)+'%','Установить черту характера');
    case 'set_job':return advise('job',o.profession?'Работа · '+profName(o.profession):'Оставить без работы',o.profession?'Ставка '+uah(o.wage_uah)+' в месяц. Прежнее место работы оставят.':'Оклад сброшен. Прежнее место работы оставят.');
    case 'move_city':return advise('move','Переезд · '+cityName(o.city), (o.city==='kyiv'?distName(o.district)+'. ':'')+'Текущее трудоустройство прекращается.');
    case 'set_citizenship':return advise('citizen','Гражданство · '+countryName(o.country),'Действующий ВНЖ и гостевой срок сбросятся.');
    case 'grant_permit':return advise('permit','Выдать ВНЖ · '+countryName(o.country),(Number.isInteger(o.years)?count(o.years,'год','года','лет'):o.years.toLocaleString('ru-RU',{maximumFractionDigits:20})+' года')+' · '+(o.allows_work?'можно работать':'без права работы'));
    case 'clear_permit':return advise('permit','Отозвать ВНЖ','Меняется разрешение, не город проживания.');
    case 'set_relation':return advise('relation','Отношение к '+name(o.with),'Близость: '+units.format(o.value)+'. Обратное отношение не меняется.');
    case 'give_item':return advise('item','Подарок · '+possName(o.category),'Качество: '+({budget:'эконом',standard:'стандарт',premium:'премиум'}[o.tier]||o.tier)+'. Без списания наличных.');
    case 'set_followers':return advise('misc','Подписчики · '+nf(o.n),'Установить численность аудитории');
    case 'set_language':return advise('misc','Язык · '+lang(o.lang),'Владение: '+units.format(o.value*100)+'%');
    case 'set_age':return advise('misc','Возраст · '+count(o.years,'год','года','лет'),'Установить возраст');
    case 'set_owns_home':return advise('misc','Собственное жильё · '+(o.value?'есть':'нет'),'Изменится статус, не район.');
    case 'rename':return advise('misc','Новое имя · '+o.name,'Идентификатор, связи и записи остаются.');
    case 'kill':return advise('life','Смерть в симуляции','Обязательства этого жителя завершаются.','risk');
    case 'revive':return advise('life','Воскрешение','Житель снова жив; здоровье будет не ниже 40.','risk');
    case 'stipend':return advise('stipend',o.uah?'Выплата · '+uah(o.uah)+' в месяц каждому':'Отменить ежемесячную выплату',o.uah?uah(people.length*o.uah)+' в месяц на этот состав.':'Наличные сейчас не меняются.');
    case 'meeting':return advise('meeting','Общая встреча · '+nf(people.length)+' чел.',o.text);
    case 'memory':return advise('memory','Добавить в личную память',o.text);
    case 'attention':return advise('attention','Плановые решения · '+terms(o.weeks),'Фактические расходы зависят от событий и настроек модели.');
    case 'whisper':return advise('whisper','Отправить внутренний голос',o.text);
    default:return advise('misc','Изменение условий','')
   }
 });
}
function update(){
 if(!box)return;
 patchTargets();
 $$('.op',box).forEach(s=>{
   if(s.hasAttribute('data-multi')||s.dataset.op==='misc'){
      const any=$$('[data-ck]',s).some(c=>c.checked);s.classList.toggle('on',any);s.classList.toggle('off',!any)
   }
 });
 const mapped=opState(),p=entities(),n=p.length;
 let ops=[],validation='';
 try{ops=collect()}catch(e){validation=e.message}
 const l=$('.gw-plan',box),a=$('.gw-validation',box),go=$('#gd-go',box);
 const rows=describe(ops,p);
 l.innerHTML=`<div class="gw-extent"><b>${nf(n)}</b><span>${plural(n,'житель','жителя','жителей')}</span><b>${nf(ops.length)}</b><span>${plural(ops.length,'операция','операции','операций')}</span></div>`+
   (rows.length?`<ol>${rows.map(({key,title,sub,cl},i)=>`<li class="${cl}"><button data-gact="op" data-key="${key}" aria-label="Редактировать операцию: ${esc(title)}"><span>${i+1}.</span><span><b>${esc(title)}</b><small>${esc(sub)}</small></span></button></li>`).join('')}</ol>`:
    `<p class="gw-plan-empty">${mapped.size?'Заполните включённые поля.':
       G.focusOp?'Измените значение или добавьте выставленное в черновик.':'Откройте любое изменение. Здесь появится его эффект.'}</p>`);
 const clash=validation||(n>5000?'Сервер принимает не больше 5000 целей за одно вмешательство. Выберите группу.':'');
 a.textContent=clash;
 if(paintClock(go))return;
 const wasFocused=go===document.activeElement;
 go.disabled=readyPreview.active||!n||!ops.length||Boolean(clash);
 if(wasFocused&&go.disabled&&!readyPreview.active){
   ($('#gd-q',box)||$('.gw-tile:not([hidden])',box)||$('.gw-icon-close',box)).focus({preventScroll:true})
 }
 go.textContent=readyPreview.active?'Подготовка…':'К подтверждению';
 const status=$('#gw-status',box);
 status.dataset.tone=readyPreview.error?'error':'normal';
 status.textContent=readyPreview.error||readyPreview.hint||
   (n?(ops.length?`${nf(n)} чел. · ${count(ops.length,'операция','операции','операций')}`:'Выберите изменение'): 'Сначала выберите жителей');
}
function bind(){
 box.onclick=e=>{
   if(e.currentTarget!==box||!box?.isConnected)return;
   const pre=e.target.closest('[data-pre]');
   if(pre){const s=pre.closest('.op'),[m,v]=pre.dataset.pre.split(':');$('[data-f=mode]',s).value=m;$('[data-f=uah]',s).value=v;setOn(s,true);update();return}
   const a=e.target.closest('[data-gact]');
   if(a){
    const action=a.dataset.gact;
    if(action==='close')closeGod();
    else if(action==='apply')void apply();
    else if(action==='domain'){showDomain(Number(a.dataset.domain));$('.gd-ops',box).scrollTop=0}
    else if(action==='op'){
      if(!G.focusOp)G.paletteScroll=$('.gd-ops',box).scrollTop;
      G.focusOp=G.lastOp=a.dataset.key;paintSkill(true);update()
    }
    else if(action==='ops-back'){G.focusOp=null;paintSkill(true,false);update()}
    else if(action==='selall'){searchList().forEach(r=>G.sel.add(r.id));renderGod(true);if($('#gd-q',box))$('#gd-q',box).focus({preventScroll:true})}
    else if(action==='selnone'){G.sel.clear();renderGod(true);if($('#gd-q',box))$('#gd-q',box).focus({preventScroll:true})}
    return
   }
 };
 box.onchange=e=>{
   const t=e.target;
   if(t.name==='gm'){G.mode=t.value;renderGod(true);return}
   if(t.dataset.sel){const id=Number(t.dataset.sel);t.checked?G.sel.add(id):G.sel.delete(id);renderGod(true);return}
   const s=t.closest('.op');if(!s)return;
   if(t.classList.contains('en'))setOn(s,t.checked);
   else if(!t.dataset.ck&&!s.hasAttribute('data-multi')&&s.dataset.op!=='misc'&&$('.en',s))setOn(s,true);
   if(t.dataset.f==='city')syncDistrict(s);
   if(t.dataset.f==='lang'&&G.cur){const v=G.cur.languages?.[t.value]??0,r=$('[data-rg=lang]',s);r.value=v;$('[data-out=lang]',s).textContent=nd(v,2)}
   update()
 };
 box.oninput=e=>{
   const t=e.target;
   if(t.id==='gd-q'){
     const pos=t.selectionStart;G.q=t.value;renderGod(true);
     const n=$('#gd-q',box);n.focus({preventScroll:true});n.setSelectionRange(pos,pos);$('.gd-list',box).scrollTop=0;return
   }
   if(t.dataset.rg){
     const out=$('[data-out="'+t.dataset.rg+'"]',box);if(out)out.textContent=Number(t.max)<=1?nd(t.value,2):Math.round(t.value);
     const s=t.closest('.op');
     if(s.hasAttribute('data-multi')||s.dataset.op==='misc'){
       const c=$('[data-ck="'+t.dataset.rg+'"]',s);if(c)c.checked=true
     }else setOn(s,true)
   }else if(t.dataset.f){
     const s=t.closest('.op');
     if(s.dataset.op==='misc'){const c=$('[data-ck="'+t.dataset.f+'"]',s);if(c)c.checked=true}
     else if($('.en',s))setOn(s,true)
   }
   update()
 };
 syncDistrict($('.op[data-op=move]',box))
}

function setOn(s, on) { s.classList.toggle('on', on); s.classList.toggle('off', !on); const en = $('.en', s); if (en) en.checked = on; }
function syncDistrict(s) {
  const city = $('[data-f=city]', s), dist = $('[data-f=district]', s); if (!city || !dist) return;
  dist.style.display = city.value === 'kyiv' ? '' : 'none';
}
function collect() {
  const ops = [], root = box, S = k => $(`.op[data-op=${k}]`, root), on = k => S(k)?.classList.contains('on');
  const need = (cond, msg) => { if (!cond) throw new Error(msg); };
  // Only active inputs are required. A missing value must never become a zero or a default year.
  const numeric = (section, key, message, valid = () => true) => {
    const field = $(`[data-f="${key}"]`, section), value = field.valueAsNumber;
    need(Number.isFinite(value) && field.validity.valid && valid(value), message);
    return value;
  };
  if (on('money')) { const s = S('money'), field=$('[data-f=uah]', s), v = Number(field.value); need(field.value.trim()&&cashMinor(v)!==null&&Number(v.toFixed(2))===v, 'Наличные: укажите сумму с точностью до копейки. Ноль укажите явно.'); ops.push($('[data-f=mode]', s).value === 'set' ? { op: 'set_cash', uah: v } : { op: 'add_cash', uah: v }); }
  const sS = S('stats'); $$('[data-ck^="stat:"]', sS).forEach(c => { if (c.checked) ops.push({ op: 'set_stat', stat: c.dataset.ck.slice(5), value: Number($(`[data-rg="${c.dataset.ck}"]`, sS).value) }); });
  const tS = S('traits'); $$('[data-ck^="trait:"]', tS).forEach(c => { if (c.checked) ops.push({ op: 'set_trait', name: c.dataset.ck.slice(6), value: Number($(`[data-rg="${c.dataset.ck}"]`, tS).value) }); });
  if (on('job')) { const s = S('job'), nojob = $('[data-f=nojob]', s).checked, p = $('[data-f=prof]', s).value.trim(); need(nojob || p, 'Работа: укажите профессию или «уволить»'); ops.push({ op: 'set_job', profession: nojob ? null : p, wage_uah: nojob ? 0 : numeric(s, 'wage', 'Работа: укажите неотрицательную зарплату с точностью до копейки.', v => cashMinor(v) !== null && Number(v.toFixed(2)) === v) }); }
  if (on('move')) { const s = S('move'), c = $('[data-f=city]', s).value; ops.push({ op: 'move_city', city: c, district: c === 'kyiv' ? $('[data-f=district]', s).value : c }); }
  if (on('citizen')) ops.push({ op: 'set_citizenship', country: $('[data-f=country]', S('citizen')).value });
  if (on('permit')) { const s = S('permit'); if ($('[data-f=pmode]', s).value === 'clear') ops.push({ op: 'clear_permit' }); else ops.push({ op: 'grant_permit', country: $('[data-f=country]', s).value, years: numeric(s, 'years', 'ВНЖ: укажите срок от 1 до 50 лет.'), allows_work: $('[data-f=work]', s).checked }); }
  if (on('relation')) { const s = S('relation'), w = $('[data-f=with]', s).value; need(w !== '', 'Отношения: выберите, с кем'); ops.push({ op: 'set_relation', with: Number(w), value: Number($('[data-rg=rel]', s).value) }); }
  if (on('item')) { const s = S('item'), c = $('[data-f=cat]', s).value.trim(); need(c, 'Вещь: укажите категорию'); ops.push({ op: 'give_item', category: c, tier: $('[data-f=tier]', s).value }); }
  const m = S('misc'), ck = k => $(`[data-ck=${k}]`, m)?.checked;
  if (ck('followers')) ops.push({ op: 'set_followers', n: numeric(m, 'followers', 'Подписчики: укажите целое число от 0 до 4 294 967 295.', Number.isInteger) });
  if (ck('lang')) ops.push({ op: 'set_language', lang: $('[data-f=lang]', m).value, value: Number($('[data-rg=lang]', m).value) });
  if (ck('age')) ops.push({ op: 'set_age', years: numeric(m, 'age', 'Возраст: укажите целое число от 0 до 120 лет.', Number.isInteger) });
  if (ck('home')) ops.push({ op: 'set_owns_home', value: $('[data-f=home]', m).value === 'true' });
  if (ck('rename')) { const n = $('[data-f=rename]', m).value.trim(); need(n, 'Имя не может быть пустым'); ops.push({ op: 'rename', name: n }); }
  if (on('life')) ops.push({ op: $('[data-f=life]', S('life')).value });
  if(on('shock'))ops.push({op:'shock',percent:+$('[data-rg=shock]',box).value});
  if(on('stipend')){
    const uah=$('[data-f=stipend]',box).valueAsNumber;
    need(Number.isInteger(uah)&&uah>=0&&uah<=1000000,'Проверьте сумму выплаты');
    ops.push({op:'stipend',uah});
  }
  if(on('meeting')){
    const text=$('[data-f=meeting]',box).value.trim();
    need(targetCount()>=2&&targetCount()<=12&&entities().every(r=>r.alive)&&text,'Для встречи выберите от 2 до 12 живых участников и добавьте описание.');
    ops.push({op:'meeting',text});
  }
  if (on('memory')) {
    const text = $('[data-f=memory]',box).value.trim();
    need(text,'Заполните воспоминание');
    ops.push({op:'memory',text});
  }
  if (on('attention')) {const v=$('[data-f=attention]',box).value;need(v!=='','Выберите новую частоту решений.');ops.push({op:'attention',weeks:+v})}
  if (on('whisper')) { const t = $('[data-f=whisper]', S('whisper')).value.trim(); need(t, 'Внутренний голос: введите текст'); ops.push({ op: 'whisper', text: t }); }
  return ops;
}

function ensureTheme(){
 if(document.getElementById('aiw-god-workbench'))return;
 const css=document.createElement('link');
 css.id='aiw-god-workbench';css.rel='stylesheet';css.href=new URL('god-workbench.css',import.meta.url).href;
 document.head.append(css)
}
ensureTheme();
// При входе время идёт как обычно. Отдельная «Пауза» останавливает
// следующие шаги и сверяет данные, не открывая подтверждение.
let hold='', checkTimer, checkSeq=0;
const refreshing=()=>hold==='checking'||hold==='waiting';
const retryNeeded=()=>hold==='failed'||R.world.error||R.world.dirty;
const unstable=()=>auto.on||appState.run.active||refreshing()||retryNeeded()||R.world.loading;
function paintClock(go){
 const clock=$('.gw-clock',box), live=auto.on, running=appState.run.active;
 clock.hidden=!(live||hold||running);
 $('.gw-head-note',box).hidden=!clock.hidden;
 $('b',clock).textContent=live?'Авто · время идёт':running?'Идёт расчёт':hold==='checking'?'Сверка':hold==='failed'?'Нет новых данных':'Авто на паузе';
 $('span',clock).textContent=ruDate(R.world.value?.date);
 go.removeAttribute('aria-keyshortcuts');
 go.removeAttribute('aria-disabled');
 if(readyPreview.active||!unstable())return false;
 const status=$('#gw-status',box), waiting=!live&&(running||refreshing()||R.world.loading);
 status.dataset.tone='normal';
 go.disabled=false;
 if(live){
   go.setAttribute('aria-keyshortcuts','Alt+A');
   go.innerHTML=`${icon('pause')}Поставить на паузу<kbd aria-hidden="true">Alt A</kbd>`;
   status.textContent='Остановите «Авто», чтобы проверить изменения. Черновик останется.';
 }else if(waiting){
   go.setAttribute('aria-disabled','true');
   go.textContent=running?'Шаг завершается…':'Сверяем данные…';
   status.textContent='Можно продолжать редактировать. Ничего не отправлено.';
 }else{
   go.textContent='Повторить сверку';
   status.dataset.tone='error';
   status.textContent='Нет актуальных данных. Черновик остался, изменения не отправлены.';
 }
 return true
}
function checkWorld(){
 const seq=++checkSeq;
 clearTimeout(checkTimer);
 hold=auto.on?'':appState.run.active?'waiting':'checking';
 if(!readyPreview.active)update();
 if(hold!=='checking')return;
 // Ждём отложенного обновления после шага. Запрос, начавшийся до
 // паузы, не считаем сверкой. Выход/новый шаг отменяет только эту сверку.
 checkTimer=setTimeout(async()=>{
   if(R.world.loading)await R.world.load();
   if(seq!==checkSeq)return;
   const fresh=await R.world.load();
   if(seq!==checkSeq)return;
   hold=fresh&&!R.world.dirty?'paused':'failed';
   if(!readyPreview.active)update()
 },400)
}
function staleReview(){
 if(!review||review.dataset.stale)return;
 review.dataset.stale='true';
 const hint=$('.gw-review-hint',review);
 hint.className='gw-review-warning';
 hint.setAttribute('role','alert');
 $('#gw-review-title',review).textContent='Расчёт устарел';
 hint.textContent='Мир обновился. Изменения не отправлены. Проверьте черновик ещё раз.';
 const back=$('[data-confirm=yes]',review);
 back.textContent='Вернуться к черновику';
 back.className='btn primary';
 $('[data-confirm=no]',review).hidden=true;
 back.focus({preventScroll:true})
}
function makeReview(plan){
 return new Promise(resolve=>{
   review=document.createElement('dialog');
   review.className='gw-review';
   review.setAttribute('aria-labelledby','gw-review-title');
   const chosen=plan.people;
   const pending=plan.confirmation?.pending, retry=plan.confirmation?.same;
   const warning=retry?'Нет ответа на это подтверждение. Повтор с прежним кодом не изменит баланс дважды. Расчёт ниже относится только к новой операции.':
     pending?'Предыдущее подтверждение было другим. Проверьте журнал: деньги могли измениться. Новая операция заменит предыдущий код.':
     plan.uncertain?'Ответ на предыдущую попытку не подтверждён. Действия могли записаться. Проверьте историю мира перед повтором.':'';
   const risky=plan.mode==='all'||plan.rows.some(x=>x.cl==='risk');
   const names=chosen.slice(0,8).map(r=>`<span>${esc(r.name)} <small>№ ${r.id}${r.alive?'':' · умер'}</small></span>`).join('');
   review.innerHTML=`<div class="gw-review-content">
    <span class="gw-kicker">AI WORLD　/　ПРОВЕРКА ЧЕРНОВИКА</span><h2 id="gw-review-title">Подтвердить вмешательство?</h2>
    <p>Затронет ${nf(chosen.length)} чел. · ${count(plan.ops.length,'операция','операции','операций')}${plan.mode==='all'?' · все живые':''}.</p>
    <div class="gw-review-targets">${names}${chosen.length>8?`<span>И ещё ${nf(chosen.length-8)}</span>`:''}</div>
    ${warning?`<p class="gw-review-warning" role="note">${esc(warning)}</p>`:''}
    <ol class="gw-review-ops">${plan.rows.map(r=>`<li class="${r.cl}"><b>${esc(r.title)}</b><div>${esc(r.sub)}</div></li>`).join('')}</ol>
    ${plan.note?`<p class="gw-review-note">Заметка: ${esc(plan.note)}</p>`:''}
    <p class="gw-review-hint">Расчёт на ${esc(ruDate(R.world.value?.date))}. Только сервер подтвердит результат.</p>
    ${retry?'<label class="gw-review-warning"><input type="checkbox" data-fresh> Это новая операция. Даже если первая уже записана, изменить баланс ещё раз.</label>':''}
    <div class="gw-review-actions"><button class="btn" data-confirm="no">${pending?'Назад':'Вернуться к черновику'}</button><button class="btn ${risky?'danger':'primary'}" data-confirm="yes">${retry?'Повторить с тем же кодом':pending?'Новая операция':'Применить'}</button></div></div>`;
   const fresh=review.querySelector('[data-fresh]');
   if(fresh)fresh.onchange=()=>{
     if(review.dataset.stale)return;
     plan.fresh=fresh.checked;
     review.querySelector('[data-confirm=yes]').textContent=plan.fresh?'Новая операция':'Повторить с тем же кодом'
   };
   document.body.append(review);
   let finished=false;
   const finish=v=>{
    if(finished)return;finished=true;
    plan.stale=Boolean(review.dataset.stale);
    review.close();review.remove();review=null;resolve(v&&!plan.stale)
   };
   review.addEventListener('click',e=>{
      const action=e.target.closest('[data-confirm]')?.dataset.confirm;
      if(action)finish(action==='yes')
   });
   review.addEventListener('cancel',e=>{e.preventDefault();finish(false)});
   review.addEventListener('keydown',e=>{e.stopPropagation()});
   review.showModal();
   review.querySelector('[data-confirm=no]').focus({preventScroll:true})
 });
}
// Пока ответ ещё не получен, поля inert, а все кнопки выключены.
// Даже если браузер сбросил фокус на body, горячие клавиши игры
// не должны запускать время за модальным окном.
function pendingKeys(e){
 e.stopPropagation();
 const time=e.altKey&&!e.ctrlKey&&!e.metaKey&&
   (['KeyA','Digit1','Digit2','Digit3'].includes(e.code)||['1','2','3'].includes(e.key));
 if(time||e.key==='Tab'||e.key==='Escape'){
   e.preventDefault();
   $('#gw-status',box)?.focus({preventScroll:true})
 }
}
async function apply(){
 if(!G.open||readyPreview.active)return;
 if(auto.on){setAuto(false);return}
 if(appState.run.active||refreshing()||R.world.loading){update();return}
 if(retryNeeded()){checkWorld();return}
 let ops;try{ops=collect()}catch(e){readyPreview.error=e.message;update();return}
 const people=entities(),mode=G.mode;
 if(!people.length||!ops.length||people.length>5000)return;
 const note=$('#gd-note',box).value.trim(),rows=describe(ops,people);
 const targets=targetKey(),plan={people,mode,note,ops,rows,uncertain:readyPreview.uncertain};
 const stamp=R.world.version, ticket=generation;
 readyPreview.active=true;readyPreview.hint='';
 update();
 let accepted=false,success=false;
 try{
   const command={targets,ops};if(note)command.note=note;
   plan.confirmation=await prepareConfirmation(G.scope,R.world.value?.god_context,command);
   if(ticket!==generation)return;
   if(stamp!==R.world.version||unstable()){
     readyPreview.error='Мир обновился. Проверьте состав и расчёт ещё раз.';
     return
   }
   accepted=await makeReview(plan);
   if(ticket!==generation)return;
   if(plan.stale||(accepted&&(unstable()||stamp!==R.world.version))){
      readyPreview.error='Мир обновился. Проверьте состав и расчёт ещё раз.';
      return
   }
   if(!accepted)return;
   const body=plan.confirmation?plan.confirmation.reserve(plan.fresh):command;
   readyPreview.request=body;readyPreview.error='';
   $('.gw-body',box).inert=true;
   box.setAttribute('aria-busy','true');
   $$('.gw-footer button,.gw-head button',box).forEach(b=>b.disabled=true);
   $('#gd-go',box).textContent='Отправлено…';
   const status=$('#gw-status',box);status.dataset.tone='normal';status.textContent='Ждём ответ игры. Повторная отправка заблокирована.';
   window.addEventListener('keydown',pendingKeys,true);
   status.tabIndex=-1;
   status.focus({preventScroll:true});
   const r=await api.god(body);
   if(ticket!==generation)return;
   if(!Number.isInteger(r?.touched)||plan.confirmation&&
     (!r.ok||r.id!==body.confirmation.id||typeof r.replayed!=='boolean'||!Number.isSafeInteger(r.seq))){
     throw new Error('Unrecognized response')
   }
   plan.confirmation?.acknowledge();
   toast.success(r.replayed?'Уже записано. Повторного изменения нет':'Вмешательство применено', `Затронуто: ${count(r.touched,'житель','жителя','жителей')} · ${count(ops.length,'операция','операции','операций')}${r.date?' · '+r.date:''}`);
   success=true;
   invalidate('world','news','stats','rankings','exchange');
   document.dispatchEvent(new CustomEvent('aiw:god-applied',{detail:{targets,ops}}))
 }catch(e){
   if(ticket!==generation)return;
   if(!readyPreview.request){
     readyPreview.error='Ничего не отправлено. '+(e.name==='Error'?e.message:'Не удалось сохранить код. Проверьте доступ к хранилищу браузера.');
     return
   }
   const s=e.status;
   const uncertain=s==null||s===0||s>=500;
   readyPreview.uncertain=readyPreview.uncertain||uncertain;
   if(s===412&&e.body?.code==='stale_god_confirmation'){plan.confirmation?.acknowledge();invalidate('world');}
   readyPreview.error=plan.confirmation&&(s===409||s===412)?e.message:
     plan.confirmation&&uncertain?'Нет подтверждения. Ничего не повторяем автоматически. Для проверки оставьте те же данные и выберите повтор с тем же кодом.':
     s===409?'Мир рассчитывается. Черновик остался. Повторите после расчёта.':
     uncertain?'Ответ об операции не подтверждён. Перед повтором проверьте историю мира.':
     'Не удалось применить: '+errText(e);
   // The draft is still open. Its status line is the single source of feedback;
   // don't leave a global error toast to contradict a later successful retry.
 }finally{
   if(ticket!==generation)return;
   window.removeEventListener('keydown',pendingKeys,true);
   readyPreview.active=false;readyPreview.request=null;
   if(box){
     if(success){closeGod();return}
     box.removeAttribute('aria-busy');
     $('.gw-body',box).inert=false;
     $$('.gw-footer button,.gw-head button',box).forEach(b=>b.disabled=false);
     if(sourceVersion!==R.world.version||accepted&&stamp!==R.world.version){
       syncWorld(R.world.value);
       renderGod(true);
     }else update();
     $('#gd-go',box)?.focus({preventScroll:true})
   }
 }
}
function syncWorld(w){
 G.scope??=w?.god_context?.scope;
 G.residents=(w?.residents||[]).map(r=>({...r,alive:r.alive!==false,nw:r.net_worth_uah}));
 sourceVersion=R.world.version;
}
let off;
export async function openGod(o={}){
 if(G.open||!R.world.value)return;
 ensureTheme();
 hold='';
 const one=o.id??null,ticket=++generation;
 G.scope=R.world.value?.god_context?.scope;
 G.one=one;G.mode=one!=null?'one':o.all?'all':'sel';G.cur=null;
 G.sel=new Set(one==null?[]:[one]);
 G.open=true;G.q='';G.focusOp=null;G.lastOp=null;G.domain=0;G.paletteScroll=0;
 readyPreview.active=false;readyPreview.request=null;readyPreview.error='';readyPreview.hint='';readyPreview.uncertain=false;
 triggerFocus=document.activeElement;
 back=document.createElement('dialog');
 back.className='gw-back';back.setAttribute('aria-labelledby','gw-title');
 box=document.createElement('div');box.className='god gd-workbench';
 back.appendChild(box);document.body.appendChild(back);
 back.addEventListener('mousedown',e=>{if(e.target===back&&!readyPreview.active)closeGod()});
 back.addEventListener('cancel',e=>{e.preventDefault();if(!readyPreview.active)closeGod()});
 back.addEventListener('keydown',e=>{
   e.stopPropagation();
   if(e.altKey&&!e.ctrlKey&&!e.metaKey&&e.code==='KeyA'){
     e.preventDefault();
     if(auto.on&&!readyPreview.active)setAuto(false)
   }
 });
 syncWorld(R.world.value);
 renderGod();
 back.showModal();
 const focus=$('#gd-q',box)||$('.gw-tile',box)||$('.gw-icon-close',box);
 focus?.focus({preventScroll:true});
 let busy=appState.run.active;
 const unrun=bus.on('run',run=>{
   if(run.active===busy)return;
   busy=run.active;
   if(busy)staleReview();
   if(!auto.on)checkWorld()
 });
 const unauto=bus.on('auto',()=>{staleReview();checkWorld()});
 const unworld=R.world.subscribe(()=>{
   if(!G.open||ticket!==generation)return;
   if(readyPreview.active){if(sourceVersion!==R.world.version||R.world.error)staleReview();return}
   if(R.world.version===sourceVersion){update();return}
   syncWorld(R.world.value);
   renderGod(true)
 });
 off=()=>{++checkSeq;clearTimeout(checkTimer);unrun();unauto();unworld()};
 if(!R.world.value)R.world.ensure();

}
export function closeGod(){
 if(!G.open||readyPreview.active)return;
 G.open=false;generation++;off?.();off=null;
 if(back){back.close();back.remove()}
 back=null;box=null;
 (triggerFocus?.isConnected&&triggerFocus!==document.body?triggerFocus:document.getElementById('god'))?.focus({preventScroll:true});
 triggerFocus=null
}
bus.on('world-reset',()=>{
 if(!G.open)return;
 review?.dispatchEvent(new Event('cancel'));
 window.removeEventListener('keydown',pendingKeys,true);
 readyPreview.active=false;readyPreview.request=null;
 closeGod();
 G.cur=null;G.residents=[];G.sel.clear();
});
export const godOpen=()=>G.open;
