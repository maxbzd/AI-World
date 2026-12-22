"""Real desktop HTTP/storage and Chromium acceptance. No session data or external network."""
import argparse, concurrent.futures, hashlib, json, os, pathlib, socket, sqlite3, subprocess, tempfile, time
from contextlib import contextmanager
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from playwright.sync_api import sync_playwright

HERE=pathlib.Path(__file__).resolve().parent
ROOT=HERE.parents[2]
KINDS=('worker','service','from_zero')
def guard(ok,msg):
    if not ok: raise AssertionError(msg)
def dbfacts(path):
    with sqlite3.connect(f'{path.as_uri()}?mode=ro',uri=True) as db:
        meta=dict(db.execute('select key,value from meta')); records=list(db.execute('select seq,t,kind,payload from events order by seq'))
        origin=json.loads(meta['firstday.v1']) if 'firstday.v1' in meta else None
        return dict(events=len(records),now=meta['now'],origin=origin,hash=hashlib.sha256(json.dumps(records,ensure_ascii=False).encode()).hexdigest())
@contextmanager
def server(binary,data,extra=None):
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    proc=subprocess.Popen([str(binary),'--no-browser','--port',str(port),'--data',str(data)],cwd=ROOT,env={**os.environ,'AIWORLD_HOME':str(ROOT),'TOKIO_WORKER_THREADS':'2',**(extra or {})},stdout=subprocess.DEVNULL)
    def call(path,body=None,expected=200):
        req=Request(base+path, data=json.dumps(body).encode() if body is not None else None,headers={'X-AIWorld':'1','Content-Type':'application/json'})
        try:
            with urlopen(req,timeout=90) as resp: code=resp.status;result=json.load(resp)
        except HTTPError as e:
            code=e.code;raw=e.read().decode();
            try:result=json.loads(raw)
            except ValueError:result=raw
        guard(code==expected,f'{path} expected {expected} got {code}: {result}')
        return result
    try:
        for _ in range(160):
            try:call('/app/api/ping');break
            except URLError:time.sleep(.05)
        else:raise RuntimeError('Desktop did not start')
        yield base,call
    finally:
        proc.terminate();proc.wait(timeout=12)
def new_data(d):
    d.mkdir();(d/'settings.json').write_text('{"mode":"mock","check_updates":false}')
def select(c,id):return c('/app/api/worlds/'+id+'/open',{})
def path(id):return '/app/api/firstday/'+id
def create(c,kind,seq,seed):
    payload={'token':format(seq,'032x'),'kind':kind,'seed':seed}
    return c('/app/api/firstday',payload)['id'],payload
