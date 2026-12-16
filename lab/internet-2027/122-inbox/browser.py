"""Exercises the actual R6 Desktop without browser/network credentials."""
import json, os, sys, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright
from inspect_world import desktop, request


def drive(browser, base, seed, width, photos):
    page=browser.new_page(viewport=dict(width=width,height=860), locale='ru-RU', reduced_motion='reduce')
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.set_default_timeout(9000)
    world=request(base,'/app/api/worlds',name=f'Январь {seed}',seed=seed,residents=60)
    assert world['opened']
    def live():
        return request(base,'/api/world')
    def ctl(act):
        return page.locator('[data-ib='+act+']').first
    def tab(t):
        return page.locator('[data-ib=tab][data-id='+t+']')
    def snap(label):
        page.wait_for_timeout(150)
        issues=page.locator('.ib').evaluate("""el=>[el,...el.querySelectorAll('.ib-row,.ib-bar,.ib-source,.ib-actions,.ib-tabs')].filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>x.className)""")
        assert not issues,(width,label,issues)
        if photos:
            page.screenshot(path=str(photos/f'{seed}-{width}-{label}.jpg'),quality=80)
    try:
        page.goto(base+'/#/social')
        page.locator('#play-open').press('Enter')
        inbox=page.get_by_role('link',name='Входящие',exact=True)
        inbox.wait_for()
        assert inbox.get_attribute('data-nav')=='inbox'
        inbox.press('Enter')
        page.locator('#play-menu').wait_for(state='hidden')
        ctl('on').wait_for()
        ctl('on').press('Enter')
        ctl('show').wait_for()
        ctl('show').click()
        page.get_by_text('Сейчас пусто',exact=True).wait_for()
        # Move the world by the game API while the real viewer is open.
        request(base,'/api/run',days=30)
        page.reload()
        ctl('show').wait_for()
        if width==390:
            snap('quiet')
        ctl('show').click()
        ctl('open').wait_for()
        w=live()
        assert w['world_id']==world['id']
        ref=ctl('open').get_attribute('data-id')
        snap('list')
        ctl('open').press('Enter')
        ctl('back').wait_for()
        assert '№'+ref in page.locator('.ib-source').inner_text()
        if width==768: snap('source')
        page.keyboard.press('Escape')
        ctl('open').wait_for()
        assert page.evaluate("document.activeElement.dataset.ib")== 'open'
        # Older sources live inside <details>. Restoring focus to a closed
        # disclosure would strand keyboard users outside the previous item.
        while not page.locator('.ib details').count() and ctl('more').count():
            ctl('more').click()
            ctl('open').wait_for()
        older_checked=bool(page.locator('.ib details').count())
        if seed in (12201,12217):
            assert older_checked
        if older_checked:
            first=page.locator('.ib details').first
            first.locator('summary').click()
            older=first.locator('button').last
            old=older.get_attribute('data-id')
            older.press('Enter')
            ctl('back').wait_for()
            page.keyboard.press('Escape')
            page.locator(f'.ib details[open] button[data-id="{old}"]').wait_for()
            assert page.evaluate("document.activeElement.dataset.id")==old
        page.locator('.ib [name=start]').fill('07:00')
        page.locator('.ib form button').click()
        ctl('later').wait_for()
        ctl('later').click()
        tab('later').wait_for()
        assert '· 1' in tab('later').inner_text()
        page.reload()
        tab('later').click()
        ctl('now').wait_for()
        assert ctl('open').get_attribute('data-id')==ref
        ctl('now').click()
        tab('now').click()
        ctl('mute').click()
        tab('muted').click()
        ctl('sound').wait_for()
        page.reload()
        tab('muted').click()
        ctl('sound').click()
        tab('now').click()
        ctl('open').wait_for()
        assert ctl('open').get_attribute('data-id')==ref
        assert live()['digest']==w['digest']
        # Fail a real request, never substitute a fake success.
        page.route('**/api/inbox',lambda r:r.abort(),times=1)
        ctl('open').click()
        ctl('retry').wait_for()
        assert not page.locator('.ib-source').count()
        assert ctl('off').count()==1
        ctl('retry').click()
        ctl('open').wait_for()
        ctl('off').click()
        ctl('on').wait_for()
        page.reload()
        ctl('on').wait_for()
        ctl('on').click()
        ctl('open').wait_for()
        # Corruption must be explicit; the UI cannot silently reset it.
        page.evaluate("""()=>{const k=Object.keys(localStorage).find(k=>k.startsWith('aiw.inbox.'));localStorage.setItem(k,'X')}""")
        page.reload()
        ctl('reset').click()
        ctl('on').click()
        ctl('show').click()
        ctl('open').wait_for()
        # Keep a genuine old response in flight while Desktop switches saves.
        other=request(base,f"/app/api/worlds/{world['id']}/duplicate",name='Копия')
        assert other['id']!=world['id']
        seen=[]
        def delayed(route):
            actual=route.fetch()
            assert actual.ok
            seen.append(page.locator('.ib').inner_text().find('Проверяем доступ')>=0)
            request(base,f"/app/api/worlds/{other['id']}/open",_post=True)
            route.fulfill(response=actual)
        page.route('**/api/inbox',delayed,times=1)
        ctl('open').click()
        ctl('reload').wait_for()
        assert seen==[True] and not page.locator('.ib-source').count()
        ctl('reload').click()
        ctl('on').wait_for()
        assert live()['world_id']==other['id']
        assert not errors,errors
        print(json.dumps(dict(width=width,seed=seed,world=world['id'],copy=other['id'],
             source=ref,menu=True,older=older_checked,loading=True,stale_denied=True,errors=len(errors),digest=w['digest'])),flush=True)
    except Exception:
        print(page.url,page.locator('body').inner_text()[:550],errors,file=sys.stderr)
        raise
    finally:
        page.close()


if __name__=='__main__':
    assert __debug__
    photos=Path(sys.argv[3]) if len(sys.argv)>3 else None
    if photos: photos.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'),headless=True,
                                   args=['--disable-dev-shm-usage'])
        print(json.dumps(dict(chromium=browser.version)),flush=True)
        with desktop(sys.argv[1],folder) as base:
            for width in (390,768,1440):
                drive(browser,base,int(sys.argv[2]),width,photos)
        browser.close()
