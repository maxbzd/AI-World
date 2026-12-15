import { cancelVoice, mountVoice } from './studio-voice.js';
import { canMove, cue, echo, marker, reveal, slide, dissolve } from './foyer-motion.js';
import { beginLaunch } from './launch.js';
import { norm } from '/app/core/translit.js';
import { esc } from '/app/core/util.js';
import { avatar, cityName, profName, distName, LANGS, langName, COUNTRIES } from '/app/core/dict.js';

const query = new URLSearchParams(location.search);
const worldId = query.get('id');
const admit = query.has('add');
const schedules = { full_time: 'Будни · 8 часов', part_time: 'Будни · 4 часа',
  shifts: 'Смены 2/2 · 11 часов', freelance: 'Заказы · без оклада' };
const photos = {};
const labels = {
  city: 'Город',
  name: 'Имя и фамилия',
  sex: 'Пол',
  age: 'Возраст',
  district: 'Район',
  profession: 'Профессия',
  occupation: 'Навык и график',
  wage: 'Зарплата, ₴ / мес.',
  cash: 'Накопления, ₴',
  owns_home: 'Своё жильё',
  lifestyle: 'Уровень расходов',
  citizenship: 'Гражданство',
  real: 'Реальный человек · защита от тяжёлых сюжетов',
  skill: 'Мастерство',
  openness: 'Открытость',
  conscientiousness: 'Добросовестность',
  extraversion: 'Общительность',
  agreeableness: 'Доброжелательность',
  neuroticism: 'Тревожность',
  health: 'Здоровье',
  energy: 'Энергия',
  fitness: 'Физическая форма',
  mood: 'Настроение',
  headline: 'Коротко о герое',
  essence: 'Внутренний голос для модели',
  biography: 'Биография',
  height_cm: 'Рост, см',
  build: 'Телосложение',
  hair: 'Волосы',
  eyes: 'Глаза',
  skin: 'Кожа',
  face: 'Лицо',
  style: 'Стиль',
  voice: 'Голос',
  distinguishing: 'Особые приметы',
  attractiveness: 'Привлекательность',
  intelligence: 'Интеллект',
  talents: 'Таланты',
  education: 'Образование',
  learning_style: 'Как учится',
  way_of_thinking: 'Образ мышления',
  summary: 'Характер',
  temperament: 'Темперамент',
  values: 'Ценности',
  fears: 'Страхи',
  dreams: 'Мечты',
  flaws: 'Недостатки',
  quirks: 'Причуды',
  humor: 'Чувство юмора',
  speech_style: 'Манера речи',
  childhood: 'Детство',
  family: 'Семья',
  education_path: 'Учёба',
  career: 'Карьера',
  turning_points: 'Поворотные моменты',
  home: 'Дом',
  habits: 'Привычки',
  hobbies: 'Увлечения',
  tastes: 'Вкусы',
  wardrobe: 'Гардероб',
  love_life: 'Личная жизнь',
  friends: 'Друзья',
  family_members: 'Родные',
  secrets: 'Секреты',
  short_term: 'Ближайшие цели',
  long_term: 'Долгосрочные цели',
};
const title = (k) => labels[k.split('.').at(-1)] || langName(k.split('.').at(-1));
const read = (p, k) => k.split('.').reduce((o, a) => o?.[a], p);
function write(p, k, v) {
  const path = k.split('.'),
    last = path.pop();
  path.reduce((o, a) => o[a], p)[last] = v;
}
const limits = (k) =>
  k === 'age'
    ? 120
    : k.endsWith('height_cm')
      ? 300
      : ['cash', 'wage'].includes(k)
        ? 1e10
        : /^(traits|languages)\./.test(k)
          ? 1
          : 100;
const sections = (p) => {
  const group = (k) =>
    Object.keys(read(p, k))
      .filter((x) => x !== 'appearance')
      .map((x) => k + '.' + x);
  return {
    Профиль: [
      'name',
      'age',
      'sex',
      'profession',
      ...(p.occupation ? ['occupation'] : []),
      'city',
      'district',
      'portrait.headline',
      'portrait.biography',
      'portrait.essence',
      'real',
    ],
    Характер: [...group('traits'), ...group('portrait.personality')],
    Внешность: group('portrait.appearance'),
    Способности: ['skill', ...group('body'), ...group('portrait.mind')],
    Биография: [...group('portrait.history'), ...group('portrait.relationships')],
    'Быт и деньги': ['cash', 'wage', 'owns_home', 'lifestyle', ...group('portrait.daily_life')],
    'Цели и тайны': [...group('portrait.goals'), 'portrait.secrets'],
    Языки: ['citizenship', ...group('languages')],
  };
};
const $ = (s) => document.querySelector('#studio ' + s);
const btn = (a, t, c = '') => `<button type="button" class="${c}" data-do="${a}">${t}</button>`;
async function api(path, body) {
  const response = await fetch(
    '/app/api/studio/' + encodeURIComponent(worldId) + '/' + path,
    body
      ? {
          method: 'POST',
          headers: { 'X-AIWorld': '1', 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }
      : {},
  );
  if (!response.ok)
    throw Error(
      (await response.json().catch(() => ({}))).error ||
        'Не удалось выполнить запрос. Проверьте связь с сервером.',
    );
  return response.json();
}
function draft(key, action, value, expected) {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open('aiworld-studio', 1);
    req.onupgradeneeded = () => req.result.createObjectStore('drafts');
    req.onerror = () => reject(req.error);
    req.onsuccess = () => {
      const db = req.result,
        tx = db.transaction('drafts', 'readwrite'),
        store = tx.objectStore('drafts');
      let result, conflict = false;
      if (action === 'put') {
        store.get(key).onsuccess = ({target}) => {
          if ((target.result?.stamp ?? null) !== expected) {
            conflict = true;
            tx.abort();
          } else result = store.put(value, key);
        };
      } else result = store[action](key);
      tx.oncomplete = () => resolve(result?.result);
      tx.onabort = () => reject(conflict ? Error('Черновик открыт в другой вкладке. Обновите страницу, чтобы не заменить чужие изменения.') : tx.error);
      db.close();
    };
  });
}

const root = document.querySelector('#studio');
// Use the native top layer for focus containment, including prompts opened from
// an already-modal workshop. No network work is done until an explicit yes.
function decide({ title, message, approve, field, danger, preview, returnTo = document.activeElement }) {
  if (document.getElementById('st-decision')) return Promise.resolve(null);
  const box = document.createElement('dialog');
  box.id = 'st-decision';
  box.setAttribute('aria-labelledby', 'st-question');
  box.setAttribute('aria-describedby', 'st-note');
  const notice = !approve;
  box.innerHTML = `
    <div class="st-question-head">
      <span>${preview ? (admit ? 'НОВЫЕ ЖИТЕЛИ' : 'ПЕРВЫЙ ДЕНЬ　 /　 ЭТАП 3 ИЗ 3') : 'СТУДИЯ　 /　 ПЕРСОНАЖИ'}</span>
      <h2 id="st-question"></h2>
    </div>
    ${preview ? `<div class="st-counts">
        <span><b>${preview.people}</b> Жители</span><span><b>${preview.cities}</b> Города</span>
      </div>` : ''}
    <p id="st-note"></p>
    ${field ? `<label>${esc(field.label)}<input type="text"></label>` : ''}
    <footer>
      ${notice ? '' : '<button type="button" data-answer="no">Отмена</button>'}
      <button type="button" class="${danger ? 'danger' : 'primary'}" data-answer="yes">${esc(approve || 'Понятно')}</button>
    </footer>`;
  box.classList.toggle('is-entry', !!preview);
  box.querySelector('h2').textContent = title;
  box.querySelector('p').textContent = message;
  const input = box.querySelector('input');
  if (input) input.value = field.value;
  document.body.append(box);
  return new Promise(resolve => {
    const yes = box.querySelector('[data-answer=yes]');
    box.addEventListener('close', () => {
      const answer = box.returnValue === 'yes' ? input ? input.value : true : null;
      box.remove();
      if (returnTo?.isConnected) {
        returnTo.focus({ preventScroll:true });
        if (answer === null) echo(returnTo);
      }
      resolve(answer);
    }, { once:true });
    box.onclick = e => {
      const answer = e.target.closest('[data-answer]')?.dataset.answer;
      if (answer && box.open) box.close(answer);
    };
    box.onkeydown = e => {
      e.stopPropagation();
      if (e.isComposing) return;
      if (e.key === 'Tab' && !e.ctrlKey && !e.altKey && !e.metaKey) {
        if (e.target === (e.shiftKey ? focus : yes)) {
          e.preventDefault();
          (e.shiftKey ? yes : focus).focus();
        }
        return;
      }
      if (e.key !== 'Enter') return;
      if (e.repeat) e.preventDefault();
      else if (input && e.target === input) { e.preventDefault(); yes.click(); }
    };
    const focus = input || box.querySelector('[data-answer=no]') || yes;
    focus.autofocus = true;
    box.showModal();
    input?.select();
  });
}
function inform(message) {
  return decide({title:'Проверьте досье', message});
}
async function prepare(offline = false) {
  const splash = (html) =>
    (root.innerHTML = `<div class="st-welcome"><div><img src="mark.svg" alt="AI World" class="wordmark"><strong>${admit ? 'НОВЫЕ ЖИТЕЛИ' : 'СТУДИЯ　 /　 ЭТАП 2 ИЗ 3'}</strong>${html}</div></div>`);
  const progress = (done, total) =>
    splash(
      `<h1>${admit ? 'Открываем редактор' : 'Создаём жителей'}</h1><p>${admit ? 'Новый герой добавится без замены прежних жителей.' : offline ? 'Готовим досье по встроенным правилам.' : 'Пишем биографии, черты характера и цели.'}</p><progress ${total ? 'max="' + total + '" value="' + done + '"' : ''}></progress><small>${total ? done + ' из ' + total : 'Готовим первые досье…'}</small>${!admit && !offline ? btn('offline', 'Завершить по правилам') : ''} <a href="/menu/#worlds">К мирам</a>`,
    );
  progress();
  root.onclick = (e) => {
    if (e.target.dataset.do === 'offline') {
      offline = true;
      e.target.disabled = true;
      e.target.textContent = 'После текущего портрета…';
    }
    if (e.target.dataset.do === 'retry') prepare(offline);
    if (e.target.dataset.do === 'rules') prepare(true);
  };
  try {
    let data;
    do {
      data = await api('prepare', { offline, admit });
      if (data.remaining) progress(data.total - data.remaining, data.total);
    } while (data.remaining);
    const key = worldId + ':' + data.revision + (admit ? ':add' : '');
    editor(data, key, await draft(key, 'get').catch(() => null));
  } catch (err) {
    splash(
      `<h1>Пауза</h1><p>${esc(err.message)}</p>${btn('retry', 'Повторить', 'gold')} ${btn('rules', 'Без модели')} <a href="/menu/#worlds">К мирам</a>`,
    );
  }
}
prepare(!query.has('models') || admit);

