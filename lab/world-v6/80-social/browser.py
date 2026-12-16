"""Disposable Desktop profile. Real Chromium clicks, no synthetic DOM or mocked API."""
import argparse
import json
import contextlib
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument('--binary', type=Path, default=Path(os.environ.get('CARGO_TARGET_DIR', 'target'))/'release/AIWorld')
ap.add_argument('--mode', default='C')
ap.add_argument('--seeds', type=int, nargs='+', default=[80301, 80302])
ap.add_argument('--output', type=Path, default=Path(__file__).resolve().parent/'screens')
args = ap.parse_args()
args.output.mkdir(parents=True, exist_ok=True)


def test(browser, base, seed, width):
    page = browser.new_page(viewport=dict(width=width, height=920 if width > 600 else 844),
                            locale='ru-RU', reduced_motion='reduce')
    page.set_default_timeout(12000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))

    def post(path, **body):
        r = page.request.post(base + path, data=body, headers={'X-AIWorld': '1'})
        assert r.ok, r.text()
        return r.json()

    def get(path):
        r = page.request.get(base + path)
        assert r.ok, r.text()
        return r.json()

    def snap(label):
        page.evaluate('document.fonts.ready')
        page.screenshot(path=args.output/f'{seed}-{width}-{label}.jpg', quality=91, animations='disabled')

    def center(card):
        card.evaluate("el => el.scrollIntoView({block:'center',behavior:'instant'})")
        page.wait_for_timeout(280)
        assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
        assert card.evaluate('el=>el.scrollWidth<=el.clientWidth+1 && el.getBoundingClientRect().width<=innerWidth')

    try:
        world = post('/app/api/worlds', name='Публикации ' + str(seed), residents=60, seed=seed)['id']
        page.goto(base+'/#/social')
        page.wait_for_selector('.rd-social')
        page.wait_for_selector('#sx-confirmed')
        page.wait_for_timeout(600)
        assert page.locator('.sx-post').count() == 0
        print('ready', seed, width, page.locator('[data-run=month]:visible').count(), flush=True)
        for _ in range(3):
            if page.locator('[data-run=month]:visible').count():
                with page.expect_response(lambda r: '/api/run' in r.url) as result:
                    page.locator('[data-run=month]:visible').first.click()
                assert result.value.ok
                page.locator('[data-run=month]:not([disabled])').first.wait_for(state='attached')
            else:
                page.keyboard.press('Alt+3')
                page.wait_for_timeout(900)
        assert get('/api/world')['date'] == '2019-04-01'
        if args.mode != 'OFF':
            page.wait_for_selector('.sx-trail li',state='attached')
            page.locator('#sx-confirmed').click()
            card = page.locator('.sx-post').first
            card.locator('summary').click()
            assert card.locator('li').count() > 0
        page.reload()
        page.wait_for_selector('.sx-trail')
        page.wait_for_function("!document.querySelector('.rd-discreet[role=status]')")
        page.wait_for_timeout(800)
        head = get('/api/events?after=0&limit=1')['head_seq']
        digest = get('/api/world')['digest']
        post_card = page.locator('.sx-post').filter(has=page.locator('.sx-trail li')).first
        if args.mode == 'OFF':
            assert not page.locator('.sx-trail li').count()
            card = page.locator('.sx-post').first
            card.locator('summary').click()
            center(card)
            assert 'подтверждённых' in card.inner_text().lower()
            assert get('/api/world')['digest'] == digest
            assert get('/api/events?after=0&limit=1')['head_seq'] == head
            assert not errors, errors
            snap('off')
            print('OFF',seed,head,digest,flush=True)
            return
        print('confirmed', page.locator('#sx-confirmed').inner_text(), 'head', head, flush=True)
        await_empty = page.locator('.sx-post').filter(has_not=page.locator('.sx-trail li')).first
        await_empty.locator('summary').click()
        assert 'нет' in await_empty.locator('.sx-trail').inner_text()
        center(await_empty)
        snap('empty')
        page.locator('#sx-confirmed').click()
        post_card.wait_for()
        post_card.locator('summary').click()
        center(post_card)
        assert 'Расчётные реакции' in post_card.inner_text()
        if width <= 520:
            # The time must not force a name into a one-character last line.
            assert post_card.locator('.who').evaluate('el=>el.getBoundingClientRect().width > 190')
            assert post_card.locator('.sx-ph time').evaluate('el=>el.getBoundingClientRect().top>=el.previousElementSibling.getBoundingClientRect().bottom')
        snap('post')
        rows = post_card.locator('li').count()
        current = post_card.locator('details').get_attribute('data-trail')
        assert rows and post_card.locator('details').get_attribute('open') is not None
        for selector in ['li', 'footer']:
            button = post_card.locator(selector+' [data-source]').first
            seq = int(button.get_attribute('data-source'))
            ev = get(f'/api/events?after={seq-1}&limit=1')['events'][0]
            assert ev['seq'] == seq
            if selector == 'li':
                origin = ev['payload']['actions'][0]['follow_origin']
                assert origin['post'] == int(current)
            else:
                assert any(f.get('type') == 'post' and f['id'] == int(current)
                           for a in ev['payload']['actions'] for who, f in a['effects'])
            button.click()
            panel = page.locator('dialog.sx-source')
            panel.wait_for()
            assert '№'+str(seq) in panel.inner_text()
            assert 'follow_origin' not in panel.inner_text()
            assert panel.evaluate('el=>el.scrollWidth<=el.clientWidth+1 && el.getBoundingClientRect().width<=innerWidth')
            if selector == 'li':
                snap('source')
            panel.get_by_text('Закрыть').click()
            panel.wait_for(state='detached')
        assert get('/api/events?after=0&limit=1')['head_seq'] == head
        assert get('/api/world')['digest'] == digest
        post('/app/api/world/close')
        post('/app/api/worlds/'+world+'/open')
        page.goto(base+'/#/social')
        page.reload()
        page.wait_for_selector('.sx-trail li',state='attached')
        page.wait_for_timeout(700)
        page.locator('#sx-confirmed').click()
        assert page.locator(f'[data-trail="{current}"] li').count() == rows
        assert get('/api/events?after=0&limit=1')['head_seq'] == head
        assert get('/api/world')['digest'] == digest
        assert not errors, errors
        print(json.dumps(dict(seed=seed,width=width,head=head,post=current,rows=rows,digest=digest),ensure_ascii=False),flush=True)
    except Exception:
        # A crashed target cannot take a picture. Preserve the original error.
        with contextlib.suppress(Exception):
            print(errors, page.locator('body').inner_text()[:700],flush=True)
            snap('debug')
        raise
    finally:
        page.close()


with tempfile.TemporaryDirectory() as data, sync_playwright() as pw:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    proc = subprocess.Popen([args.binary, '--no-browser', '--data', data, '--port', str(port)],
                            env=dict(os.environ, AIWORLD_HOME=os.getcwd(), AIWORLD_SOCIAL=args.mode),
                            stdout=subprocess.DEVNULL)
    try:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'), headless=True,
                                     args=['--disable-dev-shm-usage'])
        print(browser.version,flush=True)
        time.sleep(1)
        for i, seed in enumerate(args.seeds):
            test(browser, base, seed, [1440,390][i%2])
        browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)
