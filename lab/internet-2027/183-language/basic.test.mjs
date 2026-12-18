import test from 'node:test';
import assert from 'node:assert/strict';
import { languageMode,message,counted,worldDate,minorMoney,cashDisplay,city,district,job,score,searchFields,watchChange,worth } from '../../../viewer/app/language/locale.js';
import { audit,check } from './check.mjs';
import { messages } from '../../../viewer/app/language/words.js';
const ns=[0,1,2,5,11,21,101,114];
test('plural forms in both languages',()=>{
 for(const [l,words] of [['ru',['жителей','житель','жителя','жителей','жителей','житель','житель','жителей']],['uk',['мешканців','мешканець','мешканці','мешканців','мешканців','мешканець','мешканець','мешканців']]])
   ns.forEach((v,i)=>assert.equal(counted(l,'resident',v),v+' '+words[i]));
 for(const v of [-1,.5,null,NaN,undefined,2**53])assert.equal(counted('uk','post',v),'—');
});
test('RU/UK civil dates are not browser local time; invalid dates are unknown',()=>{
 for(const [l,jan,feb,dec] of [['ru','января','февраля','декабря'],['uk','січня','лютого','грудня']]){
 for(const [s,text] of [['2019-12-31','31 '+dec],['2020-01-01','1 '+jan],['2020-02-29','29 '+feb]])assert.ok(worldDate(l,s).startsWith(text));
 for(const v of [null,0,'2021-02-29','2019-12-00','2020-01-01x','2020-01-01T00:00:00-11:00'])assert.equal(worldDate(l,v),'—');}
});
test('fractional hryvnia, i64-sized values, missing and out-of-range snapshots',()=>{
 for(const l of ['ru','uk']){for(const [n,s] of [[0,'0,00'],[1,'0,01'],[-1,'−0,01'],[12345,'123,45'],[-12345,'−123,45']])assert.equal(minorMoney(l,n),s+'\u00a0₴');
 assert.equal(minorMoney(l,9223372036854775807n).replace(/\s/g,''),'92233720368547758,07₴');
 assert.equal(cashDisplay(l,123.45),minorMoney(l,12345));assert.equal(cashDisplay(l,-.01),minorMoney(l,-1));
 for(const bad of [Infinity,0.123,null,'123.45',2**46,undefined])assert.equal(cashDisplay(l,bad),'—');
 assert.equal(worth(l,null),'—');}
});
test('aliases only for searching, display keeps the original',()=>{
 const resident={id:7,name:'Oле́на @X <&>',profession:'engineer',age:24,city:'kyiv'},copy=JSON.stringify(resident),fields=searchFields(resident);
 for(const q of ['Киев','Київ','Kyiv','Інженер','Инженер','engineer'])assert.ok(score(q,fields)>0,q);
 assert.equal(score('неможливийzz',fields),0);assert.equal(JSON.stringify(resident),copy);
 assert.equal(job('uk','Автор & Син',23),'Автор & Син');assert.equal(city('uk','Київ <центр>'),'Київ <центр>');assert.equal(district('uk','podilskyi'),'Подільський');
 const handle=searchFields({...resident,name:'@KyiV'});assert.equal(score('@Київ',handle),0);assert.ok(score('@KyiV',handle)>0);
 for(const q of ['constructor Київ','ТОSTRING Київ','__proto__ Київ'])assert.doesNotThrow(()=>score(q,fields));
 for(const k of ['constructor','__proto__','toString'])assert.equal(job('uk',k,30),k);
});
test('watch notification translates ONLY system reasons; raw punctuation, whitespace and source remain',()=>{
 const r={id:1,alive:true,name:'@Сцена <&>',city:'kyiv',profession:'teacher',diary:['без правок']};
 assert.equal(watchChange('uk',r,{...r,city:'warsaw'}),r.name+' · Переїзд');
 assert.equal(watchChange('ru',r,{...r,diary:['  Киев: 0,01 ₴\nе\u0301  ']}),r.name+' ·   Киев: 0,01 ₴\nе\u0301  ');
 assert.equal(watchChange('uk',r,{...r,id:2,city:'warsaw'}),'');assert.equal(watchChange('uk',r,{...r}),'');
});
test('unknown mode and message do not silently become a success',()=>{
 for(const k of ['UK',null,'ua',{},'constructor'])assert.equal(languageMode(k),'off');
 assert.throws(()=>message('uk','constructor'));assert.throws(()=>message('ru','found',{found:0,all:1}));
});
test('translation gates reject mutations and new strings',()=>{
 assert.deepEqual(check(),[]);for(const [k,v] of [['new',['Готово']],['x',['Число {n}','Число {m}']],['x',['A',' ']]])assert.ok(audit({...messages,[k]:v},'').length);
 for(const src of ['x.textContent="Готово"','x=`<input title="Адреса">`','x="\\u041f"'])assert.ok(audit(messages,src).length);
 assert.ok(audit(messages,'',['missing']).length);
});
test('city alias does not fuzzily match parts of unrelated names and professions',()=>{
 for(const cityId of ['warsaw','berlin','new_york'])for(const q of ['Kyiv','Київ','Киев'])
   assert.equal(score(q,searchFields({id:2,name:'K y i v',city:cityId,profession:'driver'})),0);
});
test('project inventory detects new literal page, aria and placeholder copy',async()=>{
 const {staticStrings}=await import('./inventory.mjs');
 assert.deepEqual([...staticStrings('// Пояснение\n const text = `<label title="Save changes">Новая строчка</label>`')].sort(),['Save changes','Новая строчка'].sort());
});
test('look-alike and case-distinct handles never collapse into one identity',()=>{
 const a=searchFields({name:'@X',id:1}),b=searchFields({name:'@x',id:2}),c=searchFields({name:'@Х',id:3});
 assert.equal(score('@X',a),1000);assert.equal(score('@X',b),0);assert.equal(score('@Х',a),0);assert.equal(score('@Х',c),1000);
});
test('late HTTP success or error cannot replace a pushed world or decorate stale data',async()=>{
 globalThis.location??={origin:'http://localhost'};
 const {Resource}=await import('../../../viewer/app/core/store.js');
 for(const fail of [false,true]) {
  let resolve,reject,prepared=[];
  const old=new Promise((ok,no)=>{resolve=ok;reject=no;});
  const r=new Resource('world',()=>old,{preferPush:true,prepare:x=>{prepared.push(x.world_id);return x}});
  const p=r.load();const current={world_id:'B',seed:42};r.set(current);
  if(fail)reject(new Error('late A'));else resolve({world_id:'A',seed:42});
  assert.equal(await p,current);assert.equal(r.value,current);assert.equal(r.error,null);assert.deepEqual(prepared,[]);assert.equal(r.version,1);
 }
});
