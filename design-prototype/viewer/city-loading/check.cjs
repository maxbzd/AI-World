// Node 22+, jsdom 26.1.0. Only the loading/metadata portion of the stock viewer is evaluated.
// Use your patched local viewer checkout, not an arbitrary script from a third party.
const { JSDOM }=require('jsdom');
const { readFileSync }=require('node:fs');
const { join }=require('node:path');
const assert=require('node:assert/strict');
const read=file=>readFileSync(join(process.argv[2]||'viewer',file),'utf8');
const html=read('kyiv.html'), js=read('kyiv/main.js'),directory=JSON.parse(read('data/cities.json'));
const at=js.indexOf('const $ ='), end=js.indexOf('  const block = Number(document.body.dataset.block);');
assert(at>=0 && end>at,'Loading entry changed; review test boundary');
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
const init=new AsyncFunction('window','document','city','isKyiv','profile','T','read','root','makeGround','console',
  js.slice(at,end)+'  return true;\n}\nreturn start().catch(error);');
async function exercise(city,fail) {
  const dom=new JSDOM(html,{url:'https://world.test/kyiv.html'+(city==='kyiv'?'':'?city='+city)});
  const { window }=dom,doc=window.document,$=s=>doc.querySelector(s);
  const neutral=()=>{
    assert.doesNotMatch(doc.title+' '+doc.body.textContent+' '+[...doc.querySelectorAll('[aria-label]')].map(e=>e.ariaLabel).join(' '),/киев|украин/i);
    assert.equal($('#classic').getAttribute('href'),null);
  };
  neutral();
  assert.equal($('#status').textContent,'Загрузка карты…');
  const T={Scene:class{},PerspectiveCamera:class{},WebGLRenderer:class{shadowMap={}},TextureLoader:class{loadAsync(){return {image:{src:'stub'}}}}};
  window.cityDirectory=fail==='unknown'?{cities:[]}:directory;
  const task=init(window,doc,city,city==='kyiv',{hero:[0,0,0]},T,async name=>{
    if (fail==='network') throw new Error('Нет соединения');
    return {date:'2019',origin:[0,0],k:[1,1],half:1};
  },'',()=>({}),{error(){}});
  neutral(); // resources have not settled yet
  if(fail){
    await task;
    neutral();
    assert.match($('#status').textContent,/Не удалось открыть карту/);
    assert.equal(window.__aiw.city,undefined);
  } else {
    assert.equal(await task,true);
    const row=directory.cities.find(c=>c.id===city);
    assert.equal($('#cityName').textContent,row.name);
    assert(doc.title.includes(row.name));
    assert.equal($('#city').getAttribute('aria-label'),row.name+' в 3D');
    assert($('#location div').textContent.includes(row.country.toUpperCase()));
    assert.equal($('#classic').getAttribute('href'),'./real.html?city='+city+'&embed=1');
    if(city==='kyiv') assert.equal($('#whole').lastChild.textContent,'Весь Киев');
    else assert.doesNotMatch(doc.body.textContent,/киев/i);
  }
  dom.window.close();
  console.log('PASS',city,fail||'catalogue');
}
(async()=>{
  for(const city of ['kyiv','lviv','warsaw','berlin','prague','london','newyork','istanbul','tbilisi']) await exercise(city);
  await exercise('newyork','network');
  await exercise('berlin','unknown');
})().catch(e=>{console.error(e);process.exitCode=1;});
