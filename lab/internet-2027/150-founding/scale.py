"""Measure the same fictional world and native CLI sequentially (do not run concurrently)."""
from pathlib import Path
import argparse,json,subprocess,tempfile,sys
from check import run,snap
a=argparse.ArgumentParser();a.add_argument("--game",required=True,type=Path);a.add_argument("--stock",required=True,type=Path);args=a.parse_args();game,stock=args.game.resolve(),args.stock.resolve()
for seed in (150031,150032):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);base=root/"base.db"
        run(stock,"new","--db",base,"--seed",seed,"--residents",250)
        rows={}
        for mode,b,extra in (("stock",stock,[]),("off",game,[]),("on",game,["--founding"])):
            db=root/(mode+".db");run(stock,"fork","--db",base,"--out",db)
            meter="import resource,subprocess,sys,time; t=time.perf_counter(); subprocess.run(sys.argv[1:],check=True,stdout=subprocess.DEVNULL,timeout=180); print(time.perf_counter()-t,resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)"
            sec,rss=subprocess.check_output([sys.executable,"-c",meter,str(b),"run","--db",str(db),"--days","5","--mind","mock","--parallel","0",*extra],text=True,timeout=195).strip().split()
            n,k,h=snap(db);rows[mode]=dict(seconds=float(sec),peak_rss_KiB=int(rss),events=n,agreements_events=k,db_bytes=db.stat().st_size,digest=h)
        assert rows["stock"]["digest"]==rows["off"]["digest"]
        print(json.dumps(dict(seed=seed,residents=250,days=5,results=rows)),flush=True)

