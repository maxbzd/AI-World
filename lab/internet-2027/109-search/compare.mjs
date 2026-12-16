import { benchmark, fixture, cases, rows } from './baseline.mjs';
import { search, strategies } from '../../../viewer/app/search/rank.js';
import assert from 'node:assert/strict';

const report = {};
for (const engine of Object.keys(strategies)) {
  const measure = snap=>benchmark((q,f)=>search(snap,snap.world_id,q,f,engine).hits.map(h=>h.doc.target.id));
  const result=measure(fixture());
  assert.deepEqual(measure(fixture([...rows].reverse())), result);
  assert.equal(result.top5.length, cases.length);
  report[engine] = result;
}
console.log(JSON.stringify(report));
