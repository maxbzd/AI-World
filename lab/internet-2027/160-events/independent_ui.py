"""Independent reviewer protocol. Only local paths/arguments are parameterized."""
import os,sys,pathlib,subprocess,hashlib,json,time,uuid,socket,tempfile,urllib.request,contextlib
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('--root',type=pathlib.Path,required=True)
parser.add_argument('--app',type=pathlib.Path,required=True)
parser.add_argument('--expected-sha',default='f7dfdec3542da0a8bcd0c5762bde8b8b7279a363')
parser.add_argument('--expected-app-sha256',required=True,help='Pass the digest of the approved app build')
parser.add_argument('--out',type=pathlib.Path,required=True)
opts=parser.parse_args();r=opts.root.resolve();binary=opts.app.resolve()
head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=r,text=True).strip()
assert head==opts.expected_sha
assert subprocess.check_output(['git','diff','--name-only',head,'--','app/ui'],cwd=r)==b''
h=hashlib.file_digest(binary.open('rb'),'sha256').hexdigest();assert h==opts.expected_app_sha256
out=opts.out.resolve();out.mkdir(parents=True,exist_ok=True);seed=160843
def blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
origin=f'http://127.0.0.1:{port}'
def local(path,body=None):
    rq=urllib.request.Request(origin+path,data=json.dumps(body).encode() if body is not None else None,headers={'X-AIWorld':'1','content-type':'application/json'})
    with urllib.request.urlopen(rq,timeout=15) as f:return json.load(f)
