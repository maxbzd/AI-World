"""Validate a fixed cohort: no silent omissions, no travel-to-success substitutions.

Input directory has a subdirectory per world: off (all six), owner/measure/cadence
(the five positive routes only). Negative 158014 uses the independent archived
away.py trace. Outputs one JSON for both outcomes and all matched controls.
"""
import argparse
import json
from pathlib import Path
from audit import need, verify
from summary import case, rows, summary

SEEDS=list(range(158011,158017))
AWAY=158014

def one(path):
    data=rows(path)
    need(len(data)==1, f"expected one result: {path.name}")
    return data[0]

def assemble(root, negative):
    people = [n for n in SEEDS if n != AWAY]
    cases, cli = [], []
    header=None
    all_off=[]
    for seed in SEEDS:
        d=root/str(seed)
        off=one(d/"off")
        need(off["seed"]==seed and off["now"]==96480, f"OFF seed/clock {seed}")
        all_off.append(off)
        if seed==AWAY:
            continue
        zs=rows(d/"measure")
        need(len(zs)==2 and zs[1]["seed"]==seed, f"measurement {seed}")
        head,raw=zs
        if header is None: header=head
        need(head==header, "baseline changed")
        cases.append(case(raw,off,one(d/"cadence")))
        record=one(d/"owner")
        need(record["seed"]==seed, "CLI/seed")
        cli.append(record)
    pos={"header":header,"cases":cases,"cli":cli,"summary":summary(cases)}
    verify(pos,people)
    n=json.loads(negative.read_text())
    need(n["seed"]==AWAY and n["guest"]==6 and n["trip"]==dict(seq=76,t=4004,days=7,city="warsaw"),"negative cause")
    need(n["refusals"]==3 and n["catalog_revision"]==n["rows"]==131 and n["matches_reopened"] is True
         and (n["new_bookings"],n["change_minor"])==(0,0)
         and n["history_sha256"]=="4672321056a75f2b32b79cd558339198588a499fb1142914b1408dac05a04b71","negative evidence")
    return dict(cohort=SEEDS,accepted=people,declined=[AWAY],positive=pos,negative=n,
                off_60d_rows_all_six=sum(d["rows"] for d in all_off),off_all_six=all_off)

if __name__=="__main__":
    p=argparse.ArgumentParser(__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("negative",type=Path)
    ns=p.parse_args()
    print(json.dumps(assemble(ns.root,ns.negative),ensure_ascii=False,indent=2))
