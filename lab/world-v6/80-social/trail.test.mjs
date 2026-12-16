import test from 'node:test';
import assert from 'node:assert/strict';
import { PublicTrail, publicPost, historyWindows } from '../../../viewer/app/core/social-trail.js';

const post = {id:7, seq:9, t:11, author:2, publicSource:true, text:'same'};
const sample = () => ({
  kind:'action_resolved', subject:3, seq:12, t:15, date:'2019-01-01 00:15',
  payload:{id:3, private:'SECRET', actions:[{ok:true, minutes:2,
    primitive:{kind:'follow',who:2}, effects:[[3,{type:'follow',target:2}]],
    follow_origin:{reader:3,author:2,post:7,week:13,published:11,decision:'follow:3:2:7:11:13:15'}}]}
});
const first = ev => ev.payload.actions[0];

test('out-of-order history, identical names/text, replay and no future claims',()=>{
  const log = new PublicTrail();
  log.ingest(sample()); log.ingest(sample());
  assert.equal(log.confirmed(post,15).length,1);
  for (const other of [{...post,id:8},{...post,author:1},{...post,seq:13},
                       {...post,publicSource:false},{...post,t:12}]) {
    assert.deepEqual(log.confirmed(other,15),[]);
  }
  assert.deepEqual(log.confirmed(post,14),[]);
  assert.equal(JSON.stringify(log.confirmed(post,15)).includes('SECRET'),false);
  const earlier=sample(); earlier.seq=10;
  delete first(earlier).follow_origin;
  log.ingest(earlier);
  assert.deepEqual(log.confirmed(post,15),[]);
});

test('missing effects, stale source, self, corrupted ID and invalid action are not evidence',()=>{
  for (const mutate of [
    a=>a.ok=false, a=>a.effects=[], a=>a.effects[0][0]=7, a=>a.effects[0][1].target=7,
    a=>a.primitive.who=3, a=>a.primitive.kind='message', a=>a.follow_origin.post=8,
    a=>a.follow_origin.published=12, a=>a.follow_origin.week=16, a=>a.follow_origin.reader=4,
    a=>a.follow_origin=null, a=>a.follow_origin.decision='follow:3:2:8:11:13:15',
  ]) {
    const ev=sample(); mutate(first(ev));
    const log=new PublicTrail();log.ingest(ev);
    assert.deepEqual(log.confirmed(post,15),[]);
    assert.deepEqual(log.confirmed({...post,id:8},15),[]);
  }
});

test('incomplete interval and internal gap are identified independently of page order',()=>{
  const log=new PublicTrail();
  const h={state:'done',total:12};
  log.ingest(sample());
  assert.ok(log.partial(new Set([12]),h));
  log.ingest({seq:1,t:0,date:'2019-01-01 00:00'});
  assert.ok(log.partial(new Set([1,12]),h));
  assert.equal(log.since,'2019-01-01');
  assert.equal(log.until,'2019-01-01');
  assert.ok(!log.partial(new Set(Array.from({length:12},(_,i)=>i+1)),h));
});

test('a snapshot or unrelated private action is not an original post',()=>{
  const ev=sample(), action={ok:true, primitive:{kind:'post'}};
  assert.ok(publicPost(ev,action,3,post));
  assert.ok(!publicPost(ev,first(ev),3,post));
  assert.ok(!publicPost(ev,action,4,post));
  assert.ok(!publicPost({...ev,kind:'reflected'},action,3,post));
  assert.ok(!publicPost(ev,{...action,ok:false},3,post));
});

test('history requests are disjoint and bounded, including partial oldest page and boot cache',()=>{
  const windows = [...historyWindows(5203,12,new Set())];
  assert.deepEqual(windows.at(-1), { after:0, limit:203, needed:true });
  assert.equal(windows.reduce((n,w)=>n+w.limit,0),5203);
  for (let i=0;i<windows.length-1;i++) assert.equal(windows[i].after,windows[i+1].after+windows[i+1].limit);
  const cached = new Set(Array.from({length:3000},(_,i)=>5203-i));
  const missing = () => [...historyWindows(5203,12,cached)].filter(w=>w.needed).reduce((n,w)=>n+w.limit,0);
  assert.equal(missing(),2203);
  cached.delete(5000);
  assert.equal(missing(),3203);
  assert.equal([...historyWindows(70000,12,new Set())].at(-1).after,10000);
  assert.deepEqual([...historyWindows(0,12,new Set())],[]);
});
