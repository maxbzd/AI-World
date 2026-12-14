"""Linux-only desktop notification regression; disposable embedded simulation, no keys."""
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from urllib.parse import urlparse
from urllib.request import Request,urlopen
from datetime import date,timedelta
import json,hashlib,tempfile,time,re,subprocess,sys,argparse
ap=argparse.ArgumentParser()
ap.add_argument('stage',type=Path)
ap.add_argument('evidence',type=Path)
ap.add_argument('--browser',default=None)
ap.add_argument('--baseline',action='store_true')
args=ap.parse_args()
stage=args.stage.resolve()
out=args.evidence.resolve();out.mkdir(exist_ok=False,parents=True)
def digest(file):
 with file.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
M={'/'+p.relative_to(stage/'viewer').as_posix():digest(p) for p in [stage/'viewer/app/ui/toast.js',stage/'viewer/app/desktop.css']}
print('UI',M,flush=True)
expect.set_options(timeout=11000)
def snapshot(v):
 return v.evaluate("""()=>{
    const q=s=>document.querySelector(s),qa=s=>Array.from(document.querySelectorAll(s));
    const box=el=>{const {x,y,width,height}=el.getBoundingClientRect();return [x,y,width,height].map(Math.round)};
    const area=(a,b)=>{const x=a.getBoundingClientRect(),y=b.getBoundingClientRect(),clip=b.parentElement.getBoundingClientRect();
      return Math.round(Math.max(0,Math.min(x.right,y.right,clip.right)-Math.max(x.left,y.left,clip.left))*
       Math.max(0,Math.min(x.bottom,y.bottom,clip.bottom)-Math.max(x.top,y.top,clip.top)))};

    const canClick=el=>{const r=el.getBoundingClientRect();return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))};
    const notes=qa('.toast:not(.out)');
    const sum=el=>notes.reduce((s,t)=>s+area(el,t),0);
    const tab=qa('#play-tabs a');
    const last=q('#pp-tbl tr[data-i="39"]');
    return {viewport:[innerWidth,innerHeight],spacer:box(q('.tb-spacer')),dock:box(q('#play-tabs')),view:box(q('#view')),table:box(q('#pp-tbl')),last:last&&box(last),toasts:notes.map(box),bad:tab.filter(t=>!canClick(t)).map(t=>t.dataset.page),overlap:{dock:sum(q('#play-tabs')),table:sum(q('#pp-tbl')),view:sum(q('#view'))}};
 }""")
