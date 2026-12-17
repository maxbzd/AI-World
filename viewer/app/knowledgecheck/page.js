(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const query = byId('query'), file = byId('file'), state = byId('state');
  const rows = byId('rows'), detail = byId('detail'), list = byId('list');
  const choices = {verify:'Проверить ещё', decline:'Не подписываться', follow:'Подписаться'};
  const labels = {primary:'Исходная запись', witness:'Другое свидетельство',
    correction:'Поправка', quote:'Цитата', retelling:'Пересказ'};
  let version = 0, data = null, personal = false;
  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    el.textContent = text;
    return el;
  }
  function date(t) {
    const d = new Date(Date.UTC(2019,0,1) + t*60000);
    return d.toLocaleString('ru-RU', {timeZone:'UTC', dateStyle:'short', timeStyle:'short'});
  }
  function button(label, cb) {
    const b = node('button',label,'link');
    b.addEventListener('click',cb);
    return b;
  }
  function title(p) {
    return p.link ? labels[p.link.origin.relation] : 'Публикация R6';
  }
  function facts(t) {
    return '№'+t.id+' · Автор №'+t.author+' · '+date(t.at_minute)+' · Событие '+t.source_seq+' · v'+t.version;
  }
  function back() {
    const saved = detail.saved;
    detail.hidden = true;
    detail.replaceChildren();
    detail.saved = null;
    list.hidden = false;
    saved?.button.focus({preventScroll:true});
    if (saved) window.scrollTo(0,saved.scroll);
  }
  function inspect(t,b) {
    const post = data.resolve(t);
    detail.saved = {button:b,scroll:window.scrollY};
    list.hidden = true;
    detail.hidden = false;
    const ret = button('← Назад к результатам',back);
    detail.replaceChildren(ret);
    const section = node('article','','card');
    section.append(node('span','Общедоступное · '+title(post),'tag'),
      node('h2',post.topic || 'Без темы'),node('p',post.text),node('div',facts(t),'meta'));
    if (post.link) {
      const l = post.link;
      section.append(node('p','Вопрос: подписаться на жителя №'+data.posts.get(l.claim).link.origin.subject+
        '? Автор '+(l.supports?'поддерживает':'не поддерживает')+' подписку.'));
      const parent = l.origin.parent || l.origin.claim;
      if (parent) section.append(node('small','Связь с публикацией №'+parent.id+
        ' · Корень №'+l.root+' · Событие атрибуции '+l.attributed_seq));
    }
    detail.append(section);
    ret.focus();
  }
  function open(t,label) {
    const b = button(label,() => inspect(t,b));
    return b;
  }
  function render() {
    back();
    rows.replaceChildren();
    byId('public').setAttribute('aria-pressed',String(!personal));
    byId('private').setAttribute('aria-pressed',String(personal));
    const q = query.value.trim().toLocaleLowerCase('ru');
    const matches = p => q.startsWith('№') ? q === '№'+p.target.id
      : (p.topic+' '+p.text).toLocaleLowerCase('ru').includes(q);
    let count = 0;
    if (!personal) {
      for (const p of [...data.posts.values()].reverse()) {
        if (!matches(p)) continue;
        count++;
        const card = node('article','','card');
        card.append(node('span',title(p),'tag'),node('p',p.text),node('div',facts(p.target),'meta'),
          open(p.target,'Открыть запись №'+p.target.id+' →'));
        rows.append(card);
      }
    } else {
      const note = data.actions.some(a => a.kind === 'decide')
        ? ' Индекс отражает позицию, а не достоверность.' : '';
      rows.append(node('p','Житель №'+data.actor+' · Подтверждённые действия.'+note,'note'));
      const seen = new Map();
      for (const a of data.actions) {
        const p = data.resolve(a.target);
        if (a.kind === 'read') seen.set(a.seq, p);
        const related = a.kind === 'decide' ? a.refs.map(ref=>seen.get(ref)) : [];
        if (!matches(p) && !related.some(matches)) continue;
        count++;
        const isRead = a.kind === 'read';
        const card = node('article','','card'+(isRead ? '' : ' decision'));
        card.append(node('span',isRead ? 'Прочитано · '+title(p) : 'Решение по записи №'+p.target.id,'tag'),
          node('div',date(a.at+a.cost)+' · Событие '+a.seq+' · '+a.cost+' мин','meta'));
        if (isRead) {
          card.append(node('p',p.text),open(a.target,'Источник №'+p.target.id+' →'));
        } else {
          const op = a.opinion;
          card.append(node('h2',choices[op.choice]+' · Индекс '+op.index+'/100'),
            node('p','За: '+op.for_count+' · Против: '+op.against_count+
              (a.followed ? ' · Подписка на №'+a.followed+' подтверждена.' : ' · Новой подписки нет.')));
          for (const r of related)
            card.append(open(r.target,'Основание №'+r.target.id+' · '+title(r)+' →'),document.createElement('br'));
        }
        rows.append(card);
      }
      for (const a of data.archive) {
        const p = data.posts.get(a.post);
        if (!matches(p)) continue;
        count++;
        const card = node('article','','card decision');
        card.append(node('span','История R6 · Событие '+a.seq,'tag'),
          node('h2','Подписка на автора №'+a.author+' из публикации'),
          node('div',date(a.at)+' · Нет отдельных данных о поиске или пересмотре мнения.','meta'),
          open(p.target,'Источник №'+a.post+' →'));
        rows.append(card);
      }
    }
    byId('count').textContent = 'Записей: '+count;
    if (!count) rows.append(node('p',q ? 'Ничего не найдено. Попробуйте другую тему.' :
      personal ? 'Нет подтверждённых личных оснований в этом окне.' : 'Публикаций пока нет.','card'));
  }

  function clear() {
    ++version;
    data = null;
    personal = false;
    file.value = query.value = '';
    byId('work').hidden = byId('clear').hidden = true;
    byId('guide').hidden = false;
    rows.replaceChildren();
    detail.replaceChildren();
    detail.saved = null;
    state.textContent = byId('scope').textContent = byId('count').textContent = '';
  }
  file.addEventListener('change',async() => {
    const f = file.files[0];
    if (!f) return;
    clear();
    const mine = version;
    byId('clear').hidden = false;
    state.textContent = 'Проверяем связи…';
    try {
      if (!f.size || f.size>4*1024*1024) throw new Error();
      const text = await f.text();
      if (mine !== version) return;
      data = Knowledge115.verify(JSON.parse(text));
      byId('scope').textContent = data.world+' · '+date(data.minute)+' · Срез '+data.revision+' · '+data.scope.slice(0,8);
      byId('private').disabled = data.actor == null;
      render();
      state.textContent = data.actor == null ? 'Публичный снимок без личных данных.' : '';
      byId('guide').hidden = true;
      byId('work').hidden = false;
      query.focus();
    } catch {
      if (mine !== version) return;
      clear();
      state.textContent = 'Снимок не открыт. Проверьте версию и целостность выгрузки.';
      state.focus();
    }
  });
  byId('clear').addEventListener('click',()=>{ clear(); file.focus(); });
  byId('public').addEventListener('click',()=>{ personal = false; render(); });
  byId('private').addEventListener('click',()=>{ personal = true; render(); });
  query.addEventListener('input',()=>{ if (data) render(); });
  document.addEventListener('keydown',e=>{ if(e.key==='Escape' && !detail.hidden) back(); });
  window.addEventListener('pagehide',clear);
})();
