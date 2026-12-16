import {R,bus} from '../core/store.js';
import {route} from '../core/router.js';
import {consume} from './entry.js';
import {validScope, profiles, page, card, project, checkResolution, navigate,
  change, source, restore, fresh, input, address} from './model.js';
import {blocking, render} from './view.js';

const sheet = document.createElement('link');
sheet.rel = 'stylesheet';
sheet.href = new URL('./browser.css', import.meta.url).href;
document.head.append(sheet);
const storageWarning = 'Только в этом окне: локальное сохранение недоступно. Проверьте настройки браузера.';

function storage(key) {
  let raw;
  try {
    raw = localStorage.getItem(key);
    return {raw};
  } catch { return {warning:storageWarning}; }
}

function save(row) {
  if (row.warning) return;
  const raw = JSON.stringify(row.s);
  try {
    if (localStorage.getItem(row.key) !== row.raw) {
      row.warning = 'Профиль изменён в другом окне. Местные правки не записаны. Обновите окно.';
      return;
    }
    if (raw !== row.raw) {
      localStorage.setItem(row.key,raw);
      row.raw = raw;
    }
    localStorage.setItem(row.prefix,String(row.profile));
  } catch { row.warning = storageWarning; }
}

function load(prefix,id,profile) {
  const pref = storage(prefix);
  if (profile === undefined) profile = profiles[Number(pref.raw)] ? Number(pref.raw) : 0;
  const key = prefix+':'+profile;
  const row = {prefix,key,profile,...storage(key)};
  if (row.warning || pref.warning) return {...row,s:fresh(),warning:storageWarning};
  try { return {...row,s:restore(row.raw,id)}; }
  catch {
    return {...row,s:fresh(),warning:'Данные профиля повреждены. Работа только в памяти; исходные данные не перезаписаны.'};
  }
}

