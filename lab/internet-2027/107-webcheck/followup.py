"""Independent price and disclosure acceptance, real Desktop, one synthetic journal."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import sync_playwright

from desktop import desktop
from route import ADDRESS, BASE, BINARY, Session, Viewer, command, owner, public, register

LAB = Path(__file__).resolve().parent
STOCK = Path('lab/107-stock-browser')
CLOSED = 'Форма недоступна для этого выпуска или мир изменился.'
TITLE = 'Независимая мастерская 107'
SLOT = {'kind':'booking','start_minute':4320,'duration_minutes':35}
OLD_PRICE, NEW_PRICE = 7891, 7906


def link(s, earlier=None):
    req = dict(op='follow',link=earlier) if earlier else dict(op='lookup',address=ADDRESS)
    result = s.api('/api/browser',req,{'X-AIWorld-World':s.wid})
    public(result)
    assert result['world_id'] == s.wid
    return result


def terms(ref, kind, price):
    src = {k:ref[k] for k in ('world_id','site_id','page_id','version','owner_id','published_seq')}
    return dict(title=TITLE,source=src,unit_minor=price,
                service=SLOT if kind == 'booking' else {'kind':kind})


def publish(s, actor, ref, kind, price, previous=None):
    receipt = s.send('forms',actor,intent=dict(kind='publish',previous=previous,terms=terms(ref,kind,price)))
    latest = s.public('forms')['pages']
    found, = [r for r in latest if r['target']['published_seq'] == receipt['revision']]
    assert found['terms'] == terms(ref,kind,price)
    return found['target']


def forms_for(s, actor):
    return s.api('/api/forms/desk',{'world_id':s.wid},{'X-Form-Actor':str(actor)})['entries']


def bind(root, wid, seed, who, site, pid, v):
    ref = dict(world_id=wid,kind='page',id=pid,site_id=site['id'],version=v)
    return owner(root,wid,seed,who,'address',ADDRESS,command('bind',page=ref))['seq']


def browser(ui, version, stock=False):
    p = ui.tab()
    if stock:
        def serve(file):
            def exact_source(route):
                route.fulfill(path=STOCK/file,content_type='text/javascript')
            return exact_source
        for file in ('page.js','view.js'):
            p.route('**/app/browser/'+file,serve(file))
    start = time.monotonic()
    p.goto(ui.base+'/#/browser')
    p.get_by_role('textbox',name='Адрес или название').fill(ADDRESS)
    p.get_by_role('textbox',name='Адрес или название').press('Enter')
    p.get_by_text(f'Публичный выпуск {version}',exact=True).wait_for()
    p.locator('.b101-edition').get_by_text('Проверка живого выпуска.',exact=True).wait_for()
    return p, round((time.monotonic()-start)*1000,2)


def go_form(p, world, target, source_seq, label):
    start = time.monotonic()
    p.get_by_role('button',name=f'{label} · форма №{target["page_id"]}',exact=True).press('Enter')
    p.wait_for_url('**/forms.html?*')
    p.get_by_text('Форма опубликованной страницы',exact=True).wait_for()
    q = parse_qs(urlsplit(p.url).query)
    assert q == {k:[str(v)] for k,v in dict(world_id=world,page_id=target['page_id'],
                                            version=target['version'],source_seq=source_seq).items()}
    assert p.get_by_role('button',name='Войти в режим Бога').count() == 1
    return round((time.monotonic()-start)*1000,2)


def button(p, label):
    p.get_by_role('button',name=label,exact=True).press('Enter')


def participant(p, who):
    p.get_by_label('Житель №',exact=True).fill(str(who))
    button(p,'Войти в режим Бога')
    p.get_by_text('Расписание и ответы',exact=True).wait_for()


def no_form(p):
    p.get_by_text(CLOSED,exact=True).wait_for()
    assert not p.locator('main article, dialog[open]').count()
    assert TITLE not in p.locator('body').inner_text()


def open_archive(ui, site, pid, v):
    p = ui.visit(site_id=site['id'],page_id=pid,version=v)
    p.locator('article h1').get_by_text(TITLE,exact=True).wait_for()
    return p


def archive_anonymous(p, ui, tag):
    p.get_by_text('Владелец не раскрыт',exact=True).wait_for()
    assert not p.get_by_text('Контакт:',exact=False).count()
    assert not p.get_by_text('Автор №',exact=False).count()
    ui.capture(p,tag)


def response_confirm(p, s, who, wanted):
    with p.expect_response(lambda r:r.url.endswith('/api/forms') and r.request.method=='POST') as response:
        button(p,'Подтвердить')
    r = response.value
    q = r.request.post_data_json
    result = r.json()
    assert q['actor'] == who and q['intent']['total_minor'] == wanted
    assert result['accepted'] and result['amount_minor'] == result['cost_minutes'] == 0
    before = s.app.snapshot()
    replay = s.api('/api/forms',q,{'X-Form-Actor':str(who)})
    assert replay['reason'] == 'replayed' and replay['event_refs'] == result['event_refs']
    assert s.app.snapshot() == before
    seq, = result['event_refs']
    assert seq == before['head']
    return seq


def editor_entry(ui, actor, pid):
    p = ui.tab()
    p.goto(ui.base+'/builder.html?'+urlencode(dict(world_id=ui.world,actor=actor)))
    p.get_by_role('button',name=f'Редактор · режим Бога за №{actor}').press('Enter')
    p.get_by_role('button',name='Править',exact=True).press('Enter')
    p.get_by_role('button',name='Сохранить черновик',exact=True).wait_for()
    # #102's editor opens and edits a real page but has no attachment control.
    controls = p.locator('button, input, select, textarea, a').all_text_contents()
    assert not p.locator('a[href^="/forms.html"]').count()
    assert not any('прикрепить форму' in x.lower() or 'привязать форму' in x.lower() for x in controls)
    p.close()
    return 'no_attachment_control'


def switch_check(ui, s, seed, site, pid, book, source_seq):
    """Hold two successful local reads over a real active-world change."""
    a = open_archive(ui,site,pid,2)
    f = ui.tab()
    before = s.app.snapshot()
    query = dict(world_id=s.wid,page_id=book['page_id'],version=book['version'],source_seq=source_seq)
    form_url = '/forms.html?' + urlencode(query)
    archive_holding, form_holding = [], []

    def delay(bucket, route):
        if bucket:
            return route.continue_()
        r = route.fetch(max_redirects=0)
        assert r.ok
        bucket.append((route,r))

    watch = """(sel => {
      window.oldVisible = false;
      new MutationObserver(() => {
        if (document.querySelector(sel)) window.oldVisible = true;
      }).observe(document, {childList:true,subtree:true});
    })"""
    a.route('**/api/builder?*',lambda route:delay(archive_holding,route))
    a.locator('#reload').press('Enter')
    a.get_by_text('Проверяем доступ…').wait_for()
    a.evaluate(watch,'article')
    f.add_init_script(watch + "('main article')")
    f.route('**/api/forms?*',lambda route:delay(form_holding,route))
    f.goto(ui.base+form_url)
    for _ in range(80):
        if archive_holding and form_holding:
            break
        f.wait_for_timeout(20)
    assert len(archive_holding) == len(form_holding) == 1
    assert archive_holding[0][1].json()['data']['title'] == TITLE
    assert form_holding[0][1].json()['pages'][0]['target']['page_id'] == book['page_id']
    assert a.evaluate('window.oldVisible === false') and f.evaluate('window.oldVisible === false')
    new_id = s.app.create(seed+10000)
    assert new_id != s.wid
    other = s.app.snapshot()
    a_route,a_resp = archive_holding[0]
    f_route,f_resp = form_holding[0]
    a_route.fulfill(response=a_resp)
    f_route.fulfill(response=f_resp)
    a.get_by_text('Мир или доступ изменились',exact=False).wait_for()
    no_form(f)
    assert a.evaluate('window.oldVisible === false') and f.evaluate('window.oldVisible === false')
    assert not a.locator('article').count() and TITLE not in a.locator('body').inner_text()
    s.api('/api/forms?'+urlencode(query),expected=409)
    assert s.app.snapshot() == other and other['head'] == 17
    ui.capture(a,'cross-world')
    a.close()
    f.close()
    Session(s.app,s.wid)
    assert s.app.snapshot() == before
    return dict(other=new_id,head=other['head'],archive_flash=False,form_flash=False,recovered=True)


def scenario(bw, root, seed, width, shots):
    with desktop(root,BINARY) as app:
        wid = app.create(seed)
        state = app.api('/api/world')
        assert not state['businesses']
        author, applicant, guest = [r['id'] for r in state['residents']
                                    if r['age'] >= 18 and r['cash_uah'] >= 100][:3]
        start = app.snapshot()
    (root/'.synthetic107').touch()
    site, lease = register(root,wid,seed,author,TITLE)

    def content(price):
        return dict(title=TITLE,blocks=[dict(kind='text',text='Проверка живого выпуска.'),
                    dict(kind='product',title='Материалы',amount_minor=price),
                    dict(kind='schedule',title='Мастерская',start_minute=SLOT['start_minute'],
                         duration_minutes=SLOT['duration_minutes']),
                    dict(kind='contacts',resident_id=author)])

    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        paid_address = app.snapshot()
        assert paid_address['balance_minor'] == start['balance_minor']-100
        pid = s.edit(author,None,'create',site_id=site['id'],route='/start',
                     content=content(OLD_PRICE))['page_id']
        assert s.issue(site,pid,1) is None
        one = s.edit(author,pid,'publish')['revision']
        v1 = s.issue(site,pid,1)
        assert v1['published_seq'] == one and v1['owner_id'] == v1['author'] == author
        book1 = publish(s,author,v1,'booking',OLD_PRICE)
        reply1 = publish(s,author,v1,'application',0)
    bound1 = bind(root,wid,seed,author,site,pid,1)

    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        ui = Viewer(bw,s,width,shots)
        read_start = app.snapshot()
        result = link(s)
        old_link = result['resolution']['link']
        assert old_link['destination'] == dict(world_id=wid,kind='page',id=pid,site_id=site['id'],version=1)
        pointers = result['linked_forms']
        assert pointers['source']['published_seq'] == one and len(pointers['forms']) == 2
        assert app.snapshot() == read_start
        # A/B on identical server and world; only two unmodified #101 JS modules in B.
        plain, _ = browser(ui,1,stock=True)
        assert not plain.locator('button[data-b101=form]').count()
        plain.close()
        page, read_ms = browser(ui,1)
        assert page.locator('button[data-b101=form]').count() == 2
        ui.capture(page,'linked')
        form_ms = go_form(page,wid,reply1,one,'Заявка')
        assert app.snapshot() == read_start
        participant(page,applicant)
        page.get_by_label('Роль').select_option('volunteer')
        button(page,'Проверить условия')
        button(page,'Назад')
        assert app.snapshot() == read_start
        button(page,'Проверить условия')
        request_id = response_confirm(page,s,applicant,0)
        page.get_by_text(f'Записано · событие №{request_id}',exact=False).wait_for()
        ui.capture(page,'receipt')
        page.close()
        page, _ = browser(ui,1)
        go_form(page,wid,book1,one,'Запись')
        participant(page,guest)
        button(page,'Проверить условия')
        assert '78,91' in page.locator('dialog').inner_text()
        stale_head = app.snapshot()
        old = dict(world_id=wid,actor=guest,request_id=f'107-stale-{seed}',
                   expected_revision=stale_head['head'],expected_minute=stale_head['minute'],
                   intent=dict(kind='submit',target=book1,answer={'kind':'booking'},total_minor=OLD_PRICE))
        s.edit(author,pid,'collaborate',editor=guest,allow=True)
        draft = s.edit(guest,pid,'save',content=content(NEW_PRICE))['revision']
        assert link(s,old_link)['linked_forms'] == pointers and s.issue(site,pid,1) == v1
        two = s.edit(author,pid,'publish')['revision']
        current = app.snapshot()
        assert two == draft+1
        assert s.api('/api/forms',old,{'X-Form-Actor':str(guest)})['reason'] == 'stale'
        old_fresh=dict(old,expected_revision=current['head'],expected_minute=current['minute'],
                       request_id=f'107-inactive-{seed}')
        assert s.api('/api/forms',old_fresh,{'X-Form-Actor':str(guest)})['reason'] == 'unavailable'
        assert app.snapshot() == current
        no_form(page)
        ui.capture(page,'old-form-closed')
        page.close()
        assert link(s,old_link)['resolution']['state'] == 'open'
        assert link(s,old_link)['linked_forms'] is None
        v2 = s.issue(site,pid,2)
        assert v2['published_seq'] == two and v2['owner_id'] == author and 'author' not in v2
        assert s.issue(site,pid,1) == v1
        p = open_archive(ui,site,pid,2)
        p.get_by_text('Автор не раскрыт',exact=False).wait_for()
        p.close()
        editor = editor_entry(ui,author,pid)
        book2 = publish(s,author,v2,'booking',NEW_PRICE,book1)
        assert book2['version'] == book1['version']+1
        assert not ui.errors, ui.errors
    bound2 = bind(root,wid,seed,author,site,pid,2)

    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        ui = Viewer(bw,s,width,shots)
        new_link = link(s)['resolution']['link']
        assert new_link['destination']['version'] == 2 and new_link != old_link
        assert link(s,old_link)['resolution']['state'] == 'archived'
        assert s.issue(site,pid,1) == v1
        page,_ = browser(ui,2)
        go_form(page,wid,book2,two,'Запись')
        participant(page,guest)
        button(page,'Проверить условия')
        assert '79,06' in page.locator('dialog').inner_text()
        ui.capture(page,'new-price')
        before = app.snapshot()
        s.send('forms',guest,'price',intent=dict(kind='submit',target=book2,answer={'kind':'booking'},total_minor=OLD_PRICE))
        assert before == app.snapshot()
        booking_id = response_confirm(page,s,guest,NEW_PRICE)
        page.get_by_text('Бронь в расписании',exact=False).wait_for()
        page.close()
        booked = app.snapshot()
        assert booked['balance_minor']==start['balance_minor']-100 and booked['minute']==start['minute']
        assert [e['submission_id'] for e in forms_for(s,author)] == [booking_id,request_id]
        assert len(forms_for(s,applicant)) == len(forms_for(s,guest)) == 1
        assert not ui.errors, ui.errors

    hidden = owner(root,wid,seed,author,'registry',site,command('visibility',visibility='public'))
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        ui = Viewer(bw,s,width,shots)
        assert app.snapshot()['head'] == booked['head']+1 == hidden['seq']
        card, = s.public('builder')['data']
        for pub in (card,s.issue(site,pid,1),s.issue(site,pid,2)):
            assert pub['title'] == TITLE and 'owner_id' not in pub and 'author' not in pub
            assert not any(x['kind']=='contacts' for x in pub.get('content',{}).get('blocks',[]))
        p = open_archive(ui,site,pid,2)
        archive_anonymous(p,ui,'anonymous')
        p.get_by_role('link',name='Выпуск 1',exact=False).press('Enter')
        archive_anonymous(p,ui,'anonymous-earlier')
        p.close()
        pg, _ = browser(ui,2)
        assert not pg.locator('button[data-b101=form]').count()
        pg.close()
        assert link(s,new_link)['resolution']['state']=='open'
        assert link(s,old_link)['resolution']['state']=='archived'
        assert link(s)['linked_forms'] is None and not s.public('forms')['pages']
        assert not ui.errors, ui.errors
    show = owner(root,wid,seed,author,'registry',hidden['receipt']['result'],
                 command('visibility',visibility='public_with_owner'))

    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        ui = Viewer(bw,s,width,shots)
        assert s.issue(site,pid,1)==v1 and s.issue(site,pid,2)==v2
        cross = switch_check(ui,s,seed,site,pid,book2,two)
        p = open_archive(ui,site,pid,1)
        q, _ = browser(ui,2)
        go_form(q,wid,book2,two,'Запись')
        withdrawn = s.edit(author,pid,'withdraw')['revision']
        t = time.monotonic()
        p.get_by_text('Выпуск недоступен',exact=True).wait_for()
        assert not p.locator('article, aside').count()
        ui.capture(p,'withdrawn')
        no_form(q)
        revoked_ms = round((time.monotonic()-t)*1000,2)
        assert link(s,old_link)['resolution']['state']=='archived'
        assert link(s,new_link)['resolution']['state']=='archived'
        assert link(s)['linked_forms'] is None
        assert s.issue(site,pid,1) is None and s.issue(site,pid,2) is None
        assert not s.public('forms')['pages'] and [e['submission_id'] for e in forms_for(s,author)] == [booking_id,request_id]
        p.close()
        q.close()
        end=app.snapshot()
        assert end['balance_minor']==start['balance_minor']-100 and end['head']==withdrawn
        assert not ui.errors, ui.errors
    with desktop(root,BINARY) as app:
        s = Session(app,wid)
        assert end == app.snapshot()
        assert s.issue(site,pid,1) is None and s.issue(site,pid,2) is None
        assert [e['submission_id'] for e in forms_for(s,author)] == [booking_id,request_id]
    # Extract only sequence, kind and operation from the actual read-only SQLite cursor.
    db = root/'worlds'/wid/'world.db'
    trace = []
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        rows = list(conn.execute('SELECT seq,kind,t,payload FROM events ORDER BY seq'))
    assert len(rows) == end['head']
    for seq,category,minute,payload in rows:
        if seq <= start['head']:
            continue
        assert minute == start['minute']
        rec = json.loads(payload)['record']
        req = rec['command' if category=='site_form' else 'request']
        action = req['intent' if category=='site_form' else 'action']
        assert req['world_id'] == wid and req['expected_revision'] == seq-1
        if seq in (request_id,booking_id):
            assert action['total_minor'] == (0 if seq==request_id else NEW_PRICE)
            assert req['actor'] == (applicant if seq==request_id else guest)
        trace.append([seq,category,action['kind']])
    report = dict(seed=seed,width=width,world_id=wid,initial=start,final=end,site=site['id'],page=pid,publication1=one,
                  publication2=two,lease=lease,binding1=bound1,binding2=bound2,application=request_id,booking=booking_id,
                  hide=hidden['seq'],show=show['seq'],withdrawn=withdrawn,read_ms=read_ms,form_ms=form_ms,
                  revoked_ms=revoked_ms,old_minor=OLD_PRICE,new_minor=NEW_PRICE,form_minor=0,lease_minor=100,
                  owner_hidden=True,with_owner_restored=True,old_version_pinned=True,retained_receipts=2,
                  old_quote_rejected=['stale','unavailable','price'],current_booking_replayed=True,
                  stock_form_buttons=0,mounted_form_buttons=2,
                  editor=editor,cross=cross,trace=trace,
                  journal_sha256=hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest())
    public(report)
    return report


if __name__ == '__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--seed',type=int,required=True)
    ap.add_argument('--widths',type=int,nargs='+',default=[390,1440])
    ap.add_argument('--shots',type=Path)
    args=ap.parse_args()
    assert __debug__ and args.widths and BASE.is_file() and BINARY.is_file()
    assert Path('pins.json').read_bytes() == (LAB/'manifest-followup.json').read_bytes()
    with sync_playwright() as pw:
        bw=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
        for i,width in enumerate(args.widths):
            with tempfile.TemporaryDirectory(prefix='net107-follow-') as td:
                print(json.dumps(scenario(bw,Path(td),args.seed+i,width,args.shots),ensure_ascii=False),flush=True)
        bw.close()
