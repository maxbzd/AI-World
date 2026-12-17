"""Falsification: can the different observation times alone change the control?"""
import argparse
import json
import sqlite3
import tempfile
from pathlib import Path
from measure import history, run


def compare(root, args, sample):
    seed=sample["seed"]
    old=root/"old.db"
    fixture=root/"assigned.db"
    run([args.stock,"new","--db",old,"--seed",str(seed),"--residents","16"])
    run([args.stock,"run","--db",old,"--days","7","--mind","mock"])
    run([args.bin/"examples/housing158_lab",old,fixture,"setup"])
    # Fresh R6 process at each point, same mock brain and no prefetch as route.rs.
    controls={}
    for mode in ["visit","move"]:
        path=root/f"{mode}.db"
        with sqlite3.connect(fixture) as a, sqlite3.connect(path) as b:
            a.backup(b)
        prev=sample[mode]["actors"]["now"]
        for state in sample[mode]["snapshots"]:
            days,rest=divmod(state["time"]-prev,1440)
            assert days>0 and not rest
            run([args.bin/"aiworld","run","--db",path,"--days",str(days),
                 "--parallel","0","--mind","mock"])
            prev=state["time"]
        controls[mode]=history(path)
    assert controls["visit"]["sha256"]==sample["control"]["sha256"]
    print(json.dumps(dict(seed=seed,**controls)),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--stock",type=Path,required=True)
    p.add_argument("--bin",type=Path,required=True)
    p.add_argument("measurement",type=Path)
    args=p.parse_args()
    for line in args.measurement.read_text().splitlines():
        sample=json.loads(line)
        if "seed" in sample:
            with tempfile.TemporaryDirectory(prefix="housing-cadence-") as d:
                compare(Path(d),args,sample)
