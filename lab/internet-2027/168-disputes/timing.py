"""A single shared-lock block for six short OFF/control weekly measurements."""
import fcntl,hashlib,json,os,pathlib,sqlite3,subprocess,sys,tempfile,time
from contextlib import closing
P=pathlib.Path;stock,candidate,lock=map(lambda p:P(p).resolve(),sys.argv[1:4]);seed=int(sys.argv[4])
def rows(db):
 with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as c:
  rr=c.execute("select seq,t,kind,subject,payload from events order by seq").fetchall()
 return len(rr),hashlib.sha256(json.dumps(rr,separators=(",",":")).encode()).hexdigest()
with tempfile.TemporaryDirectory(prefix="r6-168-perf-") as d:
 out=P(d);header=out/"original.db"
 subprocess.run([stock,"new","--db",header,"--seed",str(seed),"--residents","16"],stdout=subprocess.DEVNULL,check=True)
 cases=[]
 for i,key in enumerate(("base","off","off","base","base","off")):
  db=out/f"{i}.db"
  with closing(sqlite3.connect(header.as_uri()+"?mode=ro",uri=True)) as a,closing(sqlite3.connect(db)) as b:a.backup(b)
  cases.append((key,db))
 measured=[]
 with lock.open("a") as l:
  fcntl.flock(l,fcntl.LOCK_EX)
  for key,db in cases:
   start=time.perf_counter()
   with subprocess.Popen([stock if key=="base" else candidate,"run","--db",db,"--days","7","--mind","mock"],stdout=subprocess.DEVNULL,env={**os.environ,"AIWORLD_DISPUTES":"0"}) as proc:
    _,status,usage=os.wait4(proc.pid,0)
    proc.returncode=os.waitstatus_to_exitcode(status)
    assert proc.returncode==0,(key,proc.returncode)
   duration=round((time.perf_counter()-start)*1000,2);n,h=rows(db)
   measured.append({"mode":key,"wall_ms":duration,"rss_kib":int(usage.ru_maxrss),"events":n,"sha256":h})
 assert len({r["sha256"] for r in measured})==1
 print(json.dumps({"seed":seed,"order":"ABBAAB","residents":16,"days":7,"runs":measured}))

