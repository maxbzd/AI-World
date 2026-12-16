// Local R6 intervention only. Links never contain a command or unlock a private view.
const $ = s => document.querySelector(s);
const main = $('main'), controls = $('#controls'), status = $('#status'), modal = $('dialog');
const query = new URLSearchParams(location.search), world_id = query.get('world_id');
// A broken pin is never permission to open whatever happens to be current.
function brokenLink() {
  if (query.getAll('world_id').length !== 1 || !world_id) return true;
  if (query.has('version') !== query.has('page_id')) return true;
  if (query.has('source_seq') && (!query.has('page_id') || query.has('actor'))) return true;
  return ['actor','version','page_id','source_seq'].some(k => query.has(k) && (
    query.getAll(k).length !== 1 || !/^[1-9][0-9]*$/.test(query.get(k))
    || !Number.isSafeInteger(Number(query.get(k)))
    || (k === 'actor' && Number(query.get(k)) > 4294967295)));
}
const page_id = Number(query.get('page_id')) || undefined;
const version = Number(query.get('version')) || undefined;
const source_seq = Number(query.get('source_seq')) || undefined;
let resident = Number(query.get('actor')) || null;
let actor = null, current, epoch = 0, filter = {page_id, version, source_seq};
const kinds = {booking:'Бронирование', application:'Заявка', survey:'Анкета', vote:'Голосование', order:'Заказ'};
const interests = {art:'Искусство', technology:'Технологии', city:'Город'};
const roles = {participant:'Участник', volunteer:'Волонтёр'};
const problems = {
  unavailable:'Нет доступа к форме или жителю.', disabled:'Формы выключены.',
  stale:'Мир или условия изменились. Прочитайте их снова.',
  conflict:'Ключ запроса уже занят.', price:'Цена не совпадает с условиями.',
  busy:'Место или время уже занято.', funds:'Недостаточно денег у жителя.',
  duplicate:'Этот ответ уже записан или отозван.', expired:'Срок записи или отмены истёк.',
  invalid:'Проверьте поля и время. Новое издание должно отличаться.',
  limit:'У автора уже 32 открытые страницы.'
};
const money = n => (n / 100).toLocaleString('ru', {minimumFractionDigits:2,maximumFractionDigits:2}) + ' ₴';
const stamp = m => new Date(Date.UTC(2019,0,1,0,m)).toISOString().slice(0,16);
const date = m => stamp(m).replace('T',' ');
const slot = s => `${date(s.start_minute)} · ${s.duration_minutes} мин · 1 место`;
const link = (t, who) => '/forms.html?' + new URLSearchParams({world_id,
  ...(t ? {page_id:t.page_id, version:t.version, ...(source_seq ? {source_seq} : {})} : {}),
  ...(who ? {actor:who} : {})});
