"""Native synthetic #101→102→104, using the pinned #107 Desktop and editor helpers."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Error as BrowserError, sync_playwright

# Import the exact #107 helpers, not #101's other desktop.py.
sys.path.insert(0,str(Path(os.environ['WORKCHECK107']).resolve()))
from desktop import Host
from followup import bind, browser, go_form, link
from native import EARLIER, LATER, SLOT, TITLE, attach, publish, source, standalone
from route import ADDRESS, BINARY, Session, Viewer, command, owner, register

BASE101 = 'b214a9fb5f1ec740abed75a963c151a5f73c6dc6'
PIN102 = '2ea6f52b3ceb0e9dc3ea063aa905c236d8b0559e'
PIN104 = '301e55c94ed8b87bad9bcc0131b243a8e9abe7d8'
FORM = 'button[data-b101=form]'
DENIED = 'Форма изменилась или недоступна. Откройте выпуск снова.'


@contextmanager
def desktop(root, port, forms=True):
    p = subprocess.Popen([BINARY,'--no-browser','--port',str(port),'--data',root],stdout=subprocess.DEVNULL,
        env=dict(os.environ,AIWORLD_HOME=os.getcwd(),AIWORLD_SOCIAL='OFF',AIWORLD_BUILDER='1',
                 AIWORLD_FORMS='1' if forms else '0',AIWORLD_TEMPLATES='0',AIWORLD_LIBRARY='0'))
    app=Host(f'http://127.0.0.1:{port}',p)
    try:
        for _ in range(120):
            assert p.poll() is None
            try:
                app.api('/app/api/state')
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError('Desktop startup did not finish')
        yield app
    finally:
        p.terminate()
        p.wait(timeout=10)


def content(price, who):
    return dict(title=TITLE,blocks=[dict(kind='text',text='Проверка живого выпуска.'),
        dict(kind='product',title='Материалы',amount_minor=price),
        dict(kind='schedule',title='Мастерская',start_minute=SLOT['start_minute'],
             duration_minutes=SLOT['duration_minutes']),dict(kind='contacts',resident_id=who)])


class DeskViewer(Viewer):
    # Same origin and persistence as the old profile; no switches to global state.
    def tab(self):
        p=self.browser.new_page()
        p.set_default_timeout(9000)
        p.on('pageerror',lambda e:self.errors.append(str(e)))
        def restrict(route):
            if route.request.url.startswith(self.base+'/'):
                route.continue_()
            else:
                self.errors.append('external')
                route.abort()
        p.route('**/*',restrict)
        return p


def ready(p, name, screen):
    p.locator(f'[data-b101={name}]').first.press('Enter')
    p.locator(f'.b101[data-screen={screen}]').wait_for()


def hold(p, pattern, check):
    pending=[]
    def capture(route):
        if pending:
            return route.fallback()
        reply=route.fetch(max_redirects=0)
        assert reply.ok
        check(reply.json())
        pending.append((route,reply))
    p.route(pattern,capture)
    def resume(other_world=False):
        for _ in range(120):
            if pending:
                break
            p.wait_for_timeout(25)
        old, reply=pending[0]
        def release():
            try:
                old.fulfill(response=reply)
            except BrowserError:
                assert other_world
                p.get_by_text('Мир изменился',exact=True).wait_for()
            finally:
                p.unroute(pattern,capture)
        return release
    return resume


def resume_browser(p, app, version, buttons):
    p.goto(app.origin+'/?resumed=1#/browser')
    p.get_by_text(f'Публичный выпуск {version}',exact=True).wait_for()
    assert p.locator(FORM).count()==buttons


def withdraw_world(bw, root, port, wid, seed, site, founder, pid, pin, width):
    # Ending disclosure is a separate permission from public text.
    anonymous=owner(root,wid,seed,founder,'registry',site,command('visibility',visibility='public'))['receipt']['result']
    with desktop(root,port) as app:
        s=Session(app,wid); ui=Viewer(bw,s,width,None)
        before=app.snapshot()
        page=s.issue(site,pid,2)
        assert page and 'owner_id' not in page and 'author' not in page
        assert not any(block['kind']=='contacts' for block in page['content']['blocks'])
        assert link(s,pin)['linked_forms'] is None
        p,_=browser(ui,2)
        assert not p.locator(FORM).count() and before==app.snapshot()
        p.close()
    hidden=owner(root,wid,seed,founder,'registry',anonymous,command('visibility',visibility='private'))['receipt']['result']
    with desktop(root,port) as app:
        s=Session(app,wid);ui=Viewer(bw,s,width,None)
        before=app.snapshot()
        assert s.issue(site,pid,2) is None and link(s,pin)['resolution']['state']=='archived'
        p=ui.tab();p.goto(app.origin+'/#/browser')
        p.locator('[data-b101=address]').fill(ADDRESS)
        p.locator('[data-b101=address]').press('Enter')
        p.get_by_text('Ссылка недоступна.',exact=True).wait_for()
        assert not p.locator(FORM).count() and TITLE not in p.locator('.b101').inner_text()
        assert app.snapshot()==before and not ui.errors
        p.close()
    owner(root,wid,seed,founder,'registry',hidden,command('visibility',visibility='public_with_owner'))
    with desktop(root,port) as app:
        s=Session(app,wid);ui=Viewer(bw,s,width,None)
        p,_=browser(ui,2)
        assert p.locator(FORM).count()==1
        app.api('/api/run',{'days':1})
        assert app.snapshot()['minute']==1440 and link(s)['resolution']['state']=='expired'
        before=app.snapshot()
        p.locator('.b101[data-screen=unavailable]').wait_for()
        p.locator('[data-b101=address]').fill(ADDRESS)
        p.locator('[data-b101=address]').press('Enter')
        p.get_by_text('Срок адреса истёк.',exact=True).wait_for()
        assert not p.locator(FORM).count() and app.snapshot()==before and not ui.errors
        p.close()


def demo(bw, root, seed, width, shots):
    root.mkdir(exist_ok=True)
    (root/'.synthetic107').touch()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    with desktop(root,port) as app:
        wid=app.create(seed)
        founder=next(x['id'] for x in app.api('/api/world')['residents'] if x['age']>=18 and x['cash_uah']>=100)
        clone=app.api('/app/api/worlds/'+wid+'/duplicate',dict(name='Копия на том же seed',reseed=False))['id']
        assert wid!=clone
        start=app.snapshot()
    site,lease=register(root,wid,seed,founder,TITLE)
    ctx=bw.new_context(viewport={'width':width,'height':860},locale='ru',reduced_motion='reduce',
                       service_workers='block')
    with desktop(root,port) as app:
        s=Session(app,wid); setup=Viewer(bw,s,width,None)
        pid=s.edit(founder,None,'create',site_id=site['id'],route='/start',content=content(EARLIER,founder))['page_id']
        booking=standalone(s,founder,'booking',EARLIER)
        application=standalone(s,founder,'application',0)
        seq1=publish(setup,s,founder,pid)
        one=source(s.issue(site,pid,1))
        assert one['published_seq']==seq1
        booking=attach(setup,s,founder,booking,one,[booking['page_id'],application['page_id']])
        application=attach(setup,s,founder,application,one,[application['page_id']])
        assert not setup.errors,setup.errors
    bind(root,wid,seed,founder,site,pid,1)
    with desktop(root,port) as app:
        s=Session(app,wid); ui=DeskViewer(ctx,s,width,shots)
        old=link(s)['resolution']['link']
        assert len(link(s,old)['linked_forms']['forms'])==2
        before=app.snapshot()
        stock,_=browser(ui,1,stock=True)
        assert not stock.locator(FORM).count()
        ready(stock,'star','page')
        saved_key=f'aiw.browser101.v1:{wid}:{seed}:0'
        get_storage=lambda pg:json.loads(pg.evaluate('key=>localStorage.getItem(key)',saved_key))
        assert get_storage(stock)['saved']==[old]
        stock.close()
        p=ui.tab()
        resume_browser(p,app,1,2)
        assert get_storage(p)['saved']==[old]
        ui.capture(p,'form101-links')
        reqs=[]
        def observe(req):
            target=urlsplit(req.url)
            assert req.url.startswith(app.origin+'/')
            if target.path=='/api/browser' and req.method=='POST':
                reqs.append(('resolve',req.post_data_json))
            if target.path=='/api/forms':
                assert req.method=='GET' and 'x-form-actor' not in req.headers and 'x-aiworld' not in req.headers
                reqs.append(('form',parse_qs(target.query)))
        p.on('request',observe)
        entry_ms=go_form(p,wid,application,seq1,'Заявка')
        exact={'world_id':[wid],'page_id':[str(application['page_id'])],'version':[str(application['version'])],
               'source_seq':[str(seq1)]}
        assert reqs[:3]==[('resolve',dict(op='follow',link=old)),('form',exact),
                         ('resolve',dict(op='follow',link=old))],reqs
        assert not p.locator('dialog[open], input[name=role]').count()
        assert app.snapshot()==before
        ui.capture(p,'form101-card')
        p.get_by_role('link',name='← В браузер мира').press('Enter')
        p.get_by_text('Публичный выпуск 1',exact=True).wait_for()
        p.locator(FORM).first.wait_for()
        packed=get_storage(p)
        assert packed['saved']==[old] and 'published_seq' not in json.dumps(packed)
        p.close()
        assert app.snapshot()==before and not ui.errors
    with desktop(root,port,forms=False) as app:
        s=Session(app,wid); ui=DeskViewer(ctx,s,width,None)
        assert link(s,old)['linked_forms'] is None
        p=ui.tab()
        unexpected=[]
        p.on('request',lambda req:unexpected.append(req.url) if urlsplit(req.url).path in ('/forms.html','/api/forms') else None)
        resume_browser(p,app,1,0)
        assert not unexpected and get_storage(p)['saved']==[old] and app.snapshot()==before
        p.close()
    with desktop(root,port) as app:
        s=Session(app,wid);ui=DeskViewer(ctx,s,width,shots)
        p=ui.tab();resume_browser(p,app,1,2)
        def assert_old_card(value):
            assert value['pages'][0]['target']==booking and value['pages'][0]['terms']['source']['published_seq']==seq1
        pause=hold(p,'**/api/forms?*',assert_old_card)
        p.get_by_role('button',name=f'Запись · форма №{booking["page_id"]}').press('Enter')
        release=pause()
        s.edit(founder,pid,'save',content=content(LATER,founder))
        seq2=s.edit(founder,pid,'publish')['revision']
        assert link(s,old)['resolution']['state']=='open' and link(s,old)['linked_forms'] is None
        changed=app.snapshot()
        release()
        p.get_by_text(DENIED,exact=True).wait_for()
        assert p.url.endswith('#/browser') and not p.locator(FORM).count() and get_storage(p)['saved']==[old]
        assert app.snapshot()==changed
        ui.capture(p,'form101-stale')
        p.close()
        two=source(s.issue(site,pid,2))
        assert two['published_seq']==seq2
        # Only the explicit new attach can make this application a new target.
        current=attach(Viewer(bw,s,width,None),s,founder,application,two,[application['page_id']])
    bind(root,wid,seed,founder,site,pid,2)
    with desktop(root,port) as app:
        s=Session(app,wid);ui=DeskViewer(ctx,s,width,shots)
        assert link(s,old)['resolution']['state']=='archived'
        p=ui.tab()
        p.goto(app.origin+'/?bookmark=1#/browser')
        p.locator('.b101[data-screen=unavailable]').wait_for()
        ready(p,'saved','saved')
        ready(p,'visit','unavailable')
        p.get_by_text('По старой ссылке материал больше не доступен.',exact=True).wait_for()
        assert not p.locator(FORM).count() and get_storage(p)['saved']==[old]
        p.locator('[data-b101=address]').fill(ADDRESS)
        p.locator('[data-b101=address]').press('Enter')
        p.get_by_text('Публичный выпуск 2',exact=True).wait_for()
        assert p.locator(FORM).count()==1
        newest=link(s)['resolution']['link']
        assert newest['destination']['version']==2 and newest['hops']!=old['hops']
        before_switch=app.snapshot()
        def assert_card(value):
            assert value['pages'][0]['target']==current and value['pages'][0]['terms']['source']['published_seq']==seq2
        pause=hold(p,'**/api/forms?*',assert_card)
        p.locator(FORM).press('Enter')
        release=pause(other_world=True)
        app.api('/app/api/worlds/'+clone+'/open',{})
        assert app.api('/api/world')['world_id']==clone and app.snapshot()==start
        release()
        p.get_by_text('Мир изменился',exact=True).wait_for()
        assert not p.locator(FORM).count() and p.url.endswith('#/browser')
        assert TITLE not in p.locator('.b101').inner_text() and app.snapshot()==start
        p.close()
        Session(app,wid)
        assert before_switch==app.snapshot() and not ui.errors
    ctx.close()
    withdraw_world(bw,root,port,wid,seed,site,founder,pid,newest,width)
    return dict(seed=seed,width=width,world=wid,copy=clone,site=site['id'],page=pid,lease=lease,
                pub1=seq1,pub2=seq2,form=application['page_id'],form_versions=[application['version'],current['version']],
                entry_ms=entry_ms, stock_has_buttons=False,exact_navigation=exact,
                visited_write_count=0,external_requests=0,hidden_or_expired_buttons=0)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--seed',type=int,required=True)
    parser.add_argument('--widths',type=int,nargs='+',default=[390,1440])
    parser.add_argument('--shots',type=Path)
    opts=parser.parse_args()
    assert __debug__
    assert (Path(os.environ['WORKCHECK107'])/'manifest-native.json').read_bytes()==Path('pins.json').read_bytes()
    pins=json.loads(Path('pins.json').read_text())
    for n,sha in [('101',BASE101),('102',PIN102),('104',PIN104)]:
        assert pins[n]['sha']==sha
    assert 'exactForm' in Path('viewer/app/browser/page.js').read_text()
    assert "from '../forms/source-link.js'" not in Path('viewer/app/browser/page.js').read_text()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.environ['CHROMIUM'])
        for i,w in enumerate(opts.widths):
            with tempfile.TemporaryDirectory(prefix='form101-') as td:
                print(json.dumps(demo(b,Path(td),opts.seed+i,w,opts.shots),ensure_ascii=False),flush=True)
        b.close()
