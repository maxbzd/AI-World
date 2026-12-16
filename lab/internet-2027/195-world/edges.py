"""Adversarial timing in isolated Linux Desktop; delays only real local responses."""
import argparse
import json
import os
import sqlite3
import urllib.error
from contextlib import closing
from pathlib import Path

from playwright.sync_api import sync_playwright

from check import ROOT, cards, desktop, dossier, feed, ready


def hold(page, glob):
    saved = []

    def intercept(route):
        real = route.fetch()
        assert real.ok, real.status
        saved.append((route, real))

    page.route(glob, intercept, times=1)
    return saved


def wait_held(p, saved):
    for _ in range(180):
        if saved:
            return
        p.wait_for_timeout(40)
    raise AssertionError("Did not receive an actual delayed response")


def release(saved):
    assert len(saved) == 1
    route, real = saved[0]
    route.fulfill(response=real)


def reject_old_write(s, token):
    try:
        s.call("/api/run", {"days": 1}, {"X-AIWorld-View": token})
    except urllib.error.HTTPError as e:
        assert e.code == 412, e
    else:
        raise AssertionError("A stale control was able to advance the current world")


def db_copy(source, dest):
    # Both arguments are generated inside this run's private test directory.
    assert source.resolve(strict=True) == source and dest.resolve() == dest
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(dest)) as dst:
            src.backup(dst)


def closed(p):
    p.wait_for_function("""() => !__aiw.R.world.value && !document.querySelector(
      '.sx-post,.rh-main,.drawer.open,.gw-back,.gw-review,dialog.sx-source,dialog.resident-phone')
      && !document.querySelector('#tb-sub').innerText && !document.querySelector('#sb-ver').textContent""")
    assert p.evaluate("""async()=>{
      const { SX } = await import('/app/core/social.js');
      const { R, eventsBuf, state } = await import('/app/core/store.js');
      return !SX.posts.size && !SX.seen.size && !SX.msgs.length && !SX.monthly.size &&
         !eventsBuf.seen.size && !state.lastSeq && !state.headSeq && !state.run.active &&
         Object.values(R).every(r=>!r.value);
    }""")


