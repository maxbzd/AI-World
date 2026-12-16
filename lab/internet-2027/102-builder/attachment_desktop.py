"""Normal local UI: bind an existing form, submit, reattach, revoke, reopen."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright

PART = Path('lab/internet-2027/107-webcheck')
TITLE = 'Городской пленэр'
STORY = 'Заявки на занятие в городской мастерской.'
SECOND = 'Занятие начнётся с этюдов набережной.'
FORM_CLOSED = 'Форма недоступна для этого выпуска или мир изменился.'


def press(p, label):
    p.get_by_role('button', name=label, exact=True).press('Enter')


def open_editor(ui, actor):
    p = ui.tab()
    p.goto(ui.base+'/#/people?r='+str(actor))
    p.get_by_role('link',name='Сайты мира',exact=True).press('Enter')
    press(p, f'Редактор · режим Бога за №{actor}')
    press(p,'Править')
    p.get_by_role('button',name='Сохранить черновик',exact=True).wait_for()
    return p


def change_builder(p, host, label):
    next_seq = host.snapshot()['head']+1
    press(p,label)
    press(p,'Подтвердить')
    p.get_by_text(f'Записано · событие {next_seq}',exact=True).wait_for()
    assert host.snapshot()['head']==next_seq
    return next_seq


def native_attachment(p, host, target, source, lost, capture):
    version = source['version']
    page = target['page_id']
    action = f'Прикрепить к выпуску {version}'
    button = p.get_by_role('button',name=action,exact=True)
    box = p.get_by_label('Существующая форма',exact=True)
    p.get_by_role('heading',name=f'Форма для выпуска {version}',exact=True).wait_for()
    assert button.is_disabled()
    observed = box.locator('option').evaluate_all('(xs)=>xs.map(x=>x.value)')
    assert observed == ['',str(page)], (box.count(), p.locator('.attachment select option').evaluate_all('(xs)=>xs.map(x=>x.value)'), observed, page)
    box.select_option(str(page))
    capture(p,f'owner-{version}')
    before=host.snapshot()
    press(p,action)
    press(p,'Отмена')
    assert host.snapshot()==before

    sent=[]
    wire=[]
    def transport(route):
        req = route.request.post_data_json
        assert req['intent']=={'kind':'attach','target':target,'source':source}
        sent.append(req)
        wire.append(route.request.post_data)
        if lost and len(sent)==1:
            res=route.fetch(max_redirects=0)
            assert res.ok and res.json()['accepted']
            route.abort()
        else:
            route.continue_()
    p.route('**/api/forms',transport)
    try:
        press(p,action)
        press(p,'Подтвердить')
        seq=before['head']+1
        if lost:
            p.get_by_text('Нет подтверждения прикрепления.',exact=False).wait_for()
            assert host.snapshot()['head']==seq
            press(p,'Повторить прикрепление')
            expected='Уже прикреплено'
        else:
            expected='Форма прикреплена'
        p.get_by_text(f'{expected} · выпуск {version} · событие {seq}',exact=True).wait_for()
        assert len(sent)==(2 if lost else 1) and sent[0]==sent[-1]
        assert wire[0] and wire[0]==wire[-1]
        assert host.snapshot()['head']==seq
        assert host.snapshot()['balance_minor']==before['balance_minor']
        return seq
    finally:
        p.unroute('**/api/forms',transport)


def exact_source(pub):
    keys = ('world_id','site_id','page_id','owner_id','version','published_seq')
    return {k:pub[k] for k in keys}


def browser_page(ui, address, version, text):
    p = ui.tab()
    p.goto(ui.base+'/#/browser')
    i=p.get_by_role('textbox',name='Адрес или название')
    i.fill(address)
    i.press('Enter')
    p.get_by_text(f'Публичный выпуск {version}',exact=True).wait_for()
    p.locator('.b101-edition').get_by_text(text,exact=True).wait_for()
    return p


def active_version(session, form_id):
    entries = session.public('forms',page_id=form_id)['pages']
    [row] = entries
    return row['target']


def scenario(bw, profile, seed, width, shots):
    # These are the pinned #107 fixture helpers from the disposable recipe.
    # Only prepare an existing form, website and address. The attachment itself
    # must be selected in our actual editor, never manufactured during setup.
    from desktop import desktop
    from route import ADDRESS, BINARY, Session, Viewer, command, owner, register
    from followup import bind, forms_for, go_form, link, participant, response_confirm

    with desktop(profile,BINARY) as app:
        wid=app.create(seed)
        state=app.api('/api/world')
        assert not state['businesses'] and all(not r.get('real') for r in state['residents'])
        author, editor, applicant, guest = [r['id'] for r in state['residents'] if r['age']>=18][:4]
        initial=app.snapshot()
    (profile/'.synthetic107').touch()
    site, lease=register(profile,wid,seed,author,TITLE)
    with desktop(profile,BINARY) as app:
        s=Session(app,wid)
        # Same title on a second person's form verifies that the picker
        # shows the owner's exact eligible variant, not a title match.
        terms=dict(title=TITLE, unit_minor=0, source=None, service={'kind':'application'})
        guest_form=s.send('forms',guest,intent=dict(kind='publish',previous=None,terms=terms))['revision']
        form_id=s.send('forms',author,intent=dict(kind='publish',previous=None,terms=terms))['revision']
        original=active_version(s,form_id)
        assert original['version']==1 and original['owner_id']==author
        old=s.send('forms',guest,intent=dict(kind='submit',target=original,
                             answer={'kind':'application','role':'participant'},total_minor=0))['revision']
        content=dict(title=TITLE,blocks=[{'kind':'text','text':STORY},{'kind':'contacts','resident_id':author}])
        pid=s.edit(author,None,'create',site_id=site['id'],route='/start',content=content)['page_id']
        s.edit(author,pid,'collaborate',editor=editor,allow=True)
        ui=Viewer(bw,s,width,shots)
        p=open_editor(ui,author)
        assert not p.get_by_label('Существующая форма').count()
        pub1=change_builder(p,app,'Опубликовать')
        source1=exact_source(s.issue(site,pid,1))
        assert source1['published_seq']==pub1
        attached1=native_attachment(p,app,original,source1,True,ui.capture)
        form1=active_version(s,form_id)
        assert form1['version']==2 and form1['published_seq']==attached1
        assert active_version(s,guest_form)['version']==1
        assert [x['submission_id'] for x in forms_for(s,guest)]==[old]
        p.close()
        assert not ui.errors,ui.errors
    bound1=bind(profile,wid,seed,author,site,pid,1)

    with desktop(profile,BINARY) as app:
        s=Session(app,wid)
        ui=Viewer(bw,s,width,shots)
        previous_link=link(s)['resolution']['link']
        t=time.monotonic()
        v=browser_page(ui,ADDRESS,1,STORY)
        viewer_ms=round((time.monotonic()-t)*1000,2)
        assert v.locator('button[data-b101=form]').count()==1
        ui.capture(v,'viewer-1')
        form_ms=go_form(v,wid,form1,pub1,'Заявка')
        participant(v,applicant)
        v.get_by_label('Роль').select_option('volunteer')
        press(v,'Проверить условия')
        submission=response_confirm(v,s,applicant,0)
        v.get_by_text(f'Записано · событие №{submission}',exact=False).wait_for()
        ui.capture(v,'receipt')
        prior_url=v.url.removeprefix(ui.base)

        c=open_editor(ui,editor)
        assert not c.get_by_label('Существующая форма').count()
        c.locator('textarea[name=text]').fill(SECOND)
        change_builder(c,app,'Сохранить черновик')
        c.close()
        assert link(s,previous_link)['linked_forms'] is not None
        p=open_editor(ui,author)
        pub2=change_builder(p,app,'Опубликовать')
        source2=exact_source(s.issue(site,pid,2))
        assert source2['published_seq']==pub2
        assert 'author' not in s.issue(site,pid,2)
        assert link(s,previous_link)['linked_forms'] is None
        assert link(s,previous_link)['resolution']['state']=='open'
        v.get_by_text(FORM_CLOSED,exact=True).wait_for()
        assert not v.locator('main article, dialog[open]').count()
        ui.capture(v,'old-form-closed')
        v.close()
        attached2=native_attachment(p,app,form1,source2,False,ui.capture)
        form2=active_version(s,form_id)
        assert form2['version']==3 and form2['published_seq']==attached2
        # Earlier personal answers and their original exact form version remain.
        assert [e['submission_id'] for e in forms_for(s,applicant)]==[submission]
        s.send('forms',applicant,'duplicate',intent=dict(kind='submit',target=form2,
            answer={'kind':'application','role':'volunteer'},total_minor=0))
        assert app.snapshot()['balance_minor']==initial['balance_minor']-100
        p.close()
        assert not ui.errors,ui.errors
    bound2=bind(profile,wid,seed,author,site,pid,2)

    with desktop(profile,BINARY) as app:
        s=Session(app,wid)
        ui=Viewer(bw,s,width,shots)
        assert link(s,previous_link)['resolution']['state']=='archived'
        assert s.issue(site,pid,1)['published_seq']==pub1
        v=browser_page(ui,ADDRESS,2,SECOND)
        assert v.locator('button[data-b101=form]').count()==1
        ui.capture(v,'viewer-2')
        go_form(v,wid,form2,pub2,'Заявка')
        final_form_path=v.url.removeprefix(ui.base)
        assert final_form_path != prior_url
        v.close()
        assert not ui.errors,ui.errors
    hidden=owner(profile,wid,seed,author,'registry',site,command('visibility',visibility='public'))

    with desktop(profile,BINARY) as app:
        s=Session(app,wid)
        ui=Viewer(bw,s,width,shots)
        reopened=app.snapshot()
        assert reopened['head']==hidden['seq'] and reopened['head']==bound2+1
        assert reopened['balance_minor']==initial['balance_minor']-100 and reopened['minute']==initial['minute']
        for version in (1,2):
            released=s.issue(site,pid,version)
            assert released['title']==TITLE and 'owner_id' not in released and 'author' not in released
            assert not any(b['kind']=='contacts' for b in released['content']['blocks'])
        r=browser_page(ui,ADDRESS,2,SECOND)
        assert not r.locator('button[data-b101=form]').count()
        ui.capture(r,'anonymous')
        r.goto(ui.base+final_form_path)
        r.get_by_text(FORM_CLOSED,exact=True).wait_for()
        assert not r.locator('main article, dialog[open]').count()
        assert [e['submission_id'] for e in forms_for(s,applicant)]==[submission]
        assert old in [e['submission_id'] for e in forms_for(s,guest)]
        assert app.snapshot()==reopened and not ui.errors,ui.errors
        r.close()
    db=profile/'worlds'/wid/'world.db'
    trace=[]
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        for seq, kind, raw in conn.execute('SELECT seq,kind,payload FROM events WHERE seq>? ORDER BY seq',
                                           [initial['head']]):
            x=json.loads(raw)['record']
            cmd=x['command'] if kind=='site_form' else x['request']
            action=cmd['intent'] if kind=='site_form' else cmd['action']
            assert cmd['world_id']==wid and cmd['expected_revision']==seq-1
            trace.append([seq,kind,action['kind']])
    assert [entry[0] for entry in trace if entry[1:]==['site_form','attach']]==[attached1,attached2]
    assert [entry[0] for entry in trace if entry[1:]==['site_form','submit']]==[old,submission]
    return dict(seed=seed,width=width,site=site['id'],page=pid,form=form_id,
                published=[pub1,pub2],attachments=[attached1,attached2],form_versions=[1,2,3],
                address=[lease,bound1,bound2],application=submission,prefilled_personal_receipt=old,
                hide=hidden['seq'],viewer_ms=viewer_ms,form_ms=form_ms,
                same_form=True,exact_repeat=True,duplicate_blocked=True,reopen_ok=True,
                anonymous_no_form=True,form_minor=0,virtual_address_minor=100,trace=trace)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('assembly',type=Path)
    ap.add_argument('--seed',type=int,required=True)
    ap.add_argument('--widths',type=int,nargs='+',default=[390,1440])
    ap.add_argument('--shots',type=Path)
    args=ap.parse_args()
    sys.path.insert(0,str(args.assembly.resolve()/'recipe'/PART))
    # The imported fixture declares BASE; this route never uses its base binary.
    os.environ.setdefault('BASE',os.environ['AIWORLD_BINARY'])
    with sync_playwright() as pw:
        bw=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'),
                              args=['--disable-dev-shm-usage'])
        for i,width in enumerate(args.widths):
            with tempfile.TemporaryDirectory(prefix='builder102-attach-') as td:
                print(json.dumps(scenario(bw,Path(td),args.seed+i,width,args.shots),ensure_ascii=False),flush=True)
        bw.close()