function editor(data, key, saved) {
  const { revision, jobs, max_people: cap } = data;
  // Localise generated job and district identifiers once, before the first edit.
  for (const x of data.people) {
    const portrait = x.portrait;
    const job = profName(x.profession).toLocaleLowerCase('ru');
    if (x.profession) {
      portrait.biography = portrait.biography.replace(' ' + x.profession + ', живёт', ' ' + job + ', живёт');
      if (portrait.history.career === 'Сейчас: ' + x.profession + '.')
        portrait.history.career = 'Сейчас: ' + job + '.';
    }
    portrait.biography = portrait.biography.replace('(' + x.district + ')', '(' + distName(x.district) + ')');
  }
  let people = saved?.people ?? data.people,
    p = people.find((x) => x.id === saved?.selected) || people[0],
    tab = saved?.tab || 'Профиль',
    search = '',
    chats = saved?.chats || {},
    timer,
    writing = Promise.resolve(),
    stamp = saved?.stamp ?? null,
    next =
      Math.max(
        data.next_id - 1,
        ...people.map((x) => x.id),
        ...data.people.map((x) => x.id),
        ...Object.keys(chats).map(Number),
      ) + 1;
  Object.assign(photos, saved?.photos);
  const undo = [],
    pending = new Set(),
    messagesInProgress = new Map(saved?.messagesInProgress ?? []),
    fieldScopes = new Map(saved?.fieldScopes ?? []);
  const models = data.editors || [], canChat = models.length > 0;
  const safeDefault = models.find(m => !m.confirm)?.id || '';
  const choices = saved?.choices ?? { create: safeDefault, edit: safeDefault };
  let description = saved?.description ?? '', shown, generation = 0;
  const voice = { worldId, revision, admit, ready: data.deepgram_ready };
  const selectedModel = kind => models.find(m => m.id === choices[kind]);
  const editorName = () => selectedModel('edit')?.name || (canChat ? 'выберите модель' : 'без модели');
  function modelPicker(kind) {
    const title = kind === 'create' ? 'Модель создания' : 'Модель правок';
    return `<label class="studio-model">${title}<select aria-label="${title}" data-model="${kind}">
      ${!selectedModel(kind) ? '<option value="" selected disabled>Выберите доступную модель</option>' : ''}
      ${models.map(m => `<option value="${esc(m.id)}" ${choices[kind] === m.id ? 'selected' : ''}>${esc(m.name)}${m.model === m.name ? '' : ' · ' + esc(m.model)}${m.paid ? ' · платная' : m.confirm ? ' · тариф сервиса' : ''}</option>`).join('')}
    </select></label>`;
  }
  function modelRequest(kind, fill = false) {
    const model = selectedModel(kind);
    if (!model) { alert('Выберите доступную модель. Запрос не отправлен.'); return null; }
    if (model.confirm && !confirm(`${model.name} · ${model.model}. Возможна оплата по тарифу сервиса. Отправить ${fill ? 'до двух запросов' : 'один запрос'}?`)) return null;
    return { model_id: model.id, confirm_cost: model.confirm };
  }
  const usage = result => result.model ? `${result.model} · обращений: ${result.calls}` : '';
  let listPage = 0;
  const pageSize = 36;
  const workLabels = Object.fromEntries(data.fields.map(([key, title]) => [key, title]));
  const catalogue = (p) => p == null || Object.hasOwn(jobs, p);
  const jobLabel = (person) => person.occupation ? person.profession : profName(person.profession);
  const validTitle = v => typeof v === 'string' && v === v.trim()
    && [...v].length >= 2 && [...v].length <= 120 && /[\p{L}]/u.test(v)
    && !/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]/u.test(v);
  const options = {
    sex: { female: 'Женский', male: 'Мужской' },
    lifestyle: { budget: 'Экономный', standard: 'Обычный', premium: 'Высокий' },
    city: Object.fromEntries(Object.keys(data.cities).map((c) => [c, cityName(c)])),
    district: Object.fromEntries(
      Object.values(data.cities)
        .flat()
        .map((d) => [d, distName(d)]),
    ),
    citizenship: Object.fromEntries(COUNTRIES.map(([c, n]) => [c, n])),
  };
  root.classList.add('cast-studio');
  root.innerHTML = `<header class="st-bar">
    <a href="/menu/#worlds" class="leave" title="Вернуться в список миров">
      <svg class="bars" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M3 5h18M3 12h18M3 19h18"/></svg>
      <img class="wordmark" src="mark.svg" alt="AI World">Миры</a>
    <div class="st-world-label"><strong>${admit ? 'ДОБАВЛЕНИЕ ЖИТЕЛЕЙ' : 'СТУДИЯ · ЭТАП 2 ИЗ 3'}</strong>
      <div title="${esc(data.name)}">${esc(data.name)}</div></div>
    <small role="status" tabindex="-1" data-tone="idle"></small>
    ${btn('undo','↶ Отменить','st-undo')}
    ${btn('start',admit ? 'Добавить в мир' : 'Войти в мир <span aria-hidden="true">→</span>', 'gold')}
  </header>
  <section class="st-start-error" role="alert" hidden tabindex="-1"></section>
  <div class="st-layout">
    <aside class="st-sidebar" aria-label="Состав мира">
      <div class="st-roster-title"><div><span class="st-index">СОСТАВ${!admit && Number.isSafeInteger(data.seed) && data.seed >= 0 ? `<span class="st-code" title="Код исходного состава до изменений"> · КОД ${data.seed}</span>` : ''}</span><h2>${admit?'Новые жители':'Персонажи'} <sup></sup></h2></div>${btn('create','＋ Новый','st-create')}</div>
      <div class="st-row st-quick">${btn('add','Вручную')}${btn('random','Случайный')}</div>
      <div class="cast-search"><span aria-hidden="true">⌕</span><input id="st-query" type="search" placeholder="Имя, город или №" aria-label="Найти персонажа" aria-keyshortcuts="Control+K Meta+K"><kbd>Ctrl K</kbd></div>
      <div class="st-filters"><select id="st-city" aria-label="Город в списке персонажей"></select><button type="button" data-do="search-reset-top" title="Сбросить фильтры" aria-label="Сбросить фильтры" hidden>×</button><button type="button" data-do="bulk-show" aria-label="Выбрать нескольких персонажей" aria-pressed="false">Выбрать</button></div>
      <small class="st-out-of-filter" hidden>Открытое досье вне выборки. ${btn('search-reset','Найти в списке')}</small>
      <div class="st-list" aria-label="Персонажи"></div>
      <div class="st-selection" hidden><span id="st-chosen" role="status"></span>${btn('bulk-edit','Изменить','gold')}${btn('bulk-clear','Снять','st-clear')}</div>
      <div class="st-row st-pager"><button type="button" data-do="page-prev" aria-label="Предыдущая страница">‹</button><span aria-live="polite"></span><button type="button" data-do="page-next" aria-label="Следующая страница">›</button></div>
    </aside>
    <main class="st-main" aria-label="Редактор досье"></main>
    <aside class="st-chat" id="st-coauthor" aria-label="Соавтор" hidden></aside>
  </div>`;
  let scenario = saved?.scenario ?? { links: [], firms: [] },
    locks = saved?.locks ?? {},
    versions = saved?.versions ?? [],
    conversation = saved?.conversation ?? [];
  const scores = ['Симпатия', 'Доверие', 'Уважение', 'Ревность', 'Привязанность', 'Обида'];
  const preset = [75, 70, 65, 5, 65, 5];
  const connection = (from, to, kind, story, values = preset) => ({
    from,
    to,
    kind,
    story,
    scores: [...values],
  });
  // A shared past is seeded once. Each participant holds a separate memory.
  if (!saved && !admit) {
    const waiting = new Map();
    for (const x of people) {
      const y = waiting.get(x.city);
      if (!y) {
        waiting.set(x.city, x);
        continue;
      }
      waiting.delete(x.city);
      const pair = [
        ['Соседи', 'Вы вместе спасли двор от застройки.', 'Помню, кто первым собрал подписи соседей.'],
        [
          'Друзья',
          'Вместе вели киноклуб. Всё ещё храню афиши.',
          'Киноклуб распался после спора о деньгах. Хочу помириться.',
        ],
        [
          'Соперники',
          'Мы претендовали на одну стипендию. До сих пор обидно.',
          'Мне досталась стипендия. Стараюсь избегать разговоров о конкурсе.',
        ],
        [
          'Коллеги',
          'После сорванного срока мы вместе переделали весь проект за выходные.',
          'Я до сих пор благодарен за помощь, хотя премию пришлось разделить.',
        ],
        [
          'Старые знакомые',
          'Пару лет назад нас познакомили на открытии выставки.',
          'После выставки мы несколько раз вместе гуляли по городу.',
        ],
        [
          'Соседи',
          'У нас общий ключ от мастерской во дворе.',
          'Собираюсь превратить старую мастерскую в студию, но пока держу это в тайне.',
        ],
        [
          'Друзья',
          'Мы тренировались на одной беговой дорожке и вместе пробежали первые пять километров.',
          'Хочу вернуть наши утренние пробежки.',
        ],
        [
          'Знакомые',
          'Однажды в ночном автобусе мы разговорились до конечной.',
          'Помню тот разговор. Никому больше я так не открывался.',
        ],
      ][(x.id + y.id * 3 + scenario.links.length / 2) % 8];
      scenario.links.push(
        connection(y.id, x.id, pair[0], pair[1], pair[0] === 'Соперники' ? [31, 28, 80, 50, 22, 65] : preset),
        connection(x.id, y.id, pair[0], pair[2], [60, 55, 70, 10, 42, 20]),
      );
    }
    // Reconnect residents without a local peer, and a few pairs in different cities.
    const remote = [...waiting.values()];
    for (const x of people) if (x.id % 5 === 1 && !remote.includes(x)) remote.push(x);
    for (let j = 0; j < remote.length; j++) {
      const x = remote[j],
        y = remote[(j + 1) % remote.length];
      if (!y || x.city === y.city) continue;
      scenario.links.push(
        connection(
          x.id,
          y.id,
          'По переписке',
          'На языковом курсе мы обменялись адресами. Теперь жду письма из города ' + cityName(y.city) + '.',
          [62, 48, 73, 4, 35, 0],
        ),
      );
    }
  }
  const byId = (id) => people.find((x) => x.id === id);
  function liveScene() {
    const ids = new Set(people.map((x) => x.id));
    return {
      links: scenario.links.filter((l) => ids.has(l.from) && ids.has(l.to)),
      firms: scenario.firms.filter((f) => ids.has(f.owner)),
    };
  }
  const locked = (id, k) => locks[id]?.some(path => k === path || k.startsWith(path + '.'));
  const snapshot = () => ({ people, scenario, photos: { ...photos }, id: p?.id, locks });
  function checkpoint() {
    undo.push({ snapshot: structuredClone(snapshot()) });
    if (undo.length > 50) undo.shift();
  }
  function restore(s) {
    ({ people, scenario, locks } = structuredClone(s));
    for (const k in photos) delete photos[k];
    Object.assign(photos, s.photos);
    p = byId(s.id) || people[0];
    next = Math.max(next, ...people.map((x) => x.id + 1));
    tab = 'Профиль';
  }
  const panel = document.createElement('dialog');
  panel.className = 'workshop';
  root.append(panel);
  const command = (id, text, c = '') =>
    `<button type="button" class="${c}" data-tool="${id}">${esc(text)}</button>`;
  panel.addEventListener('close', () => {
    if (!panel.open) cancelVoice();
    // The browser returns focus synchronously. Only echo the real recipient.
    const focused = document.activeElement;
    if (!panel.open && focused?.matches('button,summary') && root.contains(focused)) echo(focused);
  });
  panel.addEventListener('cancel', cancelVoice);
  function modal(title, html, handler) {
    cancelVoice();
    const changing = panel.open && panel.getAttribute('aria-label') !== title;
    panel.setAttribute('aria-label', title);
    panel.innerHTML = `<header><h2>${esc(title)}</h2>${command('exit', 'Закрыть ×')}</header>${html}`;
    panel.onclick = async (e) => {
      e.stopPropagation();
      const b = e.target.closest('[data-tool]');
      if (!b) return;
      if (b.dataset.tool === 'exit') {
        panel.close();
        return;
      }
      try {
        await handler(b.dataset.tool, b);
      } catch (error) {
        inform(error.message);
      }
    };
    panel.onkeydown = (e) => {
      e.stopPropagation();
      if (e.target.matches('g[data-tool]') && ['Enter', ' '].includes(e.key)) {
        e.preventDefault();
        e.target.dispatchEvent(new MouseEvent('click', { bubbles: true }));
      }
    };
    panel.oninput = (e) => e.stopPropagation();
    if (!panel.open) panel.showModal();
    panel.scrollTop = 0;
    if (changing) reveal('workshop', [panel.querySelector('h2'),panel.children[1]]);
  }
  const q = (s) => panel.querySelector(s);
  function done() {
    panel.close();
    render();
    save();
  }
  function audit(xs, scene) {
    const errors = [],
      badJob = xs.find(x => catalogue(x.profession) ? !!x.occupation :
        (!validTitle(x.profession) || x.age < 18 || !x.occupation ||
        !Object.hasOwn(workLabels, x.occupation.field) ||
        !Object.hasOwn(schedules, x.occupation.schedule) ||
        (x.occupation.schedule === 'freelance' && x.wage !== 0))),
      index = new Map(xs.map((x) => [x.id, x])),
      budget = new Map(xs.map((x) => [x.id, x.cash]));
    if (xs.length < 1 || xs.length > cap) errors.push('Допустимый размер состава: от 1 до ' + cap);
    if (badJob) errors.push(badJob.name + ': проверьте свободную профессию, навык, график и оклад.');
    const pairs = new Map(),
      parents = new Map();
    for (const l of scene.links) {
      const from = index.get(l.from),
        to = index.get(l.to);
      const kind = typeof l.kind === 'string' ? l.kind.trim().toLowerCase() : '';
      if (from && to && kind === 'родитель') {
        const key = from.id + '/' + to.sex;
        if (to.age < from.age + 16)
          errors.push(to.name + ' · возраст родителя должен быть больше минимум на 16 лет');
        if (parents.has(key)) errors.push(from.name + ' · родитель уже указан');
        parents.set(key, to.id);
      }
      if (from && to && ['брак', 'пара'].includes(kind)) {
        if (Math.min(from.age, to.age) < 18)
          errors.push('Проверьте возраст пары · ' + from.name + ' и ' + to.name);
        for (const [x, y] of [
          [from, to],
          [to, from],
        ]) {
          if (pairs.has(x.id) && pairs.get(x.id) !== y.id) errors.push(x.name + ' · уже есть партнёр');
          pairs.set(x.id, y.id);
        }
      }
      if (
        !index.has(l.from) ||
        !index.has(l.to) ||
        l.from === l.to ||
        typeof l.kind !== 'string' ||
        !l.kind.trim() ||
        typeof l.story !== 'string' ||
        !Array.isArray(l.scores) ||
        l.scores.length !== 6 ||
        l.scores.some((v) => !Number.isInteger(v) || v < 0 || v > 100)
      )
        errors.push('Проверьте участников и шкалы связи');
    }
    function ancestry(id) {
      const seen = new Set([id]);
      for (const child of seen)
        for (const sex of ['female', 'male']) {
          const parent = parents.get(child + '/' + sex);
          if (parent) seen.add(parent);
        }
      return seen;
    }
    for (const [a, b] of pairs)
      if (a < b) {
        const relatives = ancestry(a);
        if ([...ancestry(b)].some((id) => relatives.has(id)))
          errors.push('Проверьте родство пары · ' + index.get(a).name + ' и ' + index.get(b).name);
      }
    for (const f of scene.firms) {
      const x = index.get(f.owner),
        sector = data.industries.find((a) => a.id === f.kind);
      if (
        !x ||
        !sector ||
        x.age < 18 ||
        typeof f.name !== 'string' ||
        !f.name.trim() ||
        !Number.isInteger(f.capital) ||
        f.capital < Math.max(1, sector.min) ||
        budget.get(f.owner) < f.capital
      )
        errors.push('Проверьте компанию «' + f.name + '», возраст и средства владельца');
      budget.set(f.owner, budget.get(f.owner) - f.capital);
    }
    return errors;
  }
  function writer() {
    const target = p;
    const fields = [
      'portrait.biography',
      'portrait.headline',
      'portrait.personality.summary',
      'portrait.personality.speech_style',
      'portrait.history.career',
    ].filter((k) => !locked(p.id, k));
    const caption = 'Тексты · DeepSeek V4.1 Flash';
    if (p.real || p.age < 18 || !fields.length)
      return modal(caption, '<p>Нужен вымышленный взрослый персонаж с открытыми для правок текстовыми полями.</p>');
    modal(caption,
      `<label>Для какого поля написать текст?
         <select>${fields.map((k) => `<option value="${k}">${esc(title(k))}</option>`).join('')}</select></label>
       <details><summary>Сейчас в досье · не отправляется</summary><p data-current></p></details>
       <label>Сюжетные детали
         <textarea maxlength="1000" rows="4" autocomplete="off" placeholder="Кондитер. Потеряла рецепт отца, а к субботе нужно испечь торт для семейного кафе."></textarea></label>
       <p>SandBase и поставщик модели получат сюжетные детали и инструкцию для поля. Игра не приложит досье, фото или историю чата. <a href="https://www.sandbase.ai/privacy" target="_blank" rel="noopener noreferrer">Обработка данных</a></p>
       <label><input type="checkbox" style="width:auto"> Мне есть 18 лет. Персонаж вымышленный и совершеннолетний. В задании нет реальных людей и личных данных. Принимаю <a href="https://www.sandbase.ai/terms" target="_blank" rel="noopener noreferrer">условия SandBase</a>.</label>
       ${command('write', 'Отправить в SandBase · :free', 'ai')}
       <p role="status"></p>
       <div data-preview hidden style="padding-bottom:12px"><article><strong></strong><p></p></article>
       ${command('insert', 'Заменить текст поля', 'gold')} ${command('discard', 'Отклонить')}</div>`,
      async (action, button) => {
        if (action === 'discard') return reset();
        if (target !== p || p.real || p.age < 18 || !fields.includes(field.value) || locked(p.id, field.value))
          throw Error('Выберите доступное поле заново.');
        if (action === 'insert') {
          if (!proposal || proposal.field !== field.value || read(p, field.value) !== proposal.old)
            throw Error('Поле изменилось. Откройте «Тексты» заново.');
          remember();
          write(p, field.value, proposal.text);
          const groups = sections(p);
          tab = Object.keys(groups).find((t) => groups[t].includes(field.value));
          return done();
        }
        if (action !== 'write' || !consent.checked || !brief.value.trim()) return;
        const old = read(p, field.value);
        reset();
        for (const el of [field, brief, button, consent]) el.disabled = true;
        feedback.textContent = 'Проверяю цену и запрашиваю текст…';
        try {
          const { text } = await api('sandbase', { field: field.value, brief: brief.value.trim(), consent: true });
          if (!panel.open || !button.isConnected || target !== p) return;
          proposal = { field: field.value, old, text };
          preview.querySelector('strong').textContent = 'Вариант · ' + title(field.value);
          preview.querySelector('p').textContent = text;
          preview.hidden = false;
          feedback.textContent = 'Проверьте текст. Ничего не изменено.';
          preview.scrollIntoView({ block: 'nearest' });
        } catch (err) { feedback.textContent = err.message; }
        finally {
          field.disabled = brief.disabled = consent.disabled = false;
          consent.checked = false;
          button.disabled = true;
        }
      },
    );
    const field = q('select'), brief = q('textarea'), consent = q('input');
    const preview = q('[data-preview]'), feedback = q('[role=status]'), send = q('[data-tool=write]');
    let proposal;
    function reset() {
      proposal = null;
      preview.hidden = true;
      feedback.textContent = '';
      q('[data-current]').textContent = read(target, field.value) || 'Пока пусто';
      send.disabled = !consent.checked || !brief.value.trim();
    }
    brief.oninput = field.onchange = () => { consent.checked = false; reset(); };
    consent.onchange = () => { send.disabled = !consent.checked || !brief.value.trim(); };
    reset();
    brief.focus();
  }
  function card() {
    const traits = Object.entries(p.traits);
    const point = (i, v) =>
      [
        105 + 85 * v * Math.sin((i * 2 * Math.PI) / traits.length),
        105 - 85 * v * Math.cos((i * 2 * Math.PI) / traits.length),
      ].join(',');
    const polygon = (v) => traits.map(([, n], i) => point(i, v ?? n)).join(' ');
    const warnings = audit(people, liveScene());
    const bioAge = p.portrait.biography.match(/(?:^|,\s*)(\d{1,3}) (?:год|года|лет)(?:[,.]|$)/u);
    if (bioAge && Number(bioAge[1]) !== p.age) warnings.push('В начале биографии указан другой возраст');
    if (people.some((x) => x !== p && x.name === p.name)) warnings.push('В мире есть полный тёзка');
    if (!p.profession && p.wage) warnings.push('Есть зарплата без профессии');
    if (p.age < 18 && p.profession) warnings.push('Проверьте занятость несовершеннолетнего');
    modal(
      'Досье · ' + p.name,
      `<section class="bio">${picture(p, 134)}<div><strong>${esc(cityName(p.city))} · ${p.age}</strong><h2>${esc(p.portrait.headline)}</h2><p>${esc(p.portrait.biography)}</p></div></section>
    ${warnings.map((w) => '<p>⚠ ' + esc(w) + '</p>').join('')}
    <div class="bio"><svg width="210" viewBox="0 0 210 210">${[1, 0.75, 0.5, 0.25].map((v) => `<polygon points="${polygon(v)}" stroke="#ffffff35" fill="none"/>`).join('')}<polygon points="${polygon()}" stroke="orange" fill="#f6a02c50"/>${traits.map(([k, v], i) => `<circle cx="${point(i, v).split(',')[0]}" cy="${point(i, v).split(',')[1]}" r="5" fill="orange"><title>${esc(title(k))} · ${Math.round(v * 100)}</title></circle>`).join('')}</svg><div>${glimpse().replaceAll('data-do', 'data-tool')}</div></div>
    ${command('archive', 'Библиотека и версии')} ${command('image', '✦ Создать портрет', 'ai')} ${command('edit', 'Редактировать', 'gold')}`,
      async (a, b) => {
        if (a === 'archive') return archive();
        if (a === 'image') {
          if (!data.editor) throw Error('Подключите модель в настройках.');
          const target = p;
          const image_model = await decide({
            title:'Создать портрет?',
            message:'Модель изображений текущего провайдера. Генерация может быть платной. Нужна поддержка /images/generations и b64_json.',
            field:{label:'Модель изображений', value:'gpt-image-1'}, approve:'Создать портрет',
          });
          if (!image_model || target !== p || !panel.open || !b.isConnected) return;
          b.disabled = true;
          b.textContent = 'Рисуем…';
          try {
            const { image } = await api('chat', { person: p, message: '', history: [], image_model });
            if (!b.isConnected || !panel.open || target !== p) return;
            const file = await (await fetch('data:image/png;base64,' + image)).blob();
            await root.onchange({ target: { type: 'file', files: [file] } });
            card();
          } finally {
            b.disabled = false;
            b.textContent = '✦ Создать портрет';
          }
          return;
        }
        if (a !== 'edit') tab = a;
        done();
      },
    );
  }
  async function archive() {
    const library = (await draft('library-v1', 'get')) || [];
    modal(
      'Библиотека и версии',
      `<p>В библиотеку попадут профиль и фото без связей. Версии содержат весь состав и компании этого черновика.</p>
    ${command('keep', '＋ В библиотеку')} ${command('version', 'Сохранить версию', 'gold')}
    <h3>На этом устройстве</h3>${library.map(({ person }, i) => `<article>${esc(person.name)}　${command('load:' + i, 'Добавить в мир')} ${command('drop:' + i, 'Убрать')}</article>`).join('') || 'Пока пусто'}
    <h3>Версии состава</h3>${versions.map((v, i) => `<article>${esc(v.name)} · ${v.state.people.length} чел.　${command('restore:' + i, 'Восстановить')} ${command('forget:' + i, 'Убрать')}</article>`).join('') || 'Пока пусто'}`,
      async (action) => {
        const [a, i] = action.split(':');
        if (a === 'keep' || a === 'drop') {
          if (a === 'keep') library.unshift({ person: p, photo: photos[p.id] });
          else library.splice(i, 1);
          await draft('library-v1', 'put', library);
        } else if (a === 'version') {
          const name = await decide({
            title:'Сохранить версию', message:'В версию войдут весь состав и компании этого черновика.',
            field:{label:'Название версии', value:new Date().toLocaleString('ru')}, approve:'Сохранить',
          });
          if (!name || !panel.open) return;
          if (name) versions.unshift({ name, state: structuredClone(snapshot()) });
        } else if (a === 'forget') versions.splice(i, 1);
        else {
          checkpoint();
          if (a === 'restore') restore(versions[i].state);
          else {
            const item = library[i];
            p = { ...structuredClone(item.person), id: next++ };
            people.unshift(p);
            if (item.photo) photos[p.id] = item.photo;
            tab = 'Профиль';
          }
          return done();
        }
        save();
        archive();
      },
    );
  }
  function constellation(edges) {
    const peers = [...new Set(edges.flatMap((l) => [l.from, l.to]))].filter((id) => id !== p.id);
    if (!peers.length) return '';
    const columns = innerWidth < 590 ? 2 : 4,
      width = 155 * columns,
      rows = Math.ceil(peers.length / columns),
      height = 86 + rows * 92;
    const nodes = peers.map((id, i) => {
      const count = Math.min(columns, peers.length - columns * Math.floor(i / columns));
      const x = (width * ((i % columns) + 0.5)) / count,
        y = 112 + 92 * Math.floor(i / columns);
      const link = edges.find((l) => l.to === id) || edges.find((l) => l.from === id);
      const color = link.scores[5] > link.scores[1] ? '#fb958e' : '#74cbb3';
      const target = byId(id);
      return { x, y, color, target, link };
    });
    return `<div class="orbit"><svg viewBox="0 0 ${width} ${height}" aria-label="Карта ближайших связей">
      ${nodes.map(({ x, y, color }) => `<path d="M${width / 2} 34 Q${width / 2} ${y - 30} ${x} ${y}" fill="none" stroke="${color}" stroke-opacity=".6" stroke-width="1.5"/>`).join('')}
      <rect x="${width / 2 - 120}" y="10" width="240" height="44" rx="22" fill="#4d3520" stroke="#f0a443"/><text x="${width / 2}" y="37">${esc(p.name.slice(0, 26))}</text>
      ${nodes.map(({ x, y, color, target, link }) => `<g data-tool="go:${target.id}" role="button" tabindex="0" transform="translate(${x},${y})"><title>${esc(target.name)}</title><rect x="-73" y="-28" width="146" height="56" rx="14" stroke="${color}" fill="#17262d"/><text y="-3">${esc(target.name.slice(0, 17))}</text><text y="16" style="fill:${color};font-size:12px">${esc(link.kind.slice(0, 18))}</text></g>`).join('')}
    </svg></div>`;
  }
  function network() {
    const { links, firms } = liveScene();
    const edges = links.filter((l) => l.from === p.id || l.to === p.id);
    modal(
      'Связи и бизнес · ' + p.name,
      `
    ${constellation(edges)}<div class="network"><div>${
      edges
        .map((l) => {
          const x = byId(l.from === p.id ? l.to : l.from);
          return `<article>${command('go:' + x.id, (l.from === p.id ? '→ ' : '← ') + x.name)} ${command('link:' + scenario.links.indexOf(l), l.kind + ' · Изменить', 'ai')}<p>${esc(l.story)}</p><small>${scores.map((s, i) => s + ' ' + l.scores[i]).join(' · ')}</small></article>`;
        })
        .join('') || '<p>Пока нет связей</p>'
    }</div></div>
    ${command('link', '＋ Связь', 'gold')}<h3>Компании · доступно ${(p.cash - firms.filter((f) => f.owner === p.id).reduce((s, f) => s + f.capital, 0)).toLocaleString('ru')} ₴</h3>
    ${firms
      .filter((f) => f.owner === p.id)
      .map((f) => command('firm:' + scenario.firms.indexOf(f), f.name + ' · ' + f.capital + ' ₴'))
      .join(' ')} ${command('firm', '＋ Компания')}`,
      (action) => {
        const [a, i] = action.split(':');
        if (a === 'go') {
          select(byId(+i));
          return network();
        }
        const isLink = a === 'link',
          items = isLink ? scenario.links : scenario.firms;
        const item = items[i] || connection(p.id, null, 'Друзья', '');
        if (isLink && people.length < 2) throw Error('Добавьте второго жителя');
        modal(
          isLink ? 'Как видит связь ' + byId(item.from).name : 'Бизнес · ' + p.name,
          isLink
            ? `
      <label>Другой участник<select id="other">${people
        .filter((x) => x.id !== item.from)
        .map(
          (x) =>
            `<option value="${x.id}" ${item.to === x.id ? 'selected' : ''}>${esc(x.name)} · №${x.id}</option>`,
        )
        .join('')}</select></label>
      <label>Кем приходится другой участник<input list="kin" id="kind" maxlength="45" value="${esc(item.kind)}"></label>
      <datalist id="kin"><option>Родитель</option><option>Пара</option><option>Брак</option><option>Соседи</option><option>Друзья</option><option>Соперники</option></datalist>
      <small>«Родитель» добавит выбранного человека в семью. «Пара» и «Брак» меняют статус обоих. Остальные названия свободные.</small>
      <label>Личное воспоминание<textarea id="story" rows="3" maxlength="1200">${esc(item.story)}</textarea></label>
      ${scores.map((s, j) => `<label class="scale">${s}<input type="range" value="${item.scores[j]}"><output>${item.scores[j]}</output></label>`).join('')}
      <p>Обратную связь можно настроить отдельно. Эти воспоминания получит только ${esc(byId(item.from).name)}.</p>`
            : `
      <label>Название<input id="brand" maxlength="64" value="${esc(item.name || '')}"></label><label>Сфера<select id="industry">${data.industries.map((x) => `<option value="${x.id}" ${item.kind === x.id ? 'selected' : ''}>${esc(x.title)} · от ${x.min} ₴</option>`).join('')}</select></label><label>Из личных средств, ₴<input id="capital" type="number" value="${item.capital ?? Math.floor(p.cash)}"></label>`,
          (act) => {
            if (act === 'cancel') return network();
            const row = isLink
              ? connection(
                  item.from,
                  +q('#other').value,
                  q('#kind').value.trim(),
                  q('#story').value,
                  [...panel.querySelectorAll('[type=range]')].map((el) => +el.value),
                )
              : {
                  owner: p.id,
                  kind: q('#industry').value,
                  name: q('#brand').value.trim(),
                  capital: +q('#capital').value,
                };
            if (act !== 'remove') {
              if (isLink && items.some((l, j) => j !== +i && l.from === row.from && l.to === row.to))
                throw Error('Такая связь уже есть');
              const test = liveScene(),
                collection = isLink ? test.links : test.firms;
              if (i !== undefined) collection.splice(collection.indexOf(item), 1);
              collection.push(row);
              const errors = audit(people, test);
              if (errors.length) throw Error(errors[0]);
            }
            checkpoint();
            if (act === 'remove') items.splice(i, 1);
            else if (i === undefined) items.push(row);
            else items[i] = row;
            render();
            save();
            network();
          },
        );
        panel.insertAdjacentHTML(
          'beforeend',
          command('save', 'Сохранить', 'gold') +
            ' ' +
            command('cancel', 'Назад') +
            ' ' +
            (i !== undefined ? command('remove', 'Удалить', 'danger') : ''),
        );
        panel
          .querySelectorAll('[type=range]')
          .forEach((el) => (el.oninput = () => (el.nextElementSibling.value = el.value)));
      },
    );
  }
  function plan(result) {
    const state = structuredClone(snapshot()),
      ids = new Map(),
      entries = [];
    let serial = next;
    const find = (id) => state.people.find((x) => x.id === id);
    const resolve = (id) => ids.get(id) ?? id;
    const edited = new Set();
    if (typeof result.reply !== 'string' || !['people','links','firms'].every(k => Array.isArray(result[k]))
        || result.people.length > 20 || result.links.length > 80 || result.firms.length > 20)
      throw Error('Режиссёр вернул слишком большой или неверный черновик.');
    if (Array.isArray(result.questions) && result.questions.length) {
      if (!result.questions.every(q => typeof q === 'string')) throw Error('Некорректное уточнение.');
      return { state, entries, questions: result.questions.slice(0, 8) };
    }
    for (const { id, changes } of result.people) {
      if (edited.has(id)) throw Error('Повтор персонажа в плане');
      edited.add(id);
      if (!Number.isInteger(id) || ids.has(id)) throw Error('Ошибка номера героя');
      let x = find(id);
      if (id < 0) {
        if (!changes?.name || !changes['portrait.biography'] || !changes['portrait.essence'])
          throw Error('Нужно полное описание нового героя. Для отдельного героя используйте «Новый герой».');
        x = blank();
        x.id = serial++;
        ids.set(id, x.id);
        state.people.push(x);
      }
      if (!x) throw Error('Неизвестный персонаж');
      for (const { k, old, v } of validate(x, changes) || []) {
        if (locked(x.id, k)) throw Error('Поле закреплено · ' + title(k));
        entries.push(
          `<article>${esc(changes.name || x.name)} · ${esc(title(k))}<p>${id < 0 ? '' : display(k, old) + ' → '}${display(k, v)}</p></article>`,
        );
        write(x, k, v);
      }
      x.body.appearance = x.portrait.appearance.attractiveness;
    }
    for (const l of result.links || []) {
      const from = resolve(l.from),
        to = resolve(l.to);
      if (!find(from) || !find(to)) throw Error('Участник связи не найден. Уточните имена.');
      if (state.scenario.links.some(x => x.from === from && x.to === to))
        throw Error('Связь уже задана. Измените её отдельно; режиссёр не заменит её автоматически.');
      state.scenario.links.push({ ...l, from, to });
      entries.push(
        `<article>${esc(find(from)?.name)} → ${esc(find(to)?.name)} · ${esc(l.kind)}<p>${esc(l.story)} · ${esc(l.scores.join(' / '))}</p></article>`,
      );
    }
    for (const f of result.firms || []) {
      const owner = resolve(f.owner);
      if (!find(owner)) throw Error('Не найден владелец компании');
      state.scenario.firms.push({ ...f, owner });
      entries.push(
        `<article>${esc(find(owner)?.name)} · ${esc(f.name)} · ${esc(f.kind)} · ${esc(f.capital)} ₴</article>`,
      );
    }
    state.scenario.links = state.scenario.links.filter((l) => find(l.from) && find(l.to));
    state.scenario.firms = state.scenario.firms.filter((f) => find(f.owner));
    const errors = audit(state.people, state.scenario);
    if (errors.length) throw Error(errors.join('\n'));
    return { state, entries, revision: localRevision(), generated: [...ids.values()] };
  }
  const localRevision = () => JSON.stringify({people, scenario, locks});
  function director(proposal) {
    const entries = proposal?.entries || [];
    modal(
      '✦ Режиссёр мира',
      `<p>Создавайте семьи, конфликты и компании. Модель получит часть состава и сведения о связях. Укажите имена существующих героев или опишите новых.</p>
    ${conversation
      .slice(-8)
      .map(
        (m) =>
          `<article><strong>${m.role === 'user' ? 'Вы' : 'Режиссёр'}</strong><p>${esc(m.text)}</p></article>`,
      )
      .join('')}
    ${(proposal?.questions || []).map(x => `<p>${esc(x)}</p>`).join('')}
    ${entries.length ? `<details open><summary>Предложенные изменения · ${entries.length}</summary>${entries.join('')}</details>${command('accept', 'Применить всё', 'gold')} ${command('decline', 'Отклонить')}` : ''}
    ${data.editor ? `<textarea maxlength="6000" rows="4" placeholder="Создай двух братьев в Берлине. Один владеет кафе, другой скрывает от него долги…"></textarea>${command('ask', 'Отправить', 'ai')}` : '<p>Для диалога подключите модель в настройках.</p>'}`,
      async (a, b) => {
        if (a === 'accept') {
          if (proposal.revision !== localRevision()) throw Error('Состав изменился. Запросите новый черновик.');
          b.disabled = true;
          try {
            await api('preview', { people: proposal.state.people, scenario: proposal.state.scenario, revision, generated: proposal.generated });
          } finally { b.disabled = false; }
          if (!panel.open || !b.isConnected || proposal.revision !== localRevision()) return;
          checkpoint();
          restore(proposal.state);
          conversation.push({ role: 'user', text: 'Правки приняты' });
          return done();
        }
        if (a === 'decline') {
          conversation.push({ role: 'user', text: 'Правки отклонены' });
          save();
          return director();
        }
        const message = q('textarea').value.trim();
        if (!message) return;
        b.disabled = true;
        b.textContent = 'Продумываю сюжет…';
        q('textarea').disabled = true;
        const scene = {
          director: true,
          locks: Object.fromEntries(Object.entries(locks).filter(([id]) => Number(id) === p.id)),
          industries: data.industries,
          links: liveScene().links.slice(0, 48),
          firms: liveScene().firms.slice(0, 20),
          count: people.length,
          cast: [...new Set([p, ...people.filter(x => message.toLowerCase().includes(x.name.toLowerCase())), ...people])].slice(0, 40).map(({ id, name, age, city, profession, cash, portrait }) => ({
            id,
            name,
            age,
            city,
            profession,
            cash,
            headline: portrait.headline,
          })),
        };
        try {
          const mark = localRevision();
          const result = await api('chat', { person: p, history: boundedHistory(conversation, 6), message, scene });
          if (!panel.open || !b.isConnected) return;
          if (mark !== localRevision()) throw Error('Состав изменился во время запроса.');
          const proposed = plan(result);
          if (proposed.entries.length)
            await api('preview', { people: proposed.state.people, scenario: proposed.state.scenario, revision, generated: proposed.generated });
          if (!panel.open || !b.isConnected || mark !== localRevision()) return;
          conversation.push({ role: 'user', text: message }, { role: 'assistant', text: result.reply });
          save();
          director(proposed);
        } finally {
          b.disabled = false;
          b.textContent = 'Отправить';
          if (b.isConnected) q('textarea').disabled = false;
        }
      },
    );
  }
  const status = $('.st-bar [role=status]');
  status.textContent = saved ? 'Черновик восстановлен' : 'Готово к редактированию';
  let editSequence = 0, persistedSequence = 0, launching = false;
  window.addEventListener('beforeunload', e=>{
    if (!root.isConnected || editSequence === persistedSequence && !$('.st-fields :invalid')) return;
    e.preventDefault();
    e.returnValue = true;
  });
  document.addEventListener('keydown', e=>{
    if (!root.isConnected || panel.open || root.inert || document.getElementById('st-decision')) return;
    const key = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (key==='k' || e.code==='KeyK')) {
      e.preventDefault();
      $('#st-query').focus({preventScroll:true});
      $('#st-query').select();
    }
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (key==='z' || e.code==='KeyZ') &&
        !e.target.closest?.('input,select,textarea,[contenteditable]')) {
      if (!undo.length) return;
      e.preventDefault();
      $('[data-do=undo]').click();
    }
  });
  function save() {
    clearTimeout(timer);
    editSequence++;
    status.dataset.tone = 'busy';
    status.textContent = 'Сохраняем черновик…';
    timer = setTimeout(flush, 200);
  }
  function flush() {
    timer = null;
    const sequence = editSequence;
    const value = structuredClone({
      scenario, locks, versions, conversation, people, photos, chats, choices, description,
      messagesInProgress: [...messagesInProgress], fieldScopes: [...fieldScopes],
      selected: p?.id, tab, stamp: crypto.randomUUID(),
    });
    writing = writing.catch(() => {}).then(async () => {
      try {
        await draft(key, 'put', value, stamp);
        stamp = value.stamp;
        persistedSequence = sequence;
        if (editSequence === sequence && !launching) {
          status.dataset.tone = 'saved';
          status.textContent = 'Черновик сохранён на устройстве';
          status.title = 'На этом устройстве. Можно вернуться к списку миров.';
          playMotion('saved',status,[{opacity:.65},{opacity:1}],135);
        }
        return true;
      } catch (error) {
        status.dataset.tone = 'bad';
        status.textContent = error?.message || 'Черновик не сохранён';
        status.title = status.textContent;
        return false;
      }
    });
    return writing;
  }
  window.addEventListener('pagehide', () => {
    if (timer && !root.inert) { clearTimeout(timer); flush(); }
  });
  root.addEventListener('click', async (e) => {
    const link = e.target.closest('a');
    if (link) {
      e.preventDefault();
      const invalid = $('.st-fields :invalid');
      if (invalid) { invalid.reportValidity(); return; }
      clearTimeout(timer);
      if (await flush()) location.href = link.href;
      else status.focus({preventScroll:true});
    }
  });
  const picture = (x, n) =>
    photos[x.id]
      ? `<img class="avatar" style="--s:${n}px" alt="" src="${esc(photos[x.id])}">`
      : avatar(x.name, n);
  const selected = new Set();
  let cityFilter = '', selecting = false, focusPick = p?.id, roster = [];
  const listBox = $('.st-list');
  const quickStyle = query.get('motion') === 'sheet' ? 'sheet' : 'trace';
  const animations = new Map();
  let trace;
  function playMotion(id, element, frames, ms, done) {
    animations.get(id)?.cancel();
    if (!canMove() || !element?.isConnected) { done?.(); return; }
    const animation = element.animate(frames,{duration:ms,easing:'cubic-bezier(.18,.78,.24,1)'});
    animation.id = id;
    animations.set(id, animation);
    animation.finished.then(()=>{
      if (animations.get(id)!==animation) return;
      animations.delete(id);
      done?.();
    },()=>{});
    return animation;
  }
  document.addEventListener('aiw:foyer-motion',()=>{
    if (!root.isConnected || canMove()) return;
    for (const animation of animations.values()) animation.cancel();
    animations.clear();
    trace?.remove(); trace = null;
    switchChat(chatOpen);
  });
  function leadToDossier(from) {
    trace?.remove();
    trace = null;
    if (!canMove()) return;
    const title = $('.st-identity h1');
    if (quickStyle==='sheet') {
      playMotion('dossier', $('.st-head'), [{opacity:.79,transform:'translateY(5px)'},{opacity:1,transform:'none'}], 205);
      playMotion('fields', $('.st-fields'), [{opacity:.82},{opacity:1}], 205);
      return;
    }
    playMotion('dossier', title,[
      {opacity:.65,transform:'translateX(-9px)'}, {opacity:1,transform:'none'},
    ],235);
    const face = $('.st-head [data-do=photo]');
    cue('portrait', face, [
      {boxShadow:'0 0 0 0 #aef4d800'}, {offset:.52,boxShadow:'0 0 0 4px #aef4d863'},
      {boxShadow:'0 0 0 10px #aef4d800'},
    ],360);
    const target = face.getBoundingClientRect();
    if (!from?.width || !target.width || target.left < from.right || innerWidth<800) return;
    const x1=from.right-1, y1=Math.max(74,Math.min(innerHeight-16,from.top+from.height/2)), x2=target.left-5, y2=target.top+target.height/2;
    const middle=(x1+x2)/2;
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('class','st-trace');
    svg.setAttribute('aria-hidden','true');
    svg.setAttribute('viewBox',`0 0 ${innerWidth} ${innerHeight}`);
    const path = document.createElementNS(svg.namespaceURI,'path');
    path.setAttribute('d',`M${x1} ${y1} C${middle} ${y1}, ${middle} ${y2}, ${x2} ${y2}`);
    path.setAttribute('pathLength','1');
    const glint = path.cloneNode(false);
    glint.setAttribute('class','st-glint');
    svg.append(path, glint);
    root.append(svg);
    trace=svg;
    cue('glint', glint, [
      {strokeDashoffset:'.09',opacity:0}, {opacity:1,offset:.26},
      {strokeDashoffset:'-1',opacity:0},
    ],340,{easing:'cubic-bezier(.32,0,.17,1)'});
    playMotion('trace',path,[
      {strokeDashoffset:'1',opacity:.12}, {strokeDashoffset:'0',opacity:.6,offset:.62},
      {strokeDashoffset:'0',opacity:0},
    ],360,()=>{svg.remove();if(trace===svg)trace=null;});
  }


  let chatOpen = false;
  const switchChat = (open, takeFocus = false) => {
    const previous = chatOpen;
    if (previous && !open) cancelVoice();
    chatOpen=open;
    const room=$('.st-chat'),button=$('[data-do=chat]');
    button?.setAttribute('aria-expanded',String(open));
    room.inert=!open;
    const closeNow=()=>{ if (!chatOpen) {root.classList.remove('talk');room.hidden=true;} };
    if (open) {
      room.hidden=false;
      root.classList.add('talk');
      if (takeFocus) ($('form textarea') || $('.st-chat [data-do=close]'))?.focus({preventScroll:true});
      if (takeFocus && !previous) {
        if (quickStyle==='sheet') playMotion('coauthor',room,[{opacity:.65,transform:'translateX(13px)'},{opacity:1,transform:'none'}],190);
        else playMotion('coauthor',room,[{opacity:.91,clipPath:'inset(0 0 0 12px round 8px)'},{opacity:1,clipPath:'inset(0)'}],180);
      } else if (!takeFocus) animations.get('coauthor')?.cancel();
    } else {
      animations.get('coauthor')?.cancel();
      closeNow();
      if (takeFocus) {
        button?.focus({preventScroll:true});
        if (previous) echo(button,'mint');
      }
    }
  };
  // At laptop widths chat floats above the editor. Keyboard navigation may
  // return to an underlying control; reveal it without moving focus or
  // discarding a pending message. The docked desktop pane stays open.
  function revealEditorFocus() {
    const focused = document.activeElement;
    if (!chatOpen || !root.isConnected || !focused?.closest('.st-main,.st-sidebar,.st-bar')) return;
    const room = $('.st-chat');
    if (room.hidden || getComputedStyle(room).position !== 'absolute') return;
    const overlay = room.getBoundingClientRect();
    const field = focused.getBoundingClientRect();
    if (field.right > overlay.left && field.left < overlay.right &&
        field.bottom > overlay.top && field.top < overlay.bottom) switchChat(false);
  }
  root.addEventListener('focusin', revealEditorFocus);
  window.addEventListener('resize', revealEditorFocus);
  function rosterFocus(id, scroll = true) {
    const el = listBox.querySelector(`[data-pick="${id}"]`);
    if (!el) return false;
    for (const b of listBox.querySelectorAll('[data-pick]')) b.tabIndex = b === el ? 0 : -1;
    focusPick = id;
    el.focus({ preventScroll:true });
    if (scroll) el.scrollIntoView({ block:'nearest' });
    return true;
  }
  function resetRoster() {
    search = cityFilter = '';
    $('#st-query').value = '';
    listPage = 0;
    focusPick = p?.id;
  }
  function refreshSelection() {
    const count = selected.size;
    $('.st-selection').hidden = !selecting;
    $('[data-do=bulk-show]').setAttribute('aria-pressed', String(selecting));
    $('[data-do=bulk-show]').textContent = selecting ? 'Готово' : 'Выбрать';
    $('[data-do=bulk-edit]').disabled = count === 0;
    $('[data-do=bulk-clear]').disabled = count === 0;
    $('#st-chosen').textContent = 'Выбрано: ' + count;
  }
  function list() {
    $('sup').textContent = people.length.toLocaleString('ru');
    $('[data-do=undo]').disabled = !undo.length;
    const counts = new Map();
    for (const person of people) counts.set(person.city, (counts.get(person.city) || 0) + 1);
    for (const id of selected) if (!people.some(x => x.id === id)) selected.delete(id);
    if (cityFilter && !counts.has(cityFilter)) cityFilter = '';
    const filter = $('#st-city');
    const cityOptions = `<option value="">Все города · ${counts.size}</option>` + [...counts.keys()]
      .sort((a,b)=>cityName(a).localeCompare(cityName(b),'ru'))
      .map(c=>`<option value="${esc(c)}">${esc(cityName(c))} · ${counts.get(c)}</option>`)
      .join('');
    if (filter.dataset.cityOptions !== cityOptions) {
      filter.innerHTML = cityOptions;
      filter.dataset.cityOptions = cityOptions;
    }
    if (filter.value !== cityFilter) filter.value = cityFilter;
    const byNumber = /^(?:№\s*)?(\d+)$/.exec(search);
    const query = norm(search);
    roster = people.filter(x => (!cityFilter || x.city === cityFilter) &&
      (!query || (byNumber ? x.id === Number(byNumber[1]) : norm(
        [x.name, jobLabel(x), cityName(x.city), options.district[x.district], x.id].join(' ')
      ).includes(query))));
    const pages = Math.max(1, Math.ceil(roster.length / pageSize));
    listPage = Math.max(0, Math.min(pages-1, listPage));
    const visible = roster.slice(listPage * pageSize, (listPage+1) * pageSize);
    const focused = document.activeElement?.dataset?.pick;
    let tabbed = visible.find(x => x.id === focusPick)?.id || visible.find(x => x === p)?.id || visible[0]?.id;
    const beforeY = listBox.scrollTop;
    $('#st-query').disabled = filter.disabled = $('[data-do=bulk-show]').disabled = !people.length;
    if (!people.length && selecting) selecting = false;
    listBox.innerHTML = visible.map(x => {
      const proposal = pending.has(x.id) ? 'Соавтор пишет' : chats[x.id]?.at(-1)?.proposal ? 'Есть предложение' : '';
      return `<article class="st-person${x===p?' is-current':''}">
        <button data-pick="${x.id}" tabindex="${x.id===tabbed?0:-1}" aria-pressed="${x===p}" title="Досье № ${x.id}">${picture(x,36)}
          <span><b>${esc(x.name) || 'Без имени'}</b><small>${esc(cityName(x.city))} · ${esc(jobLabel(x))}</small></span>
          ${proposal ? `<i class="signal" title="${proposal}" aria-label="${proposal}">✦</i>` : ''}</button>
        ${selecting?`<label class="st-cbx"><input type="checkbox" data-bulk="${x.id}" aria-label="Выбрать: ${esc(x.name)}, № ${x.id}" ${selected.has(x.id)?'checked':''}></label>`:''}
        </article>`;
    }).join('') || (!people.length ? '' : `<div class="st-no-results"><b>Никого не нашли</b><p>Попробуйте часть имени или отключите фильтр.</p>${btn('search-reset','Очистить поиск')}</div>`);
    listBox.scrollTop = beforeY;
    const shown = visible.length ? (listPage * pageSize + 1)+'–'+(listPage * pageSize + visible.length)+' из '+roster.length : '0 из '+people.length;
    $('.st-pager span').textContent = shown;
    $('[data-do=page-prev]').disabled = listPage === 0;
    $('[data-do=page-next]').disabled = listPage + 1 >= pages;
    $('[data-do=search-reset-top]').hidden = !search && !cityFilter;
    $('.st-out-of-filter').hidden = !p || roster.includes(p);
    refreshSelection();
    if (focused && visible.some(x=>x.id===Number(focused))) rosterFocus(Number(focused), false);
  }
  $('#st-query').oninput = e => {
    search = e.target.value.trim();
    listPage = 0;
    list();
    listBox.scrollTop = 0;
  };
  $('#st-query').onkeydown = e => {
    if (e.key !== 'ArrowDown' || !listBox.querySelector('[data-pick]')) return;
    e.preventDefault();
    rosterFocus(Number(listBox.querySelector('[data-pick]').dataset.pick));
  };
  function arriveAtRoster() {
    if (!canMove()) return;
    // Keyboard paging can land at either end of a scrolled page. offsetTop
    // belongs to the surrounding layout, not this scrollport.
    const box = listBox.getBoundingClientRect();
    const visible = [...listBox.querySelectorAll('.st-person')].filter(row => {
      const r = row.getBoundingClientRect();
      return r.bottom > box.top && r.top < box.bottom;
    });
    const here = visible.findIndex(row => row.contains(document.activeElement));
    if (here > 0) {
      const anchor = visible[here].offsetTop;
      visible.sort((a,b) => Math.abs(a.offsetTop-anchor) - Math.abs(b.offsetTop-anchor));
    }
    reveal('roster', visible.slice(0,5));
  }
  $('#st-city').onchange = e => {
    cityFilter = e.target.value;
    listPage = 0;
    list();
    listBox.scrollTop = 0;
    arriveAtRoster();
  };
  listBox.addEventListener('change', e=>{
    const id = Number(e.target.dataset.bulk);
    if (!id) return;
    e.target.checked ? selected.add(id) : selected.delete(id);
    refreshSelection();
    cue('count', $('#st-chosen'), [{opacity:.52}, {opacity:1}], 155);
  });
  listBox.addEventListener('keydown', e=>{
    if (!e.target.dataset.pick || !['ArrowUp','ArrowDown','Home','End','PageDown','PageUp'].includes(e.key)) return;
    e.preventDefault();
    const i = roster.findIndex(x=>x.id===Number(e.target.dataset.pick));
    const jump = {ArrowUp:i-1,ArrowDown:i+1,Home:0,End:roster.length-1,PageDown:i+pageSize,PageUp:i-pageSize};
    const newIndex = Math.max(0,Math.min(roster.length-1,jump[e.key]));
    focusPick = roster[newIndex]?.id;
    const nextPage = Math.floor(newIndex / pageSize);
    const moved = listPage !== nextPage;
    if (moved) { listPage = nextPage; list(); }
    rosterFocus(focusPick);
    if (moved) arriveAtRoster();
  });
  function editSelection() {
    if (!selected.size) return;
    if ($('.st-fields :invalid')) return $('.st-fields :invalid').reportValidity();
    const ids = [...selected], targets = people.filter(x=>selected.has(x.id));
    if (ids.some(id => pending.has(id))) return inform('Соавтор работает над одним из выбранных досье. Дождитесь ответа или снимите его отметку.');
    const n = targets.length;
    const pick = (id, label, values) => `<label for="${id}">${label}<select id="${id}"><option value="">Не менять</option>${Object.entries(values)
      .map(([value,text])=>`<option value="${esc(value)}">${esc(text)}</option>`).join('')}</select></label>`;
    modal('Изменить выбранные досье', `<p><b>${n}</b> · ${targets.slice(0,4).map(x=>esc(x.name)).join(', ')}${n>4?' и ещё '+(n-4):''}</p>
      <div class="st-bulk-fields">
      ${pick('st-bulk-city','Город',options.city)}
      <label for="st-bulk-district">Район<select id="st-bulk-district" disabled><option value="">Сначала выберите город</option></select></label>
      ${pick('st-bulk-lifestyle','Уровень расходов',options.lifestyle)}</div>
      <p class="st-bulk-note">Правка действует только на выбранные карточки в черновике. Связи, деньги и гражданство останутся прежними. Можно отменить всю правку одной командой.</p>
      <div class="st-bulk-actions">${command('exit','Отмена')} ${command('apply-selection','Применить к '+n,'gold')}</div>`, (action)=>{
        if (action !== 'apply-selection') return;
        if (ids.some(id => !byId(id) || pending.has(id))) throw Error('Состав изменился. Откройте правку снова.');
        const city = q('#st-bulk-city').value, district = q('#st-bulk-district').value;
        const lifestyle = q('#st-bulk-lifestyle').value;
        if (!city && !lifestyle) return;
        if (city && !data.cities[city]?.includes(district)) throw Error('Проверьте район выбранного города.');
        if (targets.every(x=>(!city || x.city===city && x.district===district) && (!lifestyle || x.lifestyle===lifestyle))) {
          return panel.close();
        }
        checkpoint();
        for (const x of targets) {
          if (city) { x.city=city; x.district=district; }
          if (lifestyle) x.lifestyle=lifestyle;
        }
        done();
        $('[data-do=bulk-edit]').focus({preventScroll:true});
      });
    const submit = q('[data-tool=apply-selection]');
    const update = () => { submit.disabled = !q('#st-bulk-city').value && !q('#st-bulk-lifestyle').value; };
    q('#st-bulk-city').onchange = e=>{
      const districts = data.cities[e.target.value];
      const el = q('#st-bulk-district');
      el.disabled = !districts;
      el.innerHTML = districts ? districts.map(value=>`<option value="${esc(value)}">${esc(options.district[value])}</option>`).join('')
        : '<option value="">Сначала выберите город</option>';
      update();
    };
    q('#st-bulk-lifestyle').onchange = update;
    update();
    panel.querySelector('.st-bulk-actions [data-tool=exit]').focus();
  }

  function remember() {
    undo.push({ person: structuredClone(p), photo: photos[p.id], index: people.indexOf(p) });
    if (undo.length > 50) undo.shift();
    $('[data-do=undo]').disabled = false;
  }
  function field(k) {
    const v = read(p, k),
      attr = `aria-label="${esc(title(k))}" data-k="${esc(k)}"`,
      array = Array.isArray(v);
    let input,
      wide = false;
    if (k === 'profession') {
      input = `<input ${attr} list="studio-professions" maxlength="120" value="${esc(v ? jobLabel(p) : '')}" placeholder="Впишите любую профессию"><datalist id="studio-professions">${Object.keys(jobs).map(id => `<option value="${esc(profName(id))}"></option>`).join('')}</datalist><small>Можно оставить пустым или придумать своё название.</small>`;
    } else if (k === 'occupation') {
      const choices = (which, labels, text) => `<select data-work="${which}" aria-label="${text}">${Object.entries(labels).map(([id, name]) => `<option value="${esc(id)}" ${id === v[which] ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select>`;
      input = choices('field', workLabels, 'Рабочий навык') + choices('schedule', schedules, 'График работы')
        + '<small>Выбранный навык развивается в работе. Для заказов нет оклада: деньги приходят за принятый результат.</small>';
    } else if (options[k])
      input = `<select ${attr}>${Object.entries(options[k])
        .filter(([id]) => k !== 'district' || data.cities[p.city].includes(id))
        .map(
          ([id, name]) =>
            `<option value="${esc(id)}" ${id === (v ?? '') ? 'selected' : ''}>${esc(name)}</option>`,
        )
        .join('')}</select>`;
    else if (typeof v === 'boolean') input = `<input type="checkbox" ${attr} ${v ? 'checked' : ''}>`;
    else if (typeof v === 'number') {
      const max = limits(k);
      input = `<div class="st-row">${max <= 100 ? `<input type="range" min="0" max="${max}" step="${max === 1 ? 0.01 : 1}" ${attr} value="${v}">` : ''}<input type="number" required min="0" max="${max}" step="${k === 'age' ? 1 : 'any'}" ${attr} value="${+v.toFixed(3)}"></div>`;
    } else if (k === 'name') input = `<input required maxlength="120" ${attr} value="${esc(v)}">`;
    else {
      wide = ['biography', 'headline', 'essence', 'summary', 'childhood', 'career'].includes(
        k.split('.').at(-1),
      );
      input = `<textarea ${attr} rows="${k === 'portrait.biography' ? 6 : 3}">${esc(array ? v.join('\n') : v)}</textarea>`;
    }
    return `<label class="${wide ? 'wide' : ''}"> <span class="st-caption">${esc(title(k))}${array ? ' · по строке на пункт' : ''}${canChat ? `<button type="button" data-lock="${esc(k)}" title="Защитить от правок ИИ" aria-pressed="${!!locked(p.id, k)}">${locked(p.id, k) ? '◆' : '◇'}</button><button type="button" data-do="ask" data-path="${esc(k)}" data-field="${esc(title(k))}" title="Обсудить с ИИ" aria-label="Обсудить с ИИ поле ${esc(title(k))}">✦</button>` : ''}${k.startsWith('languages.') ? `<button type="button" data-do="removeLanguage" data-lang="${esc(k.slice(10))}" title="Убрать язык">×</button>` : ''}</span>${input}${typeof v==='number'||k==='name'?'<small class="st-invalid-message" aria-live="polite" hidden></small>':''}</label>`;
  }
  function render() {
    cancelVoice();
    if (shown !== p) { generation++; shown = p; }
    $('[data-do=start]').disabled = !p;
    if (!p) {
      list();
      root.classList.remove('detail', 'talk');
      $('.st-main').innerHTML = `<div class="st-empty-cast"><span>ПЕРВЫЙ ДЕНЬ</span><h1>Состав пока пуст</h1><p>Добавьте первого жителя. После этого сможете заполнить досье и подтвердить состав.</p><div>${btn('add','＋ Вручную','gold')}${btn('random','Случайный по правилам')}${undo.length?btn('undo','↶ Вернуть последнего'):''}</div></div>`;
      $('.st-chat').innerHTML = '';
      $('.st-chat').hidden = true;
      return;
    }
    list();
    const groups = sections(p);
    const art = { new_york: 'newyork', san_francisco: 'sanfrancisco' }[p.city] || p.city;
    const image = [
      'kyiv',
      'berlin',
      'warsaw',
      'london',
      'lisbon',
      'newyork',
      'tokyo',
      'sanfrancisco',
    ].includes(art)
      ? 'city-' + art
      : 'title';
    const sky = image === 'title' ? 'url("art/title.jpg")' : 'url("/plates/' + image + '.jpg")';
    const prior = root.style.getPropertyValue('--sky');
    const previous = prior && prior !== sky && canMove() && $('.st-head')
      ? getComputedStyle($('.st-head')).backgroundImage : '';
    root.style.setProperty('--sky', sky);
    const opened = chatOpen;
    const tabs = Object.keys(groups);
    const index = Math.max(0, tabs.indexOf(tab));
    const formFields = groups[tab] || groups.Профиль;
    const mainFields = tab === 'Профиль' ? formFields.filter(k=>!k.startsWith('portrait.') && k!=='real') : formFields;
    const noteFields = tab === 'Профиль' ? formFields.filter(k=>k.startsWith('portrait.')||k==='real') : [];
    const mini = `<button type="button" data-do="chat" class="st-ai" aria-controls="st-coauthor" aria-expanded="${opened}"><span aria-hidden="true">✦</span> Соавтор${last()?.proposal ? ' · Правка' : ''}</button>`;
    $('.st-main').innerHTML = `<div class="st-head">
      <div class="st-row st-person-main">${btn('back','‹ Список','mobile')}
        <button type="button" data-do="photo" title="Загрузить фото" aria-label="Загрузить фото">${picture(p,72)}<small aria-hidden="true">＋</small></button>
        <input type="file" accept="image/jpeg,image/png,image/webp" hidden>
        <div class="st-identity"><strong>ДОСЬЕ / № ${String(p.id).padStart(3,'0')}</strong><h1></h1><small></small></div>
      </div>
      <div class="st-row tools"><div>${btn('card','Читать досье')}${admit?'':btn('network','Связи и бизнес')}</div>
      <div>${mini}${admit?'':btn('director','Режиссёр','st-director')}
        <details class="st-more"><summary aria-label="Ещё действия с жителем">Ещё</summary><div>
          ${data.sandbase_ready ? btn('writer','✦ Тексты') : ''}${btn('copy','Дублировать')}${photos[p.id]?btn('clear','Убрать фото'):''}${btn('delete','Удалить из состава','danger')}
        </div></details>
      </div></div>
    </div>
    <div class="st-tabs" aria-label="Разделы досье" role="tablist">${tabs.map((t,i)=>`<button type="button" id="st-tab-${i}" role="tab" aria-selected="${t===tab}" aria-controls="st-fields" data-do="${t}" tabindex="${t===tab?0:-1}" class="${t===tab?'active':''}">${t}</button>`).join('')}</div>
    <div class="st-fields${noteFields.length ? ' st-profile' : ''}" id="st-fields" role="tabpanel" aria-labelledby="st-tab-${index}">
      ${noteFields.length ? '<section class="st-facts">' : ''}
      <div class="st-field-intro"><span>${String(index+1).padStart(2,'0')} / ${String(tabs.length).padStart(2,'0')}</span><h2>${tab==='Профиль'?'Основные данные':esc(tab)}</h2>
      ${tab==='Профиль'?'<small>Имя, работа и место, где начнётся история.</small>':''}</div>
      ${mainFields.map(field).join('')}
      ${noteFields.length ? `
        <button type="button" class="st-compass" data-do="Цели и тайны">
          <span>Мечта</span><b>${esc(p.portrait.goals.long_term[0]) || 'Добавить цель'}</b>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
            <path d="M4 12h16M14 6l6 6-6 6"/>
          </svg>
        </button></section><section class="st-notes">
        <div class="st-field-intro"><h2>История героя</h2><small>Биография и внутренний голос.</small></div>
        ${noteFields.map(field).join('')}</section>`:''}
      ${tab==='Языки'?`<label>Добавить язык<select id="lang"><option value="">Выберите язык</option>${LANGS.filter(([c])=>!(c in p.languages)).map(([c,n])=>`<option value="${c}">${n}</option>`).join('')}</select></label>`:''}
    </div>`;
    identity();
    if (previous) dissolve($('.st-head'),previous,'st-last-sky');
    if (!$('.active')) {
      tab = 'Профиль';
      return render();
    }
    $('.active').scrollIntoView({ block: 'nearest', inline: 'nearest' });
    chat();
    switchChat(opened);
  }
  function glimpse() {
    const bars = Object.entries(p.traits)
      .map(
        ([k, v]) =>
          `<div>${title(k)} <b>${Math.round(v * 100)}</b><meter min="0" max="1" value="${v}"></meter></div>`,
      )
      .join('');
    return `<button data-do="Характер" class="st-glance"><strong>ХАРАКТЕР</strong>${bars}</button>
 <button data-do="Цели и тайны" class="st-glance"><strong>МЕЧТА</strong><p>${esc(p.portrait.goals.long_term[0]) || 'Добавить цель　＋'}</p></button>`;
  }
  function identity() {
    const heading = $('.st-identity h1');
    heading.tabIndex = -1;
    heading.textContent = p.name || 'Без имени';
    heading.title = heading.textContent;
    $('.st-identity small').textContent = [
      jobLabel(p),
      [cityName(p.city), options.district[p.district]].filter(Boolean).join(' / '),
    ].filter(Boolean).join('　·　');
  }
  let editing;
  root.onfocusout = () => (editing = null);
  root.addEventListener('change', e => {
    const el = e.target;
    if (el.dataset.k === 'profession' && p) {
      const text = el.value.trim();
      const job = Object.keys(jobs).find(id => profName(id).toLowerCase() === text.toLowerCase());
      const v = job || text || null;
      if (!catalogue(v) && !validTitle(v)) {
        el.value = p.profession ? jobLabel(p) : '';
        inform('Название профессии должно содержать от 2 до 120 знаков, без управляющих символов.');
        return;
      }
      remember();
      p.profession = v;
      if (catalogue(v)) delete p.occupation;
      else p.occupation ||= { field: 'service', schedule: 'full_time' };
      if (!v) p.wage = 0;
      render(); save();
    }
    if (el.dataset.work && p?.occupation) {
      remember();
      p.occupation[el.dataset.work] = el.value;
      if (p.occupation.schedule === 'freelance') p.wage = 0;
      save();
    }
  });
  root.oninput = (e) => {
    const el = e.target,
      k = el.dataset.k;
    if (el.matches('form textarea')) { messagesInProgress.set(p.id, el.value); save(); }
    if (!k || k === 'profession') return;
    const label = el.closest('label');
    const hint = label?.querySelector('.st-invalid-message');
    if (hint && el.type!=='range') {
      const invalid = !el.validity.valid;
      if (invalid) {
        el.setAttribute('aria-invalid','true');
        hint.hidden=false;
        hint.textContent = k==='name' ? 'Введите имя.' : el.validity.stepMismatch ? 'Введите целое число.'
          : el.min!=='' && el.max!=='' ? 'Допустимо: от '+el.min+' до '+el.max+'.' : 'Проверьте значение.';
      } else {
        el.removeAttribute('aria-invalid');
        hint.textContent='';
        hint.hidden=true;
      }
    }
    if (!el.validity.valid) return;
    if (editing !== el) {
      remember();
      editing = el;
    }
    const v =
      el.type === 'checkbox'
        ? el.checked
        : el.type === 'number' || el.type === 'range'
          ? +el.value
          : Array.isArray(read(p, k))
            ? el.value
                .split('\n')
                .map((t) => t.trim())
                .filter(Boolean)
            : el.value || (k === 'profession' ? null : '');
    write(p, k, v);
    if (k === 'city') {
      p.district = data.cities[v][0];
      render();
      save();
      return;
    }
    if (k === 'portrait.appearance.attractiveness') p.body.appearance = v;
    if (typeof v === 'number')
      el.parentElement.querySelectorAll('input').forEach((i) => {
        if (i !== el) i.value = v;
      });
    if (['name', 'district', 'profession', 'age'].includes(k)) {
      identity();
      list();
    }
    save();
    if (k === 'name') $('[data-do=photo] .avatar').outerHTML = picture(p, 76);
    if (!canChat && (k.startsWith('traits.') || k.endsWith('long_term')) && $('.st-summary'))
      $('.st-summary').innerHTML = glimpse();
    $('.st-chat>small').textContent = p.name + ' · ' + editorName();
  };
  root.onchange = async (e) => {
    const el = e.target;
    if (el.id === 'lang' && el.value) {
      remember();
      p.languages[el.value] = 0.5;
      render();
      save();
    }
    if (el.type !== 'file' || !el.files[0]) return;
    const target = p;
    try {
      const img = await createImageBitmap(el.files[0]),
        n = Math.min(img.width, img.height),
        c = document.createElement('canvas');
      c.width = c.height = 256;
      c.getContext('2d').drawImage(img, (img.width - n) / 2, (img.height - n) / 2, n, n, 0, 0, 256, 256);
      img.close();
      if (target !== p || root.inert) return;
      remember();
      photos[p.id] = c.toDataURL('image/jpeg', 0.88);
      render();
      save();
    } catch {
      inform('Выберите изображение JPEG, PNG или WebP');
    }
  };

  const boundedHistory = (items, n) => items.slice(-n).map(m => ({
    role: m.role, text: String(m.text || '').slice(0, 1200), result: m.result,
  }));
  const history = () => (chats[p.id] ??= []);
  const last = () => history().at(-1);
  const display = (k, v) =>
    esc(
      (k === 'occupation' && v ? (workLabels[v.field] || v.field) + ' · ' + schedules[v.schedule] :
        k === 'profession' ? (catalogue(v) ? profName(v) : v) : options[k]?.[v ?? '']) ??
        (Array.isArray(v) ? v.join(' · ') : typeof v === 'boolean' ? (v ? 'Да' : 'Нет') : v),
    ) || '—';
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  function chat() {
    cancelVoice();
    const scope = fieldScopes.get(p.id);
    const local = ['name','age','cash','wage','portrait.appearance.height_cm'].includes(scope);
    const wait = pending.has(p.id),
      proposal = last()?.proposal;
    const room = $('.st-chat');
    const existing = messagesInProgress.get(p.id) || '';
    room.dataset.for = p.id;
    room.innerHTML = `<div class="st-row"><h2>✦　Соавтор</h2>${btn('close', 'Закрыть', 'st-chat-close')}</div>
 <small class="st-chat-person">${esc(p.name)} · ${esc(editorName())}</small>
 ${canChat ? modelPicker('edit') : ''}
 ${canChat && scope ? `<label class="studio-fill"><input type="checkbox" data-verified-edit ${local ? 'data-local-only' : ''} ${wait ? 'disabled' : ''}> ${local ? 'Значение из текста, без вызова модели' : 'Модели только запрос, имя, это поле и закрепления'} · эксперимент</label>` : ''}
 <div class="st-log" aria-live="polite">${!canChat ? `<p class="st-chat-note">Чат пока недоступен. Все поля досье можно изменить вручную.</p><details><summary>Как включить чат с ИИ?</summary><p>Включите модели и сохраните ключ в настройках. Затем снова откройте этот мир. Черновик останется в этом браузере.</p><a href="/menu/#settings">Настройки моделей →</a><p></p></details><div class="st-summary">${glimpse()}</div>` : !history().length ? `<p>Можно обсудить идею или сразу попросить правку. Перед отправкой учтите, что модель получит досье без фото, связи героя и последние сообщения.</p>${btn('idea', 'Какие противоречия есть в характере?')}${btn('story', 'Добавь поворотный момент из детства')}${btn('full', 'Заполни пустые поля досье')}` : ''}
 ${history()
   .map(
     (m) =>
       `<div class="st-msg ${m.role}">${esc(m.text)}${m.usage ? `<small>${esc(m.usage)}</small>` : ''}${m.result ? `<small>${esc(m.result)}</small>` : ''}</div>`,
   )
   .join('')}
 ${wait ? '<p>Соавтор пишет…</p>' : ''}
 ${scope ? `<p>Только поле «${esc(title(scope))}». ${scope === 'city' ? 'Для переезда нужны и город, и район. ' : ''}${btn('scope-clear', 'Разрешить другие поля')}</p>` : ''}
 ${proposal ? `<div class="st-diff">${proposal.map(({ k, old, v }) => `<b>${esc(title(k))}</b><del>${display(k, old)}</del><div>${display(k, v)}</div>`).join('')}${btn('apply', 'Применить', 'gold')} ${btn('reject', 'Отклонить')}</div>` : ''}</div>
 ${canChat ? `<div class="studio-voice"></div><form><textarea aria-label="Сообщение соавтору" placeholder="Что обсудим или изменим?" rows="3" maxlength="6000">${esc(existing)}</textarea><button class="ai" ${wait ? 'disabled' : ''}>Отправить　 ↑</button></form>` : ''}`;
    if (canChat) {
      const picker = room.querySelector('[data-model]');
      picker.disabled = wait;
      picker.onchange = () => {
        choices.edit = picker.value;
        room.querySelector('small').textContent = p.name + ' · ' + editorName();
        save();
      };
      if (!wait) mountVoice(room.querySelector('.studio-voice'), room.querySelector('textarea'), voice);
      if (history().length) $('.st-log').scrollTop = $('.st-log').scrollHeight;
    }
  }
  function validate(person, changes) {
    const allowed = Object.values(sections(person)).flat();
    const proposal = [];
    if (changes?.city && !Object.hasOwn(data.cities, changes.city)) throw Error('Город не найден');
    if (changes?.district && !data.cities[changes.city || person.city]?.includes(changes.district))
      throw Error('Район не соответствует городу. Уточните запрос.');
    for (const [k, v] of Object.entries(changes || {})) {
      if (locked(person.id, k)) throw Error('Защищено от правок ИИ · ' + title(k));
      if (!(allowed.includes(k) || k === 'occupation' || /^languages\.[a-z]{2}$/.test(k))
          || ['id','real','portrait.memories','body.appearance'].includes(k))
        throw Error('Неизвестное или защищённое поле. Уточните правку.');
      const old = read(person, k);
      let ok = k === 'occupation' ? v === null || (Object.hasOwn(workLabels, v?.field) && Object.hasOwn(schedules, v?.schedule))
        : k === 'profession' ? v === null || validTitle(v)
        : k.startsWith('languages.') ? typeof v === 'number'
        : options[k]
        ? (typeof v === 'string' || v === null) &&
          Object.hasOwn(options[k], v ?? '') &&
          v !== '' &&
          (v !== null || k === 'profession')
        : Array.isArray(old)
          ? Array.isArray(v) && v.every((s) => typeof s === 'string')
          : typeof v === typeof old;
      if (typeof v === 'number') ok &&= v >= 0 && v <= limits(k) && (k !== 'age' || Number.isInteger(v));
      if (k === 'name') ok &&= v.trim().length > 0 && v.length <= 120;
      if (!ok) throw Error('Некорректное значение «' + title(k) + '». Попробуйте уточнить запрос.');
      if (!same(old, v)) proposal.push({ k, old, v });
    }
    return proposal.length ? proposal : null;
  }
  root.onsubmit = async (e) => {
    e.preventDefault();
    const message = $('form textarea').value.trim(),
      id = p.id;
    if (!message || pending.has(id)) return;
    const precise = !!$('.st-chat [data-verified-edit]')?.checked;
    const route = precise && $('.st-chat [data-local-only]') ? {} : modelRequest('edit');
    if (!route) return;
    const ticket = generation;
    const messages = history(),
      person = structuredClone(p);
    const context = boundedHistory(messages, 12);
    const scope = fieldScopes.get(id);
    if (last()?.proposal) {
      delete last().proposal;
      last().result = 'Отправлено уточнение';
    }
    messages.push({ role: 'user', text: message });
    messagesInProgress.delete(id);
    pending.add(id);
    list();
    $('form textarea').value = '';
    chat();
    save();
    try {
      const result = await api('chat', {
        ...route, revision, person,
        scope, admit, ...(precise ? { verified_draft: true } : {}),
        history: context,
        message,
        scene: { locks: locks[id], links: liveScene().links.filter((l) => l.from === id) },
      });
      if (ticket !== generation) return;
      if (fieldScopes.get(id) !== scope)
        throw Error('Во время ответа выбрано другое поле. Черновик не изменён. ' + usage(result));
      const { reply, changes } = result;
      if (typeof reply !== 'string') throw Error('Модель вернула неполный ответ. Попробуйте ещё раз.');
      const proposal = validate(person, changes);
      if (scope && proposal?.some(({ k }) => k !== scope)) throw Error('Ответ вышел за границы поля.');
      messages.push({ role: 'assistant', text: reply, changes, proposal, usage: usage(result) });
    } catch (err) {
      if (ticket === generation) messages.push({ role: 'error', text: err.message });
      if (!messagesInProgress.has(id)) messagesInProgress.set(id, message);
    } finally {
      if (ticket !== generation && !messagesInProgress.has(id)) messagesInProgress.set(id, message);
      pending.delete(id);
      if (id === p?.id) chat();
      list();
      save();
    }
  };
  root.onkeydown = (e) => {
    if (e.key==='Escape' && $('.st-more[open]')) {
      const more = $('.st-more[open]');
      more.open = false;
      more.querySelector('summary').focus();
      e.stopPropagation();
      return;
    }
    if (e.key === 'Escape' && chatOpen) {
      e.stopPropagation();
      switchChat(false,true);
      return;
    }
    if (e.target.matches('form textarea') && e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      e.target.form.requestSubmit();
    }
    if (e.target.matches('[role=tab]') && ['ArrowLeft','ArrowRight','Home','End'].includes(e.key)) {
      e.preventDefault();
      const items = [...$('.st-tabs').children], index = items.indexOf(e.target);
      const target = {ArrowLeft:(index+items.length-1)%items.length,ArrowRight:(index+1)%items.length,Home:0,End:items.length-1}[e.key];
      items[target].focus();
    }
  };
  function select(x) {
    p = x;
    tab = 'Профиль';
    focusPick = x?.id;
    root.classList.add('detail');
    render();
    save();
  }
  function blank() {
    const x = structuredClone(data.template);

    for (const k of Object.values(sections(x)).flat()) {
      const v = read(x, k);
      if (k.startsWith('portrait.'))
        write(
          x,
          k,
          Array.isArray(v) ? [] : typeof v === 'number' ? (k.endsWith('height_cm') ? 170 : 50) : '',
        );
      if (k.startsWith('traits.')) write(x, k, 0.5);
    }
    Object.assign(x, {
      name: 'Новый персонаж',
      age: 25,
      profession: null,
      occupation: null,
      wage: 0,
      cash: 5000,
      skill: 50,
      owns_home: false,
      real: false,
      lifestyle: 'standard',
      body: { health: 95, mood: 60, energy: 80, appearance: 50, fitness: 50 },
    });
    return x;
  }
  function createDraft(random = false) {
    if (people.length >= cap) return inform('Достигнут предел: ' + cap);
    let proposed = null, message = description, note = '', history = [], calls = '';
    let verify = false, origins = null, attention = [];
    function origin(k) {
      if (!origins) return '';
      const value = read(proposed, k);
      if (attention.some(item => item.path === k)) return '<small class="st-origin st-dispute">Проверьте расхождение</small>';
      const label = origins.includes(k) ? 'Из описания' :
        k === 'occupation' && origins.includes('occupation.schedule') ? 'График из описания · навык модели' :
        k === 'wage' && (!proposed.profession || proposed.occupation?.schedule === 'freelance') ? 'Правила игры' :
        value === '' || value === null || (Array.isArray(value) && !value.length) ? 'Не указано' : 'Версия модели';
      return ` <small class="st-origin" data-known="${origins.includes(k)}">${label}</small>`;
    }
    const number = next;
    const view = () => {
      modal('Новый герой', `
      <p>Создаётся отдельное вымышленное досье. Другие жители не изменятся.</p>
      ${canChat ? modelPicker('create') : ''}
      <label>Описание<textarea aria-label="Описание нового героя" maxlength="6000" rows="4" placeholder="Марта, 29 лет, живёт на Оболони, координирует соседские доставки. По вечерам учится и копит на своё дело.">${esc(message)}</textarea></label>
      <div class="studio-voice"></div>
      ${canChat ? `<small>Модель получит описание, уточнения из этого окна и условия мира, без других досье.</small>
        <label class="studio-fill"><input type="checkbox" data-verified ${verify ? 'checked' : ''}> Сверить факты из описания · эксперимент</label>
        <small class="st-fact-help">Для точности напишите: «Имя: …; возраст: …; профессия: …; оклад: … грн». Для свободной профессии можно указать график: смены, полный день, неполный день или заказы. Остальное проверьте сами.</small>
        <label class="studio-fill"><input type="checkbox" data-fill> Разрешить второе обращение при пропусках. Только к той же модели.</label>
        ${command('draft-model', 'Подготовить полное досье', 'ai')}` : '<p>Чтобы отправить описание, подключите модель в настройках. Текст сохранится в черновике. Случайный и ручной варианты работают без модели.</p>'}
      ${command('draft-random', 'Случайный по правилам')}
      <p role="status" class="st-draft-note">${esc(note)}</p><small>${esc(calls)}</small>
      ${proposed ? `<article><strong>${esc(proposed.name)}</strong><p>${esc(proposed.age)} лет · ${esc(jobLabel(proposed))} · ${esc(cityName(proposed.city))}</p></article>
      ${origins ? `<p class="st-fact-review">Сверено с описанием: ${origins.map(k => k === 'occupation.schedule' ? 'График' : esc(title(k))).join(' · ') || 'нет явных полей'}. Сравните остальные детали и биографию с вашим замыслом.</p>` : ''}
      ${attention.length ? `<aside class="st-dispute" role="alert"><strong>Возможное расхождение</strong>${attention.map(item => `<p><b>${esc(item.label)}</b>: ${esc(item.reason)}.</p><blockquote>${display(item.path, read(proposed,item.path))}</blockquote>`).join('')}<label class="studio-fill"><input type="checkbox" data-agree> Я проверил эти поля и согласен с предложением</label></aside>` : ''}
      <div class="st-preview">${Object.entries(sections(proposed)).map(([group, paths], i) => `<details ${i === 0 ? 'open' : ''}><summary>${esc(group)}</summary>
        ${paths.filter(k => k !== 'real').map(k => `<div><b>${esc(title(k))}</b>${origin(k)}<p>${display(k, read(proposed,k))}</p></div>`).join('')}</details>`).join('')}</div>
      ${command('draft-add', 'Добавить в состав', 'gold')} ${command('draft-discard', 'Отклонить')}` : ''}
    `, async (action, b) => {
      if (action === 'draft-discard') {
        proposed = null; history = []; note = 'Предложение отклонено. Состав не изменён.';
        return view();
      }
      if (action === 'draft-add') {
        if (attention.length && !q('[data-agree]')?.checked) throw Error('Проверьте спорные поля в предпросмотре.');
        if (!proposed || next !== number || people.length >= cap || byId(proposed.id))
          throw Error('Состав изменился. Откройте новый черновик.');
        const x = structuredClone(proposed);
        if (calls) description = '';
        next++;
        undo.push({ added: x.id, previous: p?.id });
        if (undo.length > 50) undo.shift();
        people.unshift(x);
        resetRoster();
        select(x);
        return done();
      }
      const offline = action === 'draft-random';
      message = q('textarea')?.value.trim() || '';
      if (!offline && !message) {
        q('.st-draft-note').textContent = 'Опишите хотя бы одну характерную деталь.';
        q('textarea')?.focus();
        return;
      }
      const fill = !offline && q('[data-fill]').checked;
      const route = offline ? {} : modelRequest('create', fill);
      if (!route) return;
      cancelVoice();
      q('.studio-voice').hidden = true;
      for (const el of panel.querySelectorAll('[data-model], [data-fill], [data-verified], [data-agree]')) el.disabled = true;
      // A revised or failed request must not leave an older candidate applicable.
      proposed = null;
      q('[data-tool=draft-add]')?.setAttribute('disabled','');
      const buttons = [...panel.querySelectorAll('[data-tool^=draft-]')];
      for (const btn of buttons) btn.disabled = true;
      const textarea = q('textarea');
      if (textarea) textarea.disabled = true;
      q('.st-draft-note').textContent = offline ? 'Подбираем нового героя…' : 'Модель пишет полное досье…';
      try {
        const result = await api('create-character', { ...route, revision, admit, id: number, fill_missing: fill,
          ...(!offline && verify ? { verified_draft: true } : {}),
          message: offline ? '' : message,
          random: offline ? crypto.getRandomValues(new Uint32Array(1))[0] || 1 : null,
          history: offline ? [] : boundedHistory(history, 8) });
        if (!panel.open || !b.isConnected) return;
        if (!offline) history.push({role:'user',text:message}, {role:'assistant',text:result.reply});
        note = result.reply;
        calls = usage(result);
        proposed = result.person;
        origins = result.facts || null;
        attention = result.attention || [];
        view();
        if (proposed) {
          const note = q('.st-draft-note');
          note.tabIndex = -1;
          note.focus({ preventScroll: true });
          note.scrollIntoView({ block: 'start' });
        }
      } catch (err) {
        if (!panel.open || !b.isConnected) return;
        note = err.message;
        calls = '';
        view();
      } finally { for (const btn of buttons) btn.disabled = false; if (textarea) textarea.disabled = false; }
    });
      const input = q('textarea');
      const picker = q('[data-model]');
      const invalidate = () => {
        if (!proposed) return;
        proposed = null;
        q('[data-tool=draft-add]').disabled = true;
        q('.st-draft-note').textContent = 'Описание, режим или модель изменились. Подготовьте вариант заново.';
      };
      input.oninput = () => {
        description = message = input.value;
        invalidate();
        save();
      };
      const agree = q('[data-agree]');
      if (agree) {
        const add = q('[data-tool=draft-add]');
        add.disabled = true;
        agree.onchange = () => { add.disabled = !proposed || !agree.checked; };
      }
      const check = q('[data-verified]');
      if (check) check.onchange = () => {
        verify = check.checked;
        history = [];
        invalidate();
      };
      if (picker) picker.onchange = () => {
        choices.create = picker.value;
        history = [];
        invalidate();
        save();
      };
      mountVoice(q('.studio-voice'), input, voice);
    };
    view();
    if (random) q('[data-tool=draft-random]').click();
    else q('textarea')?.focus();
  }

  function add(copy) {
    if (people.length >= cap) return inform('Достигнут предел: ' + cap);
    const x = structuredClone(copy ? p : data.template);
    x.id = next++;
    if (copy) {
      x.name = x.name.slice(0, 110) + ' · копия';
      if (photos[p.id]) photos[x.id] = photos[p.id];
    } else Object.assign(x, blank(), { id: x.id });
    undo.push({ added: x.id, previous: p?.id });
    if (undo.length > 50) undo.shift();
    people.unshift(x);
    resetRoster();
    select(x);
    save();
    $('[data-k=name]').select();
  }
  root.onclick = async (e) => {
    const more = $('.st-more[open]');
    if (more && !more.contains(e.target)) more.open=false;
    const b = e.target.closest('button');
    if (!b) return;
    const a = b.dataset.do;
    if (b.dataset.lock) {
      const k = b.dataset.lock;
      locks[p.id] = locked(p.id, k) ? locks[p.id].filter((x) => x !== k) : [...(locks[p.id] || []), k];
      save();
      render();
      return;
    }
    if (a === 'scope-clear') {
      fieldScopes.delete(p.id);
      save();
      return chat();
    }
    if (['search-reset','search-reset-top'].includes(a)) {
      resetRoster();
      if (p) listPage = Math.floor(Math.max(0, people.indexOf(p)) / pageSize);
      list();
      listBox.scrollTop = 0;
      listBox.querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
      $('#st-query').focus();
      return;
    }
    if (a === 'bulk-show') {
      selecting = !selecting;
      if (!selecting) selected.clear();
      list();
      return;
    }
    if (a === 'bulk-edit') return editSelection();
    if (a === 'bulk-clear') {
      selected.clear();
      list();
      $('[data-do=bulk-show]').focus();
      return;
    }
    if (a === 'create' || a === 'random') return createDraft(a === 'random');
    if (a === 'page-prev' || a === 'page-next') {
      listPage += a === 'page-next' ? 1 : -1;
      list();
      $('.st-list').scrollTop = 0;
      arriveAtRoster();
      return;
    }
    if (a === 'network') return network();
    if (a === 'card') return card();
    if (a === 'director') return director();
    if (a === 'writer' && data.sandbase_ready) return writer();
    if (!a && !b.dataset.pick) return;
    if (a === 'back' && !$('.st-fields :invalid')) {
      root.classList.remove('detail');
      return;
    }
    if (a === 'removeLanguage') {
      e.preventDefault();
      remember();
      delete p.languages[b.dataset.lang];
      render();
      save();
      return;
    }
    if (a === 'ask') {
      e.preventDefault();
      fieldScopes.set(p.id, b.dataset.path);
      chat();
      const input = $('form textarea');
      input.value =
        (input.value.trim() ? input.value + '\n' : '') +
        'Измени поле «' +
        b.dataset.field +
        '» в разделе «' +
        tab +
        '». ';
      messagesInProgress.set(p.id, input.value);
      save();
      switchChat(true);
      input.focus();
      return;
    }
    if (a === 'chat') {
      switchChat(!chatOpen,true);
      return;
    }
    if (a === 'close') {
      switchChat(false,true);
      return;
    }
    if (['story', 'full', 'idea'].includes(a)) {
      messagesInProgress.set(p.id, b.textContent);
      save();
      $('form textarea').value = b.textContent;
      $('form textarea').focus();
      return;
    }
    if (a === 'photo') {
      $('input[type=file]').click();
      return;
    }
    if (!['undo', 'delete'].includes(a) && $('.st-fields :invalid')) {
      $('.st-fields :invalid').reportValidity();
      return;
    }
    if (b.dataset.pick) {
      const from = b.getBoundingClientRect();
      const changed = p?.id !== +b.dataset.pick;
      select(people.find((x) => x.id === +b.dataset.pick));
      if (changed) leadToDossier(from);
      const button = listBox.querySelector('[data-pick="'+focusPick+'"]');
      if (button?.offsetWidth) rosterFocus(focusPick,false);
      else $('.st-identity h1')?.focus();
      return;
    }
    if (a === 'add' || a === 'copy') {
      add(a === 'copy');
      return;
    }
    if (a === 'start') {
      cancelVoice();
      if (launching) return;
      const problems = audit(people, liveScene());
      if (problems.length) return inform(problems.join('\n'));
      const invalid = people.find((x) => !x.name.trim());
      if (invalid) {
        select(invalid);
        $('[data-k=name]').focus();
        return;
      }
      if (pending.size) {
        inform('Дождитесь ответа соавтора.');
        return;
      }
      const outstanding = people.some((x) => chats[x.id]?.at(-1)?.proposal);
      const pendingRevision = editSequence;
      const confirmed = await decide({
        title: data.name || 'Мой мир',
        message:(outstanding ? 'Есть предложения ИИ, которые не будут применены. ' : '') +
          (admit ? 'Добавить новых жителей? Остальная история не изменится.'
            : 'Начать игру? Начальный состав будет зафиксирован.'),
        approve: admit ? 'Добавить в мир' : 'Войти в мир →',
        preview: { people:people.length, cities:new Set(people.map(x => x.city)).size },
        returnTo:b,
      });
      if (!confirmed || launching || !b.isConnected) return;
      if (editSequence !== pendingRevision || pending.size)
        return inform('Состав изменился. Проверьте досье и подтвердите ещё раз.');
      launching = true;
      b.disabled = true;
      $('.st-start-error').hidden=true;
      clearTimeout(timer);
      root.inert = true;
      root.setAttribute('aria-busy','true');
      status.dataset.tone = 'busy';
      status.textContent = 'Подтверждаем состав…';
      let transfer;
      try {
        if (!admit) transfer = beginLaunch({worldId,name:data.name,date:data.date,people,person:p,visual:query.get('launch')});
        if (!await flush()) throw Error(status.textContent);
        transfer?.step('Подтверждаем состав');
        await api('start', { revision, people, photos, scenario: liveScene(), admit });
        await draft(key, 'delete').catch(() => {});
        transfer?.commit();
        location.replace('/');
      } catch (err) {
        transfer?.dismiss();
        launching=false;
        b.disabled=false;
        root.inert=false;
        root.removeAttribute('aria-busy');
        status.dataset.tone='bad';
        status.textContent='Запуск не подтверждён';
        const message=$('.st-start-error');
        message.textContent=err.message||'Не удалось подтвердить состав.';
        message.hidden=false;
        b.focus({preventScroll:true});
        echo(b,'coral');
      }
      return;
    }
    if (a === 'undo') {
      const change = undo.pop();
      if (!change) return;
      if (change.snapshot) restore(change.snapshot);
      else if (change.added) {
        people = people.filter((x) => x.id !== change.added);
        delete photos[change.added];
        p = people.find((x) => x.id === change.previous) || people[0];
      } else {
        const { person, index, photo } = change;
        people = people.filter((x) => x.id !== person.id);
        people.splice(index, 0, person);
        p = person;
        if (photo) photos[p.id] = photo;
        else delete photos[p.id];
      }
    } else if (a === 'delete') {
      const target = p;
      const confirmed = await decide({
        title:'Убрать из состава?', message:'Удалить «' + p.name + '» из состава?',
        approve:'Удалить', danger:true, returnTo:$('.st-more summary'),
      });
      if (!confirmed || target !== p) return;
      remember();
      const i = people.indexOf(p);
      people.splice(i, 1);
      delete photos[p.id];
      p = people[i] || people.at(-1);
    } else if (a === 'clear') {
      remember();
      delete photos[p.id];
    } else if (a === 'apply' || a === 'reject') {
      const m = last();
      if (a === 'apply') {
        const proposed = Object.fromEntries(m.proposal.map(({ k, v }) => [k, v]));
        if (
          !data.cities[proposed.city ?? p.city].includes(proposed.district ?? p.district) ||
          m.proposal.some(({ k, old }) => locked(p.id, k) || !same(read(p, k), old))
        ) {
          inform('Эти поля уже изменены вручную. Отправьте уточнение для обновления предложения.');
          return;
        }
        remember();
        for (const { k, v } of m.proposal) write(p, k, v);
        if (Object.hasOwn(proposed, 'portrait.appearance.attractiveness')) p.body.appearance = p.portrait.appearance.attractiveness;
        tab = Object.keys(sections(p)).find((t) => sections(p)[t].includes(m.proposal[0].k));
      }
      if (a === 'apply') switchChat(false);
      m.result = a === 'apply' ? 'Применено' : 'Отклонено';
      delete m.proposal;
    } else if (Object.hasOwn(sections(p), a)) {
      const changed = tab !== a;
      const from = changed && marker($('.st-tabs [aria-selected=true]'));
      tab = a;
      const fromTab = b.matches('[role=tab],.st-compass');
      render();
      const target = $('.st-tabs [aria-selected=true]');
      if (fromTab) target?.focus({preventScroll:true});
      if (changed) {
        slide('chapter',from,target);
        cue('fields',$('.st-fields'),[{opacity:.73},{opacity:1}],225);
        cue('field-heading',$('.st-field-intro'),[
          {transform:'translateX(7px)'}, {transform:'none'},
        ],245);
      }
      return;
    } else return;
    render();
    save();
    if (a==='undo') playMotion('undo',$('.st-fields')||$('.st-empty-cast'),[{outline:'2px solid #ffd19785',outlineOffset:'-2px'},{outline:'2px solid transparent',outlineOffset:'-2px'}],230);
  };
  if (p) listPage = Math.floor(people.indexOf(p) / pageSize);
  render();
  $('.st-list [aria-pressed=true]')?.scrollIntoView({ block: 'nearest' });
  // The skyline is the bridge from world creation to the selected dossier.
  // Keep the search field, toolbar, buttons and focus anchors stationary.
  reveal('cast', [$('.st-roster-title'),$('.st-identity'),$('.st-tabs'),$('.st-field-intro')]);
  arriveAtRoster();
  cue('studio-light',$('.st-head'),[{opacity:.6},{opacity:1}],395);
}
