// Read-only widget. The host binds the principal; this module never sends
// a mutation, executes post markup, or restores a cached thread as authority.
const labels = {comments:'Ответы', likes:'Лайки', reposts:'Репосты', quotes:'Цитаты', copies:'На других площадках'};
const names = {x:'X (Twitter)', threads:'Threads', telegram:'Telegram', discord:'Discord', instagram:'Instagram',
  youtube:'YouTube', tiktok:'TikTok', r6_history:'Архив R6'};
const element = (tag, cls, text) => {
  const el = document.createElement(tag);
  if (cls) el.className = 'd83-' + cls;
  if (text != null) el.textContent = String(text);
  return el;
};
function button(name, fn, cls='link') {
  const b = element('button',cls,name);
  b.type='button';
  b.addEventListener('click',fn);
  return b;
}
const clamp = n => Math.max(0, Math.min(n||0, 4));

/**
 * thread({post_id,tab,after,limit,signal}) returns a freshly authorized
 * Thread. Other tabs additionally supply items + next from reaction_page.
 * Bind a revision for changing worlds and call invalidate() on ACL changes.
 */
export function mountDiscussion(root, {post_id,thread,profile,onOpen}) {
  let request, active, cursor, loaded=0, version;
  const rows = new Map();
  root.classList.add('d83');
  const person = a => {
    const who = profile ? button('',()=>profile(a),'person') : element('div','person');
    const monogram = element('span','face',a.display_name.trim().slice(0,1));
    monogram.dataset.hue=String(a.account_id % 4);
    monogram.setAttribute('aria-hidden','true');
    who.append(monogram,element('b',null,a.display_name),element('span','handle','@'+a.handle));
    return who;
  };
  function showEntry(record, tab) {
    const row=element('article','entry');
    row.dataset.event=String(record.event_id);
    row.dataset.level=String(clamp(record.depth));
    row.tabIndex=-1;
    if(record.parent_missing) row.append(element('div','missing','Родительская реплика недоступна'));
    if(record.parent_id && rows.has(record.parent_id)){
      const {node,name}=rows.get(record.parent_id);
      row.append(button('Ответ на реплику @'+name,()=>{node.focus();node.scrollIntoView({block:'center'});},'parent'));
    }
    row.append(person(record.actor));
    if(record.text)row.append(element('p','reply',record.text));
    if(record.new_post_id){
      row.append(button(tab==='quotes'?'Открыть ветку цитаты':'Открыть отдельную запись',()=>open(record.new_post_id)));
    }else if(tab==='reposts'){
      row.append(button('Открыть первоисточник',()=>open(record.origin_post_id)));
    }
    rows.set(record.event_id,{node:row,name:record.actor.handle});
    return row;
  }
  function renderThread(data,tab) {
    const {account,post,counts}=data;
    const box=element('header','post');
    const line=element('div','line');
    line.append(element('span','service',names[account.service_key]||account.service_key));
    const flavor=post.origin_post_id ? (data.publication_kind==='copy'?'Отдельная публикация':'Цитата') :
      post.visibility==='group'?'Закрытая комната':post.format==='channel'?'Канал':post.visibility==='followers'?'Для подписчиков':'Публикация';
    line.append(element('span','flavor',flavor));
    box.append(line,person(account),element('p','lead',post.text));
    if (post.origin_post_id)box.append(button('К первоисточнику',()=>open(post.origin_post_id),'origin'));
    if (post.estimated_likes!=null||post.estimated_comments!=null){
      const values=[];
      if(post.estimated_likes!=null)values.push('лайки: '+post.estimated_likes);
      if(post.estimated_comments!=null)values.push('комментарии: '+post.estimated_comments);
      box.append(element('p','estimate','Расчёт R6 · '+values.join(' · ')+'. Это оценка, а не список реакций жителей.'));
    }
    const nav=element('nav','tabs');
    nav.setAttribute('aria-label','Подтверждённые действия');
    for(const [key,name] of Object.entries(labels)){
      if(!counts[key] && key!=='comments')continue;
      const b=button(name+' · '+counts[key],()=>open(post.post_id,key),'tab');
      b.dataset.tab=key;
      b.setAttribute('aria-pressed',String(tab===key));
      nav.append(b);
    }
    box.append(nav);
    const list=element('div','list');
    list.setAttribute('aria-label',labels[tab]);
    const more=element('footer','foot');
    root.replaceChildren(box,list,more);
    root.dataset.post=String(post.post_id);
    root.dataset.tab=tab;
    onOpen?.(post.post_id);
  }
  async function open(id,tab='comments',after=0) {
    request?.abort();
    const current=request=new AbortController();
    if(!after){
      active=id;cursor=0;loaded=0;rows.clear();
      root.replaceChildren(element('p','status','Открываем обсуждение…'));
      delete root.dataset.post;
    }
    root.setAttribute('aria-busy','true');
    try{
      const data=await thread({post_id:id,tab,after,limit:17,signal:current.signal});
      if(current.signal.aborted)return;
      if(!data || data.post.post_id!==id || active!==id)throw Error('unavailable');
      if(after && version!==data.revision)return open(id,tab);
      if(!after){version=data.revision;renderThread(data,tab);}
      const list=root.querySelector('.d83-list');
      const entries=tab==='comments'?data.comments:data.items;
      const frag=document.createDocumentFragment();
      const next=data.next;
      if(next!=null && (!Number.isSafeInteger(next)||next<=after))throw Error('cursor');
      for(const r of entries){
        if(rows.has(r.event_id)) throw Error('duplicate');
        frag.append(showEntry(r,tab));
      }
      const first=frag.firstChild;
      list.append(frag);
      loaded+=entries.length;
      cursor=next;
      const footer=root.querySelector('.d83-foot');
      footer.replaceChildren();
      if(!loaded)footer.append(element('p','empty','Подтверждённых ответов пока нет.'));
      if(cursor!=null)footer.append(button('Показать ещё · '+loaded+' из '+data.counts[tab],()=>open(id,tab,cursor),'more'));
      if(after && first)first.focus({preventScroll:true});
    }catch(e){
      if(!current.signal.aborted){
        rows.clear();
        delete root.dataset.post;
        root.replaceChildren(element('p','status','Обсуждение недоступно.'),button('Проверить доступ',()=>open(id)));
      }
    }finally{
      if(!current.signal.aborted)root.removeAttribute('aria-busy');
    }
  }
  open(post_id);
  return {
    open, invalidate:()=>open(active),
    dispose(){request?.abort();rows.clear();root.replaceChildren();delete root.dataset.post;root.removeAttribute('aria-busy');}
  };
}
