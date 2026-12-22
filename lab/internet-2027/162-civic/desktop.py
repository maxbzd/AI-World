"""Actual local desktop HTTP/Chromium path. No external service and no private profile."""
import argparse, concurrent.futures, json, math, os, pathlib, socket, sqlite3, subprocess, tempfile, time, urllib.request, urllib.error, uuid
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser()
p.add_argument('--app',type=pathlib.Path,required=True);p.add_argument('--out',type=pathlib.Path,required=True);p.add_argument('--seed',type=int,default=16201)
args=p.parse_args();root=pathlib.Path(__file__).resolve().parents[3];args.out.mkdir(exist_ok=True,parents=True)
env=dict(os.environ, AIWORLD_HOME=str(root),AIWORLD_MIND='mock',AIWORLD_CIVIC='1')
with tempfile.TemporaryDirectory(prefix='civic162-profile-') as profile, sync_playwright() as pw:
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}';app=args.app.resolve();proc=None;lat=[];samples={};rss=[];results={}
    def record(kind,ms):samples.setdefault(kind,[]).append(ms)
    def memory():
        if proc is None:return
        f=pathlib.Path(f'/proc/{proc.pid}/status')
        if f.exists():
            for line in f.read_text().splitlines():
                if line.startswith('VmHWM:'):rss.append(int(line.split()[1]))
    def sqlite_size(w):
        db=pathlib.Path(profile)/'worlds'/w/'world.db'
        with sqlite3.connect(f'file:{db}?mode=ro',uri=True) as cx:
            return cx.execute('pragma page_count').fetchone()[0]*cx.execute('pragma page_size').fetchone()[0]
    def summaries():return {k:{'n':len(v),'p50_ms':round(sorted(v)[(len(v)-1)//2],3),'p95_ms':round(sorted(v)[max(0,math.ceil(.95*len(v))-1)],3)} for k,v in samples.items() if v}
    def api(path,body=None,actor=None,expected=200):
        headers={'Content-Type':'application/json','X-AIWorld':'1'}
        if actor is not None: headers.update({'X-Civic-Actor':str(actor),'X-Civic-Role':'institution' if actor==0 else 'resident'})
        req=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers);start=time.perf_counter()
        try:
            with urllib.request.urlopen(req,timeout=50) as res:status=res.status; val=json.load(res)
        except urllib.error.HTTPError as err:status=err.code;val=json.load(err)
        assert status==expected,(path,expected,status,val);lat.append((time.perf_counter()-start)*1000);record(("GET " if body is None else "POST ")+path.split("?")[0],lat[-1]);return val
    def launch(on=True):
        global proc
        proc=subprocess.Popen([str(app),'--data',profile,'--port',str(port),'--no-browser','--session-settings'],env=dict(env,AIWORLD_CIVIC=str(int(on))),cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(200):
            if proc.poll() is not None: raise RuntimeError('desktop exited: '+str(proc.returncode))
            try:
                api('/app/api/worlds');api('/app/api/settings',dict(mode='mock',check_updates=False));return
            except OSError:time.sleep(.05)
        raise TimeoutError('desktop did not start')
    def stop():
        global proc
        if proc:
            memory();proc.terminate();proc.wait(10);proc=None
    def view():return api('/api/civic')
    def req(v,actor,kind,service='tool_library',**args):return dict(world_id=v['world_id'],request_id=str(uuid.uuid4()),expected_revision=v['revision'],expected_minute=v['now_minute'],actor=actor,service=service,action=dict(kind=kind,**args))
    def send(q,expected=200):return api('/api/civic',q,q['actor'],expected)
    def op(a,kind,service='tool_library',**kw):return send(req(view(),a,kind,service,**kw))
    def desk(a):return api('/api/civic/desk',dict(world_id=wid,actor=a),a)['desk']
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM','/usr/bin/chromium'),args=['--disable-gpu','--disable-dev-shm-usage'])
    pg=browser.new_page(viewport={'width':768,'height':900},reduced_motion='reduce');external=[];errors=[]
    pg.on('request',lambda r:external.append(r.url) if r.url.startswith(('https:','http:')) and not r.url.startswith(base+'/') else None)
    pg.on('pageerror',lambda x:errors.append(str(x)))
    try:
        launch();api('/app/api/settings',dict(mode='mock',check_updates=False))
        created=api('/app/api/worlds',dict(seed=args.seed,name='Мастерские · игровой контроль',residents=18,open=True));wid=created['id'];assert created['opened'],created
        v=view();a,b,c=[r['id'] for r in v['actors'][:3]];at=v['services'][0]['slots'][0]['minute'];initial=v['revision'];initial_db=sqlite_size(wid)
        pg.goto(base+'/#/world');entry=pg.get_by_role('link',name='Городской портал');entry.focus();pg.keyboard.press('Enter')
        pg.wait_for_url('**/civic.html');pg.locator('#portal').wait_for();assert view()['revision']==initial
        assert pg.get_by_text('обычный экспорт мира включает базу',exact=False).is_visible()
        pg.get_by_role('button',name='Войти в режим Бога',exact=True).click();pg.locator('#desk').wait_for();assert pg.locator('#actor').input_value()==str(a)
        def click(name):pg.get_by_role('button',name=name,exact=True).click()
        def commit(name):
            click(name);pg.locator('#terms').wait_for();started=time.perf_counter()
            with pg.expect_response(lambda r:r.url==base+'/api/civic' and r.request.method=='POST') as resp:click('Подтвердить')
            assert resp.value.ok,resp.value.text();pg.wait_for_function("!document.querySelector('#confirm').disabled && !document.querySelector('#portal').hidden")
            record("UI "+name,(time.perf_counter()-started)*1000);return resp.value.json()
        t=commit('Через сайт')['ticket'];assert commit('Лично в учреждении')['ticket']==t
        assert len(desk(a))==1 and desk(a)[0]['date'] and view()['revision']==initial+2
        shot=args.out/'390-confirm.jpg';pg.set_viewport_size({'width':390,'height':850});click('Предложить дополнительные места');pg.locator('#confirm').focus()
        assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), pg.evaluate("[innerWidth,document.documentElement.scrollWidth,Array.from(document.querySelectorAll('body *')).filter(x=>x.getBoundingClientRect().right>innerWidth+1).map(x=>[x.tagName,x.id,Math.round(x.getBoundingClientRect().right)]).slice(0,12)]");pg.screenshot(path=str(shot),type='jpeg',quality=76,full_page=True);click('Отмена')
        assert view()['revision']==initial+2
        # A competing pair of commands has identical terms. Only one can get the standby place.
        v=view();qs=[req(v,i,'apply',slot=at,channel='in_person') for i in [b,c]]
        def race(q):
            try:return send(q)
            except AssertionError as err:
                assert '409' in str(err),err
                return None
        with concurrent.futures.ThreadPoolExecutor(2) as ex:raceout=list(ex.map(race,qs))
        assert sum(x is not None for x in raceout)==1;idx=next(i for i,x in enumerate(raceout) if x);winner=[b,c][idx];loser=[b,c][1-idx]
        assert desk(winner)[0]['status']=='waiting';assert 'заполнены' in send(req(view(),loser,'apply',slot=at,channel='portal'),409)['error']
        # Keep a real confirmation open while a second operator changes the world.
        with pg.expect_response(lambda r:r.url==base+'/api/civic/desk') as refresh_request:click('Обновить')
        assert refresh_request.value.ok;pg.locator('#portal').wait_for();click('Предложить дополнительные места');pg.locator('#terms').wait_for()
        stale=req(view(),a,'propose');op(b,'propose');receipt_before=view()['revision']
        with pg.expect_response(lambda r:r.url==base+'/api/civic' and r.request.method=='POST') as stale_response:click('Подтвердить')
        assert stale_response.value.status==409;pg.get_by_text('Отказ: Журнал',exact=False).wait_for()
        assert view()['revision']==receipt_before and 'Журнал' in send(stale,409)['error']
        before=view();op(a,'discuss',point='accessible_venue');after=view();assert before['budget_minor']==after['budget_minor']==10000 and before['services'][0]['capacity']==after['services'][0]['capacity']==1
        fund=req(after,0,'fund');assert 'Подтвердите' in api('/api/civic',fund,None,403)['error'];accepted=send(fund);assert send(fund)['replayed']
        balance=view()['budget_minor'];assert balance==2500 and accepted['assigned_minor']==7500 and desk(winner)[0]['status']=='booked'
        op(a,'propose','repair_desk');op(b,'discuss','repair_desk',point='more_hours')
        assert 'не хватает' in send(req(view(),0,'fund','repair_desk'),409)['error']
        click('Обновить');pg.get_by_text('Решение №',exact=False).wait_for()
        pg.set_viewport_size({'width':768,'height':850});assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), pg.evaluate("[innerWidth,document.documentElement.scrollWidth,Array.from(document.querySelectorAll('body *')).filter(x=>x.getBoundingClientRect().right>innerWidth+1).map(x=>[x.tagName,x.id,Math.round(x.getBoundingClientRect().right)]).slice(0,12)]")
        pg.screenshot(path=str(args.out/'768-funded.jpg'),type='jpeg',quality=76,full_page=True)
        time_receipt=commit('Перейти ко времени приёма');assert time_receipt['arrived_at']==at and not time_receipt['attended'] and desk(a)[0]['status']=='booked'
        attendance=commit('Получить услугу лично');assert attendance['effect']=='attended' and desk(a)[0]['status']=='in_service'
        fresh=view();stop();launch();api(f'/app/api/worlds/{wid}/open',{});assert fresh==view();assert send(fund)['replayed']
        api('/api/run',{'days':1});assert desk(a)[0]['status']=='attended' and desk(winner)[0]['status']=='expired'
        stream=api('/api/events?limit=5000');evs=stream.get('events',[]) if isinstance(stream,dict) else stream
        civic=[e for e in evs if e['kind'].startswith('civic')];assert civic and all(e['subject'] is None and e['payload']=={'type':e['kind']} for e in civic)
        assert any(e['seq']==attendance['revision'] for e in civic)
        pg.set_viewport_size({'width':1440,'height':900});pg.reload();pg.locator('#portal').wait_for();click('Войти в режим Бога');pg.get_by_text('услуга оказана',exact=False).wait_for()
        pg.screenshot(path=str(args.out/'1440-attended.jpg'),type='jpeg',quality=76,full_page=True)
        pg.locator('#actor').select_option(str(winner));pg.get_by_text('время истекло без оказания услуги',exact=False).wait_for()
        assert not pg.get_by_role('button',name='Получить услугу лично',exact=True).count()
        pg.locator('#back').click();entry.wait_for()
        final_db=sqlite_size(wid);memory()
        other=api('/app/api/worlds',dict(seed=args.seed,name='Независимый мир',residents=18,open=True))['id'];assert other!=wid
        assert 'другой мир' in send(fund,409)['error'];assert view()['budget_minor']==10000
        stop();launch(False);api(f'/app/api/worlds/{wid}/open',{});api('/api/civic',expected=404);api('/api/civic',fund,0,404)
        assert not api('/api/world').get('civic_enabled');assert not external,(external,errors)
        # WebGL may be unavailable in headless Chrome; keep unrelated 3D diagnostics visible.
        results=dict(seed=args.seed,initial_revision=initial,requests=len(lat),read_write_max_ms=round(max(lat),3),total_client_errors=errors,external_requests=external,booked=t,attended=a,stood_by=winner,last_budget=balance,civic_events=len(civic),actual_visits=int(attendance['effect']=='attended'),visit_seq=attendance['revision'],visit_minute=time_receipt['arrived_at'],world_guard=409,operator_guard=403,off=404,widths=[390,768,1440],browser=browser.version,desktop_peak_rss_kib=max(rss,default=None),database_logical_bytes=[initial_db,final_db],timings={k:v for k,v in summaries().items() if k in {'GET /api/civic','POST /api/civic','POST /api/run'} or k.startswith('UI ')})
        print(json.dumps(results,ensure_ascii=False))
    finally:
        browser.close();stop()
