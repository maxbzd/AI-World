"""Fault injection explicitly confined to this lab, never served to players."""
import argparse
import os
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright
from check import api, desktop
from journey import new_page, snapshot


def tests(browser,base,seed):
    errors, writes = [], []
    p = new_page(browser,base,390,errors,writes)
    call = api(p.request,base)
    world = call('/app/api/worlds',name='Начало',residents=60,seed=seed)['id']
    second = call('/app/api/worlds/'+world+'/duplicate',name='Начало',reseed=False)['id']
    initial = snapshot(call)
    here = p.locator('.net98')
    home = p.locator('.net98[data-page=home]')
    retry = here.locator('[data-net=retry]')
    endpoint = '**/app/api/worlds'
    try:
        # Keep the fault active until it is observed, including any initial
        # focus-driven revalidation. A single intercepted request is racy.
        p.route(endpoint,lambda r:r.fulfill(status=503,body='untrusted'))
        p.goto(base+'/#/internet')
        retry.wait_for()
        p.unroute(endpoint)
        assert 'untrusted' not in here.inner_text()
        assert not here.locator('input').count()
        p.route(endpoint,lambda r:r.fulfill(json=dict(current=second,worlds=[dict(id=second,name='wrong')])),times=1)
        retry.click()
        here.get_by_text('Мир изменился',exact=False).wait_for()
        assert 'wrong' not in here.inner_text()
        retry.click()
        home.wait_for()
        print('ok: 503 → mismatch → retry')
        # Pause an old response, leave the page, and return after a new mount.
        delayed = []
        p.route(endpoint,lambda r:delayed.append(r),times=1)
        p.reload()
        here.get_by_text('Проверяем открытый мир',exact=False).wait_for()
        for _ in range(100):
            if delayed: break
            p.wait_for_timeout(20)
        assert delayed
        here.locator('[data-go=overview]').click()
        here.wait_for(state='detached')
        p.locator('#play-open').click()
        p.locator('[data-nav=internet]').click()
        home.wait_for()
        delayed[0].fulfill(json=dict(current=world,worlds=[dict(id=world,name='old response')]))
        p.wait_for_timeout(100)
        assert 'old response' not in here.inner_text() and 'Начало' in here.inner_text()
        print('ok: delayed reply after cancellation')
        # The physical Back stack contains a different browser. The shell
        # button must restore the previous Chrome frame, not Firefox's home.
        here.locator('[data-net=personal]').click()
        here.locator('[data-zone=directory]').click()
        here.locator('[data-zone=related][data-key=cities]').click()
        profiles = here.locator('[data-net=browser]')
        profiles.select_option(label='Firefox')
        home.wait_for()
        here.locator('[data-zone=apps][data-key=ages]').click()
        profiles.select_option(label='Chrome')
        p.locator('.net98[data-page=cities]').wait_for()
        here.locator('[data-net=back]').click()
        p.wait_for_function("document.querySelector('.net98')?.dataset.page !== 'cities'")
        assert here.get_attribute('data-page') == 'site',here.get_attribute('data-page')
        print('ok: profile-local back')
        here.locator('[data-zone=results]').last.focus()
        p.evaluate('document.querySelector("#view").scrollTop=470')
        p.wait_for_timeout(100)
        original = p.evaluate('document.querySelector("#view").scrollTop')
        assert original == 470,original
        p.locator('#play-tabs [data-page=people]').click()
        here.wait_for(state='detached')
        p.go_back()
        p.locator('.net98[data-page=site]').wait_for()
        p.wait_for_timeout(120)
        delta = p.evaluate('document.querySelector("#view").scrollTop') - 470
        assert abs(delta) <= 1,delta
        print('ok: R6 round-trip')
        here.locator('[data-zone=shortcut][data-key=ages]').press('Enter')
        p.locator('.net98[data-page=ages]').wait_for()
        here.locator('[data-net=home]').click()
        search = here.locator('[data-net=search]')
        search.fill('№1')
        assert here.locator('[data-zone=results]').count() == 1
        search.evaluate('el=>el.setSelectionRange(0,1)')
        p.evaluate('window.dispatchEvent(new Event("focus"))')
        home.wait_for()
        assert search.evaluate('el=>el.selectionStart===0 && el.selectionEnd===1')
        print('ok: exact ID and cursor on revalidation')
        def corrupt(route):
            result = route.fetch().json()
            result['residents'][0]['name'] = '<img src=x onerror=alert(9)>' + 'Щ'*180
            result['residents'][1].update(name='ЗакрытоеИмя', visibility='private')
            result['residents'][2]['diary'] = ['ЗакрытаяМысль']
            route.fulfill(json=result)
        p.route('**/api/world',corrupt)
        p.reload()
        home.wait_for()
        search = here.locator('[data-net=search]')
        for name in ['ЗакрытоеИмя','ЗакрытаяМысль']:
            search.fill(name)
            assert 'Совпадений нет' in here.inner_text(),name
        search.fill('onerror')
        here.locator('[data-zone=results]').click()
        here.locator('h1').get_by_text('onerror',exact=False).wait_for()
        assert not here.locator('img').count()
        assert here.evaluate('el=>el.scrollWidth<=el.clientWidth')
        print('ok: closed name, diary, long untrusted text')
        # No successful verification without a stable host-issued ID.
        p.unroute('**/api/world')
        def missing(route):
            result = route.fetch().json()
            result.pop('world_id')
            route.fulfill(json=result)
        p.route('**/api/world',missing)
        p.reload()
        here.get_by_text('Нет идентификатора',exact=False).wait_for()
        assert not here.locator('[data-zone]').count()
        assert initial == snapshot(call)
        assert not [path for path in writes if path.startswith('/api/')],writes
        assert not errors,errors
        print('ok: no host scope, no writes')
    finally:
        p.close()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--binary',type=Path,default=Path(os.environ.get('AIWORLD_BINARY','target/release/AIWorld')))
    ap.add_argument('--seed',type=int,default=98007)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as data, sync_playwright() as pw, desktop(data,args.binary) as base:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'),headless=True,
                                     args=['--disable-dev-shm-usage'])
        tests(browser,base,args.seed)
        browser.close()
