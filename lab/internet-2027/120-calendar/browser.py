"""Real local R6 HTTP server; isolated synthetic profile; no Zoom/Google requests or logins."""
import argparse,io,json,os,socket,sqlite3,subprocess,tempfile,time,urllib.error,urllib.parse,urllib.request,zipfile
from pathlib import Path
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser();p.add_argument('--app',type=Path,required=True);p.add_argument('--seed',type=int,default=120031);p.add_argument('--out',type=Path,required=True);p.add_argument('--scenario',choices=['standard','study-conflict','after-study'],default='standard');arg=p.parse_args();root=Path(__file__).resolve().parents[3];arg.out.mkdir(parents=True,exist_ok=True)
def api(url,data=None):
 req=urllib.request.Request(base+url,headers={} if data is None else {'Content-Type':'application/json','X-AIWorld':'1'},data=None if data is None else json.dumps(data).encode())
 with urllib.request.urlopen(req,timeout=25) as r:return json.load(r)
with tempfile.TemporaryDirectory(prefix='R6-calendar120-') as d,sync_playwright() as pw:
 with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
 base='http://127.0.0.1:'+str(port);profile=Path(d)/'profile';process=subprocess.Popen([str(arg.app.resolve()),'--session-settings','--no-browser','--data',str(profile),'--port',str(port)],cwd=root,env=dict(os.environ,AIWORLD_HOME=str(root)),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--disable-gpu']);page=browser.new_page(viewport={'width':768,'height':900});page.set_default_timeout(15000);errors=[];external=set();page.on('pageerror',lambda e:errors.append(str(e)))
 def observe(r):
  u=urllib.parse.urlsplit(r.url)
  if u.scheme in ['http','https','ws','wss'] and u.netloc!=urllib.parse.urlsplit(base).netloc:external.add(u.netloc)
 try:
  for _ in range(150):
   try:api('/app/api/worlds');break
   except OSError:time.sleep(.1)
  api('/app/api/settings',{'mode':'mock','check_updates':False});wid=api('/app/api/worlds',{'name':'Опыт календаря','seed':arg.seed,'residents':18,'open':False})['id'];path=f'/app/api/worlds/{wid}/calendar120';page.on('request',observe)
  page.goto(base+'/menu/#worlds');entry=page.get_by_role('button',name='Календарь встреч');entry.wait_for();entry.focus();page.keyboard.press('Enter');page.wait_for_url('**/calendar120.html?world=*')
  page.get_by_text('Календарь выключен.',exact=True).wait_for();page.get_by_role('button',name='Включить календарь мира').click();page.get_by_text('Нет доступных встреч.',exact=True).wait_for()
  def update(fn,action=False):
   with page.expect_response(lambda r:path in r.url and '"type":"view"' in (r.request.post_data or '')) as got:fn()
   assert got.value.ok,got.value.text()
   page.wait_for_function("!document.getElementById('switch').disabled");return got.value.json()
  page.locator('#agenda').fill('Собеседование мастера');page.locator('#start').fill('2019-01-01T21:15' if arg.scenario=='after-study' else '2019-01-01T20:00');update(lambda:page.get_by_role('button',name='Создать встречу').click());page.get_by_role('heading',name='Собеседование мастера').wait_for()
  selected=page.get_by_label('Житель для приглашения');selected.select_option('2');update(lambda:page.get_by_role('button',name='Пригласить',exact=True).click())
  update(lambda:page.locator('#actor').select_option('3'));page.get_by_text('Нет доступных встреч.',exact=True).wait_for();assert 'Собеседование мастера' not in page.locator('main').inner_text()
  update(lambda:page.locator('#actor').select_option('2'));page.get_by_text('Приглашение без ответа',exact=False).wait_for();update(lambda:page.get_by_role('button',name='Принять',exact=True).click());update(lambda:page.get_by_role('button',name='Выбрать явку').click());page.get_by_text('Явка выбрана на',exact=False).wait_for()
  for width in [390,768,1440]:
   page.set_viewport_size({'width':width,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');page.screenshot(path=str(arg.out/f'calendar-{width}.jpg'),type='jpeg',quality=73,full_page=True)
  page.reload();page.get_by_text('Явка выбрана на',exact=False).wait_for();assert page.locator('#actor').input_value()=='2'
  # Continue in this *same* saved world through the live simulator, not by editing its clock.
  update(lambda:page.locator('#actor').select_option('1'));page.get_by_label('Опоздание, мин').fill('5')
  update(lambda:page.get_by_role('button',name='Выбрать явку').click());api(f'/app/api/worlds/{wid}/open',{});api('/api/run',{'days':1});api('/app/api/world/close',{})
  observed=update(lambda:page.get_by_role('button',name='Обновить').click())
  db=next(profile.rglob('world.db'));busy=[]
  with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True) as conn:
   for t,who,body in conn.execute("SELECT t,subject,payload FROM events WHERE kind='action_resolved' AND subject IN (1,2) AND t < ? ORDER BY seq",(observed['rooms'][0]['start']+30,)):
    action=json.loads(body);length=sum(max(0,a['minutes']) for a in action['actions'])
    if t+length>observed['rooms'][0]['start']:busy.append({'from':t,'until':t+length,'actor':who,'intent':action['intent']})
  trace={'now':observed['now'],'room':observed['rooms'][0],'from_native_actions':busy}
  (arg.out/'measured-meeting.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2)+'\n')
  if arg.scenario=='study-conflict':
   assert arg.seed==120041 and any(x['from']==1186 and x['until']==1261 and x['actor']==2 and x['intent']=='study something new' for x in busy),busy
   assert observed['rooms'][0]['finished'] and sorted(p['minutes'] for p in observed['rooms'][0]['participants'])==[0,0],trace
   assert not observed['rooms'][0]['event_refs'] and not page.get_by_label('Текст протокола').count()
   page.screenshot(path=str(arg.out/'calendar-real-conflict.jpg'),type='jpeg',quality=73,full_page=True);update(lambda:page.locator('#actor').select_option('2'))
  else:
   page.get_by_text('участие: 25 мин',exact=False).wait_for()
   memo='Протокол синтетической встречи';page.get_by_label('Текст протокола').fill(memo);update(lambda:page.get_by_role('button',name='Сохранить протокол').click())
   page.get_by_text('Ответы и доступ участников',exact=True).click();update(lambda:page.get_by_role('button',name='Открыть запись',exact=True).click());update(lambda:page.locator('#actor').select_option('2'))
   page.get_by_text('Закрытая запись · протокол: '+memo,exact=True).wait_for();page.get_by_text('участие: 25 мин',exact=False).wait_for()
   page.screenshot(path=str(arg.out/'calendar-actual-transcript.jpg'),type='jpeg',quality=73,full_page=True)
   update(lambda:page.locator('#actor').select_option('1'));page.get_by_text('Ответы и доступ участников',exact=True).click();update(lambda:page.get_by_role('button',name='Закрыть запись',exact=True).click());update(lambda:page.locator('#actor').select_option('2'))
   assert memo not in page.locator('main').inner_text()
  update(lambda:page.get_by_role('button',name='Прекратить участие').click());page.get_by_text('Нет доступных встреч.',exact=True).wait_for()
  page.get_by_role('link',name='Мои миры',exact=False).click();entry.wait_for()
  api(f'/app/api/worlds/{wid}/open',{});v=api(path,{'type':'view','actor':1})
  cmd={'type':'act','actor':0,'world_id':v['world_id'],'expected_revision':v['revision'],'expected_now':v['now'],'request_id':'active','op':{'kind':'switch','on':False}}
  try:api(path,cmd);raise AssertionError('write to open world')
  except urllib.error.HTTPError as e:assert e.code==409
  api('/app/api/world/close',{})
  for full in (False,True):
   req={'world':wid}
   if full:req['include_db']=True
   url=api('/app/api/export',req)['url']
   with urllib.request.urlopen(base+url,timeout=45) as response,zipfile.ZipFile(io.BytesIO(response.read())) as z:
    assert ('world/world.db' in z.namelist())==full
    if not full:assert all('Собеседование мастера'.encode() not in z.read(n) for n in z.namelist())
  assert not errors,errors;assert not external,external
  report={'seed':arg.seed,'scenario':arg.scenario,'widths':[390,768,1440],'page_errors':errors,'external_requests':sorted(external),'checks':['keyboard navigation','closed world opt-in','create from world menu','invite / accept / attendance intent / leave','uninvited sees no room','page reload retains actor',('native study overlaps both calendars: zero participation' if arg.scenario=='study-conflict' else 'actual native run and 25 late minutes for each of two residents'),('no protected transcript on complete nonattendance' if arg.scenario=='study-conflict' else 'recording grant then revoke in same real world'),'open-world write 409','readable export omits private data','full backup includes DB']}
  (arg.out/'browser.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report))
 finally:
  browser.close();process.terminate()
  try:process.wait(5)
  except subprocess.TimeoutExpired:process.kill();process.wait()
