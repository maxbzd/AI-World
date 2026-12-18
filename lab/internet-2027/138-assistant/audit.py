"""Read-only review of the exported synthetic cases: python3 audit.py evidence
Self-heal nothing: missing rows, duplicate variants and changed quotes fail closed.
This checks exported claims, NOT the engine or database itself; use verify.py/join.sh for those.
"""
import copy
import json
from collections import Counter
from pathlib import Path
import sys

SETS = {"holdout": range(138101, 138109), "fresh": range(138201, 138205)}
# Price (minor units), duration for opening-day catalog, no course pass.
TERMS = {"video": (0,45), "practice": (0,90), "book": (0,75), "mentor": (35000,90),
         "course": (15000,90), "conference": (45000,210)}
READ = {"search":5, "explain":8, "compare":10, "draft":12}

def need(ok, message):
    if not ok:
        raise ValueError(message)

def check(name, cards, weeks):
    seeds = SETS[name]
    need(len(cards)==40 and {c["id"] for c in cards}==set(range(40)), "card set")
    need(Counter(c["seed"] for c in cards)==Counter({s:40//len(seeds) for s in seeds}), "world set")
    need(len({json.dumps(c["question"],sort_keys=True) for c in cards})==40, "duplicate question")
    score=Counter()
    for row in cards:
        q=row["question"]
        valid=[(f,*TERMS[f]) for f in q["formats"] if TERMS[f][0]<=q["budget_minor"]
               and TERMS[f][1]+READ[q["task"]]<=q["minutes"]]
        def key(item):
            f,p,t=item
            return {"fastest":(t,p,f), "longest":(-t,p,f), "cheapest":(p,t,f)}[q["goal"]]
        first=valid[0][0] if valid else None
        cheap=min(valid,key=lambda e:(e[1],e[2],e[0]))[0] if valid else None
        best=min(valid,key=key)[0] if valid else None
        need((first,cheap,best,best)==(row["A"],row["B"],row["C"],row["right"]), "oracle mismatch")
        for label in "ABC":
            score[label]+=int(row[label]==best)
    arms={"stock","off","queue","repeat","decline"}
    need(Counter((r["seed"],r["variant"]) for r in weeks)==
         Counter((s,a) for s in seeds for a in arms), "missing/duplicate week")
    for seed in seeds:
        runs={r["variant"]:r for r in weeks if r["seed"]==seed}
        need(len({r["actor"] for r in runs.values()})==1, "mixed actor")
        for a,b in [("stock","off"),("queue","repeat")]:
            need(runs[a]["digest"]==runs[b]["digest"] and runs[a]["rows"]==runs[b]["rows"],
                 "nonidentical replay")
        for arm,r in runs.items():
            if arm in {"queue","repeat"}:
                need(len(r["turn"])==1 and r["receipt"]<r["player"]<r["turn"][0]["seq"],
                     "unearned execution")
            else:
                need(not r["turn"] and "player" not in r, "phantom player turn")
            if arm in {"queue","repeat","decline"}:
                need(r["read"]==10, "consultation time")
    return dict(score)

def load(folder, dataset, kind):
    return [json.loads(x) for x in (folder/f"{dataset}-{kind}.jsonl").read_text().splitlines()]

if __name__=="__main__":
    folder=Path(sys.argv[1])
    for split in SETS:
        c,w=load(folder,split,"tasks"),load(folder,split,"weeks")
        print(split,check(split,c,w))
        def picked(rows, arm):
            return next(r for r in rows if r["variant"]==arm)
        for key,damage in [
            ("missing",lambda cs,ws:cs.pop()),
            ("forged oracle",lambda cs,ws:cs[0].update(C="fake",right="fake")),
            ("wrong actor",lambda cs,ws:picked(ws,"off").update(actor=-1)),
            ("unequal OFF",lambda cs,ws:picked(ws,"off").update(digest="bad")),
            ("lost time",lambda cs,ws:picked(ws,"queue").update(read=0)),
            ("unearned execution",lambda cs,ws:picked(ws,"queue")["turn"][0].update(seq=0)),
            ("ignored refusal",lambda cs,ws:picked(ws,"decline").update(turn=[{}]))]:
            cs,ws=copy.deepcopy(c),copy.deepcopy(w)
            damage(cs,ws)
            try:
                check(split,cs,ws)
            except ValueError:
                continue
            raise ValueError("mutation escaped: "+key)
        print("7 evidence-only negative controls rejected")
