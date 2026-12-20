"""Read campaign JSONL in seed order. Actual between-product changes use the ordered open receipts only."""
import argparse
from collections import Counter
import json
from pathlib import Path

def run(worlds):
    report = {}
    seeds = [w["seed"] for w in worlds]
    if not worlds or seeds != list(range(seeds[0], seeds[0]+len(seeds))):
        raise ValueError("Provide one contiguous, increasing set of worlds")
    for policy in ("audience", "balanced"):
        totals = Counter()
        moves = Counter()
        first_switch = None
        for world in worlds:
            arm = world[policy]
            previous = {}
            switched = set()
            markets = {}
            for row in arm["trace"]:
                actor, day, pub = row["actor"], row["day"], row["publisher"]
                if actor in previous:
                    old_day, old_pub = previous[actor]
                    if old_day >= day:
                        raise ValueError("Days must increase for each actor")
                    totals["followup_opens"] += 1
                    if old_pub == pub:
                        totals["same_product"] += 1
                    else:
                        totals["changed_product"] += 1
                        totals["paid_changes"] += row["price"] > 0
                        switched.add(actor)
                        moves[(old_pub, pub)] += 1
                        if first_switch is None:
                            first_switch = dict(seed=world["seed"], actor=actor, from_publisher=old_pub,
                                                from_day=old_day, to_publisher=pub, to_day=day,
                                                event_seq=row["seq"], new_charge_minor=row["price"])
                previous[actor] = (day, pub)
                markets.setdefault(actor, set()).add(pub)
            if sum(len(s) > 1 for s in markets.values()) != len(switched):
                raise ValueError("Inconsistent movement history")
            totals["resident_worlds_with_switch"] += len(switched)
            totals["worlds_with_switch"] += bool(switched)
        if totals["changed_product"] + totals["same_product"] != totals["followup_opens"]:
            raise ValueError("Unclassified followup")
        report[policy] = {key: totals[key] for key in
            ("followup_opens","changed_product","same_product","paid_changes","resident_worlds_with_switch","worlds_with_switch")}
        report[policy]["transition_matrix"] = [[moves[(i,j)] for j in range(1,4)] for i in range(1,4)]
        report[policy]["first_switch"] = first_switch
    return {"worlds":len(worlds),"first_seed":seeds[0],"last_seed":seeds[-1],"policies":report}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("jsonl", type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.jsonl.read_text().splitlines() if line.strip()]
    print(json.dumps(run(rows), indent=2, ensure_ascii=False))
