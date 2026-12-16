import { el, button, block, blockEditor, field, kinds, preview } from './blocks.js';
import { editionSource, formChoices, formLabels, attachCommand, attachmentReceipt } from './form-attach.mjs';

const $ = q => document.querySelector(q);
const stage = $('#stage'), notice = $('#notice'), dialog = $('dialog');
const params = new URLSearchParams(location.search);
const world_id = params.get('world_id');
const actor = Number(params.get('actor'));
const headers = {'Content-Type':'application/json', 'X-AIWorld':'1','X-Builder-Actor':String(actor)};
const formHeaders = {'Content-Type':'application/json', 'X-AIWorld':'1','X-Form-Actor':String(actor)};
let generation = 0, dirty = false, busy = false, retry = null;
let verify = null, checking = false;
const byteSize = content => new TextEncoder().encode(JSON.stringify(content)).byteLength;
const positive = n => Number.isSafeInteger(n) && n > 0;
const anchor = (text, href) => Object.assign(el('a', text), {href});
function link(page, version) {
  const query = { world_id, site_id: page.site_id, page_id: page.page_id };
  if (version != null) query.version = version;
  return '/builder.html?' + new URLSearchParams(query);
}
function message(text, error = false) {
  notice.className = error ? 'error' : '';
  notice.replaceChildren(document.createTextNode(text));
  notice.focus({preventScroll:true});
  if (error) notice.scrollIntoView({block:'start'});
}
function clear() {
  generation++;
  dialog.close();
  stage.replaceChildren();
  verify = null;
  retry = null;
  dirty = false;
  busy = false;
  stage.inert = false;
  if (!document.hidden) stage.hidden = notice.hidden = false;
  $('#who').textContent = 'Наблюдение';
}
async function fetchJSON(url, init) {
  const r = await fetch(url, {cache:'no-store', signal:AbortSignal.timeout(10000), ...init});
  if (!r.ok) throw Error(r.status === 404 ? 'Редактор выключен.' :
    r.status === 409 ? 'Мир или доступ изменились. Проверьте открытый мир.' :
    'Не удалось получить данные. Проверьте соединение с игрой.');
  return r.json();
}
async function read(query, editing) {
  const q = {world_id,...query};
  const value = await (editing
    ? fetchJSON('/api/builder/desk',{method:'POST',headers,body:JSON.stringify(q)})
    : fetchJSON('/api/builder?' + new URLSearchParams(q)));
  if (value.world_id !== world_id || !Number.isSafeInteger(value.revision)) throw Error('Ответ другого мира.');
  await verifyTip(value);
  return value;
}
async function verifyTip(value) {
  // Recheck the active save and committed cursor before showing a result.
  // The cursor beyond all page IDs returns only a fresh watermark, not a body.
  const tip = await fetchJSON('/api/builder?' + new URLSearchParams({
    world_id, after: Number.MAX_SAFE_INTEGER
  }));
  if (tip.world_id !== world_id || tip.revision !== value.revision || tip.minute !== value.minute)
    throw Error('Мир или доступ изменились. Откройте страницу заново.');
}
function failure(error) {
  clear();
  message(error.message, true);
  stage.append(button('Повторить открытие', boot));
}
async function load(query, editing, paint, noticeText='') {
  clear();
  const ticket = generation;
  message('Загружаем…');
  stage.append(button('Отменить загрузку', () => {
    clear();
    message('Загрузка отменена.');
    stage.append(button('Вернуться к списку', () => list(false)));
  }));
  try {
    const data = await read(query, editing);
    if (ticket !== generation) return;
    stage.replaceChildren();
    $('#who').textContent = editing ? 'Режим Бога · №' + actor : 'Наблюдение';
    message(noticeText);
    paint(data);
    // Re-check the full scope and ACL when returning to the tab. Do not
    // redisplay cached text if the host switched profiles or revoked access.
    verify = async () => {
      if (checking || busy) return;
      checking = true;
      try {
        const next = await read(query, editing);
        if (ticket !== generation) return;
        if (data.data && !next.data) return failure(Error('Материал больше не доступен.'));
        if (!editing && next.revision !== data.revision) {
          await load(query, editing, paint);
        } else if (editing && !dirty && !retry && !dialog.open && next.revision !== data.revision) {
          await load(query, editing, paint, 'Данные обновлены.');
        }
      } catch(e) {
        if (ticket === generation) failure(e);
      } finally {
        checking = false;
        if (!document.hidden) stage.hidden = notice.hidden = false;
      }
    };
  } catch(e) {
    if (ticket === generation) failure(e);
  }
}