def run(browser):
 with tempfile.TemporaryDirectory(prefix='aiw-receipt-') as d:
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
   ctx=browser.new_context(viewport={'width':1024,'height':576},locale='ru-RU',service_workers='block')
   errors=[];posts=[];results=[]
   def guard(route):
    q=route.request;a=urlparse(q.url)
    if a.netloc!=urlparse(base).netloc or q.method not in ('GET','HEAD') and a.path not in ('/app/api/heartbeat','/api/run'):
     errors.append((q.method,a.path));return route.abort()
    if a.path=='/api/run':
     if q.method!='POST' or q.post_data_json!={'days':1}:errors.append('Unexpected step');return route.abort()
     posts.append('day')
    return route.continue_()
   ctx.route('**/*',guard)
   p=ctx.new_page();p.set_default_timeout(10000);L=p.locator
   p.on('pageerror',lambda e:errors.append(str(e)[:200]))
   p.on('response',lambda r:errors.append((urlparse(r.url).path,r.status)) if r.status>=400 else None)
   p.goto(base+'/#/people')
   expect(L('.desktop-play #pp-tbl tr.clickable').first).to_be_visible()
   def capture(name):
    state=snapshot(p)
    p.screenshot(path=out/(name+'.jpg'),quality=91)
    results.append([name,state]);print(name,state,flush=True)
    return state
   def bottom():
    L('#pp-tbl').evaluate('e=>e.scrollTop=e.scrollHeight')
    expect(L('#pp-tbl tr[data-i="39"]')).to_be_visible()
    p.wait_for_timeout(180)
   def resize(width,height,reduced=False):
    p.emulate_media(reduced_motion='reduce' if reduced else 'no-preference')
    p.set_viewport_size({'width':width,'height':height});p.wait_for_timeout(300)
    bottom()
   def step():
    old=call('/api/world')
    with p.expect_response(lambda r:r.url==base+'/api/run' and r.request.method=='POST') as reply:
     L('button[data-run=day]').click();p.mouse.move(4,2)
    assert reply.value.ok
    expect(L('.toast.success').last).to_be_visible()
    next_day=str(date.fromisoformat(old['date'])+timedelta(days=1))
    assert call('/api/world')['date']==next_day
    p.wait_for_timeout(320)
    print('Date',old['date'],next_day,'Toast',L('.toast.success').last.inner_text().replace('\n',' | '),flush=True)
   for width,height,reduce in [(1024,576,False),(1366,768,False),(1920,1080,True)]:
    resize(width,height,reduce)
    pre=capture(str(width)+'-before')
    step()
    note=capture(str(width)+'-notice')
    if args.baseline:assert note['overlap']['dock']>0
    else:
     assert not note['bad'] and not any(note['overlap'].values())
     assert (note['dock'],note['table'],note['last'])==(pre['dock'],pre['table'],pre['last'])
     assert note['toasts'][0][3]==24
     assert L('.toast.success').evaluate('e=>parseFloat(getComputedStyle(e).animationDuration)')==(0 if reduce else .2)
     assert L('#toasts').get_attribute('aria-live')=='polite'
     assert L('.toast').get_attribute('role')=='status'
     L('#play-tabs [data-page=stats]').click()
     expect(L('#cs-panel')).to_be_visible()
     expect(L('.toast.success')).to_be_visible()
     assert L('#play-tabs [data-page=stats]').evaluate('e=>e===document.activeElement')
     L('#play-tabs [data-page=people]').click()
     expect(L('#pp-tbl tr.clickable').first).to_be_visible()
    L('.toast .t-x').last.click()
    expect(L('.toast')).to_have_count(0)
   if not args.baseline:
    # All of these extra messages are UI-only fixtures. No network writes.
    resize(1024,576);pre_dock=snapshot(p)["dock"]
    focus=L('#play-tabs a[data-page=people]')
    focus.focus()
    post=lambda kind,title,msg='',ms=30000:p.evaluate('''async ([kind,title,msg,ms])=>{const {toast}=await import('/app/ui/toast.js');toast[kind](title,msg,ms)}''',[kind,title,msg,ms])
    x=L('#toasts .toast:not(.out) .t-x')
    def press_close():
     x.last.press('Enter');p.wait_for_timeout(290)
    def rect_active():
     return p.evaluate('''()=>{const f=document.activeElement,b=f.getBoundingClientRect();return f.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2))}''')
    post('info','Снимок обновлён','только в стенде',460)
    expect(x).to_have_count(1);x.first.focus();p.wait_for_timeout(680)
    expect(x).to_have_count(1);expect(x.first).to_be_focused()
    post('info','Снимок обновлён','только в стенде',460)
    expect(x).to_have_count(1);expect(x.first).to_be_focused();press_close()
    expect(focus).to_be_focused();expect(x).to_have_count(0)
    print('PASS focused notice held, duplicate retained focus, return to invoking tab',flush=True)
    post('success','Сохранено','',500)
    L('.toast').first.hover();p.wait_for_timeout(720);expect(x).to_have_count(1)
    p.mouse.move(6,2);expect(L('.toast')).to_have_count(0,timeout=3300)
    print('PASS hover pause and expiry after pointer leave',flush=True)
    L('#pp-q').focus()
    for i in range(6):
     post('info','Служебная проверка '+str(i+1),'Только на стенде')
    expect(x).to_have_count(5)
    expect(L('#toasts .toast:first-child')).to_contain_text('проверка 2')
    p.wait_for_timeout(270)
    assert L('#toasts').evaluate('e=>e.scrollHeight>e.clientHeight&&e.scrollTop>0')
    stack=capture('stack')
    assert not stack['bad'] and stack['dock']==pre_dock and not any(stack['overlap'].values())
    assert sum((stack['last'][1],stack['last'][3]))<=sum((stack['table'][1],stack['table'][3]))
    assert L('#toasts').evaluate("e=>e.getBoundingClientRect().bottom<=document.querySelector('#play-tabs').getBoundingClientRect().top")
    x.last.focus();assert rect_active()
    for j in range(5):
     p.keyboard.press('Enter');p.wait_for_timeout(270)
     if x.count():
      state=p.evaluate("()=>[document.activeElement.getAttribute('aria-label'),document.activeElement.getBoundingClientRect().y,document.getElementById('toasts').scrollTop]")
      print('Focus after stack dismiss',state,'visible',rect_active(),flush=True)
      assert rect_active(),state
    expect(x).to_have_count(0)
    expect(L('#pp-q')).to_be_focused()
    print('PASS stacked notifications and dismissal, focus back in search',flush=True)
    post('error','Не удалось обновить','Подробности: '+('А'*1400)+' <пример> ')
    p.wait_for_timeout(250)
    expect(L('#toasts [role=alert]')).to_contain_text('<пример>')
    assert L('#toasts').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
    assert not snapshot(p)['bad']
    for edge in (0,100000):
     L('#toasts').evaluate('(e,y)=>e.scrollTop=y',edge);p.wait_for_timeout(100)
     assert x.first.evaluate("e=>{const r=e.getBoundingClientRect();return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))}")
    press_close()
    expect(L('.toast')).to_have_count(0)
    print('PASS long error, escaped message, no horizontal overflow',flush=True)
    for i in range(4):post('info','Проверка '+str(i+1))
    bottom()
    L('#pp-tbl tr.clickable').last.click()
    expect(L('.drawer.open .rh h2')).to_be_visible()
    post('info','Тест досье','Положение уведомления при открытом досье')
    p.wait_for_timeout(400)
    expect(L('.drawer.open > #toasts .toast')).to_have_count(5)
    assert L('#toasts').evaluate("e=>getComputedStyle(e).position==='static' && e.getBoundingClientRect().top>=document.querySelector('#dr-body').getBoundingClientRect().bottom")
    assert L('.drawer.open .dr-tabs').evaluate("e=>e.getBoundingClientRect().bottom<document.querySelector('#toasts').getBoundingClientRect().top")
    p.screenshot(path=out/'drawer-stack.jpg',quality=90)
    p.keyboard.press('Escape');expect(L('.drawer.open')).to_have_count(0)
    expect(L('#main > #toasts .toast')).to_have_count(5)
    expect(L('#toasts')).to_have_count(1)
    x.last.focus()
    for _ in range(5):p.keyboard.press('Enter');p.wait_for_timeout(260)
    expect(L('.toast')).to_have_count(0)
    print('PASS one compact host inside dossier, not above tabs or text; stack returns to main',flush=True)
    L('#play-tabs a[data-page=overview]').click();expect(L('.avp-node').first).to_be_visible()
    post('success','Проверка','Снимок обновлён',600)
    expect(L('.toast')).to_have_count(1)
    expect(L('.toast')).to_have_count(0,timeout=1500)
    print('PASS ordinary timeout on Scene',flush=True)
   assert len(posts)==3 and not errors,errors
   assert not (data/'logs/llm.jsonl').exists() or not (data/'logs/llm.jsonl').stat().st_size
   (out/'result.json').write_text(json.dumps(dict(engine=digest(stage/'AIWorld'),ui=M,states=results,posts=posts,errors=errors),ensure_ascii=False,indent=2)+'\n')
   print('PASS',posts,flush=True)
  finally:
   if ctx:ctx.close()
   if base and proc.poll() is None:
    try:call('/app/api/quit',{})
    except Exception:pass
   try:proc.wait(timeout=14)
   except subprocess.TimeoutExpired:proc.terminate();proc.wait(timeout=8)
   assert proc.returncode==0
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=args.browser,headless=True,args=['--disable-dev-shm-usage','--disable-gpu'])
 try:run(browser)
 finally:browser.close()
