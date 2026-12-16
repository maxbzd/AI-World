// Run in the isolated join.sh directory; stdin is the REAL joint Rust projection.
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { catalog } from "./viewer/app/formats/catalog.js";
import { roomAccess, service, edge } from "./viewer/app/formats/feed.js";
import { plan } from "./viewer/app/formats/operations.js";
const runs = readFileSync(0,"utf8").trim().split("\n").map(JSON.parse);
assert(runs.length);
for(const r of runs){
  assert.deepEqual(r.rights, [true,true,false]);
  const s={enabled:true,world_id:"join:"+r.seed,revision:r.source_seq-1,now:r.start_minute,
    apps:catalog(),accounts:{},busy:{},minutes:{},freeUntil:{},rooms:{},blocks:{},voiceInvites:{}};
  const room={app_id:7,roles:{},members:{},read:["guest"],write:["guest"]};
  s.rooms[r.room]=room;
  const tg=service(s,6), dc=service(s,7);
  assert.equal(tg.service_key,'telegram');
  assert.equal(dc.service_key,'discord');
  for(const [i,a] of r.accounts.entries()){
    const who=r.people[i];
    s.accounts[a]={account_id:a,app_id:7,owner_kind:"resident",owner_id:who,status:"live"};
    s.minutes[who]=r.duration_minutes;
    s.freeUntil[who]=s.now+r.duration_minutes;
    room.roles[a]="guest";
    room.members[a]=r.rights[i];
    assert.equal(roomAccess(s,dc,r.room,a,true),r.rights[i]);
    assert(!roomAccess(s,tg,r.room,a));
  }
  const [actor,partner,revoked]=r.accounts;
  const context={world_id:s.world_id,resident_id:r.people[0],account_id:actor,event_id:r.source_seq,previous:null};
  const request=other=>({request_id:"shadow:"+r.seed,world_id:s.world_id,expected_revision:s.revision,
    kind:"voice",actor_account_id:actor,target_kind:"room",target_id:r.room,
    payload:{partner:other,duration:r.duration_minutes}});
  for(const peer of [partner,revoked]) s.voiceInvites[edge(peer,actor)]=r.room;
  const yes=plan(s,context,request(partner));
  assert.equal(yes.result.accepted,true);
  assert.equal(yes.result.cost_minutes+yes.event.co_debit.cost_minutes,r.attended*r.duration_minutes);
  assert.equal(yes.event.co_debit.resident_id,r.people[1]);
  assert.equal(yes.next.minutes[r.people[0]],0);
  assert.equal(yes.next.minutes[r.people[1]],0);
  assert.equal(plan(s,context,request(revoked)).result.accepted,false);
  assert.equal(plan({...s,busy:{[r.people[1]]:s.now+1}},context,request(partner)).result.accepted,false);
  // Do not write projected debits back to R6 a second time.
  console.log(JSON.stringify({seed:r.seed,room:r.room,source_seq:r.source_seq,permission:r.rights,
    pair_minutes:r.attended*r.duration_minutes,blocked:2}));
}
