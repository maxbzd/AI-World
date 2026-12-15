"""Paired experiment; the independent unit is the pre-fork world, never a child."""
import argparse
from collections import Counter
import json
from math import sqrt
from statistics import fmean, pstdev, stdev

from engine import HERE, worlds
from ledger import audit, fingerprint, require, tangible
from practice import ARMS, run

SPLIT = {"dev": range(1, 17), "evaluation": range(1001, 1129), "reserve": range(2001, 2129)}
CASES = ("cohort", "minor", "none", "debt", "overdraft", "remainders", "partner",
         "step", "ascendant", "absent", "closed", "zero_net", "tiny",
         "negative_firm", "endowed_heir", "partner_only")


def hhi(values):
    total = sum(values)
    require(total > 0 and min(values) >= 0, "undefined concentration")
    return sum((v / total) ** 2 for v in values)


def measure(world, branch):
    rows = branch["decisions"]
    n = len(rows)
    require(n > 0, "no adult denominator")
    counts = Counter(adults=n, dead=branch["dead"], minors=branch["minors"])
    jobs, wealth, income = [], [], []
    for i, row in rows.items():
        for k in ("access", "attended", "tested", "passed", "traced"):
            counts[k] += int(row[k])
        choice = row["choice"]
        accepted = row["accepted"]
        counts["failed"] += int(choice != "decline" and not accepted)
        counts["decline"] += int(choice == "decline")
        counts["continued"] += int(accepted and choice in ("manual", "batch"))
        for k in ("courier", "manual", "batch"):
            counts[k] += int(accepted and choice == k)
        jobs.append(choice if accepted else "no_order")
        wealth.append(row["final"] + tangible(world["after"]["people"][str(i)]))
        income.append(row["net"])

    teacher = sum(e.get("mentor_minutes", 0) + (e["minutes"] if e["kind"] == "prepare" else 0)
                  for e in branch["events"])
    study = sum(e.get("pupil_minutes", 0) for e in branch["events"])
    other = sum(e.get("minutes", 0) for e in branch["events"] if e["kind"] != "prepare")
    require(study + teacher + other == branch["minutes"], "minutes mismatch")
    require(sum(counts[k] for k in ("continued", "courier", "decline", "failed")) == n,
            "missing outcome")
    stats = {k: counts[k] / n for k in ("access", "attended", "passed", "traced", "continued")}
    stats.update(net=fmean(income), net_sd=pstdev(income),
                 diversity=1 - hhi(list(Counter(jobs).values())), wealth_hhi=hhi(wealth),
                 pupil_min=study, source_min=teacher, total_min=branch["minutes"])
    return counts, stats


def interval(numbers):
    center = fmean(numbers)
    radius = 1.96 * stdev(numbers) / sqrt(len(numbers))
    return [round(x, 6) for x in (center, center - radius, center + radius)]


def one(world):
    balance = audit(world)
    pairs = {arm: run(world, arm) for arm in ARMS}

    def early(arm):
        return [e for e in pairs[arm]["events"] if e["day"] < 56]

    require(early("grant") == early("parent"), "funds leaked into training or trial")
    return balance, pairs


def study(phase):
    starts = list(SPLIT[phase])
    sample = worlds([(i, "cohort") for i in [starts[0], *starts]])
    repeat = sample.pop(0)
    require(repeat == sample[0], "different core A/A")
    require(run(repeat, "control") == run(sample[0], "control"), "different control A/A")
    require(len({w["seed"] for w in sample}) == len(starts), "related seeds")
    series = {arm: [] for arm in ARMS}
    totals = {arm: Counter() for arm in ARMS}
    sensitivity = {0: [], 100: []}
    residues = Counter()
    hashes = []
    for world in sample:
        before = fingerprint(world)
        balance, pairs = one(world)
        for prior_rate, deltas in sensitivity.items():
            rates = [measure(world, run(world, arm, prior_rate=prior_rate))[1]["passed"]
                     for arm in ("parent", "control")]
            deltas.append(rates[0] - rates[1])
        require(fingerprint(world) == before, "source mutated")
        hashes.append([before, fingerprint(pairs)])
        residues[str(balance["remainder"])] += 1
        for arm, branch in pairs.items():
            counts, stats = measure(world, branch)
            totals[arm].update(counts)
            series[arm].append(stats)

    groups = {}
    for arm, sample_stats in series.items():
        means = {k: round(fmean(s[k] for s in sample_stats), 6) for k in sample_stats[0]}
        groups[arm] = {"counts": dict(totals[arm]), "mean": means}
    comparisons = {}
    for a, b in (("parent", "control"), ("archive", "control"), ("parent", "archive"),
                 ("outside", "parent"), ("grant", "parent")):
        comparisons[f"{a}-{b}"] = {
            key: interval([x[key] - y[key] for x, y in zip(series[a], series[b], strict=True)])
            for key in ("passed", "traced", "continued", "net", "total_min")
        }
    return {"phase": phase, "worlds": len(sample), "digest": fingerprint(hashes),
            "first": hashes[0][0], "remainders": dict(residues),
            "prior_sensitivity": {str(k): interval(v) for k, v in sensitivity.items()},
            "groups": groups, "paired_95": comparisons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=SPLIT, default="dev")
    parser.add_argument("--trace", type=int, help="print a complete paired world by index")
    parser.add_argument("--case", choices=CASES, default="cohort")
    parser.add_argument("--check", action="store_true", help="verify the frozen evaluation")
    parser.add_argument("--replay", action="store_true",
                        help="with --trace: retry settlement records in isolated Store copies")
    args = parser.parse_args()
    if args.trace is not None:
        if args.check or args.trace not in set().union(*SPLIT.values()):
            parser.error("trace requires one known world index and no --check")
        world, = worlds([(args.trace, args.case)], replay=args.replay)
        balance, pairs = one(world)
        data = {"core": world, "audit": balance, "laboratory": pairs}
    else:
        if args.case != "cohort" or args.replay:
            parser.error("stress fixtures / persisted replays are for --trace, never pooled")
        data = study("evaluation" if args.check else args.phase)
        if args.check:
            expected = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
            require(data == expected, "not identical to frozen evaluation")
            print("OK", data["digest"])
            return
    print(json.dumps(data, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
