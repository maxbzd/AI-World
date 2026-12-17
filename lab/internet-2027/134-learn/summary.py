"""Recompute all comparisons from the two JSONL logs. Run with assertions."""
from collections import Counter
import json
from pathlib import Path
from statistics import mean, median
import sys

def summarize(rows):
    for row in rows:
        assert row["old"]["now"] == 7 * 1440 and not row["old"]["lessons"]
        assert row["off"]["now"] == 41 * 1440 and not row["off"]["lessons"]
        a = row["arms"]["A"]
        assert not a["attempts"] and not a["trace"]["lessons"]
        for arm in row["arms"].values():
            assert arm["actor"] == a["actor"] and arm["before"] == a["before"]
            assert arm["repeat_sha"] == arm["trace"]["sha"]
            assert arm["pre_task"]["now"] == arm["studied"]["now"] + 30 * 1440
            assert arm["after"]["posts"] == arm["pre_task"]["posts"] + int(arm["post"] is not None)
            receipts = [x["receipt"] for x in arm["attempts"] if x["accepted"]]
            assert [x["seq"] for x in receipts] == [t[0] for t in arm["trace"]["lessons"]]
            for i, r in enumerate(receipts):
                assert r["passed"] and r["progress"]["passed"] == i+1
                assert r["amount_minor"] == 0 and r["cost_minutes"] == 30
    base = [r["arms"]["A"] for r in rows]
    answers = {}
    for name in "ABC":
        data = [r["arms"][name] for r in rows]
        def diff(k, at="pre_task"):
            return [d[at][k] - a[at][k] for d,a in zip(data,base)]
        def signs(xs):
            return (sum(x>0 for x in xs),sum(x==0 for x in xs),sum(x<0 for x in xs))
        def both(k):
            return [v for d in data for v in (d[k], d["repeat_metrics"][k]) if v is not None]
        attempts = [t for d in data for t in d["attempts"]]
        posts = [d["post"] for d in data if d["post"] is not None]
        assert posts
        result = {
            "accepted":sum(t["accepted"] for t in attempts),
            "refused":dict(Counter(t["reason"] for t in attempts if not t["accepted"])),
            "completed":sum(bool(t["receipt"]["progress"]["completed_at"]) for t in attempts if t["accepted"]),
            "minutes":sum(t["cost_minutes"] for t in attempts),
            "direct_minor":sum(t["amount_minor"] for t in attempts),
            "writing_now":mean(d["studied"]["writing"] for d in data),
            "gain_now_vs_A":mean(diff("writing","studied")),
            "frozen_loss":mean(d["studied"]["writing"]-d["studied"]["frozen_after_30d"] for d in data),
            "writing_after_month":mean(d["pre_task"]["writing"] for d in data),
            "gain_after_month_vs_A":mean(diff("writing")),
            "better_equal_worse":signs(diff("writing")),
            "posts":len(posts),
            "post_totals":{k:sum(p[k] for p in posts) for k in ("likes","comments","new_followers","minutes")},
            "messages_delta":sum(diff("messages_sent")),
            "meetings_delta":sum(diff("meetings")),
            "mood_mean_delta":mean(diff("mood")),
            "changed_partners":sum(d["pre_task"]["partner"]!=a["pre_task"]["partner"] for d,a in zip(data,base)),
            "cash_minor_delta":sum(diff("cash_minor")),
            "tick_ms_p50":median(both("tick_ms")),
            "rss_kib_p50":median(both("rss_kib")) if both("rss_kib") else None,
        }
        answers[name] = {k:round(v,6) if isinstance(v,float) else v for k,v in result.items()}
    return answers

if __name__ == "__main__":
    assert __debug__ and len(sys.argv)>1
    for p in map(Path,sys.argv[1:]):
        rows=[json.loads(line) for line in p.read_text().splitlines()]
        seeds=[row["seed"] for row in rows]
        assert seeds in [list(range(13401,13404)),list(range(13431,13439)),list(range(13461,13464))]
        print(json.dumps(dict(seeds=seeds,arms=summarize(rows)),ensure_ascii=False))
