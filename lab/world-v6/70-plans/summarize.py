"""Descriptive paired comparisons. No re-fitting and no independent-sample claim."""
from collections import Counter
import csv
from pathlib import Path
import sys

from study import BUDGETS, HEADER


def spend(r):
    return tuple(int(r[k]) for k in ("paid", "minutes", "attempts"))


def full(r):
    return r["status"] == "full"


def summarize(path):
    with path.open(encoding="utf8") as src:
        table = csv.DictReader(src, delimiter="\t")
        if table.fieldnames != HEADER:
            raise ValueError("Wrong columns")
        runs = list(table)
    samples = list(dict.fromkeys(r["sample"] for r in runs))
    for sample in samples:
        subset = [r for r in runs if r["sample"] == sample]
        pairs = {}
        for r in subset:
            if r["mode"] in pairs.setdefault(r["seed"], {}):
                raise ValueError("Repeated observation")
            pairs[r["seed"]][r["mode"]] = r
        if any(set(row) != set("ABCD") for row in pairs.values()):
            raise ValueError("Unpaired world")
        print(sample, BUDGETS[sample], "goals", len(pairs))
        for mode in "ABCD":
            rows = [row[mode] for row in pairs.values()]
            counts = Counter(r["status"] for r in rows)
            metrics = ("paid", "minutes", "attempts", "peer", "calendar",
                       "peer_commands", "background", "reserved", "decisions")
            print(mode, "full/partial/none", *(counts[k] for k in ("full", "partial", "none")),
                  "cost", {k: sum(int(r[k]) for r in rows) for k in metrics})
            strata = Counter(r["group"] for r in rows if full(r))
            print("full by group:", dict(strata))
        same = [p for p in pairs.values() if len(set(map(spend, p.values()))) == 1]
        print("exact four-way n", len(same),
              "full", [sum(full(p[m]) for p in same) for m in "ABCD"])
        for base, variant in [("B", "C"), ("B", "D"), ("C", "D")]:
            won, lost, cheap, equal = [], [], [], []
            for seed, row in pairs.items():
                x, y = row[base], row[variant]
                if spend(x) == spend(y):
                    equal.append((full(x), full(y)))
                if full(y) and not full(x):
                    won.append(seed)
                    if all(new <= old for new, old in zip(spend(y), spend(x))):
                        cheap.append(seed)
                if full(x) and not full(y):
                    lost.append(seed)
            print(variant, "vs", base, "full wins", won, "losses", lost,
                  "wins with no extra resource", cheap, "equal actual n", len(equal),
                  "full base/variant", sum(x for x, _ in equal), sum(y for _, y in equal))


if __name__ == "__main__":
    summarize(Path(sys.argv[1] if len(sys.argv) > 1 else "runs.tsv"))
