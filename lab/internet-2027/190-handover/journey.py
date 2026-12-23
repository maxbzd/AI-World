"""Play through ordinary R6 using only a fresh fictional profile, with local SQLite proof."""
import argparse, hashlib, json, os, socket, sqlite3, subprocess, tempfile, time
from contextlib import contextmanager,closing
from datetime import date,timedelta
from pathlib import Path
from urllib.request import urlopen
from urllib.error import URLError
from playwright.sync_api import sync_playwright

def require(ok,msg):
    if not ok: raise ValueError(msg)

@contextmanager
def server(exe,home,data):
    with socket.socket() as s:
        s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
    base='http://127.0.0.1:'+str(port)
    p=subprocess.Popen([exe,'--no-browser','--data',data,'--port',str(port)],cwd=home,env={**os.environ,'AIWORLD_HOME':str(home),'TOKIO_WORKER_THREADS':'2'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(180):
            try:
                with urlopen(base+'/app/api/ping',timeout=2) as r:
                    if r.status==200: break
            except URLError: time.sleep(.05)
            require(p.poll() is None,'R6 exited')
        else: raise TimeoutError('R6 not ready')
        yield base
    finally:
        p.terminate();p.wait(timeout=10)
def facts(db):
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        t=int(dict(c.execute('select key,value from meta'))['now'])
        rows=c.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()
    require(rows,'empty journal')
    return {'minute':t,'events':len(rows),'journal_sha256':hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()}

def trial(binary,home,chrome,seed,width,out):
    with tempfile.TemporaryDirectory(prefix='guide190-') as tmp,sync_playwright() as pw:
        d=Path(tmp);(d/'settings.json').write_text('{"mode":"mock","check_updates":false}')
        b=pw.chromium.launch(executable_path=str(chrome),args=['--disable-dev-shm-usage','--disable-background-networking','--no-sandbox','--disable-gpu'])
        def page_at(base):
            ctx=b.new_context(viewport={'width':width,'height':850},locale='ru',reduced_motion='reduce')
            ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith((base+'/','data:','blob:')) else r.abort())
            p=ctx.new_page();p.set_default_timeout(10000);p.goto(base+'/menu/');return ctx,p
        def get(base,path):
            with urlopen(base+path,timeout=8) as r:return json.load(r)
        def shot(p,which):
            p.screenshot(path=out/(str(seed)+'-'+which+'.jpg'),type='jpeg',quality=65)
        with server(binary,home,d) as base:
            ctx,p=page_at(base);entry=p.locator('button[data-go="new"]').first;entry.focus();entry.press('Enter')
            p.locator('#nw-name').fill('Учебный мир '+str(seed));p.locator('#nw-n').fill('1')
            require(p.locator('#nw-n').get_attribute('aria-invalid')=='true','bad population not marked')
            p.locator('#nw-go').click()
            require(p.locator('#nw-n').evaluate('el=>el===document.activeElement'),'invalid submit did not return focus')
            require(get(base,'/app/api/worlds')['worlds']==[],'invalid population produced save')
            p.locator('#nw-n').fill('10');p.locator('#nw-origin summary').click();p.locator('#nw-seed').fill(str(seed))
            shot(p,'new');p.locator('#nw-go').click();start=p.locator('[data-do="start"]');start.wait_for()
            shot(p,'studio');start.click();p.get_by_role('button',name='Войти в мир →',exact=True).last.click()
            p.wait_for_selector('#play-tabs',timeout=35000)
            world=get(base,'/api/world');wid=world['world_id'];require(len(world['residents'])==10,'wrong roster')
            db=d/'worlds'/wid/'world.db';first=facts(db)
            # Native keyboard shortcut works at narrow widths where the toolbar is compact.
            p.keyboard.press('Alt+1')
            for _ in range(150):
                after=facts(db)
                if after['minute']-first['minute']==1440:break
                time.sleep(.05)
            require(after['minute']-first['minute']==1440 and after['events']>first['events'],'day not persisted')
            # The DB can commit ahead of the viewer's run-finished refresh.
            # Wait for the actual expected date in the player toolbar, not a timeout.
            next_day=date.fromisoformat(world['date'][:10])+timedelta(days=1)
            months='января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split()
            visible_date=f'{next_day.day} {months[next_day.month-1]} {next_day.year}'
            p.wait_for_function("""expected=>document.querySelector('#tb-date')?.textContent===expected &&
                !document.querySelector('#timebox')?.classList.contains('busy')""",arg=visible_date,timeout=35000)
            # Use actual player controls rather than a constructed dossier URL.
            p.locator('#play-tabs [data-page="people"]').click()
            p.locator('#pp-view [data-v="cards"]').click()
            selected=world['residents'][0]
            card=p.locator('[data-card="'+str(selected['id'])+'"]')
            card.wait_for();require(selected['name'] in card.inner_text(),'wrong resident card')
            shot(p,'residents')
            card.click();heading=p.locator('.rh-main h2').first
            heading.wait_for()
            p.locator('.rh-kpis').first.wait_for()
            p.locator('.dr-tabs').first.wait_for()
            require(heading.inner_text()==selected['name'],'clicked card opened wrong dossier')
            require('r='+str(selected['id']) in p.url.split('?')[-1].split('&'),'wrong selected resident route')
            shot(p,'dossier');require(after==facts(db),'opening dossier changed journal');ctx.close()
        with server(binary,home,d) as base:
            ctx,p=page_at(base);op=p.locator('button[data-go="worlds"]').first;op.focus();op.press('Enter')
            row=p.locator('[data-id="'+wid+'"]').first;row.wait_for();require(str(seed) in row.inner_text(),'wrong save')
            shot(p,'reopen');row.locator('[data-a="play"]').click();p.wait_for_selector('#play-tabs')
            require(get(base,'/api/world')['world_id']==wid and after==facts(db),'wrong reload');ctx.close()
        version=b.version;b.close()
        return dict(seed=seed,width=width,chromium=version,before=first,after=after,invalid_population_refused=True,roster=10,visible_date=visible_date,dossier_loaded=True,resident_card_clicked=True,resident_id=selected["id"],resident_name=selected["name"],reopen_same=True)
if __name__=='__main__':
    a=argparse.ArgumentParser()
    for k in ('binary','home','chrome','out'):a.add_argument('--'+k,type=Path,required=True)
    a.add_argument('--seed',type=int,required=True);a.add_argument('--width',type=int,required=True);v=a.parse_args()
    require(not v.out.exists(),'output directory must be new');v.out.mkdir(parents=True)
    x=trial(v.binary.resolve(),v.home.resolve(),v.chrome.resolve(),v.seed,v.width,v.out)
    x['exe_sha256']=hashlib.file_digest(v.binary.open('rb'),'sha256').hexdigest()
    (v.out/'observations.json').write_text(json.dumps(x,indent=2)+'\n')
    print(json.dumps(x))
