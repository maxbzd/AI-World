import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {area, byFilter, linked, hoursLabel} from '../../../viewer/app/maps/areas.mjs';
import {insideDistrict,zonesFor} from '../../../viewer/kyiv/venues.js';

for(const [city,dir] of [['kyiv','kyiv2019'],['warsaw','atlas/warsaw']]){
  test(city+' · только непустые уникальные полигоны района',()=>{
    const data=JSON.parse(readFileSync((process.env.MAPS_DATA || 'viewer/data')+'/'+dir+'/index.json'));
    let bound=0;
    for(const [id,{relation,cell}] of zonesFor(city)){
      const a=area(city,id,data);
      if(id==='other'){assert.equal(a,null);continue;}
      assert(a,id);
      assert.deepEqual(a.center, cell.split('_').map(v=>(Number(v)+0.5)*data.size));
      const noTiles=area(city,id,{districts:data.districts});
      assert(insideDistrict(data.districts,relation,...noTiles.center),id);
      assert(insideDistrict(data.districts,relation,...a.center),id);
      assert(!('building' in a));
      assert.equal(area(city,id,{districts:data.districts.concat(data.districts)}), null);
      bound++;
    }
    assert.equal(bound,city==='kyiv'?10:13);
    assert.equal(area(city,'unknown',data),null);
  });
}
test('одноимённые фирмы после переезда: сравнение на тех же записях',()=>{
  const points=[{business:7,district:'a'},{business:3,district:'b'}].map(x=>({...x,name:'Атлас',category:'Кафе'}));
  assert.deepEqual(byFilter(points,{query:'атЛас'}).map(p=>p.business),[3,7]);
  assert.equal(byFilter(points,{query:'#3',district:'a'}).length,0);
  const measure = data=>[data.filter(p=>data.find(q=>q.name===p.name).business===p.business).length,
    data.filter(p=>byFilter(data,{query:'#'+p.business,district:p.district})[0]?.business===p.business).length];
  assert.deepEqual(measure(points),[1,2]);
  points[1].district='a';
  assert.deepEqual(measure(points),[1,2]);
  assert.deepEqual(byFilter(points,{district:'b'}),[]);
  assert.deepEqual(byFilter(points,{open:true}),[]);
  points[0].open_now=true;
  assert.deepEqual(byFilter(points,{open:true}),[points[0]]);
});
test('снимок не переносится между мирами и шагами',()=>{
  const a={world_id:'a',revision:11,now_minute:3};
  for(const p of [{world_id:'b'},{revision:12},{now_minute:4}])assert.equal(linked(a,{...a,...p}),false);
  assert.equal(linked(a,{...a}),true);
});
test('часы закрытия не заменяют отсутствие расписания',()=>{
  assert.equal(hoursLabel(null),'Часы неизвестны');
  assert.equal(hoursLabel({start:0,end:1440}),'00:00–24:00');
  assert.equal(hoursLabel({start:1380,end:120}),'23:00–02:00 · до утра');
});
test('повреждённая геометрия не даёт ложного перехода и не ломает список',()=>{
  const id='pecherskyi', relation=zonesFor('kyiv').get(id).relation;
  for(const parts of [null,{},[null],[[0,1,2,3,4]],[[0,0,1,1,2,2]],[[0,0,0,2,NaN,1]]]){
    assert.equal(area('kyiv',id,{districts:[null,[relation,'Печерск',parts,1,1]]}),null);
  }
  assert.equal(area('kyiv',id,{districts:[[relation,'',[[0,0,0,3,3,3]],1,2]]}),null);
});
