// Run: node scripts/atlas/addresses.mjs [newyork | --chromium]. Uses only shipped packs and
// synthetic snapshots. A fresh module graph per city, just like a new iframe.
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { allocate, galleryPage, galleryPageSize, inventory, roomId, roster, verifiedPlan, worldKey } from '../../viewer/kyiv/addresses.js';
import { cityKey, zonesFor } from '../../viewer/kyiv/venues.js';
import { unitType } from '../../viewer/kyiv/floorplan.js';

const root = new URL('../../viewer/', import.meta.url);
const read = (file) => readFileSync(new URL(file, root));
// This function is served as a module to a fresh Chromium profile on loopback.
// Only test snapshots and the committed atlas files are served. No saved world
// or browser session is opened.
async function browserFixture() {
  const assert = (ok, failure) => { if (!ok) throw Error(failure); };
  const $ = (s) => document.querySelector(s);
  const button = (label) => Array.from(document.querySelectorAll('#sheetContent button'))
    .find((b) => b.textContent === label);
  const click = (label) => {
    const b = button(label);
    assert(b && !b.disabled, 'Кнопка недоступна: ' + label);
    b.click();
  };
  async function wait(check) {
    const until = performance.now() + 12000;
    while (!check()) {
      assert(performance.now() < until, 'Истекло время ожидания: ' + check);
      await new Promise((resume) => setTimeout(resume, 10));
    }
  }
  const report = (data) => fetch('/__address_report', { method: 'POST', body: JSON.stringify(data) });
  const config = new URLSearchParams(location.search);
  const city = config.get('city') || 'kyiv';
  const reversed = config.has('reverse');
  const pageErrors = [];
  addEventListener('error', (event) => pageErrors.push(String(event.error || event.message)));
  addEventListener('unhandledrejection', (event) => pageErrors.push(String(event.reason)));
  try {
    window.atlasCity = city;
    const { read, readCell } = await import('/kyiv/ground.js');
    const { buildings } = await import('/kyiv/architecture.js');
    const { profile } = await import('/kyiv/cities.js');
    const { interiors } = await import('/kyiv/interiors.js');
    const { zonesFor } = await import('/kyiv/venues.js');
    const idx = await read('index.json');
    if (profile.hero) {
      profile.x = (profile.hero[2] - idx.origin[1]) * idx.k[0];
      profile.z = (idx.origin[0] - profile.hero[1]) * idx.k[1];
    }
    const zone = zonesFor(city).values().next().value;
    const place = { city: city === 'newyork' && !reversed ? 'new_york' : city, district: zone.district };
    const snapshot = {
      seed: 1, date: '2019-01-01',
      residents: Array.from({ length: 10000 }, (_, i) => ({
        ...place, id: i + 1, name: i === 9977 ? 'Алёна' : 'Житель ' + (i + 1), alive: true,
        district: i < 2 ? place.district : 'unknown',
      })),
      businesses: [
        { ...place, id: 1, name: 'Кафе', owner: 1, employees: [2], open: true, archetype: 'food_venue' },
        { ...place, id: 2, name: 'Офис', owner: 2, employees: [], open: true, archetype: 'software_startup' },
      ],
    };
    if (reversed) {
      snapshot.residents.reverse();
      snapshot.businesses.reverse();
      idx.districts.reverse();
    }
    let dossier;
    const host = new EventTarget();
    host.cityWorld = { snapshot, openResident: (id) => { dossier = id; } };
    const changed = (value) => {
      host.cityWorld.snapshot = value;
      host.dispatchEvent(new Event('cityworld'));
    };
    const api = {};
    const renderer = { domElement: document.createElement('canvas'), shadowMap: {},
      info: { render: {}, memory: {} }, render() {} };
    const rooms = interiors({ city, cityName: city, idx, renderer, api, host,
      getHour: () => 12, changeHour() {}, exit() {} });
    const nextSource = (source) => wait(() => api.room?.source === source);
    const coordinate = () => [api.room.building, api.room.floor, api.room.index, api.room.resident].join('/');
    const query = (text) => {
      $('#roomActorQuery').value = text;
      $('#roomActorQuery').dispatchEvent(new Event('input'));
    };
    const select = (id) => {
      $('#roomActor').value = id;
      $('#roomActor').dispatchEvent(new Event('change'));
    };
    const selectRoom = (kind) => {
      rooms.enter(null, kind);
      $('#roomInfo').click();
    };

    selectRoom('flat');
    assert($('#roomActor').options.length === 25, 'Должно быть 24 записи + подсказка');
    $('#roomActorNext').click();
    assert($('#roomActor').options[1].value === '25', 'Вторая страница');
    query('АЛЕНА');
    assert($('#roomActor').options.length === 2 && $('#roomActor').options[1].value === '9978', 'Поиск по имени');
    select(9978);
    assert(api.room.resident === 9978 && !button('Открыть условный адрес'), 'Неизвестный район');
    query('#7654321');
    assert($('#roomActor').disabled, 'Нет совпадений');
    query('№ 1');
    select(1);
    assert(api.room.resident === 1 && !api.room.building, 'Не тот предпросмотр');
    $('#roomActorQuery').focus();
    $('#roomActorQuery').dispatchEvent(new KeyboardEvent('keydown', { code: 'KeyH', key: 'h', bubbles: true }));
    assert(!document.body.classList.contains('clean'), 'Поиск не должен включать режим без интерфейса');
    changed({ ...snapshot, date: '2019-01-02' });
    assert(document.activeElement === $('#roomActorQuery') && $('#roomActorQuery').value === '№ 1',
      'При обновлении не теряем фокус или запрос');

    if (city === 'kyiv' && !reversed) {
      const raw = window.fetch;
      const file = zone.cell + '.bin';
      window.fetch = (url, options) => String(url).endsWith(file)
        ? Promise.resolve(new Response('', { status: 503 })) : raw(url, options);
      click('Открыть условный адрес');
      await wait(() => $('#sheetContent').textContent.includes('Не удалось проверить план района'));
      assert(!api.room.building, 'Нет плана — нет перехода');
      let release;
      const block = () => {
        release = undefined;
        window.fetch = (url, options) => String(url).endsWith(file)
          ? new Promise((resolve) => {
              release = async () => {
                const reply = await raw(url);
                const body = await reply.arrayBuffer();
                resolve(new Response(body));
              };
            }) : raw(url, options);
      };
      block();
      click('Открыть условный адрес');
      await wait(() => release);
      // The old request returns after a different world has become current.
      changed({ world_id: 'another-save', seed: snapshot.seed, residents: [], businesses: [] });
      await release();
      await new Promise((resume) => requestAnimationFrame(() => requestAnimationFrame(resume)));
      assert(!api.room.resident && !api.room.building && !api.room.people, 'Устаревший адрес открылся после смены мира');
      changed(snapshot);
      block();
      click('Открыть условный адрес');
      await wait(() => release);
      changed({ ...snapshot, residents: snapshot.residents.map((r) =>
        r.id === 1 ? { ...r, district: 'unknown' } : r) });
      await release();
      await new Promise((resume) => requestAnimationFrame(() => requestAnimationFrame(resume)));
      assert(api.room.source === 'gallery' && !api.room.building && !button('Открыть условный адрес'),
        'Старый адрес после переезда в том же мире');
      changed(snapshot);
      block();
      click('Открыть условный адрес');
      await wait(() => release);
      const fresh = { ...snapshot, residents: snapshot.residents.map((r) =>
        r.id === 1 ? { ...r, name: 'Новое имя' } : r).reverse() };
      changed(fresh);
      assert(button('Проверка адреса…')?.disabled, 'Не отменять переход при обновлении того же мира');
      await release();
      window.fetch = raw;
      await nextSource('world');
      assert(api.room.title === 'Новое имя', 'Загрузилось старое имя');
      changed(snapshot);
    } else {
      if (reversed) {
        selectRoom('cafe');
        click('Открыть условный адрес');
        await nextSource('world');
        assert(api.room.company === 1 && api.room.staff === 2, 'Не та компания');
        changed({
          ...snapshot,
          residents: snapshot.residents.map((r) => r.id === 2 ? { ...r, alive: false } : r),
          businesses: snapshot.businesses.map((b) => b.id === 1 ? { ...b, employees: [1, 2, 2, 3, 3, 10001] } : b),
        });
        assert(api.room.company === 1 && api.room.staff === 2 &&
          !button('Житель 2') && button('Житель 3'), 'Дублированный, умерший или неизвестный сотрудник');
        changed({ ...snapshot, businesses: snapshot.businesses.map((b) => b.id === 1 ? { ...b, open: false } : b) });
        assert(api.room.source === 'empty' && !api.room.company && !api.room.people, 'Закрытая компания осталась');
        changed(snapshot);
        selectRoom('flat');
      }
      click('Открыть условный адрес');
      await nextSource('world');
    }
    const address = coordinate();
    click('Профиль · Житель 1');
    assert(dossier === 1 && address === coordinate(), 'Досье поменяло адрес');
    $('#wholeLevel').click();
    assert(api.room.whole && !api.room.resident, 'Целый этаж не адрес');
    $('#wholeLevel').click();
    assert(address === coordinate(), 'Потеря выбранного помещения при возврате с этажа');
    const { building, floor } = api.room;
    $('#floorNumber').value = floor === 1 ? 2 : floor - 1;
    $('#floorNumber').dispatchEvent(new Event('change'));
    $('#floorNumber').value = floor;
    $('#floorNumber').dispatchEvent(new Event('change'));
    assert(address === coordinate(), 'Потеря помещения при смене этажа');
    $('#toStreet').click();
    const data = await readCell(zone.cell, new AbortController().signal);
    const { mesh, homes } = buildings({ b: data.b.filter(([id]) => id === building) }, () => 0, true, true);
    mesh.geometry.dispose();
    assert(rooms.enter(homes[0]), 'Нет здания при прямом входе');
    assert(address === coordinate(), 'Разные адреса у входа с улицы и из галереи');
    changed({ ...snapshot, residents: snapshot.residents.map((r) => r.id === 1 ? { ...r, alive: false } : r) });
    rooms.frame(1 / 60);
    assert(api.room.source === 'empty' && !api.room.people && api.room.sales === null, 'Лишний житель/демо в пустой комнате');
    assert(!pageErrors.length, pageErrors.join('\n'));
    const state = 'address-' + city;
    if (!reversed) {
      sessionStorage.setItem(state, address);
      location.search = '?city=' + city + '&reverse=1';
    } else {
      assert(address === sessionStorage.getItem(state), 'Перезагрузка или порядок обхода поменяли адрес');
      if (city === 'kyiv') location.search = '?city=newyork';
      else await report({ kyiv: sessionStorage.getItem('address-kyiv'), newyork: address, agent: navigator.userAgent });
    }
  } catch (error) {
    await report({ error: city + ': ' + (error?.stack || error) });
  }
}

