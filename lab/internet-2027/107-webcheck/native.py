"""Independent #107 acceptance of native Attach using actual R6 controls.

No linked Terms are ever published by the fixture. It prepares a real
synthetic site, draft, address and pre-existing autonomous forms only.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

from desktop import desktop
from followup import (SLOT, TITLE, archive_anonymous, bind, browser, button, forms_for, go_form,
                      link, no_form, open_archive, participant, response_confirm, switch_check)
from route import BINARY, Session, Viewer, command, owner, public, register

LAB = Path(__file__).resolve().parent
EARLIER, LATER = 9297, 9413


def source(issue):
    return {k:issue[k] for k in ('world_id','site_id','page_id','owner_id','version','published_seq')}


def form(s, fid):
    row, = s.public('forms',page_id=fid)['pages']
    return row


def standalone(s, who, kind, price):
    semantics = SLOT if kind == 'booking' else dict(kind=kind)
    terms = dict(title=TITLE,source=None,unit_minor=price,service=semantics)
    fid = s.send('forms',who,intent=dict(kind='publish',previous=None,terms=terms))['revision']
    row = form(s,fid)
    assert row['terms'] == terms and row['target']['version'] == 1
    return row['target']


def editor(ui, who):
    p = ui.tab()
    p.goto(ui.base+'/builder.html?world_id='+ui.world+'&actor='+str(who))
    button(p,'Редактор · режим Бога за №'+str(who))
    button(p,'Править')
    p.get_by_role('button',name='Сохранить черновик',exact=True).wait_for()
    return p


def publish(ui, s, who, pid):
    p = editor(ui,who)
    before = s.app.snapshot()
    button(p,'Опубликовать')
    with p.expect_response(lambda r:r.url.endswith('/api/builder') and r.request.method=='POST') as event:
        button(p,'Подтвердить')
    res = event.value
    q = res.request.post_data_json
    assert q['world_id']==s.wid and q['actor']==who and q['target']==pid and q['action']=={'kind':'publish'}
    receipt = res.json()
    seq, = receipt['event_refs']
    assert receipt['accepted'] and seq == before['head']+1
    p.get_by_text(f'Записано · событие {seq}',exact=True).wait_for()
    assert s.app.snapshot()['balance_minor']==before['balance_minor']
    p.close()
    return seq


def eligible(s, who, issue):
    r = s.api('/api/forms/attachment-options',{'source':issue},{'X-Form-Actor':str(who)})
    detail = s.app.snapshot()
    assert r['world_id'] == s.wid and r['source'] == issue
    assert r['revision'] == detail['head'] and r['minute'] == detail['minute']
    assert set(r)=={'world_id','revision','minute','source','options'}
    return r['options']


def attach(ui, s, who, target, issue, exact_ids, lost=False, frame=None):
    pg = editor(ui,who)
    version = issue['version']
    name = f'Прикрепить к выпуску {version}'
    choices = pg.get_by_label('Существующая форма',exact=True)
    choices.wait_for()
    assert choices.input_value()=='' and pg.get_by_role('button',name=name,exact=True).is_disabled()
    ids = choices.locator('option').evaluate_all('(xs)=>xs.map(x=>x.value)')
    assert ids[0]=='' and sorted(map(int,ids[1:]))==sorted(exact_ids),ids
    choices.select_option(str(target['page_id']))
    before = s.app.snapshot()
    button(pg,name)
    assert str(target['page_id']) in pg.locator('dialog').inner_text()
    if frame:
        ui.capture(pg,frame)
    button(pg,'Отмена')
    assert s.app.snapshot()==before
    attempts = []
    expected = dict(kind='attach',target=target,source=issue)

    def track(route):
        req = route.request.post_data_json
        assert req['intent']==expected and req['actor']==who and req['world_id']==s.wid
        attempts.append(route.request.post_data)
        if lost and len(attempts)==1:
            response=route.fetch(max_redirects=0)
            assert response.ok and response.json()['event_refs']==[before['head']+1]
            route.abort()
        else:
            route.continue_()

    pg.route('**/api/forms',track)
    button(pg,name)
    button(pg,'Подтвердить')
    seq = before['head']+1
    if lost:
        pg.get_by_text('Нет подтверждения прикрепления.',exact=False).wait_for()
        assert s.app.snapshot()['head']==seq
        button(pg,'Повторить прикрепление')
    prefix = 'Уже прикреплено' if lost else 'Форма прикреплена'
    pg.get_by_text(f'{prefix} · выпуск {version} · событие {seq}',exact=True).wait_for()
    assert len(attempts)==(2 if lost else 1) and attempts[0]==attempts[-1]
    state = s.app.snapshot()
    assert state['head']==seq and state['balance_minor']==before['balance_minor'] and state['minute']==before['minute']
    after = form(s,target['page_id'])
    assert after['target']['page_id']==target['page_id'] and after['target']['version']==target['version']+1
    assert after['target']['published_seq']==seq and after['terms']['source']==issue
    pg.close()
    return after['target']


def hold_price(s, ui, target, seq, guest):
    p, _ = browser(ui,1)
    go_form(p,s.wid,target,seq,'Запись')
    participant(p,guest)
    button(p,'Проверить условия')
    assert '92,97' in p.locator('dialog').inner_text()
    head=s.app.snapshot()
    old=dict(world_id=s.wid,actor=guest,expected_revision=head['head'],expected_minute=head['minute'],
             request_id='old-native-107',intent=dict(kind='submit',target=target,answer=dict(kind='booking'),
                                                    total_minor=EARLIER))
    return p,old


def demo(bw, root, seed, width, shots, browser_native=False):
    with desktop(root,BINARY) as app:
        wid=app.create(seed)
        w=app.api('/api/world')
        assert not w['businesses']
        founder,reader,editor_id=[r['id'] for r in w['residents'] if r['age']>=18 and r['cash_uah']>=100][:3]
        start=app.snapshot()
    (root/'.synthetic107').touch()
    site,lease=register(root,wid,seed,founder,TITLE)

    def content(price):
        return dict(title=TITLE,blocks=[dict(kind='text',text='Проверка живого выпуска.'),
            dict(kind='product',title='Материалы',amount_minor=price),
            dict(kind='schedule',title='Мастерская',start_minute=SLOT['start_minute'],
                 duration_minutes=SLOT['duration_minutes']),dict(kind='contacts',resident_id=founder)])

    with desktop(root,BINARY) as app:
        s=Session(app,wid); ui=Viewer(bw,s,width,shots)
        pid=s.edit(founder,None,'create',site_id=site['id'],route='/start',content=content(EARLIER))['page_id']
        old_book=standalone(s,founder,'booking',EARLIER)
        application=standalone(s,founder,'application',0)
        assert s.issue(site,pid,1) is None
        seq1=publish(ui,s,founder,pid)
        one=s.issue(site,pid,1); ref1=source(one)
        assert ref1['published_seq']==seq1
        assert not eligible(s,reader,ref1)
        assert {x['target']['page_id'] for x in eligible(s,founder,ref1)} == {old_book['page_id'],application['page_id']}
    bind1=bind(root,wid,seed,founder,site,pid,1)

    with desktop(root,BINARY) as app:
        s=Session(app,wid); ui=Viewer(bw,s,width,shots)
        baseline=app.snapshot()
        first_link=link(s)['resolution']['link']
        assert first_link['destination']['version']==1 and link(s)['linked_forms'] is None
        p,_=browser(ui,1)
        assert not p.locator('button[data-b101=form]').count() and app.snapshot()==baseline
        p.close()
        b1=attach(ui,s,founder,old_book,ref1,[old_book['page_id'],application['page_id']],lost=True,frame='native-editor')
        a1=attach(ui,s,founder,application,ref1,[application['page_id']])
        assert len(link(s)['linked_forms']['forms'])==2 and not eligible(s,founder,ref1)
        snapshot=app.snapshot()
        if not browser_native:
            stock,_=browser(ui,1,stock=True)
            assert not stock.locator('button[data-b101=form]').count() and app.snapshot()==snapshot
            stock.close()
        p,open_ms=browser(ui,1)
        assert p.locator('button[data-b101=form]').count()==2
        ui.capture(p,'site-linked')
        followed, checked, opened, flow = [], [], [], []
        def watch(req):
            u=urlsplit(req.url)
            if u.path=='/api/browser' and req.method=='POST':
                data=req.post_data_json
                if data.get('op')=='follow':
                    followed.append(data['link'])
                    flow.append('follow')
            if u.path=='/api/forms' and req.method=='GET':
                checked.append((parse_qs(u.query), bool(req.headers.get('x-form-actor'))))
                flow.append('card')
            if u.path=='/forms.html' and req.is_navigation_request():
                opened.append(parse_qs(u.query))
                flow.append('navigation')
        p.on('request',watch)
        form_ms=go_form(p,wid,a1,seq1,'Заявка')
        p.remove_listener('request',watch)
        if browser_native:
            query={k:[str(v)] for k,v in dict(world_id=wid,page_id=a1['page_id'],
                                            version=a1['version'],source_seq=seq1).items()}
            # Need a read of the precise unauthenticated card before opening it.
            # Record order on the actual request stream below, not a mocked reply.
            assert len(followed)>=2 and all(v==first_link for v in followed)
            assert checked and all(q==query and not actor for q,actor in checked) and opened == [query]
            assert flow[0]=='follow' and flow.index('card') < flow.index('navigation')
        assert app.snapshot()==snapshot
        participant(p,reader)
        p.get_by_label('Роль').select_option('volunteer')
        button(p,'Проверить условия')
        applicant=response_confirm(p,s,reader,0)
        p.get_by_text(f'Записано · событие №{applicant}',exact=False).wait_for()
        ui.capture(p,'receipt')
        saved,=forms_for(s,reader)
        p.close()

        p,old=hold_price(s,ui,b1,seq1,editor_id)
        s.edit(founder,pid,'collaborate',editor=editor_id,allow=True)
        s.edit(editor_id,pid,'save',content=content(LATER))
        assert link(s,first_link)['linked_forms'] is not None and s.issue(site,pid,1)==one
        seq2=publish(ui,s,founder,pid)
        now=app.snapshot()
        hdr={'X-Form-Actor':str(editor_id)}
        assert s.api('/api/forms',old,hdr)['reason']=='stale'
        old.update(request_id='old-edition-native-107',expected_revision=now['head'])
        assert s.api('/api/forms',old,hdr)['reason']=='unavailable' and app.snapshot()==now
        no_form(p); ui.capture(p,'old-price');p.close()
        assert link(s,first_link)['resolution']['state']=='open' and link(s,first_link)['linked_forms'] is None
        two=s.issue(site,pid,2); ref2=source(two)
        assert two['published_seq']==seq2 and 'author' not in two and two['owner_id']==founder
        newer=standalone(s,founder,'booking',LATER)
        allowed=eligible(s,founder,ref2)
        assert sorted(x['target']['page_id'] for x in allowed)==sorted([a1['page_id'],newer['page_id']])
        assert all(x['target']['page_id']!=b1['page_id'] for x in allowed)
        b2=attach(ui,s,founder,newer,ref2,[a1['page_id'],newer['page_id']],frame='native-new-quote')
        a2=attach(ui,s,founder,a1,ref2,[a1['page_id']])
        assert forms_for(s,reader)==[saved] and saved['submission_id']==applicant
        assert not ui.errors,ui.errors
    bind2=bind(root,wid,seed,founder,site,pid,2)

    with desktop(root,BINARY) as app:
        s=Session(app,wid); ui=Viewer(bw,s,width,shots)
        second_link=link(s)['resolution']['link']
        assert link(s,first_link)['resolution']['state']=='archived'
        assert second_link['destination']['version']==2 and s.issue(site,pid,1)==one
        p,_=browser(ui,2)
        go_form(p,wid,a2,seq2,'Заявка')
        duplicate=s.send('forms',reader,'duplicate',intent=dict(kind='submit',target=a2,
              answer=dict(kind='application',role='participant'),total_minor=0))
        assert not duplicate['event_refs']
        p.close()
        p,_=browser(ui,2)
        go_form(p,wid,b2,seq2,'Запись')
        participant(p,editor_id)
        button(p,'Проверить условия')
        assert '94,13' in p.locator('dialog').inner_text()
        ui.capture(p,'new-price')
        before=app.snapshot()
        s.send('forms',editor_id,'price',intent=dict(kind='submit',target=b2,
              answer=dict(kind='booking'),total_minor=EARLIER))
        assert app.snapshot()==before
        booking=response_confirm(p,s,editor_id,LATER)
        p.get_by_text('Бронь в расписании',exact=False).wait_for()
        p.close()
        assert app.snapshot()['balance_minor']==start['balance_minor']-100
        assert [e['submission_id'] for e in forms_for(s,founder)]==[booking,applicant]
        assert not ui.errors,ui.errors

    hidden=owner(root,wid,seed,founder,'registry',site,command('visibility',visibility='public'))
    with desktop(root,BINARY) as app:
        s=Session(app,wid);ui=Viewer(bw,s,width,shots)
        card,=s.public('builder')['data']
        for r in (card,s.issue(site,pid,1),s.issue(site,pid,2)):
            assert r['title']==TITLE and 'owner_id' not in r and 'author' not in r
            assert not any(b['kind']=='contacts' for b in r.get('content',{}).get('blocks',[]))
        assert not eligible(s,founder,ref2) and not s.public('forms')['pages']
        assert link(s,second_link)['resolution']['state']=='open' and link(s)['linked_forms'] is None
        a=open_archive(ui,site,pid,2);archive_anonymous(a,ui,'anonymous');a.close()
        p,_=browser(ui,2);assert not p.locator('button[data-b101=form]').count();p.close()
        assert not ui.errors,ui.errors
    restored=owner(root,wid,seed,founder,'registry',hidden['receipt']['result'],
                   command('visibility',visibility='public_with_owner'))

    with desktop(root,BINARY) as app:
        s=Session(app,wid);ui=Viewer(bw,s,width,shots)
        assert s.issue(site,pid,1)==one and s.issue(site,pid,2)==two
        cross=switch_check(ui,s,seed,site,pid,b2,seq2)
        a=open_archive(ui,site,pid,1)
        p,_=browser(ui,2);go_form(p,wid,b2,seq2,'Запись')
        withdrawn=s.edit(founder,pid,'withdraw')['revision']
        a.get_by_text('Выпуск недоступен',exact=True).wait_for()
        assert not a.locator('article, aside').count()
        ui.capture(a,'withdrawn')
        no_form(p)
        assert link(s,second_link)['resolution']['state']=='archived' and link(s)['linked_forms'] is None
        assert s.issue(site,pid,1) is None and s.issue(site,pid,2) is None
        assert not s.public('forms')['pages'] and forms_for(s,reader)==[saved]
        end=app.snapshot()
        a.close();p.close()
        assert not ui.errors,ui.errors
    with desktop(root,BINARY) as app:
        s=Session(app,wid)
        assert app.snapshot()==end and end['balance_minor']==start['balance_minor']-100
        assert [e['submission_id'] for e in forms_for(s,founder)]==[booking,applicant]
        assert forms_for(s,reader)==[saved] and s.issue(site,pid,2) is None

    trace=[]
    db=root/'worlds'/wid/'world.db'
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        records=list(conn.execute('SELECT seq,kind,t,payload FROM events ORDER BY seq'))
    assert len(records)==end['head'] and [r[0] for r in records]==list(range(1,end['head']+1))
    for seq,kind,minute,payload in records[start['head']:]:
        rec=json.loads(payload)['record']
        req=rec['command' if kind=='site_form' else 'request']
        a=req['intent' if kind=='site_form' else 'action']
        assert req['world_id']==wid and req['expected_revision']==seq-1 and minute==0
        if kind=='site_form' and a['kind']=='publish':
            assert a['terms']['source'] is None, 'no synthetic linked form'
        if kind=='site_form' and a['kind']=='attach':
            assert set(a)=={'kind','target','source'}
            assert a['source']['published_seq']==(seq1 if seq<seq2 else seq2)
        trace.append([seq,kind,a['kind']])
    return dict(seed=seed,width=width,world_id=wid,begin=start,end=end,site=site['id'],page=pid,lease=lease,
                pub1=seq1,pub2=seq2,bind1=bind1,bind2=bind2,attach=[b1['published_seq'],a1['published_seq'],
                b2['published_seq'],a2['published_seq']],receipts=[applicant,booking],
                hidden=hidden['seq'],restored=restored['seq'],withdrawn=withdrawn,stock_buttons=None if browser_native else 0,
                mounted_buttons=2,price_minor=[EARLIER,LATER],refused=['stale','unavailable','price'],
                replayed_attach=True,reused_application_denied=True,preserved_original_receipt=True,
                cross=cross,open_ms=open_ms,form_ms=form_ms,trace=trace,
                **(dict(browser_client='pinned-native',click_flow=flow) if browser_native else {}),
                sha256=hashlib.sha256(json.dumps(records,ensure_ascii=False).encode()).hexdigest())


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--seed',type=int,required=True)
    ap.add_argument('--widths',type=int,nargs='+',default=[390,1440])
    ap.add_argument('--shots',type=Path)
    ap.add_argument('--browser-native',action='store_true')
    opt=ap.parse_args()
    assert __debug__ and BINARY.is_file() and opt.widths
    pin='manifest-browser-native.json' if opt.browser_native else 'manifest-native.json'
    assert Path('pins.json').read_bytes()==(LAB/pin).read_bytes()
    if opt.browser_native:
        assert not Path('lab/107-stock-browser').exists()
        assert Path('viewer/app/browser/form-links.js').is_file()
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
        for i,width in enumerate(opt.widths):
            with tempfile.TemporaryDirectory(prefix='net107-native-') as td:
                r=demo(b,Path(td),opt.seed+i,width,opt.shots,opt.browser_native)
                public(r)
                print(json.dumps(r,ensure_ascii=False),flush=True)
        b.close()
