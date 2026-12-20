"""Real localhost Desktop + Chromium in a disposable session; no remote service and no fake API."""
import argparse, json, os, socket, subprocess, tempfile, time, urllib.request, wave, zipfile
from pathlib import Path
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser();p.add_argument('app',type=Path);p.add_argument('out',type=Path);p.add_argument('--chromium',default='/usr/bin/chromium');args=p.parse_args();root=Path(__file__).resolve().parents[3];args.out.mkdir(parents=True,exist_ok=True)
def request(path,body=None):
    h={} if body is None else {'Content-Type':'application/json','X-AIWorld':'1'}
    try:
        with urllib.request.urlopen(urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=h),timeout=15) as res:return json.load(res)
    except urllib.error.HTTPError as e:raise RuntimeError((path,e.code,e.read().decode())) from e
with tempfile.TemporaryDirectory(prefix='net117-ui-') as tmp, sync_playwright() as pw:
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base='http://127.0.0.1:'+str(port);profile=Path(tmp)/'worlds';errors=[]
    app=subprocess.Popen([str(args.app.resolve()),'--session-settings','--no-browser','--data',str(profile),'--port',str(port)],cwd=root,env=dict(os.environ,AIWORLD_HOME=str(root)),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    browser=pw.chromium.launch(executable_path=args.chromium,headless=True,args=['--disable-gpu']);ctx=browser.new_context(viewport={'width':768,'height':950});page=ctx.new_page();page.set_default_timeout(12000);page.set_default_navigation_timeout(45000)
    page.on('pageerror',lambda e:errors.append(str(e)))
    try:
        for _ in range(100):
            try:request('/app/api/worlds');break
            except OSError:time.sleep(.1)
        # Use the product's normal API only for the seed setup; the rest is operated in the real menu.
        request('/app/api/settings',{'mode':'mock','check_updates':False})
        world=request('/app/api/worlds',{'name':'117 · Наблюдение','seed':117055,'residents':12,'open':False})['id']
        page.goto(base+'/menu/#worlds');entry=page.get_by_role('button',name='Переписка · опыт');entry.wait_for()
        page.screenshot(path=str(args.out/'worlds-entry.jpg'),type='jpeg',quality=68)
        entry.click(timeout=45000);page.wait_for_url('**/menu/messenger117.html?world=*');page.get_by_role('button',name='Включить опыт').click()
        page.get_by_text('Житель ещё не подключён',exact=False).wait_for()
        page.locator('#actions summary').click()
        def apply(tp,**fields):
            page.locator('#op').select_option(tp)
            for k,val in fields.items():
                fld=page.locator('#'+k)
                if k in ('room','kind'):fld.select_option(val)
                else:fld.fill(str(val))
            with page.expect_response(lambda r:'/messenger117' in r.url and 'application/json' in r.request.headers.get('content-type','') and '"type":"act"' in (r.request.post_data or '')) as pending:page.locator('#apply').click()
            assert pending.value.ok,pending.value.text();event=pending.value.json()['event_id'];page.wait_for_function("id=>document.querySelector('#notice').textContent.includes('Принято · событие №'+id)",arg=event)
            return event
        def actor(i):
            f=page.locator('#actor');f.fill(str(i));f.press('Tab');page.wait_for_function("document.querySelector('#notice').textContent.includes('просмотр без отметки')")
        apply('enrol');actor(2);apply('enrol');actor(1);invite=apply('request_contact',person=2);actor(2);consent=page.get_by_role('button',name='Принять',exact=True);consent.wait_for()
        page.screenshot(path=str(args.out/'pending-consent.jpg'),type='jpeg',quality=68,full_page=True)
        consent.click();page.wait_for_function("document.querySelector('#notice').textContent.includes('Принято · событие №')")
        actor(1);msg=apply('send',room='direct',person=2,kind='text',text='Встреча в городской библиотеке')
        page.get_by_text('Доставлено',exact=True).first.wait_for()
        actor(2);page.get_by_text('Встреча в городской библиотеке',exact=True).wait_for()
        # Merely opening the owner's view does not acknowledge the resident's message.
        actor(1);page.get_by_text('Доставлено',exact=True).first.wait_for();actor(2)
        page.get_by_role('button',name='Отметить прочитанным').click();page.wait_for_function("document.querySelector('#notice').textContent.includes('Принято · событие №')")
        actor(1);page.get_by_text('Прочитано',exact=True).first.wait_for()
        # A synthetically generated short WAV: no microphone, accounts or external upload.
        sample=Path(tmp)/'synthetic.wav'
        with wave.open(str(sample),'wb') as out:out.setparams((1,1,8000,0,'NONE','NONE'));out.writeframes(bytes([128,150,160,145,128,105,94,110])*100)
        page.locator('#op').select_option('send');page.locator('#kind').select_option('voice');page.locator('#voice').set_input_files(str(sample));page.locator('#apply').click();page.get_by_role('button',name='Воспроизвести заметку').wait_for()
        page.get_by_role('button',name='Воспроизвести заметку').click()
        for width in (390,768,1440):
            page.set_viewport_size({'width':width,'height':950});page.locator('#notice').wait_for()
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1')
            assert page.evaluate("""() => { const outer=document.querySelector('#actions').getBoundingClientRect();const el=document.querySelector('#voice').getBoundingClientRect();return el.left>=outer.left && el.right<=outer.right; }""")
            page.screenshot(path=str(args.out/f'messenger-{width}.jpg'),type='jpeg',quality=72,full_page=True)
        page.reload();page.get_by_text('Прочитано',exact=True).wait_for()
        # Old view is removed immediately, before the next response.
        page.locator('#actor').fill('99999');assert not page.get_by_text('Встреча в городской библиотеке',exact=True).count();page.locator('#actor').press('Tab');page.locator('#notice.error').wait_for()
        actor(1);page.get_by_role('button',name='Выключить опыт').click();page.get_by_role('button',name='Включить опыт').wait_for()
        page.get_by_role('link',name='← Мои миры').focus();page.keyboard.press('Enter');page.get_by_role('button',name='Переписка · опыт').wait_for()
        assert request('/app/api/worlds/'+world+'/open',{}).get('ok',True)
        # The actual spectator API must skip a wholly private page while advancing its cursor.
        private_page=request('/api/events?after='+str(msg-1)+'&limit=1')
        assert private_page['events']==[] and private_page['last_seq']==msg,private_page
        public=request('/api/events?after=0&limit=500')
        assert 'Встреча в городской библиотеке' not in json.dumps(public,ensure_ascii=False)
        assert all(x['kind']!='messenger117' for x in public['events'])
        request('/app/api/world/close',{})
        # Desktop duplication is distinct from the CLI fork transport.
        old=request('/app/api/worlds/'+world+'/messenger117',{'type':'status'})['world_id']
        fresh=request('/app/api/worlds/'+world+'/duplicate',{'name':'Copy','reseed':False})['id']
        assert request('/app/api/worlds/'+fresh+'/messenger117',{'type':'status'})['world_id']!=old
        page.goto(base+'/menu/#worlds')
        page.locator('[data-id="'+world+'"] button[data-a=export]').click()
        page.locator('#ex-db').wait_for()
        assert not page.locator('#ex-db').is_checked()
        with page.expect_response(lambda res:res.url.endswith('/app/api/export') and res.request.method=='POST') as saved:
            page.locator('#ex-go').click()
        assert saved.value.ok,saved.value.text()
        report=saved.value.json()
        with zipfile.ZipFile(report['path']) as archive:
            assert 'world/world.db' not in archive.namelist()
            assert all('Встреча в городской библиотеке'.encode() not in archive.read(k) for k in archive.namelist())
        # Omitting the flag through the normal API must also omit the raw world;
        # a trusted owner can still choose a full local backup explicitly.
        for explicit,raw in (({},False),({'include_db':True},True)):
            result=request('/app/api/export',{'world':world,**explicit})
            with zipfile.ZipFile(result['path']) as archive:
                assert ('world/world.db' in archive.namelist())==raw
        assert not errors,errors
        print(json.dumps({'real_app':True,'seed':117055,'input_fixture':'desktop create world; all messenger actions from product menus','invitation_seq':invite,'message_seq':msg,'widths':[390,768,1440],'reload':True,'status':'delivered then explicit read','voice_play_click':True,'stale_view_cleared':True,'keyboard_return':True,'desktop_fork_scope':True,'private_cursor':private_page['last_seq'],'filtered_export':True,'page_errors':errors}))
    except Exception:
        # Capture only the disposable synthetic test page for local diagnosis.
        print('page:',page.url,'errors:',errors,'body:',page.locator('body').inner_text()[:1400],file=__import__('sys').stderr)
        raise
    finally:
        ctx.close();browser.close();app.terminate();app.wait(10)

