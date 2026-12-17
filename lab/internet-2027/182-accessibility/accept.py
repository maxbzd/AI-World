"""Desktop #182. A original, B same original with only scoped reflow CSS, C full opt-in."""
from contextlib import chdir
from pathlib import Path
from time import monotonic
import argparse
import json
import os
import shutil
import tempfile

from desktop import desktop
from playwright.sync_api import sync_playwright

ROOT = Path.cwd()
CSS = ROOT / 'viewer/app/accessibility/reading.css'
SIZES = [(390, 844), (768, 900), (1366, 768), (1440, 900), (1920, 1080)]


def check(condition, *detail):
    if not condition:
        raise AssertionError(detail)


def visible(p, css):
    p.locator(css).first.wait_for()


def capture(p, directory, name):
    if directory:
        p.screenshot(path=directory / (name+'.jpg'), type='jpeg', quality=83)


def menu(p, section):
    p.locator('#play-open').press('Enter')
    visible(p, '#play-menu[open]')
    p.keyboard.press('Home')
    for _ in range(25):
        if p.evaluate('document.activeElement.dataset.nav') == section:
            p.keyboard.press('Enter')
            p.wait_for_url('**/#/' + section + '*')
            p.locator('#play-menu').wait_for(state='hidden')
            return
        p.keyboard.press('ArrowDown')
    raise AssertionError(('Unreachable menu section', section))


def tab(bw, a, width, height, reduced=True):
    p = bw.new_page(viewport=dict(width=width, height=height), locale='ru',
                    reduced_motion='reduce' if reduced else 'no-preference')
    errors = []
    p.set_default_timeout(7500)
    p.on('pageerror', lambda e: errors.append(str(e)))

    def restrict(r):
        if r.request.url.startswith(a.origin+'/'):
            r.continue_()
        else:
            errors.append('external')
            r.abort()
    p.route('**/*', restrict)
    return p, errors


def reading(p, value=100):
    toggle = p.locator('#st-reading')
    toggle.wait_for()
    check(toggle.get_attribute('aria-checked') == 'false', 'not a fresh profile')
    toggle.press('Space')
    check(toggle.get_attribute('aria-checked') == 'true')
    p.locator(f'#read-size [data-scale="{value}"]').press('Enter')
    check(p.locator('#read-size [aria-pressed=true]').inner_text() == f'{value}%')


def settle(p):
    visible(p, '.chat-body')
    p.wait_for_function("!document.querySelector('.rd-discreet[role=status]')")
    p.evaluate('document.fonts.ready')
    p.evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')


def metrics(p):
    return p.evaluate("""() => {
      const one=s=>document.querySelector(s), body=one('.chat-body');
      const spill = n => n.scrollWidth - n.clientWidth;
      const rows=[...body.querySelectorAll('.msg')];
      const light = value=>{
        const nums = value.match(/[0-9.]+/g).map(Number);
        if(nums.length!==3) throw Error('expected solid sRGB');
        return nums.map(n=>n/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4)
          .reduce((sum,n,i)=>sum+n*[.2126,.7152,.0722][i],0);
      };
      const contrasts=[...body.querySelectorAll('.bub, .bub b, .bub time')].map(n=>{
        const fg=light(getComputedStyle(n).color);
        const bg=light(getComputedStyle(n.closest('.bub')).backgroundColor);
        return (Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05);
      });
      return {min_bubble_contrast:Number(Math.min(...contrasts).toFixed(2)), pair:one('.thread.on').dataset.k, messages:rows.map(n=>Number(n.dataset.seq)),
        width:body.clientWidth, height:body.clientHeight, spill:spill(body),
        layout:spill(one('.chat-layout')), dock:spill(one('#play-tabs')), bar:spill(one('#topbar')),
        message:Math.max(...rows.map(spill)), font:parseFloat(getComputedStyle(one('.bub')).fontSize),
        content:body.scrollHeight, labelled:body.querySelectorAll('article[aria-label], [role=article][aria-label]').length,
        motion:document.getAnimations().filter(a=>a.playState==='running').length};
    }""")


