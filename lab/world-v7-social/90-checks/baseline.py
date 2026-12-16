"""One isolated desktop per trajectory; bench excludes browser and creation."""
import math
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from desktop import Desktop, require
from journal import digest
from observe import View


def browser_checks(binary, block, out):
    from playwright.sync_api import sync_playwright
    result = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=os.environ.get("CHROMIUM"),
                                     args=["--disable-dev-shm-usage"])
        result["chromium"] = browser.version
        try:
            for mode in ("OFF", "C"):
                with TemporaryDirectory() as path:
                    d = Desktop(binary, Path(path), mode)
                    with d.start():
                        screen = out / mode
                        screen.mkdir()
                        view = View(browser, d, screen, 1440)
                        world = view.create(block)
                        writes = [(method, endpoint.replace(world, "WORLD")) for method, endpoint in view.writes]
                        result[mode] = view.inspect(world, block, mode)
                        result[mode]["create_client_requests"] = writes
                        result[mode]["version"] = d.version
                        view.page.close()
                    # OFF save loaded by a new process with the experiment enabled.
                    d.social = "C"
                    with d.start():
                        d.call("/app/api/worlds/"+world+"/open", {})
                        view = View(browser, d, None, 1440)
                        again = view.inspect(world, block, mode)
                        keys = ("digest", "journal_sha256", "head", "chain", "posts", "follows", "post_follows")
                        require(all(again[k] == result[mode][k] for k in keys), "restart changed evidence")
                        result[mode]["reopened_under_C"] = {k: again[k] for k in ("digest", "head", "journal_sha256")}
                        if mode == "C":
                            view.out = screen
                            result["switch"] = view.switch(world, block+1)
                        view.page.close()
                    if mode == "C":
                        with d.start(interrupt=True):
                            d.call("/app/api/worlds/"+world+"/open", {})
                            require(d.call("/api/world")["digest"] == again["digest"], "before interruption")
                        with d.start():
                            d.call("/app/api/worlds/"+world+"/open", {})
                            require(d.call("/api/world")["digest"] == again["digest"]
                                    and digest(list(d.events(world))) == again["journal_sha256"], "after interruption")
                            result["replay"] = d.check_damaged_copy(world, again["chain"]["readers"][0]["seq"])
                            require(digest(list(d.events(world))) == again["journal_sha256"], "original changed")
        finally:
            browser.close()
    return result


def timed(d, path, body=None):
    before = perf_counter_ns()
    value = d.call(path, body)
    return value, round((perf_counter_ns()-before)/1e6, 3)


def measure(binary, block):
    rows = []
    for count in (150, 1000):
        for i in range(3):
            seed = block+10+i
            pair = {}
            for mode in (("OFF", "C") if i % 2 == 0 else ("C", "OFF")):
                with TemporaryDirectory() as path, Desktop(binary, Path(path), mode).start() as d:
                    world = d.call("/app/api/worlds", dict(name="Замер", residents=count, seed=seed))["id"]
                    initial = d.call("/api/world")
                    require(initial["seed"] == seed and len(initial["residents"]) == count
                            and initial["world_id"] == world, "bench population")
                    pair[mode] = initial["digest"]
                    run, ms = timed(d, "/api/run", dict(days=14))
                    require(run["from"] == "2019-01-01" and run["to"] == "2019-01-15", "bench interval")
                    reads = [timed(d, "/api/resident/1") for _ in range(11)]
                    hero, first_ms = reads[0]
                    require(hero["id"] == 1 and all(h == hero for h, _ in reads), "unstable profile")
                    after = d.call("/api/world")
                    require(after["now_minutes"] == 14*1440 and after["world_id"] == world, "bench world")
                    by_id = {r["id"]: r for r in after["residents"]}
                    require(hero["social"]["followers"] == by_id[1]["followers"], "profile diverged")
                    origins = d.count_origins(world)
                    require((origins > 0) == (mode == "C"), "bench mode has no support in journal")
                    rows.append(dict(seed=seed, n=count, mode=mode, days=14, initial=initial["digest"],
                                     origins=origins,
                                     digest=after["digest"], events=run["stats"]["events"], run_ms=ms,
                                     dossier_first_ms=first_ms, dossier_warm_ms=[m for _, m in reads[1:]]))
                    print(seed, count, mode, ms, flush=True)
            require(pair["OFF"] == pair["C"], "different starts in paired benchmark")
    summary = []
    for count in (150, 1000):
        for mode in ("OFF", "C"):
            group = [r for r in rows if r["n"] == count and r["mode"] == mode]
            times = sorted(t for r in group for t in r["dossier_warm_ms"])
            summary.append(dict(n=count, mode=mode, run_ms=median(r["run_ms"] for r in group),
                                first_ms=median(r["dossier_first_ms"] for r in group),
                                warm_ms=round(median(times), 4), p95_ms=times[math.ceil(.95*len(times))-1]))
    return dict(summary=summary, observations=rows)
