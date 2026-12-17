import test from 'node:test';
import assert from 'node:assert/strict';
import { target, currentList, bookmark, editionFor, stamp } from '../../../viewer/app/pages/people-follow-data.js';

const q = { world_id:'original', digest:'a0', now_minutes:10080, ids:[1] };
const w = { ...q, _by:new Map([[1,'Ира'],[2,'Ира'],[3,'Ада']]) };
const t = 10000;
const line = { seq:62, t, date:stamp(t), people:[1], source:'god', fact:{ kind:'job',role:'Врач' } };
const feed = { ...q, head:65, floor:60, missing:1, scanned:4, pending:1, rows:[line] };
const projection = (patch,prev) => editionFor(w,q,{...feed,...patch},prev);
const one = (patch,prev) => projection({rows:[{...line,...patch}]},prev);

test('same IDs on two worlds, single search, unsaved selection and saved groups', () => {
  const group = {label:'Друзья',ids:[2,1]};
  const a = target('original',new Set(),group,[]);
  const b = target('twin',new Set(),group,[]);
  const c = target('original',new Set([2,1]),group,[]);
  assert.equal(new Set([a.key,b.key,c.key]).size,3);
  assert.equal(a.key,target('original',new Set(),{...group,ids:[1,2]},[]).key);
  assert(!currentList(a,[{label:'Друзья',ids:[1]}]));
  assert(currentList(a,[group]));
  assert(!currentList(a,[]));
  assert(!target(null,new Set([1]),null,[]));
  assert(!target('original',new Set(),null,[{id:1},{id:2}]));
  assert.deepEqual(target('original',new Set(),null,[{id:2}]).ids,[2]);
});

test('repeated open, rewind, late sequence and late clock are separate', () => {
  assert.equal(projection({},null).fresh.length,1);
  assert.equal(projection({},{seq:65,t:10080}).fresh.length,0);
  assert.equal(projection({},{seq:61,t:10080}).fresh.length,1);
  assert.equal(projection({},{seq:65,t:9999}).fresh.length,1);
  assert.equal(projection({},{seq:66,t:1}).rewind,true);
  assert.equal(projection({},{seq:65,t:10081}).fresh.length,1);
  assert.equal(projection({rows:[]}).fresh.length,0);
  assert.equal(projection({}).missing,1);
  assert.equal(projection({}).floor,60);
  assert.equal(stamp(610560),'2020-02-29 00:00');
});

test('stale save, malformed coverage and other selection fail closed', () => {
  for (const patch of [{world_id:'twin'}, {digest:'00'}, {ids:[2]}, {now_minutes:3},
    {head:50}, {scanned:5}, {pending:5}, {missing:-1}, {head:Infinity}, {rows:null}])
    assert.throws(() => projection(patch));
});

test('private, future, incomplete, unrelated, namesake and ambiguous receipts', () => {
  for (const patch of [{source:'reflected'}, {date:'2019-02-31 00:00'},
    {source:'__proto__'}, {seq:60}, {seq:66}, {t:10081,date:stamp(10081)}, {people:[2]},
    {people:[1,4]}, {people:[1,1]}, {people:['1']}, {fact:{kind:'memory'}},
    {note:'private'}, {fact:{kind:'job',role:'Мастер',wage:1234}}, {fact:{kind:'job'}}, {fact:{kind:'job',role:7}}, {fact:{kind:'__proto__'}},
    {fact:{kind:'move',city:''}}, {fact:{kind:'dating'}}, {fact:{kind:'draft',project:1}},
    {fact:{kind:'published',project:1,title:'Не опубликовано'}}]) assert.throws(() => one(patch));
  assert.equal(one({source:'effects',people:[3,1],fact:{kind:'separated'}}).fresh.length,1);
});

test('only explicit open writes a small cursor; stale tab cannot roll it back', () => {
  const data = new Map(), storage = () => ({
    getItem:k => data.get(k) ?? null, setItem:(k,v) => data.set(k,v),
  });
  const m = bookmark('k',storage), old = bookmark('k',storage);
  assert.equal(data.size,0);
  assert.equal(m.opened(projection({scanned:5,missing:0})), '');
  assert.deepEqual(JSON.parse(data.get('k')),{seq:65,t:10080,digest:q.digest});
  assert.match(old.opened({...feed,head:3,missing:0}),/вкладке/);
  assert.equal(bookmark('k',storage).previous.seq,65);
  assert.equal(bookmark('other',storage).previous,null);
});

test('corrupt, unavailable and read-only storage are reported, not silently overwritten', () => {
  for (const bad of ['bad','{}','{"seq":-1,"t":5}']) {
    const m = bookmark('k',()=>({getItem:()=>bad,setItem:()=>assert.fail()}));
    assert(m.error && m.opened(feed));
  }
  assert.match(bookmark('k',()=>{throw Error()}).opened(feed),/недоступна/);
  assert.match(bookmark('k',()=>({getItem:()=>null,setItem(){}})).opened({...feed,missing:0}),/сохранить/);
});

test('a recovered hole or replaced revision at the same time must not be hidden by a cursor', () => {
  const initial = JSON.stringify({seq:61,t:100,digest:'start'});
  const m = bookmark('k',()=>({getItem:()=>initial, setItem:()=>assert.fail()}));
  assert.match(m.opened(feed), /разрыва/);
  assert.equal(projection({scanned:5,missing:0},m.previous).fresh.length,1);
  assert.equal(projection({},{seq:65,t:10080,digest:'other'}).rewind,true);
  assert.equal(projection({},{seq:65,t:10080,digest:q.digest}).fresh.length,0);
  assert.throws(() => projection({pending:4}));
  assert.throws(() => projection({rows:[line,{...line,t:10001,date:stamp(10001)}]}));
});
