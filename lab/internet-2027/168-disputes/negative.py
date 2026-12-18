"""Independent CLI-shaped negative matrix. Requires an existing compiled R6 target. No network."""
import json,os,pathlib,subprocess,sys,tempfile
from contextlib import closing
import sqlite3
T=pathlib.Path(sys.argv[1]).resolve();seed=int(sys.argv[2]);env={**os.environ,"AIWORLD_DISPUTES":"1"}
with tempfile.TemporaryDirectory(prefix="negative-r6-168-") as folder:
 db=pathlib.Path(folder)/"main.db";subprocess.run([T/"examples/disputes168_trial","setup",db,str(seed)],check=True)
 cmd=[T/"aiworld-disputes","--db",db]
 def ok(*args):return json.loads(subprocess.check_output([*cmd,*map(str,args)],env=env))
 def request(actor,op,**rest):
  s=ok("status");return {**{k:s[k] for k in ["world","minute","revision"]},"actor":actor,"nonce":2000+s["revision"],"action":{"op":op,**rest}}
 def invoke(r,wrong=False,as_actor=None):
  p=subprocess.run([*cmd,"submit","--god",str(r["actor"] if as_actor is None else as_actor),"--request",json.dumps(r),"--confirm"],env=env,capture_output=True,text=True)
  assert bool(p.returncode)==wrong,(p.stdout,p.stderr)
  return None if wrong else json.loads(p.stdout)["seq"]
 def rows():
  with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as c:return c.execute("select * from events order by seq").fetchall()
 failed=[]
 def refuse(label,r,actor=None):
  before=rows();invoke(r,True,actor);assert rows()==before,label;failed.append(label)
 pa=ok("purchases",2)["sales"][0]["purchase"];pb=ok("purchases",3)["sales"][0]["purchase"]
 r=request(2,"claim",purchase=pa,threshold_minor=10)
 def alt(**kw):return {**r,**kw}
 for label,repl in [("outside_copy",{"world":"0"*32}),("stale_revision",{"revision":r["revision"]-1}),("future_minute",{"minute":r["minute"]+1}),("zero_nonce",{"nonce":0}),("not_a_resident",{"actor":3000000000})]:refuse(label,alt(**repl))
 refuse("mismatched_principal",r,3)
 for label,fields in [("other_buyer",{"purchase":pb}),("shifted_row",{"purchase":{**pa,"seq":pa["seq"]+1}}),("shifted_action",{"purchase":{**pa,"action":1}}),("foreign_stamp",{"purchase":{**pa,"stamp":"a"*16}}),("rounded_stamp",{"purchase":{**pa,"stamp":400}}),("below_zero",{"threshold_minor":-1}),("out_of_domain",{"threshold_minor":2**50}),("copied_group_identity",{"group":22}),("claimed_verdict",{"guilty":True})]:
  refuse(label,alt(action={**r["action"],**fields}))
 k=invoke(r);assert k==invoke(r)
 refuse("original_request_changed",alt(action={**r["action"],"threshold_minor":0}))
 k2=invoke(request(3,"claim",purchase=pb,threshold_minor=12))
 for label,x in [("other_case_read",request(7,"read",case=k,source=k2)),("other_case_copy",request(7,"share",case=k,source=k2)),("unread_copy",request(7,"share",case=k,source=k)),("before_factcheck",request(1,"compensate",case=k)),("stranger_closes",request(4,"close",case=k)),("buyer_as_independent_witness",request(2,"witness",case=k,own=pa)),("stranger_factchecks",request(7,"check",case=k))]:refuse(label,x)
 check=invoke(request(1,"check",case=k));refuse("source_not_a_rumor",request(7,"share",case=k,source=check))
 close=invoke(request(2,"close",case=k))
 for label,x in [("sealed_read",request(7,"read",case=k,source=check)),("sealed_deal",request(7,"decline",case=k)),("sealed_compensation",request(1,"compensate",case=k)),("reopen_already_used_receipt",request(2,"claim",purchase=pa,threshold_minor=0))]:refuse(label,x)
 print(json.dumps({"seed":seed,"exact_negative_cases":len(failed),"refused_without_journal_change":failed,"independent_cases":[k,k2],"verified":check,"closed":close},sort_keys=True))