function list(editing, after=0) {
  load({after}, editing, view => {
    const row = el('div',null,'row');
    if (editing) {
      row.append(button('Создать страницу', () => editor(null), 'primary'),
        button('Запись в WordPress', () => editor(null,'',true)),
        button('К публикациям', () => list(false)));
    } else if (positive(actor)) {
      row.append(button('Редактор · режим Бога за №' + actor, () => list(true),'primary'));
    }
    if (editing) stage.append(el('small','Wix · визуальный редактор в AI World'));
    stage.append(el('h1', editing ? 'Рабочий стол' : 'Сайты мира'),
      el('p', editing ? 'Вы управляете страницами жителя №' + actor +
        '. Каждое изменение нужно подтвердить.' : 'Только внутри симуляции. Просмотр не считается действием жителя.'),row);
    const shelf = el('div', null, 'shelf');
    if (!view.data.length) shelf.append(el('p',editing ? 'Нет страниц для правки.' : 'Публикаций пока нет.'));
    for (const card of view.data) {
      const tile = el('section',null,'tile');
      const label = card.version ? 'Версия ' + card.version : 'Закрытая работа';
      const byline = positive(card.owner_id) ? '№' + card.owner_id + ' · ' : '';
      tile.append(el('small',byline + label),
        el('h2',card.title), el('p', 'Сайт ' + card.site_id + ' · ' + card.route),
        editing ? button('Править', () => editor(card.page_id)) : anchor('Открыть', link(card,card.version)));
      if (!editing && card.route === '/diary' && positive(card.owner_id)) {
        tile.append(button('Дневник WordPress · №' + card.owner_id, () => diary(card.owner_id)));
      }
      shelf.append(tile);
    }
    stage.append(shelf);
    if (view.data.length === 32) stage.append(button('Ещё страницы', () => list(editing,view.data.at(-1).page_id)));
    if (after) stage.append(button('В начало', () => list(editing)));
  });
}

function diary(owner) {
  load({diary_owner:owner}, false, view => {
    stage.append(button('← Все сайты', () => list(false)),
      el('h1', view.data.length ? 'WordPress · дневник №' + owner : 'WordPress · закрытый дневник'),
      el('p', 'Свежие публикации выше. Внутри AI World.'));
    const shelf = el('div',null,'shelf');
    for (const entry of view.data) {
      const tile = el('section',null,'tile');
      tile.append(el('small','Версия ' + entry.version), anchor(entry.title,link(entry,entry.version)));
      shelf.append(tile);
    }
    if (!shelf.childElementCount) shelf.append(el('p','Нет открытых записей.'));
    stage.append(shelf);
  });
}

function showPage(query) {
  load(query,false,view=>{
    const d = view.data;
    stage.append(button('← Все сайты',()=>list(false)));
    if (!d) { message('Версия не найдена или закрыта.',true); return; }
    const card = preview(d.content, 'Сайт ' + d.site_id + ' · ' + d.route + ' · Версия ' + d.version);
    card.classList.add('publication');
    const details = [];
    if (positive(d.owner_id)) details.push('Владелец №' + d.owner_id);
    if (positive(d.owner_id) && d.author === d.owner_id) details.push('Автор правки №' + d.author);
    details.push('Запись ' + d.published_seq, 'Минута ' + d.at_minute);
    card.append(el('footer', details.join(' · ')),
      anchor('Постоянная ссылка на эту версию',link(d,d.version)));
    stage.append(card);
  });
}

