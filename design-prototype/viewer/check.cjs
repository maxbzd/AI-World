// Run: node check.cjs /path/to/patched/viewer
// Node 22+ and jsdom 26.1.0. Runs patched viewer ES modules from the real entry point;
// no real server, account, world file, AI calls or changes to persistent data.
const {JSDOM} = require('jsdom');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const assert = require('node:assert/strict');
// /stats & /rankings intentionally fail: assert the actual retry UI rather than inventing totals.
const warn = console.warn;
console.warn = (name,err,...rest) => {
  if (['[stats]','[rankings]'].includes(name) && err?.status===404) return;
  warn(name,err,...rest);
};

const dir = path.resolve(process.argv[2] || 'viewer');
const read = file => fs.readFileSync(path.join(dir, file), 'utf8');
const dom = new JSDOM(read('index.html'), {url:'https://world.test/#/overview'});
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
const cities = ['tbilisi', 'new_york', 'paris', 'kyiv', 'berlin'];
const residents = cities.map((city,i)=>({id:i+1,alive:true,city,name:'Житель '+(i+1),age:30,body:{mood:64},relations:[],diary:[],net_worth_uah:100*(i+1),cash_uah:100*(i+1),profession:'student',has_promises:i===1,has_projects:i===2}));
const world = {date:'2019-01-01', residents, businesses:[], districts:[]};
const fixture = {'/api/world':world,'/api/news':{date:world.date,items:[]},'/api/events':{last_seq:0,events:[]},'/api/photos':{photos:[]},'/api/exchange':{date:world.date,companies:[]},'/data/cities.json':JSON.parse(read('data/cities.json'))};
const calls=[];

