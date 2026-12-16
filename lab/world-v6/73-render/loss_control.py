"""Negative control and paired check: no redraw input after losing a still WebGL frame."""
import argparse
from pathlib import Path

from PIL import ImageChops, ImageStat

from probe import GPU, browser_for, desktop, ready, sync_playwright, write
from recovery import pixels


def run(args):
    args.out.mkdir(parents=True, exist_ok=True)
    with desktop(args.exe, root=args.root.resolve()) as (base, call), \
            sync_playwright() as p, browser_for(p) as browser:
        data = dict(browser=browser.version, errors=[], digest=call('/api/world')['digest'])
        page = browser.new_page(viewport=dict(width=1150, height=750), reduced_motion='reduce')
        page.set_default_timeout(120000)
        page.on('pageerror', lambda e: data['errors'].append(str(e)))
        page.on('console', lambda m: data['errors'].append(m.text) if m.type == 'error' else None)
        page.goto(base + '/#/world?city=kyiv')
        frame = page.wait_for_selector('#wd-frame').content_frame()
        assert ready(frame)['city'] == 'kyiv'
        data['gpu'] = frame.evaluate(GPU)
        first = pixels(page, frame, args.out, 'still-before')
        frame.evaluate("""() => {
          const canvas = document.querySelector('#city'), gl = canvas.getContext('webgl2');
          window.control = {loss:gl.getExtension('WEBGL_lose_context')};
          canvas.addEventListener('webglcontextlost', () => control.lost = true);
          canvas.addEventListener('webglcontextrestored', () => control.back = true);
          control.loss.loseContext();
        }""")
        frame.wait_for_function('control.lost')
        data['during_loss'] = frame.evaluate("""() => ({
          lost: document.querySelector('#city').getContext('webgl2').isContextLost(),
          ready: window.__aiw.ready, notice: !!document.querySelector('#context-status')
        })""")
        page.wait_for_timeout(160)
        frame.evaluate("control.loss.restoreContext()")
        frame.wait_for_function('control.back')
        frame.evaluate('async () => { for(let i = 0; i < 6; i++) await new Promise(requestAnimationFrame); }')
        assert not frame.evaluate("document.querySelector('#city').getContext('webgl2').isContextLost()")
        data['after_restore'] = frame.evaluate("""() => ({
          ready: window.__aiw.ready, notice: !!document.querySelector('#context-status')
        })""")
        second = pixels(page, frame, args.out, 'still-after')
        w, h = first.size
        box = (w//4, h//4, 3*w//4, 3*h//4)
        data['center_mae'] = ImageStat.Stat(ImageChops.difference(first, second).crop(box)).mean
        data['contrast'] = ImageStat.Stat(second.crop(box)).stddev
        data['final_digest'] = call('/api/world')['digest']
        page.context.close()
        write(args.out / 'loss.json', data)
        print(data, flush=True)
        assert data['during_loss']['lost'] and data['final_digest'] == data['digest']
        # Both controls run exactly these checks. Do not waive them for old code.
        assert not data['errors'] and max(data['center_mae']) < 3 and min(data['contrast']) > 3
        assert not data['during_loss']['ready'] and data['during_loss']['notice']
        assert data['after_restore']['ready'] and not data['after_restore']['notice']


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('exe', type=Path)
    cli.add_argument('root', type=Path)
    cli.add_argument('out', type=Path)
    run(cli.parse_args())
