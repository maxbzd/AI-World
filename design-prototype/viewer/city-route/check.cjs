// Run: node check.cjs /path/to/patched/viewer
// Node 22+ and jsdom 26.1.0. Runs patched viewer ES modules from the real entry point;
// no real server, account, world file, AI calls or changes to persistent data.
const {JSDOM} = require('jsdom');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const assert = require('node:assert/strict');
const {spawnSync} = require('node:child_process');

const dir = path.resolve(process.argv[2] || 'viewer');
const testCase = process.argv[3];
if (!testCase) {
  for (const name of ['planet', 'newyork', 'unsupported', 'retry', 'camera', 'still', 'pending']) {
    const child = spawnSync(process.execPath, [__filename, dir, name], {stdio:'inherit'});
    if (child.status !== 0) process.exit(1);
  }
  process.exit(0);
}
const hashes = {pending:'#/planet',camera:'#/planet',still:'#/planet',baseline:'#/planet',planet:'#/planet', newyork:'#/world?city=new_york', unsupported:'#/world?city=paris', retry:'#/world?city=tbilisi'};
const read = file => fs.readFileSync(path.join(dir, file), 'utf8');
const dom = new JSDOM(read('index.html'), {url:'https://world.test/'+hashes[testCase]});
const w = dom.window;
for (const k of ['window','document','history','location','localStorage','getComputedStyle','innerWidth','innerHeight','HTMLElement','Event','CustomEvent','KeyboardEvent','MutationObserver','Node','Image']) global[k] = w[k];
for (const k of ['addEventListener','removeEventListener','dispatchEvent']) global[k] = w[k].bind(w);
global.CSS = {escape:v=>String(v)};
global.ResizeObserver = class {observe(){} unobserve(){} disconnect(){}};
global.WebSocket = class {close(){}};
let loop, selectedMarker;
global.requestAnimationFrame = fn => { if (fn.name==='loop') loop=fn; return 1; };
global.cancelAnimationFrame = () => {};
// Capture the selected point drawn by the real projection, not a second implementation of its math.
const pen = {
  setTransform(){},clearRect(){},createRadialGradient(){return {addColorStop(){}};},fillRect(){},
  beginPath(){},fill(){},setLineDash(){},moveTo(){},lineTo(){},fillText(){},
  arc(x,y){this.point=[x,y];},
  stroke(){ if(this.strokeStyle==='#fff' && this.lineWidth===2) selectedMarker=this.point; }
};
w.HTMLCanvasElement.prototype.getContext = () => pen;
Object.defineProperty(w.HTMLElement.prototype,'clientWidth',{get:()=>1440});
Object.defineProperty(w.HTMLElement.prototype,'clientHeight',{get:()=>800});
w.matchMedia=()=>({matches:testCase==='still'});
w.HTMLElement.prototype.scrollIntoView = () => {};
w.HTMLDialogElement.prototype.showModal = function(){ this.open=true; };
w.HTMLDialogElement.prototype.close = function(){ this.open=false; this.dispatchEvent(new Event('close')); };
const cities = ['tbilisi', 'new_york', 'paris', 'kyiv', 'berlin'];
const residents = cities.map((city,i)=>({id:i+1,alive:true,city,name:'Житель '+(i+1),age:30,body:{mood:64},relations:[],diary:[]}));
const world = {date:'2019-01-01', residents, businesses:[], districts:[]};
const fixture = {'/api/world':world,'/api/news':{date:world.date,items:[]},'/api/events':{last_seq:0,events:[]},'/api/photos':{photos:[]},'/api/exchange':{date:world.date,companies:[]},'/data/cities.json':JSON.parse(read('data/cities.json'))};
const calls=[];
let catalogueAttempts=0;
let allowCatalogue;
const gate=new Promise(resolve=>{allowCatalogue=resolve;});
global.fetch=async (input,options={})=>{
  const p = new URL(input,location.origin).pathname;
  calls.push([options.method||'GET',p]);
  if (p==='/data/cities.json' && testCase==='pending') await gate;
  if (p==='/data/cities.json' && ++catalogueAttempts===1 && testCase==='retry') return Response.json(null,{status:503});
  if (p in fixture) return Response.json(fixture[p]);
  return Response.json({error:'not part of test fixture'},{status:404});
};
localStorage.setItem('aiw.worldCity','"kyiv"');
const $ = s=>document.querySelector(s);
const wait = async f=>{ for(let n=0;n<150;n++){if(f())return;await new Promise(r=>setTimeout(r,10));}throw Error(location.hash+' '+document.body.innerText?.slice(0,180)+' timeout: '+f);};
const click = s=>{assert.ok($(s), 'missing: '+s); $(s).click();};
const checkCity = async id=>{
  const expected='kyiv.html?city='+id;
  await wait(()=>$('#wd-frame')?.getAttribute('src')===expected);
  assert.equal($('#wd-frame').hidden,false);
  assert.equal($('#wd-open').getAttribute('href'),expected);
  assert.equal($('#wd-cities [aria-pressed=true]').dataset.id,id);
  assert.equal($('#wd-frame').cityWorld.snapshot.residents.length,5);
};
async function run(){
  for(const module of document.querySelectorAll('script[type=module][src]')) {
    await import(pathToFileURL(path.join(dir,module.getAttribute('src'))).href);
  }
  assert.ok(w.__aiw?.PAGES.includes('world'));
  if (['baseline','camera','still'].includes(testCase)) {
    await wait(()=>$('#pl-list [data-id=tbilisi]') && loop);
    const frames=testCase==='still'?1:120;
    for(const city of ['tbilisi','berlin','new_york']){
      click('#pl-list [data-id='+city+']');
      assert.equal($('#pl-list .on').dataset.id,city);
      for(let i=0;i<frames;i++){selectedMarker=null; loop(i*1000/60);}
      console.log(testCase,city,selectedMarker?.map(n=>+n.toFixed(2))||'not visible');
      if (testCase!=='baseline') {
        assert.ok(selectedMarker,'selected point must be on visible hemisphere');
        const [x,y]=selectedMarker;
        assert.ok(Math.hypot(x-555,y-400)<0.5,'point must align with globe centre (555, 400)');
      }
    }
    return;
  }
  if(testCase==='pending'){
    await wait(()=>$('#pl-list [data-id=tbilisi]'));
    click('#pl-list [data-id=tbilisi]');
    await wait(()=>document.activeElement===$('#pl-list [data-id=tbilisi]'));
    const another=$('#pl-list [data-id=paris]');
    another.focus();
    allowCatalogue();
    await wait(()=>$('#pl-card [data-go=world]'));
    assert.equal(document.activeElement,another,'late response cannot steal focus from another city');
  } else if(testCase==='planet'){
    await wait(()=>$('#pl-list [data-id=tbilisi]'));
    click('#pl-list [data-id=tbilisi]');
    await wait(()=>$('#pl-card [data-go=world]'));
    assert.equal(location.hash,'#/planet?city=tbilisi');
    await wait(()=>document.activeElement===$('#pl-card [data-go=world]'));
    const historyLength=history.length;
    click('#pl-card [data-go=world]');
    await checkCity('tbilisi');
    assert.equal(history.length,historyLength+1);
    assert.equal(location.hash,'#/world?city=tbilisi');
    const frame=$('#wd-frame');
    history.back();
    await wait(()=>$('#pl-list [data-id=tbilisi].on'));
    assert.equal(location.hash,'#/planet?city=tbilisi');
    await wait(()=>document.activeElement===$('#pl-card [data-go=world]'));
    assert.equal($('#pl-card').hidden,false);
    click('#pl-card [data-go=world]');
    await wait(()=>location.hash==='#/world?city=tbilisi' && $('#world-host').classList.contains('on'));
    assert.equal($('#wd-frame'),frame,'retain frame on same city');
    await checkCity('tbilisi');
    click('#wd-planet');
    await wait(()=>$('#pl-list [data-id=tbilisi].on'));
    click('#pl-list [data-id=paris]');
    await wait(()=>$('#pl-card button[disabled]'));
    assert.ok(!$('#pl-card [data-go=world]'));
    assert.match($('#pl-card').textContent,/Нет 3D-модели/);
    assert.equal(document.activeElement,$('#pl-card [data-go=people]'));
    click('#pl-list [data-id=new_york]');
    click('#pl-card [data-go=world]');
    await checkCity('newyork');
    assert.equal(location.hash,'#/world?city=new_york');
    click('#wd-cities [data-id=berlin]');
    await checkCity('berlin');
    history.back();
    await wait(()=>$('#pl-list [data-id=new_york].on'));
    assert.equal(location.hash,'#/planet?city=new_york');
    click('#pl-list [data-id=paris]'); click('#pl-card [data-go=people]');
    await wait(()=>$('#pp-city')?.value==='paris');
    assert.equal(document.querySelectorAll('tr.clickable[data-i]').length,1);
    history.back();
    await wait(()=>$('#pl-list [data-id=paris].on') && $('#pl-card button[disabled]')?.textContent.includes('Нет 3D-модели'));
    assert.equal(document.activeElement,$('#pl-card [data-go=people]'),'retain focus after catalogue refresh');
  } else if (testCase==='newyork'){
    await checkCity('newyork');
    assert.equal($('#wd-planet').getAttribute('href'),'#/planet?city=new_york');
    assert.equal($('#wd-cities').childElementCount,9);
    location.hash='#/world?city=berlin';
    await checkCity('berlin');
    location.hash='#/world?city=paris';
    await wait(()=>!$('#wd-status').hidden);
    assert.equal($('#wd-frame').hidden,true);
    assert.equal($('#wd-open').hasAttribute('href'),false);
    assert.equal($('#wd-cities [aria-pressed=true]'),null);
  } else if(testCase==='unsupported'){
    await wait(()=>$('#wd-status')?.textContent.includes('нет 3D-модели'));
    assert.equal($('#wd-frame'),null);
    assert.equal($('#wd-open').hidden,true);
    assert.equal($('#wd-cities [aria-pressed=true]'),null);
    assert.equal(localStorage.getItem('aiw.worldCity'),'"kyiv"');
    click('#wd-cities [data-id=london]');
    await checkCity('london');
  } else {
    await wait(()=>$('#wd-retry'));
    assert.equal($('#wd-frame'),null);
    click('#wd-retry');
    await checkCity('tbilisi');
  }
  assert.ok(calls.every(([method])=>method==='GET'));
  console.log('PASS',testCase,'(DOM + real router, no WebGL)');
}
run().then(()=>process.exit(0),e=>{console.error(e); process.exit(1)});
