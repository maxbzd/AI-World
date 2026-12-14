"""Exercise the city in the app shell and optionally the self-contained HTML."""
from pathlib import Path
import os
import sys
from playwright.sync_api import sync_playwright


def check(frame):
    frame.wait_for_function("window.__aiw?.ready || window.__aiw?.errors.length")
    state = frame.evaluate("window.__aiw")
    assert not state['errors'], state
    assert state['expected'] == state['loaded'] and state['triangles'] > 0, state
    assert state['loaded'] > 0 or state['overview'], state
    print(frame.locator('#location b').inner_text(), state['loaded'], state['draws'], flush=True)
    return state


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM"),
                                args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
    page = browser.new_page(viewport={'width': 1150, 'height': 750})
    page.emulate_media(reduced_motion='reduce')
    page.set_default_timeout(90000)
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.on('console', lambda msg: errors.append(msg.text[:300]) if msg.type == 'error' else None)
    base = os.getenv('AIWORLD_URL', 'http://127.0.0.1:8787')
    page.goto(base + '/#/world')
    frame = page.wait_for_selector('#wd-frame').content_frame()
    initial = check(frame)
    assert initial['lift'] == 22
    assert frame.locator('#season').input_value() == 'calendar'
    assert initial['season'] == 3
    page.eval_on_selector('#wd-frame', "f=>f.dataset.worldDate='2019-06-01'")
    frame.wait_for_function('window.__aiw.season===1')
    assert check(frame)['season'] == 1
    frame.click('#sights')
    frame.click('#maidan')
    assert check(frame)['lift'] == 26
    frame.click('#weather')
    frame.select_option('#hour', '23')
    frame.select_option('#season', index=3)
    night = check(frame)
    assert night['season'] == 3 and night['time'] == 23
    page.goto(base + '/kyiv.html')
    page.set_viewport_size({'width': 390, 'height': 740})
    check(page)
    assert page.evaluate("""document.querySelector('#finder').getBoundingClientRect().right <=
                          document.querySelector('#tools').getBoundingClientRect().left""")
    page.fill('#search', 'Хрещатик 10')
    page.locator('#results button').first.click()
    check(page)
    assert 'Хрещатик' in page.locator('#location b').inner_text()
    page.set_viewport_size({'width': 510, 'height': 360})
    for i in range(10):
        page.locator('#atlas').evaluate('b => b.click()')
        page.locator('#districts button').nth(i).evaluate('b => b.click()')
        assert check(page)['r'] == 445
    page.click('#traffic')
    assert page.locator('#traffic').get_attribute('aria-pressed') == 'true'
    page.click('#traffic')
    page.click('#camera')
    page.click('#street')
    assert check(page)['r'] == 62
    if len(sys.argv) > 1:
        html = Path(sys.argv[1]).resolve()
        url = 'http://localhost/kyiv-offline'
        page.route('**/*', lambda r: r.fulfill(path=html, content_type='text/html')
                   if r.request.url == url else r.abort())
        page.goto(url)
        first = check(page)
        if page.locator('body').get_attribute('data-start') == 'maidan':
            assert first['lift'] == 26
            for view in ['streetMaidan', 'avenue', 'gate', 'berehynia', 'aerial', 'home']:
                page.locator('#next').evaluate('b => b.click()')
                check(page)
                assert page.locator('#location b').inner_text() == page.locator('#' + view).inner_text()
        elif page.locator('body').get_attribute('data-start') == 'banks':
            assert first['overview']
        else:
            page.click('#next')
            assert check(page)['r'] == 596
    for view in ('whole', 'banks', 'maidan'):
        page.locator('#' + view).evaluate('b => b.click()')
        assert check(page)['overview'] == (view != 'maidan')
        if view == 'banks':
            page.click('#weather')
            page.click('[data-mode="fog"]')
            assert check(page)['weather'] == 'fog'
            page.press('#amount', 'Home')
            assert check(page)['intensity'] == 10
            page.press('#amount', 'End')
            assert check(page)['intensity'] == 100
            page.keyboard.press('Escape')
    page.click('#weather')
    for mode in ('clouds', 'grey', 'rain', 'snow', 'clear'):
        page.click(f'[data-mode="{mode}"]')
        assert check(page)['weather'] == mode
    assert page.is_hidden('#strength')
    assert not errors, errors
    browser.close()
    print('OK')
