import test from 'node:test';
import assert from 'node:assert/strict';
import {address,mentions,link,project,source,input,card,checkResolution,
  fresh,navigate,change,page,restore,same} from '../../../viewer/app/browser/model.js';
import {offer,fromPost,consume} from '../../../viewer/app/browser/entry.js';

const world = 'w-1';
const p = {visibility:'public',id:1,author:2,version:1,created_minute:1,date:'2019-01-01',
  topic:'Кружок',text:'Сайт: circle.sim, встречаемся.'};
const w = {world_id:world,format:1,seed:'42',now_minute:9,
  names:[{visibility:'public',id:2,name:'Українка'}, {visibility:'public',id:3,name:'Українка'}],
  posts:[p,{...p,id:2,topic:'Заметка',text:'Без ссылки.'}]};
const data = project(w,world);
const pin = {world_id:world,address:'circle.sim',destination:source(world,2),
  hops:[{domain_id:1,tenure_seq:1,binding_seq:11}],source:source(world,1)};
const state = link => ({state:'open',link});
const result = (saved,actual) => checkResolution({op:'follow',link:saved},state(actual),data);

test('ASCII .sim: same syntax as #100, preserve path case, no URL fallback', ()=>{
  assert.equal(address('HELLO.Sim/Ab_C/a-'), 'hello.sim/Ab_C/a-');
  assert.equal(address('a.sim/'),'a.sim');
  for (const bad of ['a.sim//','a.sim/./','x.y.sim','a.sim/b/','x.sim:80','a.sim?z',
    '//a.sim','https://a.sim','example.com','a.sim#b','а.sim','a.siｍ','a.sim/%2E','-.sim',
    'x-.sim','-x.sim','x.sim/..','x.sim/'+ 'a'.repeat(49),'x'.repeat(64)+'.sim',
    'a.sim/'+['a'.repeat(45),'b'.repeat(45),'c'.repeat(37)].join('/')])
    assert.equal(address(bad),null,bad);
  assert.deepEqual(mentions('https://a.sim x.b.sim joe@x.sim «Club.SIM/One», club.sim/One'),['club.sim/One']);
});

