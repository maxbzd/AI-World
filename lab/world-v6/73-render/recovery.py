"""Camera, actual resident journal and WEBGL_lose_context on a disposable world."""
import argparse
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageChops, ImageStat

from probe import GPU, browser_for, desktop, ready, sync_playwright, write
from compare import pose
from scenarios import open_day, settled


def pixels(page, frame, out, name):
    path = out / f'{name}.png'
    page.screenshot(path=path, clip=frame.locator('#city').bounding_box())
    with Image.open(path) as img:
        rgb = img.convert('RGB')
        rgb.save(out / f'{name}.jpg', quality=83)
    return rgb


def inspect_gl(frame, result, where):
    state = frame.evaluate("""() => {
      const gl = document.querySelector('#city').getContext('webgl2');
      return {extension: !!gl.getExtension('WEBGL_lose_context'),
              lost: gl.isContextLost(), error: gl.getError()};
    }""")
    result['gl'][where] = state
    print(where, state, flush=True)
    assert state == dict(extension=True, lost=False, error=0), (where, state)


def recover(page, frame, out, name, report, *, play=False):
    original = pose(frame)
    if play:
        assert frame.locator('#follow-play').is_enabled()
    first = pixels(page, frame, out, name + '-before')
    inspect_gl(frame, report, name + '-before')
    frame.evaluate("""play => {
      const canvas = document.querySelector('#city');
      const gl = canvas.getContext('webgl2');
      window.loss = gl.getExtension('WEBGL_lose_context');
      if (!loss || gl.isContextLost()) throw Error('not a live fixture');
      if (play) {
        const button = document.querySelector('#follow-play');
        button.click();
        if (button.getAttribute('aria-pressed') !== 'true') throw Error('not playing');
      }
      loss.loseContext();
    }""", play)
    frame.wait_for_function("window.__aiw.contextLost === true && !window.__aiw.ready", timeout=10000)
    frame.wait_for_selector('#context-status button', state='visible')
    assert frame.evaluate("document.querySelector('#city').getContext('webgl2').isContextLost()")
    if play:
        assert frame.locator('#follow-play').get_attribute('aria-pressed') == 'false'
        assert not frame.locator('#follow[data-moving], body.follow-veil').count()
    page.wait_for_timeout(160)
    frame.evaluate("loss.restoreContext()")
    frame.wait_for_function("window.__aiw.contextLost === false && window.__aiw.ready", timeout=120000)
    assert not frame.locator('#context-status').count()
    inspect_gl(frame, report, name + '-after')
    assert original == pose(frame), (original, pose(frame))
    second = pixels(page, frame, out, name + '-after')
    # The UI can contain time-sensitive text. Compare the central quarter as well as the full frame.
    diff = ImageChops.difference(first, second)
    w, h = first.size
    box = (w // 4, h // 4, w * 3 // 4, h * 3 // 4)
    result = dict(pose=original, full_mae=ImageStat.Stat(diff).mean,
                  center_mae=ImageStat.Stat(diff.crop(box)).mean,
                  contrast=ImageStat.Stat(second.crop(box)).stddev)
    print(name, result, flush=True)
    assert min(result['contrast']) > 3, result
    assert max(result['center_mae']) < 3, result
    return result


def visit_building(page, frame, out, result):
    # This is not the gallery shortcut. Click the rendered facade/roof with
    # a real pointer. Clouds/ground/non-residential sheds can miss the ray.
    frame.click('#sights')
    frame.click('#khoryva' if result['city'] == 'kyiv' else '#avenue')
    street = pose(frame)
    assert street['r'] < 515
    box = frame.locator('#city').bounding_box()
    attempts = 0
    for v in (.45, .57, .36, .66, .26):
        for u in (.3, .7, .45, .55, .21, .79):
            attempts += 1
            page.mouse.click(box['x'] + box['width']*u, box['y'] + box['height']*v)
            if not frame.locator('body.indoors').count():
                continue
            frame.wait_for_function("window.__aiw.room?.triangles > 0")
            room = ready(frame)['room']
            assert room.get('building') and room['units'] > 0, room
            result['building'] = dict(street=street, hit=[u, v], attempts=attempts, room=room)
            inspect_gl(frame, result, 'building')
            pixels(page, frame, out, 'building')
            frame.click('#toStreet')
            frame.wait_for_function("!window.__aiw.room && window.__aiw.ready")
            assert street == pose(frame)
            inspect_gl(frame, result, 'building-return')
            return
    raise AssertionError(('no building reached', street, attempts))


def exercise(args):
    seed, count, days, width = ((73021, 48, 26, 1024) if args.fresh else (59001, 40, 40, 1150))
    args.out.mkdir(parents=True, exist_ok=True)
    result = dict(seed=seed, count=count, days=days, width=width, errors=[], warnings=[], http_errors=[], gl={}, writes=[])
    with desktop(args.exe, seed=seed, count=count, days=days) as (url, call), \
            sync_playwright() as p, browser_for(p) as browser:
        world = call('/api/world')
        if args.fresh:
            people = {r['id']: r for r in world['residents'] if r['city'] in ('london', 'warsaw')}
            raw = call('/api/events?after=0&limit=5000')['events']
            row = next(e for e in reversed(raw) if e['kind'] == 'action_resolved' and e['subject'] in people)
            actor, date = row['subject'], row['date'][:10]
            city, seq = people[actor]['city'], row['seq']
        else:
            city, actor, date, seq = 'kyiv', 17, '2019-02-07', 1422
        result.update(city=city, actor=actor, date=date, seq=seq, digest=world['digest'], browser=browser.version)
        page = browser.new_page(viewport=dict(width=width, height=750), reduced_motion='reduce')
        page.set_default_timeout(120000)
        page.on('console', lambda m: result['errors'].append(m.text) if m.type == 'error' else None)
        page.on('console', lambda m: result['warnings'].append(m.text) if m.type == 'warning' else None)
        page.on('response', lambda r: result['http_errors'].append([r.status, urlsplit(r.url).path])
                if r.status >= 400 else None)
        page.on('pageerror', lambda e: result['errors'].append(str(e)))
        page.goto(url + '/#/world?city=' + city)
        frame = page.wait_for_selector('#wd-frame').content_frame()
        assert ready(frame)['city'] == city
        result['gpu'] = frame.evaluate(GPU)
        frame.wait_for_function('window.frameElement.cityWorld.snapshot?.residents.length > 0')
        page.on('request', lambda r: result['writes'].append([r.method, urlsplit(r.url).path])
                if r.method not in ('GET', 'HEAD') else None)
        try:
            open_day(frame, actor, date)
            assert frame.locator(f'[data-seq="{seq}"]').count() == 1
            frame.click('[data-home]')
            state = settled(frame)
            assert state['az'] == .56 and state['r'] == 1120
            assert not frame.locator('body.follow-veil').count()
            result['journal'] = recover(page, frame, args.out, 'journal', result, play=True)
            assert frame.locator(f'[data-seq="{seq}"]').count() == 1
            frame.click('#follow-exit')
            page.wait_for_timeout(3400)
            assert not frame.locator('#follow, body.following, body.follow-veil').count()
            assert pose(frame) == result['journal']['pose']
            switches = result['switches'] = []
            for view, radius in [('blocks', 222), ('high', 1000), ('street', 62)] * 3 + [('blocks', 222)]:
                frame.click('#camera')
                frame.click('#' + view)
                state = ready(frame)
                assert state['r'] == radius, state
                switches.append([view, state['r'], state['triangles']])
                inspect_gl(frame, result, f'{len(switches)}-{view}')
                print(view, state['r'], flush=True)
            outside = pose(frame)
            frame.click('#inside')
            frame.wait_for_function("window.__aiw.room?.triangles > 0")
            assert frame.locator('body.indoors').count() == 1
            previous = ready(frame)['room']
            result['interior'] = recover(page, frame, args.out, 'interior', result)
            current = ready(frame)['room']
            assert frame.locator('body.indoors').count() == 1
            for key in ('triangles', 'draws', 'film', 'moving'):
                assert current[key] == previous[key], (current, previous)
            result['interior']['room'] = current
            frame.click('#toStreet')
            frame.wait_for_function("!window.__aiw.room && window.__aiw.ready")
            assert outside == pose(frame) and not frame.locator('body.indoors').count()
            inspect_gl(frame, result, 'street-return')
            visit_building(page, frame, args.out, result)
            frame.click('#camera')
            frame.click('#banks')
            assert ready(frame)['overview']
            result['panorama'] = recover(page, frame, args.out, 'panorama', result)
            radius = ready(frame)['r']
            frame.evaluate("""document.querySelector('#city').dispatchEvent(
                    new WheelEvent('wheel', {deltaY:-55,cancelable:true}))""")
            assert ready(frame)['r'] < radius
            result['manual'] = pose(frame)
            inspect_gl(frame, result, 'manual')
            result['final_digest'] = call('/api/world')['digest']
            assert result['digest'] == result['final_digest']
        finally:
            page.context.close()
            # Desktop sends this periodic liveness POST (app/src/api.rs::heartbeat
            # only calls app.touch()). Keep raw requests, reject all other writes.
            result['heartbeats'] = result['writes'].count(['POST', '/app/api/heartbeat'])
            write(args.out / 'recovery.json', result)
        assert not any('INVALID_' in line for line in result['warnings']), result
        assert not result['http_errors'] and not result['errors'] and len(result['writes']) == result['heartbeats'], result


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('exe', type=Path)
    cli.add_argument('out', type=Path)
    cli.add_argument('--fresh', action='store_true')
    exercise(cli.parse_args())
