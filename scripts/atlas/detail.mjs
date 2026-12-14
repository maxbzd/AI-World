// Geometric regressions independent of the browser and time of day.
import assert from 'node:assert/strict';
import { Group, Vector3 } from '../../viewer/vendor/three.module.min.js';
globalThis.window = { atlasCity: 'newyork' };
const { crownGeometry } = await import('../../viewer/kyiv/canopy.js');
const { equipment } = await import('../../viewer/kyiv/survey.js');
const { districtLandmarks, customSites } = await import('../../viewer/kyiv/boroughSites.js');

const canopy = crownGeometry();
assert.equal(canopy.index.count, 16 * 3);
assert(canopy.attributes.uv.count === canopy.attributes.position.count);
for (let i = 0; i < canopy.attributes.uv.count; i++) {
  const uv = canopy.attributes.uv;
  assert(uv.getX(i) >= 2 && uv.getX(i) <= 3);
  assert(uv.getY(i) >= 0 && uv.getY(i) <= 1);
}
for (const i of canopy.index.array) assert(i < canopy.attributes.position.count);
assert(canopy.attributes.position.array.every(Number.isFinite));

// A sloped roof is ineligible. The equipment must fit inside the chosen
// triangle even when the architect's orientation differs from its edges.
const units = [],
  barrels = [];
equipment([0, 20, 0, 24, 20, 0, 0, 28, 18], 0, 3, 0.64, units, barrels);
assert.equal(units.length, 0);
for (let i = 0; i < 80; i++) {
  units.length = barrels.length = 0;
  equipment([0, 20, 0, 24, 20, 0, 0, 20, 18], 0, 3, i / 80, units, barrels, i * 0.78);
  assert(units.length > 0);
  const check = (x, z, matrix) => {
    const point = new Vector3(x, 0, z).applyMatrix4(matrix);
    assert(point.x >= 0 && point.z >= 0 && point.x / 24 + point.z / 18 <= 1);
    assert(point.y > 19.5);
  };
  for (const [m] of units) for (const x of [-0.5, 0.5]) for (const z of [-0.5, 0.5]) check(x, z, m);
  for (const [m] of barrels)
    for (let j = 0; j < 10; j++) check(Math.cos((j * Math.PI) / 5), Math.sin((j * Math.PI) / 5), m);
}
assert(customSites.has(496332538));
for (const [x, z] of [
  [-1474, -3830],
  [11357, -5514.5],
]) {
  const group = new Group();
  let boxes = 0;
  const props = {
    box(...args) {
      assert(args.every(Number.isFinite));
      boxes++;
    },
  };
  districtLandmarks(x, z, 550, group, props, () => 5, {});
  assert(boxes > 12 && group.children.length > 0);
  for (const mesh of group.children) {
    const { position, color } = mesh.geometry.attributes;
    assert(position.count === color.count && position.count % 3 === 0);
    assert(position.array.every(Number.isFinite));
  }
}
console.log('Crown mesh, 80 roof fits, Washington Square and Unisphere passed');

// The near and middle rings share the facade shader. Switching detail must
// keep bay counts, finish seeds and normals stable, including courtyard walls.
const { buildings } = await import('../../viewer/kyiv/architecture.js');
const shell = [0, 0, 260, 0, 260, 170, 0, 170];
const court = [51, 54, 99, 54, 99, 113, 51, 113];
const cell = { b: [[412997, 'apartments', 5, 0, '', 'flat', '', shell, [court]]] };
const low = buildings(cell, () => 4, false, false);
const near = buildings(cell, () => 4, false, true);
const attrs = near.mesh.geometry.attributes;
assert.equal(near.homes.length, 1);
assert.equal(low.homes.length, 0);
assert.equal(attrs.position.count, attrs.finish.count);
assert.equal(attrs.finish.itemSize, 4);
assert(attrs.finish.array instanceof Uint8Array);
assert.deepEqual(attrs.finish.array, low.mesh.geometry.attributes.finish.array);
assert.equal(new Set(Array.from({ length: 32 }, (_, i) => attrs.finish.getX(i))).size, 1);
for (let i = 0; i < 32; i += 4) {
  assert.equal(attrs.finish.getY(i), attrs.uv.getX(i + 1));
  assert.equal(attrs.finish.getZ(i), 5);
  assert(attrs.finish.getW(i) > 0);
}
console.log('Shared facade attributes and courtyard bays passed');

// 8 walls plus a rectangular roof with a courtyard. Preserve the
// winding at seams and use four vertices per wall instead of six.
const index = near.mesh.geometry.index;
assert.equal(index.count, 8 * 6 + 8 * 3);
assert.equal(attrs.position.count, 8 * 4 + 8);
assert.equal(attrs.color.normalized, true);
assert(attrs.color.array instanceof Uint16Array);
for (let i = 0; i < index.count; i++) assert(index.getX(i) < attrs.position.count);
for (let i = 0; i < 8; i++) {
  assert.deepEqual(
    Array.from(index.array.slice(i * 6, i * 6 + 6)),
    [0, 1, 2, 2, 3, 0].map((n) => i * 4 + n),
  );
}
assert(attrs.normal.array.every(Number.isFinite));
// The NYC street profile overrides pitched roof tags with flat roofs.
const nyRoof = buildings({ b: [[29, 'house', 2, 0, '', 'hipped', '', shell]] }, () => 0, false, true);
assert.equal(nyRoof.mesh.geometry.index.count, 4 * 6 + 6);
