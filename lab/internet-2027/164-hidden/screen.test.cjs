// Fast UI-state tests with a document double. These are not Chromium or R6 evidence.
const {test}=require('node:test'), assert=require('node:assert/strict'), vm=require('node:vm');
const fs=require('node:fs'),path=require('node:path');
const markup=fs.readFileSync(path.join(__dirname,'../../../server/src/hidden.html'),'utf8');
const code=markup.split('<script>')[1].split('</script>')[0];
class El{
 constructor(tag){this.tag=tag;this.children=[];this.textContent='';}
 append(child){this.children.push(child)}
 replaceChildren(){this.children=[];this.textContent=''}
 text(){return [this.textContent,...this.children.map(c=>c.text())].join(' ')}
}
function app(){
 const main=new El('main'),status=new El('p'),queue=[],listeners={},timers=new Map();let id=0;const doc={hidden:false,
 querySelector:s=>s==='main'?main:status,createElement:t=>new El(t),addEventListener:(k,f)=>listeners[k]=f};
 const box=vm.createContext({document:doc,URLSearchParams,location:{hash:'',pathname:'/api/clubs/screen'},
 history:{replaceState(){}},AbortController,setTimeout:(f,ms)=>{timers.set(++id,{f,ms});return id},clearTimeout:i=>timers.delete(i),setInterval:f=>listeners.poll=f,addEventListener:(k,f)=>listeners[k]=f,
 fetch:(url,opt)=>new Promise(resolve=>queue.push({url,opt,reply:(v,ok=true,status=200)=>resolve({ok,status,json:async()=>v})}))});
 vm.runInContext(code,box);return {main,status,queue,doc,listeners,timers,run:x=>vm.runInContext(x,box)}
}
const state=(more={})=>({enabled:true,scope:'scope',link_scope:'save:world',hero:2,step:4,story:false,search:[],joined:[],invites:[],link:null,open:null,...more});
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test('late response cannot resurrect a revoked room',async()=>{
 const a=app(),first=a.run('room=3;load()'),next=a.run('load()');
 a.queue[1].reply(state());await next;
 a.queue[0].reply(state({open:{title:'OLD',lines:[{by:'Голос 2',text:'WITHDRAWN'}]}}));await first;
 assert.match(a.main.text(),/Недоступно/);assert.doesNotMatch(a.main.text(),/WITHDRAWN|OLD/);
});
test('failed refresh clears all previous text and offers retry',async()=>{
 const a=app(),f=a.run('room=3;load()');a.queue[0].reply(state({open:{title:'Клуб',lines:[{by:'Голос 2',text:'ТАКТ'}]}}));await f;
 assert.match(a.main.text(),/ТАКТ/);const next=a.run('load()');assert.doesNotMatch(a.main.text(),/ТАКТ/);
 a.queue[1].reply({},false,409);await next;assert.match(a.status.text(),/изменился/);assert.match(a.main.text(),/Повторить/);
});
test('double click sends one mutation and never claims an unconfirmed outcome',async()=>{
 const a=app(),f=a.run('load()');a.queue[0].reply(state());await f;
 const send=a.run("act({op:'accept',room:3})");await a.run("act({op:'accept',room:3})");
 assert.equal(a.queue.filter(q=>q.opt?.method==='POST').length,1);
 a.queue[1].reply({error:'Пропуск истёк'},false,409);await tick();a.queue[2].reply(state());await send;
 assert.match(a.status.text(),/Пропуск истёк/);
});
test('backgrounding clears content and drops a pending grant',async()=>{
 const a=app(),f=a.run('room=3;load()');a.doc.hidden=true;a.listeners.visibilitychange();
 a.queue[0].reply(state({open:{title:'OLD',lines:[]}}));await f;assert.equal(a.main.children.length,0);
});
test('disabled is a read-only empty state',async()=>{
 const a=app(),f=a.run('load()');a.queue[0].reply({enabled:false});await f;
 assert.equal(a.main.children.length,0);assert.match(a.status.text(),/выключен/);assert.equal(a.queue.length,1);
});
test('a command finishing in a hidden tab cannot fetch a private view',async()=>{
 const a=app(),f=a.run('load()');a.queue[0].reply(state());await f;
 const send=a.run("act({op:'accept',room:3})");a.doc.hidden=true;a.listeners.visibilitychange();
 a.queue[1].reply({accepted:true,applied:true});await tick();
 const readsAfter=a.queue.length;
 if(a.queue[2])a.queue[2].reply(state({joined:[{room:3,title:'PRIVATE'}]}));
 await send;assert.equal(readsAfter,2);assert.equal(a.main.children.length,0);
});

test('one permission poll, bounded wait, clears stale content',async()=>{
 const a=app(),f=a.run('room=3;load()');a.queue[0].reply(state({open:{title:'private',lines:[]}}));await f;
 const one=a.listeners.poll();a.listeners.poll();a.listeners.poll();
 assert.equal(a.queue.length,2);const timer=[...a.timers.values()][0];assert.ok(timer && timer.ms>0 && timer.ms<=5000);
 timer.f();await one;assert.equal(a.queue[1].opt.signal.aborted,true);assert.doesNotMatch(a.main.text(),/private/);assert.match(a.main.text(),/Повторить/);
});
test('closing aborts an in-flight poll; old permission reply is ignored',async()=>{
 const a=app(),f=a.run('room=3;load()');a.queue[0].reply(state({open:{title:'old',lines:[]}}));await f;
 const one=a.listeners.poll();a.listeners.pagehide();a.queue[1].reply(state({open:{title:'reopened',lines:[]}}));await one;
 assert.equal(a.queue.length,2);assert.ok(a.queue[1].opt.signal.aborted);assert.equal(a.main.children.length,0);
});
test('opening a room replaces the catalogue, including on a small viewport',async()=>{
 const a=app(),f=a.run('room=3;load()');
 a.queue[0].reply(state({search:[{title:'Афиша',room:0}],joined:[{room:3,title:'Клуб'}],open:{title:'Клуб',lines:[{by:'Голос',text:'Репетиция'}]}})); await f;
 assert.match(a.main.children[0].text(),/Репетиция/);
 assert.doesNotMatch(a.main.text(),/Поиск публичных площадок/);
 const back=a.run('room=null;load()');a.queue[1].reply(state({search:[{room:0,title:'Афиша'}]}));await back;
 assert.match(a.main.text(),/Поиск публичных площадок/);assert.doesNotMatch(a.main.text(),/Репетиция/);
});
