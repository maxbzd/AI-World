"""Two independently assembled worktrees + untouched engine, synthetic files only."""
import argparse, hashlib, json, os, shutil, sqlite3, subprocess
from pathlib import Path
from assemble import BASE, HERE, assemble, git

def logical(db):
    # No writes even to the synthetic source. Row counts + SHA of ordered SQLite
    # values, not the file container (SQLite free pages need not be identical).
    with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
        answer={}
        for table,order in [("events","seq"),("meta","key")]:
            h=hashlib.sha256(); n=0
            for row in c.execute(f"SELECT * FROM {table} ORDER BY {order}"):
                h.update((json.dumps(row,separators=(",",":"),ensure_ascii=False)+"\n").encode());n+=1
            answer[table]={"count":n,"sha256":h.hexdigest()}
        return answer

def check(ok,msg):
    if not ok: raise ValueError(msg)

def run(repo,out,seeds):
    out.mkdir(exist_ok=False)
    target=Path(os.environ.get("CARGO_TARGET_DIR",out/"target")).resolve()
    env={**os.environ,"CARGO_TARGET_DIR":str(target),"CARGO_INCREMENTAL":"0","CARGO_BUILD_JOBS":"1","CARGO_PROFILE_DEV_DEBUG":"0","CARGO_PROFILE_TEST_DEBUG":"0"}
    def example(root,name,*args):
        raw=subprocess.check_output(["cargo","run","--locked","--quiet","-p","aiworld-core","--example",name,"--",*map(str,args)],cwd=root,env=env,text=True)
        return json.loads(raw)
    base=out/"base"
    git(repo,"clone","--shared","--no-checkout",str(repo),str(base))
    git(base,"sparse-checkout","set","core","app","server","lab","data/world/kyiv-2019","data/world/cities","data/taxonomy","data/initiative-needs","data/initiative-needs-atlas",".cargo")
    git(base,"checkout","--detach",BASE)
    shutil.copyfile(HERE/"off198.rs",base/"core/examples/off198.rs")
    controls={}
    for seed in seeds:
        path=out/f"base-{seed}.db"
        controls[seed]=[example(base,"off198",path,seed),logical(path)]
    reports=[]
    for copy in ("first","second"):
        joint=out/copy
        assemble(repo,joint)
        worlds=[]
        for seed in seeds:
            p=out/f"{copy}-{seed}.db"
            off=[example(joint,"off198",p,seed),logical(p)]
            check(off==controls[seed],f"off differs from base, {seed}")
            worlds.append(p)
        records=[]
        for i,j in [(0,1),(1,0),(0,0)]:
            dest=out/f"{copy}-{i}-{j}"
            report=example(joint,"joint198",worlds[i],dest,worlds[j])
            check(i!=j or report["same_id_control"],"foreign collision not exercised")
            records.append([report,logical(dest/"world.db"),logical(dest/"other.db")])
        for seed,p in zip(seeds,worlds): check(logical(p)==controls[seed][1],"input modified")
        reports.append(records)
    check(reports[0]==reports[1],"joint copies diverged")
    result={"controls":controls,"fresh_copies":2,"runs_per_copy":3,"matches":reports[0]}
    (out/"result.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    print("Two copies agree. Base/off snapshots and event/meta rows agree. Report:",out/"result.json")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--repo",required=True,type=Path);p.add_argument("--out",required=True,type=Path);p.add_argument("--seeds",default=[198101,198102],nargs=2,type=int)
    a=p.parse_args();check(a.seeds[0]!=a.seeds[1],"two different seeds required");run(a.repo.resolve(),a.out.resolve(),a.seeds)
