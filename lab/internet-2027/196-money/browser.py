"""Launch real Desktop + Chromium. Drop one response only AFTER the server returns 200."""
import json
import os
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect
from check import Desktop, assert_entry, dbstate


def draft(page, amount):
    page.keyboard.press('Alt+g')
    page.locator('[data-sel="1"]').check()
    page.locator('.gw-tile[data-key=money]').click()
    field = page.locator('.op[data-op=money] [data-f=uah]')
    field.fill('1.234')
    expect(page.locator('#gd-go')).to_be_disabled()
    field.fill(str(amount / 100))
    page.locator('#gd-note').fill('Lab 196')
    page.locator('#gd-go').click()
    expect(page.locator('dialog.gw-review')).to_be_visible()
    return page.locator('[data-confirm=yes]')


def run(browser, exe, seed, amount, width):
    with tempfile.TemporaryDirectory() as data:
        app = Desktop(exe, data)
        ctx = browser.new_context(viewport=dict(width=width, height=850), locale='ru-RU')
        page = ctx.new_page()
        page.set_default_timeout(7000)
        errors, requests, responses = [], [], []
        page.on('pageerror', lambda ex: errors.append(str(ex)))

        def local(route):
            if not route.request.url.startswith(app.url + '/'):
                route.abort()
            elif route.request.url == app.url + '/api/god':
                requests.append(route.request.post_data_json)
                res = route.fetch()
                responses.append(res.json())
                if len(requests) == 1:
                    route.abort('failed')
                else:
                    route.fulfill(response=res)
            else:
                route.continue_()

        page.route('**/*', local)

        def load():
            page.goto(app.url + '/', wait_until='domcontentloaded')
            page.locator('#god').wait_for(state='attached')
            page.wait_for_timeout(550)

        try:
            with app:
                src = app.create(seed)
                wid = app.copy(src)
                pristine = app.journal(src)
                app.open(wid)
                cash = app.cash()
                load()
                yes = draft(page, amount)
                page.keyboard.press('Escape')
                expect(page.locator('dialog.gw-review')).to_have_count(0)
                assert not requests and dbstate(app, wid)[0] == pristine
                page.locator('#gd-go').click()
                yes.dblclick(delay=15)
                expect(page.locator('#gw-status')).to_contain_text('Нет подтверждения')
                page.wait_for_timeout(450)
                assert len(requests) == 1 and responses[0]['ok'] and not responses[0]['replayed']
                assert_entry(app, wid, pristine, cash, amount, 1)
                page.goto('about:blank')

            with app:
                app.open(wid)
                load()
                assert len(requests) == 1, 'automatic retry'
                yes = draft(page, amount)
                expect(yes).to_have_text('Повторить с тем же кодом')
                assert yes.bounding_box()['x'] >= 0
                yes.press('Enter')
                expect(page.locator('dialog.gw-back')).to_have_count(0)
                assert requests[0] == requests[1] and responses[1]['replayed']
                assert responses[0]['seq'] == responses[1]['seq']
                retry = assert_entry(app, wid, pristine, cash, amount, 1)
                page.wait_for_timeout(500)
                yes = draft(page, amount)
                expect(yes).to_have_text('Применить')
                yes.click()
                expect(page.locator('dialog.gw-back')).to_have_count(0)
                assert len(requests) == 3 and requests[2]['command'] == requests[0]['command']
                assert requests[2]['confirmation']['id'] != requests[0]['confirmation']['id']
                assert not responses[2]['replayed']
                assert not errors, errors
                page.goto('about:blank')

            with app:
                app.open(wid)
                new = assert_entry(app, wid, pristine, cash, amount, 2)
                assert app.journal(src) == pristine
                return dict(width=width, seed=seed, posts=len(requests), retry=retry,
                            two_intents=new, auto_retries=0, page_errors=len(errors))
        except BaseException:
            print('diagnostic:', errors, len(requests), responses, page.locator('body').inner_text()[-650:],
                  file=sys.stderr)
            raise
        finally:
            ctx.close()


if __name__ == '__main__':
    with sync_playwright() as p:
        chromium = p.chromium.launch(executable_path=os.environ['CHROME'], headless=True,
                                     args=['--disable-gpu', '--no-sandbox'])
        print(json.dumps(dict(browser=chromium.version,
             cases=[run(chromium, sys.argv[1], int(sys.argv[2]) + i % 2,
                        (-12345, 1337)[i % 2], width)
                    for i, width in enumerate((390, 768, 1440))]), indent=2))
        chromium.close()
