"""Exercise the real 150-person model confirmation without enabling or contacting a model."""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, expect

from desktop import check, session


def test(exe):
    with TemporaryDirectory(prefix="threshold53-") as tmp, session(exe, Path(tmp).resolve()) as (call, base):
        with sync_playwright() as api:
            browser = api.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
            page = browser.new_page(viewport={"width": 1400, "height": 900}, reduced_motion="reduce",
                                    service_workers="block")
            page.set_default_timeout(6000)
            attempts, errors = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def intercept(route):
                req = route.request
                if not req.url.startswith(base + "/"):
                    return route.abort()
                if req.method != "GET":
                    if req.method == "POST" and req.url == base + "/app/api/heartbeat":
                        return route.fulfill(status=200, json={})
                    if req.url == base + "/app/api/worlds" and req.method == "POST":
                        attempts.append(req.post_data_json["residents"])
                    else:
                        errors.append("unexpected write: " + req.method + " " + req.url[len(base):])
                    # Never let even the world-creation request reach Desktop.
                    return route.fulfill(status=400, json={"error": "intercepted by offline test"})
                if req.url == base + "/app/api/state":
                    current = call("/app/api/state")
                    check(current["mode"] == "mock" and current["keys"] == 0, "real models enabled")
                    return route.fulfill(json={**current, "mode": "models", "n_minds": 1})
                route.continue_()

            page.route("**/*", intercept)
            page.goto(base + "/menu/#new")
            checkbox = page.locator("#nw-rules")
            expect(checkbox).to_be_checked()
            for n, rules, confirm in [(151, True, False), (150, False, False),
                                      (151, False, True), (1000, False, True)]:
                page.locator("#nw-n").fill(str(n))
                checkbox.set_checked(rules)
                before = len(attempts)
                page.locator("#nw-go").click()
                dialog = page.get_by_role("dialog", name="Создать досье моделью?")
                if confirm:
                    expect(dialog).to_contain_text(f"не менее {n} запросов")
                    page.locator("#dlg-no").click()
                expect(page.locator("#nw-go")).to_be_enabled()
                expect(dialog).to_be_hidden()
                check(attempts[before:] == ([] if confirm else [n]), "wrong confirmation boundary")
            browser.close()
        check(not call("/app/api/worlds")["worlds"], "unexpected world creation")
        check(not errors, errors)
        print(json.dumps({"intercepted_not_sent": attempts, "cancelled_dialogs": [151, 1000],
                          "created_worlds": 0}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    test(parser.parse_args().exe.resolve(strict=True))
