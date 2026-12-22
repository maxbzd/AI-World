// 3D-город: при возвращении к той же модели сохраняем кадр и положение камеры.
import { esc, ls } from '../core/util.js';
import { cityName } from '../core/dict.js';
import { openCompany, openResident, route, setParams, href } from '../core/router.js';
import { bus, R } from '../core/store.js';
import { icon } from '../ui/icons.js';
import { readModels, resolveModel, frameUrl, planetId } from '../core/city-route.js';

let built = false;
let frame, catalogue, error = false;

function calendar() {
  const portal = document.getElementById('wd-civic'); if (portal) portal.hidden = R.world.value?.civic_enabled !== true;
  if (!frame) return;
  frame.dispatchEvent(new CustomEvent('cityworld'));
  const date = R.world.value?.date;
  if (date && frame.dataset.worldDate !== date) frame.dataset.worldDate = date;
}

export default function mount() {
  const host = document.getElementById('world-host');
  if (!built) {
    host.innerHTML = `<div class="world-bar"><span class="lbl">Город</span><div class="seg" id="wd-cities"></div>
      <span class="grow"></span><a class="btn sm" id="wd-civic" href="/civic.html" hidden>Городской портал</a><a class="btn sm" id="wd-planet">К планете</a>
      <a class="btn sm" id="wd-open" target="_blank" rel="noopener" hidden>${icon('external')}Открыть</a></div>
      <div class="empty" role="status" id="wd-status"></div>`;
    R.world.subscribe(calendar);
    calendar();
    built = true;
  }
  const choices = host.querySelector('#wd-cities'), message = host.querySelector('#wd-status');
  const external = host.querySelector('#wd-open'), planet = host.querySelector('#wd-planet');
  let active = true;
  R.world.ensure();

  function show() {
    if (!active || route.page !== 'world') return;
    const requested = route.params.city;
    const chosen = catalogue && resolveModel(catalogue, requested, ls.get('worldCity', null));
    const place = planetId(chosen?.id ?? requested);
    planet.href = href('planet', { params: place ? {city: place} : {} });
    if (!chosen) {
      if (frame) frame.hidden = true;
      external.hidden = true;
      external.removeAttribute('href');
      message.hidden = false;
      message.innerHTML = error
        ? '<h4>Не удалось загрузить список моделей</h4><button class="btn" id="wd-retry">Повторить</button>'
        : !catalogue ? '<p>Загружаем список городов…</p>'
        : `<h4>${esc(cityName(place))}: нет 3D-модели</h4><p>Выберите другой город вверху или вернитесь к планете.</p>`;
    }
    if (!catalogue) return;
    if (!choices.childElementCount) {
      choices.innerHTML = catalogue.cities.map(c =>
        `<button data-id="${esc(c.id)}">${esc(c.name)}</button>`).join('');
    }
    for (const b of choices.children) {
      const on = b.dataset.id === chosen?.id;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', String(on));
    }
    if (!chosen) return;
    const url = frameUrl(chosen.id);
    message.hidden = true;
    external.hidden = false;
    external.href = url;
    if (frame?.getAttribute('src') !== url) {
      // Новый iframe только для ДРУГОГО города: навигация подкадра не добавит лишний шаг «Назад».
      const next = document.createElement('iframe');
      next.id = 'wd-frame';
      next.title = chosen.name + ' · 3D-город';
      next.allow = 'fullscreen';
      next.cityWorld = { get snapshot() { return R.world.value; }, openCompany, openResident };
      next.src = url;
      if (frame) frame.replaceWith(next);
      else host.append(next);
      frame = next;
      calendar();
    }
    frame.hidden = false;
    ls.set('worldCity', chosen.id);
  }
  async function load() {
    error = false;
    show();
    try { catalogue = await readModels(); }
    catch { error = true; }
    show();
  }
  function select(e) {
    const b = e.target.closest('button[data-id]');
    if (!b) return;
    setParams({ ...route.params, city: planetId(b.dataset.id) });
  }
  function retry(e) { if (e.target.closest('#wd-retry')) load(); }
  const off = bus.on('route', show);
  choices.addEventListener('click', select);
  message.addEventListener('click', retry);
  if (catalogue) show(); else load();
  return { destroy() {
    active = false; off();
    choices.removeEventListener('click', select);
    message.removeEventListener('click', retry);
  } };
}
