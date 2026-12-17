#!/usr/bin/env python3
"""Fresh desktop + Chromium, temporary mock-only data, no saved credentials."""
from contextlib import contextmanager
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
from urllib.request import urlopen
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
H = {'X-AIWorld': '1'}
APP = '/app/api'


@contextmanager
def desktop(data, exe):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    env = dict(PATH=os.environ['PATH'], HOME=str(data), AIWORLD_HOME=str(ROOT))
    with subprocess.Popen([exe, '--no-browser', '--data', data, '--port', str(port)],
                          cwd=ROOT, env=env) as process:
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError('desktop exited')
                try:
                    with urlopen(url + APP + '/ping', timeout=1):
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('desktop did not start')
            yield url
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)


def history(data, identifier):
    path = data / 'worlds' / identifier / 'world.db'
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as conn:
        rows = list(conn.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'))
    conn.close()
    return len(rows), hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def audit_playback(data, identifier, before):
    """Independently check the SQLite event stream after loading Off."""
    path = data / 'worlds' / identifier / 'world.db'
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as conn:
        rows = list(conn.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq'))
    conn.close()
    split = before[0]
    assert len(rows) > split
    assert hashlib.sha256(json.dumps(rows[:split]).encode()).hexdigest() == before[1]
    for stage, part in (('enabled', rows[:split]), ('off', rows[split:])):
        resolved = [json.loads(row[-1]) for row in part if row[2] == 'action_resolved']
        assert resolved
        moves = [a for event in resolved for a in event['actions']]
        dates = [a for a in moves if a['primitive']['kind'] == 'date']
        shared = [event for event in resolved
                  if event['intent'].startswith(('Вместе с #', 'Ещё раз с #'))
                  and any(a['primitive']['kind'] == 'meet' for a in event['actions'])]
        print(stage, 'events:', len(part), 'actions:', len(moves),
              'dates:', len(dates), 'shared activities:', len(shared))
        if stage == 'off':
            assert not dates and not shared


def capture(page, out, name, selector):
    box = page.locator(selector)
    box.wait_for()
    box.scroll_into_view_if_needed()
    assert box.evaluate('(b) => b.scrollWidth <= b.clientWidth+1')
    assert box.evaluate('(b) => b.getBoundingClientRect().left>=0 && b.getBoundingClientRect().right<=innerWidth+1')
    # Keep each original Chromium capture small enough to share. Ask the
    # browser for a more compact full viewport only if the first is too large.
    for quality in (88, 74, 60, 46, 35):
        shot = page.screenshot(path=out / (name + '.jpg'), type='jpeg',
                               quality=quality, animations='disabled')
        if len(shot) <= 94000:
            break


def exercise(browser, url, data, out, seed, pace):
    context = browser.new_context(base_url=url, viewport={'width': 1366, 'height': 925},
                                  reduced_motion='reduce', locale='ru-RU')
    requests = context.request
    errors = []
    page = context.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.set_default_timeout(15000)
    context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(url + '/')
                  else route.abort())
    page.goto('/menu/#new')
    frequency = page.locator('#romance-frequency')
    assert frequency.input_value() == ''
    assert page.locator('.romance-options').is_hidden()
    page.locator('#nw-name').fill('Соседи у реки')
    page.locator('#nw-n').fill('24')
    page.locator('#nw-origin summary').click()
    page.locator('#nw-seed').fill(str(seed))
    page.locator('#nw-origin summary').click()
    frequency.select_option('Regular')
    other = page.locator('input[name="different_only"]')
    assert not other.is_checked()
    other.check()
    page.locator('input[name="express"]').check()
    assert page.locator('input[name="activities"]').is_checked()
    frequency.select_option('Rare')
    assert 'втрое' in page.locator('#romance-hint').inner_text()
    if pace:
        frequency.select_option('Occasional')
        assert 'из трёх' in page.locator('#romance-hint').inner_text()
    page.goto('/menu/#settings')
    page.wait_for_function("!document.querySelector('#nw-romance')")
    page.goto('/menu/#new')
    assert frequency.input_value() == ('Occasional' if pace else 'Rare') and other.is_checked()
    capture(page, out, 'new-world', '#nw-romance')
    page.set_viewport_size({'width': 390, 'height': 844})
    frequency.select_option('Off')
    assert other.is_disabled() and page.locator('input[name="express"]').is_disabled()
    assert page.locator('input[name="activities"]').is_enabled()
    capture(page, out, 'mobile-off', '#nw-romance')
    # Controlled network error, not a successful save. Check recovery of
    # the select and the disabled switches separately.
    page.route('**/app/api/worlds', lambda route: route.abort(), times=1)
    page.locator('#nw-go').click()
    page.locator('#toasts .bad').wait_for()
    assert frequency.is_enabled() and other.is_disabled()
    mode = 'Occasional' if pace else 'Regular'
    frequency.select_option(mode)
    assert other.is_checked()
    page.set_viewport_size({'width': 1366, 'height': 925})
    expected = dict(frequency=mode, activities=True, express=True, different_only=True)
    with page.expect_response(lambda r: r.url.endswith('/app/api/worlds') and r.request.method == 'POST') as item:
        page.locator('#nw-go').click()
    res = item.value
    assert res.ok, res.status
    assert res.request.post_data_json['relationships'] == expected
    # Chromium can evict a response body on navigation. Verify the actual
    # destination and opened world instead of depending on that body.
    page.wait_for_url('**/menu/studio.html?*', wait_until='commit')
    [identifier] = parse_qs(urlsplit(page.url).query)['id']
    assert requests.get(APP + '/worlds').json()['current'] == identifier
    path = f'{APP}/worlds/{identifier}/relationships'
    assert requests.get(path).json()['settings'] == expected
    page.locator('[data-do=start]').click()
    with page.expect_response(lambda r: r.url.endswith('/start')) as item:
        page.locator('dialog [data-answer=yes]').click()
    assert item.value.ok, item.value.text()
    page.wait_for_url(url + '/', wait_until='commit')
    # The map is not under test. Go back to the exact desktop worlds screen.
    page.goto('/menu/#worlds')
    r = requests.post('/api/run', data={'days': 60}, headers=H, timeout=120000)
    assert r.ok, r.text()
    before = history(data, identifier)
    # The world advanced via a separate API client. Reopen the list as an
    # owner does after playing; a menu left open can still show the old day.
    page.reload(wait_until='domcontentloaded')
    details = page.locator('#wl .slot.open .caption .muted').inner_text()
    assert f'·{before[0]}событ' in ''.join(details.split()), details
    page.locator('button[data-a=relationships]').click()
    assert frequency.input_value() == mode
    assert other.is_checked()
    frequency.select_option('Off')
    page.locator('input[name=activities]').uncheck()
    with page.expect_response(lambda r: r.url.endswith('/relationships') and r.request.method == 'POST') as item:
        page.locator('.romance-editor button').click()
    assert item.value.ok, item.value.text()
    page.get_by_text('Сохранено', exact=True).wait_for()
    saved = dict(expected, frequency='Off', activities=False)
    assert requests.get(path).json()['settings'] == saved
    assert history(data, identifier) == before
    capture(page, out, 'saved-state', '.romance-editor')
    # A stale second page cannot overwrite settings, nor change a different world.
    assert requests.post(path, data=dict(expected=expected, next=expected), headers=H).status == 409
    assert requests.post(path, data=dict(expected=saved, next={**saved, 'extra': 1}), headers=H).status in (400, 422)
    assert requests.post(path, data=dict(expected=saved, next=expected)).status == 403
    assert requests.post(APP + '/worlds', data={'relationships': None}, headers=H).status == 400
    assert requests.get(path).json()['settings'] == saved
    assert history(data, identifier) == before
    clone = requests.post(APP + '/worlds/' + identifier + '/duplicate', headers=H,
                          data={'name': 'Развилка', 'reseed': True})
    assert clone.ok, clone.text()
    fork = clone.json()['id']
    assert requests.post(APP + '/worlds/' + fork + '/open', headers=H, data={}).ok
    assert requests.get(APP + '/worlds/' + fork + '/relationships').json()['settings'] == saved
    assert requests.get(path).status == 409
    assert requests.post(path, data=dict(expected=saved, next=expected), headers=H).status == 409
    assert requests.get(APP + '/worlds/' + fork + '/relationships').json()['settings'] == saved
    old = requests.post(APP + '/worlds', headers=H, data={'name':'Прежний мир', 'residents': 8,
                                                        'seed': seed + 1, 'open': True})
    assert old.ok and old.json()['opened']
    legacy = APP + '/worlds/' + old.json()['id'] + '/relationships'
    assert requests.get(legacy).json()['settings'] is None
    assert requests.post(legacy, headers=H, data=dict(expected=saved, next=expected)).status == 409
    assert requests.get(legacy).json()['settings'] is None
    assert not errors, errors
    context.close()
    print('New game, Studio, 60 days, pause, off, stale forms, fork, legacy:', before)
    return identifier, before, saved


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--exe', type=Path, default=ROOT / 'target/release/AIWorld')
    p.add_argument('--browser', default=shutil.which('chromium'))
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--seed', type=int, default=762091)
    p.add_argument('--pace', action='store_true')
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    exe = args.exe.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='desktop76-') as tmp, sync_playwright() as driver:
        data = Path(tmp)
        (data / 'settings.json').write_text('{"mode":"mock","check_updates":false}', encoding='utf8')
        browser = driver.chromium.launch(executable_path=args.browser, headless=True,
                                         args=['--disable-gpu', '--disable-background-networking'])
        print('Chromium', browser.version)
        with desktop(data, exe) as url:
            identifier, before, saved = exercise(browser, url, data, args.out, args.seed, args.pace)
        with desktop(data, exe) as url:
            client = browser.new_context(base_url=url).request
            assert client.post(APP + '/worlds/' + identifier + '/open', headers=H, data={}).ok
            assert client.get(APP + '/worlds/' + identifier + '/relationships').json()['settings'] == saved
            assert history(data, identifier) == before
            r = client.post('/api/run', data={'days': 14}, headers=H, timeout=120000)
            assert r.ok, r.text()
            audit_playback(data, identifier, before)
            print('Desktop restart and 14 more days OK')
        browser.close()


if __name__ == '__main__':
    main()
