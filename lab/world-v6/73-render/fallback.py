"""Negative control: actual browser with WebGL disabled, no fake API or GL calls."""
import argparse
import os
from pathlib import Path
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from probe import ROOT, desktop, sync_playwright, write
from scenarios import choose


def check(base, out, embedded, legacy=False):
    results = dict(errors=[], cities={})
    flags = (['--disable-webgl2', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']
             if legacy else ['--disable-webgl', '--disable-gpu'])
    results['flags'] = flags
    with sync_playwright() as p, p.chromium.launch(
            executable_path=os.getenv('CHROMIUM'), args=flags + ['--disable-dev-shm-usage']) as browser:
        results['browser'] = browser.version
        for city in ('kyiv', 'london', 'warsaw'):
            page = browser.new_page(viewport={'width': 1024, 'height': 700})
            page.set_default_timeout(60000)
            page.on('pageerror', lambda e: results['errors'].append(str(e)))
            page.on('console', lambda m: results['errors'].append(m.text) if m.type == 'error' else None)
            page.goto(base + ('/#/world?city=' if embedded else '/kyiv.html?city=') + city)
            frame = page.wait_for_selector('#wd-frame').content_frame() if embedded else page
            frame.wait_for_function('window.__aiw?.ready || window.__aiw?.errors.length')
            state = frame.evaluate('window.__aiw')
            assert state['city'] == city and not state['errors'], state
            assert state['renderer'] == '2d' and not state['triangles'], state
            assert frame.evaluate("!document.createElement('canvas').getContext('webgl2')")
            assert frame.evaluate("!!document.createElement('canvas').getContext('webgl')") == legacy
            assert frame.locator('#inside').is_hidden()
            assert frame.locator('#camera').is_visible() == embedded
            assert 'WebGL 2' in frame.locator('#status').inner_text()
            assert frame.evaluate("""() => {
              const c = document.querySelector('#city'), ctx = c.getContext('2d');
              const pixels = ctx.getImageData(c.width/2 - 64,c.height/2 - 64,128,128).data;
              return new Set(pixels).size > 20;
            }""")
            assert not frame.locator('body.no-gl, .place-failure').count()
            # Keyboard activation must also dismiss the capability notice.
            assert frame.evaluate("getComputedStyle(document.querySelector('#status'),'::before').display === 'none'")
            frame.press('#in', 'Enter')
            assert frame.locator('#status').is_hidden()
            assert frame.evaluate('window.__aiw.r') < state['r']
            box = frame.locator('#city').bounding_box()
            cx, cy = box['x'] + box['width']/2, box['y'] + box['height']/2
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx + 30, cy + 24)
            page.mouse.up()
            assert frame.evaluate('window.__aiw.x < 0 && window.__aiw.z < 0')
            frame.click('#sights')
            assert frame.evaluate('window.__aiw.x === 0 && window.__aiw.z === 0')
            assert frame.evaluate('window.__aiw.r') == state['r']
            results['cities'][city] = state
            if embedded and city == 'kyiv':
                frame.wait_for_function('window.frameElement.cityWorld.snapshot?.residents.length > 0')
                frame.click('#camera')
                choose(frame, 17, '2019-02-07')
                frame.click('[data-home]')
                frame.wait_for_function("window.__aiw.r === 1120 && !document.body.matches('.follow-veil')")
                home = frame.evaluate('[window.__aiw.x,window.__aiw.z]')
                frame.click('[data-seq="1422"]')
                frame.wait_for_function('([x,z]) => window.__aiw.x !== x || window.__aiw.z !== z', arg=home)
                results['journal'] = [home, frame.evaluate('[window.__aiw.x,window.__aiw.z]')]
                page.screenshot(path=out / 'flat-journal.jpg', quality=84)
                assert 'Часы вверху' not in frame.locator('#follow-story').inner_text()
                frame.click('#camera')
                # The opener must toggle the panel, not fetch the journal again.
                page.wait_for_timeout(200)
                assert not frame.locator('#follow').count()
                frame.click('#camera')
                frame.click('#follow-exit')
                assert not frame.locator('#follow').count()
            if not embedded:
                page.screenshot(path=out / f'flat-{city}.jpg', quality=80)
            page.context.close()
        if not embedded:
            # Simulate the 1×1 overview of the small offline block export, not a broken GL driver.
            page = browser.new_page()
            page.add_init_script("""window.kyivOverview =
              "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/%3E" """)
            rejection = []
            page.on('console', lambda m: rejection.append(m.text) if m.type == 'error' else None)
            page.on('pageerror', lambda e: results['errors'].append(str(e)))
            page.goto(base + '/kyiv.html')
            page.wait_for_function('window.__aiw?.errors.length || window.__aiw?.ready')
            state = page.evaluate('window.__aiw')
            assert not state['ready'] and len(state['errors']) == 1
            assert 'нет обзорной схемы' in page.locator('#status').inner_text()
            assert len(rejection) == 1 and 'нет обзорной схемы' in rejection[0], rejection
            results['expected_missing_map_error'] = state['errors']
            page.context.close()
        print(results, flush=True)
        assert not results['errors'], results
        return results


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('out', type=Path)
    cli.add_argument('--exe', type=Path)
    cli.add_argument('--webgl1', action='store_true')
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.exe:
        with desktop(args.exe) as (base, call):
            digest = call('/api/world')['digest']
            write(args.out / 'fallback.json', check(base, args.out, True, args.webgl1))
            assert call('/api/world')['digest'] == digest
    else:
        handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT / 'viewer'))
        with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                url = f'http://127.0.0.1:{server.server_port}'
                write(args.out / 'standalone.json', check(url, args.out, False, args.webgl1))
            finally:
                server.shutdown()
