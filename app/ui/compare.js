import { cityName, distName, profName } from '/app/core/dict.js';
import { esc } from '/app/core/util.js';

const metrics = [
  ['Имя', (x) => x.name],
  ['Статус', (x) => (x.alive ? 'Живёт' : 'Умер')],
  ['Возраст', (x) => x.age],
  ['Город', (x) => cityName(x.city)],
  ['Работа', (x) => profName(x.job)],
  ['Наличные', (x) => x.cash.toLocaleString('ru') + ' ₴'],
  ['Партнёр', (x) => x.partner || 'Нет'],
  ['Дети', (x) => x.children],
  ['Основано компаний', (x) => x.businesses],
  ['Переезды', (x) => x.moves],
  ['Здоровье', (x) => x.health],
  ['Настроение', (x) => x.mood],
  ['Доверие', (x) => x.beliefs[0]],
  ['Ценность запаса', (x) => x.beliefs[1]],
  ['Готовность к переменам', (x) => x.beliefs[2]],
  ['Последняя запись', (x) => x.last || '—'],
];
function fields({ left, right }) {
  return metrics.map(([label, get]) => {
    const a = left ? get(left) : null,
      b = right ? get(right) : null;
    return { label, a, b, diff: a !== b };
  });
}
export function timelines(list, host, api, date) {
  if (list.length < 2) return lab(list, host, api, date);
  const box = document.createElement('details');
  box.className = 'card paths';
  const options = list
    .map((w) => `<option value="${esc(w.id)}">${esc(w.name)} · ${esc(date(w.date))}</option>`)
    .join('');
  box.innerHTML = `<summary>Сравнить временные линии</summary>
    <div class="paths-controls"><select aria-label="Первая линия">${options}</select>
    <button type="button" aria-label="Поменять местами">⇄</button>
    <select aria-label="Вторая линия">${options}</select></div>
    <div class="path-stats"></div><section aria-live="polite"></section>`;
  host.before(box);
  lab(list, host, api, date);
  const [first, second] = box.querySelectorAll('select'),
    result = box.querySelector('section');
  const child = list.find((x) => list.some((y) => y.id === x.parent));
  first.value = child?.parent || list[0].id;
  second.value = child?.id || list[1].id;
  let version = 0;
  async function load() {
    const current = ++version;
    const [a, b] = [first, second].map((el) => list.find((x) => x.id === el.value));
    box.querySelector('.path-stats').innerHTML = [
      ['Население', a.residents, b.residents],
      ['Живы', a.alive, b.alive],
      ['События', a.events, b.events],
    ]
      .map(([label, x, y]) => `<div>${label}<b>${x ?? '—'} → ${y ?? '—'}</b></div>`)
      .join('');
    if (a.id === b.id) {
      result.textContent = 'Выберите два разных мира';
      return;
    }
    result.textContent = 'Восстанавливаем историю обеих линий…';
    try {
      const data = await api('/compare/' + encodeURIComponent(a.id) + '/' + encodeURIComponent(b.id));
      if (current !== version || !box.isConnected) return;
      const rows = data.rows
        .map((row) => {
          const both = !!(row.left && row.right);
          return { ...row, both, count: both ? fields(row).filter((f) => f.diff).length : 0 };
        })
        .sort((x, y) => y.count - x.count || Number(y.both) - Number(x.both));
      result.innerHTML = `<p>${data.split ? 'Первое различие в журнале · ' + esc(date(data.split)) : 'События совпадают'} · Общих жителей — ${data.shared}</p><small>${esc(data.warning)}</small>
      <div class="path-filter"><input type="search" placeholder="Имя из любой линии или №" aria-label="Поиск по обеим линиям">
      <select aria-label="Фильтр судеб"><option value="all">Все жители</option><option value="changed">Есть отличия</option><option value="single">Только в одной линии</option></select></div>
      <div class="path-body"><div class="path-list"></div><div class="path-sheet"></div></div>`;
      const input = result.querySelector('input'),
        mode = result.querySelector('select'),
        rail = result.querySelector('.path-list'),
        sheet = result.querySelector('.path-sheet');
      function show(i) {
        const row = rows[i];
        rail.querySelector('[aria-pressed=true]')?.setAttribute('aria-pressed', 'false');
        rail.querySelector('[data-row="' + i + '"]')?.setAttribute('aria-pressed', 'true');
        sheet.innerHTML = `<div class="path-line path-names"><span>Показатель</span>${[a, b].map((w, j) => `<b>${esc(w.name)}<small>${esc(date(data.dates[j]))}</small></b>`).join('')}</div>
          ${fields(row)
            .map(
              (f) =>
                `<div class="path-line ${f.diff ? 'different' : ''}"><span>${f.label}</span><div>${esc(String(f.a ?? '—'))}</div><div>${esc(String(f.b ?? '—'))}</div></div>`,
            )
            .join('')}`;
      }
      function filter() {
        const needle = input.value.trim().toLowerCase().replace(/^№\s*/, '');
        let selected;
        rail.innerHTML = rows
          .map((row, i) => {
            if ((mode.value === 'changed' && !row.count) || (mode.value === 'single' && row.both)) return '';
            const x = row.left || row.right;
            if (
              ![row.left, row.right].some(
                (p) => p && (p.name.toLowerCase().includes(needle) || String(p.id) === needle),
              )
            )
              return '';
            selected ??= i;
            return `<button data-row="${i}" aria-pressed="false">${esc(x.name)}<small>№ ${x.id} · ${row.both ? (row.count ? 'Отличий — ' + row.count : 'Без отличий') : row.left ? 'Только слева' : 'Только справа'}</small></button>`;
          })
          .join('');
        rail.scrollTop = 0;
        if (selected === undefined) sheet.textContent = 'Нет подходящих жителей';
        else show(selected);
      }
      rail.onclick = (e) => {
        const btn = e.target.closest('[data-row]');
        if (btn) show(+btn.dataset.row);
      };
      input.oninput = mode.onchange = filter;
      filter();
    } catch (error) {
      if (version === current) result.textContent = error.message;
    }
  }
  box.ontoggle = () => {
    if (box.open) load();
  };
  first.onchange = second.onchange = load;
  box.querySelector('button').onclick = () => {
    [first.value, second.value] = [second.value, first.value];
    load();
  };
}

