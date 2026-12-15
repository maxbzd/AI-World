import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { anchor, limit, project, readJournal, residents } from '../../../viewer/kyiv/follow-events.js';
import { zonesFor, insideDistrict } from '../../../viewer/kyiv/venues.js';

const person = { id: 1, name: 'А', city: 'kyiv', district: 'darnytskyi', alive: true };
const world = { world_id: 'test', digest: 'abc', seed: 59, now_minutes: 5000, residents: [person],
  businesses: [{ id: 9, city: 'kyiv', district: 'podilskyi', open: true }] };
function action(primitive, effects = [], ok = true) {
  return { primitive, effects, ok, note: 'PRIVATE' };
}
function event(seq, t, actions) {
  const date = new Date(Date.UTC(2019, 0, 1) + 60000 * t).toISOString().slice(0,16).replace('T', ' ');
  return { seq, t, date, subject: 1, kind: 'action_resolved', payload: { id: 1, type: 'action_resolved', actions } };
}
const page = (events) => ({ events, head_seq: events.length, last_seq: events.length });
const read = (...events) => project(world, page(events), 0, events.length);
const day = (...events) => read(...events).days.get(1).get('2019-01-01');
const sleep = action({ kind: 'spend_time', activity: 'sleep' });
const job = { kind: 'apply', business: 9 };
const hire = { type: 'employ', business: 9 };
const kyiv = JSON.parse(readFileSync(new URL('../../../viewer/data/kyiv2019/index.json', import.meta.url)));

