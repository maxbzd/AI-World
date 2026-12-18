"""Owner CLI acceptance (Python stdlib). Each subprocess independently opens the R6 save."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import argparse, collections, hashlib, json, os, pathlib, resource, shutil, sqlite3, subprocess, tempfile, time
P=pathlib.Path
p=argparse.ArgumentParser();p.add_argument("--target",type=P,required=True);p.add_argument("--stock",type=P,required=True);p.add_argument("--functional",action="store_true",help="Small worlds only; do not collect or report timing evidence.");p.add_argument("--heavy-lock",type=P,help="Optional shared Unix lock for weekly simulation. Measure only after acquisition.");p.add_argument("--seeds",type=int,nargs="+",required=True);args=p.parse_args()
T=args.target.resolve(); cli=T/"aiworld-disputes"; rig=T/"examples/disputes168_trial"; stock=args.stock.resolve()

@contextmanager
def heavy():
 if not args.heavy_lock:yield;return
 import fcntl
 with args.heavy_lock.open("a") as f:
  fcntl.flock(f,fcntl.LOCK_EX);yield
def call(argv,fail=False,off=False):
 r=subprocess.run(list(map(str,argv)),text=True,capture_output=True,env={**os.environ,"AIWORLD_DISPUTES":"0" if off else "1"})
 assert (r.returncode!=0)==fail,(argv[:3],r.stderr[-1200:],r.stdout[-500:])
 if fail:return r.stderr.strip()
 try:return json.loads(r.stdout)
 except ValueError:return r.stdout
def dbread(path,sql):
 with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as c:return c.execute(sql).fetchall()
def snapshot(src,dst):
 # Always capture committed WAL pages. Opening just the main file is not a checkpoint.
 with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True)) as a,closing(sqlite3.connect(dst)) as b:a.backup(b)
def rows(db):return dbread(db,"select seq,t,kind,subject,payload from events order by seq")
def normal(db):
 out=hashlib.sha256()
 for seq,t,k,who,raw in rows(db):
  v=json.loads(raw)
  if k=="dispute":v["record"]["request"]["world"]="<local save>"
  out.update(json.dumps([seq,t,k,who,v],sort_keys=True,separators=(",",":")).encode());out.update(b"\n")
 return out.hexdigest()
def stat(db):
 events=rows(db);acts=[a for _,_,k,_,v in events if k=="action_resolved" for a in json.loads(v)["actions"] if a["ok"]]
 return {"events":len(events),"actions":len(acts),"meet":sum(a["primitive"]["kind"]=="meet" for a in acts),"leisure_min":sum(a["minutes"] for a in acts if a["primitive"]["kind"] in ("spend_time","leisure"))}
def run(seed,folder):
 db=folder/"live.db"; unedited=folder/"base.db";legacy=folder/"stock.db";repeat=folder/"stock-repeat.db";off=folder/"off.db"
 call([stock,"new","--db",legacy,"--seed",seed,"--residents",16]);snapshot(legacy,repeat);snapshot(legacy,off)
 dur=[]
 for path,exe in [(legacy,stock),(repeat,stock),(off,T/"aiworld")]:
  with heavy():
   run=[exe,"run","--db",path,"--days",7,"--mind","mock"]
   if args.functional:call(run)
   else:
    start=time.perf_counter();call(run);dur.append(round((time.perf_counter()-start)*1000,2))
 assert rows(legacy)==rows(repeat)==rows(off)
 call([rig,"setup",db,seed]);snapshot(db,unedited)
 def cliop(*a,fail=False,d=db,off=False):return call([cli,"--db",d,*a],fail=fail,off=off)
 def inspect(d=db):return call([rig,"inspect",d])
 def req(actor,op,**kw):
  s=cliop("status");return dict(world=s["world"],nonce=s["revision"]+101,minute=s["minute"],revision=s["revision"],actor=actor,action={"op":op,**kw})
 def send(r,fail=False,**kw):return cliop("submit","--god",r["actor"],"--request",json.dumps(r),"--confirm",fail=fail,**kw)
 def cmd(actor,op,**kw):return send(req(actor,op,**kw))["seq"]
 def rejected(r,**kw):
  old=rows(db);send(r,True,**kw);assert old==rows(db)
 raw=cliop("purchases",2)["sales"][0];sale=raw["purchase"];price=raw["amount_minor"];own=cliop("purchases",3)["sales"][0]["purchase"]
 before=inspect();claim=req(2,"claim",purchase=sale,threshold_minor=price-7);rejected(claim,off=True);rejected({**claim,"action":{"op":"claim","purchase":{**sale,"stamp":"0"*16},"threshold_minor":price-7}});rejected({**claim,"world":"a"*32});rejected({**claim,"actor":3})
 preview=cliop("submit","--god",2,"--request",json.dumps(claim));assert preview["preview"] and not preview["validated"]
 case=send(claim)["seq"]; assert send(claim)["replayed"]
 rejected({**claim,"action":{"op":"claim","purchase":sale,"threshold_minor":0}})
 assert cliop("view",case)["finding"]=="not_checked"; assert cliop("view",case)["guilt"]=="not_adjudicated"
 cmd(5,"read",case=case,source=case);shares=[]
 for i in range(6,16):
  cmd(i,"read",case=case,source=case);shares.append(cmd(i,"share",case=case,source=case));cmd(5,"read",case=case,source=shares[-1])
 assert inspect()["relation"]==before["relation"]
 rejected(req(3,"witness",case=case,own=sale));rejected(req(5,"witness",case=case,own=own))
 wit=cmd(3,"witness",case=case,own=own);rejected(req(3,"read",case=case,source=wit));rejected(req(3,"witness",case=case,own=own));cmd(5,"read",case=case,source=wit);after_wit=inspect()
 fact=cmd(2,"check",case=case);cmd(5,"read",case=case,source=fact);after_fact=inspect()
 assert cliop("view",case)["finding"]=="charge_above_stated_threshold"
 assert abs(after_wit["relation"][4]-before["relation"][4]-.03)<.0001 and abs(after_fact["relation"][4]-after_wit["relation"][4]+.10)<.0001
 rejected(req(2,"compensate",case=case));r=req(1,"compensate",case=case);# Race two isolated processes. SQLite busy is an explicit retry, never another charge.
 def racer(_):
  v=subprocess.run([str(cli),"--db",str(db),"submit","--god","1","--request",json.dumps(r),"--confirm"],text=True,capture_output=True,env={**os.environ,"AIWORLD_DISPUTES":"1"})
  if v.returncode:
   assert "locked" in v.stderr.lower() or "busy" in v.stderr.lower(),v.stderr
   return None
  return json.loads(v.stdout)
 with ThreadPoolExecutor(max_workers=2) as ex:answers=list(ex.map(racer,range(2)))
 wins=[v for v in answers if v and not v["replayed"]];assert len(wins)==1,answers
 paid=wins[0];assert paid["new_paid_minor"]==7 and send(r)["new_paid_minor"]==0;rejected(req(1,"compensate",case=case));cmd(5,"read",case=case,source=paid["seq"])
 cmd(5,"decline",case=case);af=inspect();assert af["wallets"]==[before["wallets"][0]-7,before["wallets"][1]+7] and af["till"]==before["till"];assert abs(af["relation"][4]-before["relation"][4]+.02)<.0001 and af["relation"][15:]==before["relation"][15:]
 refused=call([rig,"buy",db,5])[0];assert not refused["ok"] and not refused["effects"] and refused["minutes"]==0
 cmd(2,"close",case=case); assert "unavailable" in cliop("view",case,fail=True);rejected(req(5,"read",case=case,source=fact))
 assert call([rig,"buy",db,5])[0]["ok"]
 # Ordinary wrong review: another actual experience; threshold equals exact charge.
 w=cliop("purchases",4)["sales"][0];k=cmd(4,"claim",purchase=w["purchase"],threshold_minor=w["amount_minor"]);v=cmd(1,"check",case=k);cmd(5,"read",case=k,source=v)
 assert cliop("view",k)["finding"]=="claim_refuted_by_receipt";rejected(req(1,"compensate",case=k));cmd(4,"close",case=k)
 # Copy a CLOSED save; its journal must replay, but outstanding locators do not move with it.
 copied=folder/"reopened.db";snapshot(db,copied);assert rows(copied)==rows(db) and inspect(copied)==inspect();send(claim,True,d=copied)
 origrows=rows(db)
 for j,sql in enumerate(["update events set subject=18 where kind='dispute' and seq="+str(fact),"update events set kind='effects' where seq="+str(fact),"update events set payload=json_set(payload,'$.record.paid',800) where seq="+str(paid['seq']),"update events set payload=json_set(payload,'$.record.evidence',0) where seq="+str(case),"update events set payload=json_set(payload,'$.subject',1),subject=1 where seq="+str(sale['seq'])]):
  broken=folder/("bad"+str(j)+".db");snapshot(db,broken)
  with closing(sqlite3.connect(broken)) as c:c.execute(sql);c.commit()
  cliop("status",d=broken,fail=True)
 assert rows(db)==origrows
 with heavy():
  simwk=call([rig,"week",db]);basewk=call([rig,"week",unedited]);
 on=stat(db);base=stat(unedited)
 return {"seed":seed,"normalized_week_sha256":normal(db),"off_events":len(rows(off)),"base_repeat_off_ms":None if args.functional else dur,"timed":not args.functional,"purchase":sale,"case":case,"check":fact,"real_paid":paid,"copies":len(shares),"alternatives_negative_sources":[1+len(shares),1+len(shares),1],"trust_read":[round(x["relation"][4],5) for x in (before,after_wit,after_fact,af)],"unread_change":round(af["relation"][15]-before["relation"][15],8),"control":base,"assigned":on,"wallet_after_week":[basewk["wallets"],simwk["wallets"]],"rss_kib_children_max":resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss}
for seed in args.seeds:
 pair=[]
 for _ in range(2):
  with tempfile.TemporaryDirectory(prefix="r6-dispute168-") as d:pair.append(run(seed,P(d)))
 assert pair[0]["normalized_week_sha256"]==pair[1]["normalized_week_sha256"],pair
 print(json.dumps({**pair[0],"active_repeat":True},sort_keys=True),flush=True)

