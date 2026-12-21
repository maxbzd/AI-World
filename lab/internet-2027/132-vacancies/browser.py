"""Chromium through the real R6 menu and Rust service. No mocked network or real accounts.
The native fixture supplies three explicitly funded companies and advances game time only.
"""
import argparse,json,os,socket,subprocess,tempfile,time,urllib.error,urllib.request,zipfile
from pathlib import Path
from contextlib import ExitStack
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser();p.add_argument('app',type=Path);p.add_argument('fixture',type=Path);p.add_argument('out',type=Path);p.add_argument('--chromium',default='/usr/bin/chromium');args=p.parse_args()
root=Path(__file__).resolve().parents[3];args.out.mkdir(parents=True,exist_ok=True)
def request(path,body=None):
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json','X-AIWorld':'1'} if body is not None else {})
    with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)
def native(operation,db,*extra):
    return json.loads(subprocess.run([str(args.fixture.resolve()),operation,str(db),*map(str,extra)],cwd=root,capture_output=True,text=True,check=True,timeout=90).stdout)
with tempfile.TemporaryDirectory(prefix='local-vacancy132-ui-') as temp, sync_playwright() as playwright, ExitStack() as cleanup:
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base='http://127.0.0.1:'+str(port);profile=Path(temp)/'profile'
    process=subprocess.Popen([str(args.app.resolve()),'--session-settings','--no-browser','--data',str(profile),'--port',str(port)],cwd=root,env=dict(os.environ,AIWORLD_HOME=str(root)),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def stop_fixture_app():
        if process.poll() is not None: return
        process.terminate()
        try: process.wait(timeout=10)
        except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=10)
    # If the system launcher is a broken wrapper, tear down the already running mock app too.
    cleanup.callback(stop_fixture_app)
    browser=playwright.chromium.launch(executable_path=args.chromium,headless=True,args=['--disable-gpu']);cleanup.callback(browser.close);page=browser.new_page(viewport={'width':1100,'height':850});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_default_timeout(15000);page.set_default_navigation_timeout(45000)
    try:
        for _ in range(120):
            try:request('/app/api/worlds');break
            except OSError:time.sleep(.15)
        request('/app/api/settings',{'mode':'mock','check_updates':False})
        world=request('/app/api/worlds',{'name':'132 · Вакансии','seed':132051,'residents':24,'open':False})['id'];db=profile/'worlds'/world/'world.db'
        setup=native('populate',db);owner=setup['ids'][1];owners=setup['ids'][:3];city=next(c['city'] for c in setup['companies'] if c['owner']==owner)
        adults={p['id'] for p in request('/app/api/worlds/'+world+'/vacancies',{'type':'status'})['people']};profiles=native('snapshot',db)['residents']
        person=next(p['id'] for p in profiles if p['id'] in adults and p['id'] not in owners and p['city']!=city)
        visitor=next(i for i in sorted(adults) if i not in owners and i!=person)
        cv='Резюме: проверяю городские макеты'
        page.goto(base+'/menu/#worlds');page.get_by_role('button',name='Биржа вакансий').click();page.wait_for_url('**/menu/vacancies.html?world=*')
        page.get_by_role('button',name='Включить опыт').click();page.locator('#desk').wait_for()
        def fresh():page.wait_for_function("!document.querySelector('#desk').hidden&&!document.querySelector('#desk').inert && document.querySelector('#msg').textContent!=='Загрузка…'")
        def actor(i):
            sel=page.locator('#actor')
            if sel.input_value()!=str(i):
                with page.expect_response(lambda r:r.url.endswith('/vacancies') and '"type":"view"' in (r.request.post_data or '')):sel.select_option(str(i))
            fresh()
        def action(button):
            with page.expect_response(lambda r:r.url.endswith('/vacancies') and '"type":"act"' in (r.request.post_data or '')) as observed:button.click()
            assert observed.value.ok,observed.value.text();event=observed.value.json()['event']
            page.wait_for_function("n=>document.querySelector('#msg').textContent.includes('Записано событие №'+n)",arg=event);fresh();return event
        actor(owner)
        with page.expect_response(lambda r:r.url.endswith('/vacancies') and '"type":"view"' in (r.request.post_data or '')):page.locator('#site').select_option('indeed')
        fresh();page.locator('#title').fill('Удалённый конструктор');page.locator('#duties').fill('Проверять макеты общественных зданий');page.locator('#mode').select_option('remote');page.locator('#wage').fill('2500000');post=action(page.locator('#post'))
        assert not page.locator('#title').input_value()
        secret='Неопубликованный черновик работодателя';transmitted_drafts=[]
        page.on('request',lambda r:transmitted_drafts.append(r.method) if secret in (r.post_data or '') else None)
        page.locator('#title').fill(secret)
        page.locator('#site').select_option('linked_in');fresh();assert not page.locator('#title').input_value()
        page.locator('#site').select_option('indeed');fresh();assert page.locator('#title').input_value()==secret
        actor(person)
        assert not page.locator('#title').input_value() and not page.locator('#duties').input_value() and page.locator('#post').is_disabled()
        assert not page.locator('#cv').input_value()
        # Simulate a second owner console, not a mocked response. Use the true R6 endpoint
        # between rendering and submitting the first tab; the draft must not overwrite newer data.
        endpoint='/app/api/worlds/'+world+'/vacancies';stamp=request(endpoint,{'type':'status'})
        second=request(endpoint,{'type':'act','request':{'scope':stamp['scope'],'revision':stamp['revision'],'id':'second.console','actor':visitor,'op':{'type':'resume','summary':'Отдельный закрытый черновик','automatic':False}}})
        page.locator('#cv').fill(cv)
        with page.expect_response(lambda r:r.url.endswith('/vacancies') and '"type":"act"' in (r.request.post_data or '')) as stale:page.locator('#save').click()
        assert not stale.value.ok
        page.locator('#msg.warn').wait_for();assert 'ревизия' in page.locator('#msg').inner_text()
        assert request(endpoint,{'type':'status'})['revision']==second['revision'] and not page.locator('#cv').input_value()
        page.locator('#cv').fill(cv);resume=action(page.locator('#save'));applied=action(page.get_by_role('button',name='Откликнуться'))
        assert not page.get_by_role('button',name='Откликнуться').count()
        actor(visitor);assert cv not in page.locator('body').inner_text() and page.locator('#cv').input_value()=='Отдельный закрытый черновик'
        actor(owner);page.get_by_text(cv,exact=False).last.wait_for();assert page.locator('#title').input_value()==secret
        meeting=action(page.get_by_role('button',name='Собеседование',exact=True))
        assert not page.get_by_role('button',name='Предложить договор').count()
        native('advance',db,45);page.locator('#refresh').click();page.get_by_role('button',name='Предложить договор').wait_for()
        offer=action(page.get_by_role('button',name='Предложить договор'))
        actor(person);page.get_by_role('button',name='Подписать договор').wait_for()
        for width in (390,768,1440):
            page.set_viewport_size({'width':width,'height':920});assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            if width in (390,1440):
                page.locator('#apps').scroll_into_view_if_needed()
                page.screenshot(path=str(args.out/f'offer-{width}.jpg'),type='jpeg',quality=61)
        signed=action(page.get_by_role('button',name='Подписать договор'));page.locator('#apps .row').filter(has_text=' · Подписан · ').last.wait_for()
        who=next(r for r in native('snapshot',db)['residents'] if r['id']==person)
        company=next(c for c in setup['companies'] if c['owner']==owner)
        assert who['employer']==company['id'] and who['wage']==2500000 and who['city']!=company['city']
        page.reload();page.locator('#desk').wait_for();actor(person)
        if page.locator('#site').input_value()!='indeed':page.locator('#site').select_option('indeed')
        page.locator('#apps .row').filter(has_text=' · Подписан · ').last.wait_for()
        actor(owner);assert cv not in page.locator('body').inner_text() and not page.locator('#cv').input_value()
        page.get_by_role('link',name='← Мои миры').focus();page.keyboard.press('Enter');page.get_by_role('button',name='Биржа вакансий').wait_for()
        page.locator('[data-id="'+world+'"] [data-a=export]').click();page.locator('#ex-db').wait_for()
        assert not page.locator('#ex-db').is_checked()
        for payload,wants_raw in (({},False),({'include_db':True},True)):
            info=request('/app/api/export',{'world':world,**payload})
            with zipfile.ZipFile(info['path']) as z:
                assert ('world/world.db' in z.namelist())==wants_raw
                if not wants_raw:assert all(cv.encode() not in z.read(k) for k in z.namelist())
        request('/app/api/worlds/'+world+'/open',{})
        response=request('/api/events?after='+str(resume-1)+'&limit=1')
        assert cv not in json.dumps(response,ensure_ascii=False) and response['events'][0]['kind']=='private_record'
        for key in ('actor','id','scope','op','terms','record','summary'):assert key not in response['events'][0]['payload']
        try:request('/app/api/worlds/'+world+'/vacancies',{'type':'disable'})
        except urllib.error.HTTPError as err:assert err.code==409
        else:raise AssertionError('mutated an active world')
        request('/app/api/world/close',{});assert not errors,errors;assert not transmitted_drafts,transmitted_drafts
        info={'seed':132051,'real_R6_menu':True,'provider':'local mock for simulated world; real UI, HTTP, SQL and renderer','journey_receipts':dict(post=post,resume=resume,apply=applied,interview=meeting,offer=offer,sign=signed),'cross_city_remote':True,'widths':[390,768,1440],'closed_CV_denied_recruiter':True,'redacted_spectator':True,'private_export_opt_in':True,'unsent_job_draft_scoped_by_actor_and_site':True,'stale_submit_rejected':True,'active_world_mutation_rejected':True,'keyboard_return':True,'reload':True,'page_errors':errors}
        (args.out/'desktop.json').write_text(json.dumps(info,indent=2)+'\n');print(json.dumps(info))
    except Exception:
        print('last page:',page.url,'errors:',errors,'body:',page.locator('body').inner_text()[:1800],file=__import__('sys').stderr);raise

