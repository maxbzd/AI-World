// Настройки сеанса. Меняется только вид; запросы к миру остаются штатными.
import { esc, nf, ruDate, initials, hueOf, ls } from '../core/util.js';
import { R, state, eventsBuf } from '../core/store.js';
import { cityName } from '../core/dict.js';
import { mountPreference } from '../accessibility/preferences.js';
import { settings, setSetting } from '../core/settings.js';
import { get, post, ORIGIN } from '../core/api.js';
import { createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { toast } from '../ui/toast.js';
import { NAV, toggleSidebar } from '../ui/shell.js';

const sheet = document.createElement('link');
sheet.rel = 'stylesheet';
sheet.href = new URL('../css/preferences.css', import.meta.url).href;
await new Promise(done => {
  sheet.onload = sheet.onerror = done;
  document.head.append(sheet);
});

const FILTERS = ['peopleFilters', 'bizFilters', 'exFilters', 'newsFilters', 'rankState'];
const SHORTCUTS = [
  ['Поиск и меню', 'search', [
    ['Ctrl K', 'Найти жителя, компанию, страницу или действие'],
    ['/', 'Перейти к поиску на странице или открыть палитру'],
    ['Esc', 'Закрыть окно или меню'],
    ['[', 'Свернуть меню до значков или вернуть подписи']]],
  ['Управление миром', 'clock', [
    ['Alt 1', 'Прожить один день'], ['Alt 2', 'Прожить неделю'], ['Alt 3', 'Прожить месяц'],
    ['Alt A', 'Начать или остановить автопрокрутку'], ['Alt G', 'Открыть режим Бога']]]
];
const CHAPTERS = [['look', 'Интерфейс'], ['keys', 'Клавиши'], ['engine', 'Мир и ИИ'], ['help', 'Об игре']];
const row = (name, value) => `<div class="pr-pair"><dt>${esc(name)}</dt><dd>${esc(String(value ?? '—'))}</dd></div>`;
const smallKey = k => `<kbd>${esc(k)}</kbd>`;

function template() {
  const nav = ['overview', 'planet', 'people', 'rankings'].map(k => NAV.find(n => n.id === k));
  return `<div class="page pr">
    <div class="pr-head page-h"><h1>Настройки</h1>
      <div id="st-sections" role="group" aria-label="Раздел настроек">
        ${CHAPTERS.map(([id, text]) => `<button id="st-${id}" data-section="${id}" aria-controls="pr-${id}">${text}</button>`).join('')}
      </div>
    </div>

    <section id="pr-look" data-panel="look" aria-labelledby="st-look">
      <div class="pr-controls">
        <h2>Плотность таблиц</h2>
        <div id="st-density" role="group" aria-label="Плотность таблиц">
          ${[['comfortable','Свободно','Крупные строки',3], ['compact','Компактно','Больше строк',5]].map(([v,label,hint,n]) =>
            `<button id="st-${v}" data-v="${v}"><i class="pr-lines" aria-hidden="true">${'<i></i>'.repeat(n)}</i>
              <span>${label}<small>${hint}</small></span>${icon('check')}</button>`).join('')}
        </div>
        <button id="st-motion" class="pr-control" role="switch" aria-labelledby="pr-motion-label" aria-describedby="pr-motion-info">
          ${icon('sparkle')}<span><b id="pr-motion-label">Разрешить анимации</b><small id="pr-motion-info"></small></span><i class="pr-switch"></i>
        </button>
        <button id="st-sb" class="pr-control" role="switch" aria-labelledby="pr-menu-label" aria-describedby="pr-menu-info">
          ${icon('sidebar')}<span><b id="pr-menu-label">Подписи в меню</b><small id="pr-menu-info"></small></span><i class="pr-switch"></i>
        </button>
        <div class="pr-control">
          ${icon('filter')}<span><b id="pr-filter-label">Фильтры списков</b>
            <small id="pr-filter-info">Поиск, сортировка и отбор в пяти разделах</small></span>
          <button class="pr-btn" id="st-reset" aria-label="Сбросить фильтры списков" aria-describedby="pr-filter-info">Сбросить</button>
        </div>
        <p id="pr-local" role="status" hidden></p>
      </div>
      <section class="pr-preview" aria-labelledby="pr-preview-h">
        <div class="pr-scene" aria-hidden="true"></div>
        <div class="pr-intro"><div class="pr-overline" id="pr-preview-h">Предпросмотр</div>
          <h2 id="pr-sample-day"></h2>
          <svg class="pr-arc" aria-hidden="true" viewBox="0 0 220 62" fill="none">
            <path d="M6 49C72 58 108 12 178 16" stroke="currentColor" stroke-dasharray="2 5" stroke-width="1.3"/>
            <g fill="currentColor"><path d="M166 3L202 16L175 20Z"/><path d="M175 22L200 17L170 31Z" opacity=".72"/></g>
          </svg>
        </div>
        <div class="pr-window" aria-hidden="true">
          <div class="pr-sidebar">${nav.map(n => `<span class="${n.id === 'people' ? 'pr-active' : ''}">${icon(n.icon)}<span>${esc(n.label)}</span></span>`).join('')}</div>
          <div class="pr-sample"><b>Жители</b><div id="pr-names"></div></div>
        </div>
        <div class="pr-foot"><span id="pr-summary" role="status"></span>
          <button class="pr-link" id="pr-open" aria-haspopup="dialog" aria-controls="play-menu">Открыть меню ${icon('menu')}</button>
        </div>
      </section>
    </section>

    <section id="pr-keys" data-panel="keys" aria-labelledby="st-keys" hidden>
      ${SHORTCUTS.map(([title,symbol,items]) => `<section class="pr-pane"><h2>${icon(symbol)}${title}</h2>
        <dl>${items.map(([k,label]) => `<div class="pr-bind"><dt>${k.split(' ').map(smallKey).join(' ')}</dt><dd>${label}</dd></div>`).join('')}</dl></section>`).join('')}
    </section>

    <section id="pr-engine" data-panel="engine" aria-labelledby="st-engine" hidden>
      <section class="pr-pane">
        <div class="pr-line"><h2>Запросы ИИ</h2><button class="pr-btn" id="usage-refresh" hidden>${icon('refresh')} Обновить</button></div>
        <p id="pr-fetch" role="status"></p>
        <button class="pr-btn" id="usage-retry" hidden>Повторить</button>
        <div id="pr-budget" hidden>
          <div id="pr-requests"></div>
          <div class="pr-limit">
            <label for="limit">Порог за сеанс</label>
            <div class="pr-edit">
              <input id="limit" class="input" type="number" min="0" max="10000000" step="1" required aria-describedby="pr-result pr-policy" autocomplete="off">
              <button class="pr-btn" id="limit-save" disabled>Сохранить</button>
            </div>
          </div>
          <p id="pr-result" role="status"></p>
          <p id="pr-policy">0 означает «без ограничения». После порога жители переходят на встроенную логику. Начатые запросы могут превысить порог. Редактор и генерация изображений не учитываются. Это не денежный лимит.</p>
          <details><summary>Токены, ошибки и модели</summary><dl id="pr-models"></dl></details>
        </div>
      </section>
      <section class="pr-pane">
        <div class="pr-line"><h2>Мир и связь</h2><button class="pr-btn" id="st-ping">${icon('refresh')} Проверить</button></div>
        <div id="pr-world"></div>
        <dl><div class="pr-pair"><dt>Сервер игры</dt><dd id="pr-api" role="status"></dd></div>
          <div class="pr-pair"><dt>WebSocket</dt><dd id="pr-link-state"></dd></div></dl>
        <details><summary>Адрес, события и данные мира</summary><dl id="pr-technical"></dl></details>
      </section>
    </section>

    <section id="pr-help" data-panel="help" aria-labelledby="st-help" hidden>
      <div class="pr-about">
        <h2 id="pr-wordmark" aria-label="AI World">AI World</h2>
        <p>У каждого жителя свой характер, работа, друзья и планы. Люди знакомятся, переписываются, открывают компании, инвестируют, переезжают и стареют.</p>
        <p>Шрифты, значки и графики загружаются локально. Суммы в гривнах отмечены знаком ₴. Курс доллара доступен в рейтингах и статистике.</p>
        <h3>Старый просмотрщик</h3>
        <p>Для сравнения доступны прежняя 3D-сцена, лента событий и рейтинги.</p>
        <a class="pr-btn" href="classic.html">Открыть старый просмотрщик ${icon('external')}</a>
      </div>
    </section>
  </div>`;
}

function counter(value) {
  return Number.isSafeInteger(value) && value >= 0 ? nf(value) : '—';
}

function usageRows(data) {
  const total = key => {
    const values = data.models.map(model => model?.usage?.[key]);
    return values.every(n => Number.isSafeInteger(n) && n >= 0) ? values.reduce((s, n) => s + n, 0) : null;
  };
  const count = total('calls'), cap = data.decision_limit;
  const details = [
    row('Токены на входе / выходе', counter(total('prompt_tokens')) + ' / ' + counter(total('completion_tokens'))),
    row('Повторные запросы', counter(total('retries'))),
    row('Ошибки формата / API', counter(total('parse_failures')) + ' / ' + counter(total('errors'))),
    data.asked_ahead ? row('Пригодилось из запрошенных заранее', counter(data.asked_ahead_used) + ' из ' + counter(data.asked_ahead)) : '',
    total('substituted') ? row('Замены модели провайдером', counter(total('substituted'))) : '',
    ...data.models.map(m => row(m?.name || 'Без названия', counter(m?.usage?.calls) + ' зап.'))
  ];
  const summary = `<div class="pr-metric"><b>${counter(count)}</b><span>с открытия мира</span>
    <strong>${cap ? 'Порог: ' + nf(cap) : 'Без ограничения'}</strong></div>
    ${cap && count !== null ? `<progress aria-label="Доля запросов до порога" max="${cap}" value="${Math.min(count, cap)}"></progress>` : ''}`;
  return {summary, details:details.join('')};
}

// Новый экран при быстром возврате не должен показать старый порог поверх незавершённой записи.
let lastWrite;
async function usageRequest(write, submitted) {
  if (write) {
    lastWrite = post('/api/usage', { limit:submitted });
    try { return await lastWrite; }
    finally { lastWrite = null; }
  }
  if (lastWrite) await lastWrite.catch(() => {});
  return get('/api/usage');
}

function mountUsage(page, $) {
  const input = $('#limit'), save = $('#limit-save'), refresh = $('#usage-refresh'), retry = $('#usage-retry');
  const error = $('#pr-fetch'), result = $('#pr-result');
  let active = true, busy = false, current, notice = '', uncertain = false;
  page.cleanup(() => { active = false; });
  function feedback() {
    const invalid = !input.validity.valid;
    const changed = input.valueAsNumber !== current;
    save.disabled = busy || invalid || !changed;
    input.setAttribute('aria-invalid', String(invalid));
    result.classList.toggle('pr-warn', invalid);
    result.classList.toggle('pr-draft', changed && !invalid);
    result.textContent = invalid ? 'Введите целое число от 0 до 10 000 000.'
      : uncertain ? '' : changed ? 'Изменение ещё не сохранено.' : notice;
  }
  async function update(write = false) {
    if (busy || (write && (save.disabled || !input.reportValidity()))) return;
    busy = true;
    const submitted = input.valueAsNumber;
    const first = current === undefined;
    save.disabled = refresh.disabled = retry.disabled = true;
    const priorFocus = document.activeElement;
    error.classList.remove('pr-warn');
    error.textContent = write ? 'Сохраняем…' : first ? 'Загружаем данные…' : 'Обновляем…';
    notice = '';
    try {
      const data = await usageRequest(write, submitted);
      if (!active) return;
      if (!Array.isArray(data?.models) || !Number.isSafeInteger(data.decision_limit) || data.decision_limit < 0 ||
        (write && data.decision_limit !== submitted)) throw new Error('usage');
      const {summary, details} = usageRows(data);
      // Сохраняем новую правку во время ответа и незаписанный ввод при обновлении.
      if (first || (input.validity.valid && input.valueAsNumber === (write ? submitted : current))) {
        input.value = String(data.decision_limit);
      }
      current = data.decision_limit;
      uncertain = false;
      $('#pr-requests').innerHTML = summary;
      $('#pr-models').innerHTML = details;
      $('#pr-budget').hidden = false;
      refresh.hidden = false;
      retry.hidden = true;
      error.textContent = '';
      if (write) {
        notice = 'Порог сохранён.';
        toast.success('Порог сохранён', current ? nf(current) + ' за сеанс' : 'Без ограничения');
      }
    } catch {
      if (!active) return;
      if (write) uncertain = true;
      error.classList.add('pr-warn');
      error.textContent = first ? 'Данные об использовании ИИ недоступны.' :
        uncertain ? 'Запись не подтверждена. Проверьте порог кнопкой «Обновить».' :
        'Обновить не удалось. Ниже последние полученные данные.';
      retry.hidden = !first;
    } finally {
      if (active) {
        busy = false;
        refresh.disabled = retry.disabled = false;
        if (current !== undefined) feedback();
        if (document.activeElement === document.body && [save, refresh, retry].includes(priorFocus)) {
          const target = priorFocus === save ? input : refresh.hidden ? retry : refresh;
          if (target.getClientRects().length) target.focus({preventScroll:true});
        }
      }
    }
  }
  page.on(input, 'input', () => { notice = ''; feedback(); });
  page.on(input, 'keydown', e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); update(true); } });
  page.on(save, 'click', () => update(true));
  page.on(refresh, 'click', () => update());
  page.on(retry, 'click', () => update());
  update();
}

