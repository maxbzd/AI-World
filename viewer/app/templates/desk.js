// Private local operator preview. #102, when present, is the only writer.
const $ = selector => document.querySelector(selector);
const form = $('form'), actions = $('#actions'), stage = $('#preview'), status = $('#status');
const dialog = $('dialog'), query = new URLSearchParams(location.search);
const world_id = query.get('world_id'), actor = Number(query.get('actor'));
const headers = {'X-AIWorld':'1', 'X-Builder-Actor': String(actor), 'Content-Type':'application/json'};
const labels = {diary:'Дневник', guide:'Справочник', portfolio:'Портфолио', club:'Клуб'};
const plates = new Set(['kyiv','berlin','warsaw','london','lisbon','tokyo']);
const link = '/builder.html?' + new URLSearchParams({world_id, actor});
let serial = 0, ready = null, pending = null, sending = false;
function el(tag, text) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  return n;
}
function message(text, error=false) {
  status.textContent=text;
  status.className=error?'error':'';
}
function action(text,fn) {
  const node=el('button', text);
  node.type='button';
  node.className='primary';
  node.onclick=fn;
  actions.replaceChildren(node);
}
function plate({city, alt}) {
  if (!plates.has(city)) throw Error('Неизвестная иллюстрация.');
  const figure=el('figure'), img=el('img');
  img.src='/plates/city-'+city+'.jpg';
  img.alt=alt;
  figure.append(img,el('figcaption',alt));
  return figure;
}
function render(proposal) {
  const {title,blocks}=proposal.payload.content;
  const article=el('article');
  const spread=blocks.some(b=>b.kind==='gallery');
  article.className=spread?'diptych':blocks[0].kind==='photo'?'postcard':'notebook';
  article.lang=proposal.language;
  const badge=el('small',proposal.goals.map(k=>labels[k]).join(' + ')+'  /  '+proposal.language);
  badge.lang='ru';
  article.append(badge,el('h2',title));
  for (const b of blocks) {
    const part=el('section');
    part.className=b.kind;
    if (b.kind==='text') part.append(el('p',b.text));
    else if (b.kind==='photo') part.append(plate(b.image));
    else if (b.kind==='gallery') part.append(...b.images.map(plate));
    else if (b.kind==='contacts') {
      if (b.resident_id!==actor) throw Error('Чужие контакты.');
      part.lang='ru'; part.textContent='Связь в симуляции · Житель №'+actor;
    } else if (b.kind==='portfolio') part.append(el('h3',b.title),el('p',b.description));
    else if (b.kind==='document') {
      const details=el('details');
      details.append(el('summary',b.title),el('p',b.text));
      part.append(details);
    } else throw Error('Раздел не поддерживается.');
    article.append(part);
  }
  stage.replaceChildren(article);
}

