// New cases after freezing weights: no changes to the original comparison set.
import { fixture, benchmark, control } from './baseline.mjs';
import { search, strategies } from '../../../viewer/app/search/rank.js';
import assert from 'node:assert/strict';

const rows=[
  [201,'page',91,'Зелёный дом','Письма с холма','Детский кружок оригами. Площадь Звёзд.',57],
  [202,'post',92,'Дарина Береза','Зміна адреси','Купуємо папір для оригамі у Вінниці.',0],
  [203,'page',93,'Дарина Береза','Папір для майстрів','Розпродаж: аркуші, картон.',17],
  [204,'comment',94,'Олесь Ріка','Купуємо папір','Це хибна адреса. Крамниця на площі Року.',1],
  [205,'document',92,'Дарина Береза','Місячна майстерня','Працюємо лише зранку. Вінниця.',3],
  [206,'app',95,'Городок','Оригами на ходу','Схемы бумажных цветов. Екатеринбург.',0],
  [207,'post',96,'Ян Холм','Письма с холма','Новый сезон писем завершён.',6],
  [208,'page',97,'Вересень','Клуб №75','Виставка колекції. Вхід вільний.',3],
  [209,'post',98,'Назар Березенко','Ціна','Клуб №750. Фото.',0],
  [210,'document',99,'Тихий двор','Фонари','Рисовали мокрой кистью.',20],
  [211,'page',100,'Дах','Колекція','Художня кераміка.',1],
];
const sets=[
  ['positive','кружок ОРИГАМИ',[201]],
  ['positive','папір',[202,203,204]],
  ['positive','Береза',[202,203,205]],
  ['positive','Дарина Береза',[203],{author:93}],
  ['positive','купуємо папір',[202,204],{phrase:true}],
  ['positive','клуб 75',[208]],
  ['positive','Письма холма',[207],{days:7}],
  ['positive','Зеленый дом',[201]],
  ['positive','виствака',[208]],
  ['positive','сезон',[207]],
  ['positive','вхід вільний',[208]],
  ['positive','художня керамка',[211]],
  ['positive','деревце из бумаги',[206]],
  ['positive','Утренняя мастерская',[205]],
  ['negative','клуб 7',[]],
  ['negative','Папір',[],{kind:'document'}],
  ['negative','Береза',[],{author:98}],
  ['negative','сезон',[],{days:1}],
  ['negative','мокрой рисовали',[],{phrase:true}],
  ['negative','северное сияние',[]]
];
const s=fixture(rows);
for (const type of ['feed','words',...Object.keys(strategies)]) {
  const top=Object.hasOwn(strategies,type)
    ? (q,f)=>search(s,s.world_id,q,f,type).hits.map(h=>h.doc.target.id) : control(type,rows);
  const {groups, top5}=benchmark(top,sets);
  if (Object.hasOwn(strategies,type)) {
    assert.deepEqual(top('Береза',{author:93}),[203]);
    assert.equal(groups.all.falseAnswers,0);
  }
  console.log(JSON.stringify({type,score:groups.all,
    missed:sets.filter(([,q,g],i)=>g.length && !top5[i].some(id=>g.includes(id))).map(([,q])=>q)}));
}
