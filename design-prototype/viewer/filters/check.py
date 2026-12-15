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
ap.add_argument('--before',action='store_true')
args=ap.parse_args()
stage=args.stage.resolve()
out=args.evidence.resolve();out.mkdir(exist_ok=False,parents=True)
def digest(file):
 with file.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
M={}
if args.before:assert digest(args.manifest)=='41c33878544764c2cfaea58a34159656bdb28d83aebdf3137ee345363227f404' 
else:assert digest(args.manifest)=="8201f3da16bcd186a37bdc9e87c7afd6e4da73d2b77d0884e7eeaec7f6ec7476"
for row in args.manifest.read_text().splitlines():
 h,k=row.split()
 disk='menu/'+k[7:] if k.startswith('app/ui/') else k
 assert digest(stage/disk)==h,k
 M['/'+disk.removeprefix('viewer/')]=h
assert len(M)==50
expect.set_options(timeout=15000)
def run(browser):
 with tempfile.TemporaryDirectory(prefix='aiw-tune-') as d:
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
   assert call('/app/api/worlds',dict(name='Порт',residents=125,seed=2052,open=True))['opened']
   w=call('/api/world');assert len(w['residents'])==125
   for path,h in M.items():assert hashlib.sha256(call(path,raw=True)).hexdigest()==h
   print('PASS',len(M),'actual file responses over the native HTTP server',flush=True)

   def context(width,height,mode):
    ctx=browser.new_context(viewport={'width':width,'height':height},locale='ru-RU',service_workers='block',reduced_motion=mode)
    faults=[];writes=[]
    def guard(route):
     q=route.request;u=urlparse(q.url)
     if u.scheme in ('http','https') and u.netloc!=urlparse(base).netloc or q.method not in ('GET','HEAD') and u.path not in ('/app/api/heartbeat',):
      faults.append((q.method,u.path));return route.abort()
     if q.method=='POST' and u.path=='/api/usage':
      if q.post_data_json not in [{'limit':12},{'limit':0}]:
       faults.append('Unexpected write');return route.abort()
      writes.append(q.post_data_json)
     route.continue_()
    ctx.route('**/*',guard)
    p=ctx.new_page();p.set_default_timeout(7000);L=p.locator
    p.on('pageerror',lambda e:faults.append(str(e)[:200]))
    def shot(name,ms=280):
     p.mouse.move(4,2);p.wait_for_timeout(ms)
     p.screenshot(path=out/(str(width)+'-'+name+'.jpg'),quality=92)
    def goto(id,element):
     if id=='exchange':L('.ec [data-go=exchange]').first.click()
     elif id=='settings':
      L('#play-open').click();L('#nav [data-nav='+id+']').click()
     else:
      L('#play-tabs [data-page='+id+']').click()
     L(element).first.wait_for(state='visible')
    p.goto(base+'/menu/')
    L('.menu [data-go=play]').click()
    expect(L('#play-tabs a').first).to_be_visible()
    return ctx,p,L,shot,goto,faults,writes

   call('/api/run',{'days':7})
   def stamp():
    world=call('/api/world')
    assert len(world['residents'])==125 and len(world['businesses'])>0
    return world['date'],world['digest'],len(world['businesses'])
   before=stamp()
   print('isolated mock after 7 days:',before[0],before[2],'companies')
   for width,height,mode in [(1366,768,'no-preference'),(1024,576,'reduce')]:
    ctx,p,L,shot,goto,faults,writes=context(width,height,mode)
    def read(capture=False):
     goto('people','#pp-q');person=L('#pp-status').input_value()
     if capture:shot('residents')
     goto('business','#bz-tbl');company=L('#bz-status .on').get_attribute('data-v')
     goto('exchange','#ex-chart');market=L('#ex-status .on').get_attribute('data-v')
     goto('rankings','#rk-lim');rank=L('.rk-item.on').get_attribute('data-l')
     goto('news','#nw-imp');news=L('#nw-imp .on').get_attribute('data-v')
     return [person,company,market,rank,news]
    goto('people','#pp-status');L('#pp-status').select_option('dead')
    goto('business','#bz-tbl');L('#bz-status [data-v=seek]').click()
    goto('exchange','#ex-chart');L('#ex-status [data-v=delisted]').click()
    goto('rankings','#rk-lim');L('.rk-item[data-l=cash]').click()
    goto('news','#nw-imp');L('#nw-imp [data-v="3"]').click()
    saved=['dead','seek','delisted','cash','3'];assert read()==saved
    goto('settings','#st-reset');L('#st-compact').click();L('#st-reset').click()
    expect(L('.toast.success').first).to_be_visible()
    assert p.evaluate('''() => [...document.querySelectorAll('#play-tabs a')].every(a=>{
     const r=a.getBoundingClientRect();return a.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})''')
    assert p.evaluate('''()=>["peopleFilters","bizFilters","exFilters","rankState","newsFilters"].every(k=>localStorage.getItem("aiw."+k)===null)
      && JSON.parse(localStorage.getItem("aiw.density"))==="compact"''')
    actual=read(True);print(width,'after reset:',actual,flush=True)
    expected=saved[:4]+['1'] if args.before else ['all','open','open','net_worth','1']
    assert actual==expected
    goto('people','#pp-q')
    L('#pp-status').select_option('watch')
    goto('business','#bz-tbl');goto('people','#pp-q')
    assert L('#pp-status').input_value()=='watch'
    p.reload();expect(L('#pp-status')).to_have_value('watch')
    assert not faults and not writes,(faults,writes)
    goto('business','#bz-tbl');goto('people','#pp-q') # warm imports before typing
    p.evaluate('''()=>{const q=document.getElementById("pp-q");q.value="Лиса";q.dispatchEvent(new Event("input",{bubbles:true}));
       document.querySelector("#play-tabs [data-page=business]").click()}''')
    expect(L('#bz-tbl')).to_be_visible();p.wait_for_timeout(220)
    goto('people','#pp-q')
    query=L('#pp-q').input_value()
    print('rapid switch',width,query,faults,writes,flush=True)
    if not args.before:
     assert query=='Лиса' and not faults and not writes
     L('#pp-q').fill("Порт")
     goto('business','#bz-tbl');p.wait_for_timeout(230);goto('people','#pp-q')
     assert L('#pp-q').input_value()=='Порт'
     goto('settings','#st-reset');L('#st-reset').click();goto('people','#pp-q')
     assert L('#pp-q').input_value()=='' and L('#pp-status').input_value()=='all'
     assert not faults and not writes,(faults,writes)
    ctx.close()
    assert stamp()==before
   print('PASS: five filters, compact setting, re-entry and page reload, world date & digest unchanged')

  finally:
   if ctx:ctx.close()
   proc.terminate()
   try:proc.wait(timeout=6)
   except subprocess.TimeoutExpired:proc.kill();proc.wait()
with sync_playwright() as pw:
 b=pw.chromium.launch(headless=True,executable_path=args.browser,args=['--disable-gpu','--disable-dev-shm-usage'])
 try:run(b)
 finally:b.close()
