import test from 'node:test';
import assert from 'node:assert/strict';
import {defaults,storageKey,decode,sections,topicLabel} from '../../../viewer/app/core/inbox.js';

const snapshot = [{ key:{author:1}, sources:[{ticket:1},{ticket:2}] },
  { key:{author:2}, sources:[{ticket:3}] }];
test('independent observer preferences, no automatic opt-in',()=>{
  assert.notEqual(storageKey('1'),storageKey('11'));
  assert.notEqual(storageKey('abc',1),storageKey('abc',2));
  assert.notEqual(storageKey('a/b'),storageKey('a%2Fb'));
  assert.equal(decode(null).enabled,false);
  const p=defaults();p.muted.push(2);
  assert.equal(defaults().muted.length,0);
  assert.deepEqual(decode(JSON.stringify(p)),p);
});
test('snooze only existing references, mute and restore without losing snooze',()=>{
  const p=defaults();p.later[2]=180;
  assert.equal(sections(snapshot,p,179).later[0].sources[0].ticket,2);
  assert.equal(sections(snapshot,p,179).now[0].sources.length,1);
  p.muted.push(1);
  assert.equal(sections(snapshot,p,179).later.length,0);
  assert.equal(sections(snapshot,p,179).muted[0].sources.length,2);
  p.muted=[];
  assert.equal(sections(snapshot,p,179).later.length,1);
  assert.equal(sections(snapshot,p,180).later.length,0);
  assert.equal(sections(snapshot,p,180).now[0].sources.length,2);
  assert.deepEqual(sections([],p,179),{now:[],later:[],muted:[]});
});
test('bad storage does not silently enable a broken center',()=>{
  for(const raw of ['','{}','null','[1]',...[
     {enabled:1},{start:1440},{end:-3},{muted:['4']},{later:{abc:3}},{later:{1:2.5}},
     {later:[]},{muted:[0]}].map(o=>JSON.stringify({...defaults(),...o}))]) assert.throws(()=>decode(raw));
});
test('known labels use Russian and unknown topics are data, not object lookups',()=>{
  assert.equal(topicLabel('daily life'),'Повседневность');
  assert.equal(topicLabel('constructor'),'constructor');
  assert.equal(topicLabel('Лекторий'),'Лекторий');
});
