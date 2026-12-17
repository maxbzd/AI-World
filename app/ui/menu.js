import { canMove, cue, echo, marker, reveal, slide, dissolve } from './foyer-motion.js';
import { timelines } from './compare.js';
// AI World: меню игры (миры, настройки моделей и ключей, выгрузка, обновления).
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const plural = (n, a, b, c) => { const m = Math.abs(n) % 100, d = m % 10; return m > 10 && m < 20 ? c : d > 1 && d < 5 ? b : d === 1 ? a : c; };

async function api(path, method = 'GET', body, signal) {
  const opt = { method, signal, headers: { 'X-AIWorld': '1' } };
  if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  let r;
  try { r = await fetch('/app/api' + path, opt); } catch { throw new Error('Программа не отвечает. Возможно, она закрылась: запустите AI World заново.'); }
  const t = await r.text();
  let j = {}; try { j = t ? JSON.parse(t) : {}; } catch { /* not json */ }
  if (!r.ok) { const e = new Error(j.error || ('Ошибка ' + r.status)); e.status = r.status; throw e; }
  return j;
}

const IC = {
  play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>',
  home: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-8 9 8M5 10v10h14V10"/></svg>',
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  worlds: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z"/></svg>',
  export: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7 10l5 5 5-5M5 21h14"/></svg>',
  info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.01"/></svg>',
  exit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9"/></svg>',
  caret: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>',
};

let ST = null;              // состояние программы
let SET = null;             // настройки с сервера
let draft = null;           // несохранённые правки настроек
let page = 'home';
let pollTimer = null;
const extraSlots = {};      // сколько лишних пустых полей ключа открыл пользователь
const open = new Set();     // раскрытые сервисы

function toast(msg, kind = '') {
  const t = document.createElement('div'); t.className = 'toast ' + kind; t.textContent = msg; $('#toasts').append(t);
  setTimeout(() => t.remove(), kind === 'bad' ? 9000 : 4200);
}
function busy(btn, on) { if (!btn) return; btn.disabled = on; if (on) { btn._h = btn.innerHTML; btn.innerHTML = '<i class="sp"></i> ' + btn.textContent; } else if (btn._h) btn.innerHTML = btn._h; }
async function act(btn, fn) { busy(btn, true); try { return await fn(); } catch (e) { toast(e.message, 'bad'); } finally { busy(btn, false); } }

// Удерживаемый Enter / Escape не должен повторно запускать действие после
// закрытия окна. Новое нажатие после отпускания работает как обычно.
const dialogHeld = new Set();
document.addEventListener('keydown', e => {
  if (!e.repeat) dialogHeld.delete(e.key);
  else if (dialogHeld.has(e.key)) { e.preventDefault(); e.stopPropagation(); }
}, true);
document.addEventListener('keyup', e => dialogHeld.delete(e.key), true);
window.addEventListener('blur', () => dialogHeld.clear());

