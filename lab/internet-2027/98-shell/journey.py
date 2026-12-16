"""Exercise actual R6 viewer and Desktop. No test data injection in the happy path."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

from playwright.sync_api import sync_playwright
from check import api, desktop


def snapshot(call):
    """Engine digest plus the independently observable clock, journal and wallets."""
    state = call('/api/world')
    wallet = [(p['id'], round(p['cash_uah'] * 100)) for p in state['residents']]
    events = call('/api/events?after=0&limit=1000')
    assert events['head_seq'] == len(events['events']), 'test needs pagination'
    def digest(obj):
        return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()
    return dict(digest=state['digest'], minute=state['now_minutes'], seed=state['seed'],
                head=events['head_seq'], journal=digest(events['events']),
                wallets=digest(wallet), total_minor=sum(a for _, a in wallet))


def new_page(browser, base, width, errors, writes):
    page = browser.new_page(viewport=dict(width=width, height=860),
                            locale='ru-RU', reduced_motion='reduce')
    page.set_default_timeout(10000)
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    def track(r):
        if r.url.startswith('http') and not r.url.startswith(base+'/'):
            errors.append('external: '+r.url)
        if r.method != 'GET' and '/api/' in r.url:
            writes.append(r.url[len(base):])
    page.on('request', track)
    return page


def journey(browser, base, args, seed, width):
    errors, writes = [], []
    p = new_page(browser,base,width,errors,writes)
    call = api(p.request, base)
    created = call('/app/api/worlds',name=f'Линия {seed}',residents=60,seed=seed)
    assert created['opened'], created
    origin = created['id']
    clone = call('/app/api/worlds/'+origin+'/duplicate',name=f'Линия {seed}',reseed=False)['id']
    assert clone != origin
    before = snapshot(call)
    hero = call('/api/world')['residents'][0]
    hero_key = 'person:'+str(hero['id'])
    panel = p.locator('.net98')
    net = lambda x: panel.locator('[data-net="'+x+'"]')
    tile = lambda zone, key: panel.locator(f'[data-zone="{zone}"][data-key="{key}"]')
    cdp = p.context.new_cdp_session(p)
    def heap():
        cdp.send('HeapProfiler.collectGarbage')
        return cdp.send('Runtime.getHeapUsage')['usedSize']
    def screen(key, shot=False):
        p.locator(f'.net98[data-page="{key}"]').wait_for()
        assert panel.evaluate('el=>el.scrollWidth<=el.clientWidth+1 && el.clientWidth<=innerWidth')
        assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
        if shot and args.screens:
            p.evaluate('document.fonts.ready')
            p.screenshot(path=args.screens/f'{width}-{key.split(":")[0]}.jpg',
                         quality=86, animations='disabled')
    def menu():
        p.locator('#play-open').click()
        p.locator('[data-nav=internet]').press('Enter')
        screen('home')
    def time_one_day():
        start = time.perf_counter()
        with p.expect_response(lambda r:r.url.endswith('/api/run')) as r:
            p.keyboard.press('Alt+1')
        assert r.value.ok, r.value.text()
        p.wait_for_function('window.__aiw.R.world.value?.now_minutes === 1440 && !window.__aiw.state.run.active')
        return round((time.perf_counter()-start)*1000,1)

    try:
        p.goto(base+'/#/people?r='+str(hero['id']))
        launch = p.locator('.drawer [data-act=internet]')
        launch.wait_for()
        p.wait_for_function('!!window.__aiw.R.world.value')
        initial = heap()
        start = time.perf_counter()
        launch.press('Enter')
        screen(hero_key)
        open_ms = round((time.perf_counter()-start)*1000,1)
        assert panel.locator('h1').inner_text() == hero['name']
        assert net('watch').get_attribute('aria-pressed') == 'true'
        assert not net('save').count()
        screen(hero_key,True)
        tile('directory','site').press('Enter')
        screen('site',True)
        assert panel.locator('[data-zone=results]').count() == 18
        net('more').press('Enter')
        assert panel.locator('[data-zone=results]').count() == 36
        target = tile('related','cities')
        target.focus()
        target.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
        scroll = p.evaluate('document.querySelector("#view").scrollTop')
        assert scroll > 0
        target.press('Enter')
        screen('cities',True)
        assert sum(int(x) for x in panel.locator('li b').all_inner_texts()) == 60
        net('sort').press('Enter')
        assert [int(x) for x in panel.locator('li b').all_inner_texts()] == sorted(
            [int(x) for x in panel.locator('li b').all_inner_texts()],reverse=True)
        net('back').press('Enter')
        screen('site')
        p.wait_for_timeout(140)
        shift = p.evaluate('document.querySelector("#view").scrollTop') - scroll
        assert abs(shift) <= 1, (scroll,shift)
        assert target.evaluate('el=>document.activeElement===el')
        assert panel.locator('[data-zone=results]').count() == 36
        p.go_back()
        screen(hero_key)
        net('back').click()
        launch.wait_for()
        launch.click()
        screen(hero_key)
        net('personal').click()
        net('save').click()
        assert net('save').get_attribute('aria-pressed') == 'true'
        net('home').click()
        screen('home')
        assert tile('saved',hero_key).count() == 1
        assert tile('recent','site').count() == 1
        checkbox = panel.locator('[data-net=section][data-key=apps]')
        checkbox.uncheck()
        assert not panel.locator('[data-section98=apps]').count()
        net('browser').select_option(label='Firefox')
        assert not panel.locator('[data-zone=tab]').count()
        assert not panel.locator('[data-zone=saved]').count()
        assert panel.locator('[data-section98=apps]').count()
        net('browser').select_option(label='Chrome')
        assert tile('saved',hero_key).count() == 1
        assert not panel.locator('[data-section98=apps]').count()
        checkbox.check()
        net('watch').click()
        probe = '<img src=x onerror=alert(1)>'
        net('search').fill(probe)
        assert 'Совпадений нет' in panel.inner_text()
        assert not panel.locator('img').count() and probe not in p.url
        net('search').fill(hero['name'])
        assert tile('results',hero_key).count() == 1
        net('search').fill('Поколения')
        tile('results','ages').click()
        screen('ages')
        assert sum(int(x) for x in panel.locator('li b').all_inner_texts()) == 60
        net('back').click()
        screen('home')
        assert net('search').input_value() == 'Поколения'
        net('search').clear()
        net('god').click()
        net('cancel-god').press('Enter')
        assert not p.locator('.gw-back').count()
        net('god').click()
        net('confirm-god').press('Enter')
        p.locator('dialog.gw-back[open]').wait_for()
        p.keyboard.press('Escape')
        p.locator('dialog.gw-back[open]').wait_for(state='detached')
        net('close').first.click()
        screen('home',True)
        old_url = p.url
        active_heap = heap()
        assert snapshot(call) == before, 'UI changed the world'
        assert not [path for path in writes if path.startswith('/api/')], writes
        # Re-enter a different world with the same name, seed, people and money.
        net('switch').click()
        p.locator(f'.slot[data-id="{clone}"] [data-a=play]').click()
        p.locator('#play-open').wait_for()
        assert call('/api/world')['world_id'] == clone
        assert snapshot(call) == before
        menu()
        assert not panel.locator('[data-zone=tab], [data-zone=recent], [data-zone=saved]').count()
        p.goto(old_url)
        screen('home')
        p.get_by_text('Эта страница больше недоступна.',exact=False).wait_for()
        assert not panel.locator('[data-zone=tab], [data-zone=recent], [data-zone=saved]').count()
        on_ms = time_one_day()
        after = snapshot(call)
        assert after['minute'] == 1440 and after['digest'] != before['digest']
        screen('home')
        p.evaluate("localStorage.setItem('aiw.internet98','off')")
        call('/app/api/worlds/'+origin+'/open',_post=True)
        p.goto(base+'/?off=1#/people?r='+str(hero['id']))
        p.locator('.drawer .rh-actions').wait_for()
        assert not p.locator('[data-act=internet],[data-nav=internet]').count()
        assert not p.evaluate("window.__aiw.PAGES.includes('internet')")
        assert snapshot(call) == before
        off_ms = time_one_day()
        assert snapshot(call) == after
        assert not errors, errors
        result = dict(seed=seed, width=width, resident=hero['id'], world_id=origin, clone=clone,
                      before=before, after=after, open_ms=open_ms, scroll=scroll,
                      scroll_delta=shift, base_heap=initial, home_heap=active_heap,
                      day_on_ms=on_ms, day_off_ms=off_ms)
        print(json.dumps(result),flush=True)
        return result
    except Exception:
        print('FAIL',width,p.url,errors,writes,p.locator('body').inner_text()[:520],flush=True)
        raise
    finally:
        p.close()


def resume(browser,base,record):
    errors, writes = [], []
    p = new_page(browser,base,record['width'],errors,writes)
    call = api(p.request,base)
    call('/app/api/worlds/'+record['clone']+'/open',_post=True)
    assert snapshot(call) == record['after']
    p.goto(base+'/#/people?r='+str(record['resident']))
    p.locator('.drawer [data-act=internet]').click()
    p.locator('.net98 [data-zone=directory]').click()
    p.locator('.net98 [data-zone=related][data-key=cities]').click()
    p.locator('.net98[data-page=cities]').wait_for()
    assert snapshot(call) == record['after']
    assert not errors, errors
    p.close()
    print('resumed',record['clone'],record['after']['digest'],flush=True)


def main():
    arg = argparse.ArgumentParser()
    arg.add_argument('--seed',type=int,default=98001)
    arg.add_argument('--binary',type=Path,default=Path(os.environ.get('AIWORLD_BINARY','target/release/AIWorld')))
    arg.add_argument('--screens',type=Path)
    arg.add_argument('--widths',type=int,nargs='+',default=[390,768,1440])
    args = arg.parse_args()
    if args.screens:
        args.screens.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        start = Path(tmp)/'fresh'
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'),
                                     args=['--disable-dev-shm-usage'],headless=True)
        print('Chromium',browser.version,flush=True)
        with desktop(start,args.binary) as base:
            records = [journey(browser,base,args,args.seed+i,width) for i,width in enumerate(args.widths)]
        # A second Desktop process sees a physical copy, not a cached tab.
        copied = Path(tmp)/'copied'
        shutil.copytree(start,copied)
        with desktop(copied,args.binary) as base:
            for result in records:
                resume(browser,base,result)
        browser.close()


if __name__ == '__main__':
    main()
