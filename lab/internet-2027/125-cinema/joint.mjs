// In a temporary checkout with #84 mounted. No live service or original video.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { channelFilm, seasonName } from '../../../viewer/app/cinema/channel.mjs';
import * as formats from '../../../viewer/app/formats/feed.js';
import { harness, idea, fixture } from '../../world-v7-social/84-formats/harness.mjs';

const source = JSON.parse(readFileSync(process.argv[2],'utf8'));
const {cards} = source;
const card=cards.find(c=>c.link.service==='youtube' && c.available && c.chapter);
assert.ok(card);
const h=harness(fixture({seed:source.now}));
const me=h.s.accounts[51];
me.owner_id=card.channel_owner; // #84's declared synthetic #81 host
h.s.world_id=source.world_id;
h.publish(51,501,idea('long_video',{
  title:card.title, series:seasonName(card.chapter), episode:card.chapter.episode,
  duration_minutes:card.minutes, text:'Премьера в кинотеатре AI World',
}));
h.publish(51,502,idea('short_video',{title:card.title}));
h.reopen();
const binding={app_id:5, post_id:501, account_id:51, link:card.link,
  work_id:card.work_id,world_id:source.world_id};
// The #84 harness keeps a separate revision. The temporary host takes
// a read-only snapshot at the R6 cursor. Not a common account journal.
const state={...h.s,revision:source.revision};
const args={formats,state,viewer:52,catalog:source,binding};
const ticket=channelFilm(args);
assert.deepEqual(ticket.link, card.link);
assert.equal(ticket.quoted_minor,card.window.price_minor);
assert.equal(ticket.minutes,card.minutes);
assert.equal(h.list(52,'search',{query:card.title}).some(x=>x.post_id===501),true);
const invalid=[
  { binding:{...binding,post_id:502} },
  { binding:{...binding,world_id:'other'} },
  { binding:{...binding,work_id:binding.work_id+1} },
  { binding:{...binding,link:{...binding.link,license_seq:binding.link.license_seq+1}} },
  { state:{...state,revision:state.revision+1} },
  { state:{...state,blocks:{'52:51':true}} },
  { state:{...state,removed:{501:true}} },
  { catalog:{...source,cards:[]} },
  { catalog:{...source,now:card.window.until},state:{...state,now:card.window.until} },
  { state:{...state,accounts:{...state.accounts,51:{...state.accounts[51],owner_id:9999}}} },
];
for(const patch of invalid)assert.equal(channelFilm({...args,...patch}),null);
assert.deepEqual(channelFilm(args), ticket);
console.log(JSON.stringify({tutorial:'simulation',post:ticket.post_id,license:ticket.link.license_seq,
  minutes:ticket.minutes,denied:invalid.length,repeat:true}));