function dialog({ title, body, ok = 'Да', cancel = 'Отмена', danger = false, input = null, returnTo = document.activeElement }) {
  const m = $('#modal');
  if (!m.hidden) return Promise.resolve(null);
  return new Promise(res => {
    $('#top').inert = $('#main').inert = true;
    m.hidden = false;
    m.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-label="${esc(title)}"><h2>${esc(title)}</h2><div class="muted" style="color:var(--text-2)">${body || ''}</div>${input ? `<div class="field" style="margin-top:14px"><input type="text" id="dlg-in" aria-label="Название мира" value="${esc(input.value || '')}" maxlength="60" placeholder="${esc(input.placeholder || '')}"></div>` : ''}<div class="acts"><button id="dlg-no">${esc(cancel)}</button><button id="dlg-ok" class="${danger ? 'danger' : 'primary'}">${esc(ok)}</button></div></div>`;
    const field = $('#dlg-in'), no = $('#dlg-no'), yes = $('#dlg-ok');
    const first = field || no;
    let closed = false;
    function done(value) {
      if (closed) return;
      closed = true;
      m.onclick = m.onkeydown = null;
      m.hidden = true;
      m.replaceChildren();
      $('#top').inert = $('#main').inert = false;
      const restore = () => {
        if (m.hidden && document.activeElement === document.body && returnTo?.isConnected) {
          returnTo.focus({preventScroll:true});
          if (value == null) echo(returnTo);
        }
      };
      restore();
      res(value);
      // «К персонажам» и карточка импорта снова доступны после их finally.
      if (document.activeElement === document.body) requestAnimationFrame(restore);
    }
    m.onkeydown = e => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === 'Tab' && !e.ctrlKey && !e.altKey && !e.metaKey) {
        if (e.target === (e.shiftKey ? first : yes)) {
          e.preventDefault();
          (e.shiftKey ? yes : first).focus();
        }
        return;
      }
      if (e.key !== 'Enter' && e.key !== 'Escape' && !(e.key === ' ' && e.target !== field)) return;
      e.stopPropagation();
      if (e.repeat) { e.preventDefault(); return; }
      dialogHeld.add(e.key);
      if (e.key === 'Escape') { e.preventDefault(); done(null); }
      else if (e.key === 'Enter' && e.target === field) { e.preventDefault(); yes.click(); }
      // Кнопки сами обрабатывают Enter и пробел. «Отмена» никогда не подтверждает.
    };
    no.onclick = () => done(null);
    yes.onclick = () => done(field ? field.value.trim() || null : true);
    m.onclick = e => { if (e.target === m) done(null); };
    (field || (danger ? no : yes)).focus();
  });
}

/* ---------- каркас ---------- */
const MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const ruDate = iso => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || ''); return m ? `${+m[3]} ${MONTHS[+m[2] - 1]} ${m[1]}` : '—'; };
const hue = id => { let h = 0; for (const c of String(id)) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };

const logo = '<img class="wordmark" src="mark.svg" alt="AI World">';
const bars = '<svg class="bars" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M3 5h18M3 12h18M3 19h18"/></svg>';
const tabIcon = { worlds: IC.worlds, new: IC.plus, settings: IC.gear, export: IC.export, about: IC.info };
const TABS = [['worlds', 'Мои миры'], ['new', 'Новая игра'], ['settings', 'Настройки'], ['export', 'Выгрузка'], ['about', 'О программе']];
function nav() {
  const top = $('#top');
  const oldPage = document.body.dataset.screen;
  const from = oldPage !== page && marker($('.crumbs a.on',top));
  document.body.dataset.screen = page;
  top.hidden = page === 'home';
  document.body.classList.toggle('is-sub', page !== 'home');
  if (page === 'home') return;
  top.innerHTML = `<button class="back" data-go="home" aria-label="В главное меню" title="Главное меню · Esc">${bars}${logo}</button><div class="crumbs">${TABS.map(([id, l]) => `<a role="button" tabindex="0" data-go="${id}" class="${page === id ? 'on' : ''}" ${page === id ? 'aria-current="page"' : ''}>${tabIcon[id]}${esc(l)}${id === 'settings' && ST && ST.mode === 'models' && ST.n_minds === 0 ? '<span class="badge">!</span>' : ''}${id === 'about' && ST?.update?.newer ? '<span class="badge">новая</span>' : ''}</a>`).join('')}</div><div class="grow"></div>${ST ? `<span class="chip ${ST.mode === 'models' ? (ST.n_minds ? 'ok' : 'bad') : 'warn'}">${ST.mode === 'models' ? (ST.n_minds ? 'ИИ: ' + ST.n_minds : 'нет моделей') : 'без ИИ'}</span>` : ''}${ST?.world || ST?.last_world ? `<button class="sm" data-go="play">${ST?.world ? 'Вернуться в мир' : 'Продолжить'}</button>` : ''}`;
  if (from) slide('dock',from,$('.crumbs a.on',top));
}
document.addEventListener('click', e => { const a = e.target.closest('[data-go]'); if (a) go(a.dataset.go); });
document.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches?.('[data-go]')) { e.preventDefault(); go(e.target.dataset.go); } });

async function go(id) {
  if (id === page || creatingWorld) return;
  if (draft?.dirty && page === 'settings' && id !== 'settings') {
    const ok = await dialog({ title: 'Несохранённые настройки', body: 'Вы изменили настройки, но не сохранили их. Уйти без сохранения?', ok: 'Уйти', cancel: 'Остаться', danger: true });
    if (!ok) return;
    if (id !== 'play' && id !== 'quit') draft = null;
  }
  if (id === 'play') return playNow();
  if (id === 'quit') return quit();
  page = id; location.hash = id; render();
}
document.addEventListener('keydown', e => {
  if (!$('#modal').hidden) return;
  if (e.key === 'Escape' && page !== 'home' && !e.target.matches?.('input,select,textarea')) { go('home'); return; }
  if (page === 'home' && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
    const items = [...document.querySelectorAll('.menu button')]; if (!items.length) return;
    const i = items.indexOf(document.activeElement);
    items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length].focus(); e.preventDefault();
  }
});
window.addEventListener('hashchange', async () => {
  const id = location.hash.slice(1) || 'home';
  if (!Object.hasOwn(PAGES, id) || id === page) return;
  if ($('#modal').hidden) await go(id);
  if (id !== page) history.replaceState(null, '', '#' + page);
});

async function refreshState() {
  try {
    ST = await api('/state');
    document.querySelectorAll('#toasts .unavailable').forEach(message => message.remove());
  } catch (e) {
    if (!ST && !$('#toasts .unavailable')) toast(e.message, 'bad unavailable');
  }
  nav();
}

let paint = 0;
async function render() {
  const turn = ++paint;
  const target = page;
  clearInterval(pollTimer);
  await refreshState();
  if (target !== page || turn !== paint) return;
  const p = PAGES[page] || PAGES.home;
  const host = $('#page');
  host.innerHTML = '';
  try {
    if (!ST) throw Error('Не удалось получить данные программы. Проверьте, открыта ли AI World.');
    if (page === 'home') {
      host.className = '';
      await p(host);
      // The signature stays still so that the cold-open can target its centre.
      reveal('entry', host.querySelectorAll('.resume,.menu button>span'));
    }
    else {
      host.innerHTML = '<div class="sub"><div class="panel"></div></div>';
      const panel = $('.panel', host);
      await p(panel);
      if (!panel.isConnected || turn !== paint) return;
      reveal('page', panel.querySelectorAll(':scope>h1,:scope>.lead,:scope>.stages,:scope>.card:not([hidden]),.create-grid>*,#wl>.slot,#wl>.empty,.shortcuts,#ex>.card'));
      const title = $('h1', panel);
      if (title) { title.tabIndex = -1; title.focus({ preventScroll: true }); }
    }
  } catch (err) {
    if (target !== page || turn !== paint) return;
    host.innerHTML = `<section class="outage" role="alert">${logo}<h1>Связь прервалась</h1><p>${esc(err.message)}</p><button class="primary" id="retry">Повторить</button></section>`;
    $('#retry').onclick = render;
    return;
  }
  if (page === 'home') pollTimer = setInterval(async () => { if ($('#modal').hidden) { const before = JSON.stringify([ST?.world, ST?.last_world, ST?.n_worlds, ST?.mode, ST?.n_minds, ST?.job, ST?.update?.newer]); await refreshState(); if (page === 'home' && JSON.stringify([ST?.world, ST?.last_world, ST?.n_worlds, ST?.mode, ST?.n_minds, ST?.job, ST?.update?.newer]) !== before) { const keep = document.activeElement?.dataset?.go; await PAGES.home($('#page')); if (keep) $(`.menu [data-go="${keep}"]`)?.focus(); } } }, 3000);
}

async function playNow() {
  try { if (!ST?.world && ST?.last_world) await api(`/worlds/${ST.last_world.id}/open`, 'POST', {}); window.location.href = '/'; }
  catch (e) { toast(e.message, 'bad'); }
}

/* ---------- главная: титульный экран ---------- */
async function home(host) {
  const w = ST.world, j = ST.job, l = ST.last_world;
  const have = w || l;
  const item = (id, label, icon, extra = '', cls = '') => `<button class="${cls}" data-go="${id}">${IC[icon]}<span>${esc(label)}</span>${extra ? `<small>${extra}</small>` : ''}</button>`;
  const menu = [
    have ? item('play', 'Продолжить', 'play', IC.caret, 'main') : item('new', 'Новая игра', 'plus', IC.caret, 'main'),
    have ? item('new', 'Новая игра', 'plus') : '',
    item('worlds', 'Мои миры', 'worlds', ST.n_worlds ? String(ST.n_worlds) : ''),
    item('settings', 'Настройки', 'gear', ST.mode === 'models' ? (ST.n_minds ? 'ИИ: ' + ST.n_minds : '<span style="color:var(--neg)">нет моделей</span>') : 'без ИИ'),
    item('export', 'Выгрузка данных', 'export'),
    item('about', 'О программе', 'info', ST.update?.newer ? '<span style="color:var(--accent-hi)">есть обновление</span>' : ''),
    '<div class="sep"></div>',
    item('quit', 'Выход', 'exit'),
  ].join('');
  const cards = [];
  if (j && j.kind === 'cast') cards.push(`<div class="glass"><h3>Пишу характеры жителей</h3><div class="progress"><i style="width:${j.total ? Math.round(100 * j.done / j.total) : 2}%"></i></div><p class="small muted" style="margin:8px 0 0">${j.finished ? (j.error ? '<span class="res bad">Ошибка: ' + esc(j.error) + '</span>' : 'Готово: описано ' + j.done) : `${j.done} из ${j.total || '…'} ${j.current ? '· ' + esc(j.current) : ''}`}</p>${j.finished ? '<button class="sm" id="job-ok" style="margin-top:8px">Понятно</button>' : ''}</div>`);
  const cur = w || l;
  const resume = cur ? `<div class="resume">
    <div class="chapter">${w ? (w.running ? 'Идёт расчёт' : 'Открытый мир') : 'Последний мир'}</div>
    <h2 title="${esc(cur.name)}">${esc(cur.name)}</h2>
    <div class="facts"><time>${esc(ruDate(cur.date))}</time>
    ${cur.residents != null ? `<span>${cur.residents} ${plural(cur.residents, 'житель', 'жителя', 'жителей')}</span>` : ''}
    ${w?.events != null ? `<span>${w.events.toLocaleString('ru')} ${plural(w.events, 'событие', 'события', 'событий')}</span>` : ''}</div>
  </div>` : `<div class="resume"><div class="chapter">1 января 2019</div>
    <h2>Первый день</h2><div class="facts">Создайте мир и выберите его жителей.</div></div>`;
  if (ST.update?.newer) cards.push(`<div class="glass" style="border-color:var(--accent-line)"><h3>Вышла версия ${esc(ST.update.latest)}</h3><p class="small muted" style="margin:0 0 10px">У вас ${esc(ST.version)}. Скачайте установщик — он заменит старую версию, миры и настройки останутся.</p><button class="sm primary" data-go="about">Подробнее</button></div>`);
  if (ST.mode === 'mock') cards.push(`<div class="rules-note"><span>Сейчас жители действуют по встроенным правилам.</span><button class="sm" data-go="settings">Подключить ИИ →</button></div>`);
  else if (ST.n_minds === 0) cards.push(`<div class="glass" style="border-color:rgba(239,106,94,.5)"><h3>Модели включены, но не готовы</h3><p class="small muted" style="margin:0 0 10px">Добавьте ключ и отметьте хотя бы одну модель — иначе мир не запустится.</p><button class="sm primary" data-go="settings">Открыть настройки</button></div>`);
  host.innerHTML = `<section class="title">
    <div class="door"><h1 class="logo">${logo}</h1>${resume}
    <nav class="menu" id="entry" aria-label="Главное меню">${menu}</nav>
    ${w && !w.running ? '<button class="link" id="h-close">Закрыть мир</button>' : ''}</div>
    <div class="side-cards">${cards.join('')}</div></section>
    <div class="title-foot"><span>AI World${ST.preview ? ' Preview' : ''} · ${esc(ST.version)}</span><button class="link" id="bg-sw" title="Сменить фон меню">Сменить фон</button></div>
    <div class="hint"><kbd>↑</kbd> <kbd>↓</kbd> Выбрать　 <kbd>Enter</kbd> Открыть</div>`;
  $('#bg-sw').onclick = () => { try { localStorage.setItem('aw-bg', backdrop() === '2' ? '1' : '2'); } catch { toast('Сохранение фона недоступно.'); } applyBg(); };
  $('.menu button')?.focus({ preventScroll: true });
  $('#h-close')?.addEventListener('click', e => act(e.currentTarget, async () => { await api('/world/close', 'POST', {}); await render(); }));
  $('#job-ok')?.addEventListener('click', async () => { await api('/job', 'DELETE'); render(); });
}

/* ---------- миры ---------- */
async function worlds(host) {
  host.innerHTML = '<h1>Мои миры</h1><p class="lead">Копия сохраняет настоящее. Ветка меняет будущую случайность. Запустите обе линии, чтобы сравнить судьбы одних и тех же людей.</p><div id="wl"></div>';
  const { worlds: list, current } = await api('/worlds');
  if (!host.isConnected) return;
  const wl = $('#wl',host);
  if (!list.length) { wl.innerHTML = `<div class="card empty"><b>Первый мир</b>Назовите мир и выберите, сколько людей его заселит.<div style="margin-top:16px"><button class="primary" data-go="new">${IC.plus} Новая игра</button></div></div>`; return; }
  wl.innerHTML = list.map(w => `<div class="glass slot ${w.open ? 'open' : ''}" data-id="${esc(w.id)}" style="margin-bottom:14px">
    <div class="art" style="--phase:${hue(w.id)}deg" aria-hidden="true"><i></i><span></span></div>
    <div class="caption"><div class="row" style="gap:8px"><div class="when">${esc(w.name)}</div>${w.open ? '<span class="chip ok">в игре</span>' : ''}${w.parent ? `<span class="chip info">Ветка: ${esc(list.find(x=>x.id===w.parent)?.name||'Исходный мир удалён')}</span>` : ''}</div>
    <div class="slot-date">${esc(ruDate(w.date))}</div>
    <div class="muted small" style="margin-top:4px">${w.residents ?? '?'} ${plural(w.residents || 0, 'житель', 'жителя', 'жителей')}${w.alive != null && w.alive !== w.residents ? ` (живых ${w.alive})` : ''} · ${(w.events || 0).toLocaleString('ru')} ${plural(w.events || 0, 'событие', 'события', 'событий')} · ${w.size_mb} МБ · создан ${esc(w.created_text)} UTC${!w.parent && Number.isSafeInteger(w.seed) && w.seed >= 0 ? ` · Код состава: ${w.seed}` : ''}</div></div>
    <div class="acts"><button class="primary sm" data-a="play">${IC.play} Играть</button><button class="sm" data-a="add-resident">Добавить жителя</button><button class="sm" data-a="export">Выгрузить</button><details class="extras"><summary>Ещё действия</summary><div><button class="sm" data-a="dup">Копия</button><button class="sm" data-a="fork" title="Те же люди и прошлое, другая случайность дальше">Ветка</button><button class="sm" data-a="cast" title="Каждому жителю модель пишет характер и биографию">Характеры</button><button class="sm" data-a="ren">Имя</button><button class="sm danger" data-a="del">Удалить</button></div></details></div></div>`).join('');
  if (ST.creative) for (const row of wl.querySelectorAll('.slot')) {
    const link = document.createElement('button');
    link.className = 'sm'; link.dataset.a = 'creative'; link.textContent = 'Портфолио';
    row.querySelector('.acts details').before(link);
  }
  timelines(list,wl,api,ruDate);
  wl.onclick = async e => {
    const b = e.target.closest('button[data-a]'); if (!b) return;
    const id = b.closest('[data-id]').dataset.id, w = list.find(x => x.id === id);
    const a = b.dataset.a;
    if (a === 'play') return act(b, async () => { await api(`/worlds/${id}/open`, 'POST', {}); window.location.href = '/'; });
    if (a === 'creative') return act(b, async () => {
      if (ST.world?.running) return toast('Дождитесь окончания расчёта мира.', 'warn');
      if (!w.open) await api(`/worlds/${id}/open`, 'POST', {});
      window.location.href = '/menu/creative.html?id=' + encodeURIComponent(id);
    });
    if (a === 'add-resident') return act(b, async () => {
      if (ST.world?.running) return toast('Дождитесь окончания расчёта мира.', 'warn');
      if (!w.open) await api(`/worlds/${id}/open`, 'POST', {});
      window.location.href = '/menu/studio.html?id=' + encodeURIComponent(id) + '&add=1&rules=1';
    });
    if (a === 'export') { exportTarget = id; return go('export'); }
    if (a === 'dup' || a === 'fork') {
      const name = await dialog({ title: a === 'dup' ? 'Копия мира' : 'Ветка с другой случайностью', body: a === 'dup' ? 'Точная копия на сегодняшний день. Дальше копия живёт сама по себе.' : 'Те же люди и то же прошлое, но дальше случайность пойдёт иначе: удобно сравнивать, что получится.', ok: 'Создать', input: { value: w.name + (a === 'dup' ? ' (копия)' : ' (ветка)') } });
      if (!name) return;
      return act(b, async () => { await api(`/worlds/${id}/duplicate`, 'POST', { name, reseed: a === 'fork' }); toast('Готово', 'ok'); render(); });
    }
    if (a === 'ren') { const name = await dialog({ title: 'Название мира', body: '', ok: 'Сохранить', input: { value: w.name } }); if (!name) return; return act(b, async () => { await api(`/worlds/${id}/rename`, 'POST', { name }); render(); }); }
    if (a === 'cast') {
      if (ST.mode !== 'models') return toast('Для этого нужны модели: включите режим «Языковые модели» и добавьте ключ в настройках.', 'bad');
      const ok = await dialog({ title: 'Написать характеры жителей?', body: 'Первая из выбранных моделей напишет каждому жителю характер, внешность и биографию — по одному запросу на человека. Это тратит запросы вашего ключа (для 40 жителей — 40 запросов). Можно прервать, закрыв программу: потом продолжится с того же места. Мир должен быть закрыт.', ok: 'Начать' });
      if (!ok) return;
      return act(b, async () => { await api(`/worlds/${id}/cast`, 'POST', { brief: 'realistic' }); toast('Запущено: ход работы на главной странице', 'ok'); go('home'); });
    }
    if (a === 'del') {
      const ok = await dialog({ title: `Удалить «${w.name}»?`, body: 'Мир и вся его история будут удалены без возможности вернуть. Если там есть что-то ценное, сначала сделайте выгрузку.', ok: 'Удалить навсегда', danger: true });
      if (!ok) return;
      return act(b, async () => { await api(`/worlds/${id}`, 'DELETE'); toast('Удалено', 'ok'); render(); });
    }
  };
}

/* ---------- новая игра ---------- */
let setup = {};
let creatingWorld = false;
async function newWorld(host) {
  const limit = Number.isSafeInteger(ST.max_founders) && ST.max_founders >= 5
    ? ST.max_founders : 500;
  const sizes = [20, 40, 100, 500, 750, 1000, 1500].filter(n => n < limit);
  sizes.push(limit);
  const number = n => n.toLocaleString('ru-RU');
  const quantity = n => number(n) + ' ' + plural(n, 'житель', 'жителя', 'жителей');
  const range = 'От 5 до ' + number(limit);
  host.innerHTML = `<h1>Новая игра</h1><p class="lead">Выберите население мира. На следующем шаге можно изменить любое досье.</p>
  <ol class="stages"><li aria-current="step">Мир</li><li>Персонажи</li><li>Первый день</li></ol>
  <div class="create-grid">
    <div class="card">
      <div class="field"><label for="nw-name">Название мира</label><input type="text" id="nw-name" maxlength="60" value="Мой мир"></div>
      <div class="field">
        <div class="nw-size">
          <div><label for="nw-n">Жителей на старте</label><span id="nw-range" class="small muted">${range} · можно ввести своё число</span></div>
          <input type="number" id="nw-n" inputmode="numeric" min="5" max="${limit}" step="1" value="${Math.min(40, limit)}" required aria-describedby="nw-range nw-load">
        </div>
        <div class="population" role="group" aria-label="Быстрый выбор числа жителей">
          ${sizes.map(n => `<button type="button" data-count="${n}" aria-label="Выбрать ${quantity(n)}">${number(n)}</button>`).join('')}
        </div>
        <div class="small muted" id="nw-load" role="status"></div>
      </div>
      <details id="nw-origin">
        <summary><span id="nw-composition"></span><span id="nw-code-link"></span></summary>
        <div class="field">
          <label for="nw-seed">Код состава</label>
          <div class="nw-code">
            <input type="text" inputmode="numeric" id="nw-seed" placeholder="Автоматически" autocomplete="off" aria-describedby="nw-code-hint">
            <button type="button" class="sm" id="nw-reset">Сбросить</button>
          </div>
          <div class="small muted" id="nw-code-hint"></div>
        </div>
      </details>
    </div>
    <div class="method"><div class="card">
      <div class="first-light"><span>1 ЯНВАРЯ 2019</span><strong id="world-title"></strong><span id="world-scale"></span></div>
      <h3>Как жители принимают решения</h3><p class="small muted" style="margin:0 0 10px">${ST.mode === 'models' ? (ST.n_minds ? `Языковые модели: ${ST.n_minds} ${plural(ST.n_minds, 'подключение', 'подключения', 'подключений')}. Жители разделятся между ними.` : '<span class="res bad">Модели включены, но нет ни одной готовой — мир не откроется. Добавьте ключ в настройках.</span>') : 'Сейчас действуют встроенные правила. Это бесплатно. ИИ можно подключить позже без перезапуска мира.'}</p><button data-go="settings" class="sm">Изменить в настройках</button></div>
      ${ST.mode === 'models' && ST.n_minds ? '<div class="card"><label for="nw-rules"><input type="checkbox" id="nw-rules" checked> Быстро создать досье по правилам</label><p class="small muted">Иначе модель напишет каждое досье отдельно. Провайдер может брать плату за запросы. Чат доступен в обоих случаях.</p></div>' : ''}
      <div class="row"><button class="primary" id="nw-go">К персонажам →</button><span class="muted small" id="nw-activity" role="status">Создать мир и открыть редактор</span></div>
    </div>
  </div>`;

  // Keep the draft across a detour through settings, never an opt-in to model costs.
  for (const id of ['nw-name','nw-n','nw-seed']) {
    const field = $('#' + id);
    if (Object.hasOwn(setup, id)) field.value = setup[id];
    field.addEventListener('input', () => { setup[id] = field.value; });
  }
  const count = $('#nw-n'), code = $('#nw-seed'), origin = $('#nw-origin');
  const presets = [...host.querySelectorAll('.population [data-count]')];
  const preview = () => {
    const n = count.valueAsNumber;
    const valid = count.validity.valid && /^\d+$/.test(count.value);
    const seed = code.value.trim();
    const badCode = seed !== '' && (!/^\d+$/.test(seed) || !Number.isSafeInteger(Number(seed)));
    count.setAttribute('aria-invalid', !valid);
    code.setAttribute('aria-invalid', badCode);
    $('#world-title').textContent = $('#nw-name').value.trim() || 'Мой мир';
    $('#world-scale').textContent = valid ? quantity(n) : 'Укажите число жителей';
    for (const button of presets) button.setAttribute('aria-pressed', valid && n === +button.dataset.count);
    const load = $('#nw-load');
    load.textContent = !valid ? 'Введите целое число от 5 до ' + number(limit) + '.'
      : n >= 1000 ? 'В большом мире каждый день рассчитывается дольше.'
      : n >= 500 ? 'В редакторе можно найти любого жителя по имени или номеру.'
      : 'Для знакомства с миром подойдёт 20–80 жителей.';
    load.classList.toggle('nw-warn', !valid);
    origin.dataset.mode = badCode ? 'invalid' : seed ? 'fixed' : 'random';
    $('#nw-composition').textContent = badCode ? 'Проверьте код' : seed ? 'Код состава: ' + Number(seed) : 'Каждый раз новый состав';
    $('#nw-code-link').textContent = seed ? 'Изменить код' : 'Задать код';
    $('#nw-code-hint').textContent = badCode ? 'Введите целое число от 0 до 9007199254740991 или очистите поле.'
      : 'Для повтора нужны тот же код, число жителей и версия игры. Ваши правки и тексты ИИ не повторятся.';
    $('#nw-reset').disabled = !code.value;
  };
  for (const button of presets) button.onclick = () => {
    const changed = count.value !== button.dataset.count;
    count.value = button.dataset.count;
    count.dispatchEvent(new Event('input', { bubbles: true }));
    if (changed) {
      echo(button);
      cue('population', $('#world-scale'), [
        {opacity:.55,transform:'translateY(4px)'}, {opacity:1,transform:'none'},
      ], 215);
    }
  };
  $('#nw-name').addEventListener('input', preview);
  count.addEventListener('input', preview);
  code.addEventListener('input', preview);
  $('#nw-reset').onclick = () => {
    code.value = '';
    code.dispatchEvent(new Event('input', {bubbles:true}));
    origin.open = false;
    $('summary',origin).focus();
  };
  if (code.value) origin.open = true;
  origin.addEventListener('toggle', () => {
    if (origin.open && origin.contains(document.activeElement))
      origin.scrollIntoView({block:'nearest'});
  });
  preview();
  $('#nw-go').onclick = e => act(e.currentTarget, async () => {
    if (creatingWorld || page !== 'new') return;
    preview();
    if (count.getAttribute('aria-invalid') === 'true') return count.focus();
    if (code.getAttribute('aria-invalid') === 'true') {
      origin.open = true;
      return code.focus();
    }
    const residents = count.valueAsNumber;
    const seed = code.value.trim();
    const byModel = ST.mode === 'models' && ST.n_minds > 0 && $('#nw-rules')?.checked === false;
    if (byModel && residents > 150) {
      if (!await dialog({returnTo:$('#nw-go'), danger:true, title:'Создать досье моделью?', body:'Для этого состава понадобится не менее '+residents+' запросов, платных у некоторых провайдеров. Можно начать по правилам и поручить модели отдельных героев.', ok:'Создать моделью'})) return;
    }
    const controls = [...host.querySelectorAll('input,button:not(#nw-go):not(:disabled)')];
    const progress = $('#nw-activity');
    const reset = () => {
      creatingWorld = false;
      $('#top').inert = false;
      for (const item of controls) item.disabled = false;
      progress.textContent = 'Создать мир и открыть редактор';
    };
    creatingWorld = true;
    $('#top').inert = true;
    for (const item of controls) item.disabled = true;
    progress.textContent = 'Создаём мир · ' + quantity(residents);
    try {
      const r = await api('/worlds', 'POST', { name: $('#nw-name').value, residents,
        ...(seed ? { seed:Number(seed) } : {}), studio:true, open:true });
      setup = {};
      if (r.opened === false) {
        reset();
        toast('Мир создан, но не открылся: ' + r.error, 'bad');
        return go('settings');
      }
      // Keep the gate closed through navigation, but not after browser Back.
      window.addEventListener('pageshow', reset, {once:true});
      window.location.href = '/menu/studio.html?id=' + encodeURIComponent(r.id) + (byModel ? '&models=1' : '');
    } catch (error) {
      reset();
      throw error;
    }
  });
}

/* ---------- настройки ---------- */
function freshDraft() {
  draft = { keys: {}, cloudflare_account_id: SET.cloudflare_account_id || "", allow_lookup: !!SET.allow_lookup, routes: {...SET.routes}, mode: SET.mode, paid_ok: SET.paid_ok, parallel: SET.parallel, browser: SET.browser, idle_minutes: SET.idle_minutes, check_updates: SET.check_updates, enabled: null, custom: JSON.parse(JSON.stringify(SET.custom)), dirty: false };
}
function markDirty() { draft.dirty = true; routeNotes(); const b = $('#savebar'); if (b) b.hidden = false; }
const slotName = (base, n) => n <= 1 ? base : `${base}_${n}`;
const customSlot = name => 'CUSTOM_' + name.toUpperCase().replace(/[^A-Z0-9]/g, '_') + '_API_KEY';
const isOn = m => draft.enabled ? draft.enabled.has(m.name) : m.enabled;

const jobs = [
  ['reflect','Планы на неделю'], ['message','Переписка'],
  ['urgent','Кризисы и сроки обещаний'], ['decompose','Разбор намерений на действия'],
  ['improvise','Нестандартные поступки'], ['assess_business','Оценка бизнес-идей'],
  ['social','Оценка общения']
];

function routeModels() {
  const models = SET.services.filter(s => !s.custom).flatMap(s =>
    s.models.map(m => ({...m, service:s.title, env:s.env, keys:s.keys})));
  for (const custom of draft.custom) {
    const svc = SET.services.find(s => s.custom && s.models.some(m => m.name === custom.name));
    models.push({...custom, service:'Своя модель', enabled:svc?.models[0]?.enabled ?? true,
      env:customSlot(custom.name), keys:svc?.keys || [{set:false}]});
  }
  return models;
}

// Only choose already enabled models with a configured key. Keep the user's
// existing choice when none of the tested options for a task is available.
function suggestRoutes() {
  const available = new Set(routeModels().filter(m => !m.paid && isOn(m) &&
    m.keys.some((k,i) => draft.keys[slotName(m.env,i+1)] ?? k.set)).map(m => m.name));
  const command = 'cohere-command-a', lite = 'gemini-flash-lite';
  const large = 'groq-gpt-oss-120b', small = 'groq-gpt-oss-20b';
  const preferences = {
    reflect: [command, 'anymodel-laguna-xs', large],
    message: [command, 'groq-qwen3.8-27b', lite],
    urgent: [large, command],
    decompose: [lite, small, command],
    improvise: [lite, command],
    assess_business: [large, command]
  };
  let count = 0;
  for (const [job, choices] of Object.entries(preferences)) {
    const name = choices.find(x => available.has(x));
    if (!name) continue;
    draft.routes[job] = name;
    count++;
  }
  if (!count) return toast('Включите модель с ключом у Cohere, Groq, Google или AnyModel.', 'warn');
  renderCustom();
  markDirty();
  toast(`Подобрано назначений — ${count} из 6. Проверьте выбор и нажмите «Сохранить».`, 'ok');
}

function routeControls() {
  const models = routeModels();
  return jobs.map(([task,title]) => {
    const selected = draft.routes[task];
    const options = models.map(m => `<option value="${esc(m.name)}" ${selected===m.name?'selected':''}>${esc(m.service)} · ${esc(m.title||m.model)}${m.paid?' · платная':''}</option>`).join('');
    return `<div class="field"><label for="route-${task}">${title}</label>
      <select id="route-${task}" data-route="${task}" aria-describedby="note-${task}"><option value="">Автоматически</option>${options}</select>
      <small id="note-${task}" class="small muted"></small></div>`;
  }).join('');
}

function routeNotes() {
  const models = routeModels();
  for (const [job] of jobs) {
    const el = $('#note-' + job);
    if (!el) continue;
    const m = models.find(m => m.name === draft.routes[job]);
    const hasKey = m?.keys.some((k,i) => draft.keys[slotName(m.env,i+1)] ?? k.set);
    el.textContent = !m ? '' : m.paid && !m.credits && !draft.paid_ok ? 'Платные модели запрещены'
      : !isOn(m) ? 'Модель выключена' : !hasKey ? 'Не указан ключ'
      : draft.mode === 'mock' ? 'Назначение сохранится для режима с ИИ' : 'Выбрана для этой задачи';
  }
}

async function settingsPage(host) {
  const fresh = await api('/settings');
  if (!host.isConnected) return;
  SET = fresh;
  if (!draft) {
    freshDraft();
    if (ST.session_settings && !open.size) open.add('GROQ_API_KEY');
  }
  const s = SET;
  host.innerHTML = `<h1>Настройки</h1><p class="lead">${ST.session_settings ? '<span class="chip info">Временный сеанс</span> Ключи и настройки действуют до закрытия программы. В файл настроек они не записываются.' : 'Обычные ключи сохраняются без шифрования в папке данных программы. Ключи Deepgram и SandBase действуют только до выхода. В выгрузку мира ключи не попадают.'}</p>
  <div class="card intelligence"><h2>Как жители принимают решения</h2><div class="choice" id="mode">
    <button class="opt ${draft.mode === 'mock' ? 'on' : ''}" data-mode="mock"><b>Без моделей (демо)</b><span>Встроенная простая логика. Бесплатно, без интернета и ключей. Решения скромнее и однообразнее.</span></button>
    <button class="opt ${draft.mode === 'models' ? 'on' : ''}" data-mode="models"><b>Языковые модели (ИИ)</b><span>Жители принимают решения с помощью подключённых моделей. Нужен хотя бы один ключ.</span></button></div></div>
  <div class="card" id="deepgram">
    <details><summary>Диктовка · Deepgram Nova-3 <span class="chip info" id="dg-state"></span></summary>
    <p>Русский, українська и смешанная речь в студии персонажей. Только по вашему подтверждению запись отправляется на распознавание. Отдельно вы решаете, передать ли текст модели.</p>
    <p class="small muted">Возможна оплата по вашему тарифу. Игра не сохраняет запись и запрашивает отказ от использования для обучения. Расшифрованный текст остаётся в локальном черновике. <a href="https://developers.deepgram.com/trust-security/your-data" target="_blank" rel="noopener noreferrer">Обработка данных</a></p>
    <div class="field"><label for="dg-key">Ключ Deepgram до выхода из программы</label>
      <input type="password" id="dg-key" autocomplete="off" spellcheck="false" maxlength="400"></div>
    <button class="sm ghost" id="dg-clear">Убрать ключ</button></details>
  </div>
  <div class="card" id="sandbase">
    <details><summary>SandBase · DeepSeek V4.1 Flash <span class="chip info" id="sb-state"></span></summary>
    <p>Тексты для вымышленных взрослых персонажей. В редакторе новой игры нажмите «Тексты». Режим «Без моделей» можно оставить: жители не используют этот ключ.</p>
    <p class="small muted">Только <a href="https://www.sandbase.ai/models/deepseek/deepseek-v4.1-flash-free" target="_blank" rel="noopener noreferrer">бесплатная версия :free</a>. До 20 запросов в минуту и 200 в сутки по UTC на организацию. Перед отправкой игра проверит цену.</p>
    <div class="field"><label for="sb-key">Ключ SandBase · до выхода из программы</label>
      <input type="password" id="sb-key" autocomplete="off" spellcheck="false" maxlength="400"></div>
    <div class="row" style="flex-wrap:wrap">
      <button class="sm" id="sb-check">Проверить ключ и цену</button>
      <button class="sm ghost" id="sb-clear">Убрать ключ</button>
      <a class="small" href="https://www.sandbase.ai/docs/api-reference/authentication" target="_blank" rel="noopener noreferrer">Как получить ключ</a>
    </div>
    <p class="small muted" id="sb-result" role="status"></p>
    </details>
  </div>
  <div id="svcs"></div>
  <div class="card"><h2>Своя модель</h2><p class="small muted" style="margin:0 0 12px">Любой сервис с «OpenAI-совместимым» API: адрес вида <span class="mono">https://…/v1</span>, имя модели и ключ. Подойдут и локальные (например, LM Studio: <span class="mono">http://localhost:1234/v1</span>).</p>
    <div id="custom-list"></div>
    <details><summary>Добавить свою модель</summary><div class="grid two" style="margin-top:10px">
      <div class="field"><label>Короткое имя (латиница)</label><input type="text" id="c-name" placeholder="my-model" maxlength="40"></div>
      <div class="field"><label>Имя модели у сервиса</label><input type="text" id="c-model" placeholder="gpt-4o-mini"></div>
      <div class="field"><label>Адрес API</label><input type="url" id="c-url" placeholder="https://api.example.com/v1"></div>
      <div class="field"><label>Запросов в минуту</label><input type="number" id="c-rpm" value="10" min="1" max="600"></div>
      <div class="field" style="grid-column:1/-1"><label>Ключ (если нужен)</label><input type="password" id="c-key" autocomplete="off" placeholder="вставьте ключ"></div></div>
      <button id="c-add" class="sm">Добавить</button></details></div>
  <div class="card"><details><summary>Модели для разных задач</summary>
    <p class="small muted">Укажите предпочтения для режима с ИИ. Если модель выключена, недоступна или нет ключа, игра выбирает из подключённых моделей. Назначение не включает платный доступ. Часть оценок выполняют встроенные правила.</p>
    <button class="sm" id="suggest-routes">Подобрать по ролям</button>
    <p class="small muted">Для шести задач подберём модели из уже включённых. Оценку общения оставим как есть. Тариф и режим игры сохранятся.</p>
    <div class="task-routes" id="task-routes"></div></details></div>
  <div class="card"><h2>Скорость и расходы</h2>
    <label class="check"><input type="checkbox" id="paid" ${draft.paid_ok ? 'checked' : ''}><span>Разрешить платные модели<small>Пока галочки нет, модели с пометкой «платная» выключены. Расход по остальным ключам зависит от тарифа. Проверьте ограничения в личном кабинете сервиса.</small></span></label>
    <label class="check"><input type="checkbox" id="allow-lookup" ${draft.allow_lookup ? 'checked' : ''}><span>Поиск в личном архиве<small>Если жителю не хватает сведений, он сможет поискать в своих воспоминаниях, переписках и действиях. После поиска понадобится ещё один запрос к модели. Это может увеличить расходы.</small></span></label>
    <div class="field"><label for="par">Спрашивать у моделей заранее: <b id="parv">${draft.parallel}</b> запросов одновременно</label><input type="range" id="par" min="0" max="20" value="${draft.parallel}"><div class="small muted">Результат мира не меняется, быстрее идёт только ожидание ответов. 0 — по одному. У бесплатных тарифов большие значения упираются в лимиты ключа.</div></div></div>
  <div class="card"><h2>Программа</h2>
    <div class="field"><label for="brw">Где открывать игру</label><select id="brw"><option value="app" ${draft.browser === 'app' ? 'selected' : ''}>Отдельное окно (Edge или Chrome без вкладок)</option><option value="browser" ${draft.browser === 'browser' ? 'selected' : ''}>Вкладка браузера по умолчанию</option></select></div>
    <div class="field"><label for="idle">Закрываться сама через (минут), если окон нет и ничего не считается</label><input type="number" id="idle" min="1" max="1440" value="${draft.idle_minutes}"></div>
    <label class="check"><input type="checkbox" id="upd" ${draft.check_updates ? 'checked' : ''}><span>Проверять наличие новой версии<small>Один запрос к GitHub раз в несколько часов. Программа ничего не скачивает сама.</small></span></label></div>
  <div class="savebar" id="savebar" role="region" aria-label="Сохранение настроек" ${draft.dirty ? '' : 'hidden'}><span>Есть несохранённые изменения</span><span class="row"><button id="rev">Отменить</button><button class="primary" id="sv">Сохранить</button></span></div>`;
  renderWriter();
  renderSpeech();
  renderServices();
  renderCustom();
  const groups = [['#mode', 'Режим'], ['#svcs', 'Подключения'], ['#custom-list', 'Своя модель'], ['#task-routes', 'Задачи'], ['#paid', 'Расходы'], ['#deepgram', 'Диктовка'], ['#sandbase', 'SandBase'], ['#brw', 'Программа']];
  const shortcuts = document.createElement('nav');
  shortcuts.className = 'shortcuts';
  shortcuts.setAttribute('aria-label', 'Разделы настроек');
  // Only switch the visible group. Inputs, API drafts and file fields stay mounted.
  shortcuts.setAttribute('role', 'tablist');
  shortcuts.innerHTML = groups.map(([id, title], i) =>
    `<button type="button" role="tab" id="section-${i}" data-section="${id}">
      <span aria-hidden="true">0${i + 1}</span>${title}</button>`).join('');
  $('.lead', host).after(shortcuts);
  const tabs = [...shortcuts.children];
  const panels = tabs.map((button, i) => {
    const control = $(button.dataset.section, host);
    const group = control.closest('.card') || control;
    group.id ||= 'settings-group-' + i;
    group.setAttribute('role', 'tabpanel');
    group.setAttribute('aria-labelledby', button.id);
    button.setAttribute('aria-controls', group.id);
    group.tabIndex = 0;
    return group;
  });
  function showGroup(index) {
    const from = marker(shortcuts.querySelector('[aria-selected=true]'));
    panels.forEach((group, i) => {
      group.hidden = i !== index;
      tabs[i].setAttribute('aria-selected', i === index);
      tabs[i].tabIndex = i === index ? 0 : -1;
    });
    if (index === 2 || index === 3) $('details', panels[index]).open = true;
    host.closest('.sub').scrollTop = 0;
    slide('preferences', from, tabs[index]);
  }
  shortcuts.onclick = e => {
    const tab = e.target.closest('[data-section]');
    if (tab) showGroup(tabs.indexOf(tab));
  };
  shortcuts.onkeydown = e => {
    const index = tabs.indexOf(e.target);
    if (index < 0 || e.altKey || e.ctrlKey || e.metaKey) return;
    const next = { ArrowRight:(index+1)%tabs.length, ArrowLeft:(index+tabs.length-1)%tabs.length,
      Home:0, End:tabs.length-1 }[e.key];
    if (!Number.isInteger(next)) return;
    e.preventDefault();
    showGroup(next);
    tabs[next].focus();
  };
  showGroup(0);
  const syncMode = () => {
    for (const button of host.querySelectorAll('#mode .opt')) {
      const selected = button.dataset.mode === draft.mode;
      button.classList.toggle('on', selected);
      button.setAttribute('aria-pressed', selected);
    }
    $('#setup-models').hidden = draft.mode !== 'models';
  };
  $('#mode').insertAdjacentHTML('afterend',
    '<button type="button" id="setup-models">Настроить подключения →</button>');
  $('#setup-models').onclick = () => { showGroup(1); tabs[1].focus(); };
  syncMode();
  $('#mode').onclick = e => { const b = e.target.closest('[data-mode]'); if (!b) return; draft.mode = b.dataset.mode; syncMode(); markDirty(); };
  $('#suggest-routes').onclick = suggestRoutes;
  $('#allow-lookup').onchange = e => { draft.allow_lookup = e.target.checked; markDirty(); };
  $('#paid').onchange = e => { draft.paid_ok = e.target.checked; markDirty(); renderServices(); };
  $('#par').oninput = e => { draft.parallel = +e.target.value; $('#parv').textContent = e.target.value; markDirty(); };
  $('#brw').onchange = e => { draft.browser = e.target.value; markDirty(); };
  $('#idle').onchange = e => { draft.idle_minutes = Math.max(1, +e.target.value || 10); markDirty(); };
  if (ST.preview) {
    $('#upd').disabled = true;
    $('#upd').nextElementSibling.textContent = 'Preview не проверяет обновления обычной версии.';
  }
  $('#upd').onchange = e => { draft.check_updates = e.target.checked; markDirty(); };
  $('#rev').onclick = () => { draft = null; render(); };
  $('#sv').onclick = e => act(e.currentTarget, saveDraft);
  $('#c-add').onclick = () => {
    const name = $('#c-name').value.trim(), url = $('#c-url').value.trim(), model = $('#c-model').value.trim();
    if (!/^[A-Za-z0-9._-]+$/.test(name)) return toast('Имя: латиница, цифры, - _ .', 'bad');
    if (!/^https?:\/\//.test(url) || !model) return toast('Нужны адрес (https://…) и имя модели', 'bad');
    if (draft.custom.some(c => c.name === name) || SET.services.some(x => x.models.some(m => m.name === name))) return toast('Такое имя уже есть', 'bad');
    draft.custom.push({ name, title: name, base_url: url, model, rpm: +$('#c-rpm').value || 10, max_tokens: 3000 });
    const key = $('#c-key').value.trim(); if (key) draft.keys[customSlot(name)] = key;
    if (draft.enabled) draft.enabled.add(name);
    markDirty(); toast('Добавлено — нажмите «Сохранить»', 'ok'); renderCustom();
    ['c-name', 'c-url', 'c-model', 'c-key'].forEach(i => { $('#' + i).value = ''; });
  };
}

function renderSpeech() {
  const input = $('#dg-key'), clear = $('#dg-clear'), slot = 'DEEPGRAM_API_KEY';
  if (!input) return;
  const update = () => {
    const ready = SET.deepgram_ready;
    $('#dg-state').textContent = Object.hasOwn(draft.keys, slot) ? 'Не сохранено' : ready ? 'Ключ на сеанс' : 'Выключено';
    input.placeholder = ready ? 'Ключ добавлен. Введите новый для замены' : 'Вставьте ключ и нажмите «Сохранить»';
    clear.disabled = !(draft.keys[slot] ?? ready);
  };
  input.value = draft.keys[slot] || '';
  input.onpaste = event => {
    const value = event.clipboardData?.getData('text/plain')?.trim();
    if (value && (/\s/.test(value) || value.length > 400)) {
      event.preventDefault();
      toast('Вставьте один ключ без пробелов, до 400 знаков.', 'bad');
    }
  };
  input.oninput = () => {
    if (input.value.trim()) draft.keys[slot] = input.value.trim();
    else delete draft.keys[slot];
    markDirty(); update();
  };
  clear.onclick = () => {
    input.value = '';
    draft.keys[slot] = '';
    markDirty(); update();
  };
  update();
}

function renderWriter() {
  const input = $('#sb-key'), check = $('#sb-check'), clear = $('#sb-clear'), note = $('#sb-result');
  if (!input) return;
  const slot = 'SANDBASE_API_KEY';
  const update = () => {
    const pending = Object.hasOwn(draft.keys, slot), ready = SET.sandbase_ready;
    $('#sb-state').textContent = pending ? 'Не сохранено' : ready ? 'Ключ на сеанс' : 'Выключено';
    input.placeholder = ready ? 'Ключ добавлен. Введите новый для замены' : 'Вставьте ключ и нажмите «Сохранить»';
    check.disabled = pending || !ready;
    clear.disabled = !(draft.keys[slot] ?? ready);
    note.textContent = pending ? 'Нажмите «Сохранить». Ключ не записывается в файл.' :
      'Проверка запрашивает только сведения о модели. Текст не отправляется.';
  };
  input.value = draft.keys[slot] || '';
  input.onpaste = (event) => {
    const value = event.clipboardData?.getData('text/plain')?.trim();
    if (value && (/\s/.test(value) || value.length > 400)) {
      event.preventDefault();
      note.textContent = 'Вставьте один ключ без пробелов, до 400 знаков.';
    }
  };
  input.oninput = () => {
    if (input.value.trim()) draft.keys[slot] = input.value.trim();
    else delete draft.keys[slot];
    markDirty(); update();
  };
  clear.onclick = () => {
    input.value = '';
    draft.keys[slot] = '';
    markDirty(); update();
  };
  check.onclick = async () => {
    check.disabled = true;
    note.textContent = 'Проверяю цену…';
    try {
      await api('/settings/sandbase', 'POST');
      note.textContent = 'В каталоге SandBase указано $0 за вход и выход. Генерацию не запускали.';
    } catch (err) { note.textContent = err.message; }
    finally { check.disabled = !SET.sandbase_ready || Object.hasOwn(draft.keys, slot); }
  };
  update();
}

function renderCustom() {
  const routes = $('#task-routes');
  routes.innerHTML = routeControls();
  routes.onchange = e => {
    if (e.target.dataset.route) {
      draft.routes[e.target.dataset.route] = e.target.value;
      markDirty();
    }
  };
  routeNotes();
  $('#custom-list').innerHTML = draft.custom.map((c, i) => `<div class="model"><div class="m"><b>${esc(c.name)}</b><div>${esc(c.model)} · ${esc(c.base_url)} · ${c.rpm}/мин</div></div><button class="sm danger" data-del="${i}">Убрать</button></div>`).join('');
  $('#custom-list').onclick = e => { const b = e.target.closest('[data-del]'); if (!b) return; const c = draft.custom[+b.dataset.del]; for (let n=1; n<=SET.max_keys; n++) draft.keys[slotName(customSlot(c.name), n)] = ''; draft.custom.splice(+b.dataset.del, 1); for (const [task] of jobs) if (draft.routes[task]===c.name) delete draft.routes[task]; markDirty(); renderCustom(); };
}

function keyCount(sv) {
  return sv.keys.filter((k,i) => draft.keys[slotName(sv.env,i+1)] ?? k.set).length;
}

function keyRow(sv,n) {
  const slot = slotName(sv.env,n), saved = sv.keys[n-1], typed = draft.keys[slot];
  const present = typed ?? saved.set;
  const label = typed ? '••••••••  новый ключ' : typed === '' && saved.set ? 'будет удалён' :
    saved.set ? '••••••••  ' + saved.tail + '  ·  заменить' : 'Вставьте ключ или список';
  return `<div class="keyrow" data-slot="${esc(slot)}" data-n="${n}">
    <span class="n">${n}</span>
    <input type="password" autocomplete="off" spellcheck="false" placeholder="${esc(label)}" aria-label="Ключ ${n} сервиса ${esc(sv.title)}">
    <button class="sm" data-a="test" ${present ? '' : 'disabled'}>Проверить</button>
    <button class="sm danger ghost" data-a="rm" ${present ? '' : 'disabled'}>Удалить</button>
    <div class="res small" role="status"></div>
  </div>`;
}

// A multiline paste goes straight to validation. Never put the clipboard contents into markup.
async function importKeys(card, text) {
  if (card.inert || !card.isConnected) return;
  const env = card.dataset.env, sv = SET.services.find(x => x.env === env);
  const lines = text.split(/\r\n?|\n/);
  const current = draft, trigger = document.activeElement;
  card.inert = true;
  try {
    const keys = Object.fromEntries(Object.entries(draft.keys).filter(([k]) => k === env || k.startsWith(env + '_')));
    const {placements, duplicates} = await api('/settings/import-preview','POST',{env,lines,keys,cloudflare_account_id:draft.cloudflare_account_id});
    if (current !== draft || !card.isConnected) return;
    if (!placements.length) return toast(duplicates ? 'Все ключи уже добавлены' : 'В списке нет ключей', 'bad');
    const ok = await dialog({
      title:'Импорт · ' + sv.title, returnTo:trigger,
      body:`<div class="key-summary">
        <div><b>${placements.length}</b>Новых</div><div><b>${duplicates}</b>Повторов</div>
        <div><b>${keyCount(sv)+placements.length} / ${SET.max_keys}</b>Итого</div>
        </div>Ключи займут свободные места. Повторы пропустим. Чтобы применить изменения, нажмите «Сохранить» в настройках.`,
      ok:'Добавить'
    });
    if (!ok || current !== draft || !card.isConnected) return;
    for (const [i,n] of placements) draft.keys[slotName(env,n)] = lines[i].trim();
    extraSlots[env] = 0;
    markDirty();
    renderServices();
    toast(`Добавлено · ${placements.length}. Нажмите «Сохранить».`, 'ok');
  } catch (err) {
    toast(err.message, 'bad');
  } finally {
    card.inert = false;
  }
}

function renderServices() {
  const s = SET, host = $('#svcs');
  host.innerHTML = `<h2 style="margin:22px 0 10px">Модели и ключи</h2>
    <p class="small muted">До ${s.max_keys} ключей на сервис. Вставьте список по одному ключу на строку или выберите TXT. Квоты зависят от провайдера и могут быть общими.</p>`
    + s.services.filter(sv => !sv.custom || draft.custom.some(c => customSlot(c.name) === sv.env)).map(sv => {
    const slots = [];
    for (let n = 1; n <= s.max_keys; n++) { const set = sv.keys[n - 1].set; const typed = draft.keys[slotName(sv.env, n)]; if (set || typed) slots.push(n); }
    let empties = 1 + (extraSlots[sv.env] || 0);
    for (let n = 1; n <= s.max_keys && empties > 0; n++) if (!slots.includes(n)) { slots.push(n); empties--; }
    slots.sort((a, b) => a - b);
    const nKeys = keyCount(sv);
    const on = sv.models.filter(m => isOn(m) && (!m.paid || m.credits || draft.paid_ok)).length;
    return `<div class="card svc ${open.has(sv.env) ? 'open' : ''}" data-env="${esc(sv.env)}">
      <button type="button" class="svc-h" aria-expanded="${open.has(sv.env)}">
        <span class="t">${esc(sv.title)}</span>
        <span data-count class="chip ${nKeys ? 'ok' : ''}">${nKeys} / ${s.max_keys}</span>
        <span data-on class="chip info" ${nKeys ? '' : 'hidden'}>Включено моделей · ${on}</span>
        <span class="caret">${IC.caret}</span>
      </button>
      <div class="svc-b">
        ${sv.env === 'CLOUDFLARE_API_KEY' ? `<label>Account ID Cloudflare<input type="text" data-account autocomplete="off" placeholder="32 символа из кабинета Cloudflare" value="${esc(draft.cloudflare_account_id)}"></label>` : ''}
        <div class="import-tools">
          <div><b>Добавить ключи</b><div class="small muted">По одному на строку · повторы пропускаются</div></div>
          <button class="sm" data-a="file">Загрузить TXT</button>
          <input type="file" accept=".txt,text/plain" hidden>
        </div>
        <div class="key-list">${slots.map(n => keyRow(sv,n)).join('')}</div>
        <div class="key-tools">
          ${slots.length < s.max_keys ? '<button class="sm ghost" data-a="more">+ Ещё одно поле</button>' : ''}
          ${sv.url ? `<a class="small" href="${esc(sv.url)}" target="_blank" rel="noopener noreferrer">Получить ключ →</a>` : ''}
        </div>
        ${sv.note ? `<p class="small muted">${esc(sv.note)}</p>` : ''}
      <div style="margin-top:14px"><h3>Модели</h3>${sv.models.map(m => `<label class="model" style="margin:0;cursor:pointer;font-weight:400;color:var(--text)"><input type="checkbox" data-model="${esc(m.name)}" ${isOn(m) ? 'checked' : ''} ${m.paid && !m.credits && !draft.paid_ok ? 'disabled' : ''}><span class="m"><b>${esc(m.name)}</b> ${m.credits ? '<span class="chip warn">кредиты API</span>' : m.paid ? '<span class="chip warn">платная</span>' : '<span class="chip ok">по тарифу ключа</span>'}<div>${esc(m.model)} · ${m.rpm}/мин</div></span></label>`).join('')}</div></div></div>`;
  }).join('');
  host.onpaste = e => {
    if (!e.target.closest('.keyrow input')) return;
    const text = e.clipboardData.getData('text/plain');
    if (!/[\r\n]/.test(text)) return;
    e.preventDefault();
    importKeys(e.target.closest('.svc'), text);
  };
  host.onclick = async e => {
    const card = e.target.closest('.svc'); if (!card) return;
    const env = card.dataset.env;
    if (e.target.closest('.svc-h')) { $('.svc-h',card).setAttribute('aria-expanded',card.classList.toggle('open')); card.classList.contains('open') ? open.add(env) : open.delete(env); return; }
    const b = e.target.closest('button[data-a]'); if (!b) return;
    const a = b.dataset.a;
    if (a === 'file') return $('input[type=file]',card).click();
    if (a === 'more') { extraSlots[env] = (extraSlots[env] || 0) + 1; return renderServices(); }
    const row = b.closest('.keyrow');
    if (a === 'rm') {
      const y = $('.key-list',card).scrollTop;
      draft.keys[row.dataset.slot] = '';
      markDirty();
      renderServices();
      $(`[data-env="${CSS.escape(env)}"] .key-list`,host).scrollTop = y;
      return;
    }
    if (a === 'test') {
      let res = $('.res', row);
      const sv = SET.services.find(x => x.env === env);
      const m = sv.models.find(x => isOn(x) && !x.paid) || sv.models.find(x => !x.paid) || sv.models[0];
      if (m.paid && !m.credits && !draft.paid_ok) return toast('Проверка платных моделей отключена', 'bad');
      res.className = 'res small'; res.textContent = 'Проверяю…';
      busy(b, true);
      try {
        if (draft.dirty || Object.keys(draft.keys).length) {
          const y = $('.key-list',card).scrollTop;
          await saveDraft(true);
          renderServices();
          const updated = host.querySelector(`[data-slot="${CSS.escape(row.dataset.slot)}"]`);
          if (!updated) return;
          updated.closest('.key-list').scrollTop = y;
          res = $('.res',updated);
          res.textContent = 'Проверяю…';
          updated.querySelector('[data-a=test]').disabled = true;
        }
        const r = await api('/settings/test', 'POST', { name: m.name, key: +row.dataset.n });
        res.className = 'res small ' + (r.ok ? 'ok' : 'bad');
        res.textContent = r.ok ? `✓ Работает: ${m.name}, ответ за ${(r.ms / 1000).toFixed(1)} с` : '✗ ' + (r.error || 'ошибка');
      } catch (err) { res.className = 'res small bad'; res.textContent = '✗ ' + err.message; }
      finally {
        busy(b, false);
        if (res.isConnected && !b.isConnected) res.parentElement.querySelector('[data-a=test]').disabled = false;
      }
    }
  };
  host.onchange = async e => {
    if (e.target.type === 'file') {
      const file = e.target.files[0], card = e.target.closest('.svc');
      e.target.value = '';
      if (!file) return;
      if (file.size > 65536) return toast('Выберите текстовый файл до 64 КБ', 'bad');
      try { await importKeys(card, await file.text()); }
      catch { toast('Не удалось прочитать файл', 'bad'); }
      return;
    }
    const mc = e.target.closest('[data-model]');
    if (mc) { if (!draft.enabled) draft.enabled = new Set(SET.services.flatMap(x => x.models).filter(m => m.enabled).map(m => m.name)); mc.checked ? draft.enabled.add(mc.dataset.model) : draft.enabled.delete(mc.dataset.model); markDirty();
      const card = mc.closest('.svc');
      $('[data-on]',card).textContent = 'Включено моделей · ' + card.querySelectorAll('[data-model]:checked:not(:disabled)').length;
      return;
    }
  };
  host.oninput = e => {
    if (e.target.matches('[data-account]')) { draft.cloudflare_account_id = e.target.value.trim(); markDirty(); return; }
    const row = e.target.closest('.keyrow'); if (!row || e.target.tagName !== 'INPUT') return;
    const card = row.closest('.svc');
    const sv = SET.services.find(s => s.env === card.dataset.env);
    const value = e.target.value.trim();
    if (value) draft.keys[row.dataset.slot] = value;
    else delete draft.keys[row.dataset.slot];
    const present = value || sv.keys[+row.dataset.n - 1].set;
    for (const button of row.querySelectorAll('button')) button.disabled = !present;
    $('.res',row).textContent = '';
    const n = keyCount(sv);
    $('[data-count]',card).textContent = n + ' / ' + SET.max_keys;
    $('[data-count]',card).classList.toggle('ok', n > 0);
    $('[data-on]',card).hidden = !n;
    markDirty();
  };
}

async function saveDraft(quiet = false) {
  const patch = { keys: {}, cloudflare_account_id: draft.cloudflare_account_id, allow_lookup: draft.allow_lookup, routes: draft.routes, mode: draft.mode, paid_ok: draft.paid_ok, parallel: draft.parallel, browser: draft.browser, idle_minutes: draft.idle_minutes, check_updates: draft.check_updates, custom: draft.custom };
  for (const [k, v] of Object.entries(draft.keys)) patch.keys[k] = v;
  if (draft.enabled) patch.enabled = [...draft.enabled];
  const r = await api('/settings', 'POST', patch);
  SET = r;
  const keepEnabled = draft.enabled, dirty = false;
  freshDraft(); draft.enabled = keepEnabled; draft.dirty = dirty;
  renderWriter();
  renderSpeech();
  await refreshState();
  const bar = $('#savebar'); if (bar) bar.hidden = true;
  if (!quiet && r.mode === 'models' && !r.n_minds) toast('Режим «Языковые модели» включён, но нет ни одной готовой модели (нужен ключ и хотя бы одна отмеченная модель). Пока мир не откроется — добавьте ключ или вернитесь к режиму «Без моделей».', 'bad');
  else if (!quiet) { toast(r.world_reopened ? 'Сохранено. Открытый мир перезапущен с новыми настройками.' : 'Сохранено', 'ok'); if (page === 'settings') { renderServices(); renderCustom(); } }
}

/* ---------- выгрузка ---------- */
let exportTarget = null;
async function exportPage(host) {
  host.innerHTML = '<h1>Выгрузка данных</h1><p class="lead">В архив попадут мысли, действия, диалоги, встречи и финансы жителей. Проверьте содержимое перед передачей файла другим людям.</p><div id="ex"></div>';
  const [{ worlds: list, current }, ex] = await Promise.all([api('/worlds'), api('/exports')]);
  if (!host.isConnected) return;
  const target = exportTarget && list.some(w => w.id === exportTarget) ? exportTarget : (current || list[0]?.id);
  const el = $('#ex',host);
  if (!list.length) { el.innerHTML = '<div class="card empty"><b>Архив пока пуст</b>После создания мира здесь можно будет сохранить его историю.<div><button class="primary" data-go="new">Новая игра</button></div></div>'; return; }
  el.innerHTML = `<div class="card"><div class="field"><label for="ex-w">Какой мир</label><select id="ex-w">${list.map(w => `<option value="${esc(w.id)}" ${w.id === target ? 'selected' : ''}>${esc(w.name)} — ${esc(w.date || '')}</option>`).join('')}</select></div>
    <label class="check"><input type="checkbox" id="ex-db" checked><span>Приложить сам файл мира<small>Тогда всю историю можно воспроизвести точь-в-точь. В файле останутся и частные данные: например, черновики, приглашения и отозванные работы из портфолио. Не публикуйте этот архив.</small></span></label>
    <label class="check"><input type="checkbox" id="ex-calls"><span>Полный журнал запросов к моделям<small>Каждый вопрос модели и её ответ. Без галочки — выборка примерно из 300 запросов. Файл может стать заметно больше.</small></span></label>
    <p class="small muted">API-ключи в выгрузку не попадают. Если в мире есть люди, которых вы описывали сами, их описания будут в файле.</p>
    <button class="primary" id="ex-go">${IC.export} Выгрузить всё</button><div id="ex-res" style="margin-top:14px"></div></div>
    <div class="card"><div class="row sp"><h2 style="margin:0">Прежние выгрузки</h2><button class="sm" id="ex-open">Открыть папку</button></div><div id="ex-list" style="margin-top:8px"></div></div>`;
  const renderList = list => { $('#ex-list').innerHTML = list.exports.length ? `<table><tr><th>Файл</th><th>Размер</th><th>Когда (UTC)</th><th></th></tr>${list.exports.map(f => `<tr><td class="mono">${esc(f.file)}</td><td>${f.size_mb} МБ</td><td>${esc(f.time)}</td><td style="text-align:right;white-space:nowrap"><a class="btn sm" href="${esc(f.url)}" download>Скачать</a> <button class="sm danger ghost" data-del="${esc(f.file)}">Удалить</button></td></tr>`).join('')}</table>` : '<p class="muted small">Пока ничего нет.</p>'; };
  renderList(ex);
  $('#ex-list').onclick = async e => { const b = e.target.closest('[data-del]'); if (!b) return; if (!await dialog({ title: 'Удалить выгрузку?', body: esc(b.dataset.del), ok: 'Удалить', danger: true })) return; await act(b, async () => { await api('/exports/' + encodeURIComponent(b.dataset.del), 'DELETE'); renderList(await api('/exports')); }); };
  $('#ex-open').onclick = () => api('/open-folder', 'POST', { what: 'exports' }).catch(e => toast(e.message, 'bad'));
  $('#ex-go').onclick = e => act(e.currentTarget, async () => {
    $('#ex-res').innerHTML = '<span class="muted">Собираю архив… для большого мира это может занять минуту.</span>';
    const r = await api('/export', 'POST', { world: $('#ex-w').value, include_db: $('#ex-db').checked, full_calls: $('#ex-calls').checked });
    $('#ex-res').innerHTML = `<div class="banner ok" style="margin:0"><div><b>Готово: ${esc(r.file)}</b><div class="small muted">${r.size_mb} МБ · лежит в папке выгрузок</div></div><span class="row" style="margin-left:auto"><a class="btn primary" href="${esc(r.url)}" download>Скачать</a><button id="ex-show">Показать в папке</button></span></div>`;
    echo($('#ex-res .banner'), 'mint');
    $('#ex-show').onclick = () => api('/open-folder', 'POST', { what: 'exports' });
    renderList(await api('/exports'));
  });
}

/* ---------- о программе ---------- */
async function about(host) {
  host.innerHTML = `<h1>О программе</h1><p class="lead">AI World ${ST.preview ? 'Preview ' : ''}${esc(ST.version)}${ST.commit ? ' · ' + esc(ST.commit.slice(0, 12)) : ''}. Миры хранятся на компьютере. При использовании сети запросы к моделям и подтверждённая диктовка передаются выбранным сервисам.</p>
  <div class="card release-build"><div class="row sp"><h2 style="margin:0">Обновления</h2><button id="u-check">Проверить сейчас</button></div><div id="u-res" style="margin-top:12px" class="muted">Нажмите «Проверить сейчас».</div></div>
  <div class="card"><h2>Как обновить и как удалить</h2><ul class="small" style="color:var(--text-2);padding-left:18px;margin:0"><li><b>Обновить:</b> скачайте новый установщик${ST.preview ? ' Preview из проверенной сборки' : ' (кнопка выше)'} и запустите. Он закроет старую версию и заменит её. Ваши миры и настройки лежат отдельно и не пропадают.</li><li><b>Удалить:</b> «Параметры Windows → Приложения → AI World${ST.preview ? ' Preview' : ''} → Удалить». Установщик спросит, удалять ли и ваши миры с настройками.${ST.portable ? '' : ''}</li><li><b>Портативная версия (zip):</b> просто распакуйте в любую папку; всё хранится рядом, в папке <span class="mono">UserData</span>. Удалить — стереть папку целиком.</li></ul></div>
  <div class="card"><h2>Папки</h2><table><tr><td>Данные (миры, настройки)</td><td class="mono">${esc(ST.data_dir)}</td><td><button class="sm" data-open="data">Открыть</button></td></tr><tr><td>Выгрузки</td><td class="mono">…/exports</td><td><button class="sm" data-open="exports">Открыть</button></td></tr><tr><td>Журналы</td><td class="mono">…/logs</td><td><button class="sm" data-open="logs">Открыть</button></td></tr><tr><td>Программа</td><td></td><td><button class="sm" data-open="install">Открыть</button></td></tr></table></div>
  <div class="card"><div class="row sp"><h2 style="margin:0">Журнал программы</h2><button class="sm" id="lg">Показать</button></div><pre class="log" id="lgv" hidden></pre></div>`;
  host.onclick = e => { const b = e.target.closest('[data-open]'); if (b) api('/open-folder', 'POST', { what: b.dataset.open }).catch(err => toast(err.message, 'bad')); };
  $('#lg').onclick = async e => { const r = await api('/log'); const p = $('#lgv'); p.hidden = false; p.textContent = r.log || '(пусто)'; p.scrollTop = p.scrollHeight; e.target.hidden = true; };
  const showU = u => {
    const el = $('#u-res');
    if (!u.ok) { el.innerHTML = `<span class="res bad">Не удалось проверить: ${esc(u.error || '')}</span>`; return; }
    if (u.dev_build) { el.innerHTML = 'Это сборка разработчика: сравнение версий недоступно.'; return; }
    if (u.newer) el.innerHTML = `<div class="banner" style="margin:0"><div><b>Доступна версия ${esc(u.latest)}</b> <span class="muted">(у вас ${esc(u.current)})</span>${u.notes ? `<details><summary>Что нового</summary><pre class="log">${esc(u.notes)}</pre></details>` : ''}</div><span class="row" style="margin-left:auto">${u.download ? `<a class="btn primary" href="${esc(u.download)}">Скачать установщик</a>` : ''}<a class="btn" href="${esc(u.page || '#')}" target="_blank" rel="noopener noreferrer">Страница релиза</a></span></div>`;
    else el.innerHTML = `<span class="res ok">✓ У вас последняя версия (${esc(u.current)}).</span> <span class="muted small">Проверено ${esc(u.checked || '')} UTC</span>`;
  };
  if (ST.preview) {
    $('#u-check').remove();
    $('#u-res').textContent = 'Отдельная тестовая версия. Перед обновлением сохраните копию папки данных.';
    return;
  }
  $('#u-check').onclick = e => act(e.currentTarget, async () => { showU(await api('/update?force=1')); await refreshState(); });
  if (ST.update) showU(ST.update);
}

async function quit() {
  const running = ST?.world?.running;
  const ok = await dialog({ title: 'Выйти из AI World?', body: running ? 'Сейчас идёт расчёт мира. Если выйти, последняя неоконченная неделя расчёта пропадёт (всё остальное сохранено).' : 'Миры и настройки сохранены. Программа закроется.', ok: 'Выйти', danger: !!running });
  if (!ok) return;
  try { await api('/quit', 'POST', { force: !!running }); } catch (e) { if (e.status === 409) { try { await api('/quit', 'POST', { force: true }); } catch { /* closing */ } } }
  clearInterval(pollTimer);
  document.body.innerHTML = `<main class="farewell"><section class="outage">${logo}<h1>AI World закрыт</h1><p>Это окно можно закрыть.</p></section></main>`;
}

/* ---------- фон: Киев в сумерках (панельные дома, телебашня, туман) ---------- */
function loadArt(name) { // пробуем картинку пользователя (папка данных/art), потом встроенную (меню/art); нет — рисуем город сами
  return new Promise(res => { const urls = [`art/${name}`, `/app/art/${name}`]; const next = () => { const u = urls.shift(); if (!u) return res(null); const im = new Image(); im.onload = () => res(im); im.onerror = next; im.src = u; }; next(); });
}
function backdrop() { try { return localStorage.getItem('aw-bg') || '2'; } catch { return '2'; } }
let backdropVersion = 0;
let redrawSkyline;
async function applyBg() { // фон меню: 1 — «стол стратега», 2 — «архипелаг»; своя картинка в папке данных/art важнее встроенной
  const version = ++backdropVersion;
  const alt = backdrop() === '2';
  const im = (await loadArt(alt ? 'title-alt.jpg' : 'title.jpg')) || (alt ? await loadArt('title.jpg') : null);
  if (version !== backdropVersion || !$('#scene')) return;
  let d = $('#art-bg');
  if (!im) {
    d?.remove();
    $('#scene').style.display = '';
    redrawSkyline();
    return;
  }
  $('#scene').style.display = 'none';
  if (!d) { d = document.createElement('div'); d.id = 'art-bg'; document.body.prepend(d); }
  const last = d.style.backgroundImage;
  d.dataset.sky = alt ? 'dawn' : 'library';
  d.style.backgroundImage = `url("${im.src}")`;
  if (last && last !== d.style.backgroundImage) dissolve(d, last, 'foyer-dusk');
  redrawSkyline();
}
function scene() {
  const cv = $('#scene'), g = cv.getContext('2d');
  let frame = 0;
  let W, H, layers, stars, fogs, tower, t0 = performance.now();
  let seed = 11; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  // зерно плёнки
  const gr = $('#grain'); if (gr) { const t = document.createElement('canvas'); t.width = t.height = 128; const gx = t.getContext('2d'), im = gx.createImageData(128, 128); for (let i = 0; i < im.data.length; i += 4) { const v = rnd() * 255; im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 255; } gx.putImageData(im, 0, 0); gr.style.backgroundImage = `url(${t.toDataURL()})`; }
  function build() {
    W = cv.width = innerWidth; H = cv.height = innerHeight; seed = 11;
    stars = Array.from({ length: Math.round(W * H / 26000) }, () => ({ x: rnd() * W, y: rnd() * H * .45, a: .15 + rnd() * .35 }));
    const spec = [ // скорость, цвет, высота (доля экрана), мин/макс ширина, доля освещённых окон
      [.04, '#1d242b', .30, 70, 150, .03], [.1, '#161c22', .42, 90, 190, .05], [.2, '#0f1317', .58, 110, 230, .09]];
    layers = spec.map(([sp, col, hf, wmin, wmax, lit]) => {
      const bs = []; let x = -60;
      while (x < W + 400) {
        const w = wmin + rnd() * (wmax - wmin), h = H * hf * (.5 + rnd() * .6), step = rnd() < .3;
        const wins = [], cw = 13, ch = 17;
        for (let wy = H - h + 16; wy < H - 14; wy += ch) for (let wx = x + 9; wx < x + w - 12; wx += cw) wins.push([wx, wy, rnd() < lit, rnd() * 100]);
        bs.push({ x, w, h, step, wins }); x += w + 2 + rnd() * 14;
      }
      return { sp, col, bs, span: x };
    });
    fogs = Array.from({ length: 5 }, (_, i) => ({ x: rnd() * W, y: H * (.55 + rnd() * .35), r: W * (.35 + rnd() * .3), v: 6 + rnd() * 8, a: .05 + rnd() * .05, i }));
    tower = { x: W * .66, h: H * .62 };
  }
  function draw(now) {
    if (!cv.isConnected || cv.style.display === 'none' || document.hidden) return;
    const still = !canMove();
    const t = still ? 0 : (now - t0) / 1000;
    const sky = g.createLinearGradient(0, 0, 0, H); sky.addColorStop(0, '#080b0f'); sky.addColorStop(.55, '#161c23'); sky.addColorStop(.82, '#2a2d30'); sky.addColorStop(1, '#3a3330');
    g.fillStyle = sky; g.fillRect(0, 0, W, H);
    for (const s of stars) { g.globalAlpha = s.a; g.fillStyle = '#cfd8e0'; g.fillRect(s.x, s.y, 1, 1); }
    g.globalAlpha = 1;
    // телебашня на дальнем плане
    const tx = tower.x - (still ? 0 : (t * 0.4) % 1), tb = H, tt = H - tower.h;
    g.strokeStyle = '#1f272e'; g.lineWidth = 2;
    g.beginPath(); g.moveTo(tx - 22, tb); g.lineTo(tx - 3, tt + 70); g.lineTo(tx - 1, tt); g.moveTo(tx + 22, tb); g.lineTo(tx + 3, tt + 70); g.lineTo(tx + 1, tt); g.stroke();
    g.lineWidth = 1; g.beginPath(); for (let y = tt + 90; y < tb; y += 34) { const k = (y - tt) / tower.h, hw = 3 + 19 * k; g.moveTo(tx - hw, y); g.lineTo(tx + hw, y + 34); g.moveTo(tx + hw, y); g.lineTo(tx - hw, y + 34); } g.stroke();
    g.fillStyle = '#1f272e'; g.fillRect(tx - 6, tt + 70, 12, 16);
    if (Math.sin(t * 2.4) > .2) { g.fillStyle = 'rgba(225,60,45,.9)'; g.beginPath(); g.arc(tx, tt - 2, 2.2, 0, 6.3); g.fill(); g.fillStyle = 'rgba(225,60,45,.15)'; g.beginPath(); g.arc(tx, tt - 2, 9, 0, 6.3); g.fill(); }
    for (const L of layers) {
      const off = still ? 0 : (t * 90 * L.sp) % L.span;
      for (const copy of [0, 1]) {
        g.save(); g.translate(-off + copy * L.span, 0);
        for (const b of L.bs) {
          g.fillStyle = L.col; g.fillRect(b.x, H - b.h, b.w, b.h);
          if (b.step) g.fillRect(b.x + b.w * .25, H - b.h - 12, b.w * .35, 12);
          for (const [wx, wy, lit, ph] of b.wins) {
            if (!lit) continue;
            const on = Math.sin(t * .08 + ph) > -.55; if (!on) continue;
            g.fillStyle = L.sp > .15 ? 'rgba(222,170,98,.8)' : 'rgba(222,170,98,.38)'; g.fillRect(wx, wy, 6, 9);
          }
        }
        g.restore();
      }
    }
    for (const f of fogs) {
      const fx = ((f.x + (still ? 0 : t * f.v)) % (W + f.r * 2)) - f.r;
      const fg = g.createRadialGradient(fx, f.y, 0, fx, f.y, f.r); fg.addColorStop(0, `rgba(150,160,170,${f.a})`); fg.addColorStop(1, 'rgba(150,160,170,0)');
      g.fillStyle = fg; g.fillRect(fx - f.r, f.y - f.r * .5, f.r * 2, f.r);
    }
    if (!still) frame = requestAnimationFrame(draw);
  }
  // Never pay for the reserve canvas while the title painting covers it.
  redrawSkyline = () => {
    cancelAnimationFrame(frame);
    if (!cv.isConnected || cv.style.display === 'none' || document.hidden) return;
    if (W !== innerWidth || H !== innerHeight) build();
    draw(performance.now());
  };
  addEventListener('resize', redrawSkyline);
  document.addEventListener('aiw:foyer-motion', redrawSkyline);
  applyBg();
}

const PAGES = { home, worlds, new: newWorld, settings: settingsPage, export: exportPage, about };

(async () => {
  const h = location.hash.slice(1);
  if (h && Object.hasOwn(PAGES, h)) page = h;
  scene();
  const b = document.createElement('script'); b.src = 'hb.js'; document.head.append(b);
  await render();
  // Раз в сутки сама проверяет обновления (если не отключено), не мешая работе.
  if (ST?.check_updates && !ST.update) api('/update').then(async () => { await refreshState(); }).catch(() => {});
})();
