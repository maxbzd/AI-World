// Trusted harness only: host authorization was performed by Index::page.
// A ranker result is not a read and is never a substitute for a new resolve.
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {search, pin, resolve} from './viewer/app/search/rank.js';
const {snapshot,query}=JSON.parse(readFileSync(0,'utf8'));
const w=snapshot.world_id;
const {hits}=search(snapshot,w,query,{},'duck');
const results=hits.map(({doc})=>{
    const ref=pin(doc);
    assert.equal(resolve(snapshot,w,ref),doc);
    for (const bad of [
        {...ref,target:{...doc.target,version:doc.target.version+1}},
        {...ref,target:{...doc.target,world_id:w+'x'}},
        {...ref,source_seq:ref.source_seq+1},
    ]) assert.equal(resolve(snapshot,w,bad),null);
    return {...ref,published_minute:doc.published_minute};
});
process.stdout.write(JSON.stringify(results));
