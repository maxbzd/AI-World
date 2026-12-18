"""Real synthetic R6 worlds only. No assets, compute submission or installs."""
import contextlib, hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "0c489d9a5208e2b533baa528bb492a052d0966ab"
BENCH = "2fe314955f0405b5f81cbdafad201d9d32138780"
RET = "3ef9412f35e70d722efdad417cc19dc30e5d7b9d"
SHIP = "76a98adac3a6c7c9d20de8aca2e274a56f3745ae"
STORES = "9cf054ed6edcf5659b41ac1789a765df1530bb5f"
CART = "a171671863ec61ada5fd961abea7bcbdfdd4014c"
PAY = "621075a75045b7c4e18a3e5f7737c296ef1c34c4"
PINS = [BASE, BENCH, STORES, CART, PAY, SHIP, RET]
UP = "lab/internet-2027/145-returns/joint.py"
B = "lab/mind-benchmark/218/"
CASES = [240101,240502]
PATHS = ["core","app/Cargo.toml","app/src/main.rs","server/Cargo.toml","server/src/main.rs",
    "Cargo.toml","Cargo.lock","lab/world-v6/80-social","lab/idea_diversity","lab/initiatives/weights.json",
    "lab/fixtures.json","lab/study-v1.json","data/world/kyiv-2019","data/world/cities",
    "data/world/start_cities.toml","data/world/migration.toml","data/initiative-needs","data/initiative-needs-atlas"]
def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args])
def show(sha,path): return git("show",sha+":"+path)
def chk(b,msg):
    if not b: raise ValueError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def digest(obj): return sha(json.dumps(obj,sort_keys=True,separators=(",",":")).encode())
def extract_direct(d,ref):
    base=d/"base"; base.mkdir()
    tar=d/"base.tar"; git("archive","--output",str(tar),ref,*PATHS)
    subprocess.run(["tar","-xf",str(tar),"-C",str(base)],check=True);tar.unlink()
    ex=base/"core/examples/direct240.rs";ex.parent.mkdir(exist_ok=True);ex.write_bytes(show(BENCH,B+"probe.rs"))
def stage(d):
    for ref in PINS: chk(git("rev-parse",ref+"^{commit}").decode().strip()==ref,ref)
    chk(not git("diff","--name-only",BASE,BENCH,"--","core","Cargo.lock","data/world"),"different direct core")
    d.mkdir(parents=True,exist_ok=False)
    extract_direct(d,BASE)
    joint=d/"joint";joint.mkdir()
    # Run pinned upstream composer verbatim, with HEAD referring to its own snapshot.
    ref=d/"source145";git("worktree","add","--detach","--no-checkout",str(ref),RET)
    try:
        src=show(RET,UP)
        with contextlib.chdir(ref):
            ns={"__name__":"pinned145","__file__":str(ref/UP)}
            exec(compile(src,UP,"exec"),ns)
            chk(ns["PINS"]==(STORES,CART,PAY) and ns["SHA"]==SHIP,"unexpected component revisions")
            ns["prepare"](joint)
    finally:
        chk(list(ref.iterdir())==[ref/".git"],"unexpected files in temporary reference")
        git("worktree","remove","--force",str(ref))
    ex=joint/"core/examples/direct240.rs";ex.parent.mkdir(exist_ok=True);ex.write_bytes(show(BENCH,B+"probe.rs"))
    with (joint/"lab/internet-2027/143-delivery/joint.rs").open("ab") as f:
        f.write(b"\n"); f.write((HERE/"market.rs").read_bytes())
def build(src,target,kind):
    env={**os.environ,"CARGO_NET_OFFLINE":"true","CARGO_TARGET_DIR":str(target),
         "CARGO_PROFILE_DEV_DEBUG":"0","CARGO_PROFILE_TEST_DEBUG":"0","CARGO_INCREMENTAL":"0","CARGO_BUILD_JOBS":"1"}
    cmd=["cargo","build","--locked","--offline","-p","aiworld-core","--example","direct240"]
    subprocess.run(cmd,env=env,cwd=src,check=True)
    if kind=="joint":
        p=subprocess.run(["cargo","test","--locked","--offline","-p","aiworld-core","--test","delivery143","--no-run","--message-format=json"],
             env=env,cwd=src,check=True,stdout=subprocess.PIPE,text=True)
        rows=[json.loads(s) for s in p.stdout.splitlines()]
        exe,=[r["executable"] for r in rows if r.get("target",{}).get("name")=="delivery143" and r.get("executable")]
        return Path(exe)
def trace(db):
    import sqlite3
    with contextlib.closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as cx:
        return list(cx.execute("select seq,t,kind,payload from events order by seq"))
def compact(s):
    return {**s,"firms":[{**b,"products":[[p["id"],p["category"],p["price_minor"]] for p in b["products"]]} for b in s["firms"]]}
