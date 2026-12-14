import assert from 'node:assert/strict';
import {
  walkingLine,
  contains,
  lanes,
  streets,
  directionFor,
  stopLine,
} from '../../viewer/kyiv/streetscape.js';
import { istiklal, vehicle } from '../../viewer/kyiv/curbside.js';
import { escapeStairs } from '../../viewer/kyiv/storefront.js';

const cross = ['secondary', 110, false, 'First', [0, -440, 0, 0, 0, 460], true];
const side = ['residential', 60, false, 'Place', [-450, 0, 0, 0, 450, 0], false];
const cell = (...r) => ({ data: { r } });
const road = streets(
  [cell(cross, side), cell(side, cross, ['primary', 60, false, 'Place', [450, 0, 0, 0], false])],
  0,
  0,
);
assert.equal(road.segments.length, 4);
assert.equal(road.junctions.length, 1);
assert.equal(road.junctions[0].arms.length, 4);
assert.equal(road.junctions[0].clearance, 6.5);
assert.equal(road.clear(6, 0, 1), false);
assert.equal(road.clear(8, 8, 1), true);
assert.equal(road.frontage(21, -9, 0).name, 'Place');
assert.equal(road.frontage(21, -9, Math.PI), null);
const overpass = [...side];
overpass[2] = true;
assert.equal(streets([cell(cross, overpass)], 0, 0).junctions.length, 0);
assert.equal(streets([cell(side)], 0, 0).junctions.length, 0);
assert.equal(streets([cell(side, cross)], 900, 900).segments.length, 0);
for (const w of [5, 6, 8, 10, 11, 14]) {
  for (const one of [true, false]) {
    const { centres, lines } = lanes(w, one);
    for (const c of centres) {
      assert(Math.abs(c) < 0.5);
      for (const offset of lines) assert(Math.abs(c - offset) * w > 1.15);
    }
  }
}
assert.equal(lanes(11, true).centres.length, 3);
assert.equal(lanes(6, true).centres.length, 2);
const square = (r) =>
  [
    [-r, -r],
    [-r, r],
    [r, r],
    [r, -r],
  ].map(([x, y]) => ({ x, y }));
const house = { poly: square(8), holes: [square(2)] };
assert(contains(house, 3, -5));
assert(!contains(house, 0, 1));
assert(!contains(house, 9, 1));

let pieces = 0;
const B = (...args) => {
  assert(args.slice(0, 6).every(Number.isFinite));
  assert(args.slice(3, 6).every((x) => x > 0));
  pieces++;
};
const draw = {
  B,
  add(geo, ...args) {
    if (geo) assert(geo.attributes.position.array.every(Number.isFinite));
    B(...args);
  },
};
for (const [bus, r, taxi] of [
  [true, 0.1, false],
  [false, 0.1, true],
  [false, 0.51, false],
  [false, 0.93, false],
]) {
  const prev = pieces;
  assert.equal(
    vehicle(draw, bus, () => r, 0.25),
    taxi,
  );
  assert(pieces - prev >= 20);
}
escapeStairs(draw, 3.1, 8);
assert(pieces > 300);
console.log('Street network, lane layout, courtyard exclusion, vehicle and stair geometry OK');

const { traffic, aspect } = await import('../../viewer/kyiv/streetTraffic.js');
const grid = traffic(road, (x, z) => 0.07 * x + 0.02 * z);
const first = road.segments.find((s) => s.a.z === -44);
const east = road.segments.find((s) => s.a.x === -45);
const bus = grid.spawn(first, 0, 21, true);
const following = grid.spawn(first, 0, 4, false);
const sedan = grid.spawn(east, 0.25, 14, false);
assert.equal(bus.route.stops.length, 1);
assert.equal(bus.route.len, 90);
assert.notEqual(bus.route.stops[0].group, sedan.route.stops[0].group);
let redWaits = 0,
  summary = {};
