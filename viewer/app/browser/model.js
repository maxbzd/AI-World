// No network URL parser: only explicit R6 paths, names and #100 ASCII addresses.
export const profiles = ['Chrome', 'Firefox', 'Safari', 'Microsoft Edge'];
const natural = n => Number.isSafeInteger(n) && n >= 0;
const positive = n => natural(n) && n > 0;
const plain = (s, max) => typeof s === 'string' && s.length <= max;
const exact = (o, keys) => o && typeof o === 'object' && !Array.isArray(o) &&
  Object.keys(o).length === keys.split(' ').length && keys.split(' ').every(k => Object.hasOwn(o,k));
export const validScope = s => plain(s, 96) && /^[A-Za-z0-9_.-]+$/.test(s);
export const key = ref => typeof ref === 'string' ? ref : ref.address;
export const same = (a,b) => a === b || Boolean(a && b && typeof a === 'object' && typeof b === 'object' &&
  Array.isArray(a) === Array.isArray(b) && Object.keys(a).length === Object.keys(b).length &&
  Object.keys(a).every(k => Object.hasOwn(b,k) && same(a[k],b[k])));

export function address(raw) {
  if (!plain(raw,196) || !/^[a-zA-Z0-9./_-]+$/.test(raw)) return null;
  const [host,...parts] = raw.split('/');
  if (!/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.sim$/i.test(host)) return null;
  const path = parts.join('/');
  if (path.length > 128 || (path && parts.some(p => !/^[a-zA-Z0-9_-]{1,48}$/.test(p)))) return null;
  return host.toLowerCase() + (path ? '/' + path : '');
}

export function mentions(text) {
  // Do not extract parts of URLs or dotted names. No speculative lookups.
  return [...new Set(text.split(/\s+/u).map(word => address(
    word.replace(/^[«(]+|[»),.!;]+$/g,''))).filter(Boolean))].slice(0,12);
}

function postRef(x, world) {
  return exact(x,'world_id kind id version') && x.world_id === world &&
    x.kind === 'post' && positive(x.id) && x.version === 1;
}

export function pageRef(x, world) {
  return exact(x,'world_id kind id site_id version') && x.world_id === world &&
    x.kind === 'page' && positive(x.id) && positive(x.site_id) && positive(x.version);
}

export function link(x, world) {
  return Boolean(exact(x, x?.source ? 'address world_id hops destination source' : 'address world_id hops destination') &&
    x.world_id === world && x.address && address(x.address) === x.address &&
    (postRef(x.destination,world) || pageRef(x.destination,world)) &&
    (!x.source || postRef(x.source,world)) &&
    Array.isArray(x.hops) && x.hops.length > 0 && x.hops.length <= 8 &&
    x.hops.every(h => exact(h,'domain_id tenure_seq binding_seq') &&
      positive(h.domain_id) && positive(h.tenure_seq) && positive(h.binding_seq)));
}

const native = x => x === '/' || (plain(x,32) && /^\/(post|person)\/[1-9]\d*$/.test(x) &&
  positive(Number(x.split('/')[2])));
const valid = (ref,id) => native(ref) || link(ref,id);
export const source = (world_id,id) => ({world_id,kind:'post',id,version:1});

export function project(w, world) {
  if (!validScope(world) || w?.world_id !== world || w.format !== 1 ||
      !natural(w.now_minute) || !plain(w.seed,20) || !/^\d+$/.test(w.seed) ||
      !Array.isArray(w.names) || !Array.isArray(w.posts) || w.posts.length > 60) throw Error('scope');
  const names = new Map(), posts = new Map();
  function each(rows, visit) {
    const seen = new Set();
    for (const item of rows) {
      if (!positive(item?.id) || seen.has(item.id)) throw Error('identity');
      seen.add(item.id);
      if (item.visibility === 'public') visit(item);
    }
  }
  each(w.names, p => {
    if (plain(p.name,1024) && p.name.trim()) names.set(p.id,p.name);
  });
  each(w.posts, p => {
    if (p.version === 1 && names.has(p.author) && natural(p.created_minute) &&
        p.created_minute <= w.now_minute && plain(p.text,65536) && plain(p.topic,1024) && plain(p.date,32)) {
      const {id,author,text,topic,date} = p;
      posts.set(id,{id,author,text,topic,date});
    }
  });
  return {names,posts,world,seed:w.seed,minute:w.now_minute};
}

export function checkResolution(query, result, data) {
  const x = result?.link;
  if (result?.state !== 'open') {
    return {error:({
      unsupported:'В этой сборке адресный каталог .sim не подключён.',
      missing:'Такого адреса в мире нет.', no_page:'По этому пути нет страницы.',
      expired:'Срок адреса истёк.', archived:'По старой ссылке материал больше не доступен.',
      invalid:'Некорректный адрес мира.', cycle:'Цикл переходов.', too_deep:'Слишком много переходов.',
    })[result?.state] || 'Ссылка недоступна.'};
  }
  if (!link(x,data.world) || (x.destination.kind === 'post' && !data.posts.has(x.destination.id)))
    return {error:'Страница недоступна.'};
  if (query.op === 'follow' ? !same(x,query.link) :
      x.address !== query.address || !same(x.source,query.source)) return {error:'Ссылка изменилась.'};
  if (x.source && !mentions(data.posts.get(x.source.id)?.text || '').includes(x.address))
    return {error:'Исходная публикация недоступна.'};
  return {ref:x};
}

