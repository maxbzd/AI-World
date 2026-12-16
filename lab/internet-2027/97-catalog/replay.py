"""Run against actual R6 executables; use only disposable synthesized databases."""
import argparse
from hashlib import sha256, file_digest
import json
import os
from pathlib import Path
from contextlib import closing
import sqlite3
import statistics
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
FOUNDER = 1
TITLE = "Соседи: карта мастерских"
RECIPE = ("--catalog", "empty", "--founder", str(FOUNDER), "--first-app", TITLE)


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def invoke(bin_path, *args, failure=False):
    with tempfile.TemporaryFile() as log:
        start = time.perf_counter()
        child = subprocess.Popen([bin_path, *args], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        if hasattr(os, "wait4"):
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            rss = usage.ru_maxrss
        else:
            child.wait()
            rss = None
        duration = time.perf_counter() - start
        log.seek(0)
        out = log.read().decode()
    check((child.returncode == 0) != failure and child.returncode >= 0, (args, out[-800:]))
    return out, round(duration, 4), rss


def snapshot(db):
    with closing(sqlite3.connect(db)) as conn:
        out = sha256()
        events = 0
        counters = {"meet_actions_with_relation": 0, "deaths": 0, "reflections": 0}
        start = []
        months = []
        for row in conn.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"):
            seq, t, kind, subject, payload = row
            events += 1
            out.update(json.dumps(row, ensure_ascii=False).encode())
            if kind == "reflected":
                counters["reflections"] += 1
            if kind == "died":
                counters["deaths"] += 1
            if kind == "action_resolved":
                for action in json.loads(payload)["actions"]:
                    if action["ok"] and action["primitive"]["kind"] == "meet" and any(
                        effect["type"] == "relation" for _, effect in action["effects"]
                    ):
                        counters["meet_actions_with_relation"] += 1
            if subject == FOUNDER and kind == "action_resolved":
                for action in json.loads(payload)["actions"]:
                    for owner, effect in action["effects"]:
                        if (effect["type"] == "start_work" and effect["work"]["kind"] == "app"
                                and effect["work"]["title"] == TITLE):
                            check(owner == FOUNDER and action["ok"], "wrong owner or failure")
                            check(action["minutes"] == 240 and action["price"] is None, action)
                            check(not any(e["type"] == "cash" for _, e in action["effects"]),
                                  "unexpected direct charge")
                            start.append([seq, t, effect["work"]["id"]])
            if subject == FOUNDER and kind == "work_monthly":
                item = json.loads(payload)
                if start and item["work"] == start[0][-1]:
                    months.append([seq, t, item["finished_quality"], item["income_minor"]])
        return {
            "journal_sha": out.hexdigest(), "events": events,
            "now": int(conn.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0]),
            "llm_rows": conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0],
            **counters, "start": start, "monthly": months,
        }


def inspect(candidate, db, world, *extra):
    before = snapshot(db)
    raw, _, _ = invoke(candidate, "catalog", "--db", db, "--world-id", world, *extra)
    check(before == snapshot(db), "observer wrote events or invoked a model")
    data = json.loads(raw)
    shelf = data["shelf"]
    check(shelf["world_id"] == world and not shelf["apps"] and shelf["simulation"], shelf)
    check(shelf["revision"] == before["events"] and shelf["now_minute"] == before["now"], shelf)
    return data


def probe(candidate, directory, seed):
    for mode, count in [("modern", 79), ("calendar", 6), ("empty", 0)]:
        db = directory / (mode + ".db")
        invoke(candidate, "new", "--db", db, "--seed", str(seed), "--residents", "12", "--catalog", mode)
        view = inspect(candidate, db, mode, "--lang", "uk")
        plan = view["developer_only"]
        check(len(plan) == 79 and sum(r["eligibility"] == "candidate" for r in plan) == count, mode)
        check(view["shelf"]["mode"] == mode and view["shelf"]["language"] == "uk", mode)
        if mode == "modern":
            for query, key in [("Twitter", "x"), ("X", "x"), ("YouTube Shorts", "youtube")]:
                p = inspect(candidate, db, mode, "--query", query)["developer_only"]
                check(len(p) == 1 and p[0]["service_key"] == key, query)
            check(not inspect(candidate, db, mode, "--query", "Х")["developer_only"], "homoglyph")
            with closing(sqlite3.connect(db)) as c, c:
                c.execute("UPDATE meta SET value='bad' WHERE key='net97_catalog'")
            before = snapshot(db)
            invoke(candidate, "catalog", "--db", db, "--world-id", mode, failure=True)
            check(before == snapshot(db), "corrupt copy changed")
    db = directory / "invalid.db"
    invoke(candidate, "new", "--db", db, *RECIPE[:-1], "  ", failure=True)
    check(not db.exists(), "invalid recipe created a world")