def say(**kw): print(json.dumps(kw,ensure_ascii=False),flush=True)
with tempfile.TemporaryDirectory(prefix='r6-qa160-') as d,sync_playwright() as pw:
    proc=subprocess.Popen([str(binary),'--no-browser','--session-settings','--port',str(port),'--data',d],cwd=r,env={**os.environ,'AIWORLD_HOME':str(r)},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(90):
            try:local('/app/api/worlds');break
            except OSError:time.sleep(.1)
        local('/app/api/settings',{'mode':'mock','check_updates':False})
        w=local('/app/api/worlds',{'name':'Независимая афиша','seed':seed,'residents':32,'open':False})['id']
        end=f'/app/api/worlds/{w}/concert160'; endpoint=origin+end
        people=local(end,{'type':'view','actor':0})['people'];b=people[0]['id'];c=next(i['id'] for i in people if i['id']!=b and (i['city'],i['district'])==(people[0]['city'],people[0]['district']));a=next(i['id'] for i in people if i['city']==people[0]['city'] and i['district']!=people[0]['district']);single=next(i['id'] for i in people if sum(q['city']==i['city'] for q in people)==1); samecity=[i['id'] for i in people if i['id']!=b and i['city']==people[0]['city']]
        browser=pw.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--disable-background-networking','--disable-component-update','--no-first-run','--disable-gpu'])
        ctx=browser.new_context(service_workers='block'); pg=ctx.new_page();pg.set_default_timeout(8000)
        sent=[];blocked=[];errs=[];assets={};targets={'menu.js','concert160.html','concert160.js'}
        def guard(rt):
            if rt.request.url.startswith(origin+'/'):rt.continue_()
            else:blocked.append(rt.request.url);rt.abort()
        ctx.route('**/*',guard)
        def onresponse(resp):
            fn=pathlib.PurePosixPath(urlparse(resp.url).path).name
            if fn in targets and resp.ok:
                digest=blob(resp.body()); assert digest==subprocess.check_output(['git','rev-parse',head+':app/ui/'+fn],cwd=r,text=True).strip(),fn
                assets[fn]=digest
        pg.on('response',onresponse);pg.on('pageerror',lambda e:errs.append(str(e)))
        def onrequest(req):
            if req.url==endpoint and req.method=='POST':sent.append(req.post_data_json)
        pg.on('request',onrequest)
        pg.goto(origin+'/menu/#worlds');pg.get_by_role('button',name='Афиша',exact=True).click()
        pg.wait_for_url('**/concert160.html?world=*');pg.get_by_text('Афиша выключена. Просмотр ничего не меняет.').wait_for()
        sel=pg.locator('#actor');consent=pg.locator('#god');form=pg.locator('#create')
        def field(k):return form.locator('[name='+k+']')
        def updated(action,who):
            with pg.expect_response(lambda v:v.url==endpoint and v.request.post_data_json=={'type':'view','actor':who}) as pending:action()
            assert pending.value.ok;pg.wait_for_function("document.querySelector('#status').textContent!=='Загружаем афишу…'")
            return pending.value.json()
        def role(who):
            ans=updated(lambda:sel.select_option(str(who)),who);assert ans['actor']==who and not consent.is_checked()
        def click(t,who):return updated(lambda:pg.get_by_role('button',name=t,exact=True).click(),who)
        def expand():pg.locator('#publish summary').click();assert form.is_visible()
        role(a);consent.check();click('Включить афишу',a);expand()
        nonce=uuid.uuid4().hex;drafts=['НЕСОХРАНЕННОЕ-'+nonce,'ЗАЛ-'+nonce]
        for k,v in dict(title=drafts[0],venue=drafts[1],minutes='87',capacity='7',price_minor='12349',start='330',work='98765').items():field(k).fill(v)
        field('artist').select_option(str(b));field('service').select_option('Ticketmaster')
        role(b);assert not form.is_visible() and not pg.locator('#publish details').evaluate('e=>e.open') and not consent.is_checked()
        consent.check();expand()
        fields={k:field(k).input_value() for k in ['title','venue','artist','start','minutes','capacity','price_minor','work','service']}
        assert fields['title']==fields['venue']==fields['work']=='' and fields['capacity']=='20' and fields['minutes']=='60' and fields['start']=='120' and fields['price_minor']=='1000' and fields['service']=='Eventbrite',fields
        say(switched={'A':a,'B':b,'C':c},default_values=fields)
        title='Проверка B '+nonce[:5];venue='Зал B'
        field('title').fill(title);field('venue').fill(venue)
        def confirm_submit():return click('Опубликовать',b)
        self_default_error=None
        offered=field('artist').locator('option').evaluate_all("es=>es.map(e=>Number(e.value))")
        assert b not in offered and set(offered)==set(samecity) and fields['artist']==str(c),(offered,samecity,fields)
        ans=confirm_submit();assert len(ans['concerts'])==1 and ans['concerts'][0]['title']==title and ans['concerts'][0]['host']==b and ans['concerts'][0]['artist']==c
        assert not form.is_visible() and not pg.locator('#publish details').evaluate('e=>e.open') and field('title').input_value()==field('venue').input_value()==''
        role(c);consent.check();cc=click('Подтвердить выступление',c);assert cc['concerts'][0]['confirmed'],(cc,pg.locator('#status').inner_text())
        role(a);consent.check();original=local(end,{'type':'view','actor':a})['cash_minor'];v=click('Купить билет',a);assert v['cash_minor']==original-1000
        v=click('Вернуть билет',a);assert v['concerts'][0]['own']['refund']==800 and v['cash_minor']==original-200
        role(b);consent.check();expand();assert field('title').input_value()=='';role(a);assert not form.is_visible() and not consent.is_checked()
        role(single);consent.check();expand()
        only=field('artist');assert only.is_disabled() and only.input_value()=='' and only.locator('option').count()==1
        assert form.locator("button[type=submit]").is_disabled()
        field('title').fill('Нет исполнителя');field('venue').fill('Пустая сцена')
        before=[v for v in sent if v['type']=='act'];field('venue').press('Enter');updated(lambda:pg.get_by_role('button',name='Обновить').click(),single)
        assert before==[v for v in sent if v['type']=='act'] and len(local(end,{'type':'view','actor':0})['concerts'])==1
        assert not blocked and not errs and len(assets)==3
        assert not any(marker in json.dumps(req,ensure_ascii=False) for req in sent for marker in drafts)
        ops=[(i['actor'],i['op']['kind']) for i in sent if i['type']=='act']
        assert ops==[(a,'enable')]+[(b,'publish')]*(2 if self_default_error else 1)+[(c,'confirm_set'),(a,'buy'),(a,'return')],ops
        receipt={'tested_sha':head,'binary_sha256':h,'seed':seed,'browser':browser.version,'actors':[a,b,c],'response_blobs':assets,'cross_role_draft_leaks':0,'checked_body_count':len(sent),'closed_reset_consent':True,'b_after_switch':fields,'b_self_performer_error':self_default_error,'actions':ops,'ticket_price':1000,'actual_refund':800,'offered_for_first_resident':offered,'singleton_actor':single,'keyboard_only_no_post':True,'errors':errs,'blocked_external':blocked}
        (out/'independent-ui.json').write_text(json.dumps(receipt,indent=2,ensure_ascii=False));say(**receipt)
    finally:
        proc.terminate()
        try:proc.wait(8)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
