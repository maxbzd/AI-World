// Pass 36 controlled documents through actual #108 before ranking.
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { benchmark, fixture } from './baseline.mjs';
import { pin, resolve, search, strategies } from '../../../viewer/app/search/rank.js';
const {before,visible_after}=JSON.parse(readFileSync(process.argv[2]));
const after={...before, revision:before.revision+1,documents:before.documents.filter(d=>visible_after.includes(d.target.id))};
assert.equal(before.documents.length,36);
assert.equal(after.documents.length,35);
const stamp=pin(before.documents.find(d=>d.target.id===1));
assert.equal(resolve(after,before.world_id,stamp),null);
for (const engine of Object.keys(strategies)) {
  const top = (s,q,f)=>search(s,s.world_id,q,f,engine).hits.map(h=>h.doc.target.id);
  const results=benchmark((q,f)=>top(before,q,f));
  assert.deepEqual(results,benchmark((q,f)=>top(fixture(),q,f)));
  assert.deepEqual(top(before,'причалу',{}),[1]);
  assert.deepEqual(top(after,'причалу',{}),[]);
  console.log(JSON.stringify({engine, before:36, after:35, queries:50, rankingIdentical:true, revokedNotOpened:true}));
}
