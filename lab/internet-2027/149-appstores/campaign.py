"""Owner path through compiled R6 binaries; only ever generates temporary synthetic saves."""
import argparse, concurrent.futures, hashlib, json, os, sqlite3, subprocess, tempfile, time
from pathlib import Path
PRODUCT = {"owner":1,"work":149}
def run(cmd,*,env=None,body=None,ok=True):
    r=subprocess.run(list(map(str,cmd)),env=env,input=body,text=True,capture_output=True)
    if (r.returncode==0)!=ok: raise AssertionError((cmd,r.returncode,r.stdout,r.stderr))
    return r
def measured(cmd):
    with tempfile.TemporaryFile() as out, subprocess.Popen(list(map(str,cmd)),stdout=out,stderr=out) as proc:
        _,wait,rusage=os.wait4(proc.pid,0);proc.returncode=os.waitstatus_to_exitcode(wait)
        if proc.returncode:
            out.seek(0);raise AssertionError(out.read().decode())
        return rusage.ru_maxrss
def rows(p):
    with sqlite3.connect(p) as db: return list(db.execute("select seq,t,kind,subject,payload from events order by seq"))
def norm(p):
    out=[]
    for seq,t,k,sub,payload in rows(p):
        data=json.loads(payload)
        if k=="appstores_v1":data["record"]["request"]["world_id"]="<this copy>"
        out.append([seq,t,k,sub,data])
    return out
def copies(a,b):
    with sqlite3.connect(a) as x,sqlite3.connect(b) as y:x.backup(y)
def facts(p):
    events=norm(p); actions=[a for _,_,k,_,x in events if k=="action_resolved" for a in x["actions"]]
    return {"events":len(events),"successful_actions":sum(1 for a in actions if a["ok"] is True),"action_minutes":sum(a["minutes"] for a in actions),"meet_attempts":sum(1 for a in actions if a["primitive"]["kind"]=="meet"),"appstores":sum(1 for e in events if e[2]=="appstores_v1"),"db_bytes":p.stat().st_size}
def record(db,t,x):
    db.execute("insert into events(t,kind,subject,payload) values(?,?,?,?)",(t,x["type"],x.get("id"),json.dumps(x,ensure_ascii=False)))
def seed_work(p):
    # Laboratory fixture ONLY: genuine core StartWork + WorkMonthly events, not a claim of autonomous creation.
    with sqlite3.connect(p) as db:
        now=int(db.execute("select value from meta where key='now'").fetchone()[0])
        work=dict(id=149,kind="app",title="Тихий календарь",quality=0,months_left=1,published=None,income_minor=0)
        record(db,now,{"type":"effects","id":1,"cause":"synthetic workshop fixture","effects":[[1,{"type":"start_work","work":work}]]})
        record(db,now,{"type":"work_monthly","id":1,"work":149,"income_minor":0,"finished_quality":60.0})
class Owner:
    def __init__(self,exe,path):
        self.exe,self.path,self.n=exe,path,0
        self.env=dict(os.environ,AIWORLD_APPSTORES="1")
    def view(self,actor=None):
        cmd=[self.exe,"--db",self.path,"view","--owner",1,"--work",149]
        if actor is not None:cmd+=["--my",actor]
        return json.loads(run(cmd,env=self.env).stdout)
    def request(self,actor,k,**opts):
        v=self.view(actor); self.n+=1
        price=v["shop"]["price_minor"] if k in ("open_web","install","switch") and v["shop"] and not v["mine"]["licensed"] else 0
        return dict(actor=actor,snapshot=v["snapshot"],approved_minor=price,product=PRODUCT,request_id=f"k{self.n}",world_id=v["world_id"],revision=v["revision"],now=v["now"],intent=dict(kind=k,**opts))
    def send(self,r,*,who=None,write=True,ok=True):
        cmd=[self.exe,"--db",self.path,"god","--actor",r["actor"] if who is None else who]+(["--confirm"] if write else [])
        x=run(cmd,env=self.env,body=json.dumps(r),ok=ok)
        return json.loads(x.stdout if ok else x.stderr)
    def do(self,a,k,**opts):return self.send(self.request(a,k,**opts))
    def reject(self,r,**opts):
        before=rows(self.path)
        v=self.send(r,ok=False,**opts); assert not v["accepted"] and rows(self.path)==before
        return v["reason"]
