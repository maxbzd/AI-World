"""Test a separately supplied #82 viewer overlay in two disposable copies only."""
import argparse
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from check import ROOT, cards, desktop, feed, ready


def overlay(root, source, adapter):
    for name in ["viewer", "data", "app/ui"]:
        shutil.copytree(ROOT / name, root / name)
    shutil.copy(ROOT / "providers.toml", root)
    dest = root / "viewer/app"
    shutil.copytree(source / "profile", dest / "profile")
    shutil.copy(source / "pages/social.js", dest / "pages/social.js")
    if not adapter:
        return
    path = dest / "profile/session.js"
    raw = path.read_text()
    assert raw.count("if (!await matches(id)) changed = true;") == 2
    # Only this temporary copy subscribes to #195. Keep #82's independent checks.
    path.write_text(raw.replace("import { R }", "import { R, bus }")
                    .replace("let changed = false;", """let changed = false;
bus.on('world-reset', () => { boundWorld = undefined; changed = false; });""")
                    .replace("if (!await matches(id)) changed = true;",
                             "if (!await matches(id) && !destroyed) changed = true;"))


def profile(p, name):
    p.locator('.sx-post a[data-rdkey^="profile-"]').first.press("Enter")
    p.wait_for_selector(".pf [data-pf-tab]")
    assert p.inner_text(".pf h1").strip() == name


def test(s, browser, width, adapter):
    a = s.create(90001, {"days": 7})
    paused = s.journal(a)
    p = s.page(browser, width)
    feed(p, s, a)
    profile(p, cards(p)[0][2])
    b = s.create(90002, {"days": 14})
    second = s.journal(b)
    q = s.page(browser, width)
    feed(q, s, b)
    expected = cards(q)
    assert expected and all(len(x) == 6 for x in expected)
    if adapter:
        ready(p, b)
        got = cards(p)
        assert got == expected
        profile(p, expected[0][2])
    else:
        p.wait_for_selector("[data-pf-reload]")
        assert not cards(p) and not p.locator(".pf").count()
    assert p.evaluate("window.sameDocument")
    assert s.journal(a) == paused and s.journal(b) == second
    p.close()
    q.close()
    print(width, "adapter: exact match and profile" if adapter else "unmodified: safe refusal",
          len(expected), flush=True)


def main():
    assert __debug__
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path, help="Extracted #82 viewer/app")
    parser.add_argument("--width", type=int, nargs="+", default=[390, 1440])
    args = parser.parse_args()
    args.bin = args.bin.resolve(strict=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"), headless=True)
        for adapter in (False, True):
            with TemporaryDirectory() as temp:
                args.root = Path(temp)
                overlay(args.root, args.source, adapter)
                for width in args.width:
                    with desktop(args) as s:
                        test(s, browser, width, adapter)
        browser.close()


if __name__ == "__main__":
    main()
