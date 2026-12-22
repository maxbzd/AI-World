"""Black-box check: generate a disposable save, serve it locally, operate the viewer.

Run from repo root. Requires Playwright with Chromium. Pass the release directory,
a seed with a proposal, and optionally --mode post to verify the legacy path.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
from playwright.sync_api import sync_playwright, expect


def check(page, origin, m, post):
    page.goto(f"{origin}/#/people/{m['author']}")
    page.locator('[data-tab="observe"]').click()
    tab = page.locator('[data-soc="has_councils"]')
    tab.click()
    expect(tab).to_have_attribute("aria-pressed", "true")
    panel = page.locator('[data-panel="has_councils"]')
    history = panel.locator('[data-keep="evening-1"]')
    if post:
        expect(history).to_have_count(0)
        expect(panel).to_contain_text("Соседи после смены")
        return
    history.locator("summary").click()
    expect(history).to_have_attribute("open", "")
    expect(history).to_contain_text("Инициатор")
    if m["paid_uah"]:
        expect(panel).to_contain_text("Расписание оплачено")
        expect(history).to_contain_text("Принято и оплачено")
        expect(history).to_contain_text("03 18:00")
        expect(panel).to_contain_text(f"Посещений: {len(m['visits'])}")
    else:
        expect(history).not_to_contain_text("Принято и оплачено")
        expect(history).not_to_contain_text("03 18:00")
        if m["deliveries"]:
            expect(panel).to_contain_text("Сдано, не оплачено")
            expect(panel).to_contain_text("просрочено")
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    if m["sponsor"]:
        panel.locator('article').first.locator('[data-r="7"]').click()
        page.wait_for_url("**/people?r=7")
        page.locator('[data-soc="has_orders"]').click()
        expect(page.locator('[data-panel="has_orders"]')).to_contain_text("Кружок")
        expect(history).to_have_count(0)


def check_probe(page, origin, intervention):
    page.goto(f"{origin}/#/people/{intervention['visitor']}")
    for attempt in range(2):
        if attempt:
            page.reload()
        page.locator('[data-tab="observe"]').click()
        page.locator('[data-soc="has_councils"]').click()
        panel = page.locator('[data-panel="has_councils"]')
        expect(panel).to_contain_text("Посещений: 1 · моих: 1")
        history = panel.locator(f'[data-keep="evening-{intervention["plan"]}"]')
        history.locator("summary").click()
        expect(history).to_contain_text(intervention["at"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bin", type=Path)
    parser.add_argument("seed", type=int)
    parser.add_argument("--mode", choices=["open", "author", "post", "probe"], default="open")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "test.db"
        probe = args.mode == "probe"
        mode = ["probe"] if probe else ["one", "--mode", args.mode]
        raw = subprocess.check_output([args.bin / "examples" / "institutions", *mode,
            "--seed", str(args.seed), "--save", db],
            env=dict(os.environ, AIWORLD_EVENINGS="open" if probe else ""))
        m = json.loads(raw)["intervention" if probe else "m"]
        assert probe or m["author"], "Need a world with a proposal"
        proc = subprocess.Popen([args.bin / "aiworld-server", "--db", db, "--port", "0"],
                                stdout=subprocess.PIPE, text=True)
        try:
            origin = proc.stdout.readline().strip().split()[-1].rstrip("/")
            assert origin.startswith("http://127.0.0.1:")
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=args.chromium)
                errors = []
                for width in [1280, 390]:
                    page = browser.new_page(viewport={"width": width, "height": 850})
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.set_default_timeout(10_000)
                    if probe:
                        check_probe(page, origin, m)
                    else:
                        check(page, origin, m, args.mode=="post")
                    page.close()
                    print(args.mode, args.seed, width, "passed")
                browser.close()
                assert not errors, errors
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
