// «Жители»: поиск по снимку, открытая хроника только по запросу. Подборки не меняют подписки в игре.
import { esc, nf, uahc, count, ls } from '../core/util.js';
import { R, bus } from '../core/store.js';
import { lifeTerms } from '../ui/resident-terms.js';
import { societyFilters } from '../ui/resident-society.js';
import { distName, avatar } from '../core/dict.js';
import { pageHead, emptyState, errorBox, skeletonRows, createPage } from '../ui/kit.js';
import { icon } from '../ui/icons.js';
import { mountVTable } from '../ui/vtable.js';
import { openResident, route } from '../core/router.js';
import { openGod } from '../ui/god.js';
import { byText, rowsOf, filter, picker } from './people-search.js';
import { MAX_LISTS, scope, shelf, validName } from './people-shelf.js';
import { mountFollow } from './people-follow.js';

const css = document.createElement('link');
css.rel = 'stylesheet';
css.href = new URL('../css/people-list.css', import.meta.url);
document.head.append(css);

const AGES = [['', 'Любой возраст'], ['0-17', 'Дети до 18'], ['18-200', 'Взрослые 18+'],
  ['0-24', 'до 25'], ['25-39', '25–39'], ['40-59', '40–59'], ['60-200', '60 и старше']];
const STATUS = [['all', 'Все жители'], ['alive', 'Живые'], ['dead', 'Умершие'], ['watch', '★ Подписки'],
  ['has_plans', 'Есть планы'], ['has_promises', 'Дали обещание'], ['has_projects', 'Общие проекты'],
  ['has_drafts', 'Готовые черновики'], ...societyFilters];
const KINDS = [['', 'Любая работа'], ['custom', 'Вне справочника'], ['part_time', 'Неполный день'],
  ['staff', 'Есть работодатель'], ['owner', 'Владеет фирмой']];
const SORTS = [['nw', 'Капитал'], ['name', 'Имя'], ['age', 'Возраст'], ['city', 'Город'],
  ['followers', 'Подписчики'], ['mood', 'Настроение'], ['ties', 'Связи'], ['status', 'Статус']];
const CLEAR = { q: '', city: '', prof: '', status: 'all', age: '', kind: '', group: '' };
const moodColor = m => `hsl(${Math.round(Math.max(0, Math.min(100, m)) * 1.54)} 58% 68%)`;
const options = items => items.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('');
const known = (items, k) => items.some(([v]) => k === v);
const personTag = x => `${x.r.observed ? '★ ' : ''}№${x.id}`;
const address = x => esc(x.cityRu) + (x.city === 'kyiv' && x.district ? ' · ' + esc(distName(x.district)) : '');

