"""Fresh MockMind worlds only. Run from the repository root; no existing saves or API keys."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from statistics import median
import subprocess as sp
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

BIN = Path(os.getenv("CARGO_TARGET_DIR", "target")) / "release"
EPOCH = datetime(2019, 1, 1)


def date(t):
    return (EPOCH + timedelta(minutes=t)).strftime("%Y-%m-%d %H:%M")


def get(url):
    with urlopen(url, timeout=20) as r:
        return json.load(r)


@contextmanager
def serve(db):
    proc = sp.Popen([BIN / "aiworld-server", "--db", db, "--port", "0"],
                    stdout=sp.PIPE, text=True)
    try:
        url = proc.stdout.readline().split()[-1]
        assert url.startswith("http://127.0.0.1:")
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def evidence(db, days):
    """Independent oracle on unmodified CLI logs. No scoring or API data."""
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as sql:
        now = int(sql.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
        start = max(0, now // 1440 - days + 1) * 1440
        events = list(sql.execute("SELECT seq,t,payload FROM events WHERE t<=? ORDER BY seq", (now,)))
    names, prior, pilot = {}, {}, {}
    facts = defaultdict(dict)
    reach = defaultdict(lambda: defaultdict(set))
    skills = defaultdict(dict)
    for seq, t, raw in events:
        e = json.loads(raw)

        def add(key, fact, product=None, number=seq, when=t):
            facts[key][(number, fact, product)] = when

        if e["type"] == "business_monthly":
            key = ("firm", e["id"])
            value = e["profit_minor"]
            if t >= start and key in prior and prior[key][0] * value < 0:
                n, at = prior[key][1:]
                add(key, "prior_profit" if value < 0 else "prior_loss", None, n, at)
                add(key, "loss" if value < 0 else "profit")
                reach[key]["paid"].update(who for who, amount in e["wages"] if amount > 0)
            prior[key] = value, seq, t
        elif e["type"] == "business_closed" and t >= start:
            add(("firm", e["id"]), "closed")
        elif e["type"] == "effects":
            for who, change in e["effects"]:
                if change["type"] != "pilot":
                    continue
                bid, event = change["business"], change["record"]
                if event["op"] == "launch":
                    pilot[bid] = ("idea", event["terms"]["idea"])
                if t >= start and event["op"] in ("launch", "stop", "sale"):
                    add(pilot[bid], {"launch": "workshop", "stop": "stopped", "sale": "ticket"}[event["op"]])
                    if event["op"] == "sale":
                        reach[pilot[bid]]["attendees"].add(who)
        for a in e.get("actions", []):
            if not a["ok"]:
                continue
            p = a["primitive"]
            for who, change in a["effects"]:
                what = change["type"]
                if what == "found_business":
                    key = ("firm", change["id"])
                    names[key] = change["name"], seq
                    if t >= start:
                        add(key, "opened")
                if what == "initiative" and "Save" in change["record"]:
                    card = change["record"]["Save"]["card"]
                    if card["stage"] == "published":
                        key = ("idea", card["id"])
                        names[key] = card["title"], seq
                        if t >= start:
                            add(key, "published")
                if t < start:
                    continue
                if what == "initiative" and "Use" in change["record"]:
                    key = ("idea", change["record"]["Use"]["id"])
                    add(key, "adopted")
                    reach[key]["adopters"].add(who)
                    for rid, d in a["effects"]:
                        if rid == who and d["type"] == "life" and d["record"].get("change") == "session":
                            entry = d["record"]["entry"]
                            if entry["activity"] == "experience" and entry["at"] == t:
                                skills[key][who] = entry["change"]
                elif what == "discovery":
                    action = p["action"]
                    add(("idea", action["id"]), {"review": "reviewed", "register": "registered",
                                                 "withdraw": "withdrawn"}[action["op"]])
                elif what == "close_biz":
                    add(("firm", change["id"]), "closed")
                elif what == "funding_ask" and p["kind"] == "seek_funding" and change["amount_minor"] > 0:
                    add(("firm", change["id"]), "offer")
                elif what == "add_product" and p["kind"] == "add_product":
                    add(("firm", change["business"]), "product", change["id"])
                elif what == "set_price":
                    add(("firm", change["business"]), "price", change["product"])
                elif what == "sale" and p["kind"] == "buy":
                    key = ("firm", change["business"])
                    reach[key]["buyers"].add(who)
                    add(key, "purchase")
    eligible = {key: v for key, v in facts.items() if any(k != "purchase" for _, k, _ in v)}
    return start, now, eligible, reach, names, skills


def audit(db, data, news, days):
    start, now, eligible, reach, names, skills = evidence(db, days)
    assert (data["start"], data["end"], data["days"]) == (date(start), date(now), days)
    a = [x for x in news["items"]
         if x["importance"] >= 3 and date(start)[:10] <= x["date"] <= date(now)[:10]]
    b = sorted(eligible, key=lambda k: max((t, n) for (n, _, _), t in eligible[k].items()), reverse=True)[:5]
    c = [(v["kind"], v["id"]) for v in data["cards"]]
    assert len(c) == len(set(c)) == min(5, len(eligible))
    used = {k for k in eligible if reach[k]["adopters"]}
    changes = {k for k in eligible if any(f in ("profit", "loss", "withdrawn", "stopped", "closed", "ticket")
                                       for _, f, _ in eligible[k])}
    # A is a headline list, not a set of objects. Match source row numbers only.
    rows_a = [int(x["id"].split("-")[0]) for x in a]

    def compare(target):
        a_hit = {k for k in target if any(n in rows_a and f in ("adopted", "profit", "loss", "withdrawn", "stopped", "closed", "ticket")
                                         for n, f, _ in eligible[k])}
        return {"eligible": len(target), "hits_A_B_C": [len(a_hit), len(target & set(b)), len(target & set(c))],
                "missed_C": sorted(target - set(c))}

    for key, card in zip(c, data["cards"]):
        assert card["title"] == names[key][0]
        actual = {(int(s["seq"]), s["fact"], s["product"]): s["date"] for s in card["sources"]}
        assert len(actual) == len(card["sources"])
        assert actual == {s: date(t) for s, t in eligible[key].items()}, (actual, eligible[key])
        for group in ("adopters", "attendees", "buyers", "paid"):
            assert card[group] == len(reach[key][group]), (key, group)
        values = skills[key].values()
        if len(values) >= 3:
            assert card["skill"] == {"up": sum(v > 0 for v in values), "down": sum(v < 0 for v in values),
                                     "measured": len(values)}
        else:
            assert card.get("skill") is None
    repeated = sum(n - 1 for n in Counter(rows_a).values())
    return {"days": days, "candidates": len(eligible), "A": len(a), "A_repeat_row": repeated,
            "A_weddings": sum(x["kind"] == "love" and x["icon"] == "💍" for x in a),
            "B": b, "C": c, "adoption": compare(used), "result_or_reversal": compare(changes),
            "verified_links": sum(len(v["sources"]) for v in data["cards"]),
            "title_rows": [names[k][1] for k in c]}


def measure(url):
    get(url)
    durations = []
    for _ in range(7):
        start = time.perf_counter()
        result = get(url)
        durations.append((time.perf_counter() - start) * 1000)
    return result, round(median(durations), 2)


def browser_checks(browser, url, weekly, monthly, shot):
    page = browser.new_page(viewport={"width": 1366, "height": 1000}, reduced_motion="reduce", locale="ru-RU")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(45000)
    find = page.locator
    try:
        page.goto(url, wait_until='domcontentloaded', timeout=60000)
        find("#play-tabs [data-page=news]").click()
        find('#nw-imp [data-v="3"]').click()
        find("#nw-q").fill("печать")
        find("#nw-digest").click()
        find(".nw-edition").wait_for()
        assert "неделю" in find(".nw-edition").inner_text()
        assert find("[data-story]").count() == len(weekly["cards"])
        trace = []
        for i, card in enumerate(weekly["cards"]):
            article = find("[data-story]").nth(i)
            assert article.locator("h3").inner_text() == card["title"]
            article.locator("summary").click()
            assert article.locator("li").count() == len(card["sources"])
            for j, s in enumerate(card["sources"]):
                assert article.locator("li small").nth(j).inner_text() == "№" + s["seq"]
            trace.append({"heading": article.locator(".nw-kicker").inner_text(),
                          "copy": article.locator("p").inner_text(), **card})
            article.locator("summary").click()
        if trace:
            find("article summary").first.click()
        else:
            assert "Спокойный выпуск" in find(".empty").inner_text()
        # Keep even the fifth card in view when the first evidence list is open.
        if len(trace) >= 4:
            page.set_viewport_size({"width": 1366, "height": 1400})
        page.evaluate("document.fonts.ready")
        find("#view").evaluate("(v) => v.scrollTo(0, 0)")
        page.mouse.move(0, 0)
        page.screenshot(path=shot, quality=84)
        find("#days-30").click()
        find(".nw-edition").wait_for()
        assert "месяц" in find(".nw-edition").inner_text()
        assert find("[data-story]").count() == len(monthly["cards"])
        for width in (390, 1366, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            assert find("#nw-feed").evaluate("""el =>
                el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth + 1 &&
                [...el.querySelectorAll('p')].every(p=>parseFloat(getComputedStyle(p).fontSize)>=15)""")
        find("#nw-news").click()
        assert find("#nw-q").input_value() == "печать"
        assert find("#nw-imp .on").inner_text() == "Главные"
        find("#nw-live").click()
        find("#nw-think").wait_for()
        # Inject one HTTP failure before a real retry, without changing SQLite.
        page.route("**/api/news/digest?days=30", lambda r: r.fulfill(status=503, body="{}"), times=1)
        find("#nw-digest").click()
        find("#nw-retry").wait_for()
        assert not find(".empty").count() and not find(".nw-story").count()
        find("#nw-retry").click()
        find(".nw-edition").wait_for()
        assert "месяц" in find(".nw-edition").inner_text()
        # A late week must never replace a new month. Release the real request
        # only after the month has already rendered.
        held = []
        page.route("**/api/news/digest?days=7", lambda r: held.append(r), times=1)
        with page.expect_request("**/api/news/digest?days=7"):
            find("#days-7").click()
        find("#days-30").click()
        find(".nw-edition").wait_for()
        with page.expect_response("**/api/news/digest?days=7"):
            held[0].continue_()
        page.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        assert "месяц" in find(".nw-edition").inner_text()

        # Isolated UI controls: explicitly empty report, then a damaged count.
        page.route("**/api/news/digest?days=7", lambda r: r.fulfill(json={**weekly, "cards":[]}), times=1)
        find("#days-7").click()
        find(".empty").wait_for()
        assert "Спокойный выпуск" in find(".empty").inner_text()
        if monthly["cards"]:
            corrupt = deepcopy(monthly)
            corrupt["cards"][0]["adopters"] = "broken"
            page.route("**/api/news/digest?days=30", lambda r: r.fulfill(json=corrupt), times=1)
            find("#days-30").click()
            find("#nw-retry").wait_for()
            assert not find(".nw-story").count()
            find("#nw-retry").press("Enter")
            find(".nw-edition").wait_for()
            assert find("#nw-feed").evaluate("el => document.activeElement===el")
        assert not errors, errors
        return trace
    finally:
        page.close()


def run(browser, root, seed):
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp).resolve() / "lab.db"
        for cmd, opts in [("new", ["--residents", "48", "--seed", str(seed)]),
                          ("run", ["--days", "90", "--mind", "mock"])]:
            sp.run([BIN / "aiworld", cmd, "--db", db, *opts], stdout=sp.DEVNULL, check=True)
        before = hashlib.sha256(db.read_bytes()).digest()
        with serve(db) as url:
            news, latency = measure(url + "api/news?limit=300&min=1")
            editions, checks = {}, []
            for days in (7, 30):
                data, ms = measure(url + "api/news/digest?days=" + str(days))
                editions[days] = data
                checks.append({**audit(db, data, news, days), "http_ms": ms})
            trace = browser_checks(browser, url, editions[7], editions[30], root / f"{seed}.jpg")
        with serve(db) as url:
            for days in (7, 30):
                assert get(url + "api/news/digest?days=" + str(days)) == editions[days]
        assert before == hashlib.sha256(db.read_bytes()).digest()
        return {"seed": seed, "news_http_ms": latency, "checks": checks, "weekly": trace}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--debug", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"), args=["--disable-dev-shm-usage"])
        report = {"chromium": browser.version, "runs": []}
        for seed in ([46001] if args.debug else [46101, 46102, 46103]):
            run_data = run(browser, args.out, seed)
            print(seed, run_data["checks"], flush=True)
            report["runs"].append(run_data)
        browser.close()
    (args.out / "trace.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
