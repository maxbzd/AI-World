"""Make new fictional worlds and exercise the stock CLI; no network, keys or player saves."""
import argparse
from collections import Counter
from contextlib import closing
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile

from audit import DAY, END, audit, check

ROOT = Path(__file__).resolve().parents[3]
SERIES = {"dev": range(77001, 77005), "main": range(77101, 77117),
          "owner": range(77201, 77205), "one": (77201,)}
MODES = dict(O=None, A="off", B="personal", F="fixed", G="flex")
MAXIMA = {"max_load", "peak_week", "peak_jobs"}


def save(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def execute(*args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AIWORLD_")}
    return subprocess.run(list(map(str, args)), cwd=ROOT, env=env, capture_output=True,
                          input="", text=True, encoding="utf8", check=True).stdout


def load(db, expected):
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as c:
        rows = list(c.execute("SELECT seq,t,payload FROM events ORDER BY seq"))
        now = int(c.execute("SELECT value FROM meta WHERE key='now'").fetchone()[0])
        check(now == expected and len(rows) == rows[-1][0], "wrong clock or gap")
        check(c.execute("PRAGMA integrity_check").fetchone() == ("ok",), "SQLite")
    digest = hashlib.sha256()
    for line in rows:
        digest.update(json.dumps(line).encode() + b"\n")
    return rows, digest.hexdigest()


def run(cli, mode, db, days):
    args = [] if mode is None else ["--after-work", mode]
    execute(cli, "run", "--db", db, "--days", days, "--mind", "mock", "--parallel", 0, *args)


def report(cli, db):
    text = execute(cli, "report", "--db", db, "--sample", 0)
    return re.search(r"Слепок состояния: ([a-f0-9]{16})", text)[1]


def stories(a, seed, arm, found):
    # Only cut readable windows after the measured run. Never filter worlds for statistics.
    for x in a.log:
        if "family" not in found and x["action"] == "thanks" and {x["id"], x["to"]} == {2, 4}:
            rows = [v for v in a.log if v.get("key") == x["key"]]
            found["family"] = dict(seed=seed, arm=arm, events=rows)
        if "later" not in found and x["action"] == "thanks" and x["at"]//DAY > x["key"][1]:
            found["later"] = dict(seed=seed, arm=arm, events=[
                v for v in a.log if v.get("key") == x["key"]])
        if "refusal" not in found and x["action"] == "no" and x["reason"] == "choice":
            found["refusal"] = dict(seed=seed, arm=arm, events=[
                v for v in a.log if v.get("key") == x["key"]])
        if ("friends" not in found and x["action"] == "meeting" and
                sorted((x["id"], x["to"])) in ([1, 2], [2, 5], [1, 3], [3, 5], [3, 6], [4, 6], [5, 6])):
            found["friends"] = dict(seed=seed, arm=arm, events=[x])
    for actor, label in [(3, "music"), (7, "quiet")]:
        for start in range(0, 84, 7):
            if label in found:
                break
            end = start+7
            week = [e for e in a.log if e["id"] == actor and start <= e["at"]//DAY < end]
            # No intervening job change/partner/business/research from the very beginning.
            if any(i == actor and t//DAY < end for _, t, i, _ in a.notes):
                continue
            if sum(x["action"] == "practice" and x["subject"] == a.interest[actor]
                   for x in week) < 2:
                continue
            if not all(x["action"] in ("walk", "practice", "series", "sleep", "chores", "relax",
                                        "exercise", "socialize", "games", "phone", "message",
                                        "meeting", "invite", "ask", "no", "yes", "start", "done",
                                        "thanks", "stop") for x in week):
                continue
            found[label] = dict(seed=seed, arm=arm, id=actor, week=start,
                                name=a.names[actor], events=week)


def play(args, seed, found, out):
    rows = []
    with tempfile.TemporaryDirectory(prefix="aw77-") as tmp:
        start = Path(tmp) / "scenario.db"
        execute(args.founders, start, seed)
        prefix, initial = load(start, 0)
        for arm, mode in MODES.items():
            cli = args.original if arm == "O" else args.cli
            if cli is None:
                continue
            path = Path(tmp) / f"{arm}.db"
            shutil.copyfile(start, path)
            for n in ([37, 53] if args.split else [90]):
                run(cli, mode, path, n)
            events, digest = load(path, END)
            check(events[:len(prefix)] == prefix, "initial world changed")
            a = audit(events)
            if arm in "OAB":
                check(not a.chain, "unexpected help")
            if arm in "OA":
                check(not any(e.get("own") for e in a.log), "not stock")
            if arm in "GF":
                check(all(e["mode"] == mode for e in a.chain.values()), "mode leak")
                stories(a, seed, arm, found)
            state = report(cli, path)
            check(load(path, END)[1] == digest, "read changed the journal")
            rows.append(dict(seed=seed, arm=arm, initial=initial, journal=digest,
                             state=state, **a.m))
            if args.logs:
                save(out / f"{seed}-{arm}.json", dict(actions=a.log, people=dict(a.people),
                     roles=a.notes, overlaps=a.collisions, kin_cases=a.kin_cases,
                     conflicts={i: [vars(s) for s in slots if s.shift]
                                               for i, slots in a.slots.items()}))
        if args.original:
            check(rows[0] | {"arm": "A"} == rows[1], "O/A differ")
    return rows


def compare(rows):
    summary = {}
    seeds = sorted({r["seed"] for r in rows})
    by = {(r["seed"], r["arm"]): r for r in rows}
    for arm in MODES:
        cur = [r for r in rows if r["arm"] == arm]
        if not cur:
            continue
        sums = Counter()
        for r in cur:
            sums.update({k: v for k, v in r.items() if isinstance(v, int) and k != "seed"})
        for k in MAXIMA:
            sums[k] = max(r[k] for r in cur)
        sums["help_worlds"] = sum(r["done"] > 0 for r in cur)
        summary[arm] = dict(sums)
    gates = {}
    for arm in "FG":
        m, b, a = summary[arm], summary["B"], summary["A"]
        gates[arm] = dict(refusals=m["voluntary"] > 0,
                          promises=m["accepted"] > 0 and 4*m["done"] >= 3*m["accepted"],
                          help=4*m["help_worlds"] >= 3*len(seeds),
                          meetings=10*m["met"] >= 9*max(b["met"], a["met"]),
                          rest=10*m["rest"] >= 9*b["rest"],
                          hobby=10*m["hobby"] >= 9*b["hobby"],
                          solo=4*m["solo7"] >= 3*len(seeds))
    passed = [x for x in "FG" if all(gates[x].values())]
    choose = min(passed, key=lambda x: (-summary[x]["done"], summary[x]["unfulfilled"],
                                        summary[x]["max_load"], x), default=None)
    paired = {}
    for x, y in (("F", "B"), ("G", "B"), ("G", "F"), ("F", "A"), ("G", "A")):
        paired[x+"-"+y] = {}
        for key in ("done", "met", "clear_met", "hobby", "rest", "max_load", "unfulfilled"):
            v = [by[s, x][key] - by[s, y][key] for s in seeds]
            paired[x+"-"+y][key] = {"lower": sum(d < 0 for d in v), "equal": v.count(0),
                                    "higher": sum(d > 0 for d in v), "delta": v}
    # Diagnostic from #57, never a substitute for the registered full sample.
    safe = [s for s in seeds if not any(r["kin_pair"] for r in rows if r["seed"] == s)]
    check_kin = {arm: {k: sum(by[s, arm][k] for s in safe)
                       for k in ("met", "clear_met", "accepted", "done")}
                 for arm in summary}
    return dict(n=len(seeds), metrics=summary, gates=gates, next_test=choose, paired=paired,
                diagnostic_no_kin_pair=dict(seeds=safe, metrics=check_kin))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cli", type=Path, required=True)
    p.add_argument("--founders", type=Path, required=True)
    p.add_argument("--original", type=Path, help="Original unmodified R6 CLI; required on main.")
    p.add_argument("--series", choices=SERIES, default="one")
    p.add_argument("--split", action="store_true", help="Close the game after day 37, then resume.")
    p.add_argument("--logs", action="store_true", help="Also keep projections of individual actions.")
    p.add_argument("--out", type=Path, required=True, help="New output directory.")
    args = p.parse_args()
    if args.series == "main" and args.original is None:
        p.error("main requires --original at c50ad290")
    for key in ("cli", "founders", "original"):
        value = getattr(args, key)
        if value:
            setattr(args, key, value.resolve(strict=True))
    if args.original:
        check("--after-work" not in execute(args.original, "run", "--help"), "not the old CLI")
    check("--after-work" in execute(args.cli, "run", "--help"), "wrong candidate")
    args.out.mkdir(parents=True, exist_ok=False)
    rows, found = [], {}
    for seed in SERIES[args.series]:
        batch = play(args, seed, found, args.out)
        rows.extend(batch)
        print(seed, "help/meetings", [(r["arm"], r["done"], r["met"]) for r in batch], flush=True)
    with (args.out / "rows.csv").open("w", encoding="utf8", newline="") as f:
        keys = sorted({k for r in rows for k in r})
        writer = csv.DictWriter(f, fieldnames=keys, restval=0, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    save(args.out / "examples.json", found)
    result = compare(rows)
    save(args.out / "summary.json", result)
    print(result["metrics"], result["gates"], "Next test:", result["next_test"])


if __name__ == "__main__":
    main()
