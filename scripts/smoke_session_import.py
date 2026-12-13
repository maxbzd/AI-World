"""Use a synthetic origin and synthetic keys. All requests stay on loopback."""
from pathlib import Path
from subprocess import Popen
import sys
from tempfile import TemporaryDirectory
import time

from playwright.sync_api import sync_playwright

origin = 'https://example--18983--preview.chatgpt.site'
local = 'http://127.0.0.1:18983'
desktop = 'http://127.0.0.1:18984/app/api/state'


def check(browser, data):
    ctx = browser.new_context(permissions=['clipboard-read', 'clipboard-write'])
    page = ctx.new_page()
    for _ in range(100):
        try:
            if ctx.request.get(local + '/session').ok:
                break
        except Exception:
            time.sleep(.1)
    else:
        raise RuntimeError('Session unavailable')

    assert ctx.request.get(local + '/app/api/settings').status == 404
    for headers in [{}, {'Origin': origin}, {'Origin':'https://other.invalid', 'X-AIWorld':'1'}]:
        assert ctx.request.post(local + '/session', headers=headers, data={'Groq':['no']}).status == 403
    valid = {'Origin':origin, 'X-AIWorld':'1'}
    for bad in [{'Groq':['no'], 'custom':[]}, {'Groq':['one'], 'Google':['wrong format']}]:
        assert ctx.request.post(local + '/session', headers=valid, data=bad).status == 400
    assert ctx.request.get(desktop).json()['keys'] == 0

    def loopback(route):
        assert route.request.url.startswith(origin + '/')
        response = route.fetch(url=route.request.url.replace(origin, local), max_redirects=0)
        route.fulfill(response=response)

    page.route('**/*', loopback)
    page.goto(origin)
    page.locator('#Groq').wait_for(timeout=4000)
    for width in (375, 1280):
        page.set_viewport_size({'width':width, 'height':800})
        assert page.evaluate('document.body.scrollWidth <= innerWidth')
    keys = [f'gsk_synthetic_{n}' for n in range(50)]

    def paste(text):
        page.evaluate('text => navigator.clipboard.writeText(text)', text)
        page.locator('#Groq').press('Control+v')

    paste('\r\n'.join(keys + [keys[-1]]))
    assert page.locator('output').first.inner_text() == '50 / 50'
    paste('gsk_extra')
    assert 'Максимум' in page.locator('#message').inner_text()
    page.locator('input[type=file]').nth(1).set_input_files(
        dict(name='google.txt', mimeType='text/plain', buffer=b'AIza_synthetic\n'))
    page.get_by_text('1 / 50', exact=True).wait_for(timeout=3000)
    assert not any(key in page.content() for key in keys)
    with page.expect_response('**/session') as result:
        page.locator('#save').click()
    assert result.value.status == 200, result.value.status
    assert result.value.json() == {'count':51}
    page.locator('#done').wait_for(timeout=3000)
    page.reload()
    page.locator('#done').wait_for(timeout=3000)
    assert ctx.request.get(desktop).json()['keys'] == 51
    assert ctx.request.post(local + '/session', headers=valid, data={'Groq':['second']}).status == 409
    assert not any(b'gsk_synthetic' in p.read_bytes() for p in Path(data).rglob('*') if p.is_file())
    print('Paste, TXT, 50 slots, origin checks, single save and session isolation OK')


if __name__ == '__main__':
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path='/usr/bin/chromium')
        proc = Popen([sys.argv[1], '--port', '18984', '--no-browser', '--data', folder,
                      '--session-settings', '--session-import', origin])
        try:
            check(browser, folder)
        finally:
            proc.terminate()
            proc.wait()
            browser.close()
