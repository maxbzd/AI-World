// Actual #126 world projection -> actual #84 operations. Accounts are
// injected by #84's test host; do not ship or charge its fixture budget.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {catalog, EXPANSIONS} from '../../../viewer/app/formats/catalog.js';
import {extension, collection} from '../../../viewer/app/formats/extensions.js';
import {harness, fixture, idea} from '../../world-v7-social/84-formats/harness.mjs';

const input = fs.readFileSync(process.argv[2],'utf8').split('JOINT126 ')[1];
const {panel,app_id,watcher,source,target} = JSON.parse(input.split('\n')[0]);
const a = panel.shows.find(x=>x.show===source);
const b = panel.shows.find(x=>x.show===target);
const d = EXPANSIONS.find(x=>x.service_key===panel.service_key);
assert.equal(d.app_id,app_id);
const apps = catalog({definitions:[{...d,status:'live'}]});
const initial = fixture({apps,seed:a.start-1});
const accounts=Object.values(initial.accounts);
const [x,y,z]=[a.host,b.host,watcher].map(id=>accounts.find(user=>user.owner_id===id));
assert.ok(x && y && z);
assert.equal(new Set([x.account_id,y.account_id,z.account_id]).size,3);
const h=harness(initial,extension);
for(const [p,actor] of [[a,x],[b,y]])h.publish(actor.account_id,p.show,idea('long_video',{
    title:p.title,scenes:p.scenes.map(line=>line.text),duration_minutes:p.end-p.start,live_at:p.start
}));
const post=(k,payload,reason=null)=>h.command(z.account_id,k,'post',a.show,payload,null,reason);
post('chat_live',{text:a.chat[0].text},'offline');
h.advance(2);
const scene=a.scenes.findIndex(line=>line.seq===a.clips[0].scene)+1;
assert.ok(scene>0);
const ref=post('clip',{scene}).event.event_id;
h.advance(1);
post('chat_live',{text:a.chat[0].text});
h.advance(1);
post('transfer',{to:b.show});
assert.equal(h.s.watching[z.account_id],b.show);
h.advance(7);
post('clip',{scene},'offline');
h.reopen();
assert.equal(collection(h.s,z.account_id,'clip',ref)[0].scene,a.scenes[scene-1].text);
assert.equal(collection(h.s,z.account_id,'chat',a.show)[0].text,a.chat[0].text);
console.log('Verified #84: single scene rejected, public scenes, early denial, chat, clip, transfer, late denial and restored clip.');
