"""Check the two standalone HTML demos using Playwright and Chromium."""
from pathlib import Path
from shutil import which
from playwright.sync_api import sync_playwright

here = Path(__file__).resolve().parent
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=which("chromium"))
    page = browser.new_page(viewport={"width": 1440, "height": 914})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(5000)

    def click(action):
        page.locator(f'[data-a="{action}"]').first.click()

    def check_width():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    page.set_content((here / "feed.html").read_text(encoding="utf-8"))
    check_width()
    click("step:7")
    click("planet")
    click("city:0")
    click("filtercity")
    click("home")
    click("menu")
    click("restart")
    page.goto("about:blank")
    page.set_content((here / "scene.html").read_text(encoding="utf-8"))
    check_width()
    click("pick")
    for person in [6, 5, 3]:
        click(f"seed:{person}")
    click("launch")
    click("finish")
    assert page.evaluate("report.num === 187 && report.towns === 9")
    click("compare")
    click("close")
    click("retry")
    page.set_viewport_size({"width": 390, "height": 844})
    check_width()
    click("observe")
    assert page.evaluate("report.num === 24 && report.towns === 3")
    click("retry")
    click("pick")
    for person in [1, 4, 0]:
        click(f"seed:{person}")
    click("launch")
    click("finish")
    assert page.evaluate("report.num === 27 && report.towns === 6")
    click("chain")
    page.locator('dialog [data-a^="trace:"]').last.click()
    click("close")
    click("planet")
    check_width()
    for i in range(9):
        click(f"choose:{i}")
        if i == 0:
            page.locator('.side [data-a="city:0"]').click()
        assert page.evaluate("i => focus === i && mode === 'city'", i)
    click("home")
    click("feed")
    check_width()
    click("bookmark:1")
    click("watch:3")
    click("bookmarks")
    page.locator('dialog [data-a="story:1"]').click()
    click("close")
    assert page.evaluate("saved.has(1) && watch.has(3)")
    assert not errors, errors
    browser.close()
    print("Both prototypes passed.")
