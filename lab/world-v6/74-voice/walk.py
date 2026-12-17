"""Exercise the owner's disposable page and the real Studio. All input is synthetic."""
import argparse
import base64
import os
from pathlib import Path
import runpy
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

import owner
from bench import render

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
smoke = runpy.run_path(str(ROOT / 'scripts/voice-local-smoke.py'))


def microphone(page, data):
    page.evaluate('''encoded=>{mic.pcm=Float32Array.from(new Int16Array(Uint8Array.from(atob(encoded),
        c=>c.charCodeAt(0)).buffer),v=>v/32768).map(x=>x*.95)}''', base64.b64encode(data).decode())


def capture(page, host, field, pack, pcm, language):
    host.get_by_label('Язык диктовки').select_option(language)
    host.get_by_label('Файл модели Whisper').set_input_files(str(pack.resolve()))
    microphone(page, pcm)
    host.locator('[data-voice=start]').click()
    expect(host.get_by_role('status')).to_contain_text('Идёт запись', timeout=100000)
    page.wait_for_function('t=>mic.ctx.currentTime - mic.start >= t', arg=len(pcm)/32000 + .55)
    host.locator('[data-voice=stop]').click()
    expect(host.locator('[data-voice=send]')).to_be_visible()
    assert page.evaluate('mic.open()') == 0
    assert field.input_value() == ''
    host.locator('[data-voice=send]').click()
    expect(host.get_by_role('status')).to_contain_text('Проверьте имена', timeout=100000)
    assert field.input_value()
    expect(host.locator('[data-voice-review]')).to_be_visible()


