"""Exercises real R6 pages on loopback with a new synthetic profile and fresh Chromium context."""
import argparse,io,json,os,socket,subprocess,tempfile,time,urllib.request,urllib.error,urllib.parse,zipfile,sqlite3
from pathlib import Path
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser();p.add_argument('app',type=Path);p.add_argument('out',type=Path);p.add_argument('--seed',type=int,default=116041);o=p.parse_args();o.out.mkdir(parents=True,exist_ok=True);root=Path(__file__).resolve().parents[3]
def request(path,data=None):
 headers={'Content-Type':'application/json','X-AIWorld':'1'} if data is not None else {};req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
 with urllib.request.urlopen(req,timeout=15) as r:return json.load(r)
with tempfile.TemporaryDirectory(prefix='mail116-browser-') as d,sync_playwright() as pw:
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 base=f'http://127.0.0.1:{port}';profile=Path(d)/'profile';proc=subprocess.Popen([str(o.app.resolve()),'--session-settings','--no-browser','--data',str(profile),'--port',str(port)],env=dict(os.environ,AIWORLD_HOME=str(root)),cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--disable-gpu']);page=browser.new_page(viewport={'width':768,'height':950});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_default_timeout(15000)
 try:
  for i in range(150):
   try:request('/app/api/worlds');break
   except OSError:time.sleep(.1)
  request('/app/api/settings',{'mode':'mock','check_updates':False});world=request('/app/api/worlds',{'name':'Редакция №116','seed':o.seed,'residents':12,'open':False})['id'];route='/app/api/worlds/'+world+'/mail116'
  external=set()
  def observe(req):
   u=urllib.parse.urlsplit(req.url)
   if u.scheme in ('http','https','ws','wss') and u.netloc!=urllib.parse.urlsplit(base).netloc:external.add(u.netloc)
  page.on('request',observe)
  page.goto(base+'/menu/#worlds');entry=page.get_by_role('button',name='Почта мира');entry.wait_for();entry.focus();page.keyboard.press('Enter');page.wait_for_url('**/mail116.html?world=*');page.get_by_text('Почта выключена.',exact=False).wait_for();page.locator('#power').click();page.get_by_text('Почта актуальна.',exact=True).wait_for()
  def await_view(fn):
   with page.expect_response(lambda r:route in r.url and '"type":"view"' in (r.request.post_data or '')) as evt:fn()
   assert evt.value.ok,evt.value.text();page.locator('#from option').first.wait_for(state='attached')
  def action(button):
   with page.expect_response(lambda r:route in r.url and '"type":"act"' in (r.request.post_data or '')) as evt:await_view(button.click)
   assert evt.value.ok,evt.value.text();return evt.value.json()['event']
  def who(i):await_view(lambda:page.locator('#actor').select_option(str(i)))
  assert page.locator('#actor').input_value()=='1'
  def select_person(i):page.locator('#to').select_option(label=next(x for x in page.locator('#to option').all_text_contents() if x.startswith(f'p{i}@gmail.sim ·')))
  title='Заседание редакции';body='Только внутри мира '+str(o.seed);select_person(2);page.locator('#subject').fill('Первоначальный черновик');page.locator('#body').fill(body);page.locator('#invite').check();draft=action(page.locator('#draft'));page.get_by_role('button',name='Редактировать').click();page.locator('#subject').fill(title);sent=action(page.get_by_role('button',name='Отправить',exact=True));page.get_by_text(title,exact=True).wait_for();assert page.get_by_role('button',name='Редактировать').count()==0
  who(3);assert title not in page.locator('#rows').inner_text() and body not in page.locator('main').inner_text()
  who(2);page.get_by_text(title,exact=True).wait_for();assert 'Непрочитанных: 1' in page.locator('#counts').inner_text()
  later=action(page.get_by_role('button',name='Отложить на сутки'));await_view(lambda:page.locator('#filter').select_option('later'));page.get_by_text(title,exact=True).wait_for()
  answer=action(page.get_by_role('button',name='Отказаться'));await_view(lambda:page.locator('#filter').select_option('all'));page.get_by_text('Ответ: отказ',exact=True).wait_for()
  for width in (390,768,1440):
   page.set_viewport_size({'width':width,'height':850});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),width
   page.screenshot(path=str(o.out/f'mail-{width}.jpg'),type='jpeg',quality=70,full_page=True)
  page.reload();page.get_by_text('Почта актуальна.',exact=True).wait_for();who(2);page.get_by_text('Ответ: отказ',exact=True).wait_for();assert 'Непрочитанных: 0' in page.locator('#counts').inner_text()
  page.get_by_role('link',name='Мои миры',exact=False).click();entry.wait_for()
  request('/app/api/worlds/'+world+'/open',{});feed=request('/api/events?after='+str(draft-1)+'&limit=100');assert body not in json.dumps(feed,ensure_ascii=False) and title not in json.dumps(feed,ensure_ascii=False);assert any(e['kind']=='god' for e in feed['events'])
  try:request(route,{'type':'switch','on':False});raise AssertionError('write allowed while world open')
  except urllib.error.HTTPError as e:assert e.code==409,e.code
  request('/app/api/world/close',{});s=request(route,{'type':'status'});assert s['enabled']
  def export(full):
   payload={'world':world};
   if full:payload['include_db']=True
   e=request('/app/api/export',payload)
   with urllib.request.urlopen(base+e['url'],timeout=45) as r:return zipfile.ZipFile(io.BytesIO(r.read()))
  with export(False) as z:
   assert 'world/world.db' not in z.namelist();assert not any(body.encode() in z.read(f) for f in z.namelist())
  with export(True) as z:
   dest=Path(d)/'restored.db';dest.write_bytes(z.read('world/world.db'))
   with sqlite3.connect(dest) as db:assert db.execute('select count(*) from mail116_private').fetchone()[0]==4
  assert not errors,errors;assert not external,sorted(external)
  result={'seed':o.seed,'draft':draft,'sent':sent,'deferred':later,'answer':answer,'widths':[390,768,1440],'browser_errors':errors,'external_request_hosts':sorted(external),'checks':['menu click','edited draft sent once','actor revocation','deferred folder','consent and reload','no horizontal overflow','public feed omits bodies','locked active write rejected','readable export omits bodies and database','opted-in backup contains all four transactions']}
  (o.out/'browser.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result))
 finally:
  browser.close();proc.terminate()
  try:proc.wait(6)
  except subprocess.TimeoutExpired:proc.kill();proc.wait()