// Mount alongside the saved-lines view, not inside its selectors or swap handler.
const money = (minor) => minor == null ? 'Умер' :
  (minor / 100).toLocaleString('ru', { maximumFractionDigits: 2 }) + ' ₴';
const signed = (minor) => (minor > 0 ? '+' : '') + money(minor);
const actions = { grant: 'Разовая помощь · +5 000 ₴', shock: 'Потеря 25% положительных наличных' };

function labResults(data) {
  const { recipe, summary: s, timeline, later } = data;
  const { verify: v, source: src } = recipe;
  const [a, b] = s.hero;
  const [x, y] = timeline[0];
  const [up, down, same, died] = s.gains;
  const line = (label, l, r) => `<div class="path-line ${l !== r ? 'different' : ''}">
    <span>${esc(label)}</span><div>${esc(l)}</div><div>${esc(r)}</div></div>`;
  const head = (label) => `<div class="path-line path-names"><span>${esc(label)}</span>
    <b>A · Без изменений</b><b>B · Вариант</b></div>`;
  const scope = (label, pair) => {
    const [left, right] = pair;
    if (!left.n) return `<p>${esc(label)} · Нет участников</p>`;
    const stable = (item) => `${item.stable} из ${item.n}`;
    return head(label + ' · ' + left.n) + line('Наличные живых', money(left.cash), money(right.cash)) +
      line('Заработки за период', money(left.income), money(right.income)) +
      line('Живы без дефицита', stable(left), stable(right)) +
      line('Живы в конце', left.alive, right.alive);
  };
  const link = (r) => !r.alive ? 'Умер' :
    (r.contact ? 'Связь есть' : 'Нет связи') + (r.relation == null ? '' : ' · ' + r.relation.toFixed(2)) +
    ' · ' + money(r.cash);
  const births = s.new.map((people, i) => people.map((r) =>
    `<p>${i ? 'B' : 'A'} · №${r.id} · ${esc(r.name)} · ${esc(link(r))}</p>`).join('')).join('');
  const record = (e) => e ? `№${e.seq} · ${e.date} · ${e.kind} · ${e.subject == null ? 'мир' : '№' + e.subject} · ${e.checksum}` : 'Нет записи';
  const delta = (l, r) => l == null || r == null ? 'Не сравниваем' : signed(r - l);
  const ranges = timeline.map(([l, r]) => line(l.date, delta(l.hero, r.hero),
    [s.contacts[0].n ? delta(l.contacts, r.contacts) : 'нет связей', delta(l.district, r.district), delta(l.world, r.world)].join(' / '))).join('');
  return `<h2>${esc(a.name)} · №${recipe.hero}</h2>
    <small>${esc(data.from)} → ${esc(data.to)} · ${esc(actions[recipe.action])}</small>
    <div class="path-stats" style="margin-top:14px">
      <div>Сразу у героя<b>${signed(y.hero - x.hero)}</b></div>
      <div>В конце у героя<b>${delta(a.cash, b.cash)}</b></div>
      <div>Проверка A/A<b>Журналы совпали</b></div></div>
    <div class="row"><button data-view="end" aria-pressed="true">Итог</button>
      <button data-view="log" aria-pressed="false">Журнал · №${v.seq}</button>
      <button data-save>Скачать рецепт</button><button data-repeat>Повторить</button></div>
    <section data-panel="end">
      <p>Вариант B относительно A · один мир. После первого события видны различия, а не доказанные причины.</p>
      ${head('Герой') + line('Наличные сразу', money(x.hero), money(y.hero)) +
        line('Наличные в конце', money(a.cash), money(b.cash)) +
        line('Заработки', money(a.income), money(b.income)) +
        line('Город', cityName(a.city), cityName(b.city))}
      <details><summary>Связи героя · ${s.links.length}${births ? ' и новые жители' : ''}</summary>
        <small>Исходные и новые связи с общими жителями. Число — отношение героя, если записано.</small>
        ${head('Связь в конце') + s.links.map((p) =>
          line((p.before ? '' : 'Новая · ') + p.a.name + ' №' + p.a.id, link(p.a), link(p.b))).join('')}
        ${births ? '<h3>Родились после развилки · номера локальны</h3>' + births : ''}</details>
      ${scope('Исходные связи', s.contacts)}
      ${scope(cityName(s.city) + ' · ' + distName(s.area), s.district)}
      ${scope('Мир', s.world) + line('Завершённые проекты', ...s.projects)}
      <p>Из ${s.world[0].n} жителей: больше денег у ${up}, меньше у ${down}, без перемен у ${same}. Не сравниваем из-за смерти: ${died}.</p>
      <small>Группы зафиксированы до вмешательства. Заработки: зарплаты и выплаты авторам, без помощи.
      Без дефицита: живы, наличные ≥ 0. Проекты: опубликованные инициативы и завершённые совместные работы во всём мире.</small>
    </section>
    <section data-panel="log" hidden>
      <p><b>Первое расхождение · B №${v.seq} · ${esc(data.from)}</b></p>
      ${head('Действие игрока') + line('Событие', 'Без вмешательства', actions[recipe.action]) +
        line('Наличные после события', money(x.hero), money(y.hero))}
      <code style="white-space:pre-wrap">${esc(JSON.stringify(v.event))}</code>
      <p>Следующее различие после вмешательства. Причинная связь не доказана.</p>
      ${later ? head('Журнал') + line('№ · время · тип · участник · хеш', record(later[0]), record(later[1])) : 'Другие записи совпали.'}
      ${later?.some((e) => e?.detail) ? line('Из журнала', later[0]?.detail || '—', later[1]?.detail || '—') : ''}
      <p>Разница наличных B − A. Суммы групп только по живым на указанную дату.</p>
      <div class="path-line path-names"><span>Когда</span><b>Герой</b><b>Связи / район / мир</b></div>
      ${ranges}
    </section>
    <details><summary>Протокол и хеши</summary>
      <p>Личность: ${esc(src.modes.identity)} · Открытые замыслы: ${src.modes.inventions ? 'да' : 'нет'} · Кружки: ${src.modes.evenings ? 'да' : 'нет'}</p>
      <p>seed ${esc(src.seed)} · ${esc(src.model)} · приложение ${esc(src.version)} · пак ${esc(src.pack)}</p>
      <p>Исходный журнал ${esc(src.log)} · состояние ${esc(src.state)} · минуты ${v.at} → ${v.end}</p>
      <p>Журналы A ${v.a.log} / A′ ${v.aa.log} / B ${v.b.log}</p>
      <small>Окно — по часам симулятора. Начатая цепочка действий может закончиться позже:
      последняя минута новых записей A/B — ${v.a.max_at} / ${v.b.max_at} (источник — ${src.max_at}).</small>
      <small>Рецепт содержит настройки и контрольные суммы, но не сам мир. Для точного повтора нужен неизменённый источник.</small>
    </details>`;
}