def context(pw, origin, width):
    browser = pw.chromium.launch(executable_path=os.environ['CHROMIUM'],
        args=['--disable-dev-shm-usage', '--autoplay-policy=no-user-gesture-required',
              '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    ctx = browser.new_context(service_workers='block', viewport={'width': width, 'height': 900})
    errors = []
    def allow(route):
        url = route.request.url
        if url.startswith(origin + '/') and '/dictation' not in url:
            route.continue_()
        else:
            errors.append('unexpected request')
            route.abort()
    ctx.route('**/*', allow)
    ctx.on('page', lambda p: p.on('pageerror', lambda _: errors.append('page error')))
    return browser, ctx, errors


def owner_walk(pw, pack, pcm, plain):
    with owner.server() as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        origin = f'http://127.0.0.1:{http.server_port}'
        browser, ctx, errors = context(pw, origin, 390)
        paths = []
        ctx.on('request', lambda r: paths.append((r.method,r.url.removeprefix(origin))))
        page = ctx.new_page()
        page.add_init_script(smoke['MIC'])
        page.goto(origin)
        host, field = page.locator('.studio-voice'), page.locator('textarea')
        # Correct length is not proof of integrity; reject before requesting a mic.
        with tempfile.TemporaryDirectory() as temp:
            damaged = Path(temp) / 'untrusted.awv'
            with damaged.open('wb') as f:
                f.truncate(pack.stat().st_size)
            host.get_by_label('Файл модели Whisper').set_input_files(str(damaged))
            host.locator('[data-voice=start]').click()
            expect(host.get_by_role('status')).to_contain_text('повреждён', timeout=30000)
            assert page.evaluate('mic.asks') == 0
        capture(page, host, field, pack, pcm, 'ru' if plain else 'ru-pause')
        page.locator('#clear').click()
        expect(field).to_have_value('')
        expect(host.locator('[data-voice-review]')).to_be_hidden()
        page.reload()
        expect(field).to_have_value('')
        assert page.evaluate('localStorage.length+sessionStorage.length') == 0
        assert all(method == 'GET' and path in owner.FILES for method,path in paths)
        assert ('GET', '/api/world') in paths
        assert not errors, errors
        browser.close()
        http.shutdown()
        print('owner: isolated synthetic audio, real worker, GET allowlist and reset OK')


def negative_walk(pw, exe, width):
    with tempfile.TemporaryDirectory() as folder, smoke['desktop'](str(exe.resolve()), folder) as app:
        app.setup()
        app.world(74107)
        browser, ctx, errors = context(pw, app.base, width)
        page = ctx.new_page()
        dialog, host, field, b = smoke['create'](page,app,fake=True)
        # Empty placeholder, never passed to real ASR. Preserve #51's independent corrupt-pack test.
        pack = Path(folder) / 'not-a-model.awv'
        with pack.open('wb') as f:
            f.truncate(66097962)
        host.get_by_label('Файл модели Whisper').set_input_files(str(pack))
        host.get_by_label('Язык диктовки').select_option('ru-pause')
        prefix = '💬 До записи. '
        field.fill(prefix)
        phrase = 'Марина, не меняй возраст. Тридцать шесть, нет, сорок шесть лет. <img src=broken>'
        page.evaluate('s=>{mic.reply=s}', phrase)
        b('start').click()
        expect(host.get_by_role('status')).to_contain_text('Идёт запись')
        page.wait_for_function('mic.ctx.currentTime - mic.start >= 1')
        b('stop').click()
        expect(b('send')).to_be_visible()
        b('send').evaluate('b=>{b.click(); b.click()}')
        expect(field).to_have_value(prefix+phrase)
        panel = host.locator('[data-voice-review]')
        assert not panel.locator('img').count()
        assert page.evaluate('mic.jobs===1 && mic.pending===0 && mic.open()===0')
        assert panel.evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        assert not app.model.sent
        panel.locator('[data-check=neg]').first.click()
        assert field.evaluate('e=>e.value.slice(e.selectionStart,e.selectionEnd)') == 'не'
        page.keyboard.insert_text('никогда не')
        panel.get_by_role('button',name='Цифрами: 46',exact=True).click()
        assert 'никогда не' in field.input_value() and 'нет, 46 лет' in field.input_value()
        panel.get_by_role('button',name='Вернуть слова: сорок шесть',exact=True).click()
        assert 'никогда не' in field.input_value() and 'нет, сорок шесть лет' in field.input_value()
        # A programmatic change without an input event must invalidate the old target.
        old = panel.get_by_role('button', name='Цифрами: 36', exact=True)
        expect(old).to_be_visible()
        old.evaluate("""b=>{document.querySelector('dialog[open] textarea').value='Не изменять'; b.click()}""")
        expect(field).to_have_value('Не изменять')
        expect(old).to_have_count(0)
        field.fill('Анна не меняет работу. ' * 14)
        panel.get_by_role('button', name='Дальше').click()
        expect(panel.get_by_role('button',name='Назад')).to_be_enabled()
        field.fill('Тридцать шесть лет.')
        b('start').click()
        expect(host.get_by_role('status')).to_contain_text('Идёт запись')
        expect(panel).to_be_hidden()
        b('cancel').click()
        expect(panel).to_be_visible()
        expect(field).to_have_value('Тридцать шесть лет.')
        field.fill('')
        expect(panel).to_be_hidden()
        assert not errors and not app.model.sent
        browser.close()
        print(f'Studio {width}: Worker double, UTF-16, malicious markup inert, stale range, pagination, cancel OK')


def studio_walk(pw, exe, pack, pcm, shots, plain):
    with tempfile.TemporaryDirectory() as folder, smoke['desktop'](str(exe.resolve()), folder) as app:
        app.setup()
        app.world(74102)
        browser, ctx, errors = context(pw, app.base, 1366)
        page = ctx.new_page()
        dialog, host, field, b = smoke['create'](page, app)
        capture(page, host, field, pack, pcm, 'uk' if plain else 'uk-pause')
        assert not app.model.sent
        if shots:
            shots.mkdir(parents=True, exist_ok=True)
            dialog.screenshot(path=shots/'heard.png')
        # Real manual correction, deliberately not a claim about ASR accuracy.
        field.fill('Ярина не бере кредит. Їй двадцять шість років.')
        panel = host.locator('[data-voice-review]')
        panel.get_by_role('button', name='Цифрами: 26', exact=True).click()
        expect(field).to_have_value('Ярина не бере кредит. Їй 26 років.')
        panel.locator('[data-check=neg]').first.click()
        assert field.evaluate('e => e.value.slice(e.selectionStart, e.selectionEnd)') == 'не'
        if shots:
            dialog.screenshot(path=shots/'checked.png')
        assert not app.model.sent
        dialog.locator('[data-tool=exit]').click()
        page.locator('[data-do=create]').click()
        expect(field).to_have_value('Ярина не бере кредит. Їй 26 років.')
        assert not app.model.sent and not errors, errors
        browser.close()
        print('Studio: real Opus and ASR, selection, manual conversion, reopened draft, 0 submissions')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('pack', type=Path, nargs='?')
    parser.add_argument('piper', type=Path, nargs='?')
    parser.add_argument('--shots', type=Path)
    parser.add_argument('--plain', action='store_true', help='explicit RU/UK with no pause splitting')
    args = parser.parse_args()
    if not args.pack and not args.piper:
        with sync_playwright() as pw:
            for width in (390, 1366):
                negative_walk(pw, args.exe, width)
        raise SystemExit()
    if not args.pack or not args.piper:
        parser.error('real run needs a pack and Piper directory')
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(max_workers=1) as pool:
        audio = pool.submit(render, args.piper, 'check').result()
    with sync_playwright() as pw:
        owner_walk(pw, args.pack, audio[101], args.plain)
        studio_walk(pw, args.exe, args.pack, audio[102], args.shots, args.plain)
