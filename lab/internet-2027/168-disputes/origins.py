"""Compute alternative counts from the actual R6 journal, not the assigned number of copies."""
import json,os,pathlib,sqlite3,subprocess,sys,tempfile
from contextlib import closing
T=pathlib.Path(sys.argv[1]).resolve();seed=int(sys.argv[2]);env={**os.environ,"AIWORLD_DISPUTES":"1"}
with tempfile.TemporaryDirectory(prefix="dispute168-origins-") as d:
 db=pathlib.Path(d)/"world.db";subprocess.run([T/"examples/disputes168_trial","setup",db,str(seed)],check=True)
 base=[T/"aiworld-disputes","--db",db]
 def go(*a):return json.loads(subprocess.check_output([*base,*map(str,a)],env=env))
 def send(who,op,**fields):
  s=go("status");r=dict(world=s["world"],revision=s["revision"],minute=s["minute"],nonce=1000+s["revision"],actor=who,action={"op":op,**fields})
  return go("submit","--god",who,"--request",json.dumps(r),"--confirm")["seq"]
 p=go("purchases",2)["sales"][0]["purchase"];k=send(2,"claim",purchase=p,threshold_minor=1)
 last=k
 for who in range(5,15):
  send(who,"read",case=k,source=last);last=send(who,"share",case=k,source=last)
 own=go("purchases",3)["sales"][0]["purchase"];w=send(3,"witness",case=k,own=own)
 send(18,"read",case=k,source=w);view=go("view",k)
 with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as c:events={seq:json.loads(v)["record"]["request"] for seq,v in c.execute("select seq,payload from events where kind='dispute' order by seq")}
 rumor={seq:r for seq,r in events.items() if r["action"]["op"]=="claim" and seq==k or r["action"]["op"]=="share" and r["action"]["case"]==k}
 def root(i):
  chain=set()
  while rumor[i]["action"]["op"]=="share":
   assert i not in chain;chain.add(i);i=rumor[i]["action"]["source"]
  return i
 counts=[len(rumor),len({r["actor"] for r in rumor.values()}),len({root(i) for i in rumor})]
 assert counts==[11,11,1] and view["primary_rumor_sources"]==counts[-1] and view["independent_experiences"]==1 and view["finding"]=="not_checked" and view["guilt"]=="not_adjudicated"
 print(json.dumps({"seed":seed,"allegation":k,"ordered_rumor_seqs":list(rumor),"by_copy_distinct_actor_root":counts,"independent_purchase":own,"witness":w,"positive_not_guilt":True}))

