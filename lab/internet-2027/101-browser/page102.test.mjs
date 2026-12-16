import test from 'node:test';
import assert from 'node:assert/strict';
import {address,link,source,checkResolution,project,fresh,navigate,change,restore,page} from '../../../viewer/app/browser/model.js';
import {editionPath,edition} from '../../../viewer/app/browser/edition.js';
import {render} from '../../../viewer/app/browser/view.js';

const world = 'w-page';
const ref = {world_id:world,kind:'page',id:14,site_id:8,version:2};
const pin = {world_id:world,address:'circle.sim/start',hops:[{domain_id:8,tenure_seq:9,binding_seq:20}],destination:ref};
const query = {op:'lookup',address:pin.address};
const data = project({world_id:world,format:1,seed:'22',now_minute:123,
  names:[{id:1,name:'Олена',visibility:'public'}],
  posts:[{id:14,author:1,visibility:'public',version:1,created_minute:1,date:'2019-01-01',
    topic:'Старая запись',text:'circle.sim/start'}]},world);
const content = {title:'Майстерня & <коло>',blocks:[
  {kind:'text',text:'<b>Не HTML</b>'},
  {kind:'photo',image:{city:'kyiv',alt:'Ранковий "Київ"'}},
  {kind:'gallery',images:[{city:'berlin',alt:'Берлін'},{city:'warsaw',alt:'Варшава'}]},
  {kind:'portfolio',title:'Ескізи',description:'Олівцем'},
  {kind:'product',title:'Чашка',amount_minor:98765},
  {kind:'schedule',title:'Заняття',start_minute:1441,duration_minutes:45},
  {kind:'document',title:'План',text:'Матеріали й <програма>'},
  {kind:'contacts',resident_id:2027},
]};
const e = {world_id:world,revision:22,minute:123,data:{
  world_id:world,site_id:8,page_id:14,owner_id:2027,author:1108,route:'/start',
  version:2,title:content.title,state:'published',visibility:'public',at_minute:123,
  source_seq:19,published_seq:21,content,
}};
const open = link => ({state:'open',link});
const follow = actual => checkResolution({op:'follow',link:pin},open(actual),data);
const read = r => edition(r, ref, data.minute);

test('page destination is pinned by world/site/id/version, never by a matching post id', ()=>{
  assert.deepEqual(checkResolution(query,open(pin),data),{ref:pin});
  assert.deepEqual(checkResolution(query,open(pin),{...data,posts:new Map()}),{ref:pin});
  assert.deepEqual(follow(pin),{ref:pin});
  assert.equal(editionPath(ref),'/api/builder?world_id=w-page&site_id=8&page_id=14&version=2');
  for (const d of [{...ref,site_id:null},{...ref,site_id:0},{...ref,id:'14'},{...ref,version:0},
                   {...ref,kind:'site'}, {...ref,site_id:9}, {...ref,version:3},source(world,14)]) {
    assert.ok(follow({...pin,destination:d}).error);
  }
  assert.equal(editionPath({...ref,world_id:'../any?key=1'}),null);
  assert.equal(editionPath({...ref,site_id:undefined}),null);
  assert.equal(address('https://circle.sim/start'),null);
});

test('only a real public source post can carry a page pin; tabs store only the complete reference', ()=>{
  const linkFromPost = {...pin,source:source(world,14)};
  assert.ok(checkResolution({...query,source:linkFromPost.source},open(linkFromPost),data).ref);
  assert.ok(checkResolution(query,open(linkFromPost),data).error);
  assert.equal(link({...pin,source:ref},world),false);
  const s=fresh();
  navigate(s,linkFromPost); change(s,'star'); change(s,'close',0);
  const raw=JSON.stringify(s);
  const reloaded=restore(raw,world);
  change(reloaded,'reopen');
  assert.deepEqual(page(reloaded).ref,linkFromPost);
  assert.deepEqual(reloaded.saved,[linkFromPost]);
  assert.throws(()=>restore(raw,'w-other'));
  assert.ok(!raw.includes(content.title));
  for (const bad of ['archived','expired','unavailable','unsupported']) {
    assert.ok(checkResolution({op:'follow',link:pin},{state:bad,link:pin},data).error);
  }
});

test('exact edition rejects stale, unavailable, private, mismatched or malformed scopes', ()=>{
  assert.equal(read(e).id,14);
  for (const bad of [null,undefined,{...e,data:null},{...e,world_id:'w-other'},{...e,minute:122},{...e,revision:20}])
    assert.equal(read(bad),null);
  for (const bad of [{page_id:1},{site_id:8.5},{site_id:9},{world_id:'w-other'},{version:null},
    {version:1},{title:'different'},{state:'draft'},{visibility:'private'},{at_minute:124},
    {source_seq:22},{published_seq:23}])
    assert.equal(read({...e,data:{...e.data,...bad}}),null);
});

test('only eight typed blocks, allowlisted game assets and conservative data bounds', ()=>{
  const withBlocks = blocks=>read({...e,data:{...e.data, content:{...content,blocks}}});
  assert.equal(read(e).blocks.length,8);
  assert.ok(withBlocks([{kind:'text',text:'🌻'.repeat(2000)}]));
  const limit = (Date.UTC(9999,11,31) - Date.UTC(2019,0,1))/60000;
  assert.ok(withBlocks([{...content.blocks[5],start_minute:limit-45}]));
  for (const bad of [[],Array.from({length:25},()=>content.blocks[0]),
    [{kind:'photo',image:{city:'other',alt:'Фото'}}],[{kind:'photo',image:{city:'kyiv',alt:'Фото',url:'https://example.invalid'}}],
    [{kind:'gallery',images:[content.blocks[1].image]}], [{kind:'link',url:'https://example.invalid'}],
    [{kind:'text',text:'Текст',html:'<span>Текст</span>'}], [{kind:'text',text:'\u202eа'}],
    [{kind:'text',text:'🌻'.repeat(2001)}], [{kind:'text',text:'\u0085 '}],
    [{...content.blocks[4],amount_minor:0}],[{...content.blocks[5],start_minute:limit-44}],
    Array.from({length:3},()=>({kind:'document',title:'Файл',text:'ч'.repeat(8000)}))])
    assert.equal(withBlocks(bad),null);
});

test('reader keeps owner, contacts, document markup and external links out of the rendered page', ()=>{
  const s=fresh(); navigate(s,pin);
  const doc=read(e);
  assert.deepEqual(doc.blocks.at(-1),{kind:'contacts'});
  assert.ok(!JSON.stringify(doc).includes('2027') && !JSON.stringify(doc).includes('1108'));
  const markup=render({s,data,doc,profile:0});
  assert.match(markup,/Майстерня &amp; &lt;коло&gt;/);
  assert.match(markup,/&lt;b&gt;Не HTML&lt;\/b&gt;/);
  assert.match(markup,/\/plates\/city-kyiv\.jpg/);
  assert.match(markup,/alt="Ранковий &quot;Київ&quot;"/);
  assert.match(markup,/987,65/);
  assert.match(markup,/00:01 · 45 мин/);
  assert.match(markup,/Контакты не показываются/);
  assert.doesNotMatch(markup,/<(?:iframe|script|object)|<(?:a|img)[^>]+(?:https?:|\/\/)|Старая запись|Не HTML<\/b>|№2027/);
  const denied=render({s,data,doc:null,profile:0});
  assert.match(denied,/Страница недоступна/);
  assert.doesNotMatch(denied,/Майстерня|circle\.sim|\/plates\//);
});
