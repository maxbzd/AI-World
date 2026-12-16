import test from 'node:test';
import assert from 'node:assert/strict';
import { catalog, PRIMARY, DAY } from '../../../viewer/app/formats/catalog.js';
import { material, feed, chooseRead, chooseDraft, openForward, edge } from '../../../viewer/app/formats/feed.js';
import { plan, applyConfirmed } from '../../../viewer/app/formats/operations.js';
import { fixture, packet, harness, idea, price, seven } from './harness.mjs';

const ids = rows => rows.map(p=>p.post_id);

test('one proposal, seven actual posts, distinct costs and paths', () => {
  const h=seven();
  const posts=[101,102,103,104,105,106,107].map((p,i)=>h.read(10*(i+1)+2,p));
  assert.equal(new Set(posts.map(p=>p.text)).size,1);
  assert.deepEqual(posts.map(p=>p.prices.prepare),[4,18,27,35,125,15,2]);
  assert.deepEqual(posts.map(p=>p.prices.read),[1,3,3,3,26,3,1]);
  assert.equal(new Set(posts.map(p=>p.label)).size,7);
  assert.deepEqual(ids(h.list(12,'discover')),[111,101]);
  assert.deepEqual(ids(h.list(12,'subscriptions')),[]);
  assert.equal(h.read(12,111).origin.account_id,11);
  assert.equal(h.read(12,111).comments.length,1);
  assert.equal(h.read(12,101).comments.length,0);
  assert.deepEqual(ids(h.list(12,'profile',{author:11})),[101]);
  assert.equal(h.read(22,102).comments[1].parent_id,h.read(22,102).comments[0].event_id);
  assert.equal(h.list(22,'subscriptions').length,0);
  assert.equal(h.list(32,'subscriptions').length,3);
  assert.equal(h.read(32,123).label,'Reels');
  assert.deepEqual(ids(h.list(52,'subscriptions')),[125,115]);
  assert.deepEqual(ids(h.list(52,'playlist',{author:51,series:'За кулисами'})),[105,125]);
  assert.deepEqual(ids(h.list(52,'search',{query:'  АКУСТИКА '})),[105]);
  assert.equal(h.read(52,125).stage,'live');
  h.advance(23);
  assert.equal(h.read(52,125).stage,'replay');
  assert.deepEqual(ids(h.list(62,'subscriptions')),[106]);
  assert.deepEqual(ids(h.list(62,'room',{room:601})),[116]);
  assert.deepEqual(ids(h.list(62,'inbox')),[126]);
  assert.deepEqual(ids(h.list(72,'room',{room:701})),[107]);
  assert.equal(h.list(72,'discover').length,0);
});

test('text: author tradeoff / read / quote / return to the next public item; no activity from renders', () => {
  const h=harness();
  const cheap=idea('short_text',{value:21});
  const expensive=idea('thread',{value:21});
  const draft=chooseDraft(h.s,11,[expensive,cheap],p=>price(h.s,11,p));
  assert.equal(draft,cheap);
  // At value 10 the bulletin nets only 6, the chain nets 7. Check both sides.
  assert.equal(chooseDraft(h.s,11,[expensive,{...cheap,value:10}],p=>price(h.s,11,p)),expensive);
  h.publish(11,101,draft);
  const before=structuredClone(h.s);
  assert.equal(chooseRead(h.s,12,{app_id:1}),101);
  assert.deepEqual(h.s,before);
  h.command(12,'read','post',101);
  h.command(12,'quote','post',101,idea('short_text',{text:'Могу сыграть на скрипке.'}),102);
  h.command(12,'follow','account',11);
  h.advance(DAY);
  h.publish(11,103,idea('short_text',{text:'У окна ещё одно место.'}));
  h.reopen();
  assert.equal(chooseRead(h.s,12,{app_id:1,tab:'subscriptions'}),103);
  assert.equal(h.s.minutes[2],493);
  assert.deepEqual(h.log.map(x=>x.event.kind),['publish','read','quote','follow','publish']);
});

