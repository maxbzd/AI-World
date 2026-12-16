"""Real Chromium + Desktop. Synthetic local one-time profiles only."""
import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from desktop import WEEK, binary, desktop, journal, require, sha, snapshot
from measure import files, week


def match_post(app, wid, post_id):
    _, rows = journal(app.data / 'worlds' / wid)
    found = []
    for seq, minute, kind, subject, body in rows:
        if kind != 'action_resolved':
            continue
        for action in json.loads(body)['actions']:
            for resident, effect in action['effects']:
                if effect['type'] == 'post' and effect['id'] == post_id:
                    require(subject == resident and action['ok'] is True, 'wrong actor/post')
                    found.append((seq, minute, resident, effect['text']))
    require(len(found) == 1, 'missing/duplicate source')
    return found[0]


def visit(browser, app, seed, wid, key, width, out):
    before = snapshot(app, wid, seed, WEEK)
    page = browser.new_page(viewport={'width': width, 'height': 860},
                            reduced_motion='reduce', locale='ru-RU')
    page.set_default_timeout(12000)
    writes, errors, external = [], [], []

    def intercept(route):
        req = route.request
        if not req.url.startswith(app.url + '/'):
            external.append(req.url.split('/')[2])
            return route.abort()
        if req.method != 'GET' and '/api/' in req.url:
            writes.append(req.url.split('?')[0])
        route.continue_()

    page.route('**/*', intercept)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(app.url + '/#/social')
    post = page.locator('.sx-post').first
    post.wait_for()
    page.locator('.rd-discreet').filter(has_text='Загружаем').wait_for(state='hidden')
    page.evaluate('document.fonts.ready')
    author = post.locator('[data-rdkey^=person-]')
    pid = int(author.get_attribute('data-rdkey').split('-')[1])
    seq, minute, resident, text = match_post(app, wid, pid)
    require(int(author.get_attribute('data-r')) == resident, 'misdirected author')
    require(' '.join(post.locator('.sx-text').inner_text().split()) == ' '.join(text.split()),
            'misquoted post')
    require(page.locator('#sx-confirmed').count() == int(key == 'social'), 'wrong UI')
    require(page.locator('[data-nav="internet"]').count() == 0, 'unexpected platform route')
    require(page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'overflow')
    if out and ((width == 1440 and key == 'preview') or (width == 390 and key == 'social')):
        page.screenshot(path=out / f'{key}-{width}.jpg', animations='disabled', quality=81)
    name = author.inner_text().strip()
    author.press('Enter')
    panel = page.locator('.drawer.open')
    panel.locator('.rh-actions').wait_for()
    require(name in panel.inner_text(), 'wrong dossier')
    require(panel.locator('[data-act="internet"]').count() == 0, 'unexpected account route')
    page.keyboard.press('Escape')
    panel.wait_for(state='hidden')
    require(page.locator(f'[data-rdkey="person-{pid}"]').is_visible(), 'return')
    require(not errors and not external, (errors, external))
    # Desktop heartbeats and logs can be POST; not actions on behalf of a resident.
    require(not [url for url in writes if '/app/api/' not in url], writes)
    page.close()
    require(snapshot(app, wid, seed, WEEK) == before, 'observer changed world')
    return dict(width=width, source_seq=seq, at_minute=minute, actor=resident, post_id=pid,
                status='feed_author_back', internet_actions=0)


def scenario(browser, build, seed, target):
    with tempfile.TemporaryDirectory() as root:
        root = Path(root)
        fresh, old = root / 'copy', root / 'original'
        with desktop(build / 'preview', old) as app:
            wid = app.create(seed)
            week(app, 0)
            before = snapshot(app, wid, seed, WEEK)
            initial = [visit(browser, app, seed, wid, 'preview', w, target)
                       for w in [390, 768, 1440]]
        original = files(old)
        shutil.copytree(old, fresh)
        with desktop(build / 'social', fresh) as app:
            app.reopen(wid)
            require(snapshot(app, wid, seed, WEEK) == before, 'legacy copy')
            resumed = [visit(browser, app, seed, wid, 'social', w, target)
                       for w in [390, 768, 1440]]
            require(initial == resumed, 'different source after reopen')
            new_wid = app.create(seed + 1000)
            require(wid != new_wid, 'reused world_id')
            empty = snapshot(app, new_wid, seed + 1000, 0)
            page = browser.new_page(viewport={'width': 768, 'height': 860})
            page.goto(app.url + '/#/social')
            page.get_by_text('В ленте пока нет публикаций', exact=True).first.wait_for(timeout=9000)
            require(page.locator('.sx-post').count() == 0, 'wrong-world posts')
            page.close()
            require(empty == snapshot(app, new_wid, seed + 1000, 0), 'passive read')
            app.reopen(wid)
            require(snapshot(app, wid, seed, WEEK) == before, 'switch back')
        require(files(old) == original, 'mutated original')
        return dict(seed=seed, world_id=wid, fresh_id=new_wid, digest=before['digest'],
                    before_sha256=sha(before), preview=initial, migrated=resumed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--shots', action='store_true')
    args = parser.parse_args()
    args.output.mkdir()
    details = {k: binary(args.build, k) for k in ('preview', 'social')}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'), headless=True)
        result = scenario(browser, args.build, args.seed, args.output if args.shots else None)
        result.update(chromium=browser.version, binaries=details)
        browser.close()
    (args.output / 'route.json').write_text(json.dumps(result, indent=2) + '\n')
    print(result)


if __name__ == '__main__':
    main()
