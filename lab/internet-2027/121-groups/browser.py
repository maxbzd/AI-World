"""Uses the real local Desktop server and Chromium. No remote accounts or browser stubs."""
import argparse,io,json,os,socket,subprocess,tempfile,time,urllib.request,zipfile
from pathlib import Path
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser();p.add_argument('app',type=Path);p.add_argument('out',type=Path);p.add_argument('--seed',type=int,default=121055);o=p.parse_args();o.out.mkdir(parents=True,exist_ok=True);root=Path(__file__).resolve().parents[3]
def request(path,data=None):
 h={'Content-Type':'application/json','X-AIWorld':'1'} if data is not None else {};req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=h)
 with urllib.request.urlopen(req,timeout=15) as r:return json.load(r)
with tempfile.TemporaryDirectory(prefix='net121-browser') as d,sync_playwright() as pw:
 with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
 base=f'http://127.0.0.1:{port}';profile=Path(d)/'profile';proc=subprocess.Popen([str(o.app.resolve()),'--session-settings','--no-browser','--data',str(profile),'--port',str(port)],env=dict(os.environ,AIWORLD_HOME=str(root)),cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 browser=pw.chromium.launch(headless=True,executable_path=__import__('os').environ.get('CHROMIUM','/usr/bin/chromium'),args=['--disable-gpu']);page=browser.new_page(viewport={'width':768,'height':950});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_default_timeout(12000)
 try:
  for i in range(120):
   try:request('/app/api/worlds');break
   except OSError:time.sleep(.1)
  request('/app/api/settings',{'mode':'mock','check_updates':False});world=request('/app/api/worlds',{'name':'№121 · Локальный мир','seed':o.seed,'residents':24,'open':False})['id'];route='/app/api/worlds/'+world+'/groups121'
  page.goto(base+'/menu/#worlds');entry=page.get_by_role('button',name='Районный дом');entry.wait_for();entry.focus();page.keyboard.press('Enter');page.wait_for_url('**/groups121.html?id=*')
  page.get_by_text('Модуль выключен.',exact=True).wait_for();page.locator('#mode').click();page.get_by_text('Готово. Просмотр не меняет мир.',exact=True).wait_for()
  def click_event(locator):
   with page.expect_response(lambda r:route in r.url and 'act' in (r.request.post_data or '') and '"type":"act"' in (r.request.post_data or '')) as ev:locator.click()
   assert ev.value.ok,ev.value.text();return ev.value.json()['event']
  def who(a):
   page.locator('#who').select_option(str(a));page.wait_for_function("document.querySelector('#status').textContent.startsWith('Готово')");assert int(page.locator('#who').input_value())==a
  a=int(page.locator('#who').input_value());v=request(route,{'type':'view','actor':a});people=v['people'];dist=v['view']['district'];peers=[p['id'] for p in people if p['id']!=a and p['district']==dist]
  if not peers:
   for me in people:
    peers=[p['id'] for p in people if p['id']!=me['id'] and p['district']==me['district']]
    if peers:a=me['id'];who(a);break
  b=peers[0];page.locator('#surface').select_option('vk');page.locator('#name').fill('Соседская мастерская');g=click_event(page.locator('#create'));page.get_by_role('heading',name='Соседская мастерская').wait_for();page.locator('#peer').select_option(str(b));click_event(page.get_by_role('button',name='Пригласить выбранного жителя'));who(b);click_event(page.get_by_role('button',name='Принять приглашение'));page.get_by_role('button',name='Опубликовать').wait_for()
  page.get_by_label('Текст',exact=True).fill('Закрытая заметка сценария 121');click_event(page.get_by_role('button',name='Опубликовать'));page.get_by_text('Обсуждение: Закрытая заметка сценария 121',exact=True).wait_for()
  m=click_event(page.get_by_role('button',name='Предложить встречу'));page.get_by_role('button',name='Голос за 2').wait_for();click_event(page.get_by_role('button',name='Голос за 2'));who(a);click_event(page.get_by_role('button',name='Утвердить выбор'));page.get_by_role('button',name='Планирую прийти').wait_for();click_event(page.get_by_role('button',name='Планирую прийти'))
  for width in (390,768,1440):
   page.set_viewport_size({'width':width,'height':850});page.get_by_text('Отклик: планирую прийти',exact=False).wait_for();overflow=page.evaluate("[...document.querySelectorAll('main *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).map(e=>[e.tagName,e.id,e.className,Math.round(e.getBoundingClientRect().right),e.textContent.slice(0,45)]).slice(0,20)");assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(width,overflow)
   page.screenshot(path=str(o.out/f'groups-{width}.jpg'),type='jpeg',quality=75,full_page=True)
  page.locator('#peer').select_option(str(b));click_event(page.get_by_role('button',name='Отозвать доступ'));who(b);assert 'Закрытая заметка сценария 121' not in page.locator('main').inner_text();page.reload();page.get_by_text('Готово. Просмотр не меняет мир.',exact=True).wait_for();who(b);assert 'Соседская мастерская' not in page.locator('#clubs').inner_text()
  page.locator('#back').focus();page.keyboard.press('Enter');entry.wait_for()
  request('/app/api/worlds/'+world+'/open',{});events=request('/api/events?after='+str(g-1)+'&limit=100');assert 'Закрытая заметка' not in json.dumps(events,ensure_ascii=False);assert any(e['kind']=='private_record' for e in events['events']);assert not errors,errors
  exported=request('/app/api/export',{'world':world});raw=urllib.request.urlopen(base+exported['url'],timeout=49).read()
  with zipfile.ZipFile(io.BytesIO(raw)) as z:
   assert 'world/world.db' not in z.namelist();assert not any('Закрытая заметка'.encode() in z.read(f) for f in z.namelist());assert json.loads(z.read('version.json'))['options']['include_db'] is False
  print(json.dumps({'seed':o.seed,'club':g,'meeting':m,'service':'vk','widths':[390,768,1440],'page_errors':errors,'restored_rights_checked':True,'public_feed_redacted':True,'default_export_private_text_and_db_absent':True}))
 finally:
  browser.close();proc.terminate()
  try:proc.wait(6)
  except subprocess.TimeoutExpired:proc.kill();proc.wait()

