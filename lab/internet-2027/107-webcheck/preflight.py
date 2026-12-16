"""Real base binary with just the Viewer from this PR. No simulated edition responses."""
import os
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright
from desktop import desktop


def check(browser, width, seed):
    with tempfile.TemporaryDirectory() as profile, desktop(Path(profile),os.environ['BASE']) as app:
        world = app.create(seed)
        before = app.snapshot()
        tab = browser.new_page(viewport=dict(width=width,height=860),locale='ru')
        errors = []
        tab.on('pageerror', lambda error:errors.append(str(error)))
        tab.set_default_timeout(4500)
        tab.goto(app.origin+'/#/overview')
        tab.locator('a[data-nav=overview]').wait_for(state='attached')
        assert not tab.locator('a[data-nav=webcheck]').count()
        tab.goto(app.origin+'/?webcheck=1#/overview')
        nav = tab.locator('a[data-nav=webcheck]')
        try:
            tab.wait_for_function("world=>document.querySelector('a[data-nav=webcheck]')?.href.endsWith(world)",arg=world)
            tab.get_by_role("button",name="Все разделы").press("Enter")
            nav.press('Enter')
            tab.get_by_text('Источник страниц №102',exact=False).wait_for()
            assert not tab.locator('article,.card,aside').count()
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            tab.locator('#reload').press('Enter')
            tab.get_by_text('Источник страниц №102',exact=False).wait_for()
            assert before == app.snapshot() and not errors
        except Exception:
            print(tab.url,errors,tab.locator('body').inner_text()[:450])
            raise
        finally:
            tab.close()
        print(width,seed,'OFF → ON / источник отсутствует / повтор не изменил состояние')


if __name__ == '__main__':
    assert __debug__
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
        for i,width in enumerate((390,768,1440)):
            check(browser,width,107801+i)
        browser.close()
