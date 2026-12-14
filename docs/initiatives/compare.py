"""Compare the same simulated worlds before and after the idea generator change."""
from pathlib import Path
from statistics import median

from summary import describe, load


def compare(before, after):
    if not before or before.keys() != after.keys():
        raise ValueError("missing or unpaired worlds")
    for seed, old in before.items():
        new = after[seed]
        if (old["people"], old["weeks"]) != (new["people"], new["weeks"]):
            raise ValueError(f"changed population or duration in seed {seed}")
        for world in (old, new):
            if not (0 <= world["needs"] <= world["distinct_pairs"] <= world["proposals"]):
                raise ValueError(f"invalid diversity counters in seed {seed}")
        if not 0 <= new["transfers"] <= new["derivatives"]:
            raise ValueError(f"invalid transfer count in seed {seed}")
        if not 0 <= new["published_teams"] <= min(new["teams"], new["published"]):
            raise ValueError(f"invalid team counts in seed {seed}")
    differences = [after[k]["needs"] - before[k]["needs"] for k in before]
    for label, worlds in (("before", before), ("after", after)):
        rows = list(worlds.values())
        stats = describe(worlds)
        stats["median_fields"] = median(x["fields"] for x in rows)
        stats["needs_sum"] = sum(x["needs"] for x in rows)
        stats["pairs_sum"] = sum(x["distinct_pairs"] for x in rows)
        print(label, stats)
    print("worlds with more / same / fewer needs:",
          sum(d > 0 for d in differences), differences.count(0), sum(d < 0 for d in differences))
    print("median paired change:", median(differences))
    print("transfers:", sum(x["transfers"] for x in after.values()))
    print("published teams:", sum(x["published_teams"] for x in after.values()))


if __name__ == "__main__":
    here = Path(__file__).parent
    old = load(here / "paired.jsonl")
    second = load(here / "new-worlds.jsonl")
    if old.keys() & second.keys():
        raise ValueError("repeated baseline seed")
    compare({**old, **second}, load(here / "ideas.jsonl"))
