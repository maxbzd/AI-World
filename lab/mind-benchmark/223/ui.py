"""Optional end-user route: actual game UI and local-only server, disposable worlds."""
import argparse, contextlib, json, os, re, shutil, sqlite3, subprocess, tempfile, urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from run import invoke,sha,clone,delta,enc,need,read
@contextlib.contextmanager
def server(bin,pack,db,viewer):
    env={k:os.environ[k] for k in ('PATH','LANG') if k in os.environ}
    env.update(AIWORLD_MIND='mock',AIWORLD_PARALLEL='0',TOKIO_WORKER_THREADS='1')
    pr=subprocess.Popen([bin,'--db',db,'--pack',pack,'--port','0','--static',viewer],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,env=env)
    try:
        line=pr.stdout.readline();m=re.search(r'http://127\.0\.0\.1:\d+/',line);need(m,'server did not bind loopback');yield m.group(0)
    finally:
        pr.terminate()
        try:pr.wait(timeout=5)
        except subprocess.TimeoutExpired:pr.kill();pr.wait(timeout=5)
def post(url):
    req=urllib.request.Request(url+'api/run',data=b'{"days":1}',headers={'Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=60) as r: need(r.status==200,'run failed');r.read()
def main():
    ap=argparse.ArgumentParser();[ap.add_argument(k,type=Path) for k in ('driver','server','pack','viewer','out')];a=ap.parse_args()
    with tempfile.TemporaryDirectory(prefix='chrome223-') as w:
        p=Path(w);src=p/'new.db';invoke(a.driver,a.pack,src,'new',20,223921,0);pin=sha(src);db=[p/(k+'.db') for k in ('unseen','opens','follow')];reads=[];clicked=False;names=[]
        for k,f in enumerate(db):
            clone(src,f,pin)
            with server(a.server,a.pack,f,a.viewer) as url:
                if not k:
                    for _ in range(4):post(url)
                    continue
                with sync_playwright() as pw:
                    # Isolated Chromium; block any destination outside the local server.
                    browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM',shutil.which('chromium')),args=['--disable-gpu','--disable-background-networking','--no-first-run'])
                    context=browser.new_context(viewport={'width':1120,'height':800},service_workers='block')
                    allowed=urlsplit(url).netloc
                    context.route('**/*',lambda r:r.continue_() if urlsplit(r.request.url).netloc==allowed or r.request.url.startswith('data:') else r.abort())
                    pg=context.new_page();pg.set_default_timeout(10000);n=0
                    pg.goto(url+'#/people/1',wait_until='domcontentloaded');pg.locator('.rh h2').wait_for();name=pg.locator('.rh h2').inner_text()
                    if k==2:
                        pg.locator('[data-tab=observe]').click()
                        with pg.expect_response(lambda r:r.url==url+'api/god' and r.request.method=='POST') as response:
                            pg.locator('[data-act=watch]').click()
                        need(response.value.status==200,'subscription write failed')
                        pg.get_by_text('Отписаться',exact=False).first.wait_for();clicked=True
                    for _ in range(4):
                        with pg.expect_response(lambda r:r.url==url+'api/resident/1') as response:
                            pg.reload(wait_until='domcontentloaded')
                        d=response.value.json();need(d['id']==1 and d['name']==name,'foreign/empty dossier');pg.locator('.rh h2').wait_for()
                        if k==2:need(d['observed'] is True,'lost favourite')
                        n+=1;post(url)
                    version=browser.version;reads.append(n);names.append(name);browser.close()
        # SIGTERM may leave committed pages in WAL. Checkpoint each isolated copy AFTER
        # its process exits before immutable reads; otherwise all arms can look stale.
        for path in db:
            with contextlib.closing(sqlite3.connect(path)) as c:
                busy,remaining,flushed=c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                need(busy==0 and remaining==flushed,"uncheckpointed comparison")
            with read(path) as c:
                now=int(c.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
                need(now==4*1440,"viewer branch did not advance")
        raw=delta(db[0],db[1]);follow=delta(db[0],db[2]);rest=delta(db[0],db[2],True)
        need(sha(src)==pin and names[0]==names[1] and reads==[4,4] and clicked,'source or UI check');need(raw is None and follow and follow['right']['kind']=='god','incorrect observation result')
        info={'chromium':version,'synthetic_seed':223921,'days':4,'founders':20,'actual_dossier_visits_per_arm':reads,'favourite_clicked':clicked,
          'engine_mode':'stock deterministic MockMind (not recorded-cache arm)','raw_passive_diff':raw,'raw_favourite_diff':follow,'favourite_diff_without_only_observe_row':rest,
          'source_unchanged':True,'scope':'real loopback Rust server + Chromium, not Windows installer or live inference'}
        a.out.write_bytes(enc(info)+b'\n')
if __name__=='__main__':main()