test('typed names and native paths: exact IDs, Unicode, ambiguity and negatives', ()=>{
  assert.deepEqual(input('заметка',data),{ref:'/post/2'});
  assert.deepEqual(input('УКРАЇНКА',data).matches,['/person/2','/person/3']);
  assert.equal(card('/person/2',data).title,'Українка');
  assert.equal(card('/post/20',data),null);
  for (const raw of ['https://bad.site','mailto:a@b','/post/01','/post/9007199254740993','file:///tmp',
      'javascript:alert(1)','data:text/html,x','Z'.repeat(2000),'//bad.site','/person/-1']) {
    assert.ok(input(raw,data).error);
  }
});
test('public-only projection: reject scope, duplicate id, future, revoked, unknown fields', ()=>{
  assert.throws(()=>project(w,'other'));
  assert.throws(()=>project({...w,posts:[p,p]},world));
  for (const bad of [{visibility:null},{visibility:'private'},{visibility:'group'},{created_minute:10},{version:2}])
    assert.equal(project({...w,posts:[{...p,...bad}]},world).posts.size,0);
  assert.equal(project({...w,names:[{id:2,name:'X'}]},world).posts.size,0);
  assert.ok(!JSON.stringify([...project({...w,posts:[{...p,diary:'secret'}]},world).posts]).includes('secret'));
});
test('source bound, single-use social handoff', ()=>{
  assert.equal(offer(w,{...p,text:'another save'}),false);
  assert.equal(offer(w,{...p,visibility:'private'}),false);
  assert.equal(fromPost(w,p),true);
  assert.deepEqual(consume(),{world,post:1,author:2});
  assert.equal(consume(),undefined);
});
test('typed lookup cannot invent a source; source rechecked in current public text', ()=>{
  assert.ok(checkResolution({op:'lookup',address:pin.address},state(pin),data).error);
  assert.ok(checkResolution({op:'lookup',address:pin.address,source:pin.source},state(pin),data).ref);
  const different = { ...pin,source:source(world,2) };
  assert.ok(result(different,different).error);
  assert.ok(!link({...pin,extra:'payload'},world));
  assert.ok(!link({...pin,hops:[]},world));
  assert.ok(!link({...pin,world_id:'other'},world));
});
test('historical Link never follows a new lease or changed route', ()=>{
  assert.ok(result(pin,pin).ref);
  assert.ok(result(pin,{...pin,source:{version:1,id:1,kind:'post',world_id:world}}).ref);
  for (const change of [{domain_id:2},{tenure_seq:9},{binding_seq:10}]) {
    const next = {...pin,hops:[{...pin.hops[0],...change}]};
    assert.equal(pin.address,next.address);
    assert.ok(result(pin,next).error);
  }
  assert.ok(result(pin,{...pin,destination:source('other',2)}).error);
  assert.ok(result(pin,{...pin,destination:source(world,1)}).error);
  for (const status of ['missing','no_page','expired','archived','cycle','too_deep','unsupported','unavailable'])
    assert.ok(checkResolution({op:'follow',link:pin},{state:status},data).error);
});
test('tabs, back and forward, branch after back, closed tab and scroll survive restart', ()=>{
  const s = fresh();
  navigate(s,'/post/1'); page(s).y=501;
  navigate(s,'/person/2'); change(s,'back');
  assert.equal(page(s).y,501);
  change(s,'forward'); assert.equal(page(s).ref,'/person/2');
  change(s,'back'); navigate(s,pin); change(s,'forward'); assert.ok(same(page(s).ref,pin));
  change(s,'star'); navigate(s,'/post/2',true); navigate(s,'/',true); assert.equal(s.tabs.length,3);
  change(s,'close',0); assert.equal(s.active,1);
  const again = restore(JSON.stringify(s),world);
  change(again,'reopen'); assert.deepEqual(page(again).ref,pin);
  assert.deepEqual(again.saved,[pin]); change(again,'back'); assert.equal(page(again).y,501);
});
test('bounded lists, no silent bookmark eviction, recover last tab', ()=>{
  const s = fresh();
  for (let i=1;i<=130;i++) {
    navigate(s,'/post/'+i);
    assert.equal(Boolean(change(s,'star')),i>48);
  }
  assert.equal(s.history.length,96); assert.equal(s.saved[0],'/post/48');assert.equal(s.tabs[0].steps.length,32);
  for(let i=0;i<11;i++) change(s,'new');
  assert.ok(change(s,'new')); assert.equal(s.tabs.length,12);
  for(let i=11;i>=0;i--) change(s,'close',i);
  assert.equal(page(s).ref,'/');assert.equal(s.closed.length,8);change(s,'reopen');assert.equal(page(s).ref,'/post/130');
});
test('untrusted storage cannot supply a foreign Link, extra payload or malformed cursor', ()=>{
  const s = fresh();
  for(const x of ['{}','{',JSON.stringify({...s,active:1}),JSON.stringify({...s,query:'ignored'}),
    JSON.stringify({...s,history:['https://x']}),JSON.stringify({...s,saved:[{...pin,world_id:'other'}]})])
    assert.throws(()=>restore(x,world));
});
test('no phantom home after closing everything, restarting, and reopening in reverse order', ()=>{
  const s=fresh();
  navigate(s,'/post/1');navigate(s,'/person/2',true);navigate(s,'/post/2',true);
  for (let i=2;i>=0;i--) change(s,'close',i);
  const next=restore(JSON.stringify(s),world);
  for (let i=0;i<3;i++) change(next,'reopen');
  assert.deepEqual(next.tabs.map(tab=>tab.steps[tab.at].ref),['/post/1','/person/2','/post/2']);
});
