import test from 'node:test';
import assert from 'node:assert/strict';
import { currentName, project, results, card, Session } from '../../../viewer/app/internet/model.js';

const raw = {
  world_id:'copy_1', now_minutes: 12, seed: 42,
  residents: [
    { id: 1, name:'Марья', age:21, alive:true, city:'kyiv', diary:['secret'] },
    { id: 2, name:'Марья', age:36, alive:true, city:'kyiv', wallet:12345 },
    { id: 3, name:'secret', alive:true, visibility:'private' },
    { id: 4, name:'secret', alive:false, city:'nyc' },
  ]
};
const data = project(raw);
test('scope is stable host ID, never seed, title or array position', () => {
  const list = {current:'copy_1', worlds:[{ id:'copy_1', name:'А'}, {id:'copy_2', name:'А'}]};
  assert.equal(currentName(list,'copy_1'),'А');
  assert.equal(currentName(list,'copy_2'),null);
  assert.equal(currentName({...list,worlds:[...list.worlds,list.worlds[0]]},'copy_1'),null);
  for (const world_id of [undefined, null, '', 42, '../bad', 'a?b']) assert.equal(project({...raw,world_id}),null);
  assert.equal(project({...raw, residents:[...raw.residents,raw.residents[0]]}),null);
});
test('only living, unambiguous directory references; no closed or unlisted text', () => {
  assert.deepEqual(results(data,'мАРЬ'),['person:1','person:2']);
  assert.deepEqual(results(data,'secret'),[]);
  assert.deepEqual(results(data,'12345'),[]);
  assert.deepEqual(results(data,'горо'),['cities']);
  assert.deepEqual(results(data,'горо',true),[]);
  assert.equal(data.cities.get('kyiv'),2);
  assert.equal(data.noAge,1);
  for (const key of ['__proto__','constructor','person:01','person:3','person:4','person:1<script>']) assert.equal(card(data,key),null);
});
test('back restores position, revocation invalidates frames and bookmarks', () => {
  const s = new Session(data,'A');
  const t = s.open('person:2');
  s.frame.y = 245;
  s.save();
  assert.deepEqual(s.desk.saved,[]);
  s.personal = true;
  s.save();
  s.open('site');
  assert.equal(s.frame.parent,t);
  assert.ok(s.restore(t));
  assert.equal(s.frame.y,245);
  s.refresh(project({...raw,residents:raw.residents.slice(0,1)}));
  assert.ok(!s.restore(t));
  assert.deepEqual(s.desk.saved,[]);
  assert.deepEqual(s.desk.tabs,['site']);
  assert.deepEqual(s.desk.recent,['site']);
});
test('same-seed copies and viewer profiles do not share state', () => {
  const s = new Session(data,'A');
  const t = s.open('person:1');
  assert.ok(s.choose(1));
  assert.ok(!s.restore(t));
  assert.deepEqual(s.desk.tabs,[]);
  assert.ok(s.choose(0));
  assert.equal(s.frame.key,'person:1');
  const other = project({...raw,world_id:'copy_2'});
  assert.throws(() => s.refresh(other));
  const copied = new Session(other,'B');
  copied.open('home');
  assert.ok(!copied.restore(t));
  assert.deepEqual(copied.desk.recent,[]);
  for (let i=0;i<80;i++) s.open('site');
  assert.equal(s.desk.frames.size,64);
  assert.ok(!s.restore(t));
});
test('numeric search does not open eleven names for №1', () => {
  const many = {names:new Map(Array.from({length:60}, (_,n)=>[n+1,'N']))};
  for (const q of ['№1','#1','1','№ 1']) assert.deepEqual(results(many,q),['person:1']);
});
