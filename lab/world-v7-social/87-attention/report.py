"""Summarize worlds as paired clusters, not independent posts or inhabitants."""
import argparse
import json
import random
from collections import Counter
from pathlib import Path

from experiment import POLICIES, SERVICES


def compact(data, out):
    # Keep human-readable seeds, counts and full SHA-256 values without repeating
    # each of the field names 84 times in the checked-in evidence.
    fields = sorted(set().union(*(x["metrics"] for x in data)))
    rows = []
    for item in data:
        rows.append([item["seed"],item["mode"],*[item["metrics"].get(k,0) for k in fields],
                     *[item["services"][k] for k in SERVICES],*[item["cost_by_app"][k] for k in SERVICES],
                     item["initial"],item["events"],item["decisions"]])
    headers = ["seed","mode",*fields,*SERVICES,*[k+"_min" for k in SERVICES],"initial","events","decisions"]
    out.write_text("[\n"+",\n".join(json.dumps(x,separators=(",",":")) for x in [headers,*rows])+"\n")


def interval(diffs):
    rng = random.Random(8700)
    n = len(diffs)
    samples = sorted(sum(rng.choices(diffs,k=n))/n for _ in range(10000))
    return [round(samples[i],3) for i in [249,9749]]


def summarize(data):
    blocks = {m:[x for x in data if x["mode"] == m] for m in POLICIES}
    seeds = [w["seed"] for w in blocks["A"]]
    assert len(set(seeds)) == len(seeds) in (4,12)
    assert len(data)==len(POLICIES)*len(seeds)
    assert all([x["seed"] for x in block]==seeds for block in blocks.values())
    totals = {m:sum((Counter(x["metrics"]) for x in b),Counter()) for m,b in blocks.items()}
    off, a = totals["OFF"], totals["A"]
    for mode in POLICIES:
        t = totals[mode]
        print(mode, " ".join(f"{k}={t[k]}" for k in [
            "reads","subscriptions","readers","read_only","no_new_follow","inactive","opted_out_no_actions",
            "follow_repeat7","follow_eligible7","follow_repeat30","follow_eligible30",
            "read_repeat7","read_eligible7","read_repeat30","read_eligible30",
            "authors","no_audience","no_reads","top","unique_author_pairs","account_pairs",
            "read_minutes","total_minutes","reader_topics","favorite_readers","meetings","rest",
            "hobby","work_days","both","overrun","publish_minutes","posts","external_estimate","estimated_likes"]))
        if mode == "OFF":
            continue
        print("services",dict(sum((Counter(x["services"]) for x in blocks[mode]), Counter())))
        print("minutes",dict(sum((Counter(x["cost_by_app"]) for x in blocks[mode]), Counter())))
        paired = [(x["metrics"],y["metrics"]) for x,y in zip(blocks[mode],blocks["A"])]
        diffs = [x["follow_repeat7"]-y["follow_repeat7"] for x,y in paired]
        worst = min((100*(x["metrics"]["meetings"]/y["metrics"]["meetings"]-1),x["seed"],
                     y["metrics"]["meetings"],x["metrics"]["meetings"])
                    for x,y in zip(blocks[mode],blocks["OFF"]))
        failed = {
            "meetings":100*t["meetings"] < 95*off["meetings"],
            "rest":100*t["rest"] < 95*off["rest"],
            "win7":2*sum(n>0 for n in diffs)<=len(seeds),
            "return30": t["follow_repeat30"] < a["follow_repeat30"],
            "rate7":t["follow_repeat7"]*a["total_minutes"] < a["follow_repeat7"]*t["total_minutes"],
            "readers":t["readers"] < a["readers"],
            "themes":t["reader_topics"] < a["reader_topics"],
            "top":t["top"]*a["reads"] > a["top"]*t["reads"],
        }
        print("gates failed",[k for k,v in failed.items() if v],
              "wins7",sum(n>0 for n in diffs),"7/h",round(60*t["follow_repeat7"]/t["total_minutes"],3),
              "mean diff 7 vs A",round(sum(diffs)/len(seeds),3),"95% paired bootstrap",interval(diffs),
              "worst meetings vs OFF",worst)
    print("E−C",[totals["E"][k]-totals["C"][k] for k in ("reached","follow_repeat7","reader_topics")])


if __name__=="__main__":
    args = argparse.ArgumentParser()
    args.add_argument("worlds",type=Path)
    args.add_argument("--compact",type=Path)
    a = args.parse_args()
    rows = json.loads(a.worlds.read_text())
    summarize(rows)
    if a.compact:
        compact(rows,a.compact)