def native(binary,d,seed):
    new_data(d);evidence={};first=None
    with server(binary,d) as (_,c):
        c('/app/api/firstday',{'kind':'bad','token':'0'*32},422)
        c('/app/api/firstday',{'kind':'worker','token':'../unsafe'},400)
        guard(c('/app/api/worlds')['worlds']==[],'invalid request created a world')
        ordinary=c('/app/api/worlds',{'name':'Ordinary control','residents':12,'seed':seed,'studio':False})['id']
        c(path(ordinary),expected=404);c(path(ordinary)+'/advance',{},404)
        control=dbfacts(d/'worlds'/ordinary/'world.db');guard(control['origin'] is None,'ordinary mislabeled')
        for i,kind in enumerate(KINDS):
            id,payload=create(c,kind,seed*20+i,seed+i); first=first or id
            # Retry concurrently including before explicit open. Exactly one destination, no new charge.
            with concurrent.futures.ThreadPoolExecutor(3) as t: receipts=list(t.map(lambda _:c('/app/api/firstday',payload),range(3)))
            guard(all(r['id']==id for r in receipts),'duplicate creation')
            c('/app/api/firstday',{**payload,'seed':seed+900},409)
            select(c,id);view=c(path(id));db=d/'worlds'/id/'world.db';before=dbfacts(db);
            o=view['origin'];guard(o['kind']==kind and o['natural_sample'] is False and len(view['residents'])==12,'wrong scenario')
            focus=next(r for r in view['residents'] if r['id']==o['focus'])
            if kind=='worker':guard(focus['demonstration'] and focus['profession'] and focus['hobbies'] and focus['age']>=18,'worker missing')
            if kind=='service':guard(any(b['name']=='Лист / Leaf' for b in view['companies']) and focus['demonstration'],'service missing')
            if kind=='from_zero':guard(o['initial_catalog']=='empty' and not o['demonstration_ids'] and not view['companies'],'not empty at start')
            if i: c(path(first)+'/advance',{},409)
            # A second ID with same inputs: equal engine event trace; changed input: different.
            twin,_=create(c,kind,seed*20+8+i,seed+i)
            twin_before=dbfacts(d/'worlds'/twin/'world.db')
            guard(twin_before['hash']==before['hash'],'identical input diverged')
            different,_=create(c,kind,seed*20+15+i,seed+100+i)
            guard(dbfacts(d/'worlds'/different/'world.db')['hash']!=before['hash'],'seed did not change the population')
            start=time.monotonic();out=c(path(id)+'/advance',{});elapsed=round((time.monotonic()-start)*1000,1)
            guard(out['day_done'] and out['now']-view['now']==1440,'no real first day')
            after=dbfacts(db);guard(after['events']>before['events'],'no new engine events')
            c(path(id)+'/advance',{});guard(after==dbfacts(db),'repeat ran again')
            guard(twin_before==dbfacts(d/'worlds'/twin/'world.db'),'control changed')
            select(c,twin);c(path(twin)+'/advance',{});guard(after['hash']==dbfacts(d/'worlds'/twin/'world.db')['hash'],'equal replay diverged')
            evidence[kind]={'seed':seed+i,'initial':before,'after':after,'elapsed_ms':elapsed,'repeat_and_twin':True}
        rows=c('/app/api/worlds')['worlds']
        guard(sum(w['demonstration'] is False for w in rows)==1 and len(rows)==10,'cohort mixed')
        guard(dbfacts(d/'worlds'/ordinary/'world.db')==control,'ordinary world changed')
        # An unpublished, interrupted slot is repaired on retry, never included in the world list.
        token=format(seed*30,'032x');stage=d/'firstday-pending'/('demo-'+token)
        stage.mkdir();(stage/'partial').write_text('synthetic interrupted preparation')
        guard(len(c('/app/api/worlds')['worlds'])==10,'unpublished save leaked')
        fresh,_=create(c,'worker',seed*30,seed)
        guard(not stage.exists() and dbfacts(d/'worlds'/fresh/'world.db')['origin']['kind']=='worker','failed recovery')
    with server(binary,d) as (_,c):
        select(c,first);guard(c(path(first))['day_done'],'lost first day on restart')
        copy=c('/app/api/worlds/'+first+'/duplicate',{'name':'Different label','reseed':False})['id']
        select(c,copy);guard(c(path(copy))['origin']==evidence['worker']['after']['origin'],'duplicate lost provenance')
    # Damage only our test copy: navigation still works, while firstday must refuse it.
    with sqlite3.connect(d/'worlds'/copy/'world.db') as db:
        db.execute("UPDATE meta SET value=? WHERE key=?",('{"version":2}','firstday.v1'))
    with server(binary,d) as (_,c):
        select(c,copy)
        guard(c('/api/resident/'+str(evidence['worker']['after']['origin']['focus'])).get('demonstration_status')=='unknown','optional metadata broke the dossier')
        c(path(copy),expected=404);c(path(copy)+'/advance',{},404)
    with server(binary,d,{'AIWORLD_DISABLE_FIRSTDAY':'1'}) as (_,c):
        guard(not c('/app/api/state')['firstday_enabled'],'off flag')
        c('/app/api/firstday',{'kind':'worker','token':'a'*32},404);select(c,first);c(path(first),expected=404)
        guard(bool(c('/api/world').get('residents')),'ordinary game broken when disabled')
    (d/'settings.json').write_text('{"mode":"models","check_updates":false}')
    with server(binary,d) as (_,c):
        c('/app/api/firstday',{'kind':'worker','token':'b'*32},409)
        c(path(first)+'/advance',{},409)  # no credential, external call or payment
    return evidence
