// No raw world object or write API. Re-query *current* rights on each navigation.
// The host must call refresh() on time, identity or ACL change, or destroy() on exit.
import { findServices, norm } from './catalog.js';

function node(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}
function button(title, onClick, pressed) {
  const el=node('button','',title);
  el.type='button';
  if (pressed !== undefined) el.setAttribute('aria-pressed',String(pressed));
  el.onclick=onClick;
  return el;
}
function stylesheet(host) {
  const root=host.shadowRoot || host.attachShadow({mode:'open'});
  const sheet=node('link');
  sheet.rel='stylesheet';
  sheet.href=new URL('./panel.css',import.meta.url).href;
  const section=node('section','journal');
  root.replaceChildren(sheet,section);
  return section;
}
function card(row, change) {
  const box=node('article',row.format);
  box.dataset.post = row.post_id;
  const head=node('header','byline');
  const profile = change ?
    button(row.author,()=>change({tab:'profile',author:row.account_id})) :
    node('strong','',row.author);
  head.append(node('span','seal',[...row.author][0] || '·'),profile,node('small','',row.label));
  box.append(head);
  if (row.title || row.format==='photo') {
    const art=node('section','art');
    art.append(node('small','',row.format==='photo'?'Эскизы альбома':'Раскадровка · без медиа'),
      node('h3','',row.title || row.topic));
    if (row.duration_minutes) art.append(node('span','duration',row.duration_minutes+' мин'));
    if (row.stage) art.append(node('span','duration',
      {scheduled:'Анонс',live:'Идёт эфир в игре',replay:'Повтор'}[row.stage]));
    box.append(art);
  }
  if (row.series && change) box.append(button(row.series+' · №'+row.episode,
    ()=>change({tab:'playlist',series:row.series,author:row.account_id})));
  box.append(node('p','copy',row.text));
  if (row.scenes) {
    const parts=node('ol','scenes');
    for (const scene of row.scenes) parts.append(node('li','',scene));
    box.append(parts);
  }
  if (row.remaining) box.append(node('small','amber','Осталось '+row.remaining+' игровых мин'));
  if (row.origin && change) {
    const origin=node('aside','origin');
    origin.append(button('Источник · '+row.origin.author,
      ()=>change({tab:'profile',author:row.origin.account_id})), node('p','',row.origin.text),
      button('К оригиналу №'+row.origin.post_id,
        ()=>change({tab:'post',post_id:row.origin.post_id})));
    box.append(origin);
  }
  for (const comment of row.comments || []) {
    const line=node('p',comment.parent_id ? 'reply nested' : 'reply');
    line.append(node('strong','',comment.author+'  '),document.createTextNode(comment.text));
    box.append(line);
  }
  const meta=node('footer');
  meta.append(node('span','',row.topic ? '#'+row.topic : '№'+row.post_id));
  if (row.prices) meta.append(node('span','',
    'Подготовка '+row.prices.prepare+' · чтение '+row.prices.read+' мин'));
  if (row.visibility && row.visibility !== 'public') meta.append(node('span','',
    {group:'Только участники',private:'Личное',followers:'Для подписчиков'}[row.visibility]));
  if (row.stamp) meta.append(node('span','',row.stamp));
  box.append(meta);
  return box;
}

export function mountFormats(host, source) {
  const section=stylesheet(host);
  const brand=node('p','kicker','AI WORLD   /   ИГРОВОЙ МИР');
  const info=node('p','hint',source.notice);
  const title=node('h2');
  const picker=node('nav','platforms');
  picker.setAttribute('aria-label','Площадки');
  const controls=node('nav','tabs');
  controls.setAttribute('aria-label','Раздел ленты');
  const search=node('form','search');
  const input=node('input');
  input.type='search'; input.maxLength=128;
  input.placeholder='Площадка или публикация';
  input.setAttribute('aria-label',input.placeholder);
  const submit=node('button','','Найти');
  submit.type='submit';
  search.append(input,submit);
  const result=node('div','items');
  const summary=node('h3','summary');
  summary.tabIndex=-1;
  summary.setAttribute('aria-live','polite');
  section.append(brand,info,picker,title,controls,search,summary,result);
  let selected=null, where=null;
  const back=[];
  const go=(target,remember=true)=>{
    if (remember && where) back.push(where);
    where=target;
    refresh();
    summary.focus({preventScroll:true});
  };
  function select(app) {
    selected=app.app_id;
    where=null; back.length=0;
    input.value='';
    go(source.tabs(app)[0].query,false);
  }
  function refresh() {
    // Dispose the previous content first, including on errors or revocation.
    result.replaceChildren();
    picker.replaceChildren();
    controls.replaceChildren();
    title.textContent=''; summary.textContent='';
    try {
      const apps=source.services().filter(a=>a.status==='live');
      const app=apps.find(a=>a.app_id===selected);
      if (!app) {
        if (apps.length) {selected=apps[0].app_id;where=source.tabs(apps[0])[0].query; back.length=0; refresh(); return;}
        summary.textContent='Нет доступных площадок.'; return;
      }
      picker.replaceChildren(...apps.map(a=>button(a.name,()=>select(a),a===app)));
      const tabs=source.tabs(app);
      title.textContent=app.name;
      const label=tabs.find(t=>t.query.tab===where.tab &&
        (t.query.room ?? null)===(where.room ?? null))?.name;
      const actions=tabs.map(t=>button(t.name,()=>go(t.query),t.name===label));
      if (back.length) actions.push(button('Назад',()=>go(back.pop(),false)));
      controls.replaceChildren(...actions);
      const rows=source.read({app_id:selected,...where});
      summary.textContent=(label || {profile:'У автора',search:'Поиск',playlist:'Серия',post:'Оригинал'}[where.tab] ||
        'Лента')+' · '+rows.length;
      result.className='items '+app.layout;
      result.replaceChildren(...rows.map(p=>card(p,go)));
      if (!rows.length) result.append(node('p','hint','Нет доступных публикаций в этом разделе.'));
    } catch {
      result.replaceChildren();
      summary.textContent='Не удалось проверить доступ. Откройте раздел ещё раз.';
    }
  }
  search.onsubmit=e=>{
    e.preventDefault();
    const query=input.value.trim();
    if (!query) {refresh();return;}
    const match=findServices(source.services(),query).find(a=>
      [a.name,a.service_key,...a.aliases].some(name=>norm(name)===norm(query)));
    if (match) select(match);
    else go({tab:'search',query});
  };
  refresh();
  return {refresh, destroy(){host.shadowRoot.replaceChildren();}};
}

// Optional read-only archive attached to the real R6 feed on a disposable copy.
// Do not assign pre-V7 posts or calculated reactions to new services.
export function mountArchive(host, posts) {
  const section=stylesheet(host);
  section.classList.add('archive');
  section.append(node('p','kicker','AI WORLD   /   АРХИВ R6'),
    node('h2','','Публикации до разделения площадок'));
  const grid=node('div','items');
  for (const p of posts.slice(0,3)) grid.append(card({format:'short_text',post_id:p.id,
    label:'№'+p.id,author:p.author_name || 'Житель №'+p.author,text:p.text,
    topic:p.topic, stamp:p.when || p.date},null));
  section.append(grid);
}
