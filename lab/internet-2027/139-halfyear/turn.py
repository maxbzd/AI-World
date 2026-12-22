"""Three actual one-day CLI advances per arm, separate from six-month throughput.
Includes native process startup, reopen, simulated day and save; not UI frame latency.
"""
import argparse
import contextlib
import json
from pathlib import Path
import sqlite3
import tempfile
from halfyear import runner, fork_copy, require, filehash, scan

def turns(stock,candidate,pack,n,seed):
    with tempfile.TemporaryDirectory(prefix="h139-turn-") as temp:
        tmp=Path(temp);origin=tmp/"origin.db"
        runner(stock,pack,tmp,120)("new",origin,"--residents",n,"--seed",seed)
        origin_id=scan(origin,seed,n,0)["journal"]
        sides=[]
        for i,b in enumerate((stock,candidate)):
            db=tmp/f"{i}.db";fork_copy(origin,db);run=runner(b,pack,tmp,120)
            samples=[]
            for day in (1,2,3):
                _,ms=run("run",db,"--days",1,"--parallel",0,"--mind","mock")
                with contextlib.closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as c:
                    now=int(c.execute("select value from meta where key='now'").fetchone()[0])
                    require(now==day*1440,"turn failed to advance one calendar day")
                    events=c.execute("select count(*) from events").fetchone()[0]
                samples.append(dict(day=day,run_ms=ms,events=events,save_bytes=db.stat().st_size))
            h=scan(db,seed,n,3*1440)["journal"];sides.append(dict(samples=samples,journal=h))
        return dict(seed=seed,residents=n,start_journal=origin_id,binaries=[filehash(stock),filehash(candidate)],
                    scope="three one-day turns from a fresh January world, CLI end-to-end; not UI latency",sides=sides,
                    same_history=sides[0]["journal"]==sides[1]["journal"])

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("stock",type=Path);p.add_argument("candidate",type=Path);p.add_argument("pack",type=Path);a=p.parse_args()
    results=[turns(a.stock.resolve(),a.candidate.resolve(),a.pack.resolve(),n,seed) for n,seed in [(8,139001),(500,139012)]]
    print(json.dumps(results,indent=2));raise SystemExit(0 if all(x["same_history"] for x in results) else 2)