test('finite models: targets are inside all 72 shipped districts and cells', () => {
  let count = 0;
  for (const model of ['kyiv','warsaw','newyork','lviv','tbilisi','berlin','prague','london','istanbul']) {
    const file = '../../../viewer/data/atlas/' + model + '/index.json';
    const idx = model === 'kyiv' ? kyiv : JSON.parse(readFileSync(new URL(file, import.meta.url)));
    for (const zone of zonesFor(model).values()) {
      const target = anchor(idx, model, { ...zone, city: model === 'newyork' ? 'new_york' : model });
      assert.ok(target, model + '/' + zone.district);
      assert.ok(insideDistrict(idx.districts, zone.relation, target.x, target.z));
      assert.equal([target.x, target.z].map(x => Math.floor(x / idx.size)).join('_'), zone.cell);
      count++;
    }
  }
  assert.equal(count, 72);
});
test('no guessing by district, missing cell, unknown city, conflicting or dead actor', () => {
  assert.equal(anchor(kyiv, 'kyiv', { ...person, city: null }), null);
  assert.equal(anchor(kyiv, 'kyiv', { ...person, city: 'odesa' }), null);
  assert.equal(anchor({ ...kyiv, cells: [] }, 'kyiv', person), null);
  assert.equal(anchor({ ...kyiv, districts: [] }, 'kyiv', person), null);
  assert.equal(anchor(kyiv, 'odesa', { ...person, city: 'odesa' }), null);
  for (const rows of [[person, { ...person, city: 'odesa' }], [{ ...person, alive: false }], [{ ...person, city: '' }]])
    assert.deepEqual(residents({ ...world, residents: rows }, 'kyiv'), []);
});
test('sort by time, keep batches intact, preserve ties; do not display raw notes', () => {
  const rows = day(event(1,1260,[sleep]), event(2,60,[sleep,sleep]), event(3,60,[sleep]));
  assert.deepEqual(rows.map(r => r.seq), [2,3,1]);
  assert.deepEqual(rows.map(r => r.time), ['01:00','01:00','21:00']);
  assert.equal(rows[0].title, 'Сон · Сон');
  assert.ok(!JSON.stringify(rows).includes('PRIVATE'));
});
test('a quiet day, chores and sleep do not imply a visit or a return home', () => {
  assert.equal(read().days.size, 0);
  const [row] = day(event(1, 60, [action({ kind: 'spend_time', activity: 'chores' }), sleep]));
  assert.equal(row.title, 'Домашние дела · Сон');
  assert.equal(row.place, undefined);
});
test('no-show and invite are not meetings; only reciprocal relation is evidence', () => {
  const p = { kind: 'meet', who: 2 }, own = [1,{ type: 'relation', with: 2 }];
  const other = [2,{ type: 'relation', with: 1 }];
  const [row] = day(event(1, 60, [action(p,[own]), action({kind:'leisure',activity:'invite'}), action(p,[own,other])]));
  assert.equal(row.title, 'Попытка встречи · Приглашение · Встреча');
});
test('not hired, hired, unrelated recipient, failed and duplicate effects stay distinct', () => {
  const own = [1, hire];
  const rows = day(...[action(job),action(job,[own]),action(job,[[2,hire]]),action(job,[own],false),
    action(job,[own,own])].map((a,i) => event(i+1,60,[a])));
  assert.deepEqual(rows.map(r=>r.place?.district),[undefined,'podilskyi',undefined,undefined,undefined]);
  assert.equal(rows[1].title,'Приём на работу');
  assert.equal(rows[1].context,'Район фирмы сейчас');
  assert.equal(rows[3].title,'Заявка на работу · отказ');
});
test('moving to an unsupported city or changing district does not use the current home', () => {
  const rows = day(event(1,60,[action({kind:'relocate',city:'odesa'},[[1,{type:'move_city',city:'odesa',district:'center'}]])]),
    event(2,80,[action({kind:'move',to:'podilskyi'},[[1,{type:'move_to',district:'podilskyi'}]])]));
  assert.equal(rows[0].title,'Переезд · Одесса');
  assert.equal(anchor(kyiv,'kyiv',rows[0].place),null);
  assert.equal(rows[1].place,undefined);
  assert.equal(rows[1].title,'Переезд · Подольский');
});
test('a gap, duplicate sequence, longer page or moving head is not a coherent journal', () => {
  const e = event(1,60,[sleep]);
  for (const events of [[e,e],[e,{...e,seq:3}]]) assert.throws(()=>read(...events));
  assert.throws(()=>project(world,page([e]),0,2));
  assert.throws(()=>project(world,page([]),0,limit+1));
});
test('bad date, another actor, unknown payload, future and missing batch produce no hits', () => {
  const e = event(1,60,[sleep]);
  for (const wrong of [{ ...e,date:'2019-01-02 01:00' },{ ...e,subject:2 },{...e,payload:{}},
    event(1,6000,[sleep]),event(1,20,[])]) {
    assert.equal(read(wrong).days.size,0);
    assert.equal(read(wrong).skipped,1);
  }
});
test('race guard compares the world after fetching, rejects another world with the same seed', async () => {
  const feed = page([{seq:1,payload:{type:'world_created',seed:world.seed}}]);
  const request = async (url) => ({ ok:true, json:async()=>url==='/api/world'?{...world,world_id:'other'}:feed });
  await assert.rejects(readJournal(world, undefined, request), /изменился/);
});
test('bound the tail, mark partial, preserve signal and prevent cross-origin redirects', async () => {
  const signal = new AbortController().signal;
  const events = Array.from({length:limit},(_,i)=>event(i+2,60,[sleep]));
  const head = limit+1;
  let n=0;
  const request = async (url, opt) => {
    assert.equal(opt.signal,signal);
    assert.equal(opt.mode,'same-origin');
    assert.equal(opt.redirect,'error');
    const res = [{head_seq:head,events:[{payload:{type:'world_created',seed:59}}]},
      {head_seq:head,last_seq:head,events},world][n++];
    if (n===2) assert.equal(url,'/api/events?after=1&limit='+limit);
    return {ok:true,json:async()=>res};
  };
  const result = await readJournal(world,signal,request);
  assert.equal(n,3);
  assert.ok(result.partial);
  assert.equal(result.days.get(1).get('2019-01-01').length,limit);
});
test('only an own sale effect links a seller, never the requested company alone', () => {
  const sale = {type:'sale',business:9,amount_minor:12};
  const p = {kind:'buy',seller:9};
  const rows = day(event(1,60,[action(p)]), event(2,90,[action(p,[[1,sale]])]),
    event(3,120,[action(p,[[2,sale]])]), event(4,130,[action({...p,seller:2},[[1,sale]])]));
  assert.deepEqual(rows.map(r=>r.place?.district),[undefined,'podilskyi',undefined,undefined]);
  assert.equal(rows[1].context,'Район продавца сейчас');
});
test('a trip has a known city but no invented district', () => {
  const [row] = day(event(1,60,[action({kind:'travel',city:'kyiv'},[[1,{type:'trip',city:'kyiv'}]])]));
  assert.equal(row.place?.city, 'kyiv');
  assert.equal(anchor(kyiv,'kyiv',row.place),null);
});
test('conflicting city keys, ambiguous companies or stale closed firms do not confer a target', () => {
  const conflict = { ...person, city_id: 'kyiv', city: 'warsaw' };
  assert.equal(anchor(kyiv,'kyiv',conflict),null);
  assert.deepEqual(residents({...world,residents:[conflict]},'kyiv'),[]);
  for (const businesses of [[...world.businesses,...world.businesses],[{...world.businesses[0],open:'yes'}]]) {
    const feed=page([event(1,30,[action(job,[[1,hire]])])]);
    const row=project({...world,businesses},feed,0,1).days.get(1).get('2019-01-01')[0];
    assert.ok(!row.place);
    assert.equal(row.title,'Приём на работу');
  }
});