def direct(d,base_bin,joint_bin,reader_tree="joint"):
    src=json.loads(show(BENCH,B+"core.json"))["branches"]["firm"]
    with tempfile.TemporaryDirectory(dir=d) as w:
        db=Path(w)/"synthetic.db"
        def call(exe,tree,mode,body=None):
            p=subprocess.run([exe,d/tree/"data/world/kyiv-2019",db,mode],input=json.dumps(body),capture_output=True,text=True,check=True)
            return compact(json.loads(p.stdout))
        s=call(base_bin,"base","init")
        for row in src[:7]:
            chk(s==row["before"],row["label"]+" before")
            s=call(base_bin,"base","step",row["command"])
            ix,_,k,p=trace(db)[-1]
            chk(ix==row["seq"] and k=="action_resolved" and json.loads(p)["actions"][0]==row["resolved"],"raw journal")
            chk(s==row["after"],row["label"]+" after")
        rows=trace(db)
        chk(call(joint_bin,reader_tree,"read")==s and trace(db)==rows,"legacy replay")
        buyer=src[5]
        delta=[buyer["after"]["people"][2]["cash"]-buyer["before"]["people"][2]["cash"],buyer["after"]["firms"][0]["cash"]-buyer["before"]["firms"][0]["cash"]]
        chk(delta==[-12345,12345],"direct sale wrongly charged")
        return {"seed":21821,"direct_event":15,"buyer_seller_delta":delta,"second_purchase_event":16,"legacy_events":len(rows),"events_sha256":digest(rows),"legacy_state_sha256":digest(s)}
def run(d):
    base=d/"base"; joint=d/"joint"; btar=d/"base-target"; jtar=d/"joint-target"
    build(base,btar,"base"); test=build(joint,jtar,"joint")
    legacy=direct(d,btar/"debug/examples/direct240",jtar/"debug/examples/direct240")
    rows=[]
    for seed in CASES:
        env={**os.environ,"AIWORLD_SOCIAL":"OFF","DELIVERY_SEED":str(seed),"CASE145":"market240"}
        p=subprocess.run([test,"checks::joint::market240","--exact","--test-threads=1","--nocapture"],cwd=joint,env=env,check=True,stdout=subprocess.PIPE,text=True)
        chk("1 passed; 0 failed" in p.stdout,"test selection")
        raw,=[s.split("MARKET240 ",1)[1] for s in p.stdout.splitlines() if "MARKET240 {" in s]
        rows.append(json.loads(raw))
    result={"direct":legacy,"market":rows,"compute":"local CPU; synthetic; no external jobs","cost":0}
    validate(result)
    return result
def candidate(d, ref):
    """Run the direct-sale contract on a different exact candidate, never claim a marketplace."""
    full=git("rev-parse","--verify",ref+"^{commit}").decode().strip()
    chk(full==ref and len(ref)==40,"candidate requires exact 40-character commit SHA")
    d.mkdir(parents=True,exist_ok=False);extract_direct(d,full)
    target=d/"candidate-target";build(d/"base",target,"base")
    binary=target/"debug/examples/direct240"
    return {"candidate_sha":full,"direct":direct(d,binary,binary,reader_tree="base"),
            "legacy_across_versions":"not_measured","marketplace":"not_measured"}
def validate(r):
    chk(r["direct"]["buyer_seller_delta"]==[-12345,12345],"direct fee")
    chk(r["direct"]["direct_event"]==15 and r["direct"]["second_purchase_event"]==16
        and r["direct"]["legacy_events"]==16,"direct provenance")
    chk([v["seed"] for v in r["market"]]==CASES,"seed set")
    for row in r["market"]:
        legs=[row[k] for k in ["before","paid","after"]]
        chk(all(isinstance(x,list) and len(x)==3 and all(type(n) is int for n in x) for x in legs),"invalid balance")
        ids=[row[k] for k in ["lot","cancelled_unpaid","order","payment","refund"]]
        chk(all(type(n) is int and n>0 for n in ids) and all(a<b for a,b in zip(ids,ids[1:])),"event lineage")
        chk(row["precommit_rollback"] is True and row["stale_buyer_rejected"] is True,"controls")
        chk([b-a for a,b in zip(row["before"],row["paid"],strict=True)]==[-12345,12000,345],"sale legs")
        chk(row["after"]==row["before"],"refund balances")
        chk(len(set(row["payment_rows"]))==2 and row["payment_rows"]==[row["payment"],row["refund"]],"duplicate/missing receipt")
        chk(row["replayed_refund"]==row["refund"] and row["final_stock"]==1 and row["reserved"]==0,"recovery/stock")
if __name__=="__main__":
    mode=sys.argv[1]; d=Path(sys.argv[2]).resolve()
    if mode=="stage": stage(d)
    elif mode=="run": print(json.dumps(run(d),indent=2,sort_keys=True))
    elif mode=="candidate": print(json.dumps(candidate(d,sys.argv[3]),indent=2,sort_keys=True))
    elif mode=="check":validate(json.loads(d.read_text()))
    else: raise SystemExit("stage <new-dir> | run <staged-dir> | check <evidence.json>")
