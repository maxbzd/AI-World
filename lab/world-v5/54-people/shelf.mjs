import assert from 'node:assert/strict';
import { validName, MAX_LISTS, scope, shelf } from '../../../viewer/app/pages/people-shelf.js';

const data = new Map();
const storage = () => ({ getItem: key => data.get(key) ?? null,
  setItem: (key,value) => data.set(key,value) });
const list = [{ label:'Соседи', ids:[137, 139] }];
const other = [{ label:'Соседи', ids:[138] }];
const a = shelf('first', storage);
const twin = shelf('same seed', storage);
const stale = shelf('first', storage);
assert.equal(a.write(list), '');
assert.deepEqual(twin.lists, []);
assert.equal(twin.write(other), '');
assert.match(stale.write(other), /другом окне/);
assert.deepEqual(shelf('first', storage).lists, list);
assert.deepEqual(shelf('same seed', storage).lists, other);
assert(!validName('   ') && !validName('a\n') && !validName('а'.repeat(49)));
assert(validName('Экспедиция <3'));
assert.equal(scope({ seed:42 }), null);
assert.equal(scope(null), null);
assert.equal(scope({ world_id:' ' }), null);
assert.equal(scope({ world_id:'0' }), '0');
assert.match(shelf(null, storage).error, /ID/);
assert.match(shelf('x', () => { throw Error(); }).error, /прочесть/);
for (const bad of [
  [...list, ...other], { groups: list }, null,
  ...[[], [1,1], [1.2], [0], [-1], ['3'], [null], [Number.MAX_SAFE_INTEGER + 1]]
    .map(ids => [{label:'Список', ids}]),
  Array.from({length:MAX_LISTS+1}, (_,i) => ({label:String(i), ids:[2]})),
]) {
  assert(a.write(bad));
  assert.deepEqual(a.lists, list);
  const db = storage();
  db.setItem('aiw.people.v1:corrupt', JSON.stringify(bad));
  const corrupt = shelf('corrupt', storage);
  assert(corrupt.error);
  assert.equal(corrupt.write, undefined);
  assert.equal(db.getItem(corrupt.key), JSON.stringify(bad));
}
for (const setItem of [() => {}, () => { throw Error(); }]) {
  const broken = shelf('broken', () => ({ ...storage(), setItem }));
  assert(broken.write(list));
  assert.deepEqual(broken.lists, []);
}
assert.equal(a.write([]), '');
assert.deepEqual(shelf('same seed', storage).lists, other);
console.log('world keys, malformed lists, stale storage, quota and deletion OK');
