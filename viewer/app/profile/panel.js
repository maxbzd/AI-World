import { bus } from '../core/store.js';
import { route, href } from '../core/router.js';
import { archive, archiveSource, PAGE } from './source.js';
import { target, scope } from './routes.js';
import { content, frame, unavailable } from './render.js';

let installed = null;
// Host hook for a fresh observer projection. No write interface or credentials.
export function installProfileSource(reads) {
  installed = reads;
  bus.emit('profile-update');
  return () => {
    if (installed===reads) {
      installed = null;
      bus.emit('profile-update');
    }
  };
}

function sheet() {
  if (document.getElementById('pf-sheet')) return;
  const link = document.createElement('link');
  link.id = 'pf-sheet';
  link.rel = 'stylesheet';
  link.href = new URL('./profile.css',import.meta.url).href;
  document.head.append(link);
}

function read(source,dest,query,cursor,signal) {
  const {owner_id,account_id,app,post_id,tab} = dest;
  const page = {cursor,limit:PAGE};
  if (post_id) return source.thread?.({app_id:app.app_id,account_id,post_id},signal);
  if (!account_id) return source.catalog({owner_id,service_key:app?.service_key,query,...page},signal);
  const request = {account_id,tab,...page};
  if (tab==='replies' || tab==='reposts') return source.activity?.(request,signal);
  return source.profile(request,signal);
}

export function profilePanel(page,host,view,render) {
  let pending, feed, archiveCache, cursor=null, prev=[], next=null, key='', query='';
  let latest = 0;
  function cancel() {
    ++latest;
    pending?.abort();
    pending = null;
  }
  function resetPages() { cursor = next = null; prev = []; }
  page.cleanup(cancel);
  page.cleanup(bus.on('profile-update',()=>{
    if (route.page!=='social' || !route.params.profiles) return;
    resetPages();
    render();
  }));
  page.on(host,'click',e=>{
    const button = e.target.closest('.pf button');
    if (!button) return;
    if (button.hasAttribute('data-pf-retry')) resetPages();
    else if (button.hasAttribute('data-pf-next') && next!=null) {prev.push(cursor);cursor=next;}
    else if (button.hasAttribute('data-pf-prev') && prev.length) cursor=prev.pop();
    else return;
    key = '';
    render();
  });
  page.on(host,'submit',e=>{
    if (!e.target.matches('.pf-search')) return;
    e.preventDefault();
    query = e.target.querySelector('input').value.trim();
    resetPages();
    render();
  });
  function show(world,sx) {
    sheet();
    cancel();
    const ticket = latest;
    const params = route.params;
    const nextKey = JSON.stringify(params);
    const changed = nextKey!==key;
    if (changed && key) resetPages();
    if (params.account || params.resident) query = '';
    key = nextKey;
    if (!feed) {
      feed = {
        url:href('social',{params:host.querySelector('.rd-social') ? currentFeed : {}}),
        top:view.scrollTop, left:host.querySelector('.rd-rail')?.scrollTop || 0,
        expanded:[...host.querySelectorAll('[data-trail][open]')].map(n=>n.dataset.trail),
        focus:host.contains(document.activeElement) ? document.activeElement.dataset.rdkey : null
      };
    }
    const top = changed ? 0 : view.scrollTop;
    const active = document.activeElement;
    const focus = active.id==='pf-query' && host.contains(active);
    const draft = focus ? active.value : query;
    const position = focus ? active.selectionStart : 0;
    function draw(body,ready=true) {
      if (ticket!==latest) return;
      host.innerHTML = frame(feed.url,body);
      view.scrollTop = top;
      const input = host.querySelector('#pf-query');
      if (ready && focus && input) {
        input.value = draft;
        input.focus({preventScroll:true});
        input.setSelectionRange(position,position);
      } else if (ready && changed) {
        host.querySelector('h1, [role="alert"]')?.focus({preventScroll:true});
      }
    }
    next = null;
    try {
      let source = installed;
      if (!source || params.service===archive.service_key) {
        if (archiveCache?.world!==world || archiveCache.version!==sx.version) {
          archiveCache = {world,version:sx.version,source:archiveSource(world,sx.posts.values())};
        }
        source = archiveCache.source;
      }
      if (source.world_id!==world.world_id) return draw(unavailable());
      const dest = target(world,params,source.apps);
      if (!dest) return draw(unavailable());
      pending = new AbortController();
      const response = read(source,dest,query,cursor,pending.signal);
      if (response?.then) draw('<p role="status">Загружаем профиль…</p>',false);
      Promise.resolve(response).then(result=>{
        if (ticket!==latest || route.page!=='social') return;
        if (result && result.next_cursor!=null && (typeof result.next_cursor!=='string'
          || result.next_cursor===cursor || prev.includes(result.next_cursor))) throw new Error('cursor');
        const body = content({world,source,dest,result,query,previous:prev.length});
        next = result?.next_cursor ?? null;
        draw(body);
      }).catch(failed);
    } catch (e) {
      if (e instanceof TypeError && params.scope!==scope(world)) draw(unavailable());
      else failed();
    }
    function failed() {
      draw('<p role="alert" tabindex="-1">Не удалось загрузить профиль. <button class="btn" data-pf-retry>Повторить</button></p>');
    }
  }
  let currentFeed = {};
  function leave() {
    cancel();
    const saved = feed;
    currentFeed = {...route.params};
    if (!saved) return null;
    key = query = '';
    feed = archiveCache = null;
    resetPages();
    return saved;
  }
  return {show,leave};
}