def route(exe,path):
    s=Owner(exe,path); money=lambda i:s.view(i)["mine"]["balance_minor"]
    c1,c2="app_store","independent"; price=12345
    old={i:money(i) for i in (1,2,3)}
    V=lambda k,v,rem=False:dict(channel=k,version=v,allow_reminders=rem)
    E=lambda v,rem=False:dict(version=v,build=dict(orchard=True,droid=True,min_level=2 if v==1 else 3,reminders=rem))
    assert s.view()["shop"] is None
    s.reject(s.request(2,"open_shop",price_minor=price))
    s.do(1,"open_shop",price_minor=price)
    s.reject(s.request(2,"publish_note",text="Не мой выпуск"))
    note=s.do(1,"publish_note",text="Встреча в вымышленной студии в пятницу.")
    s.do(1,"release",**E(1))
    for ch in (c1,c2,"google_play"):s.do(1,"list",channel=ch,version=1)
    s.do(2,"device",device=dict(os="orchard",level=3));s.do(3,"device",device=dict(os="droid",level=2))
    q=s.request(2,"open_web");s.reject(q,who=3);s.reject(dict(q,approved_minor=0))
    before=rows(path);assert s.send(q,write=False)["quoted_minor"]==price and rows(path)==before
    # Concurrent first access with identical key: atomic receipt even after response loss.
    with concurrent.futures.ThreadPoolExecutor(2) as pool:replies=list(pool.map(s.send,[q,q]))
    assert sorted(x["new_charge_minor"] for x in replies)==[0,price]
    assert len({x["event_ref"] for x in replies})==1
    page=next(x["page"] for x in replies if x["reason"]=="committed")
    assert page["source_seq"]==note["event_ref"] and "пятницу" in page["note"]
    assert "пятницу" not in json.dumps(s.view(),ensure_ascii=False)
    s.reject(dict(q,intent=dict(kind="open_client")))
    assert s.send(q)["new_charge_minor"]==0
    assert s.view()["shop"]["known_unique_users"]==1
    s.reject(s.request(2,"install",**V("google_play",1)))
    s.do(2,"install",**V(c1,1));assert s.do(2,"open_client")["page"]==page
    s.do(3,"install",**V("google_play",1))
    assert s.view()["shop"]["known_unique_users"]==1   # install != audience
    s.do(1,"release",**E(2,True))
    for ch in (c1,c2,"google_play"):s.do(1,"list",channel=ch,version=2)
    s.reject(s.request(3,"install",**V("google_play",2,True)))
    s.reject(s.request(2,"install",**V(c1,2)))
    assert s.view(2)["mine"]["client"]==dict(channel=c1,version=1,allow_reminders=False)
    s.reject(s.request(2,"reminder"))
    s.do(2,"install",**V(c1,2,True));s.do(2,"reminder")
    s.reject(s.request(2,"install",**V(c2,2,True)))
    s.do(2,"switch",**V(c2,2,True))
    s.do(1,"delist",channel=c2,version=2);s.do(2,"open_client")
    stale=s.request(2,"open_web");s.do(1,"recall",version=2)
    s.reject(stale);s.reject(s.request(2,"open_client"));s.reject(s.request(2,"reminder"))
    assert s.view(2)["mine"]["recalled"] is True
    edition=json.loads(run([exe,"--db",path,"edition","--owner",1,"--work",149,"--version",2],env=s.env).stdout)
    assert edition["listed_in"]==[] and edition["released_seq"]<edition["recalled_seq"] and edition["requirements"]["reminders"]
    s.do(2,"install",**V(c2,1));s.reject(s.request(2,"reminder"))
    s.do(2,"remove");s.do(2,"install",**V(c1,1));assert s.do(2,"open_client")["page"]==page
    s.do(3,"open_web");s.do(3,"open_client")
    audience=s.view()["shop"]["known_unique_users"];assert audience==2
    delta={i:money(i)-n for i,n in old.items()};assert delta=={1:2*price,2:-price,3:-price},delta
    public=s.view();assert public["mine"] is None and "request_id" not in json.dumps(public)
    naive=set()
    for _,_,k,_,ev in norm(path):
        if k!="appstores_v1":continue
        r=ev["record"]["request"];op=r["intent"]
        if op["kind"]=="open_web":naive.add((r["actor"],"web",0))
        if op["kind"] in ("install","switch"):naive.add((r["actor"],op["channel"],op["version"]))
    assert len(naive)>audience
    return {"per_frontend_counterfactual_minor":len(naive)*price,"per_product_actual_minor":sum(delta[i] for i in [1]),"delta_minor":delta,"known_unique":audience,"receipt":q,"routes":s.n}