for (let frame = 1; frame <= 3800; frame++) {
  const t = frame * 0.04;
  assert(!(aspect(t, 0) === 'green' && aspect(t, 1) === 'green'));
  const before = [bus.at, following.at, sedan.at];
  grid.step(t, 0.04, summary);
  for (const [i, c] of [bus, following, sedan].entries()) {
    const d = (c.at - before[i] + c.route.len) % c.route.len;
    assert(d <= 0.34);
    const stop = c.route.stops[0];
    if (aspect(t, stop.group) === 'red') {
      const line = stop.at - c.half;
      if (before[i] < line - 0.001) assert(c.at < line + 0.001);
      if (Math.abs(c.at - line) < 0.01 && c.speed < 1e-6) redWaits++;
    }
    assert(Math.abs(c.dy - 0.07 * c.dx - 0.02 * c.dz) < 1e-6);
    assert(Math.abs(c.cos * c.cos + c.sin * c.sin - 1) < 1e-6);
  }
  const gap = Math.abs(bus.at - following.at);
  assert(Math.min(gap, bus.route.len - gap) > bus.half + following.half + 1);
}
assert(redWaits > 60 && summary.crossings > 9);
console.log('Traffic, 152s', summary);

const split = ['residential', 60, false, 'Short', [-440, 0, -95, 0, -40, 0, 0, 0, 51, 0, 410, 0], false];
const joined = streets([cell(split, cross)], 0, 0, true);
assert.equal(joined.segments.length, 4);
assert.equal(joined.junctions[0].arms.length, 4);
assert(joined.segments.every((p) => p.len >= 41));

// An eastbound vehicle in London must occupy the north side of the
// road. At the reverse end the entire stop-line frame rotates by pi.
const british = streets([cell(side, cross)], 0, 0, true, 'london');
const trafficUK = traffic(british, () => 0);
const street = british.segments.find((s) => s.a.x === -45);
assert.equal(directionFor(false, -0.25, true), 1);
assert.equal(directionFor(false, 0.25, true), -1);
assert.equal(directionFor(true, -1 / 3, true), 1);
assert.equal(street.tracks.get(-0.25).dir, 1);
assert.equal(street.tracks.get(0.25).dir, -1);
assert.equal(stopLine(6, true, false, true), null);
assert(stopLine(6, false, false, true).z > 0);
assert(stopLine(6, false, false, false).z < 0);
const coach = trafficUK.spawn(street, -0.25, 12, true);
const opposite = trafficUK.spawn(street, 0.25, 14, false);
for (let i = 1; i <= 950; i++) {
  trafficUK.step(0.04 * i, 0.04, summary);
  assert(coach.z + coach.dz < 0 && opposite.z + opposite.dz > 0);
}
assert(summary.crossings >= 2);
const foot = ['pedestrian', 42, false, 'Walk', [-240, 0, 240, 0], false];
const rails = ['tram', 20, false, 'Tram', [-240, 0, 240, 0], false];
const pedestrian = streets([cell(foot, rails, foot)], 0, 0, true, 'prague');
assert.equal(pedestrian.walks.length, 1);
assert.equal(pedestrian.tracks.length, 1);
assert.equal(pedestrian.frontage(0, -5, 0).kind, 'pedestrian');
assert.equal(traffic(pedestrian, () => 0).routes.length, 0);
console.log('Left-hand traffic, stop lines, pedestrian zone and tram rails OK');
const boulevard = streets(
  [cell(['pedestrian', 60, false, 'İstiklal Caddesi', [160, 12, -160, -8], false], rails)],
  0,
  0,
  true,
  'istanbul',
);
const shared = walkingLine(boulevard.walks[0], boulevard.tracks);
assert(shared.shared && shared.u === -1 && shared.a.z === 0 && shared.b.z === 0 && shared.len === 32);
const tramDraw = { city: 'istanbul', B() {}, frame() {}, add() {} };
const shuttles = [];
assert.equal(
  istiklal(
    boulevard,
    tramDraw,
    (x) => 0.05 * x,
    0,
    0,
    (s) => shuttles.push(s),
  ),
  1,
);
assert.equal(shuttles[0].shuttle, 18);
assert.equal(shuttles[0].sample(10), 0.5);
assert.equal(shuttles[1], null);
assert.equal(
  istiklal(
    pedestrian,
    tramDraw,
    () => 0,
    0,
    0,
    () => {},
  ),
  0,
);
