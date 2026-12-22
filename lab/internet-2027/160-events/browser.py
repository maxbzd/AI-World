"""Black-box R6 test. Uses a fresh synthetic profile, local API and real Chromium."""
import io,zipfile,argparse,collections,json,os,pathlib,socket,subprocess,tempfile,time,urllib.request,urllib.error
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser();p.add_argument('--app',type=pathlib.Path,required=True);p.add_argument('--out',type=pathlib.Path,required=True);p.add_argument('--seed',type=int,default=160101);opt=p.parse_args()
root=pathlib.Path(__file__).resolve().parents[3];opt.out.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory() as d,sync_playwright() as pw:
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    browser=pw.chromium.launch(headless=True,executable_path=os.getenv('CHROMIUM','/usr/bin/chromium'),args=['--disable-gpu'])
    base=f'http://127.0.0.1:{port}';proc=subprocess.Popen([str(opt.app.resolve()),'--no-browser','--session-settings','--port',str(port),'--data',d],cwd=root,env=dict(os.environ,AIWORLD_HOME=str(root)),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def api(path,data=None):
        req=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers={'X-AIWorld':'1','Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=60) as r:return json.load(r)
    pg=browser.new_page(viewport={'width':768,'height':900});errors=[];external=[];pg.on('pageerror',lambda e:errors.append(str(e)));pg.on('request',lambda r:external.append(r.url) if r.url.startswith(('http:','https:')) and not r.url.startswith(base+'/') else None)
    try:
        for _ in range(150):
            try:api('/app/api/worlds');break
            except OSError:time.sleep(.1)
        api('/app/api/settings',dict(mode='mock',check_updates=False))
        world=api('/app/api/worlds',dict(name='Город концертов',seed=opt.seed,residents=160,open=False))['id'];endpoint=f'/app/api/worlds/{world}/concert160'
        view=lambda a:api(endpoint,dict(type='view',actor=a));groups=collections.defaultdict(list)
        for person in view(1)['people']:groups[person['city'],person['district']].append(person['id'])
        host,artist,buyer=max(groups.values(),key=len)[:3]
        pg.goto(base+'/menu/#worlds');entry=pg.get_by_role('button',name='Афиша',exact=True);entry.focus();pg.keyboard.press('Enter')
        pg.wait_for_url('**/concert160.html?world=*');pg.get_by_text('Афиша выключена. Просмотр ничего не меняет.').wait_for()
        assert pg.locator('#actor').input_value()=='0' and pg.locator('#god').is_disabled()
        draft_marker='Неоконченный черновик организатора';draft_requests=[];concert_writes=[]
        def watch_body(r):
            if r.url.endswith('/concert160') and r.method=='POST':
                body=r.post_data_json
                if body.get('type')=='act':concert_writes.append(body)
                if draft_marker in json.dumps(body,ensure_ascii=False):draft_requests.append(body)
        pg.on('request',watch_body)
        pg.screenshot(path=str(opt.out/'observer-off.jpg'),type='jpeg',quality=72,full_page=True)
        def updated(fn):
            with pg.expect_response(lambda r:r.url.endswith('/concert160') and '"type":"view"' in (r.request.post_data or '')) as result:fn()
            assert result.value.ok;v=result.value.json();pg.wait_for_function("!document.querySelector('#status').textContent.includes('Загружаем')");return v
        def role(a):
            if pg.locator('#actor').input_value()!=str(a):
                updated(lambda:pg.locator('#actor').select_option(str(a)));assert not pg.locator('#god').is_checked()
            pg.locator('#god').check()
        def click(s):return updated(lambda:pg.get_by_role('button',name=s,exact=True).click())
        role(host);click('Включить афишу');pg.get_by_text('Пока нет концертов.').wait_for()
        pg.get_by_text('Опубликовать концерт',exact=True).click();f=pg.locator('#create')
        for key,val in [('title','Малый зал: первый вечер'),('venue','Зал района'),('start','240'),('minutes','40'),('capacity','1'),('price_minor','1001')]:f.locator('[name='+key+']').fill(val)
        f.locator('[name=artist]').select_option(str(artist));assert len(click('Опубликовать')['concerts'])==1
        assert not f.is_visible() and f.locator('[name=title]').input_value()==''
        pg.get_by_text('Опубликовать концерт',exact=True).click();f.locator('[name=title]').fill(draft_marker)
        role(artist);assert not f.is_visible() and f.locator('[name=title]').input_value()==''
        assert click('Подтвердить выступление')['concerts'][0]['confirmed'];role(buyer);assert click('Купить билет')['concerts'][0]['own']['seat']=='registered';assert click('Запланировать посещение')['concerts'][0]['own']['seat']=='planned'
        for width in (390,768,1440):
            pg.set_viewport_size({'width':width,'height':900});assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth+1');pg.screenshot(path=str(opt.out/f'concert-{width}.jpg'),type='jpeg',quality=72,full_page=True)
        api(f'/app/api/worlds/{world}/open',{});current=view(buyer)
        try:api(endpoint,dict(type='act',actor=buyer,world_id=current['world_id'],expected_revision=current['revision'],expected_now=current['now'],request_id='open-save',op=dict(kind='return',concert=1)));raise AssertionError('write to open save')
        except urllib.error.HTTPError as e:assert e.code==409
        api('/api/run',dict(days=1));api('/app/api/world/close',{});v=click('Обновить');assert v['concerts'][0]['own']['seat']=='attended',v['concerts']
        pg.screenshot(path=str(opt.out/'attended-desktop.jpg'),type='jpeg',quality=72,full_page=True)
        pg.reload();pg.get_by_role('heading',name='Малый зал: первый вечер').wait_for();pg.get_by_role('link',name='← Миры').click();entry.wait_for()
        for full in [False,True]:
            opts=dict(world=world)
            if full:opts['include_db']=True
            url=api('/app/api/export',opts)['url']
            with urllib.request.urlopen(base+url,timeout=60) as resp,zipfile.ZipFile(io.BytesIO(resp.read())) as archive:
                assert ('world/world.db' in archive.namelist())==full
        # Regression from a separate auditor: after changing profile to the first
        # resident, submit an untouched default, not a hand-selected performer.
        people=view(0)['people'];first=people[0];fid=first['id'];locals_=[p for p in people if p['id']!=fid and p['city']==first['city']]
        assert locals_;preferred=next((p for p in locals_ if p['district']==first['district']),locals_[0])
        pg.goto(base+f'/menu/concert160.html?world={world}');pg.get_by_role('heading',name='Малый зал: первый вечер').wait_for();role(people[1]['id'])
        pg.get_by_text('Опубликовать концерт',exact=True).click();f.locator('[name=title]').fill(draft_marker);role(fid)
        assert not f.is_visible() and f.locator('[name=title]').input_value()==''
        pg.get_by_text('Опубликовать концерт',exact=True).click();sel=f.locator('[name=artist]')
        assert int(sel.input_value())==preferred['id'] and {int(x) for x in sel.locator('option').evaluate_all('(xs)=>xs.map(x=>x.value)')}=={p['id'] for p in locals_}
        f.locator('[name=title]').fill('Публикация без ручного выбора исполнителя');f.locator('[name=venue]').fill('Районная сцена')
        posted=click('Опубликовать')['concerts'][-1];assert posted['host']==fid and posted['artist']==preferred['id'] and posted['city']==first['city']
        # Genuine 5-resident city-isolation case: no fabricated response or DOM.
        lonely=None
        for small_seed in (160850,160851,160852,160853,160854):
            small=api('/app/api/worlds',dict(name='Малая афиша',seed=small_seed,residents=5,open=False))['id'];ep=f'/app/api/worlds/{small}/concert160'
            small_people=api(ep,dict(type='view',actor=0))['people'];counts=collections.Counter(p['city'] for p in small_people)
            lonely=next((p for p in small_people if counts[p['city']]==1),None)
            if lonely:break
        assert lonely, 'fixture has no real singleton city'
        pg.goto(base+f'/menu/concert160.html?world={small}');pg.get_by_text('Афиша выключена. Просмотр ничего не меняет.').wait_for();role(lonely['id']);click('Включить афишу')
        pg.get_by_text('Опубликовать концерт',exact=True).click();assert sel.is_disabled() and sel.input_value()=='' and f.get_by_role('button',name='Опубликовать').is_disabled()
        assert sel.locator('option').all_text_contents()==['Нет другого исполнителя в этом городе']
        f.locator('[name=title]').fill('Нет исполнителя');f.locator('[name=venue]').fill('Пустой зал');writes_before=len(concert_writes)
        f.evaluate('(form)=>form.requestSubmit()');pg.get_by_text('Для публикации нужен другой житель из города организатора.').wait_for()
        assert len(concert_writes)==writes_before and not api(ep,dict(type='view',actor=0))['concerts']
        assert not draft_requests,draft_requests
        assert not errors and not external,(errors,external);print(json.dumps(dict(seed=opt.seed,widths=[390,768,1440],ticket=v['concerts'][0]['own'],errors=errors,external=external,guard=409,default_db_export=False,explicit_db_export=True,stale_publish_draft=False,foreign_draft_requests=len(draft_requests),first_actor=fid,default_artist=posted['artist'],artist_default_city=posted['city'],singleton_seed=small_seed,singleton_actor=lonely['id'],blocked_empty_artist=True),ensure_ascii=False))
    finally:
        browser.close();proc.terminate()
        try:proc.wait(5)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
