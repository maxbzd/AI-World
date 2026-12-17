"""Stale review via WS; switch to a byte-identical copy while the old POST is in flight."""
import json
import os
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect

from browser import Desktop, draft, dbstate


def run(browser, exe, seed):
    with tempfile.TemporaryDirectory() as data, Desktop(exe, data) as app:
        src = app.create(seed)
        wid = app.copy(src)
        app.open(wid)
        cash = app.cash()
        page = browser.new_page(viewport=dict(width=768, height=920))
        page.set_default_timeout(8000)
        posts, errors = [], []
        page.on('pageerror', lambda e: errors.append(str(e)))

        def handle(route):
            if not route.request.url.startswith(app.url + '/'):
                return route.abort()
            if route.request.url == app.url + '/api/god':
                app.open(other)
                response = route.fetch()
                posts.append(response.status)
                return route.fulfill(response=response)
            return route.continue_()

        page.route('**/*', handle)
        page.goto(app.url)
        page.locator('#god').wait_for(state='attached')
        page.wait_for_timeout(450)
        page.keyboard.press('Alt+g')
        expect(page.locator('#gd-go')).to_be_disabled()
        page.locator('[data-gact=close]').last.click()
        yes = draft(page, 1337)
        app.call('/api/god', dict(targets=[2], ops=[dict(op='observe', enabled=True)]))
        after = dbstate(app, wid)
        expect(yes).to_have_text('Вернуться к черновику')
        yes.click()
        assert not posts and app.cash() == cash and dbstate(app, wid) == after
        other = app.copy(wid)
        twin = dbstate(app, other)
        assert after[0] == twin[0]
        page.locator('#gd-go').click()
        yes.click()
        expect(page.locator('#gw-status')).to_contain_text('Мир или его версия изменились')
        page.wait_for_timeout(400)
        assert posts == [412] and not errors, (posts, errors)
        assert app.cash() == cash and dbstate(app, other) == twin and dbstate(app, wid) == after
        page.close()
        return dict(seed=seed, stale_posts=0, switched_status=posts[0], cash_changes=0,
                    money_events=0, page_errors=len(errors))


if __name__ == '__main__':
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ['CHROME'], headless=True,
                                    args=['--no-sandbox', '--disable-gpu'])
        print(json.dumps(run(browser, sys.argv[1], int(sys.argv[2])), indent=2))
        browser.close()
