"""Exercise the local Chromium UI of the pinned combined app, on new worlds only."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import sync_playwright

TITLE = 'Учебная мастерская'
ADDRESS = 'atelier104.sim/club'
BOOKING = {'kind':'booking','start_minute':2800,'duration_minutes':45}
BUILDER = '/api/builder'
FORMS = '/api/forms'
CLOSED = 'Форма недоступна для этого выпуска или мир изменился.'


def host_page(game, world, site, page, version):
    return game.api(BUILDER+'?'+urlencode(dict(world_id=world,site_id=site,page_id=page,version=version)))['data']


def run_case(browser, root, width, seed, shots, check_delayed, stock_client):
    from desktop import Host, desktop
    from host import launch
    binary = Path(os.environ['AIWORLD_BINARY']).resolve()
    profile = root/'synthetic'
    profile.mkdir()
    (profile/'.synthetic107').touch()

    # Match genuine #100 provisioning. The sole toy address fee hits only
    # this disposable world before form/visit balance invariants are sampled.
    with desktop(profile,binary) as g:
        world = g.create(seed)
        state = g.api('/api/world')
        assert not state['businesses'] and all(not r.get('real') for r in state['residents'])
        owner, guest, second = [r['id'] for r in state['residents'] if r['age'] >= 18 and r['cash_uah'] >= 130][:3]
        duplicate = g.api('/app/api/worlds/'+world+'/duplicate',dict(name='Отдельная история',reseed=False))['id']
        assert duplicate != world
        initial = g.snapshot()

    def seed_owner(op, kind, target=None, cost=0, **payload):
        db = profile/'worlds'/world/'world.db'
        q = dict(op=op,world_id=world,seed=seed,actor=owner,target=target,
                 action={'kind':kind, **({'payload':payload} if payload else {})})
        out = json.loads(subprocess.check_output([binary.parent/'examples/owner107', db,
                                                    json.dumps(q,ensure_ascii=False)]))
        assert out['delta_minor'] == -cost and out['receipt']['accepted'],out
        return out

    site = seed_owner('registry','create_site',name=TITLE,app=None,
                       business_id=None,visibility='public_with_owner')['receipt']['result']
    site_id = site['id']
    seed_owner('address','register',ADDRESS.split('/')[0],cost=100,days=1,amount_minor=100)

    def openg(g, wid=None):
        g.api('/app/api/worlds/'+(wid or world)+'/open',{})
        assert g.api('/api/world')['world_id'] == (wid or world)

    def edit(g, kind, page=None, **payload):
        tip=g.snapshot()
        out=g.api(BUILDER,dict(world_id=world,actor=owner,target=page,
            expected_revision=tip['head'],expected_minute=tip['minute'],
            request_id=f'builder104:{tip["head"]}',action={'kind':kind,**({'payload':payload} if payload else {})}),
            {'X-Builder-Actor':str(owner)})
        assert out['accepted'] and out['event_refs']==[tip['head']+1] and out['amount_minor']==out['cost_minutes']==0,out
        return out

    def form_command(g, resident, action, **body):
        tip=g.snapshot()
        return dict(world_id=world,actor=resident,request_id=f'forms104:{resident}:{tip["head"]}:{action}',
            expected_revision=tip['head'],expected_minute=tip['minute'],intent=dict(kind=action,**body))

    def send(g,c):
        return g.api(FORMS,c,{'X-Form-Actor':str(c['actor'])})

    def pages(g, actor=None, **query):
        q=dict(world_id=world,**query)
        return g.api(FORMS+'/desk',q,{'X-Form-Actor':str(actor)}) if actor is not None else g.api(FORMS+'?'+urlencode(q))

    def content(price):
        return dict(title=TITLE,blocks=[dict(kind='text',text='Урок на учебных материалах.'),
            dict(kind='product',title='Материалы',amount_minor=price),
            dict(kind='schedule',title='Урок',start_minute=2800,duration_minutes=45)])

    def publish_form(g, page, kind, price, prev=None):
        source={k:page[k] for k in ('world_id','site_id','page_id','owner_id','version','published_seq')} if page else None
        terms=dict(title=TITLE,service=BOOKING if kind=='booking' else {'kind':kind},unit_minor=price,source=source)
        out=send(g,form_command(g,owner,'publish',previous=prev,terms=terms))
        assert out['accepted'] and out['amount_minor']==out['cost_minutes']==0,out
        now=pages(g)
        target=prev['page_id'] if prev else out['event_refs'][0]
        return next(c['target'] for c in now['pages'] if c['target']['page_id']==target)

    with desktop(profile,binary) as g:
        openg(g)
        base_money=g.snapshot()['balance_minor']
        pid=edit(g,'create',site_id=site_id,route='/club',content=content(12345))['page_id']
        pub1=edit(g,'publish',pid)['event_refs'][0]
        card=host_page(g,world,site_id,pid,1)
        assert card['owner_id']==owner and card['published_seq']==pub1
        booking=publish_form(g,card,'booking',12345)
        application=publish_form(g,card,'application',0)
        decoy=publish_form(g,None,'application',0)

    def bind(v):
        target=dict(world_id=world,kind='page',id=pid,site_id=site_id,version=v)
        return seed_owner('address','bind',ADDRESS,page=target)['seq']

    bind1=bind(1)

    def resolve(g, link=None):
        return g.api('/api/browser',dict(op='follow',link=link) if link else
            dict(op='lookup',address=ADDRESS),{'X-AIWorld-World':world})

    errors, external = [], []
    def new_tab(g):
        pg=browser.new_page(viewport={'width':width,'height':900},locale='ru',reduced_motion='reduce')
        pg.set_default_timeout(10000)
        pg.on('pageerror',lambda e:errors.append(str(e)))
        def fence(route):
            u=route.request.url
            if not u.startswith(g.origin+'/'):
                external.append(u)
                route.abort()
                return
            route.continue_()
        pg.route('**/*',fence)
        return pg

    def follow(g, page, n):
        t0=time.perf_counter()
        page.goto(g.origin+'/#/browser')
        addr=page.get_by_role('textbox',name='Адрес или название')
        addr.fill(ADDRESS)
        addr.press('Enter')
        page.get_by_text(f'Публичный выпуск {n}',exact=True).wait_for()
        elapsed=round(1000*(time.perf_counter()-t0),1)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        return elapsed

    def button(p,name):
        p.get_by_role('button',name=name,exact=True).press('Enter')

    def open_form(page, name, ref, seq):
        t0=time.perf_counter()
        button(page,f'{name} · форма №{ref["page_id"]}')
        page.wait_for_url('**/forms.html?*')
        page.get_by_text('Форма опубликованной страницы',exact=True).wait_for()
        q=parse_qs(urlsplit(page.url).query)
        assert q=={k:[str(v)] for k,v in dict(world_id=world,page_id=ref['page_id'],
                                               version=ref['version'],source_seq=seq).items()},q
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert page.get_by_role('button',name='Войти в режим Бога',exact=True).count()==1
        return round(1000*(time.perf_counter()-t0),1)

    def actor(p,n):
        p.get_by_label('Житель №',exact=True).fill(str(n))
        button(p,'Войти в режим Бога')
        p.get_by_text('Расписание и ответы',exact=True).wait_for()

    def shot(p, tag):
        if shots:
            shots.mkdir(parents=True,exist_ok=True)
            p.evaluate('document.fonts.ready')
            if tag == 'browser':
                p.locator('button[data-b101=form]').last.scroll_into_view_if_needed()
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            p.screenshot(path=shots/f'{width}-{tag}.jpg',quality=76,full_page=True)

    def closed(p):
        t0=time.perf_counter()
        p.get_by_text(CLOSED,exact=True).wait_for()
        assert not p.locator('main article, dialog[open]').count()
        assert TITLE not in p.locator('body').inner_text()
        return round(1000*(time.perf_counter()-t0),1)

    with desktop(profile,binary) as g:
        openg(g)
        start=g.snapshot()
        lookup=resolve(g)
        link=lookup['resolution']['link']
        assert link['destination']['version']==1
        pinned=resolve(g,link)['linked_forms']
        assert pinned['source']==dict(world_id=world,site_id=site_id,page_id=pid,version=1,published_seq=pub1)
        assert pinned['forms']==[
            dict(page_id=booking['page_id'],version=1,kind='booking'),
            dict(page_id=application['page_id'],version=1,kind='application')]
        wrong = pages(g,page_id=decoy['page_id'],version=1,source_seq=pub1)
        assert not wrong['pages'] and not wrong['entries']

        p=new_tab(g)
        find_ms=follow(g,p,1)
        if stock_client:
            assert not p.locator('button[data-b101=form]').count()
            assert g.snapshot()==start and not errors and not external
            p.close()
            return dict(seed=seed,width=width,offer=pub1,bridge_candidates=len(pinned['forms']),
                        stock_visible_form_buttons=0,read_mutations=0,errors=errors,external=external)
        shot(p,'browser')
        open_ms=open_form(p,'Заявка',application,pub1)
        assert g.snapshot()==start
        actor(p,guest)
        p.get_by_label('Роль').select_option('volunteer')
        button(p,'Проверить условия'); button(p,'Подтвердить')
        p.get_by_text('Записано · событие',exact=False).wait_for()
        application_seq=g.snapshot()['head']
        assert application_seq==start['head']+1
        p.close()

        p=new_tab(g)
        follow(g,p,1); open_form(p,'Запись',booking,pub1); actor(p,guest)
        button(p,'Проверить условия')
        assert '123,45' in p.locator('dialog').inner_text()
        old=form_command(g,guest,'submit',target=booking,answer=dict(kind='booking'),total_minor=12345)
        # A private draft changes no public form or price.
        draft=edit(g,'save',pid,content=content(12346))
        assert resolve(g,link)['linked_forms']==pinned
        pub2=edit(g,'publish',pid)['event_refs'][0]
        at_quote=g.snapshot()
        assert send(g,old)['reason']=='stale'
        stale=form_command(g,guest,'submit',target=booking,answer=dict(kind='booking'),total_minor=12345)
        assert send(g,stale)['reason']=='unavailable'
        assert g.snapshot()==at_quote and pub2==draft['revision']+1
        quote_closed_ms=closed(p)
        shot(p,'old-closed')
        q=new_tab(g)
        follow(g,q,1)
        assert q.locator('button[data-b101=form]').count()==0
        assert resolve(g,link)['linked_forms'] is None
        p.close();q.close()
        card=host_page(g,world,site_id,pid,2)
        newer=publish_form(g,card,'booking',12346,booking)
        assert newer['version']==2
        retained=pages(g,owner)['entries']
        assert [row['submission_id'] for row in retained]==[application_seq]
    bind2=bind(2)

    with desktop(profile,binary) as g:
        openg(g)
        p=new_tab(g)
        follow(g,p,2); open_form(p,'Запись',newer,pub2);actor(p,second)
        button(p,'Проверить условия')
        assert '123,46' in p.locator('dialog').inner_text()
        shot(p,'new-confirm')
        head=g.snapshot()
        wrong=form_command(g,second,'submit',target=newer,answer=dict(kind='booking'),total_minor=12345)
        assert send(g,wrong)['reason']=='price'
        assert g.snapshot()==head
        button(p,'Подтвердить')
        p.get_by_text('Бронь в расписании',exact=False).wait_for()
        booked=g.snapshot()
        assert booked['head']==head['head']+1 and booked['balance_minor']==base_money
        entries=pages(g,owner)['entries']
        assert [e['submission_id'] for e in entries]==[booked['head'],application_seq]
        assert booked['minute']==head['minute']==0
        delayed = None
        if check_delayed:
            delayed=new_tab(g)
            held=[]
            def hold(route):
                old_response=route.fetch(max_redirects=0)
                assert old_response.ok and old_response.json()['pages']
                held.append((route,old_response))
            delayed.add_init_script("""
                window.sawForm = false;
                new MutationObserver(() => {
                  if (document.querySelector('main article')) window.sawForm = true;
                }).observe(document, {childList:true,subtree:true});
            """)
            delayed.route('**/api/forms?*',hold,times=1)
            delayed.goto(p.url)
            for _ in range(100):
                if held:
                    break
                delayed.wait_for_timeout(20)
            assert len(held)==1 and delayed.evaluate('window.sawForm === false')
        openg(g,duplicate)
        if delayed is not None:
            held[0][0].fulfill(response=held[0][1])
            closed(delayed)
            assert delayed.evaluate('window.sawForm === false'), 'previous world rendered after confirmed switch'
            delayed.close()
        switched_ms=closed(p)
        g.api(FORMS+'?'+urlencode(dict(world_id=world,page_id=newer['page_id'],
                                       version=2,source_seq=pub2)),expected=409)
        p.close()
        openg(g)
        assert g.snapshot()==booked

    # Keeping #104 on does not bypass #102's switch, including personal desk
    # or a cancellation guessed from a previously known receipt.
    with patch.dict(os.environ,AIWORLD_BUILDER='0'), launch(profile,binary=str(binary)) as (url,proc):
        g=Host(url,proc);openg(g)
        assert resolve(g)['linked_forms'] is None
        g.api(FORMS+'?'+urlencode(dict(world_id=world,page_id=newer['page_id'],
                                       version=2,source_seq=pub2)),expected=409)
        assert [c['target'] for c in pages(g)['pages']]==[decoy]
        assert not pages(g,owner)['entries']
        prev=g.snapshot()
        cancel=form_command(g,second,'cancel',target=newer,submission_id=booked['head'])
        assert send(g,cancel)['reason']=='unavailable'
        assert g.snapshot()==prev

    # No identity or form availability from a still-readable anonymous edition.
    redact=seed_owner('registry','visibility',site,visibility='public')
    with desktop(profile,binary) as g:
        openg(g)
        hidden=host_page(g,world,site_id,pid,2)
        assert hidden['title']==TITLE and 'owner_id' not in hidden and 'author' not in hidden
        assert resolve(g)['resolution']['state']=='open' and resolve(g)['linked_forms'] is None
        assert not pages(g,page_id=newer['page_id'],version=2,source_seq=pub2)['pages']
        assert newer['page_id'] not in [c['target']['page_id'] for c in pages(g)['pages']]
        q=new_tab(g);follow(g,q,2);assert not q.locator('button[data-b101=form]').count();q.close()
    seed_owner('registry','visibility',redact['receipt']['result'],visibility='public_with_owner')

    with desktop(profile,binary) as g:
        openg(g)
        p=new_tab(g);follow(g,p,2);open_form(p,'Запись',newer,pub2)
        withdrawn=edit(g,'withdraw',pid)['event_refs'][0]
        withdrawn_ms=closed(p)
        assert resolve(g)['linked_forms'] is None
        assert host_page(g,world,site_id,pid,2) is None
        p.close()
        after=g.snapshot()
        assert after['head']==withdrawn and after['balance_minor']==base_money
        assert [r['submission_id'] for r in pages(g,owner)['entries']]==[booked['head'],application_seq]

    assert not errors and not external,(errors,external)
    assert initial['balance_minor']-base_money==100
    return dict(seed=seed,width=width,offer=pub1,application=application_seq,updated=pub2,booking=booked['head'],
                withdrawn=withdrawn,binding1=bind1,binding2=bind2,find_ms=find_ms,open_ms=open_ms,
                quote_closed_ms=quote_closed_ms,switched_ms=switched_ms,withdrawn_ms=withdrawn_ms,
                address_fixture_minor=100,form_minor=0,errors=errors,external=external,
                wrong_source_rejected=True,public_owner_hidden=True,builder_off_closed=True,
                late_read_rejected=check_delayed,accounts_unchanged=True)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    ap=argparse.ArgumentParser()
    ap.add_argument('prepared',type=Path)
    ap.add_argument('seed',type=int)
    ap.add_argument('--shots',type=Path)
    ap.add_argument('--delayed-read',action='store_true')
    ap.add_argument('--stock-client',action='store_true')
    ap.add_argument('--widths',type=int,nargs='+',default=[390,1440])
    args=ap.parse_args()
    sys.path.insert(0,str(args.prepared.resolve()/'recipe/lab/internet-2027/107-webcheck'))
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        for i,width in enumerate(args.widths):
            with tempfile.TemporaryDirectory(prefix='forms104-link-') as tmp:
                result=run_case(browser,Path(tmp),width,args.seed+i,args.shots,args.delayed_read,args.stock_client)
            print(json.dumps(result),flush=True)
        browser.close()
