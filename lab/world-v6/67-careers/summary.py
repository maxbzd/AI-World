"""Read ONLY local offline JSONL output from careers67. Fail closed on missing pairs."""
import collections
import json
import statistics
import sys

if not __debug__:
    sys.exit("Run without python -O")

kind = sys.argv[1]
modes = ["off", "one", "two"] if kind == "dev" else ["off", sys.argv[2]]
seeds = {"dev": range(67001, 67005), "check": range(67101, 67121),
         "owner": [67201]}[kind]
rows = [json.loads(line) for line in sys.stdin]
assert [(r["seed"], r["mode"]) for r in rows] == [(s, m) for s in seeds for m in modes]
for seed in seeds:
    pair = [r for r in rows if r["seed"] == seed]
    assert len({(r["initial"], tuple(r["cohort"])) for r in pair}) == 1

def pct(num, size):
    return round(100 * num / size, 2) if size else None

def summarize(data):
    status, active = collections.Counter(), collections.Counter()
    stages, tracks = collections.Counter(), collections.Counter()
    fees, people = [], []
    for r in data:
        stages.update(r["stages"])
        for op in r["trace"]:
            if op["action"] == "pay":
                tracks[op["field"]] += 1
        assert sum(r["escrow"][1:]) == r["escrow"][0]
        assert sum(r["paid_minor"].values()) == r["escrow"][1]
        assert not r["steps"][1] and not r["creative_steps"][1]
        for who in r["cohort"]:
            fee = r["paid_minor"].get(str(who), 0)
            fees.append(fee / 100)
            key = "switched" if who in r["switched"] else "paid" if fee else "unpaid"
            status[key] += 1
            if who in r["active"]:
                active[key] += 1
            if fee:
                people.append((r["seed"], who, fee, who in r["kept"]))
    weekly, over = (sum(x) for x in zip(*(r["weekly"] for r in data)))
    def shares(c):
        return {k: [c[k], pct(c[k], sum(c.values()))] for k in ("unpaid","paid","switched")}
    return {
        "worlds": len(data), "cohort": len(fees), "status": shares(status),
        "with_practice": sum(active.values()), "active_status": shares(active),
        "with_sample": sum(len(set(r["cohort"]) & set(r["portfolio"])) for r in data),
        "median_uah": statistics.median(fees) if fees else None,
        "median_nonzero_uah": statistics.median([x for x in fees if x]) if people else None,
        "paid_people":len(people), "kept_job":sum(p[3] for p in people),
        "paying_worlds": len({p[0] for p in people}),
        "paid_outside_cohort":sum(len(set(map(int,r["paid_minor"]))-set(r["cohort"])) for r in data),
        "stages": stages, "paid_by_skill":tracks,
        "escrow_uah": [sum(column) / 100 for column in zip(*(r["escrow"] for r in data))],
        "sponsor_uah":sum(r["sponsor_minor"] for r in data) / 100,
        "weekly": [weekly,over,pct(over,weekly)], "steps": [sum(c) for c in zip(*(r["steps"] for r in data))],
        "creative_steps":[sum(c) for c in zip(*(r.get("creative_steps",[]) for r in data))],
        "events":sum(r["events"] for r in data),
    }

report={m: summarize([r for r in rows if r["mode"]==m]) for m in modes}
if kind=="dev":
    def score(m):
        x=report[m]
        offers=x["stages"].get("offer",0)
        return (x["paid_people"], -x["stages"].get("refund",0)/max(offers,1), m=="two")
    report["choice"]=max(modes[1:],key=score) if any(report[m]["paid_people"] for m in modes) else None
print(json.dumps(report, ensure_ascii=False, indent=2))
