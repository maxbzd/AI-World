"""A defined, paid-in-simulation only route, exercising one R6 SQLite history."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright

from desktop import desktop

ADDRESS = 'club.sim/start'
PRIVATE = ('Черновик_107', 'Материал_107')
BINARY = Path(os.environ['AIWORLD_BINARY']).resolve()
BASE = Path(os.environ['BASE']).resolve()


def pack(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def public(value):
    assert not any(s in pack(value) for s in PRIVATE)


def command(kind, **fields):
    return dict(kind=kind, payload=fields) if fields else dict(kind=kind)


def owner(root, wid, seed, actor, op, target=None, action=None, delta=0):
    db = root/'worlds'/wid/'world.db'
    assert db.is_file()
    q = dict(op=op, actor=actor, world_id=wid, seed=seed, target=target, action=action)
    result = json.loads(subprocess.check_output([BINARY.parent/'examples/owner107', db, pack(q)]))
    assert result['delta_minor'] == delta, result
    return result


def register(root, wid, seed, actor, name):
    new = owner(root, wid, seed, actor, 'registry', action=command(
        'create_site', name=name, app=None, business_id=None, visibility='public_with_owner'))
    site = new['receipt']['result']
    lease = owner(root, wid, seed, actor, 'address', 'club.sim', command('register', days=1, amount_minor=100), -100)
    return site, lease['seq']


def bind(root, wid, seed, actor, site, page):
    ref = dict(world_id=wid, kind='page', id=page, site_id=site['id'], version=1)
    return owner(root, wid, seed, actor, 'address', ADDRESS, command('bind', page=ref))['seq']


class Session:
    def __init__(self, app, wid):
        self.app = app
        self.wid = wid
        self.api = app.api
        app.api('/app/api/worlds/'+wid+'/open', {})
        assert app.api('/api/world')['world_id'] == wid

    def public(self, service, **fields):
        data = self.api('/api/'+service+'?'+urlencode(dict(world_id=self.wid, **fields)))
        assert data['world_id'] == self.wid
        public(data)
        return data

    def issue(self, site, page, version):
        return self.public('builder', site_id=site['id'], page_id=page, version=version)['data']

    def browser(self, link=None):
        q = dict(op='lookup', address=ADDRESS) if link is None else dict(op='follow', link=link)
        reply = self.api('/api/browser', q, {'X-AIWorld-World': self.wid})
        public(reply)
        return reply['resolution']

    def send(self, service, actor, expected='applied', **payload):
        head = self.app.snapshot()
        req = dict(world_id=self.wid, actor=actor, expected_revision=head['head'],
                   expected_minute=head['minute'], request_id=f'107-{head["head"]}', **payload)
        header = {'X-Builder-Actor' if service == 'builder' else 'X-Form-Actor':str(actor)}
        def post():
            return self.api('/api/'+service, req, header)
        reply = post()
        assert reply['reason'] == expected, (service, expected, reply)
        if expected == 'applied':
            seq = head['head'] + 1
            assert reply['accepted'] and reply['event_refs'] == [seq]
            duplicate = post()
            assert duplicate['reason'] == 'replayed' and duplicate['event_refs'] == [seq]
            assert reply['amount_minor'] == reply['cost_minutes'] == 0
            assert self.app.snapshot()['head'] == seq
        else:
            assert not reply['accepted'] and not reply['event_refs'] and head == self.app.snapshot()
        return reply

    def edit(self, actor, page, kind, **values):
        return self.send('builder', actor, target=page, action=command(kind, **values))

    def receipt(self, actor, seq, cancelled=False):
        result = self.api('/api/forms/desk', {'world_id':self.wid}, {'X-Form-Actor':str(actor)})
        entry, = result['entries']
        assert entry['submission_id'] == seq and bool(entry['cancelled_seq']) == cancelled
        assert entry['answer'] == {'kind':'application', 'role':'volunteer'}
        return entry

    def private_library(self, actor):
        path = '/app/api/library'
        data = self.api(path, dict(op='enter', world_id=self.wid, resident=actor, confirm_god=True))
        head = self.app.snapshot()
        req = dict(world_id=self.wid, actor=actor, request_id='note-107', expected_revision=head['head'],
                   expected_minute=head['minute'], action=dict(kind='save', previous=None, title=PRIVATE[1],
                    note='Наброски', permit='private', item=dict(format='description', work_id=None)))
        hdr = {'X-Library-Token':data['token']}
        reply = self.api(path, dict(op='command', world_id=self.wid, request=req), hdr)
        assert reply['accepted'], reply
        target = reply['result']
        q = dict(op='open', world_id=self.wid, target=target)
        assert PRIVATE[1] in pack(self.api(path, q, hdr))
        assert self.api(path, q)['card'] is None
        return target


class Viewer:
    def __init__(self, browser, session, width, shots):
        self.browser = browser
        self.session = session
        self.width = width
        self.folder = shots
        self.world = session.wid
        self.base = session.app.origin
        self.errors = []

    def tab(self):
        page = self.browser.new_page(viewport={'width':self.width,'height':860},
                                     reduced_motion='reduce', locale='ru')
        page.set_default_timeout(6000)
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        def restrict(route):
            if route.request.url.startswith(self.base+'/'):
                route.continue_()
            else:
                self.errors.append('external')
                route.abort()
        page.route('**/*', restrict)
        return page

    def capture(self, page, tag):
        page.evaluate("document.fonts.ready")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        public(page.locator('body').inner_text())
        if self.folder:
            self.folder.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=self.folder/f'{self.width}-{tag}.jpg', quality=76, full_page=True)

    def visit(self, **key):
        page = self.tab()
        page.goto(self.base+'/webcheck.html?'+urlencode(dict(world_id=self.world, **key)))
        return page

    def availability(self):
        page = self.tab()
        page.goto(self.base+'/?webcheck=1#/overview')
        nav = page.locator('a[data-nav=webcheck]')
        page.wait_for_function("world=>document.querySelector('a[data-nav=webcheck]')?.href.endsWith(world)",arg=self.world)
        page.get_by_role("button",name="Все разделы").press("Enter")
        nav.press('Enter')
        page.get_by_text('Пока нет открытых страниц.').wait_for()
        page.close()
        assert not self.errors, self.errors

    def browser_check(self):
        before = self.session.app.snapshot()
        page = self.tab()
        page.goto(self.base+'/#/browser')
        field = page.locator('[data-b101=address]')
        field.fill(ADDRESS)
        with page.expect_response(lambda r:r.url.endswith('/api/browser') and r.request.method=='POST') as res:
            field.press('Enter')
        assert res.value.json()['resolution']['link']['destination']['kind'] == 'page'
        page.get_by_text('Страница недоступна.', exact=True).first.wait_for()
        self.capture(page,'browser101')
        page.close()
        assert not self.errors and self.session.app.snapshot() == before, self.errors
        return 'page_refused'

    def submit(self, actor, target):
        page = self.tab()
        params = dict(world_id=self.world, page_id=target['page_id'], version=target['version'], actor=actor)
        page.goto(self.base+'/forms.html?'+urlencode(params))
        def press(name):
            page.get_by_role('button', name=name, exact=True).press('Enter')
        before = self.session.app.snapshot()
        press('Войти в режим Бога')
        page.locator('select[name=role]').select_option('volunteer')
        press('Проверить условия')
        press('Назад')
        assert self.session.app.snapshot() == before
        press('Проверить условия')
        with page.expect_response(lambda r:r.url.endswith('/api/forms') and r.request.method=='POST') as res:
            press('Подтвердить')
        result = res.value.json()
        q = res.value.request.post_data_json
        assert result['accepted'] and q['intent']['target'] == target
        again = self.session.api('/api/forms',q,{'X-Form-Actor':str(actor)})
        assert again['reason'] == 'replayed' and result['event_refs'] == again['event_refs']
        seq, = result['event_refs']
        page.get_by_text(f'Записано · событие №{seq}', exact=False).wait_for()
        self.capture(page,'receipt')
        page.close()
        assert not self.errors and self.session.app.snapshot()['head'] == before['head']+1
        return seq

    def by_address(self, expected, tag):
        before = self.session.app.snapshot()
        page = self.visit()
        page.locator('#address').fill(ADDRESS)
        page.locator('#address').press('Enter')
        page.locator('article h1').get_by_text(expected['title'], exact=True).wait_for()
        assert f"страница №{expected['page_id']}" in page.locator('article').inner_text().lower()
        assert not page.evaluate("localStorage.length || sessionStorage.length")
        self.capture(page,tag)
        page.close()
        assert not self.errors and self.session.app.snapshot() == before, self.errors

    def prior(self, site, page_id, v1, v2):
        before = self.session.app.snapshot()
        start = time.monotonic()
        page = self.visit()
        page.locator('.card').filter(has_text=v2['title']).press('Enter')
        page.get_by_role('link', name='Выпуск 1', exact=False).press('Enter')
        page.locator('article h1').get_by_text(v1['title'], exact=True).wait_for()
        ms = round((time.monotonic() - start)*1000,1)
        for key in ('source_seq', 'published_seq'):
            assert '№'+str(v1[key]) in page.locator('footer').inner_text()
        assert not page.locator('article i').count()
        self.capture(page,'earlier')
        page.go_back()
        page.locator('article h1').get_by_text(v2['title'], exact=True).wait_for()
        self.capture(page,'update')
        page.get_by_role('button', name='← Все страницы').press('Enter')
        page.locator('.card').wait_for()
        page.close()
        assert not self.errors and self.session.app.snapshot() == before
        return ms

    def unavailable(self, site, page_id, tag):
        page = self.visit(site_id=site['id'], page_id=page_id, version=1)
        page.get_by_text('Выпуск недоступен',exact=True).wait_for()
        assert not page.locator('article,aside').count()
        if tag:
            self.capture(page,tag)
        page.close()
        assert not self.errors


def advance(app):
    start = time.monotonic()
    app.api('/api/run',{'days':1})
    elapsed = round((time.monotonic()-start)*1000,2)
    assert app.snapshot()['minute'] == 1440
    return elapsed


def control(root, seed):
    with desktop(root, BASE) as app:
        wid = app.create(seed)
        initial = app.snapshot()
        for endpoint in ('builder','forms'):
            app.api('/api/'+endpoint+'?world_id='+wid, expected=404)
        assert initial == app.snapshot()
        elapsed = advance(app)
        return initial, app.snapshot(), elapsed


def audit_events(s):
    raw = s.api('/api/events?limit=5000')
    assert len(raw['events']) == raw['head_seq'] < 5000
    public(raw)
    found = {}
    for event in raw['events']:
        kind = event['kind']
        if kind in ('builder','site_form','hosting','registry','address','library'):
            assert event['subject'] is None and event['payload'] == {'type':kind}
            found.setdefault(kind,[]).append(event['seq'])
    assert len(found) == 6
    return found


def trial(browser, temp, seed, width, shots):
    root = temp/'experiment'
    a, day, base_ms = control(temp/'control', seed)
    assert (a, day) == control(temp/'repeat', seed)[:2]
    with desktop(temp/'untouched',BINARY,enabled=False) as quiet:
        quiet.create(seed)
        assert quiet.snapshot() == a
        advance(quiet)
        untouched = quiet.snapshot()
        assert untouched == day
    with desktop(temp/'old',BASE) as original:
        wid = original.create(seed)
        assert original.snapshot() == a
    shutil.copytree(temp/'old', root)
    (root/'.synthetic107').touch()
    report = dict(seed=seed,world_id=wid,width=width,initial=a,control_day=day,untouched=untouched,base_day_ms=base_ms)
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        assert app.snapshot() == a and not s.public('builder')['data']
        world = app.api('/api/world')
        assert not world['businesses']
        author, reader, buyer = [r['id'] for r in world['residents']
                                  if r['age'] >= 18 and r['cash_uah'] >= 100][:3]
        report.update(actors=[author,reader,buyer])
        Viewer(browser,s,width,shots).availability()
        assert app.snapshot() == a
    site, first_lease = register(root,wid,seed,author,'Мастерская')
    host = owner(root,wid,seed,author,'rent',site,delta=-1200)
    report.update(site=site['id'],first_lease=first_lease,host=host['seq'])
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        assert app.snapshot()['balance_minor'] == a['balance_minor']-1300
        report['spend'] = dict(hosting=-host['delta_minor'],domain=1300+host['delta_minor'])
        note = s.private_library(author)
        plan = app.api('/api/templates',dict(world_id=wid,goals=['club']),{'X-Builder-Actor':str(author)})
        data = plan['proposal']['payload']
        title = data['content']['title']
        assert 0 < len(title) <= 96
        page_id = s.edit(author,None,'create',site_id=site['id'],**data)['page_id']
        assert s.issue(site,page_id,1) is None and not s.public('builder')['data']
        s.edit(author,page_id,'publish')
        v1 = s.issue(site,page_id,1)
        assert v1['content'] == data['content'] and v1['author'] == author
        source = {k:v1[k] for k in ('world_id','site_id','page_id','version','owner_id','published_seq')}
        terms = dict(title=title,unit_minor=0,source=source,service={'kind':'application'})
        form = s.send('forms',author,intent=dict(kind='publish',previous=None,terms=terms))['revision']
        card, = s.public('forms')['pages']
        target = card['target']
        assert target['published_seq'] == form and card['terms']['source'] == source
        s.edit(author,page_id,'save',content=dict(title=PRIVATE[0],blocks=[dict(kind='text',text='Правки')]))
        assert s.issue(site,page_id,1) == v1
        report.update(note=note['id'],page=page_id,first=v1['published_seq'],form=form,
                      template=plan['proposal']['language'])
    binding = bind(root,wid,seed,author,site,page_id)
    report.update(first_binding=binding)
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        ui = Viewer(browser,s,width,shots)
        old = s.browser()['link']
        assert old['destination']['id'] == page_id and old['destination']['site_id'] == site['id']
        assert old['hops'][0]['binding_seq'] == binding
        report.update(browser101=ui.browser_check())
        balance = app.snapshot()['balance_minor']
        ui.by_address(v1,'first')
        report['spend']['archive'] = balance - app.snapshot()['balance_minor']
        seq = ui.submit(reader,target)
        report['spend']['reader_application'] = balance - app.snapshot()['balance_minor']
        receipt = s.receipt(reader,seq)
        assert receipt['terms']['source'] == source and receipt['actor'] == reader
        assert s.receipt(author,seq) == receipt and not s.public('forms')['entries']
        s.edit(author,page_id,'collaborate',editor=buyer,allow=True)
        content = dict(title='Вечерние занятия',blocks=[
          dict(kind='text',text='Занятия по субботам. Запись временно закрыта.'),
          dict(kind='document',title='Программа',text='Пленэр и городской пейзаж. <i>наброски</i>')])
        s.edit(buyer,page_id,'save',content=content)
        assert s.issue(site,page_id,1) == v1
        s.edit(author,page_id,'publish')
        v2 = s.issue(site,page_id,2)
        assert v2['author'] == buyer and v2['owner_id'] == author and v2['content'] == content
        assert s.issue(site,page_id,1) == v1
        assert not s.public('forms')['pages'] and s.receipt(reader,seq) == receipt
        s.send('forms',buyer,'unavailable',intent=dict(kind='submit',target=target,total_minor=0,
            answer=dict(kind='application',role='participant')))
        report.update(application=seq,second=v2['published_seq'],second_author=v2['author'],
                      earlier_ms=ui.prior(site,page_id,v1,v2), rss_kib=app.rss_kib())
        second = app.snapshot()
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        assert second == app.snapshot()
        assert s.issue(site,page_id,1) == v1 and s.issue(site,page_id,2) == v2
        assert s.receipt(reader,seq) == receipt and s.browser(old)['link'] == old
        ui = Viewer(browser,s,width,shots)
        opened = ui.visit(site_id=site['id'],page_id=page_id,version=1)
        opened.locator('article h1').wait_for()
        withdrawn = s.edit(author,page_id,'withdraw')['revision']
        opened.get_by_text('Выпуск недоступен',exact=True).wait_for()
        assert title not in opened.locator('#page').inner_text()
        ui.capture(opened,'withdrawn')
        opened.close()
        assert s.issue(site,page_id,1) is None and s.issue(site,page_id,2) is None
        assert s.browser(old)['state'] == 'archived'
        s.edit(author,page_id,'save',content=dict(title='Новая программа',blocks=[
            dict(kind='text',text='Старая программа снята. Предыдущие заявки учтены.')]))
        s.edit(author,page_id,'publish')
        v3 = s.issue(site,page_id,3)
        assert v3 and s.issue(site,page_id,1) is None and s.issue(site,page_id,2) is None
        ui.unavailable(site,page_id,None)
        report.update(withdrawn=withdrawn,third=v3['published_seq'],
                      day_ms=advance(app), variant_day=app.snapshot())
        assert s.browser()['state'] == 'expired'
        assert s.receipt(reader,seq) == receipt
    other, second_lease = register(root,wid,seed,reader,'Ещё одна мастерская')
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        pid = s.edit(reader,None,'create',site_id=other['id'],route='/club',
            content=dict(title='Гончарная студия',blocks=[dict(kind='text',text='Лепим чашки из глины. Другая мастерская по прежнему адресу.')]))['page_id']
        s.edit(reader,pid,'publish')
        newest = s.issue(other,pid,1)
        assert newest['author'] == reader and newest['title'] != title
    second_binding = bind(root,wid,seed,reader,other,pid)
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        ui = Viewer(browser,s,width,shots)
        assert s.browser(old)['state'] == 'archived'
        current = s.browser()['link']
        assert current['destination']['id'] == pid and new_identity(old,current)
        assert current['hops'][0]['binding_seq'] == second_binding
        ui.by_address(newest,'reused')
        ui.unavailable(site,page_id,'old-link')
        assert s.issue(site,page_id,3) == v3
        report.update(second_site=other['id'],second_page=pid,second_lease=second_lease,
            second_binding=second_binding,old_link=old,new_link=current,
            alternatives=dict(by_name=current['destination']['id'],stale_copy=page_id,
                pinned_after_withdraw=s.issue(site,page_id,1),old_still_public=s.issue(site,page_id,3)['published_seq']))
        before_sale = app.snapshot()
        report['spend']['second_domain'] = report['variant_day']['balance_minor']-before_sale['balance_minor']
    offer = owner(root,wid,seed,author,'registry',site,command('offer',buyer=buyer,amount_minor=345))
    sold = owner(root,wid,seed,buyer,'registry',offer['receipt']['result'],
                 command('buy',amount_minor=345,visibility='public_with_owner'),-345)
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        assert app.snapshot()['balance_minor'] == before_sale['balance_minor']
        assert s.issue(site,page_id,3) is None and s.issue(other,pid,1) == newest
        s.send('builder',buyer,'unavailable',target=page_id,action=command('withdraw'))
        assert s.receipt(reader,seq) == receipt
    closed = owner(root,wid,seed,buyer,'registry',sold['receipt']['result'],command('close'))
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        assert s.issue(site,page_id,3) is None and s.issue(other,pid,1) == newest
        assert app.api('/app/api/library',dict(op='open',world_id=wid,target=note))['card'] is None
        assert s.receipt(reader,seq) == receipt and s.browser(old)['state'] == 'archived'
        cancelled = s.send('forms',reader,intent=dict(kind='cancel',submission_id=seq,target=target))
        s.receipt(reader,seq,True)
        report.update(sale=sold['seq'],close=closed['seq'],cancel=cancelled['revision'],
                      events=audit_events(s), final=app.snapshot())
    with desktop(root,BINARY,enabled=False) as app:
        s = Session(app,wid)
        assert app.snapshot() == report['final']
        for name in ('builder','forms'):
            app.api('/api/'+name+'?world_id='+wid,expected=404)
        ui = Viewer(browser,s,width,shots)
        p = ui.visit()
        p.get_by_text('Источник страниц №102',exact=False).wait_for()
        assert not p.locator('article').count()
        p.close()
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        assert app.snapshot() == report['final']
        assert s.issue(site,page_id,1) is None and s.issue(other,pid,1) == newest
        assert s.receipt(reader,seq,True)['cancelled_seq'] == cancelled['revision']
        assert audit_events(s) == report['events']
        report.update(switch=adversarial(browser,s,seed,width,shots,other,pid,newest))
    report['spend']['transfer'] = -sold['delta_minor']
    verify_journal(root,report)
    from audit import verify
    verify(report)
    return report


def new_identity(old,new):
    return (old['address'] == new['address'] and old['hops'] != new['hops'] and
            old['destination']['site_id'] != new['destination']['site_id'])


def adversarial(browser, s, seed, width, shots, other, pid, newest):
    ui = Viewer(browser,s,width,shots)
    page = ui.visit(site_id=other['id'],page_id=pid,version=1)
    page.locator('article').wait_for()
    saved = s.app.snapshot()
    held = []
    def pause(route):
        if not held:
            held.append((route,route.fetch()))
        else:
            route.continue_()
    page.route('**/api/builder?*',pause)
    page.locator('#reload').press('Enter')
    page.get_by_text('Проверяем доступ…').wait_for()
    for _ in range(40):
        if held:
            break
        page.wait_for_timeout(30)
    old, response = held[0]
    assert response.json()['data']['title'] == newest['title'] and not page.locator('article').count()
    other_id = s.app.create(seed+10000)
    assert other_id != s.wid
    new_start = s.app.snapshot()
    old.fulfill(response=response)
    page.get_by_text('Мир или доступ изменились',exact=False).wait_for()
    assert not page.locator('article').count() and newest['title'] not in page.locator('body').inner_text()
    ui.capture(page,'changed')
    assert new_start == s.app.snapshot()
    page.close()
    Session(s.app,s.wid)
    assert saved == s.app.snapshot()
    page = ui.visit(site_id=other['id'],page_id=pid,version=1)
    page.locator('article').wait_for()
    page.route('**/api/builder?*',lambda route:route.abort())
    page.locator('#reload').press('Enter')
    page.get_by_text('Не удалось проверить доступ',exact=False).wait_for()
    assert not page.locator('article').count()
    page.close()
    assert saved == s.app.snapshot() and not ui.errors, ui.errors
    return {'other':other_id,'before':saved,'after':s.app.snapshot(),'other_initial':new_start}


def verify_journal(root,r):
    # Local audit only: identify actual events without exporting private payloads.
    db = root/'worlds'/r['world_id']/'world.db'
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        rows = list(conn.execute('SELECT seq,kind,t,payload FROM events ORDER BY seq'))
    assert len(rows) == r['final']['head'] and [row[0] for row in rows] == list(range(1,len(rows)+1))
    r['journal_sha256'] = hashlib.sha256(pack(rows).encode()).hexdigest()
    trace = []
    for seq,kind,t,payload in rows:
        if kind not in r['events']:
            continue
        assert seq in r['events'][kind]
        event = json.loads(payload)
        assert event['type'] == kind
        record = event['record']
        req = record['command' if kind=='site_form' else 'request']
        assert req['world_id'] == r['world_id'] and req['expected_revision'] == seq-1
        assert req['expected_minute'] == t
        action = req['intent' if kind=='site_form' else 'action']
        trace.append([seq,t,kind,action['kind']])
        if seq == r['application']:
            assert req['actor'] == r['actors'][1] and action['target']['published_seq'] == r['form']
        if seq == r['form']:
            assert action['terms']['source']['published_seq'] == r['first']
        if seq == r['cancel']:
            assert action['submission_id'] == r['application']
        if seq == r['sale']:
            assert req['actor'] == r['actors'][2] and action['payload']['amount_minor'] == 345
    r['trace'] = trace


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed',type=int,required=True)
    parser.add_argument('--widths',type=int,nargs='+',default=[390,768,1440])
    parser.add_argument('--shots',type=Path)
    opts = parser.parse_args()
    assert __debug__ and opts.widths
    assert Path("pins.json").read_bytes() == Path(__file__).with_name("manifest.json").read_bytes()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
        for i,width in enumerate(opts.widths):
            with tempfile.TemporaryDirectory() as td:
                evidence = trial(browser,Path(td),opts.seed+i,width,opts.shots)
                public(evidence)
                print(pack(evidence),flush=True)
        browser.close()
