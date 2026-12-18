// Дополнительный слой поверх viewer. Маршруты, API, действия и модель остаются штатными.
import { bus } from './core/store.js';
import { href, route, PAGES } from './core/router.js';
import { message } from './language/locale.js';
import { NAV,chromeLanguage,navLabel } from './ui/shell.js';
import { icon } from './ui/icons.js';

const tabs = [
  ['overview', 'Сцена'], ['news', 'Новости'], ['people', 'Жители'], ['social', 'Соцсеть'],
  ['chats', 'Переписки'], ['business', 'Бизнес'], ['rankings', 'Рейтинги'], ['stats', 'Статистика']
];
// Контуры исходного word() в RC07. SVG не зависит от сглаживания холста и системного шрифта.
const logo = `<svg class="signature" viewBox="-1 -1 501 79" fill="currentColor" fill-rule="evenodd" aria-hidden="true">
  <path d="M0 77L29 0H50L80 77H59L54 62H25L20 77ZM30 47H49L39 20Z M86 77V24H104V77Z"/>
  <circle cx="95" cy="10" r="10" fill="#ff8b80"/>
  <path d="M123 0H143L154 49L167 0H184L197 49L207 0H227L206 77H188L175 31L162 77H144Z"/>
  <circle cx="260" cy="38.5" r="39"/><circle cx="260" cy="38.5" r="21" fill="#171528"/>
  <g transform="translate(260 38.5)" fill="none" stroke="#ffcc79" stroke-width="1.5"><circle r="4"/><circle r="7"/><circle r="10"/><circle r="13"/><circle r="16"/></g>
  <path d="M305 77V0H339C372 0 380 38 350 49L369 77H347L330 52H324V77ZM324 16V37H337C352 37 352 16 337 16Z M374 77V0H393V59H420V77Z"/>
  <path transform="translate(426)" d="M0 77V0H30C88 0 88 77 30 77ZM19 16V61H30C61 61 61 16 30 16Z"/>
</svg>`;
const menuIcon = '<svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path d="M4 4H20M4 12H20M4 20H20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
const item = id => NAV.find(entry => entry.id === id);
const byId = id => document.getElementById(id);
const make = tag => document.createElement(tag);