test('short video: stranger by interest; skip, finish and video reply alter later ranking', () => {
  const h=harness();
  const short = idea('short_video',{value:70});
  assert.equal(chooseDraft(h.s,41,[short],p=>price(h.s,41,p)),short);
  h.publish(41,101,short);
  h.publish(43,102,idea('short_video',{topic:'рыбалка'}));
  assert.equal(chooseRead(h.s,42,{app_id:4}),101);
  const initial=h.s;
  for (const kind of ['skip','finish','video_reply']) {
    const t=harness(structuredClone(initial));
    t.command(42,kind,'post',101,kind==='video_reply'?short:{},103);
    t.advance(DAY);
    t.publish(41,104,idea('short_video',{topic:'музыка'}));
    t.publish(43,105,idea('short_video',{topic:'велосипед'}));
    t.reopen();
    const top=chooseRead(t.s,42,{app_id:4});
    assert.equal(top,kind==='skip'?105:104);
    assert.equal(t.s.minutes[2],500-({skip:1,finish:3,video_reply:38})[kind]);
    if(kind==='video_reply') assert.equal(t.read(43,103).origin.post_id,101);
  }
});

test('story: exact expiry, permission revocation before expiry and durable album', () => {
  const h=seven();
  assert.equal(h.read(32,113).remaining,DAY);
  h.s.links['32:31']=false;
  assert.equal(h.read(32,113),null);
  h.s.links['32:31']=true;
  h.advance(1439);
  h.reopen();
  assert.equal(h.read(32,113).remaining,1);
  assert.ok(!ids(h.list(32,'search',{query:'встречи'})).includes(113));
  h.command(32,'repost','post',113,idea('story'),180,'source');
  h.advance(1);
  assert.equal(h.read(32,113),null);
  assert.ok(h.read(32,103));
  h.advance(1);
  assert.equal(h.read(31,113),null);
});

test('closed groups and rooms, limited writers, forwarding and revocation', () => {
  const h=seven();
  h.publish(62,161,idea('channel'),'channel-right');
  h.publish(62,162,idea('short_text',{visibility:'private'}),'recipient');
  h.command(62,'forward','post',116,{recipient_id:67});
  assert.equal(h.read(67,h.s.linksSent[h.s.lastEvent].post_id),null);
  assert.ok(h.read(62,116));
  h.s.rooms[601].members[62]=false;
  h.reopen();
  assert.equal(h.read(62,116),null);
  assert.ok(!JSON.stringify(h.list(61,'discover')).includes('стулья'));
  assert.equal(h.read(74,117),null);
  assert.ok(h.read(74,107));
  h.publish(74,185,idea('short_text',{room_id:701,visibility:'group'}),'not-a-writer');
  h.publish(72,186,idea('short_text',{room_id:702,visibility:'group'}),'not-a-writer');
  h.s.rooms[702].roles[72]='guest';
  assert.equal(h.read(72,117),null);
  assert.equal(material(h.s,null,7,107),null);
  assert.equal(material(h.s,62,7,107),null);
});

test('voice: simultaneous time, both roles and affirmative invitation required', () => {
  const h=harness();
  const call=expect=>h.command(71,'voice','room',701,{partner:72,duration:20},null,expect);
  call('invitation');
  h.s.voiceInvites['72:71']=701;
  h.s.freeUntil[2]=h.s.now+19;
  call('busy');
  assert.equal(h.s.minutes[1],500);
  h.s.freeUntil[2]++;
  assert.equal(call().event.co_debit.cost_minutes,20);
  assert.equal(h.s.minutes[1],480);
  assert.equal(h.s.minutes[2],480);
  call('busy');
  h.advance(20);
  call('invitation');
});

