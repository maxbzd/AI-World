// Local game only. No untrusted markup, no background resident actions.
'use strict';
const $ = id => document.getElementById(id);
const world = new URL(location.href).searchParams.get('id');
const panes = $('pane'), notice = $('notice'), roles = $('roles');
const label = { dispatch: 'Запись', post: 'Пост', document: 'Документ', page: 'Страница' };
const ref = s => label[s.kind] + ' №' + s.id + (s.site_id ? ' · сайт ' + s.site_id : '') + ' / v' + s.version;
const same = (a,b) => a.kind === b.kind && a.id === b.id && a.version === b.version && a.site_id === b.site_id;
const info = {
  no_source: 'Нужен доступный источник в поддержку статьи.',
  unread: 'Сначала прочитайте статью и указанные источники от лица выбранного жителя.',
  stale: 'Мир изменился. Заново откройте статью.',
  conflict: 'Запись уже существует или изменений нет.',
  unavailable: 'Нет доступа к этой записи.',
  invalid: 'Проверьте поля и ссылки. В статье нельзя повторять один источник дважды.',
  full: 'Достигнут лимит раздела.'
};
let view = null, actor = null, page = null, source = null, tab = 'article', before = null;
let epoch = 0, busy = false, watching = false, retry = null;

function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function row(...children) {
  const el = node('div',null,'flow');
  el.append(...children);
  return el;
}
function button(title, click, cls) {
  const b = node('button',title,cls);
  b.type = 'button';
  b.onclick = click;
  return b;
}
function field(form, id, title, limit, value='', lines=0) {
  const l = node('label',title);
  const el = node(lines ? 'textarea' : 'input');
  if (lines) el.rows = lines;
  el.id = id;
  el.maxLength = limit;
  el.required = true;
  el.value = value;
  l.append(el);
  form.append(l);
  return el;
}
function submit(form,title,go) {
  const ok = node('button',title,'primary');
  ok.type = 'submit';
  form.append(ok);
  form.onsubmit = e => { e.preventDefault(); go(); };
}
function nameOf(id) {
  const n = view.people.find(r => r.id === id);
  return (n?.name || 'Житель') + ' №' + id;
}
function known(s) {
  return view.notebook?.known.some(k => same(s,k.source));
}
function mode() {
  return {world_id:world, actor, confirm_god:actor !== null};
}
async function api(body) {
  const resp = await fetch('/app/api/wiki', {
    method:'POST', cache:'no-store',
    headers:{'X-AIWorld':'1','Content-Type':'application/json'},
    body:JSON.stringify(body), signal:AbortSignal.timeout(15000)
  });
  if (!resp.ok) throw Error('unavailable');
  return resp.json();
}
function clear(msg) {
  view = null;
  panes.replaceChildren();
  panes.inert=false;
  roles.replaceChildren();
  $('clock').textContent='';
  notice.textContent=msg;
}
function failure(msg) {
  epoch++;
  busy=false;
  clear(msg);
  notice.append(row(button('Обновить',()=>load())));
  if (retry) notice.append(button('Проверить тот же запрос',()=>apply(retry.action,retry)));
}
async function load(message='') {
  const ticket = ++epoch;
  busy=true;
  clear('Загружаем доступные записи…');
  try {
    const data=await api({op:'view', ...mode(), article:page, source, before});
    if (ticket !== epoch) return;
    if (data.world_id !== world || data.actor !== actor) throw Error('scope');
    // A page may have been closed in another window while its reply
    // was in flight. Never paint that reply, even for one poll interval.
    const state=await api({op:'check',world_id:world});
    if (ticket !== epoch) return;
    if (state.world_id!==world || state.revision!==data.revision || state.now_minute!==data.now_minute) {
      return failure('Записи устарели. Обновите страницу.');
    }
    view=data;
    busy=false;
    notice.textContent=message;
    render();
  } catch {
    if (ticket === epoch) failure('Не удалось открыть записи. Проверьте, открыт ли этот мир и включена ли энциклопедия.');
  }
}
function go(where, id=page, link=null, cursor=null) {
  page=id;
  tab=where;
  source=link;
  before=cursor;
  retry=null;
  return load();
}
async function apply(action, previous=null) {
  if (busy || !actor || (!view && !previous)) return;
  const request=previous || {
    world_id:world, actor, request_id:crypto.randomUUID(),
    expected_revision:view.revision, expected_minute:view.now_minute, action
  };
  const ticket=++epoch;
  busy=true;
  panes.inert=true;
  roles.inert=true;
  notice.textContent='Проверяем действие…';
  try {
    const result=await api({op:'command',...mode(),request});
    if (ticket !== epoch) return;
    retry=null;
    if (!result.accepted) {
      const error=info[result.reason] || 'Действие отклонено.';
      if (view && ['no_source','invalid','conflict','full'].includes(result.reason)) {
        busy=false;
        notice.textContent=error;
        notice.scrollIntoView({block:'nearest'});
        return;
      }
      return load(error);
    }
    const seq=result.event_refs[0];
    switch(action.kind) {
      case 'write':
        page=action.target?.id || seq;
        tab='article';
        break;
      case 'dispatch': case 'withdraw':
        tab='sources'; source=null; before=null;
        break;
      case 'close': page=null; tab='article'; break;
      case 'revert': tab='versions'; break;
    }
    return load((result.reason==='replayed' ? 'Запись уже внесена' : 'Готово')+' · событие №'+seq+' · 0 мин · 0 ₴');
  } catch {
    if (ticket === epoch) {
      retry=request;
      failure('Нет ответа. Неизвестно, записано ли действие. Повторная проверка не создаст дубликат.');
    }
  } finally {
    roles.inert=false;
    panes.inert=false;
  }
}
function perspective() {
  const list=node('select');
  list.id='actor';
  list.setAttribute('aria-label','Вымышленный житель');
  for (const p of view.people) list.add(new Option(nameOf(p.id),p.id));
  if (actor) {
    list.value=actor;
    list.onchange=()=>{
      panes.inert=Number(list.value)!==actor;
      notice.textContent=panes.inert ? 'Чтобы действовать за другого жителя, нажмите «Сменить жителя».' : '';
    };
  }
  const choose=button(actor ? 'Сменить жителя' : 'Режим Бога',()=>{
    if (!list.value) return;
    actor=Number(list.value);
    go('article',page);
  });
  const line=row(list,choose);
  if (actor) line.append(button('Выйти',()=>{actor=null; go('article',page);}));
  roles.append(line,node('small',actor ? 'Режим Бога · '+nameOf(actor)+' · действия за жителя, 0 мин / 0 ₴'
    : 'Наблюдение · переходы не считаются чтением'));
}
function sidebar() {
  const nav=node('nav',null,'side');
  nav.setAttribute('aria-label','Энциклопедия');
  nav.append(button('Источники',()=>go('sources'),tab==='sources'?'selected':''));
  if (actor) nav.append(button('+ Статья',()=>go('edit',null),'primary'));
  const input=node('input');
  input.type='search';
  input.placeholder='Поиск по заголовку';
  input.setAttribute('aria-label',input.placeholder);
  const shelves=node('select');
  shelves.setAttribute('aria-label','Сборники жителей');
  shelves.add(new Option('Все сборники',''));
  for (const owner of new Set(view.pages.map(c=>c.owner))) shelves.add(new Option(nameOf(owner),owner));
  const index=node('div',null,'index');
  const filter=()=>{
    const q=input.value.trim().toLocaleLowerCase('ru');
    index.replaceChildren();
    for (const c of view.pages.filter(c=>(!shelves.value || c.owner===Number(shelves.value)) && c.title.toLocaleLowerCase('ru').includes(q))) {
      const b=button(c.title+' · №'+c.target.id+' / v'+c.target.version,()=>go('article',c.target.id),c.target.id===page?'selected':'');
      b.dataset.article=c.target.id;
      index.append(b);
    }
    if (!index.childElementCount) index.append(node('small',q?'Ничего не найдено':'Статей пока нет'));
  };
  input.oninput=filter;
  shelves.onchange=filter;
  filter();
  nav.append(input,shelves,index);
  return nav;
}
function sourceLink(s) {
  return button(ref(s),()=>go('sources',page,s),'link');
}
function sourcePane(sheet) {
  sheet.append(node('span','Публичные материалы','kicker'),node('h2','Источники'));
  if (page) sheet.append(button('← К статье',()=>go('article')));
  if (source) {
    sheet.append(button('Все записи',()=>go('sources')));
    if (!view.source) {
      sheet.append(node('p','Запись недоступна.'));
      return;
    }
    showSource(sheet,view.source);
  } else {
    sheet.append(node('p','Внешние сайты не открываются. Житель может ссылаться только на свою запись или на источник, который прочитал.','meta'));
  }
  if (actor && (!source || known(source))) {
    const form=node('form');
    const fieldText=field(form,'dispatch',source?'Пересказ со ссылкой на '+ref(source):'Новая запись жителя',500,'',3);
    submit(form,source?'Опубликовать пересказ':'Опубликовать запись',
      ()=>apply({kind:'dispatch',text:fieldText.value,from:source}));
    sheet.append(form);
  }
  if (!source) {
    for (const d of view.dispatches) showSource(sheet,d);
    if (view.dispatches.length === 32) sheet.append(button('Раньше',()=>go('sources',page,null,view.dispatches.at(-1).source.id)));
    if (before) sheet.append(button('К новым записям',()=>go('sources')));
    if (view.posts.length) sheet.append(node('h3','Недавние посты в мире'));
    for (const p of view.posts) showSource(sheet,p);
  }
}
function showSource(sheet,item) {
  const s=item.source;
  const card=node('div',null,'piece');
  card.dataset.source=s.kind+'-'+s.id;
  card.append(sourceLink(s),node('small',' · '+nameOf(item.author)+' · мин. '+item.at),node('p',item.text));
  for (const from of item.chain) card.append(row(node('small','↳'),sourceLink(from)));
  const controls=row();
  if (actor && !known(s)) controls.append(button('Прочитать источник',()=>apply({kind:'inspect',source:s})));
  if (actor && known(s) && !source) controls.append(button('Пересказать',()=>go('sources',page,s)));
  if (actor && known(s)) controls.append(node('small','В записях жителя'));
  if (s.kind==='dispatch' && item.author===actor) controls.append(button('Отозвать',()=>{
    if (confirm('Отозвать запись и скрыть зависящие публикации?')) apply({kind:'withdraw',source:s});
  },'danger'));
  card.append(controls);
  sheet.append(card);
}
function articleForm(sheet,current) {
  sheet.append(node('span',current?'Правка статьи':'Новая статья','kicker'),node('h2',current?.title || 'Внести сведения'));
  const list=view.notebook.known;
  if (!list.length) {
    sheet.append(node('p','Сначала создайте или прочитайте источник.'),button('К источникам',()=>go('sources')));
    return;
  }
  const form=node('form');
  const title=field(form,'title','Заголовок',90,current?.title);
  const body=field(form,'body','Что утверждает эта версия?',2000,current?.body,5);
  const reason=field(form,'reason','Основание правки',180);
  form.append(node('h3','Источники · до восьми ссылок'));
  const rows=list.map(item=>{
    const l=node('label',ref(item.source)+' · '+item.snippet);
    const select=node('select');
    const prev=current?.citations.find(c=>same(c.source,item.source));
    for (const [code,str] of [['','Не ссылаться'],['for','В поддержку'],['against','Против']])
      select.add(new Option(str,code));
    select.value=prev?(prev.against?'against':'for'):'';
    select.dataset.cite=String(item.source.id);
    l.append(select);
    form.append(l);
    return {item,select};
  });
  submit(form,'Сохранить версию',()=>{
    const citations=rows.filter(r=>r.select.value).map(r=>({source:r.item.source,against:r.select.value==='against'}));
    apply({kind:'write',target:current?.target||null,title:title.value,body:body.value,reason:reason.value,citations});
  });
  sheet.append(form,button('Отмена',()=>go('article')));
}
function discussion(sheet,v) {
  for (const c of view.page.comments) {
    const note=node('div',null,'piece');
    note.append(node('small','v'+c.target.version+' · '+nameOf(c.author)+' · событие №'+c.seq),
      node('p',(c.citation.against?'Возражение: ':'В поддержку: ')+c.text),sourceLink(c.citation.source));
    sheet.append(note);
  }
  if (!view.page.comments.length) sheet.append(node('p','Обсуждение пока пусто.'));
  if (!actor) return;
  if (!hasRead(v)) return readHint(sheet,v);
  const list=view.notebook.known;
  if (!list.length) return sheet.append(button('Сначала прочитать источник',()=>go('sources')));
  const form=node('form');
  const text=field(form,'talk','Ваш довод',500,'',3);
  const select=node('select');
  select.id='evidence';
  select.setAttribute('aria-label','Источник довода');
  for(const i of list) select.add(new Option(ref(i.source)+' · '+i.snippet));
  const stance=node('select');
  stance.id='stance';
  stance.setAttribute('aria-label','Позиция');
  stance.add(new Option('Возражение','against'));
  stance.add(new Option('В поддержку','for'));
  form.append(select,stance);
  submit(form,'Добавить довод',()=>apply({kind:'talk',target:v.target,text:text.value,
    citation:{source:list[select.selectedIndex].source,against:stance.value==='against'}}));
  sheet.append(form);
}
function showVersions(sheet,v) {
  const versions=view.page.versions;
  const labelOf=e=>'v'+e.target.version+' · '+nameOf(e.author)+' · событие №'+e.seq;
  const compare=node('div',null,'diff');
  const pick=node('select'), right=node('select');
  pick.setAttribute('aria-label','Ранняя версия');
  right.setAttribute('aria-label','Поздняя версия');
  for(const {edition:e} of versions.slice(0,-1)) pick.add(new Option(labelOf(e)));
  for(const {edition:e} of versions.slice(1)) right.add(new Option(labelOf(e)));
  if (pick.options.length) {
    const picks=node('div',null,'compare-picks');
    picks.append(pick,right);
    sheet.append(node('h3','Сравнить версии'),picks);
    pick.selectedIndex=pick.options.length-1;
    right.selectedIndex=right.options.length-1;
  }
  const draw=()=>{
    compare.replaceChildren();
    const old=versions[pick.selectedIndex]?.edition;
    const recent=versions[right.selectedIndex+1].edition;
    for(const item of [old,recent].filter(Boolean)) {
      const el=node('section',null,'piece');
      el.append(node('small',labelOf(item)),node('h3',item.title),node('p',item.body),
        node('p','Основание: '+item.reason,'meta'));
      for(const c of item.citations) el.append(row(node('small',c.against?'Против':'В поддержку'),sourceLink(c.source)));
      if (item.restored) el.append(node('p','Возврат к v'+item.restored));
      if (item===old && actor) {
        if (!hasRead(v) || !item.citations.every(c=>known(c.source))) {
          el.append(node('p','Для возврата прочитайте текущую версию и источники прежней.','meta'));
        } else {
          const form=node('form');
          const reason=field(form,'undo','Причина возврата',180);
          submit(form,'Вернуть v'+item.target.version,()=>apply({kind:'revert',target:v.target,restore:item.target.version,reason:reason.value}));
          el.append(form);
        }
      }
      compare.append(el);
    }
  };
  pick.onchange=()=>{
    if (pick.selectedIndex>right.selectedIndex) right.selectedIndex=pick.selectedIndex;
    draw();
  };
  right.onchange=()=>{
    if (pick.selectedIndex>right.selectedIndex) pick.selectedIndex=right.selectedIndex;
    draw();
  };
  draw();
  sheet.append(compare,node('h3','История'));
  for(const {edition:e} of [...versions].reverse())
    sheet.append(node('p',labelOf(e)+' · '+e.reason+(e.restored?' (возврат к v'+e.restored+')':'')));
}
function memory() {
  return view.notebook?.read.find(i=>i.target.id===page);
}
function hasRead(v) {
  return memory()?.target.version===v.target.version;
}
function readHint(sheet,v) {
  sheet.append(node('p','Для участия жителю нужно прочитать текущую версию.'),
    button('Прочитать статью',()=>apply({kind:'read',target:v.target}),'primary'));
}
function article(sheet) {
  const article=view.page;
  if (!article) {
    if (tab==='edit' && actor && !page) return articleForm(sheet,null);
    sheet.append(node('span','Архив мира','kicker'),
      node('h2',page?'Статья недоступна':view.pages.length?'Выберите статью':'Первая статья'),
      node('p','Для начала выберите жителя в режиме Бога, откройте источники и опубликуйте первую запись. В этом режиме вы сами задаёте его действия.'),
      button('Открыть источники',()=>go('sources',null)));
    return;
  }
  const {edition:v,roots}=article.versions.at(-1);
  sheet.append(node('span','Статья №'+page+' / v'+v.target.version+' · '+nameOf(v.author)+' · событие №'+v.seq,'kicker'),node('h2',v.title));
  const tabs=row();
  tabs.classList.add("edition-tabs");
  const choices=[['article','Статья'],['talk','Спор · '+article.comments.length],['versions','Версии · '+article.versions.length]];
  if(actor) choices.push(['edit','Править']);
  for(const [k,text] of choices) tabs.append(button(text,()=>go(k),tab===k?'selected':''));
  sheet.append(node('p','Сборник · '+nameOf(article.owner),'meta'),tabs);
  if(tab==='versions') return showVersions(sheet,v);
  if(tab==='talk') return discussion(sheet,v);
  if(tab==='edit' && actor) return hasRead(v) ? articleForm(sheet,v) : readHint(sheet,v);
  const disputed=article.comments.some(c=>c.target.version===v.target.version && c.citation.against) || v.citations.some(c=>c.against);
  if(disputed) sheet.append(node('p','Версия оспаривается. Проверьте основания в обсуждении.','strip dispute'));
  sheet.append(node('div',v.body,'prose'),node('p','Основание: '+v.reason,'meta'),
    node('h3','Ссылок: '+v.citations.length+' · Первоисточников: '+roots));
  if(roots<v.citations.length) sheet.append(node('small','У нескольких ссылок общий первоисточник.'));
  for (const c of v.citations) {
    const item=article.sources.find(d=>same(d.source,c.source));
    const el=node('div',null,'piece');
    el.append(row(node('small',c.against?'Против':'В поддержку'),sourceLink(c.source),
      node('small','· '+nameOf(item.author))),node('p',item.text));
    if(!same(item.root,item.source)) el.append(row(node('small','Первоисточник →'),sourceLink(item.root)));
    sheet.append(el);
  }
  if(actor) {
    const m=memory();
    sheet.append(node('h3','Личные записи · '+nameOf(actor)),
      node('p',m?'Прочитана v'+m.target.version+' · '+(m.disputed?'Есть возражение':'Предварительное мнение')+
        (m.view_changed?' · Пересмотрено после v'+m.prior_version:'')+' · событие №'+m.seq:'Статья ещё не прочитана.','strip'));
    const line=row(button(hasRead(v)?'Перечитать':'Прочитать статью',()=>apply({kind:'read',target:v.target}),'primary'));
    if (article.owner===actor) line.append(button('Закрыть статью',()=>{
      if(confirm('Скрыть все версии статьи и обсуждение? Вернуть доступ нельзя.')) apply({kind:'close',target:v.target});
    },'danger'));
    sheet.append(line);
  }
}
function render() {
  $('clock').textContent=view.date+' · мин. '+view.now_minute+' · Журнал №'+view.revision;
  perspective();
  const sheet=node('section',null,'sheet');
  panes.append(sidebar(),sheet);
  if(tab==='sources') sourcePane(sheet); else article(sheet);
  sheet.tabIndex=-1;
  sheet.focus({preventScroll:true});
  if (sheet.getBoundingClientRect().top < 0) sheet.scrollIntoView();
}
document.addEventListener('keydown',e=>{
  if (e.key!=='Escape' || busy || e.target.matches('input,textarea,select')) return;
  if(tab!=='article') go('article'); else location.href='./#worlds';
});
// Never reuse a cached private view across tab history, a world switch or a
// newer journal revision. Recheck links through the API on every navigation.
function suspend() {
  epoch++;
  retry=null;
  busy=false;
  clear('Проверяем доступ…');
}
addEventListener('pagehide',suspend);
addEventListener('pageshow',e=>{ if(e.persisted) load(); });
document.addEventListener('visibilitychange',()=>{if(document.hidden) suspend(); else load();});
setInterval(async()=>{
  if(!view || busy || watching || document.hidden) return;
  const ticket=epoch;
  watching=true;
  try {
    const state=await api({op:'check',world_id:world});
    if(ticket===epoch && (state.revision!==view.revision || state.now_minute!==view.now_minute || state.world_id!==world))
      failure('Состояние изменилось. Обновите записи.');
  } catch {
    if(ticket===epoch) failure('Доступ изменился. Обновите записи.');
  } finally {watching=false;}
},2000);
load();
