// CPU-side checks of the same trajectories, instance buffers and vessel
// uniforms used in WebGL. Run with Node 22+ from any working directory.
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import assert from 'node:assert/strict';
import { Group, Vector3, Vector4 } from '../../viewer/vendor/three.module.min.js';

globalThis.window = { atlasCity: 'newyork' };
const { mobility } = await import('../../viewer/kyiv/mobility.js');
const load = (name) =>
  JSON.parse(gunzipSync(readFileSync(new URL('../../viewer/data/atlas/newyork/' + name, import.meta.url))));
const data = load('life.bin');
const vessels = { value: Array.from({ length: 5 }, () => new Vector4()) };
const live = mobility(data, (x, z) => 5 + 0.001 * x + 0.002 * z, {
  vessels,
  night: { value: 1 },
  dusk: { value: 0 },
});
assert.equal(live.decks.length, data.routes.filter((r) => r[2]).length);
const eye = new Vector3(-1500, 300, -1150);
for (const t of [0, 0.1, 17, 28, 65, 172, 350, 985, 3600]) {
  live.sync(t, 1750, eye);
  for (const mesh of live.group.children) {
    assert(mesh.count > 0 && mesh.count <= mesh.instanceMatrix.count);
    assert(mesh.instanceMatrix.array.subarray(0, mesh.count * 16).every(Number.isFinite));
  }
}
// Bin water triangles so the full ferry circuit can be tested cheaply.
function region(triangles) {
  const cells = new Map(),
    index = (x) => Math.floor(x / 100);
  for (let i = 0; i < triangles.length; i += 6) {
    const [x, y, u, v, p, q] = triangles.slice(i, i + 6).map((n) => n / 10);
    if (
      Math.max(x, u, p) < -4100 ||
      Math.min(x, u, p) > -320 ||
      Math.max(y, v, q) < -2800 ||
      Math.min(y, v, q) > 850
    )
      continue;
    const det = (u - x) * (q - y) - (v - y) * (p - x);
    if (!det) continue;
    const test = (a, b) => {
      const h = ((a - x) * (q - y) - (b - y) * (p - x)) / det,
        k = ((u - x) * (b - y) - (v - y) * (a - x)) / det;
      return h >= -1e-7 && k >= -1e-7 && h + k <= 1.0000001;
    };
    for (let a = index(Math.min(x, u, p)); a <= index(Math.max(x, u, p)); a++)
      for (let b = index(Math.min(y, v, q)); b <= index(Math.max(y, v, q)); b++) {
        const id = a * 10000 + b;
        if (!cells.has(id)) cells.set(id, []);
        cells.get(id).push(test);
      }
  }
  return (x, z) => cells.get(index(x) * 10000 + index(z))?.some((f) => f(x, z));
}
const { surface, decks } = load('shore.bin');
const water = region(surface),
  pier = region(decks);
for (let t = 0; t <= 800; t++) {
  live.sync(t, 8100, eye);
  for (const { x, y: z, z: yaw, w: size } of vessels.value) {
    for (const along of [-19, 0, 19])
      for (const across of [-5, 5]) {
        const u = x + size * (along * Math.cos(yaw) + across * Math.sin(yaw));
        const v = z + size * (-along * Math.sin(yaw) + across * Math.cos(yaw));
        assert(water(u, v) && !pier(u, v), 'Ferry outside channel at ' + [t, u, v]);
      }
  }
}
console.log('Live batches and ferry routes passed', live.counts);

// The three new bridge decks are sampled by the same local lane renderer.
const { districtLandmarks } = await import('../../viewer/kyiv/boroughSites.js');
for (const [x, z] of [
  [-5510, 10033],
  [580, -1889],
  [2310, -6573],
]) {
  const uniforms = { night: { value: 1 }, dusk: { value: 0 } };
  const props = {
    box(...args) {
      assert(args.every(Number.isFinite));
    },
  };
  const height = () => 5;
  const bridges = districtLandmarks(x, z, 3200, new Group(), props, height, uniforms);
  assert.equal(bridges.length, 1);
  const [[points, width]] = bridges;
  assert(width >= 25 && points.length > 90 && points.flat().every(Number.isFinite));
  const traffic = mobility({ routes: [], walks: [], local: true, bridges }, height, uniforms);
  assert(traffic.counts.cars > 50 && !traffic.counts.trains && !traffic.counts.ferries);
  for (const t of [0, 13.5, 120, 2700]) {
    traffic.sync(t, 1180, new Vector3(x, 300, z));
    assert(traffic.group.children.some((m) => m.count > 0));
    for (const mesh of traffic.group.children) {
      assert(mesh.count <= mesh.instanceMatrix.count);
      assert(mesh.instanceMatrix.array.subarray(0, mesh.count * 16).every(Number.isFinite));
    }
  }
}
console.log('Three borough bridge routes passed');
