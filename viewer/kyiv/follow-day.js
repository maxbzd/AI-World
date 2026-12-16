import { icon } from '../app/ui/icons.js';
import { galleryPage, galleryPageSize } from './addresses.js';
import { cityKey, zonesFor } from './venues.js';
import { cityName, distName } from '../app/core/dict.js';
import { anchor, limit, residents, revision, readJournal } from './follow-events.js';
import { districtCamera } from './follow-camera.js';

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

export function openDay({ host, idx, city, fly, turn, api }) {
  const container = host.closest('#world-host');
  const visible = () => host.isConnected && !host.hidden && container?.classList.contains('on');
  if (!visible() || document.querySelector('#follow') || document.body.matches('.indoors,.clean')) return;

  const panel = element('section', null, 'glass');
  panel.id = 'follow';
  panel.setAttribute('aria-label', 'День жителя');
  panel.innerHTML = `
    <div class="fd-head"><strong>День жителя</strong>
      <button id="follow-exit" title="Вернуть свободную камеру · Esc">Свободная камера ×</button></div>
    <div id="follow-picker">
      <input type="search" id="follow-search" aria-label="Имя или номер жителя"
             placeholder="Имя или № жителя" autocomplete="off">
      <div id="follow-people"></div>
      <div id="follow-pages"><button id="follow-less">Раньше</button>
        <small></small><button id="follow-more">Дальше</button></div>
    </div>
    <div id="follow-story" hidden>
      <div class="fd-head"><b id="follow-who"></b><button id="follow-change">Сменить</button></div>
      <div class="fd-head"><select id="follow-date" aria-label="День событий"></select>
        <small id="follow-count"></small>
        <button id="follow-fold" aria-controls="follow-list">Свернуть</button></div>
      <div id="follow-list" aria-label="События по времени"></div>
      <div id="follow-caption" aria-live="polite"></div>
      <div class="fd-head" id="follow-controls">
        <button id="follow-back" aria-label="Предыдущий кадр">‹</button>
        <button id="follow-play" aria-pressed="false">Показать день</button>
        <button id="follow-next" aria-label="Следующий кадр">›</button>
      </div>
      <small>${api.renderer === '2d' ? 'На схеме показаны районы, не маршруты и не точные адреса.' : 'Показаны районы, не визиты. Часы вверху задают свет, а не время события.'}</small>
    </div>
    <small id="follow-state" role="status"></small>
    <button id="follow-retry" hidden>Обновить</button>`;

  const sheet = element('link');
  sheet.rel = 'stylesheet';
  sheet.href = new URL('./follow-day.css', import.meta.url);
  document.head.append(sheet);
  document.body.append(panel);
  document.body.classList.add('following');
  const find = (s) => panel.querySelector(s);
  const picker = find('#follow-picker'), search = find('#follow-search'), people = find('#follow-people'),
    story = find('#follow-story'), dates = find('#follow-date'), list = find('#follow-list'),
    caption = find('#follow-caption'), play = find('#follow-play'), status = find('#follow-state');
  const lifetime = new AbortController();
  const listen = (target, type, fn, capture = false) =>
    target.addEventListener(type, fn, { signal: lifetime.signal, capture });
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  const camera = districtCamera({ fly, turn, api,
    reduced: () => api.renderer === '2d' || media.matches || document.documentElement.classList.contains('still'),
    veil: on => document.body.classList.toggle('follow-veil', on),
    failed() { pause(); caption.textContent = 'Район не загрузился. Попробуйте другой кадр.'; }
  });
  let session, version, rows, journal, actor, steps, index, page, timer, playing = false;

  function pause() {
    // Manual panning and wheel input can arrive every frame. An idle panel must
    // not rebuild controls, invalidate layout or restart transitions.
    if (!playing && !panel.hasAttribute('data-moving')) return;
    clearTimeout(timer);
    camera.stop();
    playing = false;
    play.textContent = 'Показать день';
    play.setAttribute('aria-pressed', 'false');
    panel.removeAttribute('data-moving');
  }
  function close() {
    pause();
    session?.abort();
    lifetime.abort();
    observer.disconnect();
    document.body.classList.remove('following');
    sheet.remove();
    panel.remove();
  }
  function exit() {
    close();
    document.querySelector('#camera').focus({ preventScroll: true });
  }

  // Do not follow changes in the background. An altered snapshot invalidates the whole projection.
  const observer = new MutationObserver(() => {
    if (!visible() || document.body.matches('.indoors,.clean')) close();
  });
  observer.observe(document.body, { attributes: true, attributeFilter: ['class'] });
  observer.observe(host, { attributes: true, attributeFilter: ['hidden'] });
  observer.observe(container, { attributes: true, attributeFilter: ['class'], childList: true });
  listen(host, 'cityworld', () => {
    if (revision(host.cityWorld.snapshot) !== version) {
      session?.abort();
      pause();
      picker.hidden = story.hidden = true;
      status.textContent = 'Мир изменился. Выберите жителя заново.';
      find('#follow-retry').hidden = false;
    }
  });
  listen(window, 'pagehide', close);
  listen(document, 'visibilitychange', () => { if (document.hidden) pause(); });
  listen(window, 'aiw:reduce-motion', pause);
  listen(media, 'change', pause);
  listen(document, 'keydown', (e) => {
    if (e.key === 'Escape') exit();
    else if (e.target === search || e.target === dates) e.stopPropagation();
    else if (e.code === 'KeyH' || e.code === 'KeyM') close();
  }, true);
  listen(document, 'click', (e) => {
    // In 2D the camera button is also the opener. Do not close and
    // immediately re-open the same journal (or re-read all the events).
    if (api.renderer === '2d' && e.target.closest('#camera')) {
      e.stopPropagation();
      return exit();
    }
    if (e.target.closest('#inside,#atlas,#weather,#sights,#prev,#next,#camera,#views,#results')) close();
    else if (e.target.closest('#zoom')) pause();
  }, true);
  listen(document.querySelector('#city'), 'webglcontextlost', pause);
  listen(document.querySelector('#city'), 'pointerdown', pause, true);
  listen(document.querySelector('#city'), 'wheel', pause, true);
  listen(document.querySelector('#search'), 'focus', close);
  find('#follow-exit').onclick = exit;

  function renderPeople() {
    const result = galleryPage(rows, search.value, page);
    page = result.page;
    people.replaceChildren();
    for (const r of result.rows) {
      const choice = element('button');
      choice.dataset.resident = r.id;
      choice.append(element('span', (r.name || 'Житель') + ' · №' + r.id),
        element('small', distName(r.district)));
      choice.onclick = () => select(r);
      people.append(choice);
    }
    if (!result.total) people.append(element('small', rows.length ? 'Совпадений нет' : 'Нет жителей с подтверждённым городом'));
    find('#follow-pages').hidden = result.total <= galleryPageSize;
    find('#follow-pages small').textContent = (page+1) + ' / ' + Math.ceil(result.total/galleryPageSize);
    find('#follow-less').disabled = !page;
    find('#follow-more').disabled = (page+1) * galleryPageSize >= result.total;
  }
  function choose() {
    pause();
    actor = null;
    picker.hidden = false;
    story.hidden = true;
    search.value = '';
    panel.scrollTop = 0;
    page = 0;
    renderPeople();
    search.focus({ preventScroll: true });
  }

  function select(r) {
    pause();
    actor = r;
    picker.hidden = true;
    story.hidden = false;
    panel.scrollTop = 0;
    find('#follow-who').textContent = (r.name || 'Житель') + ' · №' + r.id;
    dates.replaceChildren();
    const days = [...(journal?.days.get(r.id)?.keys() || [])].sort().reverse();
    const today = host.cityWorld.snapshot.date;
    if (typeof today === 'string' && !days.includes(today)) days.push(today);
    for (const date of days) dates.add(new Option(date.split('-').reverse().join('.'), date));
    renderDay();
    dates.focus({ preventScroll: true });
  }

  function renderDay() {
    pause();
    fold(false);
    const entries = journal?.days.get(actor.id)?.get(dates.value) || [];
    const home = { title: 'Район жилья сейчас', place: actor, context: 'Район жилья сейчас' };
    steps = [home, ...entries].map((row) => ({ ...row, target: row.place && anchor(idx, city, row.place) }));
    list.replaceChildren();
    for (const [n, row] of steps.entries()) {
      const b = row.button = element('button');
      if (n) b.dataset.seq = row.seq;
      else b.dataset.home = '';
      const hour = row.time || 'Дом';
      if (row.time >= '18:00') b.classList.add('fd-evening');
      const title = row.title;
      b.append(element('time', hour), element('span', title));
      if (row.target) {
        const district = element('small', row.target.name);
        const pin = element('i');
        pin.innerHTML = icon('pin');
        district.prepend(pin);
        b.append(district);
        b.title = 'Показать район: ' + row.target.name;
      }
      b.onclick = () => { pause(); show(n); };
      list.append(b);
    }
    if (!entries.length) list.append(element('small', 'Нет записей о занятиях. Где прошёл день, неизвестно.'));
    else if (!entries.some(e => e.time >= '18:00')) list.append(element('small', 'Вечер · нет записей после 18:00'));
    play.disabled = !entries.length;
    index = 0;
    mark();
    list.scrollTop = 0;
  }

  function fold(compact) {
    list.hidden = compact;
    const toggle = find('#follow-fold');
    toggle.textContent = compact ? 'Раскрыть' : 'Свернуть';
    toggle.setAttribute('aria-expanded', !compact);
  }

  function mark() {
    const current = steps[index];
    for (const row of steps) row.button.setAttribute('aria-current', row === current ? 'step' : 'false');
    find('#follow-count').textContent = (index + 1) + ' из ' + steps.length;
    find('#follow-back').disabled = !index;
    find('#follow-next').disabled = index >= steps.length-1;
    const phase = current.time >= '18:00' ? 'Вечер' : current.time >= '12:00' ? 'День'
      : current.time >= '06:00' ? 'Утро' : 'Ночь';
    const when = current.time ? phase + ' ' + current.time + ' · №' + current.seq : 'Дом сейчас';
    let where = 'Место не указано';
    if (current.target) where = current.context + ': ' + current.target.name;
    else if (current.place) {
      const other = cityKey(current.place.city);
      where = 'Район не подтверждён';
      if (other && other !== city)
        where = cityName(current.place.city) + (zonesFor(other) ? ' · другой город' : ' · нет 3D-модели');
      else if (other && !current.place.district && current.time)
        where = 'Известен только город';
    }
    const title = list.hidden && current.time ? current.title + ' · ' : '';
    caption.textContent = (current.time ? when + ' · ' : '') + title + where;
  }

  function show(n) {
    if (n < 0 || n >= steps.length) return pause();
    index = n;
    mark();
    const { button, target } = steps[index];
    if (!list.hidden) button.scrollIntoView({ block: 'nearest', behavior: 'instant' });
    if (target) panel.dataset.moving = 'true';
    camera.show(target, () => {
      panel.removeAttribute('data-moving');
      if (!playing) return;
      if (index === steps.length-1) pause();
      else timer = setTimeout(() => show(index+1), 3200);
    });
  }

  async function load() {
    pause();
    session?.abort();
    const request = new AbortController();
    session = request;
    const { signal } = request;
    const world = host.cityWorld.snapshot;
    version = revision(world);
    journal = null;
    picker.hidden = story.hidden = find('#follow-retry').hidden = true;
    if (!version) {
      status.textContent = 'Нет данных мира. Откройте сохранение.';
      find('#follow-retry').hidden = false;
      return;
    }
    rows = residents(world, city);
    status.textContent = 'Загрузка журнала событий…';
    const timeout = setTimeout(() => request.abort('timeout'), 20000);
    try {
      const result = await readJournal(world, signal);
      if (signal.aborted) return;
      journal = result;
      const partial = result.partial ? 'Только последние ' + limit + ' записей мира.' : '';
      status.textContent = partial + (result.skipped ? ' Пропущены неполные записи.' : '');
    } catch {
      if (signal.aborted && signal.reason !== 'timeout') return;
      status.textContent = 'Журнал недоступен или изменился. Показано только жильё сейчас.';
      find('#follow-retry').hidden = false;
    } finally {
      clearTimeout(timeout);
    }
    choose();
  }

  search.oninput = () => { page = 0; renderPeople(); };
  find('#follow-less').onclick = () => { page--; renderPeople(); };
  find('#follow-more').onclick = () => { page++; renderPeople(); };
  find('#follow-change').onclick = choose;
  find('#follow-retry').onclick = load;
  dates.onchange = renderDay;
  find('#follow-fold').onclick = () => {
    fold(!list.hidden);
    mark();
    if (!list.hidden) steps[index].button.scrollIntoView({ block: 'nearest', behavior: 'instant' });
  };
  find('#follow-back').onclick = () => { pause(); show(index-1); };
  find('#follow-next').onclick = () => { pause(); show(index+1); };
  play.onclick = () => {
    if (playing) return pause();
    if (innerWidth < 600 || innerHeight < 450) fold(true);
    playing = true;
    play.textContent = 'Пауза';
    play.setAttribute('aria-pressed', 'true');
    show(index === steps.length-1 ? 0 : index);
  };
  load();
}
