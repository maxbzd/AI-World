"""Serial diagnostics; keep each existing record immutable, exclude lock-wait from budget.
Negative gates are expected results, not accepted runs."""
import argparse, fcntl, json, subprocess, sys, time
from pathlib import Path
BASE=Path(__file__).resolve().parent

def run(args):
    root=args.out.resolve(strict=True);game=args.game.resolve(strict=True)
    jobs=[(179001,7,x) for x in "BC"]+[(s,365,x) for s in range(179101,179113) for x in "ABC"]+[(179210,1095,x) for x in "ABC"]
    for seed,days,arm in jobs:
        name=f"{seed}{arm}.json";f=root/name
        with args.lock.open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            if f.exists():continue
            budget=2700-sum(float(p.read_text()) for p in root.glob("time-*.txt"))
            if budget<=0:print("preregistered budget exhausted",flush=True);return
            st=time.monotonic()
            try:
                r=subprocess.run([sys.executable,str(BASE/"diagnostic.py"),"--game",str(game),"--seed",str(seed),"--days",str(days),"--arm",arm,"--out",str(f)],timeout=budget,capture_output=True,text=True)
                if r.returncode:print(name,r.stderr[-1200:],flush=True);return
                report=json.loads(f.read_text()); print(name,round(time.monotonic()-st,2),report["strict_gate"].get("reason","passed"),flush=True)
            except subprocess.TimeoutExpired:
                print(name,"wall budget expired; incomplete arm; no acceptance",flush=True);return
            finally:
                timefile=root/f"time-{seed}{arm}.txt"
                if not timefile.exists():timefile.write_text(str(time.monotonic()-st))

if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("--game",type=Path,required=True);a.add_argument("--out",type=Path,required=True);a.add_argument("--lock",type=Path,required=True);run(a.parse_args())
