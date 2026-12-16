"""Recount the published per-person contrasts without trusting the generated narrative."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal
from pathlib import Path
import sys

from audit import check
from report import ARMS, CONTRASTS
from run69 import HERE, SERIES


def read(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file, delimiter="\t"))


def verify(path):
    worlds = defaultdict(dict)
    expected = {str(seed): group for group in ("main", "unseen") for seed, _ in SERIES[group]}
    for row in read(path/"pairs.tsv"):
        seed, arm = row["seed"], row["arm"]
        check(row["group"] == expected[seed] and arm not in worlds[seed], "unknown world or repeated arm")
        choices = row["choices"]
        check(len(choices) == 6 and set(choices) <= set("12-"), "bad choice")
        d = list(map(Decimal, row["deltas"].split(",")))
        check(len(d) == 6 and sum(d) == Decimal(row["gain"]), "lost or duplicated resident")
        adopted = 6-choices.count("-")
        sale, other = int(row["sales"]), int(row["tutor"])
        check(adopted == int(row["adopted"]) and 0 <= int(row["matched"]) <= adopted
              and 0 <= int(row["passed"]) <= 6, "impossible totals")
        check(60*(6+sale+other+adopted) == int(row["minutes"]), "time accounting")
        if arm in "ADMR":
            check(sale == adopted and all(choices.count(n) <= 3 for n in "12"), "missing ticket or full")
        if arm in "NFPU":
            check(int(row["spend"]) == sale == other == 0, "free arm charged")
        worlds[seed][arm] = (row, d)
    check(set(worlds) == set(expected), "missing world")
    totals = defaultdict(Counter)
    for seed, arms in worlds.items():
        check(set(arms) == set(ARMS), "incomplete comparison")
        check(len({row["root"] for row, _ in arms.values()}) == 1, "different starts")
        d, m = arms["D"][0], arms["M"][0]
        check(d["spend"] == m["spend"] and d["minutes"] == m["minutes"]
              and int(d["matched"]) <= int(m["matched"])
              and sorted(d["choices"]) == sorted(m["choices"])
              and all((a == "-") == (b == "-") for a, b in zip(d["choices"], m["choices"])),
              "unfair swap")
        for a, b in ("DF", "DT", "MP"):
            check(arms[a][0]["choices"] == arms[b][0]["choices"], "different papers")
        for a, b in CONTRASTS:
            t = totals[expected[seed], a+b]
            for x, y in zip(arms[a][1], arms[b][1]):
                t["gain"] += x-y
                t["+" if x > y else "-" if x < y else "="] += 1
                t["n"] += 1
    papers = read(path/"papers.tsv")
    check(Counter((r["seed"], r["idea"]) for r in papers) ==
          Counter((s, i) for s in expected for i in ("7", "8")), "lost paper")
    for p in papers:
        if not p["published"]:
            check(p["attempts"] == "9" and not p["replication"], "unpublished review")
            continue
        checks = [r.split(":") for r in p["replication"].split(";")]
        check(len(checks) == len({r[1] for r in checks}) == 2
              and all(int(p["published"]) < int(p["registered"]) < int(r[0]) < int(p["workshop"])
                      and 3 <= int(r[1]) <= 6 for r in checks), "review timing")
    for (group, pair), t in totals.items():
        print(f"{group:7s} {pair} {t['gain']/t['n']:+.5f} {t['+']}/{t['=']}/{t['-']}")
    return totals


if __name__ == "__main__":
    verify(Path(sys.argv[1]) if len(sys.argv)>1 else HERE/"results")