async function launchFixture() {
  const chromium = process.env.CHROMIUM || 'chromium';
  const profile = mkdtempSync(join(tmpdir(), 'atlas-address-test-'));
  let report, timeout, child;
  const result = new Promise((resolve) => { report = resolve; });
  const server = createServer(async (req, res) => {
    const path = new URL(req.url, 'http://127.0.0.1').pathname;
    if (req.method === 'POST' && path === '/__address_report') {
      let body = '';
      for await (const chunk of req) {
        body += chunk;
        if (body.length > 32000) return res.writeHead(413).end();
      }
      res.writeHead(204).end();
      try { report(JSON.parse(body)); } catch { report({ error: 'Некорректный отчёт Chromium' }); }
    } else if (req.method === 'GET' && path === '/__addresses') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
      res.end('<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="/kyiv/view.css"><body>'
        + '<script type="module">(' + browserFixture.toString() + ')()</script>');
    } else if (req.method === 'GET' &&
      /^\/(?:kyiv\/[\w.]+|app\/ui\/icons\.js|vendor\/three\.module\.min\.js|data\/(?:kyiv2019|atlas\/newyork)\/[\w.-]+)$/.test(path)) {
      try {
        const body = read(path.slice(1));
        res.writeHead(200, { 'Content-Type': path.endsWith('.js') ? 'text/javascript' :
          path.endsWith('.css') ? 'text/css' : 'application/octet-stream' }).end(body);
      } catch { res.writeHead(404).end(); }
    } else res.writeHead(404).end();
  });
  try {
    server.listen(0, '127.0.0.1');
    await once(server, 'listening');
    const args = [
      '--headless', '--disable-gpu', '--disable-dev-shm-usage', '--no-first-run',
      '--disable-background-networking', '--user-data-dir=' + profile,
    ];
    // Only needed for isolated runners without Chromium's process sandbox.
    if (process.env.CHROMIUM_NO_SANDBOX === '1') args.push('--no-sandbox');
    args.push('http://127.0.0.1:' + server.address().port + '/__addresses');
    child = spawn(chromium, args, { stdio: ['ignore', 'ignore', 'pipe'] });
    let stderr = '';
    child.stderr.on('data', (data) => { stderr = (stderr + data).slice(-2400); });
    child.once('error', (error) => report({ error: String(error) }));
    child.once('exit', (code) => report({ error: 'Chromium exited: ' + code + '\n' + stderr }));
    timeout = setTimeout(() => report({ error: 'Browser fixture timed out\n' + stderr }), 90000);
    const checked = await result;
    assert(!checked.error, checked.error);
    console.log('Chromium: reload, order, gallery, late response, failure/retry, dossier and floors', checked);
  } finally {
    clearTimeout(timeout);
    server.closeAllConnections();
    server.close();
    if (child && child.exitCode == null && child.signalCode == null && child.pid) {
      const closed = once(child, 'close');
      child.kill();
      await closed;
    }
    rmSync(profile, { recursive: true, force: true, maxRetries: 4 });
  }
}

