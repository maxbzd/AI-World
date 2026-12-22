import assert from 'node:assert/strict';
import { Vector2 } from '../../viewer/vendor/three.module.min.js';
import { floorplan, unitType } from '../../viewer/kyiv/floorplan.js';
import { companies, inhabitants, shift, ledger, companyKind, districtAt } from '../../viewer/kyiv/venues.js';
import { streets } from '../../viewer/kyiv/streetscape.js';
import { traffic } from '../../viewer/kyiv/streetTraffic.js';

const ring = (points) => points.map(([x, y]) => new Vector2(x, y));
const block = {
  id: 1729,
  x: 0,
  z: 0,
  floors: 27,
  poly: ring([
    [0, 0],
    [40, 0],
    [40, 30],
    [0, 30],
  ]),
  holes: [
    ring([
      [12, 10],
      [20, 10],
      [20, 18],
      [12, 18],
    ]),
  ],
  edges: [],
};
const floor = floorplan(block);
assert.equal(floor.floors, 27);
assert.equal(floor.gross, 1136);
assert(Math.abs(floor.units.reduce((sum, u) => sum + u.area, 0) + floor.hall.area - floor.gross) < 0.001);
assert.deepEqual(unitType(block, 2, 1), unitType(block, 2, 1));
assert.notEqual(unitType(block, 2, 1).seed, unitType(block, 26, 1).seed);
assert.equal(districtAt([[1754975, '', [[0, 0, 50, 0, 50, 50, 0, 50]]]], 4, 4), 'podilskyi');
assert.equal(shift('cafe', 7), true);
assert.equal(shift('cafe', 21), false);
assert.equal(shift('office', 10, { open: false }), false);
const mem = new Map(),
  storage = { getItem: (k) => mem.get(k), setItem: (k, v) => mem.set(k, v) };
const counter = ledger('a', storage);
for (let i = 0; i < 12; i++) assert(counter.sell());
assert(!counter.sell());
counter.supply(85);
counter.toggle();
assert(!counter.sell());
assert.equal(ledger('a', storage).data.stock, 12);
assert.equal(ledger('a', storage).data.sales, 12);
assert.equal(ledger('b', storage).data.sales, 0);
const world = {
  businesses: [
    { owner: 1, archetype: 'food_venue', district: 'podilskyi' },
    { owner: 2, archetype: 'software_startup' },
  ],
  residents: [
    { id: 1, city: 'kyiv', district: 'podilskyi' },
    { id: 2, city: 'new_york' },
  ],
};
world._by = new Map(world.residents.map((r) => [r.id, r]));
assert.equal(companies(world, 'kyiv', 'podilskyi').length, 1);
assert.equal(companies(world, 'kyiv', 'pecherskyi').length, 0);
assert.equal(inhabitants(world, 'newyork')[0].id, 2);
assert.equal(companyKind(companies(world, 'newyork')[0]), 'office');
const network = streets([{ data: { r: [['secondary', 92, false, 'Test', [0, 0, 0, 1200], false]] } }], 0, 0);
const flow = traffic(network, () => 0);
const bus = flow.spawn(network.segments[0], 0.25, 12, true);
const follower = flow.spawn(network.segments[0], 0.25, 0, false);
assert.equal(flow.platforms(() => true).length, 1);
let stats = {},
  stopped = 0;
for (let t = 0.1; t < 42; t += 0.1) {
  flow.step(t, 0.1, stats);
  if (bus.dwell > 0) {
    assert(Math.abs(bus.at - 60) < 0.1);
    stopped++;
  }
  const gap = Math.abs(bus.at - follower.at);
  assert(Math.min(gap, 120 - gap) > bus.half + follower.half + 1);
  assert(bus.passengers >= 0 && bus.passengers <= 46);
}
assert(stopped >= 25 && bus.visits >= 2 && stats.boarded > 0 && stats.dropped > 0);
console.log(
  'Floor areas, courtyard, storeys, company, household, shifts, inventory, bus dwell and headway OK',
  stats,
);
