"""Two real cities, matching viewport, weather preference and input. No personal world."""
import json
import os
from pathlib import Path
from statistics import median, quantiles
import sys

from playwright.sync_api import sync_playwright
from desktop import ROOT, desktop

HERE = Path(__file__).resolve().parent
CASES = [('kyiv', 17, '2019-02-07'), ('warsaw', 34, '2019-01-08')]


def ready(frame):
    frame.wait_for_function("window.__aiw?.ready || window.__aiw?.errors.length", timeout=120000)
    state = frame.evaluate("window.__aiw")
    assert not state['errors'] and state['triangles'] > 0, state
    assert state['expected'] == state['loaded'] and (state['loaded'] > 0 or state['overview'])
    return state


def pose(frame):
    return {k: v for k, v in ready(frame).items() if k in
            ('city', 'x', 'z', 'r', 'az', 'tilt', 'time', 'season', 'weather', 'triangles')}


def shoot(page, path):
    page.screenshot(path=path, type='jpeg', quality=80)


def bench(frame, cdp):
    # Wall-time rAF deltas under the same small camera inputs; not GPU timer queries.
    values = frame.evaluate("""async () => {
      const canvas = document.querySelector('#city'), times = [];
      let before = performance.now();
      for(let i = 0; i < 28; i++) {
        canvas.dispatchEvent(new WheelEvent('wheel',{deltaY:i%2? -1:1,cancelable:true}));
        await new Promise(requestAnimationFrame);
        const now = performance.now();
        if (i>=4) times.push(now-before);
        before = now;
      }
      return times;
    }""")
    ready(frame)
    cdp.send('HeapProfiler.collectGarbage')
    heap = cdp.send('Runtime.getHeapUsage')
    return dict(samples_ms=[round(v, 2) for v in values], p50_ms=round(median(values), 2),
                p95_ms=round(quantiles(values, n=20, method='inclusive')[-1], 2),
                used_js_mib=round(heap['usedSize']/1048576, 2))


def browser_for(p):
    return p.chromium.launch(executable_path=os.getenv('CHROMIUM'),
                             args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader',
                                   '--disable-dev-shm-usage'])


def session(browser, base, city, motion='reduce'):
    page = browser.new_page(viewport={'width': 1150, 'height': 750}, reduced_motion=motion)
    page.set_default_timeout(120000)
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.goto(base + '/#/world?city=' + city)
    frame = page.wait_for_selector('#wd-frame').content_frame()
    assert ready(frame)['city'] == city
    frame.wait_for_function('window.frameElement.cityWorld.snapshot?.residents.length > 0')
    return page, frame, errors


def run(exe, output, phase, root=ROOT):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with desktop(exe,root=Path(root).resolve()) as (base, call), sync_playwright() as p, browser_for(p) as browser:
        world = call('/api/world')
        events = call('/api/events?after=0&limit=5000')['events']
        result = dict(phase=phase, engine=browser.version, digest=world['digest'], events=len(events), cases={})
        for city, hero, date in CASES:
            page, frame, errors = session(browser, base, city)
            cdp = page.context.new_cdp_session(page)
            seqs = [e['seq'] for e in events if e['subject'] == hero and e['kind']=='action_resolved'
                    and e['date'].startswith(date)]
            assert len(seqs) >= 3
            case = result['cases'][city] = dict(hero=hero, day=date, events=seqs, pose=pose(frame))
            case['renderer'] = frame.evaluate("""() => {
                const g = document.querySelector('#city').getContext('webgl2');
                return g.getParameter(g.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL);
            }""")
            frame.click('#camera')
            case['menu'] = frame.locator('#views button').all_text_contents()
            if phase == 'before':
                assert not frame.locator('#follow-day').count()
                frame.click('#camera')
            else:
                frame.click('#follow-day')
                frame.fill('#follow-search', str(hero))
                frame.click('[data-resident="%s"]' % hero)
                frame.select_option('#follow-date', date)
                frame.wait_for_selector('[data-seq="%s"]' % seqs[-1])
                for seq in seqs:
                    assert frame.locator('[data-seq="%s"]' % seq).count() == 1
                assert pose(frame) == case['pose']
            shoot(page, output / f'{city}-{phase}.jpg')
            case['bench'] = bench(frame, cdp)
            if phase == 'after':
                frame.click('#follow-exit')
                case['closed'] = bench(frame, cdp)
            assert not errors, errors
            print(city, case, flush=True)
            page.context.close()
        assert call('/api/world')['digest'] == world['digest']
        (output / f'{phase}.json').write_text(json.dumps(result, indent=2, ensure_ascii=False)+'\n')


if __name__ == '__main__':
    assert sys.argv[3] in ('before', 'after')
    run(*sys.argv[1:])
