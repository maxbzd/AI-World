"""Preregistered follow-up: opportunity, independent transfer and time trade-offs."""
import argparse
from collections import Counter
import json
from statistics import fmean

from engine import HERE, worlds
from ledger import audit, fingerprint, require
from practice import run
from study import SPLIT, interval, measure

HOLDOUTS = {
    "reserve": SPLIT["reserve"],
    "replication": range(3001, 3129),
}
ARMS = ("archive", "parent", "archive_matched")
MARGIN = 0.05
TIME_PRICE = (0.5, 1.0, 2.0)
METRICS = ("access", "attended", "passed", "traced", "continued", "pupil_min",
           "source_min", "teaching_min", "total_min", "price_0.5", "price_1", "price_2")


def learning_offers(arm):
    """All offers, including refusals; keep the same sequence and only first trials."""
    return [
        (e["day"], e["actor"], e["kind"],
         (e["source"], e["code"], e["first"]) if e["kind"] == "lesson" else e["reason"])
        for e in arm["events"]
        if e["kind"] in ("lesson", "no_lesson")
    ]


def compare_arms(world):
    initial = fingerprint(world)
    audit(world)
    arms = {
        "archive": run(world, "archive"),
        "parent": run(world, "parent"),
        "archive_matched": run(world, "archive", match_mentor=True),
    }
    parent, archive = arms["parent"], arms["archive_matched"]
    require(learning_offers(parent) == learning_offers(archive),
            "diagnostic arm changed access or first attempt")
    common = set(parent["decisions"])
    require(all(set(branch["decisions"]) == common for branch in arms.values()),
            "different adult denominator")
    require(initial == fingerprint(world), "base changed")
    return initial, arms


def summarize(rows):
    require(len(rows) >= 2 and len({r["seed"] for r in rows}) == len(rows), "dependent worlds")
    series = {name: [] for name in ARMS}
    totals = {name: Counter() for name in ARMS}
    opportunity_days = {name: Counter() for name in ARMS}
    direction = {"archive": Counter(), "archive_matched": Counter()}
    hashes = []
    for world in rows:
        initial, arms = compare_arms(world)
        hashes.append([initial, fingerprint(arms)])
        for name, branch in arms.items():
            counts, stats = measure(world, branch)
            require(sum(e["kind"] == "missed_trial" for e in branch["events"])
                    == counts["adults"] - counts["tested"], "unrecorded trial absence")
            totals[name].update(counts)
            for _, _, kind, reason in learning_offers(branch):
                opportunity_days[name]["accepted" if kind == "lesson" else reason] += 1
            stats["teaching_min"] = stats["pupil_min"] + stats["source_min"]
            for rate in TIME_PRICE:
                stats[f"price_{rate:g}"] = stats["pupil_min"] + rate * stats["source_min"]
            series[name].append(stats)
        for other, counts in direction.items():
            a, b = series["parent"][-1]["passed"], series[other][-1]["passed"]
            counts["parent" if a > b else "archive" if b > a else "tie"] += 1
    return {
        "worlds": len(rows), "digest": fingerprint(hashes),
        "groups": {
            name: {"counts": dict(totals[name]),
                   "offer_windows": dict(opportunity_days[name]),
                   "mean": {k: round(fmean(r[k] for r in group), 6) for k in METRICS}}
            for name, group in series.items()
        },
        "direction_by_world": direction,
        "paired_95": {
            f"parent-{b}": {k: interval([x[k] - y[k] for x, y in zip(series["parent"], ys, strict=True)])
                             for k in METRICS}
            for b, ys in series.items() if b != "parent"
        },
    }


def followup(phase):
    groups = {"dev": SPLIT["dev"]} if phase == "dev" else HOLDOUTS
    indices = [i for group in groups.values() for i in group]
    require(len(indices) == len(set(indices)), "overlapping starts")
    if phase != "dev":
        seen = set(SPLIT["dev"]) | set(SPLIT["evaluation"])
        require(seen.isdisjoint(indices), "reused world")
    repeat, *rows = worlds([(i, "cohort") for i in [indices[0], *indices]])
    require(repeat == rows[0] and compare_arms(repeat) == compare_arms(rows[0]), "A/A mismatch")
    pooled = summarize(rows)
    start = 0
    panels = {}
    for name, panel in groups.items():
        end = start + len(panel)
        result = summarize(rows[start:end])
        panels[name] = {
            "worlds": result["worlds"], "digest": result["digest"],
            "paired_pass_rate": {k: v["passed"] for k, v in result["paired_95"].items()},
        }
        start = end
    return {"phase": phase, "meaningful_margin": MARGIN, "pooled": pooled, "panels": panels}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("dev", "followup"), default="dev")
    parser.add_argument("--check", action="store_true", help="compare frozen follow-up output")
    args = parser.parse_args()
    result = followup("followup" if args.check else args.phase)
    if args.check:
        expected = json.loads((HERE / "followup_results.json").read_text(encoding="utf-8"))
        require(result == expected, "different follow-up result")
        print("OK", result["pooled"]["digest"])
    else:
        print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
