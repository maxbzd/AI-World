"""Run the *unmodified* base program with its matching viewer and synthetic seed 80000."""
import argparse
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument('binary', type=Path)
ap.add_argument('home', type=Path)
ap.add_argument('screenshot', type=Path)
args = ap.parse_args()
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    proc = subprocess.Popen([args.binary.resolve(), '--data', tmp, '--port', str(port), '--no-browser'],
                            env=dict(os.environ, AIWORLD_HOME=str(args.home.resolve())), stdout=subprocess.DEVNULL, cwd=args.home.resolve())
    try:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'), headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 920}, reduced_motion='reduce')
        page.set_default_timeout(15000)
        time.sleep(1)
        response = page.request.post(base+'/app/api/worlds', data=dict(name='Исходный мир',seed=80000,residents=60),
                                     headers={'X-AIWorld':'1'})
        assert response.ok, response.text()
        page.goto(base+'/#/social')
        page.wait_for_selector('.rd-social')
        assert not page.locator('#sx-confirmed').count()
        assert 'social-trail' not in page.request.get(base + '/app/pages/social.js').text()
        with page.expect_response(lambda r: '/api/run' in r.url) as result:
            page.locator('[data-run=week]:visible').first.click()
        assert result.value.ok
        page.wait_for_selector('.sx-post')
        events = page.request.get(base+'/api/events?after=125&limit=20').json()['events']
        by_seq = {e['seq']: e for e in events}
        source = by_seq[128]['payload']['actions'][0]['effects'][0][1]
        assert source['id']==1 and source['type']=='post' and by_seq[128]['subject']==34
        assert by_seq[142]['subject']==3 and by_seq[142]['kind']=='reflected'
        assert [by_seq[n]['payload']['actions'][0]['primitive']['kind'] for n in (143,144,145)] == [
            'buy','meet','leisure']
        card = page.locator('.sx-post').filter(has=page.locator('[data-rdkey="person-1"]'))
        card.wait_for()
        assert source['text'] in card.inner_text()
        assert card.locator('[data-rdkey="person-1"]').get_attribute('data-r') == '34'
        assert not page.locator('.sx-trail').count()
        card.evaluate("el=>el.scrollIntoView({block:'center'})")
        page.wait_for_timeout(750)
        print('Stock post 1, seq 128:', card.inner_text())
        print('Reader 3: reflected at', by_seq[142]['date'], 'no sourced subscription.')
        page.screenshot(path=args.screenshot, quality=91, animations='disabled')
        browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)