def journeys(binary,tmp,out,chromium):
    metrics=[]
    # Distinct clean desktop AND browser profile per width / locale. No intercept/mocks.
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path=chromium,headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--disable-background-networking'])
        try:
            for i,(kind,width,locale) in enumerate((kind,w,l) for kind,w in zip(KINDS,(390,768,1440)) for l in ('ru','en')):
                d=tmp/f'ui{i}';new_data(d);ctx=b.new_context(viewport={'width':width,'height':850},locale=locale,reduced_motion='reduce')
                ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(('http://127.0.0.1:','data:','blob:')) else r.abort())
                ctx.add_init_script("""document.addEventListener('click',e=>{const x=e.target.closest('[data-firstday],[data-start],#focus,#search,#advance'); if(!x)return; const key=x.hasAttribute('data-firstday')?'entrance':x.hasAttribute('data-start')?'create':x.id; const s=JSON.parse(sessionStorage.getItem('qa187')||'[]');s.push(key);sessionStorage.setItem('qa187',JSON.stringify(s))},true);document.addEventListener('input',e=>{if(e.target.id!=='search')return;const s=JSON.parse(sessionStorage.getItem('qa187')||'[]');s.push('typed');sessionStorage.setItem('qa187',JSON.stringify(s))},true)""")
                page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_default_timeout(17000)
                with server(binary,d) as (base,c):
                    page.goto(base+'/menu/');entry=page.locator('[data-firstday]');entry.focus();entry.press('Enter');page.locator('[data-start]').first.wait_for()
                    guard(page.locator('html').get_attribute('lang')==locale,'wrong locale')
                    if i==1:page.screenshot(path=out/'chooser-en.jpg',type='jpeg',quality=68)
                    start=time.monotonic();page.locator('[data-start="'+kind+'"]').click();page.locator('#focus').wait_for()
                    id=page.url.split('world=')[1].split('&')[0];data=c(path(id));ms=round((time.monotonic()-start)*1000,1)
                    guard(data['origin']['kind']==kind and not data['day_done'],'wrong/non-neutral initial state')
                    guard(page.evaluate('document.documentElement.scrollWidth<=innerWidth'),'horizontal overflow')
                    search=page.locator('#search');name=data['residents'][-1]['name'];before=dbfacts(d/'worlds'/id/'world.db')
                    search.click();search.fill(name);guard(page.locator('#results button').count()>=1,'search lost real resident')
                    search.fill('no-such-187');guard(page.locator('#results button').count()==0,'phantom result');search.fill('')
                    page.locator('#focus').click();page.locator('[data-profile]').wait_for()
                    guard(int(page.locator('[data-profile]').get_attribute('data-profile'))==data['origin']['focus'],'wrong profile')
                    if i in (0,3):page.screenshot(path=out/f'{kind}-{locale}-{width}.jpg',type='jpeg',quality=70)
                    page.go_back();page.locator('#advance').wait_for()
                    guard(dbfacts(d/'worlds'/id/'world.db')==before,'reading or search changed world')
                    page.locator('[data-hints]').focus();page.locator('[data-hints]').press('Enter');page.reload();page.locator('#advance').wait_for()
                    guard(page.locator('[data-hints]').get_attribute('aria-pressed')=='false','hints returned')
                    page.locator('#advance').click();page.wait_for_function('document.querySelector("#advance")?.disabled === true')
                    after=dbfacts(d/'worlds'/id/'world.db');guard(int(after['now'])-int(before['now'])==1440 and after['events']>before['events'],'no durable day')
                    page.reload();page.wait_for_function('document.querySelector("#advance")?.disabled === true')
                    if i==5:page.screenshot(path=out/'from-zero-en-1440.jpg',type='jpeg',quality=68)
                    page.get_by_role('button',name='Enter the full R6 world' if locale=='en' else 'Открыть полный мир R6').click()
                    page.wait_for_url(base+'/**');page.wait_for_selector('#play-tabs')
                    guard(c('/api/world')['world_id']==id,'landed in foreign world')
                    focus=data['origin']['focus'];page.goto(base+'/#/people?r='+str(focus));page.locator('.rh-main h2').first.wait_for()
                    guard(c('/api/resident/'+str(focus))['demonstration']==(kind!='from_zero'),'native API lost label')
                    if kind!='from_zero':page.locator('[data-firstday-demo]').wait_for()
                    else:guard(not page.locator('[data-firstday-demo]').count(),'ordinary resident marked as predefined')
                    if i==3:page.screenshot(path=out/'r6-dossier-service.jpg',type='jpeg',quality=70)
                    trace=page.evaluate("JSON.parse(sessionStorage.getItem('qa187')||'[]')")
                    prefix=trace[:2];guard(prefix==['entrance','create'],'entrance gesture missing')
                    measured={}
                    for dest in ['focus','search','advance']:
                        guard(dest in trace and trace.count(dest)==1,trace)
                        measured[dest]=len(prefix)+trace.count(dest)
                    guard('typed' in trace,'no real search input')
                    guard(not errors,f'browser errors: {errors}')
                    metrics.append({'kind':kind,'width':width,'lang':locale,'seed':data['origin']['seed'],'entry_to_profile_activations':measured['focus'],'entry_to_search_activations':measured['search'],'search_text_entries_to_first_result':1,'entry_to_confirmed_day_activations':measured['advance'],'actual_gesture_trace':trace,'creation_ms':ms,'before_events':before['events'],'after_events':after['events'],'keyboard':True,'stock_viewer':True})
                ctx.close()
        finally:b.close()
    return metrics
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--binary',type=pathlib.Path,required=True);a.add_argument('--seed',type=int,required=True);a.add_argument('--out',type=pathlib.Path,required=True);a.add_argument('--chromium');args=a.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='firstday-check-') as tmp:
        tmp=pathlib.Path(tmp);ans={'seed':args.seed,'binary_sha256':hashlib.file_digest(args.binary.open('rb'),'sha256').hexdigest(),'native':native(args.binary.resolve(),tmp/'native',args.seed)}
        (args.out/'native.json').write_text(json.dumps(ans,indent=2,ensure_ascii=False)+'\n')
        if args.chromium:(args.out/'browser.json').write_text(json.dumps(journeys(args.binary.resolve(),tmp,args.out,args.chromium),indent=2,ensure_ascii=False)+'\n')
        print('PASS',args.out)
