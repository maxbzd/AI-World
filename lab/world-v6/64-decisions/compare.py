"""Check the predeclared deployment gates with both complete evaluation panels."""

import argparse
import json
from collections import Counter
from pathlib import Path

from bench import MODEL, encode
from ledger import require
from score import summarize


def gates(arm, cards, weeks):
    c, r = cards[arm], cards["R"]
    w, baseline = weeks[arm], weeks["R"]
    criteria = {
        "six_more_of_60": c["direct"]["single"] >= r["direct"]["single"] + 6,
        "pairs_not_worse": c["direct"]["pairs"] >= r["direct"]["pairs"],
        "more_improvements": w["applied_useful"] > baseline["applied_useful"],
        "six_worlds": w["wins"] >= 6,
        "no_more_sleep_repeats": w["repeats"] <= baseline["repeats"],
    }
    if arm in ("U", "K"):
        criteria["at_most_nine_flips"] = c["flips"] <= 9
    return dict(passes=all(criteria.values()), criteria=criteria)


def checked(panel, split):
    meta = panel["meta"]
    require(meta["split"] == split and meta["source"] in ("live", "replay")
            and meta["model"] == MODEL, "unexpected evaluation panel")
    require(summarize(panel) == panel["summary"], "summary drift")
    for t in panel["trials"]:
        for c in t["choices"]:
            if c["accepted"]:
                require(c["code"] == c["proposed"] and c["code"] in c["legal"],
                        "model credited for a substitution or forbidden action")
    return panel["summary"][split]


def compare(deck, worlds):
    cards, weeks = checked(deck, "cards"), checked(worlds, "weeks")
    criteria = {arm: gates(arm, cards, weeks) for arm in "GUK"}
    correct = {arm: Counter() for arm in "RGUK"}
    totals = Counter()
    position = {}
    for t in deck["trials"]:
        arm = t["arm"]
        if arm not in correct:
            continue
        c = t["choices"][0]
        direct = c["passed"] and (arm == "R" or c["accepted"])
        if t["name"].startswith("S"):
            if arm == "R":
                totals[t["target"]] += 1
            if direct:
                correct[arm][t["target"]] += 1
        if arm in ("U", "K"):
            pos = position.setdefault(t["name"], {})
            pos[arm] = (c["proposed"], direct)
            pos["pruned"] = len(c["legal"]) < 9
    classes = {label: dict(n=n, **{arm: counts[label] for arm, counts in correct.items()})
               for label, n in sorted(totals.items())}
    effect = {}
    for key, pruned in [("unchanged", False), ("pruned", True)]:
        group = [r for r in position.values() if r["pruned"] == pruned]
        effect[key] = dict(n=len(group), changed=sum(r["U"][0] != r["K"][0] for r in group),
                           U=sum(r["U"][1] for r in group), K=sum(r["K"][1] for r in group))
    return dict(gates=criteria, single_by_motive=classes, filter_effect=effect,
                keep_cheap=not any(row["passes"] for row in criteria.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cards", type=Path)
    parser.add_argument("weeks", type=Path)
    a = parser.parse_args()
    print(encode(compare(json.loads(a.cards.read_text(encoding="utf-8")),
                         json.loads(a.weeks.read_text(encoding="utf-8")))))
