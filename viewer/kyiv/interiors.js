import { storeyModel } from './storey.js';
import * as T from '../vendor/three.module.min.js';
import { icon } from '../app/ui/icons.js';
import { roomModel } from './roomModel.js';
import { kinds, shift, ledger, zonesFor } from './venues.js';
import { actorById, allocate, galleryPage, galleryPageSize, inventory, roomId, roster, verifiedPlan } from './addresses.js';
import { buildings } from './architecture.js';
import { readCell } from './ground.js';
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
    <div id="roomPicker" hidden>
      <label class="roomRow">Поиск <input id="roomActorQuery" type="search" maxlength="100" placeholder="Имя или №" style="width:70%;background:#fff1;padding:6px;border-radius:6px"></label>
      <div class="roomRow"><button id="roomActorPrev" aria-label="Предыдущие записи">${icon('chevL')}</button><span id="roomActorCount" aria-live="polite"></span><button id="roomActorNext" aria-label="Следующие записи">${icon('chevR')}</button></div>
      <select id="roomActor" aria-label="Запись галереи" style="width:100%"></select>
    </div>
    <div id="sheetContent"></div>
  </section>`;
  const history = new Map(),
    progressByUnit = new Map(),
    zones = zonesFor(city);
  let roomKey, scope, rows, stock, addresses, request, preview, notice;
  let page = 0,
    employees = [];
  const camera = new T.PerspectiveCamera(32, 1, 0.08, 180);
  const reduced = document.documentElement.classList.contains('still') ||
    matchMedia('(prefers-reduced-motion: reduce)').matches;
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
    zone;
  let dirty = true,
    film = false,
    moving = !reduced,
    clock = 0,
    elapsed = 0,
    progress = 0.42,
    manual,
    filmPose,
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
    filmPose = null;
    dirty = true;
    $('#roomFilm').setAttribute('aria-pressed', false);
  }
  function resetPicker() {
    $('#roomActorQuery').value = '';
    page = 0;
  }
  function cancelRequest() {
    request?.controller.abort();
    request = null;
    notice = null;
  }
  function stillRelevant(op) {
    if (!active || scope !== op.scope || scope == null) return false;
    if (op.id == null) return !!plan && zone === op.target;
    return (
      !plan && kind === op.kind && preview === op.id &&
      actorById(rows.groups[kind], op.id)?.district === op.target.district
    );
  }
  function readWorld() {
    world = host?.cityWorld?.snapshot;
    rows = roster(world, city);
    if (scope !== rows.key) {
      scope = rows.key;
      progress = 0.42;
      history.clear();
      progressByUnit.clear();
      preview = null;
      resetPicker();
      cancelRequest();
    } else {
      if (request && !stillRelevant(request)) cancelRequest();
      if (notice && !stillRelevant(notice.op)) notice = null;
    }
    addresses = allocate(rows, stock);
  }
  // Cache one district's plans without occupants. Do not cancel a jump merely
  // because a new snapshot added transactions or reordered its arrays.
  async function locate(target, actor) {
    cancelRequest();
    const op = { target, id: actor?.id, kind, scope, controller: new AbortController() };
    if (stock?.zone !== target) {
      request = op;
      sync();
      let loaded;
      try {
        if (!idx.cells?.includes(target.cell)) throw Error('Нет участка ' + target.cell);
        const data = await readCell(target.cell, op.controller.signal);
        if (request !== op) return;
        const b = data.b.filter(([id]) => target.ids.includes(id));
        // No elevations are needed to compute horizontal floor plans.
        const { mesh, homes } = buildings({ b }, () => 0, false, true);
        mesh.geometry.dispose();
        loaded = inventory(target, idx.districts, homes);
      } catch {
        // A damaged or unavailable pack must not cause partial assignment.
      }
      if (request !== op) return;
      readWorld();
      if (request !== op) {
        sync();
        return;
      }
      request = null;
      if (!loaded) {
        notice = { op, text: 'Не удалось проверить план района. Повторите попытку.' };
        sync();
        return;
      }
      stock = loaded;
      addresses = allocate(rows, stock);
    } else {
      readWorld();
      if (!stillRelevant(op)) {
        sync();
        return;
      }
    }
    if (actor) {
      const slot = addresses.actors.get(kind + '/' + op.id);
      if (slot) {
        enter(stock.plans.get(slot.building).home, kind, slot);
        return;
      }
      notice = { op, text: 'В этом районе нет подходящего свободного помещения.' };
    }
    sync();
  }
  function occupant() {
    if (whole || rows.key == null) return;
    if (!plan) {
      const list = rows.groups[kind];
      const item = (preview == null ? null : actorById(list, preview)) || list[0];
      preview = item?.id;
      return item;
    }
    if (!zone || stock?.zone !== zone || !verifiedPlan(stock, building)) return;
    return addresses.rooms.get(roomId(building.id, floor, index));
  }
  function isOpen(hr) {
    return shift(kind, hr, company) && !!(resident || company || (account && !account.data.closed));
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
    account = host?.cityWorld ? null : ledger('aiw.room.v1.' + city + '.' + key + '.' + kind, storage);
    roomKey = key + '-' + kind;
    progress = progressByUnit.get(roomKey) ?? 0.42;
    signature = '';
    reset();
    sync();
  }
  function sync() {
    const actor = occupant();
    resident = kind === 'flat' ? actor : null;
    company = kind === 'flat' ? null : actor;
    const empty = !account && !actor;
    if (actor) title = actor.name || labels[kind] + ' № ' + actor.id;
    else if (account) title = names[kind][plan ? (seed >>> 6) % 4 : city === 'kyiv' ? 0 : 1];
    else title = request ? 'Проверка адреса…' : plan ? 'Нет привязки' : 'Пример интерьера';
    const open = isOpen(getHour());
    const night = getHour() < 6 || getHour() >= 19;
    employees = [];
    if (Array.isArray(company?.employees)) {
      employees = [...new Set(company.employees)].filter((id) => id !== company.owner && rows.people.has(id));
    }
    const staff = company
      ? Number(rows.people.has(company.owner)) + employees.length
      : empty ? 0 : kind === 'office' ? 3 : 2;
    // Loading and errors change the panel, not the geometry of an empty room.
    const sceneTitle = empty ? labels[kind] : title;
    const sig = JSON.stringify([whole, kind, seed, sceneTitle, empty, night, open, staff]);
    if (sig !== signature) {
      model?.dispose();
      model = whole
        ? storeyModel(plan, building, floor, index)
        // The 'flat' preset always draws a person. Use its unoccupied layout instead.
        : roomModel({ kind: empty && kind === 'flat' ? 'vacant' : kind, title: sceneTitle, seed, night, open, staff });
      signature = sig;
      dirty = true;
    }
    $('#roomCity').textContent = cityName + '  /  ' + labels[kind] + (plan ? '  /  № ' + (index + 1) : '');
    $('#roomName').textContent = title;
    const source = account ? 'demo' : !plan ? 'gallery' : actor ? 'world' : 'empty';
    const state = account ? 'Демо · вне игрового мира' :
      plan ? (actor ? 'Условный адрес' : 'Без привязки') :
      !actor ? 'Галерея · без привязки к миру' :
      resident ? 'Галерея · житель города' : 'Галерея · бизнес города';
    $('#roomState').textContent =
      state + (kind !== 'flat' && !empty ? (open ? ' · Открыто' : ' · Закрыто') : '') +
      (plan ? ' · ≈ ' + metres(plan.units[index].area) : '');
    $('#roomState').classList.toggle('isClosed', !open);
    $('#roomInfo span').textContent = kind === 'flat' ? 'Дом' : account ? 'Смена' : 'Бизнес';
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
      source,
      district: actor?.district,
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
  function drawPicker() {
    const all = rows?.groups[kind] || [];
    const picker = $('#roomPicker');
    picker.hidden = mode !== 'info' || !!plan || all.length < 2;
    if (picker.hidden) return;
    const results = galleryPage(all, $('#roomActorQuery').value, page);
    page = results.page;
    const from = page * galleryPageSize;
    const select = $('#roomActor');
    const prompt = new Option(results.total ? 'Выберите запись' : 'Нет совпадений', '');
    prompt.disabled = true;
    select.replaceChildren(prompt, ...results.rows.map((a) => new Option((a.name || 'Запись') + ' · № ' + a.id, a.id)));
    select.value = results.rows.some((a) => a.id === preview) ? String(preview) : '';
    select.disabled = !results.total;
    $('#roomActorCount').textContent = results.total
      ? (from + 1) + '–' + (from + results.rows.length) + ' / ' + results.total
      : 'Нет совпадений';
    $('#roomActorPrev').disabled = page === 0;
    $('#roomActorNext').disabled = from + results.rows.length >= results.total;
  }
  function sheet(next) {
    mode = next;
    dirty = true;
    $('#roomSheet').hidden = !mode;
    $('#roomInfo').setAttribute('aria-pressed', mode === 'info');
    $('#planToggle').setAttribute('aria-pressed', mode === 'plan');
    const content = $('#sheetContent');
    content.replaceChildren();
    drawPicker();
    if (!mode) {
      if (!plan) cancelRequest();
      return;
    }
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
      b.onclick = () => {
        if (!plan && request) {
          cancelRequest();
          sync();
        }
        fn();
      };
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
    const actor = resident || company;
    if (!account && !actor) {
      note(request ? 'Проверяем план района…' : notice?.text ||
        (plan ? 'Для помещения нет подтверждённой игровой привязки.' :
          rows.key == null ? 'Снимок мира ещё не получен.' : 'Нет подходящих записей мира.'));
      if (plan) {
        if (zone && scope != null && !request && stock?.zone !== zone)
          action('Повторить проверку адреса', () => locate(zone));
        action('В галерею', () => enter(null, kind));
      }
      return;
    }
    if (account) note('Демо-интерьер. Здесь нет записей игрового мира.');
    else if (!plan) {
      note('Предпросмотр записи мира. Перейдите по условному адресу, чтобы увидеть помещение на плане.');
      const target = zones?.get(actor.district);
      if (target) {
        action(request ? 'Проверка адреса…' : 'Открыть условный адрес', () => locate(target, actor))
          .disabled = !!request;
      } else note('Район не определён.');
      if (notice) note(notice.text);
    } else {
      const relation = idx.districts?.find(([id]) => id === zone?.relation);
      if (relation?.[1]) line('Зона карты', relation[1]);
      line('Этаж / помещение', floor + ' / ' + (index + 1));
      note('Игровая привязка к условному помещению. Это не реальный адрес.');
      action('В галерею', () => {
        preview = actor.id;
        enter(null, kind);
      });
    }
    if (kind !== 'flat') line('Часы работы', kinds[kind][2] + ':00 – ' + kinds[kind][3] + ':00');
    if (company) {
      action('Карточка компании', () => host.cityWorld.openCompany(company.id));
      const owner = rows.people.get(company.owner);
      if (owner) line('Владелец', owner.name);
      line('Сотрудники', employees.length);
      line('Касса', money(company.cash_uah));
      line(company.pilot ? 'Обычная выручка / мес.' : 'Выручка', money(company.revenue_last_uah));
      line(company.pilot ? 'Обычная прибыль / мес.' : 'Прибыль', money(company.profit_last_uah));
      const pilot = company.pilot;
      if (pilot) {
        const exact = n => (n / 100).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' ₴';
        line('Практикум №' + pilot.idea, pilot.sold + ' из ' + pilot.seats);
        line('Первая продажа', pilot.first ? pilot.first.date + ' · ' + exact(pilot.first.price_minor) : 'Продаж пока нет');
        line('Итог практикума', exact(pilot.net_minor));
        if (pilot.inactive) note(pilot.inactive);
      }
      note('Данные симуляции · ' + world.date + '. Посетители и часы работы показаны условно.');
      const listed = employees.slice(0, galleryPageSize);
      for (const id of [company.owner, ...listed]) {
        const r = rows.people.get(id);
        if (r) action(r.name, () => host.cityWorld.openResident(id));
      }
      if (listed.length < employees.length) note('Полный список сотрудников в карточке компании.');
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
    index = cap(i, 0, plan.units.length - 1);
    choose();
  }
  function storey(n) {
    floor = cap(n, 1, plan.floors);
    select(history.get(building.id)?.[floor] ?? index);
  }
  function enter(home, type, slot) {
    const next = home ? verifiedPlan(stock, home) || floorplan(home) : null;
    if (home && !next?.units.length) return false;
    cancelRequest();
    readWorld();
    // Choose an existing city record on an unqualified gallery visit. Never infer
    // occupancy from the model: an explicit tab, floor or slot still wins.
    if (!home && type == null && host?.cityWorld) {
      type = types.find(tab => rows.groups[tab].length) || 'flat';
    }
    type ??= 'cafe';
    whole = false;
    plan = next;
    building = home;
    zone = home && zones && [...zones.values()].find((z) => z.ids.includes(home.id));
    active = true;
    const saved = history.get(home?.id);
    floor = plan ? cap(slot?.floor ?? saved?.floor ?? 1, 1, plan.floors) : 1;
    index = plan ? cap(slot?.index ?? saved?.[floor] ?? 0, 0, plan.units.length - 1) : 0;
    if (!home && kind !== type) {
      preview = null;
      resetPicker();
    }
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
    mode = slot ? 'info' : plan ? 'plan' : '';
    choose();
    if (!mode) sheet('');
    if (zone && rows.key != null && stock?.zone !== zone) locate(zone);
    return true;
  }
  function close() {
    if (!active || !exit) return;
    active = false;
    cancelRequest();
    sheet('');
    world = rows = addresses = resident = company = null;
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
      if (api.room.night !== (hr < 6 || hr >= 19) || api.room.open !== isOpen(hr)) sync();
    }
    if (moving && !whole && api.room.open) {
      clock += dt;
      if (kind !== 'flat' && (company || account?.data.stock)) {
        const prev = progress;
        progress = (progress + dt / (kind === 'office' ? 18 : 10)) % 1;
        if (account) progressByUnit.set(roomKey, progress);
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
    // Preserve the displayed pose (including the wide lens) on a live
    // accessibility change rather than jumping back to the start of the reel.
    if (film) {
      filmPose = m;
      if (whole) filmPose = { ...m, zoom: 2.17 / Math.max(1.58, 2.07 / aspect) };
    }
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
      sales: account?.data.sales ?? null,
      stock: account?.data.stock ?? null,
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
  addEventListener('aiw:reduce-motion', () => {
    moving = false;
    if (!active) return;
    if (film) {
      if (filmPose) manual = filmPose;
      stopFilm();
    }
    $('#roomMotion').setAttribute('aria-pressed', 'false');
    $('#roomMotion').innerHTML = icon('play');
    dirty = true;
  });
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
      if (e.key !== 'Escape' && e.target?.matches?.('input, select')) return;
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
    filmPose = null;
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
  $('#roomActorQuery').oninput = () => {
    page = 0;
    drawPicker();
  };
  $('#roomActorPrev').onclick = () => {
    page--;
    drawPicker();
  };
  $('#roomActorNext').onclick = () => {
    page++;
    drawPicker();
  };
  $('#roomActor').onchange = (e) => {
    cancelRequest();
    preview = Number(e.target.value);
    sync();
  };
  for (const b of ui.querySelectorAll('[data-room]'))
    b.onclick = () => {
      cancelRequest();
      if (kind !== b.dataset.room) {
        preview = null;
        resetPicker();
      }
      kind = b.dataset.room;
      choose();
    };
  function onWorld() {
    if (!active) return;
    readWorld();
    if (host?.cityWorld) account = null;
    if (zone && scope != null && stock?.zone !== zone && !request && !notice) locate(zone);
    else sync();
  }
  host?.addEventListener('cityworld', onWorld);
  addEventListener('pagehide', (e) => {
    cancelRequest();
    if (!e.persisted) host?.removeEventListener('cityworld', onWorld);
  });
  addEventListener('pageshow', (e) => {
    if (e.persisted) onWorld();
  });
  return {
    enter,
    frame,
    get scene() {
      return model?.scene;
    },
    invalidate() {
      dirty = true;
    },
    get active() {
      return active;
    },
  };
}
