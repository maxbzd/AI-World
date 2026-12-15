import assert from 'node:assert/strict';
import { rowsOf, search, filter, picker } from '../../../viewer/app/pages/people-search.js';
import { fuzzyScore } from '../../../viewer/app/core/util.js';

const person = (id, name, profession, data = {}) =>
  ({ id, name, profession, age: 27, city: 'kyiv', net_worth_uah: id * 10, ...data });
const residents = [
  person(1, 'Ren Endo', 'teacher'),
  person(2, 'Renzo Endo', 'courier', { followers: 50000 }),
  person(3, 'Марта Зарічна', 'Архивист трамвайных звуков', { occupation: { schedule: 'part_time' } }),
  person(4, 'Марта Зарічна', 'Реставратор старинных книг', { city: 'lviv' }),
  person(5, 'Olena Melnyk', 'doctor', { observed: true, has_plans: true }),
  person(6, 'Артём Мороз', 'Повар', { diary: ['архивист трамвайных звуков'], alive: false }),
  person(7, 'Роман Вовк', '3D-художник'),
  person(8, 'Яна Русова', 'C++ разработчик'),
  person(9, 'Галина Смирнова', 'C# разработчик'),
  person(10, 'Анна Москвина', 'teacher'),
  person(11, 'Денис Сергєєв', 'Тестувальник ігор'),
  person(12, 'Кирилл Пак', null),
  person(138, 'Марта Зарічна', 'Певица', { age: 46 }),
  person(1138, 'Тамара Горная', 'engineer'),
];
const rows = rowsOf({ residents });
const cases = [
  ['Ren Endo', 1], ['№138', 138], ['#138', 138], ['зарічна 138', 138],
  ['архивиста трамвайных звуков', 3], ['реставратором книг', 4],
  ['учителей', 10], ['тестувальника', 11], ['артем', 6], ['3D художник', 7],
  ['Мельник', 5], ['Olena Melnik', 5], ['елена', 5], ['C++', 8], ['C#', 9],
  ['#38', null], ['служба доставки', null], ['врач инженер', null],
  ['несуществующее', null], ['архивист мороз', null], ['наставник', null],
];
const opts = { q:'', age:'', status:'all', sort:{key:'nw',dir:-1} };
const byMoney = [...rows].reverse();
for (const [name, find] of [
  ['R6', q => byMoney.filter(x => fuzzyScore(q,
    [x.name, x.profRu, x.prof, x.cityRu, x.id].join(' ')) > 0)],
  ['lexical', q => search(byMoney, q, false)],
  ['forms', q => search(byMoney, q)],
]) {
  const wrong = cases.filter(([q, id]) => (find(q)[0]?.id ?? null) !== id);
  console.log(name, cases.length - wrong.length, '/', cases.length, wrong);
  if (name === 'forms') assert.deepEqual(wrong, []);
}
const ids = (extra, set) => filter(rows, { ...opts, ...extra }, set).map(x => x.id);
assert.deepEqual(ids({ q:'Зарічна', city:'kyiv', age:'25-39', kind:'custom' }), [3]);
assert.deepEqual(ids({ q:'МарТА Зарічна' }), [138,4,3]);
assert.deepEqual(ids({ kind:'part_time' }), [3]);
assert.deepEqual(ids({ status:'watch' }), [5]);
assert.deepEqual(ids({ status:'dead' }), [6]);
assert.deepEqual(ids({ q:'звук' }), [3]);
assert.deepEqual(ids({ q:'138' }, new Set([1138])), []);
assert.deepEqual(ids({ q:'№138', status:'has_plans' }), []);
const live = rows.filter(x => x.alive);
const draw = picker(() => .125);
const round = live.map(() => draw(rows).selected.id);
assert.deepEqual(new Set(round), new Set(live.map(x=>x.id)));
assert.notEqual(draw(rows).selected.id, round.at(-1));
assert.equal(draw([rows[5]]), null);
assert.equal(draw([rows[0]]).selected.id, 1);
assert.equal(draw([rows[0]]).selected.id, 1);
const tickets = live.map((_, i) => picker(() => (i + .5) / live.length)(rows).selected.id);
assert.deepEqual(tickets, live.map(x=>x.id));
console.log('filters, disambiguation, rotation and equal ticket intervals OK');
// Review regressions outside the fixed 21-task comparison.
const unusual = rowsOf({ residents: [
  person(7, 'Ірина Борщ', 'Мастер 5 разряда'),
  person(8, 'Таня Руденко', 'Мастер 55 разряда'),
  person(9, 'Ким Пак', 'constructor'),
  person(11, 'Коллизия', 'cashier'), person(11, 'Дубль', 'doctor'),
  null, { id: '7', name: 'Неверный номер' },
] });
assert.deepEqual(unusual.map(x=>x.id), [7,8,9]);
assert.equal(search(unusual,'мастер 5 разряда')[0]?.id, 7);
assert.deepEqual(search(unusual,'№5 мастер'), []);
assert.deepEqual(search(unusual,'5'), []);
assert.equal(search(unusual,'constructor')[0]?.id, 9);
console.log('numbered titles and malformed records OK');

// Second review: final -ец/-ець loses its vowel in oblique forms.
const trades = rowsOf({ residents: [
  person(1, 'Молния', 'Кравець'), person(2,'Ян', 'Ловец снов'),
  person(3, 'Эльза', 'Продавец цветов'), person(4, 'Илья', 'Спец'),
] });
for (const [q,id] of [['кравця',1],['ловца снов',2],['продавцом цветов',3],['спца',null]]) {
  assert.equal(search(trades,q)[0]?.id ?? null,id,q);
}
console.log('terminal -ец/-ець regressions OK');
