"""Chromium + unmodified Desktop API. The optional profile fixture is NOT R6 gameplay."""
import argparse
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[2]
ap = argparse.ArgumentParser()
ap.add_argument('--binary', default=os.getenv('AIWORLD_82', 'target/release/AIWorld'))
ap.add_argument('--seed', type=int, default=82001)
ap.add_argument('--out', type=Path, required=True)
ap.add_argument('--fixture', action='store_true')
ap.add_argument('--dossier', action='store_true')
ap.add_argument('--bench', action='store_true')
ap.add_argument('--switch',choices=['stock','guard'],help='run only the two-save regression')
ap.add_argument('--stock-root',type=Path,help='unmodified R6 source tree for --switch stock')
ap.add_argument('--contract', type=Path, help='optional №81 contract.json (never served)')
ap.add_argument('--widths', type=int, nargs='+', default=[1440, 768, 390])
args = ap.parse_args()
args.out.mkdir(parents=True, exist_ok=True)


def test(browser, base, width):
    page = browser.new_page(viewport={'width': width, 'height': 844 if width == 390 else 960},
                            locale='ru-RU', reduced_motion='reduce')
    page.set_default_timeout(12000)
    errors, writes, keepalive = [], [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text[:240])
            if m.type == 'error' and m.text.startswith(('[bus]', '[page]', '[resource]')) else None)
    def audit(request):
        if request.method=='POST' and request.url==base+'/app/api/heartbeat':
            keepalive.append(request.url)
        elif request.method!='GET':
            writes.append((request.method,request.url))
    page.on('request',audit)
    loc = page.locator

    def api(path, body=None):
        response = (page.request.get(base+path) if body is None else
                    page.request.post(base+path, data=body, headers={'X-AIWorld':'1'}))
        assert response.ok, response.text()[:200]
        return response.json()

    def check():
        page.evaluate('document.fonts.ready')
        broken = page.evaluate("""() => [...document.querySelectorAll(
          '.pf,.pf-hero,.pf-body,.pf-card,.pf-top,.pf-copy,.pf-tabs,.pf-entry,.pf-grid,.pf h1,.pf-rows'
        )].filter(e=>e.scrollWidth>e.clientWidth+1 || e.getBoundingClientRect().right>innerWidth+1)
          .map(e=>[e.className,e.scrollWidth,e.clientWidth])""")
        assert not broken, broken[:8]
        assert not errors, errors
        assert not writes, writes[:5]

    def snap(name):
        check()
        page.screenshot(path=args.out/f'{args.seed}-{width}-{name}.jpg',quality=89,animations='disabled')

    def history():
        page.wait_for_selector('.rd-social')
        page.wait_for_function("!document.querySelector('.rd-discreet[role=status]')")
        page.wait_for_timeout(520)

    def state():
        w = api('/api/world')
        return [w['digest'],w['now_minutes'],api('/api/events?after=0&limit=1')['head_seq']]

    def logged(name, values):
        print(json.dumps(dict(case=name,seed=args.seed,width=width,**values),ensure_ascii=False),flush=True)

    try:
        if width == args.widths[0]:
            save = api('/app/api/worlds',dict(name='Профили '+str(args.seed),residents=60,seed=args.seed))['id']
            page.goto(base+'/#/social')
            history()
            assert not loc('.sx-post').count()
            for _ in range(3):
                with page.expect_response(lambda r:'/api/run' in r.url) as result:
                    if loc('[data-run=month]:visible').count():
                        loc('[data-run=month]:visible').first.click()
                    else:
                        page.keyboard.press('Alt+3')
                assert result.value.ok
                page.wait_for_function("!!document.querySelector('[data-run=month]:not([disabled])')")
            assert api('/api/world')['date']=='2019-04-01'
            before=state()
            api('/app/api/world/close',{})
            api('/app/api/worlds/'+save+'/open',{})
            assert before==state()
        if args.switch:
            from switch import switch
            switch(page,base,save,args.seed,api,state,args.switch)
            return
        page.goto(base+'/#/social')
        page.reload()
        history()
        world = api('/api/world')
        original=state()
        writes.clear()
        recent={p['id']:p for p in world['posts']}
        people={r['id']:r for r in world['residents']}
        candidates=[p for p in list(recent.values())[4:30]
                    if any(p['author'] in r['following'] for r in people.values())]
        target=(candidates or list(recent.values())[4:5])[0]
        author=target['author']
        card=loc('.sx-post').filter(has=loc(f'[data-trail="{target["id"]}"]')).first
        card.locator('summary').click()
        link=card.locator('a[data-rdkey^=profile-]')
        link.evaluate("e=>e.scrollIntoView({block:'center',behavior:'instant'})")
        page.wait_for_timeout(200)
        getpos=lambda:loc('#view').evaluate('v=>v.scrollTop')
        y=getpos()
        assert y>0
        link.focus()
        page.keyboard.press('Enter')
        loc('.pf-hero').wait_for()
        page.wait_for_function("document.querySelector('#pf-sheet')?.sheet != null")
        assert loc('.pf h1').inner_text()==people[author]['name']
        assert 'Архив R6' in loc('.pf-cover').inner_text()
        deep=page.url
        snap('archive')
        post=loc(f'[data-pf-post="{target["id"]}"]')
        assert target['text'] in post.inner_text()
        post.locator('a').click()
        loc('.pf-thread').wait_for()
        assert target['text'] in loc('.pf-thread').inner_text()
        assert 'не хранит текст' in loc('.pf-thread').inner_text()
        page.go_back()
        loc('.pf-hero').wait_for()
        readers={2**52+r['id'] for r in people.values() if author in r['following']}
        follows={2**52+i for i in people[author]['following']}
        for tab, ids in [('followers',readers),('following',follows)]:
            loc(f'.pf-numbers [data-pf-tab={tab}]').click()
            loc(f'.pf-main [data-pf-tab={tab}]').wait_for()
            rendered=loc('.pf-main [data-pf-account]').evaluate_all('xs=>xs.map(x=>Number(x.dataset.pfAccount))')
            assert set(rendered)==ids, (tab,rendered,ids)
            if ids:
                loc('.pf-main [data-pf-account]').first.click()
                page.wait_for_function('(s)=>location.href!=s && !location.hash.includes("tab=")',arg=deep)
                loc('.pf-hero').wait_for()
                page.go_back()
                loc(f'.pf-main [data-pf-tab={tab}]').wait_for()
        loc('.pf-feed').click()
        card.wait_for()
        page.wait_for_timeout(120)
        dy=abs(y-getpos())
        assert dy<=1, (dy,y,getpos())
        assert card.locator('[data-trail][open]').count()
        assert link.evaluate('e=>e===document.activeElement')
        # A filtered feed keeps its query across browser Back.
        loc('#sx-q').fill(people[author]['name'])
        page.wait_for_selector('.rd-selected')
        loc('.sx-post a[data-rdkey^=profile-]').first.click()
        loc('.pf-hero').wait_for()
        page.go_back()
        loc('.rd-selected').wait_for()
        assert loc('#sx-q').input_value()==people[author]['name']
        if args.dossier:
            loc('.sx-post .who [data-r]').first.click()
            loc('.rh-actions a:has-text("Профили")').click()
            loc('.pf-directory .pf-entry').first.click()
            loc('.pf-hero').wait_for()
            assert loc('.pf h1').inner_text()==people[author]['name']
        page.goto(deep)
        page.reload()
        loc('.pf-hero').wait_for()
        assert loc('.pf h1').inner_text()==people[author]['name']
        assert state()==original
        check()
        logged('Desktop',dict(state=original,post=target['id'],author=author,readers=len(readers),
              following=len(follows),scroll_drift=dy,writes=len(writes),desktop_keepalive=len(keepalive),dossier=args.dossier))
        if args.fixture:
            page.goto(base+'/#/social')
            history()
            from scenarios import fixtures
            fixtures(page,width,check,snap,logged,args)
            check()
            assert state()==original
    except Exception:
        print('FAIL',page.url,errors,writes[:2],loc('#page-host').inner_text(timeout=1000)[:800],flush=True)
        page.screenshot(path=args.out/'debug.jpg')
        raise
    finally:
        page.close()


