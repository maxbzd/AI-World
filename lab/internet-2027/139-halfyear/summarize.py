"""Audit saved *control* evidence. A complete stock A/A matrix does not accept a month."""
import argparse
import json
import re
import statistics
import sys
from pathlib import Path
from halfyear import END, Invalid, require

HEX = re.compile(r"[0-9a-f]{64}\Z")
def positive(v):return type(v) is int and v>0
def nonnegative(v):return type(v) is int and v>=0

def check_pair(r,index,holdout=False):
    require(r["scope"]=="native-identical-control" and r["halfyear_accepted"] is False,"wrong scope")
    require(type(r["seed"]) is int and r["seed"]==(149000 if holdout else 139000)+index,"unexpected seed")
    residents=500 if index==12 else 8
    require(r["residents"]==residents and len(r["sides"])==2,"missing or wrong world")
    a,b=r["sides"];h=r["binary_sha256"]
    require(len(h)==2 and h[0]==h[1] and isinstance(h[0],str) and HEX.fullmatch(h[0]),"wrong binary pair")
    require(HEX.fullmatch(r["initial_journal"]) and a["journal"]!=r["initial_journal"],"missing initial state")
    for x in (a,b):
        require(x["now"]==END and positive(x["pack_hash"]) and x["events"]>residents+1 and HEX.fullmatch(x["journal"]),"incomplete half-year")
        require(positive(x["save_bytes"]) and positive(x["run_ms"]) and nonnegative(x["reopen_ms"]),"missing native measurements")
        require(re.fullmatch("[0-9a-f]{16}",x["native_state"]),"missing native replay")
        m=x["metrics"]
        require(all(nonnegative(n) for n in m.values()) and m["resolved"]>0 and m["resolved"]>=m["refused"]+m["optional_actions"],"impossible action counts")
        require((m["optional_actions"]==0)==(m["optional_minutes"]==0),"impossible leisure minutes")
        if m["optional_actions"]:
            w=x["witnesses"]["optional"]
            require(1<=w[0]<=x["events"] and 0<=w[1]<=END and positive(w[2]) and positive(w[5]),"invalid optional witness")
        if m["refused"]:
            w=x["witnesses"]["refused"]
            require(1<=w[0]<=x["events"] and 0<=w[1]<=END and positive(w[2]),"invalid refusal witness")
    require(r["same_history"] is True and all(a[k]==b[k] for k in ("events","pack_hash","journal","native_state","metrics","witnesses","ordinary_examples")),"A/A mismatch")
    if index==1 and not holdout:
        c=r["mutation"]
        require(c and c["detected"] is True and 1<=c["altered_seq"]<=a["events"] and HEX.fullmatch(c["journal"]) and c["journal"]!=a["journal"],"negative control absent or ineffective")
    return a,b

def summarize(rows):
    require(isinstance(rows,list) and len(rows)>0,"empty sample")
    seen=set(); sides=[]; hashes=set(); packs=set(); initial=set(); final=set()
    for row in rows:
        index=row["seed"]-139000
        require(1<=index<=12 and index not in seen,"invalid or duplicate seed")
        seen.add(index); a,b=check_pair(row,index)
        require(row['initial_journal'] not in initial and a['journal'] not in final, 'world history reused for a different seed')
        initial.add(row['initial_journal']);final.add(a['journal'])
        hashes.add(row["binary_sha256"][0]);packs.add(a["pack_hash"]);sides+= [a,b]
    require(len(hashes)==len(packs)==1,"mixed packs/binaries in one group")
    measured=[x["run_ms"] for x in sides]; sizes=[x["save_bytes"] for x in sides]
    return dict(scope="stock A/A, no interventions, not month acceptance",pairs=len(seen),
        missing=sorted(set(range(1,13))-seen),world_runs=len(sides),
        includes_500=12 in seen,complete_control_group=seen==set(range(1,13)),
        run_ms_min_median_max=[min(measured),statistics.median(measured),max(measured)],
        save_bytes_range=[min(sizes),max(sizes)],events_single_side=sum(x["events"] for x in sides[::2]),
        resolved_single_side=sum(x["metrics"]["resolved"] for x in sides[::2]),
        refusals_single_side=sum(x["metrics"]["refused"] for x in sides[::2]),
        optional_minutes_single_side=sum(x["metrics"]["optional_minutes"] for x in sides[::2]),
        scheduled_after_endpoint_single_side=sum(x["metrics"]["scheduled_after_endpoint"] for x in sides[::2]),
        halfyear_accepted=False)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("jsonl",type=Path);p.add_argument("--require-all-pairs",action="store_true");a=p.parse_args()
    try:
        r=summarize([json.loads(l) for l in a.jsonl.read_text().splitlines() if l.strip()])
        print(json.dumps(r,indent=2))
        sys.exit(2 if a.require_all_pairs and r["missing"] else 0)
    except (Invalid,ValueError,TypeError,KeyError,OSError) as e:
        print("BLOCKED:",e,file=sys.stderr);sys.exit(2)
