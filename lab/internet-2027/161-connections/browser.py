"""A real user path through R6 and Chromium; no intercepted calls or mock pages."""
import argparse, io, json, os, socket, sqlite3, subprocess, tempfile, time, urllib.request, zipfile
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('app',type=Path);p.add_argument('out',type=Path);p.add_argument('--seed',type=int,default=161013);opt=p.parse_args()
opt.out.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='net161-ui-') as tmp,sync_playwright() as pw:
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    base='http://127.0.0.1:'+str(port)
    def get(path,obj=None,binary=False):
        r=urllib.request.Request(base+path,data=None if obj is None else json.dumps(obj).encode(),headers={'Content-Type':'application/json','X-AIWorld':'1'})
        with urllib.request.urlopen(r,timeout=25) as res: return res.read() if binary else json.load(res)
    process=subprocess.Popen([str(opt.app.resolve()),'--session-settings','--no-browser','--data',tmp,'--port',str(port)],env=dict(os.environ,AIWORLD_HOME=str(root)),cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for attempt in range(160):
            try:get('/app/api/worlds');break
            except OSError:time.sleep(.15)
        get('/app/api/settings',{'mode':'mock','check_updates':False})
        world=get('/app/api/worlds',{'name':'Лаборатория знакомств','seed':opt.seed,'residents':16,'open':False})['id']
        route='/app/api/worlds/'+world+'/connections161'
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--disable-gpu'])
        page=browser.new_page(viewport={'width':768,'height':950});page.set_default_timeout(15000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def waiting():page.wait_for_function("!document.getElementById('switch').disabled && !document.getElementById('actor').disabled && document.getElementById('msg').innerText!=='Загрузка…'")
        def choose(who):page.locator('#actor').select_option(str(who));waiting()
        def click(name,label=None):
            loc=(page.locator('article').filter(has=page.get_by_role('heading',name=label,exact=True)) if label else page).get_by_role('button',name=name,exact=True)
            with page.expect_response(lambda r:r.url.endswith(route) and '"kind":"apply"' in (r.request.post_data or '')) as res:loc.click()
            assert res.value.ok,(name,res.value.text());waiting();return res.value.json()
        page.goto(base+'/menu/#worlds');page.locator('details.extras > summary').first.click();page.get_by_role('button',name='Круг знакомств',exact=True).focus();page.keyboard.press('Enter')
        page.wait_for_url('**/connections161.html?id=*');waiting();assert not page.locator('#desk').is_visible()
        click('Включить эксперимент')
        actors=get(route,{'kind':'status'})['actors']
        # Choose two people in the same synthetic city for a physical trip.
        # This test fixture lookup is not part of the app or any public card.
        db=next(Path(tmp).glob('**/'+world+'/world.db'))
        with sqlite3.connect(db) as c:
            people={r['id']:r.get('city') or 'kyiv' for (raw,) in c.execute("select payload from events where kind='born'") for r in [json.loads(raw)]}
        a,b=next((a,b) for j,a in enumerate(actors) for b in actors[j+1:] if people[a['id']]==people[b['id']])
        for x in (a,b):choose(x['id']);click('Искать друзей')
        choose(a['id']);click('Отметить интерес',b['name']);choose(b['id'])
        assert page.get_by_text('Новая карточка',exact=True).is_visible()
        click('Отметить интерес',a['name']);click('Пригласить',a['name']);choose(a['id'])
        assert page.get_by_role('button',name='Принять приглашение и пойти').is_visible()
        for width in (390,768,1440):
            page.set_viewport_size({'width':width,'height':900})
            assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"),width
            page.screenshot(path=str(opt.out/('r6-'+str(width)+'.jpg')),quality=66,type='jpeg',full_page=True)
        r=click('Принять приглашение и пойти',b['name']);m=r['meeting'];assert m['minutes'] in (75,120,145,190)
        assert str(m['minutes']) in page.locator('#msg').inner_text()
        page.screenshot(path=str(opt.out/'r6-native-receipt.jpg'),quality=66,type='jpeg',full_page=True)
        with sqlite3.connect(db) as c:
            real=json.loads(c.execute("select payload from events where kind='action_resolved' order by seq desc limit 1").fetchone()[0])
            assert real['actions'][0]['primitive']['kind']=='meet' and real['actions'][0]['minutes']==m['minutes']
        click('Заблокировать везде',b['name']);page.reload();waiting();choose(b['id'])
        assert not page.locator('article').count();assert not page.get_by_role('button',name='Принять приглашение и пойти').count()
        page.get_by_role('link',name='← Мои миры').click();page.wait_for_url('**/#worlds')
        get('/app/api/worlds/'+world+'/open',{});h=get(route,{'kind':'status'});r={**{k:h[k] for k in ('head','rev','scope','minute')},'actor':0,'id':'live-check','service':'tinder','act':{'kind':'switch','on':False}}
        try:get(route,{'kind':'apply','request':r});raise AssertionError('active world accepted write')
        except urllib.error.HTTPError as e:assert e.code==409,e.code
        exp=get('/app/api/export',{'world':world,'full_calls':False})
        path=exp.get('url') or '/downloads/'+exp['file']
        with zipfile.ZipFile(io.BytesIO(get(path,binary=True))) as z:
            assert 'world/world.db' not in z.namelist()
            for n in z.namelist():
                if not n.endswith(('.json','.txt','.csv','.jsonl')):continue
                data=z.read(n);assert b'connections161.v1' not in data and b'manual-' not in data,n
        assert not errors,errors
        print(json.dumps({'seed':opt.seed,'widths':[390,768,1440],'actual_ui':'menu / both private choices / invitation / block / reload / menu','native_receipt':m,'active_write_status':409,'default_export_db':False,'page_errors':errors},ensure_ascii=False))
        browser.close()
    finally:
        process.terminate()
        try:process.wait(8)
        except subprocess.TimeoutExpired:process.kill();process.wait()