global.fetch=async (input,options={})=>{
  const p = new URL(input,location.origin).pathname;
  calls.push([options.method||'GET',p]);
  if (p==='/api/usage') return Response.json({models:[],decision_limit:0});
  if (p in fixture) return Response.json(fixture[p]);
  return Response.json({error:'not part of test fixture'},{status:404});
};
localStorage.setItem('aiw.worldCity','"kyiv"');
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
  await wait(()=>$('#page-host .page-h h1') && w.__aiw.R.world.value);
  const nav=list('#nav a').map(a=>a.dataset.nav).filter(n=>n!=='gamemenu');
  assert.deepEqual(nav.slice().sort(),w.__aiw.PAGES.slice().sort());
  assert.equal(nav.length,12);
  assert.equal($('#nav [data-nav=gamemenu]').getAttribute('href'),'/menu/');
  const tabs=list('#play-tabs a').map(a=>a.dataset.page);
  assert.deepEqual(tabs,['overview','news','people','social','chats','business','rankings','stats']);
  assert.equal($('#play-tabs [aria-current=page]').dataset.page,'overview');
  const activate=async id=>{
    if (tabs.includes(id)) click('#play-tabs [data-page='+id+']');
    else { click('#play-open'); click('#nav [data-nav='+id+']'); }
    await wait(()=>w.__aiw.route.page===id && document.body.dataset.section===id &&
      (id==='world' ? $('#world-host.on #wd-cities button') : id==='planet' ? $('#pl-list [data-id]') : $('#page-host .page-h h1')));
    assert.equal($('#play-menu').open,false);
    assert.equal($('#nav [aria-current=page]').dataset.nav,id);
    assert.equal($('#play-tabs [aria-current=page]')?.dataset.page,tabs.includes(id)?id:undefined);
    assert.ok(!document.body.textContent.includes('Не удалось открыть страницу.'));
  };
  click('#play-open');
  assert.equal($('#play-menu').open,true);
  key(document.activeElement,'ArrowDown');
  assert.equal(document.activeElement.dataset.nav,'planet');
  key(document.activeElement,'Escape');
  assert.equal($('#play-open').getAttribute('aria-expanded'),'false');
  click('#play-open'); click('#sb-toggle');
  await wait(()=>$('#sb-toggle').getAttribute('aria-label')==='Развернуть панель');
  click('#sb-toggle'); click('#play-close');
  key($('#play-tabs a'),'ArrowRight');
  assert.equal(document.activeElement.dataset.page,'news');
  console.log('PASS: menu and focus; 8 tabs + 4 additional routes + return to /menu/');
  for (const id of ['news','social','chats','business','exchange','rankings','stats','settings','planet','world','overview','people']) {
    await activate(id);
    if (id==='rankings' || id==='stats') await wait(()=>$('#page-host [data-retry]'));
    if (id==='settings'){
      assert.deepEqual(list('[data-panel]:not([hidden])').map(p=>p.dataset.panel),['look','look']);
      click('#st-engine');
      await wait(()=>$('#limit'));
      assert.ok($('#page-host').textContent.includes('5 / 0 / —'), 'missing posts must not display 0');
      click('#st-help');
      assert.ok($('#page-host a[href="classic.html"]').closest('[data-panel]').hidden===false);
      click('#st-look');
      click('#st-motion');
      assert.equal(document.body.classList.contains('no-motion'),true);
      click('#st-density [data-v=compact]');
      assert.equal(document.body.classList.contains('density-compact'),true);
    }
  }
  console.log('PASS: all 12 routes; stats/rankings error recovery affordance; settings');
  await wait(()=>list('#pp-body tr.clickable').length===5);
  click('[data-status=has_promises]');
  assert.equal(list('#pp-body tr.clickable').length,1);
  assert.equal($('#pp-status').value,'has_promises');
  click('[data-status=watch]');
  assert.match($('#pp-body .empty').textContent,/Пока нет подписок/);
  click('#pp-reset');
  await wait(()=>list('#pp-body tr.clickable').length===5 && $('#pp-tbl th[data-k=name]')?.tabIndex===0);
  const th=$('#pp-tbl th[data-k=name]');
  assert.equal(th.tabIndex,0);
  key(th,'Enter');
  assert.equal($('#pp-tbl th[data-k=name]').getAttribute('aria-sort'),'ascending');
  assert.equal(document.activeElement.dataset.k,'name');
  select('#pp-city','paris');
  await wait(()=>list('#pp-body tr.clickable').length===1);
  $('#pp-q').value='человек без совпадений';
  $('#pp-q').dispatchEvent(new Event('input'));
  await wait(()=>$('#pp-body .empty'));
  assert.equal($('#play-reset').hidden,false);
  click('#play-reset');
  await wait(()=>list('#pp-body tr.clickable').length===5);
  assert.equal($('#play-reset').hidden,true);
  assert.equal($('#pp-city').value,'');
  click('#pp-view [data-v=cards]');
  assert.equal(list('[data-card]').length,5);
  click('#pp-view [data-v=table]');
  await wait(()=>$('#pp-tbl tr.clickable')?.tabIndex===0);
  const row=$('#pp-tbl tr.clickable');
  row.focus();
  key(row,'Enter');
  await wait(()=>$('.drawer.open .errbox'));
  assert.ok(location.hash.includes('?r='));
  key(document.activeElement,'Escape');
  await wait(()=>!$('.drawer.open'));
  assert.equal(document.activeElement,row);
  console.log('PASS: virtual table, keyboard sort, filters, no matches, reset, cards, dossier 404 and return');
  $('#tb-search').focus();
  key(document,'k',{ctrlKey:true});
  await wait(()=>$('#pal-list'));
  const titles=list('#nav [data-nav]:not([data-nav=gamemenu]) .nl').map(el=>el.textContent);
  assert.equal(titles.length,12);
  assert.deepEqual(list('#pal-list .pal-t b').slice(0,12).map(el=>el.textContent),titles);
  for (const link of list('#play-tabs a')) {
    assert.equal(link.querySelector('span').textContent,$('#nav [data-nav='+link.dataset.page+'] .nl').textContent);
  }
  const query = term => {
    const q=$('#pal-q');
    q.value=term; q.dispatchEvent(new Event('input',{bubbles:true}));
    return $('#pal-list .pal-t b')?.textContent;
  };
  for (const [term,expected] of [['планета','Планета'],['глобус','Планета'],['обзор','Сцена'],['люди','Жители'],['компании','Бизнес'],['3д','Город 3D']]) {
    assert.equal(query(term),expected);
    assert.equal($('#pal-q').getAttribute('aria-activedescendant'),$('.pal-it.on').id);
  }
  query('яяяяястраннаястрока');
  assert.equal($('#pal-q').hasAttribute('aria-activedescendant'),false);
  key(document.activeElement,'Escape');
  assert.equal($('#pal-list'),null);
  assert.equal(document.activeElement,$('#tb-search'));
  key(document,'л',{ctrlKey:true,code:'KeyK'});
  await wait(()=>$('#pal-list'));
  query('планета');
  key($('#pal-q'),'Enter');
  await wait(()=>w.__aiw.route.page==='planet' && $('#pl-list .pl-row'));
  console.log('PASS: palette names, aliases, Cyrillic keyboard shortcut, empty result, Esc and Enter to planet');
  click('#god');
  assert.equal(list('.god [data-op]').length,17);
  click('.god [data-gact=close]');
  assert.equal($('.god'),null);
  assert.equal(list('#timebox [data-run]').length,3);
  assert.ok(calls.every(([method])=>method==='GET'));
  assert.deepEqual(errors,[]);
  console.log('PASS: Ctrl+K, Esc, God menu (17 groups), cancel, no state-changing requests');
}
run().then(()=>process.exit(0),e=>{console.error(e); process.exit(1)});
