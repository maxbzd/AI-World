// Run: node check.cjs /path/to/patched/viewer
// Node 22+ and jsdom 26.1.0. Runs patched viewer ES modules from the real entry point;
// no real server, account, world file, AI calls or changes to persistent data.
const {JSDOM} = require('jsdom');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const assert = require('node:assert/strict');
const {spawnSync}=require('node:child_process');
const scenario=process.argv[3];
if (!scenario) {
  for(const name of ['normal','quiet','empty','retry','long']) {
    const child=spawnSync(process.execPath,[__filename,process.argv[2]||'viewer',name],{stdio:'inherit'});
    if(child.status!==0) process.exit(1);
  }
  process.exit(0);
}
const warn = console.warn;
console.warn = (name,err,...rest) => {
  if (scenario==='retry' && err?.status===503) return;
  warn(name,err,...rest);
};

const dir = path.resolve(process.argv[2] || 'viewer');
const read = file => fs.readFileSync(path.join(dir, file), 'utf8');
const dom = new JSDOM(read('index.html'), {url:'https://world.test/#/news'});
const w = dom.window;
for (const k of ['window','document','history','location','localStorage','getComputedStyle','innerWidth','innerHeight','HTMLElement','Event','CustomEvent','KeyboardEvent','MutationObserver','Node','Image']) global[k] = w[k];
for (const k of ['addEventListener','removeEventListener','dispatchEvent']) global[k] = w[k].bind(w);
global.CSS = {escape:v=>String(v)};
global.ResizeObserver = class {observe(){} unobserve(){} disconnect(){}};
global.WebSocket = class {close(){}};
// Non-visual DOM test: run store notifications, but omit the canvas paint loop.
global.requestAnimationFrame = fn => fn.name==='loop' ? null : setTimeout(()=>fn(performance.now()),5);
global.cancelAnimationFrame = clearTimeout;
w.HTMLCanvasElement.prototype.getContext = () => null;
w.HTMLElement.prototype.scrollIntoView = () => {};
w.HTMLDialogElement.prototype.showModal = function(){ this.open=true; };
w.HTMLDialogElement.prototype.close = function(){ this.open=false; this.dispatchEvent(new Event('close')); };
const fixture=require('./fixture.cjs');
if(scenario==='captured') {
  for (const k of ['world','news','events']) fixture['/api/'+k]=JSON.parse(fs.readFileSync(path.join(process.argv[4],k+'.json'),'utf8'));
}
const world=fixture['/api/world'],news=fixture['/api/news'],events=fixture['/api/events'];
if(scenario==='quiet') news.date=world.date='2019-04-19';
if(scenario==='empty'){
  news.items=[]; world.posts=[];events.events=[];events.head_seq=events.last_seq=0;
}
if(scenario==='long'){
  for(let i=0;i<82;i++) news.items.push({...news.items[0],id:'fixture-'+i});
  for(let i=0;i<45;i++) world.posts.push({...world.posts[0],id:100+i});
  const message=events.events.filter(e=>e.payload?.actions?.[0].effects[0][1]?.type==='message').at(-1);
  for(let i=0;i<153;i++) events.events.push({...message,seq:events.events.length+1});
  events.head_seq=events.last_seq=events.events.length;
}
let failNews=scenario==='retry',failEvents=failNews;
const calls=[];
global.fetch=async (input,options={})=>{
  const p = new URL(input,location.origin).pathname;
  calls.push([options.method||'GET',p]);
  if ((failNews&&p==='/api/news')||(failEvents&&p==='/api/events')) return Response.json({error:'test offline'},{status:503});
  if (p in fixture) return Response.json(fixture[p]);
  return Response.json({error:'not part of test fixture'},{status:404});
};
const $ = s=>document.querySelector(s);
const wait = async f=>{ for(let n=0;n<150;n++){if(f())return;await new Promise(r=>setTimeout(r,10));}throw Error(location.hash+' '+document.body.innerText?.slice(0,180)+' timeout: '+f);};
const click = s=>{assert.ok($(s), 'missing: '+s); $(s).click();};
const key = (el,k,extra={})=>el.dispatchEvent(new KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true,...extra}));
const select = (s,v)=>{const el=$(s); el.value=v; el.dispatchEvent(new Event('change',{bubbles:true}));};
const list = s=>[...document.querySelectorAll(s)];
async function run(){
  const errors=[];
  w.addEventListener('error',e=>errors.push(String(e.error)));
  for(const module of document.querySelectorAll('script[type=module][src]')) {
    await import(pathToFileURL(path.join(dir,module.getAttribute('src'))).href);
  }
  const pause=ms=>new Promise(r=>setTimeout(r,ms));
  const type=(selector,text)=>{const el=$(selector);el.focus();el.value=text;el.dispatchEvent(new Event('input',{bubbles:true}));};
  const page=async id=>{
    click('#nav [data-nav='+id+']');
    await wait(()=>location.hash.startsWith('#/'+id) && $('.rd-'+id));
  };
  const linked=async (sel,param)=>{
    const a=$(sel); const id=a.dataset[param];
    a.focus();a.click();
    await wait(()=>$('.drawer.open') && location.hash.includes('?'+param+'='+id));
    key(document.activeElement,'Escape');
    await wait(()=>!$('.drawer.open'));
  };
  await wait(()=>$('.rd-news'));
  if(scenario==='retry') {
    await wait(()=>$('#nw-feed [data-retry=news]'));
    failNews=false;
    click('#nw-feed [data-retry=news]');
    await wait(()=>list('#nw-feed article').length===5);
    failNews=true;
    await w.__aiw.R.news.load();
    await wait(()=>$('#nw-feed .rd-warning'));
    assert.equal(list('#nw-feed article').length,5);
    failNews=false;
    click('#nw-feed [data-retry=news]');
    await wait(()=>!$('#nw-feed .rd-warning'));
    await page('social');
    await wait(()=>$('[data-retry-history]'));
    failEvents=false; click('[data-retry-history]');
    await wait(()=>!$('[data-retry-history]') && list('.sx-post').length===5);
    await page('chats');
    await wait(()=>list('.thread').length===4);
  } else if (scenario==='empty'){
    await wait(()=>$('#nw-feed .empty'));
    assert.match($('#nw-feed').textContent,/пока нет новостей/);
    click('[data-nw-live]');
    await wait(()=>$('#nw-feed .empty'));
    assert.match($('#nw-feed').textContent,/нет записей/);
    await page('social');
    await wait(()=>$('.rd-main .empty')?.textContent.includes('пока нет публикаций'));
    await page('chats');
    await wait(()=>$('.chat-pane .empty')?.textContent.includes('пока нет переписок'));
  } else if (scenario==='quiet' || scenario==='captured'){
    await wait(()=>$('#nw-feed .rd-quiet'));
    assert.ok($('#nw-feed article'));
    console.log('dated archive',news.date,'with',list('#nw-feed article').length,'news');
    await page('social');
    await wait(()=>$('.sx-post'));
    if(scenario==='quiet') await wait(()=>$('.rd-main .rd-quiet'));
    console.log('posts',list('.sx-post').length);
    await page('chats');
    await wait(()=>$('.chat-pane .empty')||$('.chat-head'));
    console.log('dialogs',list('.thread').length);
  } else if(scenario==='long'){
    await wait(()=>$('#nw-more'));
    assert.equal(list('#nw-feed article').length,80);
    click('#nw-more');
    assert.equal(list('#nw-feed article').length,87);
    await page('social');
    await wait(()=>$('#sx-more'));
    click('#sx-more');
    assert.equal(list('.sx-post').length,50);
    await page('chats');
    await wait(()=>$('#ch-older'));
    assert.equal(list('.chat-body .msg').length,150);
    click('#ch-older');
    assert.ok(list('.chat-body .msg').length>150);
  } else {
    await wait(()=>list('#nw-feed article').length===5);
    assert.equal(list('#nw-feed .rd-day').length,3);
    await linked('#nw-feed [data-r]','r');
    await linked('#nw-feed [data-c]','c');
    click('#nw-imp [data-v="3"]');
    assert.equal(list('#nw-feed article').length,1);
    type('#nw-q','выставка');
    await wait(()=>$('#nw-feed .empty'));
    assert.match($('#nw-feed .empty').textContent,/Нет совпадений/);
    click('#nw-feed [data-nw-clear]');
    assert.equal(list('#nw-feed article').length,5);
    click('.kind-btn[data-k=company]');
    assert.equal(list('#nw-feed article').length,2);
    click('#nw-live'); await wait(()=>$('.live-line [data-r]'));
    await linked('.live-line [data-r]','r');
    click('#nw-think');
    assert.equal($('#nw-think').getAttribute('aria-checked'),'false');
    click('#nw-news');
    assert.equal(list('#nw-feed article').length,2);
    click('#nw-clear');
    await page('social');
    await wait(()=>list('.sx-post').length===5);
    await linked('.sx-post [data-r]','r');
    click('#sx-viral');
    assert.equal(list('.sx-post').length,1);
    click('.rd-blogger [data-author="2"]');
    assert.ok(location.hash.includes('a=2'));
    assert.match($('.rd-main').textContent,/Нет совпадений/);
    assert.equal($('#sx-viral').getAttribute('aria-pressed'),'true');
    click('[data-sx-reset]');
    assert.equal(list('.sx-post').length,5);
    click('[data-topic="Студия"]');
    assert.equal(list('.sx-post').length,2);
    click('[data-sx-reset]');
    type('#sx-q','Островская');await wait(()=>list('.sx-post').length===1);
    assert.equal(document.activeElement.id,'sx-q');
    await page('chats');
    await wait(()=>list('.thread').length===4);
    assert.equal(list('.chat-body .msg').length,3);
    assert.equal(list('.chat-day').length,2);
    await linked('.chat-head [data-r]','r');
    type('#ch-q','Несуществующий');
    await wait(()=>$('.chat-pane .empty'));
    assert.match($('.chat-pane').textContent,/Нет совпадений/);
    click('[data-ch-reset]');
    assert.equal(list('.thread').length,4);
    location.hash='#/chats?a=2';
    await wait(()=>list('.thread').length===2);
    click('[data-clear]');
    await wait(()=>list('.thread').length===4);
    type('#ch-q','Лина');
    click('#play-tabs [data-page=news]');
    await wait(()=>$('#nw-feed'));
    await pause(180);
    assert.ok($('#nw-feed'),'delayed input must not replace the next route');
  }
  assert.ok(calls.every(([method])=>method==='GET'));
  assert.deepEqual(errors,[]);
  console.log('PASS',scenario,'(DOM, real modules, no writes)');
}
run().then(()=>process.exit(0),e=>{console.error(e);process.exit(1)});
