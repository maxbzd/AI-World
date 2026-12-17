"""Real Chromium and Desktop, isolated profiles. Run from the assembled worktree."""
import argparse, json, os, sys, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0, str(Path.cwd() / 'lab/internet-2027/196-money'))
from browser import draft
from check import Desktop, dbstate

def run(b, opts, width, seed, mode):
    with tempfile.TemporaryDirectory() as data, Desktop(opts.bin,data) as app:
        a=app.create(seed); b_id=app.create(seed+1); app.open(a)
        def count(w):
            return sum(kind=='god' for _,_,kind,_ in app.journal(w))
        baseline=count(a),count(b_id)
        cash=app.cash()
        ctx=b.new_context(viewport={'width':width,'height':900})
        page=ctx.new_page(); page.set_default_timeout(12000)
        errs=[]; posts=[]; ready=[]; switch=ctx.new_page()
        page.on('pageerror',lambda e:errs.append(str(e)))
        switch.goto(app.url+'/menu/',wait_until='domcontentloaded')
        def open_other():
            # The other real Desktop tab changes the opening; no fixture handler.
            assert switch.evaluate("""async(id)=>(await fetch('/app/api/worlds/'+id+'/open',{method:'POST',
              headers:{'content-type':'application/json','X-AIWorld':'1'},body:'{}'})).ok""",b_id)
        def handle(route):
            if not route.request.url.startswith(app.url+'/'): return route.abort()
            if opts.red and route.request.url.split('?')[0].endswith('/app/core/api.js'):
                # Restore only the pre-fix 412 policy on the exact same real server.
                import subprocess
                old=subprocess.check_output(['git','show','067411e0072087d9456662ba3dcb443602671e4d:viewer/app/core/api.js'])
                return route.fulfill(status=200,content_type='text/javascript',body=old)
            if route.request.url==app.url+'/api/god':
                if mode=='stale':
                    app.call('/api/god',dict(targets=[2],ops=[dict(op='observe',enabled=True)]))
                elif mode=='sending': open_other()
                result=route.fetch();posts.append([result.status,result.json().get('code')])
                if mode=='late':
                    ready.append((route,result));return
                return route.fulfill(response=result)
            return route.continue_()
        page.route('**/*',handle)
        page.goto(app.url,wait_until='domcontentloaded')
        page.wait_for_function('id=>window.__aiw?.R.world.value?.world_id===id',arg=a)
        page.wait_for_timeout(550)
        page.evaluate("""async()=>{const {bus}=await import('/app/core/store.js');window.resets=0;bus.on('world-reset',()=>++window.resets)}""")
        if mode=='prepare':
            page.evaluate("""()=>{const d=crypto.subtle.digest.bind(crypto.subtle);crypto.subtle.digest=async(...args)=>{
               const v=await d(...args);await new Promise(r=>window.releasePreparation=r);return v}}""")
            page.keyboard.press('Alt+g');page.locator('[data-sel="1"]').check()
            page.locator('.gw-tile[data-key=money]').click();page.locator('[data-f=uah]').fill('13.37');page.locator('#gd-go').click()
            page.wait_for_function('typeof releasePreparation==="function"');open_other()
        else:
            yes=draft(page,1337);yes.click()
        if mode=='stale':
            page.wait_for_timeout(1700)
            resets=page.evaluate('window.resets');shown=page.locator('.gw-back').count()
            if opts.shots:
                Path(opts.shots).mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(Path(opts.shots)/f'{"before" if opts.red else "after"}-{width}.png'))
            assert posts==[[412,'stale_god_confirmation']] and app.cash()==cash
            assert (count(a)-baseline[0],count(b_id)-baseline[1])==(1,0) # witness edit only
            if opts.red: assert resets and not shown
            else:
                assert not resets and shown
                assert page.locator('[data-f=uah]').input_value()=='13.37'
                expect(page.locator('#gw-status')).to_contain_text('Мир или его версия изменились')
                assert not page.locator('dialog.gw-review').count()
                page.locator('#gd-go').click();expect(page.locator('[data-confirm=yes]')).to_have_text('Применить')
                page.locator('[data-confirm=no]').click();assert len(posts)==1
        else:
            if mode=='late':
                for _ in range(200):
                    if ready: break
                    page.wait_for_timeout(30)
                assert len(ready)==1
                open_other()
            page.wait_for_function('id=>window.__aiw?.R.world.value?.world_id===id',arg=b_id)
            assert not page.locator('dialog.gw-back,dialog.gw-review').count()
            if mode=='prepare':page.evaluate('releasePreparation()')
            if mode=='late':
                route,result=ready.pop();route.fulfill(response=result)
            page.wait_for_timeout(250);assert not page.locator('dialog.gw-back,dialog.gw-review').count()
            assert not page.get_by_text('Вмешательство применено',exact=True).count()
            assert posts=={'sending':[[412,None]],'late':[[200,None]],'prepare':[]}[mode]
            assert (count(a)-baseline[0],count(b_id)-baseline[1])==(int(mode=='late'),0)
            app.open(a)
            page.wait_for_function('id=>window.__aiw?.R.world.value?.world_id===id',arg=a)
            assert app.cash()-cash==1337*int(mode=='late')
            resets=page.evaluate('window.resets');shown=page.locator('.gw-back').count()
        assert not errs,errs
        ctx.close()
        return dict(seed=seed,width=width,mode=mode,red=opts.red,posts=posts,resets=resets,
                    draft_visible=bool(shown),A_god_delta=count(a)-baseline[0],B_god_delta=count(b_id)-baseline[1],errors=errs)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--bin',required=True);p.add_argument('--seed',type=int,default=201010)
    p.add_argument('--width',nargs='+',type=int,default=[390,1440]);p.add_argument('--red',action='store_true');p.add_argument('--shots')
    opts=p.parse_args()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
        for i,w in enumerate(opts.width):
            for mode in (['stale'] if opts.red else ['stale','prepare','sending','late']):
                print(json.dumps(run(b,opts,w,opts.seed+i,mode)),flush=True)
        b.close()