def test(s, browser, seed, width):
    a = s.create(seed, {"days": 10})
    a0 = s.call("/api/world")
    b = s.create(seed + 1000)
    b0 = s.call("/api/world")
    paused_a, paused_b = s.journal(a), s.journal(b)
    db = s.data / "worlds" / a / "world.db"
    backup = s.data / "earlier.db"
    db_copy(db, backup)
    p = s.page(browser, width)
    p.add_init_script("""window.channels=[];
      window.WebSocket=class extends WebSocket {
        constructor(...args) { super(...args); channels.push(this); }
      };
      new MutationObserver(()=>{
        if(document.body?.textContent?.includes('Читаем историю')) window.sawLoading=true;
      }).observe(document,{childList:true,subtree:true});
    """)

    # №99: history request fails on an empty world. Retry after switching saves.
    def failed(route):
        p.wait_for_timeout(100)
        route.fulfill(status=503, json={"error": "temporary test outage"})

    p.route("**/api/events?*", failed)
    p.goto(s.base + "/#/people")
    p.evaluate("window.sameDocument = true")
    p.locator('[data-page="social"]:visible').first.press("Enter")
    retry = p.locator("[data-retry-history]")
    retry.wait_for()
    assert not cards(p) and p.evaluate("window.sawLoading")
    retry_handle = retry.element_handle()
    p.unroute("**/api/events?*", failed)
    s.open(a)
    retry_handle.evaluate("b=>b.click()")
    ready(p, a)
    rows = cards(p)
    assert rows and all(row[2] == {r["id"]: r["name"] for r in a0["residents"]}[row[1]] for row in rows)
    author = rows[0][1]
    name_b = next(r["name"] for r in b0["residents"] if r["id"] == author)
    assert rows[0][2] != name_b
    assert dossier(p) == rows[0][2]
    p.locator('[data-tab="observe"]').click()
    watch = p.locator('[data-act="watch"]').first.element_handle()
    button = p.locator(".sx-post .who button").first.element_handle()
    old_day = p.locator("[data-run=day]:visible").first.element_handle()
    old_god = p.locator("#god").element_handle()
    p.wait_for_function("channels.at(-1).readyState===1")
    p.evaluate("""() => {
      const old = channels.at(-1);
      window.pushOld = old.onmessage.bind(old);
      window.closeOld = old.onclose.bind(old);
    }""")
    token_a = s.call("/app/api/ping")["view"]["token"]

    # Keep the old drawer in history, plus two real in-flight requests.
    p.evaluate("() => __aiw.go('social')")
    p.wait_for_selector(".drawer.open", state="detached")
    late_profile = hold(p, "**/api/resident/*")
    p.evaluate("n=>__aiw.openResident(n)", author)
    wait_held(p, late_profile)
    late_world = hold(p, "**/api/world")
    p.evaluate("() => { window.oldLoad=__aiw.R.world.load(); }")
    wait_held(p, late_world)
    # Another tab blocks just the history read, not its change detector.
    q = s.page(browser, width)
    late_history = []

    def hold_history(route):
        if route.request.url.endswith("limit=1"):
            return route.fallback()
        real = route.fetch()
        assert real.ok and real.json()["events"]
        late_history.append((route, real))

    q.route("**/api/events?*", hold_history)
    q.goto(s.base + "/#/social")
    q.evaluate("window.sameDocument = true")
    q.wait_for_selector("#sx-confirmed")
    for _ in range(150):
        if len(late_history) >= 2:
            break
        q.wait_for_timeout(40)
    q.unroute("**/api/events?*", hold_history)
    assert len(late_history) == 2, "need both boot and Social event responses"

    loading = hold(p, "**/api/world")
    s.open(b)
    wait_held(p, loading)
    p.wait_for_function("!__aiw.R.world.value && !document.querySelector('.sx-post,.drawer.open,.rh-main')")
    assert not p.evaluate("__aiw.route.r || __aiw.route.c || __aiw.route.params.a")
    release(loading)
    ready(p, b)
    ready(q, b)
    assert not cards(p) and not cards(q)
    p.get_by_text("В ленте пока нет публикаций", exact=True).first.wait_for()
    button.evaluate("b=>b.click()")
    watch.evaluate("b=>b.click()")
    for stale in (old_day, old_god):
        assert not stale.evaluate("b=>b.isConnected"), "old toolbar control still attached"
        stale.evaluate("b=>b.click()")
    assert not p.locator(".gw-back").count()
    reject_old_write(s, token_a)
    # A popstate to an earlier A entry must not reopen A's ID under B.
    with p.expect_event("framenavigated"):
        p.evaluate("history.back()")
    assert not p.evaluate("__aiw.route.r || __aiw.route.c || __aiw.route.params.a")
    assert not p.locator(".drawer.open").count()
    # Same numeric ID: neither a matching old cache version nor the stale reply
    # is allowed to fill B's waiting drawer.
    new_profile = hold(p, "**/api/resident/*")
    p.evaluate("n=>__aiw.openResident(n)", author)
    wait_held(p, new_profile)
    assert p.inner_text(".rh-main h2") == name_b and not p.locator(".dr-tabs").count()
    release(late_profile)
    p.wait_for_timeout(150)
    assert p.inner_text(".rh-main h2") == name_b and not p.locator(".dr-tabs").count()
    release(new_profile)
    p.wait_for_selector(".dr-tabs")
    assert p.inner_text(".rh-main h2") == name_b
    p.keyboard.press("Escape")
    p.wait_for_selector(".drawer.open", state="detached")
    for held in late_history:
        release([held])
    q.wait_for_timeout(550)
    assert not cards(p) and not cards(q)
    assert not q.evaluate("async()=> (await import('/app/core/social.js')).SX.posts.size")
    assert s.journal(a) == paused_a and s.journal(b) == paused_b
    assert s.call("/api/world")["digest"] == b0["digest"]
    q.close()

    # A → B → A: change A by one actual user action before releasing the old A response.
    s.open(a)
    ready(p, a)
    assert cards(p) == rows
    reject_old_write(s, token_a)
    assert s.call("/api/world")["digest"] == a0["digest"]
    p.wait_for_function("channels.at(-1).readyState===1")
    with p.expect_response("**/api/run") as run:
        p.locator("[data-run=day]:visible").first.press("Enter")
    assert run.value.ok and s.errors == ["POST /api/run"], s.errors
    s.errors.clear()
    a1 = s.call("/api/world")
    assert a1["digest"] != a0["digest"] and s.journal(a) != paused_a
    p.wait_for_function("d=>__aiw.R.world.value.digest===d && !__aiw.state.run.active", arg=a1["digest"])
    p.wait_for_timeout(750)
    after_day = cards(p)
    current = s.page(browser, width)
    feed(current, s, a)
    assert after_day == cards(current)
    current.close()
    release(late_world)
    assert p.evaluate("async()=>await window.oldLoad===null")
    p.evaluate("""old=>{
      pushOld({data:JSON.stringify({type:'state',world:old})});
      pushOld({data:JSON.stringify({type:'run_started'})});
      closeOld();
    }""", b0)
    p.wait_for_timeout(600)
    assert p.evaluate("__aiw.R.world.value.digest") == a1["digest"]
    assert p.evaluate("!__aiw.state.run.active && __aiw.state.conn==='on'")
    assert cards(p) == after_day
    assert dossier(p) == after_day[0][2]
    p.locator('[data-act="god"]').first.click()
    p.wait_for_selector(".gw-back[open]")

    # Actual SQLite restoration under the same path. Never touch a user save.
    token = s.call("/app/api/ping")["view"]["token"]
    s.call("/app/api/world/close", {})
    closed(p)
    db_copy(backup, db)
    failures = []

    def absent(route):
        failures.append(route.request.url)
        route.fulfill(status=404, json={"error": "missing fixture"})

    p.route("**/api/world", absent)
    s.open(a)
    p.wait_for_event("response", predicate=lambda r: r.status == 404 and r.url.endswith("/api/world"))
    p.wait_for_timeout(200)
    closed(p)
    p.unroute("**/api/world", absent)
    ready(p, a)
    assert cards(p) == rows and failures
    reject_old_write(s, token)
    p.route("**/api/resident/*", absent)
    p.locator(".sx-post .who button").first.press("Enter")
    p.get_by_text("Житель не найден.", exact=True).first.wait_for()
    assert not p.locator(".rh-main h2,[data-act=watch]").count()
    p.unroute("**/api/resident/*", absent)
    p.keyboard.press("Escape")
    p.wait_for_selector(".drawer.open", state="detached")
    assert dossier(p) == rows[0][2]

    # No URL or ID change, no intermediate 'closed' poll required.
    old = s.call("/app/api/ping")["view"]["token"]
    s.open(a)
    p.wait_for_function("old=>history.state.aiwView && history.state.aiwView!==old", arg=old)
    ready(p, a)
    assert not p.locator(".drawer.open,.rh-main").count() and cards(p) == rows
    reject_old_write(s, old)
    assert s.call("/api/world")["digest"] == a0["digest"]
    assert s.journal(a) == paused_a and s.journal(b) == paused_b
    p.close()
    print(json.dumps(dict(seed=seed, empty=seed+1000, width=width, rows=len(rows),
                          earlier=a0["digest"], advanced=a1["digest"], restored=a0["digest"],
                          old_writes_rejected=4, old_responses_released=4, user_runs=1)), flush=True)


def main():
    assert __debug__
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin", required=True, type=Path)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--width", type=int, nargs="+", default=[390, 768, 1440])
    parser.add_argument("--seed", type=int, default=90901)
    args = parser.parse_args()
    args.root = args.root.resolve(strict=True)
    args.bin = args.bin.resolve(strict=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"), headless=True)
        for width in args.width:
            with desktop(args) as s:
                test(s, browser, args.seed, width)
        browser.close()


if __name__ == "__main__":
    main()
