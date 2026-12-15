import assert from 'node:assert/strict';
import test from 'node:test';
import { heroes, matches, saveKey, selectStories } from '../../viewer/app/pages/overview/stories.js';

const world = { date:'2024-03-01', seed:7, world_id:'a', _by:new Map(Array.from({length:8},(_,i)=>[i+1,{}])) };
const item = (id,day,person=1) => ({ id:`${id}-0`, date:day, kind:'culture', importance:2,
  headline:'Новая работа', people:[person], businesses:[] });
const feed = (items=[],publications=[]) => ({date:world.date,items,overview:{seed:'7',world_id:'a',publications}});
const project = { id:3,title:'Вход',need:'Доступность',owner:3,partner:4,created:'2024-01-20',
  published:'2024-02-29',fee_uah:50,users:9,steps:['Личное'],invite:7 };
const select = (data,options) => selectStories(world,data,options);

test('семидневное окно, високосная граница, несуществующие даты и будущее',()=>{
  const records = ['2024-02-23','2024-02-24','2024-02-29','2024-02-30','2024-03-01','2024-03-02'];
  const [s] = select(feed(records.map((d,i)=>item(i,d))),{days:7});
  assert.equal(s.lead.date,'2024-03-01');
  assert.deepEqual(s.prior.map(r=>r.date),['2024-02-24','2024-02-29']);
});

test('ключи сохранений, устаревший ответ и старый сервер',()=>{
  assert.notEqual(saveKey(world), saveKey({...world,world_id:'b'}));
  assert.notEqual(saveKey(world), saveKey({...world,world_id:null}));
  assert.equal(matches(world,{...feed(),date:'2024-02-29'}),false);
  assert.equal(matches({...world,world_id:'b'},feed()),false);
  assert.equal(matches({...world,seed:8},feed()),false);
  assert.equal(matches(world,{date:world.date,items:[]}),true);
  assert.deepEqual(select(null),[]);
});

test('пять разных существующих героев, без скрытой подмены личности',()=>{
  assert.deepEqual(heroes([1,1,2,'3',3,-2,0,4,10,5,6],world),[1,2,3,4,5]);
  assert.deepEqual(heroes('not-a-list',world),[]);
});

test('частные категории, дубли и секретные поля исключены даже при высокой важности',()=>{
  const base=item(1,world.date);
  const unsafe=['secret','diary','health','chat','love','death','__proto__','social','unknown']
    .map((kind,i)=>({...base,id:`${i+2}-0`,kind,importance:3,headline:'Личное'}));
  const found=select(feed([...unsafe,{...base,note:'Личное'},base],[project]));
  assert.equal(found.length,2);
  assert.ok(!JSON.stringify(found).includes('Личное'));
  assert.deepEqual(found[0].lead.people,[3,4]);
  assert.equal(found[0].lead.price,50);
  assert.equal(found[0].lead.users,9);
});

test('цена ноль отлична от неизвестной, отрицательная цена не становится бесплатной',()=>{
  assert.equal(select(feed([],[{...project,fee_uah:0}]))[0].lead.price,0);
  for (const fee_uah of [null,-1,2.5,Infinity]) assert.deepEqual(select(feed([],[{...project,fee_uah}])),[]);
});

test('хронология требует общего участника или фирмы и строго более ранней даты',()=>{
  const a = {...item(1,'2024-02-26',5),businesses:[8]};
  const b = {...item(2,'2024-02-27',1),businesses:[8]};
  const c = {...item(3,world.date,1),importance:3};
  const d = item(4,world.date,1);
  const [s] = select(feed([a,b,c,d]));
  assert.equal(s.lead.id,'3-0');
  assert.deepEqual(s.prior.map(r=>r.id),['2-0']); // no transitive guess through #2
  const [sale] = select(feed([a,b]));
  assert.deepEqual(sale.prior.map(r=>r.id),['1-0']);
});

