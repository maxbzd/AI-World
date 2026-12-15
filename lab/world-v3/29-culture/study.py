"""Run matched synthetic worlds. Only the small aggregate is tracked in Git."""
import argparse
import hashlib
import json
import sys
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from statistics import fmean
from time import perf_counter, process_time

from audit import audit, sensitivity
from culture import FORK, POLICIES, WEEKS, Change, make_world, run
from journal import leisure
from measures import branches, compare, metrics, paired, wilson

PILOT = range(29001, 29013)
FINAL = range(29101, 29229)
RESULTS = Path(__file__).with_name("results.json")


def exact_repeat(world):
    observed = []
    initial = silent = None
    for week in range(1, WEEKS + 1):
        initial = run(world, "trust", week, start=initial, observe=observed.append)
        silent = run(world, "trust", week, start=silent)
        if initial != silent:
            raise ValueError(f"observer changed week {week}")
    copy = []
    other = run(world, "trust", observe=copy.append)
    if observed != copy or not initial == silent == other:
        raise ValueError("non-determinism or observer effect")
    return observed


def summary(values):
    result = {}
    for key in values[0]:
        data = [v[key] for v in values if v[key] is not None]
        if key == "hhi":
            result["hhi_worlds"] = len(data)
            result[key] = round(fmean(data), 6) if data else None
        else:
            result[key] = sum(data)
    result["stable95"] = wilson(result["stable"], len(values))
    return result


def contrasts(records):
    differences = {}
    for a, b, field in [
        ("trust.keep", "likes.keep", "carriers"),
        ("trust.keep", "likes_flex.keep", "carriers"),
        ("trust_exact.keep", "likes.keep", "carriers"),
        ("trust.keep", "trust_exact.keep", "carriers"),
        ("trust.keep", "likes.keep", "minutes"),
        ("trust.keep", "likes.keep", "uah"),
        ("trust.keep", "trust.stop", "stable"),
        ("trust.keep", "trust.stop", "keepers"),
        ("trust.keep", "trust.closed", "local_new"),
        ("trust.keep", "trust.rewired", "views"),
        ("trust.keep", "trust.rewired", "new_pupils"),
        ("trust.keep", "trust.mute_one", "new_pupils"),
        ("trust.keep", "trust.mute_peers", "new_pupils"),
        ("trust.keep", "trust.cut_all", "new_pupils"),
    ]:
        differences[f"{a} - {b}: {field}"] = paired(
            [r[field] for r in records[a]], [r[field] for r in records[b]])
    return differences


def evaluate(seeds):
    records = defaultdict(list)
    checksum = hashlib.sha256()
    stricter = defaultdict(int)
    for seed in seeds:
        world = make_world(seed)
        repeat = exact_repeat(world)
        for policy in POLICIES:
            for name, focus, log in compare(world, policy):
                change = branches(world, focus).get(name, Change())
                audit(world, log, policy, change, cut=name == "cut_all")
                key = f"{policy}.{name}"
                if key == "trust.keep" and repeat != log:
                    raise ValueError("fork changed history")
                if key == "trust.cut_all" and any(d.seen for d in log if d.id[0] > FORK):
                    raise ValueError("delivery after channel closed")
                row = metrics(log, focus, len(world.people))
                if policy == "solo" and (row["learned"] or row["carriers"] or row["stable"]):
                    raise ValueError("false transmission in control")
                if key == "trust.stop":
                    check = sensitivity(world, focus, log)
                    if (check["tested"] != row["keepers"] or check["strong"] > row["stable"]):
                        raise ValueError("inconsistent counterfactual")
                    for metric, count in check.items():
                        stricter[metric] += count
                records[key].append(row)
                checksum.update(f"{seed}:{key}\n".encode())
                for d in log:
                    checksum.update(repr(d).encode())
    return {
        "seeds": [seeds.start, seeds.stop - 1], "worlds": len(seeds),
        "weeks": WEEKS, "fork": FORK, "residents": 24,
        "decision_sha256": checksum.hexdigest(),
        "sensitivity": dict(stricter),
        "totals": {key: summary(rows) for key, rows in records.items()},
        "paired95": contrasts(records),
    }


def trace(seed, branch, block):
    world = make_world(seed)
    for name, focus, log in compare(world, "trust"):
        if name == branch:
            if block:
                if branch != "keep":
                    raise ValueError("use --block only with keep")
                week, teacher, recipient = block
                if not any(d.id == (week + 1, recipient) and (week, teacher) in d.seen
                           for d in log):
                    raise ValueError("no such delivery")
                log = []
                run(world, "trust", change=Change(block=((week, teacher), recipient)),
                    observe=log.append)
            print(json.dumps({"seed": seed, "reference_focus": asdict(focus),
                              "branch": branch, "blocked": block}))
            for d in log:
                data = asdict(d)
                if e := d.session:
                    data.update(minutes=e.minutes, uah=e.cost, candidate=leisure(e))
                print(json.dumps(data))
            return
    raise ValueError("unknown branch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pilot", "final", "trace"))
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--branch", default="keep")
    parser.add_argument("--block", nargs=3, type=int, metavar=("WEEK", "FROM", "TO"))
    args = parser.parse_args()
    if args.mode == "trace":
        if args.seed is None or args.verify:
            parser.error("trace requires --seed and does not accept --verify")
        return trace(args.seed, args.branch, args.block)
    if args.seed is not None or args.block or args.branch != "keep":
        parser.error("--seed, --block and --branch only apply to trace")
    if args.verify and args.mode != "final":
        parser.error("only the final series has a reference aggregate")
    cpu, start = process_time(), perf_counter()
    result = evaluate(PILOT if args.mode == "pilot" else FINAL)
    if args.verify:
        if json.loads(RESULTS.read_text(encoding="utf-8")) != result:
            raise SystemExit("ERROR: results or decision digest differ")
        print("OK", result["worlds"], "worlds,", len(result["totals"]),
              "arms,", result["decision_sha256"])
    else:
        print(json.dumps(result, indent=2, sort_keys=True))
    print(f"cpu={process_time() - cpu:.2f}s wall={perf_counter() - start:.2f}s", file=sys.stderr)
    if sys.platform == "linux":
        import resource
        print(f"peak_rss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss} KiB", file=sys.stderr)


if __name__ == "__main__":
    main()
