"""Linux smoke for Desktop R2.1, isolated native game, simulated citizens, no keys."""
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from urllib.parse import urlparse
from urllib.request import Request,urlopen
import json,hashlib,tempfile,time,re,subprocess,argparse
ap=argparse.ArgumentParser()
ap.add_argument('stage',type=Path)
ap.add_argument('evidence',type=Path)
ap.add_argument('--browser',default=None)
ap.add_argument('--manifest',type=Path,default=Path(__file__).with_name('SHA256SUMS.txt'))
args=ap.parse_args()
stage=args.stage.resolve()
out=args.evidence.resolve();out.mkdir(exist_ok=False,parents=True)
def digest(file):
 with file.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
M={}
assert digest(args.manifest)=='41c33878544764c2cfaea58a34159656bdb28d83aebdf3137ee345363227f404'
for row in args.manifest.read_text().splitlines():
 h,k=row.split()
 disk='menu/'+k[7:] if k.startswith('app/ui/') else k
 assert digest(stage/disk)==h,k
 M['/'+disk.removeprefix('viewer/')]=h
assert len(M)==50
expect.set_options(timeout=15000)
OBSERVE="""()=>{
 if(!location.pathname.endsWith('/kyiv.html'))return;
 const obs=new MutationObserver(()=>{
  const q=s=>document.querySelector(s);
  if(!q('#classic') || !q('#status') || !q('#cityName') || !q('#city')) return;
  const first={title:document.title, name:q('#cityName').textContent, status:q('#status').textContent, link:q('#classic').getAttribute('href'),canvas:q('#city').getAttribute('aria-label')};
  if(!first.status)return;
  Object.defineProperty(window,'__firstCityFrame',{value:first});
  obs.disconnect();
 });
 obs.observe(document,{childList:true,subtree:true});
}"""
def run(browser):
 with tempfile.TemporaryDirectory(prefix='aiw-route-') as d:
  data=Path(d);home=data/'home';home.mkdir()
  (data/'settings.json').write_text(json.dumps(dict(mode='mock',keys={},paid_ok=False,check_updates=False,idle_minutes=5)))
  env={'AIWORLD_HOME':str(stage),'AIWORLD_NO_BROWSER':'1','HOME':str(home),'XDG_DATA_HOME':str(home),'LANG':'C.UTF-8','PATH':'/usr/bin:/bin'}
  proc=subprocess.Popen([str(stage/'AIWorld'),'--data',str(data),'--port','0','--no-browser'],cwd=stage,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  base=None;ctx=None
  def call(path,body=None,raw=False):
   req=Request(base+path,data=(json.dumps(body).encode() if body is not None else None),headers={'X-AIWorld':'1','Content-Type':'application/json'})
   with urlopen(req,timeout=30) as s:
    assert urlparse(s.url).netloc==urlparse(base).netloc
    return s.read() if raw else json.load(s)
  try:
   for i in range(180):
    assert proc.poll() is None
    for f in (data/'logs').glob('*.log'):
     if m:=re.search(r'\bon port (\d+)',f.read_text(errors='replace')):base='http://127.0.0.1:'+m[1];break
    if base:break
    time.sleep(.1)
   assert base and call('/app/api/ping')['pid']==proc.pid
   s=call('/app/api/state');assert Path(s['data_dir'])==data and s['mode']=='mock' and not any(s[k] for k in ('n_minds','n_worlds','check_updates'))
   assert call('/app/api/worlds',dict(name='Порт',residents=40,seed=2052,open=True))['opened']
   w=call('/api/world');assert len(w['residents'])==40
   for path,h in M.items():assert hashlib.sha256(call(path,raw=True)).hexdigest()==h
   print('PASS',len(M),'actual file responses over the native HTTP server',flush=True)
   ctx=browser.new_context(viewport={'width':1366,'height':768},locale='ru-RU',service_workers='block')
   errors=[];posts=[]
   def guard(route):
    q=route.request;a=urlparse(q.url)
    if a.scheme in ('http','https') and a.netloc!=urlparse(base).netloc or q.method not in ('GET','HEAD') and a.path not in ('/app/api/heartbeat','/api/run'):
     errors.append((q.method,a.path));return route.abort()
    if a.path=='/api/run':
     if q.method!='POST' or q.post_data_json!={'days':1} or posts:errors.append('Unexpected step');return route.abort()
     posts.append('day')
    return route.continue_()
   ctx.route('**/*',guard);ctx.add_init_script('('+OBSERVE+')()')
   p=ctx.new_page();p.set_default_timeout(16000);L=p.locator
   p.on('pageerror',lambda e:errors.append(str(e)[:200]))
   p.on('response',lambda r:errors.append((urlparse(r.url).path,r.status)) if r.status>=400 else None)
   def shot(name,ms=265):
    p.mouse.move(4,2);p.wait_for_timeout(ms)
    p.screenshot(path=out/(name+'.jpg'),quality=92,timeout=40000)
   def planet():
    L('#play-tabs [data-page=overview]').press('Enter')
    L('.scene-outs a[href="#/planet"]').press('Enter')
    expect(L('#pl-list [data-id=berlin] .pl-model')).to_be_visible()
   p.goto(base+'/#/overview')
   expect(L('#overview-population .avp-node').first).to_be_visible()
   planet()
   L('#pl-list [data-id=berlin]').press('Enter')
   expect(L('#pl-card [data-go=world]')).to_be_focused()
   shot('01-planet',800)
   with p.expect_response(lambda r:r.url==base+'/api/run' and r.request.method=='POST',timeout=60000) as step:
    L('button[data-run=day]').click()
   assert step.value.ok
   expect(L('#tb-date')).to_have_text('2 января 2019')
   expect(L('#pl-card .pc-h b')).to_have_text('Берлин')
   expect(L('#toasts .toast.success')).to_be_visible()
   assert L('#play-tabs a').evaluate_all("""xs=>xs.length===8&&xs.every(e=>{const r=e.getBoundingClientRect();return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})""")
   shot('02-planet-day',300)
   baseline=call('/api/world');assert baseline['date']=='2019-01-02'
   seq=call('/api/events?after=0&limit=500')['last_seq']
   L('#play-tabs [data-page=people]').click()
   expect(L('#pp-tbl')).to_be_visible();expect(L('.toast.success')).to_be_visible()
   L('.toast .t-x').click();expect(L('.toast')).to_have_count(0)
   print('PASS planet, selected Berlin retained after one day, eight hit targets, clicked through to residents',flush=True)
   for val,label in [('female','жива'),('male','жив')]:
    person=next(r for r in baseline['residents'] if r.get('alive',True) and str(r['sex']).lower() in [val,val[0]])
    L('#pp-q').fill(person['name'])
    row=L('#pp-tbl tr.clickable')
    expect(row).to_have_count(1)
    expect(row.locator('td:last-child .chip')).to_have_text(label)
    row.press('Enter')
    expect(L('.drawer.open .rh h2')).to_have_text(person['name'])
    expect(L('.drawer.open .rh-main .chip').first).to_have_text(label)
    shot('03-'+val,375)
    p.keyboard.press('Escape');expect(L('.drawer.open')).to_have_count(0)
   print('PASS male/female life terms agree in real table and dossier',flush=True)
   planet()
   L('#pl-list [data-id=tokyo]').press('Enter')
   expect(L('#pl-card .pc-h b')).to_have_text('Токио')
   expect(L('#pl-card button[disabled]')).to_have_text('Нет 3D-модели')
   expect(L('#pl-card [data-go=people]')).to_be_focused()
   L('#pl-card [data-go=people]').press('Enter')
   expect(L('#pp-city')).to_have_value('tokyo');expect(L('#pp-q')).to_have_value('')
   expect(L('#pp-tbl tr.clickable').first).to_be_visible()
   assert all(x=='Токио' for x in L('#pp-tbl tr.clickable td:nth-child(3) span').all_inner_texts())
   print('PASS Tokyo: no fake model, city filter replaces stale name search',flush=True)
   planet()
   L('#pl-list [data-id=berlin]').press('Enter')
   expect(L('#pl-card [data-go=world]')).to_be_focused()
   L('#pl-card [data-go=world]').press('Enter')
   expect(L('#wd-cities [aria-pressed=true]')).to_have_attribute('data-id','berlin')
   expect(L('#wd-frame')).to_have_attribute('src','kyiv.html?city=berlin')
   frame=L('#wd-frame').element_handle().content_frame()
   frame.wait_for_function('()=>!!window.__firstCityFrame',timeout=20000)
   first=frame.evaluate('window.__firstCityFrame')
   assert first==dict(title='AI World · 3D',name='Город',status='Загрузка карты…',link=None,canvas='Город в 3D'),first
   print('PASS neutral loading before metadata, no link to default city',flush=True)
   frame.wait_for_function('()=>window.__aiw?.city==="berlin" && window.__aiw.ready && window.__aiw.draws>0 && window.__aiw.triangles>0',timeout=75000)
   info=frame.evaluate("""()=>({city:__aiw.city, title:document.title,name:document.querySelector('#cityName').textContent,errors:__aiw.errors,triangles:__aiw.triangles,draws:__aiw.draws,link:document.querySelector('#classic').getAttribute('href')})""")
   assert info['name']=='Берлин' and 'Берлин' in info['title'] and not info['errors'] and info['link']=='./real.html?city=berlin&embed=1',info
   print('PASS Berlin renderer',info,flush=True)
   shot('04-berlin-3d',410)
   L('#wd-planet').press('Enter')
   expect(L('#pl-card .pc-h b')).to_have_text('Берлин')
   expect(L('#pl-card [data-go=world]')).to_be_focused()
   expect(L('#pl-list [aria-pressed=true]')).to_have_attribute('data-id','berlin')
   assert call('/api/world')==baseline and call('/api/events?after=0&limit=500')['last_seq']==seq
   assert posts==['day'] and not errors,errors
   assert not (data/'logs/llm.jsonl').exists() or not (data/'logs/llm.jsonl').stat().st_size
   (out/'result.json').write_text(json.dumps(dict(engine_sha256=digest(stage/'AIWorld'),manifest_sha256=digest(args.manifest),verified=len(M),browser=browser.version,step=posts,initial=first,rendered=info,errors=errors),ensure_ascii=False,indent=2)+'\n')
   print('PASS same selected city and keyboard focus, no further writes, no network or JS errors',flush=True)
  finally:
   if ctx:ctx.close()
   if base and proc.poll() is None:
    try:call('/app/api/quit',{})
    except Exception:pass
   try:proc.wait(timeout=14)
   except subprocess.TimeoutExpired:proc.terminate();proc.wait(timeout=8)
   assert proc.returncode==0
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=args.browser,headless=True,args=['--disable-dev-shm-usage','--disable-accelerated-2d-canvas','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
 try:run(browser)
 finally:browser.close()
