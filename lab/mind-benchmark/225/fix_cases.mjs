import assert from 'node:assert/strict';
import {webcrypto} from 'node:crypto';
globalThis.location={origin:'http://127.0.0.1'};
if(!globalThis.crypto)globalThis.crypto=webcrypto;
globalThis.addEventListener=()=>{};
globalThis.document={addEventListener(){}};
const storage=new Map();
globalThis.localStorage={getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
const result={scope:'real product JS from independent Git blobs; controlled synthetic HTTP and storage; not Rust/SQLite/Windows',cases:[]};
const note=(label,expected,observed)=>{assert.deepEqual(observed,expected,label);result.cases.push({label,observed})};
// An old unkeyed write is explicitly NOT made idempotent by a front-end marker.
const {prepareConfirmation:prepare}=await import('./money.mjs');
const ctx={scope:'copy-A',revision:1,minute:0,digest:'a'},cmd={ops:[{op:'add_cash',uah:13.37}]};
await assert.rejects(prepare('copy-B',ctx,cmd));note('196 rejects field from foreign copy',0,storage.size);
const p=await prepare('copy-A',ctx,cmd);const one=p.reserve(false);
const q=await prepare('copy-A',ctx,cmd);const replay=q.reserve(false);
note('196 retry after missing response preserves same key',true,one.confirmation.id===replay.confirmation.id);
const fresh=(await prepare('copy-A',ctx,cmd)).reserve(true);note('196 deliberate second confirmation distinct',false,one.confirmation.id===fresh.confirmation.id);
q.acknowledge();note('196 stale acknowledgement does not clear new marker',1,storage.size);
for(const revision of ['195','201']){
  const mod=await import('./'+revision+'/viewer/app/core/view.js');
  const {request}=await import('./'+revision+'/viewer/app/core/api.js');
  let world='A',epoch=1,traffic=null;
  const res=(status,data,token)=>new Response(JSON.stringify(data),{status,headers:{'x-aiworld-view':token}});
  globalThis.fetch=async(url,opts)=>{
    if(url==='/app/api/ping')return res(200,{app:'aiworld',view:{id:world,token:world+epoch}},world+epoch);
    if(url==='/api/world')return res(200,{world_id:world},world+epoch);
    return traffic(url,opts);
  };
  mod.watchView(()=>{});await mod.checkView();
  note(revision+' starts copy A','A1',mod.view.token);
  let release;
  traffic=(url,opt)=>new Promise(r=>{assert.equal(opt.headers['X-AIWorld-View'],'A1');release=r});
  const inflight=request('/api/resident/1');
  world='B';epoch++;await mod.checkView();world='A';epoch++;await mod.checkView();
  release(res(200,{fiction:'earlier opening'},'A1'));
  await assert.rejects(inflight,e=>e.status===412);
  note(revision+' late A response discarded after A-B-A; current opening intact','A3',mod.view.token);
  traffic=()=>res(412,{code:'stale_god_confirmation',error:'fixture-only stale money'},'A3');
  await assert.rejects(request('/api/god'),e=>e.status===412);
  note(revision+' same-window stale receipt resets active world',revision==='195',mod.view===null);
  if(revision==='201'){
    traffic=()=>res(412,{code:'stale_god_confirmation'},'old-token');
    await assert.rejects(request('/api/god'),e=>e.status===412);
    note('201 mismatched token drops obsolete opening',null,mod.view);
  }
}
console.log(JSON.stringify(result));process.exit(0);
