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
        # Wait for the actual filtered count to be assigned, *then* two
        # frames. The virtual table may omit the target on this screen.
        def sample(name, person, disambiguate):
            return page.evaluate("""async ([name, id, extra]) => {
              const input = document.querySelector('#pp-q');
              const rows = document.querySelector('#pp-body');
              const sub = document.querySelector('#pp-sub');
              const query = extra ? name + ' ' + id : name;
              const changed = new Promise((resolve, reject) => {
                const timer = setTimeout(() => {
                    observer.disconnect();
                    reject(Error('search timeout for ID ' + id + ': ' + sub.textContent));
                }, 5000);
                const observer = new MutationObserver(() => {
                  if (input.value !== query || !sub.textContent.includes('Найдено')) return;
                  clearTimeout(timer);
                  observer.disconnect();
                  requestAnimationFrame(() => requestAnimationFrame(resolve));
                });
                observer.observe(sub, {childList:true});
              });
              const start = performance.now();
              input.value = query;
              input.dispatchEvent(new Event('input', {bubbles:true}));
              await changed;
              const us = Math.round(1000 * (performance.now() - start));
              const present = [...rows.querySelectorAll('.name-cell b')].some(b => b.textContent === name);
              return [us, present];
            }""", [name, person, disambiguate])

        samples, plain, missing = [], [], []
        for name, person in names:
            us, present = sample(name, person, False)
            plain.append(us)
            if not present:
                missing.append(person)
            us, present = sample(name, person, True)
            if not present:
                raise RuntimeError(f"target absent after name + ID: {person}")
            samples.append(us)
        browser.close()
    if errors:
        raise RuntimeError(errors)
    return dict(search_us=samples, plain_us=plain, missing_plain=missing)
