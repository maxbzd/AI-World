"""Desktop arrival (motion on), an actual save change and the same open document."""
import argparse
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from check import ROOT, desktop


def test(s, browser, width):
    a = s.create(90001)
    b = s.create(90002)
    s.open(a)
    first, second = s.journal(a), s.journal(b)
    p = s.page(browser, width)
    p.emulate_media(reduced_motion="no-preference")
    # Reproduce the one-use launch ticket of app/ui/launch.js; not a game response.
    ticket = dict(worldId=a, name="Тест 90001", style="folio", personId=1)
    p.expose_function("openNextFromTest", lambda: s.open(b))
    p.add_init_script("""(() => {
        const ticket = %s;
        ticket.expires = Date.now() + 6000;
        sessionStorage.setItem('aiworld.launch.v1', JSON.stringify(ticket));
        const observer = new MutationObserver(async () => {
            const title = document.querySelector('dialog.world-arrival[open] #opening-title');
            if (!title) return;
            observer.disconnect();
            window.arrival = title.textContent;
            const { bus } = await import('/app/core/store.js');
            const start = performance.now();
            const off = bus.on('world-reset', () => {
                off();
                window.staleAtReset = title.isConnected;
                window.elapsed = performance.now() - start;
            });
            window.openNextFromTest().then(() => { window.switched = true; });
        });
        observer.observe(document, {subtree:true,childList:true,attributes:true,attributeFilter:['open']});
    })();""" % json.dumps(ticket))
    p.goto(s.base + "/")
    p.wait_for_function("id=>window.switched && __aiw.R.world.value?.world_id===id", arg=b)
    assert p.evaluate("window.arrival") == "Тест 90001"
    assert p.evaluate("window.elapsed < 4000"), "switch arrived after the title timeout"
    assert p.evaluate("window.staleAtReset === false"), "old arrival survived the reset"
    assert not p.locator("dialog.world-arrival,#opening-title,.launch-seam").count(), "old arrival is still visible"
    assert first == s.journal(a) and second == s.journal(b)
    p.close()
    print(width, "arrival dismissed, no navigation or writes", flush=True)


def main():
    assert __debug__
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin", required=True, type=Path)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--width", nargs="+", type=int, default=[390, 768, 1440])
    args = parser.parse_args()
    args.bin = args.bin.resolve(strict=True)
    args.root = args.root.resolve(strict=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"), headless=True)
        for width in args.width:
            with desktop(args) as s:
                test(s, browser, width)
        browser.close()


if __name__ == "__main__":
    main()
