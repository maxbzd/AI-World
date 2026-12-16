// Standalone, opt-in Studio tool. No provider picker, photo or remote model path.
import { esc } from '/app/core/util.js';

async function post(path, payload, signal) {
  const response = await fetch('/app/api/' + path, {
    method: 'POST', body: JSON.stringify(payload), signal,
    headers: { 'Content-Type': 'application/json', 'X-AIWorld': '1' },
  });
  const result = await response.json();
  if (!response.ok) throw Error(result.error || 'Локальная проверка не завершена.');
  return result;
}

function flatten(value, result = {}, prefix = '') {
  for (const [key, child] of Object.entries(value)) {
    const path = prefix + key;
    if (child && typeof child === 'object' && !Array.isArray(child)) flatten(child, result, path + '.');
    else result[path] = child;
  }
  return result;
}

const numeric = ['portrait.appearance.height_cm', 'skill', 'cash', 'wage', 'body.energy', 'body.health', 'body.mood'];
function verify(result, before, mode) {
  const card = result.card, values = flatten(card);
  if (card.real !== false || 'id' in card || result.mode !== mode ||
      Object.keys(values).length !== Object.keys(result.sources).length ||
      Object.keys(values).some(k => !Object.hasOwn(result.sources, k)))
    throw Error('Досье или карта происхождения изменились. Начните заново.');
  if (!before && !result.delta) return;
  const old = flatten(before.card), [path, from, to] = result.delta || [];
  const changed = [...new Set([...Object.keys(old), ...Object.keys(values)])]
    .filter(k => JSON.stringify(old[k]) !== JSON.stringify(values[k]));
  if (changed.length !== 1 || path !== changed[0] || old[path] !== from || values[path] !== to ||
      !numeric.includes(path) || before.locked.includes(path) ||
      JSON.stringify(before.locked) !== JSON.stringify(result.locked))
    throw Error('Кроме разрешённого поля изменилось что-то ещё. Правка не принята.');
}

