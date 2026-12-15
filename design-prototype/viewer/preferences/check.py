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
assert digest(args.manifest) in ('ba33fed43ad50ac84447f4b512c4b721f0143ec89e3af1e9e860a5ad8aff39f6','b45cfd293e2164c60967aa0b8a4c6f40d31d346bcc9add6eb62dcbccbad55905')
for row in args.manifest.read_text().splitlines():
 h,k=row.split()
 disk='menu/'+k[7:] if k.startswith('app/ui/') else k
 assert digest(stage/disk)==h,k
 M['/'+disk.removeprefix('viewer/')]=h
assert len(M)==51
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
   assert call('/api/usage')['decision_limit']==0
   print('PASS',len(M),'actual file responses over the native HTTP server',flush=True)

   def context(width,height,mode):
    ctx=browser.new_context(viewport={'width':width,'height':height},locale='ru-RU',service_workers='block',reduced_motion=mode)
    faults=[];writes=[]
    def guard(route):
     q=route.request;u=urlparse(q.url)
     if u.scheme in ('http','https') and u.netloc!=urlparse(base).netloc or q.method not in ('GET','HEAD') and u.path not in ('/app/api/heartbeat','/api/usage'):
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
     if id=='settings':
      L('#play-open').click();L('#nav [data-nav='+id+']').click()
     else:
      L('#play-tabs [data-page='+id+']').click()
     L(element).first.wait_for(state='visible')
    p.goto(base+'/menu/')
    L('.menu [data-go=play]').click()
    expect(L('#play-tabs a').first).to_be_visible()
    return ctx,p,L,shot,goto,faults,writes

   def assess(name, capture=True):
    if capture:shot(name)
    metrics=L('#view').evaluate('''x=>[x.scrollWidth-x.clientWidth,x.scrollHeight-x.clientHeight]''')
    assert metrics==[0,0],(width,name,metrics)
    assert not p.evaluate('''()=>[...document.querySelectorAll('.pr button,.pr a,.pr summary')]
      .some(x=>x.clientWidth && x.offsetWidth+2<x.scrollWidth)''')
   for width,height,mode in [(1366,768,'no-preference'),(1024,576,'reduce'),(1920,1080,'no-preference')]:
    ctx,p,L,shot,goto,faults,writes=context(width,height,mode)
    goto('settings','#st-motion')
    expect(L('#pr-sample-day')).to_have_text('1 января 2019')
    expect(L('#pr-api')).to_contain_text('Отвечает')
    expect(L('#st-comfortable')).to_have_attribute('aria-pressed','true')
    expect(L('#st-motion')).to_have_attribute('aria-checked','true')
    expect(L('#st-sb')).to_have_attribute('aria-checked','true')
    expect(L('#pr-names>div').first).to_contain_text(w['residents'][0]['name'])
    if mode=='reduce':expect(L('#pr-motion-info')).to_contain_text('системой')
    else:expect(L('#pr-motion-info')).to_contain_text('включены')
    p.wait_for_timeout(590)
    assess('01-look')
    assert L('#pr-names>div').evaluate_all('xs=>xs.filter(x=>x.offsetHeight>2).length')==3
    L('#st-compact').press('Space')
    transitions=p.evaluate('''()=>document.querySelectorAll('#pr-names>div')[0].getAnimations().map(t=>t.transitionProperty)''')
    if mode=='reduce':assert not transitions
    print('motion sample',width,transitions,flush=True)
    L('#st-sb').press('Space')
    expect(L('#st-sb')).to_have_attribute('aria-checked','false')
    expect(L('#st-compact')).to_have_attribute('aria-pressed','true')
    assess('02-compact')
    assert L('#pr-names>div').evaluate_all('xs=>xs.filter(x=>x.offsetHeight>2).length')==5
    L('#pr-open').press('Enter')
    expect(L('#play-menu')).to_be_visible()
    expect(L('#nav a[data-nav=people] .nl')).to_be_hidden()
    p.keyboard.press('Escape')
    expect(L('#play-menu')).to_be_hidden()
    p.keyboard.press('[')
    expect(L('#st-sb')).to_have_attribute('aria-checked','true')
    L('#pr-open').click()
    expect(L('#nav a[data-nav=people] .nl')).to_be_visible()
    p.keyboard.press('Escape')
    L('#st-sb').click()
    L('#st-motion').press('Space')
    expect(L('#st-motion')).to_have_attribute('aria-checked','false')
    L('#st-comfortable').click()
    assert not p.evaluate("document.querySelector('.pr').getAnimations({subtree:true}).length")
    L('#st-compact').click()
    p.reload()
    expect(L('#st-compact')).to_have_attribute('aria-pressed','true')
    expect(L('#st-sb')).to_have_attribute('aria-checked','false')
    expect(L('#st-motion')).to_have_attribute('aria-checked','false')
    L('#st-motion').click()
    L('#st-sb').press('Space')
    p.emulate_media(reduced_motion='reduce')
    expect(L('#pr-motion-info')).to_contain_text('системой')
    assert not p.evaluate('document.querySelector(".pr").getAnimations({subtree:true}).length')
    p.emulate_media(reduced_motion='no-preference')
    expect(L('#pr-motion-info')).to_contain_text('включены')
    p.emulate_media(reduced_motion=mode)
    L('#st-look').press('ArrowRight')
    expect(L('#st-keys')).to_be_focused()
    assert L('.pr-bind').count()==9
    assess('03-keys')
    L('#st-keys').press('End')
    expect(L('#st-help')).to_be_focused()
    expect(L('#pr-help a')).to_have_attribute('href','classic.html')
    assert b'<html' in call('/classic.html',raw=True)
    assess('04-about')
    L('#st-help').press('ArrowLeft')
    expect(L('#st-engine')).to_be_focused()
    expect(L('#limit')).to_have_value('0')
    expect(L('#limit-save')).to_be_disabled()
    assert not writes
    assess('05-world')
    L('#st-ping').click()
    expect(L('#pr-api')).to_contain_text('Отвечает')
    for bad in ['', '-1','3.5','10000001']:
     L('#limit').fill(bad)
     expect(L('#limit')).to_have_attribute('aria-invalid','true')
     expect(L('#limit-save')).to_be_disabled()
     L('#limit').press('Enter')
    assert not writes
    shot('06-invalid')
    L('#limit').fill('12')
    expect(L('#limit-save')).to_be_enabled()
    with p.expect_response(lambda r:r.url.endswith('/api/usage') and r.request.method=='GET'):
     L('#usage-refresh').click()
    expect(L('#usage-refresh')).to_be_enabled()
    L('#st-help').press('Home')
    L('#st-engine').click()
    expect(L('#limit')).to_have_value('12')
    assess('07-draft')
    L('#limit-save').click()
    expect(L('#pr-result')).to_have_text('Порог сохранён.')
    assert call('/api/usage')['decision_limit']==12
    expect(L('#limit-save')).to_be_disabled()
    shot('08-saved')
    L('#limit').fill('0')
    L('#limit').press('Enter')
    expect(L('#pr-result')).to_have_text('Порог сохранён.')
    assert call('/api/usage')['decision_limit']==0
    assert writes==[{'limit':12},{'limit':0}],writes
    L('#pr-budget summary').click()
    expect(L('#pr-models')).to_contain_text('Повторные запросы')
    L('#pr-world + dl + details summary').click()
    expect(L('#pr-technical')).to_contain_text(str(w['seed']))
    expect(L('#pr-technical')).to_contain_text(w['digest'])
    assert not faults,faults
    ctx.close()
    assert call('/api/world')==w
    print('PASS',width,'look, menu, density, reduced, keyboard, about, diagnosis, limit, unchanged world',flush=True)

   # Simulated adverse responses in a separate browser, never sent to a model.
   width=1366
   ctx,p,L,shot,goto,faults,writes=context(width,768,'reduce')
   scenario=['initial-error']
   held=[]
   def stub(route):
    what=scenario[0]
    if what.endswith('error'):
     return route.fulfill(status=503,json={'error':'Временная ошибка'})
    if what=='pending':
     held.append(route);return
    if what=='payload':
     return route.fulfill(json={'decision_limit':10,'asked_ahead':6,'asked_ahead_used':3,'models':[
       {'name':'<b>Модель</b>','usage':{'calls':13,'prompt_tokens':200,'completion_tokens':3,'substituted':2}}]})
    route.fallback()
   p.route('**/api/usage',stub)
   goto('settings','#st-engine');L('#st-engine').click()
   expect(L('#usage-retry')).to_be_visible()
   expect(L('#pr-fetch')).to_contain_text('недоступны')
   shot('09-synthetic-unavailable')
   scenario[0]='native'
   L('#usage-retry').click()
   expect(L('#limit')).to_have_value('0')
   L('#limit').fill('12')
   scenario[0]='refresh-error'
   L('#usage-refresh').click()
   expect(L('#pr-fetch')).to_contain_text('последние полученные')
   expect(L('#limit')).to_have_value('12')
   scenario[0]='save-error'
   L('#limit-save').click()
   expect(L('#pr-fetch')).to_contain_text('Запись не подтверждена')
   expect(L('#limit')).to_have_value('12')
   scenario[0]='pending'
   with p.expect_request(lambda q:q.url.endswith('/api/usage') and q.method=='POST'):
    L('#limit').press('Enter')
   expect(L('#limit-save')).to_be_disabled()
   expect(L('#usage-refresh')).to_be_disabled()
   L('#limit').fill('7');L('#limit').press('Enter')
   assert len(held)==1 and held[0].request.post_data_json=={'limit':12}
   held.pop().fulfill(json={'decision_limit':12,'models':[]})
   expect(L('#limit-save')).to_be_enabled()
   expect(L('#limit')).to_have_value('7')
   expect(L('#pr-requests')).to_contain_text('Порог: 12')
   scenario[0]='payload'
   L('#usage-refresh').click()
   expect(L('#pr-requests')).to_contain_text('Порог: 10')
   expect(L('#limit')).to_have_value('7')
   L('#pr-budget summary').click()
   expect(L('#pr-models')).to_contain_text('3 из 6')
   expect(L('#pr-models')).to_contain_text('<b>Модель</b>')
   assert L('#pr-models b').count()==0
   expect(L('#pr-models')).to_contain_text('—')
   assert L('#pr-requests progress').evaluate('n=>n.value===n.max')
   assert not faults and not writes,(faults,writes)
   ctx.close()
   assert call('/api/world')==w and call('/api/usage')['decision_limit']==0
   print('PASS synthetic failure, retry, stale usage, write rejected, pending + newer draft, counters and escaping',flush=True)

  finally:
   if ctx:ctx.close()
   proc.terminate()
   try:proc.wait(timeout=6)
   except subprocess.TimeoutExpired:proc.kill();proc.wait()
with sync_playwright() as pw:
 b=pw.chromium.launch(headless=True,executable_path=args.browser,args=['--disable-gpu','--disable-dev-shm-usage'])
 try:run(b)
 finally:b.close()