const warnings = {
  create:'Записать закрытую страницу?', save:'Заменить общий черновик?',
  publish:'Опубликовать заголовок и содержимое страницы? Не включайте в текст сведения, которые хотите сохранить закрытыми.',
  collaborate:'Изменить право читать и править черновик? Публикует только владелец.',
  withdraw:'Закрыть все опубликованные версии, включая старые ссылки?',
  rollback:'Выпустить старую версию заново? Ссылки на остальные выпуски сохранятся.',
  discard:'Удалить сохранённый черновик? Останется последняя изданная версия.',
};
function confirm(action, run) {
  const question = action.kind === 'disclose_owner'
    ? action.payload.allow
      ? 'Связать страницу с владельцем? Его номер и добавленные контакты будут видны во всех её открытых выпусках.'
      : 'Скрыть номер владельца и контакты во всех выпусках? Остальной опубликованный текст останется доступен.'
    : warnings[action.kind] || 'Отменить несохранённые правки?';
  const label = action.kind === 'collaborate' ? (action.payload.allow ? 'Пригласить' : 'Исключить') + ' №' + action.payload.editor + '. ' :
    action.kind === 'rollback' ? 'Версия ' + action.payload.version + '. ' : '';
  confirmText(question,label + 'Режим Бога за жителя №' + actor + '. Только в симуляции · 0 мин, 0 ₴.',run);
}
function confirmText(question, explanation, run) {
  $('#question').textContent = question;
  $('#explain').textContent = explanation;
  $('#no').onclick = () => dialog.close();
  $('#yes').onclick = () => { dialog.close(); run(); };
  dialog.showModal();
}

