"""Linux-only paired CLI process time/RSS, not a GUI or long-term scalable-world benchmark."""
import argparse,json,os,subprocess,tempfile,time
from pathlib import Path
from audit import report
ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--stock",required=True,type=Path);ap.add_argument("--candidate",required=True,type=Path)
a=ap.parse_args()
if not hasattr(os,"wait4"):raise SystemExit("Linux wait4 required for per-child RSS; no synthetic number")
env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")}; results=[]
for j,seed in enumerate([176401,176403,176409]):
    cases=[("stock",a.stock,env),("off",a.candidate,env),("on",a.candidate,{**env,"AIWORLD_NET_INCLUSION":"1"})]
    trial={}
    with tempfile.TemporaryDirectory(prefix="aw176-cost-") as tmp:
        # Rotate order to avoid always warming caches for the candidate.
        for mode,exe,vars in cases[j:]+cases[:j]:
            db=Path(tmp)/(mode+".sqlite");cmd=str(exe.resolve())
            subprocess.run([cmd,"new","--db",str(db),"--seed",str(seed),"--residents","48"],env=vars,check=True,stdout=subprocess.DEVNULL)
            start=time.monotonic()
            with subprocess.Popen([cmd,"run","--db",str(db),"--days","14","--parallel","0"],env=vars,stdout=subprocess.DEVNULL) as p:
                _,st,usage=os.wait4(p.pid,0);p.returncode=os.waitstatus_to_exitcode(st)
                if p.returncode: raise RuntimeError(("run",p.returncode))
            ms=round((time.monotonic()-start)*1e3,1);r=report(db)
            trial[mode]=dict(milliseconds=ms,peak_rss_kib=usage.ru_maxrss,events_sha256=r["events_seq_sha256"],attempts=r["groups"]["all"]["attempts"],db_bytes=db.stat().st_size)
        if trial["stock"]["events_sha256"]!=trial["off"]["events_sha256"] or not trial["on"]["attempts"]: raise RuntimeError("missing paired evidence")
        results.append({"seed":seed,"n":48,"days":14,"cases":trial})
print(json.dumps(results,indent=2))