test('CONTRACT fixture: overlap, pseudonym, likes, nested reply, denial after restart', () => {
  const h=harness();
  const links=[];
  for(const [author,residents] of [[11,[2,3,4]],[21,[3,4,5,6]]]) {
    for (const resident of residents) {
      const who=author-1+resident;
      h.command(who,'follow','account',author);
      links.push(h.s.accounts[who].owner_id);
    }
  }
  assert.equal(Object.keys(h.s.links).length,7);
  assert.equal(new Set(links).size,5);
  assert.equal(h.s.accounts[11].handle,h.s.accounts[21].handle);
  assert.ok(!h.s.links[edge(22,21)]);
  h.publish(11,101,idea('short_text'));
  h.publish(11,102,idea('short_text',{visibility:'followers',text:'Скрытая реплика'}));
  h.command(13,'like','post',101);
  assert.equal(h.command(13,'like','post',101).result.cost_minutes,0);
  h.command(13,'unlike','post',101);
  h.command(13,'comment','post',101,{text:'Когда?'});
  h.command(14,'reply','post',101,{text:'Завтра',parent_id:h.s.lastEvent});
  h.command(12,'share','post',102,{recipient_id:17});
  assert.equal(h.read(17,102),null);
  assert.equal(h.s.likes['13:101'],false);
  const before=h.list(12,'subscriptions');
  assert.equal(before.length,2);
  h.reopen();
  assert.deepEqual(h.list(12,'subscriptions'),before);
  h.command(12,'unfollow','account',11);
  assert.equal(h.read(12,102),null);
  assert.equal(h.read(12,101).comments.length,2);
});

test('disabled/stale/interrupted transaction, exact retries, forged ID and cost', () => {
  const s=fixture();
  const {ctx,r}=packet(s,11,'publish','account',11,idea('short_text'),101);
  const before=structuredClone(s);
  const {event,result}=plan(s,ctx,r);
  const confirm={request:r,event,result};
  assert.deepEqual(s,before);
  assert.equal(plan({...s,enabled:false},ctx,r).result.accepted,false);
  assert.equal(plan(s,{...ctx,resident_id:2},r).result.reason,'principal');
  assert.equal(plan(s,ctx,{...r,world_id:'other'}).result.reason,'world');
  assert.equal(applyConfirmed(s,ctx,r,{...confirm,event:{...event,actor_account_id:12}}).next,s);
  assert.equal(applyConfirmed(s,ctx,r,{...confirm,result:{...result,cost_minutes:1}}).next,s);
  const done=applyConfirmed(s,ctx,r,confirm);
  assert.equal(done.next.minutes[1],496);
  const copy=structuredClone(done.next);
  const recorded={...ctx,previous:{request:JSON.stringify(r),receipt:result}};
  assert.equal(copy.applied,undefined);
  const retry=applyConfirmed(copy,recorded,r,confirm);
  assert.equal(retry.event,null);
  assert.equal(retry.next,copy);
  assert.equal(retry.result.accepted,true);
  assert.equal(plan(copy,recorded,{...r,kind:'quote'}).result.reason,'request-conflict');
  assert.equal(plan(copy,ctx,{...r,request_id:'next'}).result.reason,'revision');
  assert.equal(plan({...s,minutes:{1:3}},ctx,r).result.reason,'budget');
  assert.equal(plan(s,{...ctx,post_id:2**53},r).result.reason,'post-id');
});

test('eighth combination by data only; no service-key, name, index or ID dispatch', () => {
  const extra={app_id:901,service_key:'studio_walk',name:'Черновик жителя',owner_kind:'resident',
    owner_id:1, slots:['day','episode','bulletin'], features:['quote','playlist'],
    layout:'grid', ranking:'friends'};
  const apps=catalog({definitions:[extra,...PRIMARY.slice().reverse()]});
  const h=harness(fixture({apps}));
  h.publish(9011,801,idea('story'));
  h.publish(9011,802,idea('long_video',{series:'Вечер',episode:1}));
  h.publish(9011,803,idea('short_text'));
  h.command(9012,'quote','post',803,idea('short_text'),804);
  h.advance(30*DAY);
  assert.equal(h.read(9012,801),null);
  assert.deepEqual(ids(h.list(9012,'search',{query:'вечер'})),[802]);
  assert.equal(h.read(9012,804).origin.post_id,803);
  h.publish(9011,805,idea('short_video'),'format');
});