function el(parent, tag, text, props = {}) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  Object.assign(node, props);
  parent.append(node);
  return node;
}
function btn(parent, label, onclick, primary = false) {
  return el(parent, 'button', label, {type:'button', onclick, className:primary ? 'primary' : ''});
}
function field(parent, name, label, value, options = null, props = {}) {
  const wrap = el(parent,'label',label);
  const input = el(wrap, options ? 'select' : 'input', null, {name, required:true, ...props});
  if (options) for (const [key,text] of Object.entries(options)) el(input,'option',text,{value:key});
  if (value != null) input.value = value;
  return input;
}
function note(text, bad = false) {
  status.className = bad ? 'bad' : '';
  status.textContent = text;
}
function nameOf(t) { return `Автор №${t.owner_id} · страница ${t.page_id} · изд. ${t.version}`; }
function answerText(a,s) {
  switch (a.kind) {
    case 'survey': return interests[a.interest] + (a.experienced?' · с опытом':' · новичок');
    case 'vote': return `Голос: ${a.option ? s.right : s.left}`;
    case 'application': return `Роль: ${roles[a.role]}`;
    case 'order': return `Количество: ${a.quantity}`;
    case 'booking': return 'Бронь в расписании обоих жителей. Не посещение.';
  }
}
function conditions(terms, quantity = 1) {
  const s = terms.service;
  return [terms.title, kinds[s.kind],
    s.kind === 'booking' && slot(s),
    s.kind === 'vote' && `${s.left} / ${s.right}`,
    `Итого ${money(terms.unit_minor * quantity)} · списание сейчас 0 ₴`,
    s.kind === 'order' && 'Только заявка на товар. Без оплаты и выдачи.',
    s.kind === 'vote' ? 'Другим видны только итоги.' : 'Ответ увидит автор.',
    s.kind === 'booking' ? 'Отмена до начала.' : 'Ответ можно отозвать.'
  ].filter(Boolean).join('\n');
}
function review(intent, name, lines) {
  const command = {world_id, actor, expected_revision:current.revision, expected_minute:current.minute,
    request_id:crypto.randomUUID(), intent};
  $('#name').textContent = name;
  const info = $('#detail');
  info.replaceChildren();
  el(info,'small',`Режим Бога · вмешательство за №${actor}`);
  el(info,'aside',lines.filter(Boolean).join('\n'));
  $('#no').onclick = () => modal.close();
  $('#yes').onclick = () => { modal.close(); submit(command); };
  modal.showModal();
  $('#no').focus();
}
function edit(container, page) {
  const old = page?.terms, previous = page?.target ?? null;
  const f = el(container,'form');
  el(f,'h3',previous ? 'Новое издание' : 'Своя страница');
  el(f,'p','Для вымышленных жителей. Не указывайте личные данные.');
  const service = field(f,'kind','Компонент',old?.service.kind,kinds,{disabled:!!old});
  const title = field(f,'title','Название или вопрос',old?.title,null,{maxLength:96});
  const body = el(f,'div');
  function fields() {
    body.replaceChildren();
    const kind = service.value;
    if (kind === 'booking' || kind === 'order') {
      field(body,'unit','Цена в копейках',old?.unit_minor ?? (kind === 'order' ? 1 : 0),null,
        {type:'number',min:kind === 'order' ? 1 : 0, max:9999999999});
    }
    if (kind === 'booking') {
      const next = (Math.floor(current.minute / 1440) + 1) * 1440 + 19 * 60;
      field(body,'start','Начало (время мира)',stamp(old?.service.start_minute ?? next),null,
        {type:'datetime-local',min:stamp(current.minute + 1)});
      field(body,'duration','Продолжительность, мин',old?.service.duration_minutes ?? 45,null,
        {type:'number',min:1,max:720});
    } else if (kind === 'vote') {
      field(body,'left','Первый вариант',old?.service.left,null,{maxLength:48});
      field(body,'right','Второй вариант',old?.service.right,null,{maxLength:48});
    }
  }
  fields();
  service.onchange = fields;
  const bar = el(f,'div',null,{className:'buttons'});
  el(bar,'button','Проверить публикацию',{className:'primary'});
  btn(bar,'Не публиковать',() => f.remove());
  f.onsubmit = e => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(f));
    const s = {kind:service.value};
    if (s.kind === 'booking') Object.assign(s,{
      start_minute:(Date.parse(v.start+'Z') - Date.UTC(2019,0,1)) / 60000,
      duration_minutes:Number(v.duration)});
    if (s.kind === 'vote') Object.assign(s,{left:v.left.trim(),right:v.right.trim()});
    const terms = {title:title.value.trim(), service:s, unit_minor:Number(v.unit || 0),source:old?.source ?? null};
    review({kind:'publish',previous,terms},'Открыть всем жителям?',
      [previous && nameOf(previous),conditions(terms), previous && 'Старые ответы не переносятся на новые условия.']);
  };
  title.focus();
}
function respond(box,p) {
  const {target,terms} = p, s = terms.service, kind = s.kind;
  const f = el(box,'form');
  if (kind === 'order') field(f,'quantity','Количество',1,null,{type:'number',min:1,max:9});
  if (kind === 'application') field(f,'role','Роль',null,roles);
  if (kind === 'survey') {
    field(f,'interest','Что интересно?',null,interests);
    field(f,'experience','Есть опыт?',null,{no:'Нет',yes:'Да'});
  }
  if (kind === 'vote') field(f,'option','Ваш выбор',null,{0:s.left,1:s.right});
  el(f,'button','Проверить условия',{className:'primary'});
  f.onsubmit = e => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(f)), answer = {kind};
    if (kind === 'vote') answer.option = Number(v.option);
    if (kind === 'order') answer.quantity = Number(v.quantity);
    if (kind === 'application') answer.role = v.role;
    if (kind === 'survey') Object.assign(answer,{interest:v.interest,experienced:v.experience === 'yes'});
    const total_minor = terms.unit_minor * (answer.quantity ?? 1);
    review({kind:'submit',target,answer,total_minor},'Отправить ответ?',
      [nameOf(target),conditions(terms,answer.quantity),answerText(answer,s)]);
  };
}
function card(list,p) {
  const {target,terms,taken,votes} = p, s = terms.service;
  const box = el(list,'article');
  el(box,'small',kinds[s.kind]+' · '+nameOf(target));
  el(box,'h3',terms.title);
  if (s.kind === 'booking') el(box,'p',slot(s));
  if (votes) el(box,'p',`${s.left} · ${votes[0]} / ${s.right} · ${votes[1]}`);
  el(box,'p',`${money(terms.unit_minor)} · без списания`);
  el(box,'a','Ссылка на это издание',{href:link(target)});
  if (actor === target.owner_id) {
    if (source_seq) return el(box,'p','Это ваша форма. Изменения доступны в вашем разделе форм.');
    const bar = el(box,'div',null,{className:'buttons'});
    btn(bar,'Изменить',() => { if (!box.querySelector('form')) edit(box,p); });
    btn(bar,'Закрыть приём',() => review({kind:'close',target},'Закрыть страницу?',
      [nameOf(target),terms.title,'Ссылка перестанет работать. Принятые ответы и брони останутся.']));
  } else if (taken) el(box,'aside','Место занято');
  else if (s.start_minute <= current.minute) el(box,'aside','Запись окончена');
  else if (actor) respond(box,p);
}
function receipt(list,e) {
  const {target,terms,answer,submission_id} = e, s = terms.service;
  const box = el(list,'article');
  el(box,'small',`Событие №${submission_id} · ${date(e.at_minute)}`);
  el(box,'h3',terms.title);
  el(box,'p',nameOf(target));
  el(box,'p',`Житель №${e.actor} · ${answerText(answer,s)}`);
  if (s.kind === 'booking') el(box,'aside',slot(s));
  const late = s.start_minute <= current.minute;
  el(box,'p',`${money(e.total_minor)} · списано 0 ₴`);
  if (e.cancelled_seq) el(box,'strong',`Отозвано · событие №${e.cancelled_seq}`);
  else if (late) el(box,'p','Срок отмены прошёл. Посещение не проверялось.');
  else if (e.actor === actor) btn(box,'Отозвать',() =>
    review({kind:'cancel',target,submission_id},'Отозвать ответ?',
      [nameOf(target),terms.title,`Событие №${submission_id}`,s.kind === 'booking' && slot(s),'Возврата нет: деньги не списывались.']));
}
function render() {
  const {minute,pages,entries} = current;
  $('time').textContent = date(minute);
  if (source_seq) {
    $('#back').href = '/#/browser';
    $('#back').textContent = '← В браузер мира';
  } else if (resident) $('#back').href = '/#/people?r=' + resident;
  if (actor) {
    el(controls,'strong',`Режим Бога · житель №${actor}`);
    btn(controls,'Только наблюдать',() => { actor = null; load(); });
  } else {
    const id = field(controls,'resident','Житель №',resident,null,{type:'number',min:1,max:4294967295});
    btn(controls,'Войти в режим Бога',() => {
      if (!id.reportValidity()) return;
      actor = resident = Number(id.value);
      load();
    });
  }
  btn(controls,'Обновить',() => load());
  const pagesBox = el(main,'section'), right = el(main,'section');
  el(pagesBox,'h2',source_seq ? 'Форма опубликованной страницы' : 'Страницы жителей');
  if (!source_seq && (filter.page_id || filter.after_page)) btn(pagesBox,'Все страницы',() => {
    history.replaceState(null,'',link(null,resident)); filter = {}; load();
  });
  if (!pages.length) el(pagesBox,'p',filter.page_id ? 'Издание изменилось или закрыто.' : 'Пока нет открытых форм.');
  pages.forEach(p => card(pagesBox,p));
  if (current.more_pages) btn(pagesBox,'Следующие страницы',() => {
    filter.after_page = pages.at(-1).target.page_id; load();
  });
  if (!actor) {
    el(right,'h2','Наблюдение');
    el(right,'p','Просмотр ничего не меняет. Для действия за взрослого жителя нужен режим Бога.');
    return;
  }
  el(right,'h2','Расписание и ответы');
  el(right,'p',source_seq ? 'Подтверждения по этой форме.' : 'Ваши записи и отклики на ваши страницы. Новые сверху.');
  if (filter.before_entry) btn(right,'К новым ответам',() => {delete filter.before_entry; load();});
  if (!entries.length) el(right,'p','Здесь пока пусто.');
  if (!source_seq) {
    const publish = el(right,'div',null,{className:'publish'});
    btn(publish,'Создать страницу',() => {if (!publish.querySelector('form')) edit(publish);});
  }
  entries.forEach(entry => receipt(right,entry));
  if (current.more_entries) btn(right,'Ранее',() => {
    filter.before_entry = entries.at(-1).submission_id; load();
  });
}
async function request(path, data, timeout = 15000) {
  const opts = {cache:'no-store',mode:'same-origin',redirect:'error',signal:AbortSignal.timeout(timeout)};
  if (data) Object.assign(opts,{method:'POST',body:JSON.stringify(data),
    headers:{'Content-Type':'application/json','X-AIWorld':'1','X-Form-Actor':String(actor)}});
  const response = await fetch('/api/forms'+path,opts);
  if (!response.ok) throw new Error('unavailable');
  return response.json();
}
function clear() {
  modal.close();
  $('#detail').replaceChildren();
  $('#name').textContent = '';
  $('#yes').onclick = null;
  main.replaceChildren();
  controls.replaceChildren();
  current = null;
  $('time').textContent = '';
  note('Обновляем…');
  return ++epoch;
}
function bound(data) {
  return data?.world_id === world_id && data.pages?.length === 1 &&
    data.pages[0].target?.world_id === world_id && data.pages[0].target.page_id === page_id &&
    data.pages[0].target.version === version &&
    data.pages[0].terms?.source?.world_id === world_id &&
    data.pages[0].terms.source.published_seq === source_seq;
}
function closed(message = '') {
  actor = null;
  clear();
  note((message ? message+' ' : '')+'Форма недоступна для этого выпуска или мир изменился.',true);
  btn(controls,'Проверить ещё раз',() => load());
}
async function load(message = '', bad = false) {
  const turn = clear();
  if (brokenLink()) {
    note('Ссылка неполная или повреждена. Вернитесь в мир.',true);
    return;
  }
  const params = {world_id,...Object.fromEntries(Object.entries(filter).filter(([,v])=>v !== undefined))};
  try {
    const data = await (actor ? request('/desk',params) : request('?'+new URLSearchParams(params)));
    if (turn !== epoch) return;
    if (source_seq) {
      if (!bound(data)) return closed(message);
      // The old app server may finish a read while Desktop switches worlds.
      // Verify the active host independently of the form response.
      const host = await fetch('/api/browser/scope',{cache:'no-store',mode:'same-origin',
        redirect:'error',signal:AbortSignal.timeout(2500)});
      const active = host.ok && (await host.json()).world_id === world_id;
      if (turn !== epoch) return;
      if (!active) return closed(message);
    }
    if (data.world_id !== world_id || data.actor !== actor) throw new Error('unavailable');
    current = data;
    render();
    note(message,bad);
    if (message) status.focus();
  } catch {
    if (turn !== epoch) return;
    if (source_seq) return closed(message);
    actor = null;
    note(message+' Не удалось открыть данные. Проверьте мир и доступ.',true);
    btn(controls,'Открыть заново',() => load());
  }
}
async function submit(command) {
  const turn = clear();
  try {
    const out = await request('',command);
    if (turn !== epoch) return;
    if (!out.accepted) return load(problems[out.reason] || 'Не принято.',true);
    const prefix = out.reason === 'replayed' ? 'Ранее записано' : 'Записано';
    delete filter.before_entry;
    load(prefix+' · событие №'+out.event_refs[0]+' · списано 0 ₴');
  } catch {
    if (turn !== epoch) return;
    note('Нет подтверждения. Проверьте расписание или повторите ту же команду.',true);
    btn(controls,'Повторить без изменений',() => submit(command));
    btn(controls,'Проверить расписание',() => load());
  }
}
if (source_seq && !brokenLink()) {
  $('#back').href = '/#/browser';
  $('#back').textContent = '← В браузер мира';
  let checking = false;
  const probe = '?' + new URLSearchParams({world_id,page_id,version,source_seq});
  // Lightweight, anonymous validation. Do not replace a still-current
  // confirmation with a different form or a higher price.
  setInterval(async () => {
    if (!current || checking || document.hidden) return;
    const turn = epoch;
    checking = true;
    try {
      const next = await request(probe,undefined,2500);
      if (turn === epoch && !bound(next)) closed();
    } catch {
      if (turn === epoch) closed();
    } finally {
      checking = false;
    }
  },1500);
  document.addEventListener('visibilitychange',() => {
    if (document.hidden) {
      actor = null;
      clear();
      note('При возвращении проверим мир и выпуск.');
    } else load();
  });
}
window.addEventListener('pagehide',() => {clear();actor=null;});
window.addEventListener('pageshow',e => {if (e.persisted) load();});
load();
