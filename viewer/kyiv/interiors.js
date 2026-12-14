import { storeyModel } from './storey.js';
import * as T from '../vendor/three.module.min.js';
import { icon } from '../app/ui/icons.js';
import { roomModel } from './roomModel.js';
import { kinds, shift, ledger, companies, inhabitants, companyKind, districtAt } from './venues.js';
import { floorplan, unitType } from './floorplan.js';
const $ = (s) => document.querySelector(s);
const money = (x) => Math.round(x || 0).toLocaleString('ru-RU') + ' ₴';
const metres = (x) => x.toLocaleString('ru-RU', { maximumFractionDigits: 1 }) + ' м²';
const cap = (x, a, b) => Math.max(a, Math.min(b, x));
const labels = { cafe: 'Кофейня', shop: 'Книжный', office: 'Офис', flat: 'Квартира' };
const types = Object.keys(kinds);
const names = {
  cafe: ['Каштан', 'Mokka', 'Linden', 'June'],
  shop: ['Folio', 'Atlas', 'Chapter', 'Books'],
  office: ['Forma', 'Loft', 'Forma Lab', 'Delta'],
  flat: ['Гостиная', 'Студия', 'Апартаменты', 'Квартира'],
};

export function interiors({ city, cityName, idx, renderer, exit, api, getHour, changeHour, host }) {
  const ui = document.createElement('section');
  ui.id = 'rooms';
  ui.hidden = true;
  document.body.append(ui);
  ui.innerHTML = `
  <div id="roomBack"><button class="glass" id="toStreet" aria-label="Вернуться в город" title="В город · Esc">${icon('chevL')}</button>
  <div><small id="roomCity"></small><b id="roomName"></b><span id="roomState"></span></div></div>
  <div class="glass" id="roomTools">
   <button id="roomTime" title="Сменить время суток"></button>
   <button id="roomMotion" title="Движение"></button>
   <button id="roomFilm" title="Кинематографическая камера">${icon('camera')}<span>Кино</span></button>
   <button id="roomReset" title="Вернуть ракурс">${icon('refresh')}</button>
  </div>
  <div id="roomTray" class="glass">
   <div id="roomTypes">${types.map((k) => '<button data-room="' + k + '">' + labels[k] + '</button>').join('')}</div>
   <div id="storeys">
    <button id="floorDown" aria-label="Этаж ниже">${icon('chevD')}</button>
    <select id="floorNumber" aria-label="Этаж"></select>
    <button id="floorUp" aria-label="Этаж выше">${icon('chevU')}</button>
    <button id="wholeLevel" aria-pressed="false">Весь этаж</button><button id="planToggle">${icon('grid')}План</button>
   </div>
   <button id="roomInfo">${icon('info')}<span>Смена</span></button>
  </div>
  <section class="glass" id="roomSheet" hidden>
    <div><strong id="sheetTitle"></strong><button id="sheetX" aria-label="Закрыть">${icon('close')}</button></div>
    <div id="sheetContent"></div>
  </section>`;
  const history = new Map(),
    assignments = new Map(),
    occupied = new Set(),
    progressByUnit = new Map();
  let roomKey, worldSeed;
  function assign(rows, prefix) {
    if (!plan) return rows[0] || null;
    const key = prefix + roomKey;
    const current = assignments.get(key);
    if (current != null) return rows.find((r) => r.id === current) || null;
    if (whole) return null;
    for (let j = 0; j < rows.length; j++) {
      const row = rows[(seed + j) % rows.length];
      if (occupied.has(prefix + row.id)) continue;
      occupied.add(prefix + row.id);
      assignments.set(key, row.id);
      return row;
    }
    return null;
  }
  const camera = new T.PerspectiveCamera(32, 1, 0.08, 180);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let whole = false,
    tap;
  let active = false,
    building,
    plan,
    floor,
    index,
    model,
    kind,
    seed,
    account,
    title,
    company,
    resident,
    world,
    district;
  let dirty = true,
    film = false,
    moving = !reduced,
    clock = 0,
    elapsed = 0,
    progress = 0.42,
    manual,
    pan,
    mode = '',
    signature = '',
    lastMinute;
  let storage;
  try {
    storage = localStorage;
  } catch {}
  function reset() {
    manual = {
      yaw: whole ? 0.31 : 0.56,
      pitch: whole ? 0.97 : 0.56,
      zoom: 1,
      x: 0,
      z: 0,
      y: whole ? 0 : 0.69,
    };
    film = false;
    dirty = true;
    $('#roomFilm').setAttribute('aria-pressed', false);
  }
  function choose() {
    let key;
    if (plan) {
      const selected = history.get(building.id) || {};
      selected.floor = floor;
      selected[floor] = index;
      history.set(building.id, selected);
      ({ kind, seed } = unitType(building, floor, index));
      key = building.id + '-' + floor + '-' + index;
    } else {
      seed = 0;
      key = 'gallery';
    }
    account = ledger('aiw.room.v1.' + city + '.' + key + '.' + kind, storage);
    roomKey = key + '-' + kind;
    progress = progressByUnit.get(roomKey) ?? 0.42;
    signature = '';
    reset();
    sync();
  }
  function sync() {
    world = host?.cityWorld?.snapshot;
    if (worldSeed !== world?.seed) {
      assignments.clear();
      occupied.clear();
      worldSeed = world?.seed;
    }
    const all = companies(world, city, district).filter((b) => companyKind(b) === kind);
    company = assign(all, 'b');
    const residents = inhabitants(world, city, district);
    resident = kind === 'flat' ? assign(residents, 'r') : null;
    title = company?.name || resident?.name || names[kind][plan ? (seed >>> 6) % 4 : city === 'kyiv' ? 0 : 1];
    const open = shift(kind, getHour(), company) && (!!company || !account.data.closed);
    const night = getHour() < 6 || getHour() >= 19;
    const staff = company ? 1 + company.employees.length : kind === 'office' ? 3 : 2;
    const sig = JSON.stringify([whole, kind, seed, title, night, open, staff]);
    if (sig !== signature) {
      model?.dispose();
      model = whole
        ? storeyModel(plan, building, floor, index)
        : roomModel({ kind, title, seed, night, open, staff });
      signature = sig;
      dirty = true;
    }
    $('#roomCity').textContent = cityName + '  /  ' + labels[kind] + (plan ? '  /  № ' + (index + 1) : '');
    $('#roomName').textContent = title;
    $('#roomState').textContent =
      (kind === 'flat' ? (resident ? 'Житель мира' : 'Жилое помещение') : open ? 'Открыто' : 'Закрыто') +
      (plan
        ? '   ·   ≈ ' + metres(plan.units[index].area)
        : company
          ? '   ·   Компания мира'
          : kind !== 'flat'
            ? '   ·   Локальная смена'
            : '');
    $('#roomState').classList.toggle('isClosed', !open);
    $('#roomInfo span').textContent = kind === 'flat' ? 'Дом' : company ? 'Бизнес' : 'Смена';
    $('#roomMotion').innerHTML = icon(moving ? 'pause' : 'play');
    $('#roomMotion').setAttribute('aria-pressed', moving);
    for (const b of ui.querySelectorAll('[data-room]'))
      b.setAttribute('aria-pressed', b.dataset.room === kind);
    if (plan) {
      $('#floorNumber').value = floor;
      $('#floorUp').disabled = floor >= plan.floors;
      $('#floorDown').disabled = floor <= 1;
    }
    $('#roomInfo').hidden = whole;
    $('#roomMotion').hidden = whole;
    $('#roomTime').hidden = whole;
    $('#wholeLevel').textContent = whole ? 'Внутрь' : 'Весь этаж';
    $('#wholeLevel').setAttribute('aria-pressed', whole);
    if (whole) {
      $('#roomName').textContent = 'Этаж ' + floor + ' · ≈ ' + metres(plan.gross);
      $('#roomState').textContent = 'Нажмите на помещение, чтобы войти';
    }
    api.room = {
      whole,
      kind,
      title,
      seed,
      open,
      night,
      staff,
      people: model.count,
      company: company?.id,
      resident: resident?.id,
      building: building?.id,
      floor,
      floors: plan?.floors,
      units: plan?.units.length,
      gross: plan?.gross,
      index,
      area: plan?.units[index].area,
    };
    dirty = true;
    if (mode) sheet(mode);
  }
  function sheet(next) {
    mode = next;
    dirty = true;
    $('#roomSheet').hidden = !mode;
    $('#roomInfo').setAttribute('aria-pressed', mode === 'info');
    $('#planToggle').setAttribute('aria-pressed', mode === 'plan');
    if (!mode) return;
    const content = $('#sheetContent');
    content.replaceChildren();
    const line = (l, v) => {
      const row = document.createElement('div');
      row.className = 'roomRow';
      row.textContent = l;
      const b = document.createElement('b');
      b.textContent = v;
      row.append(b);
      content.append(row);
      return b;
    };
    const note = (t) => {
      const p = document.createElement('p');
      p.textContent = t;
      content.append(p);
    };
    const action = (name, fn) => {
      const b = document.createElement('button');
      b.textContent = name;
      b.onclick = fn;
      content.append(b);
      return b;
    };
    if (mode === 'plan') {
      $('#sheetTitle').textContent = 'Этаж ' + floor + ' из ' + plan.floors;
      line('Контур этажа', '≈ ' + metres(plan.gross));
      if (plan.hall.area) line('Общие проходы', '≈ ' + metres(plan.hall.area));
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', plan.viewBox);
      svg.id = 'floorMap';
      svg.innerHTML =
        '<path fill="#c6b9a0" d="' +
        plan.hall.path +
        '"/>' +
        plan.units
          .map(
            (u, i) =>
              '<path data-unit="' +
              i +
              '" d="' +
              u.path +
              '" fill="' +
              (i === index ? '#edb761' : i % 2 ? '#67838d' : '#425966') +
              '"><title>№ ' +
              (i + 1) +
              ' · ' +
              metres(u.area) +
              '</title></path>',
          )
          .join('') +
        '<path d="' +
        plan.outline +
        '" fill="none" stroke="#f2dec0" stroke-width=".16" pointer-events="none"/>';
      if (plan.units.length < 80)
        for (const [i, u] of plan.units.entries()) {
          const n = document.createElementNS(svg.namespaceURI, 'text');
          n.setAttribute('x', u.center.x);
          n.setAttribute('y', u.center.y);
          n.setAttribute('font-size', Math.min(2.3, Math.sqrt(u.area) / 4));
          n.setAttribute('text-anchor', 'middle');
          n.setAttribute('dominant-baseline', 'central');
          n.setAttribute('fill', index === i ? '#231e18' : 'white');
          n.setAttribute('pointer-events', 'none');
          n.textContent = i + 1;
          svg.append(n);
        }
      svg.onclick = (e) => {
        if (e.target.hasAttribute('data-unit')) select(+e.target.dataset.unit);
      };
      content.append(svg);
      const list = document.createElement('select');
      list.id = 'unitList';
      list.setAttribute('aria-label', 'Помещение');
      plan.units.forEach((u, i) =>
        list.add(
          new Option(
            '№ ' + (i + 1) + ' · ' + labels[unitType(building, floor, i).kind] + ' · ≈ ' + metres(u.area),
            i,
          ),
        ),
      );
      list.value = index;
      list.onchange = () => select(+list.value);
      content.append(list);
      note(
        (building.mappedLevels ? 'Этажность по карте. ' : 'Этажность оценочная. ') +
          'Из площади вычтены дворы. Деление на помещения, привязка людей и компаний и 3D-интерьеры условные.',
      );
      return;
    }
    $('#sheetTitle').textContent = title;
    if (kind !== 'flat') line('Часы работы', kinds[kind][2] + ':00 – ' + kinds[kind][3] + ':00');
    if (company) {
      line('Владелец', company.owner_name);
      line('Сотрудники', company.employees.length);
      line('Касса', money(company.cash_uah));
      line('Выручка', money(company.revenue_last_uah));
      line('Прибыль', money(company.profit_last_uah));
      note('Данные симуляции · ' + world.date + '. Посетители и часы работы показаны условно.');
      action('Карточка компании', () => host.cityWorld.openCompany(company.id));
      for (const id of [company.owner, ...company.employees]) {
        const r = world._by.get(id);
        if (r) action(r.name, () => host.cityWorld.openResident(id));
      }
    } else if (kind === 'flat') {
      if (resident) action('Профиль · ' + resident.name, () => host.cityWorld.openResident(resident.id));
      note(
        'Вращайте сцену мышью, приближайте колёсиком. Правая кнопка перемещает камеру. Двойной щелчок возвращает общий вид.',
      );
    } else {
      const d = account.data,
        price = kinds[kind][4];
      line('Заказов', d.sales);
      line('Выручка', money(d.sales * price));
      line('Расходы', money(d.expense));
      line('Запасы', d.stock + ' шт.');
      line(
        'Сейчас',
        !api.room.open
          ? 'Закрыто'
          : !d.stock
            ? 'Нужны запасы'
            : !moving
              ? 'Пауза'
              : kind === 'office'
                ? 'Работа над проектом'
                : progress < 0.38
                  ? 'Входит клиент'
                  : progress < 0.62
                    ? 'У кассы'
                    : 'Заказ готов',
      ).id = 'orderStage';
      action('Пополнить на 12 · ' + money(Math.round(12 * price * 0.35)), () => {
        account.supply(price);
        sync();
      }).disabled = d.stock > 6;
      action(d.closed ? 'По расписанию' : 'Закрыть на перерыв', () => {
        account.toggle();
        sync();
      });
      note(
        'Локальная модель в гривнах. Итоги сохраняются в браузере отдельно от экономики мира. Пополнение доступно при остатке до 6 шт.',
      );
    }
  }
  function select(i) {
    index = i;
    choose();
  }
  function storey(n) {
    floor = cap(n, 1, plan.floors);
    select(history.get(building.id)?.[floor] ?? index);
  }
  function enter(home, type = 'cafe') {
    whole = false;
    plan = home ? floorplan(home) : null;
    if (home && !plan) return false;
    building = home;
    district = home && city === 'kyiv' ? districtAt(idx.districts, home.x, home.z) : null;
    active = true;
    floor = plan ? history.get(home.id)?.floor || 1 : 1;
    index = plan ? history.get(home.id)?.[floor] || 0 : 0;
    kind = type;
    ui.hidden = false;
    document.body.classList.add('indoors');
    $('#storeys').hidden = !plan;
    $('#roomTypes').hidden = !!plan;
    if (plan) {
      const list = $('#floorNumber');
      list.replaceChildren();
      for (let i = 1; i <= plan.floors; i++) list.add(new Option('Этаж ' + i + ' / ' + plan.floors, i));
    }
    $('#toStreet').hidden = !exit;
    mode = plan ? 'plan' : '';
    choose();
    sheet(mode);
    return true;
  }
  function close() {
    if (!active || !exit) return;
    active = false;
    model.dispose();
    model = null;
    ui.hidden = true;
    document.body.classList.remove('indoors', 'clean');
    signature = '';
    api.room = null;
    pan = null;
    exit();
  }
  function frame(dt) {
    const hr = getHour(),
      minute = Math.floor(hr * 60);
    if (minute !== lastMinute) {
      lastMinute = minute;
      $('#roomTime').textContent =
        String(Math.floor(minute / 60)).padStart(2, '0') + ':' + String(minute % 60).padStart(2, '0');
      if (
        api.room.night !== (hr < 6 || hr >= 19) ||
        api.room.open !== (shift(kind, hr, company) && (!!company || !account.data.closed))
      )
        sync();
    }
    if (moving && !whole && api.room.open) {
      clock += dt;
      if (kind !== 'flat' && (company || account.data.stock)) {
        const prev = progress;
        progress = (progress + dt / (kind === 'office' ? 18 : 10)) % 1;
        progressByUnit.set(roomKey, progress);
        if (!company && prev < 0.61 && progress >= 0.61) {
          account.sell();
          if (mode === 'info') sheet(mode);
        }
        if ($('#orderStage'))
          $('#orderStage').textContent =
            kind === 'office'
              ? 'Работа над проектом'
              : !account.data.stock
                ? 'Нужны запасы'
                : progress < 0.38
                  ? 'Входит клиент'
                  : progress < 0.62
                    ? 'У кассы'
                    : 'Заказ готов';
      }
      dirty = true;
    }
    if (film) {
      elapsed += dt;
      dirty = true;
    }
    if (camera.aspect !== innerWidth / innerHeight) {
      camera.aspect = innerWidth / innerHeight;
      camera.updateProjectionMatrix();
      dirty = true;
    }
    if (!dirty) return;
    const panel = mode && innerWidth > 700 ? $('#roomSheet').offsetWidth + 34 : 0;
    if (mode && innerWidth <= 700 && innerHeight > innerWidth * 1.4)
      camera.setViewOffset(
        innerWidth,
        innerHeight,
        0,
        $('#roomSheet').offsetHeight * 0.5,
        innerWidth,
        innerHeight,
      );
    else if (panel) camera.setViewOffset(innerWidth, innerHeight, panel * 0.45, 0, innerWidth, innerHeight);
    else if (camera.view?.enabled) camera.clearViewOffset();
    const m = { ...manual };
    if (film) {
      const k = (1 - Math.cos(elapsed * 0.29)) * 0.5;
      m.yaw += k * (0.45 + 0.35 * Math.sin(elapsed * 0.19) - m.yaw);
      m.pitch += (0.31 - m.pitch) * k;
      m.zoom += (0.46 - m.zoom) * k;
      m.y += (1.38 - m.y) * k;
      m.x += k * 2.45 * Math.sin(0.24 * elapsed);
      m.z -= k * 0.8;
    }
    if (whole && film) {
      m.pitch = 1.06;
      m.yaw = elapsed * 0.12;
      m.zoom = 1;
      m.x = m.y = m.z = 0;
    }
    const target = new T.Vector3(m.x, m.y, m.z);
    const aspect = (innerWidth - panel) / innerHeight;
    const dist = whole
      ? model.extent * (film ? 2.17 : Math.max(1.58, 2.07 / aspect))
      : 23.45 * Math.max(1, 1.32 / aspect);
    if (camera.far < dist * 3) {
      camera.far = dist * 3;
      camera.updateProjectionMatrix();
    }
    camera.position.setFromSphericalCoords(dist * m.zoom, Math.PI / 2 - m.pitch, m.yaw).add(target);
    camera.lookAt(target);
    model.tick(clock, progress);
    renderer.shadowMap.needsUpdate = true;
    renderer.render(model.scene, camera);
    dirty = false;
    Object.assign(api.room, {
      draws: renderer.info.render.calls,
      triangles: renderer.info.render.triangles,
      film,
      moving,
      sales: company ? null : account.data.sales,
      stock: company ? null : account.data.stock,
      progress,
      textures: renderer.info.memory.textures,
      geometries: renderer.info.memory.geometries,
    });
  }
  function stopFilm() {
    film = false;
    dirty = true;
    $('#roomFilm').setAttribute('aria-pressed', false);
  }
  const canvas = renderer.domElement,
    points = new Map();
  for (const name of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel', 'wheel', 'dblclick'])
    canvas.addEventListener(
      name,
      (e) => {
        if (!active) return;
        e.stopImmediatePropagation();
        e.preventDefault();
        if (name === 'pointerup' || name === 'pointercancel') {
          points.delete(e.pointerId);
          if (
            name === 'pointerup' &&
            whole &&
            tap &&
            Math.hypot(e.clientX - tap.clientX, e.clientY - tap.clientY) < 5
          ) {
            const unit = model.pick(
              { x: (2 * e.clientX) / innerWidth - 1, y: 1 - (2 * e.clientY) / innerHeight },
              camera,
            );
            if (unit != null) {
              whole = false;
              sheet('');
              select(unit);
            }
          }
          tap = null;
          return;
        }
        if (name === 'pointermove' && !points.has(e.pointerId)) return;
        stopFilm();
        if (name === 'dblclick') {
          reset();
          return;
        }
        if (name === 'wheel') {
          manual.zoom = cap(manual.zoom * Math.exp(e.deltaY * 0.001), 0.25, 1.7);
          return;
        }
        if (name === 'pointerdown') {
          tap = points.size || e.button !== 0 ? null : e;
          canvas.setPointerCapture(e.pointerId);
          points.set(e.pointerId, e);
          pan = e.button !== 0 || e.shiftKey;
          return;
        }
        const p = points.get(e.pointerId);
        if (!p) return;
        points.set(e.pointerId, e);
        const dx = e.clientX - p.clientX,
          dy = e.clientY - p.clientY;
        if (points.size > 1) {
          const o = [...points.values()].find((q) => q.pointerId !== e.pointerId);
          manual.zoom = cap(
            (manual.zoom * Math.hypot(p.clientX - o.clientX, p.clientY - o.clientY)) /
              Math.max(1, Math.hypot(e.clientX - o.clientX, e.clientY - o.clientY)),
            0.25,
            1.7,
          );
        } else if (pan) {
          const c = Math.cos(manual.yaw),
            s = Math.sin(manual.yaw),
            v = (12 * manual.zoom) / innerHeight;
          manual.x = cap(manual.x - v * (dx * c + dy * s), -5, 5);
          manual.z = cap(manual.z - v * (dy * c - dx * s), -4, 4);
        } else {
          manual.yaw = cap(manual.yaw - dx * 0.006, 0.04, 1.51);
          manual.pitch = cap(manual.pitch + dy * 0.006, 0.09, 1.47);
        }
      },
      { capture: true, passive: false },
    );
  addEventListener('resize', () => (dirty = true));
  addEventListener(
    'keydown',
    (e) => {
      if (!active) return;
      e.stopImmediatePropagation();
      if (e.code === 'KeyH') document.body.classList.toggle('clean');
      if (e.key === 'Escape') {
        if (document.body.classList.contains('clean')) document.body.classList.remove('clean');
        else if (mode) sheet('');
        else if (whole) $('#wholeLevel').click();
        else close();
      }
      if (plan && ['PageUp', 'PageDown'].includes(e.key)) {
        e.preventDefault();
        storey(floor + (e.key === 'PageUp' ? 1 : -1));
      }
    },
    true,
  );
  $('#roomTime').onclick = () => {
    const times = [7, 14, 18, 23];
    changeHour(times[(times.indexOf(getHour()) + 1) % times.length]);
    sync();
  };
  $('#roomFilm').onclick = () => {
    film = !film;
    elapsed = 0;
    dirty = true;
    $('#roomFilm').setAttribute('aria-pressed', film);
  };
  $('#roomMotion').onclick = () => {
    moving = !moving;
    sync();
    dirty = true;
  };
  $('#roomReset').onclick = reset;
  $('#toStreet').onclick = close;
  $('#sheetX').onclick = () => sheet('');
  $('#roomInfo').onclick = () => sheet(mode === 'info' ? '' : 'info');
  $('#wholeLevel').onclick = () => {
    whole = !whole;
    sheet('');
    choose();
  };
  $('#planToggle').onclick = () => sheet(mode === 'plan' ? '' : 'plan');
  $('#floorDown').onclick = () => storey(floor - 1);
  $('#floorUp').onclick = () => storey(floor + 1);
  $('#floorNumber').onchange = (e) => storey(+e.target.value);
  for (const b of ui.querySelectorAll('[data-room]'))
    b.onclick = () => {
      kind = b.dataset.room;
      choose();
    };
  function onWorld() {
    if (active) sync();
  }
  host?.addEventListener('cityworld', onWorld);
  addEventListener(
    'pagehide',
    (e) => {
      if (!e.persisted) host?.removeEventListener('cityworld', onWorld);
    },
    { once: true },
  );
  return {
    enter,
    frame,
    get active() {
      return active;
    },
  };
}
