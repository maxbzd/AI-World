from pathlib import Path
import os, sys, json, sqlite3, hashlib, contextlib, subprocess, tempfile
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
if len(sys.argv) not in (5,6) or not __debug__:
    raise SystemExit('python independent_desktop.py REPO_ROOT AIWorld CHROMIUM READER99 [EXPECTED_BINARY_SHA256]')
root,target,chrome,observer=map(lambda s:Path(s).resolve(),sys.argv[1:5])
sys.path.insert(0,str(Path(__file__).resolve().parent))
from desktop_joint import app
from joint import load
reader=load('pinned99qa',observer)
assert hashlib.sha256(target.read_bytes()).hexdigest()==(sys.argv[5] if len(sys.argv)==6 else '97071d061b16c21689ead64fa26b50469b474c1ae6a967643e6f3e9247b4c478')
from decimal import Decimal
def score(c,w):
    db=c.data/'worlds'/w/'world.db'
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as con:
        assert con.execute('PRAGMA quick_check').fetchone()==('ok',)
        rows=con.execute('SELECT seq,t,subject,kind,payload FROM events ORDER BY seq').fetchall()
        now=int(con.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
    world=c('/api/world');assert world['now_minutes']==now and world['seed']==180764
    assert [x[0] for x in rows]==list(range(1,len(rows)+1))
    wallets=[(p['id'],int(Decimal(str(p['cash_uah']))*100)) for p in world['residents']]
    decisions=[x for x in rows if x[3] in ('reflected','action_resolved')]
    def h(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return dict(minute=now, count=len(rows),decisions=len(decisions),journal=h(rows),decision_sha=h(decisions),wallets=h(wallets),total=sum(v for k,v in wallets),date=world['date'])
def ui(browser,c,w,day,after):
    page=browser.new_page(locale='ru-RU',viewport={'width':1130,'height':780})
    page.route('**/*',lambda r:r.continue_() if urlsplit(r.request.url).hostname in (None,'127.0.0.1') else r.abort())
    page.goto(c.url+'/menu/',wait_until='domcontentloaded')
    page.locator('button[data-go=play]').click()
    page.wait_for_url(lambda url:url.split('?')[0].split('#')[0]==c.url+'/',timeout=25000,wait_until='domcontentloaded')
    page.wait_for_function(f"document.querySelector('#tb-date')?.textContent === '{day} января 2019'")
    page.keyboard.press('Control+k')
    page.locator('#pal-q').fill('Прокрутить на неделю')
    with page.expect_response(lambda r:r.request.method=='POST' and r.url==c.url+'/api/run',timeout=90000) as ex:
        page.get_by_role('option').filter(has_text='Прокрутить на неделю').click()
    assert ex.value.status==200
    page.wait_for_function(f"document.querySelector('#tb-date')?.textContent === '{after} января 2019'")
    ans=score(c,w);page.close();return ans
def main():
    results={}
    with tempfile.TemporaryDirectory(prefix='qa-180-desktop-') as temp,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(chrome),args=['--disable-gpu','--no-sandbox'])
        for j in (1,0):
            d=Path(temp)/str(j)
            with app(reader,target,root,d,j) as c:
                wid=c.create(180764)
                start=score(c,wid); first=ui(browser,c,wid,1,8)
            with app(reader,target,root,d,j) as c:
                c.reopen(wid); reopened=score(c,wid)
                assert first==reopened
                second=ui(browser,c,wid,8,15)
            results[j]=[start,first,reopened,second]
            print(f'arm {j} done: {second}',flush=True)
        browser.close()
    assert results[0]==results[1] and [a['minute'] for a in results[0]]==[0,10080,10080,20160]
    assert results[0][1]['decisions']>0 and results[0][3]['decisions']>results[0][1]['decisions']
    print(json.dumps(results))
if __name__=='__main__':main()
