"""Like-for-like on unchanged #59 and a candidate. Use an empty output directory."""
import argparse
import hashlib
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from probe import ROOT, GPU, browser_for, desktop, sync_playwright, write
from compare import bench, pose, ready
from render import rendered


def capture(browser, base, city, out, checkpoint):
    start = time.monotonic()
    print(city, 'starting', flush=True)
    page = browser.new_page(viewport={'width': 1150, 'height': 750},
                            device_scale_factor=1, reduced_motion='reduce')
    page.set_default_timeout(120000)
    errors = []
    page.on('pageerror', lambda e: errors.append(['pageerror', str(e)]))
    page.on('console', lambda m: errors.append(['console', m.text]) if m.type == 'error' else None)
    page.goto(base + '/#/world?city=' + city)
    frame = page.wait_for_selector('#wd-frame').content_frame()
    assert ready(frame)['city'] == city
    frame.wait_for_function('window.frameElement.cityWorld.snapshot?.residents.length > 0')
    cdp = page.context.new_cdp_session(page)
    original = pose(frame)
    state = ready(frame)
    details = {k: state[k] for k in ('loaded', 'expected', 'draws', 'geometries', 'textures')}
    block = frame.locator('#city').bounding_box()
    image = out / f'{city}.png'
    # Real compositor output; no edits or CSS changes. Capture before camera input.
    print(city, 'waiting for first image', round(time.monotonic() - start, 2), flush=True)
    page.screenshot(path=image, clip=block)
    with Image.open(image) as src:
        rgb = src.convert('RGB')
        details['size'] = list(rgb.size)
        details['rgb_sha256'] = hashlib.sha256(rgb.tobytes()).hexdigest()
        rgb.save(out / f'{city}.jpg', quality=84)
    assert original == pose(frame)
    print(city, 'first image', round(time.monotonic() - start, 2), original, details, flush=True)
    case = dict(gpu=frame.evaluate(GPU), pose=original, details=details, errors=errors,
                first_screenshot_s=round(time.monotonic() - start, 2))
    checkpoint(case)
    case['raf'] = bench(frame, cdp)
    checkpoint(case)
    print(city, 'wheel cadence', case['raf'], flush=True)
    case['confirmed'] = rendered(frame)
    checkpoint(case)
    cdp.send('HeapProfiler.collectGarbage')
    case['heap'] = cdp.send('Runtime.getHeapUsage')
    page.context.close()
    return case


def compare(case, reference, city, here, previous):
    assert case['gpu'] == reference['gpu'] and case['pose'] == reference['pose']
    a, b = case['details'], reference['details']
    for key in ('size', 'loaded', 'expected', 'draws', 'geometries', 'textures'):
        assert a[key] == b[key], (key, a, b)
    with Image.open(here / f'{city}.png') as now, Image.open(previous / f'{city}.png') as then:
        diff = ImageChops.difference(now.convert('RGB'), then.convert('RGB'))
        change = dict(rgb_mean=ImageStat.Stat(diff).mean, rgb_range=diff.getextrema())
    assert max(change['rgb_mean']) <= 1, change
    return change


def run(args):
    import json
    previous = args.before and json.loads((args.before / 'metrics.json').read_text())
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    with desktop(args.exe, root=args.root.resolve()) as (base, call), \
            sync_playwright() as p, browser_for(p) as browser:
        result = dict(browser=browser.version, digest=call('/api/world')['digest'], cities={}, complete=False)
        if previous:
            assert previous['complete'] and all(previous[k] == result[k] for k in ('browser', 'digest'))
        for city in ([args.city] if args.city else ('kyiv', 'london', 'warsaw')):
            def checkpoint(case):
                result['cities'][city] = case
                write(out / 'metrics.json', result)

            case = capture(browser, base, city, out, checkpoint)
            checkpoint(case)
            assert not case['errors'], case['errors']
            if previous:
                case['change'] = compare(case, previous['cities'][city], city, out, args.before)
            print(city, case['raf'], case['confirmed'], case.get('change'), flush=True)
            write(out / 'metrics.json', result)
        assert call('/api/world')['digest'] == result['digest']
        result['complete'] = True
        write(out / 'metrics.json', result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('exe', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--before', type=Path)
    parser.add_argument('--city', choices=['kyiv', 'london', 'warsaw'],
                        help='One independent process per city, e.g. to limit the length of a shared test slot.')
    run(parser.parse_args())