def trial(candidate, base, root, seed):
    variants = {}
    labels = ["baseline", "off", "same", "modern", "calendar", "empty", "start", "restart"]
    if seed % 2 == 0:
        labels.reverse()
    for label in labels:
        db = root / (label + ".db")
        tool = base if label == "baseline" else candidate
        recipe = RECIPE if label in ("start", "restart") else ()
        flags = ("--catalog", label) if label in ("modern", "calendar", "empty") else ()
        create = ("new", "--db", db, "--seed", str(seed), "--residents", "12", *recipe, *flags)
        invoke(tool, *create)
        before = snapshot(db)
        if recipe:
            check(before["start"] == [[14, 0, 1]], before)
            invoke(tool, *create, failure=True)
            check(before == snapshot(db), "repeat changed original")
            view = inspect(tool, db, label)
            check(view["works"]["in_progress"] == 1, "missing work")
        parts = [3, 4] if label == "restart" else [7]
        elapsed, rss = [], []
        for months in parts:
            _, duration, peak = invoke(tool, "run", "--db", db, "--months", str(months), "--parallel", "0")
            elapsed.append(duration)
            if peak is not None:
                rss.append(peak)
            if recipe:
                inspect(tool, db, label)
        after = snapshot(db)
        if label == "baseline":
            copy = root / "old-copy.db"
            # Never copy the main file alone: committed pages can still be in WAL.
            with closing(sqlite3.connect(db)) as src, closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
            check(after == snapshot(copy), "incomplete database copy")
            check(inspect(candidate, copy, "copied")["shelf"]["mode"] == "off", "silent activation")
            check(after == snapshot(copy), "old replay changed")
        if recipe:
            view = inspect(candidate, db, label)
            check(view["works"]["published_not_necessarily_live"] == 1, view["works"])
            check(len(after["start"]) == 1 and len(after["monthly"]) >= 6, after)
            check([n for n, m in enumerate(after["monthly"], 1) if m[2] is not None] == [6],
                  after["monthly"])
        variants[label] = dict(simulation_s=round(sum(elapsed), 4), peak_rss=max(rss, default=None), **after)
    check(len({variants[key]["journal_sha"] for key in
               ("baseline", "off", "same", "empty", "calendar", "modern")}) == 1,
          "baseline/off/repeat/activation divergence")
    check(variants["start"]["journal_sha"] == variants["restart"]["journal_sha"],
          "interrupted play diverged")
    check(len({v["now"] for v in variants.values()}) == 1, "world clocks differ")
    return {"seed": seed, "runs": variants}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("base", type=Path)
    parser.add_argument("--holdout", action="store_true")
    cfg = parser.parse_args()
    candidate, base = cfg.candidate.resolve(), cfg.base.resolve()
    with candidate.open("rb") as c, base.open("rb") as b:
        check(candidate != base and file_digest(c, "sha256").digest() != file_digest(b, "sha256").digest(),
              "supply a separate clean baseline executable")
    seeds = range(97501, 97505) if cfg.holdout else range(97001, 97004)
    with tempfile.TemporaryDirectory() as tmp:
        probe(candidate, Path(tmp), seeds[0])
    records = []
    for seed in seeds:
        with tempfile.TemporaryDirectory() as tmp:
            records.append(trial(candidate, base, Path(tmp), seed))
            print(json.dumps(records[-1], ensure_ascii=False), flush=True)
    print(json.dumps({"median_s": {
        label: statistics.median(r["runs"][label]["simulation_s"] for r in records)
        for label in records[0]["runs"]}}))


if __name__ == "__main__":
    main()