test('хотя бы один герой имеет приоритет, фильтр по человеку не подсаживает других',()=>{
  const items=Array.from({length:300},(_,i)=>item(i,world.date,i+1));
  const data=feed(items);
  const found=select(data,{pinned:[8]});
  assert.equal(found.length,3);
  assert.deepEqual(found[0].lead.people,[8]);
  assert.deepEqual(select(data,{focus:999}),[]);
  assert.equal(select(data,{focus:6}).length,1);
  assert.deepEqual(select(data,{pinned:[8]}),found);
});

test('новость о закрытии не разрешает выводить цену продажи или причину из соседней записи',()=>{
  const close={...item(1,world.date),kind:'company',headline:'Компания «Вход» закрылась',icon:'📉',body:''};
  const [s]=select(feed([close,{...item(2,'2024-02-29'),body:'Есть причина'}]));
  assert.equal(s.lead.closed,true);
  assert.equal(s.lead.body,'');
  assert.equal(s.lead.price,undefined);
});

test('длинный идентификатор записи не округляется в Number',()=>{
  const s = select(feed([{...item(1,world.date),id:'2305843009213693951-1'}]));
  assert.equal(s[0].lead.key,'n2305843009213693951-1');
});

test('неопубликованный проект не попадает в карточки даже в испорченной выборке',()=>{
  for (const stage of ['ready','stopped','draft']) assert.deepEqual(select(feed([],[{...project,stage}])),[]);
});

test('контраст текста, кнопок и индикатора фокуса относительно худшего фона',async()=>{
  const { readFile }=await import('node:fs/promises');
  const css=await readFile(new URL('../../viewer/app/pages/overview/overview.css',import.meta.url),'utf8');
  const palette=await readFile(new URL('../../viewer/app/desktop.css',import.meta.url),'utf8');
  function l(token) {
    const hex = token.startsWith('--') ? palette.match(new RegExp(token+':\\s*(#[a-f0-9]{6})\\b','i'))?.[1] : token;
    assert.ok(hex && css.includes(token),token);
    const rgb = hex.slice(1).match(/../g).map(x=>Number.parseInt(x,16)/255)
      .map(c=>c<=.04045?c/12.92:((c+.055)/1.055)**2.4);
    return .05+rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722;
  }
  const bg=Math.max(...['#432d44','#2f273f','--bg-1','--bg-2','--bg-3','--bg-4'].map(l));
  assert.ok(l('--text-3')/bg>=4.5);
  assert.ok(l('--text')/bg>=4.5);
  assert.ok(l('--accent')/l('#23180a')>=4.5);
  assert.ok(l('#f2f7ff')/l('--bg-4')>=4.5);
  assert.ok(l('--accent')/bg>=3);
});

test('в обзор попадает только первая фактическая продажа; не раскрывать покупателя и не подменять продавца', () => {
  const event = { kind:'company', event:'service_sale', date:world.date, company_id:5, price_minor:66362, buyer:77 };
  const selectSale = (first, sold=1) => selectStories({
    ...world,
    businesses:[{id:5, owner:8, name:'Мастерская', pilot:{ idea:3, first, sold, refused:2, net_minor:10 }}],
  },feed([],[project]));
  const [s] = selectSale(event);
  assert.equal(s.lead.key,'s5');
  assert.match(s.lead.body,/663,62 ₴/);
  assert.deepEqual(s.lead.firms,[5]);
  assert.deepEqual(s.lead.people,[3,4]);
  assert.equal(s.prior[0].key,'p3');
  assert.ok(!JSON.stringify(s).includes('buyer'));
  for (const first of [null,{...event,company_id:2},{...event,event:'investment'},
       {...event,date:'2030-01-01'},{...event,price_minor:0}]) {
    assert.equal(selectSale(first)[0].lead.kind,'project');
  }
  assert.equal(selectSale(event,0)[0].lead.kind,'project');
});
