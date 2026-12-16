"""Compare exact old/off/event rows, original custody and A/A + B/B replays."""
from collections import Counter
from pathlib import Path
from statistics import median
import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys


def check(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = list(db.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq"))
        meta = list(db.execute("SELECT key,value FROM meta ORDER BY key"))
        check(rows and rows[-1][0] == len(rows) and meta, f"empty or incomplete {path}")
        return rows, meta
    finally:
        db.close()


def run(*args):
    return subprocess.check_output([str(a) for a in args], text=True).splitlines()


def impact(rows):
    values = Counter()
    for _, _, kind, _, payload in rows:
        if kind != "action_resolved":
            continue
        for action in json.loads(payload)["actions"]:
            if action["ok"]:
                p = action["primitive"]["kind"]
                values["actions"] += 1
                values["minutes"] += action["minutes"]
                values["meet"] += int(p == "meet")
                values["leisure_min"] += action["minutes"] if p == "leisure" else 0
            for _, delta in action["effects"]:
                if delta["type"] in ("message", "relation"):
                    values[delta["type"]] += 1
    return dict(sorted(values.items()))


def digest(pair):
    return hashlib.sha256(json.dumps(pair, separators=(",", ":")).encode()).hexdigest()


def one(args, seed):
    old = args.profiles / f"base{seed}"
    off = args.output / f"off{seed}"
    worlds = args.output / f"play{seed}"
    baseline = read(old / "a.db")
    check(read(old / "aa.db") == baseline, "base A/A")
    run(args.bin / "address100_base", off, seed)
    for name in ("a", "aa"):
        check(read(off / f"{name}.db") == baseline, "changed OFF rows")
    results = [json.loads(line) for line in run(args.bin / "address100", old, worlds)]
    log = {r["variant"]: r for r in results}
    check(len(results) == 4 and set(log) == {"a", "aa", "b", "bb"}, "incomplete set")
    record = {"seed": seed, "old_rows": len(baseline[0]), "old_sha256": digest(baseline)}
    for name in ("a", "b"):
        pair = read(worlds / f"{name}.db")
        rows, meta = pair
        start = log[name]["initial_seq"]
        check(pair == read(worlds / f"{name}{name}.db"), "repetition drift")
        check(start == len(baseline[0]) and rows[:start] == baseline[0], "old prefix")
        check(dict(meta)["now"] == "11520", "wrong clock")
        a, b = log[name], log[name * 2]
        for result in (a, b):
            check(result["seed"] == seed and result["rev"] == len(rows), "wrong seed/seq")
            check(result["step_us"] > 0, "missing timing")
        check(a["digest"] == b["digest"] and a["trace"] == b["trace"], "world drift")
        addr = [row for row in rows if row[2] == "address"]
        check(len(addr) == (7 if name == "b" else 0), "unexpected address event")
        values = {"event_count": len(rows), "digest": a["digest"], "sha256": digest(pair),
                  "step_us": [a["step_us"], b["step_us"]], "life": impact(rows[start + 1:])}
        record[name] = values
        if name == "a":
            continue
        trace = a["trace"]
        after = trace["after"]
        check(trace["owner_before"] - trace["owner_after"] == 300, "owner charge")
        check(after["buyer_before"] - after["buyer_after"] == 100, "buyer charge")
        check([row[1] for row in addr] == [1440] * 5 + [2880] * 2, "billing clock")
        check([row[0] for row in addr][-2] == after["retry_seq"], "wrong receipt")
        check(all(row[3] is None for row in addr), "public subject")
        check(a["false_rebind"] == [1, 1, 0] and a["false_reclaim"] == [1, 0, 0], "false matches")
        values.update({"trace": trace, "owner": a["owner"], "buyer": a["buyer"],
                       "route_us": [a["route_us"], b["route_us"]],
                       "payload_bytes": sum(len(row[-1].encode()) for row in addr),
                       "false_rebind": a["false_rebind"], "false_reclaim": a["false_reclaim"]})
    check(read(old / "a.db") == baseline, "baseline modified")
    record["peak_process_kib"] = results[-1]["peak_kib"]
    if args.joint:
        joint = []
        for copy in ["a", "b"]:
            report, = run(args.joint / "joint100", old, args.output / f"joint-{seed}-{copy}.db")
            joint.append(json.loads(report))
        check(joint[0] == joint[1] and joint[0]["seed"] == seed, "registry results drift")
        check(read(args.output / f"joint-{seed}-a.db") == read(args.output / f"joint-{seed}-b.db"),
              "registry rows drift")
        record["joint92"] = joint[0]
    return record


def summary(rows):
    check(rows, "no cases")
    print(f"worlds={len(rows)} old={sum(r['old_rows'] for r in rows)} "
          f"joint92={sum('joint92' in r for r in rows)}")
    for variant in ("a", "b"):
        states = [r[variant] for r in rows]
        life = sum((Counter(s["life"]) for s in states), Counter())
        print(variant, "events", sum(s["event_count"] for s in states), "step_us",
              median(t for s in states for t in s["step_us"]), "life", dict(life))
    for kind in ("false_rebind", "false_reclaim"):
        print(kind, [sum(r["b"][kind][i] for r in rows) for i in range(3)])
    print("route_us", median(t for r in rows for t in r["b"]["route_us"]),
          "journal_payload_bytes", sum(r["b"]["payload_bytes"] for r in rows),
          "peaks_kib", [r["peak_process_kib"] for r in rows])


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1].endswith(".jsonl"):
        summary([json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()])
        sys.exit(0)
    parser = argparse.ArgumentParser()
    for key in ("profiles", "bin", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--first", type=int, default=100101)
    parser.add_argument("--count", type=int, default=6)
    parser.add_argument("--joint", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    rows = []
    with (args.output / "evidence.jsonl").open("x", encoding="utf-8") as f:
        for i in range(args.first, args.first + args.count):
            row = one(args, i)
            rows.append(row)
            print(json.dumps(row, separators=(",", ":")), file=f, flush=True)
    summary(rows)
