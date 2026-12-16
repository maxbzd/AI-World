"""Read the retained public, synthetic receipts. Unit = world, not display."""
import json
import statistics
import sys
from pathlib import Path


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def summary(path):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines()]
    seeds = [row["seed"] for row in rows]
    require(seeds == list(range(113101, 113113)) or seeds == [113001, 113002], seeds)
    require(len({r["joint"]["world_id"] for r in rows}) == len(rows), "mixed worlds")
    for r in rows:
        j = r["joint"]
        require(j["seed"] == r["seed"] and j["commands"] == j["replayed"] == 27, j)
        require(j["reopens"] == 2 and j["ring_votes"] == 0 and len(j["ring"]) == 3, j)
        old, new = j["initial"], j["corrected"]
        require(old["source_seq"] < new["source_seq"] < j["withdraw_seq"]
                and old["target"]["id"] == new["target"]["id"] == j["sites"][0]
                and old["target"]["world_id"] == new["target"]["world_id"] == j["world_id"]
                and old["target"]["version"] == 1 and new["target"]["version"] == 2, j)
        require(old["incoming_groups"] == 2 and len(set(j["popular"])) == 1
                and len(set(j["rotate"])) == 4, j)
        require(r["checks"] == ["stock=off", "A=D", "D=D", "E=E21+21", "tamper denied"], r["checks"])
        for mode in ("b", "d", "e"):
            item = r[mode]
            require(item["seed"] == r["seed"] and item["mode"].lower() == mode, item)
            require(item["slots"] >= item["displayed"] == item["read_new"] + item["unread"], item)
            require(item["read_new"] >= item["requested"] >= item["followed"] >= item["later"], item)
            require(item["follow_minor"] == 0 and item["trace"]["source_seq"]
                    < item["trace"]["follow_seq"] <= item["events"], item)
    totals = {}
    metrics = ("events", "posts", "slots", "displayed", "authors", "small", "read_new",
               "read_pairs", "requested", "followed", "later", "minutes", "meetings", "unread")
    for m in ("off", "b", "d", "e"):
        totals[m] = {k: sum(r[m][k] for r in rows) for k in metrics}
        totals[m].update(ms=round(statistics.median(r[m]["ms"] for r in rows), 2),
                         rss=max(r[m]["rss_kib"] for r in rows))
    wins = {k: sum(r["e"][k] > r["d"][k] for r in rows) for k in metrics}
    fixed = {
        policy: {metric: sum(r["joint"]["fixed_r6"][policy][metric] for r in rows)
                 for metric in ("slots", "authors", "small", "likes")}
        for policy in ("popular", "rotate")
    }
    d, e = totals["d"], totals["e"]
    gates = dict(coverage=wins["authors"] >= 9,
                 reads=e["read_new"] * 10 >= 9 * d["read_new"],
                 follows=e["followed"] * 10 >= 9 * d["followed"],
                 minutes=e["minutes"] * 10 <= 11 * d["minutes"])
    print(json.dumps(dict(worlds=len(rows), totals=totals, wins=wins, fixed=fixed,
                          holdout_gates=gates if len(rows) == 12 else None), indent=2))


if __name__ == "__main__":
    summary(sys.argv[1])
