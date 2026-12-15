"""Desktop smoke: local synthetic session, no SandBase account or model calls.

python scripts/smoke_sandbase.py target/debug/AIWorld
Set AIWORLD_CHROMIUM to a local Chromium executable or install Playwright Chromium.
Provider transport and pricing are tested independently in app/src/sandbase/tests.rs.
"""
from pathlib import Path
import os
import socket
from subprocess import Popen
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

SECRET = 'synthetic-session-writer-key'
IDEA = 'Кондитер потеряла рецепт, а торт нужен к субботе.'
SAMPLE = 'В пятницу выяснилось, что в блокноте осталась одна обложка. <b>Выдумка</b>'


def check(page, base, data):
    errors, requests = [], []
    page.on('pageerror', lambda err: errors.append(str(err)))
    page.set_default_timeout(7000)

    def local(route):
        req = route.request
        if not req.url.startswith(base + '/'):
            errors.append('unexpected browser connection')
            return route.abort()
        if req.url.endswith('/sandbase'):
            requests.append(req.post_data_json if req.post_data else None)
            if '/settings/' in req.url:
                return route.fulfill(json={'ok': True})
            return route.fulfill(json={'text': SAMPLE})
        route.continue_()

    page.route('**/*', local)
    api = base + '/app/api/'
    for _ in range(100):
        try:
            if page.request.get(api + 'ping').ok:
                break
        except Exception:
            time.sleep(.1)
    else:
        raise RuntimeError('Desktop app unavailable')
    headers = {'X-AIWorld': '1'}
    assert page.request.post(api + 'settings/sandbase', headers=headers).status == 400
    assert not page.request.get(api + 'settings').json()['sandbase_ready']
    page.goto(base + '/menu/#settings')
    el = page.locator
    el('[data-section="#sandbase"]').click()
    el('#sandbase summary').click()
    expect(el('#sb-state')).to_have_text('Выключено')
    expect(el('#sb-check')).to_be_disabled()
    el('#sb-key').fill(SECRET)
    el('#sv').click()
    expect(el('#sb-state')).to_have_text('Ключ на сеанс')
    expect(el('#sb-key')).to_have_value('')
    settings = page.request.get(api + 'settings')
    assert SECRET not in settings.text()
    assert settings.json()['n_minds'] == 0 and settings.json()['mode'] == 'mock'
    assert not requests
    el('#sb-check').click()
    expect(el('#sb-result')).to_contain_text('$0')
    assert requests == [None]
    el('#top [data-go=new]').click()
    el('#nw-n').fill('10')
    el('#nw-go').click()
    el('[data-do=writer]').wait_for(state='attached')
    assert requests == [None]
    world = parse_qs(urlparse(page.url).query)['id'][0]
    endpoint = api + 'studio/' + world + '/sandbase'
    # Exercise the real local API on invalid inputs only.
    payload = dict(brief=IDEA, field='portrait.biography', consent=True)
    for body in [dict(payload, consent=False), dict(payload, person={}),
                 dict(payload, image_model='other'), dict(payload, field='portrait.secrets')]:
        assert page.request.post(endpoint, headers=headers, data=body).status == 400
    assert page.request.post(endpoint, data=payload).status == 403
    bio = el('[data-k="portrait.biography"]')
    bio.fill('Не отправлять содержимое карточки.')
    original = bio.input_value()
    el('[data-k=age]').fill('29')
    el('[data-k=real]').check()
    el('.st-more summary').click()
    el('[data-do=writer]').click()
    expect(el('dialog textarea')).to_have_count(0)
    el('[data-tool=exit]').click()
    el('[data-k=real]').uncheck()
    el('.st-more summary').click()
    el('[data-do=writer]').click()
    expect(el('dialog textarea')).to_have_value('')
    expect(el('dialog option')).to_have_count(5)
    el('dialog textarea').fill(IDEA)
    expect(el('[data-tool=write]')).to_be_disabled()
    for action in ['discard', 'insert']:
        el('dialog input[type=checkbox]').check()
        el('[data-tool=write]').click()
        expect(el('[data-preview] p')).to_have_text(SAMPLE)
        assert not el('[data-preview] b').count()
        assert requests[-1] == payload
        assert bio.input_value() == original
        el('[data-tool=' + action + ']').click()
    expect(bio).to_have_value(SAMPLE)
    el('[data-do=undo]').click()
    expect(bio).to_have_value(original)
    assert requests == [None, payload, payload]
    page.goto(base + '/menu/#settings')
    el('[data-section="#sandbase"]').click()
    el('#sandbase summary').click()
    el('#sb-clear').click()
    el('#sv').click()
    expect(el('#sb-state')).to_have_text('Выключено')
    assert page.request.post(endpoint, headers=headers, data=payload).status == 400
    assert not any(SECRET.encode() in p.read_bytes() for p in data.rglob('*') if p.is_file())
    assert not errors, errors
    print('Settings, consent, isolated brief, local preview, reject/apply/undo and key removal OK (mock)')


if __name__ == '__main__':
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        data = Path(folder)
        (data / 'settings.json').write_text('{"mode":"mock","check_updates":false}')
        browser = pw.chromium.launch(executable_path=os.getenv('AIWORLD_CHROMIUM'))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        # Even a broken validation path must not deliver a fixture to a live provider.
        env = dict(os.environ, HTTPS_PROXY='http://127.0.0.1:1', https_proxy='http://127.0.0.1:1',
                   NO_PROXY='localhost,127.0.0.1', no_proxy='localhost,127.0.0.1')
        proc = Popen([sys.argv[1], '--no-browser', '--data', folder, '--port', str(port)], env=env)
        try:
            check(browser.new_page(), f'http://127.0.0.1:{port}', data)
        finally:
            proc.terminate()
            proc.wait()
            browser.close()
