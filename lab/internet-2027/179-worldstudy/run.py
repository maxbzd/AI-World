"""Run preregistered matched triples using a pinned, already-built native host."""
import argparse, collections, hashlib, json, os, re, sqlite3, subprocess, tempfile, time
from contextlib import closing
from pathlib import Path
from observe import observe, file_digest, need

MEASURED="d5ab6783129c19cc0ca1d48699daa84a38ccc3982d43de2483bed2cbb709d94a"
PROFILES={"A":("empty",False),"B":("empty",True),"C":("modern",True)}


def shell(binary,*cmd):
    run=subprocess.run([str(binary),*map(str,cmd)],timeout=1800,capture_output=True,text=True)
    if run.returncode: raise RuntimeError(f"{cmd[0]} rejected ({run.returncode}): {run.stderr[-600:]}")
    return run.stdout


def shelf(binary,p,pack,mode):
    v=json.loads(shell(binary,"catalog","--db",p,"--pack",pack,"--world-id","experiment-copy-179"))
    need(v["shelf"]["mode"]==mode and v["shelf"]["simulation"] is True,"wrong catalog")
    return dict(live=len(v["shelf"]["apps"]),eligibility=dict(collections.Counter(x["eligibility"] for x in v["developer_only"])))


def measured(binary,pack,seed,days,*,split=False,arms="ABC"):
    need(days>0 and seed>0 and len(set(arms))==len(arms) and set(arms)<=set(PROFILES),"invalid run")
    output={}
    for arm in arms:
        mode,on=PROFILES[arm]
        with tempfile.TemporaryDirectory(prefix="worldstudy179-") as tmp:
            db=Path(tmp)/"fresh.db"
            t=time.monotonic()
            shell(binary,"new","--db",db,"--catalog",mode,"--pack",pack,"--residents",12,"--seed",seed)
            initial=observe(db,seed,0)
            start_shelf=shelf(binary,db,pack,mode)
            days_done=0
            while days_done<days:
                step=min(days-days_done,182 if split and not days_done else 365)
                shell(binary,"run","--db",db,"--pack",pack,"--days",step,"--mind","mock","--parallel",0,*(["--founding"] if on else []))
                days_done+=step
            result=observe(db,seed,days)
            need(initial["initial_sha256"]==result["initial_sha256"],"generation drift")
            size=db.stat().st_size
            with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as c:
                expected=dict(c.execute("select kind,count(*) from events group by kind"))
            report=shell(binary,"report","--db",db,"--pack",pack,"--sample",0)
            rows=re.findall(r"^  (\S+)\s+(\d+)\s*$",report,re.MULTILINE)
            actual={k:int(v) for k,v in rows}
            state=re.search(r"Слепок состояния: ([a-f0-9]{16})",report)
            need(state and len(rows)==len(actual) and actual==expected,"native replay coverage")
            end_shelf=shelf(binary,db,pack,mode)
            after=observe(db,seed,days)
            need(result==after,"read-only lenses altered journal")
            need(on or result["counts"]["founding_actions"]==0,"OFF committed founding receipt")
            result.update(profile=arm,founding=on,start_shelf=start_shelf,end_shelf=end_shelf,state=state.group(1),
                          secs=round(time.monotonic()-t,3),db_bytes=size)
            output[arm]=result
    need(len({v["initial_sha256"] for v in output.values()})==1,"unmatched initial cohort")
    return dict(schema=1,seed=seed,days=days,residents=12,binary=file_digest(binary),scope="selected-product-layer-not-november",worlds=output)


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--game",type=Path,required=True)
    a.add_argument("--sha256",default=MEASURED,help="Trusted hash from independently verified build")
    a.add_argument("--pack",type=Path,default=Path("data/world/kyiv-2019"))
    a.add_argument("--seed",type=int,required=True);a.add_argument("--days",type=int,required=True)
    a.add_argument("--split",action="store_true");a.add_argument("--output",type=Path,required=True)
    a.add_argument("--arms",default="ABC",help="For targeted diagnostic; summary requires all three.")
    args=a.parse_args();binary=args.game.resolve(strict=True);pack=args.pack.resolve(strict=True)
    need(not args.output.exists(),"refuse to overwrite results")
    need(file_digest(binary)==args.sha256,"native build hash differs")
    result=measured(binary,pack,args.seed,args.days,split=args.split,arms=args.arms)
    with args.output.open("x") as f:json.dump(result,f,ensure_ascii=False,indent=2);f.write("\n")

if __name__=="__main__":main()