function editor(id, note='', diaryEntry=false) {
  load(id ? {page_id:id} : {},true,view => {
    const info = id ? view.data : null;
    if (id && !info) return failure(Error('Страница закрыта или права изменились.'));
    const owner = info?.owner_id || actor;
    const edits = {route:info?.route || (diaryEntry ? '/diary' : '/start')};
    const content = info ? structuredClone(info.content) : {title:'',blocks:[block('text',view.minute,owner)]};
    const panel = el('div',null,'panel'), form = el('form'), fields = el('div');
    const aside = el('aside'), controls = el('div',null,'row');
    const tools = el('div',null,'tools');
    const status = el('p',null,'saved');
    const save = button(id?'Сохранить черновик':'Создать черновик',()=>form.requestSubmit(),'primary');
    const request = action => {
      // Limit UTF-8 bytes, not JS characters: five valid documents may
      // otherwise exceed even the transport limit and trap the retry UI.
      if (action.payload?.content && byteSize(action.payload.content) > 32 * 1024)
        return message('Страница больше 32 КиБ. Сократите текст, затем сохраните черновик.', true);
      if (busy || retry) return;
      const req = {world_id, actor, request_id:crypto.randomUUID(), expected_revision:view.revision,
        expected_minute:view.minute,target:id,action};
      confirm(action, () => send(req));
    };

    async function send(req) {
      if (busy) return;
      const ticket = generation;
      busy = true;
      stage.inert = true;
      message('Проверяем запись…');
      try {
        const out = await fetchJSON('/api/builder',{method:'POST',headers,body:JSON.stringify(req)});
        if (ticket !== generation) return;
        busy = false;
        stage.inert = false;
        retry = null;
        if (out.accepted) {
          return editor(out.page_id, (out.reason === 'replayed' ? 'Уже записано' : 'Записано') +
            ' · событие ' + out.event_refs[0]);
        }
        if (out.reason === 'unavailable') return failure(Error('Нет доступа к странице.'));
        const errors = {stale:'Мир изменился. Правки не записаны.', conflict:'Конфликт изменений.',
          invalid:'Проверьте поля и размер документа (до 32 КиБ).', limit:'Достигнут лимит страниц, версий или редакторов.'};
        message(errors[out.reason] || 'Запись отклонена.',true);
        form.inert = false;
        if (['stale','conflict'].includes(out.reason)) {
          const fresh = await read(id ? {page_id:id} : {},true);
          if (ticket !== generation) return;
          if (id && !fresh.data) return failure(Error('Права на правку отозваны.'));
          tools.inert = true;
          save.disabled = true;
          const compare = el('section',null,'collision');
          if (id) compare.append(preview(fresh.data.content,'Уже в игре · правка №' + fresh.data.author));
          compare.append(button('Взять свежую версию',()=>confirm({},()=>editor(id))));
          // Never silently overwrite. The operator keeps both versions visible,
          // edits their own copy and explicitly confirms a new Save later.
          if (dirty || !id) compare.append(button('Продолжить с моим текстом',()=>{
            view.revision=fresh.revision;
            view.minute=fresh.minute;
            compare.remove();
            save.disabled=false;
            message('Мой текст ещё не записан. Проверьте его и сохраните отдельно.');
          }));
          notice.append(compare);
        }
      } catch(e) {
        if (ticket !== generation) return;
        busy = false;
        stage.inert = false;
        form.inert = true;
        retry = req;
        message('Нет подтверждения. Повтор использует тот же номер операции.',true);
        notice.append(button('Повторить операцию',()=>send(req)));
      }
    }
    async function sendAttachment(req) {
      if (busy) return;
      const ticket = generation;
      busy = true;
      stage.inert = true;
      message('Подтверждаем прикрепление…');
      try {
        const out = await fetchJSON('/api/forms',{
          method:'POST',headers:formHeaders,body:JSON.stringify(req)});
        if (ticket !== generation) return;
        const seq = attachmentReceipt(out,req);
        if (!seq && out?.accepted !== false) throw Error('Нет подтверждения записи.');
        if (!seq) return editor(id,'Форма или выпуск изменились. Выберите вариант заново.');
        return editor(id,(out.reason === 'replayed' ? 'Уже прикреплено' : 'Форма прикреплена') +
          ' · выпуск ' + req.intent.source.version + ' · событие ' + seq);
      } catch(e) {
        if (ticket !== generation) return;
        busy = false;
        stage.inert = false;
        form.inert = true;
        retry = req;
        message('Нет подтверждения прикрепления. Повтор использует тот же номер операции.',true);
        notice.append(button('Повторить прикрепление',()=>sendAttachment(req)));
      }
    }

    async function formPicker(box) {
      const ticket = generation;
      const scope = {world_id,site_id:info.site_id,page_id:id,version:info.latest_readable};
      const current = () => ticket === generation && !busy && !retry && !dirty;
      try {
        const issue = await read({site_id:scope.site_id,page_id:id,version:scope.version},false);
        if (!current() || issue.revision !== view.revision || issue.minute !== view.minute) return;
        const source = editionSource(issue.data,scope,actor);
        if (!source) return;
        const reply = await fetch('/api/forms/attachment-options',{
          method:'POST',headers:formHeaders,body:JSON.stringify({source}),
          cache:'no-store',signal:AbortSignal.timeout(10000)});
        // No native attachment catalogue in an independent builder checkout.
        if (reply.status === 404) return;
        if (!reply.ok) throw Error('Не удалось проверить формы этого выпуска.');
        const desk = await reply.json();
        const choices = formChoices(desk,source,view.revision,view.minute);
        await verifyTip(issue);
        if (!current()) return;
        if (!choices) throw Error('Мир или формы изменились. Откройте выпуск заново.');
        box.append(el('h2','Форма для выпуска ' + source.version));
        if (!choices.length) {
          box.append(el('p','Нет подходящих открытых форм владельца. Заголовок и условия должны совпадать с выпуском.'));
        } else {
          const choose = el('select');
          const caption = 'Существующая форма';
          const label = el('label',caption);
          choose.setAttribute('aria-label',caption);
          choose.add(new Option('Выберите форму',''));
          for (const c of choices) {
            const terms = c.unit_minor ? ' · ' + (c.unit_minor/100).toFixed(2) + ' ₴' : '';
            choose.add(new Option(formLabels[c.kind] + ' · ' + c.title + ' · №' +
              c.target.page_id + ', В' + c.target.version + terms,String(c.target.page_id)));
          }
          const attach = button('Прикрепить к выпуску ' + source.version,()=>{
            if (!current()) return;
            const choice = choices.find(c=>String(c.target.page_id) === choose.value);
            if (!choice) return;
            const req = attachCommand(source,choice,desk.revision,desk.minute,crypto.randomUUID());
            confirmText('Прикрепить форму «' + choice.title + '» №' + choice.target.page_id +
              ', версия ' + choice.target.version + ', к выпуску ' + source.version + '?',
              'Номер формы, её условия и прежние квитанции сохранятся. Старая ссылка на форму перестанет принимать ответы. Только в игре.',
              ()=>sendAttachment(req));
          },'primary');
          attach.disabled = true;
          choose.onchange = () => {attach.disabled = !choose.value;};
          label.append(choose);
          box.append(label,attach);
        }
        box.hidden = false;
      } catch(e) {
        if (!current()) return;
        box.replaceChildren(el('h2','Формы выпуска'),
          el('p', e.message),
          button('Проверить формы заново',()=>editor(id)));
        box.hidden = false;
      }
    }

    function refresh() {
      status.textContent = dirty ? 'Не сохранено' : info?.has_draft ? 'Черновик · автор №' + info.author :
        info?.latest_readable ? 'Опубликовано · версия ' + info.latest_readable :
        info?.latest_visible ? 'Выпуск №' + info.latest_visible + ' · закрыт для читателей' :
        id ? 'Снято с публикации' : 'Новая страница';
      status.textContent += ' · ' + (byteSize(content)/1024).toFixed(1) + ' / 32 КиБ';
      aside.replaceChildren(preview(content,'Предпросмотр · вид страницы'));
      if (!id) return;
      tools.hidden = dirty;
    }
    function changed() { dirty = true; refresh(); }
    function renderBlocks(focus) {
      if (diaryEntry) {
        fields.replaceChildren(field(content.blocks[0], 'text', changed, 'Запись для дневника'));
      } else {
        fields.replaceChildren(...content.blocks.map((_,i) => blockEditor(content,i,changed,renderBlocks)));
      }
      if (focus != null) {
        changed();
        (fields.children[focus]?.querySelector('input,textarea,select,button') || kind).focus();
      }
    }
    const top = el('div',null,'row');
    top.append(button('← К списку', () => dirty || retry ? confirm({},()=>list(true)) : list(true)),
      el('small','Режим Бога за №' + actor + ' · правка · только в игре'));
    const title = diaryEntry ? 'Запись в WordPress' : 'Новая страница';
    stage.append(top,el('h1',id ? 'Страница · ' + info.route : title),panel);
    if (!id && !diaryEntry) form.append(field(edits,'route',changed));
    form.append(field(content,'title',changed,'Заголовок страницы'),fields);
    const kind = el('select');
    kind.setAttribute('aria-label','Вид блока');
    for (const [key,title] of Object.entries(kinds)) kind.add(new Option(title,key));
    controls.append(kind,button('+ Добавить блок',()=>{
      if (content.blocks.length>=24) return message('Не более 24 блоков.',true);
      content.blocks.push(block(kind.value,view.minute,owner));
      renderBlocks(content.blocks.length-1);
    }));
    if (!diaryEntry) form.append(controls);
    form.append(status,save,tools);
    form.onsubmit=e=>{
      e.preventDefault();
      if (save.disabled) return;
      if (!content.blocks.length) return message('Добавьте хотя бы один блок.',true);
      request(id ? {kind:'save',payload:{content}} : {kind:'create',payload:{route:edits.route,content}});
    };
    if (info?.latest_readable) {
      tools.append(anchor('Смотреть выпуск ' + info.latest_readable,link(info,info.latest_readable)),
        anchor('Текущая страница',link(info)));
    }
    if (info?.owner) {
      if (info.has_draft) tools.append(button('Опубликовать',()=>request({kind:'publish'}),'primary'));
      if (typeof info.disclose_owner === 'boolean') {
        tools.append(el('p', info.disclose_owner ? 'Владелец и добавленные контакты открыты.'
          : 'Номер владельца и добавленные контакты скрыты для читателей.'),
          button(info.disclose_owner ? 'Скрыть владельца и контакты' : 'Показывать владельца и контакты',
            () => request({kind:'disclose_owner',payload:{allow:!info.disclose_owner}})));
      } else {
        tools.append(el('p', 'Показ владельца и контактов зависит от реестра сайта.'));
      }
      if (info.latest_readable) {
        const attachment = el('section',null,'attachment');
        attachment.hidden = true;
        tools.append(attachment);
        formPicker(attachment);
      }
      if (info.latest_visible) tools.append(button('Снять с публикации',()=>request({kind:'withdraw'})));
      if (info.versions.length && info.has_draft) tools.append(button('Удалить черновик',()=>request({kind:'discard'})));
      if (info.versions.length && !info.has_draft) {
        const version=el('select');
        version.setAttribute('aria-label','Прошлый выпуск');
        for(const v of info.versions) version.add(new Option('Версия '+v,String(v)));
        tools.append(version,button('Выпустить заново',()=>request({kind:'rollback',payload:{version:Number(version.value)}})));
      }
      const editorId = el('input');
      editorId.type='number';
      editorId.min=1;
      editorId.placeholder='№ жителя';
      editorId.setAttribute('aria-label','Номер соавтора');
      tools.append(el('h2','Соавторы'),editorId,button('Пригласить',()=>{
        const n=editorId.valueAsNumber;
        if(!positive(n) || n===actor) return message('Укажите номер другого взрослого жителя.',true);
        request({kind:'collaborate',payload:{editor:n,allow:true}});
      }));
      for(const n of info.editors) tools.append(button('Исключить №'+n,()=>request({kind:'collaborate',payload:{editor:n,allow:false}})));
    }
    panel.append(form,aside);
    renderBlocks();
    refresh();
    form.querySelector('input').focus({preventScroll:true});
  },note);
}

function boot() {
  if (!world_id || !/^[A-Za-z0-9_.-]{1,96}$/.test(world_id)) return failure(Error('Откройте мир в игре.'));
  if (positive(actor)) $('#back').href = '/#/people?r='+actor;
  if (!params.has('page_id') && !params.has('site_id') && !params.has('version')) return list(false);
  const q = {page_id:Number(params.get('page_id')),site_id:Number(params.get('site_id'))};
  if (params.has('version')) q.version=Number(params.get('version'));
  if (!Object.values(q).every(positive)) return failure(Error('Неверная ссылка.'));
  showPage(q);
}
addEventListener('beforeunload',e=>{
  if (dirty || retry || busy) { e.preventDefault(); e.returnValue=''; }
});
addEventListener('pageshow',e=>{if(e.persisted) boot();});
addEventListener('pagehide',clear);
document.addEventListener('visibilitychange',()=>{
  if (document.hidden) {
    dialog.close();
    stage.hidden = notice.hidden = true;
  } else if (verify && !busy) verify();
  else if (!busy) stage.hidden = notice.hidden = false;
});
setInterval(()=>{if (!document.hidden) verify?.();},5000);
boot();
