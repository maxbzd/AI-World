// Pass a separate copy of 81-core/contract.json (not a code dependency).
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { catalog } from '../../../viewer/app/formats/catalog.js';
import { material, feed } from '../../../viewer/app/formats/feed.js';
import { fixture } from './harness.mjs';

const wire=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const apps=catalog();
for(const a of apps) {
  const other=wire.apps.find(x=>x.app_id===a.app_id);
  for(const field of Object.keys(other)) assert.deepEqual(a[field],other[field]);
}
const reserved=wire.apps.filter(a=>!apps.some(x=>x.app_id===a.app_id));
assert.deepEqual(reserved.map(a=>a.app_id),[8]);
const s=fixture();
s.world_id=wire.world_id;
s.now=wire.approved.counters.as_of_minute;
s.accounts[11]=wire.approved.account;
for(const post of wire.approved.posts) s.posts[post.post_id]=post;
const visible=()=>feed(s,12,{app_id:1,tab:'profile',author:11}).map(p=>p.post_id);
assert.deepEqual(visible(),wire.public.posts.map(p=>p.post_id));
s.links['12:11']=true;
assert.deepEqual(visible(),wire.approved.posts.map(p=>p.post_id));
assert.equal(material(s,12,1,102).text,wire.approved.posts.find(p=>p.post_id===102).text);
assert.equal(material(s,12,1,102).prices,null);
s.links['12:11']=false;
assert.equal(material(s,12,1,102),wire.after_revocation.link);
console.log('81: seven exact app DTOs; reserved archive 8; public 101, granted 102/101, revoked 102=null');
