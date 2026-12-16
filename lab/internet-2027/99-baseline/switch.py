"""A stale local tab, not a fabricated post: switch worlds before retrying history."""
import argparse
import json
import os
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from desktop import WEEK, binary, desktop, require, snapshot
from measure import week
from route import match_post


def displayed(page):
    return page.evaluate("""async () => {
        const w=(await import('/app/core/store.js')).world();
        return {world_id:w.world_id, minute:w.now_minutes, seed:w.seed, posts:w.posts.length}
    }""")


def experiment(browser, build, key, seed, output):
    with tempfile.TemporaryDirectory() as root, desktop(build / key, Path(root)) as app:
        populated = app.create(seed)
        week(app, 0)
        ready = snapshot(app, populated, seed, WEEK)
        empty = app.create(seed + 1000)
        fresh = snapshot(app, empty, seed + 1000, 0)
        require(empty != populated, 'same world')
        page = browser.new_page(viewport=dict(width=1440, height=860), reduced_motion='reduce')
        page.set_default_timeout(12000)
        failed = []

        def fail_history(route):
            time.sleep(.3)
            failed.append(route.request.url)
            route.fulfill(status=503, json={'error': '№99 simulated connection failure'})

        # Observe real loading render, even when a local reply finishes in one frame.
        page.add_init_script("""new MutationObserver(() => {
            if (document.body?.textContent?.includes('Читаем историю')) window.seenLoading=true;
        }).observe(document,{subtree:true,childList:true});""")
        page.route('**/api/events?*', fail_history)
        page.goto(app.url + '/#/people')
        page.locator('[data-page="social"]:visible').first.press('Enter')
        retry = page.locator('[data-retry-history]')
        retry.wait_for()
        view = displayed(page)
        require(view == dict(world_id=empty, minute=0, seed=seed + 1000, posts=0), 'fresh tab')
        require(failed and page.evaluate('!!window.seenLoading'), 'loading/error')
        page.unroute('**/api/events?*', fail_history)
        require(page.locator('.sx-post').count() == 0, 'error state exposed posts')
        # Same desktop process, a different active save. Retry through the actual UI.
        app.reopen(populated)
        retry.press('Enter')
        page.wait_for_function("""() => !!document.querySelector('.sx-post')
            || document.body.innerText.includes('В ленте пока нет публикаций')""")
        page.locator('.rd-warning').wait_for(state='hidden')
        # The history promise precedes a debounced render. Wait for DOM parity, not merely
        # the absence of the error banner (also absent while loading).
        history = page.evaluate("""async () => {
            const sx=(await import('/app/core/social.js')).SX;
            return {state:sx.history.state,head:sx.history.total,posts:sx.posts.size}
        }""")
        require(history["state"] == "done" and history["head"] > 0, "unsettled history")
        if history['posts']:
            page.locator('.sx-post').first.wait_for()
        else:
            page.get_by_text('В ленте пока нет публикаций', exact=True).first.wait_for()
        current = displayed(page)
        cards = page.locator('.sx-post')
        source = None
        if cards.count():
            pid = int(cards.first.locator('[data-rdkey^=person-]').get_attribute('data-rdkey').split('-')[1])
            seq, minute, actor, text = match_post(app, populated, pid)
            require(' '.join(cards.first.locator('.sx-text').inner_text().split()) ==
                    ' '.join(text.split()), 'stale source')
            source = dict(world_id=populated, source_seq=seq, minute=minute, actor=actor, post_id=pid)
        mixed = source is not None and current['world_id'] != populated
        if mixed and output and key == 'social':
            page.screenshot(path=output / 'stale-1440.jpg', animations='disabled', quality=80)
        # A fresh page must recover. The stale tab must not change either SQLite log.
        page.reload()
        page.locator('.sx-post').first.wait_for()
        require(displayed(page)['world_id'] == populated, 'reload')
        page.close()
        require(snapshot(app, populated, seed, WEEK) == ready, 'populated journal changed')
        app.reopen(empty)
        require(snapshot(app, empty, seed + 1000, 0) == fresh, 'empty journal changed')
        return dict(**binary(build, key), before=view, after=current, source=source, seed=seed,
                    history=history, mixed=mixed, reloaded_populated=True, journals_unchanged=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--shots', action='store_true')
    a = parser.parse_args()
    a.output.mkdir()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'), headless=True)
        rows = [experiment(browser, a.build, key, a.seed, a.output if a.shots else None)
                for key in ['preview', 'social']]
        browser.close()
    (a.output / 'switch.json').write_text(json.dumps(rows, indent=2) + '\n')
    for item in rows:
        print(item['commit_sha'], item['after'], item['source'], 'BLOCK' if item['mixed'] else 'no mix')
