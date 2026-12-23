"""POSIX batch diagnostics. One native simulation at a time. Never turn a failure into acceptance."""
import argparse,fcntl,json,math,os,signal,subprocess,sys,time
from pathlib import Path
from audit import envelope
from observe import need
BASE=Path(__file__).resolve().parent

def remaining(root):
    times=[float(p.read_text()) for p in root.glob("time-*.txt")]
    need(all(math.isfinite(t) and t>=0 for t in times),"invalid budget ledger")
    return max(0,2700-sum(times))

def validate_saved(p,seed,days,arm):
    r=envelope(json.loads(p.read_text()))
    need((r["seed"],r["days"],r["arm"],r["split"])==(seed,days,arm,False),"checkpoint belongs to another run")
    return r

def execute(cmd,timeout):
    with subprocess.Popen(cmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True) as p:
        try:_,err=p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            # Parent and its R6 child share only this isolated process group.
            os.killpg(p.pid,signal.SIGKILL);p.communicate();raise
        if p.returncode:raise RuntimeError(f"diagnostic failed ({p.returncode}): {err[-1400:]}")

def run(args):
    root=args.out.resolve(strict=True);game=args.game.resolve(strict=True)
    jobs=[(179001,7,x) for x in "ABC"]+[(s,365,x) for s in range(179101,179113) for x in "ABC"]+[(179210,1095,x) for x in "ABC"]
    for seed,days,arm in jobs:
        key=f"{seed}{arm}"; dest=root/(key+".json")
        with args.lock.open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            # If the previous controller disappeared, never silently reset its runtime budget.
            leases=list(root.glob("active-179*.json"))
            need(not leases,"unfinished attempt; preserve it and reconcile its elapsed time before retry")
            if dest.exists():validate_saved(dest,seed,days,arm);continue
            budget=remaining(root)
            if budget<0.001:raise SystemExit("preregistered budget exhausted; no acceptance")
            tag=f"{key}-{time.time_ns()}";lease=root/("active-"+tag+".json");tmp=root/(tag+".partial")
            st=time.monotonic()
            with lease.open("x") as f:json.dump(dict(seed=seed,arm=arm,days=days,wall_start=time.time(),remaining=budget),f)
            try:
                execute([sys.executable,str(BASE/"diagnostic.py"),"--game",str(game),"--seed",str(seed),"--days",str(days),"--arm",arm,"--out",str(tmp)],budget)
                r=validate_saved(tmp,seed,days,arm); os.link(tmp,dest);tmp.unlink()
                print(key,r["strict_gate"],flush=True)
            finally:
                # Every attempt, including failed retries, gets its own cost. No overwrite.
                with (root/("time-"+tag+".txt")).open("x") as f:f.write(str(time.monotonic()-st))
                lease.unlink()
if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("--game",type=Path,required=True);a.add_argument("--out",type=Path,required=True);a.add_argument("--lock",type=Path,required=True);run(a.parse_args())
