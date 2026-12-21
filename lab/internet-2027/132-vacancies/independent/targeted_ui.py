"""Independent Desk R6 verification of private, tab-local vacancy drafts."""
import hashlib, json, os, socket, sqlite3, subprocess as sp, sys, tempfile, time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[4]
bin_dir = Path(os.environ.get('QA132_TARGET', str(root/'target'/'debug'))).resolve()
app = bin_dir / 'AIWorld'
fixture = Path(os.environ.get('QA132_FIXTURE',str(bin_dir/'examples'/'vacancy132_world')))
sha = 'aac97a40277652907e41524f22b9255efec333c0'
rust_sha = '750222d915ed5ef9323457b912d368f2702ba4be'
bin_sha = 'fc0aa6b7dc0de744cb1988db439ebc8b24af9aa6706fbdabe0857b241c46671f'
fix_sha = 'd4530c2788f3ae3e23427b88070d152e16ccc1a8b1823127406f0ae0eab53a9d'
resource = {
    '/menu/vacancies.html':'313b1b766277cdfe0610d3d1fba0eec7ba633292',
    '/menu/vacancies.js':'aecb560f127be28a02d8b85227826415ca177940',
    '/menu/vacancies.css':'883b00730a6aa0145f9f310bfe64a2eac1cd156b',
    '/menu/menu.js':'4c33eaa5382ba6b3952e6228cb40aec4aa7e0145',
}
assert hashlib.sha256(app.read_bytes()).hexdigest() == bin_sha
assert hashlib.sha256(fixture.read_bytes()).hexdigest() == fix_sha
def git_blob(b):
    return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
for path,digest in resource.items():
    assert git_blob((root/'app/ui'/Path(path).name).read_bytes())==digest
