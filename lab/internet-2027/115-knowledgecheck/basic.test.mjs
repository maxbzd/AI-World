import {test} from 'node:test';
import assert from 'node:assert/strict';
import '../../../viewer/app/knowledgecheck/evidence.js';
const {verify}=globalThis.Knowledge115;
const make=()=>({
  format:'knowledgecheck/1',scope:'0'.repeat(32),world_id:'local.R6',now:33,revision:10,
  posts:[{target:{world_id:'local.R6',kind:'post',id:1,version:1,source_seq:4,author:2,at_minute:5},
    topic:'Встречи',text:'Сегодня в 17:00',link:null}]
});
test('открытая запись не означает чтение или решение',()=>{
  const world=make();
  const a=verify(world);
  assert.equal(a.actor,null);
  assert.equal(a.archive.length,0);
  assert.equal(a.actions.length,0);
  assert.equal(a.stance(1).choice,'unread');
  assert.equal(a.stance(1).index,null);
  assert.deepEqual(a.resolve(world.posts[0].target),world.posts[0]);
});
test('подписка из старой записи R6 проверяется отдельно',()=>{
  const world=make();
  world.personal={actor:1,actions:[],archive:[{seq:9,at:12,post:1,source_seq:4,published:5,author:2}]};
  const a=verify(world);
  assert.equal(a.archive.length,1);
  assert.equal(a.actions.length,0);
  world.personal.archive[0].author=3;
  assert.throws(()=>verify(world));
});
for(const [name,patch] of Object.entries({
  world_id:'other',kind:'page',id:2,version:2,source_seq:8,author:3,at_minute:6
})){
  test('подмена ссылки: '+name,()=>{
    const w=make(), a=verify(w);
    assert.throws(()=>a.resolve({...w.posts[0].target,[name]:patch}));
  });
}
test('обрезанный или будущий снимок нельзя подать как пустой',()=>{
  for(const bad of [{revision:3},{now:4},{posts:null},{format:'2'}, {scope:null}, {reader:1}])
    assert.throws(()=>verify({...make(),...bad}));
  assert.equal(verify({...make(),posts:[]}).posts.size,0);
});

function batch(size) {
  const w=make(), p=w.posts[0];
  w.posts=Array.from({length:size},(_,i)=>({...p,text:'Текст '+(i+1),target:{...p.target,id:i+1}}));
  return w;
}
test('одна запись R6: до четырёх разных публикаций с точными целями',()=>{
  for(const n of [2,4]) {
    const d=batch(n), checked=verify(d);
    assert.equal(checked.posts.size,n);
    for(const p of d.posts) assert.equal(checked.resolve(p.target).text,'Текст '+p.target.id);
  }
});
test('невозможные группировки: чужой автор, разная минута, разрыв, 5 действий, конфликт с подпиской',()=>{
  const b=()=>batch(2);
  for(const patch of [{author:22},{at_minute:6},{id:3},{id:1}]) {
    const w=b(); Object.assign(w.posts[1].target,patch); assert.throws(()=>verify(w));
  }
  assert.throws(()=>verify(batch(5)));
  const w=b();w.personal={actor:3,actions:[],archive:[{seq:4,at:5,source_seq:4,published:5,author:2,post:1}]};
  assert.throws(()=>verify(w));
});
test('точные границы окна, текста и темы: допустимый максимум и отказ за пределами',()=>{
  const w=batch(400); w.revision=400;
  for(const p of w.posts) p.target.source_seq=p.target.id;
  w.posts[0].text='ы'.repeat(1024);w.posts[0].topic='т'.repeat(128);
  assert.equal(verify(w).posts.size,400);
  for(const field of ['text','topic']) {
    const x=structuredClone(w);x.posts[0][field]+='Я';assert.throws(()=>verify(x));
  }
  const extra=structuredClone(w.posts[399]);extra.target.id=extra.target.source_seq=401;
  w.revision=401;w.posts.push(extra);assert.throws(()=>verify(w));
});
