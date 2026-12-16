import test from 'node:test';
import assert from 'node:assert/strict';
import { fixture, rows, benchmark, control } from './baseline.mjs';
import { search, visible, pin, resolve, strategies } from '../../../viewer/app/search/rank.js';

const docs=fixture(), id=docs.world_id;
const find=(q, f={}, s=docs, engine='google')=>search(s,id,q,f,engine);
const ids=(...args)=>find(...args).hits.map(hit=>hit.doc.target.id);
const fresh=(text='Три излучины')=>fixture([[91,'post',41,'Мирон Вода','Полдень',text,2]]);

test('each strategy beats both frozen baselines; no manufactured positive on negatives',()=>{
  const base = ['feed','words'].map(m=>benchmark(control(m)).groups.all.recall);
  for (const engine of Object.keys(strategies)) {
    const report=benchmark((q,f)=>ids(q,f,docs,engine));
    const result=report.groups.all;
    assert.deepEqual([result.n,result.empty,result.falseAnswers],[40,10,0]);
    assert.ok(result.recall>Math.max(...base));
    assert.ok(report.groups.small.hit>=8);
    assert.equal(report.groups.names.hit,10);
    assert.deepEqual(ids('взнос 500',{},docs,engine),[12]);
  }
});
test('phrase within one field, not stitched across heading or name',()=>{
  assert.deepEqual(ids('Читаем детектив',{phrase:true}),[3]);
  assert.deepEqual(ids('детектив книжный',{phrase:true}),[]);
  assert.deepEqual(ids('шахматный турнир',{phrase:true}),[12]);
  assert.deepEqual(ids('обмен КНИЖНЫЙ',{phrase:true}),[36]);
});
test('one unambiguous typo, never ambiguous, short or numerical guesses',()=>{
  const one = fresh('Молоко. Гид 107. Сад.');
  for (const q of ['Молко','молокко','молокоа','молокр','молкоо']) {
    assert.deepEqual(find(q,{},one).fixes,[[q.toLowerCase(),'молоко']]);
  }
  assert.deepEqual(ids('молоко',{},one),[91]);
  assert.deepEqual(ids('молко',{phrase:true},one),[]);
  for (const q of ['Суд','10','!!!','молоко 117','']) assert.deepEqual(ids(q,{},one),[]);
  assert.deepEqual(ids('галерея',{},fresh('Галерею и галереи')),[]);
});
test('homonyms must remain distinct, transliteration may bridge but never rename a person',()=>{
  assert.deepEqual(new Set(ids('Олена Мороз')),new Set([3,5]));
  assert.deepEqual(ids('Мороз',{author:14}),[4]);
  assert.deepEqual(ids('Мороз',{author:37}),[]);
  assert.equal(find('Мороз',{author:13}).hits[0].doc.name,'Olena Moroz');
});
test('locality changes order, but only a public mention contributes',()=>{
  const local=fixture([[1,'page',2,'А','Рынок','Улица Сливы',29],
                       [2,'page',3,'Сливы','Рынок','Канал',0]]);
  assert.deepEqual(ids('рынок',{},local,'bing'),[2,1]);
  assert.deepEqual(ids('рынок',{local:'Сливы'},local,'bing'),[1,2]);
  assert.deepEqual(ids('рынок',{local:'Сливы'},local,'google'),[1,2]);
  assert.equal(find('рынок',{local:'Сливы'},local).hits[1].reasons.includes('Упоминается место'),false);
});
test('diversity is source-first, not ID-first or a global cap',()=>{
  const sample=fixture([...rows.filter(r=>[21,22,23,24,25,26].includes(r[0])),
                        [36,'post',41,'Сова','Библиотека','Книжный обмен',29]]);
  const a=ids('обмен',{},sample,'bing'), b=ids('обмен',{},sample,'duck');
  assert.deepEqual(b.slice(0,2),[21,36]);
  assert.equal(b.length,5); assert.notDeepEqual(a,b);
  assert.deepEqual(b,ids('обмен',{}, {...sample, documents:[...sample.documents].reverse()},'duck'));
});
test('snapshot boundaries, rights, expiry, unlisted, drafts and future revisions',()=>{
  for(const changes of [{status:'deleted'},{listed:false},{visibility:'private'},
    {visibility:'group'},{public_context:false},{public_context:undefined},
    {status:'paused'},{status:'draft'},{source_seq:0},{source_seq:1001},
    {expires_minute:docs.now_minute},{published_minute:docs.now_minute+1}]) {
    const s=fresh(), d=s.documents[0], ref=pin(d);
    Object.assign(d,changes);
    assert.deepEqual(visible(s,id),[]);
    assert.deepEqual(find('излучиан',{},s),{hits:[],fixes:[]});
    assert.equal(resolve(s,id,ref),null);
  }
});
test('pin revalidated against every component, not against title or display name',()=>{
  const s=fresh(), d=s.documents[0], ref=pin(d);
  assert.deepEqual(resolve(s,id,ref),d);
  assert.equal('text' in ref,false);
  for (const part of [{id:5},{world_id:'other'},{app_id:4},{version:7},{kind:'page'}]) {
    assert.equal(resolve(s,id,{...ref,target:{...ref.target,...part}}), null);
  }
  assert.equal(resolve(s,id,{...ref,author:42}),null);
  assert.equal(resolve(s,id,{...ref,source_seq:90}),null);
  d.target.version++; d.source_seq++;
  assert.equal(resolve(s,id,ref),null);
});
test('no silently partial response for a mixed or malformed snapshot',()=>{
  const s=fresh(); assert.throws(()=>visible(s,'other'));
  s.documents.push(structuredClone(s.documents[0]));
  assert.throws(()=>find('три',{},s),/target/);
  s.documents[1].target.world_id='other';
  assert.throws(()=>search(s,id,'три'),/target/);
  assert.throws(()=>search(docs,id,'три',{},'constructor'));
  assert.throws(()=>search(docs,id,'а'.repeat(181)));
  assert.throws(()=>search(docs,id,'а '.repeat(17)));
  assert.throws(()=>search(docs,id,'а',{days:-1}));
});
test('source and topic refinements are exact, no non-query by local hint',()=>{
  assert.deepEqual(ids('детектив',{topic:'Детектив'}),[16]);
  assert.deepEqual(ids('детектив',{topic:'Книжный'}),[]);
  assert.deepEqual(ids('',{local:'Київ'}),[]);
  for (const q of ['Київ','КНИЖНЫЙ','ґрунт','ніЧний']) {
    assert.ok(find(q).hits.every(h=>h.reasons.length>0 && Number.isFinite(h.score)));
  }
});