export default function mount(host) {
  const page = createPage(host, { fill: true });
  const $ = s => host.querySelector(s);
  const picked = new Set();
  const follow = mountFollow(page);
  let F, id, lists, draw, all = [], shown = [], max, vt, cardsN = 60, returning;
  const member = () => lists.lists.find(g => g.label === F.group);

  function save() {
    // Legacy links from Scene and Planet use peopleFilters and must start
    // outside a group. Keep extra filters on this history entry, not in links.
    const { group, kind, ...common } = F;
    // Scene/Planet explicitly set q, age, city and prof via {...peopleFilters, ...}.
    // Keep our last snapshot nested so such links override an old owner's filters.
    ls.set('peopleFilters', { status:F.status, sort:F.sort, view:F.view, owner:id, last:common });
    const state = history.state?.people54;
    if (route.page === 'people' && !route.r && !route.c && id &&
        (state?.id !== id || state.kind !== kind || state.group !== group)) {
      try {
        history.replaceState({ ...history.state, people54: { id, kind, group } }, '');
      } catch { /* browser may throttle replaceState while typing */ }
    }
  }

  function initial() {
    const saved = ls.get('peopleFilters', {}) || {};
    const previous = Object.hasOwn(saved, 'q') || !saved.last ? saved :
      saved.owner === id ? saved.last : {};
    const f = { ...CLEAR, sort: { key: 'nw', dir: -1 }, view: innerWidth <= 720 ? 'cards' : 'table' };
    if (typeof previous === 'object' && previous) {
      for (const k of ['q', 'city', 'prof']) if (typeof previous[k] === 'string') f[k] = previous[k];
      if (known(AGES, previous.age)) f.age = previous.age;
      if (known(STATUS, previous.status)) f.status = previous.status;
      if (['cards', 'table'].includes(previous.view)) f.view = previous.view;
      if (known(SORTS, previous.sort?.key) && [1,-1].includes(previous.sort.dir)) f.sort = previous.sort;
    }
    const local = history.state?.people54;
    if (id && local?.id === id) {
      if (known(KINDS, local.kind)) f.kind = local.kind;
      if (lists.lists.some(g => g.label === local.group)) f.group = local.group;
    }
    return f;
  }

  function pin(x) {
    if (lists.error) return '';
    return `<label class="people-pin" title="Добавить в выборку"><input type="checkbox" data-pp-pin="${x.id}"
      aria-label="Выбрать: ${esc(x.name)}, №${x.id}" ${picked.has(x.id) ? 'checked' : ''}></label>`;
  }

  const columns = [
    { key: 'name', label: 'Человек', width: '28%', render: x => `<div class="name-cell" data-pp-id="${x.id}">
        ${pin(x)}${avatar(x.name, 32, x.alive, true)}<div>
        <b title="${esc(x.name)} · ${address(x)} · ${esc(x.profRu)} · ${x.age}">${esc(x.name)}</b>
        <small><span>${personTag(x)}</span> · ${esc(x.profRu)}</small></div></div>` },
    { key: 'age', label: 'Возраст', width: 98, align: 'r', render: x => `<span class="num">${x.age}</span>` },
    { key: 'city', label: 'Город', width: '13%', render: x => `<span>${esc(x.cityRu)}</span>${x.city === 'kyiv' && x.district ? `<small class="dim" style="display:block;font-size:11px">${esc(distName(x.district))}</small>` : ''}` },
    { key: 'nw', label: 'Капитал', width: 150, align: 'r', render: x => `<span class="nw-cell"><b class="num" style="font-weight:550">${uahc(x.nw)}</b><i><em style="width:${Math.max(1.5, x.nw / max * 100).toFixed(1)}%"></em></i></span>` },
    { key: 'mood', label: 'Настроение', width: 150, render: x => `<span class="mood-cell"><span class="meter" style="--v:${x.mood};--c:${moodColor(x.mood)}"><i></i></span><b class="num">${Math.round(x.mood)}</b></span>` },
    { key: 'followers', label: 'Подписчики', width: 136, align: 'r', render: x => `<span class="num">${nf(x.followers)}</span>` },
    { key: 'ties', label: 'Связи', width: 92, align: 'r', render: x => `<span class="num">${nf(x.ties)}</span>` },
    { key: 'status', label: 'Статус', width: 104, align: 'c', render: x => `<span class="chip ${x.alive ? 'pos' : ''}">${x.alive ? lifeTerms(x.r).alive : lifeTerms(x.r).dead}</span>` },
  ];
  // mountVTable re-sorts on every refresh. Supply the ordinal of our already
  // ranked view so its sort arrows work without discarding match priority.
  for (const c of columns) c.sort = x => x.order * F.sort.dir;

  function card(x) {
    return `<div class="people-item">${pin(x)}<button class="card hover pcard${x.alive ? '' : ' dead'}"
        data-card="${x.id}" data-pp-id="${x.id}">
      <div class="top">${avatar(x.name, 44, x.alive, true)}<div class="grow"><b class="ellipsis" title="${esc(x.name)}">${esc(x.name)}</b>
        <small>${personTag(x)} · ${x.age} · ${x.alive ? lifeTerms(x.r).alive : lifeTerms(x.r).dead}</small></div></div>
      <div class="people-job">${esc(x.profRu)}</div>
      <div class="nums"><div><small>Капитал</small><b class="num gold">${uahc(x.nw)}</b></div><div class="right"><small>Подписчики</small><b class="num">${nf(x.followers)}</b></div></div>
      <div class="mood-cell" style="width:100%"><span class="meter" style="--v:${x.mood};--c:${moodColor(x.mood)}"><i></i></span><b class="num">${Math.round(x.mood)}</b></div>
      <div class="dim" style="font-size:12px">${icon('pin')} ${address(x)}</div></button></div>`;
  }

  function shell() {
    host.innerHTML = `<div class="page fit wide people-list">
      <div class="people-tools">
      ${pageHead('Жители', `<span id="pp-sub" aria-live="polite"></span><button type="button" id="play-reset"
        aria-label="Сбросить фильтры жителей" hidden>Сбросить фильтры</button>`,
        `<div id="pp-quick" role="group" aria-label="Быстрые фильтры">
        <button class="btn" data-status="watch">${icon('star')}Подписки</button>
        <button class="btn" data-status="has_promises">Дали обещание</button>
        <button class="btn" data-status="has_projects">Общие проекты</button>
        <button class="btn" data-status="has_plans">Есть планы</button>
        </div><button class="btn" id="pp-god">${icon('bolt')}Режим Бога…</button>`)}
      <div class="filters">
        <div class="search-box">${icon('search')}<input class="input" data-local-search id="pp-q" aria-label="Поиск жителей"
          placeholder="Имя, №, занятие, город…  /" autocomplete="off" maxlength="160" aria-describedby="pp-about"></div>
        <select class="select" id="pp-city" aria-label="Город"></select>
        <select class="select" id="pp-prof" aria-label="Профессия"></select>
        <select class="select" id="pp-age" aria-label="Возраст">${options(AGES)}</select>
        <select class="select" id="pp-status" aria-label="Статус и дела">${options(STATUS)}</select>
        <select class="select" id="pp-kind" aria-label="Тип работы">${options(KINDS)}</select>
        <select class="select" id="pp-sort" aria-label="Сортировка">${options(SORTS)}</select>
        <div class="seg" id="pp-view">
          <button data-v="table" data-tip="Таблица" aria-label="Таблица">${icon('list')}</button>
          <button data-v="cards" data-tip="Карточки" aria-label="Карточки">${icon('grid')}</button>
        </div>
      </div>
      <div class="people-actions">
        <button class="btn" id="pp-random">${icon('sparkle')}Показать кого-нибудь</button>
        <select class="select" id="pp-group" aria-label="Мои подборки"></select>
        <button class="btn" id="pp-delete" hidden>Удалить подборку</button>
        <button class="btn" id="pp-save"></button>
        <button class="btn ghost" id="pp-unpick" hidden>Снять выбор</button>
      </div>
      <div id="pp-about">Поиск по имени, номеру, городу и занятию. Биографии и намерения не учитываются.</div>
      <div id="pp-note" role="status"></div>
      <div id="pp-result" aria-live="polite" hidden></div>
      </div>
      <div id="pp-body"></div>
      <dialog class="people-dialog" aria-labelledby="pp-title">
        <form><h2 id="pp-title"></h2><p id="pp-explain"></p>
          <input class="input" id="pp-label" aria-label="Название подборки" placeholder="Название подборки" maxlength="48" autocomplete="off">
          <p id="pp-error" role="alert"></p>
          <div class="people-actions"><button type="button" id="pp-cancel" class="btn">Отмена</button>
          <button type="submit" class="btn primary" id="pp-ok"></button></div>
        </form>
      </dialog>
    </div>`;
    follow.attach($('#pp-group'));
    const dialog = $('.people-dialog');
    dialog.onkeydown = e => e.stopPropagation();
    $('#pp-cancel').onclick = () => dialog.close();
    $('#pp-q').oninput = e => { F.q = e.target.value; change(); };
    $('#pp-q').onkeydown = e => {
      if (e.key === 'Enter' && !e.isComposing && shown.length) {
        e.preventDefault();
        $('#pp-body tr.clickable, #pp-body [data-card]')?.focus();
      }
    };
    $('#pp-quick').onclick = e => {
      const b = e.target.closest('[data-status]');
      if (b) { F.status = F.status === b.dataset.status ? 'all' : b.dataset.status; change(); }
    };
    $('#play-reset').onclick = () => { Object.assign(F, CLEAR); change(); $('#pp-q').focus(); };
    for (const k of ['city','prof','age','status','kind']) {
      $('#pp-' + k).onchange = e => { F[k] = e.target.value; change(); };
    }
    $('#pp-view').onclick = e => {
      const view = e.target.closest('[data-v]')?.dataset.v;
      if (view) { F.view = view; change(); }
    };
    $('#pp-sort').onchange = e => {
      const key = e.target.value;
      F.sort = { key, dir: ['name','city'].includes(key) ? 1 : -1 };
      change();
    };
    $('#pp-god').onclick = () => openGod({});
    $('#pp-group').onchange = e => { Object.assign(F, CLEAR, { group:e.target.value }); change(); };
    $('#pp-save').onclick = () => edit(false);
    $('#pp-delete').onclick = () => edit(true);
    $('#pp-unpick').onclick = () => { picked.clear(); body(); $('#pp-save').focus(); };
    $('#pp-random').onclick = surprise;
    $('#pp-body').onchange = e => {
      const n = +e.target.dataset.ppPin;
      if (!n) return;
      if (e.target.checked) picked.add(n); else picked.delete(n);
      selection();
    };
    $('#pp-body').onclick = e => {
      if (e.target.closest('#pp-reset')) $('#play-reset').click();
      const button = e.target.closest('[data-card]');
      if (button) visit(+button.dataset.card, button);
      if (e.target.closest('#pp-more')) {
        const next = shown[cardsN];
        cardsN += 60;
        body();
        if (next) $(`[data-card="${next.id}"]`)?.focus();
      }
    };
  }

  function change() {
    save();
    $('#pp-result').hidden = true;
    body(true);
  }

  function selection() {
    const saveBtn = $('#pp-save');
    saveBtn.disabled = !!lists.error || !(picked.size || shown.length);
    saveBtn.textContent = picked.size ? `Сохранить выбор · ${nf(picked.size)}` : `Сохранить список · ${nf(shown.length)}`;
    $('#pp-unpick').hidden = !picked.size;
    $('#pp-delete').hidden = !member();
    follow.sync(id, picked, member(), shown);
  }

  function groups() {
    $('#pp-group').innerHTML = options([['', 'Мои подборки' + (lists.lists.length ? ' · ' + lists.lists.length : '')],
      ...lists.lists.map(g => [g.label, g.label + ' · ' + nf(g.ids.length)])]);
    $('#pp-group').disabled = !!lists.error;
  }

  function edit(remove) {
    const dialog = $('.people-dialog'), input = $('#pp-label'), error = $('#pp-error');
    const current = member(), original = lists;
    const ids = picked.size ? [...picked] : shown.map(x => x.id);
    $('#pp-title').textContent = remove ? 'Удалить подборку?' : 'Новая подборка';
    $('#pp-explain').textContent = remove
      ? `«${current.label}» исчезнет из этого браузера. Жители и подписки останутся.`
      : `${picked.size ? 'Выбрано вручную' : 'Все найденные'}: ${nf(ids.length)}. Состав сохранится в этом браузере для этого мира, даже при смене работы. Подписки не изменятся.`;
    input.hidden = remove;
    input.value = '';
    error.textContent = '';
    $('#pp-ok').textContent = remove ? 'Удалить' : 'Сохранить';
    dialog.querySelector('form').onsubmit = e => {
      e.preventDefault();
      if (original !== lists || scope(R.world.value) !== id) {
        error.textContent = 'Мир или подборки изменились. Откройте окно заново.';
        return;
      }
      const label = input.value.trim();
      if (!remove) {
        if (!validName(label)) error.textContent = 'Укажите название до 48 знаков.';
        else if (lists.lists.some(g => g.label === label)) error.textContent = 'Это название уже занято.';
        else if (lists.lists.length >= MAX_LISTS) error.textContent = `Уже есть ${MAX_LISTS} подборки. Сначала удалите одну.`;
        else error.textContent = '';
        if (error.textContent) { input.focus(); return; }
      }
      const next = remove ? lists.lists.filter(g => g !== current) : [...lists.lists, { label, ids }];
      error.textContent = lists.write(next);
      if (error.textContent) return;
      dialog.close();
      if (!remove) picked.clear();
      else follow.deleted(id, current);
      Object.assign(F, CLEAR, { group: remove ? '' : label });
      groups();
      change();
      $('#pp-group').focus();
    };
    dialog.showModal();
    if (remove) $('#pp-cancel').focus(); else input.focus();
  }

  function surprise() {
    const result = $('#pp-result'), choice = draw(shown);
    result.hidden = false;
    if (!choice) {
      result.textContent = 'В этом списке нет живых жителей. Измените фильтры.';
      return;
    }
    const { selected:x, total, eligible } = choice;
    result.innerHTML = `<button class="btn" id="pp-visit">${esc(x.name)} · №${x.id} →</button>
      <span>${address(x)} · ${x.age} · ${esc(x.profRu)}</span>
      <small>${total === 1 ? 'Единственный живой в списке.' :
        `Случайный выбор из ${nf(eligible)}. Живых: ${nf(total)}. Без повторов до конца круга.`}
      Капитал и популярность не влияют.</small>`;
    $('#pp-visit').onclick = () => openResident(x.id);
    result.scrollIntoView({ block:'nearest' });
  }

  const port = () => $('#pp-tbl, .cards-scroll');
  // mountVTable replaces tbody when Tab scrolls beyond the visible window.
  // Preserve the keyboard target only if the same ID is still rendered and
  // nothing else (including the drawer) has claimed focus.
  let focused;
  page.on(document, 'focusin', ({ target }) => {
    const row = target.closest('#pp-tbl tr.clickable');
    focused = row && {
      target, person: row.querySelector('[data-pp-id]').dataset.ppId,
      checkbox: target.matches('[data-pp-pin]'),
    };
  });
  const repaint = new MutationObserver(() => {
    if (!focused || focused.target.isConnected) return;
    const { person, checkbox } = focused;
    focused = null;
    if (document.activeElement !== document.body || route.r || route.c) return;
    const cell = $(`#pp-tbl [data-pp-id="${person}"]`);
    const target = checkbox ? cell?.querySelector('[data-pp-pin]') : cell?.closest('tr');
    if (target) { target.tabIndex = 0; target.focus({ preventScroll:true }); }
  });
  repaint.observe(host, { childList:true, subtree:true });
  page.cleanup(() => repaint.disconnect());

  function visit(person, element) {
    returning = { person, top: element.getBoundingClientRect().top - port().getBoundingClientRect().top };
    element.focus({ preventScroll:true });
    openResident(person);
  }

  // A turn can rebuild the virtual window or move the selected ID to a different
  // page of cards while the dossier is open. Restore identity, not the old index.
  function restore() {
    if (!returning || !port()) return;
    const { person, top } = returning;
    returning = null;
    const index = shown.findIndex(x => x.id === person);
    if (index === -1) { $('#pp-q').focus(); return; }
    const row = () => $(`[data-pp-id="${person}"]`)?.closest('tr,[data-card]');
    if (!row() && vt) {
      const h = parseFloat(getComputedStyle(document.body).getPropertyValue('--row-h')) || 48;
      port().scrollTop = Math.max(0, index * h - top);
      vt.refresh();
    } else if (!row()) {
      cardsN = Math.ceil((index + 1) / 60) * 60;
      body();
    }
    const target = row();
    if (!target) return;
    port().scrollTop += target.getBoundingClientRect().top - port().getBoundingClientRect().top - top;
    // Freeze the final virtual window before giving it focus. Otherwise the
    // pending scroll handler can replace this row on the next animation frame.
    if (vt) vt.refresh();
    const fresh = row();
    if (fresh) {
      // Desktop decorates rows in a later MutationObserver callback.
      fresh.tabIndex = 0;
      fresh.focus({ preventScroll:true });
    }
  }

  function choices() {
    for (const [k, title] of [['city', 'Все города'], ['prof', 'Все профессии']]) {
      const items = new Map();
      for (const x of all) if (x[k]) items.set(x[k], x[k + 'Ru']);
      if (F[k] && !items.has(F[k])) items.set(F[k], F[k] + ' · больше нет');
      $('#pp-' + k).innerHTML = options([['', title], ...[...items].sort((a,b) => byText(a[1], b[1]))]);
    }
  }

  function body(reset = false) {
    const el = $('#pp-body');
    const group = member(), ids = group && new Set(group.ids);
    shown = filter(all, F, ids);
    shown.forEach((x,i) => { x.order = i; });
    if (reset) {
      cardsN = 60;
      if (port()) port().scrollTop = 0;
    }
    for (const k of Object.keys(CLEAR)) {
      const input = $('#pp-' + k);
      if (input.value !== F[k]) input.value = F[k];
    }
    const filtered = Object.keys(CLEAR).some(k => F[k] !== CLEAR[k]);
    $('#play-reset').hidden = !filtered;
    $('#pp-sub').textContent = filtered
      ? `Найдено ${nf(shown.length)} из ${nf(all.length)} · живых ${nf(shown.filter(x => x.alive).length)}`
      : `${count(all.length, 'человек', 'человека', 'человек')} в мире`;
    for (const button of host.querySelectorAll('#pp-quick [data-status]')) {
      const k = button.dataset.status, active = k === F.status;
      button.hidden = !active && k !== 'watch' && !all.some(x => x.alive && x.r[k]);
      button.classList.toggle('on', active);
      button.setAttribute('aria-pressed', String(active));
    }
    for (const button of host.querySelectorAll('#pp-view button')) {
      const active = button.dataset.v === F.view;
      button.classList.toggle('on', active);
      button.setAttribute('aria-pressed', String(active));
    }
    $('#pp-sort').hidden = F.view !== 'cards';
    $('#pp-sort').value = F.sort.key;
    const missing = group && group.ids.length - all.filter(x => ids.has(x.id)).length;
    $('#pp-note').textContent = [lists.error, R.world.error && 'Не удалось обновить данные. Показан прошлый снимок.',
      all.length !== (R.world.value.residents || []).length && 'Записи без уникального номера пропущены.',
      missing && `В снимке отсутствуют: ${missing}. Состав подборки не изменён.`,
      F.kind === 'part_time' && 'График виден только у части жителей.',
      F.kind === 'custom' && 'Показаны названия вне встроенного справочника.'].filter(Boolean).join(' ');
    selection();
    if (!shown.length) {
      vt?.destroy();
      vt = null;
      const waiting = F.status === 'watch' && !all.some(x => x.r.observed);
      el.innerHTML = `<div class="cards-scroll">` + emptyState(waiting ? 'star' : 'people',
        waiting ? 'Пока нет подписок' : all.length ? 'Никого не нашли' : 'В мире пока нет жителей',
        waiting ? 'Откройте досье жителя и включите наблюдение.' : 'Измените запрос или сбросьте фильтры.',
        filtered ? '<button class="btn" id="pp-reset">Сбросить фильтры</button>' : '') + '</div>';
    } else if (F.view === 'table') {
      if (!vt) {
        el.innerHTML = '<div id="pp-tbl"></div>';
        vt = mountVTable($('#pp-tbl'), {
          columns, rows: shown, sort: F.sort,
          onRow(x,e) { if (!e.target.closest('.people-pin')) visit(x.id, e.target.closest('tr')); },
          onSort(s) { F.sort = s; change(); },
        });
      } else vt.setRows(shown);
    } else {
      vt?.destroy();
      vt = null;
      const top = port()?.scrollTop || 0;
      el.innerHTML = `<div class="cards-scroll"><div class="pcards">${shown.slice(0,cardsN).map(card).join('')}</div>
        ${shown.length > cardsN ? `<div class="load-more"><button class="btn" id="pp-more">Показать ещё ${Math.min(60, shown.length - cardsN)} из ${nf(shown.length - cardsN)}</button></div>` : ''}</div>`;
      port().scrollTop = top;
    }
  }

  page.cleanup(bus.on('route', ({ route }) => {
    if (route.page === 'people' && !route.r && !route.c && returning) requestAnimationFrame(restore);
  }));
  page.cleanup(() => { vt?.destroy(); returning = null; });
  page.on(window, 'storage', e => {
    if (!lists?.key || (e.key && e.key !== lists.key) || !$('#pp-body')) return;
    lists = shelf(id);
    if (!member()) F.group = '';
    groups();
    change();
  });
  page.watch([R.world], () => {
    const w = R.world.value;
    if (!w) {
      follow.close();
      vt?.destroy();
      vt = null;
      host.innerHTML = `<div class="page">${pageHead('Жители', 'Загружаю…')}${R.world.error ? errorBox(R.world, 'список жителей') : skeletonRows(10)}</div>`;
      return;
    }
    if (!$('#pp-body') || scope(w) !== id) {
      vt?.destroy();
      vt = null;
      returning = null;
      picked.clear();
      id = scope(w);
      lists = shelf(id);
      F = initial();
      draw = picker(Math.random, id);
      cardsN = 60;
      shell();
      groups();
    }
    all = rowsOf(w);
    max = all.reduce((m,x) => Math.max(m,x.nw), 1);
    $('#pp-result').hidden = true;
    choices();
    body();
  });
  R.world.ensure();
  return page;
}
