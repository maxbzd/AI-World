import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import '../../../viewer/app/knowledgecheck/evidence.js';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
const v=globalThis.Knowledge115.verify(input), docs=[...v.posts.values()];
assert.equal(docs.length,2);const [a,b]=docs.map(p=>p.target);
assert.notEqual(a.id,b.id);assert.equal(b.id,a.id+1);
for(const field of ['world_id','kind','version','author','source_seq','at_minute'])assert.equal(a[field],b[field]);
assert.deepEqual(docs.map(p=>v.resolve(p.target).text),['Репетиция кружка в субботу','Воскресный показ новых работ']);
assert.equal(v.actor,null);assert.equal(v.actions.length,0);
for(const change of [{author:b.author+1},{at_minute:b.at_minute+1},{id:a.id+3}]) {
 const bad=structuredClone(input);Object.assign(bad.posts[1].target,change);
 assert.throws(()=>globalThis.Knowledge115.verify(bad));
}
console.log(JSON.stringify({posts:[a.id,b.id],actor:a.author,sequence:a.source_seq,
    minute:a.at_minute,separate_targets:true,rejected:3,disclosed_personal:false}));
