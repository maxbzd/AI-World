"""Recount the two public TSVs without saves, Rust or any native judge calls."""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

import ideas
from source import HERE, TEST, check


def rows(path):
    with path.open(encoding="utf8", newline="") as file:
        yield from csv.DictReader(file, delimiter="\t")


def evidence(record, arm, plan, seq):
    fields = record[f"{arm}-source"].split(";")
    check(len(fields) == 2, "two independent lessons needed")
    areas = set()
    for spec, op, lib in zip(fields, plan, (ideas.QUEUE_FROM, ideas.CHOICE_FROM), strict=True):
        event, when, activity, topic, minutes = spec.split(":")
        check(0 < int(event) < seq and 0 < int(record["minute"]) - int(when) <= 129600
              and activity and int(minutes) > 0, "invalid source window")
        check(topic in lib[op] and topic != record["stock-skill"], "unrelated skill")
        areas.add(ideas.SKILLS[topic][1])
    check(len(areas) == 2, "same field")


def recount(folder):
    totals = Counter()
    pairs, sample = {}, []
    for record in rows(folder / "ledger.tsv"):
        key = record["seed:seq"]
        seed, seq = map(int, key.split(":"))
        check(seed in TEST and key not in pairs, "unexpected world or repeated case")
        matrices = tuple(ideas.boards((seed, seq), "closed", 12))
        pairs[key] = {}
        for arm in ideas.ARMS:
            label = record[f"{arm}-plan"]
            plan = tuple(label.removeprefix("!").split("/"))
            if arm in "BC" and label != "-":
                evidence(record, arm, plan, seq)
            if label.startswith("!") or label == "-":
                plan = ideas.BASELINE
            if arm in "AD":
                check(plan == (ideas.BASELINE if arm == "A" else ideas.SIMPLE), "control changed")
            allocations = [ideas.apply(plan, b) for b in matrices]
            pairs[key][arm] = allocations[0]
            served = {(i, j) for i, outcome in enumerate(allocations)
                      for j, x in enumerate(outcome) if x != -1}
            if arm == "A":
                before = served
            check((len(served), len(before - served)) ==
                  (int(record[f"{arm}-slots"]), int(record[f"{arm}-lost"])), "wrong proxy result")
            totals[arm] += len(served)
        if record["need"] == "Новички клуба" and len(sample) < 24:
            sample.append(key)
    check(bool(sample) and len(pairs) >= 60, "incomplete data")
    seen, initial, counts = set(), {}, Counter()
    for r in rows(folder / "club.tsv"):
        seed, arm, mode, src = int(r["seed"]), r["arm"], r["mode"], r["source"]
        ident = seed, arm, mode
        check(0 <= seed - 588025 < len(sample) and sample[seed - 588025] == src,
              "unregistered club world")
        check(ident not in seen and mode in ("all", "equal") and arm in ideas.ARMS, "bad arm")
        seen.add(ident)
        check(initial.setdefault(seed, r["initial"]) == r["initial"], "different roster")
        choices = pairs[src]
        limit = 6 if mode == "all" else min(sum(v >= 0 for v in p) for p in choices.values())
        planned = [(i, slot) for i, slot in enumerate(choices[arm]) if slot >= 0][:limit]
        actual = tuple(map(int, r["seats"].split(",")))
        check(actual == tuple(dict(planned).get(i, -1) for i in range(6)), "wrong invitations")
        check(0 <= int(r["attended"]) <= int(r["booked"]) <= int(r["attempts"]) == len(planned),
              "impossible meeting")
        counts[mode, arm] += int(r["attended"])
    check(len(seen) == len(sample)*10, "missing trial")
    return len(pairs), [totals[a] for a in ideas.ARMS], len(seen), [counts["equal", a] for a in ideas.ARMS]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=HERE / "results")
    n, matched, trials, attended = recount(parser.parse_args().folder)
    print(f"{n} cases A–E: {matched}; {trials} club runs, meetings at equal cost: {attended}")