function lab(list, host, api, date) {
  const box = document.createElement('details');
  box.className = 'card paths';
  box.id = 'fork-lab';
  box.innerHTML = `<summary>Что, если… · Сравнить на временных копиях</summary>
    <small>Исходное сохранение только читается. Две копии без вмешательства проверяют воспроизводимость,
    в третьей меняется одно действие. Все решения жителей — локальная модель MockMind без сети.</small>
    <div class="path-filter">
      <label>Источник<select data-world>${list.map((w) =>
        `<option value="${esc(w.id)}">${esc(w.name)} · ${esc(date(w.date))}</option>`).join('')}</select></label>
      <label>Житель<select data-hero></select></label>
      <label>Изменение только в B<select data-action>${Object.entries(actions)
        .map(([key, label]) => `<option value="${key}">${label}</option>`).join('')}</select></label>
      <label>Наблюдение<select data-days><option value="7">7 дней</option>
        <option value="30" selected>30 дней</option><option value="90">90 дней</option></select></label>
    </div>
    <div class="row">
      <button class="primary" data-run disabled>Сравнить</button><button data-stop hidden>Отменить</button>
      <button data-load>Открыть рецепт</button>
      <button data-resume hidden>Возобновить по рецепту</button>
      <button class="ghost" data-back>К мирам</button></div>
    <p role="status"></p><div data-results></div>`;
  host.before(box);
  const el = (s) => box.querySelector(s);
  const world = el('[data-world]'), hero = el('[data-hero]'), action = el('[data-action]'),
    days = el('[data-days]'), status = el('[role=status]'), results = el('[data-results]'),
    stop = el('[data-stop]'), resume = el('[data-resume]');
  const file = document.createElement('input');
  file.type = 'file';
  file.accept = '.json,application/json';
  let current, source, saved;
  const endpoint = () => '/worlds/' + encodeURIComponent(world.value) + '/experiment';
  const cacheKey = () => 'aiworld.fork-lab.v1.' + world.value;
  function remember(recipe) {
    saved = recipe;
    try { localStorage.setItem(cacheKey(), JSON.stringify(recipe)); } catch { /* volatile session */ }
  }
  function busy(active) {
    for (const input of box.querySelectorAll('select, [data-run], [data-load], [data-resume]'))
      input.disabled = active;
    el('[data-run]').disabled = active || !source;
    stop.hidden = !active;
    resume.hidden = !saved || active || results.hasChildNodes();
  }
  function cancel() {
    current?.abort();
    current = null;
    busy(false);
    status.textContent = 'Отменено. Для продолжения расчёт воспроизводится с начала по рецепту.';
  }
  async function request(recipe) {
    current?.abort();
    const controller = current = new AbortController();
    busy(true);
    results.replaceChildren();
    status.textContent = recipe ? 'Считаем A, проверяем A/A, затем B…' : 'Читаем журнал…';
    try {
      const data = await api(endpoint(), 'POST', recipe || {}, controller.signal);
      if (controller !== current || !box.isConnected) return;
      if (!recipe) {
        source = data.source;
        hero.replaceChildren(...data.heroes.map((r) => new Option(`${r.name} · №${r.id} · ${money(r.cash)}`, r.id)));
        status.textContent = `${data.date} · seed ${source.seed} · ${data.heroes.length} живых`;
        return;
      }
      remember(data.recipe);
      hero.value = String(data.recipe.hero);
      action.value = data.recipe.action;
      days.value = String(data.recipe.days);
      status.textContent = recipe.verify ? 'Повтор проверен. Оба журнала совпали с рецептом.' : '';
      results.innerHTML = labResults(data);
      for (const btn of results.querySelectorAll('[data-view]')) btn.onclick = () => {
        for (const tab of results.querySelectorAll('[data-view]')) tab.setAttribute('aria-pressed', String(tab === btn));
        for (const pane of results.querySelectorAll('[data-panel]')) pane.hidden = pane.dataset.panel !== btn.dataset.view;
      };
      el('[data-repeat]').onclick = () => request(data.recipe);
      el('[data-save]').onclick = () => {
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob([JSON.stringify(data.recipe)], { type: 'application/json' }));
        link.download = 'aiworld-fork-lab.json';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      };
    } catch (e) {
      if (controller === current) status.textContent = e.message;
    } finally {
      if (controller === current) {
        current = null;
        busy(false);
      }
    }
  }
  function refresh() {
    saved = source = null;
    hero.replaceChildren();
    try { saved = JSON.parse(localStorage.getItem(cacheKey())); } catch { /* no storage */ }
    request();
  }
  // A menu navigation replaces the entire view; abort even if it did not
  // close the details element first.
  const detach = new MutationObserver(() => {
    if (box.isConnected) return;
    detach.disconnect();
    current?.abort();
  });
  detach.observe(document.getElementById('page') || host.parentNode, { childList: true, subtree: true });
  world.onchange = refresh;
  hero.onchange = action.onchange = days.onchange = () => { results.replaceChildren(); status.textContent = ''; busy(false); };
  el('[data-run]').onclick = () => {
    const recipe = { source, hero: +hero.value, action: action.value, days: +days.value };
    remember(recipe);
    request(recipe);
  };
  stop.onclick = cancel;
  resume.onclick = () => request(saved);
  el('[data-load]').onclick = () => file.click();
  file.onchange = async () => {
    const f = file.files[0];
    file.value = '';
    if (!f) return;
    try {
      if (f.size > 8192) throw new Error();
      const recipe = JSON.parse(await f.text());
      if (!recipe?.verify || !recipe.source || ![7, 30, 90].includes(recipe.days)) throw new Error();
      request(recipe);
    } catch {
      status.textContent = 'Это не компактный рецепт AI World.';
    }
  };
  el('[data-back]').onclick = () => { box.open = false; el('summary').focus(); };
  box.ontoggle = () => {
    if (box.open) refresh();
    else if (current) cancel();
  };
}
