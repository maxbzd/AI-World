import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createContext,runInContext} from 'node:vm';
import {performance} from 'node:perf_hooks';
import {resolve} from 'node:path';
const load=file=>{const c=createContext({});runInContext(readFileSync(resolve(file),'utf8'),c);return c.Knowledge115.verify};
const validators=process.argv.slice(2).map(load);assert.equal(validators.length,2);
const f=(batched)=>({format:'knowledgecheck/1',world_id:'stock-benchmark',scope:'0'.repeat(32),now:400,revision:440,posts:Array.from({length:400},(_,i)=>({target:{world_id:'stock-benchmark',kind:'post',id:i+1,version:1,source_seq:batched?1+Math.floor(i/4):i+1,author:1,at_minute:batched?Math.floor(i/4):i},topic:'Т'.repeat(128),text:'Я'.repeat(1024),link:null}))});
const payload=f(false),group=f(true),a=validators[0],b=validators[1];
assert.equal(a(payload).posts.size,400);assert.equal(b(payload).posts.size,400);
assert.throws(()=>a(group));assert.equal(b(group).posts.size,400);
for(let i=0;i<12;i++){a(payload);b(payload)}
const samples=[[],[]];
for(let round=0;round<48;round++)for(const n of (round%2?[0,1]:[1,0])){
 const t=performance.now();const out=validators[n](payload);const end=performance.now();assert.equal(out.posts.size,400);samples[n].push(end-t)
}
const metrics=r=>{r.sort((x,y)=>x-y);return {p50_ms:+r[23].toFixed(3),p95_ms:+r[45].toFixed(3)}};
console.log(JSON.stringify({local_load_only:true,rows:400,bytes:Buffer.byteLength(JSON.stringify(payload)),trials_per_mode:48,prior:metrics(samples[0]),candidate:metrics(samples[1]),grouped:{rows:400,events:100,prior:'reject',candidate:'accept'},node:process.version}));
