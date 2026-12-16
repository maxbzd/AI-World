import test from 'node:test';
import assert from 'node:assert/strict';
import {formPointers} from '../../../viewer/app/forms/source-link.js';

const page = {kind:'page',world_id:'fiction-1',site_id:18,id:20,version:2};
const source = {world_id:'fiction-1',site_id:18,page_id:20,version:2,published_seq:25};
const form = {page_id:28,version:3,kind:'booking'};
const accepted = {source,forms:[form]};
const check = (x,p=page,seq=25) => formPointers(x,p,seq);
test('pins one edition and uses only the local form path', () => {
  assert.deepEqual(check(accepted),[{
    label:'Запись · форма №28',
    href:'/forms.html?world_id=fiction-1&page_id=28&version=3&source_seq=25'
  }]);
  assert.equal(check({source,forms:[form,{page_id:29,version:1,kind:'application'}]}).length,2);
});
test('world, site, page, edition, sequence must all agree', () => {
  for (const [key,value] of Object.entries({world_id:'other',site_id:19,page_id:21,version:3,published_seq:26})) {
    assert.deepEqual(check({source:{...source,[key]:value},forms:[form]}),[]);
  }
  assert.deepEqual(check(accepted,page,27),[]);
  assert.deepEqual(check(accepted,{...page,kind:'post'}),[]);
});
test('no payload, unexpected fields, invalid IDs, unknown types and duplicate pointers close', () => {
  for (let bad of [null,{}, {source,forms:[]},{source,forms:[form,form]},
    {source,forms:Array.from({length:33},(_,i)=>({...form,page_id:100+i}))}]) {
    assert.deepEqual(check(bad),[]);
  }
  for (let fields of [{href:'https://example.invalid'},{actor:1},{page_id:0},
    {version:'1'},{page_id:NaN},{page_id:2**53},{kind:'constructor'}]) {
    assert.deepEqual(check({source,forms:[{...form,...fields}]}),[]);
  }
  assert.deepEqual(check({source:{...source,owner_id:1},forms:[form]}),[]);
});