export default function mount(host) {
  const root = document.createElement('div'), view = document.querySelector('#view');
  root.className = 'page b101';
  host.append(root);
  let request, current, last, launched = consume(), scope = launched?.world || R.world.value?.world_id;
  let alive = true, locked = false;
  const active = () => alive && !locked && route.page === 'browser';
  const controller = new AbortController(), options = {signal:controller.signal};
  const field = type => root.querySelector('[data-b101="'+type+'"]');

  function block(title,reason,action) {
    root.removeAttribute('data-screen');
    root.innerHTML = blocking(title,reason,action);
    root.querySelector('h1').focus({preventScroll:true});
    view.scrollTop = 0;
  }
  function forget() {
    if (!alive) return;
    locked = true;
    request?.abort();
    current = last = launched = null;
    block('Мир изменился','Откройте текущий мир заново. Старые вкладки относятся к другому сохранению.','reload');
  }
  function remember() {
    if (current && root.dataset.screen && !current.pane) {
      page(current.s).y = Math.max(0,Math.round(view.scrollTop));
      save(current);
    }
  }
  function draw(action) {
    const {s,pane,doc} = current;
    root.innerHTML = render(current);
    root.dataset.screen = pane || doc?.kind || 'unavailable';
    const tab = root.querySelector('[aria-selected="true"]');
    if (tab) tab.parentNode.parentNode.scrollLeft = tab.parentNode.offsetLeft;
    const target = pane ? field('filter') || field('dismiss') :
      action === 'switch' ? tab : action === 'star' ? field('star') :
      action === 'new' ? field('address') : root.querySelector('h1');
    if (route.r == null && route.c == null) target?.focus({preventScroll:true});
    if (action === 'new') target?.select();
    view.scrollTop = pane ? 0 : page(s).y;
  }

  async function read(path,signal,query) {
    const init = {signal,redirect:'error',cache:'no-store',mode:'same-origin',
      headers:{'x-aiworld-world':scope}};
    if (query) {
      init.method='POST';
      init.headers['content-type']='application/json';
      init.body=JSON.stringify(query);
    }
    const response = await fetch(path,init);
    if (!response.ok) {
      if (response.status===409) throw Error('scope');
      throw Error('load');
    }
    return response.json();
  }

  async function run(intent={}) {
    if (!active()) return;
    remember();
    request?.abort();
    const task = request = new AbortController(), {signal} = task;
    const valid = () => !signal.aborted && active() && request === task;
    last = intent;
    block('Проверяем страницу…','Сверяем адрес и доступ в текущем мире.','cancel');
    const timeout = setTimeout(() => {
      if (valid()) {
        task.abort();
        block('Нет ответа','Проверить страницу не удалось.','retry');
      }
    },12000);
    try {
      const initial = R.world.value || await R.world.ensure();
      if (!valid()) return;
      scope ??= initial?.world_id;
      if (!validScope(scope) || scope !== initial?.world_id) throw Error('scope');
      const prefix = 'aiw.browser101.v1:'+scope+':'+initial.seed;
      let row = current && intent.profile === undefined ? {...current,s:structuredClone(current.s)} :
        load(prefix,scope,intent.profile);
      if (row.prefix !== prefix) throw Error('scope');
      const {s} = row;
      let {ref,query,action,index,pane} = intent;
      let notice = intent.notice || '', matches;
      if (action && !['star','remove','clear'].includes(action)) notice = change(s,action,index) || '';
      if (launched) ref = '/post/'+launched.post;
      const target = ref || page(s).ref;
      if (!query && typeof target === 'object' && !intent.text) query = {op:'follow',link:target};
      const raw = await read('/api/browser',signal,query);
      if (!valid()) return;
      const data = project(raw,scope);
      if (Number(data.seed)!==initial.seed || data.minute < initial.now_minutes ||
          (current && (current.data.seed!==data.seed || current.data.minute>data.minute))) throw Error('scope');
      // Final independent host check: the simulation behind the earlier request
      // may have been detached while it was answering.
      const worlds = await read('/app/api/worlds',signal);
      if (!valid()) return;
      if (worlds.current!==scope || worlds.worlds?.filter(w => w.id===scope).length!==1 ||
          R.world.value?.world_id!==scope || R.world.value.now_minutes>data.minute) throw Error('scope');
      let checked;
      if (query) {
        checked = checkResolution(query,raw.resolution,data);
        if (checked.error) { ref=null; notice=checked.error; }
        else if (intent.ref || query.op==='lookup') ref=checked.ref;
      } else if (intent.text) {
        const result = input(intent.text,data);
        if (result.matches) { matches=result.matches; pane='results'; }
        else if (result.ref) ref=result.ref;
        else notice=result.error || 'Страница недоступна.';
      }
      if (launched && data.posts.get(launched.post)?.author !== launched.author) {
        notice='Пост больше недоступен.'; ref=null;
      }
      launched = null;
      if (ref) {
        if (typeof ref === 'string' && !card(ref,data)) notice='Страница недоступна.';
        else notice=navigate(s,ref,intent.tab) || '';
      }
      const activeRef = page(s).ref;
      const doc = typeof activeRef === 'string' ? card(activeRef,data) :
        checked?.ref === activeRef || (checked?.ref && query?.op === 'follow' && !intent.ref)
          ? card('/post/'+activeRef.destination.id,data) : null;
      if (action==='remove' || action==='clear' || (action==='star' && doc))
        notice=change(s,action,index) || notice;
      const items = pane==='results' ? matches : pane==='history' ? s.history : s.saved;
      current = {...row,data,pane,items,doc,notice};
      save(current);
      draw(action);
    } catch (err) {
      if (!valid()) return;
      if (err.message === 'scope') return forget();
      block('Страница не загружена','Данные не подтверждены. Попробуйте ещё раз.','retry');
    } finally {
      clearTimeout(timeout);
      if (request === task) request = null;
    }
  }

  function cancel() {
    request?.abort();
    request = last = launched = null;
    block('Загрузка отменена','Вкладки и история не изменились.','resume');
  }
  function submit(tab) {
    const text = field('address').value;
    const sim = address(text.trim());
    if (sim && text.length<=196) run({query:{op:'lookup',address:sim},tab});
    else run({text:text || ' ',tab});
  }
  root.addEventListener('submit',e => { e.preventDefault(); submit(false); });
  root.addEventListener('change',e => {
    if (e.target===field('profile')) run({profile:Number(e.target.value)});
  });
  root.addEventListener('input',e => {
    if (e.target!==field('filter')) return;
    const q = e.target.value.trim().toLocaleLowerCase('ru');
    let count = 0;
    for (const li of root.querySelectorAll('li')) {
      li.hidden = !li.querySelector('button').textContent.toLocaleLowerCase('ru').includes(q);
      count += Number(!li.hidden);
    }
    root.querySelector('[data-empty]').hidden = count>0;
  });
  root.addEventListener('click',e => {
    const el = e.target.closest('button[data-b101]');
    if (!el) return;
    const {b101:action,ref,sim} = el.dataset, index = Number(el.dataset.index);
    if (action === 'reload') return location.reload();
    if (action === 'cancel') return cancel();
    if (action === 'resume') return run();
    if (action === 'retry') return run(last);
    const tab = e.ctrlKey || e.metaKey;
    if (action === 'home') return run({ref:'/'});
    if (action === 'link' || action === 'aside') return run({ref,tab:tab || action==='aside'});
    if (action === 'mention' || action === 'mention-tab') {
      if (address(sim)!==sim || current.doc?.kind!=='post') return;
      return run({query:{op:'lookup',address:sim,source:source(scope,current.doc.id)},tab:tab||action==='mention-tab'});
    }
    if (action === 'saved' || action === 'history') return run({pane:action});
    if (action === 'visit') return run({ref:current.items[index],tab});
    if (action === 'remove' || action === 'clear') return run({action,index,pane:current.pane});
    run({action,index});
  });
  document.addEventListener('keydown',e => {
    if (!active() || e.defaultPrevented || document.querySelector('dialog[open]') ||
        route.r!=null || route.c!=null || e.isComposing) return;
    if (e.key==='Escape' && field('cancel')) { e.preventDefault(); return cancel(); }
    if (!current || !root.dataset.screen) return;
    if (e.key==='Enter' && (e.ctrlKey||e.metaKey) && e.target===field('address')) {
      e.preventDefault(); return submit(true);
    }
    if (e.key==='Escape' && current.pane) {e.preventDefault();return run();}
    if (e.altKey && ['ArrowLeft','ArrowRight'].includes(e.key)) {
      e.preventDefault();return run({action:e.key==='ArrowLeft'?'back':'forward'});
    }
    if (e.target.matches('input,select,textarea,[contenteditable]')) return;
    if (e.key==='/' && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();field('address').focus();field('address').select();return;
    }
    if (e.target.getAttribute('role')!=='tab') return;
    const {active:i,tabs} = current.s, n=tabs.length;
    const index = {ArrowLeft:(i+n-1)%n,ArrowRight:(i+1)%n,Home:0,End:n-1}[e.key];
    if (index!=null) {e.preventDefault();run({action:'switch',index});}
    if (e.key==='Delete') {e.preventDefault();run({action:'close',index:i});}
  },options);

  const offWorld = R.world.subscribe(() => {
    if (!active() || !scope) return;
    if (R.world.value?.world_id !== scope) return forget();
    if (current && R.world.value.now_minutes !== current.data.minute) run();
  });
  const offRoute = bus.on('route',() => { if (route.page!=='browser') remember(); });
  const refresh = () => { if (active() && !document.hidden && !request && current) run(); };
  addEventListener('focus',refresh,options);
  addEventListener('pagehide',remember,options);
  document.addEventListener('visibilitychange',() => {
    if (document.hidden && active()) {
      remember(); request?.abort(); request=null;
      block('Просмотр приостановлен','Проверим текущий мир при возврате.','resume');
    } else refresh();
  },options);
  run();
  return {destroy() {
    alive=false;
    request?.abort();
    controller.abort();offWorld();offRoute();
    current=last=launched=null;
  }};
}
