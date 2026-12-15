"""Optional Playwright check against local trial output, no external network."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

from engine import require


def check(path, executable, capture):
    path = path.resolve()
    summary = json.loads((path / "summary.json").read_text(encoding="utf8"))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable)
        for width in (360, 768, 1280):
            page = browser.new_page(viewport={"width": width, "height": 900}, offline=True)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto((path / "index.html").as_uri())
            require(page.locator("h1").inner_text() == "После работы", "wrong page")
            require(page.locator(".cards article").count() == 4, "missing totals")
            first = page.locator("thead th").nth(1)
            require(first.inner_text() == summary["selected"] and
                    first.bounding_box()["x"] + first.bounding_box()["width"] < width,
                    "selected comparison off-screen")
            require(page.locator("details").count() == 5, "missing people, worlds or story")
            for item in page.locator("details > summary").all():
                item.focus()
                page.keyboard.press("Enter")
                require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                        "page overflow")
            require(page.locator("details[open]").count() == 5, "keyboard toggle failed")
            require(page.locator("table").nth(1).locator("tbody tr").count() == 7, "roster")
            require(page.locator("table").nth(2).locator("tbody tr").count() == summary["n"],
                    "worlds")
            for story in summary["stories"].values():
                require(page.get_by_text(story["title"], exact=True).is_visible(), "story")
                for event in story["events"]:
                    require(page.get_by_text(f'R6 #{event["seq"]}').first.is_visible(), "event")
            require(not errors, errors)
            if capture:
                page.screenshot(path=path / f"screen-{width}.png", full_page=True)
            print(f"{width}px OK")
            page.close()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--chromium")
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    check(args.path, args.chromium, args.capture)
