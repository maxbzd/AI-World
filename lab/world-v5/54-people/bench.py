"""Paired UI measurements, from a fresh people list, using the real game and browser."""
import argparse
from math import ceil
from pathlib import Path
from statistics import median
import time

from desktop import desktop, viewer, world


ROLE = "Архивист трамвайных звуков"
QUERY = "архивиста трамвайных звуков"
CASES = [
    ("name", "Ren Endo", "Ren Endo", 138),
    ("role", QUERY, "Марта Зарічна", 137),
    ("id", "№138", "Марія Зарічна", 138),
]
# Distinct consecutive values; render even a repeated result count.
TERMS = ["а", "№138", "Киев", "инженер", "Зарічна", "архивист", "архивиста",
         QUERY, "Марія Зарічна 138", "zz-no-match", "Артем", ""] * 3


def shot(p, folder, name):
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        p.screenshot(path=folder / (name + ".jpg"), quality=83)


def settle(p):
    p.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r())))")


def measure(p, term):
    p.evaluate("""() => {
        window.searchPaint = new Promise(resolve => {
            const box = document.querySelector('#pp-sub');
            document.querySelector('#pp-q').addEventListener('input', () => {
                const start = performance.now();
                const observer = new MutationObserver(() => {
                    observer.disconnect();
                    requestAnimationFrame(() => requestAnimationFrame(() => resolve(performance.now()-start)));
                });
                observer.observe(box, {childList:true, characterData:true, subtree:true});
            }, {once:true, capture:true});
        });
    }""")
    p.fill("#pp-q", term)
    return round(p.evaluate("""Promise.race([window.searchPaint, new Promise((_,reject) =>
        setTimeout(() => reject(Error('No result paint')),4000))])"""), 1)


def path(browser, base, old, task, shots=None):
    label, query, target, number = task
    p, errors, dossiers = viewer(browser, base, 1440, old)
    assert bool(p.locator("#pp-group").count()) != old
    settle(p)
    start, actions = time.perf_counter(), 0
    if label == "role":
        p.select_option("#pp-city", "kyiv")
        p.select_option("#pp-age", "25-39")
        actions += 2
    measure(p, query)
    actions += 1
    names = p.locator(".name-cell div b").all_inner_texts()
    ready = bool(names) and names[0] == target
    if shots:
        print(label, "before" if old else "after", p.inner_text("#pp-sub"),
              "first:", names[:3], "goal visible:", target in names)
        shot(p, shots, label + ("-before" if old else "-after"))
    if not ready:
        if label == "role":
            measure(p, "")
            p.select_option("#pp-prof", ROLE)
            actions += 2
        else:
            measure(p, f"{target} {number}")
            actions += 1
    assert p.locator(".name-cell div b").first.inner_text() == target
    assert not dossiers, dossiers
    p.locator(".name-cell div b").first.click()
    p.locator("#dr-body").get_by_text(target, exact=True).first.wait_for()
    settle(p)
    elapsed = round((time.perf_counter() - start) * 1000)
    assert f"?r={number}" in p.url and [u.split("/")[-1] for u in dossiers] == [str(number)], dossiers
    assert not errors, errors
    p.close()
    return ready, actions + 1, elapsed


def paths(browser, base, cases, shots):
    for task in cases:
        times = {True: [], False: []}
        # One untimed run for captures, then five timed pairs. Alternate order.
        for run in range(6):
            for old in ([True, False] if run % 2 == 0 else [False, True]):
                ready, actions, ms = path(browser, base, old, task, shots if run == 0 else None)
                if not old:
                    assert ready, task
                if run:
                    times[old].append((ready, actions, ms))
        for old, values in times.items():
            counts = set((ok, actions) for ok, actions, _ in values)
            assert len(counts) == 1, values
            elapsed = [ms for _, _, ms in values]
            print("path", task[0], "old" if old else "new", "first/actions", counts.pop(),
                  "median, ms", median(elapsed), elapsed)


def latency(browser, base, n):
    for old in [True, False]:
        p, errors, dossiers = viewer(browser, base, 1440, old)
        assert bool(p.locator("#pp-group").count()) != old
        settle(p)
        measure(p, "kyiv")
        data = [measure(p, t) for t in TERMS]
        assert not errors and not dossiers, (errors, dossiers)
        p.close()
        print("paint", n, "old" if old else "new", "n", len(data),
              "p50/p95, ms", round(median(data), 1), sorted(data)[ceil(.95 * len(data)) - 1], data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exe")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with desktop(args.exe) as (browser, base, call):
        print("Chromium", browser.version)
        ren = world(call, 151, 53001)
        assert [x["id"] for x in ren["residents"] if x["name"] == "Ren Endo"] == [138]
        paths(browser, base, CASES[:1], args.shots)
        for n in [150, 1000]:
            w = world(call, n, custom=True)
            assert [r["id"] for r in w["residents"] if r["profession"] == ROLE] == [137, 138, 139]
            if n == 1000:
                paths(browser, base, CASES[1:], args.shots)
            latency(browser, base, n)


if __name__ == "__main__":
    main()
