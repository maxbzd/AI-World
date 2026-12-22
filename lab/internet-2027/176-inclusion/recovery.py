"""Destructive only to a newly created child process in its own temporary fictional world."""
from pathlib import Path
import argparse, hashlib, json, os, sqlite3, subprocess, tempfile, time
from audit import report

ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--stock",type=Path,required=True);ap.add_argument("--candidate",type=Path,required=True)
args=ap.parse_args();stock=args.stock.resolve();app=args.candidate.resolve()
env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")}
on={**env,"AIWORLD_NET_INCLUSION":"1"}
def call(exe,args,vars=env):return subprocess.check_output([str(exe),*map(str,args)],env=vars,text=True,stderr=subprocess.STDOUT)
def clock(db):
    c=sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=.1)
    try:return int(c.execute("select value from meta where key='now'").fetchone()[0])
    finally:c.close()
def rows(db):
    c=sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        val=c.execute("pragma integrity_check").fetchone()[0];assert val=="ok",val
        return c.execute("select seq,t,kind,payload from events order by seq").fetchall()
    finally:c.close()
def run(exe,db,until,vars):return call(exe,["run","--db",db,"--until",until,"--parallel",0],vars)
def same(a,b):
    x,y=report(a),report(b);assert (x['events_seq_sha256'],x['end'])==(y['events_seq_sha256'],y['end'])
    return x['events_seq_sha256']
with tempfile.TemporaryDirectory(prefix="aw176-recover-") as tmp:
    d=Path(tmp); old=d/"old.sqlite";call(stock,["new","--db",old,"--seed",176203,"--residents",36])
    run(stock,old,"2019-01-08",env)
    def fork(name):
        db=d/(name+".sqlite");call(stock,["fork","--db",old,"--out",db]);return db
    reference,off,expected,interrupted,switch=[fork(k) for k in ("stock","off","expected","interrupted","switch")]
    for exe,db,vars in [(stock,reference,env),(app,off,env),(app,expected,on)]:run(exe,db,"2019-02-05",vars)
    off_hash=same(reference,off);start=clock(interrupted);before=rows(interrupted)
    proc=subprocess.Popen([str(app),"run","--db",str(interrupted),"--days","35","--parallel","0"],
                          env=on,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        deadline=time.monotonic()+90;at=start
        while time.monotonic()<deadline and proc.poll() is None:
            try: at=clock(interrupted)
            except sqlite3.OperationalError: pass
            if at>start:break
            time.sleep(.004)
        if at<=start or proc.poll() is not None:raise RuntimeError("No observed committed checkpoint with live child")
        proc.kill();code=proc.wait(timeout=15)
    finally:
        if proc.poll() is None:proc.kill();proc.wait()
    after=rows(interrupted);at=clock(interrupted)
    if code!=-9 or not (start<at<35*1440) or after[:len(before)]!=before:raise RuntimeError("No valid bounded crash witness")
    run(app,interrupted,"2019-02-05",on);restored=same(expected,interrupted)
    run(app,switch,"2019-01-22",on);pre=rows(switch)
    run(app,switch,"2019-02-05",env);post=rows(switch)
    marked=lambda row:row[2]=="action_resolved" and json.loads(row[3]).get("intent","").startswith("Без сети · ")
    if post[:len(pre)]!=pre or not any(map(marked,pre)) or any(map(marked,post[len(pre):])):
        raise RuntimeError("flag-off changed earlier effects or continued adding feature actions")
    print(json.dumps(dict(seed=176203,residents=36,old_seed_minutes=start,old_rows=len(before),stock_off_sha256=off_hash,
                         kill_returncode=code,committed_at_kill=at,rows_after_kill=len(after),recovered_sha256=restored,
                         switch_old_rows=len(pre),switch_added_rows=len(post)-len(pre),switch_old_actions=sum(map(marked,pre)),switch_new_actions=0)))
