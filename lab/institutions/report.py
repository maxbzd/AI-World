"""Verify paired JSONL, summarize at world level and challenge the verifier."""
from collections import defaultdict
from copy import deepcopy
import json
import statistics
import sys


def check(rows, dev):
    groups = defaultdict(dict)
    expected = ([(12, 2001, 8), (512, 2101, 2)] if dev else
                [(12, 2201, 40), (512, 2301, 8)])
    for r in rows:
        arms = groups[(r["size"], r["seed"])]
        assert r["mode"] not in arms, "duplicate arm"
        arms[r["mode"]] = r
    assert set(groups) == {(n, seed) for n, start, count in expected
                           for seed in range(start, start + count)}
    for arms in groups.values():
        assert set(arms) == {"Post", "Author", "Open"}
        assert len({r["initial"] for r in arms.values()}) == 1, "different inputs"
        base = arms["Post"]["m"]
        assert not base["sponsor"] and not base["paid_uah"]
        for mode, row in arms.items():
            m = row["m"]
            for field in ["author", "joined", "refused", "requests", "left", "yes", "no", "published"]:
                assert base[field] == m[field], "different pre-contract decisions"
            if m["sponsor"]:
                assert m["published"] and m["sponsor"] in m["yes"]
                if mode == "Author":
                    assert m["author"] == m["sponsor"]
            if m["accepted"]:
                assert m["sponsor"]
            if m["deliveries"]:
                assert m["accepted"]
            assert m["prep_minutes"] == 60 * m["deliveries"]
            if m["paid_uah"]:
                assert m["deliveries"] == 1 and m["paid_uah"] == 300
            if m["visits"]:
                assert m["paid_uah"], "visits without paid work"
                assert len(set(m["visits"])) == len(m["visits"])
    return groups


def summary(pairs):
    for mode in ["Post", "Author", "Open"]:
        ms = [pair[mode]["m"] for pair in pairs]
        votes = [i for m in ms for i in m["decisive"]]
        costs = [(m["sponsor"], m["paid_uah"]) for m in ms if m["paid_uah"]]
        unpaid = [m for m in ms if m["deliveries"] and not m["paid_uah"]]
        print(mode, dict(worlds=len(ms), motions=sum(bool(m["author"]) for m in ms),
            published=sum(m["published"] for m in ms), dissent=sum(len(m["no"]) for m in ms),
            declined=sum(m["refused"] for m in ms), left=sum(m["left"] for m in ms),
            pivotal=len(votes), founder_votes=votes.count(1),
            sponsored=sum(bool(m["sponsor"]) for m in ms),
            accepted=sum(m["accepted"] for m in ms), delivered=sum(m["deliveries"] for m in ms),
            paid=len(costs), paid_uah=sum(v for _, v in costs),
            founder_uah=sum(v for i, v in costs if i == 1),
            unpaid=len(unpaid), unpaid_minutes=sum(m["prep_minutes"] for m in unpaid),
            attended_worlds=sum(bool(m["visits"]) for m in ms),
            visits=sum(len(m["visits"]) for m in ms),
            dissenters_attending=sum(len(set(m["visits"]) & set(m["no"])) for m in ms),
            rejected_steps=sum(m["rejected_actions"] for m in ms)))
    for a, b in [("Author", "Post"), ("Open", "Post"), ("Open", "Author")]:
        diffs = [int(bool(p[a]["m"]["paid_uah"])) - int(bool(p[b]["m"]["paid_uah"])) for p in pairs]
        print(f"{a}-{b}: mean={statistics.mean(diffs):.4f} sd={statistics.stdev(diffs):.4f}",
              f"wins={diffs.count(1)} ties={diffs.count(0)} losses={diffs.count(-1)}")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions are required")
    rows = [json.loads(line) for line in sys.stdin]
    dev = sys.argv[1:] == ["dev"]
    data = check(rows, dev)
    for corrupted in ["initial", "payment"]:
        clone = deepcopy(rows)
        if corrupted == "initial":
            clone[0]["initial"] = "bad"
        else:
            next(row for row in clone if row["mode"] == "Post")["m"]["visits"] = [3]
        try:
            check(clone, dev)
        except AssertionError:
            continue
        raise AssertionError(f"negative control missed: {corrupted}")
    print("negative controls: 2/2")
    for size in [12, 512, None]:
        print("population:", size or "all")
        summary([p for (n, seed), p in data.items() if n == size or size is None])
