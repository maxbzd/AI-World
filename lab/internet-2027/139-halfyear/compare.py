"""Compare a pinned four-module OFF runtime with stock, anchored to the captured A/A series.
This only measures OFF compatibility; it cannot grant June acceptance.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path
from halfyear import require, Invalid
from summarize import check_pair, HEX

SEMANTIC=("now","pack_hash","journal","events","native_state","metrics","witnesses","ordinary_examples")

def contrast(controls, ab):
    references={r["seed"]:r for r in controls}
    require(len(references)==len(controls) and controls and ab,"missing/duplicate reference sample")
    for c in controls:check_pair(c,c["seed"]-139000)
    pairs=[]; hashes=set(); observed=set()
    for r in ab:
        seed=r["seed"];require(seed in references and seed not in observed,"no matching unique A/A control")
        observed.add(seed); c=references[seed]
        require(r["scope"]=="native-contrast" and r["halfyear_accepted"] is False and r["residents"]==c["residents"] and
                r["initial_journal"]==c["initial_journal"],"pair does not share the original world")
        h=r["binary_sha256"]
        require(len(h)==2 and h[0]==c["binary_sha256"][0] and h[1]!=h[0] and HEX.fullmatch(h[1]),"wrong contrast binaries")
        hashes.add(tuple(h))
        a,b=r["sides"]
        require(all(a[k]==c["sides"][0][k] for k in SEMANTIC),"baseline rerun no longer matches saved control")
        require(b["now"]==a["now"] and b["pack_hash"]==a["pack_hash"] and b["save_bytes"]>0 and b["run_ms"]>0 and
                b["events"]>r["residents"] and HEX.fullmatch(b["journal"]) and b["metrics"]["resolved"]>0,"incomplete candidate")
        changed=[k for k in SEMANTIC if a[k]!=b[k]]
        require((not changed) == r["same_history"],"incorrect claimed equivalence")
        pairs.append(dict(seed=seed,residents=r["residents"],changed=changed,
            run_ms=[a["run_ms"],b["run_ms"]],save_bytes=[a["save_bytes"],b["save_bytes"]],
            refusal_delta=b["metrics"]["refused"]-a["metrics"]["refused"],
            optional_minutes_delta=b["metrics"]["optional_minutes"]-a["metrics"]["optional_minutes"]))
    require(len(hashes)==1,"multiple candidates in comparison")
    return dict(scope="four candidate modules OFF vs native base; not six-month integration acceptance",
        measured_pairs=len(pairs),missing=sorted(set(range(139001,139013))-observed),
        changed_pair_count=sum(bool(p["changed"]) for p in pairs),
        median_paired_run_delta_ms=statistics.median(b-a for p in pairs for a,b in [p["run_ms"]]),
        table=sorted(pairs,key=lambda p:p["seed"]),halfyear_accepted=False)

def load(path):return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("controls",type=Path);p.add_argument("contrasts",type=Path);p.add_argument("--require-all-pairs",action="store_true")
    a=p.parse_args()
    try:
        r=contrast(load(a.controls),load(a.contrasts));print(json.dumps(r,indent=2))
        sys.exit(2 if r["changed_pair_count"] or (a.require_all_pairs and r["missing"]) else 0)
    except (Invalid,OSError,ValueError,KeyError,TypeError) as exc:
        print("BLOCKED:",exc,file=sys.stderr);sys.exit(2)
