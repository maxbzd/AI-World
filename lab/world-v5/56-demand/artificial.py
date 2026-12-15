"""Labelled examples and a finite, non-statistical stress test of method access."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import permutations
import json
from pathlib import Path

from workshop import (BIND, CAP, DAY, METHODS, MODES, SLOT, TRIAL_COST, Bidder, Errands,
                      Match, Mix, Need, Repair, acceptable, assess, choices, order, play,
                      propose, require, tender, validate)

# Designed, not sampled. Two different compatibility matrices, both difficult
# for greedy choices. Deliberately keep the strong independent search control.
SOURCE = Repair(("A", "BD", "CD", "AC"))
TARGET = Errands(((480, 520), (480, 500), (500, 500), (520, 540)), (480, 500, 520, 540))
CREATIVE = Mix(((2, "w"), (4, "p"), (2, "x"), (8, "m")),
               ((4, "wp"), (2, "w"), (5, "x"), (8, "m")))
EASY = Repair(("A", "B", "C", "D"))
BLOCKED = Repair(("AC", "C", "A", "CD"))

# A=1, B=2, C=3. Bidder 5 chooses better paid work, 4 can compete.
A = Bidder(1, 12000, 100)
B = Bidder(2, 20000, 120)
POOL = (Bidder(5, 9000, 180), Bidder(4, 23000, 150), B)
RANK_A = ("scarce", "last_job", "last_part", BIND, "light")


def demonstration():
    # C's unrelated request and B's consent come before B needs A.
    target = tender(Need("courier", 3, 0, TARGET), POOL)
    source = tender(Need("repair", 2, 40, SOURCE), (A,))
    a = play(source, source.accepted, RANK_A)
    validate(a)
    runs = {}
    for mode in MODES:
        proof = None if mode in ("self", "builtin") else a
        b = play(target, a.decision + 5, METHODS, mode, proof)
        validate(b, proof)
        runs[mode] = b
    require(runs["self"].status == runs["withdrawn"].status, "withdrawal")
    return a, runs


def rows():
    def get(name, **kw):
        return tender(Need(name, 3, 0, kw.pop("task", CREATIVE), **kw), POOL)

    def solo(signed, delay=0):
        result = play(signed, signed.accepted + delay)
        validate(result)
        return result

    return [
        get("simple", task=EASY),
        get("decline", value=0),
        get("price", budget=19500),
        tender(Need("busy", 3, 0, TARGET), (POOL[0],)),
        solo(get("impossible", task=BLOCKED)),
        solo(get("lost_deadline"), delay=200),  # an unexpected 200 minute delay
        *[solo(tender(Need("clip" + str(day), buyer, day * DAY,
                           Mix(CREATIVE.cues, tuple(CREATIVE.clips[i] for i in order))), POOL))
          for buyer, day, order in [(3, 2, (0, 1, 2, 3)), (6, 9, (0, 2, 1, 3)),
                                    (3, 19, (0, 2, 3, 1))]],
    ]


def describe(run):
    return dict(contract=run.contract, origin=run.origin, need=run.signed.need.key,
                target=run.signed.need.task.family,
                request=run.signed.need.at + SLOT, signed=run.signed.accepted, start=run.start,
                access=run.mode, ranking=run.ranking, trials=run.trials, result=run.delivery,
                check=run.decision, status=run.status, client=run.signed.need.client,
                worker=run.signed.chosen.who, winner_min=run.worker_min,
                client_min=35, other_bidder_min=5*(len(run.signed.pool)-1),
                gross_minor=run.gross, net_minor=run.net, transfers=run.transfers)


def examples():
    a, runs = demonstration()
    cases = rows()
    short = [dict(key=c.need.key, state=c.state, willing=c.willing,
                  client_min={"self_help": 15, "no_request": 15}.get(c.state, 25),
                  bidder_min=0 if c.state in ("self_help", "no_request") else 5*len(c.pool))
             if isinstance(c, Match) else describe(c) for c in cases]
    return dict(label="ARTIFICIAL ONLY", source=describe(a),
                alternatives={k: describe(v) for k, v in runs.items()},
                other_cases=short, stable_28_days=assess(cases[-3:]))


def graphs():
    """Every labelled 4×4 instance once. Oracle independent of plan generation."""
    cues = tuple((1, ch) for ch in "ABCD")
    witnesses = [sum(1 << (i * 4 + j) for i, j in enumerate(p))
                 for p in permutations(range(4))]
    buckets = Counter()
    for mask in range(65536):
        # A different family from the repair source: four channel permissions.
        task = Mix(cues, tuple((1, "".join(ch for i, ch in enumerate("ABCD")
                                           if mask & (1 << (4*i+j)))) for j in range(4)))
        edges = choices(task)
        feasible = any(mask & w == w for w in witnesses)
        solved = frozenset(method for method in ("first", *METHODS)
                           if acceptable(task, propose(edges, method)))
        require(feasible == (BIND in solved) and (feasible or not solved), f"oracle {mask}")
        buckets[solved] += 1
    return buckets


def measure(buckets):
    """Reuse only exact success vectors. No schedule is selected on performance."""
    stats = {m: Counter() for m in MODES}
    comparisons = 0
    for ranking in permutations(METHODS):
        recipes = {m: order(m, ranking, BIND) for m in MODES}
        for solved, weight in buckets.items():
            if "first" in solved:  # client solved it; no order
                continue
            comparisons += weight
            success = bool(set(recipes["self"]) & solved)
            for mode, methods in recipes.items():
                index = next((i for i, method in enumerate(methods, 1) if method in solved), None)
                n = (CAP - len(methods)) + (index or len(methods))
                t = stats[mode]
                t["paid"] += weight * int(bool(index))
                t["gains"] += weight * int(not success and bool(index))
                t["losses"] += weight * int(success and not index)
                t["slots"] += n * weight
                t["winner_min"] += (5 + n * SLOT) * weight
                t["net_minor"] += ((B.ask if index else 0) - n * TRIAL_COST) * weight
    return dict(label="ARTIFICIAL ONLY: 4x4 x all rankings", matrices=sum(buckets.values()),
                impossible=buckets[frozenset()],
                self_help=sum(n for k, n in buckets.items() if "first" in k),
                comparisons=comparisons, modes=stats)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    report = json.dumps(dict(cases=examples(), exhaustive=measure(graphs())),
                        indent=2, sort_keys=True) + "\n"
    if args.verify:
        require(args.verify.read_text(encoding="utf8") == report, "artificial replay differs")
        print("Artificial report identical")
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