function install() {
  const sidebar = byId('sidebar'), top = byId('topbar'), main = byId('main');
  // Если штатный каркас не смонтировался, не скрывать его и не подменять ошибку.
  if (!byId('nav') || !byId('god') || !tabs.every(([id]) => item(id) && PAGES.includes(id))) return;
  const dock = make('nav');
  dock.id = 'play-tabs';
  dock.setAttribute('aria-label', 'Основные разделы');
  dock.innerHTML = tabs.map(([id, label]) =>
    `<a href="${href(id)}" data-page="${id}" aria-label="${label}">${icon(item(id).icon)}<span>${label}</span></a>`
  ).join('');
  main.append(dock);
  const brand = make('div');
  brand.className = 'play-brand';
  brand.innerHTML = `<button type="button" id="play-open" aria-label="Все разделы" aria-controls="play-menu" aria-expanded="false" aria-haspopup="dialog">${menuIcon}</button>
    <a href="${href('overview')}" aria-label="AI World · Сцена">${logo}</a>`;
  top.prepend(brand);
  byId('god').setAttribute('aria-label', 'Режим Бога');
  byId('tb-search').setAttribute('aria-label', 'Найти человека, компанию или команду');
  byId('speed').setAttribute('aria-label', 'Шаг автопрокрутки');
  const trigger = byId('play-open');
  const dialog = make('dialog');
  dialog.id = 'play-menu';
  dialog.setAttribute('aria-label', 'Все разделы');
  document.body.append(dialog);
  // Переносим существующую панель, не дублируя её идентификаторы и подписки.
  sidebar.querySelector('.brand').innerHTML = `<button type="button" id="play-close" aria-label="Закрыть меню">${icon('close')}</button>
    <span class="brand-name">Все разделы</span>`;
  dialog.append(sidebar);
  const closer = byId('play-close');
  function close() {
    if (dialog.open) dialog.close();
    trigger.setAttribute('aria-expanded', 'false');
  }
  trigger.addEventListener('click', () => {
    dialog.showModal();
    trigger.setAttribute('aria-expanded', 'true');
    (sidebar.querySelector('[aria-current=page]') || closer).focus();
  });
  closer.addEventListener('click', close);
  dialog.addEventListener('close', () => trigger.setAttribute('aria-expanded', 'false'));
  dialog.addEventListener('click', e => {
    if (e.target === dialog || e.target.closest('a[href]')) close();
  });
  // Не дать Alt+G или продвижению времени сработать под модальным меню.
  dialog.addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); close(); return; }
    if ((e.metaKey || e.ctrlKey) && (e.code === 'KeyK' || e.key.toLowerCase() === 'k')) { close(); return; }
    if (e.key === '[') return;
    e.stopPropagation();
    const keys = ['ArrowDown', 'ArrowUp', 'Home', 'End'];
    if (!keys.includes(e.key)) return;
    e.preventDefault();
    const links = [...sidebar.querySelectorAll('#nav a')];
    const current = links.indexOf(document.activeElement);
    const next = e.key === 'Home' ? 0 : e.key === 'End' ? links.length - 1 :
      (current + (e.key === 'ArrowDown' ? 1 : -1) + links.length) % links.length;
    links[next]?.focus();
  });

  // renderNav пересоздаёт ссылки при обновлении мира. Сохраняем выбранный пункт и фокус.
  let focused;
  dialog.addEventListener('focusin', e => { focused = e.target.dataset.nav; });
  const sync = () => {
    const l=chromeLanguage();
    dock.setAttribute('aria-label',message(l,'mainSections'));
    trigger.setAttribute('aria-label',message(l,'sections'));dialog.setAttribute('aria-label',message(l,'sections'));
    closer.setAttribute('aria-label',message(l,'closeMenu'));sidebar.querySelector('.brand-name').textContent=message(l,'sections');
    for(const a of dock.children){
      const label=navLabel(a.dataset.page);a.querySelector('span').textContent=label;a.setAttribute('aria-label',label);
    }
    if (dialog.open && focused && !dialog.contains(document.activeElement)) {
      sidebar.querySelector(`[data-nav="${CSS.escape(focused)}"]`)?.focus({preventScroll: true});
    }
    const news = dock.querySelector('[data-page=news]');
    const n = sidebar.querySelector('[data-nav=news] .badge')?.textContent;
    news.classList.toggle('unread', Boolean(n));
    news.setAttribute('aria-label', n?message(l,'newsCount',{n}):navLabel('news'));
  };
  new MutationObserver(sync).observe(byId('nav'), {childList: true});
  const refresh = () => {
    close();
    document.body.dataset.section = route.page;
    for (const a of dock.children) {
      if (route.page === a.dataset.page) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    }
    trigger.classList.toggle('selected', !tabs.some(([id]) => id === route.page));
    sync();
  };
  bus.on('route', refresh);
  bus.on('people-language',sync);
  refresh();
  const compact = () => {
    const collapsed = document.body.classList.contains('sb-collapsed');
    const text = collapsed ? 'Развернуть панель' : 'Свернуть панель';
    byId('sb-toggle').setAttribute('aria-label', text);
    byId('sb-toggle').dataset.tip = text + '  [';
  };
  compact();
  new MutationObserver(compact).observe(document.body, {attributes:true, attributeFilter:['class']});
  dock.addEventListener('keydown', e => {
    const k = e.key;
    if (!['ArrowRight','ArrowLeft','Home','End'].includes(k)) return;
    e.preventDefault();
    const i = [...dock.children].indexOf(e.target), n = dock.childElementCount;
    dock.children[k === 'Home' ? 0 : k === 'End' ? n - 1 : (i + (k === 'ArrowRight' ? 1 : -1) + n) % n]?.focus();
  });
  document.body.classList.add('desktop-play');
  enhanceLists();
}

// Сортировки и переход из строки: используем существующую обработку клика, без прямых вызовов API.
function enhanceLists() {
  const host = byId('page-host');
  const rows = '.vt tr.clickable[data-i]', headings = '.vt th.sortable[data-k]';
  const decorate = () => {
    host.querySelectorAll(`${rows}:not([tabindex]), ${headings}:not([tabindex])`).forEach(el => { el.tabIndex = 0; });
  };
  new MutationObserver(decorate).observe(host, {subtree:true, childList:true});
  host.addEventListener('keydown', e => {
    const el = e.target;
    if (e.defaultPrevented || !el.matches(rows + ', ' + headings) || !['Enter', ' '].includes(e.key)) return;
    e.preventDefault();
    const key = el.dataset.k, table = el.closest('.vt');
    el.click();
    if (key) {
      const next = table.querySelector(`th[data-k="${CSS.escape(key)}"]`);
      if (next) { next.tabIndex=0; next.focus({preventScroll:true}); }
    }
  });
  decorate();
}

install();