def exercise(bw, app, variant, width, height, shots):
    p, errors = tab(bw, app, width, height)
    p.goto(app.origin+'/#/overview')
    visible(p, '#play-open')
    menu(p, 'settings')
    visible(p, '#st-motion')
    if variant == 'C':
        reading(p)
        check(p.locator('#view').evaluate('n=>n.scrollWidth===n.clientWidth'), 'settings overflow')
        if width == 390:
            capture(p, shots, 'settings')
    if variant == 'B':
        p.add_style_tag(content=CSS.read_text())
        p.evaluate("document.body.classList.add('read182')")
    t = monotonic()
    menu(p, 'chats')
    settle(p)
    ms = round((monotonic()-t)*1000, 1)
    row = metrics(p)
    if variant in ('A', 'C'):
        capture(p, shots, f'{width}-{variant}')
    if variant == 'C':
        check(row['width'] >= 280 and row['height'] >= 150, row)
        check(not any(row[k] for k in ('spill', 'layout', 'dock', 'bar', 'message', 'motion')), row)
        check(row['min_bubble_contrast'] >= 4.5, row)
        check(row['labelled'] == len(row['messages']), row)
        check(p.locator('.rd-chats .avatar:not([aria-hidden=true])').count() == 0)
        check(p.locator('.thread[aria-label]').count() == p.locator('.thread').count())
        check(p.locator('#view:focus').count(), 'route focus')
    # Focus source intentionally identical: a real reader opening the participant's dossier.
    person = p.locator('.chat-head .ent').first
    target = person.get_attribute('data-rdkey')
    person.press('Enter')
    visible(p, '.drawer.open .rs')
    p.keyboard.press('Shift+Tab')
    row['contained'] = bool(p.locator('.drawer.open :focus').count())
    if variant == 'C':
        check(row['contained'] and p.locator('#app[inert]').count(), 'focus escaped', row)
        p.keyboard.press('Tab')
        check(p.locator('.drawer.open :focus').count(), 'forward wrap')
    p.keyboard.press('Escape')
    p.locator('.drawer.open').wait_for(state='detached')
    row['restored'] = p.evaluate('document.activeElement.dataset.rdkey') == target
    if variant == 'C':
        check(row['restored'] and not p.locator('#app[inert]').count(), 'focus not restored')
    # One and the same task: select current conversation, reach its first message,
    # then its last, and return to the selected thread.
    p.locator('.thread.on').press('Enter')
    visited = []
    for key in ('Home', 'End', 'Escape'):
        p.keyboard.press(key)
        visited.append(p.evaluate('document.activeElement.dataset.seq || document.activeElement.dataset.k'))
    row['trip'] = visited == [str(row['messages'][0]), str(row['messages'][-1]), row['pair']]
    check(variant != 'C' or row['trip'], visited)
    if variant == 'C':
        p.reload()
        settle(p)
        check(p.locator('body.read182').count(), 'lost setting after reload')
        p.keyboard.press('Tab')
        check(p.locator('#read-skip:focus').count(), 'skip not first')
        p.keyboard.press('Enter')
        check(p.locator('#view:focus').count(), 'skip did not enter')
        if width == 390:
            p.emulate_media(forced_colors='active')
            p.keyboard.press('Tab')
            check(p.evaluate("getComputedStyle(document.activeElement).outlineStyle==='solid'"), 'forced contrast')
            p.emulate_media(forced_colors='none')
        menu(p, 'settings')
        p.locator('#st-reading').press('Space')
        menu(p, 'chats')
        settle(p)
        row['off_width'] = metrics(p)['width']
        check(not p.locator('.read-tools, body.read182').count(), 'off still installed')
    p.close()
    check(not errors, errors)
    row.update(w=width, mode=variant, route_ms=ms)
    return row


def messages(a):
    events = a.api('/api/events?after=0&limit=3000')
    check(len(events['events']) == events['head_seq'], 'incomplete journal')
    return sum(effect.get('type') == 'message'
               for event in events['events'] if event['kind'] == 'action_resolved'
               for action in event['payload'].get('actions', [])
               for _, effect in action.get('effects', []))


def prepare(a, seed):
    a.api('/api/run', {'days':14})
    count = messages(a)
    # Keep the failed 14-day observation. Never substitute a different seed or
    # an invented thread; run the exact same comparison on a later snapshot.
    print(json.dumps(dict(seed=seed, day14=a.snapshot(), effects=count)), flush=True)
    if not count:
        a.api('/api/run', {'days':46})
        check(messages(a)>0, 'no positive case by day 60')


def matrix(bw, args, temp):
    profile = temp/'old'
    with chdir(args.original), desktop(profile, os.environ['BASE']) as a:
        world = a.create(args.seed)
        prepare(a, args.seed)
        initial = a.snapshot()
    print(json.dumps(dict(seed=args.seed, world_id=world, initial=initial, chromium=bw.version)), flush=True)
    variants = {}
    for variant in 'ABC':
        copy = temp/variant
        shutil.copytree(profile, copy)
        folder = ROOT if variant == 'C' else args.original
        with chdir(folder), desktop(copy, os.environ['BASE']) as a:
            a.api('/app/api/worlds/'+world+'/open', {})
            check(a.snapshot() == initial)
            rows = []
            for width, height in SIZES:
                row = exercise(bw, a, variant, width, height, args.shots)
                print(json.dumps(row), flush=True)
                rows.append(row)
            check(a.snapshot() == initial, 'unintended write')
            start = monotonic()
            a.api('/api/run', {'days':1})
            state = a.snapshot()
            elapsed = round((monotonic()-start)*1000, 1)
            print(json.dumps(dict(mode=variant, after=state, ms=elapsed, rss_KiB=a.rss_kib())), flush=True)
            variants[variant] = rows, state
        with chdir(folder), desktop(copy, os.environ['BASE']) as a:
            a.api('/app/api/worlds/'+world+'/open', {})
            check(a.snapshot() == state, 'restart')
    control = variants['A']
    check(len(control[0]) == len(SIZES))
    check(all(r['spill'] > 0 or r['width'] < 280 for r in control[0] if r['w'] == 390))
    for rows, state in variants.values():
        check(state == control[1], 'replay divergence')
        for row, base in zip(rows, control[0], strict=True):
            check(row['pair'] == base['pair'] and row['messages'] == base['messages'], 'not paired')
            check(row.get('off_width', base['width']) == base['width'], 'lost baseline')


if __name__ == '__main__':
    arg = argparse.ArgumentParser()
    arg.add_argument('original', type=lambda x:Path(x).resolve())
    arg.add_argument('seed', type=int)
    arg.add_argument('--shots', type=lambda x:Path(x).resolve())
    args = arg.parse_args()
    if args.shots:
        args.shots.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as t, sync_playwright() as pw:
        bw = pw.chromium.launch(executable_path=os.environ['CHROMIUM'], args=['--no-sandbox'])
        matrix(bw, args, Path(t))
        bw.close()
    print('PASS')
