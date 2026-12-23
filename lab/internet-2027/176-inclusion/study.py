"""Reproduce stock/OFF/A/A, restart and ON observations on new, private profiles."""
import argparse, collections, json, os, statistics, subprocess, tempfile, time
from pathlib import Path
from audit import report


def run(binary, root, dest, seed, size, days, on):
    env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")}
    if on: env["AIWORLD_NET_INCLUSION"]="1"
    def call(*args):
        return subprocess.run([str(binary),*map(str,args)],cwd=root,env=env,check=True,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True).stdout
    call("new","--db",dest,"--residents",size,"--seed",seed)
    start=time.monotonic()
    for n in days: call("run","--db",dest,"--days",n,"--mind","mock","--parallel",0)
    seconds=round(time.monotonic()-start,3)
    state=call("report","--db",dest,"--sample",0).splitlines()[0].split()[-1]
    data=report(dest);data.update(state_digest=state,run_seconds=seconds)
    return data

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock",type=Path,required=True);parser.add_argument("--candidate",type=Path,required=True)
    parser.add_argument("--root",type=Path,default=Path.cwd());parser.add_argument("--seed",type=int,nargs="+",default=[176011,176029,176047])
    parser.add_argument("--residents",type=int,default=16);parser.add_argument("--days",type=int,default=35)
    args=parser.parse_args()
    if args.residents<1 or args.days<2: parser.error("need >=1 resident and >=2 days")
    stock, candidate, root=map(Path.resolve,[args.stock,args.candidate,args.root])
    for seed in args.seed:
        with tempfile.TemporaryDirectory(prefix="aw176-") as tmp:
            runs={}
            split=max(1,args.days//14*7)
            for mode,exe,days,on in [("stock",stock,[args.days],False),("off",candidate,[args.days],False),
                ("on",candidate,[args.days],True),("repeat",candidate,[args.days],True),
                ("restart",candidate,[split,args.days-split],True)]:
                runs[mode]=run(exe,root,Path(tmp)/(mode+".sqlite"),seed,args.residents,days,on)
            def same(a,b):return all(runs[a][key]==runs[b][key] for key in ("events_seq_sha256","state_digest","end","world_pack_hash"))
            checks={"off_stock":same("off","stock"),"repeat":same("on","repeat"),"restart":same("on","restart")}
            print(json.dumps(dict(seed=seed,checks=checks,stock=runs["stock"],on=runs["on"],times={k:r["run_seconds"] for k,r in runs.items()},
                witnesses={k:{j:r[j] for j in ("events_seq_sha256","state_digest")} for k,r in runs.items()}),
                ensure_ascii=False,sort_keys=True),flush=True)
            if not all(checks.values()):raise SystemExit("Negative result: see recorded witnesses")
if __name__=="__main__":main()