seed=132764
draft_a={'title':'QA-A-132764-SOLITAIRE','duties':'Локальный маркер A: уникальный тест 132764','mode':'remote','wage':'2345678'}
draft_c={'title':'QA-C-132764-PAPRIKA','duties':'Локальный маркер другой площадки: 132764','mode':'onsite','wage':'3456789'}
defaults={'title':'','duties':'','mode':'onsite','wage':''}
markers=[d[k] for d in (draft_a,draft_c) for k in ('title','duties','wage')]
with tempfile.TemporaryDirectory(prefix='qa132-actor-site-') as temp, sync_playwright() as p:
    temp = Path(temp); profile = temp/'profile'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    with (temp/'r6.log').open('wb') as app_log:
        proc=sp.Popen([str(app),'--no-browser','--session-settings','--data',str(profile),'--port',str(port)],cwd=root,env={**os.environ,'AIWORLD_HOME':str(root),'AIWORLD_NO_BROWSER':'1'},stdout=app_log,stderr=sp.STDOUT)
        browser=None
        try:
            def api(path,body=None):
                req=Request(base+path, data=None if body is None else json.dumps(body).encode(), headers={'Content-Type':'application/json','X-AIWorld':'local'})
                with urlopen(req,timeout=10) as resp:
                    return json.load(resp)
            for _ in range(100):
                try:
                    api('/app/api/worlds');break
                except OSError:
                    if proc.poll() is not None:
                        raise RuntimeError((temp/'r6.log').read_text())
                    time.sleep(.1)
            else:
                raise RuntimeError('R6 failed to start')
            api('/app/api/settings',{'mode':'mock','check_updates':False})
            world=api('/app/api/worlds',{'name':'QA · локальные черновики №132','seed':seed,'residents':24,'open':False})['id']
            db=profile/'worlds'/world/'world.db'
            setup=json.loads(sp.run([str(fixture),'populate',str(db)],cwd=root,check=True,timeout=15,capture_output=True,text=True).stdout)
            a,b=setup['ids'][:2]
            assert a!=b and all(any(c['owner']==person for c in setup['companies']) for person in (a,b))
            endpoint='/app/api/worlds/'+world+'/vacancies'
            browser=p.chromium.launch(executable_path=os.environ.get('QA132_CHROMIUM','/usr/bin/chromium'),headless=True,args=['--disable-gpu'])
            page=browser.new_page(viewport={'width':1140,'height':900})
            page.set_default_timeout(10000)
            reqs=[]; errors=[]; seen={}
            page.on('request',lambda r:reqs.append((r.method,r.url,r.post_data or '')))
            page.on('pageerror',lambda e:errors.append(str(e)))
            def on_response(r):
                path=urlsplit(r.url).path
                if path in resource: seen[path]=r
            page.on('response',on_response)
            page.goto(base+'/menu/#worlds')
            menu_digest=git_blob(seen['/menu/menu.js'].body())
            page.get_by_role('button',name='Биржа вакансий').click()
            page.wait_for_url('**/menu/vacancies.html?world=*')
            page.get_by_role('button',name='Включить опыт').click()
            def ready():
                page.wait_for_function("!document.querySelector('#desk').hidden&&!document.querySelector('#desk').inert && document.querySelector('#msg').textContent!=='Загрузка…'")
            ready()
            served={'/menu/menu.js':menu_digest,**{key:git_blob(seen[key].body()) for key in resource if key!='/menu/menu.js'}}
            assert served==resource,served
            chromium_version=browser.version
            def loc(k):return page.locator('#'+k)
            def field_values():return {k:loc(k).input_value() for k in defaults}
            def fill(values):
                for k,v in values.items():
                    (loc(k).select_option if k=='mode' else loc(k).fill)(v)
            def intent(r):
                return json.loads(r.request.post_data or '{}') if r.url==base+endpoint else {}
            def snapshot():
                with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True) as c:
                    return hashlib.sha256(json.dumps(c.execute('SELECT seq,t,kind,payload FROM events ORDER BY seq').fetchall()).encode()).hexdigest()
            traces=[]
            def leaked(req_group):
                from urllib.parse import unquote
                return any(marker in unquote(url+' '+body) for (_,url,body) in req_group for marker in markers)
            def switch(field,value,actor,site):
                n=len(reqs)
                with page.expect_response(lambda r:intent(r).get('type')=='view') as e:
                    loc(field).select_option(str(value))
                response=e.value
                assert response.ok,response.text()
                body=intent(response)
                assert (body['actor'],body['site'])==(actor,site),body
                ready()
                observed=reqs[n:]
                methods=[json.loads(body).get('type') for method,url,body in observed if method=='POST' and url==base+endpoint]
                assert methods==['view'],methods
                assert not leaked(observed),observed
                traces.append({'field':field,'actor':actor,'site':site,'HTTP_requests':len(observed),'vacancies_intents':methods,'draft_markers_in_HTTP':False})
            if loc('actor').input_value()!=str(a):switch('actor',a,a,'linked_in')
            assert not loc('posting').is_disabled() and field_values()==defaults
            starting_revision=api(endpoint,{'type':'status'})['revision']
            before=snapshot()
            n_all=len(reqs)
            fill(draft_a)
            assert field_values()==draft_a
            assert len(reqs)==n_all
            switch('actor',b,b,'linked_in')
            assert not loc('posting').is_disabled() and field_values()==defaults
            assert draft_a['title'] not in loc('jobs').inner_text()
            n=len(reqs)
            with page.expect_response(lambda r:intent(r).get('type')=='act') as attempt:
                loc('post').click()
            response=attempt.value
            req=intent(response)['request']
            assert not response.ok and req['actor']==b and req['op']['type']=='post' and not req['op']['terms']['title']
            loc('msg').evaluate("(x)=>new Promise((done,reject)=>{if(x.classList.contains('warn'))return done();const o=new MutationObserver(()=>{if(x.classList.contains('warn')){o.disconnect();done()}});o.observe(x,{attributes:true});setTimeout(()=>{o.disconnect();reject(Error('missing error text'))},5000)})")
            ready()
            assert not leaked(reqs[n:]) and field_values()==defaults
            switch('actor',a,a,'linked_in')
            assert field_values()==draft_a
            switch('site','indeed',a,'indeed')
            assert field_values()==defaults
            fill(draft_c)
            assert field_values()==draft_c
            switch('site','linked_in',a,'linked_in')
            assert field_values()==draft_a
            switch('site','indeed',a,'indeed')
            assert field_values()==draft_c
            switch('actor',b,b,'indeed')
            assert field_values()==defaults
            switch('actor',a,a,'indeed')
            assert field_values()==draft_c
            switch('site','linked_in',a,'linked_in')
            assert field_values()==draft_a
            assert not leaked(reqs[n_all:])
            assert api(endpoint,{'type':'status'})['revision']==starting_revision
            assert snapshot()==before
            assert not errors,errors
            print(json.dumps({
              'functional_sha':sha,'rust_sha':rust_sha,'sha256_app':bin_sha,'sha256_fixture':fix_sha,
              'chromium':chromium_version,'fixture_seed':seed,'owner_A':a,'owner_B':b,
              'served_git_blobs':served,'flow':'real R6 menu -> synthetic world -> vacancy desk',
              'draft_fields':['title','duties','mode','wage'],'two_owner_company_forms_enabled':True,
              'owner_B_blank_publish_http':response.status,'no_draft_injection_or_unintended_publication':True,
              'selected_owners_and_sites_keep_separate_drafts':True,'HTTP_counts':traces,
              'no_draft_marker_in_any_HTTP_request':True,'SQLite_events_unchanged':True,
              'revision':starting_revision,'JS_errors':errors,
              'limits':['single Linux headless Chromium tab; synthetic closed world','Windows, export and payroll not rerun']
            },ensure_ascii=False,indent=2))
        except Exception:
            print((temp/'r6.log').read_text()[-3000:],file=sys.stderr)
            raise
        finally:
            if browser:browser.close()
            if proc.poll() is None:
                proc.terminate();proc.wait(timeout=15)
