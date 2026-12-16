"""Real Desktop + Chromium. Disposable #107 assembly, no player profiles or external hosts."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urlparse

from playwright.sync_api import Error as BrowserError, sync_playwright

from desktop import api, client, desktop, free_port, snapshot, spawn

ADDRESS = 'circle.sim/start'
POST_ADDRESS = 'notes.sim'
DRAFT = 'Только в рабочем черновике · 102'
PIN_102 = '1dcf61eedc342431489bbd8a74a573050c7deeef'
PIN_100 = 'adbee3f6a642a713d0453d8220cc146ef2ecaa34'
PIN_92 = 'ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e'


def call(ctx, base, path, data=None, headers=None, status=200):
    options = dict(headers=headers, max_redirects=0)
    method = ctx.request.get if data is None else ctx.request.post
    if data is not None:
        options['data'] = data
    res = method(base+path, **options)
    assert res.status == status, (path,res.status,res.text()[:170])
    return res.json() if status == 200 else None


def edit(ctx, base, world, actor, page, kind, **payload):
    app = api(ctx,base)
    minute, seq = app('/api/world')['now_minutes'], app('/api/events?limit=1')['head_seq']
    action = dict(kind=kind, **({'payload':payload} if payload else {}))
    res = call(ctx,base,'/api/builder',dict(world_id=world,actor=actor,
        expected_revision=seq, expected_minute=minute,request_id=f'page101-{seq}',
        target=page,action=action),{'X-AIWorld':'1','X-Builder-Actor':str(actor)})
    assert res['accepted'] and res['event_refs']==[seq+1], res
    assert res['amount_minor']==res['cost_minutes']==0
    return res


def owner(profile, wid, seed, actor, op, kind, target=None, cost=0, **payload):
    db = profile/'worlds'/wid/'world.db'
    q = dict(op=op,world_id=wid,seed=seed,actor=actor,target=target,
             action=dict(kind=kind,payload=payload))
    receipt = json.loads(subprocess.check_output([os.environ['OWNER107'],db,json.dumps(q)]))
    assert receipt['delta_minor']==-cost, receipt
    return receipt


def page_path(wid, site, pid):
    return '/api/builder?' + urlencode(dict(world_id=wid,site_id=site,page_id=pid,version=1))


class Traveler:
    def __init__(self, ctx, base, shots, width):
        self.p = ctx.pages[0]
        self.base, self.shots, self.width = base, shots, width
        self.errors, self.requests = [], []
        self.p.set_default_timeout(8000)
        self.p.on('pageerror', lambda e:self.errors.append(str(e)))
        def fence(route):
            if route.request.url.startswith(self.base+'/'):
                route.continue_()
            else:
                self.errors.append('external request')
                route.abort()
        self.p.route('**/*',fence)
        self.p.on('request',self.observe)
        self.panel = self.p.locator('.b101')

    def observe(self, req):
        assert req.url.startswith(self.base+'/')
        u = urlparse(req.url)
        # Desktop's existing awake timer touches process liveness, not the Sim.
        if (req.method,u.path)==('POST','/app/api/heartbeat') and req.post_data is None:
            return
        if req.method!='GET' or u.path=='/api/builder':
            self.requests.append((req.method,u.path,req.post_data_json if req.method=='POST' else parse_qs(u.query)))
        if u.path=='/api/builder':
            assert req.method=='GET' and 'x-builder-actor' not in req.headers and 'x-aiworld' not in req.headers

    def action(self, name):
        return self.panel.locator('[data-b101='+name+']').first

    def goto(self, serial='1'):
        self.p.goto(self.base+'/?case='+serial+'#/browser')

    def type(self, value):
        self.action('address').fill(value)
        self.action('address').press('Enter')

    def screen(self, kind):
        self.p.locator('.b101[data-screen='+kind+']').wait_for()
        assert self.panel.evaluate('e=>e.scrollWidth<=e.clientWidth+1 && e.clientWidth<=innerWidth')
        assert self.p.evaluate('document.documentElement.scrollWidth<=innerWidth')
        self.check()

    def check(self):
        assert not self.errors, self.errors
        assert all((m,path)==('GET','/api/builder') or ((m,path)==('POST','/api/browser') and
            details['op'] in ('lookup','follow')) for m,path,details in self.requests), self.requests

    def denied(self, expected, title):
        self.panel.get_by_text(expected,exact=True).first.wait_for()
        assert not self.panel.locator('.b101-edition').count()
        assert title not in self.panel.inner_text() and DRAFT not in self.panel.inner_text()
        self.check()

    def shot(self, name):
        if self.shots:
            self.p.evaluate('document.fonts.ready')
            self.p.screenshot(path=self.shots/f'{self.width}-{name}.jpg',quality=84,animations='disabled')

    def hold_edition(self, title):
        held = []
        def hold(route):
            if not held:
                reply = route.fetch(max_redirects=0)
                assert reply.json()['data']['title']==title
                held.append((route,reply))
            else:
                route.fallback()
        pattern = '**/api/builder?*'
        self.p.route(pattern,hold)
        self.action('reload-tab').press('Enter')
        for _ in range(100):
            if held:
                break
            self.p.wait_for_timeout(30)
        route, response = held[0]
        assert not self.panel.locator('.b101-edition').count()
        def release():
            try:
                route.fulfill(response=response)
            except BrowserError:
                # The world subscription may already have cancelled the old request.
                self.panel.get_by_text('Мир изменился',exact=True).wait_for()
            finally:
                self.p.unroute(pattern,hold)
        return release


def trial(pw, tmp, seed, width, before, shots):
    data = tmp/'saves'
    profile = tmp/'chromium'
    data.mkdir()
    (data/'.synthetic107').touch()
    port = free_port()
    with desktop(data,port) as base:
        ctx = client(pw,profile,width)
        app = api(ctx,base)
        w = spawn(app,seed)
        wid = w['world_id']
        clone = app('/app/api/worlds/'+wid+'/duplicate',dict(name='Копия на том же seed',reseed=False))['id']
        assert clone!=wid
        visible = call(ctx,base,'/api/browser',headers={'X-AIWorld-World':wid})
        adults = {r['id'] for r in w['residents'] if r['age']>=18 and r['cash_uah']>=100}
        post = next(p for p in visible['posts'] if p['author'] in adults)
        actor = post['author']
        start = snapshot(app)
        ctx.close()
    site = owner(data,wid,seed,actor,'registry','create_site',
        name='Мастерская «Порог»',app=None,business_id=None,visibility='public_with_owner')['receipt']['result']['id']
    for raw in (ADDRESS.split('/')[0],POST_ADDRESS):
        owner(data,wid,seed,actor,'address','register',raw,100,days=1,amount_minor=100)
    owner(data,wid,seed,actor,'address','bind',POST_ADDRESS,
          page=dict(world_id=wid,kind='post',id=post['id'],version=1))
    title = 'Мастерская «Порог»' if seed%2 else 'Майстерня «Обрій»'
    v2 = 'Поздний выпуск · 102'
    content = dict(title=title,blocks=[
        dict(kind='text',text='Здесь мы рисуем свой город. Встречаемся по субботам.'),
        dict(kind='photo',image=dict(city='kyiv',alt='Панорама Киева')),
        dict(kind='gallery',images=[dict(city='warsaw',alt='Варшава'),dict(city='lisbon',alt='Лиссабон')]),
        dict(kind='portfolio',title='Линии города',description='Наброски с набережной'),
        dict(kind='product',title='Скетчбук',amount_minor=12345),
        dict(kind='schedule',title='Открытая мастерская',start_minute=start['minute']+60,duration_minutes=90),
        dict(kind='document',title='Список материалов',text='Материалы и <b>контур</b>'),
        dict(kind='contacts',resident_id=actor),
    ])
    text_content = lambda title:dict(title=title,blocks=[dict(kind='text',text=title)])
    with desktop(data,port) as base:
        ctx = client(pw,profile,width)
        app = api(ctx,base)
        app('/app/api/worlds/'+wid+'/open',{})
        new = edit(ctx,base,wid,actor,None,'create',site_id=site,route='/start',content=content)
        pid = new['page_id']
        path = page_path(wid,site,pid)
        assert call(ctx,base,path)['data'] is None
        publication = edit(ctx,base,wid,actor,pid,'publish')['revision']
        edit(ctx,base,wid,actor,pid,'save',content=text_content(v2))
        edit(ctx,base,wid,actor,pid,'publish')
        edit(ctx,base,wid,actor,pid,'save',content=text_content(DRAFT))
        first = call(ctx,base,path)['data']
        assert first['published_seq']==publication and first['content']==content
        assert call(ctx,base,path[:-1]+'2')['data']['title']==v2
        ctx.close()
    target = dict(world_id=wid,kind='page',id=pid,site_id=site,version=1)
    binding = owner(data,wid,seed,actor,'address','bind',ADDRESS,page=target)['seq']
    with desktop(data,port) as base:
        ctx = client(pw,profile,width)
        app = api(ctx,base)
        app('/app/api/worlds/'+wid+'/open',{})
        unchanged = snapshot(app)
        assert unchanged['total_minor']==start['total_minor']-200
        ui = Traveler(ctx,base,shots,width)
        ui.goto()
        ui.screen('home')
        ui.type('/post/'+str(post['id']))
        ui.screen('post')
        assert ui.panel.locator('.b101-article p[dir]').text_content()==post['text']
        ui.type(POST_ADDRESS)
        ui.screen('post')
        ui.p.get_by_text('Адрес мира · '+POST_ADDRESS,exact=True).wait_for()
        initial_count = len(ui.requests)
        t0 = time.perf_counter()
        with ui.p.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/api/browser')) as response:
            ui.type(ADDRESS)
        link = response.value.json()['resolution']['link']
        assert link['destination']==target and link['hops'][0]['binding_seq']==binding
        report = dict(seed=seed,width=width,world=wid,target=target,link=link,
                      post=post['id'],browser=ctx.new_cdp_session(ui.p).send('Browser.getVersion')['product'],
                      read_before=unchanged)
        if before:
            ui.denied('Страница недоступна.',title)
            assert not any(row[0]=='GET' for row in ui.requests[initial_count:])
            assert snapshot(app)==unchanged
            ctx.close()
            return dict(report,prior_reproduced=True)
        ui.screen('page')
        ms = round((time.perf_counter()-t0)*1000,1)
        assert ui.requests[initial_count:]==[
            ('POST','/api/browser',dict(op='lookup',address=ADDRESS)),
            ('GET','/api/builder',parse_qs(urlparse(path).query)),
            ('POST','/api/browser',dict(op='follow',link=link)),
        ], ui.requests[initial_count:]
        assert ui.panel.locator('h1').inner_text()==title
        assert f'Сайт №{site} · Страница №{pid}' in ui.panel.inner_text()
        assert ui.panel.get_by_text('Публичный выпуск 1',exact=True).count()==1
        assert DRAFT not in ui.panel.inner_text() and v2 not in ui.panel.inner_text()
        assert ui.panel.get_by_text('123,45 ₴',exact=True).count()==1
        assert ui.panel.get_by_text('Контакты не показываются в режиме просмотра.',exact=True).count()==1
        ui.p.locator('.b101-edition img').first.wait_for()
        ui.p.wait_for_function("document.querySelector('.b101-edition img')?.naturalWidth > 0")
        assert ui.panel.locator('.b101-edition img').count()==3
        ui.shot('page102')
        ui.panel.locator('summary').press('Enter')
        ui.panel.get_by_text('Материалы и <b>контур</b>',exact=True).wait_for()
        assert not ui.panel.locator('details b').count()
        ui.action('star').press('Enter')
        ui.screen('page')
        assert ui.action('star').get_attribute('aria-pressed')=='true'
        ui.action('back').press('Enter')
        ui.screen('post')
        assert ui.action('address').input_value()==POST_ADDRESS
        ui.action('forward').press('Enter')
        ui.screen('page')
        ui.action('close').press('Enter')
        ui.screen('home')
        ui.action('reopen').press('Enter')
        ui.screen('page')
        key = f"aiw.browser101.v1:{wid}:{seed}:0"
        stored = ui.p.evaluate('key=>localStorage.getItem(key)',key)
        assert title not in stored and DRAFT not in stored and json.loads(stored)['saved']==[link]
        assert snapshot(app)==unchanged
        ctx.close()
    # №100 can still resolve its legal pin when the public №102 route is OFF.
    # A 404 from the content source must not result in a post or old page.
    os.environ['AIWORLD_BUILDER']='0'
    try:
        with desktop(data,port) as base:
            ctx = client(pw,profile,width)
            app = api(ctx,base)
            app('/app/api/worlds/'+wid+'/open',{})
            assert call(ctx,base,path,status=404) is None
            resolved = call(ctx,base,'/api/browser',dict(op='follow',link=link),{'X-AIWorld-World':wid})
            assert resolved['resolution']==dict(state='open',link=link)
            ui = Traveler(ctx,base,shots,width)
            ui.goto('no-reader')
            ui.screen('unavailable')
            ui.denied('Страница недоступна.',title)
            assert ui.action('address').input_value()=='' and snapshot(app)==unchanged
            ctx.close()
    finally:
        os.environ['AIWORLD_BUILDER']='1'
    # Browser and Desktop both stopped between the runs. No simulated time elapses.
    with desktop(data,port) as base:
        ctx = client(pw,profile,width)
        app = api(ctx,base)
        app('/app/api/worlds/'+wid+'/open',{})
        ui = Traveler(ctx,base,shots,width)
        ui.goto('restore')
        ui.screen('page')
        assert ui.panel.locator('h1').inner_text()==title
        assert ui.action('star').get_attribute('aria-pressed')=='true'
        # Keep a genuine, still-public response in flight while moving to the
        # other save. Neither the returned data nor the old tabs may reappear.
        release = ui.hold_edition(title)
        app('/app/api/worlds/'+clone+'/open',{})
        changed = snapshot(app)
        assert changed==start and app('/api/world')['world_id']==clone
        release()
        ui.denied('Мир изменился',title)
        ui.shot('page102-world')
        ui.goto('new-save')
        ui.screen('home')
        assert ui.action('saved').inner_text()=='Закладки · 0'
        ui.type(ADDRESS)
        ui.denied('Такого адреса в мире нет.',title)
        assert snapshot(app)==changed
        app('/app/api/worlds/'+wid+'/open',{})
        ui.goto('return')
        ui.screen('page')
        assert ui.panel.locator('h1').inner_text()==title and snapshot(app)==unchanged
        # Real withdrawal after a successful reader response, but before
        # committing its body to DOM. The final pinned follow must refuse it.
        release = ui.hold_edition(title)
        withdrawal = edit(ctx,base,wid,actor,pid,'withdraw')['revision']
        withdrawn = snapshot(app)
        assert call(ctx,base,path)['data'] is None
        release()
        ui.screen('unavailable')
        ui.denied('По старой ссылке материал больше не доступен.',title)
        assert ui.action('address').input_value()=='' and ui.action('star').is_disabled()
        ui.shot('page102-revoked')
        ui.action('saved').press('Enter')
        ui.screen('saved')
        ui.action('visit').press('Enter')
        ui.screen('unavailable')
        ui.denied('По старой ссылке материал больше не доступен.',title)
        assert snapshot(app)==withdrawn
        assert withdrawn['head']==unchanged['head']+1
        assert withdrawn['wallets']==unchanged['wallets'] and withdrawn['minute']==unchanged['minute']
        ctx.close()
    return dict(report,open_ms=ms,published=publication,withdrawal=withdrawal,other_world=clone,
                verified=['native_post','sim_post','exact_v1_with_v2_and_draft','literal_text','local_images',
                          'bookmark_tabs_restart','public_route_off','same_seed_switch_in_flight','withdraw_in_flight','archived_bookmark'],
                external_requests=0,observing_mutations=0)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--seed',type=int,required=True)
    p.add_argument('--widths',type=int,nargs='+',default=[390,1440])
    p.add_argument('--before',action='store_true')
    p.add_argument('--shots',type=Path)
    args=p.parse_args()
    assert __debug__ and os.environ.get('AIWORLD_BUILDER')=='1'
    pins=json.loads(Path('pins.json').read_text())
    for n, sha in [('92',PIN_92),('100',PIN_100),('102',PIN_102)]:
        assert pins[n]['sha']==sha
    if args.shots:
        args.shots.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        for i,width in enumerate(args.widths):
            with tempfile.TemporaryDirectory(prefix='page101-') as td:
                result=trial(pw,Path(td),args.seed+i,width,args.before,args.shots)
                print(json.dumps(result,ensure_ascii=False,sort_keys=True),flush=True)
