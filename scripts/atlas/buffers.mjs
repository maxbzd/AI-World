// Run with node scripts/atlas/buffers.mjs. Sample the street camera in
// each city in isolation because the viewer selects a city at module load.
import fs from 'node:fs';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { gunzipSync } from 'node:zlib';
import assert from 'node:assert/strict';
const root = new URL('../../viewer/', import.meta.url);
const read = (file) => fs.readFileSync(new URL(file, root));
const cities = JSON.parse(read('data/cities.json')).cities.map((c) => c.id);
const city = process.argv[2];
if (!city) {
  const total = { cells: 0, buildings: 0, unindexed: 0, indexed: 0 };
  for (const id of cities) {
    const report = spawnSync(process.execPath, [fileURLToPath(import.meta.url), id], { encoding: 'utf8' });
    assert.equal(report.status, 0, report.stderr);
    const stats = JSON.parse(report.stdout);
    for (const k of Object.keys(total)) total[k] += stats[k];
    console.log(id, stats);
  }
  console.log('Total across views', total);
  process.exit(0);
}
assert(cities.includes(city));
globalThis.window = { atlasCity: city };
const { profile } = await import('../../viewer/kyiv/cities.js');
const { buildings } = await import('../../viewer/kyiv/architecture.js');
const { makeGround, clamp } = await import('../../viewer/kyiv/ground.js');
const dir = city === 'kyiv' ? 'data/kyiv2019/' : 'data/atlas/' + city + '/';
const index = JSON.parse(read(dir + 'index.json'));
const { height } = makeGround(index, read(dir + 'relief.bin'));
const locationFor = ([, lat, lon, r]) => [
  (lon - index.origin[1]) * index.k[0],
  (index.origin[0] - lat) * index.k[1],
  r,
];
if (profile.hero) [profile.x, profile.z] = locationFor(profile.hero);
const key = { newyork: 'corner', warsaw: 'polna' }[city] || 'terrace';
const [x, z, r] = city === 'kyiv' ? [-998.3, -7181.5, 58] : locationFor(profile.panoramas[key]);
const radius = city === 'newyork' ? clamp(600 + r * 0.52, 682, 1370) : clamp(860 + r * 0.76, 910, 1700);
const stats = { cells: 0, buildings: 0, unindexed: 0, indexed: 0 };
for (const id of index.cells) {
  const [i, j] = id.split('_').map(Number),
    s = index.size;
  const d = Math.hypot(x - clamp(x, i * s, (i + 1) * s), z - clamp(z, j * s, (j + 1) * s));
  if (d >= radius) continue;
  const file = city === 'kyiv' ? id : 'g' + Math.floor(i / 4) + '_' + Math.floor(j / 4);
  const chunk = JSON.parse(gunzipSync(read(dir + file + '.bin')));
  const cell = city === 'kyiv' ? chunk : chunk[id];
  const { geometry: g } = buildings(cell, height, false, d < 210).mesh;
  const n = g.attributes.position.count;
  for (const a of Object.values(g.attributes)) {
    assert.equal(n, a.count);
    assert(a.array.every(Number.isFinite));
    stats.indexed += a.array.byteLength;
  }
  assert.equal(g.index.count % 3, 0);
  assert(g.index.array.every((k) => k < n));
  stats.cells++;
  stats.buildings += cell.b.length;
  stats.indexed += g.index.array.byteLength;
  // Original per-corner layout: 11 floats (xyz, normal, rgb, uv), 4 style bytes.
  stats.unindexed += g.index.count * 48;
  g.dispose();
}
assert(stats.indexed < stats.unindexed);
console.log(JSON.stringify(stats));