if (process.argv[2] === '--chromium') {
  await launchFixture();
  process.exit(0);
}
const cities = JSON.parse(read('data/cities.json')).cities.map((c) => c.id);
const city = cityKey(process.argv[2]);
if (!city) {
  for (const id of cities) {
    const result = spawnSync(process.execPath, ['--expose-gc', fileURLToPath(import.meta.url), id],
      { encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr);
    process.stdout.write(result.stdout);
  }
  process.exit(0);
}
assert(cities.includes(city));
globalThis.window = { atlasCity: city };
const { profile } = await import('../../viewer/kyiv/cities.js');
const { buildings } = await import('../../viewer/kyiv/architecture.js');
const { readCell, root: dir, makeGround } = await import('../../viewer/kyiv/ground.js');
const idx = JSON.parse(read(dir + 'index.json'));
const { height } = makeGround(idx, read(dir + 'relief.bin'));
if (profile.hero) {
  profile.x = (profile.hero[2] - idx.origin[1]) * idx.k[0];
  profile.z = (idx.origin[0] - profile.hero[1]) * idx.k[1];
}
const zones = [...zonesFor(city).values()];
const ids = zones.flatMap((z) => z.ids);
assert.equal(new Set(ids).size, ids.length);
const source = read('../data/world/migration.toml').toString().split('[[city]]')
  .find((s) => s.includes('id = "' + (city === 'newyork' ? 'new_york' : city) + '"'));
assert.deepEqual(zones.map((z) => z.district).sort(),
  JSON.parse(source.match(/^districts = (.+)$/m)[1]).sort());

let requests = 0, bytes = 0;
globalThis.fetch = async (file) => {
  const body = read(file);
  requests++;
  bytes += body.length;
  return new Response(body);
};
function sample(zone, n) {
  const place = { city, district: zone.district };
  return {
    seed: 7101,
    residents: Array.from({ length: n }, (_, i) => ({ ...place, id: i + 1, alive: true })),
    businesses: ['food_venue', 'online_store', 'software_startup'].map((archetype, i) =>
      ({ ...place, id: i + 1, open: true, archetype })),
  };
}
const key = (slot) => roomId(slot.building, slot.floor, slot.index);
const bind = (world, stock, name = city) => allocate(roster(world, name), stock);
function exercise(stock, reloaded) {
  const { zone, slots } = stock;
  const world = sample(zone, Math.min(30, slots.flat.length));
  const before = bind(world, stock);
  assert.deepEqual(bind({ ...world, seed: String(world.seed) }, stock), before);
  assert.equal(before.rooms.size, world.residents.length + 3);
  assert.equal(before.actors.size, before.rooms.size);
  for (const [who, slot] of before.actors) {
    const [kind, id] = who.split('/');
    const { home, plan } = stock.plans.get(slot.building);
    assert.equal(before.rooms.get(key(slot)).id, Number(id));
    assert(slot.floor >= 1 && slot.floor <= plan.floors && plan.units[slot.index].area >= 18);
    assert.equal(unitType(home, slot.floor, slot.index).kind, kind);
  }
  const other = structuredClone(world);
  other.residents.reverse();
  other.businesses.reverse();
  other.digest = 'changed';
  other.date = '2020-01-01';
  const after = bind(other, reloaded);
  assert.deepEqual(before, after);
  // Visiting every floor, then looking up rooms in the opposite order cannot
  // consume a slot. Empty rooms must also be identical.
  const visit = (bindings, list) => new Map(list.map((slot) => [key(slot), bindings.rooms.get(key(slot))]));
  const list = Object.values(slots).flat();
  assert.deepEqual(visit(before, list), visit(after, list.reverse()));
  assert(list.length > before.rooms.size);
  const full = bind(sample(zone, slots.flat.length + 10), stock);
  assert.equal(full.rooms.size, slots.flat.length + 3);
  assert(!full.actors.has('flat/' + (slots.flat.length + 1)));
  for (const [actor, slot] of before.actors) assert.deepEqual(full.actors.get(actor), slot);

  assert.equal(bind(null, stock).rooms.size, 0);
  assert.equal(bind({ seed: 0 }, stock).rooms.size, 0);
  assert.equal(bind({ ...world, seed: 0 }, stock).rooms.size, before.rooms.size);
  const invalid = sample(zone, 1);
  invalid.residents.push({ ...invalid.residents[0], id: '1' }, null);
  invalid.businesses.push({ ...invalid.businesses[0], id: -1 });
  assert.equal(bind(invalid, stock).rooms.size, 4);
  delete invalid.residents[0].alive;
  delete invalid.businesses[0].open;
  assert.equal(bind(invalid, stock).rooms.size, 2);
  assert.equal(bind({ ...world, seed: undefined }, stock).rooms.size, 0);
  assert.equal(bind(world, null).rooms.size, 0);
  assert.equal(bind(world, stock, 'another-city').rooms.size, 0);
  const changed = sample(zone, 1);
  changed.residents[0].alive = false;
  changed.businesses[0].closed = '2020-01-01';
  changed.businesses[1].open = false;
  changed.businesses[2].district = 'unknown';
  assert.equal(bind(changed, stock).rooms.size, 0);
  // Changing the business type is a move, not a second branch.
  changed.businesses[1].open = true;
  changed.businesses[1].archetype = 'food_venue';
  const reopened = bind(changed, stock);
  assert.equal(reopened.rooms.size, 1);
  assert(reopened.actors.has('cafe/2') && !reopened.actors.has('shop/2'));
  const duplicates = sample(zone, 1);
  duplicates.residents.push({ ...duplicates.residents[0], city: 'other' });
  duplicates.businesses.push(...duplicates.businesses.map((b) => ({ ...b, open: false })));
  assert.equal(bind(duplicates, stock).rooms.size, 0);

  const inferred = sample(zone, 1);
  for (const b of inferred.businesses) {
    delete b.city;
    b.owner = 1;
  }
  inferred.residents[0].city = 'elsewhere';
  inferred._by = new Map([[1, inferred.residents[0]]]);
  const ambiguous = ['center', 'north', 'south'].includes(zone.district);
  assert.equal(bind(inferred, stock).rooms.size, ambiguous ? 0 : 3);
  if (city === 'newyork') {
    for (const r of [...other.residents, ...other.businesses]) r.city = 'new_york';
    assert.deepEqual(bind(other, stock, 'new_york').actors, before.actors);
    assert.deepEqual(bind(other, stock, 'newyork').actors, before.actors);
    for (const r of [...other.residents, ...other.businesses]) {
      r.city_id = 'newyork';
      delete r.city;
    }
    assert.deepEqual(bind(other, stock, 'new_york').actors, before.actors);
  }
}
// Stress different occupancies with sparse IDs. Update the roster in one
// batch so every permitted reopening sees exactly the same final snapshot.
// Control from the first draft (395b308); the fixture contains one district
// and already sorted IDs, so we only need the previous residential probe.
function firstDraft(world, stock) {
  const prefix = JSON.stringify([JSON.stringify([null, world.seed]), stock.zone.city, stock.zone.district, 'flat']) + '/';
  const slots = stock.slots.flat;
  const taken = new Set();
  const actors = new Map();
  for (const r of world.residents) {
    if (!r.alive) continue;
    let hash = 2166136261;
    for (const char of prefix + r.id) hash = Math.imul(hash ^ char.charCodeAt(0), 16777619);
    let i = (hash >>> 0) % slots.length;
    while (taken.has(i)) i = (i + 1) % slots.length;
    taken.add(i);
    actors.set('flat/' + r.id, slots[i]);
  }
  return { actors };
}

function turnover(stock, seed, n, sparse, bindFixture = bind) {
  const before = sample(stock.zone, n);
  before.seed = seed;
  let id = 0, state = seed;
  function nextId() {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    id += sparse ? 1 + ((state >>> 16) % 21) : 1;
    return id;
  }
  for (const r of before.residents) r.id = nextId();
  const changed = { ...before,
    residents: before.residents.map((r, i) => (i + 1) % 10 === 0 ? { ...r, alive: false } : r),
  };
  for (let i = 0; i < Math.floor(n / 10); i++)
    changed.residents.push({ ...before.residents[0], id: nextId() });
  const first = bindFixture(before, stock), second = bindFixture(changed, stock);
  for (const result of [first, second])
    assert.equal([...result.actors.keys()].filter((id) => id.startsWith('flat/')).length, n);
  return changed.residents.slice(0, n).filter((r) =>
    r.alive && key(first.actors.get('flat/' + r.id)) !== key(second.actors.get('flat/' + r.id))
  ).length;
}

function measure(stock, start, heap, cpu) {
  const world = sample(stock.zone, 400);
  const first = bind(world, stock);
  const elapsed = performance.now() - start;
  const cost = process.cpuUsage(cpu);
  const delta = process.memoryUsage().heapUsed - heap;
  globalThis.gc?.();
  const retained = process.memoryUsage().heapUsed - heap;
  assert.equal(requests, 1);
  const moved = turnover(stock, 7101, 400, false);
  assert.equal(moved, 0, 'No collisions when the consecutive IDs fit in capacity');
  const n = Math.floor(stock.slots.flat.length * .97);
  const series = (control) => Array.from({ length: 12 }, (_, i) => turnover(stock, 8100 + i, n, true, control));
  const sparse = series(bind);
  const baseline = series(firstDraft);
  const sum = (counts) => counts.reduce((a, b) => a + b, 0);
  assert(sum(sparse) < sum(baseline), 'The sparse stress series must move fewer residents than the first draft');
  const large = sample(stock.zone, 10000);
  for (const r of large.residents) r.district = zones[r.id % zones.length].district;
  const times = [];
  for (let i = 0; i < 31; i++) {
    const t = performance.now();
    bind(large, stock);
    times.push(performance.now() - t);
  }
  times.sort((a, b) => a - b);
  console.log('New York: 1 archive / ' + idx.cells.length + ' cells in atlas', {
    bytes,
    plans: stock.plans.size,
    coldMs: +elapsed.toFixed(2),
    coldCpuMs: +((cost.user + cost.system) / 1000).toFixed(2),
    heapDeltaMiB: +(delta / 2 ** 20).toFixed(2),
    gcDeltaMiB: globalThis.gc ? +(retained / 2 ** 20).toFixed(2) : null,
    median10kMs: +times[15].toFixed(2),
    p95_10kMs: +times[29].toFixed(2),
    movedOf360: moved,
    sparseSurvivors: 12 * (n - Math.floor(n / 10)),
    sparseMoved: sum(sparse),
    sparseFirstDraft: sum(baseline),
    sparseWorst: Math.max(...sparse),
  });
}

const counts = { flat: 0, cafe: 0, shop: 0, office: 0 };
let previous;
for (const zone of zones) {
  assert(idx.cells.includes(zone.cell));
  if (!previous && city === 'newyork') globalThis.gc?.();
  const heap = process.memoryUsage().heapUsed;
  const cpu = process.cpuUsage();
  const start = performance.now();
  const data = await readCell(zone.cell, new AbortController().signal);
  const b = data.b.filter(([id]) => zone.ids.includes(id));
  const { mesh, homes } = buildings({ b }, () => 0, false, true);
  mesh.geometry.dispose();
  const stock = inventory(zone, idx.districts, homes);
  assert(stock, city + ' / ' + zone.district);
  if (city === 'newyork' && !previous) measure(stock, start, heap, cpu);
  const actual = buildings({ b: b.reverse() }, height, true, true);
  actual.mesh.geometry.dispose();
  const reloaded = inventory(zone, [...idx.districts].reverse(), actual.homes);
  assert.deepEqual(reloaded.slots, stock.slots);
  const { home } = reloaded.plans.get(zone.ids[0]);
  assert.equal(verifiedPlan(stock, home), stock.plans.get(home.id).plan);
  assert.equal(verifiedPlan(stock, { ...home, x: home.x + 1 }), null);
  const poly = home.poly.map((p, i) => i ? p : { x: p.x, y: p.y + .0001 });
  assert.equal(verifiedPlan(stock, { ...home, poly }), null);
  for (const change of [{ name: 'Not anonymous' }, { type: 'garage' }, { floors: Infinity }])
    assert.equal(inventory(zone, idx.districts, [{ ...homes[0], ...change }, ...homes.slice(1)]), null);
  assert.equal(inventory(zone, idx.districts, homes.slice(1)), null);
  assert.equal(inventory(zone, [], homes), null);
  assert.equal(inventory(zone, idx.districts, [...homes, homes[0]]), null);
  exercise(stock, reloaded);
  if (previous) {
    const moved = sample(zone, 1);
    assert.equal(bind(moved, previous).rooms.size, 0);
    assert.equal(bind(moved, stock).rooms.size, 4);
  }
  previous = stock;
  for (const [kind, slots] of Object.entries(stock.slots)) counts[kind] += slots.length;
}
// Congruent IDs all request the same first room. Even composite capacities
// must fill, and adding higher IDs must not displace the prior actors.
for (const n of [1, 2, 4, 6, 12, 15, 16, 36, 49, 63]) {
  const flat = Array.from({ length: n }, (_, index) => ({ building: 1, floor: 1, index }));
  const stock = { zone: previous.zone, slots: { flat } };
  const fixture = sample(previous.zone, n + 1);
  for (const r of fixture.residents) r.id *= n;
  const full = bind(fixture, stock);
  assert.equal(full.rooms.size, n);
  assert(!full.actors.has('flat/' + n * (n + 1)));
  fixture.residents.reverse();
  assert.deepEqual(bind(fixture, stock), full);
}
assert.equal(worldKey({ seed: 'x' }), null);
assert.equal(worldKey({ seed: -1 }), null);
assert.equal(worldKey({ seed: 1, world_id: 'save-1' }), worldKey({ seed: 2, world_id: 'save-1' }));
assert.notEqual(worldKey({ seed: 1, world_id: 'save-1' }), worldKey({ seed: 1, world_id: 'save-2' }));
const gallery = sample(previous.zone, 10000).residents;
gallery[9980].name = 'Алёна';
assert.equal(galleryPage(gallery, '', 0).rows.length, galleryPageSize);
assert.equal(galleryPage(gallery, '', 10 ** 3).rows.at(-1).id, 10000);
assert.equal(galleryPage(gallery, ' № 7142 ', 9).rows[0].id, 7142);
assert.equal(galleryPage(gallery, 'АЛЕНА', 9).rows[0].id, 9981);
assert.equal(galleryPage(gallery, '#99999', 9).total, 0);
const world = sample(previous.zone, 40);
const a = bind(world, previous);
const b = bind({ ...world, seed: 7102 }, previous);
assert.notDeepEqual(a.actors, b.actors);
assert.deepEqual(bind(world, previous), a);
// Same seed and IDs never preserve references or names from another snapshot.
const renamed = structuredClone(world);
for (const r of renamed.residents) r.name = 'new ' + r.id;
const refreshed = bind(renamed, previous);
for (const [id, room] of refreshed.actors)
  if (id.startsWith('flat/')) assert.equal(refreshed.rooms.get(key(room)).name, 'new ' + id.slice(5));
assert.notDeepEqual(bind({ ...world, world_id: 'second' }, previous).actors, a.actors);
const total = Object.values(counts).reduce((n, x) => n + x, 0);
console.log(city, { districts: zones.length, buildings: ids.length, slots: total, ...counts }, 'OK');
