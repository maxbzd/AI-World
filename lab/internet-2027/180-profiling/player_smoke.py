"""Real Chromium: Desktop menu → continue → command palette → seven simulated days.
Only a previously seeded disposable Desktop profile; no actual user files or paid minds.
"""
import argparse, json, os, pathlib, tempfile
from playwright.sync_api import sync_playwright
from urllib.parse import urlsplit
from desktop_joint import app
from joint import load

def main(root,binary,chromium,reader99,out,seed):
    reader=load('pinned99',reader99)
    out.mkdir(exist_ok=True); results={}
    with tempfile.TemporaryDirectory(prefix='player180-') as td, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(chromium),headless=True,args=['--disable-gpu','--no-sandbox'])
        for j in (0,1):
            folder=pathlib.Path(td)/f'profile-{j}'
            with app(reader,binary,root,folder,j) as c:
                wid=c.create(seed); before=reader.snapshot(c,wid,seed,0)
                page=browser.new_page(viewport={'width':1280,'height':800},reduced_motion='reduce')
                page.set_default_timeout(20000)
                page.route('**/*',lambda route: route.continue_() if urlsplit(route.request.url).hostname in {'127.0.0.1',None} else route.abort())
                # The input is intentionally UI interaction, not a run from a test API.
                try:
                    page.goto(c.url+'/menu/',wait_until='domcontentloaded')
                    page.locator('button[data-go=play]').wait_for()
                    if j:page.screenshot(path=str(out/'menu.jpg'),type='jpeg',quality=65)
                    page.locator('button[data-go=play]').click()
                    page.wait_for_url(lambda url:url.split('#')[0].split('?')[0]==c.url+'/',timeout=20000,wait_until='domcontentloaded')
                    page.locator('#app').wait_for(state='attached')
                    page.wait_for_function("document.body.innerText.includes('Обзор') || document.body.innerText.includes('Сцена')")
                    page.wait_for_function("document.querySelector('#tb-date')?.textContent === '1 января 2019'")
                    page.keyboard.press('Control+k')
                    page.locator('#pal-q').fill('Прокрутить на неделю')
                    with page.expect_response(lambda r:r.url==c.url+'/api/run' and r.request.method=='POST',timeout=60000) as change:
                        page.get_by_role('option').filter(has_text='Прокрутить на неделю').click()
                    response=change.value
                    if response.status!=200:raise ValueError(f'HTTP {response.status}')
                    payload=response.json(); after=reader.snapshot(c,wid,seed,10080)
                    if after['revision']<=before['revision'] or after['actions']<=0:raise ValueError('empty run')
                    page.wait_for_function("document.querySelector('#tb-date')?.textContent === '8 января 2019'")
                    if j:page.screenshot(path=str(out/'after-week.jpg'),type='jpeg',quality=65)
                    results[str(j)]={'before':before,'after':after,'run':payload['to'],'status':response.status}
                except Exception:
                    print(page.url,page.locator('body').inner_text()[:1000]);raise
                finally:page.close()
        browser.close()
    if results['0']!=results['1']:raise ValueError('visible command produced different worlds')
    (out/'player.json').write_text(json.dumps({'seed':seed,'variant':'real unmodified Desktop and Chromium','results':results},indent=2))
if __name__=='__main__':
    a=argparse.ArgumentParser()
    for k in ['root','binary','chromium','reader99','out']:a.add_argument(k,type=pathlib.Path)
    a.add_argument('--seed',type=int,default=180193);v=a.parse_args()
    main(*[getattr(v,k).resolve() for k in ['root','binary','chromium','reader99','out']],v.seed)
