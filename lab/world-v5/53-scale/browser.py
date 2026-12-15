"""Optional desktop browser check. Uses a fresh Chromium context, never a browser profile."""
from collections import Counter
import os
from playwright.sync_api import sync_playwright, expect


def check_ui(base, residents):
    errors = []
    counts = Counter(p["name"] for p in residents)
    names = [[p["name"], p["id"]] for p in reversed(residents) if counts[p["name"]] == 1][:20]
    if len(names) < 20:
        raise RuntimeError("not enough unique search targets")
    with sync_playwright() as api:
        browser = api.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        page = browser.new_page(viewport={"width": 1400, "height": 900}, reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/")
                   else route.abort())
        page.goto(base + "/menu/#new")
        count = page.locator("#nw-n")
        expect(count).to_have_attribute("max", "1000")
        for n in [4, 5, 150, 151, 500, 1000, 1001, 3000]:
            count.fill(str(n))
            expect(count).to_have_attribute("aria-invalid", str(not 5 <= n <= 1000).lower())
        page.goto(base + "/#/people")
        page.locator("#pp-tbl .name-cell b").first.wait_for()
        # Timestamp the input through the next rendered filtered table. A stale
        # row (or an already-visible target) cannot satisfy the update predicate.
        samples = []
        for name in names:
            samples.append(page.evaluate("""async ([name, id]) => {
              const input = document.querySelector('#pp-q');
              const rows = document.querySelector('#pp-body');
              const changed = new Promise((resolve, reject) => {
                const timer = setTimeout(() => {o.disconnect(); reject(Error('search timeout: '+name+' matches: '+document.querySelector('#pp-sub').textContent+' at '+location.hash));}, 5000);
                const o = new MutationObserver(() => {
                  if (!document.querySelector('#pp-sub').textContent.includes('Найдено')) return;
                  if (![...rows.querySelectorAll('.name-cell b')].some(b => b.textContent === name)) return;
                  clearTimeout(timer);
                  o.disconnect();
                  requestAnimationFrame(() => requestAnimationFrame(resolve));
                });
                o.observe(rows, {childList:true, subtree:true});
              });
              const start = performance.now();
              input.value = name + ' ' + id;
              input.dispatchEvent(new Event('input', {bubbles:true}));
              await changed;
              return Math.round(1000 * (performance.now() - start));
            }""", name))
        browser.close()
    if errors:
        raise RuntimeError(errors)
    return samples
