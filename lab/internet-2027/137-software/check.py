"""Run real CLI calls on disposable R6 saves. All identities/products are synthetic."""
import argparse
import concurrent.futures
import hashlib
import json
import pathlib
import sqlite3
import statistics
import subprocess
import tempfile
import time

def exe(binpath, *args, ok=True):
    cp = subprocess.run([binpath, *map(str, args)], capture_output=True, text=True, timeout=60)
    if ok != (cp.returncode == 0):
        raise AssertionError((args[0], cp.returncode, cp.stderr[-600:], cp.stdout[-300:]))
    return cp.stdout if ok else cp.stderr

def snapshot(path):
    with sqlite3.connect(path) as cx:
        rows = cx.execute("SELECT seq,t,kind,subject,payload FROM events ORDER BY seq").fetchall()
        has = cx.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='software_137_data'").fetchone()[0]
        attachments = cx.execute("SELECT * FROM software_137_data ORDER BY seq").fetchall() if has else []
    return len(rows), len(attachments), hashlib.sha256(json.dumps([rows, attachments]).encode()).hexdigest()

def check(root, binpath, stock, seed, pack):
    db = root / "test.db"
    prefix = ("--pack", pack)
    exe(stock, "new", "--db", db, *prefix, "--seed", seed, "--residents", 12)
    # A pre-existing played world: comparing identical next runs independently checks opt-out.
    exe(stock, "run", "--db", db, *prefix, "--days", 3, "--mind", "mock")
    control = root / "control.db"
    exe(stock, "fork", "--db", db, *prefix, "--out", control)
    original = snapshot(db)
    timings, checks, costs = [], [], {}
    def send(req, good=True):
        start = time.perf_counter()
        out = exe(binpath, "software", "--db", db, "--request", json.dumps(req), ok=good)
        timings.append(1000*(time.perf_counter()-start))
        return json.loads(out) if good else out
    def view(a): return send(dict(method="view", actor=a))
    def yes(name, cond):
        if not cond: raise AssertionError(name)
        checks.append(name)
    def req(a,p,op,rid,rev=None):
        v=view(a)
        return dict(method="act", actor=a, scope=v["scope"], request_id=rid, expected_revision=v["revision"] if rev is None else rev, project=p, op=op)
    def act(a,p,kind,rid,**kw):
        q=req(a,p,dict(kind=kind,**kw),rid)
        out=send(q)
        yes(rid+":commit",out["accepted"] and not out["replayed"] and out["event_seq"]==q["expected_revision"]+1)
        assert out["labor_scope"]=="software_daily_budget" and out["native_clock_advanced_minutes"]==0
        costs[a]=costs.get(a,0)+out["cost_minutes"]
        return out["event_seq"],q
    def reject(name,q,why):
        before=snapshot(db)
        err=send(q,False)
        yes(name, why in err and snapshot(db)==before)
    v=view(1); yes("old-save observer is read-only",not v["repositories"] and snapshot(db)==original)
    energies={a:view(a)["energy"] for a in (1,2,3,4)}
    p,c=act(1,0,"create","create",title="Private schema",private=True)
    before=snapshot(db); echo=send(c)
    yes("replay costs zero",echo["event_seq"]==p and echo["debited_now_minutes"]==0 and snapshot(db)==before)
    reject("id rebinding",dict(c,op=dict(kind="create",title="Different",private=True)),"already bound")
    reject("cross-world request",dict(c,scope=view(1)["scope"]+"x"),"wrong save")
    yes("invisible closed repo before release",view(4)["repositories"]==[] and view(4)["products"]==[])
    reject("no access",req(4,p,dict(kind="issue",needed="sort"),"guess"),"project unavailable")
    missing = req(4,999999,dict(kind="leave"),"unknown")
    known = req(4,p,dict(kind="leave"),"unknown")
    yes("no private existence oracle",send(missing,False)==send(known,False))
    reject("unknown structured operation",dict(c,request_id="code",op={"kind":"execute","source":"test"}),"unknown variant")
    reject("no extra payload fields",dict(c,request_id="extra",op={"kind":"create","title":"Unaudited","private":True,"source":"opaque"}),"unknown field")
    # A local user who has installed nothing receives the same run response in both cases.
    def never_installed(product):
        return send(dict(method="run",scope=v["scope"],actor=4,product=product,capability="count",input=[1]),False)
    yes("uninstalled execution has one public result",never_installed(p)==never_installed(999999))
    for a in (2,3):
        act(1,p,"invite","invite"+str(a),resident=a)
        yes("invited not a source reader "+str(a),view(a)["invitations"]==[p] and not view(a)["repositories"])
        act(a,p,"join","join"+str(a))
    issue,_=act(1,p,"issue","issue-count",needed="count")
    bad,_=act(2,p,"submit","v-bad",issue=issue,features=["sort"])
    reject("cannot approve incomplete issue",req(1,p,dict(kind="review",version=bad,approve=True),"bad-pass"),"manifest fails")
    act(1,p,"review","reject-bad",version=bad,approve=False)
    reject("rejected versions cannot ship",req(1,p,dict(kind="release",version=bad),"bad-release"),"tested preview")
    good,_=act(2,p,"submit","v-good",issue=issue,features=["count"])
    reject("no self-review",req(2,p,dict(kind="review",version=good,approve=True),"self"),"independent review")
    act(3,p,"review","review-v1",version=good,approve=True)
    act(1,p,"preview","preview-v1",version=good)
    reject("author cannot certify own preview",req(2,p,dict(kind="test",version=good),"self-probe"),"independent preview")
    reject("preview not installable by end users",req(4,p,dict(kind="install",version=good),"preview-install"),"product unavailable")
    act(3,p,"test","test-v1",version=good);act(1,p,"release","release-v1",version=good)
    act(4,p,"install","install-v1",version=good)
    def run(cap,good=True,a=4):
        return send(dict(method="run",scope=v["scope"],actor=a,product=p,capability=cap,input=[-2,5,-2,0]),good)
    yes("installed behavior",run("count")["value"]==4)
    yes("uninstalled feature inactive","lacks capability" in run("sort",False))
    issue2,_=act(1,p,"issue","issue-sort",needed="sort")
    reg,_=act(2,p,"submit","v-regression",issue=issue2,features=["sort"])
    reject("prevent feature regression",req(3,p,dict(kind="review",version=reg,approve=True),"drop"),"drops delivered")
    fixed,fixed_request=act(2,p,"submit","v-fixed",issue=issue2,features=["sort","count"])
    act(2,p,"leave","depart")
    outsider=view(2)
    yes("replayed own receipt gives no historical private source","Private schema" not in json.dumps(send(fixed_request)))
    yes("revoke source after exit",not outsider["repositories"] and "Private schema" not in json.dumps(outsider))
    reject("old target access revoked",req(2,p,dict(kind="submit",issue=issue2,features=["sort"]),"former"),"project unavailable")
    act(3,p,"review","review-fix",version=fixed,approve=True)
    act(1,p,"preview","preview-fix",version=fixed);act(3,p,"test","test-fix",version=fixed)
    act(1,p,"release","release-fix",version=fixed)
    yes("upgrades require explicit adoption",view(4)["products"][0]["installed"]==good and "lacks capability" in run("sort",False))
    act(4,p,"install","upgrade",version=fixed)
    yes("fix reached real consumer",run("sort")["value"]==[-2,-2,0,5])
    yes("former member credited without access",view(1)["repositories"][0]["versions"][str(fixed)]["author"]==2 and str(2) in view(1)["repositories"][0]["labor_minutes"])
    for a,cost in costs.items():
        yes("native energy checks "+str(a),abs(energies[a]-view(a)["energy"]-cost/10)<0.001)
    with sqlite3.connect(db) as cn:
        public=" ".join(r[0] for r in cn.execute("select payload from events where kind='effects'"))
        yes("native event stream contains no repository text","Private schema" not in public and "v-good" not in public)
        cn.execute("CREATE TRIGGER failed_write BEFORE INSERT ON software_137_data BEGIN SELECT RAISE(ABORT,'exercise interruption'); END")
    retry=req(3,p,dict(kind="issue",needed="deduplicate"),"rollback")
    reject("atomic crash rollback",retry,"exercise interruption")
    with sqlite3.connect(db) as cn: cn.execute("DROP TRIGGER failed_write")
    before=snapshot(db); r=send(retry)
    yes("retry after rollback",r["accepted"] and snapshot(db)[0]==before[0]+1)
    # Same expected revision, different callers. At most one durable change; no sleeps.
    deterministic_prefix=snapshot(db)[2]
    revision=view(1)["revision"]
    rq=[req(1,p,dict(kind="invite",resident=i),"race"+str(i),revision) for i in (5,6)]
    def racer(q):
        cp=subprocess.run([binpath,"software","--db",str(db),"--request",json.dumps(q)],capture_output=True,text=True,timeout=60)
        return cp.returncode,cp.stderr
    with concurrent.futures.ThreadPoolExecutor(2) as pool: out=list(pool.map(racer,rq))
    yes("serialized revision race",sum(rc==0 for rc,_ in out)==1 and any("stale revision" in err for _,err in out))
    # Check a fork with same seed, same native seq and same contents is still a different command scope.
    fork=root/"sibling.db";exe(stock,"fork","--db",db,*prefix,"--out",fork)
    badscope=exe(binpath,"software","--db",fork,"--request",json.dumps(dict(c,expected_revision=snapshot(fork)[0])),ok=False)
    yes("copied-save stale scope refused","wrong save" in badscope)
    forkview=json.loads(exe(binpath,"software","--db",fork,"--request",'{"method":"view","actor":4}'))
    yes("fork preserves installed version",forkview["products"][0]["installed"]==fixed)
    with sqlite3.connect(fork) as cx: cx.execute("DELETE FROM software_137_data WHERE seq=?",(p,))
    err=exe(binpath,"software","--db",fork,"--request",'{"method":"view","actor":4}',ok=False)
    yes("torn private attachment detected","missing private software attachment" in err)
    exe(stock,"report","--db",db,*prefix,"--sample",0)
    exe(stock,"run","--db",db,*prefix,"--days",1,"--mind","mock")
    yes("old game continued, reopen after native day",view(4)["products"][0]["installed"]==fixed and run("sort")["value"]==[-2,-2,0,5])
    unchanged=root/"off.db";exe(stock,"fork","--db",control,*prefix,"--out",unchanged)
    exe(stock,"run","--db",control,*prefix,"--days",1,"--mind","mock")
    exe(binpath,"run","--db",unchanged,*prefix,"--days",1,"--mind","mock")
    yes("disabled game byte-equivalent journal rows",snapshot(control)==snapshot(unchanged))
    return dict(seed=seed,deterministic_prefix_digest=deterministic_prefix,passed=len(checks),checks=checks,original_events=original[0],after_events=snapshot(db)[0],
                software_events=snapshot(db)[1],cost_minutes_before_race=costs,cli_ms_median=round(statistics.median(timings),2),
                database_bytes=db.stat().st_size,stable=fixed,installed=fixed)

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--game",type=pathlib.Path,required=True);ap.add_argument("--stock",type=pathlib.Path,required=True)
    ap.add_argument("--pack",type=pathlib.Path,default=pathlib.Path("data/world/kyiv-2019"))
    ap.add_argument("--seeds",type=int,nargs="+",default=[137001,137011,137012]);args=ap.parse_args()
    for seed in args.seeds:
        with tempfile.TemporaryDirectory() as d:
            print(json.dumps(check(pathlib.Path(d),args.game.resolve(),args.stock.resolve(),seed,args.pack.resolve()),ensure_ascii=False),flush=True)

