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
assert digest(args.manifest) in ('cf02e9a2b96259537df0b5815049596154de4aba592ac06fdfb2a1298207ee53','c8bab15f9821c2005200f8126331953bef69640eb1838cd4b1b8fd08f4395877')
for row in args.manifest.read_text().splitlines():
 h,k=row.split()
 disk='menu/'+k[7:] if k.startswith('app/ui/') else k
 assert digest(stage/disk)==h,k
 M['/'+disk.removeprefix('viewer/')]=h
assert len(M) in (50,51)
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
   for path,h in M.items():assert hashlib.sha256(call(path,raw=True)).hexdigest()==h
   print('PASS native game',len(M),'HTTP files',flush=True)
   seeded=call('/app/api/worlds',dict(name='Первый день',residents=24,seed=2052,open=True))
   assert seeded['opened'];wid=seeded['id'];assert re.fullmatch(r'[\w-]+',wid)
   prefix='/app/api/worlds/'+wid
   def worlds():
    return {x['id']:x['name'] for x in call('/app/api/worlds')['worlds']}
   def browser_view(width,height,reduced,fixture):
    ctx=browser.new_context(viewport={'width':width,'height':height},locale='ru-RU',service_workers='block',reduced_motion=reduced)
    faults=[];writes=[];blocked=[];expected=[];previews=[]
    def guard(route):
     q=route.request;u=urlparse(q.url);path=u.path
     if u.scheme!='http' or u.netloc!=urlparse(base).netloc:
      faults.append(('unexpected',q.method,path));return route.abort()
     if q.method in ('GET','HEAD'):
      if fixture and path=='/app/api/state':
       return route.fulfill(json={**call(path),'mode':'models','n_minds':1})
      if fixture and path=='/app/api/exports':
       return route.fulfill(json={'exports':[{'file':'demo.zip','size_mb':1,'time':'12:00','url':'/demo.zip'}]})
      return route.continue_()
     if q.method=='POST' and path=='/app/api/heartbeat':return route.continue_()
     if fixture and q.method=='POST' and path=='/app/api/settings/import-preview':
      previews.append('demo')
      return route.fulfill(json={'placements':[[0,1],[1,2]],'duplicates':0})
     if fixture and (q.method,path) in [('POST',prefix+'/cast'),('DELETE',prefix),('POST','/app/api/worlds'),('DELETE','/app/api/exports/demo.zip'),('POST','/app/api/quit')]:
      blocked.append((q.method,path))
      return route.fulfill(status=400,json={'error':'Демонстрация: действие не выполнено'})
     if not fixture and q.method=='POST' and expected and [path,q.post_data_json]==expected[0]:
      writes.append(expected.pop());return route.continue_()
     faults.append(('write',q.method,path));return route.abort()
    ctx.route('**/*',guard)
    p=ctx.new_page();p.set_default_timeout(5500);L=p.locator;key=p.keyboard.press
    p.on('pageerror',lambda e:faults.append(str(e)[:180]))
    def shot(label):
     p.mouse.move(5,5);p.wait_for_timeout(250)
     p.screenshot(path=out/(str(width)+'-'+label+'.jpg'),quality=92)
    def hold(k):
     for _ in range(4):p.keyboard.down(k)
     p.keyboard.up(k)
    def opened(first):
     expect(L('#modal')).to_be_visible()
     expect(L('#dlg-'+first)).to_be_focused()
     assert p.evaluate("['#top','#main'].every(q=>document.querySelector(q).inert)")
    def closed(trigger=None):
     expect(L('#modal')).to_be_hidden()
     assert p.evaluate("['#top','#main'].every(q=>!document.querySelector(q).inert)")
     if trigger is not None:expect(trigger).to_be_focused()
     assert not faults,faults
    def section(page):
     if page=='home':
      p.goto(base+'/menu/');expect(L('#entry')).to_be_visible()
     else:
      p.goto(base+'/menu/#'+page)
      expect(L('#top [aria-current=page]')).to_have_attribute('data-go',page)
    def action(op):
     slot=L('#wl [data-id="'+wid+'"]')
     expect(slot).to_have_count(1)
     if not slot.locator('.extras').evaluate('el=>el.open'):slot.locator('summary').press('Enter')
     return slot.locator('[data-a='+op+']')
    if not fixture:
     section('worlds')
     for op in ['ren','dup','fork']:
      def begin(label):
       trigger=action(op);trigger.focus();hold('Enter')
       opened('in')
       key('Shift+Tab');expect(L('#dlg-ok')).to_be_focused()
       key('Tab');expect(L('#dlg-in')).to_be_focused()
       L('#dlg-in').fill(label)
       return trigger
      original=worlds()
      n=len(writes)
      for cancel in ['Enter','Space','Escape','backdrop','empty','composition']:
       trigger=begin('Не сохранять')
       if cancel in ('Enter','Space'):
        key('Tab');expect(L('#dlg-no')).to_be_focused()
        if op=='ren' and cancel=='Enter':shot('01-cancel')
        hold(cancel)
       elif cancel=='Escape':hold('Escape')
       elif cancel=='backdrop':p.mouse.click(7,7)
       elif cancel=='empty':L('#dlg-in').fill('   ');key('Enter')
       else:
        L('#dlg-in').evaluate("""el=>{for(const key of ['Enter','Escape'])el.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,isComposing:true}))}""")
        opened('in');key('Space');expect(L('#dlg-in')).to_have_value('Не сохранять ');key('Escape')
       closed(trigger)
       if op=='ren' and cancel=='Enter':shot('02-cancelled')
       assert n==len(writes) and worlds()==original and p.url.endswith('#worlds')
      for src,k in [('in','Enter'),('ok','Enter'),('ok','Space')]:
       label={'ren':'Переименование','dup':'Копия','fork':'Ветка'}[op]+' '+str(len(writes)+1)
       trigger=begin(' '+label+' ')
       if src=='ok':
        key('Tab');key('Tab');expect(L('#dlg-ok')).to_be_focused()
       old=worlds();n=len(writes)
       path=prefix+('/rename' if op=='ren' else '/duplicate')
       expected.append([path,{'name':label} if op=='ren' else {'name':label,'reseed':op=='fork'}])
       with p.expect_response(lambda r:r.request.method=='POST' and r.url==base+path) as response:
        hold(k)
       assert response.value.ok
       closed();expect(L('#page h1')).to_be_focused()
       expect(L('.slot .when').filter(has_text=label).first).to_be_visible()
       now=worlds()
       assert not expected and len(writes)==n+1
       if op=='ren':assert now=={**old,wid:label}
       else:assert len(now)==len(old)+1 and label in now.values() and old.items()<=now.items()
      print('PASS',width,op,'cancel(Enter,Space), Escape, backdrop, blank, IME; input Enter, OK Enter/Space once',flush=True)
     assert len(writes)==9 and len(worlds())==7 and not blocked and not faults
    else:
     old=worlds()
     menu='[data-go=worlds]'
     cases={
      'del':('worlds','no',('DELETE',prefix)),
      'cast':('worlds','ok',('POST',prefix+'/cast')),
      'archive':('export','no',('DELETE','/app/api/exports/demo.zip')),
      'new':('new','ok',('POST','/app/api/worlds')),
      'discard':('settings','no',None),
      'import':('settings','ok',None),
      'file':('settings','ok',None),
      'quit':('home','ok',('POST','/app/api/quit'))
     }
     for case,(where,first,attempt) in cases.items():
      for button,k in [('no','Enter'),('no','Space'),('no','Escape'),('ok','Enter'),('ok','Space')]:
       # Load a clean page for each scenario; no draft or credential is saved.
       p.goto('about:blank')
       section(where)
       if case in ('del','cast'):trigger=action(case)
       if case=='archive':trigger=L('#ex-list button[data-del]')
       if case=='new':
        L('#nw-n').fill('151');L('#nw-rules').uncheck();trigger=L('#nw-go')
       if case=='discard':
        L('#mode [data-mode=mock]').click();trigger=L('#top '+menu)
       if case=='quit':trigger=L('#entry [data-go=quit]')
       if case=='file':
        L('#svcs .svc-h').first.click()
        trigger=L('.svc.open [data-a=file]').first
        trigger.focus()
        with p.expect_file_chooser() as chooser:trigger.press('Enter')
        chooser.value.set_files({'name':'demo.txt','mimeType':'text/plain','buffer':b'demo-1\ndemo-2'})
       elif case=='import':
        L('#svcs .svc-h').first.click()
        trigger=L('.svc.open .keyrow input').first
        trigger.focus()
        trigger.evaluate("""el=>{const t=new DataTransfer();t.setData('text/plain','demo-1\\ndemo-2');el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:t,bubbles:true,cancelable:true}))}""")
       else:
        trigger.focus();hold('Enter')
       opened(first)
       L('#dlg-no').focus();key('Shift+Tab');expect(L('#dlg-ok')).to_be_focused()
       key('Tab');expect(L('#dlg-no')).to_be_focused()
       if button=='ok':key('Tab');expect(L('#dlg-ok')).to_be_focused()
       n=len(blocked)
       hold(k)
       if button=='no':
        closed(trigger);assert len(blocked)==n
       elif attempt:
        if case=='quit':expect(L('body')).to_contain_text('AI World закрыт')
        else:expect(L('#toasts .toast.bad')).to_be_visible()
        assert blocked[n:]==[attempt],(case,blocked[n:])
       elif case=='discard':
        expect(L('#wl')).to_be_visible();expect(L('#page h1')).to_be_focused()
       elif case in ('import','file'):
        expect(L('#savebar')).to_be_visible()
       assert not faults and not writes and worlds()==old,(faults,writes)
      print('PASS guarded',case,'cancel Enter/Space/Escape, confirm Enter/Space',flush=True)
     assert len(previews)==10 and len(blocked)==10
    ctx.close()
   # All state mutations are restricted to one disposable game process.
   browser_view(1366,768,'no-preference',False)
   browser_view(1024,576,'reduce',True)
   print('PASS dialog matrix: no real delete, export, model, credential or exit request',flush=True)


  finally:
   if ctx:ctx.close()
   proc.terminate()
   try:proc.wait(timeout=6)
   except subprocess.TimeoutExpired:proc.kill();proc.wait()
with sync_playwright() as pw:
 b=pw.chromium.launch(headless=True,executable_path=args.browser,args=['--disable-gpu','--disable-dev-shm-usage'])
 try:run(b)
 finally:b.close()