test('blocked original, stale author, old jump, minimal DTO, pin and scheduled episode',()=>{
  const h=seven();
  h.s.blocks['12:11']=true;
  const quote=h.read(12,111);
  assert.equal('origin_post_id' in quote,false);
  assert.equal('origin' in quote,false);
  assert.ok(!JSON.stringify(quote).includes('Пустой зал'));
  h.s.accounts[13].status='closed';
  assert.equal(h.read(12,111),null);
  const post=h.s.posts[104];
  delete post.prices; delete post.topic;
  assert.equal(h.read(42,104).prices,null);
  h.command(42,'finish','post',104,{},null,'cost-unknown');
  h.command(31,'pin','post',103);
  assert.equal(h.list(32,'profile',{author:31})[0].post_id,103);
  h.publish(51,301,idea('long_video',{live_at:h.s.now+5}));
  assert.equal(h.read(52,301).stage,'scheduled');
  assert.equal('scenes' in h.read(52,301),false);
  h.command(52,'finish','post',301,{},null,'self-or-future');
  h.s.now--;
  h.command(12,'read','post',101,{},null,'revision');
});

test('rejection costs nothing for malformed format, episode, provenance, identity or app',()=>{
  const h=seven();
  const before=structuredClone(h.s);
  h.publish(41,303,idea('short_video',{duration_minutes:0}),'duration');
  h.publish(41,303,idea('short_video',{scenes:['one']}),'scenes');
  h.publish(51,303,idea('long_video',{series:'  за кулисами ',episode:2}),'episode');
  h.publish(11,303,idea('short_text',{origin_post_id:101}),'author');
  h.command(31,'quote','post',101,idea('short_text'),303,'format');
  h.command(11,'quote','post',104,idea('short_text'),303,'source');
  h.command(31,'read','post',103,{},null,'self-or-future');
  h.command(11,'read','post',111,{bad:'ignored'},null,null);
  assert.equal(h.s.minutes[1],before.minutes[1]-1);
  h.command(11,'read','post',111,{},null,'already-seen');
  h.s.enabled=false;
  assert.equal(h.read(12,101),null);
  assert.deepEqual(h.list(12,'discover'),[]);
  assert.equal(JSON.stringify(h.s.posts),JSON.stringify(before.posts));
});

test('second pass: thirty seen posts cannot starve the next eligible one',()=>{
  const h=harness(fixture({budget:2000}));
  for(let n=810000;n<=810030;n++) {
    h.publish(41,n,idea('short_video'));
    if(n!==810000) h.command(42,'finish','post',n);
  }
  h.reopen();
  assert.equal(chooseRead(h.s,42,{app_id:4}),810000);
  assert.equal(chooseRead(h.s,42,{app_id:4,limit:1}),810000);
  h.s.minutes[2]=2;
  assert.equal(chooseRead(h.s,42,{app_id:4}),null);
  h.s.enabled=false;
  assert.equal(chooseDraft(h.s,41,[idea('short_video',{value:999})],()=>1),null);
});

test('second pass: forwarding requires current ID, sender and room rights',()=>{
  const h=seven();
  const link=h.command(62,'forward','post',116,{recipient_id:63}).event.event_id;
  assert.equal(openForward(h.s,63,link).post_id,116);
  assert.equal(openForward(h.s,64,link),null);
  h.s.blocks['63:62']=true;
  assert.equal(openForward(h.s,63,link),null);
  delete h.s.blocks['63:62'];
  h.s.rooms[601].members[63]=false;
  h.reopen();
  assert.equal(openForward(h.s,63,link),null);
  h.s.posts[116]=h.s.posts[106];
  assert.equal(h.read(63,116),null);
});