export function localAuthor({ data, worldId, modal, panel, command, title, display, number, accept }) {
  const controller = new AbortController(), signal = controller.signal;
  panel.addEventListener('close', () => controller.abort(), { once: true });
  const world = encodeURIComponent(worldId);
  const active = () => panel.open && !signal.aborted;
  const q = s => panel.querySelector(s);
  let busy = false, text = '', mode = 'rules', draft = null, edit = '';
  const label = key => ({'occupation.field':'Направление', 'occupation.schedule':'График',
    'body.appearance':'Облик'}[key] || title(key) || key);
  const button = (id, text) => command(id, text, 'gold');

  function view(note = '') {
    const error = note ? '<p role="alert">' + esc(note) + '</p>' : '';
    let html;
    if (!data.local_author.copy) {
      html = '<strong>Сначала копия</strong><p>Новый герой появится только в отдельной копии. ' +
        'Она возьмёт сохранённый состав мира «' + esc(data.name) + '», без черновых правок из браузера. ' +
        'При отмене созданная копия останется в списке миров.</p>' + error +
        button('make-copy', 'Создать и открыть копию');
    } else if (!draft) {
      html = '<strong>Только на этом компьютере · копия</strong>' +
        '<label>Как выбрать две сцены<select id="la-mode">' +
        '<option value="rules">По правилам · без модели</option>' +
        '<option value="model">Qwen 0.5B · локальные файлы</option></select></label>' +
        '<small>Текст сцен написан заранее. Модель выбирает, а не пишет прозу. ' +
        'Досье и ближайший шаг собираются по правилам. Сетевых замен нет.</small>' +
        '<label>Опишите вымышленного жителя<textarea id="la-description" maxlength="2200" rows="5" ' +
        'placeholder="Лидия Рощина, 32 года. Она — швея. Любит музыку. Хочет научиться играть на скрипке.">' +
        esc(text) + '</textarea></label><small>Имя, возраст, «Он — …» или «Она — …», «Хочет …». ' +
        'Отделяйте фразы точкой. Дополнительно: Оклад: 24000. Дата рождения: ГГГГ-ММ-ДД. ' +
        'Дата мира: ' + esc(data.date) + '.</small>' + error +
        '<p>' + button('compose', 'Подготовить досье') + '</p>';
    } else {
      const card = draft.card, portrait = card.portrait, values = flatten(card);
      const protectedFacts = new Set(draft.locked);
      const rows = keys => keys.map(key => '<article><b>' + esc(label(key)) + '</b><p>' +
        display(key, values[key]) + '</p><small>' + esc(draft.sources[key]) + ' · ' + esc(key) +
        '</small></article>').join('');
      const other = Object.keys(values).filter(k => !protectedFacts.has(k));
      const warning = draft.warnings.map(msg => '<p role="alert">' + esc(msg) + '</p>').join('');
      const delta = draft.delta;
      html = '<strong>' + (mode === 'model' ? 'Сцены выбрала Qwen' : 'Сцены по правилам') +
        ' · текст из библиотеки</strong><article><h2>' + esc(card.name) + ', ' + esc(card.age) +
        '</h2><p>' + esc(portrait.biography) + '</p><small>' +
        esc(draft.sources['portrait.biography']) + '</small></article>' +
        '<p>Цель: ' + esc(portrait.goals.long_term[0]) + '<br>Ближайший шаг: ' +
        esc(portrait.goals.short_term[0]) + '</p>' + warning +
        '<small>Явных конфликтов в проверенных условиях нет. Проверьте смысл, график и суммы.</small>' +
        '<div class="st-preview"><details><summary>◆ Защищённые факты · ' + draft.locked.length +
        '</summary>' + rows(draft.locked) +
        (draft.birth ? '<small>Дата рождения ' + esc(draft.birth) + ' сверена с возрастом, отдельно не записывается.</small>' : '') +
        '</details><details><summary>Все остальные поля · ' + other.length + '</summary>' +
        '<small>Номер ' + number + ' назначит Студия.</small>' + rows(other) + '</details></div>' +
        (delta ? '<article><strong>Изменено ровно одно поле</strong><p>' +
          esc(label(delta[0])) + ': ' + esc(delta[1]) + ' → ' + esc(delta[2]) + '</p></article>' :
          '<label>Одна необязательная правка<input id="la-edit" maxlength="140" value="' + esc(edit) +
          '" placeholder="Например: Энергия: 63"></label>' +
          '<small>Рост, навык, наличные, оклад, энергия, настроение или здоровье. Явные факты защищены.</small>' +
          '<p>' + command('correct', 'Проверить правку') + '</p>') + error +
        (note && edit && !delta ? '<small>Правка не применена. Исправьте её или очистите поле.</small>' : '') +
        '<small>Сначала в черновик копии. Запись только после «Войти в мир».</small>' +
        '<p>' + button('use-local', 'Добавить в черновик копии') + ' ' +
        command('restart-local', 'К описанию') + '</p>';
    }
    modal('Локальный автор', html + '<div role="status" aria-live="polite"></div>', run);
    if (q('#la-mode')) q('#la-mode').value = mode;
    const input = q('#la-edit');
    if (input) {
      const update = () => {
        q('[data-tool=use-local]').disabled = !!input.value.trim();
        q('[data-tool=correct]').disabled = !input.value.trim();
      };
      input.addEventListener('input', update);
      update();
    }
    if (note) [...panel.querySelectorAll('[role=alert]')].at(-1)?.scrollIntoView({ block:'nearest' });
  }

  async function run(action) {
    if (busy || !active()) return;
    if (action === 'restart-local') { draft = null; edit = ''; return view(); }
    busy = true;
    for (const el of panel.querySelectorAll('button:not([data-tool=exit]),input,select,textarea')) el.disabled = true;
    q('[role=status]').textContent = 'Локальная проверка… Можно закрыть окно и отменить предложение.';
    try {
      if (action === 'make-copy') {
        const { id } = await post('worlds/' + world + '/duplicate',
          { name:'Проба · ' + data.name, reseed:false }, signal);
        if (!active()) return;
        if (!id || id === worldId) throw Error('Нет новой копии. Проверьте список миров.');
        const info = await (await fetch('/app/api/worlds', {signal})).json();
        if (!info.worlds.some(w => w.id === id && w.parent === worldId) || info.current !== worldId)
          throw Error('Исходный мир изменился. Проверьте созданную копию в меню.');
        if (!active()) return;
        const opened = await post('worlds/' + encodeURIComponent(id) + '/open', {}, signal);
        if (!opened.ok || opened.id !== id) throw Error('Открытие не подтверждено. Проверьте список миров.');
        if (active()) location.assign('/menu/studio.html?id=' + encodeURIComponent(id));
        return;
      }
      if (action === 'use-local') {
        if (!draft || q('#la-edit')?.value.trim()) throw Error('Сначала проверьте правку.');
        await accept({ ...draft.card, id: number }, draft.locked, active);
        return;
      }
      if (action === 'compose') {
        text = q('#la-description').value.trim();
        mode = q('#la-mode').value;
        if (!text) throw Error('Введите описание.');
      } else if (action === 'correct') {
        edit = q('#la-edit').value.trim();
        if (!edit) throw Error('Введите одно уточнение.');
      } else return;
      const result = await post('studio/' + world + '/local-author',
        { revision:data.revision, description:text, mode, edit }, signal);
      if (!active()) return;
      verify(result, draft, mode);
      draft = result;
      view();
    } catch (error) {
      if (active()) view(error.message);
    } finally { busy = false; }
  }
  view();
}