export default function mount(host) {
  const page = createPage(host);
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  let active = true, measuring = false, currentWorld;
  page.cleanup(() => { active = false; });
  host.innerHTML = template();
  const $ = sel => host.querySelector(sel);
  const buttons = [...host.querySelectorAll('#st-sections button')];
  function select(button) {
    for (const b of buttons) {
      const selected = b === button;
      b.setAttribute('aria-pressed', String(selected));
      $('#' + b.getAttribute('aria-controls')).hidden = !selected;
    }
  }
  for (const [index, button] of buttons.entries()) {
    page.on(button, 'click', () => select(button));
    page.on(button, 'keydown', e => {
      const i = {ArrowRight:index+1, ArrowLeft:index-1, Home:0, End:buttons.length-1}[e.key];
      if (!Number.isInteger(i) || e.ctrlKey || e.altKey || e.metaKey) return;
      e.preventDefault();
      const target = buttons[(i + buttons.length) % buttons.length];
      select(target);
      target.focus();
    });
  }
  select(buttons[0]);
  const mark = document.querySelector('.play-brand .signature');
  if (mark) $('#pr-wordmark').replaceChildren(mark.cloneNode(true));

  function sync() {
    const expanded = !document.body.classList.contains('sb-collapsed');
    const compact = settings.density === 'compact';
    for (const b of host.querySelectorAll('#st-density button')) {
      b.setAttribute('aria-pressed', String((b.dataset.v === 'compact') === compact));
    }
    $('#st-motion').setAttribute('aria-checked', String(!!settings.motion));
    $('#pr-motion-info').textContent = !settings.motion ? 'Переходы без движения' :
      media.matches ? 'Движение ограничено системой' : 'Плавные переходы включены';
    $('#st-sb').setAttribute('aria-checked', String(expanded));
    $('#pr-menu-info').textContent = expanded ? 'Значки и названия разделов' : 'Только значки разделов';
    const summary = (compact ? 'Компактно' : 'Свободно') + (expanded ? ' · с подписями' : ' · без подписей');
    if ($('#pr-summary').textContent !== summary) $('#pr-summary').textContent = summary;
  }
  function checkStorage(key, value) {
    const warning = $('#pr-local');
    if (ls.get(key, null) !== value) {
      warning.hidden = false;
      warning.textContent = 'Хранилище браузера недоступно. Изменение действует только в этой вкладке.';
    }
  }
  mountPreference(page, $('#st-motion'), checkStorage);
  const observer = new MutationObserver(sync);
  observer.observe(document.body, {attributes:true, attributeFilter:['class']});
  page.cleanup(() => observer.disconnect());
  page.on(media, 'change', sync);
  page.on(document, 'aiw:settings', sync);
  for (const b of host.querySelectorAll('#st-density button')) {
    page.on(b, 'click', () => {
      setSetting('density', b.dataset.v);
      checkStorage('density', b.dataset.v);
    });
  }
  page.on($('#st-motion'), 'click', () => {
    setSetting('motion', !settings.motion);
    checkStorage('motion', settings.motion);
  });
  page.on($('#st-sb'), 'click', () => {
    toggleSidebar();
    checkStorage('sbCollapsed', document.body.classList.contains('sb-collapsed'));
  });
  $('#pr-open').hidden = !document.getElementById('play-open');
  page.on($('#pr-open'), 'click', () => document.getElementById('play-open')?.click());
  page.on($('#st-reset'), 'click', () => {
    try {
      for (const key of FILTERS) localStorage.removeItem('aiw.' + key);
      toast.success('Фильтры сброшены', 'Применятся при следующем открытии страниц.');
    } catch {
      toast.error('Не удалось сбросить все фильтры', 'Проверьте доступ к хранилищу браузера.');
    }
  });

  async function measure() {
    if (measuring) return;
    measuring = true;
    const label = $('#pr-api');
    label.textContent = 'Проверяем…';
    $('#st-ping').setAttribute('aria-disabled', 'true');
    const start = performance.now();
    try {
      await get('/api/news?limit=1');
      if (active) label.textContent = 'Отвечает · ' + Math.round(performance.now() - start) + ' мс';
    } catch {
      if (active) label.textContent = 'Не отвечает';
    } finally {
      measuring = false;
      if (active) $('#st-ping').removeAttribute('aria-disabled');
    }
  }
  function world() {
    const w = R.world.value;
    if (currentWorld !== w || !w) {
      currentWorld = w;
      const date = w ? ruDate(w.date) : '—';
      $('#pr-sample-day').textContent = date;
      $('#pr-world').innerHTML = `<div class="pr-metric"><b>${esc(date)}</b></div><dl>
        ${row('Жители',counter(w?.residents?.length))}${row('Компании',counter(w?.businesses?.length))}
        ${row('Публикации',counter(w?.posts?.length))}</dl>`;
      const names = w?.residents?.slice(0, 5) || [];
      $('#pr-names').innerHTML = names.length ? names.map(r => `<div>
        <i style="--pr-h:${hueOf(r.name || '')}">${esc(initials(r.name))}</i>
        <b>${esc(r.name || '—')}</b><span>${esc(cityName(r.city))}</span></div>`).join('') :
        `<p>${w ? 'Нет жителей' : R.world.error ? 'Нет данных' : 'Загружаем…'}</p>`;
    }
    $('#pr-link-state').textContent = state.conn === 'on' ? 'Подключён' : state.conn === 'connecting' ? 'Подключаемся…' : 'Нет связи';
    $('#pr-technical').innerHTML = [
      row('Адрес', ORIGIN), row('Зерно мира', w?.seed), row('Контрольная сумма', w?.digest),
      row('Последнее событие', counter(state.headSeq || state.lastSeq)),
      row('Событий в памяти браузера', counter(eventsBuf.list.length))
    ].join('');
  }
  page.on($('#st-ping'), 'click', measure);
  page.watch([R.world, 'conn', 'events'], world);
  sync();
  measure();
  mountUsage(page, $);
  return page;
}
