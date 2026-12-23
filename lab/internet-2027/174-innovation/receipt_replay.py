"""Replay the original 17412 defect and the newly typed autonomous trace.
Uses only temporary copies of synthetic worlds, never user saves."""
import hashlib, json, os, pathlib, sqlite3, subprocess, sys, tempfile
from contextlib import closing
binary=pathlib.Path(sys.argv[1]).resolve()
old=pathlib.Path(sys.argv[2]).resolve()
root=pathlib.Path(sys.argv[3]).resolve()
env={k:v for k,v in os.environ.items() if not k.startswith("AIWORLD_")}
def cmd(*args, mode="off"):
    p=subprocess.run([str(binary),*map(str,args)],env=env|{"AIWORLD_INNOVATION":mode},text=True,capture_output=True)
    return p
def must(*args,mode="off"):
    p=cmd(*args,mode=mode)
    assert p.returncode==0,p.stderr
    return p.stdout
def report(path):
    result=cmd("report","--db",path,"--sample",0)
    methods=next((json.loads(x.split(": ",1)[1]) for x in result.stdout.splitlines() if x.startswith("Местные методики: ")),[])
    return dict(code=result.returncode,methods=methods,error=result.stderr[-500:])
def backup(src,dst):
    with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True)) as s, closing(sqlite3.connect(dst)) as d:
        s.backup(d)
def corrupt(src,dst,seq):
    backup(src,dst)
    with sqlite3.connect(dst) as c:
        changed=c.execute("UPDATE events SET payload=json_remove(payload,'$.actions[0].innovation') WHERE seq=? AND json_extract(payload,'$.actions[0].innovation.op')='build'",(seq,)).rowcount
        assert changed==1
    return report(dst)
with tempfile.TemporaryDirectory(prefix="receipt-real-",dir=root) as d:
    p=pathlib.Path(d)
    backup(old,p/"legacy-good.db")
    good=report(p/"legacy-good.db")
    assert good["code"]==0 and len(good["methods"])==3,good
    bad=corrupt(old,p/"legacy-damaged.db",1904)
    assert bad["code"]!=0 and "missing innovation receipt" in bad["error"],bad
    new=p/"new.db"
    must("new","--db",new,"--seed",17412,"--residents",32)
    must("run","--db",new,"--days",112,"--mind","mock","--parallel",0,mode="tool")
    with sqlite3.connect(new) as c:
        row=c.execute("SELECT seq,payload FROM events WHERE json_extract(payload,'$.actions[0].innovation.op')='build' ORDER BY seq LIMIT 1").fetchone()
    assert row is not None
    seq, raw=row; operation=json.loads(raw)["actions"][0]["primitive"]
    assert operation=={"kind":"local_method","action":{"op":"build"}},operation
    good_new=report(new)
    damaged_new=corrupt(new,p/"typed-damaged.db",seq)
    assert good_new["code"]==0 and len(good_new["methods"])==1,good_new
    assert damaged_new["code"]!=0 and "missing innovation receipt" in damaged_new["error"],damaged_new
    print(json.dumps(dict(binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),legacy_730d=dict(seq=1904,good=good,bad=bad),typed_112d=dict(seq=seq,operation=operation,good=good_new,bad=damaged_new)),ensure_ascii=False))
