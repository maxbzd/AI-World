// Run: node scripts/atlas/addresses.mjs [newyork]. Uses only shipped packs and
// synthetic snapshots. A fresh module graph per city, just like a new iframe.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { allocate, inventory, matches, roomId, roster } from '../../viewer/kyiv/addresses.js';
import { cityKey, zonesFor } from '../../viewer/kyiv/venues.js';
import { unitType } from '../../viewer/kyiv/floorplan.js';

const root = new URL('../../viewer/', import.meta.url);
const read = (file) => readFileSync(new URL(file, root));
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
function measure(stock, start, heap, cpu) {
  const world = sample(stock.zone, 400);
  const first = bind(world, stock);
  const elapsed = performance.now() - start;
  const cost = process.cpuUsage(cpu);
  const delta = process.memoryUsage().heapUsed - heap;
  globalThis.gc?.();
  const retained = process.memoryUsage().heapUsed - heap;
  const changed = sample(stock.zone, 440);
  for (const r of changed.residents) if (r.id <= 400 && r.id % 10 === 0) r.alive = false;
  const second = bind(changed, stock);
  let moved = 0;
  for (const r of changed.residents.filter((r) => r.alive && r.id <= 400)) {
    const id = 'flat/' + r.id;
    if (key(first.actors.get(id)) !== key(second.actors.get(id))) moved++;
  }
  assert(moved <= 36, 'At least 90% of survivors should stay in this fixture');
  assert.equal(requests, 1);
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
  const { home, plan } = reloaded.plans.get(zone.ids[0]);
  assert(matches(stock, home, plan));
  assert(!matches(stock, { ...home, x: home.x + 1 }, plan));
  assert(!matches(stock, home, { ...plan, outline: '' }));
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
