"""Reproduce from the locked game, without using precomputed snapshots or saves."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import fmean
import subprocess
import sys
import tempfile

from cases import kitchens, line_test
from engine import build, observe, starts, ENV, HERE, ROOT
from facts import facts, require, role
from market import market, restaurants

RESULTS = HERE / "results.json"
SERIES = ("dev", "eval")
VARIANTS = "ABC"


def ratio(a, b, factor=1):
    return a * factor / b if b else None


def metrics(row):
    return dict(service=ratio(row["served"], row["demand"], 100),
                vacancy=ratio(row["vacant"], row["seats"]),
                hour=ratio(row["net"], row["minutes"], .6),
                desk_hour=ratio(row["desk_net"], row["desk_minutes"], .6),
                turnover=ratio(row["separations"], row["hires"], 100))


def rounded(x):
    return None if x is None else round(x, 6)


def paired(rows, variant, metric):
    """One vote per world. Exclude pairs missing either denominator, never zero-impute."""
    points = []
    for row in rows:
        a, b = (metrics(row[v])[metric] for v in ("A", variant))
        if a is not None and b is not None:
            delta = ratio(b-a, a, 100) if metric == "hour" else b-a
            if delta is not None:
                points.append(delta)
    if not points:
        return dict(n=0, mean=None)
    rng = Random(420987)
    size = len(points)
    bootstrap = sorted(fmean(points[rng.randrange(size)] for _ in points)
                       for _ in range(2000))
    return dict(n=size, mean=rounded(fmean(points)), lower=rounded(bootstrap[49]),
                upper=rounded(bootstrap[1949]), plus=sum(x > 0 for x in points),
                minus=sum(x < 0 for x in points))


def total(rows):
    counts = Counter()
    for row in rows:
        counts.update(row)
    return dict(counts)


def aggregate(rows):
    totals = {v: total(r[v] for r in rows) for v in VARIANTS}
    pooled = {v: {k: rounded(x) for k, x in metrics(totals[v]).items()} for v in VARIANTS}
    comparisons = {}
    for v in "BC":
        delta = {k: paired(rows, v, k) for k in ("service", "vacancy", "hour")}
        complete = all(s["n"] == len(rows) for s in delta.values())
        # Separate the experimental screen from the independent integration veto.
        passes = (complete and delta["service"]["mean"] >= 2
                  and delta["vacancy"]["mean"] <= 0 and delta["hour"]["mean"] >= -2
                  and totals[v]["lost"] <= totals["A"]["lost"]
                  and totals[v]["insolvent"] <= totals["A"]["insolvent"])
        comparisons[v] = dict(**delta, passes=passes)
    return dict(totals=totals, pooled=pooled, comparisons=comparisons)


def stories(x, records):
    """First qualifying person in seed/id order; do not choose by income or performance."""
    start = {p["id"]: p for p in x["initial"]}
    owners = {f["owner"] for f in x["firms"]}
    jobs = ("found", "pay", "quit", "left", "laid_off", "hired", "set_job")
    for p in sorted(x["residents"], key=lambda p: p["id"]):
        i = p["id"]
        if i not in start:
            continue
        log = [r for r in x["audit"]["log"] if r[1] == i and r[2] in jobs]
        events = Counter(r[2] for r in log)
        wages = [r for r in log if r[2] == "pay" and r[3] is not None]
        cases = {
            "stable": (role(p) == "named" and i not in owners and not events["found"]
                       and len(wages) >= 3 and events["hired"] == 1
                       and not events["left"] and not events["laid_off"]),
            "outside": (role(p) == "outside_proxy" and i not in owners and
                        len(log) == events["pay"] == 6 and not wages
                        and len({r[0][:7] for r in log}) == 6 and p["title"] == start[i]["title"]),
            "closed": bool(events["laid_off"] and wages),
            "owner_employee": bool(i in owners and wages and events["found"] and
                                   role(p) == "named"),
            "two_sources": any(r[2] == "pay" and r[3] is None and r[0][:7] == w[0][:7]
                               for w in wages for r in log),
        }
        for label, applies in cases.items():
            if applies and label not in records:
                records[label] = dict(seed=x["seed"], resident=i, before=start[i]["title"],
                                      after=p["title"], employer=p["employer"], events=log)


def experiment(x):
    before = deepcopy(x)
    results = {}
    for v in VARIANTS:
        row = market(x, v)
        off = market(x, v, new_trade=False)
        row.update(off_special=off["special"], off_served=off["served"],
                   off_hires=off["hires"], off_lost=off["lost"])
        results[v] = row
    for k in ("seats", "desks", "demand", "ordinary"):
        require(len({r[k] for r in results.values()}) == 1, "unpaired exposure")
    stress = {str(n): {v: market(x, v, restaurants(x, n)) for v in VARIANTS}
              for n in (1, 3)}
    require(x == before, "policy changed the starting world")
    return results, stress


def digest(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def series(exe, name, n):
    runs, engine, kitchens_by_world, paths, worlds = [], [], [], {}, []
    for seed, size in starts(name):
        if size != n:
            continue
        print(f"{name}: {seed}, n={n}", flush=True)
        x = observe(exe, seed, n)
        require(x["day"] == 180 and len(x["initial"]) == n, "wrong initial population or horizon")
        observed = facts(x)
        require(observed["opened"]-observed["closed"] == observed["active"], "lost employer")
        require(sum(observed[k] for k in ("named", "outside", "self_proxy", "transfer",
                                          "unemployed_label", "unknown")) == observed["living"],
                "not a primary partition")
        engine.append(observed)
        stories(x, paths)
        outcome, shock = experiment(x)
        runs.append(outcome)
        kitchens_by_world.append(shock)
        worlds.append({"seed": seed, "world": x["digest"], "pack": x["pack"],
                       "sha256": digest([x, outcome, shock]),
                       "seats": outcome["A"]["seats"], "demand": outcome["A"]["demand"],
                       **{k: [outcome[v][k] for v in VARIANTS] for k in
                          ("served", "vacant", "lost", "insolvent", "hires")},
                       "hour": [rounded(metrics(outcome[v])["hour"]) for v in VARIANTS]})
    shock = {k: {v: total(row[k][v] for row in kitchens_by_world) for v in VARIANTS}
             for k in ("1", "3")}
    return dict(worlds=worlds, native=total(engine), paths=paths,
                matched=aggregate(runs), restaurants=shock)


def reproduce():
    with tempfile.TemporaryDirectory(prefix="labor42-build-") as tmp:
        exe = build(Path(tmp))
        results = {name: {str(n): series(exe, name, n) for n in (24, 120)} for name in SERIES}
    results["workshop"] = line_test()
    results["kitchens"] = kitchens()
    # Normalise tuples before comparing to the JSON on disk.
    return json.loads(json.dumps(results, allow_nan=False))


def tests():
    subprocess.run([sys.executable, "-B", "-m", "unittest", "-q"], cwd=HERE, check=True, env=ENV)
    for tail in (["--test", "studio_next"],
                 ["--test", "engine", "--", "businesses_pay_staff_and_employees_are_not_paid_twice",
                  "social_life_and_business_emerge",
                  "a_real_market_forms_between_residents_and_their_businesses"],
                 ["--lib", "--", "business::", "market::"]):
        subprocess.run(["cargo", "test", "--locked", "--release", "-p", "aiworld-core", *tail],
                       cwd=ROOT, env=ENV, check=True)


def main():
    parser = argparse.ArgumentParser()
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--check", action="store_true", help="reproduce, never overwrite")
    options.add_argument("--write", action="store_true", help="regenerate the laboratory fixture")
    args = parser.parse_args()
    tests()
    actual = reproduce()
    if args.write:
        RESULTS.write_text(json.dumps(actual, ensure_ascii=False, sort_keys=True, indent=1)
                           + "\n", encoding="utf-8")
    else:
        expected = json.loads(RESULTS.read_text(encoding="utf-8"))
        if actual != expected:
            for name in SERIES:
                for n in ("24", "120"):
                    a, b = actual[name][n], expected[name][n]
                    if a != b:
                        print(name, n, [key for key in a if a[key] != b.get(key)],
                              "different worlds:", [r["seed"] for r in a["worlds"]
                                                    if r not in b.get("worlds", [])])
            raise SystemExit(f"mismatch: actual={digest(actual)}, expected={digest(expected)}")
    print("Verified canonical results:", digest(actual))


if __name__ == "__main__":
    main()
