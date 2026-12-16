import {date, keyFrom, lookup, pointer, read, same, stamp} from './archive.mjs';

const $ = id => document.getElementById(id);
const page = $('page');
const status = $('status');
const form = $('search');
const messages = {
  missing:'Источник страниц №102 отключён или отсутствует в этой сборке.',
  resolver:'Адреса .sim не подключены в этой сборке.',
  address:'Нет открытой страницы по этому адресу. Введите игровой адрес .sim.',
  changed:'Мир или доступ изменились. Проверьте сохранение и обновите архив.'
};
let active;
let timer;
let current;
function element(type, value, css) {
  const node = document.createElement(type);
  if (value !== undefined) node.textContent = value;
  if (css) node.className = css;
  return node;
}
function href(key) {
  return '/webcheck.html?' + new URLSearchParams(key);
}
function jump(label, key, css) {
  const a = element('a', label, css);
  a.href = href(key);
  return a;
}
function article(issue) {
  const box = element('article');
  const origin = element('p', 'Страница №' + issue.page_id + ' · сайт №' + issue.site_id +
    ' · ' + issue.route, 'meta');
  const identity = issue.owner_id === undefined ? 'Владелец не раскрыт' :
    (issue.author === undefined ? 'Автор не раскрыт' : 'Автор №' + issue.author) +
    ' · владелец №' + issue.owner_id;
  box.append(origin, element('h1', issue.title),
    element('p', identity, 'byline'),
    element('p', 'Выпуск ' + issue.version + ' · ' + date(issue.at_minute), 'date'));
  const picture = img => {
    const el = document.createElement('img');
    el.alt = img.alt;
    el.src = '/plates/city-' + img.city + '.jpg';
    box.append(el);
  };
  for (const b of issue.content.blocks) {
    if (b.title) box.append(element('h2', b.title));
    if (b.kind === 'text' || b.kind === 'document') box.append(element('p', b.text));
    if (b.kind === 'portfolio') box.append(element('p', b.description));
    if (b.kind === 'photo') picture(b.image);
    if (b.kind === 'gallery') b.images.forEach(picture);
    if (b.kind === 'contacts') box.append(element('p', 'Контакт: житель №' + b.resident_id));
    if (b.kind === 'product') box.append(element('p', (b.amount_minor / 100).toFixed(2) + ' ₴'));
    if (b.kind === 'schedule') box.append(element('p', date(b.start_minute) + ' · ' + b.duration_minutes + ' мин'));
  }
  box.append(element('footer', 'Источник: запись №' + issue.source_seq + ' · публикация №' + issue.published_seq));
  return box;
}
function render({view, history}, key, via) {
  const fragment = document.createDocumentFragment();
  if (Array.isArray(view.data)) {
    fragment.append(element('h1', key.after ? 'Следующие страницы' : 'Страницы мира'));
    const list = element('div', undefined, 'cards');
    for (const item of view.data) {
      const a = jump(item.title, pointer(item), 'card');
      a.append(element('small', 'Выпуск ' + item.version + ' · сайт №' + item.site_id + ' · ' + item.route));
      list.append(a);
    }
    if (!view.data.length) fragment.append(element('p', key.after ? 'Конец списка.' : 'Пока нет открытых страниц.'));
    fragment.append(list);
    if (view.data.length === 32) fragment.append(jump('Следующие страницы →',
      {world_id:key.world_id, after:view.data.at(-1).page_id}));
  } else if (view.data) {
    const side = element('aside');
    side.append(element('h2', 'Выпуски'));
    for (const item of history) {
      const a = jump('Выпуск ' + item.key.version, item.key);
      a.append(element('small', date(item.at_minute) + ' · №' + item.published_seq));
      if (item.key.version === key.version) a.setAttribute('aria-current', 'page');
      side.append(a);
    }
    side.append(element('p', 'Ссылка закреплена за выпуском, а не за адресом сайта.'));
    const layout = element('div', undefined, 'layout');
    const body = article(view.data);
    if (via) body.prepend(element('p', 'Переход по адресу ' + via, 'date'));
    layout.append(body, side);
    fragment.append(layout);
  } else {
    fragment.append(element('h1', 'Выпуск недоступен'), element('p',
      'Страницу могли снять с публикации. Другой сайт вместо неё не откроется.'));
  }
  page.replaceChildren(fragment);
  status.textContent = '';
  page.focus({preventScroll:true});
}
function stop() {
  clearTimeout(timer);
  active?.abort();
  active = null;
  page.replaceChildren();
  form.hidden = true;
  status.textContent = '';
}
function fail(error) {
  stop();
  status.textContent = messages[error.message] || 'Не удалось проверить доступ. Попробуйте обновить архив.';
}
async function load(address, via) {
  stop();
  if (document.hidden) return;
  const controller = active = new AbortController();
  const {signal} = controller;
  const deadline = setTimeout(() => { if (!signal.aborted) fail(new Error('timeout')); }, 7000);
  status.textContent = 'Проверяем доступ…';
  try {
    const key = keyFrom(location.search);
    current = key;
    if (address !== undefined) {
      const target = await lookup(key.world_id, address, signal);
      if (!signal.aborted) {
        // The address is transient context. Back/Forward only restore an ID pin.
        history.pushState(null, '', href(target));
        load(undefined, address);
      }
      return;
    }
    const result = await read(key, signal);
    if (signal.aborted || document.hidden) return;
    form.hidden = false;
    render(result, key, via);
    async function refresh() {
      const expiry = setTimeout(() => { if (!signal.aborted) fail(new Error('timeout')); }, 1800);
      try {
        const updated = await stamp(key.world_id, signal);
        if (signal.aborted || document.hidden) return;
        if (!same(result.view, updated)) return load();
        timer = setTimeout(refresh, 900);
      } catch (error) {
        if (!signal.aborted) fail(error);
      } finally {
        clearTimeout(expiry);
      }
    }
    timer = setTimeout(refresh, 900);
  } catch (error) {
    if (!signal.aborted) {
      fail(error);
      if (error.message === 'address') form.hidden = false;
    }
  } finally {
    clearTimeout(deadline);
  }
}
form.addEventListener('submit', event => {
  event.preventDefault();
  const value = $('address').value.trim();
  $('address').value = '';
  load(value);
});
$('back').onclick = () => {
  if (current) location.assign(href({world_id:current.world_id}));
  else location.assign('/?webcheck=1#/overview');
};
$('reload').onclick = () => load();
window.addEventListener('popstate', () => load());
window.addEventListener('pagehide', stop);
window.addEventListener('pageshow', event => { if (event.persisted) load(); });
document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); else load(); });
load();