const titles = new Map(Object.entries({
  'daily life':'Будни', fitness:'Фитнес', food:'Еда', 'the city':'Город', work:'Работа', humor:'Юмор'
}));
export const topic = p => titles.get(p.topic) || p.topic || 'Пост №'+p.id;

export function card(ref, data) {
  if (ref === '/') return {title:'Публикации мира',kind:'home'};
  if (!native(ref)) return null;
  const [,kind,n] = ref.split('/'), id = Number(n);
  if (kind === 'person') return data.names.has(id) ? {id,kind,title:data.names.get(id)} : null;
  const post = data.posts.get(id);
  if (!post) return null;
  return {id,kind,title:topic(post),post};
}

export function input(raw, data) {
  if (!plain(raw,196)) return {error:'Адрес длиннее 196 символов.'};
  const value = raw.trim();
  if (native(value)) return {ref:value};
  const sim = address(value);
  if (sim) return {query:{op:'lookup',address:sim}};
  if (!value || /[\\/:@?#%<>.\u0000-\u001f]/.test(value))
    return {error:'Только имя, название, путь мира или адрес .sim. Внешние сайты не открываются.'};
  const norm = s => s.toLocaleLowerCase('ru').normalize('NFC');
  const q = norm(value);
  const candidates = [...data.names.keys()].map(id => '/person/'+id)
    .concat([...data.posts.keys()].map(id => '/post/'+id));
  const values = r => {
    const c = card(r,data);
    return c.post ? [norm(c.title),norm(c.post.topic)] : [norm(c.title)];
  };
  const matches = candidates.filter(r => values(r).some(value=>value.includes(q)));
  const exact = matches.filter(r => values(r).includes(q));
  if (exact.length === 1) return {ref:exact[0]};
  return matches.length ? {matches} : {error:'Совпадений нет. Проверьте имя или путь.'};
}

const frame = ref => ({ref,y:0});
const tab = ref => ({steps:[frame(ref)],at:0});
export const fresh = () => ({tabs:[tab('/')],active:0,closed:[],history:[],saved:[]});
export const current = s => s.tabs[s.active];
export const page = s => current(s).steps[current(s).at];
const maxTabs = 12;

// Persist only approved reference shapes, never titles, input text, permissions or rendered cards.
export function restore(raw,world) {
  if (raw === null) return fresh();
  if (!plain(raw,1_000_000)) throw Error('invalid storage');
  const row = JSON.parse(raw);
  const list = (x,n,ok) => Array.isArray(x) && x.length <= n && x.every(ok);
  const step = x => exact(x,x?.focus ? 'ref y focus' : 'ref y') && valid(x.ref,world) &&
    natural(x.y) && x.y <= 10_000_000 && (!x.focus || native(x.focus));
  const tabs = t => exact(t,'steps at') && list(t.steps,32,step) && natural(t.at) && t.at < t.steps.length;
  const ref = x => valid(x,world);
  if (exact(row,'tabs active closed history saved') && list(row.tabs,maxTabs,tabs) &&
      natural(row.active) && row.active < row.tabs.length && list(row.closed,8,tabs) &&
      list(row.history,96,ref) && list(row.saved,48,ref)) return row;
  throw Error('invalid storage');
}

export function navigate(s,ref,inTab=false) {
  if (inTab) {
    if (s.tabs.length >= maxTabs) return 'Достигнут предел вкладок: 12.';
    s.active = s.tabs.push(tab(ref))-1;
  } else if (!same(page(s).ref,ref)) {
    const t = current(s);
    t.steps = t.steps.slice(0,t.at+1).slice(-31);
    t.at = t.steps.push(frame(ref))-1;
  }
  if (ref !== '/') s.history = [ref,...s.history.filter(x => !same(x,ref))].slice(0,96);
}

export function change(s,action,index) {
  const t = current(s);
  if (action === 'back' && t.at > 0) t.at--;
  if (action === 'forward' && t.at+1 < t.steps.length) t.at++;
  if (action === 'switch' && s.tabs[index]) s.active = index;
  if (action === 'new') return navigate(s,'/',true);
  if (action === 'close' && s.tabs[index]) {
    s.closed = [s.tabs.splice(index,1)[0],...s.closed].slice(0,8);
    if (!s.tabs.length) s.tabs.push(tab('/'));
    if (index < s.active || s.active === s.tabs.length) s.active--;
  }
  if (action === 'reopen' && s.closed.length) {
    if (s.tabs.length >= maxTabs) return 'Достигнут предел вкладок: 12.';
    const previous=s.closed.shift();
    // A final close leaves one empty home so the user can still navigate.
    // Do not let that placeholder become a fourth tab when restoring three.
    if (s.tabs.length===1 && t.steps.length===1 && page(s).ref==='/') s.tabs[0]=previous;
    else s.active = s.tabs.push(previous)-1;
  }
  if (action === 'star') {
    const ref = page(s).ref, at = s.saved.findIndex(x => same(x,ref));
    if (at >= 0) s.saved.splice(at,1);
    else if (s.saved.length >= 48) return 'В закладках уже 48 страниц. Уберите одну из них.';
    else if (ref !== '/') s.saved.unshift(ref);
  }
  if (action === 'remove' && s.saved[index]) s.saved.splice(index,1);
  if (action === 'clear') s.history = [];
}
