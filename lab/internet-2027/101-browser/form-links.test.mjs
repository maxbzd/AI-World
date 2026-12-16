import test from 'node:test';
import assert from 'node:assert/strict';
import {exactForm,formLabel,formPath,linkedForms} from '../../../viewer/app/browser/form-links.js';
import {edition} from '../../../viewer/app/browser/edition.js';
import {project,fresh,navigate,restore} from '../../../viewer/app/browser/model.js';
import {render} from '../../../viewer/app/browser/view.js';

const wid='w-fixture', dest={kind:'page',world_id:wid,site_id:18,id:20,version:1};
const src={world_id:wid,site_id:18,page_id:20,version:1,published_seq:23};
const form={page_id:22,version:2,kind:'application'};
const second={page_id:24,version:2,kind:'booking'};
const pointers={source:src,forms:[form,second]};
const publish={world_id:wid,minute:9,revision:29,data:{...src,owner_id:5,
  visibility:'public',state:'published',title:'Студия',source_seq:21,at_minute:5,
  content:{title:'Студия',blocks:[{kind:'text',text:'Текст выпуска'}]}}};
const page={target:{world_id:wid,site_id:22,page_id:22,version:2,published_seq:26,owner_id:5},
  terms:{source:{...src,owner_id:5},service:{kind:'application'},unit_minor:0,title:'Заявка'},closed:false};
const view={world_id:wid,actor:null,entries:[],more_pages:false,more_entries:false,minute:9,revision:29,pages:[page]};
const [first]=linkedForms(pointers,dest,publish);

test('only the full five-field edition source, including the publication event, can advertise forms',()=>{
  assert.deepEqual(first,{source:src,form});
  for (const [field,value] of Object.entries({
    world_id:'w-copy',site_id:19,page_id:21,version:2,published_seq:21,
  })) assert.deepEqual(linkedForms({...pointers,source:{...src,[field]:value}},dest,publish),[],field);
  assert.deepEqual(linkedForms({...pointers,source:{...src,owner_id:5}},dest,publish),[]);
  assert.deepEqual(linkedForms({...pointers,source:{...src,published_seq:'23'}},dest,publish),[]);
  assert.deepEqual(linkedForms(pointers,{...dest,kind:'post'},publish),[]);
});

test('missing dependency, anonymous page, permission loss, bad or duplicate pointers fail closed',()=>{
  const read = p => linkedForms(p,dest,publish);
  for(const payload of [undefined,null,{},[],{...pointers,href:'/forms.html'},{
    ...pointers,forms:[form,{...form,version:3}]
  },{...pointers,forms:[{...form,kind:'other'}]},{...pointers,forms:[{...form,actor:5}]},{
    ...pointers,forms:[{...form,version:0}]
  },{...pointers,forms:Array.from({length:33},(_,i)=>({...form,page_id:40+i}))}])
    assert.deepEqual(read(payload),[]);
  for(const patch of [{owner_id:undefined},{owner_id:null},{owner_id:0},{visibility:'private'},{state:'draft'}])
    assert.deepEqual(linkedForms(pointers,dest,{...publish,data:{...publish.data,...patch}}),[]);
});

test('local read and view URLs contain only the verified world, form/version and host publication',()=>{
  assert.equal(formLabel(first),'Заявка · форма №22');
  assert.equal(formPath(first),'/forms.html?world_id=w-fixture&page_id=22&version=2&source_seq=23');
  assert.equal(formPath(first,true),'/api/forms?world_id=w-fixture&page_id=22&version=2&source_seq=23');
  assert.equal(formPath({...first,source:{...src,world_id:'foreign?actor=5'}}),null);
  assert.equal(formPath({...first,form:{...form,href:'/elsewhere'}}),null);
  assert.equal(formPath(null),null);
});

test('the card itself must be an exact anonymous read including its five source fields and kind',()=>{
  const match=v=>exactForm(v,first,publish);
  assert.equal(match(view),true);
  for(const p of [null,{...view,pages:[]},{...view,pages:[page,page]},{...view,actor:5},
    {...view,entries:[{}]},{...view,more_entries:true},{...view,world_id:'w-copy'},
    {...view,minute:8},{...view,revision:28}]) assert.equal(match(p),false);
  for(const [key,value] of Object.entries({...src,owner_id:5})) {
    const different = typeof value === 'number' ? value+1 : 'w-copy';
    assert.equal(match({...view,pages:[{...page,terms:{...page.terms,source:{...page.terms.source,[key]:different}}}]}),false,key);
  }
  for(const patch of [{closed:true},{target:{...page.target,version:3}},
    {target:{...page.target,published_seq:23}},{target:{...page.target,owner_id:6}},
    {terms:null},{terms:{...page.terms,service:{kind:'booking'}}}])
    assert.equal(match({...view,pages:[{...page,...patch}]}),false);
});

test('render has voluntary buttons, never owner, form terms, or durable form grants',()=>{
  const data=project({world_id:wid,format:1,now_minute:9,seed:'44',names:[],posts:[]},wid);
  const state=fresh(), link={address:'club.sim/start',world_id:wid,
    hops:[{domain_id:14,tenure_seq:14,binding_seq:29}],destination:dest};
  navigate(state,link);
  const doc=edition(publish,dest,data.minute);
  const paint=forms=>render({s:state,data,doc:{...doc,forms},profile:0});
  assert.doesNotMatch(paint([]),/data-b101="form" .+data-index|Формы выпуска/);
  const freshHTML=paint(linkedForms(pointers,dest,publish));
  assert.match(freshHTML,/Формы выпуска/);
  assert.match(freshHTML,/data-b101="form" data-index="0">Заявка · форма №22/);
  assert.doesNotMatch(freshHTML,/owner_id|\/forms.html|source_seq|Автор №5/);
  const saved=JSON.stringify(state);
  assert.doesNotMatch(saved,/source_seq|published_seq|Студия|forms/);
  assert.deepEqual(restore(saved,wid),state);
});