def main():
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        home = args.stock_root.resolve() if args.stock_root else ROOT
        if args.switch:
            assert len(args.widths)==1 and not args.dossier and not args.fixture
        if args.dossier:
            home = Path(temp)/'preview'
            (home/'viewer').mkdir(parents=True)
            for item in ('providers.toml','data','app'):
                (home/item).symlink_to(ROOT/item)
            for item in (ROOT/'viewer').iterdir():
                if item.name=='app':
                    shutil.copytree(item, home/'viewer/app')
                else:
                    (home/'viewer'/item.name).symlink_to(item)
            subprocess.run(['git','apply',str(LAB/'dossier.patch')],cwd=home, check=True)
        with socket.socket() as s:
            s.bind(('127.0.0.1',0))
            port=s.getsockname()[1]
        base=f'http://127.0.0.1:{port}'
        proc=subprocess.Popen([args.binary,'--no-browser','--data',str(Path(temp)/'save'),'--port',str(port)],
                              env=dict(os.environ,AIWORLD_HOME=str(home),AIWORLD_SOCIAL='OFF'),
                              stdout=subprocess.DEVNULL)
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_82'),headless=True,
                                       args=['--disable-dev-shm-usage'])
            print(browser.version,flush=True)
            time.sleep(1)
            for width in args.widths:
                test(browser,base,width)
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=5)


if __name__=='__main__':
    main()
