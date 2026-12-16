// A shelf is a short-lived view, not an export. Never keep grants or material
// in the URL, local storage, album entries or the back/forward cache.
const byId = id => document.getElementById(id);
const tools = byId('tools'), shelf = byId('shelf'), quota = byId('size');
const dialog = byId('edit'), form = byId('form'), notice = byId('notice');
const world = new URL(location.href).searchParams.get('world');
const rights = {private: 'Только я', view: 'Можно смотреть', reuse: 'Можно добавлять в подборки'};
const messages = {invalid: 'Проверьте поля и заполните рисунок или мелодию.', full: 'Недостаточно места или достигнут лимит версий и досок.',
  unavailable: 'Нет доступа к материалу или доске.', conflict: 'Совпадение запроса или версия уже в этой доске.',
  stale: 'Мир изменился. Проверьте версию и повторите.'};
const channel = new BroadcastChannel('world-library');
const urls = new Set();
let current, token, generation = 0, tab = 'all', writing = false, checking = false;
function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function row(...items) {
  const n = node('div', null, 'line');
  n.append(...items);
  return n;
}
function button(text, click, cls = 'sm') {
  const b = node('button', text, cls);
  b.type = 'button';
  b.onclick = click;
  return b;
}
function select(name, values, selected) {
  const s = node('select');
  s.setAttribute('aria-label', name);
  for (const [id, text] of values) s.append(new Option(text, id));
  if (selected != null) s.value = selected;
  return s;
}
function say(text, bad = false) {
  notice.textContent = text;
  notice.classList.toggle('bad', bad);
}
function dropMedia() {
  for (const a of document.querySelectorAll('audio')) {
    a.pause();
    a.removeAttribute('src');
    a.load();
  }
  for (const url of urls) URL.revokeObjectURL(url);
  urls.clear();
}
function clear() {
  generation++;
  current = null;
  dropMedia();
  dialog.close();
  form.onsubmit = null;
  for (const el of [shelf, tools, quota, form]) el.replaceChildren();
}
async function query(op, fields = {}) {
  const headers = {'Content-Type':'application/json', 'X-AIWorld':'1'};
  if (token) headers['X-Library-Token'] = token;
  const res = await fetch('/app/api/library', {method:'POST', headers, cache:'no-store',
    body: JSON.stringify({op, world_id:world, ...fields})});
  if (!res.ok) throw new Error('Доступ изменился или мир закрыт. Вернитесь в «Мои миры».');
  return res.json();
}
function fail() {
  clear();
  token = null;
  tab = 'all';
  say('Нет актуальных данных. Обновите страницу или вернитесь в «Мои миры».', true);
}
async function refresh(op = 'shelf', fields = {}, message = '', bad = false) {
  clear();
  say('Открываем библиотеку…');
  const ticket = generation;
  try {
    const result = await query(op, fields);
    if (ticket !== generation) return;
    if (op === 'enter') token = result.token;
    if (op === 'leave') token = null;
    const check = await query('check');
    if (ticket !== generation) return;
    if (check.revision !== result.revision || check.minute !== result.now_minute) return fail();
    current = result;
    say(message || (current.actor ? 'Режим Бога · изменения попадут в журнал мира.' : 'Наблюдение · видны только открытые материалы.'), bad);
    render();
  } catch { if (ticket === generation) fail(); }
}
function submit(action) {
  if (!current?.actor || writing) return;
  const request = {world_id:world, request_id:crypto.randomUUID(), actor:current.actor,
    expected_revision:current.revision, expected_minute:current.now_minute, action};
  return send(request);
}
async function send(request) {
  if (writing) return;
  writing = true;
  clear();
  byId('refresh').disabled = true;
  const ticket = generation;
  say('Сохраняем…');
  try {
    const result = await query('command', {request});
    if (ticket !== generation) return;
    if (result.accepted) channel.postMessage({world});
    const msg = result.accepted ? 'Сохранено в журнале · №' + result.event_refs[0]
      : messages[result.reason] || 'Действие отклонено.';
    if (result.accepted && ['album','editor','transfer','pin','remove','cover'].includes(request.action.kind)) tab = 'boards';
    if (result.accepted && request.action.kind === 'save') { tab = 'mine'; dropFocus(); }
    await refresh('shelf', {}, msg, !result.accepted);
  } catch {
    if (ticket !== generation) return;
    say('Подтверждение не получено. Повтор отправит тот же запрос.', true);
    tools.append(button('Повторить запрос', () => send(request)));
  } finally {
    writing = false;
    byId('refresh').disabled = false;
  }
}
function field(text, element) {
  const label = node('label', text);
  label.append(element);
  return label;
}
function input(name, max, value = '') {
  const i = node('input');
  i.name = name;
  i.type = 'text';
  i.maxLength = max;
  i.value = value;
  return i;
}
function edit(label, items, ok, submitForm) {
  const h = node('h2', label);
  h.id = 'label';
  const save = node('button', ok, 'primary');
  save.type = 'submit';
  const cancel = button('Отмена', () => dialog.close());
  form.replaceChildren(h, ...items, node('p','Режим Бога · действие в симуляции, 0 минут и 0 ₴.'), row(save, cancel));
  form.onsubmit = e => { e.preventDefault(); submitForm(); };
  dialog.showModal();
}
function editor(doc = null) {
  const name = input('title', 72, doc?.title);
  name.required = true;
  const note = input('note', 360, doc?.note);
  const permit = select('Доступ к этой версии', Object.entries(rights), 'private');
  const formats = [['description','Описание без файла'], ['drawing','Рисунок · BMP'], ['melody','Мелодия · WAV']];
  if (current.works.length) formats.push(['work','Опубликованное произведение жителя']);
  const format = select('Формат', formats);
  const extra = node('div');
  const pixels = Array(96).fill('0');
  const palette = select('Цвет', ['Ластик','Янтарь','Солнце','Вода','Сумерки','Коралл'].map((v,i)=>[i,v]),1);
  const art = node('div', null,'canvas');
  for (let i=0; i<96; i++) {
    const dot = button('', () => {
      pixels[i] = dot.dataset.color = palette.value;
      dot.setAttribute('aria-label', 'Клетка ' + (i+1) + ' · ' + palette.selectedOptions[0].text);
    },'dot');
    dot.dataset.color = '0';
    dot.setAttribute('aria-label','Клетка ' + (i+1));
    dot.tabIndex = i ? -1 : 0;
    dot.onkeydown = e => {
      const step = {ArrowRight:1,ArrowLeft:-1,ArrowUp:-12,ArrowDown:12}[e.key];
      if (!step || !art.children[i+step]) return;
      e.preventDefault();
      dot.tabIndex = -1;
      art.children[i+step].tabIndex = 0;
      art.children[i+step].focus();
    };
    art.append(dot);
  }
  const notes = input('notes',8,'13575321');
  notes.pattern = '[0-7]{8}';
  notes.required = true;
  const works = select('Произведение', current.works.map(w => [w.id, w.title + ' · №' + w.id]));
  const workTitle = () => { name.value = current.works.find(w=>w.id===+works.value).title; };
  works.onchange = workTitle;
  format.onchange = () => {
    extra.replaceChildren();
    name.readOnly = format.value === 'work';
    note.required = format.value === 'description';
    if (format.value === 'work') { workTitle(); extra.append(works); }
    if (format.value === 'drawing') extra.append(palette, art, node('small','Стрелки перемещают курсор. Пробел закрашивает клетку.'));
    if (format.value === 'melody') extra.append(field('8 нот: 1–7 от до до си, 0 пауза', notes));
  };
  format.onchange();
  edit(doc ? 'Новая версия · №' + doc.target.id : 'Новая работа',
    [field('Название',name), field('Описание',note), field('Формат',format), extra, field('Доступ к этой версии',permit)],
    'Сохранить', () => {
      let item = {format:format.value};
      if (format.value === 'drawing') item.pixels = pixels.join('');
      if (format.value === 'melody') item.notes = notes.value;
      if (format.value === 'work') item = {format:'description',work_id:+works.value};
      submit({kind:'save',previous:doc?.target || null, title:name.value,note:note.value, permit:permit.value,item});
    });
}
function key(t) { return t.id + ':' + t.version; }
function who(id) { return (current.people.find(p=>p.id===id)?.name || 'Житель') + ' · №' + id; }
function focusKey() { return new URL(location.href).searchParams.get('version'); }
function dropFocus() {
  if (focusKey()) history.replaceState({},'',location.pathname + '?world=' + encodeURIComponent(world));
}
async function media(doc, parent) {
  const ticket = generation;
  try {
    const r = await query('media', {target:doc.target,revision:current.revision});
    if (ticket !== generation || !parent.isConnected) return;
    if (!r.file || r.file.mime !== doc.mime || r.file.bytes.length !== doc.bytes) return fail();
    const valid = await query('check');
    if (ticket !== generation || !parent.isConnected) return;
    if (valid.revision !== r.revision) return fail();
    const url = URL.createObjectURL(new Blob([new Uint8Array(r.file.bytes)],{type:doc.mime}));
    urls.add(url);
    if (doc.mime === 'image/bmp') {
      const img = node('img');
      img.alt = doc.title;
      img.src = url;
      await img.decode();
      if (ticket === generation && parent.isConnected) parent.replaceChildren(img);
    } else {
      const player = node('audio');
      player.controls = true;
      player.src = url;
      parent.replaceChildren(player);
      player.play().catch(() => {});
    }
  } catch { if (ticket === generation && parent.isConnected) fail(); }
}
function tile(doc) {
  const item = node('article');
  item.dataset.target = key(doc.target);
  const t = doc.target;
  const preview = node('div');
  if (doc.mime === 'image/bmp') {
    preview.append(node('div', 'Загрузка рисунка…','stamp'));
    queueMicrotask(()=>media(doc, preview));
  } else if (doc.mime === 'audio/wav') {
    preview.append(button('Слушать · 1 сек',()=>media(doc,preview)));
  } else preview.append(node('div', 'Описание · без файла','stamp'));
  item.append(preview,node('span','№' + t.id + ' / версия ' + t.version + ' · ' + rights[doc.permit], 'meta'),
    node('h3',doc.title), node('small', who(doc.author) + (doc.work_id ? ' · произведение №' + doc.work_id : '') +
      (doc.mime ? ' · ' + doc.bytes + ' Б' : '')), node('p',doc.note));
  if (doc.permit !== 'private') {
    const link = node('a','Ссылка на версию');
    const url = new URL(location.href);
    url.searchParams.set('version', key(t));
    link.href = url;
    item.append(link);
  }
  if (doc.editable) {
    const access = select('Доступ к версии', Object.entries(rights), doc.permit);
    item.append(row(access, button('Применить',()=>submit({kind:'access',target:t,permit:access.value}))));
    const controls = row();
    if (doc.revisable) controls.append(button('Новая версия',()=>editor(doc)));
    controls.append(button('Снять с публикации',()=>edit('Закрыть все версии?',
      [node('p', 'Внешние ссылки и чужие подборки перестанут показывать работу. Ваша копия останется в архиве.')],
      'Закрыть версии',()=>submit({kind:'withdraw',target:t}))));
    item.append(controls);
  }
  const boards = current.albums?.filter(b=>doc.permit==='reuse'||(doc.editable&&b.owner===current.actor&&!b.editor));
  if (boards?.length) {
    const board = select('Доска',boards.map(b=>[b.id, b.title + ' · №' + b.id]));
    item.append(row(board,button('Закрепить',()=>submit({kind:'pin',album:+board.value,target:t}))));
  }
  return item;
}
function board(b) {
  const frame = node('article');
  frame.dataset.board = b.id;
  const album = b.id;
  const docs = new Map(current.documents.map(d=>[key(d.target),d]));
  const cover = b.cover && docs.get(key(b.cover));
  const picture = node('div');
  if (cover) queueMicrotask(()=>media(cover, picture));
  else picture.append(node('div','Без обложки','stamp'));
  frame.append(picture,node('h3', b.title), node('p','Владелец: ' + who(b.owner)),
    node('small',b.editor ? 'Вместе с ' + who(b.editor) : 'Личная доска'));
  if (b.owner === current.actor) {
    const members = select('Соавтор',[['','Только я'], ...current.people.filter(p=>p.id!==current.actor).map(p=>[p.id,who(p.id)])],b.editor);
    frame.append(row(members,button('Изменить состав',()=>submit({kind:'editor',album,resident:+members.value||null}))));
  }
  if (cover) frame.append(button('Убрать обложку',()=>submit({kind:'cover',album,target:null})));
  if (!b.items.length) frame.append(node('p','Нет доступных работ. Закрепите версию в библиотеке.'));
  for (const {target, movable} of b.items) {
    const d = docs.get(key(target));
    if (!d) continue;
    frame.append(node('h3',d.title),node('small',who(d.author)+' · версия '+target.version));
    const controls = row(button('Открыть',()=>{
      const url = new URL(location.href);
      url.searchParams.set('version',key(target));
      history.pushState({},'',url);
      refresh();
    }));
    if (d.mime==='image/bmp' && (d.permit === 'reuse' || (!b.editor && d.editable))) {
      controls.append(button('На обложку',()=>submit({kind:'cover',album,target})));
    }
    if (movable) {
      controls.append(button('Снять',()=>submit({kind:'remove',album,target})));
      const choices = current.albums.filter(x=>x.id!==album&&(d.permit==='reuse'||(d.editable&&x.owner===current.actor&&!x.editor)));
      if (choices.length) {
        const dest = select('Куда перенести',choices.map(x=>[x.id,x.title+' · №'+x.id]));
        controls.append(dest,button('Перенести',()=>submit({kind:'transfer',album,to:+dest.value,target})));
      }
    }
    frame.append(controls);
  }
  return frame;
}
function render() {
  const s = current;
  tools.replaceChildren();
  quota.replaceChildren();
  shelf.replaceChildren();
  if (s.actor) {
    const q = s.quota;
    const bar = node('progress');
    bar.max = q.capacity;
    bar.value = q.used;
    bar.setAttribute('aria-label','Занято байт');
    quota.append(node('strong',q.free+' Б свободно'),bar,node('small',q.used+' из '+q.capacity+' Б · ещё '+q.versions_left+' версий'));
    tools.append(row(node('strong','Режим Бога · '+who(s.actor)), button('К наблюдению',()=>{tab='all';refresh('leave');})));
    tools.append(row(button('Новая работа',()=>editor(),'primary'),button('Создать доску',()=>{
      const name = input('album',72);
      name.required = true;
      edit('Личная доска',[field('Название',name),node('p','Соавтора можно добавить после создания.')],
        'Создать',()=>submit({kind:'album',title:name.value}));
    })));
    const tabs = row();
    for (const [id,label] of [['all','Все работы'],['mine','Мои версии'],['boards','Доски Pinterest']]) {
      const b = button(label,()=>{tab=id;dropFocus();refresh();});
      b.setAttribute('aria-pressed',tab===id&&!focusKey()?'true':'false');
      tabs.append(b);
    }
    tools.append(tabs);
  } else {
    if (s.people.length) {
      const actor = select('Житель',s.people.map(p=>[p.id,who(p.id)]));
      tools.append(row(actor,button('Режим Бога',()=>edit('Открыть личное хранилище?',
        [node('p', 'Вы увидите личные работы жителя '+who(+actor.value)+'. Изменения сохраняются только в игре.'),
         node('p','Для проверки используйте копию мира. После записи старая сборка без библиотеки не откроет этот файл.')],
        'Войти',()=>refresh('enter',{resident:+actor.value,confirm_god:true})))));
    } else tools.append(node('p','Нет доступных вымышленных взрослых авторов.'));
  }
  const version = focusKey();
  const grid = node('div',null,'tiles');
  if (version) {
    shelf.append(button('← Все работы',()=>{dropFocus();tab='all';refresh();}));
    const found = s.documents.find(d=>key(d.target)===version);
    if (found) grid.append(tile(found));
    else grid.append(node('p','Версия недоступна. Проверьте адрес и права.','empty'));
  } else if (tab==='boards' && s.actor) {
    shelf.append(node('h2','Pinterest · игровые подборки'),node('p','Здесь хранятся ссылки, а не копии. Доступ к оригиналу проверяется заново.'));
    for (const b of s.albums) grid.append(board(b));
    if (!s.albums.length) grid.append(node('p','Создайте первую доску.','empty'));
  } else {
    const list = s.documents.filter(d=>tab!=='mine'||d.editable);
    for (const doc of list.reverse()) grid.append(tile(doc));
    if (!list.length) grid.append(node('p','Здесь пока нет доступных работ.','empty'));
  }
  shelf.append(grid);
}
async function check(force = false) {
  if ((checking && !force) || writing || !current || document.hidden) return;
  const ticket = generation;
  checking = true;
  try {
    const r = await query('check');
    if (ticket === generation && (r.revision !== current.revision || r.minute !== current.now_minute)) {
      await refresh('shelf',{},'Мир изменился. Показана актуальная версия.');
    }
  } catch { if (ticket === generation) fail(); }
  finally { checking=false; }
}
channel.onmessage = ({data})=>{ if (data.world===world && !writing) check(); };
window.addEventListener('pagehide',()=>{clear();token=null;tab='all';});
window.addEventListener('pageshow',e=>{if (e.persisted) refresh();});
window.addEventListener('popstate',()=>{if (!writing) refresh();});
document.addEventListener('visibilitychange',async ()=>{
  if (document.hidden) {
    document.body.hidden = true;
    for (const a of document.querySelectorAll('audio')) a.pause();
    return;
  }
  // Do not paint the old perspective after a tab switch until the host
  // confirms that the grant and revision are still current.
  await check(true);
  if (!document.hidden) document.body.hidden = false;
});
document.addEventListener('keydown',e=>{
  if (e.key==='Escape'&&!dialog.open&&!writing) {
    if (focusKey()) { dropFocus(); refresh(); }
    else location.href='/menu/#worlds';
  }
});
byId('refresh').onclick = ()=>refresh();
setInterval(check, 2000);
refresh();
