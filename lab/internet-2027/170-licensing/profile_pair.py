"""Linux-only microbenchmark. Compare identical wallets and clocks with zero vs three valid receipts."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

def measure(command):
    # This helper is a fresh small interpreter BEFORE it forks the program being measured.
    # Do not charge RSS inherited from a long-running Python program holding decoded world journals.
    start = time.monotonic_ns()
    with subprocess.Popen(command, stdout=subprocess.DEVNULL) as proc:
        _, status, stats = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        if proc.returncode: raise SystemExit(proc.returncode)
    print(json.dumps(dict(ms=(time.monotonic_ns()-start)//1_000_000,
                          cpu_ms=int(1000*(stats.ru_utime+stats.ru_stime)), rss_kib=stats.ru_maxrss)))

def route(stock, binary, fixture, seed):
    from campaign import Owner, backup, run
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); base=root/"base.db"; on=root/"with-history.db"
        run(stock,"new","--db",base,"--seed",seed,"--residents",16)
        run(binary,"run","--db",base,"--days",14)
        actors=json.loads(run(fixture,"stage",base)[0])
        backup(base,on)
        author,operator=actors["author"],actors["operator"]
        owner=Owner(binary,on)
        now=owner.call(author,{"mode":"init"})["minute"]
        svc={"key":"profile","operator":operator}
        terms=dict(work=1,service=svc,rights=["show"],start=now,end=now+1440,price_minor=7,
                   author_bp=10000,team=[],publisher=None)
        grant=owner.submit(author,"grant",dict(op="grant",terms=terms))["seq"]
        sale=owner.submit(operator,"use",dict(op="use",grant=grant,service=svc,right="show",usage="bench"))["seq"]
        refund=owner.submit(operator,"refund",dict(op="refund",sale=sale))["seq"]
        before=json.loads(run(fixture,"state",base)[0]); after=json.loads(run(fixture,"state",on)[0])
        assert before==after, "world clock, employers and every resident/company wallet must match"
        samples=[]
        for i in range(3):
            for label,src in ([("off",base),("on",on)] if i%2==0 else [("on",on),("off",base)]):
                copy=root/f"{i}-{label}.db"
                backup(src,copy)
                resp=subprocess.check_output([sys.executable,"-I",__file__,"--measure",binary,"run","--db",str(copy),"--days","7"],text=True)
                samples.append(dict(order=len(samples),mode=label,**json.loads(resp)))
        return dict(seed=int(seed),equal_wallets_and_clock=True,license_sequences=[grant,sale,refund],samples=samples)

if __name__=="__main__":
    if len(sys.argv)>2 and sys.argv[1]=="--measure":
        measure(sys.argv[2:])
    else:
        if len(sys.argv)<5:raise SystemExit("profile_pair.py STOCK BIN FIXTURE SEED [SEED ...]")
        binaries=[str(Path(p).resolve()) for p in sys.argv[1:4]]
        for seed in sys.argv[4:]:print(json.dumps(route(*binaries,seed)),flush=True)