def bad_copies(root,src,exe,game,receipt):
    def sql(q,args=()):
        def action(db):db.execute(q,args)
        return action
    def mutation(which):
        def apply(db):
            seq,st=db.execute("select seq,payload from events where kind='appstores_v1' and json_extract(payload,'$.record.paid_minor')>0 limit 1").fetchone()
            ev=json.loads(st);r=ev["record"]
            if which=="price":r["paid_minor"]+=1
            if which=="actor":r["request"]["actor"]=1
            if which=="permission":r["request"]["intent"]["unapproved_permission"]=True
            db.execute("update events set payload=? where seq=?",(json.dumps(ev),seq))
        return apply
    cases=[mutation("price"),mutation("actor"),mutation("permission"),sql("update events set subject=1 where kind='appstores_v1'"),sql("delete from meta where key='appstores149_seal_v1'"),sql("delete from events where seq=(select max(seq) from events)"),sql("update meta set value='0' where key='appstores149_seal_v1'")]
    for i,f in enumerate(cases):
        p=root/f"bad-{i}.db";copies(src,p)
        with sqlite3.connect(p) as c:f(c)
        owner=Owner(exe,p);before=rows(p)
        run([exe,"--db",p,"view","--owner",1,"--work",149],env=owner.env,ok=False)
        run([game,"report","--db",p],ok=False);assert rows(p)==before
    p=root/"other-file.db";copies(src,p);Owner(exe,p).reject(receipt)
    return len(cases)+1
def check(args,root,seed):
    exe,game,stock=args.bin/"aiworld-appstores",args.bin/"aiworld",args.stock
    src=root/"baseline.db";run([stock,"new","--db",src,"--residents",16,"--seed",seed]);run([stock,"run","--db",src,"--days",7,"--mind","mock"])
    old=facts(src);seed_work(src);scenario=root/"candidate.db";repeat=root/"repeat.db";copies(src,scenario);copies(src,repeat)
    disabled=dict(os.environ);disabled.pop("AIWORLD_APPSTORES",None)
    run([exe,"--db",src,"view","--owner",1,"--work",149],env=disabled,ok=False)
    start=time.perf_counter();result=route(exe,scenario);ms=round((time.perf_counter()-start)*1000,2);other=route(exe,repeat)
    assert norm(scenario)==norm(repeat);assert result["delta_minor"]==other["delta_minor"]
    negative=bad_copies(root,scenario,exe,game,result.pop("receipt"))
    outcomes={}
    for name,b,p in [("base",stock,src),("aa",stock,src),("off",game,src),("on",game,scenario),("repeat",game,repeat)]:
        path=root/(name+"-month.db");copies(p,path);t=time.perf_counter();peak=measured([b,"run","--db",path,"--days",35,"--mind","mock"])
        newrows=norm(path);payload=json.dumps(newrows,ensure_ascii=False,separators=(",",":")).encode()
        work_income=sum(e[-1]["income_minor"] for e in newrows if e[2]=="work_monthly" and e[-1]["id"]==1 and e[-1]["work"]==149)
        outcomes[name]=dict(**facts(path),peak_kib=peak,ms=round((time.perf_counter()-t)*1000,2),digest=hashlib.sha256(payload).hexdigest(),work_income=work_income)
    assert outcomes["base"]["digest"]==outcomes["aa"]["digest"]==outcomes["off"]["digest"]
    assert outcomes["on"]["digest"]==outcomes["repeat"]["digest"] and not outcomes["on"]["work_income"]
    return dict(seed=seed,old_week=old,owner=result,owner_ms=ms,corrupt_or_wrong_file_rejected=negative,month=outcomes)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--bin",type=Path,required=True);p.add_argument("--stock",type=Path,required=True);p.add_argument("seeds",type=int,nargs="+");args=p.parse_args();args.bin=args.bin.resolve();args.stock=args.stock.resolve()
    for seed in args.seeds:
        with tempfile.TemporaryDirectory(prefix="catalog149-") as d:
            print(json.dumps(check(args,Path(d),seed),ensure_ascii=False),flush=True)

