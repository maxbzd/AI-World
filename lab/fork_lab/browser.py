"""Chromium against a real local desktop. Optionally save two unedited screenshots."""
import json
import os
import sys
import time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from desktop import desktop


def check(page, app, output):
    key = app.create(230001)
    app.call("/app/api/settings", {"check_updates": False})
    before = app.fingerprint(key)
    errors = []
    external = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def local(route):
        if route.request.url.startswith(app.url + "/"):
            route.continue_()
        else:
            external.append(route.request.url)
            route.abort()

    page.route("**/*", local)
    page.goto(app.url + "/menu/")
    page.locator('.menu [data-go="worlds"]').click()
    box = page.locator("#fork-lab")
    get = lambda key: box.locator(f"[data-{key}]")
    box.locator("summary").first.click()
    expect(get("hero").locator("option")).to_have_count(20)
    get("days").select_option("90")
    get("run").click()
    expect(get("save")).to_be_visible(timeout=60_000)
    expect(get('panel="end"')).to_contain_text("Из 20 жителей")
    expect(get('panel="end"')).to_contain_text("Наличные сразу")
    box.get_by_text("Связи героя", exact=False).click()
    if output:
        output.mkdir(parents=True, exist_ok=True)
        box.screenshot(path=output / "23-summary.jpg", quality=84)
    get('view="log"').click()
    expect(get('panel="log"')).to_contain_text("B №22")
    expect(get('panel="log"')).to_contain_text("add_cash")
    if output:
        box.screenshot(path=output / "23-journal.jpg", quality=84)
    with page.expect_download() as download:
        get("save").click()
    recipe = app.data / "recipe.json"
    download.value.save_as(recipe)
    receipt = json.loads(recipe.read_text())
    assert receipt["verify"]["a"] == receipt["verify"]["aa"]
    assert recipe.stat().st_size < 8192 and "name" not in recipe.read_text()
    with page.expect_file_chooser() as chooser:
        get("load").click()
    chooser.value.set_files(recipe)
    status = box.locator("[role=status]")
    expect(status).to_contain_text("Повтор проверен", timeout=60_000)
    get("hero").select_option("2")
    get("days").select_option("7")
    get("action").select_option("shock")
    get("run").click()
    expect(get("repeat")).to_be_visible(timeout=60_000)
    get('view="log"').click()
    expect(get('panel="log"')).to_contain_text("shock")
    page.set_viewport_size({"width": 390, "height": 844})
    assert box.evaluate("(b) => b.scrollWidth <= b.clientWidth + 1")
    get("days").select_option("90")
    get("run").click()
    get("stop").click()
    expect(status).to_contain_text("Отменено")
    # The worker holds an exclusive permit until it handles cancellation.
    for _ in range(200):
        if not list(app.data.glob("aiworld-fork-*")):
            break
        time.sleep(.05)
    assert not list(app.data.glob("aiworld-fork-*"))
    page.reload()
    box.locator("summary").first.click()
    expect(get("resume")).to_be_enabled(timeout=10_000)
    get("resume").click()
    expect(get("save")).to_be_visible(timeout=60_000)
    expect(get("action")).to_have_value("shock")
    expect(get("hero")).to_have_value("2")
    expect(get("days")).to_have_value("90")
    get("back").click()
    expect(get("run")).not_to_be_visible()
    assert before == app.fingerprint(key)
    assert app.call("/app/api/worlds")["current"] == key
    assert not external and not errors, (external, errors)
    # Independent ordinary save comparison on a second setup.
    other = app.call(f"/app/api/worlds/{key}/duplicate", {"reseed": True})["id"]
    page.reload()
    normal = page.locator("details.paths:not(#fork-lab)")
    normal.locator("summary").click()
    expect(normal.locator(".path-sheet")).to_be_visible()
    expect(normal).to_contain_text("неоднозначно")
    assert len(app.call(f"/app/api/compare/{key}/{other}")["rows"]) == 20
    assert not errors, errors
    print("PASS real UI: grant, exact import, shock, 390 px, cancel, reload, resume, return, legacy comparison")


with desktop(sys.argv[1]) as api, sync_playwright() as p:
    chromium = p.chromium.launch(executable_path=os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"))
    print("Chromium", chromium.version)
    try:
        check(chromium.new_page(viewport={"width": 1280, "height": 2300},
                                reduced_motion="reduce"), api,
              Path(sys.argv[2]) if len(sys.argv) > 2 else None)
    finally:
        chromium.close()