function blank(text) {
  ++serial;
  ready=null;
  dialog.close();
  stage.replaceChildren();
  actions.replaceChildren();
  message(text);
}
function post(body) {
  return {method:'POST',headers,body:JSON.stringify(body),signal:AbortSignal.timeout(8000),cache:'no-store'};
}
async function read(goals) {
  const response=await fetch('/api/templates',post({world_id,goals}));
  if (!response.ok) throw Error(({404:'Нет предложения. Проверьте жителя и включение мастерской.',
    409:'Мир изменился. Проверьте открытый мир и остановите ход.',
    422:'Житель не владеет ни одним из семи поддерживаемых языков.'})[response.status] || 'Не удалось получить предложение.');
  const answer=await response.json();
  if (answer.world_id!==world_id || answer.actor!==actor ||
      !Number.isSafeInteger(answer.revision) || !Number.isSafeInteger(answer.minute)) throw Error('Ответ устарел.');
  return answer;
}
async function draftAvailable(view) {
  const response=await fetch('/api/builder?'+new URLSearchParams({world_id,after:Number.MAX_SAFE_INTEGER}),
    {cache:'no-store',signal:AbortSignal.timeout(5000)});
  if (response.status===404) return false;
  if (!response.ok) throw Error('Нет доступа к редактору. Проверьте открытый мир.');
  const tip=await response.json();
  if (tip.world_id!==world_id || tip.revision!==view.revision || tip.minute!==view.minute)
    throw Error('Данные изменились. Соберите страницу заново.');
  return true;
}
async function show(goals) {
  if (pending) return;
  blank('Житель готовит предложение…');
  const ticket=serial;
  action('Отменить загрузку',()=>blank('Отменено. Мир не изменён.'));
  try {
    const result=await read(goals);
    if (ticket!==serial) return;
    const writable=await draftAvailable(result);
    // Verify once more after both I/O boundaries before showing a private draft.
    const check=await read(goals);
    if (ticket!==serial) return;
    if (JSON.stringify(check)!==JSON.stringify(result)) throw Error('Предложение изменилось. Попробуйте снова.');
    render(result.proposal);
    ready=result;
    actions.replaceChildren();
    const note=(goals.length?'Ваш набор. ':'Выбор жителя. ')+
      (result.proposal.cards?'Готовые короткие подписи вместо полного текста. ':'');
    if (!writable) return message(note+'Только просмотр: редактор выключен или не установлен.');
    message(note+'Пока ничего не записано.');
    action('Сохранить в игре',()=>dialog.showModal());
  } catch (e) {
    if (ticket!==serial) return;
    blank('');
    message(e.message,true);
    action('Повторить',()=>show(goals));
  }
}
async function send() {
  if (!pending || sending) return;
  sending=true;
  actions.replaceChildren();
  message('Ждём подтверждения записи…');
  try {
    const response=await fetch('/api/builder',post(pending));
    if (!response.ok) throw Error();
    const out=await response.json();
    if (out.accepted===false) {
      pending=null; form.inert=false;
      blank(''); message('Редактор отклонил запись. Проверьте мир и соберите страницу заново.',true);
      return;
    }
    if (out.accepted!==true || !['applied','replayed'].includes(out.reason) ||
        out.page_id!==pending.expected_revision+1 || out.event_refs?.[0]!==out.page_id) throw Error();
    pending=null; form.inert=false;
    blank('Личный черновик №'+out.page_id+' записан. Чтобы опубликовать его, откройте редактор.');
    const a=el('a','Перейти к страницам');
    a.href=link;
    actions.append(a);
  } catch {
    message('Нет подтверждения. Не создавайте новую страницу: повторите тот же запрос или проверьте рабочий стол.', true);
    action('Повторить запрос',send);
  } finally { sending=false; }
}
$('#yes').onclick=()=>{
  dialog.close();
  if (!ready || pending) return;
  pending={world_id,actor,expected_revision:ready.revision,expected_minute:ready.minute,
    request_id:crypto.randomUUID(),target:null,action:{kind:'create',payload:ready.proposal.payload}};
  form.inert=true;
  send();
};
$('#no').onclick=()=>dialog.close();
form.onchange=()=>blank('Нажмите «Собрать», чтобы увидеть свой вариант.');
form.onsubmit=e=>{
  e.preventDefault();
  const goals=Array.from(form.querySelectorAll('input:checked'),n=>n.value);
  if (!goals.length) return blank('Выберите разделы или вернитесь к выбору жителя.');
  show(goals);
};
$('#auto').onclick=()=>{form.reset(); show([]);};
// Another Desktop tab may switch worlds or advance the simulation while a
// visible preview is idle. Invalidate it instead of leaving an old action live.
let checking=false;
async function verify() {
  if (!ready || pending || checking || document.hidden) return;
  const ticket=serial, shown=ready;
  checking=true;
  try {
    const fresh=await read(shown.proposal.goals);
    if (ticket===serial && !pending && JSON.stringify(fresh)!==JSON.stringify(shown))
      blank('Предложение устарело. Соберите страницу заново.');
  } catch {
    if (ticket===serial && !pending)
      blank('Нет доступа к прежнему миру. Проверьте открытый мир.');
  } finally { checking=false; }
}
setInterval(verify,3000);
addEventListener('pageshow',e=>{if (e.persisted && !pending) {form.reset(); show([]);}});
addEventListener('beforeunload',e=>{ if (pending) {e.preventDefault();e.returnValue='';} });
addEventListener('pagehide',()=>blank(''));
document.addEventListener('visibilitychange',()=>{
  if (document.hidden) {
    if (pending) {stage.replaceChildren();dialog.close();}
    else blank('Предложение скрыто. Выберите разделы заново.');
  }
});
if (!world_id || !Number.isSafeInteger(actor) || actor<1) {
  form.inert=true;
  message('Откройте мастерскую из досье взрослого жителя.',true);
} else {
  $('#scope').textContent='Режим Бога · №'+actor;
  $('#back').href='/#/people?r='+actor;
  show([]);
}
