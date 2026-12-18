"""Run the real, pinned #140-145 one-world pipeline and snapshot its SQLite log.
Accept non-shallow git checkout containing every manifest SHA. Never merge siblings.
Inputs are executable, trusted repository test sources, not a production upgrade.
Use a new/empty output directory. Emits native paused exports for tradecheck.py.
"""
from pathlib import Path
import argparse, hashlib, json, os, runpy, sqlite3, subprocess, sys, tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"scripts"))
from tradecheck import journal_row

def bind_export(path,mix):
    """Only the producer binds a freshly exported, already verified R6 save."""
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as conn:
        clock=conn.execute("select value from meta where key='now'").fetchone()
        if clock!=(str(mix["through"]),): raise ValueError("export clock differs from native reopen")
        h=hashlib.sha256(); revision=None
        for row in conn.execute("select seq,t,kind,subject,payload from events order by seq"):
            revision=row[0];h.update(journal_row(row))
        if revision!=mix["final_revision"]: raise ValueError("export revision differs from native reopen")
        mix.update(format="r6-tradecheck-2",journal_sha256=h.hexdigest())
LAB = "lab/internet-2027/144-reputation"
def run(*args, cwd=None, env=None):
    return subprocess.check_output(args, cwd=cwd, env=env, text=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo",type=Path); p.add_argument("output",type=Path)
    p.add_argument("--seeds",type=int,nargs="+",required=True)
    p.add_argument("--mixed",action="store_true",help="also run 180-day mixed R6 capture on the cancellation path")
    p.add_argument("--mixed-mode",choices=("cancel","partial"),default="cancel",help="native full or fractional refund at the start of the long series")
    a=p.parse_args(); repo=a.repo.resolve(); out=a.output.resolve()
    out.mkdir(exist_ok=False,parents=True)
    pin=json.loads((HERE/"manifest.json").read_text())["dependencies"]["144"]
    with tempfile.TemporaryDirectory(prefix="tradecheck-stage-") as tmp:
        tmp=Path(tmp); tree=tmp/"head"; dst=tmp/"joint"; dst.mkdir()
        run("git","worktree","add","--detach","--no-checkout",str(tree),pin,cwd=repo)
        try:
            cwd=Path.cwd(); os.chdir(tree)
            try:
                fn=tmp/"prepare144.py"; fn.write_text(run("git","show",f"HEAD:{LAB}/joint.py"))
                runpy.run_path(str(fn))["prepare"](dst)
            finally: os.chdir(cwd)
            joint=dst/"lab/internet-2027/143-delivery/joint.rs"
            code=joint.read_text()
            anchor='    println!(\n        "CASE145 {}",'
            if code.count(anchor)!=1: raise ValueError("unexpected observation site")
            # Only after the original assertions and the second native Sim::open.
            # Snapshot all committed rows consistently, including WAL. Do not copy
            # the SQLite main file alone. No change to the gameplay transaction.
            joint.write_text(code.replace(anchor,'''    db.execute("VACUUM INTO ?1", [std::env::var("TRADECHECK_DB")?])?;
'''+anchor))
            if a.mixed:
                # Test-only read of absolute physical stock, including unlisted
                # lots. A missing offer is not a zero-stock observation.
                with (dst/"core/src/stores/mod.rs").open("a") as storefront:
                    storefront.write("""
#[doc(hidden)]
pub fn tradecheck_physical_stock(world: &World, lot_id: i64) -> Option<u16> {
    world.stores.lots.get(&lot_id).map(|lot| lot.remaining)
}
""")
                code=joint.read_text(); tail='    Ok(())\n}'; pos=code.index('"CASE145 {}"')
                stop=code.index(tail,pos)
                code=code[:stop]+'''    if std::env::var_os("TRADECHECK_LONG_DB").is_some() {
                    tradecheck_long(reload,&dir.db(),0)?;
                }
'''+code[stop:]
                joint.write_text(code+"\n"+(HERE/"mixed.rs").read_text())
            cmd=["cargo","test","--locked","--offline","-p","aiworld-core","--test","delivery143"]
            run(*cmd,"--no-run",cwd=dst)
            for seed in a.seeds:
                for mode in ("cancel","partial","exchange","appeal"):
                    name=f"{seed}-{mode}"; db=out/f"{name}.db"
                    env=dict(os.environ,AIWORLD_SOCIAL="OFF",CASE145=mode,DELIVERY_SEED=str(seed),TRADECHECK_DB=str(db))
                    if a.mixed and mode==a.mixed_mode:
                        env["TRADECHECK_LONG_DB"]=str(out/f"{seed}-mixed.db")
                    log=run(*cmd,"checks::joint::support145","--","--exact","--nocapture","--test-threads=1",cwd=dst,env=env)
                    if "1 passed; 0 failed" not in log or not db.is_file(): raise ValueError(name)
                    def record(tag):
                        rows=[json.loads(v.split(tag+" ",1)[1]) for v in log.splitlines() if tag+" {" in v]
                        if len(rows)!=1: raise ValueError((name,tag))
                        return rows[0]
                    case=record("CASE145"); rev=record("REVIEW144")
                    if a.mixed and mode==a.mixed_mode:
                        mix=record("MIXED147")
                        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as conn:
                            mix["case_revision"]=conn.execute("select max(seq) from events").fetchone()[0]
                        bind_export(out/f"{seed}-mixed.db",mix)
                        (out/f"{seed}-mixed.json").write_text(json.dumps({"case":case,"mixed":mix},sort_keys=True)+"\n")
                    (out/f"{name}.json").write_text(json.dumps({"case":case,"review":rev},sort_keys=True)+"\n")
                    print(name, "saved",db.stat().st_size,"bytes",flush=True)
        finally: run("git","worktree","remove","--force",str(tree),cwd=repo)
if __name__=="__main__": main()
